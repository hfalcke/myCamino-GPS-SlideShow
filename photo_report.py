"""Control-ordered photo report selection, layout and output."""

# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date as calendar_date, datetime
import errno
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from filename_matching import AmbiguousFilenameError, FilenameIndex, filename_comparison_key
from gpx_pdf_layout import PAGE_SIDE, PAGE_VERTICAL
from gpx_pdf_summary import atomic_report_output, check_cancelled
from report_language import report_text
from slideshow_stages import assign_media, build_stage_groups, filter_hidden_track_lines, parse_track_context, prepare_media_assignment, track_identity
from track_map_layout_utils import canonical_track_map_name
from track_types import positive_number


DEFAULT_DENSITY = 8
MAX_DENSITY = 60
HEADING_HEIGHT = 42
PHOTO_BORDER_PT = .5
WORD_PHOTO_RESOLUTIONS = (96, 120, 150, 200)
DEFAULT_WORD_PHOTO_DPI = 120
WORD_VOLUME_PHOTO_LIMIT = 1000


@dataclass(frozen=True)
class PhotoReference:
    row: int
    name: str
    track_id: int | None = None
    track_hidden: bool = False


@dataclass(frozen=True)
class PhotoSection:
    key: int
    number: int | None
    name: str
    date: str
    kind: str
    photos: tuple
    track_ids: tuple[int, ...] = ()
    hidden: bool = False
    independent_date: bool = False
    before_track: int | None = None

    def label(self, language):
        if self.number is not None:
            label = report_text(language, "Stage {number}", number=self.number)
            return f"{label}: {self.name}" if self.name else label
        if self.kind == "track":
            label = report_text(language, "Unnumbered stage")
            return f"{label}: {self.name}" if self.name else label
        date = _section_date(self.date, language)
        if self.kind == "before" or self.kind == "after":
            label = report_text(language, "Day before" if self.kind == "before" else "Day after")
            return f"{label}: {date}" if date else label
        return date or self.name or report_text(language, "Date unknown")


def _section_date(label, language):
    value = label.rsplit(",", 1)[-1].strip()
    try:
        day = calendar_date.fromisoformat(value)
    except ValueError:
        try:
            day = datetime.strptime(value, "%d.%m.%Y").date()
        except ValueError:
            return label
    return day.strftime("%d.%m.%Y") if language == "de" else day.isoformat()


@dataclass(frozen=True)
class PhotoReportSource:
    project_dir: Path
    control_file: Path
    title: str
    language: str
    dpi: int
    image_extensions: frozenset
    lines: tuple | None = None
    track_rows: tuple = ()
    summary_path: Path | None = None
    gpx_path: Path | None = None
    include_hidden: bool = False


def _map_key(name):
    return filename_comparison_key(canonical_track_map_name(Path(str(name)).name))


def _track_rows(source, lines, parse_row, cancel, *, summary_paths=None):
    summary = {}
    candidates = []
    if source.summary_path:
        candidates.append(source.summary_path)
    for line in lines:
        row = parse_row(line)
        if not row["disabled"] and row["type"] == "MAP" and row["name"]:
            name = Path(row["name"])
            candidates.append(source.project_dir / "trackimages" / (name.stem + "-summary.json"))
            break
    for path in dict.fromkeys(candidates):
        check_cancelled(cancel)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            rows = data.get("tracks", ()) if isinstance(data, dict) else ()
            summary = {track_identity(row): row for row in rows
                       if isinstance(row, dict) and track_identity(row)}
        except (OSError, ValueError, TypeError):
            continue
        if summary:
            if summary_paths is not None:
                summary_paths.append(path)
            break
    current = source.track_rows
    if not current and source.gpx_path and any(parse_track_context(line) for line in lines):
        # An Adventure can have authored track contexts before it has any maps.
        from gpx_import import load_gpx_document
        from track_types import allocate_track_ids, stage_number, track_flags, track_number
        try:
            document = load_gpx_document(source.gpx_path)
            ids, _ = allocate_track_ids(document.tracks, document.next_internal_id,
                                        legacy=document.next_internal_id == 1)
            current = tuple({
                "internal_id": identity,
                "track_name": next((child.text for child in element
                                    if child.tag.rsplit("}", 1)[-1] == "name"), None),
                "stage_number": stage_number(element, track_number(element, identity) or identity),
                "hidden": hidden,
                "count": count,
            } for identity, element in zip(ids, document.tracks) for hidden, count in (track_flags(element),))
        except (OSError, ValueError):
            pass
        check_cancelled(cancel)
    for row in current:
        identity = track_identity(row)
        summary[identity] = {**summary.get(identity, {}), **row}
    return tuple(summary.values())


