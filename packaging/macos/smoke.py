"""Verify the assembled Bible candidate with an isolated macOS profile."""

import ctypes
import os
from pathlib import Path
import sys
from unittest.mock import patch

import Sword

from bible.highlights import HighlightStore
from bible.i18n import tr
from bible.library import Library, catalogue
from bible.module_lifecycle import exchange
from bible.notes import NoteStore
from bible.profile_paths import profile_root
from bible.reference_data import ReferenceData
from bible.sword_provider import CommentaryReader, Reader
from bible.text_search import search


def main() -> None:
    """Run one package step in the same disposable user profile."""
    mode = sys.argv[2]
    profile = profile_root()
    assert profile == Path(os.environ["BIBLE_PROFILE_DIR"])
    assert hasattr(ctypes.CDLL(Sword._Sword.__file__), "bible_register_source_index")
    assert tr("Library", language="fr") == "Bibliothèque"
    assert tr("Library", language="en") == "Library"
    library = Library(profile / "translations")
    references = ReferenceData(profile / "study-data")
    notes = NoteStore(profile / "notes.sqlite3")
    if mode == "install":
        resources = {resource.name: resource for resource in catalogue() if resource.installable}
        for name in ("KJV", "MHC"):
            library.install(resources[name])
        references.install()
        HighlightStore(profile / "highlights.json").set("KJV", ["John.3.16"], "yellow", "KJV")
        notes.save(
            "Bundle retention check",
            (),
            versification="KJV",
            start="John.3.16",
            origin_translation="KJV",
            origin_language="en",
        )
        left, right = profile / "exchange-left", profile / "exchange-right"
        left.mkdir()
        right.mkdir()
        (left / "before").touch()
        (right / "after").touch()
        exchange(left, right)
        assert (right / "before").exists() and (left / "after").exists()
    elif mode == "reopen":
        with patch("urllib.request.urlopen", side_effect=AssertionError("Offline check")):
            assert Reader(library.root / "KJV", "KJV").chapter("John.3.16").verses
            assert CommentaryReader(library.root / "MHC", "MHC").entry("Gen.1.1", "KJV")
            assert references.query(["John.3.16"])
            matches = search(library.root, "KJV", "only begotten Son", scope="book", book="John")
            assert "John.3.16" in matches["references"]
        assert HighlightStore(profile / "highlights.json").entries
        assert notes.passage("KJV", "John.3.16")[0].body == "Bundle retention check"
    elif mode == "window":
        from bible.ui import Application
        from gi.repository import Gdk, Gio, GLib
        from bible.study.place_map import Shumate

        assert hasattr(Shumate, "set_user_agent")

        app = Application()
        checked = []

        def verify() -> bool:
            try:
                window = app.get_active_window()
                if window is not None and window.get_mapped():
                    checked.append(window.get_title())
                    names = {
                        family.get_name() for family in window.get_pango_context().list_families()
                    }
                    checked.extend(sorted(names & {"Roboto", "Roboto Serif"}))
            finally:
                app.request_quit()
            return False

        GLib.timeout_add_seconds(3, verify)
        assert app.run(["Bible"]) == 0
        assert checked == ["Bible", "Roboto", "Roboto Serif"], checked
        assert "Macos" in type(Gdk.Display.get_default()).__name__
        assert Gio.TlsBackend.get_default().supports_tls()
        (profile / "window-verified").write_text("PASS\n")
    else:
        raise ValueError(f"Unknown packaging smoke mode: {mode}")
    notes.close()
    print(f"PASS: macOS bundle {mode}", flush=True)


main()
