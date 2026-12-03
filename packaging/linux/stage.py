#!/usr/bin/env python3
"""Build the shared Linux payload from the Flatpak's pinned native sources."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
PACKAGING = ROOT / "packaging"
APP_ID = "io.github.icfmp.Bible"
MODULES = ("sword", "libshumate", "reader-fonts")


def run(*command, **kwargs):
    """Run a build tool and stop at the first error."""
    subprocess.run(command, check=True, **kwargs)


def put(source, target, mode=0o644):
    """Install a regular file with a predictable mode."""
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    target.chmod(mode)


def manifest():
    """Read the selected dependencies using the same pins as Flatpak."""
    data = json.loads((PACKAGING / f"{APP_ID}.json").read_text())
    return {entry["name"]: entry for entry in data["modules"] if entry["name"] in MODULES}


def archive_name(source):
    """Use a stable local name for a manifest download."""
    return source.get("dest-filename") or source["url"].rsplit("/", 1)[-1]


def checked_file(cache, source, fetch=False):
    """Get a manifest input only if it matches its pinned digest."""
    path = cache / archive_name(source)
    if not path.is_file() and fetch:
        cache.mkdir(parents=True, exist_ok=True)
        download = path.with_suffix(path.suffix + ".part")
        try:
            run(
                "curl",
                "--fail",
                "--silent",
                "--show-error",
                "--location",
                "--retry",
                "2",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "-o",
                download,
                source["url"],
            )
            verify_digest(download, source)
            download.replace(path)
        finally:
            download.unlink(missing_ok=True)
    verify_digest(path, source)
    return path


def verify_digest(path, source):
    """Reject missing or modified source archives."""
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != source["sha256"]:
        raise SystemExit(f"SHA-256 mismatch: {path.name}")


def prepare(module, cache, source_dir):
    """Unpack and patch one upstream source tree in manifest order."""
    source_dir.mkdir()
    for source in module["sources"]:
        match source["type"]:
            case "archive":
                run(
                    "tar",
                    "-xf",
                    checked_file(cache, source),
                    "--strip-components=1",
                    "-C",
                    source_dir,
                )
            case "file":
                put(
                    PACKAGING / source["path"],
                    source_dir / source.get("dest", ".") / Path(source["path"]).name,
                )
            case "patch":
                run("patch", "--batch", "-p1", "-i", PACKAGING / source["path"], cwd=source_dir)
            case _:
                raise SystemExit(f"Unsupported source type: {source['type']}")


def install_sword(module, cache, work, private, notices, jobs):
    """Build the reader's SWORD ABI, the Python binding and the OSIS compiler."""
    source = work / "sword"
    build = work / "sword-build"
    prepare(module, cache, source)
    map_path = f"-ffile-prefix-map={work}=/usr/src/bible-build"
    env = dict(os.environ)
    for key in ("CFLAGS", "CXXFLAGS"):
        env[key] = f"{env.get(key, '')} {map_path}"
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
        "-DCMAKE_INSTALL_PREFIX=/usr",
        "-DCMAKE_INSTALL_LIBDIR=lib",
        "-DCMAKE_INSTALL_RPATH=$ORIGIN",
        "-DCMAKE_BUILD_WITH_INSTALL_RPATH=ON",
        env=env,
    )
    run("cmake", "--build", build, "--parallel", jobs, "--target", "sword", "osis2mod")
    # Locate the versioned shared object in CMake's build tree. No system
    # libsword or unversioned development link is installed on the host.
    library = next(path for path in build.rglob("libsword.so") if path.is_symlink())
    for path in library.parent.glob("libsword.so.*"):
        shutil.copy2(path, private / path.name, follow_symlinks=False)
    put(next(build.rglob("osis2mod")), private / "osis2mod", 0o755)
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
        private,
        "-o",
        wrapper,
        source / "bindings/swig/sword.i",
    )
    includes = subprocess.check_output(["python3-config", "--includes"], text=True).split()
    run(
        "c++",
        "-std=c++17",
        "-O2",
        *shlex.split(env["CXXFLAGS"]),
        "-shared",
        "-fPIC",
        *includes,
        f"-I{source / 'include'}",
        f"-I{source / 'bindings/swig'}",
        wrapper,
        f"-L{library.parent}",
        "-lsword",
        *shlex.split(env.get("LDFLAGS", "")),
        "-Wl,-rpath,$ORIGIN",
        "-o",
        private / "_Sword.so",
    )
    put(source / "LICENSE", notices / "sword/LICENSE")


