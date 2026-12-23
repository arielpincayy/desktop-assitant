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

# Citas: el LLM solo elige números; el texto sale cortado del mensaje guardado.
original = "Uso 1,5 kg de harina.  Reposo: 41 min!\n\n¿Y el *horno*? A 220 °C."
mensajes = {1: {"id": 1, "time": NOW, "user_text": original, "reply": "Vale."}}
store.lineage = lambda ids: [{"id": 1, "message_id": 1}, {"id": 2, "message_id": None}]
store.messages_around = lambda ids, context: [mensajes[i] for i in ids]


def cita(*replies):
    memory.quotes.clear()
    queue = list(replies)

    async def fake_complete(prompt):
        return queue.pop(0)

    with patch.dict(sys.modules, {"db.memory": store}), patch.object(db, "memory", store, create=True), patch.object(
        memory, "complete", fake_complete
    ):
        return asyncio.run(memory.get_conversation([1], "la receta"))


pick = lambda **kw: {"mensaje": 1, "autor": "usuario", **kw}
out = cita(json.dumps({"fragmentos": [
    pick(desde=2, hasta=3), pick(desde=4, hasta=4), pick(desde=3, hasta=99), pick(mensaje=7, desde=1, hasta=1),
]}))
textos = [x["texto"] for x in out["fragmentos"]]
assert textos == ["Reposo: 41 min!\n\n¿Y el *horno*?", "A 220 °C."] and all(t in original for t in textos)
assert [x["marca"] for x in out["fragmentos"]] == ["[[cita1]]", "[[cita2]]"] and out["sin_conversacion"] == [2]

# Marca puesta, marca omitida (al final), marca repetida e inventada (fuera).
final = memory.insert_quotes("Mira:\n[[cita1]]\nfin [[cita1]][[cita9]]")
assert final.index("Mira:") < final.index("> Reposo: 41 min!") < final.index("fin") < final.index("> A 220 °C.")
assert "> ¿Y el *horno*?" in final and "> **Tú · " in final and "[[cita" not in final and final.count("41 min") == 1

assert cita('{"fragmentos": []}')["fragmentos"] == [] and memory.insert_quotes("sin citas\n\n\n\nok") == "sin citas\n\n\n\nok"
assert [x["texto"] for x in cita("no sé")["fragmentos"]] == [original, "Vale."]  # sin selector: completos

print("ok")
