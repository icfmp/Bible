"""Deliberate lexical offers and temporary study details; no new permanent tab."""

from __future__ import annotations

from gi.repository import Adw, Gtk, Gdk, GLib, Pango
from ..i18n import N_, tr
from ..metadata_workers import MetadataExecutor
from ..step_data import StepData
from ..step_sources import DOWNLOAD_BYTES
from ..word_metadata import selected_metadata, source_verse_references
from ..reference_targets import local_excerpt
from ..reference_preview import passage_title


class WordStudy(Gtk.Box):
    """Present supplied original tokens, lexical senses and corpus occurrences in a temporary contextual view."""

    def __init__(self, owner) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.owner = owner
        self.data = StepData(owner.library.root.parent / "study-data")
        self.executor = MetadataExecutor(thread_name_prefix="bible-word-study")
        self.generation = 0
        self.offer_generation = 0
        self.popover = None
        self.context = None
        self.pending = False
        self.dialog = None
        self.futures = set()
        row = Adw.HeaderBar(show_end_title_buttons=False)
        self.back = Gtk.Button(icon_name="window-close-symbolic", tooltip_text=tr("Close"))
        self.back.update_property([Gtk.AccessibleProperty.LABEL], [tr("Close")])
        self.back.connect("clicked", lambda *_: self.leave())
        row.pack_end(self.back)
        self.heading = Gtk.Label(label=tr("Explore the verse's words"), wrap=True)
        self.heading.add_css_class("heading")
        row.set_title_widget(self.heading)
        self.help = Gtk.MenuButton(
            icon_name="help-about-symbolic", tooltip_text=tr("About original words")
        )
        self.help.update_property([Gtk.AccessibleProperty.LABEL], [tr("About original words")])
        help_popover = Gtk.Popover()
        self.help_text = Gtk.Label(
            wrap=True,
            max_width_chars=40,
            margin_start=12,
            margin_end=12,
            margin_top=12,
            margin_bottom=12,
        )
        help_popover.set_child(self.help_text)
        self.help.set_popover(help_popover)
        row.pack_end(self.help)
        self.go_back = Gtk.Button(
            icon_name="go-previous-symbolic", tooltip_text=tr("Back"), visible=False
        )
        self.go_back.update_property([Gtk.AccessibleProperty.LABEL], [tr("Back")])
        self.go_back.connect("clicked", self.previous)
        row.pack_start(self.go_back)
        self.append(row)
        self.context_label = Gtk.Label(
            xalign=0,
            wrap=True,
            wrap_mode=Pango.WrapMode.WORD_CHAR,
            margin_start=16,
            margin_end=16,
            margin_top=8,
            margin_bottom=8,
        )
        self.context_label.add_css_class("dim-label")
        self.append(self.context_label)
        self.translations = []
        self.verse_reader = None
        self._translation_syncing = False
        self.translation = Gtk.DropDown(margin_start=16, margin_end=16, margin_bottom=8)
        from ..catalogue.version_chooser import bounded_choices

        bounded_choices(self.translation)
        self.translation.update_property([Gtk.AccessibleProperty.LABEL], [tr("Version")])
        self.translation.connect("notify::selected", self.translation_changed)
        self.append(self.translation)
        self.instruction = self.label(tr("Select a word to discover its meaning."))
        self.instruction.add_css_class("caption")
        self.instruction.set_margin_start(16)
        self.instruction.set_margin_end(16)
        self.append(self.instruction)
        self.selection_label = Gtk.Label(
            xalign=0,
            wrap=True,
            wrap_mode=Pango.WrapMode.WORD_CHAR,
            lines=2,
            ellipsize=Pango.EllipsizeMode.END,
            margin_start=16,
            margin_end=16,
            margin_bottom=8,
        )
        self.append(self.selection_label)
        self.content = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=10,
            margin_start=12,
            margin_end=12,
            margin_bottom=16,
        )
        self.scroll = Gtk.ScrolledWindow(
            vexpand=True,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            propagate_natural_height=True,
            min_content_height=120,
            max_content_height=420,
        )
        self.scroll.set_child(self.content)
        self.append(self.scroll)
        from ..source_credit import source_credit
        from ..step_sources import SOURCE_URL

        credit = source_credit("STEPBible / Tyndale House · CC BY 4.0\n" + SOURCE_URL)
        credit.set_margin_start(16)
        credit.set_margin_end(16)
        credit.set_margin_bottom(12)
        self.append(credit)

    def label(self, value, heading: bool = False):
        """Create selectable wrapped study prose, optionally with the native heading role."""
        label = Gtk.Label(
            label=value,
            xalign=0,
            wrap=True,
            wrap_mode=Pango.WrapMode.WORD_CHAR,
            width_chars=1,
            selectable=True,
        )
        if heading:
            label.add_css_class("heading")
        return label

    def script_label(self, value, language):
        label = self.label(value, True)
        if language in ("hbo", "arc"):
            label.set_direction(Gtk.TextDirection.RTL)
            label.set_xalign(1)
        return label

    def remove_content(self, child) -> None:
        # Keep focus in a live, parented widget before replacing dynamic content.
        # GTK's label focus transfer may inspect its previous focus after the
        # root releases it; an already-unparented label can then be destroyed.
        """Move focus to a live parented control before removing dynamic study content."""
        root = self.get_root()
        focus = root.get_focus() if root else None
        if focus and (focus is child or focus.is_ancestor(child)):
            focus_target = getattr(self.dialog, "close_button", None) or self.back
            focus_target.grab_focus()
        self.content.remove(child)

    def clear(self) -> None:
        while child := self.content.get_first_child():
            self.remove_content(child)
        self.scroll.get_vadjustment().set_value(0)

    def button(self, label, callback, parent=None):
        button = Gtk.Button(child=Gtk.Label(label=label, wrap=True))
        button.connect("clicked", lambda *_: callback())
        (parent or self.content).append(button)
        return button

    def valid(self):
        """Check that the original tab, source reader and selected passage still own this request."""
        if self.owner.closed or not self.context or self.dialog is None:
            return False
        target, tab, reference = self.context
        return (
            self.owner.active_tab is tab
            and tab.state.reference == reference
            and target.source.resource
            == (tab.state.comparison if target.source.side == "comparison" else tab.state.resource)
            and target.source.reader
            is (tab._comparison_reader if target.source.side == "comparison" else tab.reader)
        )

    def dismiss_offer(self) -> None:
        self.offer_generation += 1
        if self.popover:
            self.popover.popdown()

    def offer(self, target, anchor: object = None) -> None:
        """Defer contextual activation until the native selection action has finished and revalidate its source."""
        if not target or self.owner.closed:
            return
        self.offer_generation += 1
        generation = self.offer_generation
        metadata = selected_metadata(target)

        def present() -> bool:
            if self.owner.closed or generation != self.offer_generation:
                return False
            current = target.factory()
            if (
                current
                and self.owner.active_tab is target.source.tab
                and current.reader is target.source.reader
                and current.document.key == target.source.document.key
            ):
                self.open(target, metadata)
            return False

        # Finish the native activation before hiding its toolbar/menu anchor.
        GLib.idle_add(present)

    def open(self, target, metadata=None):
        return self.owner.open_passage_study(target=target, metadata=metadata)

    def attach(self, target, metadata=None, host=None, start: bool = True) -> None:
        """Attach to a valid source selection or shared host, cancelling the previous contextual view."""
        if self.owner.closed or target.source.tab is not self.owner.active_tab:
            return
        previous = self.dialog
        self.leave(restore_focus=False)
        if previous:
            previous.set_content(None)
        self.restore_focus = True
        self.generation += 1
        self.pending = False
        self.previous_focus = target.view
        self.target = target
        self.lexical_metadata = metadata
        self.context = (target, self.owner.active_tab, self.owner.active_tab.state.reference)
        _resource = self.owner.library.resource(target.source.resource)
        self.context_label.set_text(
            passage_title(
                target.references[0], target.references[-1], target.source.reader.versification
            )
        )
        # This is a compact context excerpt, not the original-word display.
        # Explicit translation line breaks otherwise each get their own line
        # limit and can consume the entire small dialog before any source word.
        self.selection_label.set_text(" ".join(target.text.split()))
        self.selection_label.set_visible(False)
        self._translation_syncing = True
        self.translations = list(self.owner.library.installed("bible"))
        self.translation.set_model(
            Gtk.StringList.new(
                [self.owner.library.resource(name).description for name in self.translations]
            )
        )
        self.translation.set_selected(self.translations.index(target.source.resource))
        self.verse_reader = target.source.reader
        self._translation_syncing = False
        self.owner.passage_actions.dismiss()
        self.dialog = host or Adw.Window(
            title=tr("Original text"),
            transient_for=self.owner,
            modal=True,
            destroy_with_parent=True,
            default_width=min(640, max(320, self.owner.get_width() - 48)),
            default_height=-1,
        )
        self.scroll.set_max_content_height(
            max(120, min(420, self.owner.get_height() - (350 if host else 250)))
        )
        self.dialog.add_css_class(self.owner.reading_style.scope + "-window")
        if host:
            self.context_label.set_visible(False)
            self.back.set_visible(False)
        else:
            self.dialog.set_content(self)
            self.dialog.connect("close-request", self.dialog_closed)
        keys = Gtk.EventControllerKey()
        keys.connect(
            "key-pressed",
            lambda _, key, *args: (self.leave() or True) if key == Gdk.KEY_Escape else False,
        )
        if not host:
            self.dialog.add_controller(keys)
        if start:
            self.begin()
        else:
            self.clear()
        if not host:
            self.dialog.present()
            self.back.grab_focus()

    def dialog_closed(self, *_: object) -> bool:
        """Invalidate requests and release source/context before safely detaching/restoring GTK focus."""
        dialog = self.dialog
        self.dialog = None
        self.generation += 1
        self.pending = False
        self.context = None
        for future in self.futures:
            future.cancel()
        self.futures.clear()
        self.owner.reference_preview.dismiss()
        self.verse_reader = None
        focus = getattr(self, "previous_focus", None)
        restore = self.restore_focus

        def detached() -> bool:
            if dialog and dialog.get_content() is self:
                dialog.set_content(None)
            if (
                restore
                and not self.dialog
                and not self.owner.closed
                and focus
                and focus.get_mapped()
            ):
                focus.grab_focus()
            return False

        GLib.idle_add(detached)
        return False

    def begin(self) -> None:
        """Show an explicit missing-data/download state or actual supplied passage tokens."""
        self.clear()
        self.stage = "passage"
        self.go_back.set_visible(False)
        if self.data.revision is None:
            self.content.append(
                self.label(tr("Download study data once to use word lookup offline."))
            )
            self.button(
                tr("Download study data ({size} MB)").format(
                    size=f"{DOWNLOAD_BYTES / 1000000:.1f}"
                ),
                self.download,
            )
            return
        self.verse_choices()

    def download(self) -> None:
        from ..study_resources import STEP_RESOURCE_ID

        self.leave(restore_focus=False)
        window = self.owner.open_library("study")
        window.reveal_study_resource(STEP_RESOURCE_ID)

    def request(self, operation, complete, on_error=None) -> None:
        """Run an operation on the executor and marshal only current-generation completion to GTK.

        Closing/changing context discards obsolete results. The operation owns its
        source/data access obligations; this helper does not make a shared native
        reader thread-safe or invent missing lookup results.
        """
        self.generation += 1
        generation = self.generation
        self.pending = True
        status = self.label(tr("Loading study data…"))
        self.content.append(status)
        future = self.executor.submit(operation)
        self.futures.add(future)

        def finished() -> bool:
            self.futures.discard(future)
            if generation != self.generation or not self.valid():
                return False
            self.pending = False
            if status.get_parent() is self.content:
                self.remove_content(status)
            try:
                complete(future.result())
            except Exception as error:
                if on_error:
                    on_error(error)
                    return False
                label = self.label(tr("Original text unavailable. Ordinary reading is unchanged."))
                label.set_tooltip_text(str(error))
                self.content.append(label)
                self.button(tr("Download study data"), self.download)
            return False

        future.add_done_callback(
            lambda _: GLib.idle_add(finished)
            if self.context and generation == self.generation
            else None
        )

    def lexical_choices(self, entries) -> None:
        """Present supplied lexical candidates, distinguishing dictionary senses from passage-specific meaning."""
        unique = {entry["id"]: entry for entry in entries}
        if len(unique) == 1:
            self.detail(next(iter(unique.values())))
            return
        self.content.append(
            self.label(
                tr(
                    "Choose a supplied lexical entry. Dictionary senses are not a claim about this passage."
                )
            )
        )
        for entry in unique.values():
            self.button(
                entry["lemma"] + " · " + entry["gloss"][:160], lambda e=entry: self.detail(e)
            )
        if not unique:
            self.content.append(self.label(tr("No lexical entry supplied for these identifiers.")))

    def verse_choices(self) -> None:
        """Return to the original selected passage/token view and reset incremental verse loading."""
        self.generation += 1
        self.clear()
        self.stage = "passage"
        self.go_back.set_visible(False)
        self.heading.set_text(tr("Explore the verse's words"))
        if self.dialog and self.dialog.get_content() is self:
            self.dialog.set_title(self.heading.get_text())
        self.instruction.set_visible(True)
        self.help_text.set_text(
            tr("Original words do not necessarily match translation words one for one.")
        )
        references = self.target.references
        self._verse_offset = 0
        self.passage_words(references)

    def translation_changed(self, *_: object) -> None:
        """Change only the displayed translation reader, retaining original source-token context."""
        if self._translation_syncing or not self.context:
            return
        index = self.translation.get_selected()
        if index >= len(self.translations):
            return
        from ..sword_provider import Reader

        name = self.translations[index]
        try:
            self.verse_reader = Reader(self.owner.library.root / name, name)
        except (ValueError, OSError, RuntimeError):
            self.verse_reader = None
        self.owner.reference_preview.dismiss()
        self.verse_choices()

    def verse_excerpt(self, reference):
        """Return a verified local translated excerpt or propagate unavailability/alignment failure."""
        if self.verse_reader is None:
            raise ValueError("Selected translation unavailable")
        excerpt = local_excerpt(
            self.verse_reader,
            reference,
            source_system=self.target.source.reader.versification,
            limit=40,
        )
        return passage_title(
            excerpt.start, excerpt.end, self.verse_reader.versification
        ), excerpt.text + (" …" if excerpt.more else "")

    def explore(self, reference) -> None:
        self.generation += 1
        self.clear()
        self.stage = "passage"
        self.go_back.set_visible(False)
        self._verse_offset = 0
        self.passage_words((reference,))

    def passage_words(self, references) -> None:
        """Load at most five selected verses per request and display actual mapped STEP tokens.

        Missing mappings/tokens remain explicit. Supplied script, transliteration
        and gloss are retained; translation words are not assumed to align one-to-one.
        """
        source = self.target.source
        batch = references[self._verse_offset : self._verse_offset + 5]

        def operation():
            rows = []
            for reference in batch:
                try:
                    refs = source_verse_references(reference, source.reader)
                except ValueError:
                    rows.append((reference, None, ()))
                    continue
                corpus = (
                    "tagnt-na27"
                    if source.reader.key(reference).getTestament() in (2, "\x02")
                    else "tahot-main"
                )
                rows.append(
                    (reference, corpus, tuple((ref, self.data.verse(corpus, ref)) for ref in refs))
                )
            return rows

        def show(rows) -> None:
            for reference, corpus, verses in rows:
                try:
                    caption, excerpt = self.verse_excerpt(reference)
                except (ValueError, OSError):
                    caption = passage_title(reference, system=source.reader.versification)
                    excerpt = tr("This passage is unavailable in the selected translation.")
                self.content.append(self.label(caption, True))
                translated = self.label(excerpt)
                translated._translated_reference = reference
                self.content.append(translated)
                if corpus is None:
                    self.content.append(self.label(tr("No verified alignment for this passage.")))
                    continue
                self.content.append(
                    self.label(
                        tr("Greek text") if corpus == "tagnt-na27" else tr("Hebrew / Aramaic text"),
                        True,
                    )
                )
                found = False
                for ref, tokens in verses:
                    if len(verses) > 1 or ref != reference:
                        self.content.append(
                            self.label(
                                tr("Source reference: {reference}").format(
                                    reference=passage_title(ref, system="NRSV")
                                )
                            )
                        )
                    flow = Gtk.FlowBox(
                        selection_mode=Gtk.SelectionMode.NONE,
                        min_children_per_line=1,
                        max_children_per_line=30,
                        column_spacing=6,
                        row_spacing=6,
                    )
                    if corpus == "tahot-main":
                        flow.set_direction(Gtk.TextDirection.RTL)
                    flow.add_css_class("action-card-list")
                    self.content.append(flow)
                    from ..passage_card import style_action_card

                    for token in tokens:
                        found = True
                        tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                        script = self.script_label(token["form"], token["language"])
                        script.set_selectable(False)
                        tile.append(script)
                        if token.get("gloss"):
                            gloss = self.label(token["gloss"])
                            gloss.set_selectable(False)
                            gloss.add_css_class("caption")
                            gloss.set_max_width_chars(18)
                            gloss.set_lines(2)
                            gloss.set_ellipsize(Pango.EllipsizeMode.END)
                            gloss.set_direction(Gtk.TextDirection.LTR)
                            tile.append(gloss)
                        button = Gtk.Button(child=tile)
                        button.update_property(
                            [Gtk.AccessibleProperty.LABEL],
                            [
                                token["form"]
                                + (" — " + token["gloss"] if token.get("gloss") else "")
                            ],
                        )
                        style_action_card(button)
                        button._source_token = token
                        button._source_corpus = corpus
                        button.connect(
                            "clicked", lambda _, c=corpus, t=token: self.token_detail(c, t)
                        )
                        flow.append(button)
                        if token["source_key"] == getattr(self, "passage_anchor", None):
                            button.grab_focus()
                if not found:
                    self.content.append(
                        self.label(tr("No words supplied for this mapped source verse."))
                    )
            self._verse_offset += len(batch)
            if self._verse_offset < len(references):
                more = self.button(tr("More verses"), lambda: more_clicked())

                def more_clicked() -> None:
                    self.remove_content(more)
                    self.passage_words(references)

            if self.lexical_metadata:
                self.button(
                    tr("Lexical entries for the selected translation word"), self.selected_lexemes
                )

        self.request(operation, show)

    def selected_lexemes(self) -> None:
        """Look up actual selected Strong identifiers without claiming exact STEP-token/sense alignment."""
        self.clear()
        self.stage = "word"
        self.go_back.set_visible(True)
        self.content.append(
            self.label(
                tr(
                    "Strong lexical lookup. Exact STEP token or extended-sense alignment is not established."
                )
            )
        )
        identifiers = self.lexical_metadata["identifiers"]
        self.request(
            lambda: [e for identifier in identifiers for e in self.data.candidates(identifier)],
            self.lexical_choices,
        )

    def previous(self, *_: object) -> None:
        if self.stage == "occurrences":
            self.detail(self.entry, self.corpus, getattr(self, "token", None))
        else:
            self.verse_choices()

    def token_detail(self, corpus, token) -> None:
        """Open supplied metadata for one exact source token and request its declared lexical tags."""
        tags = (
            [row[0] for row in token.get("lexical", [])]
            if corpus == "tahot-main"
            else token["tags"]
        )
        tags = list(dict.fromkeys(tags))
        self.passage_anchor = token["source_key"]
        self.clear()
        self.stage = "word"
        self.go_back.set_visible(True)
        self.content.append(self.script_label(token["form"], token["language"]))
        self.content.append(self.label(token["transliteration"] + " · " + token["gloss"]))
        self.content.append(self.label(tr("English lexical content")))
        self.token = token
        self.corpus = corpus
        self.request(
            lambda: [entry for tag in tags if (entry := self.data.lookup(tag))],
            lambda entries: self.token_choices(entries, corpus, token),
        )

    def token_choices(self, entries, corpus, token) -> None:
        """Show available token lexical entries or an explicit absence, without synthesizing meanings."""
        if len(entries) == 1:
            self.detail(entries[0], corpus, token)
        elif entries:
            for entry in entries:
                self.button(
                    entry["lemma"] + " · " + entry["gloss"][:160],
                    lambda e=entry: self.detail(e, corpus, token),
                )
        else:
            self.content.append(self.label(tr("No lexical entry supplied for these identifiers.")))

    def detail(self, entry, corpus=None, token=None) -> None:
        """Present supplied lexical content and bounded occurrences with language/source limitations visible."""
        self.clear()
        self.stage = "word"
        self.go_back.set_visible(True)
        self.entry = entry
        self.token = token
        self.instruction.set_visible(False)
        self.help_text.set_text(
            tr(
                "Dictionary meanings describe possible senses, not all meanings intended in this passage."
            )
        )
        corpus = corpus or ("tagnt-na27" if entry["id"].startswith("G") else "tahot-main")
        self.corpus = corpus
        language = token["language"] if token else entry["language"]
        self.heading.set_text(
            tr("Understand a Greek word")
            if language == "grc"
            else tr("Understand a Hebrew word")
            if language == "hbo"
            else tr("Understand an Aramaic word")
        )
        if self.dialog and self.dialog.get_content() is self:
            self.dialog.set_title(self.heading.get_text())
        form = token["form"] if token else entry["lemma"] or entry["id"]
        surface = self.script_label(form, language)
        surface.add_css_class("title-1")
        self.content.append(surface)
        transliteration = (token.get("transliteration") if token else "") or entry.get(
            "transliteration"
        )
        if transliteration:
            self.content.append(self.label(transliteration))
        self.content.append(self.label(tr("Common meanings"), True))
        self.content.append(
            self.label(entry["gloss"] or tr("No meaning supplied by the installed lexicon."))
        )
        from ..languages import language_name

        source = self.label(
            tr("Lexical content") + ": " + language_name(entry.get("gloss_language", "en"))
        )
        source.add_css_class("caption")
        self.content.append(source)
        # Basic dictionary categories are defined by the TBESG file header.
        categories = {
            "N": N_("Noun"),
            "V": N_("Verb"),
            "A": N_("Adjective"),
            "ADV": N_("Adverb"),
            "ART": N_("Article"),
            "PREP": N_("Preposition"),
            "CONJ": N_("Conjunction"),
            "PRT": N_("Particle"),
        }
        code = entry.get("category", "").split(":")[-1].split("-")[0].upper()
        category = tr(categories[code]) if code in categories else ""
        if not category and token and token["language"] in ("hbo", "arc"):
            # TEHMC at the pinned STEP commit defines N/V at the start of
            # each Hebrew/Aramaic word-function segment; do not infer tense.
            functions = [part[:1] for part in token["morphology"][1:].split("/")]
            function = next((c for c in functions if c in ("N", "V")), None)
            if function:
                category = tr(categories[function])
        if category:
            self.content.append(self.label(category))
        from ..resource_details import plain

        occurrences = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.content.append(occurrences)

        def show_occurrences(result) -> None:
            count = self.label(
                tr("{tokens} source tokens · {verses} distinct verses").format(**result)
            )
            count.add_css_class("caption")
            occurrences.append(count)
            chips = Gtk.FlowBox(
                selection_mode=Gtk.SelectionMode.NONE,
                min_children_per_line=1,
                max_children_per_line=8,
                column_spacing=6,
                row_spacing=6,
            )
            occurrences.append(chips)
            for reference in result["references"]:
                button = Gtk.Button(label=passage_title(reference, system="NRSV"))
                button._word_reference = reference
                button.connect("clicked", lambda _, r=reference: self.preview(r))
                chips.append(button)
            if result["addresses"] > len(result["references"]):
                button = self.button(
                    tr("See other occurrences"),
                    lambda: self.all_occurrences(corpus, entry),
                    occurrences,
                )
                button.set_halign(Gtk.Align.START)
                button.add_css_class("flat")

        self.request(
            lambda: self.data.occurrences(corpus, entry["id"], limit=8),
            show_occurrences,
            lambda error: occurrences.append(self.label(tr("Occurrence data is unavailable."))),
        )
        from ..disclosure import disclosure

        details = disclosure(label=tr("Linguistic details"))
        text = (
            tr("Dictionary headword") + ": " + (entry["lemma"] or entry["id"]) + "\n" + entry["id"]
        )
        if entry.get("transliteration"):
            text += "\n" + entry["transliteration"]
        if category:
            text += "\n" + category
        text += "\n" + (entry.get("category") or "") + "\n" + (token["morphology"] if token else "")
        if self.lexical_metadata:
            text += (
                "\n"
                + self.lexical_metadata["source_lemma"]
                + "\n"
                + self.lexical_metadata["source_morphology"]
            )
        text += "\n" + plain(entry.get("definition", ""))
        details.set_child(self.label(text))
        self.content.append(details)

    def preview(self, reference) -> None:
        """Open an actual corpus occurrence in the chosen translation through verified local reference mapping."""
        _source = self.target.source
        button = next(
            (c for c in self.children() if getattr(c, "_word_reference", None) == reference), None
        )
        from ..step_sources import SOURCE_URL

        index = self.translation.get_selected()
        if button and self.verse_reader and index < len(self.translations):
            self.owner.reference_preview.show(
                button,
                self.translations[index],
                self.verse_reader,
                reference,
                source_system="NRSV",
                provenance="STEPBible / Tyndale House · CC BY 4.0\n" + SOURCE_URL,
            )

    def children(self):
        """Yield dynamic content descendants used to locate existing occurrence controls."""

        def walk(parent):
            child = parent.get_first_child()
            while child:
                yield child
                yield from walk(child)
                child = child.get_next_sibling()

        yield from walk(self.content)

    def all_occurrences(self, corpus, entry) -> None:
        """Start paginated actual corpus occurrences while keeping token counts distinct from verse counts."""
        self.clear()
        self.stage = "occurrences"
        self.go_back.set_visible(True)
        self.heading.set_text(tr("Other occurrences"))
        if self.dialog and self.dialog.get_content() is self:
            self.dialog.set_title(self.heading.get_text())
        self.content.append(
            self.label((entry["lemma"] or entry["id"]) + " — " + tr("Lemma occurrences"), True)
        )
        self.content.append(
            self.label(
                tr(
                    "Counts refer to this source corpus; a word can have different meanings in context."
                )
            )
        )
        self.occurrence_offset = 0
        self.occurrence_rows(corpus, entry)

    def occurrence_rows(self, corpus, entry) -> None:
        """Append bounded occurrence cards, preserving unavailable translation passages as explicit states."""

        def show(result) -> None:
            if not self.occurrence_offset:
                self.content.append(
                    self.label(
                        tr("{tokens} source tokens · {verses} distinct verses").format(**result)
                    )
                )
            from ..passage_card import passage_card

            for ref in result["references"]:
                button = passage_card()
                heading, body = button._reference_labels
                try:
                    if self.verse_reader is None:
                        raise ValueError("Selected translation unavailable")
                    excerpt = local_excerpt(self.verse_reader, ref, source_system="NRSV", limit=1)
                    heading.set_text(
                        passage_title(excerpt.start, excerpt.end, self.verse_reader.versification)
                    )
                    body.set_text(excerpt.text)
                except ValueError:
                    heading.set_text(passage_title(ref, system="NRSV"))
                    body.set_text(tr("This passage is unavailable in the selected translation."))
                button._word_reference = ref
                button.connect("clicked", lambda _, r=ref: self.preview(r))
                self.content.append(button)
            self.occurrence_offset += len(result["references"])
            if self.occurrence_offset < result["addresses"]:
                more = self.button(tr("More results"), lambda: more_clicked())

                def more_clicked() -> None:
                    self.remove_content(more)
                    self.occurrence_rows(corpus, entry)

        self.request(
            lambda: self.data.occurrences(
                corpus, entry["id"], offset=self.occurrence_offset, limit=30
            ),
            show,
        )

    def leave(self, restore_focus: bool = True) -> None:
        if self.dialog:
            self.restore_focus = restore_focus
            self.dialog.close()

    def refresh(self) -> None:
        if self.dialog and not self.valid():
            self.leave(restore_focus=False)

    def close(self) -> None:
        self.leave()
        self.generation += 1
        self.dismiss_offer()
        self.executor.shutdown(wait=False, cancel_futures=True)
