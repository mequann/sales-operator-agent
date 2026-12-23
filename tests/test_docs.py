"""What the documents say is what the registry, the traces and the eval results hold."""
import json
import re

import pytest

from opagent import docs
from opagent.registry import ROOT

read = lambda name: (ROOT / name).read_text(encoding="utf-8")
claims = [r for r in re.findall(r"^\| (\d+) \| .+? \| `([^`]+)` \| `(.+?)` \|$", read("CLAIMS.md"), re.M)]


def test_offer_and_rules_are_written_from_the_registry(tmp_path):
    docs.write_registry_docs(tmp_path)
    for name in ("OFFER.md", "RULES.md"):
        assert (tmp_path / name).read_text(encoding="utf-8") == read(name), f"run: python3 -m opagent export ({name} is older than the registry)"


def test_every_claim_row_is_checked():
    assert [int(n) for n, _, _ in claims] == list(range(1, len(claims) + 1)) and len(claims) >= 19


@pytest.mark.parametrize("n,file,words", claims)
def test_claim_is_in_its_file(n, file, words):
    assert words.replace("\\|", "|") in read(file)


def test_eval_summary_is_written_from_the_results():
    assert docs.evals(ROOT / "evals" / "results") == read("evals/results/SUMMARY.md")


def test_autonomy_examples_are_in_the_traces():
    tier, rows = "", 0
    want = {"Alone": "act", "Alone, and the owner is told": "act_tell", "Waits for the right time": "later", "Waits for the owner": "approve", "Never": "never"}
    for line in read("AUTONOMY.md").splitlines():
        m = re.match(r"\| (?:\*\*(.+?)\*\*)? ?\| (.+?) \| (\d*) ?\| `(.+?)`, `(.+?)` \|", line)
        if not m:
            continue
        tier, rows = m[1] or tier, rows + 1
        lines = [json.loads(x) for x in read(m[5]).splitlines()]
        assert any(d.get("action") == m[4] and d.get("tier") == want[tier] for d in lines), line
    assert rows == 17


def test_failures_numbers_are_the_results():
    s, text = json.loads(read("evals/results/summary.json")), read("FAILURES.md")
    for guard, v in s["guards"].items():
        for case, n in v["failed"].items():
            off = v["k"] - int(n.split()[0])
            assert re.search(rf"\| {case} \| {off} of {v['k']} \| {v['k']} of {v['k']} \|", text), case
    for name, v in s["months"].items():
        assert re.search(rf"\| {name} \|.+\| {v['passed_tries']} of {v['tries']} \| {v['passed_every_time']} of {v['cases']} \|", text), name
    assert s["months"]["v3"]["failed"] == {}


def test_merged_agent_figures():
    m, text = json.loads(read("evals/results/measures.json"))["generalist"], read("ARCHITECTURE.md")
    more = lambda n, k: f"{round(100 * m[n][k] / m['team'][k] - 100)}% more"
    assert f"{m['one']['input_tokens']:,}" in text and f"{m['team']['input_tokens']:,}" in text
    assert more("conversation+lead", "tokens_per_step_reading_a_prospects_mail") in text and f"in {m['conversation+lead']['runs_that_could_see_another_company']} runs" in text
    for n in ("research", "outreach"):
        assert f"up {round(100 * m['conversation+' + n]['projected_usd'] / m['team']['projected_usd'] - 100)}%" in text


def test_no_placeholder_is_left():
    for p in ROOT.glob("*.md"):
        assert not re.search(r"@[A-Z]+@", p.read_text(encoding="utf-8")), p.name
