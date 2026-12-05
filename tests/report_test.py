"""Ejecutar: .venv/bin/python tests/report_test.py"""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agent import tools

MD = "# Plan\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n```py\nprint('x')\n```\n" + "texto largo\n" * 1000
assert len(MD) > tools.DELEGATE_MAX_OUTPUT

with tempfile.TemporaryDirectory() as tmp, patch.object(
    tools, "REPORTS_DIR", Path(tmp) / "r"
), patch.object(tools, "send_file", return_value={"success": True}) as send:
    out = tools._report("claude", MD, True)
    pdf = Path(out["pdf"])
    assert "pdf_error" not in out and pdf.name.startswith("claude-plan-"), out
    assert pdf.read_bytes().startswith(b"%PDF")
    send.assert_called_once_with(str(pdf))
    assert tools._report("codex", "hola", False)["pdf"].split("/")[-1].startswith("codex-ejecucion-")

    # fallo al enviar: conserva la ruta y avisa
    send.return_value = {"error": "sin canal"}
    out = tools._report("claude", "hola", False)
    assert out["pdf_error"] == "sin canal" and out["pdf"].endswith(".pdf")

# fallo al renderizar: nunca lanza
with patch.dict(sys.modules, {"markdown_pdf": None}):
    assert "pdf_error" in tools._report("claude", "hola", False)

# el PDF recibe el texto completo, no el recortado
class Result:
    returncode = 0
    stderr = ""
    stdout = (
        '{"type":"result","subtype":"success","is_error":false,'
        '"result":' + __import__("json").dumps(MD) + ',"session_id":"abc"}\n'
    )

with patch.object(tools, "_claude_bin", return_value="/usr/bin/claude"), patch.object(
    tools.subprocess, "run", return_value=Result()
), patch.object(tools, "_report", return_value={"pdf": "/tmp/x.pdf"}) as rep:
    res = tools.ask_claude("x")
    assert rep.call_args.args[1] == MD
    assert len(res["response"]) < len(MD) and res["pdf"] == "/tmp/x.pdf"

print("ok")
