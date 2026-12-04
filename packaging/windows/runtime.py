"""Stage Bible's native Windows runtime independently of an installer."""

from __future__ import annotations

import hashlib
import importlib.util
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory
import sys
import sysconfig
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
PREFIX = Path(sys.base_prefix)
IGNORED = shutil.ignore_patterns(
    "__pycache__", "*.pyc", "*.pyo", "*.a", "*.la", "test", "tests", "icon-theme.cache"
)
GIR = "{http://www.gtk.org/introspection/core/1.0}"
APP_ID = "io.github.icfmp.Bible"


def portable(path: Path) -> PurePosixPath:
    """Compare MSYS2 paths even when sysconfig and os.walk mix separators."""
    return PurePosixPath(str(path).replace("\\", "/"))


def relative_to(path: Path, parent: Path) -> Path:
    return Path(portable(path).relative_to(portable(parent)).as_posix())


class Runtime:
    """Track where packaged files come from and resolve all native imports."""

    def __init__(self, path: Path, inputs: Path) -> None:
        self.path = path
        self.inputs = inputs
        self.distributed: set[str] = set()
        self.pending: list[Path] = []
        self.native: set[str] = set()
        self.typelibs: set[str] = set()

    def copy(self, source: Path, relative: Path) -> None:
        destination = self.path / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        if portable(source).is_relative_to(portable(PREFIX)):
            self.distributed.add(
                "ucrt64/" + portable(source).relative_to(portable(PREFIX)).as_posix().lower()
            )
        if destination.suffix.lower() in {".dll", ".pyd", ".exe"}:
            self.pending.append(destination)

    def tree(self, source: Path, relative: Path) -> None:
        """Copy the regular files in a selected component."""
        for folder, dirs, names in os.walk(source):
            dirs[:] = sorted(set(dirs) - IGNORED(folder, dirs))
            for name in sorted(set(names) - IGNORED(folder, names)):
                item = Path(folder) / name
                self.copy(item, relative / relative_to(item, source))

    def typelib(self, name: str) -> None:
        """Stage a GIR namespace, its imports and its native libraries."""
        if name in self.typelibs:
            return
        self.typelibs.add(name)
        prefix = self.inputs / "shumate" if name == "Shumate-1.0" else PREFIX
        root = ET.parse(prefix / "share/gir-1.0" / (name + ".gir")).getroot()
        self.copy(
            prefix / "lib/girepository-1.0" / (name + ".typelib"),
            Path("lib/girepository-1.0", name + ".typelib"),
        )
        for include in root.findall(GIR + "include"):
            self.typelib(f"{include.attrib['name']}-{include.attrib['version']}")
        namespace = root.find(GIR + "namespace")
        assert namespace is not None
        for library in namespace.get("shared-library", "").split(","):
            if library:
                self.dll(library)

    def dll(self, name: str) -> None:
        """Resolve a dependency locally or require Windows to supply it."""
        name = name.lower()
        if name in self.native:
            return
        self.native.add(name)
        relative = Path("bin", name)
        for directory in (self.inputs / "shumate/lib", PREFIX / "bin"):
            source = directory / name
            if source.is_file():
                self.copy(source, relative)
                return
        system = Path(os.environ["SystemRoot"], "System32", name)
        if not (name.startswith(("api-ms-win-", "ext-ms-win-")) or system.is_file()):
            raise ValueError(f"Unresolved Windows runtime import: {name}")

    def resolve(self) -> None:
        """Walk direct and delayed PE imports without inheriting the build PATH."""
        while self.pending:
            binary = self.pending.pop()
            information = subprocess.check_output(["objdump", "-p", binary], text=True)
            if "file format pei-x86-64" not in information:
                raise ValueError(f"Unexpected Windows binary architecture: {binary}")
            for name in re.findall(r"^\s*DLL Name:\s*(\S+)", information, re.MULTILINE):
                if name.lower() == "msys-2.0.dll":
                    raise ValueError(f"Non-native Windows dependency: {binary}")
                self.dll(name)

    def receipts(self) -> list[tuple[str, str, str]]:
        """Identify every MSYS2 package whose files are staged in the runtime."""
        pending = set(self.distributed)
        used = []
        for record in sorted((PREFIX.parent / "var/lib/pacman/local").glob("*/files")):
            paths = record.read_text(encoding="utf-8").splitlines()
            overlap = {path.lower() for path in paths} & pending
            if not overlap:
                continue
            fields = {
                rows[0].strip("%"): rows[1]
                for section in record.with_name("desc").read_text(encoding="utf-8").split("\n\n")
                if len(rows := section.splitlines()) > 1
            }
            used.append((fields["NAME"], fields.get("BASE", fields["NAME"]), fields["VERSION"]))
            for path in paths:
                if path.startswith("ucrt64/share/licenses/") and not path.endswith("/"):
                    relative = Path(path.removeprefix("ucrt64/"))
                    self.copy(PREFIX / relative, relative)
            pending -= overlap
        if pending:
            raise ValueError("Bundle files lack MSYS2 provenance: " + ", ".join(sorted(pending)))
        return used


