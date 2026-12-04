"""Stage signed Flatpak channels in the existing static OSTree repository."""

from __future__ import annotations
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.parse
import urllib.request

APP_ID = "io.github.icfmp.Bible"
BRANCH = "alpha"
REMOTE = "bible-alpha"
REF = f"app/{APP_ID}/x86_64/{BRANCH}"
CHANNELS = (BRANCH, "nightly", "beta", "stable")
RUNTIME_REPO = "https://dl.flathub.org/repo/flathub.flatpakrepo"
# Sources live on Releases; Pages holds a bounded active OSTree repository.
MAX_SITE_BYTES = 200_000_000


def channel_ref(channel: str) -> str:
    """Return the ref for a recognized channel, including the legacy branch."""
    if channel not in CHANNELS:
        raise ValueError(f"Unknown Flatpak channel: {channel}")
    return f"app/{APP_ID}/x86_64/{channel}"


def run(*args):
    return subprocess.check_output(list(map(str, args)), text=True).strip()


def restore_repository_layout(repo) -> None:
    """Recreate only empty directories lost by Git; preserve repository contents."""
    repo = Path(repo)
    assert (
        not repo.is_symlink() and not (repo / "config").is_symlink() and (repo / "config").is_file()
    ), "Invalid saved OSTree repository"
    for name in (
        "objects",
        "extensions",
        "refs",
        "refs/heads",
        "refs/remotes",
        "refs/mirrors",
        "state",
        "tmp",
        "tmp/cache",
    ):
        path = repo / name
        assert not path.is_symlink(), f"Unexpected link in OSTree repository: {name}"
        path.mkdir(exist_ok=True)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_archive(site, source):
    """Provide corresponding project and dependency sources, not just a Git link."""
    archive_path = site / "alpha" / f"Bible-{source}-sources.tar.gz"
    if archive_path.exists():
        return archive_path
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary) / f"Bible-{source}-sources"
        root.mkdir()
        from tools.project_sources import create_project_archive, EVIDENCE_PATHS

        create_project_archive(root / "Bible-source.tar", source)
        (root / "SOURCE_LAYOUT.txt").write_text(
            f"Exact project source commit: {source}\n"
            "Application code, build scripts, original assets, third-party sources, licenses and tests retain their paths.\n"
            "Historical GUI validation output is omitted: " + ", ".join(EVIDENCE_PATHS) + ".\n"
            f"Full repository and historical evidence: https://github.com/icfmp/Bible/tree/{source}\n"
            "Existing published source archives are unchanged.\n"
        )
        manifest = json.loads(run("git", "show", f"{source}:packaging/{APP_ID}.json"))
        dependencies = root / "dependencies"
        dependencies.mkdir()
        for module in manifest["modules"]:
            for entry in module["sources"]:
                if entry["type"] != "archive":
                    continue
                path = dependencies / entry["url"].rsplit("/", 1)[-1]
                with (
                    urllib.request.urlopen(entry["url"], timeout=60) as response,
                    path.open("wb") as output,
                ):
                    shutil.copyfileobj(response, output)
                assert digest(path) == entry["sha256"], f"Incorrect dependency source: {path.name}"
        (root / "CONSTRUIRE.txt").write_text(
            f"Sources de Bible au commit {source}.\nExtraire Bible-source.tar dans un dossier vide.\n"
            "Installer Flatpak/flatpak-builder, ajouter Flathub et les runtime/SDK GNOME 49.\n"
            f"flatpak-builder --user --default-branch=alpha --repo=local-repo --force-clean build-dir packaging/{APP_ID}.json\n"
            "Archives originales des dépendances dans dependencies/ ; URL et SHA-256 dans le manifeste.\n"
            "Pour les utiliser localement, remplacer ces URL par des URL file:// absolues sans changer les sommes.\n"
            "Conserver le correctif SWORD. Voir LICENSE et THIRD_PARTY_NOTICES.md dans les sources.\n"
            "Runtime GNOME : sources et licences distribuées séparément par Flathub.\n"
        )
        with tarfile.open(archive_path, "w:gz") as archive:
            archive.add(root, arcname=root.name)
    return archive_path


