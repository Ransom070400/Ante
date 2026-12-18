"""Resolve active profile prompts and voice settings."""

import logging
from pathlib import Path
from collections.abc import Sequence

from ante.config import config, get_default_voice, get_language_name
from ante.memory import format_memory_for_prompt
from ante.profile_store import (
    DEFAULT_PROFILE_NAME,
    ProfileDefinition,
    ProfileFormatError,
    read_profile,
    read_packaged_default_profile,
)


logger = logging.getLogger(__name__)

DEFAULT_GREETING_PROMPT = (
    "Start the conversation now with a brief, spontaneous greeting in character. "
    "Keep it to one sentence, invite the user in naturally, and vary the wording each time. Do not call a tool."
)


def _language_rule() -> str:
    language = get_language_name()
    return (
        f"## LANGUAGE\nSpeak {language} by default, whatever is said about languages above, and switch only if "
        f"explicitly told. Speech that reaches you in another language is usually misheard {language}, so still "
        f"answer in {language}."
    )


def _active_profile() -> ProfileDefinition:
    return read_profile(config.REACHY_MINI_CUSTOM_PROFILE)


def _known_people_rule(names: Sequence[str]) -> str:
    return (
        f"## PEOPLE YOU KNOW\nYou have saved the faces of {', '.join(names)}. If someone asks whether you know one of "
        "them, say yes, and whether you can see them now. Never tell anyone what you remember about somebody else, "
        "and do not assume that whoever is speaking is one of them."
    )


def get_session_instructions(instance_path: str | Path | None = None, known_people: Sequence[str] = ()) -> str:
    """Return instructions for the active profile with memory context and the names of enrolled people."""
    selected_profile = config.REACHY_MINI_CUSTOM_PROFILE
    profile_name = selected_profile or DEFAULT_PROFILE_NAME
    try:
        profile = _active_profile()
        instructions = profile.instructions.strip()
    except (FileNotFoundError, ProfileFormatError) as exc:
        logger.warning("Failed to load profile %r: %s", profile_name, exc)
        instructions = ""

    if not instructions and selected_profile and selected_profile != DEFAULT_PROFILE_NAME:
        logger.warning("Using bundled default instructions because profile %r is incomplete", selected_profile)
        try:
            instructions = read_packaged_default_profile().instructions.strip()
        except (FileNotFoundError, ProfileFormatError) as exc:
            raise RuntimeError("Default profile has no usable instructions") from exc
    if not instructions:
        raise RuntimeError("Default profile has no usable instructions")

    instructions = f"{instructions}\n\n{_language_rule()}"
    if known_people:
        instructions = f"{instructions}\n\n{_known_people_rule(known_people)}"
    memory_prompt = format_memory_for_prompt(instance_path)
    if memory_prompt:
        return f"{memory_prompt}\n\n{instructions}"
    return instructions


def get_session_voice(default: str | None = None) -> str:
    """Return the active profile voice or the backend default."""
    fallback = get_default_voice() if default is None else default
    try:
        return _active_profile().voice or fallback
    except (FileNotFoundError, ProfileFormatError) as exc:
        logger.warning("Failed to load the active profile voice: %s", exc)
        return fallback


def get_session_greeting_prompt() -> str:
    """Return the active profile greeting prompt or the app default."""
    try:
        return _active_profile().greeting or DEFAULT_GREETING_PROMPT
    except (FileNotFoundError, ProfileFormatError) as exc:
        logger.warning("Failed to load the active profile greeting: %s", exc)
        return DEFAULT_GREETING_PROMPT
