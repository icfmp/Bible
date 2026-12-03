# Signed Flatpak channel

Use the project's [signed Flatpak channel](https://icfmp.github.io/Bible/)
for installation and updates. The beta uses the existing Flatpak `alpha` ref
and remote, so installed alpha copies receive it through a regular update.
See the [public installation guide](https://github.com/icfmp/Bible/wiki/Installation).

| Identity | Value |
| --- | --- |
| Application | `io.github.icfmp.Bible` |
| Flatpak ref | `app/io.github.icfmp.Bible/x86_64/alpha` |
| Remote | `bible-alpha` |
| Repository | `https://icfmp.github.io/Bible/alpha/repo` |

## Publication and verification

The [publication workflow](../.github/workflows/alpha-channel.yml) takes the
verified bundle from [application CI](../.github/workflows/prerequisites.yml)
for the exact source commit on `main`. It checks the source, bundle SHA-256,
architecture and Flatpak identity. It installs from the existing public remote
before staging one signed deployment, then updates the retained client to the
exact new commit. Both OSTree commits and repository summaries require the
existing GPG key. Distribution checks also verify the retained client ref,
remote and user-data sentinels.

The [public provenance](https://icfmp.github.io/Bible/alpha/provenance.json)
records the source commit, installed Flatpak commit, CI run, signing fingerprint,
and corresponding source asset. A numbered prerelease follows the actual update
and application checks in [AGENTS.md](../AGENTS.md#numbered-prereleases-until-the-first-stable-release).
Publish only the verified commit. Existing tags are immutable.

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
current prerelease. Downgrades depend on the retained commits.

Changes are prepared on a copy under the 200,000,000-byte site guard. The
`flatpak-alpha-data` branch retains the previous site in Git history. After a
failed publication check, identify the previous data commit from the existing
workflow evidence. Recovery uses a normal child commit and a verified Pages
deployment. Public source assets, signing identity and numbered release tags
are preserved.

<a name="passage-depuis-un-ancien-bundle"></a>

## Migrate from a standalone bundle

Locate the installation and use its scope throughout. These examples are for
a per-user installation. Use `--system` for a system-wide one.

```sh
flatpak list --user --app --columns=application,branch,origin
```

Close Bible and back up personal annotations using the application's data
preferences. If the listing confirms the old `master` bundle, uninstall that
branch with its application data retained.

```sh
flatpak uninstall --user io.github.icfmp.Bible//master
flatpak install --user https://icfmp.github.io/Bible/alpha/Bible.flatpakref
flatpak run --user io.github.icfmp.Bible//alpha
flatpak update --user io.github.icfmp.Bible//alpha
```

Open Bible and check the existing profile, notes and resources. Keep only one
running instance during the migration because both branches can share profile
data. Consult the [wiki troubleshooting guide](https://github.com/icfmp/Bible/wiki/Troubleshooting)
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
