#!/usr/bin/env bash
set -euo pipefail

work=$1
manifest=$2
test "$(wc -l </proc/net/route)" -le 1
test "$(awk -F: 'NR > 2 {print $1}' /proc/net/dev | xargs)" = lo
echo 'Network namespace has only loopback and no IPv4 routes'
flatpak info --user org.gnome.Sdk//49
flatpak-builder --user --force-clean --disable-download --disable-rofiles-fuse \
  --state-dir="$work/state" --repo="$work/repo" "$work/build" "$manifest"
