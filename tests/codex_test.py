"""Ejecutar: .venv/bin/python tests/codex_test.py"""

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
        '{"type":"thread.started","thread_id":"abc"}\n'
        '{"type":"turn.started"}\n'
        '{"type":"item.completed","item":{"id":"item_0","type":"agent_message","text":"Paso"}}\n'
        '{"type":"item.completed","item":{"id":"item_1","type":"agent_message","text":"Hola"}}\n'
        '{"type":"turn.completed","usage":{}}\n'
    )


with patch.object(tools, "_codex_bin", return_value="/usr/bin/codex"), patch.object(
    tools.subprocess, "run", return_value=Result()
) as run:
    assert tools.ask_codex(
        "haz algo", directory=".", session_id="abc", model="openai/x"
    ) == {"response": "Hola", "session_id": "abc"}
    args, kwargs = run.call_args
    assert args[0] == [
        "/usr/bin/codex",
        "exec",
        "resume",
        "--json",
        "--skip-git-repo-check",
        "--dangerously-bypass-approvals-and-sandbox",
        "--model",
        "openai/x",
        "abc",
        "-",
    ], args[0]
    assert kwargs["input"] == "haz algo"


with patch.object(tools, "_codex_bin", return_value="/usr/bin/codex"), patch.object(
    tools.subprocess, "run", return_value=Result()
) as run:
    assert tools.ask_codex("haz algo") == {"response": "Hola", "session_id": "abc"}
    assert run.call_args.args[0] == [
        "/usr/bin/codex",
        "exec",
        "resume",
        "--json",
        "--skip-git-repo-check",
        "--dangerously-bypass-approvals-and-sandbox",
        "--model",
        "openai/x",
        "abc",
        "-",
    ], run.call_args.args[0]


class Fail(Result):
    returncode = 1
    stdout = '{"type":"turn.failed","error":{"message":"boom"}}'


with patch.object(tools, "_codex_bin", return_value="/usr/bin/codex"), patch.object(
    tools.subprocess, "run", return_value=Fail()
):
    assert tools.ask_codex("x") == {"error": "boom"}

with patch.object(tools, "_codex_bin", return_value=None):
    assert "error" in tools.ask_codex("x")

with patch.object(tools, "_codex_bin", return_value="/usr/bin/codex"):
    assert "error" in tools.ask_codex("x", directory="/no/existe")

# modo plan: persiste hasta plan=False
with patch.object(tools, "_codex_bin", return_value="/usr/bin/codex"), patch.object(
    tools.subprocess, "run", return_value=Result()
) as run:
    assert tools.ask_codex("planea", plan=True)["mode"] == "plan"
    cmd = run.call_args.args[0]
    assert cmd[cmd.index("-c") + 1] == 'sandbox_mode="read-only"'
    assert "--dangerously-bypass-approvals-and-sandbox" not in cmd
    assert run.call_args.kwargs["input"].startswith(tools.CODEX_PLAN_PREFIX)
    assert tools.ask_codex("ajusta")["mode"] == "plan"
    assert "-c" in run.call_args.args[0]
    assert "mode" not in tools.ask_codex("procede", plan=False)
    assert "--dangerously-bypass-approvals-and-sandbox" in run.call_args.args[0]
    assert run.call_args.kwargs["input"] == "procede"

print("ok")
