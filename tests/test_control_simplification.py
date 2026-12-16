import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import GetGeoLocations as geo
import GPSTrackShow as player
import GPSTrackShowGUI as gui
from slideshow_stages import (
    attached_media_points, control_media_datetime, control_track_owners,
    has_deprecated_track_rows, simplify_track_contexts, track_time_bounds,
    walker_time_position,
)


TRACK = {"internal_id": 7, "start_time": "15.07.2024 08:00:00",
         "end_time": "15.07.2024 10:00:00", "has_absolute_time": True}
BLOCK = [
    "#Map: stage.png",
    "#Datum: 15.07.2024",
    "#Track: internal_id=7, before",
    "before.jpg | 07:55 | 50, 6 | Home",
    "#Track: internal_id=7",
    "same.jpg | 09:00 | 50, 6 | Trail",
    "same.jpg | 09:00 | 50, 6 | Trail",
    "#Track: internal_id=7, after",
    "# same.jpg | 12:00 | 50, 6 | Hidden",
    "after.jpg | 10:01 | 51, 6 | End",
]


def authored_time(_name, day, clock, reference):
    return control_media_datetime(day, clock, reference)


class ControlSimplificationTests(unittest.TestCase):
    def test_retains_dates_media_order_duplicates_unowned_rows_and_line_endings(self):
        independent = ["#MediaMap: rest-day.png", "#Datum: 14.07.2024", "rest.jpg | 12:00"]
        text = "\r\n".join([*BLOCK[:5], "", *BLOCK[5:], *independent]) + "\r\n"
        plan = simplify_track_contexts(text, [TRACK], authored_time)
        self.assertIsNotNone(plan)
        self.assertIn("\r\n\r\n", plan.replacement_text)
        self.assertTrue(plan.replacement_text.endswith("\r\n".join(independent) + "\r\n"))
        self.assertEqual(list(control_track_owners(plan.replacement_text.splitlines()))[-1], None)
        self.assertEqual(plan.replacement_text.count("same.jpg | 09:00"), 2)
        self.assertEqual(plan.retained_rows[6], plan.retained_rows[5] + 1)
        self.assertNotIn(7, plan.retained_rows)
        self.assertFalse(has_deprecated_track_rows(plan.replacement_text.splitlines()))
        self.assertEqual(attached_media_points(text.splitlines(), [TRACK]),
                         attached_media_points(plan.replacement_text.splitlines(), [TRACK]))

    def test_does_not_change_missing_conflicting_steered_or_nonmonotonic_runs(self):
        variants = [
            {"before.jpg | 07:55": "before.jpg |"},
            {"before.jpg | 07:55": "before.jpg | 08:55"},
            {"same.jpg | 09:00": "#CONTROL: #IGNORE_TIME\nsame.jpg | 09:00"},
            {"#Track: internal_id=7, after": "earlier.jpg | 08:12\n#Track: internal_id=7, after"},
            {"#Track: internal_id=7, after": "# #Track: internal_id=7, after"},
        ]
        for variant in variants:
            with self.subTest(variant=variant):
                text = "\n".join(BLOCK)
                for old, new in variant.items():
                    text = text.replace(old, new, 1)
                self.assertIsNone(simplify_track_contexts(text, [TRACK], authored_time))
        self.assertIsNone(simplify_track_contexts("\n".join(BLOCK),
                          [{**TRACK, "has_absolute_time": False}], authored_time))

    def test_repeated_map_is_a_separate_block_and_explicit_rows_can_stay(self):
        text = "\n".join([*BLOCK, *[line.replace("07:55", "08:55") for line in BLOCK]])
        plan = simplify_track_contexts(text, [TRACK], authored_time)
        self.assertEqual(len(plan.kept), 3)
        self.assertEqual(plan.replacement_text.count("#Map: stage.png"), 2)
        self.assertEqual(plan.replacement_text.count(", before"), 1)

    def test_sidecar_can_confirm_timing_without_replacing_incompatible_map_coverage(self):
        text = "\n".join(BLOCK).replace("before.jpg | 07:55", "before.jpg | 08:55")

        def capture(name, day, clock, reference):
            return control_media_datetime(day, "07:55" if name == "before.jpg" else clock, reference)

        self.assertIsNone(simplify_track_contexts(text, [TRACK], capture))

    def test_walker_uses_effective_time_but_keeps_real_time_and_explicit_holds(self):
        bounds = track_time_bounds(TRACK)
        recorded = control_media_datetime("15.07.2024", "09:15:30", bounds[0])
        effective = player.apply_walker_steering_datetime(recorded, {"time": "11:05"}, bounds[0])
        self.assertEqual(walker_time_position(effective, bounds), (1., "after"))
        self.assertEqual((recorded.hour, recorded.minute), (9, 15))
        span = (.25, .75)
        self.assertEqual(player.member_media_target((7, "route"), span, 1., "after", infer=True),
                         (.75, (7, "after")))
        self.assertEqual(player.member_media_target((7, "route"), span, None, None, infer=True),
                         (None, (7, "stationary")))
        self.assertEqual(player.member_media_target((7, "before"), span, 1., "after", infer=False),
                         (.25, (7, "before")))
        self.assertEqual([x[0] for x in player.build_time_lapse_media_queue(
            [(.5, 5, None), (None, 6, None), (.25, 7, None), (1., 8, None)])], [.5, .5, .5, 1.])

    def test_synthetic_route_times_cannot_be_used_even_with_manual_steering(self):
        bounds = track_time_bounds(TRACK)
        points = [{"time": value, "has_absolute_time": False} for value in bounds]
        app = player.GPSTrackShowApp.__new__(player.GPSTrackShowApp)
        entry = player.parse_photo_entry("photo.jpg | 09:00")
        self.assertEqual(app._time_lapse_media_position(
            entry, points, "15.07.2024", None, {"time": "09:00"}, resolved=True), (None, None))
        points = [{**point, "has_absolute_time": True} for point in points]
        self.assertEqual(app._time_lapse_media_position(
            entry, points, "15.07.2024", None, {"time": "09:00"}, resolved=True), (.5, "route"))

    def make_files(self, root):
        gpx = root / "route.gpx"
        gpx.write_text("<gpx/>")
        summary = root / "route-summary.json"
        summary.write_text(json.dumps({"source_gpx": str(gpx), "stage_plan_version": 1, "tracks": [
            {**TRACK, "original_sequence_number": 7, "track_plot_image_filename": "stage.png",
             "track_geometry_fingerprint": "route-geometry",
             "track_data_sidecar": "route.json", "track_data_fingerprint": "route-data"}]}))
        data = root / "route.json"
        data.write_text(json.dumps({"track_data_fingerprint": "route-data", "timed_track_points": [
            {"lat": 50, "lon": 6, "has_absolute_time": True,
             "time_iso": when.replace(microsecond=450_000).isoformat()} for when in track_time_bounds(TRACK)]}))
        control = root / "different-name.lst"
        control.write_bytes(("\r\n".join(BLOCK) + "\r\n").encode())
        return control, summary, gpx, data

    def test_atomic_apply_rebases_original_occurrence_without_map_preparation(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            control, summary, gpx, _ = self.make_files(root)
            source = gui.control_file_signature(control)
            plan = geo.analyze_open_control_simplification(root, control, summary, gpx)
            self.assertIsNotNone(plan)
            with patch.object(geo, "add_media_maps_to_control_entries", side_effect=AssertionError):
                geo.commit_control_file_update_plan(plan, media_map_options={"should_not_run": True})
            checkpoint = {"version": gui.SLIDESHOW_CHECKPOINT_VERSION, "playlist_index": 0,
                          "block_map_index": 0, "line_text": BLOCK[0], "media_index": 6,
                          "control_file_identity": dict(zip(("path", "size", "mtime_ns"), source))}
            updated, = gui.rebase_simplified_control_history(
                [checkpoint], plan.simplification, source, gui.control_file_signature(control))
            self.assertEqual(updated["media_index"], 5)
            self.assertEqual(updated["block_map_index"], 0)
            self.assertEqual(control.read_bytes(), plan.simplification.replacement_text.encode())
            self.assertIsNone(geo.analyze_open_control_simplification(root, control, summary, gpx))

    def test_cancelled_and_stale_reviews_keep_the_saved_file(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            control, summary, gpx, data = self.make_files(root)
            plan = geo.analyze_open_control_simplification(root, control, summary, gpx)
            original = control.read_bytes()
            cancelled = threading.Event()
            cancelled.set()
            with self.assertRaises(geo.ProcessingCancelled):
                geo.commit_control_file_update_plan(plan, cancel_event=cancelled)
            data.write_text("{}")
            with self.assertRaises(geo.ControlFileUpdateConflict):
                geo.commit_control_file_update_plan(plan)
            self.assertEqual(control.read_bytes(), original)
            control.write_text("changed.jpg\n")
            with self.assertRaises(geo.ControlFileUpdateConflict):
                geo.commit_control_file_update_plan(plan)
            self.assertEqual(control.read_text(), "changed.jpg\n")

    def test_legacy_map_review_requires_clear_ownership_and_current_backgrounds(self):
        from map_overlay import MAP_CONTENT_VERSION

        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            control, summary, gpx, _ = self.make_files(root)
            path = root / "trackimages"
            path.mkdir()
            data = json.loads(summary.read_text())
            data["output_image"] = "overview.png"
            summary.write_text(json.dumps(data))
            for name in ("overview", "stage", "stage-timelapse"):
                (path / (name + ".png")).touch()
                (path / (name + ".json")).write_text(json.dumps({
                    "background_only": True, "map_content_version": MAP_CONTENT_VERSION,
                    "track_geometry_fingerprint": "route-geometry",
                }))
            legacy = ["#Overviewmap: overview.png", "#Datum: Montag, 15.07.2024",
                      "#MapBefore: stage.png", "before.jpg | 07:55",
                      "#Map: stage.png", "route.jpg | 09:00"]
            original = "\n".join(legacy) + "\n"
            control.write_text(original)
            plan = geo.analyze_open_control_simplification(root, control, summary, gpx)
            self.assertIsNotNone(plan)
            self.assertIn("Remove legacy row 3", plan.simplification.changes[0])
            self.assertEqual(control.read_text(), original)
            control.write_text(original.replace("#MapBefore: stage.png", "#MapBefore: other.png"))
            self.assertIsNone(geo.analyze_open_control_simplification(root, control, summary, gpx))
            control.write_text(original)
            (path / "stage-timelapse.json").unlink()
            self.assertIsNone(geo.analyze_open_control_simplification(root, control, summary, gpx))

    def test_existing_review_offered_once_and_not_delayed_by_general_status(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            control, summary, gpx, _ = self.make_files(root)
            signature = gui.control_file_signature(control)
            plan = geo.analyze_open_control_simplification(root, control, summary, gpx)
            controller = SimpleNamespace(control_table_dirty=False, control_table_path=control,
                control_table_window=SimpleNamespace(isVisible=lambda: True), media_update_preview_window=None,
                geolocations_running=True, project_status_pending=True, control_table_file_signature=signature,
                open_control_simplification_request=(signature, (plan,)),
                _control_simplification_gpx_dirty=Mock(return_value=False), _set_control_simplification_hint=Mock(),
                show_media_update_preview=Mock(return_value=True), performSelector_withObject_afterDelay_=Mock())
            offer = gui.GPXTrackerController.offerOpenControlSimplification_.callable
            with patch.object(gui, "_checked_control_simplifications", set()):
                offer(controller, None)
                controller.show_media_update_preview.assert_not_called()
                controller.geolocations_running = False
                offer(controller, None)
                controller.show_media_update_preview.assert_called_once()
                controller.open_control_simplification_request = (signature, (plan,))
                offer(controller, None)
                controller.show_media_update_preview.assert_called_once()
                controller.control_table_dirty = True
                gui.GPXTrackerController._queue_open_control_simplification(controller, BLOCK)
                self.assertIsNone(controller.open_control_simplification_request)
            self.assertEqual(control.read_bytes(), plan.simplification.original_text.encode())

    def test_report_why_gpx_edits_delay_review_and_retry_after_save(self):
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            control, summary, gpx, _ = self.make_files(root)
            signature = gui.control_file_signature(control)
            plan = geo.analyze_open_control_simplification(root, control, summary, gpx)
            controller = SimpleNamespace(control_table_dirty=False, control_table_path=control,
                control_table_window=SimpleNamespace(isVisible=lambda: True), media_update_preview_window=None,
                geolocations_running=False, project_status_pending=True, control_table_file_signature=signature,
                open_control_simplification_request=(signature, (plan,)), current_project_dir=root,
                _current_single_gpx_path=lambda: gpx, _tracks_summary_json_path=lambda: summary,
                _control_simplification_gpx_dirty=Mock(return_value=True), _set_control_simplification_hint=Mock(),
                show_media_update_preview=Mock(return_value=True), performSelector_withObject_afterDelay_=Mock())
            offer = gui.GPXTrackerController.offerOpenControlSimplification_.callable
            with (patch.object(gui, "_checked_control_simplifications", set()),
                  patch.object(gui.threading, "Thread") as thread):
                offer(controller, None)
                self.assertEqual(controller.open_control_simplification_request, (signature, None))
                controller._set_control_simplification_hint.assert_called_with(
                    "Waiting for GPX edits to be saved before checking older track rows."
                )
                thread.assert_not_called()
                controller._control_simplification_gpx_dirty.return_value = False
                offer(controller, None)
                thread.return_value.start.assert_called_once()
                self.assertEqual(controller.open_control_simplification_inflight, signature)
                controller.show_media_update_preview.assert_not_called()

    def test_reopening_keeps_unsaved_control_edits(self):
        with TemporaryDirectory() as directory:
            control, *_ = self.make_files(Path(directory).resolve())
            rows = [gui.parse_slideshow_control_line(line) for line in BLOCK]
            rows.append(gui.parse_slideshow_control_line("not-yet-saved.jpg"))
            controller = SimpleNamespace(control_table_dirty=True, control_table_path=control,
                control_table_window=object(), control_table_rows=rows,
                _show_control_table_window=Mock(), _queue_open_control_simplification=Mock())
            self.assertTrue(gui.GPXTrackerController.load_slideshow_control_file(controller, control))
            self.assertIs(controller.control_table_rows, rows)
            self.assertFalse("not-yet-saved.jpg" in control.read_text())
            controller._show_control_table_window.assert_called_once_with(control)
