"""Collect matching build receipts and promote a verified draft release."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile, ZipInfo

from tools.channel_ci import REPO, api
from tools.flatpak_channel import channel_ref, run

ASSETS = Path("release-assets")
INCOMING = Path("incoming")
BINARY = INCOMING / "macos"
SOURCES = INCOMING / "macos-sources"
LINUX = INCOMING / "linux"
WINDOWS = INCOMING / "windows"
WINDOWS_SOURCES = INCOMING / "windows-sources"
NATIVE_PACKAGES = {
    "deb": ("bible-study_*_amd64.deb", "deb"),
    "rpm": ("bible-study-[0-9]*.x86_64.rpm", "rpm"),
    "snap": ("bible-study_amd64.snap", "snap"),
    "appimage": ("Bible-*-x86_64.AppImage", "AppImage"),
}
MACOS_INSTALL_NOTES = {
    "adhoc": (
        "Apple Silicon DMG with an ad-hoc signature. If macOS blocks the first launch, "
        "choose [Open Anyway in Privacy & Security](https://support.apple.com/en-us/102445)."
    ),
    "notarized": "Apple Silicon DMG with Developer ID and Apple notarization.",
}


def checksum(path: Path) -> str:
    """Hash a release artifact without loading it into memory."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_artifact(directory: Path, source: str) -> None:
    """Check that a package artifact was built from the same commit and is intact."""
    assert (directory / "SOURCE_COMMIT").read_text().strip() == source, (
        f"Unexpected source commit in {directory.name}"
    )
    subprocess.run(["sha256sum", "--strict", "--check", "SHA256SUMS"], cwd=directory, check=True)


def write_sources(archive: Path, files: dict[str, Path]) -> None:
    """Write stable archive bytes when resuming publication from the same artifacts."""
    with ZipFile(archive, "w") as output:
        for name, path in sorted(files.items()):
            info = ZipInfo(name)
            with path.open("rb") as source, output.open(info, "w", force_zip64=True) as entry:
                shutil.copyfileobj(source, entry)


def collect_macos(tag: str, source: str, *, signing_mode: str) -> None:
    """Require matching Mac binary and source receipts before preparing attachments."""
    for directory in (BINARY, SOURCES):
        verify_artifact(directory, source)
    for name in ("BREW_RUNTIME.tsv", "BUILD_TOOLS.json"):
        assert (BINARY / name).read_bytes() == (SOURCES / name).read_bytes()
    mode = (BINARY / "SIGNING_MODE").read_text().strip()
    assert mode in MACOS_INSTALL_NOTES and mode == signing_mode, (
        f"Expected macOS signing mode {signing_mode}, got {mode}"
    )
    dmg = ASSETS / f"Bible-{tag}-macOS-arm64.dmg"
    archive = ASSETS / f"Bible-{tag}-macOS-arm64-sources.zip"
    shutil.copyfile(BINARY / "Bible-arm64-test.dmg", dmg)
    write_sources(
        archive,
        {
            path.relative_to(SOURCES).as_posix(): path
            for path in SOURCES.rglob("*")
            if path.is_file()
        },
    )
    (ASSETS / "SHA256SUMS-macOS.txt").write_text(
        "".join(f"{checksum(path)}  {path.name}\n" for path in (dmg, archive))
    )


def collect_linux(tag: str, source: str) -> None:
    """Collect the four verified binaries and their corresponding-source inputs."""
    assets = []
    for kind, (pattern, extension) in NATIVE_PACKAGES.items():
        directory = LINUX / f"bible-linux-{kind}"
        verify_artifact(directory, source)
        (binary,) = directory.glob(pattern)
        asset = ASSETS / f"Bible-{tag}-linux-x86_64.{extension}"
        shutil.copyfile(binary, asset)
        assets.append(asset)
    sources = {}
    for kind, folder, patterns in (
        ("deb", "deb", ("bible-study-*.tar.gz", "*.buildinfo", "upstream/*")),
        ("rpm", "rpm", ("bible-study-*.tar.gz", "*.src.rpm", "upstream/*")),
        (
            "snap",
            "snap-source",
            ("Bible-source.tar.gz", "UBUNTU_SOURCES.tsv", "upstream/ubuntu/*.dsc"),
        ),
        (
            "appimage",
            "appimage-source",
            ("bible-study-*.tar.gz", "DEBIAN_SOURCES.tsv", "upstream/debian/*.dsc"),
        ),
    ):
        directory = LINUX / f"bible-linux-{folder}"
        if folder != kind:
            verify_artifact(directory, source)
        for pattern in patterns:
            assert any(directory.glob(pattern)), f"Missing {kind} source inputs: {pattern}"
        for path in directory.rglob("*"):
            if not path.is_file() or path.suffix == ".deb":
                continue
            if path.suffix == ".rpm" and not path.name.endswith(".src.rpm"):
                continue
            sources[f"{kind}/{path.relative_to(directory).as_posix()}"] = path
    archive = ASSETS / f"Bible-{tag}-linux-x86_64-sources.zip"
    write_sources(archive, sources)
    assets.append(archive)
    (ASSETS / "SHA256SUMS-Linux.txt").write_text(
        "".join(f"{checksum(path)}  {path.name}\n" for path in assets)
    )


