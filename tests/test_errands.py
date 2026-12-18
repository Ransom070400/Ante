"""Tests for reminders, and for the tools that set them."""

from typing import Any
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import MagicMock

import pytest

from ante.config import in_quiet_hours
from ante.errands import ErrandStore, ReminderClock, is_birthday, errands_for_instance
from ante.tools.core_tools import ToolDependencies
from ante.tools.set_reminder import SetReminder
from ante.tools.leave_message import LeaveMessage
from ante.tools.list_reminders import ListReminders
from ante.tools.cancel_reminder import CancelReminder


NOW = datetime(2026, 12, 18, 17, 30, tzinfo=ZoneInfo("Africa/Lagos"))


def _deps(tmp_path: Path, identity: Any = None) -> ToolDependencies:
    return ToolDependencies(
        reachy_mini=MagicMock(), movement_manager=MagicMock(), instance_path=tmp_path, identity=identity
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("when", "due"),
    [
        ({"in_minutes": 45}, "Friday 18 December at 18:15"),
        ({"time": "18:00"}, "Friday 18 December at 18:00"),
        ({"time": "06:00"}, "Saturday 19 December at 06:00"),
        ({"time": "09:00", "days_from_today": 3}, "Monday 21 December at 09:00"),
        ({"time": "06:00", "days_from_today": 0}, None),
        ({"time": "six"}, None),
        ({"in_minutes": -5}, None),
        ({}, None),
    ],
)
async def test_reminder_is_set_for_the_time_people_mean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, when: dict[str, Any], due: str | None
) -> None:
    """Clock times follow the robot's place, not its UTC clock, and unclear or past times are refused."""
    monkeypatch.setenv("ANTE_TIMEZONE", "Africa/Lagos")
    monkeypatch.setattr("ante.tools.set_reminder.local_now", lambda: NOW)

    result = await SetReminder()(_deps(tmp_path), text="Text your boss", **when)

    assert result.get("due") == due
    assert len(errands_for_instance(tmp_path).all()) == (due is not None)


@pytest.mark.asyncio
async def test_reminders_can_be_listed_and_cancelled(tmp_path: Path) -> None:
    """An ambiguous request cancels nothing."""
    deps = _deps(tmp_path)
    for text in ("Call mum", "Call the bank"):
        await SetReminder()(deps, text=text, in_minutes=10)

    assert "error" in await CancelReminder()(deps, query="call")
    assert await CancelReminder()(deps, query="Bank") == {"cancelled": "Call the bank"}
    assert [reminder["text"] for reminder in (await ListReminders()(deps))["reminders"]] == ["Call mum"]


@pytest.mark.asyncio
async def test_messages_are_only_kept_for_enrolled_people(tmp_path: Path) -> None:
    """A message for somebody the robot cannot recognise would never arrive."""
    identity = MagicMock()
    identity.store.find_by_name.return_value = []
    assert "error" in await LeaveMessage()(_deps(tmp_path, identity), name="Zoe", message="Hi")
    assert errands_for_instance(tmp_path).all() == []


def test_reminder_waits_for_a_gap_then_interrupts_and_is_said_once(tmp_path: Path) -> None:
    """It is kept until it was really said, and apologises when it is late."""
    errands = ErrandStore(tmp_path / "errands.json")
    errands.add("Stretch", due_at=100.0)
    errands.add("A message", person_id="p1")
    now = [99.0]
    say_when_quiet, say_now = MagicMock(return_value=False), MagicMock(return_value=False)
    clock = ReminderClock(errands, say_when_quiet, say_now, lambda: now[0])

    clock.check()
    say_when_quiet.assert_not_called()
    now[0] = 110.0
    clock.check()
    say_now.assert_not_called()
    now[0] = 140.0
    clock.check()
    assert len(errands.all()) == 2  # no session, so nothing was said
    say_now.return_value = True
    now[0] = 1000.0
    clock.check()
    assert "Stretch" in say_now.call_args.args[0] and "sorry" in say_now.call_args.args[0]
    assert [errand.text for errand in errands.all()] == ["A message"]


@pytest.mark.parametrize(
    ("fact", "expected"),
    [
        ("Birthday: 12 May", True),
        ("birthday is on May 12th, 1990", True),
        ("Birthday is the 12th of May", True),
        ("Birthday: 13 May", False),
        ("Daughter's birthday is 12 May", False),
        ("Likes 12 May roses", False),
    ],
)
def test_birthday_is_read_from_their_own_fact_only(fact: str, expected: bool) -> None:
    """A relative's birthday must not be taken for theirs."""
    assert is_birthday(fact, datetime(2026, 5, 12)) is expected


@pytest.mark.parametrize(
    ("hours", "expected"),
    [
        ("", False),
        ("off", False),
        ("nonsense", False),
        ("17:00-18:00", True),
        ("22:00-18:00", True),
        ("18:00-07:00", False),
    ],
)
def test_quiet_hours_can_cross_midnight(monkeypatch: pytest.MonkeyPatch, hours: str, expected: bool) -> None:
    """Both ends are in the robot's place."""
    monkeypatch.setattr("ante.config.local_now", lambda: NOW)
    monkeypatch.setenv("ANTE_QUIET_HOURS", hours)
    assert in_quiet_hours() is expected
