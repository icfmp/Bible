"""Include a local Mach-O dependency closure and remove builder load paths."""

from collections import deque
import os
from pathlib import Path
import re
import shutil
import subprocess


def output(*args: str | Path) -> str:
    """Return UTF-8 output from a native build tool."""
    return subprocess.check_output(args, text=True)


def run(*args: str | Path) -> None:
    """Run a native build tool."""
    subprocess.run(args, check=True)


def is_macho(path: Path) -> bool:
    """Identify native files without invoking file(1) for the Python stdlib."""
    with path.open("rb") as stream:
        return stream.read(4) in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf")


def system_library(path: str) -> bool:
    """Allow only system libraries and Apple frameworks to stay external."""
    return path.startswith(("/usr/lib/", "/System/Library/"))


class Libraries:
    """Stage and audit libraries for a single-architecture local test build."""

    def __init__(self, bundle: Path, libdirs: list[Path]) -> None:
        self.bundle = bundle
        self.frameworks = bundle / "Contents/Frameworks"
        self.frameworks.mkdir(parents=True)
        self.libdirs = libdirs
        self.sources: dict[Path, Path] = {}
        self.destinations: dict[Path, Path] = {}
        self.pending: deque[Path] = deque()

    def binary(self, source: Path, target: Path | None = None) -> Path:
        """Copy each library's real contents and remember its original origin."""
        source = source.resolve(strict=True)
        if source in self.destinations:
            return self.destinations[source]
        target = target or self.frameworks / source.name
        if target in self.sources:
            if self.sources[target] != source:
                raise ValueError(f"Native library filename collision: {target.name}")
        else:
            if target != source:
                shutil.copyfile(source, target)
            target.chmod(0o755)
            self.sources[target] = source
            self.destinations[source] = target
            self.pending.append(target)
        return target

    def resolve(self, name: str, origin: Path) -> Path:
        """Resolve builder load names with explicit toolchain search directories."""
        if name.startswith("@loader_path/"):
            path = origin.parent / name.removeprefix("@loader_path/")
            if path.is_file():
                return path
        if name.startswith("/") and Path(name).is_file():
            return Path(name)
        leaf = Path(name).name
        for directory in (origin.parent, *self.libdirs):
            candidate = directory / leaf
            if candidate.is_file():
                return candidate
        raise FileNotFoundError(f"{origin.name} requires {name}")

    def typelib_library(self, name: str, gir: Path) -> str:
        """Have the introspection loader use the app executable's run path."""
        if system_library(name):
            return name
        source = self.resolve(name, gir)
        destination = self.binary(source, self.frameworks / Path(name).name)
        return f"@rpath/{destination.name}"

    @staticmethod
    def dependencies(path: Path) -> list[str]:
        """Read dependent load commands, excluding the dylib's own identity."""
        lines = output("otool", "-L", path).splitlines()[1:]
        names = [line.strip().split(" (compatibility version ", 1)[0] for line in lines]
        identity = {line.strip() for line in output("otool", "-D", path).splitlines()[1:]}
        return [name for name in names if name and name not in identity]

    def close(self) -> None:
        """Rewrite dynamic links through the copied private library closure."""
        while self.pending:
            target = self.pending.popleft()
            origin = self.sources[target]
            changes = []
            if output("otool", "-D", target).splitlines()[1:]:
                changes.extend(("-id", f"@rpath/{target.name}"))
            for name in self.dependencies(target):
                if system_library(name):
                    continue
                source = self.resolve(name, origin)
                private = self.binary(source, self.frameworks / Path(name).name)
                relative = os.path.relpath(private, target.parent)
                changes.extend(("-change", name, f"@loader_path/{relative}"))
            commands = output("otool", "-l", target)
            for original in re.findall(
                r"cmd LC_RPATH\s+cmdsize \d+\s+path (.+) \(offset ", commands
            ):
                if original.startswith("/") and not system_library(original):
                    changes.extend(("-delete_rpath", original))
            if changes:
                run("install_name_tool", *changes, target)

    def audit_and_sign(self) -> None:
        """Verify bundle loads and re-sign modified code before signing the app."""
        bundle_root = self.bundle.resolve()
        for path in sorted(self.sources):
            if output("lipo", "-archs", path).strip() != "arm64":
                raise ValueError(f"Expected ARM64 only: {path}")
            for name in self.dependencies(path):
                if system_library(name):
                    continue
                if name.startswith("@loader_path/"):
                    linked = path.parent / name.removeprefix("@loader_path/")
                    if linked.is_file() and linked.resolve().is_relative_to(bundle_root):
                        continue
                raise ValueError(f"Unbundled load name: {path.name}: {name}")
            run("codesign", "--force", "--sign", "-", path)
        run("codesign", "--force", "--sign", "-", self.bundle)
        run("codesign", "--verify", "--deep", "--strict", self.bundle)

    def minimum_macos(self, floor: str) -> str:
        """Use the highest deployment version required by the assembled code."""
        versions = [floor]
        for path in self.sources:
            commands = output("otool", "-l", path)
            versions.extend(re.findall(r"^\s*minos\s+([0-9.]+)$", commands, re.MULTILINE))
            versions.extend(
                re.findall(r"cmd LC_VERSION_MIN_MACOSX\s+cmdsize \d+\s+version ([0-9.]+)", commands)
            )
        return max(versions, key=lambda version: tuple(int(part) for part in version.split(".")))
