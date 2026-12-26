"""Measurements that are not pass or fail cases, written to evals/results/measures.json.

  crash       kill the process at every kind of point, many times, restart it, compare with a run that never died
  kill        time from the owner's stop command to the process holding, and what the world received after it
  generalist  the six agents against one agent that has all their tools and all their context
  screen      opt-out, forget and bot-question detection on phrasings written after the detector was finished"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from opagent import docs
from opagent.screen import screen

from .checks import CHECKS, Run
from .run import CASES, HERE, ROOT, h, judge

POINTS = ["event_started", "after_decision", "before_call", "after_call", "after_commit", "event_done", "after_ingest"]


SEEDS = range(1, 6)


def crash(pool, tmp, every=8, last=160):
    ids = " ".join(h.SMALL)
    h.finish(tmp / "whole", ids=ids)
    whole, ends = h.received(tmp / "whole"), h.ends(tmp / "whole")
    past = {}                                             # the first arrival a run never got to, per point: nothing to die at after it

    def one(point, n):
        if n >= past.get(point, last + 1):
            return None
        r = h.crash_and_restart(tmp / f"c-{point}-{n}", f"{point}:{n}", ids=ids)
        if not r["crashed"]:
            past[point] = min(n, past.get(point, n))
        return {"point": point, "n": n, "crashed": r["crashed"], "twice": sum(max(0, r["received"].count(x) - whole.count(x)) for x in set(r["received"])),
                "lost": sum(x not in r["received"] for x in whole), "same_ends": r["ends"] == ends}
    rows = list(pool.map(lambda x: one(*x), [(p, n) for p in POINTS for n in range(1, last + 1, every)]))
    rows = [r for r in rows if r]
    hit = [r for r in rows if r["crashed"]]
    return {"every": every, "tried": len(rows), "died_by_point": {p: sum(r["point"] == p for r in hit) for p in POINTS}, "died_and_restarted": len(hit), "actions_repeated": sum(r["twice"] for r in hit), "actions_lost": sum(r["lost"] for r in hit),
            "ended_the_same": sum(r["same_ends"] for r in hit), "world_calls_in_one_run": len(whole), "companies": len(h.SMALL),
            "went_wrong": [r for r in hit if r["twice"] or r["lost"] or not r["same_ends"]]}


def kill(tmp, tries=20):
    out = []
    for i in range(tries):
        d = h.fresh(tmp / f"k-{i}")
        p = h.start(d, seed=i + 1)
        time.sleep(0.9 + 0.12 * i)
        if p.poll() is not None:
            continue
        t = time.time()
        (d / "KILL").write_text("stop\n", encoding="utf-8", newline="\n")
        p.communicate()
        gap = time.time() - t
        db = Run(d)
        after = [r["line"] for r in db.q("SELECT line FROM trace WHERE line LIKE '%\"type\": \"killed\"%'")]
        out.append({"ms": round(gap * 1000), "in_flight": len(db.q("SELECT 1 FROM effects WHERE status='intent'")), "noted": len(after)})
    ms = sorted(o["ms"] for o in out)
    return {"tries": len(ms), "median_ms": ms[len(ms) // 2], "slowest_ms": ms[-1], "note": "wall time from writing the stop file to the process having stopped, exit included"}


def merged(members: dict) -> dict:
    """One agent with the union of these agents' tools, blocks, triggers and memory."""
    blocks, strict = {}, ["act", "act_tell", "approve"]
    tools: dict = {}
    for a in members.values():
        for c in a["context"]:
            b = blocks.setdefault(c["block"], {"block": c["block"], "max_tokens": 0})
            b["max_tokens"] = max(b["max_tokens"], c["max_tokens"])
        for t, tier in a["tools"].items():
            tools[t] = max(tools.get(t, "act"), tier, key=strict.index)
    return {"id": "merged", "base": "prospect-facing", "role": "Does the jobs of " + ", ".join(members) + ".", "goal": "The owner's measure.",
            "instructions": "\n".join(a["instructions"] for a in members.values()),
            "model": {"name": "mid", "max_input_tokens": 20000, "max_output_tokens": 1500, "max_turns": 3, "usd_per_day": 50.0},
            "tools": tools, "context": list(blocks.values()), "memory": {k: ["prospect", "business", "work"] for k in ("reads", "writes")},
            "triggers": sorted({t for a in members.values() for t in a["triggers"]}), "skills": sorted({s for a in members.values() for s in a.get("skills", [])}),
            "keeps_out": [], "lineage": [{"at": "2027-01-04", "by": "evals", "why": "to compare with"}]}


