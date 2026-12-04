"""Build the per-user Windows installer from an already staged native runtime."""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    """Set installable and display versions from the verified application metadata."""
    bundle, output = (Path(arg).resolve() for arg in sys.argv[1:])
    metainfo = ROOT / "packaging/io.github.icfmp.Bible.metainfo.xml"
    release = ET.parse(metainfo).find("releases/release")
    assert release is not None
    version = release.attrib["version"]
    match = re.fullmatch(r"(\d+\.\d+\.\d+)(?:-(?:alpha|beta|rc)\.(\d+))?", version)
    if match is None:
        raise ValueError(f"Unrecognized Windows package version: {version}")
    output.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "makensis",
            f"/DVERSION={version}",
            f"/DVERSION_NUMBER={match[1]}.{match[2] or 0}",
            f"/DBUNDLE={bundle}",
            f"/DOUTPUT={output / 'Bible-Windows-x86_64.exe'}",
            Path(__file__).with_name("installer.nsi"),
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
