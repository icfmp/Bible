# Interface translations

English is the source language. French and the eight additional catalogues
are enabled in the alpha configuration. The additional translations each
cover the 665 messages extracted when introduced. They remain open to human
review and corrections from alpha users.

| Interface locale | Human language review for the new catalogue |
| --- | --- |
| Spanish (`es`) | Pending |
| Brazilian Portuguese (`pt_BR`) | Pending |
| German (`de`) | Pending |
| Italian (`it`) | Pending |
| Russian (`ru`) | Pending |
| Polish (`pl`) | Pending |
| Indonesian (`id`) | Pending |
| Korean (`ko`) | Pending |

Choose **System** in **Preferences → Application language** and restart Bible
to use a supported system language. The existing English and French overrides
take effect at restart. The Library keeps its own resource language setting.
Installed Bible texts, titles and source attribution follow the resource.

The eight catalogues passed gettext checks and GTK previews on the installed
alpha.48 Flatpak with mounted locale files. Each preview used the same
installed Segond module and exercised reading, search, study, notes and
Library. The release and installed-package evidence are tracked in #301.
[GTK results](../docs/evidence/localization-301/gtk-preview.json) ·
[German search](../docs/evidence/localization-301/search-de.png) ·
[Polish search](../docs/evidence/localization-301/search-pl.png) ·
[Korean search](../docs/evidence/localization-301/search-ko.png) ·
[Issue #301](https://github.com/icfmp/Bible/issues/301)

## Report or correct a translation

Use [GitHub Issues](https://github.com/icfmp/Bible/issues) to report a
translation. Include the interface language, Bible version, the label and
where it appears, and the suggested wording. A screenshot can help with
layout problems. See the [localization guide](../docs/LOCALIZATION.md) to
update a PO file and verify it locally.

Review study terminology in context. “Original text” opens the
original-language study view. “Translation notes” are supplied by the
edition. “Notes” and “Highlights” are personal annotations. Human review
for stable v1 includes terminology, long labels, accessibility, the
installation and error paths, desktop collation, and keyboard and input
methods such as Hangul composition.
