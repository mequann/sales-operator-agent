"""The two network adapters against servers written here. The tool names below are made up for the test:
the real ones are on the Sim Hours contract page, which we have not seen."""
import copy
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
import yaml

from market.world import World
from opagent import providers, simhours
from opagent.ports import FactoryV1, McpClient, Refused, ServiceDown, sign_simhours, sign_standard, verify

SECRET = "whsec_dGVzdC1vbmx5LXNlY3JldA=="


def test_signatures_both_ways():
    body, now = b'{"a":1}', 1_800_000_000
    std = {"webhook-id": "m1", "webhook-timestamp": str(now), "webhook-signature": sign_standard(SECRET, body, "m1", now)}
    sim = {"x-simhours-signature": sign_simhours(SECRET, body, now)}
    for h in (std, sim):
        assert verify(SECRET, h, body, now) == ""
        assert verify(SECRET, h, body + b" ", now) == "the signature does not match"
        assert verify(SECRET, h, body, now + 301) == "the signature is not fresh"
        assert verify("other", h, body, now)
    assert verify(SECRET, {}, body, now) == "no signature we understand"


class Stub:
    """An MCP server that offers functions as tools, on a free port."""

    def __init__(self, tools):
        front = type("F", (), {"names": {n: n for n in tools}, "call": lambda self, n, a: tools[n](a)})()
        self.http = simhours.server(front, SECRET, 0, "127.0.0.1")
        self.url = f"http://127.0.0.1:{self.http.server_port}/mcp"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


def test_factory_front_door():
    seen = []
    s = Stub({"submit_order": lambda a: seen.append(a) or {"accepted": True, "message": "queued"}, "order_status": lambda a: {"order_id": a["order_id"], "state": "building"}})
    order = {"contract_version": "1", "order_id": "o1", "kind": "new_product", "client_name": "X"}
    assert not FactoryV1(s.url, SECRET).submit_order("k", order)["accepted"]     # no world to interview: refused here
    assert not seen
    f = FactoryV1(s.url, SECRET, world={"mcp_url": "http://world.example"})
    assert f.submit_order("k", order)["accepted"] and seen[0]["order_id"] == "o1" and "world" in seen[0]
    assert f.order_status("o1")["state"] == "building"
    with pytest.raises(Refused):
        McpClient(s.url, "wrong").call("order_status", {})
    s.http.shutdown()
    s.http.server_close()
    with pytest.raises(ServiceDown):
        f.order_status("o1")


def filled() -> dict:
    """The contract file with invented names, so the shape of the table is tested and nothing about theirs is claimed."""
    c = copy.deepcopy(yaml.safe_load(simhours.CONTRACT.read_text(encoding="utf-8")))
    for k, v in c["serves"].items():
        v["tool"] = f"test_{k}"
        v["args"] = {a: a for a in v.get("args") or {}}
    for k, v in c["calls"].items():
        v["tool"] = "test_" + k.replace(".", "_")
        v["args"] = {"key": "$key", **{f: f for f in "id to to_name person prospect subject body slot who about approval_id tool text why note topic question stage reason order_id kind request client_name".split()}}
        v["result"] = {f: f for f in v["result"]}
    for k, v in c["events"].items():
        v.update(type=f"test.{k}", subject="company", fields={f: f for f in v["fields"]})
        v["values"] = {f: {w: w for w in words} for f, words in (v.get("values") or {}).items()}
    return c


def named_only() -> dict:
    """Every name filled in and nothing else: not enough to run on."""
    c = copy.deepcopy(yaml.safe_load(simhours.CONTRACT.read_text(encoding="utf-8")))
    for part, word in (("serves", "tool"), ("calls", "tool"), ("events", "type")):
        for k, v in c[part].items():
            v[word] = f"test_{k}"
    return c


def test_the_shipped_contract_is_empty_and_refuses():
    gaps = simhours.missing(yaml.safe_load(simhours.CONTRACT.read_text(encoding="utf-8")))
    assert "calls.mail.send.tool" in gaps and "serves.event.tool" in gaps
    assert {"events.mail_in.subject", "events.owner_decision.values.decision.reject", "calls.mail.send.args", "serves.event.args.data"} <= set(simhours.missing(named_only()))
    assert not simhours.missing(filled())


