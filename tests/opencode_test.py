"""Ejecutar: .venv/bin/python tests/opencode_test.py"""

import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agent import tools

patch.object(tools, "_report", return_value={}).start()


class Result:
    returncode = 0
    stderr = ""
    stdout = (
        '{"type":"step_start","sessionID":"ses_1","part":{}}\n'
        '{"type":"text","sessionID":"ses_1","part":{"text":"Hola"}}\n'
    )


with patch.object(tools, "_opencode_bin", return_value="/usr/bin/opencode"), patch.object(
    tools.subprocess, "run", return_value=Result()
) as run:
    assert tools.ask_opencode(
        "haz algo", directory=".", session_id="ses_1", model="opencode/x"
    ) == {"response": "Hola", "session_id": "ses_1"}
    args, kwargs = run.call_args
    assert args[0] == [
        "/usr/bin/opencode",
        "run",
        "--format",
        "json",
        "--auto",
        "--archived",
        "--session",
        "ses_1",
        "--model",
        "opencode/x",
    ], args[0]
    assert kwargs["input"] == "haz algo"

with patch.object(tools, "_opencode_bin", return_value="/usr/bin/opencode"), patch.object(
    tools, "_run_listing", return_value=(
        "opencode-go/iceman-contributor-free\nopencode/deepseek-v4.1-flash-free\n", None
    )
), patch.object(tools.subprocess, "run", return_value=Result()) as run:
    assert tools.ask_opencode("haz algo", directory="/tmp")["response"] == "Hola"
    cmd = run.call_args.args[0]
    assert cmd[cmd.index("--model") + 1] == "opencode/deepseek-v4.1-flash-free", cmd
    assert tools._state("opencode", "/tmp").get("model") is None


class Fail(Result):
    returncode = 1
    stdout = '{"type":"error","sessionID":"","error":{"message":"boom"}}'


with patch.object(tools, "_opencode_bin", return_value="/usr/bin/opencode"), patch.object(
    tools.subprocess, "run", return_value=Fail()
):
    assert tools.ask_opencode("x") == {"error": "boom"}

with patch.object(tools, "_opencode_bin", return_value=None):
    assert "error" in tools.ask_opencode("x")

with patch.object(tools, "_opencode_bin", return_value="/usr/bin/opencode"):
    assert "error" in tools.ask_opencode("x", directory="/no/existe")

# modo plan: persiste hasta plan=False
with patch.object(tools, "_opencode_bin", return_value="/usr/bin/opencode"), patch.object(
    tools.subprocess, "run", return_value=Result()
) as run:
    assert tools.ask_opencode("planea", plan=True)["mode"] == "plan"
    cmd = run.call_args.args[0]
    assert cmd[cmd.index("--agent") + 1] == "plan" and "--auto" not in cmd
    assert tools.ask_opencode("ajusta")["mode"] == "plan"
    assert "--agent" in run.call_args.args[0]
    assert "mode" not in tools.ask_opencode("procede", plan=False)
    assert "--auto" in run.call_args.args[0] and "--agent" not in run.call_args.args[0]

print("ok")
