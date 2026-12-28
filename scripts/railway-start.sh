#!/usr/bin/env sh
# Start one SafeMigrate Railway/container process on $PORT.
set -eu

SERVICE="${SAFEMIGRATE_SERVICE:-api}"
PORT="${PORT:-8000}"
UVICORN="${UVICORN_BIN:-/app/.venv/bin/uvicorn}"

if [ ! -x "$UVICORN" ]; then
  UVICORN="$(command -v uvicorn)"
fi

case "$SERVICE" in
  api)
    exec "$UVICORN" carrer_agent.api.app:app --host 0.0.0.0 --port "$PORT"
    ;;
  agency-a2a)
    exec "$UVICORN" carrer_agent.a2a_server:agency_a2a_app --host 0.0.0.0 --port "$PORT"
    ;;
  flight-a2a)
    exec "$UVICORN" carrer_agent.a2a_server:flight_a2a_app --host 0.0.0.0 --port "$PORT"
    ;;
  coordinator-a2a)
    exec "$UVICORN" carrer_agent.a2a_server:safemigrate_a2a_app --host 0.0.0.0 --port "$PORT"
    ;;
  telegram)
    exec /app/.venv/bin/safemigrate-telegram
    ;;
  *)
    echo "Unknown SAFEMIGRATE_SERVICE=$SERVICE" >&2
    exit 1
    ;;
esac
