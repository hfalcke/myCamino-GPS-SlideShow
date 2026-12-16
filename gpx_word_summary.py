"""Editable Word output for the shared track summary.

SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from gpx_pdf_layout import (AMBER, BODY_SIZE, NOTE_LINE, PAGE_GAP, PAGE_SIDE, PAGE_VERTICAL,
                            ROW_LINE, STAT_LINE, STAT_SYMBOL_SIZE, STAT_SYMBOL_WIDTH,
                            profile_image_bounds)
from gpx_pdf_summary import (PDF_COLUMNS, NON_COUNTING_NOTE, WEATHER_SOURCE_NAME, WEATHER_SOURCE_URL, atomic_report_output,
                            check_cancelled, measured_summary_column, summary_table_grid, weather_credit_lines)
from plot_rendering import new_figure, serialized_plotting
from report_language import report_text
from report_progress import ReportProgress
from report_word_headings import add_word_heading, configure_heading_styles
from track_symbols import draw_pdf_symbol
from track_types import track_contributes


def require_word_export():
    """Keep Word support lazy so a source checkout can still export PDF."""
    try:
        from docx import Document
    except ImportError as exc:
        raise RuntimeError(
            "Word export requires python-docx. Install it in the Python environment "
            "used to launch myCamino (python -m pip install -r requirements-report.txt), "
            "or choose PDF."
        ) from exc
    return Document


def _document(snapshot):
    return report_document(snapshot.title, snapshot.options.language, snapshot.options.orientation, "Track summary")


def report_document(title, language, orientation, subject, *, page_numbers=True):
    from docx.enum.section import WD_ORIENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    document = require_word_export()()
    document.core_properties.title = title
    document.core_properties.author = "myCamino"
    locale = "de-DE" if language == "de" else "en-GB"
    document.core_properties.subject = report_text(language, subject)
    document.core_properties.language = locale
    document.core_properties.last_modified_by = "myCamino"
    section = document.sections[0]
    landscape = orientation == "landscape"
    section.orientation = WD_ORIENT.LANDSCAPE if landscape else WD_ORIENT.PORTRAIT
    section.page_width, section.page_height = (Mm(297), Mm(210)) if landscape else (Mm(210), Mm(297))
    section.left_margin = section.right_margin = Pt(PAGE_SIDE)
    section.top_margin = section.bottom_margin = Pt(PAGE_VERTICAL)
    section.footer_distance = Pt(16)

    for name in ("Normal", "Title", "Heading 1", "Heading 2", "Caption"):
        style = document.styles[name]
        style.font.name = "Arial"
        style.font.size = Pt({"Title": 20, "Caption": 8}.get(name, 10))
        lang = OxmlElement("w:lang")
        lang.set(qn("w:val"), locale)
        style.element.get_or_add_rPr().append(lang)
        style.font.color.rgb = RGBColor.from_string("23394E" if name != "Normal" else "202C36")
        style.paragraph_format.space_before = Pt(6 if name.startswith("Heading") else 0)
        style.paragraph_format.space_after = Pt(5)
        if name != "Normal":
            style.paragraph_format.keep_with_next = name != "Caption"
    configure_heading_styles(document.styles)
    if page_numbers:
        footer = section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), "PAGE")
        footer._p.append(field)
    return document, section


def _hyperlink(paragraph, text, url):
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    for tag, value in (("color", "174F8A"), ("sz", "16"), ("u", "single")):
        element = OxmlElement(f"w:{tag}")
        element.set(qn("w:val"), value)
        properties.append(element)
    run.append(properties)
    label = OxmlElement("w:t")
    label.text = text
    run.append(label)
    link.append(run)
    paragraph._p.append(link)


def _table(document, section, headings, weights, *, measured=False, fixed_widths=None, weather_index=None):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    table = document.add_table(rows=0, cols=len(headings))
    table.style = "Light Shading Accent 1"
    table.autofit = False
    margins = OxmlElement("w:tblCellMar")
    for edge in ("top", "bottom", "left", "right"):
        margin = OxmlElement(f"w:{edge}")
        margin.set(qn("w:w"), "50" if edge in {"left", "right"} else "0")
        margin.set(qn("w:type"), "dxa")
        margins.append(margin)
    table._tbl.tblPr.insert_element_before(margins, "w:tblLook")
    width = section.page_width - section.left_margin - section.right_margin
    fixed_widths = fixed_widths or {}
    remaining = width - sum(fixed_widths.values())
    total_weight = sum(weight for i, weight in enumerate(weights) if i not in fixed_widths)
    widths = [fixed_widths[i] if i in fixed_widths else int(remaining * weight / total_weight)
              for i, weight in enumerate(weights)]
    for column, cell_width in zip(table.columns, widths):
        column.width = cell_width
    if any(headings):
        header = _table_row(table, widths, headings, bold=True, compact=len(headings) > 10,
                            height=24 if measured else None, unwrapped=range(len(headings)) if measured else ())
        header._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for cell in header.cells:
            paragraph = cell.paragraphs[0]
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.keep_with_next = True
        if weather_index is not None:
            paragraph = header.cells[weather_index].paragraphs[0]
            paragraph.runs[0].add_break()
            _hyperlink(paragraph, WEATHER_SOURCE_NAME, WEATHER_SOURCE_URL)
    return table, widths


def _table_row(table, widths, values, *, bold=False, color=None, numeric=(), compact=False, keep=False,
               height=None, unwrapped=()):
    from docx.enum.table import WD_ROW_HEIGHT_RULE
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.shared import Pt, RGBColor

    row = table.add_row()
    row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    if height is not None:
        row.height = Pt(height)
        row.height_rule = WD_ROW_HEIGHT_RULE.AT_LEAST
    for index, (cell, width, value) in enumerate(zip(row.cells, widths, values)):
        cell.width = width
        if index in unwrapped:
            cell._tc.get_or_add_tcPr().append(OxmlElement("w:noWrap"))
        paragraph = cell.paragraphs[0]
        paragraph.paragraph_format.space_after = Pt(0 if height else 2)
        paragraph.paragraph_format.space_before = Pt(0 if height else 2)
        paragraph.paragraph_format.line_spacing = Pt(ROW_LINE) if height else 1.05
        paragraph.paragraph_format.keep_with_next = keep
        if index in numeric:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if value != "":
            run = paragraph.add_run(str(value))
            run.font.size = Pt(BODY_SIZE if height else 8 if compact else 9)
            if bold:
                run.bold = True
            if color:
                run.font.color.rgb = RGBColor.from_string(color.lstrip("#"))
    return row


def _summary_table(document, section, snapshot, cancel):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt
    from matplotlib.backends.backend_agg import RendererAgg
    from matplotlib.font_manager import FontProperties

    columns, rows, label_start, label_end = summary_table_grid(snapshot)
    language = snapshot.options.language
    labels = {key: report_text(language, {"npoints": "Points", "nr": "Sort Order",
                                         "speed": "Avg.", "moving_speed": "Mov."}.get(key, title))
                   + (f"\n{unit}" if unit else "") for key, title, unit in PDF_COLUMNS}
    headings = [labels.get(key, "") for key in columns]
    aggregate_labels = {kind: report_text(language, kind) for kind in ("Total", "Average")}
    renderer = RendererAgg(1, 1, 72)

    @lru_cache(maxsize=1024)
    def measure(text, size, bold):
        font = FontProperties(family=("Arial", "DejaVu Sans"), size=size, weight="bold" if bold else "normal")
        return renderer.get_text_width_height_descent(text, font, False)[0]

    font = 8 if len(columns) > 10 else 9
    weights = [100 if key == "name" else measured_summary_column(
        headings[index].splitlines(), rows, index, measure, font, padding=8)
        for index, key in enumerate(columns)]
    label_width = max(measure(label, font, True) for label in aggregate_labels.values()) + 8
    weights[label_start] += max(0, label_width - sum(weights[label_start:label_end]))
    content_width = (section.page_width - section.left_margin - section.right_margin) / Pt(1)
    tight = {"date", "time", "track_id", "length"}
    if "name" in columns:
        keep_measured = sum(weights) - weights[columns.index("name")] <= content_width - 42
        fixed_widths = {index: Pt(weights[index]) for index, key in enumerate(columns)
                        if key != "name" and (keep_measured or key in tight)}
    else:
        fixed_widths = {label_start: Pt(weights[label_start])} if len(columns) > 1 else {}
    table, widths = _table(document, section, headings, weights, fixed_widths=fixed_widths)
    numeric = {index for index, key in enumerate(columns)
               if key not in {"", "name", "date", "time", "count", "track_id"}}
    for index, row in enumerate(rows):
        check_cancelled(cancel)
        aggregate = row.kind != "track"
        word_row = _table_row(table, widths, row.cells, bold=aggregate, color="666666" if row.hidden else None,
                              numeric=numeric, compact=len(headings) > 10, keep=len(rows) - 3 <= index < len(rows) - 1,
                              unwrapped=fixed_widths)
        if aggregate:
            cells = word_row.cells
            cell = cells[label_start]
            if label_end - label_start > 1:
                cell = cell.merge(cells[label_end - 1])
            paragraph = cell.paragraphs[0]
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            run = paragraph.add_run(aggregate_labels[row.kind])
            run.font.size = Pt(font)
            run.bold = True
    if any(not track_contributes(track) for track in snapshot.tracks):
        document.add_paragraph(report_text(language, NON_COUNTING_NOTE), style="Caption")


def _section_heading(document, section, text="", *, lines=None, new_page=False):
    return add_word_heading(document, section, text, lines=lines, new_page=new_page)


def _map_heading(document, section, page, *, new_page=False):
    from docx.shared import Pt

    heading = _section_heading(document, section, lines=page.heading, new_page=new_page)
    heading.paragraph_format.space_before = Pt(0)
    heading.paragraph_format.space_after = Pt(PAGE_GAP)
    return heading


def _track_details(document, section, page, cancel, *, new_page=True, track=None):
    from docx.shared import Pt
    from report_diary_word import mark_track_page

    if page.heading:
        start = _map_heading(document, section, page, new_page=new_page)
    else:
        start = document.add_paragraph()
        start.paragraph_format.line_spacing = Pt(1)
        start.paragraph_format.space_before = start.paragraph_format.space_after = Pt(0)
        start.paragraph_format.keep_with_next = True
        if new_page:
            start.paragraph_format.page_break_before = True
    if track is not None:
        mark_track_page(start, track)
    panel = page.panel
    _statistics(document, section, panel)
    if panel.rows:
        table, widths = _table(document, section, panel.headings, panel.widths, measured=True,
                               weather_index=panel.columns.index("Weather") if panel.has_weather else None)
        for (marker, row), height in zip(panel.rows, panel.row_heights):
            check_cancelled(cancel)
            _table_row(table, widths, row, color=AMBER if marker.break_end else None, numeric={1, 2, 3, 4},
                       height=height, unwrapped=tuple(i for i, key in enumerate(panel.columns) if key != "Place"))
    for note in panel.notes:
        paragraph = document.add_paragraph(note, style="Caption")
        paragraph.paragraph_format.line_spacing = Pt(NOTE_LINE)
        paragraph.paragraph_format.space_before = paragraph.paragraph_format.space_after = Pt(0)


def _mark_track_page_end(document, track_id):
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph
    from report_diary_word import mark_insertion

    last = document.element.body[-2]  # Word's final section properties follow the map.
    if last.tag == qn("w:p"):
        mark_insertion(Paragraph(last, document._body), ("track", track_id), track_id, after=True)


@lru_cache(maxsize=32)
@serialized_plotting
def _stat_symbol(kind, color):
    figure = new_figure(figsize=(STAT_SYMBOL_SIZE / 72,) * 2, dpi=288)
    figure.patch.set_alpha(0)
    draw_pdf_symbol(figure.add_axes((0, 0, 1, 1)), kind, color=color, linewidth=.9)
    output = BytesIO()
    figure.canvas.print_png(output)
    figure.clear()
    return output.getvalue()


def _statistics(document, section, panel):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    if not panel.statistics:
        return
    weights = [cell[2] for cell in panel.statistics[0]]
    if panel.symbol:
        weights.append(STAT_SYMBOL_WIDTH)
    table, widths = _table(document, section, [""] * len(weights), weights)
    table.style = "Normal Table"
    for index, row in enumerate(panel.statistics):
        cells = _table_row(table, widths, [""] * len(weights), height=STAT_LINE,
                           unwrapped=range(len(weights))).cells
        for cell, (label, value, _) in zip(cells, row):
            paragraph = cell.paragraphs[0]
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            if label:
                paragraph.add_run(label + " ").font.size = Pt(panel.statistics_font_size)
            number = paragraph.add_run(value)
            number.font.size = Pt(panel.statistics_font_size)
            number.bold = True
        if index == 0 and panel.symbol:
            shape = cells[-1].paragraphs[0].add_run().add_picture(BytesIO(_stat_symbol(*panel.symbol)), width=Pt(STAT_SYMBOL_SIZE))
            shape._inline.docPr.set("descr", panel.symbol[0])


def _embed_plot(document, section, axis, bounds, dpi, description, *, height_points, keep_with_next=False):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Pt

    # Crop only the plot axes. The title, statistics and checkpoint table are native Word elements.
    image = BytesIO()
    figure = axis.figure
    other_axes = [item for item in figure.axes if item is not axis and item.get_visible()]
    for item in other_axes:
        item.set_visible(False)
    try:
        figure.savefig(image, format="png", dpi=dpi, bbox_inches=bounds)
    finally:
        for item in other_axes:
            item.set_visible(True)
    image.seek(0)
    content_width = section.page_width - section.left_margin - section.right_margin
    width = min(content_width, Pt(height_points) * bounds.width / bounds.height)
    shape = document.add_picture(image, width=int(width))
    shape._inline.docPr.set("descr", description)
    paragraph = document.paragraphs[-1]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.keep_with_next = keep_with_next
    paragraph.paragraph_format.space_before = Pt(PAGE_GAP)
    paragraph.paragraph_format.space_after = Pt(0)


def _map_images(document, section, renderer, mode, tracks, title, cancel, *, page):
    figure = renderer.map_figure(mode, tracks, title, word=True, page_layout=page)
    if figure is None:
        return
    _embed_map_images(document, section, renderer, mode, title, cancel, page, figure)


@serialized_plotting
def _embed_map_images(document, section, renderer, mode, title, cancel, page, figure):
    try:
        check_cancelled(cancel)
        figure.canvas.draw()
        canvas = figure.canvas.get_renderer()
        inches = figure.dpi_scale_trans.inverted()
        axes = {axis.get_label(): axis for axis in figure.axes}
        profile = axes.get("report-profile")
        has_profile = profile is not None and profile.axison
        language = renderer.language

        def append_profile():
            bounds = profile_image_bounds(profile, canvas)
            _embed_plot(document, section, profile, bounds, renderer.pdf_document_dpi,
                        report_text(language, "Elevation profile") + f": {title}",
                        height_points=page.profile_height, keep_with_next=mode == "overview")

        if has_profile and mode == "overview":
            append_profile()
        check_cancelled(cancel)
        map_axis = axes["report-map"]
        bounds = map_axis.get_window_extent(canvas).transformed(inches)
        _embed_plot(document, section, map_axis, bounds,
                    getattr(renderer, "word_map_output_dpi", renderer.pdf_document_dpi),
                    report_text(language, "Route map") + f": {title}",
                    height_points=page.map_height)
        if has_profile and mode == "track":
            append_profile()
    finally:
        figure.clear()


def export_summary_docx(path, snapshot, *, renderer=None, cancel=None, progress=lambda _message: None):
    """Write Word paragraphs and tables with separately embedded route plots."""
    check_cancelled(cancel)
    document, section = _document(snapshot)
    document.add_paragraph(snapshot.title, style="Title")
    _section_heading(document, section, report_text(snapshot.options.language, "Track Table"))
    progress("Writing track summary table...")
    _summary_table(document, section, snapshot, cancel)
    if isinstance(progress, ReportProgress):
        progress.finish_unit()
    if renderer is not None:
        jobs = renderer.map_jobs()
        has_weather = False
        for index, (mode, tracks, title) in enumerate(jobs, 1):
            check_cancelled(cancel)
            if isinstance(progress, ReportProgress):
                progress.start_map(index, len(jobs), title)
            progress(f"Rendering report map {index} of {len(jobs)}: {title}")
            figure = new_figure(figsize=renderer.report_page_inches(), dpi=renderer.pdf_document_dpi)
            if mode == "track":
                page = renderer.track_page(tracks[0], figure, word=True)
                has_weather |= page.panel.has_weather
                _track_details(document, section, page, cancel, track=tracks[0])
            else:
                page = renderer.overview_page(tracks, figure, word=True)
                _map_heading(document, section, page, new_page=True)
                _statistics(document, section, page.panel)
            _map_images(document, section, renderer, mode, tracks, title, cancel, page=page)
            if mode == "track":
                _mark_track_page_end(document, tracks[0].nr)
            if isinstance(progress, ReportProgress):
                progress.finish_unit()
        if has_weather:
            check_cancelled(cancel)
            language = snapshot.options.language
            _section_heading(document, section, report_text(language, "Sources and licences"), new_page=True)
            for value, url in weather_credit_lines(language):
                paragraph = document.add_paragraph()
                if url:
                    _hyperlink(paragraph, value, url)
                else:
                    paragraph.add_run(value)
    from report_word_contents import ensure_word_contents
    ensure_word_contents(document.element.body, document.styles.element, document.settings.element,
                         snapshot.options.language)
    with atomic_report_output(path, cancel) as temporary:
        if isinstance(progress, ReportProgress):
            progress.saving()
        progress("Saving Word report...")
        document.save(temporary)
    if isinstance(progress, ReportProgress):
        progress.saved()
    return Path(path)
