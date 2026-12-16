import copy
import unittest
import xml.etree.ElementTree as ET
import tempfile
from collections import OrderedDict
from concurrent.futures import Future
from pathlib import Path
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, patch

from interactive_tile_viewport import visible_tiles, zoomed_extent
from gpx_point_editing import point_time_source_label, set_point_time_origin

from GPXEditor import (
    EditorTableDataSource,
    EditorTableView,
    NSMakeRect,
    GPXEditorController,
    PlotView,
    TRACK_SORT_CRITERIA,
    TrackRecord,
    TrackInspectorController,
    command_modifier_requests_media_selection,
    apply_untimed_prompt_response,
    compact_elevation_status,
    compact_xy_status,
    context_track_row_selection,
    duplicate_track_records,
    elevation_distance_range_for_map_extent,
    elevation_rows_for_selected_tracks,
    elevation_profile_visible_range,
    format_inspector_elevation,
    format_inspector_timestamp,
    inspector_table_document_size,
    lonlat_to_web_mercator,
    normalize_inspector_timestamp_edit,
    point_table_segment_break_rows,
    qname,
    remember_untimed_track_identities,
    renumber_track_records,
    reordered_selected_items,
    resolved_gpx_document_name,
    sampled_polyline_points,
    selected_tracks_export_filename,
    suppressed_untimed_track_identities,
    untimed_tracks_requiring_prompt,
    unique_track_copy_name,
    visible_track_count,
    visibility_totals,
    visible_simplified_polyline_runs,
    write_selected_tracks_gpx,
    stored_track_order_number,
)


class FakeDefaults:
    def __init__(self):
        self.values = {}
        self.synchronized = False

    def arrayForKey_(self, key):
        return self.values.get(key)

    def setObject_forKey_(self, value, key):
        self.values[key] = list(value)

    def synchronize(self):
        self.synchronized = True