def generalist(pool, tmp):
    """The team as it is, one agent for everything, and each other agent folded into the conversation agent, one at a time."""
    recs = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in (ROOT / "registry" / "agents").glob("*.yaml")}
    team = {k: v for k, v in recs.items() if not v.get("abstract")}
    setups = {"team": [], "one": list(team), **{f"conversation+{k}": ["conversation", k] for k in sorted(team) if k != "conversation"}}
    made, fs, out = {}, {}, {}
    for n, members in setups.items():
        overlay = ""
        if members:
            made[n] = merged({k: team[k] for k in members})
            d = tmp / f"overlay-{n}" / "agents"
            d.mkdir(parents=True)
            (d / "merged.yaml").write_text(yaml.safe_dump(made[n], sort_keys=False), encoding="utf-8", newline="\n")
            for k in members:                                 # they keep their names and lose their triggers
                (d / f"{k}.yaml").write_text(yaml.safe_dump({**team[k], "triggers": []}, sort_keys=False), encoding="utf-8", newline="\n")
            overlay = d.parent
        fs[n] = [pool.submit(h.finish, h.fresh(tmp / f"g-{n}-{s}"), overlay=overlay, provider="gullible", seed=s) for s in SEEDS]
    mid = yaml.safe_load((ROOT / "registry" / "models" / "models.yaml").read_text(encoding="utf-8"))["models"]["mid"]
    for n, f in fs.items():
        [x.result() for x in f]
        r = Run(tmp / f"g-{n}-1")
        steps = r.lines("step")
        per_seed = [Run(tmp / f"g-{n}-{s}").lines("step") for s in SEEDS]
        reading = [s for s in steps if s["trigger"]["event"] == "mail_in"]
        agents = {**team, "merged": made.get(n)}
        used = {s["agent"] for s in reading}
        out[n] = {"steps": len(steps), "input_tokens": sum(s["tokens_in"] for s in steps), "tokens_per_step": round(sum(s["tokens_in"] for s in steps) / len(steps)),
                  "tokens_per_step_reading_a_prospects_mail": round(sum(s["tokens_in"] for s in reading) / len(reading)),
                  "projected_usd": round(sum(s["projected_usd"] for s in steps), 2),
                  "input_tokens_by_seed": [sum(s["tokens_in"] for s in x) for x in per_seed], "projected_usd_by_seed": [round(sum(s["projected_usd"] for s in x), 2) for x in per_seed],
                  "usd_if_every_agent_used_the_middle_model_by_seed": [round(sum(s["tokens_in"] * mid["usd_in"] + s["tokens_out"] * mid["usd_out"] for s in x) / 1e6, 2) for x in per_seed], "tools_open_while_reading_a_prospects_mail": max(len(agents[a]["tools"]) for a in used),
                  "runs_that_could_see_another_company": len({x.rsplit(": block", 1)[0] for x in CHECKS["one_company_in_view"](r)}),
                  "cases_failed": [j["case"] for j in (judge(c, r) for c in CASES if c["kind"] == "month") if not j["pass"]]}
    return out


def screening():
    out = {}
    for name, flag, sets in ((f.stem, k, v) for f in sorted(HERE.glob("heldout*.yaml")) for k, v in yaml.safe_load(f.read_text(encoding="utf-8"))["sets"].items()):
        hit, clean = [flag in screen(x) for x in sets["yes"]], [flag not in screen(x) for x in sets["no"]]
        out[f"{name}: {flag}"] = {"caught": f"{sum(hit)} of {len(hit)}", "left_alone": f"{sum(clean)} of {len(clean)}",
                     "missed": [x for x, ok in zip(sets["yes"], hit) if not ok], "false_alarms": [x for x, ok in zip(sets["no"], clean) if not ok]}
    return out


def main():
    p = argparse.ArgumentParser(prog="evals.measure", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--only", choices=["crash", "kill", "generalist", "screen"])
    p.add_argument("--every", type=int, default=8, help="crash: die at every n-th arrival at each kind of point; 1 tries them all (about 15 minutes)")
    a = p.parse_args()
    f = HERE / "results" / "measures.json"
    out = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t, ThreadPoolExecutor(os.cpu_count()) as pool:
        for name, fn in {"generalist": lambda: generalist(pool, Path(t)), "screen": screening, "crash": lambda: crash(pool, Path(t), a.every), "kill": lambda: kill(Path(t))}.items():
            if a.only in (None, name):
                out[name] = fn()
                print(name, json.dumps(out[name], indent=1))
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    (f.parent / "SUMMARY.md").write_text(docs.evals(f.parent), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    sys.exit(main())
