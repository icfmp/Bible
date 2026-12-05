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
  "type='signal',interface='org.freedesktop.portal.Request',member='Response'" \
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
xdotool sleep 0.2 key --clearmodifiers ctrl+a
xdotool type --clearmodifiers "$target"
xdotool key --clearmodifiers Return
if ! wait "$bible_pid"; then
  cat "$evidence/file-portal-app.txt"
  exit 1
fi
grep -Fq 'Backup exported.' "$evidence/file-portal-app.txt"
grep -Fq 'member=SaveFile' "$evidence/file-portal-dbus.txt"
python3 - "$target" "$evidence/file-portal-dbus.txt" <<'PY'
import ast
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

target = Path(sys.argv[1])
trace = Path(sys.argv[2]).read_text()
assert 'member=Response' in trace and 'uint32 0' in trace, trace
uris = re.findall(r'string "(file://[^"]+)"', trace)
assert uris, trace
portal_path = Path(unquote(urlsplit(uris[-1]).path))
candidates = [target, portal_path]
if 'doc' in portal_path.parts:
    suffix = PurePosixPath(*portal_path.parts[portal_path.parts.index('doc') + 1:])
    candidates.append(Path(os.environ['XDG_RUNTIME_DIR']) / 'doc' / suffix)
    info = subprocess.check_output([
        'gdbus', 'call', '--session', '--dest', 'org.freedesktop.portal.Documents',
        '--object-path', '/org/freedesktop/portal/documents',
        '--method', 'org.freedesktop.portal.Documents.Info', suffix.parts[0],
    ], text=True).strip()
    quoted_path = re.match(r"\((b'(?:[^'\\]|\\.)*'),", info)
    assert quoted_path, info
    origin = Path(os.fsdecode(ast.literal_eval(quoted_path[1]).rstrip(b'\0')))
    candidates.insert(0, origin)
    print(f'Document portal resolved the host destination: {origin}')
for path in candidates:
    if path.is_file() and path.stat().st_size:
        backup = json.loads(path.read_text())
        break
else:
    raise AssertionError(f'No file at the portal destination {portal_path}')
assert 'Audit 379 disposable note' in str(backup)
assert 'John.1.1' in str(backup) and 'green' in str(backup)
assert not path.is_relative_to(Path.home() / '.var/app/io.github.icfmp.Bible/data/bible')
print(f'FileChooser SaveFile portal produced a verified backup outside the app profile: {path.name}')
PY
