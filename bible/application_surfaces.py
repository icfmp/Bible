"""Shared global menu and native general preferences/help/about surfaces."""

from __future__ import annotations

from gi.repository import Adw, Gtk, Pango
from .i18n import N_, tr
from .shortcuts import primary_accel


def secondary_dialog(dialog, owner) -> None:
    """Mark native secondary surfaces; keep their actual headers/actions."""
    dialog.add_css_class("bible-secondary-dialog")
    shortcut = Gtk.ShortcutController(scope=Gtk.ShortcutScope.GLOBAL)
    shortcut.add_shortcut(
        Gtk.Shortcut.new(
            Gtk.ShortcutTrigger.parse_string(primary_accel("q")),
            Gtk.CallbackAction.new(
                lambda *_: (owner.get_application().activate_action("quit", None), True)[1]
            ),
        )
    )
    dialog.add_controller(shortcut)
    dialog.add_css_class(owner.reading_style.scope + "-window")


def application_menu():
    """Create shared accessible application actions with their actual registered accelerators."""
    menu = Gtk.MenuButton(icon_name="open-menu-symbolic", tooltip_text=tr("Main menu"))
    menu.update_property([Gtk.AccessibleProperty.LABEL], [tr("Main menu")])
    popover = Gtk.Popover(halign=Gtk.Align.END)
    box = Gtk.Box(
        orientation=Gtk.Orientation.VERTICAL,
        spacing=2,
        margin_top=6,
        margin_bottom=6,
        margin_start=6,
        margin_end=6,
    )
    menu.global_actions = []
    for label, action, icon, shortcut in [
        ("Library", "translations", "ephy-library-symbolic", primary_accel("l")),
        ("Preferences", "preferences", "emblem-system-symbolic", primary_accel("comma")),
        (
            "Keyboard Shortcuts",
            "shortcuts",
            "preferences-desktop-keyboard-shortcuts-symbolic",
            primary_accel("question"),
        ),
        (N_("About Bible"), "about", "help-about-symbolic", ""),
    ]:
        if action == "about":
            box.append(Gtk.Separator(margin_top=6, margin_bottom=6))
        button = Gtk.Button(action_name="win." + action)
        button.add_css_class("flat")
        row = Gtk.Box(spacing=12, margin_top=4, margin_bottom=4)
        row.append(Gtk.Image(icon_name=icon, pixel_size=16))
        row.append(
            Gtk.Label(
                label=tr(label),
                xalign=0,
                hexpand=True,
                wrap=True,
                wrap_mode=Pango.WrapMode.WORD_CHAR,
                width_chars=1,
                max_width_chars=20,
            )
        )
        if shortcut:
            key, modifiers = Gtk.accelerator_parse(shortcut)[-2:]
            hint = Gtk.Label(label=Gtk.accelerator_get_label(key, modifiers), halign=Gtk.Align.END)
            hint.add_css_class("caption")
            hint.add_css_class("dim-label")
            row.append(hint)
        button.set_child(row)
        button.update_property([Gtk.AccessibleProperty.LABEL], [tr(label)])
        button.connect("clicked", lambda *_: popover.popdown())
        box.append(button)
        menu.global_actions.append(button)
    clamp = Adw.Clamp(maximum_size=320, tightening_threshold=320, unit=Adw.LengthUnit.PX)
    clamp.set_child(box)
    popover.set_child(clamp)
    menu.set_popover(popover)
    return menu


