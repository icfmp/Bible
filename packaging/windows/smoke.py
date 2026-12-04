"""Exercise Bible's actual Windows entry points in a fresh test profile."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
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
    notes.save(
        "Windows profile retention",
        (),
        versification="KJV",
        start="John.3.16",
        origin_translation="KJV",
        origin_language="en",
    )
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
    from gi.repository import Gdk, Gio, GLib, Gtk, Pango

    assert Gio.TlsBackend.get_default().supports_tls()
    assert tr("Library", language="fr") == "Bibliothèque"
    assert tr("Library", language="en") == "Library"
    app = Application()
    checked = []
    kjv = (profile / "SMOKE_KJV").read_text(encoding="ascii")

    def verify() -> bool:
        try:
            active = app.get_active_window()
            assert active is not None and active.get_mapped()
            assert active.navigate_selection(kjv, "John.3.16")
            assert active.active_tab.current.verses
            assert active.active_tab.state.reference.startswith("John.3")
            active.study_button.set_active(True)
            assert active.active_tab.state.study_visible
            assert app.get_accels_for_action("app.quit") == ["<Control>q"]
            assert Gtk.IconTheme.get_for_display(active.get_display()).has_icon(
                "edit-find-symbolic"
            )
            from bible.study.place_map import Shumate, USER_AGENT

            Shumate.set_user_agent(USER_AGENT)
            assert Shumate.SimpleMap().get_viewport() is not None
            check_dependency_paths()
            if os.environ.get("BIBLE_WINDOWS_BUNDLED"):
                font_map = active.get_pango_context().get_font_map()
                names = {font.get_name() for font in font_map.list_families()}
                private = sorted(name for name in names if "roboto" in name.lower())
                assets = sorted(
                    p.name
                    for p in (Path(os.environ["BIBLE_SHAREDIR"]) / "fonts/bible-study").glob(
                        "*.ttf"
                    )
                )
                print(
                    f"Windows font map {type(font_map).__name__}, assets={assets}, families={private}",
                    flush=True,
                )
                assert {"Roboto", "Roboto Serif 20pt"} <= names, "Missing private reading fonts"
                from bible.preferences import native_reading_family

                assert active.preferences.value.font == "Roboto Serif"
                family = native_reading_family(active.preferences.value.font)
                font = active.get_pango_context().load_font(Pango.FontDescription(f"{family} 14"))
                assert font.describe().get_family() == "Roboto Serif 20pt"
                assert app.get_dbus_connection() is not None
            checked.append(active.get_title())
        finally:
            app.request_quit()
        return False

    GLib.timeout_add_seconds(3, verify)
    assert app.run(["Bible"]) == 0
    assert checked == ["Bible"], checked
    assert "Win32" in type(Gdk.Display.get_default()).__name__
    (profile / "SMOKE_WINDOW").write_text("PASS", encoding="ascii")
    print("PASS: Windows Bible window mapped through GTK/GDK Win32", flush=True)


def check_dependency_paths() -> None:
    """Check installed native modules and imports resolve under the relocated runtime."""
    if not os.environ.get("BIBLE_WINDOWS_BUNDLED"):
        return
    root = Path(sys.executable).resolve().parent.parent
    assert Path(sys.base_prefix).resolve() == root
    assert Path(Sword.__file__).resolve().is_relative_to(root)
    assert Path(__import__("gi").__file__).resolve().is_relative_to(root)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_handle = kernel.GetModuleHandleW
    get_handle.argtypes = [wintypes.LPCWSTR]
    get_handle.restype = wintypes.HMODULE
    get_filename = kernel.GetModuleFileNameW
    get_filename.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    get_filename.restype = wintypes.DWORD
    for name in ("libgtk-4-1.dll", "libadwaita-1-0.dll", "libshumate-1.0-1.dll"):
        handle = get_handle(name)
        assert handle, name
        path = ctypes.create_unicode_buffer(32768)
        assert get_filename(handle, path, len(path)), name
        assert Path(path.value).resolve().is_relative_to(root), path.value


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
