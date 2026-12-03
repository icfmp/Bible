#!/usr/bin/env python3
"""Build an ad-hoc-signed Apple Silicon candidate on a native macOS host."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
import xml.etree.ElementTree as ET
import zipfile

from macho import Libraries, is_macho, output, run

ROOT = Path(__file__).resolve().parents[2]
PACKAGING = ROOT / "packaging"
MACOS = PACKAGING / "macos"
APP_ID = "io.github.icfmp.Bible"
MANIFEST = PACKAGING / f"{APP_ID}.json"
MAC_TARGET = "15.0"


def install(source: Path, target: Path) -> None:
    """Install a regular file and its parent directories."""
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def fetch(source: dict, downloads: Path) -> Path:
    """Reuse an immutable, verified Flatpak input."""
    filename = source.get("dest-filename") or source["url"].rsplit("/", 1)[-1]
    target = downloads / filename
    temp = target.with_suffix(target.suffix + ".part")
    try:
        run(
            "curl",
            "--fail",
            "--silent",
            "--show-error",
            "--location",
            "--retry",
            "1",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "--connect-timeout",
            "15",
            "--max-time",
            "90",
            "-o",
            temp,
            source["url"],
        )
        with temp.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != source["sha256"]:
            raise ValueError(f"Digest mismatch: {filename}")
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return target


def upstream(module: dict, downloads: Path, source: Path) -> None:
    """Assemble one upstream tree with the Flatpak's patches and auxiliary files."""
    source.mkdir()
    for item in module["sources"]:
        match item["type"]:
            case "archive":
                run("tar", "-xf", fetch(item, downloads), "--strip-components=1", "-C", source)
            case "patch":
                subprocess.run(
                    ["patch", "-p1", "-i", PACKAGING / item["path"]], cwd=source, check=True
                )
            case "file":
                path = PACKAGING / item["path"]
                install(path, source / item.get("dest", ".") / path.name)
            case kind:
                raise ValueError(f"Unsupported source type: {kind}")


def build_sword(
    module: dict, downloads: Path, work: Path, site: Path, macos: Path, jobs: str
) -> Path:
    """Compile the same SWORD code, private binding and OSIS converter as Linux."""
    source = work / "sword"
    build = work / "sword-build"
    upstream(module, downloads, source)
    subprocess.run(["patch", "-p1", "-i", MACOS / "sword-darwin.patch"], cwd=source, check=True)
    run(
        "cmake",
        "-S",
        source,
        "-B",
        build,
        "-G",
        "Ninja",
        *module["config-opts"],
        "-DCMAKE_BUILD_TYPE=Release",
        f"-DCMAKE_OSX_DEPLOYMENT_TARGET={MAC_TARGET}",
    )
    run("cmake", "--build", build, "--parallel", jobs, "--target", "sword", "osis2mod")
    wrapper = build / "Sword.cxx"
    run(
        "swig",
        "-w451,402",
        "-shadow",
        "-c++",
        "-python",
        f"-I{source / 'bindings/swig'}",
        f"-I{source / 'include'}",
        "-outdir",
        site,
        "-o",
        wrapper,
        source / "bindings/swig/sword.i",
    )
    run(
        "clang++",
        "-std=c++17",
        "-bundle",
        "-undefined",
        "dynamic_lookup",
        "-Wl,-headerpad_max_install_names",
        f"-mmacosx-version-min={MAC_TARGET}",
        "-O2",
        f"-I{sysconfig.get_path('include')}",
        f"-I{source / 'include'}",
        f"-I{source / 'bindings/swig'}",
        wrapper,
        f"-L{build}",
        "-lsword",
        "-o",
        site / "_Sword.so",
    )
    install(build / "utilities/osis2mod", macos / "osis2mod")
    return build


def build_shumate(module: dict, downloads: Path, work: Path, jobs: str) -> Path:
    """Build the Shumate variant used by Bible's geometry and tile code."""
    source = work / "shumate"
    build = work / "shumate-build"
    stage = work / "shumate-install"
    upstream(module, downloads, source)
    cairo = Path(output("brew", "--prefix", "cairo").strip())
    run(
        "meson",
        "setup",
        build,
        source,
        f"--prefix={stage}",
        "--buildtype=release",
        f"-Dc_args=-I{cairo / 'include'}",
        *module["config-opts"],
    )
    run("meson", "compile", "-C", build, "-j", jobs)
    run("meson", "install", "-C", build, "--no-rebuild")
    return stage


