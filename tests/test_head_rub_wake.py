"""Tests for the standalone head-rub watcher."""

import sys
import importlib.util
from pathlib import Path

import pytest


_SCRIPT = Path(__file__).parents[1] / "scripts" / "head_rub_wake" / "head_rub_wake.py"
_spec = importlib.util.spec_from_file_location("head_rub_wake", _SCRIPT)
assert _spec is not None and _spec.loader is not None
head_rub_wake = importlib.util.module_from_spec(_spec)
sys.modules["head_rub_wake"] = head_rub_wake
_spec.loader.exec_module(head_rub_wake)


def _rubs(yaws: list[float], asleep: bool = True) -> int:
    detector = head_rub_wake.HeadRubDetector()
    return sum(detector.update(i / 10, [yaw, 0.5], asleep) for i, yaw in enumerate(yaws))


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
