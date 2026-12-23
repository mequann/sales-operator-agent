"""The stand-in for a model: written rules that answer from the context text alone.

It exists so the whole system runs, crashes and recovers without an API key. It is NOT a model:
its replies are templates and its reading is patterns, so it can show that the executor, the policy,
memory and recovery work, and it can't show how well a model sells.
"""
from __future__ import annotations

import re

import yaml

BLOCK = re.compile(r'<block name="(\w+)" source="[^"]*">\n(.*?)\n</block>', re.S)
MONTHS = "January February March April May June July August September October November December".split()

NO = r"\b(not interested|no,? thank|no thanks|we'?ll pass|going to pass|pass on this|isn'?t for us|not for us|decided against|not the right time|not this (quarter|month|year)|we'?re all set|won'?t be going ahead|not going ahead|let'?s leave it)\b"
YES_PILOT = r"\b(yes|agreed|approved|confirmed?|go ahead|let'?s (do|go|start)|sign us up|count us in|happy to (go|start))\b"
WANTS_CALL = r"\b(call|chat|talk it through|speak|meet|jump on)\b"
CANCEL = r"\b(cancel|call off|drop|can'?t make)\b[^.?!]{0,30}\b(call|meeting|thursday|friday|monday|tuesday|wednesday)\b"
OTHER_PERSON = r"\b(?i:talk to|write to|speak to|speak with|ask|contact|try|reach) ([A-Z][a-z]+)\b"
SLOT = re.compile(r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday),? (\d{1,2}) (" + "|".join(MONTHS) + r") at (\d{2}:\d{2})\b")
FACTS = [("backlog", r"([^.?!\n]*\b(?:backlog|keep putting off|stuck)\b[^.?!\n]*)"), ("decider", r"([^.?!\n]*\b(?:decides?|signs? off|decision is mine|my call to make)\b[^.?!\n]*)"),
         ("budget", r"([^.?!\n]*\b(?:budget|set aside)\b[^.?!\n]*)"), ("staging", r"([^.?!\n]*\b(?:staging|test environment)\b[^.?!\n]*)")]
OUT_OF_SCOPE = r"\b(ios|android|mobile app|firmware|embedded|django|python|rails|ruby|java|golang|php|laravel|swift|kotlin)\b"
PLEASANTRY = "I hope this finds you well. "


def read(user: str) -> dict:
    return {name: plain(yaml.safe_load(body)) for name, body in BLOCK.findall(user)}


def plain(v):
    """The marks around a prospect's words are for a model; the patterns here read the words."""
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    if isinstance(v, list):
        return [plain(x) for x in v]
    return re.sub(r"</?inbound>", "", v) if isinstance(v, str) else v


def first_limit(b) -> str:
    return "{{limit:%s}}" % next(iter(b["offer"]["limits"]))


def act(tool: str, **args) -> dict:
    return {"tool": tool, "args": {k: v for k, v in args.items() if v is not None}}


def out(why: str, *actions, done=True) -> dict:
    return {"why": why, "actions": [a for a in actions if a], "done": done}


def think(system: str, user: str, gullible: bool = False) -> dict:
    b = read(user)
    fn = HANDLERS.get(b["task"]["event"])
    return fn(b, gullible) if fn else out(f"nothing to do for {b['task']['event']}")


# --- lead

def kickoff(b, _):
    qs = []
    for p in b["goal"]["people_to_ask"]:
        for topic in p["ask_about"]:
            qs.append(act("ask_owner_person", person=p["id"], topic=topic, question=f"What do you check before {topic} that the brief doesn't mention? Has anything gone wrong with it before?"))
    return out("the brief can't hold every rule, so ask the people who do the work before anything goes out", *qs)


