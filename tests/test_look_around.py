"""Tests for looking around after waking up."""

from unittest.mock import MagicMock

import numpy as np
import pytest

import ante.look_around as look_around_mod


@pytest.mark.parametrize(("found_after_turns", "turns"), [(0, 0), (1, 1), (None, 4)])
def test_head_turns_until_someone_is_found(
    monkeypatch: pytest.MonkeyPatch, found_after_turns: int | None, turns: int
) -> None:
    """It stays facing whoever it found, and faces forward again if there is nobody."""
    for name in ("_FIRST_LOOK_S", "_TURN_S", "_HOLD_S"):
        monkeypatch.setattr(look_around_mod, name, 0.01)
    deps = MagicMock()
    deps.reachy_mini.get_current_head_pose.return_value = np.eye(4)
    deps.reachy_mini.get_current_joint_positions.return_value = ([0.0] * 7, [0.0, 0.0])
    queue = deps.movement_manager.queue_move

    look_around_mod.look_around(deps, lambda: found_after_turns is not None and queue.call_count >= found_after_turns)

    assert queue.call_count == turns
