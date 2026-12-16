import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from plot_metadata_utils import legacy_media_sidecar_path, media_sidecar_path, media_viewer_title


class MediaViewerTitleTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "IMG_4104.jpg"
        self.base = "Media 1/2 - IMG_4104.jpg"

    def write_sidecar(self, data, *, legacy=False):
        sidecar = legacy_media_sidecar_path(self.path) if legacy else media_sidecar_path(self.path)
        sidecar.write_text(json.dumps({"source_filename": self.path.name, **data}), encoding="utf-8")
        return sidecar

    def title(self):
        return media_viewer_title("Media", self.path, 0, 2)

    def test_prefers_locality_and_formats_time(self):
        self.write_sidecar({
            "datetime_iso": "2026-08-08T14:35:12",
            "place": "Long address, Galicia, Spain",
            "place_details": {"locality": "Corcubi\N{LATIN SMALL LETTER O WITH ACUTE}n"},
        })
        self.assertEqual(self.title(), "Media 1/2 · IMG_4104.jpg · 08.08.2026 14:35 · Corcubión")

    def test_omits_fields_independently(self):
        for data, suffix in (
            ({"datetime_iso": "not a time", "place": "Toul (Grand Est), France"}, "Toul"),
            ({"datetime_iso": "2026-08-08", "place": "kein Ort"}, "08.08.2026"),
            ({"datetime_iso": "2026-08-08T14:35:00", "place": ["malformed"]}, "08.08.2026 14:35"),
        ):
            with self.subTest(data=data):
                self.write_sidecar(data)
                self.assertEqual(self.title(), f"Media 1/2 · IMG_4104.jpg · {suffix}")

    def test_offset_timestamp_uses_viewer_local_time(self):
        value = "2026-08-08T23:55:00-10:00"
        self.write_sidecar({"datetime_iso": value})
        local = datetime.fromisoformat(value).astimezone().strftime("%d.%m.%Y %H:%M")
        self.assertEqual(self.title(), f"Media 1/2 · IMG_4104.jpg · {local}")

    def test_falls_back_to_original_when_metadata_unusable(self):
        self.assertEqual(self.title(), self.base)
        sidecar = self.write_sidecar({"latitude": 42, "longitude": -8})
        self.assertEqual(self.title(), self.base)
        sidecar.write_text("{", encoding="utf-8")
        self.assertEqual(self.title(), self.base)
        self.write_sidecar({"source_filename": "IMG_4104.mov", "place": "Wrong file"})
        self.assertEqual(self.title(), self.base)

    def test_legacy_sidecar_must_identify_the_same_file(self):
        self.write_sidecar({"place": "Toul"}, legacy=True)
        self.assertTrue(self.title().endswith(" · Toul"))
        self.write_sidecar({"source_filename": "IMG_4104.mov", "place": "Wrong file"}, legacy=True)
        self.assertEqual(self.title(), self.base)

    def test_shared_viewer_replaces_title_without_reading_sidecar(self):
        from cocoa_media_viewer import CocoaMediaViewer
        from media_viewer_loading import load_viewer_metadata

        self.write_sidecar({"place": "Toul"})
        paths = [self.path, self.path.with_name("next.jpg")]
        meta = load_viewer_metadata(self.path)[1]
        viewer = SimpleNamespace(items=[{"path": path} for path in paths], index=0,
                                 window=Mock(), prefix="Media")
        with patch("builtins.open", side_effect=AssertionError("unexpected title I/O")):
            for index in (0, 1, 0):
                viewer.index = index
                viewer.item = viewer.items[index]
                viewer.metadata = meta if index == 0 else None
                CocoaMediaViewer._update_title(viewer)
                expected = "Media 1/2 · IMG_4104.jpg · Toul" if index == 0 else "Media 2/2 - next.jpg"
                viewer.window.setTitle_.assert_called_with(expected)
