#!/usr/bin/env bash
# Validate Kubernetes manifests and the local deploy script.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

bash -n "$ROOT/scripts/deploy-k8s.sh"
bash -n "$ROOT/scripts/validate-k8s.sh"

if command -v kubectl >/dev/null 2>&1; then
  kubectl apply --dry-run=client --validate=false -f "$ROOT/k8s/safemigrate.yaml" >/dev/null
else
  echo "kubectl is required to validate Kubernetes manifests." >&2
  exit 1
fi

echo "Kubernetes manifests and deploy script are valid."
