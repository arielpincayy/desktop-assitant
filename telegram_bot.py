"""Chat de ULU por Telegram (long polling) y envío de avisos.

Uso: servicio `telegram` de docker compose.

Solo responde a TELEGRAM_ALLOWED_USER_ID y pide /clave tras cada arranque: sus
herramientas incluyen recordatorios con shell, ask_opencode --auto, ask_codex sin
sandbox y ask_claude sin confirmaciones, que ejecutan código en esta PC.
"""

import asyncio
import os
import sys
from html import escape
from pathlib import Path

import requests
from dotenv import load_dotenv
from markdown_it import MarkdownIt

import CONFIG

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ALLOWED = os.getenv("TELEGRAM_ALLOWED_USER_ID", "").strip()
API = f"https://api.telegram.org/bot{TOKEN}"
POLL_TIMEOUT = 25
MAX_LENGTH = 4000
HELP = (
    "Soy ULU, tu asistente. Pídeme crear, consultar, editar o borrar recordatorios, "
    "buscar en la web o delegar una tarea de código. También puedo ver las fotos que me mandes. Envía /new_session para cerrar "
    "esta conversación y empezar otra, o /salir para bloquear el chat."
)
unlocked = False
session_messages: list[int] = []


def _call(method: str, http_timeout: float = 5, **params):
    """Llama a la Bot API y devuelve `result`, o None si falla. Nunca loguea el token."""
    try:
        response = requests.post(f"{API}/{method}", json=params, timeout=http_timeout)
        body = response.json()
    except (requests.RequestException, ValueError) as exc:
        print(f"Telegram: {method}: {type(exc).__name__}", file=sys.stderr)
        return None
    if not body.get("ok"):
        print(f"Telegram: {method}: {body.get('description', 'error')}", file=sys.stderr)
        return None
    return body.get("result")


def check_password(candidate: str) -> bool:
    """Verifica la clave contra la tabla `ulu` (hash con sal). Import perezoso: db/config.py exige el .env."""
    from db.ulu import check_telegram_password

    return check_telegram_password(candidate)


_MD = MarkdownIt("commonmark")


def _render_inline(token) -> str:
    parts = []
    for child in token.children or []:
        if child.type == "text":
            parts.append(escape(child.content))
        elif child.type == "code_inline":
            parts.append(f"<code>{escape(child.content)}</code>")
        elif child.type in ("softbreak", "hardbreak"):
            parts.append("\n")
        elif child.type == "strong_open":
            parts.append("<b>")
        elif child.type == "strong_close":
            parts.append("</b>")
        elif child.type == "em_open":
            parts.append("<i>")
        elif child.type == "em_close":
            parts.append("</i>")
        elif child.type == "link_open":
            href = escape(str(child.attrs.get("href", "")), quote=True)
            parts.append(f'<a href="{href}">')
        elif child.type == "link_close":
            parts.append("</a>")
        elif child.type == "image":
            parts.append(escape(child.content))
        else:
            parts.append(escape(child.content))
    return "".join(parts)


def render_html(text: str) -> str:
    """Convierte Markdown al subconjunto HTML que Telegram entiende."""
    out = []
    lists: list[int | None] = []
    for token in _MD.parse(text):
        if token.type == "inline":
            out.append(_render_inline(token))
        elif token.type in ("fence", "code_block"):
            out.append(f"<pre>{escape(token.content.rstrip())}</pre>")
        elif token.type in ("html_block", "html_inline"):
            out.append(escape(token.content))
        elif token.type == "heading_open":
            out.append("<b>")
        elif token.type == "heading_close":
            out.append("</b>\n")
        elif token.type == "paragraph_close":
            out.append("\n")
        elif token.type == "bullet_list_open":
            lists.append(None)
        elif token.type == "ordered_list_open":
            lists.append(1)
        elif token.type in ("bullet_list_close", "ordered_list_close"):
            lists.pop()
            out.append("\n")
        elif token.type == "list_item_open":
            if lists[-1] is None:
                out.append("• ")
            else:
                out.append(f"{lists[-1]}. ")
                lists[-1] += 1
        elif token.type == "blockquote_open":
            out.append("<blockquote>")
        elif token.type == "blockquote_close":
            out.append("</blockquote>\n")
        elif token.type == "hr":
            out.append("──────────\n")
    return "".join(out).strip()


