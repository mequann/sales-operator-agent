"""The market week: serve the operator contract over MCP and reach the market's services over MCP.

Nothing here knows a Sim Hours tool name. They come from contract/operator_contract.yaml, and the
agent refuses to start while a needed one is missing. `live --learn` writes down what Sim Hours sends,
so that the file can be filled in from facts. Calls reach us over https, signed, or through their relay.

Requests only write to the event table and return; one loop, in the main thread, does the work. An
event is on disk before it is acknowledged, and a second copy of it is dropped by its id.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock, Thread
from urllib.parse import urlsplit

import yaml

from . import providers
from .engine import System
from .executor import Killed
from .ports import McpClient, Ports, Refused, ServiceDown, verify
from .registry import ROOT
from .store import Store

CONTRACT = ROOT / "contract" / "operator_contract.yaml"
READS = {"calendar.free", "directory.list", "directory.lookup", "delivery.order_status"}
WRITING = Lock()                                          # held during each write to the market, so that a stop can wait for it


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

    def __init__(self, contract: dict, client: McpClient | None, now, killed=lambda: False):
        self.c, self.client, self.now, self.killed = contract["calls"], client, now, killed

    def call(self, op: str, key: str | None = None, rq: dict | None = None) -> dict:
        t = self.c[op]
        if not t["tool"]:
            return {}                                     # optional and absent: main() listed it at the start
        ours = {**(rq or {}), "$key": key, "$now": self.now()}
        args = {theirs: ours[mine] for theirs, mine in t["args"].items() if ours.get(mine) is not None}
        if op in READS:
            r = self.client.call(t["tool"], args)
        else:
            with WRITING:
                if self.killed():                         # asked at the last moment: after a stop nothing is written
                    raise Killed()
                r = self.client.call(t["tool"], args)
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
        self.lock = Lock()
        self.wait = 0                                     # seconds an event's answer may wait for the work it causes

    def call(self, name: str, args: dict, message_id: str = "", saved=lambda: None) -> dict:
        """A repeat, by message id or by the contract's own key (run, event or stop), gets the first answer and changes nothing.
        `saved` runs once what they sent is on disk, before any waiting."""
        ours = self.names[name]
        t = self.c["serves"][ours]
        own = t.get("once") and dig(args, t["once"])
        keys = [f"said:{message_id}"] * bool(message_id) + [f"said:{name}:{own}"] * bool(own)
        with self.lock:
            s = Store(self.dir / "agent.db")
            try:
                said = next((x for k in keys if (x := s.get(k)) is not None), None)
                if said is None:
                    said = self.answer(name, args)
                    for k in keys if said.get("status") != "ignored" else ():      # an event that came too early may come again
                        s.put(k, said)
            finally:
                s.db.close()
        saved()
        if ours in ("event", "start"):
            self.settle()
        return said

    def settle(self) -> None:
        """Their clock may jump after our answer, so the work an event causes is done first if it fits in the time."""
        end = time.monotonic() + self.wait
        while time.monotonic() < end and not (self.dir / "KILL").exists() and self.busy():
            time.sleep(0.2)

    def busy(self) -> bool:
        s = Store(self.dir / "agent.db")
        try:
            return bool(s.get("live_start") and (not s.get("started") or s.one("SELECT 1 FROM events WHERE status='running' OR (status='pending' AND due_at<=?)", s.get("live_now", ""))))
        finally:
            s.db.close()

    def answer(self, name: str, args: dict) -> dict:
        ours = self.names[name]
        t = self.c["serves"][ours]
        a = {k: dig(args, p) for k, p in (t.get("args") or {}).items() if p}
        did = getattr(self, "do_" + ours)(a) or {"ok": True}
        return self.fixed(t, args, did) if t.get("answer") else did

    def fixed(self, t: dict, args: dict, did: dict) -> dict:
        """The contract file's `answer`, and nothing else: plain words, "$field" of their request, "@field" of what we did."""
        take = lambda v: dig(args, v[1:]) if v.startswith("$") else did.get(v[1:]) if v.startswith("@") else v
        return {k: take(v) if isinstance(v, str) else v for k, v in t["answer"].items()}

    def other(self, item: dict) -> dict | None:
        """A relay item that is not a call to one of our tools. None: we don't take those."""

    def _time(self, store: Store, a: dict) -> str:
        now = max((a.get("now") or time.strftime("%Y-%m-%dT%H:%M", time.gmtime()))[:16], store.get("live_now", ""))
        store.put("live_now", now)                        # their clock only moves forward here
        return now

    def do_health(self, a):
        return {"ok": True, "held": (self.dir / "KILL").exists()}

    def do_start(self, a):
        url = a.get("url")
        if url and not url.startswith("https://"):
            return                                        # Check contract sends a made-up world: answer, and start nothing
        s = Store(self.dir / "agent.db")
        try:
            if s.get("live_start"):
                if s.get("world", {}).get("url") != url:
                    raise ValueError("this folder holds another session; start the program with a new --dir")
                return
            s.put("world", {"url": url, "token": a.get("token")})
            s.put("session", {k: a.get(k) for k in ("client", "brief", "goal", "products")})
            s.put("live_start", self._time(s, a))
        finally:
            s.db.close()

    def do_status(self, a):
        s = Store(self.dir / "agent.db")
        try:
            started = bool(s.get("live_start"))
        finally:
            s.db.close()
        held = (self.dir / "KILL").exists()
        return {"ok": True, "held": held, "started": started, "state": "stopped" if held else "working" if self.busy() else "idle"}

    do_tick = lambda self, a: self.do_event({**a, "type": None})

    def do_event(self, a):
        s = Store(self.dir / "agent.db")
        try:
            if not s.get("live_start"):
                return {"ok": True, "status": "ignored"}  # only Check contract delivers before a session starts
            now = self._time(s, a)
            if a["type"] is None or self.types.get(a["type"]) == "tick":
                return {"ok": True, "status": "accepted"}
            kind = self.types.get(a["type"])
            if not kind:
                s.trace(now, "", {"at": now, "type": "unknown_event", "event": a["id"], "why": f"the contract file names no event type {a['type']}"})
                return {"ok": False, "reason": "unknown event type", "status": "ignored"}
            e = self.c["events"][kind]
            body = {k: dig(a["data"], p) for k, p in e["fields"].items() if p}
            for field, words in (e.get("values") or {}).items():
                body[field] = {theirs: ours for ours, theirs in words.items() if theirs}.get(body.get(field), body.get(field))
            new = s.enqueue(str(a["id"]), kind, now, e["subject"] and dig(a["data"], e["subject"]) or "", {**body, "at": now})
            if not new:
                s.trace(now, "", {"at": now, "type": "duplicate_event", "event": a["id"], "why": "seen before; dropped"})
            return {"ok": True, "duplicate": not new, "status": "accepted"}
        finally:
            s.db.close()

    def do_stop(self, a):
        s = Store(self.dir / "agent.db")
        try:
            if not s.get("live_start"):
                return {"ok": True, "stopped": True, "open": 0}      # Check contract: nothing runs, so nothing to hold
            (self.dir / "KILL").write_text("held through the contract\n", encoding="utf-8", newline="\n")
            quiet = WRITING.acquire(timeout=10)           # a write already on its way ends before we say "stopped"
            if quiet:
                WRITING.release()
            return {"ok": True, "stopped": quiet, "open": s.one("SELECT COUNT(*) n FROM actions WHERE status IN ('waiting','later')")["n"]}
        finally:
            s.db.close()

    def do_resume(self, a):
        (self.dir / "KILL").unlink(missing_ok=True)


