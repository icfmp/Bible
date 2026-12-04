"""Run native smoke tests through the setup installed into an isolated location."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import winreg

SMOKE = Path(__file__).with_name("smoke.py").resolve()


def run(command: str | list[str], env: dict[str, str], *, cwd: Path, timeout: int = 120) -> None:
    """Keep subprocess diagnostics available when a native check fails."""
    result = subprocess.run(
        command, cwd=cwd, env=env, capture_output=True, timeout=timeout, text=True, encoding="utf-8"
    )
    if result.stdout:
        print(result.stdout.strip(), flush=True)
    if result.stderr:
        print(result.stderr.strip(), file=sys.stderr, flush=True)
    result.check_returncode()


def wait_until_removed(uninstaller: Path) -> None:
    deadline = time.monotonic() + 30
    while uninstaller.exists() and time.monotonic() < deadline:
        time.sleep(0.25)
    if uninstaller.exists():
        raise ValueError("The Windows uninstaller did not remove the installation")


def main() -> None:
    """Test setup, window, populated-profile reinstall, offline reopen and removal."""
    installer = Path(sys.argv[1]).resolve()
    system = Path(os.environ["SystemRoot"])
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith(
            ("BIBLE_", "GDK_", "GI_", "GIO_", "XDG_", "PYTHON", "MSYS", "MINGW", "PKG_CONFIG")
        )
    }
    env["PATH"] = os.pathsep.join(str(path) for path in (system / "System32", system))
    with TemporaryDirectory(
        prefix="bible-installed-", dir=os.environ.get("RUNNER_TEMP")
    ) as directory:
        root = Path(directory)
        install = root / "Bible – application"
        profile = root / "Bible – profil étude"
        env.update(
            BIBLE_PROFILE_DIR=str(profile),
            BIBLE_WINDOWS_SMOKE=str(SMOKE),
            BIBLE_WINDOWS_BUNDLED="1",
        )

        def setup() -> None:
            # NSIS consumes the rest of the unquoted command line after /D=.
            destination = str(install).replace("/", "\\")
            command = subprocess.list2cmdline([str(installer), "/S"]) + " /D=" + destination
            run(command, env, cwd=root)
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Bible") as registry:
                actual, _ = winreg.QueryValueEx(registry, "InstallDir")
            assert Path(actual).resolve() == install.resolve(), (destination, actual)
            if not executable.is_file():
                raise ValueError(f"Setup registered its path but Bible.exe is missing: {actual}")

        def smoke(mode: str) -> None:
            assert executable.is_file()
            probe = 'import os,runpy; runpy.run_path(os.environ["BIBLE_WINDOWS_SMOKE"], run_name="__main__")'
            run([str(executable), "-c", probe, mode], env, cwd=root)

        executable = install / "runtime/bin/Bible.exe"
        setup()
        smoke("install")
        assert (profile / "SMOKE_KJV").is_file(), "The installed launcher did not execute Python"
        smoke("window")
        assert (profile / "SMOKE_WINDOW").read_text(encoding="ascii") == "PASS"
        files = [profile / name for name in ("notes.sqlite3", "highlights.json", "session.json")]
        snapshot = [hashlib.sha256(path.read_bytes()).digest() for path in files]
        # GIO's session daemon exits three seconds after its last client closes.
        time.sleep(3.2)
        setup()
        assert snapshot == [hashlib.sha256(path.read_bytes()).digest() for path in files]
        smoke("reopen")
        uninstaller = install / "Uninstall.exe"
        run([str(uninstaller), "/S"], env, cwd=root)
        wait_until_removed(uninstaller)
        assert not executable.exists()
        assert snapshot == [hashlib.sha256(path.read_bytes()).digest() for path in files]
        print(
            "PASS: native per-user installer, reinstall and uninstall preserved the profile",
            flush=True,
        )


if __name__ == "__main__":
    main()
