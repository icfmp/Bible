"""Validate actual public installation/update; never substitute a bundle test."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import time
from urllib.error import HTTPError
import urllib.request
from tools.check_flatpak_channel import check, verify_data, verify_client, acquire
from tools.flatpak_channel import APP_ID, BRANCH, CHANNELS, channel_ref, run


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["snapshot", "install", "update"])
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--channel", choices=CHANNELS, default=BRANCH)
    args = parser.parse_args()
    assert args.base_url.startswith("https://"), "Public validation requires HTTPS"
    base = args.base_url.rstrip("/")
    channel = args.channel
    app = f"{APP_ID}//{channel}"
    report_path = Path("public-install-check.json").resolve()
    metadata_url = f"{base}/{channel}/provenance.json"

    def previous_provenance(url: str) -> dict:
        request = urllib.request.Request(
            url + "?before=" + str(time.time_ns()), headers={"Cache-Control": "no-cache"}
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)

    if args.action == "snapshot":
        try:
            previous = previous_provenance(metadata_url)
            installed_channel = channel
        except HTTPError as error:
            if channel == BRANCH or error.code != 404:
                raise
            previous = previous_provenance(f"{base}/{BRANCH}/provenance.json")
            installed_channel = BRANCH
        Path("public-before-provenance.json").write_text(json.dumps(previous, indent=2) + "\n")
        print(json.dumps(check(base, previous, report_path, channel=installed_channel), indent=2))
        return
    expected = json.loads(Path(f"public/{channel}/provenance.json").read_text())
    url = metadata_url + "?revision=" + expected["flatpak_commit"]
    for attempt in range(30):
        try:
            with urllib.request.urlopen(
                urllib.request.Request(
                    url + "&check=" + str(time.time_ns()), headers={"Cache-Control": "no-cache"}
                ),
                timeout=20,
            ) as response:
                if json.load(response)["flatpak_commit"] == expected["flatpak_commit"]:
                    break
        except Exception:
            if attempt == 29:
                raise
        time.sleep(10)
    else:
        raise RuntimeError("Public Pages metadata did not reach the expected revision")
    if args.action == "install":
        result = check(base, expected, report_path, channel=channel)
    else:
        old = json.loads(report_path.read_text())
        first_install = old.get("ref", channel_ref(BRANCH)) != channel_ref(channel)
        if first_install:
            assert old["ref"] == channel_ref(BRANCH)
            result = check(
                base, expected, Path("public-first-install.json").resolve(), channel=channel
            )
            installed = result["install_commit"]
            assert (
                run("flatpak", "info", "--user", "--show-commit", f"{APP_ID}//{BRANCH}")
                == old["install_commit"]
            ), "Installing the new branch changed the legacy installation"
        else:
            for attempt in range(30):
                acquire("flatpak", "update", "--user", "--noninteractive", app)
                installed = run("flatpak", "info", "--user", "--show-commit", app)
                if installed == expected["flatpak_commit"]:
                    break
                time.sleep(10)
            else:
                raise RuntimeError("flatpak update did not install the published revision")
            assert installed != old["install_commit"], "The update must change the installed commit"
        verify_data(old["user_data_snapshot"])
        if not first_install:
            verify_client(channel)
        result = dict(
            old,
            channel=channel,
            ref=channel_ref(channel),
            user_data_preserved=True,
            installed_commit=installed,
            public_url=f"{base}/{channel}/Bible.flatpakref",
        )
        if first_install:
            result["public_first_install_success"] = True
        else:
            result.update(update_commit=installed, public_update_success=True)
        Path("public-update-check.json").write_text(json.dumps(result, indent=2) + "\n")
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a") as summary:
            summary.write(
                f"Signed Flatpak {channel} verified from the public repository.\n\n"
                f"Installer : {result['public_url']}\n\n"
                f"Commit installé : `{installed}`\n"
            )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
