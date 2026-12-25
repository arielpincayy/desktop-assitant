"""Levanta la API de recordatorios y el chat con ULU (uvicorn)."""

import asyncio
import base64
import os
import threading
from urllib.parse import urlparse

from dotenv import load_dotenv

load_dotenv(".env")  # antes de importar db: db/config.py lee POSTGRES_PASSWORD al importar

import uvicorn
from google.genai import types
from pydantic import BaseModel, PrivateAttr, model_validator

import CONFIG
from agent import tasks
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
    message: str = ""
    image: str | None = None  # data URL: data:image/png;base64,...
    _blob: types.Blob | None = PrivateAttr(None)

    @model_validator(mode="after")
    def check(self) -> "ChatIn":
        if self.image is None:
            if not self.message:
                raise ValueError("falta el mensaje o la imagen")
            return self
        header, _, payload = self.image.partition(",")
        mime = header.removeprefix("data:").removesuffix(";base64")
        if header != f"data:{mime};base64" or mime not in CONFIG.IMAGE_TYPES:
            raise ValueError("imagen no admitida")
        data = base64.b64decode(payload, validate=True)
        if not 0 < len(data) <= CONFIG.MAX_IMAGE_BYTES:
            raise ValueError("imagen vacía o demasiado grande")
        self._blob = types.Blob(data=data, mime_type=mime)
        return self


@app.post("/chat")
def chat(body: ChatIn) -> dict[str, str]:
    with chat_lock:
        reply = asyncio.run_coroutine_threadsafe(
            conversation.ask(body.message, body._blob), loop
        ).result()
    return {"reply": reply or "No tengo respuesta."}


@app.get("/chat/updates")
def chat_updates() -> dict[str, list[str]]:
    """Respuestas de tareas en segundo plano para el chat abierto."""
    return {"messages": tasks.drain_updates("desktop")}


@app.post("/chat/new")
def new_chat() -> dict[str, object]:
    """Abre una conversación nueva."""
    with chat_lock:
        asyncio.run_coroutine_threadsafe(conversation.new_session(), loop).result()
        return {"session_id": conversation.session_id}


if __name__ == "__main__":
    uvicorn.run(app, host=os.getenv("API_HOST", "127.0.0.1"), port=urlparse(API_URL).port or 8001)
