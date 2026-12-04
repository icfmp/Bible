# Bible

<img src="packaging/icons/128x128/io.github.icfmp.Bible.png" alt="Bible application icon" width="128" height="128">

**A simpler way to read and study Scripture.**

Bible is a native GNOME application built with Python, GTK 4 and libadwaita. It puts readability, usability and a calm, consistent experience first.

### Simplicity over features

Bible is designed to make reading and studying Scripture feel natural, focused and effortless. We don't add features simply because we can: each addition must solve a real need, fit coherently into the existing experience and avoid making the interface or everyday use more complicated. When a feature would compromise clarity or usability, we would rather leave it out.

- Download Bibles and commentaries from SWORD catalogues and read them offline.
- Open passages in separate tabs.
- Write passage notes with labels and search your notes.
- Customize typography, colors and fullscreen reading.
- Available in ten interface languages. [Translation status](po/README.md)

**Beta software.** No Bible translation is bundled, and each resource has its own terms of use.

## Downloads

| Platform | Packages |
| --- | --- |
| Linux x86-64 | [Signed Flatpak](https://icfmp.github.io/Bible/alpha/Bible.flatpakref) and [DEB, RPM, Snap and AppImage test builds](https://icfmp.github.io/Bible/#downloads) |
| macOS 15 or later, Apple Silicon | [Beta DMG, sources and checksums](https://github.com/icfmp/Bible/releases/tag/0.1.0-beta.2) |
| Windows 11 x86-64 | [Unsigned test installer and checksums](https://icfmp.github.io/Bible/#downloads) |

Test builds hosted on GitHub Actions require a GitHub sign-in. See the [download page](https://icfmp.github.io/Bible/#downloads) for details.

### Install the beta

With [Flatpak](https://flatpak.org/setup/) installed, open [**Install Bible**](https://icfmp.github.io/Bible/alpha/Bible.flatpakref) in your software manager, or run:

```sh
flatpak install https://icfmp.github.io/Bible/alpha/Bible.flatpakref
flatpak run io.github.icfmp.Bible//alpha
```

The beta comes from the project's signed repository on GitHub Pages. The existing Flatpak branch remains `alpha` so installed copies receive the beta as a regular update. Bible's GNOME runtime comes from Flathub.

### Update

Use your software manager or:

```sh
flatpak update io.github.icfmp.Bible//alpha
```

Automatic updates depend on your software manager's settings. For older standalone bundles, see the [Flatpak migration guide](docs/CANAL_ALPHA_FLATPAK.md#passage-depuis-un-ancien-bundle).

## Try it

1. Open **Library** (`Ctrl+L`), choose a Bible, review its terms and download it. KJV is a useful first test.
2. Click the passage title in the Header Bar to choose a book and chapter.
3. Open another tab with `Ctrl+T`, or enter fullscreen reading with `F11`.
4. Download a commentary such as Clarke or MHCC, then press `F9` to show the study panel. Some combinations with different versification systems are still being fixed.
5. Create a passage note with `Ctrl+N`; find it again in **My notes** (`Ctrl+Shift+N`).
6. Disconnect from the network and restart Bible to check offline reading.

[Report a bug](https://github.com/icfmp/Bible/issues/new) with the steps to reproduce it, your Linux distribution, a screenshot if useful, and the installed build:

```sh
flatpak info io.github.icfmp.Bible//alpha
```

## Run from source

On Debian 13 or Ubuntu 24.04:

```sh
sudo apt install git python3 python3-gi python3-sword python3-babel gettext iso-codes fonts-dejavu-core fonts-dejavu-extra gir1.2-gtk-4.0 gir1.2-adw-1
git clone https://github.com/icfmp/Bible.git
cd Bible
/usr/bin/python3 -m tools.localization build
/usr/bin/python3 -m bible
```

Use the system Python so that the distribution's GTK and SWORD bindings are available. The interface follows the system language; use `LANGUAGE=fr /usr/bin/python3 -m bible` to select French when the app preference is set to System. See the
[localization guide](docs/LOCALIZATION.md) to contribute translations.

See the [architecture](docs/architecture/README.md) and [local Flatpak build guide](docs/BUILD.md).

### Python consistency

See [docs/PYTHON_STYLE.md](docs/PYTHON_STYLE.md) for the pinned Ruff formatter,
lint commands, progressive static typing, optional editor format-on-save and English
Google-style documentation.
Run `ruff format --check`, `ruff check` and `mypy` before submitting Python changes.

### Run tests

```sh
/usr/bin/python3 tools/check_environment.py
/usr/bin/python3 -m unittest discover -v
```

GUI tests need a graphical session. For a headless Linux environment, install `xvfb` and `dbus-x11`, then run:

```sh
dbus-run-session -- xvfb-run -a /usr/bin/python3 -m unittest discover -v
```

To test an actual download and local reading (requires network access):

```sh
/usr/bin/python3 -m tools.check_crosswire
```

## Support development

Bible is free and open source. If you find it useful and would like to help sustain its development, you can [support Bible on Patreon](https://www.patreon.com/BibleStudyApp). Support is optional and does not change the project's commitment to a simple, accessible experience.

## Contributing

Bug reports, testing, translations and code contributions are welcome. Please use **English** for issues, pull requests, commit messages and contributor documentation. Start with the [contributor documentation](docs/README.md) and [AGENTS.md](AGENTS.md), and check the [open issues](https://github.com/icfmp/Bible/issues).

## License

See [LICENSE](LICENSE) (GNU GPL version 2) and [third-party notices](THIRD_PARTY_NOTICES.md). Downloaded Bibles and commentaries remain subject to their respective licenses.
