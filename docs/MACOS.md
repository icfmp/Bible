# Apple Silicon macOS build

The [package workflow](../.github/workflows/macos-package-candidate.yml)
produces an ARM64 DMG and a separate corresponding-source
artifact. Each run records the exact application source commit, Homebrew
toolchain and runtime packages, minimum deployment version and SHA-256
checksums. Check `MINIMUM_MACOS` in the binary artifact for that build.
The deployment version is determined by the bundled Mach-O libraries.
Use the workflow's macOS version as the confirmed runtime.

## Try the candidate

1. Download the DMG and its SHA-256 checksum from the GitHub release.
   For an Actions build, extract the artifact ZIP to find the DMG and
   `SHA256SUMS`. Open the DMG and drag Bible into Applications.
2. Launch Bible from Finder. In Library, download a translation. Open a
   passage, search for a word and check the study panel. Create a note and
   highlight, then quit with Command-Q and reopen Bible.
3. Check that the passage, downloads, note and highlight reopen. Record the
   macOS version, interface language and exact failure if anything differs.
   Export a test backup using Preferences if you can test the native chooser.

The beta and stable DMGs have an ad-hoc signature by default. If macOS blocks
the first launch of the downloaded app, open **System Settings → Privacy &
Security** and choose **Open Anyway** for Bible. [Apple support for opening an app](https://support.apple.com/en-us/102445)

The app's profile lives under
`~/Library/Application Support/io.github.icfmp.Bible`. Move the app to
Applications or replace it in place while it is closed. Notes, highlights,
preferences, downloaded resources and recovery state live in the profile.
Use Bible's backup export and restore functions for intentional data transfers.

## Build on a Mac

Use the Apple Silicon toolchain listed by the workflow. From a clean source
commit, run the Homebrew Python whose minor version matches PyGObject.
Put the Homebrew gettext binaries on PATH, then run
`python3.X packaging/macos/build.py out`.
The builder downloads and verifies the Flatpak-pinned input archives it
shares, then compiles patched SWORD, the SWIG module, `osis2mod` and Shumate.
It assembles CPython and native dependencies into `out/Bible.app`, rewrites
the Mach-O and typelib library names and inspects every bundled architecture
before signing. Homebrew is a build dependency.

The workflow mounts the DMG, copies the app to another path, verifies its
signature and exercises the copy with Homebrew unavailable in the disposable
runner. The candidate gate covers actual CrossWire and OpenBible downloads,
reading and search, reopening annotations, native module directory exchange
and a GTK window activated by LaunchServices. Desktop acceptance still covers
Finder and Gatekeeper behavior, file dialogs, visual assets, accessibility
and upgrading across different builds. Dispatch the workflow on the exact
release source and keep its corresponding-source archive with the DMG.

For distribution, pin a reviewed runtime set, verify the support floor on a
clean Mac and keep the matching corresponding-source artifact available. The
[release workflow](CANAL_ALPHA_FLATPAK.md#prepare-or-publish-a-version) can also
sign stable DMGs with Developer ID and notarize and staple them. Test the
downloaded DMG with Gatekeeper when reviewing either signing mode.
[Apple notarization](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)
