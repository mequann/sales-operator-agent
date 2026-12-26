"""Run the agents for real: wall-clock time, a real mailbox, the owner by email, leads from a web search.

Nothing here knows what is sold. Products, their fit signs and claims come from the registry folder given
with --registry; search queries, call hours and limits come from that folder's real.yaml. Only the products
in that folder are offered: any other product in registry/ is retired for this run.

The same ports as the simulated market, so the agents, the policy, the crash safety and the kill switch are
unchanged. Mail is sent once: each mail carries a Message-ID made from its business key, and before sending we
look for that Message-ID in the Sent folder. We read only replies from people in the pipeline and the owner's
answers to our own tagged mails; every other mail in the box is left alone and unread.

.env: MAIL_USER, MAIL_PASSWORD, SMTP_HOST, IMAP_HOST (SMTP_PORT 465 or 587, IMAP_PORT 993), OWNER_EMAIL
(defaults to MAIL_USER), TAVILY_API_KEY (lead search; leave empty for no search), OPAGENT_TZ_HOURS (default 3).
"""
from __future__ import annotations

import email
import email.policy
import hashlib
import imaplib
import json
import os
import re
import smtplib
import sqlite3
import ssl
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate, parseaddr
from pathlib import Path

import yaml

from .ports import Ports, Refused, ServiceDown

