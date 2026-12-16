"""Diary assignment, standalone date chapters and streaming DOCX merge."""

from datetime import date
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from PIL import Image

from adventure_report import (AdventureReportOptions, ReportTrack, export_adventure_report, report_blocks,
                              report_destination_signature, select_report_content)
from gpx_pdf_summary import PDFExportCancelled, SummaryOptions, SummarySnapshot
from GPSTrackShowGUI import IMAGE_EXTENSIONS, parse_slideshow_control_line
from photo_report import photo_sections
from report_diary import (A, PIC, DiaryMatch, DiaryReportTrack, date_destination_label, date_hint, diary_assignments,
                          diary_date_anchors, diary_track_targets, match_diary, read_diary, reviewed_diary_dates,
                          tag, w, xml)
from report_diary_images import prepare_diary_gallery
from report_diary_word import (append_diary, existing_diary_aliases, existing_targets, mark_insertion, merge_diary_groups,
                               merge_existing_report, new_date_destination, read_existing_report)
from report_word_contents import ensure_word_contents
from report_progress import ReportProgress


def _picture():
    file = BytesIO()
    Image.new("RGB", (96, 48), "#305f90").save(file, format="PNG")
    file.seek(0)
    return file


def _fixture(path):
    from docx.oxml import OxmlElement
    diary = Document()
    p = diary.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.add_run("Etappe, 15.3.2020 von Brühl nach Weilerswist").bold = True
    num = p._p.get_or_add_pPr().get_or_add_numPr()
    num.get_or_add_ilvl().val = 0
    num.get_or_add_numId().val = 5
    p = diary.add_paragraph("A diary paragraph.")
    p.add_run(" In italics.").italic = True
    p.add_run().add_picture(_picture())
    inline = p._p.xpath(".//wp:inline")[0]
    inline.tag = OxmlElement("wp:anchor").tag
    diary.add_paragraph("Not a heading, despite a 20.4 km route.").runs[0].bold = True
    diary.add_heading("Stage\t\t#7 (March 15, 2020)", 1)
    diary.add_paragraph("The typed number and date conflict.")
    diary.add_paragraph("8. April 2023 Ruhetag in Cahors").runs[0].bold = True
    diary.add_paragraph("Rested here.")
    diary.save(path)


def _tracks():
    return (
        DiaryReportTrack(14, 2, "2", "JW Brühl–Weilerswist", date(2020, 3, 15), False),
        DiaryReportTrack(21, 7, "7", "Distant route", date(2020, 4, 17), False),
    )


