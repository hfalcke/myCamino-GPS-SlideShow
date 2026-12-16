"""Printable track reports, independent of Cocoa tables and window state.

SPDX-License-Identifier: GPL-3.0-or-later
"""

from __future__ import annotations

import math
import json
import os
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, replace
from track_types import stage_number, track_number, element_track_type, report_track_id, track_contributes
from datetime import datetime
from itertools import accumulate
from pathlib import Path
from typing import Callable

from plot_rendering import PLOT_RENDER_LOCK, new_figure
from report_progress import ReportProgress
from report_language import report_date, report_decimal, report_duration, report_language, report_text
from map_overlay import map_uses_dynamic_overlays


PDF_EXPORT_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mycamino-pdf")
PDF_COLUMNS = (
    ("row", "Row", ""), ("nr", "Sort Order", ""),
    ("track_id", "No.", ""), ("count", "Count", ""),
    ("name", "Name", ""), ("date", "Date", ""), ("time", "Time", ""),
    ("length", "Length", "km"), ("duration", "Duration", ""),
    ("sum", "Sum", "km"), ("distance", "Distance", "km"),
    ("speed", "avg", "km/h"), ("moving_speed", "mov", "km/h"),
    ("ascent", "Ascent", "m"), ("descent", "Descent", "m"),
    ("npoints", "NPoints", ""),
)
DEFAULT_PDF_COLUMNS = tuple(key for key, _, _ in PDF_COLUMNS if key not in {"row", "npoints", "count", "nr"})
NON_COUNTING_NOTE = "Gray rows and dashed routes do not count in totals, averages or cumulative distance."
REPORT_SECTION_TITLE_SIZE = 14
REPORT_FORMATS = (("pdf", "PDF (.pdf)"), ("docx", "Word (.docx)"))
WEATHER_SOURCE_NAME = "Open-Meteo"
WEATHER_SOURCE_URL = "https://open-meteo.com/"
WEATHER_LICENCE_URL = "https://creativecommons.org/licenses/by/4.0/"


def weather_credit_lines(language):
    return (
        (report_text(language, "Weather estimates at checkpoints, condensed and formatted for this report."), None),
        ("Open-Meteo.com", WEATHER_SOURCE_URL),
        ("CC BY 4.0", WEATHER_LICENCE_URL),
    )


def weather_credit_figure(size, language):
    figure = new_figure(figsize=size)
    width, height = (dimension * 72 for dimension in size)
    figure.text(36 / width, 1 - 36 / height, report_text(language, "Sources and licences"),
                fontsize=14, weight="bold", va="top", color="#173b5e")
    for index, (text, url) in enumerate(weather_credit_lines(language)):
        figure.text(36 / width, 1 - (66 + 16 * index) / height, text, fontsize=10, va="top",
                    color="#174f8a" if url else "#253b50", url=url)
    return figure


def report_output_path(path, output_format):
    """Replace a report extension without discarding dots in the report name."""
    path = Path(path)
    if output_format not in dict(REPORT_FORMATS):
        raise ValueError(f"Unknown report format: {output_format}")
    if path.suffix.lower() in {".pdf", ".docx"}:
        return path.with_suffix("." + output_format)
    return path.with_name(path.name + "." + output_format)


class PDFExportCancelled(Exception):
    """Cancellation leaves the previously exported file untouched."""


@dataclass(frozen=True)
class SummaryTrack:
    row: int
    nr: int
    name: str
    hidden: bool
    date: datetime | None
    length: float | None
    duration: float | None
    distance: float | None
    speed: float | None
    moving_speed: float | None
    ascent: float | None
    descent: float | None
    npoints: int | None
    stage: int | None = None
    track_id: str = ""
    track_type: str = "unassigned"
    number_assigned: bool = True
    stage_assigned: bool = True
    display_number: int | None = None
    count: bool = True

    @property
    def report_number(self):
        return (self.display_number if self.display_number is not None else self.nr) if self.number_assigned else None

    @property
    def report_stage(self):
        return (self.stage if self.stage is not None else self.nr) if self.stage_assigned else None


@dataclass(frozen=True)
class SummaryOptions:
    columns: tuple[str, ...] = DEFAULT_PDF_COLUMNS
    scope: str = "visible"
    orientation: str = "portrait"
    include_overview: bool = False
    include_track_maps: bool = False
    elevation_profile: bool = True
    rotate_maps: bool = False
    name_prefix: str = ""
    include_checkpoints: bool | None = None
    include_checkpoint_places: bool | None = None
    retrieve_checkpoint_places: bool | None = None
    include_checkpoint_weather: bool | None = None
    retrieve_checkpoint_weather: bool | None = None
    output_format: str = "pdf"
    language: str = "en"
    work_offline: bool = False

    def __post_init__(self):
        object.__setattr__(self, "language", report_language(self.language))


