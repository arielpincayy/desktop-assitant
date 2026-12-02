"""Levanta la API de recordatorios y el chat con ULU (uvicorn)."""

import asyncio
import os
import sys
import threading
from urllib.parse import urlparse

from dotenv import load_dotenv

load_dotenv(".env")  # antes de importar db: db/config.py lee POSTGRES_PASSWORD al importar

import uvicorn
from pydantic import BaseModel, Field

from agent import memory, tasks
from agent.conversation import Conversation
from db.api import app

API_URL = os.getenv("REMINDERS_API_URL", "http://localhost:8001")

# Las tools hacen requests síncronos contra esta misma API: el agente corre en su
# propio loop/hilo para no bloquear el loop de uvicorn.
# ponytail: un solo hilo y una sesión global; chats concurrentes se serializan.
loop = asyncio.new_event_loop()
threading.Thread(target=loop.run_forever, daemon=True).start()
conversation = Conversation(source="desktop")
asyncio.run_coroutine_threadsafe(conversation.start(), loop).result()
memory.start_worker()
# Entrega al chat del escritorio las tools que terminaron en Celery.
poller = asyncio.run_coroutine_threadsafe(
    tasks.poll_loop(
        "desktop",
        conversation.ask,
        lambda text: tasks.push_update("desktop", text),
    ),
    loop,
)
chat_lock = threading.Lock()


class ChatIn(BaseModel):
    message: str = Field(min_length=1)


@app.post("/chat")
def chat(body: ChatIn) -> dict[str, str]:
    with chat_lock:
        reply = asyncio.run_coroutine_threadsafe(
            conversation.ask(body.message), loop
        ).result()
    return {"reply": reply or "No tengo respuesta."}


@app.get("/chat/updates")
def chat_updates() -> dict[str, list[str]]:
    """Respuestas de tareas en segundo plano para el chat abierto."""
    return {"messages": tasks.drain_updates("desktop")}


@app.post("/chat/new")
def new_chat() -> dict[str, object]:
    """Cierra la conversación actual (la encola en memoria) y abre otra."""
    with chat_lock:
        job = asyncio.run_coroutine_threadsafe(conversation.finish(), loop).result()
        return {"session_id": conversation.session_id, "queued": job is not None}


if __name__ == "__main__":
    try:
        uvicorn.run(app, host="127.0.0.1", port=urlparse(API_URL).port or 8001)
    finally:
        # Apagado limpio: guarda la conversación activa antes de salir. Si el worker
        # no llega a procesarla, el trabajo queda en memory/pending/ para el próximo arranque.
        try:
            with chat_lock:
                asyncio.run_coroutine_threadsafe(
                    conversation.finish(reset=False), loop
                ).result(timeout=10)
        except Exception as exc:
            print(
                f"Memoria: no se pudo finalizar la sesión al cerrar: {type(exc).__name__}: {exc}",
                file=sys.stderr,
            )
