"""Ejecutar: .venv/bin/python tests/tasks_test.py"""

import asyncio
import inspect
import json
import os
import sys
import time
from datetime import datetime
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agent import tasks, tools
from agent.ulu import create as create_ulu_agent


def sample(prompt: str, n: int = 1) -> dict:
    """Tool de prueba."""
    return {"response": f"{prompt}-{n}"}


tasks._worker_up = lambda: True

# Todas las tools del agente pasan por el wrapper y conservan nombre y firma.
tools.set_source("desktop")
agent = create_ulu_agent()
# Las de memoria corren en el proceso del chat, sin Celery.
assert [t.__name__ for t in agent.tools[len(tools.REMINDER_TOOLS):]] == ["find_memories", "forget_memories", "get_conversation"]
for raw, wrapped in zip(tools.REMINDER_TOOLS, agent.tools):
    assert wrapped.__name__ == raw.__name__
    assert getattr(wrapped, "__wrapped__", None) is raw
    assert inspect.signature(wrapped) == inspect.signature(raw)


class FastTask:
    id = "t-fast"

    def get(self, timeout=None):
        assert timeout == tasks.THRESHOLD
        return {"response": "ok"}


with patch.object(tasks.run_tool, "apply_async", return_value=FastTask()) as submit, patch.object(
    tasks, "_track"
) as track:
    assert asyncio.run(tasks.background_tool(sample)(prompt="hola", n=2)) == {"response": "ok"}
    assert submit.call_args.kwargs["args"] == (
        "sample",
        {"prompt": "hola", "n": 2},
        "desktop",
    )
    assert submit.call_args.kwargs["expires"] == tasks.STALE_SECONDS
    assert not track.called


class SlowTask(FastTask):
    def get(self, timeout=None):
        raise tasks.CeleryTimeoutError()


with patch.object(tasks.run_tool, "apply_async", return_value=SlowTask()), patch.object(
    tasks, "_track"
) as track:
    result = asyncio.run(tasks.background_tool(sample)(prompt="x"))
assert result["status"] == "running_in_background" and result["tool"] == "sample"
track.assert_called_once_with("t-fast", "sample", "desktop")


def must_not_run(**kwargs):
    raise AssertionError("una tool del PC no debe ejecutarse sin worker")


# PC apagado o Redis caído: error claro y nada se ejecuta aquí.
for failure in ({"return_value": False}, {"side_effect": RuntimeError("sin redis")}):
    with patch.object(tasks, "_worker_up", **failure), patch.object(tasks.run_tool, "apply_async") as submit:
        assert asyncio.run(tasks.background_tool(must_not_run)()) == {"error": tasks.PC_OFFLINE}
        assert not submit.called

# Las tools de servidor corren en el proceso del agente, sin Celery.
assert {"list_reminders", "web_search"} <= tools.SERVER_TOOLS
assert not {"read_file", "run_custom_tool", "ask_claude"} & tools.SERVER_TOOLS
with patch.object(tools, "SERVER_TOOLS", {"sample"}), patch.object(tasks.run_tool, "apply_async") as submit:
    assert asyncio.run(tasks.background_tool(sample)(prompt="x")) == {"response": "x-1"}
    assert not submit.called


class FakeClient:
    def __init__(self, items):
        self.items = list(items)
        self.removed = []

    def lrange(self, key, start, end):
        return list(self.items)

    def lrem(self, key, count, value):
        self.removed.append(value)
        if value in self.items:
            self.items.remove(value)


class FakeResult:
    def __init__(self, value=None, done=True, date_done=None, error=None):
        self.value = value
        self.done = done
        self.date_done = date_done
        self.error = error

    def ready(self):
        return self.done

    def get(self, propagate=True):
        if self.error:
            raise RuntimeError(self.error)
        return self.value


