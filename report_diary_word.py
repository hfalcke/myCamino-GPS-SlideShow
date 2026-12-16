"""Editable diary sections and streaming inserts into existing Word packages."""

# SPDX-License-Identifier: GPL-3.0-or-later

from contextlib import contextmanager
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import date
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import re
from typing import NamedTuple
from zipfile import ZIP_DEFLATED, ZipFile

from gpx_pdf_summary import atomic_report_output, check_cancelled
from report_diary import (
    A, CT, PKG, R, WP, DiaryParagraph, DiaryTarget, date_label, entry, full_date, is_heading,
    clean_stage_heading, dated_photo_chapter_title, normalized, para_text, same_route, source_signature,
    style_map, tag, val, w, xml,
    DIARY_IMAGE_TEXT_GAP, DIARY_PREFACE_BOOKMARK, DIARY_TEXT_FONT, DIARY_TEXT_SIZE, DIARY_TEXT_STYLE,
)
from report_word_headings import (
    LINE as HEADING_LINE, add_word_heading, balanced_heading, configure_heading_styles, word_abadi_font,
)


@contextmanager
def diary_package(diary):
    if source_signature(diary.path) != diary.signature:
        raise ValueError("The diary changed after review. Review it again.")
    with ZipFile(diary.path) as archive:
        yield archive


def _bookmark(paragraph, name):
    from docx.oxml import OxmlElement
    part = paragraph.part
    ident = getattr(part, "_mycamino_next_bookmark", None)
    if ident is None:
        root = paragraph._p.getroottree().getroot()
        ident = 1 + max((int(val(b, "id")) for b in root.iter(w("bookmarkStart"))
                         if (val(b, "id") or "").isdecimal()), default=-1)
    part._mycamino_next_bookmark = ident + 1
    start, end = OxmlElement("w:bookmarkStart"), OxmlElement("w:bookmarkEnd")
    start.set(w("id"), str(ident))
    start.set(w("name"), name)
    end.set(w("id"), str(ident))
    paragraph._p.append(start)
    paragraph._p.append(end)


def mark_chapter(paragraph, key, track_id=None):
    if key and key[0] == "date" and key[1]:
        _bookmark(paragraph, "MCDate_" + key[1].strftime("%Y%m%d"))
    elif track_id:
        _bookmark(paragraph, f"MCTrack_{track_id}")


def mark_track_page(paragraph, track):
    mark_chapter(paragraph, ("track", track.nr), track.nr)
    if when := track.metrics.get("time") or track.metrics.get("start_time"):
        _bookmark(paragraph, f"MCTrackDate_{track.nr}_{when.astimezone():%Y%m%d}")


def mark_insertion(paragraph, key, track_id=None, *, after=False):
    prefix = "MCInsertAfter" if after else "MCInsert"
    if key and key[0] == "date" and key[1]:
        _bookmark(paragraph, prefix + "Date_" + key[1].strftime("%Y%m%d"))
    elif track_id:
        _bookmark(paragraph, f"{prefix}Track_{track_id}")


def _date_title_digest(title):
    return sha256(" ".join(title.split()).encode()).hexdigest()[:16]


def mark_date_title_owner(paragraph, uid):
    _bookmark(paragraph, "MCDateTitle_" + uid)
    _bookmark(paragraph, "MCDateText_" + _date_title_digest(para_text(paragraph._p)))


def _diary_text_style(styles):
    from docx.enum.style import WD_STYLE_TYPE

    if DIARY_TEXT_STYLE not in styles:
        styles.add_style(DIARY_TEXT_STYLE, WD_STYLE_TYPE.PARAGRAPH)
    style = styles[DIARY_TEXT_STYLE]
    _format_diary_style(style.element)
    return style


def _format_diary_style(node):
    from lxml import etree

    def child(parent, name, before=()):
        element = parent.find(w(name))
        if element is None:
            element = etree.Element(w(name))
            tags = {w(tag) for tag in before}
            following = next((node for node in parent if node.tag in tags), None)
            if following is None:
                parent.append(element)
            else:
                following.addprevious(element)
        return element

    props = child(node, "pPr", ("rPr", "tblPr", "trPr", "tcPr"))
    spacing = child(props, "spacing", ("ind", "contextualSpacing", "jc", "outlineLvl"))
    spacing.set(w("after"), "80")
    child(props, "jc", ("textDirection", "textAlignment", "outlineLvl", "rPr")).set(w("val"), "both")
    font = child(node, "rPr", ("tblPr", "trPr", "tcPr"))
    names = child(font, "rFonts", ("b", "bCs", "i", "color", "sz", "szCs", "lang"))
    for key in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        names.attrib.pop(w(key), None)
    for key in ("ascii", "hAnsi", "eastAsia", "cs"):
        names.set(w(key), DIARY_TEXT_FONT)
    child(font, "sz", ("szCs", "highlight", "u", "lang")).set(w("val"), str(DIARY_TEXT_SIZE * 2))
    child(font, "szCs", ("highlight", "u", "lang")).set(w("val"), str(DIARY_TEXT_SIZE * 2))


def _fill_paragraph(p, source, style):
    p.style = style
    if source.bullet:
        p.add_run(source.bullet + "  ")
    for item in source.runs:
        run = p.add_run(item.text)
        run.bold, run.italic, run.underline = item.bold, item.italic, item.underline


def _append_gallery(document, gallery, marker, cancel, *, leading_gap=0):
    from docx.shared import Pt
    from report_word_rows import append_picture_row, picture_row_widths

    for index, row in enumerate(gallery.rows):
        check_cancelled(cancel)
        spacing = gallery.row_gap if index else leading_gap
        if spacing:
            gap = document.add_paragraph()
            gap.paragraph_format.space_before = gap.paragraph_format.space_after = Pt(0)
            gap.paragraph_format.line_spacing = Pt(spacing)
            gap.paragraph_format.keep_with_next = True
        placed = tuple(gallery.positions(row))
        paragraphs = append_picture_row(document, picture_row_widths(
            ((x, width) for _, x, width in placed), gallery.width))
        for i, (item, _, width) in enumerate(placed):
            p = paragraphs[i * 2 + 1]
            run = p.add_run()
            run.font.size = Pt(1)
            picture = run.add_picture(BytesIO(item.data), width=Pt(width), height=Pt(gallery.height))
            if item.alt:
                picture._inline.docPr.set("descr", item.alt)
        marker = paragraphs[-1]
    return marker


