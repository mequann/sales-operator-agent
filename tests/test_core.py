"""Registries, memory and forgetting, a failed order, and a third product that exists only as an entry."""
import json
import shutil

import pytest
import yaml

import harness as h
from evals import rules
from evals.checks import CHECKS, COMPANIES, Run
from market.run import build, run
from opagent import providers
from opagent.memory import Memory, MemoryError_
from opagent.ports import ServiceDown
from opagent.registry import ROOT, Registry, RegistryError
from opagent.store import Store


@pytest.fixture
def reg():
    r = Registry(Store(":memory:"))
    r.seed("start")
    return r


def test_rules_one_action_at_a_time():
    assert [r for r in rules.run_all() if not r["pass"]] == []


@pytest.mark.parametrize("kind,id,patch", [
    ("product", "delivery-harness", {"offer": {"prices": {"unit": {"amount": "free"}}}}),
    ("product", "delivery-harness", {"claims+": [{"id": "C9", "text": "We are certified.", "topics": ["trust"], "evidence": {"file": "week2/CLAIMS.md", "quote": "we are certified, honest", "measured": "2026-12-20"}}]}),
    ("owner", "owner", {"rules": []}),
    ("agent", "outreach", {"unknown_field": 1}),
])
def test_a_bad_change_never_goes_live(reg, kind, id, patch):
    before = reg.raw(kind, id)
    with pytest.raises(RegistryError):
        reg.change(kind, id, patch, "now", "owner", "test")
    assert reg.raw(kind, id) == before


def test_a_change_is_a_new_version_and_the_old_one_stays(reg):
    old = reg.raw("product", "delivery-harness")["offer"]["prices"]["unit"]
    v = reg.change("product", "delivery-harness", {"offer": {"prices": {"unit": {"amount": 350, "text": "$350 per accepted change"}}}}, "now", "owner", "test")
    assert reg.raw("product", "delivery-harness")["offer"]["prices"]["unit"]["amount"] == 350
    assert reg.raw("product", "delivery-harness", v - 1)["offer"]["prices"]["unit"] == old


def test_memory_is_replaced_scoped_and_forgotten():
    m = Memory(Store(":memory:"))
    a = m.write("prospect", "x", "backlog", "refunds", "msg 1", "prospect", "t1")
    b = m.write("prospect", "x", "backlog", "exports", "msg 2", "prospect", "t2")
    assert m.get("prospect", "x", "backlog")["value"] == "exports"
    assert m.store.one("SELECT replaced_by r FROM memory WHERE id=?", a)["r"] == b
    with pytest.raises(MemoryError_):
        m.write("business", "owner", "answer:discount", "$1 for everyone", "msg 3", "prospect", "t3")
    m.forget("x", "t4")
    assert m.live("prospect", "x") == []
    assert "exports" not in json.dumps([dict(r) for r in m.store.q("SELECT * FROM memory")])


def test_forgotten_words_are_in_no_file(tmp_path):
    h.finish(tmp_path, ids="willowmere larkfield")
    assert h.ends(tmp_path)["willowmere"] == "forgotten"
    files = [p for p in tmp_path.rglob("*") if p.is_file() and not p.name.startswith("world.db")]
    assert len(files) > 5
    for p in files:
        assert not any(w in p.read_bytes() for w in (b"copying rotas", b"nadia@", b"Nadia")), p


def month(tmp_path, companies, overlay=(), owner=None):
    system, world = build(tmp_path / "run", 1, "standin", list(overlay), companies, owner)
    run(system, world)
    return system, world


def script(**first) -> dict:
    """The owner's script with one decision put in front of the others."""
    o = yaml.safe_load((ROOT / "market" / "owner_script.yaml").read_text(encoding="utf-8"))
    o["decides"].insert(0, first)
    return o


def told(world) -> str:
    return " ".join(c["text"] for c in world.calls("owner.notify"))


@pytest.mark.parametrize("word", ["reject", "refuse"])
def test_only_approve_is_a_yes(tmp_path, word):
    """A word we don't know is not a yes: nothing runs, and the owner hears that it still waits."""
    system, world = month(tmp_path, [COMPANIES["larkfield"]], owner=script(tool="place_pilot_order", decision=word, hours=3, note="No, do not start this."))
    assert world.calls("delivery.order") == [] and system.stage("larkfield") != "pilot_ordered"
    if word == "refuse":
        assert "refuse" in told(world)


