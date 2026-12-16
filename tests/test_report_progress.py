"""Export progress reports work completed, not elapsed time or retry attempts."""

import threading
import unittest
from concurrent.futures import Future
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from GPXEditor import GPXEditorController, export_prepared_summary
from gpx_pdf_summary import PDFExportCancelled
from map_tile_cache import cache_for
from report_progress import ReportProgress
from test_persistent_tile_cache import image_response
from test_plot_rendering import map_renderer


class ProgressTests(unittest.TestCase):
    def test_map_counts_reset_and_retries_do_not_advance_the_bar(self):
        state = ReportProgress()
        self.assertIsNone(state.snapshot().current)
        state.start_content(2)
        state.finish_unit()
        state.start_map(1, 2, "Overview")
        for event in ("cached", "downloaded", "retry", "revalidated", "unavailable"):
            state.tile(event)
        snapshot = state.snapshot()
        self.assertEqual((snapshot.current, snapshot.total), (1, 4))
        self.assertIn("Map 1/2: 1 cached, 1 downloaded", snapshot.label)
        self.assertIn("1 unavailable", snapshot.label)
        state.finish_unit()
        state.start_map(2, 2, "Track One")
        self.assertEqual(state.snapshot().retry, 0)
        state.finish_unit()
        state.saving()
        self.assertEqual((state.snapshot().current, state.snapshot().total), (3, 4))
        state.saved()
        self.assertEqual(state.snapshot().current, 4)

    def test_export_uses_real_tiles_and_only_reaches_full_after_atomic_save(self):
        extensions = ("pdf", "docx") if find_spec("docx") else ("pdf",)
        for extension in extensions:
            with self.subTest(extension=extension), TemporaryDirectory() as directory:
                root = Path(directory)
                renderer, snapshot = map_renderer(root / "tiles")
                options = replace(snapshot.options, output_format=extension)
                renderer.options = options
                progress = renderer.progress = ReportProgress()
                before_install = []
                from gpx_pdf_summary import os
                real_replace = os.replace
                path = root / f"report.{extension}"

                def install(source, target):
                    if Path(target) == path:
                        before_install.append(progress.snapshot())
                        self.assertIsNone(cache_for(renderer.tile_cache_dir).cleanup(clear=True))
                    return real_replace(source, target)

                with patch("gpx_pdf_summary.os.replace", side_effect=install), \
                     patch("contextily.tile.requests.get", return_value=image_response()) as request:
                    export_prepared_summary(path, replace(snapshot, options=options), renderer,
                                            renderer.cancel, progress, output_format=extension)
                    self.assertGreater(request.call_count, 0)
                self.assertEqual(len(before_install), 1)
                self.assertEqual(before_install[0].current, before_install[0].total - 1)
                self.assertEqual(progress.snapshot().current, progress.snapshot().total)
                self.assertGreater(progress.snapshot().cached, 0)
                self.assertTrue(path.is_file())

                # Another renderer with the same cache and maps needs no requests.
                renderer, _ = map_renderer(root / "tiles")
                renderer.options = options
                progress = renderer.progress = ReportProgress()
                with patch("contextily.tile.requests.get", side_effect=AssertionError("unexpected download")) as request:
                    export_prepared_summary(path, replace(snapshot, options=options), renderer,
                                            renderer.cancel, progress, output_format=extension)
                request.assert_not_called()
                self.assertGreater(progress.snapshot().cached, 0)
                self.assertEqual(progress.snapshot().downloaded, 0)

    def test_table_only_failed_save_and_cancellation_never_report_complete(self):
        with TemporaryDirectory() as directory:
            _, snapshot = map_renderer(directory)
            path = Path(directory) / "report.pdf"
            path.write_bytes(b"previous")
            for cancel, expected in ((True, PDFExportCancelled), (False, OSError)):
                progress = ReportProgress()
                event = threading.Event()
                if cancel:
                    event.set()
                with self.subTest(cancel=cancel), patch("gpx_pdf_summary.os.replace", side_effect=OSError), \
                     patch("contextily.tile.requests.get") as request, self.assertRaises(expected):
                    export_prepared_summary(path, snapshot, None, event, progress, output_format="pdf")
                request.assert_not_called()
                self.assertNotEqual(progress.snapshot().current, progress.snapshot().total)
                self.assertEqual(path.read_bytes(), b"previous")

    def test_appkit_polls_indeterminate_then_determinate_and_hides_failed_bar(self):
        controller = SimpleNamespace(
            pdf_summary_window=object(), pdf_summary_future=Future(), pdf_summary_cancel=threading.Event(),
            pdf_summary_progress=ReportProgress(), pdf_summary_progress_bar=Mock(),
            pdf_summary_export_request=None, pdf_summary_export_button=Mock(),
            pdf_summary_cancel_button=Mock(), pdf_summary_status_label=Mock(), pdf_summary_format_menu=Mock(),
            pdf_summary_browse_button=Mock(), pdf_summary_path_field=Mock(),
        )
        bar = controller.pdf_summary_progress_bar
        bar.isHidden.return_value = True
        poll = GPXEditorController.pollPdfSummary_.callable
        poll(controller, None)
        bar.startAnimation_.assert_called_once_with(None)
        state = controller.pdf_summary_progress
        state.start_content(2)
        state.finish_unit()
        state.start_map(1, 2, "Overview")
        state.tile("cached")
        poll(controller, None)
        bar.setMaxValue_.assert_called_with(4)
        bar.setDoubleValue_.assert_called_with(1)
        self.assertIn("1 cached", controller.pdf_summary_status_label.setStringValue_.call_args.args[0])
        controller.pdf_summary_future.set_exception(OSError("save failed"))
        with patch("GPXEditor.show_alert"):
            poll(controller, None)
        bar.setHidden_.assert_called_with(True)
        bar.setDoubleValue_.assert_called_with(1)