def separate_word_photos(document, gap):
    """Keep the separation on the diary side of an automatic page break."""
    from docx.shared import Pt

    last = document.element.body[-2]
    if last.tag == w("p"):
        from docx.text.paragraph import Paragraph

        paragraph = Paragraph(last, document._body)
        paragraph.paragraph_format.space_after = Pt(gap + 4)
    else:
        # Word suppresses space-before at a natural page break. Keep the
        # carrier with the following table, since this gallery has no
        # paragraph-level space-after.
        spacer = document.add_paragraph()
        spacer.paragraph_format.keep_with_next = True
        spacer.paragraph_format.line_spacing = Pt(1)
        spacer.paragraph_format.space_before = Pt(gap - 1)
        spacer.paragraph_format.space_after = Pt(0)


_FIT_DIARY_LINE = 14.4
_DIARY_FONT_ALTERNATE = "Times New Roman"
_FIT_DIARY_PICTURE_ROW_PAD = 2.


def _word_diary_font_alias(document):
    """Keep the requested font while naming a measured fallback for Word."""
    from docx.opc.constants import RELATIONSHIP_TYPE
    from lxml import etree

    part = document.part.part_related_by(RELATIONSHIP_TYPE.FONT_TABLE)
    fonts = xml(part.blob)
    node = next((font for font in fonts if val(font, "name") == DIARY_TEXT_FONT), None)
    if node is None:
        node = etree.SubElement(fonts, w("font"), {w("name"): DIARY_TEXT_FONT})
    if node.find(w("altName")) is None:
        node.insert(0, etree.Element(w("altName"), {w("val"): _DIARY_FONT_ALTERNATE}))
        part._blob = etree.tostring(fonts, encoding="UTF-8", xml_declaration=True, standalone=True)


def _word_diary_metrics(width, blocks, heading, chapter_title, cancel, *, fitted_picture=False, heading_level=2):
    """Estimate editable text one line at a time, before adding gallery rows."""
    from AppKit import (NSBoldFontMask, NSFont, NSFontAttributeName, NSFontManager, NSItalicFontMask,
                        NSStringDrawingUsesFontLeading, NSStringDrawingUsesLineFragmentOrigin)
    from Foundation import NSAttributedString, NSMutableAttributedString

    fonts = {}
    has_abadi = word_abadi_font(DIARY_TEXT_SIZE) is not None

    def font_for(size, bold, italic):
        key = size, bold, italic
        if key not in fonts:
            font = word_abadi_font(size, bold, italic)
            if font is None:
                traits = (NSBoldFontMask if bold else 0) | (NSItalicFontMask if italic else 0)
                font = (NSFontManager.sharedFontManager().fontWithFamily_traits_weight_size_(
                    _DIARY_FONT_ALTERNATE, traits, 9 if bold else 5, size) or NSFont.systemFontOfSize_(size))
            fonts[key] = font
        return fonts[key]

    def text_height(chunks, size):
        paragraph = NSMutableAttributedString.alloc().init()
        for value, bold, italic in chunks:
            paragraph.appendAttributedString_(NSAttributedString.alloc().initWithString_attributes_(
                value, {NSFontAttributeName: font_for(size, bold, italic)}))
        flags = NSStringDrawingUsesLineFragmentOrigin | NSStringDrawingUsesFontLeading
        wrap_width = width - 2 if fitted_picture and has_abadi else width * .96
        bounds = paragraph.boundingRectWithSize_options_(
            (wrap_width, 1_000_000), flags)
        if fitted_picture:
            # Use the same line pitch that will be written into the DOCX.
            sample = NSAttributedString.alloc().initWithString_attributes_(
                "Ag", {NSFontAttributeName: font_for(size, False, False)})
            pitch = sample.boundingRectWithSize_options_((wrap_width, 1_000_000), flags).size.height
            if pitch > 0:
                return _FIT_DIARY_LINE * max(1, round(bounds.size.height / pitch))
        # Leave room for font substitution and Word's editable line spacing.
        return max(size, bounds.size.height) * 1.10

    heading_height = 0.
    lines = []
    for title, level in ((chapter_title, 1), (heading, heading_level)):
        if title:
            heading_height += HEADING_LINE * len(balanced_heading(title, width, level=level)) + (5 if fitted_picture else 6)
    for block in blocks:
        check_cancelled(cancel)
        if not (block.runs or block.bullet):
            continue
        chunks = [(block.bullet + "  ", False, False)] if block.bullet else []
        chunks.extend((run.text, run.bold, run.italic) for run in block.runs)
        height = text_height(chunks, DIARY_TEXT_SIZE)
        count = max(1, round(height / (_FIT_DIARY_LINE if fitted_picture else 14.)))
        lines.extend([height / count] * (count - 1))
        lines.append(height / count + (4 if fitted_picture else 6))
    return heading_height, tuple(lines)


def _word_diary_layout(gallery, blocks, heading, chapter_title, available, cancel, *, heading_level=2):
    """Use surplus space only if the entire section can safely fit on one Word page."""
    from report_diary_images import expand_diary_layout, standard_diary_layout

    standard = standard_diary_layout(gallery)
    if not gallery.rows or any(not isinstance(block, DiaryParagraph) for block in blocks):
        return standard
    heading_height, lines = _word_diary_metrics(
        gallery.width, blocks, heading, chapter_title, cancel, heading_level=heading_level)
    reserve = 32 + heading_height + sum(lines)

    def fit(layout):
        occupied = reserve + _gallery_flow_height(layout, blocks)
        return (1, available - occupied) if occupied <= available else (2, 0.)

    # The estimate already includes safety space, so try filling more of the
    # measured remainder before deciding the lower pictures can stay small.
    return expand_diary_layout(gallery, available, fit, cancel, spare_fraction=.05) if fit(standard)[0] == 1 else standard


