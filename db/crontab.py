"""Cuándo toca un recordatorio. recordar.py se ejecuta cada minuto desde el cron del PC."""

from datetime import datetime
from zoneinfo import ZoneInfo

from croniter import croniter
from sqlalchemy import update

from .models import reminders


def is_once(schedule: str) -> bool:
    """Cron de una sola ocurrencia al año (min hora díaMes mes numéricos, díaSemana *)."""
    f = schedule.split()
    return len(f) == 5 and all(x.isdigit() for x in f[:4]) and f[4] == "*"


def missed(schedule: str, tz: str, since: datetime, now: datetime) -> datetime | None:
    """Última ocurrencia del cron posterior a `since` (y <= now), o None. Solo la última: no acumula."""
    prev = croniter(schedule, now.astimezone(ZoneInfo(tz))).get_prev(datetime)
    return prev if prev > since else None


def claim(connection, row, now: datetime) -> bool:
    """Marca `row` como anunciado; False si otra ejecución (o una edición) se adelantó."""
    changes = {"notified_at": now.isoformat()}
    if is_once(row.schedule):
        changes["status"] = "announced"  # no se repite: sale de la lista principal
    result = connection.execute(
        update(reminders)
        .where(
            reminders.c.id == row.id,
            reminders.c.status == "pending",
            reminders.c.notified_at == row.notified_at,  # None se traduce a IS NULL
        )
        .values(**changes)
    )
    return result.rowcount == 1
