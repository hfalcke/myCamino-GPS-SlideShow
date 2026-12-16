"""Export help wiring and tooltips, without creating an AppKit application."""

from contextlib import ExitStack
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from cocoa_adventure_export import AdventureExportController, open_export_help
from cocoa_native_menus import MENU_HELP
from help_resources import read_help_document


class ExportHelpTests(unittest.TestCase):
    def test_help_opens_the_right_local_document(self):
        expected = (
            ("diary", ("de-DE",), "Tagebuch-Hilfe", "MYCAMINO_DIARY_HELP_DE.txt"),
            ("export", ("de_AT",), "Export-Hilfe", "MYCAMINO_EXPORT_HELP_DE.txt"),
            ("diary", ("en-GB",), "Diary Help", "MYCAMINO_DIARY_HELP.txt"),
            ("export", ("fr-FR",), "Export Help", "MYCAMINO_EXPORT_HELP.txt"),
        )
        with patch("cocoa_help_document.show_help_document") as show:
            for kind, languages, title, filename in expected:
                with self.subTest(kind=kind, languages=languages):
                    open_export_help(kind, languages)
                    show.assert_called_with(title, filename)
                    contents = read_help_document(filename)
                    for token in ((".docx", "30c", "Etappe", "Stage") if kind == "diary" else
                                  ("Work offline", "Photo DPI", "Split large files", "Insert into Existing Word Report")):
                        self.assertIn(token, contents)

    def test_native_help_actions_and_main_menu_tooltip(self):
        with patch("cocoa_adventure_export.open_export_help") as show:
            AdventureExportController.diaryHelp_.callable(None, None)
            show.assert_called_once_with("diary")
            show.reset_mock()
            AdventureExportController.exportHelp_.callable(None, None)
            show.assert_called_once_with("export")
        self.assertIn("Create a Word diary", MENU_HELP["Diary Export…"])

    def test_advanced_interface_menu_uses_diary_export_label(self):
        import GPSTrackShowGUI

        with ExitStack() as stack:
            for name in ("NSMenu", "NSMenuItem", "NSApp", "add_menu", "install_application_news"):
                stack.enter_context(patch.object(GPSTrackShowGUI, name))
            item = stack.enter_context(patch.object(GPSTrackShowGUI, "menu_item"))
            controller = Mock()
            GPSTrackShowGUI.build_full_gui_menu(controller, Mock())
            item.assert_any_call("Diary Export…", "exportPdfSummary:", controller)

    def test_every_export_view_and_popup_choice_has_a_tooltip(self):
        views, menu_items = [], []

        def view(name="", action=None):
            control = Mock()
            views.append((name, action, control))
            return control

        def popup(*_args):
            control = view("Popup")

            def add(title):
                item = Mock()
                menu_items.append((title, item))
                control.lastItem.return_value = item

            control.addItemWithTitle_.side_effect = add
            return control

        controller = SimpleNamespace(_layout=Mock(), _controls=Mock())
        with ExitStack() as stack:
            def patch_cocoa(name):
                return stack.enter_context(patch(f"cocoa_adventure_export.{name}"))

            patch_cocoa("NSWindow").alloc.return_value.initWithContentRect_styleMask_backing_defer_.return_value = Mock()
            patch_cocoa("NSScrollView")
            patch_cocoa("NSView")
            patch_cocoa("NSImage").imageWithSystemSymbolName_accessibilityDescription_.return_value = None
            button = patch_cocoa("NSButton")
            button.buttonWithTitle_target_action_.side_effect = lambda name, _target, action: view(name, action)
            text = patch_cocoa("NSTextField")
            text.labelWithString_.side_effect = view
            text.alloc.return_value.init.side_effect = lambda: view("Field")
            patch_cocoa("NSProgressIndicator").alloc.return_value.init.side_effect = lambda: view("Progress")
            patch_cocoa("NSPopUpButton").alloc.return_value.initWithFrame_pullsDown_.side_effect = popup
            AdventureExportController._build(controller)

        self.assertGreater(len(views), 50)
        self.assertEqual(len(menu_items), 12)
        for name, _, control in views:
            with self.subTest(view=name):
                self.assertTrue(control.setToolTip_.call_args.args[0].strip())
        for title, item in menu_items:
            with self.subTest(choice=title):
                self.assertTrue(item.setToolTip_.call_args.args[0].strip())
        self.assertIn(("ⓘ", "diaryHelp:"), [(name, action) for name, action, _ in views])
        self.assertIn(("Help", "exportHelp:"), [(name, action) for name, action, _ in views])
