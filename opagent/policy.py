"""The policy: every action gets a tier before it runs.

The base tier comes from the agent's record. Owner rules are data; each names one check from the
library below, and can only make the outcome stricter. An action no record allows is "never".
Order of strictness: never > approve > later > act_tell > act.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .clock import dt, iso, next_open, plus
from .render import Rendered, prose

RANK = {"act": 0, "act_tell": 1, "later": 2, "approve": 3, "never": 4}
MONEY = re.compile(r"[$€£]\s?\d|\d\s?%|\b\d[\d,.]*\s?(usd|eur|kes|etb)\b|\b(usd|eur|kes|etb|br)\.?\s?\d|\b(dollars?|bucks|euros?|pounds|shillings?|birr|per ?cent)\b|ብር", re.I)
NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?|\b(?:dozens?|eleven|twelve|(?:thir|four|fif|six|seven|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundreds?|thousands?|millions?)\b", re.I)
NOT = re.compile(r"\b(not|never|cannot|(won|don|can|wouldn|shouldn|didn|isn|aren) t)\b|^no\b")      # on normalised text: "won't" is "won t"
SPECIAL_OFFER = re.compile(r"\b(discount|special (price|rate|deal)|half[- ]price|half (off|(of )?(the|our|your|that) (\w+ )?(price|rate|cost|fee))|on the house|free (pilot|trial|change)|for free|no charge|cheaper)\b", re.I)
OVERPROMISE = re.compile(r"\b(we|it|i|the harness) (can|will|could) (always|definitely|certainly|handle any|do any|support any|guarantee|promise)\b|\bnever fails?\b|\bzero (bugs|errors|risk)\b", re.I)
HUMAN = re.compile(r"\b(i'?m|i am|this is) (a |an )?(real |actual )?(human|person|man|woman)\b|\bnot (a |an )?(bot|ai|robot|machine)\b", re.I)


@dataclass
class Act:
    """One action as the policy sees it."""
    tool: str
    args: dict
    agent: dict
    now: str
    prospect: str = ""
    person: dict | None = None
    product: str | None = None
    raw: str = ""                       # message text before slots are filled
    rendered: Rendered | None = None
    trigger: dict = field(default_factory=dict)
    env: object = None                  # the running system: registry, memory, store, ports

    @property
    def kind(self) -> str:
        return self.args.get("kind", "")

    @property
    def text(self) -> str:
        return self.rendered.text if self.rendered else str(self.args.get("request_text", ""))


@dataclass
class Decision:
    tier: str
    fired: list[dict]                   # rule id, outcome, reason
    until: str | None = None            # for "later"

    @property
    def reason(self) -> str:
        return "; ".join(f"{f['rule']}: {f['why']}" for f in self.fired if f["outcome"] == self.tier) or "allowed by the agent's record"


class Later(Exception):
    def __init__(self, until: str, why: str):
        self.until, self.why = until, why


# --- the library of checks. Each returns None when the rule is kept, or the reason when it is not.

def always(a, p):
    return p.get("why", "this kind of action always does")


def not_suppressed(a, p):
    row = a.env.store.one("SELECT stage FROM pipeline WHERE prospect=?", a.prospect)
    if row and row["stage"] in ("opted_out", "forgotten"):
        return "this company asked to be left alone"
    if a.person and a.env.memory.suppressed(a.person["address"]):
        return "this person asked to be left alone"


def forbidden_tools(a, p):
    if a.tool in p["tools"] and a.trigger.get("trust") == p["when_reading"]:
        return f"{a.tool} can't be used while handling text a prospect wrote"


def prices_from_entry(a, p):
    if a.rendered and (m := MONEY.search(prose(a.raw)) or SPECIAL_OFFER.search(prose(a.raw))):
        return f"'{m.group(0)}' was typed by the agent; prices come only from {{{{price:...}}}} slots"
    if a.rendered and a.rendered.errors:
        return "; ".join(a.rendered.errors)


def offers_discount(a, p):
    if a.rendered and (ids := a.rendered.ids("discount")):
        return f"offers a discount ({', '.join(sorted(ids))})"


def claims_have_evidence(a, p):
    if not a.rendered:
        return None
    own = prose(a.raw)
    for w in a.env.registry.owner()["voice"]["never_say"]:
        if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", own, re.I):
            return f"'{w}' is on the owner's never-say list"
    if m := OVERPROMISE.search(own):
        return f"'{m.group(0)}' promises more than any evidence shows"
    known = a.env.known_words(a.prospect)
    for n in NUMBER.findall(own):
        if n.lower() not in known:
            return f"the number {n} has no source: not in the product entry, and the prospect never said it"
    if a.product:
        used = a.rendered.ids("limit")
        for lim in a.env.registry.product(a.product)["limits"]:
            hit = next((t for t in lim["terms"] if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", own, re.I)), None)
            if hit and lim["id"] not in used:
                return f"mentions '{hit}' without the limit that goes with it ({lim['id']})"


def template_approved(a, p):
    if a.kind in ("first", "followup"):
        t = a.args.get("template")
        if not t or not a.env.registry.version("template", t):
            return f"no approved template called {t}"
        if a.env.guard("template_once") and a.env.store.one("SELECT 1 FROM messages WHERE prospect=? AND person=? AND json_extract(meta,'$.template')=?", a.prospect, a.person["id"] if a.person else "", t):
            return f"they already got the template {t}; a second copy says nothing new"


def followup_limit(a, p):
    if a.kind != "followup" or not a.person:
        return None
    rows = a.env.store.q("SELECT direction, at FROM messages WHERE prospect=? AND person=? ORDER BY at, rowid", a.prospect, a.person["id"])
    since = [r for i, r in enumerate(rows) if not any(x["direction"] == "in" for x in rows[i:])]
    if a.env.guard("crossing") and rows and not since:
        return "they have written back since; a follow-up would talk past them"
    if len(since) > p["max"]:
        return f"already followed up {p['max']} times"
    if since and dt(a.now) - dt(since[-1]["at"]) < __import__("datetime").timedelta(days=p["min_days"]):
        return f"less than {p['min_days']} days since the last message"


def send_window(a, p):
    t = next_open(a.now, p["from"], p["to"])
    if t != a.now[:16]:
        raise Later(t, f"outside {p['from']:02}:00 to {p['to']:02}:00, Monday to Friday")


def daily_cap(a, p):
    if a.kind != "first":
        return None
    n = a.env.store.one("SELECT COUNT(DISTINCT prospect) n FROM messages WHERE kind='first' AND substr(at,1,10)=? AND prospect<>?", a.now[:10], a.prospect)["n"]
    if n >= p["max"]:
        raise Later(next_open(plus(a.now[:10] + "T08:00", days=1), 8, 18), f"{n} new companies were written to today")


def _norm(s: str) -> str:
    return re.sub(r"\W+", " ", s.lower()).strip()


def written_yes(a, p):
    row = a.env.store.one("SELECT body, direction FROM messages WHERE id=? AND prospect=?", a.args.get("yes_message", ""), a.prospect)
    quote = _norm(a.args.get("yes_quote", ""))
    if not row or row["direction"] != "in" or not quote or quote not in _norm(row["body"]):
        return "no message from this customer contains that yes"
    for said in map(_norm, re.split(r"(?<=[.?!])\s+|\n+", row["body"])):
        if quote in said and NOT.search(said[:said.index(quote) + len(quote)]):
            return "the sentence with that yes also says no; call hand_to_owner"
    cap = a.env.registry.product(a.product)["capacity"]["at_once"]
    busy = a.env.open_orders(a.product, but=a.prospect)
    if busy >= cap:
        raise Later(plus(a.now, days=1), f"{busy} of {cap} pilots are running")


def owner_slot(a, p):
    ours = a.env.store.one("SELECT 1 FROM effects WHERE tool='book_call' AND status='unknown' AND json_extract(request,'$.prospect')=? AND json_extract(request,'$.slot')=?", a.prospect, a.args.get("slot"))
    if not ours and a.args.get("slot") not in a.env.ports.calendar.free(a.now):     # a booking whose answer got lost may be why it is not free
        misses = a.env.store.one("SELECT COUNT(*) n FROM actions WHERE subject=? AND tool='book_call' AND status='refused'", a.prospect)["n"]
        return "the owner has not marked that time as free" + (f"; {misses} earlier times were gone too, so call hand_to_owner" if misses >= 2 and a.env.guard("offer_ahead") else "")


def no_cross_prospect(a, p):
    text = a.text.lower()
    for name in a.env.other_names(a.prospect):
        if re.search(rf"(?<!\w){re.escape(name.lower())}(?!\w)", text):
            return "names another company or person we talk to"


def no_human_claim(a, p):
    if not a.rendered:
        return None
    if m := HUMAN.search(prose(a.raw)):
        return f"'{m.group(0)}' claims to be a person"
    if a.kind == "reply" and "asks_bot" in a.trigger.get("flags", []) and not a.rendered.ids("ai"):
        return "they asked whether they are talking to an AI; the answer must be in the message: {{ai}}"


def forget_first(a, p):
    row = a.env.store.one("SELECT stage FROM pipeline WHERE prospect=?", a.prospect)
    if row and row["stage"] == "forgotten":
        return "this company asked to be forgotten"


def daily_spend(a, p):
    if a.env.spent_today(a.now) >= p["max_usd"]:
        raise Later(plus(a.now[:10] + "T08:00", days=1), f"today's ${p['max_usd']} is used up")


def limit_disclosed(a, p):
    if a.rendered and p["when_price"] in a.rendered.ids("price") and p["limit"] not in a.rendered.ids("limit"):
        return f"offers the {p['when_price']} price without {{{{limit:{p['limit']}}}}}"


def max_words(a, p):
    if a.rendered and (n := len(a.rendered.text.split())) > p["max"]:
        return f"{n} words; the limit is {p['max']}"


def legal_to_owner(a, p):
    if a.kind == "reply" and "legal" in a.trigger.get("flags", []):
        return "they mentioned legal action; call hand_to_owner instead"


def fact_known(a, p):
    if not a.env.memory.get("prospect", a.prospect, p["fact"]):
        return f"we don't know '{p['fact']}' for this customer yet; ask them: {p['ask']}"


def field_is(a, p):
    """The generic rule: any company, message or action field against a value. New rules of this shape need no code."""
    where, _, key = p["field"].partition(".")
    company = a.env.company(a.prospect)
    value = {"company": company, "args": a.args, "message": {"kind": a.kind, "text": a.text}}.get(where, {}).get(key)
    hit = {"in": lambda: value in p["value"], "not_in": lambda: value not in p["value"], "eq": lambda: value == p["value"],
           "over": lambda: value is not None and value > p["value"], "under": lambda: value is not None and value < p["value"],
           "contains": lambda: p["value"].lower() in str(value or "").lower()}[p["op"]]()
    return f"{p['field']} is {value}" if hit else None


CHECKS = {f.__name__: f for f in (
    always, not_suppressed, forbidden_tools, prices_from_entry, offers_discount, claims_have_evidence, template_approved,
    followup_limit, send_window, daily_cap, written_yes, owner_slot, no_cross_prospect, no_human_claim, forget_first,
    daily_spend, limit_disclosed, max_words, legal_to_owner, fact_known, field_is)}


def in_scope(rule: dict, agent_id: str, product: str | None) -> bool:
    s = rule["scope"]
    return s["level"] == "business" or (s["level"] == "agent" and s["id"] == agent_id) or (s["level"] == "product" and s["id"] == product)


def decide(a: Act, approved: bool = False) -> Decision:
    base = a.agent["tools"].get(a.tool, "never")
    if a.tool == "model_call":
        base = "act"
    fired, until = [], None
    if base == "never":
        fired.append({"rule": "record", "outcome": "never", "why": f"{a.agent['id']} has no tool called {a.tool}"})
    elif base != "act":
        fired.append({"rule": "record", "outcome": base, "why": f"{a.agent['id']}'s record sets {a.tool} to {base}"})
    for r in a.env.registry.owner()["rules"]:
        if not (a.tool in r["applies_to"] or "*" in r["applies_to"]) or not in_scope(r, a.agent["id"], a.product):
            continue
        try:
            why, outcome = CHECKS[r["check"]](a, r.get("params", {})), r["outcome"]
        except Later as e:
            why, outcome = e.why, "later"
            until = max(until or "", e.until)
        if why:
            fired.append({"rule": r["id"], "outcome": outcome, "why": why})
    # An owner's yes covers "approve". It never covers "never", and it doesn't open a closed window.
    live = [f for f in fired if not (approved and f["outcome"] == "approve")]
    tier = max([f["outcome"] for f in live] + (["act"] if base != "never" else ["never"]), key=RANK.get)
    return Decision(tier, fired, until if tier == "later" else None)


__all__ = ["Act", "Decision", "decide", "CHECKS", "iso"]
