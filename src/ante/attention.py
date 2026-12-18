"""Decide whether something said near the robot was meant for it."""

import re
import time
from collections.abc import Callable


# "Reachy" comes back from transcription as Richie, Riachi, Reagi and so on.
ROBOT_NAME = re.compile(r"\br[iíe]+a?(?:tsch|t?(?:ch|sh|g))(?:y|i|ie|ey|ee)\b", re.IGNORECASE)
FOLLOW_UP_S = 15.0


class Attention:
    """Tracks whether the robot is in a conversation, so that background talk is left alone."""

    def __init__(self, is_faced: Callable[[], bool], clock: Callable[[], float] = time.monotonic) -> None:
        """Start unaddressed; ``is_faced`` tells whether someone known is alone with the robot, looking at it."""
        self._is_faced = is_faced
        self._clock = clock
        self._speaking_until = 0.0
        self._open_until = 0.0
        self._is_follow_up = False

    def speech_started(self) -> None:
        """Note whether the speech now starting follows on from the conversation."""
        self._is_follow_up = self._clock() < self._open_until

    def spoke(self, seconds: float) -> None:
        """Allow an answer, without the robot's name, once ``seconds`` more of its voice has played."""
        self._speaking_until = max(self._clock(), self._speaking_until) + seconds
        self._open_until = self._speaking_until + FOLLOW_UP_S

    def is_addressed(self, transcript: str) -> bool:
        """Return whether ``transcript`` was meant for the robot, and if so keep listening for more."""
        if not (ROBOT_NAME.search(transcript) or self._is_follow_up or self._is_faced()):
            return False
        self._open_until = max(self._open_until, self._clock() + FOLLOW_UP_S)
        return True