def read_photo_sections(source, parse_row, cancel=None, *, resolve_legacy=True):
    check_cancelled(cancel)
    lines = source.lines
    if lines is None:
        lines = tuple(source.control_file.read_text(encoding="utf-8-sig").splitlines())
    lines = tuple(line.strip() for line in lines)
    paths = []
    tracks = _track_rows(source, lines, parse_row, cancel, summary_paths=paths)
    if paths:
        source = replace(source, summary_path=paths[0])
    return photo_sections(lines, parse_row, tracks,
                          source.image_extensions, source.include_hidden, source=source, cancel=cancel,
                          resolve_legacy=resolve_legacy)


def _legacy_photo_owner(source, cancel):
    from GetGeoLocations import (LazyTrackGpsResolver, _control_media_record, get_json_path_for_photo,
                                 load_record_from_json, load_tracks_summary)

    resolver = PhotoResolver(source) if source else None
    records, positions, indexes = {}, {}, {}
    timelines = None

    def position(row, when):
        nonlocal timelines
        if timelines is None:
            path = source.summary_path if source else None
            try:
                summary = load_tracks_summary(path, source.control_file) if path else None
            except (OSError, ValueError, TypeError):
                summary = None
            timelines = LazyTrackGpsResolver(summary)
            positions.update((track.original_sequence_number, track) for track in timelines.tracks)
        info = positions.get(track_identity(row))
        value = timelines._load_timeline(info) if info else None
        point = timelines._interpolate(value, when) if value else None
        return point[:2] if point else None

    def owner(ref, entry, candidates):
        check_cancelled(cancel)
        path = Path(ref.name)
        if resolver:
            try:
                path = resolver.resolve(ref.name)
            except (OSError, ValueError):
                pass
        record = _control_media_record(entry, path, allow_missing_time=True)
        if path.is_absolute():
            if path not in records:
                records[path] = load_record_from_json(get_json_path_for_photo(path), path)
            side = records[path]
            if side:
                authored = record.photo_datetime
                taken = side.photo_datetime
                local = taken.astimezone(authored.tzinfo if authored else None) if taken else None
                if local and ((authored and entry.get("minute_precision") and local.replace(second=0, microsecond=0) == authored)
                              or (not authored and (entry.get("date") is None or local.date() == entry["date"]))):
                    record.photo_datetime = taken
                if record.latitude is None or record.longitude is None:
                    record.latitude, record.longitude = side.latitude, side.longitude
                if record.photo_datetime == taken and record.latitude == side.latitude and record.longitude == side.longitude:
                    record.gps_inference = side.gps_inference
        key = tuple(track_identity(row) for row in candidates)
        if key not in indexes:
            groups = build_stage_groups(candidates)
            indexes[key] = groups, prepare_media_assignment(groups)
        groups, index = indexes[key]
        return assign_media(record, groups, position_at_time=position, index=index).internal_id

    return owner


