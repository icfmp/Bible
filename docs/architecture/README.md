# Architecture

Bible uses Python, GTK 4 and libadwaita. [The application window](../../bible/ui.py)
assembles [reading and comparison](../../bible/reading/), [study](../../bible/study/),
[annotations](../../bible/annotations_ui/) and the [Library](../../bible/catalogue/).
[SWORD access](../../bible/sword_provider.py), [reference resolution](../../bible/reference_resolution.py)
and [resource installation](../../bible/providers.py) live outside the UI packages.

- [Local annotations and backups](NOTES_DATA_FORMAT.md) describes persistent
  identities, linked passages, schema upgrades and restore compatibility.
- [Source section storage](SOURCE_SECTION_STORAGE.md) describes how editions
  retain source references and display units when native SWORD indexing differs.
- [Font handling](FONTS.md) covers system interface fonts and separate reading
  fonts, including their Flatpak environment.
- [Asset attribution](../../THIRD_PARTY_NOTICES.md) and the
  [icon manifest](../../bible/icons/manifest.json) identify source licences.
