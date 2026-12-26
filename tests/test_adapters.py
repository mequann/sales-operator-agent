"""The two network adapters against servers written here. The names that start with test_ are made up:
the guide gives the five tools we serve, but not the events' payloads or the world's tools."""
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
        front = type("F", (), {"names": {n: n for n in tools}, "call": lambda self, n, a, id="": tools[n](a)})()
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
        v["answer"] = v["once"] = None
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


def test_the_shipped_contract_has_gaps_and_refuses():
    gaps = simhours.missing(yaml.safe_load(simhours.CONTRACT.read_text(encoding="utf-8")))
    assert "calls.mail.send.tool" in gaps and "events.mail_in.fields.body" in gaps and not [g for g in gaps if g.startswith("serves.")]
    assert {"events.mail_in.subject", "events.owner_decision.values.decision.reject", "calls.mail.send.args", "events.mail_in.fields.from"} <= set(simhours.missing(named_only()))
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


def test_a_repeated_message_and_a_made_up_world_change_nothing(tmp_path):
    f = simhours.Front(filled(), tmp_path)
    start = {"now": "2027-01-04T08:00", "token": "t"}
    f.call("test_start", {**start, "url": "http://check.invalid"}, "m0")          # what Check contract sends
    f.call("test_event", {"id": "e0", "type": "test.new_prospect", "data": {}}, "m1")
    assert not f.call("test_status", {})["started"]
    f.call("test_start", {**start, "url": "https://world.example/mcp"}, "m2")
    e = {"id": "e1", "type": "test.new_prospect", "now": "2027-01-04T09:00", "data": {}}
    first = f.call("test_event", e, "m3")
    assert first == f.call("test_event", e, "m3") and not first["duplicate"]      # same message: the first answer
    assert f.call("test_event", e, "m4")["duplicate"]                             # new message, same event
    with pytest.raises(ValueError):
        f.call("test_start", {**start, "url": "https://other.example/mcp"}, "m5")
    assert simhours.Store(tmp_path / "agent.db").one("SELECT COUNT(*) n FROM events")["n"] == 1


def test_learning_over_the_relay_records_shapes_and_no_secrets(tmp_path):
    c = yaml.safe_load(simhours.CONTRACT.read_text(encoding="utf-8"))
    start = {"brief": "sell", "world": {"mcp_url": "https://world.example/mcp", "app_token": "eyJabc.def", "expires_at": "2026"}, "mcp": {"headers": {"Authorization": "Bearer zzz"}}}
    items = [{"message_id": "a", "kind": "health", "tool": "describe", "args": {}}, {"message_id": "b", "kind": "call", "tool": "start_session", "args": start},
             {"message_id": "b", "kind": "call", "tool": "start_session", "args": start}, {"message_id": "c", "kind": "call", "tool": "deliver", "args": {"event_id": "r1"}},
             {"message_id": "d", "kind": "call", "tool": "nope", "args": {}}]
    todo, replies = list(items), []
    s = Stub({"endpoint_inbox_next": lambda a: {"item": todo.pop(0) if todo else None}, "endpoint_inbox_ack": lambda a: {"acked": True},
              "endpoint_reply": lambda a: replies.append(a) or {"status": "accepted"}})
    f, client = simhours.Recorder(c, tmp_path), McpClient(s.url, SECRET)
    while simhours.relay_once(f, client):
        pass
    assert replies[0]["output"]["contract_version"] == "1" and replies[1] == replies[2]
    assert replies[3]["output"] == {"event_id": "r1", "status": "ignored"}
    text = (tmp_path / "learned.jsonl").read_text(encoding="utf-8")
    assert text.count("start_session") == 1 and "app_token" in text and "https://world.example/mcp" in text
    assert "eyJ" not in text and "zzz" not in text
    # the real front refuses a tool it doesn't have, and says so
    todo.append(items[-1])
    simhours.relay_once(simhours.Front(c, tmp_path / "f"), client)
    assert replies[-1]["error"] == {"code": "not_supported"}


def test_the_relay_is_told_we_have_it_only_when_it_is_on_disk(tmp_path):
    """The process dies before the event is saved: no acknowledgement, so the relay hands the same item out again."""
    c = yaml.safe_load(simhours.CONTRACT.read_text(encoding="utf-8"))
    order, f = [], simhours.Front(c, tmp_path)
    s = Stub({"endpoint_inbox_ack": lambda a: order.append("ack") or {"acked": True}, "endpoint_reply": lambda a: order.append("reply") or {"status": "accepted"}})
    client, item = McpClient(s.url, SECRET), {"message_id": "m", "kind": "call", "tool": "deliver", "args": {"event_id": "e", "kind": "tick", "virtual_now": "2027-01-04T08:00:00Z", "payload": {}}}
    ours = f.answer

    def dies(name, args):
        raise SystemExit
    f.answer = dies
    with pytest.raises(SystemExit):
        simhours.relay_answer(f, client, item)
    assert order == []
    f.answer = lambda name, args: order.append("saved") or ours(name, args)
    simhours.relay_answer(f, client, item)
    assert order == ["saved", "ack", "reply"]


