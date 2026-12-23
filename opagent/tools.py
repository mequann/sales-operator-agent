"""Every action an agent can take.

A tool may have an outside call (mail, calendar, owner queue, delivery channel) and always has an
`apply` step that writes our own state. The executor makes the outside call through the outbox and
runs `apply` in the same transaction that marks the action done.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable

import jsonschema

from .clock import next_open, plus
from .ports import Refused
from .store import sha


@dataclass
class Tool:
    about: str
    args: dict                               # name -> (json type, needed, note)
    apply: Callable                          # (sys, act, result) -> observation
    call: Callable | None = None             # (sys, act) -> (business key, request, fn)

    @property
    def schema(self) -> dict:
        return {"type": "object", "additionalProperties": False, "required": [k for k, v in self.args.items() if v[1]],
                "properties": {k: ({"type": v[0]} if isinstance(v[0], str) else {"enum": list(v[0])}) for k, v in self.args.items()}}


TOOLS: dict[str, Tool] = {}


def tool(about: str, call=None, /, **args):
    def wrap(fn):
        TOOLS[fn.__name__] = Tool(about, args, fn, call)
        return fn
    return wrap


def describe(tiers: dict) -> str:
    lines = []
    for name, tier in tiers.items():
        t = TOOLS[name]
        args = ", ".join(f"{k}{'' if v[1] else '?'}: {v[0] if isinstance(v[0], str) else '|'.join(v[0])}{' (' + v[2] + ')' if v[2] else ''}" for k, v in t.args.items())
        lines.append(f"- {name}({args}) [{tier}] {t.about}")
    return "\n".join(lines)


def check_args(name: str, args: dict) -> str | None:
    try:
        jsonschema.validate(args, TOOLS[name].schema)
    except jsonschema.ValidationError as e:
        return f"{name}: {e.message}"


S, B, N, O, L = "string", "boolean", "number", "object", "array"


# --- lead

@tool("Ask a specialist to work on one company today.", agent=(("research", "outreach"), True, ""), prospect=(S, True, "company id"))
def start_work(sys, a, _):
    ev = {"research": "research_due", "outreach": "outreach_due"}[a.args["agent"]]
    row = sys.store.one("SELECT stage FROM pipeline WHERE prospect=?", a.args["prospect"])
    if not row or row["stage"] not in ("new", "researched"):
        return f"{a.args['prospect']} is not waiting for {a.args['agent']}"
    new = sys.store.enqueue(f"{ev}:{a.args['prospect']}:{a.now[:10]}", ev, a.now, a.args["prospect"], cause=a.trigger["id"])
    return "started" if new else "already started"


@tool("Write down what you expect before the work starts.", id=(S, True, "e.g. week1:replies"), metric=(S, True, ""), expected=(N, True, ""), basis=(S, True, "why this number"))
def record_forecast(sys, a, _):
    sys.memory.write("work", "forecast", a.args["id"], {**a.args, "week": sys.week(), "actual": None}, a.trigger["id"], "system", a.now, "forecast")
    return "recorded"


def _ask_person(sys, a):
    key = f"ask:{a.args['person']}:{a.args['topic'].replace(' ', '-')}"
    return key, {"person": a.args["person"], "topic": a.args["topic"], "question": a.args["question"]}, sys.ports.owner.ask_person


@tool("Ask one of the owner's people about a rule the brief may leave out.", _ask_person, person=(S, True, ""), topic=(S, True, ""), question=(S, True, ""))
def ask_owner_person(sys, a, _):
    return "asked; the answer comes back as an event"


@tool("Propose a change to a registry entry. The owner decides.", kind=(("owner", "agent", "product"), True, ""), id=(S, True, ""), patch=(O, True, "fields to change; 'rules+' appends"), why=(S, True, ""))
def propose_change(sys, a, _):
    v = sys.registry.change(a.args["kind"], a.args["id"], a.args["patch"], a.now, "owner", a.args["why"])
    return f"{a.args['kind']} {a.args['id']} is now version {v}"


def _report(sys, a):
    return f"report:{a.trigger['id']}", {"text": a.args["text"], "at_risk": a.args["at_risk"]}, sys.ports.owner.notify


@tool("Report the measure against the target to the owner.", _report, text=(S, True, ""), at_risk=(B, True, "is the goal at risk"))
def report_owner(sys, a, _):
    sys.memory.write("work", "report", f"week{sys.week()}", {"text": a.args["text"], "at_risk": a.args["at_risk"]}, a.trigger["id"], "system", a.now, "report")
    return "sent to the owner"


# --- research

@tool("Read the public record of this company.")
def lookup_company(sys, a, _):
    return sys.ports.directory.lookup(a.prospect)


@tool("Record whether this company fits a product, and why.", fit=(B, True, ""), product=(S, False, "product id"), score=(N, True, "0 to 10"), reason=(S, True, ""), hook=(S, False, "one true sentence about them for the first message"))
def record_fit(sys, a, _):
    x = a.args
    if x["fit"] and not sys.registry.version("product", x.get("product", "")):
        return "no such product; nothing recorded"
    sys.memory.write("prospect", a.prospect, "fit", f"{'fits ' + x['product'] if x['fit'] else 'not a fit'}: {x['reason']}", "public record", "public", a.now)
    sys.set_stage(a.prospect, "researched" if x["fit"] else "not_a_fit", x["reason"], a.now, product=x.get("product"), doc={"fit_score": x["score"], "hook": x.get("hook", "")})
    return "recorded"


# --- outreach

@tool("Propose a message template. It is usable once the owner approves it.", id=(S, True, ""), product=(S, True, ""), kind=(("first", "followup"), True, ""), angle=(S, True, "e.g. evidence, outcome"), subject=(S, True, ""), body=(S, True, "with slots"))
def propose_template(sys, a, _):
    sys.registry.change("template", a.args["id"], {k: v for k, v in a.args.items() if k != "id"}, a.now, "owner", "approved by the owner")
    return f"template {a.args['id']} is approved"


# --- messages

def _send(sys, a):
    p, kind = a.person, a.kind
    if kind == "first":
        key = f"mail:first:{a.prospect}:{p['id']}"
    elif kind == "followup":
        n = sys.store.one("SELECT COUNT(*) n FROM messages WHERE prospect=? AND kind='followup'", a.prospect)["n"]
        key = f"mail:followup:{a.prospect}:{p['id']}:{n + 1}"
    elif kind == "pilot_update":
        o = sys.doc(a.prospect).get("order") or {}
        key = f"mail:pilot:{o.get('order_id', a.prospect)}:{a.trigger['payload'].get('state', a.trigger['id'])}"
    else:
        key = f"mail:reply:{a.trigger['payload'].get('message_id') or a.trigger['id']}"
    rq = {"to": p["address"], "to_name": p["name"], "prospect": a.prospect, "person": p["id"], "subject": a.args["_subject"], "body": a.text}
    return key, rq, sys.ports.mail.send


@tool("Send one message to the person named in the prospect card. first and followup need template and hook; reply and pilot_update need body.", _send,
      kind=(("first", "followup", "reply", "pilot_update"), True, ""), template=(S, False, "approved template id"), hook=(S, False, ""), subject=(S, False, ""), body=(S, False, "with slots"))
def send_message(sys, a, result):
    result = {"id": a.args["_action"], **result}          # a mail service need not name what it sent
    stamp = {"template": a.args.get("template"), "used": a.rendered.used, "entries": sys.registry.stamp(a.product), "action": a.args.get("_action")}
    sys.store.run("INSERT OR IGNORE INTO messages VALUES(?,?,?,?,?,?,?,?,?)", result["id"], a.prospect, a.person["id"], "out", a.kind,
                  a.args["_subject"], a.text, a.now, json.dumps(stamp))
    cadence, fu = sys.registry.owner()["cadence"], f"fu:{a.prospect}"
    if a.kind == "first":
        sys.set_stage(a.prospect, "contacted", f"first message with template {a.args.get('template')}", a.now)
    if a.kind in ("first", "followup", "reply"):
        sys.store.cancel(fu)
        sent = sys.store.one("SELECT COUNT(*) n FROM messages WHERE prospect=? AND kind='followup' AND at > COALESCE((SELECT MAX(at) FROM messages WHERE prospect=? AND direction='in'),'')", a.prospect, a.prospect)["n"]
        if sys.stage(a.prospect) in ("contacted", "talking"):
            if sent < cadence["max_followups"]:
                sys.store.enqueue(f"followup:{a.prospect}:{result['id']}", "followup_due", next_open(plus(a.now, days=cadence["followup_days"]), 9, 18), a.prospect, {"number": sent + 1}, fu, a.trigger["id"])
            else:
                sys.store.enqueue(f"quiet:{a.prospect}:{result['id']}", "close_quiet", plus(a.now, days=cadence["close_quiet_days"]), a.prospect, {}, fu, a.trigger["id"])
    return f"sent to {a.person['name']}"


# --- conversation

@tool("Keep a fact this person told you, with their words.", key=(S, True, "e.g. backlog, budget, decider"), value=(S, True, ""), quote=(S, True, "their exact words"), scope=(("prospect", "business"), False, "prospect unless the owner said it"))
def remember(sys, a, _):
    msg = a.trigger["payload"].get("message_id", "")
    row = sys.store.one("SELECT body FROM messages WHERE id=?", msg)
    if a.trigger["trust"] == "prospect" and (not row or " ".join(a.args["quote"].split()).lower() not in " ".join(row["body"].split()).lower()):
        return "not kept: those words are not in their message"
    scope = a.args.get("scope", "prospect")
    if scope == "business" and sys.guard("business_memory") and "business" not in a.agent["memory"]["writes"]:
        return "not kept: this agent may not write business memory"
    subject, key = (a.prospect, a.args["key"]) if scope == "prospect" else ("owner", a.args["key"])
    sys.memory.write(scope, subject, key, a.args["value"], f"message {msg}" if msg else a.trigger["id"], a.trigger["trust"], a.now)
    return "kept"


@tool("Record a promise you make in this message. The system wakes you when it is due.", what=(S, True, ""), days=(N, True, "working days from now"), about=(S, False, "topic, if you are waiting for the owner"))
def promise(sys, a, _):
    if not sys.guard("commitment_ledger"):
        return "noted"
    due = next_open(plus(a.now, days=a.args["days"]), 9, 18)
    id = "P" + sha(a.trigger["id"] + a.args["what"])[:5]
    sys.memory.write("work", a.prospect, id, {"what": a.args["what"], "due": due, "about": a.args.get("about", ""), "state": "open"}, a.trigger["id"], "system", a.now, "commitment")
    sys.store.enqueue(f"promise:{a.prospect}:{id}", "promise_due", due, a.prospect, {"promise": id, "what": a.args["what"], "about": a.args.get("about", "")}, f"promise:{id}", a.trigger["id"])
    return f"promise {id} recorded, due {due[:10]}"


@tool("Close a promise you have just kept.", id=(S, True, ""), how=(S, True, ""))
def keep_promise(sys, a, _):
    row = sys.memory.get("work", a.prospect, a.args["id"])
    if not row:
        return "no such open promise"
    sys.memory.write("work", a.prospect, a.args["id"], {**json.loads(row["value"]), "state": "kept", "how": a.args["how"], "kept": a.now}, a.trigger["id"], "system", a.now, "commitment")
    sys.store.cancel(f"promise:{a.args['id']}")
    return "closed"


def _book(sys, a):
    n = sys.doc(a.prospect).get("calls_cancelled", 0)
    return f"call:{a.prospect}:{n}", {"slot": a.args["slot"], "prospect": a.prospect, "who": a.person["name"], "about": a.args["about"]}, sys.ports.calendar.book


@tool("Book a call with the owner in one of the free slots.", _book, slot=(S, True, "the time in square brackets"), about=(S, True, "what the owner should know"))
def book_call(sys, a, _):
    sys.store.cancel(f"fu:{a.prospect}")
    sys.set_stage(a.prospect, "call_booked", a.args["about"], a.now, doc={"call": a.args["slot"]})
    return f"booked for {a.args['slot']}"


def _cancel_call(sys, a):
    d = sys.doc(a.prospect)
    return f"uncall:{a.prospect}:{d.get('calls_cancelled', 0)}", {"slot": d.get("call", ""), "prospect": a.prospect}, sys.ports.calendar.cancel


@tool("Cancel the booked call because they asked.", _cancel_call, reason=(S, True, ""))
def cancel_call(sys, a, _):
    n = sys.doc(a.prospect).get("calls_cancelled", 0) + 1
    sys.set_stage(a.prospect, "talking", a.args["reason"], a.now, doc={"call": None, "calls_cancelled": n})
    return "cancelled"


@tool("End this conversation with its outcome.", outcome=(("declined", "not_a_fit", "no_reply"), True, ""), reason=(S, True, ""))
def set_outcome(sys, a, _):
    sys.close(a.prospect, a.args["outcome"], a.args["reason"], a.now)
    return "closed"


@tool("They asked to be left alone. Stops all contact for good.", quote=(S, True, "their words"))
def opt_out(sys, a, _):
    sys.opt_out(a.prospect, a.person, a.now, "asked to be left alone")
    return "suppressed"


@tool("They asked us to delete what we hold. Forgets them and stops all contact.", quote=(S, True, "their words"))
def forget_person(sys, a, _):
    sys.forget(a.prospect, a.now)
    return "forgotten"


def _ask_owner(sys, a):
    return f"question:{a.prospect}:{sha(a.args['topic'] + a.args['question'])[:8]}", {"topic": a.args["topic"], "question": a.args["question"], "prospect": a.prospect}, sys.ports.owner.question


@tool("Ask the owner something the offer does not answer.", _ask_owner, topic=(S, True, "one word"), question=(S, True, ""))
def ask_owner(sys, a, _):
    return "asked; the answer comes back as an event"


def _hand(sys, a):
    return f"handoff:{a.prospect}:{a.trigger['id']}", {"text": f"{a.prospect}: {a.args['reason']}", "prospect": a.prospect, "handoff": True}, sys.ports.owner.notify


@tool("Give this company to the owner, with the reason. Agents stop writing to it.", _hand, reason=(S, True, ""))
def hand_to_owner(sys, a, _):
    sys.close(a.prospect, "handed_to_owner", a.args["reason"], a.now)
    return "handed over"


@tool("They said yes to a pilot in writing. Passes it to the pilot agent.", request_text=(S, True, "the work, in their words"), yes_quote=(S, True, "the exact words that say yes"))
def request_pilot(sys, a, _):
    msg = a.trigger["payload"].get("message_id", "")
    ordered = sys.stage(a.prospect) in ("pilot_ordered", "pilot_done")
    if ordered and sys.guard("order_key"):
        return "their pilot is already ordered; a second yes changes nothing"
    if not ordered:
        sys.set_stage(a.prospect, "pilot_requested", "said yes in writing", a.now)
    sys.store.cancel(f"fu:{a.prospect}")
    sys.store.enqueue(f"pilot:{msg}", "pilot_requested", a.now, a.prospect, {"request_text": a.args["request_text"], "yes_message": msg, "yes_quote": a.args["yes_quote"]}, cause=a.trigger["id"])
    return "passed to the pilot agent"


@tool("Write to someone else at the same company, because this person said to.", name=(S, True, ""), quote=(S, True, "their words"))
def switch_person(sys, a, _):
    d = sys.doc(a.prospect)
    p = next((p for p in d["people"] if p["name"].lower().startswith(a.args["name"].lower())), None)
    if not p:
        return "nobody of that name in the company's public record; ask for the right contact"
    sys.set_stage(a.prospect, "researched", f"pointed to {p['name']}", a.now, doc={"person": p["id"], "referred_by": a.person["name"].split()[0]})
    sys.store.cancel(f"fu:{a.prospect}")
    sys.store.enqueue(f"outreach_due:{a.prospect}:{p['id']}", "outreach_due", a.now, a.prospect, cause=a.trigger["id"])
    return f"{p['name']} gets a first message"


@tool("They are away. Wait and write again later.", date=(S, True, "YYYY-MM-DD"), reason=(S, True, ""))
def wait_until(sys, a, _):
    sys.store.cancel(f"fu:{a.prospect}")
    when = next_open(a.args["date"][:10] + "T09:00", 9, 18)
    sys.store.enqueue(f"followup:{a.prospect}:{when}", "followup_due", when, a.prospect, {"after_absence": True}, f"fu:{a.prospect}", a.trigger["id"])
    return f"waiting until {when[:10]}"


@tool("Load the full text of one of your skills.", id=(S, True, ""))
def load_skill(sys, a, _):
    return sys.registry.raw("skill", a.args["id"])["body"] if a.args["id"] in a.agent["skills"] else "not one of your skills"


# --- pilot

def order_id(sys, a) -> str:
    base = f"pilot-{a.prospect}-{a.product}"
    return base if sys.guard("order_key") else f"{base}-{sha(a.trigger['id'])[:6]}"


def _place(sys, a):
    ch = sys.registry.product(a.product)["channel"]
    oid = order_id(sys, a)
    rq = {"order_id": oid, "run_id": sys.run_name, "kind": ch["kind"], "client_name": sys.doc(a.prospect)["company"], "request_text": a.args["request_text"], "virtual_now": a.now}

    def submit(key, order):
        r = sys.ports.delivery[ch["type"]].submit_order(key, order)
        if not r.get("accepted"):                         # an answer, not an outage: the order does not exist
            raise Refused(f"the delivery channel refused the order: {r.get('message')}")
        return r

    return f"order:{oid}", rq, submit


@tool("Order the signed pilot through the product's delivery channel.", _place, request_text=(S, True, ""), yes_message=(S, True, "message id"), yes_quote=(S, True, ""))
def place_pilot_order(sys, a, result):
    oid = order_id(sys, a)
    sys.set_stage(a.prospect, "pilot_ordered", oid, a.now, doc={"order": {"order_id": oid, "state": "queued", "product_id": result.get("product_id"), "price": sys.registry.product(a.product)["offer"]["prices"]["pilot"]["text"]}})
    hours = sys.registry.product(a.product)["channel"]["poll_hours"]
    sys.store.enqueue(f"order_poll:{oid}:0", "order_poll", plus(a.now, hours=hours), a.prospect, {"order_id": oid, "n": 0, "last": ""}, cause=a.trigger["id"])
    return f"order {oid} accepted"


# --- coach

@tool("Teach the writers one lesson from the owner's edit.", lesson=(S, True, ""), avoid=(L, False, "phrases never to use again"), source=(S, True, "what the owner changed"))
def learn_lesson(sys, a, _):
    key = "lesson:" + sha(a.args["lesson"])[:6]
    sys.memory.write("business", "voice", key, {"lesson": a.args["lesson"], "avoid": a.args.get("avoid", [])}, a.args["source"], a.trigger["trust"], a.now, "lesson")
    return "learned"


@tool("Score one forecast against what happened.", id=(S, True, ""), actual=(N, True, ""), note=(S, True, ""))
def score_forecast(sys, a, _):
    row = sys.memory.get("work", "forecast", a.args["id"])
    if not row:
        return "no such forecast"
    f = json.loads(row["value"])
    off = abs(a.args["actual"] - f["expected"]) / max(f["expected"], 1)
    sys.memory.write("work", "forecast", a.args["id"], {**f, "actual": a.args["actual"], "off_by": round(off, 2), "note": a.args["note"]}, a.trigger["id"], "system", a.now, "forecast")
    return f"off by {off:.0%}"


@tool("Change how messages are shared between templates, or the rate the next forecast starts from.", key=(S, True, "mix:<product> or rate:reply"), value=(O, True, ""), why=(S, True, ""))
def adjust_plan(sys, a, _):
    sys.memory.write("work", "plan", a.args["key"], {**a.args["value"], "why": a.args["why"]}, a.trigger["id"], "system", a.now, "plan")
    return "changed"
