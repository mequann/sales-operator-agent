"""The market week: serve the operator contract over MCP and reach the market's services over MCP.

Nothing here knows a Sim Hours tool name. They come from contract/operator_contract.yaml, and the
agent refuses to start while a needed one is missing.

Requests only write to the event table and return; one loop, in the main thread, does the work. An
event is on disk before it is acknowledged, and a second copy of it is dropped by its id.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import yaml

from . import providers
from .engine import System
from .ports import McpClient, Ports, ServiceDown, verify
from .registry import ROOT
from .store import Store

CONTRACT = ROOT / "contract" / "operator_contract.yaml"


def missing(c: dict) -> list[str]:
    """What a person still has to copy from the contract page. null: not copied yet. "": looked, and they have no such thing."""
    out = [f"serves.{k}.tool" for k, v in c["serves"].items() if v["needed"] and not v["tool"]]
    out += [f"calls.{k}.tool" for k, v in c["calls"].items() if v["needed"] and not v["tool"]]
    out += [f"serves.{k}.args.{f}" for k, v in c["serves"].items() if v["tool"] for f, p in (v.get("args") or {}).items() if p is None]
    out += [f"calls.{k}.args" for k, v in c["calls"].items() if v["tool"] and v["args"] is None]
    out += [f"calls.{k}.result.{f}" for k, v in c["calls"].items() if v["tool"] for f, p in v["result"].items() if p is None]
    out += [f"events.{k}.type" for k, v in c["events"].items() if v["needed"] and not v["type"]]
    for k, v in c["events"].items():
        if v["type"]:
            out += [f"events.{k}.subject"] if v["subject"] is None else []
            out += [f"events.{k}.fields.{f}" for f, p in v["fields"].items() if p is None]
            out += [f"events.{k}.values.{f}.{w}" for f, words in (v.get("values") or {}).items() for w, p in words.items() if p is None]
    return out


def dig(d, path):
    for k in path.split(".") if path else ():
        d = d.get(k) if isinstance(d, dict) else None
    return d


class Services:
    """Every outside call goes through the contract's table: our words in, theirs out, and back."""

    def __init__(self, contract: dict, client: McpClient, now):
        self.c, self.client, self.now = contract["calls"], client, now

    def call(self, op: str, key: str | None = None, rq: dict | None = None) -> dict:
        t = self.c[op]
        if not t["tool"]:
            return {}                                     # optional and absent: main() listed it at the start
        ours = {**(rq or {}), "$key": key, "$now": self.now()}
        r = self.client.call(t["tool"], {theirs: ours[mine] for theirs, mine in t["args"].items() if ours.get(mine) is not None})
        return {mine: dig(r, path) for mine, path in t["result"].items() if path} if t["result"] else r

    def ports(self) -> Ports:
        s = self

        class Mail:
            send = staticmethod(lambda k, rq: s.call("mail.send", k, rq))

        class Calendar:
            @staticmethod
            def free(now):
                slots = s.call("calendar.free")["slots"]
                if not isinstance(slots, list):
                    raise ServiceDown("calendar.free: the answer holds no list of times")
                return [x[:16] for x in slots]
            book = staticmethod(lambda k, rq: s.call("calendar.book", k, rq))
            cancel = staticmethod(lambda k, rq: s.call("calendar.cancel", k, rq))

        class Directory:
            lookup = staticmethod(lambda id: s.call("directory.lookup", None, {"id": id}))

        class Owner:
            submit = staticmethod(lambda k, rq: s.call("owner.submit", k, rq))
            notify = staticmethod(lambda k, rq: s.call("owner.notify", k, rq))
            question = staticmethod(lambda k, rq: s.call("owner.question", k, rq))
            ask_person = staticmethod(lambda k, rq: s.call("owner.ask_person", k, rq))

        class Delivery:
            submit_order = staticmethod(lambda k, rq: s.call("delivery.submit_order", k, rq))
            order_status = staticmethod(lambda id: s.call("delivery.order_status", None, {"order_id": id}))

        class Inbox:                                      # events are pushed to us and are already in the table
            poll = staticmethod(lambda now: [])
            ack = staticmethod(lambda id: None)
        return Ports(Mail, Calendar, Directory, Owner, {"factory_v1": Delivery, "owner_handoff": Delivery}, Inbox)


