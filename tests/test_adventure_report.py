"""Combined Adventure reports preserve track selection, order and pagination."""

from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from adventure_report import (
    AdventureReportOptions, ReportTrack, adventure_volumes, export_adventure_report, report_blocks,
    report_destination_signature, select_report_content,
)
from gpx_pdf_summary import SummaryOptions, SummarySnapshot, PDFExportCancelled, summary_rows, summary_track
from photo_report import PhotoSection, PhotoReference, inspect_photos, photo_sections
from report_progress import ReportProgress
import test_photo_report
from GPSTrackShowGUI import parse_slideshow_control_line, IMAGE_EXTENSIONS
from test_plot_rendering import fake_tiles, map_renderer


class SharedReportSelectionTests(unittest.TestCase):
    def test_selecting_a_member_of_a_stage_does_not_pick_its_siblings_photos(self):
        tracks = tuple(SimpleNamespace(nr=n, stage_number=7, hidden=n == 2) for n in (1, 2, 3))
        rows = tuple({"internal_id": track.nr, "stage_number": 7, "hidden": track.hidden} for track in tracks)
        lines = ("#Map: group.png", "#Track: internal_id=1", "one.jpg",
                 "#Track: internal_id=2, before", "two.jpg", "two.jpg",
                 "#Track: internal_id=3", "three.jpg", "#MediaMap: another.png", "loose.jpg")
        photos = photo_sections(lines, parse_slideshow_control_line, rows, IMAGE_EXTENSIONS, include_hidden=True)
        chosen, sections = select_report_content(tracks, photos, "selected", [2])
        self.assertEqual((chosen, sections), ((), ()))
        chosen, sections = select_report_content(tracks, photos, "selected", [3])
        self.assertEqual(chosen, (tracks[2],))
        self.assertEqual([[p.name for p in section.photos] for section in sections], [["three.jpg"]])
        chosen, sections = select_report_content(tracks, photos, "visible", unassigned=True)
        self.assertEqual(chosen, (tracks[0], tracks[2]))
        self.assertEqual([[p.name for p in section.photos] for section in sections],
                         [["one.jpg", "three.jpg"], ["loose.jpg"]])
        self.assertEqual(len(select_report_content(tracks, photos, "stages", stage_text="7")[0]), 2)

    def test_ambiguous_legacy_photos_require_opt_in_and_never_target_a_track(self):
        tracks = tuple(SimpleNamespace(nr=n, stage_number=7, hidden=False) for n in (1, 2))
        photo = PhotoReference(1, "same.jpg")
        section = PhotoSection(1, 7, "Track", "", "track", (photo,), (1, 2))
        self.assertFalse(select_report_content(tracks, [section], "selected", [2])[1])
        self.assertFalse(select_report_content(tracks, [section], "selected", [1, 2])[1])
        self.assertFalse(select_report_content(tracks, [section], "all")[1])
        self.assertEqual(select_report_content(tracks, [section], "all", unassigned=True)[1], (section,))
        self.assertEqual(select_report_content((), [section], "stages", stage_text="7")[1], (section,))

    def test_nonconsecutive_same_stage_kept_in_one_volume_in_table_order(self):
        from adventure_report import ReportBlock
        refs = (PhotoReference(1, "same.jpg"),) * 600
        section = PhotoSection(1, 7, "Stage", "", "track", refs)
        blocks = (ReportBlock("table"), ReportBlock("overview"),
                  ReportBlock("photos", stage_key=("stage", 7), photos=(section,)),
                  ReportBlock("photos", stage_key=("stage", 8), photos=(section,)),
                  ReportBlock("photos", stage_key=("stage", 7), photos=(section,)),
                  ReportBlock("photos", stage_key=("stage", 9), photos=(section,)))
        self.assertEqual(adventure_volumes(blocks), (blocks[:5], blocks[5:]))


