"""Render the landing page from the selected public release channel."""

from __future__ import annotations

from collections.abc import Mapping
from os import PathLike

import html
from pathlib import Path
import shutil
from string import Template

from tools.flatpak_channel import BRANCH, CHANNELS


def render(site: str | PathLike[str], provenance: Mapping[str, str]) -> None:
    """Write the landing page while preserving existing signed channel files."""
    assets = Path(__file__).with_name("site_assets")
    site = Path(site)
    shutil.copytree(
        assets, site / "assets", dirs_exist_ok=True, ignore=shutil.ignore_patterns("index.html")
    )
    values = {key: html.escape(str(value), quote=True) for key, value in provenance.items()}
    channel = provenance.get("ref", BRANCH).rsplit("/", 1)[-1]
    if channel not in CHANNELS:
        raise ValueError(f"Unknown public channel: {channel}")
    values["channel"] = channel
    labels = {BRANCH: "Legacy beta", "nightly": "Development", "beta": "Beta", "stable": "Stable"}
    values["channel_label"] = labels[channel]
    values["channel_links"] = " · ".join(
        f'<a href="{name}/Bible.flatpakref">{labels[name]}</a>'
        for name in ("stable", "beta", "nightly", BRANCH)
        if (site / name / "provenance.json").is_file()
    )
    values["source_url"] = html.escape(
        provenance.get("source_url", "alpha/" + provenance["source_archive"]), quote=True
    )
    values["short_commit"] = values["source_commit"][:12]
    (site / "index.html").write_text(
        Template((assets / "index.html").read_text()).substitute(values), encoding="utf-8"
    )
