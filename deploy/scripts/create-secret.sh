#!/usr/bin/env bash
# Creates (or updates) the letslive-secrets Secret in a namespace from an env
# file, e.g. the .env the deploy job writes. Run it on the cluster host so the
# values never leave it; nothing here is committed.
#
# usage: deploy/scripts/create-secret.sh <namespace> <env-file>
set -euo pipefail

ns="${1:?namespace}"
env_file="${2:?env file}"

kubectl get namespace "$ns" >/dev/null 2>&1 || kubectl create namespace "$ns"
kubectl -n "$ns" create secret generic letslive-secrets \
  --from-env-file="$env_file" \
  --dry-run=client -o yaml | kubectl apply -f -
echo "letslive-secrets applied in namespace $ns ($(grep -cE '^[A-Z_]+=' "$env_file") keys)"
