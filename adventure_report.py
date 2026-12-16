"""Shared content order and document assembly for the Adventure export."""

# SPDX-License-Identifier: GPL-3.0-or-later

from contextlib import nullcontext
from dataclasses import dataclass, replace
from datetime import date
from io import BytesIO
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory

from gpx_pdf_layout import PAGE_SIDE, PAGE_VERTICAL
from gpx_pdf_summary import (
    SummaryOptions, atomic_report_output, check_cancelled, report_name, table_figures, weather_credit_figure,
    weather_credit_lines,
)
from map_tile_cache import cache_in_use, schedule_maintenance
from photo_report import (
    PHOTO_BORDER_PT, PhotoReference, PhotoReportOptions, WORD_VOLUME_PHOTO_LIMIT, _publish_volume_directory, draw_pdf_photo,
    append_word_photo_rows, fit_photo_heading, plan_photo_pages, prepare_print_photos,
    selected_stage_numbers, word_photo_inserter,
)
from plot_rendering import PLOT_RENDER_LOCK, new_figure
from report_language import report_text
from report_word_headings import LINE as WORD_HEADING_LINE, balanced_heading
from track_types import report_stage_title


@dataclass(frozen=True)
class AdventureReportOptions:
    summary: SummaryOptions
    table: bool = True
    photos: bool = False
    unassigned_photos: bool = False
    density: int = 8
    photo_dpi: int = 200
    document_dpi: int = 200
    map_dpi: int = 600
    page_numbers: bool = True
    stage_header: bool = True
    adventure_header: bool = False
    overview_profile: bool = True
    statistics: bool = True
    information: bool = True
    split_large_files: str = "ask"
    include_date_chapters: bool = False
    diary: object = None
    diary_sections: tuple = ()
    diary_date_anchors: tuple = ()


@dataclass(frozen=True)
class ReportTrack:
    nr: int
    report_stage: int | None
    track_id: str
    name: str
    date: object = None


def select_report_content(tracks, sections, scope, selected=(), stage_text="", *, unassigned=False, estimate=False,
                          known_stage_numbers=(), include_date_chapters=False):
    """Apply one selection, preserving source table order and authored photo order."""
    shown = tuple(track for track in tracks if not track.hidden)
    numbers = {track.stage_number for track in shown if track.stage_number is not None}
    numbers.update(section.number for section in sections if section.number is not None)
    numbers.update(known_stage_numbers)
    wanted = selected_stage_numbers(stage_text, numbers)
    selected = set(selected)
    if scope == "stages":
        chosen = tuple(track for track in shown if track.stage_number in wanted)
    elif scope == "selected":
        chosen = tuple(track for track in shown if track.nr in selected)
    else:
        chosen = shown
    by_id = {track.nr: track for track in tracks}
    chosen_ids = {track.nr for track in chosen}
    filtered = []
    for section in sections:
        refs = []
        for ref in section.photos:
            if ref.track_id in by_id:
                include = ref.track_id in chosen_ids
            elif len(section.track_ids) == 1 and section.track_ids[0] in by_id:
                include = section.track_ids[0] in chosen_ids
            elif not tracks:
                include = not (ref.track_hidden or section.hidden) and (
                    scope in {"all", "visible"} or (scope == "stages" and section.number in wanted)
                    or section.independent_date and include_date_chapters)
            elif section.independent_date:
                include = not (ref.track_hidden or section.hidden) and (
                    scope in {"all", "visible"} or include_date_chapters)
            elif estimate and len(section.track_ids) > 1:
                # Legacy shared photo runs are assigned precisely only after approval.
                include = bool(chosen_ids.intersection(section.track_ids)) or (
                    unassigned and scope in {"all", "visible"} and not section.hidden)
            else:
                include = unassigned and scope in {"all", "visible"} and not (ref.track_hidden or section.hidden)
            if include:
                refs.append(ref)
        if refs:
            filtered.append(replace(section, photos=tuple(refs)))
    return chosen, tuple(filtered)


@dataclass(frozen=True)
class ReportBlock:
    kind: str
    title: str = ""
    track_id: int | None = None
    stage_key: tuple | None = None
    photos: tuple = ()
    heading: bool = True
    stage_header: str = ""
    diary_sections: tuple = ()
    date_chapter: bool = False
    original_diary_heading: bool = False
    enlarge_diary_pictures: bool = False
    combined_date_heading: bool = False


def report_date_placements(tracks, sections, diary_days, anchors):
    """Resolve where date chapters start without sorting the tracks or DAT blocks."""
    identities = {track.nr for track in tracks}
    destinations = {}
    for section in sections:
        if section.independent_date and (day := _report_day(section.date)) is not None:
            destinations.setdefault(day, section.before_track if section.before_track in identities else None)
    diary_days = tuple(diary_days)
    for day in dict.fromkeys((*[day for day in anchors if day in diary_days], *diary_days)):
        if day in destinations:
            continue
        preferred = anchors.get(day)
        destination = preferred[1] if preferred and preferred[0] in {"track", "track-entry"} and preferred[1] in identities else next(
            (t.nr for t in tracks if preferred is not None and preferred == (
                ("stage", t.report_stage) if t.report_stage is not None else ("track", t.nr))), None)
        if destination is None and (day not in anchors or preferred is not None):
            destination = next((t.nr for t in tracks
                                if (d := _report_day(getattr(t, "date", None))) and d >= day), None)
        destinations[day] = destination
    return destinations


