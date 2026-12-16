"""Shared diary gallery geometry and orientation for Word and PDF."""

# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path
import re

from gpx_pdf_summary import check_cancelled
from report_diary import DiaryParagraph, DiaryTable


@dataclass(frozen=True)
class GalleryPicture:
    data: bytes
    ratio: float
    alt: str


@dataclass(frozen=True)
class Gallery:
    rows: tuple
    height: float
    width: float

    @property
    def row_gap(self):
        return 12 if len(self.rows) > 2 else 0

    def positions(self, row):
        widths = tuple(item.ratio * self.height for item in row)
        gutter = max(0., (self.width - sum(widths)) / (len(row) + 1))
        x = gutter
        for item, width in zip(row, widths):
            yield item, x, width
            x += width + gutter


def _row_height_limit(rows, width):
    return min(((width - 4 * (len(row) + 1)) / sum(p.ratio for p in row) for row in rows), default=float("inf"))


@dataclass(frozen=True)
class DiaryGalleryLayout:
    above: Gallery
    below: Gallery


def standard_diary_layout(gallery):
    return DiaryGalleryLayout(gallery, Gallery((), gallery.height, gallery.width))


def expanded_picture_rows(gallery):
    return len(gallery.rows) * gallery.height + max(0, len(gallery.rows) - 1) * gallery.row_gap


DIARY_LINE = 14.


def balanced_diary_layout(gallery, capacity, heading, lines, evaluate, cancel, *, grow=True, rank=None):
    """Choose one ordered gallery split and 1-3 lines of separation."""
    standard = standard_diary_layout(gallery)
    best, gap = standard, DIARY_LINE
    before = evaluate(best, gap)
    if not gallery.rows or not lines:
        return best, gap, before

    def area(layout):
        return sum(item.ratio * part.height ** 2 for part in (layout.above, layout.below)
                   for row in part.rows for item in row)

    def score(flow, image_area, gap_lines):
        if rank is None:
            pages, whitespace = flow.score
            return pages, -image_area, gap_lines, whitespace
        pages, orphans, photo_area, starts_later, whitespace = rank(flow)
        return pages, orphans, photo_area, -image_area, gap_lines, starts_later, whitespace

    best_score = score(before, area(standard), 1)
    pictures = tuple(item for row in gallery.rows for item in row)
    splits = {0, len(pictures)}
    splits.update(sum(len(row) for row in gallery.rows[:i]) for i in range(1, len(gallery.rows)))
    if len(pictures) > 1:
        splits.add(1)
    for split in sorted(splits, reverse=True):
        above = tuple(pictures[i:min(i+3, split)] for i in range(0, split, 3))
        below = tuple(pictures[i:i+3] for i in range(split, len(pictures), 3))
        upper = min(_row_height_limit(above, gallery.width), capacity - heading - 5)
        lower = min(_row_height_limit(below, gallery.width), capacity - 5)
        height_a, height_b = min(gallery.height, upper), min(gallery.height, lower)
        if (above and height_a <= 0) or (below and height_b <= 0):
            continue
        for extra in ((0., .25, .5, .75, 1.) if grow else (0.,)):
            a = height_a + extra * (upper - height_a) if above else gallery.height
            b = height_b + extra * (lower - height_b) if below else gallery.height
            candidate = DiaryGalleryLayout(replace(gallery, rows=above, height=a), replace(gallery, rows=below, height=b))
            image_area = area(candidate)
            for gap_lines in (1, 2, 3):
                check_cancelled(cancel)
                spacing = gap_lines * DIARY_LINE
                flow = evaluate(candidate, spacing)
                # Increasing the gap cannot justify putting part of the text
                # onto another page. Measure the same gallery at minimum gap.
                if gap_lines == 1:
                    pages = flow.score[0]
                elif flow.score[0] > pages:
                    continue
                candidate_score = score(flow, image_area, gap_lines)
                if candidate_score < best_score and flow.score[0] <= before.score[0]:
                    best, gap, best_score = candidate, spacing, candidate_score
    return best, gap, evaluate(best, gap)


