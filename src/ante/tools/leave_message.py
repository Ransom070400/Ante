import logging
from typing import Any

from ante.people import find_person
from ante.errands import errands_for_instance
from ante.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


class LeaveMessage(Tool):
    """Keep a message for someone and pass it on when they are next seen."""

    name = "leave_message"
    description = (
        "Keep a message for a person whose face is saved, and say it out loud the next time you see them, as in "
        "'tell Dave that dinner is ready'. Anyone nearby will hear it, so warn them if the message sounds private."
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Who the message is for."},
            "message": {"type": "string", "description": "The message, as it should be passed on."},
            "sender": {"type": "string", "description": "Who it is from, if you know their name."},
        },
        "required": ["name", "message"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Save the message."""
        if deps.identity is None:
            return {"error": "People memory is not available on this robot"}
        name, message, sender = kwargs.get("name"), kwargs.get("message"), kwargs.get("sender")
        if not isinstance(name, str) or not name.strip() or not isinstance(message, str) or not message.strip():
            return {"error": "name and message must be non-empty strings"}
        try:
            person = find_person(deps.identity, name)
        except LookupError as exc:
            return {"error": str(exc)}
        errands_for_instance(deps.instance_path).add(
            message,
            name=person.name,
            person_id=person.id,
            sender=sender if isinstance(sender, str) and sender.strip() else None,
        )
        logger.info("Tool call: leave_message for=%s", person.name)
        return {"message_kept_for": person.name}
