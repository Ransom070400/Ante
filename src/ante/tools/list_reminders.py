from typing import Any

from ante.errands import spoken_time, errands_for_instance
from ante.tools.core_tools import Tool, ToolDependencies


class ListReminders(Tool):
    """List the reminders that are still to come."""

    name = "list_reminders"
    description = "List the reminders that are still to come, when someone asks about them."
    parameters_schema = {"type": "object", "properties": {}, "required": []}

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Return every reminder with its time."""
        errands = errands_for_instance(deps.instance_path).all()
        return {
            "reminders": [
                {"text": errand.text, "due": spoken_time(errand.due_at), "name": errand.name}
                for errand in errands
                if errand.due_at is not None
            ]
        }