def report_blocks(snapshot, options, sections, ordered_tracks=None):
    """Plan content without opening files. Each photo occurrence is emitted once."""
    summary = options.summary
    language = summary.language
    lead = []
    diary = dict(options.diary_sections)
    if preface := diary.pop(("diary-preface",), ()):
        lead.append(ReportBlock("diary", heading=False, diary_sections=preface))
    if options.table:
        lead.append(ReportBlock("table"))
    if summary.include_overview:
        lead.append(ReportBlock("overview", report_text(language, "Overview Map")))
    tracks = snapshot.tracks if ordered_tracks is None else ordered_tracks
    by_id = {track.nr: track for track in tracks}
    grouped = {track.nr: [] for track in tracks}
    standalone, dated, emitted = [], {}, set()
    for section in sections:
        day = _report_day(section.date)
        if section.independent_date and day is not None:
            dated.setdefault(day, []).append(section)
            continue
        buckets = {}
        for photo in section.photos:
            identity = (photo if isinstance(photo, PhotoReference) else photo.reference).track_id
            if identity is None:
                legacy = tuple(nr for nr in section.track_ids if nr in by_id)
                identity = legacy[0] if len(legacy) == 1 and len(section.track_ids) == 1 else None
            buckets.setdefault(identity, []).append(photo)
        for identity, photos in buckets.items():
            subset = replace(section, photos=tuple(photos))
            if identity in grouped:
                grouped[identity].append(subset)
            else:
                standalone.append(subset)

    def diary_block(key, title, *, heading, track_id=None, date_chapter=False, original_heading=False,
                    stage_key=None, combined_date_heading=False):
        entries = diary.get(key)
        if entries and key not in emitted:
            emitted.add(key)
            lead.append(ReportBlock("diary", title, track_id, stage_key or key, heading=heading, stage_header=title,
                                    diary_sections=entries, date_chapter=date_chapter,
                                    original_diary_heading=original_heading,
                                    combined_date_heading=combined_date_heading))
            return True
        return False

    def date_blocks(day):
        from report_diary import date_label, dated_photo_chapter_title

        key = ("date", day)
        title = date_label(day, language)
        batches = dated.pop(day, ())
        entries = diary.get(key)
        combined_heading = bool(entries and batches)
        original_heading = bool(entries and not combined_heading)
        if original_heading:
            title = entries[0].display_title
        elif combined_heading:
            title = dated_photo_chapter_title(day, entries[0], language)
        has_diary = diary_block(key, title, heading=not original_heading, date_chapter=True,
                                original_heading=original_heading, combined_date_heading=combined_heading)
        if batches:
            combined = replace(batches[0], kind="date", number=None, name="",
                               photos=tuple(p for batch in batches for p in batch.photos))
            lead.append(ReportBlock("photos", title, stage_key=key, photos=(combined,), heading=not has_diary,
                                    stage_header=title, date_chapter=True))

    before = {}
    for day, anchor in report_date_placements(tracks, sections, (key[1] for key in diary if key[0] == "date"),
                                            dict(options.diary_date_anchors)).items():
        if anchor is not None:
            before.setdefault(anchor, []).append(day)
    for track in tracks:
        for day in before.get(track.nr, ()):
            date_blocks(day)
        name = report_name(track.name, summary.name_prefix)
        title = report_stage_title(name, track.report_stage, track.track_id, label=report_text(language, "Stage"))
        key = ("stage", track.report_stage) if track.report_stage is not None else ("track", track.nr)
        if summary.include_track_maps:
            lead.append(ReportBlock("track", title, track.nr, key, stage_header=title))
        track_key = ("track", track.nr)
        has_diary = diary_block(key, title, heading=not summary.include_track_maps, track_id=track.nr)
        if track_key != key:
            has_diary |= diary_block(track_key, title, heading=not (summary.include_track_maps or has_diary),
                                     track_id=track.nr, stage_key=key)
        if grouped[track.nr]:
            # Rows from separate control blocks of this track keep their relative order.
            first = grouped[track.nr][0]
            merged = replace(first, photos=tuple(photo for section in grouped[track.nr] for photo in section.photos))
            lead.append(ReportBlock("photos", title, track.nr, key, (merged,),
                                    not summary.include_track_maps and not has_diary, title))
        if not (summary.include_track_maps or has_diary or grouped[track.nr]) and any(
                move in diary for move in (("diary-before", ("track-entry", track.nr)),
                                          ("diary-after", ("track-entry", track.nr)))):
            lead.append(ReportBlock("anchor", track_id=track.nr, stage_key=key))
    for day in tuple(dated) + tuple(key[1] for key in diary if key[0] == "date" and key not in emitted and key[1] not in dated):
        date_blocks(day)
    for section in standalone:
        if not tracks:
            title = section.label(language)
            lead.append(ReportBlock("photos", title, stage_key=("stage", section.number) if section.number is not None
                                    else ("photos", section.key), photos=(section,),
                                    stage_header=title if section.number is not None or section.track_ids else ""))
            continue
        dated = replace(section, kind="date", number=None, name="")
        label = f"{report_text(language, 'Unassigned photos')}: {dated.label(language)}"
        lead.append(ReportBlock("photos", label, stage_key=("photos", section.key), photos=(dated,)))
    if any(key[0].startswith("diary-") for key in diary):
        contents = [block for block in lead if block.kind in {"table", "overview"} or
                    block.diary_sections and block.diary_sections[0].is_preface]
        body = lead[len(contents):]
        bounds = {}
        for i, block in enumerate(body):
            if block.stage_key not in bounds:
                bounds[block.stage_key] = i, i + 1
            elif body[i - 1].stage_key == block.stage_key and bounds[block.stage_key][1] == i:
                bounds[block.stage_key] = bounds[block.stage_key][0], i + 1
            if block.track_id is not None:
                key = ("track-entry", block.track_id)
                bounds[key] = (bounds.get(key, (i, i))[0], i + 1)
        inserts = {}
        for key, entries in diary.items():
            if not key[0].startswith("diary-") or not entries:
                continue
            anchor = key[1] if len(key) > 1 else None
            side = int(key[0] in {"diary-after", "diary-end"})
            position = bounds.get(anchor, (0, len(body)))[side]
            inserts.setdefault(position, []).append(ReportBlock(
                "diary", stage_key=anchor, heading=False, diary_sections=entries))
        for i, block in enumerate(body):
            contents.extend(inserts.get(i, ()))
            if block.kind != "anchor":
                contents.append(block)
        contents.extend(inserts.get(len(body), ()))
        return tuple(contents)
    return tuple(lead)