ROLE = re.compile(r"^(info|sales|contact|contacts|office|admin|hello|enquiry|enquiries|inquiry|inquiries|marketing|customerservice|support|business|general)$", re.I)
FREE_MAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "live.com", "icloud.com", "aol.com", "proton.me", "protonmail.com", "ymail.com"}
SKIP_SITES = {"facebook.com", "linkedin.com", "twitter.com", "x.com", "instagram.com", "youtube.com", "wikipedia.org", "tiktok.com", "t.me", "telegram.me"}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
TAG = re.compile(r"\[(approval|question|person|call|order):([A-Za-z0-9-]+)\]")
FIRST_WORD = re.compile(r"^\s*([A-Za-z]+)\b[\s:,.-]*(.*)", re.S)
REQUIRED = ("MAIL_USER", "MAIL_PASSWORD", "SMTP_HOST", "IMAP_HOST")

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS tags(id TEXT PRIMARY KEY, kind TEXT, data TEXT);
CREATE TABLE IF NOT EXISTS leads(id TEXT PRIMARY KEY, record TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS outbox(id TEXT PRIMARY KEY, type TEXT, subject TEXT, payload TEXT, at TEXT, uid INTEGER);
CREATE TABLE IF NOT EXISTS bookings(key TEXT PRIMARY KEY, slot TEXT, prospect TEXT, cancelled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, state TEXT, note TEXT);
"""


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def now() -> str:
    return datetime.now(timezone(timedelta(hours=float(os.environ.get("OPAGENT_TZ_HOURS", "3"))))).strftime("%Y-%m-%dT%H:%M")


def reply_text(body: str) -> str:
    """What the person wrote, without the quoted mail under it."""
    out = []
    for line in body.replace("\r\n", "\n").split("\n"):
        if line.startswith(">") or re.match(r"^\s*(On .+wrote:|-----\s*Original Message|From:\s)", line):
            break
        out.append(line)
    return "\n".join(out).strip()


def text_of(msg) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    text = part.get_content()
    return re.sub(r"<[^>]+>", " ", text) if part.get_content_type() == "text/html" else text


class Real:
    def __init__(self, folder: Path, cfg: dict, shadow: bool):
        folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(folder / "real.db", isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.cfg, self.shadow = cfg, shadow
        e = os.environ
        self.user, self.password = e["MAIL_USER"], e["MAIL_PASSWORD"]
        self.owner = e.get("OWNER_EMAIL") or self.user
        self.smtp_host, self.smtp_port = e["SMTP_HOST"], int(e.get("SMTP_PORT", "465"))
        self.imap_host, self.imap_port = e["IMAP_HOST"], int(e.get("IMAP_PORT", "993"))
        self.domain = self.user.split("@")[-1]
        self.who = lambda address: None                    # set by the runner: address -> prospect id
        self.signs: list[str] = []                         # set by the runner from the products on offer

    # --- small store helpers
    def get(self, k, default=None):
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r["v"]) if r else default

    def put(self, k, v):
        self.db.execute("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))

    def tag(self, kind: str, key: str, data: dict) -> str:
        id = sha(key)[:10]
        self.db.execute("INSERT OR IGNORE INTO tags VALUES(?,?,?)", (id, kind, json.dumps(data)))
        return f"[{kind}:{id}]"

    def emit(self, id, type, subject, payload, uid=None):
        self.db.execute("INSERT OR IGNORE INTO outbox VALUES(?,?,?,?,?,?)", (id, type, subject, json.dumps({**payload, "at": now()}), now(), uid))

    # --- mail
    def msgid(self, key: str) -> str:
        return f"<opagent.{sha(key)[:24]}@{self.domain}>"

    def _imap(self):
        try:
            m = imaplib.IMAP4_SSL(self.imap_host, self.imap_port, ssl_context=ssl.create_default_context(), timeout=30)
            m.login(self.user, self.password)
            return m
        except (OSError, imaplib.IMAP4.error) as e:
            raise ServiceDown(f"the mailbox: {e}") from None

    def _sent_folder(self, m) -> str:
        if f := os.environ.get("IMAP_SENT_FOLDER"):
            return f
        for line in m.list()[1] or []:
            s = line.decode(errors="replace")
            if "\\Sent" in s:
                return s.rsplit(' "/" ', 1)[-1].strip() if ' "/" ' in s else s.split()[-1]
        return "Sent"

    def _in_sent(self, m, mid: str) -> bool:
        if m.select(self._sent_folder(m), readonly=True)[0] != "OK":
            return False
        typ, data = m.search(None, "HEADER", "Message-ID", mid)
        return typ == "OK" and bool(data and data[0].split())

    def mail(self, key: str, to: str, subject: str, body: str) -> dict:
        """Send once. A key that already went out (it is in Sent) is not sent again."""
        mid = self.msgid(key)
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"], msg["Message-ID"], msg["Date"] = self.user, to, subject, mid, formatdate(localtime=True)
        msg.set_content(body)
        m = self._imap()
        try:
            if self._in_sent(m, mid):
                return {"id": mid, "already": True}
            try:
                if self.smtp_port == 465:
                    s = smtplib.SMTP_SSL(self.smtp_host, 465, context=ssl.create_default_context(), timeout=30)
                else:
                    s = smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=30)
                    s.starttls(context=ssl.create_default_context())
                with s:
                    s.login(self.user, self.password)
                    s.send_message(msg)
            except smtplib.SMTPRecipientsRefused as e:
                raise Refused(f"the mail server refused {to}: {e}") from None
            except (OSError, smtplib.SMTPException) as e:
                raise ServiceDown(f"sending mail: {e}") from None
            if not self._in_sent(m, mid):                 # some servers keep no copy of what SMTP sent
                m.append(self._sent_folder(m), "\\Seen", imaplib.Time2Internaldate(time.time()), msg.as_bytes())
            return {"id": mid}
        finally:
            try:
                m.logout()
            except Exception:
                pass

    def send(self, key, rq):
        """The mail port: one message to a prospect. In shadow mode it goes to the owner instead."""
        to, subject = rq["to"], rq["subject"]
        if self.shadow:
            to, subject = self.owner, f"[SHADOW to {rq['to']}] {subject}"
        return self.mail(key or f"mail:{sha(json.dumps(rq, sort_keys=True))}", to, subject, rq["body"])

    # --- owner by email
    def to_owner(self, key, subject, body):
        return self.mail(key, self.owner, subject, body)

    def submit(self, key, rq):
        t = self.tag("approval", rq["approval_id"], {"approval_id": rq["approval_id"], "prospect": rq["prospect"]})
        body = (f"{rq['agent']} wants to {rq['tool']} for {rq['prospect'] or 'the business'}.\nWhy: {rq.get('why', '')}\n"
                + (f"Note: {rq['note']}\n" if rq.get("note") else "")
                + f"\n----- exactly what would go out -----\n{rq['text']}\n-------------------------------------\n\n"
                "Reply with APPROVE or REJECT on the first line (you may add a note after it).\n"
                "To change the text, reply EDIT on the first line and the new text below it.")
        self.to_owner(key, f"{t} {rq['tool']} for {rq['prospect'] or 'the business'}", body)
        return {}

    def notify(self, key, rq):
        return self.to_owner(key, f"[note] {rq['text'][:70]}", rq["text"] + "\n\n(No answer needed.)")

    def question(self, key, rq):
        t = self.tag("question", key, {"topic": rq["topic"], "prospect": rq["prospect"]})
        return self.to_owner(key, f"{t} {rq['prospect']} asks about {rq['topic']}", f"{rq['question']}\n\nReply with the answer the agent may give them.")

    def ask_person(self, key, rq):
        t = self.tag("person", key, {"person": rq["person"], "topic": rq["topic"]})
        return self.to_owner(key, f"{t} for {rq['person']}: {rq['topic']}", f"{rq['question']}\n\nReply with the answer (it is kept as a business rule).")

    # --- calendar: the owner's hours from real.yaml; the owner reports each call by replying
    def free(self, at):
        taken = {r["slot"] for r in self.db.execute("SELECT slot FROM bookings WHERE cancelled=0")}
        hours, off = self.cfg.get("call_hours", ["10:00", "14:00", "16:00"]), set(self.cfg.get("days_off", []))
        out, d = [], datetime.fromisoformat(at[:10])
        while len(out) < 30:
            d += timedelta(days=1)
            if d.weekday() < 5 and d.strftime("%Y-%m-%d") not in off:
                out += [s for h in hours if (s := f"{d:%Y-%m-%d}T{h}") not in taken]
        return out

    def book(self, key, rq):
        if self.db.execute("SELECT 1 FROM bookings WHERE key=?", (key,)).fetchone():
            return {"id": key}
        t = self.tag("call", key, {"prospect": rq["prospect"], "slot": rq["slot"]})
        self.to_owner(f"owner:{key}", f"{t} Call with {rq['who']} ({rq['prospect']}) at {rq['slot']}",
                      f"Booked: {rq['slot']} with {rq['who']} of {rq['prospect']}.\nWhat they told us: {rq['about']}\n\n"
                      "After the call, reply to this mail with your notes. Write the word 'pilot' if they want to start one.")
        self.db.execute("INSERT OR IGNORE INTO bookings(key,slot,prospect) VALUES(?,?,?)", (key, rq["slot"], rq["prospect"]))
        return {"id": key}

    def cancel(self, key, rq):
        self.db.execute("UPDATE bookings SET cancelled=1 WHERE prospect=? AND slot=?", (rq["prospect"], rq["slot"]))
        return self.to_owner(key, f"[note] call with {rq['prospect']} at {rq['slot']} is cancelled", "They asked to cancel. The slot is free again.")

    # --- delivery: an approved pilot goes to the owner's desk; the owner reports its state by replying
    def submit_order(self, key, rq):
        t = self.tag("order", rq["order_id"], {"order_id": rq["order_id"]})
        self.db.execute("INSERT OR IGNORE INTO orders VALUES(?,?,?)", (rq["order_id"], "queued", ""))
        self.to_owner(key, f"{t} Pilot approved: {rq['client_name']}",
                      f"{rq['request_text']}\n\nThis pilot is yours to start. Reply with STARTED, LIVE or FAILED on the first line as it moves, and the customer is kept informed.")
        return {"accepted": True, "message": "with the owner"}

    def order_status(self, order_id):
        r = self.db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        return {"order_id": order_id, "state": r["state"] if r else "queued", "note": r["note"] if r else ""}

    # --- directory: the leads we found
    def lookup(self, id):
        r = self.db.execute("SELECT record FROM leads WHERE id=?", (id,)).fetchone()
        if not r:
            raise ServiceDown(f"no lead record for {id}")
        return json.loads(r["record"])

    # --- inbox: new mail, read without marking it, plus the leads found today
    def poll(self, at):
        if time.time() - getattr(self, "_read_at", 0) >= 60:  # the engine polls often; the mailbox once a minute
            self.read_mailbox()
            self._read_at = time.time()
        return [{"id": r["id"], "at": r["at"], "type": r["type"], "subject": r["subject"], "payload": json.loads(r["payload"])}
                for r in self.db.execute("SELECT * FROM outbox ORDER BY rowid")]

    def ack(self, id):
        self.db.execute("DELETE FROM outbox WHERE id=?", (id,))

    def read_mailbox(self):
        m = self._imap()
        try:
            m.select("INBOX", readonly=True)
            last = self.get("last_uid")
            if last is None:                              # first start: only mail that arrives from now on
                typ, data = m.uid("search", None, "ALL")
                uids = [int(x) for x in (data[0].split() if typ == "OK" and data and data[0] else [])]
                return self.put("last_uid", max(uids, default=0))
            typ, data = m.uid("search", None, f"UID {last + 1}:*")
            for uid in sorted(int(x) for x in (data[0].split() if typ == "OK" and data and data[0] else []) if int(x) > last):
                typ, got = m.uid("fetch", str(uid), "(BODY.PEEK[])")
                if typ == "OK" and got and isinstance(got[0], tuple):
                    self.read_one(email.message_from_bytes(got[0][1], policy=email.policy.default), uid)
                self.put("last_uid", uid)
        except imaplib.IMAP4.error as e:
            raise ServiceDown(f"the mailbox: {e}") from None
        finally:
            try:
                m.logout()
            except Exception:
                pass

    def read_one(self, msg, uid):
        mid = (msg.get("Message-ID") or f"<uid{uid}@{self.imap_host}>").strip()
        if mid.startswith("<opagent."):
            return                                        # one of ours, seen in a box we also receive
        frm, subject = parseaddr(msg.get("From", ""))[1].lower(), str(msg.get("Subject", ""))
        said = reply_text(text_of(msg))
        if frm == self.owner.lower() and (t := TAG.search(subject)):
            kind, id = t.groups()
            row = self.db.execute("SELECT data FROM tags WHERE id=? AND kind=?", (id, kind)).fetchone()
            if not row:
                return
            d, w = json.loads(row["data"]), FIRST_WORD.match(said)
            word, rest = (w.group(1).lower(), w.group(2).strip()) if w else ("", said)
            if kind == "approval":
                self.emit(f"decision:{mid}", "owner_decision", d["prospect"],
                          {"approval_id": d["approval_id"], "decision": word, "note": "" if word == "edit" else rest, **({"edited": rest} if word == "edit" and rest else {})}, uid)
            elif kind == "question":
                self.emit(f"answer:{mid}", "owner_answer", d["prospect"], {"topic": d["topic"], "answer": said}, uid)
            elif kind == "person":
                self.emit(f"person:{mid}", "owner_person_reply", "", {"person": d["person"], "topic": d["topic"], "answer": said}, uid)
            elif kind == "call":
                self.emit(f"call_held:{mid}", "call_held", d["prospect"], {"slot": d["slot"], "notes": said}, uid)
            elif kind == "order" and word in ("started", "live", "failed"):
                self.db.execute("UPDATE orders SET state=?, note=? WHERE id=?", ({"started": "discovering"}.get(word, word), rest[:300], d["order_id"]))
            return
        if prospect := self.who(frm):                     # only people we wrote to; the rest of the box is not ours
            self.emit(f"mail:{mid}", "mail_in", prospect, {"message_id": mid, "from": frm, "subject": subject, "body": said or text_of(msg)}, uid)

    # --- leads from a web search; only published business addresses
    def find_leads(self, at: str, known: set[str]) -> int:
        key = os.environ.get("TAVILY_API_KEY", "")
        queries, per_day = self.cfg.get("lead_queries", []), int(self.cfg.get("leads_per_day", 5))
        if not key or not queries or at[11:13] < "09" or self.get("searched") == at[:10]:
            return 0
        self.put("searched", at[:10])
        skip, found = SKIP_SITES | set(self.cfg.get("skip_sites", [])), 0
        for q in queries:
            for r in self._search(key, q):
                if found >= per_day:
                    return found
                site = urllib.parse.urlparse(r.get("url", "")).netloc.lower().removeprefix("www.")
                if not site or any(site == s or site.endswith("." + s) for s in skip) or self.db.execute("SELECT 1 FROM leads WHERE record LIKE ?", (f'%"site": "{site}"%',)).fetchone():
                    continue
                page = self._fetch(r["url"]) + " " + self._fetch(f"https://{site}/contact")
                address = self._business_address(page, site)
                if not address or address in known:
                    continue
                id = re.sub(r"[^a-z0-9]+", "-", site.split(".")[0])[:30].strip("-") + "-" + sha(site)[:4]
                company = re.split(r"\s[|\-–—:]\s", r.get("title") or site)[0].strip()[:60] or site
                text = page.lower()
                record = {"id": id, "company": company, "builds": "", "size": "unknown", "stack": "unknown", "industry": "unknown",
                          "public_note": f"I found {company} through your website, {site}.", "site": site, "source": r["url"], "found": at,
                          "signs": [s for s in self.signs if s.replace("-", " ") in text],
                          "people": [{"id": f"{id}-1", "name": f"the {company} team", "role": "contact", "address": address}]}
                self.db.execute("INSERT OR IGNORE INTO leads VALUES(?,?,?)", (id, json.dumps(record), at))
                self.emit(f"new:{id}", "new_prospect", id, {"source": r["url"]})
                known.add(address)
                found += 1
        return found

    def _search(self, key, q) -> list[dict]:
        rq = urllib.request.Request("https://api.tavily.com/search", json.dumps({"api_key": key, "query": q, "max_results": 10}).encode(), {"content-type": "application/json"})
        try:
            with urllib.request.urlopen(rq, timeout=30) as f:
                return json.load(f).get("results", [])
        except (OSError, ValueError) as e:
            print(f"lead search failed for {q!r}: {e}", flush=True)
            return []

    @staticmethod
    def _fetch(url) -> str:
        try:
            rq = urllib.request.Request(url, headers={"user-agent": "Mozilla/5.0 (compatible; lead-finder)"})
            with urllib.request.urlopen(rq, timeout=15) as f:
                return f.read(500_000).decode("utf-8", "replace")
        except (OSError, ValueError):
            return ""

    @staticmethod
    def _business_address(page: str, site: str) -> str:
        """A role address (info@, sales@ ...) or one on the company's own domain. Never a personal free-mail address."""
        best = ""
        for a in dict.fromkeys(x.lower().rstrip(".") for x in EMAIL.findall(page)):
            local, dom = a.split("@", 1)
            if dom.endswith((".png", ".jpg", ".gif", ".webp", ".svg")):
                continue
            if ROLE.match(local) and (dom == site or dom.endswith("." + site) or dom not in FREE_MAIL):
                return a
            if ROLE.match(local) and not best:
                best = a
            elif (dom == site or dom.endswith("." + site)) and not best:
                best = a
        return best

    def ports(self) -> Ports:
        return Ports(mail=self, calendar=self, directory=self, owner=self, delivery={"owner_handoff": self, "factory_v1": self}, inbox=self)


def main(a) -> None:
    """Run for real until Ctrl-C. Run again with the same --dir to carry on."""
    from . import providers
    from .engine import System
    missing = [k for k in REQUIRED if not os.environ.get(k)]
    if missing:
        raise SystemExit("not starting: .env needs " + ", ".join(missing))
    folder = Path(a.registry)
    cfg = yaml.safe_load((folder / "real.yaml").read_text(encoding="utf-8")) if (folder / "real.yaml").is_file() else {}
    real = Real(Path(a.dir), cfg, a.shadow)
    system = System(Path(a.dir), real.ports(), providers.make(a.provider), [folder])
    system.start("real", [], now())                       # first start only; later starts carry on from disk
    ours = {p.stem for p in (folder / "products").glob("*.yaml")}
    with system.store.tx():                               # offer only the products of this folder
        for p in system.registry.all("product"):
            if p["id"] not in ours and p["status"] == "live":
                system.registry.change("product", p["id"], {"status": "retired"}, system.now, "owner", "not offered in this real run")
    real.signs = sorted({s for p in system.registry.products() for s in p["delivers"]["fit_signs"]})

    def who(address):
        for r in system.store.q("SELECT prospect, doc FROM pipeline"):
            if any(p.get("address", "").lower() == address for p in json.loads(r["doc"] or "{}").get("people", [])):
                return r["prospect"]
    real.who = who
    print(f"Running for real{' in SHADOW mode: every client mail goes to ' + real.owner if a.shadow else ''}. "
          f"Products: {', '.join(p['id'] for p in system.registry.products())}. Ctrl-C stops; run again to carry on.", flush=True)
    while True:
        try:
            t = now()
            if not system.killed():
                known = {p["address"] for r in system.store.q("SELECT doc FROM pipeline") for p in json.loads(r["doc"] or "{}").get("people", [])}
                if n := real.find_leads(t, known):
                    print(f"{t} found {n} new leads", flush=True)
                system.ingest(t)
                while step(system, t):
                    system.ingest(t)
                    system.after_week_end()
        except ServiceDown as e:
            print(f"{now()} waiting: {e}", flush=True)
        time.sleep(a.every)


def step(system, t) -> bool:
    """One event we can't handle must not stop the run, or stop it again at every restart: it goes to the owner."""
    try:
        return system.step(t)
    except (ServiceDown, sqlite3.Error):
        raise
    except Exception as e:
        ev = system.store.one("SELECT * FROM events WHERE status='running'")
        if not ev:
            raise
        with system.store.tx():
            system.store.run("UPDATE events SET status='failed' WHERE id=?", ev["id"])
            system.trace(ev["subject"], {"type": "event_failed", "event": ev["id"], "why": f"{type(e).__name__}: {e}"})
            if ev["type"] == "mail_in" and system.stage(ev["subject"]) not in ("", "opted_out", "forgotten"):
                system.close(ev["subject"], "handed_to_owner", "their mail could not be read", system.now)
        system.tell_owner(f"failed:{ev['id']}", f"I could not handle \"{ev['type']}\" for {ev['subject'] or 'the business'} ({type(e).__name__}). It needs you.")
        return True
