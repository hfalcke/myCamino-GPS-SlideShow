"""Stable raster identity, provider freshness, cleanup, and legacy reuse."""

import io
import json
import os
from pathlib import Path
import pickle
from concurrent.futures import Future
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import contextily as cx
import joblib
import numpy as np
from PIL import Image

from basemap_tile_utils import TileRenderBatch, tolerate_missing_tiles
from interactive_tile_viewport import TileCoordinate, load_tile_png
from map_provider_utils import TileCacheMissError, TileTransferPaused, contextily_provider, contextily_request_timeout, provider_tile_url
from map_tile_cache import CachePreferences, CacheUsage, DAY, GIB, TileCache, cache_in_use, load_preferences, save_preferences, tile_key


OSM = "https://tile.openstreetmap.org/12/123/456.png"
CARTO = "https://maps.geoapify.com/v1/tile/osm-carto/12/123/456.png?apiKey=test-example"
NOW = 1_800_000_000


def image_response(status=200, **headers):
    output = io.BytesIO()
    Image.new("RGB", (16, 16), "blue").save(output, "PNG")
    return Mock(status_code=status, content=output.getvalue(), headers=headers)


class TileCacheTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cache = TileCache(self.root)

    def seed(self, url, when=NOW, **headers):
        with patch("map_tile_cache.time.time", return_value=when):
            self.cache.fetch(url, {}, Mock(return_value=image_response(**headers)))
        path = self.cache._path(tile_key(url))
        if path.exists():
            os.utime(path, (when, when))
        return path

    def legacy(self, url, payload, when=NOW):
        folder = self.cache.legacy / ("1" * 32)
        folder.mkdir(parents=True)
        metadata = folder / "metadata.json"
        metadata.write_text(json.dumps({"input_args": {"tile_url": repr(url),
                                                        "wait": "0", "max_retries": "1", "headers": "{}"}}))
        output = folder / "output.pkl"
        if isinstance(payload, bytes):
            output.write_bytes(payload)
        else:
            joblib.dump(payload, output)
        os.utime(output, (when, when))
        return output

    def test_default_and_local_preferences(self):
        path = self.root / "preferences.json"
        self.assertEqual(load_preferences(path), CachePreferences(5, 0))
        save_preferences(CachePreferences(0, 90), path)
        self.assertEqual(load_preferences(path), CachePreferences(0, 90))
        for value in (float("nan"), float("inf"), -1):
            with self.assertRaises(ValueError):
                CachePreferences(value, 0)

    def test_identity_separates_provider_style_credentials_zoom_and_headers(self):
        urls = [CARTO, CARTO.replace("carto", "bright"), CARTO.replace("example", "other"),
                CARTO.replace("/12/", "/14/"), OSM]
        self.assertEqual(len({tile_key(url) for url in urls}), len(urls))
        self.assertEqual(tile_key(CARTO, {"Accept": "image/png"}), tile_key(CARTO, {"accept": "image/png"}))
        self.assertNotEqual(tile_key(CARTO), tile_key(CARTO, {"Authorization": "Bearer example"}))
        path = self.seed(CARTO)
        self.assertNotIn(b"test-example", path.read_bytes())

    def test_legacy_reused_despite_different_retry_arguments_or_function_marker(self):
        original = np.full((16, 16, 4), 123, dtype=np.uint8)
        legacy = self.legacy(CARTO, original, NOW - 40 * DAY)
        marker = self.cache.legacy / "func_code.py"
        marker.write_text("arbitrary packaged function snapshot")
        notify = Mock()
        with patch("map_tile_cache.time.time", return_value=NOW), \
             patch("contextily.tile.requests.get", side_effect=AssertionError("unexpected network")), \
             tolerate_missing_tiles(cx, cache_dir=self.root, event=notify):
            fetch = cx.tile.memory.cache(cx.tile._fetch_tile)
            actual = fetch(CARTO, 0, 2, {})
        np.testing.assert_array_equal(actual, original)
        notify.assert_called_once_with("cached")
        self.assertTrue(legacy.is_file())
        self.assertEqual(marker.read_text(), "arbitrary packaged function snapshot")
        self.assertTrue(TileCache(self.root).is_fresh(CARTO, now=NOW))

    def test_legacy_non_raster_pickle_is_rejected(self):
        class InvalidRaster:
            def __reduce__(self):
                return (os.system, ("exit 0",))

        self.legacy(CARTO, pickle.dumps(InvalidRaster()))
        request = Mock(return_value=image_response())
        self.cache.fetch(CARTO, {}, request)
        request.assert_called_once()

    def test_interactive_and_report_use_same_entry_and_only_fetch_new_tile(self):
        tile = TileCoordinate(12, 123, 456)
        url = provider_tile_url(contextily_provider(cx, "esri"), tile.x, tile.y, tile.zoom)
        second = provider_tile_url(contextily_provider(cx, "esri"), tile.x + 1, tile.y, tile.zoom)
        notify = Mock()
        with patch("contextily.tile.requests.get", return_value=image_response()) as request, \
             patch("map_tile_cache.schedule_maintenance"):
            load_tile_png(tile, provider="esri", cache_dir=self.root, timeout_seconds=12.)
            with contextily_request_timeout(cx, 12, "esri", max_attempts=3), \
                 tolerate_missing_tiles(cx, cache_dir=self.root, event=notify):
                fetch = cx.tile.memory.cache(cx.tile._fetch_tile)
                fetch(url, 0, 2, {})
                fetch(second, 0, 2, {})
        self.assertEqual([call.args[0] for call in request.call_args_list], [url, second])
        self.assertEqual([call.args[0] for call in notify.call_args_list], ["cached", "downloaded"])

    def test_osm_revalidation_uses_headers_and_is_never_sent_in_cache_only_mode(self):
        self.seed(OSM, **{"Cache-Control": "public, max-age=60", "ETag": '"tile-1"'})
        notify = Mock()
        with patch("map_tile_cache.time.time", return_value=NOW + 61), \
             patch("contextily.tile.requests.get", return_value=image_response(304, **{"Cache-Control": "max-age=90"})) as requester:
            with contextily_request_timeout(cx, 12, "osm", 0, cache_only=True):
                with self.assertRaises(TileCacheMissError):
                    self.cache.fetch(OSM, {}, cx.tile.requests.get)
            requester.assert_not_called()
            with contextily_request_timeout(cx, 12, "osm", 0):
                self.cache.fetch(OSM, {}, cx.tile.requests.get, event=notify)
            self.assertEqual(requester.call_args.kwargs["headers"]["If-None-Match"], '"tile-1"')
            self.assertTrue(self.cache.is_fresh(OSM))
            notify.assert_called_once_with("revalidated")

    def test_one_geoapify_batch_shares_revalidated_pixels_without_extending_freshness(self):
        self.seed(CARTO, **{"Cache-Control": "no-cache", "ETag": '"tile-1"'})
        batch, notify = TileRenderBatch(pages=2), Mock()
        with patch("map_tile_cache.time.time", return_value=NOW + 1), patch(
                "contextily.tile.requests.get", side_effect=lambda *a, **k: image_response(304)) as request:
            for _ in range(3):
                with tolerate_missing_tiles(cx, cache_dir=self.root, event=notify, render_batch=batch):
                    cx.tile.memory.cache(cx.tile._fetch_tile)(CARTO, 0, 2, {})
                batch.finish_page()
            self.assertEqual(request.call_count, 2)
            self.assertFalse(self.cache.is_fresh(CARTO))
        self.assertEqual([call.args[0] for call in notify.call_args_list], ["revalidated", "shared", "revalidated"])

    def test_no_store_tiles_are_not_shared_or_saved_for_a_report(self):
        batch, unstorable = TileRenderBatch(), Mock()
        with patch("contextily.tile.requests.get", side_effect=lambda *a, **k: image_response(
                **{"Cache-Control": "no-store"})) as request:
            with tolerate_missing_tiles(cx, cache_dir=self.root, render_batch=batch, on_unstorable=unstorable):
                load = cx.tile.memory.cache(cx.tile._fetch_tile)
                load(CARTO, 0, 2, {})
                load(CARTO, 0, 2, {})
            self.assertEqual(request.call_count, 2)
        self.assertEqual(unstorable.call_count, 2)
        self.assertFalse(self.cache.is_fresh(CARTO))

    def test_offline_stale_reuse_is_limited_to_provider_permission(self):
        request = Mock(side_effect=TileTransferPaused("connection lost"))
        for policy, age, allowed in (
            ("max-age=60, stale-if-error=120", 90, True),
            ("max-age=60, stale-if-error=120", 181, False),
            ("max-age=60, stale-if-error=120, must-revalidate", 90, False),
            ("max-age=60", 90, False),
        ):
            with self.subTest(policy=policy, age=age):
                self.cache._path(tile_key(CARTO)).unlink(missing_ok=True)
                path = self.seed(CARTO, **{"Cache-Control": policy})
                previous = path.read_bytes()
                notify = Mock()
                request.reset_mock()
                with patch("map_tile_cache.time.time", return_value=NOW + age):
                    if allowed:
                        self.cache.fetch(CARTO, {}, request, use_stale_on_error="offline", event=notify)
                        request.assert_not_called()
                        notify.assert_called_once_with("stale")
                    else:
                        with self.assertRaises(TileTransferPaused):
                            self.cache.fetch(CARTO, {}, request, use_stale_on_error="offline", event=notify)
                        notify.assert_not_called()
                self.assertEqual(path.read_bytes(), previous)

    def test_offline_distinguishes_expired_tiles_from_misses_without_http(self):
        self.seed(CARTO, **{"Cache-Control": "public, max-age=60", "ETag": '"tile-1"'})
        with patch("map_tile_cache.time.time", return_value=NOW + 61), \
             patch("contextily.tile.requests.get") as request, \
             contextily_request_timeout(cx, 12, "geoapify", cache_only=True):
            with self.assertRaisesRegex(TileCacheMissError, "requires online revalidation"):
                self.cache.fetch(CARTO, {}, cx.tile.requests.get, use_stale_on_error="offline")
            with self.assertRaisesRegex(TileCacheMissError, "missing from the cache"):
                self.cache.fetch(CARTO.replace("/12/", "/14/"), {}, cx.tile.requests.get,
                                 use_stale_on_error="offline")
            request.assert_not_called()

    def test_public_osm_fallback_retention_and_no_store(self):
        osm = self.seed(OSM)
        no_store = self.seed(CARTO, **{"Cache-Control": "no-store"})
        self.assertFalse(no_store.exists())
        self.assertEqual(self.cache.cleanup(CachePreferences(0, 1), clear=True, now=NOW + 6 * DAY), 0)
        self.assertTrue(osm.exists())
        self.assertTrue(self.cache.is_fresh(OSM, now=NOW + 6 * DAY))
        self.assertFalse(self.cache.is_fresh(OSM, now=NOW + 7 * DAY))
        self.assertGreater(self.cache.cleanup(CachePreferences(0, 1), clear=True, now=NOW + 7 * DAY), 0)

    def test_interactive_worker_returns_provider_expiry(self):
        with patch("map_tile_cache.time.time", return_value=NOW), \
             patch("contextily.tile.requests.get", return_value=image_response(**{"Cache-Control": "max-age=90"})), \
             patch("map_tile_cache.schedule_maintenance"):
            png, expires = load_tile_png(TileCoordinate(12, 123, 456), provider="osm", cache_dir=self.root,
                                         timeout_seconds=12., with_freshness=True)
        self.assertTrue(png.startswith(b"\x89PNG"))
        self.assertEqual(expires, NOW + 90)

    def test_interactive_disk_pass_reads_fresh_bytes_without_cleanup_lock_or_http(self):
        path = self.seed(OSM, **{"Cache-Control": "max-age=90"})
        metadata, expected = self.cache._read(path)
        tile = TileCoordinate(12, 123, 456)
        with patch("map_tile_cache.time.time", return_value=NOW + 20), \
             patch("map_tile_cache.cache_in_use", side_effect=AssertionError("unexpected lease")), \
             patch("contextily.tile.requests.get", side_effect=AssertionError("unexpected HTTP")), \
             patch("map_tile_cache.schedule_maintenance", side_effect=AssertionError("unexpected cleanup")):
            result = load_tile_png(tile, provider="osm", cache_dir=self.root, timeout_seconds=12.,
                                   with_freshness=True, cache_probe=True)
        self.assertEqual(result, (expected, metadata["fresh_until"]))
        with patch("map_tile_cache.time.time", return_value=NOW + 91):
            self.assertIsNone(self.cache.read_fresh_raster(OSM))
        with patch("map_tile_cache.time.time", return_value=NOW + 20):
            self.cache._write(path, metadata, b"not an image")
            self.assertIsNone(self.cache.read_fresh_raster(OSM))

    def test_size_cap_evicts_lru_but_age_is_based_on_fetch(self):
        a = self.seed(CARTO, NOW - 30 * DAY)
        b = self.seed(CARTO + "&variant=2", NOW - DAY)
        os.utime(a, (NOW, NOW))
        self.assertEqual(self.cache.cleanup(CachePreferences(0, 0), now=NOW), 0)
        self.cache.cleanup(CachePreferences(a.stat().st_size / GIB, 0), now=NOW)
        self.assertTrue(a.exists())
        self.assertFalse(b.exists())
        self.cache.cleanup(CachePreferences(0, 10), now=NOW)
        self.assertFalse(a.exists())

    def test_clear_waits_for_active_work_and_never_touches_outputs(self):
        tile = self.seed(CARTO)
        report = self.root / "report.pdf"
        report.write_bytes(b"untouched")
        with cache_in_use(self.root):
            self.assertIsNone(self.cache.cleanup(clear=True, now=NOW))
            self.assertTrue(tile.exists())
        self.assertGreater(self.cache.cleanup(clear=True, now=NOW), 0)
        self.assertFalse(tile.exists())
        self.assertEqual(report.read_bytes(), b"untouched")


