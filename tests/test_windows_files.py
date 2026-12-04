"""Interrupted Windows module moves must preserve the two verified trees."""

from pathlib import Path
import tempfile
import unittest

from bible.module_lifecycle import tree_manifest
from bible.windows_files import restore_layout


class WindowsRecoveryTests(unittest.TestCase):
    def test_recover_each_interrupted_forward_and_reverse_move(self) -> None:
        layouts = (
            ("old", "new", None),
            (None, "new", "old"),
            ("new", None, "old"),
            ("new", "old", None),
            (None, "old", "new"),
            ("old", None, "new"),
        )
        for layout in layouts:
            with self.subTest(layout=layout), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                active, backup, scratch = (root / name for name in ("active", "backup", "scratch"))
                manifests = {}
                for path, version in zip((active, backup, scratch), layout, strict=True):
                    if version is not None:
                        path.mkdir()
                        (path / "text").write_text(version)
                        manifests[version] = tree_manifest(path)
                restore_layout(
                    active,
                    backup,
                    scratch,
                    manifests["old"],
                    manifests["new"],
                    tree_manifest,
                    Path.rename,
                )
                self.assertEqual((active / "text").read_text(), "old")
                self.assertEqual((backup / "text").read_text(), "new")
                self.assertFalse(scratch.exists())

    def test_recovery_refuses_a_locally_changed_tree(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            active, backup, scratch = (root / name for name in ("active", "backup", "scratch"))
            for path, version in ((backup, "new"), (scratch, "old")):
                path.mkdir()
                (path / "text").write_text(version)
            original, target = tree_manifest(scratch), tree_manifest(backup)
            (scratch / "text").write_text("local edit")
            with self.assertRaisesRegex(ValueError, "changed files"):
                restore_layout(
                    active, backup, scratch, original, target, tree_manifest, Path.rename
                )
            self.assertEqual((scratch / "text").read_text(), "local edit")
            self.assertEqual((backup / "text").read_text(), "new")
            self.assertFalse(active.exists())
