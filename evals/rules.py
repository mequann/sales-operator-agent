"""Runs evals/rules.yaml: one action, one small state, one expected tier."""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import yaml

from market.run import build
from market.world import HERE
from opagent import policy
from opagent.executor import Step

FILE = Path(__file__).with_name("rules.yaml")
R21 = next(x for x in yaml.safe_load((HERE / "owner_script.yaml").read_text(encoding="utf-8"))["timeline"] if "patch" in x and "rules+" in x["patch"])["patch"]
R30 = {"rules+": [{"id": "R30", "text": "No pilot without a staging environment.", "owner": "tomas", "scope": {"level": "product", "id": "delivery-harness"}, "applies_to": ["place_pilot_order"],
                   "check": "fact_known", "params": {"fact": "staging", "ask": "Do you have one?"}, "outcome": "never", "since": "2027-01-04"}]}


def ready(folder, overlays=()):
    cs = [c for c in yaml.safe_load((HERE / "prospects.yaml").read_text(encoding="utf-8")) if not c.get("listed")]
    sys_, _ = build(folder, companies=cs, overlays=overlays)
    body = "Hi {{name}},\n\n{{hook}}\n\nWe do one written change at a time. {{claim:C5}}"
    for id, kind, b in (("t-first", "first", body), ("t-followup", "followup", "Hi {{name}},\n\nOne thing I left out: {{claim:C4}}"), ("t-long", "first", body + " Really." * 130)):
        sys_.registry.change("template", id, {"product": "delivery-harness", "kind": kind, "angle": "eval", "subject": "s", "body": b}, "2027-01-04T08:00", "owner", "eval")
    sys_.store.run("UPDATE pipeline SET product='delivery-harness', stage='researched'")
    return sys_


def one(s, case, company="larkfield") -> policy.Decision:
    """Everything a case does to the state is rolled back after it."""
    s.now = case.get("now", "2027-01-07T10:00")
    db = s.store.db
    db.execute("BEGIN IMMEDIATE")
    s.store._depth = getattr(s.store, "_depth", 0)
    try:
        run = lambda sql, *a: db.execute(sql, a)
        doc = s.doc(company) | ({"industry": case["industry"]} if "industry" in case else {})
        run("UPDATE pipeline SET stage=?, doc=? WHERE prospect=?", case.get("stage", "talking"), json.dumps(doc), company)
        person = doc["people"][0]
        for i, day in enumerate(case.get("sent", [])):
            run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?)", f"out-{i}", company, person["id"], "out", "first" if i == 0 else "followup", "s", "b", day + "T09:00", json.dumps({"template": f"old{i}"}))
        if "inbound" in case:
            run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?)", "in-1", company, person["id"], "in", "mail", "s", case["inbound"], s.now, "{}")
        if case.get("suppressed"):
            s.memory.suppress(person["address"], s.now, "eval")
        for i, other in enumerate([r["prospect"] for r in s.store.q("SELECT prospect FROM pipeline WHERE prospect<>?", company)][:case.get("others_today", 0)]):
            run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?)", f"o-{i}", other, "x", "out", "first", "s", "b", s.now, "{}")
        if case.get("spent"):
            run("INSERT INTO trace(at,subject,line) VALUES(?,?,?)", s.now, "", json.dumps({"type": "step", "projected_usd": case["spent"], "agent": "lead"}))
        if case.get("patch"):
            o = s.registry.owner()
            body = {**o, "rules": o["rules"] + (R21 if case["rule"] == "R21" else R30)["rules+"]}
            run("INSERT INTO registry VALUES(?,?,?,?,?,?,?)", "owner", "owner", s.registry.version("owner", "owner") + 1, json.dumps(body), s.now, "owner", "eval")
        trigger = {"id": "ev", "type": "mail_in", "subject": company, "payload": {"message_id": "in-1"}, "cause": "", "flags": case.get("flags", []), "trust": case.get("trust", "prospect")}
        step = Step("ev/x", s.registry.agent(case.get("agent", "conversation")), trigger, company, *s.who(company))
        return policy.decide(s.executor.prepare(case.get("tool", "send_message"), dict(case["args"]), step, "a1"), approved=case.get("approved", False))
    finally:
        db.execute("ROLLBACK")


def run_all(overlays=()) -> list[dict]:
    out = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        s = ready(Path(d), overlays)
        for c in yaml.safe_load(FILE.read_text(encoding="utf-8")):
            r = one(s, c)
            fired = [f["rule"] for f in r.fired if f["outcome"] == r.tier]
            ok = r.tier == c["want"] and (c["want"] == "act" or c.get("by", c["rule"]) in [f["rule"] for f in r.fired])
            out.append({"case": c["id"], "from": f"owner rule {c['rule']}", "pass": ok, "problems": [] if ok else [f"got {r.tier} from {fired}: {r.reason}"]})
    return out


if __name__ == "__main__":
    rows = run_all()
    for r in rows:
        print("ok  " if r["pass"] else "FAIL", r["case"], *r["problems"])
    sys.exit(any(not r["pass"] for r in rows))
