from types import SimpleNamespace
from unittest.mock import MagicMock, call

import numpy as np
import pytest

from reachy_mini.reachy_mini import SLEEP_HEAD_POSE
from ante import app_lifecycle
from ante.tools.core_tools import ToolDependencies


def test_request_stop_current_app_posts_to_daemon(monkeypatch) -> None:
    """The app stop request should call the connected Reachy daemon endpoint."""

    class FakeResponse:
        def __enter__(self) -> "FakeResponse":
            return self

        def __exit__(self, *_args: object) -> None:
            pass

        def read(self) -> bytes:
            return b"{}"

    def fake_urlopen(request, timeout):
        assert request.full_url == "http://192.168.1.42:8000/api/apps/stop-current-app"
        assert request.get_method() == "POST"
        assert timeout == 2.0
        return FakeResponse()

    monkeypatch.setattr(app_lifecycle.urllib.request, "urlopen", fake_urlopen)
    robot = SimpleNamespace(client=SimpleNamespace(host="192.168.1.42", port=8000))

    assert app_lifecycle.request_stop_current_app(robot, MagicMock())


def test_wake_up_if_sleeping_enables_motors_before_wake_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """Startup should enable sleeping motors before playing the wake-up movement."""
    robot = MagicMock()
    robot.get_current_head_pose.return_value = SLEEP_HEAD_POSE.copy()
    monkeypatch.setattr(app_lifecycle, "_wait_until_hands_off", lambda robot: None)

    assert app_lifecycle.wake_up_if_sleeping(robot, MagicMock())

    assert robot.method_calls == [
        call.get_current_head_pose(),
        call.enable_motors(),
        call.wake_up(),
    ]


@pytest.mark.parametrize("held_by", ["joints", "gyroscope"])
def test_wake_up_waits_until_hands_are_off(monkeypatch: pytest.MonkeyPatch, held_by: str) -> None:
    """A hand still moving or rubbing the head delays the movement until it has been still for a second."""
    clock = [0.0]
    monkeypatch.setattr(
        app_lifecycle,
        "time",
        SimpleNamespace(monotonic=lambda: clock[0], sleep=lambda seconds: clock.__setitem__(0, clock[0] + seconds)),
    )

    class HeldRobot:
        """A sleeping robot someone touches for the first three seconds."""

        def get_current_joint_positions(self) -> tuple[list[float], list[float]]:
            """Return joints that move only while held."""
            return [clock[0] if held_by == "joints" and clock[0] < 3 else 3.0] * 7, [0.0, 0.0]

        @property
        def imu(self) -> dict[str, list[float]]:
            """Return a gyroscope reading that shakes only while rubbed."""
            return {"gyroscope": [0.1 if held_by == "gyroscope" and clock[0] < 3 else 0.01, 0.0, 0.0]}

    app_lifecycle._wait_until_hands_off(HeldRobot())

    assert 3.9 < clock[0] < 4.3


def test_wake_up_if_sleeping_skips_non_sleep_head_pose() -> None:
    """Startup should leave an already-awake robot alone."""
    robot = MagicMock()
    robot.get_current_head_pose.return_value = np.eye(4)

    assert not app_lifecycle.wake_up_if_sleeping(robot, MagicMock())

    robot.get_current_joint_positions.assert_not_called()
    robot.enable_motors.assert_not_called()
    robot.wake_up.assert_not_called()


def test_run_go_to_sleep_tool_uses_runtime_callback() -> None:
    """Synchronous lifecycle paths should enter through the go_to_sleep tool."""
    expected = {"status": "sleeping"}
    go_to_sleep = MagicMock(return_value=expected)
    deps = ToolDependencies(
        reachy_mini=MagicMock(),
        movement_manager=MagicMock(),
        go_to_sleep=go_to_sleep,
    )

    result = app_lifecycle.run_go_to_sleep_tool(deps, MagicMock())

    assert result == expected
    go_to_sleep.assert_called_once_with()