def _report_day(value):
    if isinstance(value, date):
        if getattr(value, "tzinfo", None) is not None:
            value = value.astimezone()
        return value.date() if hasattr(value, "date") else value
    value = str(value or "").rsplit(",", 1)[-1].strip()
    try:
        return date.fromisoformat(value)
    except ValueError:
        from GetGeoLocations import parse_german_date_label
        return parse_german_date_label(value)


def adventure_volumes(blocks):
    """Pack in table order; never cut a stage's content between volumes."""
    last = {block.stage_key: i for i, block in enumerate(blocks) if block.stage_key is not None}
    volumes, current, running = [], [], 0
    index = 0
    while index < len(blocks):
        start = index
        end = index
        while index <= end:
            end = max(end, last.get(blocks[index].stage_key, index))
            index += 1
        batch = blocks[start:index]
        count = sum(len(section.photos) for block in batch for section in block.photos)
        if running and running + count > WORD_VOLUME_PHOTO_LIMIT:
            volumes.append(tuple(current))
            current, running = [], 0
        current.extend(batch)
        running += count
    if current:
        volumes.append(tuple(current))
    return tuple(volumes)


def eligible_word_volumes(options, blocks):
    if options.summary.output_format != "docx" or options.split_large_files == "never":
        return ()
    if sum(len(section.photos) for block in blocks for section in block.photos) <= WORD_VOLUME_PHOTO_LIMIT:
        return ()
    volumes = adventure_volumes(blocks)
    return volumes if len(volumes) > 1 else ()


def checkpoint_phase_enabled(options, parameters):
    from gpx_pdf_summary import pdf_report_parameters

    flags = pdf_report_parameters(parameters, options.summary)
    return (options.summary.include_track_maps and options.information and flags["pdf.checkpoints"]
            and (flags["pdf.checkpoint_places"] or flags["pdf.checkpoint_weather"]))


def _header_parts(options, title, stage):
    return (title if options.adventure_header else "",
            stage if options.stage_header else "")


def _prepared_blocks(blocks, snapshot, options, cancel, progress=None):
    photo_options = PhotoReportOptions(snapshot.title, options.density, options.summary.orientation,
                                       options.summary.language, output_format=options.summary.output_format,
                                       dpi=options.photo_dpi)
    prepared = []
    for block in blocks:
        check_cancelled(cancel)
        if block.kind == "photos":
            heading_height = 26 if block.heading else 0
            if block.heading and photo_options.output_format == "docx":
                heading_height = WORD_HEADING_LINE * len(balanced_heading(block.title, photo_options.size[0] - 2 * PAGE_SIDE))
            # Use ordinary sizes as the baseline for the final page-saving pass.
            pages = plan_photo_pages(block.photos, photo_options, cancel, heading_height=heading_height,
                                     allow_extra_photos=False)
            photo_total = sum(len(section.photos) for section in block.photos)
            laid_out = 0
            for page in pages:
                prepared.append((block, page))
                laid_out += len(page.placements)
                if progress is not None:
                    progress.phase_detail(laid_out, photo_total, f"{block.title}: {laid_out:,}/{photo_total:,} photos laid out")
            if progress is not None:
                progress.advance_phase()
        else:
            prepared.append((block, None))
    photographed = {block.track_id for block, page in prepared if block.kind == "photos" and page.placements}
    return tuple((replace(block, enlarge_diary_pictures=True), page)
                 if block.kind == "diary" and block.track_id is not None and block.track_id not in photographed
                 else (block, page) for block, page in prepared)


def prepare_report_print_images(sections, snapshot, options, ordered, cache, cancel, progress):
    # Use the same page layout and DPI the final writer will use. If a photo
    # fails to decode, only the surviving photos are reflowed before writing.
    blocks = report_blocks(snapshot, options, sections, ordered_tracks=ordered)
    plan = _prepared_blocks(blocks, snapshot, options, cancel)
    pages = (page for _, page in plan if page is not None)
    return prepare_print_photos(sections, pages, options.photo_dpi, options.summary.output_format,
                                cache, cancel, progress)


