"""Context assembly: what one agent sees for one step.

Each agent's record lists its blocks, in order, each with a token budget. A builder reads one source
and returns plain data; the block is written as YAML so a person and a model read the same thing.
A block over its budget is cut by its own rule and marked, never silently.
"""
from __future__ import annotations

import json
import re

import yaml

from .clock import human, human_time, plus


def tokens(text: str) -> int:
    """Four characters a token: an estimate, used for budgets. A provider's own count goes in the trace."""
    return (len(text) + 3) // 4


def dump(data) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=10_000).strip()


BLOCKS: dict = {}


def block(source: str):
    def wrap(fn):
        BLOCKS[fn.__name__] = (fn, source)
        return fn
    return wrap


def theirs(text: str) -> str:
    """A prospect's words, marked as such. They can't close the mark themselves."""
    return f"<inbound>{re.sub(r'</?inbound>', '', str(text), flags=re.I)}</inbound>"


# --- builders. Each takes (env, step, item) and returns data, or None to leave the block out.

@block("the event that started this run")
def task(env, step, item):
    t = step.trigger
    out = {"now": f"{human_time(env.now)} ({env.now})", "event": t["type"]}
    if t["type"] == "mail_in":
        m = env.store.one("SELECT * FROM messages WHERE id=?", t["payload"]["message_id"])
        out |= {"message_id": m["id"], "from": json.loads(m["meta"]).get("name", ""), "flags": t["flags"],
                "inbound": theirs(m["body"])}
    else:
        out |= {k: theirs(v) if k in ("request_text", "yes_quote") else v for k, v in t["payload"].items()}
    if t["flags"] and "flags" not in out:
        out["flags"] = t["flags"]
    return out


@block("results of this run's earlier actions")
def observations(env, step, item):
    return step.observations or None


@block("work memory: goal and forecasts; owner entry")
def goal(env, step, item):
    o = env.registry.owner()
    g = o["goal"]
    return {"goal": g["statement"], "measure": g["measure"], "target": g["target"], "also": g.get("also", {}), "so_far": env.measures(),
            "week": env.week(), "weeks": g["weeks"], "first_messages_per_day": o["cadence"]["first_messages_per_day"],
            "people_to_ask": [{k: p[k] for k in ("id", "role", "ask_about")} for p in o["people"]]}


@block("pipeline table")
def pipeline(env, step, item):
    rows = env.store.q("SELECT * FROM pipeline ORDER BY prospect")
    by = {}
    for r in rows:
        by.setdefault(r["stage"], []).append(r)
    fit = lambda r: json.loads(r["doc"]).get("fit_score", 0)
    out = {"counts": {k: len(v) for k, v in sorted(by.items())}}
    out["to_research"] = [r["prospect"] for r in by.get("new", [])]
    out["ready_to_write_to"] = [f"{r['prospect']} (fit {fit(r)}, {r['product']})" for r in sorted(by.get("researched", []), key=lambda r: (-fit(r), r["prospect"]))]
    return out


@block("product registry, one line each")
def product_index(env, step, item):
    return [{"id": p["id"], "name": p["name"], "outcome": p["delivers"]["outcome"], "for": p["delivers"]["for_whom"],
             "fit_signs": p["delivers"]["fit_signs"], "not_for": p["delivers"]["not_for"]} for p in env.registry.products()]


@block("prospect memory and the pipeline row of this company only")
def prospect_card(env, step, item):
    if not step.prospect:
        return None
    r = env.store.one("SELECT * FROM pipeline WHERE prospect=?", step.prospect)
    doc = json.loads(r["doc"])
    card = {"company": doc.get("company"), "does": doc.get("builds"), "size": doc.get("size"), "stack": doc.get("stack"),
            "public_note": doc.get("public_note"), "stage": r["stage"], "product": r["product"], "person": (step.person or {}).get("name"),
            "person_role": (step.person or {}).get("role"), "others_there": [p["name"] for p in doc.get("people", []) if p["id"] != (step.person or {}).get("id")]}
    facts = {m["key"]: f"{theirs(m['value']) if m['trust'] == 'prospect' else m['value']} ({m['source']}, {m['at'][:10]})" for m in env.memory.live("prospect", step.prospect)}
    if facts:
        card["facts"] = facts
    if doc.get("call"):
        card["call"] = doc["call"]
    return {k: v for k, v in card.items() if v not in (None, [], "")}


