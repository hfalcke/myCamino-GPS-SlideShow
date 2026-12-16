"""Measured, printable information panels and checkpoint overlays.

SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from matplotlib.font_manager import FontProperties
from matplotlib.patches import Rectangle

from gpx_pdf_details import (checkpoint_interval_speeds, checkpoint_time, compact_place_name,
                             compact_weather_text, coordinate_place)
from gpx_pdf_summary import REPORT_SECTION_TITLE_SIZE, WEATHER_SOURCE_NAME, WEATHER_SOURCE_URL, compact_number, summary_aggregates
from plot_metadata_utils import lonlat_to_web_mercator
from map_label_layout import measurement_renderer
from report_language import report_decimal, report_duration, report_heading_date, report_text, report_weather
from report_word_headings import fit_heading_with_details
from track_types import report_track_id
from track_symbols import draw_pdf_symbol
from weather_symbols import draw_weather_symbol, weather_condition_kind


BLUE = "#174f8a"
AMBER = "#ad6500"
PAGE_SIDE = 36
PAGE_VERTICAL = 36
PAGE_GAP = 7
PAGE_SLACK = 18  # Allow for differences in Word's line and picture spacing.
BODY_SIZE = 8.5
ROW_LINE = 10.5
TITLE_SIZE = REPORT_SECTION_TITLE_SIZE
TITLE_LINE = 18
STAT_LINE = 13
NOTE_LINE = 12
STAT_SYMBOL_SIZE = 10
STAT_SYMBOL_WIDTH = 18
AVG_PREFIX = "\N{LATIN CAPITAL LETTER O WITH STROKE} "
PROFILE_LABEL_SIZE = 7.5
PROFILE_RING_RADIUS = 5  # Includes the stroke of the outer break ring.
PROFILE_LABEL_PAD = 1
PROFILE_LABEL_GAP = 2
PROFILE_EDGE_PAD = 6
PROFILE_LEFT_INSET = 42
PROFILE_BOTTOM_INSET = 32
PROFILE_RIGHT_INSET = 36  # Space for the external scale bar and its label.
PROFILE_TRACK_INSETS = PROFILE_BOTTOM_INSET + 8


def _column_heading(column, language):
    label, unit = {"Track km": ("Dist.", "km"), "Avg km/h": ("Avg.", "km/h"),
                   "Mov km/h": ("Mov.", "km/h"), "Height m": ("Height", "m")}.get(column, (column, ""))
    return report_text(language, label) + ("\n" + unit if unit else "")


def track_statistics(track, journey_distance=None, previous_gap=None, *, language="en"):
    metrics = track.metrics
    items = []
    specs = (("length_km", "Length", "km"), ("speed_kmh", "Avg. speed", "km/h"),
             ("moving_speed_kmh", "Moving speed", "km/h"), ("ascent_m", "Ascent", "m"),
             ("descent_m", "Descent", "m"),
             ("distance_km", "Distance to anchor", "km"))
    duration = metrics.get("duration")
    if duration is not None:
        items.append(("Duration", report_duration(language, duration.total_seconds(), inline=True)))
    for key, label, unit in specs:
        value = metrics.get(key)
        if value is not None and math.isfinite(value):
            number = report_decimal(language, compact_number(value))
            items.append((label, f"{number} {unit}".strip()))
    if journey_distance is not None:
        items.append(("Journey distance", f"{report_decimal(language, compact_number(journey_distance))} km"))
    order = ("Length", "Duration", "Ascent", "Descent", "Avg. speed", "Moving speed", "Journey distance", "Distance to anchor")
    values = dict(items)
    return tuple((report_text(language, label), values[label]) for label in order if label in values)


def overview_statistics(tracks, language):
    count, totals, averages = summary_aggregates(tracks)

    def value(key, number, unit):
        if number is None:
            return report_text(language, "N/A")
        if key == "duration":
            return report_duration(language, number, inline=True)
        text = f"{number:.1f}" if key in {"length", "speed", "moving_speed"} else compact_number(number)
        return f"{report_decimal(language, text)} {unit}"

    fields = (("length", "Length", "km"), ("duration", "Duration", ""),
              ("ascent", "Ascent", "m"), ("descent", "Descent", "m"))
    top = tuple((report_text(language, label), value(key, totals[key], unit)) for key, label, unit in fields)
    bottom = tuple((AVG_PREFIX + label, value(key, averages[key], unit))
                   for (key, _, unit), (label, _) in zip(fields, top))
    title = report_text(language, "Overview Map")
    count_text = report_text(language, "1 track" if count == 1 else "{count} tracks", count=count)
    return f"{title} ({count_text})", (
        top + ((AVG_PREFIX + report_text(language, "Speed"), value("speed", averages["speed"], "km/h")),),
        bottom + ((AVG_PREFIX + report_text(language, "Speed in motion"), value("moving_speed", averages["moving_speed"], "km/h")),),
    )


@dataclass(frozen=True)
class PanelLayout:
    statistics: tuple
    rows: tuple
    columns: tuple
    widths: tuple
    row_heights: tuple
    summary_height: float
    height: float
    headings: tuple = ()
    notes: tuple = ()
    header_height: float = 24.0
    symbol: tuple[str, str] | None = None
    statistics_font_size: float = BODY_SIZE

    @property
    def has_weather(self):
        return "Weather" in self.columns


def checkpoint_table_values(checkpoints, parameters, *, language="en", word=False):
    """Share the unwrapped checkpoint data between PDF and editable reports."""
    columns = ["Time", "Track km", "Avg km/h", "Mov km/h", "Height m"]
    show_place = parameters.get("pdf.checkpoint_places", True) and any(marker.place for marker in checkpoints)
    show_weather = parameters.get("pdf.checkpoint_weather", True) and any(
        compact_weather_text(marker.weather) or (not word and marker.weather and marker.weather_code is not None)
        for marker in checkpoints)
    if show_place:
        columns.append("Place")
    if show_weather:
        columns.append("Weather")
    origin = next((marker.timestamp for marker in checkpoints if marker.timestamp), None)
    values_by_row = []
    for marker in checkpoints:
        time = checkpoint_time(marker, origin, language)
        if marker.break_end:
            end = checkpoint_time(replace(marker, timestamp=marker.break_end), origin, language)
            time += f"-{end}"
        values = [time, compact_number(marker.distance),
                  f"{marker.average_speed:.1f}" if marker.average_speed is not None else "",
                  f"{marker.moving_speed:.1f}" if marker.moving_speed is not None else "",
                  f"{marker.elevation:.0f}" if marker.elevation is not None else ""]
        values[1:] = [report_decimal(language, value) if value != "N/A" else "" for value in values[1:]]
        if show_place:
            values.append(marker.place if marker.place == coordinate_place(marker)
                          else compact_place_name({"place": marker.place}))
        if show_weather:
            weather = report_weather(language, compact_weather_text(marker.weather))
            if word and weather and marker.weather_code is not None:
                weather = report_text(language, weather_condition_kind(marker.weather_code).capitalize()) + " " + weather
            values.append(weather)
        values_by_row.append(values)
    return columns, values_by_row


def _point_measure(figure, *, word=False):
    renderer = measurement_renderer(figure)
    family = ("Arial", "DejaVu Sans") if word else "DejaVu Sans"

    def measure(text, size=BODY_SIZE, weight="normal"):
        font = FontProperties(family=family, size=size, weight=weight)
        return renderer.get_text_width_height_descent(text, font, False)[0] * 72 / figure.dpi
    return measure


def plan_overview_page(figure, tracks, *, profile, language="en", word=False):
    heading, rows = overview_statistics(tracks, language)
    width = figure.get_figwidth() * 72 - 2 * PAGE_SIDE
    measure = _point_measure(figure, word=word)
    size = BODY_SIZE

    def widths_for(rows, size, padding):
        return [max(measure(f"{label} {value}", size, "bold") for label, value in column) + padding
                for column in zip(*rows)]

    widths = widths_for(rows, size, 12)
    if sum(widths) > width:
        widths = widths_for(rows, size, 7)
    if sum(widths) > width:
        short = {report_text(language, label): report_text(language, abbreviation) for label, abbreviation in (
            ("Length", "Len."), ("Duration", "Dur."), ("Ascent", "Asc."), ("Descent", "Desc."),
            ("Speed in motion", "Mov. speed"),
        )}
        short.update({AVG_PREFIX + label: AVG_PREFIX + abbreviation for label, abbreviation in tuple(short.items())})
        rows = tuple(tuple((short.get(label, label), value) for label, value in row) for row in rows)
        widths = widths_for(rows, size, 7)
    while sum(widths) > width and size > 7:
        size -= .25
        widths = widths_for(rows, size, 6)
    extra = max(0, width - sum(widths)) / len(widths)
    cells = tuple(tuple((label, value, advance + extra) for (label, value), advance in zip(row, widths)) for row in rows)
    panel_height = 2 * STAT_LINE + 5
    panel = PanelLayout(cells, (), (), (), (), panel_height, panel_height,
                        statistics_font_size=size)
    usable = figure.get_figheight() * 72 - 2 * PAGE_VERTICAL
    profile_height = max(76, min(88, usable * .125)) if profile else 0
    heading, line_height = _page_heading(heading, width, word=word)
    map_height = usable - (line_height * len(heading) + PAGE_GAP) - panel_height - PAGE_GAP - profile_height
    if profile:
        map_height -= PAGE_GAP
    if word:
        map_height -= PAGE_SLACK
    return TrackPageLayout(heading, panel, map_height, profile_height, (), heading_line=line_height)


def _ellipsize(text, width, measure):
    if measure(text) <= width:
        return text
    ellipsis = "\N{HORIZONTAL ELLIPSIS}"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(text[:mid].rstrip() + ellipsis) <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ellipsis if measure(ellipsis) <= width else ""


def _place_cell(place, detail, width, lines, measure):
    if measure(place) <= width:
        with_detail = f"{place}, {detail}" if detail and place else place
        return with_detail if measure(with_detail) <= width else place
    if lines == 1:
        return _ellipsize(place, width, measure)
    first = _ellipsize(place, width, measure).rstrip("\N{HORIZONTAL ELLIPSIS}")
    if " " in first:
        first = first.rsplit(" ", 1)[0]
    return first + "\n" + _ellipsize(place[len(first):].lstrip(), width, measure)


def _track_statistics_grid(statistics, width, measure, symbol):
    if not statistics:
        return (), None
    pair_widths = [measure(label + " ") + measure(value, weight="bold") + 12
                   for label, value in statistics]
    for count in range(min(4, len(statistics)), 0, -1):
        advances = [max(pair_widths[index::count]) for index in range(count)]
        if sum(advances) <= width:
            break
    if sum(advances) + STAT_SYMBOL_WIDTH > width:
        symbol = None
    spare = max(0, width - sum(advances) - (STAT_SYMBOL_WIDTH if symbol else 0)) / count
    cells = tuple((label, value, advances[index % count] + spare)
                  for index, (label, value) in enumerate(statistics))
    return tuple(cells[start:start + count] for start in range(0, len(cells), count)), symbol


def measure_panel(figure, width_inches, statistics, checkpoints, parameters, *,
                  language="en", word=False, place_lines=2, omitted=0, symbol=None):
    measure = _point_measure(figure, word=word)
    width = width_inches * 72
    stat_rows, symbol = _track_statistics_grid(statistics, width, measure, symbol)
    summary_height = len(stat_rows) * STAT_LINE + (5 if stat_rows else 0)
    notes = []
    if omitted:
        notes.append(report_text(language, "1 checkpoint omitted to fit this page." if omitted == 1
                                 else "{count} checkpoints omitted to fit this page.", count=omitted))
    if not checkpoints:
        return PanelLayout(stat_rows, (), (), (), (), summary_height,
                           summary_height + NOTE_LINE * len(notes), notes=tuple(notes), symbol=symbol)
    columns, values_by_row = checkpoint_table_values(checkpoints, parameters, language=language, word=word)
    place = columns.index("Place") if "Place" in columns else None
    weather = "Weather" in columns
    if weather and not word:
        columns.append("")
        for values in values_by_row:
            values.append("")
    headings = tuple(_column_heading(label, language) for label in columns)
    inset = 12 if word else 6
    widths = [max([*(measure(line, 8, "bold") for line in title.split("\n")),
                   *(measure(row[index], weight="bold" if word and index == 0 else "normal")
                     for row in values_by_row if index != place)]) + inset
              for index, title in enumerate(headings)]
    if weather:
        weather_index = columns.index("Weather")
        widths[weather_index] = max(widths[weather_index], measure(WEATHER_SOURCE_NAME, 8) + inset)
    if weather and not word:
        widths[-1] = 14
    if place is not None:
        widths[place] = max(1, width - sum(w for index, w in enumerate(widths) if index != place))
    else:
        widths[0] += max(0, width - sum(widths))
    rows, heights = [], []
    for marker, values in zip(checkpoints, values_by_row):
        if place is not None:
            values[place] = _place_cell(values[place], marker.place_detail, widths[place] - inset, place_lines, measure)
        rows.append((marker, tuple(values)))
        heights.append(max(value.count("\n") + 1 for value in values) * ROW_LINE + 2)
    return PanelLayout(stat_rows, tuple(rows), tuple(columns), tuple(widths), tuple(heights),
                       summary_height, summary_height + 24 + sum(heights) + NOTE_LINE * len(notes),
                       headings, tuple(notes), symbol=symbol)


@dataclass(frozen=True)
class TrackPageLayout:
    heading: tuple[str, ...]
    panel: PanelLayout
    map_height: float
    profile_height: float
    checkpoints: tuple
    profile_labels: tuple[ProfileLabel, ...] = ()
    profile_headroom: float = 0
    heading_line: float = TITLE_LINE

    @property
    def heading_height(self):
        return self.heading_line * len(self.heading) + PAGE_GAP if self.heading else 0


@dataclass(frozen=True)
class ProfileLabel:
    text: str
    left: float
    bottom: float
    color: str


def profile_elevation_limits(elevations, parameters):
    low, high = math.inf, -math.inf
    count = 0
    for elevation in elevations:
        if elevation is not None and math.isfinite(elevation):
            low, high = min(low, elevation), max(high, elevation)
            count += 1
    if count < 2:
        return None
    if parameters.get("pdf.profile_y_start") == "zero":
        low, high = min(low, 0), max(high, 0)
    if parameters.get("pdf.profile_y_span_mode") != "maximum":
        high = max(high, low + parameters.get("pdf.profile_min_span_m", 500))
    return low, high if high > low else low + 1


def profile_distance_limits(distances):
    start, end = min(distances), max(distances)
    return (start, end) if start < end else (start - .5, end + .5)


def draw_profile_frame(ax, headroom):
    box = ax.get_window_extent()
    scale = ax.figure.dpi / 72
    x_pad = PROFILE_EDGE_PAD * scale / box.width
    y_pad = PROFILE_EDGE_PAD * scale / box.height
    top = (PROFILE_EDGE_PAD + headroom) * scale / box.height
    for name in ("left", "bottom"):
        ax.spines[name].set_position(("outward", PROFILE_EDGE_PAD))
    for spine in ax.spines.values():
        spine.set_visible(False)
    frame = Rectangle((-x_pad, -y_pad), 1 + 2 * x_pad, 1 + y_pad + top,
                      transform=ax.transAxes, facecolor="none", edgecolor="#333333", linewidth=.6,
                      clip_on=False, zorder=4, gid="profile-frame")
    ax.add_patch(frame)
    return 1 + top


def profile_scale_bar_position(ax, low, high):
    span = high - low
    if span < 250:
        return None
    renderer = measurement_renderer(ax.figure)
    label_w, label_h, _ = renderer.get_text_width_height_descent("250 m", FontProperties(size=5.5), False)
    box = ax.get_window_extent()
    gap = ax.figure.dpi / 72
    height = box.height * 250 / span
    if height + label_h + 3 * gap > box.height or label_w + 4 * gap > box.width:
        return None
    x = 1 + (PROFILE_EDGE_PAD + max(9, label_w / (2 * gap) + 2)) * gap / box.width
    y = (box.height - height - label_h - gap) / (2 * box.height)
    return x, low + span * y, 5 * gap / box.width


def _plan_profile_labels(figure, width, height, distance_limits, elevation_limits, checkpoints, language):
    start, end = distance_limits
    low, high = elevation_limits
    origin = next((marker.timestamp for marker in checkpoints if marker.timestamp), None)
    renderer = measurement_renderer(figure)
    scale = 72 / figure.dpi
    font = FontProperties(size=PROFILE_LABEL_SIZE)
    default_text_height = renderer.get_text_width_height_descent("lp", font, False)[1] * scale
    anchors = []
    for marker in checkpoints:
        if not _within_profile(distance_limits, elevation_limits, marker):
            continue
        x = (marker.distance - start) / (end - start) * width
        y = (marker.elevation - low) / (high - low) * height
        anchors.append((x, y, marker))

    occupied = [(x - PROFILE_RING_RADIUS, y - PROFILE_RING_RADIUS, x + PROFILE_RING_RADIUS, y + PROFILE_RING_RADIUS)
                for x, y, _ in anchors]
    positions = []
    frame_top = height + PROFILE_EDGE_PAD
    # Place lower labels first so higher ones only move when they actually conflict.
    for x, y, marker in sorted(anchors, key=lambda anchor: (anchor[1], anchor[0])):
        if marker.timestamp is None:
            continue
        text = checkpoint_time(marker, origin, language)
        if marker.break_end:
            text += "-" + checkpoint_time(replace(marker, timestamp=marker.break_end), origin, language)
        text_width, text_height, _ = renderer.get_text_width_height_descent(text, font, False)
        text_width = text_width * scale + 2 * PROFILE_LABEL_PAD
        text_height = max(default_text_height, text_height * scale) + 2 * PROFILE_LABEL_PAD
        if text_width > width - 4:
            continue
        left = max(2, min(width - text_width - 2, x - text_width / 2))
        right = left + text_width
        preferred = y + PROFILE_RING_RADIUS + PROFILE_LABEL_GAP
        bottom = preferred
        nearby = sorted((box for box in occupied if left < box[2] + PROFILE_LABEL_GAP
                         and right > box[0] - PROFILE_LABEL_GAP), key=lambda box: box[1])
        for _, other_bottom, _, other_top in nearby:
            if bottom + text_height + PROFILE_LABEL_GAP <= other_bottom:
                break
            bottom = max(bottom, other_top + PROFILE_LABEL_GAP)
        occupied.append((left, bottom, right, bottom + text_height))
        frame_top = max(frame_top, bottom + text_height + PROFILE_LABEL_GAP)
        positions.append(ProfileLabel(text, (left + PROFILE_LABEL_PAD) / width, bottom + PROFILE_LABEL_PAD,
                                      AMBER if marker.break_end else BLUE))
    return tuple(positions), frame_top - (height + PROFILE_EDGE_PAD)


def stage_heading_parts(title, metrics, parameters, language, *, identity=None):
    """Provide one localized title and metadata group for both renderers."""
    mode = parameters.get("pdf.stage_heading_identity", "both")
    if identity is not None:
        name, stage, track_id = identity
        number = report_track_id(stage, track_id) if mode in {"both", "number"} else ""
        prefix = f"{report_text(language, 'Stage')} {number}" if number else ""
        name = " ".join((name or "").split()) if mode in {"both", "name"} else ""
        title = ": ".join(filter(None, (prefix, name)))
    elif mode == "none":
        title = ""
    text = " ".join((title or "").split())
    mode = parameters.get("pdf.stage_heading_details", "both")
    date = metrics.get("time") or metrics.get("start_time")
    length = metrics.get("length_km")
    details = []
    if date and mode in {"both", "date"}:
        details.append(report_heading_date(language, date))
    if length is not None and math.isfinite(length) and mode in {"both", "length"}:
        details.append(f"{report_decimal(language, compact_number(length))} km")
    return text, f"({', '.join(details)})" if details else ""


def _track_heading(text, metadata, width, measure):
    bold = lambda value: measure(value, TITLE_SIZE, "bold")
    if (fitted := fit_heading_with_details(text, metadata, width, bold)) is not None:
        return fitted
    if metadata:
        parts = _place_cell(text, "", width, 2, bold).split("\n")
        if len(parts) == 1:
            return (parts[0], metadata)
        suffix_width = bold(" " + metadata)
        if width - suffix_width < 40:
            return (_ellipsize(text, width, bold), metadata)
        remainder = text[len(parts[0]):].lstrip()
        return (parts[0], " ".join(filter(None, (_ellipsize(remainder, width - suffix_width, bold), metadata))))
    return tuple(_place_cell(text, "", width, 2, bold).split("\n"))


def _page_heading(text, width, *, word, trailing_details=""):
    if word:
        from report_word_headings import LINE, balanced_heading

        return balanced_heading(text, width, trailing_details=trailing_details), LINE
    return (text,), TITLE_LINE


def _checkpoint_priority(markers):
    """Endpoints, longest breaks, then regular positions farthest from the retained set."""
    if len(markers) <= 2:
        return tuple(range(len(markers)))
    kept = [0, len(markers) - 1]
    breaks = sorted((i for i in range(1, len(markers) - 1) if markers[i].break_end),
                    key=lambda i: (-markers[i].break_seconds, i))
    kept.extend(breaks)
    distances = {i: min(abs(markers[i].position - markers[j].position) for j in kept)
                 for i in range(1, len(markers) - 1) if i not in breaks}
    while distances:
        farthest = max(distances, key=lambda i: (distances[i], -i))
        del distances[farthest]
        kept.append(farthest)
        for i in distances:
            distances[i] = min(distances[i], abs(markers[i].position - markers[farthest].position))
    return tuple(kept)


def plan_track_page(figure, title, track, statistics, markers, processed, parameters, *,
                    profile, language="en", word=False, symbol=None, identity=None):
    measure = _point_measure(figure, word=word)
    width = figure.get_figwidth() * 72 - 2 * PAGE_SIDE
    usable = figure.get_figheight() * 72 - 2 * PAGE_VERTICAL
    title, details = stage_heading_parts(title, track.metrics, parameters, language, identity=identity)
    if word:
        heading, line_height = _page_heading(title, width, word=True, trailing_details=details)
    else:
        heading = _track_heading(title, details, width, measure)
        line_height = TITLE_LINE
    heading_height = line_height * len(heading) + PAGE_GAP if heading else 0
    budget = usable - heading_height - PAGE_SLACK - PAGE_GAP
    elevations = profile_elevation_limits((point.elevation_m for point in processed.points), parameters) if profile else None
    distances = profile_distance_limits([point.cumulative_distance_km for point in processed.points
                                         if point.elevation_m is not None and math.isfinite(point.elevation_m)]) if elevations else None

    def profile_layout(checkpoints):
        if not elevations:
            return 0, (), 0
        height = max(76, min(88, usable * .125))
        labels, headroom = _plan_profile_labels(figure, width - PROFILE_LEFT_INSET - PROFILE_RIGHT_INSET,
                                               height - PROFILE_TRACK_INSETS, distances, elevations, checkpoints, language)
        return height + headroom, labels, headroom

    profile_height, profile_labels, profile_headroom = profile_layout(markers)
    if profile_height:
        budget -= PAGE_GAP
    details_limit = budget - usable * .36
    info_on = parameters.get("pdf.track_info", True)
    visible = markers

    def info_panel(checkpoints, place_lines=2, omitted=0):
        return measure_panel(figure, width / 72, statistics if info_on else (), checkpoints if info_on else (),
                             parameters, language=language, word=word, place_lines=place_lines, omitted=omitted,
                             symbol=symbol)

    panel = info_panel(markers)
    if info_on and panel.height + profile_height > details_limit:
        panel = info_panel(markers, place_lines=1)
    if panel.height + profile_height > details_limit and len(markers) > 2:
        priority = _checkpoint_priority(markers)
        count = len(markers) - 1
        if info_on:
            # Start at the table-only upper bound. Recheck headroom as labels are removed.
            excess = panel.height + NOTE_LINE + profile_height - profile_headroom - details_limit
            count = max(2, min(count, len(markers) - math.ceil(excess / (ROW_LINE + 2))))
        for remaining in range(count, 1, -1):
            visible = tuple(markers[i] for i in sorted(priority[:remaining]))
            panel = info_panel(visible, place_lines=1, omitted=len(markers) - remaining)
            profile_height, profile_labels, profile_headroom = profile_layout(visible)
            if panel.height + profile_height <= details_limit:
                break
        visible = checkpoint_interval_speeds(processed, visible)
        panel = info_panel(visible, place_lines=1, omitted=len(markers) - len(visible))
    return TrackPageLayout(heading, panel, budget - profile_height - panel.height, profile_height, visible,
                           profile_labels, profile_headroom, line_height)


def draw_panel(figure, rect, layout):
    """Draw the rows selected by the page budget, without implicit pagination."""
    ax = figure.add_axes(rect)
    width, height = rect[2] * figure.get_figwidth() * 72, rect[3] * figure.get_figheight() * 72
    ax.set(xlim=(0, width), ylim=(height, 0))
    ax.axis("off")
    y = 0
    if layout.statistics:
        ax.add_patch(Rectangle((0, 0), width, layout.summary_height, facecolor="#edf3f8", edgecolor="none"))
        measure = _point_measure(figure)
        for index, row in enumerate(layout.statistics):
            x, top = 5, 3 + index * STAT_LINE
            for label, value, advance in row:
                size = layout.statistics_font_size
                ax.text(x, top, label, fontsize=size, color="#52667a", va="top", parse_math=False)
                ax.text(x + (measure(label + " ", size) if label else 0), top, value, fontsize=size, fontweight="bold", color="#173b5e", va="top", parse_math=False)
                x += advance
        if layout.symbol:
            kind, color = layout.symbol
            symbol_ax = ax.inset_axes([1 - 15 / width, 1 - 13 / height, STAT_SYMBOL_SIZE / width, STAT_SYMBOL_SIZE / height])
            draw_pdf_symbol(symbol_ax, kind, color=color, linewidth=.9)
        y += layout.summary_height
    if layout.rows:
        ax.add_patch(Rectangle((0, y), width, layout.header_height, facecolor="#e5edf5", edgecolor="none"))
        x = 0
        for column, label, cell_width in zip(layout.columns, layout.headings, layout.widths):
            ax.text(x + cell_width / 2, y + 2, label, fontsize=8, fontweight="bold", color=BLUE,
                    ha="center", va="top", linespacing=1.05)
            if column == "Weather":
                ax.text(x + cell_width / 2, y + 12, WEATHER_SOURCE_NAME, fontsize=8, color=BLUE,
                        ha="center", va="top", url=WEATHER_SOURCE_URL)
            x += cell_width
        y += layout.header_height
    for index, ((marker, values), row_height) in enumerate(zip(layout.rows, layout.row_heights)):
        if index % 2 == 0:
            ax.add_patch(Rectangle((0, y), width, row_height, facecolor="#f5f8fb", edgecolor="none"))
        x = 0
        for column, value, cell_width in zip(layout.columns, values, layout.widths):
            numeric = column in {"Track km", "Avg km/h", "Mov km/h", "Height m"}
            ax.text(x + (cell_width - 3 if numeric else 3), y + 1, value, fontsize=BODY_SIZE,
                    ha="right" if numeric else "left",
                    color=AMBER if marker.break_end else "#253b50", va="top", linespacing=1.1, parse_math=False)
            x += cell_width
        if layout.has_weather and marker.weather and (compact_weather_text(marker.weather) or marker.weather_code is not None):
            draw_weather_symbol(ax, width - layout.widths[-1] / 2, y + row_height / 2,
                                min(11, row_height - 1), marker.weather_code)
        y += row_height
    for note in layout.notes:
        ax.text(0, y + 2, note, fontsize=8, color="#52667a", va="top")
        y += NOTE_LINE
    return len(layout.rows)


def draw_checkpoint_markers(map_ax, profile_ax, checkpoints, profile_enabled=True, *, language="en", profile_labels=()):
    origin = next((marker.timestamp for marker in checkpoints if marker.timestamp), None)
    renderer = measurement_renderer(map_ax.figure)
    font = FontProperties(size=7.5)
    occupied = []
    for marker in checkpoints:
        color = AMBER if marker.break_end else BLUE
        x, y = lonlat_to_web_mercator(marker.longitude, marker.latitude)
        targets = [(map_ax, x, y)]
        if (profile_ax is not None and profile_enabled
                and _within_profile(profile_ax.get_xlim(), profile_ax.get_ylim(), marker)):
            targets.append((profile_ax, marker.distance, marker.elevation))
        for ax, px, py in targets:
            ax.scatter([px], [py], s=38, facecolors="white", edgecolors=color, linewidths=1.4, zorder=8,
                       clip_on=ax is map_ax)
            if marker.break_end:
                ax.scatter([px], [py], s=76, facecolors="none", edgecolors=color, linewidths=.9, zorder=8,
                           clip_on=ax is map_ax)
            label = checkpoint_time(marker, origin, language)
            if ax is map_ax:
                if marker.break_end:
                    end = checkpoint_time(replace(marker, timestamp=marker.break_end), origin, language)
                    label += f"-{end}"
            else:
                continue  # Profile clock labels are placed against the measured plot.
            if not label:
                continue
            offset, align = (5, 7), "left"
            if ax is map_ax:
                box = ax.get_window_extent()
                anchor_x, anchor_y = ax.transData.transform((px, py))
                width = max(renderer.get_text_width_height_descent(line, font, False)[0] for line in label.splitlines()) + 8
                height = len(label.splitlines()) * 10 * ax.figure.dpi / 72 + 6
                candidates = []
                scale = ax.figure.dpi / 72
                for dx, dy, ha in ((6, 8, "left"), (-6, 8, "right"), (6, -20, "left"),
                                   (-6, -20, "right"), (6, 25, "left"), (-6, 25, "right")):
                    left = anchor_x + dx * scale - (width if ha == "right" else 0)
                    bottom = anchor_y + dy * scale
                    # Keep labels within the map, clear of its attribution strip.
                    left = max(box.x0 + 2, min(box.x1 - width - 2, left))
                    bottom = max(box.y0 + 18 * scale, min(box.y1 - height - 2, bottom))
                    bounds = (left, bottom, left + width, bottom + height)
                    overlap = sum(max(0, min(bounds[2], old[2]) - max(bounds[0], old[0])) *
                                  max(0, min(bounds[3], old[3]) - max(bounds[1], old[1])) for old in occupied)
                    candidates.append((overlap, bounds))
                _, bounds = min(candidates, key=lambda candidate: candidate[0])
                occupied.append(bounds)
                offset = ((bounds[0] - anchor_x) / scale, (bounds[1] - anchor_y) / scale)
            ax.annotate(label, (px, py), xytext=offset, textcoords="offset points", ha=align,
                        fontsize=7.5, color=color, zorder=9, clip_on=False,
                        bbox=dict(boxstyle="round,pad=.16", facecolor="white", edgecolor="none", alpha=.9))
    if profile_ax is not None and profile_enabled:
        for label in profile_labels:
            annotation = profile_ax.annotate(label.text, (label.left, 0), xycoords="axes fraction",
                xytext=(0, label.bottom), textcoords="offset points",
                ha="left", va="bottom", fontsize=PROFILE_LABEL_SIZE, color=label.color, zorder=10, clip_on=False,
                annotation_clip=False,
                bbox=dict(boxstyle="round,pad=.12", facecolor="white", edgecolor="none", alpha=.85))
            annotation.set_gid("checkpoint-time")


def _within_profile(distance_limits, elevation_limits, marker):
    left, right = distance_limits
    low, high = elevation_limits
    return (marker.elevation is not None and left <= marker.distance <= right
            and low <= marker.elevation <= high)


def profile_image_bounds(ax, renderer):
    from matplotlib.transforms import Bbox

    bounds = [ax.get_tightbbox(renderer)]
    scale = ax.figure.dpi / 72
    # Matplotlib excludes scatter rings outside the axes from its tight bounding box.
    for collection in ax.collections:
        if collection.get_clip_on():
            continue
        radius = (math.sqrt(max(collection.get_sizes())) + max(collection.get_linewidths())) * scale / 2
        for x, y in ax.transData.transform(collection.get_offsets()):
            bounds.append(Bbox.from_extents(x - radius, y - radius, x + radius, y + radius))
    return Bbox.union(bounds).transformed(ax.figure.dpi_scale_trans.inverted()).padded(.025)
