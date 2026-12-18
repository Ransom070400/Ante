"""Tests for the methods behind the People page and the everyday controls."""

import asyncio
from typing import Any
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from cheta import Identity
from cheta.storage import Store
from cryptography.fernet import Fernet

from reachy_mini.io.jsonrpc import JsonRpcError
from reachy_mini.apps.jsonrpc_server import JsonRpcServer
from ante.memory import add_memory_fact
from ante.people import KeywordEmbedder
from ante.people_routes import register_people_methods
from ante.controls_routes import register_controls_methods
from ante.tools.core_tools import ToolDependencies


@pytest.fixture
def deps(tmp_path: Path) -> ToolDependencies:
    """Return dependencies with two enrolled people in a real store."""
    store = Store(tmp_path / "people", "ante", key=Fernet.generate_key())
    identity = Identity("ante", store=store, text_embedder=KeywordEmbedder())
    for name in ("Ransom", "Dave"):
        store.add_person(name, consent=True)
    return ToolDependencies(
        reachy_mini=MagicMock(),
        movement_manager=MagicMock(),
        instance_path=tmp_path,
        identity=identity,
        refresh_instructions=MagicMock(return_value=True),
    )


def test_people_page_can_correct_and_delete_everything(deps: ToolDependencies) -> None:
    """Each change returns the new state, and the model is told when names or notes change."""
    rpc = JsonRpcServer()
    register_people_methods(rpc, deps)
    call = lambda method, **params: rpc._methods[method](params)  # noqa: E731
    add_memory_fact(deps.instance_path, "The user's name is Ransom.")
    ransom, dave = call("people.list")["people"]

    fact = call("people.save_fact", person_id=dave["id"], text="Likes tea")["people"][1]["facts"][0]
    changed = call("people.save_fact", person_id=dave["id"], text="Likes coffee", fact_id=fact["id"])
    assert [f["text"] for f in changed["people"][1]["facts"]] == ["Likes coffee"]
    with pytest.raises(JsonRpcError):  # a fact of somebody else
        call("people.delete_fact", person_id=ransom["id"], fact_id=changed["people"][1]["facts"][0]["id"])
    deps.refresh_instructions.assert_not_called()

    with pytest.raises(JsonRpcError):
        call("people.rename", person_id=dave["id"], name="ransom")
    assert call("people.rename", person_id=dave["id"], name="David")["people"][1]["name"] == "David"
    assert len(call("people.forget", person_id=dave["id"])["people"]) == 1

    note = call("people.list")["notes"][0]
    assert call("notes.save", note_id=note["id"], text="The lab is cold.")["notes"][0]["text"] == "The lab is cold."
    assert call("notes.delete", note_id=note["id"])["notes"] == []
    assert deps.refresh_instructions.call_count == 4


def test_people_page_works_without_a_camera(tmp_path: Path) -> None:
    """Notes can still be corrected when people memory is unavailable."""
    rpc = JsonRpcServer()
    register_people_methods(rpc, ToolDependencies(MagicMock(), MagicMock(), instance_path=tmp_path))
    assert rpc._methods["people.list"]({}) == {"available": False, "people": [], "notes": [], "errands": []}


def test_controls_are_checked_before_anything_is_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    """One bad value saves nothing, and the volume is only set when asked."""
    volume = MagicMock(return_value=80)
    monkeypatch.setattr("ante.controls_routes._volume", volume)
    saved: dict[str, str] = {}

    def persist(values: dict[str, str]) -> None:
        saved.update(values)
        for name, value in values.items():
            monkeypatch.setenv(name, value)

    rpc, robot = JsonRpcServer(), MagicMock()
    register_controls_methods(rpc, robot, persist)

    def save(**params: Any) -> dict[str, Any]:
        result: dict[str, Any] = asyncio.run(rpc._methods["controls.set"](params))
        return result

    for bad in ({"quiet_hours": "late"}, {"timezone": "Mars/Base"}, {"sleep_after_minutes": -1}):
        with pytest.raises(JsonRpcError):
            save(**{"sleep_after_minutes": 5, **bad})
    assert saved == {}

    state = save(sleep_after_minutes=20, quiet_hours="22:00-07:00", timezone="Africa/Lagos")
    assert state == {
        "volume": 80,
        "sleep_after_minutes": 20,
        "quiet_hours": "22:00-07:00",
        "timezone": "Africa/Lagos",
    }
    volume.assert_called_once_with(robot)
    assert save(quiet_hours="off")["quiet_hours"] is None
