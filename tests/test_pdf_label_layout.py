"""Renderer-scale overview density and printable checkpoint-panel layout."""

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from adventure_parameters import default_parameters
from gpx_pdf_details import build_checkpoints, checkpoint_time, compact_place_name, compact_weather_text, coordinate_place
from gpx_pdf_layout import (
    _plan_profile_labels, draw_checkpoint_markers, draw_panel, draw_profile_frame, measure_panel, track_statistics,
    profile_elevation_limits, profile_scale_bar_position,
)
from map_label_layout import automatic_labels_visible
from plot_rendering import new_figure
from test_gpx_pdf_details import START, processed
from test_plot_rendering import fake_tiles, map_renderer


class LabelDensityTests(unittest.TestCase):
    def test_threshold_uses_actual_text_width_in_display_pixels(self):
        figure = new_figure(figsize=(8, 4), dpi=100)
        ax = figure.add_axes([.1, .1, .8, .8], xlim=(0, 1), ylim=(0, 1))
        text = 'Stage with a real label'
        renderer = figure.canvas.get_renderer()
        from matplotlib.font_manager import FontProperties
        label_width = renderer.get_text_width_height_descent(text, FontProperties(size=10), False)[0] + 8 * figure.dpi / 72
        required = label_width / .7 / ax.get_window_extent().width
        self.assertFalse(automatic_labels_visible(ax, [text], [[(0, .5), (required * .99, .5)]], 10))
        self.assertTrue(automatic_labels_visible(ax, [text], [[(0, .5), (required * 1.01, .5)]], 10))

    def test_closed_routes_have_length_and_segment_gaps_do_not(self):
        figure = new_figure(figsize=(6, 4))
        ax = figure.add_axes([.1, .1, .8, .8], xlim=(0, 1), ylim=(0, 1))
        self.assertTrue(automatic_labels_visible(ax, ['Closed route'], [[(.1, .1), (.9, .1), (.9, .9), (.1, .1)]], 10))
        self.assertFalse(automatic_labels_visible(ax, ['Must not bridge segments'], [[(.1, .1)], [(.9, .9)]], 10))
        self.assertFalse(automatic_labels_visible(ax, ['Outside'], [[(2, 2), (10, 10)]], 10))

    def test_pdf_labels_follow_saved_choice_not_interactive_number_state(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer, _ = map_renderer(directory)
            renderer.overview_numbers = True
            figure = new_figure(figsize=(8, 4))
            ax = figure.add_axes([.1, .1, .8, .8])
            renderer.project_parameters['trackmaps.overview_labels'] = 'none'
            renderer.draw_pdf_overview_labels(ax, renderer.tracks)
            self.assertFalse(ax.texts)
            renderer.project_parameters['trackmaps.overview_labels'] = 'default'
            renderer.draw_pdf_overview_labels(ax, renderer.tracks)
            self.assertTrue(any('Attribution regression' in text.get_text() for text in ax.texts))

    def test_generated_overview_auto_controls_both_png_and_dynamic_metadata(self):
        from gpx_tracks_table import parse_label_text, render_track_plot
        self.assertEqual(parse_label_text('automatic'), [['AUTOMATIC']])
        with tempfile.TemporaryDirectory() as directory:
            for name, expected in [('Short', True), ('Very long place name ' * 200, False)]:
                output = Path(directory) / 'overview.png'
                track = dict(name=name, table_number=1, time=START, duration=timedelta(hours=1),
                             length_km=10, points=[(50, 7), (50.1, 7.1)])
                with patch('contextily.plotting.bounds2img', side_effect=fake_tiles):
                    metadata = render_track_plot([track], 10, (600, 400), 1, False, output,
                        'blue', 3, 'white', 0, 'black', 'white', [['AUTOMATIC']], 'Overview', True,
                        map_provider='esri')
                self.assertEqual(bool(metadata[2].get('overview_dynamic_labels')), expected)


class TrackPanelTests(unittest.TestCase):
    def markers(self):
        track = processed([(index * 60, 50 + index * .03) for index in range(10)])
        return tuple(replace(marker, place='Saint-Jean-Pied-de-Port, Province, Country', weather_code=2,
            weather='18.4 °C · Wind 12 km/h · Rain 0.8 mm · Cloud 65% · RH 72% · 1014 hPa')
            for marker in build_checkpoints(track, default_parameters()))

    def test_panel_compacts_rows_with_inline_statistics(self):
        markers = self.markers()
        for size in ((8.27, 11.69), (11.69, 8.27)):
            with self.subTest(size=size):
                figure = new_figure(figsize=size)
                statistics = tuple((f'Metric {index}', '100 km') for index in range(8))
                layout = measure_panel(figure, size[0] * .88, statistics, markers, default_parameters())
                self.assertEqual(len(layout.rows), 10)
                self.assertEqual(layout.summary_height, 31)
                self.assertTrue(all('\n' not in value for _, values in layout.rows for value in values))
                self.assertTrue(all(values[5] == 'Saint-Jean-Pied-de-Port' for _, values in layout.rows))
                height = layout.height / (size[1] * 72)
                self.assertEqual(draw_panel(figure, [.06, .2, .88, height], layout), 10)
                text = ' '.join(item.get_text() for item in figure.axes[-1].texts)
                for removed in ('CHECKPOINTS', 'since previous checkpoint', 'Start', 'End'):
                    self.assertNotIn(removed, text)

    def test_profile_and_map_use_clock_times_without_checkpoint_numbers(self):
        markers = self.markers()
        figure = new_figure()
        map_ax, profile_ax = figure.subplots(2)
        profile_ax.set_xlim(0, markers[-1].distance)
        profile_ax.set_ylim(100, 190)
        box = profile_ax.get_window_extent()
        labels, headroom = _plan_profile_labels(figure, box.width * 72 / figure.dpi, box.height * 72 / figure.dpi,
                                               profile_ax.get_xlim(), profile_ax.get_ylim(), markers, 'en')
        draw_profile_frame(profile_ax, headroom)
        draw_checkpoint_markers(map_ax, profile_ax, markers, profile_labels=labels)
        times = [checkpoint_time(marker, markers[0].timestamp) for marker in markers]
        self.assertEqual([text.get_text() for text in profile_ax.texts], times)
        self.assertEqual([text.get_text() for text in map_ax.texts], times)
        self.assertEqual(profile_ax.child_axes, [])
        figure.canvas.draw()
        box = profile_ax.get_window_extent()
        frame = next(patch for patch in profile_ax.patches if patch.get_gid() == 'profile-frame').get_window_extent()
        for label, marker in zip(profile_ax.texts, markers):
            self.assertEqual(label.get_gid(), 'checkpoint-time')
            bounds = label.get_bbox_patch().get_window_extent()
            self.assertGreaterEqual(bounds.x0, box.x0)
            self.assertLessEqual(bounds.x1, box.x1)
            self.assertGreater(bounds.y0, profile_ax.transData.transform((marker.distance, marker.elevation))[1])
            self.assertLess(bounds.y1, frame.y1)
        self.assertEqual(len(profile_ax.collections), len(markers))
        self.assertEqual([float(item.get_offsets()[0][0]) for item in profile_ax.collections], [item.distance for item in markers])

    def test_profile_label_headroom_is_only_added_near_the_top(self):
        figure = new_figure(dpi=144)
        low, _, high = self.markers()[:3]
        low = replace(low, elevation=110, distance=1)
        high = replace(high, elevation=400, distance=8)
        geometry = (figure, 400, 50, (0, 10), (100, 400))
        lower_labels, headroom = _plan_profile_labels(*geometry, (low,), 'en')
        both_labels, needed = _plan_profile_labels(*geometry, (low, high), 'en')
        self.assertEqual(headroom, 0)
        self.assertGreater(needed, 0)
        self.assertEqual(lower_labels[0], both_labels[0])
        self.assertLess(both_labels[0].bottom, 15)
        self.assertGreater(both_labels[1].bottom, 55)

    def test_close_labels_at_different_elevations_need_no_extra_clearance(self):
        low, high = self.markers()[:2]
        low = replace(low, elevation=100, distance=5)
        high = replace(high, elevation=300, distance=5.1)
        geometry = (new_figure(dpi=144), 400, 60, (0, 10), (100, 400))
        labels, headroom = _plan_profile_labels(*geometry, (low, high), 'en')
        self.assertEqual(headroom, 0)
        self.assertEqual(len(labels), 2)
        self.assertAlmostEqual(labels[1].bottom - labels[0].bottom, 40)

    def test_elevation_axis_limits(self):
        maximum = {'pdf.profile_y_span_mode': 'maximum', 'pdf.profile_min_span_m': 500}
        zero_max = dict(maximum, **{'pdf.profile_y_start': 'zero'})
        self.assertEqual(profile_elevation_limits([200, 340], {}), (200, 700))
        self.assertEqual(profile_elevation_limits([200, 340], maximum), (200, 340))
        self.assertEqual(profile_elevation_limits([200, 340], zero_max), (0, 340))
        self.assertEqual(profile_elevation_limits([200, 340], {'pdf.profile_min_span_m': 250}), (200, 450))
        self.assertEqual(profile_elevation_limits([200, 900], {}), (200, 900))
        self.assertEqual(profile_elevation_limits([200, 200], maximum), (200, 201))
        self.assertEqual(profile_elevation_limits([-45, -35], zero_max), (-45, 0))
        self.assertEqual(profile_elevation_limits([-45, -35], maximum), (-45, -35))
        self.assertIsNone(profile_elevation_limits([None, 42, float('nan'), float('inf')], {}))

    def test_profile_scale_bar_requires_room_for_label(self):
        ax = new_figure(figsize=(5, 1)).add_axes([.1, .2, .8, .5], xlim=(0, 10))
        self.assertIsNone(profile_scale_bar_position(ax, 200, 340))
        self.assertIsNone(profile_scale_bar_position(ax, 200, 450))
        self.assertIsNotNone(profile_scale_bar_position(ax, 200, 700))

    def test_missing_statistics_are_omitted_and_zero_values_remain(self):
        track = SimpleNamespace(nr=2, metrics={'length_km': 0, 'speed_kmh': None, 'npoints': 0})
        values = dict(track_statistics(track, 0, 0))
        self.assertEqual(values['Length'], '0.0 km')
        for omitted in ('Points', 'Track', 'Recorded'):
            self.assertNotIn(omitted, values)
        self.assertNotIn('Average speed', values)

    def test_break_uses_one_time_range_and_shared_weather_icon(self):
        marker = replace(self.markers()[0], break_end=START + timedelta(minutes=45), kind='break')
        figure = new_figure(figsize=(8.27, 11.69))
        layout = measure_panel(figure, 7.27, (), (marker,), default_parameters())
        expected = checkpoint_time(marker, START) + '-' + checkpoint_time(replace(marker, timestamp=marker.break_end), START)
        self.assertEqual(layout.rows[0][1][0], expected)
        self.assertLess(layout.row_heights[0], 14)
        with patch('gpx_pdf_layout.draw_weather_symbol') as symbol:
            self.assertEqual(draw_panel(figure, [.06, .7, .88, .1], layout), 1)
            self.assertEqual(symbol.call_args.args[-1], 2)

    def test_locality_and_weather_keep_values_without_administrative_names(self):
        self.assertEqual(compact_place_name({'place': 'Dijon, Burgundy, France'}), 'Dijon')
        self.assertEqual(compact_place_name({'place': 'Dijon (Burgundy), France'}), 'Dijon')
        self.assertEqual(compact_place_name({'place': 'District, Province', 'place_details': {'locality': 'Dijon'}}), 'Dijon')
        self.assertEqual(compact_place_name({'place_details': {'locality': 'Frankfurt (Oder)'}}), 'Frankfurt (Oder)')
        self.assertEqual(compact_weather_text(self.markers()[0].weather),
                         '18.4° 12km/h 0.8mm')
        self.assertEqual(compact_weather_text('18.4°C 12km/h 0.8mm C65% RH72% 1014hPa'),
                         '18.4° 12km/h 0.8mm')

    def test_street_is_added_only_if_it_fits_without_wrapping(self):
        marker = replace(self.markers()[0], place='Dijon', place_detail='Rue de la Chouette')
        layout = measure_panel(new_figure(), 7, (), (marker,), default_parameters())
        self.assertEqual(layout.rows[0][1][5], 'Dijon, Rue de la Chouette')
        marker = replace(marker, place_detail='An extremely long street name ' * 20)
        layout = measure_panel(new_figure(), 7, (), (marker,), default_parameters())
        self.assertEqual(layout.rows[0][1][5], 'Dijon')

    def test_coordinate_fallback_preserves_both_coordinates(self):
        marker = self.markers()[0]
        marker = replace(marker, place=coordinate_place(marker))
        layout = measure_panel(new_figure(), 7, (), (marker,), default_parameters())
        self.assertEqual(layout.rows[0][1][5], coordinate_place(marker))

    def test_weather_disabled_omits_values_icons_and_attribution(self):
        figure = new_figure()
        parameters = dict(default_parameters(), **{'pdf.checkpoint_weather': False})
        layout = measure_panel(figure, 7, (), self.markers(), parameters)
        self.assertNotIn('Weather', layout.columns)
        with patch('gpx_pdf_layout.draw_weather_symbol') as symbol:
            draw_panel(figure, [.06, .2, .88, .7], layout)
            symbol.assert_not_called()
        self.assertFalse(any('Open-Meteo' in text.get_text() for text in figure.axes[-1].texts))

    def test_every_shared_weather_category_has_a_vector_symbol(self):
        from weather_symbols import draw_weather_symbol, weather_condition_kind
        for code, expected in ((0, 'sun'), (2, 'cloud'), (61, 'rain'), (75, 'snow'), (95, 'storm'), (None, 'cloud')):
            with self.subTest(code=code):
                self.assertEqual(weather_condition_kind(code), expected)
                figure = new_figure()
                ax = figure.add_axes([0, 0, 1, 1])
                draw_weather_symbol(ax, 10, 10, 10, code)
                self.assertGreater(len(ax.patches) + len(ax.lines), 0)

    def test_renderer_prepares_one_enrichment_index_and_caches_checkpoint_results(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer, _ = map_renderer(directory)
            renderer.media_directories = (Path(directory),)
            with patch('GPXEditor.PDFMediaIndex', wraps=__import__('gpx_pdf_details').PDFMediaIndex) as index:
                first = renderer.checkpoints_for_track(renderer.tracks[0])
                second = renderer.checkpoints_for_track(renderer.tracks[0])
                self.assertIs(first, second)
                index.assert_called_once()

    def test_disabled_checkpoints_do_not_read_sidecars_or_run_analysis(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer, _ = map_renderer(directory)
            renderer.project_parameters['pdf.checkpoints'] = False
            with patch('GPXEditor.PDFMediaIndex', side_effect=AssertionError('sidecars')):
                self.assertEqual(renderer.checkpoints_for_track(renderer.tracks[0]), ())

    def test_hidden_information_box_keeps_markers_without_loading_enrichment(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer, _ = map_renderer(directory)
            renderer.project_parameters['pdf.track_info'] = False
            with patch('GPXEditor.PDFMediaIndex', side_effect=AssertionError('sidecars')):
                self.assertTrue(renderer.checkpoints_for_track(renderer.tracks[0]))
                page = renderer.track_page(renderer.tracks[0], new_figure(figsize=renderer.report_page_inches()), 'Track 1')
                self.assertFalse(page.panel.rows)
                self.assertTrue(page.checkpoints)
