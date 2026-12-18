"""JSON-RPC methods behind the People page: who and what is remembered, and what is waiting to be said."""

import math
import time
from typing import Any

from cheta import Person, Identity
from cheta.memory import Memory

from reachy_mini.io.jsonrpc import JsonRpcError
from reachy_mini.apps.jsonrpc_server import JsonRpcServer
from ante.memory import (
    add_memory_fact,
    list_memory_facts,
    replace_memory_fact,
    memory_path_for_instance,
)
from ante.people import PEOPLE_DIRNAME, forget_completely
from ante.errands import spoken_time, errands_for_instance
from ante.tools.core_tools import ToolDependencies


def _text(params: dict[str, Any], name: str) -> str:
    text = str(params.get(name) or "").strip()
    if not text:
        raise JsonRpcError(f"{name} is required", reason="empty_text", code=-32602)
    return text


def _find_fact(identity: Identity, person: Person, fact_id: object) -> Memory:
    fact = next((fact for fact in identity.store.list_memories(person.id) if fact.id == fact_id), None)
    if fact is None:
        raise JsonRpcError("unknown fact", reason="unknown_fact", code=-32602)
    return fact


def register_people_methods(rpc: JsonRpcServer, deps: ToolDependencies) -> None:
    """Register the methods. ``deps`` is read on every call, because the identity is created later."""

    def find(params: dict[str, Any]) -> tuple[Identity, Person]:
        person = deps.identity.store.get_person(str(params.get("person_id"))) if deps.identity is not None else None
        if deps.identity is None or person is None:
            raise JsonRpcError("unknown person", reason="unknown_person", code=-32602)
        return deps.identity, person

    def people() -> dict[str, Any]:
        store = deps.identity.store if deps.identity is not None else None
        if store is not None:
            store.purge_expired()
        return {
            "available": store is not None,
            "people": [
                {
                    "id": person.id,
                    "name": person.name,
                    "facts": [{"id": fact.id, "text": fact.text} for fact in store.list_memories(person.id)],
                }
                for person in store.list_people()
            ]
            if store is not None
            else [],
            "notes": [{"id": fact.id, "text": fact.text} for fact in list_memory_facts(deps.instance_path)],
            "errands": [
                {
                    "id": errand.id,
                    "text": errand.text,
                    "name": errand.name,
                    "due": None if errand.due_at is None else spoken_time(errand.due_at),
                }
                for errand in errands_for_instance(deps.instance_path).all()
            ],
        }

    def changed() -> dict[str, Any]:
        if deps.refresh_instructions is not None:
            deps.refresh_instructions()
        return people()

    def rename(params: dict[str, Any]) -> dict[str, Any]:
        identity, person = find(params)
        name = _text(params, "name")
        if any(other.id != person.id for other in identity.store.find_by_name(name)):
            raise JsonRpcError("name already used", reason="name_taken", code=-32602)
        identity.store.rename_person(person.id, name)
        return changed()

    def forget(params: dict[str, Any]) -> dict[str, Any]:
        identity, person = find(params)
        forget_completely(
            identity,
            person,
            errands_for_instance(deps.instance_path),
            memory_path_for_instance(deps.instance_path).parent / PEOPLE_DIRNAME,
        )
        return changed()

    def save_fact(params: dict[str, Any]) -> dict[str, Any]:
        identity, person = find(params)
        text = _text(params, "text")
        old = _find_fact(identity, person, params["fact_id"]) if params.get("fact_id") is not None else None
        days = None if old is None or old.expires_at is None else math.ceil((old.expires_at - time.time()) / 86400)
        identity.remember(person, text, days)
        if old is not None:
            identity.store.delete_memory(old.id)
        return people()

    def delete_fact(params: dict[str, Any]) -> dict[str, Any]:
        identity, person = find(params)
        identity.store.delete_memory(_find_fact(identity, person, params.get("fact_id")).id)
        return people()

    def save_note(params: dict[str, Any]) -> dict[str, Any]:
        text = _text(params, "text")
        if params.get("note_id") is None:
            add_memory_fact(deps.instance_path, text)
        else:
            replace_memory_fact(deps.instance_path, str(params["note_id"]), text)
        return changed()

    def delete_note(params: dict[str, Any]) -> dict[str, Any]:
        replace_memory_fact(deps.instance_path, str(params.get("note_id")), "")
        return changed()

    def delete_errand(params: dict[str, Any]) -> dict[str, Any]:
        errands_for_instance(deps.instance_path).remove(str(params.get("errand_id")))
        return people()

    rpc.register("people.list", lambda _params: people())
    rpc.register("people.rename", rename)
    rpc.register("people.forget", forget)
    rpc.register("people.save_fact", save_fact)
    rpc.register("people.delete_fact", delete_fact)
    rpc.register("notes.save", save_note)
    rpc.register("notes.delete", delete_note)
    rpc.register("errands.delete", delete_errand)