def _gallery_flow_height(layout, blocks):
    from report_diary_images import expanded_picture_rows

    return sum(expanded_picture_rows(part) + 4 * len(part.rows) + (DIARY_IMAGE_TEXT_GAP if blocks else 0)
               for part in (layout.above, layout.below) if part.rows)


def append_diary(document, layout, diary, sections, cancel, warnings, *, chapter_date=None,
                 enlarge_pictures=False, chapter_title="", measure_flow=None, merge_styles=False,
                 balance=False, photo_rank=None, suppress_first_heading=False):
    """Translate source page anchors to inline images in the new text flow."""
    from docx.shared import Pt
    from report_diary_images import (DIARY_LINE, balanced_diary_layout, prepare_diary_gallery,
                                     single_diary_picture, standard_diary_layout)
    from report_page_flow import Flow, diary_flow, word_diary_bounds

    width = max(80, (layout.page_width - layout.left_margin - layout.right_margin) / 12700)
    height = layout.page_height / 12700
    available = (layout.page_height - layout.top_margin - layout.bottom_margin) / 12700
    configure_heading_styles(document.styles)
    style = _diary_text_style(document.styles)
    first = None
    state = Flow(available - 4)
    reliable = measure_flow is not None
    with diary_package(diary) as archive:
        for section in sections:
            check_cancelled(cancel)
            gallery, blocks = prepare_diary_gallery(section, archive, width, height, available, cancel, warnings)
            own_chapter = first is None and chapter_date is not None
            title = "" if first is None and suppress_first_heading else section.display_title
            heading_level = 1 if own_chapter else 2
            pictures = standard_diary_layout(gallery)
            spacing = DIARY_LINE if balance else DIARY_IMAGE_TEXT_GAP
            plain_text = all(isinstance(block, DiaryParagraph) for block in blocks)
            fitted_picture = (balance and plain_text and bool(blocks) and not section.is_preface
                              and len(gallery.rows) == 1 and len(gallery.rows[0]) == 1)
            if balance and plain_text:
                heading_height, lines = _word_diary_metrics(
                    width, blocks, title, chapter_title if first is None else "", cancel,
                    fitted_picture=fitted_picture, heading_level=heading_level)
                heading_height += 10 if own_chapter else 0

                def evaluate(candidate, gap):
                    overhead = _FIT_DIARY_PICTURE_ROW_PAD if fitted_picture else 4.
                    return diary_flow(state, candidate, heading_height, lines, gap, row_overhead=overhead)

                rank = photo_rank if reliable and section is sections[-1] else None
                if fitted_picture and lines:
                    _word_diary_font_alias(document)
                    reserve = DIARY_LINE if word_abadi_font(DIARY_TEXT_SIZE) is not None else 2 * DIARY_LINE
                    pictures, spacing, state = single_diary_picture(
                        gallery, state.capacity, heading_height, lines, evaluate, cancel, photo_rank=rank,
                        maximum_used=available - reserve)
                else:
                    pictures, spacing, state = balanced_diary_layout(
                        gallery, state.capacity, heading_height, lines, evaluate, cancel,
                        grow=photo_rank is None and not section.is_preface, rank=rank)
            elif balance:
                # Word can resize or split editable tables; keep natural flow.
                reliable = False
            elif enlarge_pictures and len(sections) == 1 and not section.is_preface:
                pictures = _word_diary_layout(gallery, blocks, title, chapter_title, available, cancel,
                                              heading_level=heading_level)
            if not title:
                heading = document.add_paragraph()
                heading.paragraph_format.line_spacing = Pt(1)
                heading.paragraph_format.space_after = Pt(0)
            else:
                heading = add_word_heading(document, layout, title, level=heading_level,
                                           direct=merge_styles)
                if own_chapter:
                    mark_chapter(heading, ("date", chapter_date))
            heading.paragraph_format.keep_with_next = True
            if first is None:
                first = heading
            _bookmark(heading, "MCDiaryStart_" + section.uid)
            if section.is_preface:
                _bookmark(heading, DIARY_PREFACE_BOOKMARK + section.uid)
            last = _append_gallery(document, pictures.above, heading, cancel)
            gap = spacing if pictures.above.rows else 0
            for block in blocks:
                check_cancelled(cancel)
                if isinstance(block, DiaryParagraph):
                    if not (block.runs or block.bullet):
                        continue
                    last = document.add_paragraph()
                    _fill_paragraph(last, block, style)
                    if fitted_picture:
                        last.paragraph_format.line_spacing = Pt(_FIT_DIARY_LINE)
                    if gap:
                        last.paragraph_format.space_before = Pt(gap)
                        gap = 0
                elif block.rows and (columns := max(map(len, block.rows))):
                    if gap:
                        spacer = document.add_paragraph()
                        spacer.paragraph_format.space_before = spacer.paragraph_format.space_after = Pt(0)
                        spacer.paragraph_format.line_spacing = Pt(gap)
                        spacer.paragraph_format.keep_with_next = True
                        gap = 0
                    table = document.add_table(rows=len(block.rows), cols=columns)
                    for row, values in zip(table.rows, block.rows):
                        for cell, paragraphs in zip(row.cells, values):
                            for i, p in enumerate(paragraphs):
                                _fill_paragraph(cell.add_paragraph() if i else cell.paragraphs[0], p, style)
                    last = table.cell(len(block.rows) - 1, columns - 1).paragraphs[-1]
            trailing_gap = spacing if blocks else 0
            if balance and pictures.below.rows and trailing_gap and last._p.getparent() is document.element.body:
                # Put the separation after the text so a row that Word pushes
                # to the next page doesn't carry a blank paragraph with it.
                last.paragraph_format.space_after = Pt(4 + trailing_gap)
                trailing_gap = 0
            last = _append_gallery(document, pictures.below, last, cancel, leading_gap=trailing_gap)
            _bookmark(last, "MCDiaryEnd_" + section.uid)
    if first is not None:
        first.paragraph_format.space_before = Pt(0)
    if reliable and (bounds := word_diary_bounds(state, available)) is not None:
        measure_flow(bounds)
    return first


