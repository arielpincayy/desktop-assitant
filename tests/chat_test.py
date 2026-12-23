"""Ejecutar: .venv/bin/python tests/chat_test.py"""

import base64
import os
import sys
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("POSTGRES_PASSWORD", "test")

from pydantic import ValidationError

import CONFIG
from agent import conversation, tasks

# Importar main arranca la conversación y el poller: se simulan.
with patch.object(conversation, "Conversation") as fake, patch.object(tasks, "poll_loop", AsyncMock()):
    fake.return_value.start = AsyncMock()
    from main import ChatIn


def url(data, mime="image/png"):
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


assert ChatIn(message="hola")._blob is None
blob = ChatIn(image=url(b"abc"))._blob
assert blob.data == b"abc" and blob.mime_type == "image/png"

for body in (
    {},
    {"message": ""},
    {"image": ""},
    {"image": url(b"")},
    {"image": url(b"abc", "image/svg+xml")},
    {"image": "data:image/png;base64,@@@"},
    {"image": "image/png;base64,YWJj"},
    {"image": url(b"x" * (CONFIG.MAX_IMAGE_BYTES + 1))},
):
    try:
        ChatIn(**body)
    except ValidationError:
        continue
    raise AssertionError(f"se aceptó {str(body)[:60]}")

print("ok")
