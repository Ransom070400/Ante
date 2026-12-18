"""Tests for the optional cheta-backed people memory."""

from types import SimpleNamespace
from pathlib import Path
from datetime import datetime
from unittest.mock import MagicMock

import pytest
from cheta.storage import Store
from cheta.liveness import CHALLENGE
from cryptography.fernet import Fernet

from ante.people import (
    HEAD_TURN_REQUEST,
    PersonGreeter,
    KeywordEmbedder,
    find_person,
    create_identity,
    forget_completely,
)
from ante.errands import ErrandStore


def _identity_with(*people: SimpleNamespace) -> MagicMock:
    identity = MagicMock()
    identity.store.find_by_name.return_value = list(people)
    return identity


def test_find_person_returns_the_single_match() -> None:
    """One enrolled person with that name is returned."""
    alice = SimpleNamespace(id="p1", name="Alice")
    assert find_person(_identity_with(alice), " Alice ") is alice


@pytest.mark.parametrize("matches", [(), (SimpleNamespace(id="p1"), SimpleNamespace(id="p2"))])
def test_find_person_rejects_missing_or_ambiguous_names(matches: tuple[SimpleNamespace, ...]) -> None:
    """No match and several matches both raise, so a tool never acts on the wrong person."""
    with pytest.raises(LookupError):
        find_person(_identity_with(*matches), "Sam")


def _greeter(now: list[float], offers_dir: Path) -> tuple[PersonGreeter, MagicMock, MagicMock, MagicMock]:
    identity = MagicMock()
    identity.store.list_memories.return_value = []
    say = MagicMock(return_value=True)
    note = MagicMock(return_value=True)
    greeter = PersonGreeter(
        identity, say, note, offers_dir, ErrandStore(offers_dir / "errands.json"), absence_s=30.0, clock=lambda: now[0]
    )
    return greeter, identity, say, note


def test_greeter_greets_by_name_without_sharing_memories(tmp_path: Path) -> None:
    """A photo can trigger an arrival, so the greeting holds the name and nothing remembered."""
    greeter, identity, say, _ = _greeter([0.0], tmp_path)

    greeter.on_arrived(SimpleNamespace(id="p1", name="Alice"))

    identity.on_person_arrived.assert_called_once_with(greeter.on_arrived)
    identity.on_person_left.assert_called_once_with(greeter.on_left)
    assert "Alice" in say.call_args.args[0]
    identity.recall.assert_not_called()


def test_greeter_greets_again_only_after_a_real_absence(tmp_path: Path) -> None:
    """Looking away briefly is not a new arrival; coming back later is."""
    now = [0.0]
    greeter, _, say, _ = _greeter(now, tmp_path)
    alice = SimpleNamespace(id="p1", name="Alice")
    greeter.on_arrived(alice)

    greeter.on_left(alice)
    now[0] = 10.0
    greeter.on_arrived(alice)
    assert say.call_count == 1

    greeter.on_left(alice)
    now[0] = 45.0
    greeter.on_arrived(alice)
    assert say.call_count == 2


def test_model_learns_who_is_here_even_when_the_robot_is_too_busy_to_greet(tmp_path: Path) -> None:
    """An arrival during a conversation reaches the model once, and again only after they are gone."""
    greeter, _, say, note = _greeter([0.0], tmp_path)
    say.return_value = False
    alice = SimpleNamespace(id="p1", name="Alice")

    greeter.on_arrived(alice)
    greeter.on_left(alice)
    greeter.on_arrived(alice)
    assert note.call_count == 1
    assert "Alice is now in front of you" in note.call_args.args[0]

    greeter.on_gone(alice)
    assert "Alice is no longer in view" in note.call_args.args[0]
    greeter.on_arrived(alice)
    assert note.call_count == 3


def test_several_people_are_named_together_and_leave_separately(tmp_path: Path) -> None:
    """The model hears about everyone present, and whoever stays keeps their name in use."""
    greeter, _, _, note = _greeter([0.0], tmp_path)
    alice, bob = SimpleNamespace(id="p1", name="Alice"), SimpleNamespace(id="p2", name="Bob")

    greeter.on_arrived(alice)
    greeter.on_arrived(bob)
    assert "Alice and Bob are in front of you together" in note.call_args.args[0]

    greeter.on_gone(alice)
    assert "Alice is no longer in view" in note.call_args.args[0]
    assert "Bob is now in front of you" in note.call_args.args[0]


