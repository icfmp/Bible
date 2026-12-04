"""One structured renderer for ordinary and comparison Bible panes."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from ..preferences import native_reading_family

if TYPE_CHECKING:
    from ..pagination import Document
    from ..sword_provider import Reader, Chapter
    from ..preferences import ReadingPreferences
    from ..inline_markers import InlineMarkers

from ..paged_sources import BiblePages
from .reading_style import SPACING as SPACING, apply_direction
from .reading_metrics import line_spacing, paragraph_space_size, EDITORIAL_GAP, HEADING_LINE_HEIGHT
from ..verse_typography import configure, NUMBER_COLORS
from gi.repository import Gtk, Pango
from gi.repository import GObject


def copy_selection(view: Gtk.TextView) -> None:
    """Copy canonical source text through the projection installed by bind_copy."""
    selection = view.get_buffer().get_selection_bounds()
    if not selection:
        return
    document, base = cast("tuple[Document, int]", getattr(view, "_bible_copy_source"))
    start, end = (base + i.get_offset() for i in selection)
    view.get_clipboard().set(document.copy(start, end))
    GObject.signal_stop_emission_by_name(view, "copy-clipboard")


def bind_copy(view: Gtk.TextView, document: Document, base: int = 0) -> None:
    """Replace the copy projection while keeping exactly one clipboard handler."""
    setattr(view, "_bible_copy_source", (document, base))
    if not getattr(view, "_bible_copy_handler", None):
        setattr(view, "_bible_copy_handler", view.connect("copy-clipboard", copy_selection))


def render(
    view: Gtk.TextView,
    reader: Reader,
    chapter: Chapter,
    preferences: ReadingPreferences,
    document: Document | None = None,
) -> tuple[Document, dict[str, int], dict[str, tuple[int, int]], dict[str, int]]:
    """Render the structured source document into native tags/anchors and return canonical offset maps.

    Replace old marker children on GTK, retain source span membership and
    exclude marker slots through the document copy contract. Content typography
    comes from reading preferences, separately from system interface fonts.
    """
    document = document or BiblePages(reader, None).document(chapter.reference, preferences)
    marker_context = cast("InlineMarkers | None", getattr(view, "_marker_context", None))
    if marker_context:
        from ..inline_document import decorate

        document = decorate(document, marker_context.markers(reader, document))
    return display_document(view, reader, preferences, document)


def clear_view(view: Gtk.TextView) -> None:
    """Unmap inline children before deleting their anchors from the buffer."""
    for button in getattr(view, "_inline_buttons", ()):
        view.remove(button)
    setattr(view, "_inline_buttons", [])
    view.get_buffer().set_text("")


def display_document(
    view: Gtk.TextView, reader: Reader, preferences: ReadingPreferences, document: Document
) -> tuple[Document, dict[str, int], dict[str, tuple[int, int]], dict[str, int]]:
    """Apply a prepared display projection, including its existing marker slots."""
    buffer = view.get_buffer()
    inline = getattr(document, "inline", {})
    # Unmap hovered/focused children while the text tree is still intact.
    # Deleting their anchors inside set_text can reenter GTK's selection
    # invalidation with a partially deleted tree (GTK 4.20).
    clear_view(view)
    previous = 0
    children: list[Gtk.Button] = []
    setattr(view, "_inline_buttons", children)
    # Inline child slots require the view’s existing marker owner.
    context = cast("InlineMarkers", getattr(view, "_marker_context", None))
    for offset, (reference, kind, payload) in inline.items():
        buffer.insert(buffer.get_end_iter(), document.text[previous:offset])
        anchor = buffer.create_child_anchor(buffer.get_end_iter())
        button = context.button(view, reader, reference, kind, payload)
        view.add_child_at_anchor(button, anchor)
        children.append(button)
        previous = offset + 1
    buffer.insert(buffer.get_end_iter(), document.text[previous:])
    bind_copy(view, document)
    apply_direction(view, reader, preferences)
    view.set_pixels_inside_wrap(line_spacing(preferences))
    view.set_pixels_below_lines(line_spacing(preferences) + 4)
    table = buffer.get_tag_table()
    tags: dict[str, Gtk.TextTag] = {}
    for kind in [
        "body",
        "chapter",
        "heading",
        "editorial",
        "poetry",
        "number",
        "verse-start",
        "hidden",
        "italic",
        "bold",
        "small-caps",
        "superscript",
        "paragraph-space",
        "native-decoration",
    ]:
        name = "verse-" + kind if kind != "verse-start" else kind
        tag = table.lookup(name) or buffer.create_tag(name)
        tags[kind] = tag
        if kind == "body":
            tag.props.family = native_reading_family(preferences.font)
            tag.props.size_points = preferences.size
        elif kind == "number":
            configure(tag, view, preferences, getattr(view, "_reading_palette", "white"))
        elif kind == "verse-start":
            tag.props.allow_breaks = False
        elif kind == "hidden":
            tag.props.style = Pango.Style.ITALIC
        elif kind == "native-decoration":
            tag.props.scale = 0
        elif kind == "italic":
            tag.props.style = Pango.Style.ITALIC
        elif kind == "bold":
            tag.props.weight = Pango.Weight.BOLD
        elif kind == "small-caps":
            tag.props.variant = Pango.Variant.SMALL_CAPS
        elif kind == "superscript":
            tag.props.rise = int(preferences.size * Pango.SCALE * 0.35)
            tag.props.size_points = preferences.size * 0.75
        elif kind == "editorial":
            # Reuse the reader's contrast-checked secondary foreground. The
            # existing ReadingStyle invalidation updates this tag on palette
            # changes without rebuilding the text or moving the reading anchor.
            tag.props.foreground = NUMBER_COLORS[getattr(view, "_reading_palette", "white")]
            tag.props.weight = Pango.Weight.NORMAL
            tag.props.size_points = preferences.size * 0.9
            tag.props.pixels_above_lines = 2
            tag.props.pixels_below_lines = 2 + EDITORIAL_GAP
        elif kind == "poetry":
            tag.props.pixels_below_lines = line_spacing(preferences)
        elif kind == "paragraph-space":
            tag.props.size_points = paragraph_space_size(preferences)
            tag.props.pixels_above_lines = 0
            tag.props.pixels_below_lines = 0
            tag.props.pixels_inside_wrap = 0
        else:
            tag.props.weight = 700
            tag.props.size_points = preferences.size * (1.35 if kind == "chapter" else 1.12)
            tag.props.line_height = HEADING_LINE_HEIGHT
            tag.props.pixels_above_lines = 12 if kind == "chapter" else 6
            tag.props.pixels_below_lines = 8 if kind == "chapter" else 4
            tag.props.justification = (
                Gtk.Justification.CENTER if kind == "chapter" else Gtk.Justification.LEFT
            )
    buffer.apply_tag(tags["body"], buffer.get_start_iter(), buffer.get_end_iter())
    for style in document.styles:
        buffer.apply_tag(
            tags[style.kind],
            buffer.get_iter_at_offset(style.start),
            buffer.get_iter_at_offset(style.end),
        )
    offsets: dict[str, int] = {}
    ranges: dict[str, tuple[int, int]] = {}
    markers: dict[str, int] = {}
    labels: dict[str, str] = {}
    fragments = []
    for span in document.spans:
        marker = span.body - (
            len(span.number) + 1 if preferences.verse_numbers and span.number else 0
        )
        for reference in span.members:
            offsets.setdefault(reference, marker)
            ranges.setdefault(reference, (marker, span.end))
            markers.setdefault(reference, span.body)
            labels.setdefault(reference, span.number)
            fragments.append((reference, marker, span.end))
    setattr(view, "_verse_labels", labels)
    setattr(view, "_verse_fragments", tuple(fragments))
    return document, offsets, ranges, markers
