#!/usr/bin/env bash
# Validate Kubernetes manifests and the local deploy script.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

bash -n "$ROOT/scripts/deploy-k8s.sh"
bash -n "$ROOT/scripts/validate-k8s.sh"

if command -v kubectl >/dev/null 2>&1 && kubectl cluster-info >/dev/null 2>&1; then
  kubectl apply --dry-run=client -f "$ROOT/k8s/safemigrate.yaml" >/dev/null
elif command -v ruby >/dev/null 2>&1; then
  ruby -ryaml -e '
    docs = YAML.load_stream(File.read(ARGV[0])).compact
    abort("Kubernetes manifest is empty") if docs.empty?
    docs.each do |doc|
      abort("Kubernetes manifest is missing apiVersion/kind/name") unless doc.is_a?(Hash) && doc["apiVersion"] && doc["kind"] && doc.dig("metadata", "name")
    end
  ' "$ROOT/k8s/safemigrate.yaml"
else
  echo "kubectl with a cluster, or ruby, is required to validate Kubernetes manifests." >&2
  exit 1
fi

echo "Kubernetes manifests and deploy script are valid."
