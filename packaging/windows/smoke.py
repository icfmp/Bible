"""Exercise Bible's actual Windows entry points in a fresh test profile."""

from __future__ import annotations

import ctypes
import gc
import os
from pathlib import Path
import sys

import Sword

from bible.highlights import HighlightStore
from bible.i18n import tr
from bible.library import Library, catalogue
from bible.module_lifecycle import ModuleLifecycle, mutation_lease
from bible.notes import NoteStore
from bible.personal_backup import export, restore
from bible.profile_paths import profile_root
from bible.providers import CROSSWIRE
from bible.reference_data import ReferenceData
from bible.source_versification import native_loader
from bible.sword_provider import CommentaryReader, Reader
from bible.text_search import search


def contents(profile: Path) -> None:
    """Install real resources, reopen them, and preserve annotations through backup/restore."""
    native_loader()
    library = Library(profile / "translations")
    references = ReferenceData(profile / "study-data")
    available = {item.name: item for item in catalogue(CROSSWIRE) if item.installable}
    for name in ("KJV", "MHC"):
        library.install(available[name])
    references.install()
    kjv = available["KJV"].id
    mhc = available["MHC"].id
    reading = Reader(library.root / kjv, "KJV")
    assert reading.chapter("John.3.16").verses
    try:
        with mutation_lease(library.root / kjv, timeout=0):
            raise AssertionError("An open native reader did not hold its Windows lease")
    except ValueError:
        pass
    del reading
    gc.collect()
    assert CommentaryReader(library.root / mhc, "MHC").entry("Gen.1.1", "KJV")
    assert references.query(["John.3.16"])
    results = search(library.root, kjv, "only begotten Son", scope="book", book="John")
    assert "John.3.16" in results["references"]
    notes = NoteStore(profile / "notes.sqlite3")
    highlights = HighlightStore(profile / "highlights.json")
    notes.save("Windows profile retention", (), versification="KJV", start="John.3.16", origin_translation="KJV", origin_language="en")
    highlights.set("KJV", ["John.3.16"], "yellow", kjv)
    backup = profile / "annotation-export.json"
    export(notes, highlights, backup)
    restored_notes = NoteStore(profile / "restored" / "notes.sqlite3")
    restored_marks = HighlightStore(profile / "restored" / "highlights.json")
    restore(restored_notes, restored_marks, backup)
    assert restored_notes.passage("KJV", "John.3.16")[0].body == "Windows profile retention"
    assert restored_marks.entries
    notes.close()
    restored_notes.close()
    (profile / "SMOKE_KJV").write_text(kjv, encoding="ascii")
    print(
        "PASS: Windows library downloads, native reading, commentary, search and annotation restore",
        flush=True,
    )


def reopen(profile: Path) -> None:
    """Read the existing test profile in a new process and remove an owned module."""
    from unittest.mock import patch

    library = Library(profile / "translations")
    kjv = (profile / "SMOKE_KJV").read_text(encoding="ascii")
    with patch("urllib.request.urlopen", side_effect=AssertionError("Offline check")):
        assert Reader(library.root / kjv, "KJV").chapter("John.3.16").verses
        assert ReferenceData(profile / "study-data").query(["John.3.16"])
    gc.collect()
    assert ModuleLifecycle(library).remove(kjv)["removed"]
    assert kjv not in library.installed()
    assert HighlightStore(profile / "highlights.json").entries
    notes = NoteStore(profile / "notes.sqlite3")
    assert notes.passage("KJV", "John.3.16")[0].body == "Windows profile retention"
    notes.close()
    print("PASS: Windows offline reopen and module removal preserved annotation data", flush=True)


def window(profile: Path) -> None:
    """Launch the actual Bible window with the installed resources and native backend."""
    if dll := os.environ.get("BIBLE_SHUMATE_DLL"):
        ctypes.WinDLL(dll)
    from bible.ui import Application
    from gi.repository import Gdk, Gio, GLib

    assert Gio.TlsBackend.get_default().supports_tls()
    assert tr("Library", language="fr") == "Bibliothèque"
    assert tr("Library", language="en") == "Library"
    app = Application()
    checked = []

    def verify() -> bool:
        active = app.get_active_window()
        if active is not None and active.get_mapped():
            checked.append(active.get_title())
        app.request_quit()
        return False

    GLib.timeout_add_seconds(3, verify)
    assert app.run(["Bible"]) == 0
    assert checked == ["Bible"], checked
    assert "Win32" in type(Gdk.Display.get_default()).__name__
    (profile / "SMOKE_WINDOW").write_text("PASS", encoding="ascii")
    print("PASS: Windows Bible window mapped through GTK/GDK Win32", flush=True)


def main() -> None:
    """Run a single install, reopen or window check without writing to a live profile."""
    assert sys.platform == "win32"
    assert Sword.VerseKey("Jn.3.16").getOSISRef() == "John.3.16"
    profile = profile_root()
    assert profile == Path(os.environ["BIBLE_PROFILE_DIR"])
    profile.mkdir(parents=True, exist_ok=True)
    modes = {"install": contents, "reopen": reopen, "window": window}
    modes[sys.argv[1]](profile)


if __name__ == "__main__":
    main()