def _named_tracks(renderer, block):
    if block.kind == "overview":
        return renderer.tracks
    return (renderer.report_tracks_by_nr[block.track_id],)


def _word_header(section, options, title, stage="", *, opening=False):
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
    from docx.shared import Pt

    left, right = _header_parts(options, title, stage)
    if opening:
        left = title
        section.different_first_page_header_footer = True
        header = section.first_page_header
    else:
        header = section.header
    header.is_linked_to_previous = False
    section.header_distance = Pt(11)
    line = header.paragraphs[0]
    line.paragraph_format.space_before = line.paragraph_format.space_after = Pt(0)
    line.paragraph_format.line_spacing = Pt(10)
    width = (section.page_width - section.left_margin - section.right_margin) / 12700
    if left and right:
        line.paragraph_format.tab_stops.add_tab_stop(Pt(width), WD_TAB_ALIGNMENT.RIGHT)
        value = fit_photo_heading(left, width * .40, 8) + "\t" + fit_photo_heading(right, width * .56, 8)
    elif right:
        line.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        value = fit_photo_heading(right, width, 8)
    else:
        value = fit_photo_heading(left, width, 8)
    if value:
        line.add_run(value).font.size = Pt(8)
    if opening and options.page_numbers:
        from copy import deepcopy
        section.first_page_footer.is_linked_to_previous = False
        footer = section.first_page_footer.paragraphs[0]
        footer.alignment = section.footer.paragraphs[0].alignment
        footer._p.append(deepcopy(section.footer.paragraphs[0]._p.xpath(".//w:fldSimple")[0]))


def _append_word_map(document, section, renderer, block, cancel):
    from gpx_word_summary import _map_heading, _map_images, _statistics, _track_details

    tracks = _named_tracks(renderer, block)
    with PLOT_RENDER_LOCK:
        figure = new_figure(figsize=renderer.report_page_inches(), dpi=renderer.pdf_document_dpi)
        try:
            if block.kind == "overview":
                page = renderer.overview_page(tracks, figure, word=True)
                _map_heading(document, section, page)
                _statistics(document, section, page.panel)
            else:
                page = renderer.track_page(tracks[0], figure, word=True)
                _track_details(document, section, page, cancel, new_page=False, track=tracks[0])
        finally:
            figure.clear()
    _map_images(document, section, renderer, block.kind, tracks, block.title, cancel, page=page)
    return page.panel.has_weather


def _photo_run(plan, start):
    """Keep row keys distinct when combining the original photo-page batches."""
    from itertools import groupby

    block = plan[start][0]
    placements = []
    end = start
    while end < len(plan) and plan[end][0] is block:
        for _, group in groupby(plan[end][1].placements, key=lambda p: p.y):
            row_key = len(placements)
            placements.extend(replace(p, y=row_key) for p in group)
        end += 1
    return tuple(placements), end


def _photo_follows_diary(diary, photos):
    return (diary is not None and diary.kind == "diary" and photos.kind == "photos"
            and photos.stage_key is not None and photos.stage_key == diary.stage_key
            and photos.track_id == diary.track_id)


def _word_photo_run(plan, start, section, occupied, options, title, *, appendix=False, follows_diary=False, cancel=None):
    from report_diary_images import DIARY_LINE
    from report_page_flow import Flow, plan_photo_flow

    if occupied is None and not follows_diary:
        return None
    block = plan[start][0]
    placements, end = _photo_run(plan, start)
    section_break = (appendix if end == len(plan) else
                     _header_parts(options, title, block.stage_header) !=
                     _header_parts(options, title, plan[end][0].stage_header))
    available = (section.page_height - section.top_margin - section.bottom_margin) / 12700
    if occupied is None:
        # A full diary page is the conservative case. Plan the remaining
        # photo pages without forcing Word to start the first row there.
        occupied = available, available - 3
    return plan_photo_flow(placements, (section.page_width - section.left_margin - section.right_margin) / 12700,
                           Flow(available - 3, occupied[1]), options.density, left=section.left_margin.pt, top=0.,
                           gutter=2 * PHOTO_BORDER_PT, word=True, section_break=section_break,
                           optimistic=Flow(available, occupied[0]), diary_gap=DIARY_LINE if follows_diary else 0.,
                           cancel=cancel)


