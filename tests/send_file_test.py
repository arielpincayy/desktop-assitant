"""Ejecutar: .venv/bin/python tests/send_file_test.py"""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import telegram_bot
from agent import tasks, tools


def reset_source(source="desktop"):
    tools.set_source(source)


with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp)
    note = base / "informe final.txt"
    note.write_text("hola")

    # Escritorio + Telegram configurado: avisa al chat y sube el documento.
    reset_source()
    with patch.dict(
        os.environ, {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_ALLOWED_USER_ID": "1"}
    ), patch.object(tasks, "push_update") as push, patch.object(
        telegram_bot, "send_telegram_file", return_value=True
    ) as send:
        result = tools.send_file(str(note))
    assert result["success"], result
    assert result["chat"] == "enviado" and result["telegram"] == "enviado", result
    assert result["url"] == note.resolve().as_uri(), result
    assert push.call_args.args[0] == "desktop", push.call_args
    assert f"[informe final.txt]({note.resolve().as_uri()})" in push.call_args.args[1]
    assert Path(send.call_args.args[0]) == note

    # Telegram sin configurar: el chat sigue funcionando.
    reset_source()
    with patch.dict(
        os.environ, {"TELEGRAM_BOT_TOKEN": "", "TELEGRAM_ALLOWED_USER_ID": ""}
    ), patch.object(tasks, "push_update"), patch.object(
        telegram_bot, "send_telegram_file"
    ) as send:
        result = tools.send_file(str(note))
    assert result["success"] and result["telegram"].startswith("omitido"), result
    send.assert_not_called()

    # Fallo de Telegram: se reporta sin romper el enlace del chat.
    reset_source()
    with patch.dict(
        os.environ, {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_ALLOWED_USER_ID": "1"}
    ), patch.object(tasks, "push_update"), patch.object(
        telegram_bot, "send_telegram_file", return_value=False
    ):
        result = tools.send_file(str(note))
    assert result["success"] and result["telegram"] == "error", result

    # Origen Telegram: envía el documento y no empuja nada al chat del escritorio.
    reset_source("telegram")
    with patch.dict(
        os.environ, {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_ALLOWED_USER_ID": "1"}
    ), patch.object(tasks, "push_update") as push, patch.object(
        telegram_bot, "send_telegram_file", return_value=True
    ):
        result = tools.send_file(str(note))
    push.assert_not_called()
    assert result["success"] and result["telegram"] == "enviado", result

    # Sin ningún canal disponible es un error.
    reset_source("telegram")
    with patch.dict(
        os.environ, {"TELEGRAM_BOT_TOKEN": "", "TELEGRAM_ALLOWED_USER_ID": ""}
    ), patch.object(tasks, "push_update"):
        result = tools.send_file(str(note))
    assert "error" in result, result

    # Más de 50 MB: se omite Telegram pero el chat recibe el enlace.
    big = base / "grande.bin"
    with big.open("wb") as file:
        file.truncate(tools.TELEGRAM_FILE_LIMIT + 1)
    reset_source()
    with patch.dict(
        os.environ, {"TELEGRAM_BOT_TOKEN": "t", "TELEGRAM_ALLOWED_USER_ID": "1"}
    ), patch.object(tasks, "push_update"), patch.object(
        telegram_bot, "send_telegram_file"
    ) as send:
        result = tools.send_file(str(big))
    assert result["success"] and result["telegram"].startswith("omitido"), result
    send.assert_not_called()

    # Archivo inexistente o directorio: error sin tocar los canales.
    assert tools.send_file(str(base / "no-existe.txt")).get("error")
    assert tools.send_file(str(base)).get("error")

print("ok")
