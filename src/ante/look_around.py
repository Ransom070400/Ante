"""Look for someone to greet after waking up."""

import time
import logging
from collections.abc import Callable

from reachy_mini.utils import create_head_pose
from ante.tools.core_tools import ToolDependencies
from ante.dance_emotion_moves import GotoQueueMove


logger = logging.getLogger(__name__)

_FIRST_LOOK_S = 2.0
_TURN_S = 1.0
_HOLD_S = 2.0  # long enough for a recognition look
_VIEWS = ((-15, 0), (-10, 35), (-10, -35))  # pitch and yaw in degrees; people are taller than the robot


def look_around(deps: ToolDependencies, is_found: Callable[[], bool]) -> None:
    """Turn the head to a few places until someone is found; face forward again if nobody is."""

    def wait(seconds: float) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if is_found():
                return True
            time.sleep(0.1)
        return False

    def turn(pitch: float, yaw: float) -> None:
        head = deps.reachy_mini.get_current_head_pose()
        joints, (right, left) = deps.reachy_mini.get_current_joint_positions()
        deps.movement_manager.queue_move(
            GotoQueueMove(
                target_head_pose=create_head_pose(pitch=pitch, yaw=yaw, degrees=True),
                start_head_pose=head,
                start_antennas=(right, left),
                target_body_yaw=joints[0],
                start_body_yaw=joints[0],
                duration=_TURN_S,
            )
        )
        deps.movement_manager.set_moving_state(_TURN_S + _HOLD_S)

    if wait(_FIRST_LOOK_S):
        return
    for pitch, yaw in _VIEWS:
        turn(pitch, yaw)
        if wait(_TURN_S + _HOLD_S):
            break
    logger.info("Looked around and %s", "found someone" if is_found() else "recognised nobody")
    if not is_found():
        turn(0, 0)
