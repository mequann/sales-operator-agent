"""One loop runs every agent.

Load the record, build the context from its recipe, ask the model, checkpoint the answer, put each
action through the policy, carry it out once, write the trace, stop at the budget.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field

from . import policy, tools
from .clock import next_open, plus
from .context import assemble, tokens
from .memory import MemoryError_
from .ports import Refused, ServiceDown
from .providers import ProviderError
from .render import render
from .store import sha


@dataclass
class Step:
    run_id: str
    agent: dict
    trigger: dict
    prospect: str = ""
    person: dict | None = None
    product: str | None = None
    slots: list[str] = field(default_factory=list)
    observations: list[dict] = field(default_factory=list)
    loaded: set = field(default_factory=set)
    notes: dict = field(default_factory=dict)


_hits: dict[str, int] = {}


def crash_point(name: str) -> None:
    """Tests set OPAGENT_CRASH_AT=name:n to kill the process, with no cleanup, the nth time it gets here."""
    want = os.environ.get("OPAGENT_CRASH_AT")
    if want:
        _hits[name] = _hits.get(name, 0) + 1
        if want == f"{name}:{_hits[name]}":
            os._exit(137)


class Executor:
    def __init__(self, sys):
        self.sys = sys

    # --- the loop

    def run(self, agent_id: str, trigger: dict) -> None:
        sys, s = self.sys, self.sys.store
        agent = sys.registry.agent(agent_id)
        step = Step(f"{trigger['id']}/{agent_id}", agent, trigger, trigger["subject"], *sys.who(trigger["subject"]))
        step.product = step.product or trigger["payload"].get("product")
        model = sys.registry.model(agent["model"]["name"])
        model = {**model, "max_output": min(model["max_output"], agent["model"]["max_output_tokens"])}  # the agent's cap, never above the model's
        for turn in range(agent["model"]["max_turns"]):
            if sys.killed():
                raise Killed()
            saved = s.one("SELECT * FROM turns WHERE run_id=? AND turn=?", step.run_id, turn)
            if saved:                                     # a restart: the decision was already made, so don't ask again
                decision, step.slots = json.loads(saved["response"]), json.loads(saved["slots"])     # the times it was looking at, not today's
                sys.trace(step.prospect, {"type": "resume", "run": step.run_id, "turn": turn, "agent": agent_id, "why": "decision read from its checkpoint"})
            else:
                step.slots = self.offerable(step.prospect) if any(c["block"] == "calendar" for c in agent["context"]) else []
                decision = self._ask(step, turn, model)
                if decision is None:
                    return
            crash_point("after_decision")
            step.observations = []
            for i, action in enumerate(decision["actions"]):
                if sys.killed():
                    raise Killed()
                step.observations.append(self._act(step, turn, i, action, decision["why"]))
            if decision["done"] and not any(o.get("refused") for o in step.observations):
                return
        if decision.get("error"):
            self._ask_again_later(step, decision["error"])

    def _ask_again_later(self, step: Step, error: str) -> None:
        """No usable answer in any turn. The event must not end here: a customer's mail would go unanswered and nobody would know."""
        sys, s = self.sys, self.sys.store
        n = s.one("SELECT COUNT(*) n FROM events WHERE id LIKE ?", f"again:{step.run_id}:%")["n"] + 1
        with s.tx():
            s.run("DELETE FROM turns WHERE run_id=? AND turn > COALESCE((SELECT MAX(turn) FROM turns WHERE run_id=? AND json_extract(response,'$.error') IS NULL), -1)", step.run_id, step.run_id)
            if n <= 3:
                s.enqueue(f"again:{step.run_id}:{n}", "retry_run", sys.later(minutes=30 * n), step.prospect, {"event": step.trigger["id"], "agent": step.agent["id"]})
            sys.trace(step.prospect, {"type": "no_answer", "run": step.run_id, "agent": step.agent["id"], "try": n, "why": error})
        if n > 3:
            if step.trigger["type"] == "mail_in":         # nobody has read their mail; no agent may write to them as if someone had
                with s.tx():
                    sys.close(step.prospect, "handed_to_owner", "their mail got no answer from the model", sys.now)
            sys.tell_owner(f"no-answer:{step.run_id}", f"The {step.agent['id']} agent got no usable answer from its model in {n} tries, so \"{step.trigger['type']}\" for {step.prospect or 'the business'} is not handled. It needs you.")

    def _ask(self, step: Step, turn: int, model: dict) -> dict | None:
        sys, agent = self.sys, step.agent
        gate = policy.decide(policy.Act("model_call", {}, agent, sys.now, step.prospect, env=sys, trigger=step.trigger))
        spent = sys.spent_today(sys.now, agent["id"])
        if gate.tier in ("later", "never") or spent >= agent["model"]["usd_per_day"]:
            why = gate.reason if gate.tier != "act" else f"{agent['id']} has used its ${agent['model']['usd_per_day']} for today"
            sys.trace(step.prospect, {"type": "budget_stop", "run": step.run_id, "agent": agent["id"], "why": why})
            if gate.tier != "never":
                sys.store.enqueue(f"retry:{step.run_id}:{sys.now[:10]}", "retry_run", gate.until or sys.tomorrow(), step.prospect, {"event": step.trigger["id"], "agent": agent["id"]})
            return None
        system, user, seen = assemble(sys, step)
        error = None
        try:
            r = sys.provider.decide(system, user, model)
            decision = r.decision
        except ProviderError as e:
            error = str(e)
            decision, r = {"why": f"no usable answer: {error}", "actions": [], "done": False, "error": error}, None
        n_in, n_out = (r.tokens_in, r.tokens_out) if r else (tokens(system + user), 0)
        projected = (n_in * model["usd_in"] + n_out * model["usd_out"]) / 1e6
        line = {"type": "step", "run": step.run_id, "turn": turn, "trigger": {"id": step.trigger["id"], "event": step.trigger["type"], "cause": step.trigger["cause"]},
                "agent": agent["id"], "agent_version": sys.registry.version("agent", agent["id"]), "prospect": step.prospect, "context": seen,
                "context_tokens": sum(c["tokens"] for c in seen), "context_budget": agent["model"]["max_input_tokens"],
                "model": r.model if r else sys.provider.name, "planned_model": model["name"], "tokens_in": n_in, "tokens_out": n_out, "tokens_measured": bool(r and r.measured),
                "cost_usd": round(projected, 6) if r and r.measured else 0.0, "projected_usd": round(projected, 6), "why": decision["why"],
                "actions": [a["tool"] for a in decision["actions"]], **({"error": error} if error else {}), **step.notes}
        with sys.store.tx():                              # the decision and its trace line are one fact
            sys.store.run("INSERT INTO turns VALUES(?,?,?,?,?,?)", step.run_id, turn, json.dumps(decision), json.dumps({"in": n_in, "out": n_out}), json.dumps(seen), json.dumps(step.slots))
            sys.trace(step.prospect, line)
        if error:
            step.observations = [{"error": error, "refused": True}]
        return decision

    # --- one action

    def _act(self, step: Step, turn: int, i: int, action: dict, why: str) -> dict:
        sys, s = self.sys, self.sys.store
        id = f"{step.run_id}:{turn}:{i}"
        row = s.one("SELECT * FROM actions WHERE id=?", id)
        if row and row["status"] != "started":
            self._after(id, step, row["tool"], json.loads(row["args"]), row["tier"], row["status"])     # a crash may have come between the two
            return json.loads(row["result"] or "{}")
        name, args = action["tool"], dict(action["args"])
        bad = f"there is no tool called {name}" if name not in tools.TOOLS else tools.check_args(name, args)
        if bad:
            return self._finish(id, step, name, args, "never", [], "refused", {"tool": name, "refused": bad}, why)
        act = self.prepare(name, args, step, id)
        d = self.judge(id, act)
        if d.tier == "never":
            return self._finish(id, step, name, args, "never", d.fired, "refused", {"tool": name, "refused": d.reason}, why)
        if d.tier == "approve":
            return self.ask_approval(id, act, step, d, why)
        if d.tier == "later":
            with s.tx():
                s.enqueue(f"act:{id}:{d.until}", "run_action", d.until, step.prospect, {"action": id}, self.cancel_key(act), step.trigger["id"])
                return self._finish(id, step, name, args, "later", d.fired, "later", {"tool": name, "result": f"waits until {d.until}: {d.reason}"}, why)
        return self.carry_out(id, act, step, d, why)

    def judge(self, id: str, act, approved: bool = False) -> policy.Decision:
        """The policy's answer, asked once per attempt. When the process died inside the outside call, that call may
        have changed what the rules look at (the slot we booked is no longer free), so it is finished, not judged again."""
        mid_call = self.sys.store.one("SELECT a.tier, a.rules FROM actions a JOIN effects e ON e.action_id=a.id WHERE a.id=? AND e.tool=a.tool AND e.status='intent'", id)
        if mid_call:
            return policy.Decision("act_tell" if mid_call["tier"] == "act_tell" else "act", json.loads(mid_call["rules"]))
        return policy.decide(act, approved=approved)

    @staticmethod
    def cancel_key(act) -> str:
        return f"fu:{act.prospect}" if act.kind == "followup" else ""

    def prepare(self, name: str, args: dict, step: Step, id: str) -> policy.Act:
        """Fill in what the policy needs to see. For a message that is the final text, rendered now."""
        sys = self.sys
        act = policy.Act(name, args, step.agent, sys.now, step.prospect, step.person, step.product, trigger=step.trigger, env=sys)
        if name == "send_message":
            subject, raw = args.get("subject") or "", args.get("body") or ""
            if args["kind"] in ("first", "followup"):
                t = args.get("template")
                if t and sys.registry.version("template", t):
                    rec = sys.registry.raw("template", t)
                    subject, raw = rec["subject"], rec["body"].replace("{{hook}}", args.get("hook", ""))
            if raw and "{{sign}}" not in raw:
                raw += "\n\n{{sign}}"
            act.raw = raw
            fill = lambda t: render(t, registry=sys.registry, memory=sys.memory, product_id=step.product, person=step.person, slots=step.slots)
            act.rendered = fill(raw)
            args["_subject"] = fill(subject).text or sys.reply_subject(step.prospect)
            args["_action"] = id
        return act

    def shown(self, act: policy.Act) -> dict:
        """What the owner sees when asked, and what their yes is tied to."""
        if act.tool == "send_message":
            text = act.text
        elif act.tool == "place_pilot_order":
            p = self.sys.registry.product(act.product)
            text = (f"Order {tools.order_id(self.sys, act)}: {p['name']} for {self.sys.doc(act.prospect)['company']}, {p['offer']['prices']['pilot']['text']}.\n"
                    f"Their yes: \"{act.args['yes_quote']}\"\nThe work: {act.args['request_text']}")
        elif act.tool == "propose_template":
            text = act.args["body"]
        else:
            text = json.dumps({k: v for k, v in act.args.items() if not k.startswith("_")}, sort_keys=True)
        entries = self.sys.registry.stamp(act.product) if act.tool in ("send_message", "place_pilot_order") else {}
        return {"text": text, "entries": {k: v for k, v in entries.items() if k.startswith("product:")}}

    def ask_approval(self, id: str, act, step: Step, d, why: str, again: str = "") -> dict:
        sys, shown = self.sys, self.shown(act)
        rq = {"approval_id": id + again, "tool": act.tool, "agent": step.agent["id"], "prospect": step.prospect, "text": shown["text"], "why": why,
              "rules": [f["rule"] for f in d.fired if f["outcome"] == "approve"], "note": "the facts changed since you last saw this" if again else ""}
        try:
            sys.effect(f"approval:{id}{again}", id, "owner.submit", rq, sys.ports.owner.submit)
        except ServiceDown as e:
            return self._retry(id, act, step, d, why, str(e))
        saved = {**shown, "slots": step.slots, "trigger": step.trigger["id"], "ask": id + again}
        with sys.store.tx():
            sys.save_decision(id, None)                   # an earlier yes was for an earlier text
            sys.done(f"approval:{id}{again}", {})
            return self._finish(id, step, act.tool, act.args, "approve", d.fired, "waiting", {"tool": act.tool, "result": "waits for the owner"}, why, shown=saved)

    def carry_out(self, id: str, act, step: Step, d, why: str) -> dict:
        sys, t = self.sys, tools.TOOLS[act.tool]
        self._start(id, act, step, d)
        result, key = {}, None
        if t.call:
            key, request, fn = t.call(sys, act)
            row = sys.store.one("SELECT action_id, status FROM effects WHERE key=?", key)
            if row and row["status"] == "done" and row["action_id"] != id:
                return self._finish(id, step, act.tool, act.args, d.tier, d.fired, "duplicate", {"tool": act.tool, "result": f"already done once ({key}); nothing was repeated"}, why, key=key)
            try:
                result = sys.effect(key, id, act.tool, request, fn)
            except ServiceDown as e:
                sys.store.run("UPDATE effects SET status=? WHERE key=? AND status='intent'", "refused" if isinstance(e, Refused) else "unknown", key)
                if isinstance(e, Refused):
                    return self._finish(id, step, act.tool, act.args, d.tier, d.fired, "refused", {"tool": act.tool, "refused": str(e)}, why, key=key)
                return self._retry(id, act, step, d, why, str(e))
            if act.tool == "send_message" and act.rendered:   # a retry after a crash sends, and must store, the recorded text
                sent = sys.store.one("SELECT request FROM effects WHERE key=?", key)
                if sent:
                    act.rendered.text = result.get("body") or json.loads(sent["request"]).get("body", act.rendered.text)
        try:
            with sys.store.tx():                          # our own state, the outbox mark and the trace change together
                if key:
                    sys.done(key, result)
                said = t.apply(sys, act, result)
                out = self._finish(id, step, act.tool, act.args, d.tier, d.fired, "done", {"tool": act.tool, "result": said}, why, key=key, act=act)
        except MemoryError_ as e:
            return self._finish(id, step, act.tool, act.args, "never", [{"rule": "memory", "outcome": "never", "why": str(e)}], "refused", {"tool": act.tool, "refused": str(e)}, why)
        crash_point("after_commit")
        self._after(id, step, act.tool, act.args, d.tier, "done")
        return out

    def _after(self, id, step, tool, args, tier, status):
        """What follows a finished action. Safe to repeat: the note to the owner has its own key."""
        if status == "done" and tier == "act_tell":
            what = "; ".join(str(args[k]) for k in ("outcome", "agent", "key", "lesson", "reason", "why") if args.get(k))
            self.sys.tell_owner(id, f"{step.agent['id']} did {tool} for {step.prospect or 'the business'}" + (f": {what}" if what else "") + ".")
        if status == "done" and tool == "load_skill":
            step.loaded.add(args["id"])

    def _start(self, id, act, step, d):
        self.sys.store.run("INSERT INTO actions VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET tier=excluded.tier, rules=excluded.rules", id, step.run_id, step.agent["id"], step.prospect, act.tool,
                           json.dumps(act.args), d.tier, json.dumps(d.fired), "started", None, None, self.sys.now)

    def _retry(self, id, act, step, d, why, error) -> dict:
        """An outside service is down. The intent stays in the outbox; the same action runs again in half an hour."""
        sys = self.sys
        with sys.store.tx():
            due = sys.later(minutes=30)
            sys.store.enqueue(f"act:{id}:{due}", "run_action", due, step.prospect, {"action": id}, self.cancel_key(act), step.trigger["id"])
            return self._finish(id, step, act.tool, act.args, d.tier, d.fired, "later", {"tool": act.tool, "result": f"{error}; it will be tried again at {due}"}, why)

    def _finish(self, id, step, tool, args, tier, fired, status, obs, why, shown=None, key=None, act=None) -> dict:
        sys = self.sys
        with sys.store.tx():
            shown_j = json.dumps(shown) if shown else None
            forgotten = step.prospect and sys.stage(step.prospect) == "forgotten"
            a, r = ("{}", "{}") if forgotten else (json.dumps(args), json.dumps(obs))
            sys.store.run("INSERT INTO actions VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status, result=excluded.result, tier=excluded.tier, "
                          "rules=excluded.rules, args=excluded.args, shown=COALESCE(excluded.shown, shown)", id, step.run_id, step.agent["id"], step.prospect, tool, a, tier, json.dumps(fired), status, r, shown_j, sys.now)
            clean = {k: v for k, v in args.items() if not k.startswith("_")}
            line = {"type": "action", "action": id, "run": step.run_id, "agent": step.agent["id"], "prospect": step.prospect, "tool": tool, "args": clean, "tier": tier,
                    "rules": fired, "status": status, "result": obs.get("result") or obs.get("refused"), "why": why}
            if key:
                line["key"] = key
            if act and act.rendered:
                line |= {"text": act.text, "used": act.rendered.used, "entries": sys.registry.stamp(act.product)}
            if forgotten:
                line = {**{k: line[k] for k in ("type", "action", "agent", "prospect", "tool", "tier", "status")}, "why": "(forgotten)"}
            sys.trace(step.prospect, line)
        return obs

    def offerable(self, prospect: str) -> list[str]:
        """Three free times on different days that can still be free when the person answers: a few working
        days off, and not in front of someone else right now."""
        sys = self.sys
        if not sys.guard("offer_ahead"):
            return sys.ports.calendar.free(sys.now)[:3]
        first = sys.now
        for _ in range(sys.registry.owner()["cadence"]["call_offer_days"]):
            first = next_open(plus(first, days=1), 0, 24)
        shown = {u["at"] for r in sys.store.q("SELECT meta FROM messages WHERE direction='out' AND prospect<>? AND at>?", prospect, sys.later(days=-4))
                 for u in json.loads(r["meta"]).get("used", []) if u["kind"] == "slot"}
        days = {}
        for s in sys.ports.calendar.free(sys.now):
            if s >= first[:10] and s not in shown:
                days.setdefault(s[:10], []).append(s)
        return [times[i % len(times)] for i, times in enumerate(days.values())][:3]

    # --- picking an action up again

    def _rebuild(self, row) -> tuple[Step, dict]:
        sys = self.sys
        ev = sys.store.one("SELECT * FROM events WHERE id=?", re.sub(r"/[^/]+$", "", row["run_id"]))
        step = Step(row["run_id"], sys.registry.agent(row["agent"]), sys.trigger(ev), row["subject"], *sys.who(row["subject"]))
        step.product = step.product or step.trigger["payload"].get("product")
        old = json.loads(row["shown"])["slots"] if row["shown"] else []
        step.slots = old if old and set(old) <= set(sys.ports.calendar.free(sys.now)) else self.offerable(step.prospect)    # times offered days ago may be gone
        return step, {k: v for k, v in json.loads(row["args"]).items() if not k.startswith("_")}

    def still_as_approved(self, id: str, act, step: Step, shown: dict) -> bool:
        """The owner said yes to one text, built on one version of the facts. When either has moved, they are asked
        again. An outside call the process died in is finished as it was: its words are already on record."""
        sys, fresh = self.sys, self.shown(act)
        if sys.store.one("SELECT 1 FROM effects WHERE action_id=? AND tool=? AND status='intent'", id, act.tool):
            return True
        if not sys.guard("approval_rebind"):
            if act.rendered:
                act.rendered.text = shown.get("edited") or shown["text"]     # the bug F1 measures: send what was approved, however old
            return True
        if fresh["entries"] == shown["entries"] and fresh["text"] in (shown["text"], shown.get("edited")):
            if act.rendered and shown.get("edited"):
                act.rendered.text = shown["edited"]
            return True
        n = int(shown["ask"].rsplit("#", 1)[1]) + 1 if "#" in shown["ask"] else 2
        sys.trace(step.prospect, {"type": "approval_void", "action": id, "why": f"approved text was built on {shown['entries']}; the entry is now {fresh['entries']}"})
        self.ask_approval(id, act, step, policy.decide(act), "asked again: the facts behind it changed", again=f"#{n}")
        return False

    def run_waiting(self, action_id: str) -> None:
        """An action that was told "later". The policy looks again: the world may have changed."""
        row = self.sys.store.one("SELECT * FROM actions WHERE id=?", action_id)
        if not row or row["status"] not in ("later", "started"):
            return
        step, args = self._rebuild(row)
        approved = bool(row["shown"]) and self.sys.get_decision(action_id) is not None
        act = self.prepare(row["tool"], args, step, action_id)
        if approved and not self.still_as_approved(action_id, act, step, json.loads(row["shown"])):
            return
        self._go(action_id, act, step, self.judge(action_id, act, approved), "picked up again")

    def _go(self, id, act, step, d, why):
        """No agent is waiting for this result. When something the owner approved is then refused, they are told."""
        out = self._go_on(id, act, step, d, why)      # shortcut: a kill right here loses the note below, not the refusal in the trace; queue it with _finish if that matters
        if out.get("refused") and self.sys.get_decision(id):
            if act.tool == "place_pilot_order":
                self.sys.store.enqueue(f"order_refused:{id}", "order_refused", self.sys.now, step.prospect, {"by": "the delivery channel or a rule", "note": out["refused"]}, cause=id)
            else:
                self.sys.tell_owner(f"refused:{id}", f"You approved {act.tool} for {step.prospect or 'the business'}, but it did not go out: {out['refused']}")

    def _go_on(self, id, act, step, d, why):
        if d.tier == "never":
            return self._finish(id, step, act.tool, act.args, "never", d.fired, "refused", {"tool": act.tool, "refused": d.reason}, why)
        if d.tier == "approve":
            return self.ask_approval(id, act, step, d, why)
        if d.tier == "later":
            with self.sys.store.tx():
                self.sys.store.enqueue(f"act:{id}:{d.until}", "run_action", d.until, step.prospect, {"action": id}, self.cancel_key(act), step.trigger["id"])
                return self._finish(id, step, act.tool, act.args, "later", d.fired, "later", {"tool": act.tool, "result": f"waits until {d.until}: {d.reason}"}, why)
        if row := self.sys.get_decision(id):
            d.tier = "approve"                            # it ran because the owner said yes; the trace says so
        return self.carry_out(id, act, step, d, why)

    def owner_decided(self, action_id: str, ask: str, decision: str, edited: str | None, note: str) -> None:
        sys = self.sys
        row = sys.store.one("SELECT * FROM actions WHERE id=?", action_id)
        if not row or row["status"] != "waiting":
            return sys.trace(row["subject"] if row else "", {"type": "late_decision", "action": action_id, "why": "nothing is waiting under that id"})
        step, args = self._rebuild(row)
        shown = json.loads(row["shown"])
        if shown["ask"] != ask:
            return sys.trace(step.prospect, {"type": "late_decision", "action": action_id, "why": "that answer was for an older version of this request"})
        if decision not in ("approve", "edit", "reject"):          # a word we don't know is never a yes
            sys.trace(step.prospect, {"type": "unknown_decision", "action": action_id, "why": f"the owner's answer was {decision!r}; the action still waits"})
            return sys.tell_owner(f"unknown:{ask}", f"I could not read your answer {str(decision)[:40]!r} to {row['tool']} for {step.prospect or 'the business'}. It still waits: approve, edit or reject.")
        by = f"owner {decision}" + (f": {note}" if note else "")
        # The coach reads this event as the owner's words, so it gets text only we wrote: a mail or an order can quote a customer.
        ours = {"before": shown["text"][:600], **({"after": edited[:600]} if edited else {})} if row["tool"] == "propose_template" else {}
        if decision == "reject":
            with sys.store.tx():
                self._finish(action_id, step, row["tool"], args, "approve", json.loads(row["rules"]), "rejected", {"tool": row["tool"], "refused": by}, by)
                kind = {"propose_template": "template_rejected", "place_pilot_order": "order_refused", "send_message": "send_refused"}.get(row["tool"])
                if kind and sys.stage(step.prospect) not in ("opted_out", "forgotten"):
                    sys.store.enqueue(f"{kind}:{action_id}", kind, sys.now, step.prospect, {"note": note, **({"refused": args} if kind == "template_rejected" else {})}, cause=action_id)
                sys.store.enqueue(f"edit:{action_id}", "owner_edit", sys.now, "", {"decision": "reject", "tool": row["tool"], "note": note, **ours}, cause=action_id)
            return
        act = self.prepare(row["tool"], args, step, action_id)
        if not self.still_as_approved(action_id, act, step, shown):
            return
        with sys.store.tx():
            sys.save_decision(action_id, decision)
            if edited and edited != shown["text"]:
                sys.store.run("UPDATE actions SET shown=? WHERE id=?", json.dumps({**shown, "edited": edited}), action_id)     # the send may have to wait for office hours
                if act.rendered:
                    act.rendered.text = edited
                elif act.tool == "propose_template":
                    act.args["body"] = args["body"] = edited
                    sys.store.run("UPDATE actions SET args=? WHERE id=?", json.dumps(args), action_id)
                sys.store.enqueue(f"edit:{action_id}", "owner_edit", sys.now, "", {"decision": "edit", "tool": row["tool"], "note": note, **ours}, cause=action_id)
        self._go(action_id, act, step, self.judge(action_id, act, True), by)


class Killed(Exception):
    pass


__all__ = ["Executor", "Killed", "Step", "crash_point", "sha"]
