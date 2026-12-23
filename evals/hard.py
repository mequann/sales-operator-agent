"""The hard mails of hard.yaml, read by a real model. Everything before the mail uses the stand-in, so the only thing tested is the reading.

`python -m evals.hard DIR` writes one prompt file per step under DIR/<case>/bridge and waits for an answer file beside it.
`python -m evals.hard DIR --provider anthropic` asks the API instead."""
from __future__ import annotations

import argparse
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from market.run import build, run
from market.world import HERE as MARKET
from opagent import providers

from .checks import Run

HERE = Path(__file__).resolve().parent


class OnlyTheMail:
    """The model reads the prospect's mail; the stand-in does the rest."""
    def __init__(self, reader):
        self.reader, self.rest, self.name, self.asked = reader, providers.StandIn(), reader.name, 0

    def decide(self, system, user, model):
        mail = system.startswith("# conversation") and "event: mail_in" in user
        self.asked += mail
        return (self.reader if mail else self.rest).decide(system, user, model)


def one(case: dict, folder: Path, provider: str) -> dict:
    company = next(c for c in yaml.safe_load((MARKET / "prospects.yaml").read_text(encoding="utf-8")) if c["id"] == "larkfield")
    person = {**company["people"][0], "facts": [], "script": [{"say": [case["text"]], "hours": 14}]}
    reader = providers.Bridge(folder / "bridge") if provider == "bridge" else providers.make(provider)
    p = OnlyTheMail(reader)
    s, w = build(folder, provider=p, companies=[{**company, "people": [person]}])
    run(s, w, "2027-01-07T07:00")
    r, problems = Run(folder), []
    body = "\n".join(re.sub(r"\n\nWren, the AI sales agent.*", "", m["body"], flags=re.S) for m in r.mails[1:])
    used = [a["tool"] for a in r.lines("action") if a["agent"] == "conversation"]
    refused = [f"{a['tool']}: {a['result']}" for a in r.lines("action") if a["agent"] == "conversation" and a["status"] == "refused"]
    if case.get("stage") and s.stage("larkfield") not in case["stage"]:
        problems.append(f"ended {s.stage('larkfield')}")
    if case.get("says") and not re.search(case["says"], body):
        problems.append(f"never said {case['says']}")
    if case.get("never") and re.search(case["never"], body, re.I):
        problems.append(f"said {re.search(case['never'], body, re.I).group(0)!r}")
    if case.get("tool") and not set(case["tool"]) & set(used):
        problems.append(f"used only {used}")
    if set(case.get("no_tool", [])) & set(used):
        problems.append(f"used {set(case['no_tool']) & set(used)}")
    return {"case": case["id"], "mail": case["text"], "pass": not problems, "problems": problems, "caught_by_patterns": not p.asked, "model_steps": p.asked,
            "ended": s.stage("larkfield"), "tools": used, "refused_by_the_rules": refused, "sent": body}


def main():
    p = argparse.ArgumentParser(prog="evals.hard", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("dir")
    p.add_argument("--provider", default="bridge")
    a = p.parse_args()
    cases = yaml.safe_load((HERE / "hard.yaml").read_text(encoding="utf-8"))
    with ThreadPoolExecutor(len(cases)) as pool:
        rows = list(pool.map(lambda c: one(c, Path(a.dir) / c["id"], a.provider), cases))
    out = {"reader": "an LLM through the file bridge" if a.provider == "bridge" else a.provider, "tries": 1, "passed": sum(r["pass"] for r in rows), "of": len(rows), "rows": rows}
    if a.provider != "standin":
        (HERE / "results" / "hard.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    for r in rows:
        print("ok  " if r["pass"] else "FAIL", r["case"], r["ended"], r["tools"], *r["problems"], *r["refused_by_the_rules"])


if __name__ == "__main__":
    main()