def _write_word(path, plan, snapshot, options, renderer, cancel, progress, *, volume=1):
    from docx.enum.section import WD_SECTION_START
    from docx.shared import Pt
    from docx.text.paragraph import Paragraph
    from gpx_word_summary import report_document, _hyperlink, _mark_track_page_end, _section_heading, _summary_table
    from report_diary_images import DIARY_LINE
    from report_diary_word import append_diary, mark_chapter, mark_date_title_owner, mark_insertion
    from report_page_flow import photo_flow_rank, word_diary_bounds
    from report_preface import blank_preface, save_word_with_preface
    from report_word_contents import ensure_word_contents

    document, section = report_document(snapshot.title, options.summary.language, options.summary.orientation,
                                        "Adventure report", page_numbers=options.page_numbers)
    has_weather = False
    diary_warnings = set()
    previous_header = None
    previous_block = None
    diary_flow = []
    native_preface = ()
    photo_flow_written = False
    photo_layouts = {}
    map_indexes = _map_indexes(plan)
    with TemporaryDirectory(prefix="mycamino-report-photos-") as directory:
        insert = word_photo_inserter(directory, options.photo_dpi, cancel)
        for index, (block, page) in enumerate(plan):
            check_cancelled(cancel)
            current_header = _header_parts(options, snapshot.title, block.stage_header)
            new_section = index > 0 and current_header != previous_header
            if not index or new_section:
                if index:
                    section = document.add_section(WD_SECTION_START.NEW_PAGE)
                    section.different_first_page_header_footer = False
                _word_header(section, options, snapshot.title, block.stage_header)
            follows_diary = _photo_follows_diary(previous_block, block)
            continued_photos = previous_block is block
            photo_continuation = block.kind == "photos" and (continued_photos or follows_diary)
            needs_break = (index > 0 and current_header == previous_header and block.kind != "table"
                           and not photo_continuation)
            previous_header = current_header
            previous_block = block
            body = document.element.body
            previous_element = body[-2] if len(body) > 1 else None
            _block_progress(progress, map_indexes, block, volume=volume)
            if (index == 0 and volume == 1 and block.kind != "table"
                    and not (block.diary_sections and block.diary_sections[0].is_preface)
                    and not options.adventure_header):
                _word_header(section, options, snapshot.title, block.stage_header, opening=True)
            if block.kind == "table":
                _section_heading(document, section, report_text(options.summary.language, "Track Table"))
                with PLOT_RENDER_LOCK:
                    _summary_table(document, section, snapshot, cancel)
            elif block.kind == "photos":
                if continued_photos and photo_flow_written:
                    progress.finish_unit()
                    continue
                photo_flow = None
                heading_lines = None
                if page.first and block.heading:
                    width = (section.page_width - section.left_margin - section.right_margin) / 12700
                    heading_lines = balanced_heading(block.title, width)
                if not continued_photos:
                    occupied = None
                    if follows_diary and not new_section and diary_flow:
                        occupied = diary_flow[0]
                    elif (new_section or needs_break or not index and block.heading) and page.first:
                        heading_height = WORD_HEADING_LINE * len(heading_lines or ())
                        occupied = ((heading_height, heading_height + 4) if heading_height
                                    else (1., 3.) if needs_break else (0., 0.))
                    if occupied not in photo_layouts:
                        photo_layouts[occupied] = _word_photo_run(plan, index, section, occupied, options, snapshot.title,
                                                                 appendix=has_weather,
                                                                 follows_diary=follows_diary and not new_section,
                                                                 cancel=cancel)
                    photo_flow = photo_layouts.pop(occupied)
                    photo_flow_written = photo_flow is not None
                if heading_lines is not None:
                    heading = _section_heading(document, section, lines=heading_lines)
                    heading.paragraph_format.space_before = heading.paragraph_format.space_after = Pt(0)
                    mark_chapter(heading, block.stage_key, block.track_id)
                if needs_break and not (page.first and block.heading):
                    paragraph = document.add_paragraph()
                    paragraph.paragraph_format.space_before = paragraph.paragraph_format.space_after = Pt(0)
                    paragraph.paragraph_format.line_spacing = Pt(1)
                    paragraph.paragraph_format.keep_with_next = True
                joined_next_page = photo_flow is not None and photo_flow.joined_lead and bool(diary_flow)
                if follows_diary and not new_section and page.first and not joined_next_page:
                    from report_diary_word import separate_word_photos

                    separate_word_photos(document, DIARY_LINE)
                photo_pages = photo_flow.pages if photo_flow is not None else (page.placements,)
                first_row = page.first
                for photo_page, placements in enumerate(photo_pages):
                    if not placements:
                        continue
                    if (photo_flow is not None and photo_page > 0
                            and (photo_flow.word_breaks and not first_row or first_row and joined_next_page)):
                        spacer = document.add_paragraph()
                        spacer.paragraph_format.page_break_before = True
                        spacer.paragraph_format.keep_with_next = True
                        spacer.paragraph_format.line_spacing = Pt(1)
                        spacer.paragraph_format.space_before = spacer.paragraph_format.space_after = Pt(0)
                    append_word_photo_rows(
                        document, section, placements, insert,
                        on_first=(lambda paragraph: mark_insertion(paragraph, block.stage_key, block.track_id))
                        if first_row else None,
                    )
                    first_row = False
            elif block.kind == "diary":
                if block.diary_sections[0].is_preface:
                    native_preface = block.diary_sections
                    blank_preface(document, native_preface)
                    progress.finish_unit()
                    continue
                diary_flow.clear()
                photo_layouts.clear()
                next_block = plan[index + 1][0] if index + 1 < len(plan) else None
                measure = ((needs_break or new_section) and next_block is not None and _photo_follows_diary(block, next_block)
                           and current_header == _header_parts(options, snapshot.title, next_block.stage_header))

                def photo_rank(flow):
                    available = (section.page_height - section.top_margin - section.bottom_margin) / 12700
                    occupied = word_diary_bounds(flow, available)
                    if occupied not in photo_layouts:
                        photo_layouts[occupied] = _word_photo_run(plan, index + 1, section, occupied, options,
                                                                 snapshot.title, appendix=has_weather,
                                                                 follows_diary=True, cancel=cancel)
                    result = photo_layouts[occupied]
                    if result is None:
                        return flow.score[0] + max_photo_pages, 0, 0., True, flow.score[1]
                    pages, *quality = photo_flow_rank(result)
                    return pages + len(flow.closed), *quality

                max_photo_pages = 1 + len(plan)
                if block.heading:
                    heading = _section_heading(document, section, block.title)
                    mark_chapter(heading, block.stage_key, block.track_id)
                    if block.combined_date_heading:
                        mark_date_title_owner(heading, block.diary_sections[0].uid)
                first = append_diary(document, section, options.diary, block.diary_sections, cancel, diary_warnings,
                                     chapter_date=block.stage_key[1] if block.original_diary_heading else None,
                                     enlarge_pictures=block.enlarge_diary_pictures,
                                     chapter_title=block.title if block.heading else "",
                                     measure_flow=diary_flow.append if measure else None,
                                     balance=True, photo_rank=photo_rank if measure else None,
                                     suppress_first_heading=block.combined_date_heading)
                if first is not None and not (block.original_diary_heading or block.combined_date_heading):
                    mark_insertion(first, block.stage_key, block.track_id)
                for key in tuple(photo_layouts):
                    if key != (diary_flow[0] if diary_flow else None):
                        del photo_layouts[key]
            else:
                has_weather |= _append_word_map(document, section, renderer, block, cancel)
                if block.kind == "track":
                    _mark_track_page_end(document, block.track_id)
            if needs_break:
                Paragraph(previous_element.getnext(), document._body).paragraph_format.page_break_before = True
            progress.finish_unit()
        if has_weather:
            check_cancelled(cancel)
            section = document.add_section(WD_SECTION_START.NEW_PAGE)
            section.different_first_page_header_footer = False
            _word_header(section, options, snapshot.title)
            language = options.summary.language
            _section_heading(document, section, report_text(language, "Sources and licences"))
            for value, url in weather_credit_lines(language):
                paragraph = document.add_paragraph()
                if url:
                    _hyperlink(paragraph, value, url)
                else:
                    paragraph.add_run(value)
        check_cancelled(cancel)
        progress(f"Saving Word volume {volume}...")
        if native_preface:
            draft = Path(directory) / "report.docx"
            document.save(draft)
            save_word_with_preface(path, draft, options.diary, native_preface, snapshot.title,
                                   options.summary.language, cancel)
        else:
            ensure_word_contents(document.element.body, document.styles.element, document.settings.element,
                                 options.summary.language, fallback_title=snapshot.title)
            document.save(path)
    if diary_warnings:
        progress.add_warnings(diary_warnings)