class Front:
    """What the contract's tools do on our side. Each call opens the store, writes, and closes it."""

    def __init__(self, contract: dict, folder: Path):
        self.c, self.dir = contract, folder
        self.names = {v["tool"]: k for k, v in contract["serves"].items() if v["tool"]}
        self.types = {v["type"]: k for k, v in contract["events"].items() if v["type"]}

    def call(self, name: str, args: dict) -> dict:
        ours = self.names[name]
        a = {k: dig(args, p) for k, p in (self.c["serves"][ours].get("args") or {}).items() if p}
        return getattr(self, "do_" + ours)(a) or {"ok": True}

    def _time(self, store: Store, a: dict) -> str:
        now = max((a.get("now") or time.strftime("%Y-%m-%dT%H:%M", time.gmtime()))[:16], store.get("live_now", ""))
        store.put("live_now", now)                        # their clock only moves forward here
        return now

    def do_health(self, a):
        return {"ok": True, "held": (self.dir / "KILL").exists()}

    def do_start(self, a):
        s = Store(self.dir / "agent.db")
        s.put("live_start", self._time(s, a))
        s.db.close()

    do_tick = lambda self, a: self.do_event({**a, "type": None})

    def do_event(self, a):
        s = Store(self.dir / "agent.db")
        try:
            now = self._time(s, a)
            if a["type"] is None:
                return
            kind = self.types.get(a["type"])
            if not kind:
                s.trace(now, "", {"at": now, "type": "unknown_event", "event": a["id"], "why": f"the contract file names no event type {a['type']}"})
                return {"ok": False, "reason": "unknown event type"}
            e = self.c["events"][kind]
            body = {k: dig(a["data"], p) for k, p in e["fields"].items() if p}
            for field, words in (e.get("values") or {}).items():
                body[field] = {theirs: ours for ours, theirs in words.items() if theirs}.get(body.get(field), body.get(field))
            new = s.enqueue(str(a["id"]), kind, now, e["subject"] and dig(a["data"], e["subject"]) or "", {**body, "at": now})
            if not new:
                s.trace(now, "", {"at": now, "type": "duplicate_event", "event": a["id"], "why": "seen before; dropped"})
            return {"ok": True, "duplicate": not new}
        finally:
            s.db.close()

    def do_stop(self, a):
        (self.dir / "KILL").write_text("held through the contract\n", encoding="utf-8", newline="\n")

    def do_resume(self, a):
        (self.dir / "KILL").unlink(missing_ok=True)


