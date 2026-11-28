"""Verify interface locale selection, interpolation and catalogue fallback."""

from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest
from unittest.mock import patch

from bible import i18n


class CatalogueTests(unittest.TestCase):
    def test_system_fallback_skips_missing_language_and_handles_region(self):
        with patch.dict(os.environ, {"LANGUAGE": "zz:fr-CA.UTF-8:en"}, clear=True):
            self.assertEqual(i18n.system_language(), "fr_CA")
        with patch.dict(os.environ, {"LANGUAGE": "zz", "LC_MESSAGES": "en_GB.UTF-8"}, clear=True):
            self.assertEqual(i18n.system_language(), "en_GB")
        with patch.dict(os.environ, {"LANGUAGE": "zz", "LC_ALL": "C.UTF-8"}, clear=True):
            self.assertEqual(i18n.system_language(), "en")

    def test_unrecognized_region_uses_the_primary_language_for_formatting(self):
        with patch.object(i18n, "LANGUAGE", "fr_XX"):
            self.assertEqual(i18n.tr("Study"), "Étude")
            self.assertEqual(i18n.number(1234.5), "1 234,5")

    def test_saved_interface_choice_does_not_read_or_rewrite_library_filter(self):
        values = '{"version":1,"ui_language":"en","library_language":"de"}'
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"XDG_DATA_HOME": tmp}):
            root = Path(tmp) / "bible"
            root.mkdir()
            path = root / "application-preferences.json"
            path.write_text(values, encoding="utf-8")
            self.assertEqual(i18n._application_language(), "en")
            self.assertEqual(path.read_text(encoding="utf-8"), values)

    def test_catalogue_plural_context_and_placeholders(self):
        with patch.object(i18n, "LANGUAGE", "fr"):
            self.assertEqual(i18n.tr("Study"), "Étude")
            self.assertEqual(i18n.trc("file chooser", "Open"), "Ouvrir")
            self.assertEqual(
                i18n.trn("{count} note", "{count} notes", 0).format(count=i18n.number(0)), "0 note"
            )
            self.assertEqual(i18n.number(1234.5), "1\u202f234,5")
        with patch.object(i18n, "LANGUAGE", "en"):
            self.assertEqual(i18n.trn("{count} note", "{count} notes", 0), "{count} notes")
            self.assertEqual(
                i18n.tr("This source has no catalogue entry."),
                "This source has no catalogue entry.",
            )
