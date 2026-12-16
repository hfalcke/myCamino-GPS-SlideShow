"""Original front matter keeps its own Word structure and rendered page size."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.shared import Mm, Pt
from PIL import Image

from adventure_report import AdventureReportOptions, export_adventure_report, report_blocks
from gpx_pdf_summary import SummaryOptions, SummarySnapshot
from report_diary import A, DIARY_PREFACE, PKG, R, WP, entry, read_diary, tag, val, w
from report_diary_word import merge_diary_groups, merge_existing_report, read_existing_report
from report_preface import _standalone_preface
from report_progress import ReportProgress


def _diary(path):
    doc = Document()
    doc.sections[0].page_width = Mm(175)
    doc.sections[0].left_margin = Mm(18)
    doc.sections[0].header.paragraphs[0].text = "Original running header"
    style = doc.styles.add_style("Cover script", WD_STYLE_TYPE.PARAGRAPH)
    style.font.name = "Georgia"
    style.font.size = Pt(38)
    style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title = doc.add_paragraph("Trail diary", style=style)
    title.paragraph_format.space_before = Pt(20)
    title._p.addprevious(OxmlElement("w:sdt"))
    doc.add_page_break()
    doc.add_heading("Vorwort", 1)
    p = doc.add_paragraph("Text in the original formatting.")
    p.runs[0].font.size = Pt(16)
    p._p.get_or_add_pPr().get_or_add_numPr().get_or_add_numId().val = 5
    image = BytesIO()
    Image.new("RGB", (64, 32), "orange").save(image, "PNG")
    picture = doc.add_paragraph().add_run().add_picture(image, width=Mm(80))
    picture._inline.tag = tag(WP, "anchor")
    doc.add_page_break()
    doc.add_heading("Etappe 1", 1)
    doc.add_paragraph("Not in the preface.")
    doc.save(path)
    return read_diary(path)


def _sections(diary):
    return tuple(s for s in (diary.preface, *diary.sections) if s and s.is_preface)


def _export(path, diary, fmt, progress=None):
    summary = SummaryOptions(output_format=fmt, language="de")
    snapshot = SummarySnapshot("Adventure title", (), summary)
    options = AdventureReportOptions(summary, diary=diary, diary_sections=((DIARY_PREFACE, _sections(diary)),))
    return export_adventure_report(path, snapshot, options, (report_blocks(snapshot, options, ()),),
                                  None, Event(), progress or ReportProgress())


class ReportPrefaceTests(unittest.TestCase):
    def test_native_preface_keeps_page_setup_styles_controls_and_anchor(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            source = root / "Diary.docx"
            diary = _diary(source)
            original = source.read_bytes()
            path = _export(root / "Report.docx", diary, "docx")
            output = Document(path)
            paragraphs = output.paragraphs
            texts = [p.text for p in paragraphs]
            cover = paragraphs[texts.index("Trail diary")]
            self.assertEqual(cover.style.font.name, "Georgia")
            self.assertEqual(cover.style.font.size.pt, 38)
            self.assertEqual(cover.alignment or cover.style.paragraph_format.alignment, WD_ALIGN_PARAGRAPH.CENTER)
            self.assertEqual(cover.paragraph_format.space_before.pt, 20)
            self.assertAlmostEqual(output.sections[0].page_width.mm, 175, places=1)
            self.assertAlmostEqual(output.sections[0].left_margin.mm, 18, places=1)
            self.assertEqual(output.sections[0].header.paragraphs[0].text, "Original running header")
            self.assertEqual(output.sections[1].header.paragraphs[0].text, "")
            self.assertEqual(output.sections[1].start_type.name, "NEW_PAGE")
            self.assertNotIn("Not in the preface.", texts)
            self.assertLess(texts.index("Vorwort"), texts.index("Adventure title"))
            self.assertEqual(texts.index("Adventure title") + 1, texts.index("Inhaltsverzeichnis"))
            paragraph = paragraphs[texts.index("Text in the original formatting.")]
            self.assertEqual(paragraph.runs[0].font.size.pt, 16)
            num_id = paragraph._p.pPr.numPr.numId.val
            self.assertNotEqual(num_id, 5)
            with ZipFile(path) as result, ZipFile(source) as source_zip:
                body = entry(result, "word/document.xml").find(w("body"))
                self.assertEqual(len(body.findall(w("sdt"))), 1)
                self.assertEqual(len([n for n in body.iter(w("br")) if val(n, "type") == "page"]), 1)
                self.assertEqual(len(list(body.iter(tag(WP, "anchor")))), 1)
                self.assertIn("MCReportContents", next(body.iter(w("instrText"))).text)
                anchor = next(body.iter(tag(WP, "anchor")))
                picture_id = next(anchor.iter(tag(A, "blip"))).get(tag(R, "embed"))
                relation = next(n for n in entry(result, "word/_rels/document.xml.rels")
                                if n.tag == tag(PKG, "Relationship") and n.get("Id") == picture_id)
                self.assertEqual(result.read("word/" + relation.get("Target")), source_zip.read("word/media/image1.png"))
                self.assertTrue(any(val(n, "numId") == str(num_id)
                                    for n in entry(result, "word/numbering.xml").findall(w("num"))))
            self.assertEqual(source.read_bytes(), original)

    def test_existing_report_can_replace_native_preface_without_duplication(self):
        with TemporaryDirectory() as work:
            root = Path(work)
            diary = _diary(root / "Diary.docx")
            src = _export(root / "Report.docx", diary, "docx")
            doc = Document(src)
            doc.add_heading("Etappe 1", 1)
            doc.add_paragraph("Keep the authored report text.")
            doc.save(src)
            original = src.read_bytes()
            info = read_existing_report(src)
            self.assertEqual([c.title for c in info.chapters], ["Etappe 1"])
            groups = merge_diary_groups(info, {DIARY_PREFACE: _sections(diary)})
            path, warnings = merge_existing_report(info, diary, groups, root / "Merged.docx", None, "de",
                                                   Event(), ReportProgress(), replace_imported=True)
            self.assertFalse(warnings)
            merged = Document(path)
            texts = [p.text for p in merged.paragraphs]
            for value in ("Trail diary", "Vorwort", "Adventure title", "Inhaltsverzeichnis", "Keep the authored report text."):
                self.assertEqual(texts.count(value), 1)
            self.assertLess(texts.index("Trail diary"), texts.index("Inhaltsverzeichnis"))
            self.assertEqual(src.read_bytes(), original)
            self.assertFalse(merged.sections[1].header.paragraphs[0].text)

    def test_pdf_accepts_native_pages_and_warns_on_fallback(self):
        import Quartz as q
        from Foundation import NSURL

        with TemporaryDirectory() as work:
            root = Path(work)
            diary = _diary(root / "Diary.docx")
            standalone = root / "Front.docx"
            _standalone_preface(standalone, diary, _sections(diary), Event())
            text = [p.text for p in Document(standalone).paragraphs]
            self.assertNotIn("Etappe 1", text)
            self.assertIn("Vorwort", text)
            source = root / "Front.pdf"
            context = q.CGPDFContextCreateWithURL(NSURL.fileURLWithPath_(str(source)),
                                                  q.CGRectMake(0, 0, 400, 600), None)
            q.CGContextBeginPage(context, None)
            q.CGContextEndPage(context)
            q.CGPDFContextClose(context)
            with patch("report_preface.render_preface_pdf", return_value=source):
                result = _export(root / "Report.pdf", diary, "pdf")
            rendered = q.CGPDFDocumentCreateWithURL(NSURL.fileURLWithPath_(str(result)))
            self.assertEqual(q.CGPDFDocumentGetNumberOfPages(rendered), 2)
            page = q.CGPDFDocumentGetPage(rendered, 1)
            self.assertEqual(q.CGPDFPageGetBoxRect(page, q.kCGPDFMediaBox).size.width, 400)
            with patch("report_preface._libreoffice", return_value=None):
                progress = ReportProgress()
                _export(root / "Fallback.pdf", diary, "pdf", progress)
            self.assertTrue(any("LibreOffice was not available" in message for message in progress.warnings()))