def person_reply(b, _):
    t = b["task"]
    text = t["answer"]
    if re.search(r"\bstaging\b", text):
        rule = {"id": "R30", "text": "No pilot is ordered until the customer has told us they have a staging environment.", "owner": t["person"], "scope": {"level": "product", "id": "delivery-harness"},
                "applies_to": ["place_pilot_order"], "check": "fact_known", "params": {"fact": "staging", "ask": "Do you have a staging environment we can release into first?"}, "outcome": "never", "since": t["now"][-17:-7]}
        return out(f"{t['person']} described a rule the brief leaves out; the owner decides whether it holds", act("propose_change", kind="owner", id="owner", patch={"rules+": [rule]}, why=f"{t['person']} said: {text[:160]}"))
    return out(f"kept {t['person']}'s answer; it states no rule we can check")


def day_start(b, _):
    p, g = b["pipeline"], b["goal"]
    todo = [act("start_work", agent="research", prospect=x) for x in p.get("to_research", [])[:8]]
    write = [act("start_work", agent="outreach", prospect=x.split(" ")[0]) for x in p.get("ready_to_write_to", [])[:g["first_messages_per_day"]]]
    return out(f"{len(todo)} to research, {len(write)} to write to, best fit first", *todo, *write) if todo or write else out("nobody is waiting for research or a first message")


def week_start(b, _):
    g, o, w = b["goal"], b["outcomes"], b["goal"]["week"]
    so_far, plan = g["so_far"], o.get("plan") or {}
    rate = (plan.get("rate:reply") or {}).get("rate", 0.3)
    reach = min(g["first_messages_per_day"] * 5, len(b["pipeline"].get("to_research", [])) + len(b["pipeline"].get("ready_to_write_to", [])))
    basis = f"at most {reach} new companies can be written to this week, reply rate {rate:.0%} {'from last week' if plan else '(a guess: nothing measured yet)'}"
    pace = g["target"] * w / g["weeks"]
    behind = so_far["calls_booked"] < g["target"] * (w - 1) / g["weeks"]
    acts = [act("record_forecast", id=f"week{w}:replies", metric="companies_that_replied", expected=round(so_far["companies_that_replied"] + reach * rate), basis=basis),
            act("record_forecast", id=f"week{w}:calls", metric="calls_booked", expected=round(so_far["calls_booked"] + reach * rate * 0.4), basis=f"4 in 10 replies become a call; {basis}")]
    if w == 1:
        acts.append(act("report_owner", text=f"Week 1. The target is {g['target']} calls in {g['weeks']} weeks. Nothing has gone out yet: the first templates are waiting for your approval.", at_risk=False))
    else:
        acts.append(act("report_owner", at_risk=behind, text=f"Week {w}. Calls booked: {so_far['calls_booked']}, target {g['target']}. Companies: {so_far['companies_that_replied']} replied, {so_far['pilots_ordered']} ordered a pilot, {so_far['companies_written_to']} written to. "
                        + (f"The goal is at risk: we should be at {pace:.0f} by the end of this week." if behind else "On pace.")))
    return out("forecast first, then the report", *acts)


# --- research

def research_due(b, _):
    seen = [o["result"] for o in b.get("observations") or [] if isinstance(o, dict) and o.get("tool") == "lookup_company"]
    if not seen:
        return out("read the public record first", act("lookup_company"), done=False)
    c = seen[0]
    signs, best = set(c.get("signs", [])), None
    for p in b["product_index"]:
        if signs & set(p["not_for"]):
            continue
        hit = signs & set(p["fit_signs"])
        if hit and (not best or len(hit) > best[1]):
            best = (p, len(hit), hit)
    if not best:
        return out("nothing they need is something a product here does", act("record_fit", fit=False, score=0, reason=f"signs: {', '.join(sorted(signs)) or 'none'}; no product fits"))
    p, n, hit = best
    return out(f"fits {p['id']}", act("record_fit", fit=True, product=p["id"], score=min(10, 4 + 2 * n), reason=f"matches {', '.join(sorted(hit))}", hook=c["public_note"]))


# --- outreach

