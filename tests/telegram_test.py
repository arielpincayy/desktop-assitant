"""Ejecutar: .venv/bin/python tests/telegram_test.py"""

import asyncio
import contextlib
import io
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import telegram_bot


def update(text="hola", user=1, chat=1):
    return {
        "update_id": 1,
        "message": {
            "message_id": 10,
            "from": {"id": user},
            "chat": {"id": chat},
            "text": text,
        },
    }


assert telegram_bot.chunk("a" * 10, 4) == ["aaaa", "aaaa", "aa"]
assert telegram_bot.chunk("1234567\nabc", 8) == ["1234567", "abc"]
assert telegram_bot.chunk("", 8) == []
assert telegram_bot.chunk("corto", 8) == ["corto"]

asked = []


async def ask(text):
    asked.append(text)
    return "respuesta"


sent = []


def send(text, record=False):
    sent.append(text)
    return True


calls = []


def record(method, *args, **kwargs):
    calls.append((method, kwargs))
    return {"ok": True}


def reset(unlocked=False):
    asked.clear()
    sent.clear()
    calls.clear()
    telegram_bot.unlocked = unlocked


# Sin allowlist: responde el id y no toca al agente.
reset()
with patch.object(telegram_bot, "ALLOWED", ""), patch.object(
    telegram_bot, "_call", record
), patch.object(telegram_bot, "send_telegram", send):
    asyncio.run(telegram_bot.handle(update(), ask))
assert asked == [] and sent == []
assert calls[0][0] == "sendMessage" and calls[0][1]["chat_id"] == 1
assert "Tu id de Telegram es 1" in calls[0][1]["text"]

# Usuario no autorizado: ni siquiera se le pide la clave.
reset()
with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "check_password", lambda c: c == "secreta"
), patch.object(telegram_bot, "_call", record), patch.object(
    telegram_bot, "send_telegram", send
):
    asyncio.run(telegram_bot.handle(update(text="/clave secreta", user=2, chat=2), ask))
assert asked == [] and sent == [] and calls == []

# DB caída: no se puede verificar la clave y el chat sigue bloqueado.
def boom_db(_c):
    raise RuntimeError("db")


reset()
with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "check_password", boom_db
), patch.object(telegram_bot, "_call", record), patch.object(
    telegram_bot, "send_telegram", send
):
    asyncio.run(telegram_bot.handle(update(text="/clave x"), ask))
assert asked == [] and "No pude verificar" in sent[0] and telegram_bot.unlocked is False

# Bloqueado: pide la clave y no llama al agente.
reset()
with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "check_password", lambda c: c == "secreta"
), patch.object(telegram_bot, "_call", record), patch.object(
    telegram_bot, "send_telegram", send
):
    asyncio.run(telegram_bot.handle(update(), ask))
assert asked == [] and "clave" in sent[0]

# Clave incorrecta: borra el mensaje, avisa y no llama al agente.
reset()
with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "check_password", lambda c: c == "secreta"
), patch.object(telegram_bot, "_call", record), patch.object(
    telegram_bot, "send_telegram", send
), patch.object(telegram_bot.asyncio, "sleep", AsyncMock()):
    asyncio.run(telegram_bot.handle(update(text="/clave nope"), ask))
assert asked == [] and sent == ["Contraseña incorrecta."]
assert telegram_bot.unlocked is False
assert calls[0][0] == "deleteMessage" and calls[0][1]["message_id"] == 10

# Clave correcta: desbloquea; el mensaje de la clave no llega al agente.
reset()
with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "check_password", lambda c: c == "secreta"
), patch.object(telegram_bot, "_call", record), patch.object(
    telegram_bot, "send_telegram", send
):
    asyncio.run(telegram_bot.handle(update(text="/clave secreta"), ask))
assert asked == [] and sent == ["Acceso concedido."]
assert telegram_bot.unlocked is True
assert calls[0][0] == "deleteMessage"

# Ya desbloqueado: un mensaje normal llega al agente.
asked.clear()
sent.clear()
with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "check_password", lambda c: c == "secreta"
), patch.object(telegram_bot, "_call", record), patch.object(
    telegram_bot, "send_telegram", send
):
    asyncio.run(telegram_bot.handle(update(), ask))
assert asked == ["hola"] and sent == ["respuesta"]

# /clave repetido no se reenvía al agente; /start muestra la ayuda.
asked.clear()
sent.clear()
telegram_bot.unlocked = True
with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "check_password", lambda c: c == "secreta"
), patch.object(telegram_bot, "_call", record), patch.object(
    telegram_bot, "send_telegram", send
):
    asyncio.run(telegram_bot.handle(update(text="/clave secreta"), ask))
    asyncio.run(telegram_bot.handle(update(text="/start"), ask))
assert asked == [] and sent == ["Ya tienes acceso.", telegram_bot.HELP]

