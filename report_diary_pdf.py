"""Paginate diary text and pictures in the existing Adventure PDF layout."""

# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import replace
from io import BytesIO
import re

from gpx_pdf_layout import PAGE_SIDE, PAGE_VERTICAL
from gpx_pdf_summary import check_cancelled
from plot_rendering import new_figure
from report_diary import DIARY_IMAGE_TEXT_GAP, DIARY_TEXT_FONT, DIARY_TEXT_SIZE, DiaryParagraph, DiaryRun
from report_diary_word import diary_package


def draw_diary_text(context, text):
    """Write native PDF text; drawing a foreign PDF page can outline its fonts."""
    from AppKit import (
        NSColor, NSFontAttributeName, NSForegroundColorAttributeName, NSGraphicsContext,
        NSUnderlineStyleAttributeName,
    )
    from Foundation import NSAttributedString, NSMutableAttributedString, NSMakePoint

    fonts = {}
    NSGraphicsContext.saveGraphicsState()
    try:
        NSGraphicsContext.setCurrentContext_(NSGraphicsContext.graphicsContextWithCGContext_flipped_(context, False))
        for x, y, size, color, body, parts in text:
            line = NSMutableAttributedString.alloc().init()
            rgb = tuple(int(color[i:i+2], 16) / 255 for i in (1, 3, 5))
            foreground = NSColor.colorWithSRGBRed_green_blue_alpha_(*rgb, 1.0)
            for value, (bold, italic, underline) in parts:
                key = size, body, bold, italic
                if key not in fonts:
                    fonts[key] = _font(*key)
                attributes = {NSFontAttributeName: fonts[key], NSForegroundColorAttributeName: foreground}
                if underline:
                    attributes[NSUnderlineStyleAttributeName] = 1
                line.appendAttributedString_(NSAttributedString.alloc().initWithString_attributes_(value, attributes))
            line.drawAtPoint_(NSMakePoint(x, y - size - 2))
    finally:
        NSGraphicsContext.restoreGraphicsState()


def _fallback_font_name(bold, italic):
    if bold:
        return "Helvetica-BoldOblique" if italic else "Helvetica-Bold"
    return "Helvetica-Oblique" if italic else "Helvetica"


def _font(size, body, bold, italic):
    from AppKit import NSBoldFontMask, NSFont, NSFontManager, NSItalicFontMask

    if body:
        traits = (NSBoldFontMask if bold else 0) | (NSItalicFontMask if italic else 0)
        font = NSFontManager.sharedFontManager().fontWithFamily_traits_weight_size_(
            DIARY_TEXT_FONT, traits, 9 if bold else 5, size)
        if font is not None and str(font.familyName()).casefold() == DIARY_TEXT_FONT.casefold():
            return font
    return NSFont.fontWithName_size_(_fallback_font_name(bold, italic), size) or NSFont.systemFontOfSize_(size)