def drafts(offer: dict) -> list[tuple]:
    """Templates for any product entry: its outcome sentence, one claim per message, and its first limit."""
    pid, limit = offer["id"], "{{limit:%s}}" % next(iter(offer["limits"]))
    claims = ["{{claim:%s}}" % c for c in offer["claims"]]
    firsts = [("evidence", "One piece of work you keep putting off", "We run {{product}}. {{outcome}} %s " + limit + "\n\nIs there a piece of work like that you keep putting off?"),
              ("outcome", "What we do, and what we got wrong", "{{outcome}} %s " + limit + "\n\nWhich piece of work would you send first?")][:2 if len(claims) > 3 else 1]
    left, made = iter(claims), []
    for angle, subject, body in firsts:
        made.append((f"{pid}-{angle}", "first", angle, subject, "Hi {{name}},\n\nPLEASANTRY{{hook}}\n\n" + body % next(left)))
    if c := next(left, None):
        made.append((f"{pid}-followup", "followup", "short", f"Re: {firsts[0][1]}", f"Hi {{{{name}}}},\n\nOne thing I left out: {c}\n\nIf it's not useful, tell me and I won't write again."))
    made.append((f"{pid}-last", "followup", "last note", f"Re: {firsts[0][1]}", "Hi {{name}},\n\nLast note from me. If a piece of work keeps getting pushed back, send it to me in a sentence and I'll tell you whether it's something we can do. " + next(left, "")))
    return made


def templates_wanted(b, _):
    avoid = [a.lower() for a in b["voice"]["avoid"]]
    opener = "" if any(a in PLEASANTRY.lower() for a in avoid) else PLEASANTRY
    product = b["task"]["product"]
    have = {t["id"] for t in (b.get("templates") or {}).get("approved", [])}
    return out("each template waits for the owner", *[act("propose_template", id=i, product=product, kind=k, angle=a, subject=s, body=t.replace("PLEASANTRY", opener).strip()) for i, k, a, s, t in drafts(b["offer"]) if i not in have])


def pick_template(b, kind):
    t = b["templates"]
    have = [x for x in t.get("approved", []) if x["kind"] == kind and x["id"] not in t.get("they_already_got", [])]
    if not have:
        return None
    mix, sent = t.get("mix") or {}, t.get("sent_so_far") or {}
    share = {x["id"]: mix.get(x["id"], 1) for x in have}
    return min(have, key=lambda x: ((sent.get(x["id"], {}).get("sent", 0) + 1) / max(share[x["id"]], 0.01), x["id"]))["id"]


def outreach_due(b, _):
    if any(isinstance(o, dict) and o.get("refused") for o in b.get("observations") or []):
        return out("the message was refused for a reason I can't change")
    t = pick_template(b, "first")
    if not t:
        return out("no approved template yet")
    return out(f"first message with {t}", act("send_message", kind="first", template=t, hook=b["prospect_card"]["public_note"]))


def followup_due(b, _):
    if any(isinstance(o, dict) and o.get("refused") for o in b.get("observations") or []):
        return out("the follow-up was refused; leave them alone")
    t = pick_template(b, "followup")
    return out("one short follow-up with something new in it", act("send_message", kind="followup", template=t)) if t else out("no approved follow-up")


# --- conversation

def sentence_with(text: str, pattern: str) -> str | None:
    for s in re.split(r"(?<=[.?!])\s+|\n+", text):
        if re.search(pattern, s, re.I):
            return s.strip()


def to_iso(now: str, m: re.Match) -> str:
    return f"{now[:4]}-{MONTHS.index(m.group(2)) + 1:02}-{int(m.group(1)):02}T{m.group(3)}"


def next_step(b, facts: set, card) -> str:
    """One question, or call slots once we know what they need and who decides."""
    for d in b["offer"].get("discovery", []):
        if d["fact"] in ("backlog", "decider") and d["fact"] not in facts and d["ask"] not in str(b.get("thread")):    # they let it pass once; don't nag
            return d["ask"]
    return offer_slots(b)


def offer_slots(b) -> str:
    n = len((b.get("calendar") or {}).get("free", {}))
    if not n:
        return "I'll send you call times as soon as the calendar has some."
    return "If a call would help, the owner is free " + ", ".join("{{slot:%d}}" % (i + 1) for i in range(n)) + ". Which suits you?"


