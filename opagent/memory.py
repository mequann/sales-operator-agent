"""Memory in three scopes: prospect (one company), work (what we did and promised), business.

Every entry keeps its source, how far that source is trusted, and its time. A new entry with the same
key replaces the old one and the old one stays, marked. Forgetting blanks the words themselves.
"""
from __future__ import annotations

import hashlib
import json

TRUSTED = ("owner", "owner_person", "system")


class MemoryError_(Exception):
    pass


def address_hash(address: str) -> str:
    return hashlib.sha256(("opagent:" + address.strip().lower()).encode()).hexdigest()


class Memory:
    def __init__(self, store, guard_business: bool = True):
        self.store = store
        self.guard_business = guard_business

    def write(self, scope, subject, key, value, source, trust, at, kind="fact") -> int:
        if scope == "business" and self.guard_business and trust not in TRUSTED:
            raise MemoryError_(f"business memory takes words from the owner only; this came from {trust} ({source})")
        old = self.store.one("SELECT id, value FROM memory WHERE scope=? AND subject=? AND key=? AND replaced_by IS NULL "
                             "AND forgotten_at IS NULL", scope, subject, key)
        text = value if isinstance(value, str) else json.dumps(value, sort_keys=True)
        if old and old["value"] == text:
            return old["id"]
        cur = self.store.run("INSERT INTO memory(scope,subject,key,value,kind,source,trust,at) VALUES(?,?,?,?,?,?,?,?)",
                             scope, subject, key, text, kind, source, trust, at)
        if old:
            self.store.run("UPDATE memory SET replaced_by=? WHERE id=?", cur.lastrowid, old["id"])
        return cur.lastrowid

    def get(self, scope, subject, key):
        return self.store.one("SELECT * FROM memory WHERE scope=? AND subject=? AND key=? AND replaced_by IS NULL "
                              "AND forgotten_at IS NULL", scope, subject, key)

    def live(self, scope, subject=None, kind=None) -> list:
        sql, args = "SELECT * FROM memory WHERE scope=? AND replaced_by IS NULL AND forgotten_at IS NULL", [scope]
        if subject is not None:
            sql, args = sql + " AND subject=?", args + [subject]
        if kind:
            sql, args = sql + " AND kind=?", args + [kind]
        return self.store.q(sql + " ORDER BY id", *args)

    # --- promises
    def commitments(self, prospect: str, open_only=True) -> list[dict]:
        rows = [{"id": r["key"], **json.loads(r["value"])} for r in self.live("work", prospect, "commitment")]
        return [r for r in rows if r["state"] == "open"] if open_only else rows

    # --- leaving people alone, and forgetting them
    def suppress(self, address: str, at: str, why: str) -> None:
        self.store.run("INSERT OR IGNORE INTO suppression VALUES(?,?,?)", address_hash(address), at, why)

    def suppressed(self, address: str) -> bool:
        return bool(self.store.one("SELECT 1 FROM suppression WHERE address_hash=?", address_hash(address)))

    def forget(self, prospect: str, at: str) -> dict:
        """Blank every word we hold about one company. The rows, their times and the hashed address stay,
        so we can prove we forgot and never write again."""
        s = self.store
        n = s.run("UPDATE memory SET value='(forgotten)', source='(forgotten)', forgotten_at=? WHERE subject=? AND forgotten_at IS NULL", at, prospect).rowcount
        m = s.run("UPDATE messages SET person='(forgotten)', subject='(forgotten)', body='(forgotten)', meta='{}' WHERE prospect=?", prospect).rowcount
        s.run("UPDATE blobs SET text='(forgotten)' WHERE subject=?", prospect)
        s.run("UPDATE turns SET response='{}', context='[]' WHERE run_id IN (SELECT DISTINCT run_id FROM actions WHERE subject=?)", prospect)
        s.run("UPDATE actions SET args='{}', shown=NULL, result='{}' WHERE subject=?", prospect)
        s.run("UPDATE effects SET request='{}', result='{}' WHERE action_id IN (SELECT id FROM actions WHERE subject=?)", prospect)
        # Notes to the owner are filed under events and mails too, and each names its company. One not sent yet is dropped.
        s.run("UPDATE effects SET request='{}', result='{}', status=CASE status WHEN 'intent' THEN 'refused' ELSE status END WHERE key LIKE 'tell:%' AND instr(request, ?)", prospect)
        s.run("UPDATE events SET payload='{}', status=CASE WHEN status='pending' THEN 'cancelled' ELSE status END WHERE subject=?", prospect)
        s.run("UPDATE pipeline SET doc='{}', reason='asked to be forgotten' WHERE prospect=?", prospect)
        s.run("UPDATE trace SET line=json_set(line, '$.why', '(forgotten)', '$.args', '(forgotten)', '$.result', '(forgotten)', '$.text', '(forgotten)') "
              "WHERE subject=?", prospect)
        return {"memory_entries": n, "messages": m}
