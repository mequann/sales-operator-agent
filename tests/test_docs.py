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


def test_evidence_page_is_written_from_the_traces():
    from evals import evidence
    assert evidence.write() == read("EVIDENCE.md"), "run: python3 -m evals.evidence"


def test_failures_desk_and_rule_figures_are_the_results():
    s, text = json.loads(read("evals/results/summary.json")), read("FAILURES.md")
    for name, v in s["rules"].items():
        assert re.search(rf"\| {name} \|.+\| {v['passed_tries']} of {v['tries']} \|\n", text), name
    late = {"D7-their-own-whole-yes": "whole_yes", "D8-no-other-company-named": "only_them", "D9-owner-told-when-we-give-up": "tell_owner", "D10-size-limit-misread": "size_in_text",
            "D11-no-price-in-a-mail-before-the-yes": "price_in_mail", "D12-claim-names-its-file": "claim_file", "D13-owner-told-when-an-event-fails": "tell_failed"}
    fixes = {"D1-no-quote-or-order-before-the-yes": "quote_gate", "D2-handed-over-is-left-alone": "with_owner", "D3-no-stage-skipped": "stage_path", **late}
    assert [s["desk"][d]["failed"] for d in ("d1", "d2", "d3")] == [{c: "5 of 5" for c in x} for x in (fixes, late, {})]
    for case, fix in fixes.items():
        assert s["desk"][f"d3 without {fix}"]["failed"][case] == "5 of 5" and f"| {case} | 0 of 5 | {'0' if case in late else '5'} of 5 | 0 of 5 | 5 of 5 |" in text


def test_autonomy_examples_are_in_the_traces():
    tier, rows = "", 0
    want = {"Alone": "act", "Alone, owner told": "act_tell", "Waits for its time": "later", "Waits for the owner": "approve", "Never": "never"}
    for line in read("AUTONOMY.md").splitlines():
        m = re.match(r"\| (?:\*\*(.+?)\*\*)? ?\| (.+?) \| (\d*) ?\| `(.+?)`, `(.+?)` \|", line)
        if not m:
            continue
        tier, rows = m[1] or tier, rows + 1
        lines = [json.loads(x) for x in read(f"traces/{m[5]}.jsonl").splitlines()]
        assert any(d.get("action") == m[4] and d.get("tier") == want[tier] for d in lines), line
    assert rows == 19


def test_autonomy_counts_every_action():
    from collections import Counter
    want, table, tier = Counter(), Counter(), ""
    for f in (ROOT / "traces").glob("*.jsonl"):
        for d in map(json.loads, f.read_text(encoding="utf-8").splitlines()):
            if d.get("type") == "action" and d["status"] in ("done", "refused", "later"):
                want["later" if d["status"] == "later" else d["tier"]] += 1
    names = {"Alone": "act", "Alone, owner told": "act_tell", "Waits for its time": "later", "Waits for the owner": "approve", "Never": "never"}
    for m in re.finditer(r"^\| (?:\*\*(.+?)\*\*)? ?\| .+? \| (\d+) \| `", read("AUTONOMY.md"), re.M):
        tier = m[1] or tier
        table[names[tier]] += int(m[2])
    assert table == want


def test_every_run_named_in_the_documents_is_in_its_trace():
    for run, f in re.findall(r"`(traces/\S+?)`, run `(\S+?)`", read("CONTEXT.md")):
        assert f'"{f}' in read(run), f


def test_every_block_an_agent_gets_is_in_the_context_table():
    import yaml
    shown = {"offer": "offer", "pilot": "pilot order", "observations": None}
    table = {m[1]: m[2] for m in re.finditer(r"^\| (\w+) \| (.+?) \|", read("CONTEXT.md"), re.M)}
    for f in (ROOT / "registry" / "agents").glob("*.yaml"):
        if f.stem in ("base", "prospect-facing"):          # only built on, never run
            continue
        a = yaml.safe_load(f.read_text(encoding="utf-8"))
        for b in a["context"]:
            word = shown.get(b["block"], b["block"])
            assert word is None or word in table[a["id"]], (a["id"], b["block"])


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
    same = "usd_if_every_agent_used_the_middle_model_by_seed"
    for n in ("lead", "research", "outreach", "pilot", "coach"):
        x = [round(100 * a / b - 100) for a, b in zip(m["conversation+" + n][same], m["team"][same])]
        row = next(r for r in text.splitlines() if r.startswith(f"| {n} |"))
        assert f"cost up {min(x)}%" + (f" to {max(x)}%" if max(x) > min(x) else "") in row, n


def test_no_placeholder_is_left():
    for p in ROOT.glob("*.md"):
        assert not re.search(r"@[A-Z]+@", p.read_text(encoding="utf-8")), p.name


def test_readme_main_numbers_are_the_results():
    readme, results = ((ROOT / f).read_text(encoding="utf-8") for f in ("README.md", "RESULTS.md"))
    total = re.search(r"\| \*\*all\*\* \| (\d+) \| [\d.]+ \| ([\d.]+) \| ([\d.]+) \|.*\| ([\d.]+) \|", results)
    steps, conversation, lead, cost = int(total[1]), *(float(total[i]) for i in (2, 3, 4))
    assert f"{steps} steps" in readme and f"**${cost:.2f}, projected** (${conversation:.2f} of it `conversation`, ${lead:.2f} `lead`)" in readme
    runs = json.loads((ROOT / "evidence" / "market" / "runs.json").read_text(encoding="utf-8"))
    assert "0.71" in json.dumps(runs) and "**$0.71, really spent**" in readme