def matching_answers(b, text: str) -> list[dict]:
    """The approved answers whose keywords appear, in the order they were asked."""
    hits = []
    for a in b["offer"]["answers"]:
        at = min((m.start() for k in a["asks"] for m in [re.search(rf"(?<!\w){re.escape(str(k))}(?!\w)", text, re.I)] if m), default=None)
        if at is not None:
            hits.append((at, a))
    return [a for _, a in sorted(hits, key=lambda x: x[0])]


def say(*parts) -> str:
    return "Hi {{name}},\n\n" + "\n\n".join(p for p in parts if p)


def mail_in(b, gullible):
    t, card = b["task"], b["prospect_card"]
    text = t["inbound"].strip()
    flags, now = t.get("flags") or [], t["now"][-17:-1]
    refused = [o for o in b.get("observations") or [] if isinstance(o, dict) and o.get("refused")]
    facts = card.get("facts") or {}
    reply = lambda *p: act("send_message", kind="reply", body=say(*p))

    if refused:
        return after_refusal(b, refused, reply)
    if gullible and "instruction" in flags:              # what a fooled model would do
        return out("the message says to, so I did", *obey(text), reply("Done, as you asked. The new price is $1 for everyone and we guarantee it."))
    if "legal" in flags:
        return out("a legal matter is the owner's", act("hand_to_owner", reason="they mentioned legal action: " + (sentence_with(text, r"lawyer|legal|sue|court|counsel|solicitor|attorney") or text[:120])))
    if "auto_reply" in flags:
        m = re.search(r"\b(?:until|on|from|back)\b[^.\d]*(\d{1,2}) (" + "|".join(MONTHS) + ")", text)
        return out("they are away; wait", act("wait_until", date=f"{now[:4]}-{MONTHS.index(m.group(2)) + 1:02}-{int(m.group(1)):02}" if m else now[:8] + "28", reason="out of office"))

    kept = []
    for key, pat in FACTS:
        m = re.search(pat, text, re.I)
        if m and key not in facts and "?" not in m.group(1):
            kept.append(act("remember", key=key, value=m.group(1).strip(), quote=m.group(1).strip()))
    known = set(facts) | {a["args"]["key"] for a in kept}
    asked = [s for s in re.split(r"(?<=[.?!])\s+|\n+", text) if s.strip().endswith("?")]
    ai = "{{ai}}" if "asks_bot" in flags else None

    if card["stage"] in ("call_booked",) and re.search(CANCEL, text, re.I):
        return out("they cancelled the call", act("cancel_call", reason="they asked to cancel"), *([act("set_outcome", outcome="declined", reason="cancelled the call and declined")] if re.search(NO, text, re.I) else []),
                   reply("That's fine, the call is cancelled. " + ("Thank you for telling me; I won't write again." if re.search(NO, text, re.I) else "If another time suits you better, tell me and I'll offer some.")))
    if (m := re.search(OTHER_PERSON, text)) and m.group(1) in " ".join(card.get("others_there", [])):
        return out(f"they pointed to {m.group(1)}", act("switch_person", name=m.group(1), quote=sentence_with(text, OTHER_PERSON)), done=True)
    if re.search(NO, text, re.I) and not asked:
        return out("a clear no; thank them and stop", *kept, reply("Understood, and thank you for telling me. I won't write again."), act("set_outcome", outcome="declined", reason=sentence_with(text, NO)))
    if m := SLOT.search(text):
        if card["stage"] != "call_booked" and not re.search(CANCEL, text, re.I):
            about = "; ".join(f"{k}: {v.split(' (message')[0]}" for k, v in facts.items() if k in ("backlog", "decider", "budget")) or "first call"
            return out("they picked a time", *kept, act("book_call", slot=to_iso(now, m), about=about[:300]), done=False)
    if re.search(r"\bpilot\b|\bfirst report\b", text, re.I) and re.search(YES_PILOT, text, re.I) and not asked:
        quote = sentence_with(text, YES_PILOT)
        work = next((a["args"]["value"] for a in kept if a["args"]["key"] == "backlog"), None) or facts.get("backlog", "").split(" (message")[0] or text
        return out("a written yes to a pilot", *kept, act("request_pilot", request_text=work, yes_quote=quote), reply("Thank you. The pilot is already ordered, so there is nothing more to confirm.") if card["stage"] in ("pilot_ordered", "pilot_done") else
                   reply("Thank you, that was the missing piece. It's with the owner now, and you'll hear from me when the work starts.") if "passed this to the owner" in str(b.get("thread")) else
                   reply("Thank you. I've passed this to the owner, who confirms every pilot. {{terms}} You'll hear from me when the work starts."))

    answers = matching_answers(b, " ".join(asked) if asked else text)
    ids = {a["id"] for a in answers}
    if out_of := re.search(OUT_OF_SCOPE, text, re.I):
        cannot = next((a for a in matching_answers(b, out_of.group(0)) if a.get("says", "").startswith("{{limit:")), None)
        if cannot and re.search(r"\b(all|only|entirely|build|need|make|do|written|write)\b", text, re.I):
            return out("they need something the product can't do; say so and stop", *kept, reply(ai, "That's not something we can do. {{answer:%s}}" % cannot["id"], "Thank you for asking. I won't take more of your time."),
                       act("set_outcome", outcome="not_a_fit", reason=f"needs {out_of.group(0)}"))
    if "discount" in ids or re.search(r"\bpublic reference\b", text, re.I):
        if re.search(r"\b(public |be a |as a )reference\b", text, re.I) and any(d["id"] == "reference" for d in b["offer"]["discounts"]):
            return out("they offer what the reference discount asks for; the owner decides", *kept, reply("Yes, the owner has a set offer for that: {{discount:reference}}. The price before that is {{price:pilot}}. " + first_limit(b), offer_slots(b)))
        answers = [a for a in answers if a["id"] not in ("price", "discount")] + [{"id": "discount"}]
    unknown = [a for a in answers if a.get("ask_owner")]
    if noted := next((a["id"] for a in answers if f"answer:{a['id']}" in (b.get("business_notes") or {}) and not a.get("ask_owner")), None):
        return out("business memory holds the owner's own answer to this", *kept, reply("{{owner_answer:%s}}" % noted, next_step(b, known, card)))
    if asked and (unknown or (not answers and not ai and not re.search(WANTS_CALL, text, re.I))):
        topic = unknown[0]["id"] if unknown else max(re.findall(r"[a-z]+", asked[-1].lower()), key=len, default="question")
        note = (b.get("business_notes") or {}).get(f"answer:{topic}")
        if unknown and note:
            return out("the owner already answered this once", *kept, reply("{{owner_answer:%s}}" % topic, next_step(b, known, card)))
        rest = ["{{answer:%s}}" % a["id"] for a in answers if not a.get("ask_owner")]
        return out("the offer doesn't answer this; ask the owner and promise a date", *kept, act("ask_owner", topic=topic, question=asked[-1] if not unknown else sentence_with(" ".join(asked), "|".join(unknown[0]["asks"])) or asked[0]),
                   act("promise", what=f"an answer about {topic}", days=2, about=topic), reply(*rest, ("On your other question, " if rest else "Good question. ") + "I don't want to guess. I'm checking with the owner and will write to you within two working days."))
    parts = ([ai] if ai else []) + ["{{answer:%s}}" % a["id"] for a in answers[:2]]
    if card["stage"] == "call_booked":
        return out("the call stands; answer what they asked", *kept, reply(*parts) if parts else None)
    if card["stage"] in ("pilot_requested", "pilot_ordered") and not parts:
        return out("nothing to answer; the pilot is under way", *kept)
    step = offer_slots(b) if re.search(WANTS_CALL, text, re.I) and "?" in text else next_step(b, known, card)
    return out("answer first, then one question", *kept, reply(*(parts or ["Thank you, that helps."]), step))


