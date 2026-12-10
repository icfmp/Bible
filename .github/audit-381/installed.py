"""Exercise the installed app using the normal profile and packaged modules."""

from dataclasses import asdict
from hashlib import sha256
import inspect
import json
from pathlib import Path
import sys
import tempfile
import time
import traceback

from bible.ui import Application, GLib, Window
from bible.highlights import HighlightStore
from bible.library import Library, catalogue
from bible.notes import NoteStore, PassageLink
from bible.personal_backup import export, restore
from bible.profile_paths import profile_root

operation = sys.argv[1]
root = profile_root(GLib.get_user_data_dir())
assert root == Path.home() / ".var/app/io.github.icfmp.Bible/data/bible", root
assert inspect.getfile(Window).startswith("/app/"), inspect.getfile(Window)
library = Library(root / "translations")
reference = "John.3.16"
module = "KJV"
note_body = "Release 381 disposable note for John 3:16"
linked = PassageLink("KJV", "Rom.5.8", "Rom.5.9")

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

assert len(Path("/proc/net/route").read_text().splitlines()) <= 1, "Network still has a route"
assert [line.split(":")[0].strip() for line in Path("/proc/net/dev").read_text().splitlines()[2:]] == ["lo"]

app = Application()
start = time.monotonic()
seeded = False
positioned = False
completed = False


def activate():
    global seeded, positioned, completed
    try:
        window = app.get_active_window()
        if window is None:
            assert time.monotonic() - start < 25, "Window never opened"
            return True
        tab = window.active_tab
        if operation == "read" and not seeded:
            assert window.notes_store is not None and not window.notes_store.all()
            assert not window.highlights.entries
            assert tab.navigate(module, reference), tab.status.get_text()
            seeded = True
        if operation == "seed" and not seeded:
            assert window.notes_store is not None and not window.notes_store.all()
            window.application_settings.set("automatic_catalogue_refresh", False)
            window.application_settings.set("interface_appearance", "dark")
            window.preferences.value.size = 19
            window.preferences.save()
            window.notes_store.save(note_body, ["Candidate rehearsal"], versification="KJV",
                                    start=reference, end=reference, origin_translation=module,
                                    origin_language="en", links=[linked])
            window.highlights.set("KJV", [reference], "green", module)
            assert tab.navigate(module, "John.1.1"), tab.status.get_text()
            assert tab.navigate(module, reference), tab.status.get_text()
            window.save_session()
            seeded = True
        text = tab.text.get_buffer().props.text
        if "For God so loved the world" not in text:
            assert time.monotonic() - start < 25, (tab.state.resource, tab.state.reference, text[:120])
            return True
        assert tab.state.resource == module and tab.state.reference == reference
        if operation == "read":
            print("A fresh candidate profile read KJV John 3:16 in GTK without network", flush=True)
            completed = True
            window.close()
            return False
        adjustment = tab.scroll.get_vadjustment()
        scrollable = adjustment.get_upper() - adjustment.get_page_size()
        if tab._restoring_scroll or scrollable <= 0:
            assert time.monotonic() - start < 25, "Reading layout never settled"
            return True
        if operation == "seed" and not positioned:
            adjustment.set_value(0.4 * scrollable)
            positioned = True
            return True
        viewport = adjustment.get_value() / scrollable
        assert abs(viewport - 0.4) < 0.03, (operation, viewport, tab.visible_reference())
        window.save_session()
        notes = [asdict(note) for note in window.notes_store.all()]
        assert len(notes) == 1 and note_body in str(notes[0])
        assert notes[0]["links"] == (asdict(linked),), notes[0]["links"]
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
        session = window.store.load()
        tab_state = session.tabs[session.selected]
        assert tab_state.resource == module and tab_state.reference == reference
        assert abs(tab_state.scroll - 0.4) < 0.03, tab_state.scroll
        print(f"Reading viewport: viewed={viewport:.3f}, saved={tab_state.scroll:.3f}, top passage={tab.visible_reference()}", flush=True)
        if operation == "candidate":
            with tempfile.TemporaryDirectory() as directory:
                scratch = Path(directory)
                saved = scratch / "Bible-annotations.json"
                export(window.notes_store, window.highlights, saved)
                copy = NoteStore(scratch / "restored.sqlite3")
                copy_highlights = HighlightStore(scratch / "restored-highlights.json")
                try:
                    restore(copy, copy_highlights, saved)
                    assert [asdict(note) for note in copy.all()] == notes
                    assert list(copy_highlights.entries.values()) == highlights
                finally:
                    copy.close()
            print("Candidate annotation backup codec passed export and restore into empty stores", flush=True)
        print("AUDIT_DATA " + json.dumps({
            "notes": notes, "highlights": highlights,
            "preferences": asdict(window.preferences.value),
            "application_settings": window.application_settings.value,
            "session": {
                "resource": tab_state.resource,
                "reference": tab_state.reference,
                "selected": session.selected,
                "history_index": tab_state.history_index,
                "history": [(entry["resource"], entry["reference"]) for entry in tab_state.history],
            },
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
