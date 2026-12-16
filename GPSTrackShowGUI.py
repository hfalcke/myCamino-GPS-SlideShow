#!/Users/falcke/Dropbox/Documents/Python/trackit/.venv/bin/python
"""Native macOS controller window for GPX adventure setup."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import shutil
import subprocess
import sys
import re
import tempfile
import threading
import time
from copy import copy
from dataclasses import replace
from datetime import datetime
from pathlib import Path

# A directly executed Python file is normally known only as ``__main__``.
# Register its canonical name before defining any PyObjC classes so map-first
# code cannot import this file a second time and register those classes twice.
if __name__ == "__main__":
    sys.modules.setdefault("GPSTrackShowGUI", sys.modules[__name__])

import objc
from apple_media_metadata import convert_image_to_jpeg
from runtime_distribution import is_app_store_build
from AppKit import (
    NSApp,
    NSApplication,
    NSApplicationActivationPolicyRegular,
    NSBackingStoreBuffered,
    NSBezierPath,
    NSBox,
    NSBoxSeparator,
    NSButton,
    NSButtonCell,
    NSButtonTypeRadio,
    NSButtonTypeSwitch,
    NSColor,
    NSColorSpace,
    NSColorWell,
    NSComboBox,
    NSFont,
    NSFontAttributeName,
    NSFontManager,
    NSForegroundColorAttributeName,
    NSGraphicsContext,
    NSImage,
    NSImageAlignCenter,
    NSImageCell,
    NSImageScaleProportionallyUpOrDown,
    NSImageView,
    NSImageNameFolder,
    NSMakePoint,
    NSMakeRect,
    NSMenu,
    NSMenuItem,
    NSModalResponseOK,
    NSOpenPanel,
    NSPasteboard,
    NSPopUpButton,
    NSProgressIndicator,
    NSScrollView,
    NSShadow,
    NSSavePanel,
    NSSearchField,
    NSSecureTextField,
    NSScreen,
    NSSortDescriptor,
    NSStepper,
    NSTableColumn,
    NSTableView,
    NSTableViewSolidVerticalGridLineMask,
    NSTextField,
    NSTextView,
    NSView,
    NSViewHeightSizable,
    NSViewMaxXMargin,
    NSViewMaxYMargin,
    NSViewMinXMargin,
    NSViewMinYMargin,
    NSViewWidthSizable,
    NSWindow,
    NSWindowStyleMaskClosable,
    NSWindowStyleMaskMiniaturizable,
    NSWindowStyleMaskResizable,
    NSWindowStyleMaskTitled,
    NSAlert,
    NSWorkspace,
    NSControlTextDidEndEditingNotification,
    NSControlStateValueOff,
    NSControlStateValueOn,
    NSDragOperationMove,
    NSEventModifierFlagCommand,
    NSEventModifierFlagControl,
    NSEventModifierFlagOption,
    NSEventModifierFlagShift,
    NSEventTypeKeyDown,
    NSItalicFontMask,
    NSBoldFontMask,
    NSPasteboardTypeString,
    NSTableViewDropAbove,
    NSTerminateCancel,
    NSTerminateNow,
)
from Foundation import NSDate, NSIndexSet, NSObject, NSAttributedString, NSMakeSize, NSNotificationCenter, NSRunLoop, NSString, NSURL, NSPredicate, NSTimer, NSUserDefaults

from beta_notice import (
    BETA_NOTICE_PREFERENCE_KEY,
    BETA_NOTICE_VERSION,
    BUG_REPORT_URL,
    FEATURE_REQUEST_URL,
    beta_notice_should_be_shown,
)
from application_metadata import compact_version_label, full_version_label
from cocoa_native_menus import (
    WindowMenuCoordinator,
    add_menu,
    configure_mycamino_branding,
    menu_item,
    retire_owned_windows,
)
from cocoa_application_news import install_application_news
from network_availability import network_availability
from media_import_utils import MediaImportResult, accepted_media_paths, import_media_files

from cocoa_media_viewer import shared_media_viewer

from GetGeoLocations import (
    GPS_NOT_AVAILABLE,
    PLACE_NOT_AVAILABLE,
    PLACE_FAILED,
    PLACE_NOT_REQUESTED,
    ControlFileUpdateConflict,
    ProcessingCancelled as GeoLocationsCancelled,
    analyze_control_file_updates,
    analyze_open_control_simplification,
    analyze_track_map_reference_updates,
    build_sorted_output_path,
    commit_control_file_update_plan,
    discover_control_media_membership,
    discover_media_update_candidates,
    index_media_file_identities,
    load_tracks_summary,
    normalize_filename_for_match,
    parse_control_file_entries,
    media_map_specs_from_control_entries,
    control_media_points,
    media_map_output_filename,
    project_map_plan_from_sidecars,
    project_control_plan_text,
    render_project_map_plan,
    render_stage_map_specs,
    playback_track_map_specs,
    project_map_spec_is_current,
    map_covers_attached_media,
    stage_map_background_is_current,
    render_media_map_specs,
    run_with_options as run_geolocations_with_options,
    track_endpoint_entry_matches,
)
from control_media_inventory import (
    build_control_media_inventory_payload,
    classify_project_media,
    control_media_inventory_path,
    load_control_media_inventory,
    mark_imported_media,
    write_control_media_inventory,
)
from control_preview_cache import (
    ThumbnailIdentity,
    ThumbnailMemoryCache,
    create_or_reuse_thumbnail,
    prune_thumbnail_cache,
)
from gpx_tracks_table import (
    MINIMUM_MAP_SHORT_DIMENSION_M,
    media_coordinates_fingerprint,
    media_map_metadata_matches_coordinates,
    media_overview_fingerprint,
    parse_track_selection,
    parse_gpx_file,
    prepare_with_options,
    execute_run_context,
    execute_map_variants_from_context,
    run_with_options as run_gpx_tracks_table_with_options,
    render_media_overview_map,
    sanitize_filename_component,
    selected_track_numbers,
    upgrade_timed_track_sidecars,
)
from plot_metadata_utils import (
    compact_weather_summary,
    media_sidecar_freshness,
    read_photo_metadata,
    read_plot_metadata,
    read_table_data,
    validate_media_sidecar,
)
from slideshow_startup import (
    file_signature, options_signature, validate_startup, derived_track_issues,
    referenced_control_map_assets,
)
from filename_matching import FilenameIndex, filename_comparison_key
from cocoa_button_style import apply_liquid_glass_button_style, make_liquid_glass_button
from cocoa_table_editing import make_table_text_cell, make_table_combo_box_cell
from video_audio_normalization import (
    GENERATED_DIRECTORY_NAMES,
    NormalizationSettings,
    is_generated_media_path,
    normalization_status,
    normalize_project_videos,
)
from track_map_layout_utils import (
    DEFAULT_TRACK_EDGE_MARGIN_FRACTION,
    resolve_track_map_variant,
    time_lapse_track_map_name,
)
from project_media_watcher import ProjectMediaWatcher, discover_project_media
from adventure_parameters import (
    PARAMETER_SPECS,
    SECTION_ORDER,
    SPECS_BY_KEY,
    add_accepted_render_signature,
    changed_parameter_keys,
    default_parameters,
    map_affecting_parameter_keys,
    map_render_signature_matches,
    normalize_parameter_signature,
    normalize_parameter_value,
    normalize_parameters,
    normalize_speedometer_mode,
    parameter_payload,
    parameter_subset,
    parameter_signatures_match,
    validate_parameters,
    visible_specs_for_section,
)
from cocoa_parameter_editor import CocoaParameterEditor
from cocoa_map_provider_setup import configure_hosted_provider, run_map_provider_setup
from cocoa_gpx_recovery import recover_missing_adventure_gpx
from gpx_adventure_identity import build_gpx_identity
from json_storage import atomic_write_json, atomic_write_text
from adventure_files import (
    ADVENTURE_FORMAT_VERSION,
    AdventureFormatError,
    discover_adventure_candidates,
    filename_base as adventure_filename_base,
    open_adventure,
    resolve_adventure_location,
    project_file_names,
    rename_or_copy_adventure,
    shared_references,
    validate_adventure_payload,
)
from cocoa_adventure_chooser import choose_adventure
from audio_playlist import (
    AUDIO_EXTENSIONS,
    album_directories,
    audio_files_in_directory,
    generated_playlist_text,
    load_audio_playlist,
    updated_playlist_text,
)
from slideshow_control_format import (
    CONTROL_TRANSITIONS,
    CaptionDirective,
    CaptionSyntaxError,
    ControlSyntaxError,
    FontSyntaxError,
    MusicSyntaxError,
    AudioSelectionSyntaxError,
    compile_repeat_ranges,
    control_labels,
    parse_caption_parameters,
    parse_control_parameters,
    parse_font_parameters,
    parse_music_parameters,
    parse_audio_selection_parameters,
    serialize_caption_parameters,
    serialize_control_parameters,
    serialize_font_parameters,
    split_disabled_control_line,
)
from map_overlay import MAP_CONTENT_VERSION, map_uses_dynamic_overlays
from track_types import type_color_palette
from track_asset_relink import (
    reconcile_track_sidecars,
    relink_numbered_track_assets,
)
from map_provider_utils import (
    DEFAULT_TILE_CACHE_DIR,
    TileCacheMissError,
    contextily_provider,
    provider_requires_credential,
    read_provider_credential,
    store_provider_credential,
    provider_tile_url,
)
from historical_weather import (
    WeatherCancelled,
    WeatherOptions,
    enrich_media_weather,
)
from map_tile_cache import cache_for, cache_job
from map_provider_setup import (
    load_map_provider_preference,
    save_map_provider_preference,
    validate_custom_xyz_access,
    validate_custom_xyz_configuration,
    validate_provider_credential,
)
from workflow_assistant import (
    assistant_bubble_size,
    assistant_stage_uses_text_input,
    bubble_geometry,
    detected_gpx_choices,
    next_assistant_stage,
    normalize_assistant_state,
    relocated_bubble_geometry,
)
from license_resources import read_license_document


class ProjectStatusRefreshSuperseded(Exception):
    """Stop an obsolete cooperative project-status calculation."""


def resolve_gui_startup_paths(project_directory=None, startup_path=None):
    """Classify the optional positional path as an Adventure or project directory."""
    project_dir = (
        Path(str(project_directory)).expanduser().resolve(strict=False)
        if project_directory
        else None
    )
    adventure_file = None
    if startup_path:
        candidate = Path(str(startup_path)).expanduser().resolve(strict=False)
        if candidate.is_dir():
            if project_dir is not None and project_dir != candidate:
                raise ValueError(
                    "The positional project directory and --project-directory refer to different directories."
                )
            project_dir = candidate
        else:
            adventure_file = candidate
    return project_dir, adventure_file


PHOTOS_FRAMEWORK_AVAILABLE = True
try:
    objc.loadBundle("Photos", globals(), bundle_path="/System/Library/Frameworks/Photos.framework")
    PHAsset = objc.lookUpClass("PHAsset")
    PHAssetCollection = objc.lookUpClass("PHAssetCollection")
    PHAssetResource = objc.lookUpClass("PHAssetResource")
    PHContentEditingInputRequestOptions = objc.lookUpClass("PHContentEditingInputRequestOptions")
    PHFetchOptions = objc.lookUpClass("PHFetchOptions")
    PHPhotoLibrary = objc.lookUpClass("PHPhotoLibrary")
except Exception:
    PHOTOS_FRAMEWORK_AVAILABLE = False
    PHAsset = None
    PHAssetCollection = None
    PHAssetResource = None
    PHContentEditingInputRequestOptions = None
    PHFetchOptions = None
    PHPhotoLibrary = None


PROGRAM_TITLE = "myCamino GPS Track Show"
MIN_WINDOW_WIDTH = 920
MIN_WINDOW_HEIGHT = 560
PREFERRED_WINDOW_HEIGHT = 642
MAIN_HEADER_HEIGHT = 76.0
MAIN_FOOTER_HEIGHT = 78.0
MAIN_FOOTER_PROGRESS_HEIGHT = 100.0
LABEL_WIDTH = 140.0
BUTTON_WIDTH = 110.0
FILE_BUTTON_WIDTH = 28.0
EDIT_BUTTON_WIDTH = 150.0
SMALL_BUTTON_WIDTH = 90.0
PLOT_BUTTON_WIDTH = 110.0
FIELD_HEIGHT = 28.0
PADDING = 18.0
BLOCK_GAP = 8.0
INNER_GAP = 10.0
ROW_GAP = 8.0
DESCRIPTION_HEIGHT = 48.0
STATUS_HEIGHT = 24.0
PROGRESS_HEIGHT = 18.0
PLOT_VIEWER_CAPTION_HEIGHT = 32.0
SECTION_STATUS_SIZE = 24.0
MEDIA_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".gif", ".tif", ".tiff",
    ".bmp", ".webp", ".mp4", ".mov", ".m4v", ".avi", ".mts", ".m2ts",
}
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".heic", ".heif", ".gif", ".tif", ".tiff",
    ".bmp", ".webp",
}
VIDEO_EXTENSIONS = MEDIA_EXTENSIONS - IMAGE_EXTENSIONS


def required_main_window_height(_music_enabled: bool = False) -> float:
    """Return the resizable main window's minimum content height."""
    return float(MIN_WINDOW_HEIGHT)


def main_workflow_document_height(
    audio_details_visible: bool,
    media_only: bool = False,
) -> float:
    """Return the natural height of the compact, scrollable workflow form."""
    height = 488.0 + (104.0 if audio_details_visible else 0.0)
    return height - (18.0 if media_only else 0.0)


def audio_disclosure_window_height(
    current_height: float,
    was_visible: bool,
    is_visible: bool,
    maximum_height: float | None = None,
) -> float:
    """Return a window height adjusted by exactly the Audio-detail allocation."""
    delta = main_workflow_document_height(bool(is_visible)) - main_workflow_document_height(
        bool(was_visible)
    )
    height = max(float(MIN_WINDOW_HEIGHT), float(current_height) + delta)
    if maximum_height is not None:
        height = min(height, max(float(MIN_WINDOW_HEIGHT), float(maximum_height)))
    return height
CONTROL_TABLE_COLUMNS = ["preview", "file_datetime", "type", "name", "track", "time", "gps", "place"]
CONTROL_TABLE_TITLES = {
    "preview": "",
    "file_datetime": "File date",
    "type": "Type",
    "name": "File / Date / Map",
    "track": "Track",
    "time": "Time",
    "gps": "GPS coordinates",
    "place": "Place",
}
CONTROL_ROW_TYPE_KEYWORDS = {
    "MAP": "Overviewmap",
    "TRK": "Map",
    "BEF": "MapBefore",
    "AFT": "MapAfter",
    "LOC": "MediaMap",
    "DAT": "Datum",
    "MUS": "MUSIC",
    "PLY": "PLAY",
    "NAR": "NARRATOR",
    "CTL": "CONTROL",
    "CAP": "CAPTION",
    "FNT": "FONT",
    "CTX": "Track",
}
CONTROL_ROW_TYPE_DESCRIPTIONS = {
    "IMG": "Image",
    "VID": "Video",
    "MAP": "Overview map",
    "TRK": "Track map",
    "BEF": "Day before map",
    "AFT": "Day after map",
    "LOC": "Media location map",
    "DAT": "Date",
    "MUS": "Music control",
    "PLY": "Temporary music",
    "NAR": "Narrator",
    "CTL": "Slide-show control",
    "CAP": "Photo/video caption",
    "FNT": "Label font",
    "CTX": "Track context (shared stage)",
}
CONTROL_ROW_TYPES = tuple(CONTROL_ROW_TYPE_DESCRIPTIONS)
CONTROL_ROW_TYPE_CHOICES = tuple(
    f"{row_type} - {description}"
    for row_type, description in CONTROL_ROW_TYPE_DESCRIPTIONS.items()
)
CONTROL_TABLE_FILTERS = (
    ("all", "All Rows"),
    ("no_media", "No Media"),
    ("media", "Media"),
    ("maps", "Maps"),
    ("mus", "MUS – Music control"),
    ("ply", "PLY – Temporary music"),
    ("nar", "NAR – Narrator"),
    ("ctl", "CTL – Slide-show control"),
    ("cap", "CAP – Photo/video caption"),
    ("fnt", "FNT – Label font"),
    ("img", "IMG – Image"),
    ("vid", "VID – Video"),
    ("map", "MAP – Overview map"),
    ("trk", "TRK – Track map"),
    ("bef", "BEF – Day before map"),
    ("aft", "AFT – Day after map"),
    ("loc", "LOC – Media location map"),
    ("dat", "DAT – Date"),
)
CONTROL_TABLE_DRAG_TYPE = NSPasteboardTypeString
CONTROL_PREVIEW_PREFERENCE_KEY = "myCamino.controlTablePreviewSize"
CONTROL_PREVIEW_SIZES = {
    "off": {"label": "Off", "pixels": 0, "row_height": 22.0, "column_width": 0.0},
    "small": {"label": "Small", "pixels": 32, "row_height": 36.0, "column_width": 44.0},
    "medium": {"label": "Medium", "pixels": 48, "row_height": 52.0, "column_width": 64.0},
    "large": {"label": "Large", "pixels": 72, "row_height": 76.0, "column_width": 88.0},
}
CONTROL_PREVIEW_SIZE_KEYS = tuple(CONTROL_PREVIEW_SIZES)
CONTROL_PREVIEW_BUFFER_ROWS = 8
PH_AUTH_NOT_DETERMINED = 0
PH_AUTH_RESTRICTED = 1
PH_AUTH_DENIED = 2
PH_AUTH_AUTHORIZED = 3
PH_AUTH_LIMITED = 4
PH_COLLECTION_TYPE_ALBUM = 1
PH_COLLECTION_TYPE_SMART_ALBUM = 2
PH_COLLECTION_SUBTYPE_ANY = 9223372036854775807
PH_ASSET_MEDIA_TYPE_IMAGE = 1
PROJECT_AUDIO_DIRECTORY_NAME = "audio"
PROJECT_NARRATION_DIRECTORY_NAME = "narration"
SLIDESHOW_CHECKPOINT_VERSION = 7
SLIDESHOW_CHECKPOINT_HISTORY_LIMIT = 20
_checked_control_simplifications = set()
_RECHECK_CONTROL_AFTER_STATUS = (None, None)
_CONTROL_TABLE_SHORTCUTS = (
    "h: Help. Double-click: preview. Drag rows to reorder. Cmd-I: insert. "
    "Cmd-F/Shift-Cmd-F: search. Cmd-C/V/X/Z: edit."
)


def normalize_slideshow_resume_history(value: object) -> list[dict]:
    """Keep only current, non-completed checkpoints without migrating legacy data."""
    if not isinstance(value, list):
        return []
    result = []
    for item in value:
        if (
            isinstance(item, dict)
            and item.get("version") == SLIDESHOW_CHECKPOINT_VERSION
            and not item.get("completed")
        ):
            result.append(dict(item))
        if len(result) >= SLIDESHOW_CHECKPOINT_HISTORY_LIMIT:
            break
    return result


def append_slideshow_checkpoint(history: object, checkpoint: object) -> list[dict]:
    """Prepend one current checkpoint and retain at most twenty entries."""
    current = normalize_slideshow_resume_history(history)
    if (
        not isinstance(checkpoint, dict)
        or checkpoint.get("version") != SLIDESHOW_CHECKPOINT_VERSION
        or checkpoint.get("completed")
    ):
        return current
    return [dict(checkpoint), *current][:SLIDESHOW_CHECKPOINT_HISTORY_LIMIT]


def validated_slideshow_resume_position(
    position: object,
    control_file_path: str | Path,
) -> Optional[dict]:
    """Return a current checkpoint only while its exact control file is intact."""
    if (
        not isinstance(position, dict)
        or position.get("version") != SLIDESHOW_CHECKPOINT_VERSION
        or position.get("completed")
    ):
        return None
    try:
        stored_control = Path(str(position.get("control_file", ""))).expanduser().resolve(strict=False)
        current_control = Path(control_file_path).expanduser().resolve(strict=False)
        playlist_index = int(position["playlist_index"])
        current_stat = current_control.stat()
        lines = [
            line.strip()
            for line in current_control.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    except (KeyError, OSError, TypeError, ValueError):
        return None
    if stored_control != current_control or not 0 <= playlist_index < len(lines):
        return None
    identity = position.get("control_file_identity")
    if not isinstance(identity, dict):
        return None
    try:
        identity_path = Path(str(identity["path"])).expanduser().resolve(strict=False)
        identity_size = int(identity["size"])
        identity_mtime = int(identity["mtime_ns"])
    except (KeyError, TypeError, ValueError):
        return None
    if (
        identity_path != current_control
        or identity_size != int(current_stat.st_size)
        or identity_mtime != int(current_stat.st_mtime_ns)
    ):
        return None
    stored_line = position.get("line_text")
    if not isinstance(stored_line, str) or stored_line != lines[playlist_index]:
        return None
    return dict(position)


def checkpoint_matches_review_source(checkpoint, signature):
    if not isinstance(checkpoint, dict) or not signature or len(signature) < 3:
        return False
    identity = checkpoint.get("control_file_identity")
    return bool(isinstance(identity, dict) and checkpoint.get("version") == SLIDESHOW_CHECKPOINT_VERSION
                and not checkpoint.get("completed")
                and (identity.get("path"), identity.get("size"), identity.get("mtime_ns")) == signature[:3])


def slideshow_track_start_position(selection, control_file_path, trackimages_dir, *, include_hidden_tracks=False):
    """Resolve a map selection after preparation, never against obsolete rows."""
    from slideshow_stages import filter_hidden_track_lines, normalize_track_start, track_control_start, track_identity
    selection = normalize_track_start(selection)
    control = Path(control_file_path).resolve(strict=False)
    before = control.stat()
    lines = [line.strip() for line in control.read_text(encoding="utf-8").splitlines() if line.strip()]
    overview = next((line.partition(":")[2].strip() for line in lines if line.startswith("#Overviewmap:")), "")
    path = Path(overview)
    if not path.is_absolute():
        path = Path(trackimages_dir) / path
    try:
        tracks = json.loads(path.with_name(f"{path.stem}-summary.json").read_text(encoding="utf-8")).get("tracks", [])
    except (OSError, ValueError):
        tracks = []
    row = next((row for row in tracks if track_identity(row) == selection["internal_id"]), {})
    if row.get("hidden") and not include_hidden_tracks:
        raise ValueError("The selected track is excluded. Enable Include hidden tracks in slideshow, or show the track first.")
    enabled = filter_hidden_track_lines(lines, tracks, include_hidden_tracks)
    map_index, _member_start = track_control_start(enabled, selection["internal_id"], tracks)
    stat = control.stat()
    if (before.st_size, before.st_mtime_ns) != (stat.st_size, stat.st_mtime_ns):
        raise ValueError("The control file changed while selecting the start. Please choose Start Slide Show Here again.")
    return {"version": SLIDESHOW_CHECKPOINT_VERSION, "completed": False,
            "control_file": str(control), "playlist_index": map_index, "line_text": lines[map_index],
            "control_file_identity": {"path": str(control), "size": stat.st_size, "mtime_ns": stat.st_mtime_ns},
            "track_start": selection}


def control_file_update_requires_review(plan) -> bool:
    """Return whether media membership or placement needs explicit review."""
    if plan is None:
        return False
    if getattr(plan, "redundant_date_rows", ()):
        return True
    track_maps = getattr(plan, "track_maps", None)
    if getattr(track_maps, "stage_replacement_entries", None) is not None:
        return True
    if getattr(plan, "media", None) is None:
        return False
    return any(
        int(item.included_count) == 0
        or (
            bool(item.apply_update)
            and int(item.included_count) > 0
            and bool(item.reposition)
        )
        for item in plan.media.items
    )


def merge_media_update_review_items(existing_items, refreshed_items):
    """Merge rechecked media into a review while preserving explicit choices."""
    replacements = {
        str(item.media_path.resolve(strict=False)): item
        for item in refreshed_items
    }
    combined = []
    for item in existing_items:
        key = str(item.media_path.resolve(strict=False))
        updated = replacements.pop(key, None)
        if updated is None:
            combined.append(item)
            continue
        updated.add_to_control = item.add_to_control
        updated.update_metadata = item.update_metadata
        updated.reposition = item.reposition
        updated.apply_update = bool(
            updated.add_to_control
            or updated.update_metadata
            or updated.reposition
        )
        combined.append(updated)
    combined.extend(replacements.values())
    return combined


def track_endpoint_place_completeness(track, metadata_variants, radius_m):
    """Return expected and complete current endpoint-place entries for one track."""
    fingerprint = str(track.get("track_fingerprint") or "").strip()
    matching_metadata = [
        metadata
        for metadata in metadata_variants
        if isinstance(metadata, dict)
        and (
            not fingerprint
            or str(metadata.get("track_fingerprint") or "").strip() == fingerprint
        )
    ]
    expected = 0
    complete = 0
    for endpoint_name, point_key in (("start", "first_point"), ("end", "last_point")):
        point = track.get(point_key)
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            continue
        try:
            latitude = float(point[0])
            longitude = float(point[1])
        except (TypeError, ValueError):
            continue
        expected += 1
        if matching_metadata and all(
            track_endpoint_entry_matches(
                metadata.get("track_endpoint_places", {}).get(endpoint_name)
                if isinstance(metadata.get("track_endpoint_places"), dict)
                else None,
                latitude,
                longitude,
                radius_m,
            )
            for metadata in matching_metadata
        ):
            complete += 1
    return expected, complete


def ensure_project_audio_directory(project_dir) -> Path:
    """Return the fixed project audio directory, creating it when necessary."""
    audio_dir = (
        Path(project_dir).expanduser().resolve(strict=False)
        / PROJECT_AUDIO_DIRECTORY_NAME
    )
    audio_dir.mkdir(parents=True, exist_ok=True)
    return audio_dir.resolve(strict=False)


def ensure_project_narration_directory(project_dir) -> Path:
    """Return the fixed project narration directory, creating it when necessary."""
    narration_dir = Path(project_dir).expanduser().resolve(strict=False) / PROJECT_NARRATION_DIRECTORY_NAME
    narration_dir.mkdir(parents=True, exist_ok=True)
    return narration_dir.resolve(strict=False)


def playlist_belongs_to_audio_directory(playlist_path, audio_dir) -> bool:
    """Return whether a playlist is a direct child of the project audio folder."""
    if playlist_path is None or audio_dir is None:
        return False
    playlist = Path(playlist_path).expanduser().resolve(strict=False)
    directory = Path(audio_dir).expanduser().resolve(strict=False)
    return (
        playlist.parent == directory
        and playlist.suffix.casefold() == ".playlist"
    )


def control_file_signature(path):
    """Return the stable identity used to detect an unchanged control file."""
    candidate = Path(path).expanduser().resolve(strict=False)
    try:
        stat_result = candidate.stat()
    except OSError:
        return None
    return (str(candidate), int(stat_result.st_size), int(stat_result.st_mtime_ns))


def slideshow_process_is_running(process):
    """Return whether an optional player subprocess is still active."""
    return process is not None and process.poll() is None


def slideshow_settings_command_payload(
    parameters,
    changed_keys,
    sequence,
    *,
    restore_display=False,
):
    """Build the primitive JSON payload used for a live Settings Apply."""
    values = {
        key: parameters[key]
        for key in changed_keys
        if key in parameters
    }
    if not values and not restore_display:
        return None
    return {
        "version": 1,
        "sequence": int(sequence),
        "command": "settings",
        "values": values,
        "restore_display": bool(restore_display),
    }


def control_file_recovery_is_newer(control_path, recovery_path):
    """Return whether a recovery copy should take precedence over the saved list."""
    recovery_signature = control_file_signature(recovery_path)
    if recovery_signature is None:
        return False
    control_signature = control_file_signature(control_path)
    return control_signature is None or recovery_signature[2] > control_signature[2]


def show_alert(message: str, informative: str = "") -> None:
    """Show a modal alert."""
    alert = NSAlert.alloc().init()
    alert.setMessageText_(message)
    if informative:
        alert.setInformativeText_(informative)
    alert.runModal()


def confirm_alert(message: str, informative: str = "", confirm_title: str = "Proceed", cancel_title: str = "Cancel") -> bool:
    alert = NSAlert.alloc().init()
    alert.setMessageText_(message)
    if informative:
        alert.setInformativeText_(informative)
    alert.addButtonWithTitle_(confirm_title)
    alert.addButtonWithTitle_(cancel_title)
    return int(alert.runModal()) == 1000


def request_provider_api_key(provider: str, credential_id: str, *, remember_output_provider=True) -> bool:
    """Prompt once and store a hosted-provider API key in macOS Keychain."""
    preference = load_map_provider_preference()
    if (
        read_provider_credential(provider, credential_id)
        and preference.get("preferred_output_provider") == provider
        and preference.get("credential_id", "default") == credential_id
        and preference.get("credential_verified", False)
    ):
        return True
    result = configure_hosted_provider(
        provider,
        credential_id,
        initial_key=read_provider_credential(provider, credential_id),
        remember_output_provider=remember_output_provider,
    )
    return bool(result and result.get("action") == "configured")


def request_open_meteo_api_key(credential_id: str) -> bool:
    """Collect an Open-Meteo customer key without storing it in the Adventure."""
    existing = read_provider_credential("open-meteo", credential_id)
    accessory = NSView.alloc().initWithFrame_(NSMakeRect(0.0, 0.0, 430.0, 54.0))
    label = NSTextField.labelWithString_("Open-Meteo customer API key")
    label.setFrame_(NSMakeRect(0.0, 31.0, 430.0, 18.0))
    field = NSSecureTextField.alloc().initWithFrame_(NSMakeRect(0.0, 0.0, 430.0, 26.0))
    field.setStringValue_(existing)
    accessory.addSubview_(label)
    accessory.addSubview_(field)
    alert = NSAlert.alloc().init()
    alert.setMessageText_("Configure Open-Meteo customer access")
    alert.setInformativeText_(
        "Free non-commercial access does not need an account or API key. "
        "Customer access requires an Open-Meteo account and a suitable paid historical-"
        "weather plan. Create or manage the account on Open-Meteo, then enter its API "
        "key here. The key is stored only in macOS Keychain."
    )
    alert.setAccessoryView_(accessory)
    alert.addButtonWithTitle_("Store Key")
    alert.addButtonWithTitle_("Open Plans and Account")
    alert.addButtonWithTitle_("Cancel")
    while True:
        response = int(alert.runModal())
        if response == 1001:
            NSWorkspace.sharedWorkspace().openURL_(
                NSURL.URLWithString_("https://open-meteo.com/en/pricing")
            )
            continue
        if response != 1000:
            return False
        value = str(field.stringValue()).strip()
        if not value:
            show_alert("Enter an Open-Meteo customer API key.")
            continue
        try:
            store_provider_credential("open-meteo", value, credential_id)
        except (OSError, ValueError) as exc:
            show_alert("Could not store the Open-Meteo key.", str(exc))
            return False
        return True


def control_table_backup_directory(control_path: Path) -> Path:
    """Return the private recovery directory beside a control file."""
    return control_path.parent / ".mycamino-control-backups"


def control_table_recovery_path(control_path: Path) -> Path:
    """Return the stable crash-recovery path for an editable control file."""
    return control_table_backup_directory(control_path) / f"{control_path.name}.recovery.lst"


def write_text_atomic(path: Path, text: str) -> None:
    """Write UTF-8 text atomically in the destination directory."""
    atomic_write_text(path, text)


def nsstring(value: str) -> NSString:
    """Return an NSString for AppKit APIs."""
    return NSString.stringWithString_(value)


def local_datetime_text(value):
    """Format a timezone-aware datetime for the UI."""
    if value is None:
        return "N/A"
    return value.astimezone().strftime("%d.%m.%Y %H:%M")


def project_filename_base(text: str) -> str:
    """Return a filesystem-safe project base name."""
    cleaned = (text or "").strip().replace("/", "-")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned or "project"


def ensure_default_project_playlist(project_dir, project_name) -> Path:
    """Create the empty default playlist for one Adventure when necessary."""
    audio_dir = ensure_project_audio_directory(project_dir)
    playlist_path = audio_dir / f"{project_filename_base(project_name)}.playlist"
    if not playlist_path.exists():
        write_text_atomic(playlist_path, "")
    return playlist_path.resolve(strict=False)


def ensure_default_narration_playlist(project_dir, project_name) -> Path:
    narration_dir = ensure_project_narration_directory(project_dir)
    playlist_path = narration_dir / f"{project_filename_base(project_name)}.playlist"
    if not playlist_path.exists():
        write_text_atomic(playlist_path, "")
    return playlist_path.resolve(strict=False)


def bundled_resource_path(filename: str) -> Path:
    """Return a source-tree or PyInstaller-bundled resource path."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / filename
    return Path(__file__).resolve().parent / filename


def default_gpx_summary_text() -> str:
    """Return the default GPX helper text shown when no usable single GPX exists."""
    return "Missing or multiple files will open GPXEditor to produce a single file."


def is_missing_gps_text(value: str) -> bool:
    """Return True when a GPS cell represents missing coordinates."""
    return str(value).strip() == GPS_NOT_AVAILABLE


def is_missing_place_text(value: str) -> bool:
    """Return True when a place cell represents unavailable place data."""
    return str(value).strip() in {"", PLACE_NOT_AVAILABLE, PLACE_NOT_REQUESTED, PLACE_FAILED}


def slideshow_row_type_for_filename(filename: str) -> str:
    """Classify a media filename for the slideshow table."""
    suffix = Path(str(filename).strip()).suffix.lower()
    if suffix in IMAGE_EXTENSIONS:
        return "IMG"
    if suffix in VIDEO_EXTENSIONS:
        return "VID"
    return "IMG"


def parse_slideshow_control_line(line: str) -> dict:
    """Parse one sorted slideshow control-file line into a table row."""
    text = str(line).rstrip("\r\n")
    disabled, text = split_disabled_control_line(text)
    if text.startswith("#"):
        body = text[1:]
        keyword, separator, value = body.partition(":")
        keyword = keyword.strip()
        value = value.strip() if separator else body.strip()
        normalized = keyword.lower()
        if normalized == "overviewmap":
            row_type = "MAP"
        elif normalized == "map":
            row_type = "TRK"
        elif normalized == "mapbefore":
            row_type = "BEF"
        elif normalized == "mapafter":
            row_type = "AFT"
        elif normalized == "mediamap":
            row_type = "LOC"
        elif normalized in {"date", "datum"}:
            row_type = "DAT"
        elif normalized == "music":
            row_type = "MUS"
        elif normalized == "play":
            row_type = "PLY"
        elif normalized == "narrator":
            row_type = "NAR"
        elif normalized == "control":
            row_type = "CTL"
        elif normalized == "caption":
            row_type = "CAP"
        elif normalized == "font":
            row_type = "FNT"
        elif normalized == "track":
            row_type = "CTX"
        else:
            row_type = keyword.upper() if keyword else "#"
        return {
            "type": row_type,
            "name": value,
            "time": "",
            "gps": "",
            "place": "",
            "keyword": keyword,
            "is_keyword": True,
            "disabled": disabled,
        }

    parts = [part.strip() for part in text.split("|")]
    filename = parts[0] if parts else ""
    time_text = parts[1] if len(parts) > 1 else ""
    gps_text = parts[2] if len(parts) > 2 else ""
    place_text = parts[3] if len(parts) > 3 else ""
    return {
        "type": slideshow_row_type_for_filename(filename),
        "name": filename,
        "time": time_text,
        "gps": "" if is_missing_gps_text(gps_text) else gps_text,
        "place": "" if is_missing_place_text(place_text) else place_text,
        "keyword": "",
        "is_keyword": False,
        "disabled": disabled,
    }


def serialize_slideshow_control_row(row: dict) -> str:
    """Serialize one editable slideshow row back to the sorted-list format."""
    row_type = str(row.get("type", "")).strip().upper()
    name = str(row.get("name", "")).strip()
    if row_type == "CTL" and name:
        try:
            name = serialize_control_parameters(parse_control_parameters(name))
        except ControlSyntaxError:
            pass
    elif row_type == "CAP" and name:
        try:
            name = serialize_caption_parameters(parse_caption_parameters(name))
        except CaptionSyntaxError:
            pass
    elif row_type == "FNT" and name:
        try:
            name = serialize_font_parameters(parse_font_parameters(name))
        except FontSyntaxError:
            pass
    if row.get("is_keyword") or row_type in {"MAP", "TRK", "BEF", "AFT", "LOC", "DAT", "MUS", "PLY", "NAR", "CTL", "CAP", "FNT", "CTX"}:
        keyword = str(row.get("keyword", "")).strip()
        if not keyword:
            keyword = CONTROL_ROW_TYPE_KEYWORDS.get(row_type, row_type)
        line = f"#{keyword}: {name}"
        return f"# {line}" if row.get("disabled") else line

    time_text = str(row.get("time", "")).strip()
    gps_text = str(row.get("gps", "")).strip() or GPS_NOT_AVAILABLE
    place_text = str(row.get("place", "")).strip() or PLACE_NOT_REQUESTED
    line = f"{name} | {time_text} | {gps_text} | {place_text}"
    return f"# {line}" if row.get("disabled") else line


def clone_slideshow_row(row: dict) -> dict:
    """Return a mutable copy of a slideshow table row."""
    return dict(row)


def control_table_search_indexes(rows, query):
    """Return rows whose serialized control-file text contains ``query``."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return []
    return [
        index
        for index, row in enumerate(rows)
        if needle in serialize_slideshow_control_row(row).casefold()
    ]


def next_control_table_search_position(current, count, direction):
    """Return the wrapped next/previous result position."""
    if count <= 0:
        return -1
    if current < 0:
        return 0 if direction >= 0 else count - 1
    return (current + direction) % count


def visible_control_row_indexes(rows, filter_key="all", hide_media=None):
    """Return model indexes exposed by the control-table data source."""
    if hide_media is not None:
        filter_key = "no_media" if hide_media else "all"
    elif isinstance(filter_key, bool):
        filter_key = "no_media" if filter_key else "all"
    filter_key = str(filter_key or "all").casefold()
    if filter_key == "all":
        return list(range(len(rows)))
    exact = {"mus", "ply", "nar", "ctl", "cap", "fnt", "img", "vid", "map", "trk", "bef", "aft", "loc", "dat"}
    if filter_key in exact:
        return [
            index for index, row in enumerate(rows)
            if str(row.get("type", "")).casefold() == filter_key
        ]
    if filter_key == "media":
        accepted = {"IMG", "VID"}
    elif filter_key == "maps":
        accepted = {"MAP", "TRK", "BEF", "AFT", "LOC"}
    else:
        accepted = None
    return [
        index
        for index, row in enumerate(rows)
        if (
            str(row.get("type", "")).upper() in accepted
            if accepted is not None
            else str(row.get("type", "")).upper() not in {"IMG", "VID"}
        )
    ]


def control_table_filter_anchor_index(rows, selected_indexes, filter_key="all", hide_media=None):
    """Return the selected or nearest row that remains visible after filtering."""
    visible = visible_control_row_indexes(rows, filter_key, hide_media)
    if not visible:
        return None
    selected = [int(index) for index in selected_indexes if 0 <= int(index) < len(rows)]
    for index in selected:
        if index in visible:
            return index
    if not selected:
        return visible[0]
    pivot = selected[0]
    preceding = [index for index in visible if index <= pivot]
    return preceding[-1] if preceding else visible[0]


def control_table_follow_selection_action(enabled, selected_indexes, live_row):
    """Return how a manual table selection should affect show following."""
    if not enabled:
        return "inactive"
    indexes = [int(index) for index in selected_indexes]
    if len(indexes) != 1:
        return "stop"
    return "follow" if indexes[0] == live_row else "jump"




def missing_control_map_assets(control_text, trackimages_dir, *, include_hidden_tracks=False):
    """Return unavailable enabled map assets required by a control file."""
    return list(dict.fromkeys(path.name for path in referenced_control_map_assets(
        control_text, trackimages_dir, include_hidden_tracks=include_hidden_tracks) if not path.is_file()))


def protected_control_map_paths(trackimages_dir):
    """Protect assets used by every control file sharing this map directory."""
    directory = Path(trackimages_dir).resolve(strict=False)
    protected = set()
    for control in directory.parent.glob("*.lst"):
        for path in referenced_control_map_assets(
                control.read_text(encoding="utf-8"), directory, include_disabled=True):
            protected.update((path.resolve(strict=False), path.with_suffix(".json").resolve(strict=False)))
    return protected


def select_map_repair_numbers(context, update_numbers, required_names):
    """Narrow repairs only when every requested name belongs to the current plan.

    Old authored names must not silently filter every stale map out of the job.
    Rebuild current assets first, then offer the existing control-file review.
    """
    if required_names is None:
        return update_numbers, set()
    owners = {filename_comparison_key(Path(context["overview_path"]).name, case_sensitive=False): 0}
    for track in context.get("tracks", []):
        for key in ("track_plot_image_filename", "track_plot_time_lapse_image_filename"):
            name = track.get(key)
            if name:
                owners[filename_comparison_key(Path(name).name, case_sensitive=False)] = int(track["table_number"])
    keys = {name: filename_comparison_key(name, case_sensitive=False) for name in required_names}
    unknown = {name for name, key in keys.items() if key not in owners}
    if unknown:
        return update_numbers, unknown
    selected = {owners[key] for key in keys.values()}
    return [number for number in update_numbers if number in selected], set()


def playback_map_repair_target(project, control_path, summary_path, control_text, missing_names, *, include_hidden=False):
    """Keep authored rows as-is until the existing structural review is accepted."""
    entries = parse_control_file_entries(control_text.splitlines())
    plan = analyze_track_map_reference_updates(
        project, control_path, summary_path, control_entries=entries,
        include_hidden_tracks=include_hidden,
    )
    replacement = plan.stage_replacement_entries
    if not replacement:
        return control_text, ()
    missing = {filename_comparison_key(name, case_sensitive=False) for name in missing_names}
    retained = set()
    replaced_names = set()
    for row in entries:
        if row.get("type") == "map" and not row.get("disabled"):
            name = Path(row["name"]).name
            replaced_names.update(filename_comparison_key(value, case_sensitive=False)
                                  for value in (name, time_lapse_track_map_name(name)))
    for row in replacement:
        if row.get("type") == "map" and not row.get("disabled"):
            name = Path(row["name"]).name
            retained.update(filename_comparison_key(value, case_sensitive=False)
                            for value in (name, time_lapse_track_map_name(name)))
    outdated = missing & (replaced_names - retained)
    obsolete = tuple(name for name in missing_names if filename_comparison_key(name, case_sensitive=False) in outdated)
    if not obsolete:
        return control_text, ()
    return "\n".join(row["line"] for row in replacement), obsolete


def rebase_map_review_checkpoint(position, old_text, control_path):
    """Keep the original start row when a reviewed map change shifted its index."""
    from difflib import SequenceMatcher

    if not isinstance(position, dict) or position.get("track_start") or not old_text:
        return position
    before = [line.strip() for line in old_text.splitlines() if line.strip()]
    after = [line.strip() for line in control_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    index = position.get("playlist_index")
    if not isinstance(index, int) or not 0 <= index < len(before) or before[index] != position.get("line_text"):
        return None
    new_index = None
    for kind, a, end, b, stop in SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if not a <= index < end:
            continue
        if kind == "equal":
            new_index = b + index - a
        elif kind == "replace" and end - a == stop - b and all(
                left.casefold().startswith("#map:") and right.casefold().startswith("#map:")
                for left, right in zip(before[a:end], after[b:stop])):
            new_index = b + index - a
        break
    if new_index is None:
        return None
    path = str(control_path.resolve(strict=False))
    stat = control_path.stat()
    return {**position, "control_file": path, "playlist_index": new_index, "line_text": after[new_index],
            "control_file_identity": {"path": path, "size": stat.st_size, "mtime_ns": stat.st_mtime_ns}}


def rebase_simplified_control_history(history, simplification, source, destination):
    """Translate saved occurrences without matching repeated filenames by value."""
    original = [line.strip() for line in simplification.original_text.splitlines() if line.strip()]
    updated = [line.strip() for line in simplification.replacement_text.splitlines() if line.strip()]
    positions = simplification.retained_rows
    result = []
    for checkpoint in history:
        if not checkpoint_matches_review_source(checkpoint, source):
            result.append(checkpoint)
            continue
        index = checkpoint.get("playlist_index")
        if index not in positions or checkpoint.get("line_text") != original[index]:
            continue
        index = positions[index]
        item = {**checkpoint, "playlist_index": index, "line_text": updated[index],
                "control_file_identity": dict(zip(("path", "size", "mtime_ns"), destination))}
        for field in ("block_map_index", "media_index"):
            if isinstance(item.get(field), int):
                item[field] = positions.get(item[field])
        result.append(item)
    return result


def slideshow_dependency_issues(control_text, trackimages_dir, context, *, read_metadata=None):
    """Return hard playback dependencies that do not match current GPX data."""
    directory = Path(trackimages_dir)
    map_issues = []
    read_metadata = read_metadata or read_plot_metadata
    derived_issues = derived_track_issues(directory, context, read_metadata)
    tracks = list(context.get("tracks", []))
    track_by_map_name = {}
    for track in tracks:
        for key in (
            "track_plot_image_filename",
            "track_plot_time_lapse_image_filename",
        ):
            name = Path(str(track.get(key, ""))).name
            if name:
                track_by_map_name[filename_comparison_key(name, case_sensitive=False)] = track

    expected_overview = [
        str(track.get("track_geometry_fingerprint", "")) for track in tracks
    ]
    track_by_number = {
        int(track["table_number"]): track
        for track in tracks
        if str(track.get("table_number", "")).isdigit()
    }
    from slideshow_stages import attached_media_points, filter_hidden_track_lines, parse_track_context, stage_key, track_identity
    playback_lines = filter_hidden_track_lines(str(control_text).splitlines(), tracks,
                                               bool(context.get("include_hidden_tracks", False)))
    from slideshow_stages import missing_stage_route_insertions, StageRoutesIncomplete
    insertions = missing_stage_route_insertions(str(control_text).splitlines(), tracks,
        include_hidden=bool(context.get("include_hidden_tracks", False)))
    attached = attached_media_points(playback_lines, tracks)
    current = {track_identity(row): row for row in tracks}
    stage_members = {}
    for row in tracks:
        stage_members.setdefault(stage_key(row), []).append(row)

    def check_map(path, *, expected_kind):
        if not path.is_file():
            map_issues.append(path.name)
            return
        track = track_by_map_name.get(filename_comparison_key(path.name, case_sensitive=False))
        if expected_kind == "other":
            return
        try:
            metadata = read_metadata(path.with_suffix(".json"))
        except Exception:
            metadata = None
        if not map_uses_dynamic_overlays(metadata):
            map_issues.append(path.name)
            return
        if expected_kind == "track" and metadata.get("stage_plan_version"):
            saved = next(iter(metadata.get("stage_members", ())), {})
            group_key = stage_key(current.get(track_identity(saved), {}))
            members = stage_members.get(group_key, ())
            included = [row for row in members if context.get("include_hidden_tracks") or not row.get("hidden")]
            points = [point for row in included for point in attached.get(track_identity(row), ())]
            if not stage_map_background_is_current(metadata, members, included, points):
                map_issues.append(path.name)
            return
        identities = [track_identity(track or metadata)]
        points = ([point for values in attached.values() for point in values] if expected_kind == "overview"
                  else [point for identity in identities for point in attached.get(identity, [])])
        if not map_covers_attached_media(metadata, points):
            map_issues.append(path.name)
            return
        if expected_kind == "track":
            if track is None:
                try:
                    track = track_by_number.get(int(metadata.get("track_number")))
                except (TypeError, ValueError):
                    track = None
            if track is None:
                saved = str(metadata.get("track_geometry_fingerprint", ""))
                matches = [
                    candidate
                    for candidate in tracks
                    if str(candidate.get("track_geometry_fingerprint", "")) == saved
                ]
                track = matches[0] if len(matches) == 1 else None
            if track is None:
                map_issues.append(path.name)
                return
            expected = str(track.get("track_geometry_fingerprint", ""))
            if not expected or str(metadata.get("track_geometry_fingerprint", "")) != expected:
                map_issues.append(path.name)
        elif expected_kind == "overview" and [
            str(value)
            for value in metadata.get("source_track_geometry_fingerprints", [])
        ] != expected_overview:
            map_issues.append(path.name)

    known = {track_identity(row) for row in tracks}
    for number, line in enumerate(playback_lines, 1):
        member = parse_track_context(line)
        if member and member[0] not in known:
            raise ValueError(f"Control-file row {number} refers to unavailable track identity {member[0]}. Correct or remove this Track context in the Control File editor before starting.")
    for raw_line in playback_lines:
        if not raw_line.strip():
            continue
        row = parse_slideshow_control_line(raw_line)
        row_type = str(row.get("type", "")).upper()
        if bool(row.get("disabled")) or row_type not in {"MAP", "TRK", "BEF", "AFT", "LOC"}:
            continue
        name = str(row.get("name", "")).strip()
        if not name:
            continue
        standard = Path(name).expanduser()
        if not standard.is_absolute():
            standard = directory / standard
        expected_kind = (
            "overview"
            if row_type == "MAP"
            else "track"
            if row_type in {"TRK", "BEF", "AFT"}
            else "other"
        )
        check_map(standard, expected_kind=expected_kind)
        if row_type == "TRK":
            check_map(
                standard.with_name(time_lapse_track_map_name(standard.name)),
                expected_kind="track",
            )

    if insertions and not map_issues and not derived_issues:
        raise StageRoutesIncomplete([identity for identities in insertions.values() for identity in identities], tracks)
    return {
        "maps": list(dict.fromkeys(map_issues)),
        "derived": list(dict.fromkeys(derived_issues)),
    }


def normalize_control_row_type(value: str) -> str:
    """Return the canonical short type accepted from a combo-box entry."""
    text = str(value or "").strip()
    candidate = text.split(" - ", 1)[0].strip().upper()
    if candidate in CONTROL_ROW_TYPE_DESCRIPTIONS:
        return candidate
    folded = text.casefold()
    for row_type, description in CONTROL_ROW_TYPE_DESCRIPTIONS.items():
        if folded == description.casefold():
            return row_type
    return text.upper()


def display_control_row_type(value: str) -> str:
    """Return a readable combo-box label for a canonical control-row type."""
    row_type = normalize_control_row_type(value)
    description = CONTROL_ROW_TYPE_DESCRIPTIONS.get(row_type)
    return f"{row_type} - {description}" if description else str(value or "")


def update_slideshow_control_row_cell(row: dict, column_id: str, value: str) -> None:
    """Apply one table edit while keeping type and directive keyword consistent."""
    text = str(value or "")
    if column_id != "type":
        row[column_id] = text
        return
    row_type = normalize_control_row_type(text)
    row["type"] = row_type
    if row_type in CONTROL_ROW_TYPE_KEYWORDS:
        row["keyword"] = CONTROL_ROW_TYPE_KEYWORDS[row_type]
        row["is_keyword"] = True
    elif row_type in {"IMG", "VID"}:
        row["keyword"] = ""
        row["is_keyword"] = False
    elif row.get("is_keyword"):
        row["keyword"] = row_type


def disable_field_editor_text_checking(editor) -> None:
    """Disable macOS writing aids that can deadlock programmatic text updates."""
    if editor is None:
        return
    for selector in (
        "setContinuousSpellCheckingEnabled_",
        "setGrammarCheckingEnabled_",
        "setAutomaticSpellingCorrectionEnabled_",
        "setAutomaticTextReplacementEnabled_",
        "setAutomaticQuoteSubstitutionEnabled_",
        "setAutomaticDashSubstitutionEnabled_",
    ):
        method = getattr(editor, selector, None)
        if method is not None:
            try:
                method(False)
            except Exception:
                pass


def is_media_row_type(row_type: str) -> bool:
    return str(row_type).upper() in {"IMG", "VID", "MAP", "TRK", "BEF", "AFT", "LOC"}


def normalize_control_preview_size(value):
    key = str(value or "").strip().lower()
    return key if key in CONTROL_PREVIEW_SIZES else "off"


def precompute_control_media_datetimes(rows):
    """Build IMG/VID display dates in one pass through the control model."""
    values = {}
    current_date = ""
    for index, row in enumerate(rows):
        row_type = str(row.get("type", "")).upper()
        if row_type == "DAT":
            date_text = str(row.get("name", "")).strip()
            match = re.search(r"\b\d{2}\.\d{2}\.\d{4}\b", date_text)
            current_date = match.group(0) if match else date_text
        elif row_type in {"IMG", "VID"}:
            time_text = str(row.get("time", "")).strip()
            if current_date and time_text:
                values[index] = f"{current_date} {time_text}"
            elif current_date:
                values[index] = current_date
            else:
                values[index] = time_text
    return values


class GPSTrackShowGUITableDataSource(NSObject):
    """NSTableView datasource/delegate wrapper."""

    def init(self):
        self = objc.super(GPSTrackShowGUITableDataSource, self).init()
        if self is None:
            return None
        self.rows = []
        self.columns = []
        self.controller = None
        return self

    def setRows_columns_(self, rows, columns):
        self.rows = list(rows)
        self.columns = list(columns)

    def setController_(self, controller):
        self.controller = controller

    def numberOfRowsInTableView_(self, _table_view):
        return len(self.rows)

    def tableView_objectValueForTableColumn_row_(self, _table_view, table_column, row_index):
        if row_index < 0 or row_index >= len(self.rows):
            return ""
        identifier = str(table_column.identifier())
        return self.rows[row_index].get(identifier, "")

    def tableViewSelectionDidChange_(self, notification):
        if self.controller is not None:
            self.controller.plotSelectionTableSelectionDidChange_(notification)


class GPSTrackShowGUIMediaBrowserDataSource(GPSTrackShowGUITableDataSource):
    """Sortable datasource/delegate for the merge-media browser."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIMediaBrowserDataSource, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def tableView_sortDescriptorsDidChange_(self, table_view, _old_descriptors):
        descriptors = list(table_view.sortDescriptors() or [])
        if not descriptors:
            return
        descriptor = descriptors[0]
        self.controller.sortMediaBrowserByColumn_ascending_(
            str(descriptor.key()),
            bool(descriptor.ascending()),
        )


class GPSTrackShowGUIResumeDataSource(GPSTrackShowGUITableDataSource):
    """Datasource that dims unavailable checkpoints and updates Play state."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIResumeDataSource, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def tableViewSelectionDidChange_(self, _notification):
        self.controller.resumeSelectionDidChange_(None)

    def tableView_willDisplayCell_forTableColumn_row_(
        self, _table_view, cell, _column, row_index
    ):
        if not cell.respondsToSelector_("setTextColor:"):
            return
        available = (
            0 <= row_index < len(self.rows)
            and bool(self.rows[row_index].get("available"))
        )
        cell.setTextColor_(
            NSColor.controlTextColor()
            if available
            else NSColor.disabledControlTextColor()
        )


class ResumeCheckpointTableView(NSTableView):
    """Checkpoint table with Return-to-play and Escape-to-abort behavior."""

    def initWithController_(self, controller):
        self = objc.super(ResumeCheckpointTableView, self).initWithFrame_(
            NSMakeRect(0, 0, 100, 100)
        )
        if self is None:
            return None
        self.controller = controller
        return self

    def keyDown_(self, event):
        characters = str(event.charactersIgnoringModifiers() or "")
        if characters in {"\r", "\n"}:
            self.controller.playSelectedResumeCheckpoint_(self)
            return
        if characters == "\x1b":
            self.controller.abortResumeSelection_(self)
            return
        objc.super(ResumeCheckpointTableView, self).keyDown_(event)


class MediaBrowserWindow(NSWindow):
    """Reusable media chooser whose Escape key returns to the update review."""

    def cancelOperation_(self, _sender):
        controller = getattr(self, "controller", None)
        if controller is not None:
            controller.closeMediaBrowser_(self)

    def keyDown_(self, event):
        if str(event.charactersIgnoringModifiers() or "") == "\x1b":
            self.cancelOperation_(self)
            return
        objc.super(MediaBrowserWindow, self).keyDown_(event)


class GPSTrackShowGUIMediaBrowserWindowDelegate(NSObject):
    """Hide the retained media chooser instead of releasing it."""

    def initWithController_(self, controller):
        self = objc.super(
            GPSTrackShowGUIMediaBrowserWindowDelegate, self
        ).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def windowShouldClose_(self, _sender):
        self.controller.closeMediaBrowser_(None)
        return False


class GPSTrackShowGUIMediaUpdatePreviewDataSource(GPSTrackShowGUITableDataSource):
    """Datasource for the selective media-update preview."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIMediaUpdatePreviewDataSource, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def tableView_setObjectValue_forTableColumn_row_(self, _table, value, column, row_index):
        identifier = str(column.identifier())
        if identifier not in {"add_to_control", "update_metadata", "reposition"}:
            return
        visible = self.controller.media_update_preview_visible_items
        if row_index < 0 or row_index >= len(visible):
            return
        item = visible[row_index]
        setattr(item, identifier, bool(value))
        item.apply_update = bool(
            item.add_to_control or item.update_metadata or item.reposition
        )
        self.rows[row_index][identifier] = bool(value)

    def tableView_sortDescriptorsDidChange_(self, table_view, _old_descriptors):
        descriptors = list(table_view.sortDescriptors() or [])
        if not descriptors:
            return
        descriptor = descriptors[0]
        self.controller.sortMediaUpdatePreviewByColumn_ascending_(
            str(descriptor.key()),
            bool(descriptor.ascending()),
        )


def style_control_table_cell(cell, row_type, disabled):
    """Apply row text styling without sending text selectors to image cells."""
    # AppKit invokes willDisplayCell for the NSImageCell preview column too.
    # A Python exception escaping that drawing callback becomes a fatal SIGTRAP.
    if not cell.respondsToSelector_("setTextColor:"):
        return False
    base_font = NSFont.systemFontOfSize_(13.0)
    if row_type == "DAT":
        font = NSFontManager.sharedFontManager().convertFont_toHaveTrait_(
            base_font, NSBoldFontMask
        )
    elif row_type in {
        "MAP", "TRK", "BEF", "AFT", "LOC", "MUS", "PLY", "NAR", "CTL", "CAP", "FNT"
    }:
        font = NSFontManager.sharedFontManager().convertFont_toHaveTrait_(
            base_font, NSItalicFontMask
        )
    else:
        font = base_font
    if cell.respondsToSelector_("setFont:"):
        cell.setFont_(font)
    cell.setTextColor_(
        NSColor.disabledControlTextColor()
        if disabled
        else NSColor.controlTextColor()
    )
    return True


class SlideShowControlTableDataSource(NSObject):
    """Editable datasource for the slide-show control-file table."""

    def initWithController_(self, controller):
        self = objc.super(SlideShowControlTableDataSource, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def numberOfRowsInTableView_(self, _table_view):
        return len(self.controller.control_table_view_model_indexes)

    def tableView_objectValueForTableColumn_row_(self, _table_view, table_column, row_index):
        model_index = self.controller.control_table_model_index_for_view_row(row_index)
        if model_index is None:
            return ""
        identifier = str(table_column.identifier())
        if identifier == "preview":
            return self.controller.preview_image_for_control_row(model_index)
        if identifier == "file_datetime":
            return self.controller.file_datetime_for_control_row(model_index)
        if identifier == "track":
            return self.controller.control_table_track_labels.get(model_index, "")
        if identifier == "type":
            return normalize_control_row_type(
                self.controller.control_table_rows[model_index].get(identifier, "")
            )
        return self.controller.control_table_rows[model_index].get(identifier, "")

    def tableView_setObjectValue_forTableColumn_row_(self, _table_view, value, table_column, row_index):
        model_index = self.controller.control_table_model_index_for_view_row(row_index)
        if model_index is None:
            return
        identifier = str(table_column.identifier())
        if identifier in {"preview", "file_datetime", "track"} or identifier not in CONTROL_TABLE_COLUMNS:
            return
        self.controller.update_control_table_cell(model_index, identifier, str(value or ""))

    def tableView_shouldEditTableColumn_row_(self, table_view, _table_column, _row_index):
        if self.controller._control_table_update_locked():
            return False
        if str(_table_column.identifier()) in {"preview", "file_datetime", "track"}:
            return False
        window = table_view.window()
        if window is not None:
            disable_field_editor_text_checking(
                window.fieldEditor_forObject_(True, table_view)
            )
        self.controller._suspend_control_table_sync("editing")
        return True

    def tableViewSelectionDidChange_(self, notification):
        table_view = notification.object()
        if self.controller.control_table_programmatic_selection:
            return
        self.controller._publish_control_media_selection()
        if self.controller._handle_following_control_table_selection():
            return
        self.controller._suspend_control_table_sync("selection")
        for model_index in self.controller._selected_control_table_indexes():
            row_type = str(self.controller.control_table_rows[model_index].get("type", "")).upper()
            if row_type == "MUS":
                self.controller.showMusicDirectiveHelp_(table_view)
                break
            if row_type in {"PLY", "NAR"}:
                self.controller.showAudioSelectionHelp_(table_view)
                break
            if row_type == "CTL":
                self.controller.showControlDirectiveHelp_(table_view)
                break
            if row_type in {"CAP", "FNT"}:
                self.controller.showCaptionDirectiveHelp_(table_view)
                break

    def tableView_willDisplayCell_forTableColumn_row_(self, _table_view, cell, _table_column, row_index):
        model_index = self.controller.control_table_model_index_for_view_row(row_index)
        if model_index is None:
            return
        row_type = str(self.controller.control_table_rows[model_index].get("type", "")).upper()
        row = self.controller.control_table_rows[model_index]
        style_control_table_cell(cell, row_type, bool(row.get("disabled")))

    def tableView_heightOfRow_(self, _table_view, row_index):
        model_index = self.controller.control_table_model_index_for_view_row(row_index)
        if model_index is None:
            return 22.0
        return self.controller.control_table_row_height(model_index)

    def tableView_writeRowsWithIndexes_toPasteboard_(self, _table_view, row_indexes, pasteboard):
        indexes = []
        for view_index in range(len(self.controller.control_table_view_model_indexes)):
            if row_indexes.containsIndex_(view_index):
                model_index = self.controller.control_table_model_index_for_view_row(view_index)
                if model_index is not None:
                    indexes.append(model_index)
        if not indexes:
            return False
        self.controller.control_table_drag_indexes = indexes
        pasteboard.declareTypes_owner_([CONTROL_TABLE_DRAG_TYPE], None)
        pasteboard.setString_forType_(",".join(str(index) for index in indexes), CONTROL_TABLE_DRAG_TYPE)
        return True

    def tableView_validateDrop_proposedRow_proposedDropOperation_(self, table_view, _info, row, _operation):
        if self.controller._control_table_update_locked():
            return 0
        table_view.setDropRow_dropOperation_(row, NSTableViewDropAbove)
        return NSDragOperationMove

    def tableView_acceptDrop_row_dropOperation_(self, _table_view, _info, row, _operation):
        model_row = self.controller.control_table_model_insertion_index_for_view_row(row)
        return self.controller.move_control_rows_by_drag(model_row)


class SlideShowControlTableView(NSTableView):
    """Table view with standard editing keyboard shortcuts."""

    def initWithController_(self, controller):
        self = objc.super(SlideShowControlTableView, self).initWithFrame_(NSMakeRect(0, 0, 100, 100))
        if self is None:
            return None
        self.controller = controller
        return self

    def drawRect_(self, dirty_rect):
        objc.super(SlideShowControlTableView, self).drawRect_(dirty_rect)
        type_column = self.columnWithIdentifier_(nsstring("type"))
        if type_column < 0:
            return
        column_rect = self.rectOfColumn_(type_column)
        x = column_rect.origin.x + column_rect.size.width
        bounds = self.bounds()
        NSColor.separatorColor().setStroke()
        path = NSBezierPath.bezierPath()
        path.setLineWidth_(2.0)
        path.moveToPoint_(NSMakePoint(x, bounds.origin.y))
        path.lineToPoint_(NSMakePoint(x, bounds.origin.y + bounds.size.height))
        path.stroke()

    def menuForEvent_(self, event):
        """Select the right-clicked row and return its editing context menu."""
        point = self.convertPoint_fromView_(event.locationInWindow(), None)
        row_index = int(self.rowAtPoint_(point))
        if row_index < 0:
            return None
        selected = self.selectedRowIndexes()
        if not selected.containsIndex_(row_index):
            self.selectRowIndexes_byExtendingSelection_(
                NSIndexSet.indexSetWithIndex_(row_index),
                False,
            )

        menu = NSMenu.alloc().initWithTitle_("Control File Row")

        def add_item(title, action, enabled=True):
            item = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
            item.setTarget_(self.controller)
            item.setEnabled_(bool(enabled))
            menu.addItem_(item)

        add_item("Delete", "deleteControlRows:")
        add_item("Cut", "cutControlRows:")
        add_item("Copy", "copyControlRowsToPasteboard:")
        add_item("Paste", "pasteControlRows:")
        add_item("Insert Row", "insertControlRow:")
        if self.controller.selectedControlRowIsCaption():
            add_item("Edit Caption…", "editSelectedCaption:")
        media_rows = self.controller.selectedControlRowsAreImagesOrVideos()
        if media_rows:
            hidden = self.controller.selectedControlRowsAreHidden()
            add_item("Unhide Media" if hidden else "Hide Media", "toggleHiddenControlRows:")
        menu.addItem_(NSMenuItem.separatorItem())
        has_viewable_file = self.controller.selectedControlRowsHaveViewableFiles()
        add_item("Preview", "openSelectedControlMedia:", has_viewable_file)
        add_item("Open in Finder", "openSelectedControlRowsInFinder:", has_viewable_file)
        menu.addItem_(NSMenuItem.separatorItem())
        add_item(
            "Start Slide Show Here",
            "startSlideShowFromSelectedControlRow:",
            self.controller.selectedControlRowsCanStartSlideShow(),
        )
        return menu

    def keyDown_(self, event):
        if self.currentEditor() is not None:
            objc.super(SlideShowControlTableView, self).keyDown_(event)
            return
        key = str(event.charactersIgnoringModifiers() or event.characters() or "")
        key_code = int(event.keyCode())
        modifiers = int(event.modifierFlags())
        shortcut_down = bool(
            modifiers & (int(NSEventModifierFlagCommand) | int(NSEventModifierFlagControl))
        )
        shift_down = bool(modifiers & int(NSEventModifierFlagShift))
        if shortcut_down:
            lower_key = key.lower()
            if lower_key == "c":
                self.controller.copyControlRowsToPasteboard_(self)
                return
            if lower_key == "x":
                self.controller.cutControlRows_(self)
                return
            if lower_key == "v":
                self.controller.pasteControlRows_(self)
                return
            if lower_key == "i":
                self.controller.insertControlRow_(self)
                return
            if lower_key == "z" and shift_down:
                self.controller.redoControlTable_(self)
                return
            if lower_key == "z":
                self.controller.undoControlTable_(self)
                return
        if key_code in {51, 117}:
            self.controller.deleteControlRows_(self)
            return
        objc.super(SlideShowControlTableView, self).keyDown_(event)

    def _send_to_field_editor(self, selector, sender):
        editor = self.currentEditor()
        if editor is None:
            return False
        if editor.respondsToSelector_(selector):
            editor.performSelector_withObject_(selector, sender)
            return True
        return False

    def copy_(self, sender):
        if self._send_to_field_editor("copy:", sender):
            return
        self.controller.copyControlRowsToPasteboard_(sender)

    def cut_(self, sender):
        if self._send_to_field_editor("cut:", sender):
            return
        self.controller.cutControlRows_(sender)

    def paste_(self, sender):
        if self._send_to_field_editor("paste:", sender):
            return
        self.controller.pasteControlRows_(sender)

    def delete_(self, sender):
        if self._send_to_field_editor("delete:", sender):
            return
        self.controller.deleteControlRows_(sender)

    def deleteBackward_(self, sender):
        if self._send_to_field_editor("deleteBackward:", sender):
            return
        self.controller.deleteControlRows_(sender)

    def undo_(self, sender):
        if self._send_to_field_editor("undo:", sender):
            return
        self.controller.undoControlTable_(sender)

    def redo_(self, sender):
        if self._send_to_field_editor("redo:", sender):
            return
        self.controller.redoControlTable_(sender)


class SlideShowControlTableWindow(NSWindow):
    """Control-table window with window-wide help and search shortcuts."""

    def sendEvent_(self, event):
        """Give cell text editing priority over whole-row clipboard actions."""
        if int(event.type()) == int(NSEventTypeKeyDown):
            modifiers = int(event.modifierFlags())
            shortcut_down = bool(
                modifiers & (int(NSEventModifierFlagCommand) | int(NSEventModifierFlagControl))
            )
            key = str(event.charactersIgnoringModifiers() or "").lower()
            table = getattr(self.controller, "control_table_view", None)
            editor = table.currentEditor() if table is not None else None
            if (key == "h" and not shortcut_down
                    and not modifiers & int(NSEventModifierFlagOption)
                    and editor is None
                    and not isinstance(self.firstResponder(), (NSTextView, NSTextField))):
                self.controller.showControlDirectiveHelp_(self)
                return
            selector = {"c": "copy_", "x": "cut_", "v": "paste_"}.get(key)
            if shortcut_down and editor is not None and selector is not None:
                method = getattr(editor, selector, None)
                if method is not None:
                    method(None)
                    return
        objc.super(SlideShowControlTableWindow, self).sendEvent_(event)

    def performKeyEquivalent_(self, event):
        key = str(event.charactersIgnoringModifiers() or "").lower()
        modifiers = int(event.modifierFlags())
        if modifiers & int(NSEventModifierFlagCommand) and key == "f":
            if modifiers & int(NSEventModifierFlagShift):
                self.controller.findPreviousControlTableMatch_(self)
            else:
                self.controller.findNextControlTableMatch_(self)
            return True
        if modifiers & int(NSEventModifierFlagCommand) and key == "i":
            self.controller.insertControlRow_(self)
            return True
        return objc.super(SlideShowControlTableWindow, self).performKeyEquivalent_(event)


class GPSTrackShowGUIWindowDelegate(NSObject):
    """Window lifecycle hooks."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIWindowDelegate, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def windowDidResize_(self, _notification):
        self.controller.layout_window()

    def windowShouldClose_(self, _sender):
        if not self.controller.confirm_close():
            return False
        if getattr(self.controller, "hosted_by_adventure_map", False):
            _sender.orderOut_(None)
            return False
        NSApp().terminate_(None)
        return True


class GPSTrackShowGUIParameterWindowDelegate(NSObject):
    """Keep the parameter editor modal-like without blocking the main GUI."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIParameterWindowDelegate, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def windowDidResize_(self, _notification):
        self.controller.layoutParameterWindow()

    def windowShouldClose_(self, _sender):
        self.controller.cancelParameterEditor_(None)
        return False


class GPSTrackShowGUIPlotSelectionWindowDelegate(NSObject):
    """Turn a selection-window close into cooperative cancellation."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIPlotSelectionWindowDelegate, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def windowShouldClose_(self, _sender):
        self.controller.plotSelectionCancel_(None)
        return False

class GPSTrackShowGUIAlbumSelectionDelegate(NSObject):
    """Album selection modal delegate."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIAlbumSelectionDelegate, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def windowShouldClose_(self, _sender):
        self.controller.albumSelectionCancel_(None)
        return False


class GPSTrackShowGUIResumeSelectionDelegate(NSObject):
    """Keep the Continue checkpoint chooser modal and cancel safely."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIResumeSelectionDelegate, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def windowShouldClose_(self, _sender):
        self.controller.abortResumeSelection_(None)
        return False


class GPSTrackShowGUIPlotViewerWindowDelegate(NSObject):
    """Plot viewer lifecycle hooks."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIPlotViewerWindowDelegate, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def windowShouldClose_(self, _sender):
        self.controller.hide_plot_viewer()
        return False

    def windowWillClose_(self, notification):
        self.controller.plotViewerWindowWillClose_(notification.object())


class GPSTrackShowGUIGeoLocationsWindowDelegate(NSObject):
    """Output window lifecycle hooks."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIGeoLocationsWindowDelegate, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def windowShouldClose_(self, _sender):
        self.controller.closeGeoLocationsWindow_(None)
        return False


class GPSTrackShowGUIControlTableWindowDelegate(NSObject):
    """Hide the reusable control-table window instead of releasing it."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIControlTableWindowDelegate, self).init()
        if self is None:
            return None
        self.controller = controller
        return self

    def windowShouldClose_(self, _sender):
        self.controller.closeControlTable_(None)
        return False


class GPSTrackShowGUIPlotViewerView(NSView):
    """Key-aware plot viewer content view."""

    def initWithController_(self, controller):
        self = objc.super(GPSTrackShowGUIPlotViewerView, self).initWithFrame_(NSMakeRect(0, 0, 1200, 800))
        if self is None:
            return None
        self.controller = controller
        return self

    def acceptsFirstResponder(self):
        return True

    def keyDown_(self, event):
        key = str(event.charactersIgnoringModifiers() or event.characters() or "")
        key_code = int(event.keyCode())
        if key in {"q", "Q"}:
            self.controller.performSelector_withObject_afterDelay_("requestHidePlotViewer:", None, 0.0)
            return
        if key in {"h", "H"}:
            self.controller.toggle_plot_help()
            return
        if key_code in {123, 126}:
            self.controller.show_previous_plot()
            return
        if key_code in {124, 125}:
            self.controller.show_next_plot()
            return
        objc.super(GPSTrackShowGUIPlotViewerView, self).keyDown_(event)




class GeoLocationsOutputWriter:
    """Thread-safe line writer that forwards output into the Cocoa UI."""

    def __init__(self, controller):
        self.controller = controller
        self.buffer = ""

    def write(self, text):
        if not text:
            return 0
        self.buffer += str(text)
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            self.controller.performSelectorOnMainThread_withObject_waitUntilDone_(
                "appendGeoLocationsOutputLine:",
                line,
                False,
            )
        return len(text)

    def flush(self):
        if self.buffer:
            self.controller.performSelectorOnMainThread_withObject_waitUntilDone_(
                "appendGeoLocationsOutputLine:",
                self.buffer,
                False,
            )
            self.buffer = ""


class WorkflowAssistantBubbleView(NSView):
    """Small retained overlay that points at the next workflow control."""

    def initWithController_(self, controller):
        self = objc.super(WorkflowAssistantBubbleView, self).initWithFrame_(NSMakeRect(0, 0, 350, 112))
        if self is None:
            return None
        self.controller = controller
        self.pointer_side = "bottom"
        self.pointer_offset = 50.0
        self.target_rect = (0.0, 0.0, 1.0, 1.0)
        self.user_positioned = False
        self.user_origin = None
        self.position_stage = None
        self.drag_start_point = None
        self.drag_start_origin = None
        self.setHidden_(True)
        self.setToolTip_("Drag the assistant bubble to move it.")

        self.message_label = NSTextField.alloc().initWithFrame_(NSMakeRect(18, 18, 300, 76))
        self.message_label.setEditable_(False)
        self.message_label.setSelectable_(False)
        self.message_label.setBordered_(False)
        self.message_label.setDrawsBackground_(False)
        self.message_label.setFont_(NSFont.systemFontOfSize_(13.0))
        self.message_label.setTextColor_(NSColor.colorWithCalibratedWhite_alpha_(0.12, 1.0))
        self.message_label.setLineBreakMode_(0)
        self.message_label.setUsesSingleLineMode_(False)
        self.addSubview_(self.message_label)

        self.close_button = NSButton.alloc().initWithFrame_(NSMakeRect(318, 82, 22, 22))
        self.close_button.setTitle_("x")
        self.close_button.setBordered_(False)
        self.close_button.setFont_(NSFont.boldSystemFontOfSize_(13.0))
        self.close_button.setTarget_(controller)
        self.close_button.setAction_("disableWorkflowAssistant:")
        self.close_button.setToolTip_("Turn off the workflow assistant for this Adventure.")
        self.addSubview_(self.close_button)

        self.choice_buttons = []
        self.choice_ids = []
        self.selected_choice_index = -1
        self.action_buttons = []
        self.action_ids = []
        for index in range(3):
            button = NSButton.alloc().initWithFrame_(NSMakeRect(16 + index * 104, 14, 98, 26))
            button.setTarget_(controller)
            button.setAction_("workflowAssistantAction:")
            button.setTag_(index)
            button.setHidden_(True)
            self.addSubview_(button)
            self.action_buttons.append(button)
        return self

    def setMessage_geometry_(self, message, geometry):
        self.setContent_geometry_({"message": message}, geometry)

    def setTargetRect_(self, target_rect):
        self.target_rect = tuple(float(value) for value in target_rect)

    def setAssistantStage_(self, stage):
        stage = str(stage or "")
        if stage != self.position_stage:
            self.user_positioned = False
            self.user_origin = None
            self.position_stage = stage

    def hasUserPosition(self):
        return bool(self.user_positioned and self.user_origin is not None)

    def setContent_geometry_(self, content, geometry):
        self.pointer_side = geometry.pointer_side
        self.pointer_offset = geometry.pointer_offset
        self.setFrame_(NSMakeRect(*geometry.frame))
        if self.user_positioned:
            self.user_origin = (geometry.frame[0], geometry.frame[1])
        width = geometry.frame[2]
        height = geometry.frame[3]
        pointer_inset = 12.0
        left = pointer_inset if self.pointer_side == "left" else 0.0
        bottom = pointer_inset if self.pointer_side == "bottom" else 0.0
        right = pointer_inset if self.pointer_side == "right" else 0.0
        top = pointer_inset if self.pointer_side == "top" else 0.0
        choices = list(content.get("choices") or [])
        actions = list(content.get("actions") or [])[:3]
        controls_height = (24.0 * len(choices) + 5.0 if choices else 0.0) + (
            34.0 if actions else 0.0
        )
        self.message_label.setFrame_(
            NSMakeRect(
                left + 16.0,
                bottom + 13.0 + controls_height,
                width - left - right - 46.0,
                max(40.0, height - bottom - top - 25.0 - controls_height),
            )
        )
        self.message_label.setStringValue_(str(content.get("message", "")))
        self.close_button.setFrame_(NSMakeRect(width - right - 28.0, height - top - 28.0, 20.0, 20.0))

        previous_choice = self.selectedActionId()
        while len(self.choice_buttons) < len(choices):
            button = NSButton.alloc().initWithFrame_(NSMakeRect(16.0, 16.0, 300.0, 22.0))
            button.setButtonType_(NSButtonTypeRadio)
            button.setFont_(NSFont.systemFontOfSize_(12.0))
            button.setTarget_(self)
            button.setAction_("selectWorkflowAssistantChoice:")
            button.setHidden_(True)
            self.addSubview_(button)
            self.choice_buttons.append(button)
        self.choice_ids = [str(item[0]) for item in choices]
        selected_choice = str(content.get("selected_choice") or previous_choice)
        self.selected_choice_index = (
            self.choice_ids.index(selected_choice)
            if selected_choice in self.choice_ids
            else (0 if choices else -1)
        )
        choice_base_y = bottom + (48.0 if actions else 15.0)
        for index, button in enumerate(self.choice_buttons):
            visible = index < len(choices)
            button.setHidden_(not visible)
            if not visible:
                continue
            button.setTag_(index)
            button.setTitle_(str(choices[index][1]))
            button.setState_(
                NSControlStateValueOn if index == self.selected_choice_index else NSControlStateValueOff
            )
            button.setFrame_(
                NSMakeRect(
                    left + 16.0,
                    choice_base_y + (len(choices) - index - 1) * 24.0,
                    width - left - right - 32.0,
                    22.0,
                )
            )

        self.action_ids = [str(item[0]) for item in actions]
        action_width = max(88.0, min(148.0, (width - left - right - 32.0) / max(len(actions), 1)))
        for index, button in enumerate(self.action_buttons):
            visible = index < len(actions)
            button.setHidden_(not visible)
            if not visible:
                continue
            button.setTitle_(str(actions[index][1]))
            button.setFrame_(NSMakeRect(left + 16.0 + index * action_width, bottom + 14.0, action_width - 6.0, 27.0))
            button.setKeyEquivalent_("\r" if index == 0 else "")
        self.setNeedsDisplay_(True)

    def hitTest_(self, point):
        hit = objc.super(WorkflowAssistantBubbleView, self).hitTest_(point)
        if hit is self.message_label or hit == self.message_label:
            return self
        return hit

    def mouseDown_(self, event):
        point = event.locationInWindow()
        frame = self.frame()
        self.drag_start_point = (point.x, point.y)
        self.drag_start_origin = (frame.origin.x, frame.origin.y)

    def mouseDragged_(self, event):
        if self.drag_start_point is None or self.superview() is None:
            return
        point = event.locationInWindow()
        origin = (
            self.drag_start_origin[0] + point.x - self.drag_start_point[0],
            self.drag_start_origin[1] + point.y - self.drag_start_point[1],
        )
        bounds = self.superview().bounds()
        frame = self.frame()
        geometry = relocated_bubble_geometry(
            (bounds.origin.x, bounds.origin.y, bounds.size.width, bounds.size.height),
            self.target_rect,
            (frame.size.width, frame.size.height),
            origin,
        )
        self.user_positioned = True
        self.user_origin = (geometry.frame[0], geometry.frame[1])
        self.pointer_side = geometry.pointer_side
        self.pointer_offset = geometry.pointer_offset
        self.setFrame_(NSMakeRect(*geometry.frame))
        self.setNeedsDisplay_(True)

    def mouseUp_(self, _event):
        self.drag_start_point = None
        self.drag_start_origin = None

    def selectedActionId(self):
        if not self.choice_ids:
            return ""
        index = int(self.selected_choice_index)
        return self.choice_ids[index] if 0 <= index < len(self.choice_ids) else ""

    def selectWorkflowAssistantChoice_(self, sender):
        selected = int(sender.tag())
        if selected < 0 or selected >= len(self.choice_ids):
            return
        self.selected_choice_index = selected
        for index, button in enumerate(self.choice_buttons):
            button.setState_(
                NSControlStateValueOn if index == selected else NSControlStateValueOff
            )

    def drawRect_(self, _dirty_rect):
        bounds = self.bounds()
        inset = 12.0
        body = NSMakeRect(bounds.origin.x, bounds.origin.y, bounds.size.width, bounds.size.height)
        if self.pointer_side == "bottom":
            body.origin.y += inset
            body.size.height -= inset
        elif self.pointer_side == "top":
            body.size.height -= inset
        elif self.pointer_side == "left":
            body.origin.x += inset
            body.size.width -= inset
        else:
            body.size.width -= inset

        context = NSGraphicsContext.currentContext()
        context.saveGraphicsState()
        shadow = NSShadow.alloc().init()
        shadow.setShadowColor_(NSColor.colorWithCalibratedWhite_alpha_(0.0, 0.28))
        shadow.setShadowBlurRadius_(7.0)
        shadow.setShadowOffset_(NSMakeSize(0.0, -2.0))
        shadow.set()
        fill = NSColor.colorWithCalibratedRed_green_blue_alpha_(0.98, 0.95, 0.78, 0.98)
        fill.setFill()
        NSColor.colorWithCalibratedWhite_alpha_(0.55, 1.0).setStroke()
        body_path = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(body, 12.0, 12.0)
        body_path.setLineWidth_(1.0)
        body_path.fill()
        body_path.stroke()

        triangle = NSBezierPath.bezierPath()
        offset = self.pointer_offset
        if self.pointer_side == "bottom":
            triangle.moveToPoint_(NSMakePoint(offset - 10.0, inset + 1.0))
            triangle.lineToPoint_(NSMakePoint(offset, 0.0))
            triangle.lineToPoint_(NSMakePoint(offset + 10.0, inset + 1.0))
        elif self.pointer_side == "top":
            top = bounds.size.height - inset - 1.0
            triangle.moveToPoint_(NSMakePoint(offset - 10.0, top))
            triangle.lineToPoint_(NSMakePoint(offset, bounds.size.height))
            triangle.lineToPoint_(NSMakePoint(offset + 10.0, top))
        elif self.pointer_side == "left":
            triangle.moveToPoint_(NSMakePoint(inset + 1.0, offset - 10.0))
            triangle.lineToPoint_(NSMakePoint(0.0, offset))
            triangle.lineToPoint_(NSMakePoint(inset + 1.0, offset + 10.0))
        else:
            right = bounds.size.width - inset - 1.0
            triangle.moveToPoint_(NSMakePoint(right, offset - 10.0))
            triangle.lineToPoint_(NSMakePoint(bounds.size.width, offset))
            triangle.lineToPoint_(NSMakePoint(right, offset + 10.0))
        triangle.closePath()
        triangle.fill()
        context.restoreGraphicsState()


class GPXTrackerController(NSObject):
    """Main Cocoa controller."""

    def initWithProjectDirectory_projectFile_(self, project_directory, project_file):
        self = objc.super(GPXTrackerController, self).init()
        if self is None:
            return None
        self.base_dir = Path(__file__).resolve().parent
        self.lifecycle_retired = False
        self.lifecycle_status_threads = []
        self.current_project_dir = None
        self.startup_project_directory = None
        self.startup_project_file = None
        if project_directory:
            self.startup_project_directory = Path(str(project_directory)).expanduser()
        if project_file:
            self.startup_project_file = Path(str(project_file)).expanduser()
        self.rows = []
        self.columns = []
        self.current_project_file = None
        self.current_control_file = None
        self.track_map_base = ""
        self.gpx_identity = None
        self.adventure_records = []
        self.adventure_combo_entries = []
        self.project_file_menu_refreshing = False
        self.committed_adventure_name = ""
        self.adventure_name_commit_in_progress = False
        self.adventure_name_editing_enabled = True
        self.shared_asset_warning_accepted = set()
        self.recent_adventures = self._load_recent_adventures()
        self.last_picture_import_directory = None
        self.title_image = None
        self.media_import_panel = None
        self.media_import_completion_handler = None
        self.media_import_prepare_existing_on_cancel = False
        self.music_source = None
        self.music_playlist = None
        self.narration_source = None
        self.narration_playlist = None
        self.audio_section_expanded = False
        self.adventure_export_options = {}
        self.parameters = default_parameters()
        self.weather_consent = "unasked"
        self.untimed_prompt_suppressions = set()
        self.hosted_by_adventure_map = False
        self.adventure_map_host = None
        self.project_media_watcher = None
        self.project_gpx_watcher = None
        self.project_media_watch_seen_paths = set()
        self.pending_discovered_media = set()
        self.discovered_media_retry_scheduled = False
        self.discovered_media_generate_maps = True
        self.pending_map_provider_action = None
        self.pending_slideshow_after_map_generation = None
        self.slideshow_dependency_preflight_running = False
        self.slideshow_dependency_preflight_generation = 0
        self.slideshow_preflight_cache_key = None
        self.slideshow_startup_started_at = None
        self.slideshow_process_started_at = None
        self.time_lapse_media_min_fraction = self.parameters["timelapse.media_min_fraction"]
        self.track_map_edge_margin_fraction = self.parameters["trackmaps.edge_margin_fraction"]
        self.slideshow_resume_history = []
        self.media_identity_source_project = None
        self.project_dirty = False
        self.skip_next_project_dir_dirty = False
        self.adventure_autosave_timer = None
        self.adventure_autosave_suspended = 0
        self.adventure_autosave_error = None
        self.directory_activation_in_progress = False
        self.gpx_field_manually_changed = False
        self.progress_total = 0
        self.skipped_media_windows = []
        self.plot_viewer_window = None
        self.plot_viewer_view = None
        self.plot_viewer_image_view = None
        self.plot_viewer_caption = None
        self.plot_viewer_help_view = None
        self.plot_viewer_paths = []
        self.plot_viewer_index = 0
        self.plot_viewer_delegate = None
        self.plot_viewer_closing = False
        self.album_selection_window = None
        self.album_selection_table = None
        self.album_selection_rows = []
        self.album_selection_result = None
        self.slideshow_process = None
        self.album_selection_data_source = None
        self.album_selection_delegate = None
        self.resume_selection_window = None
        self.resume_selection_table = None
        self.resume_selection_rows = []
        self.resume_selection_result = None
        self.resume_selection_data_source = None
        self.resume_selection_delegate = None
        self.resume_selection_play_button = None
        self.geolocations_window = None
        self.geolocations_text_view = None
        self.geolocations_cancel_button = None
        self.geolocations_skip_button = None
        self.geolocations_close_button = None
        self.geolocations_window_delegate = None
        self.geolocations_thread = None
        self.geolocations_cancel_event = None
        self.geolocations_running = False
        self.geolocations_result_path = None
        self.geolocations_mode = None
        self.geolocations_temp_paths = []
        self.geolocations_places_overwrite = False
        self.geolocations_skip_place_names = False
        self.geolocations_skip_weather = False
        self.processing_phase_title = None
        self.preserve_processing_output_next = False
        self.assistant_control_skip_maps = False
        self.assistant_control_replace_without_confirmation = False
        self.status_refresh_generation = 0
        self.project_status_processing_gate = threading.Event()
        self.project_status_processing_gate.set()
        self.media_counts_cache = None
        self.control_ready_cache = None
        self.track_maps_status_cache = None
        self.track_endpoint_place_missing_cache = 0
        self.gpx_ready_cache = None
        self.project_status_pending = False
        self.pending_control_update_after_status = None
        self.pending_control_update_offer_after_status = None
        self.media_review_map_preparation = None
        self.workflow_assistant_state = normalize_assistant_state(None, existing_adventure=False)
        self.workflow_assistant_stage = None
        self.assistant_place_names_pending_save = False
        self.control_table_window = None
        self.control_table_window_delegate = None
        self.control_table_view = None
        self.control_table_data_source = None
        self.control_table_rows = []
        self.control_table_view_model_indexes = []
        self.control_table_model_to_view_index = {}
        self.control_table_path = None
        self.control_table_file_signature = None
        self.control_table_pending_refresh = None
        self.control_table_undo_stack = []
        self.control_table_redo_stack = []
        self.control_table_hint_label = None
        self.control_table_help_button = None
        self.control_table_drag_indexes = []
        stored_preview_size = NSUserDefaults.standardUserDefaults().stringForKey_(
            CONTROL_PREVIEW_PREFERENCE_KEY
        )
        self.control_table_preview_size = normalize_control_preview_size(stored_preview_size)
        self.control_table_preview_cache = ThumbnailMemoryCache()
        self.control_table_preview_pending = {}
        self.control_table_preview_generation = 0
        self.control_table_preview_executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=2,
            thread_name_prefix="control-preview",
        )
        self.control_table_preview_shutdown = False
        self.control_table_preview_prune_started = False
        self.control_table_preview_created_since_prune = 0
        self.control_table_resolved_path_cache = {}
        self.control_table_row_datetime_cache = {}
        self.control_table_file_datetime_cache = {}
        self.control_table_show_previews = self.control_table_preview_size != "off"
        self.control_table_media_hidden = False
        self.control_table_filter_key = "all"
        self.control_table_track_labels = {}
        self.control_table_hidden_track_rows = set()
        self.control_table_visible_tracks_only = False
        self.control_table_media_filter_button = None
        self.control_table_filter_popup = None
        self.control_table_reset_filter_button = None
        self.control_table_jump_to_show_button = None
        self.control_table_sync_enabled = False
        self.control_table_programmatic_selection = False
        self.slideshow_live_state = None
        self.slideshow_live_state_sequence = -1
        self.slideshow_command_file = None
        self.slideshow_settings_request_sequence = 0
        self.slideshow_restore_after_settings_pending = False
        self.slideshow_command_sequence = 0
        self.control_table_preview_popup = None
        self.control_table_search_field = None
        self.control_table_search_status = None
        self.control_table_search_matches = []
        self.control_table_search_position = -1
        self.control_table_search_query = ""
        self.control_table_recovery_timer = None
        self.control_table_dirty = False
        self.control_table_last_snapshot_time = 0.0
        self.music_directive_help_window = None
        self.music_directive_help_text = None
        self.control_directive_help_window = None
        self.control_directive_help_text = None
        self.caption_directive_help_window = None
        self.caption_directive_help_text = None
        self.saved_project_payload = None
        self.media_viewer = None
        self.media_browser_window = None
        self.media_browser_window_delegate = (
            GPSTrackShowGUIMediaBrowserWindowDelegate.alloc().initWithController_(self)
        )
        self.media_browser_table = None
        self.media_browser_data_source = None
        self.media_browser_merge_button = None
        self.media_browser_hint_label = None
        self.media_browser_rows = []
        self.media_browser_items = []
        self.media_browser_mode = "view"
        self.media_browser_sort_column = "name"
        self.media_browser_sort_ascending = True
        self.media_update_plan = None
        self.control_file_update_plan = None
        self.media_update_pending_plan = None
        self.media_update_analysis_append = False
        self.media_update_append_paths = []
        self.control_file_update_result = None
        self.media_update_preview_window = None
        self.media_update_preview_table = None
        self.media_update_preview_data_source = None
        self.media_update_preview_place_checkbox = None
        self.media_update_preview_apply_button = None
        self.media_update_preview_track_text = None
        self.media_update_preview_filter_popup = None
        self.media_update_preview_hint = None
        self.media_update_preview_date_button = None
        self.media_update_preview_filter = "review"
        self.media_update_preview_visible_items = []
        self.media_update_preview_sort_column = "new_time"
        self.media_update_preview_sort_ascending = True
        self.main_help_window = None
        self.license_document_windows = {}
        self.parameter_window = None
        self.parameter_window_delegate = None
        self.parameter_form_scroll = None
        self.parameter_form_view = None
        self.parameter_section_buttons = []
        self.parameter_controls = {}
        self.parameter_steppers = {}
        self.parameter_tag_to_key = {}
        self.parameter_draft = {}
        self.parameter_current_section = SECTION_ORDER[0]
        self.parameter_show_advanced = False
        self.parameter_advanced_checkbox = None
        self.parameter_error_label = None
        self.parameter_apply_button = None
        self.parameter_editor_controller = None
        self.gpx_editor_controller = None
        self.plot_creation_thread = None
        self.plot_cancel_event = None
        self.plot_creation_image_paths = []
        self.plot_selection_window = None
        self.plot_selection_table = None
        self.plot_selection_data_source = None
        self.plot_selection_range_field = None
        self.plot_selection_all_checkbox = None
        self.plot_selection_create_button = None
        self.plot_selection_accept_button = None
        self.plot_selection_progress = None
        self.plot_selection_status_label = None
        self.plot_selection_report_label = None
        self.plot_selection_context = None
        self.plot_selection_analysis_thread = None
        self.plot_selection_analysis_cancel_event = None
        self.plot_selection_analysis_token = 0
        self.plot_selection_analysis_error = None
        self.last_manual_map_payload = None
        self.plot_selection_window_delegate = (
            GPSTrackShowGUIPlotSelectionWindowDelegate.alloc().initWithController_(self)
        )
        self.plot_selection_result = None
        self.plot_selection_rows = []
        self.network_state = network_availability.state
        self.last_status_message = "Choose or create an adventure directory to begin."
        self._build_window()
        network_availability.add_listener(self._network_state_changed)
        self._apply_network_state(self.network_state)
        self.saved_project_payload = self._collect_project_payload()
        return self

    def init(self):
        return self.initWithProjectDirectory_projectFile_(None, None)

    def _build_window(self):
        initial_height = float(PREFERRED_WINDOW_HEIGHT)
        screen = NSScreen.mainScreen()
        if screen is not None:
            initial_height = min(
                initial_height,
                max(float(MIN_WINDOW_HEIGHT), float(screen.visibleFrame().size.height) - 24.0),
            )
        rect = NSMakeRect(120.0, 28.0, 980.0, initial_height)
        style = (
            NSWindowStyleMaskTitled
            | NSWindowStyleMaskClosable
            | NSWindowStyleMaskMiniaturizable
            | NSWindowStyleMaskResizable
        )
        self.window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect,
            style,
            NSBackingStoreBuffered,
            False,
        )
        self.window.setTitle_(PROGRAM_TITLE)
        self.window.setMinSize_((MIN_WINDOW_WIDTH, MIN_WINDOW_HEIGHT))

        content = self.window.contentView()
        self.root_view = NSView.alloc().initWithFrame_(content.bounds())
        self.root_view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        content.addSubview_(self.root_view)

        self.header_text_label = self._make_label("myCamino GPS Track Slide Show", 26.0, bold=True, centered=False)
        self.root_view.addSubview_(self.header_text_label)

        self.header_logo_view = NSImageView.alloc().initWithFrame_(NSMakeRect(0, 0, 100, 100))
        self.header_logo_view.setImageScaling_(NSImageScaleProportionallyUpOrDown)
        self.header_logo_view.setImageAlignment_(NSImageAlignCenter)
        logo_path = bundled_resource_path("myCaminoTrackLogo.PNG")
        if logo_path.exists():
            self.header_logo_view.setImage_(NSImage.alloc().initWithContentsOfFile_(str(logo_path)))
        self.root_view.addSubview_(self.header_logo_view)

        self.parameter_button = self._make_icon_button(
            ["sf:gearshape", "NSActionTemplate"],
            "Settings",
            "showParameterEditor:",
        )
        self.parameter_button.setToolTip_("Edit project-specific workflow, slide-show, map, GPX, PDF, location, and map-service settings.")
        self.root_view.addSubview_(self.parameter_button)

        self.adventure_status_checkbox = self._make_section_status_checkbox()
        self.root_view.addSubview_(self.adventure_status_checkbox)
        self.adventure_box = self._make_box_label("Adventure")
        self.root_view.addSubview_(self.adventure_box)
        self.adventure_divider = self._make_section_divider()

        self.project_dir_label = self._make_label("Project directory")
        self.root_view.addSubview_(self.project_dir_label)
        self.project_dir_field = NSComboBox.alloc().initWithFrame_(NSMakeRect(0, 0, 100, FIELD_HEIGHT))
        self.project_dir_field.setFont_(NSFont.systemFontOfSize_(13.0))
        self.project_dir_field.setPlaceholderString_("Enter/select a project directory")
        self.project_dir_field.setCompletes_(True)
        self.project_dir_field.setUsesDataSource_(False)
        self.project_dir_field.addItemsWithObjectValues_([str(path) for path in self.recent_adventures])
        self.project_dir_field.setDelegate_(self)
        self.project_dir_field.setTag_(101)
        self.project_dir_field.setTarget_(self)
        self.project_dir_field.setAction_("projectDirectoryCommitted:")
        self.root_view.addSubview_(self.project_dir_field)

        self.project_dir_button = self._make_file_icon_button("chooseProjectDirectory:", "Choose or create the project directory.")
        self.root_view.addSubview_(self.project_dir_button)

        self.title_field_label = self._make_label("Adventure name")
        self.root_view.addSubview_(self.title_field_label)
        self.title_field = NSComboBox.alloc().initWithFrame_(NSMakeRect(0, 0, 100, FIELD_HEIGHT))
        self.title_field.setFont_(NSFont.systemFontOfSize_(13.0))
        self.title_field.setPlaceholderString_("Select or enter an Adventure name")
        self.title_field.setCompletes_(True)
        self.title_field.setUsesDataSource_(False)
        self.title_field.setDelegate_(self)
        self.title_field.setTag_(102)
        self.title_field.setTarget_(self)
        self.title_field.setAction_("adventureNameCommitted:")
        self.root_view.addSubview_(self.title_field)
        self.adventure_name_edit_button = self._make_button(
            "Edit",
            "editAdventureName:",
        )
        self.adventure_name_edit_button.setEnabled_(False)
        self.root_view.addSubview_(self.adventure_name_edit_button)

        self.description_label = self._make_label("Description")
        self.root_view.addSubview_(self.description_label)
        self.description_scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(0, 0, 100, 100))
        self.description_scroll.setHasVerticalScroller_(True)
        self.description_scroll.setHasHorizontalScroller_(False)
        self.description_scroll.setBorderType_(1)
        self.description_scroll.setAutoresizingMask_(0)
        self.description_text = NSTextView.alloc().initWithFrame_(NSMakeRect(0, 0, 100, 100))
        self.description_text.setVerticallyResizable_(True)
        self.description_text.setHorizontallyResizable_(False)
        self.description_text.setRichText_(False)
        self.description_text.setFont_(NSFont.systemFontOfSize_(13.0))
        self.description_text.setString_("")
        self.description_text.setAutoresizingMask_(NSViewWidthSizable)
        description_container = self.description_text.textContainer()
        if description_container is not None:
            description_container.setWidthTracksTextView_(True)
        self.description_scroll.setDocumentView_(self.description_text)
        self.root_view.addSubview_(self.description_scroll)

        self.title_image_label = self._make_label("Title image")
        self.title_image_field = self._make_text_field(
            "First image in the slide-show control file"
        )
        self.title_image_field.setEditable_(False)
        self.title_image_choose_button = self._make_file_icon_button(
            "chooseTitleImage:",
            "Choose the image shown below the Intro description.",
        )
        self.title_image_default_button = self._make_button(
            "Use First",
            "useFirstTitleImage:",
        )
        self.root_view.addSubview_(self.title_image_label)
        self.root_view.addSubview_(self.title_image_field)
        self.root_view.addSubview_(self.title_image_choose_button)
        self.root_view.addSubview_(self.title_image_default_button)

        self.help_button = self._make_button("Help", "showMainHelp:")
        self.version_label = self._make_label(compact_version_label(), 9.0)
        self.version_label.setAlignment_(1)
        self.version_label.setTextColor_(NSColor.secondaryLabelColor())
        self.version_label.setToolTip_(full_version_label())
        self.assistant_checkbox = self._make_checkbox("Assistant", "toggleWorkflowAssistant:")
        self.assistant_checkbox.setState_(NSControlStateValueOn)
        self.quit_button = self._make_button("Quit", "quit:")
        self.root_view.addSubview_(self.help_button)
        self.root_view.addSubview_(self.version_label)
        self.root_view.addSubview_(self.assistant_checkbox)
        self.root_view.addSubview_(self.quit_button)

        self.gpx_status_checkbox = self._make_section_status_checkbox()
        self.root_view.addSubview_(self.gpx_status_checkbox)
        self.gpx_box = self._make_box_label("GPX Files")
        self.root_view.addSubview_(self.gpx_box)
        self.gpx_divider = self._make_section_divider()

        self.gpx_label = self._make_label("Selected GPX file(s)")
        self.root_view.addSubview_(self.gpx_label)
        self.gpx_no_gpx_checkbox = self._make_checkbox(
            "No GPX file - use only photos",
            "noGPXNeededChanged:",
        )
        self.root_view.addSubview_(self.gpx_no_gpx_checkbox)
        self.gpx_field = NSComboBox.alloc().initWithFrame_(NSMakeRect(0, 0, 100, FIELD_HEIGHT))
        self.gpx_field.setFont_(NSFont.systemFontOfSize_(13.0))
        self.gpx_field.setPlaceholderString_("Choose one or more .gpx files")
        self.gpx_field.setCompletes_(True)
        self.gpx_field.setUsesDataSource_(False)
        self.gpx_field.setDelegate_(self)
        self.gpx_field.setTag_(103)
        self.gpx_field.setTarget_(self)
        self.gpx_field.setAction_("gpxSelectionCommitted:")
        self.root_view.addSubview_(self.gpx_field)

        self.gpx_button = self._make_button("Choose", "selectGPXFile:")
        self.root_view.addSubview_(self.gpx_button)
        self.gpx_folder_button = self._make_file_icon_button("openGPXFolder:", "Open the project folder in Finder to manage GPX files.")
        self.root_view.addSubview_(self.gpx_folder_button)
        self.gpx_edit_button = self._make_button("Add & Edit Tracks", "addAndEditTracks:")
        self.gpx_photo_tracks_button = self._make_button(
            "Photo Tracks",
            "createTracksFromPhotos:",
        )

        self.track_maps_status_checkbox = self._make_section_status_checkbox()
        self.root_view.addSubview_(self.track_maps_status_checkbox)
        self.track_maps_box = self._make_box_label("Maps")
        self.root_view.addSubview_(self.track_maps_box)
        self.track_maps_divider = self._make_section_divider()
        self.gpx_track_images_label = self._make_label("Maps")
        self.gpx_make_plots_button = self._make_button("Generate and Update Maps", "makePlots:")
        self.gpx_view_plots_button = self._make_button("View Maps", "viewPlots:")
        self.gpx_edit_plots_button = self._make_file_icon_button("editPlots:")
        self.gpx_cancel_plots_button = self._make_button("Cancel", "cancelMakePlots:")
        self.gpx_cancel_plots_button.setHidden_(True)
        self.root_view.addSubview_(self.gpx_edit_button)
        self.root_view.addSubview_(self.gpx_photo_tracks_button)
        self.root_view.addSubview_(self.gpx_track_images_label)
        self.root_view.addSubview_(self.gpx_make_plots_button)
        self.root_view.addSubview_(self.gpx_view_plots_button)
        self.root_view.addSubview_(self.gpx_edit_plots_button)
        self.root_view.addSubview_(self.gpx_cancel_plots_button)

        self.gpx_summary_label = self._make_label(default_gpx_summary_text(), size=12.0)
        self.root_view.addSubview_(self.gpx_summary_label)
        self.track_maps_summary_label = self._make_label("No GPX file selected.", size=12.0)
        self.root_view.addSubview_(self.track_maps_summary_label)

        self.media_status_checkbox = self._make_section_status_checkbox()
        self.root_view.addSubview_(self.media_status_checkbox)
        self.media_box = self._make_box_label("Media")
        self.root_view.addSubview_(self.media_box)
        self.media_divider = self._make_section_divider()
        self.media_label = self._make_label("Photos & Video Clips:")
        self.root_view.addSubview_(self.media_label)
        self.media_import_button = self._make_button("Import", "importMediaFiles:")
        self.media_view_button = self._make_button("View", "viewMediaFiles:")
        self.media_edit_button = self._make_file_icon_button("editMediaFiles:")
        self.media_metadata_button = self._make_button(
            "Update Metadata",
            "updateMediaMetadata:",
        )
        self.media_place_names_checkbox = self._make_checkbox(
            "Add place names",
            "fieldChanged:",
        )
        self.media_weather_checkbox = self._make_checkbox(
            "Add historical weather",
            "fieldChanged:",
        )
        self.root_view.addSubview_(self.media_import_button)
        self.root_view.addSubview_(self.media_view_button)
        self.root_view.addSubview_(self.media_edit_button)
        self.root_view.addSubview_(self.media_metadata_button)
        self.root_view.addSubview_(self.media_place_names_checkbox)
        self.root_view.addSubview_(self.media_weather_checkbox)
        self.media_summary_label = self._make_label("No project directory selected.", size=12.0)
        self.root_view.addSubview_(self.media_summary_label)

        self.control_file_status_checkbox = self._make_section_status_checkbox()
        self.root_view.addSubview_(self.control_file_status_checkbox)
        self.control_box = self._make_box_label("Control File")
        self.root_view.addSubview_(self.control_box)
        self.control_divider = self._make_section_divider()
        self.control_file_label = self._make_label("Control file")
        self.root_view.addSubview_(self.control_file_label)
        self.control_file_field = NSComboBox.alloc().initWithFrame_(NSMakeRect(0, 0, 100, FIELD_HEIGHT))
        self.control_file_field.setFont_(NSFont.systemFontOfSize_(13.0))
        self.control_file_field.setPlaceholderString_("Select or enter a .lst filename")
        self.control_file_field.setCompletes_(True)
        self.control_file_field.setUsesDataSource_(False)
        self.control_file_field.setDelegate_(self)
        self.control_file_field.setTag_(104)
        self.control_file_field.setTarget_(self)
        self.control_file_field.setAction_("controlFileCommitted:")
        self.root_view.addSubview_(self.control_file_field)
        self.control_file_create_button = self._make_button("Create", "createControlFile:")
        self.control_file_edit_button = self._make_button("Edit", "editControlFile:")
        self.control_file_update_button = self._make_button("Update Control File", "updateControlFile:")
        self.root_view.addSubview_(self.control_file_create_button)
        self.root_view.addSubview_(self.control_file_edit_button)
        self.root_view.addSubview_(self.control_file_update_button)
        self.control_file_summary_label = self._make_label("No slide show control file available.", size=12.0)
        self.root_view.addSubview_(self.control_file_summary_label)

        self.music_box = self._make_box_label("Audio")
        self.root_view.addSubview_(self.music_box)
        self.music_divider = self._make_section_divider()
        self.audio_disclosure_button = self._make_button(
            "+",
            "toggleAudioSection:",
        )
        self.audio_disclosure_button.setToolTip_(
            "Expand or collapse the Music and Narration controls."
        )
        self.root_view.addSubview_(self.audio_disclosure_button)
        self.no_music_checkbox = self._make_checkbox("No Audio", "noMusicChanged:")
        self.root_view.addSubview_(self.no_music_checkbox)
        self.music_help_button = self._make_link_button("Help", "showMusicDirectiveHelp:")
        self.root_view.addSubview_(self.music_help_button)
        self.music_label = self._make_label("Playlist")
        self.music_field = self._make_text_field(
            "No playlist selected - alphabetical order"
        )
        self.music_field.setTarget_(self)
        self.music_field.setAction_("musicPlaylistCommitted:")
        self.music_playlist_select_button = self._make_button(
            "Choose",
            "chooseMusicPlaylist:",
        )
        self.music_choose_button = self._make_file_icon_button(
            "openMusicFolder:",
            "Open the project audio folder.",
        )
        self.music_playlist_button = self._make_button("Create Playlist", "createMusicPlaylist:")
        self.music_playlist_update_button = self._make_button("Update Playlist", "updateMusicPlaylist:")
        self.music_playlist_edit_button = self._make_button("Edit Playlist", "editMusicPlaylist:")
        self.normalize_video_audio_button = self._make_button(
            "Normalize Video Audio",
            "normalizeVideoAudio:",
        )
        self.video_normalization_summary_label = self._make_label(
            "Video-audio normalization has not been checked.",
            size=12.0,
        )
        self.music_summary_label = self._make_label(
            "No playlist selected; alphabetical order.",
            size=12.0,
        )
        self.narration_label = self._make_label("Narration")
        self.narration_field = self._make_text_field("No narration playlist selected")
        self.narration_field.setTarget_(self)
        self.narration_field.setAction_("narrationPlaylistCommitted:")
        self.narration_playlist_select_button = self._make_button("Choose", "chooseNarrationPlaylist:")
        self.narration_folder_button = self._make_file_icon_button(
            "openNarrationFolder:",
            "Open the project narration folder.",
        )
        self.narration_playlist_button = self._make_button("Create Playlist", "createNarrationPlaylist:")
        self.narration_playlist_update_button = self._make_button("Update Playlist", "updateNarrationPlaylist:")
        self.narration_playlist_edit_button = self._make_button("Edit Playlist", "editNarrationPlaylist:")
        self.narration_summary_label = self._make_label("No narrator audio available.", size=12.0)
        for control in (
            self.music_label,
            self.music_field,
            self.music_playlist_select_button,
            self.music_choose_button,
            self.music_playlist_button,
            self.music_playlist_update_button,
            self.music_playlist_edit_button,
            self.music_summary_label,
            self.normalize_video_audio_button,
            self.video_normalization_summary_label,
            self.narration_label,
            self.narration_field,
            self.narration_playlist_select_button,
            self.narration_folder_button,
            self.narration_playlist_button,
            self.narration_playlist_update_button,
            self.narration_playlist_edit_button,
            self.narration_summary_label,
        ):
            self.root_view.addSubview_(control)

        self.slideshow_box = self._make_box_label("Start Slide Show")
        self.root_view.addSubview_(self.slideshow_box)
        self.slideshow_divider = self._make_section_divider()
        self.slideshow_label = self._make_label("Slide show")
        self.root_view.addSubview_(self.slideshow_label)
        self.slideshow_start_button = self._make_button("Start", "startSelectedSlideShow:")
        self.slideshow_continue_button = self._make_button("Continue", "continueSelectedSlideShow:")
        self.slideshow_continue_button.setEnabled_(False)
        self.slideshow_choose_button = self._make_button("Choose", "editControlFile:")
        self.pdf_summary_button = self._make_button("Export", "exportPdfSummary:")
        self.root_view.addSubview_(self.slideshow_start_button)
        self.root_view.addSubview_(self.slideshow_continue_button)
        self.root_view.addSubview_(self.slideshow_choose_button)
        self.root_view.addSubview_(self.pdf_summary_button)

        self.status_label = self._make_status_label("Choose or create an adventure directory to begin.")
        self.root_view.addSubview_(self.status_label)
        self.progress_bar = NSProgressIndicator.alloc().initWithFrame_(NSMakeRect(0, 0, 100, PROGRESS_HEIGHT))
        self.progress_bar.setIndeterminate_(False)
        self.progress_bar.setMinValue_(0.0)
        self.progress_bar.setMaxValue_(1.0)
        self.progress_bar.setDoubleValue_(0.0)
        self.progress_bar.setHidden_(True)
        self.root_view.addSubview_(self.progress_bar)

        self._install_main_window_regions()

        self.workflow_assistant_bubble = WorkflowAssistantBubbleView.alloc().initWithController_(self)
        self.root_view.addSubview_(self.workflow_assistant_bubble)

        self.window_delegate = GPSTrackShowGUIWindowDelegate.alloc().initWithController_(self)
        self.window.setDelegate_(self.window_delegate)

        self.notification_center = NSNotificationCenter.defaultCenter()
        self.notification_center.addObserver_selector_name_object_(
            self,
            "controlTextDidEndEditing:",
            NSControlTextDidEndEditingNotification,
            None,
        )
        self.notification_center.addObserver_selector_name_object_(
            self,
            "textDidChange:",
            "NSTextDidChangeNotification",
            self.description_text,
        )
        self.notification_center.addObserver_selector_name_object_(
            self,
            "projectDirectoryComboSelectionChanged:",
            "NSComboBoxSelectionDidChangeNotification",
            self.project_dir_field,
        )
        for combo in (self.title_field, self.gpx_field, self.control_file_field):
            self.notification_center.addObserver_selector_name_object_(
                self,
                "projectFileComboSelectionChanged:",
                "NSComboBoxSelectionDidChangeNotification",
                combo,
            )

        self._sync_legacy_parameter_controls()
        self.layout_window()
        self._configure_tooltips()
        self._configure_key_view_loop()
        self.refresh_section_status_indicators()

    def _install_main_window_regions(self):
        """Move existing controls into fixed header/footer and scrolling workflow views."""
        header_controls = (
            self.header_text_label,
            self.header_logo_view,
            self.parameter_button,
            self.help_button,
            self.version_label,
            self.assistant_checkbox,
        )
        footer_controls = (
            self.slideshow_box,
            self.slideshow_divider,
            self.slideshow_label,
            self.slideshow_start_button,
            self.slideshow_continue_button,
            self.slideshow_choose_button,
            self.pdf_summary_button,
            self.quit_button,
            self.status_label,
            self.progress_bar,
        )
        header_ids = {id(control) for control in header_controls}
        footer_ids = {id(control) for control in footer_controls}
        existing_controls = list(self.root_view.subviews())

        self.main_header_view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 100, MAIN_HEADER_HEIGHT))
        self.main_footer_view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 100, MAIN_FOOTER_HEIGHT))
        self.workflow_scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(0, 0, 100, 100))
        self.workflow_scroll.setHasVerticalScroller_(True)
        self.workflow_scroll.setHasHorizontalScroller_(False)
        self.workflow_scroll.setAutohidesScrollers_(True)
        self.workflow_scroll.setDrawsBackground_(False)
        self.workflow_scroll.setBorderType_(0)
        self.workflow_view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, 100, 100))
        self.workflow_scroll.setDocumentView_(self.workflow_view)
        self.workflow_document_height = 0.0
        self.main_layout_initialized = False

        for control in existing_controls:
            control.removeFromSuperview()
            if id(control) in header_ids:
                self.main_header_view.addSubview_(control)
            elif id(control) in footer_ids:
                self.main_footer_view.addSubview_(control)
            else:
                self.workflow_view.addSubview_(control)

        self.root_view.addSubview_(self.workflow_scroll)
        self.root_view.addSubview_(self.main_header_view)
        self.root_view.addSubview_(self.main_footer_view)

    def _make_box_label(self, text):
        label = self._make_label(text, size=14.0, bold=True, centered=False)
        label.setTextColor_(NSColor.controlAccentColor())
        return label

    def _make_section_divider(self):
        divider = NSBox.alloc().initWithFrame_(NSMakeRect(0.0, 0.0, 100.0, 1.0))
        divider.setBoxType_(NSBoxSeparator)
        self.root_view.addSubview_(divider)
        return divider

    def _make_label(self, text, size=13.0, bold=False, centered=False):
        field = NSTextField.labelWithString_(text)
        font = NSFont.boldSystemFontOfSize_(size) if bold else NSFont.systemFontOfSize_(size)
        field.setFont_(font)
        if centered:
            field.setAlignment_(2)
        return field

    def _make_status_label(self, text):
        field = NSTextField.labelWithString_(text)
        field.setFont_(NSFont.systemFontOfSize_(12.0))
        field.setDrawsBackground_(True)
        field.setBackgroundColor_(NSColor.windowBackgroundColor())
        field.setBezeled_(True)
        return field

    def _make_text_field(self, placeholder):
        field = NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, 100, FIELD_HEIGHT))
        field.setFont_(NSFont.systemFontOfSize_(13.0))
        field.setPlaceholderString_(placeholder)
        return field

    def _recent_adventures_store_path(self):
        return Path.home() / "Library" / "Application Support" / "myCamino GPS Track Show" / "recent_adventures.json"

    def _load_recent_adventures(self):
        store_path = self._recent_adventures_store_path()
        try:
            payload = json.loads(store_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(payload, list):
            return []
        recent = []
        seen = set()
        for item in payload:
            try:
                path = Path(str(item)).expanduser().resolve(strict=False)
            except OSError:
                continue
            key = str(path)
            if (path.is_dir() or (path.suffix.casefold() == ".adv" and path.is_file())) and key not in seen:
                recent.append(path)
                seen.add(key)
            if len(recent) >= 10:
                break
        if len(recent) != len(payload):
            self.recent_adventures = recent
            self._save_recent_adventures()
        return recent

    def _save_recent_adventures(self):
        store_path = self._recent_adventures_store_path()
        try:
            store_path.parent.mkdir(parents=True, exist_ok=True)
            store_path.write_text(
                json.dumps([str(path) for path in self.recent_adventures[:10]], indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except OSError:
            pass

    def _refresh_recent_adventure_menu(self):
        if not hasattr(self, "project_dir_field"):
            return
        self.project_dir_field.removeAllItems()
        self.project_dir_field.addItemsWithObjectValues_([str(path) for path in self.recent_adventures[:10]])

    def _remember_recent_adventure(self, project_dir):
        try:
            path = Path(project_dir).expanduser().resolve(strict=False)
        except OSError:
            return
        current = self.current_project_file
        if path.is_dir() and current is not None and Path(current).parent.resolve(strict=False) == path:
            path = Path(current).resolve(strict=False)
        if not (path.is_dir() or (path.suffix.casefold() == ".adv" and path.is_file())):
            return
        path_key = str(path)
        self.recent_adventures = [item for item in self.recent_adventures if str(item) != path_key
            and not (path.suffix.casefold() == ".adv" and Path(item).resolve(strict=False) == path.parent)]
        self.recent_adventures.insert(0, path)
        normalized = []
        seen = set()
        for item in self.recent_adventures:
            item = Path(item).expanduser().resolve(strict=False)
            key = str(item)
            if key not in seen:
                normalized.append(item)
                seen.add(key)
            if len(normalized) >= 10:
                break
        self.recent_adventures = normalized
        self._save_recent_adventures()
        self._refresh_recent_adventure_menu()

    def _make_button(self, title, action):
        button = make_liquid_glass_button(NSMakeRect(0, 0, BUTTON_WIDTH, FIELD_HEIGHT))
        button.setTitle_(title)
        button.setTarget_(self)
        button.setAction_(action)
        return button

    def _make_checkbox(self, title, action):
        button = NSButton.alloc().initWithFrame_(NSMakeRect(0, 0, 100, FIELD_HEIGHT))
        button.setButtonType_(NSButtonTypeSwitch)
        button.setTitle_(title)
        button.setTarget_(self)
        button.setAction_(action)
        return button

    def _make_link_button(self, title, action):
        button = NSButton.alloc().initWithFrame_(NSMakeRect(0, 0, 44.0, FIELD_HEIGHT))
        button.setBordered_(False)
        button.setTitle_(title)
        button.setFont_(NSFont.systemFontOfSize_(11.0))
        button.setContentTintColor_(NSColor.linkColor())
        button.setTarget_(self)
        button.setAction_(action)
        return button

    def _make_section_status_checkbox(self):
        button = NSButton.alloc().initWithFrame_(NSMakeRect(0, 0, SECTION_STATUS_SIZE, FIELD_HEIGHT))
        button.setButtonType_(NSButtonTypeSwitch)
        button.setEnabled_(False)
        button.setTitle_("")
        button.setToolTip_("Shows whether the minimum required step for this section is complete.")
        return button

    def _set_section_status_checkbox(self, button, complete, tooltip):
        color = NSColor.systemGreenColor() if complete else NSColor.systemRedColor()
        title = "✓" if complete else "✗"
        attributes = {
            NSForegroundColorAttributeName: color,
            NSFontAttributeName: NSFont.boldSystemFontOfSize_(14.0),
        }
        attributed_title = NSAttributedString.alloc().initWithString_attributes_(title, attributes)
        button.setState_(NSControlStateValueOn if complete else 0)
        button.setAttributedTitle_(attributed_title)
        button.setToolTip_(tooltip)

    def _make_file_icon_button(self, action, tooltip="Choose a file."):
        button = NSButton.alloc().initWithFrame_(NSMakeRect(0, 0, FILE_BUTTON_WIDTH, FILE_BUTTON_WIDTH))
        browse_image = NSImage.imageNamed_(NSImageNameFolder)
        if browse_image is not None:
            button.setImage_(browse_image)
            button.setImagePosition_(2)
            button.setTitle_("")
        else:
            button.setTitle_("...")
        button.setBordered_(False)
        button.setTarget_(self)
        button.setAction_(action)
        button.setToolTip_(tooltip)
        return button

    def _configure_tooltips(self):
        self.adventure_box.setToolTip_("Project identity: choose the adventure folder, name, and description.")
        self.project_dir_label.setToolTip_("Working directory where the adventure data, plots, media, and control files are stored.")
        self.project_dir_field.setToolTip_("Type or choose the project directory. The dropdown offers the last ten adventure folders. Missing directories are created when selected.")
        self.project_dir_button.setToolTip_("Choose or create the project directory.")
        self.title_field_label.setToolTip_("Select, create, rename, or copy an Adventure in the current project directory.")
        self.title_field.setToolTip_(
            "The dropdown lists valid Adventures and copied templates that need adaptation. "
            "Use Edit before changing the active Adventure name."
        )
        self.adventure_name_edit_button.setToolTip_(
            "Unlock the Adventure name for one rename or copy operation."
        )
        self.description_label.setToolTip_("Optional short description of this adventure.")
        self.description_text.setToolTip_("Enter a short free-text adventure description.")
        self.title_image_label.setToolTip_(
            "Optional image shown below the description on the Intro page."
        )
        self.title_image_field.setToolTip_(
            "If empty, the first still image in the control file is used."
        )
        self.title_image_default_button.setToolTip_(
            "Use the first still image in the control file."
        )

        self.gpx_box.setToolTip_("Optional measured GPX track input and editing. GPX is not required when Journey source is Media locations.")
        self.gpx_label.setToolTip_("Selected GPX file or files for this adventure.")
        self.gpx_no_gpx_checkbox.setToolTip_(
            "Select this when no GPX track is available. The slide show will use GPS positions stored with the photos and videos."
        )
        self.gpx_field.setToolTip_("GPX filename in the project directory. External files are copied into the project directory after confirmation.")
        self.gpx_button.setToolTip_(
            "Choose one or more GPX files. Multiple files are joined into one Adventure GPX in the GPX Editor."
        )
        self.gpx_folder_button.setToolTip_("Open Finder with GPX files in the project directory so they can be renamed or deleted.")
        self.gpx_edit_button.setToolTip_("Open GPXEditor to add or edit tracks and save the active GPX file.")
        self.gpx_photo_tracks_button.setToolTip_(
            "Create editable estimated GPX stage tracks from project photo/video GPS positions."
        )
        self.track_maps_box.setToolTip_("Maps are generated automatically after media preparation. Use this section to repair or deliberately regenerate the shared overview and both map variants.")
        self.gpx_track_images_label.setToolTip_("Map-generation actions.")
        self.gpx_make_plots_button.setToolTip_("Select logical stages and generate missing or stale Standard and Time-Lapse maps together.")
        self.gpx_view_plots_button.setToolTip_("Open the map viewer for the overview and existing Standard and Time-Lapse maps.")
        self.gpx_edit_plots_button.setToolTip_("Open the trackimages folder in Finder.")
        self.gpx_cancel_plots_button.setToolTip_("Cancel plot generation after the current image finishes.")
        self.gpx_summary_label.setToolTip_("Summary of the selected GPX file.")
        self.track_maps_summary_label.setToolTip_("Shows how many measured-track or media-stage maps exist and whether the overview is current.")

        self.media_box.setToolTip_("Import and manage photos and video clips for this adventure.")
        self.media_label.setToolTip_("Photo and video media stored in the project directory.")
        self.media_import_button.setToolTip_("Import selected image and video files into the project directory without duplicating existing files.")
        self.media_view_button.setToolTip_("Open the project photos and videos in the built-in viewer.")
        self.media_edit_button.setToolTip_("Open the project directory in Finder.")
        self.media_metadata_button.setToolTip_(
            "Check media metadata and refresh only missing, invalid, legacy, or changed sidecars. "
            "The selected place-name options are applied afterwards."
        )
        self.media_place_names_checkbox.setToolTip_(
            "Add readable place names from GPS coordinates while metadata is prepared or updated."
        )
        self.media_weather_checkbox.setToolTip_(
            "Send media coordinates and exposure times to Open-Meteo and add missing historical weather to sidecars."
        )
        self.media_summary_label.setToolTip_("Current count of imported photos and video clips.")

        self.control_box.setToolTip_("Create and edit the slide-show control file used to merge media, dates, maps, and geolocations.")
        self.control_file_label.setToolTip_("Select an existing .lst file or enter the filename that Create should produce.")
        self.control_file_field.setToolTip_("The active slide-show control file. The dropdown lists .lst files in this project directory.")
        self.control_file_create_button.setToolTip_("Create the sorted slide-show control file. Missing media GPS is inferred from a uniquely matching timed track when current generated maps are available; adjacent media is then associated with nearby stages.")
        self.control_file_edit_button.setToolTip_("Open the editable control-file table.")
        self.control_file_update_button.setToolTip_(
            "Review current map references, newly discovered media, and metadata changes. "
            "Add, Metadata, and Move are selected independently; omitted media is never inserted silently."
        )
        self.control_file_summary_label.setToolTip_("Shows whether a control file exists and counts images, videos, track maps, media-location maps, dates, and the overview map.")

        self.music_box.setToolTip_("Optional background music and playlist controls.")
        self.no_music_checkbox.setToolTip_(
            "Hide the music controls and start slide shows without background music."
        )
        self.music_help_button.setToolTip_(
            "Explain #MUSIC directives, playlist labels, albums, loops, volume, and audio switching."
        )
        self.slideshow_box.setToolTip_("Launch the final slide show or export a GPX track report as PDF or Word.")
        self.slideshow_label.setToolTip_("Choose Standard or Time-Lapse playback before starting.")
        self.slideshow_label.setToolTip_("The initial playback style is selected in Settings. Use t and Shift-t during playback to change it.")
        self.slideshow_start_button.setToolTip_("Launch the selected slide-show type from the beginning.")
        self.slideshow_continue_button.setToolTip_(
            "Choose one of the last twenty automatically saved slide-show checkpoints, including its music position."
        )
        self.slideshow_choose_button.setToolTip_(
            "Open the control-file editor, choose an exact row, and use Start Slide Show Here."
        )
        self.pdf_summary_button.setToolTip_("Export a PDF or editable Word report, with optional maps and elevation profiles.")
        self.music_label.setToolTip_("The active playlist inside the project's fixed audio folder.")
        self.music_field.setToolTip_(
            "Shows the selected .playlist file. Without a selected playlist, "
            "audio files play in alphabetical relative-path order."
        )
        self.music_playlist_select_button.setToolTip_(
            "Choose an existing .playlist file from the project's audio folder."
        )
        self.music_choose_button.setToolTip_(
            "Open the project audio folder in Finder. Copy audio files and album "
            "directories into this folder."
        )
        self.music_playlist_button.setToolTip_(
            "Create a new named playlist in the project audio folder with unique "
            "$album and $file labels."
        )
        self.music_playlist_update_button.setToolTip_("Preserve the playlist and append newly discovered audio files with unique labels.")
        self.music_playlist_edit_button.setToolTip_(
            "Open the active playlist in TextEdit. If needed, create one first "
            "from the project audio folder."
        )
        self.music_summary_label.setToolTip_("Shows the number of playable audio files and whether playlist or alphabetical ordering is used.")
        self.no_music_checkbox.setToolTip_("Disable both background music and narration for the slide show.")
        self.narration_field.setToolTip_("Selected narrator playlist in the project's fixed narration folder.")
        self.narration_folder_button.setToolTip_("Open the narration folder to add narrator files or chapter folders.")
        self.normalize_video_audio_button.setToolTip_(
            "Prepare reusable project video copies with normalized audio. Originals remain unchanged and current copies are skipped."
        )
        self.video_normalization_summary_label.setToolTip_(
            "Shows current, stale, missing, and audio-free normalized video copies."
        )

        self.help_button.setToolTip_("Show a simple overview of the program and the recommended workflow.")
        self.assistant_checkbox.setToolTip_(
            "Show or hide the Adventure-specific assistant that points to the next required workflow step."
        )
        self.quit_button.setToolTip_("Auto-save pending Adventure changes and quit the program.")
        self.status_label.setToolTip_("Current operation status.")
        self.progress_bar.setToolTip_("Progress for longer-running operations.")

    def _configure_key_view_loop(self):
        self.window.setInitialFirstResponder_(self.project_dir_field)
        self.project_dir_field.setNextKeyView_(self.project_dir_button)
        self.project_dir_button.setNextKeyView_(self.title_field)
        self.title_field.setNextKeyView_(self.adventure_name_edit_button)
        self.adventure_name_edit_button.setNextKeyView_(self.description_text)
        self.description_text.setNextKeyView_(self.title_image_choose_button)
        self.title_image_choose_button.setNextKeyView_(self.title_image_default_button)
        self.title_image_default_button.setNextKeyView_(self.gpx_field)
        self.gpx_field.setNextKeyView_(self.gpx_button)
        self.gpx_button.setNextKeyView_(self.gpx_folder_button)
        self.gpx_folder_button.setNextKeyView_(self.gpx_edit_button)
        self.gpx_edit_button.setNextKeyView_(self.gpx_photo_tracks_button)
        self.gpx_photo_tracks_button.setNextKeyView_(self.gpx_no_gpx_checkbox)
        self.gpx_no_gpx_checkbox.setNextKeyView_(self.media_import_button)
        self.media_import_button.setNextKeyView_(self.media_view_button)
        self.media_view_button.setNextKeyView_(self.media_edit_button)
        self.media_edit_button.setNextKeyView_(self.media_place_names_checkbox)
        self.media_place_names_checkbox.setNextKeyView_(self.media_weather_checkbox)
        self.media_weather_checkbox.setNextKeyView_(self.media_metadata_button)
        self.media_metadata_button.setNextKeyView_(self.gpx_make_plots_button)
        self.gpx_make_plots_button.setNextKeyView_(self.gpx_view_plots_button)
        self.gpx_view_plots_button.setNextKeyView_(self.gpx_edit_plots_button)
        self.gpx_edit_plots_button.setNextKeyView_(self.gpx_cancel_plots_button)
        self.gpx_cancel_plots_button.setNextKeyView_(self.control_file_field)
        self.control_file_field.setNextKeyView_(self.control_file_create_button)
        self.control_file_create_button.setNextKeyView_(self.control_file_edit_button)
        self.control_file_edit_button.setNextKeyView_(self.control_file_update_button)
        self.control_file_update_button.setNextKeyView_(self.audio_disclosure_button)
        self.audio_disclosure_button.setNextKeyView_(self.no_music_checkbox)
        self.no_music_checkbox.setNextKeyView_(self.music_help_button)
        self.music_help_button.setNextKeyView_(self.music_field)
        self.music_field.setNextKeyView_(self.music_playlist_select_button)
        self.music_playlist_select_button.setNextKeyView_(self.music_choose_button)
        self.music_choose_button.setNextKeyView_(self.music_playlist_button)
        self.music_playlist_button.setNextKeyView_(self.music_playlist_update_button)
        self.music_playlist_update_button.setNextKeyView_(self.music_playlist_edit_button)
        self.music_playlist_edit_button.setNextKeyView_(self.narration_field)
        self.narration_field.setNextKeyView_(self.narration_playlist_select_button)
        self.narration_playlist_select_button.setNextKeyView_(self.narration_folder_button)
        self.narration_folder_button.setNextKeyView_(self.narration_playlist_button)
        self.narration_playlist_button.setNextKeyView_(self.narration_playlist_update_button)
        self.narration_playlist_update_button.setNextKeyView_(self.narration_playlist_edit_button)
        self.narration_playlist_edit_button.setNextKeyView_(self.normalize_video_audio_button)
        self.normalize_video_audio_button.setNextKeyView_(self.slideshow_start_button)
        self.slideshow_start_button.setNextKeyView_(self.slideshow_continue_button)
        self.slideshow_continue_button.setNextKeyView_(self.slideshow_choose_button)
        self.slideshow_choose_button.setNextKeyView_(self.pdf_summary_button)
        self.pdf_summary_button.setNextKeyView_(self.quit_button)
        self.quit_button.setNextKeyView_(self.assistant_checkbox)
        self.assistant_checkbox.setNextKeyView_(self.help_button)
        self.help_button.setNextKeyView_(self.parameter_button)
        self.parameter_button.setNextKeyView_(self.project_dir_field)

    def layout_window(self):
        bounds = self.root_view.bounds()
        width = max(float(bounds.size.width), float(MIN_WINDOW_WIDTH))
        height = max(float(bounds.size.height), float(MIN_WINDOW_HEIGHT))
        progress_visible = not bool(self.progress_bar.isHidden())
        footer_height = (
            MAIN_FOOTER_PROGRESS_HEIGHT if progress_visible else MAIN_FOOTER_HEIGHT
        )
        workflow_height = max(1.0, height - MAIN_HEADER_HEIGHT - footer_height)

        self.main_header_view.setFrame_(
            NSMakeRect(0.0, height - MAIN_HEADER_HEIGHT, width, MAIN_HEADER_HEIGHT)
        )
        self.main_footer_view.setFrame_(NSMakeRect(0.0, 0.0, width, footer_height))
        self.workflow_scroll.setFrame_(
            NSMakeRect(0.0, footer_height, width, workflow_height)
        )

        clip_view = self.workflow_scroll.contentView()
        old_document_height = max(float(self.workflow_document_height), workflow_height)
        old_visible_height = float(clip_view.bounds().size.height)
        old_origin_y = float(clip_view.bounds().origin.y)
        distance_from_top = max(
            0.0,
            old_document_height - (old_origin_y + old_visible_height),
        )

        audio_details_visible = bool(
            self.parameters.get("audio.enabled", False)
            and self.audio_section_expanded
        )
        media_only = str(
            self.parameters.get("trackmaps.route_source", "automatic")
        ) == "media"
        required_document_height = main_workflow_document_height(
            audio_details_visible,
            media_only,
        )
        document_height = max(workflow_height, required_document_height)
        self.workflow_document_height = document_height
        self.workflow_view.setFrame_(NSMakeRect(0.0, 0.0, width, document_height))

        self._layout_main_header(width)
        self._layout_main_workflow(width, document_height, media_only, audio_details_visible)
        self._layout_main_footer(width, footer_height, progress_visible)

        visible_height = float(clip_view.bounds().size.height)
        if self.main_layout_initialized:
            target_y = document_height - visible_height - distance_from_top
        else:
            target_y = document_height - visible_height
            self.main_layout_initialized = True
        clip_view.scrollToPoint_(NSMakePoint(0.0, max(0.0, target_y)))
        self.workflow_scroll.reflectScrolledClipView_(clip_view)
        self.layout_workflow_assistant()

    def _layout_main_header(self, width):
        left_x = PADDING
        logo_size = 64.0
        logo_x = width - PADDING - logo_size
        parameter_size = 34.0
        parameter_x = logo_x - parameter_size - INNER_GAP
        help_width = 62.0
        help_x = parameter_x - help_width - INNER_GAP
        assistant_width = 92.0
        assistant_x = help_x - assistant_width - INNER_GAP
        version_width = 132.0
        version_x = assistant_x - version_width - INNER_GAP
        self.header_text_label.setFrame_(
            NSMakeRect(left_x, 22.0, max(180.0, version_x - left_x - INNER_GAP), 34.0)
        )
        self.version_label.setFrame_(NSMakeRect(version_x, 31.0, version_width, 16.0))
        self.assistant_checkbox.setFrame_(
            NSMakeRect(assistant_x, 23.0, assistant_width, parameter_size)
        )
        self.help_button.setFrame_(NSMakeRect(help_x, 21.0, help_width, parameter_size))
        self.parameter_button.setFrame_(
            NSMakeRect(parameter_x, 21.0, parameter_size, parameter_size)
        )
        self.header_logo_view.setFrame_(NSMakeRect(logo_x, 6.0, logo_size, logo_size))

    def _layout_main_workflow(self, width, height, media_only, audio_details_visible):
        left_x = PADDING
        section_label_x = PADDING + SECTION_STATUS_SIZE + 4.0
        field_x = left_x + LABEL_WIDTH + INNER_GAP
        usable_width = width - 2.0 * PADDING
        description_width = usable_width - LABEL_WIDTH - INNER_GAP
        current_top = height - PADDING

        def section_header(status, label, divider, label_width):
            nonlocal current_top
            row_y = current_top - FIELD_HEIGHT
            if status is not None:
                status.setFrame_(
                    NSMakeRect(PADDING, row_y + 5.0, SECTION_STATUS_SIZE, FIELD_HEIGHT)
                )
                label_x = section_label_x
            else:
                label_x = PADDING
            label.setFrame_(NSMakeRect(label_x, row_y + 5.0, label_width, 18.0))
            divider.setFrame_(
                NSMakeRect(label_x, current_top - 1.0, max(20.0, width - PADDING - label_x), 1.0)
            )
            current_top = row_y - ROW_GAP
            return row_y

        # Adventure: the project directory now shares the section heading row.
        header_y = section_header(
            self.adventure_status_checkbox,
            self.adventure_box,
            self.adventure_divider,
            86.0,
        )
        project_field_width = description_width - FILE_BUTTON_WIDTH - INNER_GAP
        self.project_dir_field.setFrame_(
            NSMakeRect(field_x, header_y, project_field_width, FIELD_HEIGHT)
        )
        self.project_dir_button.setFrame_(
            NSMakeRect(
                field_x + project_field_width + INNER_GAP,
                header_y,
                FILE_BUTTON_WIDTH,
                FILE_BUTTON_WIDTH,
            )
        )
        self.project_dir_label.setHidden_(True)

        row_y = current_top - FIELD_HEIGHT
        adventure_edit_width = 62.0
        adventure_name_width = description_width - adventure_edit_width - INNER_GAP
        self.title_field_label.setFrame_(NSMakeRect(left_x, row_y + 4.0, LABEL_WIDTH, 18.0))
        self.title_field.setFrame_(NSMakeRect(field_x, row_y, adventure_name_width, FIELD_HEIGHT))
        self.adventure_name_edit_button.setFrame_(
            NSMakeRect(
                field_x + adventure_name_width + INNER_GAP,
                row_y,
                adventure_edit_width,
                FIELD_HEIGHT,
            )
        )
        current_top = row_y - ROW_GAP

        row_y = current_top - DESCRIPTION_HEIGHT
        self.description_label.setFrame_(
            NSMakeRect(left_x, row_y + DESCRIPTION_HEIGHT - 18.0, LABEL_WIDTH, 18.0)
        )
        self.description_scroll.setFrame_(
            NSMakeRect(field_x, row_y, description_width, DESCRIPTION_HEIGHT)
        )
        self.description_text.setFrame_(NSMakeRect(0, 0, description_width, DESCRIPTION_HEIGHT))
        description_container = self.description_text.textContainer()
        if description_container is not None:
            description_container.setContainerSize_(
                NSMakeSize(description_width, 10_000_000.0)
            )
            description_container.setWidthTracksTextView_(True)
        current_top = row_y - ROW_GAP

        row_y = current_top - FIELD_HEIGHT
        title_image_button_width = 82.0
        title_image_field_width = (
            description_width
            - FILE_BUTTON_WIDTH
            - title_image_button_width
            - 2.0 * INNER_GAP
        )
        self.title_image_label.setFrame_(NSMakeRect(left_x, row_y + 4.0, LABEL_WIDTH, 18.0))
        self.title_image_field.setFrame_(
            NSMakeRect(field_x, row_y, title_image_field_width, FIELD_HEIGHT)
        )
        self.title_image_choose_button.setFrame_(
            NSMakeRect(
                field_x + title_image_field_width + INNER_GAP,
                row_y,
                FILE_BUTTON_WIDTH,
                FILE_BUTTON_WIDTH,
            )
        )
        self.title_image_default_button.setFrame_(
            NSMakeRect(
                field_x + title_image_field_width + FILE_BUTTON_WIDTH + 2.0 * INNER_GAP,
                row_y,
                title_image_button_width,
                FIELD_HEIGHT,
            )
        )
        current_top = row_y - BLOCK_GAP

        # GPX retains its compact source selector in the heading and details below.
        header_y = section_header(
            self.gpx_status_checkbox,
            self.gpx_box,
            self.gpx_divider,
            78.0,
        )
        self.gpx_no_gpx_checkbox.setFrame_(
            NSMakeRect(field_x, header_y, 220.0, FIELD_HEIGHT)
        )
        row_y = current_top - FIELD_HEIGHT
        gpx_choose_width = 76.0
        photo_tracks_width = 116.0
        if media_only:
            self.gpx_photo_tracks_button.setFrame_(
                NSMakeRect(field_x, row_y, photo_tracks_width, FIELD_HEIGHT)
            )
        else:
            gpx_field_width = (
                description_width
                - gpx_choose_width
                - FILE_BUTTON_WIDTH
                - EDIT_BUTTON_WIDTH
                - photo_tracks_width
                - 4.0 * INNER_GAP
            )
            self.gpx_label.setFrame_(NSMakeRect(left_x, row_y + 4.0, LABEL_WIDTH, 18.0))
            self.gpx_field.setFrame_(NSMakeRect(field_x, row_y, gpx_field_width, FIELD_HEIGHT))
            x = field_x + gpx_field_width + INNER_GAP
            self.gpx_button.setFrame_(NSMakeRect(x, row_y, gpx_choose_width, FIELD_HEIGHT))
            x += gpx_choose_width + INNER_GAP
            self.gpx_folder_button.setFrame_(
                NSMakeRect(x, row_y, FILE_BUTTON_WIDTH, FILE_BUTTON_WIDTH)
            )
            x += FILE_BUTTON_WIDTH + INNER_GAP
            self.gpx_edit_button.setFrame_(
                NSMakeRect(x, row_y - 1.0, EDIT_BUTTON_WIDTH, FIELD_HEIGHT + 2.0)
            )
            x += EDIT_BUTTON_WIDTH + INNER_GAP
            self.gpx_photo_tracks_button.setFrame_(
                NSMakeRect(x, row_y - 1.0, photo_tracks_width, FIELD_HEIGHT + 2.0)
            )
            summary_y = row_y - 18.0
            self.gpx_summary_label.setFrame_(
                NSMakeRect(field_x, summary_y, description_width, 18.0)
            )
            row_y = summary_y
        current_top = row_y - BLOCK_GAP

        # Media actions share the heading row; only the status remains below.
        header_y = section_header(
            self.media_status_checkbox,
            self.media_box,
            self.media_divider,
            58.0,
        )
        self.media_label.setHidden_(True)
        x = field_x
        self.media_import_button.setFrame_(NSMakeRect(x, header_y, SMALL_BUTTON_WIDTH, FIELD_HEIGHT))
        x += SMALL_BUTTON_WIDTH + INNER_GAP
        self.media_view_button.setFrame_(NSMakeRect(x, header_y, SMALL_BUTTON_WIDTH, FIELD_HEIGHT))
        x += SMALL_BUTTON_WIDTH + INNER_GAP
        self.media_edit_button.setFrame_(
            NSMakeRect(x, header_y, FILE_BUTTON_WIDTH, FILE_BUTTON_WIDTH)
        )
        x += FILE_BUTTON_WIDTH + 2.0 * INNER_GAP
        self.media_place_names_checkbox.setFrame_(
            NSMakeRect(x, header_y, 132.0, FIELD_HEIGHT)
        )
        x += 132.0 + INNER_GAP
        self.media_weather_checkbox.setFrame_(
            NSMakeRect(x, header_y, 166.0, FIELD_HEIGHT)
        )
        metadata_width = 180.0
        self.media_metadata_button.setFrame_(
            NSMakeRect(field_x + description_width - metadata_width, header_y, metadata_width, FIELD_HEIGHT)
        )
        summary_y = current_top - 18.0
        self.media_summary_label.setFrame_(
            NSMakeRect(field_x, summary_y, description_width, 18.0)
        )
        current_top = summary_y - BLOCK_GAP

        # Map actions share the heading row.
        header_y = section_header(
            self.track_maps_status_checkbox,
            self.track_maps_box,
            self.track_maps_divider,
            44.0,
        )
        self.gpx_track_images_label.setHidden_(True)
        x = field_x
        self.gpx_make_plots_button.setFrame_(NSMakeRect(x, header_y, 190.0, FIELD_HEIGHT))
        x += 190.0 + INNER_GAP
        self.gpx_view_plots_button.setFrame_(NSMakeRect(x, header_y, 92.0, FIELD_HEIGHT))
        x += 92.0 + INNER_GAP
        self.gpx_edit_plots_button.setFrame_(
            NSMakeRect(x, header_y, FILE_BUTTON_WIDTH, FILE_BUTTON_WIDTH)
        )
        x += FILE_BUTTON_WIDTH + INNER_GAP
        self.gpx_cancel_plots_button.setFrame_(NSMakeRect(x, header_y, 72.0, FIELD_HEIGHT))
        summary_y = current_top - 18.0
        self.track_maps_summary_label.setFrame_(
            NSMakeRect(field_x, summary_y, description_width, 18.0)
        )
        current_top = summary_y - BLOCK_GAP

        # Control-file selector and actions share one heading row.
        header_y = section_header(
            self.control_file_status_checkbox,
            self.control_box,
            self.control_divider,
            92.0,
        )
        self.control_file_label.setHidden_(True)
        create_width = 76.0
        edit_width = 76.0
        update_width = 154.0
        control_field_width = max(
            220.0,
            description_width
            - create_width
            - edit_width
            - update_width
            - 3.0 * INNER_GAP,
        )
        self.control_file_field.setFrame_(
            NSMakeRect(field_x, header_y, control_field_width, FIELD_HEIGHT)
        )
        x = field_x + control_field_width + INNER_GAP
        self.control_file_create_button.setFrame_(
            NSMakeRect(x, header_y, create_width, FIELD_HEIGHT)
        )
        x += create_width + INNER_GAP
        self.control_file_edit_button.setFrame_(
            NSMakeRect(x, header_y, edit_width, FIELD_HEIGHT)
        )
        x += edit_width + INNER_GAP
        self.control_file_update_button.setFrame_(
            NSMakeRect(x, header_y, update_width, FIELD_HEIGHT)
        )
        summary_y = current_top - 18.0
        self.control_file_summary_label.setFrame_(
            NSMakeRect(field_x, summary_y, description_width, 18.0)
        )
        current_top = summary_y - BLOCK_GAP

        # Audio keeps its always-available controls in the heading row.
        header_y = section_header(None, self.music_box, self.music_divider, 52.0)
        disclosure_x = PADDING + 58.0
        self.audio_disclosure_button.setFrame_(
            NSMakeRect(disclosure_x, header_y + 2.0, 24.0, 24.0)
        )
        self.no_music_checkbox.setFrame_(
            NSMakeRect(disclosure_x + 30.0, header_y, 110.0, FIELD_HEIGHT)
        )
        self.music_help_button.setFrame_(
            NSMakeRect(disclosure_x + 142.0, header_y, 42.0, FIELD_HEIGHT)
        )
        normalize_x = field_x + 190.0
        self.normalize_video_audio_button.setFrame_(
            NSMakeRect(normalize_x, header_y, 170.0, FIELD_HEIGHT)
        )
        self.video_normalization_summary_label.setFrame_(
            NSMakeRect(
                normalize_x + 178.0,
                header_y + 4.0,
                max(120.0, width - PADDING - normalize_x - 178.0),
                18.0,
            )
        )

        if audio_details_visible:
            row_y = current_top - FIELD_HEIGHT
            self.music_label.setFrame_(NSMakeRect(left_x, row_y + 4.0, LABEL_WIDTH, 18.0))
            music_action_width = (
                68.0 + FILE_BUTTON_WIDTH + 100.0 + 100.0 + 84.0 + 5.0 * INNER_GAP
            )
            music_field_width = max(200.0, description_width - music_action_width)
            self.music_field.setFrame_(
                NSMakeRect(field_x, row_y, music_field_width, FIELD_HEIGHT)
            )
            playlist_select_x = field_x + music_field_width + INNER_GAP
            self.music_playlist_select_button.setFrame_(
                NSMakeRect(playlist_select_x, row_y, 68.0, FIELD_HEIGHT)
            )
            music_choose_x = playlist_select_x + 68.0 + INNER_GAP
            self.music_choose_button.setFrame_(
                NSMakeRect(music_choose_x, row_y, FILE_BUTTON_WIDTH, FILE_BUTTON_WIDTH)
            )
            playlist_x = music_choose_x + FILE_BUTTON_WIDTH + INNER_GAP
            self.music_playlist_button.setFrame_(
                NSMakeRect(playlist_x, row_y, 100.0, FIELD_HEIGHT)
            )
            playlist_update_x = playlist_x + 100.0 + INNER_GAP
            self.music_playlist_update_button.setFrame_(
                NSMakeRect(playlist_update_x, row_y, 100.0, FIELD_HEIGHT)
            )
            playlist_edit_x = playlist_update_x + 100.0 + INNER_GAP
            self.music_playlist_edit_button.setFrame_(
                NSMakeRect(playlist_edit_x, row_y, 84.0, FIELD_HEIGHT)
            )
            music_summary_y = row_y - 18.0
            self.music_summary_label.setFrame_(
                NSMakeRect(field_x, music_summary_y, description_width, 18.0)
            )
            narration_y = music_summary_y - FIELD_HEIGHT - 4.0
            self.narration_label.setFrame_(
                NSMakeRect(left_x, narration_y + 4.0, LABEL_WIDTH, 18.0)
            )
            self.narration_field.setFrame_(
                NSMakeRect(field_x, narration_y, music_field_width, FIELD_HEIGHT)
            )
            self.narration_playlist_select_button.setFrame_(
                NSMakeRect(playlist_select_x, narration_y, 68.0, FIELD_HEIGHT)
            )
            self.narration_folder_button.setFrame_(
                NSMakeRect(music_choose_x, narration_y, FILE_BUTTON_WIDTH, FILE_BUTTON_WIDTH)
            )
            self.narration_playlist_button.setFrame_(
                NSMakeRect(playlist_x, narration_y, 100.0, FIELD_HEIGHT)
            )
            self.narration_playlist_update_button.setFrame_(
                NSMakeRect(playlist_update_x, narration_y, 100.0, FIELD_HEIGHT)
            )
            self.narration_playlist_edit_button.setFrame_(
                NSMakeRect(playlist_edit_x, narration_y, 84.0, FIELD_HEIGHT)
            )
            self.narration_summary_label.setFrame_(
                NSMakeRect(field_x, narration_y - 18.0, description_width, 18.0)
            )

    def _layout_main_footer(self, width, height, progress_visible):
        left_x = PADDING
        field_x = left_x + LABEL_WIDTH + INNER_GAP
        description_width = width - 2.0 * PADDING - LABEL_WIDTH - INNER_GAP
        row_y = height - FIELD_HEIGHT - 6.0
        self.slideshow_divider.setFrame_(
            NSMakeRect(PADDING, height - 1.0, width - 2.0 * PADDING, 1.0)
        )
        self.slideshow_box.setFrame_(
            NSMakeRect(PADDING, row_y + 5.0, 118.0, 18.0)
        )
        self.slideshow_label.setHidden_(True)
        x = field_x
        self.slideshow_start_button.setFrame_(
            NSMakeRect(x, row_y, SMALL_BUTTON_WIDTH, FIELD_HEIGHT)
        )
        x += SMALL_BUTTON_WIDTH + INNER_GAP
        self.slideshow_continue_button.setFrame_(
            NSMakeRect(x, row_y, SMALL_BUTTON_WIDTH, FIELD_HEIGHT)
        )
        x += SMALL_BUTTON_WIDTH + INNER_GAP
        self.slideshow_choose_button.setFrame_(
            NSMakeRect(x, row_y, SMALL_BUTTON_WIDTH, FIELD_HEIGHT)
        )
        x += SMALL_BUTTON_WIDTH + INNER_GAP
        self.pdf_summary_button.setFrame_(NSMakeRect(x, row_y, 124.0, FIELD_HEIGHT))
        self.quit_button.setFrame_(
            NSMakeRect(field_x + description_width - BUTTON_WIDTH, row_y, BUTTON_WIDTH, FIELD_HEIGHT)
        )
        status_y = 8.0
        self.status_label.setFrame_(
            NSMakeRect(field_x, status_y, description_width, STATUS_HEIGHT)
        )
        progress_y = status_y + STATUS_HEIGHT + 4.0
        self.progress_bar.setFrame_(
            NSMakeRect(
                field_x,
                progress_y,
                description_width,
                PROGRESS_HEIGHT if progress_visible else 0.0,
            )
        )

    def _resize_main_window_for_audio_visibility(self, was_visible, is_visible):
        """Resize by the Audio-detail delta while preserving the window's top edge."""
        if bool(was_visible) == bool(is_visible) or self.window is None:
            return
        old_frame = self.window.frame()
        old_content = self.window.contentView().bounds().size
        old_top = float(old_frame.origin.y + old_frame.size.height)
        maximum_height = None
        screen = self.window.screen() or NSScreen.mainScreen()
        if screen is not None:
            chrome_height = max(0.0, float(old_frame.size.height - old_content.height))
            maximum_height = float(screen.visibleFrame().size.height) - chrome_height
        target_height = audio_disclosure_window_height(
            float(old_content.height),
            bool(was_visible),
            bool(is_visible),
            maximum_height,
        )
        self.window.setContentSize_(NSMakeSize(float(old_content.width), target_height))
        new_frame = self.window.frame()
        origin_y = old_top - float(new_frame.size.height)
        if screen is not None:
            visible = screen.visibleFrame()
            origin_y = max(float(visible.origin.y), origin_y)
        self.window.setFrameOrigin_(NSMakePoint(float(old_frame.origin.x), origin_y))

    def set_status(self, message: str):
        if getattr(self, "lifecycle_retired", False):
            return
        self.last_status_message = str(message)
        suffix = {
            "offline": "Offline - online work paused",
            "recovering": "Connection found - resuming shortly",
        }.get(getattr(self, "network_state", "online"), "")
        displayed = (
            f"{self.last_status_message} | {suffix}"
            if suffix and self.last_status_message
            else suffix or self.last_status_message
        )
        self.status_label.setStringValue_(displayed)
        self.status_label.setNeedsDisplay_(True)

    @objc.python_method
    def _network_state_changed(self, state):
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "applyNetworkState:", str(state), False
        )

    @objc.IBAction
    def applyNetworkState_(self, state):
        if getattr(self, "lifecycle_retired", False):
            return
        self._apply_network_state(str(state))

    @objc.python_method
    def _apply_network_state(self, state):
        self.network_state = str(state)
        self.set_status(getattr(self, "last_status_message", ""))

    def set_progress(self, current=0.0, total=1.0):
        total = max(float(total), 1.0)
        current = min(max(float(current), 0.0), total)
        self.progress_bar.stopAnimation_(None)
        self.progress_bar.setIndeterminate_(False)
        self.progress_bar.setHidden_(False)
        self.progress_bar.setMaxValue_(total)
        self.progress_bar.setDoubleValue_(current)
        self.progress_bar.setNeedsDisplay_(True)
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host._set_background_progress(
                "advanced",
                self.processing_phase_title or "Processing",
                int(current),
                int(total),
            )
        self.layout_window()

    def reset_progress(self):
        self.progress_bar.stopAnimation_(None)
        self.progress_bar.setIndeterminate_(False)
        self.progress_bar.setDoubleValue_(0.0)
        self.progress_bar.setHidden_(True)
        self.progress_bar.setNeedsDisplay_(True)
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host._clear_background_progress("advanced")
        self.layout_window()

    def setOptionalEnrichmentProgress_(self, payload):
        if getattr(self, "lifecycle_retired", False):
            return
        """Mirror optional background work without forcing the map indicator on."""
        if self.geolocations_running:
            return
        phase, current, total = payload
        self.processing_phase_title = str(phase)
        total = max(1, int(total))
        self.progress_bar.stopAnimation_(None)
        self.progress_bar.setIndeterminate_(False)
        self.progress_bar.setHidden_(False)
        self.progress_bar.setMaxValue_(total)
        self.progress_bar.setDoubleValue_(min(max(0, int(current)), total))
        self.progress_bar.setNeedsDisplay_(True)
        self.layout_window()

    def clearOptionalEnrichmentProgress_(self, _sender):
        if getattr(self, "lifecycle_retired", False):
            return
        if self.geolocations_running:
            return
        self.processing_phase_title = None
        self.progress_bar.setDoubleValue_(0.0)
        self.progress_bar.setHidden_(True)
        self.progress_bar.setNeedsDisplay_(True)
        self.layout_window()

    def setProgressFromWorker_(self, progress_pair):
        if getattr(self, "lifecycle_retired", False):
            return
        current, total = progress_pair
        self.set_progress(current, total)

    def setStatusFromWorker_(self, message):
        if getattr(self, "lifecycle_retired", False):
            return
        text = str(message)
        self.set_status(text)
        if (
            self.geolocations_running
            and self.geolocations_window is not None
            and self.processing_phase_title
        ):
            self.geolocations_window.setTitle_(
                f"{self.processing_phase_title} — {text}"
            )

    def mark_dirty(self, immediate=False):
        if getattr(self, "lifecycle_retired", False):
            return
        self.project_dirty = True
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host.adventureComponentDidChange_("adventure")
        elif self.adventure_autosave_suspended == 0 and self.current_project_file is not None:
            self.schedule_adventure_autosave(immediate=immediate)

    def remember_untimed_prompt_suppressions(self, identities):
        """Keep the manual timestamp-prompt choice inside this Adventure."""
        before = set(self.untimed_prompt_suppressions)
        self.untimed_prompt_suppressions.update(
            str(value) for value in identities if str(value).strip()
        )
        if self.untimed_prompt_suppressions != before:
            self.mark_dirty()

    def forget_untimed_prompt_suppressions(self, identities):
        before = set(self.untimed_prompt_suppressions)
        self.untimed_prompt_suppressions.difference_update(identities)
        if self.untimed_prompt_suppressions != before:
            self.mark_dirty()

    def mark_clean(self):
        self.project_dirty = False
        self.adventure_autosave_error = None
        self.saved_project_payload = self._collect_project_payload()

    def cancel_adventure_autosave(self):
        timer = self.adventure_autosave_timer
        self.adventure_autosave_timer = None
        if timer is not None:
            timer.invalidate()

    def schedule_adventure_autosave(self, immediate=False):
        if self.adventure_autosave_suspended or self.current_project_file is None:
            return
        if immediate:
            self.performAdventureAutosave_(None)
            return
        if self.adventure_autosave_timer is not None:
            return
        interval = max(
            15.0,
            min(
                600.0,
                float(self.parameters.get("adventure.autosave_interval_seconds", 60.0)),
            ),
        )
        self.adventure_autosave_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            interval,
            self,
            "performAdventureAutosave:",
            None,
            True,
        )

    def performAdventureAutosave_(self, _timer):
        if self.project_payload_changed():
            self._write_project_configuration(status_prefix="Auto-saved adventure")

    def flush_adventure_autosave(self):
        self.cancel_adventure_autosave()
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            return host._flush_workspace_autosave(show_errors=True)
        if self.current_project_file is None or not self.project_payload_changed():
            return True
        return self._write_project_configuration(status_prefix="Auto-saved adventure")

    def project_payload_changed(self):
        if self.saved_project_payload is None:
            return True
        return self._collect_project_payload() != self.saved_project_payload

    def _project_adv_path(self):
        if self.current_project_file is not None:
            return Path(self.current_project_file).expanduser().resolve(strict=False)
        if self.current_project_dir is None:
            return None
        base_name = project_filename_base(str(self.title_field.stringValue()).strip() or self.current_project_dir.name)
        return self.current_project_dir / f"{base_name}.adv"

    def _control_file_base_name(self):
        path = self._control_file_path()
        if path is not None:
            stem = path.stem
            return stem[:-7] if stem.endswith("-sorted") else stem
        return project_filename_base(self._current_project_name() or "project")

    def _control_file_path(self):
        if self.current_project_dir is None:
            return None
        value = str(self.control_file_field.stringValue()).strip() if hasattr(self, "control_file_field") else ""
        if value:
            path = Path(value).expanduser()
            if not path.is_absolute():
                path = self.current_project_dir / path
            return path.resolve(strict=False)
        if self.current_control_file is not None:
            return Path(self.current_control_file).resolve(strict=False)
        base = project_filename_base(self._current_project_name() or self.current_project_dir.name)
        return (self.current_project_dir / f"{base}-sorted.lst").resolve(strict=False)

    def _use_track_order(self):
        return str(self.parameters.get("trackmaps.ordering", "track_number")) == "track_number"

    def _tracks_summary_json_path(self):
        """Return the deterministic summary path without processing the GPX file."""
        trackimages_dir = self._track_images_dir()
        output_base = str(self.track_map_base or self._current_project_name()).strip()
        if trackimages_dir is None or not output_base:
            return None
        return (trackimages_dir / f"{output_base}-summary.json").resolve(strict=False)

    def refresh_control_file_display(self, rows=None, control_lines=None):
        if not hasattr(self, "control_file_summary_label"):
            return
        control_file_path = self._control_file_path()
        if control_file_path is None:
            self.control_file_summary_label.setStringValue_("No project directory selected.")
            self.refresh_section_status_indicators()
            return
        if not control_file_path.exists():
            self.control_file_summary_label.setStringValue_("No control file available yet.")
            self.refresh_section_status_indicators()
            return
        if rows is None:
            try:
                control_lines = control_file_path.read_text(encoding="utf-8").splitlines()
            except OSError as exc:
                self.control_file_summary_label.setStringValue_(f"Could not read control file: {exc}")
                self.refresh_section_status_indicators()
                return
            rows = [
                parse_slideshow_control_line(line)
                for line in control_lines
                if line.strip()
            ]
        elif control_lines is None:
            control_lines = [serialize_slideshow_control_row(row) for row in rows]
        summary = self._control_file_summary_text(rows, control_file_path)
        summary += self._control_track_map_sync_suffix(
            control_file_path,
            control_lines=control_lines,
        )
        self.control_ready_cache = any(
            str(row.get("type", "")).upper() in {"IMG", "VID"}
            for row in rows
        )
        self.control_file_summary_label.setStringValue_(summary)
        self.refresh_section_status_indicators()

    def _control_file_summary_text(self, rows, control_file_path=None):
        counts = {"IMG": 0, "VID": 0, "TRK": 0, "BEF": 0, "AFT": 0, "LOC": 0, "DAT": 0}
        overview_present = False
        images_with_places = 0
        for row in rows:
            row_type = str(row.get("type", "")).upper()
            if row_type in counts:
                counts[row_type] += 1
            if row_type == "MAP":
                overview_present = True
            if row_type == "IMG" and not is_missing_place_text(str(row.get("place", ""))):
                images_with_places += 1
        changed_text = ""
        if control_file_path is not None:
            try:
                changed = datetime.fromtimestamp(Path(control_file_path).stat().st_mtime)
                changed_text = f", changed {changed.strftime('%d.%m.%Y %H:%M')}"
            except OSError:
                changed_text = ""
        return (
            f"{counts['IMG']} images, {counts['VID']} videos, "
            f"{images_with_places} images with places, "
            f"{counts['TRK']} track maps, {counts['BEF'] + counts['AFT']} adjacent-day maps, "
            f"{counts['LOC']} media maps, {counts['DAT']} dates, "
            f"overview: {'yes' if overview_present else 'no'}{changed_text}"
        )

    def _current_tracks_summary_path_if_available(self):
        if self._uses_media_only_maps():
            return None
        tracks_summary_path = self._tracks_summary_json_path()
        if tracks_summary_path is None or not tracks_summary_path.exists():
            return None
        return tracks_summary_path

    def _control_track_map_sync_status(
        self,
        control_file_path=None,
        tracks_summary_path=None,
        control_lines=None,
    ):
        control_file_path = control_file_path or self._control_file_path()
        tracks_summary_path = tracks_summary_path or self._current_tracks_summary_path_if_available()
        if self.current_project_dir is None or control_file_path is None:
            return analyze_track_map_reference_updates(
                self.current_project_dir or Path.cwd(),
                (self.current_project_dir or Path.cwd()) / ".missing-control-file.lst",
                tracks_summary_path,
                summary_current=False,
            )
        entries = None
        try:
            if control_lines is not None:
                entries = parse_control_file_entries(control_lines)
        except (ValueError, TypeError):
            entries = None
        status = self.track_maps_status_cache
        summary_current = False
        if status is not None:
            summary_current = bool(
                status.get("summary_exists")
                and not status.get("summary_out_of_date")
                and status.get("overview_exists")
                and not status.get("overview_out_of_date")
                and status.get("track_count") == status.get("track_total")
            )
        return analyze_track_map_reference_updates(
            self.current_project_dir,
            control_file_path,
            tracks_summary_path,
            control_entries=entries,
            summary_current=summary_current,
            sort_date_sections_by_tracks=self._use_track_order(),
        )

    def _control_track_map_sync_suffix(self, control_file_path=None, control_lines=None):
        status = self._control_track_map_sync_status(
            control_file_path=control_file_path,
            control_lines=control_lines,
        )
        if status.warning:
            return " | Track map references may need preparation; media imports are reviewed separately"
        if status.change_count:
            return f" | Control file needs update: {status.change_count} Track Map reference(s)"
        return " | Control file up to date"

    def _selected_gpx_display_value(self):
        return str(self.gpx_field.stringValue()).strip()

    def _gpx_field_basename(self):
        text = str(self.gpx_field.stringValue()).strip()
        if not text:
            return ""
        first = text.split(";")[0].strip()
        return Path(first).name

    def _track_images_dir(self):
        if self.current_project_dir is None:
            return None
        return self.current_project_dir / "trackimages"

    def _current_single_gpx_path(self):
        gpx_paths = self._gpx_paths()
        if len(gpx_paths) != 1:
            return None
        return gpx_paths[0].resolve(strict=False)

    def _current_project_name(self):
        return str(self.title_field.stringValue()).strip()

    def _plot_context_for_gpx(self, gpx_path):
        project_name = self._current_project_name()
        trackimages_dir = self._track_images_dir()
        if not project_name or gpx_path is None or trackimages_dir is None:
            return None
        context = self._plot_context_for_values(
            gpx_path,
            project_name,
            trackimages_dir,
            self._use_track_order(),
            self.track_map_base or project_name,
        )
        self._add_media_maps_to_plot_context(context)
        return context

    def _existing_project_map_paths(self):
        """Return existing generated maps without parsing or processing the GPX."""
        output_dir = self._track_images_dir()
        if output_dir is None or not output_dir.is_dir():
            return []
        paths = []
        seen = set()

        def append_path(path):
            resolved = Path(path).resolve(strict=False)
            if resolved.is_file() and resolved not in seen:
                seen.add(resolved)
                paths.append(resolved)

        def append_pair(filename):
            name = Path(str(filename)).name
            if not name:
                return
            standard = output_dir / name
            append_path(standard)
            if "-timelapse" not in standard.stem:
                append_path(standard.with_name(time_lapse_track_map_name(standard.name)))

        overview_base = str(self.track_map_base or self._current_project_name()).strip()
        if overview_base:
            append_path(output_dir / f"{overview_base}.png")

        control_path = self._control_file_path()
        if control_path is not None and control_path.is_file():
            try:
                for line in control_path.read_text(encoding="utf-8").splitlines():
                    row = parse_slideshow_control_line(line)
                    if str(row.get("type", "")).upper() in {
                        "MAP", "TRK", "BEF", "AFT", "LOC",
                    }:
                        append_pair(row.get("name", ""))
            except (OSError, UnicodeError):
                pass

        summary_path = self._tracks_summary_json_path()
        if summary_path is not None and summary_path.is_file():
            try:
                summary = read_table_data(summary_path)
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                summary = {}
            tracks = summary.get("tracks", []) if isinstance(summary, dict) else []
            if isinstance(tracks, list):
                for track in tracks:
                    if not isinstance(track, dict):
                        continue
                    standard_name = track.get("track_plot_image_filename", "")
                    time_lapse_name = track.get(
                        "track_plot_time_lapse_image_filename", ""
                    )
                    if standard_name:
                        append_pair(standard_name)
                    elif time_lapse_name:
                        append_path(output_dir / Path(str(time_lapse_name)).name)

        if len(paths) <= 1:
            fallback_names = sorted(
                (
                    path.name
                    for path in output_dir.glob("*.png")
                    if re.match(r"\d{4,}_", path.name)
                    or (overview_base and path.name.startswith(f"{overview_base}-media-"))
                ),
                key=str.casefold,
            )
            for name in fallback_names:
                append_path(output_dir / name)
        return paths

    def _add_media_maps_to_plot_context(
        self,
        context,
        *,
        plan=None,
        parameter_values=None,
        control_path=None,
    ):
        """Attach sidecar-planned media maps to the shared map selection context."""
        if not isinstance(context, dict):
            return
        if plan is None:
            plan = self._project_map_plan()
        if plan is None:
            context["media_map_items"] = []
            return
        values = self.parameters if parameter_values is None else parameter_values
        context["project_map_plan"] = plan
        first_number = max((int(track.get("table_number", 0)) for track in context.get("tracks", [])), default=0) + 1
        output_dir = Path(context["output_dir"])
        items = []
        specs = [*plan.media_map_specs, *[{**spec, "map_plan_kind": "stage"}
                 for spec in getattr(plan, "stage_map_specs", ()) if len(spec["all_members"]) > 1 or spec["extent_media"]]]
        for offset, spec in enumerate(specs):
            stale_variants = []
            for layout in ("standard", "time-lapse"):
                output_name = media_map_output_filename(spec["filename"], layout)
                output_path = output_dir / output_name
                metadata = self._plot_metadata_for_image(output_path) if output_path.exists() else None
                if (
                    not output_path.exists()
                    or not self._metadata_parameters_are_current(
                        metadata,
                        self._track_map_parameter_signature(layout, values),
                        layout,
                    )
                    or not isinstance(metadata, dict)
                    or not project_map_spec_is_current(metadata, spec, layout,
                        self._track_map_parameter_signature(layout, values))
                ):
                    stale_variants.append(layout)
            items.append(
                {
                    **spec,
                    "selection_number": first_number + offset,
                    "output_image": str(output_dir / spec["filename"]),
                    "needs_update": bool(stale_variants),
                    "stale_variants": stale_variants,
                    "control_file": str(
                        control_path
                        if control_path is not None
                        else self._control_file_path() or ""
                    ),
                }
            )
        context["media_map_items"] = items

    def _project_map_plan_for_values(
        self,
        project_dir,
        control_path,
        *,
        summary_path,
        use_track_order,
        parameter_values,
        control_file_base,
        infer_gps_from_tracks,
    ):
        """Build a map plan from immutable values, safe for worker threads."""
        if project_dir is None or control_path is None:
            return None
        trackimages_dir = Path(project_dir) / "trackimages"
        options = self._media_map_options_from_values(
            trackimages_dir,
            control_file_base,
            parameter_values,
        )
        options.update(
            {
                "map_layouts": ("standard", "time-lapse"),
                "only_missing_or_stale": True,
                "adventure_render_parameters_by_layout": {
                    "standard": self._track_map_parameter_signature(
                        "standard", parameter_values
                    ),
                    "time-lapse": self._track_map_parameter_signature(
                        "time-lapse", parameter_values
                    ),
                },
            }
        )
        return project_map_plan_from_sidecars(
            project_dir,
            control_path,
            tracks_summary_path=summary_path,
            sort_date_sections_by_tracks=use_track_order,
            media_map_options=options,
            infer_gps_from_tracks=infer_gps_from_tracks,
            place_equivalence_m=parameter_values["locations.reuse_radius_m"],
        )

    def _project_map_plan(self):
        """Build the shared sidecar-based map plan without requiring a control file."""
        project_dir = self._resolve_project_directory(
            allow_create=False,
            update_gpx_field=False,
        )
        control_path = self._control_file_path()
        if project_dir is None or control_path is None:
            return None
        summary_path = None if self._uses_media_only_maps() else self._tracks_summary_json_path()
        if summary_path is not None and not summary_path.is_file():
            summary_path = None
        return self._project_map_plan_for_values(
            project_dir,
            control_path,
            summary_path=summary_path,
            use_track_order=self._use_track_order(),
            parameter_values=dict(self.parameters),
            control_file_base=self._control_file_base_name(),
            infer_gps_from_tracks=summary_path is not None,
        )

    def _plot_context_for_values(
        self,
        gpx_path,
        project_name,
        trackimages_dir,
        use_track_order,
        track_map_base=None,
        track_processing_callback=None,
        parameter_values=None,
    ):
        options = self._plot_common_options(
            project_name,
            trackimages_dir,
            track_map_base or project_name,
            parameter_values=parameter_values,
            use_track_order=use_track_order,
        )
        options.update(
            {
                "plot_tracks": "all",
                "create_output_dir": False,
                "sort_original": use_track_order,
                "sort_date": not use_track_order,
                "track_processing_callback": track_processing_callback,
            }
        )
        return prepare_with_options(str(gpx_path), **options)

    def _regenerate_tracks_summary_json(self, gpx_path, track_processing_callback=None):
        project_name = self._current_project_name()
        trackimages_dir = self._track_images_dir()
        if not project_name or gpx_path is None or trackimages_dir is None:
            return None
        trackimages_dir.mkdir(parents=True, exist_ok=True)
        use_track_order = self._use_track_order()
        result = run_gpx_tracks_table_with_options(
            str(gpx_path),
            print_table_output=False,
            plot_overview=False,
            plot_tracks=None,
            output_dir=str(trackimages_dir),
            output_base=self.track_map_base or project_name,
            nojson=False,
            pdf=False,
            verbose=False,
            sort_original=use_track_order,
            sort_date=not use_track_order,
            remove_prefix=self.parameters["trackmaps.remove_name_prefix"],
            gpx_threshold_distance=self.parameters["gpx.minimum_point_spacing_m"],
            gpx_threshold_accuracy=self.parameters["gpx.maximum_accuracy_m"],
            gpx_horizontal_smoothing_distance=self.parameters["gpx.horizontal_smoothing_distance_m"],
            gpx_elevation_smoothing_distance=self.parameters["gpx.elevation_smoothing_distance_m"],
            gpx_maximum_vertical_accuracy=self.parameters["gpx.maximum_vertical_accuracy_m"],
            gpx_maximum_hdop=self.parameters["gpx.maximum_hdop"],
            gpx_maximum_vdop=self.parameters["gpx.maximum_vdop"],
            gpx_running_speed_window_distance=self.parameters["gpx.running_speed_window_distance_m"],
            gpx_stationary_speed_threshold=self.parameters["gpx.stationary_speed_threshold_kmh"],
            fallback_walking_speed_kmh=self.parameters["gpx.fallback_walking_speed_kmh"],
            adventure_processing_parameters=self._track_summary_parameter_signature(),
            track_processing_callback=track_processing_callback,
        )
        table_json_path = result.get("table_json_path")
        summary_path = Path(table_json_path).resolve(strict=False) if table_json_path else None
        return summary_path, result

    def _track_plot_match_key(self, path_or_name):
        name = filename_comparison_key(Path(str(path_or_name)).name, case_sensitive=False)
        match = re.match(r"^0*(\d+)_(.+)$", name)
        if match:
            return f"{int(match.group(1))}_{match.group(2)}"
        return name

    def _track_plot_exists(self, output_image):
        return self._existing_track_plot_path(output_image) is not None

    def _existing_track_plot_path(self, output_image):
        image_path = Path(output_image).resolve(strict=False)
        if image_path.exists():
            return image_path
        expected_key = self._track_plot_match_key(image_path.name)
        try:
            matches = [
                candidate for candidate in image_path.parent.iterdir()
                if (candidate.is_file()
                    and candidate.suffix.lower() == image_path.suffix.lower()
                    and self._track_plot_match_key(candidate.name) == expected_key)]
            if len(matches) == 1:
                return matches[0].resolve(strict=False)
        except OSError:
            return None
        return None

    def _cleanup_obsolete_track_map_files(self, context):
        """Delete numbered track-map files that no longer belong to current GPX tracks."""
        if getattr(self, "control_table_dirty", False):
            return []  # Unsaved authored references may not exist on disk yet.
        output_dir = Path(context["output_dir"]).resolve(strict=False)
        expected_names = set()
        for track in context.get("tracks", []):
            for key in ("track_plot_image_filename", "track_plot_time_lapse_image_filename"):
                filename = track.get(key)
                if not filename:
                    continue
                expected_names.add(Path(filename).name)
                expected_names.add(Path(filename).with_suffix(".json").name)
        # A renamed map family can still be used by this or another Adventure.
        # Never remove a referenced image or its metadata, even for hidden rows.
        try:
            protected_paths = protected_control_map_paths(output_dir)
        except (OSError, UnicodeError):
            return []  # An unreadable control file cannot prove assets obsolete.
        protected_keys = {filename_comparison_key(path, case_sensitive=False) for path in protected_paths}
        expected = {filename_comparison_key(name, case_sensitive=False) for name in expected_names}
        family = sanitize_filename_component(str(context["output_base"])) if context.get("output_base") else None
        family = filename_comparison_key(family, case_sensitive=False) if family else None
        removed = []
        try:
            candidates = list(output_dir.iterdir())
        except OSError:
            return removed
        for candidate in candidates:
            if not candidate.is_file():
                continue
            if candidate.suffix.lower() not in {".png", ".json"}:
                continue
            if not re.match(r"^\d+_.+", candidate.name):
                continue
            stem = filename_comparison_key(candidate.stem, case_sensitive=False)
            if family and not (stem.endswith(f"_{family}") or stem.endswith(f"_{family}-timelapse")):
                continue
            if filename_comparison_key(candidate.name, case_sensitive=False) in expected:
                continue
            if filename_comparison_key(candidate.resolve(strict=False), case_sensitive=False) in protected_keys:
                continue
            try:
                candidate.unlink()
                removed.append(candidate)
            except OSError:
                pass
        return removed

    def _cleanup_obsolete_media_map_files(self, plan, output_dir):
        """Remove obsolete media maps only from the active Adventure map family."""
        if plan is None or getattr(self, "control_table_dirty", False):
            return []
        output_dir = Path(output_dir).resolve(strict=False)
        try:
            protected_paths = protected_control_map_paths(output_dir)
        except (OSError, UnicodeError):
            return []
        expected = set()
        family_prefixes = set()
        for spec in plan.media_map_specs:
            standard_name = Path(str(spec["filename"])).name
            expected.update(
                {
                    standard_name,
                    Path(standard_name).with_suffix(".json").name,
                    media_map_output_filename(standard_name, "time-lapse"),
                    Path(
                        media_map_output_filename(standard_name, "time-lapse")
                    ).with_suffix(".json").name,
                }
            )
            if "-media-" in standard_name:
                family_prefixes.add(standard_name.split("-media-", 1)[0])
        if not family_prefixes:
            base = re.sub(
                r"[^\w.-]+",
                "_",
                self._control_file_base_name(),
                flags=re.UNICODE,
            ).strip("_")
            if base:
                family_prefixes.add(base)
        expected = {filename_comparison_key(name, case_sensitive=False) for name in expected}
        protected_keys = {filename_comparison_key(path, case_sensitive=False) for path in protected_paths}
        family_prefixes = {filename_comparison_key(name, case_sensitive=False) for name in family_prefixes}
        removed = []
        try:
            candidates = list(output_dir.iterdir())
        except OSError:
            return removed
        for candidate in candidates:
            if not candidate.is_file() or candidate.suffix.lower() not in {".png", ".json"}:
                continue
            name = filename_comparison_key(candidate.name, case_sensitive=False)
            if not any(
                name.startswith(f"{prefix}-media-")
                for prefix in family_prefixes
            ):
                continue
            if name in expected:
                continue
            if filename_comparison_key(candidate.resolve(strict=False), case_sensitive=False) in protected_keys:
                continue
            try:
                candidate.unlink()
                removed.append(candidate)
            except OSError:
                pass
        return removed

    def _track_map_update_numbers(self, gpx_path, context):
        """Return logical map rows where either required variant is missing or stale."""
        update_numbers = set()
        current_fingerprints = self._track_geometry_fingerprints_by_table_number(context)
        expected_overview_parameters = self._track_map_parameter_signature("overview")
        try:
            gpx_mtime = Path(gpx_path).stat().st_mtime
        except OSError:
            gpx_mtime = None

        overview_path = Path(context["overview_path"]).resolve(strict=False)
        if not overview_path.exists():
            update_numbers.add(0)
        else:
            overview_metadata = self._plot_metadata_for_image(overview_path)
            if not self._metadata_parameters_are_current(
                overview_metadata,
                expected_overview_parameters,
                "overview",
            ):
                update_numbers.add(0)
            saved_fingerprints = overview_metadata.get("source_track_geometry_fingerprints") if isinstance(overview_metadata, dict) else None
            if isinstance(saved_fingerprints, list) and current_fingerprints:
                if [str(item) for item in saved_fingerprints] != list(current_fingerprints.values()):
                    update_numbers.add(0)
            elif gpx_mtime is not None:
                try:
                    if overview_path.stat().st_mtime < gpx_mtime:
                        update_numbers.add(0)
                except OSError:
                    update_numbers.add(0)

        output_dir = Path(context["output_dir"])
        for track in context.get("tracks", []):
            try:
                track_number = int(track["table_number"])
            except (TypeError, ValueError):
                continue
            current_fingerprint = current_fingerprints.get(track_number)
            for layout, filename_key in (
                ("standard", "track_plot_image_filename"),
                ("time-lapse", "track_plot_time_lapse_image_filename"),
            ):
                filename = track.get(filename_key)
                existing = self._existing_track_plot_path(output_dir / str(filename or ""))
                if existing is None:
                    update_numbers.add(track_number)
                    break
                plot_metadata = self._plot_metadata_for_image(existing)
                if not self._metadata_parameters_are_current(
                    plot_metadata,
                    self._track_map_parameter_signature(layout),
                    layout,
                ):
                    update_numbers.add(track_number)
                    break
                saved_fingerprint = (
                    plot_metadata.get("track_geometry_fingerprint")
                    if isinstance(plot_metadata, dict)
                    else None
                )
                if saved_fingerprint:
                    if current_fingerprint and str(saved_fingerprint) != current_fingerprint:
                        update_numbers.add(track_number)
                        break
                elif gpx_mtime is not None:
                    try:
                        if Path(existing).stat().st_mtime < gpx_mtime:
                            update_numbers.add(track_number)
                            break
                    except OSError:
                        update_numbers.add(track_number)
                        break
        for item in context.get("media_map_items", []):
            if item.get("needs_update"):
                update_numbers.add(int(item["selection_number"]))
        return sorted(update_numbers)

    def _plot_status_for_gpx(self, gpx_path):
        try:
            context = self._plot_context_for_gpx(gpx_path)
        except (OSError, ValueError, FileNotFoundError, RuntimeError):
            return ""
        if context is None:
            return ""
        status = self._track_maps_status_from_context(gpx_path, context, self._existing_track_plot_path)
        return (
            f" | Maps: Standard {status['standard_count']}/{status['track_total']}, "
            f"Time-Lapse {status['time_lapse_count']}/{status['track_total']} | "
            f"Overview: {'yes' if status['overview_exists'] else 'no'}"
        )

    def _summary_fingerprints_by_track_number(self, table_json_path):
        try:
            payload = read_table_data(table_json_path)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return {}
        tracks = payload.get("tracks") if isinstance(payload, dict) else None
        if not isinstance(tracks, list):
            return {}
        fingerprints = {}
        for item in tracks:
            if not isinstance(item, dict):
                continue
            fingerprint = item.get("track_fingerprint")
            if not fingerprint:
                continue
            try:
                number = int(item.get("nr"))
            except (TypeError, ValueError):
                continue
            fingerprints[number] = str(fingerprint)
        return fingerprints

    def _summary_processing_parameters(self, table_json_path):
        try:
            payload = read_table_data(table_json_path)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return None
        value = payload.get("adventure_processing_parameters") if isinstance(payload, dict) else None
        return value if isinstance(value, dict) else None

    def _track_fingerprints_by_table_number(self, context):
        fingerprints = {}
        for track in context.get("tracks", []):
            try:
                number = int(track.get("table_number"))
            except (TypeError, ValueError):
                continue
            fingerprint = track.get("track_fingerprint")
            if fingerprint:
                fingerprints[number] = str(fingerprint)
        return fingerprints

    def _track_geometry_fingerprints_by_table_number(self, context):
        fingerprints = {}
        for track in context.get("tracks", []):
            try:
                number = int(track.get("table_number"))
            except (TypeError, ValueError):
                continue
            fingerprint = track.get("track_geometry_fingerprint")
            if fingerprint:
                fingerprints[number] = str(fingerprint)
        return fingerprints

    def _plot_metadata_for_image(self, image_path):
        try:
            return read_plot_metadata(Path(image_path).with_suffix(".json"))
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return None

    def _track_maps_status_from_context(
        self,
        gpx_path,
        context,
        existing_plot_path_callback,
        parameter_values=None,
    ):
        values = self.parameters if parameter_values is None else parameter_values
        overview_path = Path(context["overview_path"])
        overview_exists = overview_path.exists()
        current_fingerprints = self._track_fingerprints_by_table_number(context)
        current_geometry_fingerprints = self._track_geometry_fingerprints_by_table_number(
            context
        )
        summary_fingerprints = self._summary_fingerprints_by_track_number(context["table_json_path"])
        summary_has_fingerprints = bool(summary_fingerprints)
        summary_path = Path(context["table_json_path"])
        summary_exists = summary_path.exists()
        summary_parameters = self._summary_processing_parameters(summary_path) if summary_exists else None
        expected_summary_parameters = self._track_summary_parameter_signature(values)
        tracks = context.get("tracks", [])
        track_total = len(tracks)
        standard_count = 0
        time_lapse_count = 0
        standard_stale_count = 0
        time_lapse_stale_count = 0
        complete_track_count = 0
        missing_metadata_count = 0
        endpoint_place_expected_count = 0
        endpoint_place_complete_count = 0
        try:
            gpx_mtime = Path(gpx_path).stat().st_mtime
        except OSError:
            gpx_mtime = None
        summary_out_of_date = bool(
            current_fingerprints
            and summary_has_fingerprints
            and summary_fingerprints != current_fingerprints
        )
        if summary_exists:
            if summary_parameters is not None:
                summary_out_of_date = summary_out_of_date or summary_parameters != expected_summary_parameters
            else:
                summary_out_of_date = True
        if not summary_has_fingerprints and summary_exists and gpx_mtime is not None:
            try:
                summary_out_of_date = summary_out_of_date or summary_path.stat().st_mtime < gpx_mtime
            except OSError:
                summary_out_of_date = True

        output_dir = Path(context["output_dir"])
        for track in tracks:
            try:
                track_number = int(track["table_number"])
            except (TypeError, ValueError):
                continue
            current_fingerprint = current_geometry_fingerprints.get(track_number)
            current_variant_count = 0
            track_variant_metadata = []
            for variant_key, count_key in (
                ("track_plot_image_filename", "standard"),
                ("track_plot_time_lapse_image_filename", "time_lapse"),
            ):
                filename = track.get(variant_key)
                existing = existing_plot_path_callback(output_dir / filename) if filename else None
                if existing is None:
                    continue
                if count_key == "standard":
                    standard_count += 1
                else:
                    time_lapse_count += 1
                plot_metadata = self._plot_metadata_for_image(existing)
                if isinstance(plot_metadata, dict):
                    track_variant_metadata.append(plot_metadata)
                saved_fingerprint = (
                    plot_metadata.get("track_geometry_fingerprint")
                    if isinstance(plot_metadata, dict)
                    else None
                )
                variant_name = "standard" if count_key == "standard" else "time-lapse"
                stale = not self._metadata_parameters_are_current(
                    plot_metadata,
                    self._track_map_parameter_signature(variant_name, values),
                    variant_name,
                )
                if saved_fingerprint:
                    stale = stale or bool(current_fingerprint and str(saved_fingerprint) != current_fingerprint)
                else:
                    missing_metadata_count += 1
                    if gpx_mtime is not None:
                        try:
                            stale = stale or Path(existing).stat().st_mtime < gpx_mtime
                        except OSError:
                            stale = True
                if stale:
                    if count_key == "standard":
                        standard_stale_count += 1
                    else:
                        time_lapse_stale_count += 1
                else:
                    current_variant_count += 1
            if current_variant_count == 2:
                complete_track_count += 1
            expected_endpoints, complete_endpoints = track_endpoint_place_completeness(
                track,
                track_variant_metadata,
                values["locations.reuse_radius_m"],
            )
            endpoint_place_expected_count += expected_endpoints
            endpoint_place_complete_count += complete_endpoints

        overview_out_of_date = False
        if overview_exists:
            overview_metadata = self._plot_metadata_for_image(overview_path)
            overview_out_of_date = not self._metadata_parameters_are_current(
                overview_metadata,
                self._track_map_parameter_signature("overview", values),
                "overview",
            )
            saved_fingerprints = None
            if isinstance(overview_metadata, dict):
                saved_fingerprints = overview_metadata.get(
                    "source_track_geometry_fingerprints"
                )
            if isinstance(saved_fingerprints, list) and current_geometry_fingerprints:
                if [str(item) for item in saved_fingerprints] != list(
                    current_geometry_fingerprints.values()
                ):
                    overview_out_of_date = True
            elif gpx_mtime is not None:
                try:
                    if overview_path.stat().st_mtime < gpx_mtime:
                        overview_out_of_date = True
                except OSError:
                    overview_out_of_date = True

        media_items = context.get("media_map_items", [])
        media_standard_count = 0
        media_time_lapse_count = 0
        media_standard_stale_count = 0
        media_time_lapse_stale_count = 0
        media_stale_count = 0
        media_complete_count = 0
        for item in media_items:
            current_variant_count = 0
            for layout, filename in (
                ("standard", item["filename"]),
                ("time-lapse", time_lapse_track_map_name(item["filename"])),
            ):
                path = output_dir / filename
                if not path.exists():
                    continue
                if layout == "standard":
                    media_standard_count += 1
                else:
                    media_time_lapse_count += 1
                metadata = self._plot_metadata_for_image(path)
                stale = (
                    not self._metadata_parameters_are_current(
                        metadata,
                        self._track_map_parameter_signature(layout, values),
                        layout,
                    )
                    or not isinstance(metadata, dict)
                    or not project_map_spec_is_current(metadata, item, layout,
                        self._track_map_parameter_signature(layout, values))
                )
                if stale:
                    media_stale_count += 1
                    if layout == "standard":
                        media_standard_stale_count += 1
                    else:
                        media_time_lapse_stale_count += 1
                else:
                    current_variant_count += 1
            if current_variant_count == 2:
                media_complete_count += 1

        return {
            "overview_exists": overview_exists,
            "overview_out_of_date": overview_out_of_date,
            "track_total": track_total,
            "track_count": complete_track_count,
            "standard_count": standard_count,
            "time_lapse_count": time_lapse_count,
            "standard_stale_count": standard_stale_count,
            "time_lapse_stale_count": time_lapse_stale_count,
            "stale_track_count": standard_stale_count + time_lapse_stale_count,
            "missing_metadata_count": missing_metadata_count,
            "endpoint_place_expected_count": endpoint_place_expected_count,
            "endpoint_place_complete_count": endpoint_place_complete_count,
            "endpoint_place_missing_count": max(
                0,
                endpoint_place_expected_count - endpoint_place_complete_count,
            ),
            "media_map_total": len(media_items),
            "media_map_count": media_complete_count,
            "media_standard_count": media_standard_count,
            "media_time_lapse_count": media_time_lapse_count,
            "media_standard_stale_count": media_standard_stale_count,
            "media_time_lapse_stale_count": media_time_lapse_stale_count,
            "media_stale_count": media_stale_count,
            "summary_exists": summary_exists,
            "summary_out_of_date": summary_out_of_date,
            "out_of_date": bool(
                complete_track_count < track_total
                or not summary_exists
                or overview_out_of_date
                or summary_out_of_date
                or media_complete_count < len(media_items)
            ),
        }

    def _track_maps_status(self):
        route_source = str(self.parameters.get("trackmaps.route_source", "automatic"))
        if route_source == "media":
            return self._media_only_track_maps_status()
        gpx_path = self._current_single_gpx_path()
        if gpx_path is None or not gpx_path.is_file():
            return self._media_only_track_maps_status() if route_source == "automatic" else None
        try:
            context = self._plot_context_for_gpx(gpx_path)
        except (OSError, ValueError, FileNotFoundError, RuntimeError):
            return None
        if context is None:
            return None
        return self._track_maps_status_from_context(gpx_path, context, self._existing_track_plot_path)

    def _media_only_track_maps_status(self):
        """Return Map Generation readiness for sidecar-planned media stages."""
        trackimages_dir = self._track_images_dir()
        plan = self._project_map_plan()
        if plan is None or trackimages_dir is None:
            return None
        return self._media_only_track_maps_status_from_plan(
            plan,
            trackimages_dir,
        )

    def _media_only_track_maps_status_from_plan(
        self,
        plan,
        trackimages_dir,
        parameter_values=None,
    ):
        """Calculate media-stage map status from one shared project map plan."""
        values = self.parameters if parameter_values is None else parameter_values
        specs = list(plan.media_map_specs)
        overview_path = trackimages_dir / str(plan.overview_name or "")
        standard_count = 0
        time_lapse_count = 0
        standard_stale_count = 0
        time_lapse_stale_count = 0
        stale_count = 0
        for spec in specs:
            standard_path = trackimages_dir / spec["filename"]
            time_lapse_path = trackimages_dir / media_map_output_filename(spec["filename"], "time-lapse")
            standard_count += int(standard_path.is_file())
            time_lapse_count += int(time_lapse_path.is_file())
            variants_current = True
            for variant, path in (("standard", standard_path), ("time-lapse", time_lapse_path)):
                metadata = self._plot_metadata_for_image(path) if path.is_file() else None
                if (
                    not path.is_file()
                    or not isinstance(metadata, dict)
                    or not media_map_metadata_matches_coordinates(
                        metadata,
                        spec["date"],
                        spec["coordinates"],
                    )
                    or not self._metadata_parameters_are_current(
                        metadata,
                        self._track_map_parameter_signature(variant, values),
                        variant,
                    )
                ):
                    variants_current = False
                    if variant == "standard":
                        standard_stale_count += 1
                    else:
                        time_lapse_stale_count += 1
            if not variants_current:
                stale_count += 1
        total = len(specs)
        overview_exists = bool(overview_path and overview_path.is_file())
        overview_metadata = self._plot_metadata_for_image(overview_path) if overview_exists else None
        overview_points = list(plan.overview_points)
        overview_fingerprint = media_overview_fingerprint(
            [(point["lat"], point["lon"]) for point in overview_points]
        )
        overview_out_of_date = overview_exists and (
            not self._metadata_parameters_are_current(
                overview_metadata,
                self._track_map_parameter_signature("overview", values),
                "overview",
            )
            or not isinstance(overview_metadata, dict)
            or str(overview_metadata.get("media_fingerprint", "")) != overview_fingerprint
        )
        return {
            "media_only": True,
            "overview_exists": overview_exists,
            "overview_out_of_date": overview_out_of_date,
            "summary_exists": False,
            "summary_out_of_date": False,
            "track_total": 0,
            "track_count": 0,
            "standard_count": 0,
            "time_lapse_count": 0,
            "stale_track_count": 0,
            "endpoint_place_expected_count": 0,
            "endpoint_place_complete_count": 0,
            "endpoint_place_missing_count": 0,
            "media_map_total": total,
            "media_standard_count": standard_count,
            "media_time_lapse_count": time_lapse_count,
            "media_standard_stale_count": standard_stale_count,
            "media_time_lapse_stale_count": time_lapse_stale_count,
            "media_stale_count": stale_count,
            "out_of_date": (
                not overview_exists
                or overview_out_of_date
                or total == 0
                or standard_count < total
                or time_lapse_count < total
                or stale_count > 0
            ),
        }

    def _format_track_maps_summary_from_status(self, status):
        if status is None:
            return "No GPX file selected."
        overview_text = "yes" if status["overview_exists"] else "no"
        stale_count = int(status.get("stale_track_count") or 0)
        freshness_parts = []
        if stale_count:
            freshness_parts.append(f"{stale_count} map variant{'s' if stale_count != 1 else ''} not up-to-date")
        if status.get("overview_out_of_date"):
            freshness_parts.append("overview not up-to-date")
        if not status.get("media_only") and not status.get("summary_exists"):
            freshness_parts.append("track summary missing")
        elif not status.get("media_only") and status.get("summary_out_of_date"):
            freshness_parts.append("track summary not up-to-date")
        if status.get("media_stale_count"):
            freshness_parts.append(f"{status['media_stale_count']} stage/media map variant(s) not up-to-date")
        missing_endpoints = int(status.get("endpoint_place_missing_count") or 0)
        if missing_endpoints:
            freshness_parts.append(
                f"{missing_endpoints} track endpoint place name"
                f"{'s' if missing_endpoints != 1 else ''} missing; "
                "run Update Metadata"
            )
        freshness_text = f" | {', '.join(freshness_parts)}" if freshness_parts else ""
        if status.get("media_only"):
            return (
                f"Media stages Standard: {status.get('media_standard_count', 0)}/{status.get('media_map_total', 0)} | "
                f"Time-Lapse: {status.get('media_time_lapse_count', 0)}/{status.get('media_map_total', 0)} | "
                f"overview: {overview_text}{freshness_text}"
            )
        return (
            f"Standard: {status.get('standard_count', 0)}/{status['track_total']} | "
            f"Time-Lapse: {status.get('time_lapse_count', 0)}/{status['track_total']} | "
            f"Stage/media maps Standard: {status.get('media_standard_count', 0)}/{status.get('media_map_total', 0)} | "
            f"Time-Lapse: {status.get('media_time_lapse_count', 0)}/{status.get('media_map_total', 0)} | "
            f"overview: {overview_text}{freshness_text}"
        )

    def refresh_track_maps_summary(self):
        if not hasattr(self, "track_maps_summary_label"):
            return
        status = self._track_maps_status()
        self.track_maps_status_cache = status
        self.track_endpoint_place_missing_cache = int(
            status.get("endpoint_place_missing_count", 0)
            if isinstance(status, dict)
            else 0
        )
        self.track_maps_summary_label.setStringValue_(self._format_track_maps_summary_from_status(status))
        self.media_metadata_button.setTitle_(
            "Update Metadata *"
            if self.track_endpoint_place_missing_cache
            else "Update Metadata"
        )
        self.refresh_media_summary()
        self.refresh_section_status_indicators()

    @staticmethod
    def _format_gpx_summary_from_tracks(gpx_path, tracks):
        if not tracks:
            return f"Tracks: 0 | Name: {gpx_path.name} | Date range: N/A"
        start_candidates = [track.get("start_time") or track.get("time") for track in tracks if (track.get("start_time") or track.get("time")) is not None]
        end_candidates = [track.get("end_time") or track.get("time") for track in tracks if (track.get("end_time") or track.get("time")) is not None]
        start_text = local_datetime_text(min(start_candidates)) if start_candidates else "N/A"
        end_text = local_datetime_text(max(end_candidates)) if end_candidates else "N/A"
        return f"Tracks: {len(tracks)} | Name: {gpx_path.name} | Date range: {start_text} - {end_text}"

    def _format_gpx_summary(self, gpx_path):
        tracks = parse_gpx_file(
            str(gpx_path),
            self.parameters["trackmaps.remove_name_prefix"],
            self.parameters["gpx.minimum_point_spacing_m"],
            self.parameters["gpx.maximum_accuracy_m"],
            False,
            self.parameters["gpx.horizontal_smoothing_distance_m"],
            self.parameters["gpx.elevation_smoothing_distance_m"],
            self.parameters["gpx.maximum_vertical_accuracy_m"],
            self.parameters["gpx.maximum_hdop"],
            self.parameters["gpx.maximum_vdop"],
            None,
            self.parameters["gpx.running_speed_window_distance_m"],
            self.parameters["gpx.stationary_speed_threshold_kmh"],
        )
        return self._format_gpx_summary_from_tracks(gpx_path, tracks)

    @staticmethod
    def _format_gpx_summary_from_compact(gpx_path, payload):
        """Format the status label from an already generated compact summary."""
        rows = payload.get("tracks", []) if isinstance(payload, dict) else []
        if not isinstance(rows, list) or not rows:
            return f"Tracks: 0 | Name: {gpx_path.name} | Date range: N/A"
        dates = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            for key in ("start_time", "end_time"):
                text = str(row.get(key) or "").strip()
                for date_format in ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M"):
                    try:
                        dates.append(datetime.strptime(text, date_format))
                        break
                    except ValueError:
                        continue
        range_text = (
            f"{local_datetime_text(min(dates))} - {local_datetime_text(max(dates))}"
            if dates else "N/A"
        )
        return f"Tracks: {len(rows)} | Name: {gpx_path.name} | Date range: {range_text}"

    def derivedTrackUpdateFinished_(self, result):
        """Install status from one background derived-data refresh."""
        if getattr(self, "lifecycle_retired", False):
            return
        if not isinstance(result, dict):
            return
        error = result.get("error")
        if error:
            show_alert("Could not update derived GPX data.", str(error))
            self.set_status("Derived GPX data update failed.")
            return
        gpx_path = Path(result["gpx_path"])
        current = self._current_single_gpx_path()
        if current is not None and current.resolve(strict=False) == gpx_path.resolve(strict=False):
            self.gpx_summary_label.setStringValue_(str(result["summary_text"]))
        status = result.get("map_status")
        if isinstance(status, dict):
            self.track_maps_status_cache = status
            self.track_maps_summary_label.setStringValue_(
                self._format_track_maps_summary_from_status(status)
            )
        relink = result.get("asset_relink")
        relink_count = 0
        relink_skipped_count = 0
        if isinstance(relink, dict):
            relink_count = int(relink.get("count", 0) or 0)
            relink_skipped_count = len(relink.get("skipped", []) or [])
            updated_control_files = set(relink.get("control_files", []) or [])
            if (
                updated_control_files
                and self.control_table_path is not None
                and self.control_table_path.name in updated_control_files
                and not self.control_table_dirty
            ):
                try:
                    lines = self.control_table_path.read_text(encoding="utf-8").splitlines()
                    self.control_table_rows = [
                        parse_slideshow_control_line(line)
                        for line in lines
                        if line.strip()
                    ]
                    self.control_table_file_signature = control_file_signature(
                        self.control_table_path
                    )
                    self._reload_control_table()
                except OSError:
                    pass
            self.refresh_control_file_display()
        self.reset_progress()
        self.refresh_section_status_indicators()
        if isinstance(relink, dict) and relink.get("deferred"):
            suffix = " Map relinking was deferred until control-file edits are saved."
        elif relink_count:
            suffix = f" Relinked {relink_count} existing map image(s) without rendering."
            if relink_skipped_count:
                suffix += f" {relink_skipped_count} map asset(s) still need attention."
        elif relink_skipped_count:
            suffix = f" {relink_skipped_count} map asset(s) could not be relinked."
        else:
            suffix = " No map images were changed."
        self.set_status(
            f"Updated derived track data for {result['track_count']} tracks.{suffix}"
        )

    def update_gpx_summary(self, gpx_path):
        self.gpx_summary_label.setStringValue_(self._format_gpx_summary(gpx_path))
        self.refresh_track_maps_summary()
        self.refresh_section_status_indicators()

    def clear_gpx_summary(self):
        self.gpx_summary_label.setStringValue_(default_gpx_summary_text())
        if hasattr(self, "track_maps_summary_label"):
            if self._uses_media_only_maps():
                self.refresh_track_maps_summary()
                return
            self.track_maps_summary_label.setStringValue_("No GPX file selected.")
        self.refresh_section_status_indicators()

    def media_counts(self):
        project_dir = self.current_project_dir
        if project_dir is None:
            return 0, 0
        if not project_dir.exists() or not project_dir.is_dir():
            return 0, 0
        photo_count = 0
        video_count = 0
        video_extensions = MEDIA_EXTENSIONS - IMAGE_EXTENSIONS
        for path in discover_project_media(project_dir, MEDIA_EXTENSIONS):
            suffix = path.suffix.lower()
            if suffix in IMAGE_EXTENSIONS:
                photo_count += 1
            elif suffix in video_extensions:
                video_count += 1
        return photo_count, video_count

    def refresh_media_summary(self):
        project_dir = self.current_project_dir
        if project_dir is None:
            self.media_summary_label.setStringValue_("No project directory selected.")
            self.refresh_section_status_indicators()
            return
        photo_count, video_count = self.media_counts()
        self.media_counts_cache = (photo_count, video_count)
        photo_text = "photo" if photo_count == 1 else "photos"
        video_text = "video clip" if video_count == 1 else "video clips"
        summary = f"{photo_count} {photo_text}, {video_count} {video_text}"
        missing_endpoints = int(self.track_endpoint_place_missing_cache or 0)
        if missing_endpoints:
            summary += (
                f" | {missing_endpoints} track endpoint place name"
                f"{'s' if missing_endpoints != 1 else ''} missing; "
                "run Update Metadata"
            )
        self.media_summary_label.setStringValue_(summary)
        self.refresh_section_status_indicators()

    def _has_existing_gpx_file(self):
        return any(path.exists() and path.is_file() and path.suffix.lower() == ".gpx" for path in self._gpx_paths())

    def _control_file_has_media(self):
        control_file_path = self._control_file_path()
        if control_file_path is None or not control_file_path.exists():
            return False
        try:
            rows = [
                parse_slideshow_control_line(line)
                for line in control_file_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        except OSError:
            return False
        return any(str(row.get("type", "")).upper() in {"IMG", "VID"} for row in rows)

    def _workflow_readiness(self):
        project_ready = bool(
            self.current_project_dir is not None
            and self.current_project_dir.exists()
            and self.current_project_dir.is_dir()
        )
        adventure_ready = bool(
            project_ready
            and self.current_project_file is not None
            and Path(self.current_project_file).exists()
            and str(self.title_field.stringValue()).strip()
        )
        gpx_ready = self.gpx_ready_cache if self.gpx_ready_cache is not None else self._has_existing_gpx_file()
        if self.media_counts_cache is None:
            self.media_counts_cache = self.media_counts()
        photo_count, video_count = self.media_counts_cache
        control_ready = self.control_ready_cache if self.control_ready_cache is not None else self._control_file_has_media()
        track_maps_status = self.track_maps_status_cache
        if track_maps_status and track_maps_status.get("media_only"):
            media_total = int(track_maps_status.get("media_map_total", 0))
            track_maps_ready = bool(
                track_maps_status.get("overview_exists")
                and media_total > 0
                and int(track_maps_status.get("media_standard_count", 0)) == media_total
                and int(track_maps_status.get("media_time_lapse_count", 0)) == media_total
                and not track_maps_status.get("overview_out_of_date")
                and not track_maps_status.get("media_stale_count")
            )
        else:
            track_total = int(track_maps_status.get("track_total", 0)) if track_maps_status else 0
            media_total = int(track_maps_status.get("media_map_total", 0)) if track_maps_status else 0
            track_maps_ready = bool(
                track_maps_status
                and track_maps_status["overview_exists"]
                and track_maps_status.get("summary_exists")
                and track_total > 0
                and int(track_maps_status.get("standard_count", 0)) == track_total
                and int(track_maps_status.get("time_lapse_count", 0)) == track_total
                and int(track_maps_status.get("media_standard_count", 0)) == media_total
                and int(track_maps_status.get("media_time_lapse_count", 0)) == media_total
                and not track_maps_status.get("overview_out_of_date")
                and not track_maps_status.get("summary_out_of_date")
                and not track_maps_status.get("stale_track_count")
                and not track_maps_status.get("media_stale_count")
            )
        route_source = str(self.parameters.get("trackmaps.route_source", "automatic"))
        source_confirmed = bool(self.workflow_assistant_state.get("journey_source_confirmed", False))
        gpx_ready = source_confirmed and (
            route_source == "media"
            or (route_source in {"automatic", "gpx"} and bool(gpx_ready))
        )
        media_ready = bool(self.workflow_assistant_state.get("media_confirmed", False)) and (
            photo_count + video_count
        ) > 0
        return {
            "project": project_ready,
            "adventure": adventure_ready,
            "gpx": bool(gpx_ready),
            "track_maps": track_maps_ready,
            "media": media_ready,
            "metadata": bool(
                self.workflow_assistant_state.get("metadata_prepared", False)
                and not int(self.track_endpoint_place_missing_cache or 0)
            ),
            "control": bool(control_ready),
        }

    def refresh_section_status_indicators(self):
        if not hasattr(self, "adventure_status_checkbox"):
            return
        readiness = self._workflow_readiness()
        project_ready = readiness["project"]
        gpx_ready = readiness["gpx"]
        media_ready = readiness["media"]
        control_ready = readiness["control"]
        track_maps_ready = readiness["track_maps"]
        media_route = self._uses_media_only_maps()
        self._set_section_status_checkbox(
            self.adventure_status_checkbox,
            project_ready,
            "Adventure complete: project directory exists." if project_ready else "Adventure incomplete: create or select a project directory.",
        )
        self._set_section_status_checkbox(
            self.gpx_status_checkbox,
            gpx_ready,
            (
                "GPX optional: this Adventure builds stages from media locations."
                if media_route
                else ("GPX complete: at least one GPX track file exists." if gpx_ready else "GPX incomplete: select or create a GPX file.")
            ),
        )
        if hasattr(self, "track_maps_status_checkbox"):
            self._set_section_status_checkbox(
                self.track_maps_status_checkbox,
                track_maps_ready,
                (
            "Map Generation complete: overview and all map variants are up-to-date."
                    if track_maps_ready
                    else "Map Generation incomplete or not up-to-date: generate or update the required maps."
                ),
            )
        self._set_section_status_checkbox(
            self.media_status_checkbox,
            media_ready,
            "Photos complete: at least one photo or video is available." if media_ready else "Photos incomplete: import at least one photo or video.",
        )
        self._set_section_status_checkbox(
            self.control_file_status_checkbox,
            control_ready,
            "Control file complete: file exists and contains at least one photo or video." if control_ready else "Control file incomplete: create a slide-show control file with at least one photo or video.",
        )
        self.refresh_workflow_assistant(readiness)

    def _assistant_operation_active(self):
        return bool(
            self.project_status_pending
            or self.geolocations_running
            or (self.plot_creation_thread is not None and self.plot_creation_thread.is_alive())
        )

    def _assistant_stage_details(self, stage):
        details = {
            "project": (
                self.project_dir_field,
                "Choose the folder that will hold this Adventure and all files created for it.",
            ),
            "adventure": (
                self.title_field,
                "Enter an Adventure name and press Return or leave the field to create the Adventure.",
            ),
            "gpx": (
                self.gpx_field,
                "Confirm the journey source. If you have a GPS track of your adventure, provide a GPX file here; otherwise the slide show will use the GPS information from your photos. If you select multiple GPX files, they will automatically be joined into one file for your entire adventure. Individual tracks can be rearranged, split, joined, inspected, plotted, and edited in the GPX Editor.",
            ),
            "media": (
                self.media_import_button,
                "Confirm the photos and videos already in this folder, or import more. Existing files are not copied again.",
            ),
            "metadata": (
                self.media_metadata_button,
                "Prepare missing, invalid, legacy, or changed media metadata and complete missing track start/destination place names. The visible Add place names option will be used automatically.",
            ),
            "track_maps": (
                self.gpx_make_plots_button,
                "Generate the missing or outdated overview and both Standard and Time-Lapse maps. This normally runs automatically after metadata preparation.",
            ),
            "control": (
                self.control_file_create_button,
                "Create the slide-show control file. Afterwards, use Edit to change the order of photos and videos.",
            ),
            "slideshow": (
                self.slideshow_start_button,
                "Start the slide show for the first time. You can later continue from its last saved position.",
            ),
        }
        return details.get(stage, (None, ""))

    def _set_adventure_name_editing(self, enabled):
        """Protect a committed Adventure name from accidental typing."""
        committed = self.current_project_file is not None
        self.adventure_name_editing_enabled = bool(enabled or not committed)
        self.title_field.setEditable_(self.adventure_name_editing_enabled)
        self.title_field.setSelectable_(True)
        self.adventure_name_edit_button.setEnabled_(
            bool(committed and not self.adventure_name_editing_enabled)
        )
        self.adventure_name_edit_button.setTitle_(
            "Editing"
            if committed and self.adventure_name_editing_enabled
            else "Edit"
        )

    @objc.IBAction
    def editAdventureName_(self, _sender):
        """Unlock the Adventure name for one deliberate edit."""
        self._set_adventure_name_editing(True)
        self.window.makeFirstResponder_(self.title_field)
        self.title_field.selectText_(None)
        self.set_status(
            "Adventure name unlocked. Enter a new name and press Return to rename or copy it."
        )

    def _assistant_detected_gpx_paths(self):
        if self.current_project_dir is None or not self.current_project_dir.is_dir():
            return []
        return sorted(self.current_project_dir.glob("*.gpx"), key=lambda path: path.name.casefold())

    def _assistant_stage_content(self, stage, message):
        if stage == "gpx":
            detected_paths = self._assistant_detected_gpx_paths()
            route_source = str(self.parameters.get("trackmaps.route_source", "automatic"))
            if route_source == "media":
                selected_choice = "no_gpx"
            elif len(detected_paths) == 1:
                selected_choice = "use_detected_gpx"
            elif len(detected_paths) > 1:
                selected_choice = "join_detected_gpx"
            else:
                selected_choice = "choose_other_gpx"
            return {
                "message": message,
                "choices": detected_gpx_choices(detected_paths),
                "selected_choice": selected_choice,
                "actions": (("apply_gpx_choice", "Continue"),),
            }
        if stage == "media":
            photo_count, video_count = self.media_counts_cache or self.media_counts()
            if photo_count + video_count:
                return {
                    "message": f"{photo_count} photo(s) and {video_count} video(s) are already in this folder. Use all of them for this Adventure?",
                    "choices": (
                        ("use_existing_media", "use existing media"),
                        ("use_existing_and_import_more", "use existing media and import more"),
                        ("media_not_yet", "not yet"),
                    ),
                    "selected_choice": "use_existing_media",
                    "actions": (("apply_media_choice", "Continue"),),
                }
            return {
                "message": message,
                "actions": (("import_media", "Import media"),),
            }
        if stage == "metadata":
            return {
                "message": message,
                "actions": (("prepare_metadata", "Continue"),),
            }
        if stage == "track_maps":
            return {
                "message": message,
                "actions": (("update_track_maps", "Generate and Update Maps"),),
            }
        if stage == "control":
            return {
                "message": message,
                "actions": (("create_control_assets", "Continue"),),
            }
        if stage == "slideshow":
            return {
                "message": message,
                "actions": (
                    ("start_slideshow", "Start Slide Show"),
                    ("slideshow_later", "Later"),
                ),
            }
        return {"message": message}

    def refresh_workflow_assistant(self, readiness=None):
        if not hasattr(self, "workflow_assistant_bubble"):
            return
        enabled = bool(self.workflow_assistant_state.get("enabled", True))
        self.assistant_checkbox.setState_(NSControlStateValueOn if enabled else NSControlStateValueOff)
        if not enabled or self._assistant_operation_active():
            self.workflow_assistant_stage = None
            self.workflow_assistant_bubble.setHidden_(True)
            return
        readiness = readiness or self._workflow_readiness()
        stage = next_assistant_stage(readiness, self.workflow_assistant_state)
        self.workflow_assistant_stage = stage
        if stage is None:
            self.workflow_assistant_bubble.setHidden_(True)
            return
        target, message = self._assistant_stage_details(stage)
        if target is None:
            self.workflow_assistant_bubble.setHidden_(True)
            return
        content = self._assistant_stage_content(stage, message)
        stage_changed = stage != self.workflow_assistant_bubble.position_stage
        if stage_changed:
            target.scrollRectToVisible_(target.bounds())
        container = (0.0, 0.0, self.root_view.bounds().size.width, self.root_view.bounds().size.height)
        converted_target = self.root_view.convertRect_fromView_(target.bounds(), target)
        target_rect = (
            converted_target.origin.x,
            converted_target.origin.y,
            converted_target.size.width,
            converted_target.size.height,
        )
        size = assistant_bubble_size(content)
        self.workflow_assistant_bubble.setAssistantStage_(stage)
        self.workflow_assistant_bubble.setTargetRect_(target_rect)
        if self.workflow_assistant_bubble.hasUserPosition():
            geometry = relocated_bubble_geometry(
                container,
                target_rect,
                size,
                self.workflow_assistant_bubble.user_origin,
            )
        else:
            geometry = bubble_geometry(container, target_rect, size=size)
        self.workflow_assistant_bubble.setContent_geometry_(content, geometry)
        self.workflow_assistant_bubble.setHidden_(False)
        if stage_changed and assistant_stage_uses_text_input(stage):
            self.performSelector_withObject_afterDelay_(
                "focusWorkflowAssistantTarget:",
                stage,
                0.0,
            )

    def focusWorkflowAssistantTarget_(self, stage):
        stage = str(stage or "")
        if stage != self.workflow_assistant_stage or not assistant_stage_uses_text_input(stage):
            return
        target, _message = self._assistant_stage_details(stage)
        if target is not None and not self.workflow_assistant_bubble.isHidden():
            if stage == "adventure":
                self._set_adventure_name_editing(True)
            self.window.makeFirstResponder_(target)

    @objc.IBAction
    def workflowAssistantAction_(self, sender):
        tag = int(sender.tag())
        action = self.workflow_assistant_bubble.action_ids[tag] if tag < len(self.workflow_assistant_bubble.action_ids) else ""
        if action in {"apply_gpx_choice", "apply_media_choice"}:
            action = self.workflow_assistant_bubble.selectedActionId()
        self._perform_workflow_assistant_action(action)

    def _perform_workflow_assistant_action(self, action):
        if action == "use_detected_gpx":
            detected_paths = self._assistant_detected_gpx_paths()
            if len(detected_paths) != 1:
                self.set_status("The detected GPX files changed; choose the journey source again.")
            else:
                self._accept_existing_project_gpx(detected_paths[0])
        elif action == "join_detected_gpx":
            detected_paths = self._assistant_detected_gpx_paths()
            if len(detected_paths) < 2:
                self.set_status("The detected GPX files changed; choose the journey source again.")
            else:
                default_path = self._default_gpx_path()
                if default_path is not None:
                    self._set_gpx_field_value(default_path.name, manual=True)
                    self._open_gpx_editor(
                        input_paths=detected_paths,
                        output_path=default_path.resolve(strict=False),
                    )
        elif action == "choose_other_gpx":
            self.selectGPXFile_(None)
        elif action == "no_gpx":
            self._set_no_gpx_mode(True)
        elif action == "use_existing_media":
            self.workflow_assistant_state["media_confirmed"] = True
            self.mark_dirty(immediate=True)
            self._start_automatic_media_metadata()
        elif action == "use_existing_and_import_more":
            self.workflow_assistant_state["media_confirmed"] = True
            self.mark_dirty(immediate=True)
            self._begin_media_import(prepare_existing_on_cancel=True)
        elif action == "import_media":
            self._begin_media_import(prepare_existing_on_cancel=False)
        elif action == "media_not_yet":
            self.set_status("Existing media was not accepted yet; the assistant will ask again later.")
        elif action == "prepare_metadata":
            self.discovered_media_generate_maps = True
            self._start_assistant_metadata_preparation(
                bool(self.parameters.get("locations.add_place_names", True))
            )
        elif action == "create_control_assets":
            self._start_assistant_control_assets_creation()
        elif action == "update_track_maps":
            self.makePlots_(None)
        elif action in {"start_slideshow", "start_timelapse", "start_standard"}:
            self.startSelectedSlideShow_(None)
        elif action == "slideshow_later":
            self.workflow_assistant_state["slideshow_started"] = True
            self.mark_dirty(immediate=True)
        self.refresh_section_status_indicators()

    def layout_workflow_assistant(self):
        if hasattr(self, "workflow_assistant_bubble") and not self.workflow_assistant_bubble.isHidden():
            self.refresh_workflow_assistant()

    @objc.IBAction
    def toggleWorkflowAssistant_(self, sender):
        self.workflow_assistant_state["enabled"] = int(sender.state()) == NSControlStateValueOn
        self.mark_dirty(immediate=True)
        self.refresh_workflow_assistant()

    @objc.IBAction
    def disableWorkflowAssistant_(self, _sender):
        self.workflow_assistant_state["enabled"] = False
        self.assistant_checkbox.setState_(NSControlStateValueOff)
        self.mark_dirty(immediate=True)
        self.refresh_workflow_assistant()

    def _collect_project_payload(self):
        payload = {
            "adventure_format_version": ADVENTURE_FORMAT_VERSION,
            "project_name": str(self.title_field.stringValue()).strip(),
            "project_directory": str(self.current_project_dir) if self.current_project_dir else "",
            "description": self._description_string(),
            "title_image": self._stored_optional_project_path(self.title_image),
            "gpx_file": self._gpx_field_basename(),
            "gpx_identity": self.gpx_identity,
            "control_file": self._control_file_path().name if self._control_file_path() is not None else "",
            "track_map_base": self.track_map_base or project_filename_base(self._current_project_name()),
            "last_picture_import_directory": str(self.last_picture_import_directory) if self.last_picture_import_directory else "",
            "parameters": parameter_payload(self.parameters),
            "weather_consent": self.weather_consent,
            "untimed_prompt_suppressed_track_identities": sorted(
                self.untimed_prompt_suppressions
            ),
            "slideshow_resume_history": list(self.slideshow_resume_history),
            "media_identity_source_project": (
                str(self.media_identity_source_project)
                if self.media_identity_source_project is not None
                else ""
            ),
            "music_source": self._stored_optional_project_path(self.music_source),
            "music_playlist": self._stored_optional_project_path(self.music_playlist),
            "narration_playlist": self._stored_optional_project_path(self.narration_playlist),
            "ui": {"audio_section_expanded": bool(self.audio_section_expanded)},
            "workflow_assistant": dict(self.workflow_assistant_state),
        }
        host = getattr(self, "adventure_map_host", None)
        export_options = ((getattr(host, "adventure_payload", None) or {}).get("export_options") if host is not None
                          else getattr(self, "adventure_export_options", None))
        if export_options:
            payload["export_options"] = dict(export_options)
        if self.gpx_identity is None:
            payload.pop("gpx_identity", None)
        return payload

    def _stored_optional_project_path(self, value):
        """Store project-contained optional paths relatively and external paths absolutely."""
        if value is None:
            return ""
        path = Path(value).expanduser().resolve(strict=False)
        if self.current_project_dir is not None:
            project_dir = self.current_project_dir.resolve(strict=False)
            try:
                return str(path.relative_to(project_dir))
            except ValueError:
                pass
        return str(path)

    def _resolve_optional_project_path(self, value):
        text = str(value or "").strip()
        if not text:
            return None
        path = Path(text).expanduser()
        if not path.is_absolute() and self.current_project_dir is not None:
            path = self.current_project_dir / path
        return path.resolve(strict=False)

    def _ensure_project_audio_directory(self, show_errors=True):
        """Create and select the fixed audio directory for the active project."""
        if self.current_project_dir is None:
            return None
        try:
            audio_dir = ensure_project_audio_directory(self.current_project_dir)
        except OSError as exc:
            if show_errors:
                show_alert("Could not create the project audio folder.", str(exc))
            return None
        self.music_source = audio_dir
        return audio_dir

    def _ensure_project_narration_directory(self, show_errors=True):
        if self.current_project_dir is None:
            return None
        try:
            narration_dir = ensure_project_narration_directory(self.current_project_dir)
        except OSError as exc:
            if show_errors:
                show_alert("Could not create the project narration folder.", str(exc))
            return None
        self.narration_source = narration_dir
        return narration_dir

    def _set_narration_playlist(self, playlist, *, mark_dirty=False):
        directory = self._ensure_project_narration_directory(show_errors=False)
        candidate = Path(playlist).expanduser().resolve(strict=False) if playlist is not None else None
        if candidate is not None and not playlist_belongs_to_audio_directory(candidate, directory):
            candidate = None
        changed = candidate != self.narration_playlist
        self.narration_playlist = candidate
        self.narration_field.setStringValue_(str(candidate) if candidate is not None else "")
        self._refresh_narration_summary()
        if mark_dirty and changed:
            self.mark_dirty(immediate=True)
        return candidate

    def _ensure_default_narration_playlist(self, show_errors=True):
        if self.current_project_dir is None:
            return None
        name = str(self.committed_adventure_name or "").strip()
        if not name and self.current_project_file is not None:
            name = self.current_project_file.stem
        if not name:
            return None
        try:
            return ensure_default_narration_playlist(self.current_project_dir, name)
        except OSError as exc:
            if show_errors:
                show_alert("Could not create the default narration playlist.", str(exc))
            return None

    def _preferred_narration_playlist(self):
        directory = self._ensure_project_narration_directory(show_errors=False)
        if directory is None:
            return None
        candidate = directory / f"{project_filename_base(self._current_project_name())}.playlist"
        return candidate if candidate.is_file() else None

    def _refresh_narration_summary(self):
        if not hasattr(self, "narration_summary_label"):
            return
        directory = self._ensure_project_narration_directory(show_errors=False)
        if directory is None:
            self.narration_summary_label.setStringValue_("No project narration folder available.")
            return
        files = audio_files_in_directory(directory)
        playlist = self.narration_playlist
        if playlist is None or not Path(playlist).is_file():
            playlist = self._preferred_narration_playlist() or self._ensure_default_narration_playlist(False)
            self.narration_playlist = playlist
            self.narration_field.setStringValue_(str(playlist) if playlist else "")
        parsed = load_audio_playlist(directory, playlist) if playlist else None
        details = [f"{len(files)} narrator audio", f"{len(album_directories(files, directory))} folders"]
        if playlist:
            details.append(Path(playlist).name)
        if parsed is not None and parsed.warnings:
            details.append(f"{len(parsed.warnings)} warnings")
        self.narration_summary_label.setStringValue_(", ".join(details))
        available = bool(files)
        for control in (
            self.narration_playlist_select_button,
            self.narration_folder_button,
            self.narration_playlist_button,
            self.narration_playlist_update_button,
            self.narration_playlist_edit_button,
        ):
            control.setEnabled_(True if control is self.narration_folder_button else available or bool(playlist))

    def _set_music_playlist(self, playlist, *, mark_dirty=False):
        """Select one playlist from the fixed audio folder, or use alphabetical order."""
        audio_dir = self._ensure_project_audio_directory(show_errors=False)
        candidate = (
            Path(playlist).expanduser().resolve(strict=False)
            if playlist is not None
            else None
        )
        if candidate is not None and not playlist_belongs_to_audio_directory(
            candidate,
            audio_dir,
        ):
            candidate = None
        changed = candidate != self.music_playlist
        self.music_playlist = candidate
        self.music_field.setStringValue_(
            str(candidate) if candidate is not None else ""
        )
        self._refresh_music_summary()
        if mark_dirty and changed:
            self.mark_dirty(immediate=True)
        return candidate

    def _ensure_default_music_playlist(self, show_errors=True):
        """Return the Adventure-named default playlist, creating it if absent."""
        if self.current_project_dir is None:
            return None
        adventure_name = str(self.committed_adventure_name or "").strip()
        if not adventure_name and self.current_project_file is not None:
            adventure_name = self.current_project_file.stem
        if not adventure_name:
            return None
        try:
            return ensure_default_project_playlist(
                self.current_project_dir,
                adventure_name,
            )
        except OSError as exc:
            if show_errors:
                show_alert("Could not create the default music playlist.", str(exc))
            return None

    def _preferred_music_playlist(self, source=None):
        source_path = (
            Path(source or self.music_source).expanduser().resolve(strict=False)
            if (source or self.music_source)
            else self._ensure_project_audio_directory(show_errors=False)
        )
        if source_path is None or not source_path.is_dir():
            return None
        name = project_filename_base(self._current_project_name())
        candidate = source_path / f"{name}.playlist"
        return candidate if candidate.is_file() else None

    def _refresh_music_summary(self):
        if not hasattr(self, "music_summary_label"):
            return
        source = self._ensure_project_audio_directory(show_errors=False)
        if source is None:
            self.music_summary_label.setStringValue_("No project audio folder available.")
            self.music_playlist_select_button.setEnabled_(False)
            self.music_choose_button.setEnabled_(False)
            self.music_playlist_button.setEnabled_(False)
            self.music_playlist_update_button.setEnabled_(False)
            self.music_playlist_edit_button.setEnabled_(False)
            self._refresh_video_normalization_summary()
            return
        source = Path(source).expanduser().resolve(strict=False)
        self.music_playlist_select_button.setEnabled_(True)
        self.music_choose_button.setEnabled_(True)
        files = audio_files_in_directory(source)
        self.music_playlist_button.setEnabled_(bool(files))
        self.music_playlist_update_button.setEnabled_(bool(files))
        album_count = len(album_directories(files, source))
        playlist = self.music_playlist
        if playlist is None or not Path(playlist).is_file():
            playlist = self._preferred_music_playlist(source)
            if playlist is None:
                playlist = self._ensure_default_music_playlist(show_errors=False)
            self.music_playlist = playlist
            self.music_field.setStringValue_(
                str(playlist) if playlist is not None else ""
            )
        playlist_count = len(list(source.glob("*.playlist")))
        if playlist is not None and Path(playlist).is_file():
            parsed = load_audio_playlist(source, Path(playlist))
            details = [
                f"{len(files)} audio",
                f"{album_count} albums",
                f"{playlist_count} playlists",
                Path(playlist).name,
            ]
            if parsed.unlisted_files:
                details.append(f"{len(parsed.unlisted_files)} unlisted")
            if parsed.warnings:
                details.append(f"{len(parsed.warnings)} warnings")
            self.music_summary_label.setStringValue_(", ".join(details))
        else:
            self.music_summary_label.setStringValue_(
                f"{len(files)} audio, {album_count} albums, "
                f"{playlist_count} playlists, alphabetical order. "
                "Copy audio files and album folders into the audio folder."
            )
        self.music_playlist_edit_button.setEnabled_(bool(files) or bool(playlist and Path(playlist).is_file()))
        self._refresh_video_normalization_summary()

    def _confirm_shared_asset_change(self, field, value, label):
        if self.current_project_dir is None or self.current_project_file is None or not value:
            return True
        key = (field, str(value))
        if key in self.shared_asset_warning_accepted:
            return True
        others = shared_references(
            self.current_project_dir,
            Path(self.current_project_file).resolve(strict=False),
            field,
            str(value),
        )
        if not others:
            return True
        names = "\n".join(f"- {path.name}" for path in others)
        if not confirm_alert(
            f"Shared {label}",
            f"This {label} is also used by:\n{names}\n\nChanges will affect those Adventures too.",
            "Continue",
            "Cancel",
        ):
            return False
        self.shared_asset_warning_accepted.add(key)
        return True

    def _refresh_project_file_menus(self):
        if self.current_project_dir is None or not self.current_project_dir.is_dir():
            return
        self.project_file_menu_refreshing = True
        try:
            records, _relocated, errors = discover_adventure_candidates(
                self.current_project_dir
            )
            self.adventure_records = records
            self.adventure_combo_entries = [
                ("valid", record) for record in records
            ]
            current_name = str(self.title_field.stringValue()).strip()
            self.title_field.removeAllItems()
            labels = [record.project_name for record in records]
            self.title_field.addItemsWithObjectValues_(labels)
            self.title_field.setStringValue_(current_name)

            gpx_value = str(self.gpx_field.stringValue()).strip()
            self.gpx_field.removeAllItems()
            self.gpx_field.addItemsWithObjectValues_(project_file_names(self.current_project_dir, ".gpx"))
            self.gpx_field.setStringValue_(gpx_value)

            control_value = str(self.control_file_field.stringValue()).strip()
            self.control_file_field.removeAllItems()
            self.control_file_field.addItemsWithObjectValues_(project_file_names(self.current_project_dir, ".lst"))
            self.control_file_field.setStringValue_(control_value)
        finally:
            self.project_file_menu_refreshing = False
        if errors:
            show_alert("Some Adventure files could not be used.", "\n".join(errors))

    def _find_adventure_file_in_directory(self, project_dir):
        records, _templates, _errors = discover_adventure_candidates(project_dir)
        return choose_adventure(records)

    def _auto_load_adventure_from_directory(self, project_dir):
        adv_path = self._find_adventure_file_in_directory(project_dir)
        if adv_path is None:
            return False
        loaded = self.load_project_configuration(adv_path)
        if loaded:
            self.skip_next_project_dir_dirty = True
        return loaded

    def _restore_project_directory_field(self, previous_directory):
        if previous_directory is None:
            self.project_dir_field.setStringValue_("")
        else:
            self.project_dir_field.setStringValue_(str(previous_directory))

    def _initialize_blank_adventure_fields(self, resolved, suggested_name=None):
        """Populate the existing new-Adventure workflow without creating a file."""
        old_audio_details_visible = bool(
            self.parameters.get("audio.enabled", False)
            and self.audio_section_expanded
        )
        self.adventure_autosave_suspended += 1
        try:
            self.parameters = default_parameters()
            self.audio_section_expanded = False
            self.adventure_export_options = {}
            provider_preference = load_map_provider_preference()
            preferred_provider = str(
                provider_preference.get("preferred_output_provider", "")
            )
            preferred_credential = str(
                provider_preference.get("credential_id", "default")
            )
            if preferred_provider in {"osm", "esri"} or (
                provider_requires_credential(preferred_provider)
                and provider_preference.get("credential_verified", False)
                and read_provider_credential(preferred_provider, preferred_credential)
            ):
                self.parameters["maps.output_provider"] = preferred_provider
                self.parameters["maps.credential_id"] = preferred_credential
            self._sync_legacy_parameter_controls()
            self._resize_main_window_for_audio_visibility(
                old_audio_details_visible,
                False,
            )
            self.current_project_file = None
            suggested = project_filename_base(suggested_name or resolved.name)
            self.title_field.setStringValue_(suggested)
            self.committed_adventure_name = ""
            self._set_adventure_name_editing(True)
            self.track_map_base = suggested
            self.gpx_identity = None
            self._set_gpx_field_value(f"{suggested}.gpx", manual=False)
            self.current_control_file = resolved / f"{suggested}-sorted.lst"
            self.control_file_field.setStringValue_(self.current_control_file.name)
            self.music_source = self._ensure_project_audio_directory(show_errors=True)
            self._set_music_playlist(
                self._ensure_default_music_playlist(show_errors=True),
                mark_dirty=False,
            )
            self.narration_source = self._ensure_project_narration_directory(show_errors=True)
            self._set_narration_playlist(
                self._ensure_default_narration_playlist(show_errors=True),
                mark_dirty=False,
            )
            self._refresh_music_summary()
            self._refresh_narration_summary()
            self.description_text.setString_("")
            self.title_image = None
            self.title_image_field.setStringValue_("")
            self.slideshow_resume_history = []
            self.untimed_prompt_suppressions.clear()
            assistant_enabled = bool(self.workflow_assistant_state.get("enabled", True))
            self.workflow_assistant_state = normalize_assistant_state(
                None, existing_adventure=False
            )
            self.workflow_assistant_state["enabled"] = assistant_enabled
            self.assistant_place_names_pending_save = False
        finally:
            self.adventure_autosave_suspended = max(
                0, self.adventure_autosave_suspended - 1
            )
        self.saved_project_payload = None
        self._refresh_project_file_menus()
        self._remember_recent_adventure(resolved)
        self.refresh_section_status_indicators()
        self.set_status("Enter or confirm the Adventure name to create it.")

    def _activate_project_directory(self, project_dir, allow_create=True):
        candidate = Path(project_dir).expanduser()
        if not candidate.is_absolute():
            candidate = (self.current_project_dir or self.base_dir) / candidate
        candidate = candidate.resolve(strict=False)
        previous_directory = self.current_project_dir
        if candidate.is_file() and candidate.suffix.casefold() == ".adv":
            return self.load_project_configuration(candidate)
        if candidate.exists() and not candidate.is_dir():
            show_alert("The selected path is not a directory.", str(candidate))
            self._restore_project_directory_field(previous_directory)
            return False
        if not candidate.exists() and not allow_create:
            show_alert("Directory does not exist!", str(candidate))
            self._restore_project_directory_field(previous_directory)
            return False

        if candidate.is_dir():
            records, _relocated, errors = discover_adventure_candidates(candidate)
            if records:
                selected = choose_adventure(records)
                if selected is None:
                    self._restore_project_directory_field(previous_directory)
                    return False
                return self.load_project_configuration(selected)
            if errors:
                show_alert("Could not open the Adventures in this folder.", "\n".join(errors))
                self._restore_project_directory_field(previous_directory)
                return False
        if not self.flush_adventure_autosave():
            self._restore_project_directory_field(previous_directory)
            return False

        self.project_dir_field.setStringValue_(str(candidate))
        self.directory_activation_in_progress = True
        try:
            resolved = self._resolve_project_directory(allow_create=allow_create)
        finally:
            self.directory_activation_in_progress = False
        if resolved is None:
            self._restore_project_directory_field(previous_directory)
            return False
        self._stop_project_media_watcher()
        self._initialize_blank_adventure_fields(resolved)
        return True

    def _update_loaded_project_fields(self, data):
        if getattr(self, "media_viewer", None) is not None:
            self.media_viewer.reset()
        self.adventure_autosave_suspended += 1
        try:
            self._update_loaded_project_fields_without_autosave(data)
        finally:
            self.adventure_autosave_suspended = max(0, self.adventure_autosave_suspended - 1)

    def _update_loaded_project_fields_without_autosave(self, data):
        self.pending_control_update_after_status = None
        self.pending_control_update_offer_after_status = None
        project_directory = str(data.get("project_directory", "") or "")
        self.media_review_map_preparation = None
        self.pending_slideshow_after_map_generation = None
        self.project_dir_field.setStringValue_(project_directory)
        self.current_project_dir = Path(project_directory).expanduser().resolve(strict=False) if project_directory else None
        if self.current_project_dir is not None:
            try:
                os.chdir(self.current_project_dir)
            except OSError as exc:
                show_alert("Could not make the loaded project directory the current working directory.", str(exc))

        self.title_field.setStringValue_(str(data.get("project_name", "") or ""))
        self.committed_adventure_name = str(data.get("project_name", "") or "")
        self.track_map_base = str(data["track_map_base"])
        self.gpx_identity = data.get("gpx_identity")
        self.description_text.setString_(str(data.get("description", "") or ""))
        self.title_image = self._resolve_optional_project_path(
            data.get("title_image")
        )
        if self.title_image is not None and not self.title_image.is_file():
            self.title_image = None
        self.title_image_field.setStringValue_(
            self._stored_optional_project_path(self.title_image)
            if self.title_image is not None
            else ""
        )
        ui_state = data.get("ui", {})
        self.adventure_export_options = dict(data["export_options"]) if isinstance(data.get("export_options"), dict) else {}
        self.audio_section_expanded = bool(
            ui_state.get("audio_section_expanded", False)
            if isinstance(ui_state, dict)
            else False
        )
        raw_parameters = data["parameters"]
        raw_values = (
            raw_parameters.get("values", {})
            if isinstance(raw_parameters, dict) and isinstance(raw_parameters.get("values"), dict)
            else raw_parameters
        )
        if isinstance(raw_values, dict) and "audio.enabled" not in raw_values:
            migrated_values = dict(raw_values)
            migrated_values["audio.enabled"] = bool(str(data.get("music_source", "") or "").strip())
            raw_parameters = {
                "version": raw_parameters.get("version", 1)
                if isinstance(raw_parameters, dict)
                else 1,
                "values": migrated_values,
            }
        self.parameters = normalize_parameters(raw_parameters)
        stored_weather_consent = str(data.get("weather_consent", "")).casefold()
        if stored_weather_consent in {"unasked", "free", "customer", "disabled"}:
            self.weather_consent = stored_weather_consent
        elif bool(self.parameters.get("weather.enabled", False)):
            self.weather_consent = str(self.parameters.get("weather.access", "free")).casefold()
        else:
            self.weather_consent = "unasked"
        self.untimed_prompt_suppressions = {
            str(value)
            for value in data.get(
                "untimed_prompt_suppressed_track_identities", []
            )
            if str(value).strip()
        }
        self._sync_legacy_parameter_controls()
        loaded_gpx_value = str(data["gpx_file"]).strip()
        loaded_gpx_path = self.current_project_dir / loaded_gpx_value
        self._set_gpx_field_value(loaded_gpx_value, manual=not self._is_default_gpx_path(loaded_gpx_path))
        self.current_control_file = (self.current_project_dir / str(data["control_file"])).resolve(strict=False)
        self.control_file_field.setStringValue_(self.current_control_file.name)
        last_import_directory = str(data.get("last_picture_import_directory", "") or "")
        self.last_picture_import_directory = (
            Path(last_import_directory).expanduser().resolve(strict=False) if last_import_directory else None
        )
        self.slideshow_resume_history = normalize_slideshow_resume_history(
            data.get("slideshow_resume_history")
        )
        media_identity_source = str(
            data.get("media_identity_source_project", "") or ""
        ).strip()
        self.media_identity_source_project = (
            Path(media_identity_source).expanduser().resolve(strict=False)
            if media_identity_source
            else None
        )
        self.music_source = self._ensure_project_audio_directory(show_errors=True)
        loaded_playlist = self._resolve_optional_project_path(
            data.get("music_playlist")
        )
        if not playlist_belongs_to_audio_directory(
            loaded_playlist,
            self.music_source,
        ):
            loaded_playlist = self._preferred_music_playlist(self.music_source)
        if loaded_playlist is None:
            loaded_playlist = self._ensure_default_music_playlist(show_errors=True)
        self._set_music_playlist(loaded_playlist, mark_dirty=False)
        self.narration_source = self._ensure_project_narration_directory(show_errors=True)
        narration_playlist = self._resolve_optional_project_path(data.get("narration_playlist"))
        if not playlist_belongs_to_audio_directory(narration_playlist, self.narration_source):
            narration_playlist = self._preferred_narration_playlist()
        if narration_playlist is None:
            narration_playlist = self._ensure_default_narration_playlist(show_errors=True)
        self._set_narration_playlist(narration_playlist, mark_dirty=False)
        self.workflow_assistant_state = normalize_assistant_state(
            data.get("workflow_assistant"),
            existing_adventure=True,
        )
        route_source = str(self.parameters.get("trackmaps.route_source", "automatic"))
        if route_source == "media":
            self.workflow_assistant_state["journey_source_confirmed"] = True
        elif loaded_gpx_path.is_file():
            self.workflow_assistant_state["journey_source_confirmed"] = True
        self.assistant_place_names_pending_save = False
        self._update_slideshow_continue_button()
        if self.parameter_editor_controller is not None:
            self.parameter_editor_controller.update_values(self.parameters)

    def _refresh_loaded_gpx_summary(self):
        self.start_async_project_status_refresh("loaded adventure")

    def _set_project_status_pending(self):
        self.project_status_pending = True
        self.media_counts_cache = (0, 0)
        self.control_ready_cache = False
        self.track_maps_status_cache = None
        self.track_endpoint_place_missing_cache = 0
        self.gpx_ready_cache = False
        if hasattr(self, "gpx_summary_label"):
            self.gpx_summary_label.setStringValue_("Updating GPX summary...")
        if hasattr(self, "track_maps_summary_label"):
            self.track_maps_summary_label.setStringValue_("Updating map status...")
        if hasattr(self, "media_summary_label"):
            self.media_summary_label.setStringValue_("Updating media count...")
        if hasattr(self, "control_file_summary_label"):
            self.control_file_summary_label.setStringValue_("Updating slide show control file status...")
        self.refresh_section_status_indicators()

    def _wait_for_project_status_processing(self, generation):
        """Wait cooperatively until GPX status processing may continue."""
        while True:
            if int(generation) != self.status_refresh_generation:
                raise ProjectStatusRefreshSuperseded()
            if self.project_status_processing_gate.wait(0.05):
                if int(generation) != self.status_refresh_generation:
                    raise ProjectStatusRefreshSuperseded()
                # The hidden Advanced Interface's status scan must not compete
                # with startup validation by processing the same tracks again.
                if getattr(self, "slideshow_startup_started_at", None) is not None:
                    time.sleep(0.05)
                    continue
                return

    def _pause_project_status_for_editor_startup(self):
        self.project_status_processing_gate.clear()

    def _resume_project_status_after_editor_startup(self):
        self.project_status_processing_gate.set()

    def _async_gpx_paths_from_text(self, gpx_text, project_dir):
        text = str(gpx_text or "").strip()
        if not text:
            default_path = project_dir / f"{project_dir.name}.gpx" if project_dir is not None else None
            return [default_path] if default_path is not None else []
        paths = []
        for part in text.split(";"):
            item = part.strip()
            if not item:
                continue
            path = Path(item).expanduser()
            if not path.is_absolute() and project_dir is not None:
                path = project_dir / path
            paths.append(path)
        return paths

    def _async_track_plot_exists(self, output_image):
        return self._existing_track_plot_path(output_image)

    def _compute_async_project_status(self, snapshot):
        project_dir = snapshot["project_dir"]
        project_name = snapshot["project_name"]
        parameter_values = snapshot["parameters"]
        gpx_paths = self._async_gpx_paths_from_text(snapshot["gpx_text"], project_dir)
        result = {
            "generation": snapshot["generation"],
            "media_counts": (0, 0),
            "gpx_ready": any(path and path.exists() and path.is_file() and path.suffix.lower() == ".gpx" for path in gpx_paths),
            "gpx_summary": default_gpx_summary_text(),
            "track_maps_status": None,
            "control_summary": "No control file available yet.",
            "control_ready": False,
            "endpoint_place_missing_count": 0,
        }
        if project_dir is None or not project_dir.exists() or not project_dir.is_dir():
            result["media_summary"] = "No project directory selected."
            result["control_summary"] = "No project directory selected."
            return result

        photo_count = 0
        video_count = 0
        video_extensions = MEDIA_EXTENSIONS - IMAGE_EXTENSIONS
        try:
            for path in discover_project_media(project_dir, MEDIA_EXTENSIONS):
                suffix = path.suffix.lower()
                if suffix in IMAGE_EXTENSIONS:
                    photo_count += 1
                elif suffix in video_extensions:
                    video_count += 1
        except OSError:
            pass
        result["media_counts"] = (photo_count, video_count)
        result["media_summary"] = f"{photo_count} {'photo' if photo_count == 1 else 'photos'}, {video_count} {'video clip' if video_count == 1 else 'video clips'}"

        control_file_path = snapshot.get("control_file_path")
        control_lines = None
        if control_file_path is not None and control_file_path.exists():
            try:
                control_lines = control_file_path.read_text(encoding="utf-8").splitlines()
                rows = [
                    parse_slideshow_control_line(line)
                    for line in control_lines
                    if line.strip()
                ]
                result["control_summary"] = self._control_file_summary_text(rows, control_file_path)
                result["control_ready"] = any(str(row.get("type", "")).upper() in {"IMG", "VID"} for row in rows)
            except OSError as exc:
                result["control_summary"] = f"Could not read control file: {exc}"

        route_source = str(snapshot.get("route_source", "automatic"))
        use_gpx = route_source != "media" and len(gpx_paths) == 1 and gpx_paths[0] is not None and gpx_paths[0].exists()
        if use_gpx:
            gpx_path = gpx_paths[0].resolve(strict=False)
            generation = int(snapshot["generation"])

            def wait_for_status_turn():
                self._wait_for_project_status_processing(generation)

            try:
                trackimages_dir = project_dir / "trackimages"
                context = self._plot_context_for_values(
                    gpx_path,
                    project_name,
                    trackimages_dir,
                    snapshot["use_track_order"],
                    snapshot["track_map_base"],
                    track_processing_callback=wait_for_status_turn,
                    parameter_values=parameter_values,
                )
                summary_path = (
                    project_dir
                    / "trackimages"
                    / f"{snapshot['track_map_base']}-summary.json"
                )
                map_plan = self._project_map_plan_for_values(
                    project_dir,
                    control_file_path,
                    summary_path=summary_path if summary_path.is_file() else None,
                    use_track_order=snapshot["use_track_order"],
                    parameter_values=parameter_values,
                    control_file_base=snapshot["control_file_base"],
                    infer_gps_from_tracks=False,
                )
                self._add_media_maps_to_plot_context(
                    context,
                    plan=map_plan,
                    parameter_values=parameter_values,
                    control_path=control_file_path,
                )
                result["gpx_summary"] = self._format_gpx_summary_from_tracks(gpx_path, context.get("tracks", []))
                result["track_maps_status"] = self._track_maps_status_from_context(
                    gpx_path,
                    context,
                    self._async_track_plot_exists,
                    parameter_values,
                )
                result["endpoint_place_missing_count"] = int(
                    result["track_maps_status"].get(
                        "endpoint_place_missing_count",
                        0,
                    )
                )
            except (OSError, RuntimeError, ValueError, FileNotFoundError):
                result["track_maps_status"] = None
        elif route_source != "gpx":
            try:
                map_plan = self._project_map_plan_for_values(
                    project_dir,
                    control_file_path,
                    summary_path=None,
                    use_track_order=snapshot["use_track_order"],
                    parameter_values=parameter_values,
                    control_file_base=snapshot["control_file_base"],
                    infer_gps_from_tracks=False,
                )
                result["track_maps_status"] = (
                    self._media_only_track_maps_status_from_plan(
                        map_plan,
                        project_dir / "trackimages",
                        parameter_values,
                    )
                    if map_plan is not None
                    else None
                )
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                result["track_maps_status"] = None
        missing_endpoints = int(result.get("endpoint_place_missing_count") or 0)
        if missing_endpoints:
            result["media_summary"] += (
                f" | {missing_endpoints} track endpoint place name"
                f"{'s' if missing_endpoints != 1 else ''} missing; "
                "run Update Metadata"
            )
        if control_lines is not None:
            track_status = result.get("track_maps_status")
            if track_status and track_status.get("media_only"):
                if track_status.get("out_of_date"):
                    result["control_summary"] += " | Media Maps need updating"
                else:
                    result["control_summary"] += " | Control file up to date"
                return result
            summary_current = bool(
                track_status
                and track_status.get("summary_exists")
                and not track_status.get("summary_out_of_date")
                and track_status.get("overview_exists")
                and not track_status.get("overview_out_of_date")
                and track_status.get("track_count") == track_status.get("track_total")
            )
            summary_path = project_dir / "trackimages" / f"{snapshot['track_map_base']}-summary.json"
            try:
                sync_plan = analyze_track_map_reference_updates(
                    project_dir,
                    control_file_path,
                    summary_path,
                    control_entries=parse_control_file_entries(control_lines),
                    summary_current=summary_current,
                    sort_date_sections_by_tracks=(
                        str(parameter_values.get("trackmaps.ordering", "track_number"))
                        == "track_number"
                    ),
                )
                if sync_plan.warning:
                    result["control_summary"] += (
                        " | Track map references may need preparation; media imports are reviewed separately"
                    )
                elif sync_plan.change_count:
                    result["control_summary"] += (
                        f" | Control file needs update: {sync_plan.change_count} Track Map reference(s)"
                    )
                else:
                    result["control_summary"] += " | Control file up to date"
            except (OSError, ValueError, TypeError, json.JSONDecodeError):
                result["control_summary"] += " | Could not check Track Map references"
        return result

    def start_async_project_status_refresh(self, reason=""):
        if getattr(self, "lifecycle_retired", False):
            return
        self.status_refresh_generation += 1
        generation = self.status_refresh_generation
        project_dir = self.current_project_dir
        snapshot = {
            "generation": generation,
            "project_dir": project_dir.resolve(strict=False) if project_dir is not None else None,
            "project_name": self._current_project_name(),
            "track_map_base": self.track_map_base or self._current_project_name(),
            "gpx_text": str(self.gpx_field.stringValue()).strip(),
            "control_file_path": self._control_file_path(),
            "control_file_base": self._control_file_base_name(),
            "use_track_order": self._use_track_order(),
            "route_source": str(self.parameters.get("trackmaps.route_source", "automatic")),
            "parameters": dict(self.parameters),
        }
        self._set_project_status_pending()
        self.set_status(f"Updating project status{f' ({reason})' if reason else ''}...")

        def run_task():
            try:
                result = self._compute_async_project_status(snapshot)
            except ProjectStatusRefreshSuperseded:
                return
            self.performSelectorOnMainThread_withObject_waitUntilDone_("applyAsyncProjectStatus:", result, True)

        thread = threading.Thread(target=run_task, name="project-status-refresh", daemon=True)
        self.lifecycle_status_threads = [item for item in self.lifecycle_status_threads if item.is_alive()]
        self.lifecycle_status_threads.append(thread)
        thread.start()

    def applyAsyncProjectStatus_(self, result):
        if getattr(self, "lifecycle_retired", False):
            return
        if int(result.get("generation", -1)) != self.status_refresh_generation:
            return
        self.project_status_pending = False
        self.media_counts_cache = tuple(result.get("media_counts", (0, 0)))
        self.control_ready_cache = bool(result.get("control_ready", False))
        self.track_maps_status_cache = result.get("track_maps_status")
        self.track_endpoint_place_missing_cache = int(
            result.get("endpoint_place_missing_count") or 0
        )
        self.gpx_ready_cache = bool(result.get("gpx_ready", False))
        self.gpx_summary_label.setStringValue_(str(result.get("gpx_summary", default_gpx_summary_text())))
        self.track_maps_summary_label.setStringValue_(self._format_track_maps_summary_from_status(self.track_maps_status_cache))
        self.media_summary_label.setStringValue_(str(result.get("media_summary", "No project directory selected.")))
        self.media_metadata_button.setTitle_(
            "Update Metadata *"
            if self.track_endpoint_place_missing_cache
            else "Update Metadata"
        )
        if self.track_endpoint_place_missing_cache:
            self.media_metadata_button.setToolTip_(
                f"{self.track_endpoint_place_missing_cache} track start/destination "
                "place name(s) are missing. Run this operation to continue place-name extraction."
            )
        else:
            self.media_metadata_button.setToolTip_(
                "Check media metadata and refresh only missing, invalid, legacy, or changed sidecars. "
                "The selected place-name options are applied afterwards."
            )
        self.control_file_summary_label.setStringValue_(str(result.get("control_summary", "No control file available yet.")))
        self.refresh_section_status_indicators()
        if self.track_endpoint_place_missing_cache:
            self.set_status(
                f"Project status updated: {self.track_endpoint_place_missing_cache} "
                "track endpoint place name(s) need Update Metadata."
            )
        else:
            self.set_status("Project status updated.")
        pending_value = getattr(self, "pending_control_update_after_status", None)
        self.pending_control_update_after_status = None
        pending_offer = getattr(
            self, "pending_control_update_offer_after_status", None
        )
        self.pending_control_update_offer_after_status = None
        review = getattr(self, "media_review_map_preparation", None)
        if review is not None and review.get("phase") == "waiting_status":
            self.performSelector_withObject_afterDelay_("refreshMediaReviewAfterMaps:", None, 0.0)
            return
        if pending_offer is not None:
            self.pending_control_update_after_status = list(pending_offer)
            self.performSelector_withObject_afterDelay_(
                "offerControlUpdateAfterMaps:",
                None,
                0.0,
            )
            return
        if pending_value is not None:
            self.performSelector_withObject_afterDelay_(
                "startPendingImportedMediaUpdate:",
                list(pending_value),
                0.0,
            )

    def refresh_current_gpx_summary(self):
        gpx_path = self._current_single_gpx_path()
        if gpx_path is None:
            self.clear_gpx_summary()
            return
        if gpx_path.exists():
            try:
                self.update_gpx_summary(gpx_path)
                return
            except (OSError, RuntimeError, ValueError):
                pass
        self.clear_gpx_summary()

    def _write_project_configuration(self, status_prefix="Saved adventure"):
        project_dir = self.current_project_dir
        if project_dir is None or self.current_project_file is None:
            return False
        adv_path = self._project_adv_path()
        if adv_path is None:
            return False
        payload = self._collect_project_payload()
        if adv_path.exists() and self.saved_project_payload == payload:
            self.mark_clean()
            return True
        try:
            validate_adventure_payload(payload, adv_path)
            atomic_write_json(adv_path, payload)
        except (OSError, AdventureFormatError) as exc:
            self.project_dirty = True
            self.adventure_autosave_error = str(exc)
            show_alert("Could not auto-save the Adventure.", str(exc))
            self.set_status(f"Auto-save failed: {exc}")
            return False
        self.current_project_file = adv_path
        self._remember_recent_adventure(project_dir)
        self.mark_clean()
        self.set_status(f"{status_prefix}: {adv_path.name}")
        return True

    def save_project_configuration(self):
        """Compatibility wrapper for operations that require an immediate flush."""
        if self.current_project_file is None:
            if self._project_dir_path() is None:
                return False
            self.adventureNameCommitted_(self.title_field)
            return self.current_project_file is not None
        return self.flush_adventure_autosave()

    def load_project_configuration(self, adv_path, flush_current=True):
        try:
            resolve_adventure_location(adv_path)
        except AdventureFormatError as exc:
            show_alert("Could not load adventure.", str(exc))
            return False
        if flush_current and self.current_project_file is not None and not self.flush_adventure_autosave():
            return False
        recovery_review_requested = False
        try:
            record = open_adventure(adv_path)
            data = dict(record.payload)
        except AdventureFormatError as exc:
            show_alert("Could not load adventure.", str(exc))
            return False
        referenced_gpx = str(data.get("gpx_file", "")).strip()
        if referenced_gpx and not (record.path.parent / referenced_gpx).is_file():
            recovery = recover_missing_adventure_gpx(record.path, data)
            data = recovery.payload
            recovery_review_requested = bool(recovery.review_requested)

        if self.current_project_file != record.path:
            from cocoa_adventure_export import reset_adventure_export
            reset_adventure_export(self)
        self._stop_project_media_watcher()
        old_audio_details_visible = bool(
            self.parameters.get("audio.enabled", False)
            and self.audio_section_expanded
        )
        self._update_loaded_project_fields(data)
        self._resize_main_window_for_audio_visibility(
            old_audio_details_visible,
            bool(self.parameters.get("audio.enabled", False) and self.audio_section_expanded),
        )
        normalized_music_source = self._stored_optional_project_path(
            self.music_source
        )
        normalized_music_playlist = self._stored_optional_project_path(
            self.music_playlist
        )
        normalized_narration_playlist = self._stored_optional_project_path(self.narration_playlist)
        music_paths_changed = (
            str(data.get("music_source", "") or "") != normalized_music_source
            or str(data.get("music_playlist", "") or "")
            != normalized_music_playlist
            or str(data.get("narration_playlist", "") or "")
            != normalized_narration_playlist
        )
        self.current_project_file = record.path
        self._set_adventure_name_editing(False)
        self._remember_recent_adventure(self.current_project_file)
        self._refresh_project_file_menus()
        self.set_status(f"Loaded adventure from {self.current_project_file}")
        self.reset_progress()
        self._refresh_loaded_gpx_summary()
        self.layout_window()
        self.mark_clean()
        if record.location_save_error:
            self.saved_project_payload = None
            self.mark_dirty()
            show_alert("The Adventure opened, but its new location could not be saved.",
                f"myCamino is using {record.path.parent}. Save will retry updating {record.path.name}.\n\n{record.location_save_error}")
        elif music_paths_changed:
            self.saved_project_payload = dict(data)
            self.mark_dirty(immediate=True)
        self._start_project_media_watcher()
        if recovery_review_requested:
            self.pending_control_update_offer_after_status = []
            self.performSelector_withObject_afterDelay_("makePlots:", None, 0.0)
        return True

    def confirm_close(self):
        if not self._resolve_unsaved_control_table_changes():
            return False
        if self.flush_adventure_autosave():
            return True
        while True:
            alert = NSAlert.alloc().init()
            alert.setMessageText_("Adventure auto-save failed")
            alert.setInformativeText_(
                "The latest Adventure changes could not be saved. Retry, quit without those changes, or cancel quitting."
            )
            alert.addButtonWithTitle_("Retry")
            alert.addButtonWithTitle_("Quit Without Saving")
            alert.addButtonWithTitle_("Cancel")
            response = int(alert.runModal())
            if response == 1000:
                if self.flush_adventure_autosave():
                    return True
                continue
            if response == 1001:
                return True
            return False

    def _apply_parameter_values(self, values, propagate_to_editor=True):
        old_parameters = dict(self.parameters)
        old_audio_details_visible = bool(
            old_parameters.get("audio.enabled", False)
            and self.audio_section_expanded
        )
        new_parameters = normalize_parameters(values)
        credential_id = str(new_parameters.get("maps.credential_id", "default"))
        for key in ("maps.interactive_provider", "maps.output_provider", "pdf.map_provider"):
            provider = str(new_parameters.get(key, "osm"))
            if provider_requires_credential(provider):
                unchanged = (new_parameters.get(key) == old_parameters.get(key)
                             and credential_id == old_parameters.get("maps.credential_id", "default"))
                if unchanged and read_provider_credential(provider, credential_id):
                    continue
                if not request_provider_api_key(provider, credential_id, remember_output_provider=key == "maps.output_provider"):
                    return False
        if (
            bool(new_parameters.get("weather.enabled", False))
            and not bool(old_parameters.get("weather.enabled", False))
        ):
            weather_access = str(new_parameters.get("weather.access", "free"))
            if weather_access == "customer":
                weather_credential = str(new_parameters.get("weather.credential_id", "default"))
                if not request_open_meteo_api_key(weather_credential):
                    return False
            elif not confirm_alert(
                "Enable historical weather?",
                "myCamino will send media coordinates and exposure times to Open-Meteo. "
                "The free endpoint is for non-commercial use, has usage limits, and requires attribution.",
                "Enable",
                "Cancel",
            ):
                return False
        self.parameters = new_parameters
        changed = changed_parameter_keys(old_parameters, self.parameters)
        if changed & {"weather.enabled", "weather.access"}:
            self.weather_consent = (
                str(self.parameters.get("weather.access", "free")).casefold()
                if bool(self.parameters.get("weather.enabled", False))
                else "disabled"
            )
        self._sync_legacy_parameter_controls()
        self._resize_main_window_for_audio_visibility(
            old_audio_details_visible,
            bool(self.parameters.get("audio.enabled", False) and self.audio_section_expanded),
        )
        if changed & map_affecting_parameter_keys():
            self.track_maps_status_cache = None
            self.track_maps_summary_label.setStringValue_("Track-map settings changed; use Update to refresh affected maps.")
            self._set_section_status_checkbox(
                self.track_maps_status_checkbox,
                False,
                "Track-map settings changed; update the maps before the slide show.",
            )
        editor_controller = getattr(self, "gpx_editor_controller", None)
        if propagate_to_editor and editor_controller is not None:
            editor_controller.apply_project_parameters(self.parameters)
        restore_slideshow_display = bool(
            self.slideshow_restore_after_settings_pending
            and slideshow_process_is_running(getattr(self, "slideshow_process", None))
        )
        if changed:
            self.mark_dirty(immediate=True)
            if (
                "adventure.autosave_interval_seconds" in changed
                and getattr(self, "adventure_map_host", None) is None
            ):
                self.cancel_adventure_autosave()
                self.schedule_adventure_autosave()
            sent_live = self._send_running_slideshow_settings(
                changed,
                restore_display=restore_slideshow_display,
            )
            self.set_status(
                f"Applied {len(changed)} Adventure setting(s); auto-save scheduled"
                + (" and running slide show updated." if sent_live else ".")
            )
            if changed & {"trackmaps.route_source", "audio.enabled"}:
                self.layout_window()
            if changed & {
                "audio.video_normalization_target_lufs",
                "audio.video_normalization_max_boost_db",
                "audio.video_normalization_true_peak_db",
            }:
                self._refresh_video_normalization_summary()
            if "trackmaps.route_source" in changed:
                route_source = str(self.parameters.get("trackmaps.route_source", "automatic"))
                if route_source == "media":
                    self.workflow_assistant_state["journey_source_confirmed"] = True
                elif route_source in {"automatic", "gpx"}:
                    self.workflow_assistant_state["journey_source_confirmed"] = self._has_existing_gpx_file()
                self.start_async_project_status_refresh("journey source changed")
            if "maps.output_provider" in changed or "maps.credential_id" in changed:
                provider = str(self.parameters.get("maps.output_provider", "osm"))
                credential_id = str(self.parameters.get("maps.credential_id", "default"))
                provider_preference = load_map_provider_preference()
                verified = bool(
                    provider == "osm"
                    or (
                        provider_preference.get("preferred_output_provider") == provider
                        and provider_preference.get("credential_id", "default") == credential_id
                        and provider_preference.get("credential_verified", False)
                    )
                )
                try:
                    save_map_provider_preference(
                        provider,
                        credential_id,
                        credential_verified=verified,
                    )
                except OSError as exc:
                    show_alert("Could not remember the map-provider preference.", str(exc))
        else:
            sent_live = self._send_running_slideshow_settings(
                set(),
                restore_display=restore_slideshow_display,
            )
            self.set_status("Adventure settings unchanged.")
        if sent_live and restore_slideshow_display:
            self.slideshow_restore_after_settings_pending = False
        if self.pending_map_provider_action is not None:
            self.performSelector_withObject_afterDelay_(
                "resumePendingMapProviderAction:", None, 0.0
            )
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host.adoptAdvancedInterfaceParameters_weatherConsent_(
                dict(self.parameters), self.weather_consent
            )
        return True

    def _show_map_provider_settings(self, provider, pending_action=None):
        """Open Map Service settings with an advanced provider preselected."""
        self.pending_map_provider_action = pending_action
        self._show_parameter_editor_section(
            "Map Service",
            draft_overrides={"maps.output_provider": str(provider)},
            show_advanced=True,
        )

    def _ensure_automatic_map_provider(self, pending_action=None):
        """Resolve first-use production-provider setup before starting a worker."""
        provider = str(self.parameters.get("maps.output_provider", "osm")).lower()
        credential_id = str(self.parameters.get("maps.credential_id", "default"))
        preference = load_map_provider_preference()
        if provider == "custom":
            error = validate_custom_xyz_configuration(
                self.parameters.get("maps.custom_url", ""),
                self.parameters.get("maps.custom_attribution", ""),
            )
            if error:
                show_alert("Custom XYZ needs configuration.", error)
                self._show_map_provider_settings("custom", pending_action)
                return False
            validation = validate_custom_xyz_access(
                self.parameters.get("maps.custom_url", ""),
                timeout_seconds=float(self.parameters.get("maps.request_timeout_seconds", 12.0)),
            )
            if not validation.valid:
                show_alert("Custom XYZ could not be validated.", validation.message)
                return False
            try:
                save_map_provider_preference("custom", credential_id, credential_verified=True)
            except OSError as exc:
                show_alert("Could not remember the map-provider preference.", str(exc))
            return True
        if provider == "esri":
            verified = bool(
                preference.get("preferred_output_provider") == "esri"
                and preference.get("credential_verified", False)
            )
            if verified:
                return True
            validation = validate_provider_credential(
                "esri",
                timeout_seconds=float(self.parameters.get("maps.request_timeout_seconds", 12.0)),
            )
            if not validation.valid:
                show_alert("Esri could not be validated.", validation.message)
                return False
            try:
                save_map_provider_preference("esri", credential_id, credential_verified=True)
            except OSError as exc:
                show_alert("Could not remember the map-provider preference.", str(exc))
            return True
        if provider_requires_credential(provider):
            stored_key = read_provider_credential(provider, credential_id)
            key_present = bool(stored_key)
            verified = bool(
                preference.get("preferred_output_provider") == provider
                and preference.get("credential_id", "default") == credential_id
                and preference.get("credential_verified", False)
            )
            if key_present and verified:
                return True
            if key_present:
                validation = validate_provider_credential(
                    provider,
                    stored_key,
                    timeout_seconds=float(self.parameters.get("maps.request_timeout_seconds", 12.0)),
                )
                if validation.valid:
                    try:
                        save_map_provider_preference(
                            provider, credential_id, credential_verified=True
                        )
                    except OSError as exc:
                        show_alert("Could not remember the map-provider preference.", str(exc))
                    return True
                if validation.network_error:
                    show_alert("Map provider could not be verified.", validation.message)
                    return False
        elif (provider == "osm" and preference.get("preferred_output_provider") == "osm"
              and not (getattr(self, "pending_slideshow_after_map_generation", None)
                       or getattr(self, "media_review_map_preparation", None))):
            return True

        preferred = str(preference.get("preferred_output_provider") or provider or "geoapify")
        needs_production = bool(getattr(self, "pending_slideshow_after_map_generation", None)
                                or getattr(self, "media_review_map_preparation", None))
        if needs_production and preferred == "osm":
            preferred = "geoapify"
        result = run_map_provider_setup(
            preferred_provider=preferred,
            credential_id=credential_id,
            timeout_seconds=float(self.parameters.get("maps.request_timeout_seconds", 12.0)),
        )
        action = str(result.get("action", "cancel"))
        if action == "settings":
            self._show_map_provider_settings(result.get("provider", "custom"), pending_action)
            return False
        if action == "cancel":
            self.pending_map_provider_action = None
            if pending_action and pending_action[0] == "automatic_maps":
                self.pending_slideshow_after_map_generation = None
            self.set_status("Map-provider setup cancelled.")
            return False
        selected_provider = str(result.get("provider", provider))
        if needs_production and selected_provider == "osm":
            self.pending_map_provider_action = None
            self.pending_slideshow_after_map_generation = None
            show_alert("Choose a provider for slideshow maps.",
                       "Automatic map preparation requires a download-capable provider. "
                       "Public OSM remains available for interactive viewing.")
            return False
        self.parameters["maps.output_provider"] = selected_provider
        self._sync_legacy_parameter_controls()
        self.mark_dirty(immediate=True)
        if action == "unverified":
            show_alert(
                "Map provider saved but not verified.",
                "The provider must be reachable and the API key must validate before automatic maps can be downloaded.",
            )
            return False
        return True

    def resumePendingMapProviderAction_(self, _payload):
        if getattr(self, "lifecycle_retired", False):
            return
        pending = self.pending_map_provider_action
        self.pending_map_provider_action = None
        if not pending:
            return
        action, payload = pending
        if action == "automatic_maps":
            self.startAutomaticMapGeneration_(payload or [])
        elif action == "control_assets":
            self._start_assistant_control_assets_creation()
        elif action == "manual_maps":
            self._resume_manual_map_provider_action(payload or {})

    def _send_running_slideshow_settings(self, changed_keys, *, restore_display=False):
        """Send changed settings to the active player through its command file."""
        if not slideshow_process_is_running(getattr(self, "slideshow_process", None)):
            return False
        if getattr(self, "slideshow_command_file", None) is None:
            return False
        self.slideshow_command_sequence = max(
            time.time_ns(),
            getattr(self, "slideshow_command_sequence", 0) + 1,
        )
        payload = slideshow_settings_command_payload(
            self.parameters,
            changed_keys,
            self.slideshow_command_sequence,
            restore_display=restore_display,
        )
        if payload is None:
            return False
        try:
            atomic_write_json(self.slideshow_command_file, payload)
        except OSError as exc:
            self.set_status(f"Settings were saved, but could not be sent to the running slide show: {exc}")
            return False
        return True

    def _apply_parameters_from_shared_editor(self, values, _changed):
        return self._apply_parameter_values(values, propagate_to_editor=True)

    def _apply_embedded_editor_parameters(self, editor_values):
        merged = dict(self.parameters)
        merged.update(editor_values)
        return self._apply_parameter_values(merged, propagate_to_editor=False)

    @objc.IBAction
    def showMainHelp_(self, _sender):
        help_text = (
            "myCamino GPS Track Show helps you build one travel slide show from tracks, photos, videos, and maps.\n\n"
            "FREE BETA-TEST SOFTWARE — NO WARRANTY\n"
            "This testing version may still contain bugs. Please report any problem using the prominent Report a Bug button below. Your feedback helps improve myCamino for everyone.\n"
            f"Bug-report page: {BUG_REPORT_URL}\n\n"
            f"Feature-request page: {FEATURE_REQUEST_URL}\n\n"
            "Recommended workflow:\n"
            "1. Choose an Adventure folder. This folder is where all material for this journey is collected.\n"
            "2. Choose an Adventure from the Adventure name menu. In an empty folder, confirm the suggested name to create one. Existing names are protected from accidental typing; click Edit before renaming or copying one, optionally including its GPX, control file, and generated maps.\n"
            "   Moved or copied project folders open their existing Adventures in place. Their saved location is corrected without creating or renaming files. If a folder contains several Adventures, choose which existing one to open. Copying or renaming an Adventure remains a separate explicit action.\n"
            "3. Use the gear beside the myCamino logo to adjust project settings. During a slide show, press s to open Settings directly at Slide Show. Header controls and Time-Lapse options are grouped in their own subsections below thin dividers. Common settings are shown first; Show Advanced Settings reveals technical map, GPX, PDF, location, and server controls. GPX Processing has separate defaults for horizontal smoothing (10 m), point spacing (10 m), elevation smoothing (50 m), horizontal/vertical error (10/20 m), and HDOP/VDOP (20/20); zero disables an individual operation. Statistics, maps, PDFs, and Time-Lapse motion use these settings consistently. Apply updates an active slide show immediately and auto-saves the settings with the Adventure.\n"
            "4. For a new Adventure, confirm a detected GPX file, choose other GPX files, or select No GPX file - use only photos. One detected file is used directly; several detected or selected files are joined in the GPX Editor. Cancelling a chooser leaves the source unconfirmed. The same media-only choice remains visible in the GPX Files section and is saved with the Adventure.\n"
            "5. Accept photos and videos already in the Adventure folder or import more. Existing files are skipped rather than copied again. One retained Adventure Processing window then shows metadata extraction, optional place-name and historical-weather lookup, map generation, and control-file work with phase headings and progress in its title. Historical weather is an explicit opt-in because media coordinates and times are sent to Open-Meteo; Skip omits only the active optional phase.\n"
            "6. Maps automatically creates only missing or outdated maps and always creates Standard and Time-Lapse variants consecutively for each affected stage. Before the first automatic download, choose a hosted provider and store your own API key in macOS Keychain, use Esri or Custom XYZ through Map Service Settings, or defer setup and retain limited public OSM use. Manage Map Provider in Settings reopens this setup. The manual Generate and Update Maps button is mainly for repairs, changed settings, or retried downloads. Completed metadata and maps remain available if a later phase fails or is cancelled.\n"
            "7. If no control file exists, Adventure Processing creates it after successful map generation. If an edited control file already exists, the program asks before opening Update Control File and never replaces it automatically. GPX journeys combine media with measured stages; media-only journeys group located media by date. Missing media GPS can be inferred when its exposure time falls inside exactly one timed GPX track.\n"
            "8. Press Edit to review the slide-show list. You can move, copy, delete, and edit rows, then save the list again. Unsaved table edits are regularly backed up and can be restored after an interruption.\n"
            "9. For later additions or corrections, press Update Control File instead of recreating the complete list. It checks map references, inventories all project media, and finds imported, newly discovered, missing, invalid, legacy, and changed items. The review keeps Add, Metadata, and Move as separate choices. Recommended additions start selected, other unclassified files remain unchecked, and unchecked absent files are remembered as deliberately excluded. Use the filters to reveal excluded files and add them later. Map images themselves are rendered in Map Generation. Choose Other Media deliberately rechecks otherwise current files; changed GPS can trigger a targeted place-name update.\n"
            "11. Audio is optional and new Adventures start with No Audio selected, which disables both music and narration. Use the +/− button to expand or collapse the remembered Audio details. Music uses the fixed audio folder; narration uses the fixed narration folder. Both playlist rows provide Choose, Create, Update, Edit, and folder controls. MUS rows control persistent music transport, PLY rows play a finite music selection and then resume the interrupted title, and NAR rows play finite narration sequences while the visuals continue. Narration can leave music unchanged, reduce it, or fade and pause it through Settings > Audio. Insert CTL rows for slide-show flow and timing. The a key toggles all audio. Normalize Video Audio remains available independently.\n"
            "12. Adventure > Diary Export creates a PDF or editable Word track report with optional map pages. The Advanced Interface also has an Export button near Start.\n"
            "13. Update Metadata can add readable place names and, when selected, historical Open-Meteo weather. Weather is stored in sidecars and reused without repeating EXIF extraction or place lookup. During Time-Lapse the latest reached weather remains visible for up to one media-time hour.\n"
            "14. Press Start to begin at the start, or Continue to choose from up to twenty automatically saved checkpoints. The Continue table shows when playback stopped, the active medium or map, place, media date, and whether the entry is still usable. A checkpoint restores its stage, phase, Time-Lapse progress, and exact background-music title and position when those assets still exist. In Settings, At end chooses a black final slide, one complete replay, or continuous looping; Loop forever is the default and every replay begins with the title slide. The initial style is selected in Settings and defaults to Time-Lapse. During playback, t cycles forward and Shift-t backward through Time-Lapse, Blend, Fade, Switch, Expand, Collage, Quad, and Random.\n"
            "15. In the control-file editor, use the row-type filter or Reset Filter. The Previews popup offers Off, Small, Medium, and Large; thumbnails load progressively without blocking scrolling. Right-click photos or videos to Hide/Unhide them. CAPTION rows label the immediately following medium; FONT rows change following caption and header fonts. Press Choose in Start Slide Show to open this editor, then use Start Slide Show Here at the bottom or in the context menu to launch from an exact row. Jump to Show selects the latest player row and follows playback. While following, selecting one row jumps the running show there; editing a cell or selecting multiple rows stops following.\n"
            "15. Window mode is Automatic by default: one screen uses one slide-show window, while two screens use a separate overview window. Time-Lapse shows the overview by default as a framed image over the track map before each stage, including with a second display, and advances automatically in Auto mode. Settings can disable the extra dual-display inset or make the overview full-screen. Press w during either show to add or remove the separate overview window. Closing only that window continues the show.\n"
            "16. A fresh Start begins with the Adventure title, summary, description, and optional title image over the Tour Overview, followed by the clean overview. Its temporary help hint disappears after five seconds. Press Space or Right/Down to leave the title immediately; otherwise it advances automatically after 30 seconds. Choose the title image below Description; Use First selects the first still image in the control file. Each GPX Stage Map shows a cached min/max elevation profile by default; with a separate map window it remains visible throughout the stage, with a solid red pilgrim dot and a red ring for the displayed medium. Press e to toggle these profiles for the running show. Time-Lapse automatically enlarges media over the route when track-clear placement would be too small; press z to toggle Large Photo and Track-Clear placement for the current stage. In Standard playback, a separate map display uses the Time-Lapse map and follows the timed route by default while photos keep their selected transition; press g to toggle GPS route tracking. Videos hold route motion until they finish. Each one-window stage then continues with its marked Tour Overview and media. Cursor keys move through those phases and across stage boundaries; Command-cursor jumps directly between Stage Maps. Settings can optionally show the marked track map again before every photo or video. Every playback style uses the same shared header content. Settings independently select its stage name, track details, place, clock, statistics, speedometer, and weather. The initial presentation-header style can be Full, Simple, or Off; press c to cycle those styles for the current session. Simple omits weather and speed. A separate logical map display keeps its Full header unless Show header on map display is disabled, and this policy follows the map when displays are swapped. One Header layout applies to photos, Time-Lapse maps, and overview maps. No box and Semi-transparent overlay retain the full screen and align the header to the fitted image edge. Header area is the default; it uses the slideshow Background color and fits the display beneath it while maps retain the full width. Font color also controls the clock, time, and date, and Shadow color defaults to black. The Time-Lapse marker can be a pilgrim, bicycle, car, airplane, or arrow. Selected title fields are packed from the top without empty lines; the first line is larger. Press a to pause or resume background audio.\n\n"
            "Workflow Assistant:\n"
            "- Assistant in the header is enabled for new Adventures and offers a recommended action for the next incomplete step. Return activates the default action.\n"
            "- It guides Project directory, Adventure name, the two explicit GPX or photo-only choices, explicit media acceptance/import, metadata using the visible place-name option, combined control/map creation, and the first slide-show start.\n"
            "- Click the bubble's x or uncheck Assistant to turn it off for the active Adventure. The choice is auto-saved.\n\n"
            "Files and folders you will see:\n"
            "- The Adventure file stores the explicit GPX, slide-show list, generated map family, folder, and other settings.\n"
            "- The GPX track file contains the travel route.\n"
            "- The trackimages folder contains background maps plus companion information used to draw measured routes or media-derived positions and titles at display time. Media-only Adventures contain one map per dated stage and a shared overview.\n"
            "- The slide-show list controls the final order of photos, videos, date headings, maps, optional #MUSIC audio directives, and optional #CONTROL timing/flow directives.\n"
            "- A .playlist file controls music order and names synchronization positions.\n"
            "- Small companion files next to photos, videos, and maps store dates, positions, and place names used by the program.\n\n"
            "The colored marks at the left of each section show whether the minimum required step is complete. "
            "The status lines also warn when maps or track entries need updating."
        )
        if self.main_help_window is None:
            window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                NSMakeRect(180.0, 180.0, 860.0, 520.0),
                NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable,
                NSBackingStoreBuffered,
                False,
            )
            window.setTitle_("myCamino GPS Track Show Help")
            content = window.contentView()
            scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(18.0, 58.0, 824.0, 444.0))
            scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            scroll.setHasVerticalScroller_(True)
            scroll.setHasHorizontalScroller_(False)
            scroll.setBorderType_(1)
            text_view = NSTextView.alloc().initWithFrame_(scroll.bounds())
            text_view.setEditable_(False)
            text_view.setSelectable_(True)
            text_view.setRichText_(False)
            text_view.setFont_(NSFont.systemFontOfSize_(14.0))
            text_view.setString_(help_text)
            scroll.setDocumentView_(text_view)
            content.addSubview_(scroll)
            license_button = self._make_button("License", "showProjectLicense:")
            license_button.setFrame_(NSMakeRect(18.0, 18.0, 100.0, FIELD_HEIGHT))
            content.addSubview_(license_button)
            notices_button = self._make_button(
                "Third-Party Notices", "showThirdPartyNotices:"
            )
            notices_button.setFrame_(NSMakeRect(128.0, 18.0, 170.0, FIELD_HEIGHT))
            content.addSubview_(notices_button)
            source_button = self._make_button("Source Code", "showSourceCodeInfo:")
            source_button.setFrame_(NSMakeRect(303.0, 18.0, 105.0, FIELD_HEIGHT))
            content.addSubview_(source_button)
            bug_button = self._make_button("Report a Bug", "openBugReport:")
            bug_button.setFrame_(NSMakeRect(438.0, 18.0, 120.0, FIELD_HEIGHT))
            content.addSubview_(bug_button)
            feature_button = self._make_button("Request a Feature", "openFeatureRequest:")
            feature_button.setFrame_(NSMakeRect(568.0, 18.0, 150.0, FIELD_HEIGHT))
            content.addSubview_(feature_button)
            close_button = self._make_button("Close", "closeMainHelp:")
            close_button.setFrame_(NSMakeRect(742.0, 18.0, 100.0, FIELD_HEIGHT))
            close_button.setAutoresizingMask_(0)
            content.addSubview_(close_button)
            self.main_help_window = window
        self.main_help_window.makeKeyAndOrderFront_(None)

    @objc.IBAction
    def showQuickStart_(self, _sender):
        from cocoa_help_document import show_help_document
        show_help_document("myCamino Quick Start", "MYCAMINO_QUICK_START.md")

    @objc.IBAction
    def showAbout_(self, _sender):
        show_alert("myCamino", full_version_label())

    @objc.IBAction
    def chooseControlFileMenu_(self, _sender):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            return
        panel = NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(True)
        panel.setCanChooseDirectories_(False)
        panel.setAllowsMultipleSelection_(False)
        panel.setAllowedFileTypes_(["lst"])
        panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(project_dir)))
        if panel.runModal() == NSModalResponseOK and panel.URL() is not None:
            self.current_control_file = Path(str(panel.URL().path())).resolve(strict=False)
            self.control_file_field.setStringValue_(self.current_control_file.name)
            self.mark_dirty(immediate=True)
            self.refresh_control_file_display()

    @objc.IBAction
    def addHistoricalWeatherMenu_(self, _sender):
        self.media_weather_checkbox.setState_(NSControlStateValueOn)
        self.fieldChanged_(self.media_weather_checkbox)
        self.updateMediaMetadata_(None)

    @objc.IBAction
    def toggleAudioMenu_(self, _sender):
        enabled = not bool(self.parameters.get("audio.enabled", False))
        self.no_music_checkbox.setState_(NSControlStateValueOff if enabled else NSControlStateValueOn)
        self.noMusicChanged_(self.no_music_checkbox)

    @objc.IBAction
    def revealControlFileMenu_(self, _sender):
        path = self._control_file_path()
        if path is not None and path.exists():
            NSWorkspace.sharedWorkspace().activateFileViewerSelectingURLs_([
                NSURL.fileURLWithPath_(str(path))
            ])

    @objc.IBAction
    def assignToStage_(self, _sender):
        controller = self.gpx_editor_controller
        if controller is not None and not controller.editor_close_finalized:
            controller.assignToStage_(None)

    @objc.IBAction
    def saveSelectedTracksMenu_(self, _sender):
        controller = self.gpx_editor_controller
        if controller is None:
            self.addAndEditTracks_(None)
            controller = self.gpx_editor_controller
        if controller is not None:
            controller.saveSelectedTracksAs_(None)

    def _show_project_document(self, kind, title):
        window = self.license_document_windows.get(kind)
        if window is not None:
            window.makeKeyAndOrderFront_(None)
            return
        try:
            document = read_license_document(kind)
        except (OSError, ValueError) as exc:
            self.show_alert("Document unavailable", str(exc))
            return
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(240.0, 160.0, 760.0, 600.0),
            NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable,
            NSBackingStoreBuffered,
            False,
        )
        window.setReleasedWhenClosed_(False)
        window.setTitle_(title)
        scroll = NSScrollView.alloc().initWithFrame_(window.contentView().bounds())
        scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        scroll.setHasVerticalScroller_(True)
        scroll.setHasHorizontalScroller_(False)
        text_view = NSTextView.alloc().initWithFrame_(scroll.contentView().bounds())
        text_view.setEditable_(False)
        text_view.setSelectable_(True)
        text_view.setRichText_(False)
        text_view.setFont_(NSFont.userFixedPitchFontOfSize_(12.0))
        text_view.setString_(document)
        scroll.setDocumentView_(text_view)
        window.contentView().addSubview_(scroll)
        self.license_document_windows[kind] = window
        window.makeKeyAndOrderFront_(None)

    @objc.IBAction
    def showProjectLicense_(self, _sender):
        self._show_project_document("license", "myCamino License — GPL-3.0-or-later")

    @objc.IBAction
    def showAppStoreException_(self, _sender):
        self._show_project_document(
            "app_store_exception", "Apple App Store Distribution Exception"
        )

    @objc.IBAction
    def showAppStoreEULA_(self, _sender):
        self._show_project_document("app_store_eula", "Apple App Store EULA — Draft")

    @objc.IBAction
    def showContributorAgreement_(self, _sender):
        self._show_project_document(
            "contributor_agreement", "Contributor License Agreement"
        )

    @objc.IBAction
    def showThirdPartyNotices_(self, _sender):
        self._show_project_document("third_party", "Third-Party Notices")

    @objc.IBAction
    def showSourceCodeInfo_(self, _sender):
        self._show_project_document("source", "Source Code Information")

    @objc.IBAction
    def openBugReport_(self, _sender):
        NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(BUG_REPORT_URL))

    @objc.IBAction
    def openFeatureRequest_(self, _sender):
        NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(FEATURE_REQUEST_URL))

    def show_first_launch_beta_notice(self):
        """Show the beta and warranty warning once for this notice version."""
        defaults = NSUserDefaults.standardUserDefaults()
        if not beta_notice_should_be_shown(defaults.integerForKey_(BETA_NOTICE_PREFERENCE_KEY)):
            return

        alert = NSAlert.alloc().init()
        alert.setMessageText_("Welcome to the free myCamino beta test")
        alert.setInformativeText_(
            "This is beta-test software supplied free of charge and without any warranty. "
            "It may contain bugs. Please report problems so that myCamino can be improved "
            "for everyone. The bug-report link is always available from Help."
        )
        alert.addButtonWithTitle_("Continue")
        alert.addButtonWithTitle_("Report a Bug")
        response = int(alert.runModal())
        defaults.setInteger_forKey_(BETA_NOTICE_VERSION, BETA_NOTICE_PREFERENCE_KEY)
        defaults.synchronize()
        if response == 1001:
            self.openBugReport_(None)

    @objc.IBAction
    def closeMainHelp_(self, _sender):
        if self.main_help_window is not None:
            self.main_help_window.orderOut_(None)

    def _show_scrollable_list(self, title, lines):
        if not lines:
            return
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(180.0, 180.0, 540.0, 360.0),
            NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable,
            NSBackingStoreBuffered,
            False,
        )
        window.setTitle_(title)
        scroll = NSScrollView.alloc().initWithFrame_(window.contentView().bounds())
        scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        scroll.setHasVerticalScroller_(True)
        text_view = NSTextView.alloc().initWithFrame_(window.contentView().bounds())
        text_view.setEditable_(False)
        text_view.setString_("\n".join(lines))
        scroll.setDocumentView_(text_view)
        window.contentView().addSubview_(scroll)
        window.makeKeyAndOrderFront_(None)
        self.skipped_media_windows.append(window)

    def _ensure_geolocations_window(self):
        if self.geolocations_window is not None:
            return
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(220.0, 220.0, 820.0, 260.0),
            NSWindowStyleMaskTitled | NSWindowStyleMaskResizable,
            NSBackingStoreBuffered,
            False,
        )
        window.setTitle_("Create Slide Show Control File")
        content = window.contentView()

        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(16.0, 56.0, 788.0, 188.0))
        scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        scroll.setHasVerticalScroller_(True)
        text_view = NSTextView.alloc().initWithFrame_(scroll.bounds())
        text_view.setEditable_(False)
        text_view.setSelectable_(True)
        text_view.setRichText_(False)
        disable_field_editor_text_checking(text_view)
        scroll.setDocumentView_(text_view)
        content.addSubview_(scroll)

        cancel_button = self._make_button("Cancel", "cancelGeoLocationsRun:")
        cancel_button.setFrame_(NSMakeRect(454.0, 16.0, 110.0, FIELD_HEIGHT))
        cancel_button.setAutoresizingMask_(1)
        content.addSubview_(cancel_button)

        skip_button = self._make_button("Skip", "skipPlaceNameExtraction:")
        skip_button.setFrame_(NSMakeRect(574.0, 16.0, 110.0, FIELD_HEIGHT))
        skip_button.setAutoresizingMask_(1)
        skip_button.setHidden_(True)
        skip_button.setEnabled_(False)
        skip_button.setToolTip_(
            "Skip place-name extraction for this run without changing the Add place names option."
        )
        content.addSubview_(skip_button)

        close_button = self._make_button("Close", "closeGeoLocationsWindow:")
        close_button.setFrame_(NSMakeRect(694.0, 16.0, 110.0, FIELD_HEIGHT))
        close_button.setAutoresizingMask_(1)
        close_button.setEnabled_(False)
        content.addSubview_(close_button)

        delegate = GPSTrackShowGUIGeoLocationsWindowDelegate.alloc().initWithController_(self)
        window.setDelegate_(delegate)
        self.geolocations_window = window
        self.geolocations_text_view = text_view
        self.geolocations_cancel_button = cancel_button
        self.geolocations_skip_button = skip_button
        self.geolocations_close_button = close_button
        self.geolocations_window_delegate = delegate

    def _prepare_geolocations_window(self, title):
        self._ensure_geolocations_window()
        preserve_output = bool(self.preserve_processing_output_next)
        self.preserve_processing_output_next = False
        self.processing_phase_title = str(title)
        self.geolocations_window.setTitle_(str(title))
        if not preserve_output:
            self.geolocations_text_view.setString_("")
        else:
            self.appendGeoLocationsOutputLine_("")
        self.appendGeoLocationsOutputLine_(f"=== {title} ===")
        self.geolocations_running = True
        self.geolocations_skip_place_names = False
        self.geolocations_skip_weather = False
        self.refresh_workflow_assistant()
        self.geolocations_cancel_button.setEnabled_(True)
        if self.geolocations_skip_button is not None:
            self.geolocations_skip_button.setHidden_(True)
            self.geolocations_skip_button.setEnabled_(False)
        if self.geolocations_close_button is not None:
            self.geolocations_close_button.setEnabled_(False)
        self.geolocations_window.makeKeyAndOrderFront_(None)
        NSApp().activateIgnoringOtherApps_(True)

    def _continue_adventure_processing(self, status_text):
        """Finish one phase while retaining the output window for the next."""
        if self.geolocations_skip_button is not None:
            self.geolocations_skip_button.setHidden_(True)
            self.geolocations_skip_button.setEnabled_(False)
        self.appendGeoLocationsOutputLine_(str(status_text))
        self.geolocations_thread = None
        self.geolocations_cancel_event = None
        self.geolocations_mode = None
        self.geolocations_skip_place_names = False
        self.geolocations_skip_weather = False
        self.preserve_processing_output_next = True

    def appendGeoLocationsOutputLine_(self, line):
        if getattr(self, "lifecycle_retired", False):
            return
        if self.geolocations_text_view is None:
            return
        addition = NSAttributedString.alloc().initWithString_(f"{line}\n")
        storage = self.geolocations_text_view.textStorage()
        storage.appendAttributedString_(addition)
        self.geolocations_text_view.scrollRangeToVisible_((storage.length(), 0))

    def _finish_geolocations_run(self, status_text, status_message):
        if getattr(self, "lifecycle_retired", False):
            return
        if self.geolocations_cancel_button is not None:
            self.geolocations_cancel_button.setEnabled_(False)
        if self.geolocations_close_button is not None:
            self.geolocations_close_button.setEnabled_(True)
        if self.geolocations_skip_button is not None:
            self.geolocations_skip_button.setHidden_(True)
            self.geolocations_skip_button.setEnabled_(False)
        self.reset_progress()
        self.set_status(status_message)
        self.appendGeoLocationsOutputLine_(status_text)
        if self.geolocations_window is not None:
            self.geolocations_window.setTitle_("Adventure Processing — Complete")
        self.geolocations_thread = None
        self.geolocations_cancel_event = None
        self.geolocations_running = False
        self.geolocations_mode = None
        self.geolocations_skip_place_names = False
        self.geolocations_skip_weather = False
        self.processing_phase_title = None
        self.refresh_workflow_assistant()

    def setPlaceNameSkipAvailable_(self, available):
        if self.geolocations_skip_button is None:
            return
        enabled = bool(available)
        self.geolocations_skip_button.setHidden_(not enabled)
        self.geolocations_skip_button.setEnabled_(enabled)
        self.geolocations_skip_button.setToolTip_(
            "Skip place-name extraction for this run without changing the Add place names option."
        )

    def setWeatherSkipAvailable_(self, available):
        if self.geolocations_skip_button is None:
            return
        enabled = bool(available)
        self.geolocations_skip_button.setHidden_(not enabled)
        self.geolocations_skip_button.setEnabled_(enabled)
        self.geolocations_skip_button.setToolTip_(
            "Skip historical-weather retrieval for this run without changing the saved option."
        )

    def _historical_weather_options(self):
        access = str(self.parameters.get("weather.access", "free")).strip().casefold()
        credential_id = str(self.parameters.get("weather.credential_id", "default"))
        return WeatherOptions(
            access="customer" if access == "customer" else "free",
            api_key=(
                read_provider_credential("open-meteo", credential_id)
                if access == "customer"
                else ""
            ),
            timeout_seconds=float(self.parameters.get("weather.timeout_seconds", 20.0)),
            minimum_request_interval_seconds=0.2 if access == "customer" else 1.0,
        )

    def _cleanup_geolocations_temp_paths(self):
        for temp_path in list(self.geolocations_temp_paths):
            try:
                Path(temp_path).unlink(missing_ok=True)
            except OSError:
                pass
        self.geolocations_temp_paths = []

    def geoLocationsRunFinished_(self, status_text):
        if getattr(self, "lifecycle_retired", False):
            return
        status = str(status_text)
        mode = self.geolocations_mode
        if status == "place_names_skipped":
            self._cleanup_geolocations_temp_paths()
            self._finish_geolocations_run(
                "Skipped.",
                "Place-name extraction was skipped for now.",
            )
            return
        if status == "cancelled":
            if mode == "places":
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run("Aborted.", "Reverse geolocation cancelled.")
            elif mode == "assistant_metadata":
                self.pending_imported_media_for_control_update = []
                self.assistant_metadata_candidate_paths = []
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run("Aborted.", "Metadata update cancelled.")
            elif mode == "automatic_maps":
                self.automatic_map_pending_imported_paths = []
                self.automatic_map_review_control = False
                self.pending_control_update_offer_after_status = None
                self.pending_slideshow_after_map_generation = None
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run("Aborted.", "Map generation cancelled.")
                self._restore_review_after_map_failure()
            elif mode in {"media_update_analysis", "media_update_commit"}:
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run("Aborted.", "Control-file update cancelled; project files were retained.")
                if mode == "media_update_commit":
                    self.control_update_locked_path = None
                    self._restore_media_update_preview()
                if mode == "media_update_analysis" and self.media_update_analysis_append:
                    self.media_update_pending_plan = None
                    self.media_update_analysis_append = False
                    self.media_update_append_paths = []
                    self.media_browser_mode = "view"
                    if self.geolocations_window is not None:
                        self.geolocations_window.orderOut_(None)
                    self._restore_media_update_preview()
                    self._restore_review_after_map_failure()
            elif mode == "assistant_control_assets":
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run("Aborted.", "Control-file and map creation cancelled.")
            else:
                self._finish_geolocations_run("Aborted.", "Control-file creation cancelled.")
            return
        if status.startswith("error:"):
            if mode == "places":
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run(status, "Reverse geolocation failed.")
            elif mode == "assistant_metadata":
                self.pending_imported_media_for_control_update = []
                self.assistant_metadata_candidate_paths = []
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run(status, "Metadata update failed.")
            elif mode == "automatic_maps":
                self.automatic_map_pending_imported_paths = []
                self.automatic_map_review_control = False
                self.pending_control_update_offer_after_status = None
                self.pending_slideshow_after_map_generation = None
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run(status, "Map generation failed.")
                self._restore_review_after_map_failure()
            elif mode in {"media_update_analysis", "media_update_commit"}:
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run(status, "Control-file update failed; project files were retained.")
                if mode == "media_update_commit":
                    self.control_update_locked_path = None
                    self._restore_media_update_preview()
                if mode == "media_update_analysis" and self.media_update_analysis_append:
                    self.media_update_pending_plan = None
                    self.media_update_analysis_append = False
                    self.media_update_append_paths = []
                    self.media_browser_mode = "view"
                    show_alert("Could not recheck the selected media.", status[6:].strip())
                    if self.geolocations_window is not None:
                        self.geolocations_window.orderOut_(None)
                    self._restore_media_update_preview()
                    self._restore_review_after_map_failure()
            elif mode == "assistant_control_assets":
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run(status, "Control-file and map creation failed.")
            else:
                self._finish_geolocations_run(status, "Control-file creation failed.")
            return
        if status == "control_update_conflict" and mode == "media_update_commit":
            self.control_update_locked_path = None
            if getattr(self.control_file_update_plan, "simplification", None):
                message = "The control file or its timing data changed. Reopen the editor to review the current file."
                self._finish_geolocations_run(message, message)
                self.media_update_plan = self.control_file_update_plan = None
                return
            self._finish_geolocations_run("The control file changed while preparing the update.",
                                         "Control file changed. Checking the reviewed choices again...")
            self._reanalyze_control_update()
            return
        if mode == "media_update_save":
            path = getattr(self, "control_update_locked_path", None)
            self.control_update_locked_path = None
            if status != "success":
                self._finish_geolocations_run(status, "Control-file edits were not saved.")
                self._restore_media_update_preview()
                return
            if path == self.control_table_path:
                self.control_table_file_signature = control_file_signature(path)
                self.control_table_dirty = False
                if self.control_table_recovery_timer is not None:
                    self.control_table_recovery_timer.invalidate()
                    self.control_table_recovery_timer = None
            self._finish_geolocations_run("Saved editor changes.", "Checking the reviewed choices against the saved file...")
            self._reanalyze_control_update()
            return
        if mode == "assistant_metadata":
            metadata_result = getattr(self, "assistant_metadata_result", {}) or {}
            total_count = int(metadata_result.get("total", 0))
            candidate_count = int(metadata_result.get("candidates", 0))
            update_result = metadata_result.get("result")
            refreshed_count = int(
                getattr(update_result, "refreshed_sidecars", 0)
            )
            skipped_count = max(0, total_count - candidate_count)
            gps_inferred = int(getattr(update_result, "gps_inferred", 0))
            gps_refreshed = int(getattr(update_result, "gps_refreshed", 0))
            places_preserved = int(getattr(update_result, "places_preserved", 0))
            requested_places = bool(getattr(self, "assistant_metadata_place_names", False))
            places_skipped = bool(getattr(self, "assistant_metadata_places_skipped", False))
            pending_imported_paths = list(
                getattr(self, "pending_imported_media_for_control_update", [])
            )
            pending_imported_paths = sorted(
                {
                    str(Path(path).resolve(strict=False))
                    for path in (
                        pending_imported_paths
                        + list(getattr(self, "assistant_metadata_candidate_paths", []))
                    )
                }
            )
            self.assistant_metadata_candidate_paths = []
            self.pending_imported_media_for_control_update = []
            self.workflow_assistant_state["metadata_prepared"] = True
            self.workflow_assistant_state["place_names_requested"] = requested_places
            self.workflow_assistant_state["place_names_completed"] = bool(
                not requested_places or not places_skipped
            )
            updated_places = 0
            control_path = self._control_file_path()
            if (
                requested_places
                and not places_skipped
                and control_path is not None
                and control_path.is_file()
            ):
                updated_places = self.update_place_names_from_sidecars(
                    overwrite=False
                ) or 0
                if updated_places:
                    self._save_control_table_changes()
            self.mark_dirty(immediate=True)
            summary = (
                f"Metadata prepared: refreshed {refreshed_count} sidecar(s), "
                f"skipped {skipped_count} current sidecar(s), inferred GPS for "
                f"{gps_inferred} and refreshed inferred GPS for {gps_refreshed} media file(s)."
            )
            if places_preserved:
                summary += f" Preserved {places_preserved} existing place name(s)."
            if requested_places and places_skipped:
                summary += " Place-name extraction was skipped for now."
            elif requested_places:
                place_report = getattr(self, "assistant_metadata_place_report", None)
                looked_up = int(getattr(place_report, "updated", 0))
                already_complete = int(
                    getattr(place_report, "already_complete", 0)
                )
                summary += (
                    f" Looked up {looked_up} place name(s) and kept "
                    f"{already_complete} current place name(s)."
                )
                if updated_places:
                    summary += f" Updated {updated_places} control-file row(s)."
            self.refresh_media_summary()
            self.set_status(summary)
            self._continue_adventure_processing(summary)
            self.refresh_section_status_indicators()
            if (bool(getattr(self, "discovered_media_generate_maps", True))
                    and not (control_path is not None and control_path.is_file())):
                self.performSelector_withObject_afterDelay_(
                    "startAutomaticMapGeneration:",
                    pending_imported_paths,
                    0.0,
                )
            else:
                self.performSelector_withObject_afterDelay_(
                    "finishDiscoveredMediaMetadata:",
                    pending_imported_paths,
                    0.0,
                )
            return
        if mode == "automatic_maps":
            result = getattr(self, "automatic_map_generation_result", {}) or {}
            created_count = int(result.get("created_count", 0))
            failures = list(result.get("failures", []))
            control_review_required = bool(result.get("control_review_required", False))
            resume_slideshow = bool(
                getattr(self, "pending_slideshow_after_map_generation", None)
            ) and not control_review_required
            if control_review_required and self.pending_slideshow_after_map_generation:
                self.pending_slideshow_after_map_generation["awaiting_review"] = True
                if result.get("route_context_repair"):
                    self.pending_slideshow_after_map_generation.update(
                        route_context_repair=True, validated_sources=result.get("validated_sources"))
                if result.get("map_reference_repair"):
                    self.pending_slideshow_after_map_generation.update(
                        map_reference_repair=True, validated_sources=result.get("validated_sources"),
                        original_control_text=result.get("original_control_text"))
            pending_imported_paths = list(
                getattr(self, "automatic_map_pending_imported_paths", [])
            )
            self.automatic_map_pending_imported_paths = []
            summary = f"Map generation checked all stages and created {created_count} map file(s)."
            if control_review_required:
                summary += (" Review Control File Updates to restore missing track entries before starting."
                            if result.get("route_context_repair") else
                            " Review Control File Updates before starting: some authored map references use older filenames.")
            if failures:
                summary += (
                    f" {len(failures)} map operation(s) failed; completed maps were retained."
                )
                self._show_scrollable_list(
                    "Maps Not Created",
                    [
                        f"{item.get('filename', 'Map')}: {item.get('error', 'Unknown error')}"
                        for item in failures
                    ],
                )
            self.set_status(summary)
            self._continue_adventure_processing(summary)
            control_path = self._control_file_path()
            review_existing = bool(
                getattr(self, "automatic_map_review_control", False)
            ) or control_review_required
            self.automatic_map_review_control = False
            self.pending_control_update_offer_after_status = None
            retained_review = getattr(self, "media_review_map_preparation", None)
            if retained_review is not None:
                self._finish_geolocations_run(summary, summary)
                if failures:
                    self.pending_slideshow_after_map_generation = None
                    self._restore_review_after_map_failure()
                else:
                    retained_review["phase"] = "waiting_status"
                    if self.pending_slideshow_after_map_generation:
                        self.pending_slideshow_after_map_generation["awaiting_review"] = True
                self.start_async_project_status_refresh("automatic map generation")
                return
            if resume_slideshow:
                if failures:
                    self.pending_slideshow_after_map_generation = None
                    self._finish_geolocations_run(summary, summary)
                else:
                    self._finish_geolocations_run(summary, summary)
                    self.performSelector_withObject_afterDelay_(
                        "resumeSlideShowAfterMaps:", None, 0.0
                    )
                self.start_async_project_status_refresh("automatic map generation")
                return
            if (
                not failures
                and control_path is not None
                and control_path.is_file()
                and review_existing
            ):
                # The map job has changed files that the cached project status
                # describes. Defer the review until the fresh status has been
                # installed, otherwise a current summary is reported as stale.
                self.pending_control_update_offer_after_status = list(
                    pending_imported_paths
                )
            self.start_async_project_status_refresh("automatic map generation")
            if not failures and control_path is not None:
                if not control_path.is_file():
                    self.assistant_control_skip_maps = True
                    self.performSelector_withObject_afterDelay_(
                        "startControlCreationAfterMaps:",
                        None,
                        0.0,
                    )
                elif review_existing:
                    # applyAsyncProjectStatus_ opens the confirmation after the
                    # newly generated maps and summary have been rechecked.
                    pass
                else:
                    self._finish_geolocations_run(summary, summary)
            else:
                self._finish_geolocations_run(summary, summary)
            return
        if mode == "assistant_control_assets":
            failures = list(getattr(self, "assistant_control_map_failures", []))
            control_path = self._control_file_path()
            if not failures and control_path is not None and control_path.is_file():
                self.load_slideshow_control_file(control_path, force_reload=True)
                try:
                    control_text = control_path.read_text(encoding="utf-8")
                    self._sync_control_media_inventory(
                        control_path,
                        self.control_table_rows,
                        control_text=control_text,
                    )
                except OSError as exc:
                    self.appendGeoLocationsOutputLine_(
                        f"Could not initialize the control-media inventory: {exc}"
                    )
                if self.workflow_assistant_state.get("place_names_requested", False):
                    updated_places = self.update_place_names_from_sidecars(
                        overwrite=False
                    )
                    if updated_places:
                        self._save_control_table_changes()
                self._refresh_project_file_menus()
            if failures:
                lines = [f"{item.get('filename')}: {item.get('error')}" for item in failures]
                self._show_scrollable_list("Maps Not Created", lines)
                summary = (
                    f"The control file was not installed because {len(failures)} required "
                    "map operation(s) failed. Choose a map provider or retry Generate and Update Maps."
                )
            else:
                summary = "Created the control file, overview, and both map variants."
            if bool(getattr(self, "assistant_control_places_skipped", False)):
                summary += " Place-name extraction was skipped for now."
            if not failures:
                self.mark_dirty(immediate=True)
            self._finish_geolocations_run(summary, summary)
            self.start_async_project_status_refresh("guided control and maps creation")
            host = getattr(self, "adventure_map_host", None)
            if host is not None:
                host.controlAssetsCreationDidFinish_success_(
                    not failures and control_path is not None and control_path.is_file()
                )
            return
        if mode == "media_update_analysis":
            appended_analysis = bool(self.media_update_analysis_append)
            appended_paths = list(self.media_update_append_paths)
            self.media_update_analysis_append = False
            self.media_update_append_paths = []
            if appended_analysis:
                self.media_browser_mode = "view"
            self.control_file_update_plan = self.media_update_pending_plan
            self.media_update_pending_plan = None
            self.media_update_plan = (
                self.control_file_update_plan.media
                if self.control_file_update_plan is not None else None
            )
            item_count = len(self.media_update_plan.items) if self.media_update_plan is not None else 0
            warning_count = len(self.media_update_plan.warnings) if self.media_update_plan is not None else 0
            map_count = (
                self.control_file_update_plan.track_maps.change_count
                if self.control_file_update_plan is not None else 0
            )
            self._finish_geolocations_run(
                f"Analysis complete: {map_count} Track Map reference change(s), "
                f"{item_count} media file(s), {warning_count} warning(s).",
                f"Analyzed the control file: {map_count} Track Map reference change(s), "
                f"{item_count} media update(s).",
            )
            if self.geolocations_window is not None:
                self.geolocations_window.orderOut_(None)
            review = getattr(self, "media_review_map_preparation", None)
            if appended_analysis and review is not None and review.get("phase") == "reanalyzing":
                self._finish_review_map_preparation()
                return
            if item_count == 0 and map_count == 0 and not getattr(self.control_file_update_plan, "redundant_date_rows", ()):
                track_plan = self.control_file_update_plan.track_maps if self.control_file_update_plan else None
                if track_plan and track_plan.warning and "No slide show control file" not in track_plan.warning:
                    self.show_media_update_preview()
                    return
                self._show_no_control_file_updates()
                return
            if appended_analysis:
                self.show_media_update_preview(select_paths=appended_paths)
                return
            waiting_request = getattr(self, "pending_slideshow_after_map_generation", None)
            if (not control_file_update_requires_review(self.control_file_update_plan)
                    and not (waiting_request and waiting_request.get("awaiting_review"))):
                self._start_control_file_update_commit(
                    update_places=bool(
                        self.parameters.get("locations.add_place_names", True)
                    )
                    and any(
                        item.apply_update and item.place_update_recommended
                        for item in self.media_update_plan.items
                    )
                )
                return
            self.show_media_update_preview()
            return
        if mode == "media_update_commit":
            combined_result = self.control_file_update_result
            result = combined_result.media if combined_result is not None else None
            self.control_update_locked_path = None
            plan = getattr(self, "control_file_update_plan", None)
            simplification = getattr(plan, "simplification", None)
            if simplification:
                model = self.committed_control_rows
                self._install_committed_control_rows(retained_rows=simplification.retained_rows)
                if model is not None and model[1] is not None:
                    old_history = self.slideshow_resume_history
                    source = (str(model[0]), *plan.media.control_signature)
                    self.slideshow_resume_history = rebase_simplified_control_history(
                        old_history, simplification, source, model[1])
                    if self.slideshow_resume_history != old_history:
                        self._update_slideshow_continue_button()
                        self.mark_dirty()
                self.media_update_plan = self.control_file_update_plan = None
                self.start_async_project_status_refresh("control-file simplification")
                message = "Control file simplified. No maps or media were regenerated."
                self._finish_geolocations_run(message, message)
                return
            self._install_committed_control_rows()
            if result is None:
                summary = "Control-file update completed."
            else:
                summary = (
                    f"Track Map references: added {combined_result.map_entries_added}, "
                    f"replaced {combined_result.map_entries_replaced}, "
                    f"reordered {combined_result.map_entries_reordered}, "
                    f"removed {combined_result.map_entries_removed}; "
                    f"updated {result.refreshed_sidecars} sidecar(s); added {result.rows_added}, "
                    f"updated {result.rows_updated}, moved {result.rows_moved} control row(s); "
                    f"regenerated {result.media_maps_regenerated} media map(s); "
                    f"inferred GPS for {result.gps_inferred}, refreshed inferred GPS for "
                    f"{result.gps_refreshed}; preserved {result.places_preserved} and "
                    f"updated {result.places_updated} place name(s); inventory records "
                    f"{result.inventory_included} included and "
                    f"{result.inventory_excluded} excluded media file(s)."
                )
                if result.control_rows_pending:
                    summary += f" {result.control_rows_pending} control row(s) still need manual review."
                if combined_result.date_rows_removed:
                    summary += f" Removed {combined_result.date_rows_removed} redundant date row(s)."
                if self.media_update_plan is not None and self.media_update_plan.control_file is None:
                    summary += " No control file exists yet; use Create to build the initial slide-show list."
            self.start_async_project_status_refresh("control-file update")
            self._finish_geolocations_run(summary, summary)
            if combined_result is not None and combined_result.date_rows_removed:
                # The review still contains the original row indexes. Rebase
                # its other choices before allowing any further update.
                self._reanalyze_control_update()
                return
            request = getattr(self, "pending_slideshow_after_map_generation", None)
            if request and request.get("awaiting_review"):
                old_text = request.pop("original_control_text", None)
                if old_text and (path := self._control_file_path()) is not None:
                    position = request.get("transient_resume_position")
                    if position is None and request.get("continue_previous"):
                        sources = request.get("validated_sources")
                        signature = sources[1] if sources else None
                        position = next((checkpoint for checkpoint in getattr(self, "slideshow_resume_history", ())
                                         if checkpoint_matches_review_source(checkpoint, signature)),
                                        None)
                    if position is not None:
                        try:
                            rebased = rebase_map_review_checkpoint(position, old_text, path)
                        except OSError:
                            rebased = None
                        if rebased is None:
                            self.pending_slideshow_after_map_generation = None
                            show_alert("Choose a new slideshow start position.",
                                       "The reviewed control-file changes moved or removed the original start row.")
                            return
                        request["transient_resume_position"] = rebased
                self.performSelector_withObject_afterDelay_("resumeSlideShowAfterMaps:", None, 0.0)
            return
        if mode == "places":
            overwrite = bool(getattr(self, "geolocations_places_overwrite", False))
            control_path = self._control_file_path()
            if control_path is None or not control_path.is_file():
                self.assistant_place_names_pending_save = False
                self.workflow_assistant_state["place_names_requested"] = True
                self.workflow_assistant_state["place_names_completed"] = True
                self.mark_dirty(immediate=True)
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run(
                    "Finished. Place names were stored in media metadata.",
                    "Reverse geolocation finished; a future control file will use the stored place names.",
                )
                return
            updated_count = self.update_place_names_from_sidecars(overwrite=overwrite)
            if updated_count is None:
                self._cleanup_geolocations_temp_paths()
                self._finish_geolocations_run(
                    "Finished, but the control table could not be updated.",
                    "Reverse geolocation finished, but updating the control table failed.",
                )
                return
            if updated_count > 0:
                self.assistant_place_names_pending_save = True
            else:
                self.assistant_place_names_pending_save = False
                self.workflow_assistant_state["place_names_completed"] = True
                self.mark_dirty(immediate=True)
            self._cleanup_geolocations_temp_paths()
            self._finish_geolocations_run(
                f"Finished. Updated {updated_count} place name(s) in the table.",
                f"Reverse geolocation finished; updated {updated_count} place name(s). Save the control table to keep them.",
            )
            return
        if self.geolocations_result_path is not None:
            self.mark_dirty()
            self.load_slideshow_control_file(self.geolocations_result_path)
            try:
                control_text = Path(self.geolocations_result_path).read_text(
                    encoding="utf-8"
                )
                self._sync_control_media_inventory(
                    self.geolocations_result_path,
                    self.control_table_rows,
                    control_text=control_text,
                )
            except OSError as exc:
                self.appendGeoLocationsOutputLine_(
                    f"Could not initialize the control-media inventory: {exc}"
                )
            self._refresh_project_file_menus()
        self._finish_geolocations_run("Finished.", f"Created slide show control file {self.geolocations_result_path}")

    @objc.IBAction
    def cancelGeoLocationsRun_(self, _sender):
        if not self.geolocations_running or self.geolocations_thread is None:
            if self.geolocations_cancel_button is not None:
                self.geolocations_cancel_button.setEnabled_(False)
            return
        if self.geolocations_cancel_event is not None:
            self.geolocations_cancel_event.set()
            if self.geolocations_cancel_button is not None:
                self.geolocations_cancel_button.setEnabled_(False)
            if self.geolocations_mode == "places":
                self.set_status("Cancelling reverse geolocation...")
            elif self.geolocations_mode in {"media_update_analysis", "media_update_commit", "media_update_save"}:
                self.set_status("Cancelling control-file update...")
            elif self.geolocations_mode == "video_normalization":
                self.set_status("Cancelling video-audio normalization...")
            else:
                self.set_status("Cancelling control-file creation...")

    @objc.IBAction
    def skipPlaceNameExtraction_(self, _sender):
        if not self.geolocations_running or self.geolocations_cancel_event is None:
            return
        if self.geolocations_mode in {"assistant_weather", "control_assets_weather"}:
            self.geolocations_skip_weather = True
        else:
            self.geolocations_skip_place_names = True
        self.geolocations_cancel_event.set()
        if self.geolocations_skip_button is not None:
            self.geolocations_skip_button.setEnabled_(False)
        self.set_status(
            "Skipping historical weather..."
            if self.geolocations_skip_weather
            else "Skipping place-name extraction..."
        )

    @objc.IBAction
    def closeGeoLocationsWindow_(self, _sender):
        if self.geolocations_running and self.geolocations_thread is not None:
            show_alert("Operation still running.", "Press Cancel first if you want to stop the operation.")
            return
        if self.geolocations_window is not None:
            self.geolocations_window.orderOut_(None)

    def _make_icon_button(self, image_name, fallback_title, action):
        button = make_liquid_glass_button(NSMakeRect(0, 0, FIELD_HEIGHT, FIELD_HEIGHT))
        image_names = image_name if isinstance(image_name, (list, tuple)) else [image_name]
        image = None
        for candidate in image_names:
            if str(candidate).startswith("sf:") and hasattr(NSImage, "imageWithSystemSymbolName_accessibilityDescription_"):
                image = NSImage.imageWithSystemSymbolName_accessibilityDescription_(
                    str(candidate)[3:],
                    fallback_title,
                )
            else:
                image = NSImage.imageNamed_(candidate)
            if image is not None:
                break
        if image is not None:
            button.setImage_(image)
            button.setImagePosition_(2)
            button.setTitle_("")
        else:
            button.setTitle_(fallback_title)
        button.setTarget_(self)
        button.setAction_(action)
        button.setToolTip_(fallback_title)
        return apply_liquid_glass_button_style(button, compact=True)

    def _ensure_parameter_window(self):
        if self.parameter_window is not None:
            return
        rect = NSMakeRect(180.0, 100.0, 900.0, 680.0)
        style = (
            NSWindowStyleMaskTitled
            | NSWindowStyleMaskClosable
            | NSWindowStyleMaskMiniaturizable
            | NSWindowStyleMaskResizable
        )
        self.parameter_window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect,
            style,
            NSBackingStoreBuffered,
            False,
        )
        self.parameter_window.setTitle_("Adventure Settings")
        self.parameter_window.setMinSize_((760.0, 540.0))
        self.parameter_window_delegate = GPSTrackShowGUIParameterWindowDelegate.alloc().initWithController_(self)
        self.parameter_window.setDelegate_(self.parameter_window_delegate)
        content = self.parameter_window.contentView()

        self.parameter_section_buttons = []
        for index, section in enumerate(SECTION_ORDER):
            button = self._make_button(section, "selectParameterSection:")
            button.setTag_(7000 + index)
            button.setToolTip_(f"Show {section} settings.")
            content.addSubview_(button)
            self.parameter_section_buttons.append(button)

        self.parameter_form_scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(0, 0, 100, 100))
        self.parameter_form_scroll.setHasVerticalScroller_(True)
        self.parameter_form_scroll.setHasHorizontalScroller_(False)
        self.parameter_form_scroll.setBorderType_(1)
        content.addSubview_(self.parameter_form_scroll)

        self.parameter_advanced_checkbox = self._make_checkbox("Show Advanced Settings", "toggleAdvancedParameters:")
        content.addSubview_(self.parameter_advanced_checkbox)
        self.parameter_error_label = self._make_label("", size=11.0)
        self.parameter_error_label.setTextColor_(NSColor.systemRedColor())
        content.addSubview_(self.parameter_error_label)
        self.parameter_reset_all_button = self._make_button("Reset All", "resetAllParameters:")
        self.parameter_cancel_button = self._make_button("Cancel", "cancelParameterEditor:")
        self.parameter_apply_button = self._make_button("Apply", "applyParameterEditor:")
        content.addSubview_(self.parameter_reset_all_button)
        content.addSubview_(self.parameter_cancel_button)
        content.addSubview_(self.parameter_apply_button)
        self.layoutParameterWindow()

    def layoutParameterWindow(self):
        if self.parameter_window is None:
            return
        bounds = self.parameter_window.contentView().bounds()
        width, height = float(bounds.size.width), float(bounds.size.height)
        sidebar_width = 178.0
        footer_height = 70.0
        top_padding = 16.0
        section_height = 34.0
        for index, button in enumerate(self.parameter_section_buttons):
            button.setFrame_(
                NSMakeRect(
                    14.0,
                    height - top_padding - (index + 1) * section_height,
                    sidebar_width - 28.0,
                    28.0,
                )
            )
        form_x = sidebar_width
        self.parameter_form_scroll.setFrame_(
            NSMakeRect(form_x, footer_height, max(420.0, width - form_x - 14.0), max(300.0, height - footer_height - 14.0))
        )
        self.parameter_advanced_checkbox.setFrame_(NSMakeRect(18.0, 40.0, sidebar_width - 24.0, 24.0))
        self.parameter_reset_all_button.setFrame_(NSMakeRect(18.0, 8.0, 110.0, 28.0))
        self.parameter_apply_button.setFrame_(NSMakeRect(width - 116.0, 18.0, 100.0, 30.0))
        self.parameter_cancel_button.setFrame_(NSMakeRect(width - 226.0, 18.0, 100.0, 30.0))
        self.parameter_error_label.setFrame_(NSMakeRect(form_x + 12.0, 20.0, max(220.0, width - form_x - 250.0), 24.0))
        if self.parameter_form_view is not None:
            self._capture_parameter_controls(update_error=False)
            self._render_parameter_section()

    def _parameter_color(self, value):
        text = str(value).strip().lower()
        named = {
            "black": NSColor.blackColor(),
            "white": NSColor.whiteColor(),
            "red": NSColor.redColor(),
            "blue": NSColor.blueColor(),
            "green": NSColor.greenColor(),
            "yellow": NSColor.yellowColor(),
            "gray": NSColor.grayColor(),
            "grey": NSColor.grayColor(),
            "orange": NSColor.orangeColor(),
            "cyan": NSColor.cyanColor(),
            "magenta": NSColor.magentaColor(),
        }
        if text in named:
            return named[text]
        if re.fullmatch(r"#[0-9a-f]{6}", text):
            return NSColor.colorWithSRGBRed_green_blue_alpha_(
                int(text[1:3], 16) / 255.0,
                int(text[3:5], 16) / 255.0,
                int(text[5:7], 16) / 255.0,
                1.0,
            )
        return NSColor.blackColor()

    def _parameter_color_text(self, color):
        converted = color.colorUsingColorSpace_(NSColorSpace.sRGBColorSpace()) if color is not None else None
        if converted is None:
            return "#000000"
        return "#{:02X}{:02X}{:02X}".format(
            round(float(converted.redComponent()) * 255.0),
            round(float(converted.greenComponent()) * 255.0),
            round(float(converted.blueComponent()) * 255.0),
        )

    def _display_parameter_value(self, spec, value):
        if spec.value_type == "fraction":
            return f"{float(value) * 100.0:g}"
        return str(value)

    def _parameter_stepper_values(self, spec, value):
        scale = 100.0 if spec.value_type == "fraction" else 1.0
        displayed = float(value) * scale
        minimum = float(spec.minimum) * scale if spec.minimum is not None else -1.0e9
        maximum = float(spec.maximum) * scale if spec.maximum is not None else 1.0e9
        if spec.value_type in {"int", "fraction"}:
            increment = 1.0
        else:
            increment = 0.1 if max(abs(displayed), 1.0) < 10.0 else 1.0
        return displayed, minimum, maximum, increment

    def _render_parameter_section(self):
        if self.parameter_form_scroll is None:
            return
        specs = visible_specs_for_section(
            self.parameter_current_section,
            self.parameter_draft,
            self.parameter_show_advanced,
        )
        visible_height = max(300.0, float(self.parameter_form_scroll.contentSize().height))
        row_height = 64.0
        subsection_count = sum(
            1
            for index, spec in enumerate(specs)
            if spec.subsection
            and (index == 0 or specs[index - 1].subsection != spec.subsection)
        )
        subsection_height = 38.0
        document_height = max(
            visible_height,
            24.0 + row_height * len(specs) + subsection_height * subsection_count,
        )
        document_width = max(520.0, float(self.parameter_form_scroll.contentSize().width))
        form_view = NSView.alloc().initWithFrame_(NSMakeRect(0, 0, document_width, document_height))
        self.parameter_controls = {}
        self.parameter_steppers = {}
        self.parameter_tag_to_key = {}
        cursor_y = document_height - 18.0
        previous_subsection = ""
        for row, spec in enumerate(specs):
            if spec.subsection and spec.subsection != previous_subsection:
                cursor_y -= subsection_height
                separator = NSBox.alloc().initWithFrame_(
                    NSMakeRect(16.0, cursor_y + 30.0, max(100.0, document_width - 32.0), 1.0)
                )
                separator.setBoxType_(NSBoxSeparator)
                form_view.addSubview_(separator)
                subsection_label = self._make_label(spec.subsection, size=12.0, bold=True)
                subsection_label.setTextColor_(NSColor.secondaryLabelColor())
                subsection_label.setFrame_(NSMakeRect(16.0, cursor_y + 5.0, 240.0, 20.0))
                form_view.addSubview_(subsection_label)
            previous_subsection = spec.subsection
            cursor_y -= row_height
            y = cursor_y
            label = self._make_label(spec.label, size=13.0, bold=True)
            label.setFrame_(NSMakeRect(16.0, y + 34.0, 215.0, 20.0))
            label.setToolTip_(spec.help_text)
            form_view.addSubview_(label)
            help_label = self._make_label(spec.help_text, size=10.5)
            help_label.setTextColor_(NSColor.secondaryLabelColor())
            help_label.setFrame_(NSMakeRect(16.0, y + 6.0, max(220.0, document_width - 72.0), 28.0))
            help_label.setToolTip_(spec.help_text)
            form_view.addSubview_(help_label)

            tag = 8000 + row
            value = self.parameter_draft.get(spec.key, spec.default)
            control_x = min(245.0, max(220.0, document_width * 0.42))
            is_numeric = spec.value_type in {"int", "float", "fraction"}
            reset_x = document_width - 36.0
            stepper_x = reset_x - 26.0 if is_numeric else reset_x
            unit_width = 42.0 if spec.unit else 0.0
            unit_x = stepper_x - unit_width - (6.0 if spec.unit else 0.0)
            control_right = (unit_x if spec.unit else stepper_x) - 8.0
            control_width = max(110.0, control_right - control_x)
            if spec.value_type == "bool":
                control = self._make_checkbox("", "parameterValueChanged:")
                control.setState_(NSControlStateValueOn if bool(value) else NSControlStateValueOff)
            elif spec.value_type == "choice":
                control = NSPopUpButton.alloc().initWithFrame_(NSMakeRect(0, 0, control_width, 26.0))
                control.addItemsWithTitles_([label_text for _stored, label_text in spec.choices])
                selected_index = next((index for index, item in enumerate(spec.choices) if item[0] == value), 0)
                control.selectItemAtIndex_(selected_index)
                control.setTarget_(self)
                control.setAction_("parameterValueChanged:")
            elif spec.value_type == "color":
                control = NSColorWell.alloc().initWithFrame_(NSMakeRect(0, 0, min(90.0, control_width), 26.0))
                control.setColor_(self._parameter_color(value))
                control.setTarget_(self)
                control.setAction_("parameterValueChanged:")
            else:
                control = self._make_text_field("")
                control.setStringValue_(self._display_parameter_value(spec, value))
                control.setDelegate_(self)
                control.setTarget_(self)
                control.setAction_("parameterValueChanged:")
            control.setTag_(tag)
            control.setFrame_(NSMakeRect(control_x, y + 31.0, control_width, 27.0))
            control.setToolTip_(spec.help_text)
            form_view.addSubview_(control)
            self.parameter_controls[spec.key] = control
            self.parameter_tag_to_key[tag] = spec.key

            if spec.unit:
                unit = self._make_label(spec.unit, size=11.0)
                unit.setFrame_(NSMakeRect(unit_x, y + 35.0, unit_width, 18.0))
                form_view.addSubview_(unit)
            if is_numeric:
                displayed, minimum, maximum, increment = self._parameter_stepper_values(spec, value)
                stepper = NSStepper.alloc().initWithFrame_(NSMakeRect(stepper_x, y + 31.0, 20.0, 27.0))
                stepper.setMinValue_(minimum)
                stepper.setMaxValue_(maximum)
                stepper.setIncrement_(increment)
                stepper.setDoubleValue_(displayed)
                stepper.setValueWraps_(False)
                stepper.setAutorepeat_(True)
                stepper.setTarget_(self)
                stepper.setAction_("parameterStepperChanged:")
                stepper.setTag_(tag)
                stepper.setToolTip_(f"Increase or decrease {spec.label}.")
                form_view.addSubview_(stepper)
                self.parameter_steppers[spec.key] = stepper
            reset = self._make_icon_button(["sf:arrow.counterclockwise", "NSRefreshTemplate"], "Reset", "resetParameter:")
            reset.setTag_(tag)
            reset.setFrame_(NSMakeRect(reset_x, y + 31.0, 26.0, 26.0))
            reset.setToolTip_(f"Reset {spec.label} to {spec.default}.")
            form_view.addSubview_(reset)

        self.parameter_form_view = form_view
        self.parameter_form_scroll.setDocumentView_(form_view)
        key_views = list(self.parameter_controls.values())
        for current, following in zip(key_views, key_views[1:]):
            current.setNextKeyView_(following)
        if key_views:
            key_views[-1].setNextKeyView_(self.parameter_advanced_checkbox)
            self.parameter_advanced_checkbox.setNextKeyView_(self.parameter_cancel_button)
            self.parameter_cancel_button.setNextKeyView_(self.parameter_apply_button)
            self.parameter_apply_button.setNextKeyView_(key_views[0])
        for index, button in enumerate(self.parameter_section_buttons):
            button.setEnabled_(SECTION_ORDER[index] != self.parameter_current_section)
        self._validate_parameter_draft()

    def _control_parameter_value(self, spec, control):
        if spec.value_type == "bool":
            raw = control.state() == NSControlStateValueOn
        elif spec.value_type == "choice":
            index = int(control.indexOfSelectedItem())
            raw = spec.choices[index][0]
        elif spec.value_type == "color":
            raw = self._parameter_color_text(control.color())
        else:
            raw = str(control.stringValue())
        return normalize_parameter_value(spec, raw)

    def _capture_parameter_controls(self, update_error=True):
        field_errors = {}
        for key, control in self.parameter_controls.items():
            spec = SPECS_BY_KEY[key]
            try:
                self.parameter_draft[key] = self._control_parameter_value(spec, control)
                stepper = self.parameter_steppers.get(key)
                if stepper is not None:
                    displayed, _minimum, _maximum, _increment = self._parameter_stepper_values(
                        spec, self.parameter_draft[key]
                    )
                    stepper.setDoubleValue_(displayed)
            except (TypeError, ValueError) as exc:
                field_errors[key] = str(exc)
        if update_error:
            self._validate_parameter_draft(field_errors)
        return field_errors

    def _validate_parameter_draft(self, field_errors=None):
        errors = dict(field_errors or {})
        if not errors:
            errors.update(validate_parameters(self.parameter_draft))
        if self.parameter_apply_button is not None:
            self.parameter_apply_button.setEnabled_(not errors)
        if self.parameter_error_label is not None:
            if errors:
                key, message = next(iter(errors.items()))
                label = SPECS_BY_KEY[key].label if key in SPECS_BY_KEY else key
                self.parameter_error_label.setStringValue_(f"{label}: {message}")
            else:
                self.parameter_error_label.setStringValue_("")
        return errors

    @objc.IBAction
    def showParameterEditor_(self, _sender):
        self._show_parameter_editor_section()

    @objc.IBAction
    def showMediaSettingsMenu_(self, _sender):
        self._show_parameter_editor_section("Locations")

    @objc.IBAction
    def showMapSettingsMenu_(self, _sender):
        self._show_parameter_editor_section("Map Generation")

    @objc.IBAction
    def showAudioSettingsMenu_(self, _sender):
        self._show_parameter_editor_section("Audio")

    @objc.IBAction
    def showSlideShowSettingsMenu_(self, _sender):
        self._show_parameter_editor_section("Slide Show")

    @objc.IBAction
    def showAdventureProperties_(self, _sender):
        self.window.makeKeyAndOrderFront_(None)
        self.description_scroll.scrollRectToVisible_(self.description_scroll.bounds())
        self.window.makeFirstResponder_(self.description_text)

    def validateMenuItem_(self, item):
        action = str(item.action() or "")
        has_project = self.current_project_dir is not None
        control_path = self._control_file_path() if has_project else None
        if action == "toggleAudioMenu:":
            item.setState_(
                NSControlStateValueOn
                if bool(self.parameters.get("audio.enabled", False))
                else NSControlStateValueOff
            )
        if action in {
            "selectGPXFile:", "addAndEditTracks:", "createTracksFromPhotos:",
            "importMediaFiles:", "viewMediaFiles:", "editMediaFiles:",
            "getPlaceNames:", "addHistoricalWeatherMenu:", "updateMediaMetadata:",
            "makePlots:", "viewPlots:", "editPlots:", "chooseControlFileMenu:",
            "createControlFile:", "toggleAudioMenu:", "chooseMusicPlaylist:",
            "createMusicPlaylist:", "updateMusicPlaylist:", "editMusicPlaylist:",
            "openMusicFolder:", "chooseNarrationPlaylist:",
            "createNarrationPlaylist:", "updateNarrationPlaylist:",
            "editNarrationPlaylist:", "openNarrationFolder:",
            "normalizeVideoAudio:", "startSelectedSlideShow:",
            "continueSelectedSlideShow:", "exportPdfSummary:",
        }:
            return has_project
        if action in {"editControlFile:", "updateControlFile:", "revealControlFileMenu:"}:
            return bool(control_path is not None and control_path.is_file())
        if action == "cancelMakePlots:":
            return bool(not self.gpx_cancel_plots_button.isHidden())
        if action == "saveSelectedTracksMenu:":
            return bool(
                self.gpx_editor_controller is not None
                and self.gpx_editor_controller.selected_tracks()
            )
        if action == "assignToStage:":
            controller = self.gpx_editor_controller
            return bool(controller is not None and not controller.editor_close_finalized
                        and controller.can_assign_to_stage())
        return True

    @objc.python_method
    def window_status_for_window(self, window):
        if bool(window.isKeyWindow()):
            states = ["Active"]
        elif bool(window.isMiniaturized()):
            states = ["Minimized"]
        elif not bool(window.isVisible()):
            states = ["Hidden"]
        else:
            states = ["Visible"]
        if window is self.window and self.project_dirty:
            states.append("Unsaved")
        if window is self.window and self._assistant_operation_active():
            states.append("Processing")
        if window is self.window and slideshow_process_is_running(self.slideshow_process):
            states.append("Slide Show Running")
        return ", ".join(states)

    def _show_parameter_editor_section(self, section=None, *, draft_overrides=None, show_advanced=None):
        """Open Adventure Settings, optionally selecting one section."""
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            return host.open_shared_settings(section, draft_overrides=draft_overrides, show_advanced=show_advanced)
        if self.parameter_editor_controller is None:
            self.parameter_editor_controller = CocoaParameterEditor.alloc().init()
            self.parameter_editor_controller.configure(
                title="Adventure Settings",
                sections=SECTION_ORDER,
                values=self.parameters,
                apply_callback=self._apply_parameters_from_shared_editor,
                manage_map_provider_callback=self._manage_map_provider_from_settings,
                cancel_callback=self._parameter_editor_cancelled,
            )
        elif not self.parameter_editor_controller.window.isVisible():
            self.parameter_editor_controller.update_values(self.parameters)
        else:
            self.parameter_editor_controller._capture_controls()
        if section in SECTION_ORDER:
            self.parameter_editor_controller.current_section = section
        if show_advanced is not None:
            self.parameter_editor_controller.show_advanced = bool(show_advanced)
        self.parameter_editor_controller.show()
        if draft_overrides:
            self.parameter_editor_controller.draft.update(draft_overrides)
            self.parameter_editor_controller._render_section()

    def _manage_map_provider_from_settings(self, draft):
        credential_id = str(draft.get("maps.credential_id", "default"))
        key = draft.get("_provider_setting", "maps.output_provider")
        preferred = draft.get(key, "osm")
        if preferred == "output":
            preferred = draft.get("maps.output_provider", "osm")
        result = run_map_provider_setup(
            preferred_provider=str(preferred),
            credential_id=credential_id,
            timeout_seconds=float(draft.get("maps.request_timeout_seconds", 12.0)),
            remember_output_provider=key == "maps.output_provider",
        )
        action = str(result.get("action", "cancel"))
        if action == "cancel":
            return None
        provider = str(result.get("provider", preferred))
        if action == "settings" and provider == "custom":
            self.parameter_editor_controller.show_advanced = True
        return {key: provider}

    def _parameter_editor_cancelled(self):
        if self.pending_map_provider_action is not None:
            action = self.pending_map_provider_action[0]
            self.pending_map_provider_action = None
            if self.pending_slideshow_after_map_generation is not None:
                self.pending_slideshow_after_map_generation = None
                self.set_status("Map-provider setup cancelled; slide show was not started.")
            else:
                self.set_status("Map-provider setup cancelled; automatic Map Generation remains pending.")
            if action == "automatic_maps" and self.geolocations_running:
                self._finish_geolocations_run(
                    "Map-provider setup was deferred.",
                    "Metadata is ready; configure a production map provider to continue automatic Map Generation.",
                )
            if action == "automatic_maps":
                self._restore_review_after_map_failure()

    @objc.IBAction
    def selectParameterSection_(self, sender):
        self._capture_parameter_controls()
        index = int(sender.tag()) - 7000
        if 0 <= index < len(SECTION_ORDER):
            self.parameter_current_section = SECTION_ORDER[index]
            self._render_parameter_section()

    @objc.IBAction
    def toggleAdvancedParameters_(self, sender):
        self._capture_parameter_controls()
        self.parameter_show_advanced = sender.state() == NSControlStateValueOn
        self._render_parameter_section()

    @objc.IBAction
    def parameterValueChanged_(self, _sender):
        key = self.parameter_tag_to_key.get(int(_sender.tag()))
        self._capture_parameter_controls()
        if key in {"maps.interactive_provider", "maps.output_provider", "pdf.map_provider"}:
            self.performSelector_withObject_afterDelay_("refreshParameterSection:", None, 0.0)

    def refreshParameterSection_(self, _payload):
        self._render_parameter_section()

    def _render_parameter_section_preserving_key(self, key):
        """Rebuild the legacy parameter form without jumping away from a reset field."""
        clip_view = self.parameter_form_scroll.contentView()
        old_origin = clip_view.bounds().origin
        old_control = self.parameter_controls.get(key)
        old_offset = (
            float(old_control.frame().origin.y) - float(old_origin.y)
            if old_control is not None
            else None
        )
        self._render_parameter_section()
        new_control = self.parameter_controls.get(key)
        document = self.parameter_form_scroll.documentView()
        if old_offset is None or new_control is None or document is None:
            return
        maximum_y = max(
            0.0,
            float(document.frame().size.height) - float(clip_view.bounds().size.height),
        )
        target_y = float(new_control.frame().origin.y) - old_offset
        clip_view.scrollToPoint_(
            NSMakePoint(float(old_origin.x), max(0.0, min(maximum_y, target_y)))
        )
        self.parameter_form_scroll.reflectScrolledClipView_(clip_view)

    @objc.IBAction
    def parameterStepperChanged_(self, sender):
        key = self.parameter_tag_to_key.get(int(sender.tag()))
        if key is None or key not in self.parameter_controls:
            return
        spec = SPECS_BY_KEY[key]
        value = float(sender.doubleValue())
        if spec.value_type == "int":
            text = str(int(round(value)))
        else:
            text = f"{value:g}"
        self.parameter_controls[key].setStringValue_(text)
        self._capture_parameter_controls()

    @objc.IBAction
    def resetParameter_(self, sender):
        key = self.parameter_tag_to_key.get(int(sender.tag()))
        if key is None:
            return
        self.parameter_draft[key] = SPECS_BY_KEY[key].default
        self._render_parameter_section_preserving_key(key)

    @objc.IBAction
    def resetAllParameters_(self, _sender):
        self.parameter_draft = default_parameters()
        self._render_parameter_section()

    @objc.IBAction
    def cancelParameterEditor_(self, _sender):
        self.parameter_draft = dict(self.parameters)
        if self.parameter_window is not None:
            self.parameter_window.orderOut_(None)

    def _sync_legacy_parameter_controls(self):
        self.time_lapse_media_min_fraction = float(self.parameters["timelapse.media_min_fraction"])
        self.track_map_edge_margin_fraction = float(self.parameters["trackmaps.edge_margin_fraction"])
        if hasattr(self, "media_place_names_checkbox"):
            add_places = bool(self.parameters.get("locations.add_place_names", True))
            self.media_place_names_checkbox.setState_(
                NSControlStateValueOn if add_places else NSControlStateValueOff
            )
        if hasattr(self, "media_weather_checkbox"):
            add_weather = bool(self.parameters.get("weather.enabled", False))
            self.media_weather_checkbox.setState_(
                NSControlStateValueOn if add_weather else NSControlStateValueOff
            )
        self._sync_gpx_source_controls()
        self._sync_music_controls()

    def _sync_gpx_source_controls(self):
        if not hasattr(self, "gpx_no_gpx_checkbox"):
            return
        media_only = str(self.parameters.get("trackmaps.route_source", "automatic")) == "media"
        self.gpx_no_gpx_checkbox.setState_(
            NSControlStateValueOn if media_only else NSControlStateValueOff
        )
        for control in (
            self.gpx_label,
            self.gpx_field,
            self.gpx_button,
            self.gpx_folder_button,
            self.gpx_edit_button,
            self.gpx_summary_label,
        ):
            control.setHidden_(media_only)

    def _select_gpx_journey_source(self):
        self.parameters["trackmaps.route_source"] = "gpx"
        self.workflow_assistant_state["journey_source_confirmed"] = True
        self._sync_gpx_source_controls()

    def _accept_existing_project_gpx(self, selected_path):
        """Select one existing project GPX without synchronously parsing it."""
        project_dir = self._resolve_project_directory(
            allow_create=False,
            update_gpx_field=False,
        )
        if project_dir is None:
            return False
        path = Path(selected_path).expanduser().resolve(strict=False)
        if (
            not path.is_file()
            or path.suffix.lower() != ".gpx"
            or path.parent != project_dir.resolve(strict=False)
        ):
            show_alert("The detected GPX file is no longer available.", str(path))
            return False
        try:
            self.gpx_identity = build_gpx_identity(path)
        except (OSError, ValueError) as exc:
            show_alert("Could not identify the selected GPX file.", str(exc))
            return False
        self._set_gpx_field_value(path.name, manual=True)
        self._select_gpx_journey_source()
        self.gpx_ready_cache = None
        self.track_maps_status_cache = None
        self._refresh_project_file_menus()
        self.mark_dirty(immediate=True)
        self.start_async_project_status_refresh("GPX selected")
        self.set_status(f"Using GPX file {path.name}.")
        return True

    def _set_no_gpx_mode(self, media_only):
        if media_only:
            self.parameters["trackmaps.route_source"] = "media"
            self.workflow_assistant_state["journey_source_confirmed"] = True
            self.set_status(
                "No GPX selected; journey stages will use GPS positions from photos and videos."
            )
        else:
            has_gpx = self._has_existing_gpx_file()
            self.parameters["trackmaps.route_source"] = "gpx" if has_gpx else "automatic"
            self.workflow_assistant_state["journey_source_confirmed"] = bool(has_gpx)
            self.set_status(
                "GPX input enabled. Choose one or more GPX files for the Adventure."
            )
        self.gpx_ready_cache = None
        self.track_maps_status_cache = None
        self._sync_gpx_source_controls()
        self.mark_dirty(immediate=True)
        self.start_async_project_status_refresh("journey source changed")
        self.layout_window()
        self.refresh_section_status_indicators()

    def _sync_music_controls(self):
        if not hasattr(self, "no_music_checkbox"):
            return
        enabled = bool(self.parameters.get("audio.enabled", False))
        expanded = bool(self.audio_section_expanded)
        details_visible = enabled and expanded
        self.no_music_checkbox.setState_(
            NSControlStateValueOff if enabled else NSControlStateValueOn
        )
        self.audio_disclosure_button.setTitle_("−" if details_visible else "+")
        self.audio_disclosure_button.setEnabled_(enabled)
        for control in (
            self.music_label,
            self.music_field,
            self.music_playlist_select_button,
            self.music_choose_button,
            self.music_playlist_button,
            self.music_playlist_update_button,
            self.music_playlist_edit_button,
            self.music_summary_label,
            self.narration_label,
            self.narration_field,
            self.narration_playlist_select_button,
            self.narration_folder_button,
            self.narration_playlist_button,
            self.narration_playlist_update_button,
            self.narration_playlist_edit_button,
            self.narration_summary_label,
        ):
            control.setHidden_(not details_visible)
        self._refresh_video_normalization_summary()

    @objc.IBAction
    def toggleAudioSection_(self, _sender):
        if not bool(self.parameters.get("audio.enabled", False)):
            return
        was_visible = bool(self.audio_section_expanded)
        self.audio_section_expanded = not bool(self.audio_section_expanded)
        self._sync_music_controls()
        self._resize_main_window_for_audio_visibility(
            was_visible,
            self.audio_section_expanded,
        )
        self.layout_window()
        self.mark_dirty(immediate=True)

    @objc.IBAction
    def noMusicChanged_(self, sender):
        was_visible = bool(
            self.parameters.get("audio.enabled", False)
            and self.audio_section_expanded
        )
        enabled = int(sender.state()) != NSControlStateValueOn
        self.parameters["audio.enabled"] = enabled
        if enabled:
            self._ensure_project_audio_directory(show_errors=True)
            self._ensure_project_narration_directory(show_errors=True)
            self._refresh_music_summary()
            self._refresh_narration_summary()
        self._sync_music_controls()
        self._resize_main_window_for_audio_visibility(
            was_visible,
            enabled and self.audio_section_expanded,
        )
        self.layout_window()
        self.mark_dirty(immediate=True)
        self.set_status(
            "Audio enabled. Music and narration directives are active."
            if enabled
            else "No Audio selected; music and narration will not play."
        )

    def _video_normalization_settings(self):
        return NormalizationSettings(
            target_lufs=float(self.parameters["audio.video_normalization_target_lufs"]),
            maximum_boost_db=float(self.parameters["audio.video_normalization_max_boost_db"]),
            true_peak_db=float(self.parameters["audio.video_normalization_true_peak_db"]),
        )

    def _refresh_video_normalization_summary(self):
        if not hasattr(self, "video_normalization_summary_label"):
            return
        project_dir = self.current_project_dir
        if project_dir is None or not Path(project_dir).is_dir():
            self.video_normalization_summary_label.setStringValue_("Choose an Adventure first.")
            return
        try:
            counts = normalization_status(project_dir, self._video_normalization_settings())
        except OSError as exc:
            self.video_normalization_summary_label.setStringValue_(f"Could not inspect videos: {exc}")
            return
        if counts["total"] == 0:
            text = "No project videos found."
        else:
            text = (
                f"{counts['current']}/{counts['total']} videos normalized, "
                f"{counts['stale']} stale, {counts['without_audio']} without audio"
            )
            if counts["missing"]:
                text += f", {counts['missing']} missing"
        self.video_normalization_summary_label.setStringValue_(text)

    @objc.IBAction
    def normalizeVideoAudio_(self, _sender):
        project_dir = self._resolve_project_directory(
            allow_create=False,
            update_gpx_field=False,
        )
        if project_dir is None:
            show_alert("Please choose an Adventure first.")
            return
        if self.geolocations_running:
            self.geolocations_window.makeKeyAndOrderFront_(None)
            self.set_status("Another Adventure operation is already running.")
            return
        self._prepare_geolocations_window("Normalize Video Audio")
        self.appendGeoLocationsOutputLine_(
            "Original videos remain unchanged. Current generated copies are skipped."
        )
        cancel_event = threading.Event()
        self.geolocations_cancel_event = cancel_event
        self.geolocations_mode = "video_normalization"
        writer = GeoLocationsOutputWriter(self)

        def progress(current, total, name):
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "videoNormalizationProgress:",
                {"current": current, "total": total, "name": name},
                False,
            )

        def run_task():
            try:
                result = normalize_project_videos(
                    project_dir,
                    self._video_normalization_settings(),
                    progress_callback=progress,
                    detail_callback=lambda line: writer.write(f"{line}\n"),
                    cancel_event=cancel_event,
                )
                writer.flush()
                payload = {"status": "cancelled" if result.cancelled else "success", "result": result}
            except Exception as exc:
                writer.flush()
                payload = {"status": "error", "error": str(exc)}
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "videoNormalizationFinished:", payload, False
            )

        self.geolocations_thread = threading.Thread(
            target=run_task,
            name="video-audio-normalization",
            daemon=True,
        )
        self.geolocations_thread.start()

    def videoNormalizationProgress_(self, payload):
        if getattr(self, "lifecycle_retired", False):
            return
        current = int(payload.get("current", 0))
        total = max(1, int(payload.get("total", 1)))
        name = str(payload.get("name", ""))
        self.set_progress(current, total)
        if self.geolocations_window is not None:
            self.geolocations_window.setTitle_(
                f"Video Audio Normalization — {min(current + 1, total)}/{total} — {name}"
            )

    def videoNormalizationFinished_(self, payload):
        if getattr(self, "lifecycle_retired", False):
            return
        status = str(payload.get("status", "error"))
        if status == "error":
            self._finish_geolocations_run(
                f"Error: {payload.get('error', 'unknown failure')}",
                "Video-audio normalization failed; original videos remain available.",
            )
        else:
            result = payload.get("result")
            summary = (
                f"Normalized {getattr(result, 'normalized', 0)}, "
                f"already current {getattr(result, 'current', 0)}, "
                f"without audio {getattr(result, 'without_audio', 0)}, "
                f"failed {getattr(result, 'failed', 0)}."
            )
            self._finish_geolocations_run(
                ("Cancelled. " if status == "cancelled" else "Complete. ") + summary,
                "Video-audio normalization cancelled; completed outputs were retained."
                if status == "cancelled"
                else "Video-audio normalization complete.",
            )
        self._refresh_video_normalization_summary()

    @objc.IBAction
    def noGPXNeededChanged_(self, sender):
        self._set_no_gpx_mode(int(sender.state()) == NSControlStateValueOn)

    @objc.IBAction
    def applyParameterEditor_(self, _sender):
        field_errors = self._capture_parameter_controls()
        errors = self._validate_parameter_draft(field_errors)
        if errors:
            return
        self._apply_parameter_values(self.parameter_draft, propagate_to_editor=True)
        self.parameter_window.orderOut_(None)

    def _ensure_control_table_window(self):
        if self.control_table_window is not None:
            return
        window = SlideShowControlTableWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(180.0, 140.0, 980.0, 383.0),
            NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable,
            NSBackingStoreBuffered,
            False,
        )
        window.controller = self
        window.setTitle_("Slide Show Control File")
        window.setReleasedWhenClosed_(False)
        delegate = GPSTrackShowGUIControlTableWindowDelegate.alloc().initWithController_(self)
        window.setDelegate_(delegate)
        content = window.contentView()

        preview_popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(
            NSMakeRect(16.0, 344.0, 110.0, FIELD_HEIGHT),
            False,
        )
        preview_popup.addItemsWithTitles_(
            [f"Previews: {CONTROL_PREVIEW_SIZES[key]['label']}" for key in CONTROL_PREVIEW_SIZE_KEYS]
        )
        preview_popup.selectItemAtIndex_(CONTROL_PREVIEW_SIZE_KEYS.index(self.control_table_preview_size))
        preview_popup.setTarget_(self)
        preview_popup.setAction_("controlTablePreviewSizeChanged:")
        preview_popup.setToolTip_(
            "Choose Off, Small, Medium, or Large asynchronous previews. Off gives the most compact table."
        )
        preview_popup.setAutoresizingMask_(NSViewMaxXMargin | NSViewMinYMargin)
        content.addSubview_(preview_popup)

        filter_popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(
            NSMakeRect(132.0, 344.0, 178.0, FIELD_HEIGHT),
            False,
        )
        filter_popup.addItemsWithTitles_([label for _key, label in CONTROL_TABLE_FILTERS])
        filter_popup.setTarget_(self)
        filter_popup.setAction_("controlTableFilterChanged:")
        filter_popup.setToolTip_("Show only the selected control-file row category without changing row order.")
        filter_popup.setAutoresizingMask_(NSViewMaxXMargin | NSViewMinYMargin)
        content.addSubview_(filter_popup)

        reset_filter_button = self._make_button("Reset Filter", "resetControlTableFilter:")
        reset_filter_button.setFrame_(NSMakeRect(316.0, 344.0, 96.0, FIELD_HEIGHT))
        reset_filter_button.setToolTip_("Return to All Rows while keeping the current location visible.")
        reset_filter_button.setAutoresizingMask_(NSViewMaxXMargin | NSViewMinYMargin)
        content.addSubview_(reset_filter_button)

        insert_row_button = self._make_button("Insert Row", "insertControlRow:")
        insert_row_button.setFrame_(NSMakeRect(418.0, 344.0, 96.0, FIELD_HEIGHT))
        insert_row_button.setToolTip_("Insert a row after the selection (Cmd-I), then choose its directive type.")
        insert_row_button.setAutoresizingMask_(NSViewMaxXMargin | NSViewMinYMargin)
        content.addSubview_(insert_row_button)

        jump_to_show_button = self._make_button("Jump to Show", "jumpControlTableToShow:")
        jump_to_show_button.setFrame_(NSMakeRect(520.0, 344.0, 124.0, FIELD_HEIGHT))
        jump_to_show_button.setToolTip_(
            "Jump to the latest row in the running slide show and follow it until playback stops or you select or edit another row."
        )
        jump_to_show_button.setAutoresizingMask_(NSViewMaxXMargin | NSViewMinYMargin)
        content.addSubview_(jump_to_show_button)

        visibility_popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(NSMakeRect(16, 62, 170, FIELD_HEIGHT), False)
        visibility_popup.addItemsWithTitles_(["All Tracks", "Visible Tracks Only"])
        visibility_popup.setTarget_(self)
        visibility_popup.setAction_("controlTrackVisibilityFilterChanged:")
        visibility_popup.setToolTip_("Filter by GPX track visibility without changing the control file or playback settings.")
        content.addSubview_(visibility_popup)
        self.control_track_visibility_popup = visibility_popup

        search_field = NSSearchField.alloc().initWithFrame_(NSMakeRect(700.0, 344.0, 180.0, FIELD_HEIGHT))
        search_field.setPlaceholderString_("Search control file")
        search_field.setFont_(NSFont.systemFontOfSize_(13.0))
        search_field.setTarget_(self)
        search_field.setAction_("findNextControlTableMatch:")
        # NSSearchField may otherwise send its action after each character,
        # which selects a table row and retires the active field editor.
        search_field.setSendsSearchStringImmediately_(False)
        search_field.setSendsWholeSearchString_(True)
        search_field.setDelegate_(self)
        search_field.setToolTip_("Search all text and numbers in the control file. Cmd-F finds next; Shift-Cmd-F finds previous.")
        search_field.setAutoresizingMask_(NSViewMinXMargin | NSViewMinYMargin)
        content.addSubview_(search_field)

        previous_search_button = self._make_icon_button(
            ["sf:chevron.up", "NSGoUpTemplate"],
            "Previous search result",
            "findPreviousControlTableMatch:",
        )
        previous_search_button.setFrame_(NSMakeRect(886.0, 344.0, FIELD_HEIGHT, FIELD_HEIGHT))
        previous_search_button.setAutoresizingMask_(NSViewMinXMargin | NSViewMinYMargin)
        content.addSubview_(previous_search_button)

        next_search_button = self._make_icon_button(
            ["sf:chevron.down", "NSGoDownTemplate"],
            "Next search result",
            "findNextControlTableMatch:",
        )
        next_search_button.setFrame_(NSMakeRect(920.0, 344.0, FIELD_HEIGHT, FIELD_HEIGHT))
        next_search_button.setAutoresizingMask_(NSViewMinXMargin | NSViewMinYMargin)
        content.addSubview_(next_search_button)

        search_status = self._make_label("", size=11.0)
        search_status.setAlignment_(2)
        search_status.setFrame_(NSMakeRect(664.0, 344.0, 32.0, FIELD_HEIGHT))
        search_status.setAutoresizingMask_(NSViewMinXMargin | NSViewMinYMargin)
        content.addSubview_(search_status)

        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(16.0, 96.0, 948.0, 241.0))
        scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        scroll.setHasVerticalScroller_(True)
        scroll.setHasHorizontalScroller_(True)

        table = SlideShowControlTableView.alloc().initWithController_(self)
        table.setFrame_(scroll.bounds())
        table.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        table.setAllowsMultipleSelection_(True)
        table.setUsesAlternatingRowBackgroundColors_(True)
        table.setGridStyleMask_(NSTableViewSolidVerticalGridLineMask)
        table.setRowHeight_(22.0)
        table.registerForDraggedTypes_([CONTROL_TABLE_DRAG_TYPE])
        table.setDraggingSourceOperationMask_forLocal_(NSDragOperationMove, True)

        column_widths = {
            "preview": 64.0,
            "file_datetime": 128.0,
            "type": 65.0,
            "name": 230.0,
            "track": 205.0,
            "time": 54.0,
            "gps": 138.0,
            "place": 300.0,
        }
        for column_id in CONTROL_TABLE_COLUMNS:
            column = NSTableColumn.alloc().initWithIdentifier_(nsstring(column_id))
            column.setWidth_(column_widths[column_id])
            column.setMinWidth_(
                62.0 if column_id == "type" else (20.0 if column_id == "preview" else 45.0)
            )
            column.headerCell().setStringValue_(CONTROL_TABLE_TITLES[column_id])
            if column_id == "track":
                column.setEditable_(False)
                column.setHeaderToolTip_("Track ownership from GPX. Hidden tracks can be included in slideshow Settings; this column does not disable rows.")
            if column_id == "preview":
                image_cell = NSImageCell.alloc().init()
                image_cell.setImageScaling_(NSImageScaleProportionallyUpOrDown)
                column.setDataCell_(image_cell)
                preview_geometry = CONTROL_PREVIEW_SIZES[self.control_table_preview_size]
                column.setWidth_(preview_geometry["column_width"] or 44.0)
                column.setHidden_(self.control_table_preview_size == "off")
            elif column_id == "type":
                type_cell = make_table_combo_box_cell()
                type_cell.addItemsWithObjectValues_(list(CONTROL_ROW_TYPE_CHOICES))
                type_cell.setCompletes_(True)
                column.setDataCell_(type_cell)
            else:
                column.setDataCell_(make_table_text_cell())
            table.addTableColumn_(column)

        data_source = SlideShowControlTableDataSource.alloc().initWithController_(self)
        table.setDataSource_(data_source)
        table.setDelegate_(data_source)
        table.setTarget_(self)
        table.setDoubleAction_("openSelectedControlMedia:")
        disable_field_editor_text_checking(
            window.fieldEditor_forObject_(True, table)
        )
        scroll.setDocumentView_(table)
        content.addSubview_(scroll)

        undo_button = self._make_icon_button(
            ["sf:arrow.uturn.backward", "NSUndoTemplate", "NSGoLeftTemplate"],
            "Undo",
            "undoControlTable:",
        )
        redo_button = self._make_icon_button(
            ["sf:arrow.uturn.forward", "NSRedoTemplate", "NSGoRightTemplate"],
            "Redo",
            "redoControlTable:",
        )
        up_button = self._make_button("Up", "moveControlRowsUp:")
        down_button = self._make_button("Down", "moveControlRowsDown:")
        copy_button = self._make_button("Copy", "copyControlRows:")
        cut_button = self._make_button("Cut", "cutControlRows:")
        delete_button = self._make_button("Delete", "deleteControlRows:")
        save_button = self._make_button("Save", "saveControlTable:")
        revert_button = self._make_button("Revert", "revertControlTable:")
        start_here_button = self._make_button(
            "Start Slide Show Here",
            "startSlideShowFromSelectedControlRow:",
        )
        close_button = self._make_button("Close", "closeControlTable:")
        help_button = self._make_icon_button(
            "sf:questionmark.circle", "?", "showControlDirectiveHelp:",
        )
        help_button.setToolTip_("Control File Help (h): row types, track identifiers, commands, and shortcuts.")
        help_button.setAccessibilityLabel_("Control File Help")
        buttons = [
            (undo_button, FIELD_HEIGHT),
            (redo_button, FIELD_HEIGHT),
            (up_button, 86.0),
            (down_button, 86.0),
            (copy_button, 76.0),
            (cut_button, 70.0),
            (delete_button, 76.0),
            (save_button, 76.0),
            (revert_button, 76.0),
            (start_here_button, 156.0),
            (close_button, 76.0),
            (help_button, FIELD_HEIGHT),
        ]
        x = 16.0
        for button, width in buttons:
            button.setFrame_(NSMakeRect(x, 28.0, width, FIELD_HEIGHT))
            button.setAutoresizingMask_(1)
            content.addSubview_(button)
            x += width + 8.0

        hint = self._make_label(_CONTROL_TABLE_SHORTCUTS, size=12.0)
        hint.setFrame_(NSMakeRect(16.0, 8.0, 948.0, 16.0))
        hint.setAutoresizingMask_(NSViewWidthSizable)
        content.addSubview_(hint)

        self.control_table_window = window
        self.control_table_window_delegate = delegate
        self.control_table_view = table
        self.control_table_data_source = data_source
        self.control_table_hint_label = hint
        self.control_table_help_button = help_button
        self.control_table_preview_popup = preview_popup
        self.control_table_filter_popup = filter_popup
        self.control_table_reset_filter_button = reset_filter_button
        self.control_table_jump_to_show_button = jump_to_show_button
        self.control_table_start_here_button = start_here_button
        self._sync_control_table_filter_popup()
        self.control_table_search_field = search_field
        self.control_table_search_status = search_status

    def _control_table_search_indexes(self, query):
        """Return rows containing a case-insensitive control-file substring."""
        matches = control_table_search_indexes(self.control_table_rows, query)
        visible = set(self.control_table_view_model_indexes)
        if self.control_table_filter_key != "all" or getattr(self, "control_table_visible_tracks_only", False):
            matches = [index for index in matches if index in visible]
        return matches

    def _refresh_control_table_search(self, select_first=False):
        if self.control_table_search_field is None:
            return
        query = str(self.control_table_search_field.stringValue() or "")
        changed = query.casefold() != self.control_table_search_query.casefold()
        self.control_table_search_query = query
        self.control_table_search_matches = self._control_table_search_indexes(query)
        if changed:
            self.control_table_search_position = -1
        if not self.control_table_search_matches:
            self.control_table_search_position = -1
        elif self.control_table_search_position >= len(self.control_table_search_matches):
            self.control_table_search_position = -1
        if select_first and self.control_table_search_matches:
            self.control_table_search_position = 0
            self._show_control_table_search_match()
        self._update_control_table_search_status()

    def _update_control_table_search_status(self):
        if self.control_table_search_status is None:
            return
        count = len(self.control_table_search_matches)
        if not self.control_table_search_query.strip():
            text = ""
        elif not count:
            text = "0/0"
        elif self.control_table_search_position < 0:
            text = f"0/{count}"
        else:
            text = f"{self.control_table_search_position + 1}/{count}"
        self.control_table_search_status.setStringValue_(text)

    def _show_control_table_search_match(self):
        if not self.control_table_search_matches or self.control_table_search_position < 0:
            return
        editor = self.control_table_search_field.currentEditor() if self.control_table_search_field is not None else None
        selected_range = editor.selectedRange() if editor is not None else None
        row_index = self.control_table_search_matches[self.control_table_search_position]
        self._select_control_table_indexes([row_index])
        self._publish_control_media_selection()
        self._scroll_control_table_model_row_to_visible(row_index)
        if self.control_table_window is not None and self.control_table_search_field is not None:
            self.control_table_window.makeFirstResponder_(self.control_table_search_field)
            restored_editor = self.control_table_search_field.currentEditor()
            if restored_editor is not None and selected_range is not None:
                restored_editor.setSelectedRange_(selected_range)
        self._update_control_table_search_status()

    def _navigate_control_table_search(self, direction):
        if self.control_table_search_field is None or self.control_table_window is None:
            return
        self.control_table_window.makeFirstResponder_(self.control_table_search_field)
        self._refresh_control_table_search(select_first=False)
        if not self.control_table_search_matches:
            return
        self.control_table_search_position = next_control_table_search_position(
            self.control_table_search_position,
            len(self.control_table_search_matches),
            direction,
        )
        self._show_control_table_search_match()

    @objc.IBAction
    def findNextControlTableMatch_(self, _sender):
        self._navigate_control_table_search(1)

    @objc.IBAction
    def findPreviousControlTableMatch_(self, _sender):
        self._navigate_control_table_search(-1)

    def _selected_control_table_indexes(self):
        if self.control_table_view is None:
            return []
        selected = self.control_table_view.selectedRowIndexes()
        indexes = []
        for view_index, model_index in enumerate(self.control_table_view_model_indexes):
            if selected.containsIndex_(view_index):
                indexes.append(model_index)
        return indexes

    def _rebuild_control_table_view_index(self):
        self.control_table_row_datetime_cache = precompute_control_media_datetimes(
            self.control_table_rows
        )
        self.control_table_view_model_indexes = visible_control_row_indexes(
            self.control_table_rows,
            self.control_table_filter_key,
        )
        self._refresh_control_track_ownership()
        if self.control_table_visible_tracks_only:
            self.control_table_view_model_indexes = [index for index in self.control_table_view_model_indexes
                                                     if index not in self.control_table_hidden_track_rows]
        self.control_table_model_to_view_index = {
            model_index: view_index
            for view_index, model_index in enumerate(self.control_table_view_model_indexes)
        }

    def _refresh_control_track_ownership(self):
        from slideshow_stages import control_track_owners, track_identity
        from track_types import track_ids

        self.control_table_track_labels = {}
        self.control_table_hidden_track_rows = set()
        if not any(row.get("type") == "CTX" for row in self.control_table_rows):
            return
        editor = getattr(self, "gpx_editor_controller", None)
        if editor is not None and not getattr(editor, "editor_close_finalized", False) and editor.tracks:
            ids = track_ids(editor.tracks)
            tracks = {track.nr: (ids.get(track.nr), track.name, track.hidden) for track in editor.tracks}
        else:
            summary_path = self._tracks_summary_json_path()
            try:
                summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path is not None else {}
                tracks = {track_identity(row): (row.get("track_id"), row.get("track_name"), row.get("hidden"))
                          for row in summary.get("tracks", [])}
            except (OSError, ValueError, TypeError, AttributeError):
                tracks = {}
        lines = (serialize_slideshow_control_row(row) for row in self.control_table_rows)
        for index, owner in enumerate(control_track_owners(lines)):
            if owner not in tracks:
                continue
            track_id, name, hidden = tracks[owner]
            self.control_table_track_labels[index] = " \N{MIDDLE DOT} ".join(
                str(part) for part in (track_id, name, "Hidden track" if hidden else None) if part)
            if hidden:
                self.control_table_hidden_track_rows.add(index)

    @objc.IBAction
    def controlTrackVisibilityFilterChanged_(self, sender):
        self.control_table_visible_tracks_only = sender.indexOfSelectedItem() == 1
        self._reload_control_table()

    @objc.python_method
    def refresh_control_track_visibility(self):
        if self.control_table_window is not None and self.control_table_window.isVisible():
            self._reload_control_table()

    def control_table_model_index_for_view_row(self, view_index):
        try:
            return self.control_table_view_model_indexes[int(view_index)]
        except (IndexError, TypeError, ValueError):
            return None

    def control_table_model_insertion_index_for_view_row(self, view_index):
        view_index = max(0, int(view_index))
        if view_index < len(self.control_table_view_model_indexes):
            return self.control_table_view_model_indexes[view_index]
        return len(self.control_table_rows)

    def _scroll_control_table_model_row_to_visible(self, model_index):
        if self.control_table_view is None:
            return
        view_index = self.control_table_model_to_view_index.get(int(model_index))
        if view_index is not None:
            self.control_table_view.scrollRowToVisible_(view_index)

    def _select_control_table_indexes(self, indexes):
        if self.control_table_view is None:
            return
        view_indexes = sorted(
            self.control_table_model_to_view_index[index]
            for index in indexes
            if index in self.control_table_model_to_view_index
        )
        previous = self.control_table_programmatic_selection
        self.control_table_programmatic_selection = True
        try:
            if not view_indexes:
                self.control_table_view.deselectAll_(None)
                return
            selection = NSIndexSet.indexSetWithIndexesInRange_((view_indexes[0], 1))
            mutable_selection = selection.mutableCopy()
            for index in view_indexes[1:]:
                mutable_selection.addIndex_(index)
            self.control_table_view.selectRowIndexes_byExtendingSelection_(mutable_selection, False)
        finally:
            self.control_table_programmatic_selection = previous

    def _publish_control_media_selection(self):
        host = getattr(self, "adventure_map_host", None)
        if host is None or self.control_table_path is None:
            return
        active = self._control_file_path()
        if active is None or filename_comparison_key(active.resolve(strict=False)) != filename_comparison_key(
            self.control_table_path.resolve(strict=False)
        ):
            return
        paths = []
        seen = set()
        for index in self._selected_control_table_indexes():
            row = self.control_table_rows[index]
            if str(row.get("type", "")).upper() not in {"IMG", "VID"}:
                continue
            path = self.resolve_control_row_path(row)
            if path is not None:
                path = path.resolve(strict=False)
                if path not in seen:
                    paths.append(path)
                    seen.add(path)
        host.apply_control_media_selection(self, paths)

    def _snapshot_control_table(self):
        return [clone_slideshow_row(row) for row in self.control_table_rows]

    def _push_control_table_undo(self):
        # Every mutation that can be undone is an edit and must stop live following.
        self._suspend_control_table_sync("editing")
        self.control_table_undo_stack.append(self._snapshot_control_table())
        self.control_table_redo_stack.clear()
        self._schedule_control_table_recovery()

    def _schedule_control_table_recovery(self):
        """Debounce a crash-recovery write while the table is being edited."""
        self.control_table_dirty = True
        if self.control_table_recovery_timer is not None:
            self.control_table_recovery_timer.invalidate()
        self.control_table_recovery_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            1.0,
            self,
            "autosaveControlTableRecovery:",
            None,
            False,
        )
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host.adventureComponentDidChange_("control")

    def _control_table_text(self):
        lines = [serialize_slideshow_control_row(row) for row in self.control_table_rows]
        return "\n".join(lines) + ("\n" if lines else "")

    def _validate_control_table_directive_rows(self, *, show_errors=True):
        def report(title, detail=""):
            if show_errors:
                show_alert(title, detail)
            else:
                self.set_status(f"Auto-save deferred: {title} {detail}".strip())

        serialized_lines = []
        for index, row in enumerate(self.control_table_rows, start=1):
            row_type = str(row.get("type", "")).strip().upper()
            if not row_type:
                report(f"Row {index} has no type.", "Choose a Type before saving the control file.")
                return False
            serialized_lines.append(serialize_slideshow_control_row(row))
            if row_type == "MUS":
                try:
                    parse_music_parameters(str(row.get("name", "")))
                except MusicSyntaxError as exc:
                    report(f"Invalid music directive in row {index}.", str(exc))
                    return False
            elif row_type in {"PLY", "NAR"}:
                try:
                    parse_audio_selection_parameters(
                        str(row.get("name", "")),
                        "#PLAY" if row_type == "PLY" else "#NARRATOR",
                    )
                except AudioSelectionSyntaxError as exc:
                    report(f"Invalid audio selection in row {index}.", str(exc))
                    return False
            elif row_type == "CTL":
                try:
                    parse_control_parameters(str(row.get("name", "")))
                except ControlSyntaxError as exc:
                    report(f"Invalid slide-show control directive in row {index}.", str(exc))
                    return False
            elif row_type == "CAP":
                try:
                    parse_caption_parameters(str(row.get("name", "")))
                except CaptionSyntaxError as exc:
                    report(f"Invalid caption directive in row {index}.", str(exc))
                    return False
            elif row_type == "FNT":
                try:
                    parse_font_parameters(str(row.get("name", "")))
                except FontSyntaxError as exc:
                    report(f"Invalid font directive in row {index}.", str(exc))
                    return False
        try:
            _labels, duplicates = control_labels(serialized_lines)
        except ControlSyntaxError as exc:
            report("Invalid slide-show control directive.", str(exc))
            return False
        if duplicates:
            label, first_row, duplicate_row = duplicates[0]
            report(
                f"Duplicate slide-show label ${label}.",
                f"Rows {first_row + 1} and {duplicate_row + 1} define the same label. Labels must be unique.",
            )
            return False
        try:
            compile_repeat_ranges(serialized_lines)
        except (ControlSyntaxError, MusicSyntaxError, AudioSelectionSyntaxError, CaptionSyntaxError, FontSyntaxError) as exc:
            report("Invalid repeated directive.", str(exc))
            return False
        return True

    @objc.IBAction
    def autosaveControlTableRecovery_(self, _sender):
        """Persist the current edit state without replacing the user's list."""
        self.control_table_recovery_timer = None
        if not self.control_table_dirty or self.control_table_path is None:
            return
        try:
            recovery_path = control_table_recovery_path(self.control_table_path)
            text = self._control_table_text()
            write_text_atomic(recovery_path, text)
            now = time.time()
            if now - self.control_table_last_snapshot_time >= 60.0:
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                snapshot = recovery_path.parent / f"{self.control_table_path.name}.{stamp}.autosave.lst"
                write_text_atomic(snapshot, text)
                self.control_table_last_snapshot_time = now
                snapshots = sorted(
                    recovery_path.parent.glob(f"{self.control_table_path.name}.*.autosave.lst"),
                    key=lambda path: path.stat().st_mtime,
                    reverse=True,
                )
                for obsolete in snapshots[20:]:
                    obsolete.unlink(missing_ok=True)
            self.set_status(f"Backed up unsaved control-file edits for {self.control_table_path.name}")
        except OSError as exc:
            self.set_status(f"Could not back up control-file edits: {exc}")

    def _reload_control_table(self):
        selected_model_indexes = self._selected_control_table_indexes()
        self._rebuild_control_table_view_index()
        if self.control_table_view is not None:
            previous = self.control_table_programmatic_selection
            self.control_table_programmatic_selection = True
            try:
                self.control_table_view.reloadData()
                self._select_control_table_indexes(selected_model_indexes)
            finally:
                self.control_table_programmatic_selection = previous
        self._refresh_control_table_search(select_first=False)

    @objc.python_method
    def _control_table_update_locked(self):
        return bool(self.control_table_path is not None
                    and self.control_table_path == getattr(self, "control_update_locked_path", None))

    @objc.python_method
    def _install_committed_control_rows(self, *, retained_rows=None):
        model, self.committed_control_rows = getattr(self, "committed_control_rows", None), None
        if model is None:
            return
        path, signature, rows = model
        if self.control_table_path != path or self.control_table_window is None or self.control_table_dirty:
            return
        table = self.control_table_view
        scroll = table.visibleRect().origin if table is not None else None
        selected_indexes = tuple(self._selected_control_table_indexes())
        def key(row):
            return (row.get("type"), row.get("name"))
        selected = {key(self.control_table_rows[i]): i for i in selected_indexes
                    if 0 <= i < len(self.control_table_rows)}
        matches = {}
        for i, row in enumerate(rows):
            row_key = key(row)
            if row_key in selected:
                previous = matches.get(row_key, i)
                matches[row_key] = min((previous, i), key=lambda n: abs(n - selected[row_key]))
        self.control_table_rows = rows
        self.control_table_undo_stack.clear()
        self.control_table_redo_stack.clear()
        self.control_table_file_signature = signature
        self.control_table_pending_refresh = None
        self._invalidate_control_preview_requests(clear_memory=True)
        self.control_table_resolved_path_cache.clear()
        self.control_table_file_datetime_cache.clear()
        self._reload_control_table()
        self._select_control_table_indexes(matches.values() if retained_rows is None else
                                           [retained_rows[i] for i in selected_indexes if i in retained_rows])
        if scroll is not None:
            table.scrollPoint_(scroll)

    def resolve_control_row_path(self, row):
        name = str(row.get("name", "")).strip()
        if not name:
            return None
        row_type = str(row.get("type", "")).upper()
        cache_key = (
            row_type,
            name,
            str(self.control_table_path.parent) if self.control_table_path is not None else "",
            str(self.current_project_dir) if self.current_project_dir is not None else "",
        )
        cached = self.control_table_resolved_path_cache.get(cache_key)
        if cached is not None:
            return cached
        path = Path(name).expanduser()
        if path.is_absolute():
            if row_type in {"MAP", "TRK", "BEF", "AFT", "LOC"}:
                variant = resolve_track_map_variant(
                    path,
                    prefer_time_lapse=False,
                )
                if variant is not None:
                    result = variant.resolve(strict=False)
                    self.control_table_resolved_path_cache[cache_key] = result
                    return result
            self.control_table_resolved_path_cache[cache_key] = path
            return path
        candidates = []
        if self.control_table_path is not None:
            candidates.append(self.control_table_path.parent / path)
            candidates.append(self.control_table_path.parent / "trackimages" / path.name)
        if self.current_project_dir is not None:
            candidates.append(self.current_project_dir / path)
            candidates.append(self.current_project_dir / "trackimages" / path.name)
        for candidate in candidates:
            if candidate.exists():
                result = candidate.resolve(strict=False)
                self.control_table_resolved_path_cache[cache_key] = result
                return result
            if row_type in {"MAP", "TRK", "BEF", "AFT", "LOC"}:
                variant = resolve_track_map_variant(
                    candidate,
                    prefer_time_lapse=False,
                )
                if variant is not None:
                    result = variant.resolve(strict=False)
                    self.control_table_resolved_path_cache[cache_key] = result
                    return result
        result = candidates[0].resolve(strict=False) if candidates else path.resolve(strict=False)
        self.control_table_resolved_path_cache[cache_key] = result
        return result

    def control_table_row_height(self, row_index):
        if self.control_table_preview_size == "off":
            return 22.0
        if row_index < 0 or row_index >= len(self.control_table_rows):
            return 22.0
        row_type = str(self.control_table_rows[row_index].get("type", "")).upper()
        if not is_media_row_type(row_type):
            return 22.0
        return float(CONTROL_PREVIEW_SIZES[self.control_table_preview_size]["row_height"])

    def _control_table_visible_model_indexes(self, buffer_rows=CONTROL_PREVIEW_BUFFER_ROWS):
        table = self.control_table_view
        if table is None or not self.control_table_view_model_indexes:
            return []
        try:
            visible_range = table.rowsInRect_(table.visibleRect())
            location_value = getattr(visible_range, "location", None)
            length_value = getattr(visible_range, "length", None)
            location = int(visible_range[0] if location_value is None else location_value)
            length = int(visible_range[1] if length_value is None else length_value)
        except (AttributeError, IndexError, TypeError, ValueError):
            return []
        start = max(0, location - int(buffer_rows))
        stop = min(
            len(self.control_table_view_model_indexes),
            location + max(1, length) + int(buffer_rows),
        )
        core_stop = min(len(self.control_table_view_model_indexes), location + max(1, length))
        core = self.control_table_view_model_indexes[location:core_stop]
        after = self.control_table_view_model_indexes[core_stop:stop]
        before = self.control_table_view_model_indexes[start:location]
        return list(core) + list(after) + list(reversed(before))

    def _cancel_distant_control_preview_requests(self, wanted_indexes):
        wanted_indexes = set(wanted_indexes)
        for key, request in list(self.control_table_preview_pending.items()):
            request["model_indexes"].intersection_update(wanted_indexes)
            if request["model_indexes"]:
                continue
            future = request.get("future")
            if future is not None and future.cancel():
                self.control_table_preview_pending.pop(key, None)

    def _thumbnail_worker(self, source_path):
        with objc.autorelease_pool():
            try:
                _identity, thumbnail, created = create_or_reuse_thumbnail(source_path)
                return {
                    "thumbnail": str(thumbnail) if thumbnail is not None else None,
                    "created": bool(created),
                }
            except (OSError, ValueError):
                return {"thumbnail": None, "created": False}

    def _thumbnail_future_finished(self, cache_key, generation, future):
        if self.control_table_preview_shutdown:
            return
        try:
            result = future.result()
        except Exception:
            result = {"thumbnail": None, "created": False}
        result["cache_key"] = cache_key
        result["generation"] = generation
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "controlPreviewReady:",
            result,
            False,
        )

    def _queue_control_preview(self, model_index, wanted_indexes):
        if model_index < 0 or model_index >= len(self.control_table_rows):
            return
        row = self.control_table_rows[model_index]
        row_type = str(row.get("type", "")).upper()
        if not is_media_row_type(row_type):
            return
        path = self.resolve_control_row_path(row)
        if path is None or not path.is_file():
            return
        if row_type == "VID":
            cache_key = ("icon", str(path))
            if self.control_table_preview_cache.get(cache_key) is None:
                self.control_table_preview_cache.put(
                    cache_key,
                    NSWorkspace.sharedWorkspace().iconForFile_(str(path)),
                )
            return
        try:
            identity = ThumbnailIdentity.from_path(path)
        except OSError:
            return
        cache_key = identity.key
        if self.control_table_preview_cache.get(cache_key) is not None:
            return
        pending = self.control_table_preview_pending.get(cache_key)
        if pending is not None:
            pending["model_indexes"].add(model_index)
            return
        generation = self.control_table_preview_generation
        future = self.control_table_preview_executor.submit(self._thumbnail_worker, path)
        self.control_table_preview_pending[cache_key] = {
            "future": future,
            "generation": generation,
            "identity": identity,
            "model_indexes": {model_index} & set(wanted_indexes),
        }
        future.add_done_callback(
            lambda completed, key=cache_key, token=generation: self._thumbnail_future_finished(
                key, token, completed
            )
        )

    def _request_control_preview_neighborhood(self, model_index):
        if not self.control_table_preview_prune_started:
            self.control_table_preview_prune_started = True
            self.control_table_preview_executor.submit(prune_thumbnail_cache)
        wanted = self._control_table_visible_model_indexes()
        if model_index not in wanted:
            wanted.insert(0, model_index)
        self._cancel_distant_control_preview_requests(wanted)
        for nearby_index in wanted:
            self._queue_control_preview(nearby_index, wanted)

    def _invalidate_control_preview_requests(self, *, clear_memory=False):
        self.control_table_preview_generation += 1
        for request in self.control_table_preview_pending.values():
            future = request.get("future")
            if future is not None:
                future.cancel()
        self.control_table_preview_pending.clear()
        if clear_memory:
            self.control_table_preview_cache.clear()

    @objc.IBAction
    def controlPreviewReady_(self, payload):
        if getattr(self, "lifecycle_retired", False):
            return
        cache_key = str(payload.get("cache_key", ""))
        request = self.control_table_preview_pending.get(cache_key)
        if request is None:
            return
        payload_generation = int(payload.get("generation", -1))
        if int(request.get("generation", -2)) != payload_generation:
            return
        self.control_table_preview_pending.pop(cache_key, None)
        if (
            payload_generation != self.control_table_preview_generation
            or self.control_table_preview_size == "off"
        ):
            return
        requested_identity = request.get("identity")
        try:
            current_identity = ThumbnailIdentity.from_path(requested_identity.resolved_path)
        except (AttributeError, OSError):
            return
        if current_identity != requested_identity:
            return
        thumbnail_path = payload.get("thumbnail")
        image = None
        if thumbnail_path:
            image = NSImage.alloc().initWithContentsOfFile_(str(thumbnail_path))
        if image is None:
            identity = request.get("identity")
            source_path = getattr(identity, "resolved_path", None)
            if source_path and Path(source_path).exists():
                image = NSWorkspace.sharedWorkspace().iconForFile_(source_path)
        if image is None:
            return
        self.control_table_preview_cache.put(cache_key, image)
        if bool(payload.get("created")):
            self.control_table_preview_created_since_prune += 1
            if self.control_table_preview_created_since_prune >= 32:
                self.control_table_preview_created_since_prune = 0
                self.control_table_preview_executor.submit(prune_thumbnail_cache)
        table = self.control_table_view
        if table is None:
            return
        column_index = int(table.columnWithIdentifier_(nsstring("preview")))
        if column_index < 0:
            return
        for model_index in request["model_indexes"]:
            view_index = self.control_table_model_to_view_index.get(model_index)
            if view_index is None:
                continue
            table.reloadDataForRowIndexes_columnIndexes_(
                NSIndexSet.indexSetWithIndex_(view_index),
                NSIndexSet.indexSetWithIndex_(column_index),
            )

    def preview_image_for_control_row(self, row_index):
        if not self.control_table_show_previews:
            return None
        if row_index < 0 or row_index >= len(self.control_table_rows):
            return None
        row = self.control_table_rows[row_index]
        row_type = str(row.get("type", "")).upper()
        if not is_media_row_type(row_type):
            return None
        path = self.resolve_control_row_path(row)
        if path is None or not path.is_file():
            return None
        if row_type == "VID":
            cache_key = ("icon", str(path))
            image = self.control_table_preview_cache.get(cache_key)
            if image is None:
                image = NSWorkspace.sharedWorkspace().iconForFile_(str(path))
                self.control_table_preview_cache.put(cache_key, image)
            return image
        else:
            try:
                cache_key = ThumbnailIdentity.from_path(path).key
            except OSError:
                return None
        image = self.control_table_preview_cache.get(cache_key)
        if image is not None:
            return image
        self._request_control_preview_neighborhood(row_index)
        return None

    def file_datetime_for_control_row(self, row_index):
        if row_index < 0 or row_index >= len(self.control_table_rows):
            return ""
        row = self.control_table_rows[row_index]
        row_type = str(row.get("type", "")).upper()
        if not is_media_row_type(row_type):
            return ""
        if row_type in {"IMG", "VID"}:
            return self.control_table_row_datetime_cache.get(row_index, "")
        path = self.resolve_control_row_path(row)
        if path is None or not path.exists():
            return ""
        cache_key = str(path)
        if cache_key in self.control_table_file_datetime_cache:
            return self.control_table_file_datetime_cache[cache_key]
        if row_type in {"TRK", "BEF", "AFT", "LOC"}:
            value = self.track_datetime_from_sidecar(path)
            if value:
                self.control_table_file_datetime_cache[cache_key] = value
                return value
        try:
            value = datetime.fromtimestamp(path.stat().st_mtime).strftime("%d.%m.%Y %H:%M")
        except OSError:
            value = ""
        self.control_table_file_datetime_cache[cache_key] = value
        return value

    def track_datetime_from_sidecar(self, image_path):
        sidecar_path = Path(image_path).with_suffix(".json")
        if not sidecar_path.exists():
            return ""
        try:
            metadata = read_photo_metadata(sidecar_path)
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return ""
        if not isinstance(metadata, dict):
            return ""
        for key in ("track_start_time", "start_time", "track_datetime", "media_map_date"):
            value = str(metadata.get(key, "") or "").strip()
            if not value:
                continue
            parsed = self._parse_sidecar_datetime(value)
            if parsed is not None:
                return parsed.strftime("%d.%m.%Y %H:%M")
            return value
        track_date = str(metadata.get("track_date", "") or "").strip()
        if track_date:
            match = re.search(r"\b\d{2}\.\d{2}\.\d{4}\b", track_date)
            return match.group(0) if match else track_date
        return ""

    def _parse_sidecar_datetime(self, value):
        text = str(value or "").strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        for fmt in ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S"):
            try:
                parsed = datetime.strptime(text, fmt)
                return parsed.astimezone() if parsed.tzinfo is not None else parsed
            except ValueError:
                continue
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
        return parsed.astimezone() if parsed.tzinfo is not None else parsed

    @objc.IBAction
    def controlTablePreviewSizeChanged_(self, sender):
        index = int(sender.indexOfSelectedItem())
        if not 0 <= index < len(CONTROL_PREVIEW_SIZE_KEYS):
            return
        selected = self._selected_control_table_indexes()
        visible = self._control_table_visible_model_indexes(buffer_rows=0)
        anchor = min(visible) if visible else None
        self.control_table_preview_size = CONTROL_PREVIEW_SIZE_KEYS[index]
        self.control_table_show_previews = self.control_table_preview_size != "off"
        NSUserDefaults.standardUserDefaults().setObject_forKey_(
            self.control_table_preview_size,
            CONTROL_PREVIEW_PREFERENCE_KEY,
        )
        self._invalidate_control_preview_requests(clear_memory=False)
        table = self.control_table_view
        if table is not None:
            column = table.tableColumnWithIdentifier_(nsstring("preview"))
            geometry = CONTROL_PREVIEW_SIZES[self.control_table_preview_size]
            if column is not None:
                column.setHidden_(self.control_table_preview_size == "off")
                if self.control_table_preview_size != "off":
                    column.setWidth_(float(geometry["column_width"]))
            if self.control_table_view_model_indexes:
                table.noteHeightOfRowsWithIndexesChanged_(
                    NSIndexSet.indexSetWithIndexesInRange_(
                        (0, len(self.control_table_view_model_indexes))
                    )
                )
            self._select_control_table_indexes(selected)
            if anchor is not None:
                self._scroll_control_table_model_row_to_visible(anchor)
            if self.control_table_show_previews:
                self._request_control_preview_neighborhood(anchor or 0)

    @objc.IBAction
    def toggleControlTablePreviews_(self, _sender):
        """Compatibility selector for older nibless UI tests and automation."""
        target = "off" if self.control_table_show_previews else "small"
        if self.control_table_preview_popup is not None:
            self.control_table_preview_popup.selectItemAtIndex_(
                CONTROL_PREVIEW_SIZE_KEYS.index(target)
            )
            self.controlTablePreviewSizeChanged_(self.control_table_preview_popup)

    @objc.IBAction
    def toggleControlTableMediaRows_(self, _sender):
        """Compatibility action: switch between All Rows and No Media."""
        self._set_control_table_filter(
            "all" if self.control_table_filter_key == "no_media" else "no_media"
        )

    def _sync_control_table_filter_popup(self):
        if self.control_table_filter_popup is None:
            return
        keys = [key for key, _label in CONTROL_TABLE_FILTERS]
        try:
            index = keys.index(self.control_table_filter_key)
        except ValueError:
            index = 0
        self.control_table_filter_popup.selectItemAtIndex_(index)
        if self.control_table_reset_filter_button is not None:
            self.control_table_reset_filter_button.setEnabled_(index != 0)

    def _set_control_table_filter(self, filter_key):
        selected_indexes = self._selected_control_table_indexes()
        filter_key = str(filter_key or "all").casefold()
        valid_keys = {key for key, _label in CONTROL_TABLE_FILTERS}
        if filter_key not in valid_keys:
            filter_key = "all"
        anchor_index = control_table_filter_anchor_index(
            self.control_table_rows,
            selected_indexes,
            filter_key,
        )
        self.control_table_filter_key = filter_key
        self.control_table_media_hidden = filter_key == "no_media"
        self._sync_control_table_filter_popup()
        self._reload_control_table()
        if self.control_table_sync_enabled and isinstance(self.slideshow_live_state, dict):
            self._apply_slideshow_live_state()
        elif anchor_index is not None:
            if anchor_index not in self.control_table_model_to_view_index:
                visible = self.control_table_view_model_indexes
                anchor_index = next((index for index in visible if index >= anchor_index),
                                    visible[-1] if visible else None)
            if anchor_index is None:
                return
            self._select_control_table_indexes([anchor_index])
            self._scroll_control_table_model_row_to_visible(anchor_index)

    @objc.IBAction
    def controlTableFilterChanged_(self, sender):
        index = int(sender.indexOfSelectedItem())
        if 0 <= index < len(CONTROL_TABLE_FILTERS):
            self._set_control_table_filter(CONTROL_TABLE_FILTERS[index][0])

    @objc.IBAction
    def resetControlTableFilter_(self, _sender):
        self.control_table_visible_tracks_only = False
        visibility_popup = getattr(self, "control_track_visibility_popup", None)
        if visibility_popup is not None:
            visibility_popup.selectItemAtIndex_(0)
        self._set_control_table_filter("all")

    def _set_control_table_sync_enabled(self, enabled, *, message=None):
        self.control_table_sync_enabled = bool(enabled)
        if enabled:
            self._apply_slideshow_live_state()
        if message and (not enabled or self.control_table_sync_enabled):
            self.set_status(message)

    def _suspend_control_table_sync(self, reason):
        if not self.control_table_sync_enabled:
            return
        self._set_control_table_sync_enabled(
            False,
            message=(
                "Show following stopped while editing. Press Jump to Show to return to the live row."
                if reason == "editing"
                else "Show following stopped after manual selection."
            ),
        )

    def _request_slideshow_row_jump(self, row_index):
        """Send one exact-row jump to the running player."""
        if not slideshow_process_is_running(self.slideshow_process):
            self._set_control_table_sync_enabled(
                False,
                message="Show following stopped because the slide show is no longer running.",
            )
            return False
        if self.slideshow_command_file is None or self.control_table_path is None:
            self._set_control_table_sync_enabled(
                False,
                message="Show following stopped because the player command channel is unavailable.",
            )
            return False
        self.slideshow_command_sequence = max(
            time.time_ns(),
            self.slideshow_command_sequence + 1,
        )
        payload = {
            "version": 1,
            "sequence": self.slideshow_command_sequence,
            "command": "jump",
            "row": int(row_index),
            "control_file": str(self.control_table_path.resolve(strict=False)),
        }
        try:
            atomic_write_json(self.slideshow_command_file, payload)
        except OSError as exc:
            self._set_control_table_sync_enabled(
                False,
                message=f"Could not send the slide-show jump: {exc}",
            )
            return False
        self.set_status(f"Jumping the slide show to control-file row {int(row_index) + 1}.")
        return True

    def _handle_following_control_table_selection(self):
        """Jump on a unique manual selection while follow mode remains active."""
        indexes = self._selected_control_table_indexes()
        live_row = (
            self.slideshow_live_state.get("active_row")
            if isinstance(self.slideshow_live_state, dict)
            else None
        )
        action = control_table_follow_selection_action(
            self.control_table_sync_enabled,
            indexes,
            live_row,
        )
        if action == "inactive":
            return False
        if action == "stop":
            self._suspend_control_table_sync("selection")
            return True
        if action == "jump":
            self._request_slideshow_row_jump(indexes[0])
        return True

    @objc.IBAction
    def jumpControlTableToShow_(self, _sender):
        if not slideshow_process_is_running(self.slideshow_process):
            self._set_control_table_sync_enabled(False)
            self.set_status("No running slide show is available to jump to.")
            return
        self._set_control_table_sync_enabled(
            True,
            message=(
                "Following the running slide show."
                if isinstance(self.slideshow_live_state, dict)
                else "Waiting for the running slide show to publish its current row."
            ),
        )

    def _apply_slideshow_live_state(self):
        if not self.control_table_sync_enabled or not isinstance(self.slideshow_live_state, dict):
            return
        state = self.slideshow_live_state
        if self.control_table_path is None:
            return
        if self.control_table_dirty:
            self._set_control_table_sync_enabled(
                False,
                message="Show following stopped because the editor has unsaved control-file changes.",
            )
            return
        try:
            running_path = Path(str(state.get("control_file", ""))).resolve(strict=False)
        except (TypeError, ValueError):
            return
        if running_path != self.control_table_path.resolve(strict=False):
            self._set_control_table_sync_enabled(
                False,
                message="Show following stopped because the editor contains another control file.",
            )
            return
        signature = state.get("control_file_signature")
        current = control_file_signature(self.control_table_path)
        if (
            isinstance(signature, dict)
            and current is not None
            and (int(signature.get("size", -1)), int(signature.get("mtime_ns", -1)))
            != (current[1], current[2])
        ):
            self._set_control_table_sync_enabled(
                False,
                message="Show following stopped because the control file changed after playback started.",
            )
            return
        row_index = state.get("active_row")
        if not isinstance(row_index, int) or not 0 <= row_index < len(self.control_table_rows):
            return
        visible = self.control_table_view_model_indexes
        if row_index not in self.control_table_model_to_view_index:
            preceding = [index for index in visible if index <= row_index]
            row_index = preceding[-1] if preceding else (visible[0] if visible else None)
        if row_index is None:
            return
        self._select_control_table_indexes([row_index])
        self._scroll_control_table_model_row_to_visible(row_index)

    def control_media_items(self):
        items = []
        current_date = ""
        for index, row in enumerate(self.control_table_rows):
            row_type = str(row.get("type", "")).upper()
            if row_type == "DAT":
                current_date = str(row.get("name", ""))
                continue
            if not is_media_row_type(row_type):
                continue
            path = self.resolve_control_row_path(row)
            if path is None or not path.exists():
                continue
            kind = "video" if row_type == "VID" else "image"
            time_text = str(row.get("time", ""))
            date_time_text = " ".join(part for part in (current_date, time_text) if part).strip()
            items.append({
                "index": index,
                "row": row,
                "path": path,
                "kind": kind,
                "name": str(row.get("name", "")),
                "time": date_time_text,
                "gps": str(row.get("gps", "")),
                "place": str(row.get("place", "")),
                "is_map": row_type not in {"IMG", "VID"},
            })
        return items

    def project_media_items(self):
        project_dir = self.current_project_dir
        if project_dir is None or not project_dir.exists():
            return []
        items = []
        media_paths = sorted(
            discover_project_media(project_dir, MEDIA_EXTENSIONS),
            key=lambda path: str(path).casefold(),
        )
        for index, path in enumerate(media_paths):
            row_type = "VID" if path.suffix.lower() in VIDEO_EXTENSIONS else "IMG"
            metadata = self.metadata_for_project_media_path(path)
            time_text = metadata.get("time", "")
            gps_text = metadata.get("gps", "")
            place_text = metadata.get("place", "")
            items.append({
                "index": index,
                "row": {
                    "type": row_type,
                    "name": str(path.relative_to(project_dir)),
                    "time": time_text,
                    "gps": gps_text,
                    "place": place_text,
                },
                "path": path.resolve(strict=False),
                "kind": "video" if row_type == "VID" else "image",
                "image": None,
                "name": str(path.relative_to(project_dir)),
                "metadata": metadata.get("metadata", "Invalid"),
                "metadata_reason": metadata.get("metadata_reason", ""),
                "freshness": metadata.get("freshness", "Unknown"),
                "time": time_text,
                "gps": gps_text,
                "place": place_text,
                "sort_name": path.name.lower(),
                "sort_datetime": metadata.get("sort_datetime"),
            })
        return items

    def _stop_project_media_watcher(self):
        watcher = self.project_media_watcher
        self.project_media_watcher = None
        if watcher is not None:
            watcher.stop()
        watcher = self.project_gpx_watcher
        self.project_gpx_watcher = None
        if watcher is not None:
            watcher.stop()

    def _start_project_media_watcher(self):
        self._stop_project_media_watcher()
        if (
            self.hosted_by_adventure_map
            or self.current_project_dir is None
            or self.current_project_file is None
            or not self.current_project_dir.is_dir()
        ):
            return
        self.project_media_watch_seen_paths = set()

        def discovered(paths, initial):
            payload = {
                "paths": [str(path) for path in paths],
                "initial": bool(initial),
            }
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "handleProjectMediaDiscovery:", payload, False
            )

        self.project_media_watcher = ProjectMediaWatcher(
            self.current_project_dir,
            discovered,
            extensions=MEDIA_EXTENSIONS,
            excluded_directories=GENERATED_DIRECTORY_NAMES | {
                "audio", "narration", "trackimages", ".mycamino", "cache", "caches",
            },
            reconciliation_seconds=60.0,
            stability_seconds=1.0,
        )
        self.project_media_watcher.start()

        def discovered_gpx(paths, initial):
            if initial:
                return
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "handleProjectGPXDiscovery:", [str(path) for path in paths], False
            )

        self.project_gpx_watcher = ProjectMediaWatcher(
            self.current_project_dir,
            discovered_gpx,
            extensions={".gpx"},
            excluded_directories=GENERATED_DIRECTORY_NAMES | {
                "audio", "narration", "trackimages", ".mycamino", "cache", "caches",
            },
            reconciliation_seconds=60.0,
            stability_seconds=1.0,
        )
        self.project_gpx_watcher.start()

    def handleProjectGPXDiscovery_(self, raw_paths):
        if self.current_project_file is None or self.current_project_dir is None:
            return
        referenced = self._gpx_field_basename()
        if not referenced or (self.current_project_dir / referenced).is_file():
            return
        paths = [Path(value).resolve(strict=False) for value in raw_paths]
        if not paths:
            return
        recovery = recover_missing_adventure_gpx(
            self.current_project_file,
            self._collect_project_payload(),
            preferred_candidate=paths[0],
        )
        if recovery.action == "accepted":
            self.load_project_configuration(self.current_project_file, flush_current=False)

    def _included_control_media_names(self):
        control_path = self._control_file_path()
        if control_path is None or not control_path.is_file():
            return []
        if self.control_table_path == control_path and self.control_table_rows:
            rows = self.control_table_rows
        else:
            try:
                rows = [
                    parse_slideshow_control_line(line)
                    for line in control_path.read_text(encoding="utf-8").splitlines()
                ]
            except OSError:
                return []
        return [
            str(row.get("name", ""))
            for row in rows
            if str(row.get("type", "")).upper() in {"IMG", "VID"}
        ]

    def _new_control_media_candidates(self, paths):
        control_path = self._control_file_path()
        if control_path is None or not control_path.is_file():
            return list(paths)
        inventory = load_control_media_inventory(control_path)
        memberships = classify_project_media(
            inventory,
            paths,
            self._included_control_media_names(),
        )
        return [
            item.media_path
            for item in memberships
            if item.state in {"new", "unclassified"}
        ]

    def _new_media_needs_weather_decision(self, paths):
        if self.weather_consent != "unasked":
            return False
        for path in paths:
            status, _metadata, _reason = validate_media_sidecar(path)
            if status != "available":
                return True
        return False

    def _request_discovered_media_weather_choice(self, *, purpose=None):
        alert = NSAlert.alloc().init()
        alert.setMessageText_("Add historical weather to report checkpoints?" if purpose else
                              "Add historical weather to new media?")
        information = ("Weather lookup sends checkpoint coordinates and times to Open-Meteo. " if purpose else
                       "Weather lookup sends media coordinates and exposure times to Open-Meteo. ")
        alert.setInformativeText_(
            information +
            "Free non-commercial access needs no account or API key. Customer access "
            "requires an Open-Meteo account, a suitable paid plan, and an API key. "
            "Open-Meteo attribution is required for either choice. "
            "This choice is remembered and can be changed in Settings."
        )
        alert.addButtonWithTitle_("Include Weather (Free)")
        alert.addButtonWithTitle_("Customer Account")
        alert.addButtonWithTitle_("No Weather")
        while True:
            response = int(alert.runModal())
            if response == 1000:
                self.weather_consent = "free"
                self.parameters["weather.enabled"] = True
                self.parameters["weather.access"] = "free"
                break
            if response == 1001:
                credential = str(self.parameters.get("weather.credential_id", "default"))
                if not request_open_meteo_api_key(credential):
                    continue
                self.weather_consent = "customer"
                self.parameters["weather.enabled"] = True
                self.parameters["weather.access"] = "customer"
                break
            self.weather_consent = "disabled"
            self.parameters["weather.enabled"] = False
            break
        self.mark_dirty(immediate=True)
        return True

    def handleProjectMediaDiscovery_(self, payload):
        paths = [
            Path(value).resolve(strict=False)
            for value in payload.get("paths", [])
            if Path(value).is_file()
        ]
        unseen = [path for path in paths if path not in self.project_media_watch_seen_paths]
        self.project_media_watch_seen_paths.update(paths)
        candidates = self._new_control_media_candidates(unseen)
        if not candidates:
            return
        self.pending_discovered_media.update(candidates)
        self.processPendingDiscoveredMedia_(None)

    def processPendingDiscoveredMedia_(self, _sender):
        self.discovered_media_retry_scheduled = False
        if not self.pending_discovered_media:
            return
        if self.geolocations_thread is not None and self.geolocations_thread.is_alive():
            if self.discovered_media_retry_scheduled:
                return
            self.discovered_media_retry_scheduled = True
            self.performSelector_withObject_afterDelay_(
                "processPendingDiscoveredMedia:", None, 1.0
            )
            return
        candidates = sorted(
            self.pending_discovered_media, key=lambda path: str(path).casefold()
        )
        self.pending_discovered_media.clear()
        if self._new_media_needs_weather_decision(candidates):
            if not self._request_discovered_media_weather_choice():
                self.pending_discovered_media.update(candidates)
                return
        self.set_status(f"Preparing {len(candidates)} newly discovered media file(s)...")
        self._start_automatic_media_metadata(
            candidates,
            generate_maps=False,
            record_as_imported=False,
        )

    def _create_initial_control_from_project_media(self):
        project_dir = self.current_project_dir
        control_path = self._control_file_path()
        if project_dir is None or control_path is None:
            return False
        plan = self._project_map_plan()
        if plan is None:
            return False
        control_text = project_control_plan_text(plan)
        write_text_atomic(control_path, control_text)
        self.current_control_file = control_path
        self.control_file_field.setStringValue_(control_path.name)
        self.load_slideshow_control_file(control_path, force_reload=True)
        rows = [
            parse_slideshow_control_line(line)
            for line in control_text.splitlines()
            if line.strip()
        ]
        self._sync_control_media_inventory(control_path, rows, control_text=control_text)
        self.mark_dirty(immediate=True)
        return True

    def finishDiscoveredMediaMetadata_(self, paths):
        pending = [Path(value).resolve(strict=False) for value in (paths or [])]
        control_path = self._control_file_path()
        if control_path is not None and control_path.is_file():
            self.reviewDiscoveredMediaPaths_(pending)
            return
        try:
            created = self._create_initial_control_from_project_media()
        except (OSError, ValueError, TypeError) as exc:
            show_alert("Could not create the initial control file.", str(exc))
            return
        if created:
            self.editControlFile_(None)

    def reviewDiscoveredMediaPaths_(self, paths):
        """Open or extend the retained review for one prepared discovery batch."""
        pending = [Path(value).resolve(strict=False) for value in (paths or [])]
        review_open = bool(
            self.media_update_preview_window is not None
            and self.media_update_preview_window.isVisible()
            and self.control_file_update_plan is not None
        )
        if review_open:
            self._start_control_file_update_analysis(
                paths=pending,
                imported_paths=pending,
                append=True,
            )
        else:
            self._start_control_file_update_analysis(imported_paths=pending)

    def included_control_media_names(self):
        control_file_path = self._control_file_path()
        rows = self.control_table_rows
        if control_file_path is not None and control_file_path.exists():
            try:
                rows = [
                    parse_slideshow_control_line(line)
                    for line in control_file_path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
            except OSError:
                rows = self.control_table_rows
        names = set()
        for row in rows:
            if str(row.get("type", "")).upper() in {"IMG", "VID"}:
                names.add(filename_comparison_key(Path(str(row.get("name", "")).strip()).name, case_sensitive=False))
        return names

    def media_browser_table_rows(self):
        included_names = self.included_control_media_names()
        rows = []
        items = self.project_media_items()
        names = FilenameIndex((Path(item["path"]) for item in items), case_sensitive=False)
        for index, item in enumerate(items):
            path = Path(item["path"])
            row_type = "VID" if path.suffix.lower() in VIDEO_EXTENSIONS else "IMG"
            included = filename_comparison_key(path.name, case_sensitive=False) in included_names
            rows.append({
                "included": ("ambiguous" if names.match(path.name).status == "ambiguous" else "yes") if included else "",
                "type": row_type,
                "metadata": str(item.get("metadata", "Invalid")),
                "freshness": str(item.get("freshness", "Unknown")),
                "name": path.name,
                "time": str(item.get("time", "")),
                "gps": str(item.get("gps", "")),
                "place": str(item.get("place", "")),
            })
            item["index"] = index
        return self.sorted_media_browser_rows_and_items(rows, items)

    def sorted_media_browser_rows_and_items(self, rows, items):
        column = self.media_browser_sort_column or "name"
        ascending = bool(self.media_browser_sort_ascending)

        def sort_value(pair):
            row, item = pair
            if column == "included":
                return (0 if row.get("included") else 1, row.get("name", "").lower())
            if column == "time":
                timestamp = item.get("sort_datetime")
                try:
                    date_value = timestamp.timestamp() if timestamp is not None else float("inf")
                except (AttributeError, OSError, OverflowError, ValueError):
                    date_value = float("inf")
                return (date_value, row.get("name", "").lower())
            return (str(row.get(column, "")).lower(), row.get("name", "").lower())

        pairs = list(zip(rows, items))
        if column == "time":
            dated_pairs = [pair for pair in pairs if pair[1].get("sort_datetime") is not None]
            undated_pairs = [pair for pair in pairs if pair[1].get("sort_datetime") is None]
            dated_pairs.sort(key=sort_value, reverse=not ascending)
            undated_pairs.sort(key=lambda pair: pair[0].get("name", "").lower())
            pairs = dated_pairs + undated_pairs
        else:
            pairs.sort(key=sort_value, reverse=not ascending)
        sorted_rows = []
        sorted_items = []
        for index, (row, item) in enumerate(pairs):
            sorted_rows.append(row)
            item["index"] = index
            sorted_items.append(item)
        return sorted_rows, sorted_items

    def metadata_for_project_media_path(self, path):
        media_path = Path(path)
        status, metadata, reason = validate_media_sidecar(media_path)
        if status != "available" or not isinstance(metadata, dict):
            return {
                "metadata": "Missing" if status == "missing" else "Invalid",
                "freshness": "Missing" if status == "missing" else "Invalid",
                "metadata_reason": str(reason or ""),
                "time": "",
                "gps": "",
                "place": "",
                "sort_datetime": None,
            }

        sort_datetime = None
        time_text = ""
        datetime_text = str(metadata.get("datetime_iso", "")).strip()
        if datetime_text:
            try:
                sort_datetime = datetime.fromisoformat(datetime_text.replace("Z", "+00:00"))
                time_text = sort_datetime.astimezone().strftime("%d.%m.%Y %H:%M")
            except ValueError:
                return {
                    "metadata": "Invalid",
                    "freshness": "Invalid",
                    "metadata_reason": "sidecar has no valid exposure date/time",
                    "time": "",
                    "gps": "",
                    "place": "",
                    "sort_datetime": None,
                }

        latitude = metadata.get("latitude")
        longitude = metadata.get("longitude")
        gps_text = ""
        try:
            if latitude is not None and longitude is not None:
                gps_text = f"{float(latitude):.6f}, {float(longitude):.6f}"
        except (TypeError, ValueError):
            gps_text = ""
        place = metadata.get("place")
        place_text = str(place).strip() if isinstance(place, str) and not is_missing_place_text(place) else ""
        return {
            "metadata": "Available",
            "freshness": media_sidecar_freshness(media_path, metadata).title(),
            "metadata_reason": "",
            "time": time_text,
            "gps": gps_text,
            "place": place_text,
            "weather": compact_weather_summary(metadata),
            "sort_datetime": sort_datetime,
        }

    @objc.python_method
    def adventure_media_viewer(self):
        host = getattr(self, "adventure_map_host", None)
        return shared_media_viewer(host if host is not None else self)

    def show_media_viewer_item(self, index, items=None, *, control_items=None):
        rows = list(items) if items is not None else (control_items if control_items is not None else self.control_media_items())
        if not rows:
            show_alert("No media file is available for the selected row.")
            return
        control_path = self.control_table_path if items is None else None
        control_rows = self.control_table_rows if control_path is not None else None

        def select(item):
            if control_rows is None or self.control_table_path != control_path or self.control_table_rows is not control_rows:
                return
            row = item["index"]
            if not (0 <= row < len(control_rows)) or control_rows[row] is not item["row"]:
                return
            self._select_control_table_indexes([row])
            self._scroll_control_table_model_row_to_visible(row)
            host = getattr(self, "adventure_map_host", None)
            if host is not None:
                host.apply_control_media_selection(self, [] if item.get("is_map") else [item["path"]])

        self.adventure_media_viewer().show_items(
            rows, index, sortable=items is not None, selection_callback=select if control_rows is not None else None,
        )
        NSApp().activateIgnoringOtherApps_(True)

    @objc.IBAction
    def openSelectedControlMedia_(self, _sender):
        indexes = self._selected_control_table_indexes()
        if not indexes:
            return
        items = self.control_media_items()
        media_indexes = [item["index"] for item in items]
        selected_index = next((index for index in indexes if index in media_indexes), None)
        if selected_index is None:
            show_alert("Selected row has no associated media file.")
            return
        self.show_media_viewer_item(media_indexes.index(selected_index), control_items=items)

    def selectedControlRowsHaveViewableFiles(self):
        """Return whether the current table selection resolves to a file."""
        for index in self._selected_control_table_indexes():
            if index < 0 or index >= len(self.control_table_rows):
                continue
            row = self.control_table_rows[index]
            if not is_media_row_type(str(row.get("type", ""))):
                continue
            path = self.resolve_control_row_path(row)
            if path is not None and path.is_file():
                return True
        return False

    def selectedControlRowsCanStartSlideShow(self):
        """Return whether one selected model row can be used as a player start."""
        indexes = self._selected_control_table_indexes()
        return bool(
            indexes
            and self.control_table_path is not None
            and self.control_table_path.is_file()
        )

    def selectedControlRowsAreImagesOrVideos(self):
        indexes = self._selected_control_table_indexes()
        return bool(indexes) and all(
            0 <= index < len(self.control_table_rows)
            and str(self.control_table_rows[index].get("type", "")).upper() in {"IMG", "VID"}
            for index in indexes
        )

    def selectedControlRowIsCaption(self):
        indexes = self._selected_control_table_indexes()
        return bool(
            len(indexes) == 1
            and 0 <= indexes[0] < len(self.control_table_rows)
            and str(self.control_table_rows[indexes[0]].get("type", "")).upper() == "CAP"
        )

    @objc.IBAction
    def editSelectedCaption_(self, _sender):
        """Edit multiline caption text and placement without exposing escapes."""
        if self._control_table_update_locked():
            return
        indexes = self._selected_control_table_indexes()
        if len(indexes) != 1:
            return
        index = indexes[0]
        row = self.control_table_rows[index]
        try:
            directive = parse_caption_parameters(str(row.get("name", "")))
        except CaptionSyntaxError:
            directive = parse_caption_parameters("Caption")
        accessory = NSView.alloc().initWithFrame_(NSMakeRect(0.0, 0.0, 460.0, 190.0))
        vertical = NSPopUpButton.alloc().initWithFrame_pullsDown_(NSMakeRect(0.0, 160.0, 140.0, FIELD_HEIGHT), False)
        vertical.addItemsWithTitles_(["Top", "Middle", "Bottom"])
        vertical.selectItemWithTitle_(directive.vertical.title())
        horizontal = NSPopUpButton.alloc().initWithFrame_pullsDown_(NSMakeRect(150.0, 160.0, 140.0, FIELD_HEIGHT), False)
        horizontal.addItemsWithTitles_(["Left", "Center", "Right"])
        horizontal.selectItemWithTitle_(directive.horizontal.title())
        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(0.0, 0.0, 460.0, 150.0))
        scroll.setHasVerticalScroller_(True)
        text_view = NSTextView.alloc().initWithFrame_(scroll.bounds())
        text_view.setString_(directive.text)
        text_view.setFont_(NSFont.systemFontOfSize_(14.0))
        disable_field_editor_text_checking(text_view)
        scroll.setDocumentView_(text_view)
        accessory.addSubview_(vertical)
        accessory.addSubview_(horizontal)
        accessory.addSubview_(scroll)
        alert = NSAlert.alloc().init()
        alert.setMessageText_("Edit photo/video caption")
        alert.setInformativeText_("The caption applies only to the immediately following enabled photo or video.")
        alert.setAccessoryView_(accessory)
        alert.addButtonWithTitle_("Apply")
        alert.addButtonWithTitle_("Cancel")
        if int(alert.runModal()) != 1000:
            return
        candidate = CaptionDirective(
            str(text_view.string()),
            str(vertical.titleOfSelectedItem()).casefold(),
            str(horizontal.titleOfSelectedItem()).casefold(),
        )
        if not candidate.text.strip():
            show_alert("Caption text cannot be empty.")
            return
        self._push_control_table_undo()
        row["name"] = serialize_caption_parameters(candidate)
        self._reload_control_table()
        self._select_control_table_indexes([index])

    def selectedControlRowsAreHidden(self):
        indexes = self._selected_control_table_indexes()
        return bool(indexes) and all(
            0 <= index < len(self.control_table_rows)
            and bool(self.control_table_rows[index].get("disabled"))
            for index in indexes
        )

    @objc.IBAction
    def toggleHiddenControlRows_(self, _sender):
        """Hide or restore selected image/video rows without deleting them."""
        if self._control_table_update_locked():
            return
        media_indexes = [
            index for index in self._selected_control_table_indexes()
            if 0 <= index < len(self.control_table_rows)
            and str(self.control_table_rows[index].get("type", "")).upper() in {"IMG", "VID"}
        ]
        if not media_indexes:
            return
        hide = not all(bool(self.control_table_rows[index].get("disabled")) for index in media_indexes)
        self._push_control_table_undo()
        for index in media_indexes:
            self.control_table_rows[index]["disabled"] = hide
        self._reload_control_table()
        self._select_control_table_indexes(media_indexes)

    @objc.IBAction
    def startSlideShowFromSelectedControlRow_(self, _sender):
        """Launch the player once at the selected control-file model row."""
        indexes = self._selected_control_table_indexes()
        if not indexes or self.control_table_path is None:
            show_alert("Select a control-file row first.")
            return
        if self.slideshow_process is not None and self.slideshow_process.poll() is None:
            self.set_status("Slide show is already running.")
            return
        if self.control_table_dirty:
            if self.control_table_window is not None:
                self.control_table_window.makeFirstResponder_(None)
            alert = NSAlert.alloc().init()
            alert.setMessageText_("Save control-file changes and start here?")
            alert.setInformativeText_(
                "The slide show can start at the selected row after the current edits are saved."
            )
            alert.addButtonWithTitle_("Save and Start")
            alert.addButtonWithTitle_("Cancel")
            if int(alert.runModal()) != 1000:
                return
            if not self._save_control_table_changes():
                return
        control_path = self._control_file_path()
        if (
            control_path is None
            or control_path.resolve(strict=False)
            != self.control_table_path.resolve(strict=False)
        ):
            show_alert(
                "The editor is not showing the active control file.",
                "Select this control file in the main window before starting the slide show.",
            )
            return
        try:
            lines = [
                line.strip()
                for line in control_path.read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        except OSError as exc:
            show_alert("Could not read the slide show control file.", str(exc))
            return
        row_index = min(indexes)
        if not 0 <= row_index < len(lines):
            show_alert("The selected control-file row is no longer available.")
            return
        if row_index in getattr(self, "control_table_hidden_track_rows", ()) and not self.parameters.get(
            "slideshow.include_hidden_tracks", False
        ):
            show_alert("This row belongs to a hidden track.",
                       "Show the track in the Track Editor, or enable Include hidden tracks in slideshow in Settings.")
            return
        try:
            control_stat = control_path.stat()
        except OSError as exc:
            show_alert("Could not inspect the slide show control file.", str(exc))
            return
        transient_position = {
            "version": SLIDESHOW_CHECKPOINT_VERSION,
            "completed": False,
            "control_file": str(control_path.resolve(strict=False)),
            "control_file_identity": {
                "path": str(control_path.resolve(strict=False)),
                "size": int(control_stat.st_size),
                "mtime_ns": int(control_stat.st_mtime_ns),
            },
            "playlist_index": row_index,
            "line_text": lines[row_index],
        }
        self._start_slide_show(
            continue_previous=False,
            transient_resume_position=transient_position,
        )

    @objc.IBAction
    def openSelectedControlRowsInFinder_(self, _sender):
        """Reveal selected control-file media or map files in Finder."""
        paths = []
        seen = set()
        for index in self._selected_control_table_indexes():
            if index < 0 or index >= len(self.control_table_rows):
                continue
            row = self.control_table_rows[index]
            if not is_media_row_type(str(row.get("type", ""))):
                continue
            path = self.resolve_control_row_path(row)
            if path is None or not path.is_file():
                continue
            resolved = path.resolve(strict=False)
            if str(resolved) not in seen:
                paths.append(resolved)
                seen.add(str(resolved))
        if not paths:
            show_alert("Selected row has no associated file.")
            return
        urls = [NSURL.fileURLWithPath_(str(path)) for path in paths]
        NSWorkspace.sharedWorkspace().activateFileViewerSelectingURLs_(urls)
        self.set_status(f"Opened Finder with {len(paths)} selected file(s).")

    def close_media_viewer(self):
        if self.media_viewer is not None:
            self.media_viewer.close_(None)

    def move_control_rows_by_drag(self, drop_row):
        if self._control_table_update_locked():
            return False
        indexes = sorted(index for index in self.control_table_drag_indexes if 0 <= index < len(self.control_table_rows))
        self.control_table_drag_indexes = []
        if not indexes:
            return False
        drop_row = max(0, min(int(drop_row), len(self.control_table_rows)))
        if drop_row in indexes or drop_row == indexes[-1] + 1:
            return False
        self._push_control_table_undo()
        moving_rows = [self.control_table_rows[index] for index in indexes]
        remaining_rows = [
            row for index, row in enumerate(self.control_table_rows)
            if index not in set(indexes)
        ]
        adjusted_drop_row = drop_row - sum(1 for index in indexes if index < drop_row)
        self.control_table_rows = (
            remaining_rows[:adjusted_drop_row]
            + moving_rows
            + remaining_rows[adjusted_drop_row:]
        )
        self._reload_control_table()
        self._select_control_table_indexes(range(adjusted_drop_row, adjusted_drop_row + len(moving_rows)))
        return True

    def _show_control_table_window(self, path):
        """Raise the retained editor without rebuilding its table model."""
        self._ensure_control_table_window()
        self.control_table_window.setTitle_(f"Slide Show Control File: {Path(path).name}")
        self.control_table_window.makeKeyAndOrderFront_(None)
        self.control_table_window.displayIfNeeded()
        NSApp().activateIgnoringOtherApps_(True)

    def refreshControlFileDisplayAfterOpen_(self, _sender):
        """Finish nonessential control-file status work after the editor is visible."""
        pending = self.control_table_pending_refresh
        self.control_table_pending_refresh = None
        if pending is None:
            return
        pending_path, control_lines = pending
        if self.control_table_path is None:
            return
        if self.control_table_path.resolve(strict=False) != pending_path.resolve(strict=False):
            return
        active_path = self._control_file_path()
        if active_path is None or active_path.resolve(strict=False) != pending_path.resolve(strict=False):
            return
        self.refresh_control_file_display(
            rows=self.control_table_rows,
            control_lines=control_lines,
        )

    @objc.python_method
    def _set_control_simplification_hint(self, message=""):
        label = getattr(self, "control_table_hint_label", None)
        if label is not None:
            label.setStringValue_(message or _CONTROL_TABLE_SHORTCUTS)
            label.setToolTip_(
                f"{message}\n\n{_CONTROL_TABLE_SHORTCUTS}" if message else _CONTROL_TABLE_SHORTCUTS
            )

    @objc.python_method
    def _control_simplification_gpx_dirty(self):
        embedded = getattr(getattr(self, "adventure_map_host", None), "gpx_controller", None)
        if embedded is None:
            embedded = getattr(self, "gpx_editor_controller", None)
        return bool(getattr(embedded, "dirty", False))

    @objc.python_method
    def _queue_open_control_simplification(self, lines):
        from slideshow_stages import has_deprecated_track_rows

        signature = self.control_table_file_signature
        pending = getattr(self, "open_control_simplification_request", None)
        if (signature and Path(signature[0]).suffix.lower() == ".lst"
                and (pending is None or pending[0] != signature)
                and signature != getattr(self, "open_control_simplification_inflight", None)
                and has_deprecated_track_rows(str(line).strip() for line in lines)):
            if self.control_table_dirty:
                self._set_control_simplification_hint(
                    "Save or revert the control-file edits before reviewing older track rows."
                )
                return
            if signature in _checked_control_simplifications:
                self._set_control_simplification_hint("The cleanup review for this file was already offered this session.")
                return
            self.open_control_simplification_request = (signature, None)
            self._set_control_simplification_hint("Checking older track rows for safe cleanup...")
            self.performSelector_withObject_afterDelay_("offerOpenControlSimplification:", None, 0.1)

    def offerOpenControlSimplification_(self, _sender):
        request = getattr(self, "open_control_simplification_request", None)
        if request is None:
            return
        signature, result = request
        path = Path(signature[0])
        if (getattr(self, "lifecycle_retired", False)
                or path != self.control_table_path or signature != self.control_table_file_signature
                or self.control_table_window is None or not self.control_table_window.isVisible()
                or signature in _checked_control_simplifications):
            self.open_control_simplification_request = None
            return
        if self.control_table_dirty:
            self.open_control_simplification_request = None
            self._set_control_simplification_hint(
                "Save or revert the control-file edits before reviewing older track rows."
            )
            return
        waiting = ""
        if self._control_simplification_gpx_dirty():
            # The saved track timeline cannot prove equivalence for unsaved edits.
            self.open_control_simplification_request = (signature, None)
            waiting = "Waiting for GPX edits to be saved before checking older track rows."
        elif slideshow_process_is_running(getattr(self, "slideshow_process", None)):
            waiting = "Stop the slideshow to review older track rows."
        elif (self.geolocations_running
                or getattr(self, "slideshow_dependency_preflight_running", False)
                or getattr(self, "media_review_map_preparation", None)
                or getattr(self, "media_update_analysis_append", False)
                or getattr(self, "pending_slideshow_after_map_generation", None)
                or (self.media_update_preview_window is not None and self.media_update_preview_window.isVisible())):
            waiting = "Waiting for the current control-file or map operation before reviewing older track rows."
        elif result == _RECHECK_CONTROL_AFTER_STATUS:
            if self.project_status_pending:
                waiting = "Waiting for project status before retrying the cleanup check..."
            else:
                result = None
        if waiting:
            self._set_control_simplification_hint(waiting)
            self.performSelector_withObject_afterDelay_("offerOpenControlSimplification:", None, 0.5)
            return
        self.open_control_simplification_request = None
        if control_file_signature(path) != signature:
            self._set_control_simplification_hint("The control file changed on disk. Reopen it to check the current rows.")
            return
        if result is not None:
            plan, *errors = result
            if plan is not None and plan.media.control_signature == signature[1:]:
                self.media_update_plan = plan.media
                self.control_file_update_plan = plan
                if self.show_media_update_preview():
                    _checked_control_simplifications.add(signature)
                    self._set_control_simplification_hint()
            elif errors and errors[0]:
                self._set_control_simplification_hint(f"Could not check older track rows: {errors[0]}")
            elif getattr(self, "project_status_pending", False):
                # If preparation is making the inputs current, retry once it ends.
                self.open_control_simplification_request = (signature, _RECHECK_CONTROL_AFTER_STATUS)
                self._set_control_simplification_hint("Waiting for project status before retrying the cleanup check...")
                self.performSelector_withObject_afterDelay_("offerOpenControlSimplification:", None, 0.5)
            else:
                self._set_control_simplification_hint(
                    "Older rows kept: no safe cleanup was found with the current saved track data."
                )
            return
        gpx = self._current_single_gpx_path()
        summary = self._tracks_summary_json_path()
        if not gpx or not summary:
            self._set_control_simplification_hint(
                "Checking older track rows requires a saved GPX and its track summary."
            )
            return
        self._set_control_simplification_hint("Checking older track rows for safe cleanup...")
        project = self.current_project_dir or path.parent
        token = getattr(self, "open_control_simplification_generation", 0) + 1
        self.open_control_simplification_generation = token
        self.open_control_simplification_inflight = signature
        self.open_control_simplification_token = token

        def analyze():
            try:
                result = (analyze_open_control_simplification(project, path, summary, gpx),)
            except Exception as exc:
                result = (None, str(exc) or type(exc).__name__)
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "openControlSimplificationReady:", (signature, token, result), False)

        self.control_simplification_thread = threading.Thread(
            target=analyze, name="control-file-simplification", daemon=True)
        self.control_simplification_thread.start()

    def openControlSimplificationReady_(self, result):
        signature, token, outcome = result
        if token != getattr(self, "open_control_simplification_token", None):
            return
        self.open_control_simplification_inflight = self.open_control_simplification_token = None
        pending = getattr(self, "open_control_simplification_request", None)
        if pending is None or pending[0] == tuple(signature):
            self.open_control_simplification_request = (tuple(signature), tuple(outcome))
            self.offerOpenControlSimplification_(None)

    def load_slideshow_control_file(self, control_file_path, force_reload=False):
        path = Path(control_file_path).expanduser().resolve(strict=False)
        recovery_path = control_table_recovery_path(path)
        recovery_is_newer = control_file_recovery_is_newer(path, recovery_path)
        current_signature = control_file_signature(path)
        same_loaded_path = bool(
            self.control_table_path is not None
            and self.control_table_path.resolve(strict=False) == path
        )
        if (
            not force_reload
            and same_loaded_path
            and self.control_table_window is not None
            and (self.control_table_dirty or (
                not recovery_is_newer and current_signature is not None
                and current_signature == self.control_table_file_signature
            ))
        ):
            self._show_control_table_window(path)
            self._queue_open_control_simplification(
                serialize_slideshow_control_row(row) for row in self.control_table_rows
                if row.get("type") in {"CTX", "BEF", "AFT"}
            )
            return True

        source_path = path
        if recovery_is_newer:
            alert = NSAlert.alloc().init()
            alert.setMessageText_("Unsaved control-file edits were found.")
            alert.setInformativeText_(
                "The previous editing session did not save these changes. Restore the autosaved version?"
            )
            alert.addButtonWithTitle_("Restore")
            alert.addButtonWithTitle_("Ignore")
            if int(alert.runModal()) == 1000:
                source_path = recovery_path
            else:
                recovery_path.unlink(missing_ok=True)
        try:
            lines = source_path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            show_alert("Could not load slide show control file.", str(exc))
            return False
        self.control_table_path = path
        self.control_table_rows = [parse_slideshow_control_line(line) for line in lines if line.strip()]
        self.control_table_undo_stack = []
        self.control_table_redo_stack = []
        self.control_table_dirty = source_path == recovery_path
        self.control_table_last_snapshot_time = time.time() if self.control_table_dirty else 0.0
        self.control_table_file_signature = current_signature
        self._invalidate_control_preview_requests(clear_memory=True)
        self.control_table_resolved_path_cache.clear()
        self.control_table_file_datetime_cache = {}
        self._ensure_control_table_window()
        self._reload_control_table()
        if self.control_table_rows and not self._selected_control_table_indexes():
            first_visible = (
                self.control_table_view_model_indexes[0]
                if self.control_table_view_model_indexes
                else 0
            )
            self._select_control_table_indexes([first_visible])
            self._scroll_control_table_model_row_to_visible(first_visible)
        if hasattr(self, "control_file_summary_label"):
            self.control_file_summary_label.setStringValue_(
                self._control_file_summary_text(self.control_table_rows, path)
            )
        self.control_ready_cache = any(
            str(row.get("type", "")).upper() in {"IMG", "VID"}
            for row in self.control_table_rows
        )
        self._show_control_table_window(path)
        self._set_control_simplification_hint()
        self.control_table_pending_refresh = (path, tuple(lines))
        self.performSelector_withObject_afterDelay_(
            "refreshControlFileDisplayAfterOpen:",
            None,
            0.01,
        )
        self._queue_open_control_simplification(lines)
        return True

    def place_name_from_sidecar_for_row(self, row):
        """Return a resolved place name from a media sidecar JSON, if available."""
        row_type = str(row.get("type", "")).upper()
        if row_type not in {"IMG", "VID"}:
            return None
        media_path = self.resolve_control_row_path(row)
        if media_path is None:
            return None
        status, metadata, _reason = validate_media_sidecar(media_path)
        if status != "available" or not isinstance(metadata, dict):
            return None
        details = metadata.get("place_details")
        if isinstance(details, dict):
            place_from_details = self.format_place_details_for_display(details)
            if place_from_details and not is_missing_place_text(place_from_details):
                return place_from_details
        place = metadata.get("place")
        place_text = str(place).strip() if isinstance(place, str) else ""
        if is_missing_place_text(place_text):
            return None
        return place_text

    def format_place_details_for_display(self, details):
        city = str(details.get("locality") or "").strip() if isinstance(details, dict) else ""
        sublocality = str(details.get("subLocality") or "").strip() if isinstance(details, dict) else ""
        administrative_area = str(details.get("administrativeArea") or "").strip() if isinstance(details, dict) else ""
        name = str(details.get("name") or "").strip() if isinstance(details, dict) else ""
        areas = details.get("areasOfInterest") if isinstance(details, dict) else None
        area_text = ""
        if isinstance(areas, list):
            area_text = ", ".join(str(item).strip() for item in areas if str(item).strip())
        elif areas:
            area_text = str(areas).strip()
        primary = city
        if sublocality and sublocality != primary:
            primary = f"{primary}-{sublocality}" if primary else sublocality
        if administrative_area and administrative_area not in {city, sublocality}:
            primary = f"{primary} ({administrative_area})" if primary else administrative_area
        secondary = name or area_text
        if primary and secondary and secondary != primary:
            return f"{primary}, {secondary}"
        return primary or secondary or None

    def update_place_names_from_sidecars(self, overwrite=False):
        """Merge newly reverse-geocoded place names into the editable control table."""
        if self._control_table_update_locked():
            return None
        control_file_path = self._control_file_path()
        if control_file_path is None:
            return 0
        resolved_control_file_path = control_file_path.resolve(strict=False)
        current_table_path = self.control_table_path.resolve(strict=False) if self.control_table_path is not None else None
        if not self.control_table_rows or current_table_path != resolved_control_file_path:
            if not self.load_slideshow_control_file(control_file_path):
                return None
        updated_count = 0
        rows_changed = False
        for row in self.control_table_rows:
            row_type = str(row.get("type", "")).upper()
            if row_type not in {"IMG", "VID"}:
                continue
            if not overwrite and not is_missing_place_text(str(row.get("place", ""))):
                continue
            place_text = self.place_name_from_sidecar_for_row(row)
            if place_text is None:
                continue
            if str(row.get("place", "")).strip() == place_text:
                continue
            if not rows_changed:
                self._push_control_table_undo()
                rows_changed = True
            row["place"] = place_text
            updated_count += 1
        if rows_changed:
            self._reload_control_table()
        if self.control_file_summary_label is not None:
            self.control_file_summary_label.setStringValue_(
                self._control_file_summary_text(self.control_table_rows, control_file_path)
            )
        if self.control_table_window is not None:
            self.control_table_window.makeKeyAndOrderFront_(None)
        return updated_count

    def reloadControlTableAfterEditing_(self, _sender):
        """Refresh row styling only after AppKit has retired its field editor."""
        table = self.control_table_view
        if table is None:
            return
        if table.currentEditor() is None:
            self._reload_control_table()
        else:
            table.setNeedsDisplay_(True)

    def update_control_table_cell(self, row_index, column_id, value):
        if self._control_table_update_locked():
            return
        if row_index < 0 or row_index >= len(self.control_table_rows):
            return
        current = str(self.control_table_rows[row_index].get(column_id, ""))
        if current == value:
            return
        candidate = clone_slideshow_row(self.control_table_rows[row_index])
        update_slideshow_control_row_cell(candidate, column_id, value)
        if str(candidate.get("type", "")).upper() == "MUS" and str(candidate.get("name", "")).strip():
            try:
                parse_music_parameters(str(candidate.get("name", "")))
            except MusicSyntaxError as exc:
                show_alert("Invalid #MUSIC directive.", str(exc))
                return
        if str(candidate.get("type", "")).upper() in {"PLY", "NAR"} and str(candidate.get("name", "")).strip():
            row_type = str(candidate.get("type", "")).upper()
            try:
                parse_audio_selection_parameters(
                    str(candidate.get("name", "")),
                    "#PLAY" if row_type == "PLY" else "#NARRATOR",
                )
            except AudioSelectionSyntaxError as exc:
                show_alert("Invalid audio selection.", str(exc))
                return
        if str(candidate.get("type", "")).upper() == "CTL" and str(candidate.get("name", "")).strip():
            try:
                directive = parse_control_parameters(str(candidate.get("name", "")))
            except ControlSyntaxError as exc:
                show_alert("Invalid #CONTROL directive.", str(exc))
                return
            candidate["name"] = serialize_control_parameters(directive)
        if str(candidate.get("type", "")).upper() == "CAP" and str(candidate.get("name", "")).strip():
            try:
                directive = parse_caption_parameters(str(candidate.get("name", "")))
            except CaptionSyntaxError as exc:
                show_alert("Invalid #CAPTION directive.", str(exc))
                return
            candidate["name"] = serialize_caption_parameters(directive)
        if str(candidate.get("type", "")).upper() == "FNT" and str(candidate.get("name", "")).strip():
            try:
                directive = parse_font_parameters(str(candidate.get("name", "")))
            except FontSyntaxError as exc:
                show_alert("Invalid #FONT directive.", str(exc))
                return
            candidate["name"] = serialize_font_parameters(directive)
        self._push_control_table_undo()
        self.control_table_rows[row_index] = candidate
        if column_id in {"type", "name"}:
            self._invalidate_control_preview_requests(clear_memory=False)
            self.control_table_resolved_path_cache.clear()
        if self.control_table_view is not None:
            self.control_table_view.setNeedsDisplay_(True)
        if str(candidate.get("type", "")).upper() == "MUS":
            self.performSelector_withObject_afterDelay_("showMusicDirectiveHelp:", None, 0.01)
        elif str(candidate.get("type", "")).upper() in {"PLY", "NAR"}:
            self.performSelector_withObject_afterDelay_("showAudioSelectionHelp:", None, 0.01)
        elif str(candidate.get("type", "")).upper() == "CTL":
            self.performSelector_withObject_afterDelay_("showControlDirectiveHelp:", None, 0.01)
        elif str(candidate.get("type", "")).upper() in {"CAP", "FNT"}:
            self.performSelector_withObject_afterDelay_("showCaptionDirectiveHelp:", None, 0.01)
        self.performSelector_withObject_afterDelay_(
            "reloadControlTableAfterEditing:",
            None,
            0.01,
        )

    @objc.IBAction
    def insertControlRow_(self, _sender):
        """Insert an empty directive row and begin editing its Type cell."""
        if self._control_table_update_locked():
            return
        indexes = self._selected_control_table_indexes()
        insert_at = indexes[-1] + 1 if indexes else len(self.control_table_rows)
        self._push_control_table_undo()
        self.control_table_rows.insert(
            insert_at,
            {
                "type": "",
                "name": "",
                "time": "",
                "gps": "",
                "place": "",
                "keyword": "",
                "is_keyword": True,
            },
        )
        self._reload_control_table()
        self._select_control_table_indexes([insert_at])
        table = self.control_table_view
        if table is None:
            return
        type_column = int(table.columnWithIdentifier_(nsstring("type")))
        view_row = self.control_table_model_to_view_index.get(insert_at)
        if type_column >= 0 and view_row is not None:
            table.editColumn_row_withEvent_select_(type_column, int(view_row), None, True)

    def _music_directive_help_content(self):
        labels = []
        if self.music_source is not None:
            playlist_path = self.music_playlist or self._preferred_music_playlist(self.music_source)
            parsed = load_audio_playlist(Path(self.music_source), Path(playlist_path) if playlist_path else None)
            labels = sorted(
                {f"${label}" for labels in parsed.labels_at_index.values() for label in labels},
                key=str.casefold,
            )
        label_text = ", ".join(labels) if labels else "No playlist labels are currently available."
        return (
            "#MUSIC: commands\n\n"
            "The Slide Show control file can contain directives for Music of the form "
            "'#MUSIC: Parameters', explained below. You can use them to jump to a part "
            "of the playlist, play a particular piece, determine loop behaviour, change "
            "volume, or switch music off or on at that location.\n\n"
            "The playlist can be edited and contains labels of the form $LABEL for each "
            "song and each album. You can also add custom labels to jump to a particular "
            "location. The music is stored in the audio subdirectory as files or albums, "
            "which are simply folders containing songs.\n\n"
            "Separate entries with commas. Pathnames containing spaces or commas may be "
            "put in double quotes; commas require quotes. Commands and $labels are "
            "case-insensitive.\n\n"
            "#PLAY: selections    play finite lists/ranges, then resume music\n"
            "#JUMP/#GOTO $LABEL   continue the playlist from a label\n"
            "#ON / #OFF           open or close the control-file audio gate\n"
            "#CONTINUE            cancel a queue or loop without a hard cut\n"
            "#LOOPLINE            loop later labels/files on this line\n"
            "#LOOPONE             loop the current or most recent title\n"
            "#LOOPRANGE $A $B     loop an inclusive playlist range\n"
            "#LOOPALBUM, $LABEL   loop the album containing the target\n"
            "#LOOPALL             loop the complete playlist\n"
            "#VOLUME+ / #VOLUME-  change the internal level by one\n"
            "#VOLUME N            set level 0 through 9\n"
            "#REPEAT_UNTIL $LABEL restart this directive at each display\n\n"
            "Example:\n"
            '#ON, #LOOPLINE, $INTRO, "Song1.mp3"\n\n'
            f"Available labels:\n{label_text}"
        )

    def _control_directive_help_content(self):
        styles = ", ".join(CONTROL_TRANSITIONS)
        row_types = "\n".join(f"{code}: {description}" for code, description in CONTROL_ROW_TYPE_DESCRIPTIONS.items())
        return (
            "Control File Help\n\n"
            "Press h when not editing text, or click the question-mark button, "
            "to open this help. Close this window when finished.\n\n"
            "Editor shortcuts:\n"
            "Cmd-I: insert a row\n"
            "Cmd-F / Shift-Cmd-F: next / previous search result\n"
            "Cmd-C / Cmd-X / Cmd-V: copy / cut / paste\n"
            "Cmd-Z / Shift-Cmd-Z: undo / redo\n"
            "Delete / Backspace: delete selected rows\n"
            "Double-click: preview the selected media\n"
            "Drag rows: change their playback order\n"
            "While editing a cell or search field, h types normally. Clipboard "
            "shortcuts operate on text inside a cell, otherwise on whole rows.\n\n"
            f"Row types:\n{row_types}\n\n"
            "CTX means context. It represents a structural #Track row, for example:\n"
            "#Track: internal_id=9\n"
            "This selects the active GPX track within the stage's shared map, "
            "without displaying another map. Following media belongs to that context.\n\n"
            "internal_id is the track's permanent identifier within the GPX document. "
            "It is saved in the GPX extensions and is not the table row, editable "
            "Sort Order, Stage Number, or displayed Track ID (such as 7c). "
            "Sorting, renumbering, and hiding tracks do not change it; deleted IDs "
            "are not reused for other tracks. Keep generated internal_id values "
            "unless intentionally changing the track association. Manage track "
            "numbers and stages in Track Table & Editor instead.\n\n"
            "#CONTROL: commands\n\n"
            "Slide-show control rows change playback timing, style, or flow. "
            "Separate multiple commands with commas; commands and $labels are "
            "case-insensitive.\n\n"
            "#LABEL $NAME          define a jump destination\n"
            "#GOTO $NAME           jump to a label and continue\n"
            "#JUMP $NAME           alias for #GOTO\n"
            "#DURATION NN          set following media display time in seconds\n"
            "#TRANSITION STYLE     select the following playback style\n"
            "#PAUSE NN             hold the current picture for NN seconds\n"
            "#SET_TIME HH:MM[:SS]  set the next medium's walker time only\n"
            "#SET_DATE YYYY-MM-DD  set the next medium's walker date only\n"
            "#IGNORE_TIME          show the next medium without moving the walker\n"
            "#REPEAT_UNTIL $LABEL repeat this line at each display until a label\n"
            "#END                  apply the configured end behavior\n\n"
            f"Styles:\n{styles}\n\n"
            "TIME-LAPSE, TIME_LAPSE, and TIMELAPSE are equivalent. A pause "
            "does not pause background music. SET_TIME, SET_DATE, and IGNORE_TIME "
            "never change the displayed media clock or metadata. REPEAT_UNTIL is "
            "the final item on a directive line and also works with MUSIC, PLAY, "
            "NARRATOR, CAPTION, and FONT. Flow-transfer commands cannot repeat.\n\n"
            "Examples:\n"
            "#LABEL $CHAPTER2\n"
            "#DURATION 5, #TRANSITION FADE\n"
            "#IGNORE_TIME, #REPEAT_UNTIL $CHAPTER2\n"
            "#GOTO $CHAPTER2\n\n"
            "Shared stages:\n"
            "New lists follow Track Table order. #Map starts a consecutive stage block; "
            "#Track: internal_id=N selects its member without displaying another map. "
            "Photos before the track starts or after it ends hold the walker in place. "
            "Photos without a usable time do not advance it. The capture time and control-file order stay unchanged. "
            "Older relation markers and MapBefore/MapAfter rows still play. On opening a list, "
            "myCamino may offer safe changes in Review Control File Updates; Cancel leaves the file alone. "
            "Structural rows cannot repeat. "
            "A later return to the same Stage shows its shared map again. Legacy date/map lists "
            "remain playable without these rows."
        )

    def _audio_selection_help_content(self):
        row_type = "PLY"
        indexes = self._selected_control_table_indexes() if self.control_table_view is not None else []
        if indexes:
            row_type = str(self.control_table_rows[indexes[0]].get("type", "PLY")).upper()
        if row_type == "NAR":
            source = self.narration_source
            playlist_path = self.narration_playlist or self._preferred_narration_playlist()
        else:
            source = self.music_source
            playlist_path = self.music_playlist or self._preferred_music_playlist(self.music_source)
        labels = []
        if source is not None:
            parsed = load_audio_playlist(Path(source), Path(playlist_path) if playlist_path else None)
            labels = sorted(
                {f"${label}" for item_labels in parsed.labels_at_index.values() for label in item_labels},
                key=str.casefold,
            )
        label_text = ", ".join(labels) if labels else "No labels are currently available."
        return (
            "#PLAY and #NARRATOR selections\n\n"
            "#PLAY temporarily plays music and then resumes the interrupted title "
            "at its saved position. #NARRATOR plays the selected narrator files once "
            "and then waits for the next narrator row. Visual playback continues.\n\n"
            "Use comma-separated labels and pathnames. An isolated hyphen between two "
            "labels selects the inclusive playlist range. Quote or backslash-escape "
            "filenames containing blanks, commas, quotes, backslashes, or ambiguous hyphens.\n\n"
            "Add #REPEAT_UNTIL $LABEL as the final item to restart the selection "
            "at every visible display before that slide-show label.\n\n"
            "Examples:\n"
            "#PLAY: $INTRO, $A - $D, \"Special Song.mp3\"\n"
            "#NARRATOR: $STAGE_1, $DETAIL_A - $DETAIL_C\n\n"
            f"Available labels:\n{label_text}"
        )

    def _caption_directive_help_content(self):
        return (
            "#CAPTION and #FONT commands\n\n"
            "#CAPTION places text on the immediately following enabled photo or "
            "video. The default position is bottom center. Video captions remain "
            "visible for the complete video. Use \\n for a line break and double "
            "quotes around text containing commas.\n\n"
            "#TOP / #MIDDLE / #BOTTOM   vertical position\n"
            "#LEFT / #CENTER / #RIGHT  horizontal alignment\n"
            "#TEXT                     introduces text that resembles a command\n\n"
            "A final #REPEAT_UNTIL $LABEL repeats CAPTION on each following photo "
            "or video. It can also repeat FONT at each display boundary.\n\n"
            "Examples:\n"
            "#CAPTION: A simple caption\n"
            '#CAPTION: #TOP, #LEFT, "First line\\nSecond line"\n\n'
            "#FONT changes subsequent captions and automatic headers. Values may "
            "be changed independently.\n\n"
            "#SIZE 36\n#STYLE REGULAR/BOLD/ITALIC/BOLD-ITALIC\n"
            "#FAMILY Helvetica Neue\n#DEFAULT\n\n"
            "Example:\n#FONT: #SIZE 36, #STYLE BOLD, #FAMILY Helvetica Neue"
        )

    def _position_music_directive_help_window(self, anchor_view=None):
        """Place music help above or below the active table cell without covering it."""
        help_window = self.music_directive_help_window
        table = self.control_table_view
        if help_window is None:
            return

        target_window = None
        if isinstance(anchor_view, NSView) and anchor_view is not table and anchor_view.window() is not None:
            window_rect = anchor_view.convertRect_toView_(anchor_view.bounds(), None)
            target_window = anchor_view.window()
            target_rect = target_window.convertRectToScreen_(window_rect)
        else:
            if table is None or table.window() is None:
                return
            row = int(table.editedRow())
            if row < 0:
                row = int(table.selectedRow())
            column = int(table.editedColumn())
            if column < 0:
                column = int(table.columnWithIdentifier_(nsstring("name")))
            if column < 0:
                column = int(table.columnWithIdentifier_(nsstring("type")))
            target_window = table.window()
            if row >= 0 and column >= 0:
                cell_rect = table.frameOfCellAtColumn_row_(column, row)
                window_rect = table.convertRect_toView_(cell_rect, None)
                target_rect = target_window.convertRectToScreen_(window_rect)
            else:
                target_rect = target_window.frame()

        screen = target_window.screen()
        if screen is None:
            return

        visible = screen.visibleFrame()
        frame = help_window.frame()
        gap = 10.0
        target_left = target_rect.origin.x
        target_bottom = target_rect.origin.y
        target_right = target_left + target_rect.size.width
        target_top = target_bottom + target_rect.size.height
        visible_left = visible.origin.x
        visible_bottom = visible.origin.y
        visible_right = visible_left + visible.size.width
        visible_top = visible_bottom + visible.size.height

        x = target_left + (target_right - target_left - frame.size.width) / 2.0
        x = max(visible_left, min(x, visible_right - frame.size.width))
        space_above = visible_top - target_top - gap
        space_below = target_bottom - visible_bottom - gap
        if space_above >= frame.size.height or space_above >= space_below:
            y = target_top + gap
        else:
            y = target_bottom - frame.size.height - gap
        y = max(visible_bottom, min(y, visible_top - frame.size.height))
        help_window.setFrameOrigin_(NSMakePoint(x, y))

    def showMusicDirectiveHelp_(self, _sender):
        """Raise the retained, nonmodal #MUSIC syntax reference."""
        if self.music_directive_help_window is None:
            window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                NSMakeRect(260.0, 180.0, 360.0, 250.0),
                NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable,
                NSBackingStoreBuffered,
                False,
            )
            window.setTitle_("Music Directive Help")
            window.setReleasedWhenClosed_(False)
            scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(8.0, 8.0, 344.0, 234.0))
            scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            scroll.setHasVerticalScroller_(True)
            text_view = NSTextView.alloc().initWithFrame_(scroll.bounds())
            text_view.setEditable_(False)
            text_view.setSelectable_(True)
            text_view.setFont_(NSFont.systemFontOfSize_(13.0))
            disable_field_editor_text_checking(text_view)
            scroll.setDocumentView_(text_view)
            window.contentView().addSubview_(scroll)
            self.music_directive_help_window = window
            self.music_directive_help_text = text_view
        self.music_directive_help_window.setTitle_("Music Directive Help")
        self.music_directive_help_text.setString_(self._music_directive_help_content())
        self._position_music_directive_help_window(_sender)
        self.music_directive_help_window.orderFront_(None)

    def showAudioSelectionHelp_(self, _sender):
        """Reuse the music panel for finite music/narrator selection syntax."""
        self.showMusicDirectiveHelp_(_sender)
        self.music_directive_help_window.setTitle_("Play and Narrator Help")
        self.music_directive_help_text.setString_(self._audio_selection_help_content())

    def _position_control_directive_help_window(self, anchor_view=None):
        """Reuse the proven music-help placement for the CONTROL panel."""
        music_window = self.music_directive_help_window
        self.music_directive_help_window = self.control_directive_help_window
        try:
            self._position_music_directive_help_window(anchor_view)
        finally:
            self.music_directive_help_window = music_window

    def showControlDirectiveHelp_(self, _sender):
        """Raise the shared, retained control-file help and syntax reference."""
        if self.control_directive_help_window is None:
            window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                NSMakeRect(260.0, 180.0, 520.0, 540.0),
                NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable,
                NSBackingStoreBuffered,
                False,
            )
            window.setTitle_("Control File Help")
            window.setReleasedWhenClosed_(False)
            scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(8.0, 8.0, 504.0, 524.0))
            scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            scroll.setHasVerticalScroller_(True)
            text_view = NSTextView.alloc().initWithFrame_(scroll.bounds())
            text_view.setEditable_(False)
            text_view.setSelectable_(True)
            text_view.setFont_(NSFont.systemFontOfSize_(13.0))
            text_view.setVerticallyResizable_(True)
            text_view.setHorizontallyResizable_(False)
            text_view.setAutoresizingMask_(NSViewWidthSizable)
            text_view.setMaxSize_(NSMakeSize(1e7, 1e7))
            text_view.textContainer().setContainerSize_(NSMakeSize(scroll.bounds().size.width, 1e7))
            text_view.textContainer().setWidthTracksTextView_(True)
            disable_field_editor_text_checking(text_view)
            scroll.setDocumentView_(text_view)
            window.contentView().addSubview_(scroll)
            self.control_directive_help_window = window
            self.control_directive_help_text = text_view
        self.control_directive_help_text.setString_(self._control_directive_help_content())
        self._position_control_directive_help_window(_sender)
        if _sender is not None and (
                _sender is self.control_table_window or _sender is self.control_table_help_button):
            self.control_directive_help_window.makeKeyAndOrderFront_(None)
        else:
            self.control_directive_help_window.orderFront_(None)

    @objc.IBAction
    def showCaptionDirectiveHelp_(self, _sender):
        """Raise the retained caption/font syntax reference."""
        if self.caption_directive_help_window is None:
            window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                NSMakeRect(260.0, 180.0, 410.0, 300.0),
                NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable,
                NSBackingStoreBuffered,
                False,
            )
            window.setTitle_("Caption and Font Help")
            window.setReleasedWhenClosed_(False)
            scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(8.0, 8.0, 394.0, 284.0))
            scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            scroll.setHasVerticalScroller_(True)
            text_view = NSTextView.alloc().initWithFrame_(scroll.bounds())
            text_view.setEditable_(False)
            text_view.setSelectable_(True)
            text_view.setFont_(NSFont.systemFontOfSize_(13.0))
            disable_field_editor_text_checking(text_view)
            scroll.setDocumentView_(text_view)
            window.contentView().addSubview_(scroll)
            self.caption_directive_help_window = window
            self.caption_directive_help_text = text_view
        self.caption_directive_help_text.setString_(self._caption_directive_help_content())
        saved = self.music_directive_help_window
        self.music_directive_help_window = self.caption_directive_help_window
        try:
            self._position_music_directive_help_window(_sender)
        finally:
            self.music_directive_help_window = saved
        self.caption_directive_help_window.orderFront_(None)

    @objc.IBAction
    def moveControlRowsUp_(self, _sender):
        if self._control_table_update_locked():
            return
        indexes = self._selected_control_table_indexes()
        if not indexes or indexes[0] == 0:
            return
        self._push_control_table_undo()
        for index in indexes:
            self.control_table_rows[index - 1], self.control_table_rows[index] = self.control_table_rows[index], self.control_table_rows[index - 1]
        self._reload_control_table()
        self._select_control_table_indexes([index - 1 for index in indexes])

    @objc.IBAction
    def moveControlRowsDown_(self, _sender):
        if self._control_table_update_locked():
            return
        indexes = self._selected_control_table_indexes()
        if not indexes or indexes[-1] >= len(self.control_table_rows) - 1:
            return
        self._push_control_table_undo()
        for index in reversed(indexes):
            self.control_table_rows[index + 1], self.control_table_rows[index] = self.control_table_rows[index], self.control_table_rows[index + 1]
        self._reload_control_table()
        self._select_control_table_indexes([index + 1 for index in indexes])

    @objc.IBAction
    def copyControlRows_(self, _sender):
        if self._control_table_update_locked():
            return
        indexes = self._selected_control_table_indexes()
        if not indexes:
            return
        self._push_control_table_undo()
        insert_at = indexes[-1] + 1
        copied_rows = [clone_slideshow_row(self.control_table_rows[index]) for index in indexes]
        self.control_table_rows[insert_at:insert_at] = copied_rows
        self._reload_control_table()
        self._select_control_table_indexes(range(insert_at, insert_at + len(copied_rows)))

    @objc.IBAction
    def copyControlRowsToPasteboard_(self, _sender):
        indexes = self._selected_control_table_indexes()
        if not indexes:
            return
        lines = [serialize_slideshow_control_row(self.control_table_rows[index]) for index in indexes]
        pasteboard = NSPasteboard.generalPasteboard()
        pasteboard.clearContents()
        pasteboard.setString_forType_("\n".join(lines), NSPasteboardTypeString)

    @objc.IBAction
    def cutControlRows_(self, sender):
        self.copyControlRowsToPasteboard_(sender)
        self.deleteControlRows_(sender)

    @objc.IBAction
    def pasteControlRows_(self, _sender):
        if self._control_table_update_locked():
            return
        pasteboard = NSPasteboard.generalPasteboard()
        text = pasteboard.stringForType_(NSPasteboardTypeString)
        if text is None:
            return
        pasted_rows = [
            parse_slideshow_control_line(line)
            for line in str(text).splitlines()
            if line.strip()
        ]
        if not pasted_rows:
            return
        indexes = self._selected_control_table_indexes()
        insert_at = indexes[-1] + 1 if indexes else len(self.control_table_rows)
        self._push_control_table_undo()
        self.control_table_rows[insert_at:insert_at] = pasted_rows
        self._reload_control_table()
        self._select_control_table_indexes(range(insert_at, insert_at + len(pasted_rows)))

    @objc.IBAction
    def deleteControlRows_(self, _sender):
        if self._control_table_update_locked():
            return
        indexes = self._selected_control_table_indexes()
        if not indexes:
            return
        self._push_control_table_undo()
        for index in reversed(indexes):
            del self.control_table_rows[index]
        self._reload_control_table()
        self._select_control_table_indexes([min(indexes[0], len(self.control_table_rows) - 1)])

    @objc.IBAction
    def undoControlTable_(self, _sender):
        if self._control_table_update_locked():
            return
        if not self.control_table_undo_stack:
            return
        self.control_table_redo_stack.append(self._snapshot_control_table())
        self.control_table_rows = self.control_table_undo_stack.pop()
        self._schedule_control_table_recovery()
        self._reload_control_table()

    @objc.IBAction
    def redoControlTable_(self, _sender):
        if self._control_table_update_locked():
            return
        if not self.control_table_redo_stack:
            return
        self.control_table_undo_stack.append(self._snapshot_control_table())
        self.control_table_rows = self.control_table_redo_stack.pop()
        self._schedule_control_table_recovery()
        self._reload_control_table()

    @objc.IBAction
    def saveControlTable_(self, _sender):
        self._save_control_table_changes()

    def _save_control_table_changes(self, *, show_errors=True):
        """Save the editable control table and return whether it succeeded."""
        if self._control_table_update_locked():
            return False
        if self.control_table_path is None:
            show_alert("No slide show control file is loaded.")
            return False
        if not self._validate_control_table_directive_rows(show_errors=show_errors):
            return False
        control_text = self._control_table_text()
        try:
            write_text_atomic(self.control_table_path, control_text)
            self._sync_control_media_inventory(
                self.control_table_path,
                self.control_table_rows,
                control_text=control_text,
            )
            control_table_recovery_path(self.control_table_path).unlink(missing_ok=True)
        except OSError as exc:
            if show_errors:
                show_alert("Could not save slide show control file.", str(exc))
            else:
                self.set_status(f"Could not auto-save control file: {exc}")
            return False
        if self.control_table_recovery_timer is not None:
            self.control_table_recovery_timer.invalidate()
            self.control_table_recovery_timer = None
        self.control_table_dirty = False
        self.control_table_pending_refresh = None
        self.control_table_file_signature = control_file_signature(self.control_table_path)
        if self.assistant_place_names_pending_save:
            self.assistant_place_names_pending_save = False
            self.workflow_assistant_state["place_names_completed"] = True
            self.mark_dirty(immediate=True)
        self.refresh_control_file_display(
            rows=self.control_table_rows,
            control_lines=control_text.splitlines(),
        )
        self.refresh_workflow_assistant()
        self.set_status(f"Saved slide show control file {self.control_table_path}")
        return True

    def _sync_control_media_inventory(self, control_path, rows, *, control_text=None):
        """Record the control editor's explicit included/excluded media choices."""
        project_dir = self._resolve_project_directory(
            allow_create=False,
            update_gpx_field=False,
        )
        if project_dir is None:
            return
        control = Path(control_path).expanduser().resolve(strict=False)
        media_paths = list(discover_project_media(project_dir, MEDIA_EXTENSIONS))
        included_names = [
            str(row.get("name", ""))
            for row in rows
            if str(row.get("type", "")).upper() in {"IMG", "VID"}
        ]
        inventory = load_control_media_inventory(control)
        payload = build_control_media_inventory_payload(
            inventory,
            media_paths,
            included_names,
            control_text=control_text,
        )
        write_control_media_inventory(payload, control_media_inventory_path(control))

    def _discard_control_table_changes(self):
        """Restore the table from disk and remove unsaved recovery state."""
        if self.control_table_path is None:
            return False
        try:
            lines = self.control_table_path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            show_alert("Could not discard slide show control-file changes.", str(exc))
            return False
        if self.control_table_recovery_timer is not None:
            self.control_table_recovery_timer.invalidate()
            self.control_table_recovery_timer = None
        try:
            control_table_recovery_path(self.control_table_path).unlink(missing_ok=True)
        except OSError as exc:
            show_alert("Could not discard the recovery copy.", str(exc))
            return False
        self.control_table_rows = [parse_slideshow_control_line(line) for line in lines if line.strip()]
        self.control_table_undo_stack = []
        self.control_table_redo_stack = []
        self.control_table_dirty = False
        self.control_table_pending_refresh = None
        self.assistant_place_names_pending_save = False
        self.control_table_last_snapshot_time = 0.0
        self.control_table_file_signature = control_file_signature(self.control_table_path)
        self._invalidate_control_preview_requests(clear_memory=True)
        self.control_table_resolved_path_cache.clear()
        self.control_table_file_datetime_cache = {}
        self._reload_control_table()
        self.refresh_control_file_display(
            rows=self.control_table_rows,
            control_lines=lines,
        )
        self.set_status(f"Discarded unsaved changes to {self.control_table_path.name}")
        return True

    def _resolve_unsaved_control_table_changes(self):
        """Ask whether dirty control-table edits should be saved."""
        if self.control_table_window is not None:
            self.control_table_window.makeFirstResponder_(None)
        if not self.control_table_dirty:
            return True
        alert = NSAlert.alloc().init()
        alert.setMessageText_("Save changes to the slide show control file?")
        filename = self.control_table_path.name if self.control_table_path is not None else "the control file"
        alert.setInformativeText_(
            f"There are unsaved changes in {filename}. Save them before closing the editor?"
        )
        alert.addButtonWithTitle_("Save")
        alert.addButtonWithTitle_("Don't Save")
        alert.addButtonWithTitle_("Cancel")
        response = int(alert.runModal())
        if response == 1000:
            return self._save_control_table_changes()
        if response == 1001:
            return self._discard_control_table_changes()
        return False

    def _save_control_table_before_external_update(self):
        """Require dirty table edits to be saved before a staged update."""
        if not self.control_table_dirty:
            return True
        if self.control_table_window is not None:
            self.control_table_window.makeFirstResponder_(None)
        return self._confirm_save_for_control_update() and self._save_control_table_changes()

    @objc.python_method
    def _confirm_save_for_control_update(self):
        alert = NSAlert.alloc().init()
        alert.setMessageText_("Save control-file edits before updating media?")
        alert.setInformativeText_(
            "The selective update must start from the current saved table. Save the edits or cancel the update."
        )
        alert.addButtonWithTitle_("Save and Continue")
        alert.addButtonWithTitle_("Cancel")
        return int(alert.runModal()) == 1000

    @objc.IBAction
    def revertControlTable_(self, _sender):
        if self._control_table_update_locked():
            return
        if self.control_table_path is None:
            show_alert("No slide show control file is loaded.")
            return
        control_table_recovery_path(self.control_table_path).unlink(missing_ok=True)
        self.control_table_dirty = False
        self.load_slideshow_control_file(self.control_table_path, force_reload=True)

    @objc.IBAction
    def closeControlTable_(self, _sender):
        if not self._resolve_unsaved_control_table_changes():
            return
        if self.control_table_window is not None:
            self.control_table_window.orderOut_(None)
        if (getattr(getattr(self, "control_file_update_plan", None), "simplification", None)
                and not self.geolocations_running):
            self.cancelMediaUpdatePreview_(None)
        if self.music_directive_help_window is not None:
            self.music_directive_help_window.orderOut_(None)
        if self.control_directive_help_window is not None:
            self.control_directive_help_window.orderOut_(None)
        if self.caption_directive_help_window is not None:
            self.caption_directive_help_window.orderOut_(None)

    def _collect_media_candidates(self, paths, images_only=False):
        allowed = IMAGE_EXTENSIONS if images_only else MEDIA_EXTENSIONS
        collected = []
        for path in paths:
            if path.is_dir():
                for child in sorted(path.rglob("*")):
                    if (
                        child.is_file()
                        and child.suffix.lower() in allowed
                        and not any(
                            part.casefold() in GENERATED_DIRECTORY_NAMES
                            for part in child.relative_to(path).parts[:-1]
                        )
                    ):
                        collected.append(child)
            elif path.is_file() and path.suffix.lower() in allowed:
                if (
                    self.current_project_dir is None
                    or not is_generated_media_path(path, self.current_project_dir)
                ):
                    collected.append(path)
        return collected

    def _import_media_files(self, source_paths, images_only=False, force_jpeg=False):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            return []
        media_files = self._collect_media_candidates(source_paths, images_only=images_only)
        if not media_files:
            self.set_status("No matching media files selected.")
            self.reset_progress()
            return []
        copied = 0
        renamed = 0
        reused = 0
        imported_paths = []
        failed = []
        self.workflow_assistant_bubble.setHidden_(True)
        self.set_progress(0.0, len(media_files))
        if force_jpeg:
            import_results = []
            with tempfile.TemporaryDirectory(prefix="mycamino-jpeg-import-") as temporary:
                for source_index, source_path in enumerate(media_files):
                    temporary_directory = Path(temporary) / str(source_index)
                    temporary_directory.mkdir()
                    temporary_path = temporary_directory / f"{source_path.stem}.jpeg"
                    try:
                        if source_path.suffix.lower() not in {".jpg", ".jpeg"}:
                            convert_image_to_jpeg(source_path, temporary_path)
                        else:
                            shutil.copy2(source_path, temporary_path)
                    except OSError as exc:
                        import_results.append(
                            MediaImportResult(source_path, None, "failed", str(exc))
                        )
                    else:
                        import_results.extend(
                            import_media_files([temporary_path], project_dir)
                        )
        else:
            import_results = import_media_files(media_files, project_dir)
        for index, item in enumerate(import_results, start=1):
            self.set_status(f"Importing {index}/{len(media_files)}: {item.source.name}")
            if item.action == "copied":
                copied += 1
            elif item.action == "renamed":
                renamed += 1
            elif item.action == "reused":
                reused += 1
            elif item.action == "failed":
                failed.append(f"{item.source.name}: {item.error}")
            self.set_progress(index, len(media_files))
        imported_paths = accepted_media_paths(import_results)
        self.last_picture_import_directory = source_paths[0].parent if source_paths else self.last_picture_import_directory
        if imported_paths:
            self.workflow_assistant_state["media_confirmed"] = True
        self.mark_dirty()
        self.refresh_media_summary()
        self.set_status(
            f"Imported {copied} file(s), renamed {renamed} different same-name file(s), "
            f"reused {reused} identical file(s), failed {len(failed)} file(s)."
        )
        if failed:
            lines = failed
            self._show_scrollable_list("Skipped Media", lines)
        self.refresh_workflow_assistant()
        if imported_paths:
            self._start_automatic_media_metadata(imported_paths)
        return imported_paths

    def _cleanup_album_selection_window(self):
        if self.album_selection_window is not None:
            self.album_selection_window.setDelegate_(None)
            self.album_selection_window.close()
        self.album_selection_window = None
        self.album_selection_table = None
        self.album_selection_rows = []
        self.album_selection_data_source = None
        self.album_selection_delegate = None

    def _choose_photos_album(self, albums):
        self.album_selection_rows = list(albums)
        self.album_selection_result = None

        style = NSWindowStyleMaskTitled | NSWindowStyleMaskClosable
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(220.0, 180.0, 620.0, 460.0),
            style,
            NSBackingStoreBuffered,
            False,
        )
        window.setTitle_("Choose Photos Album")

        content = window.contentView()
        title_label = self._make_label("Select an album to export", 15.0, bold=True)
        title_label.setFrame_(NSMakeRect(20.0, 420.0, 400.0, 24.0))
        content.addSubview_(title_label)

        info_label = self._make_label("Use the button below or double-click an album.", 12.0)
        info_label.setFrame_(NSMakeRect(20.0, 398.0, 420.0, 18.0))
        content.addSubview_(info_label)

        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(20.0, 70.0, 580.0, 316.0))
        scroll.setHasVerticalScroller_(True)
        table = NSTableView.alloc().initWithFrame_(scroll.bounds())

        title_column = NSTableColumn.alloc().initWithIdentifier_(nsstring("display"))
        title_column.setWidth_(470.0)
        title_column.headerCell().setStringValue_("Album")
        table.addTableColumn_(title_column)

        count_column = NSTableColumn.alloc().initWithIdentifier_(nsstring("count"))
        count_column.setWidth_(90.0)
        count_column.headerCell().setStringValue_("Photos")
        table.addTableColumn_(count_column)

        data_source = GPSTrackShowGUITableDataSource.alloc().init()
        rows = [{"display": item["display"], "count": str(item["count"])} for item in albums]
        data_source.setRows_columns_(rows, ["display", "count"])
        table.setDataSource_(data_source)
        table.setDelegate_(data_source)
        table.setAllowsMultipleSelection_(False)
        table.setTarget_(self)
        table.setDoubleAction_("albumSelectionConfirm:")
        scroll.setDocumentView_(table)
        content.addSubview_(scroll)

        export_button = self._make_button("Export Selected Album", "albumSelectionConfirm:")
        export_button.setFrame_(NSMakeRect(310.0, 20.0, 170.0, 32.0))
        content.addSubview_(export_button)

        cancel_button = self._make_button("Cancel", "albumSelectionCancel:")
        cancel_button.setFrame_(NSMakeRect(490.0, 20.0, 110.0, 32.0))
        content.addSubview_(cancel_button)

        self.album_selection_window = window
        self.album_selection_table = table
        self.album_selection_data_source = data_source
        self.album_selection_delegate = GPSTrackShowGUIAlbumSelectionDelegate.alloc().initWithController_(self)
        self.album_selection_window.setDelegate_(self.album_selection_delegate)

        table.reloadData()
        if albums:
            table.selectRowIndexes_byExtendingSelection_(NSIndexSet.indexSetWithIndex_(0), False)
        window.makeKeyAndOrderFront_(None)
        NSApp().activateIgnoringOtherApps_(True)
        NSApp().runModalForWindow_(window)
        result = self.album_selection_result
        self._cleanup_album_selection_window()
        return result

    @objc.IBAction
    def albumSelectionConfirm_(self, _sender):
        if self.album_selection_table is None:
            return
        row = int(self.album_selection_table.selectedRow())
        if row < 0 or row >= len(self.album_selection_rows):
            show_alert("Please select an album first.")
            return
        self.album_selection_result = self.album_selection_rows[row]
        NSApp().stopModal()
        if self.album_selection_window is not None:
            self.album_selection_window.setDelegate_(None)
            self.album_selection_window.close()

    @objc.IBAction
    def albumSelectionCancel_(self, _sender):
        self.album_selection_result = None
        NSApp().stopModal()
        if self.album_selection_window is not None:
            self.album_selection_window.setDelegate_(None)
            self.album_selection_window.close()

    def _photos_authorization_granted(self):
        if not PHOTOS_FRAMEWORK_AVAILABLE:
            show_alert("The Photos framework is not available in this Python environment.")
            return False
        status = int(PHPhotoLibrary.authorizationStatus())
        if status in {PH_AUTH_AUTHORIZED, PH_AUTH_LIMITED}:
            return True
        if status == PH_AUTH_NOT_DETERMINED:
            event = threading.Event()
            result = {"status": status}

            def handler(new_status):
                result["status"] = int(new_status)
                event.set()

            PHPhotoLibrary.requestAuthorization_(handler)
            while not event.wait(0.05):
                NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.05))
            status = result["status"]
            if status in {PH_AUTH_AUTHORIZED, PH_AUTH_LIMITED}:
                return True
        show_alert(
            "Access to Photos is not available.",
            "Please allow photo library access for this app in System Settings and try again.",
        )
        return False

    def _image_fetch_options(self):
        options = PHFetchOptions.alloc().init()
        options.setPredicate_(NSPredicate.predicateWithFormat_("mediaType == %d", PH_ASSET_MEDIA_TYPE_IMAGE))
        return options

    def _fetch_photos_albums(self):
        albums = []
        image_options = self._image_fetch_options()
        for collection_type, kind in (
            (PH_COLLECTION_TYPE_ALBUM, "Album"),
            (PH_COLLECTION_TYPE_SMART_ALBUM, "Smart Album"),
        ):
            results = PHAssetCollection.fetchAssetCollectionsWithType_subtype_options_(
                collection_type,
                PH_COLLECTION_SUBTYPE_ANY,
                None,
            )
            for index in range(int(results.count())):
                collection = results.objectAtIndex_(index)
                title = str(collection.localizedTitle() or "").strip()
                if not title:
                    continue
                assets = PHAsset.fetchAssetsInAssetCollection_options_(collection, image_options)
                count = int(assets.count())
                if count == 0:
                    continue
                albums.append(
                    {
                        "title": title,
                        "kind": kind,
                        "count": count,
                        "collection": collection,
                        "display": f"{title} ({count})",
                    }
                )
        albums.sort(key=lambda item: (item["title"].lower(), item["kind"]))
        return albums

    def _choose_photos_album(self, albums):
        if not albums:
            return None
        alert = NSAlert.alloc().init()
        alert.setMessageText_("Choose a Photos album")
        alert.setInformativeText_(
            "Select an album from the list below, then click 'Export Selected Album' to start exporting JPEG files into the project directory."
        )
        popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(NSMakeRect(0.0, 0.0, 420.0, 28.0), False)
        popup.addItemsWithTitles_([item["display"] for item in albums])
        alert.setAccessoryView_(popup)
        alert.addButtonWithTitle_("Export Selected Album")
        alert.addButtonWithTitle_("Cancel")
        if int(alert.runModal()) != 1000:
            return None
        index = int(popup.indexOfSelectedItem())
        if index < 0 or index >= len(albums):
            return None
        return albums[index]

    def _full_size_image_path_for_asset(self, asset):
        event = threading.Event()
        result = {"path": None}
        options = PHContentEditingInputRequestOptions.alloc().init()
        options.setNetworkAccessAllowed_(True)

        def handler(content_input, _info):
            if content_input is not None:
                image_url = content_input.fullSizeImageURL()
                if image_url is not None:
                    result["path"] = Path(str(image_url.path())).resolve(strict=False)
            event.set()

        asset.requestContentEditingInputWithOptions_completionHandler_(options, handler)
        while not event.wait(0.05):
            NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.05))
        return result["path"]

    def _asset_output_name(self, asset):
        resources = list(PHAssetResource.assetResourcesForAsset_(asset))
        if resources:
            original_name = str(resources[0].originalFilename())
            return f"{Path(original_name).stem}.jpeg"
        return f"{asset.localIdentifier().split('/', 1)[0]}.jpeg"

    def _export_selected_photos_album(self, album_info, project_dir):
        image_options = self._image_fetch_options()
        assets = PHAsset.fetchAssetsInAssetCollection_options_(album_info["collection"], image_options)
        total = int(assets.count())
        if total == 0:
            self.set_status(f"No photos found in album '{album_info['title']}'.")
            self.reset_progress()
            return
        copied = 0
        imported_paths = []
        skipped = []
        failed = []
        self.workflow_assistant_bubble.setHidden_(True)
        self.set_progress(0.0, total)
        for index in range(total):
            asset = assets.objectAtIndex_(index)
            target_name = self._asset_output_name(asset)
            target_path = project_dir / target_name
            if target_path.exists():
                skipped.append(target_name)
                self.set_status(f"Skipping existing {index + 1}/{total}: {target_name}")
                self.set_progress(index + 1, total)
                continue
            self.set_status(f"Importing {index + 1}/{total}: {target_name}")
            source_path = self._full_size_image_path_for_asset(asset)
            if source_path is None or not source_path.exists():
                failed.append(f"{target_name}: source photo was unavailable")
                self.set_progress(index + 1, total)
                continue
            try:
                convert_image_to_jpeg(source_path, target_path, quality=0.95)
            except OSError:
                failed.append(f"{target_name}: export failed")
            if target_path.exists():
                copied += 1
                imported_paths.append(target_path.resolve(strict=False))
            self.set_progress(index + 1, total)
        self.last_picture_import_directory = project_dir
        if imported_paths or skipped:
            self.workflow_assistant_state["media_confirmed"] = True
        self.mark_dirty()
        self.set_status(
            f"Imported album '{album_info['title']}' with {copied} photo(s), "
            f"skipped {len(skipped)} existing file(s), failed {len(failed)} file(s)."
        )
        if skipped or failed:
            lines = [f"Already present: {name}" for name in skipped] + failed
            self._show_scrollable_list("Skipped Gallery Photos", lines)
        self.refresh_media_summary()
        self.refresh_workflow_assistant()
        if imported_paths or skipped:
            self._start_automatic_media_metadata(imported_paths)

    def _project_dir_path(self):
        text = str(self.project_dir_field.stringValue()).strip()
        if not text:
            return None
        return Path(text).expanduser()

    def _default_gpx_path(self):
        if self.current_project_dir is None:
            return None
        base = project_filename_base(self._current_project_name() or self.current_project_dir.name)
        return self.current_project_dir / f"{base}.gpx"

    def _is_default_gpx_path(self, path):
        default_path = self._default_gpx_path()
        if default_path is None or path is None:
            return False
        try:
            return path.resolve(strict=False) == default_path.resolve(strict=False)
        except OSError:
            return False

    def _set_gpx_field_value(self, value, manual=None):
        text = str(value or "")
        if text and ";" not in text:
            path = Path(text).expanduser()
            if self.current_project_dir is not None:
                try:
                    resolved = path.resolve(strict=False) if path.is_absolute() else (self.current_project_dir / path).resolve(strict=False)
                    if resolved.parent == self.current_project_dir.resolve(strict=False):
                        text = resolved.name
                except OSError:
                    text = path.name
            else:
                text = path.name
        self.gpx_field.setStringValue_(text)
        if manual is not None:
            self.gpx_field_manually_changed = bool(manual)

    def _update_default_gpx_field(self, force=False):
        default_path = self._default_gpx_path()
        if default_path is None:
            self._set_gpx_field_value("", manual=False)
            return
        current_text = str(self.gpx_field.stringValue()).strip()
        if force or not current_text or not self.gpx_field_manually_changed:
            self._set_gpx_field_value(default_path.name, manual=False)

    def _gpx_paths(self):
        text = str(self.gpx_field.stringValue()).strip()
        if not text:
            return []
        paths = []
        for part in text.split(";"):
            item = part.strip()
            if not item:
                continue
            path = Path(item).expanduser()
            if not path.is_absolute() and self.current_project_dir is not None:
                path = self.current_project_dir / path
            paths.append(path)
        return paths

    def _resolve_project_directory(self, allow_create=False, update_gpx_field=True):
        project_dir = self._project_dir_path()
        if project_dir is None:
            show_alert("Please select a project directory first.")
            self.window.makeFirstResponder_(self.project_dir_field)
            return None
        candidate = project_dir.expanduser().resolve(strict=False)
        current = self.current_project_dir.resolve(strict=False) if self.current_project_dir is not None else None
        if not self.directory_activation_in_progress and (
            current != candidate or self.current_project_file is None
        ):
            if self._activate_project_directory(candidate, allow_create=allow_create):
                return self.current_project_dir
            return None
        if project_dir.exists():
            if not project_dir.is_dir():
                show_alert("The selected path is not a directory.")
                self.window.makeFirstResponder_(self.project_dir_field)
                return None
        else:
            if allow_create:
                project_dir.mkdir(parents=True, exist_ok=True)
            else:
                show_alert("Directory does not exist!")
                self.window.makeFirstResponder_(self.project_dir_field)
                return None

        resolved = project_dir.resolve()
        self.project_dir_field.setStringValue_(str(resolved))
        previous_project_dir = self.current_project_dir
        self.current_project_dir = resolved
        if previous_project_dir != resolved and getattr(self, "media_viewer", None) is not None:
            self.media_viewer.reset()
        try:
            os.chdir(resolved)
        except OSError as exc:
            show_alert("Could not make the project directory the current working directory.", str(exc))
            self.set_status("Project directory handling failed.")
            return None
        if not str(self.title_field.stringValue()).strip():
            self.title_field.setStringValue_(resolved.name)
        if update_gpx_field:
            previous_default = None if previous_project_dir is None else previous_project_dir / f"{previous_project_dir.name}.gpx"
            current_text = str(self.gpx_field.stringValue()).strip()
            if (
                not current_text
                or not self.gpx_field_manually_changed
                or (previous_default is not None and current_text in {str(previous_default), previous_default.name})
            ):
                self._update_default_gpx_field(force=True)
        if update_gpx_field:
            self.start_async_project_status_refresh("project directory")
        else:
            self.refresh_section_status_indicators()
        return resolved

    def _description_string(self):
        return str(self.description_text.string())

    def populate_track_summary(self, gpx_path):
        self.update_gpx_summary(gpx_path)
        self.rows = []
        self.set_status(f"Loaded GPX summary for {gpx_path.name}")

    @objc.IBAction
    def projectDirectoryCommitted_(self, _sender):
        text = str(self.project_dir_field.stringValue()).strip()
        if text and self._activate_project_directory(Path(text), allow_create=True):
            next_view = self.project_dir_field.nextKeyView()
            if next_view is not None:
                self.window.makeFirstResponder_(next_view)

    def _selected_project_directory_text(self):
        try:
            selected_index = int(self.project_dir_field.indexOfSelectedItem())
        except Exception:
            selected_index = -1
        if selected_index >= 0:
            try:
                value = self.project_dir_field.objectValueOfSelectedItem()
                if value is not None:
                    return str(value).strip()
            except Exception:
                pass
        return str(self.project_dir_field.stringValue()).strip()

    def _activate_selected_project_directory(self):
        text = self._selected_project_directory_text()
        if not text:
            return False
        project_dir = Path(text).expanduser()
        if not project_dir.is_absolute():
            project_dir = (self.current_project_dir or self.base_dir) / project_dir
        if not self._activate_project_directory(project_dir, allow_create=True):
            return False
        self.set_status(f"Selected project directory: {self.current_project_dir}")
        return True

    def comboBoxSelectionDidChange_(self, notification):
        if notification.object() is not self.project_dir_field:
            return
        self._activate_selected_project_directory()

    def projectDirectoryComboSelectionChanged_(self, notification):
        if notification.object() is not self.project_dir_field:
            return
        self._activate_selected_project_directory()

    def projectFileComboSelectionChanged_(self, notification):
        if self.project_file_menu_refreshing:
            return
        field = notification.object()
        if field is self.title_field:
            index = int(self.title_field.indexOfSelectedItem())
            if 0 <= index < len(self.adventure_combo_entries):
                _kind, record = self.adventure_combo_entries[index]
                self.load_project_configuration(record.path)
        elif field is self.gpx_field:
            self.gpxSelectionCommitted_(self.gpx_field)
        elif field is self.control_file_field:
            self.controlFileCommitted_(self.control_file_field)

    @objc.IBAction
    def adventureNameCommitted_(self, _sender):
        if self.project_file_menu_refreshing or self.adventure_name_commit_in_progress:
            return
        self.adventure_name_commit_in_progress = True
        try:
            requested_name = project_filename_base(str(self.title_field.stringValue()).strip())
            if not requested_name or self.current_project_dir is None:
                self.title_field.setStringValue_(self.committed_adventure_name)
                return

            for record in self.adventure_records:
                if record.project_name.casefold() == requested_name.casefold() and record.path != self.current_project_file:
                    self.load_project_configuration(record.path)
                    return

            if self.current_project_file is None:
                target = self.current_project_dir / f"{requested_name}.adv"
                if target.exists():
                    self.load_project_configuration(target)
                    return
                self.title_field.setStringValue_(requested_name)
                self.committed_adventure_name = requested_name
                self.track_map_base = requested_name
                self._set_gpx_field_value(f"{requested_name}.gpx", manual=False)
                self.current_control_file = self.current_project_dir / f"{requested_name}-sorted.lst"
                self.control_file_field.setStringValue_(self.current_control_file.name)
                self._set_music_playlist(
                    self._ensure_default_music_playlist(show_errors=True),
                    mark_dirty=False,
                )
                self._set_narration_playlist(
                    self._ensure_default_narration_playlist(show_errors=True),
                    mark_dirty=False,
                )
                self.current_project_file = target
                self.project_dirty = True
                if not self._write_project_configuration(status_prefix="Created adventure"):
                    self.current_project_file = None
                    return
                self._refresh_project_file_menus()
                self.start_async_project_status_refresh("new adventure")
                self._start_project_media_watcher()
                return

            if requested_name == self.committed_adventure_name:
                self.title_field.setStringValue_(self.committed_adventure_name)
                return

            edited_name = requested_name
            self.title_field.setStringValue_(self.committed_adventure_name)
            if not self.flush_adventure_autosave():
                return
            try:
                source_payload = resolve_adventure_location(self.current_project_file).payload
            except AdventureFormatError as exc:
                show_alert("Could not read the active Adventure.", str(exc))
                return
            self.title_field.setStringValue_(edited_name)

            alert = NSAlert.alloc().init()
            alert.setMessageText_("Change Adventure name")
            alert.setInformativeText_(
                f"Rename the current Adventure to '{edited_name}', create an independent copy, or cancel?"
            )
            alert.addButtonWithTitle_("Rename")
            alert.addButtonWithTitle_("Copy")
            alert.addButtonWithTitle_("Cancel")
            related_checkbox = NSButton.alloc().initWithFrame_(NSMakeRect(0, 0, 430, FIELD_HEIGHT))
            related_checkbox.setButtonType_(NSButtonTypeSwitch)
            related_checkbox.setTitle_("Also rename/copy GPX, control file, generated maps, and music playlist")
            related_checkbox.setState_(NSControlStateValueOn)
            alert.setAccessoryView_(related_checkbox)
            response = int(alert.runModal())
            if response not in {1000, 1001}:
                self.title_field.setStringValue_(self.committed_adventure_name)
                self.set_status("Adventure name change cancelled.")
                return
            operation = "rename" if response == 1000 else "copy"
            include_related = related_checkbox.state() == NSControlStateValueOn
            try:
                self.set_status(f"Preparing Adventure {operation}...")
                target_path, _payload = rename_or_copy_adventure(
                    self.current_project_file,
                    source_payload,
                    edited_name,
                    operation,
                    include_related=include_related,
                    progress=lambda current, total: self.set_progress(current, total),
                )
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                self.reset_progress()
                self.title_field.setStringValue_(self.committed_adventure_name)
                show_alert(f"Could not {operation} the Adventure.", str(exc))
                self.set_status(f"Adventure {operation} failed.")
                return
            self.reset_progress()
            self.load_project_configuration(target_path, flush_current=False)
            self.set_status(f"Adventure {operation} completed: {target_path.name}")
        finally:
            self.adventure_name_commit_in_progress = False
            self._set_adventure_name_editing(False)

    @objc.IBAction
    def controlFileCommitted_(self, _sender):
        if self.project_file_menu_refreshing or self.current_project_dir is None:
            return
        value = str(self.control_file_field.stringValue()).strip()
        if not value:
            value = f"{project_filename_base(self._current_project_name())}-sorted.lst"
        name = Path(value).name
        if Path(name).suffix.lower() != ".lst":
            show_alert("Control file must use the .lst extension.", name)
            if self.current_control_file is not None:
                self.control_file_field.setStringValue_(self.current_control_file.name)
            return
        self.current_control_file = (self.current_project_dir / name).resolve(strict=False)
        self.control_file_field.setStringValue_(name)
        self.control_table_rows = []
        self.control_table_path = None
        self.control_table_file_signature = None
        self.control_table_pending_refresh = None
        self.mark_dirty(immediate=True)
        self.refresh_control_file_display()
        self._update_slideshow_continue_button()

    @objc.IBAction
    def chooseProjectDirectory_(self, _sender):
        panel = NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(False)
        panel.setCanChooseDirectories_(True)
        panel.setAllowsMultipleSelection_(False)
        if hasattr(panel, "setCanCreateDirectories_"):
            panel.setCanCreateDirectories_(True)
        if self.current_project_dir is not None:
            panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(self.current_project_dir)))
        if panel.runModal():
            url = panel.URL()
            if url is None:
                return
            project_dir = Path(str(url.path())).expanduser().resolve()
            if self._activate_project_directory(project_dir, allow_create=True):
                self.set_status(f"Selected project directory: {self.current_project_dir}")

    @objc.IBAction
    def chooseTitleImage_(self, _sender):
        project_dir = self._resolve_project_directory(
            allow_create=False,
            update_gpx_field=False,
        )
        if project_dir is None:
            return
        panel = NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(True)
        panel.setCanChooseDirectories_(False)
        panel.setAllowsMultipleSelection_(False)
        panel.setAllowedFileTypes_(
            sorted(extension.lstrip(".") for extension in IMAGE_EXTENSIONS)
        )
        panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(project_dir)))
        if not panel.runModal():
            return
        url = panel.URL()
        if url is None:
            return
        selected = Path(str(url.path())).expanduser().resolve(strict=False)
        self.title_image = selected
        self.title_image_field.setStringValue_(
            self._stored_optional_project_path(selected)
        )
        self.mark_dirty(immediate=True)
        self.set_status(f"Selected Intro title image: {selected.name}")

    @objc.IBAction
    def useFirstTitleImage_(self, _sender):
        self.title_image = None
        self.title_image_field.setStringValue_("")
        self.mark_dirty(immediate=True)
        self.set_status("The first still image in the control file will be used for the Intro.")

    @objc.IBAction
    def createAdventure_(self, _sender):
        project_dir = self._project_dir_path()
        if project_dir is not None:
            self._activate_project_directory(project_dir, allow_create=True)

    @objc.IBAction
    def editAdventure_(self, _sender):
        self.save_project_configuration()

    @objc.IBAction
    def saveAndExit_(self, _sender):
        if self.confirm_close():
            if getattr(self, "hosted_by_adventure_map", False):
                self.window.orderOut_(None)
                return
            NSApp().terminate_(None)

    @objc.IBAction
    def quit_(self, _sender):
        if self.confirm_close():
            if getattr(self, "hosted_by_adventure_map", False):
                self.window.orderOut_(None)
                return
            NSApp().terminate_(None)

    @objc.IBAction
    def gpxSelectionCommitted_(self, _sender):
        if self.handle_gpx_file_selection(show_errors=True):
            self._select_gpx_journey_source()
            self.gpx_ready_cache = True
            self.mark_dirty(immediate=True)

    def _copy_external_gpx_to_project(self, source_path: Path, target_path: Path, show_errors=True):
        source_path = source_path.expanduser().resolve(strict=False)
        target_path = target_path.expanduser().resolve(strict=False)
        if source_path.parent == target_path.parent and source_path.name == target_path.name:
            return target_path
        if not source_path.exists():
            if show_errors:
                show_alert("GPX file does not exist.", str(source_path))
            return None
        if not source_path.parent.exists() or not source_path.parent.is_dir():
            if show_errors:
                show_alert("Das Directory des GPX-Files existiert nicht.", str(source_path.parent))
            return None
        if not confirm_alert(
            "Copy GPX file into the project directory?",
            f"The selected file is outside the project directory:\n{source_path}\n\nIt will be copied to:\n{target_path}",
            "Copy",
            "Cancel",
        ):
            self.set_status("GPX copy cancelled.")
            return None
        if target_path.exists() and not confirm_alert(
            "Overwrite existing GPX file?",
            f"The file already exists in the project directory:\n{target_path}\n\nOverwrite it?",
            "Overwrite",
            "Cancel",
        ):
            self.set_status("GPX overwrite cancelled.")
            return None
        try:
            shutil.copy2(source_path, target_path)
        except OSError as exc:
            if show_errors:
                show_alert("Could not copy GPX file into the project directory.", str(exc))
            self.set_status("GPX copy failed.")
            return None
        self.set_status(f"Copied GPX file to {target_path.name}.")
        return target_path

    def _adopt_single_gpx_path(self, selected_path: Path, show_errors=True, target_basename: str | None = None):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            return None
        selected_path = selected_path.expanduser().resolve(strict=False)
        if selected_path.suffix.lower() != ".gpx":
            if show_errors:
                show_alert("Only .gpx files are supported.", str(selected_path))
            return None
        if not selected_path.parent.exists() or not selected_path.parent.is_dir():
            if show_errors:
                show_alert("Das Directory des GPX-Files existiert nicht.", str(selected_path.parent))
            return None
        if selected_path.parent == project_dir.resolve(strict=False):
            self._set_gpx_field_value(selected_path.name, manual=True)
            return selected_path
        basename = (target_basename or self._gpx_field_basename() or selected_path.name).strip()
        if not basename.lower().endswith(".gpx"):
            basename += ".gpx"
        target_path = project_dir / Path(basename).name
        copied_path = self._copy_external_gpx_to_project(selected_path, target_path, show_errors=show_errors)
        if copied_path is not None:
            self._set_gpx_field_value(copied_path.name, manual=True)
        return copied_path

    @objc.IBAction
    def selectGPXFile_(self, _sender):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            return
        detected_paths = sorted(
            project_dir.glob("*.gpx"),
            key=lambda path: path.name.casefold(),
        )
        if detected_paths:
            alert = NSAlert.alloc().init()
            alert.setMessageText_("Use GPX files found in this project?")
            names = "\n".join(f"• {path.name}" for path in detected_paths)
            alert.setInformativeText_(
                f"The following GPX file(s) are selected by default:\n\n{names}\n\n"
                "Use all of them, or open the file chooser to select a different set."
            )
            alert.addButtonWithTitle_(
                "Use This File" if len(detected_paths) == 1 else "Use All Detected Files"
            )
            alert.addButtonWithTitle_("Choose Other Files")
            alert.addButtonWithTitle_("Cancel")
            detected_result = alert.runModal()
            if detected_result == 1000:
                self._use_selected_gpx_paths(detected_paths, project_dir)
                return
            if detected_result != 1001:
                return
        panel = NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(True)
        panel.setCanChooseDirectories_(False)
        panel.setAllowsMultipleSelection_(True)
        panel.setAllowedFileTypes_(["gpx"])
        if hasattr(panel, "setDirectoryURL_"):
            panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(project_dir)))
        if panel.runModal():
            urls = panel.URLs()
            if urls is None:
                return
            selected_paths = [Path(str(url.path())).expanduser().resolve(strict=False) for url in urls]
            self._use_selected_gpx_paths(selected_paths, project_dir)

    def _use_selected_gpx_paths(self, selected_paths, project_dir):
        """Adopt one selected GPX or open all selected files for joining."""
        selected_paths = list(
            dict.fromkeys(
                Path(path).expanduser().resolve(strict=False)
                for path in selected_paths
            )
        )
        if not selected_paths:
            return
        if len(selected_paths) == 1:
            adopted_path = self._adopt_single_gpx_path(
                selected_paths[0],
                show_errors=True,
            )
            if adopted_path is not None:
                self._accept_existing_project_gpx(adopted_path)
            return
        target_name = self._gpx_field_basename()
        if not target_name:
            default_path = self._default_gpx_path()
            target_name = (
                default_path.name if default_path is not None else "project.gpx"
            )
        target_path = project_dir / Path(target_name).name
        self._set_gpx_field_value(target_path.name, manual=True)
        self._open_gpx_editor(
            input_paths=selected_paths,
            output_path=target_path.resolve(strict=False),
        )
        self.mark_dirty()

    @objc.IBAction
    def openGPXFolder_(self, _sender):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            show_alert("Please choose a project directory first.")
            return
        gpx_files = sorted(project_dir.glob("*.gpx"), key=lambda path: path.name.lower())
        if gpx_files:
            urls = [NSURL.fileURLWithPath_(str(path)) for path in gpx_files]
            NSWorkspace.sharedWorkspace().activateFileViewerSelectingURLs_(urls)
            self.set_status(f"Opened Finder with {len(gpx_files)} GPX file(s) selected.")
        else:
            NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(project_dir)))
            self.set_status("Opened project directory. No GPX files found yet.")

    def _geolocation_options(self, *, include_tracks=False):
        options = {
            "distance": self.parameters["locations.reuse_radius_m"],
            "geocode_timeout_seconds": self.parameters["locations.timeout_seconds"],
            "geocode_pacing_min_seconds": self.parameters["locations.pacing_min_seconds"],
            "geocode_pacing_max_seconds": self.parameters["locations.pacing_max_seconds"],
        }
        if include_tracks:
            summary_path = self._current_tracks_summary_path_if_available()
            if summary_path is not None and summary_path.is_file():
                options["tracks"] = summary_path
        return options

    def _media_map_options_from_values(
        self,
        trackimages_dir,
        filename_base,
        parameter_values,
    ):
        """Return media-map settings without reading Cocoa controls."""
        maximum_zoom = int(parameter_values["maps.maximum_zoom"])
        return {
            "output_dir": str(trackimages_dir) if trackimages_dir is not None else "",
            "filename_base": filename_base,
            "include_hidden_tracks": bool(parameter_values.get("slideshow.include_hidden_tracks", False)),
            "zoom_level": min(int(parameter_values["trackmaps.zoom"]), maximum_zoom),
            "image_size": self._track_map_image_size(parameter_values),
            "font_factor": parameter_values["trackmaps.font_factor"],
            "background_color": parameter_values["trackmaps.background_color"],
            "title_color": parameter_values["trackmaps.title_color"],
            "map_provider": parameter_values["maps.output_provider"],
            "geoapify_style": parameter_values.get("maps.output_geoapify_style", "osm-bright"),
            "map_credential_id": parameter_values["maps.credential_id"],
            "custom_map_url": parameter_values["maps.custom_url"],
            "custom_map_attribution": parameter_values["maps.custom_attribution"],
            "maximum_map_zoom": maximum_zoom,
            "map_request_timeout_seconds": parameter_values["maps.request_timeout_seconds"],
            "map_layout": "standard",
            "map_layouts": ("standard", "time-lapse"),
            "track_edge_margin_fraction": parameter_values["trackmaps.edge_margin_fraction"],
            "adventure_render_parameters": self._track_map_parameter_signature(
                "standard", parameter_values
            ),
            "adventure_overview_render_parameters": self._track_map_parameter_signature(
                "overview", parameter_values
            ),
            "adventure_render_parameters_by_layout": {
                "standard": self._track_map_parameter_signature(
                    "standard", parameter_values
                ),
                "time-lapse": self._track_map_parameter_signature(
                    "time-lapse", parameter_values
                ),
            },
        }

    def _media_map_options(self):
        """Return map-rendering settings used for control-file media maps."""
        return self._media_map_options_from_values(
            self._track_images_dir(),
            self._control_file_base_name(),
            self.parameters,
        )
    @cache_job(lambda: DEFAULT_TILE_CACHE_DIR)
    def _generate_missing_project_maps_worker(
        self,
        *,
        project_dir,
        control_path,
        cancel_event,
        output_writer=None,
        status_callback=None,
        required_map_names=None,
    ):
        """Generate only missing/stale project maps through the shared stage plan."""
        project_dir = Path(project_dir).resolve(strict=False)
        control_path = Path(control_path).resolve(strict=False)
        trackimages_dir = project_dir / "trackimages"
        trackimages_dir.mkdir(parents=True, exist_ok=True)
        project_name = self._current_project_name()
        media_only = self._uses_media_only_maps()
        gpx_path = None if media_only else self._current_single_gpx_path()
        failures = []
        created_paths = []
        required_names = (
            {filename_comparison_key(Path(str(name)).name, case_sensitive=False) for name in required_map_names}
            if required_map_names is not None
            else None
        )

        def report(message):
            if output_writer is not None:
                output_writer.write(f"{message}\n")
            if status_callback is not None:
                status_callback(message)

        tracks_summary_path = None
        context = None
        current_map_names = set()
        control_review_required = False
        route_context_repair = False
        authored_text = playback_text = None
        projected_issues = None
        validation_context = None
        include_hidden = bool(self.parameters.get("slideshow.include_hidden_tracks", False))
        skip_remaining_maps = bool(
            media_only
            and str(self.parameters.get("maps.output_provider", "osm")) == "osm"
        )
        if skip_remaining_maps:
            report(
                "Public OpenStreetMap will not download missing tiles during automatic project "
                "generation. Configure a production provider or generate one selected map manually."
            )
        if not media_only:
            if gpx_path is None or not gpx_path.is_file():
                raise ValueError(
                    "No confirmed GPX file is available. Choose a GPX file or use media-only mode."
                )
            report("Preparing GPX tracks and checking generated maps...")

            def check_cancelled_at_track_boundary():
                if cancel_event.is_set():
                    raise RuntimeError("Map generation cancelled")

            common_options = self._plot_common_options(project_name, trackimages_dir)
            common_options["track_processing_callback"] = check_cancelled_at_track_boundary
            context = prepare_with_options(
                str(gpx_path),
                plot_tracks="all",
                **common_options,
            )
            context["args"].cancel_event = cancel_event
            if self.control_table_dirty:
                report(
                    "Map relinking is deferred until the open control-file edits are saved."
                )
            else:
                reconciliation_report = reconcile_track_sidecars(
                    context,
                    render_parameters_by_layout={
                        "standard": self._track_map_parameter_signature("standard"),
                        "time-lapse": self._track_map_parameter_signature("time-lapse"),
                    },
                )
                if reconciliation_report.reused:
                    report(
                        f"Reused {len(reconciliation_report.reused)} existing map image(s) "
                        "after geometry verification; no tiles were downloaded."
                    )
                metadata_only = len(reconciliation_report.repaired)
                if metadata_only:
                    report(
                        f"Repaired metadata for {metadata_only} existing map sidecar(s)."
                    )
                if reconciliation_report.substantive_parameter_changes:
                    report(
                        f"Kept {len(reconciliation_report.substantive_parameter_changes)} "
                        "map image(s) selected because rendering settings changed."
                    )
                if reconciliation_report.ambiguous:
                    report(
                        f"Left {len(reconciliation_report.ambiguous)} ambiguous map sidecar(s) "
                        "for normal regeneration."
                    )
                if required_names is None:
                    relink_report = relink_numbered_track_assets(
                        context,
                        project_dir=self.current_project_dir,
                    )
                    if relink_report.relinked:
                        report(
                            f"Relinked {len(relink_report.relinked)} existing map image(s) "
                            "to the current track assets without rendering."
                        )
                    if relink_report.skipped:
                        report(
                            f"No safe reusable match for {len(relink_report.skipped)} map asset(s). "
                            "Only required missing or outdated maps will be generated."
                        )
                        for reason in relink_report.skipped[:3]:
                            report(f"  {reason}")
            # A focused playback repair must not prune maps outside its scope.
            removed = self._cleanup_obsolete_track_map_files(context) if required_names is None else []
            if removed:
                report(f"Removed {len(removed)} obsolete map file(s).")
            candidate_summary = Path(context["table_json_path"]).resolve(strict=False)
            if required_names is not None:
                execute_map_variants_from_context(context, selected_track_numbers=[])
                authored_text = control_path.read_text(encoding="utf-8")
                playback_text = authored_text
                if candidate_summary.is_file():
                    playback_text, obsolete = playback_map_repair_target(
                        project_dir, control_path, candidate_summary, authored_text, required_map_names,
                        include_hidden=include_hidden,
                    )
                    if obsolete:
                        report(f"Preparing current stage maps for {len(obsolete)} outdated control-file references.")
                validation_context = {**context, "include_hidden_tracks": include_hidden}

            current_map_names.add(filename_comparison_key(Path(context["overview_path"]).name, case_sensitive=False))
            for track in context.get("tracks", []):
                for key in ("track_plot_image_filename", "track_plot_time_lapse_image_filename"):
                    if track.get(key):
                        current_map_names.add(filename_comparison_key(Path(track[key]).name, case_sensitive=False))
            if playback_text != authored_text:
                from slideshow_stages import StageRoutesIncomplete
                try:
                    projected_issues = slideshow_dependency_issues(playback_text, trackimages_dir, validation_context)
                except StageRoutesIncomplete:
                    projected_issues = {"maps": []}
                # Stage and individual backgrounds use the reviewed plan below.
                overview = filename_comparison_key(Path(context["overview_path"]).name, case_sensitive=False)
                update_numbers = [0] if overview in {
                    filename_comparison_key(name, case_sensitive=False) for name in projected_issues["maps"]
                } else []
            else:
                update_numbers, unknown_names = select_map_repair_numbers(
                    context, self._track_map_update_numbers(gpx_path, context), required_names,
                )
                if unknown_names:
                    report("Some control-file map names differ from the current map plan. "
                           "Checking missing or stale current maps before reviewing references.")
            include_overview = 0 in update_numbers
            track_numbers = [number for number in update_numbers if number > 0]
            public_osm_automatic = (
                str(self.parameters.get("maps.output_provider", "osm")) == "osm"
                and bool(update_numbers)
            )

            def paired_progress(_current, _total, name, layout):
                if cancel_event.is_set():
                    raise RuntimeError("Map generation cancelled")
                report(
                    "Generating overview..."
                    if layout == "overview"
                    else f"Generating {layout} map: {name}"
                )

            try:
                result = execute_map_variants_from_context(
                    context,
                    selected_track_numbers=[] if public_osm_automatic else track_numbers,
                    plot_overview=False if public_osm_automatic else include_overview,
                    map_layouts=("standard", "time-lapse"),
                    render_parameters_by_layout={
                        "standard": self._track_map_parameter_signature("standard"),
                        "time-lapse": self._track_map_parameter_signature("time-lapse"),
                    },
                    progress_callback=paired_progress,
                    write_summary=required_names is None,
                ) if required_names is None or update_numbers else {}
                created_paths.extend(result.get("created_paths", []))
                if public_osm_automatic:
                    message = (
                        "Public OpenStreetMap is limited to manually selected individual maps. "
                        "Choose a production provider in Settings or use Generate and Update Maps "
                        "for one map at a time."
                    )
                    failures.append({"filename": "GPX maps", "error": message})
                    skip_remaining_maps = True
                    report(message)
            except Exception as exc:
                if cancel_event.is_set():
                    raise GeoLocationsCancelled("Aborted.") from exc
                failures.append({"filename": "GPX maps", "error": str(exc)})
                skip_remaining_maps = True
                report(f"Stopped further map downloads after a provider failure: {exc}")
            if candidate_summary.is_file():
                tracks_summary_path = candidate_summary

        if cancel_event.is_set():
            raise GeoLocationsCancelled("Aborted.")
        report("Checking media-stage maps...")
        media_options = self._media_map_options()
        media_options.update(
            {
                "map_layouts": ("standard", "time-lapse"),
                "only_missing_or_stale": True,
                "continue_on_map_error": True,
                "map_failures": failures,
                "skip_rendering": skip_remaining_maps,
                "adventure_render_parameters_by_layout": {
                    "standard": self._track_map_parameter_signature("standard"),
                    "time-lapse": self._track_map_parameter_signature("time-lapse"),
                },
            }
        )
        if required_names is not None:
            media_options["requested_filenames"] = required_names
        if playback_text is not None and not failures:
            from slideshow_stages import StageRoutesIncomplete
            try:
                issues = (projected_issues if projected_issues is not None
                          else slideshow_dependency_issues(playback_text, trackimages_dir, validation_context))
            except StageRoutesIncomplete:
                issues = {"maps": []}
            media_options["requested_filenames"] = {
                filename_comparison_key(name, case_sensitive=False) for name in issues["maps"]
            }
            media_options["playback_repair"] = True
        plan = project_map_plan_from_sidecars(
            project_dir,
            control_path,
            tracks_summary_path=tracks_summary_path,
            sort_date_sections_by_tracks=self._use_track_order(),
            media_map_options=media_options,
            infer_gps_from_tracks=tracks_summary_path is not None and playback_text is None,
            place_equivalence_m=self.parameters["locations.reuse_radius_m"],
            authored_control_text=playback_text,
        )
        if playback_text is not None and getattr(plan, "tracks_summary", None) is not None:
            plan.stage_map_specs.extend(playback_track_map_specs(plan, playback_text,
                                        media_options["requested_filenames"], media_options))
        removed_media = (self._cleanup_obsolete_media_map_files(plan, trackimages_dir)
                         if required_names is None else [])
        if removed_media:
            report(f"Removed {len(removed_media)} obsolete media map file(s).")
        created_paths.extend(
            render_project_map_plan(
                plan,
                control_path,
                media_options,
                output_writer=output_writer,
            )
        )
        # A successful renderer return is not evidence that authored dependencies
        # were repaired. In particular, old filenames may require user review.
        if required_names is not None and not failures:
            control_text = playback_text if playback_text is not None else control_path.read_text(encoding="utf-8")
            if authored_text is not None and authored_text != control_path.read_text(encoding="utf-8"):
                raise ValueError("The control file changed while preparing maps. Please start the slide show again.")
            reviewed_references = authored_text is not None and control_text != authored_text
            from slideshow_stages import StageRoutesIncomplete
            try:
                result = (slideshow_dependency_issues(control_text, trackimages_dir, validation_context)
                          if context is not None else {"maps": missing_control_map_assets(control_text, trackimages_dir)})
                remaining = result["maps"]
                if reviewed_references:
                    failures.extend({"filename": name, "error": "Current derived track data is required before playback."}
                                    for name in result.get("derived", ()))
            except StageRoutesIncomplete as exc:
                remaining = []
                control_review_required = route_context_repair = True
                report(str(exc))
            external_references = {
                filename_comparison_key(path.name, case_sensitive=False)
                for path in referenced_control_map_assets(control_text, trackimages_dir)
                if not path.resolve(strict=False).is_relative_to(trackimages_dir.resolve(strict=False))
            }
            for spec in [*plan.media_map_specs, *getattr(plan, "stage_map_specs", ())]:
                name = spec.get("filename")
                if name:
                    current_map_names.update(filename_comparison_key(filename, case_sensitive=False)
                                             for filename in (Path(name).name, time_lapse_track_map_name(Path(name).name)))
            if context is None and plan.overview_name:
                current_map_names.add(filename_comparison_key(Path(plan.overview_name).name, case_sensitive=False))
            for name in remaining:
                key = filename_comparison_key(name, case_sensitive=False)
                if not reviewed_references and key not in required_names:
                    continue
                if (not reviewed_references and context is not None
                        and (key not in current_map_names or key in external_references)):
                    control_review_required = True
                    report(f"Control-file review required for older map reference: {name}")
                else:
                    failures.append({"filename": name, "error":
                        "Map is still missing or geometrically outdated after preparation. "
                        "Playback was not restarted; inspect the processing details and retry map generation."})
            if reviewed_references and not failures:
                control_review_required = True
                report("Replacement map dependencies are ready. Review the control-file references to continue playback.")
        return {
            "created_count": len(created_paths),
            "created_paths": [str(path) for path in created_paths],
            "failures": failures,
            "control_review_required": control_review_required,
            "route_context_repair": route_context_repair,
            "map_reference_repair": bool(authored_text is not None and playback_text != authored_text
                                         and control_review_required and not failures),
            "original_control_text": authored_text if playback_text != authored_text and control_review_required
            and not failures else None,
            "validated_sources": (file_signature(gpx_path), file_signature(control_path))
            if gpx_path is not None and control_review_required and not failures else None,
            "tracks_summary_path": (
                str(tracks_summary_path) if tracks_summary_path is not None else None
            ),
        }

    def startAutomaticMapGeneration_(self, imported_paths):
        """Run selective map maintenance after automatic metadata preparation."""
        if self.geolocations_thread is not None and self.geolocations_thread.is_alive():
            return
        if not self._ensure_automatic_map_provider(
            ("automatic_maps", list(imported_paths or []))
        ):
            if self.pending_map_provider_action is None:
                self._restore_review_after_map_failure()
            if self.pending_map_provider_action is None and self.geolocations_running:
                self._finish_geolocations_run(
                    "Map-provider setup was deferred.",
                    "Metadata is ready; configure a production map provider to continue automatic Map Generation.",
                )
            return
        project_dir = self._resolve_project_directory(
            allow_create=False,
            update_gpx_field=False,
        )
        control_path = self._control_file_path()
        if project_dir is None or control_path is None:
            return
        self.automatic_map_pending_imported_paths = list(imported_paths or [])
        self.automatic_map_review_control = bool(
            control_path.is_file()
            and not getattr(self, "pending_slideshow_after_map_generation", None)
        )
        self._prepare_geolocations_window("Generate and Update Maps")
        self.appendGeoLocationsOutputLine_(
            "Checking the shared overview and paired Standard/Time-Lapse maps."
        )
        self.set_status("Checking missing and outdated maps...")
        self.progress_bar.setIndeterminate_(True)
        self.progress_bar.setHidden_(False)
        self.progress_bar.startAnimation_(None)
        cancel_event = threading.Event()
        self.geolocations_cancel_event = cancel_event
        self.geolocations_mode = "automatic_maps"
        output_writer = GeoLocationsOutputWriter(self)

        def status_callback(message):
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "setStatusFromWorker:",
                str(message),
                False,
            )

        def run_task():
            try:
                pending_request = getattr(
                    self, "pending_slideshow_after_map_generation", None
                )
                required_map_names = (
                    pending_request.get("required_map_names")
                    if isinstance(pending_request, dict)
                    else None
                )
                self.automatic_map_generation_result = (
                    self._generate_missing_project_maps_worker(
                        project_dir=project_dir,
                        control_path=control_path,
                        cancel_event=cancel_event,
                        output_writer=output_writer,
                        status_callback=status_callback,
                        required_map_names=required_map_names,
                    )
                )
            except GeoLocationsCancelled:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "geoLocationsRunFinished:",
                    "cancelled",
                    True,
                )
                return
            except Exception as exc:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "geoLocationsRunFinished:",
                    f"error: {exc}",
                    True,
                )
                return
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "geoLocationsRunFinished:",
                "success",
                True,
            )

        self.geolocations_thread = threading.Thread(
            target=run_task,
            name="automatic-map-generation",
            daemon=True,
        )
        self.geolocations_thread.start()

    def startControlCreationAfterMaps_(self, _sender):
        """Continue the retained processing run with control-file creation."""
        self._start_assistant_control_assets_creation()

    def offerControlUpdateAfterMaps_(self, _sender):
        """Ask before synchronizing an existing, potentially edited control file."""
        if confirm_alert(
            "Update the existing slide-show control file?",
            "Metadata and maps are ready. Update Control File will review required "
            "map references and media changes without replacing manual ordering.",
            "Review Update",
            "Keep Existing File",
        ):
            pending = list(self.pending_control_update_after_status or [])
            self.pending_control_update_after_status = None
            waiting = getattr(self, "pending_slideshow_after_map_generation", None)
            if waiting and waiting.get("map_reference_repair"):
                started = self._start_control_file_update_analysis(paths=[], imported_paths=None)
            else:
                started = self._start_control_file_update_analysis(imported_paths=pending if pending else None)
            if not started and waiting and waiting.get("awaiting_review"):
                self.pending_slideshow_after_map_generation = None
            return
        self.pending_control_update_after_status = None
        self.pending_slideshow_after_map_generation = None
        self._finish_geolocations_run(
            "Adventure processing complete; the existing control file was retained.",
            "Maps updated; existing control file retained.",
        )

    @objc.IBAction
    def updateMediaMetadata_(self, _sender):
        include_place_names = bool(
            self.media_place_names_checkbox.state() == NSControlStateValueOn
        )
        self.discovered_media_generate_maps = True
        self._start_assistant_metadata_preparation(include_place_names)

    def _start_automatic_media_metadata(
        self,
        imported_paths=None,
        *,
        generate_maps=True,
        record_as_imported=True,
    ):
        """Prepare sidecars after media acceptance and defer control updates until completion."""
        control_path = self._control_file_path()
        if (
            record_as_imported
            and imported_paths
            and control_path is not None
            and control_path.is_file()
        ):
            try:
                mark_imported_media(control_path, imported_paths)
            except OSError as exc:
                self.appendGeoLocationsOutputLine_(
                    f"Could not record imported-media membership: {exc}"
                )
        pending = {
            str(Path(path).resolve(strict=False))
            for path in (imported_paths or [])
        }
        existing = {
            str(Path(path).resolve(strict=False))
            for path in getattr(self, "pending_imported_media_for_control_update", [])
        }
        self.pending_imported_media_for_control_update = sorted(existing | pending)
        self.discovered_media_generate_maps = bool(generate_maps)
        self._start_assistant_metadata_preparation(
            bool(self.parameters.get("locations.add_place_names", True)),
            requested_paths=sorted(pending) if imported_paths is not None else None,
        )

    def startPendingImportedMediaUpdate_(self, paths):
        pending_paths = [Path(str(path)).resolve(strict=False) for path in (paths or [])]
        if (
            self._control_file_path() is not None
            and self._control_file_path().is_file()
        ):
            self._start_control_file_update_analysis(imported_paths=pending_paths)

    def _start_assistant_metadata_preparation(
        self, include_place_names, requested_paths=None
    ):
        """Prepare only missing, invalid, legacy, or changed sidecars for onboarding."""
        if self.geolocations_thread is not None and self.geolocations_thread.is_alive():
            show_alert("A metadata operation is already running.")
            return
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            return
        media_paths = (
            [Path(path).resolve(strict=False) for path in requested_paths]
            if requested_paths is not None
            else [Path(item["path"]) for item in self.project_media_items()]
        )
        if not media_paths:
            self.pending_imported_media_for_control_update = []
            show_alert("No photos or videos are available.")
            return
        self._prepare_geolocations_window("Prepare Media Metadata")
        self.appendGeoLocationsOutputLine_(
            "Checking sidecars; current metadata is reused and only missing, invalid, legacy, or changed files are prepared."
        )
        self.set_status("Checking media metadata...")
        self.set_progress(0.0, max(len(media_paths), 1))
        cancel_event = threading.Event()
        self.geolocations_cancel_event = cancel_event
        self.geolocations_mode = "assistant_metadata"
        self.geolocations_temp_paths = []
        self.assistant_metadata_place_names = bool(include_place_names)
        include_weather = bool(self.parameters.get("weather.enabled", False))
        self.assistant_metadata_places_skipped = False
        self.assistant_metadata_place_report = None
        self.assistant_metadata_candidate_paths = []
        self.workflow_assistant_state["place_names_requested"] = bool(include_place_names)
        overwrite_place_names = False
        output_writer = GeoLocationsOutputWriter(self)
        media_only = self._uses_media_only_maps()

        def progress_callback(current, total, filename):
            label = f"Preparing metadata {current}/{total}: {filename}" if filename else "Checking media metadata..."
            self.performSelectorOnMainThread_withObject_waitUntilDone_("setStatusFromWorker:", label, True)
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "setProgressFromWorker:", (float(current), float(max(total, 1))), True
            )

        def detail_callback(line):
            output_writer.write(f"{line}\n")

        def run_task():
            try:
                output_writer.write("\n=== Indexing media identity ===\n")
                identity_report = index_media_file_identities(
                    project_dir,
                    media_paths=media_paths if requested_paths is not None else None,
                    legacy_source_project=self.media_identity_source_project,
                    progress_callback=progress_callback,
                    detail_callback=detail_callback,
                    cancel_event=cancel_event,
                )
                output_writer.write(
                    "Media identity: "
                    f"{identity_report.indexed} indexed, "
                    f"{identity_report.already_indexed} already indexed, "
                    f"{identity_report.deferred} deferred for metadata refresh.\n"
                )
                output_writer.write("\n=== Preparing media metadata ===\n")
                candidates = discover_media_update_candidates(
                    project_dir,
                    imported_paths=media_paths if requested_paths is not None else None,
                    only_imported=requested_paths is not None,
                    progress_callback=progress_callback,
                    detail_callback=detail_callback,
                    cancel_event=cancel_event,
                )
                self.assistant_metadata_candidate_paths = [
                    str(item.media_path.resolve(strict=False))
                    for item in candidates
                ]
                actions = {str(item.media_path): item.action for item in candidates}
                plan = analyze_control_file_updates(
                    project_dir,
                    [item.media_path for item in candidates],
                    control_file=None,
                    tracks_summary_path=None,
                    actions=actions,
                    media_only=media_only,
                    progress_callback=progress_callback,
                    detail_callback=detail_callback,
                    cancel_event=cancel_event,
                    place_equivalence_m=self.parameters["locations.reuse_radius_m"],
                )
                result = commit_control_file_update_plan(
                    plan,
                    update_place_names=False,
                    progress_callback=progress_callback,
                    detail_callback=lambda line: output_writer.write(f"{line}\n"),
                    cancel_event=cancel_event,
                )
                self.assistant_metadata_result = {
                    "total": len(media_paths),
                    "candidates": len(candidates),
                    "result": result.media,
                }
                if include_weather:
                    output_writer.write("\n=== Historical Weather ===\n")
                    self.geolocations_mode = "assistant_weather"
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "setWeatherSkipAvailable:", True, True
                    )
                    try:
                        weather_report = enrich_media_weather(
                            media_paths,
                            options=self._historical_weather_options(),
                            progress_callback=lambda current, total, filename: progress_callback(
                                current,
                                total,
                                f"Weather: {filename}" if filename else "Historical weather",
                            ),
                            detail_callback=detail_callback,
                            cancel_event=cancel_event,
                        )
                        output_writer.write(
                            "Historical weather: "
                            f"{weather_report.updated} downloaded, "
                            f"{weather_report.reused} reused, "
                            f"{weather_report.current} already current, "
                            f"{weather_report.missing_gps} without GPS, "
                            f"{weather_report.failed + weather_report.unavailable} unavailable.\n"
                        )
                    except WeatherCancelled:
                        if not self.geolocations_skip_weather:
                            raise GeoLocationsCancelled("Aborted.")
                        cancel_event.clear()
                        output_writer.write("Historical weather skipped for this run.\n")
                    finally:
                        self.geolocations_mode = "assistant_metadata"
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "setWeatherSkipAvailable:", False, True
                        )
                if include_place_names:
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "setPlaceNameSkipAvailable:", True, True
                    )
                    try:
                        place_result = run_geolocations_with_options(
                            project_dir,
                            redo_reverse_geolocation=True,
                            overwrite_reverse_geolocation=overwrite_place_names,
                            infer_gps_from_tracks=False,
                            progress_callback=progress_callback,
                            stdout=output_writer,
                            stderr=output_writer,
                            cancel_event=cancel_event,
                            **self._geolocation_options(include_tracks=True),
                        )
                        self.assistant_metadata_place_report = place_result.get(
                            "place_update_report"
                        )
                    except GeoLocationsCancelled:
                        if not self.geolocations_skip_place_names:
                            raise
                        self.assistant_metadata_places_skipped = True
                    finally:
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "setPlaceNameSkipAvailable:", False, True
                        )
            except GeoLocationsCancelled:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "geoLocationsRunFinished:", "cancelled", True
                )
                return
            except Exception as exc:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "geoLocationsRunFinished:", f"error: {exc}", True
                )
                return
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "geoLocationsRunFinished:", "success", True
            )

        self.geolocations_thread = threading.Thread(
            target=run_task, name="assistant-metadata", daemon=True
        )
        self.geolocations_thread.start()

    def _start_assistant_control_assets_creation(self):
        """Create the control file plus both map variants as one guided operation."""
        if self.geolocations_thread is not None and self.geolocations_thread.is_alive():
            show_alert("A control-file or metadata operation is already running.")
            return
        if hasattr(self, "flush_adventure_autosave") and not self.flush_adventure_autosave():
            return
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        control_path = self._control_file_path()
        trackimages_dir = self._track_images_dir()
        if project_dir is None or control_path is None or trackimages_dir is None:
            return
        if not self.assistant_control_skip_maps and not self._ensure_automatic_map_provider(
            ("control_assets", None)
        ):
            return
        replace_without_confirmation = bool(
            self.assistant_control_replace_without_confirmation
        )
        self.assistant_control_replace_without_confirmation = False
        if control_path.exists() and not replace_without_confirmation:
            if not confirm_alert(
                "Replace the existing slide-show control file?",
                "The current file will be replaced only after the new list has been prepared successfully.",
                "Replace",
                "Cancel",
            ):
                return
        media_only = self._uses_media_only_maps()
        skip_map_generation = bool(self.assistant_control_skip_maps)
        self.assistant_control_skip_maps = False
        gpx_path = None if media_only else self._current_single_gpx_path()
        if not media_only and (gpx_path is None or not gpx_path.is_file()):
            show_alert(
                "No confirmed GPX file is available.",
                "Choose a GPX file or select No GPX file - use only photos in the GPX Files section first.",
            )
            return

        trackimages_dir.mkdir(parents=True, exist_ok=True)
        staging_dir = Path(tempfile.mkdtemp(prefix=".mycamino-control-", dir=project_dir))
        staged_photolist = staging_dir / control_path.name
        staged_control = build_sorted_output_path(staged_photolist)
        self.geolocations_temp_paths = [staged_photolist, staged_control]
        self._prepare_geolocations_window("Create Control File and Maps")
        self.appendGeoLocationsOutputLine_("Creating the overview and both Standard and Time-Lapse map variants.")
        self.set_status("Preparing control file and maps...")
        self.set_progress(0.0, 4.0)
        cancel_event = threading.Event()
        self.geolocations_cancel_event = cancel_event
        self.geolocations_mode = "assistant_control_assets"
        self.geolocations_result_path = control_path
        self.assistant_control_map_failures = []
        output_writer = GeoLocationsOutputWriter(self)
        media_map_options = self._media_map_options()
        media_map_options.update(
            {
                "map_layouts": ("standard", "time-lapse"),
                "only_missing_or_stale": True,
                "continue_on_map_error": True,
                "map_failures": [],
                "adventure_render_parameters_by_layout": {
                    "standard": self._track_map_parameter_signature("standard"),
                    "time-lapse": self._track_map_parameter_signature("time-lapse"),
                },
            }
        )
        if skip_map_generation:
            media_map_options["skip_rendering"] = True
        geolocation_options = self._geolocation_options()
        requested_places = bool(self.parameters.get("locations.add_place_names", True))
        requested_weather = bool(self.parameters.get("weather.enabled", False))
        defer_optional_enrichment = bool(
            getattr(self, "hosted_by_adventure_map", False)
            and getattr(self, "adventure_map_host", None) is not None
        )
        weather_media_paths = [Path(item["path"]) for item in self.project_media_items()]
        overwrite_requested_places = False
        self.workflow_assistant_state["place_names_requested"] = requested_places
        self.assistant_control_places_skipped = False
        project_name = self._current_project_name()
        sort_by_tracks = self._use_track_order()

        def report_progress(value, label):
            self.performSelectorOnMainThread_withObject_waitUntilDone_("setStatusFromWorker:", label, True)
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "setProgressFromWorker:", (float(value), 4.0), True
            )

        def media_progress(current, total, filename):
            fraction = float(current) / float(max(total, 1))
            report_progress(2.0 + fraction, f"Creating control file {current}/{total}: {filename}" if filename else "Creating control file...")

        def run_task():
            map_failures = media_map_options["map_failures"]
            try:
                if skip_map_generation:
                    summary_path = None if media_only else self._tracks_summary_json_path()
                    map_result = {
                        "failures": [],
                        "tracks_summary_path": (
                            str(summary_path)
                            if summary_path is not None and summary_path.is_file()
                            else None
                        ),
                    }
                    report_progress(1.0, "Maps already prepared; creating the control file.")
                else:
                    map_result = self._generate_missing_project_maps_worker(
                        project_dir=project_dir,
                        control_path=control_path,
                        cancel_event=cancel_event,
                        output_writer=output_writer,
                        status_callback=lambda message: report_progress(1.0, message),
                    )
                for failure in map_result.get("failures", []):
                    if failure not in map_failures:
                        map_failures.append(failure)
                if map_failures:
                    self.assistant_control_map_failures = list(map_failures)
                    output_writer.write(
                        "Required maps are incomplete; the existing control file was left unchanged.\n"
                    )
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "geoLocationsRunFinished:", "success", True
                    )
                    return
                summary_text = map_result.get("tracks_summary_path")
                tracks_summary_path = (
                    Path(summary_text).resolve(strict=False)
                    if summary_text
                    else None
                )
                if map_failures:
                    media_map_options["skip_rendering"] = True

                run_geolocations_with_options(
                    project_dir,
                    photolist=staged_photolist,
                    tracks=tracks_summary_path,
                    infer_gps_from_tracks=bool(tracks_summary_path),
                    sort_date_sections_by_tracks=sort_by_tracks,
                    media_map_options=media_map_options,
                    progress_callback=media_progress,
                    stdout=output_writer,
                    stderr=output_writer,
                    cancel_event=cancel_event,
                    **geolocation_options,
                )
                if cancel_event.is_set():
                    raise GeoLocationsCancelled("Aborted.")
                missing_maps = missing_control_map_assets(
                    staged_control.read_text(encoding="utf-8"),
                    trackimages_dir,
                )
                if missing_maps:
                    self.assistant_control_map_failures = [
                        {
                            "filename": name,
                            "error": "required map asset is unavailable",
                        }
                        for name in missing_maps
                    ]
                    output_writer.write(
                        "Required maps are incomplete; the control file was not installed.\n"
                    )
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "geoLocationsRunFinished:", "success", True
                    )
                    return
                os.replace(staged_control, control_path)
                report_progress(3.5, "Installing control file...")
                if requested_weather and not defer_optional_enrichment:
                    output_writer.write("\n=== Historical Weather ===\n")
                    self.geolocations_mode = "control_assets_weather"
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "setWeatherSkipAvailable:", True, True
                    )
                    try:
                        weather_report = enrich_media_weather(
                            weather_media_paths,
                            options=self._historical_weather_options(),
                            progress_callback=media_progress,
                            detail_callback=lambda line: output_writer.write(f"{line}\n"),
                            cancel_event=cancel_event,
                        )
                        output_writer.write(
                            "Historical weather: "
                            f"{weather_report.updated} downloaded, "
                            f"{weather_report.reused} reused, "
                            f"{weather_report.current} already current.\n"
                        )
                    except WeatherCancelled:
                        if not self.geolocations_skip_weather:
                            raise GeoLocationsCancelled("Aborted.")
                        cancel_event.clear()
                        output_writer.write("Historical weather skipped for this run.\n")
                    finally:
                        self.geolocations_mode = "assistant_control_assets"
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "setWeatherSkipAvailable:", False, True
                        )
                if (
                    requested_places
                    and tracks_summary_path is not None
                    and not defer_optional_enrichment
                ):
                    self.assistant_control_places_skipped = False
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "setPlaceNameSkipAvailable:", True, True
                    )
                    try:
                        run_geolocations_with_options(
                            project_dir,
                            tracks=tracks_summary_path,
                            redo_reverse_geolocation=True,
                            overwrite_reverse_geolocation=overwrite_requested_places,
                            infer_gps_from_tracks=False,
                            progress_callback=media_progress,
                            stdout=output_writer,
                            stderr=output_writer,
                            cancel_event=cancel_event,
                            **geolocation_options,
                        )
                    except GeoLocationsCancelled:
                        if not self.geolocations_skip_place_names:
                            raise
                        self.assistant_control_places_skipped = True
                    finally:
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "setPlaceNameSkipAvailable:", False, True
                        )
                self.assistant_control_map_failures = list(map_failures)
            except GeoLocationsCancelled:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "geoLocationsRunFinished:", "cancelled", True
                )
                return
            except Exception as exc:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "geoLocationsRunFinished:", f"error: {exc}", True
                )
                return
            finally:
                try:
                    shutil.rmtree(staging_dir)
                except OSError:
                    pass
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "geoLocationsRunFinished:", "success", True
            )

        self.geolocations_thread = threading.Thread(
            target=run_task, name="assistant-control-assets", daemon=True
        )
        self.geolocations_thread.start()

    @objc.IBAction
    def createControlFile_(self, _sender):
        self._start_assistant_control_assets_creation()

    def _createControlFileLegacy_(self, _sender):
        """Previous control-only workflow retained temporarily for API compatibility."""
        if self.geolocations_thread is not None and self.geolocations_thread.is_alive():
            show_alert("Control-file creation is already running.")
            return
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            show_alert("Please choose a project directory first.")
            return
        control_file_path = self._control_file_path()
        if control_file_path is None:
            show_alert("Please choose a project directory first.")
            return
        if not self._confirm_shared_asset_change("control_file", control_file_path.name, "control file"):
            return

        route_source = str(self.parameters.get("trackmaps.route_source", "automatic"))
        media_only = self._uses_media_only_maps()
        tracks_summary_path = None if media_only else self._tracks_summary_json_path()
        if not media_only and (tracks_summary_path is None or not tracks_summary_path.exists()):
            alert = NSAlert.alloc().init()
            alert.setMessageText_("No tracks summary was found.")
            alert.setInformativeText_(
                "Run Generate and Update Maps first to create the track summary, or continue without tracks."
            )
            alert.addButtonWithTitle_("Generate and Update Maps")
            if route_source == "automatic":
                alert.addButtonWithTitle_("Continue Without Tracks")
            alert.addButtonWithTitle_("Cancel")
            response = int(alert.runModal())
            if response == 1000:
                self.makePlots_(None)
                tracks_summary_path = self._tracks_summary_json_path()
                if tracks_summary_path is None or not tracks_summary_path.exists():
                    show_alert("No tracks were found.", "Generate and Update Maps first or continue without tracks.")
                    return
            elif response == 1001 and route_source == "automatic":
                tracks_summary_path = None
            else:
                return

        if control_file_path.exists():
            alert = NSAlert.alloc().init()
            alert.setMessageText_("Slide show control file already exists.")
            alert.setInformativeText_(f"Do you want to overwrite\n{control_file_path}?")
            alert.addButtonWithTitle_("Overwrite")
            alert.addButtonWithTitle_("Cancel")
            if int(alert.runModal()) != 1000:
                return

        self._prepare_geolocations_window(f"Create Slide Show Control File: {control_file_path.name}")
        self.appendGeoLocationsOutputLine_(f"Project directory: {project_dir}")
        self.appendGeoLocationsOutputLine_(f"Output file: {control_file_path}")
        if tracks_summary_path is not None:
            self.appendGeoLocationsOutputLine_(f"Tracks summary: {tracks_summary_path}")
        else:
            self.appendGeoLocationsOutputLine_("Tracks summary: none")
        self.set_status("Creating slide show control file...")
        self.set_progress(0.0, 1.0)

        cancel_event = threading.Event()
        self.geolocations_cancel_event = cancel_event
        self.geolocations_result_path = control_file_path
        self.geolocations_mode = "create"
        self.geolocations_temp_paths = []
        output_writer = GeoLocationsOutputWriter(self)
        media_map_options = self._media_map_options()
        sort_date_sections_by_tracks = self._use_track_order()
        geolocation_options = self._geolocation_options()

        def progress_callback(current, total, filename):
            label = f"Processing {current}/{total}: {filename}" if filename else "Preparing media list..."
            self.performSelectorOnMainThread_withObject_waitUntilDone_("setStatusFromWorker:", label, True)
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "setProgressFromWorker:",
                (float(current), float(max(total, 1))),
                True,
            )

        def run_task():
            try:
                run_geolocations_with_options(
                    project_dir,
                    photolist=control_file_path,
                    tracks=tracks_summary_path,
                    infer_gps_from_tracks=True,
                    sort_date_sections_by_tracks=sort_date_sections_by_tracks,
                    media_map_options=media_map_options,
                    progress_callback=progress_callback,
                    stdout=output_writer,
                    stderr=output_writer,
                    cancel_event=cancel_event,
                    **geolocation_options,
                )
            except GeoLocationsCancelled:
                self.performSelectorOnMainThread_withObject_waitUntilDone_("geoLocationsRunFinished:", "cancelled", True)
                return
            except Exception as exc:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "geoLocationsRunFinished:",
                    f"error: {exc}",
                    True,
                )
                return
            self.performSelectorOnMainThread_withObject_waitUntilDone_("geoLocationsRunFinished:", "success", True)

        self.geolocations_thread = threading.Thread(target=run_task, name="geolocations-create", daemon=True)
        self.geolocations_thread.start()

    @objc.IBAction
    def getPlaceNames_(self, _sender):
        if self.geolocations_thread is not None and self.geolocations_thread.is_alive():
            show_alert("A GetGeoLocations operation is already running.")
            return
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            show_alert("Please choose a project directory first.")
            return
        control_file_path = self._control_file_path()
        if control_file_path is None:
            show_alert("Please choose a project directory first.")
            return
        if control_file_path.exists() and not self._confirm_shared_asset_change("control_file", control_file_path.name, "control file"):
            return

        self._prepare_geolocations_window("Update Media Metadata: Place Names")
        self.appendGeoLocationsOutputLine_(f"Project directory: {project_dir}")
        self.appendGeoLocationsOutputLine_(
            "Using existing media sidecars only; missing or invalid metadata is skipped."
        )
        overwrite_places = False
        self.geolocations_places_overwrite = False
        self.appendGeoLocationsOutputLine_(
            "Reverse geocoding missing or GPS-invalidated place names from sidecar metadata."
        )
        self.set_status("Reverse geocoding place names...")
        self.set_progress(0.0, 1.0)

        cancel_event = threading.Event()
        self.geolocations_cancel_event = cancel_event
        self.geolocations_result_path = control_file_path
        self.geolocations_mode = "places"
        self.geolocations_temp_paths = []
        self.setPlaceNameSkipAvailable_(True)
        output_writer = GeoLocationsOutputWriter(self)

        def progress_callback(current, total, filename):
            label = f"Reverse geocoding {current}/{total}: {filename}" if filename else "Preparing media list..."
            self.performSelectorOnMainThread_withObject_waitUntilDone_("setStatusFromWorker:", label, True)
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "setProgressFromWorker:",
                (float(current), float(max(total, 1))),
                True,
            )

        def run_task():
            try:
                run_geolocations_with_options(
                    project_dir,
                    redo_reverse_geolocation=True,
                    overwrite_reverse_geolocation=overwrite_places,
                    infer_gps_from_tracks=False,
                    progress_callback=progress_callback,
                    stdout=output_writer,
                    stderr=output_writer,
                    cancel_event=cancel_event,
                    **self._geolocation_options(include_tracks=True),
                )
            except GeoLocationsCancelled:
                if self.geolocations_skip_place_names:
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "geoLocationsRunFinished:", "place_names_skipped", True
                    )
                    return
                self.performSelectorOnMainThread_withObject_waitUntilDone_("geoLocationsRunFinished:", "cancelled", True)
                return
            except Exception as exc:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "geoLocationsRunFinished:",
                    f"error: {exc}",
                    True,
                )
                return
            self.performSelectorOnMainThread_withObject_waitUntilDone_("geoLocationsRunFinished:", "success", True)

        self.geolocations_thread = threading.Thread(target=run_task, name="geolocations-places", daemon=True)
        self.geolocations_thread.start()

    def prepare_media_browser(self):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            show_alert("Please choose a project directory first.")
            return False
        media_files = list(discover_project_media(project_dir, MEDIA_EXTENSIONS))
        if not media_files:
            show_alert("No media files are available.", "Import photos or videos into the project directory first.")
            return False
        return self.open_media_browser_window()

    @objc.python_method
    def open_media_browser_window(self):
        rows, items = self.media_browser_table_rows()
        if not rows:
            show_alert("No media files are available.", "Import photos or videos into the project directory first.")
            return False
        if self.media_browser_window is None:
            window = MediaBrowserWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                NSMakeRect(180.0, 160.0, 1100.0, 430.0),
                NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable,
                NSBackingStoreBuffered,
                False,
            )
            window.controller = self
            window.setDelegate_(self.media_browser_window_delegate)
            window.setTitle_("Select Media Files")
            content = window.contentView()
            scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(16.0, 84.0, 1068.0, 314.0))
            scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            scroll.setHasVerticalScroller_(True)
            scroll.setHasHorizontalScroller_(True)
            table = NSTableView.alloc().initWithFrame_(scroll.bounds())
            table.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            table.setAllowsMultipleSelection_(True)
            table.setUsesAlternatingRowBackgroundColors_(True)
            table.setDoubleAction_("openSelectedMediaBrowserItem:")
            table.setTarget_(self)
            columns = [
                ("included", "Included", 70.0),
                ("type", "Type", 54.0),
                ("metadata", "Metadata", 90.0),
                ("freshness", "Freshness", 82.0),
                ("name", "File", 230.0),
                ("time", "Date/time", 145.0),
                ("gps", "GPS", 142.0),
                ("place", "Place", 220.0),
            ]
            for identifier, title, width in columns:
                column = NSTableColumn.alloc().initWithIdentifier_(nsstring(identifier))
                column.setWidth_(width)
                column.headerCell().setStringValue_(title)
                column.setSortDescriptorPrototype_(
                    NSSortDescriptor.sortDescriptorWithKey_ascending_(identifier, True)
                )
                table.addTableColumn_(column)
            data_source = GPSTrackShowGUIMediaBrowserDataSource.alloc().initWithController_(self)
            table.setDataSource_(data_source)
            table.setDelegate_(data_source)
            scroll.setDocumentView_(table)
            content.addSubview_(scroll)

            merge_button = self._make_button("Recheck Selected", "analyzeSelectedMediaUpdates:")
            view_button = self._make_button("View", "openSelectedMediaBrowserItem:")
            close_button = self._make_button("Close", "closeMediaBrowser:")
            merge_button.setFrame_(NSMakeRect(16.0, 24.0, 142.0, FIELD_HEIGHT))
            view_button.setFrame_(NSMakeRect(168.0, 24.0, 86.0, FIELD_HEIGHT))
            close_button.setFrame_(NSMakeRect(998.0, 24.0, 86.0, FIELD_HEIGHT))
            close_button.setAutoresizingMask_(1)
            content.addSubview_(merge_button)
            content.addSubview_(view_button)
            content.addSubview_(close_button)
            hint = self._make_label(
                "Select files only when you deliberately want to re-read their embedded metadata, then press Recheck Selected.",
                size=12.0,
            )
            hint.setFrame_(NSMakeRect(16.0, 60.0, 1068.0, 18.0))
            hint.setAutoresizingMask_(NSViewWidthSizable)
            content.addSubview_(hint)

            self.media_browser_window = window
            self.media_browser_table = table
            self.media_browser_data_source = data_source
            self.media_browser_merge_button = merge_button
            self.media_browser_hint_label = hint

        self.media_browser_rows = rows
        self.media_browser_items = items
        self.media_browser_data_source.setRows_columns_(
            rows,
            ["included", "type", "metadata", "freshness", "name", "time", "gps", "place"],
        )
        if self.media_browser_merge_button is not None:
            self.media_browser_merge_button.setHidden_(self.media_browser_mode != "recheck")
        self.media_browser_window.setTitle_(
            "Choose Media to Recheck" if self.media_browser_mode == "recheck" else "Project Media Files"
        )
        self.media_browser_table.reloadData()
        self.media_browser_table.deselectAll_(None)
        self.media_browser_window.makeKeyAndOrderFront_(None)
        NSApp().activateIgnoringOtherApps_(True)
        missing_count = sum(row.get("metadata") == "Missing" for row in rows)
        invalid_count = sum(row.get("metadata") == "Invalid" for row in rows)
        changed_count = sum(str(row.get("freshness", "")).lower() == "changed" for row in rows)
        unknown_count = sum(str(row.get("freshness", "")).lower() == "unknown" for row in rows)
        self.set_status(
            f"Media browser: {len(rows)} file(s), {missing_count} missing and "
            f"{invalid_count} invalid, {changed_count} changed, {unknown_count} freshness unknown."
        )
        return True

    def sortMediaBrowserByColumn_ascending_(self, column, ascending):
        self.media_browser_sort_column = str(column)
        self.media_browser_sort_ascending = bool(ascending)
        rows, items = self.media_browser_table_rows()
        self.media_browser_rows = rows
        self.media_browser_items = items
        if self.media_browser_data_source is not None:
            self.media_browser_data_source.setRows_columns_(
                rows,
                ["included", "type", "metadata", "freshness", "name", "time", "gps", "place"],
            )
        if self.media_browser_table is not None:
            self.media_browser_table.reloadData()

    def selected_media_browser_items(self):
        if self.media_browser_table is None:
            return []
        selected = self.media_browser_table.selectedRowIndexes()
        return [
            self.media_browser_items[index]
            for index in range(len(self.media_browser_items))
            if selected.containsIndex_(index)
        ]

    @objc.IBAction
    def openSelectedMediaBrowserItem_(self, _sender):
        if self.media_browser_table is None:
            return
        row = self.media_browser_table.clickedRow()
        if row < 0:
            row = self.media_browser_table.selectedRow()
        if row < 0 or row >= len(self.media_browser_items):
            return
        self.show_media_viewer_item(row, items=self.media_browser_items)

    @objc.IBAction
    def analyzeSelectedMediaUpdates_(self, _sender):
        self._analyze_selected_media_updates()

    def _analyze_selected_media_updates(self):
        """Append manually selected media to the retained update review."""
        if self.media_browser_mode != "recheck":
            return False
        items = self.selected_media_browser_items()
        if not items:
            self._close_media_browser()
            return False
        paths = [Path(item["path"]).resolve(strict=False) for item in items]
        actions = {
            Path(item["path"]).name: (
                "repair" if item.get("metadata") in {"Missing", "Invalid"} else "refresh"
            )
            for item in items
        }
        self.media_update_append_paths = list(paths)
        if self.media_browser_window is not None:
            self.media_browser_window.orderOut_(None)
        started = self._start_control_file_update_analysis(
            paths=paths,
            actions=actions,
            append=self.media_update_plan is not None,
        )
        if not started:
            self.media_update_append_paths = []
            self.media_browser_mode = "view"
            self._restore_media_update_preview()
            return False
        return True

    def _start_control_file_update_analysis(
        self,
        *,
        paths=None,
        actions=None,
        imported_paths=None,
        append=False,
        rebase_review=False,
        media_only_update=False,
    ):
        if getattr(self, "control_update_locked_path", None) is not None:
            return False
        if self.control_table_dirty and not self._save_control_table_before_external_update():
            return False
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            return False
        control_path = self._control_file_path()
        if control_path is not None and not control_path.exists():
            control_path = None
        tracks_path = self._tracks_summary_json_path()
        if tracks_path is not None and not tracks_path.exists():
            tracks_path = None
        media_only = self._uses_media_only_maps()
        if media_only:
            tracks_path = None
        sort_by_tracks = self._use_track_order()
        track_status = self.track_maps_status_cache
        summary_current = media_only
        if not media_only and track_status is not None:
            summary_current = bool(
                track_status.get("summary_exists")
                and not track_status.get("summary_out_of_date")
                and track_status.get("overview_exists")
                and not track_status.get("overview_out_of_date")
                and track_status.get("track_count") == track_status.get("track_total")
            )
        waiting = getattr(self, "pending_slideshow_after_map_generation", None)
        if waiting and (waiting.get("route_context_repair") or waiting.get("map_reference_repair")):
            gpx = self._current_single_gpx_path()
            if (gpx is not None and control_path is not None
                    and waiting.get("validated_sources") == (file_signature(gpx), file_signature(control_path))):
                # Startup just verified the referenced assets. Unused per-track
                # maps or a lagging status panel cannot block a row-only repair.
                summary_current = True
        automatic = paths is None
        previous_review = self.control_file_update_plan if append else None
        # A media import is not a request to convert or repair the authored map structure.
        update_track_maps = (not media_only_update and imported_paths is None
                             and getattr(previous_review, "update_track_maps", True))
        self.media_update_analysis_append = bool(append)
        if not append:
            self.media_update_append_paths = []
        self._prepare_geolocations_window("Analyze Control File Updates")
        self.set_status("Analyzing control file..." if automatic else "Rechecking selected media...")
        cancel_event = threading.Event()
        self.geolocations_cancel_event = cancel_event
        self.geolocations_mode = "media_update_analysis"
        self.geolocations_temp_paths = []
        self.media_update_pending_plan = None
        if not append:
            self.media_update_plan = None
            self.control_file_update_plan = None
        imported = [Path(path).resolve(strict=False) for path in (imported_paths or ())]
        selected_paths = [Path(path).resolve(strict=False) for path in (paths or ())]
        selected_actions = dict(actions or {})

        def progress_callback(current, total, filename):
            if current not in {0, total} and current % 10:
                return
            label = f"Analyzing {current}/{total}: {filename}" if filename else "Media analysis complete."
            self.performSelectorOnMainThread_withObject_waitUntilDone_("setStatusFromWorker:", label, True)
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "setProgressFromWorker:", (float(current), float(max(total, 1))), True,
            )

        def run_task():
            try:
                if automatic:
                    def discovery_progress(current, total, filename):
                        if current not in {0, total} and current % 25:
                            return
                        label = f"Scanning {current}/{total}: {filename}" if filename else "Scanning project media..."
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "setStatusFromWorker:", label, True,
                        )
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "setProgressFromWorker:", (float(current), float(max(total, 1))), True,
                        )

                    output_writer = GeoLocationsOutputWriter(self)
                    output_writer.write("\n=== Indexing media identity ===\n")
                    identity_report = index_media_file_identities(
                        project_dir,
                        legacy_source_project=self.media_identity_source_project,
                        progress_callback=discovery_progress,
                        detail_callback=lambda line: output_writer.write(f"{line}\n"),
                        cancel_event=cancel_event,
                    )
                    output_writer.write(
                        "Media identity: "
                        f"{identity_report.indexed} indexed, "
                        f"{identity_report.already_indexed} already indexed, "
                        f"{identity_report.deferred} deferred for metadata refresh.\n"
                    )
                    candidates = discover_media_update_candidates(
                        project_dir,
                        imported_paths=imported,
                        only_imported=bool(imported),
                        progress_callback=discovery_progress,
                        cancel_event=cancel_event,
                    )
                    inventory = None
                    memberships = []
                    if control_path is not None:
                        inventory, memberships = discover_control_media_membership(
                            project_dir,
                            control_path,
                            imported_paths=imported,
                        )
                    FilenameIndex(
                        [item.media_path for item in memberships] + [candidate.media_path for candidate in candidates],
                        name=lambda path: normalize_filename_for_match(path.name),
                    ).require_unique()
                    membership_by_name = {
                        normalize_filename_for_match(item.media_path.name): item
                        for item in memberships
                    }
                    candidate_by_name = {
                        normalize_filename_for_match(candidate.media_path.name): candidate
                        for candidate in candidates
                    }
                    if not imported:
                        for membership in memberships:
                            if membership.state != "included":
                                candidate_by_name.setdefault(
                                    normalize_filename_for_match(membership.media_path.name),
                                    None,
                                )
                    analysis_paths = [
                        (
                            candidate.media_path
                            if candidate is not None
                            else membership_by_name[name].media_path
                        )
                        for name, candidate in candidate_by_name.items()
                    ]
                    analysis_actions = {
                        candidate.media_path.name: candidate.action for candidate in candidates
                    }
                    for path in analysis_paths:
                        analysis_actions.setdefault(path.name, "use_sidecar")
                else:
                    analysis_paths = selected_paths
                    analysis_actions = selected_actions
                    inventory = None
                    membership_by_name = {}
                    if append and control_path is not None:
                        inventory, memberships = discover_control_media_membership(project_dir, control_path)
                        membership_by_name = {normalize_filename_for_match(item.media_path.name): item
                                              for item in memberships}
                output_writer = GeoLocationsOutputWriter(self)
                pending_plan = analyze_control_file_updates(
                    project_dir,
                    analysis_paths,
                    control_file=control_path,
                    tracks_summary_path=tracks_path,
                    actions=analysis_actions,
                    sort_date_sections_by_tracks=sort_by_tracks,
                    summary_current=summary_current,
                    media_only=media_only,
                    progress_callback=progress_callback,
                    detail_callback=lambda line: output_writer.write(f"{line}\n"),
                    cancel_event=cancel_event,
                    place_equivalence_m=self.parameters["locations.reuse_radius_m"],
                    media_memberships=membership_by_name,
                    media_inventory=inventory,
                    include_hidden_tracks=bool(self.parameters.get("slideshow.include_hidden_tracks", False)),
                    update_track_maps=update_track_maps,
                )
                if append and self.control_file_update_plan is not None:
                    existing = self.control_file_update_plan
                    if not rebase_review and existing.media.control_signature != pending_plan.media.control_signature:
                        raise RuntimeError("The control file changed; run Update Control File again.")
                    pending_plan.media.items = merge_media_update_review_items(
                        existing.media.items,
                        pending_plan.media.items,
                    )
                    if not rebase_review:
                        pending_plan.media.media_inventory = existing.media.media_inventory
                    pending_plan.media.warnings = list(
                        dict.fromkeys(existing.media.warnings + pending_plan.media.warnings)
                    )
                self.media_update_pending_plan = pending_plan
            except GeoLocationsCancelled:
                self.performSelectorOnMainThread_withObject_waitUntilDone_("geoLocationsRunFinished:", "cancelled", True)
                return
            except Exception as exc:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "geoLocationsRunFinished:", f"error: {exc}", True,
                )
                return
            self.performSelectorOnMainThread_withObject_waitUntilDone_("geoLocationsRunFinished:", "success", True)

        self.geolocations_thread = threading.Thread(target=run_task, name="control-file-update-analysis", daemon=True)
        self.geolocations_thread.start()
        return True

    def _show_no_control_file_updates(self):
        alert = NSAlert.alloc().init()
        track_plan = (
            self.control_file_update_plan.track_maps
            if self.control_file_update_plan is not None else None
        )
        if track_plan is not None and track_plan.warning:
            if "No slide show control file" in track_plan.warning:
                alert.setMessageText_("No control file is available yet.")
                alert.setInformativeText_(
                    "Use Create to build the initial slide-show list. Choose files manually only "
                    "when you want to prepare or re-read their metadata first."
                )
                alert.addButtonWithTitle_("Create Control File")
                alert.addButtonWithTitle_("Choose Files to Recheck...")
                alert.addButtonWithTitle_("Close")
                response = int(alert.runModal())
                if response == 1000:
                    self.createControlFile_(None)
                elif response == 1001:
                    self.chooseOtherMediaForUpdate_(None)
                return
            alert.setMessageText_("Maps must be generated or updated first.")
            alert.setInformativeText_(track_plan.warning)
            alert.addButtonWithTitle_("Generate and Update Maps")
            alert.addButtonWithTitle_("Choose Files to Recheck...")
            alert.addButtonWithTitle_("Close")
            response = int(alert.runModal())
            if response == 1000:
                self.updatePlots_(None)
            elif response == 1001:
                self.chooseOtherMediaForUpdate_(None)
            return
        alert.setMessageText_("Control file is up to date.")
        alert.setInformativeText_(
            "Track Map references and automatic media checks found no changes. "
            "Choose files manually only when you want to re-read otherwise unchanged metadata."
        )
        alert.addButtonWithTitle_("Choose Files to Recheck...")
        alert.addButtonWithTitle_("Close")
        if int(alert.runModal()) == 1000:
            self.chooseOtherMediaForUpdate_(None)

    @objc.IBAction
    def mergeSelectedMediaBrowserItems_(self, sender):
        """Compatibility selector retained for older nibless button state."""
        self.analyzeSelectedMediaUpdates_(sender)

    @objc.IBAction
    def closeMediaBrowser_(self, _sender):
        self._close_media_browser()

    def _close_media_browser(self):
        """Hide the browser and return to an interrupted update review."""
        if self.media_browser_window is not None:
            self.media_browser_window.orderOut_(None)
        if self.media_browser_mode == "recheck":
            self.media_browser_mode = "view"
            self._restore_media_update_preview()

    @staticmethod
    def _media_update_record_time(record):
        return local_datetime_text(record.photo_datetime) if record is not None else "-"

    @staticmethod
    def _media_update_record_gps(record):
        if record is None or record.latitude is None or record.longitude is None:
            return "-"
        return f"{float(record.latitude):.6f}, {float(record.longitude):.6f}"

    def _media_update_preview_rows(self):
        if self.media_update_plan is None:
            return []
        items = self._filtered_media_update_preview_items()
        self.media_update_preview_visible_items = items
        rows = []
        for item in items:
            if item.imported_at:
                added_text = item.imported_at
            elif item.membership_status == "new" and item.first_seen_at:
                added_text = item.first_seen_at
            elif item.folder_added_at:
                added_text = f"{item.folder_added_at} (estimated)"
            else:
                added_text = item.first_seen_at or "Unknown"
            if item.control_update_pending:
                action = item.control_conflict or "Metadata only; placement pending review"
            elif item.control_conflict and item.included_count > 1:
                action = "Conflict"
            elif item.included_count == 0 and item.add_to_control:
                action = "Add + repair" if item.action == "repair" else "Add"
            elif item.included_count == 0:
                action = "Leave excluded"
            elif item.reposition:
                action = "Refresh + move" if item.action == "refresh" else "Move"
            elif item.action == "repair":
                action = "Repair metadata"
            elif item.action == "refresh":
                action = "Refresh metadata"
            else:
                action = "Update row"
            place_action = "Update" if item.place_update_recommended else "Preserve"
            rows.append({
                "add_to_control": bool(item.add_to_control),
                "update_metadata": bool(item.update_metadata),
                "reposition": bool(item.reposition),
                "membership": item.membership_status.replace("_", " ").title(),
                "reason": item.membership_reason,
                "name": item.media_path.name,
                "media_type": "Video" if item.media_path.suffix.lower() in VIDEO_EXTENSIONS else "Image",
                "added": added_text,
                "old_time": self._media_update_record_time(item.old_record),
                "new_time": self._media_update_record_time(item.new_record),
                "old_gps": self._media_update_record_gps(item.old_record),
                "new_gps": self._media_update_record_gps(item.new_record),
                "old_place": str(item.old_record.place or "-") if item.old_record is not None else "-",
                "new_place": str(item.new_record.place or ("Lookup on apply" if item.place_update_recommended else "-")),
                "current": item.current_section,
                "proposed": item.proposed_section,
                "place_action": place_action,
                "action": action,
            })
        return rows

    def _filtered_media_update_preview_items(self):
        plan = self.media_update_plan
        if plan is None:
            return []
        key = self.media_update_preview_filter

        def visible(item):
            if key == "recommended":
                return bool(item.add_to_control or item.update_metadata or item.reposition)
            if key == "new":
                return item.membership_status == "new"
            if key == "unclassified":
                return item.membership_status == "unclassified"
            if key == "excluded":
                return item.membership_status == "excluded"
            if key == "included_updates":
                return item.included_count > 0 and bool(item.update_metadata or item.reposition)
            if key == "review":
                return item.membership_status != "excluded"
            return True

        items = [item for item in plan.items if visible(item)]
        column = self.media_update_preview_sort_column

        def sort_value(item):
            new_record = item.new_record
            values = {
                "add_to_control": bool(item.add_to_control),
                "update_metadata": bool(item.update_metadata),
                "reposition": bool(item.reposition),
                "membership": item.membership_status,
                "reason": item.membership_reason,
                "name": item.media_path.name.casefold(),
                "media_type": item.media_path.suffix.casefold(),
                "added": item.imported_at or item.first_seen_at or item.folder_added_at,
                "old_time": self._media_update_record_time(item.old_record),
                "new_time": self._media_update_record_time(item.new_record),
                "new_gps": self._media_update_record_gps(new_record),
                "new_place": str(new_record.place or ""),
                "proposed": item.proposed_section,
                "current": item.current_section,
                "action": item.action,
            }
            return (str(values.get(column, "")).casefold(), item.media_path.name.casefold())

        return sorted(
            items,
            key=sort_value,
            reverse=not self.media_update_preview_sort_ascending,
        )

    def _reload_media_update_preview(self):
        if self.media_update_preview_data_source is None or self.media_update_preview_table is None:
            return
        self._update_media_update_filter_labels()
        rows = self._media_update_preview_rows()
        columns = [
            "add_to_control", "update_metadata", "reposition", "membership", "reason",
            "name", "media_type", "added", "new_time", "new_gps", "new_place",
            "current", "proposed", "action",
        ]
        self.media_update_preview_data_source.setRows_columns_(rows, columns)
        self.media_update_preview_table.reloadData()

    def _update_media_update_filter_labels(self):
        popup = self.media_update_preview_filter_popup
        plan = self.media_update_plan
        if popup is None or plan is None:
            return
        counts = {
            "review": sum(item.membership_status != "excluded" for item in plan.items),
            "recommended": sum(
                bool(item.add_to_control or item.update_metadata or item.reposition)
                for item in plan.items
            ),
            "new": sum(item.membership_status == "new" for item in plan.items),
            "unclassified": sum(
                item.membership_status == "unclassified" for item in plan.items
            ),
            "excluded": sum(item.membership_status == "excluded" for item in plan.items),
            "included_updates": sum(
                item.included_count > 0 and bool(item.update_metadata or item.reposition)
                for item in plan.items
            ),
            "all": len(plan.items),
        }
        titles = {
            "review": "Review",
            "recommended": "Recommended",
            "new": "New",
            "unclassified": "Unclassified",
            "excluded": "Excluded",
            "included_updates": "Included Updates",
            "all": "All",
        }
        selected_item = None
        for index in range(int(popup.numberOfItems())):
            item = popup.itemAtIndex_(index)
            key = str(item.representedObject() or "")
            if key in titles:
                item.setTitle_(f"{titles[key]} ({counts[key]})")
            if key == self.media_update_preview_filter:
                selected_item = item
        if selected_item is not None:
            popup.selectItem_(selected_item)
        if self.media_update_preview_hint is not None:
            excluded = counts["excluded"]
            if excluded:
                self.media_update_preview_hint.setStringValue_(
                    f"{excluded} previously excluded media file(s) are hidden from Review. "
                    "Choose Excluded to inspect or restore them."
                )
            else:
                self.media_update_preview_hint.setStringValue_(
                    "Track Map references are applied together. Add, Metadata, and Move are independent."
                )

    def sortMediaUpdatePreviewByColumn_ascending_(self, column, ascending):
        self.media_update_preview_sort_column = str(column)
        self.media_update_preview_sort_ascending = bool(ascending)
        self._reload_media_update_preview()

    @objc.IBAction
    def mediaUpdateFilterChanged_(self, sender):
        represented = sender.selectedItem().representedObject()
        self.media_update_preview_filter = str(represented or "review")
        self._reload_media_update_preview()

    def _set_visible_media_update_selection(self, mode):
        for item in self.media_update_preview_visible_items:
            if mode == "recommended":
                item.add_to_control = item.membership_status in {"new", "recommended"}
                item.update_metadata = bool(item.sidecar_write_required)
            else:
                selected = mode == "all"
                if item.included_count == 0:
                    item.add_to_control = selected
                if item.sidecar_write_required:
                    item.update_metadata = selected
                if item.reposition:
                    item.reposition = selected
            item.apply_update = bool(
                item.add_to_control or item.update_metadata or item.reposition
            )
        self._reload_media_update_preview()

    @objc.IBAction
    def selectRecommendedMediaUpdates_(self, _sender):
        self._set_visible_media_update_selection("recommended")

    @objc.IBAction
    def selectAllVisibleMediaUpdates_(self, _sender):
        self._set_visible_media_update_selection("all")

    @objc.IBAction
    def selectNoVisibleMediaUpdates_(self, _sender):
        self._set_visible_media_update_selection("none")

    def _track_map_update_review_text(self):
        if self.control_file_update_plan is None:
            return "Track Map references were not analyzed."
        plan = self.control_file_update_plan.track_maps
        simplification = getattr(self.control_file_update_plan, "simplification", None)
        if simplification:
            return "\n".join(("Simplify older track rows without changing the order of your media.",
                              "", *simplification.changes, "", *simplification.kept))
        if plan.warning:
            lines = [f"Track Maps: {plan.warning}"]
        elif not getattr(self.control_file_update_plan, "update_track_maps", True):
            lines = ["Media changes only; existing Track Map references will be kept."]
        elif not plan.change_count:
            lines = ["Track Map references are current."]
        else:
            lines = ["Track Map reference changes (applied together for consistency):"]
        for name in plan.missing_overview + plan.missing_tracks:
            lines.append(f"Add: {name}")
        for old, new, _entry_type in plan.special_updates:
            lines.append(f"Replace: {old} -> {new}")
        for name in plan.reordered_tracks:
            lines.append(f"Move to canonical stage position: {name}")
        lines.extend(getattr(plan, "stage_updates", []))
        lines.extend(getattr(plan, "notes", []))
        for name in plan.obsolete_overview + plan.obsolete_tracks:
            lines.append(f"Remove: {name}")
        media_plan = self.media_update_plan
        if media_plan is not None:
            lines.extend(f"Warning: {warning}" for warning in media_plan.warnings)
        dates = getattr(self.control_file_update_plan, "redundant_date_rows", ())
        if dates:
            lines.append(f"{len(dates)} redundant date rows can be removed separately without preparing maps.")
            lines.extend(f"Row {index + 1}: {line}" for index, line in dates)
        return "\n".join(lines)

    def _restore_review_after_map_failure(self):
        if getattr(self, "media_review_map_preparation", None) is not None:
            self.media_review_map_preparation = None
            self.pending_slideshow_after_map_generation = None
            self._restore_media_update_preview()

    def _start_review_map_preparation(self, *, apply_after=False, start_maps=True):
        if self.control_file_update_plan is None or self.media_update_plan is None:
            return
        if getattr(self, "media_review_map_preparation", None) is not None:
            return
        thread = getattr(self, "geolocations_thread", None)
        if thread is not None and thread.is_alive():
            show_alert("Adventure processing is already running.", "Wait for the current operation before preparing maps.")
            return
        table = self.media_update_preview_table
        selected = table.selectedRowIndexes() if table is not None else None
        self.media_review_map_preparation = {
            "phase": "maps",
            "project": self.media_update_plan.project_dir,
            "control": self.media_update_plan.control_file,
            "apply_after": bool(apply_after),
            "place": bool(self.media_update_preview_place_checkbox is not None
                          and self.media_update_preview_place_checkbox.state() == NSControlStateValueOn),
            "selected": [item.media_path for index, item in enumerate(self.media_update_preview_visible_items)
                         if selected is not None and selected.containsIndex_(index)],
            "scroll": table.visibleRect().origin if table is not None else None,
        }
        if self.media_update_preview_window is not None:
            self.media_update_preview_window.orderOut_(None)
        if start_maps:
            self.startAutomaticMapGeneration_([])

    @objc.IBAction
    def prepareMediaReviewMaps_(self, _sender):
        self._start_review_map_preparation()

    @objc.IBAction
    def refreshMediaReviewAfterMaps_(self, _sender):
        review = getattr(self, "media_review_map_preparation", None)
        if review is None or review.get("phase") != "waiting_status":
            return
        if (review["project"] != self.current_project_dir
                or review["control"] != self._control_file_path()):
            self.media_review_map_preparation = None
            self.pending_slideshow_after_map_generation = None
            return
        review["phase"] = "reanalyzing"
        paths = [item.media_path for item in self.media_update_plan.items]
        if not self._start_control_file_update_analysis(
            paths=paths, actions={path.name: "use_sidecar" for path in paths}, append=True
        ):
            self._restore_review_after_map_failure()

    def _finish_review_map_preparation(self):
        review = self.media_review_map_preparation
        self.media_review_map_preparation = None
        if review["apply_after"] and not self.control_file_update_plan.track_maps.warning:
            self._start_control_file_update_commit(update_places=review["place"])
            return
        if (not self.media_update_plan.items and not self.control_file_update_plan.track_maps.change_count
                and not self.control_file_update_plan.track_maps.warning):
            self.set_status("Maps are ready; the control file is unchanged.")
            if self.pending_slideshow_after_map_generation:
                self.performSelector_withObject_afterDelay_("resumeSlideShowAfterMaps:", None, 0.0)
            return
        self.show_media_update_preview()
        self.media_update_preview_place_checkbox.setState_(
            NSControlStateValueOn if review["place"] else NSControlStateValueOff)
        selected = set(review["selected"])
        table = self.media_update_preview_table
        table.deselectAll_(None)
        for index, item in enumerate(self.media_update_preview_visible_items):
            if item.media_path in selected:
                table.selectRowIndexes_byExtendingSelection_(NSIndexSet.indexSetWithIndex_(index), True)
        if review["scroll"] is not None:
            table.scrollPoint_(review["scroll"])

    def show_media_update_preview(self, *, select_paths=None):
        plan = self.media_update_plan
        map_count = (
            self.control_file_update_plan.track_maps.change_count
            if self.control_file_update_plan is not None else 0
        )
        map_warning = bool(self.control_file_update_plan and self.control_file_update_plan.track_maps.warning)
        redundant_dates = getattr(self.control_file_update_plan, "redundant_date_rows", ())
        if plan is None or (not plan.items and not map_count and not map_warning and not redundant_dates):
            show_alert("No control-file updates were produced.")
            return False
        if self.media_update_preview_window is None:
            window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
                NSMakeRect(100.0, 60.0, 1320.0, 680.0),
                NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable,
                NSBackingStoreBuffered,
                False,
            )
            window.setTitle_("Review Control File Updates")
            window.setContentMinSize_(NSMakeSize(980.0, 500.0))
            content = window.contentView()
            map_scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(16.0, 580.0, 1288.0, 76.0))
            map_scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewMinYMargin)
            map_scroll.setHasVerticalScroller_(True)
            map_scroll.setBorderType_(1)
            map_text = NSTextView.alloc().initWithFrame_(map_scroll.bounds())
            map_text.setEditable_(False)
            map_text.setSelectable_(True)
            map_text.setFont_(NSFont.systemFontOfSize_(11.0))
            map_scroll.setDocumentView_(map_text)
            content.addSubview_(map_scroll)
            scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(16.0, 126.0, 1288.0, 444.0))
            scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            scroll.setHasVerticalScroller_(True)
            scroll.setHasHorizontalScroller_(True)
            table = NSTableView.alloc().initWithFrame_(scroll.bounds())
            table.setAllowsMultipleSelection_(True)
            table.setUsesAlternatingRowBackgroundColors_(True)
            table.setTarget_(self)
            table.setDoubleAction_("viewSelectedMediaUpdate:")
            columns = [
                ("add_to_control", "Add", 48.0),
                ("update_metadata", "Metadata", 66.0),
                ("reposition", "Move", 48.0),
                ("membership", "Status", 88.0),
                ("reason", "Reason", 210.0),
                ("name", "File", 190.0),
                ("media_type", "Type", 58.0),
                ("added", "Added to project", 145.0),
                ("new_time", "Exposure date", 130.0),
                ("new_gps", "New GPS", 145.0),
                ("new_place", "New place", 150.0),
                ("current", "Current section", 150.0),
                ("proposed", "Proposed section", 150.0),
                ("action", "Control action", 90.0),
            ]
            for identifier, title, width in columns:
                column = NSTableColumn.alloc().initWithIdentifier_(nsstring(identifier))
                column.setWidth_(width)
                column.headerCell().setStringValue_(title)
                column.setSortDescriptorPrototype_(
                    NSSortDescriptor.sortDescriptorWithKey_ascending_(identifier, True)
                )
                if identifier in {"add_to_control", "update_metadata", "reposition"}:
                    checkbox_cell = NSButtonCell.alloc().init()
                    checkbox_cell.setButtonType_(NSButtonTypeSwitch)
                    checkbox_cell.setTitle_("")
                    column.setDataCell_(checkbox_cell)
                table.addTableColumn_(column)
            data_source = GPSTrackShowGUIMediaUpdatePreviewDataSource.alloc().initWithController_(self)
            table.setDataSource_(data_source)
            table.setDelegate_(data_source)
            scroll.setDocumentView_(table)
            content.addSubview_(scroll)
            place_checkbox = NSButton.alloc().initWithFrame_(NSMakeRect(16.0, 88.0, 330.0, FIELD_HEIGHT))
            place_checkbox.setButtonType_(NSButtonTypeSwitch)
            place_checkbox.setTitle_("Add/update place names when required")
            content.addSubview_(place_checkbox)
            filter_popup = NSPopUpButton.alloc().initWithFrame_pullsDown_(
                NSMakeRect(16.0, 54.0, 180.0, FIELD_HEIGHT),
                False,
            )
            for title, key in (
                ("Review", "review"),
                ("Recommended", "recommended"),
                ("New", "new"),
                ("Unclassified", "unclassified"),
                ("Excluded", "excluded"),
                ("Included Updates", "included_updates"),
                ("All", "all"),
            ):
                filter_popup.addItemWithTitle_(title)
                filter_popup.lastItem().setRepresentedObject_(key)
            filter_popup.setTarget_(self)
            filter_popup.setAction_("mediaUpdateFilterChanged:")
            content.addSubview_(filter_popup)
            recommended_button = self._make_button(
                "Select Recommended", "selectRecommendedMediaUpdates:"
            )
            all_button = self._make_button(
                "Select All Visible", "selectAllVisibleMediaUpdates:"
            )
            none_button = self._make_button(
                "Select None Visible", "selectNoVisibleMediaUpdates:"
            )
            recommended_button.setFrame_(NSMakeRect(206.0, 54.0, 142.0, FIELD_HEIGHT))
            all_button.setFrame_(NSMakeRect(358.0, 54.0, 132.0, FIELD_HEIGHT))
            none_button.setFrame_(NSMakeRect(500.0, 54.0, 136.0, FIELD_HEIGHT))
            content.addSubview_(recommended_button)
            content.addSubview_(all_button)
            content.addSubview_(none_button)
            choose_button = self._make_button("Choose Other Media...", "chooseOtherMediaForUpdate:")
            view_button = self._make_button("View", "viewSelectedMediaUpdate:")
            apply_button = self._make_button("Apply Updates", "applyMediaUpdatePlan:")
            cancel_button = self._make_button("Cancel", "cancelMediaUpdatePreview:")
            choose_button.setFrame_(NSMakeRect(16.0, 20.0, 164.0, FIELD_HEIGHT))
            view_button.setFrame_(NSMakeRect(190.0, 20.0, 82.0, FIELD_HEIGHT))
            apply_button.setFrame_(NSMakeRect(1062.0, 20.0, 118.0, FIELD_HEIGHT))
            cancel_button.setFrame_(NSMakeRect(1190.0, 20.0, 114.0, FIELD_HEIGHT))
            apply_button.setAutoresizingMask_(NSViewMinXMargin | NSViewMaxYMargin)
            cancel_button.setAutoresizingMask_(NSViewMinXMargin | NSViewMaxYMargin)
            content.addSubview_(choose_button)
            content.addSubview_(view_button)
            prepare_button = self._make_button("Prepare Maps and Continue", "prepareMediaReviewMaps:")
            prepare_button.setFrame_(NSMakeRect(282.0, 20.0, 220.0, FIELD_HEIGHT))
            content.addSubview_(prepare_button)
            self.media_update_preview_prepare_button = prepare_button
            media_button = self._make_button("Review Media Only", "reviewMediaOnly:")
            media_button.setFrame_(NSMakeRect(510.0, 20.0, 160.0, FIELD_HEIGHT))
            content.addSubview_(media_button)
            self.media_update_preview_media_only_button = media_button
            date_button = self._make_button("Remove Redundant Date Rows…", "removeRedundantControlDates:")
            date_button.setFrame_(NSMakeRect(680.0, 20.0, 230.0, FIELD_HEIGHT))
            content.addSubview_(date_button)
            self.media_update_preview_date_button = date_button
            content.addSubview_(apply_button)
            content.addSubview_(cancel_button)
            hint = self._make_label(
                "Track Map references are applied together. Add, Metadata, and Move are independent; unchecked absent files are remembered as excluded.",
                size=11.0,
            )
            hint.setFrame_(NSMakeRect(360.0, 90.0, 930.0, 18.0))
            hint.setAutoresizingMask_(NSViewWidthSizable)
            content.addSubview_(hint)
            self.media_update_preview_window = window
            self.media_update_preview_table = table
            self.media_update_preview_data_source = data_source
            self.media_update_preview_place_checkbox = place_checkbox
            self.media_update_preview_apply_button = apply_button
            self.media_update_preview_track_text = map_text
            self.media_update_preview_filter_popup = filter_popup
            self.media_update_preview_hint = hint
            self.media_update_preview_map_scroll = map_scroll
            self.media_update_preview_media_controls = (scroll, place_checkbox, filter_popup,
                recommended_button, all_button, none_button, choose_button, view_button, hint)
        self._reload_media_update_preview()
        if hasattr(self, "media_update_preview_map_scroll"):
            simple = bool(getattr(self.control_file_update_plan, "simplification", None))
            for view in self.media_update_preview_media_controls:
                view.setHidden_(simple)
            bounds = self.media_update_preview_window.contentView().bounds()
            y = 55.0 if simple else bounds.size.height - 100.
            self.media_update_preview_map_scroll.setAutoresizingMask_(
                NSViewWidthSizable | (NSViewHeightSizable if simple else NSViewMinYMargin))
            self.media_update_preview_map_scroll.setFrame_(NSMakeRect(
                16., y, bounds.size.width - 32., bounds.size.height - y - 24.))
        if self.media_update_preview_date_button is not None:
            self.media_update_preview_date_button.setHidden_(not redundant_dates)
        self.media_update_preview_prepare_button.setHidden_(not map_warning)
        self.media_update_preview_media_only_button.setHidden_(not map_warning or not plan.items)
        self.media_update_preview_place_checkbox.setState_(
            NSControlStateValueOn
            if (
                bool(self.parameters.get("locations.add_place_names", True))
                and any(
                    (item.add_to_control or item.update_metadata)
                    and item.place_update_recommended
                    for item in plan.items
                )
            )
            else NSControlStateValueOff
        )
        self.media_update_preview_place_checkbox.setEnabled_(bool(plan.items))
        if self.media_update_preview_track_text is not None:
            self.media_update_preview_track_text.setString_(self._track_map_update_review_text())
        self.media_update_preview_table.reloadData()
        selected_paths = {
            str(Path(path).resolve(strict=False)) for path in (select_paths or ())
        }
        if selected_paths:
            selected_row = next(
                (
                    index
                    for index, item in enumerate(self.media_update_preview_visible_items)
                    if str(item.media_path.resolve(strict=False)) in selected_paths
                ),
                None,
            )
            if selected_row is not None:
                self.media_update_preview_table.selectRowIndexes_byExtendingSelection_(
                    NSIndexSet.indexSetWithIndex_(selected_row),
                    False,
                )
                self.media_update_preview_table.scrollRowToVisible_(selected_row)
        self.media_update_preview_window.makeKeyAndOrderFront_(None)
        if getattr(self.control_file_update_plan, "simplification", None):
            self.media_update_preview_window.orderFrontRegardless()
        NSApp().activateIgnoringOtherApps_(True)
        return True

    def _restore_media_update_preview(self):
        """Return to the retained update review without rebuilding its state."""
        if (
            self.media_update_preview_window is None
            or self.media_update_plan is None
            or self.control_file_update_plan is None
        ):
            return False
        self.media_update_preview_window.makeKeyAndOrderFront_(None)
        NSApp().activateIgnoringOtherApps_(True)
        return True

    @objc.IBAction
    def chooseOtherMediaForUpdate_(self, _sender):
        if self.media_update_preview_window is not None:
            self.media_update_preview_window.orderOut_(None)
        self.media_browser_mode = "recheck"
        if not self.prepare_media_browser():
            self.media_browser_mode = "view"
            self._restore_media_update_preview()

    @objc.IBAction
    def viewSelectedMediaUpdate_(self, _sender):
        if self.media_update_plan is None or self.media_update_preview_table is None:
            return
        row = self.media_update_preview_table.clickedRow()
        if row < 0:
            row = self.media_update_preview_table.selectedRow()
        if row < 0 or row >= len(self.media_update_preview_visible_items):
            return
        item = self.media_update_preview_visible_items[row]
        record = item.new_record
        viewer_item = {
            "path": item.media_path,
            "kind": "video" if item.media_path.suffix.lower() in VIDEO_EXTENSIONS else "image",
            "image": None,
            "name": item.media_path.name,
            "time": self._media_update_record_time(record),
            "gps": self._media_update_record_gps(record),
            "place": str(record.place or ""),
        }
        self.show_media_viewer_item(0, items=[viewer_item])

    @objc.IBAction
    def cancelMediaUpdatePreview_(self, _sender):
        if self.media_update_preview_window is not None:
            self.media_update_preview_window.orderOut_(None)
        self.media_update_plan = None
        self.control_file_update_plan = None
        self.media_review_map_preparation = None
        self.pending_slideshow_after_map_generation = None

    @objc.IBAction
    def removeRedundantControlDates_(self, _sender):
        plan = self.control_file_update_plan
        dates = getattr(plan, "redundant_date_rows", ())
        if not dates or self.geolocations_running:
            return
        if not confirm_alert("Remove redundant date rows?",
                             f"Remove the {len(dates)} date rows listed in the preview. Media, maps and other "
                             "review choices will not be applied by this action.",
                             "Remove Date Rows", "Cancel"):
            return
        self.media_update_preview_window.orderOut_(None)
        self._start_control_file_update_commit(update_places=False, cleanup_dates_only=True)

    @objc.IBAction
    def applyMediaUpdatePlan_(self, _sender):
        if self.media_update_plan is None or self.control_file_update_plan is None:
            return
        if self.control_file_update_plan.track_maps.warning:
            if confirm_alert(
                "Prepare maps before applying updates?",
                "Your media choices will be kept while missing or outdated maps are prepared. "
                "The updates will then be applied without replacing your authored control-file order.",
                "Prepare Maps and Apply Updates", "Not Now",
            ):
                self._start_review_map_preparation(apply_after=True)
            return
        map_count = self.control_file_update_plan.track_maps.change_count
        has_inventory = self.media_update_plan.media_inventory is not None
        if not map_count and not any(item.apply_update for item in self.media_update_plan.items) and not has_inventory:
            show_alert(
                "No updates selected.",
                "Select Add, Metadata, or Move for at least one media file before applying.",
            )
            return
        if self.media_update_preview_window is not None:
            self.media_update_preview_window.orderOut_(None)
        self._start_control_file_update_commit(
            update_places=(
                self.media_update_preview_place_checkbox is not None
                and self.media_update_preview_place_checkbox.state()
                == NSControlStateValueOn
            )
        )

    def _start_control_file_update_commit(self, *, update_places, cleanup_dates_only=False):
        """Commit the analyzed plan, with or without a preceding review window."""
        if self.media_update_plan is None or self.control_file_update_plan is None:
            return
        if getattr(self, "control_update_locked_path", None) is not None:
            return
        if getattr(self, "geolocations_running", False):
            self.set_status("Wait for the current Adventure Processing operation to finish.")
            self._restore_media_update_preview()
            return
        path = self.media_update_plan.control_file
        simplification = getattr(self.control_file_update_plan, "simplification", None)
        if simplification and path != self.control_table_path:
            self.media_update_plan = self.control_file_update_plan = None
            return
        if simplification and slideshow_process_is_running(getattr(self, "slideshow_process", None)):
            self.set_status("Stop the slideshow before simplifying its control file.")
            self._restore_media_update_preview()
            return
        if simplification and self._control_simplification_gpx_dirty():
            show_alert("Track edits are not saved.", "Save the GPX before applying the control-file cleanup.")
            self._restore_media_update_preview()
            return
        if path is not None:
            path = path.resolve(strict=False)
            if path == self.control_table_path and self.control_table_window is not None:
                if not self.control_table_window.makeFirstResponder_(None):
                    self._restore_media_update_preview()
                    return
                if self.control_table_dirty:
                    if simplification:
                        show_alert("Control file has unsaved edits.", "Save or revert them before reviewing simplification.")
                        self._restore_media_update_preview()
                        return
                    self._save_editor_before_applying_update(path)
                    return
            signature = control_file_signature(path)
            if (signature is None or signature[1:] != self.media_update_plan.control_signature):
                if simplification:
                    show_alert("The control file changed.", "Reopen the editor to review the current version.")
                    self.media_update_plan = self.control_file_update_plan = None
                    return
                self._reanalyze_control_update()
                return
        self.control_update_locked_path = path
        self.committed_control_rows = None
        self._prepare_geolocations_window("Apply Control File Updates")
        self.set_status("Applying control-file updates...")
        self.set_progress(0, 1)
        cancel_event = threading.Event()
        self.geolocations_cancel_event = cancel_event
        self.geolocations_mode = "media_update_commit"
        self.geolocations_temp_paths = []
        update_places = bool(update_places)
        geolocation_options = self._geolocation_options()
        media_map_options = None if cleanup_dates_only or simplification else self._media_map_options()
        # Detach editable choices and records, but share the read-only track summary.
        original = self.control_file_update_plan
        plan = replace(original, media=replace(original.media, items=[
            replace(item, new_record=copy(item.new_record)) for item in original.media.items
        ]))

        def progress_callback(current, total, filename):
            label = f"Updating {current}/{total}: {filename}" if filename else "Committing control-file update..."
            self.performSelectorOnMainThread_withObject_waitUntilDone_("setStatusFromWorker:", label, False)
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "setProgressFromWorker:", (float(current), float(max(total, 1))), False,
            )

        def detail_callback(message):
            self.performSelectorOnMainThread_withObject_waitUntilDone_("setStatusFromWorker:", message, False)
            self.performSelectorOnMainThread_withObject_waitUntilDone_("appendGeoLocationsOutputLine:", message, False)

        def run_task():
            try:
                date_options = {"cleanup_dates_only": True} if cleanup_dates_only else {}
                self.control_file_update_result = commit_control_file_update_plan(
                    plan,
                    update_place_names=update_places,
                    place_distance_m=geolocation_options["distance"],
                    geocode_timeout_seconds=geolocation_options["geocode_timeout_seconds"],
                    geocode_pacing_min_seconds=geolocation_options["geocode_pacing_min_seconds"],
                    geocode_pacing_max_seconds=geolocation_options["geocode_pacing_max_seconds"],
                    media_map_options=media_map_options,
                    progress_callback=progress_callback,
                    detail_callback=detail_callback,
                    cancel_event=cancel_event,
                    **date_options,
                )
            except ControlFileUpdateConflict:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "geoLocationsRunFinished:", "control_update_conflict", False)
                return
            except GeoLocationsCancelled:
                self.performSelectorOnMainThread_withObject_waitUntilDone_("geoLocationsRunFinished:", "cancelled", True)
                return
            except Exception as exc:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "geoLocationsRunFinished:", f"error: {exc}", True,
                )
                return
            if path is not None:
                try:
                    signature = control_file_signature(path)
                    committed_text = path.read_bytes().decode("utf-8")
                    rows = [parse_slideshow_control_line(line) for line in committed_text.splitlines() if line.strip()]
                    if signature == control_file_signature(path) and (
                            not simplification or committed_text == simplification.replacement_text):
                        self.committed_control_rows = (path, signature, rows)
                except (OSError, UnicodeError) as exc:
                    detail_callback(f"Updates were saved, but the editor could not reload them: {exc}")
            self.performSelectorOnMainThread_withObject_waitUntilDone_("geoLocationsRunFinished:", "success", False)

        self.geolocations_thread = threading.Thread(target=run_task, name="control-file-update-commit", daemon=True)
        self.geolocations_thread.start()

    @objc.python_method
    def _save_editor_before_applying_update(self, path):
        if not self._confirm_save_for_control_update() or not self._validate_control_table_directive_rows():
            self._restore_media_update_preview()
            return
        signature = self.control_table_file_signature
        text = self._control_table_text()
        included = tuple(str(row.get("name", "")) for row in self.control_table_rows
                         if str(row.get("type", "")).upper() in {"IMG", "VID"})
        project = self.current_project_dir
        self.control_update_locked_path = path
        self._prepare_geolocations_window("Save Control File Edits")
        self.geolocations_temp_paths = []
        self.set_progress(0, 1)
        cancel = threading.Event()
        self.geolocations_cancel_event = cancel
        self.geolocations_mode = "media_update_save"

        def save():
            status = "success"
            try:
                inventory = load_control_media_inventory(path)
                payload = build_control_media_inventory_payload(
                    inventory, discover_project_media(project, MEDIA_EXTENSIONS), included, control_text=text)
                if cancel.is_set():
                    raise GeoLocationsCancelled("Saving was cancelled.")
                if control_file_signature(path) != signature:
                    raise ControlFileUpdateConflict("The saved control file has changed. Your editor changes are still open.")
                write_text_atomic(path, text)
                try:
                    write_control_media_inventory(payload, control_media_inventory_path(path))
                    control_table_recovery_path(path).unlink(missing_ok=True)
                except OSError as exc:
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "appendGeoLocationsOutputLine:", f"Editor changes saved; inventory or recovery cleanup deferred: {exc}", False)
            except GeoLocationsCancelled as exc:
                status = f"Save cancelled: {exc}"
            except Exception as exc:
                status = f"Could not save editor changes: {exc}"
            self.performSelectorOnMainThread_withObject_waitUntilDone_("geoLocationsRunFinished:", status, False)

        self.geolocations_thread = threading.Thread(target=save, name="save-control-edits-before-update", daemon=True)
        self.geolocations_thread.start()

    @objc.python_method
    def _reanalyze_control_update(self, *, media_only_update=False):
        paths = [item.media_path for item in self.media_update_plan.items]
        self.media_update_append_paths = [
            item.media_path for index, item in enumerate(self.media_update_preview_visible_items)
            if self.media_update_preview_table is not None
            and self.media_update_preview_table.selectedRowIndexes().containsIndex_(index)
        ]
        if not self._start_control_file_update_analysis(
            paths=paths, actions={path.name: "use_sidecar" for path in paths}, append=True,
            rebase_review=True, media_only_update=media_only_update,
        ):
            self._restore_media_update_preview()

    @objc.IBAction
    def reviewMediaOnly_(self, _sender):
        if self.media_update_plan is None or self.geolocations_running:
            return
        self.pending_slideshow_after_map_generation = None
        self.media_update_preview_window.orderOut_(None)
        self._reanalyze_control_update(media_only_update=True)

    @objc.IBAction
    def updateControlFile_(self, _sender):
        control_path = self._control_file_path()
        if control_path is not None and not self._confirm_shared_asset_change(
            "control_file", control_path.name, "control file"
        ):
            return
        self._start_control_file_update_analysis()

    @objc.IBAction
    def editControlFile_(self, _sender):
        control_file_path = self._control_file_path()
        if control_file_path is None:
            show_alert("Please choose a project directory first.")
            return
        if not control_file_path.exists():
            show_alert("Slide show control file does not exist.", str(control_file_path))
            return
        if not self._confirm_shared_asset_change("control_file", control_file_path.name, "control file"):
            return
        if self.load_slideshow_control_file(control_file_path):
            self.set_status(f"Loaded slide show control file {control_file_path}")

    def show_control_file_media_selection(self, media_paths, anchor_path=None):
        """Select matching media rows and reveal the medium used to open the menu."""
        if self.control_table_window is None or self.control_table_path is None:
            return False
        targets = {
            Path(path).expanduser().resolve(strict=False)
            for path in media_paths
        }
        anchor = (
            Path(anchor_path).expanduser().resolve(strict=False)
            if anchor_path is not None
            else None
        )
        indexes = []
        anchor_index = None
        resolved_rows = {}
        for index, row in enumerate(self.control_table_rows):
            if str(row.get("type", "")).upper() not in {"IMG", "VID"}:
                continue
            path = self.resolve_control_row_path(row)
            if path is None:
                continue
            resolved_rows[index] = path.resolve(strict=False)
        from adventure_map_workspace import match_indexed_media_selection

        wanted = targets | ({anchor} if anchor is not None else set())
        matches = match_indexed_media_selection(wanted, resolved_rows.values())
        targets = {matches[path] for path in targets}
        anchor = matches.get(anchor)
        for index, resolved in resolved_rows.items():
            if resolved in targets:
                indexes.append(index)
            if anchor_index is None and anchor is not None and resolved == anchor:
                anchor_index = index
        if indexes:
            self.control_table_visible_tracks_only = False
            visibility_popup = getattr(self, "control_track_visibility_popup", None)
            if visibility_popup is not None:
                visibility_popup.selectItemAtIndex_(0)
            self.control_table_filter_key = "all"
            self._sync_control_table_filter_popup()
            self._reload_control_table()
            self._select_control_table_indexes(indexes)
            self._scroll_control_table_model_row_to_visible(
                anchor_index if anchor_index is not None else indexes[0]
            )
        self.control_table_window.makeKeyAndOrderFront_(None)
        self.control_table_window.orderFrontRegardless()
        if not indexes:
            self.set_status("The selected media are not present in the control file.")
        return bool(indexes)

    @objc.IBAction
    def startSelectedSlideShow_(self, _sender):
        self._start_slide_show(continue_previous=False)

    @objc.IBAction
    def continueSelectedSlideShow_(self, _sender):
        if slideshow_process_is_running(getattr(self, "slideshow_process", None)):
            self._start_slide_show(continue_previous=True)
            return
        checkpoint = self._choose_slideshow_resume_checkpoint()
        if checkpoint is not None:
            self._start_slide_show(transient_resume_position=checkpoint)

    @objc.IBAction
    def startSlideShow_(self, _sender):
        self.startSelectedSlideShow_(_sender)

    @objc.IBAction
    def startTimeLapseShow_(self, _sender):
        self.parameters["slideshow.transition"] = "time_lapse"
        self.mark_dirty(immediate=True)
        self._start_slide_show()

    def _commit_music_playlist(self, show_errors=True):
        audio_dir = self._ensure_project_audio_directory(show_errors=show_errors)
        if audio_dir is None:
            return False
        text = str(self.music_field.stringValue()).strip()
        if not text:
            self._set_music_playlist(None, mark_dirty=True)
            return True
        path = Path(text).expanduser()
        if not path.is_absolute():
            path = audio_dir / path
        path = path.resolve(strict=False)
        if (
            not path.is_file()
            or not playlist_belongs_to_audio_directory(path, audio_dir)
        ):
            if show_errors:
                show_alert(
                    "Playlist is not usable.",
                    "Choose an existing .playlist file directly inside the "
                    "project's audio folder.",
                )
            self._refresh_music_summary()
            return False
        self._set_music_playlist(path, mark_dirty=True)
        return True

    @objc.IBAction
    def musicPlaylistCommitted_(self, _sender):
        self._commit_music_playlist(show_errors=True)

    @objc.IBAction
    def musicSourceCommitted_(self, _sender):
        """Compatibility action for older field/action references."""
        self._commit_music_playlist(show_errors=True)

    @objc.IBAction
    def chooseMusicPlaylist_(self, _sender):
        audio_dir = self._ensure_project_audio_directory(show_errors=True)
        if audio_dir is None:
            return
        panel = NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(True)
        panel.setCanChooseDirectories_(False)
        panel.setAllowsMultipleSelection_(False)
        panel.setAllowedFileTypes_(["playlist"])
        panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(audio_dir)))
        if panel.runModal() != NSModalResponseOK:
            return
        url = panel.URL()
        if url is None:
            return
        playlist_path = Path(str(url.path())).resolve(strict=False)
        if not playlist_belongs_to_audio_directory(playlist_path, audio_dir):
            show_alert(
                "Choose a playlist from the project audio folder.",
                str(audio_dir),
            )
            return
        self._set_music_playlist(playlist_path, mark_dirty=True)
        self.set_status(f"Selected music playlist {playlist_path.name}.")

    @objc.IBAction
    def openMusicFolder_(self, _sender):
        audio_dir = self._ensure_project_audio_directory(show_errors=True)
        if audio_dir is None:
            return
        opened = bool(
            NSWorkspace.sharedWorkspace().openURL_(
                NSURL.fileURLWithPath_(str(audio_dir))
            )
        )
        if not opened:
            show_alert("Could not open the project audio folder.", str(audio_dir))
            return
        self.set_status(
            "Opened the audio folder. Copy audio files and album directories "
            "into this folder."
        )

    @objc.IBAction
    def chooseMusicSource_(self, _sender):
        """Compatibility action for older button/action references."""
        self.openMusicFolder_(_sender)

    @objc.IBAction
    def createMusicPlaylist_(self, _sender):
        directory = self._ensure_project_audio_directory(show_errors=True)
        if directory is None:
            return
        files = audio_files_in_directory(directory)
        if not files:
            show_alert(
                "No supported audio files found.",
                "Copy audio files or album directories into:\n"
                f"{directory}",
            )
            return
        panel = NSSavePanel.savePanel()
        panel.setAllowedFileTypes_(["playlist"])
        panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(directory)))
        panel.setNameFieldStringValue_(
            f"{project_filename_base(self._current_project_name())}.playlist"
        )
        if panel.runModal() != NSModalResponseOK:
            return
        url = panel.URL()
        if url is None:
            return
        playlist_path = Path(str(url.path())).resolve(strict=False)
        if playlist_path.suffix.casefold() != ".playlist":
            playlist_path = playlist_path.with_suffix(".playlist")
        if not playlist_belongs_to_audio_directory(playlist_path, directory):
            show_alert(
                "Create the playlist in the project audio folder.",
                str(directory),
            )
            return
        try:
            write_text_atomic(playlist_path, generated_playlist_text(files, directory))
        except OSError as exc:
            show_alert("Could not create the music playlist.", str(exc))
            return
        self._set_music_playlist(playlist_path, mark_dirty=True)
        self.set_status(f"Created music playlist {playlist_path.name} with {len(files)} audio files.")

    @objc.IBAction
    def updateMusicPlaylist_(self, sender):
        directory = self._ensure_project_audio_directory(show_errors=True)
        if directory is None:
            return
        files = audio_files_in_directory(directory)
        if not files:
            show_alert(
                "No supported audio files found.",
                "Copy audio files or album directories into:\n"
                f"{directory}",
            )
            return
        playlist_path = Path(self.music_playlist) if self.music_playlist is not None else self._preferred_music_playlist(directory)
        if playlist_path is None or not playlist_path.is_file():
            self.createMusicPlaylist_(sender)
            return
        try:
            existing = playlist_path.read_text(encoding="utf-8")
            updated, missing = updated_playlist_text(existing, files, directory)
            if missing:
                write_text_atomic(playlist_path, updated)
        except (OSError, UnicodeError) as exc:
            show_alert("Could not update the music playlist.", str(exc))
            return
        self._set_music_playlist(playlist_path, mark_dirty=True)
        if missing:
            self.set_status(f"Added {len(missing)} audio file(s) to {playlist_path.name}.")
        else:
            self.set_status(f"{playlist_path.name} already lists all discovered audio files.")

    @objc.IBAction
    def editMusicPlaylist_(self, sender):
        directory = self._ensure_project_audio_directory(show_errors=True)
        if directory is None:
            return
        playlist_path = Path(self.music_playlist) if self.music_playlist is not None else self._preferred_music_playlist(directory)
        if playlist_path is None or not playlist_path.is_file():
            self.createMusicPlaylist_(sender)
            playlist_path = Path(self.music_playlist) if self.music_playlist is not None else None
        if playlist_path is None or not playlist_path.is_file():
            return
        workspace = NSWorkspace.sharedWorkspace()
        try:
            opened = bool(workspace.openFile_withApplication_(str(playlist_path), "TextEdit"))
        except Exception:
            opened = bool(workspace.openURL_(NSURL.fileURLWithPath_(str(playlist_path))))
        if not opened:
            show_alert("Could not open the music playlist.", str(playlist_path))
            return
        self.set_status(f"Opened {playlist_path.name} in TextEdit.")

    def _narration_playlist_path(self):
        return Path(self.narration_playlist) if self.narration_playlist is not None else self._preferred_narration_playlist()

    @objc.IBAction
    def narrationPlaylistCommitted_(self, _sender):
        directory = self._ensure_project_narration_directory(show_errors=True)
        if directory is None:
            return
        text = str(self.narration_field.stringValue()).strip()
        path = Path(text).expanduser() if text else None
        if path is not None and not path.is_absolute():
            path = directory / path
        if path is None or not path.is_file() or not playlist_belongs_to_audio_directory(path, directory):
            show_alert("Narration playlist is not usable.", "Choose a .playlist file in the narration folder.")
            self._refresh_narration_summary()
            return
        self._set_narration_playlist(path, mark_dirty=True)

    @objc.IBAction
    def chooseNarrationPlaylist_(self, _sender):
        directory = self._ensure_project_narration_directory(show_errors=True)
        if directory is None:
            return
        panel = NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(True)
        panel.setCanChooseDirectories_(False)
        panel.setAllowsMultipleSelection_(False)
        panel.setAllowedFileTypes_(["playlist"])
        panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(directory)))
        if panel.runModal() == NSModalResponseOK and panel.URL() is not None:
            path = Path(str(panel.URL().path())).resolve(strict=False)
            if playlist_belongs_to_audio_directory(path, directory):
                self._set_narration_playlist(path, mark_dirty=True)

    @objc.IBAction
    def openNarrationFolder_(self, _sender):
        directory = self._ensure_project_narration_directory(show_errors=True)
        if directory is not None:
            NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(directory)))
            self.set_status("Opened the narration folder. Copy narrator files or chapter folders into it.")

    @objc.IBAction
    def createNarrationPlaylist_(self, _sender):
        directory = self._ensure_project_narration_directory(show_errors=True)
        files = audio_files_in_directory(directory) if directory is not None else []
        if not files:
            show_alert("No narrator audio found.", f"Copy supported audio files into:\n{directory}")
            return
        panel = NSSavePanel.savePanel()
        panel.setAllowedFileTypes_(["playlist"])
        panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(directory)))
        panel.setNameFieldStringValue_(f"{project_filename_base(self._current_project_name())}.playlist")
        if panel.runModal() != NSModalResponseOK or panel.URL() is None:
            return
        path = Path(str(panel.URL().path())).with_suffix(".playlist").resolve(strict=False)
        if not playlist_belongs_to_audio_directory(path, directory):
            show_alert("Create the playlist in the narration folder.", str(directory))
            return
        try:
            write_text_atomic(path, generated_playlist_text(files, directory))
        except OSError as exc:
            show_alert("Could not create the narration playlist.", str(exc))
            return
        self._set_narration_playlist(path, mark_dirty=True)

    @objc.IBAction
    def updateNarrationPlaylist_(self, sender):
        directory = self._ensure_project_narration_directory(show_errors=True)
        files = audio_files_in_directory(directory) if directory is not None else []
        path = self._narration_playlist_path()
        if not files:
            show_alert("No narrator audio found.", f"Copy supported audio files into:\n{directory}")
            return
        if path is None or not path.is_file():
            self.createNarrationPlaylist_(sender)
            return
        try:
            updated, missing = updated_playlist_text(path.read_text(encoding="utf-8"), files, directory)
            if missing:
                write_text_atomic(path, updated)
        except (OSError, UnicodeError) as exc:
            show_alert("Could not update the narration playlist.", str(exc))
            return
        self._set_narration_playlist(path, mark_dirty=True)
        self.set_status(f"Added {len(missing)} narrator file(s)." if missing else "Narration playlist is current.")

    @objc.IBAction
    def editNarrationPlaylist_(self, sender):
        path = self._narration_playlist_path()
        if path is None or not path.is_file():
            self.createNarrationPlaylist_(sender)
            path = self._narration_playlist_path()
        if path is not None and path.is_file():
            NSWorkspace.sharedWorkspace().openFile_withApplication_(str(path), "TextEdit")

    @staticmethod
    def _format_resume_datetime(value):
        text = str(value or "").strip()
        if not text:
            return ""
        try:
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return text
        local = parsed.astimezone() if parsed.tzinfo is not None else parsed
        timezone_name = local.tzname() or ""
        return local.strftime("%d.%m.%Y %H:%M") + (
            f" {timezone_name}" if timezone_name else ""
        )

    def _resume_checkpoint_status(self, checkpoint, control_file_path):
        valid = self._validated_slideshow_resume_position(
            checkpoint,
            control_file_path,
        )
        if valid is None:
            return False, "Control file or row changed"
        try:
            row_index = int(valid["playlist_index"])
            line = control_file_path.read_text(encoding="utf-8").splitlines()
            lines = [item.strip() for item in line if item.strip()]
            content = lines[row_index]
        except (OSError, TypeError, ValueError, IndexError):
            return False, "Control row unavailable"
        if not content.startswith("#"):
            try:
                source_name = parse_slideshow_control_line(content).get("name", "")
                media_path = (self.current_project_dir / source_name).resolve(strict=False)
            except Exception:
                return False, "Media row is invalid"
            if not media_path.is_file():
                return False, "Media file missing"
        elif parse_slideshow_control_line(content).get("type") in {
            "MAP",
            "TRK",
            "BEF",
            "AFT",
            "LOC",
        }:
            map_name = parse_slideshow_control_line(content).get("name", "")
            map_path = Path(map_name).expanduser()
            if not map_path.is_absolute():
                track_dir = self._track_images_dir()
                map_path = (track_dir / map_path) if track_dir is not None else map_path
            if resolve_track_map_variant(map_path, prefer_time_lapse=True) is None:
                return False, "Map file missing"
        status = (
            "Recovered after unexpected player exit"
            if checkpoint.get("approximate")
            else "Ready"
        )
        audio = checkpoint.get("audio")
        if isinstance(audio, dict) and self.music_source is not None:
            playlist = load_audio_playlist(self.music_source, self.music_playlist)
            if playlist.index_for_path(audio.get("current_file")) is None:
                return True, status + "; music will use control directives"
        return True, status

    def _resume_checkpoint_rows(self, control_file_path):
        rows = []
        checkpoints = normalize_slideshow_resume_history(
            self.slideshow_resume_history
        )
        for checkpoint in checkpoints:
            available, status = self._resume_checkpoint_status(
                checkpoint,
                control_file_path,
            )
            display = checkpoint.get("display")
            if not isinstance(display, dict):
                display = {}
            rows.append(
                {
                    "stopped_at": self._format_resume_datetime(
                        checkpoint.get("stopped_at")
                    ),
                    "media_name": str(display.get("media_name") or ""),
                    "place": str(display.get("place") or ""),
                    "media_date": self._format_resume_datetime(
                        display.get("media_date")
                    ),
                    "status": status,
                    "available": available,
                    "checkpoint": checkpoint,
                }
            )
        return rows

    def _cleanup_resume_selection_window(self):
        """Hide the retained chooser without releasing PyObjC objects in a callback."""
        if self.resume_selection_window is not None:
            self.resume_selection_window.orderOut_(None)

    def _run_retained_resume_selection_window(self):
        """Refresh and run the retained chooser, returning its selected checkpoint."""
        columns = (
            "stopped_at",
            "media_name",
            "place",
            "media_date",
            "status",
        )
        self.resume_selection_data_source.setRows_columns_(
            self.resume_selection_rows,
            columns,
        )
        self.resume_selection_table.reloadData()
        self.resume_selection_table.selectRowIndexes_byExtendingSelection_(
            NSIndexSet.indexSetWithIndex_(0),
            False,
        )
        self.resumeSelectionDidChange_(None)
        self.resume_selection_window.makeKeyAndOrderFront_(None)
        NSApp().activateIgnoringOtherApps_(True)
        NSApp().runModalForWindow_(self.resume_selection_window)
        result = self.resume_selection_result
        self._cleanup_resume_selection_window()
        return result

    def _choose_slideshow_resume_checkpoint(self):
        control_file_path = self._control_file_path()
        if control_file_path is None or not control_file_path.is_file():
            show_alert("Slide show control file does not exist.")
            return None
        self.resume_selection_rows = self._resume_checkpoint_rows(control_file_path)
        if not self.resume_selection_rows:
            show_alert("No Continue checkpoints are available.")
            return None
        self.resume_selection_result = None
        if self.resume_selection_window is not None:
            return self._run_retained_resume_selection_window()
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(120.0, 120.0, 1080.0, 500.0),
            NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable,
            NSBackingStoreBuffered,
            False,
        )
        window.setTitle_("Continue Slide Show")
        content = window.contentView()
        title = self._make_label(
            "Choose one of the last saved playback positions.",
            14.0,
            bold=True,
        )
        title.setFrame_(NSMakeRect(18.0, 458.0, 700.0, 24.0))
        content.addSubview_(title)
        scroll = NSScrollView.alloc().initWithFrame_(
            NSMakeRect(18.0, 68.0, 1044.0, 378.0)
        )
        scroll.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        scroll.setHasVerticalScroller_(True)
        scroll.setHasHorizontalScroller_(True)
        table = ResumeCheckpointTableView.alloc().initWithController_(self)
        columns = (
            ("stopped_at", "Last playback", 175.0),
            ("media_name", "Image / media", 220.0),
            ("place", "Place", 300.0),
            ("media_date", "Media date", 185.0),
            ("status", "Status", 155.0),
        )
        for identifier, heading, width in columns:
            column = NSTableColumn.alloc().initWithIdentifier_(nsstring(identifier))
            column.setWidth_(width)
            column.headerCell().setStringValue_(heading)
            table.addTableColumn_(column)
        data_source = GPSTrackShowGUIResumeDataSource.alloc().initWithController_(self)
        data_source.setRows_columns_(
            self.resume_selection_rows,
            [item[0] for item in columns],
        )
        table.setDataSource_(data_source)
        table.setDelegate_(data_source)
        table.setAllowsMultipleSelection_(False)
        table.setUsesAlternatingRowBackgroundColors_(True)
        table.setTarget_(self)
        table.setDoubleAction_("playSelectedResumeCheckpoint:")
        scroll.setDocumentView_(table)
        content.addSubview_(scroll)
        play_button = self._make_button("Play", "playSelectedResumeCheckpoint:")
        play_button.setFrame_(NSMakeRect(832.0, 20.0, 110.0, FIELD_HEIGHT))
        play_button.setAutoresizingMask_(NSViewMinXMargin | NSViewMinYMargin)
        content.addSubview_(play_button)
        abort_button = self._make_button("Abort", "abortResumeSelection:")
        abort_button.setFrame_(NSMakeRect(952.0, 20.0, 110.0, FIELD_HEIGHT))
        abort_button.setAutoresizingMask_(NSViewMinXMargin | NSViewMinYMargin)
        content.addSubview_(abort_button)
        self.resume_selection_window = window
        self.resume_selection_table = table
        self.resume_selection_data_source = data_source
        self.resume_selection_play_button = play_button
        self.resume_selection_delegate = (
            GPSTrackShowGUIResumeSelectionDelegate.alloc().initWithController_(self)
        )
        window.setDelegate_(self.resume_selection_delegate)
        return self._run_retained_resume_selection_window()

    @objc.IBAction
    def resumeSelectionDidChange_(self, _sender):
        row = (
            int(self.resume_selection_table.selectedRow())
            if self.resume_selection_table is not None
            else -1
        )
        available = (
            0 <= row < len(self.resume_selection_rows)
            and bool(self.resume_selection_rows[row].get("available"))
        )
        if self.resume_selection_play_button is not None:
            self.resume_selection_play_button.setEnabled_(available)

    @objc.IBAction
    def playSelectedResumeCheckpoint_(self, _sender):
        if self.resume_selection_table is None:
            return
        row = int(self.resume_selection_table.selectedRow())
        if not 0 <= row < len(self.resume_selection_rows):
            return
        selected = self.resume_selection_rows[row]
        if not selected.get("available"):
            show_alert("This checkpoint is unavailable.", selected.get("status", ""))
            return
        self.resume_selection_result = dict(selected["checkpoint"])
        NSApp().stopModal()

    @objc.IBAction
    def abortResumeSelection_(self, _sender):
        self.resume_selection_result = None
        NSApp().stopModal()

    def _validated_slideshow_resume_position(self, position, control_file_path):
        return validated_slideshow_resume_position(position, control_file_path)

    def _update_slideshow_continue_button(self):
        if not hasattr(self, "slideshow_continue_button"):
            return
        self.slideshow_continue_button.setEnabled_(
            bool(self.slideshow_resume_history)
            or slideshow_process_is_running(getattr(self, "slideshow_process", None))
        )

    def _restart_running_slideshow(self):
        """Ask the active player to rebuild its current row in place."""
        if not slideshow_process_is_running(getattr(self, "slideshow_process", None)):
            return False
        if self.slideshow_command_file is None:
            self.set_status("The running slide show has no command channel.")
            return False
        self.slideshow_command_sequence = max(
            time.time_ns(),
            self.slideshow_command_sequence + 1,
        )
        try:
            atomic_write_json(
                self.slideshow_command_file,
                {
                    "version": 1,
                    "sequence": self.slideshow_command_sequence,
                    "command": "restart",
                },
            )
        except OSError as exc:
            self.set_status(f"Could not restart the running slide show: {exc}")
            return False
        self.set_status("Restarting the running slide show at its current position.")
        return True

    def _slideshow_startup_progress(self, message, current=0, total=0):
        if getattr(self, "slideshow_startup_started_at", None) is None:
            self.slideshow_startup_started_at = time.perf_counter()
        self.set_status(message)
        self.progress_bar.setHidden_(False)
        self.progress_bar.setIndeterminate_(not bool(total))
        if total:
            self.progress_bar.stopAnimation_(None)
            self.progress_bar.setMaxValue_(total)
            self.progress_bar.setDoubleValue_(current)
        else:
            self.progress_bar.startAnimation_(None)
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host._set_background_progress("slideshow", message, current, total)

    def _log_slideshow_startup(self, message):
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host._journal("Slideshow startup", message)
        else:
            print(f"[Slideshow startup] {message}", flush=True)

    def _finish_slideshow_startup(self, message):
        started = getattr(self, "slideshow_startup_started_at", None)
        if started is not None:
            self._log_slideshow_startup(f"{message} Preparation elapsed: {time.perf_counter() - started:.2f}s")
        self.slideshow_startup_started_at = None
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host._clear_background_progress("slideshow")
        self.progress_bar.stopAnimation_(None)
        self.progress_bar.setHidden_(True)
        self.set_status(message)

    def slideshowStartupProgress_(self, payload):
        if getattr(self, "lifecycle_retired", False):
            return
        if (int(payload.get("generation", -1)) != self.slideshow_dependency_preflight_generation
                or not self.slideshow_dependency_preflight_running):
            return
        self._slideshow_startup_progress(payload["phase"], payload["current"], payload["total"])

    def _start_slide_show(
        self,
        time_lapse: bool | None = None,
        continue_previous: bool = False,
        transient_resume_position=None,
        assets_preflighted: bool = False,
    ):
        if self.slideshow_dependency_preflight_running or self.pending_slideshow_after_map_generation:
            self.set_status("Slide-show preparation is already in progress.")
            return
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            self._finish_slideshow_startup("Please choose a project directory first.")
            show_alert("Please choose a project directory first.")
            return
        control_file_path = self._control_file_path()
        if control_file_path is None or not control_file_path.exists():
            self._finish_slideshow_startup("Slide show control file missing.")
            show_alert(
                "Slide show control file does not exist.",
                "Create it first in the Slide Show Control File section.",
            )
            self.set_status("Slide show control file missing.")
            return
        if self.slideshow_process is not None and self.slideshow_process.poll() is None:
            if continue_previous:
                self._restart_running_slideshow()
            else:
                self.set_status("Slide show is already running.")
            return

        trackimages_dir = self._track_images_dir()
        if trackimages_dir is None:
            show_alert("Could not determine the map directory.")
            self._finish_slideshow_startup("Could not determine the map directory.")
            return
        if not assets_preflighted and self._current_single_gpx_path() is not None:
            self._start_slideshow_dependency_preflight(
                project_dir,
                control_file_path,
                trackimages_dir,
                time_lapse=time_lapse,
                continue_previous=continue_previous,
                transient_resume_position=transient_resume_position,
            )
            return
        try:
            missing_maps = missing_control_map_assets(
                control_file_path.read_text(encoding="utf-8"),
                trackimages_dir,
                include_hidden_tracks=bool(getattr(self, "parameters", {}).get("slideshow.include_hidden_tracks", False)),
            )
        except OSError as exc:
            self._finish_slideshow_startup("Could not validate slide-show maps.")
            show_alert("Could not validate slide-show maps.", str(exc))
            return
        if missing_maps:
            self._prepare_maps_then_start_slideshow(
                missing_maps,
                time_lapse=time_lapse,
                continue_previous=continue_previous,
                transient_resume_position=transient_resume_position,
            )
            return

        # GPX-backed launches check/upgrade these on the preflight worker.
        if not assets_preflighted and not self._ensure_running_speed_sidecars_current(trackimages_dir):
            return

        if isinstance(transient_resume_position, dict) and transient_resume_position.get("track_start"):
            try:
                transient_resume_position = slideshow_track_start_position(
                    transient_resume_position["track_start"], control_file_path, trackimages_dir,
                    include_hidden_tracks=bool(self.parameters.get("slideshow.include_hidden_tracks", False)))
            except (OSError, ValueError) as exc:
                self._finish_slideshow_startup("Could not start at the selected track.")
                show_alert("Could not start the slide show here.", str(exc))
                return

        resume_position = (
            dict(transient_resume_position)
            if isinstance(transient_resume_position, dict)
            else (
                next(
                    (
                        valid
                        for item in self.slideshow_resume_history
                        if (
                            valid := self._validated_slideshow_resume_position(
                                item,
                                control_file_path,
                            )
                        )
                        is not None
                    ),
                    None,
                )
                if continue_previous
                else None
            )
        )

        if continue_previous and resume_position is None:
            self._finish_slideshow_startup("No matching slide-show checkpoint is available.")
            show_alert(
                "No saved slide-show position is available.",
                "No current checkpoint matches this control file. Use Start to begin at the start.",
            )
            self._update_slideshow_continue_button()
            return
        state_file = project_dir / ".mycamino-slideshow-state.json"
        command_file = project_dir / ".mycamino-slideshow-command.json"
        try:
            state_file.unlink(missing_ok=True)
            command_file.unlink(missing_ok=True)
        except OSError as exc:
            self._finish_slideshow_startup("Could not prepare slide-show communication files.")
            show_alert("Could not prepare slide-show communication files.", str(exc))
            return

        try:
            self._slideshow_startup_progress("Opening slideshow and preparing the title screen…")
            launch_started = time.perf_counter()
            command = self._slideshow_command(
                project_dir,
                control_file_path,
                trackimages_dir,
                resume_position=resume_position,
                state_file=state_file,
                command_file=command_file,
            )
            child_environment = os.environ.copy()
            if is_app_store_build():
                child_environment["MYCAMINO_DISTRIBUTION"] = "app-store"
                host = getattr(self, "adventure_map_host", None)
                access = getattr(host, "project_access", None)
                if access is not None:
                    bookmark = access.encoded_bookmark(project_dir)
                    if bookmark:
                        child_environment["MYCAMINO_PROJECT_BOOKMARK"] = bookmark
            self.slideshow_process = subprocess.Popen(
                command,
                cwd=str(self.base_dir),
                env=child_environment,
            )
            self.slideshow_process_started_at = time.perf_counter()
            self._log_slideshow_startup(f"Player launch: {time.perf_counter() - launch_started:.2f}s")
            self.slideshow_live_state = None
            self.slideshow_live_state_sequence = -1
            self.slideshow_settings_request_sequence = 0
            self.slideshow_command_file = command_file
            self.slideshow_command_sequence = 0
            self.slideshow_restore_after_settings_pending = False
            self.workflow_assistant_state["slideshow_started"] = True
            self.mark_dirty(immediate=True)
            self.refresh_workflow_assistant()
            self._update_slideshow_continue_button()
        except Exception as exc:
            self._finish_slideshow_startup("Slide show failed to start.")
            show_alert("Could not start slide show.", str(exc))
            self.set_status("Slide show failed to start.")
            return
        watcher = threading.Thread(
            target=self._watch_slideshow_process,
            args=(self.slideshow_process, state_file, command_file),
            daemon=True,
        )
        watcher.start()
        style = str(self.parameters.get("slideshow.transition", "time_lapse")).replace("_", " ")
        self._slideshow_startup_progress(
            f"Opening slide show with {style} as the initial style, "
            f"{control_file_path.name}, and trackdir {trackimages_dir}."
        )

    def _start_slideshow_dependency_preflight(
        self,
        project_dir,
        control_file_path,
        trackimages_dir,
        *,
        time_lapse=None,
        continue_previous=False,
        transient_resume_position=None,
    ):
        """Refresh cheap track data and validate map geometry off the UI thread."""
        if self.slideshow_dependency_preflight_running:
            self.set_status("Slide-show preparation is already checking the current tracks...")
            return
        gpx_path = self._current_single_gpx_path()
        if gpx_path is None or not gpx_path.is_file():
            self._start_slide_show(
                time_lapse=time_lapse,
                continue_previous=continue_previous,
                transient_resume_position=transient_resume_position,
                assets_preflighted=True,
            )
            return

        self.slideshow_dependency_preflight_running = True
        self.slideshow_dependency_preflight_generation += 1
        generation = self.slideshow_dependency_preflight_generation
        project_name = self._current_project_name() or gpx_path.stem
        options = self._plot_common_options(project_name, trackimages_dir)
        options.update({"plot_overview": False, "plot_tracks": None})
        request = {
            "time_lapse": time_lapse,
            "continue_previous": bool(continue_previous),
            "transient_resume_position": (
                dict(transient_resume_position)
                if isinstance(transient_resume_position, dict)
                else None
            ),
            "project_dir": str(Path(project_dir).resolve(strict=False)),
            "control_file_path": str(control_file_path.resolve(strict=False)),
            "gpx_path": str(gpx_path.resolve(strict=False)),
            "options_signature": options_signature(options),
            "source_signatures": (file_signature(gpx_path), file_signature(control_file_path)),
        }
        self._slideshow_startup_progress("Checking current track data and slide-show maps…")
        previous_key = self.slideshow_preflight_cache_key
        host = getattr(self, "adventure_map_host", None)
        prepared_hint = (getattr(host, "slideshow_prepared_hint", None)
                         or getattr(self, "slideshow_prepared_hint", None))
        prepared_future = getattr(host, "derived_track_data_future", None)

        def progress(phase, current, total):
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "slideshowStartupProgress:",
                {"generation": generation, "phase": phase, "current": current, "total": total}, False
            )

        def worker():
            try:
                result = validate_startup(
                    gpx_path, control_file_path, trackimages_dir, options,
                    previous_key=previous_key, extra_assets=(),
                    prepare=prepare_with_options, execute=execute_run_context,
                    check=slideshow_dependency_issues, read_metadata=read_plot_metadata,
                    upgrade=upgrade_timed_track_sidecars, progress=progress,
                    prepared_hint=prepared_hint,
                    prepared_future=prepared_future,
                    include_hidden_tracks=bool(getattr(self, "parameters", {}).get("slideshow.include_hidden_tracks", False)),
                )
                payload = {
                    **result,
                    "generation": generation,
                    "request": request,
                    "error": "",
                }
            except Exception as exc:
                from slideshow_stages import StageRoutesIncomplete
                payload = {
                    "generation": generation,
                    "request": request,
                    "issues": {"maps": [], "derived": []},
                    "error": str(exc),
                    "control_review_required": isinstance(exc, StageRoutesIncomplete),
                    "source_signatures": request["source_signatures"],
                    "retry": False,
                }
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "slideshowDependencyPreflightFinished:", payload, False
            )

        self.slideshow_preflight_thread = threading.Thread(
            target=worker,
            name="slideshow-dependency-preflight",
            daemon=True,
        )
        self.slideshow_preflight_thread.start()

    @objc.IBAction
    def slideshowDependencyPreflightFinished_(self, payload):
        if getattr(self, "lifecycle_retired", False):
            return
        if int(payload.get("generation", -1)) != self.slideshow_dependency_preflight_generation:
            return
        self.slideshow_dependency_preflight_running = False
        request = payload.get("request", {})
        current_project = self._resolve_project_directory(
            allow_create=False, update_gpx_field=False
        )
        current_control = self._control_file_path()
        if (
            current_project is None
            or current_control is None
            or str(current_project.resolve(strict=False)) != request.get("project_dir")
            or str(current_control.resolve(strict=False)) != request.get("control_file_path")
        ):
            self._finish_slideshow_startup("Ignored an outdated slide-show preparation result.")
            return
        current_gpx = self._current_single_gpx_path()
        current_options = self._plot_common_options(
            self._current_project_name() or (current_gpx.stem if current_gpx else ""),
            self._track_images_dir(),
        )
        current_options.update({"plot_overview": False, "plot_tracks": None})
        if (current_gpx is None
                or str(current_gpx.resolve(strict=False)) != request.get("gpx_path")):
            self._finish_slideshow_startup("Tracks changed during preparation; please start again.")
            return
        if (request.get("options_signature") != options_signature(current_options)
                or ((not payload.get("error") or payload.get("control_review_required")) and payload.get("source_signatures") !=
                    (file_signature(current_gpx), file_signature(current_control)))):
            payload["retry"] = True
        for stage, seconds in payload.get("timings", {}).items():
            self._log_slideshow_startup(f"{stage}: {seconds:.2f}s")
        if payload.get("reused"):
            self._log_slideshow_startup("Reused unchanged, successfully validated preparation.")
        if payload.get("reused_loaded_tracks"):
            self._log_slideshow_startup("Reused track data from completed Adventure loading; skipped GPX reprocessing.")
        if "metadata_reads" in payload:
            self._log_slideshow_startup(f"Decoded {payload['metadata_reads']} required metadata sidecar(s).")
        if bool(payload.get("retry")):
            self.slideshow_preflight_cache_key = None
            self._start_slideshow_dependency_preflight(
                current_project,
                current_control,
                self._track_images_dir(),
                time_lapse=request.get("time_lapse"),
                continue_previous=bool(request.get("continue_previous", False)),
                transient_resume_position=request.get("transient_resume_position"),
            )
            return
        error = str(payload.get("error", ""))
        if payload.get("control_review_required"):
            self.slideshow_preflight_cache_key = None
            self._finish_slideshow_startup("Review the missing track entries before playback.")
            self.pending_slideshow_after_map_generation = {**request, "awaiting_review": True,
                "route_context_repair": True, "validated_sources": payload.get("source_signatures")}
            if not self._start_control_file_update_analysis():
                self.pending_slideshow_after_map_generation = None
            return
        if error:
            self.slideshow_preflight_cache_key = None
            self._finish_slideshow_startup(f"Slide-show preparation failed: {error}")
            show_alert("Could not check slide-show track data.", error)
            self.set_status("Slide-show preparation failed before playback.")
            return
        issues = payload.get("issues", {})
        maps = list(issues.get("maps", []))
        derived = list(issues.get("derived", []))
        if derived:
            self.slideshow_preflight_cache_key = None
            self._finish_slideshow_startup("Slide-show preparation stopped: route data is still outdated.")
            show_alert(
                "Could not prepare current track data.",
                "The slide show was not started because its route data is still outdated.",
            )
            return
        if maps:
            self.slideshow_preflight_cache_key = None
            self._prepare_maps_then_start_slideshow(
                maps,
                time_lapse=request.get("time_lapse"),
                continue_previous=bool(request.get("continue_previous", False)),
                transient_resume_position=request.get("transient_resume_position"),
            )
            return
        self.slideshow_preflight_cache_key = payload.get("cache_key")
        self.slideshow_prepared_hint = payload.get("prepared_hint")
        self._start_slide_show(
            time_lapse=request.get("time_lapse"),
            continue_previous=bool(request.get("continue_previous", False)),
            transient_resume_position=request.get("transient_resume_position"),
            assets_preflighted=True,
        )

    def _prepare_maps_then_start_slideshow(
        self,
        missing_maps,
        *,
        time_lapse=None,
        continue_previous=False,
        transient_resume_position=None,
    ):
        """Repair required maps and resume the exact requested slideshow launch."""
        self._finish_slideshow_startup("Required maps need preparation before playback.")
        missing = [str(name) for name in missing_maps]
        if len(missing) > 6 and not confirm_alert(
            f"Prepare {len(missing)} maps before starting?",
            "The slide show needs these missing or geometrically outdated map files. "
            "myCamino can prepare only those required maps now and start the show when "
            "they are ready.",
            confirm_title="Prepare Maps and Start",
            cancel_title="Not Now",
        ):
            self.set_status("Slide-show start cancelled; required maps are not current.")
            return

        self.pending_slideshow_after_map_generation = {
            "time_lapse": time_lapse,
            "continue_previous": bool(continue_previous),
            "transient_resume_position": (
                dict(transient_resume_position)
                if isinstance(transient_resume_position, dict)
                else None
            ),
            "required_map_names": missing,
        }
        preview = getattr(self, "media_update_preview_window", None)
        plan = getattr(self, "media_update_plan", None)
        if (preview is not None and preview.isVisible() and plan is not None
                and plan.control_file == self._control_file_path()):
            self._start_review_map_preparation(start_maps=False)
        self.set_status(
            f"Preparing {len(missing)} required map file(s) before starting the slide show..."
        )
        self.startAutomaticMapGeneration_([])
        thread = getattr(self, "geolocations_thread", None)
        provider_action = getattr(self, "pending_map_provider_action", None)
        deferred = bool(provider_action and provider_action[0] == "automatic_maps")
        if not deferred and not (thread is not None and thread.is_alive()):
            self.pending_slideshow_after_map_generation = None

    def resumeSlideShowAfterMaps_(self, _sender):
        """Retry a deferred slideshow request after map generation completes."""
        request = self.pending_slideshow_after_map_generation
        self.pending_slideshow_after_map_generation = None
        if not isinstance(request, dict):
            return
        self._start_slide_show(
            time_lapse=request.get("time_lapse"),
            continue_previous=bool(request.get("continue_previous", False)),
            transient_resume_position=request.get("transient_resume_position"),
        )

    def _ensure_running_speed_sidecars_current(self, trackimages_dir):
        """Upgrade cheap derived speed JSON without changing any map image."""
        gpx_path = self._current_single_gpx_path()
        if gpx_path is None or not gpx_path.is_file():
            return True
        expected_window = float(self.parameters["gpx.running_speed_window_distance_m"])
        expected_threshold = float(self.parameters["gpx.stationary_speed_threshold_kmh"])
        track_sidecars = 0
        needs_upgrade = False
        for metadata_path in Path(trackimages_dir).glob("*.json"):
            try:
                metadata = read_plot_metadata(metadata_path)
            except Exception:
                continue
            if not metadata.get("track_fingerprint") or "timed_track_points" not in metadata:
                continue
            track_sidecars += 1
            speed = metadata.get("running_speed")
            if not isinstance(speed, dict) or speed.get("version") != 1:
                needs_upgrade = True
                break
            try:
                if (
                    not math.isclose(float(speed.get("window_distance_m")), expected_window)
                    or not math.isclose(float(speed.get("stationary_threshold_kmh")), expected_threshold)
                ):
                    needs_upgrade = True
                    break
            except (TypeError, ValueError):
                needs_upgrade = True
                break
        if track_sidecars == 0 or not needs_upgrade:
            return True
        self.set_status("Updating running-speed metadata in Track Map sidecars...")
        try:
            project_name = self._current_project_name() or gpx_path.stem
            options = self._plot_common_options(project_name, Path(trackimages_dir))
            # The upgrade API receives its destination positionally; plotting
            # options carry the same value for rendering calls.
            options.pop("output_dir", None)
            report = upgrade_timed_track_sidecars(gpx_path, trackimages_dir, **options)
        except Exception as exc:
            show_alert(
                "Could not update running-speed metadata.",
                f"No map images were changed. {exc}",
            )
            return False
        self.set_status(
            f"Updated speed metadata for {len(report['updated'])} Track Map sidecar(s); no maps were regenerated."
        )
        return True

    @objc.IBAction
    def exportPdfSummary_(self, _sender):
        self._show_adventure_export()

    @objc.python_method
    def photo_report_control_lines(self, control_path):
        table_path = self.control_table_path
        if table_path is None or Path(table_path).resolve() != control_path.resolve():
            return None
        responder = self.control_table_window.firstResponder() if self.control_table_window is not None else None
        if isinstance(responder, NSTextView) and responder.isFieldEditor():
            self.control_table_window.makeFirstResponder_(None)
        if self.control_table_dirty:
            return tuple(self._control_table_text().splitlines())
        return None

    @objc.python_method
    def _show_adventure_export(self):
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host._show_adventure_export()
            return
        from cocoa_adventure_export import show_adventure_export
        from photo_report import PhotoReportSource
        project = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project is None:
            show_alert("Please choose a project directory first.")
            return
        name = self._current_project_name() or project.name
        gpx_path = self._current_single_gpx_path()
        editor = self.gpx_editor_controller
        if (editor is None or editor.editor_close_finalized) and gpx_path is not None and gpx_path.is_file():
            editor = self._open_gpx_editor(input_paths=[gpx_path], output_path=gpx_path,
                                           project_name=name, report_only=True)
        if editor is not None and editor.editor_close_finalized:
            editor = None
        if editor is not None:
            editor.adventure_export_host = self
            editor.apply_project_parameters(self.parameters)
        path = self._control_file_path()
        tracks = tuple({"internal_id": track.nr, "track_name": track.name,
                        "stage_number": track.stage_number, "hidden": track.hidden}
                       for track in getattr(editor, "tracks", ()))
        source = None
        if path is not None and path.is_file():
            source = PhotoReportSource(project, path, name, self.parameters.get("pdf.language", "en"),
                self.parameters.get("pdf.document_dpi", 200), frozenset(IMAGE_EXTENSIONS),
                self.photo_report_control_lines(path), tracks, self._tracks_summary_json_path(), gpx_path, True)
        def weather():
            if self.weather_consent == "unasked":
                self._request_discovered_media_weather_choice(purpose="report checkpoints")

        show_adventure_export(self, project, name, editor=editor, parameters=self.parameters,
                              settings=self._show_parameter_editor_section, source=source,
                              parse_row=parse_slideshow_control_line,
                              weather=weather)

    def _watch_slideshow_process(self, process, state_file, command_file):
        last_signature = None
        while process.poll() is None:
            try:
                stat = state_file.stat()
                signature = (int(stat.st_size), int(stat.st_mtime_ns))
                if signature != last_signature:
                    with state_file.open("r", encoding="utf-8") as handle:
                        live_state = json.load(handle)
                    last_signature = signature
                    if isinstance(live_state, dict) and live_state.get("live"):
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "slideShowLiveStateUpdated:",
                            {"pid": process.pid, "state": live_state},
                            False,
                        )
            except (OSError, json.JSONDecodeError):
                pass
            time.sleep(0.2)
        return_code = process.wait()
        resume_state = None
        try:
            if state_file.is_file():
                with state_file.open("r", encoding="utf-8") as handle:
                    loaded_state = json.load(handle)
                if isinstance(loaded_state, dict):
                    resume_state = loaded_state
        except (OSError, json.JSONDecodeError):
            resume_state = None
        finally:
            for transient_file in (state_file, command_file):
                try:
                    transient_file.unlink(missing_ok=True)
                except OSError:
                    pass
        if return_code == 0:
            message = "Slide show closed."
        else:
            message = f"Slide show exited with code {return_code}."
        self.performSelectorOnMainThread_withObject_waitUntilDone_(
            "slideShowProcessFinished:",
            {
                "pid": process.pid,
                "message": message,
                "resume_state": resume_state,
            },
            False,
        )

    def slideShowLiveStateUpdated_(self, payload):
        if getattr(self, "lifecycle_retired", False):
            return
        active_process = self.slideshow_process
        if active_process is None or active_process.pid != int(payload.get("pid", -1)):
            return
        state = payload.get("state")
        if not isinstance(state, dict):
            return
        sequence = int(state.get("sequence", -1))
        if sequence <= self.slideshow_live_state_sequence:
            return
        self.slideshow_live_state_sequence = sequence
        self.slideshow_live_state = state
        if getattr(self, "slideshow_startup_started_at", None) is not None:
            launched = getattr(self, "slideshow_process_started_at", None)
            if launched is not None:
                self._log_slideshow_startup(f"Player to first display: {time.perf_counter() - launched:.2f}s")
            self._finish_slideshow_startup("Slide show ready.")
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host.slideshowLiveStateDidChange_(state)
        request_sequence = int(state.get("request_sequence", 0) or 0)
        if (
            state.get("request") == "open_settings"
            and request_sequence > self.slideshow_settings_request_sequence
        ):
            self.slideshow_settings_request_sequence = request_sequence
            self.slideshow_restore_after_settings_pending = True
            self._show_parameter_editor_section(
                state.get("settings_section") or "Slide Show"
            )
        self._apply_slideshow_live_state()

    def slideShowProcessFinished_(self, result):
        if getattr(self, "lifecycle_retired", False):
            return
        was_synchronized = self.control_table_sync_enabled
        active_process = self.slideshow_process
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host.slideshowDidFinishEnrichmentPriority_(None)
        if active_process is not None and active_process.pid == int(result.get("pid", -1)):
            if getattr(self, "slideshow_startup_started_at", None) is not None:
                self._finish_slideshow_startup(str(result.get("message", "Slide show closed before its first display.")))
            self.slideshow_process = None
            self.slideshow_command_file = None
            self.slideshow_restore_after_settings_pending = False
            self._update_slideshow_continue_button()
        resume_state = result.get("resume_state")
        if isinstance(resume_state, dict):
            if resume_state.get("live") and not resume_state.get("completed"):
                resume_state = dict(resume_state)
                resume_state["stopped_at"] = datetime.now().astimezone().isoformat()
                resume_state["approximate"] = True
            if was_synchronized and not resume_state.get("completed"):
                final_state = dict(resume_state)
                final_state["active_row"] = final_state.get("media_index")
                if not isinstance(final_state["active_row"], int):
                    final_state["active_row"] = final_state.get("playlist_index")
                self.slideshow_live_state = final_state
                self._apply_slideshow_live_state()
            old_history = list(self.slideshow_resume_history)
            self.slideshow_resume_history = append_slideshow_checkpoint(
                self.slideshow_resume_history,
                resume_state,
            )
            if self.slideshow_resume_history != old_history:
                self._update_slideshow_continue_button()
                if self.save_project_configuration():
                    self.set_status(
                        str(result.get("message", "Slide show closed."))
                        + " Continue checkpoint saved automatically."
                    )
                    self.control_table_sync_enabled = False
                    return
        self.control_table_sync_enabled = False
        self.set_status(str(result.get("message", "Slide show closed.")))

    def _slideshow_command(
        self,
        project_dir,
        control_file_path,
        trackimages_dir,
        resume_position=None,
        state_file=None,
        command_file=None,
    ):
        settings = self.parameters
        initial_style = str(settings["slideshow.transition"]).upper()
        args = [
            str(project_dir),
            "--inputlist",
            str(control_file_path),
            "--trackdir",
            str(trackimages_dir.resolve(strict=False)),
            "--duration",
            str(settings["slideshow.media_duration_seconds"]),
            "--transition-duration-ms",
            str(settings["slideshow.transition_duration_ms"]),
            "--transition",
            initial_style,
            "--adventure-title",
            self._current_project_name() or project_dir.name,
            "--adventure-description",
            self._description_string(),
            "--background-color",
            str(settings["slideshow.background_color"]),
            "--font-color",
            str(settings["slideshow.font_color"]),
            "--header-shadow-color",
            str(settings["slideshow.header_shadow_color"]),
            "--font-size",
            str(settings["slideshow.font_size"]),
            "--font-family",
            str(settings["slideshow.font_family"]),
            "--font-style",
            str(settings["slideshow.font_style"]),
            "--dot-color",
            str(settings["slideshow.marker_color"]),
            "--dot-size",
            str(settings["slideshow.marker_radius"]),
            "--arrow-length",
            str(settings["slideshow.arrow_scale"]),
            "--gpx-overlay",
            str(settings["trackmaps.gpx_overlay"]),
            "--media-overlay",
            str(settings["trackmaps.media_overlay"]),
            "--route-color",
            str(settings["trackmaps.route_color"]),
            "--route-width",
            str(settings["trackmaps.route_width"]),
            "--endpoint-color",
            str(settings["trackmaps.endpoint_color"]),
            "--endpoint-size",
            str(settings["trackmaps.endpoint_size"]),
            "--media-point-color",
            str(settings["trackmaps.media_point_color"]),
            "--media-point-size",
            str(2.0 * float(settings["slideshow.marker_radius"])),
            "--dynamic-map-header",
            "on" if settings["trackmaps.dynamic_header"] else "off",
            "--map-header-color",
            str(settings["trackmaps.title_color"]),
            "--map-header-font-factor",
            str(settings["trackmaps.font_factor"]),
            "--track-title",
            str(settings["trackmaps.track_title"]),
            "--remove-track-name-prefix",
            str(settings["slideshow.remove_name_prefix"]),
            "--title-number",
            str(settings["slideshow.title_number"]),
            "--title-number-format",
            str(settings["slideshow.title_number_format"]),
            "--include-hidden-tracks" if settings["slideshow.include_hidden_tracks"] else "--no-include-hidden-tracks",
            "--clock",
            "on" if settings["slideshow.clock"] else "off",
            "--header-mode",
            str(settings["slideshow.header_mode"]),
            "--map-header",
            "on" if settings["slideshow.map_header_enabled"] else "off",
            "--speedometer",
            normalize_speedometer_mode(settings["slideshow.speedometer"]),
            "--weather",
            "on" if settings["slideshow.weather"] else "off",
            "--weather-condition-icon",
            "on" if settings["slideshow.weather_condition_icon"] else "off",
            "--weather-primary",
            str(settings["slideshow.weather_primary"]),
            "--weather-secondary",
            str(settings["slideshow.weather_secondary"]),
            "--header-stage-name",
            "on" if settings["slideshow.header_stage_name"] else "off",
            "--header-stage-name-style", settings["slideshow.header_stage_name_style"],
            "--header-stage-statistics-style", settings["slideshow.header_stage_statistics_style"],
            "--header-location-style", settings["slideshow.header_location_style"],
            "--header-track-details",
            "on" if settings["slideshow.header_track_details"] else "off",
            "--header-place-name",
            "on" if settings["slideshow.header_place_name"] else "off",
            "--header-track-stats",
            "on" if settings["slideshow.header_track_stats"] else "off",
            "--header-background",
            str(settings["slideshow.header_background"]),
            "--collage-size-range",
            str(settings["slideshow.collage_size_range"]),
            "--collage-max-images",
            str(settings["slideshow.collage_max_images"]),
            "--time-lapse-duration",
            str(settings["timelapse.stage_duration_seconds"]),
            "--time-lapse-media-min-fraction",
            str(settings["timelapse.media_min_fraction"]),
            (
                "--time-lapse-adaptive-media-overlap"
                if settings["timelapse.adaptive_media_overlap"]
                else "--no-time-lapse-adaptive-media-overlap"
            ),
            "--time-lapse-marker",
            str(settings["timelapse.marker_style"]),
            "--time-lapse-marker-source",
            str(settings["timelapse.marker_source"]),
            "--track-type-colors",
            json.dumps(dict(type_color_palette(settings))),
            "--audio-crossfade-seconds",
            str(settings["audio.crossfade_seconds"]),
            "--music-volume-percent",
            str(settings["audio.music_volume_percent"]),
            "--video-volume-percent",
            str(settings["audio.video_volume_percent"]),
            "--narration-volume-percent",
            str(settings["audio.narration_volume_percent"]),
            "--narration-music-behavior",
            str(settings["audio.narration_music_behavior"]),
            "--narration-music-reduction-percent",
            str(settings["audio.narration_music_reduction_percent"]),
            "--narration-video-reduction-percent",
            str(settings["audio.narration_video_reduction_percent"]),
            "--narration-transition-seconds",
            str(settings["audio.narration_transition_seconds"]),
            "--video-normalization-target-lufs",
            str(settings["audio.video_normalization_target_lufs"]),
            "--video-normalization-max-boost-db",
            str(settings["audio.video_normalization_max_boost_db"]),
            "--video-normalization-true-peak-db",
            str(settings["audio.video_normalization_true_peak_db"]),
        ]
        if not settings["slideshow.elevation_profile"]:
            args.append("--no-elevation-profile")
        if not settings["slideshow.dual_screen_route_tracking"]:
            args.append("--no-dual-screen-route-tracking")
        if not settings["audio.use_normalized_videos"]:
            args.append("--no-normalized-videos")
        if self.title_image is not None and Path(self.title_image).is_file():
            args.extend(
                [
                    "--adventure-title-image",
                    str(Path(self.title_image).resolve(strict=False)),
                ]
            )
        if settings.get("audio.enabled", False) and self.music_source is not None:
            args.extend(["--music", str(Path(self.music_source).resolve(strict=False))])
        if settings.get("audio.enabled", False):
            playlist_path = self.music_playlist
            if playlist_path is None or not Path(playlist_path).is_file():
                playlist_path = self._preferred_music_playlist(self.music_source)
            if playlist_path is not None and Path(playlist_path).is_file():
                args.extend(["--music-playlist", str(Path(playlist_path).resolve(strict=False))])
            narration_dir = self._ensure_project_narration_directory(show_errors=False)
            if narration_dir is not None:
                args.extend(["--narration", str(Path(narration_dir).resolve(strict=False))])
                narration_playlist = self.narration_playlist or self._preferred_narration_playlist()
                if narration_playlist is not None and Path(narration_playlist).is_file():
                    args.extend(["--narration-playlist", str(Path(narration_playlist).resolve(strict=False))])
        if not settings["timelapse.overview_as_media"]:
            args.append("--time-lapse-overview-fullscreen")
        if not settings["timelapse.overview_on_stage_map_dual"]:
            args.append("--no-time-lapse-overview-on-stage-map-dual")
        if settings["slideshow.track_map_before_media"]:
            args.append("--track-map-before-media")
        window_mode = settings["slideshow.window_mode"]
        if settings["slideshow.join_windows"]:
            args.extend(["--mapwindow", "--join-windows"])
        elif window_mode == "multiple":
            args.append("--mapwindow")
        elif window_mode == "single":
            args.append("--no-mapwindow")
        if settings["slideshow.display_swap"]:
            args.append("--switch-display")
        args.extend(
            ["--end-behavior", str(settings["slideshow.end_behavior"])]
        )
        if settings["slideshow.manual_start"]:
            args.append("--keypressed")
        fullscreen_mode = settings["slideshow.fullscreen"]
        if fullscreen_mode == "on":
            args.append("--fullscreen")
        elif fullscreen_mode == "off":
            args.append("--no-fullscreen")
        if state_file is not None:
            args.extend(["--state-file", str(state_file)])
        if command_file is not None:
            args.extend(["--command-file", str(command_file)])
        if isinstance(resume_position, dict):
            args.extend(["--resume-index", str(int(resume_position["playlist_index"]))])
            if resume_position.get("track_start"):
                args.extend(["--resume-track-start", json.dumps(resume_position["track_start"], separators=(",", ":"))])
            progress = resume_position.get("time_lapse_progress")
            if isinstance(progress, (int, float)):
                args.extend(["--resume-progress", str(max(0.0, min(1.0, float(progress))))])
            media_index = resume_position.get("media_index")
            if isinstance(media_index, int) and media_index >= 0:
                args.extend(["--resume-media-index", str(media_index)])
            phase = resume_position.get("phase")
            if isinstance(phase, str) and phase:
                args.extend(["--resume-phase", phase])
            audio_state = resume_position.get("audio")
            if isinstance(audio_state, dict):
                args.extend(
                    [
                        "--resume-audio-state",
                        json.dumps(audio_state, ensure_ascii=False, separators=(",", ":")),
                    ]
                )
            narration_state = resume_position.get("narration")
            if isinstance(narration_state, dict):
                args.extend(
                    [
                        "--resume-narration-state",
                        json.dumps(narration_state, ensure_ascii=False, separators=(",", ":")),
                    ]
                )
            control_state = resume_position.get("control")
            if isinstance(control_state, dict):
                args.extend(
                    [
                        "--resume-control-state",
                        json.dumps(control_state, separators=(",", ":")),
                    ]
                )
        if getattr(sys, "frozen", False):
            executable = self._bundled_slideshow_executable()
            if executable is None:
                raise RuntimeError("Bundled GPSTrackShow executable was not found.")
            return [str(executable), *args]
        return [sys.executable, str(self.base_dir / "GPSTrackShow.py"), *args]

    def _bundled_slideshow_executable(self):
        candidates = []
        executable_path = Path(sys.executable).resolve()
        candidates.append(executable_path.parent / "GPSTrackShow")
        bundle_contents = executable_path.parent.parent
        candidates.append(bundle_contents / "Resources" / "GPSTrackShow" / "GPSTrackShow")
        candidates.append(bundle_contents / "Frameworks" / "GPSTrackShow" / "GPSTrackShow")
        candidates.append(bundle_contents / "Resources" / "GPSTrackShow")
        candidates.append(bundle_contents / "Frameworks" / "GPSTrackShow")
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "GPSTrackShow" / "GPSTrackShow")
            candidates.append(Path(meipass) / "GPSTrackShow")
        for candidate in candidates:
            if candidate.exists():
                return candidate
        return None

    @objc.IBAction
    def importMediaFiles_(self, _sender):
        self._begin_media_import(prepare_existing_on_cancel=False)

    def _begin_media_import(self, *, prepare_existing_on_cancel):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            show_alert("Please choose a project directory first.")
            return
        if self.media_import_panel is not None:
            self.media_import_panel.makeKeyAndOrderFront_(None)
            return
        panel = NSOpenPanel.openPanel()
        panel.setCanChooseFiles_(True)
        panel.setCanChooseDirectories_(True)
        panel.setAllowsMultipleSelection_(True)
        panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(self.last_picture_import_directory or project_dir)))
        self.media_import_panel = panel
        self.media_import_prepare_existing_on_cancel = bool(prepare_existing_on_cancel)
        self.workflow_assistant_bubble.setHidden_(True)

        def completion_handler(response):
            self.mediaImportPanelFinished_(int(response))

        self.media_import_completion_handler = completion_handler
        panel.beginSheetModalForWindow_completionHandler_(
            self.window,
            completion_handler,
        )

    def mediaImportPanelFinished_(self, response):
        if getattr(self, "lifecycle_retired", False):
            return
        panel = self.media_import_panel
        prepare_existing = self.media_import_prepare_existing_on_cancel
        self.media_import_panel = None
        self.media_import_completion_handler = None
        self.media_import_prepare_existing_on_cancel = False
        if panel is not None and int(response) == int(NSModalResponseOK):
            urls = panel.URLs()
            paths = [
                Path(str(url.path())).resolve()
                for url in (urls or [])
                if url is not None
            ]
            if paths:
                self.last_picture_import_directory = paths[0].parent if paths[0].is_file() else paths[0]
                self._import_media_files(paths, images_only=False, force_jpeg=False)
                return
        self.set_status("Media import cancelled.")
        if prepare_existing:
            self._start_automatic_media_metadata()
        else:
            self.refresh_section_status_indicators()

    def _plot_viewer_help_text(self):
        return (
            "Left or Up: previous image\n"
            "Right or Down: next image\n"
            "h: toggle this help\n"
            "q: hide the plot window"
        )

    def _ensure_plot_viewer(self, title):
        if self.plot_viewer_window is not None:
            self.plot_viewer_window.setTitle_(title)
            return
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(160.0, 100.0, 1280.0, 860.0),
            NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskResizable | NSWindowStyleMaskMiniaturizable,
            NSBackingStoreBuffered,
            False,
        )
        window.setTitle_(title)
        window.setContentAspectRatio_(NSMakeSize(1920.0, 1080.0 + PLOT_VIEWER_CAPTION_HEIGHT))
        content = GPSTrackShowGUIPlotViewerView.alloc().initWithController_(self)
        content.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        window.setContentView_(content)

        image_view = NSImageView.alloc().initWithFrame_(NSMakeRect(0.0, 32.0, 1280.0, 828.0))
        image_view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        image_view.setImageScaling_(NSImageScaleProportionallyUpOrDown)
        content.addSubview_(image_view)

        caption = self._make_status_label("")
        caption.setFrame_(NSMakeRect(0.0, 0.0, 1280.0, 32.0))
        caption.setAutoresizingMask_(NSViewWidthSizable)
        content.addSubview_(caption)

        help_scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(24.0, 24.0, 360.0, 120.0))
        help_scroll.setHasVerticalScroller_(False)
        help_scroll.setHasHorizontalScroller_(False)
        help_scroll.setBorderType_(1)
        help_scroll.setAutoresizingMask_(0)
        help_text = NSTextView.alloc().initWithFrame_(help_scroll.bounds())
        help_text.setEditable_(False)
        help_text.setSelectable_(False)
        help_text.setRichText_(False)
        help_text.setDrawsBackground_(True)
        help_text.setBackgroundColor_(NSColor.colorWithCalibratedWhite_alpha_(0.0, 0.72))
        help_text.setTextColor_(NSColor.whiteColor())
        help_text.setFont_(NSFont.systemFontOfSize_(14.0))
        help_text.setString_(self._plot_viewer_help_text())
        help_scroll.setDocumentView_(help_text)
        help_scroll.setHidden_(True)
        content.addSubview_(help_scroll)

        self.plot_viewer_window = window
        self.plot_viewer_view = content
        self.plot_viewer_image_view = image_view
        self.plot_viewer_caption = caption
        self.plot_viewer_help_view = help_scroll
        self.plot_viewer_delegate = GPSTrackShowGUIPlotViewerWindowDelegate.alloc().initWithController_(self)
        self.plot_viewer_window.setDelegate_(self.plot_viewer_delegate)

    def _release_plot_viewer_references(self, closed_window=None):
        if closed_window is not None and self.plot_viewer_window is not None and closed_window != self.plot_viewer_window:
            return
        self.plot_viewer_window = None
        self.plot_viewer_view = None
        self.plot_viewer_image_view = None
        self.plot_viewer_caption = None
        self.plot_viewer_help_view = None
        self.plot_viewer_paths = []
        self.plot_viewer_index = 0
        self.plot_viewer_delegate = None
        self.plot_viewer_closing = False

    def plotViewerWindowWillClose_(self, window):
        self._release_plot_viewer_references(window)

    def requestHidePlotViewer_(self, _sender):
        self.hide_plot_viewer()

    def requestClosePlotViewer_(self, _sender):
        self.close_plot_viewer()

    def hide_plot_viewer(self):
        window = self.plot_viewer_window
        if window is None:
            return
        if self.plot_viewer_help_view is not None:
            self.plot_viewer_help_view.setHidden_(True)
        window.orderOut_(None)

    def close_plot_viewer(self):
        window = self.plot_viewer_window
        if window is None:
            self._release_plot_viewer_references()
            return
        if self.plot_viewer_closing:
            return
        self.plot_viewer_closing = True
        window.performClose_(None)

    def _display_plot_viewer_index(self):
        if self.plot_viewer_window is None or self.plot_viewer_image_view is None or not self.plot_viewer_paths:
            return
        self.plot_viewer_index = max(0, min(self.plot_viewer_index, len(self.plot_viewer_paths) - 1))
        image_path = self.plot_viewer_paths[self.plot_viewer_index]
        image = NSImage.alloc().initWithContentsOfFile_(str(image_path))
        metadata = self._plot_metadata_for_image(image_path)
        if image is not None and isinstance(metadata, dict) and metadata.get("background_only"):
            from GPSTrackShow import draw_dynamic_map_overlay, parse_color_option

            overlay_config = argparse.Namespace(
                gpx_overlay_mode=str(self.parameters["trackmaps.gpx_overlay"]),
                media_overlay_mode=str(self.parameters["trackmaps.media_overlay"]),
                route_color=parse_color_option(self.parameters["trackmaps.route_color"], "route color"),
                track_type_colors=type_color_palette(self.parameters),
                route_width=float(self.parameters["trackmaps.route_width"]),
                endpoint_color=parse_color_option(self.parameters["trackmaps.endpoint_color"], "endpoint color"),
                endpoint_size=float(self.parameters["trackmaps.endpoint_size"]),
                media_point_color=parse_color_option(self.parameters["trackmaps.media_point_color"], "media point color"),
                media_point_size=2.0 * float(self.parameters["slideshow.marker_radius"]),
                dynamic_map_header=bool(self.parameters["trackmaps.dynamic_header"]),
                font_size=max(8, int(14 * float(self.parameters["trackmaps.font_factor"]))),
                map_header_color=parse_color_option(self.parameters["trackmaps.title_color"], "map header color"),
                map_header_font_factor=float(self.parameters["trackmaps.font_factor"]),
                track_title_mode=str(self.parameters["trackmaps.track_title"]),
                track_name_prefix=str(self.parameters["slideshow.remove_name_prefix"]),
            )
            image = draw_dynamic_map_overlay(image, metadata, overlay_config)
        if image is not None:
            image_size = image.size()
            if image_size.width > 0 and image_size.height > 0:
                self.plot_viewer_window.setContentAspectRatio_(
                    NSMakeSize(image_size.width, image_size.height + PLOT_VIEWER_CAPTION_HEIGHT)
                )
        self.plot_viewer_image_view.setImage_(image)
        if self.plot_viewer_caption is not None:
            self.plot_viewer_caption.setStringValue_(
                f"{self.plot_viewer_index + 1}/{len(self.plot_viewer_paths)}  {image_path.name}"
            )
        self.plot_viewer_window.makeKeyAndOrderFront_(None)
        self.plot_viewer_window.makeFirstResponder_(self.plot_viewer_view)
        NSApp().activateIgnoringOtherApps_(True)

    def show_plot_viewer(self, image_paths, title, start_index=0):
        paths = [Path(path).resolve(strict=False) for path in image_paths if Path(path).exists()]
        if not paths:
            show_alert("No plot images available.")
            return
        self._ensure_plot_viewer(title)
        self.plot_viewer_window.setTitle_(title)
        self.plot_viewer_paths = paths
        self.plot_viewer_index = max(0, min(int(start_index), len(paths) - 1))
        if self.plot_viewer_help_view is not None:
            self.plot_viewer_help_view.setHidden_(True)
        self._display_plot_viewer_index()

    def toggle_plot_help(self):
        if self.plot_viewer_help_view is None:
            return
        self.plot_viewer_help_view.setHidden_(not bool(self.plot_viewer_help_view.isHidden()))

    def show_previous_plot(self):
        if not self.plot_viewer_paths:
            return
        self.plot_viewer_index = (self.plot_viewer_index - 1) % len(self.plot_viewer_paths)
        self._display_plot_viewer_index()

    def show_next_plot(self):
        if not self.plot_viewer_paths:
            return
        self.plot_viewer_index = (self.plot_viewer_index + 1) % len(self.plot_viewer_paths)
        self._display_plot_viewer_index()

    def _validate_plot_request(self):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            show_alert("Please choose a project directory first.")
            return None
        project_name = self._current_project_name()
        if not project_name:
            show_alert("Please set the project name first.")
            return None
        gpx_path = self._current_single_gpx_path()
        if gpx_path is None:
            show_alert("Please select exactly one GPX file first.")
            return None
        if not gpx_path.exists():
            show_alert("The selected GPX file does not exist.", str(gpx_path))
            return None
        trackimages_dir = self._track_images_dir()
        if trackimages_dir is None:
            show_alert("Please choose a project directory first.")
            return None
        trackimages_dir.mkdir(parents=True, exist_ok=True)
        return project_name, gpx_path, trackimages_dir

    def _uses_media_only_maps(self):
        route_source = str(self.parameters.get("trackmaps.route_source", "automatic"))
        gpx_path = self._current_single_gpx_path()
        return route_source == "media" or (
            route_source == "automatic"
            and (gpx_path is None or not gpx_path.is_file())
        )

    def _media_only_plot_context(self):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        control_path = self._control_file_path()
        output_dir = self._track_images_dir()
        if project_dir is None or control_path is None or output_dir is None:
            return None
        plan = self._project_map_plan()
        if plan is None:
            return None
        specs = plan.media_map_specs
        points = plan.overview_points
        if not specs or not points:
            return None
        output_dir.mkdir(parents=True, exist_ok=True)
        overview_name = plan.overview_name or f"{self.track_map_base or self._current_project_name()}.png"
        items = []
        for number, spec in enumerate(specs, start=1):
            stale_variants = []
            for layout in ("standard", "time-lapse"):
                output_path = output_dir / media_map_output_filename(spec["filename"], layout)
                metadata = self._plot_metadata_for_image(output_path) if output_path.is_file() else None
                if (
                    not output_path.is_file()
                    or not self._metadata_parameters_are_current(
                        metadata,
                        self._track_map_parameter_signature(layout),
                        layout,
                    )
                    or not isinstance(metadata, dict)
                    or not media_map_metadata_matches_coordinates(
                        metadata,
                        spec["date"],
                        spec["coordinates"],
                    )
                ):
                    stale_variants.append(layout)
            items.append(
                {
                    **spec,
                    "selection_number": number,
                    "output_image": str(output_dir / spec["filename"]),
                    "needs_update": bool(stale_variants),
                    "stale_variants": stale_variants,
                }
            )
        overview_path = output_dir / overview_name
        overview_metadata = self._plot_metadata_for_image(overview_path) if overview_path.is_file() else None
        overview_fingerprint = media_overview_fingerprint(
            [(point["lat"], point["lon"]) for point in points]
        )
        overview_needs_update = (
            not overview_path.is_file()
            or not isinstance(overview_metadata, dict)
            or str(overview_metadata.get("media_fingerprint", "")) != overview_fingerprint
            or not self._metadata_parameters_are_current(
                overview_metadata,
                self._track_map_parameter_signature("overview"),
                "overview",
            )
        )
        return {
            "project_dir": project_dir,
            "control_path": control_path,
            "output_dir": str(output_dir),
            "overview_path": str(overview_path),
            "overview_needs_update": overview_needs_update,
            "media_points": points,
            "media_map_items": items,
            "map_plan": plan,
            "tracks": [],
        }

    def _start_media_only_plot_creation(
        self, context, selected_numbers, *, map_cache_only=False
    ):
        selected = set(range(0, len(context["media_map_items"]) + 1)) if selected_numbers == "all" else {
            int(number) for number in selected_numbers
        }
        options = self._media_map_options()
        options["map_cache_only"] = bool(map_cache_only)
        options.update(
            {
                "map_layouts": ("standard", "time-lapse"),
                "only_missing_or_stale": False,
                "adventure_render_parameters_by_layout": {
                    "standard": self._track_map_parameter_signature("standard"),
                    "time-lapse": self._track_map_parameter_signature("time-lapse"),
                },
            }
        )
        project_name = self._current_project_name()
        output_dir = Path(context["output_dir"])
        control_path = Path(context["control_path"])
        self._cleanup_obsolete_media_map_files(
            context.get("map_plan"),
            output_dir,
        )
        cancel_event = threading.Event()
        self.plot_cancel_event = cancel_event
        self.geolocations_cancel_event = cancel_event
        self.geolocations_mode = "manual_maps"
        self._prepare_geolocations_window("Map Generation")
        output_writer = GeoLocationsOutputWriter(self)
        self.plot_creation_image_paths = []
        self.gpx_cancel_plots_button.setHidden_(False)
        self.gpx_cancel_plots_button.setEnabled_(True)
        output_total = int(0 in selected) + 2 * len([number for number in selected if number != 0])
        self.set_progress(0.0, max(1, output_total))

        def run_task():
            created = 0
            try:
                if 0 in selected:
                    points = context["media_points"]
                    output_writer.write(
                        f"Creating media Tour Overview: {Path(context['overview_path']).name}\n"
                    )
                    render_media_overview_map(
                        [(point["lat"], point["lon"]) for point in points],
                        context["overview_path"],
                        media_points=points,
                        header=project_name,
                        zoom_level=int(options["zoom_level"]),
                        image_size=tuple(options["image_size"]),
                        font_factor=float(options["font_factor"]),
                        background_color=str(options["background_color"]),
                        title_color=str(options["title_color"]),
                        map_provider=str(options["map_provider"]),
                        geoapify_style=str(options.get("geoapify_style", "osm-bright")),
                        map_credential_id=str(options["map_credential_id"]),
                        custom_map_url=str(options["custom_map_url"]),
                        custom_map_attribution=str(options["custom_map_attribution"]),
                        maximum_map_zoom=int(options["maximum_map_zoom"]),
                        map_request_timeout_seconds=float(options["map_request_timeout_seconds"]),
                        map_cache_only=bool(options.get("map_cache_only", False)),
                        adventure_render_parameters=self._track_map_parameter_signature("overview"),
                    )
                    created += 1
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "plotImageCreated:", (str(context["overview_path"]), "Media overview"), True
                    )
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "setProgressFromWorker:", (float(created), float(max(1, output_total))), True
                    )
                for item in context["media_map_items"]:
                    if cancel_event.is_set():
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "plotCreationFinished:", ("cancelled", created, str(output_dir)), False
                        )
                        return
                    if int(item["selection_number"]) not in selected:
                        continue
                    rendered = render_media_map_specs(
                        [item],
                        control_path,
                        options,
                        output_writer=output_writer,
                    )
                    created += len(rendered)
                    for path in rendered:
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "plotImageCreated:", (str(path), f"Media stage {item['date']}"), True
                        )
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "setProgressFromWorker:", (float(created), float(max(1, output_total))), True
                    )
            except GeoLocationsCancelled:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "plotCreationFinished:", ("cancelled", created, str(output_dir)), False
                )
                return
            except TileCacheMissError as exc:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "plotCreationFinished:",
                    (f"cache-miss:{exc}", created, str(output_dir)),
                    False,
                )
                return
            except Exception as exc:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "plotCreationFinished:", (f"error:{exc}", created, str(output_dir)), False
                )
                return
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "plotCreationFinished:", ("success", created, str(output_dir)), False
            )

        self.plot_creation_thread = threading.Thread(target=run_task, name="make-media-maps", daemon=True)
        self.geolocations_thread = self.plot_creation_thread
        self.plot_creation_thread.start()
        self.refresh_workflow_assistant()

    def _track_plot_selection_rows(self, plot_context, update_numbers=None):
        update_numbers = set(update_numbers or [])
        overview_name = "Overview plot"
        if 0 in update_numbers:
            overview_name = f"* {overview_name}"
        rows = [{"nr": "0", "name": overview_name, "date": ""}]
        for track in plot_context.get("tracks", []):
            try:
                track_number = int(track.get("table_number", 0))
            except (TypeError, ValueError):
                track_number = 0
            track_time = track.get("time")
            if track_time is None:
                date_text = ""
            else:
                try:
                    date_text = local_datetime_text(track_time)
                except Exception:
                    date_text = str(track_time)
            track_name = str(track.get("name", ""))
            if track_number in update_numbers:
                track_name = f"* {track_name}"
            rows.append({
                "nr": str(track.get("table_number", "")),
                "name": track_name,
                "date": date_text,
            })
        for item in plot_context.get("media_map_items", []):
            number = int(item["selection_number"])
            name = ("Stage " + str(item["all_members"][0].get("stage_number") or "unassigned")
                    + " - " + ", ".join(str(row.get("track_id") or row["internal_id"]) for row in item["all_members"])
                    if item.get("map_plan_kind") == "stage" else "Media locations")
            if number in update_numbers:
                name = f"* {name}"
            media_day = item.get("date")
            date_text = media_day.strftime("%d.%m.%Y") if hasattr(media_day, "strftime") else str(media_day or "")
            rows.append({"nr": str(number), "name": name, "date": date_text})
        return rows

    def _parse_plot_selection_text(self, range_text):
        text = str(range_text or "").strip()
        if not text:
            return []
        if text.lower() == "all":
            return [int(row["nr"]) for row in self.plot_selection_rows]
        numbers = set()
        max_number = max(int(row["nr"]) for row in self.plot_selection_rows)
        for part in [item.strip() for item in text.split(",")]:
            if not part:
                raise ValueError("Range contains an empty item.")
            if re.fullmatch(r"\d+", part):
                start = end = int(part)
            else:
                match = re.fullmatch(r"(\d+)-(\d+)", part)
                if not match:
                    raise ValueError("Use numbers, commas, and ranges like 0,1,3-6.")
                start = int(match.group(1))
                end = int(match.group(2))
                if start > end:
                    raise ValueError("Ranges must use ascending order.")
            for number in range(start, end + 1):
                if 0 <= number <= max_number:
                    numbers.add(number)
        return sorted(numbers)

    def _format_plot_selection_numbers(self, numbers):
        ordered = sorted({int(number) for number in numbers})
        if not ordered:
            return ""
        ranges = []
        start = previous = ordered[0]
        for number in ordered[1:]:
            if number == previous + 1:
                previous = number
                continue
            ranges.append(str(start) if start == previous else f"{start}-{previous}")
            start = previous = number
        ranges.append(str(start) if start == previous else f"{start}-{previous}")
        return ",".join(ranges)

    def _selected_plot_table_numbers(self):
        if self.plot_selection_table is None:
            return []
        selected = self.plot_selection_table.selectedRowIndexes()
        numbers = []
        for index, row in enumerate(self.plot_selection_rows):
            if selected.containsIndex_(index):
                try:
                    numbers.append(int(row["nr"]))
                except (TypeError, ValueError):
                    pass
        return numbers

    def plotSelectionTableSelectionDidChange_(self, notification):
        if self.plot_selection_table is None or notification.object() != self.plot_selection_table:
            return
        numbers = self._selected_plot_table_numbers()
        if not numbers:
            return
        if self.plot_selection_all_checkbox is not None:
            self.plot_selection_all_checkbox.setState_(0)
        if self.plot_selection_range_field is not None:
            self.plot_selection_range_field.setEnabled_(True)
            self.plot_selection_range_field.setStringValue_(self._format_plot_selection_numbers(numbers))

    def _cleanup_plot_selection_window(self):
        if self.plot_selection_analysis_cancel_event is not None:
            self.plot_selection_analysis_cancel_event.set()
        self.plot_selection_analysis_token += 1
        if self.plot_selection_window is not None:
            self.plot_selection_window.setDelegate_(None)
            self.plot_selection_window.orderOut_(None)
        self.plot_selection_window = None
        self.plot_selection_table = None
        self.plot_selection_data_source = None
        self.plot_selection_range_field = None
        self.plot_selection_all_checkbox = None
        self.plot_selection_create_button = None
        self.plot_selection_accept_button = None
        self.plot_selection_progress = None
        self.plot_selection_status_label = None
        self.plot_selection_report_label = None
        self.plot_selection_analysis_cancel_event = None

    def _select_plot_table_numbers(self, numbers):
        if self.plot_selection_table is None:
            return
        wanted = {int(number) for number in numbers}
        clean_indexes = []
        for index, row in enumerate(self.plot_selection_rows):
            try:
                number = int(row["nr"])
            except (TypeError, ValueError):
                continue
            if number in wanted:
                clean_indexes.append(index)
        if not clean_indexes:
            return
        selection = NSIndexSet.indexSetWithIndexesInRange_((clean_indexes[0], 1))
        mutable_selection = selection.mutableCopy()
        for index in clean_indexes[1:]:
            mutable_selection.addIndex_(index)
        self.plot_selection_table.selectRowIndexes_byExtendingSelection_(mutable_selection, False)

    def choose_plot_tracks(
        self,
        plot_context,
        default_numbers=None,
        default_all=True,
        action_title="Generate",
        *,
        analysis_loader=None,
        preselected_numbers=None,
    ):
        self._cleanup_plot_selection_window()
        self.plot_selection_result = None
        self.plot_selection_analysis_error = None
        self.plot_selection_context = plot_context
        default_numbers = sorted({int(number) for number in (default_numbers or [])})
        self.plot_selection_rows = (
            self._track_plot_selection_rows(plot_context, default_numbers)
            if plot_context is not None
            else []
        )
        if analysis_loader is None and not self.plot_selection_rows:
            show_alert("No tracks are available for plotting.")
            return None

        analyzing = analysis_loader is not None
        visible_rows = min(10, max(3, len(self.plot_selection_rows) or 10))
        table_height = visible_rows * 24.0 + 26.0
        window_height = table_height + 236.0
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(260.0, 220.0, 720.0, window_height),
            NSWindowStyleMaskTitled | NSWindowStyleMaskClosable,
            NSBackingStoreBuffered,
            False,
        )
        window.setTitle_("Generate and Update Maps")
        window.setDelegate_(self.plot_selection_window_delegate)
        content = window.contentView()

        all_checkbox = self._make_checkbox("Generate all maps", "plotSelectionAllChanged:")
        all_checkbox.setState_(0 if default_numbers or not default_all else NSControlStateValueOn)
        all_checkbox.setFrame_(NSMakeRect(16.0, window_height - 42.0, 220.0, FIELD_HEIGHT))
        content.addSubview_(all_checkbox)

        range_label = self._make_label("Range")
        range_label.setFrame_(NSMakeRect(250.0, window_height - 36.0, 48.0, 18.0))
        content.addSubview_(range_label)
        range_field = self._make_text_field("e.g. 0,1,2,3-6,8")
        range_field.setFrame_(NSMakeRect(304.0, window_height - 42.0, 220.0, FIELD_HEIGHT))
        range_field.setEnabled_(bool(default_numbers) or not default_all)
        if default_numbers:
            range_field.setStringValue_(self._format_plot_selection_numbers(default_numbers))
        content.addSubview_(range_field)

        hint = self._make_label("Rows marked with * need update.", size=12.0)
        hint.setFrame_(NSMakeRect(16.0, window_height - 70.0, 420.0, 22.0))
        content.addSubview_(hint)

        analysis_status = self._make_label(
            "Preparing map analysis..." if analyzing else "Analysis complete.", size=12.0
        )
        analysis_status.setFrame_(NSMakeRect(16.0, window_height - 98.0, 688.0, 20.0))
        content.addSubview_(analysis_status)

        analysis_progress = NSProgressIndicator.alloc().initWithFrame_(
            NSMakeRect(16.0, window_height - 120.0, 688.0, 14.0)
        )
        analysis_progress.setIndeterminate_(False)
        analysis_progress.setMinValue_(0.0)
        analysis_progress.setMaxValue_(1.0)
        analysis_progress.setDoubleValue_(0.0 if analyzing else 1.0)
        content.addSubview_(analysis_progress)

        analysis_report = self._make_label("", size=11.0)
        analysis_report.setFrame_(NSMakeRect(16.0, window_height - 148.0, 688.0, 20.0))
        content.addSubview_(analysis_report)

        scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(16.0, 62.0, 688.0, table_height))
        scroll.setHasVerticalScroller_(True)
        scroll.setHasHorizontalScroller_(True)
        table = NSTableView.alloc().initWithFrame_(scroll.bounds())
        table.setAllowsMultipleSelection_(True)
        table.setUsesAlternatingRowBackgroundColors_(True)
        columns = [("nr", "Nr", 54.0), ("name", "Track name", 430.0), ("date", "Date", 180.0)]
        for identifier, title, col_width in columns:
            column = NSTableColumn.alloc().initWithIdentifier_(nsstring(identifier))
            column.setWidth_(col_width)
            column.headerCell().setStringValue_(title)
            table.addTableColumn_(column)
        data_source = GPSTrackShowGUITableDataSource.alloc().init()
        data_source.setRows_columns_(self.plot_selection_rows, [item[0] for item in columns])
        data_source.setController_(self)
        table.setDataSource_(data_source)
        table.setDelegate_(data_source)
        scroll.setDocumentView_(table)
        content.addSubview_(scroll)

        create_button = self._make_button(action_title, "plotSelectionCreate:")
        accept_button = self._make_button(
            "Mark Selected Up to Date", "plotSelectionAcceptCurrent:"
        )
        cancel_button = self._make_button("Cancel", "plotSelectionCancel:")
        accept_button.setFrame_(NSMakeRect(190.0, 18.0, 205.0, FIELD_HEIGHT))
        create_button.setFrame_(NSMakeRect(414.0, 18.0, 170.0, FIELD_HEIGHT))
        cancel_button.setFrame_(NSMakeRect(604.0, 18.0, 100.0, FIELD_HEIGHT))
        content.addSubview_(accept_button)
        content.addSubview_(create_button)
        content.addSubview_(cancel_button)

        self.plot_selection_window = window
        self.plot_selection_table = table
        self.plot_selection_data_source = data_source
        self.plot_selection_range_field = range_field
        self.plot_selection_all_checkbox = all_checkbox
        self.plot_selection_create_button = create_button
        self.plot_selection_accept_button = accept_button
        self.plot_selection_progress = analysis_progress
        self.plot_selection_status_label = analysis_status
        self.plot_selection_report_label = analysis_report

        if analyzing:
            all_checkbox.setEnabled_(False)
            range_field.setEnabled_(False)
            table.setEnabled_(False)
            create_button.setEnabled_(False)
            accept_button.setEnabled_(False)

        window.makeKeyAndOrderFront_(None)
        if not analyzing:
            selected_defaults = default_numbers if preselected_numbers is None else preselected_numbers
            if selected_defaults:
                self._select_plot_table_numbers(selected_defaults)
        else:
            cancel_event = threading.Event()
            self.plot_selection_analysis_cancel_event = cancel_event
            self.plot_selection_analysis_token += 1
            token = self.plot_selection_analysis_token

            def report_progress(current, total, label):
                if cancel_event.is_set():
                    raise RuntimeError("Map analysis cancelled")
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "plotSelectionAnalysisProgress:",
                    (token, int(current), int(total), str(label)),
                    False,
                )

            def run_analysis():
                try:
                    payload = analysis_loader(report_progress, cancel_event)
                    result = (token, "success", payload)
                except Exception as exc:
                    result = (token, "cancelled" if cancel_event.is_set() else "error", str(exc))
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "plotSelectionAnalysisFinished:", result, False
                )

            self.plot_selection_analysis_thread = threading.Thread(
                target=run_analysis,
                name="map-selection-analysis",
                daemon=True,
            )
            self.plot_selection_analysis_thread.start()
        NSApp().runModalForWindow_(window)
        result = self.plot_selection_result
        result_context = self.plot_selection_context
        error = self.plot_selection_analysis_error
        self._cleanup_plot_selection_window()
        if error:
            show_alert("Could not inspect project maps.", error)
        return (result, result_context) if analyzing else result

    def plotSelectionAnalysisProgress_(self, payload):
        if getattr(self, "lifecycle_retired", False):
            return
        token, current, total, label = payload
        if int(token) != self.plot_selection_analysis_token or self.plot_selection_window is None:
            return
        if self.plot_selection_status_label is not None:
            self.plot_selection_status_label.setStringValue_(str(label))
        if self.plot_selection_progress is not None:
            maximum = max(1, int(total))
            self.plot_selection_progress.setMaxValue_(float(maximum))
            self.plot_selection_progress.setDoubleValue_(float(min(int(current), maximum)))

    def plotSelectionAnalysisFinished_(self, payload):
        if getattr(self, "lifecycle_retired", False):
            return
        token, status, result = payload
        if int(token) != self.plot_selection_analysis_token or self.plot_selection_window is None:
            return
        self.plot_selection_analysis_thread = None
        if status != "success":
            if status == "error":
                self.plot_selection_analysis_error = str(result)
            self.plot_selection_result = None
            NSApp().stopModal()
            return
        context = result["context"]
        defaults = sorted({int(number) for number in result.get("default_numbers", [])})
        self.plot_selection_context = context
        self.plot_selection_rows = self._track_plot_selection_rows(context, defaults)
        if not self.plot_selection_rows:
            self.plot_selection_analysis_error = "No tracks or media stages are available for plotting."
            self.plot_selection_result = None
            NSApp().stopModal()
            return
        self.plot_selection_data_source.setRows_columns_(
            self.plot_selection_rows, ["nr", "name", "date"]
        )
        self.plot_selection_table.reloadData()
        self.plot_selection_table.setEnabled_(True)
        self.plot_selection_all_checkbox.setEnabled_(True)
        self.plot_selection_range_field.setEnabled_(True)
        self.plot_selection_range_field.setStringValue_(
            self._format_plot_selection_numbers(defaults)
        )
        self.plot_selection_create_button.setEnabled_(True)
        self.plot_selection_accept_button.setEnabled_(True)
        if defaults:
            self._select_plot_table_numbers(defaults)
        if self.plot_selection_status_label is not None:
            self.plot_selection_status_label.setStringValue_("Analysis complete")
        if self.plot_selection_progress is not None:
            self.plot_selection_progress.setMaxValue_(1.0)
            self.plot_selection_progress.setDoubleValue_(1.0)
        if self.plot_selection_report_label is not None:
            self.plot_selection_report_label.setStringValue_(str(result.get("report", "")))

    @objc.IBAction
    def plotSelectionAllChanged_(self, _sender):
        if self.plot_selection_range_field is not None and self.plot_selection_all_checkbox is not None:
            use_all = self.plot_selection_all_checkbox.state() == NSControlStateValueOn
            self.plot_selection_range_field.setEnabled_(not use_all)
            if use_all:
                self.plot_selection_range_field.setStringValue_("")

    @objc.IBAction
    def plotSelectionCreate_(self, _sender):
        try:
            self.plot_selection_result = self._requested_plot_selection_numbers()
        except Exception as exc:
            show_alert("Invalid track range.", str(exc))
            return
        NSApp().stopModal()

    def _requested_plot_selection_numbers(self):
        if (
            self.plot_selection_all_checkbox is not None
            and self.plot_selection_all_checkbox.state() == NSControlStateValueOn
        ):
            return "all"
        range_text = (
            str(self.plot_selection_range_field.stringValue()).strip()
            if self.plot_selection_range_field is not None
            else ""
        )
        if range_text:
            return self._parse_plot_selection_text(range_text)
        numbers = self._selected_plot_table_numbers()
        if not numbers:
            raise ValueError(
                "Select map rows or enter a range such as 1,2,3-6,8."
            )
        return numbers

    def _map_acceptance_plan_items(self, context, selected_numbers):
        selected = (
            {int(row["nr"]) for row in self.plot_selection_rows}
            if selected_numbers == "all"
            else {int(number) for number in selected_numbers}
        )
        output_dir = Path(context["output_dir"])
        plans = []
        if 0 in selected:
            plans.append(
                {
                    "number": 0,
                    "kind": "overview",
                    "targets": [
                        (
                            Path(context["overview_path"]),
                            "overview",
                            self._track_map_parameter_signature("overview"),
                        )
                    ],
                }
            )
        tracks = {
            int(track.get("table_number", -1)): track
            for track in context.get("tracks", [])
        }
        media_items = {
            int(item.get("selection_number", -1)): item
            for item in context.get("media_map_items", [])
        }
        for number in sorted(selected - {0}):
            if number in tracks:
                track = tracks[number]
                standard_name = track.get("track_plot_image_filename", "")
                time_lapse_name = track.get(
                    "track_plot_time_lapse_image_filename", ""
                ) or time_lapse_track_map_name(str(standard_name))
                plans.append(
                    {
                        "number": number,
                        "kind": "track",
                        "track": track,
                        "targets": [
                            (
                                output_dir / Path(str(standard_name)).name,
                                "standard",
                                self._track_map_parameter_signature("standard"),
                            ),
                            (
                                output_dir / Path(str(time_lapse_name)).name,
                                "time-lapse",
                                self._track_map_parameter_signature("time-lapse"),
                            ),
                        ],
                    }
                )
            elif number in media_items:
                item = media_items[number]
                standard = Path(item["output_image"])
                plans.append(
                    {
                        "number": number,
                        "kind": "media",
                        "media": item,
                        "targets": [
                            (
                                standard,
                                "standard",
                                self._track_map_parameter_signature("standard"),
                            ),
                            (
                                standard.with_name(
                                    time_lapse_track_map_name(standard.name)
                                ),
                                "time-lapse",
                                self._track_map_parameter_signature("time-lapse"),
                            ),
                        ],
                    }
                )
        return plans

    def _map_acceptance_metadata_reason(self, plan, image_path, variant, metadata, context):
        if not image_path.is_file():
            return "map image is missing"
        if not isinstance(metadata, dict):
            return "map sidecar is missing or invalid"
        if int(metadata.get("map_content_version", 0) or 0) != MAP_CONTENT_VERSION:
            return "map sidecar format is outdated"
        if not self._map_metadata_structure_is_current(metadata, variant):
            return "map geometry metadata is outdated"
        kind = plan["kind"]
        if kind == "track":
            expected = str(plan["track"].get("track_geometry_fingerprint", ""))
            saved = str(metadata.get("track_geometry_fingerprint", ""))
            if not expected or saved != expected:
                return "track geometry changed"
        elif kind == "overview":
            expected = [
                str(value)
                for value in self._track_geometry_fingerprints_by_table_number(
                    context
                ).values()
            ]
            saved = metadata.get("source_track_geometry_fingerprints")
            if not expected or not isinstance(saved, list) or [str(value) for value in saved] != expected:
                return "overview track set changed"
        elif kind == "media":
            item = plan["media"]
            if not project_map_spec_is_current(metadata, item, variant):
                return "stage geometry or media positions changed"
        return ""

    @objc.IBAction
    def plotSelectionAcceptCurrent_(self, _sender):
        try:
            selected = self._requested_plot_selection_numbers()
        except Exception as exc:
            show_alert("Invalid map selection.", str(exc))
            return
        if not confirm_alert(
            "Mark the selected maps as up to date?",
            "Existing PNG files will not be redrawn. Only maps whose geometry and required "
            "sidecar data still match will be accepted; missing or structurally outdated maps "
            "will remain selected. The original provider and attribution remain unchanged.",
            "Mark Up to Date",
            "Cancel",
        ):
            return
        context = self.plot_selection_context
        if not isinstance(context, dict):
            return
        plans = self._map_acceptance_plan_items(context, selected)
        if not plans:
            show_alert("No map plans are selected.")
            return
        cancel_event = threading.Event()
        self.plot_selection_analysis_cancel_event = cancel_event
        self.plot_selection_analysis_token += 1
        token = self.plot_selection_analysis_token
        for control in (
            self.plot_selection_table,
            self.plot_selection_all_checkbox,
            self.plot_selection_range_field,
            self.plot_selection_create_button,
            self.plot_selection_accept_button,
        ):
            if control is not None:
                control.setEnabled_(False)

        def run_acceptance():
            accepted_plans = []
            skipped = []
            differences = set()
            written = 0
            accepted_at = datetime.now().astimezone().isoformat()
            for index, plan in enumerate(plans, start=1):
                if cancel_event.is_set():
                    break
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "plotSelectionAnalysisProgress:",
                    (token, index - 1, len(plans), f"Checking map {index} of {len(plans)}"),
                    False,
                )
                prepared = []
                reason = ""
                for image_path, variant, expected in plan["targets"]:
                    metadata_path = Path(image_path).with_suffix(".json")
                    try:
                        metadata = read_plot_metadata(metadata_path)
                    except (OSError, ValueError, TypeError, json.JSONDecodeError):
                        metadata = None
                    reason = self._map_acceptance_metadata_reason(
                        plan, Path(image_path), variant, metadata, context
                    )
                    if reason:
                        break
                    actual = normalize_parameter_signature(
                        metadata.get("adventure_render_parameters", {})
                    )
                    wanted = normalize_parameter_signature(expected)
                    differences.update(
                        key for key in set(actual) | set(wanted)
                        if actual.get(key) != wanted.get(key)
                    )
                    prepared.append((metadata_path, metadata, expected))
                if reason:
                    skipped.append((plan["number"], reason))
                    continue
                plan_written = 0
                try:
                    for metadata_path, metadata, expected in prepared:
                        if add_accepted_render_signature(
                            metadata, expected, accepted_at=accepted_at
                        ):
                            atomic_write_json(metadata_path, metadata)
                            plan_written += 1
                except OSError as exc:
                    skipped.append((plan["number"], str(exc)))
                    continue
                written += plan_written
                accepted_plans.append(plan["number"])
            result = {
                "token": token,
                "accepted_plans": accepted_plans,
                "skipped": skipped,
                "written": written,
                "differences": sorted(differences),
                "cancelled": cancel_event.is_set(),
            }
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "plotSelectionAcceptanceFinished:", result, False
            )

        self.plot_selection_analysis_thread = threading.Thread(
            target=run_acceptance,
            name="map-freshness-acceptance",
            daemon=True,
        )
        self.plot_selection_analysis_thread.start()

    def plotSelectionAcceptanceFinished_(self, result):
        if getattr(self, "lifecycle_retired", False):
            return
        if (
            int(result.get("token", -1)) != self.plot_selection_analysis_token
            or self.plot_selection_window is None
        ):
            return
        self.plot_selection_analysis_thread = None
        accepted = {int(number) for number in result.get("accepted_plans", [])}
        defaults = {
            int(row["nr"])
            for row in self.plot_selection_rows
            if str(row.get("name", "")).startswith("*")
        } - accepted
        self.plot_selection_rows = self._track_plot_selection_rows(
            self.plot_selection_context, defaults
        )
        self.plot_selection_data_source.setRows_columns_(
            self.plot_selection_rows, ["nr", "name", "date"]
        )
        self.plot_selection_table.reloadData()
        for control in (
            self.plot_selection_table,
            self.plot_selection_all_checkbox,
            self.plot_selection_range_field,
            self.plot_selection_create_button,
            self.plot_selection_accept_button,
        ):
            if control is not None:
                control.setEnabled_(True)
        self.plot_selection_range_field.setStringValue_(
            self._format_plot_selection_numbers(defaults)
        )
        if defaults:
            self._select_plot_table_numbers(defaults)
        skipped = result.get("skipped", [])
        difference_names = ", ".join(result.get("differences", [])[:4])
        report = (
            f"Accepted {len(accepted)} plan(s), updated {int(result.get('written', 0))} sidecar(s); "
            f"skipped {len(skipped)}."
        )
        if difference_names:
            report += f" Differences: {difference_names}"
        self.plot_selection_report_label.setStringValue_(report)
        self.plot_selection_status_label.setStringValue_(
            "Acceptance cancelled" if result.get("cancelled") else "Selected maps checked"
        )
        self.plot_selection_progress.setMaxValue_(1.0)
        self.plot_selection_progress.setDoubleValue_(1.0)
        self.start_async_project_status_refresh("map freshness accepted")
        if skipped:
            details = "\n".join(
                f"Map {number}: {reason}" for number, reason in skipped[:12]
            )
            show_alert("Some maps could not be marked up to date.", details)

    @objc.IBAction
    def plotSelectionCancel_(self, _sender):
        if self.plot_selection_analysis_cancel_event is not None:
            self.plot_selection_analysis_cancel_event.set()
        self.plot_selection_result = None
        NSApp().stopModal()

    def _track_map_image_size(self, values=None):
        source = self.parameters if values is None else values
        width_text, height_text = str(source["trackmaps.image_size"]).lower().split("x", 1)
        return int(width_text), int(height_text)

    def _track_summary_parameter_signature(self, values=None):
        source = self.parameters if values is None else values
        keys = (
            "trackmaps.ordering",
            "trackmaps.remove_name_prefix",
            "gpx.fallback_walking_speed_kmh",
            "gpx.horizontal_smoothing_distance_m",
            "gpx.minimum_point_spacing_m",
            "gpx.maximum_accuracy_m",
            "gpx.maximum_vertical_accuracy_m",
            "gpx.maximum_hdop",
            "gpx.maximum_vdop",
            "gpx.elevation_smoothing_distance_m",
            "gpx.running_speed_window_distance_m",
            "gpx.stationary_speed_threshold_kmh",
        )
        return parameter_subset(source, keys)

    def _track_map_parameter_signature(self, variant, values=None):
        source = self.parameters if values is None else values
        keys = tuple(map_affecting_parameter_keys())
        signature = parameter_subset(source, keys)
        if source.get("maps.output_provider") != "geoapify":
            signature.pop("maps.output_geoapify_style", None)
        if variant != "time-lapse":
            signature.pop("trackmaps.edge_margin_fraction", None)
        signature["trackmaps.rendered_layout"] = str(variant)
        signature["trackmaps.map_content_version"] = MAP_CONTENT_VERSION
        return signature

    def _metadata_parameters_are_current(self, metadata, expected, variant):
        if not self._map_metadata_structure_is_current(metadata, variant):
            return False
        return map_render_signature_matches(metadata, expected)

    def _map_metadata_structure_is_current(self, metadata, variant):
        if not map_uses_dynamic_overlays(metadata):
            return False
        if variant != "overview":
            extent = metadata.get("extent_mercator")
            if isinstance(extent, dict):
                try:
                    short_dimension = min(
                        float(extent["max_x"]) - float(extent["min_x"]),
                        float(extent["max_y"]) - float(extent["min_y"]),
                    )
                except (KeyError, TypeError, ValueError):
                    short_dimension = MINIMUM_MAP_SHORT_DIMENSION_M
                if short_dimension + 1.0 < MINIMUM_MAP_SHORT_DIMENSION_M:
                    return False
                try:
                    saved_minimum = float(
                        metadata.get(
                            "minimum_short_dimension_m",
                            MINIMUM_MAP_SHORT_DIMENSION_M,
                        )
                    )
                except (TypeError, ValueError):
                    return False
                if (
                    not math.isclose(
                        saved_minimum,
                        MINIMUM_MAP_SHORT_DIMENSION_M,
                        abs_tol=1.0,
                    )
                    and short_dimension
                    <= max(saved_minimum, MINIMUM_MAP_SHORT_DIMENSION_M) + 1.0
                ):
                    return False
        return True

    def _plot_common_options(
        self,
        project_name,
        trackimages_dir,
        output_base=None,
        *,
        parameter_values=None,
        use_track_order=None,
    ):
        values = self.parameters if parameter_values is None else parameter_values
        if use_track_order is None:
            use_track_order = self._use_track_order()
        label_mode = values["trackmaps.overview_labels"]
        labels = label_mode if label_mode in {"none", "automatic"} else None
        maximum_zoom = int(values["maps.maximum_zoom"])
        resolved_output_base = output_base
        if not resolved_output_base and parameter_values is None:
            resolved_output_base = self.track_map_base
        return {
            "print_labels": labels,
            "line_width": values["trackmaps.route_width"],
            "line_color": values["trackmaps.route_color"],
            "dot_color": values["trackmaps.endpoint_color"],
            "dot_size": values["trackmaps.endpoint_size"],
            "background_color": values["trackmaps.background_color"],
            "title_color": values["trackmaps.title_color"],
            "size": self._track_map_image_size(values),
            "fontsize": values["trackmaps.font_factor"],
            "zoom": min(int(values["trackmaps.zoom"]), maximum_zoom),
            "header": project_name,
            "output_dir": str(trackimages_dir),
            "output_base": resolved_output_base or project_name,
            "nojson": False,
            "verbose": False,
            "sort_original": use_track_order,
            "sort_date": not use_track_order,
            "remove_prefix": values["trackmaps.remove_name_prefix"],
            "gpx_threshold_distance": values["gpx.minimum_point_spacing_m"],
            "gpx_threshold_accuracy": values["gpx.maximum_accuracy_m"],
            "gpx_horizontal_smoothing_distance": values["gpx.horizontal_smoothing_distance_m"],
            "gpx_elevation_smoothing_distance": values["gpx.elevation_smoothing_distance_m"],
            "gpx_maximum_vertical_accuracy": values["gpx.maximum_vertical_accuracy_m"],
            "gpx_maximum_hdop": values["gpx.maximum_hdop"],
            "gpx_maximum_vdop": values["gpx.maximum_vdop"],
            "gpx_running_speed_window_distance": values["gpx.running_speed_window_distance_m"],
            "gpx_stationary_speed_threshold": values["gpx.stationary_speed_threshold_kmh"],
            "fallback_walking_speed_kmh": values["gpx.fallback_walking_speed_kmh"],
            "map_layout": "standard",
            "track_edge_margin_fraction": values["trackmaps.edge_margin_fraction"],
            "map_provider": values["maps.output_provider"],
            "geoapify_style": values.get("maps.output_geoapify_style", "osm-bright"),
            "map_credential_id": values["maps.credential_id"],
            "custom_map_url": values["maps.custom_url"],
            "custom_map_attribution": values["maps.custom_attribution"],
            "maximum_map_zoom": maximum_zoom,
            "map_request_timeout_seconds": values["maps.request_timeout_seconds"],
            "adventure_render_parameters": self._track_map_parameter_signature(
                "standard", values
            ),
            "adventure_overview_render_parameters": self._track_map_parameter_signature(
                "overview", values
            ),
            "adventure_processing_parameters": self._track_summary_parameter_signature(values),
        }

    def _existing_expected_track_map_count(self, selection_context):
        count = 1 if Path(selection_context["overview_path"]).exists() else 0
        for item in selection_context.get("track_plot_paths", []):
            if self._existing_track_plot_path(item["output_image"]) is not None:
                count += 1
        count += sum(
            1
            for item in selection_context.get("media_map_items", [])
            if Path(item["output_image"]).exists()
        )
        return count

    def _public_osm_tile_summary(self, context, selected_number):
        """Estimate required and cached public OSM tiles for one manual plan."""
        coordinates = []
        if int(selected_number) == 0:
            coordinates = [
                point
                for track in context.get("tracks", [])
                for point in track.get("points", [])
            ]
        else:
            for track in context.get("tracks", []):
                if int(track.get("table_number", -1)) == int(selected_number):
                    coordinates = list(track.get("points", []))
                    break
            if not coordinates:
                for item in context.get("media_map_items", []):
                    if int(item.get("selection_number", -1)) == int(selected_number):
                        if item.get("map_plan_kind") == "stage":
                            members = {row["internal_id"] for row in item["members"]}
                            coordinates = [point for track in context.get("tracks", [])
                                           if track.get("internal_id") in members for point in track.get("points", [])]
                        else:
                            coordinates = list(item.get("coordinates", []))
                        break
        if not coordinates:
            return "Tile estimate unavailable; cached tiles will still be reused."
        try:
            import contextily as cx
            import mercantile

            latitudes = [float(point[0]) for point in coordinates]
            longitudes = [float(point[1]) for point in coordinates]
            latitude_span = max(max(latitudes) - min(latitudes), 0.002)
            longitude_span = max(max(longitudes) - min(longitudes), 0.002)
            padding = 0.08
            south = max(-85.0, min(latitudes) - latitude_span * padding)
            north = min(85.0, max(latitudes) + latitude_span * padding)
            west = max(-180.0, min(longitudes) - longitude_span * padding)
            east = min(180.0, max(longitudes) + longitude_span * padding)
            zoom = min(
                int(self.parameters["trackmaps.zoom"]),
                int(self.parameters["maps.maximum_zoom"]),
            )
            provider = contextily_provider(cx, "osm")
            urls = {
                provider_tile_url(provider, tile.x, tile.y, tile.z)
                for tile in mercantile.tiles(west, south, east, north, zoom)
            }
            cache = cache_for(DEFAULT_TILE_CACHE_DIR)
            cached_count = sum(cache.is_fresh(url) for url in urls)
            return (
                f"Estimated tiles at zoom {zoom}: {len(urls)} required, "
                f"{cached_count} cached, {len(urls) - cached_count} downloads. "
                "Both map variants reuse this cache."
            )
        except Exception:
            return "Tile estimate unavailable; cached tiles will still be reused."

    def _confirm_public_osm_manual_plan(self, context, selected_numbers):
        if self.parameters.get("maps.output_provider", "osm") != "osm":
            return "generate"
        selected = (
            [int(row["nr"]) for row in self.plot_selection_rows]
            if selected_numbers == "all"
            else [int(number) for number in selected_numbers]
        )
        if len(selected) != 1:
            alert = NSAlert.alloc().init()
            alert.setMessageText_("Choose how to generate multiple maps")
            alert.setInformativeText_(
                "The public OpenStreetMap tile service does not permit background bulk downloads. "
                "Choose a production provider, or render only from OSM tiles already in the local "
                "cache. No network request is made in cache-only mode.\n\n"
                "GPX Editor plots remain available because they are interactive, user-requested "
                "viewports; project-map collections and multi-map PDF exports follow the production-provider rules."
            )
            alert.addButtonWithTitle_("Choose Another Provider")
            alert.addButtonWithTitle_("Use Cached OSM Tiles Only")
            alert.addButtonWithTitle_("Back to Selection")
            response = int(alert.runModal())
            if response == 1000:
                return "choose-provider"
            if response == 1001:
                return "cache-only"
            return "back"
        detail = self._public_osm_tile_summary(context, selected[0])
        return "generate" if confirm_alert(
            "Generate this map with Public OpenStreetMap?",
            detail
            + "\n\nRequests are serial, identified as myCamino, throttled, and cached for at least seven days.",
            "Generate",
            "Cancel",
        ) else "back"

    def _choose_manual_map_provider(self, pending_payload):
        preference = load_map_provider_preference()
        preferred = str(preference.get("preferred_output_provider") or "geoapify")
        if preferred == "osm":
            preferred = "geoapify"
        result = run_map_provider_setup(
            preferred_provider=preferred,
            credential_id=str(self.parameters.get("maps.credential_id", "default")),
            timeout_seconds=float(self.parameters.get("maps.request_timeout_seconds", 12.0)),
        )
        action = str(result.get("action", "cancel"))
        if action == "settings":
            self._show_map_provider_settings(
                result.get("provider", "custom"), ("manual_maps", pending_payload)
            )
            return "deferred"
        if action in {"cancel", "unverified"}:
            if action == "unverified":
                show_alert(
                    "Map provider saved but not verified.",
                    "Check the API key or provider settings before generating maps.",
                )
            return "back"
        self.parameters["maps.output_provider"] = str(result.get("provider", "geoapify"))
        self._sync_legacy_parameter_controls()
        self.mark_dirty(immediate=True)
        return "changed"

    def _apply_current_provider_to_plot_context(self, context, common_options):
        updated = self._plot_common_options(
            self._current_project_name(),
            Path(context["output_dir"]),
            output_base=getattr(context.get("args"), "output_base", self.track_map_base),
        )
        provider_keys = (
            "map_provider",
            "geoapify_style",
            "map_credential_id",
            "custom_map_url",
            "custom_map_attribution",
            "maximum_map_zoom",
            "map_request_timeout_seconds",
        )
        for key in provider_keys:
            common_options[key] = updated[key]
            if context.get("args") is not None:
                setattr(context["args"], key, updated[key])

    def _resume_manual_map_provider_action(self, payload):
        context = payload.get("context")
        if not isinstance(context, dict):
            return
        self._continue_manual_map_workflow(payload, provider_changed=True)

    def _continue_manual_map_workflow(self, payload, *, provider_changed=False):
        context = payload["context"]
        selected = payload["selected_numbers"]
        media_only = bool(payload.get("media_only"))
        common_options = payload.get("common_options", {})
        gpx_path = payload.get("gpx_path")

        if provider_changed:
            if media_only:
                refreshed = self._media_only_plot_context()
                if refreshed is None:
                    show_alert("Could not refresh the media-map selection.")
                    return
                context = refreshed
                payload["context"] = context
                defaults = [
                    item["selection_number"]
                    for item in context["media_map_items"]
                    if item.get("needs_update")
                ]
                if context.get("overview_needs_update"):
                    defaults.insert(0, 0)
            else:
                self._apply_current_provider_to_plot_context(context, common_options)
                self._add_media_maps_to_plot_context(context)
                defaults = self._track_map_update_numbers(gpx_path, context)
            selected = self.choose_plot_tracks(
                context,
                default_numbers=defaults,
                default_all=False,
                action_title="Generate and Update",
                preselected_numbers=([] if selected == "all" else selected),
            )
            if selected is None:
                self.pending_slideshow_after_map_generation = None
                self.set_status("Map generation cancelled.")
                return
            payload["selected_numbers"] = selected

        provider = str(self.parameters.get("maps.output_provider", "osm"))
        if provider != "osm":
            if not self._ensure_automatic_map_provider(("manual_maps", payload)):
                return
            configured_provider = str(self.parameters.get("maps.output_provider", "osm"))
            if configured_provider != provider:
                self._continue_manual_map_workflow(payload, provider_changed=True)
                return
            if not media_only:
                self._apply_current_provider_to_plot_context(context, common_options)
        action = self._confirm_public_osm_manual_plan(context, selected)
        if action == "choose-provider":
            choice = self._choose_manual_map_provider(payload)
            if choice == "changed":
                self._continue_manual_map_workflow(payload, provider_changed=True)
            elif choice == "back":
                self._continue_manual_map_workflow(payload, provider_changed=True)
            return
        if action not in {"generate", "cache-only"}:
            if action == "back":
                self._continue_manual_map_workflow(payload, provider_changed=True)
            return
        if media_only:
            self.last_manual_map_payload = dict(payload)
            self._start_media_only_plot_creation(
                context, selected, map_cache_only=action == "cache-only"
            )
        else:
            self.last_manual_map_payload = dict(payload)
            self._start_plot_creation(
                payload["project_name"],
                gpx_path,
                payload["trackimages_dir"],
                common_options,
                context,
                selected,
                map_cache_only=action == "cache-only",
            )

    def _start_plot_creation(
        self,
        project_name,
        gpx_path,
        trackimages_dir,
        common_options,
        selection_context,
        selected_numbers,
        *,
        map_cache_only=False,
    ):
        removed_obsolete = self._cleanup_obsolete_track_map_files(selection_context)
        removed_obsolete.extend(
            self._cleanup_obsolete_media_map_files(
                selection_context.get("project_map_plan"),
                trackimages_dir,
            )
        )
        media_items_by_number = {
            int(item["selection_number"]): item
            for item in selection_context.get("media_map_items", [])
        }
        if selected_numbers == "all":
            include_overview = True
            track_numbers = [item["track_number"] for item in selection_context.get("track_plot_paths", [])]
            selected_media_items = list(media_items_by_number.values())
            plot_tracks_option = "all"
        else:
            selected_numbers = [int(number) for number in selected_numbers]
            include_overview = 0 in selected_numbers
            selected_media_items = [
                media_items_by_number[number]
                for number in selected_numbers
                if number in media_items_by_number
            ]
            track_numbers = [
                number
                for number in selected_numbers
                if number > 0 and number not in media_items_by_number
            ]
            if not include_overview and not track_numbers and not selected_media_items:
                show_alert("No images selected.")
                return
            plot_tracks_option = ",".join(str(number) for number in track_numbers) if track_numbers else None
        media_map_options = self._media_map_options()
        media_map_options["map_cache_only"] = bool(map_cache_only)
        media_map_options.update(
            {
                "map_layouts": ("standard", "time-lapse"),
                "only_missing_or_stale": False,
                "adventure_render_parameters_by_layout": {
                    "standard": self._track_map_parameter_signature("standard"),
                    "time-lapse": self._track_map_parameter_signature("time-lapse"),
                },
            }
        )
        self.plot_cancel_event = threading.Event()
        self.geolocations_cancel_event = self.plot_cancel_event
        self.geolocations_mode = "manual_maps"
        self._prepare_geolocations_window("Map Generation")
        output_writer = GeoLocationsOutputWriter(self)
        selection_context["args"].cancel_event = self.plot_cancel_event
        selection_context["args"].map_cache_only = bool(map_cache_only)
        self.plot_creation_image_paths = []
        self.gpx_cancel_plots_button.setHidden_(False)
        cleanup_text = f"Removed {len(removed_obsolete)} obsolete track-map file(s). " if removed_obsolete else ""
        action_text = "Generating overview..." if include_overview else "Generating maps..."
        self.set_status(f"{cleanup_text}{action_text}")
        total_outputs = int(include_overview) + 2 * (len(track_numbers) + len(selected_media_items))
        self.set_progress(0.0, float(max(total_outputs, 1)))

        def run_task():
            created_count = 0
            try:
                def paired_progress(current, _total, name, layout):
                    label = (
                        "Generating overview..."
                        if layout == "overview"
                        else f"Generating {layout} map: {name}"
                    )
                    output_writer.write(f"{label}\n")
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "setStatusFromWorker:",
                        label,
                        False,
                    )
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "setProgressFromWorker:",
                        (float(current), float(max(total_outputs, 1))),
                        False,
                    )

                paired_result = execute_map_variants_from_context(
                    selection_context,
                    selected_track_numbers=track_numbers,
                    plot_overview=include_overview,
                    map_layouts=("standard", "time-lapse"),
                    render_parameters_by_layout={
                        "standard": self._track_map_parameter_signature("standard"),
                        "time-lapse": self._track_map_parameter_signature("time-lapse"),
                    },
                    progress_callback=paired_progress,
                )
                for path in paired_result.get("created_paths", []):
                    image_path = Path(path).resolve(strict=False)
                    if image_path.exists():
                        created_count += 1
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "plotImageCreated:",
                            (str(image_path), f"Maps: {project_name}"),
                            False,
                        )
                completed = int(include_overview) + 2 * len(track_numbers)
                for media_index, item in enumerate(selected_media_items, start=1):
                    if self.plot_cancel_event is not None and self.plot_cancel_event.is_set():
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "plotCreationFinished:",
                            ("cancelled", created_count, str(trackimages_dir)),
                            False,
                        )
                        return
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "setStatusFromWorker:",
                        f"Generating media maps {media_index}/{len(selected_media_items)}...",
                        False,
                    )
                    renderer = render_stage_map_specs if item.get("map_plan_kind") == "stage" else render_media_map_specs
                    paths = renderer(
                        [item],
                        Path(item["control_file"]),
                        media_map_options,
                        output_writer=output_writer,
                    )
                    for image_path in paths:
                        if image_path.exists():
                            created_count += 1
                            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                                "plotImageCreated:",
                                (str(image_path), f"Plots: {project_name}"),
                                False,
                            )
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "setProgressFromWorker:",
                        (float(completed + 2 * media_index), float(max(total_outputs, 1))),
                        False,
                    )
            except TileCacheMissError as exc:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "plotCreationFinished:",
                    (f"cache-miss:{exc}", created_count, str(trackimages_dir)),
                    False,
                )
                return
            except Exception as exc:
                self.performSelectorOnMainThread_withObject_waitUntilDone_(
                    "plotCreationFinished:",
                    (f"error: {exc}", created_count, str(trackimages_dir)),
                    False,
                )
                return
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "plotCreationFinished:",
                ("success", created_count, str(trackimages_dir)),
                False,
            )

        self.plot_creation_thread = threading.Thread(target=run_task, name="make-plots", daemon=True)
        self.geolocations_thread = self.plot_creation_thread
        self.plot_creation_thread.start()
        self.refresh_workflow_assistant()

    @objc.IBAction
    def makePlots_(self, _sender):
        if self.plot_selection_window is not None:
            self.plot_selection_window.makeKeyAndOrderFront_(None)
            return
        if self.plot_creation_thread is not None and self.plot_creation_thread.is_alive():
            show_alert("Map generation is already running.")
            return
        if self._uses_media_only_maps():
            def analyze_media_maps(report_progress, cancel_event):
                report_progress(0, 2, "Analyzing media stages...")
                context = self._media_only_plot_context()
                if cancel_event.is_set():
                    raise RuntimeError("Map analysis cancelled")
                if context is None:
                    raise ValueError(
                        "No media stages are available yet. Import media and prepare its metadata first."
                    )
                defaults = [
                    item["selection_number"]
                    for item in context["media_map_items"]
                    if item.get("needs_update")
                ]
                if context.get("overview_needs_update"):
                    defaults.insert(0, 0)
                missing = sum(
                    1 for item in context["media_map_items"]
                    if not Path(item["output_image"]).is_file()
                ) + int(not Path(context["overview_path"]).is_file())
                report_progress(2, 2, "Analysis complete")
                return {
                    "context": context,
                    "default_numbers": defaults,
                    "report": f"Missing {missing}; {len(defaults)} map plan(s) need rendering.",
                }

            selected, context = self.choose_plot_tracks(
                None,
                default_all=False,
                action_title="Generate and Update",
                analysis_loader=analyze_media_maps,
            )
            if selected is None or context is None:
                self.pending_slideshow_after_map_generation = None
                self.set_status("Map generation cancelled.")
                return
            self._continue_manual_map_workflow(
                {
                    "context": context,
                    "selected_numbers": selected,
                    "media_only": True,
                }
            )
            return
        validated = self._validate_plot_request()
        if validated is None:
            self.pending_slideshow_after_map_generation = None
            return
        project_name, gpx_path, trackimages_dir = validated
        if not self._confirm_shared_asset_change("track_map_base", self.track_map_base, "generated maps"):
            self.pending_slideshow_after_map_generation = None
            return
        common_options = self._plot_common_options(project_name, trackimages_dir)
        parameter_signatures = {
            "standard": self._track_map_parameter_signature("standard"),
            "time-lapse": self._track_map_parameter_signature("time-lapse"),
        }

        def analyze_maps(report_progress, cancel_event):
            counter = {"current": 0, "total": 0}

            def track_boundary(current, total):
                if cancel_event.is_set():
                    raise RuntimeError("Map analysis cancelled")
                counter["current"] = int(current)
                counter["total"] = int(total)
                report_progress(
                    counter["current"],
                    counter["total"] + 4,
                    f"Analyzing track {counter['current']} of {counter['total']}",
                )

            analysis_options = dict(common_options)
            analysis_options["track_processing_callback"] = track_boundary
            report_progress(0, 1, "Reading GPX tracks...")
            selection_context = prepare_with_options(
                str(gpx_path), plot_tracks="all", **analysis_options
            )
            counter["total"] = len(selection_context.get("tracks", []))
            if cancel_event.is_set():
                raise RuntimeError("Map analysis cancelled")
            total_steps = counter["total"] + 4
            report_progress(counter["total"] + 1, total_steps, "Reconciling existing map sidecars...")
            reconciliation_report = reconcile_track_sidecars(
                selection_context,
                render_parameters_by_layout=parameter_signatures,
            )
            if cancel_event.is_set():
                raise RuntimeError("Map analysis cancelled")
            report_progress(counter["total"] + 2, total_steps, "Relinking reusable map files...")
            relink_count = 0
            if not self.control_table_dirty:
                relink_report = relink_numbered_track_assets(
                    selection_context,
                    project_dir=self.current_project_dir,
                )
                relink_count = len(relink_report.relinked)
            if cancel_event.is_set():
                raise RuntimeError("Map analysis cancelled")
            report_progress(counter["total"] + 3, total_steps, "Checking media maps and freshness...")
            self._add_media_maps_to_plot_context(selection_context)
            default_numbers = self._track_map_update_numbers(gpx_path, selection_context)
            missing_plans = int(not Path(selection_context["overview_path"]).is_file())
            for item in selection_context.get("track_plot_paths", []):
                standard_path = Path(item["output_image"])
                time_lapse_path = standard_path.with_name(
                    time_lapse_track_map_name(standard_path.name)
                )
                if not standard_path.is_file() or not time_lapse_path.is_file():
                    missing_plans += 1
            for item in selection_context.get("media_map_items", []):
                standard_path = Path(item["output_image"])
                time_lapse_path = standard_path.with_name(
                    time_lapse_track_map_name(standard_path.name)
                )
                if not standard_path.is_file() or not time_lapse_path.is_file():
                    missing_plans += 1
            report_progress(total_steps, total_steps, "Analysis complete")
            repaired = len(reconciliation_report.repaired) + relink_count
            report_text = (
                f"Reused {len(reconciliation_report.reused)} image(s); "
                f"repaired {repaired} reference(s); "
                f"missing {missing_plans}; {len(default_numbers)} plan(s) need rendering."
            )
            return {
                "context": selection_context,
                "default_numbers": default_numbers,
                "report": report_text,
            }

        selected_numbers, selection_context = self.choose_plot_tracks(
            None,
            default_all=False,
            action_title="Generate and Update",
            analysis_loader=analyze_maps,
        )
        if selected_numbers is None or selection_context is None:
            self.set_status("Map generation cancelled.")
            return
        self._continue_manual_map_workflow(
            {
                "context": selection_context,
                "selected_numbers": selected_numbers,
                "media_only": False,
                "project_name": project_name,
                "gpx_path": gpx_path,
                "trackimages_dir": trackimages_dir,
                "common_options": common_options,
            }
        )

    @objc.IBAction
    def updatePlots_(self, _sender):
        """Compatibility action for older nib/action references."""
        self.makePlots_(_sender)

    @objc.IBAction
    def cancelMakePlots_(self, _sender):
        if self.plot_cancel_event is not None:
            self.plot_cancel_event.set()
            self.gpx_cancel_plots_button.setEnabled_(False)
            self.set_status("Cancelling plot creation after the current image...")

    def plotImageCreated_(self, payload):
        if getattr(self, "lifecycle_retired", False):
            return
        path_text, title = payload
        image_path = Path(str(path_text)).resolve(strict=False)
        if image_path not in self.plot_creation_image_paths:
            self.plot_creation_image_paths.append(image_path)
        self.show_plot_viewer(self.plot_creation_image_paths, str(title), start_index=len(self.plot_creation_image_paths) - 1)

    def plotCreationFinished_(self, payload):
        if getattr(self, "lifecycle_retired", False):
            return
        status, created_count, trackimages_dir = payload
        self.gpx_cancel_plots_button.setHidden_(True)
        self.gpx_cancel_plots_button.setEnabled_(True)
        self.plot_cancel_event = None
        self.plot_creation_thread = None
        self.refresh_workflow_assistant()
        self.reset_progress()
        self.refresh_current_gpx_summary()
        self.refresh_control_file_display()
        status = str(status)
        if status == "success":
            message = f"Created overview and {created_count} track/media map(s) in {trackimages_dir}."
            self._finish_geolocations_run("Map generation finished.", message)
            if self.pending_slideshow_after_map_generation is not None:
                self.performSelector_withObject_afterDelay_(
                    "resumeSlideShowAfterMaps:", None, 0.0
                )
            return
        if status == "cancelled":
            self.pending_slideshow_after_map_generation = None
            message = f"Map generation cancelled after {created_count} track/media map(s)."
            self._finish_geolocations_run("Map generation cancelled.", message)
            return
        if status.startswith("cache-miss:"):
            self._finish_geolocations_run(
                "Cached OSM tiles are incomplete.",
                f"Map generation stopped after {created_count} completed map(s); no network request was sent.",
            )
            alert = NSAlert.alloc().init()
            alert.setMessageText_("Cached OSM tiles are incomplete")
            alert.setInformativeText_(
                status[len("cache-miss:"):].strip()
                + "\n\nChoose a production provider to download the missing map data, or return to the preserved selection."
            )
            alert.addButtonWithTitle_("Choose Another Provider")
            alert.addButtonWithTitle_("Back to Selection")
            alert.addButtonWithTitle_("Close")
            response = int(alert.runModal())
            payload = self.last_manual_map_payload
            if isinstance(payload, dict):
                if response == 1000:
                    choice = self._choose_manual_map_provider(payload)
                    if choice == "changed":
                        self._continue_manual_map_workflow(payload, provider_changed=True)
                    elif choice != "deferred":
                        self.pending_slideshow_after_map_generation = None
                elif response == 1001:
                    self._continue_manual_map_workflow(payload, provider_changed=True)
                else:
                    self.pending_slideshow_after_map_generation = None
            else:
                self.pending_slideshow_after_map_generation = None
            return
        if status.startswith("error:"):
            self.pending_slideshow_after_map_generation = None
            show_alert("Could not create plot images.", status[6:].strip())
            self._finish_geolocations_run(status, "Map generation failed.")

    @objc.IBAction
    def viewPlots_(self, _sender):
        project_name = self._current_project_name()
        image_paths = self._existing_project_map_paths()
        if not image_paths:
            output_dir = self._track_images_dir()
            show_alert(
                "No map images found.",
                "Use Generate and Update Maps first."
                + (f"\n\nExpected images in:\n{output_dir}" if output_dir else ""),
            )
            return
        self.show_plot_viewer(
            image_paths,
            f"Maps: {project_name or self.current_project_dir.name}",
            start_index=0,
        )
        self.set_status(f"Opened {len(image_paths)} map image(s).")

    @objc.IBAction
    def editPlots_(self, _sender):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            show_alert("Please choose a project directory first.")
            return
        trackimages_dir = self._track_images_dir()
        if trackimages_dir is None:
            show_alert("Please choose a project directory first.")
            return
        trackimages_dir.mkdir(parents=True, exist_ok=True)
        NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(trackimages_dir)))
        self.set_status(f"Opened plot directory {trackimages_dir}")

    @objc.IBAction
    def editMediaFiles_(self, _sender):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            show_alert("Please choose a project directory first.")
            return
        items = self.project_media_items()
        urls = [NSURL.fileURLWithPath_(str(item["path"])) for item in items if Path(item["path"]).exists()]
        if urls:
            NSWorkspace.sharedWorkspace().activateFileViewerSelectingURLs_(urls)
            self.set_status(f"Opened Finder with {len(urls)} photos/videos selected.")
        else:
            NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(project_dir)))
            self.set_status(f"Opened project directory {project_dir}")

    @objc.IBAction
    def viewMediaFiles_(self, _sender):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            show_alert("Please choose a project directory first.")
            return
        self.media_browser_mode = "view"
        rows, _items = self.media_browser_table_rows()
        if not rows:
            show_alert("No photos or videos are available.", "Import photos or videos into the project directory first.")
            return
        self.open_media_browser_window()

    def _open_gpx_editor(
        self,
        input_paths=None,
        output_path=None,
        open_pdf_summary=False,
        project_name=None,
        confirm_generated_activation=False,
        open_media_points=False,
        report_only=False,
    ):
        from GPXEditor import show_gpx_editor_from_cli_args

        if not (open_pdf_summary or report_only) and self.current_project_file is not None:
            gpx_name = self._gpx_field_basename()
            if not self._confirm_shared_asset_change("gpx_file", gpx_name, "GPX file"):
                return

        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            # The map already owns the editable document, its Undo history and
            # save callbacks. Revealing it must not parse a second copy.
            existing_controller = host.gpx_controller
            self.gpx_editor_controller = existing_controller
            existing_controller.apply_project_parameters(self.parameters)
            loaded_paths = {
                Path(track.source_file).resolve(strict=False)
                for track in existing_controller.tracks if track.source_file
            }
            current_output = existing_controller.current_output_path()
            if current_output is not None:
                loaded_paths.add(Path(current_output).resolve(strict=False))
            new_paths = [Path(path).resolve(strict=False) for path in input_paths or []
                         if Path(path).resolve(strict=False) not in loaded_paths]
            if new_paths:
                existing_controller.load_gpx_paths(new_paths, mark_dirty=True)
            if output_path is not None:
                existing_controller.set_output_path(Path(output_path).resolve(strict=False))
            if project_name:
                existing_controller.project_name = str(project_name)
                existing_controller.project_field.setStringValue_(str(project_name))
            if open_pdf_summary:
                existing_controller.open_pdf_summary_window()
            elif not report_only:
                host.openTrackEditor_(None)
            if open_media_points:
                existing_controller.addTracksFromPhotos_(None)
            return existing_controller

        existing_controller = self.gpx_editor_controller
        existing_window = getattr(existing_controller, "window", None) if existing_controller is not None else None
        if existing_window is not None and not existing_controller.editor_close_finalized:
            existing_controller.apply_project_parameters(self.parameters)
            if not (open_pdf_summary or report_only):
                existing_controller.pdf_only_loading = False
                existing_window.makeKeyAndOrderFront_(None)
                existing_window.orderFrontRegardless()
                NSApp().activateIgnoringOtherApps_(True)
            if project_name:
                existing_controller.project_name = str(project_name)
                existing_controller.project_field.setStringValue_(str(project_name))
            if open_pdf_summary:
                existing_controller.open_pdf_summary_window()
            if open_media_points:
                existing_controller.addTracksFromPhotos_(None)
            self.set_status("GPXEditor is already open.")
            return existing_controller
        if existing_window is not None and existing_controller.editor_close_finalized:
            self.gpx_editor_controller = None

        expected_output_path = Path(output_path).expanduser().resolve(strict=False) if output_path is not None else None

        def gpx_file_identity(path):
            if path is None:
                return None
            candidate = Path(path).expanduser().resolve(strict=False)
            try:
                stat = candidate.stat()
            except OSError:
                return None
            return (str(candidate), int(stat.st_size), int(stat.st_mtime_ns))

        handled_gpx_identities = set()
        generated_activation_confirmed = not bool(confirm_generated_activation)
        opening_path = self._current_single_gpx_path() or expected_output_path
        opening_identity = gpx_file_identity(opening_path)
        if opening_identity is not None:
            handled_gpx_identities.add(opening_identity)

        def handle_editor_output(returned_output_path, source="editor"):
            nonlocal generated_activation_confirmed
            if returned_output_path is None:
                return False
            returned_path = Path(returned_output_path).expanduser().resolve(strict=False)
            current_path = self._current_single_gpx_path()
            if source == "save" and current_path is not None and returned_path != current_path.resolve(strict=False):
                self.set_status(f"GPXEditor saved {returned_path.name}; will confirm active GPX file when the editor closes.")
                return False
            if source == "close" and current_path is not None and returned_path != current_path.resolve(strict=False):
                if not confirm_alert(
                    "Use the GPX file saved by the editor?",
                    f"The editor last saved:\n{returned_path}\n\nThe GUI is currently using:\n{current_path}\n\nSwitch to the saved file?",
                    "Use Saved File",
                    "Keep Current",
                ):
                    self.set_status(f"Continuing with {current_path.name}.")
                    return False
            if returned_path.exists() and self.current_project_dir is not None and returned_path.parent != self.current_project_dir.resolve(strict=False):
                adopted_path = self._adopt_single_gpx_path(returned_path, show_errors=True, target_basename=returned_path.name)
                if adopted_path is None:
                    return False
                returned_path = adopted_path
            returned_identity = gpx_file_identity(returned_path)
            if returned_identity is not None and returned_identity in handled_gpx_identities:
                if source == "close":
                    self.set_status(f"GPXEditor closed without new changes to {returned_path.name}.")
                return False
            if (
                source == "save"
                and not generated_activation_confirmed
                and not confirm_alert(
                    "Use the generated photo tracks for this Adventure?",
                    "The generated GPX has been saved. Make it the active journey source "
                    "for maps, control-file updates, and slide shows?",
                    "Use Generated GPX",
                    "Keep Current Source",
                )
            ):
                self.set_status(
                    f"Saved {returned_path.name}, but kept the current Adventure journey source."
                )
                return False
            generated_activation_confirmed = True
            self._set_gpx_field_value(returned_path.name, manual=not self._is_default_gpx_path(returned_path))
            try:
                self.gpx_identity = build_gpx_identity(returned_path)
            except (OSError, ValueError):
                self.gpx_identity = None
            self.mark_dirty()
            self._refresh_project_file_menus()
            if returned_path.exists():
                refreshed_identity = gpx_file_identity(returned_path)
                if refreshed_identity is not None:
                    handled_gpx_identities.add(refreshed_identity)
                total = len(getattr(self.gpx_editor_controller, "tracks", []) or [])
                defer_asset_relink = bool(self.control_table_dirty)
                project_dir_for_relink = self.current_project_dir
                counter = {"value": 0}

                def report_track_progress():
                    counter["value"] += 1
                    current = counter["value"]
                    label = f"Updating derived track data {current}/{total or '?'}"
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "setStatusFromWorker:", label, False
                    )
                    if total:
                        self.performSelectorOnMainThread_withObject_waitUntilDone_(
                            "setProgressFromWorker:", (current, total), False
                        )

                def update_derived_data():
                    try:
                        summary_path, context = self._regenerate_tracks_summary_json(
                            returned_path,
                            track_processing_callback=report_track_progress,
                        )
                        relink_report = None
                        if not defer_asset_relink:
                            reconcile_track_sidecars(
                                context,
                                render_parameters_by_layout={
                                    "standard": self._track_map_parameter_signature("standard"),
                                    "time-lapse": self._track_map_parameter_signature("time-lapse"),
                                },
                            )
                            relink_report = relink_numbered_track_assets(
                                context,
                                project_dir=project_dir_for_relink,
                            )
                        payload = (
                            json.loads(summary_path.read_text(encoding="utf-8"))
                            if summary_path is not None else {}
                        )
                        result = {
                            "gpx_path": str(returned_path),
                            "summary_path": str(summary_path) if summary_path else "",
                            "summary_text": self._format_gpx_summary_from_compact(
                                returned_path, payload
                            ),
                            "track_count": len(payload.get("tracks", [])),
                            "map_status": self._track_maps_status_from_context(
                                returned_path,
                                context,
                                self._existing_track_plot_path,
                            ),
                            "asset_relink": (
                                {
                                    "count": len(relink_report.relinked),
                                    "control_files": list(relink_report.control_files_updated),
                                    "skipped": list(relink_report.skipped),
                                }
                                if relink_report is not None
                                else {"deferred": True}
                            ),
                        }
                    except (OSError, RuntimeError, ValueError) as exc:
                        result = {"error": str(exc), "gpx_path": str(returned_path)}
                    self.performSelectorOnMainThread_withObject_waitUntilDone_(
                        "derivedTrackUpdateFinished:", result, False
                    )

                threading.Thread(
                    target=update_derived_data,
                    name="myCamino-derived-track-data",
                    daemon=True,
                ).start()
            else:
                self.set_status(f"GPX file is no longer available: {returned_path}")
                return False
            if source == "save":
                self.set_status(f"Saved {returned_path.name}; updating derived track data in the background.")
            else:
                self.set_status(f"Continuing with {returned_path}; updating derived track data in the background.")
            return True

        def handle_editor_close(returned_output_path):
            self.gpx_editor_controller = None
            handle_editor_output(returned_output_path, source="close")

        def handle_editor_save(returned_output_path):
            activated = handle_editor_output(returned_output_path, source="save")
            if (
                activated
                and returned_output_path is not None
                and Path(returned_output_path).is_file()
            ):
                self._select_gpx_journey_source()
                self.gpx_ready_cache = True
                self.mark_dirty(immediate=True)
                self.refresh_section_status_indicators()

        cli_args = []
        if output_path is not None:
            cli_args.extend(["--output-file", str(output_path)])
        for input_path in input_paths or []:
            cli_args.append(str(input_path))
        input_count = len(input_paths or [])
        input_names = ", ".join(path.name for path in (input_paths or [])[:4])
        self._pause_project_status_for_editor_startup()

        def handle_initial_editor_load_complete():
            self._resume_project_status_after_editor_startup()
            self.refresh_control_track_visibility()
            if open_media_points and self.gpx_editor_controller is not None:
                self.gpx_editor_controller.addTracksFromPhotos_(None)

        try:
            self.gpx_editor_controller = show_gpx_editor_from_cli_args(
                cli_args,
                on_close=handle_editor_close,
                on_save=handle_editor_save,
                on_settings_change=self._apply_embedded_editor_parameters,
                on_initial_load_complete=handle_initial_editor_load_complete,
                settings=self.parameters,
                show_window=not (open_pdf_summary or report_only),
                open_pdf_summary=open_pdf_summary,
                media_context={
                    "project_directory": str(self.current_project_dir or ""),
                    "control_file": str(self._control_file_path() or ""),
                    "untimed_prompt_suppressed_track_identities": (
                        self.untimed_prompt_suppressions
                    ),
                    "remember_untimed_prompt_suppressions": (
                        self.remember_untimed_prompt_suppressions
                    ),
                    "forget_untimed_prompt_suppressions": self.forget_untimed_prompt_suppressions,
                },
            )
            if self.gpx_editor_controller is not None:
                self.gpx_editor_controller.media_viewer_host = self
                self.gpx_editor_controller.on_track_presentation_change = self.refresh_control_track_visibility
                self.refresh_control_track_visibility()
            if (
                open_media_points
                and self.gpx_editor_controller is not None
                and self.gpx_editor_controller.track_load_timer is None
            ):
                self.gpx_editor_controller.addTracksFromPhotos_(None)
        except Exception as exc:
            self._resume_project_status_after_editor_startup()
            show_alert("Could not open GPXEditor.", str(exc))
            self.set_status("GPX editor launch failed.")
            return None
        if project_name:
            self.gpx_editor_controller.project_name = str(project_name)
            self.gpx_editor_controller.project_field.setStringValue_(str(project_name))
        if expected_output_path is not None:
            suffix = f" with {input_count} input file(s)" if input_count else " with 0 input files"
            if input_names:
                suffix += f": {input_names}"
            self.set_status(f"Opened GPXEditor for {expected_output_path}{suffix}")
        else:
            self.set_status(f"Opened GPXEditor with {input_count} input file(s).")
        return self.gpx_editor_controller

    def handle_gpx_file_selection(self, show_errors, mark_dirty=True):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            return False

        gpx_paths = self._gpx_paths()
        if not gpx_paths:
            if show_errors:
                show_alert("Please provide a GPX file first.")
            return False

        for gpx_path in gpx_paths:
            if gpx_path.suffix.lower() != ".gpx":
                if show_errors:
                    show_alert("Only .gpx files are supported.", str(gpx_path))
                return False
            if not gpx_path.parent.exists() or not gpx_path.parent.is_dir():
                if show_errors:
                    show_alert("Das Directory des GPX-Files existiert nicht.", str(gpx_path.parent))
                self.set_status("GPX file handling failed.")
                return False

        try:
            resolved_paths = [gpx_path.resolve(strict=False) for gpx_path in gpx_paths]
            if len(resolved_paths) == 1 and resolved_paths[0].exists():
                resolved_path = self._adopt_single_gpx_path(resolved_paths[0], show_errors=show_errors)
                if resolved_path is None:
                    return False
                if mark_dirty:
                    self.mark_dirty()
                self.populate_track_summary(resolved_path)
                return True

            existing_inputs = [path for path in resolved_paths if path.exists()]
            if not existing_inputs:
                if show_errors:
                    show_alert(
                        "The selected GPX file does not exist.",
                        "Use Choose to select existing GPX files, or use Add & Edit Tracks to create a new GPX file.",
                    )
                self.clear_gpx_summary()
                return False

            target_name = self._gpx_field_basename()
            if not target_name:
                default_path = self._default_gpx_path()
                target_name = default_path.name if default_path is not None else ""
            if not target_name:
                if show_errors:
                    show_alert("Please choose a project directory first.")
                return False
            default_path = project_dir / Path(target_name).name
            if not default_path.parent.exists() or not default_path.parent.is_dir():
                if show_errors:
                    show_alert("Das Directory des GPX-Files existiert nicht.", str(default_path.parent))
                self.set_status("GPX file handling failed.")
                return False

            self._set_gpx_field_value(default_path.name, manual=True)
            if mark_dirty:
                self.mark_dirty()
            self._open_gpx_editor(input_paths=existing_inputs, output_path=default_path.resolve(strict=False))
            return True
        except (OSError, RuntimeError, ValueError, FileNotFoundError) as exc:
            if show_errors:
                show_alert("Could not open the GPX file.", str(exc))
            self.set_status("GPX file handling failed.")
            return False

    @objc.IBAction
    def addAndEditTracks_(self, _sender):
        project_dir = self._resolve_project_directory(allow_create=False, update_gpx_field=False)
        if project_dir is None:
            show_alert("Please choose a project directory first.")
            return

        selected_paths = self._gpx_paths()
        default_path = self._default_gpx_path()
        if default_path is None:
            show_alert("Please choose a project directory first.")
            return

        if not default_path.parent.exists() or not default_path.parent.is_dir():
            show_alert("Das Directory des GPX-Files existiert nicht.", str(default_path.parent))
            self.set_status("GPX file handling failed.")
            return

        if not selected_paths:
            self._set_gpx_field_value(default_path.name, manual=False)
            self.mark_dirty()
            self._open_gpx_editor(output_path=default_path)
            return

        for selected_path in selected_paths:
            if not selected_path.parent.exists() or not selected_path.parent.is_dir():
                show_alert("Das Directory des GPX-Files existiert nicht.", str(selected_path.parent))
                self.set_status("GPX file handling failed.")
                return

        resolved_paths = [selected_path.resolve(strict=False) for selected_path in selected_paths]
        if len(resolved_paths) == 1:
            resolved_paths[0] = self._adopt_single_gpx_path(resolved_paths[0], show_errors=True) or resolved_paths[0]
            self._set_gpx_field_value(resolved_paths[0].name, manual=not self._is_default_gpx_path(resolved_paths[0]))
        else:
            self._set_gpx_field_value(default_path.name, manual=True)
        existing_inputs = [path for path in resolved_paths if path.exists()]
        output_path = default_path.resolve(strict=False)
        if len(resolved_paths) == 1 and resolved_paths[0].exists():
            output_path = resolved_paths[0]
        self.mark_dirty()
        self._open_gpx_editor(input_paths=existing_inputs, output_path=output_path)

    @objc.IBAction
    def createTracksFromPhotos_(self, _sender):
        project_dir = self._resolve_project_directory(
            allow_create=False,
            update_gpx_field=False,
        )
        if project_dir is None:
            show_alert("Please choose a project directory first.")
            return
        if not self.project_media_items():
            show_alert(
                "No project photos or videos are available.",
                "Import or accept media before creating a photo-derived GPX track.",
            )
            return
        current_gpx = self._current_single_gpx_path()
        default_output = self._default_gpx_path()
        if default_output is None:
            default_output = project_dir / f"{self._current_project_name() or project_dir.name}.gpx"
        controller = self._open_gpx_editor(
            input_paths=[current_gpx] if current_gpx is not None and current_gpx.is_file() else [],
            output_path=current_gpx if current_gpx is not None else default_output,
            project_name=self._current_project_name(),
            confirm_generated_activation=current_gpx is None,
            open_media_points=current_gpx is None,
        )
        if controller is not None:
            if current_gpx is not None:
                self.set_status(
                    "GPX Editor opened. Select one destination track, then use Add Media Points."
                )

    def controlTextDidEndEditing_(self, notification):
        field = notification.object()
        if field is self.project_dir_field:
            text = str(self.project_dir_field.stringValue()).strip()
            if text and self._resolve_project_directory(allow_create=True) is None:
                return
            if self.skip_next_project_dir_dirty:
                self.skip_next_project_dir_dirty = False
                return
            self.mark_dirty()
        if field is self.gpx_field:
            text = str(self.gpx_field.stringValue()).strip()
            if text:
                self.gpx_field_manually_changed = True
                if self.handle_gpx_file_selection(show_errors=False):
                    self._select_gpx_journey_source()
                    self.gpx_ready_cache = True
                    self.mark_dirty(immediate=True)
            else:
                self.gpx_field_manually_changed = False
                self.clear_gpx_summary()
                self.mark_dirty()
        if field is self.title_field:
            self.adventureNameCommitted_(self.title_field)
        if field is self.control_file_field:
            self.controlFileCommitted_(self.control_file_field)
        if field is self.music_field:
            self._commit_music_playlist(show_errors=True)

    def controlTextDidChange_(self, notification):
        field = notification.object()
        if field is self.control_table_search_field:
            # Do not select a table row while the NSSearchField field editor is
            # handling keystrokes. Changing the table selection can retire that
            # editor and reset the insertion point after every typed character.
            self._refresh_control_table_search(select_first=False)
            return
        if field in self.parameter_controls.values():
            self._capture_parameter_controls()

    @objc.IBAction
    def fieldChanged_(self, _sender):
        if _sender is self.media_place_names_checkbox:
            enabled = self.media_place_names_checkbox.state() == NSControlStateValueOn
            self.parameters["locations.add_place_names"] = enabled
            self.workflow_assistant_state["place_names_requested"] = enabled
        if _sender is self.media_weather_checkbox:
            enabled = self.media_weather_checkbox.state() == NSControlStateValueOn
            if enabled and not bool(self.parameters.get("weather.enabled", False)):
                access = str(self.parameters.get("weather.access", "free"))
                if access == "customer":
                    credential_id = str(self.parameters.get("weather.credential_id", "default"))
                    if not request_open_meteo_api_key(credential_id):
                        self.media_weather_checkbox.setState_(NSControlStateValueOff)
                        return
                elif not confirm_alert(
                    "Enable historical weather?",
                    "myCamino will send media coordinates and exposure times to Open-Meteo. "
                    "The free endpoint is for non-commercial use, has usage limits, and requires attribution.",
                    "Enable",
                    "Cancel",
                ):
                    self.media_weather_checkbox.setState_(NSControlStateValueOff)
                    return
            self.parameters["weather.enabled"] = enabled
            self.weather_consent = (
                str(self.parameters.get("weather.access", "free")).casefold()
                if enabled
                else "disabled"
            )
        self.mark_dirty()
        host = getattr(self, "adventure_map_host", None)
        if host is not None:
            host.adoptAdvancedInterfaceParameters_weatherConsent_(
                dict(self.parameters), self.weather_consent
            )

    def textDidChange_(self, _notification):
        self.mark_dirty()

    @objc.python_method
    def retire_for_workspace(self):
        """Make an old project inert without releasing a live native callback graph."""
        if self.lifecycle_retired:
            return
        # The map owns this shared document, so it must not be retired here.
        self.gpx_editor_controller = None
        self.lifecycle_retired_windows = retire_owned_windows(self)
        self.lifecycle_retired = True
        self.adventure_map_host = None
        self._stop_project_media_watcher()
        self.cancel_adventure_autosave()
        network_availability.remove_listener(self._network_state_changed)
        if self.notification_center is not None:
            self.notification_center.removeObserver_(self)
        NSObject.cancelPreviousPerformRequestsWithTarget_(self)
        for name, value in list(vars(self).items()):
            if isinstance(value, NSTimer):
                value.invalidate()
            elif name.endswith("cancel_event") and value is not None:
                value.set()
        self.status_refresh_generation += 1
        self.plot_selection_analysis_token += 1
        self.slideshow_dependency_preflight_generation += 1
        self.project_status_processing_gate.set()
        self.control_table_preview_shutdown = True
        self._invalidate_control_preview_requests(clear_memory=True)
        self.control_table_preview_executor.shutdown(wait=False, cancel_futures=True)
        self.close_media_viewer()
        if self.slideshow_process is not None and self.slideshow_process.poll() is None:
            self.slideshow_process.terminate()
        if NSApp().modalWindow() in self.lifecycle_retired_windows:
            NSApp().abortModal()
        # Stop Demo can be called by a button in this graph. Always cross an
        # event-loop boundary before detaching its old contents.
        self.performSelector_withObject_afterDelay_("releaseRetiredModels:", None, 0.25)

    def releaseRetiredModels_(self, _sender):
        if not self.lifecycle_retired:
            return
        threads = list(self.lifecycle_status_threads)
        threads.extend(value for name, value in vars(self).items()
                       if name.endswith("_thread") and isinstance(value, threading.Thread))
        if any(thread.is_alive() for thread in threads):
            self.performSelector_withObject_afterDelay_("releaseRetiredModels:", None, 0.25)
            return
        # Keep native wrappers/delegates for PyObjC close safety, but discard
        # project models, image caches and the retired windows' contents.
        for value in vars(self).values():
            if isinstance(value, NSTableView):
                value.setDataSource_(None)
                value.setDelegate_(None)
            elif isinstance(value, NSImageView):
                value.setImage_(None)
        for window in self.lifecycle_retired_windows:
            window.setContentView_(NSView.alloc().initWithFrame_(window.contentView().bounds()))
        for name, value in list(vars(self).items()):
            if name.endswith(("_cache", "_rows", "_items", "_undo_stack", "_redo_stack")) or name == "rows":
                if hasattr(value, "clear"):
                    value.clear()
        self.plot_selection_context = None
        self.media_update_plan = None
        self.control_file_update_plan = None
        self.media_update_pending_plan = None
        if self.geolocations_text_view is not None:
            self.geolocations_text_view.setString_("")
        self.lifecycle_status_threads = []

    def shutdown(self):
        from cocoa_adventure_export import reset_adventure_export
        reset_adventure_export(self)
        network_availability.remove_listener(self._network_state_changed)
        self._stop_project_media_watcher()
        self.cancel_adventure_autosave()
        self.control_table_preview_shutdown = True
        self._invalidate_control_preview_requests(clear_memory=True)
        self.control_table_preview_executor.shutdown(wait=False, cancel_futures=True)
        if self.parameter_editor_controller is not None:
            try:
                self.parameter_editor_controller.close()
            except Exception:
                pass
            self.parameter_editor_controller = None
        if self.parameter_window is not None:
            try:
                self.parameter_window.setDelegate_(None)
                self.parameter_window.orderOut_(None)
                self.parameter_window.close()
            except Exception:
                pass
            self.parameter_window = None
            self.parameter_window_delegate = None
        if self.slideshow_process is not None and self.slideshow_process.poll() is None:
            try:
                self.slideshow_process.terminate()
            except Exception:
                pass
            self.slideshow_process = None
        if getattr(self, "notification_center", None) is not None:
            self.notification_center.removeObserver_(self)
            self.notification_center = None
        if self.geolocations_window is not None:
            try:
                self.geolocations_window.setDelegate_(None)
                self.geolocations_window.orderOut_(None)
                self.geolocations_window.close()
            except Exception:
                pass
            self.geolocations_window = None
            self.geolocations_window_delegate = None
        if self.media_browser_window is not None:
            try:
                self.media_browser_window.setDelegate_(None)
                self.media_browser_window.orderOut_(None)
                self.media_browser_window.close()
            except Exception:
                pass
            self.media_browser_window = None
            self.media_browser_window_delegate = None
        if self.media_update_preview_window is not None:
            try:
                self.media_update_preview_window.orderOut_(None)
                self.media_update_preview_window.close()
            except Exception:
                pass
            self.media_update_preview_window = None
            self.media_update_preview_table = None
            self.media_update_preview_data_source = None
            self.media_update_preview_filter_popup = None
            self.media_update_preview_hint = None
            self.media_update_preview_visible_items = []
        self.media_viewer = None
        if self.control_table_window is not None:
            try:
                if self.control_table_search_field is not None:
                    self.control_table_search_field.setDelegate_(None)
                self.control_table_window.setDelegate_(None)
                self.control_table_window.orderOut_(None)
                self.control_table_window.close()
            except Exception:
                pass
            self.control_table_window = None
            self.control_table_window_delegate = None
            self.control_table_view = None
            self.control_table_data_source = None
            self.control_table_help_button = None
            self.control_table_search_field = None
            self.control_table_search_status = None
            self.control_table_search_matches = []
        if self.music_directive_help_window is not None:
            try:
                self.music_directive_help_window.orderOut_(None)
                self.music_directive_help_window.close()
            except Exception:
                pass
            self.music_directive_help_window = None
            self.music_directive_help_text = None
        if self.control_directive_help_window is not None:
            try:
                self.control_directive_help_window.orderOut_(None)
                self.control_directive_help_window.close()
            except Exception:
                pass
            self.control_directive_help_window = None
            self.control_directive_help_text = None
        if self.caption_directive_help_window is not None:
            try:
                self.caption_directive_help_window.orderOut_(None)
                self.caption_directive_help_window.close()
            except Exception:
                pass
            self.caption_directive_help_window = None
            self.caption_directive_help_text = None
        if self.main_help_window is not None:
            try:
                self.main_help_window.orderOut_(None)
                self.main_help_window.close()
            except Exception:
                pass
            self.main_help_window = None
        for document_window in self.license_document_windows.values():
            try:
                document_window.orderOut_(None)
                document_window.close()
            except Exception:
                pass
        self.license_document_windows.clear()
        if self.album_selection_window is not None:
            try:
                NSApp().stopModal()
            except Exception:
                pass
            self._cleanup_album_selection_window()
        if self.plot_viewer_window is not None:
            self.plot_viewer_window.setDelegate_(None)
            self.plot_viewer_window.orderOut_(None)
            self._release_plot_viewer_references(self.plot_viewer_window)

    @objc.python_method
    def show(self, present_window=True):
        if present_window:
            self.window.center()
            self.window.makeKeyAndOrderFront_(None)
        if self.startup_project_file is not None and self.startup_project_file.exists():
            startup_file = self.startup_project_file.resolve()
            loaded = self.load_project_configuration(startup_file)
            if loaded:
                self.window.makeFirstResponder_(self.title_field)
                return
        if self.startup_project_directory is not None:
            if self._activate_project_directory(self.startup_project_directory, allow_create=True):
                self.window.makeFirstResponder_(self.title_field)
                return
        self.window.makeFirstResponder_(self.project_dir_field)


def build_full_gui_menu(controller, window_menu_coordinator=None):
    main_menu = NSMenu.alloc().initWithTitle_("Main Menu")
    app_menu = add_menu(main_menu, "myCamino")
    app_menu.addItem_(menu_item("About myCamino", "showAbout:", controller))
    app_menu.addItem_(menu_item("Settings…", "showParameterEditor:", controller, ",", NSEventModifierFlagCommand))
    app_menu.addItem_(NSMenuItem.separatorItem())
    app_menu.addItem_(menu_item("License", "showProjectLicense:", controller))
    app_menu.addItem_(menu_item("App Store Distribution Exception", "showAppStoreException:", controller))
    app_menu.addItem_(menu_item("App Store EULA Draft", "showAppStoreEULA:", controller))
    app_menu.addItem_(menu_item("Contributor Agreement", "showContributorAgreement:", controller))
    app_menu.addItem_(menu_item("Third-Party Notices", "showThirdPartyNotices:", controller))
    install_application_news(app_menu)
    app_menu.addItem_(NSMenuItem.separatorItem())
    app_menu.addItem_(menu_item("Quit myCamino", "terminate:", NSApp(), "q", NSEventModifierFlagCommand))

    file_menu = add_menu(main_menu, "File")
    file_menu.addItem_(menu_item("Open Adventure or Project…", "chooseProjectDirectory:", controller, "o", NSEventModifierFlagCommand))
    file_menu.addItem_(menu_item("Save Adventure", "editAdventure:", controller, "s", NSEventModifierFlagCommand))

    adventure_menu = add_menu(main_menu, "Adventure")
    adventure_menu.addItem_(menu_item("Adventure Properties…", "showAdventureProperties:", controller))
    adventure_menu.addItem_(menu_item("Diary Export…", "exportPdfSummary:", controller))

    track_menu = add_menu(main_menu, "Track")
    track_menu.addItem_(menu_item("Choose GPX Files…", "selectGPXFile:", controller))
    track_menu.addItem_(menu_item("Add and Edit Tracks", "addAndEditTracks:", controller))
    track_menu.addItem_(menu_item("Create Tracks from Media", "createTracksFromPhotos:", controller))
    track_menu.addItem_(menu_item("Assign to Stage…", "assignToStage:", controller))
    track_menu.addItem_(menu_item("Save Selected Tracks As…", "saveSelectedTracksMenu:", controller))

    media_menu = add_menu(main_menu, "Media")
    for title, action in (
        ("Import Media…", "importMediaFiles:"),
        ("View Media", "viewMediaFiles:"),
        ("Reveal Media Folder", "editMediaFiles:"),
        ("Add Place Names", "getPlaceNames:"),
        ("Add Historical Weather", "addHistoricalWeatherMenu:"),
        ("Update Metadata", "updateMediaMetadata:"),
    ):
        media_menu.addItem_(menu_item(title, action, controller))
    media_menu.addItem_(NSMenuItem.separatorItem())
    media_menu.addItem_(menu_item("Media Settings…", "showMediaSettingsMenu:", controller))

    maps_menu = add_menu(main_menu, "Maps")
    for title, action in (
        ("Generate and Update Maps…", "makePlots:"),
        ("View Maps", "viewPlots:"),
        ("Reveal Maps", "editPlots:"),
        ("Cancel Generation", "cancelMakePlots:"),
    ):
        maps_menu.addItem_(menu_item(title, action, controller))
    maps_menu.addItem_(NSMenuItem.separatorItem())
    maps_menu.addItem_(menu_item("Map Settings…", "showMapSettingsMenu:", controller))

    control_menu = add_menu(main_menu, "Control File")
    for title, action in (
        ("Choose Control File…", "chooseControlFileMenu:"),
        ("Create Control File", "createControlFile:"),
        ("Edit Control File", "editControlFile:"),
        ("Update Control File", "updateControlFile:"),
        ("Reveal Control File", "revealControlFileMenu:"),
    ):
        control_menu.addItem_(menu_item(title, action, controller))

    audio_menu = add_menu(main_menu, "Audio")
    for title, action in (
        ("Enable Audio", "toggleAudioMenu:"),
        ("Choose Music Playlist…", "chooseMusicPlaylist:"),
        ("Create Music Playlist", "createMusicPlaylist:"),
        ("Update Music Playlist", "updateMusicPlaylist:"),
        ("Edit Music Playlist", "editMusicPlaylist:"),
        ("Reveal Music Folder", "openMusicFolder:"),
        ("Choose Narration Playlist…", "chooseNarrationPlaylist:"),
        ("Create Narration Playlist", "createNarrationPlaylist:"),
        ("Update Narration Playlist", "updateNarrationPlaylist:"),
        ("Edit Narration Playlist", "editNarrationPlaylist:"),
        ("Reveal Narration Folder", "openNarrationFolder:"),
        ("Normalize Video Audio", "normalizeVideoAudio:"),
        ("Audio Directive Help", "showMusicDirectiveHelp:"),
    ):
        audio_menu.addItem_(menu_item(title, action, controller))
    audio_menu.addItem_(NSMenuItem.separatorItem())
    audio_menu.addItem_(menu_item("Audio Settings…", "showAudioSettingsMenu:", controller))

    slideshow_menu = add_menu(main_menu, "Slide Show")
    slideshow_menu.addItem_(menu_item("Start", "startSelectedSlideShow:", controller))
    slideshow_menu.addItem_(menu_item("Continue…", "continueSelectedSlideShow:", controller))
    slideshow_menu.addItem_(menu_item("Choose Start Position…", "editControlFile:", controller))
    slideshow_menu.addItem_(NSMenuItem.separatorItem())
    slideshow_menu.addItem_(menu_item("Slide Show Settings…", "showSlideShowSettingsMenu:", controller))

    window_menu = add_menu(main_menu, "Window")
    coordinator = window_menu_coordinator or WindowMenuCoordinator.alloc().init()
    coordinator.owner = controller
    coordinator.status_provider = controller.window_status_for_window
    coordinator.attach(window_menu)
    controller.native_window_menu_coordinator = coordinator

    help_menu = add_menu(main_menu, "Help")
    help_menu.addItem_(menu_item("Quick Start", "showQuickStart:", controller))
    help_menu.addItem_(menu_item("myCamino Help", "showMainHelp:", controller))
    help_menu.addItem_(menu_item("Control File Help", "showControlDirectiveHelp:", controller))
    help_menu.addItem_(menu_item("Music and Narration Help", "showMusicDirectiveHelp:", controller))
    return main_menu


class GPSTrackShowGUIAppDelegate(NSObject):
    """Application delegate."""

    def initWithProjectDirectory_projectFile_(self, project_directory, project_file):
        self = objc.super(GPSTrackShowGUIAppDelegate, self).init()
        if self is None:
            return None
        self.project_directory = project_directory
        self.project_file = project_file
        return self

    def applicationDidFinishLaunching_(self, _notification):
        configure_mycamino_branding(bundled_resource_path("MyCaminoLogo-ohneText.png"))
        self.controller = GPXTrackerController.alloc().initWithProjectDirectory_projectFile_(self.project_directory, self.project_file)
        self.window_menu_coordinator = WindowMenuCoordinator.alloc().init()
        self.main_menu = build_full_gui_menu(self.controller, self.window_menu_coordinator)
        NSApp().setMainMenu_(self.main_menu)
        self.controller.show()
        NSApp().activateIgnoringOtherApps_(True)
        self.controller.show_first_launch_beta_notice()

    def applicationWillTerminate_(self, _notification):
        if getattr(self, "controller", None) is not None:
            self.controller.shutdown()

    def applicationShouldTerminate_(self, _sender):
        controller = getattr(self, "controller", None)
        if controller is None or controller.confirm_close():
            return NSTerminateNow
        return NSTerminateCancel


def build_argument_parser():
    parser = argparse.ArgumentParser(
        prog="GPSTrackShowGUI.py",
        description="Open the myCamino GPS Track Show GUI.",
    )
    parser.add_argument(
        "--project-directory",
        "-p",
        metavar="PDIR",
        help="Optional project directory to preload when the GUI starts.",
    )
    parser.add_argument(
        "--full-gui",
        action="store_true",
        help="Open the full Adventure controls instead of the map-first workspace.",
    )
    parser.add_argument(
        "startup_path",
        nargs="?",
        metavar="ADVENTURE_OR_DIRECTORY",
        help=(
            "Optional Adventure file or project directory. A directory loads its "
            "existing Adventure, asking which one to open when several are present."
        ),
    )
    return parser


def main():
    parser = build_argument_parser()
    args = parser.parse_args()
    try:
        project_directory, adventure_file = resolve_gui_startup_paths(
            args.project_directory,
            args.startup_path,
        )
    except ValueError as exc:
        parser.error(str(exc))

    # AppKit fixes the application-menu title while creating NSApplication.
    # Set the user-facing process name first so source launches do not say Python.
    configure_mycamino_branding()
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    if args.full_gui:
        delegate = GPSTrackShowGUIAppDelegate.alloc().initWithProjectDirectory_projectFile_(
            project_directory,
            adventure_file,
        )
    else:
        from cocoa_adventure_map import AdventureMapAppDelegate
        delegate = AdventureMapAppDelegate.alloc().initWithProjectDirectory_projectFile_(
            project_directory,
            adventure_file,
        )
    app.setDelegate_(delegate)
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