def photo_sections(lines, parse_row, tracks, image_extensions, include_hidden=False, *, source=None, cancel=None,
                   resolve_legacy=True):
    """Keep authored block boundaries independent of playback flow transfers."""
    filtered = filter_hidden_track_lines(lines, tracks, include_hidden)
    by_id = {track_identity(row): row for row in tracks}
    by_map = {}
    for row in tracks:
        for field in ("track_plot_image_filename", "track_plot_time_lapse_image_filename"):
            if row.get(field):
                by_map.setdefault(_map_key(row[field]), {})[track_identity(row)] = row
    sections = []
    date, section_date, date_value = "", "", None
    photos, maps, contexts, shown_contexts, media_entries = [], [], [], [], {}
    owner = None
    anchored_dates = 0
    legacy_owner = None

    def flush():
        nonlocal legacy_owner
        if photos:
            kind = {"TRK": "track", "BEF": "before", "AFT": "after"}.get(maps[0][0], "date") if maps else "date"
            candidates = {identity: by_id.get(identity) for identity in (shown_contexts or contexts)}
            ambiguous_map = False
            if not candidates and kind != "date":
                for _, name in maps:
                    hits = by_map.get(_map_key(name), {})
                    ambiguous_map |= not hits
                    candidates.update(hits or {None: None})
            known = [row for row in candidates.values() if row is not None]
            numbers = {positive_number(row.get("stage_number", row.get("track_number", track_identity(row)))) for row in known}
            number = (next(iter(numbers))
                      if not ambiguous_map and len(known) == len(candidates) and len(numbers) == 1 else None)
            names = tuple(dict.fromkeys(str(row["track_name"]).strip() for row in known if row.get("track_name")))
            name = " / ".join(names) or (Path(maps[0][1]).stem if maps and len(maps) == 1 else "")
            if contexts:
                kind = "track"
            elif kind == "track" and (ambiguous_map or not known or len(known) < len(candidates) or len(numbers) != 1):
                kind = "date"
            identities = () if ambiguous_map else tuple(identity for identity in candidates if identity is not None)
            if not contexts and len(identities) == 1 and len(known) == 1:
                photos[:] = [replace(ref, track_id=identities[0], track_hidden=bool(known[0].get("hidden")))
                             for ref in photos]
            elif resolve_legacy and not contexts and not ambiguous_map and len(known) > 1:
                if legacy_owner is None:
                    legacy_owner = _legacy_photo_owner(source, cancel)
                for index, ref in enumerate(photos):
                    identity = legacy_owner(ref, media_entries[ref.row], known)
                    if identity is not None:
                        photos[index] = replace(ref, track_id=identity, track_hidden=bool(by_id[identity].get("hidden")))
            if not include_hidden:
                photos[:] = [ref for ref in photos if not ref.track_hidden]
        if photos:
            independent = not contexts and (not maps or all(k == "LOC" for k, _ in maps))
            sections.append(PhotoSection(photos[0].row, number, name, section_date, kind, tuple(photos),
                                         identities, bool(known) and all(row.get("hidden") for row in known),
                                         independent and bool(section_date)))
        photos.clear()
        maps.clear()
        contexts.clear()
        shown_contexts.clear()
        media_entries.clear()

    from GetGeoLocations import parse_german_date_label
    for index, line in enumerate(lines):
        check_cancelled(cancel)
        if not line:
            continue
        row = parse_row(line)
        if row["disabled"]:
            continue
        kind, name = row["type"], row["name"]
        if kind == "DAT":
            # Modern blocks emit date changes for media within a track context.
            if not contexts and (photos or (maps and maps[-1][0] == "TRK")):
                flush()
            date = name
            date_value = parse_german_date_label(date)
            if date_value is None:
                try:
                    date_value = calendar_date.fromisoformat(date)
                except ValueError:
                    pass
        elif kind in {"TRK", "BEF", "AFT", "LOC"}:
            if photos or contexts or (maps and (kind != "TRK" or maps[-1][0] != "TRK")):
                flush()
            maps.append((kind, name))
            owner = None
        elif kind == "CTX":
            context = parse_track_context(line)
            if context:
                if photos and not contexts:
                    flush()
                contexts.append(context[0])
                owner = context[0]
                if not filtered[index].startswith("# Excluded hidden"):
                    for position in range(anchored_dates, len(sections)):
                        if sections[position].independent_date:
                            sections[position] = replace(sections[position], before_track=context[0])
                    anchored_dates = len(sections)
                    shown_contexts.append(context[0])
        elif not row["is_keyword"] and not filtered[index].startswith("#"):
            name = name.strip('"')
            if Path(name).suffix.casefold() in image_extensions:
                if not photos:
                    section_date = date
                photos.append(PhotoReference(index + 1, name, owner, bool(by_id.get(owner, {}).get("hidden"))))
                if resolve_legacy and owner is None:
                    try:
                        time_text = str(row.get("time", "")).strip()
                        clock = datetime.strptime(time_text, "%H:%M:%S" if time_text.count(":") == 2 else "%H:%M").time()
                        when = datetime.combine(date_value, clock).astimezone() if date_value else None
                    except ValueError:
                        when = None
                    media_entries[index + 1] = dict(line=line, datetime=when, date=date_value,
                                                    minute_precision=time_text.count(":") == 1, place=row.get("place"))
    flush()
    following = None
    ordered = []
    for section in reversed(sections):
        if section.independent_date and section.before_track is None:
            section = replace(section, before_track=following)
        elif section.track_ids:
            following = section.track_ids[0]
        ordered.append(section)
    return tuple(reversed(ordered))


def selected_photo_sections(sections, text="", keys=(), *, all_stages=False):
    if all_stages:
        return tuple(sections)
    numbers = {section.number for section in sections if section.number is not None}
    wanted = selected_stage_numbers(text, numbers)
    keys = set(keys)
    return tuple(section for section in sections if section.number in wanted or section.key in keys)


def selected_stage_numbers(text, numbers):
    wanted = set()
    for item in re.split(r"\s*,\s*", text.strip()) if text.strip() else ():
        match = re.fullmatch(r"([0-9]{1,12})(?:\s*[-\u2013\u2014]\s*([0-9]{1,12}))?", item)
        if not match or not int(match[1]) or (match[2] is not None and not int(match[2])):
            raise ValueError(f"Invalid stage selection: {item or '(empty entry)'}. Use e.g. 2, 5-7.")
        start = int(match[1])
        if match[2] is None:
            if start not in numbers:
                raise ValueError(f"Stage {start} is not available.")
            wanted.add(start)
        else:
            start, end = sorted((start, int(match[2])))
            wanted.update(number for number in numbers if start <= number <= end)
    return wanted


