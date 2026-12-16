"""Editable Word reports and the shared export workflow."""

import io
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

from matplotlib.figure import Figure

from GPXEditor import GPXEditorController, export_prepared_summary
from gpx_pdf_details import Checkpoint
from gpx_pdf_summary import PDFExportCancelled, SummaryOptions, SummarySnapshot, export_summary_pdf, report_output_path
from gpx_word_summary import export_summary_docx, require_word_export
from map_provider_utils import TileCacheMissError
from test_plot_rendering import fake_tiles, map_renderer


class ReportFormatTests(unittest.TestCase):
    def test_format_uses_only_report_extensions_and_keeps_dots_in_names(self):
        self.assertEqual(SummaryOptions().output_format, "pdf")
        for value in ("Trip 1.2", "Trip 1.2.pdf", "Trip 1.2.DOCX"):
            self.assertEqual(report_output_path(Path("reports") / value, "docx"), Path("reports/Trip 1.2.docx"))
        self.assertEqual(report_output_path("Trip.docx", "pdf"), Path("Trip.pdf"))

    def test_format_switch_updates_path_but_not_track_or_map_options(self):
        controller = SimpleNamespace(
            report_output_format=lambda: "docx",
            pdf_summary_path_field=Mock(stringValue=Mock(return_value="/tmp/My Trip.pdf")),
            pdfSummaryOptionsChanged_=Mock(), selected_nrs=[4, 8], pdf_summary_options={"include_overview": True},
        )
        GPXEditorController.reportFormatChanged_.callable(controller, None)
        controller.pdf_summary_path_field.setStringValue_.assert_called_once_with("/tmp/My Trip.docx")
        self.assertEqual(controller.selected_nrs, [4, 8])
        self.assertEqual(controller.pdf_summary_options, {"include_overview": True})

    def test_word_save_panel_uses_chosen_extension_and_directory(self):
        controller = SimpleNamespace(
            report_output_format=lambda: "docx",
            pdf_summary_path_field=Mock(stringValue=Mock(return_value="/tmp/My Trip.pdf")),
        )
        with patch("GPXEditor.NSSavePanel") as cls:
            panel = cls.savePanel.return_value
            panel.runModal.return_value = 0
            GPXEditorController.choosePdfSummaryOutput_.callable(controller, None)
        panel.setAllowedFileTypes_.assert_called_once_with(["docx"])
        panel.setNameFieldStringValue_.assert_called_once_with("My Trip.docx")
        self.assertEqual(str(panel.setDirectoryURL_.call_args.args[0].path()), "/tmp")
        controller.pdf_summary_path_field.setStringValue_.assert_not_called()

    def test_missing_word_dependency_stops_before_checkpoint_work(self):
        with patch.dict("sys.modules", {"docx": None}):
            with self.assertRaisesRegex(RuntimeError, r"requirements-report\.txt"):
                require_word_export()
            renderer = Mock()
            with self.assertRaisesRegex(RuntimeError, "Choose PDF|choose PDF"):
                export_prepared_summary("report.docx", object(), renderer, threading.Event(),
                                        Mock(), output_format="docx")
            renderer.prepare_checkpoint_data.assert_not_called()


