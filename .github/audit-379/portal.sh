#!/usr/bin/env bash
set -euo pipefail

evidence=$1
target=$2
app_ref=$3
driver=$4

export XDG_CURRENT_DESKTOP=GTK
dbus-update-activation-environment DISPLAY XAUTHORITY XDG_CURRENT_DESKTOP
test -c /dev/fuse
gdbus call --session --dest org.freedesktop.portal.Documents \
  --object-path /org/freedesktop/portal/documents \
  --method org.freedesktop.portal.Documents.GetMountPoint
dbus-monitor --session "type='method_call',interface='org.freedesktop.portal.FileChooser'" \
  > "$evidence/file-portal-dbus.txt" &
monitor=$!
trap 'kill "$monitor" 2>/dev/null || true' EXIT
flatpak run --user --unshare=network --env=GSK_RENDERER=cairo --env=GTK_A11Y=none \
  --env=GTK_USE_PORTAL=1 --env=PYTHONPATH=/app/lib/bible-python --command=python3 \
  "$app_ref" - portal < "$driver" > "$evidence/file-portal-app.txt" 2>&1 &
bible_pid=$!
window=$(timeout 28s xdotool search --sync --onlyvisible --name 'Export a backup' | head -1)
xdotool windowfocus --sync "$window"
xdotool key --clearmodifiers ctrl+l
xdotool type --clearmodifiers "$target"
xdotool key --clearmodifiers Return
if ! wait "$bible_pid"; then
  cat "$evidence/file-portal-app.txt"
  exit 1
fi
grep -Fq 'Backup exported.' "$evidence/file-portal-app.txt"
grep -Fq 'member=SaveFile' "$evidence/file-portal-dbus.txt"
test -s "$target"
python3 - "$target" <<'PY'
import json
from pathlib import Path
import sys
backup = json.loads(Path(sys.argv[1]).read_text())
assert 'Audit 379 disposable note' in str(backup)
assert 'John.1.1' in str(backup) and 'green' in str(backup)
print('FileChooser SaveFile portal produced a backup outside the app profile')
PY