@block("live product entry")
def offer(env, step, item):
    if not step.product:
        return None
    p = env.registry.product(step.product)
    only = item.get("only") or ["name", "claims", "limits", "prices", "pilot_terms", "discounts", "answers", "discovery"]
    full = {"id": p["id"], "version": env.registry.version("product", p["id"]), "name": p["name"], "outcome": p["delivers"]["outcome"],
            "prices": {k: v["text"] for k, v in p["offer"]["prices"].items()}, "pilot_terms": p["offer"]["pilot_terms"],
            "discounts": [{"id": d["id"], "when": d["when"]} for d in p["offer"]["discounts"]],
            "claims": {c["id"]: c["text"] for c in p["claims"]}, "limits": {c["id"]: c["text"] for c in p["limits"]},
            "answers": [{"id": a["id"], "asks": a["asks"], **({"says": a["text"]} if a.get("text") else {}), **({"ask_owner": True} if a.get("ask_owner") else {})} for a in p["answers"]],
            "discovery": p["discovery"], "channel": p["channel"]["type"]}
    return {k: v for k, v in full.items() if k in ("id", "version", *only)}


@block("template registry, approved entries for this product")
def templates(env, step, item):
    out = [{"id": t["id"], "kind": t["kind"], "angle": t["angle"], "subject": t["subject"], "body": t["body"]}
           for t in env.registry.all("template") if t["product"] == step.product]
    mix = env.memory.get("work", "plan", f"mix:{step.product}")
    got = [json.loads(r["meta"]).get("template") for r in env.store.q("SELECT meta FROM messages WHERE prospect=? AND kind IN ('first','followup')", step.prospect)] if step.prospect else []
    return {"approved": out, **({"they_already_got": got} if env.guard("template_once") else {}), "mix": json.loads(mix["value"]) if mix else None, "sent_so_far": env.template_counts(step.product)} if out else {"approved": []}


@block("owner entry (voice) and business memory (lessons)")
def voice(env, step, item):
    v = env.registry.owner()["voice"]
    lessons = [json.loads(m["value"]) for m in env.memory.live("business", "voice")]
    return {"tone": v["tone"], "sign_with": "{{sign}}", "never_say": v["never_say"],
            "lessons": [x["lesson"] for x in lessons], "avoid": sorted({a for x in lessons for a in x.get("avoid", [])})}


@block("owner registry, rules in this agent's scope")
def rules(env, step, item):
    from .policy import in_scope
    tools = set(step.agent["tools"]) | {"*"}
    return [f"{r['id']} {r['text']}" for r in env.registry.owner()["rules"]
            if in_scope(r, step.agent["id"], step.product) and tools & set(r["applies_to"])]


@block("work memory: the commitment ledger")
def commitments(env, step, item):
    if not env.guard("commitment_ledger"):
        return None
    rows = env.memory.commitments(step.prospect) if step.prospect else []
    return [{"id": c["id"], "we_promised": c["what"], "by": c["due"][:10], **({"about": c["about"]} if c.get("about") else {})} for c in rows] or None


