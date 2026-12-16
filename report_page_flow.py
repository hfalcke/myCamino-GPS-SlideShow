"""Page-fill scoring shared by the Word and PDF diary/report writers."""

# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import dataclass, replace
from itertools import accumulate, groupby
import math


@dataclass(frozen=True)
class Flow:
    capacity: float
    used: float = 0.
    closed: tuple = ()

    def new_page(self):
        return Flow(self.capacity, 0., self.closed + (self.used,))

    def add(self, height, *, gap=0., keep=0.):
        needed = height + min(keep, max(0., self.capacity - height))
        if self.used and self.used + gap + needed > self.capacity + 1e-6:
            return self.new_page().add(height)
        return replace(self, used=self.used + height + (gap if self.used else 0.))

    @property
    def score(self):
        fills = (*self.closed, self.used)
        return len(fills), sum((max(0., self.capacity - fill) / self.capacity) ** 2 for fill in fills)


def diary_flow(flow, layout, heading, lines, gap, *, row_overhead=0.):
    """Keep the heading with the first row or first lines, not the entire diary."""
    first = layout.above.height + row_overhead if layout.above.rows else sum(lines[:2])
    if heading:
        flow = flow.add(heading, keep=first)
    for i, _ in enumerate(layout.above.rows):
        flow = flow.add(layout.above.height + row_overhead, gap=layout.above.row_gap if i else 0.)
    for i, height in enumerate(lines):
        flow = flow.add(height, gap=gap if not i and layout.above.rows else 0.)
    for i, _ in enumerate(layout.below.rows):
        flow = flow.add(layout.below.height + row_overhead, gap=layout.below.row_gap if i else gap if lines else 0.)
    return flow


@dataclass(frozen=True)
class PhotoFlow:
    pages: tuple
    scale: float
    flow: Flow
    word_breaks: bool = False
    orphan_rows: int = 0
    joined_lead: bool = False

    @property
    def area(self):
        return sum(p.width * p.height for page in self.pages for p in page)


def photo_flow_rank(plan):
    pages, whitespace = plan.flow.score
    return pages, plan.orphan_rows, -round(plan.area, 2), not any(plan.pages[:1]), whitespace


def word_diary_bounds(flow, available):
    """Only trust a one-page estimate, with room for Word's text rounding."""
    if not flow.closed and flow.used + 22 < available:
        return max(0., flow.used - 24), flow.used + 12
    return None


@dataclass(frozen=True)
class _PhotoRows:
    rows: tuple
    split_lead: bool = False


