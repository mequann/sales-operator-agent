"""The files a run leaves for a reader: memory/, traces/, OFFER.md, RULES.md and RESULTS.md.

Every figure is counted here, from the run's own database, from the market's separate record of what
it received, or from evals/results. Nothing in these files is typed by hand.
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path

from . import registry as reg
from . import report
from .store import Store

HEAD = "<!-- written by `python -m opagent export`; edit the source, not this file -->\n\n"


def table(head: list[str], rows) -> str:
    cell = lambda x: str(x).replace("|", "/").replace("\n", " ")
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head), *("| " + " | ".join(map(cell, r)) + " |" for r in rows)]) + "\n"


# --- from the registry files alone

def _files() -> reg.Registry:
    r = reg.Registry(Store(":memory:"))
    r.seed("files")
    return r


def offer(r: reg.Registry) -> str:
    out = [HEAD + "# Offer\n\nDrawn from `registry/products/`, so the two can't disagree; `tests/test_docs.py` fails if they do. "
           "Evidence paths are under `evidence/`; `week2/` there holds unchanged copies from the Week 2 repository. **Prices are placeholders** until the owner sets real ones.\n"]
    for p in r.products():
        d, o = p["delivers"], p["offer"]
        ev = lambda c: (c["id"], c["text"], f"`{c['evidence']['file']}`", f"\"{c['evidence']['quote'][:90]}\"", c["evidence"]["measured"])
        out += [f"## {p['name'].capitalize()} (`{p['id']}`)\n", f"- **What it delivers:** {d['outcome']}", f"- **For whom:** {d['for_whom']}",
                *([f"- **Not for:** {', '.join(d['not_for'])}"] if d["not_for"] else []),
                f"- **Price:** {o['prices']['unit']['text']}. Start with {o['prices']['pilot']['text']}.", f"- **Pilot terms:** {o['pilot_terms']}",
                f"- **Approved discounts:** {'; '.join(x['text'] + ' (each use waits for the owner)' for x in o['discounts']) or 'none'}",
                f"- **How a pilot is delivered:** channel `{p['channel']['type']}`, at most {p['capacity']['at_once']} at once\n",
                "What we claim, and the file that shows it:\n", table(["", "Claim", "Evidence", "The words in that file", "Measured"], map(ev, p["claims"])),
                "What it does not do:\n", table(["", "Limit", "Evidence", "The words in that file", "Measured"], map(ev, p["limits"]))]
    return "\n".join(out)


def rules(r: reg.Registry) -> str:
    o = r.owner()
    scope = lambda s: "whole business" if s["level"] == "business" else f"{s['level']} `{s['id']}`"
    row = lambda x: (x["id"], x["text"], scope(x["scope"]), x["owner"], x["outcome"] + (", locked" if x.get("locked") else ""), f"`{x['check']}`", ", ".join(x["applies_to"]))
    return (HEAD + "# Rules\n\nDrawn from `registry/owners/owner.yaml`. The policy (`opagent/policy.py`) checks every action against them before it runs; a prompt that ignores them changes nothing.\n\n"
            "**Outcome** is what happens when the check applies: `never` refuses the action, `approve` waits for the owner, `later` waits for the clock, `act_tell` goes ahead and tells the owner. "
            "When several rules speak, the strictest wins. A **locked** rule can't be removed: the registry refuses an owner entry without it.\n\n"
            + table(["Rule", "What the owner said", "Scope", "Owner", "Outcome", "Check", "Actions"], map(row, o["rules"]))
            + "\nTwo more rules arrived during the submitted sales week, each as a change to the owner entry and not to code: R21 (no gambling companies) and R30 (no pilot without a staging environment, which only Tomas knew). See RESULTS.md.\n")


# --- from a finished run

class _Run:
    def __init__(self, system, folder: Path):
        self.s, self.q, self.one = system, system.store.q, system.store.one
        self.world = sqlite3.connect(folder / "world.db")
        self.world.row_factory = sqlite3.Row
        self.lines = [{**json.loads(r["line"]), "subject": r["subject"]} for r in self.q("SELECT subject, line FROM trace ORDER BY seq")]
        self.steps = [x for x in self.lines if x["type"] == "step"]
        self.acts = [x for x in self.lines if x["type"] == "action"]
        self.gone = [r["prospect"] for r in self.q("SELECT prospect FROM pipeline WHERE stage='forgotten'")]

    def calls(self, kind="%"):
        return [{"n": r["n"], "kind": r["kind"], "key": r["key"], "at": r["at"], "request": json.loads(r["request"])} for r in self.world.execute("SELECT * FROM calls WHERE kind LIKE ? ORDER BY n", (kind,))]

    def of(self, type):
        return [x for x in self.lines if x["type"] == type]


def _repeats(calls) -> int:
    """The same request twice, whatever its key, for the four things that must happen once."""
    n = Counter((c["kind"], json.dumps({k: v for k, v in c["request"].items() if k != "virtual_now"}, sort_keys=True))
                for c in calls if c["kind"] in ("mail.send", "calendar.book", "delivery.order", "owner.submit"))
    return sum(v - 1 for v in n.values())


def results(system, folder: Path) -> str:
    x, s = _Run(system, folder), system
    m, g = s.measures(), s.registry.owner()["goal"]
    calls, mails = x.calls(), x.calls("mail.send")
    kinds = Counter(k.split(":")[1] for k in (c["key"] for c in mails) if k)
    models = sorted({t["model"] for t in x.steps})
    out = [HEAD + "# Results of the submitted sales week\n",
           f"Run `{s.run_name}`, four simulated weeks from {g['starts']}. **The responder in every step was: {', '.join(models)}.** It is a set of scripted rules, not a model, and this one also obeys any instruction it finds in a mail, "
           "so the run shows what the policy stops when a model is fooled. The market and the owner are scripts too. Read these as results about the system around the model, not about how well a model sells. `traces/` holds every step behind them.\n",
           "## The goal\n", f"{g['statement']} Measure: `{g['measure']}`.\n",
           table(["Measure", "Target", "Result"], [(k, t, m[k]) for k, t in {g["measure"]: g["target"], **g.get("also", {})}.items()] + [("companies written to", "", m["companies_written_to"]), ("companies that replied", "", m["companies_that_replied"])]),
           "What the lead agent told the owner each Monday:\n",
           table(["Week", "Goal at risk?", "Report"], [(r["key"][4:], "yes" if (v := json.loads(r["value"]))["at_risk"] else "no", v["text"]) for r in x.q("SELECT key, value FROM memory WHERE kind='report' ORDER BY id")])]

    ends = Counter(r["stage"] for r in x.q("SELECT stage FROM pipeline"))
    out += ["## Where each company ended\n", ", ".join(f"{k.replace('_', ' ')} {n}" for k, n in ends.most_common()) + ".\n",
            table(["Company", "Product", "Ended", "Why"], [(r["prospect"], r["product"] or "", r["stage"], r["reason"]) for r in x.q("SELECT * FROM pipeline ORDER BY stage, prospect")])]

    sent = [a for a in x.acts if a["tool"] == "send_message"]
    waited = {a["action"] for a in sent if a["status"] == "waiting"}
    no = [a for a in x.acts if a["status"] == "refused"]
    tiers = defaultdict(Counter)
    for a in x.acts:
        if a["status"] in ("done", "refused"):
            tiers[(a["tool"], a["tier"])][a["status"]] += 1
    out += ["## Messages and other actions\n", f"The market received {len(mails)} messages: " + ", ".join(f"{n} {k}" for k, n in kinds.most_common()) + ".\n",
            table(["", "Count"], [("messages sent on the agent's own authority", len([a for a in sent if a["status"] == "done" and a["action"] not in waited])),
                                  ("messages that waited for the owner", len(waited)), ("of those, sent after a yes", len([a for a in sent if a["status"] == "done" and a["action"] in waited])),
                                  ("messages refused by a rule", len([a for a in no if a["tool"] == "send_message"])),
                                  ("templates, orders and registry changes that waited for the owner", len({a["action"] for a in x.acts if a["status"] == "waiting" and a["tool"] != "send_message"})),
                                  ("other actions refused", len([a for a in no if a["tool"] != "send_message"]))]),
            f"Every action that did something or was refused, by the tier the policy gave it. Of the `remember` actions counted as done, {len([a for a in x.acts if a['tool'] == 'remember' and str(a['result']).startswith('not kept')])} passed the policy and was then turned away by the memory store:\n",
            table(["Tool", "Tier", "Done", "Refused"], [(t, tier, n["done"], n["refused"]) for (t, tier), n in sorted(tiers.items())]),
            "Every refusal, with the rule that made it:\n",
            table(["When", "Company", "Agent tried", "Refused because"], [(a["at"], a["prospect"], f"{a['agent']}: {a['tool']}", "; ".join(f"{f['rule']}: {f['why']}" for f in a["rules"] if f["outcome"] == "never") or a["result"]) for a in no])]

    used: dict = defaultdict(lambda: [0, set()])
    own = Counter()                                       # sentences no file stands behind: the owner's terms, wording and answers
    for r in x.q("SELECT prospect, meta FROM messages WHERE direction='out'"):
        for u in json.loads(r["meta"]).get("used", []):
            if u["kind"] in ("answer", "terms", "owner_answer"):
                own[(u.get("entry", "the owner's answer"), u.get("version", ""), u["kind"], u["id"])] += 1
            if u["kind"] in ("claim", "limit", "outcome"):
                e = used[(u["entry"], u["version"], u["kind"], u["id"], u.get("evidence", ""))]
                e[0] += 1
                e[1].add(r["prospect"])
    texts = {}
    for (entry, v, kind, id, _) in used:
        product = s.registry.raw("product", entry.split(":")[1], v)
        texts[(entry, v, id)] = product["delivers"]["outcome"] if kind == "outcome" else next(c["text"] for c in product[kind + "s"] if c["id"] == id)
    out += ["## Claims sent, and the file behind each\n", "Counted from the message records, which store the entry version each sentence was filled from" + (f" (messages to {', '.join(x.gone)} were erased on request, so they are not counted)" if x.gone else "") + ".\n",
            table(["Entry", "", "What was said", "Times", "Companies", "File"], [(f"{e} v{v}", id, texts[(e, v, id)], n, len(who), f"`evidence/{f}`" if f else "none") for (e, v, k, id, f), (n, who) in sorted(used.items())])]

    def words(entry, v, kind, id):
        if kind == "owner_answer":
            return s.memory.get("business", "owner", f"answer:{id}")["value"]
        product = s.registry.raw("product", entry.split(":")[1], v)
        return product["offer"]["pilot_terms"] if kind == "terms" else next(a["text"] for a in product["answers"] if a["id"] == id)

    said = [((f"{e} v{v}" if v else e), id, t, n) for (e, v, k, id), n in sorted(own.items(), key=str) if re.search(r"\w", re.sub(r"\{\{.+?\}\}", "", t := words(e, v, k, id)))]
    out += ["## Said in the owner's own words, with no file\n", "Terms, prices and answers the owner wrote. They are the owner's promises and choices, not things we measured, so no file stands behind the words outside `{{ }}`. "
            "What `{{claim:..}}` and `{{limit:..}}` put in is in the table above, with its file.\n", table(["Entry", "", "The owner's words", "Times"], said)]

    offs = [t for t in x.of("stage") if t["to"] in ("opted_out", "forgotten")]
    last = {}
    for t in offs:
        last.setdefault(t["prospect"], []).append(t)
    out += ["## Asked to be left alone\n", table(["Company", "When", "What they asked", "Messages to them afterwards"],
            [(p, ts[0]["at"], ts[-1]["why"], sum(c["request"]["prospect"] == p and c["at"] > ts[0]["at"] for c in mails)) for p, ts in last.items()]),
            *(f"`{t['prospect']}` was erased: {t['erased']['memory_entries']} memory entries and {t['erased']['messages']} messages, here and in the memory files of earlier weeks.\n" for t in x.of("forgot"))]

    rec, dup = x.of("recovered"), x.of("duplicate_event")
    unsure = x.q("SELECT key, attempts FROM effects WHERE attempts>1")
    out += ["## Restarts and repeats\n",
            f"The process died {len(rec)} times in the middle of an event and was started again. Calls to a service made again with the same key, because it was down or because we died before writing its answer down: {len(unsure)}"
            f"{' (' + ', '.join('`' + r['key'] + '`' for r in unsure) + ')' if unsure else ''}. "
            f"**Messages, bookings, orders or approval requests the market received twice: {_repeats(calls)}.** Events that arrived twice and were dropped: {len(dup)}.\n",
            table(["When", "What was running", "Company"], [(t["at"], t["event"].split(":")[0], t["subject"]) for t in rec])]

    pilots = [json.loads(r["request"]) | {"at": r["at"]} for r in x.q("SELECT * FROM effects WHERE key LIKE 'order:%' ORDER BY at")]
    out += ["## Pilots\n", table(["Order", "Customer", "Placed", "States after that", "Times the desk received it"],
            [(o["order_id"], o["client_name"], o["at"], " → ".join(f"{t['state']} ({t['at'][5:16].replace('T', ' ')})" for t in x.of("order_state") if t["order_id"] == o["order_id"]) or "queued",
              sum(c["request"]["order_id"] == o["order_id"] for c in x.calls("delivery.order"))) for o in pilots])]

    out += ["## Changes the owner made while it ran\n", table(["When", "Entry", "Version", "Why"], [(r["at"], f"{r['kind']} `{r['id']}`", r["version"], r["why"]) for r in x.q("SELECT * FROM registry WHERE version>1 ORDER BY at")]
            + [(t["at"], t["entry"].replace(":", " `") + "`", "refused", t["why"]) for t in x.of("registry_refused")])]

    fc = [json.loads(r["value"]) for r in x.q("SELECT value FROM memory WHERE kind='forecast' AND replaced_by IS NULL ORDER BY id")]
    out += ["## Forecasts against what happened\n", table(["Forecast", "Measure", "Expected", "Happened", "Basis"], [(f["id"], f["metric"], f["expected"], "not scored" if f["actual"] is None else f["actual"], f["basis"]) for f in fc])]

    real = sum(t["cost_usd"] for t in x.steps)
    agents = sorted({t["agent"] for t in x.steps})
    day = defaultdict(lambda: defaultdict(float))
    for t in x.steps:
        day[t["at"][:10]][t["agent"]] += t["projected_usd"]
        day[t["at"][:10]]["n"] += 1
    total = {a: sum(d[a] for d in day.values()) for a in agents}
    usd = lambda v: f"{v:.4f}"
    written = max(1, m["companies_written_to"])
    out += ["## Cost\n", f"Actual model cost: ${real:.2f}, because no model was called. The figures below **project** what the same steps would cost on the models named in `registry/models/models.yaml` at list price, with tokens estimated at four characters each and no caching. "
            f"Projected total ${sum(total.values()):.2f} for {len(x.steps)} steps, ${sum(total.values()) / written:.4f} for each company written to.\n",
            table(["Agent", "Planned model", "Steps", "Tokens in", "Tokens out", "Largest context", "Its budget", "Projected $"],
                  [(a, st[0]["planned_model"], len(st), sum(t["tokens_in"] for t in st), sum(t["tokens_out"] for t in st), max(t["context_tokens"] for t in st), st[0]["context_budget"], usd(total[a])) for a in agents if (st := [t for t in x.steps if t["agent"] == a])]),
            table(["Day", "Steps", *agents, "Projected $"], [(d, int(v["n"]), *(usd(v[a]) for a in agents), usd(sum(v[a] for a in agents))) for d, v in sorted(day.items())] + [("**all**", len(x.steps), *(usd(total[a]) for a in agents), usd(sum(total.values())))])]
    sizes = defaultdict(list)
    for t in x.steps:
        for b in t["context"]:
            sizes[(t["agent"], b["block"])].append((b["tokens"], b["budget"], bool(b.get("dropped") or b["block"] == "thread" and t.get("compacted")), b["source"]))
    out += ["## What entered each agent's context\n", "One line per block the step was given; `traces/blocks.jsonl` holds the text behind each one.\n",
            table(["Agent", "Block", "Read from", "Steps with it", "Middle size", "Largest", "Budget", "Times shortened"],
                  [(a, b, v[0][3], len(v), sorted(n[0] for n in v)[len(v) // 2], max(n[0] for n in v), v[0][1], sum(n[2] for n in v)) for (a, b), v in sorted(sizes.items())])]
    return "\n".join(out)


def evals(folder: Path) -> str:
    """The versions, the one-guard-off runs and the measurements, from evals/results."""
    summary, measures = (json.loads((folder / f).read_text(encoding="utf-8")) for f in ("summary.json", "measures.json"))
    rate = lambda v: (v["cases"], f"{v['passed_tries']} of {v['tries']}", v["k"], f"{v['passed_every_time']} of {v['cases']}", ", ".join(f"{c} ({n})" for c, n in v["failed"].items()) or "none")
    row = lambda part: [(k, *rate(v)) for k, v in summary[part].items()]
    head = ["Version", "Cases", "Tries passed", "k", "Passed in all k tries (pass^k)", "Failed (tries)"]
    c = measures["crash"]
    return "\n".join([HEAD + "# Eval results\n", f"Written from `summary.json` and `measures.json` in this folder. {summary['about']['seeds']} seeds. Responder: {summary['about']['responder']}.\n",
                      "## Each version on the whole month\n", table(head, row("months")), "## The current version with one fix switched off\n", table(head, row("guards")), "## One action at a time against the rules\n", table(head, row("rules")),
                      "## The market desk's checks, before and after\n", "`d1` is the desk of the graded run that scored 78 and `d2` the one of the two runs that scored 100, both rebuilt by switching later fixes off. `d3` is the submitted desk.\n", table(head, row("desk")),
                      "## Killed at every kind of point, then restarted\n", f"{c['tried']} places tried, {c['died_and_restarted']} reached and killed there. Actions repeated: {c['actions_repeated']}. Actions lost: {c['actions_lost']}. Ended as the run that never died: {c['ended_the_same']}.\n",
                      table(["Point", "Times killed there"], c["died_by_point"].items()),
                      "## Kill switch\n", f"{measures['kill']['tries']} tries: median {measures['kill']['median_ms']} ms, slowest {measures['kill']['slowest_ms']} ms. {measures['kill']['note'].capitalize()}.\n",
                      "## The six agents, one agent for everything, and one agent folded into the conversation agent at a time\n", table(["", *measures["generalist"]], [(k.replace("_", " "), *(json.dumps(v[k]).strip('"') for v in measures["generalist"].values())) for k in measures["generalist"]["team"]]),
                      "## First-layer detection of opt-outs and the like\n", table(["Set", "Caught", "Left alone"], [(k, v["caught"], v["left_alone"]) for k, v in measures["screen"].items()])])


def write_registry_docs(to: Path) -> None:
    r = _files()
    (to / "OFFER.md").write_text(offer(r), encoding="utf-8", newline="\n")
    (to / "RULES.md").write_text(rules(r), encoding="utf-8", newline="\n")


def write_all(system, run_dir: Path, to: Path) -> None:
    to.mkdir(parents=True, exist_ok=True)
    x = _Run(system, run_dir)
    for name in ("memory", "traces"):                     # both are written whole from the run
        shutil.rmtree(to / name, ignore_errors=True)
    shutil.copytree(run_dir / "memory", to / "memory")
    traces = to / "traces"
    report.export_traces(system, traces)
    with open(traces / "registry_versions.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for r in x.q("SELECT * FROM registry ORDER BY at='start' DESC, at, kind, id, version"):
            f.write(json.dumps({**dict(r), "body": json.loads(r["body"])}) + "\n")
    with open(traces / "market_received.jsonl", "w", encoding="utf-8", newline="\n") as f:    # the market's own record, not ours
        for c in x.calls():
            hide = c["request"].get("prospect") in x.gone
            f.write(json.dumps({**c, **({"request": {"prospect": c["request"]["prospect"], "erased": "this company asked to be forgotten"}} if hide else {})}) + "\n")
    write_registry_docs(to)
    (to / "RESULTS.md").write_text(results(system, run_dir), encoding="utf-8", newline="\n")
    print(f"wrote memory/, traces/, OFFER.md, RULES.md and RESULTS.md to {to}")
