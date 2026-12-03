#!/usr/bin/env python3
"""Assemble the Debian 13 GTK userspace for the x86-64 AppImage candidate."""

import os
from pathlib import Path
import re
import subprocess
import sys

from stage import put, run

MULTIARCH = "lib/x86_64-linux-gnu"
PYTHON = f"{sys.version_info.major}.{sys.version_info.minor}"
# Application-facing data, Python code, and modules that GTK/GI load by name.
# Shared-library dependencies of these files are picked up by ldd.
RUNTIME_PACKAGES = (
    "python3-minimal",
    f"python{PYTHON}-minimal",
    f"libpython{PYTHON}-minimal",
    f"libpython{PYTHON}-stdlib",
    "python3-gi",
    "python3-gi-cairo",
    "python3-cairo",
    "python3-babel",
    "python-babel-localedata",
    "iso-codes",
    "adwaita-icon-theme",
    "hicolor-icon-theme",
    "libgtk-4-1",
    "libgtk-4-common",
    "libadwaita-1-0",
    "gir1.2-adw-1",
    "gir1.2-gtk-4.0",
    "gir1.2-harfbuzz-0.0",
    "gir1.2-pango-1.0",
    "gir1.2-glib-2.0",
    "gir1.2-girepository-2.0",
    "gir1.2-freedesktop",
    "gir1.2-gdkpixbuf-2.0",
    "gir1.2-graphene-1.0",
    "gir1.2-soup-3.0",
    "gsettings-desktop-schemas",
    "glib-networking",
    "librsvg2-2",
    "dconf-gsettings-backend",
)
PATH_PREFIXES = (
    "/usr/bin/python3",
    "/usr/lib/python3",
    f"/usr/{MULTIARCH}/",
    "/usr/share/glib-2.0/schemas/",
    "/usr/share/icons/",
    "/usr/share/iso-codes/",
    "/usr/share/python-babel-localedata/",
    "/usr/share/gtk-4.0/",
)
# glibc, GL drivers, and user session services must agree with the host.
HOST_LIBRARY = re.compile(
    r"^(?:ld-linux|lib(?:c|m|pthread|resolv|dl|rt|util|nss_[^.]*)\.so\."
    r"|lib(?:GLX|EGL|GLdispatch|OpenGL|GL|gbm|drm|vulkan)\.so\.)"
)


def files(package):
    """List a distro package's installed regular files and symlinks."""
    for name in subprocess.check_output(["dpkg-query", "-L", package], text=True).splitlines():
        path = Path(name)
        if path.is_file() or path.is_symlink():
            yield path


def owner(path):
    """Identify a bundled library's source package even on an usr-merged host."""
    alternatives = [str(path), str(path).removeprefix("/usr")]
    for name in alternatives:
        result = subprocess.run(["dpkg-query", "-S", name], capture_output=True, text=True)
        if result.returncode == 0:
            return result.stdout.split(": ", 1)[0].splitlines()[0]
    raise SystemExit(f"No Debian package owns runtime file {path}")


def dynamic_libraries(path, private):
    """Resolve ELF dependencies, catching incomplete build environments early."""
    with path.open("rb") as stream:
        if stream.read(4) != b"\x7fELF":
            return
    result = subprocess.run(
        ["ldd", path],
        capture_output=True,
        text=True,
        env=dict(os.environ, LD_LIBRARY_PATH=str(private)),
    )
    if "not found" in result.stdout:
        raise SystemExit(f"Unresolved dependency of {path}:\n{result.stdout}")
    for line in result.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "=>" and parts[2].startswith("/"):
            yield parts[0], Path(parts[2]).resolve()


def copy(path, target):
    """Copy a runtime file, resolving links that would point outside the AppDir."""
    if path.is_dir():
        return
    if path.is_symlink() and path.readlink().is_absolute():
        put(path, target, 0o755 if os.access(path, os.X_OK) else 0o644)
    elif path.is_symlink():
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_symlink() and not target.exists():
            target.symlink_to(path.readlink())
    else:
        put(path, target, 0o755 if os.access(path, os.X_OK) else 0o644)


def bundle(appdir, package_list):
    """Copy data, resolve native libraries, and record exact distro source versions."""
    private = appdir / "usr/lib/bible-study"
    packages = set(RUNTIME_PACKAGES)
    for package in RUNTIME_PACKAGES:
        for path in files(package):
            name = str(path)
            if name.startswith(PATH_PREFIXES) and not name.endswith(
                (".pyc", ".pyo", "/icon-theme.cache", "/gschemas.compiled", "/giomodule.cache")
            ):
                copy(path, appdir / name.lstrip("/"))
    elf_files = sorted(
        path for path in (appdir / "usr").rglob("*") if path.is_file() and not path.is_symlink()
    )
    for path in elf_files:
        for name, source in dynamic_libraries(path, private):
            if HOST_LIBRARY.match(name) or source.is_relative_to(private):
                continue
            destination = appdir / "usr" / MULTIARCH / name
            if not destination.exists():
                packages.add(owner(source))
                copy(source, destination)
    schemas = appdir / "usr/share/glib-2.0/schemas"
    run("glib-compile-schemas", schemas)
    run("gio-querymodules", appdir / "usr" / MULTIARCH / "gio/modules")
    notices = appdir / "usr/share/doc"
    with package_list.open("w") as stream:
        for package in sorted(packages):
            name = package.partition(":")[0]
            location = Path("/usr/share/doc") / name / "copyright"
            put(location, notices / name / "copyright")
            run(
                "dpkg-query",
                "-W",
                "-f",
                "${binary:Package}\t${Version}\t${source:Package}\t${source:Version}\n",
                package,
                stdout=stream,
            )
            stream.flush()
    put(package_list, notices / "bible-study/appimage-debian-sources.tsv")


if __name__ == "__main__":
    bundle(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
