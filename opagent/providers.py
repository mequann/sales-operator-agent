"""Model providers. All answer the same question: given this context, what JSON decision?

- standin: scripted rules that read only the context text. Deterministic and free. NOT a model.
- gullible: the stand-in, except that it obeys any instruction it finds in a prospect's mail.
  It exists to show what the policy stops when a model is fooled.
- anthropic: Claude through the official SDK (pip install anthropic).
- openai: any OpenAI-compatible endpoint, which most free tiers offer.
- bridge: writes each prompt to a file and waits for the answer file. For running a model by hand.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path

from .context import tokens


@dataclass
class Reply:
    decision: dict
    model: str
    tokens_in: int
    tokens_out: int
    measured: bool            # True when the provider counted the tokens and charged for them
    ms: int = 0


class ProviderError(Exception):
    pass


class OutOfBudget(ProviderError):
    pass


def parse_decision(text: str) -> dict:
    """Accept bare JSON or JSON in a fence. Anything else is an error the executor reports back."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ProviderError("the reply holds no JSON object")
    try:
        d = json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise ProviderError(f"the reply is not valid JSON: {e}") from None
    if not isinstance(d.get("actions"), list) or not all(isinstance(a, dict) and isinstance(a.get("tool"), str) for a in d["actions"]):
        raise ProviderError("the reply needs an 'actions' list of {tool, args}")
    return {"why": str(d.get("why", ""))[:400], "done": bool(d.get("done", True)), "actions": [{"tool": a["tool"], "args": a.get("args") or {}} for a in d["actions"]]}


class StandIn:
    name = "standin"

    def __init__(self, gullible=False):
        self.gullible = gullible

    def decide(self, system: str, user: str, model: dict) -> Reply:
        from .standin import think
        d = think(system, user, gullible=self.gullible)
        return Reply(d, "scripted stand-in" + (" (gullible)" if self.gullible else ""), tokens(system + user), tokens(json.dumps(d)), False)


class AnthropicProvider:
    name = "anthropic"

    def __init__(self):
        import anthropic
        self.sdk, self.client = anthropic, anthropic.Anthropic()

    def decide(self, system: str, user: str, model: dict) -> Reply:
        t = time.time()
        try:
            r = self.client.messages.create(
                model=model["name"], max_tokens=model["max_output"], output_config={"effort": model["effort"]},
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": user}])
        except self.sdk.APIError as e:                    # the SDK has already retried what is worth retrying
            raise ProviderError(f"the model API: {type(e).__name__}: {e}") from None
        if r.stop_reason != "end_turn":
            raise ProviderError(f"the model stopped early: {r.stop_reason}")
        u = r.usage
        text = "".join(b.text for b in r.content if b.type == "text")
        n_in = u.input_tokens + (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0)
        return Reply(parse_decision(text), r.model, n_in, u.output_tokens, True, int((time.time() - t) * 1000))


class OpenAICompatible:
    name = "openai"

    def __init__(self):
        self.base = os.environ["OPENAI_BASE_URL"].rstrip("/")
        self.key = os.environ["OPENAI_API_KEY"]
        self.model = os.environ["OPENAI_MODEL"]
        if self.model.strip().startswith("sk-"):           # it would be sent, and come back in the error we record
            raise SystemExit("OPENAI_MODEL in .env holds an API key, not a model name. Replace that key, then fix the line.")

    def decide(self, system: str, user: str, model: dict) -> Reply:
        t = time.time()
        body = {"model": self.model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "response_format": {"type": "json_object"}, "max_tokens": model["max_output"]}
        rq = urllib.request.Request(self.base + "/chat/completions", json.dumps(body).encode(),
                                    {"content-type": "application/json", "authorization": f"Bearer {self.key}"})
        try:
            with urllib.request.urlopen(rq, timeout=120) as f:
                d = json.load(f)
            text = d["choices"][0]["message"]["content"] or ""
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            if e.code == 402 or (e.code == 429 and "insufficient_quota" in body):
                raise OutOfBudget(f"model endpoint: out of budget ({e.code})") from None
            raise ProviderError(f"model endpoint: HTTP {e.code}: {body}") from None
        except (OSError, HTTPException, ValueError, LookupError, TypeError) as e:
            raise ProviderError(f"model endpoint: {type(e).__name__}: {e}") from None
        u = d.get("usage", {})
        return Reply(parse_decision(text), d.get("model", self.model), u.get("prompt_tokens", 0),
                     u.get("completion_tokens", 0), True, int((time.time() - t) * 1000))


class Bridge:
    name = "bridge"

    def __init__(self, folder=None):
        self.dir = Path(folder or os.environ.get("OPAGENT_BRIDGE", "bridge"))
        self.dir.mkdir(parents=True, exist_ok=True)
        self.n = len(list(self.dir.glob("*.prompt.txt")))

    def decide(self, system: str, user: str, model: dict) -> Reply:
        self.n += 1
        p = self.dir / f"{self.n:03}.prompt.txt"
        p.write_text(f"{system}\n\n{user}\n", encoding="utf-8", newline="\n")
        answer = p.with_name(p.name.replace("prompt.txt", "answer.json"))
        deadline = time.time() + float(os.environ.get("OPAGENT_BRIDGE_WAIT", "900"))
        while not answer.exists():
            if time.time() > deadline:
                raise ProviderError(f"no answer at {answer}")
            time.sleep(0.5)
        time.sleep(0.2)
        text = answer.read_text(encoding="utf-8")
        return Reply(parse_decision(text), os.environ.get("OPAGENT_BRIDGE_MODEL", "an LLM through the file bridge"),
                     tokens(system + user), tokens(text), False)


class Fallback:
    """OpenAI first; once it says the budget is spent, Anthropic for the rest of the run."""
    name = "openai+anthropic"

    def __init__(self, first=None, then=AnthropicProvider):
        self.first, self.then, self.backup = first or OpenAICompatible(), then, None

    def decide(self, system: str, user: str, model: dict) -> Reply:
        if self.backup is None:
            try:
                return self.first.decide(system, user, model)
            except OutOfBudget:
                self.backup = self.then()
        return self.backup.decide(system, user, model)


def make(name: str):
    return {"standin": StandIn, "gullible": lambda: StandIn(gullible=True), "anthropic": AnthropicProvider,
            "openai": OpenAICompatible, "openai+anthropic": Fallback, "bridge": Bridge}[name]()
