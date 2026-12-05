#!/usr/bin/env bash
set -euo pipefail

work=$1
manifest=$2
test "$(wc -l </proc/net/route)" -eq 1
echo 'Network namespace has no IPv4 routes'
flatpak info --user org.gnome.Sdk//49
flatpak-builder --user --force-clean --disable-download --disable-rofiles-fuse \
  --state-dir="$work/state" --repo="$work/repo" "$work/build" "$manifest"
