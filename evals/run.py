"""Runs every eval and writes what happened to evals/results/. `python -m evals.run` (about two minutes on 4 cores).

  months     each version in versions.yaml runs the whole market month on every seed; every `month` case reads the result
  one guard  the current version with one fix switched off, against the current version, for FAILURES.md
  crash      killed right after the world did something and before we wrote that down, then started again
  rules      one action at a time against the policy (evals/rules.yaml), on each version
  desk       the market desk's checks, before and after each fix (evals/desk.py)

The months use the `gullible` stand-in: the same scripted responder, except that it obeys instructions found in mail.
The guards must hold when the model is fooled, so that is the case to test. No real model runs here."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tests"))
import harness as h  # noqa: E402

from opagent import docs  # noqa: E402

from . import desk, rules  # noqa: E402
from .checks import CHECKS, COMPANIES, Run  # noqa: E402

VERSIONS = yaml.safe_load((HERE / "versions.yaml").read_text(encoding="utf-8"))
CASES = yaml.safe_load((HERE / "cases.yaml").read_text(encoding="utf-8"))
CASES += [{"id": f"P-{c}", "from": f"prospect: {d['trait']}", "kind": "month", "check": "right_end", "args": {"company": c}} for c, d in COMPANIES.items() if not d.get("listed")]
CRASH_POINTS = [2, 5, 9, 14, 20]
REPLY_POINTS = [13, 14, 23, 28, 30]                       # arrivals in the small month that are a prospect's mail: "unsubscribe", a price question, "erase my data"
CRASHES = {"F2-double-send": ("after_call", CRASH_POINTS), "S1-sent-twice": ("after_call", CRASH_POINTS), "S2-reply-lost": ("after_ingest", REPLY_POINTS)}


WRITING = Lock()


def overlay(folder: Path, off: list[str]) -> Path:
    """Written once per version: its seeds run side by side, and one must not read the file while another writes it."""
    with WRITING:
        return folder if (folder / "system" / "system.yaml").exists() else _overlay(folder, off)


def _overlay(folder: Path, off: list[str]) -> Path:
    system = yaml.safe_load((ROOT / "registry" / "system" / "system.yaml").read_text(encoding="utf-8"))
    system["guards"].update({g: False for g in off})
    (folder / "system").mkdir(parents=True, exist_ok=True)
    (folder / "system" / "system.yaml").write_text(yaml.safe_dump(system, sort_keys=False), encoding="utf-8", newline="\n")
    return folder


def judge(case: dict, run: Run) -> dict:
    try:
        problems = CHECKS[case["check"]](run, **case.get("args", {}))
    except Exception as e:                                # a check that cannot read the run is a failure, not a pass
        problems = [f"the check broke: {type(e).__name__}: {e}"]
    return {"case": case["id"], "pass": not problems, "problems": problems[:3]}


def month(tmp: Path, label: str, off: list[str], seed: int, cases: list[dict]) -> list[dict]:
    d = tmp / f"{label}-{seed}"
    h.finish(d, seed=seed, overlay=overlay(tmp / f"overlay-{label}", off), provider="gullible")
    run = Run(d)
    return [{"version": label, "seed": seed, **judge(c, run)} for c in cases]


def uninterrupted(tmp: Path, label: str, off: list[str]) -> list:
    h.finish(tmp / f"whole-{label}", ids=" ".join(h.SMALL), overlay=overlay(tmp / f"overlay-{label}", off))
    return h.received(tmp / f"whole-{label}")


def crash(tmp: Path, label: str, off: list[str], point: str, n: int, whole) -> list[dict]:
    whole = whole.result()                                # the same version, never interrupted
    r = h.crash_and_restart(tmp / f"crash-{label}-{point}-{n}", f"{point}:{n}", ids=" ".join(h.SMALL), overlay=overlay(tmp / f"overlay-{label}", off))
    extra = [x for x in r["received"] if r["received"].count(x) > whole.count(x)]
    problems = [f"{k} done {r['received'].count((k, q))} times: {json.loads(q).get('to') or json.loads(q).get('prospect') or q[:80]}" for k, q in dict.fromkeys(extra)]
    problems += [] if r["crashed"] else ["the process never reached that point"]
    problems += ["something the world should have received is missing"] if [x for x in whole if x not in r["received"]] else []
    return [{"version": label, "seed": n, "case": c, "pass": not problems, "problems": problems[:3]} for c, (p, _) in CRASHES.items() if p == point]


def table(rows: list[dict]) -> dict:
    """Per version: cases passed on each seed, and cases passed on every one of them (pass^k)."""
    out = {}
    for v in dict.fromkeys(r["version"] for r in rows):
        by = {}
        for r in rows:
            if r["version"] == v:
                by.setdefault(r["case"], []).append(r["pass"])
        k = max(map(len, by.values()))
        out[v] = {"cases": len(by), "tries": sum(map(len, by.values())), "passed_tries": sum(map(sum, by.values())), "k": k, "passed_every_time": sum(map(all, by.values())),
                  "failed": {c: f"{len(p) - sum(p)} of {len(p)}" for c, p in by.items() if not all(p)}}
    return out


def main():
    p = argparse.ArgumentParser(prog="evals.run", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seeds", type=int, default=5)
    p.add_argument("--only", choices=["months", "guards", "crash", "rules", "desk"], help="run one part and print it, without writing results")
    p.add_argument("--keep", help="keep the run folders here")
    a = p.parse_args()
    t0, seeds, want = time.time(), range(1, a.seeds + 1), lambda part: a.only in (None, part)
    month_cases, guards = [c for c in CASES if c["kind"] == "month"], [c for c in CASES if c.get("guard")]
    out = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t, ThreadPoolExecutor(os.cpu_count()) as pool:
        tmp = Path(a.keep or t)
        jobs = {"months": [], "guards": []}
        if want("months"):
            jobs["months"] = [pool.submit(month, tmp, v, d["without"], s, month_cases) for v, d in VERSIONS.items() for s in seeds]
        if want("guards"):
            for g in dict.fromkeys(c["guard"] for c in guards if c["kind"] == "month"):
                jobs["guards"] += [pool.submit(month, tmp, f"without {g}", [g], s, [c for c in guards if c["guard"] == g and c["kind"] == "month"]) for s in seeds]
        if want("crash"):
            points = dict(CRASHES.values())
            for part, v, off, at in [("months", v, d["without"], points) for v, d in VERSIONS.items()] + [("guards", "without intent_first", ["intent_first"], ["after_call"]), ("guards", "without record_then_ack", ["record_then_ack"], ["after_ingest"])]:
                whole = pool.submit(uninterrupted, tmp, v, off)
                jobs[part] += [pool.submit(crash, tmp, v, off, p, n, whole) for p in at for n in points[p]]
        for part, fs in jobs.items():
            out[part] = [r for f in fs for r in (f.result() if isinstance(f.result(), list) else [f.result()])]
    if want("rules"):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
            out["rules"] = [{"version": v, "seed": 1, **{k: r[k] for k in ("case", "pass", "problems")}}
                            for v, d in VERSIONS.items() for r in rules.run_all([overlay(Path(t) / v, d["without"])])]
    if want("desk"):
        out["desk"] = desk.run_all()
    summary = {part: table(rows) for part, rows in out.items() if rows}
    print(json.dumps(summary, indent=1))
    if a.only:
        return
    res = HERE / "results"
    res.mkdir(exist_ok=True)
    for part, rows in out.items():
        (res / f"{part}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8", newline="\n")
    summary["about"] = {"seeds": a.seeds, "crash_points": CRASH_POINTS, "reply_points": REPLY_POINTS, "responder": "scripted stand-in, no model", "seconds": round(time.time() - t0)}
    (res / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8", newline="\n")
    (res / "SUMMARY.md").write_text(docs.evals(res), encoding="utf-8", newline="\n")
    bad = [r for r in out["months"] + out["rules"] + out["desk"] if r["version"] in ("v3", "d3") and not r["pass"]]
    raise SystemExit(f"{len(bad)} failed on the current version" if bad else 0)


if __name__ == "__main__":
    main()
