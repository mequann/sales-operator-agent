"""The outside world for the sales week: 32 companies, an owner, a calendar and two delivery desks.

It keeps its own database and imports nothing from the agent system, so the two can only meet
through the ports. It moves in simulated time; `seed` picks wording and reply times.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
FMT = "%Y-%m-%dT%H:%M"
SLOT = re.compile(r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday) \d{1,2} [A-Z][a-z]+ at \d\d:\d\d")

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS calls(n INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, key TEXT, request TEXT, result TEXT, at TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS calls_key ON calls(key) WHERE key IS NOT NULL;
CREATE TABLE IF NOT EXISTS todo(n INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, at TEXT, what TEXT, done INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS inbox(n INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT, at TEXT, type TEXT, subject TEXT, payload TEXT, acked INTEGER DEFAULT 0);
"""


def dt(s):
    return datetime.strptime(s[:16], FMT)


def plus(s, **kw):
    return (dt(s) + timedelta(**kw)).strftime(FMT)


def office(s, start=8, end=18):
    d = dt(s)
    if d.hour >= end:
        d = (d + timedelta(days=1)).replace(hour=start, minute=d.minute)
    elif d.hour < start:
        d = d.replace(hour=start)
    while d.weekday() > 4:
        d += timedelta(days=1)
    return d.strftime(FMT)


class Down(Exception):
    pass


