"""Full native reading preferences, sharing the express Aa state and renderer."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from ..ui import Window

from gi.repository import Adw, Gio, GLib, Gtk, Pango
from ..i18n import N_, tr
from ..preferences import native_reading_family
from .reading_metrics import SPACING, WIDTHS, line_spacing, text_width, side_margin


class ReadingSettings:
    """Expose full native content-reading settings through the same preference/update path as Aa."""

    def __init__(self, owner: Window, dialog: Adw.PreferencesDialog) -> None:
        self.owner = owner
        self.dialog = dialog
        self.syncing = True
        self.page = Adw.PreferencesPage(
            title=tr("Reading"), name="reading", icon_name="font-select-symbolic"
        )
        self.families = {
            family.get_name().casefold(): family
            for family in cast(
                "Pango.FontMap", self.page.get_pango_context().get_font_map()
            ).list_families()
        }
        self.typography_heading = Adw.PreferencesGroup(title=tr("Typography"))
        self.page.add(self.typography_heading)
        font = Adw.PreferencesGroup(title=tr("Bible reading"))
        self.page.add(font)
        self.serif_font = self.family(font, N_("Serif font"), "serif_font")
        self.sans_font = self.family(font, N_("Sans-serif font"), "sans_font")
        self.size = self.number(font, N_("Text size (pt)"), "size", 12, 64)
        study = Adw.PreferencesGroup(
            title=tr("Study content"),
            description=tr(
                "Notes, references and commentaries. Interface controls keep the system font."
            ),
        )
        self.page.add(study)
        self.study_font = self.family(study, N_("Font family"), "study_font")
        self.study_size = self.number(study, N_("Study text size (pt)"), "study_size", 8, 64)
        row = Adw.ActionRow(title=tr("Use the default study font"), activatable=True)
        row.add_suffix(Gtk.Image(icon_name="edit-clear-symbolic"))
        row.connect("activated", lambda *_: self.update("study_font", "sans-serif"))
        study.add(row)
        layout = Adw.PreferencesGroup(title=tr("Layout"))
        self.page.add(layout)
        self.line_spacing_px = self.number(
            layout, N_("Extra line spacing (px)"), "line_spacing_px", 0, 48
        )
        self.text_width_px = self.number(
            layout,
            N_("Maximum text width (px)"),
            "text_width_px",
            280,
            1440,
            10,
            N_("The window may make the text column narrower."),
        )
        self.side_margin_px = self.number(
            layout,
            N_("Minimum scrolling margin (px)"),
            "side_margin_px",
            48,
            160,
            2,
            N_("Space at each side. Small windows may reduce it."),
        )
        self.alignment = self.choice(
            layout,
            N_("Text alignment"),
            "alignment",
            [("left", N_("Start of line")), ("justified", N_("Justified"))],
        )
        self.immersion_columns = self.choice(
            layout,
            N_("Immersive columns"),
            "immersion_columns",
            [("automatic", N_("Automatic")), ("one", N_("One column"))],
        )
        colors = Adw.PreferencesGroup(title=tr("Colors"))
        self.page.add(colors)
        self.mode = self.choice(
            colors,
            "Reading mode",
            "mode",
            [("system", N_("System")), ("day", N_("Light")), ("night", N_("Dark"))],
        )
        self.palettes: dict[str, Gtk.ToggleButton] = {}
        self.palette_grid = Gtk.Grid(
            column_homogeneous=True,
            row_homogeneous=True,
            column_spacing=8,
            row_spacing=8,
            margin_top=8,
        )
        colors.add(self.palette_grid)
        for key, title, values in [
            (
                "day_palette",
                N_("Day palettes"),
                [("white", N_("White")), ("paper", N_("Paper (sepia)"))],
            ),
            (
                "night_palette",
                N_("Night palettes"),
                [("dark", N_("Dark grey")), ("black", N_("Black"))],
            ),
        ]:
            row_index = 0 if key == "day_palette" else 1
            group = None
            for column, (value, label) in enumerate(values):
                button = Gtk.ToggleButton(tooltip_text=tr(label))
                content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                button.set_hexpand(True)
                sample = Gtk.Label(label="Aa")
                sample.add_css_class("palette-preview-" + value)
                content.append(sample)
                content.append(Gtk.Label(label=tr(label), wrap=True))
                button.set_child(content)
                button.update_property([Gtk.AccessibleProperty.LABEL], [tr(label)])
                if group:
                    button.set_group(group)
                else:
                    group = button
                button.connect("clicked", lambda _, k=key, v=value: self.update(k, v))
                self.palette_grid.attach(button, column, row_index, 1, 1)
                self.palettes[value] = button
        row = Adw.ActionRow(title=tr("Reset reading settings"), activatable=True)
        row.add_suffix(Gtk.Image(icon_name="edit-undo-symbolic"))
        row.connect("activated", lambda *_: owner.appearance.reset())
        reset = Adw.PreferencesGroup()
        reset.add(row)
        self.page.add(reset)
        self.status = Gtk.Label(xalign=0, wrap=True)
        status = Adw.PreferencesGroup()
        status.add(self.status)
        self.page.add(status)
        self.page.set_sensitive(owner.preferences.writable)
        self.sync()

    def family(self, group: Adw.PreferencesGroup, title: str, key: str) -> Gtk.Button:
        """Choose an actual native font family asynchronously without silently replacing an unavailable saved choice."""
        row = Adw.ActionRow(title=tr(title))
        preview = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, max_width_chars=22)
        chooser = Gtk.Button(child=preview, valign=Gtk.Align.CENTER)
        setattr(chooser, "_family_row", row)
        setattr(chooser, "_family_preview", preview)
        native = Gtk.FontDialog(title=tr(title))

        def choose(*_: object) -> None:
            saved = getattr(self.owner.preferences.value, key)
            alias = {
                "sans-serif": "Sans",
                "sans": "Sans",
                "serif": "Serif",
                "monospace": "Monospace",
            }.get(saved.casefold(), native_reading_family(saved))
            initial = self.families.get(alias.casefold())

            def chosen(dialog: Gtk.FontDialog, result: Gio.AsyncResult) -> None:
                try:
                    family = dialog.choose_family_finish(result)
                except GLib.Error as error:
                    if error.code not in (Gtk.DialogError.DISMISSED, Gtk.DialogError.CANCELLED):
                        self.status.set_text(tr("Unable to open the font chooser."))
                    return
                if family and not self.owner.closed and self.dialog.get_visible():
                    self.update(key, family.get_name())

            native.choose_family(
                cast("Gtk.Window", self.dialog.get_native()), initial, None, chosen
            )

        chooser.connect("clicked", choose)
        row.add_suffix(chooser)
        row.set_activatable_widget(chooser)
        group.add(row)
        return chooser

    def number(
        self,
        group: Adw.PreferencesGroup,
        title: str,
        key: str,
        low: int,
        high: int,
        step: int = 1,
        hint: str | None = None,
    ) -> Adw.SpinRow:
        """Bind a bounded integer control to the shared saved reading setting."""
        row = Adw.SpinRow.new_with_range(low, high, step)
        row.set_title(tr(title))
        if hint:
            row.set_subtitle(tr(hint))
        row.connect("notify::value", lambda widget, *_: self.update(key, int(widget.get_value())))
        group.add(row)
        return row

    def choice(
        self,
        group: Adw.PreferencesGroup,
        title: str,
        key: str,
        values: Sequence[tuple[str, str]],
    ) -> Adw.ComboRow:
        """Create a native saved-value combo row for a documented reading setting."""
        row = Adw.ComboRow(
            title=tr(title), model=Gtk.StringList.new([tr(label) for _, label in values])
        )
        setattr(row, "_reading_values", [value for value, _ in values])
        row.connect(
            "notify::selected",
            lambda widget, *_: self.update(key, values[widget.get_selected()][0])
            if widget.get_selected() < len(values)
            else None,
        )
        group.add(row)
        return row

    def update(self, key: str, value: str | int) -> None:
        """Reuse equivalent presets where possible and defer shared reading reflow after an explicit change."""
        if self.syncing:
            return
        if key == "line_spacing_px":
            preset = next((name for name, number in SPACING.items() if number == value), None)
            if preset:
                key, value = "line_spacing", preset
        elif key == "text_width_px":
            preset = next((name for name, number in WIDTHS.items() if number == value), None)
            if preset:
                key, value = "column_width", preset
        # Commit the shared state immediately; coalesce expensive reflow into
        # one main-loop idle when a native numeric control emits several changes.
        self.owner.appearance.update(key, value, defer=True)
        self.status.set_text(self.owner.appearance.status.get_text())
        self.sync()

    def sync(self) -> None:
        """Reflect current content settings without writing preferences from synthetic control notifications."""
        self.syncing = True
        p = self.owner.preferences.value
        self.sync_family(self.serif_font, p.serif_font)
        self.sync_family(self.sans_font, p.sans_font)
        self.sync_family(self.study_font, p.study_font)
        self.study_size.set_value(p.study_size or 12)
        self.size.set_value(p.size)
        self.line_spacing_px.set_value(line_spacing(p))
        self.text_width_px.set_value(text_width(p))
        self.side_margin_px.set_value(side_margin(p, 66))
        for key in ("alignment", "immersion_columns", "mode"):
            row = getattr(self, key)
            row.set_selected(row._reading_values.index(getattr(p, key)))
        high = self.owner.reading_style.manager.get_high_contrast()
        for value, button in self.palettes.items():
            button.set_active(value in (p.day_palette, p.night_palette))
            button.set_sensitive(not high)
        self.syncing = False

    def sync_family(self, control: Gtk.Button, saved: str) -> None:
        """Retain the exact saved family and explicitly label native fallback when it is unavailable."""
        alias = {
            "sans-serif": "Sans",
            "sans": "Sans",
            "serif": "Serif",
            "monospace": "Monospace",
        }.get(saved.casefold(), native_reading_family(saved))
        family = self.families.get(alias.casefold())
        # These private widgets are attached by family() above.
        row = cast("Adw.ActionRow", getattr(control, "_family_row"))
        preview = cast("Gtk.Label", getattr(control, "_family_preview"))
        row.set_subtitle(
            ""
            if family
            else tr("Unavailable font: {family}. A fallback is used.").format(family=saved)
        )
        preview.set_text(family.get_name() if family else saved)
        control.set_tooltip_text(saved)
