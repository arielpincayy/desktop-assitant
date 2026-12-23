"""Ejecutar: .venv/bin/python tests/memory_test.py"""

import asyncio
import json
import os
import sys
import tempfile
import types
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import db
from agent import conversation as conv
from agent.memory import Fact

recuerdo = Fact(id=1, time="2026-12-01T10:00:00-05:00", text="le gusta el té", llm_description="gustos", keywords=[], tags=[])
guardados, preguntas = [], []


async def fake_recall(query):
    return [recuerdo]


async def fake_remember(time, text, session_id, message_id, recent):
    guardados.append((text, recent, time, session_id, message_id))
    return [2]


imagenes = []


class FakeAgent:
    async def initialize(self, session_id=None, user_id=None):
        return "runner"


async def fake_ask(text, runner, session_id=None, user_id=None, image=None):
    preguntas.append(text)
    imagenes.append(image)
    if "cítame" in text:
        conv.memory.quotes.append("> texto antiguo")
        return "aquí: [[cita1]]"
    if "olvida" in text:
        conv.memory.forget_calls += 1
    return f"re: {text.split('Mensaje del usuario:')[-1].strip()}"


filas = []


def add_message(session_id, source, time, user_text, reply):
    filas.append({"session_id": session_id, "source": source, "time": time, "user": user_text, "ulu": reply})
    return len(filas)


store = types.SimpleNamespace(add_message=add_message)

tmp = tempfile.mkdtemp(prefix="ulu-mem-")
with patch.dict(sys.modules, {"db.memory": store}), patch.object(db, "memory", store, create=True), patch.dict(
    os.environ, {"XDG_STATE_HOME": tmp}
), patch.object(conv, "create_ulu_agent", FakeAgent), patch.object(conv.Agent, "ask", fake_ask), patch.object(
    conv.memory, "recall", fake_recall
), patch.object(conv.memory, "remember", fake_remember):
    c = conv.Conversation("desktop")
    asyncio.run(c.start())
    primera = c.session_id
    assert filas == []

    assert asyncio.run(c.ask("hola")) == "re: hola"
    assert asyncio.run(c.ask("¿qué tal?")) == "re: ¿qué tal?"
    assert [(f["user"], f["ulu"]) for f in filas] == [("hola", "re: hola"), ("¿qué tal?", "re: ¿qué tal?")]
    assert all(f["session_id"] == primera and f["source"] == "desktop" for f in filas)

    # El recuerdo entra una vez por sesión, no va a la transcripción y el intercambio se guarda.
    assert "#1 [" in preguntas[0] and "le gusta el té" in preguntas[0] and preguntas[1] == "¿qué tal?"
    assert not any("le gusta el té" in f["user"] for f in filas)

    async def ask_and_wait(text):
        reply = await c.ask(text)
        await c._remembering
        return reply

    assert asyncio.run(ask_and_wait("guarda")) == "re: guarda"
    texto, recientes, hora, sesion, mensaje = guardados[-1]
    assert sesion == primera and mensaje == len(filas) and hora == filas[-1]["time"] and filas[-1]["user"] == "guarda"
    assert texto == "Usuario: guarda\nULU: re: guarda" and 2 in c._seen
    assert recientes[-1] == "Usuario: ¿qué tal?\nULU: re: ¿qué tal?"

    # La cita la inserta el código; la memoria recibe la respuesta sin ella.
    assert asyncio.run(ask_and_wait("cítame")) == "aquí: \n\n> texto antiguo"
    assert filas[-1]["ulu"].endswith("> texto antiguo") and guardados[-1][0] == "Usuario: cítame\nULU: aquí: "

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
    assert c.session_id != primera
    asyncio.run(c.ask("otra"))
    assert filas[-1]["session_id"] == c.session_id and not conv.pending_path().exists()

    # Imagen: llega al modelo; la transcripción y la memoria solo ven la marca.
    foto = object()
    asyncio.run(c.ask("", foto))
    assert imagenes[-1] is foto and preguntas[-1].endswith("¿Qué ves en esta imagen?")
    assert filas[-1]["user"] == "[imagen]"

    async def con_texto():
        await c.ask("¿qué es?", foto)
        await c._remembering

    asyncio.run(con_texto())
    assert filas[-1]["user"] == "[imagen] ¿qué es?"
    assert guardados[-1][0].startswith("Usuario: [imagen] ¿qué es?\n")

    # Sin base: la respuesta se entrega y el intercambio va al respaldo.
    def sin_base(*_):
        raise RuntimeError("apagada")

    with patch.object(store, "add_message", sin_base):
        assert asyncio.run(ask_and_wait("x")) == "re: x"
    linea = json.loads(conv.pending_path().read_text(encoding="utf-8"))
    assert linea["user"] == "x" and linea["ulu"] == "re: x" and guardados[-1][4] is None

print("ok")
