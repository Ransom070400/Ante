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
from ante.config import local_now, in_quiet_hours
from ante.memory import memory_path_for_instance
from ante.errands import Errand, ErrandStore, is_birthday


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


def forget_completely(identity: Identity, person: Person, errands: ErrandStore, people_dir: Path) -> None:
    """Delete ``person`` with everything remembered about them and every message and reminder for them."""
    identity.forget(person)
    name = person.name.lower()
    errands.remove(
        *(e.id for e in errands.all() if e.person_id == person.id or (e.name or "").strip().lower() == name)
    )
    for marker in people_dir.glob(f"*-{person.id}"):
        marker.unlink()


class PersonGreeter:
    """Has the robot greet enrolled people by name when they walk up, and know who it is talking to."""

    def __init__(
        self,
        identity: Identity,
        say: Callable[[str], bool],
        note: Callable[[str], bool],
        people_dir: Path,
        errands: ErrandStore,
        absence_s: float = GREET_AFTER_ABSENCE_S,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Register for arrivals.

        ``say`` speaks and ``note`` informs the model silently; both return False when they could not.
        ``people_dir`` records who was offered to have something remembered and who was wished a happy birthday.
        """
        self._identity = identity
        self._say = say
        self._note = note
        self._people_dir = people_dir
        self._errands = errands
        self._absence_s = absence_s
        self._clock = clock
        self._last_left: dict[str, float] = {}
        self._present: dict[str, Person] = {}
        self._gone_timers: dict[str, threading.Timer] = {}
        identity.on_person_arrived(self.on_arrived)
        identity.on_person_left(self.on_left)

    def on_left(self, person: Person) -> None:
        """Note when ``person`` went out of view, and have the model forget them unless they soon return."""
        self._last_left[person.id] = self._clock()
        timer = threading.Timer(self._absence_s, self.on_gone, [person])
        timer.daemon = True
        self._gone_timers[person.id] = timer
        timer.start()

    def on_gone(self, person: Person) -> None:
        """Tell the model that ``person`` has left, so it does not use their name for someone else."""
        if self._present.pop(person.id, None) is not None:
            self._tell(
                f"{person.name} is no longer in view. {self._describe_present()}"
                f"Do not assume whoever speaks next is {person.name}."
            )

    def on_arrived(self, person: Person) -> None:
        """Tell the model ``person`` is here and greet them, unless they were only briefly out of view.

        When a conversation is under way the greeting is skipped and their name comes up in the next reply.
        Nothing remembered about them is mentioned: a photo can trigger this.
        """
        if timer := self._gone_timers.pop(person.id, None):
            timer.cancel()
        if person.id not in self._present:
            self._present[person.id] = person
            self._tell(self._describe_present() + self._offer_to_remember(person))
            logger.info("Recognised %s", person.name)

        left_at = self._last_left.get(person.id)
        if left_at is not None and self._clock() - left_at < self._absence_s:
            return
        if self._speak_to(person, f"{person.name} has just walked up. Greet them by name in one short sentence."):
            logger.info("Greeted %s", person.name)

    def anyone_present(self) -> bool:
        """Return whether someone enrolled is in view."""
        return bool(self._present)

    def pass_on(self) -> None:
        """Say what is still waiting for the people in view, for when they could not be greeted with it."""
        for person in list(self._present.values()):
            if self._messages(person) or self._is_unwished_birthday(person):
                self._speak_to(person, f"You have something to say to {person.name}. Address them by name.")

    def _speak_to(self, person: Person, opening: str) -> bool:
        """Say ``opening`` with any messages and birthday wishes, unless it is quiet hours or a bad moment."""
        if in_quiet_hours():
            return False
        messages = self._messages(person)
        birthday = self._is_unwished_birthday(person)
        parts = [opening]
        if birthday:
            parts.append("It is their birthday today: wish them a happy birthday.")
        for message in messages:
            parts.append(f'Pass on this message from {message.sender or "someone"}: "{message.text}".')
        if not self._say(" ".join([*parts, "Do not call a tool."])):
            return False
        if messages:
            self._errands.remove(*(message.id for message in messages))
            logger.info("Passed on %d message(s)", len(messages))
        if birthday:
            self._wish_marker(person).write_text(local_now().date().isoformat(), encoding="utf-8")
        return True

    def _messages(self, person: Person) -> list[Errand]:
        return [errand for errand in self._errands.all() if errand.person_id == person.id]

    def _wish_marker(self, person: Person) -> Path:
        return self._people_dir / f"wished-{person.id}"

    def _is_unwished_birthday(self, person: Person) -> bool:
        now = local_now()
        if not any(is_birthday(fact.text, now) for fact in self._identity.store.list_memories(person.id)):
            return False
        marker = self._wish_marker(person)
        return not marker.exists() or marker.read_text(encoding="utf-8") != now.date().isoformat()

    def _tell(self, text: str) -> None:
        if not self._note(f"[Camera note, not spoken by anyone. Do not reply to this note. {text.strip()}]"):
            logger.warning("Could not tell the model who is here")

    def _describe_present(self) -> str:
        names = [person.name for person in self._present.values()]
        if not names:
            return ""
        if len(names) == 1:
            return (
                f"{names[0]} is now in front of you, recognised with certainty. Address {names[0]} by name in your "
                "next reply, then now and then where it feels natural. "
            )
        everyone = f"{', '.join(names[:-1])} and {names[-1]}"
        return (
            f"{everyone} are in front of you together, recognised with certainty. You cannot tell which of them is "
            "speaking, so greet them together and do not call the speaker by one name unless they say who they are. "
        )

    def _offer_to_remember(self, person: Person) -> str:
        """Ask once per person, ever, and only if nothing is saved about them."""
        offered = self._people_dir / f"offered-{person.id}"
        if offered.exists() or self._identity.store.list_memories(person.id):
            return ""
        offered.touch()
        return (
            f"You have nothing saved about {person.name}. Once, at a relaxed moment in the conversation, offer to "
            "remember something about them, such as their birthday or favourite music, and save it only if they tell you. "
        )