def single_diary_picture(gallery, capacity, heading, lines, evaluate, cancel, *, photo_rank=None,
                         maximum_used=None):
    """Keep the text intact, maximizing one image within the chosen page count."""
    standard = standard_diary_layout(gallery)
    if len(gallery.rows) != 1 or len(gallery.rows[0]) != 1 or not lines:
        raise ValueError("A single picture and diary text are required.")
    row = gallery.rows[0]
    gap = DIARY_LINE
    before = evaluate(standard, gap)
    best = None
    best_score = None
    page_limit = before.score[0]
    base_rank = photo_rank(before) if photo_rank else (page_limit, 0)
    if maximum_used is None:
        maximum_used = capacity

    def score(rank, height, leading, flow):
        return (*rank[:2], -round(height, 2), not leading, *rank[2:], flow.score[1])

    for leading in (True, False):
        bound = min(_row_height_limit((row,), gallery.width),
                    capacity - (heading if leading else 0.) - 5)
        if page_limit == 1:
            # Use the measured remainder rather than the old third-of-page cap.
            bound = min(bound, maximum_used - (before.used - gallery.height))
        low = min(gallery.height, bound)
        if low <= 0:
            continue

        def candidate(height):
            part = replace(gallery, height=height)
            empty = replace(part, rows=())
            pictures = DiaryGalleryLayout(part, empty) if leading else DiaryGalleryLayout(empty, part)
            flow = evaluate(pictures, gap)
            rank = photo_rank(flow) if photo_rank else (flow.score[0], 0)
            return pictures, flow, rank

        # Search the range at increasing heights, also considering the
        # exact fit on this page even if no sampled height lands on it.
        trials = tuple(dict.fromkeys(low + (bound - low) * i / 8 for i in range(9)))
        for height in trials:
            check_cancelled(cancel)
            pictures, flow, rank = candidate(height)
            if flow.score[0] > page_limit or rank[:2] > base_rank[:2]:
                continue
            item = score(rank, height, leading, flow)
            if best_score is None or item < best_score:
                best, best_score = (pictures, gap, flow), item
        if best_score is not None and best_score[2] < -low and bool(best[0].above.rows) == leading:
            lo, hi = -best_score[2], bound
            for _ in range(9):
                check_cancelled(cancel)
                height = (lo + hi) / 2
                pictures, flow, rank = candidate(height)
                if flow.score[0] <= page_limit and rank[:2] <= best_score[:2]:
                    lo = height
                    item = score(rank, height, leading, flow)
                    if item < best_score:
                        best, best_score = (pictures, gap, flow), item
                else:
                    hi = height
    return best if best is not None else (standard, gap, before)


def expand_diary_layout(gallery, page_height, evaluate, cancel, *, spare_fraction=.10):
    """Use the first layout that fits well, or the best fit within the original page count.

    evaluate returns (page count, free space on the last page) without rendering images.
    """
    standard = standard_diary_layout(gallery)
    if not gallery.rows:
        return standard
    pages, free = evaluate(standard)
    tolerance = page_height * spare_fraction
    if not pages or free <= tolerance:
        return standard
    best, best_score = standard, free
    original_height = expanded_picture_rows(gallery)

    def search(layout, *parts):
        nonlocal best, best_score
        galleries = {part: getattr(layout, part) for part in parts}
        limits = {part: min(page_height, _row_height_limit(item.rows, item.width))
                  for part, item in galleries.items()}
        local, local_score = layout, float("inf")

        def try_size(fraction):
            nonlocal local, local_score, best, best_score
            check_cancelled(cancel)
            candidate = replace(layout, **{part: replace(item, height=item.height + fraction * (limits[part] - item.height))
                                           for part, item in galleries.items()})
            count, remaining = evaluate(candidate)
            if count <= pages:
                if remaining < local_score:
                    local, local_score = candidate, remaining
                if remaining < best_score - .1 and (expanded_picture_rows(candidate.above) +
                        expanded_picture_rows(candidate.below) > original_height + .1):
                    best, best_score = candidate, remaining
                return True
            return False

        # Sample intermediate heights because a row changing page can make
        # the remaining space jump even when the page count stays the same.
        lo = 0.
        hi = 1.
        for i in range(9):
            fraction = i / 8
            if try_size(fraction):
                lo = fraction
                hi = 1.
            else:
                if fraction > lo:
                    hi = min(hi, fraction)
        for _ in range(8):
            if hi - lo < .0005:
                break
            fraction = (lo + hi) / 2
            if try_size(fraction):
                lo = fraction
            else:
                hi = fraction
        return local

    search(standard, "above")
    if best_score <= tolerance:
        return best
    pictures = tuple(item for row in gallery.rows for item in row)
    if len(pictures) < 2:
        return best
    leading = replace(gallery, rows=(pictures[:1],))
    rows = tuple(pictures[i:i+3] for i in range(1, len(pictures), 3))
    following = replace(gallery, rows=rows, height=min(gallery.height, _row_height_limit(rows, gallery.width)))
    split = DiaryGalleryLayout(leading, following)
    lead = search(split, "above")
    if best_score <= tolerance:
        return best
    search(lead, "below")
    if best_score > tolerance:
        search(split, "above", "below")
    return best