def collect_windows(tag: str, source: str) -> None:
    """Require the verified Windows install and its exact corresponding sources."""
    for directory in (WINDOWS, WINDOWS_SOURCES):
        verify_artifact(directory, source)
    assert (WINDOWS / "SIGNING_MODE").read_text().strip() == "unsigned"
    assert (WINDOWS / "BUILD_PACKAGES.tsv").read_bytes() == (
        WINDOWS_SOURCES / "BUILD_PACKAGES.tsv"
    ).read_bytes(), "Windows runtime and corresponding sources have different package receipts"
    assert (WINDOWS_SOURCES / "Bible-source.tar.gz").is_file()
    assert any((WINDOWS_SOURCES / "upstream/msys2").glob("*.src.tar.zst"))
    installer = ASSETS / f"Bible-{tag}-Windows-x86_64.exe"
    source_archive = ASSETS / f"Bible-{tag}-Windows-x86_64-sources.zip"
    shutil.copyfile(WINDOWS / "Bible-Windows-x86_64.exe", installer)
    write_sources(
        source_archive,
        {
            path.relative_to(WINDOWS_SOURCES).as_posix(): path
            for path in WINDOWS_SOURCES.rglob("*")
            if path.is_file()
        },
    )
    (ASSETS / "SHA256SUMS-Windows.txt").write_text(
        "".join(f"{checksum(path)}  {path.name}\n" for path in (installer, source_archive))
    )


def asset_names(tag: str) -> set[str]:
    """List the packages, sources and checksums required for a numbered release."""
    return {
        f"Bible-{tag}-macOS-arm64.dmg",
        f"Bible-{tag}-macOS-arm64-sources.zip",
        f"Bible-{tag}-linux-x86_64-sources.zip",
        f"Bible-{tag}-Windows-x86_64.exe",
        f"Bible-{tag}-Windows-x86_64-sources.zip",
        "SHA256SUMS-Windows.txt",
        "SHA256SUMS-macOS.txt",
        "SHA256SUMS-Linux.txt",
        *(f"Bible-{tag}-linux-x86_64.{extension}" for _, extension in NATIVE_PACKAGES.values()),
    }


def draft(
    tag: str,
    source: str,
    channel: str,
    notes: str | None = None,
    *,
    macos_signing_mode: str = "adhoc",
) -> dict:
    """Find or create the exact draft without replacing an existing release or tag."""
    refs = run("git", "ls-remote", "--tags", "origin", f"refs/tags/{tag}", f"refs/tags/{tag}^{{}}")
    if refs:
        assert refs.splitlines()[-1].split()[0] == source, (
            "The release tag already points elsewhere"
        )
    records = run("gh", "api", "--paginate", f"repos/{REPO}/releases", "--jq", ".[]")
    matches = [
        release for line in records.splitlines() if (release := json.loads(line))["tag_name"] == tag
    ]
    assert len(matches) <= 1, "Ambiguous release version"
    if matches:
        release = matches[0]
    else:
        assert notes and notes.strip(), "Review and provide the release notes before publishing"
        base_url = os.environ["BASE_URL"].rstrip("/")
        run_id = os.environ["GITHUB_RUN_ID"]
        mac_label = MACOS_INSTALL_NOTES[macos_signing_mode]
        body = notes.rstrip() + (
            f"\n\n## Installation and verification\n\n"
            f"- [Signed Flatpak ({channel})]({base_url}/{channel}/Bible.flatpakref)\n"
            f"- Linux x86_64 downloads include DEB, RPM, AppImage and a locally installed, strictly confined Snap. See the [package guide](https://github.com/{REPO}/blob/{source}/docs/LINUX_PACKAGES.md).\n"
            f"- {mac_label}\n"
            f"- Windows x86-64 per-user installer without Authenticode. Verify the SHA-256 checksum before running it. See the [Windows guide](https://github.com/{REPO}/blob/{source}/docs/WINDOWS.md).\n"
            f"- [Verified source](https://github.com/{REPO}/commit/{source})\n"
            f"- [Package and publication checks](https://github.com/{REPO}/actions/runs/{run_id})\n"
        )
        release = write_release(
            f"repos/{REPO}/releases",
            "POST",
            {
                "tag_name": tag,
                "target_commitish": source,
                "name": f"Bible {tag}",
                "body": body,
                "draft": True,
                "prerelease": channel == "beta",
                "make_latest": "false",
            },
        )
    assert release["draft"], "The release is already public"
    assert release["prerelease"] == (channel == "beta")
    assert release["target_commitish"] == source, "The release draft targets a different commit"
    return release


