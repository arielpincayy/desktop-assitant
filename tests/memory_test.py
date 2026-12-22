"""Ejecutar: .venv/bin/python tests/memory_test.py"""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agent import conversation as conv
from agent.memory import Fact

recuerdo = Fact(id=1, time="2026-12-01T10:00:00-05:00", text="le gusta el té", llm_description="gustos", keywords=[], tags=[])
guardados, preguntas = [], []


async def fake_recall(query):
    return [recuerdo]


async def fake_remember(time, text, session_id, recent):
    guardados.append((text, recent, time, session_id))
    return [2]


class FakeAgent:
    async def initialize(self, session_id=None, user_id=None):
        return "runner"


async def fake_ask(text, runner, session_id=None, user_id=None):
    preguntas.append(text)
    if "olvida" in text:
        conv.memory.forget_calls += 1
    return f"re: {text.split('Mensaje del usuario:')[-1].strip()}"


tmp = tempfile.mkdtemp(prefix="ulu-mem-")
with patch.dict(os.environ, {"MEMORY_DIR": tmp}), patch.object(
    conv, "create_ulu_agent", FakeAgent
), patch.object(conv.Agent, "ask", fake_ask), patch.object(
    conv.memory, "recall", fake_recall
), patch.object(conv.memory, "remember", fake_remember):
    sessions = Path(tmp) / "sessions"
    c = conv.Conversation("desktop")
    asyncio.run(c.start())
    primero = c.path
    assert not sessions.exists() or not any(sessions.glob("*.json"))  # vacía: sin .json

    assert asyncio.run(c.ask("hola")) == "re: hola"
    assert asyncio.run(c.ask("¿qué tal?")) == "re: ¿qué tal?"
    crudo = primero.read_text(encoding="utf-8")
    log = json.loads(crudo)
    assert log["source"] == "desktop" and log["session_id"] == c.session_id and log["started"]
    assert [(m["user"], m["ulu"]) for m in log["messages"]] == [("hola", "re: hola"), ("¿qué tal?", "re: ¿qué tal?")]
    assert all(m["time"] for m in log["messages"]) and "¿qué" in crudo  # sin escapar

    # El recuerdo entra una vez por sesión, no va al .json y el intercambio se guarda.
    assert "#1 [" in preguntas[0] and "le gusta el té" in preguntas[0] and preguntas[1] == "¿qué tal?"
    assert "le gusta el té" not in crudo

    async def ask_and_wait(text):
        reply = await c.ask(text)
        await c._remembering
        return reply

    assert asyncio.run(ask_and_wait("guarda")) == "re: guarda"
    texto, recientes, hora, sesion = guardados[-1]
    ultimo = json.loads(primero.read_text(encoding="utf-8"))["messages"][-1]
    assert sesion == c.session_id and hora.isoformat() == ultimo["time"] and ultimo["user"] == "guarda"
    assert texto == "Usuario: guarda\nULU: re: guarda" and 2 in c._seen
    assert recientes[-1] == "Usuario: ¿qué tal?\nULU: re: ¿qué tal?"

    # Un turno de olvido no se memoriza y borra el contexto reciente.
    antes = len(guardados)
    assert asyncio.run(ask_and_wait("olvida el té")) == "re: olvida el té"
    assert len(guardados) == antes and c._recent == []

    async def boom(*_):
        raise RuntimeError("sin base")

    with patch.object(conv.memory, "recall", boom), patch.object(conv.memory, "remember", boom):
        assert asyncio.run(ask_and_wait("sin memoria")) == "re: sin memoria"
    assert preguntas[-1] == "sin memoria"

    asyncio.run(c.new_session())
    assert c.path != primero
    asyncio.run(c.ask("otra"))
    assert [m["user"] for m in json.loads(c.path.read_text(encoding="utf-8"))["messages"]] == ["otra"]
    assert "otra" not in primero.read_text(encoding="utf-8") and not list(sessions.glob("*.tmp"))

    # Si no se puede escribir, la respuesta se entrega igual.
    c.path = Path("/proc/no/puede/escribirse.json")
    assert asyncio.run(c.ask("x")) == "re: x"

print("ok")
