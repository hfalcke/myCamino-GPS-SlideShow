import os
import shutil
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
from unittest.mock import patch

import numpy as np

from adventure_parameters import effective_map_source, normalize_parameters
from adventure_report import AdventureReportOptions, refresh_report_snapshots
from gpx_pdf_summary import PDFExportCancelled
from map_provider_utils import provider_display_name
from report_map_snapshots import ReportMapSnapshots
from report_progress import ReportProgress
from test_persistent_tile_cache import image_response
from test_plot_rendering import map_renderer


class SharedMapSourceTests(unittest.TestCase):
    def test_inheritance_and_legacy_explicit_style(self):
        stored = {"maps.output_provider": "geoapify", "maps.interactive_provider": "output",
                  "pdf.map_provider": "output", "pdf.geoapify_style": "osm-carto"}
        legacy = normalize_parameters(stored)
        self.assertEqual(effective_map_source(legacy, "report"), ("geoapify", "osm-carto"))
        self.assertEqual(effective_map_source(legacy, "interactive"), ("geoapify", "osm-bright"))
        stored["maps.output_geoapify_style"] = "osm-carto"
        for use in ("interactive", "slideshow", "report"):
            self.assertEqual(effective_map_source(normalize_parameters(stored), use), ("geoapify", "osm-carto"))
        stored["maps.interactive_provider"] = "osm"
        self.assertEqual(effective_map_source(normalize_parameters(stored), "interactive")[0], "osm")


