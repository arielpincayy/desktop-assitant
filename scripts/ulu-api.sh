#!/bin/sh
# Pone en marcha ULU según ULU_SERVER (idempotente):
#   localhost (por defecto) -> todos los contenedores en este PC.
#   otra cosa (IP, usuario@ip, alias SSH) -> túnel SSH a ese servidor.
# En ambos casos arranca aquí el worker de las tools. Log: ~/.local/state/ulu/api.log
set -u
cd "$(dirname "$0")/.."

[ -f .env ] && { set -a; . ./.env; set +a; }
SERVER="${ULU_SERVER:-localhost}"
API="${REMINDERS_API_URL:-http://localhost:8001}"
LOG="${XDG_STATE_HOME:-$HOME/.local/state}/ulu/api.log"
mkdir -p "$(dirname "$LOG")"
healthy() { curl -fs -m 2 "$API/health" >/dev/null 2>&1; }
fail() { echo "ULU: $1 (ver $LOG)." >&2; exit 1; }

case "$SERVER" in
localhost | 127.0.0.1)
  systemctl --user stop ulu-tunnel >/dev/null 2>&1
  docker compose up -d >>"$LOG" 2>&1 || fail "no se pudieron levantar los contenedores"
  # Modelo de embeddings de la memoria: solo se descarga la primera vez.
  nohup docker compose exec -T ollama sh -c \
    'ollama show embeddinggemma >/dev/null 2>&1 || ollama pull embeddinggemma' >>"$LOG" 2>&1 &
  ;;
*)
  title="ULU túnel $SERVER"
  if ! systemctl --user is-active --quiet ulu-tunnel ||
    [ "$(systemctl --user show ulu-tunnel -p Description --value)" != "$title" ]; then
    systemctl --user stop ulu-tunnel >/dev/null 2>&1
    systemctl --user reset-failed ulu-tunnel >/dev/null 2>&1
    # Los contenedores locales ocupan los mismos puertos; stop no borra datos.
    docker compose stop >>"$LOG" 2>&1
    systemd-run --user --unit=ulu-tunnel --description="$title" \
      -p Restart=always -p RestartSec=5 \
      ssh -N -o BatchMode=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 \
      -L 8001:127.0.0.1:8001 -L 5434:127.0.0.1:5434 \
      -L 6380:127.0.0.1:6380 -L 8888:127.0.0.1:8888 \
      "$SERVER" >>"$LOG" 2>&1 || fail "no se pudo abrir el túnel a $SERVER"
  fi
  ;;
esac

# flock evita workers duplicados.
nohup ./scripts/ulu-worker.sh >/dev/null 2>&1 &

for _ in $(seq 120); do
  healthy && exit 0
  sleep 0.5
done
fail "la API/agente no respondió a tiempo"