def _bookmarks(node):
    return tuple(val(n, "name") or "" for n in node.iter(w("bookmarkStart")))


def _day(text):
    # Export titles use slash dates only in English (US order).
    if match := re.search(r"(?<!\d)(\d{1,2})/(\d{1,2})/(\d{4})(?!\d)", text):
        try:
            return date(int(match[3]), int(match[1]), int(match[2]))
        except ValueError:
            return None
    return full_date(text)


def _title_parts(text):
    number = re.match(r"^(?:(?:Etappe|Stage|Track|Strecke)\s*#?\s*|#)(\d+[a-z]*)\s*[:.]?\s*", text, re.I)
    title = text[number.end():] if number else text
    route = re.sub(r"\s*\(\s*\d{1,4}[./-]\d{1,2}[./-].*$", "", title).strip()
    # Some earlier exports put the date on a second line without parentheses.
    route = re.sub(r"\s+\d{1,4}[./-]\d{1,2}[./-]\d{1,4}.*$", "", route).strip()
    return number[1].casefold() if number else "", route, _day(text)


@dataclass(frozen=True)
class ExistingChapter:
    index: int
    end: int
    insertion: int | None
    title: str
    number: str
    track_id: int | None
    route: str
    day: object
    boundary: int
    date_chapter: bool = False
    photo_date_heading: bool = False
    date_title_owner: str | None = None
    managed_date_title: bool = False
    first_diary: str | None = None

    @property
    def key(self):
        return "existing", self.index


@dataclass(frozen=True)
class ExistingReport:
    path: Path
    signature: tuple
    chapters: tuple
    appendix: int
    imported: frozenset
    import_positions: tuple = ()
    import_titles: tuple = ()
    preface_position: int | None = None


def read_existing_report(path, cancel=None):
    path = Path(path)
    signature = source_signature(path)
    with ZipFile(path) as source:
        styles = style_map(source)
        document = entry(source, "word/document.xml")
        body = document.find(w("body")) if document is not None else None
        if body is None:
            raise ValueError("No readable Word report body was found.")
        nodes = list(body)
        front_end = next((i + 1 for i, node in enumerate(nodes)
                          if "MCPrefaceBoundary" in _bookmarks(node)), 0)
        table_rows = []
        heads = []
        for i, node in enumerate(nodes):
            check_cancelled(cancel)
            if i < front_end:
                continue
            if node.tag == w("p"):
                bookmarks = _bookmarks(node)
                track = next((int(m[1]) for name in bookmarks if (m := re.fullmatch(r"MCTrack_(\d+)", name))), None)
                if track is not None or is_heading(node, styles):
                    heads.append((i, para_text(node), track, bookmarks))
            if node.tag == w("tbl"):
                rows = [[para_text(c) for c in r.findall(w("tc"))] for r in node.findall(w("tr"))]
                if rows and "name" in [normalized(s) for s in rows[0]]:
                    columns = [normalized(s) for s in rows[0]]
                    ni = columns.index("name")
                    di = next((j for j, s in enumerate(columns) if s in {"date", "datum"}), None)
                    if di is not None:
                        table_rows.extend((row[ni], _day(row[di])) for row in rows[1:] if len(row) > max(ni, di))
        appendix = len(nodes) - int(bool(nodes) and nodes[-1].tag == w("sectPr"))
        skip = {"streckentabelle", "streckenubersicht", "track table", "track summary", "overview map",
                "ubersichtskarte", "ubersicht", "quellen und lizenzen", "sources and licences"}
        chapters = []
        for ix, (index, title, track, bookmarks) in enumerate(heads):
            if track is None and (not title or any(
                    normalized(title) == s or normalized(title).startswith(s + " ") for s in skip)):
                if normalized(title) in {"quellen und lizenzen", "sources and licences"}:
                    appendix = index
                    if index and nodes[index - 1].find(f"{w('pPr')}/{w('sectPr')}") is not None:
                        appendix -= 1
                continue
            end = heads[ix + 1][0] if ix + 1 < len(heads) else appendix
            if end > index and nodes[end - 1].find(f"{w('pPr')}/{w('sectPr')}") is not None:
                end -= 1
            number, route, day = _title_parts(title)
            date_mark = next((m[1] for name in bookmarks if (m := re.fullmatch(r"MCDate_(\d{8})", name))), None)
            if date_mark:
                try:
                    day = date.fromisoformat(date_mark)
                except ValueError:
                    date_mark = None
            if (saved_day := next((m[1] for name in bookmarks
                                   if (m := re.fullmatch(rf"MCTrackDate_{track}_(\d{{8}})", name))), None)):
                try:
                    day = date.fromisoformat(saved_day)
                except ValueError:
                    pass
            if day is None:
                dates = {d for n, d in table_rows if d and same_route(n, route)}
                if len(dates) == 1:
                    day = next(iter(dates))
            mark = next((j + int(n.startswith("MCInsertAfter"))
                         for j in range(index, end) for n in _bookmarks(nodes[j]) if n.startswith("MCInsert")), None)
            photos = next((j for j in range(index, end)
                           if any(a.get("behindDoc") in {"0", None} and
                                  next(a.iter(tag(A, "blip")), None) is not None and
                                  (a.find(tag(WP, "positionH")) is not None and
                                   a.find(tag(WP, "positionH")).get("relativeFrom") == "page")
                                  for a in nodes[j].iter(tag(WP, "anchor")))), None)
            dated_photos = next((j for j in range(index + 1, end) if day is not None
                                 and f"MCInsertDate_{day:%Y%m%d}" in _bookmarks(nodes[j])
                                 and next(nodes[j].iter(tag(A, "blip")), None) is not None), None)
            legacy_photo_mark = photos is not None and any(
                item.get("descr") and (item.get("id") or "").isdecimal() and int(item.get("id")) >= 900_000_000
                for item in nodes[photos].iter(tag(WP, "docPr")))
            bare_photo_title = bool(re.fullmatch(r"[\d./-]+", title) and _day(title) == day)
            own_title = next((name.removeprefix("MCDateTitle_") for name in bookmarks
                              if name.startswith("MCDateTitle_")), None)
            simple_heading = all(
                node.tag in {w("pPr"), w("bookmarkStart"), w("bookmarkEnd")}
                or node.tag == w("r") and all(child.tag in {w("rPr"), w("t"), w("br"), w("tab")}
                                               for child in node)
                for node in nodes[index])
            photo_date_heading = bool(day and track is None and simple_heading
                                      and (dated_photos is not None or legacy_photo_mark)
                                      and (bare_photo_title and not number or date_mark and own_title))
            has_inline = any(next(nodes[j].iter(tag(WP, "inline")), None) is not None for j in range(index, end))
            has_anchor = any(next(nodes[j].iter(tag(WP, "anchor")), None) is not None for j in range(index, end))
            has_tables = any(n.tag == w("tbl") for n in nodes[index + 1:end])
            existing_diary = next((j for j in range(index + 1, end)
                                   if any(name.startswith("MCDiaryStart_") for name in _bookmarks(nodes[j]))), None)
            first_diary = (next(name.removeprefix("MCDiaryStart_") for name in _bookmarks(nodes[existing_diary])
                                if name.startswith("MCDiaryStart_")) if existing_diary is not None else None)
            insertion = (max(index + 1, mark) if mark is not None else existing_diary
                         if existing_diary is not None else photos
                         if photos is not None and photos > index else end
                         if date_mark and any(n.startswith("MCDiaryStart_") for n in bookmarks) else None if has_anchor else
                         end if has_tables else None if has_inline else index + 1)
            if photo_date_heading:
                # Insert before photos but after any diary already in the chapter.
                insertion = (index + 1 if first_diary is None else
                             dated_photos if dated_photos is not None else photos)
            boundary = index
            if index and nodes[index - 1].find(f"{w('pPr')}/{w('sectPr')}") is not None:
                boundary = index - 1
            chapters.append(ExistingChapter(index, end, insertion, title, number, track, route, day, boundary,
                                            date_chapter=bool(date_mark) or photo_date_heading,
                                            photo_date_heading=photo_date_heading, date_title_owner=own_title,
                                            managed_date_title=("MCDateText_" + _date_title_digest(title) in bookmarks),
                                            first_diary=first_diary))
        photo_dates = Counter(chapter.day for chapter in chapters if chapter.date_chapter)
        chapters = [replace(chapter, photo_date_heading=False) if photo_dates[chapter.day] > 1 else chapter
                    for chapter in chapters]
        start_positions, end_positions = {}, {}
        for i, node in enumerate(nodes):
            for name in _bookmarks(node):
                if name.startswith("MCDiaryStart_"):
                    start_positions.setdefault(name.removeprefix("MCDiaryStart_"), []).append(i)
                elif name.startswith("MCDiaryEnd_"):
                    end_positions.setdefault(name.removeprefix("MCDiaryEnd_"), []).append(i)
        imported = frozenset(start_positions)
        positions = tuple((uid, indices[0]) for uid, indices in start_positions.items()
                          if len(indices) == 1 and len(end_positions.get(uid, ())) == 1
                          and indices[0] <= end_positions[uid][0])
        chapter_titles = {chapter.date_title_owner: chapter.title for chapter in chapters if chapter.date_title_owner}
        titles = tuple((uid, chapter_titles.get(uid) or para_text(nodes[i])) for uid, i in positions)
    if source_signature(path) != signature:
        raise ValueError("The report changed while being read. Open it again.")
    if not chapters:
        raise ValueError("No Heading 1 chapters were found in this report.")
    return ExistingReport(path, signature, tuple(chapters), appendix, imported, positions, titles, front_end)


