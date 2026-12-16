"""Page budgeting for connected diary and slideshow content."""

from itertools import groupby
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest

from photo_report import PhotoPlacement
from report_diary_images import (Gallery, GalleryPicture, balanced_diary_layout, single_diary_picture,
                                 standard_diary_layout)
from report_page_flow import Flow, diary_flow, plan_photo_flow, word_diary_bounds


def _photos(heights, counts=(1,), ratios=(1.,)):
    placements = []
    for i, height in enumerate(heights):
        for j in range(counts[i % len(counts)]):
            ratio = ratios[len(placements) % len(ratios)]
            placements.append(PhotoPlacement(SimpleNamespace(path=Path(f"{i}-{j}.jpg")), 0., i, ratio * height, height))
    return tuple(placements)


class SharedPageFlowTests(unittest.TestCase):
    def test_santiago_singleton_joins_next_row_without_shrinking_the_rest(self):
        photos = _photos((124.6, 124.6, 109.3), (1, 3, 4), (.75, 4/3, .75, 4/3))
        plan = plan_photo_flow(photos, 523.3, Flow(766.9, 668.), 26, left=36, top=36,
                               gutter=1., diary_gap=14.)
        self.assertEqual(len(plan.pages), 2)
        self.assertFalse(plan.pages[0])
        self.assertTrue(plan.joined_lead)
        self.assertEqual(plan.orphan_rows, 0)
        first = next(tuple(group) for _, group in groupby(plan.pages[1], key=lambda p: p.y))
        rest = plan.pages[1][len(first):]
        self.assertEqual(len(first), 4)
        self.assertEqual(tuple(p.photo for p in first + rest), tuple(p.photo for p in photos))
        self.assertGreater(first[0].height, .98 * photos[0].height)
        self.assertLess(first[0].height, photos[0].height)
        self.assertEqual(tuple(p.height for p in rest), tuple(p.height for p in photos[4:]))

    def test_photo_gap_only_applies_when_the_gallery_shares_the_diary_page(self):
        photos = _photos((40.,))
        on_diary = plan_photo_flow(photos, 100., Flow(120., 55.), 10,
                                   left=36, top=36, gutter=1., diary_gap=14.)
        next_page = plan_photo_flow(photos, 100., Flow(120., 77.), 10,
                                    left=36, top=36, gutter=1., diary_gap=14.)
        self.assertEqual(on_diary.pages[0][0].y, 36 + 55 + 14 + .5)
        self.assertFalse(next_page.pages[0])
        self.assertEqual(next_page.pages[1][0].y, 36.5)

    def test_single_diary_picture_uses_spare_space_instead_of_blank_lines(self):
        image = GalleryPicture(b"", 1., "Santiago")
        gallery = Gallery(((image,),), 280., 523.)
        lines = (14.,) * 22
        evaluate = lambda layout, gap: diary_flow(Flow(770.), layout, 56., lines, gap)
        layout, gap, used = single_diary_picture(gallery, 770., 56., lines, evaluate, Event(),
                                                 photo_rank=lambda flow: (len(flow.closed) + 2, 0))
        self.assertEqual(gap, 14.)
        self.assertEqual(layout.above.rows, ((image,),))
        self.assertEqual(layout.above.height, 392.)
        self.assertAlmostEqual(used.used, 770.)

    def test_word_diary_bounds_rejects_both_tight_and_multipage_estimates(self):
        self.assertEqual(word_diary_bounds(Flow(765.9, 738.4), 769.9), (714.4, 750.4))
        self.assertIsNone(word_diary_bounds(Flow(765.9, 752.4), 769.9))
        self.assertIsNone(word_diary_bounds(Flow(765.9, 100., (720.,)), 769.9))

    def test_pdf_balances_all_pages_and_fills_diary_remainder_first(self):
        photos = _photos((38., 38., 38., 38., 38.))
        plan = plan_photo_flow(photos, 100., Flow(120., 60.), 8, left=36., top=36., gutter=1.)
        self.assertEqual(len(plan.pages), 3)
        self.assertEqual(tuple(map(len, plan.pages)), (1, 2, 2))
        self.assertEqual(plan.pages[0][0].y, 96.5)
        self.assertEqual(plan.scale, 1.)
        self.assertEqual([p.photo for page in plan.pages for p in page], [p.photo for p in photos])

    def test_can_save_a_page_with_a_reduction_between_fifteen_and_twenty_percent(self):
        photos = _photos((60., 60.))
        plan = plan_photo_flow(photos, 80., Flow(100.), 8, left=10., top=10., gutter=1.)
        self.assertEqual(len(plan.pages), 1)
        self.assertGreaterEqual(plan.scale, .8)
        self.assertLess(plan.scale, .85)
        self.assertAlmostEqual(plan.pages[0][0].height, 60 * plan.scale)
        self.assertGreater(2 * (60 * (plan.scale + .001) + 1), 100.)

    def test_scale_and_repartition_never_violate_count_or_image_bounds(self):
        photos = _photos((145., 120., 145., 120., 145.), (2, 3), (2., .7, 1.))
        for word in (True, False):
            with self.subTest(word=word):
                plan = plan_photo_flow(photos, 560., Flow(360., 110.), 5, left=36., top=36., gutter=1., word=word)
                out = tuple(p for page in plan.pages for p in page)
                for before, after in zip(photos, out, strict=True):
                    self.assertIs(before.photo, after.photo)
                    self.assertAlmostEqual(before.width / before.height, after.width / after.height)
                    self.assertGreaterEqual(after.height + 1e-6, before.height * .8)
                    self.assertLessEqual(after.height, before.height + 1e-6)
                for page in plan.pages:
                    self.assertLessEqual(len(page), 5)
                    for _, matching in groupby(page, key=lambda p: p.y):
                        row = list(matching)
                        for a, b in zip(row, row[1:]):
                            self.assertAlmostEqual(a.x + a.width + 1, b.x)

    def test_does_not_reduce_if_no_page_is_saved(self):
        photos = _photos((64., 64.))
        plan = plan_photo_flow(photos, 100., Flow(100.), 8, left=0., top=0., gutter=1.)
        self.assertEqual(tuple(p.height for page in plan.pages for p in page), (64., 64.))

    def test_expands_photo_limit_only_to_save_a_page(self):
        for word in (False, True):
            for count, limit, expected in ((9, 8, (9,)), (28, 26, (28,)),
                                            (29, 26, None)):
                with self.subTest(word=word, count=count, limit=limit):
                    photos = _photos((30.,) * count)
                    kwargs = dict(left=0., top=0., gutter=1., word=word, diary_gap=14.,
                                  section_break=True)
                    strict = plan_photo_flow(photos, 100., Flow(1200.), limit, allow_extra_photos=False, **kwargs)
                    plan = plan_photo_flow(photos, 100., Flow(1200.), limit, **kwargs)
                    if expected is None:
                        self.assertEqual(plan, strict)
                    else:
                        self.assertLess(plan.flow.score[0], strict.flow.score[0])
                        self.assertEqual(tuple(map(len, plan.pages)), expected)
                        self.assertEqual([p.photo for p in plan.pages[0]], [p.photo for p in photos])

    def test_retains_normal_limit_when_height_still_requires_another_page(self):
        photos = _photos((100., 100., 100.))
        kwargs = dict(left=0., top=0., gutter=1., word=True)
        strict = plan_photo_flow(photos, 120., Flow(220.), 2, allow_extra_photos=False, **kwargs)
        flexible = plan_photo_flow(photos, 120., Flow(220.), 2, **kwargs)
        self.assertEqual(flexible, strict)
        self.assertEqual(tuple(map(len, flexible.pages)), (2, 1))

    def test_diary_keeps_pictures_in_order_and_never_uses_spacing_on_an_empty_page(self):
        pictures = tuple(GalleryPicture(b"", ratio, str(i)) for i, ratio in enumerate((.5, 1.2, 1.5, 1.1, 2., .7)))
        gallery = Gallery((pictures[:3], pictures[3:]), 70., 300.)
        lines = (14.,) * 26

        def evaluate(candidate, gap):
            return diary_flow(Flow(300., 200.), candidate, 24., lines, gap)

        layout, gap, flow = balanced_diary_layout(gallery, 300., 24., lines, evaluate, Event())
        self.assertIn(gap, (14., 28., 42.))
        combined = layout.above.rows + layout.below.rows
        self.assertEqual(tuple(p for row in combined for p in row), pictures)
        self.assertTrue(all(1 <= len(row) <= 3 for row in combined))
        self.assertLessEqual(flow.score[0], evaluate(standard_diary_layout(gallery), 14.).score[0])
        self.assertEqual(Flow(100., 90.).add(60., gap=14.).used, 60.)
