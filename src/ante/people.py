"""Optional face-based memory of people, backed by cheta."""

import re
import time
import zlib
import logging
import threading
from pathlib import Path
from collections.abc import Callable

import numpy as np
from cheta import Person, Identity
from cheta.memory import DIM
from numpy.typing import NDArray
from cheta.liveness import CHALLENGE

from reachy_mini import ReachyMini
from ante.memory import memory_path_for_instance


logger = logging.getLogger(__name__)

PEOPLE_DIRNAME = "people"
GREET_AFTER_ABSENCE_S = 30.0  # looking away for a moment is not leaving
LOOK_INTERVAL_S = 1.5  # a look costs the robot about 0.4 s of CPU
HEAD_TURN_REQUEST = (
    "In one short sentence, ask the person to look at you and slowly turn their head left, then right. "
    "Do not call a tool."
)


class KeywordEmbedder:
    """Match memories to a query by shared words, sparing the robot cheta's 133 MB language model."""

    def embed_document(self, text: str) -> NDArray[np.float32]:
        """Return a normalised vector counting the words of ``text``."""
        vector = np.zeros(DIM, dtype=np.float32)
        for word in re.findall(r"\w+", text.lower()):
            vector[zlib.crc32(word.encode()) % DIM] += 1.0  # hash() is salted per process
        norm = np.linalg.norm(vector)
        return vector / norm if norm else vector

    def embed_query(self, text: str) -> NDArray[np.float32]:
        """Return the vector of ``text``, comparable with stored documents."""
        return self.embed_document(text)


def create_identity(
    robot: ReachyMini, instance_path: str | Path | None = None, say: Callable[[str], bool] | None = None
) -> Identity:
    """Return a cheta Identity on the robot's camera.

    Voice is left to the conversation loop, which owns the microphone, so people are recognised by face only.
    Recognising someone needs no head turn; enrolling them does, and ``say`` is used to ask for it out loud.
    """

    def on_prompt(prompt: str) -> None:
        logger.info(prompt)
        if prompt == CHALLENGE and say is not None:
            say(HEAD_TURN_REQUEST)

    data_dir = memory_path_for_instance(instance_path).parent / PEOPLE_DIRNAME
    return Identity(
        app="ante",
        camera="reachy",
        data_dir=data_dir,
        robot=robot,
        on_prompt=on_prompt,
        recognize_liveness=False,
        interval_s=LOOK_INTERVAL_S,
        text_embedder=KeywordEmbedder(),
    )


def find_person(identity: Identity, name: str) -> Person:
    """Return the one enrolled person called ``name``; raise LookupError if none or several match."""
    matches = identity.store.find_by_name(name.strip())
    if not matches:
        raise LookupError(f'nobody called "{name}" is enrolled')
    if len(matches) > 1:
        raise LookupError(f'more than one person is called "{name}"; ask which one is meant')
    return matches[0]


class PersonGreeter:
    """Has the robot greet enrolled people by name when they walk up, and know who it is talking to."""

    def __init__(
        self,
        identity: Identity,
        say: Callable[[str], bool],
        note: Callable[[str], bool],
        absence_s: float = GREET_AFTER_ABSENCE_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Register for arrivals.

        ``say`` speaks and ``note`` informs the model silently; both return False when they could not.
        """
        self._identity = identity
        self._say = say
        self._note = note
        self._absence_s = absence_s
        self._clock = clock
        self._last_left: dict[str, float] = {}
        self._noted_id: str | None = None
        self._gone_timer: threading.Timer | None = None
        identity.on_person_arrived(self.on_arrived)
        identity.on_person_left(self.on_left)

    def on_left(self, person: Person) -> None:
        """Note when ``person`` went out of view, and have the model forget them unless they soon return."""
        self._last_left[person.id] = self._clock()
        self._gone_timer = threading.Timer(self._absence_s, self.on_gone, [person])
        self._gone_timer.daemon = True
        self._gone_timer.start()

    def on_gone(self, person: Person) -> None:
        """Tell the model that ``person`` has left, so it does not use their name for someone else."""
        if self._noted_id == person.id and self._note(
            f"[Camera note, not spoken by anyone: {person.name} is no longer in view. Do not reply to this note. "
            f"Do not assume whoever speaks next is {person.name}.]"
        ):
            self._noted_id = None

    def on_arrived(self, person: Person) -> None:
        """Tell the model ``person`` is here and greet them, unless they were only briefly out of view.

        When a conversation is under way the greeting is skipped and their name comes up in the next reply.
        Nothing remembered about them is mentioned: a photo can trigger this.
        """
        if self._gone_timer is not None:
            self._gone_timer.cancel()
        if self._noted_id != person.id and self._note(
            f"[Camera note, not spoken by anyone: {person.name} is now in front of you, recognised with certainty. "
            f"Do not reply to this note. Address {person.name} by name in your next reply, then now and then where "
            "it feels natural.]"
        ):
            self._noted_id = person.id
            logger.info("Recognised %s", person.name)
        left_at = self._last_left.get(person.id)
        if left_at is not None and self._clock() - left_at < self._absence_s:
            return
        if self._say(
            f"{person.name} has just walked up. Greet them by name in one short sentence. Do not call a tool."
        ):
            logger.info("Greeted %s", person.name)
