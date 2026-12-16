import json
import unittest
from concurrent.futures import Future
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from AppKit import (
    NSEventModifierFlagCommand, NSEventModifierFlagControl, NSEventTypeKeyDown,
    NSEventTypeLeftMouseDown, NSEventTypeRightMouseDown, NSMakePoint, NSMakeRect,
)

from cocoa_media_viewer import CocoaMediaViewer, MediaViewerWindow
from control_preview_cache import ThumbnailMemoryCache
from filename_matching import filename_comparison_key
from media_viewer_loading import load_viewer_image, load_viewer_metadata, neighbor_indexes, viewer_sort_order
from plot_metadata_utils import media_sidecar_path


class MediaViewerLoadingTests(unittest.TestCase):
    def test_sidecar_signature_reuses_fields_until_the_file_changes(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "photo.jpg"
            sidecar = media_sidecar_path(path)
            self.assertEqual(load_viewer_metadata(path)[1].short_place, "")
            sidecar.write_text(json.dumps({"source_filename": path.name, "place": "Toul"}))
            first = load_viewer_metadata(path)
            with patch("media_viewer_loading.read_media_viewer_sidecar", side_effect=AssertionError("cached")):
                self.assertIs(load_viewer_metadata(path, first), first)
            sidecar.write_text(json.dumps({"source_filename": path.name, "place": "Corcubion"}))
            self.assertEqual(load_viewer_metadata(path, first)[1].short_place, "Corcubion")

    def test_raster_is_cached_by_signature_without_writing_a_preview(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "photo.jpg"
            path.write_bytes(b"fixture")
            with patch("media_viewer_loading.decode_media_preview", return_value=object()) as decode:
                cached = load_viewer_image(path, 1024)
                self.assertIs(load_viewer_image(path, 1024, cached), cached)
            decode.assert_called_once_with(path, 1024)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_prefetch_follows_direction_and_keeps_current_first(self):
        self.assertEqual(neighbor_indexes(0, 6, 1), (0, 1, 2, 5))
        self.assertEqual(neighbor_indexes(0, 6, -1), (0, 5, 4, 1))
        self.assertEqual(neighbor_indexes(1, 2, 1), (1, 0))

    def test_obsolete_results_cannot_replace_the_current_photo_or_metadata(self):
        path = Path("/photo.jpg")
        image, meta = Future(), Future()
        image.set_result((None, object()))
        meta.set_result((None, object()))
        viewer = SimpleNamespace(
            items=({"path": path},), item={"path": path}, dimension=1024, session=2,
            jobs={"image": (2, (Path("/previous.jpg"), 1024), image), "metadata": (1, path, meta)},
            checked={"image": set(), "metadata": set()}, checked_at={"image": {}, "metadata": {}},
            previews=Mock(), image_cache=ThumbnailMemoryCache(8), metadata_cache=ThumbnailMemoryCache(8),
            timer=Mock(), resize_due=None, selection_due=None, video_due=None, sort_job=None, hint_until=0,
            _apply_image=Mock(), _update_title=Mock(), _schedule_work=Mock(),
        )
        from queue import Empty
        viewer.previews.get_nowait.side_effect = Empty
        CocoaMediaViewer.pollViewer_.callable(viewer, viewer.timer)
        viewer._apply_image.assert_not_called()
        viewer._update_title.assert_not_called()
        self.assertIsNone(viewer.metadata_cache.get(path))

    def test_date_sort_preserves_duplicate_occurrences_and_places_unknown_last(self):
        from datetime import datetime
        time = datetime.fromisoformat("2026-08-08T01:00:00+00:00")
        rows = ({"path": Path("/z.jpg")}, {"path": Path("/a.jpg"), "sort_datetime": time},
                {"path": Path("/a.jpg"), "sort_datetime": time})
        with patch("media_viewer_loading.load_viewer_metadata", return_value=(None, SimpleNamespace(when=None))):
            self.assertEqual(viewer_sort_order(rows, True), (1, 2, 0))

    def test_control_open_is_lazy_and_selects_the_authored_occurrence(self):
        from GPSTrackShowGUI import GPXTrackerController
        rows = [{"type": "IMG", "name": "photo.jpg"}, {"type": "IMG", "name": "photo.jpg"}]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "photo.jpg"
            path.touch()
            controller = SimpleNamespace(control_table_rows=rows, control_table_path=path.with_suffix(".lst"),
                                         resolve_control_row_path=lambda row: path)
            with patch("GPSTrackShowGUI.validate_media_sidecar", side_effect=AssertionError("unexpected sidecar read")):
                items = GPXTrackerController.control_media_items(controller)
            viewer = Mock()
            controller.adventure_media_viewer = lambda: viewer
            controller._select_control_table_indexes = Mock()
            controller._scroll_control_table_model_row_to_visible = Mock()
            with patch("GPSTrackShowGUI.NSApp"):
                GPXTrackerController.show_media_viewer_item(controller, 1, control_items=items)
            args, kwargs = viewer.show_items.call_args
            self.assertEqual(args[1], 1)
            self.assertFalse(kwargs["sortable"])
            kwargs["selection_callback"](args[0][1])
            controller._select_control_table_indexes.assert_called_once_with([1])

    def test_context_menu_lists_commands_and_only_offers_sorting_for_sortable_sources(self):
        image = {"path": Path("/first.jpg")}
        video = {"path": Path("/second.mov")}
        viewer = SimpleNamespace(items=(image, video), item=video, player=Mock(), sortable=True,
                                 sort_by_date=False, show_info=True, show_help=False)
        viewer._is_video = lambda item: CocoaMediaViewer._is_video(viewer, item)
        viewer.player.rate.return_value = 1

        def commands():
            with (patch("cocoa_media_viewer.NSMenu"), patch("cocoa_media_viewer.NSMenuItem") as native):
                make = native.alloc.return_value.initWithTitle_action_keyEquivalent_
                CocoaMediaViewer.context_menu(viewer)
                return {args[1]: args[0] for args, _ in make.call_args_list}

        self.assertEqual(commands(), {
            "previous:": "Previous (Left / Up)", "next:": "Next (Right / Down)",
            "playPauseVideo:": "Pause Video (Space / Return)", "openExternally:": "Open Externally",
            "revealInFinder:": "Reveal in Finder (f)", "toggleDetails:": "Hide Details (i)",
            "toggleSort:": "Sort by Date (s)", "toggleHelp:": "Show Help (h)", "close:": "Close (q / Esc)",
        })
        viewer.item, viewer.sortable = image, False
        self.assertNotIn("toggleSort:", commands())
        self.assertNotIn("playPauseVideo:", commands())
        with patch("cocoa_media_viewer.NSMenu"), patch("cocoa_media_viewer.NSMenuItem") as native:
            make = native.alloc.return_value.initWithTitle_action_keyEquivalent_
            actions = {}
            make.side_effect = lambda _title, action, _key: actions.setdefault(action, Mock())
            viewer.items = (image,)
            CocoaMediaViewer.context_menu(viewer)
            for name in ("previous:", "next:"):
                actions[name].setEnabled_.assert_called_once_with(False)

    def test_reveal_selects_the_current_media_file_and_does_not_open_it(self):
        viewer = SimpleNamespace(item={"path": Path("/Tour/Cologne/Br\u00fchl #2.mov")})
        with patch("cocoa_media_viewer.NSWorkspace") as workspace:
            finder = workspace.sharedWorkspace.return_value
            CocoaMediaViewer.revealInFinder_.callable(viewer, None)
            urls, = finder.activateFileViewerSelectingURLs_.call_args.args
            self.assertEqual([filename_comparison_key(url.path()) for url in urls],
                             [filename_comparison_key(viewer.item["path"])])
            finder.openFile_.assert_not_called()
            viewer.item = None
            finder.reset_mock()
            CocoaMediaViewer.revealInFinder_.callable(viewer, None)
            finder.activateFileViewerSelectingURLs_.assert_not_called()

    def test_window_handles_context_click_and_f_even_outside_the_key_view(self):
        content = Mock()
        content.convertPoint_fromView_.return_value = NSMakePoint(10, 10)
        content.bounds.return_value = NSMakeRect(0, 0, 300, 240)
        window = SimpleNamespace(contentView=lambda: content, controller=Mock())
        event = Mock()
        event.type.return_value = NSEventTypeRightMouseDown
        event.modifierFlags.return_value = 0
        with patch("cocoa_media_viewer.NSMenu") as native:
            self.assertTrue(MediaViewerWindow.handle_media_event(window, event))
            native.popUpContextMenu_withEvent_forView_.assert_called_once_with(
                window.controller.context_menu.return_value, event, content)
            native.reset_mock()
            event.type.return_value = NSEventTypeLeftMouseDown
            event.modifierFlags.return_value = NSEventModifierFlagControl
            self.assertTrue(MediaViewerWindow.handle_media_event(window, event))
            native.popUpContextMenu_withEvent_forView_.assert_called_once()
            content.convertPoint_fromView_.return_value = NSMakePoint(10, 250)
            native.reset_mock()
            self.assertFalse(MediaViewerWindow.handle_media_event(window, event))
            native.popUpContextMenu_withEvent_forView_.assert_not_called()
        event.type.return_value = NSEventTypeKeyDown
        event.charactersIgnoringModifiers.return_value = "f"
        event.modifierFlags.return_value = NSEventModifierFlagCommand
        self.assertFalse(MediaViewerWindow.handle_media_event(window, event))
        window.controller.revealInFinder_.assert_not_called()
        event.modifierFlags.return_value = 0
        self.assertTrue(MediaViewerWindow.handle_media_event(window, event))
        window.controller.revealInFinder_.assert_called_once_with(None)
