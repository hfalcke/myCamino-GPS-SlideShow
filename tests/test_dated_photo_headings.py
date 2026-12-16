from dataclasses import replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from PIL import Image

from adventure_report import AdventureReportOptions, export_adventure_report, report_blocks
from cocoa_adventure_export import _read_merge_review
from gpx_pdf_summary import SummaryOptions, SummarySnapshot
from photo_report import Photo, PhotoReference, PhotoSection
from report_diary import dated_photo_chapter_title, match_diary, read_diary, w, xml
from report_diary_review import new_report_review, word_report_review
from report_diary_word import merge_diary_groups, read_existing_report, merge_existing_report
from report_progress import ReportProgress


DAY = date(2024, 7, 14)
TITLE = "14.7.2024 Anreise zur Fortsetzung unseres Pilgerwegs"
SECOND = "Besichtigung am 14. Juli 2024"
BODY = "Diary text precedes the photographs."


class DatedPhotoHeadingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        path = self.root / "diary.docx"
        document = Document()
        document.add_heading(TITLE, level=1)
        document.add_paragraph(BODY)
        document.add_heading(SECOND, level=1)
        document.add_paragraph("Another entry.")
        document.save(path)
        self.diary = read_diary(path)
        self.matches = match_diary(self.diary, (), (DAY,))
        self.prepared = self.root / "prepared.jpeg"
        Image.new("RGB", (240, 160), "blue").save(self.prepared)
        self.photos = tuple(Photo(PhotoReference(i, f"photo-{i}.jpg"), self.root / f"photo-{i}.jpg",
                                  1.5, (), prepared_path=self.prepared) for i in range(1, 4))
        self.sections = (PhotoSection(1, None, "", "14.07.2024", "date", self.photos, independent_date=True),)

    def make_report(self, name, *, diary=False, output_format="docx", old_headings=False):
        summary = SummaryOptions(output_format=output_format, language="de", include_overview=False,
                                 include_track_maps=False)
        options = AdventureReportOptions(summary, table=False, photos=True, stage_header=False, diary=self.diary)
        snapshot = SummarySnapshot("Tour", (), summary)
        if diary:
            review = new_report_review(self.matches, (), options, (), self.sections)
            self.assertIn(TITLE, [row.title for row in review.rows() if row.heading])
            self.assertNotIn("14.07.2024", [row.title for row in review.rows()])
            options = replace(options, diary_sections=tuple(review.export().items()))
        blocks = report_blocks(snapshot, options, self.sections)
        if old_headings:
            blocks = tuple(replace(block, title="14.07.2024", stage_header="14.07.2024",
                                   combined_date_heading=False) for block in blocks)
        return export_adventure_report(self.root / f"{name}.{output_format}", snapshot, options, (blocks,), None,
                                       Event(), ReportProgress())

    def test_date_recognition_uses_matching_date_anywhere_in_title(self):
        cases = {
            TITLE: TITLE, "Arrival 2024-07-14": "Arrival 2024-07-14",
            "July 14, 2024: Arrival": "July 14, 2024: Arrival",
            "14. Juli: Anreise": "14. Juli: Anreise",
            "13. Juli 2024 – Anreise 14.07.24": "13. Juli 2024 – Anreise 14.07.24",
            "Anreise": "14.07.2024 – Anreise",
            "14.07.2023 Anreise": "14.07.2024 – 14.07.2023 Anreise",
            "": "14.07.2024",
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(dated_photo_chapter_title(DAY, replace(self.diary.sections[0], title=title), "de"),
                                 expected)

    def assert_word_chapter(self, path, title=TITLE):
        document = Document(path)
        headings = [(p.text, p.style.name) for p in document.paragraphs if p.style.name.startswith("Heading")]
        self.assertEqual(headings, [(title, "Heading 1"), (SECOND, "Heading 2")])
        body = list(document.element.body)
        order = ["".join(node.itertext()) for node in body]
        text = next(i for i, value in enumerate(order) if BODY in value)
        image_paths = [node.get("descr") for page in body[text + 1:] for node in page.iter()
                       if node.tag.endswith("}docPr") and node.get("descr")]
        self.assertEqual(image_paths, [photo.reference.name for photo in self.photos])
        report = read_existing_report(path)
        self.assertEqual(report.chapters[0].day, DAY)
        self.assertEqual(report.chapters[0].date_title_owner, self.diary.sections[0].uid)
        self.assertTrue(report.chapters[0].managed_date_title)
        self.assertEqual(report.imported, {section.uid for section in self.diary.sections})
        with ZipFile(path) as package:
            self.assertEqual(xml(package.read("word/settings.xml")).find(w("updateFields")).get(w("val")), "true")
        return report

    def test_new_word_and_pdf_use_one_main_heading(self):
        self.assert_word_chapter(self.make_report("combined", diary=True))
        from report_diary_pdf import draw_diary_text
        from Foundation import NSURL
        import Quartz as q

        with patch("report_diary_pdf.draw_diary_text", wraps=draw_diary_text) as draw:
            path = self.make_report("combined", diary=True, output_format="pdf")
        pdf = q.CGPDFDocumentCreateWithURL(NSURL.fileURLWithPath_(str(path)))
        self.assertEqual(q.CGPDFDocumentGetNumberOfPages(pdf), 1)
        text = " ".join("".join(value for value, _ in line[-1])
                        for call in draw.call_args_list for line in call.args[1])
        self.assertEqual(text.count(TITLE), 1)
        self.assertEqual(text.count(SECOND), 1)
        self.assertNotIn("14.07.2024", text)
        self.assertLess(text.index(TITLE), text.index(BODY))

    def test_merge_and_repeat_keep_one_title_and_preserve_photo_bytes(self):
        path = self.make_report("photos")
        source = path.read_bytes()
        report, diary, matches, targets = _read_merge_review(path, self.diary.path, (), None, lambda _: None)
        self.assertTrue(report.chapters[0].photo_date_heading)
        review, aliases = word_report_review(report, diary, matches, targets, "de")
        self.assertEqual([row.title for row in review.rows() if row.uid == diary.sections[0].uid], [TITLE])
        groups = merge_diary_groups(report, review.export())
        output = self.root / "merged.docx"
        merge_existing_report(report, diary, groups, output, None, "de", Event(), ReportProgress(), aliases=aliases)
        again = self.assert_word_chapter(output)
        self.assertEqual(path.read_bytes(), source)
        with ZipFile(path) as original, ZipFile(output) as merged:
            self.assertEqual(original.read("word/media/photo1.jpeg"), merged.read("word/media/photo1.jpeg"))
        groups = merge_diary_groups(again, {("existing-diary", diary.sections[0].uid): diary.sections[:1]})
        with self.assertRaisesRegex(ValueError, "No new"):
            merge_existing_report(again, diary, groups, self.root / "duplicate.docx", None, "de", Event(), ReportProgress())
        replaced = self.root / "replaced.docx"
        merge_existing_report(again, diary, groups, replaced, None, "de", Event(), ReportProgress(), replace_imported=True)
        self.assert_word_chapter(replaced)

    def test_user_named_chapter_is_not_renamed_by_merge(self):
        path = self.make_report("named")
        document = Document(path)
        chapter = next(p for p in document.paragraphs if p.style.name == "Heading 1")
        chapter.runs[0].text = "My own chapter heading"
        document.save(path)
        report = read_existing_report(path)
        self.assertFalse(report.chapters[0].photo_date_heading)
        output = self.root / "named-result.docx"
        groups = merge_diary_groups(report, {report.chapters[0].key: self.diary.sections})
        merge_existing_report(report, self.diary, groups, output, None, "de", Event(), ReportProgress())
        titles = [p.text for p in Document(output).paragraphs if p.style.name == "Heading 1"]
        self.assertEqual(titles, ["My own chapter heading"])

    def test_explicit_replacement_consolidates_an_already_imported_old_heading(self):
        source = self.make_report("legacy", diary=True, old_headings=True)
        report, diary, matches, targets = _read_merge_review(source, self.diary.path, (), None, lambda _: None)
        self.assertTrue(report.chapters[0].photo_date_heading)
        self.assertEqual(report.chapters[0].first_diary, diary.sections[0].uid)
        review, aliases = word_report_review(report, diary, matches, targets, "de")
        self.assertFalse(review.export())
        review.enable_replacement(True)
        self.assertEqual([row.title for row in review.rows() if row.heading][0], TITLE)
        groups = merge_diary_groups(report, review.export())
        output = self.root / "legacy-replaced.docx"
        merge_existing_report(report, diary, groups, output, None, "de", Event(), ReportProgress(),
                              replace_imported=True, aliases=aliases)
        self.assert_word_chapter(output)

    def test_replacing_entry_does_not_overwrite_a_manually_edited_combined_title(self):
        source = self.make_report("edited", diary=True)
        document = Document(source)
        chapter = next(p for p in document.paragraphs if p.style.name == "Heading 1")
        chapter.runs[0].text = "My edited title"
        document.save(source)
        report = read_existing_report(source)
        self.assertFalse(report.chapters[0].managed_date_title)
        groups = merge_diary_groups(report, {("existing-diary", self.diary.sections[0].uid): self.diary.sections[:1]})
        output = self.root / "edited-replaced.docx"
        merge_existing_report(report, self.diary, groups, output, None, "de", Event(), ReportProgress(),
                              replace_imported=True)
        headings = [(p.text, p.style.name) for p in Document(output).paragraphs if p.style.name.startswith("Heading")]
        self.assertEqual(headings, [("My edited title", "Heading 1"), (SECOND, "Heading 2")])

    def test_moving_the_first_entry_updates_review_and_export_without_moving_photos(self):
        options = AdventureReportOptions(SummaryOptions(language="de", include_overview=False, include_track_maps=False),
                                         table=False, photos=True)
        snapshot = SummarySnapshot("Tour", (), options.summary)
        review = new_report_review(self.matches, (), options, (), self.sections)
        first = self.diary.sections[0].uid
        from report_diary_review import SKIP

        self.assertTrue(review.move((first,), SKIP))
        self.assertIn(SECOND, [row.title for row in review.rows() if row.heading])
        options = replace(options, diary_sections=tuple(review.export().items()))
        diary_block, photo_block = report_blocks(snapshot, options, self.sections)
        self.assertEqual((diary_block.title, photo_block.title), (SECOND, SECOND))
        self.assertEqual(photo_block.photos[0].photos, self.photos)
        self.assertTrue(review.move((self.diary.sections[1].uid,), SKIP))
        options = replace(options, diary_sections=tuple(review.export().items()))
        photo_only, = report_blocks(snapshot, options, self.sections)
        self.assertEqual(photo_only.title, "14.07.2024")
        self.assertTrue(photo_only.heading)