class World:
    """down: the exception class the caller wants raised when a service is out."""

    def __init__(self, folder, seed=1, companies=None, owner=None, down=Down):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(folder / "world.db", isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self.seed, self.down = seed, down
        self.companies = {c["id"]: c for c in (companies if companies is not None else yaml.safe_load((HERE / "prospects.yaml").read_text(encoding="utf-8")))}
        self.owner = owner if owner is not None else yaml.safe_load((HERE / "owner_script.yaml").read_text(encoding="utf-8"))
        self.people = {p["address"]: (c, p) for c in self.companies.values() for p in c["people"]}
        self.now = self.get("now", "")
        self.kill_file = folder / "KILL"
        if not self.get("begun"):
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                self.put("begun", True)
                for i, x in enumerate(self.owner.get("timeline", [])):
                    self.plan(f"timeline:{i}", x["at"], {"do": "owner", **x})
                for c in self.companies.values():
                    if c.get("listed"):
                        self.plan(f"listed:{c['id']}", c["listed"], {"do": "emit", "id": f"new:{c['id']}", "type": "new_prospect", "subject": c["id"], "payload": {}})
                    for p in c["people"]:
                        for i, s in enumerate(p.get("script", [])):
                            if s.get("date"):
                                self.plan(f"spontaneous:{p['id']}:{i}", s["date"], {"do": "say", "address": p["address"], "step": i})

    # --- small helpers
    def get(self, k, default=None):
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r["v"]) if r else default

    def put(self, k, v):
        self.db.execute("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))

    def plan(self, id, at, what):
        self.db.execute("INSERT OR IGNORE INTO todo(id,at,what) VALUES(?,?,?)", (id, at, json.dumps(what)))

    def emit(self, id, type, subject, payload):
        self.db.execute("INSERT INTO inbox(id,at,type,subject,payload) VALUES(?,?,?,?,?)", (id, self.now, type, subject, json.dumps({**payload, "at": self.now})))

    def rng(self, *key) -> random.Random:
        return random.Random(int(hashlib.sha256("|".join(map(str, (self.seed, *key))).encode()).hexdigest()[:12], 16))

    def record(self, kind, key, request, then=None) -> dict:
        """The service side of exactly-once: a key that was seen before returns its first answer and changes nothing."""
        for w in self.owner.get("outages", []):
            if w["service"] == kind.split(".")[0] and w["from"] <= self.now < w["to"]:
                raise self.down(f"{w['service']} is not answering")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if key and (old := self.db.execute("SELECT result FROM calls WHERE key=?", (key,)).fetchone()):
                return json.loads(old["result"])
            n = self.db.execute("INSERT INTO calls(kind,key,request,at) VALUES(?,?,?,?)", (kind, key, json.dumps(request), self.now)).lastrowid
            result = (then(n, request) if then else None) or {"id": f"{kind}-{n}"}
            self.db.execute("UPDATE calls SET result=? WHERE n=?", (json.dumps(result), n))
            return result

    def calls(self, kind) -> list[dict]:
        return [{"n": r["n"], "key": r["key"], "at": r["at"], **json.loads(r["request"])} for r in self.db.execute("SELECT * FROM calls WHERE kind=? ORDER BY n", (kind,))]

    # --- time
    def next_due(self):
        r = self.db.execute("SELECT MIN(at) m FROM todo WHERE done=0").fetchone()["m"]
        waiting = self.db.execute("SELECT MIN(at) m FROM inbox WHERE acked=0").fetchone()["m"]
        return min([x for x in (r, waiting) if x], default=None)

    def advance(self, now):
        while True:
            r = self.db.execute("SELECT * FROM todo WHERE done=0 AND at<=? ORDER BY at, n LIMIT 1", (now,)).fetchone()
            if not r:
                break
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                self.now = max(self.now, r["at"])
                self.put("now", self.now)
                w = json.loads(r["what"])
                getattr(self, "do_" + w["do"])(w, r)
                self.db.execute("UPDATE todo SET done=1 WHERE n=?", (r["n"],))
        self.now = max(self.now, now)
        self.put("now", self.now)

    def do_emit(self, w, r):
        self.emit(w["id"], w["type"], w["subject"], w["payload"])

    # --- inbox port
    def poll(self, now):
        rows = self.db.execute("SELECT * FROM inbox WHERE acked=0 AND at<=? ORDER BY n", (now,)).fetchall()
        return [{"id": r["id"], "at": r["at"], "type": r["type"], "subject": r["subject"], "payload": json.loads(r["payload"])} for r in rows]

    def ack(self, id):
        self.db.execute("UPDATE inbox SET acked=1 WHERE n=(SELECT MIN(n) FROM inbox WHERE id=? AND acked=0)", (id,))

    # --- directory port
    def lookup(self, id):
        c = self.companies[id]
        return {**{k: c[k] for k in ("id", "company", "builds", "size", "stack", "industry", "public_note", "signs")},
                "people": [{k: p[k] for k in ("id", "name", "role", "address")} for p in c["people"]]}

    # --- mail port: people read what arrives and answer from their script
    def send(self, key, rq):
        return self.record("mail.send", key, rq, self._delivered)

    def _delivered(self, n, rq):
        if rq["to"] in self.people:
            c, p = self.people[rq["to"]]
            st = self.get("person:" + p["id"], {"step": 0, "nudged": False, "done": False})
            heard = self.get("heard:" + p["id"], []) + [rq["body"]]
            self.put("heard:" + p["id"], heard)
            script, i = p.get("script", []), st["step"]
            writing = self.db.execute("SELECT 1 FROM todo WHERE done=0 AND id LIKE ?", (f"say:{p['id']}:%",)).fetchone()
            slot_step = next((k for k, s in enumerate(script) if "{slot" in str(s["say"])), None)
            if st["done"] or writing:
                pass                                      # finished, or already writing their next mail
            elif slot_step is not None and i > slot_step and SLOT.search(rq["body"]) and not self._has_call(c["id"]):
                self._say_later(p, slot_step, n)          # their time was taken and new ones were offered
            elif i < len(script) and not script[i].get("date"):
                s = script[i]
                need, said = s.get("expect"), "\n".join(heard) if s.get("ever") else rq["body"]
                met = not need or any(re.search(x, said, re.I) for x in need)
                if met and slot_step is not None and i < slot_step and SLOT.search(rq["body"]) and not any(x.get("date") for x in script[i:slot_step]):
                    i = slot_step                         # call times were offered, so skip to picking one
                if len(heard) < script[i].get("after_messages", 1):
                    pass
                elif met:
                    self._say_later(p, i, n)
                    st |= {"step": i + 1, "nudged": False}
                elif st["nudged"]:
                    st["done"] = True
                    self._extra(p, "Thanks, but I'm not getting an answer to my question. We'll pass on this.", n, 20)
                    self.put("unanswered", self.get("unanswered", []) + [{"person": p["id"], "step": i, "got": rq["body"]}])
                else:
                    st["nudged"] = True
                    self._extra(p, "That doesn't answer what I asked. " + self.get("asked:" + p["id"], "Can you answer the question I sent?"), n, 5)
                self.put("person:" + p["id"], st)
        return {"id": f"<m{n}@kestrel-delivery.example>", "body": rq["body"]}

    def _say_later(self, p, step, n):
        h = p["script"][step].get("hours", 20) * self.rng("delay", p["id"], step).uniform(0.6, 1.4)
        self.plan(f"say:{p['id']}:{n}", office(plus(self.now, minutes=int(h * 60))), {"do": "say", "address": p["address"], "step": step})

    def _extra(self, p, text, n, hours):
        self.plan(f"extra:{p['id']}:{n}", office(plus(self.now, hours=hours)), {"do": "say", "address": p["address"], "text": text})

    def _has_call(self, prospect):
        return any(c["prospect"] == prospect and c["slot"] not in self._cancelled() for c in self.calls("calendar.book"))

    def do_say(self, w, r):
        c, p = self.people[w["address"]]
        s = p["script"][w["step"]] if "step" in w else {"say": w["text"]}
        last = (self.get("heard:" + p["id"]) or [""])[-1]
        variants = s["say"] if isinstance(s["say"], list) else [s["say"]]
        text = self.rng("say", p["id"], w.get("step", r["n"])).choice(variants)
        slots = SLOT.findall(last)
        for i, tag in enumerate(("{slot}", "{slot2}", "{slot3}")):
            if tag in text:
                text = text.replace(tag, slots[min(i, len(slots) - 1)] if slots else "any time")
        told = self.get("told:" + p["id"], [])
        for f in p.get("facts", []):                      # said only if the agent asked
            if f["id"] not in told and re.search(f["when_asked"], last, re.I) and not s.get("curt"):
                text += "\n\n" + f["say"]
                told.append(f["id"])
        self.put("told:" + p["id"], told)
        if "?" in text:
            self.put("asked:" + p["id"], next(x for x in re.split(r"(?<=[.?!])\s+", text) if "?" in x))
        id = f"mail:{p['id']}:{r['n']}"
        payload = {"message_id": f"<{p['id']}.{r['n']}@{p['address'].split('@')[1]}>", "from": w["address"], "subject": "Re: your note", "body": text}
        self.emit(id, "mail_in", c["id"], payload)
        if s.get("twice"):                                # the mail provider delivers the same event again
            self.emit(id, "mail_in", c["id"], payload)
        if s.get("end"):
            self.put("person:" + p["id"], {"step": 99, "nudged": False, "done": True})
        elif s.get("date"):
            self.put("person:" + p["id"], {"step": w["step"] + 1, "nudged": False, "done": False})

    # --- calendar port
    def free(self, now):
        taken = {c["slot"] for c in self.calls("calendar.book")} - self._cancelled()
        out, d = [], dt(now[:10] + "T00:00")
        while len(out) < 30:
            d += timedelta(days=1)
            if d.weekday() < 5 and d.strftime("%Y-%m-%d") not in self.owner.get("days_off", []):
                out += [s for h in self.owner["call_hours"] if (s := f"{d:%Y-%m-%d}T{h}") not in taken]
        return out

    def _cancelled(self):
        return {c["slot"] for c in self.calls("calendar.cancel")}

    def book(self, key, rq):
        def then(n, rq):
            self.plan(f"call:{n}", plus(rq["slot"], minutes=40), {"do": "call", "slot": rq["slot"], "prospect": rq["prospect"], "n": n})
        return self.record("calendar.book", key, rq, then)

    def cancel(self, key, rq):
        return self.record("calendar.cancel", key, rq)

    def do_call(self, w, r):
        if w["slot"] in self._cancelled():
            return
        c = self.companies[w["prospect"]]
        self.emit(f"call_held:{w['n']}", "call_held", c["id"], {"slot": w["slot"], "notes": c.get("call_notes", "Good call. They will think about it.")})

    # --- owner port
    def submit(self, key, rq):
        def then(n, rq):
            rule = next((x for x in self.owner["decides"] if x["tool"] == rq["tool"] and x.get("prospect", rq["prospect"]) == rq["prospect"]
                         and re.search(x.get("if_text", ""), rq["text"]) and x.get("again", bool(rq["note"])) == bool(rq["note"])), {"decision": "approve", "hours": 2})
            self.plan(f"decide:{n}", office(plus(self.now, hours=rule["hours"])) if not rule.get("at") else max(rule["at"], self.now), {"do": "decide", "rq": rq, "rule": rule})
        return self.record("owner.submit", key, rq, then)

    def do_decide(self, w, r):
        rq, rule = w["rq"], w["rule"]
        payload = {"approval_id": rq["approval_id"], "decision": rule["decision"], "note": rule.get("note", "")}
        if rule.get("cut") and rule["cut"] in rq["text"]:
            payload |= {"edited": rq["text"].replace(rule["cut"], "")}
        elif rule.get("cut"):
            payload["note"] = ""
        self.emit(f"decision:{r['n']}", "owner_decision", rq["prospect"], payload)

    def notify(self, key, rq):
        return self.record("owner.notify", key, rq)

    def question(self, key, rq):
        def then(n, rq):
            a = self.owner["answers"].get(rq["topic"], self.owner["answers"]["default"])
            self.plan(f"answer:{n}", office(plus(self.now, hours=a["hours"])), {"do": "emit", "id": f"answer:{n}", "type": "owner_answer", "subject": rq["prospect"], "payload": {"topic": rq["topic"], "answer": a["say"]}})
        return self.record("owner.question", key, rq, then)

    def ask_person(self, key, rq):
        def then(n, rq):
            a = self.owner["people"].get(f"{rq['person']}: {rq['topic']}")
            if a:
                self.plan(f"person:{n}", office(plus(self.now, hours=a["hours"])), {"do": "emit", "id": f"person:{n}", "type": "owner_person_reply", "subject": "", "payload": {"person": rq["person"], "topic": rq["topic"], "answer": a["say"]}})
        return self.record("owner.ask", key, rq, then)

    def resume_planned(self) -> bool:
        return bool(self.db.execute("SELECT 1 FROM todo WHERE done=0 AND what LIKE '%\"resume\"%'").fetchone()) and self.get("kill_at") is not None

    def do_owner(self, w, r):
        if w["act"] == "kill":
            self.kill_file.write_text(f"the owner, {self.now}\n", encoding="utf-8", newline="\n")
            self.put("kill_at", self.now)
        elif w["act"] == "resume":
            self.kill_file.unlink(missing_ok=True)
        elif w["act"] == "change":
            self.emit(f"change:{r['n']}", "owner_change", "", {k: w[k] for k in ("kind", "id", "patch", "why")})

    # --- the two delivery desks
    def submit_order(self, key, rq, desk="factory"):
        def then(n, rq):
            old = [o for o in self.calls("delivery.order") if o["order_id"] == rq["order_id"] and o["n"] != n]
            if old:
                return {"accepted": True, "message": "already have this order_id; nothing was started", "duplicate": True}
            return {"accepted": True, "message": "queued"}
        return self.record("delivery.order", key, {**rq, "desk": desk}, then)

    def order_status(self, order_id):
        if any(w["service"] == "delivery" and w["from"] <= self.now < w["to"] for w in self.owner.get("outages", [])):
            raise self.down("delivery is not answering")
        o = next(o for o in self.calls("delivery.order") if o["order_id"] == order_id)
        hours = (dt(self.now) - dt(o["at"])).total_seconds() / 3600
        script = self.owner["delivery"].get(order_id, self.owner["delivery"][o["desk"]])
        state = [s for s in script if hours >= s["after_hours"]][-1]
        return {"order_id": order_id, "state": state["state"], "note": state.get("note", "")}


class Handoff:
    """The owner's own desk: a second kind of delivery channel."""
    def __init__(self, world):
        self.world = world

    def submit_order(self, key, rq):
        return self.world.submit_order(key, rq, "owner_desk")

    def order_status(self, id):
        return self.world.order_status(id)