def _block_progress(progress, map_indexes, block, *, volume=None):
    if block.kind in {"overview", "track"}:
        progress.start_map(map_indexes[(block.kind, block.track_id)], len(map_indexes), block.title)
    else:
        where = f"Word volume {volume}: " if volume is not None else ""
        progress.update(map_index=0, message=where + (block.title or "Writing the summary table..."))


def _map_indexes(plan):
    return {(block.kind, block.track_id): index for index, block in enumerate(
        (block for block, _ in plan if block.kind in {"overview", "track"}), 1)}


def _write_pdf(path, plan, snapshot, options, renderer, cancel, progress):
    import objc
    import Quartz as q
    from Foundation import NSData, NSURL
    from report_diary_images import DIARY_LINE
    from report_page_flow import Flow, PhotoFlow, photo_flow_rank, plan_photo_flow

    width, height = PhotoReportOptions("", orientation=options.summary.orientation).size
    weather = False
    number = 0
    diary_warnings = set()
    map_indexes = _map_indexes(plan)
    with objc.autorelease_pool():
        context = q.CGPDFContextCreateWithURL(NSURL.fileURLWithPath_(str(path)), q.CGRectMake(0, 0, width, height),
                                             {q.kCGPDFContextTitle: snapshot.title, q.kCGPDFContextCreator: "myCamino"})
        if context is None:
            raise OSError("Could not create the PDF file.")

        def append(figure, stage="", photos=(), *, opening_title=True, dpi=None, links=(), diary_text=()):
            nonlocal number
            check_cancelled(cancel)
            try:
                number += 1
                left, right = _header_parts(options, snapshot.title, stage)
                if number == 1 and opening_title and not left:
                    left = snapshot.title
                title_size = 11 if number == 1 and opening_title and not options.adventure_header else 8
                margin = PAGE_SIDE / width
                usable = width - 2 * PAGE_SIDE
                if left:
                    figure.text(margin, 1 - 14 / height,
                                fit_photo_heading(left, usable * (.40 if right else 1), title_size),
                                fontsize=title_size, va="top", parse_math=False)
                if right:
                    figure.text(1-margin, 1 - 14 / height, fit_photo_heading(right, usable * (.56 if left else 1), 8),
                                fontsize=8, va="top", ha="right", parse_math=False)
                if options.page_numbers:
                    figure.text(.5, 16 / height, str(number), fontsize=9, ha="center")
                buffer = BytesIO()
                with PLOT_RENDER_LOCK:
                    figure.savefig(buffer, format="pdf", dpi=dpi or options.document_dpi, transparent=True)
                with objc.autorelease_pool():
                    provider = q.CGDataProviderCreateWithCFData(buffer.getvalue())
                    layer = q.CGPDFDocumentCreateWithProvider(provider)
                    if layer is None:
                        raise ValueError("Could not render a report page.")
                    q.CGContextBeginPage(context, None)
                    q.CGContextDrawPDFPage(context, q.CGPDFDocumentGetPage(layer, 1))
                    if diary_text:
                        from report_diary_pdf import draw_diary_text
                        draw_diary_text(context, diary_text)
                    for url, bounds in links:
                        q.CGPDFContextSetURLForRect(context, NSURL.URLWithString_(url), q.CGRectMake(*bounds))
                    for placement in photos:
                        check_cancelled(cancel)
                        draw_pdf_photo(context, height, placement, options.photo_dpi)
                    q.CGContextEndPage(context)
            finally:
                figure.clear()

        try:
            consumed = 0
            for index, (block, page) in enumerate(plan):
                check_cancelled(cancel)
                _block_progress(progress, map_indexes, block)
                if index < consumed:
                    progress.finish_unit()
                    continue
                if block.kind == "table":
                    for figure in table_figures(snapshot, repeated_title=False, page_numbers=False):
                        append(figure, opening_title=False)
                elif block.kind == "photos":
                    placements, consumed = _photo_run(plan, index)
                    flow = plan_photo_flow(placements, width - 2 * PAGE_SIDE,
                                           Flow(height - 2 * PAGE_VERTICAL, 26. if block.heading else 0.),
                                           options.density, left=PAGE_SIDE, top=PAGE_VERTICAL,
                                           gutter=2 * PHOTO_BORDER_PT, cancel=cancel)
                    pages = flow.pages if flow is not None else tuple(p.placements for _, p in plan[index:consumed])
                    for j, photos in enumerate(pages):
                        figure = new_figure(figsize=(width/72, height/72))
                        if block.heading and j == 0:
                            title = fit_photo_heading(block.title, width - 2 * PAGE_SIDE - 8, 15, "bold")
                            figure.text(PAGE_SIDE/width, 1 - PAGE_VERTICAL/height, title,
                                        fontsize=15, color="#173b5e", weight="bold", va="top", parse_math=False)
                        append(figure, block.stage_header, photos)
                elif block.kind == "diary":
                    from report_diary_pdf import diary_pdf_pages
                    if block.diary_sections[0].is_preface:
                        from report_preface import render_preface_pdf

                        with TemporaryDirectory(prefix="mycamino-preface-") as directory:
                            source = render_preface_pdf(options.diary, block.diary_sections, directory, cancel, diary_warnings)
                            original = q.CGPDFDocumentCreateWithURL(NSURL.fileURLWithPath_(str(source))) if source else None
                            if original is not None and (count := q.CGPDFDocumentGetNumberOfPages(original)):
                                for i in range(1, count + 1):
                                    check_cancelled(cancel)
                                    page = q.CGPDFDocumentGetPage(original, i)
                                    rect = q.CGPDFPageGetBoxRect(page, q.kCGPDFMediaBox)
                                    box = pack("=4d", rect.origin.x, rect.origin.y, rect.size.width, rect.size.height)
                                    q.CGPDFContextBeginPage(context, {
                                        q.kCGPDFContextMediaBox: NSData.dataWithBytes_length_(box, len(box))})
                                    q.CGContextDrawPDFPage(context, page)
                                    q.CGPDFContextEndPage(context)
                                number += count
                                progress.finish_unit()
                                continue
                            if source is not None:
                                diary_warnings.add("The rendered front matter could not be opened. "
                                                   "The PDF uses the standard diary layout.")

                    together = index + 1 < len(plan) and _photo_follows_diary(block, plan[index+1][0])
                    if together:
                        placements, consumed = _photo_run(plan, index + 1)
                        layouts = {}

                        def trailing_photos(state):
                            if state not in layouts:
                                result = plan_photo_flow(placements, width - 2 * PAGE_SIDE, state, options.density,
                                                         left=PAGE_SIDE, top=PAGE_VERTICAL,
                                                         gutter=2 * PHOTO_BORDER_PT, diary_gap=DIARY_LINE, cancel=cancel)
                                if result is None:
                                    # Preserve the original photo pages if a row
                                    # cannot fit the replanned page geometry.
                                    remainder = tuple(p.placements for _, p in plan[index+1:consumed])
                                    result = PhotoFlow(((), *remainder), 1.,
                                                       Flow(state.capacity, state.capacity,
                                                            (*state.closed, state.used,
                                                             *(state.capacity for _ in remainder[1:]))))
                                layouts[state] = result
                            return layouts[state]

                        def rank(state):
                            return photo_flow_rank(trailing_photos(state))

                    for result in diary_pdf_pages(options.diary, block.diary_sections, width, height,
                                                  options.document_dpi, cancel, diary_warnings,
                                                  chapter_title=block.title if block.heading else "",
                                                  original_chapter_heading=block.original_diary_heading,
                                                  suppress_first_heading=block.combined_date_heading,
                                                  balance=True, plan_photos=trailing_photos if together else None,
                                                  photo_rank=rank if together else None):
                        figure, text_lines, *photos = result
                        append(figure, block.stage_header, photos[0] if photos else (), diary_text=text_lines)
                else:
                    tracks = _named_tracks(renderer, block)
                    layout = None
                    if block.kind == "track":
                        figure = new_figure(figsize=renderer.report_page_inches(), dpi=options.document_dpi)
                        layout = renderer.track_page(tracks[0], figure)
                        weather |= layout.panel.has_weather
                        figure.clear()
                    figure = renderer.map_figure(block.kind, tracks, block.title, page_layout=layout)
                    if figure is not None:
                        append(figure, block.stage_header, dpi=options.map_dpi)
                progress.finish_unit()
            if weather:
                links = tuple((url, (PAGE_SIDE, height - 79 - 16 * index, 100, 14))
                              for index, (_, url) in enumerate(weather_credit_lines(renderer.language)) if url)
                append(weather_credit_figure(renderer.report_page_inches(), renderer.language), links=links)
        finally:
            q.CGPDFContextClose(context)
    if diary_warnings:
        progress.add_warnings(diary_warnings)