class ExportApprovalTests(unittest.TestCase):
    def test_photo_catalog_never_inspects_files_or_resolves_legacy_photo_metadata(self):
        from cocoa_adventure_export import read_export_catalog
        from photo_report import PhotoReportSource

        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = PhotoReportSource(root, root / "story.lst", "Tour", "en", 200, frozenset(IMAGE_EXTENSIONS),
                lines=("#Map: 1.png", "#Map: 2.png", "a.jpg", "# disabled.jpg"), include_hidden=True,
                track_rows=tuple(dict(internal_id=n, stage_number=n, track_plot_image_filename=f"{n}.png") for n in (1, 2)))
            with patch("photo_report._legacy_photo_owner", side_effect=AssertionError("photo metadata checked")), \
                 patch("photo_report._photo_dimensions", side_effect=AssertionError("image opened")):
                lines, sections = read_export_catalog(source, parse_slideshow_control_line, Event())
            self.assertEqual(lines, source.lines)
            tracks = (SimpleNamespace(nr=1, stage_number=1, hidden=False), SimpleNamespace(nr=2, stage_number=2, hidden=False))
            _, estimated = select_report_content(tracks, sections, "stages", stage_text="1", estimate=True)
            self.assertEqual([[p.name for p in section.photos] for section in estimated], [["a.jpg"]])

    def test_export_asks_before_preparing_renderer_or_inspecting_photos(self):
        from AppKit import NSAlertFirstButtonReturn
        from cocoa_adventure_export import AdventureExportController, prepare_export_photos
        from photo_report import PhotoReportSource

        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "old.docx"
            path.write_text("original")
            options = AdventureReportOptions(SummaryOptions(output_format="docx", include_track_maps=True), table=False, photos=True)
            sections = tuple(PhotoSection(n, n, f"Stage {n}", "", "track", (PhotoReference(n, "a.jpg", n),) * count,
                                         (n,)) for n, count in ((1, 1000), (2, 1)))
            tracks = tuple(SimpleNamespace(nr=n, stage_number=n, hidden=False, metrics={"length_km": 5},
                                           metrics_dirty=False, name=f"Stage {n}") for n in (1, 2))
            for responses, expected in (((1, 0), ["split", "replace", "renderer", "inspect"]),
                                        ((0,), ["split", "renderer", "inspect"]),
                                        ((4,), ["split"]), ((1, 1), ["split", "replace"])):
                with self.subTest(responses=responses):
                    called = []
                    choices = iter(responses)

                    def confirm(title, _details, _buttons):
                        called.append("split" if title.startswith("Split") else "replace")
                        return NSAlertFirstButtonReturn + next(choices)

                    source = PhotoReportSource(root, root / "story.lst", "Tour", "en", 200, frozenset(IMAGE_EXTENSIONS))
                    controller = SimpleNamespace(future=None, window=Mock(), project=root, source=source,
                        control_lines=None, catalog_signature=None, catalog_lines=("a.jpg",),
                        parse_row=parse_slideshow_control_line,
                        _catalog_signature=lambda: None, switches={"C": Mock()}, sections=sections,
                        editor=SimpleNamespace(current_output_path=lambda: None), title_field=Mock(),
                        _options=lambda: options, _output=lambda: path, _track_data_loading=lambda: False,
                        _selection_inputs=lambda: (tracks, "visible", (), "", False), _confirm=confirm,
                        _status=Mock(), _remember_preferences=Mock(), _refresh_catalog_tracks=Mock(),
                        _map_renderer=lambda *_args: called.append("renderer") or SimpleNamespace(project_parameters={}),
                        _run=lambda kind, work, *_args, **_kwargs: called.append(kind) if work is prepare_export_photos else None)
                    controller._approve_output = lambda *args: AdventureExportController._approve_output(controller, *args)
                    with patch("cocoa_adventure_export.track_ids", return_value={1: "1", 2: "2"}), \
                         patch("cocoa_adventure_export.summary_track", return_value=SimpleNamespace(hidden=False)), \
                         patch("cocoa_adventure_export.checkpoint_phase_enabled", return_value=False), \
                         patch("gpx_word_summary.require_word_export"):
                        AdventureExportController.exportReport_.callable(controller, None)
                    self.assertEqual(called, expected)
                    self.assertEqual(path.read_text(), "original")

    def test_existing_or_new_destination_changed_since_approval_is_not_replaced(self):
        from adventure_report import ReportBlock

        with TemporaryDirectory() as directory:
            path = Path(directory) / "report.docx"
            options = AdventureReportOptions(SummaryOptions(output_format="docx"))
            snapshot = SummarySnapshot("Tour", (), options.summary)
            for previous in (None, "approved original"):
                with self.subTest(previous=previous):
                    path.unlink(missing_ok=True)
                    if previous is not None:
                        path.write_text(previous)
                    signature = report_destination_signature(path)

                    def write(temporary, *_args):
                        temporary.write_text("exported")
                        path.write_text("different file")

                    with patch("adventure_report._write_word", side_effect=write):
                        with self.assertRaisesRegex(ValueError, "output file changed"):
                            export_adventure_report(path, snapshot, options, ((ReportBlock("table"),),), None,
                                                    Event(), ReportProgress(), expected_destination=signature)
                    self.assertEqual(path.read_text(), "different file")


class PreparedPhotoExportTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        from photo_report import PhotoReportSource
        from report_photo_cache import ReportPhotoCache

        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.cache = ReportPhotoCache(self.root / "cache")
        for name, color in (("one.jpg", "orange"), ("two.jpg", "blue")):
            Image.new("RGB", (1000, 650), color).save(self.root / name)
        self.source = PhotoReportSource(self.root, self.root / "story.lst", "Tour", "en", 144,
            frozenset(IMAGE_EXTENSIONS), lines=("#Date: 2020-06-01", "one.jpg", "two.jpg", "one.jpg"))

    def prepare(self, fmt, *, dpi=144, cancel=None, source=None):
        from cocoa_adventure_export import prepare_export_photos

        options = AdventureReportOptions(SummaryOptions(output_format=fmt), table=False, photos=True,
                                         photo_dpi=dpi, density=3)
        snapshot = SummarySnapshot("Tour", (), options.summary)
        with patch("report_photo_cache.ReportPhotoCache", return_value=self.cache):
            sections, errors = prepare_export_photos(source or self.source, parse_slideshow_control_line,
                ((), "visible", (), "", False, ()), snapshot, options, (), cancel or Event(), ReportProgress())
        return options, snapshot, sections, errors

    def test_cold_and_warm_pdf_and_word_use_prepared_images_without_reopening_originals(self):
        from photo_report import _thumbnail

        for fmt in ("pdf", "docx"):
            with self.subTest(format=fmt):
                with patch("photo_report._thumbnail", wraps=_thumbnail) as decode:
                    options, snapshot, sections, errors = self.prepare(fmt)
                self.assertEqual(decode.call_count, 2)
                self.assertFalse(errors)
                photos = sections[0].photos
                self.assertEqual(photos[0].prepared_path, photos[2].prepared_path)
                blocks = report_blocks(snapshot, options, sections)
                output = self.root / f"report.{fmt}"
                with patch("photo_report._image_source", side_effect=AssertionError("opened original while writing")):
                    export_adventure_report(output, snapshot, options, (blocks,), None, Event(), ReportProgress())
                    _, _, warm, errors = self.prepare(fmt)
                self.assertTrue(output.is_file())
                self.assertFalse(errors)
                self.assertEqual(warm[0].photos[0].prepared_path.read_bytes(), photos[0].prepared_path.read_bytes())

    def test_changed_source_is_rechecked_and_dpi_change_reuses_dimensions(self):
        from PIL import Image
        from photo_report import _photo_dimensions, _thumbnail

        self.prepare("docx")
        Image.new("RGB", (1000, 650), "red").save(self.root / "two.jpg")
        with patch("photo_report._photo_dimensions", wraps=_photo_dimensions) as read, \
             patch("photo_report._thumbnail", wraps=_thumbnail) as decode:
            _, _, sections, errors = self.prepare("docx")
        self.assertFalse(errors)
        self.assertEqual(len(sections[0].photos), 3)
        self.assertEqual(decode.call_count, 1)
        read.assert_called_once_with((self.root / "two.jpg").resolve(), validate=False)
        with patch("photo_report._photo_dimensions", side_effect=AssertionError("dimensions should be cached")), \
             patch("photo_report._thumbnail", wraps=_thumbnail) as decode:
            _, _, _, errors = self.prepare("docx", dpi=200)
        self.assertFalse(errors)
        self.assertEqual(decode.call_count, 2)

    def test_late_decode_failure_is_reported_for_each_occurrence(self):
        from photo_report import _print_jpeg

        def decode(photo, size, **kwargs):
            if photo.path.name == "one.jpg":
                raise ValueError("Unreadable image")
            return _print_jpeg(photo, size, **kwargs)

        with patch("photo_report._print_jpeg", side_effect=decode) as checked:
            _, _, sections, errors = self.prepare("pdf")
        self.assertEqual(checked.call_count, 2)
        self.assertEqual([photo.path.name for photo in sections[0].photos], ["two.jpg"])
        self.assertEqual([error.split(":")[0] for error in errors], ["Row 2", "Row 4"])

    def test_eviction_does_not_remove_images_needed_by_a_running_export(self):
        _, _, sections, _ = self.prepare("docx")
        photo = sections[0].photos[0]
        dimension_size = sum(path.stat().st_size for path in self.cache.directory.glob("*/*/dimensions.json"))
        with patch("report_photo_cache.MAX_BYTES", dimension_size):
            self.cache.prune()
        self.assertFalse(tuple(self.cache.directory.glob("*/*/*.jpeg")))
        self.assertEqual(self.cache.dimensions(photo.path, photo.signature), photo.dimensions)
        self.assertTrue(photo.prepared_path.read_bytes().startswith(b"\xff\xd8"))

    def test_cancelled_preparation_releases_scratch_without_discarding_successful_checks(self):
        from photo_report import _print_jpeg

        cancel = Event()

        def decode(photo, size, **kwargs):
            result = _print_jpeg(photo, size, **kwargs)
            cancel.set()
            return result

        with patch("photo_report._print_jpeg", side_effect=decode):
            with self.assertRaises(PDFExportCancelled):
                self.prepare("docx", cancel=cancel)
        self.assertEqual(len(tuple(self.cache.directory.glob("*/*/dimensions.json"))), 1)
        self.assertFalse(tuple(self.cache.directory.glob("report-photo-job-*")))


