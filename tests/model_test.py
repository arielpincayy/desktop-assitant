"""Ejecutar: .venv/bin/python tests/model_test.py"""

import asyncio
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import CONFIG
from google.adk.agents import LlmAgent
from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.genai import types
from google.adk.models.google_llm import Gemini
from google.adk.models.lite_llm import LiteLlm
from agent.agent import Agent

# Gemini usa el proveedor nativo de ADK, sin el extra_body de OpenAI.
with patch.object(CONFIG, "MODEL", "gemini/gemini-2.5-flash"):
    agent = Agent("test", "instrucción")
    assert agent.model == "gemini/gemini-2.5-flash"
    built = agent.create_agent()
    assert isinstance(built.model, Gemini)
    assert built.model.model == "gemini-2.5-flash"

# OpenAI (o endpoint compatible) conserva LiteLLM.
with patch.object(CONFIG, "MODEL", "openai/modelo"):
    agent = Agent("test", "instrucción")
    built = agent.create_agent()
    assert isinstance(built.model, LiteLlm)
    assert built.model.model == "openai/modelo"

# La imagen viaja como inline_data; si el turno falla, no se queda en la sesión.
class FakeLlm(BaseLlm):
    async def generate_content_async(self, llm_request, stream=False):
        parts = [p for c in llm_request.contents for p in c.parts]
        seen.append([p.inline_data.data for p in parts if p.inline_data])
        if parts[-1].text == "falla" or (len(parts) > 1 and parts[-2].text == "falla"):
            raise RuntimeError("rechazada")
        yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="ok")]))


async def imagenes():
    with patch.object(Agent, "create_agent", lambda self: LlmAgent(name="test", model=FakeLlm(model="fake"))):
        runner = await Agent("test", "instrucción").initialize("s")
    await Agent.ask("mira", runner, "s", image=types.Blob(data=b"buena", mime_type="image/png"))
    assert seen[-1] == [b"buena"]
    try:
        await Agent.ask("falla", runner, "s", image=types.Blob(data=b"mala", mime_type="image/png"))
    except RuntimeError:
        pass
    else:
        raise AssertionError("el error del modelo tiene que propagarse")
    assert seen[-1] == [b"buena", b"mala"]
    assert await Agent.ask("sigue", runner, "s") == "ok"
    assert seen[-1] == [b"buena"]


seen = []
asyncio.run(imagenes())

print("ok")
