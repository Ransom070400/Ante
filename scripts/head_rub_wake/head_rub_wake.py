"""Wake a sleeping Reachy Mini and start its startup app when someone rubs its head.

Asleep, the motors are off but still report their angles, so a hand on the head shows up as a small
turn. Runs as its own service because no app is running while the robot sleeps.
"""

import json
import time
import asyncio
import logging
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Sequence

import websockets


logger = logging.getLogger("head_rub_wake")

DAEMON = "localhost:8000"
STATE_URL = f"ws://{DAEMON}/api/state/ws/full?frequency=10&with_head_joints=true"
MOVED_RAD = 0.009  # recorded rubs turn the head 0.017 or more; noise and footsteps stay under 0.008
WINDOW_S = 1.0
SETTLE_S = 3.0  # the head sinks for a moment after the motors switch off
RETRY_S = 5.0


class HeadRubDetector:
    """Reports a rub once when a resting head is moved."""

    def __init__(self) -> None:
        """Start disarmed until the head has been seen at rest."""
        self._recent: deque[tuple[float, Sequence[float]]] = deque()
        self._still_since: float | None = None

    def update(self, now: float, joints: Sequence[float], asleep: bool) -> bool:
        """Add one reading; return whether it completes a rub."""
        if not asleep:
            self._recent.clear()
            self._still_since = None
            return False
        self._recent.append((now, joints))
        while now - self._recent[0][0] > WINDOW_S:
            self._recent.popleft()
        moved = any(max(angles) - min(angles) >= MOVED_RAD for angles in zip(*(j for _, j in self._recent)))
        if not moved:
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
        logger.info("Head rub ignored: no startup app is set")
    elif _request("/api/apps/current-app-status") is not None:
        logger.info("Head rub ignored: an app is already running")
    else:
        logger.info("Head rub: starting %s", name)
        _request(f"/api/apps/start-app/{name}/no-evict", "POST")


async def watch() -> None:
    """Follow the robot's state and act on head rubs until the connection closes."""
    detector = HeadRubDetector()
    async with websockets.connect(STATE_URL) as states:
        logger.info("Watching for head rubs")
        async for message in states:
            state = json.loads(message)
            joints = state.get("head_joints")
            if joints and detector.update(time.monotonic(), joints, state.get("control_mode") == "disabled"):
                try:
                    await asyncio.to_thread(start_startup_app)
                except (urllib.error.URLError, TimeoutError) as exc:
                    logger.warning("Could not start the app: %s", exc)


async def main() -> None:
    """Keep watching across daemon restarts."""
    while True:
        try:
            await watch()
        except (OSError, TimeoutError, websockets.WebSocketException) as exc:
            logger.info("Robot state unavailable (%s); retrying", type(exc).__name__)
        await asyncio.sleep(RETRY_S)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    asyncio.run(main())
