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

## Verification

The native feasibility workflow compiles the patched SWORD binding and converter,
probes the ABI and a mapped GTK/libadwaita window, and checks Bible with a separate
Windows profile. Its evidence is scoped to the runner and source commit shown in
GitHub Actions. Windows Server 2025 runner evidence is distinct from Windows 11
desktop acceptance.

A public Windows package requires a working installed build on Windows, the
exact source and dependency notices for the bundled runtime, and checksums for
the published assets. If an initial installer is unsigned, release notes must
identify that explicitly. Verify upgrades and uninstall with a populated
profile, and record desktop-only checks and any remaining limits separately
from build and smoke-test results.
