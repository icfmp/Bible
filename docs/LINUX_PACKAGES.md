# Additional Linux package candidates

The signed [Flatpak channel](CANAL_ALPHA_FLATPAK.md) is the reference
distribution. The [candidate workflow](../.github/workflows/linux-package-candidates.yml)
produces temporary GitHub Actions artifacts for review and uses read-only
repository permissions. The same build jobs run on the verified Flatpak source
commit when preparing a beta, RC or stable release. The common workflow verifies
each package and matching source archive before attaching them to a release
draft. See [#297](https://github.com/icfmp/Bible/issues/297) for desktop acceptance.

| Candidate | Initial x86-64 target | Runtime |
| --- | --- | --- |
| DEB | Debian 13 (Trixie) | System Python 3.13, GTK ≥4.18, libadwaita ≥1.7, PyGObject, Babel and ISO 639 data |
| RPM | Fedora 44 | System Python ABI from the Fedora builder, GTK ≥4.18, libadwaita ≥1.7, PyGObject, Babel and ISO 639 data |
| Snap | Ubuntu 24.04 with snapd, `core24` and GNOME content snap | Strict confinement; desktop extension, outbound network for existing providers, the Bible session bus name and revision-independent user storage |
| AppImage | Debian 13 desktop; Fedora 44 is a separate portability check | Bundled Debian 13 Python, PyGObject, GTK and libadwaita; host glibc ≥2.41, session services, trust store, graphics drivers and font configuration |

These are test targets. Ubuntu DEB, other RPM distributions, older glibc and
other architectures require their own verification. WebKit is unnecessary.
The host provides the AppImage's Vulkan loader (`libvulkan1` on Debian,
`vulkan-loader` on Fedora), including when GTK uses software rendering.
All candidates carry Bible's privately installed SWORD with the Flatpak patches,
including the source-versification registration API and matching `osis2mod`.
The Shumate build and Roboto reader fonts use the same upstream sources as
Flatpak. Versions and hashes are taken from the Flatpak manifest. Compilation
never substitutes the distro SWORD ABI, which lacks the application patches.
The DEB and RPM declare the libraries that remain system dependencies.
The native launcher is `bible-study` so it can coexist with Debian's
`bible-kjv` command. The graphical application ID remains
`io.github.icfmp.Bible`.

## Build from a clean source commit

Use the package job's distro and dependency commands in
[the candidate workflow](../.github/workflows/linux-package-candidates.yml).
Build and run in a disposable container or VM. Native builds use the recorded
commit, AppStream version and commit timestamp. The beta suffix sorts before
its final version with Debian and RPM version ordering.

```sh
# Debian 13
packaging/linux/build-native deb out/deb
sudo apt install ./out/deb/bible-study_*_amd64.deb

# Fedora 44
packaging/linux/build-native rpm out/rpm
sudo dnf install ./out/rpm/bible-study-[0-9]*.x86_64.rpm

# Ubuntu 24.04, with Snapcraft, in a disposable builder
snapcraft --destructive-mode
sudo snap install --dangerous ./bible-study_*_amd64.snap

# Debian 13, with the candidate DEB and AppImage dependencies installed
packaging/linux/build-appimage out/appimage ./out/deb/bible-study_*_amd64.deb
./out/appimage/Bible-*-x86_64.AppImage
```

`--dangerous` permits installation of a local unsigned test Snap. Strict
confinement remains enabled. For FUSE-free CI, set
`APPIMAGE_EXTRACT_AND_RUN=1` for the genuine Type 2 runtime. Its desktop entry
and icon are in the AppDir. For a permanent desktop launcher, point a copy of
the entry in the user's applications directory at the retained AppImage and
its extracted icon.

Artifacts contain checksums, exact source and build dependency records. DEB
keeps its `.buildinfo`; RPM keeps its SRPM. AppImage bundling records the exact
Debian source versions and uses a checksum-pinned Type 2 runtime. The Snap
source archive contains the Snapcraft manifest and exact Ubuntu source packages
for the installed binaries inside the Snap. The `core24` base and GNOME content
snap remain separately distributed by their providers. The numbered GitHub
release groups the four corresponding-source sets in its Linux source ZIP.
Distro package feeds can change after the recorded build. Repeating
the recipe verifies buildability; bit-identical output across feed updates is
outside that guarantee.

## Data and desktop integration

DEB, RPM and AppImage use the existing XDG profile,
`${XDG_DATA_HOME:-~/.local/share}/bible`. Translations, study resources, notes,
preferences and app-managed catalogue/search caches keep the existing layout.
The Snap maps XDG data, cache, config and state to
`~/snap/bible-study/common/{share,cache,config,state}` across revisions.
Its data remains subject to Snap's uninstall snapshot policy. Use the existing
annotation export and import for intentional transfers. No installer imports a
Flatpak profile or bundles Bible translations. System package removal leaves
the user's XDG profile in place.

## Release checks

Keep candidates in Actions until the exact artifact has passed installation,
launch, real Bible and commentary downloads, search, study data, offline reading
and annotation retention through upgrade and removal/reinstall. On the target
desktop, verify French and English, light and dark icons, portal file dialogs,
external links and permissions. Verify a Snap with enforcement active and
test AppImage both in a desktop session with FUSE and on a second target before
making portability claims. Use disposable profiles and preserve the original
profile when testing data import. Record the command, system, commit, version,
artifact hash and material limitations.

Review the candidate and its verification before authorizing a release. The
GitHub Snap download is a local package that uses `--dangerous` with strict
confinement. The numbered GitHub release provides downloads and checksums for
the additional formats. Flatpak updates continue through the signed repository.
