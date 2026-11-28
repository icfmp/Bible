"""One independent local reader, including its scroll position and translation."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, cast
from weakref import ReferenceType, ref

if TYPE_CHECKING:
    from .reading_sync import ReadingSync
    from ..library import Library
    from ..session import TabState
    from ..notes import NoteStore, Note
    from ..pagination import Anchor, Document
    from ..sword_provider import Chapter

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Adw as Adw, Pango as Pango, Gio, GLib as GLib

from ..providers import module_name as module_name
from ..i18n import N_, tr
from ..sword_provider import Reader
from ..book_names import display_name
from ..i18n import LANGUAGE
from .. import history
from ..preferences import ReadingPreferences
from .reading_style import WIDTHS as WIDTHS, SPACING as SPACING, apply_direction as apply_direction
from .reading_metrics import text_width, side_margin
from ..study.context_indicator import ContextTextView


type PositionAnchor = tuple[str, Anchor | int]
type StudyCoverage = tuple[str, str, str] | tuple[str, tuple[tuple[str, str], ...]]
type ProjectionKey = tuple[ReferenceType[Reader], str, bool, bool]


class ReadingTab(Gtk.Box):
    """Own one tab's source handles, canonical session position and native reading/comparison views."""

    # Assigned by binding/reveal; annotations preserve the existing hasattr guards.
    sync_coordinator: ReadingSync
    _comparison_tick: int
    _comparison_stamp: tuple[object, ...] | None
    _document: Document | None
    _comparison_document: Document | None
    _comparison_signature: tuple[object, ...] | None
    _comparison_layout_anchor: Anchor | None
    _layout_anchor: PositionAnchor | None

    def __init__(
        self,
        library: Library,
        state: TabState,
        changed: Callable[[ReadingTab], None],
        jump_to_reference: bool = False,
        notes_store: NoteStore | None = None,
        notes_requested: Callable[[], None] | None = None,
        preferences: ReadingPreferences | None = None,
        position_changed: Callable[[ReadingTab], None] | None = None,
    ) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=6, vexpand=True)
        self.library, self.state, self.changed = library, state, changed
        self.position_changed = position_changed or changed
        self.preferences = preferences or ReadingPreferences()
        self._travelling = False
        self._verse_ranges: dict[str, tuple[int, int]] = {}
        self._marker_ends: dict[str, int] = {}
        self.notes_store, self.notes_requested = notes_store, notes_requested
        from ..inline_markers import InlineMarkers

        self.inline_markers = InlineMarkers(self)
        self._notes_stamp: tuple[int, str, int] | None = None
        self._note_refs: dict[str, list[Note]] = {}
        self._study_coverage: StudyCoverage | None = None
        self.reader: Reader | None = None
        self.current: Chapter | None = None
        self._document = None
        self._comparison_document = None
        self._primary_projection: tuple[ProjectionKey, Document] | None = None
        self._restoring_scroll = True
        self._tick_id = 0
        self._scroll_frames = 0
        self._rollback_scroll: float | None = None
        self._verse_offsets: dict[str, int] = {}
        self._jump_reference: str | None = None
        self._appearance_anchor: PositionAnchor | None = None
        self.status = Gtk.Label(
            xalign=0, wrap=True, selectable=True, margin_start=12, margin_end=12
        )
        self.append(self.status)
        self.scroll = Gtk.ScrolledWindow(vexpand=True, hexpand=True)
        self.scroll.add_css_class("reading-scroll")
        from .scroll_motion import ScrollMotion

        self.scroll_motion = ScrollMotion(self.scroll)
        self.scroll.set_margin_top(0)
        self.text = ContextTextView(
            editable=False,
            cursor_visible=False,
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            left_margin=56,
            right_margin=56,
            top_margin=16,
            bottom_margin=24,
        )
        self.text.add_css_class("reading")
        setattr(self.text, "_marker_context", self.inline_markers)
        self.text.set_pixels_inside_wrap(5)
        self.text.set_pixels_below_lines(9)
        self._body_tag = self.text.get_buffer().create_tag(None)
        self._number_tag = self.text.get_buffer().create_tag("verse-number")
        self._verse_start_tag = self.text.get_buffer().create_tag("verse-start", allow_breaks=False)
        self._heading_tag = self.text.get_buffer().create_tag(
            None, weight=700, pixels_above_lines=16, pixels_below_lines=12
        )
        self._chapter_tag = self.text.get_buffer().create_tag(
            None,
            weight=700,
            justification=Gtk.Justification.CENTER,
            pixels_above_lines=20,
            pixels_below_lines=20,
        )
        self._selected_tag = self.text.get_buffer().create_tag(None, weight=700)
        self._annotated_tag = self.text.get_buffer().create_tag(None, underline=1)
        self.verse_click = Gtk.GestureClick(button=1)
        self.verse_click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        self.verse_click.connect("released", self.verse_clicked)
        self.text.add_controller(self.verse_click)
        self._target_mark = self.text.get_buffer().create_mark(
            None, self.text.get_buffer().get_start_iter(), True
        )
        self.clamp = None  # Keep GtkTextView directly scrollable; centre using dynamic margins.
        self.scroll.set_child(self.text)
        self.reading_overlay = Gtk.Overlay(vexpand=True, hexpand=True)
        self.reading_overlay.set_child(self.scroll)
        self.previous = self.chapter_button(
            "go-previous-symbolic", N_("Previous chapter"), "win.previous-chapter", Gtk.Align.START
        )
        self.following = self.chapter_button(
            "go-next-symbolic", N_("Next chapter"), "win.next-chapter", Gtk.Align.END
        )
        self.reading_layout = Gtk.Box(spacing=16, vexpand=True, homogeneous=True)
        self.primary_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL, spacing=8, vexpand=True, hexpand=True
        )
        self.primary_controls = Gtk.Box(
            spacing=6, margin_top=8, margin_start=12, margin_end=12, visible=False
        )
        self.primary_box.append(self.primary_controls)
        self.primary_box.append(self.reading_overlay)
        self.reading_layout.append(self.primary_box)
        self.comparison_box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=8,
            visible=False,
            vexpand=True,
            hexpand=True,
        )
        self.comparison_controls = Gtk.Box(spacing=6, margin_top=8, margin_start=12, margin_end=12)
        self.comparison_box.append(self.comparison_controls)
        self.comparison_status = Gtk.Label(wrap=True, margin_start=12, margin_end=12, visible=False)
        self.comparison_box.append(self.comparison_status)
        self.comparison_text = ContextTextView(
            editable=False,
            cursor_visible=False,
            wrap_mode=Gtk.WrapMode.WORD_CHAR,
            left_margin=24,
            right_margin=24,
            top_margin=16,
            bottom_margin=24,
            pixels_inside_wrap=5,
            pixels_below_lines=9,
        )
        self.comparison_scroll = Gtk.ScrolledWindow(
            vexpand=True, hexpand=True, min_content_height=140
        )
        self.comparison_scroll.add_css_class("reading-scroll")
        setattr(self.comparison_text, "_marker_context", self.inline_markers)
        self._active_source_side = "primary"
        for view, side in ((self.text, "primary"), (self.comparison_text, "comparison")):
            focus = Gtk.EventControllerFocus()
            focus.connect("enter", lambda *_, s=side: setattr(self, "_active_source_side", s))
            view.add_controller(focus)
        self.comparison_scroll.set_child(self.comparison_text)
        self.comparison_overlay = Gtk.Overlay(vexpand=True, hexpand=True)
        self.comparison_scroll.set_margin_top(0)
        self.comparison_overlay.set_child(self.comparison_scroll)
        self.selector_size_group = Gtk.SizeGroup(mode=Gtk.SizeGroupMode.VERTICAL)
        self.selector_size_group.add_widget(self.primary_controls)
        self.selector_size_group.add_widget(self.comparison_controls)
        self.comparison_box.append(self.comparison_overlay)
        self.reading_layout.append(self.comparison_box)
        self.comparison_horizontal = Gtk.ScrolledWindow(
            vexpand=True,
            hexpand=True,
            hscrollbar_policy=Gtk.PolicyType.NEVER,
            vscrollbar_policy=Gtk.PolicyType.NEVER,
        )
        self.comparison_horizontal.set_child(self.reading_layout)
        self.append(self.comparison_horizontal)
        from .comparison_rows import ComparisonRows

        self.comparison_rows = ComparisonRows(self)
        self._comparison_reader: Reader | None = None
        self._comparison_name: str | None = None
        self._adapt_id = 0
        self._adapt_frames = 0
        self.connect("map", self.queue_adapt)
        self.connect("unmap", self.cancel_adapt)
        for scroll in (self.scroll, self.comparison_scroll):
            scroll.get_hadjustment().connect("changed", self.queue_adapt)
            scroll.connect("notify::vadjustment", self.watch_layout_adjustment)
            self.watch_layout_adjustment(scroll)
        context = Gio.Menu()
        context.append(tr("Add a passage note"), "win.note")
        context.append(tr("Original text"), "win.study-word")
        context.append(tr("Copy verses without numbers"), "win.copy-passage")
        context.append(tr("Copy verses with reference"), "win.copy-with-reference")
        context.append(tr("Copy reference"), "win.copy-reference")
        for color, label in [
            ("yellow", N_("Yellow")),
            ("green", N_("Green")),
            ("blue", N_("Blue")),
        ]:
            context.append(tr("Highlight") + ": " + tr(label), "win.highlight-" + color)
        context.append(tr("Remove highlight"), "win.highlight-remove")
        self.text.set_extra_menu(context)
        self.comparison_text.set_extra_menu(context)
        self.scroll.get_vadjustment().connect("value-changed", self.scroll_changed)
        self.connect("map", self.on_map)
        self.load_resource(jump_to_reference)
        history.seed(self.state)

    def chapter_button(self, icon: str, label: str, action: str, align: Gtk.Align) -> Gtk.Button:
        """Create an accessible native chapter action overlay without changing passage content."""
        button = Gtk.Button(
            icon_name=icon,
            tooltip_text=tr(label),
            action_name=action,
            halign=align,
            valign=Gtk.Align.CENTER,
            margin_start=6,
            margin_end=6,
        )
        button.add_css_class("circular")
        button.add_css_class("osd")
        button.add_css_class("chapter-navigation")
        button.update_property([Gtk.AccessibleProperty.LABEL], [tr(label)])
        self.reading_overlay.add_overlay(button)
        return button

    def passage_title(self, chapter_only: bool = False) -> str:
        """Build a localized passage label, retaining a safe unavailable-resource fallback."""
        if self.reader:
            try:
                key = self.reader.key(self.state.reference)
                name = display_name(key.getOSISBookName(), key.getBookName(), LANGUAGE)
                return f"{name} {key.getChapter()}" + ("" if chapter_only else f":{key.getVerse()}")
            except ValueError:
                pass
        if chapter_only and self.state.resource:
            import re

            match = re.fullmatch(
                r"([1-5]?[A-Za-z][A-Za-z0-9]*)\.(\d+)(?:\.\d+)?", self.state.reference
            )
            if match:
                return display_name(match[1], match[1], LANGUAGE) + " " + match[2]
            return tr("Choose a passage")
        return self.state.reference if self.state.resource else tr("Choose a passage")

    def title(self) -> str:
        """Label the tab from its current passage and installed source abbreviations."""
        if not self.state.resource:
            return tr("New tab")
        passage = self.passage_title(chapter_only=True)

        def label(identifier: str) -> str:
            try:
                return self.library.resource(identifier).short_label
            except (ValueError, OSError):
                return tr("Translation not installed")

        primary = label(self.state.resource)
        secondary = label(self.state.comparison) if self.state.comparison else None
        return f"{passage} · {primary} | {secondary}" if secondary else f"{passage} · {primary}"

    def navigate(self, resource: str, reference: str) -> bool:
        """Open an available target while retaining the prior reader until rendering succeeds."""
        try:
            reader = (
                self.reader
                if resource == self.state.resource and self.reader
                else Reader(self.library.root / resource, resource)
            )
            return self.open_reference(reader, resource, reference, restore=False)
        except Exception as error:
            self.status.set_text(f"{tr('Unable to read this passage.')} {error}")
            self.status.set_visible(True)
            return False

    def load_resource(self, jump_to_reference: bool = False) -> None:
        """Reopen a saved source, reporting a missing source or an explicit first-passage fallback."""
        self._jump_reference = None
        self._rollback_scroll = None
        self.reader = None
        self.current = None
        self._primary_projection = None
        self.clear_display()
        if not self.state.resource:
            self.status.set_text(
                tr("Choose or download a Bible. Downloaded texts are available offline.")
                if not self.library.installed("bible")
                else tr("Choose a translation")
            )
        elif self.state.resource not in self.library.installed("bible"):
            self.status.set_text(
                tr(
                    "This translation is no longer installed. Download it again or choose another translation."
                )
            )
        else:
            try:
                self.reader = Reader(self.library.root / self.state.resource, self.state.resource)
                available = self.reader.has_reference(self.state.reference)
                reference = self.state.reference if available else self.reader.first_reference()
                if not available:
                    self.state.scroll = 0.0
                self.show_reference(reference, restore=not jump_to_reference)
                if not available:
                    self.status.set_text(
                        tr("This passage is unavailable. Opened the first available passage.")
                    )
                    self.status.set_visible(True)
            except Exception as error:
                self.status.set_text(f"{tr('Unable to read this passage.')} {error}")
                self.status.set_visible(True)
        if self.reader is None:
            self.status.set_visible(True)

    def show_reference(self, reference: str | None, restore: bool = False) -> bool | None:
        """Open a passage in the current source, retaining the saved position on restore."""
        if not self.reader or not self.state.resource or not reference:
            return None
        return self.open_reference(self.reader, self.state.resource, reference, restore=restore)

    def open_reference(
        self, reader: Reader, resource: str, reference: str, *, restore: bool
    ) -> bool:
        """Render first; publish the reader, current chapter, history and scroll intent together."""
        try:
            if not reader.has_reference(reference):
                raise ValueError(tr("This passage is not available in this translation."))
            chapter = reader.chapter(reference)
            canonical = reader.key(reference).getOSISRef()
            if not self.replace_display(chapter, reader):
                return False
        except Exception as error:
            self.report_render_error(error)
            return False
        self.scroll_motion.cancel()
        self._rollback_scroll = None
        if not restore and not self._travelling and hasattr(self, "sync_coordinator"):
            self.sync_coordinator.explicit_bible()
        self._appearance_anchor = None
        self._layout_anchor = None
        if not restore and not self._travelling:
            history.visit(self.state, resource, canonical)
        self.reader, self.state.resource, self.current = reader, resource, chapter
        self.state.reference = canonical
        self._jump_reference = canonical if not restore else None
        if not restore:
            self.state.scroll = 0.0
        self.finish_chapter_render()
        self._notes_stamp = None
        self.highlight_selection()
        self.status.set_text(tr("Ready"))
        self.status.set_visible(False)
        self.schedule_scroll_restore()
        self.changed(self)
        return True

    def replace_display(self, chapter: Chapter, reader: Reader) -> bool:
        """Retain the exact prior display projection and GTK position until a render returns."""
        from .bible_render import display_document

        document = self._document
        buffer = self.text.get_buffer()
        insert, bound = (
            buffer.get_iter_at_mark(mark).get_offset()
            for mark in (buffer.get_insert(), buffer.get_selection_bound())
        )
        position = self.scroll.get_vadjustment().get_value()
        root = self.get_root()
        focus = root.get_focus() if root else None
        buttons = getattr(self.text, "_inline_buttons", ())
        marker = buttons.index(focus) if focus in buttons else None
        self._restoring_scroll = True
        try:
            self.render_chapter(chapter, reader=reader)
        except Exception as error:
            try:
                if document and self.reader:
                    self._document, self._verse_offsets, self._verse_ranges, self._marker_ends = (
                        display_document(self.text, self.reader, self.preferences, document)
                    )
                    self.comparison_rows.restore_primary_tags()
                    self.update_highlights()
                    self.highlight_selection()
                    buffer.select_range(
                        buffer.get_iter_at_offset(insert), buffer.get_iter_at_offset(bound)
                    )
                    if marker is not None:
                        getattr(self.text, "_inline_buttons")[marker].grab_focus()
                    elif focus and focus.get_root() == root:
                        focus.grab_focus()
                    if not self._tick_id:
                        self._rollback_scroll = position
                    self.schedule_scroll_restore()
                else:
                    self.clear_display()
                    self._restoring_scroll = bool(self._tick_id)
            except Exception as recovery_error:
                self.clear_display()
                self._restoring_scroll = bool(self._tick_id)
                self.report_render_error(recovery_error)
                return False
            self.report_render_error(error)
            return False
        return True

    def clear_display(self) -> None:
        """Clear the buffer and offsets together when no usable projection can be restored."""
        from .bible_render import clear_view

        clear_view(self.text)
        self._document = None
        self._verse_offsets, self._verse_ranges, self._marker_ends = {}, {}, {}

    def report_render_error(self, error: Exception) -> None:
        """Show a failed passage operation without changing its durable position."""
        self.status.set_text(f"{tr('Unable to read this passage.')} {error}")
        self.status.set_visible(True)

    def watch_layout_adjustment(self, scroll: Gtk.ScrolledWindow, *_events: object) -> None:
        # Comparison mode swaps between a shared and an independent adjustment.
        """Reconnect geometry observation when comparison switches shared/independent adjustments."""
        previous = getattr(scroll, "_layout_adjustment", None)
        if previous:
            adjustment, handlers = previous
            for handler in handlers:
                adjustment.disconnect(handler)
        adjustment = scroll.get_vadjustment()
        handlers = [adjustment.connect("changed", self.queue_adapt)]
        if scroll is self.comparison_scroll:
            handlers.append(
                adjustment.connect("value-changed", lambda *_: self.queue_adapt(frames=1))
            )
        setattr(scroll, "_layout_adjustment", (adjustment, handlers))

    def queue_adapt(self, *_events: object, frames: int = 8) -> None:
        if not self.get_mapped():
            return
        self._adapt_frames = max(self._adapt_frames, frames)
        if not self._adapt_id:
            self._adapt_id = self.add_tick_callback(self._settle_layout)

    def cancel_adapt(self, *_events: object) -> None:
        if self._adapt_id:
            self.remove_tick_callback(self._adapt_id)
        self._adapt_id = 0
        self._adapt_frames = 0

    def _settle_layout(self, *_events: object) -> bool:
        self._adapt_frames -= 1
        self.adapt_comparison()
        rows_pending = (
            getattr(self, "_shared_comparison", False) and self.comparison_rows.settling > 0
        )
        if self._adapt_frames > 0 or rows_pending:
            return True
        self._adapt_id = 0
        return False

    def adapt_comparison(self, *_events: object) -> bool:
        """Adapt reader geometry and preserve canonical anchors through comparison reflow."""
        geometry = (
            self.scroll.get_width(),
            self.scroll.get_height(),
            self.preferences.column_width,
            self.preferences.text_width_px,
            self.preferences.side_margin_px,
        )
        changed = geometry != getattr(self, "_reading_geometry", geometry)
        if changed and not self._restoring_scroll and getattr(self, "_layout_anchor", None):
            self._appearance_anchor = self._layout_anchor
            self._jump_reference = None
            self.schedule_scroll_restore()
        self._reading_geometry = geometry
        orientation = (
            Gtk.Orientation.HORIZONTAL
            if self.state.comparison or self.get_width() >= 760
            else Gtk.Orientation.VERTICAL
        )
        if self.reading_layout.get_orientation() != orientation:
            self.reading_layout.set_orientation(orientation)
        for view, scroll, minimum in [
            (self.text, self.scroll, 66),
            (self.comparison_text, self.comparison_scroll, 66),
        ]:
            margin = max(
                side_margin(self.preferences, minimum),
                (scroll.get_width() - text_width(self.preferences)) // 2,
            )
            margin = min(margin, max(0, (scroll.get_width() - 80) // 2))
            if view.get_left_margin() != margin:
                view.set_left_margin(margin)
                view.set_right_margin(margin)
        if self.scroll.get_height() > 0:
            from .navigation_overlay import position

            for button in (self.previous, self.following):
                position(
                    button,
                    self.text.get_left_margin(),
                    self.scroll.get_width() - self.text.get_right_margin(),
                    self.scroll.get_margin_top(),
                    self.scroll.get_height(),
                    self.reading_overlay.get_width(),
                )
        self.comparison_rows.layout()
        comparison_geometry = (
            self.comparison_scroll.get_width(),
            self.comparison_scroll.get_height(),
            self.preferences.column_width,
            self.preferences.text_width_px,
            self.preferences.side_margin_px,
        )
        saved_anchor: Anchor | None = getattr(self, "_comparison_layout_anchor", None)
        if (
            not getattr(self, "_shared_comparison", False)
            and comparison_geometry != getattr(self, "_comparison_geometry", comparison_geometry)
            and saved_anchor
        ):
            anchor = saved_anchor
            self.reveal_comparison(anchor.reference, anchor=anchor, settle=True)
        self._comparison_geometry = comparison_geometry
        if (
            self.comparison_text.get_mapped()
            and not getattr(self, "_comparison_positioning", False)
            and getattr(self, "_comparison_document", None)
        ):
            rect = self.comparison_text.get_visible_rect()
            _, iterator = self.comparison_text.get_iter_at_location(rect.x, rect.y)
            self._comparison_layout_anchor = cast("Document", self._comparison_document).anchor(
                iterator.get_offset()
            )
        if self.text.get_mapped() and not self._restoring_scroll:
            rect = self.text.get_visible_rect()
            _, iterator = self.text.get_iter_at_location(rect.x, rect.y)
            self._layout_anchor = self.position_anchor(iterator.get_offset())
        return True

    def refresh_comparison(self) -> None:
        """Reuse or rebuild the secondary chapter with verified alignment and source-aware anchors.

        When exact correspondence is unavailable, keep an explicit independent
        reading position instead of claiming verse equivalence. Shared-row layout
        failure alone does not disable an otherwise valid reference mapping.
        """
        name = self.state.comparison
        stamp = (
            name,
            self.state.resource,
            self.reader.versification if self.reader else None,
            self.state.reference,
            tuple(vars(self.preferences).items()),
        )
        if stamp == getattr(self, "_comparison_stamp", None):
            return
        previous_comparison = (getattr(self, "_comparison_stamp", None) or (None,))[0]
        self._comparison_stamp = stamp
        if (
            bool(name) != self.comparison_box.get_visible()
            and self.text.get_mapped()
            and not self._restoring_scroll
        ):
            rect = self.text.get_visible_rect()
            _, iterator = self.text.get_iter_at_location(rect.x, rect.y)
            self._appearance_anchor = self.position_anchor(iterator.get_offset())
            self._jump_reference = None
            self.schedule_scroll_restore()
        self.comparison_box.set_visible(bool(name))
        self.primary_controls.set_visible(bool(name))
        self.comparison_horizontal.set_policy(
            Gtk.PolicyType.AUTOMATIC if name else Gtk.PolicyType.NEVER, Gtk.PolicyType.NEVER
        )
        self.reading_layout.set_size_request(760 if name else -1, -1)
        if not name:
            self.comparison_reference = None
            self.comparison_end_reference = None
            self.comparison_rows.leave()
            return
        self.comparison_status.set_text("")
        self.comparison_status.set_visible(False)
        self._comparison_layout_error = None
        try:
            if name not in self.library.installed("bible"):
                raise ValueError(tr("Comparison translation unavailable."))
            _resource = self.library.resource(name)
            if self._comparison_name != name:
                self._comparison_reader = Reader(self.library.root / name, name)
                self._comparison_name = name
            # Matching cached names retain a reader; failure clears both fields.
            reader = cast("Reader", self._comparison_reader)
            if not self.reader:
                raise ValueError(tr("Open a Bible passage to read its commentary."))
            from ..reference_resolution import resolve_readers, available_chapter

            alignment_error = None
            reference: str | None
            try:
                resolved = resolve_readers(
                    self.state.reference, self.reader, reader, require_entry=False
                )
                reference, end = resolved.start, resolved.end
            except ValueError as error:
                # An explicit comparison opening may open an available printed
                # chapter without asserting cross-edition verse equivalence.
                # Retained independent positions stay qualified by resource.
                alignment_error = error
                same_resource = (
                    previous_comparison == name
                    and (getattr(self, "_comparison_signature", None) or (None,))[0] == name
                )
                reference = self.comparison_visible_reference() if same_resource else None
                saved = self.state.comparison_position
                if not reference and saved.get("resource") == name:
                    try:
                        if reader.has_reference(saved["reference"]):
                            reference = saved["reference"]
                    except ValueError:
                        pass
                reference = reference or available_chapter(self.state.reference, reader)
                if not reference:
                    raise ValueError(tr("This chapter is not available in this translation."))
                end = reference
            chapter = reader.chapter(reference)
            self.comparison_reference = reference
            self.comparison_end_reference = end
            self.set_comparison_alignment(alignment_error)
            signature = (name, chapter.reference, tuple(vars(self.preferences).items()))
            previous_signature = getattr(self, "_comparison_signature", None)
            was_shared = getattr(self, "_shared_comparison", False)
            rebuild = signature != previous_signature
            anchor = None
            old = self._comparison_document
            if rebuild and old and (previous_signature or (None,))[0] == name:
                rect = self.comparison_text.get_visible_rect()
                _, iterator = self.comparison_text.get_iter_at_location(rect.x, rect.y)
                if old.key == chapter.reference:
                    anchor = old.anchor(iterator.get_offset())
            shared = False
            if alignment_error is None:
                try:
                    self.comparison_rows.build(chapter)
                    shared = True
                except ValueError as error:
                    self._comparison_layout_error = error
                    # A local row-layout gap does not disable mapped following.
                    self.set_comparison_alignment(None)
            if not shared and (rebuild or was_shared):
                from .bible_render import render

                buffer = self.comparison_text.get_buffer()
                selected = (
                    [old.anchor(i.get_offset()) for i in buffer.get_selection_bounds()]
                    if old and old.key == chapter.reference
                    else []
                )
                (
                    self._comparison_document,
                    self._comparison_offsets,
                    self._comparison_ranges,
                    self._comparison_markers,
                ) = render(self.comparison_text, reader, chapter, self.preferences)
                if selected:
                    buffer.select_range(
                        *(
                            buffer.get_iter_at_offset(self._comparison_document.locate(a))
                            for a in selected
                        )
                    )
            if not shared:
                # Leaving shared rows repaints both panes. Replace the secondary
                # offsets first so the new reader never sees the previous canon.
                self.comparison_rows.leave()
                if rebuild and not was_shared:
                    self.update_highlights()
            self._comparison_signature = signature
            sync = getattr(self, "comparison_sync", None)
            if not (sync and sync.running and sync.driver == "comparison"):
                self.reveal_comparison(
                    reference, anchor=anchor, settle=rebuild or shared != was_shared
                )
            self.remember_comparison(reference)
        except Exception as error:
            self.comparison_rows.leave()
            self.comparison_text.get_buffer().set_text("")
            self._comparison_reader = None
            self._comparison_name = None
            self._comparison_signature = None
            self._comparison_offsets = {}
            self.comparison_reference = None
            self.comparison_end_reference = None
            self._comparison_document = None
            self._comparison_ranges = {}
            self._comparison_markers = {}
            self.comparison_status.set_text(str(error))
            self.comparison_status.set_visible(True)

    def set_comparison_alignment(self, error: Exception | None) -> None:
        """Expose an explicit independent-reading state when reference following is unverified."""
        self._comparison_aligned = error is None
        self.comparison_status.set_visible(error is not None)
        self.comparison_status.set_text(
            tr("Automatic following unavailable. Reading independently.")
            if error is not None
            else ""
        )
        self.comparison_status.set_tooltip_text(str(error) if error is not None else None)

    def remember_comparison(self, reference: str | None) -> bool:
        if not reference or not self.state.comparison:
            return False
        value = dict(resource=self.state.comparison, reference=reference)
        if value == self.state.comparison_position:
            return False
        self.state.comparison_position = value
        return True

    def comparison_visible_reference(self) -> str | None:
        """Return the secondary source reference nearest the viewport, respecting actual fragments."""
        offsets: dict[str, int] = getattr(self, "_comparison_offsets", {})
        if not offsets:
            return None
        rect = self.comparison_text.get_visible_rect()
        buffer = self.comparison_text.get_buffer()
        entries: list[tuple[str, int]] = [
            (ref, start)
            for ref, start, end in getattr(self.comparison_text, "_verse_fragments", ())
        ] or list(offsets.items())
        starts = [
            (ref, self.comparison_text.get_iter_location(buffer.get_iter_at_offset(offset)).y)
            for ref, offset in entries
        ]
        visible = [ref for ref, y in starts if rect.y <= y < rect.y + rect.height]
        if visible:
            return visible[0]
        preceding = [ref for ref, y in starts if y <= rect.y]
        return preceding[-1] if preceding else starts[0][0]

    def reveal_comparison(
        self, reference: str, anchor: Anchor | None = None, settle: bool = False
    ) -> None:
        """Position an independent secondary view through cancellable bounded layout frames."""
        if getattr(self, "_shared_comparison", False):
            return
        offsets: dict[str, int] = getattr(self, "_comparison_offsets", {})
        if reference not in offsets:
            return
        if getattr(self, "_comparison_tick", 0):
            self.comparison_text.remove_tick_callback(self._comparison_tick)
        document = cast("Document", self._comparison_document)
        frames = [0]
        self._comparison_positioning = True

        def reveal(*_events: object) -> bool:
            frames[0] += 1
            if not self.get_mapped() or self._comparison_document is not document:
                self._comparison_tick = 0
                self._comparison_positioning = False
                return False
            if settle and frames[0] < 3:
                return True
            view = self.comparison_text
            buffer = view.get_buffer()
            offset = document.locate(anchor) if anchor else offsets[reference]
            target = view.get_iter_location(buffer.get_iter_at_offset(offset))
            rect = view.get_visible_rect()
            adjustment = self.comparison_scroll.get_vadjustment()
            view.set_bottom_margin(max(24, self.comparison_scroll.get_height()))
            adjustment.set_value(adjustment.get_value() + target.y - rect.y)
            if settle and frames[0] < 6:
                return True
            self._comparison_tick = 0
            self._comparison_positioning = False
            return False

        self._comparison_tick = self.comparison_text.add_tick_callback(reveal)

    def render_chapter(self, chapter: Chapter, *, reader: Reader | None = None) -> None:
        """Apply a primary projection, allowing navigation to stage a different source."""
        from .bible_render import render

        source = reader or cast("Reader", self.reader)
        document = self.primary_document(source, chapter.reference)
        self._document, self._verse_offsets, self._verse_ranges, self._marker_ends = render(
            self.text, source, chapter, self.preferences, document
        )
        self.update_highlights(reader=reader)
        if reader is None:
            self.finish_chapter_render()

    def primary_document(self, reader: Reader, reference: str) -> Document:
        """Share the current chapter's undecorated projection between ordinary and parallel views."""
        from ..paged_sources import BiblePages

        # BiblePages uses these two preferences for the actual projected text.
        # Layout and palette stay on the view. A weak key cannot hold an old
        # SWORD module lease open during replacement or removal.
        key = (
            ref(reader),
            reference,
            self.preferences.chapter_numbers,
            self.preferences.verse_numbers,
        )
        cached = self._primary_projection
        if cached and cached[0] == key:
            return cached[1]
        document = cast("Document", BiblePages(reader, None).document(reference, self.preferences))
        self._primary_projection = key, document
        return document

    def finish_chapter_render(self) -> None:
        """Invalidate dependent comparison rows for the committed source."""
        self.comparison_rows.signature = None
        self._comparison_stamp = None

    def update_highlights(
        self, high: bool | None = None, palette: str | None = None, *, reader: Reader | None = None
    ) -> None:
        """Paint saved marks onto verified primary/secondary display spans without changing stored anchors."""
        store = getattr(self, "_highlight_store", None)
        reader = reader or self.reader
        if store is None or not reader:
            return
        if high is not None:
            self._highlight_high = high
        if palette is not None:
            self._highlight_palette = palette
        from ..annotations_ui.highlight_ui import paint
        from ..passage_annotations import PassageAnnotations

        annotations = getattr(self.inline_markers, "annotations", None)
        if annotations is None:
            self.inline_markers.annotations = annotations = PassageAnnotations(self.library)
        options = (
            self.preferences.show_highlights,
            getattr(self, "_highlight_high", False),
            getattr(self, "_highlight_palette", "white"),
        )
        paint(
            self.text,
            store,
            reader.versification,
            getattr(
                self.text,
                "_verse_fragments",
                [(ref, *bounds) for ref, bounds in self._verse_ranges.items()],
            ),
            *options,
            reader=reader,
            annotations=annotations,
        )
        if self._comparison_reader and self.state.comparison:
            paint(
                self.comparison_text,
                store,
                self._comparison_reader.versification,
                getattr(
                    self.comparison_text,
                    "_verse_fragments",
                    [
                        (ref, *bounds)
                        for ref, bounds in getattr(self, "_comparison_ranges", {}).items()
                    ],
                ),
                *options,
                reader=self._comparison_reader,
                annotations=annotations,
            )
        self.refresh_study_indicator(reader=reader)

    def position_anchor(self, offset: int) -> PositionAnchor | None:
        """Convert a display position into a source-unit or legacy verse-body anchor."""
        document = getattr(self, "_document", None)
        if document and getattr(self.current, "units", ()):
            anchor = document.anchor(offset)
            return anchor.reference, anchor
        candidates = [
            (ref, start, end) for ref, (start, end) in self._verse_ranges.items() if start <= offset
        ]
        if not candidates:
            return None
        ref, start, end = candidates[-1]
        return ref, max(0, offset - self._marker_ends[ref])

    def anchor_offset(self, anchor: PositionAnchor) -> int:
        ref, relative = anchor
        from ..pagination import Anchor

        if isinstance(relative, Anchor):
            # Source-unit anchors belong to the currently rendered document.
            return cast("Document", self._document).locate(relative)
        return min(self._verse_ranges[ref][1], self._marker_ends[ref] + relative)

    def apply_appearance(self) -> None:
        """Reflow current content while restoring source-qualified selection and viewport anchors."""
        if self.current:
            buffer = self.text.get_buffer()
            selection = buffer.get_selection_bounds()
            selected = [self.position_anchor(i.get_offset()) for i in selection]
            visible = self.text.get_visible_rect()
            _, iterator = self.text.get_iter_at_location(visible.x, visible.y)
            anchor = self._appearance_anchor or (
                self.position_anchor(iterator.get_offset())
                if self.get_mapped() and not self._restoring_scroll
                else None
            )
            pending_jump = self._jump_reference
            self.render_chapter(self.current)
            if selected and all(selected):
                buffer.select_range(
                    *(
                        buffer.get_iter_at_offset(self.anchor_offset(cast("PositionAnchor", a)))
                        for a in selected
                    )
                )
            self._notes_stamp = None
            self.highlight_selection()
            self.update_notes(force=True)
            self._appearance_anchor = anchor
            self._jump_reference = None if anchor else pending_jump
            self.schedule_scroll_restore()

    def travel(self, index: int) -> bool:
        """Visit retained history only when its source is installed, preserving missing-resource entries."""
        if not 0 <= index < len(self.state.history):
            return False
        entry = self.state.history[index]
        if entry["resource"] not in self.library.installed("bible"):
            self.status.set_text(tr("History resource unavailable. The passage has been kept."))
            self.status.set_visible(True)
            return False
        previous_index, previous_scroll = self.state.history_index, self.state.scroll
        self._travelling = True
        try:
            if not self.navigate(entry["resource"], entry["reference"]):
                return False
            if 0 <= previous_index < len(self.state.history):
                self.state.history[previous_index]["scroll"] = previous_scroll
            self.state.history_index = index
            self.state.scroll = entry.get("scroll", 0.0)
            self._jump_reference = None
            self.schedule_scroll_restore()
            self.changed(self)
            return True
        finally:
            self._travelling = False

    def highlight_selection(self) -> None:
        """Style the selected verse number and update the accessible passage label."""
        buffer = self.text.get_buffer()
        buffer.remove_tag(self._selected_tag, buffer.get_start_iter(), buffer.get_end_iter())
        if self.state.reference in self._verse_offsets:
            start = self._verse_offsets[self.state.reference]
            buffer.apply_tag(
                self._selected_tag,
                buffer.get_iter_at_offset(start),
                buffer.get_iter_at_offset(
                    start
                    + len(
                        getattr(self.text, "_verse_labels", {}).get(
                            self.state.reference, self.state.reference.rsplit(".", 1)[-1]
                        )
                    )
                ),
            )
        self.text.update_property([Gtk.AccessibleProperty.LABEL], [self.passage_title()])

    def select_verse(self, reference: str) -> bool:
        """Select an existing rendered address and notify dependants without rebuilding the chapter."""
        if hasattr(self, "sync_coordinator") and not self.sync_coordinator.running:
            self.sync_coordinator.explicit_bible()
        if reference not in self._verse_offsets:
            return False
        self.state.reference = reference
        self.highlight_selection()
        self.changed(self)
        return True

    def verse_clicked(self, gesture: object, count: object, x: float, y: float) -> None:
        """Resolve a real clicked fragment while leaving inline markers and text selections to their own actions."""
        widget = self.text.pick(x, y, Gtk.PickFlags.DEFAULT)
        while widget and widget is not self.text:
            if widget.has_css_class("inline-marker"):
                return
            widget = widget.get_parent()
        if self.text.get_buffer().get_has_selection():
            return
        bx, by = self.text.window_to_buffer_coords(Gtk.TextWindowType.WIDGET, int(x), int(y))
        found, iterator = self.text.get_iter_at_location(bx, by)
        if found:
            candidates = [
                ref
                for ref, start, end in getattr(
                    self.text,
                    "_verse_fragments",
                    [(ref, *bounds) for ref, bounds in self._verse_ranges.items()],
                )
                if start <= iterator.get_offset() < end
            ]
            if candidates:
                reference = candidates[-1]
                self.select_verse(reference)
                if (
                    reference in self._note_refs
                    and self.notes_requested
                    and iterator.get_offset()
                    < self._verse_offsets[reference]
                    + len(
                        getattr(self.text, "_verse_labels", {}).get(
                            reference, reference.rsplit(".", 1)[-1]
                        )
                    )
                ):
                    self.notes_requested()

    def selected_passage(self) -> tuple[str, str]:
        """Return canonical selected endpoints, preserving source-unit membership and linked-entry identity."""
        selection = self.text.get_buffer().get_selection_bounds()
        if selection:
            start, end = (iterator.get_offset() for iterator in selection)
            document = getattr(self, "_document", None)
            selected = (
                list(
                    dict.fromkeys(
                        ref
                        for span in document.spans
                        if span.start < end and span.end > start
                        for ref in span.members
                    )
                )
                if document
                else []
            )
            if selected and self.reader and getattr(self.reader, "addresses", None):
                selected.sort(key=self.reader.reference_sort_key)
            if selected:
                return selected[0], selected[-1]
        if getattr(self.current, "units", ()):
            # A logical verse can share its first fragment with another verse
            # without sharing the remainder. An explicit text selection above
            # covers the selected members; a verse action keeps its own ID.
            return self.state.reference, self.state.reference
        document = getattr(self, "_document", None)
        span = (
            next((s for s in document.spans if self.state.reference in s.members), None)
            if document
            else None
        )
        return (
            (span.members[0], span.members[-1])
            if span
            else (self.state.reference, self.state.reference)
        )

    def update_notes(self, force: bool = False) -> None:
        """Refresh generation-dependent note projections without rewriting persisted note references."""
        generation = self.notes_store.generation if self.notes_store else -1
        if generation != getattr(self, "_inline_note_generation", generation):
            self._inline_note_generation = generation
            self.apply_appearance()
            self.refresh_comparison()
        self._inline_note_generation = generation
        stamp = (
            id(self.reader),
            self.state.reference,
            self.notes_store.generation if self.notes_store else -1,
        )
        if not force and stamp == self._notes_stamp:
            return
        self._notes_stamp = stamp
        buffer = self.text.get_buffer()
        buffer.remove_tag(self._annotated_tag, buffer.get_start_iter(), buffer.get_end_iter())
        self._note_refs = {}
        if self.reader and self._verse_offsets and self.notes_store:
            from ..passage_annotations import PassageAnnotations

            annotations = getattr(self.inline_markers, "annotations", None)
            if annotations is None:
                self.inline_markers.annotations = annotations = PassageAnnotations(self.library)
            self._note_refs = annotations.note_map(
                self.reader, self._verse_offsets, self.notes_store
            )

    def visible_reference(self) -> str | None:
        """Find the top visible source fragment without shaping every offscreen verse on scroll."""
        if not self._verse_offsets:
            return None
        rect = self.text.get_visible_rect()
        _, top = self.text.get_iter_at_location(rect.x, rect.y)
        if not self.text.starts_display_line(top):
            self.text.backward_display_line_start(top)
        # Resolve only starts at the viewport, without forcing GTK to shape
        # every offscreen verse on each synchronization event. Display-line
        # starts keep logical order for RTL and mixed-direction text as well.
        from bisect import bisect_left

        entries: list[tuple[str, int]] = [
            (ref, start) for ref, start, end in getattr(self.text, "_verse_fragments", ())
        ] or list(self._verse_offsets.items())
        index = bisect_left([offset for _, offset in entries], top.get_offset())
        buffer = self.text.get_buffer()
        while index < len(entries):
            reference, offset = entries[index]
            y = self.text.get_iter_location(buffer.get_iter_at_offset(offset)).y
            if y >= rect.y:
                if y < rect.y + rect.height:
                    return reference
                break
            index += 1
        return entries[max(0, index - 1)][0]

    def reveal_reference(self, reference: str) -> None:
        """Reveal an actual rendered/source reference, cancelling obsolete motion when its context changes."""
        same_document = reference in self._verse_offsets
        if reference not in self._verse_offsets:
            self._travelling = True
            try:
                self.show_reference(reference)
            finally:
                self._travelling = False
        else:
            self.select_verse(reference)
        offset = self._verse_offsets.get(reference)
        if offset is not None:
            iterator = self.text.get_buffer().get_iter_at_offset(offset)
            target = self.text.get_iter_location(iterator)
            visible = self.text.get_visible_rect()
            if not visible.y <= target.y < visible.y + visible.height:
                if same_document:
                    document = self.current
                    adjustment = self.scroll.get_vadjustment()
                    self.scroll_motion.move(
                        adjustment.get_value() + target.y - visible.y - visible.height * 0.1,
                        valid=lambda: self.get_mapped()
                        and self.current is document
                        and self.state.reference == reference,
                    )
                else:
                    self.text.scroll_to_iter(iterator, 0.05, True, 0, 0.1)

    def mark_commentary_range(self, start: str | None, end: str | None) -> None:
        self._study_coverage = (
            (self.reader.versification, start, end) if start and end and self.reader else None
        )
        self.refresh_study_indicator()

    def mark_commentary_segments(self, segments: Iterable[tuple[str, str]]) -> None:
        """Highlight each genuine linked passage without crossing intervening notes."""
        segments = tuple((start, end) for start, end in segments if start and end)
        if len(segments) == 1:
            self.mark_commentary_range(*segments[0])
        else:
            self._study_coverage = (
                (self.reader.versification, segments) if segments and self.reader else None
            )
            self.refresh_study_indicator()

    def study_ranges(
        self,
        reader: Reader | None,
        ranges: Iterable[tuple[str, int, int]],
    ) -> list[tuple[int, int]]:
        """Project independently verified study coverage into this reader's visible character intervals."""
        if not self._study_coverage or not self.state.study_visible or not reader:
            return []
        coverage = self._study_coverage
        system = coverage[0]
        # Preserve the legacy single-range state used by notes/references.
        # Disjoint commentary coverage stores (system, ((a,b),(c,d),...)).
        passages = coverage[1] if len(coverage) == 2 else (coverage[1:3],)
        from ..reference_resolution import resolve

        try:
            if getattr(reader, "addresses", None) and system == reader.versification:
                refs: set[str] = set()
                for first, last in passages:
                    refs.update(reader.reference_range(first, last))
                return [(begin, finish) for reference, begin, finish in ranges if reference in refs]
            indices = [
                (
                    reader.key(
                        resolve(first, system, reader, require_entry=False).start
                    ).getIndex(),
                    reader.key(resolve(last, system, reader, require_entry=False).end).getIndex(),
                )
                for first, last in passages
            ]
            return [
                (begin, finish)
                for reference, begin, finish in ranges
                if any(first <= reader.key(reference).getIndex() <= last for first, last in indices)
            ]
        except ValueError:
            return []

    def refresh_study_indicator(self, *, reader: Reader | None = None) -> None:
        """Paint current study coverage on both panes and active Bible immersion, without persisting links."""
        if not hasattr(self, "text"):
            return
        ranges = list(getattr(self.text, "_verse_fragments", ())) or [
            (ref, start, end) for ref, (start, end) in self._verse_ranges.items()
        ]
        self.text.set_study_ranges(self.study_ranges(reader or self.reader, ranges))
        if hasattr(self, "comparison_text"):
            ranges = list(getattr(self.comparison_text, "_verse_fragments", ())) or [
                (ref, start, end)
                for ref, (start, end) in getattr(self, "_comparison_ranges", {}).items()
            ]
            self.comparison_text.set_study_ranges(
                self.study_ranges(getattr(self, "_comparison_reader", None), ranges)
            )
        owner = getattr(getattr(self, "sync_coordinator", None), "owner", None)
        if owner and owner.immersion and owner.immersion.kind == "bible":
            owner.immersion.update_study_indicator()

    def step_verse(self, direction: int) -> None:
        """Select and reveal the adjacent rendered verse within the current chapter."""
        references = list(self._verse_offsets)
        if self.state.reference in references:
            index = references.index(self.state.reference) + direction
            if 0 <= index < len(references):
                self.select_verse(references[index])
                iterator = self.text.get_buffer().get_iter_at_offset(
                    self._verse_offsets[references[index]]
                )
                self.text.scroll_to_iter(iterator, 0.1, False, 0, 0)

    def on_map(self, *_events: object) -> None:
        self.schedule_scroll_restore()

    def schedule_scroll_restore(self) -> None:
        self._restoring_scroll = True
        self._scroll_frames = 0
        if not self._tick_id:
            self._tick_id = self.add_tick_callback(self.restore_scroll)

    def restore_scroll(self, *_events: object) -> bool:
        """Restore canonical anchors/jumps or saved fractions after native text layout settles.

        The GTK callback relinquishes its restoration gate after successful
        positioning; shared-row settlement and lazy wrapping may require more frames.
        """
        if getattr(self, "_shared_comparison", False) and self.comparison_rows.settling:
            return True
        # GTK needs layout frames after mapping or replacing a chapter.
        self._scroll_frames += 1
        if self._scroll_frames < 3:
            return True
        adjustment = self.scroll.get_vadjustment()
        maximum = max(0, adjustment.get_upper() - adjustment.get_page_size())
        desired = self.state.scroll * maximum
        if self._appearance_anchor and self._appearance_anchor[0] not in self._verse_ranges:
            self._appearance_anchor = None
        recovering = self._rollback_scroll is not None
        if self._rollback_scroll is not None:
            adjustment.set_value(min(self._rollback_scroll, maximum))
            self._rollback_scroll = None
        elif self._appearance_anchor:
            iterator = self.text.get_buffer().get_iter_at_offset(
                self.anchor_offset(self._appearance_anchor)
            )
            target = self.text.get_iter_location(iterator)
            visible = self.text.get_visible_rect()
            adjustment.set_value(adjustment.get_value() + target.y - visible.y)
            # TextView validates wrapped paragraphs lazily. Keep the semantic
            # anchor for two more frames as its adjustment bounds settle.
            if self._scroll_frames < 5:
                return True
            self._appearance_anchor = None
        elif (
            self._jump_reference in self._verse_offsets
            and self._jump_reference.rsplit(".", 1)[-1] != "1"
        ):
            iterator = self.text.get_buffer().get_iter_at_offset(
                self._verse_offsets[self._jump_reference]
            )
            self.text.get_buffer().move_mark(self._target_mark, iterator)
            # Mapping can invalidate GTK's first pending scroll. Keep the request
            # until a subsequent layout frame confirms the verse is visible.
            target = self.text.get_iter_location(iterator)
            visible = self.text.get_visible_rect()
            if not (visible.y <= target.y < visible.y + visible.height):
                adjustment.set_value(adjustment.get_value() + target.y - visible.y)
                return True
            if self._scroll_frames < 6:
                return True
        else:
            adjustment.set_value(min(desired, maximum))
        self._tick_id = 0
        self._jump_reference = None
        self._restoring_scroll = False
        if not recovering:
            self.scroll_changed()
        return False

    def scroll_changed(self, *_events: object) -> None:
        # Viewport anchors follow input frames, without a permanent idle tick.
        """Capture the visible scroll fraction as session state without triggering source discovery."""
        self.queue_adapt(frames=1)
        if self._restoring_scroll or not self.get_mapped():
            return
        adjustment = self.scroll.get_vadjustment()
        maximum = adjustment.get_upper() - adjustment.get_page_size()
        if maximum > 0:
            self.state.scroll = max(0.0, min(1.0, adjustment.get_value() / maximum))
            # A viewport position is session state, not a source/passage change.
            # Keep resource discovery and dependent UI work off native input.
            self.position_changed(self)