def stage_launcher(runtime: Runtime) -> None:
    """Link the app's interpreter launcher with a Windows icon and DPI manifest."""
    with TemporaryDirectory(prefix="bible-win-launcher-") as directory:
        work = Path(directory)
        icon = work / "bible.ico"
        png = (ROOT / "packaging/icons/256x256" / (APP_ID + ".png")).read_bytes()
        icon.write_bytes(
            struct.pack("<HHHBBBBHHII", 0, 1, 1, 0, 0, 0, 0, 1, 32, len(png), 22) + png
        )
        resources = work / "app.rc"
        resources.write_text('1 ICON "bible.ico"\n1 24 "bible.manifest"\n', encoding="ascii")
        shutil.copyfile(Path(__file__).with_name("launcher.manifest"), work / "bible.manifest")
        subprocess.run(["windres", "app.rc", "app.o"], cwd=work, check=True)
        executable = work / "Bible.exe"
        subprocess.run(
            [
                "gcc",
                "-O2",
                "-municode",
                "-mwindows",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-I",
                sysconfig.get_path("include"),
                Path(__file__).with_name("launcher.c"),
                work / "app.o",
                "-L",
                str(PREFIX / "lib"),
                f"-lpython{sysconfig.get_python_version()}",
                "-lgdi32",
                "-lshell32",
                "-o",
                executable,
            ],
            check=True,
        )
        runtime.copy(executable, Path("bin/Bible.exe"))


def stage_graphics(runtime: Runtime) -> None:
    """Pack dynamically loaded image formats with relocatable filenames."""
    for directory in sorted((PREFIX / "lib/gdk-pixbuf-2.0").glob("*/loaders")):
        plugins = sorted(directory.glob("*.dll"))
        if not plugins:
            continue
        cache = subprocess.check_output(["gdk-pixbuf-query-loaders", *plugins], text=True)
        cache = re.sub(
            r'^"(?:[^"\n]*?)(lib[\\/]+gdk-pixbuf-2\.0[\\/]+[^"\n]+\.dll)"$',
            r'"\1"',
            cache,
            flags=re.MULTILINE | re.IGNORECASE,
        )
        if len(re.findall(r'^"lib[/\\]+gdk-pixbuf-2\.0[/\\]', cache, re.MULTILINE)) != len(plugins):
            raise ValueError("GDK Pixbuf cache contains an unrelocated or unusable module")
        for plugin in plugins:
            runtime.copy(plugin, relative_to(plugin, PREFIX))
        target = runtime.path / relative_to(directory.parent, PREFIX) / "loaders.cache"
        target.write_text(cache, encoding="utf-8", newline="\n")


