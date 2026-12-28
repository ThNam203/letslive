#!/usr/bin/env bash
# Pins images in an overlay's kustomization.yaml to a tag, e.g. the commit SHA
# CI just published. Argo CD deploys whatever this file says.
#
# usage: deploy/scripts/pin-images.sh <overlay dir> <tag> <service>...
#   deploy/scripts/pin-images.sh deploy/overlays/prod 3f2c... auth vod web
#
# Services without an entry in the overlay's `images:` list (configserver) are
# skipped. Prints what changed; exits 0 when nothing did.
set -euo pipefail

overlay="${1:?overlay dir}"
tag="${2:?tag}"
shift 2
file="$overlay/kustomization.yaml"
[[ -f "$file" ]] || { echo "no $file" >&2; exit 1; }

for svc in "$@"; do
  image="sen1or/letslive-$svc"
  if ! grep -qx "  - name: $image" "$file"; then
    echo "skip $svc (not in $file)"
    continue
  fi
  tmp="$(mktemp)"
  # the line after "- name: <image>" is its newTag
  awk -v img="  - name: $image" -v tag="$tag" '
    pin { sub(/newTag: .*/, "newTag: " tag); pin = 0 }
    $0 == img { pin = 1 }
    { print }
  ' "$file" > "$tmp"
  if cmp -s "$file" "$tmp"; then
    rm -f "$tmp"
    echo "unchanged $svc"
  else
    mv "$tmp" "$file"
    echo "pinned $svc -> $tag"
  fi
done
