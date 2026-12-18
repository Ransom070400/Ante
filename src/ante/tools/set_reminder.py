import logging
from typing import Any
from datetime import time, datetime, timedelta

from ante.config import local_now
from ante.errands import spoken_time, errands_for_instance
from ante.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


def _due(kwargs: dict[str, Any], now: datetime) -> datetime:
    """Return when the reminder is due; raise ValueError if that is unclear or past."""
    minutes = kwargs.get("in_minutes")
    if isinstance(minutes, (int, float)) and minutes > 0:
        return now + timedelta(minutes=minutes)
    clock = kwargs.get("time")
    if not isinstance(clock, str):
        raise ValueError("give either in_minutes or time")
    days = kwargs.get("days_from_today")
    due = datetime.combine(now.date(), time.fromisoformat(clock.strip()), now.tzinfo)
    if isinstance(days, int):
        due += timedelta(days=days)
    elif due <= now:
        due += timedelta(days=1)
    if due <= now:
        raise ValueError("that time has already passed")
    return due


class SetReminder(Tool):
    """Remind someone of something at a later time."""

    name = "set_reminder"
    description = (
        "Remind the person of something later, out loud. Give in_minutes for 'in half an hour', or time for a clock "
        "time. If they did not say when, ask. If you cannot tell morning from evening, ask. Afterwards confirm "
        "the returned time out loud."
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": 'What to remind them of, such as "Text your boss".'},
            "in_minutes": {"type": "number", "description": "Minutes from now."},
            "time": {"type": "string", "description": "24-hour clock time HH:MM, such as 18:00."},
            "days_from_today": {
                "type": "integer",
                "description": "With time: 0 for today, 1 for tomorrow. Omit for the next time the clock shows it.",
            },
            "name": {"type": "string", "description": "Who asked, if you know their name."},
        },
        "required": ["text"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Save the reminder."""
        text = kwargs.get("text")
        if not isinstance(text, str) or not text.strip():
            return {"error": "text must be a non-empty string"}
        now = local_now()
        try:
            due = _due(kwargs, now)
        except (ValueError, OverflowError) as exc:
            return {"error": f"no reminder was set: {exc}", "time_now": f"{now:%H:%M}"}

        name = kwargs.get("name")
        errand = errands_for_instance(deps.instance_path).add(
            text, due_at=due.timestamp(), name=name if isinstance(name, str) and name.strip() else None
        )
        logger.info("Tool call: set_reminder due=%s", due)
        return {"reminder": errand.text, "due": spoken_time(due.timestamp()), "time_now": f"{now:%H:%M}"}