def server(front: Front, secret: str, port: int, host: str = "0.0.0.0") -> ThreadingHTTPServer:
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def answer(self, code, body=None):
            data = json.dumps(body).encode() if body is not None else b""
            self.send_response(code)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            self.answer(200 if self.path == "/health" else 405, {"ok": self.path == "/health"})

        def do_POST(self):
            size = int(self.headers.get("content-length") or 0)
            if size > 1_000_000:
                return self.answer(413, {"error": "too large"})
            raw = self.rfile.read(size)
            if why := verify(secret, {k.lower(): v for k, v in self.headers.items()}, raw):
                return self.answer(401, {"error": why})
            try:
                m = json.loads(raw)
                method, p = m["method"], m.get("params") or {}
            except (ValueError, KeyError, TypeError):
                return self.answer(400, {"error": "not a JSON-RPC request"})
            if "id" not in m:
                return self.answer(202)                   # a notification
            ok = lambda r: self.answer(200, {"jsonrpc": "2.0", "id": m["id"], "result": r})
            if method == "initialize":
                return ok({"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}}, "serverInfo": {"name": "operator-agent", "version": "3"}})
            if method == "ping":
                return ok({})
            if method == "tools/list":
                return ok({"tools": [{"name": n, "description": f"operator agent: {k}", "inputSchema": {"type": "object"}} for n, k in front.names.items()]})
            if method == "tools/call" and p.get("name") in front.names:
                try:
                    r, bad = front.call(p["name"], p.get("arguments") or {}), False
                except Exception as e:                    # say so to the caller; the loop is untouched
                    r, bad = {"error": f"{type(e).__name__}: {e}"}, True
                return ok({"content": [{"type": "text", "text": json.dumps(r)}], "structuredContent": r, "isError": bad})
            self.answer(200, {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": f"no such method or tool: {p.get('name') or method}"}})
    return ThreadingHTTPServer((host, port), H)


class Live:
    def __init__(self, contract: dict, folder: Path, client: McpClient, provider, overlays=()):
        self.c = contract
        self.store = Store(Path(folder) / "agent.db")
        self.services = Services(contract, client, lambda: self.store.get("live_now", ""))
        self.system = System(Path(folder), self.services.ports(), provider, overlays)

    def turn(self) -> bool:
        """Do everything that is due now. False until the week has started."""
        s = self.system
        if not self.store.get("live_start"):
            return False
        if not s.store.get("started"):
            s.start("market-week", self.services.call("directory.list")["ids"], self.store.get("live_start"))
        now = self.store.get("live_now")
        while self.step(now):
            s.after_week_end()
            now = self.store.get("live_now")
        self.show_pipeline()
        return True

    def step(self, now: str) -> bool:
        """One event we can't handle must not stop the week, or stop it again at every restart: it goes to the owner."""
        s = self.system
        try:
            return s.step(now)
        except (ServiceDown, sqlite3.Error):              # the outside or the disk, not the event
            raise
        except Exception as e:
            ev = self.store.one("SELECT * FROM events WHERE status='running'")
            if not ev:
                raise
            with s.store.tx():
                s.store.run("UPDATE events SET status='failed' WHERE id=?", ev["id"])
                s.trace(ev["subject"], {"type": "event_failed", "event": ev["id"], "why": f"{type(e).__name__}: {e}"})
                if ev["type"] == "mail_in" and s.stage(ev["subject"]) not in ("", "opted_out", "forgotten"):     # nobody has read it, so no agent may write to them
                    s.close(ev["subject"], "handed_to_owner", "their mail could not be read", s.now)
            s.tell_owner(f"failed:{ev['id']}", f"I could not handle \"{ev['type']}\" for {ev['subject'] or 'the business'} ({type(e).__name__}). It needs you.")
            return True

    def show_pipeline(self) -> None:
        """Copy each changed stage to their pipeline record. Ours stays the truth; a failed copy is tried again next turn."""
        for r in self.store.q("SELECT prospect, stage, reason FROM pipeline WHERE stage<>'new'"):
            k, v = f"shown:{r['prospect']}", [r["stage"], r["reason"]]
            if self.store.get(k) != v:
                try:
                    self.services.call("pipeline.update", f"stage:{r['prospect']}:{r['stage']}", {"prospect": r["prospect"], "stage": self.c["stages"].get(r["stage"]) or r["stage"], "reason": r["reason"]})
                except ServiceDown:
                    return
                self.store.put(k, v)


def main(a) -> None:
    """Join the Sim Hours market week through the names in contract/operator_contract.yaml."""
    c = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    gaps = missing(c)
    url, secret = os.environ.get("SIMHOURS_URL", ""), os.environ.get("SIMHOURS_SECRET", "")
    if a.check:
        print("Still to copy from the contract page:\n  " + "\n  ".join(gaps) if gaps else "The contract file is complete.")
        if url:
            print("Their endpoint offers:\n  " + "\n  ".join(f"{t['name']}: {t.get('description', '')[:100]}" for t in McpClient(url, secret).rpc("tools/list", {})["tools"]))
        return
    if gaps or not url or not secret:
        raise SystemExit("not starting: " + ("; ".join(gaps) if gaps else "SIMHOURS_URL and SIMHOURS_SECRET belong in .env") + "\n(`live --check` explains)")
    live = Live(c, Path(a.dir), McpClient(url, secret), providers.make(a.provider), [Path(a.registry)] if a.registry else [])
    Thread(target=server(Front(c, Path(a.dir)), secret, a.port).serve_forever, daemon=True).start()
    print(f"Serving the operator contract on port {a.port}. Ctrl-C stops the process; the next start carries on from disk.")
    while True:
        try:
            live.turn()
            time.sleep(0.2)
        except ServiceDown as e:                          # the event stays marked as running and is picked up again
            print(f"waiting: {e}")
            time.sleep(5)
