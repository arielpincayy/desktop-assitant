"""Uso: recordar.py (cron del PC, cada minuto).

Muestra la mascota con los recordatorios vencidos, incluidos los que se perdieron
con el PC apagado o sin conexión, y guarda notified_at.
"""

import fcntl
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")  # antes de importar db: lee POSTGRES_PASSWORD
# cron y el autostart no traen el entorno gráfico completo
os.environ.setdefault("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
os.environ.setdefault("WAYLAND_DISPLAY", "wayland-1")

from sqlalchemy import select
from sqlalchemy.exc import OperationalError

from acciones import ask_agent, run_command
from db.crontab import claim, missed
from db.database import engine
from db.models import comandos, reminders
from telegram_bot import send_telegram

SCRIPT = str(ROOT / "scripts" / "mostrar-mascota.sh")


def _action_output(r) -> str:
    if r.action == "command":
        with engine.connect() as c:
            command = c.execute(
                select(comandos.c.command).where(comandos.c.reminder_id == r.id)
            ).scalar()
        return run_command(command) if command else "No hay comando configurado para este recordatorio."
    if r.action == "agent":
        prompt = r.instruction or (f"{r.title}\n{r.description}" if r.description else r.title)
        return ask_agent(prompt)
    return ""


def mascota(msg: str) -> None:
    """Muestra la mascota; si ya hay una abierta, espera su turno."""
    # La app GTK es de instancia única: un segundo lanzamiento se perdería sin mostrarse.
    with open(Path(os.environ["XDG_RUNTIME_DIR"]) / "ulu-mascota.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        subprocess.run([SCRIPT, "--mensaje", msg])


def show(r, prefix: str = "") -> None:
    """Ejecuta la acción y bloquea hasta que se cierra la mascota."""
    extra = _action_output(r)
    if r.action == "agent":
        msg = prefix + extra
    else:
        msg = prefix + (f"{r.title}\n{r.description}" if r.description else r.title)
        if extra:
            msg += f"\n\n{extra}"
    send_telegram(msg)  # best-effort: la mascota bloquea hasta que se cierre
    mascota(msg)


def aware(ts: str) -> datetime:
    d = datetime.fromisoformat(ts)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def main() -> None:
    # Sin sesión gráfica no se marca nada: se anunciará al iniciarla.
    if not (Path(os.environ["XDG_RUNTIME_DIR"]) / os.environ["WAYLAND_DISPLAY"]).exists():
        return
    now = datetime.now(timezone.utc)
    try:
        with engine.connect() as c:
            rows = c.execute(select(reminders).where(reminders.c.status == "pending")).all()
    except OperationalError:
        sys.exit("recordar: sin conexión con la base de datos")
    vencidos = []
    for r in rows:
        due = missed(r.schedule, r.timezone, aware(r.notified_at or r.created_at), now)
        if due:
            vencidos.append((due, r))
    for due, r in sorted(vencidos, key=lambda x: x[0]):
        shown_at = datetime.now(timezone.utc)
        with engine.begin() as c:
            if not claim(c, r, shown_at):
                continue
        late = (shown_at - due).total_seconds() > 120
        show(r, f"Pendiente de las {due:%H:%M} — " if late else "")


if __name__ == "__main__":
    main()
