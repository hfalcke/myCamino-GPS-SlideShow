"""Photo reports are control-ordered, non-destructive and share one print layout."""

from dataclasses import replace
from io import BytesIO
import math
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

from GPSTrackShowGUI import IMAGE_EXTENSIONS, parse_slideshow_control_line
from gpx_pdf_layout import PAGE_SIDE, PAGE_VERTICAL
from gpx_pdf_summary import PDFExportCancelled
from photo_report import (
    HEADING_HEIGHT, PHOTO_BORDER_PT, WORD_PHOTO_RESOLUTIONS, Photo, PhotoReference, PhotoReportOptions,
    PhotoReportSource, PhotoSection, export_photo_report, export_photo_volumes, inspect_photos,
    photo_sections, plan_photo_pages, plan_word_volumes, read_photo_sections,
    selected_photo_sections,
)
from report_progress import ReportProgress


TRACKS = (
    {"internal_id": 41, "stage_number": 7, "track_name": "A", "track_plot_image_filename": "a.png"},
    {"internal_id": 42, "stage_number": 7, "track_name": "B", "hidden": True},
    {"internal_id": 4, "stage_number": 2, "track_name": "C", "track_plot_image_filename": "c.png"},
    {"internal_id": 3, "stage_number": None, "track_name": "D"},
)


def parse(text, include_hidden=False):
    return photo_sections(text.strip().splitlines(), parse_slideshow_control_line, TRACKS,
                          IMAGE_EXTENSIONS, include_hidden)