def diary_pdf_pages(diary, sections, width, height, dpi, cancel, warnings, *, chapter_title="",
                    original_chapter_heading=False, enlarge_pictures=False, balance=False,
                    plan_photos=None, photo_rank=None, suppress_first_heading=False):
    from AppKit import NSFontAttributeName
    from Foundation import NSAttributedString
    from PIL import Image
    from report_diary_images import (DIARY_LINE, balanced_diary_layout, expand_diary_layout, prepare_diary_gallery,
                                     single_diary_picture, standard_diary_layout)
    from report_page_flow import Flow, diary_flow

    left, top = PAGE_SIDE, height - PAGE_VERTICAL
    bottom = PAGE_VERTICAL
    usable = width - 2 * left
    figure = new_figure(figsize=(width / 72, height / 72))
    text = []
    fonts = {}
    y = top
    closed = []

    def page(photos=()):
        nonlocal figure, y, text
        old = figure, tuple(text)
        closed.append(top - y)
        figure, y, text = new_figure(figsize=(width / 72, height / 72)), top, []
        return (*old, photos) if plan_photos is not None else old

    def line(parts, size, gap, color, body, centered, *, before=0.):
        nonlocal y
        if y - gap - before < bottom and y < top:
            yield page()
        if y < top:
            y -= before
        merged = []
        for value, style, _ in parts:
            if merged and merged[-1][1] == style:
                merged[-1] = merged[-1][0] + value, style
            else:
                merged.append((value, style))
        if merged:
            x = left
            if centered:
                line_width = sum(measure(value, size, style, body) for value, style in merged)
                x += max(0, usable - line_width) / 2
            text.append((x, y, size, color, body, tuple(merged)))
        y -= gap

    def measure(value, size, style, body):
        bold, italic, _ = style
        key = size, body, bold, italic
        if key not in fonts:
            fonts[key] = _font(*key)
        token = NSAttributedString.alloc().initWithString_attributes_(value, {NSFontAttributeName: fonts[key]})
        return token.size().width

    def wrapped(runs, size, body):
        parts, cursor = [], 0
        for run in runs:
            style = run.bold, run.italic, run.underline
            for value in re.findall(r"\n|[^\S\n]+|\S+", run.text):
                if value == "\n":
                    yield parts
                    parts, cursor = [], 0
                    continue
                if value.isspace():
                    if not parts:
                        continue
                    value = " "
                length = measure(value, size, style, body)
                if cursor + length > usable and parts:
                    yield parts
                    parts, cursor = [], 0
                    if value.isspace():
                        continue
                while length > usable and len(value) > 1:
                    cut = max(1, min(len(value) - 1, int(len(value)*usable/length)))
                    prefix = value[:cut]
                    while cut > 1 and measure(prefix, size, style, body) > usable:
                        cut -= 1
                        prefix = value[:cut]
                    length = measure(prefix, size, style, body)
                    yield ((prefix, style, length),)
                    value = value[cut:]
                    length = measure(value, size, style, body)
                parts.append((value, style, length))
                cursor += length
        if parts:
            yield parts

    def paragraph(runs, size=DIARY_TEXT_SIZE, *, color="#222222", body=True, centered=False,
                  before=0., measured=None):
        nonlocal y
        lines = tuple(wrapped(runs, size, body)) if measured is None else measured
        for i, parts in enumerate(lines):
            yield from line(parts, size, size + 3 + (3 if i == len(lines) - 1 else 0),
                            color, body, centered, before=before if i == 0 else 0.)

    def body_runs(blocks):
        for block in blocks:
            if isinstance(block, DiaryParagraph):
                yield ((DiaryRun(block.bullet + "  "),) if block.bullet else ()) + block.runs
            else:
                for row in block.rows:
                    runs = []
                    for cell in row:
                        if runs:
                            runs.append(DiaryRun("  |  "))
                        for item in cell:
                            runs.extend(replace(run, text=run.text.replace("\n", " ")) for run in item.runs)
                    yield tuple(runs)

    def fit(layout, heading_lines, heading_size, keep_height, paragraphs, start):
        """Use exactly the same line and gallery break rules as the drawing pass."""
        pages, remaining = 1, start - bottom
        initial = top - bottom

        def reserve(amount):
            nonlocal pages, remaining
            if remaining < amount:
                pages += 1
                remaining = initial
            remaining -= amount

        def reserve_rows(gallery, leading_gap):
            nonlocal pages, remaining
            for i in range(len(gallery.rows)):
                gap = gallery.row_gap if i else leading_gap
                if remaining < gallery.height + gap:
                    if remaining < initial:
                        pages += 1
                        remaining = initial
                    gap = 0
                remaining -= gallery.height + gap

        first_row = layout.above.height if layout.above.rows else keep_height
        if remaining < 3 + heading_lines * (heading_size + 3) + first_row and remaining < initial:
            pages += 1
            remaining = initial
        for _ in range(heading_lines):
            reserve(heading_size + 3)
        if heading_lines:
            remaining -= 3
        reserve_rows(layout.above, 0)
        if layout.above.rows and paragraphs:
            remaining -= DIARY_IMAGE_TEXT_GAP
        for lines in paragraphs:
            for _ in range(lines):
                reserve(DIARY_TEXT_SIZE + 3)
            if lines:
                remaining -= 3
        reserve_rows(layout.below, DIARY_IMAGE_TEXT_GAP if paragraphs else 0)
        return pages, max(0., remaining)

    def draw_gallery(gallery, *, leading_gap=0):
        nonlocal y
        for i, row in enumerate(gallery.rows):
            check_cancelled(cancel)
            gap = gallery.row_gap if i else leading_gap
            if y == top:
                gap = 0
            elif y - gap - gallery.height < bottom:
                yield page()
                gap = 0
            y -= gap
            for item, x, photo_width in gallery.positions(row):
                with Image.open(BytesIO(item.data)) as image:
                    image.thumbnail((max(1, int(photo_width*dpi/72)), max(1, int(gallery.height*dpi/72))))
                    ax = figure.add_axes(((left+x)/width, (y-gallery.height)/height, photo_width/width, gallery.height/height))
                    ax.imshow(image.convert("RGBA" if "A" in image.getbands() else "RGB"), aspect="auto")
                    ax.set_axis_off()
            y -= gallery.height

    with diary_package(diary) as source:
        if chapter_title:
            yield from paragraph((DiaryRun(chapter_title, bold=True),), 15, color="#173b5e", body=False)
        for i, section in enumerate(sections):
            check_cancelled(cancel)
            gallery, blocks = prepare_diary_gallery(section, source, usable, height, top - bottom, cancel, warnings)
            title = "" if i == 0 and suppress_first_heading else section.display_title
            heading = (DiaryRun(title, bold=True),) if title else ()
            heading_size = 15 if i == 0 and original_chapter_heading else 12
            heading_parts = tuple(wrapped(heading, heading_size, False))
            heading_lines = len(heading_parts)
            paragraphs = tuple(lines for runs in body_runs(blocks) if (lines := tuple(wrapped(runs, DIARY_TEXT_SIZE, True))))
            line_sizes = tuple(DIARY_LINE + (3 if j == len(lines) - 1 else 0) for lines in paragraphs for j in range(len(lines)))
            heading_height = (3 + (heading_size + 3) * heading_lines) if heading_lines else 0
            layout = standard_diary_layout(gallery)
            gap = DIARY_IMAGE_TEXT_GAP
            # Earlier sections can share the same page; changing only the
            # final one cannot displace later diary text onto a new page.
            if balance:
                state = Flow(top - bottom, top - y, tuple(closed))

                def evaluate(candidate, spacing):
                    return diary_flow(state, candidate, heading_height, line_sizes, spacing)

                rank = photo_rank if plan_photos is not None and i == len(sections) - 1 else None
                if line_sizes and len(gallery.rows) == 1 and len(gallery.rows[0]) == 1 and not section.is_preface:
                    layout, gap, _ = single_diary_picture(
                        gallery, top - bottom, heading_height, line_sizes, evaluate, cancel, photo_rank=rank)
                else:
                    layout, gap, _ = balanced_diary_layout(
                        gallery, top - bottom, heading_height, line_sizes, evaluate, cancel,
                        grow=plan_photos is None and not section.is_preface, rank=rank)
            elif enlarge_pictures and i == len(sections) - 1 and gallery.rows and not section.is_preface:
                line_counts = tuple(map(len, paragraphs))
                def evaluate(candidate):
                    room = top - bottom
                    if candidate != layout and (
                        3 + heading_lines * (heading_size + 3) + candidate.above.height > room or
                        candidate.below.height > room
                    ):
                        return float("inf"), 0.
                    return fit(candidate, heading_lines, heading_size, 15, line_counts, y)

                layout = expand_diary_layout(gallery, top - bottom, evaluate, cancel)
            first = layout.above.height if layout.above.rows else sum(line_sizes[:2])
            if heading_parts and y < top and y - heading_height - first < bottom:
                yield page()
            yield from paragraph(heading, heading_size, color="#173b5e", body=False, centered=True, measured=heading_parts)
            yield from draw_gallery(layout.above)
            for j, lines in enumerate(paragraphs):
                check_cancelled(cancel)
                yield from paragraph((), before=gap if not j and layout.above.rows else 0., measured=lines)
            yield from draw_gallery(layout.below, leading_gap=gap if paragraphs else 0)
    if plan_photos is not None:
        flow = plan_photos(Flow(top - bottom, top - y, tuple(closed)))
        for photos in flow.pages:
            if y < top or photos:
                yield page(photos)
    elif y < top:
        yield page()
    figure.clear()