def existing_targets(report, tracks):
    """Link each Word chapter to one track, never to the first member of a stage."""
    from track_types import report_stage_title

    by_id = {track.nr: track for track in tracks}
    by_day = {}
    for track in tracks:
        by_day.setdefault(_track_day(track), []).append(track)
    links, mapped, available = {}, {}, []
    for chapter in report.chapters:
        if chapter.track_id is None and chapter.day and (chapter.date_chapter or re.fullmatch(
                r"(?:Unassigned photos:\s*|Fotos ohne zugeordnete Etappe:\s*)?[\d./-]+", chapter.title, re.I)):
            mapped.setdefault(("date", chapter.day), chapter)
        track = by_id.get(chapter.track_id)
        if chapter.track_id is None and not chapter.date_chapter and chapter.day:
            hits = [t for t in by_day.get(chapter.day, ()) if same_route(t.name, chapter.route)]
            track = hits[0] if len(hits) == 1 else None
        note = ""
        title = chapter.title
        if track is not None:
            links.setdefault(("track", track.nr), []).append((chapter, chapter.track_id is not None))
            number = track.track_id or str(track.report_stage or "")
            if not title:
                title = report_stage_title(track.name, track.report_stage, track.track_id, label="Stage")
            elif chapter.number and number != chapter.number:
                note = f" [{chapter.number or '–'} → {number or '–'}]"
        if not title:
            title = "Stage without a heading"
        available.append(DiaryTarget(chapter.key, title + note, dates=(chapter.day,) if chapter.day else ()))
    for key, hits in links.items():
        preferred = [chapter for chapter, bookmarked in hits if bookmarked] or [chapter for chapter, _ in hits]
        if len(preferred) == 1:
            mapped[key] = preferred[0]
    return mapped, tuple(available)


def _track_day(track):
    value = track.date
    return full_date(value.astimezone() if hasattr(value, "astimezone") else value)


def _serialize(node):
    from lxml import etree
    return etree.tostring(node, encoding="UTF-8", xml_declaration=True, standalone=True)


def _heading_style(styles, level):
    for name, s in styles.items():
        if normalized(val(s.find(w("name")))).replace(" ", "") in {f"heading{level}", f"uberschrift{level}"}:
            return name
    return None


