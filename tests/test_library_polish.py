"""Approved Library/onboarding/global-menu contracts, including upgrade safety."""

from __future__ import annotations

import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from dataclasses import replace
from bible.application_settings import ApplicationSettings
from bible.catalogue.catalogue_session import CatalogueSession
from bible.library import Library, CatalogueResult
from bible.providers import CROSSWIRE, EXTRA
from bible.languages import canonical_language, search_terms
from tests.test_library import RESOURCE
from tests.test_ui import spin, installed_fixture, close_test_dialogs


class ApplicationSettingsTests(unittest.TestCase):
    def test_new_locale_defaults_explicit_choice_and_restart(self) -> None:
        for locale, expected in [("fr_FR", "fr"), ("en_US", "en"), ("C", "en"), ("de_DE", "en")]:
            with (
                self.subTest(locale=locale),
                tempfile.TemporaryDirectory() as directory,
                patch("bible.application_settings.LANGUAGE", locale),
            ):
                root = Path(directory)
                Library(root / "translations")
                settings = ApplicationSettings(root)
                self.assertTrue(settings.first_launch)
                self.assertEqual(settings.language, expected)
                settings.set("library_language", "")
                restored = ApplicationSettings(root)
                self.assertFalse(restored.first_launch)
                self.assertEqual(restored.language, "")

    def test_upgrade_missing_marker_and_corrupt_settings_preserve_originals(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "notes.sqlite3").write_bytes(b"existing sentinel")
            settings = ApplicationSettings(root)
            self.assertFalse(settings.first_launch)
            self.assertEqual((root / "notes.sqlite3").read_bytes(), b"existing sentinel")
            settings.path.write_bytes(b"{corrupt original")
            corrupt = ApplicationSettings(root)
            self.assertFalse(corrupt.first_launch)
            with self.assertRaises(ValueError):
                corrupt.set("library_language", "fr")
            self.assertEqual(settings.path.read_bytes(), b"{corrupt original")

    def test_saved_ui_language_is_loaded_at_next_process_start(self) -> None:
        import subprocess
        import sys

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "bible"
            root.mkdir()
            settings = ApplicationSettings(root)
            settings.set("ui_language", "fr")
            settings.set("library_language", "azb")
            env = {**os.environ, "XDG_DATA_HOME": directory, "LANGUAGE": "en"}
            output = subprocess.check_output(
                [
                    sys.executable,
                    "-c",
                    'from bible.i18n import LANGUAGE,tr;print(LANGUAGE,tr("Preferences"))',
                ],
                env=env,
                text=True,
            )
            self.assertEqual(output.strip(), "fr Paramètres")
            self.assertEqual(ApplicationSettings(root).language, "azb")

    def test_language_aliases_do_not_conflate_scripts_or_regions(self) -> None:
        self.assertEqual({canonical_language(x) for x in ["fr", "fra", "fre"]}, {"fr"})
        self.assertIn("fre", search_terms("fr"))
        self.assertIn("fra", search_terms("fr"))
        self.assertNotEqual(canonical_language("zh-Hans"), canonical_language("zh-Hant"))
        self.assertNotEqual(canonical_language("pt-BR"), canonical_language("pt-PT"))

    def test_scoped_refresh_keeps_other_providers_and_runs_only_selected_source(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            session = CatalogueSession(Library(Path(directory) / "translations"))
            try:
                session.bootstrap_future.result(10)
                extra = replace(
                    RESOURCE, provider_id=EXTRA.id, source=EXTRA.name, source_url=EXTRA.url
                )
                session.providers[EXTRA.id] = (extra,)
                calls = []

                def fetch(**kw):
                    calls.extend(kw["providers"])
                    kw["on_provider"](CROSSWIRE, [RESOURCE], None, {})
                    return CatalogueResult((RESOURCE,), {})

                session.refresh(fetch, False, (CROSSWIRE,)).result(10)
                session.prepare.submit(lambda: None).result(10)
                self.assertEqual(calls, [CROSSWIRE])
                self.assertEqual(session.providers[EXTRA.id], (extra,))
                self.assertEqual(
                    {r.id for r in session.snapshot.resources}, {RESOURCE.id, extra.id}
                )
            finally:
                session.close()


@unittest.skipUnless(os.environ.get("DISPLAY"), "Requires GTK")
class LibraryPolishTests(unittest.TestCase):
    def setUp(self) -> None:
        from bible.ui import Application, Window

        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.app = Application.get_default() or Application()
        self.app.register()
        self.enterContext(
            patch("bible.catalogue.catalogue_window.CatalogueWindow.auto_load", return_value=False)
        )
        self.window = Window(self.app, Library(self.root / "translations"))
        self.window.present()

    def tearDown(self) -> None:
        close_test_dialogs()
        self.window.close()

    def test_welcome_skip_restart_and_later_empty_download_route(self) -> None:
        w = self.window
        self.assertEqual(w.main_pages.get_visible_child_name(), "welcome")
        self.assertEqual(w.library.installed(), [])
        w.welcome_skip.emit("clicked")
        self.assertEqual(w.main_pages.get_visible_child_name(), "notes")
        w.return_to_reading()
        self.assertEqual(w.main_pages.get_visible_child_name(), "welcome")
        w.close()
        from bible.ui import Window

        self.window = w = Window(self.app, w.library)
        w.present()
        self.assertEqual(w.main_pages.get_visible_child_name(), "welcome")
        w.welcome_choose.emit("clicked")
        self.assertEqual(w.catalogue_window.kind.get_selected(), 0)

    def test_narrow_reader_keeps_mouse_routes_after_menu_cleanup(self) -> None:
        installed_fixture(self.root)
        w = self.window
        w.navigate_selection("Test", "Gen.1.1")
        w.main_pages.set_visible_child_name("reading")
        w.set_default_size(360, 700)
        spin()
        w.reading_tools_menu.popup()
        spin(lambda: w.reader_overflow_box.get_mapped())
        for button in [w.new_tab_button, w.space_selector, w.study_button]:
            self.assertTrue(button.get_visible())
            self.assertTrue(button.get_mapped())
        w.reading_tools_menu.popdown()
        self.assertFalse(w.tab_new_button.get_visible())
        before = w.view.get_n_pages()
        w.new_tab_button.emit("clicked")
        self.assertEqual(w.view.get_n_pages(), before + 1)
        w.space_selector.set_selected(1)
        self.assertEqual(w.main_pages.get_visible_child_name(), "notes")

    def test_global_menu_preferences_shortcuts_about_and_notes_share_routes(self) -> None:
        from xml.etree import ElementTree

        w = self.window
        self.assertFalse(hasattr(w, "library_button"))
        self.assertEqual(
            [b.get_action_name() for b in w.menu.global_actions],
            ["win.translations", "win.preferences", "win.shortcuts", "win.about"],
        )
        w.lookup_action("preferences").activate(None)
        self.assertTrue(w.preferences_window.get_visible())
        w.preferences_window.close()
        w.lookup_action("shortcuts").activate(None)
        self.assertTrue(w.shortcuts_window.get_visible())
        w.shortcuts_window.close()
        w.lookup_action("about").activate(None)
        self.assertEqual(w.about_window.get_application_name(), "Bible")
        metadata = (
            Path(__file__).resolve().parents[1] / "packaging/io.github.icfmp.Bible.metainfo.xml"
        )
        release = ElementTree.parse(metadata).find("releases/release")
        self.assertIsNotNone(release)
        self.assertEqual(w.about_window.get_version(), release.get("version"))
        w.about_window.close()
        notes = w.open_notes()
        self.assertEqual(len(notes.main_menu.global_actions), 4)
        w.lookup_action("translations").activate(None)
        self.assertTrue(w.catalogue_window.get_visible())
        self.assertEqual(w.main_pages.get_visible_child_name(), "notes")

    def test_general_preferences_reuse_persist_and_do_not_change_library_or_reader(self) -> None:
        from bible.application_surfaces import show_preferences
        from bible.ui import Adw, Window

        w = self.window
        settings = w.application_settings
        settings.set("library_language", "azb")
        p = show_preferences(w)
        self.assertIsInstance(p, Adw.PreferencesDialog)
        self.assertIs(show_preferences(w), p)
        p.language.set_selected(1)
        p.appearance.set_selected(2)
        self.assertEqual(settings.language, "azb")
        self.assertEqual(w.preferences.value.mode, "system")
        self.assertTrue(w.reading_style.manager.get_dark())
        w.preferences.value.mode = "day"
        w.apply_appearance(reflow=False)
        self.assertFalse(w.reading_style.manager.get_dark())
        p.restore_tabs.set_active(False)
        count = w.view.get_n_pages()
        self.assertEqual(w.view.get_n_pages(), count)
        restored = ApplicationSettings(self.root)
        self.assertEqual(restored.value["ui_language"], "fr")
        self.assertFalse(restored.value["restore_tabs"])
        self.assertEqual(restored.language, "azb")
        p.close()
        w.new_tab()
        w.save_session()
        w.close()
        self.window = w = Window(self.app, w.library)
        w.present()
        self.assertEqual(w.view.get_n_pages(), 1)
        w.preferences.value.mode = "system"
        settings.set("interface_appearance", "system")
        w.reading_style.apply_mode()

    def test_source_backed_language_choices_are_category_scoped_without_overwriting_preference(
        self,
    ) -> None:
        w = self.window
        w.application_settings.set("library_language", "azb")
        d = w.open_library()
        spin(lambda: not d.busy)
        french = replace(
            RESOURCE, name="FrenchNotes", language="fra", driver="RawCom", category="Commentaries"
        )
        d.session.providers[CROSSWIRE.id] = (RESOURCE, french)
        d.session.publish()
        spin(lambda: len(d.resources) == 2)
        self.assertEqual(d.languages, ["", "en"])
        self.assertEqual(d.language.codes[d.language.get_selected()], "")
        self.assertEqual(w.application_settings.language, "azb")
        d.kind.set_selected(1)
        self.assertEqual(d.languages, ["", "fr"])
        self.assertEqual(w.application_settings.language, "azb")
        d.close()
        d = w.open_library()
        self.assertEqual(d.language_choice, "azb")

    def test_filter_change_during_refresh_rejects_stale_type_and_language_rows(self) -> None:
        w = self.window
        w.application_settings.set("library_language", "en")
        d = w.open_library()
        spin(lambda: not d.busy)
        # The fixture supplies CrossWire only. All-sources refresh can launch
        # an unrelated live YouVersion lookup after the mocked rows arrive.
        d.source_filter.set_selected(d.source_ids.index(CROSSWIRE.id))
        french = replace(
            RESOURCE,
            name="FrenchCommentary",
            language="fra",
            driver="RawCom",
            category="Commentaries",
        )
        resources = (RESOURCE, french, replace(RESOURCE, name="OtherEnglish"))
        release = threading.Event()
        self.addCleanup(release.set)

        def fetch(**kwargs):
            kwargs["on_provider"](CROSSWIRE, resources, None, {})
            release.wait(3)
            return CatalogueResult(resources, {})

        before = (
            w.active_tab.state.resource,
            w.active_tab.state.reference,
            list(w.active_tab.state.history),
        )
        with (
            patch("bible.catalogue.catalogue_window.catalogue", side_effect=fetch),
            patch.object(
                d.session,
                "load_youversion_language",
                side_effect=AssertionError("Unexpected external provider lookup"),
            ),
        ):
            d.load_catalogue()
            spin(lambda: bool(d.resources))
            d.kind.set_selected(1)
            d.language.set_selected(d.languages.index("fr"))
            d.source_filter.set_selected(d.source_ids.index(EXTRA.id))
            self.assertFalse(d.filtered_resources)
            d.source_filter.set_selected(d.source_ids.index(CROSSWIRE.id))
            release.set()
            spin(lambda: not d.busy)
        self.assertEqual(d.filtered_resources, [french])
        self.assertEqual(d.choice_model.get_n_items(), 1)
        self.assertEqual(d.choice_model.get_item(0).resource, french)
        self.assertEqual(
            before,
            (w.active_tab.state.resource, w.active_tab.state.reference, w.active_tab.state.history),
        )

    def test_language_choice_empty_alias_and_type_persistence_without_fetch(self) -> None:
        w = self.window
        w.application_settings.set("library_language", "fr")
        d = w.open_library()
        spin(lambda: not d.busy)
        d.session.providers[CROSSWIRE.id] = tuple(
            [
                replace(RESOURCE, name="French", language="fra"),
                replace(RESOURCE, name="English"),
                replace(
                    RESOURCE, name="Study", driver="RawCom", category="Commentaries", language="fre"
                ),
            ]
        )
        d.session.publish()
        spin(lambda: not d.busy and len(d.resources) == 3)
        self.assertEqual([r.name for r in d.filtered_resources], ["French"])
        d.kind.set_selected(1)
        spin(lambda: not d.busy)
        self.assertEqual([r.name for r in d.filtered_resources], ["Study"])
        self.assertNotIn("en", d.languages)
        d.kind.set_selected(0)
        spin(lambda: not d.busy)
        d.language.set_selected(d.languages.index("en"))
        spin(lambda: not d.busy)
        self.assertEqual([r.name for r in d.filtered_resources], ["English"])
        d.close()
        d = w.open_library()
        self.assertEqual(d.language_choice, "en")
        d.language.set_selected(0)
        self.assertEqual(w.application_settings.language, "")

    def test_first_install_opens_active_unusable_reader_explicit_read_still_targets_intended_tab(
        self,
    ) -> None:
        w = self.window
        w.welcome_skip.emit("clicked")
        initial = w.active_tab
        from bible.session import TabState

        second = w.append_tab(TabState()).get_child()
        context = w.library_context(initial, "bible")
        installed_fixture(self.root, "Test")
        w.view.set_selected_page(w.view.get_page(second))
        w.resource_installed("Test")
        self.assertIsNone(initial.state.resource)
        self.assertEqual(second.state.resource, "Test")
        self.assertTrue(w.open_installed_resource("Test", context))
        self.assertIs(w.active_tab, initial)
        self.assertEqual(initial.state.resource, "Test")
        self.assertEqual(second.state.resource, "Test")
        w.view.close_page(w.view.get_page(initial))
        spin()
        before = (w.active_tab.state.resource, w.active_tab.state.reference)
        self.assertFalse(w.open_installed_resource("Test", context))
        self.assertEqual(before, (w.active_tab.state.resource, w.active_tab.state.reference))

    def test_contextual_downloads_preserve_passage_and_installed_selection(self) -> None:
        w = self.window
        installed_fixture(self.root, "Test")
        w.open_installed_resource("Test")
        before = (
            w.active_tab.state.resource,
            w.active_tab.state.reference,
            list(w.active_tab.state.history),
        )
        for chooser, kind, destination in [
            (w.primary_version, 0, "bible"),
            (w.compared_version, 0, "comparison"),
        ]:
            chooser.download_more.emit("clicked")
            d = w.catalogue_window
            self.assertEqual(d.kind.get_selected(), kind)
            self.assertEqual(d.open_context[1], destination)
            d.close()
            self.assertEqual(
                before,
                (
                    w.active_tab.state.resource,
                    w.active_tab.state.reference,
                    w.active_tab.state.history,
                ),
            )
        w.contextual_library("commentary", "commentary")
        self.assertEqual(w.catalogue_window.kind.get_selected(), 1)
        self.assertEqual(
            before,
            (w.active_tab.state.resource, w.active_tab.state.reference, w.active_tab.state.history),
        )

    def test_library_install_and_explicit_read_keep_unsaved_note_guard(self) -> None:
        w = self.window
        installed_fixture(self.root, "Test")
        installed_fixture(self.root, "Other")
        w.open_installed_resource("Test")
        editor = w.new_note(force_new=True)
        editor.body.get_buffer().set_text("Existing saved note")
        editor.save()
        space = w.open_notes()
        space.open_note(w.notes_store.all()[0])
        editor = space.editor
        editor.body.get_buffer().set_text("Actual unsaved draft — keep this text")
        original = w.active_tab.state.resource
        w.resource_installed("Other")
        self.assertEqual(w.main_pages.get_visible_child_name(), "notes")
        self.assertEqual(
            editor.body.get_buffer().props.text, "Actual unsaved draft — keep this text"
        )
        with patch.object(w.notes_store, "save", side_effect=OSError("Test write failure")):
            w.open_installed_resource("Other")
        self.assertEqual(w.active_tab.state.resource, original)
        self.assertTrue(editor._confirmation.get_visible())
        editor._confirmation.response("cancel")
        self.assertEqual(w.active_tab.state.resource, original)
        self.assertEqual(
            editor.body.get_buffer().props.text, "Actual unsaved draft — keep this text"
        )
        editor._discard = True
        editor.close()

    def test_success_footer_is_temporary_and_other_job_failures_survive(self) -> None:
        d = self.window.open_library()
        spin(lambda: not d.busy)
        first = replace(RESOURCE, name="First")
        second = replace(RESOURCE, name="Second")

        def fail() -> None:
            raise OSError("Synthetic failed resource")

        d.task("Download", fail, lambda _: None, resource=first)
        spin(lambda: not d._transfer_busy)
        original = d.status.get_text()
        self.assertTrue(d.status.get_visible())
        d.task(
            "Download",
            lambda: None,
            lambda _: None,
            success_text="Installed: Second",
            resource=second,
        )
        spin(lambda: not d._transfer_busy)
        self.assertEqual(d.status.get_text(), original)
        self.assertIn(first.id, d._task_errors)
        self.assertNotIn(second.id, d._task_errors)
        self.assertEqual(d._success_toast.get_title(), "Installed: Second")
        d.task(
            "Download",
            lambda: None,
            lambda _: None,
            success_text="Installed: First",
            resource=first,
        )
        spin(lambda: not d._transfer_busy)
        self.assertFalse(d.status.get_visible())
        self.assertFalse(d.progress.get_visible())
        self.assertEqual(d.status.get_text(), "")
        self.assertEqual(d.progress.get_text(), "")
        self.assertEqual(d._task_errors, {})
        d.close()
        self.assertIsNone(d._success_toast)
        reopened = self.window.open_library()
        spin(lambda: not reopened.busy)
        self.assertFalse(reopened.status.get_visible())
        self.assertFalse(reopened.progress.get_visible())

    def test_study_category_keeps_queries_filters_and_local_catalogue_independent(self) -> None:
        w = self.window
        w.application_settings.set("library_language", "fr")
        d = w.open_library()
        spin(lambda: not d.busy)
        d.resources = [replace(RESOURCE, name="French", language="fr")]
        d.update_languages()
        d.search.set_text("French")
        d.filter_resources()
        d.source_filter.set_selected(1)
        d.study_tools_button.set_active(True)
        spin(lambda: not d.busy)
        self.assertEqual(d.search.get_text(), "")
        self.assertEqual(
            {r.id for r in d.filtered_resources},
            {
                "openbible-cross-references",
                "openbible-places",
                "openbible-topics",
                "step-word-study",
            },
        )
        self.assertTrue(d.type_tabs.get_visible())
        self.assertFalse(d.language.get_visible())
        self.assertFalse(d.source_filter.get_visible())
        with patch.object(d, "load_catalogue") as fetch:
            d.auto_load()
            fetch.assert_not_called()
        d.search.set_text("no such dataset")
        d.filter_resources()
        self.assertEqual(d.filtered_resources, [])
        self.assertNotIn("Language:", d.empty.get_text())
        d.bibles_button.set_active(True)
        spin(lambda: not d.busy)
        self.assertEqual(d.search.get_text(), "French")
        self.assertEqual(d.source_filter.get_selected(), 1)
        self.assertEqual(d.language_choice, "fr")
        d.study_tools_button.set_active(True)
        self.assertEqual(d.search.get_text(), "no such dataset")
        d.reveal_study_resource("step-word-study")
        spin(lambda: d.pages.get_visible_child_name() == "detail")
        self.assertEqual(d.selected_resource().id, "step-word-study")
        self.assertFalse(d._transfer_busy)
        self.assertIs(w.open_library("study"), d)

    def test_success_confirmation_cannot_cover_the_next_resource_action(self) -> None:
        self.window.application_settings.set("library_language", "")
        d = self.window.open_library()
        spin(lambda: not d.busy)
        first = replace(RESOURCE, name="First")
        second = replace(RESOURCE, name="Second")
        d.resources = [first, second]
        d.update_languages()
        spin(lambda: not d._building_rows)
        d.task(
            "Download",
            lambda: None,
            lambda _: None,
            success_text="Installed: First",
            resource=first,
        )
        spin(lambda: not d._transfer_busy)
        self.assertIsNotNone(d._success_toast)
        index = next(i for i, r in enumerate(d.filtered_resources) if r.id == second.id)
        d.open_details(None, index)
        spin()
        self.assertIsNone(d._success_toast)
        self.assertTrue(d.download_button.get_mapped())
        self.assertTrue(d.download_button.get_sensitive())
        # Completion of an older background job in another detail view must
        # not put its confirmation over this resource's now-available action.
        d.task(
            "Download",
            lambda: None,
            lambda _: None,
            success_text="Installed: First",
            resource=first,
        )
        spin(lambda: not d._transfer_busy)
        self.assertIsNone(d._success_toast)
        self.assertFalse(d.status.get_visible())
        self.assertEqual(d._task_errors, {})

    def test_study_metadata_refresh_is_visible_and_does_not_fetch_bible_catalogues(self) -> None:
        d = self.window.open_library("study")
        spin(lambda: not d.busy and not d._building_rows)
        self.assertTrue(d.catalogue_button.get_mapped())
        before = (d.kind.get_selected(), d.language_choice, d.source_filter.get_selected())
        with (
            patch.object(d.session, "refresh_study") as refresh,
            patch("bible.catalogue.catalogue_window.catalogue") as bibles,
        ):
            d.catalogue_button.emit("clicked")
            refresh.assert_called_once_with()
            bibles.assert_not_called()
        # Complete the isolated metadata request through its existing snapshot
        # route, without starting an unrelated network worker in this fixture.
        d.session.publish()
        spin(lambda: not d.busy)
        self.assertEqual(
            before, (d.kind.get_selected(), d.language_choice, d.source_filter.get_selected())
        )

    def test_study_transfer_survives_category_switch_and_cancellation_can_retry(self) -> None:
        w = self.window
        d = w.open_library("study")
        spin(lambda: not d.busy)
        resource = d.study_resources.resource("step-word-study")
        release = threading.Event()
        self.addCleanup(release.set)

        def interrupted(resource: object, progress, installing: object, cancelled) -> None:
            progress(1024, 4096)
            release.wait(3)
            if cancelled():
                raise InterruptedError("Synthetic cancelled download")
            raise OSError("Synthetic connection failure")

        with patch.object(d.study_resources, "install", side_effect=interrupted) as install:
            d.install(resource=resource)
            spin(lambda: d.progress.get_text().startswith("1.0 KiB"))
            task = d._task_id
            d.bibles_button.set_active(True)
            d.study_tools_button.set_active(True)
            self.assertEqual(d._task_id, task)
            self.assertEqual(install.call_count, 1)
            self.assertTrue(d._transfer_busy)
            self.assertTrue(d.cancel_button.get_visible())
            d.cancel_download()
            release.set()
            spin(lambda: not d._transfer_busy)
            self.assertEqual(d._phase, "error")
            self.assertEqual(d._failed_resource, resource.id)
            self.assertTrue(d.status.get_text().startswith(resource.description + ": "))
            self.assertIn("Synthetic cancelled download", d.status.get_tooltip_text())
            self.assertNotIn(resource.id, d.installed_ids())
            d.install(resource=resource)
            spin(lambda: not d._transfer_busy)
            self.assertEqual(install.call_count, 2)
            self.assertNotIn(resource.id, d.installed_ids())