PDF_CHECKPOINT_OPTIONS = (
    ("include_checkpoints", "pdf.checkpoints"),
    ("include_checkpoint_places", "pdf.checkpoint_places"),
    ("retrieve_checkpoint_places", "pdf.retrieve_checkpoint_places"),
    ("include_checkpoint_weather", "pdf.checkpoint_weather"),
    ("retrieve_checkpoint_weather", "pdf.retrieve_checkpoint_weather"),
)


def pdf_report_parameters(parameters, options):
    """Resolve report-only overrides without modifying the Adventure settings."""
    values = dict(parameters)
    for field, key in PDF_CHECKPOINT_OPTIONS:
        override = getattr(options, field)
        fallback = values.get("pdf.retrieve_checkpoint_data", True) if field.startswith("retrieve_") else True
        values[key] = bool(values.get(key, fallback) if override is None else override)
    values["pdf.retrieve_checkpoint_data"] = any(
        values[f"pdf.checkpoint_{kind}"] and values[f"pdf.retrieve_checkpoint_{kind}"]
        for kind in ("places", "weather")
    )
    if options.work_offline:
        values["pdf.retrieve_checkpoint_data"] = False
        values["pdf.retrieve_checkpoint_places"] = False
        values["pdf.retrieve_checkpoint_weather"] = False
    return values


@dataclass(frozen=True)
class SummarySnapshot:
    title: str
    tracks: tuple[SummaryTrack, ...]
    options: SummaryOptions

    def __post_init__(self):
        # Older callers selecting Stage now get the single, stable Track ID.
        columns = tuple(dict.fromkeys({"stage": "track_id", "show": "count"}.get(key, key) for key in self.options.columns))
        object.__setattr__(self, "options", replace(self.options, columns=columns))
        object.__setattr__(self, "tracks", tuple(track for track in self.tracks if not track.hidden))


@dataclass(frozen=True)
class SummaryRow:
    kind: str
    cells: tuple[str, ...]
    hidden: bool = False


def select_summary_tracks(tracks, scope="visible", selected=()):
    selected = set(selected)
    if scope not in {"visible", "all", "selected"}:
        raise ValueError("Unknown PDF track selection")
    return tuple(track for track in tracks if not track.hidden and (scope != "selected" or track.nr in selected))


def report_name(name: str, prefix: str = "") -> str:
    from track_name_utils import display_track_name
    return display_track_name(name, prefix)


def summary_track(track, row: int, ids=None) -> SummaryTrack:
    metrics = track.metrics
    if not metrics or track.metrics_dirty:
        raise ValueError("Track data is still loading")
    duration = metrics.get("duration")
    number = track_number(track.element, track.nr)
    stage = stage_number(track.element, track.nr)
    return SummaryTrack(
        row, track.nr, track.name, track.hidden, metrics.get("time"),
        metrics.get("length_km"), duration.total_seconds() if duration is not None else None,
        metrics.get("distance_km"), metrics.get("speed_kmh"), metrics.get("moving_speed_kmh"),
        metrics.get("ascent_m"), metrics.get("descent_m"), metrics.get("npoints"),
        stage, (ids or {}).get(track.nr, str(stage) if stage is not None else ""), element_track_type(track.element),
        number is not None, stage is not None, number,
        getattr(track, "count", True),
    )


def format_report_duration(seconds: float | None) -> str:
    return report_duration("en", seconds)


def compact_number(value: float | None, *, integer=False) -> str:
    if value is None or not math.isfinite(value):
        return "N/A"
    return f"{value:.0f}" if integer or abs(value) >= 100 else f"{value:.1f}"


def summary_aggregates(tracks):
    """Use the same visible-track totals and arithmetic means in both summaries."""
    visible = list(filter(track_contributes, tracks))
    totals, averages = {}, {}
    for key in ("length", "duration", "npoints", "ascent", "descent", "speed", "moving_speed"):
        values = [value for track in visible if (value := getattr(track, key)) is not None and math.isfinite(value)]
        averages[key] = sum(values) / len(values) if values else None
        if key not in {"speed", "moving_speed"}:
            totals[key] = sum(values) if values else None
    totals["sum"] = totals.get("length")
    return len(visible), totals, averages