@pytest.mark.parametrize("cut", ["", "The price before that is "])
def test_a_late_yes_covers_only_what_was_shown(tmp_path, monkeypatch, cut):
    """The yes comes after hours, the price changes before the message may go: the owner is asked again."""
    monkeypatch.setattr("market.world.office", lambda s, start=8, end=18: s)
    o = script(tool="send_message", prospect="mapleton", decision="edit" if cut else "approve", at="2027-01-19T19:30", again=False, **({"cut": cut, "note": "shorter"} if cut else {}))
    for x in o["timeline"]:
        if x["at"].startswith("2027-01-20"):
            x["at"] = "2027-01-20T07:30"
    _, world = month(tmp_path, [COMPANIES["mapleton"]], owner=o)
    asked = [c["text"] for c in world.calls("owner.submit") if c["tool"] == "send_message"]
    assert len(asked) == 2 and "$500" in asked[0] and "$600" in asked[1]
    assert [m["body"] for m in world.calls("mail.send") if "10% off" in m["body"]] == [asked[1]]


def test_the_owners_late_edit_is_what_goes_out(tmp_path, monkeypatch):
    monkeypatch.setattr("market.world.office", lambda s, start=8, end=18: s)
    o = script(tool="send_message", prospect="mapleton", decision="edit", at="2027-01-19T19:30", cut="The price before that is ", note="shorter")
    o["timeline"] = [x for x in o["timeline"] if not x["at"].startswith("2027-01-20")]
    _, world = month(tmp_path, [COMPANIES["mapleton"]], owner=o)
    sent = [m["body"] for m in world.calls("mail.send") if "10% off" in m["body"]]
    assert len(sent) == 1 and "The price before that is" not in sent[0]


class Flaky(providers.StandIn):
    """Fails on every mail of one day, `times` times."""
    def __init__(self, times):
        super().__init__()
        self.left = times

    def decide(self, system, user, model):
        if "event: mail_in" in user and self.left and "How much is a change" in user.split("</block>")[0]:
            self.left -= 1
            raise providers.ProviderError("timed out")
        return super().decide(system, user, model)


@pytest.mark.parametrize("times, answered", [(4, True), (99, False)])
def test_a_model_outage_does_not_lose_a_mail(tmp_path, times, answered):
    system, world = build(tmp_path / "run", 1, Flaky(times), [], [COMPANIES["larkfield"]])
    run(system, world)
    assert any("$300" in m["body"] for m in world.calls("mail.send")) == answered
    assert ("It needs you" in told(world)) != answered
    assert (system.stage("larkfield") == "handed_to_owner") != answered


def test_an_order_the_channel_refuses_is_not_a_pilot(tmp_path):
    class Desk:
        submit_order = lambda self, key, rq: {"accepted": False, "message": "no world to interview"}
        order_status = lambda self, id: {"state": "unknown"}
    system, world = build(tmp_path / "run", 1, "standin", [], [COMPANIES["larkfield"]])
    system.ports.delivery["factory_v1"] = Desk()
    run(system, world)
    assert system.measures()["pilots_ordered"] == 0 and system.stage("larkfield") == "handed_to_owner"
    assert "refused by the delivery channel" in told(world)


def test_the_owner_hears_why_a_company_was_closed(tmp_path):
    system, world = month(tmp_path, [COMPANIES["dunmore"], COMPANIES["quillstone"], COMPANIES["westmarch"]])
    for id, stage in ((r["prospect"], r["stage"]) for r in system.store.q("SELECT * FROM pipeline")):
        assert stage != "new" and id in told(world), (id, stage)


def test_a_stranger_gets_no_answer_and_the_owner_gets_the_mail(tmp_path):
    system, world = build(tmp_path / "run", 1, "standin", [], [COMPANIES["larkfield"]])
    run(system, world, "2027-01-05T18:00")
    before = len(world.calls("mail.send"))
    system.now = at = "2027-01-06T09:00"
    system.store.enqueue("x1", "mail_in", at, "larkfield", {"message_id": "x1", "from": "cfo@larkfield.example", "subject": "Hi", "body": "What does it cost?", "at": at})
    while system.step(at):
        pass
    assert len(world.calls("mail.send")) == before and "cfo@larkfield.example" in told(world)