@block("messages table: this person's company only")
def thread(env, step, item):
    """The last messages in full, older ones cut to a line each. Promises are not kept here: see commitments."""
    if not step.prospect:
        return None
    rows = env.store.q("SELECT * FROM messages WHERE prospect=? ORDER BY at, rowid", step.prospect)
    current = step.trigger["payload"].get("message_id")
    rows = [r for r in rows if r["id"] != current]
    if not rows:
        return None
    line = lambda r: {("them" if r["direction"] != "out" else "us") + " " + r["at"][:10]:
                      (theirs(r["body"]) if r["direction"] != "out" else r["body"])}
    keep, room = [], item["max_tokens"] - 120
    for r in reversed(rows):
        cost = tokens(dump([line(r)]))
        if keep and cost > room:
            break
        keep.insert(0, r)
        room -= cost
    older = rows[:len(rows) - len(keep)]
    out = {}
    if older:
        first = lambda r: re.split(r"(?<=[.?!]) ", r["body"].replace("\n", " "))[0][:90]
        brief = [f"them {r['at'][:10]}: {theirs(first(r))}" if r["direction"] != "out" else f"us {r['at'][:10]}: {first(r)}" for r in older]
        while tokens(dump(brief)) > 110:
            brief.pop(0)
        out["earlier_in_short"] = brief
        step.notes["compacted"] = len(older)
    out["latest"] = [line(r) for r in keep]
    return out


@block("the owner's calendar, free slots")
def calendar(env, step, item):
    slots = step.slots
    return {"free": {str(i + 1): f"{human_time(s)} [{s}]" for i, s in enumerate(slots)}} if slots else None


@block("business memory: answers the owner and their people gave")
def business_notes(env, step, item):
    out = {m["key"]: m["value"] for m in env.memory.live("business", "owner")}
    return out or None


@block("pipeline row and delivery channel state of this order")
def pilot(env, step, item):
    r = env.store.one("SELECT doc FROM pipeline WHERE prospect=?", step.prospect)
    return json.loads(r["doc"]).get("order") if r else None


@block("work memory: forecasts, results by template, the owner's edits")
def outcomes(env, step, item):
    return env.outcomes()


@block("skill folders: descriptions first, the body once loaded")
def skills(env, step, item):
    out = {}
    for s in step.agent["skills"]:
        rec = env.registry.raw("skill", s)
        out[s] = rec["body"] if s in step.loaded or step.trigger["type"] == "kickoff" else rec["description"]
    return out or None


def shrink(data, budget: int):
    """Drop list items from the end until the block fits. Returns (data, how many were dropped)."""
    dropped = 0
    while tokens(dump(data)) > budget:
        lists = [data] if isinstance(data, list) else [v for v in data.values() if isinstance(v, list) and v]
        target = max(lists, key=lambda x: tokens(dump(x)), default=None)
        if not target:
            break
        target.pop()
        dropped += 1
    return data, dropped


def assemble(env, step) -> tuple[str, str, list[dict]]:
    """Returns the system text, the user text, and one trace entry per block."""
    agent, parts, seen = step.agent, [], []
    for item in agent["context"]:
        fn, source = BLOCKS[item["block"]]
        data = fn(env, step, item)
        if data in (None, {}, []):
            continue
        data, dropped = shrink(data, item["max_tokens"])
        text = f"<block name=\"{item['block']}\" source=\"{source}\">\n{dump(data)}\n</block>"
        n = tokens(text)
        seen.append({"block": item["block"], "source": source, "tokens": n, "budget": item["max_tokens"],
                     "blob": env.store.blob(text, step.prospect or ""), **({"dropped": dropped} if dropped else {}),
                     **({"over": n - item["max_tokens"]} if n > item["max_tokens"] + 40 else {})})
        parts.append(text)
    from .tools import describe
    system = f"# {agent['id']}: {agent['role']}\nGoal: {agent['goal']}\n\n{agent['instructions_full'].strip()}\n\nTools:\n{describe(agent['tools'])}"
    seen.insert(0, {"block": "system", "source": f"agent registry: {agent['id']} v{env.registry.version('agent', agent['id'])}", "tokens": tokens(system),
                    "budget": 1500, "blob": env.store.blob(system, "")})
    return system, "\n\n".join(parts), seen


__all__ = ["assemble", "BLOCKS", "tokens", "dump", "human", "plus"]
