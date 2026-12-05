#!/usr/bin/env bash
set -euo pipefail

app=io.github.icfmp.Bible
beta="$app//beta"
stable="$app//stable"
public=https://icfmp.github.io/Bible
origin=bible-alpha
test_origin=bible-379-local
work="$RUNNER_TEMP/audit-install"
evidence="$work/evidence"
driver="$GITHUB_WORKSPACE/.github/audit-379/installed.py"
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
curl -fsSLo "$work/Bible.flatpakref" "$public/beta/Bible.flatpakref"
python3 -c 'import sys; from tools.check_flatpak_channel import acquire; acquire(*sys.argv[1:])' \
  flatpak install --user --noninteractive "$work/Bible.flatpakref"
flatpak info --user "$beta" | tee "$evidence/installed-beta.txt"
flatpak info --user --show-permissions "$beta" | tee "$evidence/permissions.txt"
test "$(flatpak info --user --show-commit "$beta")" = "$AUDIT_BETA"
test "$(flatpak info --user --show-origin "$beta")" = "$origin"
for setting in gpg-verify gpg-verify-summary; do
  test "$(ostree --repo="$FLATPAK_USER_DIR/repo" config get "remote \"$origin\".$setting")" = true
done

run_gui() {
  local runtime_dir
  runtime_dir=$(mktemp -d "$work/gui-runtime.XXXXXX")
  XDG_RUNTIME_DIR="$runtime_dir" xvfb-run -a dbus-run-session -- "$@"
}

run_gui bash -euo pipefail -c '
  flatpak run --user --env=GSK_RENDERER=cairo --env=GTK_A11Y=none "$1" &
  launcher=$!
  trap '\''flatpak kill io.github.icfmp.Bible 2>/dev/null || true'\'' EXIT
  timeout 30s xdotool search --sync --onlyvisible --name Bible >/dev/null
  kill -0 "$launcher"
  echo "Default installed Bible command opened an X11 GTK window"
' bash "$beta" 2>&1 | tee "$evidence/default-launch.txt"
test -d "$profile"

flatpak run --user --env=PYTHONPATH=/app/lib/bible-python --command=python3 \
  "$beta" - download < "$driver" | tee "$evidence/download.txt"

snapshot() {
  local app_ref=$1 operation=$2 label=$3
  run_gui flatpak run --user --unshare=network \
    --env=GSK_RENDERER=cairo --env=GTK_A11Y=none --env=PYTHONPATH=/app/lib/bible-python \
    --command=python3 "$app_ref" - "$operation" < "$driver" \
    2>&1 | tee "$evidence/$label.log"
  sed -n 's/^AUDIT_DATA //p' "$evidence/$label.log" > "$evidence/$label.json"
  test -s "$evidence/$label.json"
}
snapshot "$beta" seed baseline
snapshot "$beta" check beta-reopen
cmp "$evidence/baseline.json" "$evidence/beta-reopen.json"

mkdir "$work/host-export"
portal_status=0
run_gui bash "$GITHUB_WORKSPACE/.github/audit-379/portal.sh" \
  "$evidence" "$work/host-export/Bible-annotations.json" "$beta" "$driver" \
  2>&1 | tee "$evidence/file-portal-test.txt" || portal_status=$?
printf 'Portal exit status: %s\n' "$portal_status" | tee "$evidence/file-portal-status.txt"

gpg_home="$work/test-key"
repo="$work/local-remote"
mkdir -m 700 "$gpg_home"
gpg --homedir "$gpg_home" --batch --pinentry-mode loopback --passphrase '' \
  --quick-generate-key 'Bible audit 379 disposable signing key <audit@example.invalid>' ed25519 sign 1d
fingerprint=$(gpg --homedir "$gpg_home" --batch --with-colons --list-keys | awk -F: '$1=="fpr" {print $10}')
gpg --homedir "$gpg_home" --batch --export "$fingerprint" > "$work/test-public-key.gpg"
ostree --repo="$repo" init --mode=archive-z2
flatpak build-commit-from --src-repo="$FLATPAK_USER_DIR/repo" --src-ref="$AUDIT_BETA" \
  --gpg-sign="$fingerprint" --gpg-homedir="$gpg_home" --no-update-summary \
  "$repo" "app/$app/x86_64/stable"
flatpak build-update-repo --gpg-sign="$fingerprint" --gpg-homedir="$gpg_home" "$repo"
local_commit=$(ostree --repo="$repo" rev-parse "app/$app/x86_64/stable")
flatpak remote-add --user --gpg-import="$work/test-public-key.gpg" "$test_origin" "file://$repo"
for setting in gpg-verify gpg-verify-summary; do
  test "$(ostree --repo="$FLATPAK_USER_DIR/repo" config get "remote \"$test_origin\".$setting")" = true
done

flatpak update --user --noninteractive "$beta" | tee "$evidence/automatic-update.txt"
test "$(flatpak info --user --show-commit "$beta")" = "$AUDIT_BETA"
test "$(flatpak info --user --show-origin "$beta")" = "$origin"
if flatpak info --user "$stable" >/dev/null 2>&1; then
  echo 'The beta update unexpectedly installed stable'; exit 1
fi
flatpak install --user --noninteractive "$test_origin" "$stable"
flatpak make-current --user "$app" stable
test "$(readlink "$FLATPAK_USER_DIR/app/$app/current")" = x86_64/stable
grep -Fq -- '--branch=stable' "$FLATPAK_USER_DIR/exports/share/applications/$app.desktop"
test "$(flatpak info --user --show-commit "$stable")" = "$local_commit"
test "$(flatpak info --user --show-origin "$stable")" = "$test_origin"
flatpak info --user "$stable" | tee "$evidence/local-stable.txt"
snapshot "$stable" check local-stable-reopen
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
gpgconf --homedir "$gpg_home" --kill all
