"""Ejecutar: .venv/bin/python tests/facts_test.py"""

import asyncio
import json
import os
import sys
import types
from datetime import datetime, timezone
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agent import memory

NOW = datetime(2026, 12, 21, tzinfo=timezone.utc)
saved, embedded = [], []


def fact(text="texto nuevo"):
    return {"text": text, "keywords": ["a"], "tags": ["x"], "llm_description": "d"}


def extraction(*texts):
    return json.dumps({"facts": [fact(t) for t in texts]})


def note(i, links=()):
    return {"id": i, "time": NOW, "text": f"nota {i}", "llm_description": "d",
            "keywords": ["k"], "tags": ["t"], "linked_facts": list(links), "retired_at": None}


def save(values, updates, replaces):
    saved.append((values, updates, replaces))
    return 99


forgotten = []
store = types.SimpleNamespace(
    nearest=lambda vector, k, retired=False: [note(1, [3]), note(2, [1])],
    by_ids=lambda ids: [note(i) for i in ids],
    save=save,
    forget=lambda ids: forgotten.extend(ids) or len(ids),
)


async def fake_embed(text):
    embedded.append(text)
    return [float(len(embedded))]


def run(*replies):
    queue = list(replies)

    async def fake_complete(prompt):
        return queue.pop(0)

    with patch.object(memory, "complete", fake_complete):
        return asyncio.run(memory.remember(NOW, "Usuario: algo", "s1", 7))


def decide(operation, **extra):
    return json.dumps({"operation": operation, **extra})


import db

with patch.dict(sys.modules, {"db.memory": store}), patch.object(db, "memory", store, create=True), patch.object(
    memory, "embed", fake_embed
):
    # Sin hechos no se guarda nada.
    assert run('{"facts": []}') == [] and saved == []

    # ADD: ids inventados fuera y vecina re-vectorizada.
    add = decide("ADD", replaces=[1], links=[2, 2, 77], tags=["nueva"],
                 neighbors=[{"id": 1, "tags": ["z"]}, {"id": 77, "tags": ["inventada"]}])
    assert run(f"```json\n{extraction('texto nuevo')}\n```", add) == [99]
    values, updates, replaces = saved[-1]
    assert values["session_id"] == "s1" and values["time"] == NOW and values["message_id"] == 7
    assert values["linked_facts"] == [2] and values["tags"] == ["nueva"] and replaces == []
    assert list(updates) == [1] and updates[1]["tags"] == ["z"]
    assert "z" in embedded[-2] and updates[1]["embedding"] == [2.0]
    assert values["embedding"] == [3.0]

    # UPDATE: texto combinado, retira la anterior y hereda sus enlaces.
    run(extraction("detalle"), decide("UPDATE", replaces=[1, 77], text="combinado", links=[2]))
    values, _, replaces = saved[-1]
    assert values["text"] == "combinado" and replaces == [1] and values["linked_facts"] == [2, 3]

    # DELETE: conserva el texto nuevo y retira la contradicha.
    run(extraction("contrario"), decide("DELETE", replaces=[2], text="ignorado",
                                        neighbors=[{"id": 2, "tags": ["z"]}]))
    values, updates, replaces = saved[-1]
    assert values["text"] == "contrario" and replaces == [2] and updates == {}
    assert values["linked_facts"] == [1]

    # NOOP, también con dos hechos en el mismo intercambio.
    before = len(saved)
    assert run(extraction("uno", "dos"), decide("NOOP"), decide("ADD")) == [99]
    assert len(saved) == before + 1 and saved[-1][0]["text"] == "dos"

    # Decisión rota: se guarda como ADD.
    assert run(extraction("x"), "no sé") == [99]
    values, updates, replaces = saved[-1]
    assert values["linked_facts"] == [] and updates == {} and replaces == []

    before = len(saved)
    try:
        run("no sé")
        raise AssertionError("debía fallar")
    except ValueError:
        assert len(saved) == before

    found = asyncio.run(memory.recall("pregunta"))
    assert [f.id for f in found] == [1, 2, 3]  # enlazada incluida, sin duplicados
    assert embedded[-1] == memory.QUERY_PREFIX + "pregunta"

    calls = memory.forget_calls
    assert "error" in asyncio.run(memory.forget_memories([1])) and forgotten == []
    assert asyncio.run(memory.forget_memories([1], confirm=True)) == {"borradas": 1} and forgotten == [1]
    assert len(asyncio.run(memory.find_memories("tema"))["notas"]) == 2
    assert memory.forget_calls == calls + 3

# get_conversation: solo el mensaje de cada hecho, con sus versiones anteriores.
mensajes = {
    i: {"id": i, "session_id": "s1", "time": NOW, "user_text": f"u{i}", "reply": "r" * (4000 if i == 2 else 1)}
    for i in range(1, 4)
}
pedidos = []


def messages_around(ids, context):
    pedidos.append((ids, context))
    return [mensajes[i] for i in sorted(ids)]


store.lineage = lambda ids: [{"id": i, "message_id": m} for i, m in [(1, 1), (2, 2), (3, 2), (4, None)]]
store.messages_around = messages_around

with patch.dict(sys.modules, {"db.memory": store}), patch.object(db, "memory", store, create=True):
    out = asyncio.run(memory.get_conversation([3], context=9))
    assert pedidos == [([1, 2], 5)] and out["sin_conversacion"] == [4]
    assert [(m["user"], m["hechos"]) for m in out["mensajes"]] == [("u1", [1]), ("u2", [2, 3])]
    assert out["mensajes"][1]["ulu"].endswith("[…cortado]")

print("ok")
