# macOS feasibility review for #299

3 December 2026. Application source under review
`58752e57ebb1e9e91bb3f6a5fb48fefc492d9af7` (`0.1.0-beta.1`).
The diagnostic branch contains an isolated native CI probe and this review.
[Issue #299](https://github.com/icfmp/Bible/issues/299)

## Initial target

Target Apple Silicon and macOS 15 first. The diagnostic runners were
macOS 15.8.2 and 26.7.2 ARM64.
Homebrew supplies GTK4, libadwaita, PyGObject and Shumate bottles for
ARM64 Sequoia. GTK uses the native Quartz backend. Homebrew is suitable
for this feasibility probe. For distribution, record and pin all build inputs
and package a self-contained, relocatable runtime. The minimum macOS release
can be advertised after a clean installation there and inspection of all
Mach-O deployment targets. Intel requires separate builds and acceptance.
[GTK macOS backend](https://docs.gtk.org/gtk4/osx.html) ·
[PyGObject installation](https://pygobject.gnome.org/getting_started.html#macos) ·
[GitHub runner architecture](https://docs.github.com/en/actions/reference/runners/github-hosted-runners#standard-github-hosted-runners-for-public-repositories)

## Native evidence

- GTK 4.24.1, libadwaita 1.10.0, PyGObject 3.58.1 and Shumate 1.7.1
  loaded and opened a native `GdkMacosDisplay` test window on macOS 15.8.2
  ARM64. This exercised the Mac windowing backend in GitHub's virtual machine.
- The filesystem probe confirmed shared/exclusive directory locking, directory
  `fsync`, and Darwin's atomic exchange with inode preservation.
- The first SWORD build reached Apple Clang and failed on the legacy FTP
  declarations. The follow-up probe adjusts only the FTP files in its
  temporary upstream source tree. On macOS 26.7.2 it built the patched
  SWORD binding and `osis2mod` as ARM64 Mach-O files, read an OSIS verse key
  and resolved Bible's native source-index symbol from the binding.
- On the same macOS 26.7.2 runner, Bible downloaded and installed the KJV
  and MHC from CrossWire, read a chapter and a commentary entry through
  SWORD, and found John 3:16 through its search subprocess. The application
  presented its GTK window and loaded its French catalog. These are native
  integration and window-launch checks from a developer environment.

[Initial run](https://github.com/icfmp/Bible/actions/runs/47133275555) ·
[Successful ARM64 follow-up](https://github.com/icfmp/Bible/actions/runs/47136708191)

## Findings and proposed changes

| Area | Finding and porting work |
| --- | --- |
| Native SWORD | Bible needs the pinned SWORD source and existing Bible patches, its SWIG binding, and the matching `osis2mod`. The unmodified build first failed on `GLOBALREF` in the legacy FTP header because the POSIX branch excludes Darwin. The probe recognizes `__APPLE__` in the legacy FTP header and its implementation while preserving Bible's provider paths and SWORD patches. Retain the source-index ABI, verify text fidelity and test bundled ICU/compression availability. |
| Safe module replacement | `module_lifecycle.exchange` calls Linux `renameat2(RENAME_EXCHANGE)`. That symbol is absent. On the runner, Darwin `renamex_np(RENAME_SWAP)` exchanged test directories, kept the open inode on the correct directory and worked alongside directory locks and `fsync`. A Darwin adapter can reuse the existing leases, journal and manifest checks. Test update, rollback, recovery after interruption and the unsupported-volume error before shipping. |
| Profile and workers | The GTK window and early language preference currently find their profiles separately, using GLib and an XDG lookup. Use one profile resolver and put durable data under `~/Library/Application Support/io.github.icfmp.Bible`, with regenerable caches under `~/Library/Caches/io.github.icfmp.Bible`. Reuse the same database/backup formats. Resolve `osis2mod` from the bundle in place of its Flatpak-only default and ensure that search, conversion and native validation workers use the embedded Python even when launched from Finder. |
| GNOME assets and macOS desktop | Bring the existing translated catalogs, SVG theme fallback, chosen reading fonts and icon into the bundle. Keep interface font selection with GTK. Use GTK application actions for the menu and Command accelerators, with Quit following the current save-aware shutdown. Test French and English defaults, the native file chooser, clipboard and HTTPS links, Retina rendering and VoiceOver on macOS. GTK documents the desktop menu integration and the NSAccessibility backend. |

[SWORD build pins](https://github.com/icfmp/Bible/blob/58752e57ebb1e9e91bb3f6a5fb48fefc492d9af7/packaging/io.github.icfmp.Bible.json) ·
[Atomic exchange](https://github.com/icfmp/Bible/blob/58752e57ebb1e9e91bb3f6a5fb48fefc492d9af7/bible/module_lifecycle.py#L124-L142) ·
[Profile startup](https://github.com/icfmp/Bible/blob/58752e57ebb1e9e91bb3f6a5fb48fefc492d9af7/bible/ui.py#L1962-L1985) ·
[Language preference startup](https://github.com/icfmp/Bible/blob/58752e57ebb1e9e91bb3f6a5fb48fefc492d9af7/bible/i18n.py#L19-L43) ·
[Apple swap capability](https://developer.apple.com/documentation/foundation/urlresourcevalues/volumesupportsswaprenaming) ·
[Apple data locations](https://developer.apple.com/library/archive/documentation/FileManagement/Conceptual/FileSystemProgrammingGuide/MacOSXDirectories/MacOSXDirectories.html) ·
[GTK accessibility](https://docs.gtk.org/gtk4/section-accessibility.html)

## Bundle and release gates

1. Make a relocatable ARM64 `.app` from a locked native toolchain. Package
   CPython, GI typelibs, GTK/libadwaita, the patched SWORD/OSIS toolchain,
   Shumate and required schemas and loaders. Audit the architecture,
   `LC_BUILD_VERSION` and dependencies of every Mach-O with `file` and
   `otool`. Resolve private libraries through bundle-relative install names.
   Launch the relocated app on a clean Mac without Homebrew, including
   verified HTTPS downloads with the platform trust setup.
2. Verify actual reading, Study, search and annotations with downloaded sources
   and a disposable profile. Check offline use, module updates, backup
   restoration and an application upgrade retaining existing resources, notes,
   highlights and preferences. Include Finder launch, window controls,
   system menu, keyboard, VoiceOver and Retina checks.
3. Package a standard drag-to-Applications DMG. For a public download, sign
   the executable, nested code and bundle with Developer ID and hardened
   runtime, notarize with `notarytool`, staple the ticket and verify a
   quarantined download through Gatekeeper on a clean Mac. Keep corresponding
   source and notices with the exact distributed build.

[Apple run-path libraries](https://developer.apple.com/library/archive/documentation/DeveloperTools/Conceptual/DynamicLibraries/100-Articles/RunpathDependentLibraries.html) ·
[Apple Developer ID](https://developer.apple.com/developer-id/) ·
[Apple notarization](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)

## Review decision

Recommend proceeding to an Apple Silicon bundle prototype using the shared
application and Bible engine. The probes support targeted Darwin adaptations.
The full SWORD and Bible run was completed on macOS 26.7.2. The macOS 15
follow-up was canceled while queued once the alternate runner became
available. Finder installation, the minimum deployment floor, Retina,
VoiceOver, notarization and upgrade acceptance remain release gates. This
review provides a decision point for #299. Application implementation and
installer distribution are subsequent phases.