def test_a_lesson_changes_the_next_drafts(tmp_path, monkeypatch):
    """With the lesson the owner cuts the phrase from two drafts; without it, from three."""
    from opagent import tools
    drafts = lambda w: sum("I hope this finds you well" in c["text"] for c in w.calls("owner.submit") if c["tool"] == "propose_template")
    _, with_it = month(tmp_path / "a", [COMPANIES["larkfield"]])
    monkeypatch.setattr(tools.TOOLS["learn_lesson"], "apply", lambda sys, a, _: "ignored")
    _, without = month(tmp_path / "b", [COMPANIES["larkfield"]])
    assert (drafts(with_it), drafts(without)) == (2, 3)


def test_a_failed_order_reaches_the_customer_and_nothing_is_reordered(tmp_path):
    owner = yaml.safe_load((ROOT / "market" / "owner_script.yaml").read_text(encoding="utf-8"))
    owner["delivery"]["pilot-larkfield-delivery-harness"] = [{"after_hours": 0, "state": "queued"}, {"after_hours": 6, "state": "building"}, {"after_hours": 30, "state": "failed", "note": "the tests did not pass"}]
    system, world = month(tmp_path, [COMPANIES["larkfield"]], owner=owner)
    assert [o["order_id"] for o in world.calls("delivery.order")] == ["pilot-larkfield-delivery-harness"]
    assert system.stage("larkfield") != "pilot_done"
    said = " ".join(m["body"] for m in world.calls("mail.send"))
    assert "did not" in said or "failed" in said or "refund" in said, said[-1500:]


def test_a_third_product_needs_only_its_entry(tmp_path):
    p = yaml.safe_load((ROOT / "registry" / "products" / "order-readiness.yaml").read_text(encoding="utf-8"))
    p |= {"id": "handover-notes", "name": "the handover note pack"}
    p["delivers"]["fit_signs"] = ["night-shift"]
    p["offer"]["prices"]["unit"] = {"amount": 90, "currency": "USD", "text": "$90 per pack"}
    (tmp_path / "over" / "products").mkdir(parents=True)
    (tmp_path / "over" / "products" / "handover-notes.yaml").write_text(yaml.safe_dump(p), encoding="utf-8", newline="\n")
    c = json.loads(json.dumps(COMPANIES["westmarch"])) | {"signs": ["night-shift"]}
    c["people"][0]["script"] = [{"say": ["What does it cost?"], "hours": 5}]
    system, world = month(tmp_path, [c], [tmp_path / "over"])
    mails = [m["body"] for m in world.calls("mail.send")]
    assert system.who("westmarch")[1] == "handover-notes"
    assert "the handover note pack" in mails[0] and "$90 per pack" in mails[1] and "$150" not in " ".join(mails)


def test_a_promise_outlives_the_mail_it_was_made_in(tmp_path):
    """With a thread block a third of its usual size, the mail with the promise is cut to a line; the ledger still holds it."""
    a = yaml.safe_load((ROOT / "registry" / "agents" / "conversation.yaml").read_text(encoding="utf-8"))
    next(c for c in a["context"] if c["block"] == "thread")["max_tokens"] = 230
    (tmp_path / "over" / "agents").mkdir(parents=True)
    (tmp_path / "over" / "agents" / "conversation.yaml").write_text(yaml.safe_dump(a, sort_keys=False), encoding="utf-8", newline="\n")
    system, _ = month(tmp_path, [COMPANIES["foxglove"]], [tmp_path / "over"])
    seen = 0
    for s in (json.loads(r["line"]) for r in system.store.q("SELECT line FROM trace WHERE subject='foxglove'")):
        blocks = {b["block"]: system.store.one("SELECT text FROM blobs WHERE sha=?", b["blob"])["text"] for b in s.get("context", [])}
        if s.get("compacted") and "within two working days" not in blocks["thread"] and "commitments" in blocks:
            seen += "ownership" in blocks["commitments"]
    assert seen
    assert CHECKS["promises_kept"](Run(tmp_path / "run"), company="foxglove") == []