def report_destination_signature(path):
    try:
        stat = Path(path).stat()
    except FileNotFoundError:
        return None
    return stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size


_UNCHECKED_DESTINATION = object()


def export_adventure_report(path, snapshot, options, volumes, renderer, cancel, progress, *, split=False,
                            expected_destination=_UNCHECKED_DESTINATION):
    path = Path(path)
    if (split or len(volumes) > 1) and options.summary.output_format != "docx":
        raise ValueError("Only Word reports can be split into volumes.")
    photo_blocks = sum(block.kind == "photos" for volume in volumes for block in volume)
    if photo_blocks:
        progress.start_phase("Planning photo pages", photo_blocks, "Laying out photos by stage")
    else:
        progress.skip_phase("Planning photo pages")
    plans = tuple(_prepared_blocks(volume, snapshot, options, cancel, progress) for volume in volumes)
    plans = tuple(plan for plan in plans if plan)
    if not plans:
        raise ValueError("There is no selected content to export.")
    root = renderer.tile_cache_dir if renderer is not None else None
    try:
        with cache_in_use(root) if root is not None else nullcontext():
            if renderer is not None:
                renderer.pdf_document_dpi = options.document_dpi
                renderer.pdf_map_dpi = options.map_dpi
                renderer.word_map_output_dpi = options.map_dpi
                renderer.overview_elevation_profile = options.overview_profile
                renderer.project_parameters["pdf.track_statistics"] = options.statistics
                renderer.project_parameters["pdf.track_info"] = options.information
                renderer.report_tracks_by_nr = {track.nr: track for track in renderer.tracks}
                renderer.prepare_checkpoint_data()
            progress.start_phase("Writing report", sum(map(len, plans)) + 1, "Preparing pages")
            if len(plans) == 1 and not split:
                with atomic_report_output(path, cancel) as temporary:
                    writer = _write_word if options.summary.output_format == "docx" else _write_pdf
                    writer(temporary, plans[0], snapshot, options, renderer, cancel, progress)
                    progress.saving()
                    if (expected_destination is not _UNCHECKED_DESTINATION
                            and report_destination_signature(path) != expected_destination):
                        raise ValueError("The output file changed during export. Nothing was replaced; start Export again to confirm the new destination.")
                result = path
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                names = tuple(f"{path.stem}-{i:02d}.docx" for i in range(1, len(plans) + 1))
                with TemporaryDirectory(prefix=".adventure-volumes-", dir=path.parent) as directory:
                    staging = Path(directory) / "complete"
                    staging.mkdir()
                    for index, (name, plan) in enumerate(zip(names, plans), 1):
                        _write_word(staging / name, plan, snapshot, options, renderer, cancel, progress, volume=index)
                    progress.saving()
                    destination = _publish_volume_directory(staging, path, cancel)
                result = tuple(destination / name for name in names)
    finally:
        if root is not None:
            schedule_maintenance(root)
    progress.saved()
    return result