def show_preferences(owner):
    """Present/reuse native general and reading preferences, retaining persistence errors in the dialog."""
    existing = getattr(owner, "preferences_window", None)
    if existing and existing.get_visible():
        existing.present(owner)
        return existing
    dialog = Adw.PreferencesDialog(
        title=tr("Preferences"), content_width=520, content_height=560, search_enabled=False
    )
    secondary_dialog(dialog, owner)
    page = Adw.PreferencesPage(
        title=tr("General"), name="general", icon_name="preferences-system-symbolic"
    )
    group = Adw.PreferencesGroup(title=tr("General"))
    status = Gtk.Label(wrap=True, xalign=0)
    settings = owner.application_settings

    def save(key, value) -> None:
        try:
            settings.set(key, value)
            if key == "interface_appearance":
                owner.reading_style.apply_mode()
            status.set_label(
                tr("Restart Bible to apply the application language.")
                if key == "ui_language"
                else ""
            )
        except (OSError, ValueError) as error:
            status.set_label(tr("Unable to save application preferences.") + " " + str(error))

    def choice(title, key, values, description, segmented: bool = False):
        row = Adw.PreferencesRow(title=tr(title), activatable=False)
        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=6,
            margin_top=12,
            margin_bottom=12,
            margin_start=12,
            margin_end=12,
        )
        box.append(Gtk.Label(label=tr(title), xalign=0, wrap=True))
        hint = Gtk.Label(label=tr(description), xalign=0, wrap=True, max_width_chars=1)
        hint.set_max_width_chars(45)
        hint.add_css_class("dim-label")
        hint.add_css_class("caption")
        box.append(hint)
        from .segmented_choice import SegmentedChoice

        control = (
            SegmentedChoice([tr(label) for _, label in values])
            if segmented
            else Gtk.DropDown(model=Gtk.StringList.new([tr(label) for _, label in values]))
        )
        control.update_property([Gtk.AccessibleProperty.LABEL], [tr(title)])
        control.set_selected([value for value, _ in values].index(settings.value[key]))
        control.connect(
            "changed" if segmented else "notify::selected",
            lambda widget, *_: save(key, values[widget.get_selected()][0]),
        )
        box.append(control)
        row.set_child(box)
        group.add(row)
        return control

    dialog.language = choice(
        N_("Application language"),
        "ui_language",
        [("system", N_("System")), ("fr", N_("French")), ("en", N_("English"))],
        N_("Restart Bible to apply the application language."),
    )
    dialog.appearance = choice(
        N_("Interface appearance"),
        "interface_appearance",
        [("system", N_("System")), ("light", N_("Light")), ("dark", N_("Dark"))],
        N_("Choose the interface theme."),
        segmented=True,
    )
    row = Adw.SwitchRow(
        title=tr("Restore tabs at startup"),
        subtitle=tr("Applies at next launch. Your annotations and downloaded resources are kept."),
        active=settings.value["restore_tabs"],
    )
    row.connect("notify::active", lambda widget, *_: save("restore_tabs", widget.get_active()))
    dialog.restore_tabs = row
    group.add(row)
    page.add(group)
    data = Adw.PreferencesGroup(
        title=tr("Data and backups"),
        description=tr("Notes, labels and highlights only. Bibles and credentials are excluded."),
    )
    dialog.backup_actions = []
    for title, restoring in [("Export a backup…", False), ("Restore a backup…", True)]:
        row = Adw.ActionRow(title=tr(title), activatable=True)
        row.add_suffix(Gtk.Image(icon_name="go-next-symbolic"))
        row.connect(
            "activated", lambda _, restore=restoring: choose_personal_backup(owner, status, restore)
        )
        data.add(row)
        dialog.backup_actions.append(row)
    notice = Adw.ActionRow(title=tr("Exported annotations are not encrypted."))
    data.add(notice)
    page.add(data)
    feedback = Adw.PreferencesGroup()
    feedback.add(status)
    page.add(feedback)
    dialog.add(page)
    from .reading.reading_preferences import ReadingSettings

    dialog.reading_settings = ReadingSettings(owner, dialog)
    dialog.add(dialog.reading_settings.page)
    dialog.present(owner)
    owner.preferences_window = dialog
    return dialog


def show_shortcuts(owner):
    """Present shortcuts from the application's current action bindings rather than a duplicate static map."""
    window = Gtk.ShortcutsWindow(transient_for=owner, modal=True, title=tr("Keyboard Shortcuts"))
    secondary_dialog(window, owner)
    section = Gtk.ShortcutsSection(section_name="application", title=tr("Bible"))
    group = Gtk.ShortcutsGroup(title=tr("Reading and application"))
    for label, action in [
        ("Library", "translations"),
        ("Preferences", "preferences"),
        ("Keyboard Shortcuts", "shortcuts"),
        ("New tab", "new-tab"),
        ("Close tab", "close-tab"),
        ("Choose a passage", "choose-passage"),
        ("Reference", "reference"),
        ("Search", "search"),
        (N_("Previous chapter"), "previous-chapter"),
        (N_("Next chapter"), "next-chapter"),
        ("Previous verse", "previous-verse"),
        ("Next verse", "next-verse"),
        (N_("History back"), "history-back"),
        (N_("History forward"), "history-forward"),
        ("Study", "study"),
        (N_("Passage note"), "note"),
        ("My notes", "notes"),
        ("Immersive mode", "immersive"),
    ]:
        accelerators = owner.get_application().get_accels_for_action("win." + action)
        if accelerators:
            group.add_shortcut(
                Gtk.ShortcutsShortcut(title=tr(label), accelerator=" ".join(accelerators))
            )
    section.add_group(group)
    window.add_section(section)
    window.present()
    owner.shortcuts_window = window
    quit_group = Gtk.ShortcutsGroup(title=tr("Application"))
    quit_group.add_shortcut(Gtk.ShortcutsShortcut(title=tr("Quit"), accelerator=primary_accel("q")))
    section.add_group(quit_group)
    return window


