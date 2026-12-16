"""Compact page budgets, localized outputs, and matching plotted checkpoints."""

import locale
import os
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from importlib.util import find_spec
from itertools import product
from pathlib import Path
from unittest.mock import patch

from GPXEditor import export_prepared_summary, qname
from gpx_pdf_details import build_checkpoints, checkpoint_interval_speeds
from gpx_pdf_layout import BODY_SIZE, PAGE_SIDE, PAGE_VERTICAL, draw_panel, measure_panel, profile_image_bounds
from gpx_pdf_summary import summary_rows, summary_track
from plot_rendering import new_figure
from report_language import report_heading_date
from test_gpx_pdf_details import processed
from test_plot_rendering import fake_tiles, map_renderer


def report_fixture(directory, orientation, language, *, dense=False, output_format="pdf", elevation=True):
    renderer, snapshot = map_renderer(directory)
    renderer.options = replace(snapshot.options, orientation=orientation, language=language,
                               include_overview=False, output_format=output_format)
    track = renderer.tracks[0]
    track.set_stage_number(7)
    renderer.track_ids[track.nr] = "7b"
    track.set_track_type("pilgrimage")
    name = "Saint-Jean-Pied-de-Port vers Roncesvalles"
    track.element.find(qname("name")).text = (name + " par le col de Bentarte") * 3 if dense else name
    date = datetime(2026, 8, 3, 10, tzinfo=timezone.utc)
    count = 80 if dense else 10
    geometry = processed([(index * 60, 50 + index * .003) for index in range(count)])
    if not elevation:
        for point in geometry.points:
            point.elevation_m = None
    renderer.processed_track = lambda _track: geometry
    track.metrics.update(time=date, length_km=22.4, duration=timedelta(hours=5, minutes=20),
                         speed_kmh=4.2, moving_speed_kmh=4.9, distance_km=1.5)
    renderer.track_context[track.nr] = (347.2, None)
    markers = tuple(replace(marker,
                            place=("Saint-Jean-Pied-de-Port et ses alentours très éloignés " * 4).rstrip() if dense else "Dijon",
                            place_detail="Rue de la Liberté", weather="18.4°C Wind 12 km/h Rain 0.8 mm", weather_code=0,
                            break_end=marker.timestamp + timedelta(minutes=45 + index) if index in {2, 4, 6} else None)
                    for index, marker in enumerate(build_checkpoints(geometry, {"pdf.maximum_markers": count})))
    renderer.checkpoint_cache[track.nr] = markers
    snapshot = replace(snapshot, options=renderer.options, tracks=(summary_track(track, 1, renderer.track_ids),))
    return renderer, snapshot, track, geometry, markers


