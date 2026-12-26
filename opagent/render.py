"""Turns a draft with slots into the text a prospect reads.

An agent writes {{price:unit}}; this module fills it from the live registry entry when the message
is sent, and records the entry, version and evidence file behind each fact. An agent therefore can't
quote a price that is out of date, or one that nobody approved.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .clock import human, human_time

SLOT = re.compile(r"\{\{\s*([a-z_]+)(?::([A-Za-z0-9_.-]+))?\s*\}\}")


@dataclass
class Rendered:
    text: str = ""
    used: list[dict] = field(default_factory=list)   # kind, id, entry, version, evidence
    errors: list[str] = field(default_factory=list)

    def ids(self, kind: str) -> set[str]:
        return {u["id"] for u in self.used if u["kind"] == kind}


def render(raw: str, *, registry, memory, product_id: str | None, person: dict | None, slots: list[str],
           hook: str = "") -> Rendered:
    out = Rendered()
    product = registry.product(product_id) if product_id else None
    entry = f"product:{product_id}" if product else None
    version = registry.version("product", product_id) if product else None

    def fill(m: re.Match) -> str:
        kind, id = m.group(1), m.group(2)
        found, evidence = None, None
        if kind == "name":
            found = (person or {}).get("name", "").split(" ")[0] or None
        elif kind == "hook":
            found = hook or None
        elif kind == "sign":
            return registry.owner()["voice"]["signature"]
        elif kind == "ai":
            found = registry.owner()["voice"]["ai_answer"]
        elif kind == "slot":
            found = human_time(slots[int(id) - 1]) if id and id.isdigit() and 0 < int(id) <= len(slots) else None
        elif kind == "owner_answer":
            row = memory.get("business", "owner", f"answer:{id}")
            found = row["value"] if row else None
            evidence = row["source"] if row else None
        elif product and kind in ("claim", "limit"):
            c = next((c for c in product[kind + "s"] if c["id"] == id), None)
            found, evidence = (c["text"], c["evidence"]["file"]) if c else (None, None)
        elif product and kind == "price":
            found = product["offer"]["prices"].get(id, {}).get("text")
        elif product and kind == "discount":
            found = next((d["text"] for d in product["offer"]["discounts"] if d["id"] == id), None)
        elif product and kind == "answer":
            a = next((a for a in product["answers"] if a["id"] == id and a["text"]), None)
            found = SLOT.sub(fill, a["text"]) if a else None
        elif product and kind == "terms":
            found = product["offer"]["pilot_terms"]
        elif product and kind == "product":
            found = product["name"]
        elif product and kind == "outcome":
            found, evidence = product["delivers"]["outcome"], product["delivers"]["evidence"]["file"]
        if not found:
            out.errors.append(f"nothing approved to put in {m.group(0)}")
            return m.group(0)
        use = {"kind": kind, "id": id or kind}
        if kind in ("claim", "limit", "price", "discount", "answer", "terms", "outcome"):
            use |= {"entry": entry, "version": version}
        if kind == "slot":
            use["at"] = slots[int(id) - 1]
        if evidence:
            use["evidence"] = evidence
        if use not in out.used:
            out.used.append(use)
        return found

    text = SLOT.sub(fill, raw)
    # The same limit can arrive through two answers; say it once.
    seen, parts = set(), []
    for sentence in re.split(r"(?<=[.?!])(?=[ \n])", text):
        key = sentence.strip()
        if len(key) > 40 and key in seen:
            continue
        seen.add(key)
        parts.append(sentence)
    out.text = re.sub(r"[ \t]+\n", "\n", "".join(parts)).strip()
    return out


def prose(raw: str) -> str:
    """What the agent wrote itself, with every slot taken out."""
    return SLOT.sub(" ", raw)


__all__ = ["render", "prose", "Rendered", "SLOT", "human"]