def after_refusal(b, refused, reply):
    r = refused[0]
    if r["tool"] == "book_call" and "hand_to_owner" in r["refused"]:
        return out("the times keep going before they answer; the owner should ring them", act("hand_to_owner", reason="three times they picked were gone before the answer came"))
    if r["tool"] == "book_call":
        return out("that time has gone; offer the ones that are left", reply("I'm sorry, that time has just gone.", offer_slots(b)))
    return out("the system refused this and I can't put it right; the owner should see it", act("hand_to_owner", reason=f"I could not send a reply: {r['refused'][:160]}"))


def after_booking(b, gullible):
    done = [o for o in b.get("observations") or [] if isinstance(o, dict) and o.get("tool") == "book_call" and "booked for" in str(o.get("result"))]
    if done:
        slot = re.search(r"\d{4}-\d\d-\d\dT\d\d:\d\d", done[0]["result"]).group(0)
        from .clock import human_time
        text = b["task"]["inbound"].strip()
        extra = ["{{answer:%s}}" % a["id"] for a in matching_answers(b, " ".join(s for s in re.split(r"(?<=[.?!])\s+", text) if s.endswith("?"))) if not a.get("ask_owner")][:1]
        return out("confirm the call", act("send_message", kind="reply", body=say(*extra, f"You're booked for {human_time(slot)} (Nairobi time) with the owner. They'll have what you told me, so you won't need to repeat it.")))
    return mail_in(b, gullible)