class OnePageReportTests(unittest.TestCase):
    def test_statistics_align_in_one_grid_even_with_an_incomplete_last_row(self):
        statistics = (("Length", "20.4 km"), ("Duration", "5 h 34 min"), ("Ascent", "480 m"),
                      ("Descent", "386 m"), ("Avg. speed", "3.6 km/h"), ("Moving speed", "4.7 km/h"))
        figure = new_figure(figsize=(7, 4))
        panel = measure_panel(figure, 7, statistics, (), {}, symbol=("pilgrimage", "#174f8a"))
        self.assertEqual(tuple(map(len, panel.statistics)), (4, 2))
        draw_panel(figure, (0, 0, 1, panel.height / (4 * 72)), panel)
        positions = {item.get_text(): item.get_position()[0] for item in figure.axes[0].texts}
        self.assertAlmostEqual(positions["Length"], positions["Avg. speed"])
        self.assertAlmostEqual(positions["Duration"], positions["Moving speed"])
        figure.clear()
        if find_spec("docx"):
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from gpx_word_summary import _statistics, report_document

            doc, section = report_document("Test", "en", "portrait", "Track summary")
            _statistics(doc, section, panel)
            self.assertEqual(len(doc.tables), 1)
            first, second = doc.tables[0].rows
            self.assertEqual([cell.width for cell in first.cells], [cell.width for cell in second.cells])
            self.assertEqual(second.cells[0].text, "Avg. speed 3.6 km/h")
            self.assertEqual(second.cells[0].paragraphs[0].alignment, WD_ALIGN_PARAGRAPH.LEFT)
            self.assertEqual(second.cells[2].text, "")
            self.assertEqual(doc.inline_shapes[0]._inline.docPr.get("descr"), "pilgrimage")

    def test_summit_checkpoint_and_break_fit_inside_frame_at_exact_profile_range(self):
        for orientation in ("portrait", "landscape"):
            for word in (False, True):
                with self.subTest(orientation=orientation, word=word), tempfile.TemporaryDirectory() as directory:
                    renderer, _, track, geometry, markers = report_fixture(directory, orientation, "en")
                    renderer.project_parameters["pdf.profile_y_span_mode"] = "maximum"
                    summit = markers[-1]
                    nearby = replace(summit, distance=summit.distance - .001, timestamp=summit.timestamp - timedelta(minutes=45),
                                     break_end=summit.timestamp - timedelta(minutes=15))
                    renderer.checkpoint_cache[track.nr] = (markers[0], nearby, summit)
                    with patch("contextily.plotting.bounds2img", side_effect=fake_tiles):
                        mapped = renderer.map_figure("track", [track], "Summit", word=word)
                    profile = next(axis for axis in mapped.axes if axis.get_label() == "report-profile")
                    elevations = [p.elevation_m for p in geometry.points]
                    self.assertEqual(profile.get_ylim(), (min(elevations), max(elevations)))
                    mapped.canvas.draw()
                    canvas = mapped.canvas.get_renderer()
                    px_per_pt = mapped.dpi / 72
                    apex_y = profile.get_window_extent().y1
                    frame = next(patch for patch in profile.patches if patch.get_gid() == "profile-frame")
                    box = frame.get_window_extent(canvas)
                    labels = [text.get_bbox_patch().get_window_extent(canvas) for text in profile.texts
                              if text.get_gid() == "checkpoint-time"]
                    self.assertEqual(len(labels), 3)
                    self.assertLess(labels[0].y1, apex_y)
                    self.assertGreater(min(label.y0 for label in labels[1:]), apex_y + 4.8 * px_per_pt)
                    for label in labels:
                        self.assertTrue(box.contains(label.x0, label.y0))
                        self.assertTrue(box.contains(label.x1, label.y1))
                    self.assertFalse(labels[1].overlaps(labels[2]))
                    self.assertEqual(len(profile.collections), 4)
                    self.assertTrue(all(not ring.get_clip_on() for ring in profile.collections))
                    self.assertEqual(profile.collections[-1].get_offsets()[0][1], max(elevations))
                    crop = profile_image_bounds(profile, canvas).transformed(mapped.dpi_scale_trans)
                    self.assertGreater(crop.y1, box.y1)
                    self.assertGreater(crop.x1, box.x1)
                    mapped.clear()

    def test_dense_summit_cluster_reduces_checkpoints_together_with_their_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer, _, track, geometry, markers = report_fixture(directory, "landscape", "en")
            renderer.project_parameters["pdf.profile_y_span_mode"] = "maximum"
            summit = markers[-1]
            markers = tuple(replace(marker, distance=summit.distance, elevation=summit.elevation) for marker in markers)
            renderer.checkpoint_cache[track.nr] = markers
            figure = new_figure(figsize=renderer.report_page_inches())
            page = renderer.track_page(track, figure, renderer.map_jobs()[0][2], word=True)
            self.assertLess(len(page.checkpoints), len(markers))
            self.assertGreater(len(page.checkpoints), 2)
            self.assertEqual(len(page.checkpoints), len(page.profile_labels))
            self.assertEqual(len(page.checkpoints), len(page.panel.rows))
            self.assertEqual((page.checkpoints[0].position, page.checkpoints[-1].position),
                             (markers[0].position, markers[-1].position))
            self.assertGreaterEqual(page.map_height, .36 * (figure.get_figheight() * 72 - 2 * PAGE_VERTICAL))
            self.assertEqual(page.checkpoints, checkpoint_interval_speeds(geometry, page.checkpoints))

    def test_scale_bar_is_right_of_profile_frame_and_in_word_crop(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer, _, track, _, _ = report_fixture(directory, "portrait", "en")
            title = renderer.map_jobs()[0][2]
            with patch("contextily.plotting.bounds2img", side_effect=fake_tiles):
                figure = renderer.map_figure("track", [track], title, word=True)
            profile = next(axis for axis in figure.axes if axis.get_label() == "report-profile")
            figure.canvas.draw()
            canvas = figure.canvas.get_renderer()
            frame = next(patch for patch in profile.patches if patch.get_gid() == "profile-frame").get_window_extent(canvas)
            crop = profile_image_bounds(profile, canvas).transformed(figure.dpi_scale_trans)
            label = next(text for text in profile.texts if text.get_text() == "250 m").get_window_extent(canvas)
            bar = [patch.get_window_extent(canvas) for patch in profile.patches if patch.get_gid() != "profile-frame"]
            self.assertTrue(bar)
            for item in [label, *bar]:
                self.assertGreater(item.x0, frame.x1)
                self.assertLess(item.x1, crop.x1)
            figure.clear()

    def test_normal_pages_fit_all_ten_checkpoints(self):
        for orientation in ("portrait", "landscape"):
            for language in ("en", "de"):
                for word in (False, True):
                    with self.subTest(orientation=orientation, language=language, word=word), tempfile.TemporaryDirectory() as directory:
                        renderer, _, track, _, markers = report_fixture(directory, orientation, language)
                        figure = new_figure(figsize=renderer.report_page_inches())
                        page = renderer.track_page(track, figure, renderer.map_jobs()[0][2], word=word)
                        self.assertEqual(len(markers), 10)
                        self.assertEqual(page.checkpoints, markers)
                        self.assertGreaterEqual(page.map_height, .36 * (figure.get_figheight() * 72 - 2 * PAGE_VERTICAL))
                        self.assertGreaterEqual(page.profile_height, 60)
                        self.assertIn("7b", page.heading[0])
                        length = "22,4" if language == "de" else "22.4"
                        date = report_heading_date(language, track.metrics['time'])
                        self.assertIn(f"({date}, {length} km)", " ".join(page.heading))
                        self.assertNotIn("Pilgern" if language == "de" else "Pilgrimage", " ".join(page.heading))
                        self.assertEqual(page.panel.symbol[0], "pilgrimage")
                        self.assertEqual(len(page.panel.statistics), 2)
                        self.assertAlmostEqual(sum(page.panel.widths), figure.get_figwidth() * 72 - 2 * PAGE_SIDE)
                        self.assertGreaterEqual(BODY_SIZE, 8)

    def test_heading_omits_unavailable_date_or_length(self):
        from gpx_pdf_layout import stage_heading_parts, _track_heading

        measure = lambda text, *_args: len(text)
        date = datetime(2026, 8, 3, 10, tzinfo=timezone.utc)
        for timestamp, length, suffix in (
            (None, 0, " (0,0 km)"),
            (date, None, f" ({report_heading_date('de', date)})"),
            (None, float("nan"), ""),
        ):
            with self.subTest(timestamp=timestamp, length=length):
                title, details = stage_heading_parts("Roncesvalles", {"time": timestamp, "length_km": length}, {}, "de")
                self.assertEqual(_track_heading(title, details, 100, measure), ("Roncesvalles" + suffix,))
        self.assertEqual(stage_heading_parts(None, {"length_km": float("inf")}, {}, "de",
                                            identity=("", None, "99")), ("", ""))

    def test_stage_heading_choices_are_shared_by_word_and_pdf(self):
        with tempfile.TemporaryDirectory() as directory:
            for language in ("de", "en"):
                renderer, _, track, _, _ = report_fixture(directory, "portrait", language)
                figure = new_figure(figsize=renderer.report_page_inches())
                label, length = ("Etappe", "22,4") if language == "de" else ("Stage", "22.4")
                date = report_heading_date(language, track.metrics["time"])
                titles = {"both": f"{label} 7b: {track.name}", "number": f"{label} 7b",
                          "name": track.name, "none": ""}
                details = {"both": f"({date}, {length} km)", "date": f"({date})",
                           "length": f"({length} km)", "none": ""}
                expected_statistics = {word: renderer.track_page(track, figure, word=word).panel.statistics
                                       for word in (False, True)}
                for word, identity, detail in product((False, True), titles, details):
                    with self.subTest(language=language, word=word, identity=identity, detail=detail):
                        renderer.project_parameters.update({"pdf.stage_heading_identity": identity,
                                                            "pdf.stage_heading_details": detail})
                        page = renderer.track_page(track, figure, word=word)
                        self.assertEqual(" ".join(page.heading), " ".join(filter(None, (titles[identity], details[detail]))))
                        self.assertEqual(page.panel.statistics, expected_statistics[word])
                        if identity == detail == "none":
                            self.assertEqual(page.heading_height, 0)
                figure.clear()

    def test_dense_page_keeps_endpoints_and_long_breaks_and_updates_speeds(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer, _, track, geometry, markers = report_fixture(directory, "landscape", "de", dense=True)
            figure = new_figure(figsize=renderer.report_page_inches(), dpi=renderer.pdf_document_dpi)
            title = renderer.map_jobs()[0][2]
            page = renderer.track_page(track, figure, title)
            self.assertLess(len(page.checkpoints), len(markers))
            self.assertEqual(len(page.heading), 2)
            self.assertEqual((page.checkpoints[0].position, page.checkpoints[-1].position),
                             (markers[0].position, markers[-1].position))
            self.assertEqual(sum(bool(m.break_end) for m in page.checkpoints), 3)
            self.assertTrue(all("\n" not in values[page.panel.columns.index("Place")] for _, values in page.panel.rows))
            self.assertIn(str(len(markers) - len(page.checkpoints)), page.panel.notes[0])
            self.assertIn("ausgelassen", page.panel.notes[0])
            self.assertGreaterEqual(page.map_height, .36 * (figure.get_figheight() * 72 - 2 * PAGE_VERTICAL))
            self.assertEqual(page.checkpoints, checkpoint_interval_speeds(geometry, page.checkpoints))
            self.assertEqual(renderer.checkpoints_for_track(track), markers)
            with patch("contextily.plotting.bounds2img", side_effect=fake_tiles):
                mapped = renderer.map_figure("track", [track], title)
            axes = {axis.get_label(): axis for axis in mapped.axes}
            for axis in (axes["report-profile"], axes["report-map"]):
                plotted = [collection for collection in axis.collections if collection.get_zorder() == 8]
                self.assertEqual(len(plotted), len(page.checkpoints) + 3)

    def test_missing_elevation_expands_map(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer, _, track, _, _ = report_fixture(directory, "portrait", "en", elevation=False)
            figure = new_figure(figsize=renderer.report_page_inches())
            page = renderer.track_page(track, figure, renderer.map_jobs()[0][2])
            self.assertEqual(page.profile_height, 0)
            self.assertGreater(page.map_height, 400)

    def test_santiago_headings_fit_and_title_only_wraps_when_needed(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer, _, track, _, _ = report_fixture(directory, "portrait", "de")
            figure = new_figure(figsize=renderer.report_page_inches())
            for title, day in (("Strecke 1: Beyenburg - Wermelskirchen", 17),
                               ("Strecke 2: Wermelskirchen- Odenthal", 19)):
                track.metrics["time"] = datetime(2020, 10, day, 12, tzinfo=timezone.utc)
                for word in (True, False):
                    page = renderer.track_page(track, figure, title, word=word)
                    suffix = f"({day}.10.2020, 22,4 km)"
                    self.assertEqual(" ".join(page.heading), f"{title} {suffix}")
            title = "Strecke 3: Saint-Jean-Pied-de-Port nach Roncesvalles"
            page = renderer.track_page(track, figure, title)
            self.assertEqual(page.heading, (title, "(19.10.2020, 22,4 km)"))
            page = renderer.track_page(track, figure, title * 4)
            self.assertEqual(len(page.heading), 2)
            self.assertTrue(page.heading[-1].endswith("\N{HORIZONTAL ELLIPSIS} (19.10.2020, 22,4 km)"))
            track.metrics["time"] = track.metrics["start_time"] = None
            self.assertEqual(renderer.track_page(track, figure, "Strecke 3: Köln").heading,
                             ("Strecke 3: Köln (22,4 km)",))

    def test_localization_does_not_change_locale_or_original_names(self):
        before = locale.setlocale(locale.LC_ALL)
        with tempfile.TemporaryDirectory() as directory:
            _, snapshot, track, _, _ = report_fixture(directory, "portrait", "de")
            row = dict(zip(snapshot.options.columns, summary_rows(snapshot)[0].cells))
            self.assertEqual(row["name"], track.name)
            self.assertEqual(row["length"], "22,4")
            self.assertTrue(row["date"].startswith("03.08.2026"))
        self.assertEqual(locale.setlocale(locale.LC_ALL), before)

    def test_stage_88_title_fits_above_the_complete_details_in_word(self):
        with tempfile.TemporaryDirectory() as directory:
            title = "Etappe 88: Santo Domingo de Calzada - Belorado"
            for orientation in ("portrait", "landscape"):
                renderer, _, track, _, _ = report_fixture(directory, orientation, "de")
                track.metrics.update(time=datetime(2024, 7, 24, 12, tzinfo=timezone.utc), length_km=24.2)
                track.set_stage_number(88)
                renderer.track_ids[track.nr] = "88"
                track.element.find(qname("name")).text = title.partition(": ")[2]
                figure = new_figure(figsize=renderer.report_page_inches())
                for mode, suffix in (("both", "(24.07.2024, 24,2 km)"), ("date", "(24.07.2024)"),
                                     ("length", "(24,2 km)")):
                    renderer.project_parameters["pdf.stage_heading_details"] = mode
                    page = renderer.track_page(track, figure, word=True)
                    if orientation == "portrait":
                        self.assertEqual(page.heading, (title, suffix))
                    else:
                        self.assertEqual(page.heading, (f"{title} {suffix}",))
                figure.clear()

    def test_pdf_and_word_exports_for_visual_review(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(os.environ.get("MYCAMINO_TEST_REPORT_OUTPUT", directory))
            formats = ("pdf", "docx") if find_spec("docx") else ("pdf",)
            for output_format in formats:
                for orientation in ("portrait", "landscape"):
                    for language in ("en", "de"):
                        with self.subTest(format=output_format, orientation=orientation, language=language):
                            renderer, snapshot, _, _, _ = report_fixture(directory, orientation, language,
                                dense=orientation == "landscape", output_format=output_format)
                            renderer.project_parameters["pdf.profile_y_span_mode"] = "maximum"
                            path = root / f"track-{language}-{orientation}.{output_format}"
                            with patch("contextily.plotting.bounds2img", side_effect=fake_tiles):
                                export_prepared_summary(path, snapshot, renderer, renderer.cancel, renderer.progress,
                                                        output_format=output_format)
                            if output_format == "docx":
                                from docx import Document
                                doc = Document(path)
                                self.assertEqual(doc.core_properties.language, "de-DE" if language == "de" else "en-GB")
                                self.assertEqual(len(doc.tables), 3)
                                self.assertEqual(len(doc.tables[1].rows), 2)
                                self.assertEqual(len(doc.inline_shapes), 3)
                                self.assertTrue(all(not cell._tc.xpath(".//w:tab")
                                                    for row in doc.tables[1].rows for cell in row.cells))
                                self.assertTrue(doc.tables[-1].rows[0]._tr.xpath(".//w:hyperlink"))
                                self.assertFalse(any(p.text == "Checkpoints" for p in doc.paragraphs))
                                track_table = "Streckentabelle" if language == "de" else "Track Table"
                                breaks = [p.text for p in doc.paragraphs if p.paragraph_format.page_break_before]
                                self.assertIn(track_table, breaks)
                                self.assertEqual(len(breaks), 3)
                            else:
                                import re
                                self.assertEqual(len(re.findall(rb"/Type /Page\b", path.read_bytes())), 3)