def prepare(
    bundle,
    site,
    base_url,
    gpg_home,
    fingerprint,
    source,
    ci_run,
    revision,
    allow_loopback: bool = False,
    managed_storage: bool = False,
    channel: str = BRANCH,
):
    """Stage one signed ref, the exact source archive and matching provenance.

    Require source ancestry, the existing signing identity, expected bundle
    ref and a bounded symlink-free site. This prepares local outputs; remote
    persistence/deployment remains a separate explicitly authorized step.
    """
    ref = channel_ref(channel)
    assert re.fullmatch(r"[0-9a-f]{40}", source), "Expected a full source commit"
    assert re.fullmatch(r"[0-9A-F]{40,64}", fingerprint), "Expected the signing fingerprint"
    parsed = urllib.parse.urlsplit(base_url)
    assert parsed.scheme == "https" or (
        allow_loopback and parsed.scheme == "http" and parsed.hostname == "127.0.0.1"
    )
    assert not parsed.query and not parsed.fragment and not parsed.username
    base_url = base_url.rstrip("/")
    site, gpg_home = Path(site), Path(gpg_home)
    alpha = site / "alpha"
    directory = site / channel
    old = directory / "provenance.json"
    legacy = alpha / "provenance.json"
    if legacy.exists():
        assert json.loads(legacy.read_text())["signing_fingerprint"] == fingerprint, (
            "Refusing an unreviewed signing key change"
        )
    if old.exists():
        previous = json.loads(old.read_text())
        assert previous["signing_fingerprint"] == fingerprint, (
            "Refusing an unreviewed signing key change"
        )
        assert (
            previous["source_commit"] == source
            or subprocess.run(
                ["git", "merge-base", "--is-ancestor", previous["source_commit"], source]
            ).returncode
            == 0
        ), f"Refusing an {channel} rollback"
    directory.mkdir(parents=True, exist_ok=True)
    alpha.mkdir(parents=True, exist_ok=True)
    repo = alpha / "repo"
    if not (repo / "config").exists():
        subprocess.run(["ostree", f"--repo={repo}", "init", "--mode=archive-z2"], check=True)
    restore_repository_layout(repo)
    other_refs = {
        name: run("ostree", f"--repo={repo}", "rev-parse", name)
        for name in run("ostree", f"--repo={repo}", "refs").splitlines()
        if name.startswith("app/") and name != ref
    }
    with tempfile.TemporaryDirectory() as temporary:
        imported = Path(temporary) / "imported"
        subprocess.run(["ostree", f"--repo={imported}", "init", "--mode=archive-z2"], check=True)
        subprocess.run(["flatpak", "build-import-bundle", str(imported), str(bundle)], check=True)
        refs = run("ostree", f"--repo={imported}", "refs").splitlines()
        assert refs == [f"app/{APP_ID}/x86_64/master"], f"Unexpected bundle identity: {refs}"
        subprocess.run(
            [
                "flatpak",
                "build-commit-from",
                f"--src-repo={imported}",
                f"--src-ref={refs[0]}",
                f"--gpg-sign={fingerprint}",
                f"--gpg-homedir={gpg_home}",
                "--force",
                "--no-update-summary",
                f"--subject=Bible {channel} {source[:12]} revision {revision}",
                f"--body=Source {source}; verified CI {ci_run}; packaging revision {revision}",
                str(repo),
                ref,
            ],
            check=True,
        )
    subprocess.run(
        [
            "flatpak",
            "build-update-repo",
            f"--gpg-sign={fingerprint}",
            f"--gpg-homedir={gpg_home}",
            "--generate-static-deltas",
            str(repo),
        ],
        check=True,
    )
    assert (repo / "summary.sig").is_file(), "Unsigned repository summary"
    public_key = subprocess.check_output(
        ["gpg", "--homedir", str(gpg_home), "--export", fingerprint]
    )
    assert public_key
    (directory / f"bible-{channel}.gpg").write_bytes(public_key)
    encoded = base64.b64encode(public_key).decode("ascii")
    url = base_url + "/alpha/repo"
    (directory / f"bible-{channel}.flatpakrepo").write_text(
        f"[Flatpak Repo]\nTitle=Bible\nUrl={url}\nDefaultBranch={channel}\nGPGKey={encoded}\n"
    )
    (directory / "Bible.flatpakref").write_text(
        f"[Flatpak Ref]\nName={APP_ID}\nBranch={channel}\nTitle=Bible\n"
        f"Url={url}\nIsRuntime=false\nSuggestRemoteName={REMOTE}\nRuntimeRepo={RUNTIME_REPO}\nGPGKey={encoded}\n"
    )
    source_name = f"Bible-{source}-sources.tar.gz"
    catalog_path = alpha / "sources.json"
    catalog = json.loads(catalog_path.read_text()) if catalog_path.exists() else {"archives": {}}
    if source_name not in catalog["archives"]:
        source_archive(site, source)
    if managed_storage:
        from tools.alpha_storage import archive_sources, retain_repository

        catalog = archive_sources(site)
        retain_repository(site, ref=ref)
        source_record = catalog["archives"][source_name]
    else:
        source_record = {"sha256": digest(alpha / source_name)}
    commit = run("ostree", f"--repo={repo}", "rev-parse", ref)
    for name, previous_commit in other_refs.items():
        assert run("ostree", f"--repo={repo}", "rev-parse", name) == previous_commit, (
            f"Unexpected change to {name} while publishing {ref}"
        )
    provenance = {
        "source_commit": source,
        "ci_run": str(ci_run),
        "packaging_revision": str(revision),
        "flatpak_commit": commit,
        "ref": ref,
        "remote": REMOTE,
        "signing_fingerprint": fingerprint,
        "source_archive": source_name,
        "source_sha256": source_record["sha256"],
        "bundle_sha256": digest(bundle),
    }
    if managed_storage:
        provenance["source_url"] = source_record["url"]
    old.write_text(json.dumps(provenance, indent=2) + "\n")
    (site / ".nojekyll").touch()
    from tools.site_render import render

    for preferred in ("stable", "beta", BRANCH, "nightly"):
        preferred_provenance = site / preferred / "provenance.json"
        if preferred_provenance.exists():
            render(site, json.loads(preferred_provenance.read_text()))
            break
    for path in site.rglob("*"):
        assert not path.is_symlink(), f"Pages cannot publish symlinks: {path}"
    site_bytes = sum(p.stat().st_size for p in site.rglob("*") if p.is_file())
    assert site_bytes < MAX_SITE_BYTES, (
        f"Site is {site_bytes} bytes; must stay below the {MAX_SITE_BYTES}-byte publishing budget; "
        "last deployment must be kept"
    )
    return provenance


def main() -> None:
    parser = argparse.ArgumentParser()
    for name in [
        "bundle",
        "site",
        "base-url",
        "gpg-home",
        "fingerprint",
        "source",
        "ci-run",
        "revision",
    ]:
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--channel", choices=CHANNELS, default=BRANCH)
    args = vars(parser.parse_args())
    print(json.dumps(prepare(**args), indent=2))


if __name__ == "__main__":
    main()