class InspectorPointSelectionTests(unittest.TestCase):
    def test_readjust_time_marks_rewritten_waypoints_manual_and_preserves_anchors(self):
        for direction, expected in (
            ("forward", ("Recorded", "Manual", "Manual")),
            ("backward", ("Manual", "Manual", "Recorded")),
            ("interpolate", ("Recorded", "Manual", "Recorded")),
        ):
            with self.subTest(direction=direction):
                element = ET.Element(qname("trk"))
                segment = ET.SubElement(element, qname("trkseg"))
                nodes = []
                original_times = ("2026-01-01T10:00:00Z", "2026-01-01T10:01:00Z", "2026-01-01T11:00:00Z")
                for index, value in enumerate(original_times):
                    point = ET.SubElement(segment, qname("trkpt"), lat=str(50 + index * .01), lon="7")
                    ET.SubElement(point, qname("time")).text = value
                    nodes.append(point)
                set_point_time_origin(nodes[1], "generated", "interpolation")
                track = TrackRecord(1, element)
                inspector = SimpleNamespace(
                    track=track, selected_row_indexes=lambda: [0, 1, 2],
                    ask_readjust_time_options=lambda: (direction, "fixed", 4.0),
                    processed_distance_between_rows=lambda *_args: 1.0,
                    speed_for_segment=lambda *_args: 4.0,
                    push_undo=Mock(), parent=Mock(), velocity_field=Mock(), reload_rows=Mock(),
                    refresh_calculated_velocity_rows=Mock(), refresh_after_point_table_change=Mock(),
                )
                inspector.sync_track_start_time_from_first_point = lambda: (
                    TrackInspectorController.sync_track_start_time_from_first_point(inspector)
                )
                TrackInspectorController.readjustTime_.callable(inspector, None)
                self.assertEqual(tuple(point_time_source_label(point) for point in nodes), expected)
                for index, origin in enumerate(expected):
                    if origin == "Recorded":
                        self.assertEqual(nodes[index].findtext(qname("time")), original_times[index])
                actual = track.points()[1].time
                self.assertEqual(actual, datetime(2026, 1, 1, 10, {"forward": 15, "backward": 45,
                                                                 "interpolate": 30}[direction], tzinfo=timezone.utc))
                inspector.push_undo.assert_called_once()

    def test_adventure_fitted_track_view_keeps_selected_track_overlay(self):
        point = object()
        segment = SimpleNamespace(points=[point])
        track = SimpleNamespace(nr=3, hidden=False)
        controller = SimpleNamespace(
            selected_nrs=[3],
            tracks=[track],
            track_load_timer=None,
            display_processed_track=Mock(
                return_value=SimpleNamespace(segments=[segment])
            ),
        )
        view = SimpleNamespace(
            mode="track",
            adventure_workspace_delegate=object(),
            controller=controller,
            draw_track=Mock(),
        )

        PlotView.draw_selected_tracks_overlay(view, Mock())

        self.assertEqual(view.draw_track.call_count, 2)  # Contrasting outline plus route.
        self.assertEqual(view.draw_track.call_args.args[0], [point])
        self.assertEqual(view.draw_track.call_args.args[3], 6.0)

    def test_retained_tile_store_keeps_current_targets_when_pruning(self):
        first = object()
        protected = object()
        newest = object()
        plot = SimpleNamespace(
            interactive_tiles=OrderedDict(
                [
                    ((2, 0, 0), first),
                    ((12, 100, 100), protected),
                ]
            ),
            interactive_tile_target_keys={(12, 100, 100)},
        )

        with patch("GPXEditor.INTERACTIVE_TILE_MEMORY_LIMIT", 2):
            PlotView.remember_interactive_tile(plot, (12, 101, 100), newest)

        self.assertNotIn((2, 0, 0), plot.interactive_tiles)
        self.assertIs(plot.interactive_tiles[(12, 100, 100)], protected)
        self.assertIs(plot.interactive_tiles[(12, 101, 100)], newest)

    def test_changing_provider_clears_retained_tiles(self):
        provider = {"key": "osm"}
        plot = SimpleNamespace(
            interactive_tiles=OrderedDict([((2, 0, 0), object())]),
            interactive_tile_target_keys={(2, 0, 0)},
            interactive_tile_store_provider_key="osm",
            interactive_world_ocean_provider_key="osm",
            interactive_world_ocean_samples=[(0.1, 0.2, 0.3)],
            interactive_tile_provider_cache_key=lambda: provider["key"],
        )

        self.assertEqual(
            PlotView.ensure_interactive_tile_store_provider(plot),
            "osm",
        )
        self.assertTrue(plot.interactive_tiles)

        provider["key"] = "esri"
        self.assertEqual(
            PlotView.ensure_interactive_tile_store_provider(plot),
            "esri",
        )
        self.assertEqual(plot.interactive_tiles, {})
        self.assertEqual(plot.interactive_tile_target_keys, set())
        self.assertEqual(plot.interactive_world_ocean_samples, [])

    def test_viewport_change_retains_previous_tiles_until_replacements_arrive(self):
        old_image = object()
        plot = SimpleNamespace(
            interactive_tiles=OrderedDict([((2, 2, 2), old_image)]),
            interactive_tile_target_keys={(2, 2, 2)},
            plot_info={
                "metadata": {
                    "extent_mercator": {
                        "min_x": 0.0,
                        "max_x": 1000.0,
                        "min_y": 0.0,
                        "max_y": 1000.0,
                    }
                },
                "tile_zoom_level": 2,
            },
            controller=SimpleNamespace(
                effective_tile_zoom=Mock(return_value=(8, {})),
            ),
            interactive_tiles_active=True,
            interactive_tile_generation=4,
            interactive_provider_failed_generation=None,
            zoom=3.0,
            ensure_interactive_tile_store_provider=Mock(return_value="osm"),
            current_tile_zoom=lambda: 2,
            cancel_interactive_tile_requests=Mock(),
            setNeedsDisplay_=Mock(),
            schedule_interactive_tiles=Mock(),
        )
        destination = {
            "min_x": 100.0,
            "max_x": 200.0,
            "min_y": 100.0,
            "max_y": 200.0,
        }

        PlotView.set_interactive_viewport(plot, destination, 8)

        self.assertIs(plot.interactive_tiles[(2, 2, 2)], old_image)
        self.assertEqual(plot.interactive_tile_target_keys, {(2, 2, 2)})
        self.assertEqual(plot.plot_info["tile_zoom_level"], 8)
        plot.schedule_interactive_tiles.assert_called_once_with()

    def test_hidden_track_media_markers_do_not_start_thumbnail_work(self):
        view = SimpleNamespace(
            cursor=None,
            show_media_markers=False,
            photo_thumbnail_hit_targets=["old"],
            linked_media_for_track=Mock(),
        )

        PlotView.draw_media_markers(view, object(), None, None)

        self.assertEqual(view.photo_thumbnail_hit_targets, [])
        view.linked_media_for_track.assert_not_called()

    def test_adventure_name_replaces_only_missing_or_placeholder_document_name(self):
        path = Path("/tmp/original-route.gpx")
        missing = SimpleNamespace(
            document_name="original-route",
            document_name_is_explicit=False,
        )
        placeholder = SimpleNamespace(
            document_name="Untitled",
            document_name_is_explicit=True,
        )
        named = SimpleNamespace(
            document_name="Historic Camino",
            document_name_is_explicit=True,
        )

        self.assertEqual(
            resolved_gpx_document_name(missing, path, "My Adventure"),
            ("My Adventure", True),
        )
        self.assertEqual(
            resolved_gpx_document_name(placeholder, path, "My Adventure"),
            ("My Adventure", True),
        )
        self.assertEqual(
            resolved_gpx_document_name(named, path, "My Adventure"),
            ("Historic Camino", False),
        )

    def test_selected_track_export_filename_includes_selection_count(self):
        tracks = [
            SimpleNamespace(name="Coast / Mountain"),
            SimpleNamespace(name="Second"),
            SimpleNamespace(name="Third"),
        ]

        self.assertEqual(
            selected_tracks_export_filename(tracks),
            "Coast _ Mountain - 3 tracks.gpx",
        )
        self.assertEqual(
            selected_tracks_export_filename(tracks[:1]),
            "Coast _ Mountain.gpx",
        )

    def test_selected_track_export_is_atomic_renumbered_and_preserves_segments(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            media = directory / "source" / "photo one.jpg"
            media.parent.mkdir()
            media.write_bytes(b"photo")
            tracks = []
            for number, name in ((7, "First"), (12, "Second")):
                element = ET.Element(qname("trk"))
                ET.SubElement(element, qname("name")).text = name
                for offset in (0, 1):
                    segment = ET.SubElement(element, qname("trkseg"))
                    point = ET.SubElement(
                        segment,
                        qname("trkpt"),
                        {"lat": str(50 + offset), "lon": str(7 + offset)},
                    )
                    link = ET.SubElement(point, qname("link"), {"href": str(media)})
                    ET.SubElement(link, qname("text")).text = media.name
                track = TrackRecord(number, element, str(directory / "source.gpx"))
                track.set_order_number(number)
                tracks.append(track)
            destination = directory / "selected.gpx"

            count = write_selected_tracks_gpx(
                tracks,
                destination,
                project_name="Selection",
            )

            self.assertEqual(count, 2)
            root = ET.parse(destination).getroot()
            exported = root.findall("gpx:trk", {"gpx": "http://www.topografix.com/GPX/1/1"})
            self.assertEqual([stored_track_order_number(track) for track in exported], [1, 2])
            self.assertEqual([len(track.findall("gpx:trkseg", {"gpx": "http://www.topografix.com/GPX/1/1"})) for track in exported], [2, 2])
            href = exported[0].find(".//gpx:link", {"gpx": "http://www.topografix.com/GPX/1/1"}).get("href")
            self.assertFalse(Path(href).is_absolute())
            self.assertEqual([track.nr for track in tracks], [7, 12])
            self.assertEqual([track.stored_order_number for track in tracks], [7, 12])
            self.assertEqual(
                tracks[0].element.find(".//gpx:link", {"gpx": "http://www.topografix.com/GPX/1/1"}).get("href"),
                str(media),
            )

    def test_selected_track_export_inherits_source_document_metadata(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            source = directory / "source.gpx"
            source_root = ET.Element(
                qname("gpx"),
                {"version": "1.1", "creator": "Original GPS", "custom": "kept"},
            )
            metadata = ET.SubElement(source_root, qname("metadata"))
            ET.SubElement(metadata, qname("name")).text = "Original journey"
            ET.SubElement(metadata, qname("desc")).text = "Complete source metadata"
            original_track = ET.SubElement(source_root, qname("trk"))
            ET.SubElement(original_track, qname("name")).text = "Original track"
            original_segment = ET.SubElement(original_track, qname("trkseg"))
            ET.SubElement(original_segment, qname("trkpt"), {"lat": "50", "lon": "7"})
            extensions = ET.SubElement(source_root, qname("extensions"))
            ET.SubElement(extensions, "source_marker", {"value": "preserved"})
            ET.ElementTree(source_root).write(source, encoding="utf-8", xml_declaration=True)

            selected_element = copy.deepcopy(original_track)
            ET.SubElement(selected_element, qname("desc")).text = "Selected track metadata"
            selected = TrackRecord(9, selected_element, str(source))
            destination = directory / "selection.gpx"

            write_selected_tracks_gpx([selected], destination, project_name="Ignored replacement")

            exported_root = ET.parse(destination).getroot()
            self.assertEqual(exported_root.get("creator"), "Original GPS")
            self.assertEqual(exported_root.get("custom"), "kept")
            self.assertEqual(
                exported_root.findtext("gpx:metadata/gpx:name", namespaces={"gpx": "http://www.topografix.com/GPX/1/1"}),
                "Original journey",
            )
            self.assertEqual(
                exported_root.findtext("gpx:metadata/gpx:desc", namespaces={"gpx": "http://www.topografix.com/GPX/1/1"}),
                "Complete source metadata",
            )
            self.assertIsNotNone(
                exported_root.find(
                    "gpx:extensions/gpx:source_marker",
                    {"gpx": "http://www.topografix.com/GPX/1/1"},
                )
            )
            self.assertEqual(
                exported_root.findtext("gpx:trk/gpx:desc", namespaces={"gpx": "http://www.topografix.com/GPX/1/1"}),
                "Selected track metadata",
            )

    def test_media_rubber_band_requires_command_modifier(self):
        self.assertFalse(command_modifier_requests_media_selection(0))
        self.assertTrue(command_modifier_requests_media_selection(1 << 20))

    def test_workspace_requires_track_selection_before_point_editing(self):
        track = SimpleNamespace(nr=7)
        selected = []
        controller = SimpleNamespace(
            select_track_in_table=Mock(side_effect=lambda nr: selected.append(nr)),
            selected_tracks=Mock(side_effect=lambda: [track] if selected else []),
        )
        workspace = SimpleNamespace(workspaceTrackSelectedForEditing_=Mock())
        target = ("point", track, 3, None)
        plot = SimpleNamespace(
            adventure_workspace_delegate=workspace,
            mode="overview",
            controller=controller,
            cursor=(1, object(), object()),
            workspace_track_selection_consumed=False,
            waypoint_editing_enabled=lambda: bool(selected),
            nearest_edit_target=Mock(side_effect=lambda _location: target if selected else None),
            nearest_track_for_location=Mock(return_value=(4.0, track, 3)),
        )

        first_result = PlotView.edit_target_for_mouse_down(plot, object())

        self.assertIsNone(first_result)
        self.assertIsNotNone(plot.cursor)
        self.assertTrue(plot.workspace_track_selection_consumed)
        controller.select_track_in_table.assert_not_called()
        workspace.workspaceTrackSelectedForEditing_.assert_not_called()
        self.assertIs(plot.workspace_track_click_target[1], track)

        selected.append(7)  # A short mouse release commits track selection.
        plot.workspace_track_selection_consumed = False
        second_result = PlotView.edit_target_for_mouse_down(plot, object())
        self.assertEqual(second_result, target)
        controller.select_track_in_table.assert_not_called()

    def test_long_press_timer_runs_in_common_tracking_modes(self):
        timer = Mock()
        run_loop = Mock()
        plot = SimpleNamespace(long_press_timer=None)
        with (
            patch("GPXEditor.NSTimer") as timer_class,
            patch("GPXEditor.NSRunLoop") as run_loop_class,
        ):
            timer_class.timerWithTimeInterval_target_selector_userInfo_repeats_.return_value = timer
            run_loop_class.currentRunLoop.return_value = run_loop

            PlotView.schedule_point_editing_long_press(plot)

        run_loop.addTimer_forMode_.assert_called_once()
        self.assertIs(plot.long_press_timer, timer)

    def test_drag_ready_feedback_matches_active_cursor_point(self):
        track = object()
        plot = SimpleNamespace(
            cursor=(4, object(), track),
            dragged_point_track=track,
            dragged_point_index=4,
        )
        self.assertTrue(PlotView.cursor_is_ready_for_drag(plot))

        plot.dragged_point_index = 5
        self.assertFalse(PlotView.cursor_is_ready_for_drag(plot))

    def test_map_context_can_open_track_table_without_changing_viewport(self):
        track = SimpleNamespace(nr=7)
        controller = SimpleNamespace(select_track_in_table=Mock(), show=Mock())
        workspace = SimpleNamespace(openTrackEditor_=Mock())
        plot = PlotView.alloc().init()
        plot.context_track_target = (track, 12)
        plot.controller = controller
        plot.adventure_workspace_delegate = workspace

        PlotView.showContextTrackTable_(plot, None)

        controller.select_track_in_table.assert_called_once_with(7)
        workspace.openTrackEditor_.assert_called_once_with(None)
        controller.show.assert_not_called()

    def test_map_context_opens_profile_for_the_same_plot_view(self):
        controller = SimpleNamespace(open_elevation_profile_for_plot_view=Mock())
        plot = PlotView.alloc().init()
        plot.controller = controller

        PlotView.showElevationProfile_(plot, None)

        controller.open_elevation_profile_for_plot_view.assert_called_once_with(plot)

    def test_map_context_exports_the_controller_track_selection(self):
        controller = SimpleNamespace(saveSelectedTracksAs_=Mock())
        plot = PlotView.alloc().init()
        plot.controller = controller

        PlotView.saveSelectedTracksAs_(plot, None)

        controller.saveSelectedTracksAs_.assert_called_once_with(None)

    def test_backspace_deletes_marked_segment_in_adventure_map(self):
        event = SimpleNamespace(
            charactersIgnoringModifiers=Mock(return_value="\x7f"),
            characters=Mock(return_value="\x7f"),
            keyCode=Mock(return_value=51),
            modifierFlags=Mock(return_value=0),
        )
        plot = PlotView.alloc().init()
        plot.transient_help_until = None
        plot.adventure_workspace_delegate = SimpleNamespace(
            handleWorkspaceKeyEvent_=Mock(return_value=False)
        )
        plot.workspace_media_selection_active = False
        plot.mode = "overview"
        plot.marker = 3
        plot.cursor = (7, object(), object())
        plot.inspector = None
        plot.show_help = False
        plot.controller = SimpleNamespace(tracks=[])
        plot.track_index = 0

        with patch.object(PlotView, "delete_marked_points") as delete_marked:
            PlotView.keyDown_(plot, event)

        delete_marked.assert_called_once_with()

    def test_track_table_hides_instead_of_closing_map_first_workspace(self):
        table_window = Mock()
        map_window = Mock()
        map_window.isVisible.return_value = True
        controller = SimpleNamespace(
            adventure_workspace_delegate=SimpleNamespace(window=map_window),
            window=table_window,
        )

        hidden = GPXEditorController.hide_main_editor_for_workspace(controller)

        self.assertTrue(hidden)
        table_window.orderOut_.assert_called_once_with(None)

    def test_selected_track_is_editable_in_adventure_overview(self):
        controller = SimpleNamespace(selected_tracks=Mock(return_value=[object()]))
        plot = SimpleNamespace(
            mode="overview",
            adventure_workspace_delegate=object(),
            controller=controller,
        )
        self.assertTrue(PlotView.waypoint_editing_enabled(plot))

    def test_unselected_adventure_overview_is_not_waypoint_editable(self):
        controller = SimpleNamespace(selected_tracks=Mock(return_value=[]))
        plot = SimpleNamespace(
            mode="overview",
            adventure_workspace_delegate=object(),
            controller=controller,
        )
        self.assertFalse(PlotView.waypoint_editing_enabled(plot))

    def test_adventure_overview_targets_the_single_selected_track(self):
        selected_track = object()
        controller = SimpleNamespace(selected_tracks=Mock(return_value=[selected_track]))
        plot = SimpleNamespace(
            mode="overview",
            adventure_workspace_delegate=object(),
            controller=controller,
        )
        self.assertIs(PlotView.current_track_for_title(plot), selected_track)

    def test_segment_break_rows_follow_segment_indexes(self):
        rows = [
            {"segment_index": 0},
            {"segment_index": 0},
            {"segment_index": 1},
            {"segment_index": 1},
            {"segment_index": 2},
        ]
        self.assertEqual(point_table_segment_break_rows(rows), {2, 4})

    def test_closing_inspector_only_closes_map_it_created(self):
        for owns_map in (False, True):
            parent = SimpleNamespace(
                unregister_auxiliary_window=Mock(),
                close_plot_windows_for_inspector=Mock(),
            )
            plot = SimpleNamespace(inspector=None)
            inspector = TrackInspectorController.alloc().init()
            inspector.parent = parent
            inspector.owns_plot_window = owns_map
            inspector.plot_view = plot
            notification = SimpleNamespace(object=Mock(return_value=object()))

            inspector.windowWillClose_(notification)

            if owns_map:
                parent.close_plot_windows_for_inspector.assert_called_once_with(inspector)
            else:
                parent.close_plot_windows_for_inspector.assert_not_called()

    def test_track_table_double_click_opens_waypoint_table(self):
        track = SimpleNamespace(nr=7, display_label="Track #7")
        controller = GPXEditorController.alloc().init()
        controller.track_table = SimpleNamespace(clickedRow=Mock(return_value=0), selectedRow=Mock(return_value=0))
        controller.tracks = [track]
        controller.selected_nrs = []
        controller.update_selection_field = Mock()
        controller.highlight_selected_rows = Mock()
        controller.open_inspector_for_track = Mock(return_value=Mock())
        controller.set_status = Mock()

        controller.trackDoubleClicked_(None)

        self.assertEqual(controller.selected_nrs, [7])
        controller.open_inspector_for_track.assert_called_once_with(track)
        inspector = controller.open_inspector_for_track.return_value
        inspector.plot_.assert_called_once_with(None)
        inspector.select_point_index.assert_called_once_with(0)
        inspector.show.assert_called_once_with()

    def test_double_click_plots_clicked_track_and_keeps_its_selected_point(self):
        track = SimpleNamespace(nr=39, display_label="Track #39")
        inspector = Mock()
        view = SimpleNamespace(cursor=(17, object(), track))
        controller = GPXEditorController.alloc().init()
        controller.track_table = SimpleNamespace(clickedRow=lambda: 0, selectedRow=lambda: 1)
        controller.tracks = [track, SimpleNamespace(nr=33)]
        controller.adventure_workspace_delegate = SimpleNamespace(plot_view=view)
        controller.update_selection_field = Mock()
        controller.highlight_selected_rows = Mock()
        controller.open_inspector_for_track = Mock(return_value=inspector)
        controller.set_status = Mock()

        controller.trackDoubleClicked_(None)

        self.assertEqual(controller.selected_nrs, [39])
        controller.open_inspector_for_track.assert_called_once_with(track)
        inspector.plot_.assert_called_once_with(None)
        inspector.select_point_index.assert_called_once_with(17)

    def test_double_click_summary_or_empty_area_does_not_open_or_plot(self):
        for row in (-1, 1):
            controller = GPXEditorController.alloc().init()
            controller.track_table = SimpleNamespace(clickedRow=lambda: row, selectedRow=lambda: row)
            controller.tracks = [SimpleNamespace(nr=7)]
            controller.open_inspector_for_track = Mock()
            controller.trackDoubleClicked_(None)
            controller.open_inspector_for_track.assert_not_called()

    def test_plot_selected_reuses_adventure_workspace_map(self):
        track = SimpleNamespace(nr=7)
        workspace = SimpleNamespace(plot_view=object(), focus_workspace_tracks=Mock())
        controller = GPXEditorController.alloc().init()
        controller.tracks = [track]
        controller.selected_nrs = [7]
        controller.adventure_workspace_delegate = workspace
        controller.open_plot_window = Mock()

        controller.plotSelected_(None)

        workspace.focus_workspace_tracks.assert_called_once_with(
            [track],
            mode="track",
            reset_viewport=True,
        )
        controller.open_plot_window.assert_not_called()

    def make_controller(self, rows, *, suppressed=False, marker=4):
        track = object()
        plot = SimpleNamespace(
            marker=marker,
            move_cursor_to_track_point=Mock(),
            setNeedsDisplay_=Mock(),
        )
        parent = SimpleNamespace(refresh_elevation_profile_for_plot_view=Mock())
        controller = SimpleNamespace(
            suppress_selection_change=suppressed,
            update_info_label=Mock(),
            selected_row_indexes=Mock(return_value=list(rows)),
            plot_view=plot,
            track=track,
            parent=parent,
        )
        return controller, plot, parent, track

    def test_manual_table_selection_replaces_marker_without_stealing_focus(self):
        controller, plot, _parent, track = self.make_controller([7, 8, 9])

        TrackInspectorController.selection_changed(controller)

        self.assertIsNone(plot.marker)
        plot.move_cursor_to_track_point.assert_called_once_with(
            track,
            9,
            controller,
            sync_table=False,
            focus_plot=False,
        )

    def test_empty_manual_selection_clears_marker_and_redraws_both_plots(self):
        controller, plot, parent, _track = self.make_controller([])

        TrackInspectorController.selection_changed(controller)

        self.assertIsNone(plot.marker)
        plot.move_cursor_to_track_point.assert_not_called()
        plot.setNeedsDisplay_.assert_called_once_with(True)
        parent.refresh_elevation_profile_for_plot_view.assert_called_once_with(plot)

    def test_programmatic_map_selection_keeps_marker(self):
        controller, plot, parent, _track = self.make_controller(
            [2, 3, 4],
            suppressed=True,
            marker=2,
        )

        TrackInspectorController.selection_changed(controller)

        self.assertEqual(plot.marker, 2)
        controller.update_info_label.assert_not_called()
        plot.move_cursor_to_track_point.assert_not_called()
        parent.refresh_elevation_profile_for_plot_view.assert_not_called()

    def test_disjoint_table_selection_produces_separate_plot_ranges(self):
        track = object()
        inspector = SimpleNamespace(
            track=track,
            selected_row_indexes=lambda: [2, 3, 7, 9, 10],
        )
        plot = SimpleNamespace(
            marker=None,
            cursor=None,
            inspector=inspector,
            group_point_indexes=lambda indexes: PlotView.group_point_indexes(None, indexes),
        )

        self.assertEqual(
            PlotView.selected_ranges_for_track(plot, track),
            [(2, 3), (7, 7), (9, 10)],
        )

    def test_marked_range_hit_accepts_points_and_internal_connections(self):
        track = object()
        plot = SimpleNamespace(
            selected_ranges_for_track=lambda candidate: [(3, 7)] if candidate is track else [],
        )
        self.assertEqual(
            PlotView.selected_range_at_target(plot, ("point", track, 5, None)),
            (track, 3, 7),
        )
        self.assertEqual(
            PlotView.selected_range_at_target(plot, ("segment", track, 6, 0.5)),
            (track, 3, 7),
        )
        self.assertIsNone(
            PlotView.selected_range_at_target(plot, ("segment", track, 7, 0.5))
        )

    def test_inspector_undo_and_redo_restore_track_local_edits(self):
        original = ET.Element(qname("trk"))
        segment = ET.SubElement(original, qname("trkseg"))
        ET.SubElement(segment, qname("trkpt"), {"lat": "50", "lon": "7"})
        track = TrackRecord(1, ET.fromstring(ET.tostring(original)), "track.gpx")
        track.points()[0].element.set("lat", "51")
        parent = SimpleNamespace(
            tracks=[track],
            invalidate_track_metrics=Mock(),
            mark_dirty=Mock(),
        )
        inspector = TrackInspectorController.alloc().init()
        inspector.undo_stack = [ET.tostring(original, encoding="unicode")]
        inspector.redo_stack = []
        inspector.track = track
        inspector.parent = parent
        inspector.reload_rows = Mock()
        inspector.refresh_after_point_table_change = Mock()

        TrackInspectorController.undo(inspector)
        self.assertEqual(track.points()[0].lat, 50.0)
        self.assertEqual(len(inspector.redo_stack), 1)

        TrackInspectorController.redo(inspector)
        self.assertEqual(track.points()[0].lat, 51.0)
        self.assertEqual(len(inspector.undo_stack), 1)

    def test_point_table_edit_refreshes_existing_map_without_rebuilding_viewport(self):
        track_element = ET.Element(qname("trk"))
        segment = ET.SubElement(track_element, qname("trkseg"))
        ET.SubElement(segment, qname("trkpt"), {"lat": "50", "lon": "7"})
        ET.SubElement(segment, qname("trkpt"), {"lat": "50.1", "lon": "7.1"})
        track = TrackRecord(1, track_element, "track.gpx")
        plot = SimpleNamespace(refresh_after_map_edit=Mock(), setNeedsDisplay_=Mock(), cursor=None)
        parent = SimpleNamespace(
            selected_nrs=[],
            update_selection_field=Mock(),
            highlight_selected_rows=Mock(),
            refresh_track_plot_for_track=Mock(),
            refresh_elevation_profile_for_plot_view=Mock(),
            redraw_open_plot_views=Mock(),
        )
        inspector = SimpleNamespace(
            parent=parent,
            track=track,
            plot_view=plot,
            selected_row_indexes=Mock(return_value=[1]),
        )

        TrackInspectorController.refresh_after_point_table_change(inspector, [1])

        plot.refresh_after_map_edit.assert_called_once_with(track, 1)
        parent.refresh_track_plot_for_track.assert_not_called()

    def test_cursor_title_uses_coordinates_and_optional_height(self):
        point = SimpleNamespace(lat=50.1234567, lon=7.7654321, ele=123.45)
        self.assertEqual(
            PlotView.cursor_title_text(point),
            "50.123457, 7.765432   123.5 m",
        )
        point.ele = None
        self.assertEqual(PlotView.cursor_title_text(point), "50.123457, 7.765432")

    def test_map_header_uses_pointer_position_and_interpolated_height(self):
        plot = SimpleNamespace(
            pointer_coordinate=(7.7654321, 50.1234567),
            pointer_elevation=123.45,
        )
        self.assertEqual(
            PlotView.map_pointer_title_text(plot),
            "50.123457, 7.765432   123.5 m",
        )
        plot.pointer_elevation = None
        self.assertEqual(
            PlotView.map_pointer_title_text(plot),
            "50.123457, 7.765432",
        )

    def test_dismissing_point_information_latches_overlay_closed(self):
        plot = SimpleNamespace(
            show_info=True,
            info_overlay_dismissed=False,
            context_overlay_coordinate=(7.0, 50.0),
            info_overlay_close_rect=object(),
            setNeedsDisplay_=Mock(),
        )

        PlotView.dismiss_info_overlay(plot)

        self.assertFalse(plot.show_info)
        self.assertTrue(plot.info_overlay_dismissed)
        self.assertIsNone(plot.context_overlay_coordinate)
        self.assertIsNone(plot.info_overlay_close_rect)


class UntimedTrackPromptTests(unittest.TestCase):
    @staticmethod
    def make_track(name="Untimed", *, timed=False, latitude="50"):
        element = ET.Element(qname("trk"))
        ET.SubElement(element, qname("name")).text = name
        segment = ET.SubElement(element, qname("trkseg"))
        first = ET.SubElement(segment, qname("trkpt"), {"lat": latitude, "lon": "7"})
        second = ET.SubElement(segment, qname("trkpt"), {"lat": "50.1", "lon": "7.1"})
        if timed:
            ET.SubElement(first, qname("time")).text = "2026-01-01T10:00:00Z"
            ET.SubElement(second, qname("time")).text = "2026-01-01T10:10:00Z"
        return TrackRecord(1, element, "track.gpx")

    def test_no_decision_is_remembered_without_changing_gpx(self):
        defaults = FakeDefaults()
        track = self.make_track()
        before = ET.tostring(track.element)
        pending = untimed_tracks_requiring_prompt([track], set())

        remember_untimed_track_identities(defaults, [pending[0][2]])

        self.assertEqual(ET.tostring(track.element), before)
        suppressed = suppressed_untimed_track_identities(defaults)
        self.assertEqual(untimed_tracks_requiring_prompt([track], suppressed), [])
        self.assertTrue(defaults.synchronized)

    def test_name_changes_do_not_reactivate_suppressed_prompt(self):
        track = self.make_track("Original")
        identity = untimed_tracks_requiring_prompt([track], set())[0][2]
        track.element.find("gpx:name", {"gpx": "http://www.topografix.com/GPX/1/1"}).text = "Renamed"

        self.assertEqual(untimed_tracks_requiring_prompt([track], {identity}), [])

    def test_geometry_changes_reactivate_prompt(self):
        track = self.make_track()
        identity = untimed_tracks_requiring_prompt([track], set())[0][2]
        track.points()[0].element.set("lat", "51")

        self.assertEqual(len(untimed_tracks_requiring_prompt([track], {identity})), 1)

    def test_timed_tracks_are_never_prompted(self):
        self.assertEqual(
            untimed_tracks_requiring_prompt([self.make_track(timed=True)], set()),
            [],
        )

    def test_yes_edits_first_track_without_storing_suppression(self):
        defaults = FakeDefaults()
        pending = untimed_tracks_requiring_prompt(
            [self.make_track("First"), self.make_track("Second", latitude="49")],
            set(),
        )

        self.assertEqual(apply_untimed_prompt_response(1000, pending, defaults), ("edit", 0))
        self.assertEqual(suppressed_untimed_track_identities(defaults), set())

    def test_no_suppresses_every_listed_track(self):
        defaults = FakeDefaults()
        pending = untimed_tracks_requiring_prompt(
            [self.make_track("First"), self.make_track("Second", latitude="49")],
            set(),
        )

        self.assertEqual(apply_untimed_prompt_response(1001, pending, defaults), ("suppress", None))
        self.assertEqual(
            suppressed_untimed_track_identities(defaults),
            {pending[0][2], pending[1][2]},
        )

    def test_adventure_callback_receives_suppression_without_global_default(self):
        pending = untimed_tracks_requiring_prompt([self.make_track()], set())
        remembered = []

        self.assertEqual(
            apply_untimed_prompt_response(
                1001,
                pending,
                remember_callback=lambda identities: remembered.extend(identities),
            ),
            ("suppress", None),
        )
        self.assertEqual(remembered, [pending[0][2]])

    def test_later_records_nothing(self):
        defaults = FakeDefaults()
        pending = untimed_tracks_requiring_prompt([self.make_track()], set())

        self.assertEqual(apply_untimed_prompt_response(1002, pending, defaults), ("later", None))
        self.assertEqual(suppressed_untimed_track_identities(defaults), set())


class InteractiveTileLimitTests(unittest.TestCase):
    @staticmethod
    def controller():
        controller = SimpleNamespace(maximum_map_zoom=19)
        controller.tile_diagnostics = lambda extent, zoom: GPXEditorController.tile_diagnostics(
            controller, extent, zoom
        )
        return controller

    def test_hanisch_sized_viewport_is_reduced_below_tile_limit(self):
        extent = {"min_x": 0.0, "max_x": 48600.0, "min_y": 0.0, "max_y": 35000.0}
        controller = self.controller()

        zoom, diagnostics = GPXEditorController.effective_tile_zoom_for_limit(
            controller, extent, 14, 48
        )

        self.assertEqual(zoom, 12)
        self.assertLessEqual(diagnostics["count"], 48)
        self.assertLessEqual(len(visible_tiles(extent, zoom)), 48)

    def test_repeated_factor_two_zoom_keeps_each_request_bounded(self):
        extent = {"min_x": 0.0, "max_x": 48600.0, "min_y": 0.0, "max_y": 35000.0}
        controller = self.controller()
        zoom, _diagnostics = GPXEditorController.effective_tile_zoom_for_limit(
            controller, extent, 14, 48
        )

        for _step in range(5):
            extent = zoomed_extent(extent, 2.0)
            zoom, diagnostics = GPXEditorController.effective_tile_zoom_for_limit(
                controller, extent, zoom + 1, 48
            )
            self.assertLessEqual(diagnostics["count"], 48)


class TrackContextSelectionTests(unittest.TestCase):
    def test_right_click_preserves_existing_multi_selection(self):
        self.assertEqual(context_track_row_selection(3, [1, 3, 5], 7), [1, 3, 5])

    def test_right_click_on_other_track_replaces_selection(self):
        self.assertEqual(context_track_row_selection(2, [1, 3, 5], 7), [2])

    def test_empty_area_and_summary_row_have_no_track_context(self):
        self.assertEqual(context_track_row_selection(-1, [1], 4), [])
        self.assertEqual(context_track_row_selection(4, [1], 4), [])


class TrackBatchOrderTests(unittest.TestCase):
    def test_move_disjoint_groups_up_and_down_one_position(self):
        items = list("ABCDE")
        self.assertEqual(
            reordered_selected_items(items, [1, 3], "up"),
            list("BADCE"),
        )
        self.assertEqual(
            reordered_selected_items(items, [1, 3], "down"),
            list("ACBED"),
        )

    def test_move_selection_to_top_and_bottom_preserves_relative_order(self):
        items = list("ABCDE")
        self.assertEqual(
            reordered_selected_items(items, [1, 3], "top"),
            list("BDACE"),
        )
        self.assertEqual(
            reordered_selected_items(items, [1, 3], "bottom"),
            list("ACEBD"),
        )

    def test_copy_names_are_unique_case_insensitively(self):
        self.assertEqual(unique_track_copy_name("Stage", []), "Stage (copy)")
        self.assertEqual(
            unique_track_copy_name("Stage", ["stage (COPY)", "Stage (copy 2)"]),
            "Stage (copy 3)",
        )

    @staticmethod
    def make_track(number, name, source):
        element = ET.Element(qname("trk"))
        ET.SubElement(element, qname("name")).text = name
        segment = ET.SubElement(element, qname("trkseg"))
        ET.SubElement(segment, qname("trkpt"), {"lat": "50", "lon": "7"})
        return TrackRecord(number, element, source)

    def test_duplicate_tracks_form_one_block_after_last_selected_track(self):
        tracks = [
            self.make_track(1, "A", "one.gpx"),
            self.make_track(2, "B", "two.gpx"),
            self.make_track(3, "C", "three.gpx"),
            self.make_track(4, "D", "four.gpx"),
        ]
        updated, duplicates, next_nr = duplicate_track_records(tracks, [0, 2], 5)

        self.assertEqual(
            [track.name for track in updated],
            ["A", "B", "C", "A (copy)", "C (copy)", "D"],
        )
        self.assertEqual([track.nr for track in duplicates], [5, 6])
        self.assertEqual(next_nr, 7)
        self.assertEqual(updated[3].source_file, "one.gpx")
        self.assertIsNot(updated[3].element, updated[0].element)
        self.assertEqual(duplicates[0].stored_order_number, 5)
        self.assertEqual(duplicates[1].stored_order_number, 6)
        updated[3].element.find("gpx:name", {"gpx": "http://www.topografix.com/GPX/1/1"}).text = "Changed"
        self.assertEqual(updated[0].name, "A")

    def test_renumber_tracks_uses_current_rows(self):
        tracks = [
            self.make_track(8, "C", "one.gpx"),
            self.make_track(3, "A", "one.gpx"),
            self.make_track(12, "B", "one.gpx"),
        ]
        next_nr = renumber_track_records(tracks)

        self.assertEqual([track.nr for track in tracks], [8, 3, 12])
        self.assertEqual([track.stored_order_number for track in tracks], [1, 2, 3])
        self.assertEqual(next_nr, 13)

    def test_batch_visibility_changes_only_tracks_that_need_it(self):
        visible = self.make_track(1, "Visible", "one.gpx")
        hidden = self.make_track(2, "Hidden", "two.gpx")
        hidden.set_hidden(True)
        controller = SimpleNamespace(
            selected_tracks=lambda: [visible, hidden],
            ensure_track_mutations_available=Mock(return_value=True),
            push_visibility_undo=Mock(),
            mark_visibility_changed=Mock(),
        )

        GPXEditorController._set_selected_tracks_hidden(controller, True)

        self.assertTrue(visible.hidden)
        self.assertTrue(hidden.hidden)
        controller.push_visibility_undo.assert_called_once_with(
            {1: False}, {1: True}
        )
        controller.mark_visibility_changed.assert_called_once_with(
            {1}, "Hidden 1 selected track(s)."
        )

    def test_visibility_refresh_uses_cached_rows_without_recalculation(self):
        track = self.make_track(4, "Visible", "one.gpx")
        track.set_hidden(True)
        rows = [{"show": "yes", "sum": "8.0"}, {"sum": "8.0"}]
        controller = SimpleNamespace(
            dirty=False, tracks=[track], table_rows=rows,
            _reload_visibility_rows=Mock(),
            status_label=Mock(), visibility_dirty_ids=set(), visibility_totals_job=None,
            schedule_track_feedback=Mock(),
            track_table=SimpleNamespace(displayIfNeeded=Mock()),
            _notify_workspace_mutation=Mock(),
            redraw_open_plot_views=Mock(),
            recalculate=Mock(),
        )

        GPXEditorController.mark_visibility_changed(
            controller, {4}, "Track shown."
        )

        self.assertTrue(controller.dirty)
        self.assertEqual(rows[0], {"show": "no", "count": "yes", "sum": "8.0"})
        controller._reload_visibility_rows.assert_called_once_with({4}, flags_only=True)
        controller.schedule_track_feedback.assert_called_once()
        controller.redraw_open_plot_views.assert_not_called()
        controller.recalculate.assert_not_called()
        controller.track_table.displayIfNeeded.assert_called_once_with()

    def test_visibility_totals_exclude_hidden_and_uncounted_tracks(self):
        metrics = dict(length_km=8, duration=timedelta(hours=1), speed_kmh=8,
                       moving_speed_kmh=9, ascent_m=20, descent_m=12, npoints=14)
        distances, summary = visibility_totals(((False, metrics), (True, metrics), (False, metrics)))
        self.assertEqual(distances, ["0.0", "8.0", "8.0"])
        self.assertEqual((summary["row"], summary["sum"], summary["npoints"]), ("1", "8.0", "14"))

    def test_rapid_visibility_changes_discard_old_totals_and_keep_edit_immediate(self):
        track = self.make_track(4, "Visible", "one.gpx")
        track.metrics = dict(length_km=8, duration=timedelta(hours=1), speed_kmh=8,
                            moving_speed_kmh=9, ascent_m=20, descent_m=12, npoints=14)
        track.metrics_dirty = False
        rows = [{"show": "yes", "sum": "8.0"}, {"sum": "8.0"}]
        first, latest = Future(), Future()
        first.set_running_or_notify_cancel()
        controller = SimpleNamespace(dirty=False, tracks=[track], table_rows=rows, visibility_dirty_ids=set(),
            visibility_totals_job=None, status_label=Mock(), track_table=Mock(), selection_refresh_pending=False,
            selection_detail_pending=False, selection_detail_job=None, editor_close_finalized=False,
            _reload_visibility_rows=Mock(), schedule_track_feedback=Mock(), _notify_workspace_mutation=Mock(), _finish_visibility_feedback=Mock(),
            redraw_open_plot_views=Mock(),
            metrics_cache_executor=SimpleNamespace(submit=Mock(side_effect=[first, latest])))
        apply = lambda: GPXEditorController.applyDeferredTrackFeedback_.callable(controller, None)
        track.set_hidden(True)
        GPXEditorController.mark_visibility_changed(controller, {4}, "Hidden")
        self.assertEqual(rows[0]["show"], "no")
        controller.metrics_cache_executor.submit.assert_not_called()
        apply()
        track.set_hidden(False)
        GPXEditorController.mark_visibility_changed(controller, {4}, "Shown")
        first.set_result((["0.0"], {"sum": "0.0"}))
        apply()
        self.assertEqual(rows[0]["show"], "yes")
        latest.set_result((["8.0"], {"sum": "8.0"}))
        apply()
        self.assertEqual(rows[-1]["sum"], "8.0")
        controller._finish_visibility_feedback.assert_called_once()

    def test_show_column_row_selection_never_changes_visibility(self):
        track = self.make_track(1, "Visible", "one.gpx")
        controller = SimpleNamespace(
            tracks=[track],
            edit_table_value=Mock(),
        )
        data_source = SimpleNamespace(controller=controller)

        show_column = SimpleNamespace(identifier=lambda: "show")
        table = SimpleNamespace(
            clickedColumn=lambda: 0,
            tableColumns=lambda: [show_column],
        )
        selected = EditorTableDataSource.tableView_shouldSelectRow_.callable(
            data_source, table, 0
        )

        self.assertFalse(selected)
        self.assertFalse(track.hidden)
        controller.edit_table_value.assert_not_called()

    def test_non_checkbox_click_still_selects_track_row(self):
        track = self.make_track(1, "Visible", "one.gpx")
        controller = SimpleNamespace(tracks=[track])
        data_source = SimpleNamespace(controller=controller)
        name_column = SimpleNamespace(identifier=lambda: "name")
        table = SimpleNamespace(
            clickedColumn=lambda: 0,
            tableColumns=lambda: [name_column],
        )

        selected = EditorTableDataSource.tableView_shouldSelectRow_.callable(
            data_source, table, 0
        )

        self.assertTrue(selected)

    def test_type_cell_opens_the_dropdown_without_changing_row_selection(self):
        track = self.make_track(1, "Visible", "one.gpx")
        controller = SimpleNamespace(tracks=[track], track_mutations_enabled=True)
        table = SimpleNamespace(controller=controller, convertPoint_fromView_=Mock(),
            rowAtPoint_=Mock(return_value=0), columnAtPoint_=Mock(return_value=2),
            tableColumns=lambda: [None, None, SimpleNamespace(identifier=lambda: "type")],
            show_track_type_menu=Mock())
        event = SimpleNamespace(modifierFlags=lambda: 0, locationInWindow=lambda: (3, 5))
        EditorTableView.mouseDown_.callable(table, event)
        table.show_track_type_menu.assert_called_once_with(0, 2)

    def test_type_menu_includes_all_choices_and_ignores_a_stale_target(self):
        from track_types import TYPE_LABELS

        track = self.make_track(1, "Visible", "one.gpx")
        track.set_track_type("train")
        controller = SimpleNamespace(tracks=[track], track_mutations_enabled=True, change_track_type=Mock())
        table = SimpleNamespace(controller=controller, frameOfCellAtColumn_row_=lambda *_: NSMakeRect(5, 6, 90, 20),
                                window=lambda: SimpleNamespace(makeFirstResponder_=lambda _: True))
        menu = Mock()
        with patch("GPXEditor.NSMenu") as menu_class:
            menu_class.alloc.return_value.initWithTitle_.return_value = menu
            with patch("GPXEditor.NSMenuItem") as menu_item_class:
                menu_item_class.alloc.return_value.initWithTitle_action_keyEquivalent_.side_effect = lambda *args: Mock()
                EditorTableView.show_track_type_menu(table, 0, 2)
                factory = menu_item_class.alloc.return_value.initWithTitle_action_keyEquivalent_
                self.assertEqual([call.args[0] for call in factory.call_args_list], list(TYPE_LABELS.values()))
                current = menu.popUpMenuPositioningItem_atLocation_inView_.call_args.args[0]
                current.setRepresentedObject_.assert_called_once_with("train")
                current.setState_.assert_called_once()
        self.assertIsNone(table.track_type_menu_target)
        controller.change_track_type.assert_not_called()
        table.track_type_menu_target = track
        sender = SimpleNamespace(representedObject=lambda: "metro")
        EditorTableView.chooseCellTrackType_.callable(table, sender)
        controller.tracks = [self.make_track(1, "Replacement", "other.gpx")]
        EditorTableView.chooseCellTrackType_.callable(table, sender)
        controller.change_track_type.assert_called_once_with([track], "metro")

    def test_show_checkbox_is_not_styled_as_a_text_cell(self):
        track = self.make_track(1, "Visible", "one.gpx")
        controller = SimpleNamespace(
            tracks=[track],
            track_mutations_enabled=True,
            table_font=Mock(side_effect=AssertionError("text styling was requested")),
        )
        checkbox = SimpleNamespace(setEnabled_=Mock())
        column = SimpleNamespace(identifier=lambda: "show")
        data_source = SimpleNamespace(controller=controller)

        EditorTableDataSource.tableView_willDisplayCell_forTableColumn_row_.callable(
            data_source, Mock(), checkbox, column, 0
        )

        checkbox.setEnabled_.assert_called_once_with(True)
        controller.table_font.assert_not_called()

    def test_escape_cancels_active_track_field_edit_without_dirtying(self):
        track = self.make_track(7, "Original", "one.gpx")
        table = Mock()
        table.columnWithIdentifier_.return_value = 3
        controller = SimpleNamespace(
            tracks=[track],
            active_table_edit={"track_nr": 7, "column": "name", "value": "Original"},
            canceling_table_edit=False,
            track_table=table,
            set_status=Mock(),
            dirty=False,
            undo_stack=[],
        )

        GPXEditorController.cancel_active_table_edit(controller)

        table.abortEditing.assert_called_once_with()
        table.reloadDataForRowIndexes_columnIndexes_.assert_called_once()
        self.assertIsNone(controller.active_table_edit)
        self.assertFalse(controller.dirty)
        self.assertEqual(controller.undo_stack, [])

    def test_visible_track_count_excludes_hidden_rows(self):
        tracks = [
            self.make_track(1, "Visible", "one.gpx"),
            self.make_track(2, "Hidden", "one.gpx"),
            self.make_track(3, "Also visible", "one.gpx"),
        ]
        tracks[1].set_hidden(True)
        self.assertEqual(visible_track_count(tracks), 2)
        tracks[0].set_hidden(True)
        tracks[2].set_hidden(True)
        self.assertEqual(visible_track_count(tracks), 0)

    def test_selected_moving_speed_sort_preserves_unselected_positions(self):
        tracks = [
            self.make_track(1, "A", "one.gpx"),
            self.make_track(2, "B", "two.gpx"),
            self.make_track(3, "C", "three.gpx"),
            self.make_track(4, "D", "four.gpx"),
        ]
        speeds = {1: 5.0, 2: 9.0, 3: 3.0, 4: 7.0}

        def metrics(track):
            return {
                "time": None,
                "length_km": float(track.nr),
                "duration": timedelta(hours=1),
                "distance_km": float(track.nr),
                "speed_kmh": speeds[track.nr],
                "moving_speed_kmh": speeds[track.nr],
                "ascent_m": float(track.nr),
                "descent_m": float(track.nr),
                "npoints": track.nr,
            }

        controller = SimpleNamespace(
            tracks=tracks,
            columns=[(identifier, title, 80, False) for identifier, title in TRACK_SORT_CRITERIA],
            sort_column=None,
            sort_ascending=True,
            selected_nrs=[1, 3],
            push_undo=Mock(),
            set_status=Mock(),
            compute_metrics=metrics,
            selected_track_row_indexes=lambda: [0, 2],
            recalculate=Mock(),
            highlight_selected_rows=Mock(),
            update_sort_descriptor=Mock(),
            refresh_open_plot_views=Mock(),
            update_selection_field=Mock(),
            ensure_track_mutations_available=Mock(return_value=True),
        )

        GPXEditorController.sort_by_column(
            controller,
            "moving_speed",
            ascending=True,
            source="test",
        )

        self.assertEqual([track.nr for track in controller.tracks], [3, 2, 1, 4])
        self.assertEqual(controller.selected_nrs, [3, 1])
        controller.refresh_open_plot_views.assert_called_once_with()

    def test_sort_dialog_criteria_exclude_order_dependent_columns(self):
        identifiers = [identifier for identifier, _title in TRACK_SORT_CRITERIA]
        self.assertIn("moving_speed", identifiers)
        self.assertNotIn("row", identifiers)
        self.assertNotIn("sum", identifiers)

    def test_snapshot_restores_duplicate_source_file(self):
        track = self.make_track(8, "Copy", "source.gpx")
        controller = SimpleNamespace(tracks=[track], next_nr=9, dirty=False, recalculate=Mock())
        snapshot = GPXEditorController.snapshot(controller)
        controller.tracks = []

        GPXEditorController.restore_snapshot(controller, snapshot)

        self.assertEqual(controller.tracks[0].source_file, "source.gpx")

    def test_dropped_distance_sort_sets_anchor_from_first_dropped_track(self):
        first = self.make_track(4, "First", "first.gpx")
        second = self.make_track(5, "Second", "second.gpx")
        controller = SimpleNamespace(
            tracks=[first, second],
            anchor=(1.0, 2.0),  # The automatic table calculation may have set this.
            selected_nrs=[],
            update_selection_field=Mock(),
            highlight_selected_rows=Mock(),
            sort_by_column=Mock(),
        )

        GPXEditorController.apply_dropped_track_sort(
            controller,
            [first, second],
            "distance",
            anchor_was_set=False,
        )

        self.assertEqual(controller.anchor, (50.0, 7.0))
        self.assertEqual(controller.selected_nrs, [4, 5])
        controller.sort_by_column.assert_called_once_with(
            "distance",
            ascending=True,
            source="dropped tracks",
            push_undo_step=False,
        )

    def test_dropped_distance_sort_preserves_existing_anchor(self):
        first = self.make_track(4, "First", "first.gpx")
        second = self.make_track(5, "Second", "second.gpx")
        controller = SimpleNamespace(
            tracks=[first, second],
            anchor=(48.0, 11.0),
            selected_nrs=[],
            update_selection_field=Mock(),
            highlight_selected_rows=Mock(),
            sort_by_column=Mock(),
        )

        GPXEditorController.apply_dropped_track_sort(
            controller,
            [first, second],
            "distance",
            anchor_was_set=True,
        )

        self.assertEqual(controller.anchor, (48.0, 11.0))


class InspectorTableDocumentSizeTests(unittest.TestCase):
    def test_document_fills_larger_viewport(self):
        self.assertEqual(
            inspector_table_document_size(800, 500, [100, 120], 3, 22, 3, 2),
            (800, 500),
        )

    def test_document_preserves_full_scrollable_content(self):
        width, height = inspector_table_document_size(300, 100, [100, 120, 180], 10, 22, 3, 2)
        self.assertEqual(width, 406)
        self.assertEqual(height, 238)


class ElevationProfileVisibleRangeTests(unittest.TestCase):
    def test_axis_rows_prefer_the_selected_track(self):
        first = SimpleNamespace(nr=1)
        second = SimpleNamespace(nr=2)
        rows = [
            {"track": first, "elevation": 120.0},
            {"track": second, "elevation": 1800.0},
        ]
        self.assertEqual(
            elevation_rows_for_selected_tracks(rows, [1]),
            [rows[0]],
        )
        self.assertEqual(elevation_rows_for_selected_tracks(rows, []), rows)

    def test_uses_only_points_in_visible_distance_range(self):
        rows = [
            {"distance": 0.0, "elevation": 900.0},
            {"distance": 5.0, "elevation": 100.0},
            {"distance": 6.0, "elevation": 200.0},
            {"distance": 10.0, "elevation": 1200.0},
        ]
        self.assertEqual(elevation_profile_visible_range(rows, 4.0, 7.0), (95.0, 205.0))

    def test_flat_visible_profile_receives_headroom(self):
        rows = [{"distance": 2.0, "elevation": 500.0}]
        self.assertEqual(elevation_profile_visible_range(rows, 0.0, 3.0), (475.0, 525.0))

    def test_returns_none_without_visible_elevation(self):
        rows = [{"distance": 2.0, "elevation": None}, {"distance": 5.0, "elevation": 100.0}]
        self.assertIsNone(elevation_profile_visible_range(rows, 0.0, 3.0))

    def test_map_extent_selects_matching_profile_distance_range(self):
        rows = [
            {"distance": 0.0, "latitude": 50.0, "longitude": 7.0},
            {"distance": 5.0, "latitude": 50.1, "longitude": 7.1},
            {"distance": 10.0, "latitude": 51.0, "longitude": 8.0},
        ]
        center_x, center_y = lonlat_to_web_mercator(7.05, 50.05)
        extent = {
            "min_x": center_x - 10_000.0,
            "max_x": center_x + 10_000.0,
            "min_y": center_y - 10_000.0,
            "max_y": center_y + 10_000.0,
        }
        self.assertEqual(
            elevation_distance_range_for_map_extent(rows, extent),
            (0.0, 5.0),
        )


class InspectorValueFormattingTests(unittest.TestCase):
    def test_elevation_uses_one_decimal_without_changing_invalid_text(self):
        self.assertEqual(format_inspector_elevation("451.276"), "451.3")
        self.assertEqual(format_inspector_elevation("N/A"), "N/A")

    def test_timestamp_is_human_readable_and_preserves_zone_marker(self):
        self.assertEqual(
            format_inspector_timestamp("2024-07-15T12:34:56.789Z"),
            "15.07.2024 12:34:56.8Z",
        )
        self.assertEqual(
            format_inspector_timestamp("2024-07-15T12:34:56.789+02:00"),
            "15.07.2024 12:34:56.8+02:00",
        )

    def test_timestamp_rounding_carries_into_the_next_minute(self):
        self.assertEqual(
            format_inspector_timestamp("2024-07-15T12:34:59.960Z"),
            "15.07.2024 12:35:00.0Z",
        )

    def test_edited_human_timestamp_returns_to_iso_gpx_form(self):
        self.assertEqual(
            normalize_inspector_timestamp_edit("15.07.2024 12:34:56.8+02:00"),
            "2024-07-15T12:34:56.8+02:00",
        )

    def test_compact_statuses_preserve_processing_distinctions(self):
        self.assertEqual(compact_xy_status("retained"), "Used")
        self.assertEqual(compact_xy_status("smoothing only"), "Smooth")
        self.assertEqual(compact_xy_status("HDOP"), "HDOP")
        self.assertEqual(compact_elevation_status("interpolated (VDOP)"), "Interp VDOP")
        self.assertEqual(compact_elevation_status("not retained"), "Not used")


class InitialLoadCallbackTests(unittest.TestCase):
    def test_initial_load_callback_fires_only_once(self):
        calls = []
        controller = SimpleNamespace(
            initial_load_completion_notified=False,
            on_initial_load_complete_callback=lambda: calls.append("complete"),
        )

        GPXEditorController.notify_initial_load_complete(controller)
        GPXEditorController.notify_initial_load_complete(controller)

        self.assertEqual(calls, ["complete"])
        self.assertTrue(controller.initial_load_completion_notified)
        self.assertIsNone(controller.on_initial_load_complete_callback)


class PlotPolylinePreparationTests(unittest.TestCase):
    def test_coarse_overview_sampling_preserves_endpoints_and_budget(self):
        points = [(float(index), float(index % 7)) for index in range(1000)]
        sampled = sampled_polyline_points(points, 80)
        self.assertLessEqual(len(sampled), 80)
        self.assertEqual(sampled[0], points[0])
        self.assertEqual(sampled[-1], points[-1])

    def test_clips_to_visible_extent_and_removes_subpixel_points(self):
        points = [
            (-20.0, 50.0),
            (0.0, 50.0),
            (0.02, 50.01),
            (0.04, 50.02),
            (50.0, 50.0),
            (120.0, 50.0),
        ]
        runs = visible_simplified_polyline_runs(
            points,
            {"min_x": 0.0, "max_x": 100.0, "min_y": 0.0, "max_y": 100.0},
            (100.0, 100.0),
        )
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0][0], (0.0, 50.0))
        self.assertEqual(runs[0][-1], (100.0, 50.0))
        self.assertLess(len(runs[0]), len(points))

    def test_omits_polyline_that_is_entirely_outside_visible_extent(self):
        self.assertEqual(
            visible_simplified_polyline_runs(
                [(-20.0, -20.0), (-10.0, -10.0)],
                {"min_x": 0.0, "max_x": 100.0, "min_y": 0.0, "max_y": 100.0},
                (100.0, 100.0),
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
