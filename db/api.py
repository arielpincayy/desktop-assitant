from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from . import crontab
from . import memory  # noqa: F401  registra la tabla facts
from .database import engine
from .models import reminders
from .routes import router
from . import tools, ulu

@asynccontextmanager
async def lifespan(_app: FastAPI):
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    reminders.metadata.create_all(engine)
    with engine.begin() as connection:
        # migración única: añade action/instruction a bases existentes
        connection.execute(text(
            "ALTER TABLE reminders ADD COLUMN IF NOT EXISTS action TEXT"
        ))
        connection.execute(text(
            "ALTER TABLE reminders ADD COLUMN IF NOT EXISTS instruction TEXT"
        ))
        # migración única: quita los segundos de los cron antiguos de 6 campos
        connection.execute(text(
            r"UPDATE reminders SET schedule = regexp_replace(trim(schedule), '^\S+\s+', '') "
            r"WHERE array_length(regexp_split_to_array(trim(schedule), '\s+'), 1) = 6"
        ))
        # migración única: retirada de notas de memoria
        connection.execute(text("ALTER TABLE facts ADD COLUMN IF NOT EXISTS retired_at TIMESTAMPTZ"))
        connection.execute(text("ALTER TABLE facts ADD COLUMN IF NOT EXISTS replaced_by BIGINT"))
        connection.execute(text("ALTER TABLE facts ADD COLUMN IF NOT EXISTS session_id TEXT"))
        connection.execute(text(
            "ALTER TABLE facts ADD COLUMN IF NOT EXISTS message_id BIGINT REFERENCES messages(id) ON DELETE SET NULL"
        ))
        ulu.ensure_default(connection)  # clave de Telegram por defecto: "ulu"
        crontab.sync(connection)  # recordatorios ya existentes
    yield


app = FastAPI(title="Reminders API", lifespan=lifespan)


app.include_router(router)
app.include_router(ulu.router)
app.include_router(tools.router)

@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