class PhotoResolver:
    """Exact references first; use a unique Unicode-equivalent component if needed."""

    def __init__(self, source):
        self.bases = tuple(dict.fromkeys((source.project_dir, source.control_file.parent)))
        self.indexes = {}

    def resolve(self, name):
        path = Path(name).expanduser()
        candidates = [path] if path.is_absolute() else [base / path for base in self.bases]
        for candidate in candidates:
            if candidate.is_file():
                return candidate.resolve()
        for candidate in candidates:
            parent = Path(candidate.anchor)
            for component in candidate.parts[1:]:
                direct = parent / component
                if direct.exists():
                    parent = direct
                    continue
                if not parent.is_dir():
                    break
                if parent not in self.indexes:
                    self.indexes[parent] = FilenameIndex(parent.iterdir())
                match = self.indexes[parent].match(component)
                if match.status == "ambiguous":
                    raise AmbiguousFilenameError(name, match.candidates)
                if match.path is None:
                    break
                parent = match.path
            else:
                if parent.is_file():
                    return parent.resolve()
        raise FileNotFoundError("File not found")


@dataclass(frozen=True)
class Photo:
    reference: PhotoReference
    path: Path
    ratio: float
    signature: tuple
    dimensions: tuple[int, int] | None = None
    prepared_path: Path | None = None
    spool: object = field(default=None, repr=False, compare=False)


def _signature(path):
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_dev, stat.st_ino, stat.st_ctime_ns


def _image_source(path):
    from Foundation import NSURL
    from Quartz import CGImageSourceCreateWithURL, kCGImageSourceShouldCache
    return CGImageSourceCreateWithURL(NSURL.fileURLWithPath_(str(path)), {kCGImageSourceShouldCache: False})


def _thumbnail(source, size):
    from Quartz import (CGImageSourceCreateThumbnailAtIndex, kCGImageSourceCreateThumbnailFromImageAlways,
                        kCGImageSourceCreateThumbnailWithTransform, kCGImageSourceShouldCacheImmediately,
                        kCGImageSourceThumbnailMaxPixelSize)
    return CGImageSourceCreateThumbnailAtIndex(source, 0, {
        kCGImageSourceCreateThumbnailFromImageAlways: True,
        kCGImageSourceCreateThumbnailWithTransform: True,
        kCGImageSourceShouldCacheImmediately: True,
        kCGImageSourceThumbnailMaxPixelSize: size,
    })


def _photo_dimensions(path, *, validate=True):
    from Quartz import CGImageSourceCopyPropertiesAtIndex
    source = _image_source(path)
    properties = CGImageSourceCopyPropertiesAtIndex(source, 0, None) if source is not None else None
    width, height = (int((properties or {}).get(key, 0)) for key in ("PixelWidth", "PixelHeight"))
    if not width or not height:
        raise ValueError("Unreadable image")
    if validate:
        _checked_thumbnail(source, 128)
    if int(properties.get("Orientation", 1)) in (5, 6, 7, 8):
        width, height = height, width
    return width, height


def _checked_thumbnail(source, size):
    from Quartz import CGImageSourceGetStatusAtIndex, kCGImageStatusComplete

    image = _thumbnail(source, size) if source is not None else None
    if image is None or CGImageSourceGetStatusAtIndex(source, 0) != kCGImageStatusComplete:
        raise ValueError("Unreadable image")
    return image


def inspect_photos(source, sections, cancel, progress, *, cache=None):
    """Read dimensions for layout; combined reports validate when preparing print images."""
    import objc

    resolver = PhotoResolver(source)
    inspected, results, errors = {}, [], []
    resolved = {}
    total = sum(len(section.photos) for section in sections)
    progress.start_phase("Checking photos", total, "Reading dimensions for page layout" if cache is not None
                         else "Reading image dimensions and checking readability")
    for section in sections:
        photos = []
        for reference in section.photos:
            check_cancelled(cancel)
            with objc.autorelease_pool():
                try:
                    if reference.name not in resolved:
                        resolved[reference.name] = resolver.resolve(reference.name)
                    path = resolved[reference.name]
                    if path not in inspected:
                        try:
                            signature = _signature(path)
                            dimensions = cache.dimensions(path, signature) if cache is not None else None
                            if dimensions is None:
                                dimensions = _photo_dimensions(path, validate=cache is None)
                                if _signature(path) != signature:
                                    raise ValueError("File changed while it was being read")
                            width, height = dimensions
                            inspected[path] = (width / height, signature, dimensions)
                        except (OSError, ValueError, TypeError) as exc:
                            inspected[path] = str(exc)
                    media = inspected[path]
                    if isinstance(media, str):
                        raise ValueError(media)
                    photos.append(Photo(reference, path, *media))
                except (OSError, ValueError) as exc:
                    errors.append(f"Row {reference.row}: {reference.name} ({exc})")
            progress.advance_phase()
        if photos:
            results.append(replace(section, photos=tuple(photos)))
    return tuple(results), tuple(errors)


