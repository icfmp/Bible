#!/usr/bin/env python3
"""Verify an installed distribution against real CrossWire modules."""

import ctypes
import os
from pathlib import Path
import sys

import Sword
from bible.highlights import HighlightStore
from bible.i18n import tr
from bible.library import Library, catalogue
from bible.module_lifecycle import ModuleLifecycle
from bible.sword_provider import CommentaryReader, Reader
from bible.text_search import search


def main():
    """Run online installation, offline reading, or resource removal in the same profile."""
    data = Path(os.environ["XDG_DATA_HOME"]) / "bible"
    library = Library(data / "translations")
    mode = sys.argv[1]
    ctypes.CDLL(Sword._Sword.__file__).bible_register_source_index
    assert tr("Library", language="fr") != "Library"
    assert tr("Library", language="en") == "Library"
    if mode == "install":
        resources = {resource.name: resource for resource in catalogue() if resource.installable}
        for name in ("KJV", "MHC"):
            library.install(resources[name])
        HighlightStore(data / "highlights.json").set("KJV", ["John.3.16"], "yellow", "KJV")
    elif mode == "offline":
        reader = Reader(library.root / "KJV", "KJV")
        assert reader.has_reference("John.3.16")
        assert reader.chapter("John.3.16").verses
        assert "John.3.16" in search(library.root / "KJV", "KJV", "only begotten Son",
                                     scope="book", book="John")["references"]
        commentary = CommentaryReader(library.root / "MHC", "MHC")
        assert commentary.entry("Gen.1.1", "KJV")
        assert HighlightStore(data / "highlights.json").entries
    elif mode == "remove":
        ModuleLifecycle(library).remove("KJV")
        assert "KJV" not in library.installed()
        assert HighlightStore(data / "highlights.json").entries
    else:
        raise SystemExit(f"Unknown packaging check {mode}")


if __name__ == "__main__":
    main()
