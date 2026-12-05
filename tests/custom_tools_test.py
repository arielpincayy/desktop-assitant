"""Ejecutar: .venv/bin/python tests/custom_tools_test.py"""

import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pydantic import ValidationError

from agent import tools
from db.tools import ToolCreate, ToolPatch

REG = [
    {"id": 1, "name": "hola", "description": "saluda", "script": "hola.sh", "exists": True},
    {"id": 2, "name": "falla", "description": "x", "script": "falla.sh", "exists": True},
    {"id": 3, "name": "falta", "description": "x", "script": "falta.sh", "exists": False},
    {"id": 4, "name": "noexec", "description": "x", "script": "noexec.sh", "exists": False},
    {"id": 5, "name": "fuga", "description": "x", "script": "../fuga.sh", "exists": False},
]


def script(root: Path, name: str, body: str, mode: int = 0o755) -> None:
    (root / name).write_text("#!/usr/bin/env bash\n" + body)
    (root / name).chmod(mode)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "ulu_tools"
    root.mkdir()
    script(root, "hola.sh", 'echo "Hola $1 $2"; cat; pwd >&2')
    script(root, "falla.sh", "echo fuera; echo roto >&2; exit 3")
    script(root, "noexec.sh", "echo x", 0o644)
    (Path(tmp) / "fuga.sh").write_text("#!/usr/bin/env bash\necho fuga\n")
    (Path(tmp) / "fuga.sh").chmod(0o755)

    with patch.object(tools, "TOOLS_DIR", root), patch.object(tools, "_request", return_value=REG):
        r = tools.run_custom_tool("hola", args=["Ariel", "dos"], input="stdin!")
        assert r["returncode"] == 0 and r["stdout"] == "Hola Ariel dos\nstdin!", r
        assert r["stderr"].strip() == str(root.resolve()), r  # cwd = ulu_tools/

        # sin shell: los argumentos no se interpretan
        assert tools.run_custom_tool("hola", args=["$(echo x)"])["stdout"].startswith("Hola $(echo x)")

        r = tools.run_custom_tool("falla")
        assert "código 3" in r["error"] and r["stderr"] == "roto\n" and r["stdout"] == "fuera\n", r

        assert "No existe" in tools.run_custom_tool("falta")["error"]
        assert "no es ejecutable" in tools.run_custom_tool("noexec")["error"]
        assert "directamente" in tools.run_custom_tool("fuga")["error"]  # no sale de ulu_tools/
        assert "No hay ninguna tool" in tools.run_custom_tool("nada")["error"]

        big = root / "big.sh"
        script(root, "big.sh", 'head -c 20000 /dev/zero | tr "\\0" a')
        with patch.object(tools, "_request", return_value=[{"id": 9, "name": "big", "script": "big.sh"}]):
            assert len(tools.run_custom_tool("big")["stdout"]) == tools.DELEGATE_MAX_OUTPUT

# CRUD: resuelve el id por nombre y llama a la API
with patch.object(tools, "_request", side_effect=[REG, {"id": 1}]) as req:
    tools.update_custom_tool("hola", description="nueva", script="")
    assert req.call_args_list[1].args == ("PATCH", "/tools/1")
    assert req.call_args_list[1].kwargs["json"] == {"description": "nueva"}
with patch.object(tools, "_request", return_value=REG) as req:
    assert "error" in tools.update_custom_tool("hola")  # nada que cambiar
    assert "error" in tools.update_custom_tool("nada", description="x")
    assert "error" in tools.delete_custom_tool("nada")
with patch.object(tools, "_request", side_effect=[REG, {"success": True}]) as req:
    tools.delete_custom_tool("falla")
    assert req.call_args_list[1].args == ("DELETE", "/tools/2")
with patch.object(tools, "_request", return_value={"id": 7}) as req:
    tools.create_custom_tool("a", "d", "a.sh")
    assert req.call_args.kwargs["json"] == {"name": "a", "description": "d", "script": "a.sh"}
for fn in (tools.list_custom_tools, tools.run_custom_tool):
    assert fn in tools.REMINDER_TOOLS

# validación del registro: sin rutas, sin mayúsculas, solo .sh
ToolCreate(name="espacio_disco", description="d", script="espacio_disco.sh")
for bad in (
    dict(name="Mal Nombre", description="d", script="a.sh"),
    dict(name="a", description="", script="a.sh"),
    dict(name="a", description="d", script="../a.sh"),
    dict(name="a", description="d", script="sub/a.sh"),
    dict(name="a", description="d", script="a.py"),
):
    try:
        ToolCreate(**bad)
    except ValidationError:
        continue
    raise AssertionError(bad)
ToolPatch(description="x")
try:
    ToolPatch(otro="x")
except ValidationError:
    pass
else:
    raise AssertionError("extra=forbid")

print("ok")