def write_release(endpoint: str, method: str, fields: dict) -> dict:
    """Write structured release metadata through the GitHub API."""
    output = subprocess.check_output(
        ["gh", "api", "--method", method, endpoint, "--input", "-"],
        input=json.dumps(fields),
        text=True,
    )
    return json.loads(output)


def check_assets(release: dict, tag: str, *, allow_missing: bool) -> list[Path]:
    """Require exact remote asset digests and identify any files still to upload."""
    uploaded = {asset["name"]: asset for asset in release["assets"]}
    files = sorted(ASSETS.iterdir())
    assert {path.name for path in files} == asset_names(tag), (
        "Release package inventory is incomplete"
    )
    assert set(uploaded) <= asset_names(tag), "Unexpected release attachment"
    missing = []
    for path in files:
        if path.name not in uploaded:
            missing.append(path)
            continue
        asset = uploaded[path.name]
        assert asset["state"] == "uploaded" and asset["size"] == path.stat().st_size
        assert asset["digest"] == "sha256:" + checksum(path), (
            f"Different asset already exists: {path.name}"
        )
    assert allow_missing or not missing, "Release attachments are incomplete"
    return missing


def publish_verified(tag: str, source: str, channel: str) -> None:
    """Publish the draft after the public Flatpak gates pass for the same source."""
    provenance = json.loads(Path(f"public/{channel}/provenance.json").read_text())
    live = json.loads(Path("public-update-check.json").read_text())
    assert provenance["source_commit"] == source and provenance["ref"] == channel_ref(channel)
    assert live["ref"] == channel_ref(channel) and live["user_data_preserved"]
    assert live.get("public_update_success") or live.get("public_first_install_success")
    assert live["installed_commit"] == provenance["flatpak_commit"]
    release = draft(tag, source, channel)
    check_assets(release, tag, allow_missing=False)
    response = write_release(
        f"repos/{REPO}/releases/{release['id']}",
        "PATCH",
        {"draft": False, "make_latest": "true" if channel == "stable" else "false"},
    )
    assert not response["draft"] and response["target_commitish"] == source
    print(response["html_url"])


def main() -> None:
    """Prepare artifacts, attach them to a draft, or publish verified results."""
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("prepare", "stage", "publish"))
    action = parser.parse_args().action
    tag, source, channel = (os.environ[key] for key in ("VERSION", "EXPECTED_SOURCE", "CHANNEL"))
    assert channel in {"beta", "stable"}
    if action == "publish":
        publish_verified(tag, source, channel)
        return
    macos_signing_mode = os.environ.get("MACOS_SIGNING_MODE", "adhoc")
    ASSETS.mkdir(exist_ok=True)
    collect_macos(tag, source, signing_mode=macos_signing_mode)
    collect_linux(tag, source)
    collect_windows(tag, source)
    if action == "stage":
        release = draft(
            tag,
            source,
            channel,
            os.environ.get("RELEASE_NOTES"),
            macos_signing_mode=macos_signing_mode,
        )
        missing = check_assets(release, tag, allow_missing=True)
        if missing:
            subprocess.run(
                ["gh", "release", "upload", tag, *map(str, missing), "--repo", REPO], check=True
            )
        check_assets(api(f"repos/{REPO}/releases/{release['id']}"), tag, allow_missing=False)


if __name__ == "__main__":
    main()
