#!/usr/bin/env bash
# One-command local Kubernetes deploy for SafeMigrate + UI.
# Usage: ./scripts/deploy-k8s.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
UI_ROOT="${SAFEMIGRATE_UI_ROOT:-/Users/kavix/Desktop/safemigrate-ui}"
NS=safemigrate
BACKEND_ENV="$ROOT/.env"
UI_ENV="$UI_ROOT/.env.local"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing required command: $1" >&2; exit 1; }; }
need kubectl
need docker
need python3

[[ -f "$BACKEND_ENV" ]] || { echo "Missing backend env file: $BACKEND_ENV" >&2; exit 1; }
[[ -f "$UI_ENV" ]] || { echo "Missing UI env file: $UI_ENV" >&2; exit 1; }
[[ -d "$UI_ROOT" ]] || { echo "Missing UI repo: $UI_ROOT" >&2; exit 1; }
kubectl cluster-info >/dev/null

echo "Building SafeMigrate images..."
docker build -t safemigrate:k8s "$ROOT"
docker build -t safemigrate-ui:k8s "$UI_ROOT"

kubectl get namespace "$NS" >/dev/null 2>&1 || kubectl create namespace "$NS"

if ! kubectl -n "$NS" get secret safemigrate-db >/dev/null 2>&1; then
  DB_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  kubectl -n "$NS" create secret generic safemigrate-db \
    --from-literal=password="$DB_PASSWORD" \
    --from-literal=url="postgresql+psycopg://safemigrate:${DB_PASSWORD}@postgres:5432/safemigrate"
fi

TMPDIR_SECRETS="$(mktemp -d)"
chmod 700 "$TMPDIR_SECRETS"
cleanup() { rm -rf "$TMPDIR_SECRETS"; }
trap cleanup EXIT

python3 - "$BACKEND_ENV" "$UI_ENV" "$TMPDIR_SECRETS" <<'PY'
import sys
from pathlib import Path

backend_env, ui_env, out_dir = map(Path, sys.argv[1:])

def load(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values

backend = load(backend_env)
ui = load(ui_env)
for key in (
    "THUNDERID_SAFEMIGRATE_API_CLIENT_ID",
    "THUNDERID_SAFEMIGRATE_API_CLIENT_SECRET",
    "THUNDERID_ENABLED",
    "THUNDERID_API_AUDIENCE",
):
    if backend.get(key) and not ui.get(key):
        ui[key] = backend[key]
ui.pop("SAFEMIGRATE_BACKEND_ENV_FILE", None)
ui["SAFEMIGRATE_BACKEND_URL"] = "http://safemigrate-api:8000"
ui["THUNDERID_INTERNAL_URL"] = "https://host.docker.internal:8090"
ui["THUNDERID_BASE_URL"] = ui.get("THUNDERID_BASE_URL") or "https://localhost:8090"

def dump(path: Path, values: dict[str, str]) -> None:
    path.write_text("".join(f"{key}={value}\n" for key, value in values.items() if value != ""))

dump(out_dir / "backend.env", backend)
dump(out_dir / "ui.env", ui)
PY

kubectl -n "$NS" create secret generic safemigrate-backend \
  --from-env-file="$TMPDIR_SECRETS/backend.env" \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n "$NS" create secret generic safemigrate-ui \
  --from-env-file="$TMPDIR_SECRETS/ui.env" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "Applying Kubernetes manifests..."
kubectl apply -f "$ROOT/k8s/safemigrate.yaml"

echo "Waiting for pods..."
kubectl -n "$NS" rollout status deploy/postgres --timeout=180s
kubectl -n "$NS" rollout status deploy/safemigrate-a2a --timeout=180s
kubectl -n "$NS" rollout status deploy/safemigrate-flight-a2a --timeout=180s
kubectl -n "$NS" rollout status deploy/safemigrate-coordinator-a2a --timeout=180s
kubectl -n "$NS" rollout status deploy/safemigrate-api --timeout=180s
kubectl -n "$NS" rollout status deploy/safemigrate-ui --timeout=180s

if lsof -nP -iTCP:3000 -sTCP:LISTEN >/dev/null 2>&1; then
  echo "SafeMigrate is running in Kubernetes."
  echo "Port 3000 is already in use, so start a forward with:"
  echo "kubectl -n safemigrate port-forward svc/safemigrate-ui 3000:3000"
else
  echo "Forwarding UI to http://localhost:3000 ..."
  kubectl -n "$NS" port-forward svc/safemigrate-ui 3000:3000 >/tmp/safemigrate-k8s-ui-forward.log 2>&1 &
  echo $! >/tmp/safemigrate-k8s-ui-forward.pid
  for _ in $(seq 1 30); do
    if curl -fsS -o /dev/null --max-time 2 http://127.0.0.1:3000; then
      break
    fi
    sleep 1
  done
fi

echo "Open http://localhost:3000"
echo "ThunderID stays on https://localhost:8090"
