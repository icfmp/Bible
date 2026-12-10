"""Exercise the shared repository and public-release gates independently of Pages."""

from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import release_channel
from tools.flatpak_channel import APP_ID, channel_ref, prepare, run


@unittest.skipUnless(
    all(shutil.which(command) for command in ("flatpak", "ostree", "gpg")),
    "Native Flatpak and OSTree tools are required",
)
class SharedRepositoryTests(unittest.TestCase):
    def test_publishing_one_channel_keeps_other_signed_refs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, redirect_stdout(io.StringIO()):
            root = Path(temporary)
            build = root / "build"
            (build / "files").mkdir(parents=True)
            (build / "export").mkdir()
            (build / "files/sentinel").write_text("Fixture contents\n")
            (build / "metadata").write_text(
                f"[Application]\nname={APP_ID}\nruntime=org.gnome.Platform/x86_64/49\n"
                "sdk=org.gnome.Sdk/x86_64/49\ncommand=unused\n"
            )
            package_repo = root / "build-repo"
            bundle = root / "Bible.flatpak"
            run("flatpak", "build-export", package_repo, build, "master")
            run("flatpak", "build-bundle", package_repo, bundle, APP_ID, "master")
            gpg_home = root / "gpg"
            gpg_home.mkdir(mode=0o700)
            run(
                "gpg",
                "--homedir",
                gpg_home,
                "--batch",
                "--passphrase",
                "",
                "--quick-generate-key",
                "Bible channel fixture <channel-fixture@example.invalid>",
                "rsa2048",
                "sign",
                "1d",
            )
            keys = run("gpg", "--homedir", gpg_home, "--with-colons", "--list-keys")
            fingerprint = next(
                line.split(":")[9] for line in keys.splitlines() if line.startswith("fpr:")
            )
            site = root / "site"
            source = "a" * 40
            (site / "alpha").mkdir(parents=True)
            (site / f"alpha/Bible-{source}-sources.tar.gz").write_bytes(
                b"corresponding fixture source"
            )
            base = "http://127.0.0.1:8080"
            versions = {}
            for channel in ("alpha", "beta", "stable", "nightly"):
                versions[channel] = prepare(
                    bundle,
                    site,
                    base,
                    gpg_home,
                    fingerprint,
                    source,
                    "123",
                    "1",
                    allow_loopback=True,
                    channel=channel,
                )
            legacy = (site / "alpha/provenance.json").read_bytes()
            nightly = prepare(
                bundle,
                site,
                base,
                gpg_home,
                fingerprint,
                source,
                "124",
                "2",
                allow_loopback=True,
                channel="nightly",
            )
            self.assertNotEqual(versions["nightly"]["flatpak_commit"], nightly["flatpak_commit"])
            versions["nightly"] = nightly
            self.assertEqual((site / "alpha/provenance.json").read_bytes(), legacy)
            self.assertIn(
                'class="button" href="stable/Bible.flatpakref"', (site / "index.html").read_text()
            )
            client = root / "client"
            client.mkdir()
            run("ostree", f"--repo={client}", "init", "--mode=archive-z2")
            run(
                "ostree",
                f"--repo={client}",
                "remote",
                "add",
                "--set=gpg-verify-summary=true",
                f"--gpg-import={site / 'alpha/bible-alpha.gpg'}",
                "origin",
                (site / "alpha/repo").as_uri(),
            )
            for channel, receipt in versions.items():
                ref = channel_ref(channel)
                run("ostree", f"--repo={client}", "pull", "origin", ref)
                self.assertEqual(
                    run("ostree", f"--repo={client}", "rev-parse", f"origin:{ref}"),
                    receipt["flatpak_commit"],
                )
                descriptor = (site / channel / "Bible.flatpakref").read_text().splitlines()
                self.assertIn(f"Branch={channel}", descriptor)
                self.assertIn(f"Url={base}/alpha/repo", descriptor)


