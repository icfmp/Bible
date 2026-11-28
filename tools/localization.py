"""Extract gettext messages, check catalogues and build locale files for Bible."""

from __future__ import annotations

import argparse
from io import BytesIO
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from babel.messages.catalog import Catalog

DOMAIN = "bible"
APP_ID = "io.github.icfmp.Bible"
PO = Path("po")
TEMPLATE = PO / "bible.pot"
METADATA = {"desktop": "applications", "metainfo.xml": "metainfo"}
ITS_DATA = Path("packaging/gettext")


def _metainfo_env() -> dict[str, str]:
    """Use the same AppStream extraction rules with both the CI runner and GNOME SDK."""
    return dict(os.environ, GETTEXTDATADIR=str(ITS_DATA.resolve()))


def extract(destination: Path) -> None:
    """Use one message domain for Python, the launcher and software-center metadata."""
    options = [
        "xgettext",
        "--from-code=UTF-8",
        "--no-wrap",
        "--sort-by-file",
        "--package-name=Bible",
        "--add-comments=Translators:",
        f"--output={destination}",
    ]
    subprocess.run(
        [
            *options,
            "--language=Python",
            "--keyword=",
            "--keyword=tr",
            "--keyword=N_",
            "--keyword=trn:1,2",
            "--keyword=trc:1c,2",
            *sorted(Path("bible").rglob("*.py")),
        ],
        check=True,
    )
    for extension in METADATA:
        subprocess.run(
            [*options, "--join-existing", f"packaging/{APP_ID}.{extension}"],
            env=_metainfo_env() if extension == "metainfo.xml" else None,
            check=True,
        )


def active_catalogues() -> list[Path]:
    """Read the enabled languages, keeping draft catalogues out of installed builds."""
    languages = [
        line.partition("#")[0].strip() for line in (PO / "LINGUAS").read_text().splitlines()
    ]
    if "fr" not in languages:
        raise SystemExit("The supported French catalogue must remain enabled in po/LINGUAS.")
    return [PO / f"{language}.po" for language in languages if language]


def message_ids(path: Path) -> set[tuple[str | None, str | tuple[str, ...]]]:
    """Compare context and plural sources independently of line numbers and dates."""
    return {(message.context, message.id) for message in read_catalogue(path) if message.id}


def read_catalogue(path: Path) -> Catalog:
    """Read either regular PO files or a GNU template."""
    from babel.messages.pofile import read_po

    # The GNU template has no language or concrete plural rule.
    data = (
        path.read_bytes()
        .replace(b'"Language: \\n"\n', b"")
        .replace(b"nplurals=INTEGER; plural=EXPRESSION;", b"nplurals=2; plural=(n != 1);")
    )
    return read_po(BytesIO(data), abort_invalid=True)


def check() -> None:
    """Check extraction drift and GNU syntax/format checks for active and draft PO files."""
    with TemporaryDirectory() as tmp:
        current = Path(tmp) / TEMPLATE.name
        extract(current)
        extracted, stored = message_ids(current), message_ids(TEMPLATE)
        if extracted != stored:
            for label, entries in (("Added", extracted - stored), ("Removed", stored - extracted)):
                for entry in sorted(entries, key=repr):
                    print(f"{label}: {entry!r}")
            raise SystemExit("Message sources changed. Run python3 -m tools.localization update.")
    for catalogue in [*active_catalogues(), *sorted((PO / "drafts").glob("*.po"))]:
        subprocess.run(["msgfmt", "--check", "-o", "/dev/null", catalogue], check=True)


def build(locale_dir: Path, share: Path | None = None) -> None:
    """Compile installed catalogues and optionally install localized app metadata."""
    for catalogue in active_catalogues():
        destination = locale_dir / catalogue.stem / "LC_MESSAGES" / f"{DOMAIN}.mo"
        destination.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["msgfmt", "--check", "-o", destination, catalogue], check=True)
    if share is None:
        return
    for extension, directory in METADATA.items():
        filename = f"{APP_ID}.{extension}"
        output = share / directory / filename
        output.parent.mkdir(parents=True, exist_ok=True)
        mode = "--desktop" if extension == "desktop" else "--xml"
        subprocess.run(
            ["msgfmt", mode, f"--template=packaging/{filename}", "-d", PO, "-o", output],
            env=_metainfo_env() if extension == "metainfo.xml" else None,
            check=True,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["extract", "update", "check", "build"])
    parser.add_argument("--share", type=Path, help="Install metadata and locales in this directory")
    args = parser.parse_args()
    if args.action in ("extract", "update"):
        extract(TEMPLATE)
        if args.action == "update":
            for catalogue in [*active_catalogues(), *sorted((PO / "drafts").glob("*.po"))]:
                subprocess.run(
                    [
                        "msgmerge",
                        "--previous",
                        "--no-wrap",
                        "--update",
                        "--backup=none",
                        catalogue,
                        TEMPLATE,
                    ],
                    check=True,
                )
    elif args.action == "check":
        check()
    else:
        build(args.share / "locale" if args.share else Path("locale"), args.share)


if __name__ == "__main__":
    main()
