# Development and builds

Use the [README source setup](../README.md#run-from-source) to install the GTK
and SWORD bindings, build the message catalogues and launch Bible. Use the system
Python with the distribution bindings. The README also lists the native test
commands. [Validation and delivery](VALIDATION.md) describes when to run each
kind of check and how to report results.

## Local Flatpak

The [manifest](../packaging/io.github.icfmp.Bible.json) specifies the GNOME runtime,
SDK and pinned dependencies. Install Flatpak and Flatpak Builder, then install
the manifest's runtime and SDK from Flathub. The current manifest uses GNOME 49.

From the repository root on a clean commit, use the same compact source layout
as [application CI](../.github/workflows/prerequisites.yml).

```sh
build_root=$(mktemp -d)
python3 -m tools.project_sources "$(git rev-parse HEAD)" "$build_root/Bible-source.tar"
mkdir "$build_root/source"
tar -xf "$build_root/Bible-source.tar" -C "$build_root/source"
flatpak-builder --user --repo="$build_root/repo" \
  "$build_root/build" "$build_root/source/packaging/io.github.icfmp.Bible.json"
flatpak-builder --run "$build_root/build" \
  "$build_root/source/packaging/io.github.icfmp.Bible.json" \
  env PYTHONPATH=/app/lib/bible-python python3 -m bible
```

The local archive contains tracked files from the selected commit. For changes
still in the working tree, use the source launch or make a local commit before
creating the archive. For public packages, follow the [signed Flatpak channel
procedure](CANAL_ALPHA_FLATPAK.md).

## Apple Silicon test build

See the [macOS build guide](MACOS.md) for the standalone app, DMG, test
procedure and publication checks.

## Additional Linux package candidates

The [Linux package guide](LINUX_PACKAGES.md) covers the DEB, RPM, Snap and
AppImage candidate baselines, build commands and release checks.
