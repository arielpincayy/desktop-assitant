"""Conversación de ULU: sesión ADK con inicio, fin y consolidación de memoria."""

import asyncio
import uuid

import CONFIG
from agent import tools
from agent.agent import Agent
from agent.memory import now_iso, store, transcript_from_session
from agent.ulu import create as create_ulu_agent


class Conversation:
    """Una conversación independiente del canal (escritorio o Telegram)."""

    def __init__(self, source: str, user_id: str = CONFIG.USER_ID):
        self.source = source
        self.user_id = user_id
        self.session_id = ""
        self.started_at = ""
        self.agent: Agent | None = None
        self.runner = None
        self._lock: asyncio.Lock | None = None
        self._lock_loop = None
        tools.set_source(source)

    def _ask_lock(self) -> asyncio.Lock:
        # Un lock por loop: los tests encadenan varios asyncio.run.
        loop = asyncio.get_running_loop()
        if self._lock is None or self._lock_loop is not loop:
            self._lock = asyncio.Lock()
            self._lock_loop = loop
        return self._lock

    async def start(self) -> None:
        session_id = uuid.uuid4().hex
        agent = create_ulu_agent()
        runner = await agent.initialize(session_id, self.user_id)
        self.agent = agent
        self.runner = runner
        self.session_id = session_id
        self.started_at = ""

    async def ask(self, text: str) -> str:
        async with self._ask_lock():
            tools.set_source(self.source)  # las tools corren en el hilo del loop
            if not self.started_at:
                self.started_at = now_iso()
            return await Agent.ask(text, self.runner, self.session_id, self.user_id)

    async def finish(self, reset: bool = True):
        """Captura la sesión, la encola para consolidar y, si se pide, abre otra."""
        async with self._ask_lock():
            if self.agent is None:
                if reset:
                    await self.start()
                return None
            session = await self.agent.session_service.get_session(
                app_name=CONFIG.APP_NAME,
                user_id=self.user_id,
                session_id=self.session_id,
            )
            messages = transcript_from_session(session) if session is not None else []
            job = store.enqueue(
                session_id=self.session_id,
                source=self.source,
                user_id=self.user_id,
                started_at=self.started_at or now_iso(),
                ended_at=now_iso(),
                messages=messages,
            )
            if reset:
                await self.start()
            return job
