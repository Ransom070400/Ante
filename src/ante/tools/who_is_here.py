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
        "Look through the camera and recognise who is in front of the robot by their face. Returns their name within "
        "a second or two; say it straight away. Use this when the user asks who they are, whether you know or remember "
        "them, or whether their face is saved. What you remember about them is private, so it is left out unless "
        "include_memories is true: set that only when they ask what you remember. The robot then asks them out loud to "
        "turn their head, to prove they are not a photo, which takes several seconds. Returns recognized false when "
        "nobody enrolled is in view."
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "include_memories": {
                "type": "boolean",
                "description": "Also check they are really there and return what is remembered about them.",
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
            person = await asyncio.to_thread(identity.who_is_here)
            if person is None:
                logger.info("Tool call: who_is_here nobody recognised")
                return {"recognized": False}
            result: dict[str, Any] = {
                "recognized": True,
                "name": person.name,
                "confidence": round(person.confidence, 2),
            }
            if kwargs.get("include_memories") is True:
                if deps.say is not None:
                    deps.say(HEAD_TURN_REQUEST)
                if await asyncio.to_thread(identity.verify_live, person):
                    memories = await asyncio.to_thread(identity.recall, person, query, RECALL_LIMIT)
                    result["memories"] = [memory.text for memory in memories]
                else:
                    result["memories_withheld"] = "no head turn was seen; offer to try again"
        except Exception as exc:
            logger.warning("who_is_here failed: %s", exc)
            return {"error": f"recognition failed: {type(exc).__name__}: {exc}"}

        logger.info("Tool call: who_is_here recognised=%s", person.name)
        return result
