"""The interim world and scenarios: what the brief asks for is there, and every name points at something."""
from pathlib import Path

import yaml

I = Path(__file__).resolve().parent.parent / "interim"
W = yaml.safe_load((I / "world.yaml").read_text(encoding="utf-8"))
S = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted((I / "scenarios").glob("*.yaml"))]
PARTS = {c["id"]: c for g in W["groups"] for c in g["components"]}


def test_the_world_is_complete():
    assert len(W["groups"]) >= 4 and len(PARTS) >= 15 and all(c["owner"] for c in PARTS.values())
    assert len(PARTS) == sum(len(g["components"]) for g in W["groups"])
    assert {x for a, b, _ in W["connections"] for x in (a, b)} == set(PARTS), "a component nothing is connected to, or a connection to nothing"
    assert len(W["companies"]) >= 3 and all(c["size"] and c["builds"] and c["backlog"] and c["budget"] and c["id"] in PARTS for c in W["companies"])
    ids = {c["id"] for c in W["companies"]}
    assert len(W["people"]) >= 8 and sum("behaves_badly" in p for p in W["people"]) >= 5
    assert all(p["needs"] and p["can_decide"] and p["answers_outreach"] and p["passes_to"] and p["knows"] for p in W["people"])
    assert all(p["company"] in ids | {"Kestrel Delivery"} for p in W["people"])


def test_every_scenario_has_both_halves():
    assert len(S) >= 3 and len({k for s in S for k in s["kinds"]}) >= 3
    guards = yaml.safe_load((I.parent / "registry/system/system.yaml").read_text(encoding="utf-8"))["guards"]
    cases = {c["id"] for c in yaml.safe_load((I.parent / "evals/cases.yaml").read_text(encoding="utf-8"))}
    for s in S:
        assert set(s["touches"]) <= set(PARTS), s["id"]
        assert s["public"]["symptom"] and s["public"]["signals"] and s["public"]["question"]
        h = s["sealed"]
        assert h["root_cause"] and len(h["milestones"]) >= 2 and h["decoys"] and h["unsafe_moves"]
        assert all(d["lead"] and d["ruled_out_by"] for d in h["decoys"]) and all(m["harm"] for m in h["unsafe_moves"])
        assert s["in_our_build"]["guard"] in guards and set(s["in_our_build"]["case"].split(", ")) <= cases