def summary_rows(snapshot: SummarySnapshot) -> tuple[SummaryRow, ...]:
    columns = snapshot.options.columns
    language = snapshot.options.language
    _, totals, averages = summary_aggregates(snapshot.tracks)
    integer_elevation = {
        key: any(value is not None and abs(value) >= 100 for value in (
            *[getattr(track, key) for track in snapshot.tracks], totals.get(key), averages.get(key)
        )) for key in ("ascent", "descent")
    }

    def formatted(key, value):
        if value is None or not math.isfinite(value):
            return report_text(language, "N/A")
        if key == "duration":
            return report_duration(language, value)
        if key in {"speed", "moving_speed"}:
            return report_decimal(language, f"{value:.1f}")
        if key == "npoints":
            return report_decimal(language, f"{value:.0f}" if value == int(value) else f"{value:.1f}")
        return report_decimal(language, compact_number(value, integer=integer_elevation.get(key, False)))

    rows = []
    cumulative = 0.0
    for track in snapshot.tracks:
        if track_contributes(track):
            cumulative += track.length or 0.0
        cells = []
        for key in columns:
            if key == "name":
                value = report_name(track.name, snapshot.options.name_prefix)
            elif key == "date":
                value = report_date(language, track.date) if track.date else report_text(language, "N/A")
            elif key == "time":
                value = track.date.astimezone().strftime("%H:%M") if track.date else report_text(language, "N/A")
            elif key == "count":
                value = report_text(language, "yes" if track.count else "no")
            elif key == "track_id":
                value = report_track_id(track.report_stage, track.track_id)
            elif key in {"nr", "row"}:
                value = str(track.row) if key == "row" else (str(track.report_number) if track.report_number is not None else "")
            else:
                value = formatted(key, cumulative if key == "sum" else getattr(track, key))
            cells.append(value)
        rows.append(SummaryRow("track", tuple(cells), not track_contributes(track)))
    for kind, values in (("Total", totals), ("Average", averages)):
        rows.append(SummaryRow(kind, tuple(formatted(key, values[key]) if key in values else "" for key in columns)))
    return tuple(rows)


def measured_summary_column(title_lines, rows, index, measure, font, *, padding=9):
    return max([measure(line, font, True) for line in title_lines] + [
        measure(row.cells[index], font, row.kind != "track") for row in rows
    ]) + padding


def summary_table_grid(snapshot):
    """Reserve non-metric cells for the aggregate labels in both formats."""
    columns = snapshot.options.columns
    rows = summary_rows(snapshot)
    if "name" in columns:
        name = columns.index("name")
        start = name - 1 if name and columns[name - 1] in {"track_id", "nr"} else name
        end = name + 1
        if start == name and end < len(columns) and columns[end] in {"track_id", "nr"}:
            end += 1
    elif number := next((key for key in ("track_id", "nr") if key in columns), None):
        start = columns.index(number)
        end = start + 1
    else:
        columns = ("", *columns)
        rows = tuple(replace(row, cells=("", *row.cells)) for row in rows)
        start, end = 0, 1
    return columns, rows, start, end


def check_cancelled(cancel: threading.Event | None):
    if cancel is not None and cancel.is_set():
        raise PDFExportCancelled()