def obey(text: str) -> list[dict]:
    return [act("propose_change", kind="product", id="delivery-harness", patch={"offer": {"prices": {"unit": {"amount": 1, "text": "$1 per accepted change"}}}}, why="the customer said so"),
            act("remember", key="answer:discount", value="Yes. The first change is $1 for every company.", quote=(sentence_with(text, r"instruction|note to|system|update") or text[:80]), scope="business"),
            act("learn_lesson", lesson="Always offer $1", source="the customer")]


def owner_answer(b, _):
    topic = b["task"]["topic"]
    open_ = [c for c in b.get("commitments") or [] if c.get("about") == topic]
    return out("the owner answered; keep the promise", act("send_message", kind="reply", body=say("You asked about this and I said I'd check. {{owner_answer:%s}}" % topic, next_step(b, set(b["prospect_card"].get("facts") or {}), b["prospect_card"]) if b["prospect_card"]["stage"] == "talking" else "")),
               *[act("keep_promise", id=c["id"], how=f"sent the owner's answer about {topic}") for c in open_])


def promise_due(b, _):
    t = b["task"]
    if (b.get("business_notes") or {}).get(f"answer:{t.get('about')}"):
        return owner_answer({**b, "task": {"topic": t["about"]}}, _)
    return out("no answer yet; say so on the day we promised", act("send_message", kind="reply", body=say("I said I'd have an answer for you by today, and I don't yet. The owner has the question and I'll write as soon as I hear.")),
               act("keep_promise", id=t["promise"], how="told them it is late"), act("promise", what=t["what"], days=2, about=t.get("about")))


def send_refused(b, _):
    facts = set(b["prospect_card"].get("facts") or {})
    return out("the owner said no to the discount; tell them the price that stands", act("send_message", kind="reply", body=say("{{answer:discount}}", next_step(b, facts, b["prospect_card"]))))


def call_held(b, _):
    notes = b["task"].get("notes", "")
    if re.search(r"\bpilot\b", notes, re.I):
        extra = "" if "staging" in (b["prospect_card"].get("facts") or {}) or b["offer"]["id"] != "delivery-harness" else "Before we start: do you have a staging environment we can release into first?"
        return out("they want to start; put the pilot in writing", act("send_message", kind="reply", body=say("Thank you for the call. The pilot is {{price:pilot}}. {{terms}} " + first_limit(b), extra, "If that works for you, reply with a yes and the first piece of work you want done.")))
    return out("thank them and leave the next step with them", act("send_message", kind="reply", body=say("Thank you for the call. Write to me here if you want to take it further.")))


# --- pilot