class TileCacheSettingsTests(unittest.TestCase):
    def test_usage_is_confirmed_before_queueing_clear(self):
        from cocoa_parameter_editor import CocoaParameterEditor

        for result in (1000, 1001):
            with self.subTest(result=result), patch("cocoa_parameter_editor.NSAlert") as alerts:
                alert = alerts.alloc.return_value.init.return_value
                alert.runModal.return_value = result
                usage = Future()
                usage.set_result(CacheUsage(3 * GIB, 2 * GIB))
                controller = SimpleNamespace(
                    tile_cache_future=(usage, False, False), tile_cache_pending_clear=False,
                    tile_cache_timer=Mock(), window=Mock(), current_section="Map Service",
                    _show_tile_cache_usage=Mock(), _start_tile_cache_task=Mock(),
                )
                CocoaParameterEditor.clearTileCache_.callable(controller, None)
                controller._start_tile_cache_task.assert_not_called()
                CocoaParameterEditor.pollTileCache_.callable(controller, None)
                self.assertIn("2,048.0 MiB", alert.setInformativeText_.call_args.args[0])
                if result == 1000:
                    controller._start_tile_cache_task.assert_called_once_with(clear=True)
                else:
                    controller._start_tile_cache_task.assert_not_called()

    def test_confirmed_clear_retries_after_active_render(self):
        from cocoa_parameter_editor import CocoaParameterEditor

        clear_attempt = Future()
        clear_attempt.set_result(None)
        controller = SimpleNamespace(
            tile_cache_future=(clear_attempt, True, False), tile_cache_pending_clear=False,
            tile_cache_timer=Mock(), tile_cache_label=Mock(), _start_tile_cache_task=Mock(),
        )
        with patch("cocoa_parameter_editor.NSTimer") as timer:
            CocoaParameterEditor.pollTileCache_.callable(controller, None)
            self.assertTrue(controller.tile_cache_pending_clear)
            self.assertIn("queued", controller.tile_cache_label.setStringValue_.call_args.args[0])
            timer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_.assert_called_once()
        CocoaParameterEditor.pollTileCache_.callable(controller, None)
        controller._start_tile_cache_task.assert_called_once_with(clear=True)
