#!/usr/bin/env bash
set -euo pipefail

source_dir=$1
test "$(git -C "$source_dir" rev-parse HEAD)" = "$AUDIT_SOURCE"
work="$RUNNER_TEMP/audit-build"
evidence="$work/evidence"
mkdir -p "$evidence"
export FLATPAK_USER_DIR="$work/flatpak"
manifest="$source_dir/packaging/io.github.icfmp.Bible.json"

sudo apt-get update
sudo apt-get install -y --no-install-recommends flatpak flatpak-builder ostree appstream desktop-file-utils gettext elfutils
flatpak --version
flatpak-builder --version
appstreamcli --version
flatpak remote-add --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak remote-info --user flathub org.gnome.Platform//49 | tee "$evidence/runtime.txt"
flatpak remote-info --user flathub org.gnome.Sdk//49 | tee "$evidence/sdk.txt"
flatpak install --user --noninteractive flathub org.gnome.Platform//49
if ! LC_ALL=C flatpak install --user --noninteractive flathub org.gnome.Sdk//49 2>&1 | tee "$evidence/sdk-install.txt"; then
  grep -Fq 'Server returned HTTP 503' "$evidence/sdk-install.txt"
  flatpak install --user --noninteractive --no-static-deltas flathub org.gnome.Sdk//49
fi

(cd "$source_dir" && python3 -m tools.localization build --share "$work/localized-share")
appstreamcli validate --no-net --pedantic "$work/localized-share/metainfo/io.github.icfmp.Bible.metainfo.xml" | tee "$evidence/appstream.txt"
desktop-file-validate "$work/localized-share/applications/io.github.icfmp.Bible.desktop" | tee "$evidence/desktop.txt"

flatpak-builder --user --download-only --disable-rofiles-fuse \
  --state-dir="$work/state" "$work/build" "$manifest" 2>&1 | tee "$evidence/prefetch.txt"
sudo --preserve-env=FLATPAK_USER_DIR unshare --net runuser -u "$(id -un)" -- \
  bash "$GITHUB_WORKSPACE/.github/audit-379/build-offline.sh" "$work" "$manifest" \
  2>&1 | tee "$evidence/offline-build.txt"
ostree --repo="$work/repo" refs | tee "$evidence/refs.txt"

flatpak install --user --noninteractive flathub org.flatpak.Builder
flatpak info --user org.flatpak.Builder | tee "$evidence/linter-version.txt"
lint() {
  local check=$1 target=$2 status=0
  flatpak run --user --filesystem="$source_dir":ro --filesystem="$work":ro \
    --command=flatpak-builder-lint org.flatpak.Builder "$check" "$target" \
    2>&1 | tee "$evidence/lint-$check.txt" || status=$?
  printf '%s exit status: %d\n' "$check" "$status" | tee -a "$evidence/linter-status.txt"
}
lint manifest "$manifest"
lint repo "$work/repo"
