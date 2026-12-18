import logging
from typing import Any

from ante.errands import errands_for_instance
from ante.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


class CancelReminder(Tool):
    """Cancel one reminder."""

    name = "cancel_reminder"
    description = "Cancel a reminder. Match it by a word or phrase from its text."
    parameters_schema = {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "A word or phrase from the reminder."}},
        "required": ["query"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Delete the one reminder that matches."""
        query = str(kwargs.get("query") or "").strip().lower()
        errands = errands_for_instance(deps.instance_path)
        reminders = [errand for errand in errands.all() if errand.due_at is not None]
        matches = [errand for errand in reminders if query and query in errand.text.lower()]
        if len(matches) != 1:
            return {
                "error": f"{len(matches)} reminders match, nothing was cancelled; ask which one",
                "reminders": [errand.text for errand in reminders],
            }
        errands.remove(matches[0].id)
        logger.info("Tool call: cancel_reminder")
        return {"cancelled": matches[0].text}