def install_shumate(module, cache, work, private, notices, jobs):
    """Keep the same Shumate behavior on runtimes with older distro packages."""
    source = work / "shumate"
    build = work / "shumate-build"
    install = work / "shumate-install"
    prepare(module, cache, source)
    flags = f"{os.environ.get('CFLAGS', '')} -ffile-prefix-map={work}=/usr/src/bible-build"
    # Meson passes the link arguments as CFLAGS to g-ir-scanner. Its temporary
    # executable needs position-independent code when the distro requires PIE.
    # -fPIC also preserves the shared library's LTO code generation.
    links = f"{os.environ.get('LDFLAGS', '')} -fPIC"
    run(
        "meson",
        "setup",
        build,
        source,
        f"--prefix={install}",
        "--buildtype=release",
        *module["config-opts"],
        f"-Dc_args={flags.strip()}",
        f"-Dc_link_args={links.strip()}",
    )
    run("meson", "compile", "-C", build, "-j", jobs)
    run("meson", "install", "-C", build, "--no-rebuild")
    for path in (install / "lib").glob("libshumate-1.0.so.*"):
        shutil.copy2(path, private / path.name, follow_symlinks=False)
    put(
        install / "lib/girepository-1.0/Shumate-1.0.typelib",
        private / "girepository-1.0/Shumate-1.0.typelib",
    )
    put(source / "COPYING", notices / "libshumate/COPYING")


def install_fonts(module, cache, share, notices):
    """Install the same Roboto reader fonts and their accompanying licenses."""
    for source in module["sources"]:
        name = archive_name(source)
        if name.endswith(".ttf"):
            put(checked_file(cache, source), share / "fonts/bible-study" / name)
        elif name.endswith("-OFL.txt"):
            put(checked_file(cache, source), notices / "reader-fonts" / name)


def stage(destination, cache, jobs):
    """Stage filesystem content with no build-time modification of the host."""
    prefix = destination / "usr"
    private = prefix / "lib/bible-study"
    share = prefix / "share"
    notices = share / "doc/bible-study"
    shutil.copytree(
        ROOT / "bible", private / "bible", ignore=shutil.ignore_patterns("__pycache__", "*.pyc")
    )
    put(PACKAGING / "linux/bible", prefix / "bin/bible-study", 0o755)
    run("python3", "-m", "tools.localization", "build", "--share", share, cwd=ROOT)
    desktop = share / "applications" / f"{APP_ID}.desktop"
    desktop.write_text(desktop.read_text().replace("\nExec=bible\n", "\nExec=bible-study\n", 1))
    for path in sorted((PACKAGING / "icons").rglob("*")):
        if path.suffix not in {".svg", ".png"} or not path.name.startswith(APP_ID):
            continue
        relative = path.relative_to(PACKAGING / "icons")
        if len(relative.parts) == 2:
            relative = relative.parent / "apps" / relative.name
        put(path, share / "icons/hicolor" / relative)
    put(ROOT / "LICENSE", notices / "LICENSE")
    put(ROOT / "THIRD_PARTY_NOTICES.md", notices / "THIRD_PARTY_NOTICES.md")
    for directory, license_name in (
        ("jsword", "COPYING.LESSER"),
        ("libpalaso", "LICENSE"),
        ("icon-development-kit", "COPYING.md"),
    ):
        for name in (license_name, "provenance.json"):
            put(ROOT / "third_party" / directory / name, notices / directory / name)
    modules = manifest()
    with TemporaryDirectory(prefix="bible-build-") as directory:
        work = Path(directory)
        install_sword(modules["sword"], cache, work, private, notices, jobs)
        install_shumate(modules["libshumate"], cache, work, private, notices, jobs)
    install_fonts(modules["reader-fonts"], cache, share, notices)
    env = dict(os.environ, PYTHONPATH=str(private), PYTHONDONTWRITEBYTECODE="1")
    run(
        "python3",
        "-c",
        'import Sword; assert Sword.VerseKey("Gen.1.1").getOSISRef() == "Gen.1.1"; '
        'assert hasattr(Sword.SWMgr, "getModule")',
        env=env,
    )


def main():
    """Fetch verified build inputs or stage an app from a prepared source cache."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("fetch", "stage"))
    parser.add_argument("cache", type=Path)
    parser.add_argument("destination", type=Path, nargs="?")
    parser.add_argument("--jobs", default=os.environ.get("BIBLE_BUILD_JOBS", "2"))
    args = parser.parse_args()
    if args.action == "fetch":
        for module in manifest().values():
            for source in module["sources"]:
                if "url" in source and not archive_name(source).endswith(".deb"):
                    checked_file(args.cache, source, fetch=True)
    elif args.destination is None:
        parser.error("stage requires a destination")
    else:
        stage(args.destination.resolve(), args.cache.resolve(), args.jobs)


if __name__ == "__main__":
    main()
