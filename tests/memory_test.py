"""Ejecutar: .venv/bin/python tests/memory_test.py"""

import asyncio
import json
import os
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import CONFIG
from agent import conversation as conversation_module
from agent import memory


def part(text=None, thought=False, call=None, response=None):
    return SimpleNamespace(
        text=text,
        thought=thought,
        function_call=call,
        function_response=response,
    )


def event(author, *parts):
    return SimpleNamespace(author=author, content=SimpleNamespace(parts=list(parts)))


def message(role, text):
    return {"role": role, "text": text}


def response(payload):
    content = payload if isinstance(payload, str) else json.dumps(payload)
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


# --- Historial ---------------------------------------------------------------
session = SimpleNamespace(
    events=[
        event("user", part("Hola, mi clave es api_key: sk-abcdefghijklmnopqrstuvwxyz")),
        event("ulu", part("Pensando", thought=True)),
        event("ulu", part("Hola, ¿en qué te ayudo?")),
        event(
            "ulu",
            part(
                call=SimpleNamespace(name="create_reminder", args={"title": "comprar pan"}),
            ),
        ),
        event(
            "ulu",
            part(
                response=SimpleNamespace(
                    name="create_reminder", response={"ok": True, "id": 7}
                ),
            ),
        ),
    ]
)
messages = memory.transcript_from_session(session)
assert [m["role"] for m in messages] == ["user", "assistant", "tool", "tool"]
assert "Pensando" not in json.dumps(messages)
assert "sk-abcdefghijklmnopqrstuvwxyz" not in json.dumps(messages)
assert "[REDACTADO]" in messages[0]["text"]
assert messages[2]["name"] == "create_reminder"
assert "comprar pan" in messages[2]["text"]
assert memory.message_count(messages) == 2
assert memory.transcript_from_session(SimpleNamespace(events=None)) == []
assert "secreto" not in memory.redact('{"access_token": "secreto"}')
assert "secreto" not in memory.redact("OPENAI_API_KEY=secreto")
assert "secreto" not in memory.redact("API key is secreto")

# Los resultados extensos de herramientas se conservan completos en el trabajo.
texto_largo = "x" * 5000
tool_session = SimpleNamespace(
    events=[
        event(
            "ulu",
            part(
                response=SimpleNamespace(
                    name="subagent", response={"result": texto_largo}
                )
            ),
        )
    ]
)
assert texto_largo in memory.transcript_from_session(tool_session)[0]["text"]

# --- Troceo ------------------------------------------------------------------
cortos = [message("user", "a" * 40), message("assistant", "b" * 40)]
assert len(memory.chunk_messages(cortos, 1000)) == 1
partes = memory.chunk_messages(cortos, 50)
assert len(partes) == 2
gigante = memory.chunk_messages([message("user", "x" * 250)], 100)
assert len(gigante) == 3 and all(len(chunk) <= 100 for chunk in gigante)
assert memory.chunk_messages([], 100) == [""]

# --- Parseo y normalización --------------------------------------------------
assert memory._parse_json('```json\n{"summary": "s"}\n```') == {"summary": "s"}
assert memory._parse_json('texto {"summary": "s"} final')["summary"] == "s"
for malo in ("nada", "[]", "{roto}"):
    try:
        memory._parse_json(malo)
    except ValueError:
        pass
    else:
        raise AssertionError(f"debía fallar: {malo}")

normalizado = memory._normalize(
    {
        "summary": "  hola   mundo ",
        "topics": ["A", "a", None, "B"],
        "pending": "una sola tarea",
        "raro": ["ignorado"],
    },
    5,
)
assert normalizado["summary"] == "hola mundo"
assert normalizado["topics"] == ["A", "B"]
assert normalizado["pending"] == ["una sola tarea"]
assert "raro" not in normalizado

# --- Markdown ----------------------------------------------------------------
job = {
    "session_id": "abc123",
    "source": "telegram",
    "user_id": "usuario",
    "started_at": "2026-11-29T10:00:00-05:00",
    "ended_at": "2026-11-29T10:05:00-05:00",
    "messages": [message("user", "hola"), message("assistant", "qué tal")],
}
md = memory.render_markdown(job, {"summary": "charla breve", "topics": ["saludo"]})
assert md.startswith("---\n")
assert 'session_id: "abc123"' in md
assert 'source: "telegram"' in md
assert "message_count: 2" in md
assert "## Resumen" in md and "charla breve" in md
assert "## Temas tratados" in md and "- saludo" in md
assert "## Decisiones tomadas" not in md
assert memory.render_markdown(job, {}) == ""

# --- Cola y almacenamiento ---------------------------------------------------
base = tempfile.mkdtemp(prefix="ulu-memory-")
store = memory.MemoryStore(base)
assert store.sessions.is_dir() and store.pending.is_dir()
assert memory.MemoryStore(os.path.join(base, "otro")).root == Path(base) / "otro"