class PhotoSectionTests(unittest.TestCase):
    def test_authored_order_context_date_changes_hidden_and_repeated_stages(self):
        body = """#Overviewmap: whole.png
#Datum: First date
#Map: shared-7.png
#Track: internal_id=42, before
hidden-early.jpg |
#Track: internal_id=41, route
end.jpg | 17:00
start.jpg | 10:00
start.jpg |
# hidden.jpg | 12:00
clip.mov | 12:30
#CONTROL: #GOTO $Other
#Datum: Second date
next-date.jpg | 09:00
#Track: internal_id=42, route
hidden-late.jpg
#Map: c.png
#Track: internal_id=4
2.jpg
#Map: shared-7.png
#Track: internal_id=41
last.jpg
#MediaMap: media.png
#Datum: Independent date
other.png
#Map: d.png
#Track: internal_id=3
unnumbered.jpg"""
        sections = parse(body)
        self.assertEqual([s.number for s in sections], [7, 2, 7, None, None])
        self.assertEqual([p.name for p in sections[0].photos],
                         ["end.jpg", "start.jpg", "start.jpg", "next-date.jpg"])
        self.assertEqual(sections[0].name, "A")
        self.assertEqual(sections[3].label("en"), "Independent date")
        self.assertEqual(sections[-1].label("en"), "Unnumbered stage: D")
        self.assertEqual([s.key for s in selected_photo_sections(sections, "2, 5–7, 7", [sections[-1].key])],
                         [sections[i].key for i in (0, 1, 2, 4)])
        self.assertEqual([p.name for p in parse(body, include_hidden=True)[0].photos],
                         ["hidden-early.jpg", "end.jpg", "start.jpg", "start.jpg", "next-date.jpg", "hidden-late.jpg"])

    def test_legacy_and_no_maps_never_guess_from_filename_digits(self):
        sections = parse("""#Datum: Intro date
intro.png
#Datum: Stage date
#MapBefore: a-timelapse.png
before.jpg
#Datum: Track date
#Map: a.png
inside.jpg
#Datum: Other date
#Map: 0042_unknown.png
unknown.jpg
#Datum:
untimed.jpg""")
        self.assertEqual([s.number for s in sections], [None, 7, 7, None, None])
        self.assertEqual(sections[0].label("en"), "Intro date")
        self.assertEqual(sections[-1].label("en"), "Date unknown")

    def test_legacy_same_date_maps_with_different_stages_use_date(self):
        sections = parse("#Datum: Shared date\n#Map: a.png\n#Map: c.png\nboth.jpg")
        self.assertEqual(len(sections), 1)
        self.assertIsNone(sections[0].number)
        self.assertEqual(sections[0].label("en"), "Shared date")

    def test_legacy_drops_previous_day_maps_and_resolves_multi_track_photos_before_filter(self):
        rows = (
            dict(TRACKS[0], start_time="2026-08-08T10:00:00", end_time="2026-08-08T15:00:00"),
            dict(TRACKS[1], track_plot_image_filename="bus.png",
                 start_time="2026-08-08T08:00:00", end_time="2026-08-08T09:00:00"),
            dict(TRACKS[2], start_time="2026-08-07T08:00:00", end_time="2026-08-07T19:00:00"),
        )
        lines = ("#Datum: 07.08.2026", "#Map: c.png", "#Datum: 08.08.2026",
                 "#Map: bus.png", "#Map: a.png", "bus.jpg | 08:15",
                 "hike.jpg | 12:00", "hike.jpg | 12:00", "after.jpg | 15:53", "unknown.jpg")
        for include_hidden in (True, False):
            section, = photo_sections(lines, parse_slideshow_control_line, rows, IMAGE_EXTENSIONS, include_hidden)
            self.assertEqual(section.track_ids, (42, 41))
            self.assertEqual([photo.track_id for photo in section.photos],
                             ([42] if include_hidden else []) + [41, 41, 41, None])
            self.assertEqual(sum(photo.name == "hike.jpg" for photo in section.photos), 2)

    def test_selection_validation_and_bounded_ranges(self):
        sections = parse("#Map: a.png\na.jpg\n#Map: c.png\nc.jpg")
        for invalid in ("0", "7,", "2,,7", "2–", "5a", "99", "2, 0-7"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                selected_photo_sections(sections, invalid)
        self.assertEqual(selected_photo_sections(sections, "1-999999999999"), sections)
        self.assertEqual(selected_photo_sections(sections, "10-12"), ())
        self.assertEqual(selected_photo_sections(sections, "bad", all_stages=True), sections)

    def test_unsaved_snapshot_does_not_read_or_modify_disk_control(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "story.lst"
            path.write_text("on-disk.jpg\n", encoding="utf-8")
            source = PhotoReportSource(root, path, "Tour", "en", 150, frozenset(IMAGE_EXTENSIONS),
                                       ("in-memory.jpg", "on-disk.jpg", "in-memory.jpg"))
            sections = read_photo_sections(source, parse_slideshow_control_line)
            self.assertEqual([p.name for p in sections[0].photos], ["in-memory.jpg", "on-disk.jpg", "in-memory.jpg"])
            self.assertEqual(path.read_text(encoding="utf-8"), "on-disk.jpg\n")

    def test_modern_control_uses_gpx_identity_without_map_assets(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            gpx = root / "tour.gpx"
            gpx.write_text(
                '<gpx version="1.1" creator="test" xmlns="http://www.topografix.com/GPX/1/1">'
                '<trk><name>Hill</name><extensions>'
                '<mycamino_gpx_editor stage_number="11" internal_id="44"/>'
                '</extensions><trkseg><trkpt lat="50" lon="7"/></trkseg></trk></gpx>',
                encoding="utf-8")
            source = PhotoReportSource(root, root / "story.lst", "Tour", "en", 150, frozenset(IMAGE_EXTENSIONS),
                                       ("#Map: no-map.png", "#Track: internal_id=44", "first.jpg"), gpx_path=gpx)
            sections = read_photo_sections(source, parse_slideshow_control_line)
            self.assertEqual(sections[0].number, 11)
            self.assertEqual(sections[0].label("en"), "Stage 11: Hill")

    def test_date_heading_respects_report_language(self):
        section, = parse("#Datum: Mittwoch, 02.12.2026\nphoto.jpg")
        self.assertEqual(section.label("en"), "2026-12-02")
        self.assertEqual(section.label("de"), "02.12.2026")

    def test_layout_has_thin_uniform_borders_and_preserves_photo_order_and_aspect(self):
        photos = tuple(Photo(PhotoReference(i, str(i)), Path(str(i)), (4, .55, 1.5, 1.3, .7, 2.)[i % 6], ())
                       for i in range(17))
        sections = (PhotoSection(1, 7, "First", "", "track", photos),
                    PhotoSection(2, 2, "Next", "", "track", photos[:1]))
        for orientation in ("portrait", "landscape"):
            options = PhotoReportOptions("Photos", orientation=orientation)
            pages = tuple(plan_photo_pages(sections, options))
            self.assertEqual([len(page.placements) for page in pages], [9, 8, 1])
            self.assertEqual([page.first for page in pages], [True, False, True])
            self.assertEqual(tuple(p.photo for page in pages[:-1] for p in page.placements), photos)
            for page in pages:
                prev = None
                border = page.placements[0].y - PAGE_VERTICAL - HEADING_HEIGHT
                self.assertGreater(border, 0)
                self.assertLessEqual(border, PHOTO_BORDER_PT + 1e-8)
                for position in page.placements:
                    self.assertAlmostEqual(position.width / position.height, position.photo.ratio)
                    self.assertGreaterEqual(position.x + 1e-8, PAGE_SIDE)
                    self.assertGreaterEqual(position.y, PAGE_VERTICAL + HEADING_HEIGHT)
                    self.assertLessEqual(position.x + position.width + border, options.size[0] - PAGE_SIDE + 1e-8)
                    self.assertLessEqual(position.y + position.height + border, options.size[1] - PAGE_VERTICAL + 1e-8)
                    if prev is not None:
                        if prev.y == position.y:
                            self.assertAlmostEqual(position.x, prev.x + prev.width + 2 * border)
                            self.assertAlmostEqual(position.height, prev.height)
                        else:
                            self.assertAlmostEqual(position.y, prev.y + prev.height + 2 * border)
                    prev = position

    def test_exact_capacity_stays_full_and_extra_photo_does_not_get_its_own_page(self):
        photo = Photo(PhotoReference(1, "square.jpg"), Path("square.jpg"), 1., ())
        for label, count, density, expected in (
            ("one", 1, 8, [1]),
            ("just over one page", 9, 8, [9]),
            ("exactly five pages", 40, 8, [8] * 5),
            ("just over five pages", 41, 8, [8, 8, 9, 8, 8]),
            ("minimum allowance", 3, 1, [2, 1]),
            ("rounded down to two extra", 28, 26, [28]),
            ("beyond the allowance", 29, 26, [15, 14]),
        ):
            with self.subTest(case=label):
                section = PhotoSection(1, 7, "Stage", "", "track", (photo,) * count)
                options = PhotoReportOptions("Photos", density=density)
                self.assertEqual([len(page.placements) for page in plan_photo_pages((section,), options)], expected)


class PhotoExportTests(unittest.TestCase):
    def fixture(self, root):
        names = ("portrait.jpg", "landscape.jpg", "square.png", "panorama.jpg", "detail.jpg", "Caf\u00e9.jpg")
        shapes = ((800, 400), (840, 470), (500, 500), (1100, 220), (320, 550), (660, 540))
        colors = ("#d98251", "#245790", "#43584e", "#86b6a2", "#dbb53b", "#9d3e56")
        from PIL import ImageDraw
        for index, (name, shape, color) in enumerate(zip(names, shapes, colors)):
            file_name = name.replace("\u00e9", "e\u0301")
            image = Image.new("RGB", shape, color)
            draw = ImageDraw.Draw(image)
            draw.rectangle((0, 0, shape[0] - 1, shape[1] - 1), outline="navy", width=5)
            draw.ellipse((17, 18, 38 + 20 * index, 38 + 20 * index), fill="white")
            if not index:
                exif = Image.Exif()
                exif[274] = 6
                image.save(root / file_name, exif=exif)
            else:
                image.save(root / file_name)
        (root / "broken.jpg").write_bytes(b"not-a-jpeg")
        source = PhotoReportSource(root, root / "tour.lst", "Camino Photo Book", "en", 144,
                                   frozenset(IMAGE_EXTENSIONS))
        sections = parse("#Map: a.png\n" + "\n".join(names + (names[1], "missing.jpg", "broken.jpg")) +
                         "\n#Map: c.png\n" + "\n".join(names[-2:]))
        return source, sections

    def test_print_files_word_inline_rows_and_pdf_pages(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            output = Path(os.environ.get("MYCAMINO_PHOTO_REPORT_FIXTURES", directory))
            source, rows = self.fixture(root)
            progress = ReportProgress()
            sections, errors = inspect_photos(source, rows, Event(), progress)
            self.assertEqual(progress.snapshot().current, sum(len(section.photos) for section in rows))
            self.assertEqual(progress.snapshot().current, progress.snapshot().total)
            self.assertFalse(progress.snapshot().complete)
            self.assertEqual(len(errors), 2)
            self.assertIn("missing.jpg", errors[0])
            self.assertIn("broken.jpg", errors[1])
            self.assertAlmostEqual(sections[0].photos[0].ratio, .5)
            self.assertEqual(len(sections[0].photos), 7)
            self.assertEqual(sections[0].photos[1].path, sections[0].photos[-1].path)
            for orientation in ("portrait", "landscape"):
                for fmt in ("pdf", "docx"):
                    with self.subTest(orientation=orientation, format=fmt):
                        options = PhotoReportOptions(source.title, 4, orientation, "de", fmt, source.dpi)
                        planned = tuple(plan_photo_pages(sections, options))
                        progress = ReportProgress()
                        result = export_photo_report(output / f"photos-{orientation}.{fmt}", sections,
                                                     options, Event(), progress)
                        self.assertEqual(progress.snapshot().current, len(planned) + 1)
                        if fmt == "pdf":
                            self.assertEqual(len(re.findall(rb"/Type\s*/Page\b", result.read_bytes())), len(planned))
                        else:
                            from lxml import etree
                            ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
                                  "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"}
                            with ZipFile(result) as package:
                                xml = etree.fromstring(package.read("word/document.xml"))
                                inline = xml.findall(".//wp:inline", ns)
                                placements = [p for page in planned for p in page.placements]
                                self.assertFalse(xml.findall(".//wp:anchor", ns))
                                self.assertEqual(len(inline), len(placements))
                                for image, placement in zip(inline, placements):
                                    self.assertEqual(image.find("wp:docPr", ns).get("descr"), placement.photo.path.name)
                                    self.assertAlmostEqual(int(image.find("wp:extent", ns).get("cy")) / 12700,
                                                           placement.height, places=3)
                                for row in xml.findall(".//w:tr", ns):
                                    self.assertIsNotNone(row.find("./w:trPr/w:cantSplit", ns))
                                self.assertEqual(len(xml.xpath('.//w:pStyle[@w:val="Heading1"]', namespaces=ns)), 2)
                                self.assertEqual(len(xml.findall(".//w:pageBreakBefore", ns)), len(planned) - 1)
                                self.assertIn("Etappe 7", "".join(xml.itertext()))
                                self.assertIn("Fortsetzung", "".join(xml.itertext()))

    def test_cancellation_and_changed_sources_leave_existing_output_untouched(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, rows = self.fixture(root)
            sections, _ = inspect_photos(source, rows, Event(), ReportProgress())
            output = root / "photos.pdf"
            output.write_bytes(b"original")
            cancel = Event()
            options = PhotoReportOptions(source.title)
            from photo_report import _print_jpeg

            def cancel_after_first(photo, size):
                jpeg = _print_jpeg(photo, size)
                cancel.set()
                return jpeg

            with patch("photo_report._print_jpeg", side_effect=cancel_after_first):
                with self.assertRaises(PDFExportCancelled):
                    export_photo_report(output, sections, options, cancel, ReportProgress())
            self.assertEqual(output.read_bytes(), b"original")
            self.assertFalse(list(root.glob(".photos-*.pdf")))
            sections[0].photos[0].path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                export_photo_report(output, sections, options, Event(), ReportProgress())
            self.assertEqual(output.read_bytes(), b"original")

    def test_word_dpi_uses_print_size_and_never_upsamples(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source, _ = self.fixture(root)
            tiny = root / "tiny.jpg"
            Image.new("RGB", (43, 61), "blue").save(tiny)
            # The first original is rotated by EXIF; both must retain their intended aspect.
            rows = parse("#Map: a.png\nportrait.jpg\ntiny.jpg")
            sections, errors = inspect_photos(source, rows, Event(), ReportProgress())
            self.assertFalse(errors)
            default = PhotoReportOptions(source.title, output_format="docx", dpi=600)
            self.assertEqual(default.word_dpi, 120)
            for dpi in WORD_PHOTO_RESOLUTIONS:
                options = replace(default, word_dpi=dpi)
                output = export_photo_report(root / f"{dpi}.docx", sections, options, Event(), ReportProgress())
                page, = plan_photo_pages(sections, options)
                with ZipFile(output) as package:
                    with Image.open(BytesIO(package.read("word/media/photo1.jpeg"))) as rotated:
                        placement = page.placements[0]
                        expected = min(800, math.ceil(placement.height * dpi / 72))
                        self.assertEqual(rotated.height, expected)
                        self.assertAlmostEqual(rotated.width / rotated.height, .5, delta=.01)
                    with Image.open(BytesIO(package.read("word/media/photo2.jpeg"))) as small:
                        self.assertEqual(small.size, (43, 61))

    def test_pdf_keeps_existing_resolution_and_compression(self):
        with TemporaryDirectory() as directory:
            source, rows = self.fixture(Path(directory))
            sections, _ = inspect_photos(source, rows, Event(), ReportProgress())
            from photo_report import _print_jpeg, _print_size
            options = PhotoReportOptions(source.title, dpi=177, word_dpi=96)
            expected = [_print_size(p, 177) for page in plan_photo_pages(sections, options) for p in page.placements]
            with patch("photo_report._print_jpeg", wraps=_print_jpeg) as encode:
                export_photo_report(source.project_dir / "photos.pdf", sections, options, Event(), ReportProgress())
            self.assertEqual([call.args[1] for call in encode.call_args_list], expected)
            self.assertTrue(all(not call.kwargs for call in encode.call_args_list))


class WordVolumeTests(unittest.TestCase):
    def sections(self, counts):
        photo = PhotoReference(1, "same.jpg")
        return tuple(PhotoSection(i, i, f"Stage {i}", "", "track", (photo,) * count)
                     for i, count in enumerate(counts, 1))

    def test_volumes_keep_stage_blocks_in_order_and_isolate_oversized_blocks(self):
        sections = self.sections((600, 400, 0, 1001, 200, 300, 501))
        groups = plan_word_volumes(sections)
        self.assertEqual([[block.key for block in group] for group in groups], [[1, 2], [4], [5, 6], [7]])

    def test_publish_is_atomic_and_never_overwrites_earlier_sets(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "same.jpg"
            Image.new("RGB", (150, 100), "green").save(source)
            project = PhotoReportSource(root, root / "photos.lst", "Adventure", "en", 200,
                                        frozenset(IMAGE_EXTENSIONS))
            sections, errors = inspect_photos(project, self.sections((2, 2)), Event(), ReportProgress())
            self.assertFalse(errors)
            volumes = ((sections[0],), (sections[1],))
            earlier = root / "photos-volumes"
            earlier.mkdir()
            occupied = root / "photos-volumes-2"
            occupied.write_text("existing", encoding="utf-8")
            output = root / "photos.docx"
            output.write_text("single report", encoding="utf-8")
            options = PhotoReportOptions("Adventure", output_format="docx")
            cancel, progress = Event(), ReportProgress()
            from photo_report import _write_word
            states = []

            def write(*args, volume):
                self.assertFalse((root / "photos-volumes-3").exists())
                states.append(progress.snapshot().current)
                _write_word(*args, volume=volume)

            with patch("photo_report._write_word", side_effect=write):
                result = export_photo_volumes(output, volumes, options, cancel, progress)
            self.assertEqual(progress.snapshot().current, 3)
            self.assertEqual(states, [0, 1])
            self.assertEqual([path.name for path in result], ["photos-01.docx", "photos-02.docx"])
            self.assertEqual(result[0].parent.name, "photos-volumes-3")
            self.assertEqual(occupied.read_text(), "existing")
            self.assertEqual(output.read_text(), "single report")
            self.assertEqual(list(earlier.iterdir()), [])
            for filename in result:
                with ZipFile(filename) as package:
                    self.assertEqual(package.read("word/document.xml").count(b"<wp:inline"), 2)

            for failure in ("cancel", "disk"):
                cancel = Event()
                progress = ReportProgress()

                def stop_during_second(*args, volume):
                    if volume[0] == 2:
                        if failure == "disk":
                            raise OSError("disk full")
                        cancel.set()
                    _write_word(*args, volume=volume)

                with patch("photo_report._write_word", side_effect=stop_during_second):
                    with self.assertRaises(PDFExportCancelled if failure == "cancel" else OSError):
                        export_photo_volumes(output, volumes, options, cancel, progress)
                self.assertFalse((root / "photos-volumes-4").exists())
                self.assertFalse(list(root.glob(".photo-volumes-*")))
                self.assertLess(progress.snapshot().current, progress.snapshot().total)

    def test_volume_offer_only_for_large_word_selections(self):
        from adventure_report import AdventureReportOptions, ReportBlock
        from cocoa_adventure_export import word_volume_offer
        from gpx_pdf_summary import SummaryOptions
        for fmt, counts, policy, expected in (
            ("docx", (999, 1), "ask", False), ("docx", (1001,), "ask", False),
            ("docx", (1000, 1), "ask", True), ("docx", (1000, 1), "always", True),
            ("docx", (1000, 1), "never", False), ("pdf", (1000, 1), "ask", False),
        ):
            options = AdventureReportOptions(SummaryOptions(output_format=fmt), split_large_files=policy)
            blocks = tuple(ReportBlock("photos", stage_key=("stage", index), photos=(section,))
                           for index, section in enumerate(self.sections(counts)))
            self.assertEqual(bool(word_volume_offer(options, blocks)), expected)