@dataclass(frozen=True)
class PhotoPlacement:
    photo: Photo
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True)
class PhotoPage:
    section: PhotoSection
    first: bool
    placements: tuple


@dataclass(frozen=True)
class PhotoReportOptions:
    title: str
    density: int = DEFAULT_DENSITY
    orientation: str = "portrait"
    language: str = "en"
    output_format: str = "pdf"
    dpi: int = 200
    word_dpi: int = DEFAULT_WORD_PHOTO_DPI

    def __post_init__(self):
        if self.output_format == "docx" and self.word_dpi not in WORD_PHOTO_RESOLUTIONS:
            raise ValueError("Choose a supported Word photo resolution.")

    @property
    def size(self):
        portrait = (210 * 72 / 25.4, 297 * 72 / 25.4)
        return portrait[::-1] if self.orientation == "landscape" else portrait


def _arrange(photos, width, height, heading_height=HEADING_HEIGHT):
    """Choose near-equal row heights and fit the framed mosaic as a unit."""
    ratios = [photo.ratio for photo in photos]
    target_height = math.sqrt(width * height / sum(ratios))
    prefix = [0.]
    for ratio in ratios:
        prefix.append(prefix[-1] + ratio)
    count = len(photos)
    gutter = 2 * PHOTO_BORDER_PT
    # Keep one best partition per (row count, photos consumed).
    scores = {0: (0., ())}
    layouts = []
    for _ in range(count):
        next_scores = {}
        for end in range(1, count + 1):
            for start, (cost, rows) in scores.items():
                if start >= end:
                    continue
                row_height = (width - (end - start) * gutter) / (prefix[end] - prefix[start])
                trial = cost + (end - start) * math.log(row_height / target_height) ** 2
                if end not in next_scores or trial < next_scores[end][0]:
                    next_scores[end] = trial, rows + ((start, end, row_height),)
        scores = next_scores
        if count not in scores:
            break
        cost, rows = scores[count]
        natural_height = sum(row[2] + gutter for row in rows)
        scale = min(1., height / natural_height)
        coverage = scale * scale * natural_height / height
        layouts.append((1 - coverage + .10 * cost / count, rows, scale))
    _, rows, scale = min(layouts, key=lambda layout: layout[0])
    border = PHOTO_BORDER_PT * scale
    y = PAGE_VERTICAL + heading_height + border
    placements = []
    for start, end, row_height in rows:
        h = row_height * scale
        x = PAGE_SIDE + (width - width * scale) / 2 + border
        for photo in photos[start:end]:
            w = h * photo.ratio
            placements.append(PhotoPlacement(photo, x, y, w, h))
            x += w + 2 * border
        y += h + 2 * border
    return tuple(placements)


