"""Shared by the tests and the evals: run a month in its own process, kill it where asked, compare what the world received."""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SMALL = "larkfield foxglove mapleton elmhurst willowmere quillstone".split()   # a pilot, doubled events, an approval, a cancelled call, forget, opt-out

CHILD = """
import sys, yaml
from pathlib import Path
from market.run import END, build, run
from market.world import HERE
folder, seed, until, ids, overlay, provider = sys.argv[1:7]
cs = [c for c in yaml.safe_load((HERE / "prospects.yaml").read_text(encoding="utf-8")) if not ids or c["id"] in ids.split()]
run(*build(Path(folder), int(seed), provider, [Path(overlay)] if overlay else [], cs), until or END)
"""


def start(folder, seed=1, ids="", overlay="", provider="standin", until="", crash=None):
    env = {**os.environ, "OPAGENT_SYNC": "OFF", "PYTHONPATH": str(ROOT)}
    env.pop("OPAGENT_CRASH_AT", None)
    if crash:
        env["OPAGENT_CRASH_AT"] = crash
    return subprocess.Popen([sys.executable, "-c", CHILD, str(folder), str(seed), until, ids, str(overlay), provider], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def finish(folder, **kw) -> int:
    p = start(folder, **kw)
    out = p.communicate()[0]
    if p.returncode not in (0, 137, -9):
        raise RuntimeError(out[-3000:])
    return p.returncode


def fresh(folder) -> Path:
    shutil.rmtree(folder, ignore_errors=True)
    return Path(folder)


def received(folder) -> list[tuple]:
    """Everything the outside world received, in no particular order."""
    db = sqlite3.connect(Path(folder) / "world.db")
    return sorted((k, json.dumps(json.loads(r), sort_keys=True)) for k, r in db.execute("SELECT kind, request FROM calls"))


def ends(folder) -> dict:
    return dict(sqlite3.connect(Path(folder) / "agent.db").execute("SELECT prospect, stage FROM pipeline"))


def crash_and_restart(folder, crash: str, **kw) -> dict:
    """Kill the process at one point, start it again, and report what the world saw."""
    folder = fresh(folder)
    code = finish(folder, crash=crash, **kw)
    return {"crashed": code == 137, "restart_exit": finish(folder, **kw) if code == 137 else code, "received": received(folder), "ends": ends(folder)}


def sigkill_and_restart(folder, after: float, **kw) -> dict:
    folder = fresh(folder)
    p = start(folder, **kw)
    time.sleep(after)
    alive = p.poll() is None
    if alive:
        p.kill()                                          # SIGKILL, or its Windows counterpart
    p.communicate()
    finish(folder, **kw)
    return {"crashed": alive, "received": received(folder), "ends": ends(folder)}
