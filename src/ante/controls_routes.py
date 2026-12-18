"""JSON-RPC methods for the everyday controls: volume, sleep, quiet hours and time zone."""

import os
import json
import asyncio
import logging
import urllib.error
import urllib.request
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from collections.abc import Callable

from reachy_mini import ReachyMini
from reachy_mini.io.jsonrpc import JsonRpcError
from reachy_mini.apps.jsonrpc_server import JsonRpcServer
from ante.config import (
    TIMEZONE_ENV,
    QUIET_HOURS_ENV,
    APP_TIMEOUT_MINUTES_ENV,
    parse_quiet_hours,
    resolve_app_timeout_minutes,
)


logger = logging.getLogger(__name__)

_VOLUME_TIMEOUT_S = 5.0


def _volume(robot: ReachyMini, level: int | None = None) -> int:
    """Return the speaker volume in percent, after setting it to ``level`` if given."""
    url = f"http://{robot.client.host}:{robot.client.port}/api/volume/"
    request = urllib.request.Request(url + "current")
    if level is not None:
        body = json.dumps({"volume": level}).encode()
        request = urllib.request.Request(url + "set", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=_VOLUME_TIMEOUT_S) as response:
        return int(json.load(response)["volume"])


def _validated(params: dict[str, Any]) -> dict[str, str]:
    """Return the environment values for ``params``; raise ValueError if one makes no sense."""
    values: dict[str, str] = {}
    if "sleep_after_minutes" in params:
        minutes = int(params["sleep_after_minutes"])
        if minutes < 0:
            raise ValueError("negative sleep time")
        values[APP_TIMEOUT_MINUTES_ENV] = str(minutes)
    if "quiet_hours" in params:
        quiet_hours = str(params["quiet_hours"] or "off")
        parse_quiet_hours(quiet_hours)
        values[QUIET_HOURS_ENV] = quiet_hours
    if "timezone" in params:
        values[TIMEZONE_ENV] = ZoneInfo(str(params["timezone"])).key
    return values


def register_controls_methods(
    rpc: JsonRpcServer, robot: ReachyMini, persist: Callable[[dict[str, str]], None]
) -> None:
    """Register the methods; ``persist`` saves environment values for this and later runs."""

    async def get(_params: dict[str, Any]) -> dict[str, Any]:
        volume: int | None = None
        try:
            volume = await asyncio.to_thread(_volume, robot)
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
            logger.warning("Could not read the volume: %s", exc)
        quiet_hours = os.getenv(QUIET_HOURS_ENV, "")
        return {
            "volume": volume,
            "sleep_after_minutes": resolve_app_timeout_minutes() or 0,
            "quiet_hours": None if quiet_hours in {"", "off"} else quiet_hours,
            "timezone": os.getenv(TIMEZONE_ENV) or None,
        }

    async def save(params: dict[str, Any]) -> dict[str, Any]:
        try:
            values = _validated(params)
            volume = int(params["volume"]) if params.get("volume") is not None else None
        except (ValueError, TypeError, ZoneInfoNotFoundError) as exc:
            raise JsonRpcError(str(exc), reason="invalid_control", code=-32602) from exc
        persist(values)
        if volume is not None:
            try:
                await asyncio.to_thread(_volume, robot, volume)
            except (urllib.error.URLError, TimeoutError) as exc:
                raise JsonRpcError(str(exc), reason="volume_failed") from exc
        return await get({})

    rpc.register("controls.get", get)
    rpc.register("controls.set", save)
