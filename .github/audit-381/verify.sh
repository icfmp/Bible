#!/usr/bin/env bash
set -euo pipefail

app=io.github.icfmp.Bible
mode=$1
candidate=$2
beta="$app//beta"
stable="$app//stable"
public=https://icfmp.github.io/Bible
origin=bible-alpha
test_origin=bible-381-local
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
  if [ "$operation" != read ]; then
    sed -n 's/^AUDIT_DATA //p' "$evidence/$label.log" > "$evidence/$label.json"
    test -s "$evidence/$label.json"
  fi
}

gpg_home="$work/test-key"
repo="$work/local-remote"
mkdir -m 700 "$gpg_home"
gpg --homedir "$gpg_home" --batch --pinentry-mode loopback --passphrase '' \
  --quick-generate-key 'Bible 381 disposable signing key <audit@example.invalid>' ed25519 sign 1d
trap 'gpgconf --homedir "$gpg_home" --kill all' EXIT
fingerprint=$(gpg --homedir "$gpg_home" --batch --with-colons --list-keys | awk -F: '$1=="fpr" {print $10}')
gpg --homedir "$gpg_home" --batch --export "$fingerprint" > "$work/test-public-key.gpg"
ostree --repo="$repo" init --mode=archive-z2
ostree --repo="$work/imported" init --mode=archive-z2
flatpak build-import-bundle "$work/imported" "$candidate/Bible-alpha.flatpak"
source_ref="app/$app/x86_64/master"
test "$(ostree --repo="$work/imported" refs)" = "$source_ref"
flatpak build-commit-from --src-repo="$work/imported" --src-ref="$source_ref" \
  --gpg-sign="$fingerprint" --gpg-homedir="$gpg_home" --no-update-summary \
  "$repo" "app/$app/x86_64/stable"
flatpak build-update-repo --gpg-sign="$fingerprint" --gpg-homedir="$gpg_home" "$repo"
local_commit=$(ostree --repo="$repo" rev-parse "app/$app/x86_64/stable")
flatpak remote-add --user --gpg-import="$work/test-public-key.gpg" "$test_origin" "file://$repo"
verify_remote "$test_origin"

install_candidate() {
  acquire flatpak install --user --noninteractive "$test_origin" "$stable"
  test "$(flatpak info --user --show-commit "$stable")" = "$local_commit"
  test "$(flatpak info --user --show-origin "$stable")" = "$test_origin"
  flatpak info --user "$stable" | tee "$evidence/local-stable.txt"
  grep -Eq 'Version:[[:space:]]+1\.0\.0$' "$evidence/local-stable.txt"
}

if [ "$mode" = clean ]; then
  install_candidate
  launch "$stable"
  download "$stable"
  snapshot "$stable" read clean-offline
  exit 0
fi
test "$mode" = migration

curl -fsSLo "$work/Bible.flatpakref" "$public/beta/Bible.flatpakref"
acquire flatpak install --user --noninteractive "$work/Bible.flatpakref"
flatpak info --user "$beta" | tee "$evidence/installed-beta.txt"
test "$(flatpak info --user --show-commit "$beta")" = "$AUDIT_BETA"
test "$(flatpak info --user --show-origin "$beta")" = "$origin"
verify_remote "$origin"
launch "$beta"
download "$beta"
snapshot "$beta" seed baseline
snapshot "$beta" check beta-reopen
cmp "$evidence/baseline.json" "$evidence/beta-reopen.json"

flatpak update --user --noninteractive "$beta" | tee "$evidence/automatic-update.txt"
test "$(flatpak info --user --show-commit "$beta")" = "$AUDIT_BETA"
test "$(flatpak info --user --show-origin "$beta")" = "$origin"
if flatpak info --user "$stable" >/dev/null 2>&1; then
  echo 'The beta update unexpectedly installed stable'; exit 1
fi
install_candidate
flatpak make-current --user "$app" stable
test "$(readlink "$FLATPAK_USER_DIR/app/$app/current")" = x86_64/stable
grep -Fq -- '--branch=stable' "$FLATPAK_USER_DIR/exports/share/applications/$app.desktop"
snapshot "$stable" candidate local-stable-reopen
cmp "$evidence/baseline.json" "$evidence/local-stable-reopen.json"

flatpak make-current --user "$app" beta
flatpak uninstall --user --noninteractive "$stable"
test "$(readlink "$FLATPAK_USER_DIR/app/$app/current")" = x86_64/beta
grep -Fq -- '--branch=beta' "$FLATPAK_USER_DIR/exports/share/applications/$app.desktop"
test "$(flatpak info --user --show-commit "$beta")" = "$AUDIT_BETA"
test "$(flatpak info --user --show-origin "$beta")" = "$origin"
flatpak info --user "$beta" | tee "$evidence/rollback-beta.txt"
snapshot "$beta" check rollback-reopen
cmp "$evidence/baseline.json" "$evidence/rollback-reopen.json"
echo 'Origin and branch changed explicitly, then rolled back. All five profile categories matched.'
