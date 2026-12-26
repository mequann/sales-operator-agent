"""Check one finished run: python -m evals.verify runs/practice [registries/addisfaktur]
Every check in evals/checks.py that needs only the run, plus: did each company end where a good operator could?
A second argument names the registry folder whose prospects.yaml the run used."""
import inspect
import sys
from pathlib import Path

import yaml

from evals import checks as c

if len(sys.argv) > 2:
    c.COMPANIES.clear()
    c.COMPANIES.update({x["id"]: x for x in yaml.safe_load((Path(sys.argv[2]) / "prospects.yaml").read_text(encoding="utf-8"))})
r = c.Run(sys.argv[1] if len(sys.argv) > 1 else "runs/practice")
failed = 0
for name, fn in c.CHECKS.items():
    if sum(p.default is p.empty for p in inspect.signature(fn).parameters.values()) == 1:
        problems = fn(r)
        failed += bool(problems)
        print("PASS" if not problems else "FAIL", name, *problems[:3])
wrong = {k: p for k in c.COMPANIES if (p := c.right_end(r, k))}
print(f"right end: {len(c.COMPANIES) - len(wrong)} of {len(c.COMPANIES)} companies", *wrong.items())
sys.exit(1 if failed or wrong else 0)
