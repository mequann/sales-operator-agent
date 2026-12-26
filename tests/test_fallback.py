from opagent import providers
from opagent.providers import Fallback, OutOfBudget, ProviderError, Reply
import pytest


class Broke:
    calls = 0

    def decide(self, *a):
        self.calls += 1
        raise OutOfBudget("spent")


class Bad:
    def decide(self, *a):
        raise ProviderError("not JSON")


class Ok:
    def decide(self, *a):
        return Reply({"actions": []}, "backup", 1, 1, True)


def test_switches_once_budget_is_spent():
    first = Broke()
    f = Fallback(first=first, then=Ok)
    assert f.decide("s", "u", {}).model == "backup"
    assert f.decide("s", "u", {}).model == "backup"
    assert first.calls == 1                      # never asks the spent provider again


def test_other_errors_do_not_switch():
    with pytest.raises(ProviderError):
        Fallback(first=Bad(), then=Ok).decide("s", "u", {})


def test_a_key_in_the_model_line_is_never_sent(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setenv("OPENAI_MODEL", "sk-" + "pasted-in-the-wrong-line")
    with pytest.raises(SystemExit) as e:
        providers.OpenAICompatible()
    assert "pasted" not in str(e.value)