def _photo_rows(placements, width, gutter, *, join_lead):
    """Local re-partitions keep source sizes as upper bounds for prepared JPEGs."""
    baseline = tuple(tuple(row) for _, row in groupby(placements, key=lambda p: p.y))
    shapes = [tuple(map(len, baseline))]
    for offset in (-1, 0, 1):
        # Try moving one picture across alternating row boundaries throughout
        # the chapter, not just at the old page breaks.
        for parity in (0, 1):
            counts = list(shapes[0])
            if offset:
                for i in range(parity, len(counts) - 1, 2):
                    if counts[i] + offset >= 1 and counts[i+1] - offset >= 1:
                        counts[i] += offset
                        counts[i+1] -= offset
            else:
                for i in range(parity, len(counts) - 1, 2):
                    count = counts[i] + counts[i+1]
                    counts[i], counts[i+1] = (count + 1) // 2, count // 2
            key = tuple(counts)
            if key not in shapes:
                shapes.append(key)

    yield _PhotoRows(tuple((row, .8) for row in baseline))
    if join_lead and len(baseline) > 1 and len(baseline[0]) == 1 and len(baseline[1]) > 1:
        for take in range(len(baseline[1]), 0, -1):
            joined = baseline[0] + baseline[1][:take]
            # Resize only those photos that exceed the common row height.
            height = min(min(p.height for p in joined),
                         (width - gutter * (len(joined) + 1)) / sum(p.width / p.height for p in joined))
            minimum = .8 * max(p.height for p in joined)
            if height >= minimum:
                row = tuple(replace(p, width=p.width * height / p.height, height=height) for p in joined)
                tail = (baseline[1][take:], *baseline[2:]) if take < len(baseline[1]) else baseline[2:]
                yield _PhotoRows(((row, minimum / height), *((r, .8) for r in tail)))
    for counts in shapes[1:]:
        rows = []
        for start, end in zip(accumulate((0, *counts)), accumulate(counts)):
            row = placements[start:end]
            widest_height = (width - gutter * (len(row) + 1)) / sum(p.width / p.height for p in row)
            height = min(widest_height, *(p.height for p in row))
            minimum = max(p.height for p in row) * .8
            if height < minimum:
                break
            resized = tuple(replace(p, width=p.width * height / p.height, height=height) for p in row)
            rows.append((resized, minimum / height))
        else:
            yield _PhotoRows(tuple(rows))

    # Split the first row so part can stay with the diary while the rest
    # moves to the following page. Keep their original print dimensions.
    first, *rest = baseline
    if join_lead and len(first) > 1:
        for count in range(1, len(first)):
            pieces = first[:count], first[count:]
            floors = tuple((min(1., (width - gutter * (len(piece) + 1)) / sum(p.width for p in piece)), piece)
                           for piece in pieces)
            if all(fit >= .8 for fit, _ in floors):
                yield _PhotoRows(
                    (*((tuple(replace(p, width=p.width * fit, height=p.height * fit) for p in piece), .8 / fit)
                       for fit, piece in floors), *((row, .8) for row in rest)), split_lead=True)


