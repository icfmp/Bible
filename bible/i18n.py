"""GNU gettext messages and locale formatting for the application interface."""

from __future__ import annotations

from functools import lru_cache
import gettext
import json
import locale
import os
from pathlib import Path
import re
import sys
import unicodedata
from typing import TYPE_CHECKING
from .profile_paths import profile_root

if TYPE_CHECKING:
    from babel import Locale


def _application_language() -> str | None:
    """Read the existing UI choice at startup, independently of Library preferences."""
    try:
        with (profile_root() / "application-preferences.json").open("rb") as stream:
            data = stream.read(8193)
        if len(data) <= 8192:
            value = json.loads(data)
            selected = value.get("ui_language") if value.get("version") == 1 else None
            if isinstance(selected, str) and selected in ("en", "fr"):
                return selected
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return None


def _locale_directory() -> Path:
    """Use the packaged domain or the contributor's local build directory."""
    override = os.environ.get("BIBLE_LOCALEDIR")
    if override:
        return Path(override)
    source = Path(__file__).resolve()
    return (
        Path("/app/share/locale") if source.is_relative_to("/app") else source.parents[1] / "locale"
    )


def _normalize(value: str) -> str:
    """Keep language, script and region while removing encoding and libc modifiers."""
    value = value.partition("@")[0].partition(".")[0].replace("-", "_")
    if value in ("C", "POSIX"):
        return "en"
    if not re.fullmatch(r"[A-Za-z]{2,3}(?:_[A-Za-z0-9]{2,8}){0,3}", value):
        return ""
    parts = value.split("_")
    return "_".join(
        (parts[0].lower(), *(p.title() if len(p) == 4 else p.upper() for p in parts[1:]))
    )


def system_language() -> str:
    """Select the first installed catalogue in the standard locale preference chain."""
    default = locale.getlocale(getattr(locale, "LC_MESSAGES", locale.LC_CTYPE))[0] or "en"
    if sys.platform == "win32":
        import ctypes

        name = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(name, len(name)):
            default = name.value
    native = next(
        (os.environ[name] for name in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(name)),
        default,
    )
    candidates = [*os.environ.get("LANGUAGE", "").split(":"), native, "en"]
    for value in candidates:
        requested = _normalize(value)
        if requested and (
            requested.split("_")[0] == "en"
            or gettext.find("bible", str(_locale_directory()), [requested])
        ):
            return requested
    return "en"


LANGUAGE = _application_language() or system_language()

# Sorting may share libc state. Set collation once before workers start.
try:
    locale.setlocale(locale.LC_COLLATE, locale.normalize(f"{LANGUAGE}.UTF-8"))
    _native_collation = True
except locale.Error:
    _native_collation = False


@lru_cache(maxsize=12)
def _catalogue(language: str) -> gettext.NullTranslations:
    return gettext.translation(
        "bible", localedir=_locale_directory(), languages=[language], fallback=True
    )


def N_(message: str) -> str:
    """Mark an application message for extraction when translation happens at display time."""
    return message


def tr(message: str, *, language: str | None = None) -> str:
    """Translate an interface message or return its English source."""
    return _catalogue(language or LANGUAGE).gettext(message)


def trn(singular: str, plural: str, count: int) -> str:
    """Choose a plural according to the active catalogue's rule."""
    return _catalogue(LANGUAGE).ngettext(singular, plural, count)


def trc(context: str, message: str) -> str:
    """Translate a message with a scope that distinguishes otherwise identical labels."""
    return _catalogue(LANGUAGE).pgettext(context, message)


@lru_cache(maxsize=16)
def formatting_locale(language: str) -> Locale:
    """Use CLDR for the locale or its language when the region is unrecognized."""
    from babel import Locale, UnknownLocaleError

    try:
        return Locale.parse(language) if "_" in language else Locale(language)
    except (ValueError, UnknownLocaleError):
        base = language.split("_", 1)[0]
        try:
            return Locale(base)
        except (ValueError, UnknownLocaleError):
            return Locale("en")


def number(value: int | float) -> str:
    """Format a UI quantity in the effective locale without changing a source reference."""
    from babel.numbers import format_decimal

    return format_decimal(value, locale=formatting_locale(LANGUAGE))


def collation_key(text: str) -> str:
    """Use native collation or an accent-insensitive fallback on minimal systems."""
    value = text.casefold()
    if not _native_collation:
        value = "".join(
            c for c in unicodedata.normalize("NFD", value) if not unicodedata.combining(c)
        )
    return locale.strxfrm(value)