def _picture(source, run):
    from PIL import Image, ImageOps

    data = source.read(run.image)
    with Image.open(BytesIO(data)) as original:
        orientation = original.getexif().get(274, 1)
        angle = (run.rotation / 60000) % 360
        unchanged = orientation in (None, 1) and not (angle or run.flip_h or run.flip_v)
        if unchanged and original.format in {"JPEG", "PNG", "GIF", "TIFF", "BMP"}:
            original.load()
            return GalleryPicture(data, original.width / original.height, run.alt)
        im = ImageOps.exif_transpose(original)
        if run.flip_h:
            im = ImageOps.mirror(im)
        if run.flip_v:
            im = ImageOps.flip(im)
        quarter_turns = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
                         270: Image.Transpose.ROTATE_90}
        if angle in quarter_turns:
            im = im.transpose(quarter_turns[angle])
        elif angle:
            im = im.convert("RGBA").rotate(-angle, Image.Resampling.BICUBIC, expand=True)
        output = BytesIO()
        if "A" in im.getbands() or "transparency" in im.info or original.format != "JPEG":
            im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB").save(output, "PNG")
        else:
            im.convert("RGB").save(output, "JPEG", quality=94)
        return GalleryPicture(output.getvalue(), im.width / im.height, run.alt)


def _compact_line_breaks(runs):
    text = "".join(run.text for run in runs)
    gaps = tuple(re.finditer(r"\n(?:[^\S\n]*\n){2,}", text))
    if not gaps:
        return tuple(runs)
    remove = iter((m.start() + m[0].index("\n", 1) + 1, m.end()) for m in gaps)
    interval = next(remove, None)
    compacted, start = [], 0
    for run in runs:
        end = start + len(run.text)
        cursor = start
        parts = []
        while interval and interval[0] < end:
            if interval[0] > cursor:
                parts.append(text[cursor:interval[0]])
            cursor = max(cursor, interval[1])
            if interval[1] > end:
                break
            interval = next(remove, None)
        parts.append(text[cursor:end])
        if value := "".join(parts):
            compacted.append(replace(run, text=value))
        start = end
    return tuple(compacted)


def prepare_diary_gallery(section, source, width, page_height, available_height, cancel, warnings):
    """Extract pictures from paragraphs and table cells while preserving text order."""
    from PIL import Image

    pictures, blocks = [], []

    def strip(paragraph):
        runs = []
        for run in paragraph.runs:
            if not run.image:
                runs.append(run)
                continue
            check_cancelled(cancel)
            try:
                pictures.append(_picture(source, run))
            except (OSError, KeyError, ValueError, SyntaxError, EOFError, Image.DecompressionBombError):
                warnings.add(f"Unreadable diary image: {Path(run.image).name}")
        return replace(paragraph, runs=_compact_line_breaks(runs) if any(run.text.strip() for run in runs) else ())

    for block in section.blocks:
        check_cancelled(cancel)
        if isinstance(block, DiaryParagraph):
            stripped = strip(block)
            if stripped.runs or stripped.bullet:
                blocks.append(stripped)
        else:
            rows = tuple(tuple(tuple(strip(p) for p in cell) for cell in row) for row in block.rows)
            if any(p.runs or p.bullet for row in rows for cell in row for p in cell):
                blocks.append(DiaryTable(rows))

    rows = tuple(tuple(pictures[i:i+3]) for i in range(0, len(pictures), 3))
    # Reserve equal minimum gutters even for the widest row.
    height = min(page_height / 3, max(1., available_height - 40), _row_height_limit(rows, width))
    return Gallery(rows, max(1., height), width), tuple(blocks)
