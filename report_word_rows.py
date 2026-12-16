"""Unsplit Word rows for precisely positioned inline report photos."""

# SPDX-License-Identifier: GPL-3.0-or-later

from itertools import groupby

from report_diary import A, WP, tag, w


def append_picture_row(document, widths, *, vertical_gap=0):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.shared import Pt, Twips

    grid = document.add_table(rows=1, cols=len(widths))
    grid.autofit = False
    tr = grid.rows[0]
    tr._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    pr = grid._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        item = OxmlElement(f"w:{edge}")
        item.set(w("val"), "nil")
        borders.append(item)
    pr.insert_element_before(borders, "w:tblLayout", "w:tblLook")
    margins = OxmlElement("w:tblCellMar")
    for edge in ("top", "left", "bottom", "right"):
        item = OxmlElement(f"w:{edge}")
        item.set(w("w"), str(round(vertical_gap * 10)) if edge in {"top", "bottom"} else "0")
        item.set(w("type"), "dxa")
        margins.append(item)
    pr.insert_element_before(margins, "w:tblLook")
    cells = tr.cells
    # Round cumulative widths so Word never grows a row beyond the page margins.
    cursor = used = 0
    for i, width in enumerate(widths):
        cursor += width * 20
        edge = round(cursor)
        grid.columns[i].width = cells[i].width = Twips(edge - used)
        used = edge
        p = cells[i].paragraphs[0]
        layout = p.paragraph_format
        layout.alignment = WD_ALIGN_PARAGRAPH.CENTER
        layout.space_before = layout.space_after = Pt(0)
        layout.keep_with_next = False
        layout.keep_together = True
        layout.line_spacing = 1.0 if i % 2 else Pt(1)
        p.paragraph_format.widow_control = False
    return tuple(cell.paragraphs[0] for cell in cells)


def picture_row_widths(items, width):
    spans = []
    right = 0.
    for x, picture_width in items:
        spans.extend((max(0., x - right), picture_width))
        right = x + picture_width
    spans.append(max(0., width - right))
    return spans


def photo_rows(placements, width, left):
    for _, group in groupby(placements, key=lambda placement: placement.y):
        row = tuple(group)
        yield row, picture_row_widths(((p.x - left, p.width) for p in row), width)


def reflow_legacy_mosaics(body, *, cancel):
    """Convert our page-anchored photo paragraphs without re-encoding images."""
    from copy import deepcopy
    from types import SimpleNamespace

    from docx import Document
    from docx.oxml import OxmlElement
    from docx.shared import Pt
    from gpx_pdf_summary import check_cancelled

    current = body.find(w("sectPr"))
    scratch = Document()
    nodes = tuple(body)
    from report_diary import val
    front_end = next((i + 1 for i, node in enumerate(nodes) if any(
        val(mark, "name") == "MCPrefaceBoundary" for mark in node.iter(w("bookmarkStart")))), 0)
    for node in reversed(nodes[front_end:]):
        check_cancelled(cancel)
        if (section := node.find(f"{w('pPr')}/{w('sectPr')}")) is not None:
            current = section
            continue
        if node.tag != w("p") or any(t.text and t.text.strip() for t in node.iter(w("t"))):
            continue
        if any(child.tag not in {w("pPr"), w("r"), w("bookmarkStart"), w("bookmarkEnd")} for child in node):
            continue
        if any(item.tag not in {w("rPr"), w("drawing")} for run in node.findall(w("r")) for item in run):
            continue
        drawings = tuple(node.findall(f"{w('r')}/{w('drawing')}"))
        if not drawings or not all(len(drawing) == 1 and drawing[0].tag == tag(WP, "anchor") for drawing in drawings):
            continue
        anchors = tuple(drawing[0] for drawing in drawings)
        placements = []
        for anchor in anchors:
            props = anchor.find(tag(WP, "docPr"))
            extent = anchor.find(tag(WP, "extent"))
            coords = [anchor.find(tag(WP, "position" + axis)) for axis in ("H", "V")]
            if (props is None or not props.get("descr") or not props.get("name", "").startswith("Picture ")
                    or not (props.get("id") or "").isdecimal() or int(props.get("id")) < 900_000_000
                    or extent is None or anchor.find(tag(WP, "wrapNone")) is None
                    or any(p is None or p.get("relativeFrom") != "page" for p in coords)):
                break
            try:
                x, y = (int(p.findtext(tag(WP, "posOffset"))) / 12700 for p in coords)
                width, height = (int(extent.get(k)) / 12700 for k in ("cx", "cy"))
            except (TypeError, ValueError):
                break
            placements.append(SimpleNamespace(x=x, y=y, width=width, height=height, anchor=anchor))
        if len(placements) != len(anchors):
            continue
        properties = current.find(w("pgSz")) if current is not None else None
        margins = current.find(w("pgMar")) if current is not None else None
        left = int(margins.get(w("left"), 720)) / 20 if margins is not None else 36
        right = int(margins.get(w("right"), 720)) / 20 if margins is not None else 36
        width = (int(properties.get(w("w"), 11906)) / 20 if properties is not None else 595.3) - left - right
        previous = node.getprevious()
        # Preserve the first break after a track map; flow after diary text
        # and between consecutive mosaic groups of the same chapter.
        following_diary = previous is not None and any(
            (marker.get(w("name")) or "").startswith("MCDiaryEnd_") for marker in previous.iter(w("bookmarkStart")))
        if (previous is not None and previous.tag == w("p")
                and any(p.get("descr") and (p.get("id") or "").isdecimal() and int(p.get("id")) >= 900_000_000
                        for item in previous.iter(tag(WP, "anchor")) for p in item.iter(tag(WP, "docPr")))):
            following_diary = True
        keep_break = not following_diary and node.find(f"{w('pPr')}/{w('pageBreakBefore')}") is not None
        first_table = None
        for i, (row, widths) in enumerate(photo_rows(placements, width, left)):
            cells = append_picture_row(scratch, widths, vertical_gap=1)
            table = scratch.element.body[-2]
            if not i:
                first_table = table
                for marker in node:
                    if marker.tag in {w("bookmarkStart"), w("bookmarkEnd")}:
                        cells[0]._p.append(deepcopy(marker))
            for cell, placement in zip(cells[1::2], row):
                inline = OxmlElement("wp:inline")
                for child in placement.anchor:
                    if child.tag in {tag(WP, "extent"), tag(WP, "effectExtent"), tag(WP, "docPr"),
                                     tag(WP, "cNvGraphicFramePr"), tag(A, "graphic")}:
                        inline.append(deepcopy(child))
                run = cell.add_run()
                run.font.size = Pt(1)
                run._r.add_drawing(inline)
            node.addprevious(table)
        if keep_break:
            # Retain this small paragraph as the page-break carrier.
            props = node.find(w("pPr"))
            for element in tuple(node):
                if element is not props:
                    node.remove(element)
            first_table.addprevious(node)
        else:
            body.remove(node)
