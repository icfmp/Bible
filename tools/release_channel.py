"""Collect matching build receipts and promote a verified draft release."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

from tools.channel_ci import REPO, api
from tools.flatpak_channel import channel_ref, run

ASSETS = Path("release-assets")
INCOMING = Path("incoming")
BINARY = INCOMING / "macos"
SOURCES = INCOMING / "macos-sources"


def checksum(path: Path) -> str:
    """Hash a release artifact without loading it into memory."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def collect_assets(tag: str, source: str, *, notarized: bool) -> None:
    """Require matching Mac binary and source receipts before preparing attachments."""
    for directory in (BINARY, SOURCES):
        assert (directory / "SOURCE_COMMIT").read_text().strip() == source
        subprocess.run(
            ["sha256sum", "--strict", "--check", "SHA256SUMS"], cwd=directory, check=True
        )
    for name in ("BREW_RUNTIME.tsv", "BUILD_TOOLS.json"):
        assert (BINARY / name).read_bytes() == (SOURCES / name).read_bytes()
    mode = (BINARY / "SIGNING_MODE").read_text().strip()
    assert mode in {"adhoc", "notarized"}
    assert not notarized or mode == "notarized", "Stable macOS releases require notarization"
    ASSETS.mkdir(exist_ok=True)
    dmg = ASSETS / f"Bible-{tag}-macOS-arm64.dmg"
    archive = ASSETS / f"Bible-{tag}-macOS-arm64-sources.zip"
    shutil.copyfile(BINARY / "Bible-arm64-test.dmg", dmg)
    with ZipFile(archive, "w") as output:
        for path in sorted(SOURCES.rglob("*")):
            if path.is_file():
                output.write(path, path.relative_to(SOURCES))
    (ASSETS / "SHA256SUMS-macOS.txt").write_text(
        "".join(f"{checksum(path)}  {path.name}\n" for path in (dmg, archive))
    )


def draft(tag: str, source: str, channel: str, notes: str | None = None) -> dict:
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
        mac_label = (
            "Apple Silicon DMG with Developer ID and Apple notarization."
            if channel == "stable"
            else "Apple Silicon test DMG with an ad-hoc signature. Apple notarization is pending."
        )
        body = notes.rstrip() + (
            f"\n\n## Installation and verification\n\n"
            f"- [Signed Flatpak ({channel})]({base_url}/{channel}/Bible.flatpakref)\n"
            f"- {mac_label}\n"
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


def check_assets(release: dict, *, allow_missing: bool) -> list[Path]:
    """Require exact remote asset digests and identify any files still to upload."""
    uploaded = {asset["name"]: asset for asset in release["assets"]}
    files = sorted(ASSETS.iterdir())
    assert len(files) == 3 and set(uploaded) <= {path.name for path in files}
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
    check_assets(release, allow_missing=False)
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
    collect_assets(tag, source, notarized=action == "stage" and channel == "stable")
    if action == "stage":
        release = draft(tag, source, channel, os.environ.get("RELEASE_NOTES"))
        missing = check_assets(release, allow_missing=True)
        if missing:
            subprocess.run(
                ["gh", "release", "upload", tag, *map(str, missing), "--repo", REPO], check=True
            )
        check_assets(api(f"repos/{REPO}/releases/{release['id']}"), allow_missing=False)


if __name__ == "__main__":
    main()