def test_offer_to_remember_something_is_made_once_and_only_without_saved_facts(tmp_path: Path) -> None:
    """The offer survives restarts as already made, and someone with saved facts never gets it."""
    alice, bob = SimpleNamespace(id="p1", name="Alice"), SimpleNamespace(id="p2", name="Bob")
    for expected in (True, False):  # two runs of the app
        greeter, _, _, note = _greeter([0.0], tmp_path)
        greeter.on_arrived(alice)
        assert ("nothing saved about Alice" in note.call_args.args[0]) is expected

    greeter, identity, _, note = _greeter([0.0], tmp_path)
    identity.store.list_memories.return_value = [SimpleNamespace(text="Likes tea")]
    greeter.on_arrived(bob)
    assert "nothing saved" not in note.call_args.args[0]


def test_enrolment_asks_for_the_head_turn_out_loud(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The head-turn prompt is spoken, not only logged; progress messages stay in the log."""
    identity_class = MagicMock()
    monkeypatch.setattr("ante.people.Identity", identity_class)
    say = MagicMock(return_value=True)

    create_identity(MagicMock(), tmp_path, say)
    on_prompt = identity_class.call_args.kwargs["on_prompt"]
    on_prompt("Captured sample 1/5")
    say.assert_not_called()
    on_prompt(CHALLENGE)

    say.assert_called_once_with(HEAD_TURN_REQUEST)


def test_keyword_embedder_ranks_shared_words_first_then_newest(tmp_path: Path) -> None:
    """A fact sharing a word with the query comes first; unrelated facts follow, newest first."""
    store = Store(tmp_path, "ante", key=Fernet.generate_key())
    embedder = KeywordEmbedder()
    alice = store.add_person("Alice", consent=True)
    for fact in ("Is learning the cello", "Has a dog named Rex", "Works nights"):
        store.add_memory(alice.id, fact, embedder.embed_document(fact))

    found = store.search_memories(alice.id, embedder.embed_query("cello lessons"), 3)

    assert [memory.text for memory in found] == ["Is learning the cello", "Works nights", "Has a dog named Rex"]


ALICE = SimpleNamespace(id="p1", name="Alice")


def test_messages_are_passed_on_once_even_if_the_greeting_failed(tmp_path: Path) -> None:
    """A message waits for a good moment, reaches only its person, and is then gone."""
    greeter, _, say, _ = _greeter([0.0], tmp_path)
    errands = ErrandStore(tmp_path / "errands.json")
    errands.add("Dinner is ready", person_id="p1", name="Alice", sender="Bob")
    greeter.on_arrived(SimpleNamespace(id="p2", name="Carol"))
    assert "Dinner" not in say.call_args.args[0]

    say.return_value = False
    greeter.on_arrived(ALICE)
    assert len(errands.all()) == 1
    say.return_value = True
    greeter.pass_on()
    assert 'message from Bob: "Dinner is ready"' in say.call_args.args[0]

    say.reset_mock()
    greeter.pass_on()
    say.assert_not_called()


def test_quiet_hours_keep_the_robot_from_speaking_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nobody is greeted and messages wait, but the model still learns who is here."""
    monkeypatch.setattr("ante.people.in_quiet_hours", lambda: True)
    greeter, _, say, note = _greeter([0.0], tmp_path)
    errands = ErrandStore(tmp_path / "errands.json")
    errands.add("Dinner is ready", person_id="p1", name="Alice")

    greeter.on_arrived(ALICE)
    greeter.pass_on()

    say.assert_not_called()
    note.assert_called_once()
    assert len(errands.all()) == 1


def test_birthday_is_wished_once_that_day(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The wish survives a restart as already made, and comes back next year."""
    today = datetime(2026, 5, 12, 9)
    monkeypatch.setattr("ante.people.local_now", lambda: today)
    wishes = []
    for _ in range(2):  # two runs of the app
        greeter, identity, say, _ = _greeter([0.0], tmp_path)
        identity.store.list_memories.return_value = [SimpleNamespace(text="Birthday: 12 May")]
        greeter.on_arrived(ALICE)
        wishes.append("happy birthday" in say.call_args.args[0])
    assert wishes == [True, False]

    today = datetime(2027, 5, 12, 9)
    greeter.pass_on()
    assert "happy birthday" in say.call_args.args[0]


def test_forgetting_someone_leaves_nothing_about_them(tmp_path: Path) -> None:
    """Messages and markers go too, and other people's stay."""
    identity = MagicMock()
    errands = ErrandStore(tmp_path / "errands.json")
    errands.add("Hi", person_id="p1")
    errands.add("Stretch", due_at=1.0, name="alice")
    errands.add("Hello", person_id="p2")
    for marker in ("offered-p1", "wished-p1", "offered-p2"):
        (tmp_path / marker).touch()

    forget_completely(identity, ALICE, errands, tmp_path)

    identity.forget.assert_called_once_with(ALICE)
    assert [errand.person_id for errand in errands.all()] == ["p2"]
    assert [path.name for path in tmp_path.glob("*-p*")] == ["offered-p2"]