ruta = store.enqueue(
    "abc123", "telegram", "usuario", job["started_at"], job["ended_at"], job["messages"]
)
assert ruta is not None and ruta.parent == store.pending
assert store.enqueue(
    "abc123", "telegram", "usuario", job["started_at"], job["ended_at"], job["messages"]
) is None  # sin duplicados
assert store.enqueue(
    "vacia", "telegram", "usuario", job["started_at"], job["ended_at"], []
) is None  # sesión vacía
assert store.enqueue(
    "sintexto",
    "telegram",
    "usuario",
    job["started_at"],
    job["ended_at"],
    [message("assistant", "solo yo")],
) is None
assert store.output_path(job).name == "2026-11-29_10-05-00_telegram_abc123.md"

# Dos canales pueden encolar sesiones a la vez sin mezclar ni sobrescribir datos.
with ThreadPoolExecutor(max_workers=2) as pool:
    concurrentes = list(
        pool.map(
            lambda args: store.enqueue(
                args[0],
                args[1],
                "usuario",
                job["started_at"],
                job["ended_at"],
                [message("user", args[0])],
            ),
            (("desktop-1", "desktop"), ("telegram-1", "telegram")),
        )
    )
assert all(concurrentes)
assert {path.name for path in concurrentes} == {
    "desktop-1.json",
    "telegram-1.json",
}

# Deja el trabajo principal como el primero que procesan las pruebas siguientes.
for path in concurrentes:
    path.unlink()

# Procesa el trabajo, escribe el Markdown y lo borra de la cola.
agente = SimpleNamespace(consolidate=lambda _job: {"summary": "resumen"})
assert memory.process_one(store, agente) is True
assert store.pending_jobs() == []
salida = store.sessions / "2026-11-29_10-05-00_telegram_abc123.md"
assert salida.exists() and "resumen" in salida.read_text(encoding="utf-8")
assert oct(salida.stat().st_mode & 0o777) == "0o600"
assert memory.process_one(store, agente) is False

# Una memoria vacía no genera archivo pero sí libera el trabajo.
store.enqueue("vacia2", "desktop", "usuario", job["started_at"], job["ended_at"], job["messages"])
assert memory.process_one(store, SimpleNamespace(consolidate=lambda _job: {})) is True
assert store.pending_jobs() == []
assert not any("vacia2" in path.name for path in store.sessions.iterdir())

# Si el Markdown ya existe no se vuelve a consolidar.
job_existente = dict(job, session_id="abc123")
store._write_json(store.pending / "abc123.json", job_existente)
llamadas = []
assert memory.process_one(store, SimpleNamespace(consolidate=lambda j: llamadas.append(j))) is True
assert llamadas == [] and store.pending_jobs() == []

# --- Reintentos y fallos -----------------------------------------------------
store.enqueue("falla", "desktop", "usuario", job["started_at"], job["ended_at"], job["messages"])


def rompe(_job):
    raise RuntimeError("llm caído")


ahora = time.time()
assert memory.process_one(store, SimpleNamespace(consolidate=rompe), ahora) is True
pendiente = json.loads(store.pending_jobs()[0].read_text(encoding="utf-8"))
assert pendiente["attempts"] == 1
assert pendiente["next_attempt_at"] > ahora
assert "llm caído" in pendiente["last_error"]
assert list(store.processing.glob("*.json")) == []  # no quedó a medias
assert memory.process_one(store, SimpleNamespace(consolidate=rompe), ahora) is False  # backoff
assert memory.process_one(store, SimpleNamespace(consolidate=rompe), ahora + 3600) is True
assert memory.process_one(store, SimpleNamespace(consolidate=rompe), ahora + 7200) is True
assert store.pending_jobs() == []
assert (store.failed / "falla.json").exists()

# Un trabajo ilegible pasa a failed/ sin tumbar al worker.
store._write(store.pending / "roto.json", "{no es json")
assert memory.process_one(store, agente) is True
assert (store.failed / "roto.json").exists()

invalido = dict(job, session_id="invalido", next_attempt_at="mañana")
store._write_json(store.pending / "invalido.json", invalido)
assert memory.process_one(store, agente) is True
assert (store.failed / "invalido.json").exists()

# Recuperación tras reinicio: processing/ vuelve a pending/.
store._write_json(store.processing / "huerfano.json", job_existente)
store.recover()
assert (store.pending / "huerfano.json").exists()
assert not (store.processing / "huerfano.json").exists()

# Si cayó después de reprogramar, conserva el pending nuevo y descarta processing.
nuevo = dict(job_existente, session_id="reintento", attempts=2)
viejo = dict(job_existente, session_id="reintento", attempts=1)
store._write_json(store.pending / "reintento.json", nuevo)
store._write_json(store.processing / "reintento.json", viejo)
store.recover()
recuperado = json.loads((store.pending / "reintento.json").read_text(encoding="utf-8"))
assert recuperado["attempts"] == 2
assert not (store.processing / "reintento.json").exists()
(store.pending / "reintento.json").unlink()

