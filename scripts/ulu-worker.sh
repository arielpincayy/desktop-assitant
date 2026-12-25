#!/bin/sh
# Ejecuta las tools de ULU en segundo plano (Celery + Redis).
# Log: ~/.local/state/ulu/worker.log
set -u
cd "$(dirname "$0")/.."
[ -f .env ] && { set -a; . ./.env; set +a; }
LOG="${XDG_STATE_HOME:-$HOME/.local/state}/ulu/worker.log"
mkdir -p "$(dirname "$LOG")"
# Hilos: las tools son I/O y comparten el estado de sesión de los CLIs.
exec flock -n "$LOG.lock" .venv/bin/celery -A agent.tasks worker \
  --pool=threads --concurrency=4 --loglevel=INFO >>"$LOG" 2>&1
