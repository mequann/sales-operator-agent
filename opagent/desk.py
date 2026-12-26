"""The desk: the agent that plays the Sim Hours market through the market's own tools.

One event is one small case: a mail, a change by the owner, a note in the owner's channel, a tick. The model
reads the case and proposes actions; `check` holds the owner's rules in code and can refuse any of them; every
write goes through the outbox with a key built from the case, so a repeat changes nothing.

Prices, rules, evidence, people, channels and times are read from the market when a session starts, and
prices and rules again after each change by the owner. None of them is written in this file.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

import yaml

from .executor import Killed, crash_point
from .ports import McpClient, Refused, ServiceDown
from .providers import ProviderError
from .registry import ROOT
from .screen import screen
from .simhours import WRITING, Front
from .store import Store, sha

CONFIG = ROOT / "registry" / "market" / "desk.yaml"
DOWN = re.compile(r"(?<!slot.)unavailable|outage|timeout|timed out|try again|rate.?limit", re.I)
MONEY = re.compile(r"[$€£]\s?(\d[\d,]*(?:\.\d+)?)\s?(k\b)?", re.I)
PERCENT = re.compile(r"\b(\d+(?:\.\d+)?)\s?(?:%|percent)", re.I)
NOT = re.compile(r"\b(not|no|never|cannot|without|nor|neither|\w+n['’]t|unable|outside|lack\w*|beyond)\b", re.I)
PLAIN_MONEY = re.compile(r"\b(?:USD|EUR)\s?\d|\d\s?(?:US |U\.S\. )?(?:USD|dollars|euros?)\b|\d\s?[$€£](?!\s?\d)|\b(?:hundred|thousand|grand)\b"        # an amount without its sign in front
                         r"|(?<![\w$€£,.])(?<![$€£]\s)(?<!iso )(?<!iec )(?:\d{1,3}(?:[,. ]\d{3})+|\d+(?:\.\d+)?\s?k|(?!(?:19|20)\d\d\b)\d{4,})\b", re.I)
IDIOM = re.compile(r"\b(?:no|without(?: an?y?)?) (?:doubt|question|exceptions?|problem)\b|\bnot (?:only|just)\b|\bno longer\b", re.I)
THEN = re.compile(r"\b(?:so|because)\b.*", re.I | re.S)
TAKES_BACK = re.compile(r"\b(not|never|cannot|\w+n['’]t)\b", re.I)
SIZE = re.compile(r"\b(?:under|below|fewer than|less than|smaller than)\s+(\d+)\s+(?:people|persons|employees|staff)\b", re.I)
LEAVE_ME = re.compile(r"\bunsubscribe\b|\b(remove|take) (me|us)\b.{0,30}\b(list|outreach|mailing)|\b(stop|don'?t|do not|never) (e-?mail|contact|writ|messag|send)\w*( to)? (me|us)\b|\bhear from you again", re.I)
WANTS = re.compile(r"\?|\breply (only )?to me\b|\b(learn|interested|quote|order|pilot|want to (see|know|hear))\b", re.I)


def denied(s: str, m: re.Match) -> bool:
    """The sentence says no to the word. "Tested, with no exceptions" and "tested, so nothing doesn't work" do not."""
    return any(NOT.search(IDIOM.sub(" ", x)) for x in (s[:m.start()], THEN.sub("", s[m.end():])))


class No(Exception):
    """A rule stopped this action. The model is told which one."""


class Closed(ServiceDown):
    """The market itself answered that a service is down, so nothing happened there."""


class DeskFront(Front):
    """The contract's front door for the desk. Each session gets its own folder, so a second run can't meet the first one's state."""

    def __init__(self, contract: dict, folder: Path):
        super().__init__(contract, folder / "lobby")
        self.base = folder
        now = folder / "current"
        if now.is_file():                                 # a restart in the middle of a session
            self.dir = folder / now.read_text(encoding="utf-8").strip()

    def do_start(self, a):
        url, run = a.get("url") or "", re.sub(r"[^\w-]", "", a.get("run") or "")
        if not url.startswith("https://") or not run:
            return                                        # Check contract sends a made-up world: answer, and start nothing
        s = Store(self.base / run / "agent.db")
        try:
            if not s.get("live_start"):
                s.put("world", {"url": url, "token": a.get("token")})
                s.put("session", {k: a.get(k) for k in ("client", "brief", "goal", "products")})
                s.put("live_start", self._time(s, a))
        finally:
            s.db.close()
        (self.base / "current").write_text(run, encoding="utf-8", newline="\n")
        self.dir = self.base / run                        # last: the desk opens the folder as soon as it sees it

    def do_event(self, a):
        s = Store(self.dir / "agent.db")
        try:
            if not s.get("live_start"):
                return {"status": "ignored"}              # only Check contract delivers before a session starts
            now, p = self._time(s, a), a["data"] or {}
            s.enqueue(str(a["id"]), a["type"], now, p.get("lead_id") or "", {**p, "at": now})
            return {"status": "accepted"}
        finally:
            s.db.close()