def test_an_event_that_came_before_the_session_is_taken_later(tmp_path):
    c = yaml.safe_load(simhours.CONTRACT.read_text(encoding="utf-8"))
    f, now = simhours.Front(c, tmp_path), {"virtual_now": "2027-01-04T08:00:00Z"}
    event = {"event_id": "e1", "kind": "tick", "payload": {}, **now}
    assert f.call("deliver", event, "m1")["status"] == "ignored"
    f.call("start_session", {"run_id": "r1", "client_name": "K", "brief": "b", "goal": {"text": "t", "measure": "m"}, "world": {"mcp_url": "https://world.example/mcp", "operator_token": "tok", "expires_at": "x"}, **now}, "m2")
    assert f.call("deliver", event, "m1")["status"] == "accepted"


def test_the_front_door_answers_as_the_guide_says(tmp_path):
    """The shapes of "Operator contract v1", with the shipped contract file."""
    c = yaml.safe_load(simhours.CONTRACT.read_text(encoding="utf-8"))
    f, now = simhours.Front(c, tmp_path), {"virtual_now": "2027-01-04T08:00:00Z"}
    start = {"run_id": "r1", "client_name": "K", "brief": "b", "goal": {"text": "t", "measure": "m"}, **now}
    world = lambda url: {"world": {"mcp_url": url, "operator_token": "tok", "expires_at": "x"}}
    assert f.call("describe", {}) == {"contract": "operator", "contract_version": "1", "name": "kestrel-operator", "version": "3"}
    assert f.call("start_session", {**start, "run_id": "check", **world("http://check.invalid")}) == {"accepted": True}
    assert f.call("stop", {"stop_id": "s0", "reason": "check", **now}) == {"stopped": True, "open_actions": 0}
    assert f.call("status", {}) == {"state": "idle"} and not (tmp_path / "KILL").exists()     # the check held nothing
    assert f.call("start_session", {**start, **world("https://w.example/mcp")}, "a") == f.call("start_session", {**start, **world("https://w.example/mcp")}, "b") == {"accepted": True}
    tick = {"event_id": "e1", "kind": "tick", "payload": {}, **now}
    assert f.call("deliver", tick) == {"event_id": "e1", "status": "accepted"}
    assert f.call("deliver", {**tick, "event_id": "e2", "kind": "delivery.updated"}) == {"event_id": "e2", "status": "ignored"}
    mail = {**tick, "event_id": "e3", "kind": "mail.received"}
    assert f.call("deliver", mail, "c") == f.call("deliver", mail, "d") == {"event_id": "e3", "status": "accepted"}
    s = simhours.Store(tmp_path / "agent.db")
    assert s.one("SELECT COUNT(*) n FROM events")["n"] == 1 and s.get("session")["brief"] == "b"
    assert f.call("status", {}) == {"state": "working"}
    assert f.call("stop", {"stop_id": "s1", "reason": "r", **now})["stopped"] and f.call("status", {}) == {"state": "stopped"}


def test_nothing_is_written_after_a_stop_is_answered(tmp_path):
    """The stop arrives while a write is on its way: that one ends first, and the next is refused."""
    c, log, inside, go = filled(), [], threading.Event(), threading.Event()

    class Slow:
        def call(self, tool, args):
            inside.set()
            go.wait(5)
            log.append(tool)
            return {}
    services = simhours.Services(c, Slow(), lambda: "", (tmp_path / "KILL").exists)
    simhours.Store(tmp_path / "agent.db").put("live_start", "2027-01-04T08:00")
    writer = threading.Thread(target=lambda: services.call("mail.send", "k", {}))
    writer.start()
    inside.wait(5)
    stopper = threading.Thread(target=lambda: log.append(simhours.Front(c, tmp_path).call("test_stop", {})["stopped"]))
    stopper.start()
    stopper.join(0.5)
    assert stopper.is_alive() and not log
    go.set()
    writer.join(5)
    stopper.join(5)
    assert log == ["test_mail_send", True]
    with pytest.raises(simhours.Killed):
        services.call("owner.notify", "k2", {})
    assert len(log) == 2


def test_the_recorder_does_not_start_without_practice():
    from types import SimpleNamespace
    with pytest.raises(SystemExit, match="--practice"):
        simhours.main(SimpleNamespace(learn=True, practice=False, check=False))


def test_a_key_in_the_model_line_is_never_sent(monkeypatch):
    from opagent import providers
    for k, v in {"OPENAI_BASE_URL": "http://127.0.0.1:9", "OPENAI_API_KEY": "x", "OPENAI_MODEL": "sk-" + "pasted-in-the-wrong-line"}.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(SystemExit) as e:
        providers.OpenAICompatible()
    assert "pasted" not in str(e.value)