def plan_photo_pages(sections, options, cancel=None, *, heading_height=None, allow_extra_photos=True):
    from report_page_flow import relaxed_photo_limit

    width, height = options.size
    width -= 2 * PAGE_SIDE
    height -= 2 * PAGE_VERTICAL
    density = options.density
    if not 1 <= density <= MAX_DENSITY:
        raise ValueError(f"Choose between 1 and {MAX_DENSITY} photos per page.")
    for section in sections:
        count = len(section.photos)
        if not count:
            continue
        heading = HEADING_HEIGHT if heading_height is None else heading_height
        if heading_height is None and options.output_format == "docx":
            from report_word_headings import LINE, balanced_heading

            heading = max(heading, 15 + LINE * len(balanced_heading(section.label(options.language), width)))
        pages = (count + density - 1) // density
        if allow_extra_photos:
            relaxed = relaxed_photo_limit(density)
            pages = min(pages, (count + relaxed - 1) // relaxed)
        start = 0
        for index in range(1, pages + 1):
            check_cancelled(cancel)
            # Round cumulative boundaries to spread the extra photos across the stage.
            end = (index * count + pages // 2) // pages
            yield PhotoPage(section, index == 1, _arrange(section.photos[start:end], width, height - heading, heading))
            start = end


def _print_jpeg(photo, size, *, quality=.91):
    if photo.prepared_path is not None:
        return photo.prepared_path.read_bytes()
    if _signature(photo.path) != photo.signature:
        raise ValueError(f"{photo.path.name} changed after the photo check. Run Export again.")
    image = _checked_thumbnail(_image_source(photo.path), size)
    if _signature(photo.path) != photo.signature:
        raise ValueError(f"{photo.path.name} changed while it was being read. Run Export again.")
    return _encode_photo_jpeg(image, photo.path.name, quality)


def _encode_photo_jpeg(image, name, quality):
    from Foundation import NSMutableData
    from Quartz import (CGColorCreateGenericRGB, CGImageDestinationAddImage, CGImageDestinationCreateWithData,
                        CGImageDestinationFinalize, kCGImageDestinationBackgroundColor,
                        kCGImageDestinationLossyCompressionQuality)
    data = NSMutableData.data()
    destination = CGImageDestinationCreateWithData(data, "public.jpeg", 1, None)
    if destination is None:
        raise ValueError("Could not create a print image.")
    CGImageDestinationAddImage(destination, image, {
        kCGImageDestinationLossyCompressionQuality: quality,
        kCGImageDestinationBackgroundColor: CGColorCreateGenericRGB(1., 1., 1., 1.),
    })
    if not CGImageDestinationFinalize(destination):
        raise ValueError(f"Could not prepare {name} for printing.")
    return bytes(data)


def _print_size(placement, dpi):
    return max(1, min(4096, math.ceil(max(placement.width, placement.height) * dpi / 72)))


def prepare_print_photos(sections, preparation_pages, dpi, output_format, cache, cancel, progress):
    """Validate at print resolution, once per source, and keep the result for both writers."""
    import objc
    from report_photo_cache import PreparedPhotoSpool

    sizes = {}
    sources = {}
    for page in preparation_pages:
        check_cancelled(cancel)
        for placement in page.placements:
            photo = placement.photo
            key = photo.path, photo.signature
            sources[key] = photo
            size = min(_print_size(placement, dpi), max(photo.dimensions))
            sizes[key] = max(sizes.get(key, 0), size)
    if not sources:
        return (), ()
    spool = PreparedPhotoSpool(cache)
    quality = .84 if output_format == "docx" else .91
    prepared = {}
    hits = 0
    progress.start_phase("Preparing print images", len(sources), "Validating photos at export resolution")
    try:
        for key, photo in sources.items():
            check_cancelled(cancel)
            size, target = sizes[key], spool.target()
            try:
                if _signature(photo.path) != photo.signature:
                    raise ValueError("File changed while it was being read")
                if cache.pin(photo, size, quality, target):
                    hits += 1
                else:
                    with objc.autorelease_pool():
                        target.write_bytes(_print_jpeg(photo, size, quality=quality))
                    cache.remember(photo, photo.dimensions, size, quality, target)
                prepared[key] = target
            except (ValueError, TypeError) as exc:
                prepared[key] = str(exc)
            except (FileNotFoundError, PermissionError) as exc:
                if Path(exc.filename or "") != photo.path:
                    raise
                prepared[key] = str(exc)
            progress.advance_phase(f"{hits:,} cached; checking the remaining photos")
        result, errors = [], []
        for section in sections:
            check_cancelled(cancel)
            photos = []
            for photo in section.photos:
                value = prepared[(photo.path, photo.signature)]
                if isinstance(value, Path):
                    photos.append(replace(photo, prepared_path=value, spool=spool))
                else:
                    ref = photo.reference
                    errors.append(f"Row {ref.row}: {ref.name} ({value})")
            if photos:
                result.append(replace(section, photos=tuple(photos)))
        return tuple(result), tuple(errors)
    finally:
        cache.prune()


def draw_pdf_photo(context, height, placement, dpi):
    import Quartz as q

    jpeg = _print_jpeg(placement.photo, _print_size(placement, dpi))
    provider = q.CGDataProviderCreateWithCFData(jpeg)
    image = q.CGImageCreateWithJPEGDataProvider(provider, None, True, q.kCGRenderingIntentDefault)
    if image is None:
        raise ValueError(f"Could not render {placement.photo.path.name}.")
    q.CGContextDrawImage(context, q.CGRectMake(placement.x, height - placement.y - placement.height,
                                              placement.width, placement.height), image)


def fit_photo_heading(value, width, size, weight="normal"):
    """Measure a single line in page points and leave long names ellipsized."""
    from matplotlib.backends.backend_agg import RendererAgg
    from matplotlib.font_manager import FontProperties
    value = " ".join(value.split())
    renderer = RendererAgg(1, 1, 72)
    font = FontProperties(family="Arial", size=size, weight=weight)
    def measure(text):
        return renderer.get_text_width_height_descent(text, font, False)[0]
    if measure(value) <= width:
        return value
    lo, hi = 0, len(value)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(value[:mid] + "\N{HORIZONTAL ELLIPSIS}") <= width:
            lo = mid
        else:
            hi = mid - 1
    return value[:lo].rstrip() + "\N{HORIZONTAL ELLIPSIS}"


def _heading(options, page):
    width = options.size[0] - 2 * PAGE_SIDE - 10
    label = page.section.label(options.language)
    if not page.first:
        label = report_text(options.language, "{section} (continued)", section=label)
    return fit_photo_heading(options.title, width, 11), fit_photo_heading(label, width, 17, "bold")


def _write_pdf(path, pages, options, cancel, progress):
    import objc
    import Quartz as q
    from Foundation import NSURL
    from plot_rendering import new_figure, serialized_plotting

    width, height = options.size

    @serialized_plotting
    def page_text_pdf(page, number):
        title, section = _heading(options, page)
        figure = new_figure(figsize=(width / 72, height / 72), dpi=72)
        for value, top, size, weight in ((title, 0, 11, "normal"), (section, 15, 17, "bold")):
            figure.text(PAGE_SIDE / width, 1 - (PAGE_VERTICAL + top) / height, value, va="top",
                        fontsize=size, family="Arial", fontweight=weight, color="#23394e", parse_math=False)
        figure.text(.5, 16 / height, str(number), ha="center", va="bottom",
                    fontsize=10, family="Arial", color="#202c36")
        buffer = BytesIO()
        figure.savefig(buffer, format="pdf", transparent=True)
        figure.clear()
        return buffer.getvalue()

    with objc.autorelease_pool():
        box = q.CGRectMake(0, 0, width, height)
        context = q.CGPDFContextCreateWithURL(NSURL.fileURLWithPath_(str(path)), box,
                                             {q.kCGPDFContextTitle: options.title, q.kCGPDFContextCreator: "myCamino"})
        if context is None:
            raise OSError("Could not create the PDF file.")
        try:
            for index, page in enumerate(pages, 1):
                check_cancelled(cancel)
                _page_progress(progress, page, options)
                with objc.autorelease_pool():
                    q.CGContextBeginPage(context, None)
                    q.CGContextSaveGState(context)
                    provider = q.CGDataProviderCreateWithCFData(page_text_pdf(page, index))
                    header = q.CGPDFDocumentCreateWithProvider(provider)
                    if header is None:
                        raise ValueError("Could not render the PDF heading.")
                    q.CGContextDrawPDFPage(context, q.CGPDFDocumentGetPage(header, 1))
                    q.CGContextRestoreGState(context)
                    for placement in page.placements:
                        check_cancelled(cancel)
                        draw_pdf_photo(context, height, placement, options.dpi)
                    q.CGContextEndPage(context)
                progress.finish_unit()
        finally:
            q.CGPDFContextClose(context)
    check_cancelled(cancel)
    progress.saving()


def _insert_word_photo(paragraph, placement, part, identifier):
    from docx.opc.constants import RELATIONSHIP_TYPE
    from docx.oxml.shape import CT_Inline
    from docx.shared import Pt

    relationship = paragraph.part.relate_to(part, RELATIONSHIP_TYPE.IMAGE)
    filename = placement.photo.path.name
    inline = CT_Inline.new_pic_inline(identifier, relationship, filename, Pt(placement.width), Pt(placement.height))
    inline.docPr.set("descr", filename)
    run = paragraph.add_run()
    run.font.size = Pt(1)
    run._r.add_drawing(inline)


def word_photo_inserter(directory, dpi, cancel):
    import objc
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part

    class PrintImagePart(Part):
        # Word needs all relationships at save time, not all image bytes in memory.
        def __init__(self, index, scratch_path):
            super().__init__(PackURI(f"/word/media/photo{index}.jpeg"), "image/jpeg")
            self.scratch_path = scratch_path

        @property
        def blob(self):
            check_cancelled(cancel)
            return self.scratch_path.read_bytes()

    parts = {}
    identifier = 0

    def insert(paragraph, placement):
        nonlocal identifier
        check_cancelled(cancel)
        photo = placement.photo
        size = _print_size(placement, dpi)
        key = photo.prepared_path or (photo.path, photo.signature, size)
        if key not in parts:
            n = len(parts) + 1
            scratch_path = photo.prepared_path
            if scratch_path is None:
                scratch_path = Path(directory) / f"photo{n}.jpeg"
                with objc.autorelease_pool():
                    scratch_path.write_bytes(_print_jpeg(photo, size, quality=.84))
            parts[key] = PrintImagePart(n, scratch_path)
        identifier += 1
        # python-docx assigns later map pictures above the largest existing ID.
        _insert_word_photo(paragraph, placement, parts[key], 1_000_000_000 - identifier)

    return insert


def append_word_photo_rows(document, section, placements, insert, *, on_first=None):
    from report_word_rows import append_picture_row, photo_rows

    left = section.left_margin.pt
    width = (section.page_width - section.left_margin - section.right_margin) / 12700
    for i, (row, widths) in enumerate(photo_rows(placements, width, left)):
        cells = append_picture_row(document, widths, vertical_gap=2 * PHOTO_BORDER_PT)
        if i == 0 and on_first is not None:
            on_first(cells[0])
        for cell, placement in zip(cells[1::2], row):
            insert(cell, placement)


def _write_word(path, pages, options, cancel, progress, *, volume=None):
    from docx.shared import Pt
    from gpx_word_summary import report_document
    from plot_rendering import PLOT_RENDER_LOCK
    from report_word_headings import add_word_heading

    document, section = report_document(options.title, options.language, options.orientation, "Photo report")
    # Use the same physical page and margins as the PDF.
    section.page_width, section.page_height = (Pt(dimension) for dimension in options.size)
    with TemporaryDirectory(prefix="mycamino-photo-report-") as directory:
        insert = word_photo_inserter(directory, options.word_dpi, cancel)
        for index, page in enumerate(pages, 1):
            check_cancelled(cancel)
            _page_progress(progress, page, options, volume=volume)
            with PLOT_RENDER_LOCK:
                title, label = _heading(options, page)
            top = document.add_paragraph()
            if index != 1:
                top.paragraph_format.page_break_before = True
            top.paragraph_format.keep_with_next = True
            top.paragraph_format.space_before = top.paragraph_format.space_after = Pt(0)
            top.paragraph_format.line_spacing = Pt(15)
            top.add_run(title).font.size = Pt(11)
            if page.first:
                heading = add_word_heading(document, section, page.section.label(options.language))
            else:
                heading = document.add_paragraph()
                heading.paragraph_format.line_spacing = Pt(21)
                run = heading.add_run(label)
                run.bold = True
                run.font.size = Pt(17)
            heading.paragraph_format.keep_with_next = True
            heading.paragraph_format.space_before = heading.paragraph_format.space_after = Pt(0)
            append_word_photo_rows(document, section, page.placements, insert)
            progress.finish_unit()
        progress.saving()
        if volume:
            progress(f"Saving Word volume {volume[0]} of {volume[1]}...")
        check_cancelled(cancel)
        document.save(path)


def _page_progress(progress, page, options, *, volume=None):
    state = progress.snapshot()
    prefix = f"Volume {volume[0]}/{volume[1]}, page" if volume else "Page"
    progress(f"{prefix} {state.current + 1:,} of {state.total - 1:,}: {page.section.label(options.language)}")


def export_photo_report(path, sections, options, cancel, progress):
    progress("Planning photo pages...")
    # Placements contain only dimensions. Each writer decodes one image at a time.
    pages = tuple(plan_photo_pages(sections, options, cancel))
    if not pages:
        raise ValueError("No photos are available for this report.")
    progress.update(current=0, total=len(pages) + 1)
    with atomic_report_output(path, cancel) as temporary:
        writer = _write_word if options.output_format == "docx" else _write_pdf
        writer(temporary, pages, options, cancel, progress)
    progress.saved()
    return Path(path)


def plan_word_volumes(sections):
    """Keep control-file stage blocks indivisible, even above the volume target."""
    volumes, current, photo_count = [], [], 0
    for section in sections:
        count = len(section.photos)
        if not count:
            continue
        if current and photo_count + count > WORD_VOLUME_PHOTO_LIMIT:
            volumes.append(tuple(current))
            current, photo_count = [], 0
        current.append(section)
        photo_count += count
    if current:
        volumes.append(tuple(current))
    return tuple(volumes)


def _publish_volume_directory(staging, path, cancel):
    import ctypes

    # macOS atomic directory rename with no replacement, even for an empty existing folder.
    rename_exclusive = ctypes.CDLL(None, use_errno=True).renamex_np
    rename_exclusive.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
    rename_exclusive.restype = ctypes.c_int
    base = path.parent / f"{path.stem}-volumes"
    number = 1
    while True:
        check_cancelled(cancel)
        destination = base if number == 1 else base.with_name(f"{base.name}-{number}")
        if rename_exclusive(os.fsencode(staging), os.fsencode(destination), 0x4) == 0:  # RENAME_EXCL
            return destination
        error = ctypes.get_errno()
        if error != errno.EEXIST:
            raise OSError(error, os.strerror(error), str(destination))
        number += 1


def export_photo_volumes(path, volumes, options, cancel, progress):
    """Return all published Word paths, or leave no visible set on failure."""
    if options.output_format != "docx":
        raise ValueError("Only Word photo exports support volumes.")
    path = Path(path)
    progress("Planning photo volumes...")
    planned = tuple(tuple(plan_photo_pages(volume, options, cancel)) for volume in volumes)
    planned = tuple(pages for pages in planned if pages)
    if not planned:
        raise ValueError("No photos are available for this report.")
    progress.update(current=0, total=sum(map(len, planned)) + 1)
    names = tuple(f"{path.stem}-{index:02d}.docx" for index in range(1, len(planned) + 1))
    check_cancelled(cancel)
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".photo-volumes-", dir=path.parent) as stage_root:
        staging = Path(stage_root) / "complete"
        staging.mkdir()
        for index, (name, pages) in enumerate(zip(names, planned), 1):
            check_cancelled(cancel)
            _write_word(staging / name, pages, options, cancel, progress, volume=(index, len(planned)))
        progress("Publishing Word volumes...")
        destination = _publish_volume_directory(staging, path, cancel)
    progress.saved()
    return tuple(destination / name for name in names)