# /salir vuelve a bloquear.
asked.clear()
sent.clear()
telegram_bot.unlocked = True
with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "check_password", lambda c: c == "secreta"
), patch.object(telegram_bot, "_call", record), patch.object(
    telegram_bot, "send_telegram", send
):
    asyncio.run(telegram_bot.handle(update(text="/salir"), ask))
assert asked == [] and sent == ["Sesión bloqueada."]
assert telegram_bot.unlocked is False

# Sin configuración no envía; un fallo de red no propaga excepciones.
with patch.object(telegram_bot, "TOKEN", ""):
    assert telegram_bot.send_telegram("x") is False
with patch.object(
    telegram_bot.requests, "post", side_effect=telegram_bot.requests.ConnectionError()
):
    assert telegram_bot._call("sendMessage", chat_id=1, text="x") is None


# Un error del agente se responde sin tumbar el bot.
async def boom(_text):
    raise RuntimeError("boom")


reset(unlocked=True)
with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "check_password", lambda c: c == "secreta"
), patch.object(telegram_bot, "_call", record), patch.object(
    telegram_bot, "send_telegram", send
):
    asyncio.run(telegram_bot.handle(update(), boom))
assert sent and "RuntimeError" in sent[0]

# /new_session: cierra la sesión, borra los mensajes rastreados y confirma.
reset(unlocked=True)
telegram_bot.session_messages.clear()
finished = []


async def new_session():
    finished.append(True)


with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "_call", record
), patch.object(telegram_bot, "send_telegram", send):
    asyncio.run(telegram_bot.handle(update(text="/new_session"), ask, new_session))
assert asked == [] and finished == [True]
assert sent == ["Nueva sesión iniciada."]
assert telegram_bot.session_messages == []
assert ("deleteMessage", {"chat_id": 1, "message_id": 10}) in calls

# Si falla el cierre de la sesión no se borra nada y se avisa; el chat sigue abierto.
reset(unlocked=True)
telegram_bot.session_messages.clear()


async def boom_session():
    raise RuntimeError("boom")


with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "_call", record
), patch.object(telegram_bot, "send_telegram", send):
    asyncio.run(telegram_bot.handle(update(text="/new_session"), ask, boom_session))
assert asked == [] and telegram_bot.unlocked is True
assert "No pude cerrar la sesión" in sent[0]
assert all(method != "deleteMessage" for method, _ in calls)

# Un fallo al borrar mensajes no impide confirmar la sesión nueva.
reset(unlocked=True)
telegram_bot.session_messages.clear()
delete_calls = []


def flaky(method, *args, **kwargs):
    delete_calls.append(method)
    return None


with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "_call", flaky
), patch.object(telegram_bot, "send_telegram", send):
    asyncio.run(telegram_bot.handle(update(text="/new_session"), ask, new_session))
assert "Nueva sesión iniciada" in sent[0]
assert "deleteMessage" in delete_calls

# Sin callback de sesión (p. ej. otro canal) no se intenta cerrar nada.
reset(unlocked=True)
telegram_bot.session_messages.clear()
with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
    telegram_bot, "_call", record
), patch.object(telegram_bot, "send_telegram", send):
    asyncio.run(telegram_bot.handle(update(text="/new_session"), ask))
assert "no está disponible" in sent[0] and asked == []


class OkResponse:
    def json(self):
        return {"ok": True}


class ErrorResponse:
    def json(self):
        return {"ok": False, "description": "error"}


# Documento: multipart al chat permitido con el nombre original.
with tempfile.TemporaryDirectory() as tmp:
    doc = Path(tmp) / "informe.txt"
    doc.write_text("hola")

    with patch.object(telegram_bot, "TOKEN", "t"), patch.object(
        telegram_bot, "ALLOWED", "1"
    ), patch.object(telegram_bot.requests, "post", return_value=OkResponse()) as post:
        assert telegram_bot.send_telegram_file(doc) is True
    assert post.call_args.args[0].endswith("/sendDocument")
    assert post.call_args.kwargs["data"]["chat_id"] == "1"
    assert post.call_args.kwargs["files"]["document"][0] == "informe.txt"

    # Sin configuración no se llama a la red.
    with patch.object(telegram_bot, "TOKEN", ""), patch.object(
        telegram_bot.requests, "post"
    ) as post:
        assert telegram_bot.send_telegram_file(doc) is False
    post.assert_not_called()

    # La API rechaza el documento: False, sin propagar.
    with patch.object(telegram_bot, "TOKEN", "t"), patch.object(
        telegram_bot, "ALLOWED", "1"
    ), patch.object(telegram_bot.requests, "post", return_value=ErrorResponse()):
        assert telegram_bot.send_telegram_file(doc) is False

    # Fallo de red: False, sin propagar.
    with patch.object(telegram_bot, "TOKEN", "t"), patch.object(
        telegram_bot, "ALLOWED", "1"
    ), patch.object(
        telegram_bot.requests, "post", side_effect=telegram_bot.requests.ConnectionError()
    ):
        assert telegram_bot.send_telegram_file(doc) is False

