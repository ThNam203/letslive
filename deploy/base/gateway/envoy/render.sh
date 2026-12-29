#!/bin/sh
# Fills this deployment's web address into Envoy's config, which can't read
# environment variables itself. Stops if a value is missing or left over.
#
# usage: render.sh <envoy.yaml with placeholders> <output>
set -eu

sed -e "s|\${PUBLIC_WEB_URL}|${PUBLIC_WEB_URL:?}|g" \
  -e "s|\${PUBLIC_WEB_HOST}|${PUBLIC_WEB_HOST:?}|g" "$1" > "$2"

if grep -n '\${PUBLIC_' "$2"; then
  echo "render.sh: unknown placeholder in $1" >&2
  exit 1
fi