class MapSnapshotTests(unittest.TestCase):
    def test_first_complete_snapshot_survives_and_respects_style_extent_geometry_and_detail(self):
        with TemporaryDirectory() as directory:
            store = ReportMapSnapshots(directory)
            extent = dict(min_x=10, max_x=90, min_y=10, max_y=90)
            raster = np.full((100, 100, 3), 77, dtype=np.uint8)
            request = ("osm-carto", extent, ["track"], (75, 75), 13)
            store.save(*request, raster, (0, 100, 0, 100), "Map credit")
            store.save(*request, raster + 1, (0, 100, 0, 100), "Map credit")
            image, credit, date, refreshed = store.load(*request)
            self.assertEqual(image.shape, (80, 80, 3))
            self.assertTrue(np.all(image == 77))
            self.assertEqual(credit, "Map credit")
            self.assertTrue(date)
            self.assertFalse(refreshed)
            for index, value in ((0, "osm-bright"), (1, dict(extent, max_x=91)), (2, ["edited"]),
                                 (3, (76, 75)), (4, 14)):
                other = list(request)
                other[index] = value
                self.assertIsNone(store.load(*other))

    def test_export_reuses_map_offline_and_refresh_rolls_back_on_cancellation(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"MYCAMINO_GEOAPIFY_API_KEY": "test-key"}):
            root = Path(directory)
            tile_root = root / "tiles"
            store = ReportMapSnapshots(root / ".mycamino" / "map-snapshots")

            def setup(offline=False):
                renderer, _ = map_renderer(tile_root, pdf_provider="geoapify", geoapify_style="osm-carto",
                                           progress=ReportProgress())
                renderer.map_snapshots = store
                renderer.options = replace(renderer.options, work_offline=offline, include_overview=False)
                renderer.map_work_offline = offline
                return renderer

            def draw(renderer):
                figure = renderer.map_figure("track", renderer.tracks, "Test")
                try:
                    self.assertIn("Powered by Geoapify", " ".join(
                        text.get_text() for axis in figure.axes for text in axis.texts))
                finally:
                    figure.clear()

            with patch("contextily.tile.requests.get", side_effect=lambda *a, **k: image_response()) as request:
                draw(setup())
                self.assertGreater(request.call_count, 0)
            [saved] = store.directory.glob("*.png")
            original = saved.read_bytes()
            shutil.rmtree(tile_root)
            with patch("contextily.tile.requests.get", side_effect=AssertionError("network")) as request:
                draw(setup(offline=True))
                request.assert_not_called()
            renderer = setup()
            options = AdventureReportOptions(renderer.options, document_dpi=72, map_dpi=72)
            cancelled = Event()
            cancelled.set()
            with self.assertRaises(PDFExportCancelled):
                refresh_report_snapshots(renderer, options, cancelled, ReportProgress())
            self.assertEqual(saved.read_bytes(), original)
            with patch("contextily.tile.requests.get", side_effect=lambda *a, **k: image_response()):
                self.assertEqual(refresh_report_snapshots(setup(), options, Event(), ReportProgress()), 1)
            self.assertNotEqual(saved.read_bytes(), original)

    def test_existing_slideshow_background_is_adopted_before_tile_access(self):
        import json
        from PIL import Image
        from gpx_processing import processed_track_geometry_fingerprint
        from plot_rendering import new_figure

        with TemporaryDirectory() as directory:
            root = Path(directory)
            renderer, _ = map_renderer(root / "tiles", pdf_provider="geoapify", progress=ReportProgress())
            renderer.background_directories = (root,)
            renderer.map_snapshots = ReportMapSnapshots(root / "snapshots")
            image = root / "stage-first.png"
            Image.new("RGB", (200, 200), "blue").save(image)
            fingerprint = processed_track_geometry_fingerprint(renderer.processed_track(renderer.tracks[0]))
            extent = dict(min_x=20, max_x=80, min_y=20, max_y=80)
            image.with_suffix(".json").write_text(json.dumps({
                "background_only": True, "map_content_version": 6,
                "basemap": provider_display_name("geoapify"), "map_attribution": "Geoapify",
                "effective_zoom": 15, "source_track_geometry_fingerprints": [fingerprint],
                "extent_mercator": dict(min_x=0, max_x=100, min_y=0, max_y=100),
                "axes_box_fraction": dict(left=0, bottom=0, width=1, height=1),
            }))
            for use in range(2):
                fig = new_figure()
                try:
                    ax = fig.add_subplot()
                    self.assertTrue(renderer.reuse_pdf_background(ax, "track", renderer.tracks, extent, (110, 110), 14))
                    self.assertEqual(len(ax.images), 1)
                finally:
                    fig.clear()
                if use == 0:
                    image.unlink()
            self.assertEqual(len(tuple(renderer.map_snapshots.directory.glob("*.png"))), 1)

    def test_explicit_offline_pause_never_sends_http_until_resumed(self):
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"MYCAMINO_GEOAPIFY_API_KEY": "test-key"}):
            renderer, _ = map_renderer(directory, pdf_provider="geoapify", progress=ReportProgress())
            renderer.map_work_offline = renderer.map_pause_on_transfer_failure = True
            outcomes = []

            def export():
                try:
                    figure = renderer.map_figure("track", renderer.tracks, "Test")
                    figure.clear()
                    outcomes.append("completed")
                except Exception as exc:
                    outcomes.append(exc)

            with patch("contextily.tile.requests.get", side_effect=lambda *a, **k: image_response()) as request:
                worker = Thread(target=export)
                worker.start()
                try:
                    expires = monotonic() + 5
                    while worker.is_alive() and not renderer.progress.snapshot().retry_available and monotonic() < expires:
                        sleep(.01)
                    state = renderer.progress.snapshot()
                    self.assertTrue(state.retry_available)
                    self.assertIn("missing from the cache", state.label)
                    request.assert_not_called()
                    renderer.map_retry_requested.set()
                    worker.join(5)
                    self.assertEqual(outcomes, ["completed"])
                    self.assertGreater(request.call_count, 0)
                finally:
                    renderer.cancel.set()
                    worker.join(5)

    def test_install_failure_keeps_the_previous_snapshot_set(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            store = ReportMapSnapshots(root / "snapshots")
            store.directory.mkdir()
            staging = root / "staging"
            staging.mkdir()
            for name in ("a.png", "b.png"):
                (store.directory / name).write_bytes(b"previous")
                (staging / name).write_bytes(b"replacement")
            real = os.replace

            def failing_replace(source, target):
                if Path(source) == staging / "b.png":
                    raise OSError("disk full")
                return real(source, target)

            with patch("report_map_snapshots.os.replace", side_effect=failing_replace), self.assertRaises(OSError):
                store.install_refresh(staging)
            self.assertEqual([(store.directory / name).read_bytes() for name in ("a.png", "b.png")],
                             [b"previous", b"previous"])


if __name__ == "__main__":
    unittest.main()