def test_a_week_over_the_wire(tmp_path):
    """Brief in, first mail out, a doubled reply, a kill, an opt-out: all through signed HTTP."""
    c, world, got = filled(), World(tmp_path / "w"), []
    lock = threading.Lock()

    def tool(op):
        def run(a):
            with lock:
                got.append((op, a))
                if op == "calendar.free":
                    return {"slots": [f"2027-01-{d:02}T10:00" for d in range(8, 29)]}
                if op == "directory.list":
                    return {"ids": ["larkfield"]}
                if op == "directory.lookup":
                    return {k: v for k, v in world.lookup(a["id"]).items()}
                return {"ok": True}
        return run
    services = Stub({v["tool"]: tool(k) for k, v in c["calls"].items()})
    live = simhours.Live(c, tmp_path / "run", McpClient(services.url, SECRET), providers.make("standin"))
    http = simhours.server(simhours.Front(c, tmp_path / "run"), SECRET, 0, "127.0.0.1")
    threading.Thread(target=http.serve_forever, daemon=True).start()
    us = McpClient(f"http://127.0.0.1:{http.server_port}/mcp", SECRET)
    of = lambda op: [a for o, a in got if o == op]

    def event(id, type, now, **data):
        r = us.call("test_event", {"id": id, "type": "test." + type, "now": now, "data": data})
        live.turn()
        return r

    assert us.call("test_health", {})["ok"] and not live.turn()       # nothing runs before the week starts
    us.call("test_start", {"now": "2027-01-04T08:00"})
    live.turn()
    for i, a in enumerate(of("owner.submit")):
        event(f"d{i}", "owner_decision", "2027-01-04T09:00", approval_id=a["approval_id"], decision="approve", company=a.get("prospect", ""))
    for day in ("04T16:00", "05T16:00"):
        us.call("test_tick", {"now": "2027-01-" + day})
        live.turn()
    assert [m["to"] for m in of("mail.send")] == ["dana@larkfield.example"]
    mail = {"company": "larkfield", "message_id": "m1", "from": "dana@larkfield.example", "subject": "Re", "body": "What does it cost?"}
    assert not event("e1", "mail_in", "2027-01-06T10:00", **mail)["duplicate"]
    assert event("e1", "mail_in", "2027-01-06T10:01", **mail)["duplicate"]
    assert len(of("mail.send")) == 2 and "$300" in of("mail.send")[1]["body"]
    us.call("test_stop", {})
    event("e2", "mail_in", "2027-01-06T12:00", **{**mail, "message_id": "m2", "body": "Who reviews the code?"})
    assert len(of("mail.send")) == 2                                   # held
    us.call("test_resume", {})
    live.turn()
    assert len(of("mail.send")) == 3
    event("e3", "mail_in", "2027-01-06T14:00", **{**mail, "message_id": "m3", "body": "Please don't contact me again."})
    us.call("test_tick", {"now": "2027-01-30T16:00"})
    live.turn()
    assert len(of("mail.send")) == 3
    assert [p["stage"] for p in of("pipeline.update")][-1] == "opted_out"
    keys = [a["key"] for op, a in got if op in ("mail.send", "owner.submit", "calendar.book")]
    assert len(keys) == len(set(keys))
    with pytest.raises(urllib.error.HTTPError):                        # unsigned
        urllib.request.urlopen(urllib.request.Request(us.url, json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode()))


@pytest.mark.parametrize("status, body, want", [
    (429, "slow down", ServiceDown),
    (200, "<html>gateway</html>", ServiceDown),
    (200, '{"jsonrpc":', ServiceDown),
    (200, '{"jsonrpc": "2.0", "id": 1}', ServiceDown),
    (200, '{"jsonrpc": "2.0", "id": 1, "error": {"code": -32603, "message": "timed out, try again"}}', ServiceDown),
    (200, '{"jsonrpc": "2.0", "id": 1, "result": {"isError": true, "content": [{"type": "text", "text": "mail is temporarily unavailable"}]}}', ServiceDown),
    (200, '{"jsonrpc": "2.0", "id": 1, "result": {"isError": true, "content": [{"type": "text", "text": "{\\"error\\": \\"that slot is taken\\"}"}]}}', Refused),
    (403, "no", Refused),
    (200, '{"jsonrpc": "2.0", "id": 1, "result": {"content": [{"type": "text", "text": "Sent."}]}}', {"text": "Sent."}),
])
def test_a_fault_is_tried_again_and_a_no_is_not(status, body, want):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            self.send_response(status)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body.encode())
    http = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    call = lambda: McpClient(f"http://127.0.0.1:{http.server_port}", SECRET).call("send", {})
    try:
        if isinstance(want, dict):
            assert call() == want
        else:
            with pytest.raises(ServiceDown) as e:
                call()
            assert e.type is want
    finally:
        http.shutdown()
        http.server_close()


def test_one_event_we_cannot_read_does_not_stop_the_week(tmp_path):
    """A mail without its text breaks the handler. It is set aside, the owner hears of it, and the next event runs."""
    c, world, notes = filled(), World(tmp_path / "w"), []
    c["calls"]["pipeline.update"]["tool"] = ""
    answers = {"calendar.free": lambda a: {"slots": ["2027-01-12T10:00"]}, "directory.list": lambda a: {"ids": ["larkfield"]}, "directory.lookup": lambda a: world.lookup(a["id"]),
               "owner.notify": lambda a: notes.append(a["text"]) or {"ok": True}}
    services = Stub({v["tool"]: answers.get(k, lambda a: {"ok": True}) for k, v in c["calls"].items() if v["tool"]})
    live = simhours.Live(c, tmp_path / "run", McpClient(services.url, SECRET), providers.make("standin"))
    live.store.put("live_start", "2027-01-04T08:00")
    live.store.put("live_now", "2027-01-04T09:00")
    live.turn()
    live.store.enqueue("bad", "mail_in", "2027-01-04T09:00", "larkfield", {"message_id": "m1", "from": "dana@larkfield.example"})
    live.store.enqueue("good", "new_prospect", "2027-01-04T09:00", "larkfield")
    live.turn()
    status = {r["id"]: r["status"] for r in live.store.q("SELECT id, status FROM events")}
    assert (status["bad"], status["good"]) == ("failed", "done") and "larkfield" in " ".join(notes)