# --- Consolidación con LLM (mockeado) ---------------------------------------
job_largo = dict(job, messages=[message("user", "a" * 120) for _ in range(3)])
with patch.object(memory.litellm, "completion", return_value=response({"summary": "s", "topics": ["t"]})) as llm:
    with patch.object(memory, "CHUNK_CHARS", 150):
        resultado = memory.MemoryConsolidationAgent().consolidate(job_largo)
assert resultado["topics"] == ["t"]
assert llm.call_count == 4  # 3 extracciones + 1 fusión

with patch.object(memory.litellm, "completion", return_value=response({"topics": ["t"]})) as llm:
    with patch.object(memory, "CHUNK_CHARS", 150), patch.object(memory, "MERGE_BATCH", 2):
        memory.MemoryConsolidationAgent().consolidate(job_largo)
assert llm.call_count == 5  # 3 extracciones + 2 fusiones progresivas

with patch.object(memory.litellm, "completion", return_value=response({"summary": "s"})) as llm:
    assert memory.MemoryConsolidationAgent().consolidate(job)["summary"] == "s"
assert llm.call_count == 1  # conversación corta: una sola llamada

with patch.dict(os.environ, {"MEMORY_MODEL": "openai/modelo-memoria"}):
    assert memory.MemoryConsolidationAgent().model == "openai/modelo-memoria"

with patch.object(memory.litellm, "completion", return_value=response("no json")):
    try:
        memory.MemoryConsolidationAgent().consolidate(job)
    except ValueError:
        pass
    else:
        raise AssertionError("un JSON inválido debía propagar el error")

# La consolidación puede correr fuera del hilo que atiende al usuario.
worker_store = memory.MemoryStore(tempfile.mkdtemp(prefix="ulu-worker-"))
worker_store.enqueue(
    "async",
    "desktop",
    "usuario",
    job["started_at"],
    job["ended_at"],
    job["messages"],
)
hilos = []


def consolidar_fuera(_job):
    hilos.append(threading.get_ident())
    return {"summary": "asíncrono"}


with ThreadPoolExecutor(max_workers=1) as pool:
    assert pool.submit(
        memory.process_one,
        worker_store,
        SimpleNamespace(consolidate=consolidar_fuera),
    ).result()
assert hilos != [threading.get_ident()]
assert any(worker_store.sessions.glob("*_async.md"))

# --- Ciclo de vida de la conversación ---------------------------------------
EVENTOS = []


class FakeSessionService:
    def __init__(self):
        self.sessions = {}

    async def get_session(self, app_name, user_id, session_id):
        return self.sessions.get(session_id)


class FakeAgent:
    def __init__(self, name, instruction):
        self.session_service = FakeSessionService()

    async def initialize(self, session_id=None, user_id=CONFIG.USER_ID):
        self.session_service.sessions[session_id] = SimpleNamespace(events=EVENTOS)
        return "runner"

    @staticmethod
    async def ask(text, runner, session_id=None, user_id=CONFIG.USER_ID):
        return "respuesta"


store2 = memory.MemoryStore(tempfile.mkdtemp(prefix="ulu-conv-"))

with patch.object(conversation_module, "Agent", FakeAgent), patch.object(
    conversation_module, "store", store2
):
    convo = conversation_module.Conversation("ulu", "instrucción", "desktop")
    asyncio.run(convo.start())
    primer_id = convo.session_id
    assert len(primer_id) == 32 and convo.started_at == ""

    # Sesión vacía: no se encola nada, pero el contexto se reinicia.
    assert asyncio.run(convo.finish()) is None
    assert convo.session_id != primer_id and store2.pending_jobs() == []

    EVENTOS.extend([event("user", part("hola")), event("ulu", part("respuesta"))])
    assert asyncio.run(convo.ask("hola")) == "respuesta"
    assert convo.started_at != ""
    segundo_id = convo.session_id
    ruta = asyncio.run(convo.finish())
    assert ruta is not None and ruta.exists()
    assert convo.session_id != segundo_id and convo.started_at == ""
    assert len(store2.pending_jobs()) == 1

    # Sin reset (apagado limpio) conserva el id de sesión.
    EVENTOS.clear()
    EVENTOS.extend([event("user", part("otra")), event("ulu", part("vale"))])
    asyncio.run(convo.start())
    actual = convo.session_id
    assert asyncio.run(convo.finish(reset=False)) is not None
    assert convo.session_id == actual

# El fallo al encolar no debe perder la sesión actual.
with patch.object(conversation_module, "Agent", FakeAgent), patch.object(
    conversation_module, "store", store2
):
    convo = conversation_module.Conversation("ulu", "instrucción", "telegram")
    asyncio.run(convo.start())
    EVENTOS.clear()
    EVENTOS.extend([event("user", part("hola"))])
    antes = convo.session_id
    with patch.object(store2, "enqueue", side_effect=OSError("disco lleno")):
        try:
            asyncio.run(convo.finish())
        except OSError:
            pass
        else:
            raise AssertionError("el fallo de disco debía propagarse")
    assert convo.session_id == antes

print("ok")