def relaxed_photo_limit(limit):
    return limit + max(1, limit // 10)


def plan_photo_flow(placements, width, start, limit, *, left, top, gutter, word=False, section_break=False,
                    optimistic=None, compact=True, diary_gap=0., cancel=None, allow_extra_photos=True):
    """Keep the normal photo limit unless a small increase saves a page."""
    placements = tuple(placements)
    kwargs = dict(left=left, top=top, gutter=gutter, word=word, section_break=section_break,
                  optimistic=optimistic, compact=compact, diary_gap=diary_gap, cancel=cancel)
    normal = _plan_photo_flow(placements, width, start, limit, **kwargs)
    if allow_extra_photos and normal is not None and len(placements) > limit:
        upper = relaxed_photo_limit(limit)
        minimum_pages = len(start.closed) + (len(placements) + upper - 1) // upper
        if minimum_pages < normal.flow.score[0]:
            relaxed = _plan_photo_flow(placements, width, start, upper, **kwargs)
            if relaxed is not None and relaxed.flow.score[0] < normal.flow.score[0]:
                return relaxed
    return normal


def _plan_photo_flow(placements, width, start, limit, *, left, top, gutter, word, section_break,
                     optimistic, compact, diary_gap, cancel):
    """Reflow a stage in order. Never reduce a photo by more than 20% per dimension."""
    from gpx_pdf_summary import check_cancelled

    if not placements:
        return PhotoFlow((), 1., start)
    alternatives = tuple(_photo_rows(placements, width, gutter, join_lead=bool(diary_gap)))
    allowance = 2. if word else 0.
    tail = 14. if word and section_break else 0.

    def pack(rows, scale, flow, *, overhead=allowance, section_tail=tail):
        page_rows, pages, count = [], [], 0
        # Anchor the full-page origin even when the first row immediately spills.
        for i, (row, minimum) in enumerate(rows):
            if scale + 1e-9 < minimum:
                return None
            used = row[0].height * scale + gutter + overhead
            if len(row) > limit or used > flow.capacity:
                return None
            gap = diary_gap if i == 0 and flow.used else 0.
            if count + len(row) > limit or flow.used + gap + used > flow.capacity + 1e-6:
                pages.append(tuple(page_rows))
                page_rows, count = [], 0
                flow = flow.new_page()
                gap = 0.
            if gap:
                flow = flow.add(gap)
            page_rows.append((row, flow.used))
            flow = flow.add(used)
            count += len(row)
        pages.append(tuple(page_rows))
        if section_tail:
            flow = flow.add(section_tail)
        return flow, tuple(pages)

    def spread(rows, scale, page_count):
        """Balance the same number of pages by shifting only whole rows."""
        heights = tuple(row[0].height * scale + gutter + allowance for row, _ in rows)
        used = tuple(accumulate((0., *heights)))
        counts = tuple(accumulate((0, *(len(row) for row, _ in rows))))
        size = len(rows)
        best = {0: (0., ())}
        for page in range(page_count):
            check_cancelled(cancel)
            scores = {}
            for first, (cost, ends) in best.items():
                occupied = start.used if not page else 0.
                gap = diary_gap if occupied else 0.
                first_fits = occupied + gap + heights[first] <= start.capacity + 1e-6 if first < size else False
                for last in range(first + int(bool(page or first_fits)), size + 1):
                    fill = occupied + used[last] - used[first] + (gap if last > first else 0.)
                    if page == page_count - 1:
                        fill += tail
                    if fill > start.capacity + 1e-6 or counts[last] - counts[first] > limit:
                        break
                    if last + page_count - page - 1 > size:
                        break
                    score = cost + (1 - fill / start.capacity) ** 2
                    if last not in scores or score < scores[last][0]:
                        scores[last] = score, (*ends, last)
            best = scores
        if size not in best:
            return None
        pages = []
        fills = []
        for first, last in zip((0, *best[size][1]), best[size][1]):
            occupied = start.used if not pages else 0.
            if occupied and last > first:
                occupied += diary_gap
            pages.append(tuple((rows[i][0], occupied + used[i] - used[first]) for i in range(first, last)))
            fills.append(occupied + used[last] - used[first] + (tail if len(pages) == page_count else 0.))
        return Flow(start.capacity, fills[-1], start.closed + tuple(fills[:-1])), tuple(pages)

    def respects_word_limit(rows, scale):
        if not word:
            return True
        first = count = 0
        used = 0.
        for index, (row, _) in enumerate(rows):
            used += row[0].height * scale + gutter
            count += len(row)
            while used > start.capacity + 4 and first <= index:
                prior = rows[first][0]
                used -= prior[0].height * scale + gutter
                count -= len(prior)
                first += 1
            if count > limit:
                return False
        return True

    base = alternatives[0].rows
    original = pack(base, 1., start)
    if original is None:
        return None
    best = (*original, 1., base)
    original_area = sum(p.width * p.height for row, _ in base for p in row)
    reference = original[0].score[0]
    baseline_first = base[0][0]

    def orphan_rows(pages):
        if not diary_gap:
            return 0
        # A first singleton is a poor continuation even when Word's
        # page break is too uncertain to say where it will end up.
        rows = [row for page in pages for row, _ in page]
        first = rows[0]
        count = sum(len(row) == 1 for row in rows) if len(placements) > 1 else 0
        # If the source already isolates its first photo, repair the row
        # and leave it with the following collage where possible.
        if len(baseline_first) == 1 and len(base) > 1 and len(first) > 1:
            count += int(len(first) < 1 + len(base[1][0]))
            count += int(bool(pages[0]) and start.used > 0.)
        return count

    original_orphans = orphan_rows(original[1])

    def area(rows, scale):
        return sum(p.width * p.height for row, _ in rows for p in row) * scale ** 2

    def consider(result, rows, scale, *, split_lead=False):
        nonlocal best
        if result is None or not respects_word_limit(rows, scale):
            return
        flow, pages = result
        # A lead split is only worthwhile if the first piece stays with
        # the diary and the second piece actually moves to another page.
        if split_lead and (not start.used or len(pages[0]) != 1):
            return
        if not word and not split_lead:
            balanced = spread(rows, scale, len(pages))
            if balanced is not None:
                flow, pages = balanced
        new_area = area(rows, scale)
        orphans = orphan_rows(pages)
        score = flow.score[0], orphans, -round(new_area, 2), not bool(pages[0]), flow.score[1]
        previous = (best[0].score[0], orphan_rows(best[1]), -round(area(best[3], best[2]), 2),
                    not bool(best[1][0]), best[0].score[1])
        if score < previous and (flow.score[0] < reference or orphans < original_orphans
                                 or new_area >= original_area - .01):
            best = flow, pages, scale, rows

    def largest_fit(probe, lo, hi):
        """Find the smallest change that achieves the best conservative page count."""
        smallest = probe(lo)
        if smallest is None or smallest[0].score[0] >= reference:
            return None
        target = smallest[0].score[0]
        while lo < hi:
            mid = (lo + hi + 1) // 2
            result = probe(mid)
            if result is not None and result[0].score[0] <= target:
                lo = mid
            else:
                hi = mid - 1
        return lo

    for candidate in alternatives:
        check_cancelled(cancel)
        rows = candidate.rows
        consider(pack(rows, 1., start), rows, 1., split_lead=candidate.split_lead)
        minimum = math.ceil(max(.8, max(item[1] for item in rows)) * 1000 - 1e-8)
        maximum = 1000
        if candidate.split_lead:
            maximum = min(maximum, math.floor(1000 * (start.capacity - start.used - diary_gap
                                                       - gutter - allowance) / rows[0][0][0].height))
        if compact and minimum < 1000 and minimum <= maximum:
            scale = largest_fit(lambda size: pack(rows, size / 1000, start), minimum, maximum)
            if scale is not None:
                consider(pack(rows, scale / 1000, start), rows, scale / 1000, split_lead=candidate.split_lead)

    if word and compact and reference > 1 and best[0].score[0] < reference:
        # Try saving the same number of pages by resizing just one original
        # row. Bound the work on unusually long, unassigned photo sections.
        indices = sorted(range(len(base)), key=lambda i: -base[i][0][0].height)[:24]
        for i in indices:
            check_cancelled(cancel)

            def resized(size):
                row, _ = base[i]
                resized_row = tuple(replace(p, width=p.width * size / 1000, height=p.height * size / 1000) for p in row)
                return base[:i] + ((resized_row, 1.),) + base[i+1:]

            scale = largest_fit(lambda size: pack(resized(size), 1., start), 800, 999)
            if scale is not None:
                rows = resized(scale)
                consider(pack(rows, 1., start), rows, 1.)

    flow, pages, scale, rows = best
    word_breaks = word and not respects_word_limit(rows, scale)
    if word and sum(bool(page) for page in pages) > 1:
        # Never force the first photo onto a fresh page. For the later pages,
        # balance only when the optimistic and conservative estimates place
        # exactly the same rows on that first page.
        early = pack(rows, scale, optimistic or start, overhead=0., section_tail=10. if tail else 0.)
        if early is not None and len(early[1][0]) == len(pages[0]) and flow.score[0] == len(pages):
            balanced = spread(rows, scale, len(pages))
            if (balanced is not None and len(balanced[1][0]) == len(pages[0])
                    and balanced[0].score[1] + .005 < flow.score[1]):
                flow, pages = balanced
                word_breaks = True
    positioned = []
    for page in pages:
        output = []
        for row, y in page:
            x = left + (width - sum(p.width * scale for p in row) - gutter * (len(row) - 1)) / 2
            for p in row:
                output.append(replace(p, x=x, y=top + y + gutter / 2, width=p.width * scale, height=p.height * scale))
                x += p.width * scale + gutter
        positioned.append(tuple(output))
    joined = bool(diary_gap and len(baseline_first) == 1 and len(rows[0][0]) > 1 and not pages[0] and start.used)
    return PhotoFlow(tuple(positioned), scale, flow, word_breaks, orphan_rows(pages), joined)