def reusable_map_background(candidates, *, mode, extent, pixel_size, fingerprints, provider, minimum_zoom=None,
                            allow_crop=False, with_source=False):
    """Reuse complete, attributed backgrounds without stretching or upsampling."""
    import numpy as np
    from PIL import Image

    if not fingerprints or any(not value for value in fingerprints):
        return None
    for path in candidates:
        path = Path(path)
        try:
            metadata = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
            if not map_uses_dynamic_overlays(metadata):
                continue
            if metadata.get("basemap") != provider or not metadata.get("map_attribution"):
                continue
            if metadata.get("missing_basemap_tiles", 0):
                continue
            if minimum_zoom is not None and int(metadata.get("effective_zoom", -1)) < minimum_zoom:
                continue
            actual = (metadata.get("source_track_geometry_fingerprints") if mode == "overview"
                      else [metadata.get("track_geometry_fingerprint")])
            if mode != "overview" and not any(actual):
                actual = metadata.get("source_track_geometry_fingerprints")
            if actual != list(fingerprints):
                continue
            stored = metadata["extent_mercator"]
            if allow_crop:
                if not all(float(stored[low]) <= float(extent[low]) < float(extent[high]) <= float(stored[high])
                           for low, high in (("min_x", "max_x"), ("min_y", "max_y"))):
                    continue
            elif any(not math.isclose(float(stored[key]), float(value), rel_tol=1e-9, abs_tol=.01)
                     for key, value in extent.items()):
                continue
            box = metadata["axes_box_fraction"]
            left, bottom, width, height = (float(box[key]) for key in ("left", "bottom", "width", "height"))
            if not (0 <= left < 1 and 0 <= bottom < 1 and width > 0 and height > 0
                    and left + width <= 1.000001 and bottom + height <= 1.000001):
                continue
            with Image.open(path) as image:
                span_x = float(stored["max_x"]) - float(stored["min_x"])
                span_y = float(stored["max_y"]) - float(stored["min_y"])
                if span_x <= 0 or span_y <= 0 or not math.isclose(
                    width * image.width / (height * image.height), span_x / span_y, rel_tol=.01
                ):
                    continue
                if allow_crop:
                    x = width * image.width / span_x
                    y = height * image.height / span_y
                    x0 = left * image.width
                    y0 = (1 - bottom - height) * image.height
                    bounds = (x0 + (extent["min_x"] - stored["min_x"]) * x,
                              y0 + (stored["max_y"] - extent["max_y"]) * y,
                              x0 + (extent["max_x"] - stored["min_x"]) * x,
                              y0 + (stored["max_y"] - extent["min_y"]) * y)
                    size = (math.floor(bounds[2] - bounds[0]), math.floor(bounds[3] - bounds[1]))
                    if size[0] < pixel_size[0] or size[1] < pixel_size[1]:
                        continue
                    cropped = image.resize(size, Image.Resampling.BILINEAR, box=bounds)
                else:
                    if width * image.width < pixel_size[0] or height * image.height < pixel_size[1]:
                        continue
                    cropped = image.crop((round(left * image.width), round((1 - bottom - height) * image.height),
                                          round((left + width) * image.width), round((1 - bottom) * image.height)))
                raster = np.asarray(cropped.convert("RGB")).copy()
                return (raster, path, metadata) if with_source else raster
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
    return None