now = time.time()
raw_a = json.dumps({"id": "a", "tool": "tool_a", "started": now - 20})
raw_b = json.dumps({"id": "b", "tool": "tool_b", "started": now - 10})
client = FakeClient([raw_b, raw_a])
results = {
    "a": FakeResult({"response": "A"}, date_done=datetime.fromtimestamp(now - 5)),
    "b": FakeResult({"response": "B"}, date_done=datetime.fromtimestamp(now - 1)),
}
with patch.object(tasks, "_redis_client", return_value=client), patch.object(
    tasks.celery_app, "AsyncResult", side_effect=lambda task_id: results[task_id]
):
    jobs = tasks.due_jobs("desktop")
assert [job["id"] for job in jobs] == ["a", "b"]  # la primera en terminar, primero
assert [job["result"] for job in jobs] == [{"response": "A"}, {"response": "B"}]
assert "tool_a terminó" in tasks._format(jobs[0])

results["b"] = FakeResult(error="boom")
with patch.object(tasks, "_redis_client", return_value=client), patch.object(
    tasks.celery_app, "AsyncResult", side_effect=lambda task_id: results[task_id]
):
    jobs = tasks.due_jobs("desktop")
assert "falló" in tasks._format(jobs[1])

raw_c = json.dumps(
    {"id": "c", "tool": "tool_c", "started": now - tasks.STALE_SECONDS - 1}
)
client.items = [raw_c]
results["c"] = FakeResult(done=False)
with patch.object(tasks, "_redis_client", return_value=client), patch.object(
    tasks.celery_app, "AsyncResult", side_effect=lambda task_id: results[task_id]
):
    jobs = tasks.due_jobs("desktop")
assert "no terminó" in jobs[0]["error"]

with patch.object(tasks, "_redis_client", return_value=client):
    tasks.finish_job("desktop", raw_a)
assert raw_a in client.removed


class FakeUpdates:
    def __init__(self, items):
        self.items = list(items)

    def lpop(self, key):
        return self.items.pop(0) if self.items else None


with patch.object(tasks, "_redis_client", return_value=FakeUpdates(["uno", "dos"])):
    assert tasks.drain_updates("desktop") == ["uno", "dos"]

# Poller: una respuesta del agente por trabajo terminado; respaldo si el agente falla.
job = {"id": "a", "tool": "tool_a", "result": {"response": "A"}, "raw": raw_a}


async def _collect(ask, delivered):
    task = asyncio.create_task(tasks.poll_loop("desktop", ask, delivered.append, 0.01))
    while not delivered:
        await asyncio.sleep(0.01)
    task.cancel()


def run_poll(ask):
    delivered = []
    asyncio.run(_collect(ask, delivered))
    return delivered


async def answer(_prompt):
    return "resumen"


with patch.object(tasks, "due_jobs", return_value=[job]), patch.object(
    tasks, "finish_job"
) as finish:
    assert run_poll(answer) == ["resumen"]
    finish.assert_called_once_with("desktop", raw_a)


async def falla(_prompt):
    raise RuntimeError("sin agente")


with patch.object(tasks, "due_jobs", return_value=[job]), patch.object(tasks, "finish_job"):
    delivered = run_poll(falla)
assert delivered and "tool_a terminó" in delivered[0]


# Límite único y compartido por todas las tools.
assert tasks.TOOL_TIMEOUT is tools.TOOL_TIMEOUT == 1800
assert not hasattr(tools, "DELEGATE_TIMEOUT")
assert tasks.celery_app.conf.task_soft_time_limit > tools.TOOL_TIMEOUT
assert tasks.celery_app.conf.task_time_limit > tasks.celery_app.conf.task_soft_time_limit
assert tasks.STALE_SECONDS > tasks.celery_app.conf.task_time_limit

# Una tool de servidor colgada devuelve error al superar el límite.
def hung(**kwargs):
    time.sleep(1)


with patch.object(tools, "SERVER_TOOLS", {"hung"}), patch.object(tasks, "TOOL_TIMEOUT", 0.05):
    out = asyncio.run(tasks.background_tool(hung)())
    assert "superó el límite" in out["error"], out
print("ok")
