"""Windows file leases and recoverable module directory moves."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import errno
import os
from pathlib import Path, PureWindowsPath
import sys
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable


class Overlapped(ctypes.Structure):
    """Win32 OVERLAPPED layout for a byte-range lease at offset zero."""

    _fields_ = [
        ("internal", ctypes.c_size_t),
        ("internal_high", ctypes.c_size_t),
        ("offset", wintypes.DWORD),
        ("offset_high", wintypes.DWORD),
        ("event", wintypes.HANDLE),
    ]


def acquire(path: Path, *, exclusive: bool) -> int:
    """Acquire a nonblocking file lease that the OS releases on close or exit."""
    import msvcrt

    if path.parent.is_symlink() or path.parent.is_junction() or path.is_symlink():
        raise ValueError("An aliased library lock cannot be used safely")
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = ctypes.WinDLL("kernel32", use_last_error=True).LockFileEx
    lock.argtypes = (
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(Overlapped),
    )
    lock.restype = wintypes.BOOL
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_BINARY, 0o600)
    flags = 1 | (2 if exclusive else 0)  # FAIL_IMMEDIATELY | EXCLUSIVE_LOCK
    if lock(msvcrt.get_osfhandle(fd), flags, 0, 1, 0, ctypes.byref(Overlapped())):
        return fd
    code = ctypes.get_last_error()
    os.close(fd)
    if code == 33:  # ERROR_LOCK_VIOLATION
        raise BlockingIOError(errno.EAGAIN, "The module is in use", path)
    raise ctypes.WinError(code)


def reserved_component(part: str) -> bool:
    """Reject Windows device names and paths interpreted as alternate data streams."""
    if sys.version_info >= (3, 13):
        from ntpath import isreserved

        return isreserved(part)
    return (
        part.endswith((" ", "."))
        or any(ord(char) < 32 or char in '<>:"|?*' for char in part)
        or PureWindowsPath(part).is_reserved()
    )


def module_lock_path(root: Path) -> Path:
    """Keep leases outside the directories that a transaction may rename."""
    return root.parent / ".reader-leases" / f"{root.name.casefold()}.lock"


def move(source: Path, destination: Path) -> None:
    """Move one complete tree without replacing an existing destination."""
    function = ctypes.WinDLL("kernel32", use_last_error=True).MoveFileExW
    function.argtypes = wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD
    function.restype = wintypes.BOOL
    if not function(str(source), str(destination), 8):  # MOVEFILE_WRITE_THROUGH
        raise ctypes.WinError(ctypes.get_last_error())


def pipe_output(process, checkpoint):
    """Poll a Windows anonymous pipe without blocking on a silent child process."""
    import msvcrt

    fd = process.stdout.fileno()
    handle = msvcrt.get_osfhandle(fd)
    peek = ctypes.WinDLL("kernel32", use_last_error=True).PeekNamedPipe
    peek.argtypes = (
        wintypes.HANDLE,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.LPDWORD,
        wintypes.LPDWORD,
        wintypes.LPDWORD,
    )
    peek.restype = wintypes.BOOL
    available = wintypes.DWORD()
    while True:
        checkpoint()
        if not peek(handle, None, 0, None, ctypes.byref(available), None):
            code = ctypes.get_last_error()
            if code == 109:  # ERROR_BROKEN_PIPE after the final bytes were read
                return
            raise ctypes.WinError(code)
        if available.value:
            yield os.read(fd, min(available.value, 8192))
        elif process.poll() is not None:
            return
        else:
            time.sleep(0.1)


def restore_layout(
    active: Path,
    backup: Path,
    scratch: Path,
    original: dict[str, str],
    target: dict[str, str],
    manifest: Callable[[Path], dict[str, str]],
    rename: Callable[[Path, Path], None] = move,
) -> None:
    """Restore the journaled layout from any interrupted move, verifying both trees first."""
    copies = {
        path: manifest(path)
        for path in (active, backup, scratch)
        if path.exists() or path.is_symlink()
    }
    originals = [path for path, digest in copies.items() if digest == original]
    targets = [path for path, digest in copies.items() if digest == target]
    if original == target and copies == {active: original, backup: target}:
        return
    if len(copies) != 2 or len(originals) != 1 or len(targets) != 1:
        raise ValueError("Module recovery found changed files; both copies were preserved")
    original_path, target_path = originals[0], targets[0]
    if target_path == active:
        target_path = scratch if original_path == backup else backup
        rename(active, target_path)
    if original_path != active:
        rename(original_path, active)
    if target_path != backup:
        rename(target_path, backup)