def _fragment(diary, groups, layouts, cancel, warnings, *, combined=()):
    from docx import Document
    from docx.shared import Emu
    from report_preface import blank_preface

    doc = Document()
    section = doc.sections[0]
    defaults = {k: getattr(section, k) for k in ("page_width", "page_height", "left_margin",
                                                "right_margin", "top_margin", "bottom_margin")}
    ranges = []
    for group_index, (position, day, sections, _) in enumerate(groups):
        for key, value in defaults.items():
            setattr(section, key, Emu(layouts[position][key]) if key in layouts[position] else value)
        start = len(doc.element.body) - 1
        suppress = group_index in combined
        paragraph = (blank_preface(doc, sections) if sections[0].is_preface else
                     append_diary(doc, section, diary, sections, cancel, warnings,
                                  chapter_date=day, merge_styles=True, suppress_first_heading=suppress))
        if paragraph is not None and not sections[0].is_preface and not suppress:
            paragraph.paragraph_format.page_break_before = True
        ranges.append((position, start, len(doc.element.body) - 1))
    stream = BytesIO()
    doc.save(stream)
    return stream, ranges


def _layout_from(section):
    if section is None:
        return {}
    size, margins = section.find(w("pgSz")), section.find(w("pgMar"))
    lookup = {"page_width": (size, "w"), "page_height": (size, "h"),
              "left_margin": (margins, "left"), "right_margin": (margins, "right"),
              "top_margin": (margins, "top"), "bottom_margin": (margins, "bottom")}
    return {key: int(value) * 635 for key, (node, attr) in lookup.items()
            if (value := val(node, attr)) and value.isdecimal()}


def new_date_destination(report, day, anchors=None):
    """Find the following chapter; None means before the appendix or end of the report."""
    anchors = anchors or {}
    if day in anchors and anchors[day] is None:
        return None
    preferred = anchors.get(day)
    return (next((c for c in report.chapters if c.key == preferred), None)
            or next((c for c in report.chapters if c.day and c.day >= day), None))


class WordMergeGroup(NamedTuple):
    position: int
    day: date | None
    sections: tuple
    chapter_index: int | None = None


def merge_diary_groups(report, assignments, *, date_anchors=None):
    """Translate reviewed chapter anchors into insertion positions in the source DOCX."""
    chapters = {chapter.index: chapter for chapter in report.chapters}
    existing = dict(report.import_positions)
    date_anchors = date_anchors or {}

    def position(key, side=None):
        if key[0] == "date":
            chapter = new_date_destination(report, key[1], date_anchors)
            return chapter.boundary if chapter is not None else report.appendix
        if key[0] == "existing-diary":
            start = existing[key[1]]
            if side:
                chapter = next((c for c in report.chapters if c.index <= start < c.end), None)
                if chapter is not None:
                    return chapter.boundary if side == "before" else chapter.end
            return start
        chapter = chapters[key[1]]
        if side == "before":
            return chapter.boundary
        if side == "after" or key[-1] == "end":
            return chapter.end
        return chapter.index + 1 if key[-1] == "start" else chapter.insertion

    groups = []
    for key, sections in assignments.items():
        if key[0] == "diary-preface":
            insert = report.preface_position if report.preface_position is not None else report.chapters[0].boundary
            groups.append(WordMergeGroup(insert, None, sections))
        elif key[0] == "diary-front":
            groups.append(WordMergeGroup(report.chapters[0].boundary, None, sections))
        elif key[0] == "diary-end":
            groups.append(WordMergeGroup(report.appendix, None, sections))
        elif key[0] in {"diary-before", "diary-after"}:
            groups.append(WordMergeGroup(position(key[1], key[0].removeprefix("diary-")), None, sections))
        else:
            start = position(key)
            day = key[1] if key[0] == "date" else None
            if key[0] == "existing-diary" and (chapter := chapters.get(start)) and chapter.date_chapter:
                day = chapter.day
            target = (key[1] if key[0] == "existing" and len(key) == 2 else
                      next((c.index for c in report.chapters if c.index < start < c.end), None)
                      if key[0] == "existing-diary" else None)
            groups.append(WordMergeGroup(start, day, sections, target))
    return tuple(groups)


def _combined_word_date_headings(report, groups, aliases, language):
    """Map chapter-title edits to the exact approved diary group."""
    titles, combined = {}, set()
    replacements = {aliases.get(section.uid, section.uid) for group in groups for section in group.sections}
    by_chapter = {}
    for i, group in enumerate(groups):
        if group.chapter_index is not None:
            by_chapter.setdefault(group.chapter_index, []).append((i, group.sections[0]))
    for chapter in report.chapters:
        if not chapter.photo_date_heading:
            continue
        owner = chapter.date_title_owner
        if owner and owner not in replacements:
            continue
        preferred = owner or chapter.first_diary
        for i, first in by_chapter.get(chapter.index, ()):
            if first.is_preface or preferred and aliases.get(first.uid, first.uid) != preferred:
                continue
            title = dated_photo_chapter_title(chapter.day, first, language)
            titles[chapter.index] = (title if not owner or chapter.managed_date_title else None, first.uid, chapter.day)
            combined.add(i)
            break
        else:
            if owner:
                titles[chapter.index] = (date_label(chapter.day, language) if chapter.managed_date_title else None,
                                         None, chapter.day)
    return titles, combined


def _patch_word_date_heading(paragraph, title, uid, day, bookmark_id):
    from lxml import etree

    for node in list(paragraph.findall(w("bookmarkStart"))):
        if not (val(node, "name") or "").startswith(("MCDateTitle_", "MCDateText_")):
            continue
        ident = val(node, "id")
        for end in paragraph.findall(w("bookmarkEnd")):
            if val(end, "id") == ident:
                paragraph.remove(end)
                break
        paragraph.remove(node)
    if title is not None:
        text_nodes = tuple(paragraph.iter(w("t")))
        if text_nodes:
            text_nodes[0].text = title
            for node in text_nodes[1:]:
                node.text = ""
        for node in tuple(paragraph.iter(w("br"), w("tab"))):
            node.getparent().remove(node)
    date_mark = f"MCDate_{day:%Y%m%d}"
    markers = [] if date_mark in _bookmarks(paragraph) else [date_mark]
    if uid:
        markers.append("MCDateTitle_" + uid)
        if title is not None:
            markers.append("MCDateText_" + _date_title_digest(title))
    for name in markers:
        bookmark_id += 1
        start, end = etree.Element(w("bookmarkStart")), etree.Element(w("bookmarkEnd"))
        start.set(w("id"), str(bookmark_id))
        start.set(w("name"), name)
        end.set(w("id"), str(bookmark_id))
        paragraph.extend((start, end))
    return bookmark_id


