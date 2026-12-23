"""Writes memory and traces out as files a person can read."""
from __future__ import annotations

import json
from pathlib import Path

import yaml


def _dump(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110), encoding="utf-8", newline="\n")


def export_memory(sys, folder: Path, at: str) -> None:
    """All three scopes as they stand now: every value with its source, how far it is trusted, and its time."""
    def rows(where, *args):
        out = []
        for r in sys.store.q(f"SELECT * FROM memory WHERE {where} ORDER BY id", *args):
            v = r["value"]
            row = {"key": r["key"], "value": json.loads(v) if v[:1] in "{[" else v, "source": r["source"], "trust": r["trust"], "at": r["at"]}
            if r["kind"] != "fact":
                row["kind"] = r["kind"]
            if r["replaced_by"]:
                row["replaced"] = True
            if r["forgotten_at"]:
                row["forgotten_at"] = r["forgotten_at"]
            out.append(row)
        return out

    head = {"as_of": at}
    _dump(folder / "business.yaml", {**head, "owner_and_voice": rows("scope='business'")})
    _dump(folder / "work.yaml", {**head, "forecasts_plans_reports": rows("scope='work' AND kind IN ('forecast','plan','report')"),
                                 "pipeline": {r["prospect"]: f"{r['stage']}: {r['reason']}" for r in sys.store.q("SELECT * FROM pipeline ORDER BY prospect")},
                                 "never_contact": {"addresses": sys.store.one("SELECT COUNT(*) n FROM suppression")["n"], "kept_as": "a one-way hash of each address"}})
    people = {}
    for r in sys.store.q("SELECT prospect FROM pipeline ORDER BY prospect"):
        facts, promises = rows("scope='prospect' AND subject=?", r["prospect"]), rows("scope='work' AND subject=? AND kind='commitment'", r["prospect"])
        if facts or promises:
            people[r["prospect"]] = {"facts": facts, **({"promises": promises} if promises else {})}
    _dump(folder / "prospects.yaml", {**head, "prospects": people})


def scrub(folder: Path, prospect: str, at: str) -> None:
    for p in folder.glob("*/prospects.yaml"):
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        if prospect in d["prospects"]:
            d["prospects"][prospect] = {"forgotten_at": at}
            _dump(p, d)
    for p in folder.glob("*/work.yaml"):
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        d["pipeline"][prospect] = "forgotten: asked to be forgotten"
        _dump(p, d)


def export_traces(sys, folder: Path) -> None:
    """One JSONL file per company, one for the business, and the exact text of every context block."""
    folder.mkdir(parents=True, exist_ok=True)
    for r in sys.store.q("SELECT DISTINCT subject FROM trace"):
        with open(folder / f"{r['subject'] or 'business'}.jsonl", "w", encoding="utf-8", newline="\n") as f:
            for x in sys.store.q("SELECT line FROM trace WHERE subject=? ORDER BY seq", r["subject"]):
                f.write(x["line"] + "\n")
    with open(folder / "blocks.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for r in sys.store.q("SELECT sha, text FROM blobs ORDER BY sha"):
            f.write(json.dumps({"sha": r["sha"], "text": r["text"]}) + "\n")


def lines(sys, type: str | None = None) -> list[dict]:
    out = [json.loads(r["line"]) for r in sys.store.q("SELECT line FROM trace ORDER BY seq")]
    return [x for x in out if not type or x["type"] == type]