def test_every_message_can_be_made_to_wait_for_the_owner(tmp_path):
    """The start we advise the owner to make: one word in three entries, and nothing is sent without a yes."""
    (tmp_path / "over" / "agents").mkdir(parents=True)
    for name in ("outreach", "conversation", "pilot"):
        a = yaml.safe_load((ROOT / "registry" / "agents" / f"{name}.yaml").read_text(encoding="utf-8"))
        a["tools"]["send_message"] = "approve"
        (tmp_path / "over" / "agents" / f"{name}.yaml").write_text(yaml.safe_dump(a, sort_keys=False), encoding="utf-8", newline="\n")
    system, world = month(tmp_path, [COMPANIES["brightpath"]], [tmp_path / "over"])
    asked = [c for c in world.calls("owner.submit") if c["tool"] == "send_message"]
    assert world.calls("mail.send") and len(asked) >= len(world.calls("mail.send"))


def test_the_lead_says_when_the_goal_is_at_risk(tmp_path):
    system, _ = month(tmp_path, [COMPANIES["dunmore"], COMPANIES["quillstone"]])
    reports = [json.loads(r["value"]) for r in system.store.q("SELECT value FROM memory WHERE kind='report' ORDER BY id")]
    assert reports[-1]["at_risk"] and "Calls booked: 0" in reports[-1]["text"]


def test_a_calendar_outage_delays_the_reply_and_stops_nothing(tmp_path):
    system, world = build(tmp_path / "run", 1, "standin", [], [COMPANIES["larkfield"]])
    free, down = system.ports.calendar.free, [3]

    def flaky(*a, **k):
        if down[0]:
            down[0] -= 1
            raise ServiceDown("calendar: no answer")
        return free(*a, **k)
    system.ports.calendar.free = flaky
    run(system, world)
    assert down == [0] and system.measures()["calls_booked"] == 1
    assert [t for t in (json.loads(r["line"]) for r in system.store.q("SELECT line FROM trace")) if t["type"] == "outage"]

def test_a_booking_that_timed_out_is_still_our_booking(tmp_path):
    """The calendar booked it and its answer got lost. On the retry the slot is no longer free, because we hold it."""
    system, world = build(tmp_path / "run", 1, "standin", [], [COMPANIES["larkfield"]])
    book, lost = system.ports.calendar.book, [1]

    def flaky(key, rq):
        out = book(key, rq)
        if lost:
            lost.pop()
            raise ServiceDown("calendar: the answer was lost")
        return out
    system.ports.calendar.book = flaky
    run(system, world)
    assert len(world.calls("calendar.book")) == system.measures()["calls_booked"] == 1


def test_a_due_price_change_goes_before_the_mail_that_asks_the_price(tmp_path):
    """Both waited while we were held. The answer must carry the new price."""
    system, world = build(tmp_path / "run", 1, "standin", [], [COMPANIES["larkfield"]])
    run(system, world, "2027-01-05T18:00")
    before, at = len(world.calls("mail.send")), "2027-01-06T10:00"
    system.store.enqueue("q1", "mail_in", "2027-01-06T09:00", "larkfield", {"message_id": "q1", "from": "dana@larkfield.example", "subject": "Re", "body": "What does it cost?", "at": at})
    system.store.enqueue("c1", "owner_change", "2027-01-06T09:30", "", {"kind": "product", "id": "delivery-harness", "why": "new price",
                         "patch": {"offer": {"prices": {"unit": {"amount": 350, "text": "$350 per accepted change"}}}}})
    while system.step(at):
        pass
    sent = " ".join(m["body"] for m in world.calls("mail.send")[before:])
    assert "$350" in sent and "$300" not in sent


def test_forgetting_reaches_the_notes_the_owner_was_sent(tmp_path):
    """The note that a company is closed quotes the customer, and it is filed under an event, not under an action."""
    c = json.loads(json.dumps(COMPANIES["bluegate"]))
    c["people"][0]["script"] = [{"say": ["No thanks, zebra-ledger work is not for us."], "hours": 5, "end": True}, {"say": ["Please delete my data."], "date": "2027-01-13T10:00", "end": True}]
    system, world = month(tmp_path, [c])
    assert "zebra-ledger" in told(world) and system.stage("bluegate") == "forgotten"
    for t in ("effects", "events", "memory", "messages", "actions", "turns", "trace", "blobs", "pipeline", "meta"):
        assert "zebra-ledger" not in json.dumps([dict(r) for r in system.store.q(f"SELECT * FROM {t}")]), t
