"""opagent real without a network: the mailbox and the search are replaced by recorders."""
from email.message import EmailMessage
from pathlib import Path

import pytest

from opagent import real as R
from opagent.engine import System
from opagent.providers import StandIn

BIRHAN = Path(__file__).resolve().parent.parent / "registries" / "birhan"


@pytest.fixture
def box(tmp_path, monkeypatch):
    for k, v in {"MAIL_USER": "me@biz.example", "MAIL_PASSWORD": "x", "SMTP_HOST": "smtp", "IMAP_HOST": "imap", "OWNER_EMAIL": "boss@biz.example"}.items():
        monkeypatch.setenv(k, v)
    r = R.Real(tmp_path, {"call_hours": ["10:00"], "lead_queries": ["trucks"], "leads_per_day": 2}, shadow=False)
    r.sent = []
    monkeypatch.setattr(r, "mail", lambda key, to, subject, body: r.sent.append((key, to, subject, body)) or {"id": r.msgid(key)})
    return r


def incoming(frm, subject, body, mid="<x1@else.example>"):
    m = EmailMessage()
    m["From"], m["Subject"], m["Message-ID"] = frm, subject, mid
    m.set_content(body)
    return m


def test_shadow_sends_client_mail_to_the_owner(box):
    box.shadow = True
    box.send("k1", {"to": "client@co.example", "subject": "Hello", "body": "Hi"})
    assert box.sent[0][1] == "boss@biz.example" and "[SHADOW to client@co.example]" in box.sent[0][2]


def test_owner_approves_and_edits_by_reply(box):
    box.submit("approval:a1", {"approval_id": "a1", "tool": "place_pilot_order", "agent": "pilot", "prospect": "acme", "text": "Order...", "why": "w"})
    subject = box.sent[0][2]
    box.read_one(incoming("Boss <boss@biz.example>", "Re: " + subject, "APPROVE looks good\n\n> Reply with APPROVE or REJECT", "<r1@x>"), 1)
    box.read_one(incoming("boss@biz.example", "Re: " + subject, "EDIT\nNew words here.", "<r2@x>"), 2)
    ev = {r["id"]: r for r in rows(box)}
    a, e = ev["decision:<r1@x>"], ev["decision:<r2@x>"]
    assert a["payload"]["approval_id"] == "a1" and a["payload"]["decision"] == "approve" and a["subject"] == "acme"
    assert e["payload"]["decision"] == "edit" and e["payload"]["edited"] == "New words here."


def rows(box):
    import json
    return [{"id": r["id"], "subject": r["subject"], "type": r["type"], "payload": json.loads(r["payload"])} for r in box.db.execute("SELECT * FROM outbox")]


def test_only_prospects_and_tagged_owner_mail_are_read(box):
    box.who = lambda a: "acme" if a == "ceo@acme.example" else None
    box.read_one(incoming("friend@home.example", "lunch?", "hi"), 1)
    box.read_one(incoming("boss@biz.example", "no tag here", "APPROVE"), 2)
    box.read_one(incoming("me@biz.example", "ours", "x", mid=box.msgid("k")), 3)
    box.read_one(incoming("CEO <ceo@acme.example>", "Re: hi", "How much?\n\nOn Mon, someone wrote:\n> old", "<m9@acme>"), 4)
    got = rows(box)
    assert [g["type"] for g in got] == ["mail_in"] and got[0]["payload"]["body"] == "How much?"


def test_only_business_addresses_are_taken():
    page = "Call jane.doe@gmail.com or write to info@truckco.et and abebe@truckco.et"
    assert R.Real._business_address(page, "truckco.et") == "info@truckco.et"
    assert R.Real._business_address("mail me at jane.doe@gmail.com", "truckco.et") == ""


def test_booked_slots_are_not_offered_again(box):
    first = box.free("2027-01-04T09:00")[0]
    box.book("call:acme:0", {"slot": first, "prospect": "acme", "who": "Ann", "about": "fleet"})
    assert first not in box.free("2027-01-04T09:00") and "[call:" in box.sent[-1][2]


def test_a_found_lead_is_written_to_from_the_registry_folder(box, tmp_path, monkeypatch):
    """End to end on the stand-in: search -> lead -> research -> template approval by mail -> first mail out."""
    monkeypatch.setattr(box, "_search", lambda key, q: [{"url": "https://haul.example/", "title": "Haul Freight | Trucks"}])
    monkeypatch.setattr(box, "_fetch", staticmethod(lambda url: "Our fleet of trucks runs freight. info@haul.example"))
    monkeypatch.setattr(box, "read_mailbox", lambda: None)
    monkeypatch.setenv("TAVILY_API_KEY", "t")
    s = System(tmp_path / "run", box.ports(), StandIn(), [BIRHAN])
    s.start("real", [], "2027-01-04T08:00")
    ours = {p.stem for p in (BIRHAN / "products").glob("*.yaml")}
    for p in s.registry.all("product"):
        if p["id"] not in ours:
            s.registry.change("product", p["id"], {"status": "retired"}, s.now, "owner", "test")
    box.signs = sorted({x for p in s.registry.products() for x in p["delivers"]["fit_signs"]})
    assert box.find_leads("2027-01-04T09:10", set()) == 1
    import json as j

    def run(until):
        s.ingest(until)
        while s.step(until):
            s.ingest(until)

    answered = set()
    for day, hour in [(d, h) for d in ("04", "05", "06") for h in ("11", "13", "15")]:
        run(f"2027-01-{day}T{hour}:00")
        for i, (key, to, subject, body) in enumerate(box.sent):     # the owner approves each template by reply
            if "[approval:" in subject and key not in answered:
                answered.add(key)
                box.read_one(incoming("boss@biz.example", "Re: " + subject, "APPROVE", f"<ok{i}@boss>"), 9)
    approvals = [x for x in box.sent if "[approval:" in x[2]]
    assert approvals and all("delivery-harness" not in x[3] and "order-readiness" not in x[3] for x in approvals)
    to_lead = [x for x in box.sent if x[1] == "info@haul.example"]
    assert to_lead and "Birhan Technologies" in to_lead[0][3]
    assert j.loads(box.db.execute("SELECT record FROM leads").fetchone()["record"])["source"] == "https://haul.example/"
