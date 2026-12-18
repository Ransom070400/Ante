"""Things Ante was asked to say later: reminders at a time, and messages for a person."""

import os
import re
import json
import time
import uuid
import logging
import threading
from typing import Any
from pathlib import Path
from datetime import datetime
from dataclasses import asdict, dataclass
from collections.abc import Callable

from ante.config import local_now
from ante.memory import normalize_memory_text, memory_path_for_instance


logger = logging.getLogger(__name__)

_STORE_LOCK = threading.Lock()  # tools, the app pages and the reminder clock each open the file
ERRANDS_FILENAME = "errands.v1.json"  # scripts/head_rub_wake reads it to wake the robot for a reminder
POLL_S = 5.0
INTERRUPT_AFTER_S = 30.0  # a reminder waits this long for a gap in the conversation
LATE_AFTER_S = 300.0
_BIRTHDAY = re.compile(
    r"^birthday\W+(?:is\s+)?(?:on\s+)?(?:the\s+)?(?:"
    r"(?P<day>\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<month>[a-z]{3,})|(?P<month2>[a-z]{3,})\s+(?P<day2>\d{1,2})(?:st|nd|rd|th)?)\b",
    re.IGNORECASE,
)
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


@dataclass(frozen=True)
class Errand:
    """A reminder when it has ``due_at``, otherwise a message for the enrolled person ``person_id``."""

    id: str
    text: str
    name: str | None = None  # who to remind, or who the message is for
    due_at: float | None = None
    person_id: str | None = None
    sender: str | None = None


class ErrandStore:
    """Errands saved in a small file, so they survive a restart."""

    def __init__(self, path: Path) -> None:
        """Use the file at ``path``, which need not exist yet."""
        self._path = path

    def all(self) -> list[Errand]:
        """Return every errand, oldest first."""
        with _STORE_LOCK:
            return self._read()

    def add(self, text: str, **details: Any) -> Errand:
        """Save and return a new errand."""
        errand = Errand(id=uuid.uuid4().hex, text=normalize_memory_text(text), **details)
        with _STORE_LOCK:
            self._write([*self._read(), errand])
        return errand

    def remove(self, *ids: str) -> None:
        """Delete the errands with these ids."""
        with _STORE_LOCK:
            self._write([errand for errand in self._read() if errand.id not in ids])

    def _read(self) -> list[Errand]:
        try:
            return [Errand(**entry) for entry in json.loads(self._path.read_text(encoding="utf-8"))]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Could not read reminders and messages: %s", exc)
            return []

    def _write(self, errands: list[Errand]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        new = self._path.with_suffix(".tmp")
        new.write_text(json.dumps([asdict(errand) for errand in errands], indent=2), encoding="utf-8")
        os.replace(new, self._path)


def errands_for_instance(instance_path: str | Path | None) -> ErrandStore:
    """Return the errands of this app instance."""
    return ErrandStore(memory_path_for_instance(instance_path).with_name(ERRANDS_FILENAME))


def spoken_time(timestamp: float) -> str:
    """Return a time the way it should be said, such as "Friday 18 December at 18:00"."""
    moment = datetime.fromtimestamp(timestamp, local_now().tzinfo)
    return f"{moment:%A} {moment.day} {moment:%B} at {moment:%H:%M}"


def is_birthday(fact: str, today: datetime) -> bool:
    """Return whether ``fact`` reads like "Birthday: 12 May" and that is today."""
    match = _BIRTHDAY.match(fact.strip())
    if match is None:
        return False
    month = (match["month"] or match["month2"]).lower()[:3]
    return month == _MONTHS[today.month - 1] and int(match["day"] or match["day2"]) == today.day


class ReminderClock:
    """Says reminders when they are due."""

    def __init__(
        self,
        errands: ErrandStore,
        say_when_quiet: Callable[[str], bool],
        say_now: Callable[[str], bool],
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Both callbacks return False when they could not speak, and the reminder is then kept."""
        self._errands = errands
        self._say_when_quiet = say_when_quiet
        self._say_now = say_now
        self._clock = clock

    def check(self) -> None:
        """Say the earliest reminder that is due, between sentences if possible."""
        now = self._clock()
        due = [errand for errand in self._errands.all() if errand.due_at is not None and errand.due_at <= now]
        if not due:
            return
        errand = min(due, key=lambda reminder: reminder.due_at or 0.0)
        late = now - (errand.due_at or now)
        prompt = (
            f"It is time for a reminder that {errand.name or 'the person here'} asked you for. "
            f'Say it now in one short sentence: "{errand.text}". Do not call a tool.'
        )
        if late > LATE_AFTER_S:
            prompt += f" It was due {spoken_time(errand.due_at or now)}, so say sorry for being late."
        if self._say_when_quiet(prompt) or (late > INTERRUPT_AFTER_S and self._say_now(prompt)):
            self._errands.remove(errand.id)
            logger.info("Said a reminder")