class ExportPreferenceTests(unittest.TestCase):
    def test_offline_uses_checkpoints_without_retrieval(self):
        from gpx_pdf_summary import pdf_report_parameters

        options = SummaryOptions(work_offline=True, retrieve_checkpoint_places=True,
                                 retrieve_checkpoint_weather=True)
        settings = pdf_report_parameters({}, options)
        self.assertTrue(settings["pdf.checkpoint_places"])
        self.assertTrue(settings["pdf.checkpoint_weather"])
        self.assertFalse(settings["pdf.retrieve_checkpoint_data"])

    def test_open_export_passes_callbacks_to_retained_dialog(self):
        from cocoa_adventure_export import AdventureExportController, show_adventure_export
        from unittest.mock import Mock

        control_lines = ("#Date: 2026-01-01",)
        dialog = SimpleNamespace(
            window=Mock(), future=None, project_key=None, _layout=Mock(),
            _load_preferences=Mock(), _load_catalog=Mock(),
        )
        dialog.present = lambda *args, **kwargs: AdventureExportController.present(dialog, *args, **kwargs)
        owner = SimpleNamespace(
            adventure_export_controller=dialog, parameters={},
            photo_report_control_lines=Mock(return_value=control_lines),
        )
        path = Path("/tmp/adventure/control.lst")
        source = SimpleNamespace(control_file=path)
        show_adventure_export(owner, path.parent, "Tour", editor=None, parameters=owner.parameters,
                              settings=None, source=source)
        dialog.window.makeKeyAndOrderFront_.assert_called_once_with(None)
        dialog._load_catalog.assert_called_once_with()
        self.assertIsNone(dialog.remember)
        self.assertEqual(dialog.control_lines(path), control_lines)
        owner.parameters = {"pdf.map_dpi": 600}
        self.assertIs(dialog.current_parameters(), owner.parameters)

    def test_preferences_belong_to_adventure_file_not_its_folder(self):
        from cocoa_adventure_export import show_adventure_export
        from unittest.mock import Mock

        with TemporaryDirectory() as directory:
            root = Path(directory)
            first = {"export_options": {"destination": "one.pdf"}}
            second = {"export_options": {"destination": "two.docx"}}
            dialog = Mock()
            owner = SimpleNamespace(adventure_file=root / "One.adv", adventure_payload=first,
                                    adventure_export_controller=dialog, workspaceDocumentDidChange_=Mock())
            show_adventure_export(owner, root, "One", editor=None, parameters={}, settings=None)
            old = dialog.present.call_args.kwargs
            owner.adventure_file, owner.adventure_payload = root / "Two.adv", second
            show_adventure_export(owner, root, "Two", editor=None, parameters={}, settings=None)
            new = dialog.present.call_args.kwargs
            self.assertNotEqual(old["key"], new["key"])
            self.assertEqual(old["saved"]["destination"], "one.pdf")
            self.assertEqual(new["saved"]["destination"], "two.docx")
            old["remember"]({"destination": "obsolete.pdf"})
            new["remember"]({})
            self.assertEqual(first["export_options"], {"destination": "one.pdf"})
            self.assertEqual(second["export_options"], {})
            owner.workspaceDocumentDidChange_.assert_called_once_with("Export options")

    def test_roundtrip_project_relative_output_and_reset_defaults(self):
        from cocoa_adventure_export import AdventureExportController
        from unittest.mock import Mock

        class Field:
            def __init__(self, value=None, count=2):
                self.value = value
                self.count = count
            def setStringValue_(self, value): self.value = value
            def stringValue(self): return self.value
            def setState_(self, value): self.value = value
            def state(self): return self.value
            def selectItemAtIndex_(self, value): self.value = value
            def indexOfSelectedItem(self): return self.value
            def numberOfItems(self): return self.count

        controller = SimpleNamespace(
            project=Path("/tmp/adventure"), default_title="Tour", parameters={
                "pdf.language": "de", "pdf.stage_heading_identity": "name", "pdf.stage_heading_details": "date"},
            editor=object(), source=object(), remember=Mock(), columns={"name": Field()},
            split_large_files=Field(count=3),
            _layout=Mock(), _selection_status=Mock(), future=None,
        )
        text = {key: Field() for key in ("title", "destination", "numbers", "prefix", "density",
                                         "document_dpi", "map_dpi", "photo_dpi")}
        report_defaults = ("section_A", "include_table", "include_overview", "overview_profile",
                           "section_B", "statistics", "stage_profile")
        checks = {key: Field() for key in (*report_defaults, "section_C", "section_D", "column_name")}
        popups = {key: Field(count=4 if key == "scope" else 2) for key in ("scope", "format", "orientation", "language")}
        controller._preference_fields = lambda: (text, checks, popups)
        controller._load_preferences = lambda values: AdventureExportController._load_preferences(controller, values)
        saved = {"format": 1, "section_B": False, "section_C": True, "destination": "exports/report.docx",
                 "scope": 3, "numbers": "7-9", "photo_dpi": "144", "stage_profile": False,
                 "include_overview": False, "overview_profile": False, "split_large_files": "never"}
        controller._load_preferences(saved)
        self.assertEqual(text["destination"].value, "/tmp/adventure/exports/report.docx")
        AdventureExportController._remember_preferences(controller)
        remembered = controller.remember.call_args.args[0]
        self.assertEqual({key: remembered[key] for key in saved}, saved)
        self.assertFalse(any("stage_heading" in key for key in remembered))
        controller._load_preferences({"destination": "/outside/report.pdf"})
        self.assertEqual(text["destination"].value, "/outside/report.pdf")
        self.assertEqual(controller.split_large_files.value, 0)
        controller._load_preferences({"split_large_files": "always"})
        self.assertEqual(controller.split_large_files.value, 1)
        AdventureExportController.resetExportOptions_.callable(controller, None)
        self.assertEqual(text["destination"].value, "/tmp/adventure/Tour.pdf")
        self.assertEqual(popups["language"].value, 1)
        self.assertTrue(all(checks[key].value for key in report_defaults))
        self.assertFalse(checks["section_C"].value)
        self.assertFalse(checks["section_D"].value)
        self.assertEqual(controller.split_large_files.value, 0)
        controller.remember.assert_called_with({})
        self.assertEqual(controller.parameters["pdf.stage_heading_identity"], "name")
        self.assertEqual(controller.parameters["pdf.stage_heading_details"], "date")

        controller.editor = None
        controller._load_preferences(None)
        self.assertFalse(checks["section_A"].value)
        self.assertFalse(checks["section_B"].value)
        self.assertTrue(checks["section_C"].value)

        controller.editor, controller.remember = object(), None
        controller._load_preferences(None)
        self.assertTrue(checks["include_table"].value)
        self.assertFalse(checks["include_overview"].value)
        self.assertFalse(checks["section_B"].value)