@unittest.skipUnless(find_spec("docx"), "Word support requires requirements-report.txt")
class WordSummaryTests(unittest.TestCase):
    def test_summary_number_and_length_columns_expand_for_values_not_names(self):
        from docx import Document

        with tempfile.TemporaryDirectory() as directory:
            _, snapshot = map_renderer(directory)
            options = replace(snapshot.options, columns=("track_id", "name", "length"), language="de")
            first = replace(snapshot.tracks[0], length=20.4, track_id="1")
            widths = []
            for other in (first, replace(first, length=123456, track_id="126aa")):
                path = Path(directory) / "report.docx"
                export_summary_docx(path, replace(snapshot, tracks=(first, other), options=options))
                doc = Document(path)
                table = doc.tables[0]
                self.assertEqual(table.cell(0, 0).text, "Nr.")
                self.assertEqual(table.cell(2, 0).text, other.track_id)
                widths.append([column.width for column in table.columns])
                self.assertFalse(any(p.style.name == "Heading 1" and p.text == "Quellen und Lizenzen"
                                     for p in doc.paragraphs))
            self.assertGreater(widths[1][0], widths[0][0])
            self.assertGreater(widths[1][2], widths[0][2])
            self.assertLess(widths[1][1], widths[0][1])

    def test_native_table_is_editable_with_full_names_and_visible_only_totals(self):
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        with tempfile.TemporaryDirectory() as directory:
            _, snapshot = map_renderer(directory)
            path = Path(directory) / "summary.docx"
            original = snapshot.tracks[0]
            long_name = "Étape: " + ("Saint-Jean-Pied-de-Port " * 8).strip()
            tracks = (replace(original, name=long_name, track_id="7c"),
                      replace(original, hidden=True, length=99.0, track_id="8"))
            options = SummaryOptions(columns=("track_id", "name", "length"), scope="all",
                                     orientation="landscape", name_prefix="Étape: ", output_format="docx")
            with patch("contextily.plotting.bounds2img", side_effect=AssertionError("unexpected tiles")):
                export_prepared_summary(path, SummarySnapshot("Journey", tracks, options), None,
                                        threading.Event(), Mock(), output_format="docx")
            document = Document(path)
            self.assertGreater(document.sections[0].page_width, document.sections[0].page_height)
            self.assertEqual(document.paragraphs[0].style.name, "Title")
            table = document.tables[0]
            self.assertEqual([cell.text for cell in table.rows[1].cells], ["7c", long_name.removeprefix("Étape: "), "1.1"])
            for label, row in zip(("Total", "Average"), table.rows[-2:]):
                self.assertEqual(len(row._tr.tc_lst), 2)
                self.assertEqual(row._tr.tc_lst[0].grid_span, 2)
                self.assertEqual(row.cells[0].text, label)
                self.assertEqual(row.cells[0].paragraphs[0].alignment, WD_ALIGN_PARAGRAPH.LEFT)
                self.assertEqual(row.cells[-1].text, "1.1")
            self.assertTrue(table.rows[0]._tr.xpath("./w:trPr/w:tblHeader"))
            self.assertFalse(document.inline_shapes)
            table.cell(1, 1).text = "Edited in Word"
            document.save(path)
            self.assertEqual(Document(path).tables[0].cell(1, 1).text, "Edited in Word")

    def test_aggregate_labels_fit_when_name_is_omitted(self):
        from docx import Document

        with tempfile.TemporaryDirectory() as directory:
            _, snapshot = map_renderer(directory)
            path = Path(directory) / "summary.docx"
            for columns, first_heading in ((("length",), ""), (("track_id", "length"), "Nr.")):
                with self.subTest(columns=columns):
                    options = replace(snapshot.options, columns=columns, language="de")
                    export_summary_docx(path, replace(snapshot, options=options))
                    document = Document(path)
                    self.assertEqual(next(p.text for p in document.paragraphs if p.style.name == "Heading 1"),
                                     "Streckentabelle")
                    self.assertEqual(document.paragraphs[1].text, "Inhaltsverzeichnis")
                    table = document.tables[0]
                    self.assertEqual(table.cell(0, 0).text, first_heading)
                    for label, row in zip(("Gesamt", "Mittel"), table.rows[-2:]):
                        self.assertEqual([cell.text for cell in row.cells], [label, "1,1"])
                        self.assertEqual(len(row._tr.tc_lst), 2)

    def test_maps_profiles_and_checkpoint_text_share_existing_renderer(self):
        from docx import Document
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.docx"
            renderer, snapshot = map_renderer(directory)
            options = replace(snapshot.options, output_format="docx")
            date = datetime(2026, 6, 5, 12, 0, tzinfo=timezone.utc)
            snapshot = replace(snapshot, options=options, tracks=(replace(snapshot.tracks[0], date=date),))
            renderer.options = options
            markers = (Checkpoint(0, 47.30, 5., 200., 0., date, place="Dijon",
                                  place_detail="Rue de la Liberté", weather="21°", weather_code=0),)
            renderer.checkpoint_cache[renderer.tracks[0].nr] = markers
            with patch("contextily.plotting.bounds2img", side_effect=fake_tiles) as tiles, \
                 patch("matplotlib.pyplot.figure", side_effect=AssertionError("GUI figure")), \
                 patch.object(Figure, "savefig", autospec=True, side_effect=Figure.savefig) as saves, \
                 ThreadPoolExecutor(1) as worker:
                worker.submit(export_prepared_summary, path, snapshot, renderer, renderer.cancel,
                              Mock(), output_format="docx").result()
            self.assertEqual(tiles.call_count, 2)
            self.assertEqual(saves.call_count, 4)
            self.assertTrue(all(call.kwargs.get("format") == "png" for call in saves.call_args_list))
            doc = Document(path)
            headings = [p for p in doc.paragraphs if p.style.style_id == "Heading1"]
            self.assertEqual([p.text for p in headings],
                             ["Track Table", "Overview Map (1 track)", "Stage 1: Attribution regression (1.1 km)",
                              "Sources and licences"])
            self.assertTrue(headings[0].style.element.xpath("./w:pPr/w:outlineLvl[@w:val='0']"))
            summary_table = doc.tables[0]
            labels = [cell.text for cell in summary_table.rows[0].cells]
            index = labels.index("Date")
            self.assertEqual(labels[index:index + 2], ["Date", "Time"])
            cells = summary_table.rows[1].cells[index:index + 2]
            self.assertEqual([cell.text for cell in cells], ["2026-06-05", date.astimezone().strftime("%H:%M")])
            self.assertTrue(all(cell._tc.xpath("./w:tcPr/w:noWrap") for cell in cells))
            overview = doc.tables[1]
            self.assertEqual((len(overview.rows), len(overview.columns)), (2, 5))
            self.assertTrue(overview.cell(0, 0).text.startswith("Length "))
            self.assertTrue(overview.cell(1, 0).text.startswith("Ø Length "))
            self.assertTrue(overview.cell(0, 4).text.startswith("Ø Speed "))
            self.assertTrue(overview.cell(1, 4).text.startswith(("Ø Speed in motion ", "Ø Mov. speed ")))
            for table in (summary_table, doc.tables[-1]):
                self.assertTrue(all(cell.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
                                    for cell in table.rows[0].cells))
            self.assertLess(doc.sections[0].page_width, doc.sections[0].page_height)
            self.assertEqual(len(doc.inline_shapes), 4)
            custom_alt = [shape._inline.docPr.get("descr") for shape in doc.inline_shapes]
            self.assertTrue(any("Elevation profile: Overview" == text for text in custom_alt))
            self.assertTrue(any(text.startswith("Route map: Stage") for text in custom_alt))
            self.assertIn("Dijon, Rue de la Liberté", [cell.text for cell in doc.tables[-1].rows[-1].cells])
            self.assertIn("Sun 21°", [cell.text for cell in doc.tables[-1].rows[-1].cells])
            self.assertEqual(sum("Open-Meteo.com" in p.text for p in doc.paragraphs), 1)
            self.assertEqual(sum("CC BY 4.0" in p.text for p in doc.paragraphs), 1)
            self.assertTrue(doc.tables[-1].rows[0]._tr.xpath(".//w:hyperlink"))
            with ZipFile(path) as package:
                self.assertIsNone(package.testzip())
                names = [name for name in package.namelist() if name.startswith("word/media/")]
                self.assertGreaterEqual(len(names), 2)
                for name in names:
                    with Image.open(io.BytesIO(package.read(name))) as image:
                        self.assertGreater(min(image.size), 0)
                        self.assertIsNotNone(image.getbbox())

    def test_cancelled_and_failed_exports_leave_previous_word_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "report.docx"
            path.write_bytes(b"previous")
            renderer, snapshot = map_renderer(directory)
            with patch("contextily.plotting.bounds2img", side_effect=RuntimeError("provider unavailable")), \
                 self.assertRaisesRegex(RuntimeError, "provider unavailable"):
                export_summary_docx(path, snapshot, renderer=renderer)
            self.assertEqual(path.read_bytes(), b"previous")
            cancel = threading.Event()
            with self.assertRaises(PDFExportCancelled):
                export_summary_docx(path, snapshot, cancel=cancel,
                                    progress=lambda value: cancel.set() if "Saving" in value else None)
            self.assertEqual(path.read_bytes(), b"previous")
            self.assertEqual(list(Path(directory).glob(".report-*.docx")), [])

    def test_osm_cache_only_word_export_does_not_send_requests(self):
        with tempfile.TemporaryDirectory() as directory:
            renderer, snapshot = map_renderer(directory, provider="osm")
            path = Path(directory) / "report.docx"
            self.assertTrue(renderer.map_cache_only)
            with patch("contextily.tile.requests.get") as request, self.assertRaises(TileCacheMissError):
                export_summary_docx(path, snapshot, renderer=renderer)
            request.assert_not_called()
            self.assertFalse(path.exists())

    def test_word_reuses_warm_pdf_tiles(self):
        from PIL import Image

        png = io.BytesIO()
        Image.new("RGB", (256, 256), "lightblue").save(png, "PNG")
        response = Mock(content=png.getvalue(), status_code=200, headers={"Content-Type": "image/png"})
        with tempfile.TemporaryDirectory() as directory:
            renderer, snapshot = map_renderer(directory, provider="osm")
            renderer.map_cache_only = False
            with patch("contextily.tile.requests.get", return_value=response) as request:
                export_summary_pdf(Path(directory) / "first.pdf", snapshot, map_pages=renderer.write_pages)
                self.assertGreater(request.call_count, 0)
            renderer, snapshot = map_renderer(directory, provider="osm")
            renderer.options = replace(snapshot.options, output_format="docx")
            with patch("contextily.tile.requests.get", side_effect=AssertionError("unexpected network")) as request:
                path = Path(directory) / "second.docx"
                export_summary_docx(path, replace(snapshot, options=renderer.options), renderer=renderer)
                request.assert_not_called()
                self.assertTrue(path.is_file())
