"""Ejecutar: .venv/bin/python tests/mascota_cola_test.py"""

import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("POSTGRES_PASSWORD", "x")  # db.config la exige al importar
os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp()

import recordar

events = []


def fake_run(cmd, **_):
    events.append("abre")
    time.sleep(0.2)
    events.append("cierra")


recordar.subprocess.run = fake_run
threads = [threading.Thread(target=recordar.mascota, args=(m,)) for m in ("uno", "dos")]
for t in threads:
    t.start()
for t in threads:
    t.join()
assert events == ["abre", "cierra", "abre", "cierra"], events  # nunca dos a la vez
print("ok")
