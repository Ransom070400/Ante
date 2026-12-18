"""Tests for the standalone head-rub watcher."""

import sys
import importlib.util
from pathlib import Path

import pytest

from ante.errands import ErrandStore


_SCRIPT = Path(__file__).parents[1] / "scripts" / "head_rub_wake" / "head_rub_wake.py"
_spec = importlib.util.spec_from_file_location("head_rub_wake", _SCRIPT)
assert _spec is not None and _spec.loader is not None
head_rub_wake = importlib.util.module_from_spec(_spec)
sys.modules["head_rub_wake"] = head_rub_wake
_spec.loader.exec_module(head_rub_wake)


def _rubs(yaws: list[float], asleep: bool = True) -> int:
    detector = head_rub_wake.HeadRubDetector()
    return sum(detector.update(i / 10, [yaw, 0.5], None, asleep) for i, yaw in enumerate(yaws))


@pytest.mark.parametrize(
    ("turn_rad", "asleep", "rubs"),
    [(0.018, True, 1), (0.005, True, 0), (0.018, False, 0)],
)
def test_only_a_clear_turn_of_a_sleeping_head_is_a_rub(turn_rad: float, asleep: bool, rubs: int) -> None:
    """A rub counts once; encoder noise and an awake robot's own movement do not."""
    assert _rubs([0.0] * 60 + [turn_rad] * 20, asleep) == rubs


def test_head_sinking_as_it_falls_asleep_is_not_a_rub() -> None:
    """Movement before the head has come to rest is ignored."""
    assert _rubs([i * 0.01 for i in range(20)] + [0.2] * 60) == 0


@pytest.mark.parametrize(
    ("shake_rad_s", "shaking_s", "rubs"),
    [(0.06, 3.0, 1), (0.3, 0.3, 0), (0.01, 3.0, 0)],
)
def test_a_gentle_rub_is_a_shake_that_keeps_going(shake_rad_s: float, shaking_s: float, rubs: int) -> None:
    """A lasting shake counts without the head turning; a single knock and sensor noise do not."""
    detector = head_rub_wake.HeadRubDetector()
    found = 0
    for i in range(250):
        now = i / 25
        speed = shake_rad_s * (-1) ** i if 5.0 <= now < 5.0 + shaking_s else 0.0
        found += detector.update(now, [0.0, 0.5], [speed, 0.0, 0.0], True)
    assert found == rubs


def test_only_due_reminders_wake_the_robot(tmp_path: Path) -> None:
    """Messages have no time, and a damaged or missing file must not stop the watcher."""
    path = tmp_path / "errands.v1.json"
    assert head_rub_wake.due_reminders(path, 100.0) == set()
    errands = ErrandStore(path)
    due = errands.add("Stretch", due_at=99.0)
    errands.add("Later", due_at=101.0)
    errands.add("A message", person_id="p1")
    assert head_rub_wake.due_reminders(path, 100.0) == {due.id}
    path.write_text("{")
    assert head_rub_wake.due_reminders(path, 100.0) == set()