def write_typelibs(resources: Path, libdirs: Libraries, gir_dirs: list[Path], work: Path) -> None:
    """Rebuild GI's explicit dependency closure with bundle-relative load names."""
    gir_stage = work / "gir"
    gir_stage.mkdir()
    typelib = resources / "girepository-1.0"
    typelib.mkdir()
    # GIO loads its Unix typelibs at runtime outside the static GIR includes.
    pending = ["Adw-1", "Gtk-4.0", "Shumate-1.0", "GLibUnix-2.0", "GioUnix-2.0"]
    patched: set[str] = set()
    while pending:
        name = pending.pop()
        if name in patched:
            continue
        gir_file = next(
            (p / f"{name}.gir" for p in gir_dirs if (p / f"{name}.gir").is_file()), None
        )
        if gir_file is None:
            raise FileNotFoundError(f"GIR required by the app: {name}")
        original = gir_file.read_text()
        for item in ET.fromstring(original).findall(
            "{http://www.gtk.org/introspection/core/1.0}include"
        ):
            pending.append(f"{item.attrib['name']}-{item.attrib['version']}")

        def rebase(match: re.Match[str]) -> str:
            libs = [
                libdirs.typelib_library(value, gir_file) for value in match[1].split(",") if value
            ]
            return f'shared-library="{",".join(libs)}"'

        (gir_stage / gir_file.name).write_text(
            re.sub(r'shared-library="([^"]*)"', rebase, original)
        )
        patched.add(name)
    for name in sorted(patched):
        run(
            "g-ir-compiler",
            "--includedir",
            gir_stage,
            gir_stage / f"{name}.gir",
            "-o",
            typelib / f"{name}.typelib",
        )


def build_resources(
    modules: dict, downloads: Path, work: Path, resources: Path, brew_prefix: Path, site: Path
) -> None:
    """Stage translations, fonts, icon, certificate bundle and runtime data."""
    share = resources / "share"
    run(sys.executable, "-m", "tools.localization", "build", "--share", share)
    (share / "glib-2.0/schemas").mkdir(parents=True)
    for source in (brew_prefix / "share/glib-2.0/schemas").glob("*.xml"):
        install(source, share / "glib-2.0/schemas" / source.name)
    run("glib-compile-schemas", share / "glib-2.0/schemas")
    gio = resources / "gio-modules"
    for source in (brew_prefix / "opt/glib-networking/lib/gio/modules").glob("libgio*.so"):
        install(source, gio / source.name)
    if not any(gio.glob("libgiognutls.*")):
        raise FileNotFoundError("The GTK HTTPS backend is missing")
    run("gio-querymodules", gio)
    iso = work / "iso-codes"
    upstream(modules["iso-codes"], downloads, iso)
    install(iso / "data/iso_639-3.json", share / "iso-codes/json/iso_639-3.json")
    run("msgfmt", "-o", share / "locale/fr/LC_MESSAGES/iso_639-3.mo", iso / "iso_639-3/fr.po")
    for source in modules["reader-fonts"]["sources"]:
        name = source["dest-filename"]
        if name.endswith(".ttf"):
            install(fetch(source, downloads), share / "fonts" / name)
        elif name.endswith("-OFL.txt"):
            install(fetch(source, downloads), resources / "licenses" / name)
    with zipfile.ZipFile(fetch(modules["babel"]["sources"][0], downloads)) as wheel:
        wheel.extractall(site)
    install(brew_prefix / "etc/ca-certificates/cert.pem", resources / "cert.pem")
    iconset = work / "Bible.iconset"
    iconset.mkdir()
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            pixels = str(size * scale)
            suffix = "" if scale == 1 else "@2x"
            target = iconset / f"icon_{size}x{size}{suffix}.png"
            run(
                "sips",
                "-z",
                pixels,
                pixels,
                PACKAGING / "icons/512x512" / f"{APP_ID}.png",
                "--out",
                target,
            )
    run("iconutil", "--convert", "icns", "--output", resources / "Bible.icns", iconset)
    install(ROOT / "LICENSE", resources / "licenses/Bible")
    install(ROOT / "THIRD_PARTY_NOTICES.md", resources / "licenses/THIRD_PARTY_NOTICES.md")
    install(work / "sword/LICENSE", resources / "licenses/SWORD")
    install(work / "shumate/COPYING", resources / "licenses/Shumate")
    install(iso / "COPYING", resources / "licenses/iso-codes")
    for folder in ("jsword", "libpalaso", "icon-development-kit"):
        for candidate in (ROOT / "third_party" / folder).iterdir():
            if candidate.name.startswith(("LICENSE", "COPYING", "provenance")):
                install(candidate, resources / "licenses" / folder / candidate.name)


