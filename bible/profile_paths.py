"""Application data paths shared by preferences and the library."""

import os
from pathlib import Path
import sys


def profile_root(data_home: str | None = None) -> Path:
    """Resolve the same profile at startup and when opening the reader window."""
    override = os.environ.get("BIBLE_PROFILE_DIR")
    if sys.platform in {"darwin", "win32"}:
        if override and Path(override).is_absolute():
            return Path(override)
        if sys.platform == "darwin":
            return Path.home() / "Library/Application Support/io.github.icfmp.Bible"
        local = Path(os.environ.get("LOCALAPPDATA", ""))
        if not local.is_absolute():
            local = Path.home() / "AppData/Local"
        return local / "io.github.icfmp.Bible"
    xdg_home = data_home or os.environ.get("XDG_DATA_HOME")
    root = Path(xdg_home) if xdg_home else Path.home() / ".local/share"
    return root / "bible"