def chunk(text: str, limit: int = MAX_LENGTH) -> list[str]:
    """Trocea el texto en mensajes de Telegram sin partir líneas si se puede."""
    parts = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut <= 0:
            cut = limit
        parts.append(text[:cut])
        text = text[cut:].lstrip("\n")
    if text:
        parts.append(text)
    return parts


def send_telegram(text: str, record: bool = False) -> bool:
    """Envía texto al chat permitido. Sin configurar o si falla, no rompe al llamante."""
    if not TOKEN or not ALLOWED:
        return False
    ok = True
    for part in chunk(text):
        html = render_html(part)
        result = None
        if html:
            result = _call(
                "sendMessage", chat_id=ALLOWED, text=html, parse_mode="HTML"
            )
        if result is None:
            # Si Telegram rechaza el HTML (p. ej. formato partido por chunk()), reenvía en plano.
            result = _call("sendMessage", chat_id=ALLOWED, text=part)
        if result is None:
            ok = False
        elif record and isinstance(result, dict) and result.get("message_id"):
            session_messages.append(result["message_id"])
    return ok


def send_telegram_file(path: Path) -> bool:
    """Envía un documento al chat permitido. Sin configurar o si falla, devuelve False."""
    if not TOKEN or not ALLOWED:
        return False
    try:
        with path.open("rb") as file:
            response = requests.post(
                f"{API}/sendDocument",
                data={"chat_id": ALLOWED},
                files={"document": (path.name, file)},
                timeout=120,
            )
        body = response.json()
    except (OSError, requests.RequestException, ValueError) as exc:
        print(f"Telegram: sendDocument: {type(exc).__name__}", file=sys.stderr)
        return False
    if not body.get("ok"):
        print(f"Telegram: sendDocument: {body.get('description', 'error')}", file=sys.stderr)
        return False
    return True


def _attached_image(message: dict) -> dict | None:
    """La foto (en su mayor tamaño) o el documento de imagen del mensaje, si trae."""
    if message.get("photo"):
        return {**message["photo"][-1], "mime_type": "image/jpeg"}
    document = message.get("document") or {}
    return document if str(document.get("mime_type", "")).startswith("image/") else None


def download_image(attached: dict) -> tuple[bytes, str]:
    """Descarga la imagen. ValueError lleva el motivo que se le muestra al usuario."""
    mime = attached["mime_type"]
    too_big = f"La imagen supera los {CONFIG.MAX_IMAGE_BYTES // 1024 // 1024} MB."
    if mime not in CONFIG.IMAGE_TYPES:
        raise ValueError("Solo acepto imágenes JPEG, PNG, WebP o GIF.")
    if (attached.get("file_size") or 0) > CONFIG.MAX_IMAGE_BYTES:
        raise ValueError(too_big)
    info = _call("getFile", file_id=attached["file_id"])
    if not info or not info.get("file_path"):
        raise ValueError("No pude descargar la imagen.")
    try:
        response = requests.get(
            f"https://api.telegram.org/file/bot{TOKEN}/{info['file_path']}", timeout=60
        )
        response.raise_for_status()
    except requests.RequestException as exc:  # solo el tipo: la URL lleva el token
        print(f"Telegram: descarga: {type(exc).__name__}", file=sys.stderr)
        raise ValueError("No pude descargar la imagen.") from None
    if len(response.content) > CONFIG.MAX_IMAGE_BYTES:
        raise ValueError(too_big)
    return response.content, mime


async def _start_new_session(chat_id: int, new_session) -> None:
    """Cierra la sesión, borra los mensajes visibles que se puedan y confirma."""
    if new_session is None:
        send_telegram("El reinicio de sesión no está disponible.", record=True)
        return
    ids = list(dict.fromkeys(session_messages))
    try:
        await new_session()
    except Exception as exc:
        print(f"Telegram: nueva sesión: {type(exc).__name__}: {exc}", file=sys.stderr)
        send_telegram("No pude cerrar la sesión; sigo en la misma. Revisa el log.", record=True)
        return
    session_messages.clear()
    for message_id in ids:
        # Best-effort: Telegram limita a 48 h y puede negar el borrado; no impide seguir.
        _call("deleteMessage", chat_id=chat_id, message_id=message_id)
    send_telegram("Nueva sesión iniciada.", record=True)


