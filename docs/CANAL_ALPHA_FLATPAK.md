# Signed Flatpak channels and releases

Use the project's [signed Flatpak site](https://icfmp.github.io/Bible/)
for the channels that have been published. Each branch updates independently.
Existing `alpha` installations retain the last beta on that branch. Install
another branch explicitly to switch channels.

| Identity | Value |
| --- | --- |
| Application | `io.github.icfmp.Bible` |
| Legacy ref | `app/io.github.icfmp.Bible/x86_64/alpha` |
| Remote | `bible-alpha` |
| Repository | `https://icfmp.github.io/Bible/alpha/repo` |

| Channel | Trigger | Packages |
| --- | --- | --- |
| `nightly` | Successful full application build from `main` | Signed Flatpak development snapshot |
| `beta` | Explicit beta or RC version | Signed Flatpak, DEB, RPM, Snap, AppImage and ad-hoc-signed Apple Silicon DMG |
| `stable` | Explicit final version | Signed Flatpak, DEB, RPM, Snap, AppImage, Windows installer and Apple Silicon DMG |

## Prepare or publish a version

1. Prepare the version in the application's About dialog and AppStream.
2. Open [Publish Bible channels](../.github/workflows/alpha-channel.yml). Select
   the channel, version and successful Linux build run on `main` or a
   `release/` branch. The workflow reuses that Flatpak and builds and tests the
   Mac and additional Linux packages from the same commit. The default prepares
   CI artifacts for review.
3. For public delivery, run it from `main` with **Publish after all checks
   pass** selected and supply the English release notes. The workflow attaches
   the verified packages and sources to a draft, publishes the signed Flatpak, checks a
   real public installation or upgrade, then publishes the numbered GitHub
   release. Package and verification failures stop the release.

See the [Linux package guide](LINUX_PACKAGES.md) for target distributions,
installation, and the Snap and AppImage requirements.

Beta and stable DMGs use an ad-hoc signature by default. See the [macOS guide](MACOS.md)
for the first-launch approval in System Settings. To use Developer ID signing
and notarization on a stable build, select **Use Developer ID and Apple notarization
for a stable DMG** and configure the repository Actions secrets
`MACOS_DEVELOPER_ID_P12` (base64 Developer ID Application certificate and
private key), `MACOS_DEVELOPER_ID_PASSWORD`, `MACOS_NOTARY_APPLE_ID`,
`MACOS_NOTARY_PASSWORD` (app-specific password) and `MACOS_NOTARY_TEAM_ID`.
The macOS runner verifies the selected signature and the release collector
checks that the DMG receipt matches that choice before publication.

## Flatpak verification

The workflow checks the source, bundle SHA-256, architecture and Flatpak
identity. It stages one channel ref in the shared repository and keeps the
other application refs. Both OSTree commits and repository summaries use the
existing GPG key. The first deployment of a channel installs its branch with
a retained legacy client present. Later deployments update a client on the
selected branch. The check verifies the installed commit, remote, GTK launch
and retained profile files.

The [public provenance](https://icfmp.github.io/Bible/alpha/provenance.json)
records the source commit, installed Flatpak commit, CI run, signing fingerprint,
and corresponding source asset. A numbered prerelease follows the actual update
and application checks in [AGENTS.md](../AGENTS.md#numbered-prereleases-until-the-first-stable-release).
New channels also record provenance under their own URL path after
publication. Existing tags are immutable.

The [source catalogue](https://icfmp.github.io/Bible/alpha/sources.html) links the
exact archives and checksums on the [technical GitHub release](https://github.com/icfmp/Bible/releases/tag/alpha-source-archives).
Each archive preserves the application and build inputs, licenses, tests and
pinned dependency sources. Historical GUI output is excluded. Uploads are
verified by size, SHA-256 and public availability. Recorded assets keep their
original bytes. Retries can recover an unrecorded upload only after verifying
the published contents against the independently built source archive.

## Storage and recovery

[Storage maintenance](../.github/workflows/channel-storage.yml) operates on the
published application and its corresponding sources. The active OSTree repo keeps
the current ref trees and nine parents per ref, checks integrity with `ostree fsck`
and removes derived static deltas. Older clients can update directly to the
current revision of their installed branch. Downgrades depend on the retained commits.

Changes are prepared on a copy under the 200,000,000-byte site guard. The
`flatpak-alpha-data` branch retains the previous site in Git history. After a
failed publication check, identify the previous data commit from the existing
workflow evidence. Recovery uses a normal child commit and a verified Pages
deployment. Public source assets, signing identity and numbered release tags
are preserved.

<a name="passage-depuis-un-ancien-bundle"></a>

## Switch channels or migrate from a standalone bundle

Locate the installation and use its scope throughout. These examples are for
a per-user installation. Use `--system` for a system-wide one.

```sh
flatpak list --user --app --columns=application,branch,origin
```

Close Bible and back up personal annotations using the application's data
preferences. To switch, install a branch listed on the Flatpak site and launch
it by name. These examples apply once the beta branch is published.

```sh
flatpak install --user https://icfmp.github.io/Bible/beta/Bible.flatpakref
flatpak run --user io.github.icfmp.Bible//beta
flatpak update --user io.github.icfmp.Bible//beta
```

Use one running instance at a time. Flatpak branches with the same application
ID share the profile, including when a development branch is installed.

If the listing confirms the old `master` bundle, uninstall that branch with
its application data retained and install the chosen signed branch.

```sh
flatpak uninstall --user io.github.icfmp.Bible//master
flatpak install --user https://icfmp.github.io/Bible/alpha/Bible.flatpakref
flatpak run --user io.github.icfmp.Bible//alpha
flatpak update --user io.github.icfmp.Bible//alpha
```

Open Bible and check the existing profile, notes and resources. Consult the
[wiki troubleshooting guide](https://github.com/icfmp/Bible/wiki/Troubleshooting)
for update and backup help.

## Owner configuration and key management

The signed channel already exists. Its one-time [bootstrap tool](../tools/setup_alpha_channel.py)
and the [original channel history](archive/2026-10/FLATPAK_CHANNEL_HISTORY.md)
document setup. Existing publication uses the stable `BIBLE_FLATPAK_GPG_KEY`
secret, the corresponding fingerprint variable and the configured Pages URL.
Keep the private backup and revocation certificate offline.

Renew the existing key before expiry while preserving its fingerprint. A change
of signing identity requires a separate trust transition for installed clients.
In case of key loss or compromise, stop publication and coordinate recovery.
