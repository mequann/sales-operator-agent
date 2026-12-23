"""Durable state. One SQLite file per run; every state change is a transaction.

What lives here: registry versions, events (the agent's inbox and timers), runs and their
checkpointed turns, the outbox of side effects, memory, messages, approvals and the trace.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS registry(
  kind TEXT, id TEXT, version INTEGER, body TEXT, at TEXT, by TEXT, why TEXT,
  PRIMARY KEY(kind, id, version));
CREATE TABLE IF NOT EXISTS events(
  seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, type TEXT, subject TEXT, due_at TEXT,
  payload TEXT, status TEXT DEFAULT 'pending', cancel_key TEXT, cause TEXT);
CREATE INDEX IF NOT EXISTS events_due ON events(status, due_at, seq);
CREATE TABLE IF NOT EXISTS turns(
  run_id TEXT, turn INTEGER, response TEXT, usage TEXT, context TEXT, slots TEXT, PRIMARY KEY(run_id, turn));
CREATE TABLE IF NOT EXISTS actions(
  id TEXT PRIMARY KEY, run_id TEXT, agent TEXT, subject TEXT, tool TEXT, args TEXT, tier TEXT,
  rules TEXT, status TEXT, result TEXT, shown TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS effects(
  key TEXT PRIMARY KEY, action_id TEXT, tool TEXT, request TEXT, status TEXT, result TEXT, at TEXT, attempts INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS memory(
  id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT, subject TEXT, key TEXT, value TEXT, kind TEXT,
  source TEXT, trust TEXT, at TEXT, replaced_by INTEGER, forgotten_at TEXT);
CREATE INDEX IF NOT EXISTS memory_live ON memory(scope, subject, key, replaced_by, forgotten_at);
CREATE TABLE IF NOT EXISTS suppression(address_hash TEXT PRIMARY KEY, at TEXT, why TEXT);
CREATE TABLE IF NOT EXISTS pipeline(
  prospect TEXT PRIMARY KEY, stage TEXT, product TEXT, reason TEXT, at TEXT, doc TEXT);
CREATE TABLE IF NOT EXISTS messages(
  id TEXT PRIMARY KEY, prospect TEXT, person TEXT, direction TEXT, kind TEXT, subject TEXT,
  body TEXT, at TEXT, meta TEXT);
CREATE TABLE IF NOT EXISTS blobs(sha TEXT PRIMARY KEY, subject TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS trace(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, subject TEXT, line TEXT);
"""


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        # FULL sync is what lets a committed intent survive a power cut, not only a process kill.
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute(f"PRAGMA synchronous={os.environ.get('OPAGENT_SYNC', 'FULL')}")
        self.db.execute("PRAGMA secure_delete=ON")         # forgotten words are overwritten, not only unlinked
        self.db.executescript(SCHEMA)
        self._depth = 0

    @contextlib.contextmanager
    def tx(self):
        """Nested calls join the outer transaction."""
        if self._depth:
            yield
            return
        self.db.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        finally:
            self._depth = 0

    def q(self, sql: str, *args) -> list[sqlite3.Row]:
        return self.db.execute(sql, args).fetchall()

    def one(self, sql: str, *args):
        return self.db.execute(sql, args).fetchone()

    def run(self, sql: str, *args):
        return self.db.execute(sql, args)

    # --- meta
    def get(self, k: str, default=None):
        row = self.one("SELECT v FROM meta WHERE k=?", k)
        return json.loads(row["v"]) if row else default

    def put(self, k: str, v) -> None:
        self.run("INSERT INTO meta VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, json.dumps(v))

    # --- events
    def enqueue(self, id: str, type: str, due_at: str, subject: str = "", payload: dict | None = None,
                cancel_key: str = "", cause: str = "") -> bool:
        """False when the same event id is already known: that is how duplicates are dropped."""
        cur = self.run("INSERT OR IGNORE INTO events(id,type,subject,due_at,payload,cancel_key,cause) VALUES(?,?,?,?,?,?,?)",
                       id, type, subject, due_at, json.dumps(payload or {}), cancel_key, cause)
        return cur.rowcount == 1

    def next_event(self, listen_until: str = ""):
        """A running event is one a crash interrupted: it always goes first. Then the owner's changes that are due, so
        that no answer carries an old price or rule. Then mail that has already arrived, so that nothing we planned
        to say goes out before we have read what they said. Then whatever is due."""
        return self.one("SELECT * FROM events WHERE status IN ('running','pending') "
                        "ORDER BY status='running' DESC, type='owner_change' AND due_at<=? DESC, type='mail_in' AND due_at<=? DESC, due_at, seq LIMIT 1", listen_until, listen_until)

    def cancel(self, cancel_key: str) -> int:
        return self.run("UPDATE events SET status='cancelled' WHERE cancel_key=? AND status='pending'", cancel_key).rowcount

    # --- trace
    def trace(self, at: str, subject: str, line: dict) -> None:
        self.run("INSERT INTO trace(at,subject,line) VALUES(?,?,?)", at, subject, json.dumps(line, sort_keys=True))

    def blob(self, text: str, subject: str) -> str:
        h = sha(subject + "\0" + text)
        self.run("INSERT OR IGNORE INTO blobs VALUES(?,?,?)", h, subject, text)
        return h
