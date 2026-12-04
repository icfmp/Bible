#!/usr/bin/env python3
"""Verify an installed distribution against real CrossWire modules."""

import ctypes
import os
from pathlib import Path
import sys
from unittest.mock import patch

import Sword
import bible
from bible.highlights import HighlightStore
from bible.i18n import tr
from bible.library import Library, catalogue
from bible.module_lifecycle import ModuleLifecycle
from bible.notes import NoteStore
from bible.reference_data import ReferenceData
from bible.sword_provider import CommentaryReader, Reader
from bible.text_search import search


def main():
    """Run online installation, offline reading, or resource removal in the same profile."""
    data = Path(os.environ["XDG_DATA_HOME"]) / "bible"
    library = Library(data / "translations")
    notes = NoteStore(data / "notes.sqlite3")
    references = ReferenceData(data / "study-data")
    mode = sys.argv[1]
    assert Path(bible.__file__).resolve().is_relative_to(Path(Sword.__file__).resolve().parent)
    assert hasattr(ctypes.CDLL(Sword._Sword.__file__), "bible_register_source_index")
    assert tr("Library", language="fr") != "Library"
    assert tr("Library", language="en") == "Library"
    if mode == "install":
        resources = {resource.name: resource for resource in catalogue() if resource.installable}
        for name in ("KJV", "MHC"):
            library.install(resources[name])
        references.install()
        HighlightStore(data / "highlights.json").set("KJV", ["John.3.16"], "yellow", "KJV")
        notes.save(
            "Package persistence check",
            (),
            versification="KJV",
            start="John.3.16",
            origin_translation="KJV",
            origin_language="en",
        )
    elif mode == "offline":
        with patch("urllib.request.urlopen", side_effect=AssertionError("Offline check")):
            reader = Reader(library.root / "KJV", "KJV")
            assert reader.has_reference("John.3.16")
            assert reader.chapter("John.3.16").verses
            assert (
                "John.3.16"
                in search(library.root, "KJV", "only begotten Son", scope="book", book="John")[
                    "references"
                ]
            )
            commentary = CommentaryReader(library.root / "MHC", "MHC")
            assert commentary.entry("Gen.1.1", "KJV")
            assert references.query(["John.3.16"])
        assert HighlightStore(data / "highlights.json").entries
        assert notes.passage("KJV", "John.3.16")[0].body == "Package persistence check"
    elif mode == "remove":
        ModuleLifecycle(library).remove("KJV")
        assert "KJV" not in library.installed()
        assert HighlightStore(data / "highlights.json").entries
        assert notes.passage("KJV", "John.3.16")
    else:
        raise SystemExit(f"Unknown packaging check {mode}")
    notes.close()
    print(f"PASS: installed distribution {mode}")


if __name__ == "__main__":
    main()