def existing_diary_aliases(report, diary):
    """Recognize a renamed import only when a dated/numbered prefix is the sole change."""
    titles = dict(report.import_titles)
    current = {section.uid for section in diary.sections}
    if diary.preface is not None:
        current.add(diary.preface.uid)
    old = {key: title for key, title in titles.items() if key not in current}

    def content(title):
        title = re.sub(r"^\s*(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[./]\d{1,2}[./]\d{2,4}|\d+[.)])\s+", "", title)
        return normalized(clean_stage_heading(title, remove_all=True))

    candidates = {}
    for section in diary.sections:
        if section.uid in report.imported:
            continue
        key = content(section.title)
        hits = [uid for uid, title in old.items() if len(key.split()) >= 4 and content(title) == key]
        if len(hits) == 1:
            candidates[section.uid] = hits[0]
    counts = Counter(candidates.values())
    return {new: prior for new, prior in candidates.items() if counts[prior] == 1}


def merge_existing_report(report, diary, groups, destination, expected, language, cancel, progress, *,
                          replace_imported=False, aliases=None, refresh_layout=False):
    """Splice OOXML and stream-copy every untouched ZIP member, including media."""
    from adventure_report import report_destination_signature
    from lxml import etree
    from report_preface import install_preface
    from report_word_contents import _existing_toc_nodes, ensure_word_contents
    from report_word_rows import reflow_legacy_mosaics

    check_cancelled(cancel)
    path = Path(destination)
    if path.resolve() in {report.path.resolve(), diary.path.resolve()}:
        raise ValueError("Choose a new file, not the existing report or diary.")
    if source_signature(report.path) != report.signature:
        raise ValueError("The original report changed after review. Open it again.")
    if source_signature(diary.path) != diary.signature:
        raise ValueError("The diary changed after review. Open it again.")
    aliases = aliases or {}
    groups = tuple(WordMergeGroup(*group) for group in groups)
    replacing = {aliases.get(s.uid, s.uid) for group in groups for s in group.sections}
    groups = tuple(group._replace(sections=tuple(s for s in group.sections if replace_imported
                                                or aliases.get(s.uid, s.uid) not in report.imported))
                   for group in groups)
    groups = tuple(row for row in groups if row[2])
    if not groups and not refresh_layout:
        raise ValueError("No new diary sections were selected.")
    warnings = set(diary.warnings)
    with ZipFile(report.path) as original:
        document = entry(original, "word/document.xml")
        body = document.find(w("body"))
        existing = list(body)
        styles_xml = entry(original, "word/styles.xml")
        numbering = entry(original, "word/numbering.xml")
        settings = entry(original, "word/settings.xml")
        old_styles = style_map(original)
        rels = entry(original, "word/_rels/document.xml.rels")
        types = entry(original, "[Content_Types].xml")
        if rels is None or settings is None or styles_xml is None or types is None:
            raise ValueError("The original report is missing required Word parts.")
        final_layout = body.find(w("sectPr"))
        layouts, current_layout = {}, _layout_from(final_layout)
        points = {row[0] for row in groups}
        for i in range(len(existing), -1, -1):
            if i < len(existing) and (properties := existing[i].find(f"{w('pPr')}/{w('sectPr')}")) is not None:
                current_layout = _layout_from(properties)
            if i in points:
                layouts[i] = current_layout
        date_headings, combined = _combined_word_date_headings(report, groups, aliases, language)
        fragment, ranges = _fragment(diary, groups, layouts, cancel, warnings, combined=combined)
        with ZipFile(fragment) as additions:
            nodes = list(entry(additions, "word/document.xml").find(w("body")))
            rel_ids = {node.get("Id") for node in rels}
            paths = set(original.namelist())
            extra = {}
            remap = {}
            for rel in entry(additions, "word/_rels/document.xml.rels"):
                if not rel.get("Type", "").endswith("/image"):
                    continue
                i = 1
                while (target := f"rIdMCDiary{i}") in rel_ids:
                    i += 1
                rel_ids.add(target)
                remap[rel.get("Id")] = target
                member = "word/" + rel.get("Target")
                suffix = Path(member).suffix
                i = 1
                while (name := f"word/media/mycamino_diary_{i}{suffix}") in paths:
                    i += 1
                paths.add(name)
                extra[name] = member
                etree.SubElement(rels, tag(PKG, "Relationship"), Id=target, Type=rel.get("Type"),
                                 Target=name.removeprefix("word/"))
            known_types = {n.get("Extension", "").casefold() for n in types}
            needed = {Path(p).suffix.lstrip(".").casefold() for p in extra}
            for n in entry(additions, "[Content_Types].xml"):
                extension = n.get("Extension", "").casefold()
                if extension in needed and extension not in known_types:
                    types.append(deepcopy(n))
                    known_types.add(extension)
            style_ids = {}
            incoming_styles = style_map(additions)
            for level in (1, 2):
                name = _heading_style(old_styles, level)
                incoming = "Heading" + str(level)
                if name is None:
                    fresh = incoming_styles[incoming]
                    name = f"MCHeading{level}"
                    fresh.set(w("styleId"), name)
                    styles_xml.append(fresh)
                style_ids[incoming] = name
            incoming_diary = next((node for node in incoming_styles.values()
                                   if val(node.find(w("name"))) == DIARY_TEXT_STYLE), None)
            if incoming_diary is not None:
                incoming_id = val(incoming_diary, "styleId")
                diary_style = next((node for node in old_styles.values()
                                    if val(node.find(w("name"))) == DIARY_TEXT_STYLE
                                    and val(node, "type") == "paragraph"), None)
                if diary_style is None:
                    used = {val(node, "styleId") for node in styles_xml.findall(w("style"))}
                    if incoming_id in used:
                        unique = next(f"MCDiaryText{i}" for i in range(1, len(used) + 2)
                                      if f"MCDiaryText{i}" not in used)
                    else:
                        unique = incoming_id
                    diary_style = deepcopy(incoming_diary)
                    diary_style.set(w("styleId"), unique)
                    styles_xml.append(diary_style)
                _format_diary_style(diary_style)
                style_ids[incoming_id] = val(diary_style, "styleId")
            draw_id = max((int(d.get("id")) for d in body.iter(tag(WP, "docPr"))
                           if (d.get("id") or "").isdecimal()), default=0)
            bookmark_id = max((int(val(d, "id")) for d in body.iter(w("bookmarkStart"))
                               if (val(d, "id") or "").isdecimal()), default=0)
            bookmark_remap = {}
            for position, (title, uid, day) in date_headings.items():
                bookmark_id = _patch_word_date_heading(existing[position], title, uid, day, bookmark_id)
            if replace_imported:
                active = None
                prefaces = {name.removeprefix(DIARY_PREFACE_BOOKMARK) for node in existing
                            for name in _bookmarks(node) if name.startswith(DIARY_PREFACE_BOOKMARK)}
                for node in existing:
                    check_cancelled(cancel)
                    names = _bookmarks(node)
                    starts = {n.removeprefix("MCDiaryStart_") for n in names if n.startswith("MCDiaryStart_")}
                    ends = {n.removeprefix("MCDiaryEnd_") for n in names if n.startswith("MCDiaryEnd_")}
                    if active is not None and (starts or active not in prefaces
                                               and node.find(f"{w('pPr')}/{w('sectPr')}") is not None):
                        raise ValueError("An existing diary range overlaps other content. The report was not changed.")
                    if starts & replacing:
                        if len(starts) != 1:
                            raise ValueError("Existing diary range markers are ambiguous. The report was not changed.")
                        active = next(iter(starts))
                    if active is not None:
                        body.remove(node)
                        if active in ends:
                            active = None
                if active is not None:
                    raise ValueError("An existing diary range has no end marker. The report was not changed.")
            for position, start, end in ranges:
                anchor = next((node for node in existing[position:] if node.getparent() is body), None)
                for node in nodes[start:end]:
                    check_cancelled(cancel)
                    for item in node.iter():
                        if item.tag == tag(A, "blip") and item.get(tag(R, "embed")) in remap:
                            item.set(tag(R, "embed"), remap[item.get(tag(R, "embed"))])
                        elif item.tag == tag(WP, "docPr"):
                            draw_id += 1
                            item.set("id", str(draw_id))
                        elif item.tag == w("bookmarkStart"):
                            bookmark_id += 1
                            bookmark_remap[val(item, "id")] = str(bookmark_id)
                            item.set(w("id"), str(bookmark_id))
                        elif item.tag == w("bookmarkEnd"):
                            item.set(w("id"), bookmark_remap[val(item, "id")])
                        elif item.tag == w("pStyle") and val(item) in style_ids:
                            item.set(w("val"), style_ids[val(item)])
                    if anchor is None:
                        body.append(node)
                    else:
                        anchor.addprevious(node)
            if any(s.is_preface for group in groups for s in group.sections):
                front_end = next((i + 1 for i, node in enumerate(body)
                                  if "MCPrefaceBoundary" in _bookmarks(node)), 0)
                for node in _existing_toc_nodes(body, start=front_end):
                    body.remove(node)
            if refresh_layout:
                reflow_legacy_mosaics(body, cancel=cancel)
            with diary_package(diary) as diary_zip:
                deps = install_preface(diary_zip, tuple(s for group in groups for s in group.sections),
                                       body, styles_xml, numbering, rels, types, paths)
            ensure_word_contents(body, styles_xml, settings, language)
            changed = {"word/document.xml": document, "word/_rels/document.xml.rels": rels,
                       "[Content_Types].xml": types, "word/styles.xml": styles_xml, "word/settings.xml": settings}
            if deps is not None:
                if numbering is not None:
                    changed["word/numbering.xml"] = numbering
                changed.update(deps.changed)
            preface_parts = {name: member for name, member in deps.extra.items() if name not in changed} if deps else {}
            progress.start_phase("Writing report", len(set(original.namelist()) | set(changed)) + len(extra)
                                 + len(preface_parts) + 1,
                                 "Copying the existing Word report")
            with atomic_report_output(path, cancel) as temporary:
                with ZipFile(temporary, "w", compression=ZIP_DEFLATED, allowZip64=True) as output:
                    for info in original.infolist():
                        check_cancelled(cancel)
                        if info.filename in changed:
                            output.writestr(info.filename, _serialize(changed.pop(info.filename)))
                        else:
                            with original.open(info) as reader:
                                _copy_member(output, info.filename, reader, cancel, info=info)
                        progress.finish_unit()
                    for name, node in changed.items():
                        check_cancelled(cancel)
                        output.writestr(name, _serialize(node))
                        progress.finish_unit()
                    for name, member in extra.items():
                        with additions.open(member) as reader:
                            _copy_member(output, name, reader, cancel)
                        progress.finish_unit()
                    if preface_parts:
                        with diary_package(diary) as diary_zip:
                            for name, member in preface_parts.items():
                                with diary_zip.open(member) as reader:
                                    _copy_member(output, name, reader, cancel)
                                progress.finish_unit()
                progress.saving()
                if report_destination_signature(path) != expected or source_signature(report.path) != report.signature:
                    raise ValueError("A document changed while merging. No output file was replaced.")
    progress.saved()
    return path, tuple(sorted(warnings))


def _copy_member(output, name, reader, cancel, *, info=None):
    # Images are already compressed. Copy in bounded chunks without re-encoding.
    from zipfile import ZIP_STORED, ZipInfo
    metadata = ZipInfo(name, info.date_time) if info is not None else ZipInfo(name)
    if info is not None:
        metadata.external_attr = info.external_attr
    metadata.compress_type = (ZIP_STORED if name.startswith("word/media/") or info is None else info.compress_type)
    with output.open(metadata, "w", force_zip64=True) as writer:
        while chunk := reader.read(1024 * 1024):
            check_cancelled(cancel)
            writer.write(chunk)
