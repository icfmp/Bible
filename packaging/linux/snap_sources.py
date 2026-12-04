"""Collect source packages for every Ubuntu binary inside the assembled Snap."""

from __future__ import annotations

from email import message_from_string
from pathlib import Path
import re
import subprocess
import sys

import yaml


def source_package(binary: str, version: str) -> tuple[str, str]:
    """Resolve the actual source version, which may differ from the binary version."""
    output = subprocess.check_output(["apt-cache", "show", f"{binary}={version}"], text=True)
    sources = set()
    for paragraph in output.strip().split("\n\n"):
        fields = message_from_string(paragraph)
        if fields.get("Version") != version:
            continue
        source = fields.get("Source", binary.split(":")[0])
        match = re.fullmatch(r"([a-z0-9][a-z0-9+.-]*)(?: \(([^()\s]+)\))?", source)
        if match is None:
            raise ValueError(f"Invalid source record for {binary}: {source}")
        sources.add((match[1], match[2] or version))
    if len(sources) != 1:
        raise ValueError(f"Expected a unique source for {binary}={version}, found {sources}")
    return sources.pop()


def collect(directory: Path) -> None:
    """Download signed-archive source inputs for the exact primed package versions."""
    manifest = yaml.safe_load((directory / "SNAP_MANIFEST.yaml").read_text())
    packages = manifest.get("primed-stage-packages", manifest.get("primed_stage_packages"))
    if not packages:
        raise ValueError("The Snap manifest lacks an inventory of packaged Ubuntu binaries")
    rows = []
    for package in sorted(set(packages)):
        binary, version = package.split("=", 1)
        source, source_version = source_package(binary, version)
        rows.append((binary, version, source, source_version))
    ubuntu = directory / "upstream/ubuntu"
    ubuntu.mkdir()
    for source, version in sorted({(name, version) for _, _, name, version in rows}):
        subprocess.run(
            ["apt-get", "source", "--download-only", "--only-source", f"{source}={version}"],
            cwd=ubuntu,
            check=True,
        )
    (directory / "UBUNTU_SOURCES.tsv").write_text(
        "".join("\t".join(row) + "\n" for row in rows)
    )


if __name__ == "__main__":
    collect(Path(sys.argv[1]))