# Imágenes: foto (la mayor) o documento de imagen, con o sin texto.
def media(caption=None, **fields):
    message = update(text="")
    message["message"].update(fields)
    if caption:
        message["message"]["caption"] = caption
    return message


class Download:
    content = b"bytes"

    def raise_for_status(self):
        pass


def get_file(method, **kwargs):
    calls.append((method, kwargs))
    return {"file_path": "photos/a.jpg"}


images = []


async def ask_image(text, image=None):
    images.append((text, image and (image.data, image.mime_type)))
    return "respuesta"


def run_media(message, download=None, unlocked=True):
    reset(unlocked)
    images.clear()
    with patch.object(telegram_bot, "ALLOWED", "1"), patch.object(
        telegram_bot, "TOKEN", "secreto"
    ), patch.object(telegram_bot, "_call", get_file), patch.object(
        telegram_bot, "send_telegram", send
    ), patch.object(
        telegram_bot.requests, "get", **(download or {"return_value": Download()})
    ) as get:
        asyncio.run(telegram_bot.handle(message, ask_image))
    return get


photo = [{"file_id": "chica"}, {"file_id": "grande"}]
run_media(media(photo=photo))
assert images == [("", (b"bytes", "image/jpeg"))] and sent == ["respuesta"]
assert ("getFile", {"file_id": "grande"}) in calls

run_media(media(caption="¿qué es?", document={"file_id": "d", "mime_type": "image/png"}))
assert images == [("¿qué es?", (b"bytes", "image/png"))]

# Bloqueado: no descarga nada.
get = run_media(media(photo=photo), unlocked=False)
assert images == [] and "clave" in sent[0]
get.assert_not_called()

# Otros adjuntos sin texto se ignoran.
run_media(media(document={"file_id": "d", "mime_type": "application/pdf"}))
assert images == [] and sent == []

# Demasiado grande o de un tipo no admitido: avisa sin descargar ni preguntar.
for document, motivo in (
    ({"file_id": "d", "mime_type": "image/png", "file_size": 10**8}, "supera"),
    ({"file_id": "d", "mime_type": "image/svg+xml"}, "Solo acepto"),
):
    get = run_media(media(document=document))
    assert images == [] and motivo in sent[0]
    get.assert_not_called()

# Fallo de descarga: avisa y el token no sale en el log.
log = io.StringIO()
with contextlib.redirect_stderr(log):
    run_media(media(photo=photo), {"side_effect": telegram_bot.requests.ConnectionError("botsecreto")})
assert images == [] and sent == ["No pude descargar la imagen."]
assert "secreto" not in log.getvalue()

# Markdown → HTML de Telegram, con escape de HTML crudo.
assert telegram_bot.render_html("**hola** y `x < 1`") == "<b>hola</b> y <code>x &lt; 1</code>"
assert telegram_bot.render_html("# Título") == "<b>Título</b>"
assert telegram_bot.render_html("- uno\n- dos") == "• uno\n• dos"
assert telegram_bot.render_html("1. a\n2. b") == "1. a\n2. b"
assert (
    telegram_bot.render_html("[web](https://x.test/?a=1&b=2) <script>")
    == '<a href="https://x.test/?a=1&amp;b=2">web</a> &lt;script&gt;'
)
assert telegram_bot.render_html("```\nprint('<x>')\n```") == "<pre>print(&#x27;&lt;x&gt;&#x27;)</pre>"

# sendMessage lleva parse_mode HTML y rastrea el message_id.
html_calls = []


def accept_html(method, **kwargs):
    html_calls.append((method, kwargs))
    return {"ok": True, "message_id": 77}


telegram_bot.session_messages.clear()
with patch.object(telegram_bot, "TOKEN", "t"), patch.object(
    telegram_bot, "ALLOWED", "1"
), patch.object(telegram_bot, "_call", accept_html):
    assert telegram_bot.send_telegram("**hola**", record=True) is True
assert html_calls == [
    ("sendMessage", {"chat_id": "1", "text": "<b>hola</b>", "parse_mode": "HTML"})
]
assert telegram_bot.session_messages == [77]

# Si Telegram rechaza el HTML, reenvía el mismo trozo en texto plano.
fallback_calls = []


def reject_html(method, **kwargs):
    fallback_calls.append(kwargs)
    if kwargs.get("parse_mode"):
        return None
    return {"ok": True}


with patch.object(telegram_bot, "TOKEN", "t"), patch.object(
    telegram_bot, "ALLOWED", "1"
), patch.object(telegram_bot, "_call", reject_html):
    assert telegram_bot.send_telegram("**hola**") is True
assert fallback_calls == [
    {"chat_id": "1", "text": "<b>hola</b>", "parse_mode": "HTML"},
    {"chat_id": "1", "text": "**hola**"},
]

print("ok")
