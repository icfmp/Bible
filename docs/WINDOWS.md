# Windows desktop port

Related to [#298](https://github.com/icfmp/Bible/issues/298). The Windows work
uses the shared Bible application and the same resource providers, text filters,
versification and source-index support as Linux. The Windows runner uses the
MSYS2 UCRT64 toolchain to produce native Windows x86-64 binaries.

## Build and runtime assessment

| Part | Windows approach |
| --- | --- |
| GTK4, libadwaita, PyGObject, Cairo | Use the matching MSYS2 UCRT64 packages and test with GDK's Win32 backend. |
| SWORD and Python binding | Build the SWORD sources and patches pinned by the Flatpak manifest. Build the SWIG module and the OSIS converter against the native UCRT runtime. The Windows patch uses pointer-sized types where upstream assumes the size of C `long`. |
| Maps | Build the pinned Shumate runtime with the three existing application patches. The stock package serves as a build dependency, since it lacks the APIs Bible uses for tile attribution and load feedback. |
| Profile and files | Use `%LOCALAPPDATA%\io.github.icfmp.Bible`. Use Windows file leases for shared module reads and exclusive mutations. Preserve the active and rollback generations through an interrupted swap. |
| Appearance and localization | Use GTK's native platform settings for interface fonts. Keep the Roboto reading fonts private to the application. Test Windows language defaults, French and English messages, icons, keyboard navigation and per-monitor DPI on the installed build. |
| Network and credentials | Validate the bundled GI TLS backend alongside Python's HTTPS client, using the existing providers and their existing data ownership rules. |
| Release and updates | Use 64-bit Windows 11 as the target for desktop acceptance. A candidate must preserve the separate profile during reinstall, upgrade and uninstall. Beta, RC and stable are the intended release channels. |

MSYS2 supplies the GTK stack as a coherent set of packages on a native runner.
Freezing Python with PyInstaller alone would still require collecting and
testing GI typelibs, GIO and image loader modules, SWORD, native fonts and
icons, and their shared libraries. Maintaining an independent toolchain would
also add build and security maintenance for GTK and its dependencies.

## Installer and release channels

The x86-64 candidate uses a per-user NSIS installer. It creates a Start menu
shortcut and an entry in Windows Installed Apps. The default destination is
`%LOCALAPPDATA%\Programs\Bible`. Close Bible before installing a newer
version. Downloads, notes, highlights, preferences and the current reading
session live in the separate profile directory and survive reinstall and
uninstall. Updates use the newer installer from the chosen release.

The channel workflow builds the Windows installer and source archive from the
same verified source as the Flatpak, macOS DMG and Linux packages for beta,
release candidate and stable versions. The installer and the corresponding
sources are published with `SHA256SUMS-Windows.txt`. Nightly runs keep the
Flatpak-only flow. The Windows build records the exact MSYS2 packages and
collects their signed source archives, plus the pinned inputs and project source.

The bundled Roboto Serif has a legacy family name of `Roboto Serif 20pt`
in DirectWrite. Bible resolves this name for content rendering and keeps the
saved family name portable across platforms.

The current candidate is unsigned. Use the repository's release or workflow
artifacts and verify the checksum before running setup. Authenticode signing
requires a trusted project certificate and a separately verified signing and
timestamping process.

## Verification

The native feasibility workflow compiles the patched SWORD binding and converter,
probes the ABI and a mapped GTK/libadwaita window, and checks Bible with a separate
Windows profile. Its evidence is scoped to the runner and source commit shown in
GitHub Actions. Windows Server 2025 runner evidence is distinct from Windows 11
desktop acceptance. The [native feasibility run](https://github.com/icfmp/Bible/actions/runs/47282929438)
verified the patched runtime, Bible's mapped window, downloads, search, a backup
round trip, offline reads and annotation retention on module removal.
The [installed Windows run](https://github.com/icfmp/Bible/actions/runs/47340967108)
also verified the relocated runtime in a Unicode path, the mapped Win32 window
with the bundled reading font, chapter navigation and the study panel. It
verified reinstalling and uninstalling the same candidate with a populated
profile. A cross-version upgrade and Windows 11 desktop acceptance remain
separate validation steps.

A public Windows package requires a working installed build on Windows, the
exact source and dependency notices for the bundled runtime, and checksums for
the published assets. If an initial installer is unsigned, release notes must
identify that explicitly. Verify upgrades and uninstall with a populated
profile, and record desktop-only checks and any remaining limits separately
from build and smoke-test results.