class AdventureReportOutputTests(unittest.TestCase):
    def test_pdf_flows_slideshow_photos_on_the_actual_last_diary_page(self):
        from docx import Document
        from PIL import Image
        from adventure_report import ReportBlock, _write_pdf
        from photo_report import Photo, PhotoPage, PhotoPlacement
        from report_diary import read_diary
        import adventure_report
        import Quartz as q
        from Foundation import NSURL

        with TemporaryDirectory() as work:
            root = Path(work)
            source = root / "diary.docx"
            doc = Document()
            doc.add_heading("Etappe 1", 1)
            doc.add_paragraph("Diary text before the slideshow.")
            doc.save(source)
            diary = read_diary(source)
            prepared = root / "print.jpeg"
            Image.new("RGB", (96, 64), "blue").save(prepared)
            originals = [root / f"missing-{i}.jpg" for i in range(3)]
            photos = tuple(Photo(PhotoReference(i, path.name), path, 1.5, (), prepared_path=prepared)
                           for i, path in enumerate(originals))
            section = PhotoSection(1, 1, "Tour", "", "track", photos, (1,))
            placements = tuple(PhotoPlacement(photo, 36., 36. + i * 75, 110., 110 / 1.5)
                               for i, photo in enumerate(photos))
            photo_block = ReportBlock("photos", "Tour", 1, ("stage", 1), (section,), False, "Tour")
            diary_block = ReportBlock("diary", "Tour", 1, ("stage", 1), heading=False, stage_header="Tour",
                                      diary_sections=diary.sections)
            summary = SummaryOptions(output_format="pdf")
            snapshot = SummarySnapshot("Tour", (), summary)
            options = AdventureReportOptions(summary, table=False, diary=diary)
            cancel, progress = Event(), ReportProgress()
            progress.start_phase("Writing", 3, "Writing test report")
            plan = ((diary_block, None), (photo_block, PhotoPage(section, True, placements)))
            path = root / "merged.pdf"
            with patch("adventure_report.draw_pdf_photo", wraps=adventure_report.draw_pdf_photo) as draw:
                _write_pdf(path, plan, snapshot, options, None, cancel, progress)
            pdf = q.CGPDFDocumentCreateWithURL(NSURL.fileURLWithPath_(str(path)))
            self.assertEqual(q.CGPDFDocumentGetNumberOfPages(pdf), 1)
            drawn = [call.args[2] for call in draw.call_args_list]
            self.assertEqual([p.photo.path for p in drawn], originals)
            self.assertGreater(drawn[0].y, 36. + 20)
            self.assertFalse(any(path.exists() for path in originals))

    def test_interrupted_export_keeps_completed_pages_and_releases_plot_lock(self):
        from map_provider_utils import TileTransferPaused
        from plot_rendering import PLOT_RENDER_LOCK
        from report_progress import ReportProgress
        from time import monotonic, sleep

        for output_format in ("pdf", "docx"):
            with self.subTest(output_format=output_format), TemporaryDirectory() as directory:
                renderer, snapshot, _ = self.fixture(directory, output_format=output_format)
                options = AdventureReportOptions(replace(snapshot.options, include_track_maps=True))
                snapshot = replace(snapshot, options=options.summary)
                blocks = report_blocks(snapshot, options, ())
                path = Path(directory) / f"report.{output_format}"
                path.write_bytes(b"previous")
                finished, progress = Mock(), ReportProgress()
                draw = renderer.make_pdf_map_figure
                calls = []

                def interrupt_once(*args, **kwargs):
                    calls.append(args[1])
                    if len(calls) == 2:
                        raise TileTransferPaused("connection lost")
                    return draw(*args, **kwargs)

                def export():
                    try:
                        finished(export_adventure_report(path, snapshot, options, (blocks,),
                                                        renderer, renderer.cancel, progress))
                    except Exception as exc:
                        finished(exc)

                renderer.map_pause_on_transfer_failure = True
                renderer.progress = progress
                network = SimpleNamespace(offline=output_format == "pdf")
                with patch.object(renderer, "make_pdf_map_figure", side_effect=interrupt_once), \
                     patch("GPXEditor.network_availability", network), \
                     patch("contextily.plotting.bounds2img", side_effect=fake_tiles):
                    worker = Thread(target=export)
                    worker.start()
                    try:
                        deadline = monotonic() + 8
                        while worker.is_alive() and not progress.snapshot().retry_available and monotonic() < deadline:
                            sleep(.02)
                        state = progress.snapshot()
                        self.assertTrue(state.retry_available)
                        self.assertGreater(state.current, 0)
                        self.assertTrue(PLOT_RENDER_LOCK.acquire(timeout=1))
                        PLOT_RENDER_LOCK.release()
                        self.assertEqual(path.read_bytes(), b"previous")
                        if network.offline:
                            network.offline = False
                        else:
                            renderer.map_retry_requested.set()
                        worker.join(8)
                        finished.assert_called_once_with(path)
                        self.assertEqual(calls, ["overview", "track", "track"])
                    finally:
                        renderer.cancel.set()
                        worker.join(8)

    def fixture(self, path, *, output_format="pdf", orientation="portrait"):
        renderer, snapshot = map_renderer(path)
        track = renderer.tracks[0]
        track.set_stage_number(7)
        renderer.track_ids[track.nr] = "7b"
        summary = replace(snapshot.options, language="de", output_format=output_format, orientation=orientation)
        renderer.options = summary
        snapshot = SummarySnapshot("Adventure heading", (summary_track(track, 1, renderer.track_ids),), summary)
        source, refs = test_photo_report.PhotoExportTests().fixture(Path(path))
        source_photos, _ = inspect_photos(source, refs, Event(), ReportProgress())
        first = source_photos[0]
        photos = tuple(replace(p, reference=replace(p.reference, track_id=track.nr)) for p in first.photos[:4])
        return renderer, snapshot, (replace(first, photos=photos, number=7, track_ids=(track.nr,)),)

    def test_all_section_combinations(self):
        with TemporaryDirectory() as directory:
            renderer, snapshot, photos = self.fixture(directory)
            for table, overview, maps, include_photos in ((True, False, False, False), (False, True, False, False),
                (False, False, True, False), (False, False, False, True), (True, True, True, True)):
                summary = replace(snapshot.options, include_track_maps=maps, include_overview=overview)
                options = AdventureReportOptions(summary, table=table, photos=include_photos, density=2)
                blocks = report_blocks(snapshot, options, photos if include_photos else ())
                self.assertEqual([block.kind for block in blocks],
                                 [key for key, enabled in zip(("table", "overview", "track", "photos"),
                                  (table, overview, maps, include_photos)) if enabled])
                if include_photos:
                    self.assertIs(blocks[-1].heading, not maps)
                    if maps:
                        self.assertEqual(blocks[-1].stage_header, "Etappe 7b: Attribution regression")

    def test_summary_number_matches_track_and_photo_headings(self):
        with TemporaryDirectory() as directory:
            renderer, snapshot, photos = self.fixture(directory)
            track = renderer.tracks[0]
            options = AdventureReportOptions(snapshot.options, photos=True)
            for stage, identity, number in ((7, "7b", "7b"), (7, "", "7"), (None, "", "")):
                with self.subTest(stage=stage, identity=identity):
                    track.set_stage_number(stage)
                    renderer.track_ids[track.nr] = identity
                    current = replace(snapshot, tracks=(summary_track(track, 1, renderer.track_ids),))
                    self.assertIsNotNone(track.track_number)
                    self.assertEqual(summary_rows(current)[0].cells[0], number)
                    expected = f"Etappe {number}: {track.name}" if number else track.name
                    order = (ReportTrack(track.nr, stage, identity, track.name),)
                    blocks = report_blocks(current, options, photos, ordered_tracks=order)
                    self.assertEqual(renderer.map_jobs()[-1][2], expected)
                    self.assertEqual([(block.kind, block.title, block.stage_header) for block in blocks[-2:]],
                                     [("track", expected, expected), ("photos", expected, expected)])

    def test_headingless_track_stays_out_of_contents_and_is_a_diary_merge_target(self):
        from datetime import date, datetime, timezone
        from docx import Document
        from cocoa_adventure_export import _read_merge_review
        from report_diary import DiaryReportTrack
        from report_diary_review import word_report_review
        from report_diary_word import merge_diary_groups, merge_existing_report, read_existing_report

        with TemporaryDirectory() as directory:
            root = Path(directory)
            renderer, snapshot, photos = self.fixture(root, output_format="docx")
            track = renderer.tracks[0]
            track.metrics["time"] = datetime(2024, 7, 24, 12, tzinfo=timezone.utc)
            renderer.project_parameters.update({"pdf.stage_heading_identity": "none",
                                                "pdf.stage_heading_details": "none"})
            summary = replace(snapshot.options, include_overview=False, elevation_profile=False)
            options = AdventureReportOptions(summary, table=False, photos=True, document_dpi=72, map_dpi=72)
            blocks = report_blocks(snapshot, options, photos)
            self.assertEqual([block.stage_header for block in blocks], ["Etappe 7b: Attribution regression"] * 2)
            with patch("contextily.plotting.bounds2img", side_effect=fake_tiles):
                source = export_adventure_report(root / "track.docx", snapshot, options, (blocks,), renderer,
                                                 Event(), ReportProgress())
            chapter, = read_existing_report(source).chapters
            self.assertEqual((chapter.title, chapter.day, chapter.track_id), ("", date(2024, 7, 24), track.nr))
            self.assertIsNotNone(chapter.insertion)
            document = Document(source)
            self.assertFalse(any(p.style.name == "Heading 1" for p in document.paragraphs))
            self.assertTrue(any("Etappe 7b" in p.text for s in document.sections for p in s.header.paragraphs))
            diary_path = root / "diary.docx"
            diary_title = "Etappe 7b, 24.7.2024"
            diary_document = Document()
            diary_document.add_heading(diary_title, 1)
            diary_document.add_paragraph("Diary at the right track.")
            diary_document.save(diary_path)
            track_hint = DiaryReportTrack(track.nr, 7, "7b", track.name, chapter.day, False)
            report, diary, matches, targets = _read_merge_review(source, diary_path, (track_hint,), None, lambda _: None)
            self.assertEqual(matches[0].target, chapter.key)
            review, aliases = word_report_review(report, diary, matches, targets, "de")
            output = root / "merged.docx"
            merge_existing_report(report, diary, merge_diary_groups(report, review.export()), output, None, "de",
                                  Event(), ReportProgress(), aliases=aliases)
            document = Document(output)
            self.assertEqual([(p.text, p.style.name) for p in document.paragraphs if p.style.name.startswith("Heading")],
                             [(diary.sections[0].display_title, "Heading 2")])
            self.assertEqual(read_existing_report(output).chapters[0].track_id, track.nr)
            self.assertTrue(any(p.text == "Inhaltsverzeichnis" for p in document.paragraphs))
            body = list(document.element.body)
            text = next(i for i, node in enumerate(body) if "Diary at the right track." in "".join(node.itertext()))
            self.assertTrue(any(node.xpath(".//wp:docPr[number(@id) > 900000000]") for node in body[text + 1:]))

    def test_control_map_can_render_while_pdf_or_word_report_is_between_pages(self):
        from datetime import date
        from GetGeoLocations import render_media_map_specs
        from unittest.mock import Mock

        for fmt in ("pdf", "docx"):
            with self.subTest(format=fmt), TemporaryDirectory() as directory:
                root = Path(directory)
                renderer, snapshot, photos = self.fixture(root, output_format=fmt)
                options = AdventureReportOptions(snapshot.options, photos=True, document_dpi=72, map_dpi=72)
                blocks = report_blocks(snapshot, options, photos)
                active, rendered, cancel = Event(), Event(), Event()
                errors = []

                class Report(ReportProgress):
                    def finish_unit(self):
                        if self.snapshot().current == 0:
                            active.set()
                            if not rendered.wait(3):
                                raise AssertionError("The export held the plotting lock between pages.")
                        super().finish_unit()

                def update():
                    if not active.wait(3):
                        return
                    try:
                        render_media_map_specs(
                            [dict(filename="media.png", coordinates=[(50, 8)], date=date(2026, 8, 8))],
                            root / "tour.lst", dict(output_dir=root, render_cancel_event=cancel))
                    except Exception as exc:
                        errors.append(exc)
                    finally:
                        rendered.set()

                worker = Thread(target=update, daemon=True)
                with patch("contextily.plotting.bounds2img", side_effect=fake_tiles), \
                     patch("GetGeoLocations.render_media_location_map", Mock()) as control_map:
                    worker.start()
                    try:
                        export_adventure_report(root / f"report.{fmt}", snapshot, options, (blocks,),
                                                renderer, Event(), Report())
                    finally:
                        cancel.set()
                        worker.join(4)
                    control_map.assert_called_once()
                self.assertEqual(errors, [])

    def test_pdf_and_word_combined_page_count_headers_and_heading_style(self):
        from lxml import etree
        from Quartz import CGPDFDocumentCreateWithURL, CGPDFDocumentGetNumberOfPages
        from Foundation import NSURL

        with TemporaryDirectory() as directory:
            root = Path(directory)
            output = Path(os.environ.get("MYCAMINO_COMBINED_FIXTURES", directory))
            for orientation in ("portrait", "landscape"):
                for fmt in ("pdf", "docx"):
                    with self.subTest(orientation=orientation, format=fmt):
                        renderer, snapshot, photos = self.fixture(root, output_format=fmt, orientation=orientation)
                        options = AdventureReportOptions(snapshot.options, photos=True, density=2, document_dpi=96,
                                                         page_numbers=orientation == "portrait",
                                                         adventure_header=orientation == "landscape")
                        blocks = report_blocks(snapshot, options, photos)
                        progress = ReportProgress()
                        cancel = Event()
                        with patch("contextily.plotting.bounds2img", side_effect=fake_tiles):
                            result = export_adventure_report(output / f"combined-{orientation}.{fmt}",
                                snapshot, options, (blocks,), renderer, cancel, progress)
                        self.assertEqual(progress.snapshot().current, 6)
                        if fmt == "pdf":
                            pdf = CGPDFDocumentCreateWithURL(NSURL.fileURLWithPath_(str(result)))
                            self.assertEqual(CGPDFDocumentGetNumberOfPages(pdf), 5)
                        else:
                            with ZipFile(result) as file:
                                xml = etree.fromstring(file.read("word/document.xml"))
                                ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
                                headings = xml.xpath('.//w:p[w:pPr/w:pStyle/@w:val="Heading1"]', namespaces=ns)
                                self.assertEqual(len(headings), 3)
                                self.assertIn("Streckentabelle", "".join(headings[0].itertext()))
                                self.assertIn("Übersichtskarte", "".join(headings[1].itertext()))
                                self.assertEqual(sum("Etappe 7b" in "".join(h.itertext()) for h in headings), 1)
                                photo_rows = xml.xpath(".//w:tr[w:trPr/w:cantSplit][.//wp:docPr[number(@id) > 900000000]]",
                                                       namespaces={**ns, "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"})
                                self.assertEqual(sum(row.xpath("count(.//wp:inline)", namespaces={
                                    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"})
                                    for row in photo_rows), 4)
                                self.assertNotIn(b"<wp:anchor ", file.read("word/document.xml"))
                                footers = b"".join(file.read(p) for p in file.namelist() if p.startswith("word/footer"))
                                self.assertEqual(b'w:instr="PAGE"' in footers, options.page_numbers)
                                headers = b"".join(file.read(p) for p in file.namelist() if p.startswith("word/header"))
                                self.assertIn(b"Etappe 7b: Attribution regression", headers)
                                self.assertEqual(b"Adventure heading" in headers, options.adventure_header)

    def test_single_oversized_volume_still_publishes_separately_and_cancellation_keeps_previous(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            renderer, snapshot, photos = self.fixture(root, output_format="docx")
            options = AdventureReportOptions(replace(snapshot.options, include_track_maps=False,
                include_overview=False), table=False, photos=True, stage_header=False)
            blocks = (report_blocks(snapshot, options, photos),)
            destination = root / "report.docx"
            destination.write_bytes(b"keep")
            cancel = Event()
            progress = ReportProgress()
            paths = export_adventure_report(destination, snapshot, options, blocks, None, cancel, progress, split=True)
            self.assertEqual(paths[0].parent.name, "report-volumes")
            self.assertEqual(destination.read_bytes(), b"keep")
            with ZipFile(paths[0]) as package:
                self.assertIn(b"Heading1", package.read("word/document.xml"))
                self.assertNotIn(b"Etappe 7", b"".join(package.read(name) for name in package.namelist()
                                                       if name.startswith("word/header")))
            cancel.set()
            with self.assertRaises(PDFExportCancelled):
                export_adventure_report(destination, snapshot, options, blocks, None, cancel, progress, split=True)
            self.assertFalse((root / "report-volumes-2").exists())