def stage(inputs: Path, destination: Path) -> None:
    """Assemble a relocatable CPython app and exact native dependency receipts."""
    runtime = Runtime(destination, inputs)
    stdlib = Path(sysconfig.get_path("stdlib"))
    site = Path(sysconfig.get_path("purelib"))
    relative_stdlib = relative_to(stdlib, PREFIX)
    relative_site = relative_to(site, PREFIX)
    for folder in stdlib.iterdir():
        if portable(folder) != portable(site) and folder.name not in IGNORED(stdlib, [folder.name]):
            if folder.is_dir():
                runtime.tree(folder, relative_stdlib / folder.name)
            elif folder.suffix not in {".a", ".la", ".pc"}:
                runtime.copy(folder, relative_stdlib / folder.name)
    for package in ("gi", "cairo", "babel"):
        runtime.tree(site / package, relative_site / package)
        for metadata in site.glob(package + "-*.dist-info"):
            runtime.tree(metadata, relative_site / metadata.name)
    runtime.tree(ROOT / "bible", relative_site / "bible")
    runtime.copy(inputs / "Sword.py", relative_site / "Sword.py")
    runtime.copy(inputs / "_Sword.pyd", relative_site / "_Sword.pyd")
    runtime.copy(inputs / "osis2mod.exe", Path("bin/osis2mod.exe"))
    stage_launcher(runtime)
    stage_graphics(runtime)
    certificate = Path("etc/ssl/certs/ca-bundle.crt")
    runtime.copy(PREFIX / certificate, certificate)
    runtime.copy(PREFIX / "bin/gdbus.exe", Path("bin/gdbus.exe"))
    for namespace in (
        "Gtk-4.0",
        "Adw-1",
        "Shumate-1.0",
        "PangoCairo-1.0",
        "GdkWin32-4.0",
        "GLibWin32-2.0",
        "GioWin32-2.0",
    ):
        runtime.typelib(namespace)
    for path in (PREFIX / "lib/gio/modules").glob("*.dll"):
        runtime.copy(path, relative_to(path, PREFIX))
    for directory in ("share/icons/Adwaita", "share/icons/hicolor", "share/iso-codes/json"):
        runtime.tree(PREFIX / directory, Path(directory))
    for icon in (ROOT / "packaging/icons").rglob(APP_ID + ".*"):
        relative = icon.relative_to(ROOT / "packaging/icons")
        if icon.suffix in {".svg", ".png"}:
            if len(relative.parts) == 2:
                relative = relative.parent / "apps" / relative.name
            runtime.copy(icon, Path("share/icons/hicolor") / relative)
    for theme in ("Adwaita", "hicolor"):
        subprocess.run(["gtk4-update-icon-cache", destination / "share/icons" / theme], check=True)
    for schema in (PREFIX / "share/glib-2.0/schemas").glob("*.xml"):
        runtime.copy(schema, relative_to(schema, PREFIX))
    subprocess.run(
        ["glib-compile-schemas", "--strict", destination / "share/glib-2.0/schemas"], check=True
    )
    runtime.tree(inputs / "share/locale", Path("share/locale"))
    for locale in sorted((inputs / "share/locale").iterdir()):
        for library in ("gtk40", "libadwaita", "glib20", "iso_639-3"):
            relative = Path("share/locale", locale.name, "LC_MESSAGES", library + ".mo")
            if (PREFIX / relative).is_file():
                runtime.copy(PREFIX / relative, relative)
    runtime.copy(ROOT / "LICENSE", Path("LICENSE"))
    runtime.copy(ROOT / "THIRD_PARTY_NOTICES.md", Path("THIRD_PARTY_NOTICES.md"))

    spec = importlib.util.spec_from_file_location("inputs", ROOT / "packaging/linux/stage.py")
    assert spec and spec.loader
    sources = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sources)
    fonts = sources.manifest()["reader-fonts"]
    cache = inputs / "upstream"
    for entry in fonts["sources"]:
        sources.checked_file(cache, entry, fetch=True)
    sources.install_fonts(fonts, cache, destination / "share", destination / "share/licenses")
    runtime.resolve()
    (destination / "BUILD_PACKAGES.tsv").write_text(
        "".join("\t".join(receipt) + "\n" for receipt in runtime.receipts()),
        encoding="utf-8",
        newline="\n",
    )
    shutil.copyfile(inputs / "SOURCE_COMMIT", destination / "SOURCE_COMMIT")
    # Keep a portable integrity manifest for independent installer verification.
    with (destination / "SHA256SUMS").open("w", newline="\n", encoding="utf-8") as manifest:
        for path in sorted(destination.rglob("*")):
            if path.is_file() and path != destination / "SHA256SUMS":
                with path.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                manifest.write(
                    f"{digest}  {portable(path).relative_to(portable(destination)).as_posix()}\n"
                )


if __name__ == "__main__":
    stage(*(Path(argument).resolve() for argument in sys.argv[1:]))
