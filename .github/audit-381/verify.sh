#!/usr/bin/env bash
set -euo pipefail

app=io.github.icfmp.Bible
beta="$app//beta"
stable="$app//stable"
public=https://icfmp.github.io/Bible
origin=bible-alpha
work="$RUNNER_TEMP/validate-381"
evidence="$work/evidence"
driver="$GITHUB_WORKSPACE/.github/audit-381/installed.py"
profile="$HOME/.var/app/$app/data/bible"
mkdir -p "$evidence"
export FLATPAK_USER_DIR="$work/flatpak"
export LANGUAGE=en_US
test ! -e "$HOME/.var/app/$app"

sudo apt-get update
sudo apt-get install -y --no-install-recommends flatpak ostree xvfb xauth xdotool dbus-x11 \
  xdg-desktop-portal xdg-desktop-portal-gtk fuse3
flatpak --version
flatpak remote-add --user flathub https://dl.flathub.org/repo/flathub.flatpakrepo
acquire() {
  python3 -c 'import sys; from tools.check_flatpak_channel import acquire; acquire(*sys.argv[1:])' "$@"
}

verify_remote() {
  local setting
  for setting in gpg-verify gpg-verify-summary; do
    test "$(ostree --repo="$FLATPAK_USER_DIR/repo" config get "remote \"$1\".$setting")" = true
  done
}

run_gui() {
  local runtime_dir
  runtime_dir=$(mktemp -d "$work/gui-runtime.XXXXXX")
  XDG_RUNTIME_DIR="$runtime_dir" xvfb-run -a dbus-run-session -- "$@"
}

launch() {
  run_gui bash -euo pipefail -c '
    flatpak run --user --env=GSK_RENDERER=cairo --env=GTK_A11Y=none "$1" &
    launcher=$!
    trap '\''flatpak kill io.github.icfmp.Bible 2>/dev/null || true'\'' EXIT
    timeout 30s xdotool search --sync --onlyvisible --name Bible >/dev/null
    kill -0 "$launcher"
    echo "Default installed command for $1 opened an X11 GTK window"
  ' bash "$1" 2>&1 | tee "$evidence/default-launch.txt"
  test -d "$profile"
}

download() {
  flatpak run --user --env=PYTHONPATH=/app/lib/bible-python --command=python3 \
    "$1" - download < "$driver" | tee "$evidence/download.txt"
}

snapshot() {
  local app_ref=$1 operation=$2 label=$3
  run_gui flatpak run --user --unshare=network \
    --env=GSK_RENDERER=cairo --env=GTK_A11Y=none --env=PYTHONPATH=/app/lib/bible-python \
    --command=python3 "$app_ref" - "$operation" < "$driver" \
    2>&1 | tee "$evidence/$label.log"
  sed -n 's/^AUDIT_DATA //p' "$evidence/$label.log" > "$evidence/$label.json"
  test -s "$evidence/$label.json"
}

curl -fsSL --retry 2 "$public/stable/provenance.json" -o "$evidence/stable-provenance.json"
stable_commit=$(python3 - "$evidence/stable-provenance.json" <<'PY'
import json, os, sys
with open(sys.argv[1]) as stream:
    receipt = json.load(stream)
assert receipt['source_commit'] == os.environ['AUDIT_SOURCE']
assert receipt['ci_run'] == os.environ['AUDIT_BUILD_RUN']
assert receipt['ref'] == 'app/io.github.icfmp.Bible/x86_64/stable'
assert receipt['signing_fingerprint'] == '47A17230403EA4953745E6E020EB9FFCCECAFD8F'
print(receipt['flatpak_commit'])
PY
)
curl -fsSL --retry 2 "$public/beta/Bible.flatpakref" -o "$work/Bible-beta.flatpakref"
acquire flatpak install --user --noninteractive "$work/Bible-beta.flatpakref"
flatpak info --user "$beta" | tee "$evidence/installed-beta.txt"
test "$(flatpak info --user --show-commit "$beta")" = "$AUDIT_BETA"
test "$(flatpak info --user --show-origin "$beta")" = "$origin"
verify_remote "$origin"
launch "$beta"
download "$beta"
snapshot "$beta" seed baseline
snapshot "$beta" check beta-reopen
cmp "$evidence/baseline.json" "$evidence/beta-reopen.json"

acquire flatpak update --user --noninteractive "$beta" | tee "$evidence/automatic-update.txt"
test "$(flatpak info --user --show-commit "$beta")" = "$AUDIT_BETA"
test "$(flatpak info --user --show-origin "$beta")" = "$origin"
if flatpak info --user "$stable" >/dev/null 2>&1; then
  echo 'The beta update unexpectedly installed stable'; exit 1
fi
curl -fsSL --retry 2 "$public/stable/Bible.flatpakref" -o "$work/Bible-stable.flatpakref"
acquire flatpak install --user --noninteractive "$work/Bible-stable.flatpakref"
test "$(flatpak info --user --show-commit "$stable")" = "$stable_commit"
test "$(flatpak info --user --show-origin "$stable")" = "$origin"
verify_remote "$origin"
flatpak info --user "$stable" | tee "$evidence/public-stable.txt"
grep -Eq 'Version:[[:space:]]+1\.0\.0$' "$evidence/public-stable.txt"
flatpak make-current --user "$app" stable
test "$(readlink "$FLATPAK_USER_DIR/app/$app/current")" = x86_64/stable
grep -Fq -- '--branch=stable' "$FLATPAK_USER_DIR/exports/share/applications/$app.desktop"
snapshot "$stable" check public-stable-reopen
cmp "$evidence/baseline.json" "$evidence/public-stable-reopen.json"

flatpak make-current --user "$app" beta
flatpak uninstall --user --noninteractive "$stable"
test "$(readlink "$FLATPAK_USER_DIR/app/$app/current")" = x86_64/beta
grep -Fq -- '--branch=beta' "$FLATPAK_USER_DIR/exports/share/applications/$app.desktop"
test "$(flatpak info --user --show-commit "$beta")" = "$AUDIT_BETA"
test "$(flatpak info --user --show-origin "$beta")" = "$origin"
flatpak info --user "$beta" | tee "$evidence/rollback-beta.txt"
snapshot "$beta" check rollback-reopen
cmp "$evidence/baseline.json" "$evidence/rollback-reopen.json"
echo 'Public signed beta-to-stable switch and rollback passed with all five profile categories preserved.'
