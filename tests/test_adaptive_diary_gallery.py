"""Adaptive diary galleries use only spare space in new reports."""

from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from docx import Document
from PIL import Image

from adventure_report import AdventureReportOptions, ReportBlock, _prepared_blocks
from gpx_pdf_summary import SummaryOptions, SummarySnapshot
from gpx_word_summary import report_document
from report_diary import DiaryParagraph, DiaryRun, read_diary
from report_diary_images import Gallery, GalleryPicture, _compact_line_breaks, expand_diary_layout, expanded_picture_rows
from report_diary_pdf import diary_pdf_pages
from report_diary_word import _word_diary_metrics, append_diary


def _diary(path, sizes, lines=2):
    doc = Document()
    doc.add_heading("Stage 1", 1)
    for i, size in enumerate(sizes):
        data = BytesIO()
        Image.new("RGB", size, (50 + i * 40, 100, 160)).save(data, "PNG")
        data.seek(0)
        picture = doc.add_paragraph().add_run().add_picture(data)
        picture._inline.docPr.set("descr", f"Diary photo {i + 1}")
    for i in range(lines):
        doc.add_paragraph(f"Diary line {i + 1}.")
    doc.save(path)
    return read_diary(path)


class AdaptiveDiaryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.cancel = Event()

    def test_selects_first_satisfactory_layout_or_best_safe_fit(self):
        def plan(ratios, used):
            pictures = tuple(GalleryPicture(b"", ratio, str(i)) for i, ratio in enumerate(ratios))
            gallery = Gallery((pictures,), 80, 500)

            def fit(candidate):
                height = used + expanded_picture_rows(candidate.above) + expanded_picture_rows(candidate.below)
                return (1, 700 - height) if height <= 700 else (2, 0)

            result = expand_diary_layout(gallery, 700, fit, self.cancel)
            self.assertEqual(fit(result)[0], 1)
            self.assertEqual(tuple(p for group in (result.above, result.below) for row in group.rows for p in row), pictures)
            return result, fit(result)[1]

        together, free = plan((.8,), 280)
        self.assertFalse(together.below.rows)
        self.assertLessEqual(free, 70)
        split, free = plan((1.6, 1.6, 1.6), 320)
        self.assertEqual(len(split.above.rows[0]), 1)
        self.assertEqual(split.below.height, 80)
        self.assertLessEqual(free, 70)
        both, free = plan((1.6, 1.6, 1.6), 170)
        self.assertGreater(both.below.height, 80)
        self.assertLessEqual(free, 70)
        limited, free = plan((4.,), 80)
        self.assertGreater(free, 70)
        self.assertLess(limited.above.height * 4, 500)

    def test_photo_eligibility_uses_prepared_pages_and_track_identity(self):
        options = AdventureReportOptions(SummaryOptions())
        snapshot = SummarySnapshot("Test", (), options.summary)
        blocks = (ReportBlock("diary", track_id=1), ReportBlock("diary", track_id=2),
                  ReportBlock("diary", track_id=3), ReportBlock("diary"),
                  ReportBlock("photos", track_id=2), ReportBlock("photos", track_id=3))
        with patch("adventure_report.plan_photo_pages", side_effect=((SimpleNamespace(placements=(object(),)),), ())):
            plan = _prepared_blocks(blocks, snapshot, options, self.cancel)
        self.assertEqual([b.enlarge_diary_pictures for b, _ in plan if b.kind == "diary"], [True, False, True, False])

    def test_word_grows_and_splits_only_when_enabled_preserving_image_order(self):
        diary = _diary(self.root / "diary.docx", ((420, 160), (410, 160), (430, 160)))
        for orientation in ("portrait", "landscape"):
            with self.subTest(orientation=orientation):
                for enabled in (False, True):
                    doc, layout = report_document("Test", "en", orientation, "Test")
                    append_diary(doc, layout, diary, diary.sections, self.cancel, set(), enlarge_pictures=enabled)
                    shapes = tuple(doc.inline_shapes)
                    self.assertEqual([shape._inline.docPr.get("descr") for shape in shapes],
                                     ["Diary photo 1", "Diary photo 2", "Diary photo 3"])
                    if not enabled:
                        normal = shapes[0].height
                        self.assertEqual(len(doc.tables), 1)
                    else:
                        self.assertGreater(shapes[0].height, normal)
                        if orientation == "portrait":
                            self.assertGreater(shapes[1].height, normal)
                        else:
                            self.assertEqual(shapes[1].height, normal)
                        self.assertEqual(len(doc.tables), 2)
                        paragraph = next(p for p in doc.paragraphs if p.text == "Diary line 2.")
                        self.assertLess(doc.element.body.index(paragraph._p), doc.element.body.index(doc.tables[1]._tbl))

    def test_pdf_preserves_page_count_and_text_on_long_diary_sections(self):
        diary = _diary(self.root / "diary.docx", ((160, 290), (400, 180), (100, 100)), 116)
        for width, height in ((595, 842), (842, 595)):
            with self.subTest(width=width):
                results = []
                for enabled in (False, True):
                    pages, lines, photos = [], [], 0
                    for figure, text in diary_pdf_pages(diary, diary.sections, width, height, 96, self.cancel, set(),
                                                         enlarge_pictures=enabled):
                        lines.extend(''.join(value for value, _ in row[-1]) for row in text)
                        photos += len(figure.axes)
                        pages.append((len(text), len(figure.axes)))
                        figure.clear()
                    results.append((pages, lines, photos))
                self.assertGreater(len(results[0][0]), 1)
                self.assertLessEqual(len(results[1][0]), len(results[0][0]))
                self.assertEqual(results[0][1:], results[1][1:])

    def test_word_keeps_the_standard_layout_when_text_may_span_pages(self):
        diary = _diary(self.root / "long-diary.docx", ((420, 160), (410, 160), (430, 160)), 120)
        doc, section = report_document("Test", "en", "portrait", "Test")
        append_diary(doc, section, diary, diary.sections, self.cancel, set(), enlarge_pictures=True)
        self.assertEqual(len(doc.tables), 1)
        self.assertEqual(len({shape.height for shape in doc.inline_shapes}), 1)

    def test_word_can_grow_a_single_picture_past_one_third_of_the_page(self):
        diary = _diary(self.root / "single-photo.docx", ((300, 300),))
        text = ("The path followed the river past small villages and fields until we reached the next hill. " * 24).strip()
        section = replace(diary.sections[0], blocks=(*diary.sections[0].blocks, DiaryParagraph((DiaryRun(text),))))
        doc, layout = report_document("Test", "en", "portrait", "Test")
        append_diary(doc, layout, diary, (section,), self.cancel, set(), enlarge_pictures=True)
        self.assertGreater(doc.inline_shapes[0].height, layout.page_height / 3)
        self.assertEqual(doc.inline_shapes[0].height, doc.inline_shapes[0].width)
        self.assertIn(text, [p.text for p in doc.paragraphs])

    def test_new_word_export_budgets_single_picture_with_its_actual_line_pitch(self):
        from docx.opc.constants import RELATIONSHIP_TYPE
        from docx.oxml.ns import qn
        from lxml import etree
        from report_word_headings import word_abadi_font

        diary = _diary(self.root / "fitted-photo.docx", ((300, 300),))
        lines = "\n".join(f"Diary line {index}." for index in range(1, 25))
        source = replace(diary.sections[0], blocks=tuple(
            block for block in diary.sections[0].blocks if any(run.image for run in block.runs)
        ) + (DiaryParagraph((DiaryRun(lines),)),))
        doc, section = report_document("Test", "en", "portrait", "Test")
        append_diary(doc, section, diary, (source,), self.cancel, set(), balance=True)
        height = doc.inline_shapes[0].height.pt
        paragraph = next(p for p in doc.paragraphs if p.text == lines)
        font_table = etree.fromstring(doc.part.part_related_by(RELATIONSHIP_TYPE.FONT_TABLE).blob)
        alias = next(font for font in font_table if font.get(qn("w:name")) == "Abadi")
        self.assertEqual(alias.find(qn("w:altName")).get(qn("w:val")), "Times New Roman")
        self.assertEqual(paragraph.style.font.name, "Abadi")
        self.assertEqual(paragraph.style.font.size.pt, 11)
        self.assertEqual(paragraph.paragraph_format.line_spacing.pt, 14.4)
        reserve = 14 if word_abadi_font(11) is not None else 28
        expected = 769.9 - reserve - 30 - 14 - (24 * 14.4 + 4) - 2
        self.assertAlmostEqual(height, expected, places=1)

    def test_word_metrics_use_the_requested_font_when_resolved(self):
        from AppKit import NSFont

        serif = NSFont.fontWithName_size_("TimesNewRomanPSMT", 11)
        wide = NSFont.fontWithName_size_("CourierNewPSMT", 11)
        self.assertIsNotNone(serif)
        self.assertIsNotNone(wide)
        paragraph = DiaryParagraph((DiaryRun("The winding road led us down into the valley. " * 5),))
        with patch("report_diary_word.word_abadi_font", return_value=serif):
            _, narrow_lines = _word_diary_metrics(370., (paragraph,), "", "", self.cancel, fitted_picture=True)
        with patch("report_diary_word.word_abadi_font", return_value=wide):
            _, wide_lines = _word_diary_metrics(370., (paragraph,), "", "", self.cancel, fitted_picture=True)
        self.assertGreater(len(wide_lines), len(narrow_lines))

    def test_compacts_whitespace_without_losing_formatting_or_paragraphs(self):
        runs = (DiaryRun("First\n ", bold=True), DiaryRun("\n   \n\n"), DiaryRun("Second", italic=True))
        self.assertEqual(_compact_line_breaks(runs),
                         (DiaryRun("First\n ", bold=True), DiaryRun("\n"), DiaryRun("Second", italic=True)))
        diary = _diary(self.root / "blank-lines.docx", ())
        section = replace(diary.sections[0], blocks=(DiaryParagraph((DiaryRun("   "),)), DiaryParagraph(runs),
                                                      DiaryParagraph(()), DiaryParagraph((DiaryRun("Third"),))))
        doc, layout = report_document("Test", "en", "portrait", "Test")
        append_diary(doc, layout, diary, (section,), self.cancel, set())
        self.assertEqual([p.text for p in doc.paragraphs], ["Stage 1", "First\n \nSecond", "Third"])
        self.assertTrue(doc.paragraphs[1].runs[-1].italic)


if __name__ == "__main__":
    unittest.main()