async def handle(update: dict, ask, new_session=None) -> None:
    global unlocked
    message = update.get("message") or {}
    sender = (message.get("from") or {}).get("id")
    chat_id = (message.get("chat") or {}).get("id")
    if chat_id is None:
        return
    if not ALLOWED:
        _call(
            "sendMessage",
            chat_id=chat_id,
            text=f"Tu id de Telegram es {sender}. Ponlo en TELEGRAM_ALLOWED_USER_ID y reinicia el bot.",
        )
        return
    if str(sender) != ALLOWED:
        return
    attached = _attached_image(message)
    text = (message.get("text") or (attached and message.get("caption")) or "").strip()
    if not text and not attached:
        return
    if text == "/clave" or text.startswith("/clave "):
        if message.get("message_id"):
            _call("deleteMessage", chat_id=chat_id, message_id=message["message_id"])
        candidate = text.partition(" ")[2].strip()
        if unlocked:
            send_telegram("Ya tienes acceso.")
        elif not candidate:
            send_telegram("Uso: /clave <contraseña>.")
        else:
            try:
                ok = await asyncio.to_thread(check_password, candidate)
            except Exception as exc:
                print(f"Telegram: clave: {type(exc).__name__}", file=sys.stderr)
                send_telegram("No pude verificar la clave (¿Postgres está arriba?).")
                return
            if ok:
                unlocked = True
                send_telegram("Acceso concedido.")
            else:
                await asyncio.sleep(2)
                send_telegram("Contraseña incorrecta.")
        return
    if not unlocked:
        send_telegram("Envía /clave <contraseña> para usar ULU.")
        return
    if message.get("message_id"):
        session_messages.append(message["message_id"])
    if text == "/new_session":
        await _start_new_session(chat_id, new_session)
        return
    if text == "/salir":
        unlocked = False
        send_telegram("Sesión bloqueada.", record=True)
        return
    if text == "/start":
        send_telegram(HELP, record=True)
        return
    _call("sendChatAction", chat_id=chat_id, action="typing")
    extra = []
    if attached:
        try:
            data, mime = await asyncio.to_thread(download_image, attached)
        except ValueError as exc:
            send_telegram(str(exc), record=True)
            return
        from google.genai import types

        extra = [types.Blob(data=data, mime_type=mime)]
    try:
        answer = await ask(text, *extra)
    except Exception as exc:
        print(f"Telegram: agente: {type(exc).__name__}: {exc}", file=sys.stderr)
        answer = f"No pude responder ({type(exc).__name__}). Revisa el log del bot."
    send_telegram(answer or "No tengo respuesta.", record=True)


async def serve() -> None:
    from agent import tasks
    from agent.conversation import Conversation

    conversation = Conversation(source="telegram")
    await conversation.start()
    # Respuestas de tools terminadas en Celery; la tarea se mantiene viva aquí.
    poller = asyncio.create_task(
        tasks.poll_loop("telegram", conversation.ask, send_telegram)
    )

    async def ask(text: str, image=None) -> str:
        return await conversation.ask(text, image)

    offset = 0
    print("Telegram: escuchando", file=sys.stderr)
    while True:
        batch = await asyncio.to_thread(
            _call,
            "getUpdates",
            http_timeout=POLL_TIMEOUT + 10,
            offset=offset,
            timeout=POLL_TIMEOUT,
            allowed_updates=["message"],
        )
        if batch is None:
            await asyncio.sleep(3)
            continue
        for update in batch:
            offset = update["update_id"] + 1
            await handle(update, ask, conversation.new_session)


def main() -> None:
    if not TOKEN:
        sys.exit("Falta TELEGRAM_BOT_TOKEN en .env")
    if not ALLOWED:
        print(
            "Telegram: falta TELEGRAM_ALLOWED_USER_ID; responderé con el id de quien escriba.",
            file=sys.stderr,
        )
    asyncio.run(serve())


if __name__ == "__main__":
    main()
