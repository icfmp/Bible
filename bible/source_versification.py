"""Small source-specific native indexes; no Scripture cache or inferred mapping."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from os import PathLike
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from .versification_mapping import MappingTable

import ctypes
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import sys

# Declared Paratext source conventions. These are not guesses from a title,
# language or the shape of a canon. A verified source index must independently
# match the declared convention for each enabled book. Other books must not
# revoke an independently verified capability or acquire an inferred mapping.
SOURCE_CONVENTIONS: Mapping[object, str] = {"org": "Original", "eng": "KJV"}
_reference_conventions: dict[str, MappingTable] = {}


def reference_convention(system: str) -> str | None:
    """Return only the convention registered for a verified source index."""
    data = reference_mapping(system)
    return data["declared_convention"]["system"] if data else None


def reference_mapping(system: str) -> MappingTable | None:
    """Return the verified source capability, without inferring missing mappings."""
    return _reference_conventions.get(system)


def declared_mapping(path: Path, receipt: Mapping[str, object]) -> MappingTable | None:
    """Expose only declared verified convention books with unchanged native/source addressing."""
    convention = SOURCE_CONVENTIONS.get(receipt.get("source_numbering"))
    if not convention or receipt.get("all_text_notes_headings_verified") is not True:
        return None
    lines = path.read_text("ascii").splitlines()
    system = lines[0].removeprefix("BIBLE-VRS-1 ")
    if receipt.get("storage_numbering") != system:
        return None
    canon: dict[str, list[int]] = {}
    for line in lines[1:]:
        _, book, count, *maxima = line.split()
        canon[book] = list(map(int, maxima))
        if int(count) != len(maxima):
            return None
    from .versification_mapping import table

    declared = table(convention)
    if declared is None:
        return None
    # Address remapping is a storage detail, not proof of verse equivalence.
    # Its presence elsewhere must not disable unchanged public books. Keep
    # every transformed book unavailable until its correspondence is verified.
    transformed: set[str] = set()
    if receipt.get("source_addresses_sha256"):
        from .source_units import AddressIndex

        try:
            addresses = AddressIndex.load(path.parent)
        except (OSError, ValueError):
            return None
        if addresses is None:
            return None
        transformed.update(ref.split(".")[0] for ref in addresses.chapters)
        if addresses.sections:
            transformed.update(addresses.sections.order)
    books = sorted(
        book
        for book, sizes in canon.items()
        if book not in transformed and sizes == declared["canon"].get(book)
    )
    if not books:
        return None
    return dict(canon=canon, declared_convention=dict(system=convention, books=books))


def register_convention(path: Path, receipt: Mapping[str, object]) -> None:
    """Refresh cached convention capability from the current verified source index/receipt."""
    system = path.read_text("ascii").splitlines()[0].removeprefix("BIBLE-VRS-1 ")
    data = declared_mapping(path, receipt)
    if _reference_conventions.get(system) == data:
        return
    if data:
        _reference_conventions[system] = data
    else:
        _reference_conventions.pop(system, None)
    from .versification_mapping import table

    table.cache_clear()


def write_index(
    path: str | PathLike[str],
    system: str,
    canon: Mapping[str, Sequence[int]],
    testaments: Mapping[str, int],
) -> str:
    """Serialize a bounded actual source canon for native storage without inventing verse correspondence."""
    if not re.fullmatch(r"YouVersion[1-9][0-9]{0,8}", system):
        raise ValueError("Invalid source index identity")
    rows = ["BIBLE-VRS-1 " + system]
    if not 1 <= len(canon) <= 100:
        raise ValueError("Invalid source book count")
    for book, maxima in canon.items():
        if (
            not re.fullmatch(r"[1-5]?[A-Za-z][A-Za-z0-9]{1,15}", book)
            or not 1 <= len(maxima) <= 255
        ):
            raise ValueError("Invalid source book index")
        if any(type(n) is not int or not 0 <= n <= 2000 for n in maxima):
            raise ValueError("Invalid source verse count")
        rows.append(f"{testaments[book]} {book} {len(maxima)} " + " ".join(map(str, maxima)))
    data = ("\n".join(rows) + "\n").encode("ascii")
    if len(data) > 262144:
        raise ValueError("Source reference index too large")
    Path(path).write_bytes(data)
    return hashlib.sha256(data).hexdigest()


@lru_cache(maxsize=1)
def native_loader() -> tuple[ctypes.PyDLL, Callable[[bytes], int]]:
    """Find the packaged native source-index registrar or fail explicitly when unavailable."""
    import Sword

    candidates = [
        str(Path(Sword.__file__).parent.parent / "libsword.so"),
        "libsword.so",
        "libsword.so.1.9.0",
    ]
    if sys.platform == "win32":
        binding = getattr(Sword, "_Sword", None)
        candidates = [binding.__file__] if binding is not None else []
    for candidate in candidates:
        try:
            # Retain the Python GIL while mutating the shared SWORD registry.
            library = ctypes.PyDLL(candidate)
            function = library.bible_register_source_index
            function.argtypes = [ctypes.c_char_p]
            function.restype = ctypes.c_int
            # argtypes/restype above establish the native ABI at this boundary.
            return library, cast("Callable[[bytes], int]", function)
        except (OSError, AttributeError):
            continue
    raise ValueError("Packaged source reference-index support is required")


def register_index(path: str | PathLike[str], *, verified: bool = True) -> None:
    """Register a bounded source index, checking its receipt hash before exposing verified mapping capability."""
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 262144:
        raise ValueError("Invalid source reference index")
    data = path.read_bytes()
    if verified:
        receipt = path.parent / ".verified.json"
        if receipt.stat().st_size > 16384:
            raise ValueError("Invalid source verification receipt")
        expected = json.loads(receipt.read_text()).get("reference_index_sha256")
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError("Source reference index changed")
    _, function = native_loader()
    if function(str(path).encode()) != 0:
        raise ValueError("Source reference index is invalid or conflicts with an open edition")
    if verified:
        register_convention(path, json.loads(receipt.read_text()))
