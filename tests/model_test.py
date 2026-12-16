"""Ejecutar: .venv/bin/python tests/model_test.py"""

import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import CONFIG
from google.adk.models.google_llm import Gemini
from google.adk.models.lite_llm import LiteLlm
from agent import memory
from agent.agent import Agent

# Gemini usa el proveedor nativo de ADK, sin el extra_body de OpenAI.
with patch.dict(os.environ, {"AGENT_MODEL": "gemini/gemini-2.5-flash"}):
    agent = Agent("test", "instrucción")
    assert agent.model == "gemini/gemini-2.5-flash"
    built = agent.create_agent()
    assert isinstance(built.model, Gemini)
    assert built.model.model == "gemini-2.5-flash"

# OpenAI (o endpoint compatible) conserva LiteLLM.
with patch.dict(os.environ, {"AGENT_MODEL": "openai/modelo"}):
    agent = Agent("test", "instrucción")
    built = agent.create_agent()
    assert isinstance(built.model, LiteLlm)
    assert built.model.model == "openai/modelo"

# Sin AGENT_MODEL se conserva CONFIG.MODEL; MEMORY_MODEL tiene prioridad.
with patch.dict(os.environ, {"AGENT_MODEL": "", "MEMORY_MODEL": ""}):
    assert Agent("test", "instrucción").model == CONFIG.MODEL
    assert memory.MemoryConsolidationAgent().model == CONFIG.MODEL

with patch.dict(os.environ, {"AGENT_MODEL": "gemini/gemini-2.5-flash", "MEMORY_MODEL": ""}):
    assert memory.MemoryConsolidationAgent().model == "gemini/gemini-2.5-flash"

with patch.dict(
    os.environ,
    {"AGENT_MODEL": "gemini/gemini-2.5-flash", "MEMORY_MODEL": "openai/modelo"},
):
    assert memory.MemoryConsolidationAgent().model == "openai/modelo"

print("ok")
