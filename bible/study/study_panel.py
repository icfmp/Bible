"""Native passage study tools and the existing synchronized commentary reader."""

from __future__ import annotations

import logging
import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gio, GLib, Gtk, Pango

from ..i18n import N_, tr
from ..reading.reading_style import apply_direction
from ..resource_details import plain
from ..shared_ui import MetadataLabel
from ..sword_provider import CommentaryReader, VersificationMismatch
from ..reference_resolution import resolve, introduction_key
from ..reading.scroll_motion import stop_native_scroll
from ..catalogue.version_chooser import (
    DirectChoices,
    choice_details,
    download_resource_action,
    fit_resource_choices,
)


class StudyPanel(Gtk.Box):
    """Own GTK study tools and a bounded commentary view synchronized through verified references."""

    def __init__(self, owner) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.owner = owner
        self.names: list[str | None] = []
        self._syncing = False
        self._choice_idle = 0
        self._choice_name = None
        self._stamp = None
        self._readers = {}
        self._choice_details: list[tuple[str, str, str]] = []
        self.reader: CommentaryReader | None = None
        self.current_position: int | None = None
        self.loaded = []
        self.ranges = {}
        self._display_context = None
        self._positioning = False
        self._reveal_tick = 0
        self._loading = False
        self._missing_near = 0
        self._scroll_idle = 0
        self._load_idle = 0
        self._processing_scroll = False
        self.translate = tr
        self.add_css_class("view")
        self.add_css_class("study-panel")
        self.add_css_class("study-drawer")
        self.header = Adw.HeaderBar(show_start_title_buttons=False, show_end_title_buttons=False)
        self.header.add_css_class("flat")
        title = Gtk.Label(
            label=tr("Passage study"),
            ellipsize=Pango.EllipsizeMode.END,
            width_chars=1,
            max_width_chars=22,
        )
        title.add_css_class("heading")
        self.header.set_title_widget(title)
        self.hide_button = Gtk.Button(icon_name="go-next-symbolic", tooltip_text=tr("Hide study"))
        self.hide_button.update_property([Gtk.AccessibleProperty.LABEL], [tr("Hide study")])
        self.hide_button.connect("clicked", lambda *_: owner.study_button.set_active(False))
        self.header.pack_start(self.hide_button)
        self.build_commentary_chooser()
        self.immersive_button = Gtk.Button(
            icon_name="view-fullscreen-symbolic", tooltip_text=tr("Read in immersive mode")
        )
        self.immersive_button.connect("clicked", lambda *_: owner.enter_immersion("commentary"))
        self.immersive_button.add_css_class("flat")
        self.header.pack_end(self.immersive_button)
        self.append(self.header)
        self.tools = Gtk.Stack(vexpand=True, hhomogeneous=False, vhomogeneous=False)
        switcher = Gtk.StackSwitcher(stack=self.tools, halign=Gtk.Align.FILL)
        self.tools_switcher = switcher
        switcher.add_css_class("study-tools")
        layout = switcher.get_layout_manager()
        if isinstance(layout, Gtk.BoxLayout):
            layout.set_homogeneous(False)
        switcher.set_margin_start(12)
        switcher.set_margin_end(12)
        self.append(switcher)
        self.context_heading = Gtk.Label(xalign=0, wrap=True, margin_start=12, margin_end=12)
        self.context_heading.add_css_class("heading")
        self.append(self.context_heading)
        from ..annotations_ui.passage_notes import PassageNotes

        self.notes = PassageNotes(owner)
        from .study_references import StudyReferences

        self.references = StudyReferences(owner)
        notes_scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
        notes_scroll.set_child(self.notes)
        self.notes.bind_scroll(notes_scroll)
        self.tools.add_titled(notes_scroll, "notes", tr("Notes"))
        self.tools.add_titled(self.references, "references", tr("References"))
        self.commentaries = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.commentaries.append(self.choice_button)
        self.tools.add_titled(self.commentaries, "commentaries", tr("Commentaries"))
        tool = owner.study_settings.tool
        self.tools.set_visible_child_name(
            tool if tool in ("notes", "references", "commentaries") else "commentaries"
        )

        def compact_labels(widget) -> None:
            if isinstance(widget, Gtk.Label):
                widget.set_ellipsize(Pango.EllipsizeMode.END)
                widget.set_width_chars(1)
            if isinstance(widget, Gtk.ToggleButton):
                widget.set_tooltip_text(None)
            child = widget.get_first_child()
            while child:
                compact_labels(child)
                child = child.get_next_sibling()

        compact_labels(switcher)
        self.append(self.tools)
        self.tools.connect("notify::visible-child-name", self.tool_changed)
        # Retain semantic source/reference fields for existing synchronization
        # and accessible tooltips, without duplicating long in-content banners.
        self.source = Gtk.Label()
        self.passage = Gtk.Label()
        for label in (self.passage, self.notes.heading, self.references.heading):
            label.connect("notify::label", lambda *_: self.update_context_heading())
        self.passage.connect(
            "notify::label",
            lambda *_: self.text.update_property(
                [Gtk.AccessibleProperty.LABEL],
                [tr("Commentary text") + ": " + self.passage.get_text()],
            ),
        )
        self.status = MetadataLabel(
            xalign=0, wrap=True, selectable=True, margin_start=16, margin_end=16, visible=False
        )
        self.status.connect(
            "notify::label", lambda *_: self.status.set_visible(bool(self.status.get_text()))
        )
        self.commentaries.append(self.status)
        self.text = Gtk.TextView(
            editable=False,
            cursor_visible=False,
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            left_margin=24,
            right_margin=24,
            top_margin=20,
            bottom_margin=24,
        )
        # Native context menu retains sparse-entry navigation and source prefaces
        # without an always-visible overflow control or duplicate Library details.
        actions = Gio.SimpleActionGroup()
        self.entry_actions = {}
        menu = Gio.Menu()
        for name, label, callback in (
            ("previous-entry", "Previous available entry", lambda *_: self.step_entry(-1)),
            ("next-entry", "Next available entry", lambda *_: self.step_entry(1)),
            ("source-preface", "Read source preface", lambda *_: self.show_preface()),
        ):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", callback)
            action.set_enabled(False)
            actions.add_action(action)
            self.entry_actions[name] = action
            menu.append(tr(label), "commentary." + name)
        self.text.insert_action_group("commentary", actions)
        self.text.set_extra_menu(menu)
        self.text.add_css_class("study-reader")
        self.text.update_property([Gtk.AccessibleProperty.LABEL], [tr("Commentary text")])
        self.scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        self.scroll.add_css_class("reading-scroll")
        self.scroll.set_child(self.text)
        from ..reading.scroll_motion import ScrollMotion

        self.motion = ScrollMotion(self.scroll)
        self.pages = Gtk.Stack(vexpand=True, hhomogeneous=False, vhomogeneous=False)
        self.pages.add_named(self.scroll, "reading")
        self.empty = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            margin_start=16,
            margin_end=16,
            margin_top=12,
            valign=Gtk.Align.START,
        )
        self.download = Gtk.Button(
            child=Gtk.Label(label=tr("Download a commentary"), wrap=True), halign=Gtk.Align.CENTER
        )
        self.download.connect("clicked", lambda *_: self.open_library())
        self.empty.append(self.download)
        self.pages.add_named(self.empty, "empty")
        from .study_empty import empty_state

        self.empty_entry = empty_state(
            N_("No commentary available"),
            N_("This resource has no commentary in this chapter."),
            "text-x-generic-symbolic",
        )
        self.pages.add_named(self.empty_entry, "no-entry")
        self.pages.set_visible_child_name("empty")
        self.commentaries.append(self.pages)
        self.scroll.get_vadjustment().connect("value-changed", self.scrolled)
        self._layout_geometry = None
        self._layout_anchor = None
        self._adapt_tick = 0
        self._adapt_frames = 0
        self.text.connect("map", self.queue_adapt)
        self.text.connect("unmap", self.cancel_adapt)
        for adjustment in (self.scroll.get_hadjustment(), self.scroll.get_vadjustment()):
            adjustment.connect("changed", self.queue_adapt)
        self.scroll.get_vadjustment().connect(
            "value-changed", lambda *_: self.queue_adapt(frames=1)
        )
        owner.split.connect(
            "notify::show-sidebar",
            lambda *_: self.queue_adapt()
            if owner.split.get_show_sidebar()
            else self.cancel_adapt(),
        )
        self.sidebar_preferences = None
        from .word_study import WordStudy

        self.words = WordStudy(owner)
        self.tool_controls()

    @property
    def tool(self):
        return self.tools.get_visible_child_name()

    def update_context_heading(self) -> None:
        """Present one contextual reference and expose it accessibly when the reader is not alongside it."""
        if not hasattr(self, "context_heading") or not hasattr(self, "passage"):
            return
        tab = self.owner.active_tab
        label = (
            self.notes.heading.get_text()
            if self.tool == "notes"
            else self.references.heading.get_text()
            if self.tool == "references"
            else self.passage.get_text()
        )
        if self.tool == "notes":
            target = self.notes.indicated_passage()
            if target:
                from ..reference_labels import passage_label

                label = passage_label(*target, tab.reader.versification)
        self.context_heading.set_text(label)
        split = getattr(self.owner, "split", None)
        reader_visible = bool(
            tab
            and tab.text.get_mapped()
            and split
            and not split.get_collapsed()
            and not getattr(self.owner, "immersion", None)
        )
        self.context_heading.set_visible(
            bool(label) and (self.tool == "references" or not reader_visible)
        )
        self.tools.update_property([Gtk.AccessibleProperty.DESCRIPTION], [label])

    def tool_controls(self) -> None:
        self.immersive_button.set_visible(self.tool == "commentaries")
        self.update_context_heading()

    def tool_changed(self, *_: object) -> None:
        """Persist the chosen study tool, reset stale driving intent and refresh its current context."""
        self.tool_controls()
        self.owner.study_settings.tool = self.tool
        try:
            self.owner.study_settings.save()
        except (OSError, ValueError) as error:
            self.owner.report_session_error(tr("Unable to save study preferences."), error)
        coordinator = getattr(self.owner, "reading_sync", None)
        if coordinator:
            coordinator.driver = None
            coordinator.needs_sync = False
            coordinator.forced_position = None
        if self.tool == "notes":
            self.notes.refresh()
            self.references.refresh()
        else:
            self.refresh(force=True)
        self.update_indicator()

    @property
    def commentary_font(self):
        # The legacy generic default is not a custom font choice. Change only
        # docked commentary prose; never write back or affect immersion/UI.
        font = self.owner.preferences.value.study_font
        return "Roboto" if font == "sans-serif" else font

    def apply_typography(self) -> None:
        """Apply content typography while leaving generated UI-context labels to the native interface font."""
        from ..preferences import ReadingPreferences, native_reading_family

        size = self.owner.preferences.value.study_size or 12
        self.sidebar_preferences = ReadingPreferences(
            font=self.commentary_font, size=size, line_spacing="normal"
        )
        self.text.set_pixels_inside_wrap(0)
        self.text.set_pixels_below_lines(0)
        buffer = self.text.get_buffer()
        tag = buffer.get_tag_table().lookup("reader-typography")
        if tag is None:
            tag = buffer.create_tag("reader-typography")
        tag.props.family = native_reading_family(self.commentary_font)
        tag.props.size_points = size
        tag.props.line_height = 1.5
        buffer.apply_tag(tag, buffer.get_start_iter(), buffer.get_end_iter())
        document, _ = getattr(self.text, "_bible_copy_source", (None, 0))
        if document:
            for span in document.styles:
                if span.kind == "ui-context" and span.end <= buffer.get_char_count():
                    buffer.remove_tag(
                        tag,
                        buffer.get_iter_at_offset(span.start),
                        buffer.get_iter_at_offset(span.end),
                    )

    def queue_adapt(self, *_: object, frames=8) -> None:
        """Queue bounded layout-settling frames only while the commentary view is visible."""
        if (
            self.owner.closed
            or not self.text.get_mapped()
            or not self.owner.split.get_show_sidebar()
        ):
            return
        self._adapt_frames = max(self._adapt_frames, frames)
        if not self._adapt_tick:
            self._adapt_tick = self.add_tick_callback(self._settle_layout)

    def cancel_adapt(self, *_: object) -> None:
        if self._adapt_tick:
            self.remove_tick_callback(self._adapt_tick)
        self._adapt_tick = 0
        self._adapt_frames = 0

    def _settle_layout(self, *_: object) -> bool:
        self._adapt_frames -= 1
        self.adapt()
        if self._adapt_frames > 0:
            return True
        self._adapt_tick = 0
        return False

    def adapt(self, *_: object) -> bool:
        """Recompute native margins after geometry changes and restore the previous commentary anchor."""
        geometry = (self.scroll.get_width(), self.scroll.get_height())
        if geometry != self._layout_geometry and geometry[0] > 0:
            anchor = self._layout_anchor or self.anchor()
            self.text.set_left_margin(24)
            self.text.set_right_margin(24)
            self._layout_geometry = geometry
            if anchor:
                self.reveal(*anchor, force=True)
        if not self._positioning:
            self._layout_anchor = self.anchor()
        return not self.owner.closed

    def open_library(self) -> None:
        self.owner.contextual_library("commentary", "commentary")

    def build_commentary_chooser(self) -> None:
        """Use the reader's wrapped native choices and keep the closed trigger compact."""
        self.choice_caption = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, width_chars=1)
        self.choice_caption.set_hexpand(True)
        trigger = Gtk.Box(spacing=8)
        trigger.append(self.choice_caption)
        trigger.append(Gtk.Image(icon_name="pan-down-symbolic", pixel_size=12))
        self.choice_button = Gtk.MenuButton(child=trigger, margin_start=12, margin_end=12)
        self.choice_button.set_can_shrink(True)
        self.choice_popover = Gtk.Popover()
        self.choices = DirectChoices()
        self.choices.connect("notify::selected", self.selection_changed)
        self.choices.connect("reselected", lambda *_: self.choice_popover.popdown())
        self.choice_search = Gtk.SearchEntry(placeholder_text=tr("Search commentaries"))
        self.choice_search.update_property(
            [Gtk.AccessibleProperty.LABEL], [tr("Search commentaries")]
        )
        self.choice_search.connect("changed", self.filter_commentary_choices)
        self.choice_search.connect("activate", lambda *_: self.choices.activate_first_match())
        self.choice_search.connect("stop-search", lambda *_: self.choice_popover.popdown())
        self.download_more = download_resource_action(tr("Download more…"))
        self.download_more.connect("clicked", lambda *_: self.open_library())
        content = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            margin_top=8,
            margin_bottom=8,
            margin_start=8,
            margin_end=8,
        )
        for child in (self.choice_search, self.choices, Gtk.Separator(), self.download_more):
            content.append(child)
        self.choice_popover.set_child(content)
        self.choice_button.set_popover(self.choice_popover)
        self.choice_popover.connect_after("show", self.show_commentary_choices)
        self.choice_popover.connect_after("map", lambda *_: self.choice_search.grab_focus())
        self.choice_popover.connect("closed", lambda *_: self.choice_search.set_text(""))
        self.owner._reading_popovers.append(self.choice_popover)

    def show_commentary_choices(self, _: Gtk.Popover) -> None:
        """Restore the committed row after any unconfirmed keyboard navigation."""
        self.choices.set_selected(self.choices.get_selected())
        self.fit_commentary_choices()

    def fit_commentary_choices(self) -> None:
        """Leave room for the search entry and footer around the visible rows."""
        fit_resource_choices(self.choice_popover, self.choices, self.owner, max_height=500)

    def filter_commentary_choices(self, entry: Gtk.SearchEntry) -> None:
        self.choices.filter(entry.get_text())
        self.fit_commentary_choices()

    def refresh(self, force: bool = False) -> None:
        """Refresh tool/source choices only when the active tab/inventory context changes or force is requested."""
        self.words.refresh()
        tab = self.owner.active_tab
        if tab is None:
            self.references.refresh(force=force)
            return
        if self.tool != "commentaries":
            if self.tool == "notes":
                self.notes.refresh(force=force)
            self.references.refresh(force=force)
            return
        installed = self.owner.library.installed("commentary")
        if not getattr(tab, "_commentary_default_applied", False):
            tab._commentary_default_applied = True
            if tab.state.commentary is None:
                tab.state.commentary = self.owner.study_settings.last_commentary
        stamp = (
            id(tab),
            tab.state.commentary,
            tab.state.reference,
            tab.state.resource,
            id(tab.reader),
            tuple(installed),
        )
        if not force and stamp == self._stamp:
            return
        self._stamp = stamp
        self._syncing = True
        names: list[str | None] = [None, *installed]
        if tab.state.commentary and tab.state.commentary not in installed:
            from ..module_lifecycle import ModuleLifecycle

            if not ModuleLifecycle(self.owner.library).was_removed(tab.state.commentary):
                names.append(tab.state.commentary)
        details = [(tr("Choose a commentary"), "", "")]
        captions = [details[0][0]]
        for name in (name for name in names if name is not None):
            try:
                resource = self.owner.library.resource(name)
                title, provider, code = choice_details(resource)
                details.append((title, provider, code))
                captions.append(code or title)
            except (OSError, ValueError):
                title = tr("{name} (Missing commentary)").format(name=name)
                details.append((title, "", ""))
                captions.append(title)
        if names != self.names or details != self._choice_details:
            self.names = names
            self._choice_details = details
            self.choices.set_model(
                Gtk.StringList.new([title for title, _, _ in details]),
                details,
                aliases=[name or "" for name in names],
            )
            self.fit_commentary_choices()
        index = names.index(tab.state.commentary) if tab.state.commentary in names else 0
        self.choices.set_selected(index)
        self.choice_caption.set_text(captions[index])
        full = details[index][0]
        self.choice_button.set_tooltip_text(full)
        self.choice_button.update_property([Gtk.AccessibleProperty.LABEL], [full])
        self._syncing = False
        self.render(tab, installed)

    def clear_content(self) -> None:
        """Cancel view work and clear rendered sections/indicators without altering source or annotations."""
        if self.pages.get_visible_child_name() == "no-entry":
            self.pages.set_visible_child_name("reading")
        self._chapter_context = None
        self.alignment_introductions = ()
        self.cancel_scroll()
        self.cancel_reveal()
        self.loaded = []
        self.ranges = {}
        self.current_position = None
        self._layout_anchor = None
        if self.owner.active_tab:
            self.owner.active_tab.mark_commentary_range(None, None)
        self.text.get_buffer().set_text("")

    @property
    def entry_text(self):
        return (
            self.reader.index.text(self.current_position)
            if self.reader and self.current_position is not None
            else ""
        )

    def render(self, tab, installed) -> None:
        """Open the selected installed commentary and restore only a matching saved section context."""
        self.passage.set_text(tab.passage_title())
        name = tab.state.commentary
        if name is None or name not in installed:
            self.pages.set_visible_child_name("empty")
            self.clear_content()
            self.reader = None
            self.source.set_text("")
            self.status.set_text(
                tr("Choose or download a commentary.")
                if name is None
                else tr(
                    "This commentary is no longer installed. Choose another or download it again."
                )
            )
            self.entry_controls()
            return
        try:
            self.pages.set_visible_child_name("reading")
            resource = self.owner.library.resource(name)
            self.source.set_text(f"{plain(resource.description)} — {resource.source}")
            context = (id(tab), name)
            if context != self._display_context:
                self.clear_content()
                self._display_context = context
            if name not in self._readers:
                self._readers[name] = CommentaryReader(self.owner.library.root / name, name)
            self.reader = self._readers[name]
            apply_direction(self.text, self.reader)
            if tab.reader is None:
                self.clear_content()
                self.status.set_text(tr("Open a Bible passage to read its commentary."))
                return
            self.follow(tab.state.reference)
            saved = tab.state.commentary_positions.get(name)
            if context != getattr(self, "_last_restored_context", None):
                self._last_restored_context = context
                if saved and self.current_position is not None:
                    section = self.reader.index.sections[self.current_position]
                    if section.index == saved["index"]:
                        offset = saved["offset"]
                        if saved.get("canonical"):
                            from ..paged_sources import CommentaryPages
                            from ..pagination import Anchor

                            document = CommentaryPages(self.reader, resource).document(
                                self.current_position, self.owner.preferences.value
                            )
                            offset = max(
                                0,
                                document.locate(Anchor(section.start, offset, True))
                                - document.spans[0].body,
                            )
                        self.reveal(self.current_position, offset, force=True)
        except VersificationMismatch as error:
            self.clear_content()
            self.reader = None
            self.status.set_text(
                tr("Different versifications. Automatic alignment is unavailable.") + f" ({error})"
            )
        except Exception as error:
            self.clear_content()
            self.reader = None
            self.status.set_text(tr("Unable to read this commentary.") + f" {error}")
        self.entry_controls()

    def follow(self, reference) -> None:
        """Follow a Bible reference through verified mapping, keeping introductions distinct from verse bodies.

        Absent/unmappable content clears its indicator and shows an unavailable
        state; it never substitutes a nearby commentary as an exact correspondence.
        """
        if not self.reader:
            return
        try:
            resolved = resolve(
                reference,
                self.owner.active_tab.reader.versification,
                self.reader,
                require_entry=False,
                include_introductions=True,
            )
        except (ValueError, VersificationMismatch) as error:
            logging.getLogger(__name__).warning(
                "Commentary alignment failed for %s (%s -> %s): %s",
                reference,
                self.owner.active_tab.reader.versification,
                self.reader.versification,
                error,
            )
            self.clear_content()
            self.status.set_text(tr("No verified alignment for this passage."))
            self.entry_controls()
            return
        self.alignment_introductions = resolved.introductions
        reference = resolved.start or resolved.introductions[0]
        replaced = self.ensure_chapter(reference, introduction=resolved.start is None)
        position = self.reader.index.locate(resolved.start) if resolved.start else None
        contexts = {introduction_key(ref, self.reader).getIndex() for ref in resolved.introductions}
        available = next(
            (
                i
                for i in self.loaded
                if self.reader.index.sections[i].introduction
                and self.reader.index.sections[i].index in contexts
            ),
            None,
        )
        if available is not None:
            position = available
        if position is None or not self.reader.index.text(position).strip():
            self.cancel_reveal()
            self.current_position = None
            self.owner.active_tab.mark_commentary_range(None, None)
            self._missing_near = self.reader.index.near(resolved.start) if resolved.start else 0
            self.passage.set_text(self.owner.active_tab.passage_title())
            self.status.set_text(tr("No commentary for this passage."))
            # An absent verse must not hide readable entries elsewhere in the
            # loaded chapter. Only a truly empty chapter gets the centered view.
            empty = not self.text.get_buffer().props.text.strip()
            self.pages.set_visible_child_name("no-entry" if empty else "reading")
            if empty:
                self.status.set_text("")
            self.entry_controls()
            return
        self.pages.set_visible_child_name("reading")
        self.status.set_text(
            tr("This passage includes introductory text, shown with the commentary.")
            if contexts and available is not None
            else tr(
                "This passage includes introductory text without a separate commentary introduction. Showing the aligned verse."
            )
            if contexts
            else ""
        )
        self.current_position = position
        self.passage.set_text(self.reader.index.label(position))
        self.reveal(position, force=replaced, animate=not replaced)
        self.entry_controls()
        self.update_indicator()

    def ensure_chapter(self, reference, introduction: bool = False) -> bool:
        """Load actual nonempty overlapping sections/intros, returning whether the view was rebuilt."""
        key = (
            introduction_key(reference, self.reader) if introduction else self.reader.key(reference)
        )
        context = (id(self.reader), key.getOSISBookName(), key.getChapter())
        position = self.reader.index._section_by_native_index.get(key.getIndex())
        covered = position is not None
        if (
            covered
            and position in self.loaded
            or not covered
            and context == getattr(self, "_chapter_context", None)
        ):
            self._chapter_context = context
            return False
        key.setVerse(1)
        first = key.getIndex()
        key.setVerse(key.getVerseMax())
        last = key.getIndex()
        key.setIntros(True)
        key.setVerse(0)
        intros = {key.getIndex()}
        if key.getChapter() == 1:
            key.setChapter(0)
            key.setVerse(0)
            intros.add(key.getIndex())
        self.loaded = [
            i
            for i, s in enumerate(self.reader.index.sections)
            if (s.index <= last and s.last_index >= first or s.introduction and s.index in intros)
            and self.reader.index.text(i).strip()
        ]
        self._chapter_context = context
        self.current_position = None
        self.rebuild()
        return True

    def update_indicator(self) -> None:
        """Project current study coverage into the Bible, clearing unverified/hidden coverage."""
        tab = self.owner.active_tab
        if not tab:
            return
        if tab.reader and self.owner.split.get_show_sidebar():
            if self.tool == "notes":
                target = self.notes.indicated_passage()
                tab.mark_commentary_range(*(target or (None, None)))
                self.update_context_heading()
                return
            if self.tool == "references":
                context = None if self.references.pending else self.references.context
                target = (
                    context[2:]
                    if context and context[:2] == (tab.state.resource, tab.reader)
                    else (None, None)
                )
                tab.mark_commentary_range(*target)
                return
        if (
            self.tool != "commentaries"
            or not tab.reader
            or not self.reader
            or self.current_position is None
            or not self.owner.split.get_show_sidebar()
        ):
            tab.mark_commentary_range(None, None)
            return
        section = self.reader.index.sections[self.current_position]
        if section.introduction:
            tab.mark_commentary_range(None, None)
            return
        try:
            passages = [
                (
                    resolve(
                        first, self.reader.versification, tab.reader, require_entry=False
                    ).start,
                    resolve(last, self.reader.versification, tab.reader, require_entry=False).end,
                )
                for first, last in section.passages
            ]
            tab.mark_commentary_segments(passages)
        except ValueError:
            tab.mark_commentary_range(None, None)

    def anchor(self):
        position = self.visible_section()
        if position is None:
            return None
        rect = self.text.get_visible_rect()
        _, iterator = self.text.get_iter_at_location(rect.x, rect.y)
        body = self.ranges[position][1]
        return position, max(0, iterator.get_offset() - body)

    def visible_section(self):
        """Locate the first commentary section at the viewport using native text geometry."""
        if not self.ranges:
            return None
        rect = self.text.get_visible_rect()
        buffer = self.text.get_buffer()
        for position, (start, body, end) in self.ranges.items():
            top = self.text.get_iter_location(buffer.get_iter_at_offset(start)).y
            bottom = self.text.get_iter_location(buffer.get_iter_at_offset(end)).y
            if top <= rect.y < bottom:
                return position
            if rect.y <= top < rect.y + rect.height:
                return position
        return next(reversed(self.ranges))

    def rebuild(self, anchor=None, incremental: bool = False) -> None:
        """Rebuild the bounded commentary window and exact copy/style metadata on GTK's thread.

        Incremental rebuilds retain the common text buffer portion and its native
        marks so live scrolling does not lose its anchor.
        """
        self.cancel_scroll()
        self.cancel_reveal()
        self._positioning = True
        previous_ranges = self.ranges
        from ..paged_sources import CommentaryPages
        from ..pagination import Document, StyleSpan
        from ..reading.bible_render import bind_copy
        from ..commentary_format import apply

        source = CommentaryPages(
            self.reader, self.owner.library.resource(self.owner.active_tab.state.commentary)
        )
        pieces = []
        styles = []
        self.ranges = {}
        self._prefaces = {}
        offset = 0
        for position in self.loaded:
            document = source.document(position, self.owner.preferences.value)
            heading = ""  # Shared source document owns the localized UI context.
            self._prefaces[position] = document.has_preface
            base = offset + len(heading)
            pieces.extend([heading, document.text, "\n\n"])
            styles.extend(StyleSpan(s.kind, s.start + base, s.end + base) for s in document.styles)
            self.ranges[position] = (
                offset,
                base + document.spans[0].body,
                base + len(document.text),
            )
            offset = base + len(document.text) + 2
        document = Document("study", "".join(pieces), (), tuple(styles))
        buffer = self.text.get_buffer()
        common = (
            [position for position in self.loaded if position in previous_ranges]
            if incremental
            else []
        )
        if common:
            first, last = common[0], common[-1]
            old_start, old_end = previous_ranges[first][0], previous_ranges[last][2] + 2
            new_start, new_end = self.ranges[first][0], self.ranges[last][2] + 2
            # Keep GTK's marks and visible paragraph in the unchanged portion.
            # A complete set_text discards that anchor during a live gesture.
            if old_start != new_start:
                stop_native_scroll(self.scroll)
            buffer.delete(buffer.get_iter_at_offset(old_end), buffer.get_end_iter())
            buffer.delete(buffer.get_start_iter(), buffer.get_iter_at_offset(old_start))
            buffer.insert(buffer.get_start_iter(), document.text[:new_start])
            buffer.insert(buffer.get_end_iter(), document.text[new_end:])
            # Insertions can inherit the adjacent entry's heading/emphasis.
            # Reapply the document's verified tags, keeping text and GTK marks.
            buffer.remove_all_tags(buffer.get_start_iter(), buffer.get_end_iter())
        else:
            buffer.set_text(document.text)
        bind_copy(self.text, document)
        self.apply_typography()
        palette = (
            "contrast-night" if self.owner.reading_style.manager.get_dark() else "contrast-day"
        )
        apply(
            self.text, [(s.kind, s.start, s.end) for s in styles], self.sidebar_preferences, palette
        )
        # Native sidebar ink follows theme/contrast changes without a rebuild.
        # The Bible's fixed palette colors must not override it here.
        number = buffer.get_tag_table().lookup("source-number")
        if number:
            number.props.foreground_set = False
        if common:
            self._positioning = False
            self._layout_anchor = anchor
        elif anchor:
            self.reveal(anchor[0], anchor[1], force=True)
        else:
            self.reveal(self.current_position, force=True)

    def cancel_reveal(self) -> None:
        self.motion.cancel()
        if self._reveal_tick:
            self.text.remove_tick_callback(self._reveal_tick)
            self._reveal_tick = 0
        self._positioning = False

    def reveal(self, position, offset=0, force: bool = False, animate: bool = False) -> None:
        """Schedule cancellable native layout settling before positioning or animating a section."""
        if position not in self.ranges:
            return
        buffer = self.text.get_buffer()
        start, body, end = self.ranges[position]
        visible = self.text.get_visible_rect()
        top = self.text.get_iter_location(buffer.get_iter_at_offset(start)).y
        bottom = self.text.get_iter_location(buffer.get_iter_at_offset(end)).y
        if not force and (
            top <= visible.y < bottom or visible.y <= top < visible.y + visible.height
        ):
            return
        self._layout_anchor = (position, offset)
        self.cancel_reveal()
        self._positioning = True
        if not animate:
            stop_native_scroll(self.scroll)
        frames = [0]

        def restore(*_: object) -> bool:
            if self.owner.closed or position not in self.ranges:
                self._reveal_tick = 0
                self._positioning = False
                return False
            frames[0] += 1
            self.text.set_bottom_margin(max(24, self.text.get_visible_rect().height))
            if frames[0] < 3:
                return True
            first, begin, last = self.ranges[position]
            iterator = buffer.get_iter_at_offset(min(last, begin + offset) if offset else first)
            # Source labels can start with a zero-scale native decoration.
            # Its glyph box sits below the visible text's top; reveal the
            # whole line rather than clipping the retained source heading.
            target_y = (
                self.text.get_iter_location(iterator).y
                if offset
                else self.text.get_line_yrange(iterator)[0]
            )
            rect = self.text.get_visible_rect()
            adjustment = self.scroll.get_vadjustment()
            destination = adjustment.get_value() + target_y - rect.y
            if animate:
                self._positioning = False
                self._reveal_tick = 0
                context = self._display_context
                chapter = self._chapter_context
                self.motion.move(
                    destination,
                    valid=lambda: not self.owner.closed
                    and context == self._display_context
                    and chapter == self._chapter_context
                    and self.tool == "commentaries"
                    and self.current_position == position,
                )
                return False
            adjustment.set_value(destination)
            if frames[0] < 5:
                return True
            self._positioning = False
            self._reveal_tick = 0
            return False

        self._reveal_tick = self.text.add_tick_callback(restore)

    def scrolled(self, *_: object) -> None:
        """Coalesce eligible visible commentary scroll work after GTK adjustment notification unwinds."""
        if (
            self._positioning
            or self.motion.running
            or not self.loaded
            or not self.reader
            or self.owner.closed
            or not self.owner.split.get_show_sidebar()
        ):
            return
        if getattr(self.text, "_reader_reflow_tick", 0):
            return
        # Read layout/anchors after GTK finishes the adjustment notification;
        # coalesce it with any pending scroll work and cancel it on replacement.
        if not self._scroll_idle and not self._processing_scroll:
            self._scroll_idle = GLib.idle_add(self.process_scroll)

    def cancel_scroll(self) -> None:
        for name in ("_scroll_idle", "_load_idle"):
            source = getattr(self, name, 0)
            if source:
                GLib.source_remove(source)
                setattr(self, name, 0)
        self._loading = False

    def process_scroll(self) -> bool:
        """Remember user-led position and queue bounded neighbour loading near the visible window edges."""
        self._scroll_idle = 0
        if (
            self.owner.closed
            or not self.owner.split.get_show_sidebar()
            or self._positioning
            or not self.loaded
            or not self.reader
            or getattr(self.text, "_reader_reflow_tick", 0)
        ):
            return False
        self._processing_scroll = True
        try:
            self.remember_position()
            adjustment = self.scroll.get_vadjustment()
            if not self._loading and self.owner.reading_sync.driver == "commentary":
                before = adjustment.get_value() < 100 and self.loaded[0] > 0
                after = (
                    adjustment.get_value() + adjustment.get_page_size()
                    > adjustment.get_upper() - 180
                    and self.loaded[-1] + 1 < len(self.reader.index.sections)
                )
                if before or after:
                    self._loading = True
                    self._load_idle = GLib.idle_add(self.load_more, -1 if before else 1)
        finally:
            self._processing_scroll = False
        return False

    def load_more(self, direction) -> bool:
        """Expand toward neighbouring sections while retaining at most20 loaded entries and a viewport anchor."""
        self._load_idle = 0
        self._loading = False
        if (
            self.owner.closed
            or not self.owner.split.get_show_sidebar()
            or not self.reader
            or not self.loaded
        ):
            return False
        anchor = self.anchor()
        first = max(0, self.loaded[0] - 3) if direction < 0 else self.loaded[0]
        last = (
            min(len(self.reader.index.sections), self.loaded[-1] + 4)
            if direction > 0
            else self.loaded[-1] + 1
        )
        loaded = list(range(first, last))
        if len(loaded) > 20:
            loaded = loaded[:20] if direction < 0 else loaded[-20:]
        if loaded == self.loaded:
            return False
        if anchor and anchor[0] not in loaded:
            anchor = (loaded[0 if direction > 0 else -1], 0)
        self.loaded = loaded
        self.rebuild(anchor, incremental=True)
        return False

    def remember_position(self) -> None:
        """Save a commentary-driven section/offset to session state without moving the Bible."""
        if (
            not hasattr(self.owner, "reading_sync")
            or self.owner.reading_sync.driver != "commentary"
        ):
            return
        anchor = self.anchor()
        tab = self.owner.active_tab
        if anchor and tab and tab.state.commentary:
            section = self.reader.index.sections[anchor[0]]
            tab.state.commentary_positions[tab.state.commentary] = dict(
                reference=section.start, index=section.index, offset=anchor[1]
            )
            self.owner.schedule_save()

    def show_preface(self) -> None:
        """Open the actual current source preface when a readable section is available."""
        if self.reader and self.current_position is not None:
            from ..commentary_format import show_preface

            show_preface(
                self.owner,
                self.reader,
                self.owner.library.resource(self.reader.name),
                self.current_position,
            )

    def entry_controls(self) -> None:
        """Enable entry navigation/preface/immersion only for currently available content."""
        self.entry_actions["source-preface"].set_enabled(
            bool(self.reader and getattr(self, "_prefaces", {}).get(self.current_position))
        )
        self.immersive_button.set_sensitive(
            bool(self.reader and self.current_position is not None and self.entry_text.strip())
        )
        self.immersive_button.update_property(
            [Gtk.AccessibleProperty.LABEL],
            [tr("Read in immersive mode") + ": " + self.source.get_text()],
        )
        count = len(self.reader.index.sections) if self.reader else 0
        previous = (
            (self.current_position - 1)
            if self.current_position is not None
            else self._missing_near - 1
        )
        following = (
            (self.current_position + 1) if self.current_position is not None else self._missing_near
        )
        self.entry_actions["previous-entry"].set_enabled(0 <= previous < count)
        self.entry_actions["next-entry"].set_enabled(0 <= following < count)

    def step_entry(self, direction) -> None:
        """Select a real adjacent indexed entry and explicitly arm commentary-led following."""
        if self.tool != "commentaries":
            self.tools.set_visible_child_name("commentaries")
        if not self.reader:
            return
        position = (
            (self.current_position + direction)
            if self.current_position is not None
            else self._missing_near - (1 if direction < 0 else 0)
        )
        if not 0 <= position < len(self.reader.index.sections):
            return
        self.current_position = position
        self.passage.set_text(self.reader.index.label(position))
        self.update_indicator()
        if position not in self.loaded:
            section = self.reader.index.sections[position]
            if not section.introduction:
                self.ensure_chapter(section.start)
            else:
                self._chapter_context = None
                self.loaded = list(
                    range(max(0, position - 1), min(len(self.reader.index.sections), position + 3))
                )
                self.rebuild()
            self.current_position = position
        self.reveal(position, force=True)
        self.entry_controls()
        self.owner.reading_sync.explicit_commentary(position)

    def resume(self, position, anchor) -> None:
        """Restore a commentary immersion anchor while leaving the Bible passage unchanged."""
        if not self.reader:
            return
        self.current_position = position
        section = self.reader.index.sections[position]
        if not section.introduction:
            self.ensure_chapter(section.start)
        else:
            self._chapter_context = None
            self.loaded = list(
                range(max(0, position - 1), min(len(self.reader.index.sections), position + 3))
            )
        self.current_position = position
        from ..paged_sources import CommentaryPages

        source = CommentaryPages(
            self.reader, self.owner.library.resource(self.owner.active_tab.state.commentary)
        )
        doc = source.document(position, self.owner.preferences.value)
        self.rebuild((position, max(0, doc.locate(anchor) - doc.spans[0].body)))
        self.passage.set_text(self.reader.index.label(position))
        self.status.set_text(tr("Commentary resumed. The Bible passage is unchanged."))
        self.entry_controls()
        self.update_indicator()

    def cancel_choice(self, identifier=None) -> None:
        if self._choice_idle and (identifier is None or self._choice_name == identifier):
            GLib.source_remove(self._choice_idle)
            self._choice_idle = 0
            self._choice_name = None

    def selection_changed(self, *_: object) -> None:
        """Apply a native row choice after activation and recheck its reading tab.

        Idle callbacks validate the original tab/context before applying a source
        choice. Later choices cancel obsolete callbacks.
        """
        if self._syncing or self.owner.active_tab is None:
            return
        index = self.choices.get_selected()
        if index >= len(self.names):
            return
        tab = self.owner.active_tab
        name = self.names[index]
        self.cancel_choice()
        self._choice_name = name
        self.choice_popover.popdown()
        tab.state.commentary = name
        self.owner.schedule_save()

        def apply_choice() -> bool:
            self._choice_idle = 0
            self._choice_name = None
            if (
                not self.owner.closed
                and self.owner.active_tab is tab
                and tab in self.owner.tabs()
                and tab.state.commentary == name
            ):
                self.refresh()
                self.remember_choice(name)
            return False

        self._choice_idle = GLib.idle_add(apply_choice)

    def remember_choice(self, name) -> None:
        # Only a deliberate, successfully opened source establishes a default.
        # A missing entry is still a valid selected commentary.
        """Persist a deliberately opened commentary as default, including valid sources with a missing entry."""
        if (
            not name
            or not self.reader
            or self.reader.name != name
            or self.owner.active_tab.state.commentary != name
        ):
            return
        settings = self.owner.study_settings
        settings.last_commentary = name
        try:
            settings.save()
        except (OSError, ValueError) as error:
            self.owner.report_session_error(tr("Unable to save study preferences."), error)
