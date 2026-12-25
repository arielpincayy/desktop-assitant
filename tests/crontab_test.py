"""Ejecutar: .venv/bin/python tests/crontab_test.py (SQLite en memoria)"""

import os
import sys
from datetime import datetime, timezone

os.environ.setdefault("POSTGRES_PASSWORD", "x")  # db.config la exige al importar
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from sqlalchemy import create_engine, insert, select

from db.crontab import claim, is_once, missed
from db.models import reminders

now = datetime(2026, 11, 10, 17, 0, tzinfo=timezone.utc)  # 12:00 en Guayaquil
due = missed("0 9 * * *", "America/Guayaquil", datetime(2026, 11, 9, 15, 0, tzinfo=timezone.utc), now)
assert due and (due.month, due.day, due.hour) == (11, 10, 9), due
assert missed("0 9 * * *", "America/Guayaquil", datetime(2026, 11, 10, 14, 30, tzinfo=timezone.utc), now) is None
assert is_once("30 17 10 11 *")
assert not is_once("0 9 * * *") and not is_once("0 9 * * 1,3") and not is_once("*/5 * * * *")

# Dos ejecuciones con la misma fila: solo una la anuncia.
engine = create_engine("sqlite://")
reminders.create(engine)
with engine.begin() as c:
    for schedule in ("0 9 * * *", "30 17 10 11 *"):
        c.execute(insert(reminders).values(user_id="u", title="t", schedule=schedule))
    daily, once = c.execute(select(reminders).order_by(reminders.c.id)).all()
    assert claim(c, daily, now) is True
    assert claim(c, daily, now) is False  # notified_at ya cambió
    assert claim(c, once, now) is True
    assert claim(c, once, now) is False  # ya no está pending
    assert c.execute(select(reminders.c.status).order_by(reminders.c.id)).scalars().all() == ["pending", "announced"]
print("ok")
