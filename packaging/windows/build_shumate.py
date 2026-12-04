"""Build the pinned Shumate runtime with Bible's existing map patches."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    """Use MSYS2's compiler and the map sources already pinned for Flatpak."""
    destination = Path(sys.argv[1]).resolve()
    spec = importlib.util.spec_from_file_location("inputs", ROOT / "packaging/linux/stage.py")
    assert spec and spec.loader
    inputs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(inputs)
    module = inputs.manifest()["libshumate"]
    cache = destination.parent / "upstream"
    for entry in module["sources"]:
        if entry["type"] == "archive":
            inputs.checked_file(cache, entry, fetch=True)
    with TemporaryDirectory(prefix="bible-shumate-") as temporary:
        work = Path(temporary)
        source = work / "source"
        build = work / "build"
        inputs.prepare(module, cache, source)
        subprocess.run(
            ["meson", "setup", build, source, "--buildtype=release", f"--prefix={destination}",
             f"-Dc_args=-I{Path(sys.base_prefix) / 'include/cairo'}", *module["config-opts"]],
            check=True,
        )
        subprocess.run(["meson", "compile", "-C", build, "-j", "3"], check=True)
        subprocess.run(["meson", "install", "-C", build, "--no-rebuild"], check=True)


if __name__ == "__main__":
    main()
