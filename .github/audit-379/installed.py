"""Exercise the installed app using the normal profile and packaged modules."""

from dataclasses import asdict
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys
import time
import traceback

from bible.ui import Application, GLib, Gtk, Window
from bible.application_surfaces import choose_personal_backup
from bible.library import Library, catalogue
from bible.profile_paths import profile_root

operation = sys.argv[1]
root = profile_root(GLib.get_user_data_dir())
assert root == Path.home() / ".var/app/io.github.icfmp.Bible/data/bible", root
assert inspect.getfile(Window).startswith("/app/"), inspect.getfile(Window)
library = Library(root / "translations")
reference = "John.1.1"
module = "KJV"
note_body = "Audit 379 disposable note — John 1:1"

if operation == "download":
    assert not library.installed(), library.installed()
    resource = next(r for r in catalogue() if r.name == module and r.provider_id == "crosswire")
    assert resource.installable and not resource.locked
    print(json.dumps({"provider": resource.source, "module": resource.id, "version": resource.version,
                      "license": resource.license, "conditions": resource.conditions}), flush=True)
    # CrossWire licenses the downloadable KJV module under GPL. Keep the
    # module licence distinct from the original translation's copyright.
    assert resource.license == "GPL", resource.license
    library.install(resource)
    assert module in library.installed("bible")
    raise SystemExit(0)

if operation != "portal":
    assert len(Path("/proc/net/route").read_text().splitlines()) <= 1, "Network still has a route"
    assert [line.split(":")[0].strip() for line in Path("/proc/net/dev").read_text().splitlines()[2:]] == ["lo"]

app = Application()
status = Gtk.Label()
start = time.monotonic()
seeded = False
completed = False


def activate():
    global seeded, completed
    try:
        window = app.get_active_window()
        if window is None:
            assert time.monotonic() - start < 25, "Window never opened"
            return True
        if operation == "portal":
            if not seeded:
                choose_personal_backup(window, status, False)
                seeded = True
            if status.get_text() == "Backup exported.":
                completed = True
                print(status.get_text(), flush=True)
                window.close()
                return False
            assert not status.get_text(), status.get_text()
            assert time.monotonic() - start < 40, "Export dialog did not complete"
            return True

        tab = window.active_tab
        if operation == "seed" and not seeded:
            assert window.notes_store is not None and not window.notes_store.all()
            window.application_settings.set("automatic_catalogue_refresh", False)
            window.application_settings.set("interface_appearance", "dark")
            window.preferences.value.size = 19
            window.preferences.save()
            window.notes_store.save(note_body, [], versification="KJV", start=reference,
                                    end=reference, origin_translation=module, origin_language="en")
            window.highlights.set("KJV", [reference], "green", module)
            assert tab.navigate(module, reference), tab.status.get_text()
            window.save_session()
            seeded = True
        text = tab.text.get_buffer().props.text
        if "In the beginning was the Word" not in text:
            assert time.monotonic() - start < 25, (tab.state.resource, tab.state.reference, text[:120])
            return True
        assert tab.state.resource == module and tab.state.reference == reference
        notes = [asdict(note) for note in window.notes_store.all()]
        assert len(notes) == 1 and note_body in str(notes[0])
        highlights = list(window.highlights.entries.values())
        assert len(highlights) == 1 and highlights[0]["color"] == "green"
        assert window.preferences.value.size == 19
        assert window.application_settings.value["interface_appearance"] == "dark"
        assert module in library.installed("bible")
        resources = {
            str(path.relative_to(library.root)): sha256(path.read_bytes()).hexdigest()
            for path in library.root.rglob("*") if path.is_file()
        }
        assert resources
        print("AUDIT_DATA " + json.dumps({
            "notes": notes, "highlights": highlights,
            "preferences": asdict(window.preferences.value),
            "application_settings": window.application_settings.value,
            "session": {"resource": tab.state.resource, "reference": tab.state.reference},
            "download_hashes": resources,
        }, ensure_ascii=False, sort_keys=True), flush=True)
        completed = True
        window.close()
        return False
    except Exception:
        traceback.print_exc()
        app.quit()
        return False


GLib.timeout_add(200, activate)
app.run([])
assert completed, operation