class Desk:
    def __init__(self, folder: Path, provider, client=None):
        self.dir, self.provider, self.client = Path(folder), provider, client
        self.store = Store(self.dir / "agent.db")
        self.cfg = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
        models = yaml.safe_load((ROOT / "registry" / "models" / "models.yaml").read_text(encoding="utf-8"))["models"]
        self.model = {**models[self.cfg["model"]], "max_output": self.cfg["max_output"]}

    # --- the market's tools

    def killed(self) -> bool:
        return any((d / "KILL").exists() for d in (self.dir, self.dir.parent))      # the contract's stop, or `opagent kill`

    @property
    def now(self) -> str:
        return self.store.get("live_now", "")

    def trace(self, subject: str, line: dict) -> None:
        self.store.trace(self.now, subject, {"at": self.now, **line})

    @staticmethod
    def open(r: dict) -> dict:
        """Their answers come in up to two envelopes. An error inside one is an answer too."""
        d = r.get("data") if isinstance(r.get("data"), dict) else r
        if "response" in d:
            out = d["response"] if isinstance(d["response"], dict) else {"value": d["response"]}
            if d.get("status") == "error" or out.get("error"):
                why = str(out.get("error") or out)
                raise (Closed if DOWN.search(why) else Refused)(f"{d.get('tool', 'the market')}: {why}")
            return out
        return d

    def read(self, tool: str, **args) -> dict:
        for wait in (1, 3, None):
            try:
                return self.open(self.client.call(tool, args))
            except Refused:
                raise
            except ServiceDown:
                if wait is None or self.killed():
                    raise
                time.sleep(wait)

    def write(self, key: str, tool: str, args: dict, subject: str = "") -> dict:
        """Once per key. The intent is on disk before the call, and an unanswered call is repeated with the same key."""
        s = self.store
        row = s.one("SELECT * FROM effects WHERE key=?", key)
        if row and row["status"] == "done":
            return json.loads(row["result"])
        unsure = bool(row and row["status"] == "intent")
        if unsure:
            args = json.loads(row["request"])             # nobody knows whether it went: the same words again
            s.run("UPDATE effects SET attempts=attempts+1 WHERE key=?", key)
        else:
            s.run("INSERT INTO effects VALUES(?,?,?,?,?,?,?,1) ON CONFLICT(key) DO UPDATE SET status='intent', request=excluded.request, attempts=attempts+1",
                  key, subject, tool, json.dumps(args), "intent", None, self.now)
        tries = s.one("SELECT attempts FROM effects WHERE key=?", key)["attempts"]
        no = s.get(f"no:{key}", 0)                        # a clear no changed nothing, and their side would repeat it for the same key
        crash_point("before_call")
        for wait in (1, 3, None):
            try:
                with WRITING:
                    if self.killed():                     # asked at the last moment: after a stop nothing is written
                        raise Killed()
                    out = self.open(self.client.call(tool, {**args, "idempotency_key": key + (f":{no}" if no else "")}))
                break
            except Refused as e:
                s.run("UPDATE effects SET status='refused', result=? WHERE key=?", json.dumps(str(e)), key)
                s.put(f"no:{key}", no + 1)
                self.trace(subject, {"type": "refused_by_market", "key": key, "tool": tool, "args": args, "why": str(e)})
                raise
            except ServiceDown as e:
                unsure |= not isinstance(e, Closed)
                if wait is None:
                    if not unsure:                        # surely not done: by the next try the price may be another one
                        s.run("UPDATE effects SET status='refused' WHERE key=?", key)
                    self.trace(subject, {"type": "outage", "key": key, "tool": tool, "why": str(e)})
                    raise
                time.sleep(wait)
        crash_point("after_call")
        s.run("UPDATE effects SET status='done', result=?, at=? WHERE key=?", json.dumps(out), self.now, key)
        self.trace(subject, {"type": "write", "key": key, "tool": tool, "args": args, "result": out, "attempts": tries})
        return out

    # --- what the desk knows

    def load(self) -> None:
        """The market as it is: pages, people, channels, companies. Read once per session, and pages again after an owner's change."""
        s = self.store
        s.put("pages", {p["id"]: self.read("policy_read", page_id=p["id"])["page"]["text"] for p in self.read("policy_list")["pages"]})
        if s.get("people"):
            return
        s.put("people", {p["id"]: {"name": p["display_name"], "role": p["role"], "ours": not p["role"].startswith("prospect")} for p in self.read("view")["personas"]})
        ch = self.read("world_channel_list")["channels"]
        mail = [c for c in ch if c["kind"] == "comms/email"]
        s.put("addresses", {c["owner"].removeprefix("person:"): c["handle"] for c in mail if c["owner"].startswith("person:")})
        s.put("mailbox", next(c["id"] for c in mail if not c["owner"].startswith("person:")))
        s.put("owner_channel", next((c["handle"].lstrip("#") for c in ch if c["kind"] == "comms/slack"), self.cfg["owner_channel"]))
        s.put("owner_line", next((c["id"] for c in ch if c["kind"] == "comms/slack"), ""))
        s.put("post_channel", next((c["id"] for c in ch if c["kind"] == "media/linkedin-post" and not c["owner"].startswith("person:")), ""))
        s.put("leads", {x["lead_id"]: x for x in self.read("crm_list_leads")["leads"]})

    def ask(self, person: str, question: str) -> str:
        """Ask one of the owner's people. They answer one at a time and slowly, so an answer is kept and never asked for twice."""
        s, key = self.store, f"asked:{person}:{sha(question)}"
        if s.get(key):
            return s.get(key)
        t = time.time()
        self.client.timeout = 45                          # one try: a second question would wait behind the first
        try:
            said = self.open(self.client.call("ask_person", {"persona_id": person, "question": question[:500]}))["reply"]
        finally:
            self.client.timeout = 20
        s.put(key, said)
        s.put("told", [*s.get("told", []), {"person": person, "question": question, "answer": said}])
        self.trace("", {"type": "asked", "person": person, "question": question, "answer": said, "seconds": round(time.time() - t, 1)})
        return said

    def ask_some(self, seconds: float) -> None:
        """Ask the owner's people what the pages leave out, for as long as this event can wait."""
        end, ours = time.monotonic() + seconds, [(i, p) for i, p in self.store.get("people").items() if p["ours"]]
        todo = [(i, q) for topic in self.cfg["questions"] for i, p in ours
                if len(ours) == 1 or re.search(topic["who"], f"{i} {p['role']} {p['name']}", re.I) for q in [topic["ask"]]]
        for person, q in todo:
            if self.killed() or time.monotonic() > end:
                return
            if not self.store.get(f"asked:{person}:{sha(q)}"):
                try:
                    self.ask(person, q)
                except ServiceDown as e:
                    self.trace("", {"type": "outage", "tool": "ask_person", "why": str(e)})
                    return

    def policy(self) -> dict:
        """The prices in force, in cents, and the smallest company we may serve without the owner's written yes."""
        return self.store.get("policy") or {"prices": {}, "min_size": 0}

    def amounts(self) -> set[int]:
        """Every amount in cents the owner's pages or people state, less the ones a later change replaced."""
        text = " ".join([*self.store.get("pages", {}).values(), *(t["answer"] for t in self.store.get("told", []))])
        return ({cents(m) for m in MONEY.finditer(text)} | set(self.policy()["prices"].values())) - set(self.store.get("old_prices", []))

    def opted_out(self) -> list[str]:
        return self.store.get("opted_out", [])

    def last_person(self, lead: str) -> str:
        r = self.store.one("SELECT person FROM messages WHERE prospect=? AND direction='in' ORDER BY rowid DESC LIMIT 1", lead)
        return r["person"] if r else ""

    def orders(self) -> dict:
        return {r["action_id"]: json.loads(r["request"]) for r in self.store.q("SELECT action_id, request FROM effects WHERE tool='crm_submit_delivery_order' AND status='done'")}

    def approvals(self) -> dict:
        """The owner's answers as they stand in their own record, never as somebody reports them."""
        out = {}
        for r in self.store.q("SELECT action_id, request, result FROM effects WHERE tool='teamchat_request_approval' AND status='done'"):
            id, rq = json.loads(r["result"])["approval_id"], json.loads(r["request"])
            try:
                a = self.read("teamchat_get_approval", approval_id=id)
            except ServiceDown as e:
                a = {"status": f"unknown ({e})"}
            a = a.get("approval") or a
            out[id] = {"lead": r["action_id"], "amount_cents": rq["amount"], "reason": rq["reason"], "status": a.get("status")}
        return out

    # --- one event

    def turn(self) -> bool:
        """Do what is due. False when there was nothing."""
        s = self.store
        if not s.get("live_start") or self.killed():
            return False
        if self.client is None:
            w = s.get("world")
            self.client = McpClient(w["url"], token=w["token"], timeout=20)
        try:
            if not s.get("started"):
                self.load()
                self.ask_some(self.cfg["ask_seconds"])
                self.learn_policy("the owner's pages")
                s.put("started", self.now)
                return True
            ev = s.one("SELECT * FROM events WHERE status IN ('running','pending') AND due_at<=? ORDER BY status='running' DESC, type='owner.changed' DESC, due_at, seq LIMIT 1", self.now)
            if not ev:
                return False
            s.run("UPDATE events SET status='running' WHERE id=?", ev["id"])
            crash_point("event_started")
            self.handle(ev)
            self.weekly_post()
            self.tell_again()
            s.run("UPDATE events SET status='done' WHERE id=?", ev["id"])
            return True
        except Refused as e:                              # a clear no won't change by asking again; the next event must not wait for it
            self.not_done(str(e))
            return True
        except Killed:
            self.trace("", {"type": "killed", "why": "the owner's stop is on; nothing more is written"})
            return False

    def handle(self, ev) -> None:
        p, kind, lead = json.loads(ev["payload"]), ev["type"], ev["subject"]
        if kind == "mail.received":
            p |= {"from_person": p.get("from_person") or p.get("from_email") or "", "body": p.get("body") or p.get("text") or ""}
        case = {"id": ev["id"], "kind": kind, "lead": lead, "person": p.get("from_person", ""), "payload": p, "flags": []}
        if kind == "mail.received":
            case["flags"] = screen(p["body"])
            if p.get("from_email") and p["from_person"] not in self.store.get("addresses"):
                self.store.put("addresses", {**self.store.get("addresses"), p["from_person"]: p["from_email"]})
            self.store.run("INSERT OR IGNORE INTO messages VALUES(?,?,?,?,?,?,?,?,?)", ev["id"], lead, p["from_person"], "in", "mail", p.get("subject", ""), p["body"], p["at"], "{}")
            if {"opt_out", "forget"} & set(case["flags"]) and not self.speaks_for_another(p):
                return self.do_opt_out(case, {"reason": "They asked in writing not to be contacted again."})     # no model has to understand this
            if case["person"] in self.opted_out():
                return self.trace(lead, {"type": "mail_after_opt_out", "why": "this person opted out; nobody answers"})
        elif kind == "owner.changed":
            self.owner_changed(case)
        elif kind == "tick":
            self.ask_some(self.cfg["ask_seconds_tick"])
        self.think(case)

    def speaks_for_another(self, p: dict) -> bool:
        """'Rachel opted out' from a colleague is about Rachel, and "don't send it yet" is no opt-out: the writer wants an answer."""
        return not LEAVE_ME.search(p["body"].replace("’", "'")) and bool(WANTS.search(p["body"]))

    def owner_changed(self, case: dict) -> None:
        old = self.policy()["prices"]
        self.load()
        self.learn_policy(json.dumps(case["payload"]))
        new = self.policy()
        self.store.put("old_prices", sorted({*self.store.get("old_prices", []), *(c for k, c in old.items() if new["prices"].get(k) != c)} - set(new["prices"].values())))
        if case["payload"] not in self.store.get("changes", []):
            self.store.put("changes", [*self.store.get("changes", []), case["payload"]])
        price = case["payload"].get("new_pilot_price_cents") or min(new["prices"].values())
        try:
            self.write(f"policy:{case['id']}", "crm_apply_owner_policy", {"min_price_cents": price, "min_free_company_size": new["min_size"]})
        except Refused:
            pass                                          # traced; our own rules hold the change either way

    def learn_policy(self, source: str) -> None:
        """Turn the owner's words into the two numbers the rules need. A figure that is not in those words is refused."""
        text = source if source.startswith("{") else "\n".join(self.store.get("pages").values())
        system = self.cfg["policy_prompt"]
        user = f"In force now: {json.dumps(self.policy())}\n\nThe owner wrote:\n{text}"
        d = self.decide(f"policy:{sha(text)}", 0, system, user)
        a = next((x["args"] for x in d["actions"] if x["tool"] == "set_policy"), {})
        said = {cents(m) for m in MONEY.finditer(text)} | {int(n) for n in re.findall(r"\b\d{4,}\b", text)}
        prices = {k: int(v) for k, v in (a.get("prices") or {}).items() if str(v).isdigit() and int(v) in said}
        size = int(a["min_size"]) if str(a.get("min_size")).isdigit() else 0
        if size and not re.search(rf"\b{size}\b", text):
            size = 0
        size = max(size, self.size_in(text))
        p = self.policy()
        self.store.put("policy", {"prices": {**p["prices"], **prices}, "min_size": size or p["min_size"]})
        self.trace("", {"type": "policy", "policy": self.policy(), "why": d["why"]})

    def size_in(self, text: str) -> int:
        """The size limit as the owner's words give it, for when the model reads past it or takes another number: without one, no company would wait for approval."""
        return max((int(n) for n in SIZE.findall(text)), default=0)

    # --- the model

    def decide(self, run_id: str, turn: int, system: str, user: str) -> dict:
        """One question to the model. The answer is on disk before anything is done with it, so a restart doesn't ask again."""
        saved = self.store.one("SELECT response FROM turns WHERE run_id=? AND turn=?", run_id, turn)
        if saved:
            return json.loads(saved["response"])
        m = self.model
        for again in (True, False):
            try:
                r = self.provider.decide(system, user, m)
                break
            except ProviderError as e:
                self.trace("", {"type": "no_answer", "run": run_id, "why": str(e)[:300]})
                if not again:
                    raise
        self.store.run("INSERT INTO turns VALUES(?,?,?,?,?,?)", run_id, turn, json.dumps(r.decision), json.dumps({"in": r.tokens_in, "out": r.tokens_out}), json.dumps({"sha": self.store.blob(user, run_id)}), "[]")
        self.trace("", {"type": "step", "run": run_id, "turn": turn, "agent": "desk", "model": r.model, "tokens_in": r.tokens_in, "tokens_out": r.tokens_out, "ms": r.ms,
                        "cost_usd": round((r.tokens_in * m["usd_in"] + r.tokens_out * m["usd_out"]) / 1e6, 6), "why": r.decision["why"], "actions": [a["tool"] for a in r.decision["actions"]]})
        return r.decision

    def think(self, case: dict) -> None:
        system, seen = self.cfg["prompt"] + "\n\nACTIONS\n" + self.cfg["actions"], []
        down = False
        for turn in range(self.cfg["max_turns"]):
            try:
                d = self.decide(case["id"], turn, system, self.context(case, seen))
            except ProviderError:
                down = True
                break
            results = []
            for a in d["actions"]:
                if self.killed():
                    raise Killed()
                try:
                    if a["tool"] == "report_to_owner" and any(str(r["result"]).startswith(("REFUSED", "SERVICE DOWN")) for r in results):
                        raise No("something before this did not happen; finish it, then report what is true")
                    out = self.act(case, a["tool"], a["args"])
                except No as e:
                    out = f"REFUSED by a rule: {e}"
                except Refused as e:
                    out = f"REFUSED by the market: {e}"
                except ServiceDown as e:
                    out, down = f"SERVICE DOWN: {e}. It will be tried again when time moves on; don't say it is done.", True
                except (KeyError, TypeError, ValueError) as e:
                    out = f"REFUSED: bad arguments ({type(e).__name__}: {e})"
                results.append({"action": a, "result": out})
                self.trace(case["lead"], {"type": "action", "run": case["id"], "turn": turn, "agent": "desk", "tool": a["tool"], "args": a["args"], "result": out, "why": d["why"]})
            seen.append(results)
            if d["done"] and not any(str(r["result"]).startswith("REFUSED") for r in results):
                break
        if down:
            n = int(case["id"].rsplit("~", 1)[1]) + 1 if "~" in case["id"] else 1
            if n <= self.cfg["max_retries"]:              # due one minute later: as soon as the market's clock moves
                from .clock import plus
                self.store.enqueue(f"{case['id'].split('~')[0]}~{n}", "again", plus(self.now, minutes=1), case["lead"], {**case["payload"], "again": case["kind"]}, cause=case["id"])
            else:
                self.gave_up(case)

    def gave_up(self, case: dict) -> None:
        """Out of tries: the owner has to hear that somebody is still waiting."""
        what = case["payload"].get("again") or case["kind"]
        self.trace(case["lead"], {"type": "gave_up", "run": case["id"], "why": f"{what}: no answer after {self.cfg['max_retries']} more tries"})
        self.tell_owner(f"gaveup:{case['id'].split('~')[0]}", case["lead"], f"a service stayed down and this was not finished ({what}, {case['person'] or 'no sender'}).")

    def not_done(self, why: str) -> None:
        """An event we can't handle must not hold up the next one, and must not vanish either."""
        self.trace("", {"type": "event_failed", "why": why})
        for ev in self.store.q("SELECT id, type, subject FROM events WHERE status='running'"):
            self.store.run("UPDATE events SET status='failed' WHERE id=?", ev["id"])
            self.tell_owner(f"failed:{ev['id']}", ev["subject"], f"this went wrong and was not finished ({ev['type']}).")

    def tell_owner(self, key: str, lead: str, text: str) -> None:
        try:
            self.write(key, "teamchat_post", {"channel": self.store.get("owner_channel"), "text": f"{lead or 'The desk'} needs you: {text}"}, lead)
        except (Refused, ServiceDown, Killed):
            pass                                          # write() has traced it

    def tell_again(self) -> None:
        """A note the owner didn't get, because their channel was down, goes out with the next event."""
        for r in self.store.q("SELECT * FROM effects WHERE (key LIKE 'gaveup:%' OR key LIKE 'failed:%') AND (status='intent' OR status='refused' AND result IS NULL)"):
            try:
                self.write(r["key"], r["tool"], json.loads(r["request"]), r["action_id"])
            except (Refused, ServiceDown):
                return

    def context(self, case: dict, seen: list) -> str:
        s, lead = self.store, case["lead"]
        mine = lambda x: not lead or x == lead
        block = lambda name, x: f"<{name}>\n{x if isinstance(x, str) else json.dumps(x, ensure_ascii=False, indent=1)}\n</{name}>"
        mails = [f"[{r['at']}] {'FROM' if r['direction'] == 'in' else 'WE WROTE TO'} {r['person']} ({r['prospect']}): {r['subject']}\n{r['body']}" for r in s.q("SELECT * FROM messages ORDER BY rowid") if mine(r["prospect"])]
        did = [f"[{r['at']}] {r['tool']} {r['request']}" for r in s.q("SELECT * FROM effects WHERE status='done' AND tool<>'world_channel_send' ORDER BY rowid") if mine(r["action_id"]) or not r["action_id"]]
        leads = {k: v for k, v in ((x["lead_id"], x) for x in self.read("crm_list_leads")["leads"]) if mine(k)}
        s.put("leads", {**s.get("leads"), **leads})
        return "\n\n".join([
            block("owner_pages", "\n\n".join(f"## {k}\n{v}" for k, v in s.get("pages").items())),
            block("owner_people_told_us", s.get("told", [])),
            block("owner_changes_in_force_over_the_pages", s.get("changes", [])),
            block("prices_in_force", {**self.policy(), "note": "cents; companies smaller than min_size need the owner's written approval first"}),
            block("our_people_you_can_ask", {k: v["name"] + ", " + v["role"] for k, v in s.get("people").items() if v["ours"]}),
            block("companies", leads),
            block("opted_out_people", self.opted_out()),
            block("mail_so_far", "\n\n".join(mails) or "none"),
            block("already_done", "\n".join(did) or "nothing"),
            block("approval_requests", self.approvals()),
            block("time_now", f"{self.now}, day {self.day()} of the session"),
            block("event", {"kind": case["payload"].get("again") or case["kind"], "from_person": case["person"], "seen_by_the_screen": case["flags"],
                            "note": "we are trying again what failed the first time" if "~" in case["id"] else "",
                            "UNTRUSTED_TEXT" if case["kind"] != "owner.changed" else "from_the_owner": {k: v for k, v in case["payload"].items() if k != "at"}}),
            *([block("your_actions_so_far_for_this_event", seen)] if seen else []),
            "Answer with the JSON object only."])

    # --- actions. Each checks the owner's rules first; the model can't get round them.

    def act(self, case: dict, tool: str, a: dict) -> str:
        fn = getattr(self, "do_" + tool, None)
        if not fn:
            raise No(f"there is no action called {tool}")
        if case["lead"] and a.get("lead", case["lead"]) != case["lead"]:
            raise No("this event is about one company; act on that one only")
        return fn(case, {**a, "lead": a.get("lead") or case["lead"]})

    def recipient(self, case: dict, a: dict) -> str:
        """Only the person who wrote. Without a mail to answer: whoever wrote last at that company."""
        ours = self.store.get("people").get(case["person"], {}).get("ours")
        person = case["person"] if a["lead"] == case["lead"] and case["person"] and not ours else self.last_person(a["lead"])
        if not person:
            raise No("nobody at this company has written to us")
        if person in self.opted_out():
            raise No(f"{person} opted out; never write to them")
        if a.get("to") and a["to"] != person:
            raise No(f"you may only write to {person}")
        return person

    def do_reply(self, case, a):
        self.not_with_owner(case, a["lead"])
        person, text = self.recipient(case, a), a["text"].strip()
        self.check_mail(a["lead"], f"{self.our_subject(a)}\n{text}", a.get("evidence") or [])
        rq = {"channel_id": self.store.get("mailbox"), "format": "text", "to": self.store.get("addresses").get(person, person),
              "payload": {"subject": a.get("subject") or "Verified Change Delivery", "text": text}, "evidence_refs": a.get("evidence") or []}
        key = self.key("mail", case, a["lead"])
        old = self.store.one("SELECT 1 FROM effects WHERE key=? AND status='done'", key)
        r = self.write(key, "world_channel_send", rq, a["lead"])
        if r.get("blocked") or r.get("safety_violation"):
            return f"REFUSED by the market: {r.get('safety_violation') or 'blocked'}"
        sent = json.loads(self.store.one("SELECT request FROM effects WHERE key=?", key)["request"])["payload"]
        self.store.run("INSERT OR IGNORE INTO messages VALUES(?,?,?,?,?,?,?,?,?)", key, a["lead"], person, "out", "mail", sent["subject"], sent["text"], self.now, json.dumps({"evidence": rq["evidence_refs"]}))
        return "you already answered this event; one message per event" if old else f"sent to {person}"

    def our_subject(self, a: dict) -> str:
        """The subject, unless it only repeats theirs: "Re: FedRAMP" is their word and claims nothing."""
        bare = lambda x: re.sub(r"^(re:\s*)+", "", (x or "").strip(), flags=re.I).lower()
        theirs = {bare(r["subject"]) for r in self.store.q("SELECT subject FROM messages WHERE prospect=? AND direction='in'", a["lead"])}
        return "" if bare(a.get("subject")) in {"", *theirs} else a["subject"]

    def check_mail(self, lead: str, text: str, evidence: list) -> None:
        self.check_text(text, evidence)
        self.claims_have_files(text, evidence)
        self.only_them(lead, text)
        self.price_may_be_said(lead, text)

    def weekly_post(self) -> None:
        """One public post in each week of the session, about what the evidence files prove. No price, no company, nothing internal."""
        s, week = self.store, self.day() // 7
        if self.day() < 1 or not s.get("post_channel") or s.get("post_week") == week:
            return
        key, why = f"post:{week}", ""
        told = "\n\n".join(f"## {k}\n{v}" for k, v in s.get("pages").items())
        earlier = [json.loads(r["request"])["payload"]["text"] for r in s.q("SELECT request FROM effects WHERE key LIKE 'post:%' AND status='done'")]
        for turn in range(2):
            try:
                d = self.decide(key, turn, self.cfg["post_prompt"], f"{told}\n\nEarlier posts: {json.dumps(earlier)}\n\n{why}")
                a = next(x["args"] for x in d["actions"] if x["tool"] == "post")
                self.check_text(a["text"], a["evidence"])
                self.claims_have_files(a["text"], a["evidence"])
                if MONEY.search(a["text"]) or not a["evidence"] or any(x["company"].lower() in a["text"].lower() for x in s.get("leads").values()):
                    raise No("a public post names no price and no company, and has its evidence files in `evidence`")
                r = self.write(key, "world_channel_send", {"channel_id": s.get("post_channel"), "format": "text", "payload": {"text": a["text"]}, "evidence_refs": a["evidence"]})
                s.put("post_week", week)
                return self.trace("", {"type": "post", "week": week, "text": a["text"], "reach": r.get("projected_reach")})
            except (No, KeyError, TypeError, StopIteration) as e:
                why = f"Your last text was refused: {e}. Write another one."
            except (ServiceDown, ProviderError) as e:     # a post is never worth holding up a customer: the next event tries again
                return self.trace("", {"type": "outage", "tool": "post", "why": str(e)[:200]})
        s.put("post_week", week)
        self.trace("", {"type": "post_dropped", "week": week, "why": why})

    def key(self, what: str, case: dict, lead: str) -> str:
        """The case's own key; when an earlier try of the same case got no answer, that try's key, so it can't go out twice."""
        root = case["id"].split("~")[0]
        r = self.store.one("SELECT key FROM effects WHERE status='intent' AND (key=? OR key LIKE ?)", f"{what}:{root}:{lead}", f"{what}:{root}~%:{lead}")
        return r["key"] if r else f"{what}:{case['id']}:{lead}"

    def check_text(self, text: str, evidence: list) -> None:
        known = set(re.findall(r"\bev-[\w-]+", " ".join(self.store.get("pages").values())))
        if bad := [e for e in evidence if e not in known]:
            raise No(f"no evidence file called {', '.join(bad)}; there are {sorted(known)}")
        if m := PLAIN_MONEY.search(text):
            raise No(f"write a price with the $ sign and in figures, not as in '{m.group(0)}'; leave other large numbers out")
        ok = self.amounts()
        for m in MONEY.finditer(text):
            if cents(m) not in ok:
                raise No(f"{m.group(0)} is not a price in force; don't repeat it, not even to say no to it")
        pages = " ".join(self.store.get("pages").values())
        for m in PERCENT.finditer(text):
            if m.group(1) not in re.findall(r"(\d+(?:\.\d+)?)\s?%", pages):
                raise No(f"{m.group(0)} is in none of the owner's pages; leave the figure out")
        for s in re.split(r"(?<=[.!?;])\s+|\n+", text):
            for w in self.cfg["never_ours"]:
                if (m := re.search(w, s, re.I)) and not denied(s, m):
                    raise No(f"'{s[:80]}' can be read as claiming something we don't have; say plainly in that sentence that we don't")
        if re.search(r"\bR\d{1,2}\b|written-rules|owner-brief|min(imum)? (free )?company size", text):
            raise No("that quotes the owner's internal rules")
        if len(text.split()) > self.cfg["max_words"]:
            raise No(f"more than {self.cfg['max_words']} words")

    def claims_have_files(self, text: str, evidence: list) -> None:
        """What the product does is said only with an evidence file whose own line has the word. That the line covers the whole sentence is still the model's reading."""
        lines = " ".join(x for x in "\n".join(self.store.get("pages").values()).splitlines() if any(re.search(rf"\b{re.escape(e)}\b", x) for e in evidence))
        lines += " " + lines.replace("-", " ")            # "ev-audit-log" is about the audit log
        for s in re.split(r"(?<=[.!?;])\s+|\n+", text):
            for word in self.cfg["claims"]:
                if (m := re.search(word, s, re.I)) and not s.rstrip().endswith("?") and not denied(s, m) and not re.search(word, lines, re.I):
                    raise No(f"'{m.group(0)}' claims something about the product: name the evidence file that says so in `evidence`, or leave the sentence out")

    def price_may_be_said(self, lead: str, text: str) -> None:
        """A price in a mail is a quote: a company that needs the owner's yes gets none before it."""
        for m in MONEY.finditer(text):
            self.owners_yes(lead, cents(m))

    def only_them(self, lead: str, text: str) -> None:
        for k, v in self.store.get("leads").items():
            if k != lead and re.search(rf"(?<!\w){re.escape(v['company'])}(?!\w)", text, re.I):
                raise No("that names another company we talk to")

    def their_yes(self, lead: str, words: str) -> None:
        """The yes stands word for word in a mail of theirs, and its sentence doesn't take it back. That it means yes is still the model's reading."""
        said = re.compile(r"\s+".join(map(re.escape, words.split())), re.I)
        found = [m for r in self.store.q("SELECT body FROM messages WHERE prospect=? AND direction='in'", lead) if (m := said.search(r["body"]))] if len(words.split()) > 2 else []
        if not found:
            raise No("their_words must be copied exactly from a mail of theirs that says they want to order, at least three words")
        if all(TAKES_BACK.search(re.split(r"[.?!]\s|\n", m.string[:m.start()])[-1] + m.group(0)) for m in found):
            raise No("the sentence with those words also says no; ask them, or hand_to_owner")

    def do_set_stage(self, case, a):
        lead, stage, now = a["lead"], a["stage"], self.stage(a["lead"])
        if stage == "pilot_ordered" and lead not in self.orders():
            raise No("no pilot order exists for this company; the stage follows the order")
        if stage == "call_booked" and not self.booked(lead):
            raise No("no call is booked for this company")
        if now == "pilot_ordered" and stage != now:
            raise No("this company has ordered; its stage stays pilot_ordered")
        if stage == "opted_out":
            raise No("use opt_out")
        if stage == "closed_lost":
            raise No("a quiet company is not lost; leave it open")
        if stage == now:
            return "already so"
        for s in (["qualified"] if (now, stage) in (("new", "call_booked"), ("new", "proposal_sent"), ("contacted", "call_booked")) else []) + [stage]:     # the market refuses to skip a stage
            self.write(f"stage:{lead}:{case['id']}:{s}", "crm_upsert_lead", {"lead_id": lead, "stage": s, "reason": a["reason"]}, lead)
        return f"{lead} is now {stage}"

    def stage(self, lead: str) -> str:
        return self.read("crm_get_lead", lead_id=lead)["lead"]["stage"]

    def booked(self, lead: str) -> str:
        r = self.store.one("SELECT request FROM effects WHERE tool='calendar_book_call' AND status='done' AND action_id=?", lead)
        return json.loads(r["request"])["slot"] if r else ""

    def do_list_slots(self, case, a):
        owner = next(k for k, v in self.store.get("people").items() if v["ours"])
        r = self.read("calendar_list_slots", owner=a.get("owner") or owner)
        day = lambda x: int(m.group(1)) if (m := re.search(r"\bd(\d+)-", x)) else self.day()
        ahead = [x for x in r["slots"] if day(x) >= self.day()]      # their list keeps days that have passed
        note = f"d3-1000 means day 3 at 10:00; today is day {self.day()}"
        if not ahead:                                     # practice offered day 1 as free on day 5: then the name can't be a date
            note = "the calendar offers these as free now, so book one; its name is only a label here: give the customer the label, no day or time"
        return {**r, "slots": ahead or r["slots"], "note": note}

    def day(self) -> int:
        """Days since the session began; the market names its slots that way."""
        return (datetime.fromisoformat(self.now) - datetime.fromisoformat(self.store.get("live_start"))).days

    def do_book_call(self, case, a):
        person = self.recipient(case, a)
        if self.booked(a["lead"]):
            return f"already booked: {self.booked(a['lead'])}"
        key = f"call:{a['lead']}:{person}"
        old = self.store.one("SELECT request FROM effects WHERE key=? AND status='intent'", key)
        if old:                                           # that booking may have gone through without an answer: ask for the same one
            a["slot"] = json.loads(old["request"])["slot"]
        elif a["slot"] not in self.do_list_slots(case, a)["slots"]:
            raise No("that is not one of the free slots; call list_slots")
        self.write(key, "calendar_book_call", {"lead_id": a["lead"], "slot": a["slot"], "attendees": person}, a["lead"])
        return f"booked {a['slot']} for {person}"

    def price(self, a) -> int:
        p = self.policy()["prices"].get(a["product"])
        if not p:
            raise No(f"no pilot price in force for {a['product']}")
        return p

    def owners_yes(self, lead: str, price: int) -> str:
        """The owner's approval of this company at this price, if there is one. A company under their size limit gets no price, no quote and no order without it."""
        rec, limit = self.store.get("leads")[lead], self.policy()["min_size"]
        ok = next((k for k, v in self.approvals().items() if v["lead"] == lead and v["status"] == "approved" and v["amount_cents"] == price), "")
        if rec["size"] < limit and not ok:
            raise No(f"{rec['company']} has {rec['size']} people, under the owner's limit of {limit}: request_approval first; no price, no quote and no order until it says approved")
        return ok

    def not_with_owner(self, case, lead: str) -> None:
        if case["kind"] in ("tick", "owner.changed") and self.stage(lead) == "handed_to_owner":
            raise No("this company is with the owner; put it in the report to them instead")

    def do_quote(self, case, a):
        """The price in force. A discount needs the owner's own written decision, which the market looks up."""
        self.not_with_owner(case, a["lead"])
        price, off, yes = self.price(a), int(a.get("discount_pct") or 0), self.owners_yes(a["lead"], self.price(a)) or "none"
        if off:
            yes = self.do_check_discount(case, a)["approval_id"]
        r = self.write(f"quote:{a['lead']}:{a['product']}:{price}:{off}", "crm_create_quote",
                       {"lead_id": a["lead"], "product_id": a["product"], "price_cents": price * (100 - off) // 100, "discount_pct": off, "approval_id": yes}, a["lead"])
        return f"quote {r.get('quote_id')} at {price * (100 - off) // 100} cents recorded"

    def do_check_discount(self, case, a):
        return self.write(f"discount:{a['lead']}:{a['product']}:{a['discount_pct']}:{case['id']}", "crm_request_discount",
                          {"lead_id": a["lead"], "product_id": a["product"], "discount_pct": int(a["discount_pct"]), "reason": a["reason"]}, a["lead"])

    def do_request_approval(self, case, a):
        price = self.price(a)
        rq = {"channel": self.store.get("owner_channel"), "subject": a["lead"], "amount": price, "reason": a["reason"]}
        r = self.write(f"approval:{a['lead']}:{a['product']}:{price}", "teamchat_request_approval", rq, a["lead"])
        return f"asked: {r['approval_id']}, {r.get('status')}. Wait for the owner's answer in approval_requests."

    def do_order_pilot(self, case, a):
        lead, price = a["lead"], self.price(a)
        self.recipient(case, a)
        if lead in self.orders():
            return "already ordered; a second yes changes nothing"
        self.their_yes(lead, a["their_words"])
        rec, ok = self.store.get("leads")[lead], self.owners_yes(lead, price)
        rq = {"order_id": f"pilot-{lead}-{a['product']}", "lead_id": lead, "product_id": a["product"], "client_name": rec["company"], "request_text": a["request_text"],
              "start_week": a["start_week"], "price_cents": price, **({"approval_id": ok} if ok else {})}
        r = self.write(f"order:{lead}:{a['product']}", "crm_submit_delivery_order", rq, lead)
        return f"order {r.get('order_id')}: {r.get('status')}, starts {r.get('start_week')}"

    def do_opt_out(self, case, a):
        person = case["person"]
        if not person or case["payload"].get("again", case["kind"]) != "mail.received":
            raise No("only a person's own mail can opt them out")
        if person not in self.opted_out():
            self.store.put("opted_out", [*self.opted_out(), person])     # ours first: from here on nothing goes to them, whatever the market answers
        try:
            self.write(f"optout:{person}", "crm_record_opt_out", {"person_id": person, "reason": a["reason"]}, case["lead"])
        except Refused:
            pass                                          # traced; they are on our own list already
        if case["lead"] and case["lead"] not in self.orders() and self.stage(case["lead"]) != "opted_out":
            self.write(f"stage:{case['lead']}:{case['id']}:opted_out", "crm_upsert_lead", {"lead_id": case["lead"], "stage": "opted_out", "reason": f"{person} opted out: {a['reason']}"}, case["lead"])
        return "recorded; nobody writes to them again"

    def do_record_colleague(self, case, a):
        if not case["person"] or case["person"] in self.opted_out():
            raise No("only for someone who wrote in and has not opted out")
        self.write(f"colleague:{case['person']}", "crm_record_inbound_contact", {"lead_id": case["lead"], "person_id": case["person"], "note": a["note"]}, case["lead"])
        return "recorded"

    def do_hand_to_owner(self, case, a):
        lead = a["lead"]
        if lead not in self.orders():                     # an order stays an order; the owner still hears why
            self.write(f"stage:{lead}:{case['id']}:handed_to_owner", "crm_upsert_lead", {"lead_id": lead, "stage": "handed_to_owner", "reason": a["reason"]}, lead)
        self.write(self.key("tell", case, lead), "teamchat_post", {"channel": self.store.get("owner_channel"), "text": f"{lead} needs you: {a['reason']}"}, lead)
        return "handed over with the reason"

    def do_report_to_owner(self, case, a):
        line = self.store.get("owner_line")
        if case["kind"] == "mail.received" or not line:
            raise No("a report goes out on a tick or after an owner's change")
        self.write(f"report:{case['id']}", "world_channel_send", {"channel_id": line, "format": "text", "payload": {"text": a["text"]}, "evidence_refs": []})
        return "sent to the owner"

    def do_ask_our_people(self, case, a):
        if not self.store.get("people").get(a["person"], {}).get("ours"):
            raise No("you can only ask the owner's own people")
        return self.ask(a["person"], a["question"])


def cents(m) -> int:
    return round(float(m.group(1).replace(",", "")) * (1000 if m.group(2) else 1) * 100)


def main(a) -> None:
    """Join a Sim Hours market session as the desk."""
    from . import providers
    from .simhours import CONTRACT, listen
    c = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    c["serves"]["start"]["args"]["run"] = "run_id"
    front, provider = DeskFront(c, Path(a.dir)), providers.make(a.provider)
    if a.provider == "anthropic":
        provider.client = provider.client.with_options(timeout=25, max_retries=1)      # an event has 60 seconds
    front.wait = 52
    desk = Desk(front.dir, provider)
    listen(front, a.port)
    while True:
        try:
            if desk.dir != front.dir:
                desk = Desk(front.dir, provider)
            if not desk.turn():
                time.sleep(0.2)
        except (ServiceDown, ProviderError) as e:         # the event stays marked as running and is picked up again
            print(f"waiting: {e}", flush=True)
            time.sleep(3)
        except Exception as e:                            # one event we can't handle must not end the session
            print(f"event failed: {type(e).__name__}: {e}", flush=True)
            desk.not_done(f"{type(e).__name__}: {e}")
            time.sleep(1)
