"""Archive the exact project's build sources without historical GUI evidence.

Application/build inputs, original icons, third-party sources, notices, tests and
scripts remain in their original paths. Published historical source archives are
never rewritten. Full historical visual evidence remains in the Git repository.
"""

from __future__ import annotations

from os import PathLike

import argparse
from pathlib import Path
import re
import subprocess

EVIDENCE_PATHS = ("docs/captures", "docs/evidence", "wiki/images")


def create_project_archive(
    destination: str | PathLike[str], source: str, *, prefix: str = ""
) -> Path:
    """Archive the exact full source commit while excluding only declared historical GUI evidence paths."""
    if not re.fullmatch(r"[0-9a-f]{40}", source):
        raise ValueError("Expected a full source commit")
    destination = Path(destination)
    subprocess.run(
        [
            "git",
            "archive",
            "--format=tar",
            f"--prefix={prefix}",
            "-o",
            str(destination),
            source,
            ".",
            *(":(exclude)" + path for path in EVIDENCE_PATHS),
        ],
        check=True,
    )
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("destination", type=Path)
    parser.add_argument("--prefix", default="")
    args = parser.parse_args()
    create_project_archive(args.destination, args.source, prefix=args.prefix)


if __name__ == "__main__":
    main()
