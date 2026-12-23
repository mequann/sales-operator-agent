"""Where the agent system meets the outside: mail, calendar, directory, owner, delivery channels, inbox.

The core calls these names and nothing else. `market/` provides them for the sales week; other
adapters provide them for Sim Hours or a real Factory contract front door.
Every call that changes something takes (key, request): the same key twice must change it once.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any


class ServiceDown(Exception):
    """An outside service did not answer. Safe to try again with the same key."""


class Refused(ServiceDown):
    """A service answered, and said no. An action reports that; a note or a question is tried again later."""


@dataclass
class Ports:
    mail: Any          # send(key, {to, subject, body, ...}) -> {id}
    calendar: Any      # free(now) -> [iso]; book(key, {...}); cancel(key, {...})
    directory: Any     # lookup(company id) -> public record
    owner: Any         # submit, notify, question, ask_person: each (key, request)
    delivery: dict     # channel type -> submit_order(key, order), order_status(order_id)
    inbox: Any         # poll(now) -> [event]; ack(event id)


# --- MCP over HTTP: used for a Factory contract v1 front door and for Sim Hours

def sign_standard(secret: str, body: bytes, id: str, ts: int) -> str:
    key = base64.b64decode(secret.removeprefix("whsec_")) if secret.startswith("whsec_") else secret.encode()
    return "v1," + base64.b64encode(hmac.new(key, f"{id}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()


def sign_simhours(secret: str, body: bytes, ts: int) -> str:
    return f"t={ts},v1=" + hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()


def verify(secret: str, headers: dict, body: bytes, now: float | None = None, window: int = 300) -> str:
    """Why this request can't be trusted, or "" when it can. Takes either of the two schemes the briefs describe."""
    now = time.time() if now is None else now
    try:
        if "webhook-signature" in headers:
            ts, given = int(headers["webhook-timestamp"]), headers["webhook-signature"].split()
            good = [sign_standard(secret, body, headers["webhook-id"], ts)]
        else:
            ts, given = int(dict(p.strip().split("=", 1) for p in headers["x-simhours-signature"].split(","))["t"]), [headers["x-simhours-signature"].replace(" ", "")]
            good = [sign_simhours(secret, body, ts)]
    except (KeyError, ValueError):
        return "no signature we understand"
    if abs(now - ts) > window:
        return "the signature is not fresh"
    return "" if any(hmac.compare_digest(g.encode(), x.encode()) for g in good for x in given) else "the signature does not match"


# A service can report a fault inside a normal answer. These words mean "not now"; anything else it says is a no.
NOT_NOW = re.compile(r"\b(5\d\d|429|unavailable|temporar\w*|time ?out|timed out|try again|overloaded|rate.?limit\w*)\b", re.I)


def fault(text: str) -> ServiceDown:
    return (ServiceDown if NOT_NOW.search(text) else Refused)(text)


class McpClient:
    """Just enough MCP to call a tool: one JSON-RPC POST, answered as JSON or as an event stream."""

    def __init__(self, url: str, secret: str = "", token: str = "", timeout: float = 15):
        self.url, self.secret, self.token, self.timeout, self.n = url, secret, token, timeout, 0

    def rpc(self, method: str, params: dict) -> dict:
        self.n += 1
        name = params.get("name", method)
        body = json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}).encode()
        headers = {"content-type": "application/json", "accept": "application/json, text/event-stream"}
        ts = int(time.time())
        if self.secret:
            id = f"msg_{hashlib.sha256(body + str(ts).encode()).hexdigest()[:24]}"
            headers |= {"authorization": f"Bearer {self.secret}", "webhook-id": id, "webhook-timestamp": str(ts), "webhook-signature": sign_standard(self.secret, body, id, ts),
                        "x-simhours-signature": sign_simhours(self.secret, body, ts)}
        elif self.token:
            headers["authorization"] = f"Bearer {self.token}"
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url, body, headers), timeout=self.timeout) as r:
                text = r.read().decode()
        except urllib.error.HTTPError as e:
            if e.code < 500 and e.code not in (408, 425, 429):
                raise Refused(f"{name}: the server answered {e.code}: {e.read()[:200]!r}") from None
            raise ServiceDown(f"{name}: the server answered {e.code}") from None
        except (OSError, http.client.HTTPException) as e:
            raise ServiceDown(f"{name}: {e}") from None
        if not text.lstrip().startswith("{"):
            text = next((ln[5:] for ln in text.splitlines() if ln.startswith("data:")), "{}")
        try:
            msg = json.loads(text)
        except ValueError:
            msg = {}
        if msg.get("error"):
            raise fault(f"{name}: {msg['error']}")
        if not isinstance(msg.get("result"), dict):
            raise ServiceDown(f"{name}: the answer was not one we can read: {text[:80]!r}")
        return msg["result"]

    def call(self, name: str, args: dict) -> dict:
        res = self.rpc("tools/call", {"name": name, "arguments": args})
        out = res.get("structuredContent")
        if not out:
            text = next((c["text"] for c in res.get("content", []) if c.get("type") == "text"), "{}")
            try:
                out = json.loads(text)
            except ValueError:                            # plain words, like "Sent."
                out = {"text": text}
        if res.get("isError"):
            raise fault(f"{name}: {out}")
        return out


class FactoryV1:
    """Factory contract v1: the front door of the Week 2 delivery harness.

    order_id is the contract's own guard against a second order, so the outbox key is not sent.
    A new_product order also needs a `world` with people to interview. We don't have one for a real
    customer, so FACTORY_WORLD must hold it as JSON; without it the call is refused here.
    """

    def __init__(self, url: str | None = None, secret: str | None = None, world: dict | None = None):
        self.client = McpClient(url or os.environ["FACTORY_URL"], secret or os.environ.get("FACTORY_SECRET", ""))
        self.world = world or json.loads(os.environ.get("FACTORY_WORLD", "null"))

    def submit_order(self, key: str | None, order: dict) -> dict:
        if order["kind"] == "new_product" and not self.world:
            return {"accepted": False, "message": "this harness interviews the customer's people through a world address, and none is configured"}
        return self.client.call("submit_order", {**order, **({"world": self.world} if self.world else {})})

    def order_status(self, order_id: str) -> dict:
        return self.client.call("order_status", {"order_id": order_id})