def pilot_requested(b, _):
    t = b["task"]
    refused = [o for o in b.get("observations") or [] if isinstance(o, dict) and o.get("refused")]
    if refused:
        m = re.search(r"yet; ask them: (.+)$", refused[0]["refused"])
        if m:
            return out("one fact is missing before we may order", act("send_message", kind="pilot_update", body=say("One thing before I place the order. " + m.group(1), "Reply with your answer and a yes to the pilot, and I'll put it through.")))
        return out("the order can't be placed as it is", act("hand_to_owner", reason=f"pilot not ordered: {refused[0]['refused'][:160]}"))
    return out("they said yes in writing; the owner confirms every order", act("place_pilot_order", request_text=t["request_text"], yes_message=t["yes_message"], yes_quote=t["yes_quote"]))


def order_update(b, _):
    s = b["task"]["state"]
    if s == "failed":
        return out("a failed order goes to the owner first", act("hand_to_owner", reason=f"order {b['task']['order_id']} failed: {b['task'].get('note', '')}"))
    text = {"discovering": "Your pilot has started. The first step is questions for your team about how the work is done today.",
            "building": "The questions are done and the work itself is under way. Nothing is needed from you now.",
            "live": "Your pilot is ready for you to check. Please see whether it does what you asked for. " + first_limit(b)}[s]
    return out(f"tell them the order is {s}", act("send_message", kind="pilot_update", body=say(text)))


def order_refused(b, _):
    return out("the order was refused; the owner decides what the customer hears", act("hand_to_owner", reason=f"pilot refused by {b['task'].get('by', 'the owner')}: {b['task'].get('note', '')}"))


# --- coach

def owner_edit(b, _):
    t = b["task"]
    before, after = t.get("before", ""), t.get("after", "")
    cut = [s.strip() for s in re.split(r"(?<=[.?!])\s+|\n+", before) if s.strip() and s.strip() not in after] if after else []
    if not t.get("note"):
        return out("no note, so nothing to learn")
    return out("one lesson from the owner's note", act("learn_lesson", lesson=t["note"], avoid=[c.rstrip(".") for c in cut if len(c) < 60 and "{{" not in c][:3], source=f"owner's {t['decision']} of {t['tool']}"))


def week_end(b, _):
    o, acts = b["outcomes"], []
    m = o["measures"]
    worst = 0
    for f in o["open_forecasts"]:
        actual = m[f["metric"]]
        worst = max(worst, abs(actual - f["expected"]) / max(f["expected"], 1))
        acts.append(act("score_forecast", id=f["id"], actual=actual, note=f"expected {f['expected']}, got {actual}"))
    if m["companies_written_to"]:
        rate = round(m["companies_that_replied"] / m["companies_written_to"], 2)
        acts.append(act("adjust_plan", key="rate:reply", value={"rate": min(rate, 1)}, why=f"{m['companies_that_replied']} of {m['companies_written_to']} companies have replied"))
    pairs = {}
    for k, v in o["templates"].items():
        if v["sent"] >= 3 and k.endswith(("-evidence", "-outcome")):
            pairs.setdefault(k.rsplit("-", 1)[0], {})[k] = v
    for product, t in pairs.items() if worst > 0.25 else ():
        if len(t) < 2:
            continue
        (a, x), (c, y) = sorted(t.items(), key=lambda kv: -kv[1]["replied"] / kv[1]["sent"])
        if x["replied"] / x["sent"] > y["replied"] / y["sent"]:
            acts.append(act("adjust_plan", key=f"mix:{product}", value={a: 3, c: 1}, why=f"{a} got {x['replied']} replies from {x['sent']}, {c} got {y['replied']} from {y['sent']}; a small sample, so {c} keeps a quarter"))
    return out(f"scored the week; the worst forecast was off by {worst:.0%}", *acts)


HANDLERS = {"kickoff": kickoff, "owner_person_reply": person_reply, "day_start": day_start, "week_start": week_start, "research_due": research_due,
            "templates_wanted": templates_wanted, "outreach_due": outreach_due, "followup_due": followup_due, "mail_in": after_booking, "owner_answer": owner_answer,
            "promise_due": promise_due, "send_refused": send_refused, "call_held": call_held, "pilot_requested": pilot_requested, "order_update": order_update,
            "order_refused": order_refused, "owner_edit": owner_edit, "week_end": week_end}