def show_about(owner):
    """Show application identity/license and separately link third-party resource notices."""
    window = Adw.AboutWindow(
        transient_for=owner,
        modal=True,
        application_name="Bible",
        application_icon="io.github.icfmp.Bible",
        version="0.1.0-beta.1",
        developer_name="Bible contributors",
        developers=["icfmp"],
        website="https://github.com/icfmp/Bible",
        issue_url="https://github.com/icfmp/Bible/issues",
        license_type=Gtk.License.GPL_2_0_ONLY,
        comments=tr("Read and study the Bible. Downloaded resources keep their own licenses."),
    )
    window.add_css_class(owner.reading_style.scope + "-window")
    window.add_link(
        tr("Third-party notices"), "https://github.com/icfmp/Bible/blob/main/THIRD_PARTY_NOTICES.md"
    )
    window.present()
    owner.about_window = window
    return window


def welcome_page(owner):
    """Build the empty-profile entry view without implying that a complete Bible ships with the application."""
    view = Adw.ToolbarView()
    header = Adw.HeaderBar()
    from .workspace_selector import WorkspaceSelector

    header.pack_start(WorkspaceSelector(owner))
    owner.welcome_menu = application_menu()
    header.pack_end(owner.welcome_menu)
    view.add_top_bar(header)
    page = Adw.StatusPage(
        title=tr("Welcome to Bible"),
        description=tr("Choose a Bible to start reading and studying."),
        icon_name="io.github.icfmp.Bible",
    )
    owner.welcome_status = page
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, halign=Gtk.Align.CENTER)
    box.append(
        Gtk.Label(
            label=tr("Your downloaded texts stay available offline."),
            wrap=True,
            max_width_chars=34,
            justify=Gtk.Justification.CENTER,
        )
    )
    choose = Gtk.Button(label=tr("Choose my Bible"))
    choose.add_css_class("suggested-action")
    choose.add_css_class("pill")
    choose.connect("clicked", lambda *_: owner.open_library("bible"))
    skip = Gtk.Button(label=tr("Later"))
    skip.add_css_class("flat")
    skip.connect("clicked", lambda *_: owner.open_notes())
    box.append(choose)
    box.append(skip)
    page.set_child(box)
    view.set_content(page)
    owner.welcome_choose = choose
    owner.welcome_skip = skip
    return view


def choose_personal_backup(owner, status, restoring) -> None:
    """Choose a local annotation-only backup and flush matching-window drafts before export/merge.

    Restore is fully validated before confirmation; failure retains the current
    profile and draft. Resources and credentials are excluded from this backup.
    """
    from . import personal_backup
    from .shared_ui import message

    def flush() -> None:
        if owner.notes_store is None:
            raise ValueError(tr("Notes unavailable. The original file has been preserved."))
        for window in owner.get_application().get_windows():
            if getattr(window, "library", None) and window.library.root == owner.library.root:
                editor = getattr(window, "note_editor", None)
                if editor and not editor.closed and editor.dirty and not editor.save(close=False):
                    raise ValueError(editor.status.get_text())

    chooser = Gtk.FileChooserNative.new(
        tr("Restore a backup…") if restoring else tr("Export a backup…"),
        owner,
        Gtk.FileChooserAction.OPEN if restoring else Gtk.FileChooserAction.SAVE,
        tr("Open") if restoring else tr("Save"),
        tr("Cancel"),
    )
    if not restoring:
        chooser.set_current_name("Bible-annotations.json")
    owner._personal_backup_chooser = chooser

    def response(dialog, result) -> None:
        try:
            if result != Gtk.ResponseType.ACCEPT:
                return
            file = dialog.get_file()
            path = file.get_path() if file else None
            if not path:
                raise ValueError(tr("Choose a local file."))
            if restoring:
                with open(path, "rb") as f:
                    personal_backup.decode(f.read(personal_backup.LIMIT + 1))

                def apply() -> None:
                    try:
                        flush()
                        result = personal_backup.restore(owner.notes_store, owner.highlights, path)
                        owner.notes_changed()
                        owner.refresh_highlights()
                        status.set_text(
                            tr("Backup restored. Existing annotations kept. Safety backup:")
                            + " "
                            + result["backup"]
                        )
                    except Exception as error:
                        status.set_text(tr("Unable to restore backup.") + " " + str(error))

                message(
                    owner,
                    N_("Restore annotations?"),
                    N_(
                        "Merge notes and highlights. Existing highlights are kept on conflict; differing notes are copied. A verified safety backup is saved first."
                    ),
                    apply,
                )
            else:
                flush()
                personal_backup.export(owner.notes_store, owner.highlights, path)
                status.set_text(tr("Backup exported."))
        except Exception as error:
            status.set_text(tr("Unable to complete backup operation.") + " " + str(error))
        finally:
            dialog.destroy()
            owner._personal_backup_chooser = None

    chooser.connect("response", response)
    chooser.show()
