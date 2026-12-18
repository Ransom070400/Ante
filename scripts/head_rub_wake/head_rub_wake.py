"""Wake a sleeping Reachy Mini and start its startup app when someone rubs its head or a reminder is due.

A gentle rub shows up as a shake lasting a second or two on the motion sensor in the head. A firm one
also turns the head, which the motors report even while they are off. Runs as its own service because no app is running while the robot sleeps.
"""

import json
import math
import time
import asyncio
import logging
import urllib.error
import urllib.request
from pathlib import Path
from collections import deque
from importlib.util import find_spec
from collections.abc import Sequence

import websockets


logger = logging.getLogger("head_rub_wake")

DAEMON = "localhost:8000"
STATE_URL = f"ws://{DAEMON}/api/state/ws/full?frequency=25&with_head_joints=true&with_imu=true"
MOVED_RAD = 0.009  # recorded rubs turn the head 0.017 or more; noise and footsteps stay under 0.008
SHAKE_RAD_S = 0.03  # average over the window; the gentlest recorded rub is just above this
SHAKING_SAMPLE_RAD_S = 0.02
SHAKING_FRACTION = 0.6  # a knock is one jolt, a rub keeps going
WINDOW_S = 2.0
SETTLE_S = 3.0  # the head sinks for a moment after the motors switch off
RETRY_S = 5.0
REMINDER_POLL_S = 15.0
ERRANDS_FILENAME = "errands.v1.json"  # written by ante/errands.py


class HeadRubDetector:
    """Reports a rub once when a resting head is moved."""

    def __init__(self) -> None:
        """Start disarmed until the head has been seen at rest."""
        self._recent: deque[tuple[float, Sequence[float], Sequence[float] | None]] = deque()
        self._still_since: float | None = None

    def _turned(self) -> bool:
        return any(max(angles) - min(angles) >= MOVED_RAD for angles in zip(*(j for _, j, _ in self._recent)))

    def _shaken(self) -> bool:
        gyros = [gyro for _, _, gyro in self._recent if gyro is not None]
        if not gyros or self._recent[-1][0] - self._recent[0][0] < 0.9 * WINDOW_S:
            return False
        drift = [sum(axis) / len(gyros) for axis in zip(*gyros)]
        speeds = [math.dist(gyro, drift) for gyro in gyros]
        average = math.sqrt(sum(speed * speed for speed in speeds) / len(speeds))
        shaking = sum(speed > SHAKING_SAMPLE_RAD_S for speed in speeds) / len(speeds)
        return average >= SHAKE_RAD_S and shaking >= SHAKING_FRACTION

    def update(self, now: float, joints: Sequence[float], gyro: Sequence[float] | None, asleep: bool) -> bool:
        """Add one reading (``gyro`` is None without a motion sensor); return whether it completes a rub."""
        if not asleep:
            self._recent.clear()
            self._still_since = None
            return False
        self._recent.append((now, joints, gyro))
        while now - self._recent[0][0] > WINDOW_S:
            self._recent.popleft()
        if not (self._turned() or self._shaken()):
            if self._still_since is None:
                self._still_since = now
            return False
        was_resting = self._still_since is not None and now - self._still_since >= SETTLE_S
        self._still_since = None
        return was_resting


def _request(path: str, method: str = "GET") -> object:
    request = urllib.request.Request(f"http://{DAEMON}{path}", method=method)
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def start_startup_app() -> None:
    """Start the configured startup app, which wakes the robot, unless an app already runs."""
    startup = _request("/api/apps/startup-app")
    name = startup.get("startup_app") if isinstance(startup, dict) else None
    if not name:
        logger.info("Not waking: no startup app is set")
    elif _request("/api/apps/current-app-status") is not None:
        logger.info("Not waking: an app is already running")
    else:
        logger.info("Starting %s", name)
        _request(f"/api/apps/start-app/{name}/no-evict", "POST")


def due_reminders(errands_file: Path, now: float) -> set[str]:
    """Return the ids of the reminders in Ante's file that are due."""
    try:
        errands = json.loads(errands_file.read_text(encoding="utf-8"))
        return {errand["id"] for errand in errands if errand["due_at"] is not None and errand["due_at"] <= now}
    except FileNotFoundError:
        return set()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("Could not read the reminders: %s", exc)
        return set()


async def watch_reminders() -> None:
    """Start the app for each due reminder, once: it may be unable to speak, and must not wake all night."""
    tried: set[str] = set()
    while True:
        ante = find_spec("ante")
        for folder in (ante.submodule_search_locations or []) if ante else []:
            due = due_reminders(Path(folder) / ERRANDS_FILENAME, time.time()) - tried
            if due:
                try:
                    await asyncio.to_thread(start_startup_app)
                    tried |= due
                except (urllib.error.URLError, TimeoutError) as exc:
                    logger.warning("Could not start the app: %s", exc)
        await asyncio.sleep(REMINDER_POLL_S)


async def watch() -> None:
    """Follow the robot's state and act on head rubs until the connection closes."""
    detector = HeadRubDetector()
    async with websockets.connect(STATE_URL) as states:
        logger.info("Watching for head rubs")
        async for message in states:
            state = json.loads(message)
            joints = state.get("head_joints")
            gyro = (state.get("imu") or {}).get("gyroscope")
            if joints and detector.update(time.monotonic(), joints, gyro, state.get("control_mode") == "disabled"):
                try:
                    await asyncio.to_thread(start_startup_app)
                except (urllib.error.URLError, TimeoutError) as exc:
                    logger.warning("Could not start the app: %s", exc)


async def main() -> None:
    """Keep watching across daemon restarts."""
    reminders = asyncio.create_task(watch_reminders())  # kept in a variable so it is not garbage collected
    while True:
        try:
            await watch()
        except (OSError, TimeoutError, websockets.WebSocketException) as exc:
            logger.info("Robot state unavailable (%s); retrying", type(exc).__name__)
        await asyncio.sleep(RETRY_S)
        if reminders.done():
            reminders.result()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    asyncio.run(main())