class DiaryTests(unittest.TestCase):
    def test_existing_date_photo_chapter_takes_priority_over_hidden_route(self):
        day = date(2024, 7, 14)
        track = DiaryReportTrack(89, 79, "79a", "St-Jean-Pied-de-Port", day, True)
        following = DiaryReportTrack(90, 79, "79b", "Roncesvalles", date(2024, 7, 15), False)
        lines = ("#Datum: Sonntag, 14.07.2024", "arrival.jpeg",
                 "#Track: internal_id=89", "linked.jpeg",
                 "#Map: following.png", "#Track: internal_id=90", "walking.jpeg")
        tracks = (dict(internal_id=89, hidden=True), dict(internal_id=90, hidden=False))
        photos = photo_sections(lines, parse_slideshow_control_line, tracks, IMAGE_EXTENSIONS)
        independent, _ = photos
        self.assertTrue(independent.independent_date)
        self.assertEqual(independent.before_track, 90)
        self.assertEqual([photo.name for photo in independent.photos], ["arrival.jpeg"])

        with TemporaryDirectory() as work:
            path = Path(work) / "diary.docx"
            doc = Document()
            doc.add_heading("14.7.2024 Anreise zur Fortsetzung unseres Pilgerwegs", 1)
            doc.add_paragraph("Arrival text.")
            doc.add_heading("Etappe 79a, 14.7.2024", 1)
            doc.add_paragraph("Explicitly linked text.")
            doc.save(path)
            diary = read_diary(path)

        targets = diary_track_targets((track, following))
        matches = match_diary(diary, targets, (day,), allow_new_dates=False)
        self.assertEqual(matches[0].target, ("date", day))
        self.assertEqual(matches[1].review_reason, "track_hidden")
        self.assertEqual(match_diary(diary, targets)[0].review_reason, "track_hidden")
        for alternate, selected, expected in ((replace(track, hidden=False), None, ("track", 89)),
                                               (replace(track, hidden=False), {90}, None)):
            other = match_diary(diary, diary_track_targets((alternate, following), selected), (day,))[0]
            self.assertEqual(other.target, expected)
            if expected is None:
                self.assertEqual(other.review_reason, "track_outside_export")

        options = AdventureReportOptions(SummaryOptions(include_track_maps=True, include_overview=False, language="de"),
                                         table=False, diary_sections=tuple(diary_assignments(matches).items()))
        snapshot = SummarySnapshot("Tour", (), options.summary)
        blocks = report_blocks(snapshot, options, photos, (following,))
        self.assertEqual([block.kind for block in blocks], ["diary", "photos", "track", "photos"])
        self.assertEqual(blocks[0].stage_key, blocks[1].stage_key)
        self.assertEqual(blocks[0].title, "14.7.2024 Anreise zur Fortsetzung unseres Pilgerwegs")
        self.assertTrue(blocks[0].combined_date_heading)
        self.assertFalse(blocks[1].heading)
        self.assertEqual(blocks[0].diary_sections, (diary.sections[0],))

    def test_titled_preface_keeps_its_bookmark_and_moves_only_on_replace(self):
        from report_diary import DIARY_PREFACE
        from report_diary_pdf import diary_pdf_pages
        from report_diary_review import word_report_review
        from gpx_word_summary import report_document
        from cocoa_adventure_export import _read_merge_review

        with TemporaryDirectory() as work:
            root = Path(work)
            source = root / "diary.docx"
            note = "Unsere Jakobswegetappen"
            dated = "15.03.2020 - Der nachgeholte Start"
            interlude = "Unterwegs"
            diary_doc = Document()
            diary_doc.add_heading(note, 1)
            diary_doc.add_paragraph("Einleitung mit Bild").add_run().add_picture(_picture())
            diary_doc.add_heading(dated, 1)
            diary_doc.add_paragraph("Tracktext")
            diary_doc.add_heading(interlude, 1)
            diary_doc.add_paragraph("Dies bleibt zwischen den Etappen.")
            diary_doc.add_heading("Etappe 7", 1)
            diary_doc.save(source)

            diary = read_diary(source)
            intro, stage, later, _ = diary.sections
            matches = match_diary(diary, diary_track_targets(_tracks()))
            self.assertEqual(matches[0].target, DIARY_PREFACE)
            self.assertEqual(matches[1].target, ("track", 14))
            self.assertEqual(later.display_title, interlude)
            self.assertFalse(later.is_preface)
            self.assertIsNone(matches[2].target)
            self.assertEqual(stage.display_title, dated)

            options = SummaryOptions(output_format="docx", language="de")
            snapshot = SummarySnapshot("Tour", (), options)
            output = root / "new.docx"
            export_options = AdventureReportOptions(options, diary=diary,
                                                    diary_sections=tuple(diary_assignments(matches).items()))
            blocks = report_blocks(snapshot, export_options, (), _tracks())
            export_adventure_report(output, snapshot, export_options, (blocks,), None, Event(), ReportProgress())
            exported = Document(output)
            ensure_word_contents(exported.element.body, exported.styles.element, exported.settings.element,
                                 "de", fallback_title="Tour")
            paragraphs = exported.paragraphs
            texts = [p.text for p in paragraphs]
            self.assertEqual(texts.count(note), 1)
            self.assertEqual(texts.count("Tour"), 1)
            self.assertEqual(texts.count("Inhaltsverzeichnis"), 1)
            self.assertLess(texts.index(note), texts.index("Tour"))
            self.assertEqual(texts.index("Tour") + 1, texts.index("Inhaltsverzeichnis"))
            self.assertIsNone(paragraphs[texts.index("Tour")].paragraph_format.page_break_before)
            self.assertGreaterEqual(len(exported.sections), 2)
            self.assertEqual(exported.sections[1].start_type.name, "NEW_PAGE")
            self.assertLess(texts.index("Inhaltsverzeichnis"), texts.index("Streckentabelle"))
            self.assertTrue(paragraphs[texts.index("Streckentabelle")].paragraph_format.page_break_before)

            figure, lines = next(diary_pdf_pages(diary, (intro,), 595, 842, 96, Event(), set()))
            try:
                self.assertEqual(lines[0][5][0][0], note)
                self.assertTrue(figure.axes)
            finally:
                figure.clear()

            legacy = root / "legacy.docx"
            old, layout = report_document("Tour", "de", "portrait", "Adventure report")
            old.add_paragraph("Tour", style="Title")
            old.add_heading("Streckentabelle", 1)
            old.add_paragraph("Existing table")
            old.add_heading("Übersichtskarte", 1)
            append_diary(old, layout, diary, (replace(intro, is_preface=False),), Event(), set())
            old.add_heading("Etappe 2: Brühl-Weilerswist (15.03.2020)", 1)
            old.add_paragraph("Original stage content")
            ensure_word_contents(old.element.body, old.styles.element, old.settings.element, "de")
            old.save(legacy)
            original = legacy.read_bytes()
            report, _, matches, targets = _read_merge_review(legacy, source, _tracks(), None, lambda _: None)
            review, aliases = word_report_review(report, diary, matches, targets, "de")
            self.assertIn(intro.uid, report.imported)
            self.assertNotIn(DIARY_PREFACE, review.export())
            review.enable_replacement(True)
            chosen = {DIARY_PREFACE: review.export()[DIARY_PREFACE]}
            updated, _ = merge_existing_report(report, diary, merge_diary_groups(report, chosen),
                                              root / "merged.docx", None, "de", Event(), ReportProgress(),
                                              replace_imported=True, aliases=aliases)
            merged = Document(updated)
            texts = [p.text for p in merged.paragraphs]
            self.assertEqual(texts.count(note), 1)
            self.assertEqual(texts.count("Tour"), 1)
            self.assertLess(texts.index(note), texts.index("Tour"))
            self.assertEqual(texts.index("Tour") + 1, texts.index("Inhaltsverzeichnis"))
            self.assertEqual(merged.sections[1].start_type.name, "NEW_PAGE")
            self.assertLess(texts.index("Inhaltsverzeichnis"), texts.index("Streckentabelle"))
            self.assertLess(texts.index("Streckentabelle"), texts.index("Übersichtskarte"))
            self.assertEqual(len(merged.inline_shapes), 1)
            self.assertIn(intro.uid, read_existing_report(updated).imported)
            self.assertEqual(legacy.read_bytes(), original)

    def test_preface_is_kept_before_contents_and_the_first_stage(self):
        from report_diary import DIARY_PREFACE
        from report_diary_pdf import diary_pdf_pages
        from report_diary_review import new_report_review, word_report_review
        from cocoa_adventure_export import _read_merge_review

        with TemporaryDirectory() as work:
            root = Path(work)
            source = root / "diary.docx"
            document = Document()
            intro = "We planned this journey over the winter."
            paragraph = document.add_paragraph(intro)
            paragraph.add_run(" On foot.").italic = True
            document.add_heading("Etappe 2, 15.3.2020", 1)
            document.add_paragraph("Stage diary text.")
            document.save(source)
            diary = read_diary(source)
            self.assertTrue(diary.preface.is_preface)
            self.assertFalse(diary.warnings)
            tracks = _tracks()[:1]
            targets = diary_track_targets(tracks)
            matches = match_diary(diary, targets)
            self.assertEqual(matches[0].target, DIARY_PREFACE)
            for table in (True, False):
                with self.subTest(track_table=table):
                    summary = SummaryOptions(output_format="docx", language="de")
                    options = AdventureReportOptions(summary, table=table, diary=diary)
                    snapshot = SummarySnapshot("Tour", (), summary)
                    review = new_report_review(matches, targets, options, tracks, ())
                    self.assertEqual(review.rows()[0].uid, diary.preface.uid)
                    options = replace(options, diary_sections=tuple(review.export().items()))
                    blocks = report_blocks(snapshot, options, (), tracks)
                    self.assertTrue(blocks[0].diary_sections[0].is_preface)
                    result = export_adventure_report(root / f"new-{table}.docx", snapshot, options, (blocks,), None,
                                                     Event(), ReportProgress())
                    exported = Document(result)
                    paragraphs = exported.paragraphs
                    texts = [p.text for p in paragraphs]
                    self.assertLess(texts.index(intro + " On foot."), texts.index("Tour"))
                    self.assertEqual(texts.index("Tour") + 1, texts.index("Inhaltsverzeichnis"))
                    self.assertEqual(exported.sections[1].start_type.name, "NEW_PAGE")
                    self.assertLess(texts.index("Inhaltsverzeichnis"), texts.index("Etappe 2: JW Brühl–Weilerswist"))
                    self.assertTrue(next(p for p in paragraphs if p.text.startswith(intro)).runs[-1].italic)
                    if table:
                        self.assertLess(texts.index(intro + " On foot."), texts.index("Streckentabelle"))
                        self.assertTrue(paragraphs[texts.index("Streckentabelle")].paragraph_format.page_break_before)
                    info, _, merged_matches, available = _read_merge_review(result, source, tracks, None, lambda _: None)
                    merged_review, _ = word_report_review(info, diary, merged_matches, available, "de")
                    self.assertIn(diary.preface.uid, info.imported)
                    self.assertFalse(merged_review.export())

            path = root / "old-report.docx"
            before = Document()
            before.add_heading("Streckentabelle", 1)
            before.add_paragraph("Editable overview.")
            before.add_heading("Etappe 2: Brühl-Weilerswist (15.03.2020)", 1)
            before.add_paragraph("The original stage page.")
            ensure_word_contents(before.element.body, before.styles.element, before.settings.element, "de")
            before.save(path)
            report, _, matches, available = _read_merge_review(path, source, tracks, None, lambda _: None)
            review, _ = word_report_review(report, diary, matches, available, "de")
            merged, _ = merge_existing_report(report, diary, merge_diary_groups(report, review.export()),
                                             root / "merged.docx", None, "de", Event(), ReportProgress())
            paragraphs = Document(merged).paragraphs
            texts = [p.text for p in paragraphs]
            self.assertLess(texts.index(intro + " On foot."), texts.index("Inhaltsverzeichnis"))
            self.assertLess(texts.index("Inhaltsverzeichnis"), texts.index("Streckentabelle"))
            self.assertTrue(paragraphs[texts.index("Streckentabelle")].paragraph_format.page_break_before)
            self.assertIn("Editable overview.", texts)

            pages = tuple(diary_pdf_pages(diary, (diary.preface,), 595, 842, 96, Event(), set()))
            self.assertEqual(len(pages), 1)
            for figure, lines in pages:
                self.assertTrue(lines[0][4])
                self.assertTrue(lines[0][5][0][0].startswith(intro))
                figure.clear()

    def test_formats_and_word_number_conflict(self):
        self.assertEqual(date_hint("12.03.")[0].month, 3)
        self.assertEqual(date_hint("2024-08-03")[0].full, date(2024, 8, 3))
        self.assertEqual(date_hint("3rd August 2024")[0].full, date(2024, 8, 3))
        self.assertEqual(date_hint("3. März 2024")[0].full, date(2024, 3, 3))
        self.assertEqual(len(date_hint("08/03/2024")), 2)
        self.assertEqual(date_hint("20.4 km"), ())
        with TemporaryDirectory() as work:
            path = Path(work) / "diary.docx"
            _fixture(path)
            diary = read_diary(path)
            self.assertEqual(len(diary.sections), 3)
            self.assertTrue(diary.sections[0].automatic)
            self.assertEqual(diary.sections[0].number, "1")
            self.assertTrue(diary.sections[0].display_title.startswith("1. Etappe,"))
            self.assertTrue(any(run.image for block in diary.sections[0].blocks for run in block.runs))
            targets = diary_track_targets(_tracks())
            matches = match_diary(diary, targets)
            self.assertEqual([m.target for m in matches], [("track", 14), None, ("date", date(2023, 4, 8))])
            self.assertIn("typed", matches[1].status)
            self.assertEqual(match_diary(diary, diary_track_targets(_tracks(), {21}))[0].target, None)

    def test_gallery_numbers_rows_orientation_and_text_order(self):
        from docx.shared import Pt

        with TemporaryDirectory() as work:
            path = Path(work) / "gallery.docx"
            source = Document()
            source.add_heading("Gallery", 1)
            for i in range(7):
                p = source.add_paragraph(f"Text {i + 1}")
                image = Image.new("RGB", (72, 36) if i % 2 == 0 else (48, 96), "red")
                if i == 0:
                    image.paste("blue", (0, 0, 36, 36))
                file = BytesIO()
                exif = image.getexif()
                if i == 2:
                    exif[274] = 6
                image.save(file, "PNG", exif=exif)
                file.seek(0)
                picture = p.add_run().add_picture(file)
                picture._inline.docPr.set("descr", f"Image {i + 1}")
                if i in (0, 2):
                    xfrm = next(picture._inline.iter(tag(A, "xfrm")))
                    xfrm.set("rot", "5400000")
            source.save(path)
            diary = read_diary(path)
            with ZipFile(path) as archive:
                gallery, blocks = prepare_diary_gallery(diary.sections[0], archive, 480, 840, 760, Event(), set())
            self.assertEqual([len(row) for row in gallery.rows], [3, 3, 1])
            self.assertEqual(gallery.row_gap, 12)
            self.assertLess(gallery.height, 280)
            self.assertEqual(gallery.rows[0][0].ratio, .5)
            self.assertEqual(gallery.rows[0][2].ratio, 2.)
            with Image.open(BytesIO(gallery.rows[0][0].data)) as first:
                self.assertEqual(first.size, (36, 72))
                self.assertEqual(first.getpixel((1, 1)), (0, 0, 255))
            for row in gallery.rows:
                points = list(gallery.positions(row))
                gaps = [points[0][1], 480 - points[-1][1] - points[-1][2]]
                gaps.extend(right[1] - left[1] - left[2] for left, right in zip(points, points[1:]))
                self.assertLess(max(gaps) - min(gaps), 1e-8)
            self.assertEqual([p.runs[0].text for p in blocks], [f"Text {i + 1}" for i in range(7)])
            word = Document()
            layout = word.sections[0]
            layout.page_width, layout.page_height = Pt(570), Pt(840)
            layout.left_margin = layout.right_margin = Pt(45)
            append_diary(word, layout, diary, diary.sections, Event(), set())
            self.assertEqual(word.paragraphs[0].style.paragraph_format.alignment, WD_ALIGN_PARAGRAPH.CENTER)
            self.assertEqual([len(t._tbl.xpath(".//wp:inline")) for t in word.tables], [3, 3, 1])
            self.assertEqual([p.text for p in word.paragraphs[1:] if p.text], [f"Text {i + 1}" for i in range(7)])
            self.assertEqual(len({s.height for s in word.inline_shapes}), 1)
            self.assertEqual(word.paragraphs[1].paragraph_format.line_spacing.pt, 12)
            text = [p for p in word.paragraphs if p.text.startswith("Text")]
            self.assertTrue(all(p.style.name == "Tagebuch Text" for p in text))
            self.assertTrue(all(p.alignment is None for p in text))
            self.assertTrue(all(p.style.paragraph_format.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY for p in text))
            self.assertEqual(text[0].paragraph_format.space_before.pt, 6)
            self.assertTrue(all(p.paragraph_format.space_before is None for p in text[1:]))
            self.assertEqual(word.styles["Tagebuch Text"].font.name, "Abadi")
            self.assertEqual(word.styles["Tagebuch Text"].font.size.pt, 11)

    def test_list_restart_and_typed_heading_do_not_duplicate_numbers(self):
        with TemporaryDirectory() as work:
            path = Path(work) / "diary.docx"
            doc = Document()
            numbering = doc.part.numbering_part.element
            num = numbering.add_num(7)
            num.add_lvlOverride(0).add_startOverride(7)
            for title in ("Etappe unterwegs", "8. Etappe schon im Titel", "Etappe nach Unterbrechung"):
                heading = doc.add_heading(title, 1)
                props = heading._p.get_or_add_pPr().get_or_add_numPr()
                props.get_or_add_ilvl().val = 0
                props.get_or_add_numId().val = num.numId
            doc.save(path)
            sections = read_diary(path).sections
            self.assertEqual([s.display_title for s in sections],
                             ["7. Etappe unterwegs", "8. Etappe schon im Titel", "9. Etappe nach Unterbrechung"])

    def test_unique_date_prefix_added_to_existing_diary_title(self):
        with TemporaryDirectory() as work:
            path = Path(work) / "diary.docx"
            _fixture(path)
            diary = read_diary(path)
            current = replace(diary.sections[0], title="14.07.2023 A Rest Day in Dijon")
            source = replace(diary, sections=(current,))
            old = SimpleNamespace(import_titles=(("old-id", "A Rest Day in Dijon"),), imported={"old-id"})
            self.assertEqual(existing_diary_aliases(old, source), {current.uid: "old-id"})
            twin = replace(current, uid="different-id")
            self.assertFalse(existing_diary_aliases(old, replace(source, sections=(current, twin))))

    def test_unmatched_follow_diary_anchors_without_reordering_tracks(self):
        with TemporaryDirectory() as work:
            path = Path(work) / "diary.docx"
            _fixture(path)
            template = read_diary(path).sections[0]
        a, b = ("stage", 2), ("stage", 7)
        targets = (None, b, None, a, None, a, None, None)
        matches = tuple(DiaryMatch(replace(template, uid=str(i)), key, "", excluded=i == 7)
                        for i, key in enumerate(targets))
        groups = diary_assignments(matches)
        self.assertEqual({key: [s.uid for s in entries] for key, entries in groups.items()}, {
            ("diary-before", b): ["0"], b: ["1"], ("diary-before", a): ["2"],
            a: ["3", "4", "5"], ("diary-after", a): ["6"]})
        options = AdventureReportOptions(SummaryOptions(include_track_maps=True), table=True,
                                         diary_sections=tuple(groups.items()))
        blocks = report_blocks(SummarySnapshot("Report", (), options.summary), options, (), _tracks())
        self.assertEqual([b.track_id for b in blocks if b.kind == "track"], [14, 21])
        self.assertLess(next(i for i, b in enumerate(blocks) if b.diary_sections == groups["diary-before", a]),
                        next(i for i, b in enumerate(blocks) if b.kind == "track" and b.track_id == 14))
        self.assertEqual(tuple(diary_assignments((matches[0],))), (("diary-front",),))
        self.assertFalse(diary_assignments((matches[0],), {"0": None}))

    def test_word_contents_is_native_and_replaced_without_duplication(self):
        doc = Document()
        doc.add_paragraph("My Journey", style="Title")
        table_heading = doc.add_heading("Streckentabelle", 1)
        table_heading.paragraph_format.page_break_before = False
        doc.add_heading("Etappe 1", 1)
        doc.add_heading("1. Diary", 2)
        for _ in range(2):
            ensure_word_contents(doc.element.body, doc.styles.element, doc.settings.element, "de")
        self.assertEqual(doc.paragraphs[1].text, "Inhaltsverzeichnis")
        self.assertIsNone(doc.paragraphs[0].paragraph_format.page_break_before)
        self.assertTrue(table_heading.paragraph_format.page_break_before)
        self.assertEqual(len(table_heading._p.xpath("./w:pPr/w:pageBreakBefore")), 1)
        self.assertEqual(len(doc.element.body.xpath(".//w:instrText")), 1)
        self.assertEqual(doc.element.body.xpath(".//w:instrText")[0].text.strip(), r'TOC \o "1-2" \h \z \u')
        self.assertFalse(doc.element.body.xpath(".//w:fldSimple"))
        self.assertEqual(doc.element.body.xpath(".//w:fldChar[@w:fldCharType='begin']")[0].get(w("dirty")), "true")
        self.assertEqual(doc.settings.element.find(w("updateFields")).get(w("val")), "true")
        self.assertLess(doc.settings.element.index(doc.settings.element.find(w("updateFields"))),
                        doc.settings.element.index(doc.settings.element.find(w("compat"))))
        for level in ("TOC1", "TOC2"):
            style = doc.styles.element.xpath(f"./w:style[@w:styleId='{level}']")[0]
            self.assertEqual(style.find(f"{w('pPr')}/{w('tabs')}/{w('tab')}").get(w("leader")), "dot")
            self.assertEqual(style.find(f"{w('rPr')}/{w('i')}").get(w("val")), "0")
            self.assertEqual(style.find(f"{w('rPr')}/{w('iCs')}").get(w("val")), "0")

    def test_dat_chapters_anchor_before_unchanged_track_order(self):
        rows = (dict(internal_id=1, stage_number=1), dict(internal_id=2, stage_number=2))
        lines = ("#Map: 1.png", "#Track: internal_id=1", "#Datum: 01.08.2026", "a.jpg",
                 "#Datum: 02.08.2026", "a2.jpg", "#MediaMap: date.png",
                 "#Datum: 03.08.2026", "d.jpg", "d.jpg",
                 "#Datum: 04.08.2026", "#Map: 2.png", "#Track: internal_id=2", "b.jpg",
                 "#Datum: 03.08.2026", "#MediaMap: date.png", "d2.jpg")
        tracks = tuple(SimpleNamespace(nr=n, stage_number=n, hidden=False) for n in (1, 2))
        sections = photo_sections(lines, parse_slideshow_control_line, rows, IMAGE_EXTENSIONS)
        _, included = select_report_content(tracks, sections, "visible")
        options = AdventureReportOptions(SummaryOptions(language="de", include_track_maps=True), table=False, photos=True)
        snapshot = SummarySnapshot("Report", (), options.summary)
        report_tracks = tuple(ReportTrack(n, n, str(n), name) for n, name in ((1, "One"), (2, "Two")))
        blocks = report_blocks(snapshot, options, included, report_tracks)
        self.assertEqual([(b.kind, b.track_id) for b in blocks],
                         [("track", 1), ("photos", 1), ("photos", None), ("track", 2), ("photos", 2)])
        self.assertEqual(blocks[2].title, "03.08.2026")
        self.assertEqual([p.name for p in blocks[2].photos[0].photos], ["d.jpg", "d.jpg", "d2.jpg"])
        self.assertEqual([p.name for p in blocks[1].photos[0].photos], ["a.jpg", "a2.jpg"])
        self.assertEqual(len(select_report_content(tracks, sections, "selected", [1])[1]), 1)
        self.assertEqual(len(select_report_content(tracks, sections, "selected", [1], include_date_chapters=True)[1]), 3)

    def test_date_only_entry_uses_enclosing_diary_stages_without_reordering_the_report(self):
        tracks = (DiaryReportTrack(9, 9, "9", "Out of chronological order", date(2022, 6, 8), False),
                  DiaryReportTrack(35, 35, "35", "To Cluny", date(2021, 7, 22), False),
                  DiaryReportTrack(36, 36, "36", "Cluny - Tramayes", date(2022, 1, 3), False))
        day = date(2022, 1, 2)
        key = ("date", day)
        with TemporaryDirectory() as work:
            path = Path(work) / "diary.docx"
            document = Document()
            for heading in ("35. Etappe, 22.7.2021", "2.1.2022 Arrival in Cluny", "36. Etappe, 3.1.22"):
                document.add_heading(heading, level=1)
                document.add_paragraph("Diary text.")
            document.save(path)
            diary = read_diary(path)
        targets = diary_track_targets(tracks)
        matches = match_diary(diary, targets)
        self.assertEqual(matches[1].target, key)
        anchors = diary_date_anchors(matches, targets)
        self.assertEqual(anchors, {day: ("track", 36)})
        self.assertFalse(diary_date_anchors(matches, (targets[0], targets[2], targets[1])))
        self.assertEqual(date_destination_label(day, "de", before="Etappe 36: Cluny - Tramayes"),
                         "Neues Datumskapitel: 02.01.2022, vor Etappe 36: Cluny - Tramayes")
        options = AdventureReportOptions(SummaryOptions(include_track_maps=True), table=False,
                                         diary_sections=tuple(diary_assignments(matches).items()),
                                         diary_date_anchors=tuple(anchors.items()))
        snapshot = SummarySnapshot("Tour", (), options.summary)
        blocks = report_blocks(snapshot, options, (), tracks)
        self.assertEqual([b.track_id for b in blocks if b.kind == "track"], [9, 35, 36])
        index = next(i for i, block in enumerate(blocks) if block.stage_key == key)
        self.assertTrue(blocks[index].original_diary_heading)
        self.assertFalse(blocks[index].heading)
        self.assertEqual(blocks[index+1].track_id, 36)
        uid = diary.sections[1].uid
        choices, anchors = reviewed_diary_dates({uid: ("date-before", day, ("stage", 9))}, anchors)
        self.assertEqual(choices[uid], key)
        options = replace(options, diary_date_anchors=tuple(anchors.items()))
        self.assertEqual(report_blocks(snapshot, options, (), tracks)[0].stage_key, key)
        _, anchors = reviewed_diary_dates({uid: ("date-before", day, None)}, anchors)
        options = replace(options, diary_date_anchors=tuple(anchors.items()))
        self.assertEqual(report_blocks(snapshot, options, (), tracks)[-1].stage_key, key)

        dat = SimpleNamespace(independent_date=True, date=day, before_track=35, photos=())
        from adventure_report import report_date_placements
        self.assertEqual(report_date_placements(tracks, (dat,), (day,), anchors), {day: 35})

    def test_existing_word_merge_anchors_original_heading_before_next_stage(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            diary_path, original, result = (root / f"{name}.docx" for name in ("diary", "report", "merged"))
            headings = ("35. Etappe, 22.7.2021", "2.1.2022 Arrival in Cluny", "36. Etappe, 3.1.22")
            for path, items in ((diary_path, headings), (original, (
                    "Stage 9: Later (06/08/2022)", "Stage 35: Cluny (07/22/2021)", "Stage 36: Tramayes (01/03/2022)"))):
                document = Document()
                for title in items:
                    document.add_heading(title, level=1)
                    document.add_paragraph("Existing text.")
                document.save(path)
            from cocoa_adventure_export import _read_merge_review

            tracks = (DiaryReportTrack(35, 35, "35", "Cluny", date(2021, 7, 22), False),
                      DiaryReportTrack(36, 36, "36", "Tramayes", date(2022, 1, 3), False))
            report, diary, matches, targets = _read_merge_review(original, diary_path, tracks, None, lambda _: None)
            day = date(2022, 1, 2)
            anchors = diary_date_anchors(matches, targets)
            self.assertEqual(new_date_destination(report, day, anchors).number, "36")
            self.assertIsNone(new_date_destination(report, day, {day: None}))
            groups = merge_diary_groups(report, {("date", day): (diary.sections[1],)}, date_anchors=anchors)
            merge_existing_report(report, diary, groups, result, None, "de", Event(), ReportProgress())
            titles = [p.text for p in Document(result).paragraphs if p.style.name == "Heading 1"]
            i = titles.index(headings[1])
            self.assertTrue(titles[i-1].startswith("Stage 35"))
            self.assertTrue(titles[i+1].startswith("Stage 36"))
            self.assertNotIn("02.01.2022", titles)
            again = read_existing_report(result)
            self.assertEqual(existing_targets(again, ())[0]["date", day].title, headings[1])
            rerun = merge_diary_groups(again, {("existing-diary", diary.sections[1].uid): (diary.sections[1],)})
            self.assertEqual(rerun[0][1], day)

    def test_package_merge_keeps_existing_content_and_handles_renumbering(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            diary_path, original, result = (root / name for name in ("diary.docx", "original.docx", "merged.docx"))
            _fixture(diary_path)
            diary = read_diary(diary_path)
            doc = Document()
            doc.add_heading("Track Table", level=1)
            table = doc.add_table(rows=2, cols=3)
            for row, vals in zip(table.rows, (("No.", "Name", "Date"), ("1", "Brühl-Weilerswist", "03/15/2020"))):
                for cell, value in zip(row.cells, vals):
                    cell.text = value
            doc.add_heading("Overview Map", level=1)
            doc.add_heading("Stage 1: Brühl-Weilerswist", level=1)
            doc.add_paragraph("Manual edit on the map page.")
            image = doc.add_paragraph("Existing photo")
            image.add_run().add_picture(_picture())
            mark_insertion(image, ("stage", 1), 14)
            doc.add_heading("Sources and licences", level=1)
            doc.save(original)
            read = read_existing_report(original)
            self.assertEqual(len(read.chapters), 1)
            self.assertEqual(read.chapters[0].day, date(2020, 3, 15))
            mapped, targets = existing_targets(read, _tracks())
            self.assertIn("1 → 2", targets[0].title)
            self.assertEqual(mapped["track", 14].insertion, 5)
            groups = ((5, None, (diary.sections[0],)), (read.appendix, date(2023, 4, 8), (diary.sections[2],)))
            before = original.read_bytes()
            merged, warnings = merge_existing_report(read, diary, groups, result, None, "de", Event(), ReportProgress())
            self.assertFalse(warnings)
            self.assertEqual(original.read_bytes(), before)
            reopened = Document(merged)
            diary_body = next(p for p in reopened.paragraphs if p.text.startswith("A diary paragraph"))
            self.assertEqual(diary_body.style.name, "Tagebuch Text")
            self.assertEqual(diary_body.style.font.name, "Abadi")
            self.assertEqual(diary_body.style.font.size.pt, 11)
            self.assertEqual(diary_body.style.paragraph_format.alignment, WD_ALIGN_PARAGRAPH.JUSTIFY)
            self.assertEqual(diary_body.paragraph_format.space_before.pt, 6)
            self.assertEqual(next(p for p in reopened.paragraphs if p.text == "Manual edit on the map page.").style.name,
                             "Normal")
            text = [" ".join(p.text.split()) for p in reopened.paragraphs]
            self.assertLess(text.index("Manual edit on the map page."), text.index(diary.sections[0].display_title))
            self.assertLess(text.index(diary.sections[0].display_title), text.index("Existing photo"))
            self.assertLess(text.index(diary.sections[2].display_title), text.index("Sources and licences"))
            self.assertNotIn("08.04.2023", text)
            title = next(p for p in reopened.paragraphs if " ".join(p.text.split()) == diary.sections[0].display_title)
            self.assertEqual(title.style.name, "Heading 2")
            self.assertEqual(title.alignment, WD_ALIGN_PARAGRAPH.CENTER)
            self.assertEqual(title.runs[0].font.name, "Abadi")
            self.assertEqual(title.runs[0].font.size.pt, 20)
            with ZipFile(original) as a, ZipFile(merged) as b:
                for member in a.namelist():
                    if member.startswith("word/media/"):
                        self.assertEqual(a.read(member), b.read(member))
                self.assertEqual(xml(b.read("word/settings.xml")).find(w("updateFields")).get(w("val")), "true")
                self.assertTrue(any(n.startswith("word/media/mycamino_diary_") for n in b.namelist()))
            again = read_existing_report(merged)
            self.assertIn(diary.sections[0].uid, again.imported)
            with self.assertRaisesRegex(ValueError, "No new"):
                merge_existing_report(again, diary, ((again.chapters[0].insertion, None, (diary.sections[0],)),),
                                      root / "unchanged.docx", None, "de", Event(), ReportProgress())
            replaced = root / "replaced.docx"
            previous_position = dict(again.import_positions)[diary.sections[0].uid]
            approved = merge_diary_groups(again, {("existing-diary", diary.sections[0].uid): (diary.sections[0],)})
            self.assertEqual(approved[0][0], previous_position)
            merge_existing_report(again, diary, approved,
                                  replaced, None, "de", Event(), ReportProgress(), replace_imported=True)
            self.assertEqual(sum(" ".join(p.text.split()) == diary.sections[0].display_title and p.style.name == "Heading 2"
                                 for p in Document(replaced).paragraphs), 1)
            cancelled = Event()
            cancelled.set()
            with self.assertRaises(PDFExportCancelled):
                merge_existing_report(read, diary, groups, result, report_destination_signature(result), "de",
                                      cancelled, ReportProgress(), replace_imported=True)
            self.assertTrue(result.is_file())

    def test_existing_word_copy_reflows_known_photo_rows_without_replacing_diary(self):
        from docx.oxml import OxmlElement
        from docx.shared import Pt

        with TemporaryDirectory() as work:
            root = Path(work)
            source, diary_path, output = (root / f"{name}.docx" for name in ("source", "diary", "output"))
            _fixture(diary_path)
            diary = read_diary(diary_path)
            report = Document()
            report.add_heading("Etappe 55", 1)
            report.add_heading("55. Tagebuch", 2)
            text = report.add_paragraph("Edited diary text")
            mark = OxmlElement("w:bookmarkStart")
            mark.set(w("id"), "10")
            mark.set(w("name"), "MCDiaryEnd_example")
            text._p.append(mark)
            end = OxmlElement("w:bookmarkEnd")
            end.set(w("id"), "10")
            text._p.append(end)
            p = report.add_paragraph()
            p.paragraph_format.page_break_before = True
            mark_insertion(p, ("track", 55), 55)
            for i, (x, y) in enumerate(((90, 36), (240, 36), (140, 157))):
                shape = p.add_run().add_picture(_picture(), width=Pt(140))
                anchor = shape._inline
                anchor.tag = tag("http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing", "anchor")
                shape._inline.docPr.set("id", str(999999000 - i))
                shape._inline.docPr.set("descr", f"IMG_{i}.jpg")
                for axis, value in (("H", x), ("V", y)):
                    position = OxmlElement(f"wp:position{axis}")
                    position.set("relativeFrom", "page")
                    offset = OxmlElement("wp:posOffset")
                    offset.text = str(int(Pt(value)))
                    position.append(offset)
                    anchor.insert(0, position)
                anchor.insert(2, OxmlElement("wp:wrapNone"))
            report.save(source)
            report = read_existing_report(source)
            merge_existing_report(report, diary, (), output, None, "de", Event(), ReportProgress(),
                                  refresh_layout=True)
            with ZipFile(source) as before, ZipFile(output) as after:
                body = Document(output).element.body
                self.assertEqual(sum(1 for _ in body.xpath(".//wp:inline")), 3)
                self.assertFalse(body.xpath(".//wp:anchor"))
                text = next(p for p in body if "Edited diary text" in "".join(p.itertext()))
                self.assertEqual(text.getnext().tag, w("tbl"))
                self.assertEqual(len(body.xpath(".//w:trPr/w:cantSplit")), 2)
                self.assertEqual(len(body.xpath(".//w:instrText")), 1)
                self.assertFalse(body.xpath(".//w:fldSimple"))
                for name in before.namelist():
                    if name.startswith("word/media/"):
                        self.assertEqual(before.read(name), after.read(name))

    def test_word_and_pdf_diary_without_regenerating_maps(self):
        import Quartz
        from Foundation import NSURL

        with TemporaryDirectory() as work:
            root = Path(work)
            diary_path = root / "diary.docx"
            _fixture(diary_path)
            diary = read_diary(diary_path)
            tracks = _tracks()
            assignments = diary_assignments(match_diary(diary, diary_track_targets(tracks)))
            for fmt in ("docx", "pdf"):
                with self.subTest(format=fmt):
                    summary = SummaryOptions(output_format=fmt, language="de")
                    options = AdventureReportOptions(summary, table=False, diary=diary, diary_sections=tuple(assignments.items()))
                    snapshot = SummarySnapshot("Tour", (), summary)
                    blocks = report_blocks(snapshot, options, (), tracks)
                    self.assertEqual([(b.kind, b.title) for b in blocks],
                                     [("diary", "Etappe 2: JW Brühl–Weilerswist"),
                                      ("diary", diary.sections[2].display_title)])
                    result = export_adventure_report(root / f"report.{fmt}", snapshot, options, (blocks,), None, Event(),
                                                     ReportProgress())
                    if fmt == "docx":
                        d = Document(result)
                        self.assertIn("A diary paragraph. In italics.", [p.text for p in d.paragraphs])
                        self.assertEqual(len(d.inline_shapes), 1)
                        self.assertEqual(read_existing_report(result).chapters[0].track_id, 14)
                        self.assertEqual([p.style.name for p in d.paragraphs if p.text == diary.sections[2].display_title],
                                         ["Heading 1"])
                        heading = next(p for p in d.paragraphs if p.text == diary.sections[2].display_title)
                        self.assertEqual(heading.style.paragraph_format.alignment, WD_ALIGN_PARAGRAPH.LEFT)
                    else:
                        from report_diary_pdf import diary_pdf_pages

                        pdf = Quartz.CGPDFDocumentCreateWithURL(NSURL.fileURLWithPath_(str(result)))
                        self.assertEqual(Quartz.CGPDFDocumentGetNumberOfPages(pdf), 2)
                        self.assertIn(b"/Font", result.read_bytes(), "Diary must be written as PDF text, not outlines")
                        pages = tuple(diary_pdf_pages(diary, diary.sections[:1], 595, 842, 96, Event(), set()))
                        figure, lines = pages[0]
                        try:
                            body = next(line for line in lines if line[4])
                            self.assertEqual(body[2], 11)
                            self.assertAlmostEqual(figure.axes[0].get_position().y0 * 842 - body[1], 6)
                        finally:
                            figure.clear()
                        for figure, lines in diary_pdf_pages(diary, diary.sections[2:], 595, 842, 96, Event(), set(),
                                                             original_chapter_heading=True):
                            self.assertEqual((lines[0][2], lines[0][5][0][0]), (15, diary.sections[2].display_title))
                            figure.clear()

    def test_pdf_centers_each_wrapped_diary_heading_line_only(self):
        from AppKit import NSFontAttributeName
        from Foundation import NSAttributedString
        from gpx_pdf_layout import PAGE_SIDE
        from report_diary_pdf import _font, diary_pdf_pages

        with TemporaryDirectory() as work:
            path = Path(work) / "diary.docx"
            _fixture(path)
            diary = read_diary(path)
            section = replace(diary.sections[2], title="A long diary headline " * 5)
            width = 270
            for figure, lines in diary_pdf_pages(diary, (section,), width, 750, 96, Event(), set(),
                                                 chapter_title="Track chapter"):
                try:
                    main, *remaining = lines
                    self.assertEqual(main[0], PAGE_SIDE)
                    heading = [line for line in remaining if not line[4]]
                    self.assertGreater(len(heading), 1)
                    for x, _, size, _, body, parts in heading:
                        self.assertEqual(len(parts), 1)
                        value, (bold, italic, _) = parts[0]
                        length = NSAttributedString.alloc().initWithString_attributes_(
                            value, {NSFontAttributeName: _font(size, body, bold, italic)}).size().width
                        self.assertAlmostEqual(x + length / 2, width / 2)
                    self.assertTrue(all(line[0] == PAGE_SIDE for line in remaining if line[4]))
                finally:
                    figure.clear()


if __name__ == "__main__":
    unittest.main()
