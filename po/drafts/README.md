# Locale review for v1

English source messages and the active French catalogue are maintained together
with application changes. Each of the eight additional catalogues for #301
drafts all 665 entries in the current template. Coverage includes reading,
navigation, search, annotations, Study, Library, installation and error
messages, accessibility labels, onboarding and desktop metadata. Native
speakers still need to review the language and terminology. Dynamic provider
diagnostics and source material can appear in their original language.

| Locale | Draft messages | Human review | Installed GTK preview | Merged | Packaged | Published |
| --- | ---: | --- | --- | --- | --- | --- |
| Spanish (\`es\`) | 665/665 | Pending | Passed, mounted draft | Pending | Pending | Pending |
| Brazilian Portuguese (\`pt_BR\`) | 665/665 | Pending | Passed, mounted draft | Pending | Pending | Pending |
| German (\`de\`) | 665/665 | Pending | Passed, mounted draft | Pending | Pending | Pending |
| Italian (\`it\`) | 665/665 | Pending | Passed, mounted draft | Pending | Pending | Pending |
| Russian (\`ru\`) | 665/665 | Pending | Passed, mounted draft | Pending | Pending | Pending |
| Polish (\`pl\`) | 665/665 | Pending | Passed, mounted draft | Pending | Pending | Pending |
| Indonesian (\`id\`) | 665/665 | Pending | Passed, mounted draft | Pending | Pending | Pending |
| Korean (\`ko\`) | 665/665 | Pending | Passed, mounted draft | Pending | Pending | Pending |

The eight drafts compiled with GNU gettext 0.21 and 0.23.1. A scratch\nmetadata build generated the localized launcher and AppStream text, including\nthe Brazilian Portuguese regional tag. GTK 4.20.4 and libadwaita 1.8.8 under Xvfb ran the installed, signed
0.1.0-alpha.48 application code from /app. The test supplied the draft MO
files in a separate mounted preview directory. At 510 px, each locale opened Genesis 1
in the local French Segond module, the passage picker, text search, Study,
Notes and the Library. Return searched for \`Dieu\` in the active resource
and found 3,637 results in each preview. Escape closed the search popover.
The Library filter stayed on German in every run. The recorded number and
plural probes include Polish and Russian forms for 1, 2, 5, 11, 21 and 22.
The JSON receipt records the exact source and Flatpak commits, locally
formatted dates, the study title and the unchanged canonical reference.
The checks cover a representative offline session. Desktop input methods,
native sorting, installer flows and the full localized interface need review.

[GTK results](../../docs/evidence/localization-301/gtk-preview.json) ·
[German search](../../docs/evidence/localization-301/search-de.png) ·
[Polish search](../../docs/evidence/localization-301/search-pl.png) ·
[Korean search](../../docs/evidence/localization-301/search-ko.png)

## Finish a catalogue

Read the [localization guide](../../docs/LOCALIZATION.md). Sync the draft with
\`python3 -m tools.localization update\`, preview it from a separate MO directory,
and send changes against the PO file. Mark uncertain entries fuzzy so that
they fall back while a reviewer resolves them. Include the names of the
reviewers and the workflows they verified in the review.

Check Bible study terms in their UI context. “Original text” opens the
original-language study view. “Translation notes” refers to the source
edition’s notes. “Notes” and “Highlights” refer to personal annotations.
Verify long labels, accessibility names, search scope, download progress
and error messages. Review terminology, spacing, keyboard input and
fallback using actual modules and the installed Flatpak. In Korean,
include Hangul entry through an input method and wrapping in narrow
windows. Confirm regional Portuguese terminology with a Brazilian reviewer.

Drafts stay outside \`po/LINGUAS\`. After an individual catalogue receives
human review and installed GTK validation, move it to \`po/\`, enable it
in \`po/LINGUAS\` and record the exact package and publication. The first
beta can ship independently of the remaining v1 reviews.