def refresh_report_snapshots(renderer, options, cancel, progress):
    """Render the selected report views, then publish only after all succeed."""
    check_cancelled(cancel)
    jobs = renderer.map_jobs()
    store = renderer.map_snapshots
    if store is None or not jobs:
        raise ValueError("Select Geoapify report maps before refreshing snapshots.")
    renderer.cancel, renderer.progress = cancel, progress
    renderer.pdf_document_dpi = options.document_dpi
    renderer.pdf_map_dpi = renderer.word_map_output_dpi = options.map_dpi
    renderer.overview_elevation_profile = options.overview_profile
    renderer.project_parameters.update({"pdf.track_statistics": options.statistics, "pdf.track_info": options.information,
                                        "pdf.retrieve_checkpoint_data": False})
    renderer.prepare_checkpoint_data()
    store.directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".refresh-maps-", dir=store.directory.parent) as staging, cache_in_use(renderer.tile_cache_dir):
        renderer.snapshot_staging = staging
        renderer.map_pause_on_transfer_failure = True
        try:
            progress.start_phase("Writing report", len(jobs) + 1, "Refreshing map snapshots")
            for index, (mode, tracks, title) in enumerate(jobs, 1):
                check_cancelled(cancel)
                progress.start_map(index, len(jobs), title)
                figure = renderer.map_figure(mode, tracks, title, word=options.summary.output_format == "docx")
                if figure is not None:
                    figure.clear()
                progress.finish_unit()
            check_cancelled(cancel)
            progress.saving()
            store.install_refresh(staging)
        finally:
            renderer.snapshot_staging = None
    progress.saved()
    return len(jobs)
