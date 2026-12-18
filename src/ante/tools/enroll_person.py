import asyncio
import logging
from typing import Any

from ante.config import greet_people_enabled
from ante.tools.core_tools import Tool, ToolDependencies


logger = logging.getLogger(__name__)


class EnrollPerson(Tool):
    """Learn a new person's face so the robot can recognise them later."""

    name = "enroll_person"
    description = (
        "Scan and save the face of the person in front of the robot so you can recognise them later. ONLY call this "
        "after the person has clearly agreed out loud to being remembered (asking you to remember their face counts); "
        "set consent to true only then. If you do not know their name, ask for it first; once you do, call this at "
        "once. Nothing is scanned until you call it, and the robot itself asks them to turn their head. It takes "
        "about ten seconds. Never say a face is being scanned or is saved unless this tool has returned enrolled or "
        "already_enrolled. Only a numeric face signature is stored, never a photo."
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "The name the person asked to be called."},
            "consent": {
                "type": "boolean",
                "description": "True only if the person explicitly agreed to be remembered.",
            },
        },
        "required": ["name", "consent"],
    }

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> dict[str, Any]:
        """Enroll the visible person under the given name."""
        if deps.identity is None:
            return {"error": "People memory is not available on this robot"}
        if not deps.camera_enabled:
            return {"error": "Camera is disabled"}

        name = kwargs.get("name")
        if not isinstance(name, str) or not name.strip():
            return {"error": "name must be a non-empty string"}
        if kwargs.get("consent") is not True:
            return {"error": "the person has not consented; ask them first"}

        identity = deps.identity
        try:
            namesakes = {known.id for known in identity.store.find_by_name(name.strip())}
            if namesakes:
                for visible in await asyncio.to_thread(identity.people_here):
                    if visible.id in namesakes:
                        return {"already_enrolled": visible.name}
                return {"error": f'another face is already saved as "{name.strip()}"; ask for a different name to use'}
            person = await asyncio.to_thread(lambda: identity.enroll(name, consent=True, voice=False))
            if greet_people_enabled():
                identity.start()  # not running until somebody is enrolled
            if deps.refresh_instructions is not None:
                deps.refresh_instructions()
        except Exception as exc:
            logger.warning("enroll_person failed: %s", exc)
            return {"error": f"enrollment failed: {type(exc).__name__}: {exc}"}

        logger.info("Tool call: enroll_person name=%s", person.name)
        return {"enrolled": person.name}