class ReleaseReceiptTests(unittest.TestCase):
    def test_macos_attachments_enforce_the_selected_signing_mode(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary, sources, assets = (root / name for name in ("binary", "sources", "assets"))
            assets.mkdir()
            for directory in (binary, sources):
                directory.mkdir()
                for name, value in (
                    ("SOURCE_COMMIT", "a" * 40),
                    ("BREW_RUNTIME.tsv", "packages"),
                    ("BUILD_TOOLS.json", "{}"),
                ):
                    (directory / name).write_text(value + "\n")
            dmg = binary / "Bible-arm64-test.dmg"
            dmg.write_bytes(b"DMG fixture")
            (sources / "SHA256SUMS").write_text(
                "".join(
                    f"{release_channel.checksum(path)}  {path.name}\n" for path in sources.iterdir()
                )
            )
            with (
                patch.object(release_channel, "BINARY", binary),
                patch.object(release_channel, "SOURCES", sources),
                patch.object(release_channel, "ASSETS", assets),
            ):
                for actual, other in (("adhoc", "notarized"), ("notarized", "adhoc")):
                    with self.subTest(actual=actual):
                        (binary / "SIGNING_MODE").write_text(actual + "\n")
                        (binary / "SHA256SUMS").write_text(
                            "".join(
                                f"{release_channel.checksum(path)}  {path.name}\n"
                                for path in binary.iterdir()
                                if path.name != "SHA256SUMS"
                            )
                        )
                        release_channel.collect_macos("1.0.0", "a" * 40, signing_mode=actual)
                        self.assertEqual(
                            (assets / "Bible-1.0.0-macOS-arm64.dmg").read_bytes(), dmg.read_bytes()
                        )
                        with self.assertRaisesRegex(
                            AssertionError, f"Expected macOS signing mode {other}"
                        ):
                            release_channel.collect_macos("1.0.0", "a" * 40, signing_mode=other)

    def test_stable_draft_describes_the_ad_hoc_dmg(self) -> None:
        source = "a" * 40
        with (
            patch.dict(os.environ, BASE_URL="https://example.test", GITHUB_RUN_ID="1"),
            patch.object(release_channel, "run", return_value=""),
            patch.object(
                release_channel,
                "write_release",
                return_value=dict(draft=True, prerelease=False, target_commitish=source),
            ) as write_release,
        ):
            release_channel.draft(
                "1.0.0", source, "stable", "Release notes", macos_signing_mode="adhoc"
            )
            self.assertIn(
                "Open Anyway in Privacy & Security", write_release.call_args.args[2]["body"]
            )

    def test_release_ref_must_match_public_installation(self) -> None:
        files = {
            "public/beta/provenance.json": dict(
                source_commit="a" * 40, ref=channel_ref("beta"), flatpak_commit="new"
            ),
            "public-update-check.json": dict(
                ref=channel_ref("nightly"),
                user_data_preserved=True,
                installed_commit="new",
                public_update_success=True,
            ),
        }
        with (
            patch.object(Path, "read_text", lambda path: json.dumps(files[str(path)])),
            patch.object(release_channel, "draft") as draft,
            self.assertRaises(AssertionError),
        ):
            release_channel.publish_verified("1.0.0-beta.1", "a" * 40, "beta")
        draft.assert_not_called()

    def test_linux_assets_require_matching_verified_binaries_and_sources(self) -> None:
        fixtures = {
            "deb": (
                "bible-study_1_amd64.deb",
                "bible-study-1.tar.gz",
                "bible-study.buildinfo",
                "upstream/sword.tar.gz",
            ),
            "rpm": (
                "bible-study-1.x86_64.rpm",
                "bible-study-1.src.rpm",
                "bible-study-1.tar.gz",
                "upstream/sword.tar.gz",
            ),
            "snap": ("bible-study_amd64.snap",),
            "appimage": ("Bible-1.0.0-x86_64.AppImage",),
            "snap-source": (
                "Bible-source.tar.gz",
                "UBUNTU_SOURCES.tsv",
                "upstream/ubuntu/gzip.dsc",
            ),
            "appimage-source": (
                "bible-study-1.tar.gz",
                "DEBIAN_SOURCES.tsv",
                "upstream/debian/gzip.dsc",
            ),
        }
        source = "a" * 40
        tag = "1.0.0-beta.3"

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            assets = root / "assets"
            assets.mkdir()
            for kind, filenames in fixtures.items():
                directory = root / f"bible-linux-{kind}"
                directory.mkdir()
                (directory / "SOURCE_COMMIT").write_text(source + "\n")
                for name in filenames:
                    path = directory / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("Fixture contents\n")
                (directory / "SHA256SUMS").write_text(
                    "".join(
                        f"{release_channel.checksum(directory / name)}  {name}\n"
                        for name in (*filenames, "SOURCE_COMMIT")
                    )
                )

            with (
                patch.object(release_channel, "LINUX", root),
                patch.object(release_channel, "ASSETS", assets),
            ):
                release_channel.collect_linux(tag, source)
                archive = assets / f"Bible-{tag}-linux-x86_64-sources.zip"
                first = archive.read_bytes()
                release_channel.collect_linux(tag, source)
                self.assertEqual(archive.read_bytes(), first)
                self.assertEqual(len(list(assets.iterdir())), 6)
                with ZipFile(archive) as sources:
                    self.assertIn("rpm/bible-study-1.src.rpm", sources.namelist())
                    self.assertIn("snap/upstream/ubuntu/gzip.dsc", sources.namelist())
                    self.assertNotIn("rpm/bible-study-1.x86_64.rpm", sources.namelist())
                (root / "bible-linux-snap-source/SOURCE_COMMIT").write_text("b" * 40)
                with self.assertRaises(AssertionError):
                    release_channel.collect_linux(tag, source)

    def test_windows_attachments_require_matching_binary_and_source_receipts(self) -> None:
        source = "a" * 40
        tag = "1.0.0-rc.1"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            binary, sources, assets = (root / name for name in ("windows", "sources", "assets"))
            assets.mkdir()
            packages = "mingw-w64-ucrt-x86_64-gtk4\tmingw-w64-gtk4\t4.24.2-1\n"

            def fixture(directory: Path, files: dict[str, str]) -> None:
                files.update(SOURCE_COMMIT=source, **{"BUILD_PACKAGES.tsv": packages})
                for name, value in files.items():
                    path = directory / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(value)
                (directory / "SHA256SUMS").write_text(
                    "".join(
                        f"{release_channel.checksum(directory / name)}  {name}\n" for name in files
                    )
                )

            fixture(
                binary, {"Bible-Windows-x86_64.exe": "test fixture", "SIGNING_MODE": "unsigned"}
            )
            fixture(
                sources,
                {
                    "Bible-source.tar.gz": "app sources",
                    "upstream/msys2/test.src.tar.zst": "runtime sources",
                },
            )
            with (
                patch.object(release_channel, "WINDOWS", binary),
                patch.object(release_channel, "WINDOWS_SOURCES", sources),
                patch.object(release_channel, "ASSETS", assets),
            ):
                release_channel.collect_windows(tag, source)
                self.assertEqual(len(list(assets.iterdir())), 3)
                with ZipFile(assets / f"Bible-{tag}-Windows-x86_64-sources.zip") as archive:
                    self.assertIn("upstream/msys2/test.src.tar.zst", archive.namelist())
                with self.assertRaises(AssertionError):
                    release_channel.collect_windows(tag, "b" * 40)
