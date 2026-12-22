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
ANALYSIS = '{"keywords": ["a"], "tags": ["x"], "llm_description": "d"}'
saved, embedded = [], []


def note(i, links=()):
    return {"id": i, "time": NOW, "text": f"nota {i}", "llm_description": "d",
            "keywords": ["k"], "tags": ["t"], "linked_facts": list(links)}


def save(values, updates):
    saved.append((values, updates))
    return 99


store = types.SimpleNamespace(
    nearest=lambda vector, k: [note(1, [3]), note(2, [1])],
    by_ids=lambda ids: [note(i) for i in ids],
    save=save,
)


async def fake_embed(text):
    embedded.append(text)
    return [float(len(embedded))]


def run(*replies):
    queue = list(replies)

    async def fake_complete(prompt):
        return queue.pop(0)

    with patch.object(memory, "complete", fake_complete):
        return asyncio.run(memory.remember(NOW, "texto nuevo"))


evolution = json.dumps({
    "links": [2, 2, 77],
    "tags": ["nueva"],
    "neighbors": [{"id": 1, "tags": ["z"]}, {"id": 77, "tags": ["inventada"]}],
})
import db

with patch.dict(sys.modules, {"db.memory": store}), patch.object(db, "memory", store, create=True), patch.object(
    memory, "embed", fake_embed
):
    assert run(f"```json\n{ANALYSIS}\n```", evolution) == 99
    values, updates = saved[-1]
    assert values["linked_facts"] == [2] and values["tags"] == ["nueva"]  # id inventado fuera
    assert list(updates) == [1] and updates[1]["tags"] == ["z"]
    assert "z" in embedded[-2] and updates[1]["embedding"] == [2.0]  # vecina re-vectorizada
    assert values["embedding"] == [3.0]

    assert run(ANALYSIS, "no sé") == 99  # evolución rota: la nota se guarda igual
    values, updates = saved[-1]
    assert values["linked_facts"] == [] and updates == {} and values["text"] == "texto nuevo"

    before = len(saved)
    try:
        run("no sé")
        raise AssertionError("debía fallar")
    except ValueError:
        assert len(saved) == before

    found = asyncio.run(memory.recall("pregunta"))
    assert [f.id for f in found] == [1, 2, 3]  # enlazada incluida, sin duplicados
    assert embedded[-1] == memory.QUERY_PREFIX + "pregunta"

print("ok")
