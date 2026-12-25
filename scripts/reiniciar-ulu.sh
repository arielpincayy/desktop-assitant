#!/bin/sh
# Reinicia ULU sin borrar la base de datos y aplica el ULU_SERVER actual.
# Con servidor remoto reinicia solo el túnel y el worker de este PC.
# Uso: ./scripts/reiniciar-ulu.sh
set -u
cd "$(dirname "$0")/.."
ROOT=$(pwd -P)
[ -f .env ] && { set -a; . ./.env; set +a; }
LOG="${XDG_STATE_HOME:-$HOME/.local/state}/ulu/api.log"
mkdir -p "$(dirname "$LOG")"

stop() {
  pattern=$1
  for pid in $(pgrep -f "$pattern" 2>/dev/null); do
    [ "$(readlink -f "/proc/$pid/cwd" 2>/dev/null)" = "$ROOT" ] || continue
    kill "$pid" 2>/dev/null || true
  done
}

echo "ULU: deteniendo worker y túnel..."
stop '\.venv/bin/python main\.py'  # procesos de la versión sin contenedores
stop 'telegram_bot\.py'
stop 'celery.*agent\.tasks'
# Un worker con tareas en curso tarda en apagarse y su flock impediría arrancar otro.
for _ in $(seq 20); do pgrep -f 'celery.*agent\.tasks' >/dev/null || break; sleep 0.5; done
pgrep -f 'celery.*agent\.tasks' >/dev/null && pkill -9 -f 'celery.*agent\.tasks'
sleep 1

systemctl --user stop ulu-tunnel >/dev/null 2>&1

case "${ULU_SERVER:-localhost}" in
localhost | 127.0.0.1)
  echo "ULU: reconstruyendo y reiniciando los contenedores..."
  docker compose build >>"$LOG" 2>&1 || { echo "ULU: no se pudo construir la imagen (ver $LOG)." >&2; exit 1; }
  docker compose stop >>"$LOG" 2>&1
  ;;
esac

./scripts/ulu-api.sh || exit 1

echo "ULU: listo. Cierra y reabre la ventana de recordatorios para cargar cambios de UI."
