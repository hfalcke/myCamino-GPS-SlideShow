import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

from GPXEditor import GPXEditorController, TrackRecord, qname, track_info_heading
from gpx_pdf_summary import SummaryOptions, SummarySnapshot, summary_aggregates, summary_rows, summary_track
from gpx_processing import processing_input_fingerprint, semantic_track_fingerprint
from gpx_tracks_table import refresh_saved_track_flags
from slideshow_stages import filter_hidden_track_lines, stage_statistics, track_context_line
from track_types import editor_extension, track_contributes, track_ids


def new_track(identity, **attributes):
    element = ET.Element(qname("trk"))
    ET.SubElement(element, qname("name")).text = "Walk"
    editor_extension(element, create=True).attrib.update(attributes)
    return TrackRecord(identity, element)


class CountVisibilityTests(unittest.TestCase):
    def test_legacy_flags_and_roundtrip_do_not_affect_fingerprints(self):
        formerly_hidden = new_track(12, hidden="yes")
        self.assertEqual((formerly_hidden.hidden, formerly_hidden.count), (False, False))
        counted = new_track(13, hidden="no")
        self.assertTrue(track_contributes(counted))
        fingerprints = (processing_input_fingerprint(counted.element), semantic_track_fingerprint(counted.element))
        for hidden in (False, True):
            for count in (False, True):
                counted.set_hidden(hidden)
                counted.set_count(count)
                restored = TrackRecord(counted.nr, ET.fromstring(ET.tostring(counted.element)))
                self.assertEqual((restored.hidden, restored.count), (hidden, count))
                self.assertEqual(track_contributes(restored), not hidden and count)
                self.assertEqual((processing_input_fingerprint(restored.element),
                                  semantic_track_fingerprint(restored.element)), fingerprints)

    def test_count_is_one_undo_without_changing_visibility(self):
        first, second = new_track(2), new_track(4)
        second.set_hidden(True)
        controller = SimpleNamespace(tracks=[first, second], undo_stack=[], redo_stack=[],
                                     mark_visibility_changed=Mock())
        controller.push_visibility_undo = lambda *args: GPXEditorController.push_visibility_undo(controller, *args)
        controller.apply_count_states = lambda *args: GPXEditorController.apply_count_states(controller, *args)
        GPXEditorController.change_track_counts(controller, controller.tracks, False)
        self.assertEqual((first.count, second.count, second.hidden), (False, False, True))
        self.assertEqual(len(controller.undo_stack), 1)
        entry = controller.undo_stack[-1]
        self.assertEqual(entry.field, "count")
        controller.apply_count_states(entry.before, "Undo")
        self.assertEqual((first.count, second.count, second.hidden), (True, True, True))
        controller.apply_count_states(entry.after, "Redo")
        self.assertEqual(controller.mark_visibility_changed.call_count, 3)

    def test_track_info_uses_the_table_id_including_hidden_siblings(self):
        one, two = new_track(2, order_number="18", stage_number="14"), new_track(3, order_number="17", stage_number="14")
        two.set_hidden(True)
        for tracks in ([one, two], [two, one]):
            self.assertEqual(track_info_heading(one, track_ids(tracks)[one.nr]), "Order #18 \N{MIDDLE DOT} Track ID 14b: Walk")
        one.set_order_number(None)
        one.set_stage_number(None)
        self.assertEqual(track_info_heading(one, track_ids([one, two])[one.nr]), "Walk")

    def test_report_and_stage_statistics_use_only_shown_counted_tracks(self):
        records = [new_track(i + 1) for i in range(4)]
        for track, (hidden, count) in zip(records, ((False, True), (False, False), (True, True), (True, False))):
            track.set_hidden(hidden)
            track.set_count(count)
            track.metrics = {"length_km": 10.0 * track.nr}
            track.metrics_dirty = False
        snapshot = SummarySnapshot("Trip", tuple(summary_track(track, track.nr) for track in records),
                                   SummaryOptions(columns=("count", "length", "sum")))
        self.assertEqual(summary_aggregates(snapshot.tracks)[1]["length"], 10)
        self.assertEqual([row.cells for row in summary_rows(snapshot)[:2]], [("yes", "10.0", "10.0"), ("no", "20.0", "10.0")])
        rows = [dict(internal_id=t.nr, hidden=t.hidden, count=t.count, length_km=t.metrics["length_km"])
                for t in records]
        self.assertEqual(stage_statistics(rows)["track_length_km"], 10)
        lines = ["#Map: day.png", track_context_line(2), "shown.jpg", track_context_line(3), "hidden.jpg"]
        self.assertIn("shown.jpg", filter_hidden_track_lines(lines, rows))
        self.assertNotIn("hidden.jpg", filter_hidden_track_lines(lines, rows))
        self.assertEqual(filter_hidden_track_lines(lines, rows, include_hidden=True), lines)

    def test_legacy_map_ownership_does_not_guess_at_photo_ownership(self):
        rows = [{"internal_id": 7, "track_plot_image_filename": "day.png", "hidden": True, "count": True}]
        lines = ["#Map: day.png", "#Map: other.png", "ambiguous.jpg"]
        self.assertEqual(filter_hidden_track_lines(lines, rows)[1:], lines[1:])
        self.assertNotEqual(filter_hidden_track_lines(lines, rows)[0], lines[0])

    def test_single_legacy_map_excludes_its_media_without_crossing_a_date_boundary(self):
        rows = [{"internal_id": 7, "track_plot_image_filename": "day.png", "hidden": True, "count": True}]
        lines = ["#Date: 2020-06-01", "#Map: day.png", "a.jpg", "#Date: 2020-06-02", "unassigned.jpg"]
        result = filter_hidden_track_lines(lines, rows)
        self.assertNotIn("a.jpg", result)
        self.assertEqual(result[-2:], lines[-2:])
        self.assertEqual(filter_hidden_track_lines(lines, rows, include_hidden=True), lines)

    def test_metadata_refresh_updates_totals_without_rendering_or_reading_points(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "trip-summary.json"
            path.write_text(json.dumps({"tracks": [{"internal_id": 1, "length_km": 10}, {"internal_id": 2, "length_km": 5}],
                                        "stages": [{"stage_member_ids": [1, 2]}]}))
            with patch("gpx_tracks_table.render_track_plot", side_effect=AssertionError("render")):
                self.assertTrue(refresh_saved_track_flags(path, {1: (False, False), 2: (False, True)}))
            result = json.loads(path.read_text())
            self.assertEqual([row["kumulativ_km"] for row in result["tracks"]], [0, 5])
            self.assertEqual(result["stages"][0]["stage_statistics"]["track_length_km"], 5)


if __name__ == "__main__":
    unittest.main()
