"""Puts the market behind the agent system's ports and moves both through simulated time."""
from __future__ import annotations

from pathlib import Path

from opagent import providers
from opagent.engine import System
from opagent.ports import Ports, ServiceDown

from .world import Handoff, World

START, END = "2027-01-04T08:00", "2027-01-31T23:59"


def build(folder: Path, seed=1, provider="standin", overlays=(), companies=None, owner=None, name=None) -> tuple[System, World]:
    world = World(folder, seed, companies, owner, down=ServiceDown)
    ports = Ports(mail=world, calendar=world, directory=world, owner=world, delivery={"factory_v1": world, "owner_handoff": Handoff(world)}, inbox=world)
    system = System(folder, ports, provider if not isinstance(provider, str) else providers.make(provider), overlays)
    system.start(name or f"week3-seed{seed}", [c["id"] for c in world.companies.values() if not c.get("listed")])
    return system, world


def run(system: System, world: World, until: str = END, each=None) -> None:
    """Jump from one due thing to the next. Safe to call again after a crash: both sides carry on from disk."""
    while True:
        if system.killed() and not world.resume_planned():
            break                                         # held from outside the script: stop here, `resume` lets it go on
        due = [t for t in (system.next_due(), world.next_due()) if t]
        t = max(min(due, default=until), system.now)
        if t >= until or not due:
            break
        world.advance(t)
        system.ingest(t)
        while system.step(t):
            system.ingest(t)
            system.after_week_end()
        if each:
            each(t)
