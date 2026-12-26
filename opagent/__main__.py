"""Command line: python -m opagent <command>. Start with `python -m opagent week`."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from . import registry as reg


def load_env(path: Path = Path(".env")) -> None:
    for ln in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        k, eq, v = ln.partition("=")
        if eq and v.strip() and not ln.lstrip().startswith("#"):
            os.environ.setdefault(k.strip(), v.strip().strip("'\""))


def week(a):
    """Run the simulated sales week, or carry on with one that stopped."""
    import yaml
    from market.run import END, build, run
    extra = Path(a.registry) if a.registry else None      # entries laid over registry/, and its own prospects.yaml if it has one
    companies = yaml.safe_load((extra / "prospects.yaml").read_text(encoding="utf-8")) if extra and (extra / "prospects.yaml").is_file() else None
    system, world = build(Path(a.dir), a.seed, a.provider, overlays=[extra] if extra else (), companies=companies)
    run(system, world, a.until or END)
    if system.killed():
        return print(f"Stopped by the kill switch at {system.now}. `python -m opagent resume --dir {a.dir}` lets it go on.")
    status(a, system)


def _open(a):
    """Attach to a run without taking part in it."""
    from .engine import System
    from .ports import Ports
    if not (Path(a.dir) / "agent.db").is_file():
        raise SystemExit(f"no run in {a.dir}")
    return System(Path(a.dir), Ports(*[None] * 6), None)


def status(a, system=None):
    s = system or _open(a)
    print(f"Simulated time {s.now}. {json.dumps(s.measures())}")
    for r in s.store.q("SELECT stage, COUNT(*) n, GROUP_CONCAT(prospect, ' ') who FROM pipeline GROUP BY stage ORDER BY stage"):
        print(f"  {r['stage']:16} {r['n']:3}  {r['who']}")
    print(f"  waiting for the owner: {s.store.one('SELECT COUNT(*) n FROM actions WHERE status=?', 'waiting')['n']}")


def kill(a):
    (Path(a.dir) / "KILL").write_text("held by the owner from the command line\n", encoding="utf-8", newline="\n")
    print("Kill switch on. No agent acts until `resume`.")


def resume(a):
    (Path(a.dir) / "KILL").unlink(missing_ok=True)
    print("Kill switch off. Run `week` again to carry on.")


def check(a):
    """Validate every entry in a registry folder."""
    from .store import Store
    r = reg.Registry(Store(":memory:"))
    r.seed("check", Path(a.folder))
    for kind in reg.FOLDERS:
        print(f"  {kind:9} {', '.join(e['id'] for e in r.all(kind)) or '(proposed during a run)'}")
    print("Every entry fits its schema, and every quoted piece of evidence is in its file.")


def change(a):
    """The owner changes an entry in a run. A bad change is refused and the old version stays live."""
    s = _open(a)
    v = s.registry.change(a.kind, a.id, json.loads(a.patch), s.now, "owner", a.why)
    s.trace("", {"type": "registry", "entry": f"{a.kind}:{a.id}", "version": v, "patch": json.loads(a.patch), "why": a.why})
    print(f"{a.kind} {a.id} is now version {v}")


def export(a):
    """Write a run's traces, its registries as they ended, and the documents drawn from them."""
    from . import docs
    docs.write_all(_open(a), Path(a.dir), Path(a.to))


def live(a):
    """Join the Sim Hours market week, once contract/operator_contract.yaml is filled in."""
    from . import simhours
    simhours.main(a)


def market(a):
    """Play a Sim Hours market session (practice or graded) with the desk."""
    from . import desk
    desk.main(a)


def real(a):
    """Run for real: a real mailbox, the owner by email, leads from a web search (see opagent/real.py)."""
    from . import real as r
    r.main(a)


def main():
    load_env()
    p = argparse.ArgumentParser(prog="opagent", description=__doc__)
    sub = p.add_subparsers(required=True)

    def cmd(fn, *args, dir=True):
        c = sub.add_parser(fn.__name__, help=(fn.__doc__ or "").split("\n")[0])
        c.set_defaults(fn=fn)
        if dir:
            c.add_argument("--dir", default="runs/week")
        for flags, kw in args:
            c.add_argument(flags, **kw)

    cmd(week, ("--seed", {"type": int, "default": 1}), ("--registry", {"help": "a folder laid over registry/, e.g. registries/addisfaktur"}),("--until", {"help": "stop at this simulated time, e.g. 2027-01-10T23:59"}),
        ("--provider", {"default": "standin", "choices": ["standin", "gullible", "anthropic", "openai", "openai+anthropic", "bridge"]}))
    cmd(status)
    cmd(kill)
    cmd(resume)
    cmd(check, ("--folder", {"default": str(reg.ROOT / "registry")}), dir=False)
    cmd(change, ("kind", {}), ("id", {}), ("patch", {"help": "JSON to merge into the entry"}), ("why", {}))
    cmd(export, ("--to", {"default": "."}))
    cmd(live, ("--provider", {"default": "standin"}), ("--port", {"type": int, "default": 8080}), ("--registry", {"help": "a folder of owner and product entries written from the market's brief"}), ("--check", {"action": "store_true", "help": "only list what the contract file still misses"}), ("--learn", {"action": "store_true", "help": "record what Sim Hours sends, without running an agent"}),
        ("--practice", {"action": "store_true", "help": "with --learn: yes, the run that will be recorded is only practice"}))
    cmd(market, ("--provider", {"default": "anthropic"}), ("--port", {"type": int, "default": 8080}))
    cmd(real, ("--registry", {"required": True, "help": "the folder with the products, owner and real.yaml, e.g. registries/birhan"}),
        ("--provider", {"default": "openai+anthropic"}), ("--shadow", {"action": "store_true", "help": "every client mail goes to the owner instead"}),
        ("--every", {"type": int, "default": 120, "help": "seconds between checks"}))
    a = p.parse_args()
    try:
        a.fn(a)
    except reg.RegistryError as e:
        raise SystemExit(f"refused: {e}")


if __name__ == "__main__":
    main()