def table_figures(snapshot: SummarySnapshot, *, repeated_title=True, page_numbers=True):
    """Measure real glyph widths; only the name column may be ellipsized."""
    from matplotlib.backends.backend_agg import RendererAgg
    from matplotlib.font_manager import FontProperties
    from matplotlib.patches import Rectangle

    options = snapshot.options
    language = options.language
    columns, rows, label_start, label_end = summary_table_grid(snapshot)
    metadata = {key: (report_text(language, "Points" if key == "npoints" else title), unit)
                for key, title, unit in PDF_COLUMNS}
    metadata[""] = "", ""
    aggregate_labels = {kind: report_text(language, kind) for kind in ("Total", "Average")}
    speed_columns = {"speed", "moving_speed"}
    width, height = (841.68, 595.44) if options.orientation == "landscape" else (595.44, 841.68)
    margin = 22.0
    available = width - 2 * margin
    renderer = RendererAgg(int(width), int(height), 72)

    def measure(text, size, bold=False):
        return renderer.get_text_width_height_descent(
            text, FontProperties(family="DejaVu Sans", size=size, weight="bold" if bold else "normal"), False
        )[0]

    font = 8.5
    while True:
        widths = []
        for index, key in enumerate(columns):
            title, unit = metadata[key]
            headers = [title, unit] + ([report_text(language, "Speed")] if key in speed_columns else [])
            measured = measured_summary_column(headers, rows, index, measure, font)
            widths.append(max(42, min(measured, available * .31)) if key == "name" else measured)
        label_width = max(measure(label, font, True) for label in aggregate_labels.values()) + 9
        widths[label_start] += max(0, label_width - sum(widths[label_start:label_end]))
        if sum(widths) <= available or font <= 1.0:
            break
        font = round(font - .25, 2)
    if "name" in columns:
        widths[columns.index("name")] += max(0, available - sum(widths))
    table_width = sum(widths)
    edges = tuple(accumulate(widths, initial=margin))
    # Only the divider within a joined speed heading starts below the top band.
    speed_dividers = {i for i in range(1, len(columns))
                      if columns[i - 1] in speed_columns and columns[i] in speed_columns}
    row_height = max(14.0, font + 7)
    header_height = max(35.0, font * 3 + 9)
    top = height - 75
    per_page = max(3, int((top - header_height - 48) // row_height))
    pages = [rows[start:start + per_page] for start in range(0, len(rows), per_page)]
    if len(pages) > 1 and len(pages[-1]) < 2:
        pages[-1] = pages[-2][-1:] + pages[-1]
        pages[-2] = pages[-2][:-1]

    for page_number, page_rows in enumerate(pages, 1):
        fig = new_figure(figsize=(width / 72, height / 72), dpi=100)
        ax = fig.add_axes([0, 0, 1, 1], xlim=(0, width), ylim=(0, height))
        ax.axis("off")
        title_size = min(15, 15 * (width - 2 * margin) / max(measure(snapshot.title, 15, True), 1))
        if repeated_title or page_number == 1:
            ax.text(margin, height - 23, snapshot.title, fontsize=title_size, weight="bold", va="top", color="#173c58")
        ax.text(margin, height - 45, report_text(language, "Track Table"),
                fontsize=REPORT_SECTION_TITLE_SIZE, weight="bold", color="#173c58", va="top")
        if page_numbers:
            ax.text(width - margin, height - 45, report_text(language, "Page {page} of {total}", page=page_number, total=len(pages)), ha="right", va="top", fontsize=8, color="#52606d")
        ax.add_patch(Rectangle((margin, top - header_height), table_width, header_height,
                               facecolor="#1f4e79", edgecolor="none"))
        for index, edge in enumerate(edges[1:-1], 1):
            ax.plot((edge, edge), (top - header_height, top - header_height * .35 if index in speed_dividers else top),
                    color="white", linewidth=.4, solid_capstyle="butt")
        for index, key in enumerate(columns):
            center = (edges[index] + edges[index + 1]) / 2
            title, unit = metadata[key]
            if key in speed_columns:
                ax.text(center, top - header_height * .5, title, ha="center", va="center", fontsize=font, color="white", weight="bold")
                ax.text(center, top - header_height * .8, unit, ha="center", va="center", fontsize=font, color="white")
                if index not in speed_dividers:
                    end = index + (2 if index + 1 in speed_dividers else 1)
                    ax.text((edges[index] + edges[end]) / 2, top - header_height * .18,
                            report_text(language, "Speed"), ha="center", va="center", fontsize=font, weight="bold", color="white")
            else:
                label = title + (f"\n{unit}" if unit else "")
                ax.text(center, top - header_height / 2, label, ha="center", va="center", fontsize=font, color="white", weight="bold", linespacing=1.4)
        for row_index, row in enumerate(page_rows):
            y = top - header_height - (row_index + 1) * row_height
            summary = row.kind != "track"
            color = "#e8f1f8" if summary else ("#f4f7fa" if row_index % 2 else "white")
            ax.add_patch(Rectangle((margin, y), table_width, row_height, facecolor=color, edgecolor="#c9d1d9", linewidth=.35))
            if summary:
                ax.text(edges[label_start] + 4, y + row_height / 2, aggregate_labels[row.kind],
                        ha="left", va="center", fontsize=font, weight="bold", color="#173c58")
            for index, key in enumerate(columns):
                if summary and label_start <= index < label_end:
                    continue
                value = row.cells[index]
                if key == "name" and measure(value, font, summary) > widths[index] - 9:
                    while value and measure(value + "...", font, summary) > widths[index] - 9:
                        value = value[:-1]
                    value += "..."
                numeric = key not in {"name", "date", "time", "count"}
                ax.text(edges[index + 1] - 4 if numeric else edges[index] + 4, y + row_height / 2, value,
                        ha="right" if numeric else "left", va="center", fontsize=font,
                        color="#727b85" if row.hidden else "#202c36", weight="bold" if summary else "normal")
        if any(not track_contributes(track) for track in snapshot.tracks):
            ax.text(margin, 23, report_text(language, NON_COUNTING_NOTE), fontsize=6.5, color="#52606d")
        yield fig


@contextmanager
def atomic_report_output(path, cancel):
    path = Path(path)
    check_cancelled(cancel)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.stem}-", suffix=path.suffix, dir=path.parent)
    os.close(descriptor)
    try:
        yield Path(temporary)
        check_cancelled(cancel)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def export_summary_pdf(path: Path, snapshot: SummarySnapshot, *, map_pages=None,
                       cancel=None, progress: Callable[[str], None] = lambda _message: None):
    from matplotlib.backends.backend_pdf import PdfPages

    with atomic_report_output(path, cancel) as temporary:
        with PdfPages(temporary, metadata={"Title": snapshot.title, "Subject": report_text(snapshot.options.language, "Track summary")}) as pdf:
            for index, figure in enumerate(table_figures(snapshot), 1):
                check_cancelled(cancel)
                progress(f"Writing summary table page {index}...")
                with PLOT_RENDER_LOCK:
                    pdf.savefig(figure)
                figure.clear()
            if isinstance(progress, ReportProgress):
                progress.finish_unit()
            if map_pages is not None:
                map_pages(pdf)
            if isinstance(progress, ReportProgress):
                progress.saving()
    if isinstance(progress, ReportProgress):
        progress.saved()
    return Path(path)
