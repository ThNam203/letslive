#!/usr/bin/env bash
# Starts the gateway with its real configs and checks which websites may call the
# API with a visitor's cookies: only our own. Needs Docker and curl.
#
# usage: deploy/scripts/check-cors.sh
set -euo pipefail

root="$(cd "$(dirname "$0")/../.." && pwd)"
envoy_dir="$root/deploy/base/gateway/envoy"
image="$(sed -n 's/^ *image: *\(envoyproxy\/envoy:.*\)$/\1/p' "$envoy_dir/deployment.yaml" | head -1)"
name="letslive-cors-check-$$"
work="$(mktemp -d)"
trap 'docker rm -f "$name-local" "$name-prod" "$name-staging" >/dev/null 2>&1 || true; rm -rf "$work"' EXIT
failed=0

# start <local|prod|staging>: run Envoy with $work/<name>.yaml
start() {
  chmod 755 "$work"
  chmod 644 "$work/$1.yaml"
  docker run -d --name "$name-$1" -p 127.0.0.1::8000 \
    -v "$work/$1.yaml:/etc/envoy/envoy.yaml:ro" "$image" \
    -c /etc/envoy/envoy.yaml --concurrency 1 --log-level error >/dev/null
}

# use <local|prod|staging>: wait for that Envoy and send the next requests to it
use() {
  url="http://$(docker port "$name-$1" 8000/tcp | head -1)"
  for _ in $(seq 20); do
    curl -s -o /dev/null -m 2 "$url/" && return
    sleep 1
  done
  echo "Envoy ($1) didn't start:" >&2
  docker logs "$name-$1" 2>&1 | tail -5 >&2
  exit 1
}

# allowed_origin <origin> <method>: the origin Envoy lets in, empty for none
allowed_origin() {
  curl -s -o /dev/null -D - -m 10 -X "$2" -H "Origin: $1" \
    -H "Access-Control-Request-Method: PUT" "$url/user/me" |
    tr -d '\r' | sed -n 's/^access-control-allow-origin: //p'
}

# expect allow|block <origin>...
expect() {
  local want="$1" origin method got
  shift
  for origin in "$@"; do
    for method in OPTIONS GET; do
      got="$(allowed_origin "$origin" "$method")"
      if [[ "$want" == allow && "$got" == "$origin" ]] || [[ "$want" == block && -z "$got" ]]; then
        echo "  ok    $want $origin ($method)"
      else
        echo "  WRONG $origin ($method): want $want, Envoy allowed '${got:-nothing}'"
        failed=1
      fi
    done
  done
}

# value <overlay> <name>: a setting from the overlay's public-urls
value() {
  sed -n "s/^ *- $2=//p" "$root/deploy/overlays/$1/kustomization.yaml"
}

# There is no Consul here. Asking this machine instead fails at once, where
# Consul's address would keep Envoy waiting.
sed 's/address: 172\.29\.0\.10/address: 127.0.0.1/' "$root/configs/envoy/envoy.yaml" > "$work/local.yaml"
start local
for overlay in prod staging; do
  # the script and values the gateway's init container uses
  PUBLIC_WEB_URL="$(value "$overlay" PUBLIC_WEB_URL)" PUBLIC_WEB_HOST="$(value "$overlay" PUBLIC_WEB_HOST)" \
    sh "$envoy_dir/render.sh" "$envoy_dir/envoy.yaml" "$work/$overlay.yaml"
  start "$overlay"
done

echo "local development (configs/envoy/envoy.yaml)"
use local
expect allow http://localhost:5000 http://localhost:3000 http://127.0.0.1:5000 http://192.168.1.20:5000
expect block https://evil.example http://localhost.evil.example http://192.168.1.20.evil.example null

for overlay in prod staging; do
  echo "$overlay (deploy/overlays/$overlay)"
  web="$(value "$overlay" PUBLIC_WEB_URL)"
  host="$(value "$overlay" PUBLIC_WEB_HOST)"
  use "$overlay"
  expect allow "$web" "https://www.$host"
  expect block https://evil.example "$web.evil.example" "https://evil-$host" "http://$host" http://localhost:5000 null
done

exit $failed
