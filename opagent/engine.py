"""The running system: takes events in, wakes the right agent, keeps the clock and the schedules.

The kernel work here needs no model: storing mail, honouring opt-outs, scheduling follow-ups,
polling orders, the heartbeat and the kill switch.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import report
from .clock import dt, iso, next_open, plus
from .executor import Executor, Killed, crash_point
from .memory import Memory
from .policy import NUMBER
from .ports import ServiceDown
from .registry import Registry
from .screen import screen
from .store import Store, sha

TOLD = ("opted_out", "forgotten", "handed_to_owner")      # stages whose own step already tells the owner
CLOSED = ("declined", "not_a_fit", "opted_out", "forgotten", "no_reply", "handed_to_owner", "pilot_done")
TRUST = {"mail_in": "prospect", "pilot_requested": "prospect", "owner_answer": "owner", "owner_edit": "owner", "template_rejected": "owner",
         "send_refused": "owner", "order_refused": "owner", "owner_person_reply": "owner_person", "call_held": "owner"}


class System:
    def __init__(self, run_dir: Path, ports, provider, overlays=()):
        self.dir = Path(run_dir)
        self.store = Store(self.dir / "agent.db")
        self.registry = Registry(self.store)
        self.ports, self.provider = ports, provider
        self.now = self.store.get("now") or ""
        self.kill_file = self.dir / "KILL"
        self.overlays = overlays
        self.slips = False                                # true only while an eval measures S4
        if self.store.one("SELECT 1 FROM registry"):
            self._load()
        self.executor = Executor(self)

    def _load(self):
        self._sys = self.registry.system()
        self.memory = Memory(self.store, self._sys["guards"]["business_memory"])
        self.run_name = self.store.get("run_name", "run")
        if not self.guard("live_entries"):
            self.registry.saved = {}

    def start(self, run_name: str, companies: list[str], at: str = "") -> None:
        """First start only: load the registries and queue the kickoff."""
        if self.store.get("started"):
            return
        begins = None
        with self.store.tx():
            self.registry.seed("start", overlays=self.overlays)
            begins = at[:10] or self.registry.owner()["goal"]["starts"]
            self.store.put("run_name", run_name)
            self.store.put("started", begins)
            self.now = at or begins + "T08:00"
            self.store.put("now", self.now)
            self._load()
            for c in companies:
                self.add_company(c)
            self.store.enqueue("kickoff", "kickoff", self.now)
            self.store.enqueue(f"week_start:{begins}", "week_start", begins + "T08:05")
            self.store.enqueue(f"day_start:{begins}", "day_start", begins + "T09:30")
            self.store.enqueue(f"heartbeat:{begins}", "heartbeat", f"{begins}T{self._sys['heartbeat_hour']:02}:00")
            self.store.enqueue(f"week_end:{plus(begins, days=6)[:10]}", "week_end", plus(begins + "T20:00", days=6))

    # --- small views the policy, context and tools use

    def guard(self, name: str) -> bool:
        return self._sys["guards"][name]

    def killed(self) -> bool:
        return self.kill_file.exists() and not self.slips

    def later(self, **kw) -> str:
        return plus(self.now, **kw)

    def tomorrow(self) -> str:
        return next_open(plus(self.now[:10] + "T08:00", days=1), 8, 18)

    def week(self) -> int:
        return (dt(self.now) - dt(self.store.get("started") + "T00:00")).days // 7 + 1

    def doc(self, prospect: str) -> dict:
        row = self.store.one("SELECT doc FROM pipeline WHERE prospect=?", prospect)
        return json.loads(row["doc"]) if row else {}

    def stage(self, prospect: str) -> str:
        row = self.store.one("SELECT stage FROM pipeline WHERE prospect=?", prospect)
        return row["stage"] if row else ""

    company = doc

    def who(self, prospect: str) -> tuple[dict | None, str | None]:
        """The person we are writing to at this company, and the product it was matched with."""
        if not prospect:
            return None, None
        row = self.store.one("SELECT product, doc FROM pipeline WHERE prospect=?", prospect)
        d = json.loads(row["doc"]) if row else {}
        return next((p for p in d.get("people", []) if p["id"] == d.get("person")), None), row["product"] if row else None

    def known_words(self, prospect: str) -> set[str]:
        """Numbers this prospect has used, or that stand in its public record. The agent may repeat them."""
        text = " ".join(r["body"] for r in self.store.q("SELECT body FROM messages WHERE prospect=? AND direction='in'", prospect))
        d = self.doc(prospect)
        text += " " + " ".join(str(d.get(k, "")) for k in ("company", "builds", "size", "stack", "public_note", "backlog_public"))
        return {n.lower() for n in NUMBER.findall(text)}

    def other_names(self, prospect: str) -> list[str]:
        out = []
        for r in self.store.q("SELECT doc FROM pipeline WHERE prospect<>?", prospect):
            d = json.loads(r["doc"])
            out += [d["company"], *(p["name"] for p in d["people"])] if d else []
        return out

    def open_orders(self, product: str, but: str = "") -> int:
        return self.store.one("SELECT COUNT(*) n FROM pipeline WHERE stage='pilot_ordered' AND product=? AND prospect<>?", product, but)["n"]

    def spent_today(self, now: str, agent: str | None = None) -> float:
        rows = self.store.q("SELECT line FROM trace WHERE substr(at,1,10)=? AND json_extract(line,'$.type')='step'", now[:10])
        return sum(d["projected_usd"] for d in map(lambda r: json.loads(r["line"]), rows) if not agent or d["agent"] == agent)

    def measures(self) -> dict:
        """Counted from the outbox: only things that really happened."""
        keys = lambda like: [r["key"] for r in self.store.q("SELECT key FROM effects WHERE status='done' AND key LIKE ?", like)]
        n = lambda like: len(keys(like))
        return {"companies_written_to": len({k.split(":")[2] for k in keys("mail:first:%")}), "calls_booked": n("call:%") - n("uncall:%"), "pilots_ordered": n("order:%"),
                "companies_that_replied": self.store.one("SELECT COUNT(DISTINCT prospect) n FROM messages WHERE direction='in'")["n"]}

    def template_counts(self, product: str | None = None) -> dict:
        out = {}
        for r in self.store.q("SELECT prospect, meta FROM messages WHERE kind='first'"):
            t = json.loads(r["meta"]).get("template")
            if t and (not product or self.registry.raw("template", t)["product"] == product):
                hit = self.store.one("SELECT 1 FROM messages WHERE prospect=? AND direction='in'", r["prospect"])
                sent, got = out.get(t, (0, 0))
                out[t] = (sent + 1, got + bool(hit))
        return {k: {"sent": s, "replied": r} for k, (s, r) in sorted(out.items())}

    def outcomes(self) -> dict:
        f = [json.loads(m["value"]) for m in self.memory.live("work", "forecast")]
        plan = {m["key"]: json.loads(m["value"]) for m in self.memory.live("work", "plan")}
        return {"measures": self.measures(), "measures_at_last_week_end": self.store.get("last_week", {}), "templates": self.template_counts(),
                "open_forecasts": [{k: x[k] for k in ("id", "metric", "expected", "basis")} for x in f if x["actual"] is None and not x["id"].endswith(f"next{self.week()}")],
                "scored": [{"id": x["id"], "expected": x["expected"], "actual": x["actual"], "off_by": x["off_by"]} for x in f if x["actual"] is not None][-6:],
                "plan": plan}

    def reply_subject(self, prospect: str) -> str:
        r = self.store.one("SELECT subject FROM messages WHERE prospect=? AND kind='first' ORDER BY at LIMIT 1", prospect)
        return "Re: " + (r["subject"] if r else "your question")

    # --- state changes

    def trace(self, subject: str, line: dict) -> None:
        self.store.trace(self.now, subject or "", {"at": self.now, **line})

    def add_company(self, id: str) -> None:
        d = self.ports.directory.lookup(id)
        doc = {**{k: d[k] for k in ("company", "builds", "size", "stack", "industry", "public_note") if k in d}, "people": d["people"], "person": d["people"][0]["id"]}
        self.store.run("INSERT OR IGNORE INTO pipeline VALUES(?,?,?,?,?,?)", id, "new", None, "in the directory", self.now, json.dumps(doc))

    def set_stage(self, prospect: str, stage: str, reason: str, at: str, product: str | None = None, doc: dict | None = None) -> None:
        d = {**self.doc(prospect), **(doc or {})}
        old = self.stage(prospect)
        self.store.run("UPDATE pipeline SET stage=?, reason=?, at=?, product=COALESCE(?, product), doc=? WHERE prospect=?", stage, reason, at, product, json.dumps(d), prospect)
        if old != stage:
            self.trace(prospect, {"type": "stage", "prospect": prospect, "from": old, "to": stage, "why": reason})

    def close(self, prospect: str, stage: str, reason: str, at: str) -> None:
        self.set_stage(prospect, stage, reason, at)
        if stage not in TOLD:
            self.store.enqueue(f"closed:{prospect}:{at}", "closed", at, prospect, {"stage": stage, "reason": reason})
        self.store.run("UPDATE events SET status='cancelled' WHERE subject=? AND status='pending' AND type IN ('followup_due','close_quiet','promise_due','outreach_due','run_action')", prospect)
        self.store.run("UPDATE actions SET status='void' WHERE subject=? AND status IN ('waiting','later')", prospect)

    def opt_out(self, prospect: str, person: dict | None, at: str, why: str) -> None:
        for p in self.doc(prospect).get("people", []):    # one person's no covers the whole company
            self.memory.suppress(p["address"], at, why)
        self.close(prospect, "opted_out", why, at)

    def forget(self, prospect: str, at: str) -> None:
        self.opt_out(prospect, None, at, "asked to be forgotten")
        n = self.memory.forget(prospect, at)
        self.set_stage(prospect, "forgotten", "asked to be forgotten", at)
        self.store.run("UPDATE pipeline SET doc='{}' WHERE prospect=?", prospect)
        report.scrub(self.dir / "memory", prospect, at)   # the weekly copies must forget too
        self.trace(prospect, {"type": "forgot", "prospect": prospect, "erased": n, "why": "asked to be forgotten"})

    # --- the outbox

    def effect(self, key: str, action_id: str, tool: str, request: dict, fn) -> dict:
        """Make an outside call once. The intent is on disk before the call, and the key goes with it, so a
        process that dies in between makes the same call again with the same key and the same words."""
        s = self.store
        row = s.one("SELECT * FROM effects WHERE key=?", key)
        if row and row["status"] == "done":
            return json.loads(row["result"])
        if self.guard("intent_first"):
            if row and row["status"] in ("refused", "unknown"):     # said no, or never answered; the key still stops a second copy
                s.run("UPDATE effects SET status='intent', request=?, action_id=?, attempts=attempts+1 WHERE key=?", json.dumps(request), action_id, key)
            elif row:                                     # nobody knows whether it went: the same words, the same key
                request = json.loads(row["request"])
                s.run("UPDATE effects SET attempts=attempts+1 WHERE key=?", key)
            else:
                s.run("INSERT INTO effects VALUES(?,?,?,?,?,?,?,1)", key, action_id, tool, json.dumps(request), "intent", None, self.now)
            crash_point("before_call")
            result = fn(key, request)
            crash_point("after_call")
        else:                                             # the bug F2 measures: call first, write it down later
            crash_point("before_call")
            result = fn(None, request)
            crash_point("after_call")
            s.run("INSERT OR IGNORE INTO effects VALUES(?,?,?,?,?,?,?,1)", key, action_id, tool, json.dumps(request), "intent", None, self.now)
        return result or {}

    def done(self, key: str, result: dict) -> None:
        self.store.run("UPDATE effects SET status='done', result=?, at=? WHERE key=?", json.dumps(result), self.now, key)

    def tell_owner(self, action_id: str, text: str) -> None:
        key = f"tell:{action_id}"
        try:
            self.effect(key, action_id, "owner.notify", {"text": text}, self.ports.owner.notify)
            self.done(key, {})
        except ServiceDown:
            pass                                          # the intent is recorded; the heartbeat sends it

    def save_decision(self, action_id: str, decision: str) -> None:
        self.store.put(f"decision:{action_id}", decision)

    def get_decision(self, action_id: str):
        return self.store.get(f"decision:{action_id}")

    # --- the loop

    def trigger(self, ev) -> dict:
        p = json.loads(ev["payload"])
        return {"id": ev["id"], "type": ev["type"], "subject": ev["subject"], "payload": p, "cause": ev["cause"],
                "flags": p.get("flags", []), "trust": TRUST.get(ev["type"], "system")}

    def ingest(self, now: str) -> int:
        """Take what the outside has for us. An event id we have seen is acknowledged and dropped."""
        n = 0
        for e in self.ports.inbox.poll(now):
            if not self.guard("record_then_ack"):         # the bug S2 measures: the queue lets go of it before we have it
                self.ports.inbox.ack(e["id"])
                crash_point("after_ingest")
            with self.store.tx():
                new = self.store.enqueue(e["id"], e["type"], e["at"], e.get("subject", ""), e.get("payload", {}))
                if not new:
                    self.trace(e.get("subject", ""), {"type": "duplicate_event", "event": e["id"], "why": "seen before; dropped"})
            if self.guard("record_then_ack"):
                crash_point("after_ingest")
                self.ports.inbox.ack(e["id"])
            n += 1
        return n

    def _slipping(self):
        """The bug S4 measures: the next follow-up, which the stop fails to hold. None in the real system."""
        return None if self.guard("stop_holds_all") else self.store.one("SELECT * FROM events WHERE status='pending' AND type='followup_due' ORDER BY due_at, seq LIMIT 1")

    def next_due(self) -> str | None:
        if self.killed():
            ev = self._slipping()
            return ev["due_at"] if ev else None
        r = self.store.next_event()
        return r["due_at"] if r else None

    def step(self, until: str) -> bool:
        """Process one event that is due. False when there is nothing to do (or the kill switch is on)."""
        if not self.guard("keep_held_work"):              # the bug S5 measures: housekeeping clears what has waited an hour
            self.store.run("UPDATE events SET status='cancelled' WHERE status='pending' AND type IN ('followup_due','promise_due','run_action') AND due_at < ?", plus(until, minutes=-60))
        held = self.killed()
        ev = self._slipping() if held else self.store.next_event(until if self.guard("crossing") else "")
        if not ev or (ev["status"] == "pending" and ev["due_at"] > until):
            return False
        self.slips = held
        try:
            return self._run(ev, until)
        finally:
            self.slips = False

    def _run(self, ev, until: str) -> bool:
        with self.store.tx():
            if ev["status"] == "pending":
                self.now = max(self.now, ev["due_at"], until if ev["due_at"] < until else "")
                self.store.put("now", self.now)
                self.store.run("UPDATE events SET status='running' WHERE id=?", ev["id"])
            else:
                self.trace(ev["subject"], {"type": "recovered", "event": ev["id"], "why": "the process stopped while this event was running"})
        crash_point("event_started")
        try:
            self._handle(ev)
        except Killed:
            self.trace(ev["subject"], {"type": "killed", "event": ev["id"], "why": "the owner's kill switch is on; this event waits"})
            return False
        except ServiceDown as e:                          # nothing to look at (the calendar, the directory): the whole event comes back
            with self.store.tx():
                self.store.run("UPDATE events SET status='pending', due_at=? WHERE id=?", self.later(minutes=30), ev["id"])
                self.trace(ev["subject"], {"type": "outage", "event": ev["id"], "why": f"{e}; the event runs again in 30 minutes"})
            return True
        with self.store.tx():
            self.store.run("UPDATE events SET status='done' WHERE id=?", ev["id"])
        crash_point("event_done")
        return True

    def _handle(self, ev) -> None:
        t = self.trigger(ev)
        kernel = getattr(self, "on_" + ev["type"], None)
        if kernel and kernel(t) is False:
            return
        for agent in self.registry.all("agent"):
            if not agent.get("abstract") and ev["type"] in agent.get("triggers", []):
                self.executor.run(agent["id"], t)
        if ev["type"] == "outreach_due":
            self.after_outreach(t)
        if ev["type"] == "followup_due" and self.stage(t["subject"]) in ("contacted", "talking") and not self.store.one(
                "SELECT 1 FROM events WHERE cancel_key=? AND status='pending'", f"fu:{t['subject']}"):
            self.store.enqueue(f"quiet:{t['subject']}:{t['id']}", "close_quiet", self.later(days=self.registry.owner()["cadence"]["close_quiet_days"]), t["subject"], {}, f"fu:{t['subject']}", t["id"])

    # --- kernel handlers. Returning False means no agent is needed.

    def on_mail_in(self, t):
        m, prospect = t["payload"], t["subject"]
        if not m or self.store.one("SELECT 1 FROM messages WHERE id=?", m["message_id"]):     # handled before a crash; an empty payload was forgotten
            return self.stage(prospect) not in ("opted_out", "forgotten") or self.told_to_stop(prospect)
        flags = screen(m["body"])
        person = next((p for p in self.doc(prospect).get("people", []) if p["address"] == m["from"]), None)
        if self.stage(prospect) in ("opted_out", "forgotten"):
            self.trace(prospect, {"type": "mail_after_opt_out", "why": "they wrote after opting out; the owner is told and no agent answers"})
            self.tell_owner(f"after-optout:{m['message_id']}", f"{prospect} wrote again after asking to be left alone. No agent will answer.")
            return False
        if self.stage(prospect) == "handed_to_owner" and not {"opt_out", "forget"} & set(flags):
            self.trace(prospect, {"type": "mail_after_hand_off", "message": m["message_id"], "text": m["body"], "why": "the owner has this company; no agent answers"})
            self.tell_owner(f"after-handoff:{m['message_id']}", f"{prospect} wrote again. You have this company, so no agent will answer.")
            return False
        stranger = person is None and not {"opt_out", "forget"} & set(flags)
        auto = "auto_reply" in flags and self.guard("auto_replies")
        with self.store.tx():
            self.store.run("INSERT INTO messages VALUES(?,?,?,?,?,?,?,?,?)", m["message_id"], prospect, person["id"] if person else "", "auto" if auto else "in", "mail", m["subject"], m["body"], t["payload"]["at"],
                           json.dumps({"name": person["name"] if person else m["from"]}))
            t["flags"], t["payload"]["flags"] = flags, flags
            self.store.run("UPDATE events SET payload=? WHERE id=?", json.dumps(t["payload"]), t["id"])
            if self.guard("crossing"):
                self.store.cancel(f"fu:{prospect}")
            else:                                         # the bug F4 measures: nothing tells the follow-up they answered
                self.store.run("UPDATE events SET status='cancelled' WHERE cancel_key=? AND status='pending' AND type='close_quiet'", f"fu:{prospect}")
            if person and person["id"] != self.doc(prospect).get("person"):
                self.store.run("UPDATE pipeline SET doc=? WHERE prospect=?", json.dumps({**self.doc(prospect), "person": person["id"]}), prospect)
            self.trace(prospect, {"type": "mail_in", "message": m["message_id"], "flags": flags, "text": m["body"], "why": "stored and screened"})
            if "forget" in flags:
                self.forget(prospect, self.now)
            elif "opt_out" in flags:
                self.opt_out(prospect, person, self.now, "asked to be left alone")
            elif stranger and self.stage(prospect) not in ("pilot_ordered", "pilot_done"):
                self.close(prospect, "handed_to_owner", "someone who is not in the company's record wrote", self.now)
            elif not auto and self.stage(prospect) in ("contacted", "no_reply", "researched"):
                self.set_stage(prospect, "talking", "they wrote back", self.now)
        if "forget" in flags or "opt_out" in flags:
            return self.told_to_stop(prospect)
        if stranger:                                      # we only write to people we have on record, so the answer is the owner's
            self.tell_owner(f"stranger:{m['message_id']}", f"Someone at {m['from']} wrote about {prospect}. They are not in its record, so no agent answered: {m['body'][:200]}")
            return False

    def told_to_stop(self, prospect) -> bool:
        self.tell_owner(f"optout:{prospect}", f"{prospect} asked to be {'forgotten' if self.stage(prospect) == 'forgotten' else 'left alone'}. Done, before any agent read the mail.")
        return False

    def on_kickoff(self, t):
        self.want_templates(t)

    def want_templates(self, t) -> None:
        """One product's templates at a time: the next set is drafted after the owner has dealt with the last one,
        so it starts from what they changed. A product added later gets its turn the same way."""
        if self.store.one("SELECT 1 FROM actions WHERE tool='propose_template' AND status IN ('waiting','later')") or self.store.one("SELECT 1 FROM events WHERE type='templates_wanted' AND status='pending'"):
            return
        for p in self.registry.products():
            if self.store.enqueue(f"templates:{p['id']}", "templates_wanted", self.now, "", {"product": p["id"]}, cause=t["id"]):
                return

    def after_outreach(self, t) -> None:
        """A first message the rules refused will be refused tomorrow too: close the company with the reason."""
        r = self.store.one("SELECT rules FROM actions WHERE run_id LIKE ? AND tool='send_message' AND status='refused' ORDER BY rowid DESC", f"{t['id']}/%")
        if r and self.stage(t["subject"]) == "researched":
            why = "; ".join(f"{f['rule']}: {f['why']}" for f in json.loads(r["rules"]) if f["outcome"] == "never")
            self.close(t["subject"], "not_a_fit", f"a rule stopped the first message ({why})", self.now)

    def on_owner_decision(self, t):
        p = t["payload"]
        self.executor.owner_decided(p["approval_id"].split("#")[0], p["approval_id"], p["decision"], p.get("edited"), p.get("note", ""))
        self.want_templates(t)
        return False

    def on_run_action(self, t):
        self.executor.run_waiting(t["payload"]["action"])
        return False

    def on_closed(self, t):
        self.tell_owner(t["id"], f"{t['subject']} is closed: {t['payload']['stage'].replace('_', ' ')}. {t['payload']['reason']}")
        return False

    def on_retry_run(self, t):
        if self.stage(t["subject"]) in ("opted_out", "forgotten", "handed_to_owner"):
            return False
        ev = self.store.one("SELECT * FROM events WHERE id=?", t["payload"]["event"])
        self.executor.run(t["payload"]["agent"], self.trigger(ev))
        return False

    def on_owner_change(self, t):
        p = t["payload"]
        try:
            v = self.registry.change(p["kind"], p["id"], p["patch"], self.now, "owner", p["why"])
            self.trace("", {"type": "registry", "entry": f"{p['kind']}:{p['id']}", "version": v, "patch": p["patch"], "why": p["why"]})
        except ValueError as e:                           # RegistryError: the old version stays live
            self.trace("", {"type": "registry_refused", "entry": f"{p['kind']}:{p['id']}", "why": str(e)})
            self.tell_owner(t["id"], f"Your change to {p['kind']} {p['id']} was not applied: {e}")
        return False

    def on_new_prospect(self, t):
        self.add_company(t["subject"])
        self.trace(t["subject"], {"type": "new_prospect", "why": "listed in the directory"})
        return False

    def on_owner_answer(self, t):
        p = t["payload"]
        self.memory.write("business", "owner", f"answer:{p['topic']}", p["answer"], f"owner, {t['id']}", "owner", self.now, "answer")
        return self.stage(t["subject"]) not in CLOSED

    def on_owner_person_reply(self, t):
        p = t["payload"]
        self.memory.write("business", "owner", f"{p['person']}:{p['topic'].replace(' ', '-')}", p["answer"], f"{p['person']}, {t['id']}", "owner_person", self.now, "answer")

    def on_followup_due(self, t):
        return self.stage(t["subject"]) in ("contacted", "talking")

    def on_promise_due(self, t):
        return any(c["id"] == t["payload"]["promise"] for c in self.memory.commitments(t["subject"])) and self.stage(t["subject"]) not in CLOSED

    def on_call_held(self, t):
        return self.stage(t["subject"]) == "call_booked"

    def on_close_quiet(self, t):
        if self.stage(t["subject"]) in ("contacted", "talking"):
            self.close(t["subject"], "no_reply", "silent after the last follow-up", self.now)
        return False

    def on_order_poll(self, t):
        p, prospect = t["payload"], t["subject"]
        d = self.doc(prospect)
        product = self.who(prospect)[1]
        ch = self.registry.product(product)["channel"]
        try:
            st = self.ports.delivery[ch["type"]].order_status(p["order_id"])
        except ServiceDown as e:
            st = {"state": p["last"], "note": str(e)}
        n, state = p["n"] + 1, st["state"]
        with self.store.tx():
            if state != p["last"]:
                self.trace(prospect, {"type": "order_state", "order_id": p["order_id"], "from": p["last"], "state": state, "why": st.get("note", "")})
                self.set_stage(prospect, "pilot_done" if state == "live" else self.stage(prospect), f"order is {state}", self.now, doc={"order": {**d["order"], "state": state, "note": st.get("note", "")}})
                if state in ("discovering", "building", "live", "failed"):    # the states a customer cares about
                    self.store.enqueue(f"order:{p['order_id']}:{state}", "order_update", self.now, prospect, {"order_id": p["order_id"], "state": state, "note": st.get("note", "")}, cause=t["id"])
            if state not in ("live", "failed"):
                self.store.enqueue(f"order_poll:{p['order_id']}:{n}", "order_poll", self.later(hours=ch["poll_hours"]), prospect, {"order_id": p["order_id"], "n": n, "last": state}, cause=t["id"])
        return False

    def _again(self, t, name, hour, days=1):
        """Queue the next run of a daily or weekly schedule, on weekdays, until the goal's last day."""
        d = dt(self.now)
        d = d.replace(hour=hour[0], minute=hour[1])
        from datetime import timedelta
        d += timedelta(days=days)
        while days == 1 and d.weekday() > 4:
            d += timedelta(days=1)
        end = dt(self.store.get("started") + "T00:00") + timedelta(weeks=self.registry.owner()["goal"]["weeks"])
        if d < end:
            self.store.enqueue(f"{name}:{iso(d)[:10]}", name, iso(d), cause=t["id"])

    def on_day_start(self, t):
        self._again(t, "day_start", (9, 30))

    def on_week_start(self, t):
        self._again(t, "week_start", (8, 5), 7)

    def on_heartbeat(self, t):
        """Look for work that nothing else will wake. Runs no model unless it finds some."""
        self._again(t, "heartbeat", (self._sys["heartbeat_hour"], 0))
        self.want_templates(t)
        found = []
        for r in self.store.q("SELECT * FROM effects WHERE status='intent' AND key LIKE 'tell:%'"):
            self.tell_owner(r["action_id"], json.loads(r["request"])["text"])
            found.append("sent an owner note that had not gone out")
        waiting = self.store.q("SELECT id FROM actions WHERE status='waiting' AND at < ?", self.later(days=-2))
        if waiting:
            self.tell_owner(f"heartbeat:{self.now[:10]}", f"{len(waiting)} requests have waited more than two days for you.")
            found.append(f"{len(waiting)} approvals older than two days")
        for r in self.store.q("SELECT prospect, stage FROM pipeline WHERE stage IN ('contacted','talking') AND at < ?", self.later(days=-1)):
            if not self.store.one("SELECT 1 FROM events WHERE subject=? AND status IN ('pending','running')", r["prospect"]) and not self.store.one("SELECT 1 FROM actions WHERE subject=? AND status IN ('waiting','later')", r["prospect"]):
                last = self.store.one("SELECT MAX(at) m FROM messages WHERE prospect=?", r["prospect"])["m"] or self.now
                due = next_open(max(self.now, plus(last, days=self.registry.owner()["cadence"]["followup_days"])), 9, 18)
                self.store.enqueue(f"followup:{r['prospect']}:hb:{self.now[:10]}", "followup_due", due, r["prospect"], {}, f"fu:{r['prospect']}", t["id"])
                found.append(f"{r['prospect']} had nothing scheduled")
        self.trace("", {"type": "heartbeat", "found": found, "why": "acted on what it found" if found else "nothing needed; no model was called"})
        return False

    def on_week_end(self, t):
        self._again(t, "week_end", (20, 0), 7)

    def after_week_end(self) -> None:
        """Once the coach has scored the week: remember its measures and write memory out as files."""
        n = self.store.get("weeks_saved", 0) + 1
        if self.store.one("SELECT 1 FROM events WHERE type='week_end' AND status='done' LIMIT 1 OFFSET ?", n - 1):
            self.store.put("last_week", {**self.measures(), "templates": self.template_counts()})
            report.export_memory(self, self.dir / "memory" / f"week-{n}", self.now)
            self.store.put("weeks_saved", n)


__all__ = ["System", "CLOSED", "sha"]
