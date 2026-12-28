#!/usr/bin/env bash
# Copies the files Kubernetes shares with docker compose into deploy/base, so
# they keep one source of truth while both run:
#   - the Envoy config (routes from configs/envoy/envoy.yaml, cluster DNS for k8s)
#   - the Postgres init SQL, the observability configs, the OpenAPI specs
#
# usage: deploy/scripts/generate.sh          regenerate
#        deploy/scripts/generate.sh --check  fail if a generated file is stale (CI)
set -euo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
base="$root/deploy/base"
check=false
[[ "${1:-}" == "--check" ]] && check=true

out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT

# "target (relative to deploy/base)|source"; plain pairs so macOS's bash 3.2 runs it
python3 "$root/deploy/scripts/envoy_k8s.py" "$root/configs/envoy/envoy.yaml" "$out/envoy.yaml"
pairs=(
  "gateway/envoy/envoy.yaml|$out/envoy.yaml"
  "data/postgres/initdb/01-create-dbs.sql|$root/docker-entrypoint-initdb.d/01-create-dbs.sql"
  "observability/otel-collector/config.yaml|$root/configs/otel-collector-config.yaml"
  "observability/tempo/tempo.yaml|$root/configs/tempo.yaml"
  "observability/loki/loki.yaml|$root/configs/loki.yaml"
)
for svc in auth chat realtime user livestream; do
  pairs+=("tools/api-docs/specs/$svc.yaml|$root/backend/$svc/docs/openapi.yaml")
done

stale=()
for pair in "${pairs[@]}"; do
  target="${pair%%|*}"
  src="${pair#*|}"
  dst="$base/$target"
  if $check; then
    cmp -s "$src" "$dst" || stale+=("$target")
  else
    mkdir -p "$(dirname "$dst")"
    cp "$src" "$dst"
  fi
done

if $check; then
  if [ ${#stale[@]} -gt 0 ]; then
    printf 'stale generated files (run deploy/scripts/generate.sh):\n' >&2
    printf '  deploy/base/%s\n' "${stale[@]}" >&2
    exit 1
  fi
  echo "generated files are up to date"
else
  echo "generated ${#pairs[@]} files under deploy/base"
fi
