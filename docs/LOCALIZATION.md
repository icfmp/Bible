# Localizing Bible

English is the source language. `po/LINGUAS` names the catalogues compiled
and included in the app. [Translation status and review](../po/README.md). The
Flatpak includes the active catalogues and localizes the launcher and
AppStream metadata from the same PO files. The operating system chooses the
interface language by default. Bible still honors the saved English or
French override, applied at restart. The Library keeps its own saved
resource language, including when the interface falls back to English.

## Update the messages

From the repository root, use Python with Babel and install GNU gettext
(`gettext` and `python3-babel` on Debian or Ubuntu):

```sh
python3 -m tools.localization update
python3 -m tools.localization check
python3 -m tools.localization build
LANGUAGE=fr python3 -m bible
```

When editing Python, use `tr("Read")` for a display label and
`N_("Read")` where a constant is passed to a later display-time lookup.
Keep the message literal inside the helper so `xgettext` can find it. Use
`trn("{count} result", "{count} results", count)` for counted text and
`trc("file chooser", "Open")` when identical labels need different
translations. Format after translating. Keep named placeholders, and use
`number(count)` for displayed quantities. A `# Translators:` comment
immediately above the message can explain ambiguous study terms or indicate
what a placeholder contains. Review changes marked fuzzy after merging
with the template.

The initial migration retains French legacy entries without confirmed
extraction sites. An update may mark these entries obsolete. Check any
retirement against the runtime callers, especially errors and indirect GTK
labels. Dynamic diagnostics from providers or the operating system can
appear in the original language. Leave Scripture, authored headings,
resource titles and licenses as provided. Bible book names and references
follow the existing reference/SWORD layer. The independently maintained
theme vocabulary from #167 has its own data lifecycle.

## Validate the result

`check` compares the template against source extraction and runs GNU
`msgfmt --check` on active and draft catalogues. The build installs one MO
per enabled locale and generates localized desktop metadata. CI verifies
each enabled catalogue and English fallback from the actual installed Flatpak. To try a
candidate language locally, check that Preferences uses System and compile
the catalogue into a separate preview directory:

```sh
mkdir -p /tmp/bible-locale-preview/es/LC_MESSAGES
msgfmt --check -o /tmp/bible-locale-preview/es/LC_MESSAGES/bible.mo po/es.po
BIBLE_LOCALEDIR=/tmp/bible-locale-preview LANGUAGE=es python3 -m bible
```

The headless GTK feasibility check should cover mixed-direction references,
glyph coverage, wrapping, and narrow widgets on the installed package.
App text direction and Unicode rendering are handled by GTK and Pango.
The direction of the rendered Bible or original-language word is determined
separately. For a new language, a native reader should review terminology,
install and error flows, keyboard interaction, input methods and fonts on
the target desktop. The eight additional locales are available for feedback
in alpha. Human language review remains part of stable v1 acceptance.
