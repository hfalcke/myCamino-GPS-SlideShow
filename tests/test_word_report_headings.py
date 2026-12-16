"""Word heading styles, balanced soft line breaks and report order."""

import unittest

from docx.enum.text import WD_ALIGN_PARAGRAPH

from gpx_word_summary import report_document
from report_word_headings import add_word_heading, balanced_heading


class WordReportHeadingTests(unittest.TestCase):
    def test_balanced_word_breaks_keep_the_title_and_date_together(self):
        examples = (
            ("Etappe 31: Saint-Jean nach Roncesvalles (03.08.2026)", 32, 2),
            ("Etappe 31: Saint-Jean nach Roncesvalles ueber den Pass und ins Tal (03.08.2026)", 28, 4),
        )
        for title, width, count in examples:
            with self.subTest(width=width):
                lines = balanced_heading(title, width, len)
                self.assertEqual(len(lines), count)
                self.assertEqual(" ".join(lines), title)
                lengths = tuple(map(len, lines))
                self.assertLessEqual(max(lengths), width)
                self.assertGreaterEqual(lengths[0], max(lengths[1:]))
                self.assertGreaterEqual(lengths[-1], lengths[-2] / 3)
                self.assertTrue(lines[-1].endswith("(03.08.2026)"))

    def test_stage_48_can_leave_only_the_date_on_line_two_of_heading_one(self):
        title = "Etappe 48: Le-Puy-en-Velay - St-Privat-d'Allier"
        for date in ("(03.07.2022)", "(07/03/2022)"):
            with self.subTest(date=date):
                text = f"{title} {date}"
                self.assertEqual(balanced_heading(text, len(title), len), (title, date))
                self.assertEqual(len(balanced_heading(text, len(title), len, level=2)), 3)
                self.assertEqual(balanced_heading(text, len(text), len), (text,))

        # A non-date suffix still needs to meet the ordinary balance rule.
        self.assertEqual(len(balanced_heading(f"{title} (Nachtrag!)", len(title), len)), 3)

    def test_stage_88_prefers_date_on_second_line_over_balancing(self):
        title = "Etappe 88: Santo Domingo de Calzada - Belorado"
        date = "(24.07.2024)"
        text = f"{title} {date}"
        width = len(title) + 2
        self.assertEqual(balanced_heading(text, width, len), (title, date))
        self.assertNotEqual(balanced_heading(text, width, len, level=2), (title, date))
        self.assertEqual(balanced_heading(text, len(text), len), (text,))
        lines = balanced_heading(text, len(title) - 1, len)
        self.assertEqual(" ".join(lines), text)
        self.assertTrue(all(len(line) < len(title) for line in lines))

    def test_stage_details_move_as_one_line_even_in_preformatted_headings(self):
        from gpx_pdf_layout import _track_heading

        title = "Etappe 88: Santo Domingo de Calzada - Belorado"
        for suffix in ("(24.07.2024)", "(24,2 km)", "(24.07.2024, 24,2 km)", "(07/24/2024, 24.2 km)"):
            heading = f"{title} {suffix}"
            wrappers = (
                lambda width: balanced_heading(heading, width, len),
                lambda width: balanced_heading(title, width, len, trailing_details=suffix),
                lambda width: _track_heading(title, suffix, width, lambda text, *_: len(text)),
            )
            for wrap in wrappers:
                with self.subTest(suffix=suffix, wrapper=wrap):
                    self.assertEqual(wrap(len(heading)), (heading,))
                    self.assertEqual(wrap(len(title)), (title, suffix))
                    lines = wrap(len(title) - 1)
                    self.assertNotEqual(lines[0], title)
                    self.assertTrue(lines[-1].endswith(suffix))
                    self.assertTrue(all(len(line) < len(title) for line in lines))

    def test_headings_stay_editable_and_keep_the_outline_level(self):
        for orientation in ("portrait", "landscape"):
            document, section = report_document("Test", "de", orientation, "Adventure report")
            for level, alignment in ((1, WD_ALIGN_PARAGRAPH.LEFT), (2, WD_ALIGN_PARAGRAPH.CENTER)):
                text = "Ein langer Titel mit vielen Worten fuer einen mehrzeiligen Eintrag im Inhaltsverzeichnis"
                item = add_word_heading(document, section, text, level=level)
                self.assertEqual(" ".join(item.text.split()), text)
                self.assertGreater(len(item.text.splitlines()), 1)
                self.assertEqual(item.style.name, f"Heading {level}")
                self.assertTrue(item.style.element.xpath(f"./w:pPr/w:outlineLvl[@w:val='{level-1}']"))
                self.assertEqual(item.style.font.name, "Abadi")
                self.assertEqual(item.style.font.size.pt, 20)
                self.assertEqual(item.style.paragraph_format.alignment, alignment)
                self.assertIsNone(item.runs[0].font.size)
            self.assertEqual(len(document.paragraphs), 2)
