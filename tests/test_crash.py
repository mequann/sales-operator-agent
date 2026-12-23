"""A process that dies anywhere and starts again must leave the world exactly as if it had never died."""
import pytest

import harness as h

IDS = " ".join(h.SMALL)
POINTS = ["event_started", "after_decision", "before_call", "after_call", "after_commit", "event_done", "after_ingest"]


@pytest.fixture(scope="module")
def whole(tmp_path_factory):
    d = tmp_path_factory.mktemp("whole")
    h.finish(d, ids=IDS)
    return h.received(d), h.ends(d)


# the last four broke when we first died at every point there is: see FAILURES.md
@pytest.mark.parametrize("point,n", [(p, n) for p in POINTS for n in (1, 7, 20)] + [("before_call", 41), ("after_call", 33), ("after_call", 41), ("after_call", 57)])
def test_crash_then_restart_changes_nothing(tmp_path, whole, point, n):
    r = h.crash_and_restart(tmp_path / "run", f"{point}:{n}", ids=IDS)
    assert r["crashed"]
    assert r["received"] == whole[0]
    assert r["ends"] == whole[1]


@pytest.mark.parametrize("after", [0.9, 1.4])
def test_real_sigkill(tmp_path, whole, after):
    r = h.sigkill_and_restart(tmp_path / "run", after, ids=IDS)
    assert r["received"] == whole[0]