def metadata(contents: Path, minimum_macos: str) -> None:
    """Keep the bundle identifier and version aligned with the application."""
    version = ET.parse(PACKAGING / f"{APP_ID}.metainfo.xml").find("releases/release")
    value = version.attrib["version"]
    data = {
        "CFBundleIdentifier": APP_ID,
        "CFBundleName": "Bible",
        "CFBundleDisplayName": "Bible",
        "CFBundleExecutable": "Bible",
        "CFBundleIconFile": "Bible.icns",
        "CFBundlePackageType": "APPL",
        "CFBundleShortVersionString": value.split("-", 1)[0],
        "CFBundleVersion": os.environ.get("GITHUB_RUN_NUMBER", "1"),
        "CFBundleDevelopmentRegion": "en",
        "CFBundleLocalizations": ["en", "fr"],
        "CFBundleInfoDictionaryVersion": "6.0",
        "LSMinimumSystemVersion": minimum_macos,
        "NSHighResolutionCapable": True,
    }
    (contents / "Info.plist").write_bytes(plistlib.dumps(data))


def main() -> None:
    """Build the app and record which Homebrew runtime components it includes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    assert sys.platform == "darwin" and output("uname", "-m").strip() == "arm64"
    destination = args.output.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    bundle = destination / "Bible.app"
    contents = bundle / "Contents"
    macos = contents / "MacOS"
    resources = contents / "Resources"
    macos.mkdir(parents=True)
    downloads = destination / "upstream"
    downloads.mkdir()
    homebrew = Path(output("brew", "--prefix").strip())
    prefix = f"python{sys.version_info.major}.{sys.version_info.minor}"
    stdlib = resources / "python/lib" / prefix
    shutil.copytree(
        sysconfig.get_path("stdlib"),
        stdlib,
        ignore=shutil.ignore_patterns(
            "site-packages", "__pycache__", "test", "ensurepip", "tkinter", "idlelib", "turtledemo"
        ),
    )
    site = stdlib / "site-packages"
    shutil.copytree(ROOT / "bible", site / "bible", ignore=shutil.ignore_patterns("__pycache__"))
    for formula, module in (("pygobject3", "gi"), ("py3cairo", "cairo")):
        location = homebrew / "opt" / formula / "lib" / prefix / "site-packages" / module
        shutil.copytree(location, site / module, ignore=shutil.ignore_patterns("__pycache__"))
    os.chdir(ROOT)
    modules = {module["name"]: module for module in json.loads(MANIFEST.read_text())["modules"]}
    with TemporaryDirectory(prefix="bible-mac-") as directory:
        work = Path(directory)
        sword = build_sword(
            modules["sword"], downloads, work, site, macos, os.environ.get("BIBLE_BUILD_JOBS", "3")
        )
        shumate = build_shumate(
            modules["libshumate"], downloads, work, os.environ.get("BIBLE_BUILD_JOBS", "3")
        )
        build_resources(modules, downloads, work, resources, homebrew, site)
        config = Path(sys.executable).with_name(f"{prefix}-config")
        flags = shlex.split(output(config, "--embed", "--ldflags"))
        run(
            "clang",
            f"-mmacosx-version-min={MAC_TARGET}",
            f"-I{sysconfig.get_path('include')}",
            "-Wl,-headerpad_max_install_names",
            "-Wl,-rpath,@executable_path/../Frameworks",
            "-framework",
            "CoreText",
            "-framework",
            "CoreFoundation",
            MACOS / "launcher.c",
            *flags,
            "-o",
            macos / "Bible",
        )
        libraries = Libraries(
            bundle, [sword, shumate / "lib", homebrew / "lib", Path(sys.base_prefix) / "lib"]
        )
        write_typelibs(
            resources, libraries, [shumate / "share/gir-1.0", homebrew / "share/gir-1.0"], work
        )
        for directory in (macos, resources):
            for path in directory.rglob("*"):
                if path.is_file() and is_macho(path):
                    libraries.binary(path, path)
        libraries.close()
        minimum = libraries.minimum_macos(MAC_TARGET)
        metadata(contents, minimum)
        libraries.audit_and_sign()
        (destination / "MINIMUM_MACOS").write_text(minimum + "\n")
        receipt = destination / "BREW_RUNTIME.tsv"
        cellar = (homebrew / "Cellar").resolve()
        formulae = {
            p.relative_to(cellar).parts[:2]
            for p in libraries.sources.values()
            if p.is_relative_to(cellar)
        }
        for name in ("pygobject3", "py3cairo", "ca-certificates", "glib-networking"):
            formulae.add((homebrew / "opt" / name).resolve().relative_to(cellar).parts[:2])
        receipt.write_text("".join(f"{name}\t{version}\n" for name, version in sorted(formulae)))
    (destination / "SOURCE_COMMIT").write_text(output("git", "rev-parse", "HEAD"))


if __name__ == "__main__":
    main()
