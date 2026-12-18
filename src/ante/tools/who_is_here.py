import asyncio
import logging
from typing import Any

from ante.people import HEAD_TURN_REQUEST
from ante.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)

RECALL_LIMIT = 10  # recall matches words, not meaning, so let the model pick from more facts


class WhoIsHere(Tool):
    """Recognise the person in front of the camera and recall what is remembered about them."""

    name = "who_is_here"
    description = (
        "Always call this before saying that you do not know someone or their name. Look through the camera and "
        "recognise who is in front of the robot by their face. Returns their name within a second or two. A returned name is certain: say it warmly and with confidence, never express doubt and never "
        "ask them to turn their head. Use this when the user asks who someone is, whether you know or remember them, "
        "or whether their face is saved. Look again each time you are asked; someone else may be there now. With "
        "several people in view it returns all their names, nearest first. Returns recognized false when nobody "
        "enrolled is in view."
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "share_private_facts": {
                "type": "boolean",
                "description": (
                    "True only when they ask for facts, such as 'what do you know about me?'. Leave it out for "
                    "'do you know me?', 'do you remember me?' or 'who am I?'."
                ),
            },
            "topic": {
                "type": "string",
                "description": "What to recall about them, such as hobbies, family, or work. Defaults to anything.",
            },
        },
        "required": [],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Recognise the visible person and recall facts about them."""
        if deps.identity is None:
            return {"error": "People memory is not available on this robot"}
        if not deps.camera_enabled:
            return {"error": "Camera is disabled"}

        topic = kwargs.get("topic")
        query = topic.strip() if isinstance(topic, str) and topic.strip() else "what do they like or care about"
        identity = deps.identity
        try:
            people = await asyncio.to_thread(identity.people_here)
            if not people:
                logger.info("Tool call: who_is_here nobody recognised")
                return {"recognized": False}
            if len(people) > 1:
                names = [person.name for person in people]
                logger.info("Tool call: who_is_here recognised=%s", ", ".join(names))
                several: dict[str, Any] = {"recognized": True, "names": names}
                if kwargs.get("share_private_facts") is True:
                    several["private_facts"] = "Only shared with one person at a time. Say so."
                return several
            person = people[0]
            result: dict[str, Any] = {"recognized": True, "name": person.name}
            if kwargs.get("share_private_facts") is True:
                facts = await asyncio.to_thread(identity.recall, person, query, RECALL_LIMIT)
                if facts and not await asyncio.to_thread(identity.verify_live, person, 0):
                    if deps.say is not None:
                        deps.say(f"You recognise {person.name}: greet them by name first. {HEAD_TURN_REQUEST}")
                    if not await asyncio.to_thread(identity.verify_live, person):
                        result["private_facts"] = "Not shared this time. Do not mention it unless they ask again."
                        return result
                result["private_facts"] = [fact.text for fact in facts]
        except Exception as exc:
            logger.warning("who_is_here failed: %s", exc)
            return {"error": f"recognition failed: {type(exc).__name__}: {exc}"}

        logger.info("Tool call: who_is_here recognised=%s", person.name)
        return result
