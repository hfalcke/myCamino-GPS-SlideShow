"""Fit Word photo rows after diary text without forcing a page break."""

import unittest
from itertools import groupby
from types import SimpleNamespace

from gpx_word_summary import report_document
from photo_report import PhotoPlacement, append_word_photo_rows
from report_page_flow import Flow, plan_photo_flow


def _plan(rows, page_height, occupied, limit, *, allow_extra_photos=True):
    if occupied is None or occupied[1] >= page_height - 3:
        return None
    placements = tuple(PhotoPlacement(object(), 0, i, 80., height)
                       for i, (height, count) in enumerate(rows) for _ in range(count))
    return plan_photo_flow(placements, 520, Flow(page_height - 3, occupied[1]), limit,
                           left=36, top=0, gutter=1., word=True, section_break=True,
                           optimistic=Flow(page_height, occupied[0]), allow_extra_photos=allow_extra_photos)


class WordPhotoFlowTests(unittest.TestCase):
    SANTIAGO_ROWS = tuple(zip(
        (125.3, 120.1, 146.7, 146.7, 120.1, 105.3, 140.2, 120.5, 125.8, 125.8, 126.0, 125.8),
        (3, 4, 3, 3, 4, 4, 4, 4, 3, 3, 3, 3),
    ))

    def test_santiago_single_orphan_row_needs_only_a_small_reduction(self):
        scale = _plan(self.SANTIAGO_ROWS, 769.9, (603., 640.), 26).scale
        self.assertGreater(scale, .95)
        self.assertLess(scale, .99)
        self.assertEqual(sum(count for _, count in self.SANTIAGO_ROWS), 41)

    def test_santiago_stage_59_can_save_a_page_with_a_small_photo_allowance(self):
        sizes = (124.369, 119.164, 124.369, 93.137, 104.530, 93.097, 104.530, 100.455,
                 119.520, 119.520, 119.520, 100.455, 114.519, 89.468)
        counts = (3, 4, 3, 4, 4, 4, 4, 4, 3, 3, 3, 4, 4, 4)
        photos = tuple(PhotoPlacement(object(), 0, i, 70., height)
                       for i, (height, count) in enumerate(zip(sizes, counts, strict=True))
                       for _ in range(count))
        kwargs = dict(left=36., top=0., gutter=1., word=True, section_break=True,
                      optimistic=Flow(769.9, 657.275), diary_gap=14.)
        strict = plan_photo_flow(photos, 523.3, Flow(766.9, 693.275), 26, allow_extra_photos=False, **kwargs)
        plan = plan_photo_flow(photos, 523.3, Flow(766.9, 693.275), 26, **kwargs)
        self.assertEqual(len(strict.pages), 4)
        self.assertEqual(tuple(map(len, plan.pages)), (0, 26, 25))
        self.assertGreaterEqual(plan.scale, .95)
        self.assertEqual([p.photo for page in plan.pages for p in page], [p.photo for p in photos])

    def test_santiago_stage_ten_compacts_even_without_a_trusted_diary_height(self):
        from threading import Event
        from adventure_report import AdventureReportOptions, ReportBlock, _word_photo_run
        from gpx_pdf_summary import SummaryOptions
        from photo_report import PhotoPage, PhotoSection

        heights = (134.40, 172.53, 134.40, 162.07, 162.07, 168.74, 130.07, 183.63, 144.91)
        counts = (3, 2, 3, 3, 3, 3, 3, 3, 4)
        placements = tuple(PhotoPlacement(object(), 0, i, 80., height)
                           for i, (height, count) in enumerate(zip(heights, counts)) for _ in range(count))
        photo_section = PhotoSection(1, 10, "Stage 10", "", "track", ())
        block = ReportBlock("photos", "Stage 10", 10, ("stage", 10), (photo_section,), False, "Stage 10")
        later = ReportBlock("track", "Stage 11", 11, ("stage", 11), stage_header="Stage 11")
        plan = ((block, PhotoPage(photo_section, True, placements)), (later, None))
        _, section = report_document("Test", "en", "portrait", "Adventure report")
        options = AdventureReportOptions(SummaryOptions(output_format="docx"), density=26)
        result = _word_photo_run(plan, 0, section, None, options, "Test", follows_diary=True, cancel=Event())
        self.assertEqual(tuple(map(len, result.pages)), (0, 14, 13))
        actual = [p for page in result.pages for p in page]
        self.assertTrue(any(p.height < source.height for p, source in zip(actual, placements, strict=True)))
        self.assertFalse(result.joined_lead)
        self.assertEqual([p.photo for page in result.pages for p in page], [p.photo for p in placements])

    def test_landscape_budget_uses_the_space_below_the_diary(self):
        rows = ((250., 4), (250., 4))
        with_diary = _plan(rows, 523.3, (34., 48.), 12)
        empty_page = _plan(rows, 523.3, (0., 0.), 12)
        self.assertEqual(tuple(map(len, with_diary.pages)), (8,))
        self.assertLess(min(p.height for p in with_diary.pages[0]), 250.)
        self.assertGreaterEqual(min(p.height for p in with_diary.pages[0]), .8 * 250.)
        self.assertEqual(empty_page.scale, 1.)

    def test_keep_original_size_when_fit_is_unclear_or_cannot_save_a_page(self):
        cases = (
            (self.SANTIAGO_ROWS, None, 26),
            (self.SANTIAGO_ROWS, (700., 770.), 26),
            (self.SANTIAGO_ROWS, (603., 640.), 20),
            (((495., 2),), (0., 0.), 26),
            (((400., 2), (570., 2)), (0., 0.), 26),
        )
        for rows, occupied, limit in cases:
            with self.subTest(occupied=occupied, limit=limit):
                plan = _plan(rows, 769.9, occupied, limit, allow_extra_photos=False)
                self.assertTrue(plan is None or plan.scale == 1.)

    def test_scaled_rows_reuse_photos_and_keep_fixed_gaps_and_aspect_ratio(self):
        for orientation in ("portrait", "landscape"):
            with self.subTest(orientation=orientation):
                document, section = report_document("Test", "en", orientation, "Adventure report")
                photos = [SimpleNamespace(prepared_path=f"{index}.jpeg") for index in range(3)]
                placements = tuple(PhotoPlacement(photo, 40., float(index // 2), 120. + 10 * index, 100.)
                                   for index, photo in enumerate(photos))
                width = section.page_width.pt - section.left_margin.pt - section.right_margin.pt
                plan = plan_photo_flow(placements, width, Flow(190.), 8, left=section.left_margin.pt, top=0,
                                       word=True, gutter=1.)
                drawn = []
                for page in plan.pages:
                    append_word_photo_rows(document, section, page, lambda _, p: drawn.append(p))
                self.assertEqual([p.photo for p in drawn], photos)
                self.assertEqual(len(document.tables), 2)
                self.assertFalse(document.paragraphs)
                self.assertLess(min(p.height for p in drawn), 100.)
                self.assertAlmostEqual(drawn[1].width / drawn[1].height, 1.3)
                self.assertAlmostEqual(drawn[1].x - (drawn[0].x + drawn[0].width), 1.)
                self.assertAlmostEqual(drawn[0].x - section.left_margin.pt, section.page_width.pt -
                                       section.right_margin.pt - (drawn[1].x + drawn[1].width))

    def test_santiago_stage_22_keeps_four_photo_row_on_one_photo_page(self):
        sizes = (
            (144.914, (108.686, 108.686, 108.686, 193.219)),
            (130.069, (173.425,) * 3),
            (109.374, (145.581, 145.832, 145.832, 82.031)),
            (109.321, (145.761, 145.761, 81.991, 145.761)),
            (130.069, (173.425,) * 3),
            (130.045, (173.394, 173.488, 173.394)),
        )
        placements = tuple(PhotoPlacement(object(), 0, i, width, height)
                           for i, (height, widths) in enumerate(sizes) for width in widths)
        result = plan_photo_flow(placements, 523.3, Flow(766.9, 683.77), 26, left=36, top=0, gutter=1.,
                                 word=True, section_break=True, optimistic=Flow(769.9, 647.77), diary_gap=14.)
        self.assertEqual(tuple(map(len, result.pages)), (0, 21))
        rows = [tuple(row) for _, row in groupby(result.pages[1], key=lambda p: p.y)]
        self.assertEqual([len(row) for row in rows], [4, 3, 4, 4, 3, 3])
        self.assertFalse(result.word_breaks)
        self.assertFalse(result.joined_lead)
        self.assertEqual(result.scale, 1.)
        self.assertEqual(sum(row[0].height < sizes[i][0] for i, row in enumerate(rows)), 1)
        for before, after in zip(placements, result.pages[1], strict=True):
            self.assertIs(before.photo, after.photo)
            self.assertAlmostEqual(before.width / before.height, after.width / after.height)
            self.assertGreaterEqual(after.height, before.height * .8)

    def test_split_lead_only_when_the_first_part_stays_with_the_diary(self):
        # A first row of four makes a useful split only when Word can move
        # the first piece onto the diary page and leave the other below.
        photos = tuple(PhotoPlacement(object(), 0, i, 80., height)
                       for i, (count, height) in enumerate(((4, 130.), (3, 150.), (3, 180.)))
                       for _ in range(count))
        result = plan_photo_flow(photos, 523.3, Flow(500., 380.), 9, left=36, top=0, gutter=1.,
                                 word=True, optimistic=Flow(503., 340.), diary_gap=14., allow_extra_photos=False)
        self.assertEqual(tuple(map(len, result.pages)), (0, 7, 3))
        self.assertEqual(len(tuple(next(groupby(result.pages[1], key=lambda p: p.y))[1])), 4)
        self.assertEqual([p.photo for page in result.pages for p in page], [p.photo for p in photos])
