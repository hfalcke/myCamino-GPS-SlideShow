"""Background image and sidecar requests for the retained media viewer."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from control_preview_cache import ThumbnailIdentity, decode_media_preview, thumbnail_path
from plot_metadata_utils import (
    compact_weather_summary, legacy_media_sidecar_path, media_sidecar_path,
    media_viewer_capture, media_viewer_place, read_media_viewer_sidecar,
)

VIDEO_SUFFIXES = frozenset(".mov .mp4 .m4v .avi .mkv .3gp .3g2 .mpg .mpeg .mts .m2ts .wmv".split())


@dataclass(frozen=True)
class ViewerMetadata:
    capture: str = ""
    when: datetime | None = None
    gps: str = ""
    place: str = ""
    short_place: str = ""
    weather: str = ""


def _signature(path):
    try:
        stat = path.stat()
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns
    except OSError:
        return None


def load_viewer_metadata(path, cached=None):
    signature = tuple(_signature(candidate) for candidate in (media_sidecar_path(path), legacy_media_sidecar_path(path)))
    if cached is not None and cached[0] == signature:
        return cached
    payload = read_media_viewer_sidecar(path)
    capture, when = media_viewer_capture(payload)
    try:
        gps = f"{float(payload['latitude']):.6f}, {float(payload['longitude']):.6f}"
    except (KeyError, ValueError, TypeError):
        gps = ""
    place = payload.get("place")
    short_place = media_viewer_place(payload)
    place = place.strip() if short_place and isinstance(place, str) else short_place
    return signature, ViewerMetadata(capture, when, gps, place, short_place, compact_weather_summary(payload))


def load_viewer_image(path, dimension, cached=None, deliver_preview=None):
    signature = _signature(path)
    if cached is not None and cached[0] == signature:
        return cached
    if signature is None:
        return signature, None
    if deliver_preview is not None:
        identity = ThumbnailIdentity(str(path.resolve(strict=False)), signature[2], signature[3])
        small = thumbnail_path(identity)
        if small.is_file():
            preview = decode_media_preview(small, identity.maximum_dimension)
            if preview is not None:
                deliver_preview(preview)
    return signature, decode_media_preview(path, dimension)


def neighbor_indexes(index, count, direction):
    """Current item first, then two in the travel direction and one behind."""
    return tuple(dict.fromkeys((index + offset * direction) % count for offset in (0, 1, 2, -1))) if count else ()


def viewer_sort_order(items, by_date, cancelled=None):
    def key(index):
        item = items[index]
        path = Path(item["path"])
        name = path.name.casefold(), str(path).casefold()
        if not by_date:
            return name
        when = item.get("sort_datetime")
        if when is None:
            when = load_viewer_metadata(path)[1].when
        try:
            return when.timestamp(), name
        except (AttributeError, OSError, OverflowError, ValueError):
            return float("inf"), name

    keys = []
    for index in range(len(items)):
        if cancelled is not None and cancelled.is_set():
            return ()
        keys.append(key(index))
    return tuple(sorted(range(len(items)), key=keys.__getitem__))