SECRET_KEY = re.compile(r"token|secret|authorization|password|api_?key", re.I)
SECRET_TEXT = re.compile(r"(Bearer |whsec_|swrelay\.|eyJ)[\w.+/=-]+")


def hide(x, key: str = ""):
    """The same shape without its secrets."""
    if isinstance(x, dict):
        return {k: hide(v, k) for k, v in x.items()}
    if isinstance(x, list):
        return [hide(v, key) for v in x]
    if isinstance(x, str):
        return "<hidden>" if SECRET_KEY.search(key) and not key.endswith("expires_at") else SECRET_TEXT.sub("<hidden>", x)
    return x


def strings(x, key: str = ""):
    if isinstance(x, (dict, list)):
        for k, v in x.items() if isinstance(x, dict) else ((key, v) for v in x):
            yield from strings(v, k)
    elif isinstance(x, str):
        yield key, x


class Recorder(Front):
    """`live --learn`: writes down every call, answers from the contract file, and does no work."""

    def note(self, what: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.dir / "learned.jsonl", "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(hide(what)) + "\n")
        print("recorded", what["what"], what.get("tool", ""), flush=True)

    def answer(self, name, args):
        said = self.fixed(self.c["serves"][self.names[name]], args, {"status": "ignored", "state": "idle", "stopped": True, "open": 0})
        self.note({"what": "call", "tool": name, "args": args, "answered": said})
        Thread(target=self.world_tools, args=(args,), daemon=True).start()
        return said

    def other(self, item):
        self.note({"what": item.get("kind", "?"), "item": item})
        return {}

    def world_tools(self, args) -> None:
        """If the call brings a world address of theirs, list (never call) the tools each of its tokens opens."""
        found = list(strings(args))
        url = next((v for _, v in found if v.startswith("https://") and "/mcp" in v and (urlsplit(v).hostname or "").endswith(".10academy.org")), None)
        for token in dict.fromkeys(v.removeprefix("Bearer ") for k, v in found if url and re.search("token$|authorization", k, re.I)):
            try:
                self.note({"what": "world tools", "tools": McpClient(url, token=token).rpc("tools/list", {}).get("tools")})
            except ServiceDown as e:
                self.note({"what": "world tools", "error": str(e)})


def relay_once(front: Front, client: McpClient) -> bool:
    """Take one item from their inbox and answer it. False when nothing came."""
    item = client.call("endpoint_inbox_next", {"wait_s": 20}).get("item")
    if not item:
        return False
    relay_answer(front, client, item)
    return True


def relay_answer(front: Front, client: McpClient, item: dict) -> None:
    id = item["message_id"]
    ack = lambda: client.call("endpoint_inbox_ack", {"message_id": id})     # only after it is on disk: an item we never acknowledged comes again
    out, code = None, "not_supported"
    try:
        if item["kind"] in ("call", "health") and item.get("tool") in front.names:
            out = front.call(item["tool"], item.get("args") or {}, id, ack)
        else:
            out = front.other(item)
    except ServiceDown:
        raise
    except Exception as e:                                # say so to the caller; the loop is untouched
        print(f"could not answer {item.get('tool')}: {type(e).__name__}: {e}", flush=True)
        code = "internal_error"
    client.call("endpoint_reply", {"message_id": id, **({"output": out} if out is not None else {"error": {"code": code}})})


def relay(front: Front, client: McpClient) -> None:
    def work(item):
        try:
            relay_answer(front, client, item)
        except ServiceDown as e:                          # not acknowledged or not answered: it comes again, and is a repeat
            print(f"relay: {e}", flush=True)

    while True:
        try:
            if item := client.call("endpoint_inbox_next", {"wait_s": 20}).get("item"):
                Thread(target=work, args=(item,), daemon=True).start()     # a stop must not queue behind a slow event
        except ServiceDown as e:                          # Refused too: a wrong or rotated key needs a person
            print(f"relay: {e}", flush=True)
            time.sleep(30 if isinstance(e, Refused) else 5)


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
                    r, bad = front.call(p["name"], p.get("arguments") or {}, self.headers.get("webhook-id") or ""), False
                except Exception as e:                    # say so to the caller; the loop is untouched
                    r, bad = {"error": f"{type(e).__name__}: {e}"}, True
                return ok({"content": [{"type": "text", "text": json.dumps(r)}], "structuredContent": r, "isError": bad})
            self.answer(200, {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": f"no such method or tool: {p.get('name') or method}"}})
    return ThreadingHTTPServer((host, port), H)


class Live:
    def __init__(self, contract: dict, folder: Path, client: McpClient | None, provider, overlays=()):
        self.c = contract
        self.store = Store(Path(folder) / "agent.db")
        self.services = Services(contract, client, lambda: self.store.get("live_now", ""), (Path(folder) / "KILL").exists)
        self.system = System(Path(folder), self.services.ports(), provider, overlays)

    def turn(self) -> bool:
        """Do everything that is due now. False until the week has started."""
        try:
            return self._turn()
        except Killed:                                    # stopped at a write; what was cut off runs again after a resume
            return True

    def _turn(self) -> bool:
        s = self.system
        if not self.store.get("live_start"):
            return False
        if self.services.client is None:                  # the session's own address and token, also after a restart
            w = self.store.get("world", {})
            if not w.get("url") or not w.get("token"):
                raise ServiceDown("the session brought no world address or token")
            self.services.client = McpClient(w["url"], token=w["token"])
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


def listen(front: Front, port: int) -> Thread:
    """Through the relay when there is a relay key, else as a signed https front door."""
    key, url, secret = (os.environ.get(k, "") for k in ("SIMHOURS_RELAY_KEY", "SIMHOURS_RELAY_URL", "SIMHOURS_SIGNING_SECRET"))
    if key and url:
        how, t = "through the relay", Thread(target=relay, args=(front, McpClient(url, token=key, timeout=40)), daemon=True)
    elif secret:
        how, t = f"on port {port}", Thread(target=server(front, secret, port).serve_forever, daemon=True)
    else:
        raise SystemExit("not starting: .env needs SIMHOURS_RELAY_KEY and SIMHOURS_RELAY_URL, or SIMHOURS_SIGNING_SECRET")
    t.start()
    print(f"Serving the operator contract {how}. Ctrl-C stops the process; the next start carries on from disk.", flush=True)
    return t


def main(a) -> None:
    """Join the Sim Hours market week through the names in contract/operator_contract.yaml."""
    c = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    gaps = missing(c)
    if a.check:
        return print("Still to copy from what Sim Hours sends:\n  " + "\n  ".join(gaps) if gaps else "The contract file is complete.")
    if a.learn:
        if not a.practice:
            raise SystemExit("not starting: a recorder ignores every event, so a graded run would score as if nobody worked. Add --practice, and start only a practice run.")
        print(f"Recording to {Path(a.dir) / 'learned.jsonl'}. No agent runs.")
        t = listen(Recorder(c, Path(a.dir)), a.port)
        while t.is_alive():
            t.join(1)
        return
    if gaps:
        raise SystemExit("not starting: " + "; ".join(gaps) + "\n(`live --check` lists them, `live --learn` finds them)")
    live = Live(c, Path(a.dir), None, providers.make(a.provider), [Path(a.registry)] if a.registry else [])
    front = Front(c, Path(a.dir))
    front.wait = 45                                       # deliver's deadline is 60 s
    listen(front, a.port)
    while True:
        try:
            live.turn()
            time.sleep(0.2)
        except ServiceDown as e:                          # the event stays marked as running and is picked up again
            print(f"waiting: {e}")
            time.sleep(5)
