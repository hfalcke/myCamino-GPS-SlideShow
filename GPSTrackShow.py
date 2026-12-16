#!/usr/bin/env python3
"""Display a GPS-aware photo slideshow on macOS using Cocoa only."""

from __future__ import annotations

import argparse
from collections import OrderedDict
import json
import math
import os
import random
import re
import resource
import signal
import subprocess
import sys
import time
import traceback
import warnings
import textwrap
import threading
from dataclasses import dataclass, replace
from functools import lru_cache
from types import MappingProxyType
from adventure_parameters import normalize_speedometer_mode
from track_name_utils import display_track_name, numbered_track_title
from slideshow_stages import (
    capture_datetime, control_media_datetime, explicit_media_members, filter_hidden_track_lines,
    normalize_track_start, parse_track_context, track_control_start, track_identity, walker_time_position,
)
from datetime import UTC, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Callable, Optional

from runtime_distribution import external_runtime_tool_allowed
from weather_symbols import weather_condition_symbol
from plot_metadata_utils import (
    coordinate_to_pixel,
    extract_coordinate_point,
    lonlat_to_web_mercator,
    media_sidecar_matches_media,
    media_sidecar_path,
    read_photo_metadata,
    read_plot_metadata,
)
from track_timing_utils import haversine_km, timed_points_payload
from track_map_layout_utils import (
    CORNER_ORDER,
    RectTuple,
    best_media_corner_layout,
    best_unframed_media_layout,
    cached_clear_box_options,
    choose_large_overlay_layout,
    clear_corner_rect_options,
    canonical_track_map_name,
    inset_rect,
    large_overlay_layout_options,
    largest_clear_corner_rects,
    map_plot_rect,
    resolve_track_map_variant,
    should_use_large_media_overlay,
)
from elevation_profile_cache import (
    ELEVATION_PROFILE_HEIGHT,
    ELEVATION_PROFILE_PLOT_RECT,
    ELEVATION_PROFILE_WIDTH,
    elevation_profile_cache_is_current,
    elevation_profile_cache_paths,
    elevation_profile_manifest,
    elevation_profile_marker_point,
    elevation_profile_ranges,
    elevation_profile_segments,
    elevation_profile_state_at_distance,
)
from map_overlay import (map_uses_dynamic_overlays, overlay_track_presentation, overlay_track_counts,
                         placement_obstacle_points, scene_from_metadata)
from track_types import TYPE_MARKERS, TYPE_COLORS, normalize_track_type, track_contributes
from track_symbols import draw_cocoa_symbol
from audio_playlist import (
    AUDIO_EXTENSIONS,
    MusicTransportState,
    load_audio_playlist,
    resolve_audio_selection,
)
from video_audio_normalization import (
    NormalizationSettings,
    load_manifest as load_video_normalization_manifest,
    valid_normalized_video,
)
from slideshow_control_format import (
    CaptionDirective,
    CaptionSyntaxError,
    ControlDirective,
    ControlSyntaxError,
    FontDirective,
    FontSyntaxError,
    MusicAction,
    MusicDirective,
    MusicSyntaxError,
    AudioSelectionSyntaxError,
    compile_repeat_ranges,
    control_label_key,
    is_control_directive,
    is_music_directive,
    is_narrator_directive,
    is_play_directive,
    is_disabled_control_line,
    normalize_control_transition,
    parse_caption_directive,
    parse_control_directive,
    parse_font_directive,
    parse_music_directive,
    parse_narrator_directive,
    parse_play_directive,
    repeat_ranges_at_row,
)

try:
    import objc
    from AppKit import (
        NSApp,
        NSApplication,
        NSApplicationActivationPolicyRegular,
        NSAlert,
        NSBackingStoreBuffered,
        NSBezierPath,
        NSBitmapImageFileTypePNG,
        NSBitmapImageRep,
        NSColor,
        NSEvent,
        NSEventMaskKeyDown,
        NSEventMaskKeyUp,
        NSFont,
        NSFontManager,
        NSBoldFontMask,
        NSItalicFontMask,
        NSFontAttributeName,
        NSForegroundColorAttributeName,
        NSGraphicsContext,
        NSAffineTransform,
        NSCompositingOperationSourceOver,
        NSImageAlignCenter,
        NSImageAlignTop,
        NSImage,
        NSImageScaleProportionallyUpOrDown,
        NSImageView,
        NSShadow,
        NSLeftArrowFunctionKey,
        NSMakeRect,
        NSMakeSize,
        NSRightArrowFunctionKey,
        NSRoundLineCapStyle,
        NSRoundLineJoinStyle,
        NSScreen,
        NSSplitView,
        NSDownArrowFunctionKey,
        NSEventModifierFlagCommand,
        NSEventModifierFlagControl,
        NSUpArrowFunctionKey,
        NSView,
        NSViewHeightSizable,
        NSViewWidthSizable,
        NSFloatingWindowLevel,
        NSWindow,
        NSWindowAbove,
        NSWindowCollectionBehaviorFullScreenAuxiliary,
        NSWindowCollectionBehaviorFullScreenPrimary,
        NSWindowStyleMaskClosable,
        NSWindowStyleMaskMiniaturizable,
        NSWindowStyleMaskResizable,
        NSWindowStyleMaskTitled,
    )
    from Foundation import NSData, NSObject, NSString, NSTimer, NSURL
    from PyObjCTools import AppHelper

    try:
        from AVFoundation import AVAssetImageGenerator, AVPlayer, AVURLAsset
        from AVKit import AVPlayerView, AVPlayerViewControlsStyleNone
        from CoreMedia import CMTimeGetSeconds, CMTimeMake

        AVKIT_VIDEO_AVAILABLE = True
    except (ImportError, ModuleNotFoundError):  # pragma: no cover - depends on local environment
        AVKIT_VIDEO_AVAILABLE = False
        AVAssetImageGenerator = None  # type: ignore[assignment]
        AVPlayer = None  # type: ignore[assignment]
        AVPlayerView = None  # type: ignore[assignment]
        AVPlayerViewControlsStyleNone = 0  # type: ignore[assignment]
        AVURLAsset = None  # type: ignore[assignment]
        CMTimeGetSeconds = None  # type: ignore[assignment]
        CMTimeMake = None  # type: ignore[assignment]

    APPKIT_AVAILABLE = True
except (ImportError, ModuleNotFoundError):  # pragma: no cover - depends on local environment
    APPKIT_AVAILABLE = False
    AVKIT_VIDEO_AVAILABLE = False
    objc = None  # type: ignore[assignment]

if objc is not None and hasattr(objc, "ObjCPointerWarning"):
    warnings.filterwarnings("ignore", category=objc.ObjCPointerWarning)


def available_screen_count() -> int:
    """Return the current number of macOS screens when AppKit is available."""
    if not APPKIT_AVAILABLE:
        return 1
    try:
        return len(list(NSScreen.screens()))
    except Exception:
        return 1


def resolve_map_window(requested: Optional[bool], screen_count: int) -> bool:
    """Resolve automatic window mode without requiring AppKit in tests."""
    if requested is not None:
        return bool(requested)
    return int(screen_count) >= 2


def set_runtime_map_window(config: "Config", enabled: bool) -> None:
    """Update the frozen runtime configuration during a live `w` toggle."""
    object.__setattr__(config, "mapwindow", bool(enabled))


def external_jump_command_row(
    payload: object,
    control_file: Path,
    last_sequence: int,
    row_count: int,
) -> Optional[tuple[int, int]]:
    """Validate one editor-to-player jump command."""
    if not isinstance(payload, dict) or payload.get("command") != "jump":
        return None
    try:
        sequence = int(payload.get("sequence", -1))
        command_control = Path(str(payload.get("control_file", ""))).resolve(strict=False)
    except (TypeError, ValueError):
        return None
    row = payload.get("row")
    if (
        sequence <= int(last_sequence)
        or command_control != Path(control_file).resolve(strict=False)
        or not isinstance(row, int)
        or not 0 <= row < int(row_count)
    ):
        return None
    return sequence, row


def external_settings_command(
    payload: object,
    last_sequence: int,
) -> Optional[tuple[int, dict, bool]]:
    """Validate one GUI-to-player live Settings update."""
    if not isinstance(payload, dict) or payload.get("command") != "settings":
        return None
    try:
        sequence = int(payload.get("sequence", -1))
    except (TypeError, ValueError):
        return None
    values = payload.get("values")
    if sequence <= int(last_sequence) or not isinstance(values, dict):
        return None
    return sequence, dict(values), bool(payload.get("restore_display", False))


def external_restart_command(
    payload: object,
    last_sequence: int,
) -> Optional[int]:
    """Validate one GUI request to rebuild the currently active slide."""
    if not isinstance(payload, dict) or payload.get("command") != "restart":
        return None
    try:
        sequence = int(payload.get("sequence", -1))
    except (TypeError, ValueError):
        return None
    return sequence if sequence > int(last_sequence) else None


def should_show_stage_overview_preview(
    has_map_presenter: bool,
    show_with_map_presenter: bool,
    start_fraction: float,
    has_resume_media: bool,
    relation: Optional[str] = None,
) -> bool:
    """Return whether a fresh stage needs its timed overview inset."""
    return (
        (not has_map_presenter or show_with_map_presenter)
        and start_fraction <= 0.0
        and not has_resume_media
        and relation in {None, ""}
    )


def should_restart_time_lapse_stage_at_overview(
    progress: float,
    has_current_media: bool,
    media_cursor: int,
    overview_preview_active: bool,
    relation: Optional[str],
) -> bool:
    """Return whether Back should first restore the current stage overview."""
    return (
        not overview_preview_active
        and relation in {None, ""}
        and (
            float(progress) > 0.0
            or bool(has_current_media)
            or int(media_cursor) > 0
        )
    )


def slideshow_transition_completion_allowed(
    time_lapse_running: bool,
    overview_preview_active: bool,
) -> bool:
    """Allow only the single-window overview to finish during Time-Lapse."""
    return not time_lapse_running or overview_preview_active


DEFAULT_LIST_NAME = "photos-sorted.lst"
TRANSITION_MS = 700
TRANSITION_STEPS = 14
WIPE_TRANSITION_MS = 1000
WIPE_TRANSITION_STEPS = 100
FIRST_STAGE_OVERVIEW_STARTUP_GRACE_SECONDS = 1.0
FULLSCREEN_PLAYBACK_START_TIMEOUT_SECONDS = 3.0
INTRO_AUTO_ADVANCE_SECONDS = 10.0
SLIDESHOW_CHECKPOINT_VERSION = 7
MUSIC_RESUME_STATE_VERSION = 1
DEFAULT_WINDOW_WIDTH = 1280
DEFAULT_WINDOW_HEIGHT = 800
MEMORY_WATCHDOG_INTERVAL_SECONDS = 5.0
HELP_OVERLAY_PERSISTENCE_SECONDS = 5.0
TIME_LAPSE_NAVIGATION_HOLD_SECONDS = 1.0
STAGE_NAVIGATION_SETTLE_SECONDS = 0.300
STAGE_NAVIGATION_PREVIEW_DELAY_SECONDS = 0.025
STAGE_PRESENTATION_CACHE_SIZE = 5
GIBIBYTE = 1024**3
DEFAULT_DOT_COLOR_NAME = "red"
DEFAULT_DOT_SIZE = 6
PILGRIM_FRAME_INTERVAL_SECONDS = 0.1
PILGRIM_MOTION_TOLERANCE_FRACTION = 0.0015
PILGRIM_VISIBLE_SOURCE_RECT = (143.0, 34.0, 230.0, 447.0)
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
KEY_HELP_LINES = [
    "Keys:",
    "space                 start show / next image / pause auto",
    "right / down          next image",
    "left / up             previous image",
    "Cmd + arrows          jump to previous/next stage block",
    "m                     toggle auto/manual mode",
    "e                     toggle elevation profiles",
    "g                     toggle GPS route tracking",
    "z                     toggle Track-Clear/Large Photo mode for this stage",
    "a                     toggle background audio",
    "n                     toggle normalized/original video audio",
    "+ / -                 change duration in auto mode",
    "Cmd-+ / Cmd--         change Time-Lapse block duration",
    "Ctrl-+ / Ctrl--       increase/decrease all playback audio",
    "c                     cycle the presentation header: Full, Off, Simple",
    "s                     open Slide Show settings in the myCamino window",
    "t / T                 next / previous playback style",
    "f                     toggle fullscreen/window mode",
    "w                     toggle single/separate overview windows",
    "d                     swap photo/map displays",
    "D                     toggle memory debug display",
    "i                     show photo metadata overlay",
    "h                     show this key help",
    "Settings              customize header lines, statistics, and background layout",
    "q or Esc              quit",
]
STARTUP_HINT_TEXT = (
    "Press Space or Right Arrow to continue. Press h for keyboard help."
)

COLOR_NAMES = {
    "black": (0.0, 0.0, 0.0, 1.0),
    "white": (1.0, 1.0, 1.0, 1.0),
    "red": (1.0, 0.0, 0.0, 1.0),
    "green": (0.0, 1.0, 0.0, 1.0),
    "blue": (0.0, 0.0, 1.0, 1.0),
    "yellow": (1.0, 1.0, 0.0, 1.0),
    "cyan": (0.0, 1.0, 1.0, 1.0),
    "magenta": (1.0, 0.0, 1.0, 1.0),
    "gray": (0.5, 0.5, 0.5, 1.0),
    "grey": (0.5, 0.5, 0.5, 1.0),
    "orange": (1.0, 0.647, 0.0, 1.0),
}


def bundled_resource_path(filename: str) -> Path:
    """Resolve a development or PyInstaller-bundled data file."""
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return bundle_root / filename


def pilgrim_motion_threshold(width: float, height: float) -> float:
    """Return a resolution-scaled view-space tolerance for visible motion."""
    return max(1.0, math.hypot(max(0.0, width), max(0.0, height)) * PILGRIM_MOTION_TOLERANCE_FRACTION)


@lru_cache(maxsize=128)
def time_lapse_marker_style(configured_style: str, *, overview: bool, source="global", track_type=None) -> str:
    """Use transport symbols on both maps while keeping pilgrims stage-local."""
    normalized = (TYPE_MARKERS[normalize_track_type(track_type)] if source == "track_type"
                  else str(configured_style or "pilgrim").strip().casefold())
    if overview and normalized == "pilgrim":
        return "arrow"
    return normalized if normalized in TYPE_MARKERS.values() else "arrow"


@lru_cache(maxsize=256)
def type_route_color(track_type, colors):
    kind = normalize_track_type(track_type)
    return parse_color_option(dict(colors).get(kind, TYPE_COLORS[kind]), "track type color")


def validated_type_colors(values):
    if values is None:
        values = {}
    if not isinstance(values, dict):
        raise ValueError("Track type colors must be a JSON object of type names and colors.")
    return tuple((kind, parse_color_option(values.get(kind, default), f"{kind} color"))
                 for kind, default in TYPE_COLORS.items())


@dataclass
class PilgrimWalkState:
    """Select retained walk-cycle frames from marker movement over time."""

    frame_index: int = 0
    motion_anchor: Optional[tuple[float, float]] = None
    last_motion_time: Optional[float] = None
    last_frame_time: Optional[float] = None
    stationary: bool = True

    def reset(self) -> None:
        self.frame_index = 0
        self.motion_anchor = None
        self.last_motion_time = None
        self.last_frame_time = None
        self.stationary = True

    def update(
        self,
        position: tuple[float, float],
        now: float,
        motion_threshold: float,
        frame_interval: float = PILGRIM_FRAME_INTERVAL_SECONDS,
    ) -> int:
        if self.motion_anchor is None:
            self.motion_anchor = position
            self.last_motion_time = now
            self.last_frame_time = now
            self.frame_index = 0
            self.stationary = True
            return self.frame_index

        moved = math.hypot(
            position[0] - self.motion_anchor[0],
            position[1] - self.motion_anchor[1],
        ) >= max(0.0, motion_threshold)
        if moved:
            self.motion_anchor = position
            self.last_motion_time = now
            if self.stationary:
                self.stationary = False
                self.frame_index = 3
                self.last_frame_time = now
                return self.frame_index
            elapsed = max(0.0, now - (self.last_frame_time if self.last_frame_time is not None else now))
            interval = max(frame_interval, 1.0e-6)
            # Treat an interval reached within floating-point precision as due.
            steps = math.floor((elapsed + interval * 1.0e-9) / interval)
            if steps:
                self.frame_index = ((max(1, self.frame_index) - 1 + steps) % 8) + 1
                self.last_frame_time = (self.last_frame_time or now) + steps * interval
            return self.frame_index

        if self.last_motion_time is not None and now - self.last_motion_time >= frame_interval:
            self.stationary = True
            self.frame_index = 0
        return self.frame_index


class Transition(str, Enum):
    """Supported slide transition names."""

    BLEND = "BLEND"
    FADE = "FADE"
    SWITCH = "SWITCH"
    EXPAND = "EXPAND"
    WIPE = "WIPE"
    COLLAGE = "COLLAGE"
    QUAD = "QUAD"
    RANDOM = "RANDOM"


def normalize_transition(value: object) -> str:
    """Return the case-insensitive CLI/settings form of a transition name."""
    return str(value).strip().upper()


ENABLED_TRANSITIONS = (
    Transition.BLEND,
    Transition.FADE,
    Transition.SWITCH,
    Transition.EXPAND,
    Transition.COLLAGE,
    Transition.QUAD,
    Transition.RANDOM,
)
PLAYBACK_STYLE_VALUES = (
    "TIME_LAPSE",
    *(transition.value for transition in ENABLED_TRANSITIONS),
)

HEADER_MODES = ("full", "off", "simple")


def normalize_header_mode(value: object) -> str:
    """Return a supported logical-display header mode."""
    mode = str(value or "full").strip().casefold()
    return mode if mode in HEADER_MODES else "full"

RANDOM_TRANSITIONS = (
    Transition.BLEND,
    Transition.FADE,
    Transition.SWITCH,
    Transition.EXPAND,
    Transition.COLLAGE,
    Transition.QUAD,
)


@dataclass(frozen=True)
class Config:
    """Parsed command-line configuration."""

    photodir: Path
    inputlist: Path
    start_track: int
    duration: float
    transition_duration_ms: int
    transition: Transition
    initial_style: str
    background_color: tuple[float, float, float, float]
    dot_color: tuple[float, float, float, float]
    dot_size: int
    arrow_length: float
    font_color: tuple[float, float, float, float]
    font_size: int
    font_family: str
    font_style: str
    mapwindow: bool
    join_windows: bool
    end_behavior: str
    photo_geometry: Optional[str]
    map_geometry: Optional[str]
    fullscreen: bool
    window_swap: bool
    clock: bool
    speedometer: str | bool
    weather: bool
    weather_condition_icon: bool
    weather_primary: str
    weather_secondary: str
    header_mode: str
    map_header_enabled: bool
    header_stage_name: bool
    header_track_details: bool
    header_place_name: bool
    header_track_stats: bool
    header_background: str
    header_shadow_color: tuple[float, float, float, float]
    elevation_profile: bool
    dual_screen_route_tracking: bool
    debug: bool
    keypressed: bool
    collage_size_min: float
    collage_size_max: float
    collage_max_images: int
    trackdir: Optional[Path] = None
    time_lapse_stages: bool = False
    time_lapse_duration: float = 30.0
    time_lapse_media_min_fraction: float = 0.5
    time_lapse_adaptive_media_overlap: bool = True
    time_lapse_marker: str = "pilgrim"
    time_lapse_marker_source: str = "track_type"
    track_type_colors: tuple = tuple(TYPE_COLORS.items())
    time_lapse_overview_as_media: bool = True
    time_lapse_overview_on_stage_map_dual: bool = True
    track_map_before_media: bool = False
    resume_index: Optional[int] = None
    resume_progress: Optional[float] = None
    resume_media_index: Optional[int] = None
    resume_phase: Optional[str] = None
    resume_track_start: Optional[dict] = None
    resume_audio_state: Optional[dict] = None
    resume_narration_state: Optional[dict] = None
    resume_control_state: Optional[dict] = None
    state_file: Optional[Path] = None
    command_file: Optional[Path] = None
    music_source: Optional[Path] = None
    music_playlist: Optional[Path] = None
    narration_source: Optional[Path] = None
    narration_playlist: Optional[Path] = None
    audio_crossfade_seconds: float = 2.0
    music_volume_percent: float = 65.0
    video_volume_percent: float = 100.0
    narration_volume_percent: float = 100.0
    session_volume_percent: float = 100.0
    narration_music_behavior: str = "reduce"
    narration_music_reduction_percent: float = 25.0
    narration_video_reduction_percent: float = 25.0
    narration_transition_seconds: float = 0.25
    use_normalized_videos: bool = True
    video_normalization_target_lufs: float = -16.0
    video_normalization_max_boost_db: float = 12.0
    video_normalization_true_peak_db: float = -1.5
    gpx_overlay_mode: str = "line"
    header_stage_name_style: str = "bold"
    header_stage_statistics_style: str = "italic"
    header_location_style: str = "regular"
    media_overlay_mode: str = "dots"
    route_color: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0)
    route_width: float = 4.0
    endpoint_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)
    endpoint_size: float = 0.0
    media_point_color: tuple[float, float, float, float] = (0.0, 0.4, 1.0, 1.0)
    media_point_size: float = 12.0
    dynamic_map_header: bool = True
    map_header_color: tuple[float, float, float, float] = (1.0, 1.0, 1.0, 1.0)
    map_header_font_factor: float = 2.2
    track_title_mode: str = "endpoint_places"
    track_name_prefix: str = ""
    title_number: str = "stage"
    title_number_format: str = "period"
    include_hidden_tracks: bool = False
    adventure_title: str = ""
    adventure_description: str = ""
    adventure_title_image: Optional[Path] = None

    @property
    def time_lapse_media_max_fraction(self) -> float:
        """Compatibility alias for adventures and callers using the old name."""
        return self.time_lapse_media_min_fraction


@dataclass(frozen=True)
class PhotoListEntry:
    """One parsed photo line from the input list."""

    source_name: str
    time_text: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]
    place: Optional[str]


@dataclass(frozen=True)
class CaptionFontState:
    size: float
    style: str
    family: str


@dataclass(frozen=True)
class SlideshowHeaderState:
    """Immutable content shared by every enabled header renderer."""

    generation: int
    title: str
    secondary_lines: tuple[str, ...]
    place: Optional[str]
    metrics: tuple[str, ...]
    metadata: Optional[dict]
    clock_time: Optional[tuple[int, int]]
    clock_date_text: Optional[str]
    weekday_text: str
    calendar_date_text: str
    running_speed_kmh: Optional[float]
    speedometer_maximum_kmh: Optional[float]
    weather: Optional[dict]
    visible: bool
    clock_visible: bool
    speedometer_visible: bool
    weather_visible: bool
    weather_primary: str
    weather_secondary: str
    weather_condition_icon: bool
    font_size: float
    font_family: str
    font_style: str
    font_color: tuple[float, float, float, float]
    font_factor: float
    background_style: str
    background_color: tuple[float, float, float, float]
    shadow_color: tuple[float, float, float, float]
    place_variants: tuple[str, ...] = ()
    central_styles: tuple[str, str, str] = ("bold", "italic", "regular")
    layout_components: tuple[tuple[str, bool], ...] = ()
    layout_metrics: tuple[str, ...] = ()
    date_visible: bool = False

    @property
    def lines(self) -> tuple[str, ...]:
        return (self.title,) + self.secondary_lines


@dataclass(frozen=True)
class WindowTarget:
    """One rendered image update for a presenter."""

    presenter_name: str
    image: object
    transition: Transition
    clock_time: Optional[tuple[int, int]] = None
    clock_date_text: Optional[str] = None
    running_speed_kmh: Optional[float] = None
    speedometer_maximum_kmh: Optional[float] = None
    weather: Optional[dict] = None
    place_text: Optional[str] = None
    info_text: Optional[str] = None
    photo_identity: Optional[str] = None
    video_path: Optional[Path] = None
    video_duration: Optional[float] = None
    header_lines: tuple[str, ...] = ()
    header_metrics: tuple[str, ...] = ()
    header_metadata: Optional[dict] = None
    caption: Optional[CaptionDirective] = None
    caption_font: Optional[CaptionFontState] = None
    map_metadata: Optional[dict] = None
    elevation_profile_image: object = None
    elevation_profile_metadata: Optional[dict] = None
    profile_pilgrim_marker: Optional[tuple[float, float]] = None
    profile_media_marker: Optional[tuple[float, float]] = None
    place_variants: tuple[str, ...] = ()


@dataclass
class DisplayState:
    """One currently displayed slideshow state."""

    targets: list[WindowTarget]
    next_callback: Optional[Callable[[], None]]
    auto_delay: Optional[float]
    description: str
    playlist_index: int


@dataclass
class TimeLapseStage:
    """A #Map block and its media rows prepared for animated playback."""

    map_index: int
    next_index: int
    map_filename: str
    date_text: Optional[str]
    media_indexes: list[int]
    media_entries: list[PhotoListEntry]
    media_date_texts: list[Optional[str]]
    relation: Optional[str] = None
    next_date_text: Optional[str] = None
    member_contexts: tuple = ()


@dataclass(frozen=True)
class StageDescriptor:
    """One map-backed display stage with stable control-file indexes."""

    map_index: int
    next_index: int
    directive: MapDirective
    date_text: Optional[str]
    media_indexes: tuple[int, ...]
    member_contexts: tuple = ()


@dataclass
class StagePresentationCacheEntry:
    """Heavy assets retained for one recently visited stage."""

    signature: tuple
    map_path: Path
    image: object
    metadata: Optional[dict]
    rendered_image: object = None
    profile_map_image: object = None
    rendered_overview: object = None
    elevation_profile: object = None
    time_lapse_stage: Optional[TimeLapseStage] = None
    time_lapse_points: Optional[list[dict]] = None
    media_datetimes: Optional[dict[int, datetime]] = None
    media_queue: Optional[list[tuple[float, int, PhotoListEntry]]] = None
    media_holds: Optional[dict] = None
    intro_clock_signature: Optional[tuple] = None
    intro_clock_values: tuple[Optional[tuple[int, int]], Optional[str]] = (None, None)


def adjacent_stage_descriptor_index(
    stages: list[StageDescriptor],
    current_stage_index: Optional[int],
    forward: bool,
) -> Optional[int]:
    """Return a neighboring preparsed stage without rescanning control lines."""
    if not stages:
        return None
    if current_stage_index is None:
        return 0 if forward else None
    candidate = int(current_stage_index) + (1 if forward else -1)
    return candidate if 0 <= candidate < len(stages) else None


def stage_preview_route_points(metadata: object, summary_row: object) -> list[dict]:
    """Return lightweight route points, falling back to summary endpoints."""
    points = timed_points_from_metadata(metadata if isinstance(metadata, dict) else None)
    if points:
        return points
    row = summary_row if isinstance(summary_row, dict) else {}
    result = []
    for key in ("start_point", "first_point", "end_point", "last_point"):
        value = row.get(key)
        latitude, longitude = extract_coordinate_point(value)
        if latitude is None or longitude is None:
            continue
        point = {"lat": latitude, "lon": longitude}
        if not result or point != result[-1]:
            result.append(point)
    return result


class PlaybackPhase(str, Enum):
    """Logical state used for deterministic cursor navigation and resume."""

    INTRO_INFO = "intro_info"
    INTRO_OVERVIEW = "intro_overview"
    STAGE_MAP = "stage_map"
    STAGE_OVERVIEW = "stage_overview"
    ELEVATION_PROFILE = "elevation_profile"
    MEDIA = "media"
    TIME_LAPSE = "time_lapse"


def normalize_time_lapse_resume_phase(value: Optional[str]) -> Optional[str]:
    """Map the former Time-Lapse Stage Map state to the new overview phase."""
    if value == PlaybackPhase.STAGE_MAP.value:
        return PlaybackPhase.STAGE_OVERVIEW.value
    return value


def should_restart_time_lapse_stage_intro(
    resume_phase: Optional[str],
    progress: float,
    relation: Optional[str],
) -> bool:
    """Treat a saved Time-Lapse position at 0% as the stage boundary."""
    return (
        resume_phase == PlaybackPhase.TIME_LAPSE.value
        and relation is None
        and float(progress) <= 0.0
    )


def should_restart_slideshow(end_behavior: str, completed_replays: int) -> bool:
    """Return whether the completed show should restart at its title slide."""
    behavior = str(end_behavior).strip().casefold()
    if behavior == "loop_forever":
        return True
    return behavior == "loop_once" and int(completed_replays) < 1


def time_lapse_overview_display_seconds(
    media_duration: float,
    first_overview: bool,
) -> float:
    """Keep the first overview visible after native windows finish settling."""
    return max(0.0, float(media_duration)) + (
        FIRST_STAGE_OVERVIEW_STARTUP_GRACE_SECONDS if first_overview else 0.0
    )


@dataclass(frozen=True)
class MapDirective:
    """One normal or adjacent-day map directive from a control file."""

    keyword: str
    filename: str
    relation: Optional[str] = None

    @property
    def is_special(self) -> bool:
        return self.relation is not None


def parse_map_directive(line: str) -> Optional[MapDirective]:
    """Parse map directives while keeping adjacent-day maps distinct."""
    content = str(line).strip()
    for keyword, relation in (
        ("#MapBefore:", "Day before"),
        ("#MapAfter:", "Day after"),
        ("#MediaMap:", ""),
        ("#Map:", None),
    ):
        if content.startswith(keyword):
            filename = content[len(keyword) :].strip()
            return MapDirective(keyword[:-1], filename, relation) if filename else None
    return None


def is_normal_map_directive(line: str) -> bool:
    """Return whether a line advances the journey by one regular stage."""
    directive = parse_map_directive(line)
    return directive is not None and not directive.is_special


def adjacent_stage_map_index(
    lines: list[str],
    current_index: int,
    forward: bool,
) -> Optional[int]:
    """Return the next or previous map row relative to the active stage."""
    map_indexes = [
        index
        for index, line in enumerate(lines)
        if parse_map_directive(line) is not None
    ]
    if not map_indexes:
        return None
    bounded_index = max(-1, min(int(current_index), len(lines) - 1))
    current_stage = next(
        (index for index in reversed(map_indexes) if index <= bounded_index),
        None,
    )
    if forward:
        threshold = current_stage if current_stage is not None else bounded_index
        return next((index for index in map_indexes if index > threshold), None)
    if current_stage is None:
        return None
    return next(
        (index for index in reversed(map_indexes) if index < current_stage),
        None,
    )


def previous_displayable_playlist_index(lines: list[str], before_index: int) -> Optional[int]:
    """Find the previous map or media row without retaining rendered images."""
    for index in range(min(before_index - 1, len(lines) - 1), -1, -1):
        line = lines[index]
        if parse_map_directive(line) is not None or not line.startswith("#"):
            return index
    return None


def parse_stage_descriptors(lines: list[str]) -> list[StageDescriptor]:
    """Preparse map blocks so navigation never has to infer stage boundaries."""
    stages: list[StageDescriptor] = []
    current_date = None
    map_rows: list[tuple[int, MapDirective, Optional[str]]] = []
    for index, line in enumerate(lines):
        content = line.strip()
        if content.startswith("#Datum:"):
            current_date = content.partition(":")[2].strip()
        directive = parse_map_directive(line)
        if directive is not None:
            map_rows.append((index, directive, current_date))
    for position, (map_index, directive, date_text) in enumerate(map_rows):
        next_index = map_rows[position + 1][0] if position + 1 < len(map_rows) else len(lines)
        media_indexes = tuple(
            index
            for index in range(map_index + 1, next_index)
            if not lines[index].startswith("#")
        )
        stages.append(
            StageDescriptor(
                map_index,
                next_index,
                directive,
                date_text,
                media_indexes,
                tuple(context for index in range(map_index + 1, next_index)
                      if (context := parse_track_context(lines[index])) is not None),
            )
        )
    return stages


def stage_index_for_playlist_row(stages: list[StageDescriptor], row_index: int) -> Optional[int]:
    """Return the stage containing one control-file row."""
    for index, stage in enumerate(stages):
        if stage.map_index <= row_index < stage.next_index:
            return index
    return None


def parse_args(argv: list[str]) -> Config:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        prog="GPSTrackShow.py",
        description="Show a GPS/photo slideshow with optional map window on macOS.",
        epilog="\n".join(KEY_HELP_LINES),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("photodir", type=Path, help="Directory containing images, JSON files, and list file.")
    parser.add_argument(
        "--inputlist",
        "-i",
        type=Path,
        default=None,
        help=f"Input list file (default: photodir/{DEFAULT_LIST_NAME}).",
    )
    parser.add_argument(
        "--trackdir",
        type=Path,
        default=None,
        help="Directory containing overview/track map images and their JSON sidecars (default: photodir).",
    )
    parser.add_argument(
        "--start",
        type=int,
        default=1,
        help="Start with the Nth track map in the input sequence (1 = first track).",
    )
    parser.add_argument("--resume-index", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--resume-progress", type=float, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--resume-media-index", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--resume-track-start", type=json.loads, default=None, help=argparse.SUPPRESS)
    parser.add_argument(
        "--resume-phase",
        choices=[phase.value for phase in PlaybackPhase],
        default=None,
        help=argparse.SUPPRESS,
    )
    parser.add_argument("--resume-audio-state", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--resume-narration-state", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--resume-control-state", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--state-file", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--command-file", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--adventure-title", default="", help="Adventure title shown on the introductory slide.")
    parser.add_argument("--adventure-description", default="", help="Adventure description shown on the introductory slide.")
    parser.add_argument(
        "--adventure-title-image",
        type=Path,
        default=None,
        help="Optional title image shown below the introductory description.",
    )
    parser.add_argument("--music", type=Path, default=None, help="One audio file or a directory of background music.")
    parser.add_argument("--music-playlist", type=Path, default=None, help="Optional $label playlist for a music directory.")
    parser.add_argument("--narration", type=Path, default=None, help="Directory containing narrator audio.")
    parser.add_argument("--narration-playlist", type=Path, default=None, help="Optional $label playlist for narrator audio.")
    parser.add_argument("--audio-crossfade-seconds", type=float, default=2.0, help="Seconds used to crossfade music titles and #MUSIC transport changes (default: 2).")
    parser.add_argument("--music-volume-percent", type=float, default=65.0, help="Maximum background-music level in percent (default: 65).")
    parser.add_argument("--video-volume-percent", type=float, default=100.0, help="Video playback level in percent (default: 100).")
    parser.add_argument("--narration-volume-percent", type=float, default=100.0, help="Narrator playback level in percent (default: 100).")
    parser.add_argument("--narration-music-behavior", choices=("parallel", "reduce", "pause"), default="reduce", help="Music behavior while narration is active (default: reduce).")
    parser.add_argument("--narration-music-reduction-percent", type=float, default=25.0, help="Music level while narration speaks (default: 25).")
    parser.add_argument("--narration-video-reduction-percent", type=float, default=25.0, help="Video-audio level while narration speaks (default: 25).")
    parser.add_argument("--narration-transition-seconds", type=float, default=0.25, help="Narrator fade/crossfade duration (default: 0.25).")
    parser.add_argument("--use-normalized-videos", action="store_true", default=True, help="Prefer current generated videos with normalized audio (default).")
    parser.add_argument("--no-normalized-videos", action="store_false", dest="use_normalized_videos", help="Use original videos at startup.")
    parser.add_argument("--video-normalization-target-lufs", type=float, default=-16.0, help=argparse.SUPPRESS)
    parser.add_argument("--video-normalization-max-boost-db", type=float, default=12.0, help=argparse.SUPPRESS)
    parser.add_argument("--video-normalization-true-peak-db", type=float, default=-1.5, help=argparse.SUPPRESS)
    parser.add_argument("--duration", "-d", type=float, default=3.0, help="Seconds per main slide.")
    parser.add_argument("--transition-duration-ms", type=int, default=TRANSITION_MS, help="Animated transition duration in milliseconds.")
    parser.add_argument(
        "--time-lapse-stages",
        action="store_true",
        help="Play regular map stages as GPS time-lapses and adjacent-day stages as static maps.",
    )
    parser.add_argument("--time-lapse-duration", type=float, default=30.0, help="Seconds of active arrow motion per time-lapse stage (default: 30).")
    parser.add_argument("--speedometer", type=normalize_speedometer_mode, choices=("on", "off", "timelapse"), default="timelapse", help="Show recorded running speed: on, off, or timelapse only (default: timelapse).")
    parser.add_argument("--weather", choices=("on", "off"), default="on", help="Show historical weather stored in media sidecars (default: on).")
    parser.add_argument("--weather-condition-icon", choices=("on", "off"), default="on", help="Show a WMO condition icon with historical weather (default: on).")
    parser.add_argument("--weather-primary", choices=("none", "temperature", "wind", "precipitation", "humidity", "pressure", "cloud_cover"), default="temperature")
    parser.add_argument("--weather-secondary", choices=("none", "temperature", "wind", "precipitation", "humidity", "pressure", "cloud_cover"), default="none")
    parser.add_argument("--header-mode", choices=HEADER_MODES, default="full", help="Initial header mode on the logical media display (default: full).")
    parser.add_argument("--map-header", choices=("on", "off"), default="on", help="Show the full header on the logical map display (default: on).")
    parser.add_argument(
        "--time-lapse-media-min-fraction",
        "--time-lapse-media-max-fraction",
        dest="time_lapse_media_min_fraction",
        type=float,
        default=0.5,
        help="Preferred minimum framed-media size relative to the window; media grows to the largest track-free corner (default: 0.5).",
    )
    parser.add_argument(
        "--time-lapse-adaptive-media-overlap",
        action="store_true",
        default=True,
        help="Enlarge small Time-Lapse media over the route when necessary (default).",
    )
    parser.add_argument(
        "--no-time-lapse-adaptive-media-overlap",
        action="store_false",
        dest="time_lapse_adaptive_media_overlap",
        help="Keep Time-Lapse media inside track-clear areas unless z overrides the stage.",
    )
    parser.add_argument(
        "--time-lapse-marker",
        choices=("pilgrim", "bike", "car", "plane", "arrow"),
        default="pilgrim",
        help="Moving Time-Lapse marker: pilgrim, bicycle, car, airplane, or arrow (default: pilgrim).",
    )
    parser.add_argument("--time-lapse-marker-source", choices=("track_type", "global"), default="track_type",
                        help="Choose markers by GPX track type or use the global marker override.")
    parser.add_argument("--track-type-colors", type=json.loads, default=TYPE_COLORS,
                        help="JSON mapping of GPX track types to route/symbol colors.")
    parser.add_argument(
        "--time-lapse-overview-fullscreen",
        action="store_false",
        dest="time_lapse_overview_as_media",
        default=True,
        help="In single-window Time-Lapse mode, show the stage overview full-screen instead of framed over the track map.",
    )
    parser.add_argument(
        "--time-lapse-overview-on-stage-map-dual",
        action="store_true",
        default=True,
        help="Also show the stage overview inset when a separate overview display is active (default).",
    )
    parser.add_argument(
        "--no-time-lapse-overview-on-stage-map-dual",
        action="store_false",
        dest="time_lapse_overview_on_stage_map_dual",
        help="In dual-display mode, keep the overview only on the overview display.",
    )
    parser.add_argument(
        "--track-map-before-media",
        action="store_true",
        help="In single-window Standard mode, show the marked track map before each photo or video.",
    )
    parser.add_argument(
        "--transition",
        "-t",
        type=normalize_transition,
        choices=PLAYBACK_STYLE_VALUES,
        default="TIME_LAPSE",
        help="Initial playback style (case-insensitive).",
    )
    parser.add_argument("--background-color", default="black", help="Background color.")
    parser.add_argument("--header-stage-name", choices=("on", "off"), default="on", help="Show the stage name in the centered slide-show header.")
    parser.add_argument("--header-track-details", choices=("on", "off"), default="on", help="Show track length, duration, ascent, and descent in the centered slide-show header.")
    parser.add_argument("--header-place-name", choices=("on", "off"), default="on", help="Show the current place in the centered slide-show header.")
    parser.add_argument("--header-track-stats", choices=("on", "off"), default="on", help="Show track statistics at the right of the slide-show header.")
    for option, default in (("stage-name", "bold"), ("stage-statistics", "italic"), ("location", "regular")):
        parser.add_argument(f"--header-{option}-style", choices=("regular", "bold", "italic", "bold-italic"), default=default)
    parser.add_argument("--header-background", choices=("black", "transparent", "off"), default="black", help="Header layout for all media and maps; black uses the selected background color and fits content below it, while transparent and off remain full-frame.")
    parser.add_argument("--header-shadow-color", default="black", help="Shadow color used for header text, clock, time, and date.")
    parser.add_argument("--dot-color", default=DEFAULT_DOT_COLOR_NAME, help="GPS marker color.")
    parser.add_argument("--dot-size", type=int, default=DEFAULT_DOT_SIZE, help="GPS marker radius in pixels.")
    parser.add_argument("--gpx-overlay", choices=("line", "hidden"), default="line", help="Dynamic GPX route overlay mode.")
    parser.add_argument("--media-overlay", choices=("dots", "interpolated", "hidden"), default="dots", help="Dynamic media-stage overlay mode.")
    parser.add_argument("--route-color", default="#0000FF", help="Dynamic route-line color.")
    parser.add_argument("--route-width", type=float, default=4.0, help="Dynamic route-line width in image pixels.")
    parser.add_argument("--endpoint-color", default="#FFFFFF", help="Dynamic endpoint marker color.")
    parser.add_argument("--endpoint-size", type=float, default=0.0, help="Dynamic endpoint marker diameter; zero hides endpoints.")
    parser.add_argument("--media-point-color", default="#0066FF", help="Dynamic media-location point color.")
    parser.add_argument("--media-point-size", type=float, default=12.0, help="Dynamic media-location point diameter.")
    parser.add_argument("--dynamic-map-header", choices=("on", "off"), default="on", help="Draw map headers from sidecar metadata.")
    parser.add_argument("--map-header-color", default="#FFFFFF", help="Dynamic map-header text color.")
    parser.add_argument("--map-header-font-factor", type=float, default=2.2, help="Scale dynamic map-header and map-label text (default: 2.2).")
    parser.add_argument(
        "--track-title",
        choices=("endpoint_places", "track_name"),
        default="endpoint_places",
        help="GPX-stage title source: reverse-geocoded endpoints or the GPX track name.",
    )
    parser.add_argument("--remove-track-name-prefix", default="", help="Remove this exact prefix from displayed GPX track names only.")
    parser.add_argument("--title-number", choices=("none", "stage", "track"), default="stage", help="Prefix titles with the Stage number or stable Track ID.")
    parser.add_argument("--title-number-format", choices=("period", "hash"), default="period", help="Format title numbering as 7. TITLE or #7 TITLE.")
    parser.add_argument("--include-hidden-tracks", action=argparse.BooleanOptionalAction, default=False, help="Include hidden tracks in modern stage playback (gray; excluded from statistics).")
    parser.add_argument(
        "--arrow-length",
        type=float,
        default=1.0,
        help="Scale factor for the track-map arrow above photo markers; 0 disables arrows.",
    )
    parser.add_argument("--font-color", default="white", help="Overview date text color.")
    parser.add_argument("--font-size", type=int, default=30, help="Overview date text font size.")
    parser.add_argument("--font-family", default="System", help="Font family for headers and captions.")
    parser.add_argument("--font-style", choices=("regular", "bold", "italic", "bold-italic"), default="bold", help="Font style for headers and captions.")
    parser.add_argument("--mapwindow", "-m", action="store_true", default=None, help="Open a separate map window.")
    parser.add_argument("--no-mapwindow", action="store_false", dest="mapwindow", default=None, help="Do not open a separate map window.")
    parser.add_argument("--join-windows", "-j", action="store_true", help="Show photo and map views side by side.")
    parser.add_argument(
        "--end-behavior",
        choices=("black", "loop_once", "loop_forever"),
        default="loop_forever",
        help="Behavior after the final slide (default: loop_forever).",
    )
    parser.add_argument(
        "--repeat",
        "-r",
        action="store_true",
        help="Compatibility alias for --end-behavior loop_forever.",
    )
    parser.add_argument("--photo-geometry", default=None, help="Window geometry WIDTHxHEIGHT+X+Y.")
    parser.add_argument("--map-geometry", default=None, help="Window geometry WIDTHxHEIGHT+X+Y.")
    parser.add_argument("--fullscreen", "-f", action="store_true", default=None, help="Start slideshow windows fullscreen.")
    parser.add_argument("--no-fullscreen", action="store_false", dest="fullscreen", default=None, help="Start in windowed mode.")
    parser.add_argument("--switch-display", "-s", action="store_true", dest="window_swap", help="Switch photo/map display assignment at startup.")
    parser.add_argument("--clock", "-c", choices=["on", "off"], default="on", help="Include the analog clock in the header when time is known.")
    parser.add_argument("--elevation-profile", action="store_true", default=True, help="Show cached elevation profiles for GPX stages (default); separate map windows retain them throughout each stage.")
    parser.add_argument("--no-elevation-profile", action="store_false", dest="elevation_profile", help="Do not show elevation profiles.")
    parser.add_argument("--dual-screen-route-tracking", action="store_true", default=True, help="Animate timed GPX routes on the separate map display during Standard playback (default).")
    parser.add_argument("--no-dual-screen-route-tracking", action="store_false", dest="dual_screen_route_tracking", help="Keep the separate Standard map display static.")
    parser.add_argument(
        "--collage-size-range",
        default="33-66",
        help="Collage photo size range as percentages of screen size, MIN-MAX (default: 33-66).",
    )
    parser.add_argument(
        "--collage-max-images",
        type=int,
        default=9,
        help="Maximum number of collage images before the photo canvas is cleared (default: 9).",
    )
    parser.add_argument("--debug", action="store_true", help="Print verbose slideshow debug output.")
    parser.add_argument(
        "--keypressed",
        "-k",
        action="store_true",
        help="Manual stepping mode: next with space/right/down, previous with left/up.",
    )

    args = parser.parse_args(argv)
    photodir = args.photodir.expanduser().resolve()
    if not photodir.is_dir():
        parser.error(f"photodir is not a directory: {photodir}")

    inputlist = args.inputlist.expanduser().resolve() if args.inputlist else (photodir / DEFAULT_LIST_NAME)
    if not inputlist.is_file():
        parser.error(f"input list file not found: {inputlist}")
    trackdir = args.trackdir.expanduser().resolve() if args.trackdir else photodir
    if not trackdir.is_dir():
        parser.error(f"trackdir is not a directory: {trackdir}")
    if args.start < 1:
        parser.error("--start must be at least 1")
    if args.resume_index is not None and args.resume_index < 0:
        parser.error("--resume-index must be at least 0")
    if args.resume_progress is not None and not 0.0 <= args.resume_progress <= 1.0:
        parser.error("--resume-progress must be between 0 and 1")
    if args.resume_media_index is not None and args.resume_media_index < 0:
        parser.error("--resume-media-index must be at least 0")
    try:
        args.resume_track_start = normalize_track_start(args.resume_track_start)
        if args.resume_track_start is not None and args.resume_index is None:
            raise ValueError("--resume-track-start requires --resume-index")
    except ValueError as exc:
        parser.error(str(exc))
    if args.duration <= 0:
        parser.error("--duration must be greater than 0")
    if args.transition_duration_ms < 0:
        parser.error("--transition-duration-ms must be 0 or greater")
    if not 0.0 <= args.audio_crossfade_seconds <= 30.0:
        parser.error("--audio-crossfade-seconds must be between 0 and 30")
    if not 0.0 <= args.music_volume_percent <= 100.0:
        parser.error("--music-volume-percent must be between 0 and 100")
    if not 0.0 <= args.video_volume_percent <= 100.0:
        parser.error("--video-volume-percent must be between 0 and 100")
    for option, value in (
        ("--narration-volume-percent", args.narration_volume_percent),
        ("--narration-music-reduction-percent", args.narration_music_reduction_percent),
        ("--narration-video-reduction-percent", args.narration_video_reduction_percent),
    ):
        if not 0.0 <= value <= 100.0:
            parser.error(f"{option} must be between 0 and 100")
    if not 0.0 <= args.narration_transition_seconds <= 5.0:
        parser.error("--narration-transition-seconds must be between 0 and 5")
    if args.video_normalization_max_boost_db < 0.0:
        parser.error("--video-normalization-max-boost-db must be non-negative")
    if args.time_lapse_duration <= 0:
        parser.error("--time-lapse-duration must be greater than 0")
    if not 0 < args.time_lapse_media_min_fraction <= 1:
        parser.error("--time-lapse-media-min-fraction must be greater than 0 and at most 1")
    if args.dot_size < 1:
        parser.error("--dot-size must be at least 1")
    if args.route_width <= 0:
        parser.error("--route-width must be greater than 0")
    if args.endpoint_size < 0 or args.media_point_size <= 0:
        parser.error("--endpoint-size must be non-negative and --media-point-size must be positive")
    if args.map_header_font_factor <= 0:
        parser.error("--map-header-font-factor must be greater than 0")
    if args.arrow_length < 0:
        parser.error("--arrow-length must be 0 or greater")
    if args.font_size < 8:
        parser.error("--font-size must be at least 8")
    collage_size_min, collage_size_max = parse_percentage_range(args.collage_size_range, parser)
    if args.collage_max_images < 1:
        parser.error("--collage-max-images must be at least 1")
    auto_two_screen_mode = available_screen_count() >= 2
    mapwindow_enabled = resolve_map_window(args.mapwindow, 2 if auto_two_screen_mode else 1)
    fullscreen_enabled = auto_two_screen_mode if args.fullscreen is None else bool(args.fullscreen)
    if args.join_windows and not mapwindow_enabled:
        parser.error("--join-windows requires --mapwindow")
    music_source = args.music.expanduser().resolve() if args.music else None
    if music_source is not None and not music_source.exists():
        parser.error(f"music source not found: {music_source}")
    if music_source is not None and music_source.is_file() and music_source.suffix.casefold() not in AUDIO_EXTENSIONS:
        parser.error(f"unsupported music file: {music_source}")
    music_playlist = args.music_playlist.expanduser().resolve() if args.music_playlist else None
    if music_playlist is not None and not music_playlist.is_file():
        parser.error(f"music playlist not found: {music_playlist}")
    narration_source = args.narration.expanduser().resolve() if args.narration else None
    if narration_source is not None and not narration_source.is_dir():
        parser.error(f"narration source is not a directory: {narration_source}")
    narration_playlist = args.narration_playlist.expanduser().resolve() if args.narration_playlist else None
    if narration_playlist is not None and not narration_playlist.is_file():
        parser.error(f"narration playlist not found: {narration_playlist}")

    initial_style = "TIME_LAPSE" if args.time_lapse_stages else args.transition
    standard_transition = (
        Transition.BLEND
        if initial_style == "TIME_LAPSE"
        else Transition(initial_style)
    )
    resume_audio_state = None
    if args.resume_audio_state:
        try:
            resume_audio_state = json.loads(args.resume_audio_state)
        except (TypeError, json.JSONDecodeError) as exc:
            parser.error(f"invalid --resume-audio-state: {exc}")
        if not isinstance(resume_audio_state, dict):
            parser.error("--resume-audio-state must contain a JSON object")
    resume_narration_state = None
    if args.resume_narration_state:
        try:
            resume_narration_state = json.loads(args.resume_narration_state)
        except (TypeError, ValueError, json.JSONDecodeError) as exc:
            parser.error(f"--resume-narration-state is invalid JSON: {exc}")
        if not isinstance(resume_narration_state, dict):
            parser.error("--resume-narration-state must contain a JSON object")
    resume_control_state = None
    resume_initial_style = None
    if args.resume_control_state:
        try:
            resume_control_state = json.loads(args.resume_control_state)
        except (TypeError, json.JSONDecodeError) as exc:
            parser.error(f"invalid --resume-control-state: {exc}")
        if not isinstance(resume_control_state, dict):
            parser.error("--resume-control-state must contain a JSON object")
        if resume_control_state.get("version") == 1:
            try:
                resume_initial_style = normalize_control_transition(
                    resume_control_state.get("transition")
                )
            except ControlSyntaxError as exc:
                parser.error(f"invalid resume control transition: {exc}")

    try:
        type_colors = validated_type_colors(args.track_type_colors)
    except ValueError as exc:
        parser.error(str(exc))
    return Config(
        photodir=photodir,
        inputlist=inputlist,
        start_track=int(args.start),
        duration=float(args.duration),
        transition_duration_ms=int(args.transition_duration_ms),
        transition=standard_transition,
        initial_style=initial_style,
        background_color=parse_color(args.background_color, parser, "--background-color"),
        dot_color=parse_color(args.dot_color, parser, "--dot-color"),
        dot_size=args.dot_size,
        arrow_length=float(args.arrow_length),
        font_color=parse_color(args.font_color, parser, "--font-color"),
        font_size=args.font_size,
        font_family=str(args.font_family),
        font_style=str(args.font_style),
        mapwindow=mapwindow_enabled,
        join_windows=bool(args.join_windows),
        end_behavior=("loop_forever" if args.repeat else str(args.end_behavior)),
        photo_geometry=args.photo_geometry,
        map_geometry=args.map_geometry,
        fullscreen=fullscreen_enabled,
        window_swap=bool(args.window_swap),
        clock=args.clock == "on",
        speedometer=args.speedometer,
        weather=args.weather == "on",
        weather_condition_icon=args.weather_condition_icon == "on",
        weather_primary=str(args.weather_primary),
        weather_secondary=str(args.weather_secondary),
        header_mode=str(args.header_mode),
        map_header_enabled=args.map_header == "on",
        header_stage_name=args.header_stage_name == "on",
        header_stage_name_style=args.header_stage_name_style,
        header_stage_statistics_style=args.header_stage_statistics_style,
        header_location_style=args.header_location_style,
        header_track_details=args.header_track_details == "on",
        header_place_name=args.header_place_name == "on",
        header_track_stats=args.header_track_stats == "on",
        header_background=str(args.header_background),
        header_shadow_color=parse_color(args.header_shadow_color, parser, "--header-shadow-color"),
        elevation_profile=bool(args.elevation_profile),
        dual_screen_route_tracking=bool(args.dual_screen_route_tracking),
        debug=bool(args.debug),
        keypressed=bool(args.keypressed),
        collage_size_min=collage_size_min,
        collage_size_max=collage_size_max,
        collage_max_images=args.collage_max_images,
        trackdir=trackdir,
        time_lapse_stages=(resume_initial_style or initial_style) == "TIME_LAPSE",
        time_lapse_duration=float(args.time_lapse_duration),
        time_lapse_media_min_fraction=float(args.time_lapse_media_min_fraction),
        time_lapse_adaptive_media_overlap=bool(args.time_lapse_adaptive_media_overlap),
        time_lapse_marker=str(args.time_lapse_marker),
        time_lapse_marker_source=str(args.time_lapse_marker_source),
        track_type_colors=type_colors,
        time_lapse_overview_as_media=bool(args.time_lapse_overview_as_media),
        time_lapse_overview_on_stage_map_dual=bool(
            args.time_lapse_overview_on_stage_map_dual
        ),
        track_map_before_media=bool(args.track_map_before_media),
        resume_index=args.resume_index,
        resume_progress=args.resume_progress,
        resume_media_index=args.resume_media_index,
        resume_phase=args.resume_phase,
        resume_track_start=args.resume_track_start,
        resume_audio_state=resume_audio_state,
        resume_narration_state=resume_narration_state,
        resume_control_state=resume_control_state,
        state_file=args.state_file.expanduser().resolve() if args.state_file else None,
        command_file=args.command_file.expanduser().resolve() if args.command_file else None,
        music_source=music_source,
        music_playlist=music_playlist,
        narration_source=narration_source,
        narration_playlist=narration_playlist,
        audio_crossfade_seconds=float(args.audio_crossfade_seconds),
        music_volume_percent=float(args.music_volume_percent),
        video_volume_percent=float(args.video_volume_percent),
        narration_volume_percent=float(args.narration_volume_percent),
        narration_music_behavior=str(args.narration_music_behavior),
        narration_music_reduction_percent=float(args.narration_music_reduction_percent),
        narration_video_reduction_percent=float(args.narration_video_reduction_percent),
        narration_transition_seconds=float(args.narration_transition_seconds),
        use_normalized_videos=bool(args.use_normalized_videos),
        video_normalization_target_lufs=float(args.video_normalization_target_lufs),
        video_normalization_max_boost_db=float(args.video_normalization_max_boost_db),
        video_normalization_true_peak_db=float(args.video_normalization_true_peak_db),
        gpx_overlay_mode=str(args.gpx_overlay),
        media_overlay_mode=str(args.media_overlay),
        route_color=parse_color(args.route_color, parser, "--route-color"),
        route_width=float(args.route_width),
        endpoint_color=parse_color(args.endpoint_color, parser, "--endpoint-color"),
        endpoint_size=float(args.endpoint_size),
        media_point_color=parse_color(args.media_point_color, parser, "--media-point-color"),
        media_point_size=float(args.media_point_size),
        dynamic_map_header=args.dynamic_map_header == "on",
        map_header_color=parse_color(args.map_header_color, parser, "--map-header-color"),
        map_header_font_factor=float(args.map_header_font_factor),
        track_title_mode=str(args.track_title),
        track_name_prefix=str(args.remove_track_name_prefix),
        title_number=str(args.title_number),
        title_number_format=str(args.title_number_format),
        include_hidden_tracks=bool(args.include_hidden_tracks),
        adventure_title=str(args.adventure_title or "").strip(),
        adventure_description=str(args.adventure_description or "").strip(),
        adventure_title_image=(
            args.adventure_title_image.expanduser().resolve()
            if args.adventure_title_image
            else None
        ),
    )


def parse_percentage_range(value: str, parser: argparse.ArgumentParser) -> tuple[float, float]:
    """Parse one MIN-MAX percentage range into normalized floats."""
    cleaned = value.strip().replace("%", "")
    separator = "-" if "-" in cleaned else ","
    parts = [part.strip() for part in cleaned.split(separator)]
    if len(parts) != 2:
        parser.error("--collage-size-range must look like MIN-MAX")
    try:
        minimum = float(parts[0]) / 100.0
        maximum = float(parts[1]) / 100.0
    except ValueError:
        parser.error("--collage-size-range must contain numeric percentages")
    if minimum <= 0 or maximum <= 0 or minimum > maximum:
        parser.error("--collage-size-range must satisfy 0 < MIN <= MAX")
    return minimum, maximum


def parse_color(value: str, parser: argparse.ArgumentParser, label: str) -> tuple[float, float, float, float]:
    """Parse a color string into normalized RGBA floats."""
    lowered = value.strip().lower()
    if lowered in COLOR_NAMES:
        return COLOR_NAMES[lowered]
    if lowered.startswith("#"):
        hex_value = lowered[1:]
        if len(hex_value) == 6:
            try:
                return (
                    int(hex_value[0:2], 16) / 255.0,
                    int(hex_value[2:4], 16) / 255.0,
                    int(hex_value[4:6], 16) / 255.0,
                    1.0,
                )
            except ValueError:
                pass
    parser.error(f"invalid {label}: {value}")
    return COLOR_NAMES["black"]


def parse_percentage_range_option(value: str) -> tuple[float, float]:
    """Parse one MIN-MAX percentage range for direct Python callers."""
    cleaned = value.strip().replace("%", "")
    separator = "-" if "-" in cleaned else ","
    parts = [part.strip() for part in cleaned.split(separator)]
    if len(parts) != 2:
        raise ValueError("collage_size_range must look like MIN-MAX")
    try:
        minimum = float(parts[0]) / 100.0
        maximum = float(parts[1]) / 100.0
    except ValueError as exc:
        raise ValueError("collage_size_range must contain numeric percentages") from exc
    if minimum <= 0 or maximum <= 0 or minimum > maximum:
        raise ValueError("collage_size_range must satisfy 0 < MIN <= MAX")
    return minimum, maximum


def parse_color_option(value: str | tuple[float, ...] | list[float], label: str) -> tuple[float, float, float, float]:
    """Parse one color option for direct Python callers without argparse exits."""
    if isinstance(value, (tuple, list)):
        if len(value) == 3:
            red, green, blue = value
            alpha = 1.0
        elif len(value) == 4:
            red, green, blue, alpha = value
        else:
            raise ValueError(f"{label} must contain RGB or RGBA values")
        return (float(red), float(green), float(blue), float(alpha))
    lowered = str(value).strip().lower()
    if lowered in COLOR_NAMES:
        return COLOR_NAMES[lowered]
    if lowered.startswith("#"):
        hex_value = lowered[1:]
        if len(hex_value) == 6:
            try:
                return (
                    int(hex_value[0:2], 16) / 255.0,
                    int(hex_value[2:4], 16) / 255.0,
                    int(hex_value[4:6], 16) / 255.0,
                    1.0,
                )
            except ValueError as exc:
                raise ValueError(f"invalid {label}: {value}") from exc
    raise ValueError(f"invalid {label}: {value}")


def config_from_options(
    photodir: str | Path,
    *,
    inputlist: str | Path | None = None,
    trackdir: str | Path | None = None,
    start: int = 1,
    duration: float = 3.0,
    transition_duration_ms: int = TRANSITION_MS,
    transition: str | Transition = "TIME_LAPSE",
    background_color: str | tuple[float, ...] | list[float] = "black",
    dot_color: str | tuple[float, ...] | list[float] = DEFAULT_DOT_COLOR_NAME,
    dot_size: int = DEFAULT_DOT_SIZE,
    arrow_length: float = 1.0,
    font_color: str | tuple[float, ...] | list[float] = "white",
    font_size: int = 30,
    font_family: str = "System",
    font_style: str = "bold",
    mapwindow: Optional[bool] = None,
    join_windows: bool = False,
    end_behavior: str = "loop_forever",
    repeat: Optional[bool] = None,
    photo_geometry: Optional[str] = None,
    map_geometry: Optional[str] = None,
    fullscreen: Optional[bool] = None,
    window_swap: bool = False,
    clock: bool = True,
    speedometer: str | bool = "timelapse",
    weather: bool = True,
    weather_condition_icon: bool = True,
    weather_primary: str = "temperature",
    weather_secondary: str = "none",
    header_mode: str = "full",
    map_header_enabled: bool = True,
    header_stage_name: bool = True,
    header_stage_name_style: str = "bold",
    header_stage_statistics_style: str = "italic",
    header_location_style: str = "regular",
    header_track_details: bool = True,
    header_place_name: bool = True,
    header_track_stats: bool = True,
    header_background: str = "black",
    header_shadow_color: str | tuple[float, ...] | list[float] = "black",
    elevation_profile: bool = True,
    dual_screen_route_tracking: bool = True,
    debug: bool = False,
    keypressed: bool = False,
    collage_size_range: str = "33-66",
    collage_max_images: int = 9,
    time_lapse_stages: bool = False,
    time_lapse_duration: float = 30.0,
    time_lapse_media_min_fraction: float = 0.5,
    time_lapse_media_max_fraction: Optional[float] = None,
    time_lapse_adaptive_media_overlap: bool = True,
    time_lapse_marker: str = "pilgrim",
    time_lapse_marker_source: str = "track_type",
    track_type_colors: Optional[dict] = None,
    time_lapse_overview_as_media: bool = True,
    time_lapse_overview_on_stage_map_dual: bool = True,
    track_map_before_media: bool = False,
    resume_index: Optional[int] = None,
    resume_progress: Optional[float] = None,
    resume_media_index: Optional[int] = None,
    resume_phase: Optional[str] = None,
    resume_track_start: Optional[dict] = None,
    resume_audio_state: Optional[dict] = None,
    resume_narration_state: Optional[dict] = None,
    resume_control_state: Optional[dict] = None,
    state_file: str | Path | None = None,
    command_file: str | Path | None = None,
    music_source: str | Path | None = None,
    music_playlist: str | Path | None = None,
    narration_source: str | Path | None = None,
    narration_playlist: str | Path | None = None,
    audio_crossfade_seconds: float = 2.0,
    music_volume_percent: float = 65.0,
    video_volume_percent: float = 100.0,
    narration_volume_percent: float = 100.0,
    narration_music_behavior: str = "reduce",
    narration_music_reduction_percent: float = 25.0,
    narration_video_reduction_percent: float = 25.0,
    narration_transition_seconds: float = 0.25,
    use_normalized_videos: bool = True,
    video_normalization_target_lufs: float = -16.0,
    video_normalization_max_boost_db: float = 12.0,
    video_normalization_true_peak_db: float = -1.5,
    gpx_overlay_mode: str = "line",
    media_overlay_mode: str = "dots",
    route_color: str | tuple[float, ...] | list[float] = "#0000FF",
    route_width: float = 4.0,
    endpoint_color: str | tuple[float, ...] | list[float] = "#FFFFFF",
    endpoint_size: float = 0.0,
    media_point_color: str | tuple[float, ...] | list[float] = "#0066FF",
    media_point_size: float = 12.0,
    dynamic_map_header: bool = True,
    map_header_color: str | tuple[float, ...] | list[float] = "#FFFFFF",
    map_header_font_factor: float = 2.2,
    track_title_mode: str = "endpoint_places",
    track_name_prefix: str = "",
    title_number: str = "stage",
    title_number_format: str = "period",
    include_hidden_tracks: bool = False,
    adventure_title: str = "",
    adventure_description: str = "",
    adventure_title_image: str | Path | None = None,
) -> Config:
    """Build a slideshow configuration for direct Python callers."""
    photo_dir_path = Path(photodir).expanduser().resolve()
    if not photo_dir_path.is_dir():
        raise ValueError(f"photodir is not a directory: {photo_dir_path}")

    input_list_path = Path(inputlist).expanduser().resolve() if inputlist else (photo_dir_path / DEFAULT_LIST_NAME)
    if not input_list_path.is_file():
        raise ValueError(f"input list file not found: {input_list_path}")
    track_dir_path = Path(trackdir).expanduser().resolve() if trackdir else photo_dir_path
    if not track_dir_path.is_dir():
        raise ValueError(f"trackdir is not a directory: {track_dir_path}")
    if start < 1:
        raise ValueError("start must be at least 1")
    if resume_index is not None and resume_index < 0:
        raise ValueError("resume_index must be at least 0")
    if resume_progress is not None and not 0.0 <= resume_progress <= 1.0:
        raise ValueError("resume_progress must be between 0 and 1")
    if resume_media_index is not None and resume_media_index < 0:
        raise ValueError("resume_media_index must be at least 0")
    if resume_phase is not None and resume_phase not in {phase.value for phase in PlaybackPhase}:
        raise ValueError(f"unsupported resume phase: {resume_phase}")
    resume_track_start = normalize_track_start(resume_track_start)
    if resume_track_start is not None and resume_index is None:
        raise ValueError("resume_track_start requires resume_index")
    if duration <= 0:
        raise ValueError("duration must be greater than 0")
    if transition_duration_ms < 0:
        raise ValueError("transition_duration_ms must be 0 or greater")
    if not 0.0 <= audio_crossfade_seconds <= 30.0:
        raise ValueError("audio_crossfade_seconds must be between 0 and 30")
    if not 0.0 <= music_volume_percent <= 100.0:
        raise ValueError("music_volume_percent must be between 0 and 100")
    if not 0.0 <= video_volume_percent <= 100.0:
        raise ValueError("video_volume_percent must be between 0 and 100")
    for name, value in (
        ("narration_volume_percent", narration_volume_percent),
        ("narration_music_reduction_percent", narration_music_reduction_percent),
        ("narration_video_reduction_percent", narration_video_reduction_percent),
    ):
        if not 0.0 <= value <= 100.0:
            raise ValueError(f"{name} must be between 0 and 100")
    if narration_music_behavior not in {"parallel", "reduce", "pause"}:
        raise ValueError("narration_music_behavior must be parallel, reduce, or pause")
    if not 0.0 <= narration_transition_seconds <= 5.0:
        raise ValueError("narration_transition_seconds must be between 0 and 5")
    if video_normalization_max_boost_db < 0.0:
        raise ValueError("video_normalization_max_boost_db must be non-negative")
    if time_lapse_duration <= 0:
        raise ValueError("time_lapse_duration must be greater than 0")
    if time_lapse_media_max_fraction is not None:
        time_lapse_media_min_fraction = time_lapse_media_max_fraction
    if not 0 < time_lapse_media_min_fraction <= 1:
        raise ValueError("time_lapse_media_min_fraction must be greater than 0 and at most 1")
    if time_lapse_marker not in {"pilgrim", "bike", "car", "plane", "arrow"}:
        raise ValueError("time_lapse_marker must be pilgrim, bike, car, plane, or arrow")
    if time_lapse_marker_source not in {"track_type", "global"}:
        raise ValueError("time_lapse_marker_source must be track_type or global")
    type_colors = validated_type_colors(track_type_colors)
    if dot_size < 1:
        raise ValueError("dot_size must be at least 1")
    if gpx_overlay_mode not in {"line", "hidden"}:
        raise ValueError("gpx_overlay_mode must be 'line' or 'hidden'")
    if media_overlay_mode not in {"dots", "interpolated", "hidden"}:
        raise ValueError("media_overlay_mode must be 'dots', 'interpolated', or 'hidden'")
    if route_width <= 0 or endpoint_size < 0 or media_point_size <= 0:
        raise ValueError("route_width and media_point_size must be positive and endpoint_size non-negative")
    if map_header_font_factor <= 0:
        raise ValueError("map_header_font_factor must be greater than 0")
    if header_background not in {"black", "transparent", "off"}:
        raise ValueError("header_background must be black, transparent, or off")
    if header_mode not in HEADER_MODES:
        raise ValueError("header_mode must be full, off, or simple")
    if track_title_mode not in {"endpoint_places", "track_name"}:
        raise ValueError("track_title_mode must be endpoint_places or track_name")
    if title_number not in {"none", "stage", "track"} or title_number_format not in {"period", "hash"}:
        raise ValueError("Invalid title numbering option")
    if arrow_length < 0:
        raise ValueError("arrow_length must be 0 or greater")
    if font_size < 8:
        raise ValueError("font_size must be at least 8")
    if font_style not in {"regular", "bold", "italic", "bold-italic"}:
        raise ValueError("font_style must be regular, bold, italic, or bold-italic")
    if collage_max_images < 1:
        raise ValueError("collage_max_images must be at least 1")

    transition_name = transition.value if isinstance(transition, Transition) else normalize_transition(transition)
    for style in (header_stage_name_style, header_stage_statistics_style, header_location_style):
        if style not in {"regular", "bold", "italic", "bold-italic"}:
            raise ValueError(f"invalid central header font style: {style}")
    if transition_name not in PLAYBACK_STYLE_VALUES:
        raise ValueError(f"transition is not enabled: {transition_name}")
    initial_style = "TIME_LAPSE" if time_lapse_stages else transition_name
    resume_initial_style = None
    if isinstance(resume_control_state, dict) and resume_control_state.get("version") == 1:
        try:
            resume_initial_style = normalize_control_transition(
                resume_control_state.get("transition")
            )
        except ControlSyntaxError as exc:
            raise ValueError(f"invalid resume control transition: {exc}") from exc
    transition_value = (
        Transition.BLEND
        if initial_style == "TIME_LAPSE"
        else Transition(initial_style)
    )
    collage_size_min, collage_size_max = parse_percentage_range_option(collage_size_range)
    mapwindow_enabled = resolve_map_window(mapwindow, 1)
    fullscreen_enabled = False if fullscreen is None else bool(fullscreen)
    if join_windows and not mapwindow_enabled:
        raise ValueError("join_windows requires mapwindow")
    music_source_path = Path(music_source).expanduser().resolve() if music_source is not None else None
    if music_source_path is not None and not music_source_path.exists():
        raise ValueError(f"music source not found: {music_source_path}")
    if music_source_path is not None and music_source_path.is_file() and music_source_path.suffix.casefold() not in AUDIO_EXTENSIONS:
        raise ValueError(f"unsupported music file: {music_source_path}")
    music_playlist_path = Path(music_playlist).expanduser().resolve() if music_playlist is not None else None
    if music_playlist_path is not None and not music_playlist_path.is_file():
        raise ValueError(f"music playlist not found: {music_playlist_path}")
    narration_source_path = Path(narration_source).expanduser().resolve() if narration_source is not None else None
    if narration_source_path is not None and not narration_source_path.is_dir():
        raise ValueError(f"narration source is not a directory: {narration_source_path}")
    narration_playlist_path = Path(narration_playlist).expanduser().resolve() if narration_playlist is not None else None
    if narration_playlist_path is not None and not narration_playlist_path.is_file():
        raise ValueError(f"narration playlist not found: {narration_playlist_path}")

    normalized_end_behavior = str(end_behavior).strip().casefold()
    if repeat is not None:
        normalized_end_behavior = "loop_forever" if repeat else "black"
    if normalized_end_behavior not in {"black", "loop_once", "loop_forever"}:
        raise ValueError(f"unsupported end behavior: {end_behavior}")

    return Config(
        photodir=photo_dir_path,
        inputlist=input_list_path,
        start_track=int(start),
        duration=float(duration),
        transition_duration_ms=int(transition_duration_ms),
        transition=transition_value,
        initial_style=initial_style,
        background_color=parse_color_option(background_color, "background_color"),
        dot_color=parse_color_option(dot_color, "dot_color"),
        dot_size=int(dot_size),
        arrow_length=float(arrow_length),
        font_color=parse_color_option(font_color, "font_color"),
        font_size=int(font_size),
        font_family=str(font_family or "System"),
        font_style=str(font_style),
        mapwindow=mapwindow_enabled,
        join_windows=bool(join_windows),
        end_behavior=normalized_end_behavior,
        photo_geometry=photo_geometry,
        map_geometry=map_geometry,
        fullscreen=fullscreen_enabled,
        window_swap=bool(window_swap),
        clock=bool(clock),
        speedometer=normalize_speedometer_mode(speedometer),
        weather=bool(weather),
        weather_condition_icon=bool(weather_condition_icon),
        weather_primary=str(weather_primary),
        weather_secondary=str(weather_secondary),
        header_mode=str(header_mode),
        map_header_enabled=bool(map_header_enabled),
        header_stage_name=bool(header_stage_name),
        header_stage_name_style=header_stage_name_style,
        header_stage_statistics_style=header_stage_statistics_style,
        header_location_style=header_location_style,
        header_track_details=bool(header_track_details),
        header_place_name=bool(header_place_name),
        header_track_stats=bool(header_track_stats),
        header_background=str(header_background),
        header_shadow_color=parse_color_option(header_shadow_color, "header_shadow_color"),
        elevation_profile=bool(elevation_profile),
        dual_screen_route_tracking=bool(dual_screen_route_tracking),
        debug=bool(debug),
        keypressed=bool(keypressed),
        collage_size_min=collage_size_min,
        collage_size_max=collage_size_max,
        collage_max_images=int(collage_max_images),
        trackdir=track_dir_path,
        time_lapse_stages=(resume_initial_style or initial_style) == "TIME_LAPSE",
        time_lapse_duration=float(time_lapse_duration),
        time_lapse_media_min_fraction=float(time_lapse_media_min_fraction),
        time_lapse_adaptive_media_overlap=bool(time_lapse_adaptive_media_overlap),
        time_lapse_marker=str(time_lapse_marker),
        time_lapse_marker_source=str(time_lapse_marker_source),
        track_type_colors=type_colors,
        time_lapse_overview_as_media=bool(time_lapse_overview_as_media),
        time_lapse_overview_on_stage_map_dual=bool(
            time_lapse_overview_on_stage_map_dual
        ),
        track_map_before_media=bool(track_map_before_media),
        resume_index=resume_index,
        resume_progress=resume_progress,
        resume_media_index=resume_media_index,
        resume_phase=resume_phase,
        resume_track_start=resume_track_start,
        resume_audio_state=(
            dict(resume_audio_state)
            if isinstance(resume_audio_state, dict)
            else None
        ),
        resume_narration_state=(
            dict(resume_narration_state)
            if isinstance(resume_narration_state, dict)
            else None
        ),
        resume_control_state=(
            dict(resume_control_state)
            if isinstance(resume_control_state, dict)
            else None
        ),
        state_file=Path(state_file).expanduser().resolve() if state_file is not None else None,
        command_file=Path(command_file).expanduser().resolve() if command_file is not None else None,
        music_source=music_source_path,
        music_playlist=music_playlist_path,
        narration_source=narration_source_path,
        narration_playlist=narration_playlist_path,
        audio_crossfade_seconds=float(audio_crossfade_seconds),
        music_volume_percent=float(music_volume_percent),
        video_volume_percent=float(video_volume_percent),
        narration_volume_percent=float(narration_volume_percent),
        narration_music_behavior=str(narration_music_behavior),
        narration_music_reduction_percent=float(narration_music_reduction_percent),
        narration_video_reduction_percent=float(narration_video_reduction_percent),
        narration_transition_seconds=float(narration_transition_seconds),
        use_normalized_videos=bool(use_normalized_videos),
        video_normalization_target_lufs=float(video_normalization_target_lufs),
        video_normalization_max_boost_db=float(video_normalization_max_boost_db),
        video_normalization_true_peak_db=float(video_normalization_true_peak_db),
        gpx_overlay_mode=str(gpx_overlay_mode),
        media_overlay_mode=str(media_overlay_mode),
        route_color=parse_color_option(route_color, "route_color"),
        route_width=float(route_width),
        endpoint_color=parse_color_option(endpoint_color, "endpoint_color"),
        endpoint_size=float(endpoint_size),
        media_point_color=parse_color_option(media_point_color, "media_point_color"),
        media_point_size=float(media_point_size),
        dynamic_map_header=bool(dynamic_map_header),
        map_header_color=parse_color_option(map_header_color, "map_header_color"),
        map_header_font_factor=float(map_header_font_factor),
        track_title_mode=str(track_title_mode),
        track_name_prefix=str(track_name_prefix),
        title_number=str(title_number),
        title_number_format=str(title_number_format),
        include_hidden_tracks=bool(include_hidden_tracks),
        adventure_title=str(adventure_title or "").strip(),
        adventure_description=str(adventure_description or "").strip(),
        adventure_title_image=(
            Path(adventure_title_image).expanduser().resolve()
            if adventure_title_image is not None
            else None
        ),
    )


def ns_color(color: tuple[float, float, float, float]):
    """Return an NSColor from normalized RGBA floats."""
    return NSColor.colorWithSRGBRed_green_blue_alpha_(*color)


def configure_round_stroke(path) -> None:
    """Use the proven rounded route style that avoids sharp miter spikes."""
    path.setLineJoinStyle_(NSRoundLineJoinStyle)
    path.setLineCapStyle_(NSRoundLineCapStyle)


def simplify_display_path(
    points: list[tuple[float, float]],
    tolerance_pixels: float = 0.75,
    maximum_points: Optional[int] = None,
) -> list[tuple[float, float]]:
    """Drop sub-pixel route vertices while preserving endpoints."""
    if len(points) <= 2:
        return points
    if tolerance_pixels <= 0.0:
        simplified = list(points)
    else:
        tolerance_squared = float(tolerance_pixels) ** 2
        simplified = [points[0]]
        last_x, last_y = points[0]
        for point in points[1:-1]:
            delta_x = point[0] - last_x
            delta_y = point[1] - last_y
            if delta_x * delta_x + delta_y * delta_y >= tolerance_squared:
                simplified.append(point)
                last_x, last_y = point
        if points[-1] != simplified[-1]:
            simplified.append(points[-1])
    if maximum_points is not None and len(simplified) > max(2, int(maximum_points)):
        simplified = _largest_triangle_path(simplified, max(2, int(maximum_points)))
    return simplified


def _largest_triangle_path(
    points: list[tuple[float, float]],
    threshold: int,
) -> list[tuple[float, float]]:
    """Reduce a path in linear time while retaining visually important bends."""
    count = len(points)
    threshold = max(2, min(int(threshold), count))
    if threshold >= count:
        return list(points)
    if threshold == 2:
        return [points[0], points[-1]]
    every = (count - 2) / float(threshold - 2)
    sampled = [points[0]]
    anchor_index = 0
    for bucket in range(threshold - 2):
        average_start = min(count, int(math.floor((bucket + 1) * every)) + 1)
        average_end = min(count, int(math.floor((bucket + 2) * every)) + 1)
        if average_start >= average_end:
            average_x, average_y = points[min(average_start, count - 1)]
        else:
            average_count = average_end - average_start
            average_x = sum(points[index][0] for index in range(average_start, average_end)) / average_count
            average_y = sum(points[index][1] for index in range(average_start, average_end)) / average_count
        range_start = int(math.floor(bucket * every)) + 1
        range_end = min(count - 1, int(math.floor((bucket + 1) * every)) + 1)
        anchor_x, anchor_y = points[anchor_index]
        best_index = range_start
        best_area = -1.0
        for index in range(range_start, max(range_start + 1, range_end)):
            point_x, point_y = points[index]
            area = abs(
                (anchor_x - average_x) * (point_y - anchor_y)
                - (anchor_x - point_x) * (average_y - anchor_y)
            )
            if area > best_area:
                best_area = area
                best_index = index
        sampled.append(points[best_index])
        anchor_index = best_index
    sampled.append(points[-1])
    return sampled


def adaptive_overview_segments(
    segments: list[list[tuple[float, float]]],
    *,
    tolerance_pixels: float = 0.75,
    points_per_pixel: float = 1.5,
    minimum_points: int = 24,
    maximum_points: int = 1500,
) -> list[list[tuple[float, float]]]:
    """Return bounded screen-space route geometry without joining segments."""
    usable = [list(segment) for segment in segments if segment]
    all_points = [point for segment in usable for point in segment]
    if len(all_points) <= 2:
        return usable
    min_x = min(point[0] for point in all_points)
    max_x = max(point[0] for point in all_points)
    min_y = min(point[1] for point in all_points)
    max_y = max(point[1] for point in all_points)
    projected_extent = math.hypot(max_x - min_x, max_y - min_y)
    budget = max(
        int(minimum_points),
        min(int(maximum_points), int(math.ceil(projected_extent * points_per_pixel)) + 2),
    )
    radial = [simplify_display_path(segment, tolerance_pixels) for segment in usable]
    radial_count = sum(len(segment) for segment in radial)
    if radial_count <= budget:
        return radial

    lengths = []
    for segment in radial:
        lengths.append(
            sum(
                math.hypot(end[0] - start[0], end[1] - start[1])
                for start, end in zip(segment, segment[1:])
            )
        )
    total_length = sum(lengths)
    minimum_budget = sum(min(2, len(segment)) for segment in radial)
    remaining = max(0, budget - minimum_budget)
    targets = [min(2, len(segment)) for segment in radial]
    if remaining:
        weights = lengths if total_length > 0 else [float(len(segment)) for segment in radial]
        total_weight = sum(weights) or 1.0
        fractions = []
        for index, (segment, weight) in enumerate(zip(radial, weights)):
            capacity = max(0, len(segment) - targets[index])
            exact = remaining * weight / total_weight
            addition = min(capacity, int(math.floor(exact)))
            targets[index] += addition
            fractions.append((exact - addition, index))
        unassigned = budget - sum(targets)
        for _fraction, index in sorted(fractions, reverse=True):
            if unassigned <= 0:
                break
            if targets[index] < len(radial[index]):
                targets[index] += 1
                unassigned -= 1
    return [
        simplify_display_path(segment, 0.0, target)
        if len(segment) > target
        else segment
        for segment, target in zip(radial, targets)
    ]


def overview_route_direction(
    segments: list[list[tuple[float, float]]],
    fraction: float = 0.60,
) -> Optional[tuple[tuple[float, float], tuple[float, float]]]:
    """Return a route point and forward tangent at a cumulative path fraction."""
    edges = []
    total = 0.0
    for segment in segments:
        for start, end in zip(segment, segment[1:]):
            length = math.hypot(end[0] - start[0], end[1] - start[1])
            if length > 0.0:
                edges.append((start, end, length))
                total += length
    if total <= 0.0:
        return None
    target = total * max(0.0, min(1.0, float(fraction)))
    traversed = 0.0
    for start, end, length in edges:
        if traversed + length >= target:
            local = (target - traversed) / length
            point = (
                start[0] + (end[0] - start[0]) * local,
                start[1] + (end[1] - start[1]) * local,
            )
            return point, ((end[0] - start[0]) / length, (end[1] - start[1]) / length)
        traversed += length
    start, end, length = edges[-1]
    return end, ((end[0] - start[0]) / length, (end[1] - start[1]) / length)


def background_cgcolor(color: tuple[float, float, float, float]):
    """Return a CGColor for CALayer backgrounds."""
    return ns_color(color).CGColor()


def resolve_path(base_dir: Path, filename: str) -> Path:
    """Resolve a file path relative to the photo directory when needed."""
    candidate = Path(filename).expanduser()
    return candidate.resolve() if candidate.is_absolute() else (base_dir / candidate).resolve()


def parse_coordinate_pair(text: str) -> tuple[Optional[float], Optional[float]]:
    """Parse a 'lat, lon' pair."""
    parts = [item.strip() for item in text.split(",")]
    if len(parts) != 2:
        return None, None
    try:
        return float(parts[0]), float(parts[1])
    except ValueError:
        return None, None


def parse_photo_entry(line: str) -> PhotoListEntry:
    """Parse one standard photo list line."""
    parts = [part.strip() for part in str(line).split("|")]
    filename = parts[0]
    time_text = parts[1] if len(parts) > 1 and parts[1] else None
    latitude = None
    longitude = None
    if len(parts) > 2 and parts[2]:
        latitude, longitude = parse_coordinate_pair(parts[2])
    place = parts[3] if len(parts) > 3 and parts[3] else None
    return PhotoListEntry(filename, time_text, latitude, longitude, place)


def build_caption_plan(
    lines: list[str] | tuple[str, ...],
    default_font: CaptionFontState,
) -> tuple[dict[int, tuple[CaptionDirective, CaptionFontState]], dict[int, CaptionFontState]]:
    """Precompute immediate caption targets and persistent font state by row."""
    active_font = default_font
    captions = {}
    fonts = {}
    for index, line in enumerate(lines):
        fonts[index] = active_font
        if is_disabled_control_line(line):
            continue
        try:
            font_directive = parse_font_directive(line)
        except FontSyntaxError as exc:
            warn_message(f"font line {index + 1}: {exc}")
            continue
        if font_directive is not None:
            active_font = apply_caption_font_directive(
                active_font,
                font_directive,
                default_font,
            )
            fonts[index] = active_font
            continue
        try:
            caption = parse_caption_directive(line)
        except CaptionSyntaxError as exc:
            warn_message(f"caption line {index + 1}: {exc}")
            continue
        if caption is None or index + 1 >= len(lines):
            continue
        next_line = str(lines[index + 1]).strip()
        if not next_line or next_line.startswith("#") or is_disabled_control_line(lines[index + 1]):
            continue
        try:
            entry = parse_photo_entry(next_line)
        except Exception:
            continue
        if entry.source_name:
            captions[index + 1] = (caption, active_font)
    return captions, fonts


def apply_caption_font_directive(
    current: CaptionFontState,
    directive: FontDirective,
    default: CaptionFontState,
) -> CaptionFontState:
    """Apply one partial FONT directive to a retained font state."""
    if directive.reset:
        return default
    return CaptionFontState(
        directive.size if directive.size is not None else current.size,
        directive.style if directive.style is not None else current.style,
        directive.family if directive.family is not None else current.family,
    )


def parse_iso_datetime(value: object) -> Optional[datetime]:
    """Parse a sidecar ISO timestamp without depending on local formatting."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_control_datetime(date_text: Optional[str], time_text: Optional[str], reference_time: Optional[datetime] = None) -> Optional[datetime]:
    """Combine a control-file date and clock for time-lapse use."""
    return control_media_datetime(date_text, time_text, reference_time)


def align_datetime_timezone(value: datetime, reference_time: datetime) -> datetime:
    """Make a media timestamp comparable to the timed GPX point sequence."""
    if reference_time.tzinfo is not None and value.tzinfo is None:
        return value.replace(tzinfo=reference_time.tzinfo)
    if reference_time.tzinfo is None and value.tzinfo is not None:
        return value.replace(tzinfo=None)
    return value


def time_lapse_clock_datetime(
    marker_time: Optional[datetime],
    progress: float,
    media_time: Optional[datetime],
) -> Optional[datetime]:
    """Show real media time during a hold, otherwise the walker's time."""
    del progress
    return media_time if media_time is not None else marker_time


def time_lapse_clock_layout(
    image_rect: tuple[float, float, float, float],
    metadata: Optional[dict],
    has_date: bool,
) -> tuple[tuple[float, float, float, float], float]:
    """Fit the complete clock and date inside the map's top header when possible."""
    image_x, image_y, image_width, image_height = image_rect
    _header_x, header_bottom, _header_width, header_height = runtime_header_band(
        image_rect,
        metadata,
    )
    if header_height >= 24.0:
        stroke_width = max(1.5, header_height / 30.0)
        margin = stroke_width * 1.5 + 1.0
        available_height = max(1.0, header_height - 2.0 * margin)
        width_factor = 2.9 if has_date else 1.0
        available_width = max(1.0, image_width - 2.0 * margin)
        clock_size = max(
            4.0,
            min(available_height, available_width / width_factor),
        )
        date_width = clock_size * 1.9 if has_date else 0.0
        frame_y = header_bottom + max(margin, (header_height - clock_size) / 2.0)
        return (
            image_x + margin,
            frame_y,
            clock_size + date_width,
            clock_size,
        ), clock_size

    clock_size = max(40.0, image_height / 10.0)
    stroke_width = max(1.5, clock_size / 30.0)
    margin = stroke_width * 1.5 + 1.0
    date_width = clock_size * 1.9 if has_date else 0.0
    return (
        image_x + margin,
        image_y + image_height - margin - clock_size,
        clock_size + date_width,
        clock_size,
    ), clock_size


def speedometer_layout(
    image_rect: tuple[float, float, float, float],
    metadata: Optional[dict],
    has_date: bool,
) -> tuple[tuple[float, float, float, float], float]:
    """Place a clock-sized gauge fully inside the same header band."""
    clock_frame, clock_size = time_lapse_clock_layout(image_rect, metadata, has_date)
    dial_size = max(20.0, float(clock_size))
    frame_width = dial_size
    frame_height = dial_size
    margin = max(2.0, dial_size * 0.05)
    frame_x = clock_frame[0] + clock_frame[2] + margin
    frame_y = clock_frame[1]
    image_x, _image_y, image_width, _image_height = image_rect
    frame_x = min(frame_x, image_x + image_width - margin - frame_width)
    return (frame_x, frame_y, frame_width, frame_height), dial_size


def weather_badge_layout(
    image_rect: tuple[float, float, float, float],
    metadata: Optional[dict],
    has_date: bool,
    speedometer_visible: bool,
    statistics_visible: bool = False,
    statistics_lines: tuple[str, ...] = (),
    statistics_font_size: float = 30.0,
    statistics_font_family: str = "System",
    statistics_font_style: str = "bold",
) -> tuple[float, float, float, float]:
    """Place weather beside the measured right-hand statistics block."""
    speed_frame, dial_size = speedometer_layout(image_rect, metadata, has_date)
    margin = max(3.0, dial_size * 0.06)
    image_x, _image_y, image_width, _image_height = image_rect
    width = dial_size * 1.12
    statistics_width = 0.0
    if statistics_visible:
        statistics_width = runtime_header_statistics_width(
            image_rect,
            metadata,
            statistics_lines,
            statistics_font_size,
            statistics_font_family,
            statistics_font_style,
        )
        if statistics_width <= 0.0:
            statistics_width = image_width * 0.125
    statistics_gap = max(margin, dial_size * 0.08) if statistics_visible else 0.0
    x = image_x + image_width - margin - statistics_width - statistics_gap - width
    x = max(image_x + margin, x)
    return x, speed_frame[1], max(dial_size, width), speed_frame[3]


def weather_snapshot_from_metadata(metadata: object) -> Optional[dict]:
    """Return one validated, display-ready sidecar weather snapshot."""
    if not isinstance(metadata, dict):
        return None
    weather = metadata.get("weather")
    if not isinstance(weather, dict) or int(weather.get("schema_version", 0) or 0) != 1:
        return None
    values = weather.get("values")
    source = weather.get("media_source")
    if not isinstance(values, dict) or not isinstance(source, dict):
        return None
    timestamp = parse_iso_datetime(source.get("datetime_iso"))
    if timestamp is None:
        return None
    return {"values": dict(values), "timestamp": timestamp, "weather_code": values.get("weather_code")}


def retained_weather_at_time(
    weather: Optional[dict],
    current_time: Optional[datetime],
    maximum_age_seconds: float = 3600.0,
) -> Optional[dict]:
    """Retain only preceding weather no more than the configured media-time age."""
    if not isinstance(weather, dict) or not isinstance(current_time, datetime):
        return None
    source_time = weather.get("timestamp")
    if not isinstance(source_time, datetime):
        return None
    aligned = align_datetime_timezone(current_time, source_time)
    age = (aligned - source_time).total_seconds()
    return weather if 0.0 <= age <= float(maximum_age_seconds) else None


def format_weather_value(weather: Optional[dict], field_name: str) -> str:
    """Format one configured weather field with compact stable units."""
    values = weather.get("values", {}) if isinstance(weather, dict) else {}
    mapping = {
        "temperature": ("temperature_2m", lambda value: f"{value:.1f} \u00b0C"),
        "wind": ("wind_speed_10m", lambda value: f"{value:.0f} km/h"),
        "precipitation": ("precipitation", lambda value: f"{value:.1f} mm"),
        "humidity": ("relative_humidity_2m", lambda value: f"{value:.0f}%"),
        "pressure": ("pressure_msl", lambda value: f"{value:.0f} hPa"),
        "cloud_cover": ("cloud_cover", lambda value: f"{value:.0f}% cloud"),
    }
    item = mapping.get(str(field_name or "none"))
    if item is None:
        return ""
    value = safe_float(values.get(item[0]))
    return "" if value is None else item[1](value)


def weather_cloud_cover_text(weather: Optional[dict]) -> str:
    """Return the compact cloud-cover percentage shown beside the condition icon."""
    values = weather.get("values", {}) if isinstance(weather, dict) else {}
    value = safe_float(values.get("cloud_cover"))
    return "" if value is None else f"{value:.0f}%"


def runtime_header_band(
    image_rect: tuple[float, float, float, float],
    metadata: Optional[dict],
) -> tuple[float, float, float, float]:
    """Return the common header band for maps and full-window media."""
    image_x, image_y, image_width, image_height = image_rect
    axes = metadata.get("axes_box_fraction") if isinstance(metadata, dict) else None
    if isinstance(axes, dict):
        try:
            axes_top = float(axes["bottom"]) + float(axes["height"])
        except (KeyError, TypeError, ValueError):
            axes_top = 1.0
        reserved_height = image_height * max(0.0, 1.0 - axes_top)
        if reserved_height >= 24.0:
            return image_x, image_y + image_height - reserved_height, image_width, reserved_height
    try:
        fraction = float(metadata.get("runtime_header_fraction", 0.12)) if isinstance(metadata, dict) else 0.12
    except (TypeError, ValueError):
        fraction = 0.12
    header_height = image_height * max(0.08, min(0.20, fraction))
    return image_x, image_y + image_height - header_height, image_width, header_height


def metadata_has_reserved_header(metadata: Optional[dict]) -> bool:
    """Return whether a generated map already reserves blank header space."""
    axes = metadata.get("axes_box_fraction") if isinstance(metadata, dict) else None
    if not isinstance(axes, dict):
        return False
    try:
        axes_top = float(axes["bottom"]) + float(axes["height"])
    except (KeyError, TypeError, ValueError):
        return False
    return 0.02 <= 1.0 - axes_top <= 0.30


def presentation_header_metadata(metadata: Optional[dict]) -> Optional[dict]:
    """Keep the shared header fraction without inheriting a map's axes band."""
    if not isinstance(metadata, dict):
        return None
    try:
        fraction = float(metadata.get("runtime_header_fraction", 0.12))
    except (TypeError, ValueError):
        fraction = 0.12
    return {"runtime_header_fraction": max(0.08, min(0.20, fraction))}


def header_content_rect(
    outer_rect: tuple[float, float, float, float],
    metadata: Optional[dict],
    background_style: str,
    visible: bool = True,
) -> tuple[float, float, float, float]:
    """Return the full frame, or the area below an opaque black header."""
    if not visible or str(background_style or "off").strip().casefold() != "black":
        return outer_rect
    outer_x, outer_y, outer_width, _outer_height = outer_rect
    _header_x, header_y, _header_width, _header_height = runtime_header_band(
        outer_rect,
        None,
    )
    return (
        outer_x,
        outer_y,
        outer_width,
        max(1.0, header_y - outer_y),
    )


def map_image_rect_and_scale(
    outer_rect: tuple[float, float, float, float],
    image_size: tuple[float, float],
    metadata: Optional[dict],
    background_style: str,
    visible: bool = True,
) -> tuple[tuple[float, float, float, float], tuple[float, float]]:
    """Fit a map without changing its aspect ratio."""
    available = header_content_rect(
        outer_rect,
        metadata,
        background_style,
        visible,
    )
    available_x, available_y, available_width, available_height = available
    image_width, image_height = image_size
    content_top = 1.0
    if map_uses_dynamic_overlays(metadata) and metadata_has_reserved_header(metadata):
        axes = metadata["axes_box_fraction"]
        content_top = float(axes["bottom"]) + float(axes["height"])
    scale = min(
        available_width / max(image_width, 1.0),
        available_height / max(image_height * content_top, 1.0),
    )
    width, height = image_width * scale, image_height * scale
    return (
        available_x + (available_width - width) / 2.0,
        available_y + available_height - height * content_top,
        width,
        height,
    ), (scale, scale)


def fit_size_to_aspect(
    maximum_width: float,
    maximum_height: float,
    aspect_ratio: float,
) -> tuple[float, float]:
    """Return the largest positive size with the requested aspect ratio."""
    width = max(1.0, float(maximum_width))
    height = max(1.0, float(maximum_height))
    ratio = max(0.01, float(aspect_ratio))
    if width / height > ratio:
        width = height * ratio
    else:
        height = width / ratio
    return width, height


def time_lapse_header_title_font_size(
    image_rect: tuple[float, float, float, float],
    metadata: Optional[dict],
    font_factor: float,
    row_count: int,
) -> float:
    """Return the stage-title font size for the displayed map header."""
    image_x, image_y, image_width, image_height = image_rect
    _header_x, _header_y, _header_width, header_height = runtime_header_band(
        (image_x, image_y, image_width, image_height),
        metadata,
    )
    display_scale = max(
        0.65,
        min(max(1.0, image_width) / 1920.0, max(1.0, image_height) / 1080.0),
    )
    requested = max(9.0, 14.0 * float(font_factor)) * display_scale
    padding = max(2.0, header_height * 0.055)
    usable_height = max(1.0, header_height - 2.0 * padding)
    return max(
        8.0,
        min(requested, usable_height / (max(1, int(row_count)) + 0.35)),
    )


def runtime_header_text_shadow_color(
    background_style: str,
    shadow_color: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """Return the common title/clock shadow for the selected header layout."""
    alpha = 0.5 if str(background_style or "off").strip().casefold() == "off" else 0.0
    return (
        float(shadow_color[0]),
        float(shadow_color[1]),
        float(shadow_color[2]),
        alpha,
    )


def runtime_header_metrics_font_size(
    base_font_size: float,
    display_scale: float,
    usable_height: float,
) -> float:
    """Return the larger, three-row font used by the right statistics block."""
    return max(
        8.0,
        min(
            float(base_font_size) * 0.82 * float(display_scale),
            float(usable_height) / 3.15,
        ),
    )


def runtime_header_statistics_width(
    image_rect: tuple[float, float, float, float],
    metadata: Optional[dict],
    metrics_lines: tuple[str, ...],
    base_font_size: float,
    font_family: str = "System",
    font_style: str = "bold",
) -> float:
    """Measure the actual width occupied by right-aligned header statistics."""
    lines = tuple(str(line) for line in metrics_lines[:3] if str(line).strip())
    if not lines:
        return 0.0
    _header_x, _header_y, header_width, header_height = runtime_header_band(
        image_rect,
        metadata,
    )
    padding = max(2.0, header_height * 0.055)
    usable_height = max(1.0, header_height - 2.0 * padding)
    display_scale = max(
        0.65,
        min(max(1.0, header_width) / 1920.0, max(1.0, image_rect[3]) / 1080.0),
    )
    font_size = runtime_header_metrics_font_size(
        base_font_size,
        display_scale,
        usable_height,
    )
    font = caption_font(CaptionFontState(font_size, font_style, font_family))
    attributes = {NSFontAttributeName: font}
    parsed = [tuple(part.strip() for part in line.partition(":")[::2]) for line in lines]
    label_width = max(
        NSString.stringWithString_(f"{label}:").sizeWithAttributes_(attributes).width
        for label, _value in parsed
    )
    value_width = max(
        NSString.stringWithString_(value).sizeWithAttributes_(attributes).width
        for _label, value in parsed
    )
    return (
        max(5.0, header_width * 0.012)
        + label_width
        + max(5.0, font_size * 0.45)
        + value_width
    )


@lru_cache(maxsize=2048)
def header_text_size(text: str, size: float, family: str = "System", style: str = "bold") -> tuple[float, float]:
    font = caption_font(CaptionFontState(size, style, family))
    measured = NSString.stringWithString_(text).sizeWithAttributes_({NSFontAttributeName: font})
    return float(measured.width), float(measured.height)


@lru_cache(maxsize=512)
def fitted_header_text(text, width, size, family="System", style="bold", variants=()):
    """Prefer shorter location detail, then reduce type and finally ellipsize."""
    width = max(0., float(width))
    choices = tuple(dict.fromkeys((str(text),) + tuple(variants)))
    for candidate in choices:
        if header_text_size(candidate, size, family, style)[0] <= width:
            return candidate, size
    text = choices[-1]
    measured = header_text_size(text, size, family, style)[0]
    size = min(size, max(min(9., size), size * width / max(1., measured)))
    if header_text_size(text, size, family, style)[0] <= width:
        return text, size
    suffix = "..."
    if header_text_size(suffix, size, family, style)[0] > width:
        return "", size
    lo, hi = 0, len(text)
    while lo < hi:
        middle = (lo + hi + 1) // 2
        if header_text_size(text[:middle] + suffix, size, family, style)[0] <= width:
            lo = middle
        else:
            hi = middle - 1
    return text[:lo].rstrip() + suffix, size


def place_header_variants(place, metadata=None):
    """Keep full information in state; offer compact display-only alternatives."""
    full = " · ".join(part.strip() for part in str(place or "").splitlines() if part.strip())
    if not full:
        return ()
    choices = [full]
    details = metadata.get("place_details", {}) if isinstance(metadata, dict) else {}
    if isinstance(details, dict):
        town = str(details.get("locality") or "").strip()
        district = str(details.get("sub_locality") or "").strip()
        if town:
            choices.extend((" · ".join(dict.fromkeys(filter(None, (district, town)))), town))
    if len(choices) == 1:
        primary = re.split(r"\s*[\n,·]\s*| - ", full, maxsplit=1)[0].strip()
        choices.extend((primary, re.sub(r"\s*\([^)]*\)", "", primary).strip()))
    return tuple(dict.fromkeys(value for value in choices if value))


def responsive_header_layout(image_rect, metadata=None, *, has_date=True,
                             clock_visible=True, speedometer_visible=True, weather_visible=True,
                             metrics_lines=(), base_font_size=30., font_family="System", font_style="bold"):
    """One measured set of disjoint columns shared by both header renderers."""
    return _responsive_header_layout(tuple(runtime_header_band(image_rect, None)), float(image_rect[3]),
        bool(has_date), bool(clock_visible), bool(speedometer_visible), bool(weather_visible),
        tuple(str(line) for line in metrics_lines[:3] if str(line).strip()),
        float(base_font_size), str(font_family), str(font_style))


@lru_cache(maxsize=256)
def _responsive_header_layout(band, image_height, has_date, clock_visible, speed_visible,
                              weather_visible, metrics, base_font_size, family, style):
    x, y, width, height = band
    padding = max(2., height * .055)
    usable = max(1., height - 2 * padding)
    scale = max(.25, min(width / 1920., image_height / 1080.))
    font_size = runtime_header_metrics_font_size(base_font_size, scale, usable)

    def statistics_width(size):
        if not metrics:
            return 0.
        parsed = [tuple(part.strip() for part in line.partition(":")[::2]) for line in metrics]
        return (max(header_text_size(label + ":", size, family, style)[0] for label, _ in parsed)
                + max(5., size * .45)
                + max(header_text_size(value, size, family, style)[0] for _, value in parsed))

    stats_width = statistics_width(font_size)
    if stats_width > width * .26:
        font_size *= width * .26 / max(1., stats_width)
        stats_width = statistics_width(font_size)
    gap = max(3., width * .006)
    clock_factor = (2.9 if has_date else 1.) if clock_visible else 0.
    factors = clock_factor + float(speed_visible) + (1.12 if weather_visible else 0.)
    gaps = gap * (int(clock_visible) + int(speed_visible) + int(weather_visible) + int(bool(metrics)))
    size = max(1., min(usable, width / 14.,
        (width * .66 - stats_width - 2 * padding - gaps) / max(1., factors)))
    frame_y = y + (height - size) / 2
    left = x + padding
    clock = (left, frame_y, size * clock_factor, size)
    if clock_visible:
        left += clock[2] + gap
    speed = (left, frame_y, size if speed_visible else 0., size)
    if speed_visible:
        left += size + gap
    right = x + width - padding
    statistics_right = right
    if metrics:
        right -= stats_width + gap
    weather = (right - size * 1.12, frame_y, size * 1.12 if weather_visible else 0., size)
    if weather_visible:
        right = weather[0] - gap
    half_center = max(0., min(x + width / 2 - left, right - (x + width / 2)))
    return MappingProxyType(dict(band=band, center=(x + width / 2 - half_center, y + padding, 2 * half_center, usable),
                clock=clock, clock_size=size, speedometer=speed, weather=weather,
                statistics_right=statistics_right, statistics_font_size=font_size,
                secondary_weather=width >= 1200. and size >= 65.))


def draw_runtime_header(
    image_rect: tuple[float, float, float, float],
    metadata: Optional[dict],
    header_lines: tuple[str, ...],
    metrics_lines: tuple[str, ...],
    *,
    font_color,
    font_factor: float,
    base_font_size: float,
    background_style: str,
    background_color: tuple[float, float, float, float],
    shadow_color: tuple[float, float, float, float],
    font_family: str = "System",
    font_style: str = "bold",
    layout: Optional[dict] = None,
    place_variants: tuple[str, ...] = (),
    central_styles: tuple[str, str, str] = ("bold", "italic", "regular"),
) -> None:
    """Draw the shared clock/title/statistics header background and text."""
    header_x, header_y, header_width, header_height = runtime_header_band(image_rect, None)
    style = str(background_style or "off").strip().casefold()
    if style in {"black", "transparent"}:
        alpha = 0.48 if style == "transparent" else 1.0
        NSColor.colorWithSRGBRed_green_blue_alpha_(
            float(background_color[0]),
            float(background_color[1]),
            float(background_color[2]),
            alpha,
        ).setFill()
        NSBezierPath.fillRect_(NSMakeRect(header_x, header_y, header_width, header_height))
    text_shadow_color = runtime_header_text_shadow_color(
        style,
        shadow_color,
    )
    padding = max(2.0, header_height * 0.055)
    usable_height = max(1.0, header_height - 2.0 * padding)
    if layout is None:
        layout = responsive_header_layout(image_rect, metadata, metrics_lines=metrics_lines,
            base_font_size=base_font_size, font_family=font_family, font_style=font_style)
    center_x, _center_y, center_width, _center_height = layout["center"]

    display_scale = max(
        0.65,
        min(max(1.0, header_width) / 1920.0, max(1.0, image_rect[3]) / 1080.0),
    )
    title_lines = tuple(str(line).strip() for line in header_lines[:3])
    if title_lines:
        # Keep semantic row slots fixed, including disabled or unavailable rows.
        row_height = usable_height / 3.0
        requested = max(9.0, 14.0 * float(font_factor)) * display_scale
        first_size = max(8.0, min(requested * 1.12, row_height * 0.88))
        title_top = header_y + header_height - padding
        for index, line in enumerate(title_lines):
            if not line:
                continue
            row_style = central_styles[index]
            font_size = first_size if index == 0 else max(8.0, min(requested * 0.86, row_height * 0.78))
            variants = place_variants if index == len(title_lines) - 1 else ()
            line, font_size = fitted_header_text(line, center_width, font_size, font_family, row_style, variants)
            text_height = header_text_size(line, font_size, font_family, row_style)[1]
            if text_height > row_height * .94:
                font_size *= row_height * .94 / max(1., text_height)
            font = caption_font(CaptionFontState(font_size, row_style, font_family))
            text_height = NSString.stringWithString_(line).sizeWithAttributes_({NSFontAttributeName: font}).height
            baseline = title_top - (index + 1) * row_height + max(0.0, (row_height - text_height) / 2.0)
            draw_shadowed_text(
                line,
                center_x + center_width / 2.0,
                baseline,
                font,
                font_color,
                "center",
                text_shadow_color,
            )

    if metrics_lines:
        font_size = layout["statistics_font_size"]
        font = caption_font(CaptionFontState(font_size, font_style, font_family))
        line_height = max(font_size + 1.0, usable_height / 3.0)
        right_x = layout["statistics_right"]
        parsed = [tuple(part.strip() for part in str(line).partition(":")[::2]) for line in metrics_lines[:3]]
        values = [value for _label, value in parsed] or ["8000 m"]
        value_width = max(
            NSString.stringWithString_(value).sizeWithAttributes_({NSFontAttributeName: font}).width
            for value in values
        )
        colon_x = right_x - value_width - max(5.0, font_size * 0.45)
        top = header_y + header_height - padding
        for index, (label, value) in enumerate(parsed):
            baseline = top - (index + 1) * line_height
            draw_shadowed_text(f"{label}:", colon_x, baseline, font, font_color, "right", text_shadow_color)
            draw_shadowed_text(value, right_x, baseline, font, font_color, "right", text_shadow_color)


def create_runtime_header_overlay_image(
    width: float,
    height: float,
    metadata: Optional[dict],
    header_lines: tuple[str, ...],
    metrics_lines: tuple[str, ...],
    font_color,
    font_factor: float,
    base_font_size: float,
    background_style: str,
    background_color: tuple[float, float, float, float],
    shadow_color: tuple[float, float, float, float],
    reference_rect: Optional[tuple[float, float, float, float]] = None,
    font_family: str = "System",
    font_style: str = "bold",
    layout: Optional[dict] = None,
    place_variants: tuple[str, ...] = (),
    central_styles: tuple[str, str, str] = ("bold", "italic", "regular"),
):
    """Create the header layer used over full-window photos and videos."""
    image = NSImage.alloc().initWithSize_(NSMakeSize(width, height))
    image.lockFocus()
    draw_runtime_header(
        reference_rect or (0.0, 0.0, width, height),
        metadata,
        header_lines,
        metrics_lines,
        font_color=font_color,
        font_factor=font_factor,
        base_font_size=base_font_size,
        background_style=background_style,
        background_color=background_color,
        shadow_color=shadow_color,
        font_family=font_family,
        font_style=font_style,
        layout=layout,
        place_variants=place_variants,
        central_styles=central_styles,
    )
    image.unlockFocus()
    return image


def write_json_atomic(path: Path, payload: dict) -> None:
    """Write a small JSON state file atomically so the GUI never reads a partial update."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        os.replace(temporary_path, path)
    finally:
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass


def timed_points_from_metadata(metadata: Optional[dict]) -> list[dict]:
    """Load sidecar timing, falling back safely to distance-based estimates."""
    if isinstance(metadata, dict) and isinstance(metadata.get("block_timeline_points"), list):
        return metadata["block_timeline_points"]
    payload = metadata.get("timed_track_points") if isinstance(metadata, dict) else None
    points = []
    if isinstance(payload, list):
        relative_origin = datetime(1970, 1, 1, tzinfo=UTC)
        for item in payload:
            if not isinstance(item, dict):
                continue
            point_time = parse_iso_datetime(item.get("time_iso"))
            elapsed_seconds = safe_float(item.get("elapsed_seconds"))
            lat, lon = safe_float(item.get("lat")), safe_float(item.get("lon"))
            has_absolute_time = bool(
                item.get("has_absolute_time", point_time is not None)
            )
            if point_time is None and elapsed_seconds is not None:
                point_time = relative_origin + timedelta(seconds=max(0.0, elapsed_seconds))
            if point_time is not None and lat is not None and lon is not None:
                points.append(
                    {
                        "lat": lat,
                        "lon": lon,
                        "time": point_time,
                        "estimated": bool(item.get("estimated")),
                        "has_absolute_time": has_absolute_time,
                        "elevation_m": safe_float(item.get("elevation_m")),
                        "cumulative_distance_km": safe_float(item.get("cumulative_distance_km")),
                        "segment_index": int(item.get("segment_index", 0) or 0),
                        "running_speed_kmh": safe_float(item.get("running_speed_kmh")),
                    }
                )
    if len(points) >= 2:
        return timeline_points_with_distances(points)
    raw_points = metadata_track_points(metadata)
    repaired = timed_points_payload([{"lat": lat, "lon": lon} for lat, lon in raw_points])
    relative_origin = datetime(1970, 1, 1, tzinfo=UTC)
    return timeline_points_with_distances(
        [
            {
                "lat": item["lat"],
                "lon": item["lon"],
                "time": relative_origin
                + timedelta(seconds=float(item.get("elapsed_seconds", 0.0))),
                "estimated": True,
                "has_absolute_time": False,
                "elevation_m": item.get("elevation_m"),
                "cumulative_distance_km": item.get("cumulative_distance_km"),
                "segment_index": int(item.get("segment_index", 0) or 0),
                "running_speed_kmh": safe_float(item.get("running_speed_kmh")),
            }
            for item in repaired
        ]
    )


def timeline_points_with_distances(points: list[dict]) -> list[dict]:
    """Ensure every timeline point has a monotonic cumulative route distance."""
    running_distance = 0.0
    previous = None
    normalized = []
    for item in points:
        point = dict(item)
        if previous is not None:
            running_distance += haversine_km(previous["lat"], previous["lon"], point["lat"], point["lon"])
        stored_distance = safe_float(point.get("cumulative_distance_km"))
        if stored_distance is None or stored_distance < 0.0 or (normalized and stored_distance < normalized[-1]["cumulative_distance_km"]):
            stored_distance = running_distance
        point["cumulative_distance_km"] = stored_distance
        normalized.append(point)
        previous = point
    return normalized


def timeline_sample_count(duration_seconds: float) -> int:
    """Return the approximately 50 Hz sample count for one stage."""
    return max(1, math.ceil(float(duration_seconds) / 0.020))


def build_time_lapse_media_queue(events: list[tuple[Optional[float], int, PhotoListEntry]]) -> list[tuple[float, int, PhotoListEntry]]:
    """Keep control-file order and prevent the walker from moving backward."""
    queue = []
    current = 0.0
    for fraction, row_index, entry in events:
        if fraction is not None:
            current = max(current, max(0.0, min(1.0, float(fraction))))
        queue.append((current, row_index, entry))
    return queue


def build_walker_steering_plan(lines, repeat_ranges) -> dict[int, dict]:
    """Resolve one-shot and repeated walker-time controls by media row."""
    plan = {}
    pending = []
    for row_index, line in enumerate(lines):
        directive = None
        if is_control_directive(line) and not is_disabled_control_line(line):
            try:
                directive = parse_control_directive(line)
            except ControlSyntaxError:
                directive = None
        if directive is not None:
            actions = tuple(
                action
                for action in directive.actions
                if action.kind in {"set_time", "set_date", "ignore_time"}
            )
            if actions:
                pending.append((row_index, actions))
            continue
        if str(line).startswith("#"):
            continue
        sources = [
            (scope.source_row, tuple(
                action for action in scope.directive.actions
                if action.kind in {"set_time", "set_date", "ignore_time"}
            ))
            for scope in repeat_ranges_at_row(repeat_ranges, row_index, "all")
            if scope.family == "control"
        ]
        sources.extend(pending)
        state = {"ignore_time": False, "date": None, "time": None, "sources": []}
        seen = set()
        for source_row, actions in sorted(sources, key=lambda item: item[0]):
            for action in actions:
                identity = (source_row, action.kind, action.value)
                if identity in seen:
                    continue
                seen.add(identity)
                state["sources"].append(source_row)
                if action.kind == "ignore_time":
                    state.update(ignore_time=True, date=None, time=None)
                else:
                    state["ignore_time"] = False
                    state["date" if action.kind == "set_date" else "time"] = action.value
        if sources:
            plan[row_index] = state
        pending = []
    return plan


def apply_walker_steering_datetime(
    actual: Optional[datetime],
    steering: Optional[dict],
    reference: Optional[datetime],
) -> Optional[datetime]:
    """Apply route-only date/time components without changing media metadata."""
    if not steering:
        return actual
    if steering.get("ignore_time"):
        return None
    base = actual or reference
    if not isinstance(base, datetime):
        return None
    date_text, time_text = steering.get("date"), steering.get("time")
    try:
        chosen_date = datetime.strptime(date_text, "%Y-%m-%d").date() if date_text else base.date()
        chosen_time = datetime.strptime(
            time_text,
            "%H:%M:%S" if time_text and time_text.count(":") == 2 else "%H:%M",
        ).time() if time_text else base.time().replace(tzinfo=None)
    except (TypeError, ValueError):
        return actual
    return datetime.combine(chosen_date, chosen_time, tzinfo=base.tzinfo)


def absolute_timeline_bounds(points):
    if len(points) >= 2 and points[0].get("has_absolute_time") and points[-1].get("has_absolute_time"):
        start, end = points[0].get("time"), points[-1].get("time")
        if isinstance(start, datetime) and isinstance(end, datetime):
            return start, end
    return None


def member_media_target(context, span, local_position, relation, *, infer):
    """Keep authored relations authoritative; infer holds only in plain member runs."""
    identity, authored = context
    start, end = span[:2]
    if authored in {"after", "adjacent_after"}:
        return end, context
    if authored != "route":
        return start, context
    if not infer:
        return start + (local_position or 0.) * (end - start), None
    if local_position is None:
        return None, (identity, "stationary")
    hold = (identity, relation) if relation in {"before", "after"} else None
    return start + local_position * (end - start), hold


def advance_time_lapse_progress(
    progress: float,
    elapsed_seconds: float,
    stage_duration: float,
    next_media_fraction: Optional[float],
    media_blocks_next_event: bool,
) -> tuple[float, bool, bool]:
    """Advance motion, stopping only for media still inside its minimum time."""
    target = min(1.0, progress + max(0.0, elapsed_seconds) / stage_duration)
    if next_media_fraction is not None and target >= next_media_fraction:
        event_progress = max(progress, min(1.0, next_media_fraction))
        return event_progress, not media_blocks_next_event, media_blocks_next_event
    return target, False, False


def time_lapse_media_minimum_pending(
    media_active: bool,
    deadline: Optional[float],
    now: float,
) -> bool:
    """Return whether current media must delay replacement by the next item."""
    return bool(media_active and (deadline is None or now < deadline))


def interpolate_timeline_state(points: list[dict], fraction: float) -> Optional[dict]:
    """Interpolate position, time, distance, and height along one stage."""
    if not points:
        return None
    if len(points) == 1:
        point = points[0]
        return {
            "lat": point["lat"],
            "lon": point["lon"],
            "time": point.get("time"),
            "stage_distance_km": (safe_float(point.get("block_distance_km"))
                                  if point.get("block_distance_km") is not None
                                  else safe_float(point.get("cumulative_distance_km"))) or 0.0,
            "journey_distance_km": safe_float(point.get("journey_distance_km")),
            "profile_distance_km": safe_float(point.get("profile_distance_km")),
            "elevation_m": safe_float(point.get("elevation_m")),
            "running_speed_kmh": safe_float(point.get("running_speed_kmh")),
            "member_id": point.get("member_id"),
            "has_absolute_time": bool(point.get("has_absolute_time", True)),
        }
    fraction = max(0.0, min(1.0, fraction))
    first_time, last_time = points[0].get("time"), points[-1].get("time")
    target_time = None
    if "block_fraction" in points[0]:
        import bisect
        lower = max(0, min(len(points) - 2, bisect.bisect_right(
            points, fraction, key=lambda point: point["block_fraction"]) - 1))
        start, end = points[lower], points[lower + 1]
        span = end["block_fraction"] - start["block_fraction"]
        local = max(0., min(1., (fraction - start["block_fraction"]) / span)) if span > 0 else 0.
        if start.get("member_id") != end.get("member_id") or start.get("segment_index") != end.get("segment_index"):
            return interpolate_timeline_state([end if local >= 1 else start], 0)
        if isinstance(start.get("time"), datetime) and isinstance(end.get("time"), datetime):
            target_time = start["time"] + (end["time"] - start["time"]) * local
    elif not isinstance(first_time, datetime) or not isinstance(last_time, datetime) or any(
        not isinstance(point.get("time"), datetime) for point in points
    ):
        position = fraction * (len(points) - 1)
        lower = min(int(position), len(points) - 2)
        local = position - lower
    else:
        total = (last_time - first_time).total_seconds()
        if total <= 0:
            position = fraction * (len(points) - 1)
            lower = min(int(position), len(points) - 2)
            local = position - lower
        else:
            target_time = first_time + timedelta(seconds=total * fraction)
            lower = next(
                (index for index in range(len(points) - 1) if points[index + 1]["time"] >= target_time),
                len(points) - 2,
            )
            segment_seconds = (points[lower + 1]["time"] - points[lower]["time"]).total_seconds()
            local = 0.0 if segment_seconds <= 0 else (target_time - points[lower]["time"]).total_seconds() / segment_seconds
    start, end = points[lower], points[lower + 1]
    start_distance = safe_float(start.get("cumulative_distance_km")) or 0.0
    end_distance = safe_float(end.get("cumulative_distance_km"))
    if end_distance is None:
        end_distance = start_distance + haversine_km(start["lat"], start["lon"], end["lat"], end["lon"])
    block_start = safe_float(start.get("block_distance_km"))
    block_end = safe_float(end.get("block_distance_km"))
    start_elevation = safe_float(start.get("elevation_m"))
    end_elevation = safe_float(end.get("elevation_m"))
    if start_elevation is None:
        elevation_m = end_elevation
    elif end_elevation is None:
        elevation_m = start_elevation
    else:
        elevation_m = start_elevation + (end_elevation - start_elevation) * local
    start_speed = safe_float(start.get("running_speed_kmh"))
    end_speed = safe_float(end.get("running_speed_kmh"))
    if start_speed is None:
        running_speed_kmh = end_speed
    elif end_speed is None:
        running_speed_kmh = start_speed
    elif start.get("segment_index") != end.get("segment_index"):
        running_speed_kmh = start_speed if local < 0.5 else end_speed
    else:
        running_speed_kmh = start_speed + (end_speed - start_speed) * local
    journey_start = safe_float(start.get("journey_distance_km"))
    journey_end = safe_float(end.get("journey_distance_km"))
    return {
        "lat": start["lat"] + (end["lat"] - start["lat"]) * local,
        "lon": start["lon"] + (end["lon"] - start["lon"]) * local,
        "time": target_time,
        "stage_distance_km": (block_start + (block_end - block_start) * local
                              if block_start is not None and block_end is not None
                              else start_distance + (end_distance - start_distance) * local),
        "journey_distance_km": (journey_start + (journey_end - journey_start) * local
                                if journey_start is not None and journey_end is not None else None),
        "profile_distance_km": (float(start["profile_distance_km"]) +
            (float(end["profile_distance_km"]) - float(start["profile_distance_km"])) * local
            if start.get("profile_distance_km") is not None and end.get("profile_distance_km") is not None else None),
        "elevation_m": elevation_m,
        "running_speed_kmh": running_speed_kmh,
        "member_id": start.get("member_id"),
        "has_absolute_time": bool(start.get("has_absolute_time", True) and end.get("has_absolute_time", True)),
    }


def nice_speedometer_maximum(maximum_speed_kmh: Optional[float]) -> float:
    """Round a track maximum upward to a readable gauge scale, at least 7 km/h."""
    value = max(7.0, float(maximum_speed_kmh or 0.0))
    magnitude = 10.0 ** math.floor(math.log10(value))
    normalized = value / magnitude
    for candidate in (1.0, 2.0, 2.5, 5.0, 10.0):
        if normalized <= candidate:
            return candidate * magnitude
    return 10.0 * magnitude


def playback_audio_gain(config) -> float:
    """Session master gain leaves saved channel balances and authored levels intact."""
    return max(0.0, min(100.0, float(getattr(config, "session_volume_percent", 100.0)))) / 100.0


def interpolate_timeline_point(points: list[dict], fraction: float) -> Optional[tuple[float, float]]:
    """Compatibility wrapper returning only the interpolated coordinates."""
    state = interpolate_timeline_state(points, fraction)
    return None if state is None else (state["lat"], state["lon"])


def format_time_lapse_metrics(total_km: float, stage_km: float, elevation_m: Optional[float]) -> tuple[str, str, str]:
    """Format the three compact lines shown in a track-map header."""
    elevation_text = "--" if elevation_m is None else f"{elevation_m:.0f}"
    stage_text = f"{max(0.0, stage_km):.1f}".replace(".", ",")
    return (
        f"Total: {max(0.0, total_km):.0f} km",
        f"Stage: {stage_text} km",
        f"Height: {elevation_text} m",
    )


def photo_track_state(
    metadata: Optional[dict],
    latitude: Optional[float],
    longitude: Optional[float],
    media_datetime: Optional[datetime] = None,
) -> Optional[dict]:
    """Return the timed-track state best matching one Standard-mode medium."""
    if not isinstance(metadata, dict):
        return None
    points = metadata.get("timed_track_points")
    if metadata.get("stage_plan_version") and metadata.get("block_timeline_points"):
        span = metadata.get("block_member_spans", {}).get(metadata.get("active_member_id"))
        points = span[3] if span and len(span) > 3 else []
    candidates: list[dict] = []
    for point in points if isinstance(points, list) else ():
        if not isinstance(point, dict):
            continue
        point_lat = safe_float(point.get("lat", point.get("latitude")))
        point_lon = safe_float(point.get("lon", point.get("longitude")))
        stage_km = safe_float(point.get("cumulative_distance_km"))
        if point_lat is None or point_lon is None or stage_km is None:
            continue
        candidates.append({
            "lat": point_lat,
            "lon": point_lon,
            "stage_km": max(0.0, stage_km),
            "profile_distance_km": point.get("profile_distance_km"),
            "elevation_m": safe_float(point.get("elevation_m", point.get("elevation"))),
            "running_speed_kmh": safe_float(point.get("running_speed_kmh")),
            "time": point["time"] if isinstance(point.get("time"), datetime) else parse_iso_datetime(point.get("time_iso", point.get("time"))),
        })
    selected = None
    if candidates and isinstance(media_datetime, datetime):
        timed = [candidate for candidate in candidates if isinstance(candidate["time"], datetime)]
        if timed:
            selected = min(
                timed,
                key=lambda candidate: abs(
                    (
                        align_datetime_timezone(media_datetime, candidate["time"])
                        - candidate["time"]
                    ).total_seconds()
                ),
            )
    if selected is None and candidates and latitude is not None and longitude is not None:
        selected = min(
            candidates,
            key=lambda candidate: haversine_km(
                float(latitude),
                float(longitude),
                candidate["lat"],
                candidate["lon"],
            ),
        )
    if selected is None and candidates:
        selected = candidates[-1]
    return selected


def photo_track_state_by_location(
    metadata: Optional[dict],
    latitude: Optional[float],
    longitude: Optional[float],
    maximum_distance_km: float = 0.15,
) -> Optional[dict]:
    """Return a profile state only when the real media position is near the route."""
    if latitude is None or longitude is None:
        return None
    selected = photo_track_state(metadata, latitude, longitude, None)
    if selected is None:
        return None
    distance = haversine_km(
        float(latitude), float(longitude), selected["lat"], selected["lon"]
    )
    return selected if distance <= max(0.0, float(maximum_distance_km)) else None


def photo_track_metrics(
    metadata: Optional[dict],
    latitude: Optional[float],
    longitude: Optional[float],
    distance_before_stage_km: float,
    media_datetime: Optional[datetime] = None,
) -> tuple[str, ...]:
    """Return Time-Lapse-equivalent statistics at a photograph position."""
    if not isinstance(metadata, dict):
        return ()
    selected = photo_track_state(metadata, latitude, longitude, media_datetime)
    if selected is None:
        stage_km = track_length_from_metadata(metadata)
        if stage_km <= 0.0:
            return ()
        elevation_m = None
    else:
        stage_km = selected["stage_km"]
        elevation_m = selected["elevation_m"]
    return format_time_lapse_metrics(
        max(0.0, float(distance_before_stage_km)) + (stage_km if track_contributes(metadata) else 0.0),
        stage_km,
        elevation_m,
    )


def photo_track_speedometer(
    metadata: Optional[dict],
    latitude: Optional[float],
    longitude: Optional[float],
    media_datetime: Optional[datetime] = None,
) -> tuple[Optional[float], Optional[float]]:
    """Return the Standard-mode running speed and the stage's dial maximum."""
    selected = photo_track_state(metadata, latitude, longitude, media_datetime)
    speed = safe_float(selected.get("running_speed_kmh")) if selected is not None else None
    if speed is None:
        return None, None
    running = metadata.get("running_speed", {}) if isinstance(metadata, dict) else {}
    maximum = safe_float(running.get("maximum_running_speed_kmh")) if isinstance(running, dict) else None
    if maximum is None and isinstance(metadata, dict):
        points = metadata.get("timed_track_points")
        maximum = max(
            (
                safe_float(point.get("running_speed_kmh")) or 0.0
                for point in (points if isinstance(points, list) else ())
                if isinstance(point, dict)
            ),
            default=0.0,
        )
    return speed, nice_speedometer_maximum(maximum)


def track_length_from_metadata(metadata: Optional[dict]) -> float:
    """Return a stage length from modern or legacy plot metadata."""
    if not isinstance(metadata, dict):
        return 0.0
    stored_length = safe_float(metadata.get("track_length_km"))
    if stored_length is not None and stored_length >= 0.0:
        return stored_length
    timed_points = metadata.get("timed_track_points")
    if isinstance(timed_points, list) and timed_points:
        last_distance = safe_float(timed_points[-1].get("cumulative_distance_km")) if isinstance(timed_points[-1], dict) else None
        if last_distance is not None and last_distance >= 0.0:
            return last_distance
    points = metadata_track_points(metadata)
    return sum(
        haversine_km(start[0], start[1], end[0], end[1])
        for start, end in zip(points, points[1:])
    )


def normalized_track_duration(value: object) -> Optional[str]:
    """Return a zero-padded HH:MM duration stored in modern or legacy metadata."""
    text = str(value or "").strip()
    match = re.fullmatch(r"(\d+):(\d{1,2})(?::\d{1,2}(?:\.\d+)?)?", text)
    if match is None:
        return None
    hours = int(match.group(1))
    minutes = int(match.group(2))
    if minutes >= 60:
        return None
    return f"{hours:02d}:{minutes:02d}"


def format_elevation_change(value: object, arrow: str) -> Optional[str]:
    """Format ascent/descent compactly for the centered stage header."""
    metres = safe_float(value)
    if metres is None:
        return None
    metres = max(0.0, metres)
    if metres < 1000.0:
        return f"{arrow}{metres:.0f} m"
    return f"{arrow}{metres / 1000.0:.1f} km"


def track_endpoint_place(metadata: object, endpoint: str) -> Optional[str]:
    """Return one concise stored start/end place from a Track Map sidecar."""
    if not isinstance(metadata, dict):
        return None
    places = metadata.get("track_endpoint_places")
    if not isinstance(places, dict):
        return None
    value = places.get(endpoint)
    if not isinstance(value, dict):
        return None
    details = value.get("place_details")
    if isinstance(details, dict):
        locality = str(details.get("locality") or "").strip()
        if locality:
            return locality
        sublocality = str(details.get("subLocality") or "").strip()
        if sublocality:
            return sublocality
        areas = details.get("areasOfInterest")
        if isinstance(areas, list):
            for area in areas:
                area_text = str(area or "").strip()
                if area_text:
                    return area_text
        elif areas:
            area_text = str(areas).strip()
            if area_text:
                return area_text
        name = str(details.get("name") or "").strip()
        if name:
            return name
    place = str(value.get("place") or "").strip()
    if not place:
        return None
    concise = place.splitlines()[0].split(",", 1)[0].strip()
    concise = re.sub(r"\s+\([^)]*\)\s*$", "", concise).strip()
    return concise or place


def track_display_title(metadata: object, title_mode: str = "endpoint_places", remove_prefix: str = "") -> str:
    """Choose endpoint places by default and fall back to the GPX track name."""
    payload = metadata if isinstance(metadata, dict) else {}
    original_name = str(payload.get("track_name") or "")
    track_name = display_track_name(original_name, remove_prefix).strip()
    if original_name.strip() and not track_name:
        track_name = "Unnamed"
    if str(title_mode).strip().casefold() != "track_name":
        start_place = track_endpoint_place(payload, "start")
        end_place = track_endpoint_place(payload, "end")
        if start_place and end_place:
            return start_place if start_place == end_place else f"{start_place} - {end_place}"
        if start_place or end_place:
            return start_place or end_place or track_name
    return track_name


def track_header_lines(
    metadata: object,
    title_mode: str = "endpoint_places",
    *,
    omit_date: bool = False,
    details_override: Optional[str] = None,
    remove_prefix: str = "",
) -> tuple[str, ...]:
    """Build the dynamic GPX-stage title, date, and compact track statistics."""
    payload = metadata if isinstance(metadata, dict) else {}
    lines: list[str] = []
    title = track_display_title(payload, title_mode, remove_prefix)
    if title:
        lines.append(title)
    date_text = str(payload.get("track_date") or "").strip()
    length = safe_float(payload.get("track_length_km"))
    duration = normalized_track_duration(payload.get("track_duration"))
    details = str(details_override or "").strip()
    if not details:
        detail_parts = []
        if length is not None:
            detail_parts.append(f"{max(0.0, length):.1f} km")
        if duration is not None:
            detail_parts.append(f"{duration} h")
        ascent = format_elevation_change(payload.get("ascent_m"), "↑")
        descent = format_elevation_change(payload.get("descent_m"), "↓")
        if ascent:
            detail_parts.append(ascent)
        if descent:
            detail_parts.append(descent)
        details = " - ".join(detail_parts)
    if date_text and not omit_date:
        lines.append(f"{date_text} · {details}" if details else date_text)
    elif details:
        lines.append(details)
    return tuple(lines)


def dynamic_stage_header_lines(
    metadata: object,
    config: Config,
    *,
    relation_title: Optional[str] = None,
    clock_visible: bool = False,
) -> tuple[str, ...]:
    """Build the runtime header for GPX, adjacent-day, and media-only stages."""
    payload = metadata if isinstance(metadata, dict) else {}
    scene = scene_from_metadata(payload, show_header=True)
    if scene.stage_kind == "gpx_track":
        lines = track_header_lines(
            payload,
            getattr(config, "track_title_mode", "endpoint_places"),
            omit_date=clock_visible,
            details_override=relation_title,
            remove_prefix=getattr(config, "track_name_prefix", ""),
        )
        return ((numbered_track_title(lines[0], payload, getattr(config, "title_number", "stage"),
                                      getattr(config, "title_number_format", "period")),) + lines[1:]) if lines else lines
    if scene.stage_kind == "media_stage" and clock_visible:
        stage_title = str(
            payload.get("media_stage_name")
            or payload.get("track_name")
            or ""
        ).strip()
        return (stage_title,) if stage_title else ()
    return scene.header_lines


def selected_stage_header_lines(
    metadata: object,
    config: Config,
    *,
    place_text: Optional[str] = None,
    relation_title: Optional[str] = None,
) -> tuple[str, ...]:
    """Return stage name, statistics and location in fixed semantic row slots."""
    payload = metadata if isinstance(metadata, dict) else {}
    scene = scene_from_metadata(payload, show_header=True)
    if scene.stage_kind == "gpx_track":
        available = track_header_lines(
            payload,
            getattr(config, "track_title_mode", "endpoint_places"),
            omit_date=True,
            details_override=relation_title,
            remove_prefix=getattr(config, "track_name_prefix", ""),
        )
        stage_name = numbered_track_title(available[0], payload, getattr(config, "title_number", "stage"),
                                          getattr(config, "title_number_format", "period")) if available else ""
        track_details = available[1] if len(available) > 1 else ""
    else:
        stage_name = str(
            payload.get("media_stage_name")
            or payload.get("track_name")
            or (scene.header_lines[0] if scene.header_lines else "")
        ).strip()
        track_details = str(relation_title or "").strip()
    concise_place = " · ".join(
        part.strip() for part in str(place_text or "").splitlines() if part.strip()
    )
    selected = (
        stage_name if getattr(config, "header_stage_name", True) else "",
        track_details if getattr(config, "header_track_details", True) else "",
        concise_place if getattr(config, "header_place_name", True) else "",
    )
    return selected


def track_metadata_supports_clock(metadata: object) -> bool:
    """Return whether a GPX or media stage can display a meaningful clock."""
    if not isinstance(metadata, dict):
        return False
    timed_points = metadata.get("timed_track_points")
    if isinstance(timed_points, list) and any(
        isinstance(point, dict)
        and str(point.get("time_iso") or point.get("time") or "").strip()
        for point in timed_points
    ):
        return True
    media_points = metadata.get("media_points")
    return isinstance(media_points, list) and any(
        isinstance(point, dict)
        and str(point.get("time_iso") or point.get("time") or "").strip()
        for point in media_points
    )


if APPKIT_AVAILABLE:
    _PILGRIM_FRAME_IMAGES = None

    def load_pilgrim_frame_images():
        """Load the standing frame and eight walking frames once per process."""
        global _PILGRIM_FRAME_IMAGES
        if _PILGRIM_FRAME_IMAGES is not None:
            return _PILGRIM_FRAME_IMAGES
        frames = []
        for index in range(9):
            path = bundled_resource_path(f"pilgrim-frame{index:02d}-rigged-512.png")
            image = NSImage.alloc().initWithContentsOfFile_(str(path)) if path.exists() else None
            if image is None:
                frames = []
                break
            frames.append(image)
        _PILGRIM_FRAME_IMAGES = tuple(frames)
        return _PILGRIM_FRAME_IMAGES


    class SpeedometerView(NSView):
        """Small retained analog gauge with a bounded one-second needle slew."""

        def initWithFrame_(self, frame):
            self = objc.super(SpeedometerView, self).initWithFrame_(frame)
            if self is None:
                return None
            self.current_speed = 0.0
            self.target_speed = 0.0
            self.maximum_speed = 7.0
            self.last_update = time.monotonic()
            return self

        def setSpeed_maximum_(self, speed, maximum):
            now = time.monotonic()
            maximum = max(7.0, float(maximum or 7.0))
            elapsed = max(0.0, now - self.last_update)
            max_change = maximum * min(1.0, elapsed / 1.0)
            self.target_speed = max(0.0, min(float(speed or 0.0), maximum))
            delta = self.target_speed - self.current_speed
            self.current_speed += max(-max_change, min(max_change, delta))
            self.maximum_speed = maximum
            self.last_update = now
            self.setNeedsDisplay_(True)

        def drawRect_(self, _dirty_rect):
            bounds = self.bounds()
            width, height = float(bounds.size.width), float(bounds.size.height)
            size = min(width, height)
            if size <= 4.0:
                return
            center = (width / 2.0, height / 2.0)
            radius = size * 0.48
            ns_color((0.0, 0.0, 0.0, 0.52)).setFill()
            dial = NSBezierPath.bezierPathWithOvalInRect_(
                NSMakeRect(center[0] - radius, center[1] - radius, 2 * radius, 2 * radius)
            )
            dial.fill()
            ns_color(COLOR_NAMES["white"]).setStroke()
            for tick in range(9):
                angle = math.radians(210.0 - 240.0 * tick / 8.0)
                outer = radius * 0.72
                inner = radius * (0.61 if tick % 2 else 0.55)
                path = NSBezierPath.bezierPath()
                path.moveToPoint_((center[0] + inner * math.cos(angle), center[1] + inner * math.sin(angle)))
                path.lineToPoint_((center[0] + outer * math.cos(angle), center[1] + outer * math.sin(angle)))
                path.setLineWidth_(max(1.5, size * 0.028))
                path.stroke()
            scale_font = NSFont.boldSystemFontOfSize_(max(9.0, size * 0.115))
            label_ticks = (0, 2, 4, 6, 8) if size >= 92.0 else (0, 4, 8)
            for tick in label_ticks:
                value = self.maximum_speed * tick / 8.0
                label = f"{value:.0f}" if abs(value - round(value)) < 0.05 else f"{value:.1f}"
                angle = math.radians(210.0 - 240.0 * tick / 8.0)
                label_radius = radius * 0.88
                label_size = NSString.stringWithString_(label).sizeWithAttributes_({NSFontAttributeName: scale_font})
                label_center = (
                    center[0] + label_radius * math.cos(angle),
                    center[1] + label_radius * math.sin(angle),
                )
                NSString.stringWithString_(label).drawAtPoint_withAttributes_(
                    (label_center[0] - label_size.width / 2.0, label_center[1] - label_size.height / 2.0),
                    {NSFontAttributeName: scale_font, NSForegroundColorAttributeName: ns_color(COLOR_NAMES["white"])},
                )
            fraction = max(0.0, min(1.0, self.current_speed / self.maximum_speed))
            angle = math.radians(210.0 - 240.0 * fraction)
            needle = NSBezierPath.bezierPath()
            needle.moveToPoint_(center)
            needle.lineToPoint_((center[0] + radius * 0.72 * math.cos(angle), center[1] + radius * 0.72 * math.sin(angle)))
            ns_color(COLOR_NAMES["red"]).setStroke()
            needle.setLineWidth_(max(3.0, size * 0.052))
            needle.setLineCapStyle_(NSRoundLineCapStyle)
            needle.stroke()
            label = f"{self.current_speed:.1f} km/h"
            font_size = max(6.0, size * 0.135)
            font_size = min(font_size, font_size * width * .94 /
                max(1., header_text_size(label, font_size)[0]))
            font = NSFont.boldSystemFontOfSize_(font_size)
            label_size = NSString.stringWithString_(label).sizeWithAttributes_({NSFontAttributeName: font})
            NSString.stringWithString_(label).drawAtPoint_withAttributes_(
                (
                    (width - label_size.width) / 2.0,
                    center[1] - radius * 0.69 - label_size.height / 2.0,
                ),
                {NSFontAttributeName: font, NSForegroundColorAttributeName: ns_color(COLOR_NAMES["white"])},
            )


    class WeatherBadgeView(NSView):
        """Retained compact Open-Meteo badge drawn without external icon assets."""

        def initWithFrame_(self, frame):
            self = objc.super(WeatherBadgeView, self).initWithFrame_(frame)
            if self is None:
                return None
            self.weather = None
            self.primary = "temperature"
            self.secondary = "none"
            self.show_icon = True
            return self

        def setWeather_primary_secondary_icon_(self, weather, primary, secondary, show_icon):
            self.weather = weather if isinstance(weather, dict) else None
            self.primary = str(primary or "temperature")
            self.secondary = str(secondary or "none")
            self.show_icon = bool(show_icon)
            self.setNeedsDisplay_(True)

        def drawRect_(self, _dirty_rect):
            if self.weather is None:
                return
            bounds = self.bounds()
            width, height = float(bounds.size.width), float(bounds.size.height)
            if width < 20.0 or height < 20.0:
                return
            ns_color((0.0, 0.0, 0.0, 0.52)).setFill()
            background = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
                NSMakeRect(0.0, 0.0, width, height),
                max(4.0, height * 0.08),
                max(4.0, height * 0.08),
            )
            background.fill()
            padding = max(3.0, height * 0.05)
            color = ns_color(COLOR_NAMES["white"])

            def draw_centered(text, y, font):
                if not text:
                    return
                value = NSString.stringWithString_(text)
                size = value.sizeWithAttributes_({NSFontAttributeName: font})
                if size.width > width - 2 * padding:
                    font = NSFont.systemFontOfSize_(font.pointSize() * (width - 2 * padding) / size.width)
                    size = value.sizeWithAttributes_({NSFontAttributeName: font})
                value.drawAtPoint_withAttributes_(
                    ((width - size.width) / 2.0, y),
                    {
                        NSFontAttributeName: font,
                        NSForegroundColorAttributeName: color,
                    },
                )

            primary = format_weather_value(self.weather, self.primary)
            secondary = format_weather_value(self.weather, self.secondary)
            font = NSFont.boldSystemFontOfSize_(max(10.0, height * 0.19))
            small_font = NSFont.systemFontOfSize_(max(8.0, height * 0.15))
            if self.show_icon:
                icon = weather_condition_symbol(self.weather.get("weather_code"))
                cloud_cover = weather_cloud_cover_text(self.weather)
                icon_font = NSFont.systemFontOfSize_(max(12.0, height * 0.32))
                icon_value = NSString.stringWithString_(icon)
                icon_size = icon_value.sizeWithAttributes_(
                    {NSFontAttributeName: icon_font}
                )
                cloud_value = NSString.stringWithString_(cloud_cover)
                cloud_size = cloud_value.sizeWithAttributes_(
                    {NSFontAttributeName: small_font}
                )
                gap = height * 0.035 if cloud_cover else 0.0
                group_x = (
                    width - icon_size.width - gap - cloud_size.width
                ) / 2.0
                icon_y = height * 0.62
                icon_value.drawAtPoint_withAttributes_(
                    (group_x, icon_y),
                    {
                        NSFontAttributeName: icon_font,
                        NSForegroundColorAttributeName: color,
                    },
                )
                if cloud_cover:
                    cloud_value.drawAtPoint_withAttributes_(
                        (
                            group_x + icon_size.width + gap,
                            icon_y + (icon_size.height - cloud_size.height) / 2.0,
                        ),
                        {
                            NSFontAttributeName: small_font,
                            NSForegroundColorAttributeName: color,
                        },
                    )
            draw_centered(
                primary,
                height * (0.35 if self.show_icon else 0.50),
                font,
            )
            draw_centered(secondary, height * 0.18, small_font)
            credit_font = NSFont.systemFontOfSize_(max(7.0, height * 0.075))
            draw_centered("Open-Meteo", padding * 0.45, credit_font)


    class ElevationProfileOverlayView(NSView):
        """Retained route-free profile inset with lightweight position markers."""

        def initWithFrame_(self, frame):
            self = objc.super(ElevationProfileOverlayView, self).initWithFrame_(frame)
            if self is None:
                return None
            self.map_image = None
            self.map_metadata = None
            self.profile_image = None
            self.profile_source_image = None
            self.profile_color_key = None
            self.profile_metadata = None
            self.pilgrim_marker = None
            self.media_marker = None
            self.header_background_style = "off"
            self.header_visible = False
            self.profile_layout_key = None
            self.profile_layout_rect = None
            self.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            self.setHidden_(True)
            return self

        def isOpaque(self):
            return False

        @objc.python_method
        def configure(
            self,
            map_image,
            map_metadata,
            profile_image,
            profile_metadata,
            pilgrim_marker=None,
            media_marker=None,
            *,
            header_background_style="off",
            header_visible=False,
            route_color=None,
        ) -> None:
            layout_changed = (
                map_image is not self.map_image
                or map_metadata is not self.map_metadata
                or profile_image is not self.profile_source_image
                or str(header_background_style or "off") != self.header_background_style
                or bool(header_visible) != self.header_visible
            )
            self.map_image = map_image
            self.map_metadata = map_metadata
            color_key = (id(profile_image), id(profile_metadata), route_color)
            if color_key != self.profile_color_key:
                self.profile_image = colorized_profile_image(profile_image, profile_metadata, route_color)
                self.profile_color_key = color_key
            self.profile_source_image = profile_image
            self.profile_metadata = profile_metadata
            self.pilgrim_marker = pilgrim_marker
            self.media_marker = media_marker
            self.header_background_style = str(header_background_style or "off")
            self.header_visible = bool(header_visible)
            if layout_changed:
                self.profile_layout_key = None
                self.profile_layout_rect = None
            visible = map_image is not None and profile_image is not None and profile_metadata is not None
            self.setHidden_(not visible)
            if visible:
                self.setNeedsDisplay_(True)

        @objc.python_method
        def clear(self) -> None:
            self.configure(None, None, None, None)

        def _marker_view_point(self, marker, profile_rect):
            if marker is None or self.profile_image is None:
                return None
            try:
                distance, elevation = marker
            except (TypeError, ValueError):
                return None
            point = elevation_profile_marker_point(
                self.profile_metadata,
                distance,
                elevation,
            )
            if point is None:
                return None
            profile_width, profile_height = image_size_tuple(self.profile_image)
            return (
                profile_rect[0] + point[0] / max(1.0, profile_width) * profile_rect[2],
                profile_rect[1] + point[1] / max(1.0, profile_height) * profile_rect[3],
            )

        @staticmethod
        def _draw_solid_marker(point, radius: float) -> None:
            white = NSBezierPath.bezierPathWithOvalInRect_(
                NSMakeRect(point[0] - radius - 1.5, point[1] - radius - 1.5, 2.0 * radius + 3.0, 2.0 * radius + 3.0)
            )
            ns_color(COLOR_NAMES["white"]).setFill()
            white.fill()
            red = NSBezierPath.bezierPathWithOvalInRect_(
                NSMakeRect(point[0] - radius, point[1] - radius, 2.0 * radius, 2.0 * radius)
            )
            ns_color(COLOR_NAMES["red"]).setFill()
            red.fill()

        @staticmethod
        def _draw_ring_marker(point, radius: float) -> None:
            ring = NSBezierPath.bezierPathWithOvalInRect_(
                NSMakeRect(point[0] - radius, point[1] - radius, 2.0 * radius, 2.0 * radius)
            )
            ns_color(COLOR_NAMES["white"]).setStroke()
            ring.setLineWidth_(max(3.0, radius * 0.55))
            ring.stroke()
            ns_color(COLOR_NAMES["red"]).setStroke()
            ring.setLineWidth_(max(1.5, radius * 0.30))
            ring.stroke()

        def drawRect_(self, _dirty_rect):
            if self.map_image is None or self.profile_image is None:
                return
            bounds = self.bounds()
            image_rect, _scale = map_image_rect_and_scale(
                (0.0, 0.0, float(bounds.size.width), float(bounds.size.height)),
                image_size_tuple(self.map_image),
                self.map_metadata,
                self.header_background_style,
                self.header_visible,
            )
            layout_key = (
                round(float(bounds.size.width), 3),
                round(float(bounds.size.height), 3),
                id(self.map_image),
                id(self.map_metadata),
                id(self.profile_image),
                self.header_background_style,
                self.header_visible,
            )
            if self.profile_layout_key != layout_key or self.profile_layout_rect is None:
                self.profile_layout_rect = unframed_media_rect_for_map_view(
                    self.map_image,
                    self.map_metadata,
                    self.profile_image,
                    image_rect,
                )
                self.profile_layout_key = layout_key
            profile_rect = self.profile_layout_rect
            profile_width, profile_height = image_size_tuple(self.profile_image)
            NSGraphicsContext.saveGraphicsState()
            try:
                shadow = NSShadow.alloc().init()
                shadow.setShadowOffset_(NSMakeSize(8.0, -8.0))
                shadow.setShadowBlurRadius_(14.0)
                shadow.setShadowColor_(
                    NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.58)
                )
                shadow.set()
                self.profile_image.drawInRect_fromRect_operation_fraction_(
                    NSMakeRect(*profile_rect),
                    NSMakeRect(0.0, 0.0, profile_width, profile_height),
                    NSCompositingOperationSourceOver,
                    1.0,
                )
            finally:
                NSGraphicsContext.restoreGraphicsState()
            pilgrim_point = self._marker_view_point(self.pilgrim_marker, profile_rect)
            media_point = self._marker_view_point(self.media_marker, profile_rect)
            radius = max(3.0, min(10.0, min(profile_rect[2], profile_rect[3]) * 0.025))
            if pilgrim_point is not None:
                if media_point is not None and math.hypot(
                    media_point[0] - pilgrim_point[0],
                    media_point[1] - pilgrim_point[1],
                ) > radius * 1.5:
                    self._draw_ring_marker(media_point, radius)
                self._draw_solid_marker(pilgrim_point, radius)
            elif media_point is not None:
                self._draw_ring_marker(media_point, radius)


    class TimeLapseMapView(NSView):
        """Draw retained maps plus a changing arrow/media layer without image churn."""

        def initWithFrame_(self, frame):
            self = objc.super(TimeLapseMapView, self).initWithFrame_(frame)
            if self is None:
                return None
            self.map_image = None
            self.map_metadata = None
            self.route_points = []
            self.arrow_latlon = None
            self.media_marker_latlon = None
            self.media_marker_fixed_arrow = False
            self.media_image = None
            self.caption_directive = None
            self.caption_font_state = None
            self.media_draw_frame = True
            self.highlight_route = False
            self.projected_highlight_key = None
            self.projected_highlight_segments = []
            self.route_visible = True
            self.route_color = COLOR_NAMES["blue"]
            self.route_width = 4.0
            self.marker_color = COLOR_NAMES[DEFAULT_DOT_COLOR_NAME]
            self.marker_radius = DEFAULT_DOT_SIZE
            self.arrow_factor = 1.0
            self.marker_style = "pilgrim"
            self.pilgrim_frames = load_pilgrim_frame_images()
            self.pilgrim_walk_state = PilgrimWalkState()
            self.stage_tangent = None
            self.pilgrim_rotation_degrees = 0.0
            self.pilgrim_mirrored = False
            self.media_min_fraction = 0.5
            self.adaptive_media_overlap = True
            self.media_layout_override = None
            self.effective_media_layout_mode = "track_clear"
            self.media_placement_cache_key = None
            self.media_clear_rects = None
            self.current_media_corner = None
            self.current_media_outer_rect = None
            self.current_media_content_rect = None
            self.media_target_outer_rect = None
            self.media_target_content_rect = None
            self.media_layout_animation_started = None
            self.media_layout_animation_timer = None
            self.media_layout_animation_generation = 0
            self.media_layout_geometry_key = None
            self.media_corner_last_changed = 0.0
            self.media_video_view = None
            self.place_text = None
            self.metrics_lines = ()
            self.metrics_total_distance_km = 0.0
            self.relation_title = None
            self.header_lines = ()
            self.header_background_style = "black"
            self.unified_header_enabled = True
            self.overlay_font_size = 30.0
            self.overlay_font_family = "System"
            self.overlay_font_style = "bold"
            self.overlay_font_color = COLOR_NAMES["white"]
            self.overlay_background_color = COLOR_NAMES["black"]
            self.overlay_shadow_color = COLOR_NAMES["black"]
            self.map_header_font_factor = 2.2
            self.header_row_count = 3
            self.weather_primary = "temperature"
            self.weather_secondary = "none"
            self.weather_condition_icon = True
            self.clock_overlay_key = None
            self.clock_overlay_image = None
            self.clock_view = NSImageView.alloc().initWithFrame_(NSMakeRect(0.0, 0.0, 1.0, 1.0))
            self.clock_view.setImageAlignment_(NSImageAlignCenter)
            self.clock_view.setImageScaling_(NSImageScaleProportionallyUpOrDown)
            self.clock_view.setAlphaValue_(0.0)
            self.addSubview_(self.clock_view)
            self.speedometer_view = SpeedometerView.alloc().initWithFrame_(NSMakeRect(0.0, 0.0, 1.0, 1.0))
            self.speedometer_view.setHidden_(True)
            self.addSubview_(self.speedometer_view)
            self.weather_view = WeatherBadgeView.alloc().initWithFrame_(NSMakeRect(0.0, 0.0, 1.0, 1.0))
            self.weather_view.setHidden_(True)
            self.addSubview_(self.weather_view)
            self.elevation_profile_view = ElevationProfileOverlayView.alloc().initWithFrame_(self.bounds())
            self.addSubview_(self.elevation_profile_view)
            self.caption_view = NSImageView.alloc().initWithFrame_(self.bounds())
            self.caption_view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            self.caption_view.setImageScaling_(NSImageScaleProportionallyUpOrDown)
            self.caption_view.setAlphaValue_(0.0)
            self.addSubview_(self.caption_view)
            self.header_state_generation = 0
            return self

        def configureWithImage_metadata_routePoints_arrowLatLon_mediaImage_highlightRoute_(self, image, metadata, route_points, arrow_latlon, media_image, highlight_route):
            stage_changed = image is not self.map_image or metadata is not self.map_metadata or route_points is not self.route_points
            media_changed = media_image is not self.media_image
            self.map_image = image
            self.map_metadata = metadata
            self.route_points = route_points or []
            self.arrow_latlon = arrow_latlon
            self.media_image = media_image
            self.highlight_route = highlight_route
            if stage_changed:
                self.projected_highlight_key = None
                self.projected_highlight_segments = []
                self.media_placement_cache_key = None
                self.media_clear_rects = None
                self.current_media_corner = None
                self.pilgrim_walk_state.reset()
                self.stage_tangent = self.fixedStageTangent()
                self.pilgrim_rotation_degrees, self.pilgrim_mirrored = pilgrim_orientation_for_tangent(
                    self.stage_tangent
                )
            if stage_changed or media_changed:
                self._reset_media_layout_animation()
            self.setNeedsDisplay_(True)

        def _reset_media_layout_animation(self):
            self.media_layout_animation_generation += 1
            if self.media_layout_animation_timer is not None:
                self.media_layout_animation_timer.invalidate()
                self.media_layout_animation_timer = None
            self.current_media_outer_rect = None
            self.current_media_content_rect = None
            self.media_target_outer_rect = None
            self.media_target_content_rect = None
            self.media_layout_animation_started = None
            self.current_media_corner = None
            self.media_layout_geometry_key = None

        @staticmethod
        def _rect_tuple(rect):
            return tuple(float(value) for value in rect)

        @staticmethod
        def _interpolate_rect(start, end, fraction):
            eased = fraction * fraction * (3.0 - 2.0 * fraction)
            return tuple(a + (b - a) * eased for a, b in zip(start, end))

        def mediaAnimationTick_(self, timer):
            if int(timer.userInfo() or -1) != self.media_layout_animation_generation:
                timer.invalidate()
                return
            if self.media_layout_animation_started is None:
                timer.invalidate()
                self.media_layout_animation_timer = None
                return
            elapsed = time.monotonic() - self.media_layout_animation_started
            if elapsed >= 0.35:
                self.current_media_outer_rect = self.media_target_outer_rect
                self.current_media_content_rect = self.media_target_content_rect
                self.media_layout_animation_started = None
                timer.invalidate()
                self.media_layout_animation_timer = None
            self.setNeedsDisplay_(True)
            if self.caption_directive is not None:
                self.updateCaptionOverlay()

        def _display_media_rects(self, outer, content):
            outer = self._rect_tuple(outer)
            content = self._rect_tuple(content)
            target_changed = (
                self.media_target_outer_rect != outer
                or self.media_target_content_rect != content
            )
            if self.current_media_outer_rect is None or self.current_media_content_rect is None:
                self.current_media_outer_rect = outer
                self.current_media_content_rect = content
                self.media_target_outer_rect = outer
                self.media_target_content_rect = content
            elif target_changed:
                if self.media_layout_animation_started is not None:
                    elapsed = min(1.0, (time.monotonic() - self.media_layout_animation_started) / 0.35)
                    self.current_media_outer_rect = self._interpolate_rect(
                        self.current_media_outer_rect, self.media_target_outer_rect, elapsed
                    )
                    self.current_media_content_rect = self._interpolate_rect(
                        self.current_media_content_rect, self.media_target_content_rect, elapsed
                    )
                self.media_target_outer_rect = outer
                self.media_target_content_rect = content
                self.media_layout_animation_started = time.monotonic()
                self.media_layout_animation_generation += 1
                if self.media_layout_animation_timer is not None:
                    self.media_layout_animation_timer.invalidate()
                self.media_layout_animation_timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
                    1.0 / 60.0,
                    self,
                    "mediaAnimationTick:",
                    self.media_layout_animation_generation,
                    True,
                )
            if self.media_layout_animation_started is not None:
                fraction = min(1.0, (time.monotonic() - self.media_layout_animation_started) / 0.35)
                return (
                    self._interpolate_rect(self.current_media_outer_rect, self.media_target_outer_rect, fraction),
                    self._interpolate_rect(self.current_media_content_rect, self.media_target_content_rect, fraction),
                )
            return self.current_media_outer_rect, self.current_media_content_rect

        def _update_clock_overlay(self, clock_time, date_text, enabled):
            """Update the retained clock overlay only when its content or size changes."""
            if not enabled or (clock_time is None and not date_text):
                if self.clock_overlay_key is None and self.clock_overlay_image is None:
                    return
                self.clock_view.setAlphaValue_(0.0)
                self.clock_view.setImage_(None)
                self.clock_overlay_key = None
                self.clock_overlay_image = None
                return
            bounds = self.bounds()
            image_rect = self.headerReferenceRect()
            layout = self.responsiveHeaderLayout()
            frame, clock_size = layout["clock"], layout["clock_size"]
            date_font_size = time_lapse_header_title_font_size(
                (
                    float(image_rect.origin.x),
                    float(image_rect.origin.y),
                    float(image_rect.size.width),
                    float(image_rect.size.height),
                ),
                None,
                self.map_header_font_factor,
                self.header_row_count,
            )
            key = (
                clock_time,
                str(date_text or ""),
                round(clock_size, 2),
                round(date_font_size, 2),
                tuple(round(float(value), 4) for value in self.overlay_font_color),
                tuple(round(float(value), 4) for value in self.overlay_shadow_color),
                str(self.header_background_style),
            )
            if key != self.clock_overlay_key:
                self.clock_overlay_image = create_clock_overlay_image(
                    clock_size,
                    clock_time[0] if clock_time is not None else None,
                    clock_time[1] if clock_time is not None else None,
                    date_text,
                    date_on_right=True,
                    date_font_size=date_font_size,
                    reserve_date_space=True,
                    font_color=self.overlay_font_color,
                    shadow_color=self.overlay_shadow_color,
                    background_style=self.header_background_style,
                )
                self.clock_view.setImage_(self.clock_overlay_image)
                self.clock_overlay_key = key
            self.clock_view.setFrame_(
                NSMakeRect(
                    frame[0],
                    frame[1],
                    frame[2],
                    frame[3],
                )
            )
            self.clock_view.setAlphaValue_(1.0)

        def _raise_clock_overlay(self):
            """Keep the clock above an optional AVPlayer child view."""
            self.elevation_profile_view.removeFromSuperview()
            self.addSubview_(self.elevation_profile_view)
            self.clock_view.removeFromSuperview()
            self.addSubview_(self.clock_view)
            self.speedometer_view.removeFromSuperview()
            self.addSubview_(self.speedometer_view)
            self.weather_view.removeFromSuperview()
            self.addSubview_(self.weather_view)
            self.caption_view.removeFromSuperview()
            self.addSubview_(self.caption_view)

        def apply_header_state(
            self,
            state: Optional[SlideshowHeaderState],
            enabled: bool = True,
            mode: str = "full",
        ) -> None:
            """Apply shared header content using this map view's local geometry."""
            display_mode = normalize_header_mode(mode)
            visible = bool(
                state is not None
                and enabled
                and state.visible
                and display_mode != "off"
            )
            full = visible and display_mode == "full"
            self.header_components = dict(has_date=bool(state and state.clock_date_text),
                clock_visible=bool(visible and state and state.clock_visible),
                speedometer_visible=bool(full and state and state.speedometer_visible),
                weather_visible=bool(full and state and state.weather_visible))
            self.header_place_variants = getattr(state, "place_variants", ()) if visible else ()
            self.header_components.update(dict(getattr(state, "layout_components", ())))
            self.header_layout_metrics = getattr(state, "layout_metrics", ()) or tuple(state.metrics if state else ())
            self.central_header_styles = getattr(state, "central_styles", ("bold", "italic", "regular"))
            self.header_state_generation = state.generation if state is not None else 0
            self.header_lines = state.lines if visible else ()
            self.metrics_lines = state.metrics if visible else ()
            self.header_background_style = state.background_style if visible else "off"
            if state is None:
                self._update_clock_overlay(None, None, False)
                self._update_speedometer(None, None, False)
                self._update_weather(None, False, False)
            else:
                self.overlay_font_size = state.font_size
                self.overlay_font_family = state.font_family
                self.overlay_font_style = state.font_style
                self.overlay_font_color = state.font_color
                self.overlay_background_color = state.background_color
                self.overlay_shadow_color = state.shadow_color
                self.map_header_font_factor = state.font_factor
                self.weather_primary = state.weather_primary
                self.weather_secondary = state.weather_secondary
                self.weather_condition_icon = state.weather_condition_icon
                self._update_clock_overlay(
                    state.clock_time if visible and state.clock_visible else None,
                    state.clock_date_text if visible and (getattr(state, "date_visible", False) or state.clock_visible) else None,
                    bool(visible and (state.clock_visible or getattr(state, "date_visible", False))),
                )
                self._update_speedometer(
                    state.running_speed_kmh if visible else None,
                    state.speedometer_maximum_kmh if visible else None,
                    bool(full and state.speedometer_visible),
                )
                self._update_weather(
                    state.weather if visible else None,
                    bool(full and state.weather_visible),
                    bool(full and state.speedometer_visible),
                )
            self.setNeedsDisplay_(True)
            self._raise_clock_overlay()

        def updateCaptionOverlay(self):
            if self.caption_directive is None or self.caption_font_state is None or self.media_image is None:
                self.caption_view.setImage_(None)
                self.caption_view.setAlphaValue_(0.0)
                return
            bounds = self.bounds()
            _outer_rect, media_rect = self.mediaRectsForImage_(self.media_image)
            self.caption_view.setFrame_(bounds)
            self.caption_view.setImage_(caption_overlay_image(
                float(bounds.size.width),
                float(bounds.size.height),
                self.caption_directive,
                self.caption_font_state,
                media_rect,
                self.overlay_font_color,
                self.overlay_shadow_color,
            ))
            self.caption_view.setAlphaValue_(1.0)
            self._raise_clock_overlay()

        def _update_speedometer(self, speed, maximum, enabled):
            if not enabled or speed is None:
                self.speedometer_view.setHidden_(True)
                return
            image_rect = self.headerReferenceRect()
            frame = self.responsiveHeaderLayout()["speedometer"]
            self.speedometer_view.setFrame_(NSMakeRect(*frame))
            self.speedometer_view.setSpeed_maximum_(speed, maximum)
            self.speedometer_view.setHidden_(False)

        def _update_weather(self, weather, enabled, speedometer_visible):
            if not enabled or not isinstance(weather, dict):
                self.weather_view.setHidden_(True)
                return
            image_rect = self.headerReferenceRect()
            layout = self.responsiveHeaderLayout()
            frame = layout["weather"]
            self.weather_view.setFrame_(NSMakeRect(*frame))
            self.weather_view.setWeather_primary_secondary_icon_(
                weather,
                self.weather_primary,
                self.weather_secondary if layout["secondary_weather"] else "none",
                self.weather_condition_icon,
            )
            self.weather_view.setHidden_(False)

        def _retire_content(self):
            """Drop heavyweight content while a closed Cocoa window stays retained."""
            self._update_clock_overlay(None, None, False)
            self._update_speedometer(None, None, False)
            self._update_weather(None, False, False)
            self.elevation_profile_view.clear()
            self.map_image = None
            self.map_metadata = None
            self.route_points = []
            self.arrow_latlon = None
            self.media_image = None
            self.media_draw_frame = True
            self.media_marker_latlon = None
            self.media_marker_fixed_arrow = False
            self.place_text = None
            self.metrics_lines = ()
            self.relation_title = None
            self.header_lines = ()
            self.header_state_generation = 0
            self.media_clear_rects = None
            self.media_placement_cache_key = None
            self._reset_media_layout_animation()
            self.pilgrim_frames = []
            self.setHidden_(True)

        def imageRectAndScale(self):
            bounds = self.bounds()
            if self.map_image is None:
                return bounds, (1.0, 1.0)
            image_w, image_h = image_size_tuple(self.map_image)
            image_tuple, scale = map_image_rect_and_scale(
                (0.0, 0.0, float(bounds.size.width), float(bounds.size.height)),
                (image_w, image_h),
                self.map_metadata,
                self.header_background_style,
                True,
            )
            return NSMakeRect(*image_tuple), scale

        def headerReferenceRect(self):
            """Align overlays to the image top unless a separate band is used."""
            return self.bounds()

        def responsiveHeaderLayout(self):
            rect = self.headerReferenceRect()
            return responsive_header_layout(
                (float(rect.origin.x), float(rect.origin.y), float(rect.size.width), float(rect.size.height)),
                None, metrics_lines=getattr(self, "header_layout_metrics", tuple(self.metrics_lines)), base_font_size=self.overlay_font_size,
                font_family=self.overlay_font_family, font_style=self.overlay_font_style,
                **getattr(self, "header_components", {}))

        @staticmethod
        def _scale_components(scale):
            if isinstance(scale, (tuple, list)) and len(scale) == 2:
                return float(scale[0]), float(scale[1])
            value = float(scale)
            return value, value

        def imagePixelForLat_lon_(self, lat, lon):
            if self.map_metadata is None:
                return None
            try:
                x, y = coordinate_to_pixel(lat, lon, self.map_metadata)
                return scale_metadata_pixel_to_image(x, y, self.map_metadata, self.map_image)
            except Exception:
                return None

        def viewPointForLat_lon_imageRect_scale_(self, lat, lon, image_rect, scale):
            pixel = self.imagePixelForLat_lon_(lat, lon)
            if pixel is None:
                return None
            _image_w, image_h = image_size_tuple(self.map_image)
            scale_x, scale_y = self._scale_components(scale)
            return (
                image_rect.origin.x + pixel[0] * scale_x,
                image_rect.origin.y + (image_h - pixel[1]) * scale_y,
            )

        def fixedStageTangent(self):
            """Keep all marker styles stable along the active track's start/end line."""
            points = marker_reference_points(self.map_metadata, self.route_points)
            if len(points) < 2:
                return None
            endpoints = [
                self.imagePixelForLat_lon_(points[0]["lat"], points[0]["lon"]),
                self.imagePixelForLat_lon_(points[-1]["lat"], points[-1]["lon"]),
            ]
            if any(point is None for point in endpoints):
                return None
            return endpoint_tangent(endpoints)

        def drawMarkerForLat_lon_imageRect_scale_(self, lat, lon, image_rect, scale):
            pixel = self.imagePixelForLat_lon_(lat, lon)
            if pixel is None:
                return None
            _image_w, image_h = image_size_tuple(self.map_image)
            scale_x, scale_y = self._scale_components(scale)
            view_point = (
                image_rect.origin.x + pixel[0] * scale_x,
                image_rect.origin.y + (image_h - pixel[1]) * scale_y,
            )
            view_height = float(self.bounds().size.height)
            view_pixel_y = view_height - view_point[1]
            tangent = self.stage_tangent
            display_tangent = None
            if tangent is not None:
                tangent_x = float(tangent[0]) * scale_x
                tangent_y = float(tangent[1]) * scale_y
                tangent_length = math.hypot(tangent_x, tangent_y)
                if tangent_length > 0.0:
                    display_tangent = (
                        tangent_x / tangent_length,
                        tangent_y / tangent_length,
                    )
            use_pilgrim = self.marker_style == "pilgrim" and len(self.pilgrim_frames) == 9
            if use_pilgrim:
                frame_index = self.pilgrim_walk_state.update(
                    view_point,
                    time.monotonic(),
                    pilgrim_motion_threshold(self.bounds().size.width, self.bounds().size.height),
                )
                if self.arrow_factor > 0:
                    rotation, mirrored = pilgrim_orientation_for_tangent(display_tangent)
                    draw_pilgrim_at_marker(
                        view_point[0],
                        view_pixel_y,
                        view_height,
                        self.pilgrim_frames[frame_index],
                        self.marker_radius,
                        self.arrow_factor,
                        rotation,
                        mirrored,
                    )
                draw_marker_at(view_point[0], view_pixel_y, view_height, self.marker_color, self.marker_radius)
            else:
                if self.marker_style == "rest":
                    if self.arrow_factor > 0:
                        size = max(24, self.marker_radius * 5) * self.arrow_factor
                        center = offset_track_symbol_center(view_point, size, self.marker_radius, display_tangent)
                        draw_cocoa_symbol(self.marker_style, center, size, ns_color(self.marker_color))
                elif self.marker_style in DIRECTIONAL_VECTOR_MARKERS and self.arrow_factor > 0:
                    draw_transport_marker_at(
                        view_point[0],
                        view_pixel_y,
                        view_height,
                        self.marker_style,
                        display_tangent,
                        self.marker_color,
                        self.marker_radius,
                        self.arrow_factor,
                    )
                elif display_tangent is not None and self.arrow_factor > 0:
                    draw_open_arrow_at_marker(
                        view_point[0], view_pixel_y, view_height, display_tangent, self.marker_color, self.marker_radius, self.arrow_factor
                    )
                draw_marker_at(view_point[0], view_pixel_y, view_height, self.marker_color, self.marker_radius)
            return view_point

        def mediaPlacementGeometry(self):
            """Return cached corner envelopes within the actual map plotting area."""
            bounds = self.bounds()
            image_rect, scale = self.imageRectAndScale()
            image_tuple = (
                float(image_rect.origin.x),
                float(image_rect.origin.y),
                float(image_rect.size.width),
                float(image_rect.size.height),
            )
            plot_rect = map_plot_rect(image_tuple, self.map_metadata)
            cache_metadata = self.map_metadata.get("media_clear_boxes") if isinstance(self.map_metadata, dict) else None
            try:
                margin_fraction = float(cache_metadata.get("margin_fraction", 0.05))
            except (AttributeError, TypeError, ValueError):
                margin_fraction = 0.05
            margin_fraction = max(0.0, min(0.49, margin_fraction))
            placement_rect = inset_rect(plot_rect, margin_fraction)
            cache_key = (
                round(bounds.size.width, 3),
                round(bounds.size.height, 3),
                tuple(round(value, 3) for value in placement_rect),
                round(float(self.media_min_fraction), 6),
            )
            if self.media_placement_cache_key != cache_key or self.media_clear_rects is None:
                image_size = image_size_tuple(self.map_image) if self.map_image is not None else None
                self.media_clear_rects = cached_clear_box_options(self.map_metadata, image_tuple, image_size)
                if self.media_clear_rects is None:
                    obstacles = placement_obstacle_points(self.map_metadata, self.route_points)
                    projected_route = [
                        self.viewPointForLat_lon_imageRect_scale_(point.latitude, point.longitude, image_rect, scale)
                        for point in obstacles
                    ]
                    projected_route = [point for point in projected_route if point is not None]
                    self.media_clear_rects = clear_corner_rect_options(
                        placement_rect,
                        projected_route,
                        connect_points=(
                            scene_from_metadata(
                                self.map_metadata,
                                show_header=False,
                            ).stage_kind
                            != "media_stage"
                        ),
                    )
                self.media_placement_cache_key = cache_key
            return self.media_clear_rects

        def mediaRectsForImage_(self, image):
            """Return outer frame and media content rectangles for the cached corner."""
            clear_rects = self.mediaPlacementGeometry()
            if image is None:
                rect_tuple = clear_rects["top_right"][0]
                rect = NSMakeRect(*rect_tuple)
                return rect, rect
            media_width, media_height = image_size_tuple(image)
            if not self.media_draw_frame:
                corner, content = best_unframed_media_layout(
                    clear_rects,
                    (media_width, media_height),
                )
                self.current_media_corner = corner
                content_rect = NSMakeRect(*content)
                return content_rect, content_rect
            corner, outer, content = best_media_corner_layout(
                clear_rects,
                (float(self.bounds().size.width), float(self.bounds().size.height)),
                float(self.media_min_fraction),
                (media_width, media_height),
            )
            image_rect, scale = self.imageRectAndScale()
            image_tuple = (
                float(image_rect.origin.x), float(image_rect.origin.y),
                float(image_rect.size.width), float(image_rect.size.height),
            )
            plot_rect = map_plot_rect(image_tuple, self.map_metadata)
            cache_metadata = self.map_metadata.get("media_clear_boxes") if isinstance(self.map_metadata, dict) else None
            try:
                margin = float(cache_metadata.get("margin_fraction", 0.05))
            except (AttributeError, TypeError, ValueError):
                margin = 0.05
            placement_rect = inset_rect(plot_rect, max(0.0, min(0.49, margin)))
            use_large = should_use_large_media_overlay(
                content,
                placement_rect,
                (media_width, media_height),
                adaptive_enabled=self.adaptive_media_overlap,
                override=self.media_layout_override,
            )
            if use_large:
                previous_corner = self.current_media_corner
                previous_mode = self.effective_media_layout_mode
                walker_point = None
                if self.arrow_latlon is not None:
                    walker_point = self.viewPointForLat_lon_imageRect_scale_(
                        self.arrow_latlon[0], self.arrow_latlon[1], image_rect, scale
                    )
                options = large_overlay_layout_options(
                    placement_rect,
                    (media_width, media_height),
                    walker_point,
                )
                current_corner = (
                    self.current_media_corner
                    if self.effective_media_layout_mode == "large_overlay"
                    else None
                )
                candidate_corner, candidate_outer, candidate_content, _fraction = choose_large_overlay_layout(
                    options,
                    current_corner=current_corner,
                )
                if (
                    current_corner in options
                    and candidate_corner != current_corner
                    and time.monotonic() - self.media_corner_last_changed < 1.0
                ):
                    candidate_corner = current_corner
                    candidate_outer, candidate_content, _fraction, _distance = options[current_corner][:4]
                geometry_key = (
                    tuple(round(value, 2) for value in placement_rect),
                    round(media_width, 2),
                    round(media_height, 2),
                )
                if (
                    candidate_corner == previous_corner
                    and previous_mode == "large_overlay"
                    and geometry_key == self.media_layout_geometry_key
                    and self.media_target_outer_rect is not None
                    and self.media_target_content_rect is not None
                ):
                    candidate_outer = self.media_target_outer_rect
                    candidate_content = self.media_target_content_rect
                if candidate_corner != self.current_media_corner:
                    self.media_corner_last_changed = time.monotonic()
                corner, outer, content = candidate_corner, candidate_outer, candidate_content
                self.effective_media_layout_mode = "large_overlay"
                self.media_layout_geometry_key = geometry_key
            else:
                self.effective_media_layout_mode = "track_clear"
                self.media_layout_geometry_key = None
            self.current_media_corner = corner
            outer, content = self._display_media_rects(outer, content)
            outer_rect = NSMakeRect(*outer)
            content_rect = NSMakeRect(*content)
            return outer_rect, content_rect

        def mediaRectForArrowPoint_(self, _arrow_point):
            """Compatibility wrapper returning the actual media content rectangle."""
            _outer_rect, content_rect = self.mediaRectsForImage_(self.media_image)
            return content_rect

        def drawTextOverlays(self):
            """Draw stage metrics in the header and one place line at the bottom."""
            image_rect, _scale = self.imageRectAndScale()
            image_width = float(image_rect.size.width)
            image_height = float(image_rect.size.height)
            if image_width <= 0.0 or image_height <= 0.0:
                return

            if self.unified_header_enabled:
                header_rect = self.headerReferenceRect()
                draw_runtime_header(
                    (
                        float(header_rect.origin.x),
                        float(header_rect.origin.y),
                        float(header_rect.size.width),
                        float(header_rect.size.height),
                    ),
                    self.map_metadata,
                    tuple(self.header_lines),
                    tuple(self.metrics_lines),
                    font_color=self.overlay_font_color,
                    font_factor=self.map_header_font_factor,
                    base_font_size=self.overlay_font_size,
                    background_style=self.header_background_style,
                    background_color=self.overlay_background_color,
                    shadow_color=self.overlay_shadow_color,
                    font_family=self.overlay_font_family,
                    font_style=self.overlay_font_style,
                    layout=self.responsiveHeaderLayout(),
                    place_variants=getattr(self, "header_place_variants", ()),
                    central_styles=getattr(self, "central_header_styles", ("bold", "italic", "regular")),
                )

            if self.relation_title and not self.unified_header_enabled:
                title_x, title_y, title_width, title_height = relation_title_band(
                    (
                        float(image_rect.origin.x),
                        float(image_rect.origin.y),
                        image_width,
                        image_height,
                    ),
                    self.map_metadata,
                )
                title_font_size = max(
                    6.0,
                    min(float(self.overlay_font_size) * 1.05, title_height * 0.62),
                )
                title_font = caption_font(CaptionFontState(title_font_size, self.overlay_font_style, self.overlay_font_family))
                title_size = NSString.stringWithString_(self.relation_title).sizeWithAttributes_(
                    {NSFontAttributeName: title_font}
                )
                draw_shadowed_text(
                    self.relation_title,
                    title_x + title_width / 2.0,
                    title_y + max(0.0, (title_height - title_size.height) / 2.0),
                    title_font,
                    self.overlay_font_color,
                    "center",
                )

            if self.metrics_lines and not self.unified_header_enabled:
                axes = self.map_metadata.get("axes_box_fraction") if isinstance(self.map_metadata, dict) else None
                if isinstance(axes, dict):
                    try:
                        axes_top = float(axes["bottom"]) + float(axes["height"])
                    except (KeyError, TypeError, ValueError):
                        axes_top = 0.88
                else:
                    axes_top = 0.88
                axes_top = max(0.0, min(0.96, axes_top))
                header_bottom = float(image_rect.origin.y) + image_height * axes_top
                header_top = float(image_rect.origin.y + image_rect.size.height)
                header_height = max(1.0, header_top - header_bottom)
                padding = max(2.0, header_height * 0.04)
                font_size = max(8.0, min(float(self.overlay_font_size) * 0.62, (header_height - 2.0 * padding) / 3.35))
                font = caption_font(CaptionFontState(font_size, self.overlay_font_style, self.overlay_font_family))
                line_height = max(font_size + 1.0, (header_height - 2.0 * padding) / 3.0)
                right_x = float(image_rect.origin.x + image_rect.size.width) - max(5.0, image_width * 0.012)
                parsed_lines = [
                    tuple(part.strip() for part in str(line).partition(":")[::2])
                    for line in self.metrics_lines[:3]
                ]
                reserve_values = [
                    f"{max(0.0, float(self.metrics_total_distance_km)):.0f} km",
                    f"{max(0.0, track_length_from_metadata(self.map_metadata)):.1f} km".replace(".", ","),
                    "8000 m",
                    *[value for _label, value in parsed_lines],
                ]
                value_width = max(
                    NSString.stringWithString_(value).sizeWithAttributes_(
                        {NSFontAttributeName: font}
                    ).width
                    for value in reserve_values
                )
                gap = max(5.0, font_size * 0.45)
                colon_x = right_x - value_width - gap
                for index, line in enumerate(self.metrics_lines[:3]):
                    label, _separator, value = str(line).partition(":")
                    baseline_y = header_top - padding - (index + 1) * line_height
                    draw_shadowed_text(
                        f"{label.strip()}:",
                        colon_x,
                        baseline_y,
                        font,
                        self.overlay_font_color,
                        "right",
                    )
                    draw_shadowed_text(
                        value.strip(),
                        right_x,
                        baseline_y,
                        font,
                        self.overlay_font_color,
                        "right",
                    )

            if self.place_text:
                image_tuple = (
                    float(image_rect.origin.x),
                    float(image_rect.origin.y),
                    image_width,
                    image_height,
                )
                plot_rect = map_plot_rect(image_tuple, self.map_metadata)
                header_bottom = plot_rect[1] + plot_rect[3]
                header_height = float(image_rect.origin.y + image_rect.size.height) - header_bottom
                has_header = (
                    isinstance(self.map_metadata, dict)
                    and isinstance(self.map_metadata.get("axes_box_fraction"), dict)
                    and header_height >= 24.0
                )
                if has_header:
                    row_count = max(1, int(self.header_row_count))
                    row_height = header_height / row_count
                    text_band_y = header_bottom
                    max_width = image_width * 0.56
                    requested_font_size = max(
                        9.0,
                        14.0 * float(self.map_header_font_factor),
                    )
                    base_font_size = max(
                        8.0,
                        min(
                            requested_font_size,
                            header_height / (row_count + 0.35),
                        ),
                    )
                    font_size = max(
                        8.0,
                        min(base_font_size * 0.82, row_height * 0.82),
                    )
                else:
                    row_height = max(1.0, image_height * 0.05)
                    text_band_y = float(image_rect.origin.y)
                    max_width = image_width * 0.94
                    font_size = max(
                        8.0,
                        min(float(self.overlay_font_size), row_height * 0.60),
                    )
                font = NSFont.boldSystemFontOfSize_(font_size)
                text = str(self.place_text).replace("\n", " - ").strip()
                while font_size > 8.0:
                    text_size = NSString.stringWithString_(text).sizeWithAttributes_({NSFontAttributeName: font})
                    if text_size.width <= max_width and text_size.height <= row_height * 0.82:
                        break
                    font_size -= 1.0
                    font = caption_font(CaptionFontState(font_size, self.overlay_font_style, self.overlay_font_family))
                text_size = NSString.stringWithString_(text).sizeWithAttributes_({NSFontAttributeName: font})
                baseline_y = text_band_y + max(1.0, (row_height - text_size.height) / 2.0)
                draw_shadowed_text(
                    text,
                    float(image_rect.origin.x + image_rect.size.width / 2.0),
                    baseline_y,
                    font,
                    self.overlay_font_color,
                    "center",
                    None if self.header_background_style == "off" else (0.0, 0.0, 0.0, 0.0),
                )

        def drawRect_(self, _dirty_rect):
            bounds = self.bounds()
            ns_color(COLOR_NAMES["black"]).setFill()
            NSBezierPath.fillRect_(bounds)
            if self.map_image is None:
                return
            image_rect, scale = self.imageRectAndScale()
            image_w, image_h = image_size_tuple(self.map_image)
            self.map_image.drawInRect_fromRect_operation_fraction_(image_rect, NSMakeRect(0, 0, image_w, image_h), NSCompositingOperationSourceOver, 1.0)
            if self.highlight_route and self.route_visible:
                scale_components = self._scale_components(scale)
                route_key = (
                    id(self.route_points),
                    id(self.map_metadata),
                    round(float(image_rect.origin.x), 2),
                    round(float(image_rect.origin.y), 2),
                    round(float(image_rect.size.width), 2),
                    round(float(image_rect.size.height), 2),
                    tuple(round(float(value), 6) for value in scale_components),
                )
                if route_key != self.projected_highlight_key:
                    grouped, styles = [], []
                    current_segment = []
                    current_index = None
                    current_member = None
                    for item in self.route_points:
                        segment_index = item.get("segment_index", 0)
                        if current_segment and segment_index != current_index:
                            grouped.append(current_segment)
                            styles.append(current_member)
                            current_segment = []
                        current_index = segment_index
                        current_member = item.get("member_id")
                        point = self.viewPointForLat_lon_imageRect_scale_(
                            item["lat"], item["lon"], image_rect, scale
                        )
                        if point is not None:
                            current_segment.append((float(point[0]), float(point[1])))
                    if current_segment:
                        grouped.append(current_segment)
                        styles.append(current_member)
                    self.projected_highlight_segments = adaptive_overview_segments(grouped)
                    self.projected_highlight_members = tuple(styles)
                    self.projected_highlight_key = route_key
                is_overview = scene_from_metadata(
                    self.map_metadata, show_header=False
                ).stage_kind == "overview"
                route_color = COLOR_NAMES["red"] if is_overview else self.route_color
                line_width = max(float(self.route_width), bounds.size.width * 0.002)
                overlay_metadata = self.map_metadata or {}
                for index, route in enumerate(self.projected_highlight_segments):
                    if len(route) < 2:
                        continue
                    path = NSBezierPath.bezierPath()
                    configure_round_stroke(path)
                    members = getattr(self, "projected_highlight_members", ())
                    identity = members[index] if index < len(members) else None
                    presentation = overlay_metadata.get("stage_member_data", {}).get(identity, overlay_metadata)
                    stroke = route_color
                    if not track_contributes(presentation):
                        path.setLineDash_count_phase_([5., 4.], 2, 0.)
                        if presentation.get("hidden"):
                            stroke = (.67, .67, .67, 1.)
                    path.moveToPoint_(route[0])
                    for point in route[1:]:
                        path.lineToPoint_(point)
                    ns_color(COLOR_NAMES["black"]).setStroke()
                    path.setLineWidth_(line_width + max(2.0, line_width * 0.55))
                    path.stroke()
                    ns_color(stroke).setStroke()
                    path.setLineWidth_(line_width)
                    path.stroke()
                if is_overview and (
                    direction := overview_route_direction(self.projected_highlight_segments)
                ) is not None:
                    direction_point, tangent = direction
                    cue_length = max(16.0, min(36.0, bounds.size.width * 0.018))
                    draw_arrow_line(
                        direction_point[0] - tangent[0] * cue_length / 2.0,
                        bounds.size.height - direction_point[1] + tangent[1] * cue_length / 2.0,
                        direction_point[0] + tangent[0] * cue_length / 2.0,
                        bounds.size.height - direction_point[1] - tangent[1] * cue_length / 2.0,
                        bounds.size.height,
                        COLOR_NAMES["red"],
                        max(1.5, line_width * 0.55),
                    )
            if self.media_marker_latlon is not None:
                marker_pixel = (self.imagePixelForLat_lon_(self.media_marker_latlon[0], self.media_marker_latlon[1])
                                if map_coordinate_is_visible(self.map_metadata, *self.media_marker_latlon) else None)
                if (
                    marker_pixel is not None
                    and 0.0 <= float(marker_pixel[0]) <= float(image_w)
                    and 0.0 <= float(marker_pixel[1]) <= float(image_h)
                ):
                    scale_x, scale_y = self._scale_components(scale)
                    view_x = image_rect.origin.x + marker_pixel[0] * scale_x
                    view_y = image_rect.origin.y + (image_h - marker_pixel[1]) * scale_y
                    view_height = float(bounds.size.height)
                    view_pixel_y = view_height - view_y
                    if self.media_marker_fixed_arrow and self.arrow_factor > 0:
                        draw_open_arrow_at_marker(
                            view_x,
                            view_pixel_y,
                            view_height,
                            (math.sqrt(0.5), -math.sqrt(0.5)),
                            COLOR_NAMES["red"],
                            self.marker_radius,
                            self.arrow_factor,
                        )
                    draw_marker_at(
                        view_x,
                        view_pixel_y,
                        view_height,
                        COLOR_NAMES["red"],
                        self.marker_radius,
                        COLOR_NAMES["white"],
                    )
            # Draw the moving marker last, so it remains visible when it passes
            # directly over the fixed media-location marker.
            if self.arrow_latlon is not None:
                self.drawMarkerForLat_lon_imageRect_scale_(self.arrow_latlon[0], self.arrow_latlon[1], image_rect, scale)
            if self.media_image is not None:
                frame_rect, media_rect = self.mediaRectsForImage_(self.media_image)
                media_w, media_h = image_size_tuple(self.media_image)
                if self.media_draw_frame:
                    ns_color(COLOR_NAMES["white"]).setFill()
                    NSBezierPath.fillRect_(frame_rect)
                else:
                    NSGraphicsContext.saveGraphicsState()
                    shadow = NSShadow.alloc().init()
                    shadow.setShadowOffset_(NSMakeSize(8.0, -8.0))
                    shadow.setShadowBlurRadius_(14.0)
                    shadow.setShadowColor_(
                        NSColor.colorWithSRGBRed_green_blue_alpha_(
                            0.0,
                            0.0,
                            0.0,
                            0.58,
                        )
                    )
                    shadow.set()
                try:
                    self.media_image.drawInRect_fromRect_operation_fraction_(
                        media_rect,
                        NSMakeRect(0, 0, media_w, media_h),
                        NSCompositingOperationSourceOver,
                        1.0,
                    )
                finally:
                    if not self.media_draw_frame:
                        NSGraphicsContext.restoreGraphicsState()
                if self.media_video_view is not None:
                    self.media_video_view.setFrame_(media_rect)
            self.drawTextOverlays()
            attribution = (
                self.map_metadata.get("map_attribution")
                if isinstance(self.map_metadata, dict)
                else None
            )
            if attribution:
                draw_shadowed_text(
                    str(attribution),
                    float(image_rect.origin.x + 6.0),
                    float(image_rect.origin.y + 4.0),
                    NSFont.systemFontOfSize_(max(9.0, min(14.0, bounds.size.height * 0.014))),
                    COLOR_NAMES["white"],
                    "left",
                    (0.0, 0.0, 0.0, 0.75),
                )


def format_place_for_slideshow(raw_place: str) -> str:
    """Show detailed POI/place names on a second overlay line."""
    place = str(raw_place or "").strip()
    if "," not in place:
        return place
    primary, secondary = place.split(",", 1)
    primary = primary.strip()
    secondary = secondary.strip()
    if primary and secondary:
        return f"{primary}\n{secondary}"
    return primary or secondary


def format_place_for_time_lapse(raw_place: object) -> Optional[str]:
    """Return one compact place-name row for the bottom of a track map."""
    if not isinstance(raw_place, str):
        return None
    cleaned = raw_place.strip()
    if not cleaned or cleaned.lower() in {"-", "kein ort", "unknown", "place failed"}:
        return None
    return " - ".join(line.strip() for line in format_place_for_slideshow(cleaned).splitlines() if line.strip())


def safe_float(value: object) -> Optional[float]:
    """Convert one value to float when possible."""
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def map_coordinate_is_visible(metadata, latitude, longitude):
    """Geographic visibility excludes unused image/header margins as well."""
    if not isinstance(metadata, dict) or not isinstance(metadata.get("extent_mercator"), dict):
        return False
    try:
        x, y = lonlat_to_web_mercator(float(longitude), float(latitude))
        bounds = metadata["extent_mercator"]
        return bounds["min_x"] <= x <= bounds["max_x"] and bounds["min_y"] <= y <= bounds["max_y"]
    except (KeyError, TypeError, ValueError):
        return False


def relation_title_band(
    image_rect: RectTuple,
    metadata: Optional[dict],
) -> RectTuple:
    """Return the top map-margin strip reserved above framed media."""
    plot_x, plot_y, plot_width, plot_height = map_plot_rect(image_rect, metadata)
    cache = metadata.get("media_clear_boxes") if isinstance(metadata, dict) else None
    try:
        margin_fraction = float(cache.get("margin_fraction", 0.05))
    except (AttributeError, TypeError, ValueError):
        margin_fraction = 0.05
    margin_fraction = max(0.01, min(0.20, margin_fraction))
    band_height = max(1.0, plot_height * margin_fraction)
    return plot_x, plot_y + plot_height - band_height, plot_width, band_height


def parse_geometry(geometry: Optional[str], default_width: int, default_height: int) -> tuple[int, int, int, int]:
    """Parse Cocoa-style geometry hints."""
    width = default_width
    height = default_height
    x_pos = 100
    y_pos = 100
    if not geometry:
        return width, height, x_pos, y_pos

    size_text, _, position_text = geometry.partition("+")
    if "x" in size_text:
        width_text, _, height_text = size_text.partition("x")
        if width_text:
            width = int(width_text)
        if height_text:
            height = int(height_text)
    if position_text:
        parts = position_text.split("+")
        if len(parts) >= 1 and parts[0]:
            x_pos = int(parts[0])
        if len(parts) >= 2 and parts[1]:
            y_pos = int(parts[1])
    return width, height, x_pos, y_pos


def load_nsimage(path: Path):
    """Load one image file as NSImage."""
    image = NSImage.alloc().initWithContentsOfFile_(str(path))
    if image is None:
        raise ValueError(f"unable to load image: {path}")
    return image


def nsimage_from_bytes(payload: bytes):
    """Create an NSImage from bytes already read away from the AppKit thread."""
    if not payload:
        raise ValueError("empty image data")
    data = NSData.alloc().initWithBytes_length_(payload, len(payload))
    image = NSImage.alloc().initWithData_(data)
    if image is None:
        raise ValueError("unsupported or invalid image data")
    return image


def is_video_path(path: Path) -> bool:
    """Return whether a path looks like a supported video file."""
    return path.suffix.lower() in VIDEO_EXTENSIONS


def make_av_asset(path: Path):
    """Create an AVURLAsset for one local video path."""
    if not AVKIT_VIDEO_AVAILABLE or AVURLAsset is None:
        raise RuntimeError("AVKit/AVFoundation video bindings are not available")
    url = NSURL.fileURLWithPath_(str(path))
    if hasattr(AVURLAsset, "URLAssetWithURL_options_"):
        return AVURLAsset.URLAssetWithURL_options_(url, None)
    return AVURLAsset.alloc().initWithURL_options_(url, None)


def video_duration_seconds(path: Path) -> float:
    """Return the playable duration of one video file in seconds."""
    asset = make_av_asset(path)
    duration = asset.duration()
    if CMTimeGetSeconds is not None:
        seconds = float(CMTimeGetSeconds(duration))
        if math.isfinite(seconds) and seconds > 0:
            return seconds
    value = getattr(duration, "value", None)
    timescale = getattr(duration, "timescale", None)
    if value is not None and timescale:
        seconds = float(value) / float(timescale)
        if math.isfinite(seconds) and seconds > 0:
            return seconds
    raise ValueError(f"unable to determine video duration: {path}")


def load_video_first_frame(path: Path):
    """Load the first frame of a video as an NSImage for slide transitions."""
    asset = make_av_asset(path)
    if AVAssetImageGenerator is None or CMTimeMake is None:
        raise RuntimeError("AVFoundation image-generator bindings are not available")
    if hasattr(AVAssetImageGenerator, "assetImageGeneratorWithAsset_"):
        generator = AVAssetImageGenerator.assetImageGeneratorWithAsset_(asset)
    else:
        generator = AVAssetImageGenerator.alloc().initWithAsset_(asset)
    if hasattr(generator, "setAppliesPreferredTrackTransform_"):
        generator.setAppliesPreferredTrackTransform_(True)
    result = generator.copyCGImageAtTime_actualTime_error_(CMTimeMake(0, 1), None, None)
    if isinstance(result, tuple):
        cg_image = result[0]
        error = result[-1] if len(result) >= 3 else None
    else:
        cg_image = result
        error = None
    if cg_image is None:
        raise ValueError(f"unable to extract first video frame from {path}: {error}")
    rep = NSBitmapImageRep.alloc().initWithCGImage_(cg_image)
    image = NSImage.alloc().initWithSize_(rep.size())
    if image is None:
        raise ValueError(f"unable to create first-frame image for video: {path}")
    image.addRepresentation_(rep)
    return image


def load_media_preview(path: Path):
    """Load either an image or the first frame of a video as an NSImage."""
    if is_video_path(path):
        return load_video_first_frame(path)
    return load_nsimage(path)


def image_size_tuple(image) -> tuple[float, float]:
    """Return NSImage size as a Python tuple."""
    size = image.size()
    return float(size.width), float(size.height)


def metadata_image_size(metadata: Optional[dict]) -> tuple[Optional[float], Optional[float]]:
    """Return metadata image size as width/height when available."""
    if not isinstance(metadata, dict):
        return None, None
    image_size = metadata.get("image_size_px")
    if not isinstance(image_size, dict):
        return None, None
    return safe_float(image_size.get("width")), safe_float(image_size.get("height"))


def scale_metadata_pixel_to_image(pixel_x: float, pixel_y: float, metadata: Optional[dict], image) -> tuple[float, float]:
    """Scale metadata pixel coordinates into the actual NSImage drawing size."""
    actual_width, actual_height = image_size_tuple(image)
    meta_width, meta_height = metadata_image_size(metadata)
    if meta_width is None or meta_height is None or meta_width == 0 or meta_height == 0:
        return pixel_x, pixel_y
    return pixel_x * (actual_width / meta_width), pixel_y * (actual_height / meta_height)


def copy_image(image):
    """Return a copied NSImage."""
    copied = image.copy()
    copied.setSize_(image.size())
    return copied


def draw_dot_on_image(image, pixel_x: float, pixel_y: float, color: tuple[float, float, float, float], radius: int):
    """Draw a styled marker dot into a copy of an NSImage."""
    result = copy_image(image)
    _, height = image_size_tuple(result)
    result.lockFocus()
    draw_marker_at(pixel_x, pixel_y, height, color, radius)
    result.unlockFocus()
    return result


def draw_track_photo_marker(
    image,
    pixel_x: float,
    pixel_y: float,
    metadata: Optional[dict],
    color: tuple[float, float, float, float],
    radius: int,
    arrow_factor: float,
    config: Optional[Config] = None,
):
    """Draw the photo marker dot plus an optional track-normal arrow."""
    result = copy_image(image)
    _, height = image_size_tuple(result)
    result.lockFocus()
    if arrow_factor > 0 and metadata is not None:
        tangent = nearest_track_tangent(pixel_x, pixel_y, metadata, result)
        if tangent is None:
            debug_print(config, "Skipping track marker arrow because no usable track direction metadata is available")
        else:
            draw_open_arrow_at_marker(pixel_x, pixel_y, height, tangent, color, radius, arrow_factor)
    draw_marker_at(pixel_x, pixel_y, height, color, radius)
    result.unlockFocus()
    return result


def draw_media_location_marker(
    image,
    pixel_x: float,
    pixel_y: float,
    color: tuple[float, float, float, float],
    radius: int,
    arrow_factor: float,
):
    """Draw a media-map marker with a fixed 45-degree arrow pointing at it."""
    result = copy_image(image)
    _, height = image_size_tuple(result)
    result.lockFocus()
    if arrow_factor > 0:
        diagonal_tangent = (math.sqrt(0.5), -math.sqrt(0.5))
        draw_open_arrow_at_marker(
            pixel_x,
            pixel_y,
            height,
            diagonal_tangent,
            color,
            radius,
            arrow_factor,
        )
    draw_marker_at(pixel_x, pixel_y, height, color, radius)
    result.unlockFocus()
    return result


def metadata_track_points(metadata: Optional[dict]) -> list[tuple[float, float]]:
    """Extract ordered lat/lon track points from supported metadata keys."""
    if not isinstance(metadata, dict):
        return []
    for key in ("track_points", "points", "route_points", "path_points", "coordinates"):
        points = metadata.get(key)
        extracted = extract_latlon_sequence(points)
        if len(extracted) >= 2:
            return extracted
    return []


def extract_latlon_sequence(value: object) -> list[tuple[float, float]]:
    """Return a lat/lon sequence from a JSON-friendly point list."""
    if not isinstance(value, list):
        return []
    points = []
    for point in value:
        lat, lon = extract_coordinate_point(point)
        if lat is None or lon is None:
            continue
        points.append((lat, lon))
    return points


def nearest_track_tangent(pixel_x: float, pixel_y: float, metadata: dict, image) -> Optional[tuple[float, float]]:
    """Return the local track tangent near a marker in image-pixel coordinates."""
    latlon_points = metadata_track_points(metadata)
    if len(latlon_points) < 2:
        return endpoint_track_tangent(metadata, image)
    pixel_points = []
    for lat, lon in latlon_points:
        try:
            track_x, track_y = coordinate_to_pixel(lat, lon, metadata)
        except Exception:
            return None
        pixel_points.append(scale_metadata_pixel_to_image(track_x, track_y, metadata, image))
    closest_index = min(
        range(len(pixel_points)),
        key=lambda index: (pixel_points[index][0] - pixel_x) ** 2 + (pixel_points[index][1] - pixel_y) ** 2,
    )
    if closest_index == 0:
        start, end = pixel_points[0], pixel_points[1]
    elif closest_index == len(pixel_points) - 1:
        start, end = pixel_points[-2], pixel_points[-1]
    else:
        start, end = pixel_points[closest_index - 1], pixel_points[closest_index + 1]
    tangent_x = end[0] - start[0]
    tangent_y = end[1] - start[1]
    length = math.hypot(tangent_x, tangent_y)
    if length <= 0:
        return None
    return tangent_x / length, tangent_y / length


def endpoint_track_tangent(metadata: dict, image) -> Optional[tuple[float, float]]:
    """Return a track tangent from start/end metadata when full points are absent."""
    start_point = metadata.get("start_point", metadata.get("first_point"))
    end_point = metadata.get("end_point", metadata.get("last_point"))
    start_lat, start_lon = extract_coordinate_point(start_point)
    end_lat, end_lon = extract_coordinate_point(end_point)
    if start_lat is None or start_lon is None or end_lat is None or end_lon is None:
        return None
    try:
        start_x, start_y = coordinate_to_pixel(start_lat, start_lon, metadata)
        end_x, end_y = coordinate_to_pixel(end_lat, end_lon, metadata)
    except Exception:
        return None
    start_x, start_y = scale_metadata_pixel_to_image(start_x, start_y, metadata, image)
    end_x, end_y = scale_metadata_pixel_to_image(end_x, end_y, metadata, image)
    tangent_x = end_x - start_x
    tangent_y = end_y - start_y
    length = math.hypot(tangent_x, tangent_y)
    if length <= 0:
        return None
    return tangent_x / length, tangent_y / length


def marker_reference_points(metadata: Optional[dict], route_points: list[dict]) -> list[dict]:
    """Reuse the active member's cached route for a stable, per-track heading."""
    metadata = metadata or {}
    span = metadata.get("block_member_spans", {}).get(metadata.get("active_member_id"))
    return span[2] if span is not None else route_points


def endpoint_tangent(points: list[tuple[float, float]]) -> Optional[tuple[float, float]]:
    """Return one fixed tangent along the line joining route start and end."""
    if len(points) < 2:
        return None
    tangent_x = points[-1][0] - points[0][0]
    tangent_y = points[-1][1] - points[0][1]
    length = math.hypot(tangent_x, tangent_y)
    if length <= 0:
        return None
    return tangent_x / length, tangent_y / length


def fixed_arrow_normal(tangent: Optional[tuple[float, float]]) -> Optional[tuple[float, float]]:
    """Return the fixed map-space normal used by the stage arrow."""
    if tangent is None:
        return None
    tangent_x, tangent_y = tangent
    normal_x, normal_y = -tangent_y, tangent_x
    if normal_y > 0:
        normal_x, normal_y = -normal_x, -normal_y
    normal_length = math.hypot(normal_x, normal_y)
    if normal_length <= 0:
        return None
    return normal_x / normal_length, normal_y / normal_length


def offset_track_symbol_center(
    marker: tuple[float, float],
    size: float,
    radius: float,
    tangent: Optional[tuple[float, float]],
) -> tuple[float, float]:
    """Keep upright pictograms clear of the dot on the pilgrim's side of the route."""
    normal_x, normal_y = fixed_arrow_normal(tangent) or (0.0, -1.0)
    normal_y = -normal_y  # Map pixels point down; Cocoa view coordinates point up.
    # Project the whole symbol square, including its stroke, onto this normal.
    # This also separates the dot and icon when the stage direction is diagonal.
    half_extent = size * 0.5 * (abs(normal_x) + abs(normal_y))
    clearance = radius * 1.5 + max(1.3, size * .055) * .5
    distance = half_extent + clearance
    return marker[0] + normal_x * distance, marker[1] + normal_y * distance


def pilgrim_orientation_for_tangent(tangent: Optional[tuple[float, float]]) -> tuple[float, bool]:
    """Align a right-facing upright pilgrim with the fixed stage arrow and route."""
    normal = fixed_arrow_normal(tangent)
    if normal is None or tangent is None:
        return 0.0, False

    # Map pixels use a top-left origin, while AppKit drawing uses bottom-left.
    body_x, body_y = normal[0], -normal[1]
    rotation_degrees = math.degrees(math.atan2(-body_x, body_y))
    native_facing_x, native_facing_y = body_y, -body_x
    track_x, track_y = tangent[0], -tangent[1]
    mirrored = native_facing_x * track_x + native_facing_y * track_y < 0.0
    return rotation_degrees, mirrored


def draw_open_arrow_at_marker(
    pixel_x: float,
    pixel_y: float,
    image_height: float,
    tangent: tuple[float, float],
    color: tuple[float, float, float, float],
    radius: int,
    arrow_factor: float,
) -> None:
    """Draw one outlined arrow normal to the local track tangent."""
    normal = fixed_arrow_normal(tangent)
    if normal is None:
        return
    normal_x, normal_y = normal
    arrow_length = image_height * 0.07 * arrow_factor
    head_width = arrow_length / 3.0
    head_length = head_width
    shaft_width = head_width / 2.0
    shaft_length = arrow_length - head_length
    if arrow_length <= 0 or head_width <= 0 or shaft_length <= 0:
        return
    tip_x = pixel_x + normal_x * radius * 2.0
    tip_y = pixel_y + normal_y * radius * 2.0
    head_base_x = tip_x + normal_x * head_length
    head_base_y = tip_y + normal_y * head_length
    shaft_base_x = tip_x + normal_x * arrow_length
    shaft_base_y = tip_y + normal_y * arrow_length
    side_x, side_y = -normal_y, normal_x
    half_head_width = head_width / 2.0
    half_shaft_width = shaft_width / 2.0
    head_left = (head_base_x + side_x * half_head_width, image_height - (head_base_y + side_y * half_head_width))
    head_right = (head_base_x - side_x * half_head_width, image_height - (head_base_y - side_y * half_head_width))
    shaft_left_front = (
        head_base_x + side_x * half_shaft_width,
        image_height - (head_base_y + side_y * half_shaft_width),
    )
    shaft_right_front = (
        head_base_x - side_x * half_shaft_width,
        image_height - (head_base_y - side_y * half_shaft_width),
    )
    shaft_left_back = (
        shaft_base_x + side_x * half_shaft_width,
        image_height - (shaft_base_y + side_y * half_shaft_width),
    )
    shaft_right_back = (
        shaft_base_x - side_x * half_shaft_width,
        image_height - (shaft_base_y - side_y * half_shaft_width),
    )
    tip = (tip_x, image_height - tip_y)
    path = NSBezierPath.bezierPath()
    path.moveToPoint_(tip)
    path.lineToPoint_(head_left)
    path.lineToPoint_(shaft_left_front)
    path.lineToPoint_(shaft_left_back)
    path.lineToPoint_(shaft_right_back)
    path.lineToPoint_(shaft_right_front)
    path.lineToPoint_(head_right)
    path.closePath()
    ns_color(color).setStroke()
    path.setLineWidth_(max(2.0, head_width * 0.12))
    path.stroke()


def draw_pilgrim_at_marker(
    pixel_x: float,
    pixel_y: float,
    image_height: float,
    frame_image,
    radius: int,
    size_factor: float,
    rotation_degrees: float,
    mirrored: bool,
) -> None:
    """Draw one stage-oriented pilgrim with its feet at the GPS marker."""
    if frame_image is None or size_factor <= 0:
        return
    source_x, source_y, source_width, source_height = PILGRIM_VISIBLE_SOURCE_RECT
    visible_height = image_height * 0.07 * size_factor
    visible_width = visible_height * source_width / source_height
    destination = NSMakeRect(-visible_width / 2.0, radius * 1.5, visible_width, visible_height)
    source = NSMakeRect(source_x, source_y, source_width, source_height)
    NSGraphicsContext.saveGraphicsState()
    try:
        transform = NSAffineTransform.transform()
        transform.translateXBy_yBy_(pixel_x, image_height - pixel_y)
        transform.rotateByDegrees_(rotation_degrees)
        if mirrored:
            transform.scaleXBy_yBy_(-1.0, 1.0)
        transform.concat()
        frame_image.drawInRect_fromRect_operation_fraction_(
            destination,
            source,
            NSCompositingOperationSourceOver,
            1.0,
        )
    finally:
        NSGraphicsContext.restoreGraphicsState()


DIRECTIONAL_VECTOR_MARKERS = frozenset({"hiking", "horse", "sightseeing", "bus", "train", "metro", "bike", "car", "plane"})


def transport_marker_orientation(
    style: str,
    tangent: Optional[tuple[float, float]],
) -> tuple[float, bool]:
    """Use the pilgrim convention so vehicles follow the route without inversion."""
    if style not in {"plane", "train", "metro"}:
        return pilgrim_orientation_for_tangent(tangent)
    direction = tangent or (1.0, 0.0)
    return (
        math.degrees(math.atan2(-float(direction[1]), float(direction[0]))) + (90. if style in {"train", "metro"} else 0.),
        False,
    )


def draw_transport_marker_at(
    pixel_x: float,
    pixel_y: float,
    image_height: float,
    style: str,
    tangent: Optional[tuple[float, float]],
    color: tuple[float, float, float, float],
    radius: int,
    size_factor: float,
) -> None:
    """Draw the shared vector artwork aligned with the route."""
    if style not in DIRECTIONAL_VECTOR_MARKERS or size_factor <= 0:
        return
    size = max(float(radius) * 5, float(image_height) * .055 * size_factor)
    rotation, mirrored = transport_marker_orientation(style, tangent)
    center = offset_track_symbol_center((pixel_x, image_height - pixel_y), size, radius, tangent)
    NSGraphicsContext.saveGraphicsState()
    try:
        transform = NSAffineTransform.transform()
        transform.translateXBy_yBy_(*center)
        transform.rotateByDegrees_(rotation)
        if mirrored:
            transform.scaleXBy_yBy_(-1., 1.)
        transform.concat()
        draw_cocoa_symbol(style, (0, 0), size, ns_color(color))
    finally:
        NSGraphicsContext.restoreGraphicsState()


def draw_marker_at(
    pixel_x: float,
    pixel_y: float,
    image_height: float,
    color: tuple[float, float, float, float],
    radius: int,
    outline_color: Optional[tuple[float, float, float, float]] = None,
) -> None:
    """Draw one filled marker with a configurable outline into current focus."""
    outline_width = max(1.0, radius / 5.0)
    oval_rect = NSMakeRect(pixel_x - radius, image_height - pixel_y - radius, radius * 2, radius * 2)
    ns_color(color).setFill()
    fill_path = NSBezierPath.bezierPathWithOvalInRect_(oval_rect)
    fill_path.fill()
    ns_color(outline_color or COLOR_NAMES["black"]).setStroke()
    fill_path.setLineWidth_(outline_width)
    fill_path.stroke()


def draw_arrow_line(
    start_x: float,
    start_y: float,
    end_x: float,
    end_y: float,
    image_height: float,
    color: tuple[float, float, float, float],
    line_width: float,
) -> None:
    """Draw a straight line with arrow head into the current focus."""
    import math

    start_y_flipped = image_height - start_y
    end_y_flipped = image_height - end_y

    ns_color(COLOR_NAMES["black"]).setStroke()
    outline_path = NSBezierPath.bezierPath()
    outline_path.moveToPoint_((start_x, start_y_flipped))
    outline_path.lineToPoint_((end_x, end_y_flipped))
    outline_path.setLineWidth_(line_width + max(1.0, line_width / 2.0))
    outline_path.stroke()

    ns_color(color).setStroke()
    path = NSBezierPath.bezierPath()
    path.moveToPoint_((start_x, start_y_flipped))
    path.lineToPoint_((end_x, end_y_flipped))
    path.setLineWidth_(line_width)
    path.stroke()

    angle = math.atan2(end_y_flipped - start_y_flipped, end_x - start_x)
    arrow_length = max(line_width * 4.0, 10.0)
    arrow_spread = math.pi / 7.0
    left_x = end_x - arrow_length * math.cos(angle - arrow_spread)
    left_y = end_y_flipped - arrow_length * math.sin(angle - arrow_spread)
    right_x = end_x - arrow_length * math.cos(angle + arrow_spread)
    right_y = end_y_flipped - arrow_length * math.sin(angle + arrow_spread)

    ns_color(COLOR_NAMES["black"]).setStroke()
    arrow_outline = NSBezierPath.bezierPath()
    arrow_outline.moveToPoint_((end_x, end_y_flipped))
    arrow_outline.lineToPoint_((left_x, left_y))
    arrow_outline.moveToPoint_((end_x, end_y_flipped))
    arrow_outline.lineToPoint_((right_x, right_y))
    arrow_outline.setLineWidth_(line_width + max(1.0, line_width / 2.0))
    arrow_outline.stroke()

    ns_color(color).setStroke()
    arrow = NSBezierPath.bezierPath()
    arrow.moveToPoint_((end_x, end_y_flipped))
    arrow.lineToPoint_((left_x, left_y))
    arrow.moveToPoint_((end_x, end_y_flipped))
    arrow.lineToPoint_((right_x, right_y))
    arrow.setLineWidth_(line_width)
    arrow.stroke()


def draw_outlined_text(
    text: str,
    center_x: float,
    baseline_y: float,
    font,
    fill_color: tuple[float, float, float, float],
    outline_color: tuple[float, float, float, float],
    outline_width: float,
) -> None:
    """Draw centered text with a simple black contour."""
    attributes = {
        NSFontAttributeName: font,
        NSForegroundColorAttributeName: ns_color(fill_color),
    }
    outline_attributes = {
        NSFontAttributeName: font,
        NSForegroundColorAttributeName: ns_color(outline_color),
    }
    ns_text = NSString.stringWithString_(text)
    text_size = ns_text.sizeWithAttributes_(attributes)
    origin_x = max(0.0, center_x - text_size.width / 2.0)
    offsets = [
        (-outline_width, 0.0),
        (outline_width, 0.0),
        (0.0, -outline_width),
        (0.0, outline_width),
        (-outline_width, -outline_width),
        (-outline_width, outline_width),
        (outline_width, -outline_width),
        (outline_width, outline_width),
    ]
    for offset_x, offset_y in offsets:
        ns_text.drawInRect_withAttributes_(
            NSMakeRect(origin_x + offset_x, baseline_y + offset_y, text_size.width, text_size.height),
            outline_attributes,
        )
    ns_text.drawInRect_withAttributes_(
        NSMakeRect(origin_x, baseline_y, text_size.width, text_size.height),
        attributes,
    )


def draw_outlined_text_left(
    text: str,
    left_x: float,
    baseline_y: float,
    font,
    fill_color: tuple[float, float, float, float],
    outline_color: tuple[float, float, float, float],
    outline_width: float,
) -> None:
    """Draw left-aligned text with a simple black contour."""
    attributes = {
        NSFontAttributeName: font,
        NSForegroundColorAttributeName: ns_color(fill_color),
    }
    outline_attributes = {
        NSFontAttributeName: font,
        NSForegroundColorAttributeName: ns_color(outline_color),
    }
    ns_text = NSString.stringWithString_(text)
    text_size = ns_text.sizeWithAttributes_(attributes)
    offsets = [
        (-outline_width, 0.0),
        (outline_width, 0.0),
        (0.0, -outline_width),
        (0.0, outline_width),
        (-outline_width, -outline_width),
        (-outline_width, outline_width),
        (outline_width, -outline_width),
        (outline_width, outline_width),
    ]
    for offset_x, offset_y in offsets:
        ns_text.drawInRect_withAttributes_(
            NSMakeRect(left_x + offset_x, baseline_y + offset_y, text_size.width, text_size.height),
            outline_attributes,
        )
    ns_text.drawInRect_withAttributes_(
        NSMakeRect(left_x, baseline_y, text_size.width, text_size.height),
        attributes,
    )


def draw_shadowed_text(
    text: str,
    anchor_x: float,
    baseline_y: float,
    font,
    fill_color: tuple[float, float, float, float],
    alignment: str = "center",
    shadow_color: Optional[tuple[float, float, float, float]] = None,
) -> None:
    """Draw one text line over a half-transparent down-right shadow."""
    ns_text = NSString.stringWithString_(str(text))
    fill_attributes = {
        NSFontAttributeName: font,
        NSForegroundColorAttributeName: ns_color(fill_color),
    }
    shadow_attributes = {
        NSFontAttributeName: font,
        NSForegroundColorAttributeName: ns_color(
            shadow_color
            if shadow_color is not None
            else (0.0, 0.0, 0.0, 0.5)
        ),
    }
    text_size = ns_text.sizeWithAttributes_(fill_attributes)
    if alignment == "right":
        origin_x = anchor_x - text_size.width
    elif alignment == "left":
        origin_x = anchor_x
    else:
        origin_x = anchor_x - text_size.width / 2.0
    shadow_offset = max(1.0, float(font.pointSize()) / 12.0)
    ns_text.drawInRect_withAttributes_(
        NSMakeRect(origin_x + shadow_offset, baseline_y - shadow_offset, text_size.width, text_size.height),
        shadow_attributes,
    )
    ns_text.drawInRect_withAttributes_(
        NSMakeRect(origin_x, baseline_y, text_size.width, text_size.height),
        fill_attributes,
    )


def caption_font(state: CaptionFontState):
    """Resolve a configured caption/header font with a safe system fallback."""
    size = max(8.0, float(state.size))
    family = str(state.family or "System").strip()
    font = None if family.casefold() == "system" else NSFont.fontWithName_size_(family, size)
    if font is None and family.casefold() != "system":
        warned = globals().setdefault("_MISSING_CAPTION_FONT_WARNINGS", set())
        key = family.casefold()
        if key not in warned:
            warned.add(key)
            warn_message(f"font '{family}' is unavailable; using the system font")
    if font is None:
        font = NSFont.systemFontOfSize_(size)
    traits = 0
    if "bold" in state.style:
        traits |= NSBoldFontMask
    if "italic" in state.style:
        traits |= NSItalicFontMask
    if traits:
        converted = NSFontManager.sharedFontManager().convertFont_toHaveTrait_(font, traits)
        if converted is not None:
            font = converted
    return font


def draw_caption_in_rect(
    directive: CaptionDirective,
    state: CaptionFontState,
    rect,
    font_color,
    shadow_color,
) -> None:
    """Draw a multiline caption within one displayed media rectangle."""
    font = caption_font(state)
    lines = str(directive.text).splitlines() or [""]
    attributes = {NSFontAttributeName: font}
    sizes = [NSString.stringWithString_(line).sizeWithAttributes_(attributes) for line in lines]
    line_height = max([float(size.height) for size in sizes] + [float(state.size) * 1.15])
    total_height = line_height * len(lines)
    margin = max(8.0, float(state.size) * 0.4)
    if directive.vertical == "top":
        first_y = float(rect.origin.y + rect.size.height) - margin - line_height
    elif directive.vertical == "middle":
        first_y = float(rect.origin.y) + (float(rect.size.height) + total_height) / 2.0 - line_height
    else:
        first_y = float(rect.origin.y) + margin + total_height - line_height
    if directive.horizontal == "left":
        anchor_x = float(rect.origin.x) + margin
    elif directive.horizontal == "right":
        anchor_x = float(rect.origin.x + rect.size.width) - margin
    else:
        anchor_x = float(rect.origin.x + rect.size.width / 2.0)
    for index, line in enumerate(lines):
        draw_shadowed_text(
            line,
            anchor_x,
            first_y - index * line_height,
            font,
            font_color,
            directive.horizontal,
            shadow_color,
        )


def caption_overlay_image(width, height, directive, state, media_rect, font_color, shadow_color):
    image = NSImage.alloc().initWithSize_(NSMakeSize(width, height))
    image.lockFocus()
    try:
        draw_caption_in_rect(directive, state, media_rect, font_color, shadow_color)
    finally:
        image.unlockFocus()
    return image


def _draw_profile_label(text: str, x: float, y: float, font, *, centered=False) -> None:
    attributes = {
        NSFontAttributeName: font,
        NSForegroundColorAttributeName: NSColor.colorWithSRGBRed_green_blue_alpha_(
            0.12, 0.12, 0.14, 1.0
        ),
    }
    value = NSString.stringWithString_(str(text))
    size = value.sizeWithAttributes_(attributes)
    left = x - size.width / 2.0 if centered else x
    value.drawInRect_withAttributes_(
        NSMakeRect(left, y, size.width + 2.0, size.height + 2.0),
        attributes,
    )


def colorized_profile_image(image, metadata, color):
    """Recolor the retained profile trace once per stage/settings change, never on ticks."""
    if image is None or color is None:
        return image
    segments = elevation_profile_segments(metadata)
    ranges = elevation_profile_ranges(segments)
    if ranges is None:
        return image
    (x_min, x_max), (y_min, y_max) = ranges
    left, bottom, width, height = ELEVATION_PROFILE_PLOT_RECT
    result = copy_image(image)
    result.lockFocus()
    try:
        ns_color(color).setStroke()
        for segment_index, segment in enumerate(segments):
            path = NSBezierPath.bezierPath()
            if metadata.get("stage_plan_version"):
                types = metadata.get("profile_track_types", [])
                hidden = metadata.get("profile_hidden_tracks", [])
                counted = metadata.get("profile_count_tracks", [])
                kind = types[segment_index] if segment_index < len(types) else "unassigned"
                muted = hidden[segment_index] if segment_index < len(hidden) else False
                palette = metadata.get("profile_type_colors", ())
                ns_color((.67, .67, .67, 1.) if muted else type_route_color(kind, palette)).setStroke()
                if muted or (segment_index < len(counted) and not counted[segment_index]):
                    path.setLineDash_count_phase_([5., 4.], 2, 0.)
            elif not track_contributes(metadata):
                ns_color((.67, .67, .67, 1.) if metadata.get("hidden") else color).setStroke()
                path.setLineDash_count_phase_([5., 4.], 2, 0.)
            for index, (distance, elevation) in enumerate(segment):
                point = (left + (distance - x_min) / max(1e-9, x_max - x_min) * width,
                         bottom + (elevation - y_min) / max(1e-9, y_max - y_min) * height)
                (path.moveToPoint_ if index == 0 else path.lineToPoint_)(point)
            path.setLineWidth_(5.)
            path.stroke()
    finally:
        result.unlockFocus()
    return result


def render_elevation_profile_image(metadata: object):
    """Render the GPX Editor min/max elevation profile as an NSImage."""
    segments = elevation_profile_segments(metadata)
    ranges = elevation_profile_ranges(segments)
    if ranges is None:
        return None
    (x_min, x_max), (y_min, y_max) = ranges
    width = float(ELEVATION_PROFILE_WIDTH)
    height = float(ELEVATION_PROFILE_HEIGHT)
    image = NSImage.alloc().initWithSize_(NSMakeSize(width, height))
    if image is None:
        return None
    image.lockFocus()
    try:
        NSColor.colorWithSRGBRed_green_blue_alpha_(0.97, 0.97, 0.98, 1.0).setFill()
        NSBezierPath.fillRect_(NSMakeRect(0.0, 0.0, width, height))
        plot = NSMakeRect(*ELEVATION_PROFILE_PLOT_RECT)
        grid_color = NSColor.colorWithSRGBRed_green_blue_alpha_(0.68, 0.68, 0.72, 0.65)
        axis_color = NSColor.colorWithSRGBRed_green_blue_alpha_(0.12, 0.12, 0.14, 1.0)
        label_font = NSFont.systemFontOfSize_(20.0)
        title_font = NSFont.boldSystemFontOfSize_(27.0)

        for tick in range(5):
            fraction = tick / 4.0
            y = plot.origin.y + fraction * plot.size.height
            grid = NSBezierPath.bezierPath()
            grid.moveToPoint_((plot.origin.x, y))
            grid.lineToPoint_((plot.origin.x + plot.size.width, y))
            grid.setLineWidth_(1.0)
            grid_color.setStroke()
            grid.stroke()
            elevation = y_min + fraction * (y_max - y_min)
            _draw_profile_label(f"{elevation:.0f} m", 8.0, y - 10.0, label_font)

        for tick in range(5):
            fraction = tick / 4.0
            x = plot.origin.x + fraction * plot.size.width
            distance = x_min + fraction * (x_max - x_min)
            _draw_profile_label(
                f"{distance:.1f} km",
                x,
                20.0,
                label_font,
                centered=True,
            )

        axes = NSBezierPath.bezierPath()
        axes.moveToPoint_((plot.origin.x, plot.origin.y + plot.size.height))
        axes.lineToPoint_((plot.origin.x, plot.origin.y))
        axes.lineToPoint_((plot.origin.x + plot.size.width, plot.origin.y))
        axes.setLineWidth_(2.0)
        axis_color.setStroke()
        axes.stroke()

        x_span = max(0.001, x_max - x_min)
        y_span = max(1.0, y_max - y_min)
        route_color = NSColor.colorWithSRGBRed_green_blue_alpha_(0.05, 0.27, 0.82, 1.0)
        for segment in segments:
            if len(segment) < 2:
                continue
            path = NSBezierPath.bezierPath()
            configure_round_stroke(path)
            for index, (distance, elevation) in enumerate(segment):
                point = (
                    plot.origin.x + ((distance - x_min) / x_span) * plot.size.width,
                    plot.origin.y + ((elevation - y_min) / y_span) * plot.size.height,
                )
                if index == 0:
                    path.moveToPoint_(point)
                else:
                    path.lineToPoint_(point)
            path.setLineWidth_(4.0)
            route_color.setStroke()
            path.stroke()

        title = "Elevation Profile"
        if isinstance(metadata, dict) and str(metadata.get("track_name") or "").strip():
            title = f"Elevation Profile - {str(metadata['track_name']).strip()}"
        _draw_profile_label(title, width / 2.0, height - 43.0, title_font, centered=True)
    finally:
        image.unlockFocus()
    return image


def _png_bytes_for_image(image) -> Optional[bytes]:
    tiff_data = image.TIFFRepresentation() if image is not None else None
    if tiff_data is None:
        return None
    representation = NSBitmapImageRep.imageRepWithData_(tiff_data)
    if representation is None:
        return None
    data = representation.representationUsingType_properties_(
        NSBitmapImageFileTypePNG,
        {},
    )
    return bytes(data) if data is not None else None


def _write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def load_or_create_elevation_profile(track_map_path: Path, metadata: object):
    """Load a current cached profile, or render and atomically store it once."""
    if not elevation_profile_segments(metadata):
        return None
    image_path, manifest_path = elevation_profile_cache_paths(track_map_path)
    manifest = None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        pass
    if image_path.is_file() and elevation_profile_cache_is_current(manifest, metadata):
        image = NSImage.alloc().initWithContentsOfFile_(str(image_path))
        if image is not None:
            return image
    try:
        image = render_elevation_profile_image(metadata)
        png_data = _png_bytes_for_image(image)
    except Exception as exc:
        warn_message(f"could not render elevation profile for {track_map_path.name}: {exc}")
        return None
    if image is None or png_data is None:
        return image
    try:
        _write_bytes_atomic(image_path, png_data)
        write_json_atomic(manifest_path, elevation_profile_manifest(metadata))
        cached = NSImage.alloc().initWithContentsOfFile_(str(image_path))
        return cached if cached is not None else image
    except OSError as exc:
        warn_message(f"could not cache elevation profile {image_path}: {exc}")
        return image


def unframed_media_rect_for_map(map_image, metadata: object, media_image) -> tuple[float, float, float, float]:
    """Return the largest route-free map rectangle for unframed content."""
    map_width, map_height = image_size_tuple(map_image)
    return unframed_media_rect_for_map_view(
        map_image,
        metadata,
        media_image,
        (0.0, 0.0, map_width, map_height),
    )


def unframed_media_rect_for_map_view(
    map_image,
    metadata: object,
    media_image,
    image_rect: tuple[float, float, float, float],
) -> tuple[float, float, float, float]:
    """Return the largest route-free media rectangle in display coordinates."""
    map_width, map_height = image_size_tuple(map_image)
    clear_rects = cached_clear_box_options(
        metadata,
        image_rect,
        (map_width, map_height),
    )
    if clear_rects is None:
        plot_rect = map_plot_rect(image_rect, metadata)
        cache_metadata = metadata.get("media_clear_boxes") if isinstance(metadata, dict) else None
        try:
            margin = float(cache_metadata.get("margin_fraction", 0.05))
        except (AttributeError, TypeError, ValueError):
            margin = 0.05
        placement_rect = inset_rect(plot_rect, max(0.0, min(0.49, margin)))
        projected = []
        for point in placement_obstacle_points(metadata, []):
            try:
                x, y = coordinate_to_pixel(point.latitude, point.longitude, metadata)
                x, y = scale_metadata_pixel_to_image(x, y, metadata, map_image)
            except Exception:
                continue
            scale_x = image_rect[2] / max(1.0, map_width)
            scale_y = image_rect[3] / max(1.0, map_height)
            projected.append(
                (
                    image_rect[0] + x * scale_x,
                    image_rect[1] + (map_height - y) * scale_y,
                )
            )
        stage_kind = scene_from_metadata(metadata, show_header=False).stage_kind
        clear_rects = clear_corner_rect_options(
            placement_rect,
            projected,
            connect_points=stage_kind != "media_stage",
        )
    _position, rect = best_unframed_media_layout(
        clear_rects,
        image_size_tuple(media_image),
    )
    return rect


def draw_unframed_media_on_map(map_image, metadata: object, media_image):
    """Composite unframed media into the largest route-free map region."""
    if map_image is None or media_image is None:
        return map_image
    result = copy_image(map_image)
    rect = unframed_media_rect_for_map(result, metadata, media_image)
    media_width, media_height = image_size_tuple(media_image)
    result.lockFocus()
    try:
        NSGraphicsContext.saveGraphicsState()
        try:
            shadow = NSShadow.alloc().init()
            shadow.setShadowOffset_(NSMakeSize(8.0, -8.0))
            shadow.setShadowBlurRadius_(14.0)
            shadow.setShadowColor_(
                NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.58)
            )
            shadow.set()
            media_image.drawInRect_fromRect_operation_fraction_(
                NSMakeRect(*rect),
                NSMakeRect(0.0, 0.0, media_width, media_height),
                NSCompositingOperationSourceOver,
                1.0,
            )
        finally:
            NSGraphicsContext.restoreGraphicsState()
    finally:
        result.unlockFocus()
    return result


def format_overview_duration(value: object) -> Optional[str]:
    """Format one duration string for overview captions as H:mm h."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if cleaned.endswith(" h"):
        return cleaned
    if cleaned.endswith("h"):
        return cleaned[:-1].rstrip() + " h"
    return f"{cleaned} h"


def help_overlay_layout(width: float, height: float, lines=KEY_HELP_LINES[1:]):
    """Return wrapped help lines and typography that fit the current display."""
    panel_width = min(width * 0.90, 1040.0)
    panel_height_limit = max(220.0, min(height * 0.90, height - 20.0))
    horizontal_padding = 68.0
    vertical_reserved = 105.0
    for font_size in (22.0, 21.0, 20.0, 19.0, 18.0, 17.0, 16.0, 15.0, 14.0, 13.0):
        maximum_characters = max(
            28,
            int((panel_width - horizontal_padding) / max(1.0, font_size * 0.56)),
        )
        wrapped = []
        for line in lines:
            parts = textwrap.wrap(
                line,
                width=maximum_characters,
                subsequent_indent="                      ",
                break_long_words=False,
                break_on_hyphens=False,
            )
            wrapped.extend(parts or [""])
        line_height = max(font_size * 1.20, min(font_size * 1.35,
            (panel_height_limit - vertical_reserved) / max(1, len(wrapped))))
        required_height = vertical_reserved + line_height * len(wrapped)
        if required_height <= panel_height_limit or font_size == 13.0:
            return {
                "panel_width": panel_width,
                "panel_height": min(panel_height_limit, max(300.0, required_height)),
                "font_size": font_size,
                "line_height": line_height,
                "lines": tuple(wrapped),
            }


def create_help_overlay_image(width: float, height: float):
    """Create an overlay image describing keyboard controls."""
    image = NSImage.alloc().initWithSize_(NSMakeSize(width, height))
    image.lockFocus()

    NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.65).setFill()
    layout = help_overlay_layout(width, height)
    line_height = layout["line_height"]
    panel_width = layout["panel_width"]
    panel_height = layout["panel_height"]
    panel_x = (width - panel_width) / 2.0
    panel_y = (height - panel_height) / 2.0
    panel = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        NSMakeRect(panel_x, panel_y, panel_width, panel_height),
        18.0,
        18.0,
    )
    panel.fill()
    ns_color(COLOR_NAMES["white"]).setStroke()
    panel.setLineWidth_(2.0)
    panel.stroke()

    title_font = NSFont.boldSystemFontOfSize_(max(20.0, layout["font_size"] + 6.0))
    line_font = NSFont.systemFontOfSize_(layout["font_size"])
    top_y = panel_y + panel_height - max(40.0, layout["font_size"] + 26.0)
    draw_outlined_text("GPSTrackShow Keys", width / 2.0, top_y, title_font, COLOR_NAMES["white"], COLOR_NAMES["black"], 2.0)
    left_x = panel_x + 34.0
    for index, line in enumerate(layout["lines"], start=0):
        draw_outlined_text_left(
            line,
            left_x,
            top_y - max(36.0, layout["font_size"] + 22.0) - index * line_height,
            line_font,
            COLOR_NAMES["white"],
            COLOR_NAMES["black"],
            1.5,
        )

    image.unlockFocus()
    return image


def create_info_overlay_image(width: float, height: float, info_text: str):
    """Create a left-aligned metadata overlay panel."""
    image = NSImage.alloc().initWithSize_(NSMakeSize(width, height))
    image.lockFocus()

    NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.72).setFill()
    panel_width = min(width * 0.6, 760.0)
    panel_height = min(height * 0.72, 560.0)
    panel_x = 26.0
    panel_y = max(26.0, height - panel_height - 130.0)
    panel = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        NSMakeRect(panel_x, panel_y, panel_width, panel_height),
        18.0,
        18.0,
    )
    panel.fill()
    ns_color(COLOR_NAMES["white"]).setStroke()
    panel.setLineWidth_(2.0)
    panel.stroke()

    title_font = NSFont.boldSystemFontOfSize_(26.0)
    line_font = NSFont.userFixedPitchFontOfSize_(16.0) or NSFont.systemFontOfSize_(16.0)
    top_y = panel_y + panel_height - 44.0
    draw_outlined_text_left(
        "Photo Info",
        panel_x + 24.0,
        top_y,
        title_font,
        COLOR_NAMES["white"],
        COLOR_NAMES["black"],
        2.0,
    )

    line_height = 20.0
    max_lines = max(6, int((panel_height - 80.0) / line_height))
    for index, line in enumerate(info_text.splitlines()[:max_lines]):
        draw_outlined_text_left(
            line[:160],
            panel_x + 24.0,
            top_y - 42.0 - index * line_height,
            line_font,
            COLOR_NAMES["white"],
            COLOR_NAMES["black"],
            1.2,
        )

    image.unlockFocus()
    return image


def create_status_overlay_image(width: float, height: float, status_text: str):
    """Create a centered status overlay panel."""
    image = NSImage.alloc().initWithSize_(NSMakeSize(width, height))
    image.lockFocus()

    panel_width = min(width * 0.46, 520.0)
    panel_height = 72.0
    panel_x = (width - panel_width) / 2.0
    panel_y = height - panel_height - 28.0
    NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.66).setFill()
    panel = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        NSMakeRect(panel_x, panel_y, panel_width, panel_height),
        18.0,
        18.0,
    )
    panel.fill()
    ns_color(COLOR_NAMES["white"]).setStroke()
    panel.setLineWidth_(2.0)
    panel.stroke()

    font = NSFont.boldSystemFontOfSize_(30.0)
    draw_outlined_text(
        status_text,
        width / 2.0,
        panel_y + 20.0,
        font,
        COLOR_NAMES["white"],
        COLOR_NAMES["black"],
        2.0,
    )
    image.unlockFocus()
    return image


def create_memory_overlay_image(width: float, height: float, memory_text: str, warning: bool = False):
    """Create a compact top-right resident-memory monitor."""
    image = NSImage.alloc().initWithSize_(NSMakeSize(width, height))
    image.lockFocus()

    font = NSFont.boldSystemFontOfSize_(18.0)
    attributes = {
        NSFontAttributeName: font,
        NSForegroundColorAttributeName: ns_color(COLOR_NAMES["white"]),
    }
    text_size = NSString.stringWithString_(memory_text).sizeWithAttributes_(attributes)
    panel_width = min(width - 36.0, max(300.0, text_size.width + 42.0))
    panel_height = 42.0
    panel_x = max(18.0, width - panel_width - 18.0)
    panel_y = max(18.0, height - panel_height - 18.0)
    panel_color = (0.52, 0.05, 0.05, 0.84) if warning else (0.0, 0.0, 0.0, 0.68)
    NSColor.colorWithSRGBRed_green_blue_alpha_(*panel_color).setFill()
    panel = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        NSMakeRect(panel_x, panel_y, panel_width, panel_height),
        12.0,
        12.0,
    )
    panel.fill()
    ns_color(COLOR_NAMES["yellow"] if warning else COLOR_NAMES["white"]).setStroke()
    panel.setLineWidth_(1.5)
    panel.stroke()
    draw_outlined_text_left(
        memory_text,
        panel_x + 16.0,
        panel_y + 12.0,
        font,
        COLOR_NAMES["white"],
        COLOR_NAMES["black"],
        1.0,
    )
    image.unlockFocus()
    return image


def create_place_overlay_image(
    width: float,
    height: float,
    place_text: str,
    font_size: int,
    font_color,
    metadata: Optional[dict] = None,
    font_factor: float = 2.2,
    background_style: str = "off",
):
    """Create a place-name row aligned with the common three-row header."""
    image = NSImage.alloc().initWithSize_(NSMakeSize(width, height))
    image.lockFocus()
    _header_x, header_y, _header_width, header_height = runtime_header_band(
        (0.0, 0.0, width, height),
        metadata,
    )
    row_height = header_height / 3.0
    requested = max(9.0, 14.0 * float(font_factor))
    base_size = max(8.0, min(requested, header_height / 3.35))
    place_font_size = max(8.0, min(base_size * 0.82, row_height * 0.82))
    font = NSFont.boldSystemFontOfSize_(place_font_size)
    text = " - ".join(line.strip() for line in str(place_text).splitlines() if line.strip())
    text_size = NSString.stringWithString_(text).sizeWithAttributes_({NSFontAttributeName: font})
    baseline = header_y + max(1.0, (row_height - text_size.height) / 2.0)
    shadow_color = None if str(background_style).casefold() == "off" else (0.0, 0.0, 0.0, 0.0)
    draw_shadowed_text(text, width / 2.0, baseline, font, font_color, "center", shadow_color)
    image.unlockFocus()
    return image


def create_startup_hint_overlay_image(
    width: float,
    height: float,
    *,
    bottom: bool = False,
    wait_for_start: bool = False,
):
    """Create the temporary startup hint shown on the photo screen."""
    image = NSImage.alloc().initWithSize_(NSMakeSize(width, height))
    image.lockFocus()

    panel_width = min(width * 0.78, 1180.0)
    lines = (
        [
            "Press Space or Right Arrow to continue",
            f"The title advances automatically after {INTRO_AUTO_ADVANCE_SECONDS:g} seconds",
            "Press h for help with keyboard controls",
        ]
        if wait_for_start
        else ["Press h for help with keyboard controls"]
    )
    panel_height = min(height * 0.18, 52.0 + len(lines) * 30.0)
    panel_x = (width - panel_width) / 2.0
    panel_y = 34.0 if bottom else height - panel_height - 34.0
    NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.66).setFill()
    panel = NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(
        NSMakeRect(panel_x, panel_y, panel_width, panel_height),
        18.0,
        18.0,
    )
    panel.fill()
    ns_color(COLOR_NAMES["white"]).setStroke()
    panel.setLineWidth_(2.0)
    panel.stroke()

    font = NSFont.boldSystemFontOfSize_(24.0)
    line_height = 30.0
    start_y = panel_y + panel_height - 42.0
    for index, line in enumerate(lines):
        draw_outlined_text(
            line,
            width / 2.0,
            start_y - index * line_height,
            font,
            COLOR_NAMES["white"],
            COLOR_NAMES["black"],
            2.0,
        )

    image.unlockFocus()
    return image


def parse_clock_time(value: object) -> Optional[tuple[int, int]]:
    """Parse HH:MM or HH:MM:SS for the minute-resolution clock."""
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-5][0-9]", cleaned):
        cleaned = cleaned[:5]
    if len(cleaned) != 5 or cleaned[2] != ":":
        return None
    try:
        hour = int(cleaned[:2])
        minute = int(cleaned[3:])
    except ValueError:
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def derive_clock_date_text(photo_metadata: dict, fallback_date_text: Optional[str]) -> Optional[str]:
    """Return the best available date context for the clock overlay."""
    datetime_iso = photo_metadata.get("datetime_iso")
    if isinstance(datetime_iso, str) and len(datetime_iso) >= 10:
        iso_date = datetime_iso[:10]
        parts = iso_date.split("-")
        if len(parts) == 3:
            return f"{parts[2]}.{parts[1]}.{parts[0]}"
    date_german = photo_metadata.get("date_german")
    if isinstance(date_german, str) and "," in date_german:
        return date_german.strip() or None
    if isinstance(fallback_date_text, str):
        fallback = fallback_date_text.strip()
        if fallback:
            return fallback
    return None


def clock_date_lines(date_text: Optional[str]) -> tuple[str, str]:
    """Return weekday and date lines, preserving an explicitly supplied weekday."""
    text = str(date_text or "").strip()
    if not text:
        return "", ""
    if "\n" in text:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) >= 2:
            return lines[0], lines[1]
        text = lines[0] if lines else ""
    if "," in text:
        weekday, _separator, date_value = text.partition(",")
        if weekday.strip() and date_value.strip():
            return weekday.strip(), date_value.strip()
    for date_format in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            parsed = datetime.strptime(text, date_format)
        except ValueError:
            continue
        return parsed.strftime("%A"), parsed.strftime("%d.%m.%Y")
    return "", text


def recorded_header_datetime(value: object) -> Optional[datetime]:
    """Read an actual timestamp; a date alone must not imply midnight."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", value):
        parsed = parse_iso_datetime(value)
        if parsed is not None:
            return parsed.astimezone() if parsed.tzinfo is not None else parsed
    for pattern in ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M"):
        try:
            return datetime.strptime(value, pattern)
        except ValueError:
            pass
    return None


def recorded_header_date(value: object) -> Optional[str]:
    """Validate a recorded date instead of displaying malformed fallback text."""
    stamp = recorded_header_datetime(value)
    if stamp is not None:
        return stamp.strftime("%d.%m.%Y")
    if not isinstance(value, str):
        return None
    text = value.rsplit(",", 1)[-1].strip()
    for pattern in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, pattern).strftime("%d.%m.%Y")
        except ValueError:
            pass
    return None


def stage_start_clock_values(metadata: object, media_metadata: object = None,
                             media_entry: Optional[PhotoListEntry] = None,
                             stage_date: Optional[str] = None
                             ) -> tuple[Optional[tuple[int, int]], Optional[str]]:
    """Resolve introductory map time without inferred dates or media reordering."""
    track = metadata if isinstance(metadata, dict) else {}
    track_start = None
    if track.get("has_absolute_time") is not False:
        for key in ("track_start_time", "start_time"):
            track_start = recorded_header_datetime(track.get(key))
            if track_start is not None:
                break
        if track_start is None:
            for point in track.get("timed_track_points") or ():
                if isinstance(point, dict) and point.get("has_absolute_time") is not False:
                    track_start = recorded_header_datetime(point.get("time_iso"))
                    if track_start is not None:
                        break
    if track_start is not None:
        return (track_start.hour, track_start.minute), track_start.strftime("%d.%m.%Y")
    date_keys = (("track_date", "erstellungsdatum") if track.get("has_absolute_time") is False
                 else ("track_start_time", "start_time", "track_date", "erstellungsdatum"))
    track_date = next((date for key in date_keys
                       if (date := recorded_header_date(track.get(key))) is not None), None)
    media = media_metadata if isinstance(media_metadata, dict) else {}
    media_start = recorded_header_datetime(media.get("datetime_iso"))
    if media_start is not None:
        return (media_start.hour, media_start.minute), media_start.strftime("%d.%m.%Y")
    media_date = next((date for key in ("datetime_iso", "date_german", "date")
                       if (date := recorded_header_date(media.get(key))) is not None), None)
    time_value = (parse_clock_time(media_entry.time_text) if media_entry is not None else None)
    if time_value is None:
        time_value = parse_clock_time(media.get("time"))
    fallback_date = recorded_header_date(stage_date)
    if time_value is not None:
        return time_value, media_date or fallback_date
    return None, track_date or media_date or fallback_date


def create_clock_overlay_image(
    clock_size: float,
    hour: Optional[int],
    minute: Optional[int],
    date_text: Optional[str] = None,
    *,
    date_on_right: bool = False,
    date_font_size: Optional[float] = None,
    reserve_date_space: bool = False,
    font_color: tuple[float, float, float, float] = COLOR_NAMES["white"],
    shadow_color: tuple[float, float, float, float] = COLOR_NAMES["black"],
    background_style: str = "off",
):
    """Create a clock and/or date, retaining reserved slots when requested."""
    import math

    weekday_text, calendar_date_text = clock_date_lines(date_text)
    date_lines = [
        line
        for line in (weekday_text, calendar_date_text)
        if line
    ]
    date_height = (
        0.0
        if date_on_right
        else (max(16.0, clock_size * 0.22 * len(date_lines)) if date_lines else 0.0)
    )
    date_width = clock_size * 1.9 if date_on_right and (date_lines or reserve_date_space) else 0.0
    total_height = clock_size + date_height
    total_width = clock_size + date_width
    image = NSImage.alloc().initWithSize_(NSMakeSize(total_width, total_height))
    image.lockFocus()

    stroke_width = max(1.5, clock_size / 30.0)
    effective_shadow_color = runtime_header_text_shadow_color(
        background_style,
        shadow_color,
    )
    NSGraphicsContext.saveGraphicsState()
    shadow = NSShadow.alloc().init()
    shadow.setShadowColor_(
        NSColor.colorWithSRGBRed_green_blue_alpha_(
            *effective_shadow_color,
        )
    )
    shadow_offset = max(1.0, clock_size / 48.0)
    shadow.setShadowOffset_(NSMakeSize(shadow_offset, -shadow_offset))
    shadow.setShadowBlurRadius_(0.0)
    shadow.set()
    # Reserve the one-line-width bottom-right offset so the shadow is not clipped.
    padding = stroke_width * 1.5 + 1.0
    usable_size = max(8.0, clock_size - 2.0 * padding)
    radius = usable_size / 2.0
    center_x = clock_size / 2.0
    center_y = date_height + clock_size / 2.0

    if hour is not None and minute is not None:
        face_rect = NSMakeRect(center_x - radius, center_y - radius, usable_size, usable_size)
        NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.45).setFill()
        face = NSBezierPath.bezierPathWithOvalInRect_(face_rect)
        face.fill()
        ns_color(font_color).setStroke()
        face.setLineWidth_(stroke_width)
        face.stroke()

        for tick in range(12):
            angle = math.pi / 2.0 - tick * (2.0 * math.pi / 12.0)
            outer_r = radius * 0.88
            inner_r = radius * (0.62 if tick % 3 == 0 else 0.72)
            line_width = max(1.2, clock_size / 20.0) if tick % 3 == 0 else max(1.0, clock_size / 36.0)
            x1 = center_x + inner_r * math.cos(angle)
            y1 = center_y + inner_r * math.sin(angle)
            x2 = center_x + outer_r * math.cos(angle)
            y2 = center_y + outer_r * math.sin(angle)
            tick_path = NSBezierPath.bezierPath()
            tick_path.moveToPoint_((x1, y1))
            tick_path.lineToPoint_((x2, y2))
            tick_path.setLineWidth_(line_width)
            tick_path.stroke()

        minute_angle = math.pi / 2.0 - minute * (2.0 * math.pi / 60.0)
        hour_angle = math.pi / 2.0 - ((hour % 12) + minute / 60.0) * (2.0 * math.pi / 12.0)

        for angle, length_factor, line_width in (
            (hour_angle, 0.46, max(2.0, clock_size / 18.0)),
            (minute_angle, 0.72, max(1.6, clock_size / 28.0)),
        ):
            hand = NSBezierPath.bezierPath()
            hand.moveToPoint_((center_x, center_y))
            hand.lineToPoint_(
                (
                    center_x + radius * length_factor * math.cos(angle),
                    center_y + radius * length_factor * math.sin(angle),
                )
            )
            hand.setLineWidth_(line_width)
            hand.stroke()

        hub_rect = NSMakeRect(center_x - 2.5, center_y - 2.5, 5.0, 5.0)
        ns_color(font_color).setFill()
        NSBezierPath.bezierPathWithOvalInRect_(hub_rect).fill()
    NSGraphicsContext.restoreGraphicsState()

    if date_lines:
        requested_font_size = max(
            12.0,
            float(date_font_size)
            if date_font_size is not None
            else clock_size * (0.32 if date_on_right else 0.22),
        )
        if date_on_right and len(date_lines) > 1:
            requested_font_size = min(
                requested_font_size,
                max(8.0, (clock_size - 2.0 * padding) / 2.25),
            )
        font_size = requested_font_size
        maximum_width = max(1., (date_width if date_on_right else clock_size) - 2 * padding)
        measured_width = max(header_text_size(line, font_size)[0] for line in date_lines)
        if measured_width > maximum_width:
            font_size *= maximum_width / measured_width
        font = NSFont.boldSystemFontOfSize_(font_size)
        attributes = {NSFontAttributeName: font}
        line_heights = [
            float(NSString.stringWithString_(line).sizeWithAttributes_(attributes).height)
            for line in date_lines
        ]
        line_gap = max(1.0, font_size * 0.08) if len(date_lines) > 1 else 0.0
        block_height = sum(line_heights) + line_gap * (len(date_lines) - 1)
        if date_on_right:
            baseline_y = max(
                stroke_width + 1.0,
                (clock_size - block_height) / 2.0,
            )
        else:
            baseline_y = max(stroke_width + 1.0, (date_height - block_height) / 2.0)
        center_x = (
            clock_size + date_width / 2.0
            if date_on_right
            else clock_size / 2.0
        )
        # AppKit's origin is bottom-left, so draw the date first and weekday above it.
        for line, line_height in reversed(list(zip(date_lines, line_heights))):
            draw_shadowed_text(
                line,
                center_x,
                baseline_y,
                font,
                font_color,
                "center",
                effective_shadow_color,
            )
            baseline_y += line_height + line_gap

    image.unlockFocus()
    return image


def make_blank_canvas(width: float, height: float, background_color: tuple[float, float, float, float]):
    """Create one solid background canvas."""
    image = NSImage.alloc().initWithSize_(NSMakeSize(width, height))
    image.lockFocus()
    ns_color(background_color).setFill()
    NSBezierPath.fillRect_(NSMakeRect(0.0, 0.0, width, height))
    image.unlockFocus()
    return image


def aspect_fit_rect(src_width: float, src_height: float, max_width: float, max_height: float) -> tuple[float, float]:
    """Return one aspect-fit size."""
    if src_width <= 0 or src_height <= 0 or max_width <= 0 or max_height <= 0:
        return max(1.0, max_width), max(1.0, max_height)
    scale = min(max_width / src_width, max_height / src_height)
    return max(1.0, src_width * scale), max(1.0, src_height * scale)


def render_image_to_canvas(image, canvas_width: float, canvas_height: float, background_color: tuple[float, float, float, float]):
    """Render one image aspect-fit onto a background canvas."""
    canvas = make_blank_canvas(canvas_width, canvas_height, background_color)
    image_width, image_height = image_size_tuple(image)
    draw_width, draw_height = aspect_fit_rect(image_width, image_height, canvas_width, canvas_height)
    draw_x = (canvas_width - draw_width) / 2.0
    draw_y = (canvas_height - draw_height) / 2.0
    canvas.lockFocus()
    image.drawInRect_fromRect_operation_fraction_(
        NSMakeRect(draw_x, draw_y, draw_width, draw_height),
        NSMakeRect(0.0, 0.0, image_width, image_height),
        NSCompositingOperationSourceOver,
        1.0,
    )
    canvas.unlockFocus()
    return canvas


def create_wipe_frame(previous_image, next_image, progress: float, canvas_width: float, canvas_height: float, background_color):
    """Create one left-to-right wipe frame."""
    base = render_image_to_canvas(previous_image, canvas_width, canvas_height, background_color)
    overlay = render_image_to_canvas(next_image, canvas_width, canvas_height, background_color)
    reveal_width = max(1.0, min(canvas_width, canvas_width * progress))
    base.lockFocus()
    overlay.drawInRect_fromRect_operation_fraction_(
        NSMakeRect(0.0, 0.0, reveal_width, canvas_height),
        NSMakeRect(0.0, 0.0, reveal_width, canvas_height),
        NSCompositingOperationSourceOver,
        1.0,
    )
    base.unlockFocus()
    return base


def draw_quad_dividers(canvas, canvas_width: float, canvas_height: float) -> None:
    """Draw fine white divider lines for the quad layout."""
    canvas.lockFocus()
    ns_color(COLOR_NAMES["white"]).setStroke()
    vertical = NSBezierPath.bezierPath()
    vertical.moveToPoint_((canvas_width / 2.0, 0.0))
    vertical.lineToPoint_((canvas_width / 2.0, canvas_height))
    vertical.setLineWidth_(1.0)
    vertical.stroke()
    horizontal = NSBezierPath.bezierPath()
    horizontal.moveToPoint_((0.0, canvas_height / 2.0))
    horizontal.lineToPoint_((canvas_width, canvas_height / 2.0))
    horizontal.setLineWidth_(1.0)
    horizontal.stroke()
    canvas.unlockFocus()


def create_quad_canvas(image, canvas, canvas_width: float, canvas_height: float, quad_index: int, background_color):
    """Render one photo into one screen quadrant on an existing canvas."""
    half_width = canvas_width / 2.0
    half_height = canvas_height / 2.0
    margin = 2.0
    quadrant_rects = [
        (0.0, half_height, half_width, half_height),
        (half_width, half_height, half_width, half_height),
        (half_width, 0.0, half_width, half_height),
        (0.0, 0.0, half_width, half_height),
    ]
    rect_x, rect_y, rect_width, rect_height = quadrant_rects[quad_index % 4]
    image_width, image_height = image_size_tuple(image)
    draw_width, draw_height = aspect_fit_rect(
        image_width,
        image_height,
        max(1.0, rect_width - 2.0 * margin),
        max(1.0, rect_height - 2.0 * margin),
    )
    draw_x = rect_x + (rect_width - draw_width) / 2.0
    draw_y = rect_y + (rect_height - draw_height) / 2.0
    canvas.lockFocus()
    ns_color(background_color).setFill()
    NSBezierPath.fillRect_(NSMakeRect(rect_x, rect_y, rect_width, rect_height))
    image.drawInRect_fromRect_operation_fraction_(
        NSMakeRect(draw_x, draw_y, draw_width, draw_height),
        NSMakeRect(0.0, 0.0, image_width, image_height),
        NSCompositingOperationSourceOver,
        1.0,
    )
    canvas.unlockFocus()
    draw_quad_dividers(canvas, canvas_width, canvas_height)
    return canvas, NSMakeRect(draw_x, draw_y, draw_width, draw_height)


def create_collage_canvas(
    image,
    canvas,
    canvas_width: float,
    canvas_height: float,
    size_min: float,
    size_max: float,
    slot_index: int,
    rotate_item: bool = True,
):
    """Render one photo as a framed, rotated collage item on an existing canvas."""
    image_width, image_height = image_size_tuple(image)
    screen_scale = random.uniform(size_min, size_max)
    max_width = canvas_width * screen_scale
    max_height = canvas_height * screen_scale
    draw_width, draw_height = aspect_fit_rect(image_width, image_height, max_width, max_height)
    frame_size = min(draw_width, draw_height) * 0.03
    framed_width = draw_width + frame_size * 2.0
    framed_height = draw_height + frame_size * 2.0
    angle_deg = random.uniform(-12.0, 12.0) if rotate_item else 0.0
    angle_rad = math.radians(angle_deg)
    bbox_width = abs(framed_width * math.cos(angle_rad)) + abs(framed_height * math.sin(angle_rad))
    bbox_height = abs(framed_width * math.sin(angle_rad)) + abs(framed_height * math.cos(angle_rad))
    max_bbox_width = max(1.0, canvas_width - 4.0)
    max_bbox_height = max(1.0, canvas_height - 4.0)
    if bbox_width > max_bbox_width or bbox_height > max_bbox_height:
        fit_scale = min(max_bbox_width / bbox_width, max_bbox_height / bbox_height)
        draw_width *= fit_scale
        draw_height *= fit_scale
        frame_size *= fit_scale
        framed_width = draw_width + frame_size * 2.0
        framed_height = draw_height + frame_size * 2.0
        bbox_width = abs(framed_width * math.cos(angle_rad)) + abs(framed_height * math.sin(angle_rad))
        bbox_height = abs(framed_width * math.sin(angle_rad)) + abs(framed_height * math.cos(angle_rad))
    boxes = [
        (0.0, canvas_height / 2.0, canvas_width / 2.0, canvas_height / 2.0),
        (canvas_width / 2.0, canvas_height / 2.0, canvas_width / 2.0, canvas_height / 2.0),
        (canvas_width / 2.0, 0.0, canvas_width / 2.0, canvas_height / 2.0),
        (0.0, 0.0, canvas_width / 2.0, canvas_height / 2.0),
        (canvas_width / 4.0, canvas_height / 4.0, canvas_width / 2.0, canvas_height / 2.0),
    ]
    box_x, box_y, box_width, box_height = boxes[slot_index % len(boxes)]
    desired_center_x = random.uniform(box_x, box_x + box_width)
    desired_center_y = random.uniform(box_y, box_y + box_height)
    min_center_x = bbox_width / 2.0
    max_center_x = canvas_width - bbox_width / 2.0
    min_center_y = bbox_height / 2.0
    max_center_y = canvas_height - bbox_height / 2.0
    center_x = min(max(desired_center_x, min_center_x), max_center_x)
    center_y = min(max(desired_center_y, min_center_y), max_center_y)

    canvas.lockFocus()
    transform = NSAffineTransform.transform()
    transform.translateXBy_yBy_(center_x, center_y)
    transform.rotateByDegrees_(angle_deg)
    transform.concat()

    ns_color(COLOR_NAMES["white"]).setFill()
    frame_rect = NSMakeRect(-framed_width / 2.0, -framed_height / 2.0, framed_width, framed_height)
    shadow_width = max(3.0, frame_size * 0.45)
    shadow_offset = max(2.0, frame_size * 0.30)
    NSColor.colorWithSRGBRed_green_blue_alpha_(0.15, 0.15, 0.15, 0.28).setFill()
    NSBezierPath.fillRect_(
        NSMakeRect(framed_width / 2.0 - shadow_width + shadow_offset, -framed_height / 2.0 - shadow_offset, shadow_width, framed_height)
    )
    NSBezierPath.fillRect_(
        NSMakeRect(-framed_width / 2.0 + shadow_offset, -framed_height / 2.0 - shadow_offset, framed_width, shadow_width)
    )
    ns_color(COLOR_NAMES["white"]).setFill()
    NSBezierPath.fillRect_(frame_rect)

    image.drawInRect_fromRect_operation_fraction_(
        NSMakeRect(-draw_width / 2.0, -draw_height / 2.0, draw_width, draw_height),
        NSMakeRect(0.0, 0.0, image_width, image_height),
        NSCompositingOperationSourceOver,
        1.0,
    )
    canvas.unlockFocus()
    media_rect = NSMakeRect(center_x - draw_width / 2.0, center_y - draw_height / 2.0, draw_width, draw_height)
    return canvas, media_rect


def resolve_preview_photo_from_line(base_dir: Path, line: str) -> Optional[Path]:
    """Resolve the first previewable photo path from one playlist line."""
    if line.startswith("#"):
        return None
    entry = parse_photo_entry(line)
    candidate = resolve_path(base_dir, entry.source_name)
    if candidate.suffix.lower() == ".json":
        try:
            candidate, _metadata = resolve_photo_from_json(base_dir, candidate)
        except Exception:
            return None
    return candidate if candidate.is_file() else None


def resolve_intro_title_image(
    configured_path: Optional[Path],
    media_dir: Path,
    playlist_lines: list[str],
) -> Optional[Path]:
    """Return the configured title image or the first available still image."""
    if configured_path is not None:
        candidate = Path(configured_path).expanduser().resolve(strict=False)
        if candidate.is_file() and not is_video_path(candidate):
            return candidate
    fallback_media = None
    for line in playlist_lines:
        candidate = resolve_preview_photo_from_line(media_dir, line)
        if candidate is None:
            continue
        if fallback_media is None:
            fallback_media = candidate
        if not is_video_path(candidate):
            return candidate
    return fallback_media


def intro_metadata_from_playlist(lines: list[str]) -> dict[str, Optional[str]]:
    """Collect compact date/place information without reading media again."""
    parsed_dates: list[datetime] = []
    places: list[str] = []
    for line in lines:
        content = line.strip()
        if content.startswith("#Datum:"):
            value = content.partition(":")[2].strip()
            date_part = value.partition(",")[2].strip() if "," in value else value
            try:
                parsed_dates.append(datetime.strptime(date_part, "%d.%m.%Y"))
            except ValueError:
                pass
        elif content and not content.startswith("#"):
            place = parse_photo_entry(content).place
            if isinstance(place, str):
                cleaned = place.strip()
                if cleaned and cleaned.casefold() not in {"kein ort", "unknown"}:
                    places.append(cleaned.split(",", 1)[0].strip())
    date_range = None
    if parsed_dates:
        first_date, last_date = min(parsed_dates), max(parsed_dates)
        date_range = first_date.strftime("%d.%m.%Y")
        if last_date.date() != first_date.date():
            date_range += f" - {last_date.strftime('%d.%m.%Y')}"
    return {
        "date_range": date_range,
        "first_place": places[0] if places else None,
        "last_place": places[-1] if places else None,
    }


def stage_name_endpoints(value: object) -> tuple[Optional[str], Optional[str]]:
    """Extract journey endpoints from a generated stage name."""
    name = str(value or "").strip()
    if " - " not in name:
        return None, None
    start, destination = (part.strip() for part in name.split(" - ", 1))
    if start.startswith("JW "):
        start = start[3:].strip()
    return start or None, destination or None


def wrap_text_for_width(text: str, font, maximum_width: float) -> list[str]:
    """Wrap text by measured Cocoa width while retaining explicit paragraphs."""
    lines: list[str] = []
    for paragraph in str(text or "").splitlines() or [""]:
        words = paragraph.split()
        if not words:
            lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            width = NSString.stringWithString_(candidate).sizeWithAttributes_(
                {NSFontAttributeName: font}
            ).width
            if width <= maximum_width:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def draw_intro_information_panel(
    background_image,
    title: str,
    description: str,
    summary_lines: list[str],
    config: Config,
    title_image=None,
):
    """Draw the readable first Intro phase over the Tour Overview."""
    result = copy_image(background_image)
    width, height = image_size_tuple(result)
    panel_width = width * 0.80
    padding = max(18.0, min(width, height) * 0.025)
    usable_width = panel_width - 2.0 * padding
    maximum_panel_height = height * 0.80
    title_image_width = 0.0
    title_image_height = 0.0
    if title_image is not None:
        source_width, source_height = image_size_tuple(title_image)
        title_image_width, title_image_height = aspect_fit_rect(
            source_width,
            source_height,
            width * 0.35,
            height * 0.35,
        )
    title_font = NSFont.boldSystemFontOfSize_(max(28.0, float(config.font_size) * 1.55))
    summary_font = NSFont.boldSystemFontOfSize_(max(17.0, float(config.font_size) * 0.78))
    title_height = max(
        title_font.pointSize() * 1.20,
        NSString.stringWithString_(title or "Adventure").sizeWithAttributes_(
            {NSFontAttributeName: title_font}
        ).height,
    )
    summary_line_height = summary_font.pointSize() * 1.35
    section_gap = max(10.0, padding * 0.55)
    description_font_size = max(14.0, float(config.font_size) * 0.68)
    description_lines: list[str] = []
    description_font = NSFont.systemFontOfSize_(description_font_size)
    while description_font_size >= 11.0:
        description_font = NSFont.systemFontOfSize_(description_font_size)
        description_lines = (
            wrap_text_for_width(
                description,
                description_font,
                usable_width,
            )
            if str(description or "").strip()
            else []
        )
        description_line_height = description_font_size * 1.28
        desired_height = (
            2.0 * padding
            + title_height
            + len(summary_lines) * summary_line_height
            + (section_gap if summary_lines else 0.0)
            + len(description_lines) * description_line_height
            + (section_gap if description_lines else 0.0)
            + title_image_height
            + (section_gap if title_image_height > 0.0 else 0.0)
        )
        if desired_height <= maximum_panel_height:
            break
        description_font_size -= 1.0
    description_line_height = description_font_size * 1.28
    fixed_height = (
        2.0 * padding
        + title_height
        + len(summary_lines) * summary_line_height
        + (section_gap if summary_lines else 0.0)
        + (section_gap if description_lines else 0.0)
        + title_image_height
        + (section_gap if title_image_height > 0.0 else 0.0)
    )
    maximum_description_lines = max(
        0,
        int(max(0.0, maximum_panel_height - fixed_height) // description_line_height),
    )
    if len(description_lines) > maximum_description_lines:
        description_lines = description_lines[:maximum_description_lines]
        if description_lines:
            description_lines[-1] = description_lines[-1].rstrip(" .") + "..."
    panel_height = min(
        maximum_panel_height,
        fixed_height + len(description_lines) * description_line_height,
    )
    panel = NSMakeRect(
        (width - panel_width) / 2.0,
        max(0.0, height * 0.90 - panel_height),
        panel_width,
        panel_height,
    )
    result.lockFocus()
    try:
        title_y = height * 0.90 - title_height
        intro_text_color = COLOR_NAMES["black"]
        intro_shadow_color = (1.0, 1.0, 1.0, 0.72)
        draw_shadowed_text(
            title or "Adventure",
            panel.origin.x + panel.size.width / 2.0,
            title_y,
            title_font,
            intro_text_color,
            shadow_color=intro_shadow_color,
        )
        cursor_y = title_y
        if summary_lines:
            cursor_y -= section_gap
        for line in summary_lines:
            cursor_y -= summary_line_height
            draw_shadowed_text(
                line,
                panel.origin.x + panel.size.width / 2.0,
                cursor_y,
                summary_font,
                intro_text_color,
                shadow_color=intro_shadow_color,
            )

        if description_lines:
            cursor_y -= section_gap
        centered_description = len(description_lines) < 5
        for line in description_lines:
            cursor_y -= description_line_height
            if centered_description:
                draw_shadowed_text(
                    line,
                    panel.origin.x + panel.size.width / 2.0,
                    cursor_y,
                    description_font,
                    intro_text_color,
                    shadow_color=intro_shadow_color,
                )
            else:
                draw_shadowed_text(
                    line,
                    panel.origin.x + padding,
                    cursor_y,
                    description_font,
                    intro_text_color,
                    alignment="left",
                    shadow_color=intro_shadow_color,
                )
        if title_image is not None and title_image_height > 0.0:
            cursor_y -= section_gap + title_image_height
            context = NSGraphicsContext.currentContext()
            context.saveGraphicsState()
            try:
                shadow = NSShadow.alloc().init()
                shadow.setShadowColor_(
                    NSColor.colorWithSRGBRed_green_blue_alpha_(
                        0.0,
                        0.0,
                        0.0,
                        0.62,
                    )
                )
                shadow.setShadowOffset_(
                    NSMakeSize(
                        max(4.0, width * 0.006),
                        -max(4.0, width * 0.006),
                    )
                )
                shadow.setShadowBlurRadius_(max(8.0, width * 0.012))
                shadow.set()
                title_image.drawInRect_fromRect_operation_fraction_(
                    NSMakeRect(
                        panel.origin.x + (panel.size.width - title_image_width) / 2.0,
                        cursor_y,
                        title_image_width,
                        title_image_height,
                    ),
                    NSMakeRect(
                        0.0,
                        0.0,
                        image_size_tuple(title_image)[0],
                        image_size_tuple(title_image)[1],
                    ),
                    NSCompositingOperationSourceOver,
                    1.0,
                )
            finally:
                context.restoreGraphicsState()
    finally:
        result.unlockFocus()
    return result


def draw_overview_overlay(
    overview_image,
    overview_metadata: dict,
    track_metadata: dict,
    date_text: Optional[str],
    config: Config,
    *,
    header_background: bool = True,
    show_caption: bool = True,
):
    """Highlight current-block routes in red, with inactive members in gray."""
    debug_print(config, "Drawing overview overlay with track endpoints and date")
    result = copy_image(overview_image)
    width, height = image_size_tuple(result)
    result.lockFocus()

    scene = scene_from_metadata(track_metadata, show_header=False)
    projected_segments: list[list[tuple[float, float]]] = []
    projected_hidden = []
    projected_counted = []
    for segment_index, segment in enumerate(scene.segments):
        projected = []
        for point in segment:
            try:
                pixel_x, pixel_y = coordinate_to_pixel(
                    point.latitude,
                    point.longitude,
                    overview_metadata,
                )
                projected.append(
                    scale_metadata_pixel_to_image(
                        pixel_x,
                        pixel_y,
                        overview_metadata,
                        result,
                    )
                )
            except Exception:
                continue
        if projected:
            projected_segments.append(projected)
            _kind, hidden = overlay_track_presentation(track_metadata, segment_index, scene.stage_kind)
            projected_hidden.append(hidden)
            projected_counted.append(overlay_track_counts(track_metadata, segment_index, scene.stage_kind))

    if scene.stage_kind != "media_stage":
        projected_segments = adaptive_overview_segments(projected_segments)

    highlighted_segments = []
    if scene.stage_kind == "media_stage":
        for segment_index, segment in enumerate(projected_segments):
            for pixel_x, pixel_y in segment:
                draw_marker_at(
                    pixel_x,
                    pixel_y,
                    height,
                    config.dot_color,
                    max(1, int(round(config.media_point_size / 2.0))),
                    COLOR_NAMES["white"],
                )
    else:
        # Paint inactive members first so coincident routes cannot cover the
        # current block's red highlight.
        draw_order = [index for index, hidden in enumerate(projected_hidden) if hidden]
        draw_order.extend(index for index, hidden in enumerate(projected_hidden) if not hidden)
        for segment_index in draw_order:
            segment = projected_segments[segment_index]
            if len(segment) < 2:
                continue
            hidden = projected_hidden[segment_index]
            if not hidden:
                highlighted_segments.append(segment)
            path = NSBezierPath.bezierPath()
            configure_round_stroke(path)
            if hidden or not projected_counted[segment_index]:
                path.setLineDash_count_phase_([5., 4.], 2, 0.)
            path.moveToPoint_((segment[0][0], height - segment[0][1]))
            for pixel_x, pixel_y in segment[1:]:
                path.lineToPoint_((pixel_x, height - pixel_y))
            ns_color(COLOR_NAMES["black"]).setStroke()
            path.setLineWidth_(max(5.0, width * 0.0055))
            path.stroke()
            route_color = (.67, .67, .67, 1.) if hidden else COLOR_NAMES["red"]
            ns_color(route_color).setStroke()
            path.setLineWidth_(max(3.0, width * 0.0035))
            path.stroke()

    start_point = track_metadata.get("start_point", track_metadata.get("first_point"))
    end_point = track_metadata.get("end_point", track_metadata.get("last_point"))
    if start_point is None and end_point is None:
        first_media_point = first_media_coordinate(track_metadata)
        if first_media_point is not None:
            start_point = {
                "latitude": first_media_point[0],
                "longitude": first_media_point[1],
            }
    point_pixels = []
    for point in (start_point or {}, end_point or {}):
        lat, lon = extract_coordinate_point(point)
        if lat is None or lon is None:
            debug_print(config, f"Skipping endpoint marker with unsupported point metadata: {point!r}")
            point_pixels.append(None)
            continue
        pixel_x, pixel_y = coordinate_to_pixel(lat, lon, overview_metadata)
        pixel_x, pixel_y = scale_metadata_pixel_to_image(pixel_x, pixel_y, overview_metadata, result)
        point_pixels.append((pixel_x, pixel_y))

    if scene.stage_kind == "media_stage" and point_pixels[0] is not None:
        diagonal_tangent = (math.sqrt(0.5), -math.sqrt(0.5))
        draw_open_arrow_at_marker(
            point_pixels[0][0],
            point_pixels[0][1],
            height,
            diagonal_tangent,
            config.dot_color,
            config.dot_size,
            config.arrow_length,
        )
    elif (direction := overview_route_direction(highlighted_segments)) is not None:
        direction_point, tangent = direction
        cue_length = max(18.0, min(42.0, width * 0.018))
        half_length = cue_length / 2.0
        draw_arrow_line(
            direction_point[0] - tangent[0] * half_length,
            direction_point[1] - tangent[1] * half_length,
            direction_point[0] + tangent[0] * half_length,
            direction_point[1] + tangent[1] * half_length,
            height,
            COLOR_NAMES["red"],
            max(1.5, width * 0.0015),
        )

    marker_pixels = point_pixels[:1] if scene.stage_kind == "media_stage" else point_pixels
    for point_pixel in marker_pixels:
        if point_pixel is None:
            continue
        draw_marker_at(
            point_pixel[0],
            point_pixel[1],
            height,
            config.dot_color,
            config.dot_size,
        )

    caption_lines = []
    track_name = track_display_title(
        track_metadata,
        getattr(config, "track_title_mode", "endpoint_places"),
        getattr(config, "track_name_prefix", ""),
    )
    track_duration = track_metadata.get("track_duration")
    if isinstance(track_name, str) and track_name.strip():
        caption = track_name.strip()
        formatted_duration = format_overview_duration(track_duration)
        if formatted_duration:
            caption = f"{caption} ({formatted_duration})"
        caption_lines.append(caption)
    if date_text:
        caption_lines.append(date_text)

    if show_caption and caption_lines:
        debug_print(config, f"Drawing overview caption lines: {caption_lines}")
        stage_header = overview_metadata.get("stage_header_box_fraction")
        if isinstance(stage_header, dict):
            try:
                header_bottom = height * float(stage_header["bottom"])
                header_height = height * float(stage_header["height"])
            except (KeyError, TypeError, ValueError):
                header_bottom = height * 0.88
                header_height = height * 0.12
        else:
            header_bottom = height * 0.88
            header_height = height * 0.12
        requested_font_size = float(config.font_size)
        provisional_outline = max(1.0, requested_font_size / 12.0)
        padding = max(provisional_outline + 2.0, header_height * 0.06)
        usable_height = max(1.0, header_height - 2.0 * padding)
        font_size = max(
            8.0,
            min(
                requested_font_size,
                usable_height / (len(caption_lines) + 0.25),
            ),
        )
        font = NSFont.fontWithName_size_("Arial Bold", font_size) or NSFont.boldSystemFontOfSize_(font_size)
        outline_width = max(1.0, font_size / 12.0)
        padding = max(outline_width + 2.0, header_height * 0.06)
        usable_height = max(1.0, header_height - 2.0 * padding)
        line_height = usable_height / len(caption_lines)
        if header_background:
            NSColor.colorWithSRGBRed_green_blue_alpha_(0.0, 0.0, 0.0, 0.62).setFill()
            NSBezierPath.fillRect_(
                NSMakeRect(0.0, header_bottom, width, header_height)
            )
        for index, line in enumerate(caption_lines):
            text_size = NSString.stringWithString_(line).sizeWithAttributes_(
                {NSFontAttributeName: font}
            )
            row_bottom = (
                header_bottom
                + padding
                + (len(caption_lines) - index - 1) * line_height
            )
            text_y = row_bottom + max(0.0, (line_height - text_size.height) / 2.0)
            draw_outlined_text(
                line,
                width / 2.0,
                text_y,
                font,
                config.font_color,
                COLOR_NAMES["black"],
                outline_width,
            )

    result.unlockFocus()
    debug_print(config, "Finished overview overlay drawing")
    return result


def draw_dynamic_map_overlay(
    image,
    metadata: Optional[dict],
    config: Config,
    *,
    show_header: Optional[bool] = None,
    reserve_place_row: bool = False,
    omit_track_date: bool = False,
    relation_title: Optional[str] = None,
    omit_media_date: bool = False,
):
    """Compose route/media geometry and headers for a background-only map."""
    if image is None or not map_uses_dynamic_overlays(metadata):
        return image
    scene = scene_from_metadata(
        metadata,
        gpx_mode=config.gpx_overlay_mode,
        media_mode=config.media_overlay_mode,
        show_header=(
            config.dynamic_map_header
            if show_header is None
            else bool(show_header)
        ),
    )
    result = copy_image(image)
    width, height = image_size_tuple(result)
    projected_segments = []
    for index, segment in enumerate(scene.segments):
        projected = []
        for point in segment:
            try:
                pixel_x, pixel_y = coordinate_to_pixel(point.latitude, point.longitude, metadata)
                pixel_x, pixel_y = scale_metadata_pixel_to_image(pixel_x, pixel_y, metadata, result)
            except Exception:
                continue
            projected.append((pixel_x, pixel_y))
        if projected:
            if scene.stage_kind == "overview" or metadata.get("stage_plan_version"):
                projected = simplify_display_path(projected)
            projected_segments.append((index, projected))

    result.lockFocus()
    try:
        if scene.mode in {"line", "interpolated"}:
            for index, segment in projected_segments:
                excluded = metadata.get("overlay_excluded_tracks", [])
                if index < len(excluded) and excluded[index]:
                    continue
                kind, hidden = overlay_track_presentation(metadata, index, scene.stage_kind)
                route_color = config.media_point_color if scene.stage_kind == "media_stage" else type_route_color(kind, config.track_type_colors)
                if len(segment) < 2:
                    continue
                path = NSBezierPath.bezierPath()
                configure_round_stroke(path)
                if hidden:
                    route_color = (.67, .67, .67, 1.)
                if hidden or not overlay_track_counts(metadata, index, scene.stage_kind):
                    path.setLineDash_count_phase_([5., 4.], 2, 0.)
                path.moveToPoint_((segment[0][0], height - segment[0][1]))
                for pixel_x, pixel_y in segment[1:]:
                    path.lineToPoint_((pixel_x, height - pixel_y))
                ns_color(COLOR_NAMES["black"]).setStroke()
                path.setLineWidth_(max(1.0, config.route_width + 2.0))
                path.stroke()
                ns_color(route_color).setStroke()
                path.setLineWidth_(max(0.5, config.route_width))
                path.stroke()

        if scene.stage_kind == "media_stage" and scene.mode in {"dots", "interpolated"}:
            for _index, segment in projected_segments:
                for pixel_x, pixel_y in segment:
                    draw_marker_at(
                        pixel_x,
                        pixel_y,
                        height,
                        config.media_point_color,
                        max(1.0, config.media_point_size / 2.0),
                        COLOR_NAMES["white"],
                    )
        elif scene.mode == "line" and config.endpoint_size > 0 and scene.stage_kind == "gpx_track":
            points = [point for _index, segment in projected_segments for point in segment]
            if points:
                for pixel_x, pixel_y in (points[0], points[-1]):
                    draw_marker_at(
                        pixel_x,
                        pixel_y,
                        height,
                        config.endpoint_color,
                        max(1.0, config.endpoint_size / 2.0),
                        config.route_color,
                    )

        if scene.stage_kind == "overview" and scene.mode == "line" and isinstance(metadata, dict):
            map_font_size = max(8.0, 14.0 * float(config.map_header_font_factor))
            label_font = NSFont.boldSystemFontOfSize_(max(8.0, map_font_size * 0.55))
            for item in metadata.get("overview_dynamic_labels", []):
                if not isinstance(item, dict) or not str(item.get("text") or "").strip():
                    continue
                try:
                    pixel_x, pixel_y = coordinate_to_pixel(float(item["lat"]), float(item["lon"]), metadata)
                    pixel_x, pixel_y = scale_metadata_pixel_to_image(pixel_x, pixel_y, metadata, result)
                except (KeyError, TypeError, ValueError):
                    continue
                draw_shadowed_text(
                    str(item["text"]),
                    pixel_x,
                    height - pixel_y,
                    label_font,
                    config.map_header_color,
                    "center",
                )

        header_lines = (
            dynamic_stage_header_lines(
                metadata,
                config,
                relation_title=relation_title,
                clock_visible=(
                    omit_track_date
                    if scene.stage_kind == "gpx_track"
                    else omit_media_date
                ),
            )
            if scene.header_lines
            else ()
        )
        if header_lines:
            title_box = (
                metadata.get("overview_title_box_fraction")
                if scene.stage_kind == "overview" and isinstance(metadata, dict)
                else None
            )
            if isinstance(title_box, dict):
                try:
                    header_bottom = height * float(title_box["bottom"])
                    header_height = height * float(title_box["height"])
                except (KeyError, TypeError, ValueError):
                    header_bottom, header_height = height * 0.88, height * 0.12
            else:
                axes = metadata.get("axes_box_fraction") if isinstance(metadata, dict) else None
                try:
                    header_bottom = height * (float(axes["bottom"]) + float(axes["height"]))
                except (KeyError, TypeError, ValueError):
                    header_bottom = height * 0.88
                header_height = max(1.0, height - header_bottom)
            line_count = max(1, len(header_lines))
            row_count = (
                line_count + 1
                if reserve_place_row and scene.stage_kind != "overview"
                else line_count
            )
            requested_font_size = max(9.0, 14.0 * float(config.map_header_font_factor))
            shadow_margin = max(2.0, requested_font_size / 10.0)
            header_padding = max(shadow_margin, header_height * 0.055)
            usable_height = max(1.0, header_height - 2.0 * header_padding)
            font_size = max(
                8.0,
                min(requested_font_size, usable_height / (row_count + 0.35)),
            )
            line_height = usable_height / row_count
            header_top = header_bottom + header_height - header_padding
            for index, line in enumerate(header_lines):
                font = NSFont.boldSystemFontOfSize_(font_size if index == 0 else max(8.0, font_size * 0.82))
                text_size = NSString.stringWithString_(line).sizeWithAttributes_({NSFontAttributeName: font})
                baseline = (
                    header_top
                    - (index + 1) * line_height
                    + max(0.0, (line_height - text_size.height) / 2.0)
                )
                draw_shadowed_text(
                    line,
                    width / 2.0,
                    baseline,
                    font,
                    config.map_header_color,
                    "center",
                )
    finally:
        result.unlockFocus()
    return result


def first_media_coordinate(metadata: object) -> Optional[tuple[float, float]]:
    """Return the first stored media coordinate for a media-only stage."""
    scene = scene_from_metadata(metadata, show_header=False)
    if scene.stage_kind != "media_stage":
        return None
    for point in scene.points:
        return point.latitude, point.longitude
    return None


def draw_relation_title_on_image(
    image,
    metadata: Optional[dict],
    relation_title: Optional[str],
    config: Config,
):
    """Draw the fixed adjacent-day title over a track map copy."""
    if not relation_title:
        return image
    result = copy_image(image)
    width, height = image_size_tuple(result)
    result.lockFocus()
    try:
        title_x, title_y, title_width, title_height = relation_title_band(
            (0.0, 0.0, width, height),
            metadata,
        )
        font_size = max(6.0, min(float(config.font_size) * 1.05, title_height * 0.62))
        font = caption_font(CaptionFontState(font_size, config.font_style, config.font_family))
        title_size = NSString.stringWithString_(relation_title).sizeWithAttributes_(
            {NSFontAttributeName: font}
        )
        draw_shadowed_text(
            relation_title,
            title_x + title_width / 2.0,
            title_y + max(0.0, (title_height - title_size.height) / 2.0),
            font,
            config.font_color,
            "center",
        )
    finally:
        result.unlockFocus()
    return result


def draw_time_lapse_overview_media(
    overview_image,
    overview_metadata: dict,
    track_metadata: dict,
    route_points: list[dict],
    date_text: Optional[str],
    config: Config,
):
    """Render the current stage route into an overview used as framed media."""
    del route_points
    return draw_overview_overlay(
        overview_image,
        overview_metadata,
        track_metadata,
        date_text,
        config,
        header_background=False,
        show_caption=False,
    )


def resolve_photo_from_json(base_dir: Path, json_path: Path) -> tuple[Path, dict]:
    """Resolve a photo sidecar JSON file to its image path and metadata."""
    metadata = read_photo_metadata(json_path)
    photo_path_value = metadata.get("photo_path")
    if isinstance(photo_path_value, str) and photo_path_value.strip():
        photo_path = resolve_path(base_dir, photo_path_value.strip())
    elif isinstance(metadata.get("source_filename"), str) and metadata["source_filename"].strip():
        photo_path = resolve_path(base_dir, metadata["source_filename"].strip())
    else:
        raise ValueError(f"photo sidecar JSON does not contain photo_path/source_filename: {json_path}")
    return photo_path, metadata


def build_photo_info_text(photo_path: Path, metadata_path: Optional[Path], metadata: dict, entry: PhotoListEntry) -> str:
    """Build one inspection overlay text block for a photo."""
    lines = [
        f"Media file: {photo_path.name}",
        f"Media path: {photo_path}",
    ]
    if metadata_path is not None:
        lines.append(f"JSON file: {metadata_path}")
    if entry.time_text:
        lines.append(f"Playlist time: {entry.time_text}")
    if entry.latitude is not None and entry.longitude is not None:
        lines.append(f"Playlist GPS: {entry.latitude:.6f}, {entry.longitude:.6f}")
    if entry.place:
        lines.append(f"Playlist place: {entry.place}")
    lines.append("")
    if metadata:
        lines.append("JSON metadata:")
        lines.extend(json.dumps(metadata, indent=2, sort_keys=True, ensure_ascii=False).splitlines())
    else:
        lines.append("JSON metadata: unavailable")
    return "\n".join(lines)


def try_read_plot_metadata(path: Path) -> Optional[dict]:
    """Read plot metadata if present, otherwise warn and continue."""
    if not path.is_file():
        warn_message(f"plot metadata file not found: {path}")
        return None
    try:
        return read_plot_metadata(path)
    except Exception as exc:
        warn_message(f"failed to read plot metadata {path}: {exc}")
        return None


def overview_hidden_track_policy(metadata, rows, include_hidden=False):
    """Filter real hidden routes without confusing block-gray presentation."""
    if not isinstance(metadata, dict) or not rows:
        return metadata
    current = {track_identity(row): row for row in rows}
    identities = metadata.get("overlay_track_internal_ids")
    owners = metadata.get("tracks") or rows
    if not identities:
        identities = [track_identity(row) for row in owners
                      for _ in range(int(current.get(track_identity(row), row).get("segment_count", 1)))]
    hidden = {identity for identity, row in current.items() if row.get("hidden")}
    excluded = set() if include_hidden else hidden
    result = {**metadata, "overlay_excluded_tracks": [identity in excluded for identity in identities],
              "overlay_hidden_tracks": [identity in hidden for identity in identities],
              "overlay_count_tracks": [current.get(identity, {}).get("count", True) for identity in identities]}
    labels = metadata.get("overview_dynamic_labels")
    if isinstance(labels, list):
        result["overview_dynamic_labels"] = [label for index, label in enumerate(labels)
            if (label.get("internal_id", track_identity(owners[index]) if index < len(owners) else 0)) not in excluded]
    return result


def load_shared_stage_members(metadata, directory, current_rows=(), *, include_hidden=None):
    """Load verified per-track payloads while retaining one shared map geometry."""
    combined = dict(metadata)
    included = set(metadata.get("stage_included_member_ids", []))
    if not included:
        raise RuntimeError("Shared stage map has no valid member ownership; prepare its maps again")
    members = {}
    current = {track_identity(row): row for row in current_rows}
    profile_segments, map_segments, profile_members = [], [], []
    distance = 0.
    source_members = metadata.get("stage_members", [])
    ordered_members = sorted(enumerate(source_members), key=lambda item:
        (current.get(track_identity(item[1]), item[1]).get("source_table_position", item[0]), item[0]))
    for _position, row in ordered_members:
        updated_row = current.get(track_identity(row))
        if include_hidden is not None and updated_row is not None:
            if updated_row.get("hidden") and not include_hidden:
                continue
        elif track_identity(row) not in included:
            continue
        if updated_row and row.get("track_geometry_fingerprint") != updated_row.get("track_geometry_fingerprint"):
            raise RuntimeError("Shared stage map has outdated route geometry; prepare its maps again")
        row = {**row, **current.get(track_identity(row), {})}
        identity = track_identity(row)
        path = Path(str(row.get("track_data_sidecar") or ""))
        if not path.is_absolute():
            path = directory / path
        data = try_read_plot_metadata(path)
        if (not isinstance(data, dict) or not row.get("track_data_fingerprint")
                or data.get("track_data_fingerprint") != row["track_data_fingerprint"]):
            raise RuntimeError(f"Stage member {row.get('track_id') or identity} needs current derived track data")
        member = {**data, **row, "track_length_km": row.get("length_km", row.get("laenge_km", 0)),
                  "track_duration": row.get("dauer", ""), "member_distance_offset_km": distance}
        points = timed_points_from_metadata(member)
        segments, profiles = {}, {}
        for point in points:
            index = point.get("segment_index", 0)
            segments.setdefault(index, []).append([point["lat"], point["lon"]])
            if point.get("elevation_m") is not None:
                profiles.setdefault(index, []).append({
                    "cumulative_distance_km": distance + float(point.get("cumulative_distance_km") or 0),
                    "elevation_m": point["elevation_m"]})
        member["track_segments"] = list(segments.values())
        member["track_points"] = [point for segment in segments.values() for point in segment]
        members[identity] = member
        map_segments.extend(segments.values())
        profile_segments.extend(profiles.values())
        profile_members.extend([identity] * len(profiles))
        distance += float(member.get("track_length_km") or 0)
    combined["stage_member_data"] = members
    combined["track_segments"] = map_segments
    combined["track_points"] = [point for segment in map_segments for point in segment]
    combined["processed_track_segments"] = profile_segments
    combined["profile_member_ids"] = profile_members
    if set(members) != included or not metadata.get("overlay_geometry"):
        from map_overlay import json_overlay_geometry

        map_order = list(dict.fromkeys((*metadata.get("overlay_track_internal_ids", ()), *members)))
        combined["overlay_track_internal_ids"] = [identity for identity in map_order if identity in members
                                                  for _ in members[identity]["track_segments"]]
        combined["overlay_geometry"] = json_overlay_geometry(
            (segment for identity in map_order if identity in members for segment in members[identity]["track_segments"]),
            geometry_kind="gpx_track",
        )
    from slideshow_stages import stage_statistics
    combined["stage_statistics"] = stage_statistics([
        {**row, **current.get(track_identity(row), {})} for row in metadata.get("stage_members", [])])
    overlay_ids = combined.get("overlay_track_internal_ids", [])
    combined["overlay_track_types"] = [members.get(identity, {}).get("track_type", "unassigned") for identity in overlay_ids]
    combined["overlay_hidden_tracks"] = [bool(members.get(identity, {}).get("hidden")) for identity in overlay_ids]
    combined["overlay_count_tracks"] = [members.get(identity, {}).get("count", True) for identity in overlay_ids]
    return combined


def active_stage_member(metadata, identity):
    """Switch header/marker context, never replace the stage's map geometry."""
    if not metadata or metadata.get("active_member_id") == identity:
        return metadata
    member = metadata.get("stage_member_data", {}).get(identity)
    if not member:
        return metadata
    updated = dict(metadata)
    for key in ("track_name", "track_type", "hidden", "count", "stage_number", "track_id", "internal_id",
                "display_track_number", "track_endpoint_places", "running_speed", "start_time", "end_time",
                "has_absolute_time", "start_point", "end_point"):
        if key in member:
            updated[key] = member[key]
        elif key == "track_endpoint_places":
            updated.pop(key, None)
    updated["active_member_id"] = identity
    updated["track_start_time"] = member.get("start_time")
    updated["track_end_time"] = member.get("end_time")
    stats = metadata.get("stage_statistics", {})
    updated["track_length_km"] = float(stats.get("track_length_km") or 0)
    duration = float(stats.get("duration_seconds") or 0)
    updated["track_duration"] = f"{int(duration // 3600)}:{int(duration % 3600 // 60):02d}"
    for key in ("ascent_m", "descent_m"):
        updated[key] = stats.get(key)
    return updated


def shared_stage_block_metadata(metadata, lines, map_index, end_index):
    """Compile monotonic block fractions while retaining each real track clock."""
    if not isinstance(metadata, dict) or not metadata.get("stage_member_data"):
        return metadata
    contexts = [(index, parse_track_context(lines[index])) for index in range(map_index + 1, end_index)]
    contexts = [(index, context) for index, context in contexts if context is not None]
    if not contexts:
        # A singleton background annotated by preparation can still be used by
        # an unchanged legacy control file, with its original one-track clock.
        identity = next(iter(metadata["stage_member_data"]), None)
        if identity is None:
            return metadata
        member = metadata["stage_member_data"][identity]
        return active_stage_member({**metadata, "timed_track_points": member.get("timed_track_points", [])}, identity)
    member_data = metadata["stage_member_data"]
    routes = [(index, context[0]) for index, context in contexts
              if context[1] == "route" and context[0] in member_data]
    weights, route_points = [], []
    for index, identity in routes:
        member = member_data[identity]
        points = timed_points_from_metadata(member)
        elapsed = (points[-1]["time"] - points[0]["time"]).total_seconds() if len(points) >= 2 else 0
        weights.append(max(elapsed, float(member.get("track_length_km") or 0) / 3.5 * 3600 if elapsed <= 0 else 0, 1))
        route_points.append(points)
    total = sum(weights) or 1.
    already = {context[0] for line in lines[:map_index]
               if (context := parse_track_context(line)) is not None and context[1] == "route"}
    stage_distance = sum(float(member.get("track_length_km") or 0) for identity, member in member_data.items()
                         if identity in already and track_contributes(member))
    timeline, spans, endpoints, preceding_endpoints = [], {}, {}, {}
    start_fraction = block_distance = 0.
    for piece, ((context_row, identity), points, weight) in enumerate(zip(routes, route_points, weights)):
        end_fraction = start_fraction + weight / total
        elapsed = (points[-1]["time"] - points[0]["time"]).total_seconds() if len(points) > 1 else 0
        member = member_data[identity]
        preceding_endpoints[identity] = timeline[-1] if timeline else None
        first_point_index = len(timeline)
        for point_index, point in enumerate(points):
            local = ((point["time"] - points[0]["time"]).total_seconds() / elapsed if elapsed > 0
                     else point_index / max(1, len(points) - 1))
            timeline.append({**point, "member_id": identity,
                             "segment_index": piece * 1_000_000 + point.get("segment_index", 0),
                             "block_fraction": start_fraction + local * (end_fraction - start_fraction),
                             "block_distance_km": block_distance + float(point.get("cumulative_distance_km") or 0),
                             "profile_distance_km": float(member.get("member_distance_offset_km") or 0) + float(point.get("cumulative_distance_km") or 0),
                             "journey_distance_km": stage_distance + (float(point.get("cumulative_distance_km") or 0)
                                 if track_contributes(member) else 0)})
        spans[identity] = (start_fraction, end_fraction, points, timeline[first_point_index:])
        if len(timeline) > first_point_index:
            endpoints[identity] = (timeline[first_point_index], timeline[-1])
        if track_contributes(member):
            stage_distance += float(member.get("track_length_km") or 0)
        block_distance += float(member.get("track_length_km") or 0)
        start_fraction = end_fraction
    result = {**metadata, "block_timeline_points": timeline, "block_member_spans": spans,
              "block_member_endpoints": endpoints, "block_preceding_endpoints": preceding_endpoints,
              "block_maximum_running_speed_kmh": max((safe_float(point.get("running_speed_kmh")) or 0. for point in timeline), default=0.),
              "active_member_id": None,
              "block_stage_prior_distance_km": sum(float(member.get("track_length_km") or 0)
                  for identity, member in member_data.items() if identity in already and track_contributes(member)),
              "block_member_ids": tuple(identity for _index, identity in routes),
              "block_contexts": tuple(contexts)}
    active = set(result["block_member_ids"])
    actual_hidden = {identity for identity, member in member_data.items() if member.get("hidden")}
    result["overlay_hidden_tracks"] = [identity not in active or identity in actual_hidden
                                       for identity in metadata.get("overlay_track_internal_ids", [])]
    result["overlay_count_tracks"] = [member_data.get(identity, {}).get("count", True)
                                      for identity in metadata.get("overlay_track_internal_ids", [])]
    result["profile_track_types"] = [member_data[identity].get("track_type", "unassigned")
                                     for identity in metadata.get("profile_member_ids", [])]
    result["profile_hidden_tracks"] = [identity not in active or identity in actual_hidden
                                       for identity in metadata.get("profile_member_ids", [])]
    result["profile_count_tracks"] = [member_data[identity].get("count", True)
                                      for identity in metadata.get("profile_member_ids", [])]
    return active_stage_member(result, contexts[0][1][0])


def track_start_in_stage(metadata, lines, map_index, end_index, request):
    """Resolve an exact walker time using the already prepared member timeline."""
    request = normalize_track_start(request)
    identity = request["internal_id"]
    spans = (metadata or {}).get("block_member_spans", {})
    if spans:
        if identity not in spans:
            raise ValueError("The selected track is not part of this slideshow block.")
        start, end, points, _decorated = spans[identity]
        row = next(index + 1 for index, context in metadata["block_contexts"] if context == (identity, "route"))
    else:
        start, end, points, row = 0., 1., timed_points_from_metadata(metadata), map_index + 1
    when = parse_iso_datetime(request["timestamp"]) if request["timestamp"] else None
    fraction = 0.
    if when is not None and len(points) >= 2 and any(point.get("has_absolute_time") for point in points):
        first = points[0]["time"].astimezone(UTC)
        elapsed = (points[-1]["time"].astimezone(UTC) - first).total_seconds()
        fraction = max(0., min(1., (when.astimezone(UTC) - first).total_seconds() / elapsed)) if elapsed > 0 else 0.
    return {"member_id": identity, "fraction": start + fraction * (end - start),
            "row_index": min(row, end_index), "timestamp": when}


def combined_stage_metadata(
    track_path: Path,
    summary_row: object,
    summary_path: Optional[Path],
    *,
    include_hidden=None,
) -> Optional[dict]:
    """Load map metadata and its map-independent derived track payload."""
    metadata = try_read_plot_metadata(track_path.with_suffix(".json"))
    row = summary_row if isinstance(summary_row, dict) else None
    if isinstance(metadata, dict) and metadata.get("stage_plan_version"):
        return load_shared_stage_members(metadata, track_path.parent,
                                         row.get("_stage_tracks", ()) if row else (), include_hidden=include_hidden)
    if row is not None:
        metadata = dict(metadata or {})
        for key in ("ascent_m", "descent_m", "track_extent_mercator", "track_type", "hidden", "count", "stage_number", "track_id", "internal_id", "display_track_number"):
            if key in row:
                metadata[key] = row[key]
    relative = row.get("track_data_sidecar") if row is not None else None
    if not isinstance(relative, str) or summary_path is None:
        return metadata
    derived_path = Path(relative).expanduser()
    if not derived_path.is_absolute():
        derived_path = summary_path.parent / derived_path
    derived = try_read_plot_metadata(derived_path)
    if not isinstance(derived, dict):
        return metadata
    expected = str(row.get("track_fingerprint") or "")
    if expected and str(derived.get("track_fingerprint") or "") != expected:
        return metadata
    combined = dict(metadata or {})
    for key in (
        "timed_track_points",
        "running_speed",
        "processed_track_segments",
        "track_points",
        "track_segments",
        "timing_status",
        "has_absolute_time",
        "gpx_processing",
        "track_endpoint_places",
        "track_extent_mercator",
    ):
        if key in derived:
            combined[key] = derived[key]
    combined["track_fingerprint"] = derived.get("track_fingerprint")
    timed_points = combined.get("timed_track_points")
    if isinstance(timed_points, list):
        segments: dict[int, list] = {}
        profiles: dict[int, list] = {}
        for point in timed_points:
            if not isinstance(point, dict):
                continue
            try:
                segment_index = int(point.get("segment_index", 0) or 0)
                latitude = float(point["lat"])
                longitude = float(point["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            segments.setdefault(segment_index, []).append([latitude, longitude])
            if point.get("elevation_m") is not None:
                profiles.setdefault(segment_index, []).append(
                    {
                        "cumulative_distance_km": point.get(
                            "cumulative_distance_km", 0.0
                        ),
                        "elevation_m": point.get("elevation_m"),
                    }
                )
        combined["track_segments"] = list(segments.values())
        combined["track_points"] = [
            point for segment in segments.values() for point in segment
        ]
        combined["processed_track_segments"] = list(profiles.values())
    if not isinstance(combined.get("track_extent_mercator"), dict):
        scene = scene_from_metadata(combined, show_header=False)
        projected = [
            lonlat_to_web_mercator(point.longitude, point.latitude)
            for segment in scene.segments
            for point in segment
        ]
        if projected:
            combined["track_extent_mercator"] = {
                "min_x": min(point[0] for point in projected),
                "max_x": max(point[0] for point in projected),
                "min_y": min(point[1] for point in projected),
                "max_y": max(point[1] for point in projected),
            }
    return combined


def try_read_photo_metadata(path: Path, media_path: Optional[Path] = None) -> Optional[dict]:
    """Read photo metadata if present, otherwise warn and continue."""
    if not path.is_file():
        warn_message(f"photo metadata file not found: {path}")
        return None
    try:
        metadata = read_photo_metadata(path)
    except Exception as exc:
        warn_message(f"failed to read photo metadata {path}: {exc}")
        return None
    if media_path is not None and not media_sidecar_matches_media(metadata, media_path):
        warn_message(f"ignoring sidecar with a different media owner: {path}")
        return None
    return metadata


def debug_print(config: Config, message: str) -> None:
    """Print one debug line when debugging is enabled."""
    if config.debug:
        print(f"[GPSTrackShow] {message}", flush=True)


def debug_exception(config: Optional[Config], context: str, exc: BaseException) -> None:
    """Print one exception with traceback."""
    prefix = "[GPSTrackShow]"
    print(f"{prefix} ERROR in {context}: {exc}", file=sys.stderr, flush=True)
    traceback.print_exc()
    if config is not None and config.debug:
        print(f"{prefix} Traceback above came from {context}", file=sys.stderr, flush=True)


def warn_message(message: str) -> None:
    """Print one warning line."""
    print(f"[GPSTrackShow] WARNING: {message}", file=sys.stderr, flush=True)


def format_memory_size(byte_count: Optional[int]) -> str:
    """Format a byte count for the on-screen memory monitor."""
    if byte_count is None or byte_count < 0:
        return "unavailable"
    return f"{byte_count / GIBIBYTE:.2f} GB"


def physical_memory_bytes() -> Optional[int]:
    """Return installed physical memory when the platform exposes it."""
    try:
        page_size = int(os.sysconf("SC_PAGE_SIZE"))
        page_count = int(os.sysconf("SC_PHYS_PAGES"))
    except (AttributeError, OSError, ValueError):
        return None
    total = page_size * page_count
    return total if total > 0 else None


def memory_watchdog_limits() -> tuple[int, int]:
    """Return warning and stop thresholds, scaled to the current Mac."""
    total = physical_memory_bytes() or 16 * GIBIBYTE
    warning = int(min(3.0 * GIBIBYTE, max(1.5 * GIBIBYTE, total * 0.18)))
    critical = int(min(4.0 * GIBIBYTE, max(2.5 * GIBIBYTE, total * 0.25)))
    return min(warning, critical - 256 * 1024**2), critical


def current_process_resident_bytes() -> Optional[int]:
    """Return current RSS, with a conservative peak-RSS fallback."""
    try:
        if not external_runtime_tool_allowed("ps"):
            raise OSError("external process inspection is disabled")
        result = subprocess.run(
            ["/bin/ps", "-o", "rss=", "-p", str(os.getpid())],
            capture_output=True,
            text=True,
            check=False,
            timeout=1.0,
        )
        text = result.stdout.strip()
        kibibytes = int(text.split()[0])
        return kibibytes * 1024 if kibibytes >= 0 else None
    except (OSError, ValueError, subprocess.SubprocessError, IndexError):
        # Sandboxed or managed launches can deny ps.  Darwin's ru_maxrss is in
        # bytes and provides a safe high-water mark for the emergency cutoff.
        try:
            peak_rss = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        except (AttributeError, OSError, ValueError):
            return None
        if peak_rss < 0:
            return None
        return peak_rss if sys.platform == "darwin" else peak_rss * 1024


def create_debug_test_image(width: float = 1200.0, height: float = 800.0):
    """Create a generated startup test image."""
    image = NSImage.alloc().initWithSize_(NSMakeSize(width, height))
    image.lockFocus()

    ns_color(COLOR_NAMES["blue"]).setFill()
    NSBezierPath.fillRect_(NSMakeRect(0, 0, width, height))

    ns_color(COLOR_NAMES["yellow"]).setFill()
    NSBezierPath.fillRect_(NSMakeRect(0, height * 0.65, width, height * 0.35))

    ns_color(COLOR_NAMES["red"]).setStroke()
    diagonal_a = NSBezierPath.bezierPath()
    diagonal_a.moveToPoint_((0.0, 0.0))
    diagonal_a.lineToPoint_((width, height))
    diagonal_a.setLineWidth_(8.0)
    diagonal_a.stroke()

    ns_color(COLOR_NAMES["white"]).setStroke()
    diagonal_b = NSBezierPath.bezierPath()
    diagonal_b.moveToPoint_((0.0, height))
    diagonal_b.lineToPoint_((width, 0.0))
    diagonal_b.setLineWidth_(8.0)
    diagonal_b.stroke()

    outer = NSBezierPath.bezierPathWithRect_(NSMakeRect(30.0, 30.0, width - 60.0, height - 60.0))
    ns_color(COLOR_NAMES["black"]).setStroke()
    outer.setLineWidth_(10.0)
    outer.stroke()

    font_big = NSFont.boldSystemFontOfSize_(48.0)
    font_small = NSFont.systemFontOfSize_(28.0)
    big_attrs = {
        NSFontAttributeName: font_big,
        NSForegroundColorAttributeName: ns_color(COLOR_NAMES["black"]),
    }
    small_attrs = {
        NSFontAttributeName: font_small,
        NSForegroundColorAttributeName: ns_color(COLOR_NAMES["white"]),
    }

    title = NSString.stringWithString_("GPSTrackShow Debug")
    subtitle = NSString.stringWithString_("If you can read this, Cocoa image rendering works.")
    title_size = title.sizeWithAttributes_(big_attrs)
    subtitle_size = subtitle.sizeWithAttributes_(small_attrs)
    title.drawInRect_withAttributes_(
        NSMakeRect((width - title_size.width) / 2.0, height * 0.52, title_size.width, title_size.height),
        big_attrs,
    )
    subtitle.drawInRect_withAttributes_(
        NSMakeRect((width - subtitle_size.width) / 2.0, height * 0.42, subtitle_size.width, subtitle_size.height),
        small_attrs,
    )

    image.unlockFocus()
    return image


if APPKIT_AVAILABLE:

    class TimerTarget(NSObject):
        """Objective-C bridge target for one-shot NSTimer callbacks."""

        def initWithCallback_owner_token_(self, callback: Callable[[], None], owner, token: int):  # type: ignore[override]
            self = objc.super(TimerTarget, self).init()
            if self is None:
                return None
            self.callback = callback
            self.owner = owner
            self.token = token
            self.debug_config = None
            self.debug_context = getattr(callback, "__name__", repr(callback))
            return self

        def fire_(self, _timer) -> None:
            callback = self.callback
            self.callback = None
            try:
                if callback is not None:
                    callback()
            except BaseException as exc:  # pragma: no cover - GUI callback path
                debug_exception(self.debug_config, self.debug_context, exc)
                raise
            finally:
                owner = self.owner
                self.owner = None
                if owner is not None:
                    owner._release_timer_handle(self.token)


    class GPSTrackShowWindowDelegate(NSObject):
        """Window delegate for resize and close events."""

        def initWithController_role_(self, controller, role):  # type: ignore[override]
            self = objc.super(GPSTrackShowWindowDelegate, self).init()
            if self is None:
                return None
            self.controller = controller
            self.role = str(role)
            return self

        def windowWillClose_(self, notification) -> None:
            self.controller.window_will_close(notification.object(), self.role)

        def windowDidEnterFullScreen_(self, _notification) -> None:
            self.controller.window_did_enter_fullscreen(self.role)

        def windowDidExitFullScreen_(self, _notification) -> None:
            self.controller.window_did_exit_fullscreen(self.role)

        def windowDidResize_(self, _notification) -> None:
            self.controller.window_did_resize(self.role)


    class ScheduledCallback:
        """Small wrapper around NSTimer so callbacks can be cancelled."""

        def __init__(self, timer, target, owner, token: int):
            self.timer = timer
            self.target = target
            self.owner = owner
            self.token = token

        def cancel(self) -> None:
            if self.timer is not None:
                self.timer.invalidate()
            if self.owner is not None:
                self.owner._release_timer_handle(self.token)
            else:
                self.dispose()

        def dispose(self) -> None:
            """Drop Objective-C and Python callback references after a timer ends."""
            self.timer = None
            self.target = None
            self.owner = None


class CocoaImagePresenter:
    """Layered NSImageView presenter with transitions."""

    def __init__(self, host_view, background_color, schedule_callback, collage_size_min: float = 0.33, collage_size_max: float = 0.66, collage_max_images: int = 9, transition_duration_ms: int = TRANSITION_MS):
        self.host_view = host_view
        self.background_color = background_color
        self.schedule_callback = schedule_callback
        self.collage_size_min = collage_size_min
        self.collage_size_max = collage_size_max
        self.collage_max_images = collage_max_images
        self.transition_duration_ms = max(0, int(transition_duration_ms))
        self.pending_handles = []
        self.current_image = None
        self.help_visible = False
        self.clock_time: Optional[tuple[int, int]] = None
        self.clock_date_text: Optional[str] = None
        self.running_speed_kmh: Optional[float] = None
        self.speedometer_maximum_kmh: Optional[float] = None
        self.speedometer_visible = False
        self.weather_snapshot: Optional[dict] = None
        self.weather_visible = False
        self.weather_primary = "temperature"
        self.weather_secondary = "none"
        self.weather_condition_icon = True
        self.header_metadata: Optional[dict] = None
        self.header_lines: tuple[str, ...] = ()
        self.header_metrics: tuple[str, ...] = ()
        self.header_visible = False
        self.header_font_size = 30.0
        self.header_font_color = COLOR_NAMES["white"]
        self.header_shadow_color = COLOR_NAMES["black"]
        self.header_font_family = "System"
        self.header_font_style = "bold"
        self.header_font_factor = 2.2
        self.header_background_style = "black"
        self.header_reference_image = None
        self.header_reference_fills_frame = False
        self.header_reference_is_map = False
        self.header_reference_metadata = None
        self.header_components = {}
        self.header_place_variants = ()
        self.place_visible = False
        self.place_text: Optional[str] = None
        self.info_visible = False
        self.info_text: Optional[str] = None
        self.status_visible = False
        self.status_text: Optional[str] = None
        self.memory_visible = False
        self.memory_text: Optional[str] = None
        self.memory_warning = False
        self.quad_index = 0
        self.collage_slot_index = 0
        self.collage_count = 0
        self.layout_canvas = None
        self.layout_mode: Optional[Transition] = None
        self.last_media_rect = None
        self.caption_directive = None
        self.caption_font_state = None
        self.video_view = None
        self.video_player = None
        self.video_uses_full_frame = False
        self.header_state_generation = 0
        self._shared_header_render_signature = None
        self._shared_clock_render_signature = None
        self._shared_weather_render_signature = None

        host_view.setWantsLayer_(True)
        host_view.layer().setBackgroundColor_(background_cgcolor(background_color))

        self.primary_view = self._make_image_view(host_view.bounds())
        self.overlay_view = self._make_image_view(host_view.bounds())
        self.header_view = self._make_image_view(host_view.bounds())
        self.clock_view = self._make_image_view(host_view.bounds())
        self.speedometer_view = SpeedometerView.alloc().initWithFrame_(NSMakeRect(0.0, 0.0, 1.0, 1.0))
        self.speedometer_view.setHidden_(True)
        self.weather_view = WeatherBadgeView.alloc().initWithFrame_(NSMakeRect(0.0, 0.0, 1.0, 1.0))
        self.weather_view.setHidden_(True)
        self.elevation_profile_view = ElevationProfileOverlayView.alloc().initWithFrame_(host_view.bounds())
        self.place_view = self._make_image_view(host_view.bounds())
        self.caption_view = self._make_image_view(host_view.bounds())
        self.info_view = self._make_image_view(host_view.bounds())
        self.status_view = self._make_image_view(host_view.bounds())
        self.memory_view = self._make_image_view(host_view.bounds())
        self.startup_hint_view = self._make_image_view(host_view.bounds())
        self.help_view = self._make_image_view(host_view.bounds())
        self.fade_view = NSView.alloc().initWithFrame_(host_view.bounds())
        self.fade_view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        self.fade_view.setWantsLayer_(True)
        self.fade_view.layer().setBackgroundColor_(background_cgcolor(background_color))
        self.fade_view.setAlphaValue_(0.0)

        host_view.addSubview_(self.primary_view)
        host_view.addSubview_(self.fade_view)
        host_view.addSubview_(self.overlay_view)
        host_view.addSubview_(self.header_view)
        host_view.addSubview_(self.clock_view)
        host_view.addSubview_(self.speedometer_view)
        host_view.addSubview_(self.weather_view)
        host_view.addSubview_(self.elevation_profile_view)
        host_view.addSubview_(self.place_view)
        host_view.addSubview_(self.caption_view)
        host_view.addSubview_(self.info_view)
        host_view.addSubview_(self.status_view)
        host_view.addSubview_(self.memory_view)
        host_view.addSubview_(self.startup_hint_view)
        host_view.addSubview_(self.help_view)
        self.overlay_view.setAlphaValue_(0.0)
        self.header_view.setAlphaValue_(0.0)
        self.clock_view.setAlphaValue_(0.0)
        self.place_view.setAlphaValue_(0.0)
        self.caption_view.setAlphaValue_(0.0)
        self.info_view.setAlphaValue_(0.0)
        self.status_view.setAlphaValue_(0.0)
        self.memory_view.setAlphaValue_(0.0)
        self.startup_hint_view.setAlphaValue_(0.0)
        self.help_view.setAlphaValue_(0.0)

    def _make_image_view(self, frame_rect):
        view = NSImageView.alloc().initWithFrame_(frame_rect)
        view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        view.setImageAlignment_(NSImageAlignCenter)
        view.setImageScaling_(NSImageScaleProportionallyUpOrDown)
        return view

    def cancel_pending(self, detach_video: bool = True) -> None:
        """Cancel pending animation callbacks."""
        while self.pending_handles:
            self.pending_handles.pop().cancel()
        self.stop_video(detach_view=detach_video)

    def set_content_visible(self, visible: bool) -> None:
        """Atomically show or hide every standard slide-show content layer."""
        hidden = not visible
        for view in (
            self.primary_view,
            self.overlay_view,
            self.header_view,
            self.clock_view,
            self.elevation_profile_view,
            self.place_view,
            self.fade_view,
        ):
            view.setHidden_(hidden)
        self.speedometer_view.setHidden_(
            hidden or not self.speedometer_visible or self.running_speed_kmh is None
        )
        self.weather_view.setHidden_(
            hidden or not self.weather_visible or self.weather_snapshot is None
        )
        if self.video_view is not None:
            self.video_view.setHidden_(hidden)

    def dispose(self) -> None:
        """Stop activity without tearing down AppKit views during window close."""
        self.cancel_pending(detach_video=False)
        for view_name in (
            "primary_view",
            "overlay_view",
            "header_view",
            "clock_view",
            "speedometer_view",
            "weather_view",
            "elevation_profile_view",
            "place_view",
            "caption_view",
            "info_view",
            "status_view",
            "memory_view",
            "startup_hint_view",
            "help_view",
            "fade_view",
        ):
            view = getattr(self, view_name, None)
            if view is None:
                continue
            try:
                if hasattr(view, "setImage_"):
                    view.setImage_(None)
            except Exception:
                pass
        self.current_image = None
        self.layout_canvas = None
        self.elevation_profile_view.clear()
        self.help_visible = False
        self.info_visible = False
        self.info_text = None
        self.status_visible = False
        self.status_text = None
        self.memory_visible = False
        self.memory_text = None
        self.header_state_generation = 0
        self._shared_header_render_signature = None
        self._shared_clock_render_signature = None
        self._shared_weather_render_signature = None

    def stop_video(self, detach_view: bool = True) -> None:
        """Stop and remove any active AVPlayer view."""
        if self.video_player is not None:
            try:
                self.video_player.pause()
            except Exception:
                pass
            self.video_player = None
        self.video_original_path = None
        self.video_playback_path = None
        self.video_uses_full_frame = False
        if self.video_view is not None:
            try:
                if hasattr(self.video_view, "setPlayer_"):
                    self.video_view.setPlayer_(None)
                if detach_view:
                    self.video_view.removeFromSuperview()
            except Exception:
                pass
            if detach_view:
                self.video_view = None

    def _raise_overlay_views(self) -> None:
        """Keep controls and text overlays above an optional video layer."""
        for view in (
            self.overlay_view,
            self.elevation_profile_view,
            self.header_view,
            self.clock_view,
            self.speedometer_view,
            self.weather_view,
            self.place_view,
            self.caption_view,
            self.info_view,
            self.status_view,
            self.memory_view,
            self.startup_hint_view,
            self.help_view,
        ):
            view.removeFromSuperview()
            self.host_view.addSubview_(view)

    def global_overlay_views(self) -> tuple:
        """Return non-content overlays that must remain above every canvas."""
        return (
            self.info_view,
            self.status_view,
            self.memory_view,
            self.startup_hint_view,
            self.help_view,
        )

    def raise_global_overlays(self) -> None:
        """Keep transient overlays above Standard, retained-map, and video content."""
        for view in self.global_overlay_views():
            view.removeFromSuperview()
            self.host_view.addSubview_(view)

    def global_overlays_are_topmost(self) -> bool:
        """Return whether the host's final siblings are the global overlays."""
        subviews = list(self.host_view.subviews())
        overlays = list(self.global_overlay_views())
        return len(subviews) >= len(overlays) and subviews[-len(overlays) :] == overlays

    def apply_header_state(
        self,
        state: Optional[SlideshowHeaderState],
        enabled: bool = True,
        mode: str = "full",
    ) -> None:
        """Render one shared header state using this presenter's local bounds."""
        display_mode = normalize_header_mode(mode)
        visible = bool(
            state is not None
            and enabled
            and state.visible
            and display_mode != "off"
        )
        full = visible and display_mode == "full"
        self.header_components = dict(has_date=bool(state and state.clock_date_text),
            clock_visible=bool(visible and state and state.clock_visible),
            speedometer_visible=bool(full and state and state.speedometer_visible),
            weather_visible=bool(full and state and state.weather_visible))
        self.header_place_variants = getattr(state, "place_variants", ()) if visible else ()
        self.header_components.update(dict(getattr(state, "layout_components", ())))
        self.header_layout_metrics = getattr(state, "layout_metrics", ()) or tuple(state.metrics if state else ())
        self.central_header_styles = getattr(state, "central_styles", ("bold", "italic", "regular"))
        self.header_state_generation = state.generation if state is not None else 0
        if state is None:
            if self._shared_header_render_signature is not None:
                self.set_header((), (), None, False, self.header_font_size, self.header_font_color, self.header_font_factor, "off", self.header_shadow_color)
            if self._shared_clock_render_signature is not None:
                self.set_clock_time(None)
            self.set_speedometer(None, None, False)
            if self._shared_weather_render_signature is not None:
                self.set_weather(None, False)
            self._shared_header_render_signature = None
            self._shared_clock_render_signature = None
            self._shared_weather_render_signature = None
            return
        self.header_font_family = state.font_family
        self.header_font_style = state.font_style
        header_signature = (
            visible,
            state.lines if visible else (),
            state.metrics if visible else (),
            id(state.metadata),
            state.font_size,
            state.font_family,
            state.font_style,
            state.font_color,
            state.font_factor,
            state.background_style if visible else "off",
            state.shadow_color,
            tuple(sorted(self.header_components.items())),
            self.header_place_variants,
            self.central_header_styles,
            self.header_layout_metrics,
            id(getattr(self, "header_reference_metadata", None)),
            id(getattr(self, "header_reference_image", None)),
        )
        header_changed = header_signature != self._shared_header_render_signature
        if header_changed:
            self.set_header(
                state.lines if visible else (),
                state.metrics if visible else (),
                state.metadata,
                visible,
                state.font_size,
                state.font_color,
                state.font_factor,
                state.background_style if visible else "off",
                state.shadow_color,
            )
            self._shared_header_render_signature = header_signature
        clock_signature = (
            state.clock_time if visible and state.clock_visible else None,
            state.clock_date_text if visible and (getattr(state, "date_visible", False) or state.clock_visible) else None,
        )
        if header_changed or clock_signature != self._shared_clock_render_signature:
            self.set_clock_time(*clock_signature)
            self._shared_clock_render_signature = clock_signature
        self.set_speedometer(
            state.running_speed_kmh,
            state.speedometer_maximum_kmh,
            bool(full and state.speedometer_visible),
        )
        weather_signature = (
            state.weather if full and state.weather_visible else None,
            bool(full and state.weather_visible),
            state.weather_primary,
            state.weather_secondary,
            state.weather_condition_icon,
        )
        if header_changed or weather_signature != self._shared_weather_render_signature:
            self.set_weather(
                state.weather,
                bool(full and state.weather_visible),
                primary=state.weather_primary,
                secondary=state.weather_secondary,
                condition_icon=state.weather_condition_icon,
            )
            self._shared_weather_render_signature = weather_signature

    def set_elevation_profile(
        self,
        map_image,
        map_metadata,
        profile_image,
        profile_metadata,
        pilgrim_marker=None,
        media_marker=None,
        *,
        visible=True,
        route_color=None,
    ) -> None:
        """Configure the retained route-free profile shown over a map target."""
        if not visible:
            self.elevation_profile_view.clear()
            return
        self.elevation_profile_view.configure(
            map_image,
            map_metadata,
            profile_image,
            profile_metadata,
            pilgrim_marker,
            media_marker,
            header_background_style="off",
            header_visible=False,
            route_color=route_color,
        )
        self._raise_overlay_views()

    def play_video(
        self,
        video_path: Path,
        frame_rect=None,
        *,
        playback_path: Optional[Path] = None,
        volume: float = 1.0,
    ) -> None:
        """Play a video in the presenter after its still-frame transition."""
        self.stop_video()
        if not AVKIT_VIDEO_AVAILABLE or AVPlayer is None or AVPlayerView is None:
            warn_message(f"video playback is unavailable because AVKit bindings are missing: {video_path}")
            return
        self.video_uses_full_frame = frame_rect is None
        rect = frame_rect if frame_rect is not None else self._content_frame()
        actual_path = playback_path or video_path
        player = AVPlayer.playerWithURL_(NSURL.fileURLWithPath_(str(actual_path)))
        player.setVolume_(max(0.0, min(1.0, float(volume))))
        view = AVPlayerView.alloc().initWithFrame_(rect)
        if frame_rect is None:
            view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        if hasattr(view, "setControlsStyle_"):
            view.setControlsStyle_(AVPlayerViewControlsStyleNone)
        if hasattr(view, "setShowsFullScreenToggleButton_"):
            view.setShowsFullScreenToggleButton_(False)
        if hasattr(view, "setAllowsPictureInPicturePlayback_"):
            view.setAllowsPictureInPicturePlayback_(False)
        view.setPlayer_(player)
        self.host_view.addSubview_(view)
        self.video_player = player
        self.video_view = view
        self.video_original_path = Path(video_path)
        self.video_playback_path = Path(actual_path)
        self._raise_overlay_views()
        player.play()

    def replace_video_source(self, playback_path: Path, volume: float = 1.0) -> bool:
        """Replace an active video while retaining position and play/pause state."""
        if self.video_player is None or self.video_view is None or not playback_path.is_file():
            return False
        old_player = self.video_player
        try:
            seconds = float(CMTimeGetSeconds(old_player.currentTime())) if CMTimeGetSeconds is not None else 0.0
            was_playing = float(old_player.rate()) > 0.0
        except Exception:
            seconds = 0.0
            was_playing = True
        old_player.pause()
        player = AVPlayer.playerWithURL_(NSURL.fileURLWithPath_(str(playback_path)))
        player.setVolume_(max(0.0, min(1.0, float(volume))))
        if CMTimeMake is not None and math.isfinite(seconds) and seconds > 0.0:
            player.seekToTime_(CMTimeMake(int(round(seconds * 1000.0)), 1000))
        self.video_view.setPlayer_(player)
        self.video_player = player
        self.video_playback_path = Path(playback_path)
        if was_playing:
            player.play()
        return True

    def reset_photo_layout(self, mode: Optional[Transition] = None, preserve_current_image: bool = False) -> None:
        """Clear cumulative photo-layout state for collage/quad transitions."""
        self.layout_canvas = None
        self.last_media_rect = None
        if not preserve_current_image:
            self.current_image = None
        self.layout_mode = mode
        if mode == Transition.QUAD:
            self.quad_index = 0
        if mode == Transition.COLLAGE:
            self.collage_count = 0
        self.fade_view.setAlphaValue_(0.0)
        self.overlay_view.setAlphaValue_(0.0)

    def _base_canvas(self, mode: Transition):
        bounds = self._content_frame()
        needs_reset = (
            self.layout_canvas is None
            or self.layout_mode != mode
            or image_size_tuple(self.layout_canvas) != (bounds.size.width, bounds.size.height)
        )
        if needs_reset:
            self.layout_mode = mode
            self.layout_canvas = make_blank_canvas(bounds.size.width, bounds.size.height, self.background_color)
            if mode == Transition.QUAD:
                draw_quad_dividers(self.layout_canvas, bounds.size.width, bounds.size.height)
        return self.layout_canvas

    def _content_frame(self):
        """Return the current host coordinates available to media."""
        bounds = self.host_view.bounds()
        if self.header_reference_is_map and self.header_reference_image is not None:
            rect, _scale = map_image_rect_and_scale(
                (0., 0., float(bounds.size.width), float(bounds.size.height)),
                image_size_tuple(self.header_reference_image), self.header_reference_metadata,
                self.header_background_style, self.header_visible)
            return NSMakeRect(*rect)
        rect = header_content_rect(
            (0.0, 0.0, float(bounds.size.width), float(bounds.size.height)),
            self._header_layout_metadata(),
            self.header_background_style,
            self.header_visible,
        )
        return NSMakeRect(*rect)

    def clear_caption(self) -> None:
        self.caption_directive = None
        self.caption_font_state = None
        self.caption_view.setImage_(None)
        self.caption_view.setAlphaValue_(0.0)

    def set_caption(self, directive, state, media_image) -> None:
        """Show one retained caption over the actual displayed media rectangle."""
        self.clear_caption()
        if directive is None or state is None or media_image is None:
            return
        bounds = self.host_view.bounds()
        rect = self.last_media_rect
        if rect is None:
            frame = self._content_frame()
            image_width, image_height = image_size_tuple(media_image)
            draw_width, draw_height = aspect_fit_rect(
                image_width,
                image_height,
                float(frame.size.width),
                float(frame.size.height),
            )
            rect = NSMakeRect(
                float(frame.origin.x) + (float(frame.size.width) - draw_width) / 2.0,
                float(frame.origin.y) + (float(frame.size.height) - draw_height) / 2.0,
                draw_width,
                draw_height,
            )
        self.caption_directive = directive
        self.caption_font_state = state
        self.caption_view.setFrame_(bounds)
        self.caption_view.setImage_(caption_overlay_image(
            float(bounds.size.width),
            float(bounds.size.height),
            directive,
            state,
            rect,
            self.header_font_color,
            self.header_shadow_color,
        ))
        self.caption_view.setAlphaValue_(1.0)

    def _apply_header_layout(self) -> None:
        """Apply the selected full-frame or black-header media geometry."""
        frame = self._content_frame()
        for view in (self.primary_view, self.overlay_view, self.fade_view):
            view.setFrame_(frame)
            if hasattr(view, "setImageAlignment_"):
                view.setImageAlignment_(NSImageAlignTop if self.header_reference_is_map else NSImageAlignCenter)
        if self.video_view is not None and self.video_uses_full_frame:
            self.video_view.setFrame_(frame)

    def set_help_visible(self, visible: bool) -> None:
        """Show or hide the key-help overlay."""
        self.help_visible = visible
        if visible:
            bounds = self.host_view.bounds()
            overlay = create_help_overlay_image(bounds.size.width, bounds.size.height)
            self.help_view.setFrame_(bounds)
            self.help_view.setImage_(overlay)
            self.help_view.setAlphaValue_(1.0)
            self.raise_global_overlays()
        else:
            self.help_view.setAlphaValue_(0.0)
            self.help_view.setImage_(None)

    def set_startup_hint_visible(
        self,
        visible: bool,
        *,
        bottom: bool = False,
        wait_for_start: bool = False,
    ) -> None:
        """Show or hide the temporary startup hint."""
        if not visible:
            self.startup_hint_view.setAlphaValue_(0.0)
            self.startup_hint_view.setImage_(None)
            return
        bounds = self.host_view.bounds()
        self.startup_hint_view.setFrame_(bounds)
        self.startup_hint_view.setImage_(
            create_startup_hint_overlay_image(
                bounds.size.width,
                bounds.size.height,
                bottom=bottom,
                wait_for_start=wait_for_start,
            )
        )
        self.startup_hint_view.setAlphaValue_(1.0)
        self.raise_global_overlays()

    def set_clock_time(self, clock_time: Optional[tuple[int, int]], clock_date_text: Optional[str] = None) -> None:
        """Show or hide the clock overlay in the top-left corner of the presenter."""
        self.clock_time = clock_time
        self.clock_date_text = clock_date_text
        if clock_time is None and not clock_date_text:
            self.clock_view.setAlphaValue_(0.0)
            self.clock_view.setImage_(None)
            return
        bounds = self._header_reference_rect()
        layout = self._responsive_header_layout()
        frame, clock_size = layout["clock"], layout["clock_size"]
        self.clock_view.setFrame_(
            NSMakeRect(
                frame[0],
                frame[1],
                frame[2],
                frame[3],
            )
        )
        self.clock_view.setImage_(
            create_clock_overlay_image(
                clock_size,
                clock_time[0] if clock_time is not None else None,
                clock_time[1] if clock_time is not None else None,
                clock_date_text,
                date_on_right=True,
                reserve_date_space=True,
                date_font_size=time_lapse_header_title_font_size(
                    (
                        float(bounds.origin.x),
                        float(bounds.origin.y),
                        float(bounds.size.width),
                        float(bounds.size.height),
                    ),
                    self._header_layout_metadata(),
                    self.header_font_factor,
                    3,
                ),
                font_color=self.header_font_color,
                shadow_color=self.header_shadow_color,
                background_style=self.header_background_style,
            )
        )
        self.clock_view.setAlphaValue_(1.0)

    def set_speedometer(
        self,
        speed: Optional[float],
        maximum: Optional[float],
        visible: bool,
    ) -> None:
        """Show a clock-sized retained running-speed gauge in Standard mode."""
        self.running_speed_kmh = speed
        self.speedometer_maximum_kmh = maximum
        self.speedometer_visible = bool(visible)
        if not visible or speed is None:
            self.speedometer_view.setHidden_(True)
            return
        reference = self._header_reference_rect()
        frame = self._responsive_header_layout()["speedometer"]
        self.speedometer_view.setFrame_(NSMakeRect(*frame))
        self.speedometer_view.setSpeed_maximum_(speed, maximum)
        self.speedometer_view.setHidden_(False)

    def set_weather(
        self,
        weather: Optional[dict],
        visible: bool,
        *,
        primary: str = "temperature",
        secondary: str = "none",
        condition_icon: bool = True,
    ) -> None:
        """Show or hide one retained historical-weather badge."""
        self.weather_snapshot = weather if isinstance(weather, dict) else None
        self.weather_visible = bool(visible)
        self.weather_primary = str(primary)
        self.weather_secondary = str(secondary)
        self.weather_condition_icon = bool(condition_icon)
        if not self.weather_visible or self.weather_snapshot is None:
            self.weather_view.setHidden_(True)
            return
        reference = self._header_reference_rect()
        layout = self._responsive_header_layout()
        frame = layout["weather"]
        self.weather_view.setFrame_(NSMakeRect(*frame))
        self.weather_view.setWeather_primary_secondary_icon_(
            self.weather_snapshot,
            self.weather_primary,
            self.weather_secondary if layout["secondary_weather"] else "none",
            self.weather_condition_icon,
        )
        self.weather_view.setHidden_(False)

    def set_header_reference_image(
        self,
        image,
        fills_frame: bool = False,
        map_content: bool = False,
        map_metadata: Optional[dict] = None,
    ) -> None:
        """Select the image whose fitted top edge anchors overlay headers."""
        self.header_reference_image = image
        self.header_reference_fills_frame = bool(fills_frame)
        self.header_reference_is_map = bool(map_content)
        self.header_reference_metadata = map_metadata

    def _header_reference_rect(self):
        """Every phase shares the full window's header reference."""
        return self.host_view.bounds()

    def _header_layout_metadata(self) -> Optional[dict]:
        """Return embedded map geometry or the common presentation fraction."""
        return None

    def _responsive_header_layout(self):
        rect = self._header_reference_rect()
        return responsive_header_layout(
            (float(rect.origin.x), float(rect.origin.y), float(rect.size.width), float(rect.size.height)),
            None, metrics_lines=getattr(self, "header_layout_metrics", tuple(self.header_metrics)),
            base_font_size=self.header_font_size, font_family=self.header_font_family,
            font_style=self.header_font_style, **getattr(self, "header_components", {}))

    def set_header(
        self,
        header_lines: tuple[str, ...],
        metrics_lines: tuple[str, ...],
        metadata: Optional[dict],
        visible: bool,
        font_size: float,
        font_color,
        font_factor: float,
        background_style: str,
        shadow_color,
    ) -> None:
        """Show the shared stage header over full-window media."""
        self.header_lines = tuple(header_lines)
        self.header_metrics = tuple(metrics_lines)
        self.header_metadata = metadata
        self.header_visible = bool(visible)
        self.header_font_size = float(font_size)
        self.header_font_color = font_color
        self.header_shadow_color = shadow_color
        self.header_font_factor = float(font_factor)
        self.header_background_style = str(background_style)
        self._apply_header_layout()
        if not visible or (not header_lines and not metrics_lines and background_style == "off"):
            self.header_view.setAlphaValue_(0.0)
            self.header_view.setImage_(None)
            return
        bounds = self.host_view.bounds()
        reference = self._header_reference_rect()
        self.header_view.setFrame_(bounds)
        self.header_view.setImage_(
            create_runtime_header_overlay_image(
                float(bounds.size.width),
                float(bounds.size.height),
                self._header_layout_metadata(),
                tuple(header_lines),
                tuple(metrics_lines),
                font_color,
                font_factor,
                font_size,
                background_style,
                self.background_color,
                shadow_color,
                (
                    float(reference.origin.x),
                    float(reference.origin.y),
                    float(reference.size.width),
                    float(reference.size.height),
                ),
                self.header_font_family,
                self.header_font_style,
                self._responsive_header_layout(),
                getattr(self, "header_place_variants", ()),
                getattr(self, "central_header_styles", ("bold", "italic", "regular")),
            )
        )
        self.header_view.setAlphaValue_(1.0)

    def refresh_header_layout(self) -> None:
        """Rebuild retained header layers for the present host-view size."""
        self.set_header(
            self.header_lines,
            self.header_metrics,
            self.header_metadata,
            self.header_visible,
            self.header_font_size,
            self.header_font_color,
            self.header_font_factor,
            self.header_background_style,
            self.header_shadow_color,
        )
        self.set_clock_time(self.clock_time, self.clock_date_text)
        self.set_speedometer(
            self.running_speed_kmh,
            self.speedometer_maximum_kmh,
            self.speedometer_visible,
        )
        self.set_weather(
            self.weather_snapshot,
            self.weather_visible,
            primary=self.weather_primary,
            secondary=self.weather_secondary,
            condition_icon=self.weather_condition_icon,
        )
        if self.caption_directive is not None and self.caption_font_state is not None:
            self.set_caption(self.caption_directive, self.caption_font_state, self.current_image)
        if self.help_visible:
            self.set_help_visible(True)

    def set_place_text(self, place_text: Optional[str], visible: bool, font_size: int, font_color) -> None:
        """Show or hide the place-name overlay near the top of the presenter."""
        self.place_text = place_text
        self.place_visible = visible
        if not visible or not place_text:
            self.place_view.setAlphaValue_(0.0)
            self.place_view.setImage_(None)
            return
        bounds = self.host_view.bounds()
        self.place_view.setFrame_(bounds)
        self.place_view.setImage_(
            create_place_overlay_image(
                bounds.size.width,
                bounds.size.height,
                place_text,
                font_size,
                font_color,
                self.header_metadata,
                self.header_font_factor,
                getattr(self, "header_background_style", "black"),
            )
        )
        self.place_view.setAlphaValue_(1.0)

    def set_info_text(self, info_text: Optional[str]) -> None:
        """Store info text and redraw the overlay if it is visible."""
        self.info_text = info_text
        if self.info_visible:
            self.set_info_visible(True)

    def set_info_visible(self, visible: bool) -> None:
        """Show or hide the metadata overlay."""
        self.info_visible = visible
        if not visible or not self.info_text:
            self.info_view.setAlphaValue_(0.0)
            self.info_view.setImage_(None)
            return
        bounds = self.host_view.bounds()
        self.info_view.setFrame_(bounds)
        self.info_view.setImage_(create_info_overlay_image(bounds.size.width, bounds.size.height, self.info_text))
        self.info_view.setHidden_(False)
        self.info_view.setAlphaValue_(1.0)
        self.raise_global_overlays()

    def set_status_text(self, status_text: Optional[str]) -> None:
        """Store status text and redraw when visible."""
        self.status_text = status_text
        if self.status_visible:
            self.set_status_visible(True)

    def set_status_visible(self, visible: bool) -> None:
        """Show or hide the transition status overlay."""
        self.status_visible = visible
        if not visible or not self.status_text:
            self.status_view.setAlphaValue_(0.0)
            self.status_view.setImage_(None)
            return
        bounds = self.host_view.bounds()
        self.status_view.setFrame_(bounds)
        self.status_view.setImage_(create_status_overlay_image(bounds.size.width, bounds.size.height, self.status_text))
        self.status_view.setAlphaValue_(1.0)
        self.raise_global_overlays()

    def set_memory_text(self, memory_text: Optional[str], visible: bool, warning: bool = False) -> None:
        """Show or hide the persistent resident-memory monitor at the top-right."""
        self.memory_text = memory_text
        self.memory_visible = visible
        self.memory_warning = warning
        if not visible or not memory_text:
            self.memory_view.setAlphaValue_(0.0)
            self.memory_view.setImage_(None)
            return
        bounds = self.host_view.bounds()
        self.memory_view.setFrame_(bounds)
        self.memory_view.setImage_(create_memory_overlay_image(bounds.size.width, bounds.size.height, memory_text, warning))
        self.memory_view.setAlphaValue_(1.0)
        self.raise_global_overlays()

    def transition_to(
        self,
        image,
        transition: Transition,
        on_complete: Optional[Callable[[], None]] = None,
        media_is_video: bool = False,
    ) -> None:
        """Animate from the current image to a new image."""
        self.cancel_pending()
        self.stop_video()
        self.clear_caption()
        self.last_media_rect = None
        if transition == Transition.COLLAGE:
            self._transition_collage(image, on_complete, media_is_video)
            return
        if transition == Transition.QUAD:
            self._transition_quad(image, on_complete)
            return
        if self.layout_mode in {Transition.COLLAGE, Transition.QUAD}:
            self.layout_mode = None
            self.layout_canvas = None
        if self.current_image is None or transition == Transition.SWITCH:
            self.current_image = image
            self.primary_view.setImage_(image)
            self.overlay_view.setAlphaValue_(0.0)
            self.fade_view.setAlphaValue_(0.0)
            if on_complete is not None:
                self.pending_handles.append(self.schedule_callback(0.0, on_complete))
            return

        if transition == Transition.BLEND:
            self._transition_blend(image, on_complete)
        elif transition == Transition.FADE:
            self._transition_fade(image, on_complete)
        elif transition == Transition.EXPAND:
            self._transition_expand(image, on_complete)
        elif transition == Transition.WIPE:
            self._transition_wipe(image, on_complete)
        else:
            self.current_image = image
            self.primary_view.setImage_(image)
            if on_complete is not None:
                self.pending_handles.append(self.schedule_callback(0.0, on_complete))

    def _finish_transition(self, image, on_complete: Optional[Callable[[], None]]) -> None:
        self.current_image = image
        self.primary_view.setImage_(image)
        self.overlay_view.setAlphaValue_(0.0)
        self.overlay_view.setFrame_(self._content_frame())
        self.fade_view.setAlphaValue_(0.0)
        if on_complete is not None:
            on_complete()

    def _transition_blend(self, image, on_complete: Optional[Callable[[], None]]) -> None:
        self.overlay_view.setImage_(image)
        self.overlay_view.setFrame_(self._content_frame())
        self.overlay_view.setAlphaValue_(0.0)

        def step(index: int) -> None:
            alpha = index / TRANSITION_STEPS
            self.overlay_view.setAlphaValue_(alpha)
            if index < TRANSITION_STEPS:
                self.pending_handles.append(self.schedule_callback(self.transition_duration_ms / 1000.0 / TRANSITION_STEPS, lambda: step(index + 1)))
            else:
                self._finish_transition(image, on_complete)

        step(1)

    def _transition_fade(self, image, on_complete: Optional[Callable[[], None]]) -> None:
        half_steps = max(1, TRANSITION_STEPS // 2)

        def fade_out(index: int) -> None:
            self.fade_view.setAlphaValue_(index / half_steps)
            if index < half_steps:
                self.pending_handles.append(self.schedule_callback(self.transition_duration_ms / 2000.0 / half_steps, lambda: fade_out(index + 1)))
            else:
                self.primary_view.setImage_(image)
                fade_in(half_steps)

        def fade_in(index: int) -> None:
            self.fade_view.setAlphaValue_(max(0.0, (index - 1) / half_steps))
            if index > 0:
                self.pending_handles.append(self.schedule_callback(self.transition_duration_ms / 2000.0 / half_steps, lambda: fade_in(index - 1)))
            else:
                self._finish_transition(image, on_complete)

        fade_out(1)

    def _transition_expand(self, image, on_complete: Optional[Callable[[], None]]) -> None:
        bounds = self._content_frame()
        full_width = bounds.size.width
        full_height = bounds.size.height
        self.overlay_view.setImage_(image)

        def step(index: int) -> None:
            scale = max(0.02, index / TRANSITION_STEPS)
            width = full_width * scale
            height = full_height * scale
            x_pos = bounds.origin.x + (full_width - width) / 2.0
            y_pos = bounds.origin.y + (full_height - height) / 2.0
            self.overlay_view.setFrame_(NSMakeRect(x_pos, y_pos, width, height))
            self.overlay_view.setAlphaValue_(1.0)
            if index < TRANSITION_STEPS:
                self.pending_handles.append(self.schedule_callback(self.transition_duration_ms / 1000.0 / TRANSITION_STEPS, lambda: step(index + 1)))
            else:
                self._finish_transition(image, on_complete)

        step(1)

    def _transition_wipe(self, image, on_complete: Optional[Callable[[], None]]) -> None:
        bounds = self._content_frame()
        current_image = self.current_image if self.current_image is not None else make_blank_canvas(bounds.size.width, bounds.size.height, self.background_color)

        def step(index: int) -> None:
            progress = index / WIPE_TRANSITION_STEPS
            wipe_frame = create_wipe_frame(current_image, image, progress, bounds.size.width, bounds.size.height, self.background_color)
            self.overlay_view.setFrame_(bounds)
            self.overlay_view.setImage_(wipe_frame)
            self.overlay_view.setAlphaValue_(1.0)
            if index < WIPE_TRANSITION_STEPS:
                self.pending_handles.append(self.schedule_callback(self.transition_duration_ms / 1000.0 / WIPE_TRANSITION_STEPS, lambda: step(index + 1)))
            else:
                self._finish_transition(image, on_complete)

        step(1)

    def _transition_collage(self, image, on_complete: Optional[Callable[[], None]], media_is_video: bool = False) -> None:
        bounds = self._content_frame()
        if self.collage_count >= self.collage_max_images:
            self.layout_canvas = None
            self.collage_count = 0
        canvas = self._base_canvas(Transition.COLLAGE)
        collage_image, media_rect = create_collage_canvas(
            image,
            canvas,
            bounds.size.width,
            bounds.size.height,
            self.collage_size_min,
            self.collage_size_max,
            self.collage_slot_index,
            rotate_item=not media_is_video,
        )
        self.last_media_rect = NSMakeRect(
            bounds.origin.x + media_rect.origin.x,
            bounds.origin.y + media_rect.origin.y,
            media_rect.size.width,
            media_rect.size.height,
        )
        self.collage_count += 1
        self.collage_slot_index = (self.collage_slot_index + 1) % 5
        display_image = copy_image(collage_image)
        self.current_image = display_image
        self.primary_view.setImage_(display_image)
        self.overlay_view.setAlphaValue_(0.0)
        self.fade_view.setAlphaValue_(0.0)
        self._raise_overlay_views()
        if on_complete is not None:
            self.pending_handles.append(self.schedule_callback(0.0, on_complete))

    def _transition_quad(self, image, on_complete: Optional[Callable[[], None]]) -> None:
        bounds = self._content_frame()
        canvas = self._base_canvas(Transition.QUAD)
        quad_image, media_rect = create_quad_canvas(
            image,
            canvas,
            bounds.size.width,
            bounds.size.height,
            self.quad_index,
            self.background_color,
        )
        self.last_media_rect = NSMakeRect(
            bounds.origin.x + media_rect.origin.x,
            bounds.origin.y + media_rect.origin.y,
            media_rect.size.width,
            media_rect.size.height,
        )
        self.quad_index = (self.quad_index + 1) % 4
        display_image = copy_image(quad_image)
        self.current_image = display_image
        self.primary_view.setImage_(display_image)
        self.overlay_view.setAlphaValue_(0.0)
        self.fade_view.setAlphaValue_(0.0)
        self._raise_overlay_views()
        if on_complete is not None:
            self.pending_handles.append(self.schedule_callback(0.0, on_complete))


class BackgroundMusicController:
    """Retained two-player engine controlled by explicit ``#MUSIC:`` rows."""

    def __init__(self, config: Config, control_lines: list[str], schedule_callback, overlay_callback):
        self.config = config
        self.schedule_callback = schedule_callback
        self.overlay_callback = overlay_callback
        playlist_path = config.music_playlist
        if playlist_path is None and config.music_source is not None and config.music_source.is_dir():
            adventure_name = config.inputlist.stem
            if adventure_name.casefold().endswith("-sorted"):
                adventure_name = adventure_name[:-7]
            candidate = config.music_source / f"{adventure_name}.playlist"
            playlist_path = candidate if candidate.is_file() else None
        self.playlist = load_audio_playlist(config.music_source, playlist_path) if config.music_source else None
        self.directives: dict[int, MusicDirective] = {}
        self.play_directives = {}
        for index, line in enumerate(control_lines):
            try:
                directive = parse_music_directive(line) if is_music_directive(line) else None
                play_directive = parse_play_directive(line) if is_play_directive(line) else None
            except (MusicSyntaxError, AudioSelectionSyntaxError) as exc:
                warn_message(f"control line {index + 1}: {exc}")
                continue
            if directive is not None:
                self.directives[index] = directive
            if play_directive is not None:
                self.play_directives[index] = play_directive
        self.transport = MusicTransportState(self.playlist) if self.playlist is not None else None
        self.warned_music_errors: set[str] = set()
        self.players = [None, None]
        self.fade_envelopes = [0.0, 0.0]
        self.active_slot = 0
        self.current_index: Optional[int] = None
        self.user_enabled = True
        self.control_enabled = True
        self.volume_level = 9
        self.queue_resume_index: Optional[int] = None
        self.queue_resume_seconds: Optional[float] = None
        self.slideshow_paused = False
        self.video_paused = False
        self.narration_active = False
        self.narration_gain_envelope = 1.0
        self.narration_gain_handles = []
        self.poll_handle = None
        self.fade_handles = []
        self.last_control_row = -1
        self.disposed = False
        self.started = False
        if self.playlist is not None:
            for warning in self.playlist.warnings:
                warn_message(warning)

    @property
    def available(self) -> bool:
        return bool(AVKIT_VIDEO_AVAILABLE and AVPlayer is not None and self.playlist and self.playlist.files)

    @property
    def effective_playing(self) -> bool:
        narration_pauses = (
            getattr(self, "narration_active", False)
            and str(getattr(self.config, "narration_music_behavior", "reduce")) == "pause"
        )
        return self.user_enabled and self.control_enabled and not self.slideshow_paused and not self.video_paused and not narration_pauses

    def _player(self):
        return self.players[self.active_slot]

    def start(self, row_index: int) -> None:
        if self.started or not self.available:
            return
        self.started = True
        target = self._reconstruct_through(int(row_index) - 1)
        self.last_control_row = int(row_index) - 1
        restored = self.restore_resume_state(self.config.resume_audio_state)
        if not restored:
            self._switch_to(target, immediate=True)
            if isinstance(self.config.resume_audio_state, dict):
                self.overlay_callback(
                    "Saved music position unavailable; using control-file music state",
                    3.0,
                )
        self._schedule_poll()

    def _path_for_index(self, index: object) -> Optional[str]:
        if self.playlist is None or not isinstance(index, int):
            return None
        if not 0 <= index < len(self.playlist.files):
            return None
        path = self.playlist.files[index]
        try:
            return path.relative_to(self.playlist.root).as_posix()
        except ValueError:
            return str(path)

    def _index_for_path(self, value: object) -> Optional[int]:
        if self.playlist is None or not isinstance(value, str) or not value.strip():
            return None
        return self.playlist.index_for_path(value)

    def resume_state_snapshot(self) -> Optional[dict]:
        """Return a path-based snapshot before retained AVPlayer objects go away."""
        if not self.started or not self.available or self.current_index is None:
            return None
        current_file = self._path_for_index(self.current_index)
        if current_file is None:
            return None
        player = self._player()
        elapsed = self._current_seconds(player) if player is not None else None
        transport = self.transport
        sequence = (
            [path for path in (self._path_for_index(index) for index in transport.sequence) if path]
            if transport is not None
            else []
        )
        return {
            "version": MUSIC_RESUME_STATE_VERSION,
            "playlist": str(self.config.music_playlist or ""),
            "current_file": current_file,
            "elapsed_seconds": elapsed,
            "transport": {
                "mode": transport.mode if transport is not None else "playlist",
                "sequence": sequence,
                "sequence_position": transport.sequence_position if transport is not None else 0,
                "continuation_file": self._path_for_index(
                    transport.continuation_index if transport is not None else None
                ),
            },
            "queue_resume_file": self._path_for_index(self.queue_resume_index),
            "queue_resume_seconds": self.queue_resume_seconds,
            "control_enabled": bool(self.control_enabled),
            "user_enabled": bool(self.user_enabled),
            "volume_level": int(self.volume_level),
        }

    def restore_resume_state(self, payload: object) -> bool:
        """Restore one exact path-based audio state into the current playlist."""
        if (
            not isinstance(payload, dict)
            or payload.get("version") != MUSIC_RESUME_STATE_VERSION
            or self.transport is None
            or self.playlist is None
        ):
            return False
        current_index = self._index_for_path(payload.get("current_file"))
        if current_index is None:
            self._warn_once("saved music title is no longer present; using control-file music state")
            return False
        transport_payload = payload.get("transport")
        if not isinstance(transport_payload, dict):
            return False
        mode = str(transport_payload.get("mode") or "playlist")
        sequence_paths = transport_payload.get("sequence")
        if not isinstance(sequence_paths, list):
            sequence_paths = []
        sequence = [self._index_for_path(value) for value in sequence_paths]
        if any(index is None for index in sequence):
            self._warn_once("saved music loop or queue changed; using control-file music state")
            return False
        resolved_sequence = tuple(int(index) for index in sequence if index is not None)
        continuation_index = self._index_for_path(
            transport_payload.get("continuation_file")
        )
        if mode == "playlist":
            self.transport.set_playlist(current_index)
        elif mode == "queue" and resolved_sequence:
            self.transport.set_queue(resolved_sequence, return_index=continuation_index)
        elif mode in {"loop_one", "loop_all", "loop_range", "loop_line", "loop_album"} and resolved_sequence:
            self.transport.set_loop(mode, resolved_sequence)
        else:
            self._warn_once("saved music transport is no longer valid; using control-file music state")
            return False
        if resolved_sequence and mode != "playlist":
            try:
                sequence_position = max(
                    0,
                    min(
                        int(transport_payload.get("sequence_position", 0)),
                        len(resolved_sequence) - 1,
                    ),
                )
            except (TypeError, ValueError):
                sequence_position = 0
            self.transport.sequence_position = sequence_position
            self.transport.current_index = current_index
        self.queue_resume_index = self._index_for_path(payload.get("queue_resume_file"))
        self.queue_resume_seconds = safe_float(payload.get("queue_resume_seconds"))
        self.control_enabled = bool(payload.get("control_enabled", True))
        self.user_enabled = bool(payload.get("user_enabled", True))
        try:
            self.volume_level = max(0, min(9, int(payload.get("volume_level", 9))))
        except (TypeError, ValueError):
            self.volume_level = 9
        elapsed = safe_float(payload.get("elapsed_seconds"))
        self._switch_to(
            current_index,
            resume_seconds=elapsed,
            fade_in_from_silence=True,
        )
        self._apply_all_player_gains()
        return True

    def synchronize_row(self, row_index: int) -> None:
        if not self.available:
            return
        if not self.started:
            self.start(row_index)
        row_index = int(row_index)
        if row_index < self.last_control_row:
            target = self._reconstruct_through(row_index)
            self._switch_to(target)
            self.last_control_row = row_index
            return
        for index in range(self.last_control_row + 1, row_index + 1):
            directive = self.directives.get(index)
            if directive is not None:
                self._execute_directive(directive, switch_player=True, show_status=True)
            play_directive = getattr(self, "play_directives", {}).get(index)
            if play_directive is not None:
                self._execute_play_directive(play_directive, switch_player=True)
        self.last_control_row = row_index

    def repeat_row(self, row_index: int) -> None:
        """Execute one audio row again without changing reconstruction cursors."""
        if not self.available:
            return
        directive = self.directives.get(int(row_index))
        if directive is not None:
            self._execute_directive(directive, switch_player=True, show_status=True)
        play_directive = self.play_directives.get(int(row_index))
        if play_directive is not None:
            self._execute_play_directive(play_directive, switch_player=True)

    def _warn_once(self, message: str) -> None:
        key = str(message).casefold()
        if key not in self.warned_music_errors:
            self.warned_music_errors.add(key)
            warn_message(message)

    def _resolve_target(self, action: MusicAction) -> Optional[int]:
        if self.playlist is None:
            return None
        if action.kind == "target_label":
            index = self.playlist.index_for_label(action.value)
            if index is None:
                self._warn_once(f"music label ${action.value} is not present in the playlist")
            return index
        if action.kind == "target_path":
            index = self.playlist.index_for_path(action.value)
            if index is None:
                self._warn_once(f"music file is not present in the playlist: {action.value}")
            return index
        return None

    def _activate_transport(self, target: Optional[int], switch_player: bool) -> None:
        if target is None:
            return
        if switch_player:
            self._set_control_enabled(True)
        else:
            self.control_enabled = True
        if switch_player:
            self._switch_to(target)

    def _set_volume_level(self, level: int, show_status: bool) -> None:
        self.volume_level = max(0, min(9, int(level)))
        self._apply_all_player_gains()
        if show_status:
            self.overlay_callback(f"Music Volume {self.volume_level}/9", 1.5)

    def _target_gain(self) -> float:
        configured = max(0.0, min(100.0, float(getattr(self.config, "music_volume_percent", 65.0)))) / 100.0
        gain = configured * max(0.0, min(1.0, float(self.volume_level) / 9.0))
        return gain * float(getattr(self, "narration_gain_envelope", 1.0)) * playback_audio_gain(self.config)

    def _execute_play_directive(self, directive, switch_player: bool) -> None:
        if self.transport is None or self.playlist is None:
            return
        indexes, warnings = resolve_audio_selection(self.playlist, directive)
        for warning in warnings:
            self._warn_once(warning)
        if not indexes:
            return
        return_index = self.queue_resume_index if self.transport.mode == "queue" else self.current_index
        if self.transport.mode != "queue":
            self._remember_queue_resume_position(return_index)
        target = self.transport.set_queue(indexes, return_index=return_index)
        self._activate_transport(target, switch_player)

    def set_narration_active(self, active: bool) -> None:
        was_playing = self.effective_playing
        self.narration_active = bool(active)
        now_playing = self.effective_playing
        player = self._player()
        for handle in getattr(self, "narration_gain_handles", []):
            handle.cancel()
        self.narration_gain_handles = []
        behavior = str(getattr(self.config, "narration_music_behavior", "reduce"))
        target_gain = (
            max(0.0, min(100.0, float(getattr(self.config, "narration_music_reduction_percent", 25.0)))) / 100.0
            if self.narration_active and behavior == "reduce"
            else 1.0
        )
        start_gain = float(getattr(self, "narration_gain_envelope", 1.0))
        duration = max(0.0, float(getattr(self.config, "audio_crossfade_seconds", 2.0)))
        if behavior == "reduce" or (not active and start_gain != 1.0):
            steps = max(1, min(40, int(math.ceil(duration / 0.05)))) if duration else 1
            for step in range(1, steps + 1):
                fraction = step / steps

                def apply_gain(value=fraction):
                    self.narration_gain_envelope = start_gain + (target_gain - start_gain) * value
                    self._apply_all_player_gains()

                self.narration_gain_handles.append(self.schedule_callback(duration * fraction, apply_gain))
        else:
            self.narration_gain_envelope = target_gain
        if player is None:
            return
        if was_playing != now_playing:
            if now_playing:
                self._fade(None, player, self.config.audio_crossfade_seconds)
            else:
                self._fade(player, None, self.config.audio_crossfade_seconds)
        else:
            self._apply_all_player_gains()

    def _slot_for_player(self, player) -> Optional[int]:
        for index, candidate in enumerate(self.players):
            if candidate is player:
                return index
        return None

    def _set_player_envelope(self, player, envelope: float) -> None:
        slot = self._slot_for_player(player)
        if slot is None:
            return
        self.fade_envelopes[slot] = max(0.0, min(1.0, float(envelope)))
        self._apply_player_gain(slot)

    def _apply_player_gain(self, slot: int) -> None:
        player = self.players[slot]
        if player is None:
            return
        gain = self._target_gain() * self.fade_envelopes[slot] if self.effective_playing else 0.0
        player.setVolume_(max(0.0, min(1.0, gain)))

    def _apply_all_player_gains(self) -> None:
        for slot in range(len(self.players)):
            self._apply_player_gain(slot)

    def _reconstruct_through(self, row_index: int) -> int:
        self.control_enabled = True
        self.volume_level = 9
        self.queue_resume_index = None
        self.queue_resume_seconds = None
        if self.transport is not None:
            self.transport.reset()
        for index in sorted(key for key in self.directives if key <= int(row_index)):
            self._execute_directive(self.directives[index], switch_player=False, show_status=False)
        if self.transport is not None and self.transport.current_index is not None:
            return self.transport.current_index
        return 0

    def _execute_directive(self, directive: MusicDirective, switch_player: bool, show_status: bool) -> None:
        if self.transport is None or self.playlist is None:
            return
        actions = list(directive.actions)
        consumed: set[int] = set()
        pending_targets: list[int] = []
        transport_commands = {
            "jump", "continue", "loop_line", "loop_one", "loop_range", "loop_album", "loop_all"
        }

        def flush_targets() -> None:
            if not pending_targets:
                return
            return_index = None
            if self.transport.mode == "queue":
                return_index = self.transport.continuation_index
            elif switch_player:
                return_index = self.current_index
                self._remember_queue_resume_position(return_index)
            else:
                return_index = self.transport.current_index
            target = self.transport.set_queue(tuple(pending_targets), return_index=return_index)
            pending_targets.clear()
            self._activate_transport(target, switch_player)

        for position, action in enumerate(actions):
            if position in consumed:
                continue
            kind = action.kind
            if kind in {"target_label", "target_path"}:
                target = self._resolve_target(action)
                if target is not None:
                    pending_targets.append(target)
                continue
            # Bare targets form a queue, but that queue takes effect before
            # the next command so directive order remains observable.
            flush_targets()
            if kind == "on":
                if switch_player:
                    self._set_control_enabled(True)
                else:
                    self.control_enabled = True
                continue
            if kind == "off":
                if switch_player:
                    self._set_control_enabled(False)
                else:
                    self.control_enabled = False
                continue
            if kind == "volume_up":
                self._set_volume_level(self.volume_level + 1, show_status)
                continue
            if kind == "volume_down":
                self._set_volume_level(self.volume_level - 1, show_status)
                continue
            if kind == "volume":
                self._set_volume_level(int(action.value), show_status)
                continue

            self._clear_queue_resume_position()
            target = None
            if kind == "jump":
                target = self.playlist.index_for_label(action.value)
                if target is None:
                    self._warn_once(f"music label ${action.value} is not present in the playlist")
                else:
                    target = self.transport.set_playlist(target)
            elif kind == "continue":
                self.transport.continue_normally()
            elif kind == "loop_one":
                current = self.transport.current_index
                if current is None:
                    current = self.current_index
                if current is None:
                    self._warn_once("#LOOPONE has no previously played title")
                else:
                    target = self.transport.set_loop("loop_one", (current,))
            elif kind == "loop_all":
                target = self.transport.set_loop("loop_all", tuple(range(len(self.playlist.files))))
            elif kind == "loop_range":
                first_label, last_label = action.value
                first = self.playlist.index_for_label(first_label)
                last = self.playlist.index_for_label(last_label)
                if first is None or last is None:
                    self._warn_once(f"#LOOPRANGE labels not found: ${first_label} ${last_label}")
                elif first > last:
                    self._warn_once(f"#LOOPRANGE starts after its end: ${first_label} ${last_label}")
                else:
                    target = self.transport.set_loop("loop_range", tuple(range(first, last + 1)))
            elif kind == "loop_line":
                indexes = []
                for later, candidate in enumerate(actions[position + 1 :], start=position + 1):
                    if candidate.kind in transport_commands:
                        break
                    if candidate.kind not in {"target_label", "target_path"}:
                        continue
                    consumed.add(later)
                    resolved = self._resolve_target(candidate)
                    if resolved is not None:
                        indexes.append(resolved)
                if not indexes:
                    self._warn_once("#LOOPLINE requires at least one later label or pathname")
                else:
                    target = self.transport.set_loop("loop_line", indexes)
            elif kind == "loop_album":
                explicit = None
                for later, candidate in enumerate(actions[position + 1 :], start=position + 1):
                    if candidate.kind in transport_commands:
                        break
                    if candidate.kind in {"target_label", "target_path"}:
                        consumed.add(later)
                        explicit = self._resolve_target(candidate)
                        break
                indexes = (
                    self.playlist.album_for_target(explicit)
                    if explicit is not None
                    else self.playlist.next_album(self.transport.current_index)
                )
                if not indexes:
                    self._warn_once("#LOOPALBUM could not resolve a non-root album")
                else:
                    target = self.transport.set_loop("loop_album", indexes)
            self._activate_transport(target, switch_player)
        flush_targets()

    def _remember_queue_resume_position(self, return_index: Optional[int]) -> None:
        """Remember where normal playlist playback was interrupted by a queue."""
        if self.transport is not None and self.transport.mode == "queue":
            return
        self.queue_resume_index = return_index
        self.queue_resume_seconds = None
        player = self._player()
        if player is None or return_index is None:
            return
        seconds = self._current_seconds(player)
        if seconds is not None and self.effective_playing:
            seconds += self._effective_crossfade(player)
        self.queue_resume_seconds = seconds

    def _clear_queue_resume_position(self) -> None:
        self.queue_resume_index = None
        self.queue_resume_seconds = None

    def _apply_gate_transition(self, was_playing: bool) -> None:
        """Fade the retained title when the effective audio gate changes."""
        now_playing = self.effective_playing
        player = self._player()
        if player is None or was_playing == now_playing:
            return
        if now_playing:
            self._fade(None, player, self.config.audio_crossfade_seconds)
        else:
            self._fade(player, None, self.config.audio_crossfade_seconds)

    def _set_control_enabled(self, enabled: bool) -> None:
        was_playing = self.effective_playing
        self.control_enabled = bool(enabled)
        self._apply_gate_transition(was_playing)

    def _new_player(self, index: int):
        path = self.playlist.files[index]
        player = AVPlayer.playerWithURL_(NSURL.fileURLWithPath_(str(path)))
        player.setVolume_(0.0)
        return player

    def _duration_seconds(self, player) -> Optional[float]:
        try:
            item = player.currentItem()
            seconds = float(CMTimeGetSeconds(item.duration())) if item is not None and CMTimeGetSeconds is not None else math.nan
            return seconds if math.isfinite(seconds) and seconds > 0 else None
        except Exception:
            return None

    def _current_seconds(self, player) -> Optional[float]:
        try:
            seconds = float(CMTimeGetSeconds(player.currentTime())) if CMTimeGetSeconds is not None else math.nan
            return seconds if math.isfinite(seconds) and seconds >= 0 else None
        except Exception:
            return None

    def _cancel_fades(self, preserve=()) -> None:
        for handle in self.fade_handles:
            handle.cancel()
        self.fade_handles.clear()
        retained = {id(player) for player in preserve if player is not None}
        for player in self.players:
            if player is None or id(player) in retained:
                continue
            try:
                player.setVolume_(0.0)
                player.pause()
            except Exception:
                pass

    def _fade(self, outgoing, incoming, seconds: float, pause_outgoing=True) -> None:
        self._cancel_fades((outgoing, incoming))
        duration = max(0.0, float(seconds))
        outgoing_start = 1.0
        outgoing_slot = self._slot_for_player(outgoing)
        if outgoing_slot is not None:
            outgoing_start = self.fade_envelopes[outgoing_slot]
        incoming_start = 0.0
        incoming_slot = self._slot_for_player(incoming)
        if incoming_slot is not None:
            incoming_start = self.fade_envelopes[incoming_slot]
        if duration <= 0.0:
            if outgoing is not None:
                self._set_player_envelope(outgoing, 0.0)
                if pause_outgoing:
                    outgoing.pause()
            if incoming is not None:
                self._set_player_envelope(incoming, 1.0)
                if self.effective_playing:
                    incoming.play()
            return
        steps = max(2, min(40, int(math.ceil(duration / 0.05))))
        if incoming is not None and self.effective_playing:
            incoming.play()
        for step in range(1, steps + 1):
            fraction = step / steps

            def apply_fade(value=fraction, final=step == steps):
                if self.disposed:
                    return
                if outgoing is not None:
                    self._set_player_envelope(outgoing, outgoing_start * max(0.0, 1.0 - value))
                    if final and pause_outgoing:
                        outgoing.pause()
                if incoming is not None:
                    self._set_player_envelope(
                        incoming,
                        incoming_start + (1.0 - incoming_start) * value,
                    )

            self.fade_handles.append(self.schedule_callback(duration * fraction, apply_fade))

    def _effective_crossfade(self, outgoing) -> float:
        fade = max(0.0, float(self.config.audio_crossfade_seconds))
        duration = self._duration_seconds(outgoing) if outgoing is not None else None
        return min(fade, duration / 2.0) if duration is not None else fade

    def _switch_to(
        self,
        index: int,
        immediate: bool = False,
        resume_seconds: Optional[float] = None,
        fade_in_from_silence: bool = False,
    ) -> None:
        if not self.available or not 0 <= index < len(self.playlist.files):
            return
        outgoing = self._player()
        new_slot = 1 - self.active_slot
        incoming = self._new_player(index)
        if resume_seconds is not None and CMTimeMake is not None:
            try:
                milliseconds = max(0, int(round(float(resume_seconds) * 1000.0)))
                incoming.seekToTime_(CMTimeMake(milliseconds, 1000))
            except Exception as exc:
                self._warn_once(f"could not restore music playback position: {exc}")
        self.players[new_slot] = incoming
        self.fade_envelopes[new_slot] = 0.0
        self.active_slot = new_slot
        self.current_index = index
        if fade_in_from_silence:
            fade = max(0.0, float(self.config.audio_crossfade_seconds))
        else:
            fade = 0.0 if immediate or outgoing is None else self._effective_crossfade(outgoing)
        self._fade(outgoing, incoming, fade)
        old_slot = 1 - self.active_slot

        def release_outgoing():
            old = self.players[old_slot]
            if old is outgoing:
                try:
                    old.pause()
                except Exception:
                    pass
                self.players[old_slot] = None
                self.fade_envelopes[old_slot] = 0.0

        self.fade_handles.append(self.schedule_callback(fade + 0.05, release_outgoing))

    def _schedule_poll(self) -> None:
        if self.disposed:
            return
        self.poll_handle = self.schedule_callback(0.25, self._poll)

    def _poll(self) -> None:
        self.poll_handle = None
        if self.disposed:
            return
        player = self._player()
        if self.effective_playing and player is not None and self.current_index is not None:
            duration = self._duration_seconds(player)
            current = self._current_seconds(player)
            fade = self._effective_crossfade(player)
            if duration is not None and current is not None and current >= max(0.0, duration - fade - 0.05):
                was_queue = self.transport is not None and self.transport.mode == "queue"
                target = self.transport.next_index() if self.transport is not None else None
                if target is not None:
                    queue_completed = was_queue and self.transport.mode == "playlist"
                    resume_seconds = (
                        self.queue_resume_seconds
                        if queue_completed and target == self.queue_resume_index
                        else None
                    )
                    self._switch_to(target, resume_seconds=resume_seconds)
                    if queue_completed:
                        self._clear_queue_resume_position()
        self._schedule_poll()

    def toggle(self) -> None:
        if not self.available:
            self.overlay_callback("No audio available", 2.0)
            return
        self.user_enabled = not self.user_enabled
        player = self._player()
        if self.user_enabled:
            if self.effective_playing and player is not None:
                self._fade(None, player, self.config.audio_crossfade_seconds)
            self.overlay_callback("Audio On" if self.control_enabled else "Audio Off (#OFF)", 2.0)
        else:
            self._fade(player, None, self.config.audio_crossfade_seconds)
            self.overlay_callback("Audio Off", 2.0)

    def set_slideshow_paused(self, paused: bool) -> None:
        self._set_temporary_pause("slideshow_paused", paused)

    def set_video_active(self, active: bool) -> None:
        self._set_temporary_pause("video_paused", active)

    def _set_temporary_pause(self, attribute: str, value: bool) -> None:
        was_playing = self.effective_playing
        setattr(self, attribute, bool(value))
        now_playing = self.effective_playing
        player = self._player()
        if player is None or was_playing == now_playing:
            return
        if now_playing:
            self._fade(None, player, self.config.audio_crossfade_seconds)
        else:
            self._fade(player, None, self.config.audio_crossfade_seconds)

    def dispose(self) -> None:
        self.disposed = True
        if self.poll_handle is not None:
            self.poll_handle.cancel()
            self.poll_handle = None
        self._cancel_fades()
        for handle in getattr(self, "narration_gain_handles", []):
            handle.cancel()
        self.narration_gain_handles = []
        for player in self.players:
            if player is not None:
                try:
                    player.pause()
                    player.setVolume_(0.0)
                except Exception:
                    pass
        self.players = [None, None]


class NarrationController:
    """Finite narrator sequences driven by explicit ``#NARRATOR:`` rows."""

    def __init__(self, config, control_lines, schedule_callback, overlay_callback, active_callback):
        self.config = config
        self.schedule_callback = schedule_callback
        self.overlay_callback = overlay_callback
        self.active_callback = active_callback
        narration_playlist = config.narration_playlist
        if narration_playlist is None and config.narration_source is not None:
            adventure_name = config.inputlist.stem
            if adventure_name.casefold().endswith("-sorted"):
                adventure_name = adventure_name[:-7]
            candidate = config.narration_source / f"{adventure_name}.playlist"
            narration_playlist = candidate if candidate.is_file() else None
        self.playlist_path = narration_playlist
        self.playlist = (
            load_audio_playlist(config.narration_source, narration_playlist)
            if config.narration_source
            else None
        )
        self.directives = {}
        for index, line in enumerate(control_lines):
            if not is_narrator_directive(line):
                continue
            try:
                directive = parse_narrator_directive(line)
            except AudioSelectionSyntaxError as exc:
                warn_message(f"control line {index + 1}: {exc}")
                continue
            if directive is not None:
                self.directives[index] = directive
        self.players = [None, None]
        self.active_slot = 0
        self.sequence = ()
        self.fade_envelopes = [0.0, 0.0]
        self.sequence_position = 0
        self.current_index = None
        self.paused = False
        self.user_enabled = True
        self.active = False
        self.last_control_row = -1
        self.poll_handle = None
        self.fade_handles = []
        self.disposed = False
        self.warned = set()
        if self.playlist is not None:
            for warning in self.playlist.warnings:
                self._warn_once(f"Narration: {warning}")

    @property
    def available(self):
        return bool(AVKIT_VIDEO_AVAILABLE and AVPlayer is not None and self.playlist and self.playlist.files)

    def _warn_once(self, message):
        key = str(message).casefold()
        if key not in self.warned:
            self.warned.add(key)
            warn_message(message)

    def _player(self):
        return self.players[self.active_slot]

    def _duration_seconds(self, player):
        try:
            item = player.currentItem()
            seconds = float(CMTimeGetSeconds(item.duration())) if item is not None and CMTimeGetSeconds else math.nan
            return seconds if math.isfinite(seconds) and seconds > 0 else None
        except Exception:
            return None

    def _current_seconds(self, player):
        try:
            seconds = float(CMTimeGetSeconds(player.currentTime())) if CMTimeGetSeconds else math.nan
            return seconds if math.isfinite(seconds) and seconds >= 0 else None
        except Exception:
            return None

    def _gain(self):
        return max(0.0, min(100.0, float(self.config.narration_volume_percent))) / 100.0 * playback_audio_gain(self.config)

    def _set_player_envelope(self, player, envelope):
        if player is None:
            return
        envelope = max(0.0, min(1.0, float(envelope)))
        slot = next((index for index, candidate in enumerate(self.players) if candidate is player), None)
        if slot is None:
            return
        self.fade_envelopes[slot] = envelope
        player.setVolume_(self._gain() * envelope if not self.paused and self.user_enabled else 0.0)

    def refresh_volume(self):
        """Reapply the master level without restarting narration or its crossfade."""
        for slot, player in enumerate(self.players):
            if player is not None:
                self._set_player_envelope(player, self.fade_envelopes[slot])

    def _cancel_fades(self):
        for handle in self.fade_handles:
            handle.cancel()
        self.fade_handles.clear()

    def _set_active(self, active):
        active = bool(active)
        if active == self.active:
            return
        self.active = active
        self.active_callback(active)

    def _fade_players(self, outgoing, incoming, duration):
        self._cancel_fades()
        duration = max(0.0, min(5.0, float(duration)))
        if incoming is not None and not self.paused and self.user_enabled:
            incoming.play()
        if duration <= 0:
            if outgoing is not None:
                self._set_player_envelope(outgoing, 0.0)
                outgoing.pause()
            if incoming is not None:
                self._set_player_envelope(incoming, 1.0)
            return
        steps = max(2, min(20, int(math.ceil(duration / 0.05))))
        for step in range(1, steps + 1):
            fraction = step / steps

            def apply(value=fraction, final=step == steps):
                if self.disposed:
                    return
                if outgoing is not None:
                    self._set_player_envelope(outgoing, 1.0 - value)
                    if final:
                        outgoing.pause()
                if incoming is not None:
                    self._set_player_envelope(incoming, value)

            self.fade_handles.append(self.schedule_callback(duration * fraction, apply))

    def _switch_to(self, index, resume_seconds=None):
        if not self.available or not 0 <= int(index) < len(self.playlist.files):
            return
        outgoing = self._player()
        new_slot = 1 - self.active_slot
        incoming = AVPlayer.playerWithURL_(NSURL.fileURLWithPath_(str(self.playlist.files[int(index)])))
        incoming.setVolume_(0.0)
        if resume_seconds is not None and CMTimeMake is not None:
            try:
                incoming.seekToTime_(CMTimeMake(max(0, int(float(resume_seconds) * 1000)), 1000))
            except Exception as exc:
                self._warn_once(f"Could not restore narration position: {exc}")
        self.players[new_slot] = incoming
        self.fade_envelopes[new_slot] = 0.0
        self.active_slot = new_slot
        self.current_index = int(index)
        self._set_active(True)
        fade = float(self.config.narration_transition_seconds) if outgoing is not None else 0.0
        self._fade_players(outgoing, incoming, fade)
        old_slot = 1 - self.active_slot

        def release_old():
            if self.players[old_slot] is outgoing:
                self.players[old_slot] = None

        self.fade_handles.append(self.schedule_callback(fade + 0.05, release_old))

    def _finish(self):
        player = self._player()
        fade = float(self.config.narration_transition_seconds)
        self._fade_players(player, None, fade)

        def complete():
            if self.disposed:
                return
            self.players = [None, None]
            self.current_index = None
            self.sequence = ()
            self.sequence_position = 0
            self._set_active(False)

        self.fade_handles.append(self.schedule_callback(fade + 0.05, complete))

    def execute(self, directive):
        if not self.available:
            return
        indexes, warnings = resolve_audio_selection(self.playlist, directive)
        for warning in warnings:
            self._warn_once(f"Narration: {warning}")
        if not indexes:
            return
        self.sequence = indexes
        self.sequence_position = 0
        self._switch_to(indexes[0])
        self._schedule_poll()

    def synchronize_row(self, row_index):
        row_index = int(row_index)
        if row_index < self.last_control_row:
            self.last_control_row = row_index
            return
        for index in range(self.last_control_row + 1, row_index + 1):
            directive = self.directives.get(index)
            if directive is not None:
                self.execute(directive)
        self.last_control_row = row_index

    def repeat_row(self, row_index):
        directive = self.directives.get(int(row_index))
        if directive is not None:
            self.execute(directive)

    def _schedule_poll(self):
        if self.poll_handle is None and not self.disposed:
            self.poll_handle = self.schedule_callback(0.25, self._poll)

    def _poll(self):
        self.poll_handle = None
        if self.disposed:
            return
        player = self._player()
        if self.active and not self.paused and player is not None:
            duration = self._duration_seconds(player)
            current = self._current_seconds(player)
            if duration is not None and current is not None and current >= duration - 0.1:
                if self.sequence_position + 1 < len(self.sequence):
                    self.sequence_position += 1
                    self._switch_to(self.sequence[self.sequence_position])
                else:
                    self._finish()
                    return
        if self.active:
            self._schedule_poll()

    def set_slideshow_paused(self, paused):
        self.paused = bool(paused)
        player = self._player()
        if player is None:
            return
        if self.paused:
            player.pause()
            player.setVolume_(0.0)
        elif self.user_enabled:
            self._set_player_envelope(player, 1.0)
            player.play()

    def set_user_enabled(self, enabled):
        self.user_enabled = bool(enabled)
        player = self._player()
        if player is None:
            return
        if self.user_enabled and not self.paused:
            self._set_player_envelope(player, 1.0)
            player.play()
        else:
            player.setVolume_(0.0)
            player.pause()

    def resume_state_snapshot(self):
        if not self.active or self.current_index is None or self.playlist is None:
            return None
        return {
            "version": 1,
            "playlist": str(self.playlist_path or ""),
            "current_file": str(self.playlist.files[self.current_index]),
            "elapsed_seconds": self._current_seconds(self._player()),
            "sequence": [str(self.playlist.files[index]) for index in self.sequence],
            "sequence_position": self.sequence_position,
            "user_enabled": self.user_enabled,
        }

    def restore_state(self, payload):
        if not self.available or not isinstance(payload, dict) or payload.get("version") != 1:
            return False
        saved_playlist = str(payload.get("playlist") or "").strip()
        if saved_playlist and self.playlist_path is not None:
            if Path(saved_playlist).expanduser().resolve(strict=False) != Path(self.playlist_path).resolve(strict=False):
                return False
        sequence = []
        for path in payload.get("sequence", []):
            index = self.playlist.index_for_path(path)
            if index is None:
                return False
            sequence.append(index)
        current = self.playlist.index_for_path(payload.get("current_file"))
        if current is None or not sequence:
            return False
        self.sequence = tuple(sequence)
        self.sequence_position = max(0, min(int(payload.get("sequence_position", 0)), len(sequence) - 1))
        self.user_enabled = bool(payload.get("user_enabled", True))
        self._switch_to(current, payload.get("elapsed_seconds"))
        self._schedule_poll()
        return True

    def dispose(self):
        self.disposed = True
        if self.poll_handle is not None:
            self.poll_handle.cancel()
            self.poll_handle = None
        self._cancel_fades()
        for player in self.players:
            if player is not None:
                try:
                    player.pause()
                    player.setVolume_(0.0)
                except Exception:
                    pass
        self.players = [None, None]
        self._set_active(False)


class GPSTrackShowApp:
    """Cocoa application controller for the slideshow."""

    def __init__(self, config: Config):
        self.config = config
        object.__setattr__(config, "session_volume_percent", 100.0)
        # Both optional and joined-window launches must expose the same handles,
        # including while resume context is being prepared before window creation.
        self.photo_window = None
        self.map_window = None
        self.photo_presenter: Optional[CocoaImagePresenter] = None
        self.map_presenter: Optional[CocoaImagePresenter] = None
        self.playlist_lines = self._load_playlist_lines()
        self.uses_member_contexts = any(parse_track_context(line) for line in self.playlist_lines)
        self.stages = parse_stage_descriptors(self.playlist_lines)
        self.default_caption_font = CaptionFontState(
            float(config.font_size),
            str(config.font_style),
            str(config.font_family),
        )
        self.caption_by_row, self.font_state_by_row = build_caption_plan(
            self.playlist_lines,
            self.default_caption_font,
        )
        self.active_caption_font = self.default_caption_font
        self.control_directives: dict[int, ControlDirective] = {}
        for row_index, line in enumerate(self.playlist_lines):
            if not is_control_directive(line):
                continue
            try:
                directive = parse_control_directive(line)
            except ControlSyntaxError as exc:
                warn_message(f"control line {row_index + 1}: {exc}")
                continue
            if directive is not None:
                self.control_directives[row_index] = directive
        self.control_labels = {}
        duplicate_labels = []
        for row_index, directive in self.control_directives.items():
            for action in directive.actions:
                if action.kind != "label":
                    continue
                key = control_label_key(action.value)
                if key in self.control_labels:
                    duplicate_labels.append(
                        (str(action.value), self.control_labels[key], row_index)
                    )
                else:
                    self.control_labels[key] = row_index
        for label, first_row, duplicate_row in duplicate_labels:
            warn_message(
                f"duplicate slide-show label ${label} on lines {first_row + 1} and "
                f"{duplicate_row + 1}; the first definition is used"
            )
        self.repeat_ranges = compile_repeat_ranges(
            self.playlist_lines,
            strict=False,
            warning_callback=lambda message: warn_message(
                f"repeated directive ignored: {message}"
            ),
        )
        self.walker_steering_by_row = build_walker_steering_plan(
            self.playlist_lines,
            self.repeat_ranges,
        )
        self.playlist_index = 0
        self.current_date: Optional[str] = None
        self.current_overview_image = None
        self.current_overview_metadata: Optional[dict] = None
        self.current_overview_path: Optional[Path] = None
        self.compact_track_summary_loaded = False
        self.compact_track_summary: Optional[dict] = None
        self.compact_track_summary_path: Optional[Path] = None
        self.summary_tracks_by_map_cache: Optional[dict[str, dict]] = None
        self.stage_start_distance_cache: dict[int, float] = {}
        self.stage_length_cache: dict[str, float] = {}
        self.tour_total_distance_cache: Optional[float] = None
        self.current_stage_overview_image = None
        self.current_track_image = None
        self.current_track_path: Optional[Path] = None
        self.current_track_metadata: Optional[dict] = None
        self.current_elevation_profile_image = None
        self.elevation_profiles_enabled = bool(config.elevation_profile)
        self.dual_screen_route_tracking_enabled = bool(
            config.dual_screen_route_tracking
        )
        self.standard_route_tracking_active = False
        self.time_lapse_current_media_is_video = False
        self.header_mode = normalize_header_mode(config.header_mode)
        # Retained for compatibility with a few layout helpers; visibility is
        # now decided per logical display role rather than globally.
        self.header_visible = self.header_mode != "off"
        self.time_lapse_active = bool(config.time_lapse_stages)
        self.time_lapse_stage: Optional[TimeLapseStage] = None
        self.time_lapse_points: list[dict] = []
        self.time_lapse_progress = 0.0
        self.time_lapse_media_queue: list[tuple[float, int, PhotoListEntry]] = []
        self.time_lapse_media_datetimes: dict[int, datetime] = {}
        self.time_lapse_media_cursor = 0
        self.time_lapse_audio_row_cursor = -1
        self.time_lapse_control_row_cursor = -1
        self.time_lapse_control_deferred = False
        self.time_lapse_handle = None
        self.time_lapse_last_tick = None
        self.time_lapse_navigation_generation = 0
        self.time_lapse_navigation_hold_until = 0.0
        self.time_lapse_current_media: Optional[tuple[int, PhotoListEntry]] = None
        self.time_lapse_media_profile_state: Optional[dict] = None
        self.time_lapse_media_image = None
        self.time_lapse_caption = None
        self.time_lapse_caption_font = None
        self.time_lapse_media_draw_frame = True
        self.time_lapse_media_layout_override = None
        self.time_lapse_media_marker_latlon: Optional[tuple[float, float]] = None
        self.time_lapse_stage_start_marker_latlon: Optional[tuple[float, float]] = None
        self.time_lapse_clock_time: Optional[tuple[int, int]] = None
        self.time_lapse_clock_date_text: Optional[str] = None
        self.time_lapse_place_text: Optional[str] = None
        self.time_lapse_info_text: Optional[str] = None
        self.latest_time_lapse_weather: Optional[dict] = None
        self.time_lapse_stage_start_distance_km = 0.0
        self.time_lapse_media_deadline: Optional[float] = None
        self.time_lapse_media_remaining: Optional[float] = None
        self.time_lapse_video_player = None
        self.narration_video_envelope = 1.0
        self.narration_video_gain_handles = []
        self.time_lapse_video_view = None
        self.time_lapse_video_original_path: Optional[Path] = None
        self.time_lapse_video_playback_path: Optional[Path] = None
        self.time_photo_view = None
        self.time_map_view = None
        self.time_lapse_overview_preview_active = False
        self.time_lapse_overview_inset_active = False
        self.time_lapse_stage_map_preview_active = False
        self.time_lapse_overview_has_been_displayed = False
        self.fullscreen_window_roles: set[str] = set()
        self.first_overview_waiting_for_fullscreen_role: Optional[str] = None
        self.startup_playback_callback: Optional[Callable[[], None]] = None
        self.startup_fullscreen_wait_handle = None
        self.resume_progress_pending = config.resume_progress
        self.resume_media_index_pending = config.resume_media_index
        self.resume_phase_pending = config.resume_phase
        self.resume_track_start_pending = config.resume_track_start
        self.resume_standard_map_index_pending = None
        self.resume_start_pending = config.resume_index is not None
        self.completed_naturally = False
        self.completed_replays = 0
        self.current_phase: Optional[PlaybackPhase] = None
        self.current_stage_index: Optional[int] = None
        self.current_stage_media_position: Optional[int] = None
        self.pending_stage_index: Optional[int] = None
        self.stage_navigation_generation = 0
        self.stage_navigation_preview_handle = None
        self.stage_navigation_commit_handle = None
        self.stage_navigation_header_restore_handle = None
        self.stage_navigation_worker: Optional[threading.Thread] = None
        self.stage_navigation_browsing = False
        self.stage_presentation_cache: OrderedDict[
            tuple[int, bool], StagePresentationCacheEntry
        ] = OrderedDict()
        self.intro_available = config.resume_index is None and config.start_track == 1
        self.intro_was_shown = False
        self.awaiting_intro_start = False
        self.intro_information_image = None
        self.intro_overview_image = None
        self._apply_start_track()
        self.start_playlist_index = self.playlist_index
        self.running = True
        self.manual_mode = config.keypressed
        self.active_callback = None
        self.timer_handles: dict[int, ScheduledCallback] = {}
        self._next_timer_token = 0
        self.window_delegates = []
        self.parked_map_resource = None
        self.retired_map_resources = []
        self.current_state: Optional[DisplayState] = None
        self.current_display_index: Optional[int] = None
        self.pending_display_index: Optional[int] = None
        self.role_targets: dict[str, WindowTarget] = {}
        self.screen_swap = config.window_swap
        self.help_key_down = False
        self.info_key_down = False
        self.transition_key_down = False
        self.fullscreen_active = config.fullscreen
        self.active_photo_presenter: Optional[CocoaImagePresenter] = None
        self.header_state_generation = 0
        self.current_header_state: Optional[SlideshowHeaderState] = None
        self.transition_overlay_deadline = 0.0
        self.transition_overlay_hide_handle = None
        self.help_overlay_hide_handle = None
        self.duration_overlay_hide_handle = None
        self.startup_hint_hide_handle = None
        self.quad_bootstrap_remaining = 0
        self.random_transition_mode = config.transition == Transition.RANDOM
        self.active_transition = random.choice(RANDOM_TRANSITIONS) if self.random_transition_mode else config.transition
        self.initial_duration = float(config.duration)
        self.initial_playback_style = str(config.initial_style)
        self.playback_style_override = None
        self.control_pause_active = False
        self.control_pause_resume_callback = None
        self.control_non_display_limit = max(1000, len(self.playlist_lines) * 2)
        self.control_flow_steps = 0
        self.transition_change_armed = False
        self.paused = False
        self.startup_preview_identity: Optional[str] = None
        self.memory_debug_visible = False
        self.memory_warning_emitted = False
        self.memory_stop_requested = False
        self.memory_current_bytes: Optional[int] = None
        self.memory_peak_bytes = 0
        self.memory_warning_bytes, self.memory_critical_bytes = memory_watchdog_limits()
        self.memory_watchdog_handle = None
        self.owns_run_loop = True
        self.on_quit = None
        self._quit_notified = False
        self.use_normalized_videos = bool(config.use_normalized_videos)
        self.video_normalization_settings = NormalizationSettings(
            target_lufs=config.video_normalization_target_lufs,
            maximum_boost_db=config.video_normalization_max_boost_db,
            true_peak_db=config.video_normalization_true_peak_db,
        )
        self.video_normalization_manifest = load_video_normalization_manifest(config.photodir)
        self.live_state_sequence = 0
        self.settings_request_sequence = 0
        self.settings_display_snapshot = None
        self.live_state_signature = None
        self.command_poll_handle = None
        self.last_command_sequence = -1

        self._reconstruct_control_state_before(
            self.playlist_index,
            config.resume_control_state,
        )

        self.app = NSApplication.sharedApplication()
        self.app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
        debug_print(self.config, f"Application created. photodir={self.config.photodir}")
        debug_print(self.config, f"Input list={self.config.inputlist}")
        debug_print(self.config, f"Loaded {len(self.playlist_lines)} non-empty playlist lines")
        debug_print(self.config, f"Starting at track {self.config.start_track}; playlist index={self.playlist_index}")
        debug_print(self.config, f"Initial mode={'manual' if self.manual_mode else 'automatic'} duration={self.config.duration:.1f}s")
        self._build_windows()
        self.music_controller = BackgroundMusicController(
            self.config,
            self.playlist_lines,
            self.schedule_callback,
            self._show_temporary_status_overlay,
        )
        self.narration_controller = NarrationController(
            self.config,
            self.playlist_lines,
            self.schedule_callback,
            self._show_temporary_status_overlay,
            self._set_narration_active,
        )
        if isinstance(self.config.resume_narration_state, dict):
            if not self.narration_controller.restore_state(self.config.resume_narration_state):
                self._show_temporary_status_overlay(
                    "Saved narration position unavailable; waiting for the next narrator command",
                    3.0,
                )
        self._install_key_monitor()
        signal.signal(signal.SIGINT, self._handle_sigint)
        signal.signal(signal.SIGTERM, self._handle_sigint)

    def _load_playlist_lines(self) -> list[str]:
        lines = []
        for raw_line in self.config.inputlist.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if line:
                lines.append(line)
        self.playlist_track_rows = []
        overview = next((line.partition(":")[2].strip() for line in lines if line.startswith("#Overviewmap:")), "")
        if overview:
            path = resolve_path(self._track_asset_dir(), overview)
            summary = path.with_name(f"{path.stem}-summary.json")
            try:
                self.playlist_track_rows = json.loads(summary.read_text(encoding="utf-8")).get("tracks", [])
            except (OSError, ValueError):
                pass
        lines = filter_hidden_track_lines(lines, self.playlist_track_rows,
                                          getattr(self.config, "include_hidden_tracks", False))
        return lines

    def _track_asset_dir(self) -> Path:
        """Return the directory used for overview and track-map assets."""
        return self.config.trackdir or self.config.photodir

    def _elevation_profile_for_map(self, track_path: Path, metadata: object):
        """Return a profile, falling back to the other map variant's metadata."""
        if not self.elevation_profiles_enabled:
            return None
        if (
            isinstance(metadata, dict)
            and scene_from_metadata(metadata, show_header=False).stage_kind != "gpx_track"
        ):
            return None
        profile_metadata = metadata if isinstance(metadata, dict) else {}
        if not elevation_profile_segments(profile_metadata):
            canonical = track_path.with_name(canonical_track_map_name(track_path.name))
            for prefer_time_lapse in (False, True):
                alternative = resolve_track_map_variant(
                    canonical,
                    prefer_time_lapse=prefer_time_lapse,
                )
                if alternative is None or alternative == track_path:
                    continue
                alternative_metadata = try_read_plot_metadata(
                    alternative.with_suffix(".json")
                )
                if elevation_profile_segments(alternative_metadata):
                    profile_metadata = alternative_metadata
                    break
        if (
            not isinstance(profile_metadata, dict)
            or scene_from_metadata(
                profile_metadata,
                show_header=False,
            ).stage_kind != "gpx_track"
            or not elevation_profile_segments(profile_metadata)
        ):
            return None
        return load_or_create_elevation_profile(track_path, profile_metadata)

    def _current_elevation_profile(self):
        """Return the current GPX-stage profile, generating its cache if needed."""
        if getattr(self, "current_track_path", None) is None:
            return None
        if getattr(self, "current_elevation_profile_image", None) is None:
            self.current_elevation_profile_image = self._elevation_profile_for_map(
                self.current_track_path,
                getattr(self, "current_track_metadata", None),
            )
            stage_index = getattr(self, "current_stage_index", None)
            if stage_index is not None:
                for prefer_time_lapse in (False, True):
                    entry = self._cached_stage_entry(stage_index, prefer_time_lapse)
                    if entry is not None and entry.map_path == self.current_track_path:
                        entry.elevation_profile = self.current_elevation_profile_image
        metadata = getattr(self, "current_track_metadata", None) or {}
        if metadata.get("stage_plan_version"):
            metadata["profile_type_colors"] = self.config.track_type_colors
        color = type_route_color(metadata.get("track_type"), self.config.track_type_colors)
        key = ((metadata.get("stage_geometry_signature"), tuple(metadata.get("block_member_ids", ())),
                tuple(self.config.track_type_colors), tuple(metadata.get("profile_count_tracks", ())),
                tuple(metadata.get("profile_hidden_tracks", ())))
               if metadata.get("stage_plan_version") else (id(metadata), color, track_contributes(metadata)))
        previous = getattr(self, "current_profile_colored_image", None)
        if self.current_elevation_profile_image is not previous or key != getattr(self, "current_profile_color_key", None):
            source = (getattr(self, "current_profile_source_image", None) if self.current_elevation_profile_image is previous
                      else self.current_elevation_profile_image)
            self.current_profile_source_image = source
            self.current_elevation_profile_image = colorized_profile_image(source, metadata, color)
            self.current_profile_colored_image = self.current_elevation_profile_image
            self.current_profile_color_key = key
        return self.current_elevation_profile_image

    def _has_persistent_dual_profile_host(self) -> bool:
        """Return whether a separate non-photo map can host the profile."""
        return bool(
            getattr(self, "map_presenter", None) is not None
            and not getattr(self.config, "join_windows", False)
        )

    def _uses_persistent_dual_profile(self) -> bool:
        return bool(
            self._has_persistent_dual_profile_host()
            and self.elevation_profiles_enabled
        )

    @staticmethod
    def _profile_marker_from_track_state(state: object) -> Optional[tuple[float, float]]:
        """Convert a processed track state to a profile distance/elevation pair."""
        if not isinstance(state, dict):
            return None
        distance = safe_float(
            state.get("profile_distance_km") if state.get("profile_distance_km") is not None
            else state.get("stage_distance_km", state.get("stage_km"))
        )
        elevation = safe_float(state.get("elevation_m"))
        if distance is None:
            return None
        return (distance, elevation) if elevation is not None else (distance, float("nan"))

    def _dual_profile_target_values(
        self,
        map_image,
        map_metadata: object,
        *,
        pilgrim_state: object = None,
        media_state: object = None,
    ) -> dict:
        """Build retained profile fields for one logical secondary-map target."""
        if not self._has_persistent_dual_profile_host():
            return {}
        if not isinstance(self.current_track_metadata, dict):
            return {}
        profile = self._current_elevation_profile() if self.elevation_profiles_enabled else None
        return {
            "map_metadata": map_metadata if isinstance(map_metadata, dict) else None,
            "elevation_profile_image": profile,
            "elevation_profile_metadata": self.current_track_metadata,
            "profile_pilgrim_marker": self._profile_marker_from_track_state(
                pilgrim_state
            ),
            "profile_media_marker": self._profile_marker_from_track_state(media_state),
        }

    def _profile_track_state_at_distance(self, distance_km: float) -> Optional[dict]:
        """Return the profile state nearest one processed stage distance."""
        state = elevation_profile_state_at_distance(
            self.current_track_metadata,
            distance_km,
        )
        if state is None:
            return None
        return {"stage_km": state[0], "elevation_m": state[1]}

    def _stage_map_with_elevation_profile(self, relation: Optional[str] = None):
        """Show profiles on the roomier Time-Lapse map without changing map context."""
        if relation is not None or self.current_track_path is None:
            return self.current_track_image
        canonical = self.current_track_path.with_name(
            canonical_track_map_name(self.current_track_path.name)
        )
        profile_path = (
            resolve_track_map_variant(canonical, prefer_time_lapse=True)
            or self.current_track_path
        )
        profile_map = self.current_track_image
        profile_metadata = self.current_track_metadata
        if profile_path != self.current_track_path:
            try:
                stage_index = getattr(self, "current_stage_index", None)
                if stage_index is None:
                    stage_index = next((index for index, stage in enumerate(self.stages)
                        if canonical_track_map_name(Path(stage.directive.filename).name) == canonical.name), None)
                cache_entry = (
                    self._load_stage_entry(stage_index, True)
                    if stage_index is not None
                    else None
                )
                if cache_entry is not None:
                    profile_metadata = cache_entry.metadata
                    if cache_entry.profile_map_image is None:
                        cache_entry.profile_map_image = draw_dynamic_map_overlay(
                            cache_entry.image,
                            profile_metadata,
                            self.config,
                            show_header=False,
                        )
                    profile_map = cache_entry.profile_map_image
                    profile_path = cache_entry.map_path
                elif stage_index is None:
                    # Startup/resume may prepare a map before it belongs to the
                    # active stage. A cache miss is not an unreadable PNG.
                    profile_metadata = self._load_stage_metadata(profile_path)
                    profile_map = draw_dynamic_map_overlay(load_nsimage(profile_path),
                        profile_metadata, self.config, show_header=False)
                else:
                    raise OSError(f"could not load {profile_path}")
            except Exception as exc:
                warn_message(
                    f"could not load preferred profile map {profile_path.name}: {exc}"
                )
                profile_path = self.current_track_path
                profile_map = self.current_track_image
                profile_metadata = self.current_track_metadata
        profile = self._elevation_profile_for_map(profile_path, profile_metadata)
        if profile is not None:
            profile = colorized_profile_image(profile, profile_metadata,
                type_route_color((profile_metadata or {}).get("track_type"), self.config.track_type_colors))
            profile_map = draw_unframed_media_on_map(profile_map, profile_metadata, profile)
        self.profile_map_display_image = profile_map
        self.profile_map_display_metadata = profile_metadata
        return profile_map

    def _normalized_video_path(self, original_path: Path) -> Optional[Path]:
        return valid_normalized_video(
            self.config.photodir,
            original_path,
            self.video_normalization_settings,
            manifest=self.video_normalization_manifest,
        )

    def _video_playback_path(self, original_path: Path) -> Path:
        if self.use_normalized_videos:
            normalized = self._normalized_video_path(original_path)
            if normalized is not None:
                return normalized
        return original_path

    def _video_gain(self) -> float:
        gain = max(0.0, min(100.0, float(self.config.video_volume_percent))) / 100.0
        return gain * float(getattr(self, "narration_video_envelope", 1.0)) * playback_audio_gain(self.config)

    def _change_audio_volume(self, delta_percent: float) -> None:
        level = max(0.0, min(100.0, float(getattr(self.config, "session_volume_percent", 100.0)) + delta_percent))
        object.__setattr__(self.config, "session_volume_percent", level)
        music = getattr(self, "music_controller", None)
        if music is not None:
            music._apply_all_player_gains()
        narration = getattr(self, "narration_controller", None)
        if narration is not None:
            narration.refresh_volume()
        players = [getattr(self, "time_lapse_video_player", None)]
        for presenter in (getattr(self, "photo_presenter", None), getattr(self, "map_presenter", None),
                          getattr(self, "active_photo_presenter", None)):
            player = getattr(presenter, "video_player", None)
            if player is not None and all(player is not current for current in players):
                players.append(player)
        for player in players:
            if player is not None:
                player.setVolume_(self._video_gain())
        self._show_temporary_status_overlay(f"Playback Volume {level:.0f}%", 1.5)

    def _set_narration_active(self, active: bool) -> None:
        music = getattr(self, "music_controller", None)
        if music is not None:
            music.set_narration_active(active)
        for handle in getattr(self, "narration_video_gain_handles", []):
            handle.cancel()
        self.narration_video_gain_handles = []
        start = float(getattr(self, "narration_video_envelope", 1.0))
        target = (
            max(0.0, min(100.0, float(self.config.narration_video_reduction_percent))) / 100.0
            if active
            else 1.0
        )
        duration = max(0.0, float(self.config.narration_transition_seconds))
        steps = max(1, min(20, int(math.ceil(duration / 0.05)))) if duration else 1
        for step in range(1, steps + 1):
            fraction = step / steps

            def apply_video_gain(value=fraction):
                self.narration_video_envelope = start + (target - start) * value
                gain = self._video_gain()
                presenter = getattr(self, "active_photo_presenter", None)
                if presenter is not None and getattr(presenter, "video_player", None) is not None:
                    presenter.video_player.setVolume_(gain)
                if getattr(self, "time_lapse_video_player", None) is not None:
                    self.time_lapse_video_player.setVolume_(gain)

            self.narration_video_gain_handles.append(self.schedule_callback(duration * fraction, apply_video_gain))

    def _sync_audio_row(self, row_index: int) -> None:
        music = getattr(self, "music_controller", None)
        if music is not None:
            music.synchronize_row(row_index)
        narration = getattr(self, "narration_controller", None)
        if narration is not None:
            narration.synchronize_row(row_index)

    def _toggle_normalized_videos(self) -> None:
        desired = not self.use_normalized_videos
        active_original = None
        presenter = self.active_photo_presenter
        if presenter is not None and getattr(presenter, "video_player", None) is not None:
            active_original = getattr(presenter, "video_original_path", None)
        if active_original is None and self.time_lapse_video_player is not None:
            active_original = self.time_lapse_video_original_path
        replacement = None
        if active_original is not None:
            replacement = self._normalized_video_path(Path(active_original)) if desired else Path(active_original)
            if desired and replacement is None:
                self._show_temporary_status_overlay("No normalized version available", 2.0)
                return
        self.use_normalized_videos = desired
        if active_original is not None and replacement is not None:
            if presenter is not None and getattr(presenter, "video_player", None) is not None:
                presenter.replace_video_source(replacement, self._video_gain())
            elif self.time_lapse_video_player is not None:
                self._replace_time_lapse_video_source(replacement)
        self._show_temporary_status_overlay(
            "Normalized Video Audio On" if desired else "Normalized Video Audio Off",
            2.0,
        )

    def _load_compact_track_summary(self) -> Optional[dict]:
        """Load one compact summary instead of opening every stage sidecar."""
        if getattr(self, "compact_track_summary_loaded", False):
            return getattr(self, "compact_track_summary", None)
        self.compact_track_summary_loaded = True
        self.compact_track_summary = None
        self.compact_track_summary_path = None
        candidates = []
        current_overview_path = getattr(self, "current_overview_path", None)
        if current_overview_path is not None:
            candidates.append(
                current_overview_path.with_name(
                    f"{current_overview_path.stem}-summary.json"
                )
            )
        for candidate in candidates:
            if not candidate.is_file():
                continue
            try:
                payload = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                warn_message(f"could not read compact track summary {candidate}: {exc}")
                continue
            if isinstance(payload, dict) and isinstance(payload.get("tracks"), list):
                self.compact_track_summary = payload
                self.compact_track_summary_path = candidate
                return payload
        if (
            isinstance(getattr(self, "current_overview_metadata", None), dict)
            and isinstance(self.current_overview_metadata.get("tracks"), list)
        ):
            self.compact_track_summary = {
                "tracks": self.current_overview_metadata["tracks"]
            }
        return self.compact_track_summary

    def _load_stage_metadata(self, track_path: Path) -> Optional[dict]:
        """Combine map geometry with current map-independent track data."""
        row = self._summary_tracks_by_map_filename().get(
            canonical_track_map_name(track_path.name)
        )
        if row is None:
            row = {"_stage_tracks": (self._load_compact_track_summary() or {}).get("tracks", [])}
        return combined_stage_metadata(
            track_path,
            row,
            self.compact_track_summary_path,
            include_hidden=getattr(self.config, "include_hidden_tracks", False),
        )

    def _summary_tracks_by_map_filename(self) -> dict[str, dict]:
        """Index compact track rows by their canonical Standard map filename."""
        cached = getattr(self, "summary_tracks_by_map_cache", None)
        if cached is not None:
            return cached
        summary = self._load_compact_track_summary()
        rows = summary.get("tracks") if isinstance(summary, dict) else None
        if not isinstance(rows, list):
            self.summary_tracks_by_map_cache = {}
            return {}
        result = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            for key in (
                "track_plot_image_filename",
                "track_plot_time_lapse_image_filename",
            ):
                filename = row.get(key)
                if isinstance(filename, str) and filename.strip():
                    result[canonical_track_map_name(Path(filename).name)] = {**row, "_stage_tracks": rows}
        for stage in summary.get("stages", []):
            if not isinstance(stage, dict):
                continue
            filename = stage.get("track_plot_image_filename")
            if isinstance(filename, str) and filename.strip():
                key = canonical_track_map_name(Path(filename).name)
                result[key] = {**result.get(key, {}), **stage, "_stage_tracks": rows}
        self.summary_tracks_by_map_cache = result
        return result

    @staticmethod
    def _path_signature(path: Optional[Path]) -> tuple:
        if path is None:
            return ()
        try:
            stat = path.stat()
        except OSError:
            return (str(path), None, None)
        return (str(path), int(stat.st_size), int(stat.st_mtime_ns))

    def _stage_asset_signature(self, track_path: Path, summary_row: object) -> tuple:
        derived_path = None
        if isinstance(summary_row, dict):
            relative = summary_row.get("track_data_sidecar")
            if isinstance(relative, str) and self.compact_track_summary_path is not None:
                derived_path = Path(relative).expanduser()
                if not derived_path.is_absolute():
                    derived_path = self.compact_track_summary_path.parent / derived_path
        return (
            self._path_signature(track_path),
            self._path_signature(track_path.with_suffix(".json")),
            self._path_signature(derived_path),
            self._path_signature(getattr(self, "compact_track_summary_path", None)),
            self._path_signature(self.config.inputlist),
            (
                tuple(getattr(self.config, "route_color", ())),
                tuple(getattr(self.config, "track_type_colors", ())),
                float(getattr(self.config, "route_width", 0.0)),
                str(getattr(self.config, "gpx_overlay_mode", "line")),
                tuple(getattr(self.config, "dot_color", ())),
                int(getattr(self.config, "dot_size", 0)),
                float(getattr(self.config, "arrow_length", 0.0)),
                bool(getattr(self.config, "clock", True)),
                str(getattr(self.config, "track_title_mode", "endpoint_places")),
                str(getattr(self.config, "track_name_prefix", "")),
            ),
        )

    def _cached_stage_entry(
        self,
        stage_index: int,
        prefer_time_lapse: bool,
    ) -> Optional[StagePresentationCacheEntry]:
        key = (int(stage_index), bool(prefer_time_lapse))
        entry = self.stage_presentation_cache.get(key)
        if entry is None:
            return None
        row = self._summary_tracks_by_map_filename().get(
            canonical_track_map_name(entry.map_path.name)
        )
        if entry.signature != self._stage_asset_signature(entry.map_path, row):
            self.stage_presentation_cache.pop(key, None)
            return None
        self.stage_presentation_cache.move_to_end(key)
        return entry

    def _store_stage_entry(
        self,
        stage_index: int,
        prefer_time_lapse: bool,
        entry: StagePresentationCacheEntry,
    ) -> StagePresentationCacheEntry:
        key = (int(stage_index), bool(prefer_time_lapse))
        self.stage_presentation_cache[key] = entry
        self.stage_presentation_cache.move_to_end(key)
        while len({cache_key[0] for cache_key in self.stage_presentation_cache}) > STAGE_PRESENTATION_CACHE_SIZE:
            oldest_stage = next(iter(self.stage_presentation_cache))[0]
            for cache_key in tuple(self.stage_presentation_cache):
                if cache_key[0] == oldest_stage:
                    self.stage_presentation_cache.pop(cache_key, None)
        return entry

    def _load_stage_entry(
        self,
        stage_index: int,
        prefer_time_lapse: bool,
    ) -> Optional[StagePresentationCacheEntry]:
        entry = self._cached_stage_entry(stage_index, prefer_time_lapse)
        if entry is not None:
            return entry
        if not 0 <= stage_index < len(self.stages):
            return None
        stage = self.stages[stage_index]
        canonical = resolve_path(self._track_asset_dir(), stage.directive.filename)
        track_path = (
            resolve_track_map_variant(
                canonical,
                prefer_time_lapse=prefer_time_lapse,
            )
            or canonical
        )
        row = self._summary_tracks_by_map_filename().get(
            canonical_track_map_name(track_path.name)
        )
        if row is None:
            row = {"_stage_tracks": (self._load_compact_track_summary() or {}).get("tracks", [])}
        signature = self._stage_asset_signature(track_path, row)
        shared = next((entry for entry in self.stage_presentation_cache.values()
                       if entry.map_path == track_path and entry.signature == signature), None)
        if shared is not None:
            image, metadata = shared.image, shared.metadata
        else:
            try:
                image = load_nsimage(track_path)
            except Exception as exc:
                warn_message(f"could not load stage map {track_path}: {exc}")
                return None
            metadata = combined_stage_metadata(track_path, row, self.compact_track_summary_path,
                                               include_hidden=getattr(self.config, "include_hidden_tracks", False))
        metadata = shared_stage_block_metadata(metadata, self.playlist_lines,
                                              stage.map_index, stage.next_index)
        return self._store_stage_entry(
            stage_index,
            prefer_time_lapse,
            StagePresentationCacheEntry(
                signature=signature,
                map_path=track_path,
                image=image,
                metadata=metadata,
            ),
        )

    @staticmethod
    def _summary_track_length(row: object) -> float:
        """Read a distance from compact modern or localized summary fields."""
        if not isinstance(row, dict):
            return 0.0
        for key in ("track_length_km", "length_km", "laenge_km"):
            value = safe_float(row.get(key))
            if value is not None and value >= 0.0:
                return value
        return 0.0

    def _attach_time_lapse_view(self, host_view, role: str):
        view = TimeLapseMapView.alloc().initWithFrame_(host_view.bounds())
        view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        view.setHidden_(True)
        host_view.addSubview_(view)
        if role == "photo":
            self.time_photo_view = view
        else:
            self.time_map_view = view
        return view

    def _apply_start_track(self) -> None:
        """Move to an exact resume row or the requested Nth track map."""
        resume_index = self.config.resume_index
        if resume_index is not None and 0 <= resume_index < len(self.playlist_lines):
            if self.time_lapse_active:
                resume_line = self.playlist_lines[resume_index]
                if parse_map_directive(resume_line) is None:
                    if not resume_line.startswith("#"):
                        self.resume_media_index_pending = resume_index
                        resume_index = next(
                            (
                                index
                                for index in range(resume_index, -1, -1)
                                if parse_map_directive(self.playlist_lines[index]) is not None
                            ),
                            None,
                        )
            elif (
                self.resume_media_index_pending is not None
                and 0 <= self.resume_media_index_pending < len(self.playlist_lines)
                and not self.playlist_lines[self.resume_media_index_pending].startswith("#")
            ):
                resume_index = self.resume_media_index_pending
            if not self.time_lapse_active and not self.playlist_lines[resume_index].startswith("#"):
                self.resume_standard_map_index_pending = next(
                    (
                        index
                        for index in range(resume_index, -1, -1)
                        if parse_map_directive(self.playlist_lines[index]) is not None
                    ),
                    None,
                )
            if resume_index is not None:
                self._prime_context_before_index(resume_index)
                self.playlist_index = resume_index
                return
        self.resume_start_pending = False
        self.resume_progress_pending = None
        self.resume_media_index_pending = None
        self.resume_standard_map_index_pending = None
        start_index = self._find_track_start_index(self.config.start_track)
        if start_index is None:
            track_count = sum(1 for line in self.playlist_lines if is_normal_map_directive(line))
            warn_message(
                f"--start {self.config.start_track} requested, but only {track_count} track maps were found; starting at the beginning"
            )
            return
        self._prime_context_before_index(start_index)
        self.playlist_index = start_index

    def _find_track_start_index(self, track_number: int) -> Optional[int]:
        """Return the playlist index of the requested 1-based #Map entry."""
        seen_tracks = 0
        for index, line in enumerate(self.playlist_lines):
            if is_normal_map_directive(line):
                seen_tracks += 1
                if seen_tracks == track_number:
                    return index
        return None

    def _prime_context_before_index(self, start_index: int) -> None:
        """Load overview/date context that would have been seen before start_index."""
        overview_filename = None
        date_text = None
        for line in self.playlist_lines[:start_index]:
            content = line.strip()
            if content.startswith("#Overviewmap:"):
                overview_filename = content.partition(":")[2].strip()
            elif content.startswith("#Datum:"):
                date_text = content.partition(":")[2].strip()
        self.current_date = date_text
        if overview_filename is not None:
            self._handle_overview(overview_filename)

    def _install_key_monitor(self) -> None:
        def handler(event):
            chars = event.charactersIgnoringModifiers()
            raw_chars = event.characters()
            modifier_flags = event.modifierFlags() if hasattr(event, "modifierFlags") else 0
            command_pressed = bool(modifier_flags & NSEventModifierFlagCommand)
            control_pressed = bool(modifier_flags & NSEventModifierFlagControl)
            if chars in {"q", "Q", "\x1b"} or raw_chars in {"q", "Q", "\x1b"}:
                self.schedule_callback(0.0, self.quit)
                return None
            if chars in {"m", "M"} or raw_chars in {"m", "M"}:
                self._toggle_mode()
                return None
            if chars in {"c", "C"} or raw_chars in {"c", "C"}:
                self._toggle_clock()
                return None
            if chars in {"s", "S"} or raw_chars in {"s", "S"}:
                self._publish_settings_request()
                return None
            if chars in {"e", "E"} or raw_chars in {"e", "E"}:
                self._toggle_elevation_profiles()
                return None
            if chars in {"g", "G"} or raw_chars in {"g", "G"}:
                self._toggle_dual_screen_route_tracking()
                return None
            if chars in {"z", "Z"} or raw_chars in {"z", "Z"}:
                self._toggle_time_lapse_media_layout()
                return None
            if chars in {"a", "A"} or raw_chars in {"a", "A"}:
                if self.music_controller.available:
                    self.music_controller.toggle()
                    enabled = self.music_controller.user_enabled
                elif self.narration_controller.available:
                    enabled = not self.narration_controller.user_enabled
                    self.music_controller.user_enabled = enabled
                    self._show_temporary_status_overlay("Audio On" if enabled else "Audio Off", 2.0)
                else:
                    self._show_temporary_status_overlay("No audio available", 2.0)
                    return None
                self.narration_controller.set_user_enabled(enabled)
                return None
            if chars in {"n", "N"} or raw_chars in {"n", "N"}:
                self._toggle_normalized_videos()
                return None
            if raw_chars in {"t", "T"}:
                if self.transition_key_down:
                    return None
                self.transition_key_down = True
                if self.transition_overlay_hide_handle is not None:
                    self.transition_overlay_hide_handle.cancel()
                    self.transition_overlay_hide_handle = None
                self._cycle_playback_style(-1 if raw_chars == "T" else 1)
                self._set_transition_overlay_visible(True)
                self.transition_overlay_deadline = time.monotonic() + 1.0
                return None
            if chars in {"i", "I"} or raw_chars in {"i", "I"}:
                self.info_key_down = True
                self._set_info_overlay_visible(True)
                return None
            if command_pressed and (chars == NSRightArrowFunctionKey or chars == NSDownArrowFunctionKey):
                self._jump_to_date_section(True)
                return None
            if command_pressed and (chars == NSLeftArrowFunctionKey or chars == NSUpArrowFunctionKey):
                self._jump_to_date_section(False)
                return None
            if chars == " ":
                if self.awaiting_intro_start:
                    self._begin_intro_playback()
                    return None
                if self.manual_mode:
                    self._step_forward()
                else:
                    self._toggle_pause()
                return None
            if chars == NSRightArrowFunctionKey or chars == NSDownArrowFunctionKey:
                self._step_forward()
                return None
            if chars == NSLeftArrowFunctionKey or chars == NSUpArrowFunctionKey:
                self._step_backward()
                return None
            if chars in {"f", "F"} or raw_chars in {"f", "F"}:
                self._toggle_fullscreen()
                return None
            if chars in {"w", "W"} or raw_chars in {"w", "W"}:
                self._toggle_window_mode()
                return None
            if raw_chars == "D":
                self._toggle_memory_debug()
                return None
            if chars == "d" or raw_chars == "d":
                self._swap_window_screens()
                return None
            increase = raw_chars in {"+", "="} or chars in {"+", "="}
            decrease = raw_chars == "-" or chars == "-"
            if command_pressed and increase:
                self._change_time_lapse_duration(5.0)
                return None
            if command_pressed and decrease:
                self._change_time_lapse_duration(-5.0)
                return None
            if control_pressed and (increase or decrease):
                self._change_audio_volume(5.0 if increase else -5.0)
                return None
            if raw_chars == "+":
                self._change_duration(1.0)
                return None
            if raw_chars == "-":
                self._change_duration(-1.0)
                return None
            return event

        def keyup_handler(event):
            chars = event.charactersIgnoringModifiers()
            raw_chars = event.characters()
            if chars in {"h", "H"} or raw_chars in {"h", "H"}:
                self.help_key_down = False
                if self.help_overlay_hide_handle is not None:
                    self.help_overlay_hide_handle.cancel()
                self.help_overlay_hide_handle = self.schedule_callback(
                    HELP_OVERLAY_PERSISTENCE_SECONDS,
                    lambda: self._set_help_overlay_visible(False),
                )
                return None
            if chars in {"i", "I"} or raw_chars in {"i", "I"}:
                self.info_key_down = False
                self._set_info_overlay_visible(False)
                return None
            if chars in {"t", "T"} or raw_chars in {"t", "T"}:
                self.transition_key_down = False
                remaining = self.transition_overlay_deadline - time.monotonic()
                if remaining <= 0:
                    self._set_transition_overlay_visible(False)
                else:
                    if self.transition_overlay_hide_handle is not None:
                        self.transition_overlay_hide_handle.cancel()
                    self.transition_overlay_hide_handle = self.schedule_callback(remaining, lambda: self._set_transition_overlay_visible(False))
                return None
            return event

        def keydown_handler(event):
            chars = event.charactersIgnoringModifiers()
            raw_chars = event.characters()
            if chars in {"h", "H"} or raw_chars in {"h", "H"}:
                self.help_key_down = True
                if self.help_overlay_hide_handle is not None:
                    self.help_overlay_hide_handle.cancel()
                    self.help_overlay_hide_handle = None
                self._set_help_overlay_visible(True)
                return None
            return handler(event)

        self.event_monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(NSEventMaskKeyDown, keydown_handler)
        self.event_monitor_up = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(NSEventMaskKeyUp, keyup_handler)

    def _set_help_overlay_visible(self, visible: bool) -> None:
        """Show or hide the help overlay on all active presenters."""
        if not visible and self.help_overlay_hide_handle is not None:
            self.help_overlay_hide_handle.cancel()
            self.help_overlay_hide_handle = None
        if self.photo_presenter is not None:
            self.photo_presenter.set_help_visible(visible)
        if self.map_presenter is not None:
            self.map_presenter.set_help_visible(visible)

    def _raise_global_overlay_layers(self) -> None:
        """Restore transient overlays above every current content canvas."""
        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is None or not hasattr(presenter, "raise_global_overlays"):
                continue
            presenter.raise_global_overlays()
            if (
                getattr(self.config, "debug", False)
                and hasattr(presenter, "global_overlays_are_topmost")
                and not presenter.global_overlays_are_topmost()
            ):
                raise AssertionError("slideshow global overlays are not topmost")

    def _set_info_overlay_visible(self, visible: bool) -> None:
        """Show or hide the metadata overlay on all active presenters."""
        if self.photo_presenter is not None:
            self.photo_presenter.set_info_visible(visible)
        if self.map_presenter is not None:
            self.map_presenter.set_info_visible(visible)

    def _toggle_time_lapse_media_layout(self) -> None:
        """Force the opposite media layout for the remainder of this stage."""
        effective = None
        for view in (self.time_photo_view, self.time_map_view):
            if view is not None and view.media_image is not None:
                effective = view.effective_media_layout_mode
                break
        if self.time_lapse_media_layout_override is None:
            self.time_lapse_media_layout_override = (
                "track_clear" if effective == "large_overlay" else "large_overlay"
            )
        else:
            self.time_lapse_media_layout_override = (
                "track_clear"
                if self.time_lapse_media_layout_override == "large_overlay"
                else "large_overlay"
            )
        self._show_temporary_status_overlay(
            "Large Photo Mode"
            if self.time_lapse_media_layout_override == "large_overlay"
            else "Track-Clear Photo Mode",
            2.0,
        )
        if self.time_lapse_stage is not None:
            self._set_time_lapse_views()

    def _set_time_lapse_info_text(self, info_text: Optional[str]) -> None:
        """Route current Time-Lapse medium information to the photo overlay."""
        self.time_lapse_info_text = info_text
        active_presenter = self._presenter_for_role("photo")
        inactive_presenter = (
            self.map_presenter
            if active_presenter is self.photo_presenter
            else self.photo_presenter
        )
        if active_presenter is not None:
            active_presenter.set_info_text(info_text)
            if self.info_key_down:
                active_presenter.set_info_visible(bool(info_text))
        if inactive_presenter is not None:
            inactive_presenter.set_info_text(None)
        self._raise_global_overlay_layers()

    def _set_transition_overlay_visible(self, visible: bool) -> None:
        """Show or hide the transition-name overlay on the active photo presenter."""
        if not visible and self.transition_overlay_hide_handle is not None:
            self.transition_overlay_hide_handle.cancel()
            self.transition_overlay_hide_handle = None
        if visible and self.duration_overlay_hide_handle is not None:
            self.duration_overlay_hide_handle.cancel()
            self.duration_overlay_hide_handle = None
        if self.photo_presenter is not None:
            self.photo_presenter.set_status_visible(False)
        if self.map_presenter is not None:
            self.map_presenter.set_status_visible(False)
        status_presenter = self.active_photo_presenter or self._presenter_for_role("photo")
        if visible and status_presenter is not None:
            label = (
                "TIME-LAPSE"
                if self.time_lapse_active
                else ("RANDOM" if self.random_transition_mode else self.active_transition.value)
            )
            status_presenter.set_status_text(label)
            status_presenter.set_status_visible(True)

    def _stage_summary_row(self, stage_index: int, *, last_member=False) -> Optional[dict]:
        if not 0 <= stage_index < len(self.stages):
            return None
        filename = canonical_track_map_name(
            Path(self.stages[stage_index].directive.filename).name
        )
        row = self._summary_tracks_by_map_filename().get(filename)
        contexts = self.stages[stage_index].member_contexts
        if isinstance(row, dict) and contexts:
            identity = contexts[-1 if last_member else 0][0]
            member = next((item for item in row.get("_stage_tracks", [])
                           if track_identity(item) == identity), None)
            if member is not None:
                # Stage totals are shared; the active track still owns its
                # title, date, type and numbering when a stage is revisited.
                row = {**row, **member, **row.get("stage_statistics", {})}
        return row if isinstance(row, dict) else None

    def _cancel_stage_navigation_handles(self) -> None:
        for name in (
            "stage_navigation_preview_handle",
            "stage_navigation_commit_handle",
            "stage_navigation_header_restore_handle",
        ):
            handle = getattr(self, name, None)
            if handle is not None:
                handle.cancel()
                setattr(self, name, None)

    def _begin_stage_navigation_browsing(self) -> None:
        """Suspend active presentation work without exposing a blank frame."""
        self.stage_navigation_browsing = True
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        if self.time_lapse_handle is not None:
            self.time_lapse_handle.cancel()
            self.time_lapse_handle = None
        self.time_lapse_navigation_generation += 1
        self._stop_time_lapse_video()
        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is not None:
                presenter.cancel_pending()

    def _show_stage_navigation_header(self, stage_index: int) -> None:
        """Update shared header content without loading the destination stage."""
        stage = self.stages[stage_index]
        row = self._stage_summary_row(stage_index) or {
            "track_name": Path(stage.directive.filename).stem,
        }
        lines = selected_stage_header_lines(
            row,
            self.config,
            relation_title=stage.directive.relation,
        )
        if stage.date_text and stage.date_text not in lines:
            lines = (*lines, stage.date_text)[:3]
        stage_km = self._summary_track_length(row)
        total_before = 0.0
        summary_by_map = self._summary_tracks_by_map_filename()
        if any(stage.member_contexts for stage in self.stages):
            identities = {identity for preceding in self.stages[:stage_index]
                          for identity, relation in preceding.member_contexts if relation == "route"}
            total_before = sum(self._summary_track_length(item)
                for item in (self._load_compact_track_summary() or {}).get("tracks", [])
                if track_identity(item) in identities and track_contributes(item))
        else:
            for preceding in self.stages[:stage_index]:
                if preceding.directive.is_special:
                    continue
                preceding_row = summary_by_map.get(
                    canonical_track_map_name(Path(preceding.directive.filename).name)
                )
                if preceding_row and track_contributes(preceding_row):
                    total_before += self._summary_track_length(preceding_row)
        metrics = format_time_lapse_metrics(total_before, 0.0, None) if stage_km else ()
        state = self._build_header_state(lines, metrics, row)
        for presenter, role in (
            (self.photo_presenter, "photo"),
            (self.map_presenter, "map"),
        ):
            primary_view = getattr(presenter, "primary_view", None)
            if (
                presenter is not None
                and primary_view is not None
                and not primary_view.isHidden()
            ):
                presenter.apply_header_state(
                    state,
                    enabled=True,
                    mode=self._header_mode_for_role(role),
                )
        for view, role in (
            (self.time_photo_view, "photo"),
            (self.time_map_view, "map"),
        ):
            if view is not None and not view.isHidden():
                view.apply_header_state(
                    state,
                    enabled=True,
                    mode=self._header_mode_for_role(role),
                )
        self._update_window_titles(f"Stage {stage_index + 1}")
        self._raise_global_overlay_layers()

    def _show_stage_navigation_endpoints(self, stage_index: int) -> None:
        """Move the secondary-map hint immediately using compact summary data."""
        if self.map_presenter is None or self.current_overview_image is None:
            return
        row = self._stage_summary_row(stage_index)
        route_points = stage_preview_route_points(None, row)
        if not route_points:
            return
        overview_view = self.time_photo_view if self.screen_swap else self.time_map_view
        if overview_view is None:
            return
        map_presenter = self._presenter_for_role("map")
        if map_presenter is not None:
            map_presenter.set_content_visible(False)
        self._raise_time_lapse_view(overview_view)
        overview_view.elevation_profile_view.clear()
        overview_view.route_visible = True
        overview_view.route_color = COLOR_NAMES["red"]
        overview_view.route_width = max(3.0, float(self.config.route_width))
        overview_view.media_image = None
        overview_view.media_marker_latlon = None
        overview_view.configureWithImage_metadata_routePoints_arrowLatLon_mediaImage_highlightRoute_(
            self.current_overview_image,
            self.current_overview_metadata,
            route_points,
            None,
            None,
            True,
        )
        overview_view.apply_header_state(
            self.current_header_state,
            enabled=True,
            mode=self._header_mode_for_role("map"),
        )

    def _request_stage_navigation_preview(self, stage_index: int, generation: int) -> None:
        """Load only the final rapidly browsed preview, away from the UI thread."""
        self.stage_navigation_preview_handle = None
        if generation != self.stage_navigation_generation or stage_index != self.pending_stage_index:
            return
        prefer_time_lapse = bool(self.time_lapse_active)
        cached = self._cached_stage_entry(stage_index, prefer_time_lapse)
        if cached is not None:
            self._install_stage_navigation_preview(stage_index, generation, prefer_time_lapse, cached)
            return
        stage = self.stages[stage_index]
        canonical = resolve_path(self._track_asset_dir(), stage.directive.filename)
        track_path = resolve_track_map_variant(
            canonical,
            prefer_time_lapse=prefer_time_lapse,
        ) or canonical
        row = self._stage_summary_row(stage_index)
        summary_path = self.compact_track_summary_path
        signature = self._stage_asset_signature(track_path, row)

        def read_preview() -> None:
            try:
                image_bytes = track_path.read_bytes()
                metadata = combined_stage_metadata(track_path, row, summary_path,
                                                   include_hidden=getattr(self.config, "include_hidden_tracks", False))
                error = None
            except Exception as exc:
                image_bytes = b""
                metadata = None
                error = str(exc)
            AppHelper.callAfter(
                self._finish_stage_navigation_preview_load,
                stage_index,
                generation,
                prefer_time_lapse,
                track_path,
                signature,
                image_bytes,
                metadata,
                error,
            )

        worker = threading.Thread(
            target=read_preview,
            name=f"StagePreview-{stage_index + 1}",
            daemon=True,
        )
        self.stage_navigation_worker = worker
        worker.start()

    def _finish_stage_navigation_preview_load(
        self,
        stage_index: int,
        generation: int,
        prefer_time_lapse: bool,
        track_path: Path,
        signature: tuple,
        image_bytes: bytes,
        metadata: Optional[dict],
        error: Optional[str],
    ) -> None:
        if (
            not self.running
            or generation != self.stage_navigation_generation
            or stage_index != self.pending_stage_index
        ):
            return
        if error is not None:
            warn_message(f"could not load stage preview {track_path}: {error}")
            return
        try:
            image = nsimage_from_bytes(image_bytes)
        except Exception as exc:
            warn_message(f"could not decode stage preview {track_path}: {exc}")
            return
        entry = self._store_stage_entry(
            stage_index,
            prefer_time_lapse,
            StagePresentationCacheEntry(signature, track_path, image, metadata),
        )
        self._install_stage_navigation_preview(
            stage_index,
            generation,
            prefer_time_lapse,
            entry,
        )

    def _install_stage_navigation_preview(
        self,
        stage_index: int,
        generation: int,
        prefer_time_lapse: bool,
        entry: StagePresentationCacheEntry,
    ) -> None:
        """Present raw maps and retained route overlays without bitmap copies."""
        del prefer_time_lapse
        if generation != self.stage_navigation_generation or stage_index != self.pending_stage_index:
            return
        row = self._stage_summary_row(stage_index)
        route_points = stage_preview_route_points(entry.metadata, row)
        stage_view, overview_view = self.time_photo_view, self.time_map_view
        if self.screen_swap and self.map_presenter is not None:
            stage_view, overview_view = overview_view, stage_view
        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is not None:
                presenter.set_content_visible(False)
        if stage_view is not None:
            self._raise_time_lapse_view(stage_view)
            stage_view.elevation_profile_view.clear()
            stage_view.route_visible = self.config.gpx_overlay_mode == "line"
            stage_view.route_color = self.config.route_color
            stage_view.route_width = self.config.route_width
            stage_view.media_image = None
            stage_view.media_marker_latlon = None
            stage_view.configureWithImage_metadata_routePoints_arrowLatLon_mediaImage_highlightRoute_(
                entry.image,
                entry.metadata,
                route_points,
                None,
                None,
                True,
            )
            stage_view.apply_header_state(
                self.current_header_state,
                enabled=True,
                mode=self._header_mode_for_role("photo"),
            )
        if overview_view is not None and self.current_overview_image is not None:
            self._raise_time_lapse_view(overview_view)
            overview_view.elevation_profile_view.clear()
            overview_view.route_visible = True
            overview_view.route_color = COLOR_NAMES["red"]
            overview_view.route_width = max(3.0, float(self.config.route_width))
            overview_view.media_image = None
            overview_view.media_marker_latlon = None
            overview_view.configureWithImage_metadata_routePoints_arrowLatLon_mediaImage_highlightRoute_(
                self.current_overview_image,
                self.current_overview_metadata,
                route_points,
                None,
                None,
                True,
            )
            overview_view.apply_header_state(
                self.current_header_state,
                enabled=True,
                mode=self._header_mode_for_role("map"),
            )
        self._raise_global_overlay_layers()

    def _commit_pending_stage_navigation(self, generation: int) -> None:
        """Perform complete preparation once rapid stage browsing has settled."""
        self.stage_navigation_commit_handle = None
        if generation != self.stage_navigation_generation:
            return
        stage_index = self.pending_stage_index
        if stage_index is None or not 0 <= stage_index < len(self.stages):
            return
        self.pending_stage_index = None
        self.stage_navigation_browsing = False
        stage = self.stages[stage_index]
        target_index = stage.map_index
        self._cancel_time_lapse_stage()
        # The lightweight preview deliberately has incomplete metrics, weather,
        # and timing. Never let that snapshot serve as the committed fallback.
        self.current_header_state = None
        self._prime_context_before_index(target_index)
        self._reconstruct_control_state_before(target_index)
        self._sync_audio_row(target_index - 1)
        if self.time_lapse_active:
            self.playlist_index = target_index
            self.pending_display_index = target_index
            self.current_display_index = target_index
            self._start_time_lapse_stage(
                target_index,
                stage.directive.filename,
                relation=stage.directive.relation,
            )
        else:
            self._show_standard_stage_map_only(stage_index, immediate=True)
        self._restore_committed_stage_header(stage_index, generation)
        self.stage_navigation_header_restore_handle = self.schedule_callback(
            0.050,
            lambda: self._restore_committed_stage_header(stage_index, generation),
        )

    def _restore_committed_stage_header(
        self,
        stage_index: int,
        generation: int,
    ) -> None:
        """Replace every preview header component with committed stage state."""
        self.stage_navigation_header_restore_handle = None
        if (
            not self.running
            or generation != self.stage_navigation_generation
            or self.pending_stage_index is not None
            or self.current_stage_index != stage_index
        ):
            return
        if self.time_lapse_stage is not None and (
            self.time_lapse_active or self.standard_route_tracking_active
        ):
            self._set_time_lapse_views()
        else:
            self._refresh_photo_overlays()

    def _jump_to_date_section(self, forward: bool) -> None:
        """Browse stages immediately and fully prepare only the settled target."""
        direction = "next" if forward else "previous"
        current_stage = (
            self.pending_stage_index
            if self.pending_stage_index is not None
            else self.current_stage_index
        )
        if current_stage is None:
            if self.time_lapse_stage is not None:
                current_stage = stage_index_for_playlist_row(
                    self.stages,
                    self.time_lapse_stage.map_index,
                )
            elif self.current_display_index is not None:
                current_stage = stage_index_for_playlist_row(
                    self.stages,
                    self.current_display_index,
                )
        target_stage = adjacent_stage_descriptor_index(
            self.stages,
            current_stage,
            forward,
        )
        if target_stage is None:
            if (
                not forward
                and self.intro_was_shown
                and self.stages
                and current_stage in {None, 0}
            ):
                self._cancel_stage_navigation_handles()
                self.pending_stage_index = None
                self.stage_navigation_browsing = False
                self._cancel_time_lapse_stage()
                self._show_intro_phase(PlaybackPhase.INTRO_INFO)
                return
            debug_print(self.config, f"No {direction} stage available")
            return
        if not self.stage_navigation_browsing:
            self._begin_stage_navigation_browsing()
        self._cancel_stage_navigation_handles()
        self.stage_navigation_generation += 1
        generation = self.stage_navigation_generation
        self.pending_stage_index = target_stage
        debug_print(
            self.config,
            f"Browsing to {direction} stage {target_stage + 1}",
        )
        self._show_stage_navigation_header(target_stage)
        self._show_stage_navigation_endpoints(target_stage)
        self.stage_navigation_preview_handle = self.schedule_callback(
            STAGE_NAVIGATION_PREVIEW_DELAY_SECONDS,
            lambda: self._request_stage_navigation_preview(target_stage, generation),
        )
        self.stage_navigation_commit_handle = self.schedule_callback(
            STAGE_NAVIGATION_SETTLE_SECONDS,
            lambda: self._commit_pending_stage_navigation(generation),
        )

    def _show_temporary_status_overlay(self, status_text: str, seconds: float) -> None:
        """Show one temporary status overlay on the routed photo presenter."""
        if self.duration_overlay_hide_handle is not None:
            self.duration_overlay_hide_handle.cancel()
            self.duration_overlay_hide_handle = None
        if self.transition_overlay_hide_handle is not None:
            self.transition_overlay_hide_handle.cancel()
            self.transition_overlay_hide_handle = None
        presenter = self.active_photo_presenter or self._presenter_for_role("photo")
        if presenter is None:
            return
        presenter.set_status_text(status_text)
        presenter.set_status_visible(True)

        def hide_if_still_current(current_presenter=presenter, current_text=status_text) -> None:
            if current_presenter.status_text == current_text:
                current_presenter.set_status_visible(False)
            self.duration_overlay_hide_handle = None

        self.duration_overlay_hide_handle = self.schedule_callback(seconds, hide_if_still_current)

    def _reset_photo_layouts(self, mode: Optional[Transition] = None, preserve_current_image: bool = False) -> None:
        """Reset cumulative photo layouts on all presenters."""
        if self.photo_presenter is not None:
            self.photo_presenter.reset_photo_layout(mode, preserve_current_image=preserve_current_image)
        if self.map_presenter is not None:
            self.map_presenter.reset_photo_layout(mode, preserve_current_image=preserve_current_image)

    def _update_window_titles(self, message: Optional[str] = None) -> None:
        """Show current mode and timing in window titles."""
        mode_text = "MANUAL" if self.manual_mode else "AUTO"
        if self.paused and not self.manual_mode:
            mode_text = "PAUSED"
        suffix = f"[{mode_text} | {self.config.duration:.1f}s]"
        if message:
            suffix = f"{suffix} {message}"
        if hasattr(self, "photo_window") and self.photo_window is not None:
            if self.config.join_windows:
                base = "GPSTrackShow"
            elif self.config.mapwindow and self.screen_swap:
                base = "GPSTrackShow - Maps"
            else:
                base = "GPSTrackShow - Photos"
            self.photo_window.setTitle_(f"{base} {suffix}")
        if getattr(self, "map_window", None) is not None:
            map_base = "GPSTrackShow - Photos" if self.screen_swap else "GPSTrackShow - Maps"
            self.map_window.setTitle_(f"{map_base} {suffix}")

    def _freeze_time_lapse_media(self) -> None:
        if self.time_lapse_current_media is None:
            return
        if self.time_lapse_media_deadline is not None:
            self.time_lapse_media_remaining = max(0.0, self.time_lapse_media_deadline - time.monotonic())
            self.time_lapse_media_deadline = None
        if self.time_lapse_video_player is not None:
            try:
                self.time_lapse_video_player.pause()
            except Exception:
                pass
        if self.standard_route_tracking_active:
            presenter = self._presenter_for_role("photo")
            player = getattr(presenter, "video_player", None)
            if player is not None:
                try:
                    player.pause()
                except Exception:
                    pass

    def _resume_time_lapse_media(self) -> None:
        if self.time_lapse_current_media is None or self.manual_mode or self.paused:
            return
        if self.time_lapse_media_deadline is None:
            remaining = self.time_lapse_media_remaining
            if remaining is None:
                remaining = self.config.duration
            self.time_lapse_media_deadline = time.monotonic() + max(0.0, remaining)
        if self.time_lapse_video_player is not None:
            try:
                self.time_lapse_video_player.play()
            except Exception:
                pass
        if self.standard_route_tracking_active:
            presenter = self._presenter_for_role("photo")
            player = getattr(presenter, "video_player", None)
            if player is not None:
                try:
                    player.play()
                except Exception:
                    pass

    def _toggle_mode(self) -> None:
        """Switch between automatic and manual stepping."""
        self.manual_mode = not self.manual_mode
        self.paused = False
        self.music_controller.set_slideshow_paused(False)
        if getattr(self, "narration_controller", None) is not None:
            self.narration_controller.set_slideshow_paused(False)
        if self.manual_mode:
            self._freeze_time_lapse_media()
        else:
            self._resume_time_lapse_media()
        mode_name = "manual" if self.manual_mode else "automatic"
        debug_print(self.config, f"Switched to {mode_name} mode")
        self._update_window_titles(f"Mode {mode_name}")
        self._show_temporary_status_overlay(mode_name, 2.0)
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        if self.time_lapse_handle is not None:
            self.time_lapse_handle.cancel()
            self.time_lapse_handle = None
        if not self.manual_mode and self.time_lapse_stage_map_preview_active:
            self._schedule_callback(
                self.config.duration,
                self._continue_after_time_lapse_stage_map,
            )
        elif not self.manual_mode and self.time_lapse_overview_preview_active:
            callback = (
                self._continue_after_time_lapse_overview
                if self.time_lapse_overview_inset_active
                else (
                    self.current_state.next_callback
                    if self.current_state is not None
                    else None
                )
            )
            if callback is not None:
                self._schedule_callback(self.config.duration, callback)
        elif (
            not self.manual_mode
            and self.time_lapse_stage is not None
            and self.time_lapse_stage.relation is not None
        ):
            self._schedule_special_time_lapse_advance(
                self.time_lapse_media_remaining or self.config.duration
            )
        elif not self.manual_mode and self.time_lapse_stage is not None and not self.time_lapse_overview_preview_active:
            self.time_lapse_last_tick = time.monotonic()
            self._time_lapse_tick()
        elif not self.manual_mode and self.current_state is not None and self.current_state.next_callback is not None and self.current_state.auto_delay is not None:
            self._schedule_callback(self.current_state.auto_delay, self.current_state.next_callback)

    def _toggle_pause(self) -> None:
        """Pause or resume automatic playback."""
        if self.manual_mode:
            return
        self.paused = not self.paused
        self.music_controller.set_slideshow_paused(self.paused)
        if getattr(self, "narration_controller", None) is not None:
            self.narration_controller.set_slideshow_paused(self.paused)
        if self.paused:
            self._freeze_time_lapse_media()
        else:
            self._resume_time_lapse_media()
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        if self.time_lapse_handle is not None:
            self.time_lapse_handle.cancel()
            self.time_lapse_handle = None
        if self.paused:
            debug_print(self.config, "Paused automatic playback")
            self._update_window_titles("Paused")
            self._show_temporary_status_overlay("Pause", 2.0)
            return
        debug_print(self.config, "Resumed automatic playback")
        self._update_window_titles("Running")
        self._show_temporary_status_overlay("Auto", 2.0)
        if self.time_lapse_stage_map_preview_active:
            self._schedule_callback(
                self.config.duration,
                self._continue_after_time_lapse_stage_map,
            )
        elif self.time_lapse_overview_preview_active:
            callback = (
                self._continue_after_time_lapse_overview
                if self.time_lapse_overview_inset_active
                else (
                    self.current_state.next_callback
                    if self.current_state is not None
                    else None
                )
            )
            if callback is not None:
                self._schedule_callback(self.config.duration, callback)
        elif self.time_lapse_stage is not None and self.time_lapse_stage.relation is not None:
            self._schedule_special_time_lapse_advance(
                self.time_lapse_media_remaining or self.config.duration
            )
        elif self.time_lapse_stage is not None and not self.time_lapse_overview_preview_active:
            self.time_lapse_last_tick = time.monotonic()
            self._time_lapse_tick()
        elif self.current_state is not None and self.current_state.next_callback is not None and self.current_state.auto_delay is not None:
            self._schedule_callback(self.current_state.auto_delay, self.current_state.next_callback)

    def _change_duration(self, delta_seconds: float) -> None:
        """Change automatic playback duration."""
        if self.manual_mode:
            debug_print(self.config, "Ignoring duration change in manual mode")
            return
        new_duration = max(1.0, self.config.duration + delta_seconds)
        object.__setattr__(self.config, "duration", new_duration)
        debug_print(self.config, f"Duration changed to {new_duration:.1f}s")
        self._update_window_titles(f"Duration {new_duration:.1f}s")
        self._show_temporary_status_overlay(f"Duration {new_duration:.1f}s", 2.0)
        print(f"[GPSTrackShow] Duration: {new_duration:.1f}s", flush=True)
        if self.time_lapse_overview_preview_active:
            if not self.manual_mode and not self.paused:
                callback = (
                    self._continue_after_time_lapse_overview
                    if self.time_lapse_overview_inset_active
                    else (self.current_state.next_callback if self.current_state is not None else None)
                )
                if callback is not None:
                    self._schedule_callback(new_duration, callback)
            return
        if self.time_lapse_stage is not None:
            if self.time_lapse_current_media is not None:
                _row_index, entry = self.time_lapse_current_media
                if not is_video_path(resolve_path(self.config.photodir, entry.source_name)):
                    self.time_lapse_media_remaining = new_duration
                    self.time_lapse_media_deadline = (
                        None if self.paused or self.manual_mode else time.monotonic() + new_duration
                    )
            return
        if not self.manual_mode and self.current_state is not None and self.current_state.next_callback is not None and self.current_state.auto_delay is not None:
            self._schedule_callback(new_duration, self.current_state.next_callback)

    def _change_time_lapse_duration(self, delta_seconds: float) -> None:
        new_duration = max(5.0, self.config.time_lapse_duration + delta_seconds)
        object.__setattr__(self.config, "time_lapse_duration", new_duration)
        self._update_window_titles(f"Time-Lapse {new_duration:.0f}s")
        self._show_temporary_status_overlay(f"Time-Lapse {new_duration:.0f}s", 2.0)
        if self.time_lapse_stage is not None and not self.paused and not self.manual_mode:
            self.time_lapse_last_tick = time.monotonic()

    def _toggle_time_lapse_mode(self) -> None:
        self.time_lapse_active = not self.time_lapse_active
        if self.time_lapse_handle is not None:
            self.time_lapse_handle.cancel()
            self.time_lapse_handle = None
        if self.time_lapse_active and getattr(
            self, "standard_route_tracking_active", False
        ):
            self.standard_route_tracking_active = False
            self._raise_time_lapse_views()
            self._set_time_lapse_views()
            if not self.paused and not self.manual_mode:
                self.time_lapse_last_tick = time.monotonic()
                self._time_lapse_tick()
            self._show_temporary_status_overlay("Time-Lapse", 2.0)
            return
        if (
            not self.time_lapse_active
            and self.time_lapse_stage is not None
            and getattr(self, "dual_screen_route_tracking_enabled", True)
            and self._has_separate_map_display()
            and self.time_lapse_stage.relation is None
        ):
            self.standard_route_tracking_active = True
            self._set_time_lapse_views()
            if self.time_lapse_current_media is not None:
                row_index, entry = self.time_lapse_current_media
                path = resolve_path(self.config.photodir, entry.source_name)
                metadata = try_read_photo_metadata(media_sidecar_path(path), path) or {}
                image = self.time_lapse_media_image or load_media_preview(path)
                delay = (
                    self.time_lapse_media_remaining
                    or (video_duration_seconds(path) if is_video_path(path) else self.config.duration)
                )
                self._show_standard_route_tracking_media(
                    row_index,
                    entry,
                    path,
                    image,
                    delay,
                    metadata,
                    weather_snapshot_from_metadata(metadata),
                )
            if not self.paused and not self.manual_mode:
                self.time_lapse_last_tick = time.monotonic()
                self._time_lapse_tick()
            self._show_temporary_status_overlay("Standard Slide Show", 2.0)
            return
        if self.current_phase in {
            PlaybackPhase.INTRO_INFO,
            PlaybackPhase.INTRO_OVERVIEW,
        }:
            self._show_temporary_status_overlay(
                "Time-Lapse" if self.time_lapse_active else "Standard Slide Show",
                2.0,
            )
            return
        if self.time_lapse_active:
            current_index = max(0, self.playlist_index - 1)
            map_index = next(
                (
                    index
                    for index in range(current_index, -1, -1)
                    if parse_map_directive(self.playlist_lines[index]) is not None
                ),
                None,
            )
            if map_index is not None:
                directive = parse_map_directive(self.playlist_lines[map_index])
                if directive is None:
                    return
                current_media = None
                if current_index > map_index and not self.playlist_lines[current_index].startswith("#"):
                    current_media = (current_index, parse_photo_entry(self.playlist_lines[current_index]))
                self._start_time_lapse_stage(
                    map_index,
                    directive.filename,
                    resume_media=current_media,
                    relation=directive.relation,
                )
            else:
                self._show_temporary_status_overlay("Time-Lapse armed for next stage", 2.0)
        else:
            self.time_lapse_overview_preview_active = False
            self._clear_time_lapse_views()
            self.time_lapse_stage_start_marker_latlon = None
            if self.time_lapse_current_media is not None:
                row_index, entry = self.time_lapse_current_media
                # Time-Lapse maps omit the baked header because their retained
                # view draws it separately. Restore the Standard stage asset
                # before handing the current medium back to Cocoa presenters.
                if self.current_stage_index is not None:
                    self._prepare_standard_stage_assets(self.current_stage_index)
                self.time_lapse_current_media = None
                self.time_lapse_media_profile_state = None
                self.time_lapse_media_image = None
                self.time_lapse_media_draw_frame = True
                self.time_lapse_media_marker_latlon = None
                self.time_lapse_clock_time = None
                self.time_lapse_clock_date_text = None
                self.time_lapse_place_text = None
                self.time_lapse_stage_start_distance_km = 0.0
                self.time_lapse_media_deadline = None
                self.time_lapse_media_remaining = None
                self.playlist_index = row_index + 1
                self.time_lapse_stage = None
                self._handle_photo(entry)
            elif self.time_lapse_stage is not None:
                self.playlist_index = self.time_lapse_stage.map_index
                self.time_lapse_stage = None
                self._advance()
            else:
                self._advance()
            self._show_temporary_status_overlay("Standard Slide Show", 2.0)

    def _playback_style_name(self) -> str:
        if self.time_lapse_active:
            return "TIME_LAPSE"
        return "RANDOM" if self.random_transition_mode else self.active_transition.value

    def _assign_playback_style(self, style: str) -> None:
        """Assign one style without moving the playlist or rendering a frame."""
        normalized = normalize_control_transition(style)
        self.time_lapse_active = normalized == "TIME_LAPSE"
        if self.time_lapse_active:
            self.standard_route_tracking_active = False
            return
        transition = Transition(normalized)
        self.random_transition_mode = transition == Transition.RANDOM
        self.active_transition = (
            random.choice(RANDOM_TRANSITIONS)
            if self.random_transition_mode
            else transition
        )
        self.transition_change_armed = True

    def _select_playback_style(self, style: str, show_status: bool = True) -> None:
        """Select a style through the same live-switch path used by t/T."""
        normalized = normalize_control_transition(style)
        current = self._playback_style_name()
        if normalized == current:
            return
        # Treat a keyboard/settings choice as newer than commands already passed,
        # not as a replacement for future authored transition commands.
        row = getattr(self, "current_display_index", None)
        if row is None:
            row = int(getattr(self, "playlist_index", 0)) - 1
        row = max(int(row), int(getattr(self, "time_lapse_control_row_cursor", -1)))
        self.playback_style_override = {"style": normalized, "row": row}
        if normalized == "TIME_LAPSE":
            self._toggle_time_lapse_mode()
        else:
            transition = Transition(normalized)
            self.random_transition_mode = transition == Transition.RANDOM
            self.active_transition = (
                random.choice(RANDOM_TRANSITIONS)
                if self.random_transition_mode
                else transition
            )
            self.transition_change_armed = True
            if self.time_lapse_active:
                self._toggle_time_lapse_mode()
        if show_status:
            label = normalized.replace("_", "-")
            self._show_temporary_status_overlay(f"Style {label}", 2.0)
            self._update_window_titles(f"Style {label}")

    def _reconstruct_control_state_before(
        self,
        row_index: int,
        resume_state: object = None,
    ) -> None:
        """Restore persistent control state without executing flow commands."""
        override = getattr(self, "playback_style_override", None)
        has_resume = isinstance(resume_state, dict) and resume_state.get("version") == 1
        if has_resume and "style_override" in resume_state:
            override = None
            saved_override = resume_state["style_override"]
            if isinstance(saved_override, dict):
                try:
                    override = {"style": normalize_control_transition(saved_override.get("style")),
                                "row": int(saved_override["row"])}
                except (ControlSyntaxError, KeyError, TypeError, ValueError):
                    pass
        duration = self.initial_duration
        style = override["style"] if override is not None else self.initial_playback_style
        for index in sorted(key for key in self.control_directives if key < int(row_index)):
            for action in self.control_directives[index].actions:
                if action.kind == "duration":
                    duration = float(action.value)
                elif action.kind == "transition":
                    if override is None or index > override["row"]:
                        style = str(action.value)
                        override = None
        for scope in repeat_ranges_at_row(
            getattr(self, "repeat_ranges", ()), int(row_index), "all"
        ):
            if scope.family != "control":
                continue
            for action in scope.directive.actions:
                if action.kind == "duration":
                    duration = float(action.value)
                elif action.kind == "transition":
                    style = str(action.value)
                    override = None
        if has_resume:
            try:
                saved_duration = float(resume_state.get("duration"))
            except (TypeError, ValueError):
                saved_duration = 0.0
            if math.isfinite(saved_duration) and saved_duration > 0.0:
                duration = saved_duration
            try:
                saved_style = normalize_control_transition(resume_state.get("transition"))
                if saved_style != style:
                    # Older checkpoints saved the current style but not whether
                    # it came from t/T. Preserve that choice on later navigation.
                    override = {"style": saved_style, "row": int(row_index) - 1}
                style = saved_style
            except ControlSyntaxError:
                pass
        self.playback_style_override = override
        object.__setattr__(self.config, "duration", duration)
        self._assign_playback_style(style)

    def _control_state_snapshot(self) -> dict:
        config = getattr(self, "config", None)
        duration = float(getattr(config, "duration", 3.0))
        transition = (
            self._playback_style_name()
            if hasattr(self, "time_lapse_active")
            else (
                "TIME_LAPSE"
                if getattr(config, "time_lapse_stages", False)
                else str(getattr(getattr(config, "transition", Transition.BLEND), "value", "BLEND"))
            )
        )
        snapshot = {
            "version": 1,
            "duration": duration,
            "transition": transition,
        }
        override = getattr(self, "playback_style_override", None)
        if override is not None:
            snapshot["style_override"] = dict(override)
        return snapshot

    def _toggle_clock(self) -> None:
        """Cycle the logical presentation header for this playback session."""
        current = normalize_header_mode(getattr(self, "header_mode", "full"))
        self.header_mode = HEADER_MODES[(HEADER_MODES.index(current) + 1) % len(HEADER_MODES)]
        self.header_visible = self.header_mode != "off"
        state_text = self.header_mode.title()
        debug_print(self.config, f"Presentation header selected: {state_text}")
        self._update_window_titles(f"Header {state_text}")
        self._refresh_photo_overlays()

    def _header_mode_for_role(self, role: str) -> str:
        """Return the mode for logical media or map content."""
        if role == "map":
            return "full" if getattr(self.config, "map_header_enabled", True) else "off"
        return normalize_header_mode(getattr(self, "header_mode", "full"))

    def _header_role_for_target(self, target: WindowTarget) -> str:
        """Classify a target by its logical content rather than its window."""
        current_phase = getattr(self, "current_phase", None)
        if current_phase in {PlaybackPhase.INTRO_INFO, PlaybackPhase.INTRO_OVERVIEW}:
            return "intro"
        if target.presenter_name == "map":
            return "map"
        if current_phase in {
            PlaybackPhase.STAGE_MAP,
            PlaybackPhase.STAGE_OVERVIEW,
            PlaybackPhase.ELEVATION_PROFILE,
        } and target.photo_identity is None:
            return "map"
        return "photo"

    def _header_mode_for_target(self, target: WindowTarget) -> str:
        role = self._header_role_for_target(target)
        return "off" if role == "intro" else self._header_mode_for_role(role)

    def _map_metadata_for_target(self, target: WindowTarget) -> Optional[dict]:
        """Geometry belongs to the displayed image, never the shared header."""
        if target.map_metadata is not None:
            return target.map_metadata
        profile_map = getattr(self, "profile_map_display_image", None)
        if profile_map is not None and target.image is profile_map:
            return self.profile_map_display_metadata
        phase = getattr(self, "current_phase", None)
        if phase == PlaybackPhase.STAGE_OVERVIEW or (target.presenter_name == "map" and phase == PlaybackPhase.STAGE_MAP):
            return getattr(self, "current_overview_metadata", None)
        return getattr(self, "current_track_metadata", None)

    def _toggle_elevation_profiles(self) -> None:
        """Toggle cached stage-start elevation profiles for this session."""
        self.elevation_profiles_enabled = not self.elevation_profiles_enabled
        if self._has_persistent_dual_profile_host():
            if (
                (self.time_lapse_active or self.standard_route_tracking_active)
                and self.time_lapse_stage is not None
            ):
                self._set_time_lapse_views()
            else:
                map_target = self.role_targets.get("map")
                if map_target is not None:
                    profile = (
                        self._current_elevation_profile()
                        if self.elevation_profiles_enabled
                        else None
                    )
                    map_target = replace(
                        map_target,
                        elevation_profile_image=profile,
                        elevation_profile_metadata=(
                            self.current_track_metadata
                            if profile is not None
                            else map_target.elevation_profile_metadata
                        ),
                    )
                    self.role_targets["map"] = map_target
                    self._show_targets([map_target], on_complete=None)
        elif (
            self.time_lapse_active
            and self.time_lapse_stage is not None
            and self.time_lapse_stage_map_preview_active
        ):
            if self.elevation_profiles_enabled:
                self.time_lapse_media_image = self._current_elevation_profile()
                self.time_lapse_media_draw_frame = False
                self._set_time_lapse_views()
            else:
                if self.active_callback is not None:
                    self.active_callback.cancel()
                    self.active_callback = None
                self._continue_after_time_lapse_stage_map()
        self._show_temporary_status_overlay(
            "Elevation Profiles On"
            if self.elevation_profiles_enabled
            else "Elevation Profiles Off",
            2.0,
        )

    def _has_separate_map_display(self) -> bool:
        """Return whether Standard media and maps have independent presenters."""
        return bool(
            getattr(self, "map_presenter", None) is not None
            and getattr(self, "map_window", None) is not None
            and not getattr(self.config, "join_windows", False)
        )

    def _standard_route_tracking_requested(
        self,
        relation: Optional[str] = None,
    ) -> bool:
        """Return whether a normal Standard stage should use timed map motion."""
        return bool(
            self.dual_screen_route_tracking_enabled
            and not self.time_lapse_active
            and relation is None
            and self._has_separate_map_display()
        )

    def _toggle_dual_screen_route_tracking(self) -> None:
        """Toggle session-only route motion independently of photo transitions."""
        self.dual_screen_route_tracking_enabled = (
            not self.dual_screen_route_tracking_enabled
        )
        enabled = self.dual_screen_route_tracking_enabled
        if self.standard_route_tracking_active and not enabled:
            self._leave_standard_route_tracking(continue_stage=True)
        elif (
            enabled
            and not self.time_lapse_active
            and self.current_stage_index is not None
            and self.current_phase == PlaybackPhase.MEDIA
            and self._has_separate_map_display()
        ):
            self._start_standard_route_tracking_at_current_media()
        self._show_temporary_status_overlay(
            "GPS Route Tracking On" if enabled else "GPS Route Tracking Off",
            2.0,
        )

    def _cycle_playback_style(self, direction: int) -> None:
        """Cycle Time-Lapse and all standard transitions without losing position."""
        current_style = (
            "TIME_LAPSE"
            if self.time_lapse_active
            else ("RANDOM" if self.random_transition_mode else self.active_transition.value)
        )
        try:
            current_index = PLAYBACK_STYLE_VALUES.index(current_style)
        except ValueError:
            current_index = 0
        next_style = PLAYBACK_STYLE_VALUES[
            (current_index + (1 if direction >= 0 else -1)) % len(PLAYBACK_STYLE_VALUES)
        ]
        self._select_playback_style(next_style, show_status=False)
        label = next_style.replace("_", "-")
        debug_print(self.config, f"Playback style selected: {label}")
        self._update_window_titles(f"Style {label}")

    def _choose_random_transition_for_track(self) -> None:
        """Pick a fresh concrete photo transition for RANDOM mode at a new track."""
        if not self.random_transition_mode:
            return
        self.active_transition = random.choice(RANDOM_TRANSITIONS)
        self.transition_change_armed = True
        debug_print(self.config, f"RANDOM selected transition for new track: {self.active_transition.value}")

    def _presenter_for_role(self, presenter_name: str):
        """Return the currently routed presenter for one logical role."""
        if (
            self.config.mapwindow
            and not self.config.join_windows
            and self.map_presenter is not None
            and self.screen_swap
        ):
            return self.map_presenter if presenter_name == "photo" else self.photo_presenter
        return self.photo_presenter if presenter_name == "photo" else self.map_presenter

    def _stage_start_clock_values(self, metadata: object
                                 ) -> tuple[Optional[tuple[int, int]], Optional[str]]:
        """Memoize introductory time using the stage assets and first media sidecar."""
        stage_index = getattr(self, "current_stage_index", None)
        stages = getattr(self, "stages", ())
        stage = stages[stage_index] if isinstance(stage_index, int) and 0 <= stage_index < len(stages) else None
        stage_date = (stage.date_text if stage is not None else None) or getattr(self, "current_date", None)
        entry = None
        sidecar = media_path = None
        media_row = None
        lines = getattr(self, "playlist_lines", ())
        if stage is not None:
            media_row = next((row for row in stage.media_indexes
                              if 0 <= row < len(lines) and lines[row].strip()
                              and not lines[row].lstrip().startswith("#")), None)
            if media_row is not None:
                for line in lines[stage.map_index + 1:media_row]:
                    if line.startswith("#Datum:"):
                        stage_date = line.partition(":")[2].strip()
                try:
                    entry = parse_photo_entry(lines[media_row])
                    media_path = resolve_path(self.config.photodir, entry.source_name)
                    sidecar = media_path if media_path.suffix.lower() == ".json" else media_sidecar_path(media_path)
                except (ValueError, TypeError):
                    entry = None
        track = metadata if isinstance(metadata, dict) else {}
        points = track.get("timed_track_points")
        first_point = points[0] if isinstance(points, list) and points and isinstance(points[0], dict) else {}
        signature = (
            stage_index, id(metadata), track.get("track_fingerprint"), track.get("has_absolute_time"),
            tuple(track.get(key) for key in ("track_start_time", "start_time", "track_date", "erstellungsdatum")),
            id(points), first_point.get("time_iso"), first_point.get("has_absolute_time"),
            stage_date, media_row, lines[media_row] if media_row is not None else None,
            self._path_signature(sidecar), self._path_signature(media_path),
        )
        cache_entry = next((value for (index, _variant), value in
                            getattr(self, "stage_presentation_cache", {}).items()
                            if index == stage_index and value.metadata is metadata), None)
        if cache_entry is not None and cache_entry.intro_clock_signature == signature:
            return cache_entry.intro_clock_values
        previous = getattr(self, "stage_start_clock_memo", None)
        if previous is not None and previous[0] == signature:
            return previous[1]
        media_metadata = None
        track_values = stage_start_clock_values(track)
        if track_values[0] is None and sidecar is not None and sidecar.is_file():
            media_metadata = try_read_photo_metadata(
                sidecar, media_path if media_path != sidecar else None,
            )
        values = stage_start_clock_values(track, media_metadata, entry, stage_date)
        self.stage_start_clock_memo = (signature, values)
        if cache_entry is not None:
            cache_entry.intro_clock_signature = signature
            cache_entry.intro_clock_values = values
        return values

    def _build_header_state(
        self,
        header_lines: tuple[str, ...],
        metrics: tuple[str, ...],
        metadata: Optional[dict],
        *,
        place: Optional[str] = None,
        clock_time: Optional[tuple[int, int]] = None,
        clock_date_text: Optional[str] = None,
        running_speed_kmh: Optional[float] = None,
        speedometer_maximum_kmh: Optional[float] = None,
        weather: Optional[dict] = None,
        place_variants: tuple[str, ...] = (),
    ) -> SlideshowHeaderState:
        """Create the sole header-content snapshot for one playback moment."""
        if (getattr(self, "current_phase", None) in {
                PlaybackPhase.STAGE_MAP, PlaybackPhase.STAGE_OVERVIEW, PlaybackPhase.ELEVATION_PROFILE}
                and not getattr(self, "stage_navigation_browsing", False)):
            clock_time, clock_date_text = self._stage_start_clock_values(
                getattr(self, "current_track_metadata", None) or metadata,
            )
        lines = tuple(str(line) for line in header_lines[:3])
        lines = lines + ("",) * (3 - len(lines))
        stage_metadata = getattr(self, "current_track_metadata", None)
        if (getattr(self, "current_stage_index", None) is not None
                and not getattr(self, "stage_navigation_browsing", False)
                and isinstance(stage_metadata, dict)):
            stage_lines = selected_stage_header_lines(stage_metadata, self.config, place_text=place)
            lines = stage_lines
        variants = place_variants or place_header_variants(place)
        if not lines or not variants or lines[-1] != variants[0]:
            variants = ()  # Do not replace a title when the Place component is off.
        self.header_state_generation = int(
            getattr(self, "header_state_generation", 0)
        ) + 1
        font_color = tuple(
            getattr(self.config, "font_color", COLOR_NAMES["white"])
        )
        background_color = tuple(
            getattr(self.config, "background_color", COLOR_NAMES["black"])
        )
        shadow_color = tuple(
            getattr(self.config, "header_shadow_color", COLOR_NAMES["black"])
        )
        weekday_text, calendar_date_text = clock_date_lines(clock_date_text)
        speedometer_mode = normalize_speedometer_mode(getattr(self.config, "speedometer", "timelapse"))
        components = tuple(sorted(dict(has_date=bool(getattr(self.config, "clock", True)),
            clock_visible=bool(getattr(self.config, "clock", True)),
            speedometer_visible=speedometer_mode != "off",
            weather_visible=bool(getattr(self.config, "weather", False))).items()))
        stage_metadata = getattr(self, "current_track_metadata", None) or metadata or {}
        reservation_key = (getattr(self, "current_stage_index", None), id(stage_metadata),
                           bool(getattr(self.config, "header_track_stats", True)))
        previous_reservation = getattr(self, "header_stage_reservation", None)
        if previous_reservation is None or previous_reservation[0] != reservation_key:
            length = safe_float(stage_metadata.get("track_length_km", stage_metadata.get("laenge_km"))) or 9999.9
            total = safe_float(getattr(self, "tour_total_distance_cache", None)) or 99999.
            height = max(abs(safe_float(stage_metadata.get("min_elevation_m")) or 0.),
                         abs(safe_float(stage_metadata.get("max_elevation_m")) or 9999.))
            reserved_metrics = (f"Total: {total:.0f} km", f"Stage: {length:.1f} km", f"Height: -{height:.0f} m") if reservation_key[2] else ()
            self.header_stage_reservation = (reservation_key, reserved_metrics)
        state = SlideshowHeaderState(
            generation=self.header_state_generation,
            title=lines[0] if lines else "",
            secondary_lines=lines[1:],
            place=place,
            metrics=tuple(metrics) if getattr(self.config, "header_track_stats", True) else (),
            metadata=metadata,
            clock_time=clock_time,
            clock_date_text=clock_date_text,
            weekday_text=weekday_text,
            calendar_date_text=calendar_date_text,
            running_speed_kmh=running_speed_kmh,
            speedometer_maximum_kmh=speedometer_maximum_kmh,
            weather=weather if isinstance(weather, dict) else None,
            visible=True,
            clock_visible=bool(
                getattr(self.config, "clock", True)
                and clock_time is not None
            ),
            date_visible=bool(getattr(self.config, "clock", True) and calendar_date_text),
            speedometer_visible=bool(
                (speedometer_mode == "on"
                 or (speedometer_mode == "timelapse"
                     and getattr(self, "time_lapse_active", False)))
                and running_speed_kmh is not None
            ),
            weather_visible=bool(
                getattr(self.config, "weather", False)
                and isinstance(weather, dict)
            ),
            weather_primary=str(getattr(self.config, "weather_primary", "temperature")),
            weather_secondary=str(getattr(self.config, "weather_secondary", "none")),
            weather_condition_icon=bool(getattr(self.config, "weather_condition_icon", True)),
            font_size=float(getattr(self.config, "font_size", 30.)),
            font_family=str(getattr(self.config, "font_family", "System")),
            font_style=str(getattr(self.config, "font_style", "bold")),
            font_color=font_color,
            font_factor=float(getattr(self.config, "map_header_font_factor", 2.2)),
            background_style=str(getattr(self.config, "header_background", "black")),
            background_color=background_color,
            shadow_color=shadow_color,
            place_variants=variants,
            central_styles=(getattr(self.config, "header_stage_name_style", "bold"),
                getattr(self.config, "header_stage_statistics_style", "italic"),
                getattr(self.config, "header_location_style", "regular")),
            layout_components=components,
            layout_metrics=self.header_stage_reservation[1],
        )
        self.current_header_state = state
        return state

    def _header_state_for_target(
        self,
        target: WindowTarget,
        *,
        refresh_lines: bool = False,
    ) -> SlideshowHeaderState:
        """Build shared header content from a target and current stage context."""
        metadata = (
            target.header_metadata
            if isinstance(target.header_metadata, dict)
            else getattr(self, "current_track_metadata", None)
        )
        place = target.place_text
        if place is None:
            place = getattr(self, "time_lapse_place_text", None)
        lines = target.header_lines
        if refresh_lines or (not lines and isinstance(metadata, dict)):
            lines = selected_stage_header_lines(
                metadata,
                self.config,
                place_text=place,
            )
        metrics = tuple(target.header_metrics)
        if not metrics and isinstance(metadata, dict):
            points = timed_points_from_metadata(metadata)
            first_point = points[0] if points else None
            if first_point is not None:
                distance_before_stage = 0.0
                stage_index = getattr(self, "current_stage_index", None)
                stages = getattr(self, "stages", ())
                if isinstance(stage_index, int) and 0 <= stage_index < len(stages):
                    distance_before_stage = self._time_lapse_distance_before_stage(
                        stages[stage_index].map_index
                    )
                metrics = format_time_lapse_metrics(
                    distance_before_stage,
                    0.0,
                    safe_float(first_point.get("elevation_m")),
                )
        return self._build_header_state(
            tuple(lines),
            metrics,
            metadata,
            place=place,
            clock_time=target.clock_time,
            clock_date_text=target.clock_date_text,
            running_speed_kmh=target.running_speed_kmh,
            speedometer_maximum_kmh=target.speedometer_maximum_kmh,
            weather=target.weather,
            place_variants=target.place_variants,
        )

    def _debug_assert_header_state_applied(
        self,
        state: Optional[SlideshowHeaderState],
        *renderers,
    ) -> None:
        """Verify shared-state generations without affecting release playback."""
        if state is None or not getattr(self.config, "debug", False):
            return
        for renderer in renderers:
            if renderer is None:
                continue
            if int(getattr(renderer, "header_state_generation", -1)) != state.generation:
                raise AssertionError("header renderer does not use the current shared state")

    def _refresh_photo_overlays(self) -> None:
        """Refresh the unified header without redrawing the current image."""
        if (
            (
                self.time_lapse_active
                or getattr(self, "standard_route_tracking_active", False)
            )
            and self.time_lapse_stage is not None
        ):
            self._set_time_lapse_views()
            return
        source_target = self.role_targets.get("photo") or self.role_targets.get("map")
        state = (
            self._header_state_for_target(source_target, refresh_lines=True)
            if source_target is not None
            else self.current_header_state
        )
        active_presenters = []
        for role, target in self.role_targets.items():
            presenter = self._presenter_for_role(role)
            if presenter is None:
                continue
            if all(presenter is not current for current in active_presenters):
                active_presenters.append(presenter)
            presenter.apply_header_state(
                state,
                enabled=True,
                mode=self._header_mode_for_target(target),
            )
        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is not None and all(
                presenter is not current for current in active_presenters
            ):
                presenter.apply_header_state(None, enabled=False)
        self._raise_global_overlay_layers()

    def _continue_time_lapse_after_navigation(self) -> None:
        """Resume animation after one arrow-key step without changing playback mode."""
        if self.manual_mode or self.paused or self.time_lapse_stage is None:
            return
        if getattr(self.time_lapse_stage, "relation", None) is not None:
            self._schedule_special_time_lapse_advance(
                self.time_lapse_media_remaining or self.config.duration
            )
            return
        self.time_lapse_last_tick = time.monotonic()
        delay = max(
            0.0,
            float(getattr(self, "time_lapse_navigation_hold_until", 0.0))
            - self.time_lapse_last_tick,
        )
        if delay > 0.0:
            self._schedule_time_lapse_tick(delay)
        else:
            self._time_lapse_tick()

    def _begin_time_lapse_arrow_navigation(self) -> None:
        """Invalidate pending playback work and start a fresh navigation hold."""
        self.time_lapse_navigation_generation = int(
            getattr(self, "time_lapse_navigation_generation", 0)
        ) + 1
        self.time_lapse_navigation_hold_until = (
            time.monotonic() + TIME_LAPSE_NAVIGATION_HOLD_SECONDS
        )
        if getattr(self, "active_callback", None) is not None:
            self.active_callback.cancel()
            self.active_callback = None
        if getattr(self, "time_lapse_handle", None) is not None:
            self.time_lapse_handle.cancel()
            self.time_lapse_handle = None
        for presenter in (
            getattr(self, "photo_presenter", None),
            getattr(self, "map_presenter", None),
        ):
            if presenter is not None and hasattr(presenter, "cancel_pending"):
                presenter.cancel_pending()

    def _time_lapse_adjacent_media_index(self, forward: bool) -> int:
        """Return the neighboring media-queue index for one arrow-key step."""
        cursor = int(getattr(self, "time_lapse_media_cursor", 0))
        current_media = getattr(self, "time_lapse_current_media", None)
        if current_media is not None:
            current_row = current_media[0]
            current_index = next(
                (
                    index
                    for index, (_fraction, row_index, _entry) in enumerate(
                        getattr(self, "time_lapse_media_queue", ())
                    )
                    if row_index == current_row
                ),
                max(-1, cursor - 1),
            )
            return current_index + (1 if forward else -1)
        return cursor if forward else cursor - 1

    def _navigate_to_time_lapse_media(self, queue_index: int) -> bool:
        """Display one exact media event and retain the automatic playback mode."""
        if not 0 <= queue_index < len(self.time_lapse_media_queue):
            return False
        if self.time_lapse_current_media is not None:
            self._end_time_lapse_media(redraw=False)
        fraction, row_index, entry = self.time_lapse_media_queue[queue_index]
        self.time_lapse_overview_preview_active = False
        self.time_lapse_overview_inset_active = False
        self.time_lapse_stage_map_preview_active = False
        if row_index < int(getattr(self, "time_lapse_control_row_cursor", -1)):
            self._reconstruct_control_state_before(row_index)
            self.time_lapse_control_row_cursor = row_index - 1
        if row_index < int(getattr(self, "time_lapse_audio_row_cursor", -1)):
            self._sync_audio_row(row_index - 1)
            self.time_lapse_audio_row_cursor = row_index - 1
        self.time_lapse_progress = min(1.0, fraction)
        self.time_lapse_media_cursor = queue_index + 1
        if not self._start_time_lapse_media(
            row_index,
            entry,
            navigation_generation=int(
                getattr(self, "time_lapse_navigation_generation", 0)
            ),
        ):
            return bool(self.time_lapse_control_deferred)
        self._continue_time_lapse_after_navigation()
        return True

    def _prepare_standard_stage_assets(self, stage_index: int) -> bool:
        """Load one stage's map context without displaying intermediate rows."""
        if not 0 <= stage_index < len(self.stages):
            return False
        stage = self.stages[stage_index]
        self._prime_context_before_index(stage.map_index)
        self.current_date = stage.date_text
        cache_entry = self._load_stage_entry(stage_index, False)
        if cache_entry is None:
            return False
        self.current_track_path = cache_entry.map_path
        self.current_elevation_profile_image = cache_entry.elevation_profile
        self.current_track_metadata = cache_entry.metadata
        if cache_entry.rendered_image is None:
            cache_entry.rendered_image = draw_dynamic_map_overlay(
                cache_entry.image,
                cache_entry.metadata,
                self.config,
                show_header=False,
                relation_title=stage.directive.relation,
            )
        self.current_track_image = cache_entry.rendered_image
        self.current_stage_index = stage_index
        return True

    def _show_standard_stage_map_only(self, stage_index: int, *, immediate: bool = False) -> None:
        """Enter a stage at its Stage Map, including during backward navigation."""
        if not self._prepare_standard_stage_assets(stage_index):
            return
        stage = self.stages[stage_index]
        self.playlist_index = stage.map_index + 1
        self.current_display_index = stage.map_index
        self.pending_display_index = stage.map_index
        self.current_phase = PlaybackPhase.STAGE_MAP
        self.current_stage_media_position = None
        if self.map_presenter is not None:
            cache_entry = self._cached_stage_entry(stage_index, False)
            if (
                cache_entry is not None
                and cache_entry.rendered_overview is None
                and self.current_overview_image is not None
                and self.current_overview_metadata is not None
                and self.current_track_metadata is not None
            ):
                cache_entry.rendered_overview = draw_overview_overlay(
                    self.current_overview_image,
                    self.current_overview_metadata,
                    self.current_track_metadata,
                    self.current_date,
                    self.config,
                    header_background=False,
                    show_caption=False,
                )
            overview = (
                cache_entry.rendered_overview
                if cache_entry is not None and cache_entry.rendered_overview is not None
                else self.current_overview_image
            )
            targets = [
                WindowTarget(
                    "photo",
                    (
                        self.current_track_image
                        if self._uses_persistent_dual_profile()
                        else self._stage_map_with_elevation_profile(stage.directive.relation)
                    ),
                    Transition.SWITCH,
                )
            ]
            if overview is not None:
                targets.append(
                    WindowTarget(
                        "map",
                        overview,
                        Transition.SWITCH if immediate else Transition.FADE,
                        **(
                            self._dual_profile_target_values(
                                overview,
                                self.current_overview_metadata,
                                pilgrim_state=self._profile_track_state_at_distance(0.0),
                            )
                            if stage.directive.relation is None
                            else {}
                        ),
                    )
                )
            next_callback = (
                lambda index=stage_index: self._start_standard_route_tracking_stage(index)
                if stage_index is not None
                and self._standard_route_tracking_requested(
                    stage.directive.relation
                )
                else self._advance()
            )
        else:
            targets = [
                WindowTarget(
                    "photo",
                    self._stage_map_with_elevation_profile(stage.directive.relation),
                    Transition.SWITCH,
                )
            ]
            next_callback = self._show_standard_stage_overview
        self._display_state(
            DisplayState(
                targets=targets,
                next_callback=next_callback,
                auto_delay=self.config.duration,
                description="Stage map",
                playlist_index=self.playlist_index,
            )
        )

    def _show_standard_stage_media(self, stage_index: int, media_position: int) -> None:
        """Restore one exact medium with the correct map/date context."""
        if not self._prepare_standard_stage_assets(stage_index):
            return
        stage = self.stages[stage_index]
        if not 0 <= media_position < len(stage.media_indexes):
            self._show_standard_stage_map_only(stage_index)
            return
        row_index = stage.media_indexes[media_position]
        self._prime_context_before_index(row_index)
        self.playlist_index = row_index
        self.pending_display_index = None
        self._advance()

    def _start_time_lapse_at_media_row(
        self,
        stage_index: int,
        row_index: int,
        entry: PhotoListEntry,
    ) -> None:
        """Re-enter Time-Lapse at a medium reached without its map row."""
        stage = self.stages[stage_index]
        self._prime_context_before_index(stage.map_index)
        self.playlist_index = stage.map_index + 1
        self.pending_display_index = stage.map_index
        self.current_display_index = stage.map_index
        self._start_time_lapse_stage(
            stage.map_index,
            stage.directive.filename,
            resume_media=(row_index, entry),
            relation=stage.directive.relation,
        )

    def _jump_to_playlist_row(
        self,
        row_index: int,
        *,
        reconstruct_control: bool = True,
    ) -> bool:
        """Jump a running show to one exact control-file row."""
        row_index = int(row_index)
        if not 0 <= row_index < len(self.playlist_lines):
            return False
        if reconstruct_control and hasattr(self, "control_directives"):
            self._reconstruct_control_state_before(row_index)
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        if self.time_lapse_stage is not None or self.time_lapse_handle is not None:
            self._cancel_time_lapse_stage()
        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is not None:
                presenter.cancel_pending()

        stage_index = stage_index_for_playlist_row(self.stages, row_index)
        stage = self.stages[stage_index] if stage_index is not None else None
        if stage is not None and row_index in stage.media_indexes:
            media_position = stage.media_indexes.index(row_index)
            GPSTrackShowApp._sync_audio_row(self, row_index)
            if self.time_lapse_active:
                entry = parse_photo_entry(self.playlist_lines[row_index])
                self._start_time_lapse_at_media_row(
                    stage_index,
                    row_index,
                    entry,
                )
            else:
                self._show_standard_stage_media(stage_index, media_position)
            return True

        GPSTrackShowApp._sync_audio_row(self, row_index - 1)
        self._prime_context_before_index(row_index)
        self.playlist_index = row_index
        self.pending_display_index = None
        self.current_display_index = None
        self._advance()
        return True

    def _step_forward(self) -> None:
        """Advance once while retaining the current automatic/manual mode."""
        debug_print(self.config, "Forward navigation requested")
        if self._cancel_control_pause(continue_after=True):
            return
        if self.awaiting_intro_start:
            self._begin_intro_playback()
            return
        if (
            (
                self.time_lapse_active
                or getattr(self, "standard_route_tracking_active", False)
            )
            and self.time_lapse_stage is not None
        ):
            self._begin_time_lapse_arrow_navigation()
            target_media_index = self._time_lapse_adjacent_media_index(True)
            if self._navigate_to_time_lapse_media(target_media_index):
                return
            if self.time_lapse_stage.relation is not None:
                self._advance_special_time_lapse()
                return
            if self.time_lapse_current_media is not None:
                self._end_time_lapse_media()
            self.time_lapse_progress = 1.0
            self._finish_time_lapse_stage()
            return
        if not self.manual_mode:
            self.paused = False
            self.music_controller.set_slideshow_paused(False)
            if getattr(self, "narration_controller", None) is not None:
                self.narration_controller.set_slideshow_paused(False)
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        if self.current_state is not None and self.current_state.next_callback is not None:
            self.current_state.next_callback()

    def _show_previous_time_lapse_stage_or_intro(self) -> None:
        """Show the final meaningful state of the previous stage or the Intro."""
        standard_tracking = bool(
            getattr(self, "standard_route_tracking_active", False)
        )
        current_stage_index = self.current_stage_index
        if current_stage_index is not None and current_stage_index > 0:
            previous_stage = self.stages[current_stage_index - 1]
            self._cancel_time_lapse_stage()
            resume_media = (
                (
                    previous_stage.media_indexes[-1],
                    parse_photo_entry(
                        self.playlist_lines[previous_stage.media_indexes[-1]]
                    ),
                )
                if previous_stage.media_indexes
                else None
            )
            if resume_media is None:
                self.resume_phase_pending = (
                    PlaybackPhase.STAGE_OVERVIEW.value
                    if self._has_persistent_dual_profile_host()
                    else PlaybackPhase.ELEVATION_PROFILE.value
                )
            self._prime_context_before_index(previous_stage.map_index)
            self._start_time_lapse_stage(
                previous_stage.map_index,
                previous_stage.directive.filename,
                start_fraction=1.0 if resume_media is None else 0.0,
                resume_media=resume_media,
                relation=previous_stage.directive.relation,
                standard_tracking=standard_tracking,
            )
            return
        if self.intro_was_shown:
            self._cancel_time_lapse_stage()
            self._show_intro_phase(PlaybackPhase.INTRO_INFO)

    def _show_time_lapse_phase_before_motion(self) -> None:
        """Restore the last static stage phase before route motion/media."""
        self.time_lapse_progress = 0.0
        if self.time_lapse_current_media is not None:
            self._end_time_lapse_media(redraw=False)
        self.time_lapse_media_cursor = 0
        if (
            not self._has_persistent_dual_profile_host()
            and self._current_elevation_profile() is not None
        ):
            self._begin_time_lapse_stage_map_preview()
            return
        if should_show_stage_overview_preview(
            getattr(self, "map_presenter", None) is not None,
            getattr(self.config, "time_lapse_overview_on_stage_map_dual", True),
            0.0,
            False,
            self.time_lapse_stage.relation if self.time_lapse_stage is not None else None,
        ):
            self._show_time_lapse_overview_or_begin(
                0.0,
                None,
                self.time_lapse_stage.relation if self.time_lapse_stage is not None else None,
            )
            return
        self._show_previous_time_lapse_stage_or_intro()

    def _step_backward(self) -> None:
        """Restore the previous displayed state without changing playback mode."""
        debug_print(self.config, "Backward navigation requested")
        self._cancel_control_pause(continue_after=False)
        if (
            (
                self.time_lapse_active
                or getattr(self, "standard_route_tracking_active", False)
            )
            and self.time_lapse_stage is not None
        ):
            self._begin_time_lapse_arrow_navigation()
            target_media_index = self._time_lapse_adjacent_media_index(False)
            if self._navigate_to_time_lapse_media(target_media_index):
                return
            if getattr(self, "time_lapse_stage_map_preview_active", False):
                if should_show_stage_overview_preview(
                    self.map_presenter is not None,
                    getattr(self.config, "time_lapse_overview_on_stage_map_dual", True),
                    0.0,
                    False,
                    self.time_lapse_stage.relation,
                ):
                    self.time_lapse_stage_map_preview_active = False
                    self.time_lapse_media_image = None
                    self.time_lapse_media_draw_frame = True
                    self._show_time_lapse_overview_or_begin(
                        0.0,
                        None,
                        self.time_lapse_stage.relation,
                    )
                else:
                    self._show_previous_time_lapse_stage_or_intro()
                return
            if self.time_lapse_overview_preview_active:
                if self.active_callback is not None:
                    self.active_callback.cancel()
                    self.active_callback = None
                self.time_lapse_overview_preview_active = False
                self.time_lapse_overview_inset_active = False
                self.time_lapse_media_image = None
                self._show_previous_time_lapse_stage_or_intro()
                return
            if self.time_lapse_stage.relation in {None, ""}:
                self._show_time_lapse_phase_before_motion()
                return
            if (
                self.time_lapse_stage.relation is not None
                and self.time_lapse_current_media is not None
            ):
                self._end_time_lapse_media(redraw=True)
                self.time_lapse_media_cursor = 0
                self._continue_time_lapse_after_navigation()
                return
            current_map_index = (
                self.time_lapse_stage.map_index
                if self.time_lapse_stage is not None
                else next(
                    (
                        index
                        for index in range(max(0, self.playlist_index - 1), -1, -1)
                        if parse_map_directive(self.playlist_lines[index]) is not None
                    ),
                    None,
                )
            )
            previous_map_index = (
                next(
                    (
                        index
                        for index in range(current_map_index - 1, -1, -1)
                        if parse_map_directive(self.playlist_lines[index]) is not None
                    ),
                    None,
                )
                if current_map_index is not None
                else None
            )
            if previous_map_index is None:
                debug_print(self.config, "No previous time-lapse stage available")
                return
            self._cancel_time_lapse_stage()
            self._prime_context_before_index(previous_map_index)
            previous_directive = parse_map_directive(self.playlist_lines[previous_map_index])
            if previous_directive is None:
                return
            previous_filename = previous_directive.filename
            previous_stage = self._collect_time_lapse_stage(
                previous_map_index,
                previous_filename,
                previous_directive.relation,
            )
            resume_media = (
                (previous_stage.media_indexes[-1], previous_stage.media_entries[-1])
                if previous_stage.media_entries
                else None
            )
            self._start_time_lapse_stage(
                previous_map_index,
                previous_filename,
                start_fraction=1.0 if resume_media is None else 0.0,
                resume_media=resume_media,
                relation=previous_directive.relation,
            )
            return
        if not self.manual_mode:
            self.paused = False
            self.music_controller.set_slideshow_paused(False)
            if getattr(self, "narration_controller", None) is not None:
                self.narration_controller.set_slideshow_paused(False)
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        if self.current_phase == PlaybackPhase.INTRO_OVERVIEW and self.intro_was_shown:
            self._show_intro_phase(PlaybackPhase.INTRO_INFO)
            return
        if self.current_phase == PlaybackPhase.INTRO_INFO:
            return
        if self.current_stage_index is not None:
            stage = self.stages[self.current_stage_index]
            if self.current_phase == PlaybackPhase.MEDIA:
                media_position = self.current_stage_media_position
                if media_position is not None and media_position > 0:
                    self._show_standard_stage_media(
                        self.current_stage_index,
                        media_position - 1,
                    )
                    return
                self.playlist_index = stage.map_index + 1
                self._show_standard_stage_overview()
                return
            if self.current_phase == PlaybackPhase.STAGE_OVERVIEW:
                self._show_standard_stage_map_only(self.current_stage_index)
                return
            if self.current_phase == PlaybackPhase.STAGE_MAP:
                previous_stage_index = self.current_stage_index - 1
                if previous_stage_index >= 0:
                    previous_stage = self.stages[previous_stage_index]
                    if previous_stage.media_indexes:
                        self._show_standard_stage_media(
                            previous_stage_index,
                            len(previous_stage.media_indexes) - 1,
                        )
                    else:
                        self._show_standard_stage_map_only(previous_stage_index)
                    return
                if self.intro_was_shown:
                    self._show_intro_phase(PlaybackPhase.INTRO_INFO)
                    return
        current_index = self.current_display_index
        if current_index is None:
            current_index = self.playlist_index
        previous_index = previous_displayable_playlist_index(self.playlist_lines, current_index)
        if previous_index is None:
            debug_print(self.config, "No previous playlist entry available")
            return
        self._prime_context_before_index(previous_index)
        self.playlist_index = previous_index
        self.pending_display_index = None
        self._advance()

    def _available_screens(self) -> list[object]:
        """Return currently available macOS screens."""
        try:
            return list(NSScreen.screens())
        except Exception:
            return []

    def _current_map_aspect_ratio(self) -> float:
        """Return the aspect ratio of the best map currently available."""
        for image in (
            getattr(self, "current_stage_overview_image", None),
            getattr(self, "current_overview_image", None),
            getattr(self, "current_track_image", None),
        ):
            if image is None:
                continue
            width, height = image_size_tuple(image)
            if width > 0.0 and height > 0.0:
                return width / height
        return DEFAULT_WINDOW_WIDTH / DEFAULT_WINDOW_HEIGHT

    def _apply_window_to_screen(
        self,
        window,
        screen,
        floating: bool,
        half_size: bool = False,
        content_aspect_ratio: Optional[float] = None,
    ) -> None:
        """Place one window onto one screen."""
        if window is None or screen is None:
            return
        frame = screen.visibleFrame()
        if half_size or content_aspect_ratio is not None:
            maximum_width = frame.size.width / 2.0 if half_size else frame.size.width
            maximum_height = frame.size.height / 2.0 if half_size else frame.size.height
            if content_aspect_ratio is None:
                width, height = maximum_width, maximum_height
            else:
                width, height = fit_size_to_aspect(
                    maximum_width,
                    maximum_height,
                    content_aspect_ratio,
                )
            x_pos = frame.origin.x + frame.size.width - width if half_size else frame.origin.x + (frame.size.width - width) / 2.0
            y_pos = frame.origin.y if half_size else frame.origin.y + (frame.size.height - height) / 2.0
            window.setFrame_display_(NSMakeRect(x_pos, y_pos, width, height), True)
        else:
            window.setFrame_display_(frame, True)
        window.setLevel_(NSFloatingWindowLevel if floating else 0)
        window.orderFrontRegardless()

    def _configure_map_window_for_screens(self, screens: list[object]) -> None:
        """Keep a one-screen map visible while preserving dual-screen fullscreen."""
        if self.map_window is None or not screens:
            return
        parent_window = self.map_window.parentWindow()
        if len(screens) == 1:
            self.map_window.setCollectionBehavior_(NSWindowCollectionBehaviorFullScreenAuxiliary)
            if self.photo_window is not None and parent_window is None:
                self.photo_window.addChildWindow_ordered_(self.map_window, NSWindowAbove)
        else:
            self.map_window.setCollectionBehavior_(NSWindowCollectionBehaviorFullScreenPrimary)
            if parent_window is not None:
                parent_window.removeChildWindow_(self.map_window)

    def _apply_screen_layout(self, *, preserve_photo_frame: bool = False) -> None:
        """Place slideshow windows onto screens according to current mode."""
        if self.config.join_windows or not self.config.mapwindow or self.map_window is None:
            if self.fullscreen_active and self.photo_window is not None:
                self.schedule_callback(0.1, lambda: self.photo_window.toggleFullScreen_(None))
            return

        screens = self._available_screens()
        if not screens:
            return

        primary_screen = screens[1] if len(screens) > 1 else screens[0]
        secondary_screen = screens[0]

        self._configure_map_window_for_screens(screens)

        if not preserve_photo_frame:
            self._apply_window_to_screen(self.photo_window, primary_screen, False)
        elif self.photo_window is not None:
            # Opening a secondary map window in normal windowed mode must not
            # turn the existing presentation window into a screen-sized window.
            self.photo_window.orderFrontRegardless()
        self._apply_window_to_screen(
            self.map_window,
            secondary_screen,
            len(screens) == 1,
            half_size=bool(len(screens) == 1),
            content_aspect_ratio=self._current_map_aspect_ratio(),
        )

        if self.fullscreen_active:
            self.photo_window.makeKeyAndOrderFront_(None)
            self.schedule_callback(0.1, lambda: self.photo_window.toggleFullScreen_(None))
            if len(screens) > 1:
                self.map_window.orderFrontRegardless()
                self.schedule_callback(0.35, lambda: self.map_window.toggleFullScreen_(None))
            else:
                self.schedule_callback(
                    0.45,
                    lambda: self._apply_window_to_screen(
                        self.map_window,
                        screens[0],
                        True,
                        half_size=True,
                        content_aspect_ratio=self._current_map_aspect_ratio(),
                    ),
                )

    def _swap_window_screens(self) -> None:
        """Swap routed content between the fixed photo/map windows."""
        if self.config.join_windows or not self.config.mapwindow or self.map_window is None:
            debug_print(self.config, "Screen swap ignored because no separate map window is active")
            return
        old_photo_target = self.role_targets.get("photo")
        old_map_target = self.role_targets.get("map")
        old_photo_presenter = self._presenter_for_role("photo")
        old_map_presenter = self._presenter_for_role("map")
        photo_image = getattr(old_photo_presenter, "current_image", None) or (old_photo_target.image if old_photo_target is not None else None)
        map_image = getattr(old_map_presenter, "current_image", None) or (old_map_target.image if old_map_target is not None else None)
        self.screen_swap = not self.screen_swap
        debug_print(self.config, f"Swapping routed window content: swapped={self.screen_swap}")
        self._update_window_titles()
        swap_targets = []
        if old_photo_target is not None and photo_image is not None:
            swap_targets.append(replace(old_photo_target, image=photo_image, transition=Transition.SWITCH))
        if old_map_target is not None and map_image is not None:
            swap_targets.append(replace(old_map_target, image=map_image, transition=Transition.SWITCH))
        if swap_targets:
            self._show_targets(swap_targets, on_complete=None)
            self.role_targets = {target.presenter_name: target for target in swap_targets}
            self._reset_photo_layouts(None, preserve_current_image=True)
        if self.time_lapse_stage is not None:
            self._set_time_lapse_views()

    def _toggle_fullscreen(self) -> None:
        """Toggle fullscreen/window mode."""
        self.fullscreen_active = not self.fullscreen_active
        debug_print(self.config, f"Toggling fullscreen: active={self.fullscreen_active}")
        self._refresh_header_layouts()
        if self.config.join_windows or not self.config.mapwindow or self.map_window is None:
            if self.photo_window is not None:
                self.photo_window.toggleFullScreen_(None)
                self.schedule_callback(0.05, self._refresh_header_layouts)
            return

        screens = self._available_screens()
        if self.photo_window is not None:
            self.photo_window.toggleFullScreen_(None)
            self.schedule_callback(0.05, self._refresh_header_layouts)
        if len(screens) > 1 and self.map_window is not None:
            self.schedule_callback(0.15, lambda: self.map_window.toggleFullScreen_(None))
        elif self.map_window is not None:
            self.map_window.setLevel_(NSFloatingWindowLevel if self.fullscreen_active else 0)
            if screens:
                self._apply_window_to_screen(
                    self.map_window,
                    screens[0],
                    self.fullscreen_active,
                    half_size=True,
                    content_aspect_ratio=self._current_map_aspect_ratio(),
                )
            self.map_window.orderFrontRegardless()
        if not self.fullscreen_active:
            self.schedule_callback(0.3, self._apply_screen_layout)

    def _refresh_header_layouts(self) -> None:
        """Regenerate size-dependent header layers after window geometry changes."""
        if (
            (
                getattr(self, "time_lapse_active", False)
                or getattr(self, "standard_route_tracking_active", False)
            )
            and getattr(self, "time_lapse_stage", None) is not None
        ):
            self._set_time_lapse_views()
            return
        for presenter in (
            getattr(self, "photo_presenter", None),
            getattr(self, "map_presenter", None),
        ):
            if presenter is not None:
                presenter.refresh_header_layout()

    def schedule_callback(self, delay_seconds: float, callback: Callable[[], None]):
        debug_print(self.config, f"Scheduling callback in {delay_seconds:.3f}s for {getattr(callback, '__name__', repr(callback))}")
        token = self._next_timer_token
        self._next_timer_token += 1
        target = TimerTarget.alloc().initWithCallback_owner_token_(callback, self, token)
        target.debug_config = self.config
        target.debug_context = getattr(callback, "__name__", repr(callback))
        timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            max(0.0, delay_seconds),
            target,
            "fire:",
            None,
            False,
        )
        handle = ScheduledCallback(timer, target, self, token)
        self.timer_handles[token] = handle
        return handle

    def _release_timer_handle(self, token: int) -> None:
        """Remove a completed/cancelled one-shot timer and its captured callback."""
        handle = self.timer_handles.pop(token, None)
        if handle is not None:
            handle.dispose()

    def window_will_close(self, window, role: str) -> None:
        """Close only the requested secondary view; the primary window quits."""
        if role == "map":
            self._deactivate_separate_map_window(window_already_closing=True)
            return
        if self.running:
            self.quit()

    def window_did_enter_fullscreen(self, role: str) -> None:
        """Arm a waiting first overview only after its native window is visible."""
        role = str(role)
        self.fullscreen_window_roles.add(role)
        self._refresh_header_layouts()
        self._finish_startup_fullscreen_wait()
        self._finish_first_overview_fullscreen_wait(role)

    def window_did_exit_fullscreen(self, role: str) -> None:
        """Forget native fullscreen readiness after a window leaves that mode."""
        self.fullscreen_window_roles.discard(str(role))
        self._refresh_header_layouts()

    def window_did_resize(self, _role: str) -> None:
        """Immediately rebuild overlays for the window's new backing size."""
        self._refresh_header_layouts()

    def _first_overview_fullscreen_role(self, first_overview: bool) -> Optional[str]:
        """Return the stage-window role whose fullscreen transition is pending."""
        if not first_overview or not self.fullscreen_active:
            return None
        role = "map" if self.screen_swap and self.map_presenter is not None else "photo"
        return None if role in self.fullscreen_window_roles else role

    def _startup_fullscreen_roles(self) -> set[str]:
        """Return native fullscreen windows that must settle before resume playback."""
        if not self.fullscreen_active:
            return set()
        roles = {"photo"} if self.photo_window is not None else set()
        if (
            self.map_window is not None
            and not self.config.join_windows
            and len(self._available_screens()) > 1
        ):
            roles.add("map")
        return roles

    def _show_startup_overview_preview(self) -> None:
        """Keep stage-specific launches off a blank screen while fullscreen settles."""
        if self.current_overview_image is None:
            overview_line = next(
                (
                    self.playlist_lines[index]
                    for index in range(
                        min(self.playlist_index, len(self.playlist_lines) - 1),
                        -1,
                        -1,
                    )
                    if self.playlist_lines[index].strip().startswith("#Overviewmap:")
                ),
                None,
            )
            if overview_line is not None:
                try:
                    self._handle_overview(overview_line.partition(":")[2].strip())
                except Exception as exc:
                    warn_message(f"could not prepare startup overview: {exc}")
        if self.current_overview_image is None:
            return
        targets = [
            WindowTarget("photo", self.current_overview_image, Transition.SWITCH)
        ]
        if self.map_presenter is not None:
            targets.append(
                WindowTarget("map", self.current_overview_image, Transition.SWITCH)
            )
        self.role_targets.update(
            {target.presenter_name: target for target in targets}
        )
        self._show_targets(targets, on_complete=None)

    def _begin_non_intro_playback(self) -> None:
        """Start sound and playlist advancement after native windows are stable."""
        if not self.running:
            return
        self.music_controller.start(self.playlist_index)
        self._show_startup_hint()
        self._advance()

    def _wait_for_startup_fullscreen(self, callback: Callable[[], None]) -> None:
        """Defer a stage-specific start until every fullscreen window is ready."""
        pending = self._startup_fullscreen_roles() - self.fullscreen_window_roles
        if not pending:
            self.schedule_callback(0.0, callback)
            return
        self.startup_playback_callback = callback
        self.startup_fullscreen_wait_handle = self.schedule_callback(
            FULLSCREEN_PLAYBACK_START_TIMEOUT_SECONDS,
            lambda: self._finish_startup_fullscreen_wait(force=True),
        )

    def _finish_startup_fullscreen_wait(self, *, force: bool = False) -> None:
        """Release one deferred startup after fullscreen completion or timeout."""
        callback = self.startup_playback_callback
        if callback is None:
            return
        if not force and (
            self._startup_fullscreen_roles() - self.fullscreen_window_roles
        ):
            return
        self.startup_playback_callback = None
        handle = self.startup_fullscreen_wait_handle
        self.startup_fullscreen_wait_handle = None
        if handle is not None and not force:
            handle.cancel()
        # Let AppKit complete the current fullscreen notification before the
        # first stage installs its retained canvases and starts its timer.
        self.schedule_callback(0.05, callback)

    def _finish_first_overview_fullscreen_wait(self, role: str) -> None:
        """Redraw the first overview and start its timer after fullscreen settles."""
        if self.first_overview_waiting_for_fullscreen_role != str(role):
            return
        self.first_overview_waiting_for_fullscreen_role = None
        if (
            not self.time_lapse_active
            or not self.time_lapse_overview_preview_active
            or self.current_phase != PlaybackPhase.STAGE_OVERVIEW
        ):
            return
        self._set_time_lapse_views()
        stage_window = self.map_window if role == "map" else self.photo_window
        if stage_window is not None:
            stage_window.displayIfNeeded()
        if not self.manual_mode and not self.paused:
            self._schedule_callback(
                self.config.duration,
                self._continue_after_time_lapse_overview,
            )

    def _current_marked_overview_image(self):
        """Return the best retained overview for a newly shown map window."""
        if self.current_stage_overview_image is not None:
            return self.current_stage_overview_image
        if (
            self.current_overview_image is not None
            and self.current_overview_metadata is not None
            and self.current_track_metadata is not None
        ):
            return draw_overview_overlay(
                self.current_overview_image,
                self.current_overview_metadata,
                self.current_track_metadata,
                self.current_date,
                self.config,
                header_background=False,
                show_caption=False,
            )
        return self.current_overview_image

    def _current_standard_profile_media_state(self) -> Optional[dict]:
        """Resolve the current Standard medium from its saved row and sidecar."""
        row_index = self.current_display_index
        if row_index is None or not 0 <= row_index < len(self.playlist_lines):
            return None
        line = self.playlist_lines[row_index]
        if line.lstrip().startswith("#"):
            return None
        try:
            entry = parse_photo_entry(line)
        except Exception:
            return None
        path = resolve_path(self.config.photodir, entry.source_name)
        metadata = try_read_photo_metadata(media_sidecar_path(path), path) or {}
        latitude = safe_float(metadata.get("latitude"))
        longitude = safe_float(metadata.get("longitude"))
        if latitude is None or longitude is None:
            latitude, longitude = entry.latitude, entry.longitude
        return photo_track_state(
            self.current_track_metadata,
            latitude,
            longitude,
            parse_iso_datetime(metadata.get("datetime_iso")),
        )

    def _raise_time_lapse_view(self, view) -> None:
        """Reattach one retained Time-Lapse canvas above standard image layers."""
        if view is None:
            return
        host = view.superview()
        if host is None:
            return
        view.removeFromSuperview()
        view.setFrame_(host.bounds())
        host.addSubview_(view)
        view.setHidden_(False)
        view.setNeedsDisplay_(True)
        self._raise_global_overlay_layers()

    def _raise_time_lapse_views(self) -> None:
        """Expose both Time-Lapse canvases in deterministic front-to-back order."""
        for view in (self.time_photo_view, self.time_map_view):
            self._raise_time_lapse_view(view)

    def _raise_time_lapse_map_view(self) -> None:
        """Reattach a restored map canvas above its presenter's image layers."""
        self._raise_time_lapse_view(self.time_map_view)

    def _refresh_separate_map_window_content(self) -> None:
        """Populate a newly created or restored secondary window immediately."""
        if self.map_window is None:
            return
        if (
            (
                self.time_lapse_active
                or getattr(self, "standard_route_tracking_active", False)
            )
            and self.time_lapse_stage is not None
        ):
            self._raise_time_lapse_map_view()
            self._set_time_lapse_views()
        else:
            if self.time_map_view is not None:
                self.time_map_view.setHidden_(True)
            overview_image = self._current_marked_overview_image()
            if self.map_presenter is not None:
                self.map_presenter.set_content_visible(True)
                if overview_image is not None:
                    media_state = (
                        self._current_standard_profile_media_state()
                        if getattr(self, "current_phase", None) == PlaybackPhase.MEDIA
                        else None
                    )
                    profile_allowed = bool(
                        getattr(self, "current_stage_index", None) is not None
                        and 0 <= self.current_stage_index < len(getattr(self, "stages", ()))
                        and self.stages[self.current_stage_index].directive.relation is None
                    )
                    target = WindowTarget(
                        "map",
                        overview_image,
                        Transition.SWITCH,
                        **(
                            self._dual_profile_target_values(
                                overview_image,
                                self.current_overview_metadata,
                                pilgrim_state=(
                                    self._profile_track_state_at_distance(0.0)
                                    if media_state is None
                                    else None
                                ),
                                media_state=media_state,
                            )
                            if profile_allowed
                            else {}
                        ),
                    )
                    if hasattr(self, "role_targets"):
                        self.role_targets["map"] = target
                    if hasattr(self.map_presenter, "set_header_reference_image"):
                        self.map_presenter.set_header_reference_image(
                            overview_image, False, True, getattr(self, "current_overview_metadata", None))
                    self.map_presenter.transition_to(
                        overview_image,
                        Transition.SWITCH,
                    )
                    if hasattr(self.map_presenter, "set_elevation_profile"):
                        self.map_presenter.set_elevation_profile(
                            target.image,
                            target.map_metadata,
                            target.elevation_profile_image,
                            target.elevation_profile_metadata,
                            target.profile_pilgrim_marker,
                            target.profile_media_marker,
                            visible=bool(
                                self._uses_persistent_dual_profile()
                                and target.elevation_profile_image is not None
                            ),
                            route_color=type_route_color((target.elevation_profile_metadata or {}).get("track_type"),
                                getattr(self.config, "track_type_colors", tuple(TYPE_COLORS.items()))),
                        )
                    header_state = getattr(self, "current_header_state", None)
                    if header_state is None:
                        header_state = self._header_state_for_target(
                            target,
                            refresh_lines=True,
                        )
                    header_mode = self._header_mode_for_target(target)
                    self.map_presenter.apply_header_state(
                        header_state,
                        enabled=header_mode != "off",
                        mode=header_mode,
                    )
                    self._raise_global_overlay_layers()
        content = self.map_window.contentView()
        content.setNeedsDisplay_(True)
        self.map_window.displayIfNeeded()

    def _create_separate_map_window(self, apply_layout: bool = True) -> None:
        """Create the optional overview/map window while playback continues."""
        if self.config.join_windows or getattr(self, "map_window", None) is not None:
            return
        set_runtime_map_window(self.config, True)
        restored = self.parked_map_resource is not None
        if restored:
            resource = self.parked_map_resource
            self.parked_map_resource = None
            self.map_window = resource["window"]
            self.map_presenter = resource["presenter"]
            self.time_map_view = resource["view"]
            if self.time_map_view is not None:
                self.time_map_view.setHidden_(False)
        else:
            self.map_window = self._create_window("GPSTrackShow - Maps", self.config.map_geometry, False)
            map_host = NSView.alloc().initWithFrame_(self.map_window.contentView().bounds())
            map_host.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            self.map_window.contentView().addSubview_(map_host)
            self._attach_time_lapse_view(map_host, "map")
            self.map_presenter = CocoaImagePresenter(
                map_host,
                self.config.background_color,
                self.schedule_callback,
                transition_duration_ms=self.config.transition_duration_ms,
            )
        self.map_window.makeKeyAndOrderFront_(None)
        self._update_window_titles()
        screens = self._available_screens()
        self._configure_map_window_for_screens(screens)
        if apply_layout and self.fullscreen_active and screens:
            target_screen = screens[0]
            self._apply_window_to_screen(
                self.map_window,
                target_screen,
                len(screens) == 1,
                half_size=len(screens) == 1,
                content_aspect_ratio=self._current_map_aspect_ratio(),
            )
            if len(screens) > 1 and not restored:
                self.schedule_callback(0.15, lambda: self.map_window and self.map_window.toggleFullScreen_(None))
        elif apply_layout and not self.fullscreen_active:
            self._apply_screen_layout(preserve_photo_frame=True)

        self._refresh_separate_map_window_content()
        if (
            getattr(self, "dual_screen_route_tracking_enabled", True)
            and not self.time_lapse_active
            and not getattr(self, "standard_route_tracking_active", False)
            and self.current_phase == PlaybackPhase.MEDIA
        ):
            self._start_standard_route_tracking_at_current_media()
        if self.map_window is not None:
            self.map_window.orderFrontRegardless()
            self.map_window.makeKeyWindow()
            self.app.activateIgnoringOtherApps_(True)
            # Fullscreen/window restoration is asynchronous in AppKit. Redraw
            # once more after it has settled so a parked window cannot remain black.
            self.schedule_callback(0.35, self._refresh_separate_map_window_content)

    def _dispose_retired_map_windows(self) -> None:
        """Clear heavyweight content without releasing bridged Cocoa wrappers."""
        for resource in self.retired_map_resources:
            if resource.get("disposed"):
                continue
            presenter = resource.get("presenter")
            retired_view = resource.get("view")
            delegate = resource.get("delegate")
            if delegate in self.window_delegates:
                self.window_delegates.remove(delegate)
            if presenter is not None:
                try:
                    presenter.dispose()
                except Exception:
                    pass
            if retired_view is not None:
                try:
                    retired_view._retire_content()
                except Exception:
                    pass
            resource["disposed"] = True

    def _close_retired_map_windows(self) -> None:
        """Close hidden map windows outside the keyboard event callback."""
        closed_any = False
        for resource in self.retired_map_resources:
            if resource.get("state") != "pending_close":
                continue
            window = resource.get("window")
            try:
                if window is not None:
                    window.close()
            except Exception:
                pass
            resource["state"] = "closed"
            closed_any = True
        if closed_any:
            self.schedule_callback(0.05, self._dispose_retired_map_windows)

    def _deactivate_separate_map_window(self, window_already_closing: bool = False) -> None:
        """Hide or retire the optional map window and continue in one window."""
        if self.config.join_windows:
            return
        getattr(self, "fullscreen_window_roles", set()).discard("map")
        window = getattr(self, "map_window", None)
        delegate = window.delegate() if window is not None else None
        presenter = self.map_presenter
        retired_view = self.time_map_view
        resource = {
            "window": window,
            "presenter": presenter,
            "delegate": delegate,
            "view": retired_view,
            "state": "closed" if window_already_closing else "pending_close",
            "disposed": False,
        }
        if window_already_closing and any(value is not None for value in (window, presenter, delegate, retired_view)):
            self.retired_map_resources.append(resource)
        set_runtime_map_window(self.config, False)
        self.screen_swap = False
        self.map_window = None
        self.map_presenter = None
        self.time_map_view = None
        if getattr(self, "standard_route_tracking_active", False):
            self._leave_standard_route_tracking(continue_stage=True)
        elif self.time_lapse_active and self.time_lapse_stage is not None:
            self._set_time_lapse_views()
        elif self.role_targets:
            self._show_targets(self._ordered_targets(self.role_targets), on_complete=None)
        self._update_window_titles("Single window")
        if window is not None and not window_already_closing:
            try:
                parent_window = window.parentWindow()
                if parent_window is not None:
                    parent_window.removeChildWindow_(window)
                window.orderOut_(None)
            except Exception:
                pass
            self.parked_map_resource = {
                "window": window,
                "presenter": presenter,
                "delegate": delegate,
                "view": retired_view,
            }
            return
        if window is None and presenter is None and delegate is None and retired_view is None:
            return
        if window_already_closing:
            self.schedule_callback(0.05, self._dispose_retired_map_windows)
            return
        # A programmatic `w` switch parks rather than closes the native window.
        # Only a window already being closed by AppKit reaches this point.

    def _toggle_window_mode(self) -> None:
        """Switch live between one window and a separate overview window."""
        if self.config.join_windows:
            self._show_temporary_status_overlay("Window switch unavailable in joined layout", 2.0)
            return
        if getattr(self, "map_window", None) is None:
            self._create_separate_map_window()
            self._show_temporary_status_overlay("Separate overview window", 2.0)
        else:
            self._deactivate_separate_map_window()
            self._show_temporary_status_overlay("Single window", 2.0)

    def _build_windows(self) -> None:
        debug_print(self.config, "Building Cocoa windows")
        if self.config.join_windows and self.config.mapwindow:
            self.photo_window = self._create_window("GPSTrackShow", self.config.photo_geometry, True)
            content_view = self.photo_window.contentView()
            split_view = NSSplitView.alloc().initWithFrame_(content_view.bounds())
            split_view.setVertical_(True)
            split_view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            content_view.addSubview_(split_view)

            photo_host = NSView.alloc().initWithFrame_(content_view.bounds())
            photo_host.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            map_host = NSView.alloc().initWithFrame_(content_view.bounds())
            map_host.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            split_view.addSubview_(photo_host)
            split_view.addSubview_(map_host)

            self._attach_time_lapse_view(photo_host, "photo")
            self._attach_time_lapse_view(map_host, "map")
            self.photo_presenter = CocoaImagePresenter(
                photo_host,
                self.config.background_color,
                self.schedule_callback,
                self.config.collage_size_min,
                self.config.collage_size_max,
                self.config.collage_max_images,
                self.config.transition_duration_ms,
            )
            self.map_presenter = CocoaImagePresenter(
                map_host,
                self.config.background_color,
                self.schedule_callback,
                transition_duration_ms=self.config.transition_duration_ms,
            )
            debug_print(self.config, "Created joined photo/map window")
            self.photo_window.makeKeyAndOrderFront_(None)
            self._update_window_titles()
            if self.config.fullscreen:
                self.schedule_callback(0.1, lambda: self.photo_window.toggleFullScreen_(None))
            return

        self.photo_window = self._create_window("GPSTrackShow - Photos", self.config.photo_geometry, True)
        photo_host = NSView.alloc().initWithFrame_(self.photo_window.contentView().bounds())
        photo_host.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
        self.photo_window.contentView().addSubview_(photo_host)
        self._attach_time_lapse_view(photo_host, "photo")
        self.photo_presenter = CocoaImagePresenter(
            photo_host,
            self.config.background_color,
            self.schedule_callback,
            self.config.collage_size_min,
            self.config.collage_size_max,
            self.config.collage_max_images,
            self.config.transition_duration_ms,
        )
        debug_print(self.config, "Created photo window")
        self.photo_window.makeKeyAndOrderFront_(None)
        self._update_window_titles()

        if self.config.mapwindow:
            self._create_separate_map_window(apply_layout=False)
            debug_print(self.config, "Created map window")

        self._apply_screen_layout()

    def _create_window(self, title: str, geometry: Optional[str], primary: bool):
        width, height, x_pos, y_pos = parse_geometry(geometry, DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT)
        debug_print(self.config, f"Creating window '{title}' geometry={width}x{height}+{x_pos}+{y_pos}")
        rect = NSMakeRect(x_pos, y_pos, width, height)
        style = (
            NSWindowStyleMaskTitled
            | NSWindowStyleMaskClosable
            | NSWindowStyleMaskMiniaturizable
            | NSWindowStyleMaskResizable
        )
        window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            rect,
            style,
            NSBackingStoreBuffered,
            False,
        )
        # PyObjC wrappers can otherwise outlive AppKit's native object after
        # close(), producing a zombie lookup when a window is created again.
        window.setReleasedWhenClosed_(False)
        window.setTitle_(title)
        behavior = (
            NSWindowCollectionBehaviorFullScreenPrimary
            if primary
            else NSWindowCollectionBehaviorFullScreenAuxiliary
        )
        window.setCollectionBehavior_(behavior)
        delegate = GPSTrackShowWindowDelegate.alloc().initWithController_role_(
            self,
            "photo" if primary else "map",
        )
        window.setDelegate_(delegate)
        self.window_delegates.append(delegate)
        return window

    def start(self, run_loop: bool = True) -> None:
        self.owns_run_loop = bool(run_loop)
        debug_print(self.config, "Starting application run loop" if self.owns_run_loop else "Starting embedded slideshow")
        if not self.time_lapse_active:
            self._prime_standard_resume_map_context()
            self._show_initial_photo_preview()
        self._run_memory_watchdog()
        self._poll_external_commands()
        if self.config.debug:
            self.music_controller.start(self.playlist_index)
            self._show_startup_hint()
            self._show_startup_test_image()
        elif self.intro_available:
            self.schedule_callback(0.0, self._start_intro_sequence)
        else:
            self._show_startup_overview_preview()
            self._wait_for_startup_fullscreen(self._begin_non_intro_playback)
        self.app.activateIgnoringOtherApps_(True)
        if self.owns_run_loop:
            self.app.run()

    def _intro_summary_lines(self) -> list[str]:
        """Build the short facts shown between the title and description."""
        metadata = intro_metadata_from_playlist(self.playlist_lines)
        lines = []
        if metadata.get("date_range"):
            lines.append(str(metadata["date_range"]))
        total_distance = 0.0
        has_distance = False
        first_stage_place = None
        last_stage_place = None
        endpoint_stages = [
            stage
            for stage in self.stages
            if stage.directive.relation in {None, ""}
        ] or list(self.stages)
        summary_by_map = self._summary_tracks_by_map_filename()
        modern = any(stage.member_contexts for stage in endpoint_stages)
        endpoint_indexes = {stage.map_index for stage in endpoint_stages}
        for stage_index, stage in enumerate(self.stages):
            if stage.map_index not in endpoint_indexes:
                continue
            row = self._stage_summary_row(stage_index)
            distance = self._summary_track_length(row)
            if distance > 0.0 and track_contributes(row):
                total_distance += distance
                has_distance = True
            start_place, destination = stage_name_endpoints(
                row.get("track_name") if isinstance(row, dict) else None
            )
            if modern:
                last_row = self._stage_summary_row(stage_index, last_member=True)
                _unused_start, destination = stage_name_endpoints(
                    last_row.get("track_name") if isinstance(last_row, dict) else None)
            if first_stage_place is None and start_place:
                first_stage_place = start_place
            if destination:
                last_stage_place = destination
        if modern:
            total_distance = self._time_lapse_total_distance()
            has_distance = total_distance > 0
        if not summary_by_map and endpoint_stages:
            endpoint_metadata = []
            for stage in (endpoint_stages[0], endpoint_stages[-1]):
                canonical = resolve_path(self._track_asset_dir(), stage.directive.filename)
                selected = resolve_track_map_variant(canonical, prefer_time_lapse=False) or canonical
                endpoint_metadata.append(
                    try_read_plot_metadata(selected.with_suffix(".json"))
                )
            first_start, _first_destination = stage_name_endpoints(
                endpoint_metadata[0].get("track_name")
                if isinstance(endpoint_metadata[0], dict)
                else None
            )
            _last_start, final_destination = stage_name_endpoints(
                endpoint_metadata[-1].get("track_name")
                if isinstance(endpoint_metadata[-1], dict)
                else None
            )
            first_stage_place = first_start
            last_stage_place = final_destination
        first_place = first_stage_place or metadata.get("first_place")
        last_place = last_stage_place or metadata.get("last_place")
        if first_place and last_place:
            lines.append(
                str(first_place)
                if first_place == last_place
                else f"{first_place} - {last_place}"
            )
        if has_distance:
            lines.append(f"Total traveled: {total_distance:.1f} km")
        return lines

    def _start_intro_sequence(self) -> None:
        """Show the information panel, then the clean overview, on a fresh Start."""
        if not self.running:
            return
        startup_started = time.perf_counter()
        if self.current_overview_image is None:
            overview_line = next(
                (
                    line
                    for line in self.playlist_lines
                    if line.strip().startswith("#Overviewmap:")
                ),
                None,
            )
            if overview_line is not None:
                self._handle_overview(overview_line.partition(":")[2].strip())
        debug_print(
            self.config,
            f"Startup timing: overview ready after {time.perf_counter() - startup_started:.3f}s",
        )
        if self.current_overview_image is None:
            width = (
                self.photo_presenter.host_view.bounds().size.width
                if self.photo_presenter is not None
                else DEFAULT_WINDOW_WIDTH
            )
            height = (
                self.photo_presenter.host_view.bounds().size.height
                if self.photo_presenter is not None
                else DEFAULT_WINDOW_HEIGHT
            )
            clean_overview = make_blank_canvas(
                width,
                height,
                COLOR_NAMES["white"],
            )
        else:
            clean_overview = self.current_overview_image
        self.intro_overview_image = clean_overview
        title = self.config.adventure_title or self.config.inputlist.stem
        title_image = None
        title_image_path = resolve_intro_title_image(
            self.config.adventure_title_image,
            self.config.photodir,
            self.playlist_lines,
        )
        if title_image_path is not None:
            try:
                title_image = load_media_preview(title_image_path)
            except Exception as exc:
                warn_message(f"could not load Intro title image {title_image_path}: {exc}")
        debug_print(
            self.config,
            f"Startup timing: title image ready after {time.perf_counter() - startup_started:.3f}s",
        )
        self.intro_information_image = draw_intro_information_panel(
            clean_overview,
            title,
            self.config.adventure_description,
            self._intro_summary_lines(),
            self.config,
            title_image=title_image,
        )
        debug_print(
            self.config,
            f"Startup timing: Intro composed after {time.perf_counter() - startup_started:.3f}s",
        )
        self.intro_was_shown = True
        self.awaiting_intro_start = True
        self._show_intro_phase(PlaybackPhase.INTRO_INFO)

    def _begin_intro_playback(self) -> None:
        """Advance the waiting title slide and begin normal timed playback."""
        if not self.awaiting_intro_start:
            return
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        self.awaiting_intro_start = False
        self._hide_startup_hint()
        self.music_controller.start(self.playlist_index)
        self.music_controller.set_slideshow_paused(False)
        if getattr(self, "narration_controller", None) is not None:
            self.narration_controller.set_slideshow_paused(False)
        self._show_intro_phase(PlaybackPhase.INTRO_OVERVIEW)

    def _show_intro_phase(self, phase: PlaybackPhase) -> None:
        """Display either Intro phase and retain deterministic navigation."""
        if phase == PlaybackPhase.INTRO_OVERVIEW:
            self._hide_startup_hint()
        if self.stages:
            self.playlist_index = self.stages[0].map_index
        if phase == PlaybackPhase.INTRO_INFO:
            image = self.intro_information_image or self.intro_overview_image
            next_callback = (
                self._begin_intro_playback
                if self.awaiting_intro_start
                else lambda: self._show_intro_phase(PlaybackPhase.INTRO_OVERVIEW)
            )
            description = "Adventure introduction"
        else:
            image = self.intro_overview_image
            next_callback = self._advance
            description = "Tour overview"
        if image is None:
            next_callback()
            return
        self.current_phase = phase
        self.current_stage_index = None
        self.current_stage_media_position = None
        self.pending_display_index = None
        targets = [WindowTarget("photo", image, Transition.SWITCH)]
        if self.map_presenter is not None and self.intro_overview_image is not None:
            targets.append(
                WindowTarget(
                    "map",
                    self.intro_overview_image,
                    Transition.SWITCH,
                )
            )
        self._display_state(
            DisplayState(
                targets=targets,
                next_callback=next_callback,
                auto_delay=(
                    None
                    if self.awaiting_intro_start
                    else self.config.duration
                ),
                description=description,
                playlist_index=self.playlist_index,
            )
        )
        if phase == PlaybackPhase.INTRO_INFO and self.awaiting_intro_start:
            self._show_startup_hint(
                bottom=True,
                wait_for_start=True,
            )
            self._schedule_callback(
                INTRO_AUTO_ADVANCE_SECONDS,
                self._begin_intro_playback,
            )

    def _restart_slideshow_from_title(self) -> None:
        """Reset transient playback state and replay the complete title sequence."""
        self.completed_replays += 1
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        self._cancel_time_lapse_stage()
        self.control_pause_active = False
        self.control_pause_resume_callback = None
        object.__setattr__(self.config, "duration", self.initial_duration)
        self.playback_style_override = None
        self._assign_playback_style(self.initial_playback_style)
        self.music_controller.set_slideshow_paused(True)
        if getattr(self, "narration_controller", None) is not None:
            self.narration_controller.set_slideshow_paused(True)
        GPSTrackShowApp._sync_audio_row(self, -1)
        self.current_state = None
        self.current_display_index = None
        self.pending_display_index = None
        self.current_phase = None
        self.current_stage_index = None
        self.current_stage_media_position = None
        self.current_track_image = None
        self.current_track_path = None
        self.current_track_metadata = None
        self.current_elevation_profile_image = None
        self.playlist_index = self.start_playlist_index
        self._prime_context_before_index(self.start_playlist_index)
        self.completed_naturally = False
        self.intro_available = True
        self.intro_was_shown = False
        self.awaiting_intro_start = False
        self._start_intro_sequence()

    def _show_black_end_slide(self) -> None:
        """Finish naturally on a retained black slide until the user quits."""
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        self._cancel_time_lapse_stage()
        self.awaiting_intro_start = False
        self._hide_startup_hint()
        self.music_controller.set_slideshow_paused(True)
        if getattr(self, "narration_controller", None) is not None:
            self.narration_controller.set_slideshow_paused(True)
        self.completed_naturally = True
        self.current_phase = None
        self.current_stage_index = None
        self.current_stage_media_position = None
        self.current_display_index = None
        targets = []
        for role, presenter in (
            ("photo", self.photo_presenter),
            ("map", self.map_presenter),
        ):
            if presenter is None:
                continue
            bounds = presenter.host_view.bounds()
            targets.append(
                WindowTarget(
                    role,
                    make_blank_canvas(
                        bounds.size.width,
                        bounds.size.height,
                        COLOR_NAMES["black"],
                    ),
                    Transition.FADE,
                )
            )
        self._display_state(
            DisplayState(
                targets=targets,
                next_callback=None,
                auto_delay=None,
                description="End",
                playlist_index=len(self.playlist_lines),
            )
        )

    def _prime_standard_resume_map_context(self) -> None:
        """Restore the track-map role before resuming directly on a standard medium."""
        map_index = self.resume_standard_map_index_pending
        if map_index is None or self.map_presenter is None:
            return
        line = self.playlist_lines[map_index]
        directive = parse_map_directive(line)
        if directive is None:
            return
        canonical_path = resolve_path(self._track_asset_dir(), directive.filename)
        track_path = resolve_track_map_variant(canonical_path, prefer_time_lapse=False) or canonical_path
        try:
            self.current_track_image = load_nsimage(track_path)
            self.current_track_path = track_path
            self.current_elevation_profile_image = None
            self.current_track_metadata = self._load_stage_metadata(track_path)
        except Exception as exc:
            warn_message(f"could not restore track map for resume: {exc}")
            return
        self.role_targets["map"] = WindowTarget("map", self.current_track_image, Transition.SWITCH)

    def _memory_debug_text(self) -> str:
        """Build the compact top-of-window memory report."""
        return (
            f"Memory {format_memory_size(self.memory_current_bytes)} "
            f"(peak {format_memory_size(self.memory_peak_bytes)}) "
            f"| playlist {self.current_display_index if self.current_display_index is not None else '-'} "
            f"| timers {len(self.timer_handles)}"
        )

    def _set_memory_overlay_visible(self, visible: bool, warning: bool = False) -> None:
        """Update the memory monitor on each active slideshow presenter."""
        text = self._memory_debug_text() if visible else None
        if self.photo_presenter is not None:
            self.photo_presenter.set_memory_text(text, visible, warning)
        if self.map_presenter is not None:
            self.map_presenter.set_memory_text(text, visible, warning)

    def _toggle_memory_debug(self) -> None:
        """Toggle the persistent memory monitor with uppercase D."""
        self.memory_debug_visible = not self.memory_debug_visible
        self._set_memory_overlay_visible(self.memory_debug_visible, self.memory_current_bytes is not None and self.memory_current_bytes >= self.memory_warning_bytes)

    def _run_memory_watchdog(self) -> None:
        """Poll current resident memory and stop before it threatens the Mac."""
        if not self.running or self.memory_stop_requested:
            return
        current_bytes = current_process_resident_bytes()
        if current_bytes is not None:
            self.memory_current_bytes = current_bytes
            self.memory_peak_bytes = max(self.memory_peak_bytes, current_bytes)
            warning_active = current_bytes >= self.memory_warning_bytes
            if self.memory_debug_visible or warning_active:
                self._set_memory_overlay_visible(True, warning_active)
            if warning_active and not self.memory_warning_emitted:
                self.memory_warning_emitted = True
                warn_message(
                    f"slideshow memory is {format_memory_size(current_bytes)}; "
                    f"it will stop at {format_memory_size(self.memory_critical_bytes)}"
                )
            if current_bytes >= self.memory_critical_bytes:
                self.memory_stop_requested = True
                message = (
                    f"The slideshow reached {format_memory_size(current_bytes)} of resident memory.\n\n"
                    f"It will now close to protect this Mac. The safety limit is "
                    f"{format_memory_size(self.memory_critical_bytes)}."
                )
                warn_message(message.replace("\n", " "))
                alert = NSAlert.alloc().init()
                alert.setMessageText_("Slide show stopped for memory safety")
                alert.setInformativeText_(message)
                alert.addButtonWithTitle_("Close Slide Show")
                alert.runModal()
                self.quit()
                return
        self.memory_watchdog_handle = self.schedule_callback(
            MEMORY_WATCHDOG_INTERVAL_SECONDS,
            self._run_memory_watchdog,
        )

    def _hide_startup_hint(self) -> None:
        """Hide the startup hint and cancel its pending timeout."""
        if self.startup_hint_hide_handle is not None:
            self.startup_hint_hide_handle.cancel()
            self.startup_hint_hide_handle = None
        if self.photo_presenter is not None:
            self.photo_presenter.set_startup_hint_visible(False)

    def _show_startup_hint(
        self,
        *,
        bottom: bool = False,
        wait_for_start: bool = False,
    ) -> None:
        """Show the temporary startup help hint on the photo screen."""
        if self.photo_presenter is None:
            return
        if self.startup_hint_hide_handle is not None:
            self.startup_hint_hide_handle.cancel()
        self.photo_presenter.set_startup_hint_visible(
            True,
            bottom=bottom,
            wait_for_start=wait_for_start,
        )
        self.startup_hint_hide_handle = self.schedule_callback(
            HELP_OVERLAY_PERSISTENCE_SECONDS,
            self._hide_startup_hint,
        )

    def _show_initial_photo_preview(self) -> None:
        """If a separate map window exists, preload the first photo in the photo window."""
        if self.photo_presenter is None or self.map_presenter is None or self.config.join_windows:
            return
        for line in self.playlist_lines[self.playlist_index :]:
            photo_path = resolve_preview_photo_from_line(self.config.photodir, line)
            if photo_path is None:
                continue
            try:
                preview_image = load_media_preview(photo_path)
            except Exception as exc:
                warn_message(f"could not preload preview media {photo_path}: {exc}")
                continue
            debug_print(self.config, f"Preloading first media preview into photo window: {photo_path}")
            self.role_targets["photo"] = WindowTarget(
                "photo",
                preview_image,
                Transition.SWITCH,
                photo_identity=str(photo_path.resolve()),
            )
            self.startup_preview_identity = str(photo_path.resolve())
            self._show_targets(self._ordered_targets(self.role_targets), on_complete=None)
            return

    def _display_state(self, state: DisplayState, *, _repeats_applied: bool = False) -> None:
        """Display one slideshow state without retaining older rendered images."""
        if (
            not _repeats_applied
            and not self.time_lapse_active
            and not self.standard_route_tracking_active
            and self.current_phase not in {
                PlaybackPhase.INTRO_INFO,
                PlaybackPhase.INTRO_OVERVIEW,
            }
        ):
            boundary_row = (
                self.pending_display_index
                if self.pending_display_index is not None
                else state.playlist_index
            )
            target = "media" if self.current_phase == PlaybackPhase.MEDIA else "all"

            def continue_display() -> None:
                if not any(item.video_path is not None for item in state.targets):
                    state.auto_delay = (
                        None if state.auto_delay is None else self.config.duration
                    )
                for item in state.targets:
                    if item.presenter_name == "photo":
                        item.transition = self._effective_photo_transition()
                self._display_state(state, _repeats_applied=True)

            if self._run_repeated_directives(
                boundary_row,
                target,
                continue_display,
            ):
                return
        self.control_flow_steps = 0
        self.music_controller.set_video_active(
            any(target.presenter_name == "photo" and target.video_path is not None for target in state.targets)
        )
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        merged_targets = dict(self.role_targets)
        for target in state.targets:
            merged_targets[target.presenter_name] = target
        self.role_targets = merged_targets
        state.targets = self._ordered_targets(merged_targets)
        self.current_state = state
        if self.pending_display_index is not None:
            self.current_display_index = self.pending_display_index
        self.playlist_index = state.playlist_index
        self._update_window_titles(state.description)
        self._show_targets(
            state.targets,
            on_complete=(
                (lambda: self._schedule_callback(state.auto_delay, state.next_callback))
                if (
                    not self.manual_mode
                    and not self.paused
                    and state.next_callback is not None
                    and state.auto_delay is not None
                )
                else None
            ),
        )
        self._publish_live_state()

    def _ordered_targets(self, target_map: dict[str, WindowTarget]) -> list[WindowTarget]:
        """Return role targets in photo/map order."""
        ordered = []
        for role_name in ("photo", "map"):
            target = target_map.get(role_name)
            if target is not None:
                ordered.append(target)
        return ordered

    def _effective_photo_transition(self) -> Transition:
        """Return the transition currently active for newly shown photos."""
        return self.active_transition

    def _current_photo_identity(self) -> Optional[str]:
        """Return the identity of the photo currently routed to the photo role."""
        target = self.role_targets.get("photo")
        if target is None:
            return None
        return target.photo_identity

    def _blank_photo_image(self):
        """Return one blank image sized to the photo presenter."""
        if self.photo_presenter is not None:
            bounds = self.photo_presenter.host_view.bounds()
            return make_blank_canvas(bounds.size.width, bounds.size.height, self.config.background_color)
        return make_blank_canvas(DEFAULT_WINDOW_WIDTH, DEFAULT_WINDOW_HEIGHT, self.config.background_color)

    def _consume_pending_transition(self) -> Optional[Transition]:
        """Apply any deferred layout reset for a newly selected transition."""
        if not self.transition_change_armed:
            return None
        next_transition = self.active_transition
        self.transition_change_armed = False
        if next_transition == Transition.QUAD:
            self._reset_photo_layouts(Transition.QUAD)
        elif next_transition == Transition.COLLAGE:
            self._reset_photo_layouts(Transition.COLLAGE)
        else:
            self._reset_photo_layouts(None, preserve_current_image=True)
        self._update_window_titles(f"Transition {next_transition.value}")
        return next_transition

    def _display_photo_state_with_transition_change(
        self,
        final_state: DisplayState,
        map_image=None,
        info_text: Optional[str] = None,
    ) -> None:
        """Apply any armed transition and then display the next photo state directly."""
        self._consume_pending_transition()
        self._display_state(final_state)

    def _show_startup_test_image(self) -> None:
        """Display a generated test image before playlist playback."""
        debug_print(self.config, "Displaying generated startup test image")
        startup_image = create_debug_test_image()
        if self.map_presenter is not None and not self.config.join_windows:
            targets = [WindowTarget("map", startup_image, Transition.SWITCH)]
        else:
            targets = [WindowTarget("photo", startup_image, Transition.SWITCH)]
            if self.map_presenter is not None:
                targets.append(WindowTarget("map", startup_image, Transition.SWITCH))
        self._display_state(
            DisplayState(
                targets=targets,
                next_callback=self._advance,
                auto_delay=2.0,
                description="Startup test",
                playlist_index=self.playlist_index,
            )
        )

    def _start_standard_route_tracking_stage(
        self,
        stage_index: int,
        resume_media: Optional[tuple[int, PhotoListEntry]] = None,
        start_fraction: float = 0.0,
        track_start=None,
    ) -> None:
        """Start the shared timed scheduler with Standard media presentation."""
        if not 0 <= stage_index < len(self.stages):
            self._advance()
            return
        stage = self.stages[stage_index]
        if not self._standard_route_tracking_requested(stage.directive.relation):
            self._advance()
            return
        self.resume_progress_pending = None
        self.resume_media_index_pending = None
        self._start_time_lapse_stage(
            stage.map_index,
            stage.directive.filename,
            start_fraction=start_fraction,
            resume_media=resume_media,
            relation=stage.directive.relation,
            standard_tracking=True,
            track_start=track_start,
        )

    def _start_standard_route_tracking_at_current_media(self) -> None:
        """Enable tracking at the currently displayed Standard medium."""
        stage_index = self.current_stage_index
        if stage_index is None or not 0 <= stage_index < len(self.stages):
            return
        row_index = self.current_display_index
        stage = self.stages[stage_index]
        if row_index not in stage.media_indexes:
            return
        self._start_standard_route_tracking_stage(
            stage_index,
            (row_index, parse_photo_entry(self.playlist_lines[row_index])),
        )

    def _leave_standard_route_tracking(self, *, continue_stage: bool) -> None:
        """Return to retained Standard presenters without changing transitions."""
        if not self.standard_route_tracking_active:
            return
        current_media = self.time_lapse_current_media
        self.standard_route_tracking_active = False
        if self.time_lapse_handle is not None:
            self.time_lapse_handle.cancel()
            self.time_lapse_handle = None
        self._clear_time_lapse_views()
        if current_media is not None:
            row_index, entry = current_media
            self.time_lapse_current_media = None
            self.time_lapse_current_media_is_video = False
            self.time_lapse_stage = None
            self.playlist_index = row_index + 1
            self.pending_display_index = row_index
            self.current_display_index = row_index
            if continue_stage:
                if self.current_stage_index is not None:
                    self._prepare_standard_stage_assets(
                        self.current_stage_index
                    )
                self._handle_photo(entry)
            return
        self.time_lapse_stage = None
        if continue_stage:
            self._advance()

    def _collect_time_lapse_stage(
        self,
        map_index: int,
        filename: str,
        relation: Optional[str] = None,
    ) -> TimeLapseStage:
        stage_date_text = self.current_date
        date_text = stage_date_text
        media_indexes, media_entries, media_date_texts, member_contexts = [], [], [], []
        member_context = None
        next_index = len(self.playlist_lines)
        for index in range(map_index + 1, len(self.playlist_lines)):
            line = self.playlist_lines[index]
            content = line.strip()
            if parse_map_directive(line) is not None:
                next_index = index
                break
            if content.lower().startswith(("#datum:", "#date:")):
                date_text = content.partition(":")[2].strip()
            elif parse_track_context(content):
                member_context = parse_track_context(content)
            elif not content.startswith("#"):
                media_indexes.append(index)
                media_entries.append(parse_photo_entry(line))
                media_date_texts.append(date_text)
                member_contexts.append(member_context)
        return TimeLapseStage(
            map_index,
            next_index,
            filename,
            stage_date_text,
            media_indexes,
            media_entries,
            media_date_texts,
            relation,
            date_text,
            tuple(member_contexts),
        )

    def _time_lapse_distance_before_stage(self, map_index: int) -> float:
        """Sum the route lengths of preceding control-file stages."""
        modern = getattr(self, "uses_member_contexts", None)
        if modern is None:
            modern = any(parse_track_context(line) for line in self.playlist_lines)
        if modern:
            cached = getattr(self, "stage_start_distance_cache", {})
            if map_index in cached:
                return cached[map_index] - float((self.current_track_metadata or {}).get("block_stage_prior_distance_km", 0))
            summary = self._load_compact_track_summary() or {}
            identities = {context[0] for line in self.playlist_lines[:map_index]
                          if (context := parse_track_context(line)) is not None and context[1] == "route"}
            distance = sum(self._summary_track_length(row) for row in summary.get("tracks", [])
                           if track_identity(row) in identities and track_contributes(row))
            cached[map_index] = distance
            return distance - float((self.current_track_metadata or {}).get("block_stage_prior_distance_km", 0))
        if map_index in self.stage_start_distance_cache:
            return self.stage_start_distance_cache[map_index]
        summary_by_map = self._summary_tracks_by_map_filename()
        total_km = 0.0
        for stage in self.stages:
            self.stage_start_distance_cache.setdefault(stage.map_index, total_km)
            if stage.map_index >= map_index:
                break
            directive = stage.directive
            if directive.is_special:
                continue
            canonical_name = canonical_track_map_name(Path(directive.filename).name)
            summary_row = summary_by_map.get(canonical_name)
            if summary_row and not track_contributes(summary_row):
                continue
            length = self._summary_track_length(summary_row)
            if length <= 0.0:
                if canonical_name not in self.stage_length_cache:
                    canonical_path = resolve_path(
                        self._track_asset_dir(),
                        directive.filename,
                    )
                    map_path = (
                        resolve_track_map_variant(
                            canonical_path,
                            prefer_time_lapse=True,
                        )
                        or canonical_path
                    )
                    metadata_path = map_path.with_suffix(".json")
                    try:
                        metadata = (
                            read_plot_metadata(metadata_path)
                            if metadata_path.is_file()
                            else None
                        )
                    except Exception:
                        metadata = None
                    self.stage_length_cache[canonical_name] = (
                        track_length_from_metadata(metadata)
                        if not isinstance(metadata, dict) or track_contributes(metadata) else 0.0
                    )
                length = self.stage_length_cache[canonical_name]
            total_km += length
        self.stage_start_distance_cache[map_index] = total_km
        return total_km

    def _time_lapse_total_distance(self) -> float:
        """Return the known complete route length without opening per-stage sidecars."""
        if getattr(self, "tour_total_distance_cache", None) is not None:
            return self.tour_total_distance_cache
        modern = getattr(self, "uses_member_contexts", None)
        if modern is None:
            modern = any(parse_track_context(line) for line in self.playlist_lines)
        if modern:
            summary = self._load_compact_track_summary() or {}
            identities = {context[0] for line in self.playlist_lines
                          if (context := parse_track_context(line)) is not None and context[1] == "route"}
            self.tour_total_distance_cache = sum(self._summary_track_length(row) for row in summary.get("tracks", [])
                                               if track_identity(row) in identities and track_contributes(row))
            return self.tour_total_distance_cache
        summary_by_map = self._summary_tracks_by_map_filename()
        total_km = 0.0
        for stage in self.stages:
            if stage.directive.is_special:
                continue
            canonical_name = canonical_track_map_name(
                Path(stage.directive.filename).name
            )
            row = summary_by_map.get(canonical_name)
            if row and track_contributes(row):
                total_km += self._summary_track_length(row)
        self.tour_total_distance_cache = total_km
        return total_km

    def _time_lapse_media_datetime(
        self,
        entry: PhotoListEntry,
        points: list[dict],
        date_text: Optional[str],
        *,
        local_fallback=False,
    ) -> Optional[datetime]:
        """Resolve one media timestamp while retaining values beyond the track end."""
        reference_time = points[0].get("time") if points and not local_fallback else None
        path = resolve_path(self.config.photodir, entry.source_name)
        return capture_datetime(path, date_text, entry.time_text, reference_time, read_sidecar=try_read_photo_metadata)

    def _time_lapse_media_fraction(
        self,
        entry: PhotoListEntry,
        points: list[dict],
        date_text: Optional[str],
        photo_time: Optional[datetime] = None,
        steering: Optional[dict] = None,
    ) -> Optional[float]:
        return self._time_lapse_media_position(entry, points, date_text, photo_time, steering)[0]

    def _time_lapse_media_position(self, entry, points, date_text, photo_time, steering, *, resolved=False):
        bounds = absolute_timeline_bounds(points)
        if bounds is None:
            return None, None
        if photo_time is None and not resolved:
            photo_time = self._time_lapse_media_datetime(entry, points, date_text)
        return walker_time_position(apply_walker_steering_datetime(photo_time, steering, bounds[0]), bounds)

    def _time_lapse_weather_at(self, display_time: Optional[datetime]) -> Optional[dict]:
        """Return the latest reached media weather while it is at most one hour old."""
        return retained_weather_at_time(
            self.latest_time_lapse_weather,
            display_time,
            3600.0,
        )

    def _preceding_stage_weather(self, row_index: int, display_time: Optional[datetime]) -> Optional[dict]:
        """Find the nearest preceding weather in the active stage for backward jumps."""
        if self.time_lapse_stage is None:
            return None
        rows = list(zip(self.time_lapse_stage.media_indexes, self.time_lapse_stage.media_entries))
        for candidate_row, entry in reversed(rows):
            if candidate_row > row_index:
                continue
            path = resolve_path(self.config.photodir, entry.source_name)
            metadata = try_read_photo_metadata(media_sidecar_path(path), path) or {}
            weather = weather_snapshot_from_metadata(metadata)
            if weather is None:
                continue
            if display_time is None or retained_weather_at_time(weather, display_time) is not None:
                return weather
        return None

    def _current_attached_media_context(self):
        stage = getattr(self, "time_lapse_stage", None)
        medium = getattr(self, "time_lapse_current_media", None)
        if stage is None or medium is None:
            return None
        holds = getattr(self, "time_lapse_media_holds", None)
        if holds is not None:
            return holds.get(medium[0])
        contexts = getattr(stage, "member_contexts", ())
        if not contexts:
            return None
        try:
            position = stage.media_indexes.index(medium[0])
        except ValueError:
            return None
        context = contexts[position] if position < len(contexts) else None
        return context if context and context[1] != "route" else None

    def _set_time_lapse_views(self):
        special_stage = self.time_lapse_stage is not None and self.time_lapse_stage.relation is not None
        media_map_stage = (
            special_stage
            and isinstance(self.current_track_metadata, dict)
            and (
                self.current_track_metadata.get("map_kind") == "media"
                or scene_from_metadata(
                    self.current_track_metadata,
                    show_header=False,
                ).stage_kind == "media_stage"
            )
        )
        marker_state = None if special_stage else interpolate_timeline_state(
            self.time_lapse_points,
            self.time_lapse_progress,
        )
        attached = self._current_attached_media_context()
        if marker_state is not None and marker_state.get("member_id") is not None and attached is None:
            self.current_track_metadata = active_stage_member(self.current_track_metadata, marker_state["member_id"])
        if attached:
            identity, relation = attached
            self.current_track_metadata = active_stage_member(self.current_track_metadata, identity)
            spans = self.current_track_metadata.get("block_member_spans", {})
            span = spans.get(identity)
            if span and relation != "stationary":
                if relation in {"after", "adjacent_after"}:
                    pair = self.current_track_metadata.get("block_member_endpoints", {}).get(identity)
                    marker_state = interpolate_timeline_state([pair[1]], 0) if pair else None
                else:
                    preceding = self.current_track_metadata.get("block_preceding_endpoints", {}).get(identity)
                    marker_state = interpolate_timeline_state([preceding], 0) if preceding else None
        arrow = None if marker_state is None else (marker_state["lat"], marker_state["lon"])
        stage_distance_km = 0.0 if marker_state is None else float(marker_state.get("stage_distance_km") or 0.0)
        if (marker_state is not None and stage_distance_km <= 0.0 and self.time_lapse_progress > 0.0
                and not (self.current_track_metadata or {}).get("stage_plan_version")):
            stage_distance_km = track_length_from_metadata(self.current_track_metadata) * self.time_lapse_progress
        elevation_m = None if marker_state is None else safe_float(marker_state.get("elevation_m"))
        running_speed_kmh = None if marker_state is None else safe_float(marker_state.get("running_speed_kmh"))
        speed_metadata = self.current_track_metadata.get("running_speed", {}) if isinstance(self.current_track_metadata, dict) else {}
        speedometer_maximum = nice_speedometer_maximum(
            safe_float(speed_metadata.get("maximum_running_speed_kmh"))
            or ((self.current_track_metadata or {}).get("block_maximum_running_speed_kmh") if "block_maximum_running_speed_kmh" in (self.current_track_metadata or {}) else max(
                (safe_float(point.get("running_speed_kmh")) or 0.0 for point in self.time_lapse_points),
                default=0.0,
            ))
        )
        route_metadata = self.current_track_metadata or {}
        counted_distance = safe_float((marker_state or {}).get("journey_distance_km"))
        if counted_distance is None:
            counted_distance = stage_distance_km if track_contributes(route_metadata) else 0.0
        metrics_lines = format_time_lapse_metrics(
            self.time_lapse_stage_start_distance_km + counted_distance,
            stage_distance_km,
            elevation_m,
        ) if not special_stage else ()
        marker_time = None if marker_state is None else marker_state.get("time")
        if marker_state is not None and not marker_state.get("has_absolute_time", True):
            marker_time = None
        media_time = None
        if self.time_lapse_current_media is not None:
            media_time = self.time_lapse_media_datetimes.get(self.time_lapse_current_media[0])
        display_time = time_lapse_clock_datetime(marker_time, self.time_lapse_progress, media_time)
        display_weather = self._time_lapse_weather_at(display_time)
        uses_late_media_time = isinstance(display_time, datetime) and display_time != marker_time
        if isinstance(display_time, datetime) and (
            uses_late_media_time
            or (bool(marker_state and marker_state.get("has_absolute_time"))
                if (self.current_track_metadata or {}).get("stage_plan_version")
                else any(point.get("has_absolute_time") for point in self.time_lapse_points))
        ):
            local_marker_time = display_time.astimezone() if display_time.tzinfo is not None else display_time
            self.time_lapse_clock_time = (local_marker_time.hour, local_marker_time.minute)
            self.time_lapse_clock_date_text = local_marker_time.strftime("%d.%m.%Y")
        else:
            self.time_lapse_clock_time = None
            self.time_lapse_clock_date_text = None
        shared_header_lines = selected_stage_header_lines(
            self.current_track_metadata,
            self.config,
            place_text=self.time_lapse_place_text,
            relation_title=(
                self.time_lapse_stage.relation if special_stage else None
            ),
        )
        header_state = self._build_header_state(
            tuple(shared_header_lines),
            tuple(metrics_lines),
            self.current_track_metadata,
            place=self.time_lapse_place_text,
            clock_time=self.time_lapse_clock_time,
            clock_date_text=self.time_lapse_clock_date_text,
            running_speed_kmh=running_speed_kmh,
            speedometer_maximum_kmh=speedometer_maximum,
            weather=display_weather,
            place_variants=getattr(self, "time_lapse_place_variants", ()),
        )
        if self.standard_route_tracking_active:
            self._set_standard_route_tracking_view(
                marker_state,
                arrow,
                metrics_lines,
                running_speed_kmh,
                speedometer_maximum,
                display_weather,
                header_state,
            )
            return
        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is not None:
                presenter.set_content_visible(False)
        stage_view, overview_view = self.time_photo_view, self.time_map_view
        if self.screen_swap and self.map_presenter is not None:
            stage_view, overview_view = overview_view, stage_view
        if stage_view is not None:
            stage_view.elevation_profile_view.clear()
            stage_view.setHidden_(False)
            stage_view.marker_color = type_route_color((self.current_track_metadata or {}).get("track_type"), self.config.track_type_colors)
            stage_view.marker_radius = self.config.dot_size
            stage_view.arrow_factor = self.config.arrow_length
            stage_view.marker_style = time_lapse_marker_style(
                self.config.time_lapse_marker,
                overview=False,
                source=self.config.time_lapse_marker_source,
                track_type=(self.current_track_metadata or {}).get("track_type"),
            )
            stage_view.route_visible = self.config.gpx_overlay_mode == "line"
            stage_view.route_color = stage_view.marker_color
            stage_view.route_width = self.config.route_width
            stage_view.media_min_fraction = self.config.time_lapse_media_min_fraction
            stage_view.adaptive_media_overlap = self.config.time_lapse_adaptive_media_overlap
            stage_view.media_layout_override = getattr(
                self, "time_lapse_media_layout_override", None
            )
            stage_view.media_draw_frame = self.time_lapse_media_draw_frame
            stage_view.caption_directive = self.time_lapse_caption
            stage_view.caption_font_state = self.time_lapse_caption_font
            stage_view.media_marker_latlon = self.time_lapse_media_marker_latlon
            stage_view.media_marker_fixed_arrow = media_map_stage
            stage_view.place_text = None
            stage_view.metrics_total_distance_km = max(
                self._time_lapse_total_distance(),
                self.time_lapse_stage_start_distance_km + counted_distance,
            )
            stage_view.relation_title = None
            stage_view.header_row_count = 3
            stage_view.configureWithImage_metadata_routePoints_arrowLatLon_mediaImage_highlightRoute_(self.current_track_image, self.current_track_metadata, self.time_lapse_points, arrow, self.time_lapse_media_image, False)
            stage_view.apply_header_state(
                header_state,
                enabled=True,
                mode=self._header_mode_for_role("photo"),
            )
            if self.time_lapse_video_view is not None and self.time_lapse_media_image is not None:
                old_superview = self.time_lapse_video_view.superview()
                if old_superview is not stage_view:
                    if old_superview is not None and hasattr(old_superview, "media_video_view"):
                        old_superview.media_video_view = None
                    self.time_lapse_video_view.removeFromSuperview()
                    stage_view.addSubview_(self.time_lapse_video_view)
                    stage_view.media_video_view = self.time_lapse_video_view
                    stage_view._raise_clock_overlay()
                _outer_rect, content_rect = stage_view.mediaRectsForImage_(self.time_lapse_media_image)
                self.time_lapse_video_view.setFrame_(content_rect)
            stage_view.updateCaptionOverlay()
        if overview_view is not None:
            overview_view.setHidden_(False)
            overview_view.marker_color = stage_view.marker_color if stage_view is not None else self.config.dot_color
            overview_view.marker_radius = self.config.dot_size
            overview_view.arrow_factor = self.config.arrow_length
            # The overview remains a conventional navigation map even when
            # the stage map uses the animated pilgrim.
            overview_view.marker_style = time_lapse_marker_style(
                self.config.time_lapse_marker,
                overview=True,
                source=self.config.time_lapse_marker_source,
                track_type=(self.current_track_metadata or {}).get("track_type"),
            )
            # The shared renderer already draws the complete highlighted stage;
            # this retained view adds only the moving/current marker.
            overview_view.route_visible = False
            overview_view.route_color = self.config.route_color
            overview_view.route_width = self.config.route_width
            overview_view.media_marker_latlon = (
                self.time_lapse_media_marker_latlon
                or self.time_lapse_stage_start_marker_latlon
            )
            overview_view.media_marker_fixed_arrow = media_map_stage
            overview_view.place_text = None
            overview_view.relation_title = None
            overview_view.header_row_count = 3
            overview_map_image = self.current_stage_overview_image or self.current_overview_image
            overview_view.configureWithImage_metadata_routePoints_arrowLatLon_mediaImage_highlightRoute_(
                overview_map_image,
                self.current_overview_metadata,
                marker_reference_points(self.current_track_metadata, self.time_lapse_points),
                arrow,
                None,
                False,
            )
            overview_view.apply_header_state(
                header_state,
                enabled=True,
                mode=self._header_mode_for_role("map"),
            )
            profile = (
                self._current_elevation_profile()
                if self._uses_persistent_dual_profile() and not special_stage
                else None
            )
            overview_view.elevation_profile_view.configure(
                overview_map_image,
                self.current_overview_metadata,
                profile,
                self.current_track_metadata,
                self._profile_marker_from_track_state(marker_state),
                self._profile_marker_from_track_state(
                    self.time_lapse_media_profile_state
                ),
                header_background_style=overview_view.header_background_style,
                header_visible=self._header_mode_for_role("map") != "off",
                route_color=type_route_color((self.current_track_metadata or {}).get("track_type"), self.config.track_type_colors),
            )
            overview_view._raise_clock_overlay()
        self._debug_assert_header_state_applied(
            header_state,
            stage_view,
            overview_view,
        )
        self._raise_global_overlay_layers()
        self._publish_live_state()

    def _set_standard_route_tracking_view(
        self,
        marker_state: Optional[dict],
        arrow: Optional[tuple[float, float]],
        metrics_lines: tuple[str, ...],
        running_speed_kmh: Optional[float],
        speedometer_maximum: float,
        display_weather: Optional[dict],
        header_state: SlideshowHeaderState,
    ) -> None:
        """Update only the retained Time-Lapse map in dual-screen Standard mode."""
        map_view = self.time_photo_view if self.screen_swap else self.time_map_view
        photo_view = self.time_map_view if self.screen_swap else self.time_photo_view
        if photo_view is not None:
            photo_view.setHidden_(True)
        photo_presenter = self._presenter_for_role("photo")
        map_presenter = self._presenter_for_role("map")
        if photo_presenter is not None:
            photo_presenter.set_content_visible(True)
        if map_presenter is not None:
            map_presenter.set_content_visible(False)
        if map_view is None:
            return
        self._raise_time_lapse_view(map_view)
        map_view.marker_color = type_route_color((self.current_track_metadata or {}).get("track_type"), self.config.track_type_colors)
        map_view.marker_radius = self.config.dot_size
        map_view.arrow_factor = self.config.arrow_length
        map_view.marker_style = time_lapse_marker_style(
            self.config.time_lapse_marker,
            overview=False,
            source=self.config.time_lapse_marker_source,
            track_type=(self.current_track_metadata or {}).get("track_type"),
        )
        map_view.route_visible = self.config.gpx_overlay_mode == "line"
        map_view.route_color = map_view.marker_color
        map_view.route_width = self.config.route_width
        map_view.media_marker_latlon = self.time_lapse_media_marker_latlon
        map_view.media_marker_fixed_arrow = False
        map_view.media_draw_frame = False
        map_view.place_text = None
        counted_distance = safe_float((marker_state or {}).get("journey_distance_km"))
        if counted_distance is None:
            counted_distance = (safe_float((marker_state or {}).get("stage_distance_km")) or 0.0
                                if track_contributes(self.current_track_metadata or {}) else 0.0)
        map_view.metrics_total_distance_km = max(self._time_lapse_total_distance(),
                                               self.time_lapse_stage_start_distance_km + counted_distance)
        map_view.relation_title = None
        map_view.header_row_count = 3
        map_view.configureWithImage_metadata_routePoints_arrowLatLon_mediaImage_highlightRoute_(
            self.current_track_image,
            self.current_track_metadata,
            self.time_lapse_points,
            arrow,
            None,
            False,
        )
        map_view.apply_header_state(
            header_state,
            enabled=True,
            mode=self._header_mode_for_role("map"),
        )
        profile = self._current_elevation_profile() if self.elevation_profiles_enabled else None
        map_view.elevation_profile_view.configure(
            self.current_track_image,
            self.current_track_metadata,
            profile,
            self.current_track_metadata,
            self._profile_marker_from_track_state(marker_state),
            self._profile_marker_from_track_state(
                self.time_lapse_media_profile_state
            ),
            header_background_style=map_view.header_background_style,
            header_visible=self._header_mode_for_role("map") != "off",
            route_color=map_view.route_color,
        )
        map_view._raise_clock_overlay()
        if photo_presenter is not None:
            photo_presenter.apply_header_state(
                header_state,
                enabled=True,
                mode=self._header_mode_for_role("photo"),
            )
        self._debug_assert_header_state_applied(
            header_state,
            map_view,
            photo_presenter,
        )
        self._raise_global_overlay_layers()
        self._publish_live_state()

    def _clear_time_lapse_views(self):
        self._stop_time_lapse_video()
        for view in (self.time_photo_view, self.time_map_view):
            if view is not None:
                view.apply_header_state(None, enabled=False)
                view.setHidden_(True)
        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is not None:
                presenter.set_content_visible(True)

    def _suspend_standard_playback_for_time_lapse(
        self,
        *,
        hide_content: bool = True,
    ):
        """Stop standard playback and optionally perform the visible view handoff."""
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is not None:
                presenter.cancel_pending()
        if not hide_content:
            return
        # Presenters add their image layers after the retained Time-Lapse views
        # are created.  Raise both canvases at every activation so the first
        # stage has the same header and overlay ordering as subsequent stages.
        self._raise_time_lapse_views()
        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is not None:
                presenter.set_content_visible(False)

    def _cancel_time_lapse_stage(self):
        """Cancel all callbacks and transient state owned by the active stage."""
        self.first_overview_waiting_for_fullscreen_role = None
        if getattr(self, "time_lapse_handle", None) is not None:
            self.time_lapse_handle.cancel()
            self.time_lapse_handle = None
        self.time_lapse_overview_preview_active = False
        self.time_lapse_overview_inset_active = False
        self.time_lapse_stage_map_preview_active = False
        self._stop_time_lapse_video()
        self.time_lapse_current_media = None
        self.time_lapse_current_media_is_video = False
        self.standard_route_tracking_active = False
        self.time_lapse_media_profile_state = None
        self.time_lapse_media_image = None
        self.time_lapse_media_draw_frame = True
        self.time_lapse_media_marker_latlon = None
        self.time_lapse_stage_start_marker_latlon = None
        self.time_lapse_clock_time = None
        self.time_lapse_clock_date_text = None
        self.time_lapse_place_text = None
        self._set_time_lapse_info_text(None)
        self.time_lapse_stage_start_distance_km = 0.0
        self.current_stage_overview_image = None
        self.time_lapse_media_deadline = None
        self.time_lapse_media_remaining = None
        self.time_lapse_stage = None
        self.time_lapse_points = []
        self.time_lapse_media_queue = []
        self.time_lapse_media_datetimes = {}
        self.time_lapse_media_cursor = 0
        self._clear_time_lapse_views()

    def _apply_selected_track_start(self, map_index, *, standard=False):
        request = getattr(self, "resume_track_start_pending", None)
        if request is None:
            return None
        stage_index = stage_index_for_playlist_row(self.stages, map_index)
        stage = self.stages[stage_index]
        anchor = track_start_in_stage(self.current_track_metadata, self.playlist_lines,
                                      map_index, stage.next_index, request)
        contexts = (self.current_track_metadata or {}).get("block_contexts", ())
        plain = bool(contexts and anchor["member_id"] not in explicit_media_members(context for _, context in contexts))
        if standard and (anchor["timestamp"] is not None or plain):
            date_text = self.current_date
            member = (self.current_track_metadata or {}).get("stage_member_data", {}).get(anchor["member_id"], self.current_track_metadata)
            points = timed_points_from_metadata(member)
            bounds = absolute_timeline_bounds(points)
            target = anchor["timestamp"] or (bounds[0] if bounds else None)
            first_row = anchor["row_index"]
            anchor["row_index"] = stage.next_index if target else first_row
            for index in range(first_row, stage.next_index if target else first_row):
                line = self.playlist_lines[index]
                context = parse_track_context(line)
                if context and context[0] != anchor["member_id"]:
                    anchor["row_index"] = index
                    break
                if line.lower().startswith(("#datum:", "#date:")):
                    date_text = line.partition(":")[2].strip()
                elif line and not line.startswith("#"):
                    when = self._time_lapse_media_datetime(parse_photo_entry(line), points, date_text, **(
                        {"local_fallback": True} if plain else {}))
                    if (when is None and anchor["timestamp"] is None
                            or when is not None and when.astimezone(UTC) >= target.astimezone(UTC)):
                        anchor["row_index"] = index
                        break
        self.resume_track_start_pending = None
        self.current_track_metadata = active_stage_member(self.current_track_metadata, anchor["member_id"])
        self._reconstruct_control_state_before(anchor["row_index"])
        GPSTrackShowApp._sync_audio_row(self, anchor["row_index"] - 1)
        for line in self.playlist_lines[map_index:anchor["row_index"]]:
            if line.lower().startswith(("#datum:", "#date:")):
                self.current_date = line.partition(":")[2].strip()
        return anchor

    def _start_time_lapse_stage(
        self,
        map_index: int,
        filename: str,
        start_fraction: float = 0.0,
        resume_media: Optional[tuple[int, PhotoListEntry]] = None,
        relation: Optional[str] = None,
        standard_tracking: bool = False,
        track_start=None,
    ):
        if self.current_overview_image is None:
            raise RuntimeError("encountered #Map before #Overviewmap")
        # Cancel obsolete transitions immediately, but retain the visible Intro
        # or previous slide while maps and the optional profile are prepared.
        self.standard_route_tracking_active = bool(standard_tracking)
        self._suspend_standard_playback_for_time_lapse(hide_content=False)
        previous_stage_index = self.current_stage_index
        self.current_stage_index = stage_index_for_playlist_row(self.stages, map_index)
        if self.current_stage_index != previous_stage_index:
            self.time_lapse_media_layout_override = None
        stage_index = self.current_stage_index
        cache_entry = (
            self._load_stage_entry(stage_index, True)
            if stage_index is not None
            else None
        )
        self.time_lapse_stage = (
            cache_entry.time_lapse_stage
            if cache_entry is not None and cache_entry.time_lapse_stage is not None
            else self._collect_time_lapse_stage(map_index, filename, relation)
        )
        if cache_entry is not None and cache_entry.time_lapse_stage is None:
            cache_entry.time_lapse_stage = self.time_lapse_stage
        self.current_stage_media_position = None
        self.time_lapse_audio_row_cursor = map_index
        self.time_lapse_control_row_cursor = map_index
        self._stop_time_lapse_video()
        self.time_lapse_current_media = None
        self.time_lapse_media_profile_state = None
        self.time_lapse_media_image = None
        self.time_lapse_media_draw_frame = True
        self.time_lapse_media_marker_latlon = None
        self.time_lapse_clock_time = None
        self.time_lapse_clock_date_text = None
        self.time_lapse_place_text = None
        self._set_time_lapse_info_text(None)
        self.time_lapse_media_deadline = None
        self.time_lapse_media_remaining = None
        self.time_lapse_current_media_is_video = False
        self.current_date = self.time_lapse_stage.date_text
        if cache_entry is None:
            canonical_track_path = resolve_path(self._track_asset_dir(), filename)
            track_path = resolve_track_map_variant(canonical_track_path, prefer_time_lapse=True) or canonical_track_path
            warn_message(f"could not load preferred time-lapse track map {track_path}")
            return
        self.current_track_path = cache_entry.map_path
        self.current_elevation_profile_image = cache_entry.elevation_profile
        self.current_track_metadata = cache_entry.metadata
        track_start = track_start or self._apply_selected_track_start(map_index)
        self.time_lapse_entry_row = track_start["row_index"] if track_start is not None else map_index
        if track_start is not None:
            start_fraction = track_start["fraction"]
            self.current_track_metadata = active_stage_member(self.current_track_metadata, track_start["member_id"])
            self.time_lapse_audio_row_cursor = track_start["row_index"] - 1
            self.time_lapse_control_row_cursor = track_start["row_index"] - 1
            resume_media = None
        if cache_entry.rendered_image is None:
            cache_entry.rendered_image = draw_dynamic_map_overlay(
                cache_entry.image,
                cache_entry.metadata,
                self.config,
                show_header=False,
                reserve_place_row=True,
                omit_track_date=(
                    self.config.clock
                    and track_metadata_supports_clock(cache_entry.metadata)
                ),
                relation_title=relation,
                omit_media_date=(
                    self.config.clock
                    and track_metadata_supports_clock(cache_entry.metadata)
                ),
            )
        self.current_track_image = cache_entry.rendered_image
        if cache_entry.rendered_overview is None:
            cache_entry.rendered_overview = (
                draw_overview_overlay(
                    self.current_overview_image,
                    self.current_overview_metadata,
                    self.current_track_metadata,
                    self.current_date,
                    self.config,
                    header_background=False,
                    show_caption=False,
                )
                if self.current_overview_metadata is not None
                and self.current_track_metadata is not None
                else self.current_overview_image
            )
        self.current_stage_overview_image = cache_entry.rendered_overview
        self.time_lapse_points = (
            cache_entry.time_lapse_points
            if cache_entry.time_lapse_points is not None
            else timed_points_from_metadata(self.current_track_metadata)
        )
        cache_entry.time_lapse_points = self.time_lapse_points
        self.time_lapse_stage_start_marker_latlon = first_media_coordinate(
            self.current_track_metadata
        )
        if self.time_lapse_points and (self.current_track_metadata or {}).get("stage_plan_version"):
            first = self.time_lapse_points[0]
            self.time_lapse_stage_start_marker_latlon = (first["lat"], first["lon"])
        self.time_lapse_stage_start_distance_km = self._time_lapse_distance_before_stage(map_index)
        if relation is None and (
            len(self.time_lapse_points) < 2
            or not any(
                point.get("has_absolute_time") for point in self.time_lapse_points
            )
        ):
            warn_message(
                "Track map has no stored timing; using distance-based motion and "
                "showing media in control-file order without advancing the walker."
            )
        self.time_lapse_progress = max(0.0, min(1.0, start_fraction))
        if cache_entry.media_queue is not None and cache_entry.media_datetimes is not None:
            self.time_lapse_media_datetimes = dict(cache_entry.media_datetimes)
            self.time_lapse_media_holds = cache_entry.media_holds
            queue = list(cache_entry.media_queue)
        else:
            media_events = []
            holds = {}
            reached = 0.
            explicit = explicit_media_members(context for _, context in
                                              (self.current_track_metadata or {}).get("block_contexts", ()))
            self.time_lapse_media_datetimes = {}
            for media_position, (row_index, entry, date_text) in enumerate(zip(
                self.time_lapse_stage.media_indexes,
                self.time_lapse_stage.media_entries,
                self.time_lapse_stage.media_date_texts,
            )):
                context = (self.time_lapse_stage.member_contexts[media_position]
                           if media_position < len(self.time_lapse_stage.member_contexts) else None)
                span = (self.current_track_metadata or {}).get("block_member_spans", {}).get(context[0]) if context else None
                media_points = span[2] if span else self.time_lapse_points
                infer = bool(span and context[0] not in explicit)
                media_datetime = (self._time_lapse_media_datetime(entry, media_points, date_text, local_fallback=True)
                                  if infer else self._time_lapse_media_datetime(entry, media_points, date_text))
                if media_datetime is not None:
                    self.time_lapse_media_datetimes[row_index] = media_datetime
                fraction, inferred_relation = self._time_lapse_media_position(
                    entry,
                    media_points,
                    date_text,
                    photo_time=media_datetime,
                    steering=self.walker_steering_by_row.get(row_index),
                    resolved=True,
                )
                if span:
                    fraction, hold = member_media_target(context, span, fraction, inferred_relation, infer=infer)
                    if infer and fraction is not None and reached > fraction:
                        hold = (context[0], "stationary")
                    if hold is not None:
                        holds[row_index] = hold
                elif context and context[1] != "route":
                    holds[row_index] = context
                elif context and relation is None and fraction is None:
                    holds[row_index] = (context[0], "stationary")
                if fraction is not None:
                    reached = max(reached, fraction)
                media_events.append((fraction, row_index, entry))
            queue = (
                [(1.0, row_index, entry) for row_index, entry in zip(
                    self.time_lapse_stage.media_indexes,
                    self.time_lapse_stage.media_entries,
                )]
                if relation is not None
                else build_time_lapse_media_queue(media_events)
            )
            cache_entry.media_datetimes = dict(self.time_lapse_media_datetimes)
            cache_entry.media_queue = list(queue)
            cache_entry.media_holds = self.time_lapse_media_holds = holds
        self.time_lapse_media_queue = queue
        self.time_lapse_media_cursor = next((index for index, item in enumerate(queue)
            if item[0] >= self.time_lapse_progress and (track_start is None or (
                item[1] >= track_start["row_index"]
                and ((self.time_lapse_media_holds or {}).get(item[1]) != (track_start["member_id"], "before"))
            ))), len(queue))
        stored_resume_phase = self.resume_phase_pending
        if track_start is not None and (track_start["timestamp"] is not None or start_fraction > 0):
            stored_resume_phase = PlaybackPhase.TIME_LAPSE.value
        if should_restart_time_lapse_stage_intro(
            stored_resume_phase,
            self.time_lapse_progress,
            relation,
        ):
            # A saved first medium at exactly 0% is still the stage boundary.
            # Restart its visible overview/profile sequence and let the queue
            # present that medium normally afterward.
            resume_media = None
        has_absolute_timing = bool(
            len(self.time_lapse_points) >= 2
            and any(
                point.get("has_absolute_time") for point in self.time_lapse_points
            )
        )
        if self.standard_route_tracking_active and not has_absolute_timing:
            self.standard_route_tracking_active = False
            self.time_lapse_stage = None
            self.time_lapse_points = []
            self.time_lapse_media_queue = []
            self.time_lapse_media_datetimes = {}
            self._clear_time_lapse_views()
            self._advance()
            return
        if self._uses_persistent_dual_profile() and relation is None:
            # Profile creation/loading may take noticeable time on first use.
            # Complete it before exposing the retained canvases, avoiding a
            # black interval between the Intro and the first Time-Lapse stage.
            self._current_elevation_profile()
        if not self.standard_route_tracking_active:
            self._suspend_standard_playback_for_time_lapse(hide_content=True)
        if resume_media is not None:
            for index, (fraction, row_index, entry) in enumerate(queue):
                if row_index == resume_media[0]:
                    self.time_lapse_progress = min(1.0, fraction)
                    self.time_lapse_media_cursor = index + 1
                    if not self._start_time_lapse_media(row_index, entry) and self.time_lapse_control_deferred:
                        return
                    break
        if self.standard_route_tracking_active:
            self.resume_phase_pending = None
            self._begin_standard_route_tracking_motion()
            return
        if relation is not None:
            self.time_lapse_progress = 1.0
        resume_phase = normalize_time_lapse_resume_phase(stored_resume_phase)
        self.resume_phase_pending = None
        if resume_phase == PlaybackPhase.TIME_LAPSE.value:
            if relation is not None:
                self._begin_special_time_lapse_stage(skip_map_delay=True)
            elif self.time_lapse_progress <= 0.0 and resume_media is None:
                self._show_time_lapse_overview_or_begin(
                    0.0,
                    None,
                    relation,
                )
            else:
                self._begin_time_lapse_motion()
            return
        if resume_phase == PlaybackPhase.STAGE_OVERVIEW.value:
            legacy_stage_map = (
                stored_resume_phase == PlaybackPhase.STAGE_MAP.value
            )
            self._show_time_lapse_overview_or_begin(
                0.0 if legacy_stage_map else start_fraction,
                None if legacy_stage_map else resume_media,
                relation,
            )
            return
        if resume_phase == PlaybackPhase.ELEVATION_PROFILE.value:
            self._begin_time_lapse_stage_map_preview()
            return
        self._show_time_lapse_overview_or_begin(
            start_fraction,
            resume_media,
            relation,
        )

    def _begin_time_lapse_stage_map_preview(self, _repeats_applied: bool = False) -> None:
        """Show the elevation profile inset after the stage overview."""
        if self.time_lapse_stage is None:
            return
        if not _repeats_applied and self._run_repeated_directives(
            self.time_lapse_stage.map_index,
            "all",
            lambda: self._begin_time_lapse_stage_map_preview(True),
        ):
            return
        profile = self._current_elevation_profile()
        if profile is None:
            self._continue_after_time_lapse_stage_map()
            return
        self.time_lapse_stage_map_preview_active = True
        self.time_lapse_overview_preview_active = False
        self.time_lapse_overview_inset_active = False
        self.time_lapse_media_image = profile
        self.time_lapse_media_draw_frame = False
        self.current_phase = PlaybackPhase.ELEVATION_PROFILE
        self._set_time_lapse_views()
        self._update_window_titles("Elevation profile")
        if not self.manual_mode and not self.paused:
            self._schedule_callback(
                self.config.duration,
                self._continue_after_time_lapse_stage_map,
            )

    def _continue_after_time_lapse_stage_map(self) -> None:
        if self.time_lapse_stage is None or not self.time_lapse_active:
            return
        self.time_lapse_stage_map_preview_active = False
        self.time_lapse_media_image = None
        self.time_lapse_media_draw_frame = True
        if self.time_lapse_stage.relation is not None:
            self._begin_special_time_lapse_stage(
                skip_map_delay=self.time_lapse_current_media is not None
            )
            return
        self._begin_time_lapse_motion()

    def _show_time_lapse_overview_or_begin(
        self,
        start_fraction: float,
        resume_media: Optional[tuple[int, PhotoListEntry]],
        relation: Optional[str],
        _repeats_applied: bool = False,
    ) -> None:
        show_stage_overview = should_show_stage_overview_preview(
            self.map_presenter is not None,
            getattr(self.config, "time_lapse_overview_on_stage_map_dual", True),
            start_fraction,
            resume_media is not None,
            relation,
        )
        if relation is not None and not show_stage_overview:
            self._begin_special_time_lapse_stage(skip_map_delay=resume_media is not None)
            return
        if show_stage_overview:
            if not _repeats_applied and self.time_lapse_stage is not None:
                if self._run_repeated_directives(
                    self.time_lapse_stage.map_index,
                    "all",
                    lambda: self._show_time_lapse_overview_or_begin(
                        start_fraction,
                        resume_media,
                        relation,
                        True,
                    ),
                ):
                    return
            first_overview = not self.time_lapse_overview_has_been_displayed
            self.time_lapse_overview_has_been_displayed = True
            self.time_lapse_overview_preview_active = True
            self.time_lapse_media_draw_frame = True
            self.current_phase = PlaybackPhase.STAGE_OVERVIEW
            if self.config.time_lapse_overview_as_media:
                self.time_lapse_overview_inset_active = True
                if self.current_overview_metadata is not None and self.current_track_metadata is not None:
                    self.time_lapse_media_image = draw_time_lapse_overview_media(
                        self.current_overview_image,
                        self.current_overview_metadata,
                        self.current_track_metadata,
                        self.time_lapse_points,
                        self.current_date,
                        self.config,
                    )
                else:
                    self.time_lapse_media_image = self.current_overview_image
                self.time_lapse_media_marker_latlon = None
                self.time_lapse_place_text = None
                self.time_lapse_last_tick = time.monotonic()
                self._set_time_lapse_views()
                if self.photo_window is not None:
                    self.photo_window.displayIfNeeded()
                self._update_window_titles("Stage overview")
                if not self.manual_mode and not self.paused:
                    waiting_role = self._first_overview_fullscreen_role(
                        first_overview
                    )
                    if waiting_role is not None:
                        self.first_overview_waiting_for_fullscreen_role = (
                            waiting_role
                        )
                        self._schedule_callback(
                            FIRST_STAGE_OVERVIEW_STARTUP_GRACE_SECONDS,
                            lambda role=waiting_role: (
                                self._finish_first_overview_fullscreen_wait(role)
                            ),
                        )
                    else:
                        self._schedule_callback(
                            time_lapse_overview_display_seconds(
                                self.config.duration,
                                first_overview,
                            ),
                            self._continue_after_time_lapse_overview,
                        )
                return
            if self.current_overview_metadata is not None and self.current_track_metadata is not None:
                overview_image = draw_overview_overlay(
                    self.current_overview_image,
                    self.current_overview_metadata,
                    self.current_track_metadata,
                    self.current_date,
                    self.config,
                    header_background=False,
                    show_caption=False,
                )
            else:
                overview_image = self.current_overview_image
            self._clear_time_lapse_views()
            self._display_state(
                DisplayState(
                    targets=[WindowTarget("photo", overview_image, Transition.FADE)],
                    next_callback=self._continue_after_time_lapse_overview,
                    auto_delay=self.config.duration,
                    description="Stage overview",
                    playlist_index=self.playlist_index,
                )
            )
            return
        if relation is not None:
            self._begin_special_time_lapse_stage(skip_map_delay=resume_media is not None)
            return
        if (
            start_fraction <= 0.0
            and resume_media is None
            and not self._has_persistent_dual_profile_host()
            and self._current_elevation_profile() is not None
        ):
            self._begin_time_lapse_stage_map_preview()
        else:
            self._begin_time_lapse_motion()

    def _continue_after_time_lapse_overview(self) -> None:
        """Continue into animated or static playback after a stage overview."""
        self.first_overview_waiting_for_fullscreen_role = None
        if self.time_lapse_stage is None or not self.time_lapse_active:
            return
        if self.time_lapse_stage.relation is None:
            self.time_lapse_media_draw_frame = True
            if (
                not self._has_persistent_dual_profile_host()
                and self._current_elevation_profile() is not None
            ):
                self._begin_time_lapse_stage_map_preview()
            else:
                self._begin_time_lapse_motion()
            return
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        self.time_lapse_media_image = None
        self.time_lapse_media_marker_latlon = None
        self.time_lapse_overview_preview_active = False
        self.time_lapse_overview_inset_active = False
        self.time_lapse_media_draw_frame = True
        self.current_state = None
        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is not None:
                presenter.cancel_pending()
                presenter.set_content_visible(False)
        self._begin_special_time_lapse_stage()

    def _begin_special_time_lapse_stage(
        self,
        skip_map_delay: bool = False,
        _repeats_applied: bool = False,
    ) -> None:
        """Show an adjacent-day map statically before its sequential media."""
        if self.time_lapse_stage is None or self.time_lapse_stage.relation is None:
            return
        if not _repeats_applied and self._run_repeated_directives(
            self.time_lapse_stage.map_index,
            "all",
            lambda: self._begin_special_time_lapse_stage(skip_map_delay, True),
        ):
            return
        self.time_lapse_overview_preview_active = False
        self.time_lapse_overview_inset_active = False
        self.time_lapse_stage_map_preview_active = False
        self.time_lapse_media_draw_frame = True
        self.current_phase = PlaybackPhase.TIME_LAPSE
        self.current_state = None
        self._set_time_lapse_views()
        self._update_window_titles(self.time_lapse_stage.relation)
        if self.manual_mode or self.paused:
            return
        if self.time_lapse_current_media is not None:
            delay = self.time_lapse_media_remaining or self.config.duration
        else:
            delay = 0.0 if skip_map_delay else self.config.duration
        self._schedule_special_time_lapse_advance(delay)

    def _begin_standard_route_tracking_motion(self, _repeats_applied: bool = False) -> None:
        """Animate the Time-Lapse map while retaining Standard media presentation."""
        if (
            self.time_lapse_stage is None
            or not self.standard_route_tracking_active
            or not self._has_separate_map_display()
        ):
            self._leave_standard_route_tracking(continue_stage=True)
            return
        if not _repeats_applied and self._run_repeated_directives(
            self.time_lapse_stage.map_index,
            "all",
            lambda: self._begin_standard_route_tracking_motion(True),
        ):
            return
        self.time_lapse_overview_preview_active = False
        self.time_lapse_overview_inset_active = False
        self.time_lapse_stage_map_preview_active = False
        self.current_phase = PlaybackPhase.TIME_LAPSE
        self.active_callback = None
        self.time_lapse_last_tick = time.monotonic()
        self._set_time_lapse_views()
        self._update_window_titles("GPS route tracking")
        if not self.paused and not self.manual_mode:
            self._time_lapse_tick()

    def _schedule_special_time_lapse_advance(self, delay: float) -> None:
        if self.time_lapse_handle is not None:
            self.time_lapse_handle.cancel()
        generation = int(getattr(self, "time_lapse_navigation_generation", 0))
        hold_remaining = max(
            0.0,
            float(getattr(self, "time_lapse_navigation_hold_until", 0.0))
            - time.monotonic(),
        )
        self.time_lapse_handle = self.schedule_callback(
            max(0.0, delay, hold_remaining),
            lambda expected=generation: (
                self._advance_special_time_lapse()
                if expected
                == int(getattr(self, "time_lapse_navigation_generation", 0))
                else None
            ),
        )

    def _advance_special_time_lapse(self) -> None:
        """Advance a static adjacent-day stage by one medium."""
        self.time_lapse_handle = None
        if self.time_lapse_stage is None or self.time_lapse_stage.relation is None:
            return
        if self.time_lapse_current_media is not None:
            self._end_time_lapse_media(redraw=False)
        if self.time_lapse_media_cursor >= len(self.time_lapse_media_queue):
            self._finish_time_lapse_stage()
            return
        _fraction, row_index, entry = self.time_lapse_media_queue[self.time_lapse_media_cursor]
        self.time_lapse_media_cursor += 1
        if not self._start_time_lapse_media(row_index, entry):
            if self.time_lapse_control_deferred:
                return
            self._advance_special_time_lapse()
            return
        if not self.manual_mode and not self.paused:
            self._schedule_special_time_lapse_advance(
                self.time_lapse_media_remaining or self.config.duration
            )

    def _begin_time_lapse_motion(self, _repeats_applied: bool = False) -> None:
        """Leave the optional single-window overview and animate the stage."""
        if self.time_lapse_stage is None or not self.time_lapse_active:
            return
        if not _repeats_applied and self._run_repeated_directives(
            getattr(self, "time_lapse_entry_row", self.time_lapse_stage.map_index),
            "all",
            lambda: self._begin_time_lapse_motion(True),
        ):
            return
        if self.time_lapse_overview_inset_active:
            self.time_lapse_media_image = None
            self.time_lapse_media_marker_latlon = None
        self.time_lapse_overview_preview_active = False
        self.time_lapse_overview_inset_active = False
        self.time_lapse_stage_map_preview_active = False
        self.time_lapse_media_draw_frame = True
        self.current_phase = PlaybackPhase.TIME_LAPSE
        self.active_callback = None
        self.current_state = None
        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is not None:
                presenter.cancel_pending()
                presenter.set_content_visible(False)
        self.time_lapse_last_tick = time.monotonic()
        self._set_time_lapse_views()
        self._update_window_titles("Time-Lapse")
        if not self.paused and not self.manual_mode:
            self._time_lapse_tick()

    def _schedule_time_lapse_tick(
        self,
        delay: float,
        generation: Optional[int] = None,
    ) -> None:
        """Schedule one tick that becomes harmless after later navigation."""
        if self.time_lapse_handle is not None:
            self.time_lapse_handle.cancel()
        expected_generation = (
            int(getattr(self, "time_lapse_navigation_generation", 0))
            if generation is None
            else int(generation)
        )
        self.time_lapse_handle = self.schedule_callback(
            max(0.0, float(delay)),
            lambda expected=expected_generation: self._time_lapse_tick(expected),
        )

    def _time_lapse_tick(self, navigation_generation: Optional[int] = None):
        current_generation = int(
            getattr(self, "time_lapse_navigation_generation", 0)
        )
        if (
            navigation_generation is not None
            and int(navigation_generation) != current_generation
        ):
            return
        self.time_lapse_handle = None
        if (
            not self.running
            or not (self.time_lapse_active or self.standard_route_tracking_active)
            or self.paused
            or self.manual_mode
        ):
            return
        now = time.monotonic()
        hold_remaining = (
            float(getattr(self, "time_lapse_navigation_hold_until", 0.0)) - now
        )
        if hold_remaining > 0.0:
            self._schedule_time_lapse_tick(
                hold_remaining,
                generation=current_generation,
            )
            return
        elapsed = max(0.0, now - (self.time_lapse_last_tick or now))
        self.time_lapse_last_tick = now
        if (
            (self.time_lapse_current_media_is_video or self._current_attached_media_context() is not None)
            and time_lapse_media_minimum_pending(
                self.time_lapse_current_media is not None,
                self.time_lapse_media_deadline,
                now,
            )
        ):
            self._set_time_lapse_views()
            self._schedule_time_lapse_tick(0.020, generation=current_generation)
            return
        if self._current_attached_media_context() is not None:
            self._end_time_lapse_media(redraw=False)
        next_fraction = None
        if self.time_lapse_media_cursor < len(self.time_lapse_media_queue):
            next_fraction = self.time_lapse_media_queue[self.time_lapse_media_cursor][0]
        minimum_pending = time_lapse_media_minimum_pending(
            self.time_lapse_current_media is not None,
            self.time_lapse_media_deadline,
            now,
        )
        self.time_lapse_progress, event_due, _blocked = advance_time_lapse_progress(
            self.time_lapse_progress,
            elapsed,
            self.config.time_lapse_duration,
            next_fraction,
            minimum_pending,
        )
        if event_due:
            _fraction, row_index, entry = self.time_lapse_media_queue[self.time_lapse_media_cursor]
            self.time_lapse_media_cursor += 1
            if not self._start_time_lapse_media(row_index, entry) and self.time_lapse_control_deferred:
                return
            minimum_pending = time_lapse_media_minimum_pending(
                self.time_lapse_current_media is not None,
                self.time_lapse_media_deadline,
                time.monotonic(),
            )
        self._set_time_lapse_views()
        if (
            self.time_lapse_progress >= 1.0
            and self.time_lapse_media_cursor >= len(self.time_lapse_media_queue)
            and not minimum_pending
        ):
            if self.time_lapse_current_media is not None:
                self._end_time_lapse_media(redraw=False)
            self._finish_time_lapse_stage()
            return
        self._schedule_time_lapse_tick(0.020, generation=current_generation)

    def _start_time_lapse_media(
        self,
        row_index: int,
        entry: PhotoListEntry,
        *,
        controls_synced: bool = False,
        repeats_applied: bool = False,
        navigation_generation: Optional[int] = None,
    ) -> bool:
        if (
            navigation_generation is not None
            and int(navigation_generation)
            != int(getattr(self, "time_lapse_navigation_generation", 0))
        ):
            return False
        if not repeats_applied:
            state = {"done": False, "result": False, "returned": False}

            def continue_after_repeats() -> None:
                state["done"] = True
                state["result"] = self._start_time_lapse_media(
                    row_index,
                    entry,
                    controls_synced=controls_synced,
                    repeats_applied=True,
                    navigation_generation=navigation_generation,
                )
                if state["returned"] and state["result"]:
                    self._resume_after_deferred_time_lapse_media_start()

            owned = self._run_repeated_directives(
                row_index,
                "media",
                continue_after_repeats,
            )
            state["returned"] = True
            if owned:
                if not state["done"]:
                    self.time_lapse_control_deferred = True
                    return False
                return bool(state["result"])
        if not controls_synced:
            state = {"asynchronous": False, "result": False}

            def continue_start() -> None:
                if (
                    navigation_generation is not None
                    and int(navigation_generation)
                    != int(getattr(self, "time_lapse_navigation_generation", 0))
                ):
                    return
                state["result"] = self._start_time_lapse_media(
                    row_index,
                    entry,
                    controls_synced=True,
                    repeats_applied=True,
                    navigation_generation=navigation_generation,
                )
                if not state["asynchronous"] or not state["result"]:
                    return
                self._resume_after_deferred_time_lapse_media_start()

            deferred = self._sync_time_lapse_controls_through(
                row_index,
                continue_start,
            )
            state["asynchronous"] = deferred
            self.time_lapse_control_deferred = deferred
            return False if deferred else bool(state["result"])
        self.control_flow_steps = 0
        self.active_caption_font = self._font_state_for_boundary(row_index)
        path = resolve_path(self.config.photodir, entry.source_name)
        try:
            image = load_media_preview(path)
            delay = video_duration_seconds(path) if is_video_path(path) else self.config.duration
        except Exception as exc:
            warn_message(f"could not load time-lapse media {path}: {exc}")
            return False
        self._stop_time_lapse_video()
        self._sync_time_lapse_audio_through(row_index)
        self.playlist_index = row_index + 1
        self.time_lapse_current_media = (row_index, entry)
        if self.time_lapse_stage is not None and (self.current_track_metadata or {}).get("stage_member_data"):
            try:
                position = self.time_lapse_stage.media_indexes.index(row_index)
                context = self.time_lapse_stage.member_contexts[position]
            except (ValueError, IndexError):
                context = None
            if context:
                self.current_track_metadata = active_stage_member(self.current_track_metadata, context[0])
        self.time_lapse_current_media_is_video = is_video_path(path)
        self.time_lapse_media_profile_state = None
        self.current_phase = PlaybackPhase.TIME_LAPSE
        if self.current_stage_index is not None:
            stage = self.stages[self.current_stage_index]
            try:
                self.current_stage_media_position = stage.media_indexes.index(row_index)
            except ValueError:
                self.current_stage_media_position = None
        self.time_lapse_media_image = image
        caption_data = (
            self._repeated_caption_for_row(row_index)
            or self.caption_by_row.get(row_index)
        )
        self.time_lapse_caption = caption_data[0] if caption_data else None
        self.time_lapse_caption_font = (
            self._font_state_for_boundary(row_index) if caption_data else None
        )
        self.time_lapse_media_draw_frame = True
        metadata = try_read_photo_metadata(media_sidecar_path(path), path) or {}
        self._set_time_lapse_info_text(
            build_photo_info_text(
                path,
                media_sidecar_path(path),
                metadata,
                entry,
            )
        )
        media_weather = weather_snapshot_from_metadata(metadata)
        media_datetime = self.time_lapse_media_datetimes.get(row_index)
        self.latest_time_lapse_weather = (
            media_weather
            if media_weather is not None
            else self._preceding_stage_weather(row_index, media_datetime)
        )
        raw_place = metadata.get("place")
        if not isinstance(raw_place, str) or not raw_place.strip():
            raw_place = entry.place
        self.time_lapse_place_text = format_place_for_time_lapse(raw_place)
        self.time_lapse_place_variants = place_header_variants(self.time_lapse_place_text, metadata)
        latitude = safe_float(metadata.get("latitude"))
        longitude = safe_float(metadata.get("longitude"))
        if latitude is None or longitude is None:
            latitude, longitude = entry.latitude, entry.longitude
        self.time_lapse_media_marker_latlon = (
            (latitude, longitude)
            if latitude is not None and longitude is not None
            else None
        )
        self.time_lapse_media_profile_state = photo_track_state_by_location(
            self.current_track_metadata,
            latitude,
            longitude,
        )
        self.time_lapse_media_remaining = max(0.1, delay)
        display_started = time.monotonic()
        self.time_lapse_media_deadline = None if self.manual_mode else display_started + self.time_lapse_media_remaining
        self.time_lapse_last_tick = display_started
        self._set_time_lapse_views()
        if self.standard_route_tracking_active:
            self._show_standard_route_tracking_media(
                row_index,
                entry,
                path,
                image,
                delay,
                metadata,
                media_weather,
            )
            if (
                is_video_path(path)
                and self.time_lapse_media_deadline is not None
            ):
                self.time_lapse_media_deadline += max(
                    0.0,
                    float(self.config.transition_duration_ms) / 1000.0,
                )
        elif is_video_path(path):
            self._play_time_lapse_video(path)
            if self.manual_mode and self.time_lapse_video_player is not None:
                self.time_lapse_video_player.pause()
        return True

    def _resume_after_deferred_time_lapse_media_start(self) -> None:
        """Resume the appropriate stage scheduler after a directive pause."""
        self.time_lapse_control_deferred = False
        if self.time_lapse_stage is None or not (
            self.time_lapse_active or self.standard_route_tracking_active
        ):
            return
        if self.manual_mode or self.paused:
            return
        if self.time_lapse_stage.relation is not None:
            self._schedule_special_time_lapse_advance(
                self.time_lapse_media_remaining or self.config.duration
            )
        else:
            self._schedule_time_lapse_tick(0.020)

    def _show_standard_route_tracking_media(
        self,
        row_index: int,
        entry: PhotoListEntry,
        path: Path,
        image,
        delay: float,
        metadata: dict,
        media_weather: Optional[dict],
    ) -> None:
        """Present one timed event full-screen using the active Standard style."""
        metadata_path = media_sidecar_path(path)
        clock_time = parse_clock_time(entry.time_text)
        if clock_time is None:
            clock_time = parse_clock_time(metadata.get("time"))
        clock_date_text = derive_clock_date_text(metadata, self.current_date)
        raw_place = metadata.get("place")
        if not isinstance(raw_place, str) or not raw_place.strip():
            raw_place = entry.place
        place_text = format_place_for_slideshow(raw_place)
        latitude = safe_float(metadata.get("latitude"))
        longitude = safe_float(metadata.get("longitude"))
        if latitude is None or longitude is None:
            latitude, longitude = entry.latitude, entry.longitude
        media_datetime = self.time_lapse_media_datetimes.get(row_index)
        distance_before_stage = self.time_lapse_stage_start_distance_km
        header_metrics = photo_track_metrics(
            self.current_track_metadata,
            latitude,
            longitude,
            distance_before_stage,
            media_datetime,
        )
        running_speed_kmh, speedometer_maximum_kmh = photo_track_speedometer(
            self.current_track_metadata,
            latitude,
            longitude,
            media_datetime,
        )
        caption_data = (
            self._repeated_caption_for_row(row_index)
            or self.caption_by_row.get(row_index)
        )
        self._consume_pending_transition()
        target = WindowTarget(
            presenter_name="photo",
            image=image,
            transition=self._effective_photo_transition(),
            clock_time=clock_time,
            clock_date_text=clock_date_text,
            running_speed_kmh=running_speed_kmh,
            speedometer_maximum_kmh=speedometer_maximum_kmh,
            weather=media_weather,
            place_text=place_text,
            place_variants=place_header_variants(place_text, metadata),
            info_text=build_photo_info_text(path, metadata_path, metadata, entry),
            photo_identity=str(path.resolve()),
            video_path=path if is_video_path(path) else None,
            video_duration=delay if is_video_path(path) else None,
            header_lines=selected_stage_header_lines(
                self.current_track_metadata,
                self.config,
                place_text=place_text,
            ),
            header_metrics=header_metrics,
            header_metadata=self.current_track_metadata,
            caption=caption_data[0] if caption_data else None,
            caption_font=(
                self._font_state_for_boundary(row_index) if caption_data else None
            ),
        )
        self.current_display_index = row_index
        self.pending_display_index = row_index
        self.current_phase = PlaybackPhase.MEDIA
        self.role_targets["photo"] = target
        self.music_controller.set_video_active(target.video_path is not None)
        self._show_targets([target], on_complete=None)

    def _end_time_lapse_media(self, redraw: bool = True):
        self._stop_time_lapse_video()
        self._set_time_lapse_info_text(None)
        self.time_lapse_current_media = None
        self.time_lapse_current_media_is_video = False
        self.time_lapse_media_profile_state = None
        self.time_lapse_media_image = None
        self.time_lapse_caption = None
        self.time_lapse_caption_font = None
        self.time_lapse_media_draw_frame = True
        self.time_lapse_media_marker_latlon = None
        self.time_lapse_clock_time = None
        self.time_lapse_clock_date_text = None
        self.time_lapse_place_text = None
        self.time_lapse_media_deadline = None
        self.time_lapse_media_remaining = None
        if redraw:
            self._set_time_lapse_views()

    def _finish_time_lapse_stage(self):
        if self.time_lapse_stage is None:
            return
        target_row = self.time_lapse_stage.next_index - 1
        if any(
            self.time_lapse_control_row_cursor < index <= target_row
            for index in self.control_directives
        ):
            self._sync_time_lapse_controls_through(
                target_row,
                self._finish_time_lapse_stage,
            )
            return
        self._sync_time_lapse_audio_through(self.time_lapse_stage.next_index - 1)
        next_date_text = self.time_lapse_stage.next_date_text
        self.time_lapse_overview_preview_active = False
        self.time_lapse_overview_inset_active = False
        self.time_lapse_stage_map_preview_active = False
        self.playlist_index = self.time_lapse_stage.next_index
        self.time_lapse_stage = None
        self.standard_route_tracking_active = False
        self.time_lapse_current_media = None
        self.time_lapse_current_media_is_video = False
        self.time_lapse_media_profile_state = None
        self.time_lapse_media_image = None
        self.time_lapse_media_marker_latlon = None
        self.time_lapse_stage_start_marker_latlon = None
        self.time_lapse_clock_time = None
        self.time_lapse_clock_date_text = None
        self.time_lapse_place_text = None
        self.time_lapse_stage_start_distance_km = 0.0
        self.current_stage_overview_image = None
        self.time_lapse_media_deadline = None
        self.time_lapse_media_remaining = None
        self.time_lapse_media_datetimes = {}
        if next_date_text is not None:
            self.current_date = next_date_text
        self._clear_time_lapse_views()
        self._advance()

    def _sync_time_lapse_audio_through(self, row_index: int) -> None:
        """Execute every audio directive consumed internally by a Time-Lapse stage."""
        target = max(0, min(int(row_index), len(self.playlist_lines) - 1))
        if target < self.time_lapse_audio_row_cursor:
            GPSTrackShowApp._sync_audio_row(self, target)
            self.time_lapse_audio_row_cursor = target
            return
        for index in range(self.time_lapse_audio_row_cursor + 1, target + 1):
            if (
                is_music_directive(self.playlist_lines[index])
                or is_play_directive(self.playlist_lines[index])
                or is_narrator_directive(self.playlist_lines[index])
                or index == target
            ):
                GPSTrackShowApp._sync_audio_row(self, index)
        self.time_lapse_audio_row_cursor = target

    def _sync_time_lapse_controls_through(
        self,
        row_index: int,
        continuation: Callable[[], None],
    ) -> bool:
        """Execute CONTROL rows crossed internally by a Time-Lapse stage."""
        target = max(0, min(int(row_index), len(self.playlist_lines) - 1))
        indexes = [
            index
            for index in sorted(self.control_directives)
            if self.time_lapse_control_row_cursor < index <= target
        ]
        deferred = {"value": False}

        def process(position: int) -> None:
            if position >= len(indexes):
                self.time_lapse_control_row_cursor = max(
                    self.time_lapse_control_row_cursor,
                    target,
                )
                continuation()
                return
            index = indexes[position]
            self.time_lapse_control_row_cursor = index
            if self._execute_control_actions(
                self.control_directives[index],
                index,
                on_complete=lambda: process(position + 1),
            ):
                deferred["value"] = True

        process(0)
        return deferred["value"]

    def _stop_time_lapse_video(self):
        music_controller = getattr(self, "music_controller", None)
        if music_controller is not None:
            music_controller.set_video_active(False)
        if self.time_lapse_video_player is not None:
            try:
                self.time_lapse_video_player.pause()
            except Exception:
                pass
        self.time_lapse_video_player = None
        if self.time_lapse_video_view is not None:
            try:
                superview = self.time_lapse_video_view.superview()
                if superview is not None and hasattr(superview, "media_video_view"):
                    superview.media_video_view = None
                self.time_lapse_video_view.setPlayer_(None)
                self.time_lapse_video_view.removeFromSuperview()
            except Exception:
                pass
        self.time_lapse_video_view = None
        self.time_lapse_video_original_path = None
        self.time_lapse_video_playback_path = None

    def _play_time_lapse_video(self, path: Path):
        """Play a video inside the safe white-framed media region."""
        self._stop_time_lapse_video()
        if not AVKIT_VIDEO_AVAILABLE or AVPlayer is None or AVPlayerView is None:
            return
        stage_view = self.time_map_view if self.screen_swap and self.map_presenter is not None else self.time_photo_view
        if stage_view is None:
            return
        arrow = interpolate_timeline_point(self.time_lapse_points, self.time_lapse_progress)
        try:
            image_rect, scale = stage_view.imageRectAndScale()
            arrow_point = (
                stage_view.viewPointForLat_lon_imageRect_scale_(arrow[0], arrow[1], image_rect, scale)
                if arrow is not None
                else None
            )
            frame = stage_view.mediaRectForArrowPoint_(arrow_point)
            playback_path = self._video_playback_path(path)
            player = AVPlayer.playerWithURL_(NSURL.fileURLWithPath_(str(playback_path)))
            player.setVolume_(self._video_gain())
            view = AVPlayerView.alloc().initWithFrame_(frame)
            if hasattr(view, "setControlsStyle_"):
                view.setControlsStyle_(AVPlayerViewControlsStyleNone)
            if hasattr(view, "setShowsFullScreenToggleButton_"):
                view.setShowsFullScreenToggleButton_(False)
            view.setPlayer_(player)
            stage_view.addSubview_(view)
            stage_view.media_video_view = view
            stage_view._raise_clock_overlay()
            self.time_lapse_video_player = player
            self.time_lapse_video_view = view
            self.time_lapse_video_original_path = Path(path)
            self.time_lapse_video_playback_path = Path(playback_path)
            self.music_controller.set_video_active(True)
            player.play()
        except Exception as exc:
            warn_message(f"could not play time-lapse video {path}: {exc}")

    def _replace_time_lapse_video_source(self, playback_path: Path) -> bool:
        if self.time_lapse_video_player is None or self.time_lapse_video_view is None:
            return False
        old_player = self.time_lapse_video_player
        try:
            seconds = float(CMTimeGetSeconds(old_player.currentTime())) if CMTimeGetSeconds is not None else 0.0
            was_playing = float(old_player.rate()) > 0.0
        except Exception:
            seconds = 0.0
            was_playing = True
        old_player.pause()
        player = AVPlayer.playerWithURL_(NSURL.fileURLWithPath_(str(playback_path)))
        player.setVolume_(self._video_gain())
        if CMTimeMake is not None and math.isfinite(seconds) and seconds > 0.0:
            player.seekToTime_(CMTimeMake(int(round(seconds * 1000.0)), 1000))
        self.time_lapse_video_view.setPlayer_(player)
        self.time_lapse_video_player = player
        self.time_lapse_video_playback_path = Path(playback_path)
        if was_playing:
            player.play()
        return True

    def _handle_playlist_end(self) -> None:
        """Apply the configured natural or explicit end behavior."""
        if should_restart_slideshow(
            self.config.end_behavior,
            self.completed_replays,
        ):
            self._restart_slideshow_from_title()
        else:
            self._show_black_end_slide()

    def _cancel_control_pause(self, continue_after: bool = False) -> bool:
        """Cancel a #PAUSE timer and optionally run its continuation now."""
        if not getattr(self, "control_pause_active", False):
            return False
        callback = self.control_pause_resume_callback
        self.control_pause_active = False
        self.control_pause_resume_callback = None
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        if continue_after and callback is not None:
            callback()
        return True

    def _schedule_control_pause(self, seconds: float, callback: Callable[[], None]) -> None:
        """Hold slideshow progression while intentionally leaving music running."""
        self._cancel_control_pause(False)
        self.control_pause_active = True
        self.control_pause_resume_callback = callback

        def finish_pause():
            if not self.control_pause_active:
                return
            continuation = self.control_pause_resume_callback
            self.control_pause_active = False
            self.control_pause_resume_callback = None
            self.active_callback = None
            if continuation is not None:
                continuation()

        self._schedule_callback(max(0.0, float(seconds)), finish_pause)
        self._show_temporary_status_overlay(f"Pause {float(seconds):g}s", 2.0)

    def _guard_control_flow(self) -> bool:
        self.control_flow_steps += 1
        if self.control_flow_steps <= self.control_non_display_limit:
            return True
        warn_message("slide-show control loop contains no displayable row or timed pause")
        self.manual_mode = True
        self._show_temporary_status_overlay("Control loop stopped", 3.0)
        return False

    def _goto_control_label(self, label: object) -> bool:
        target = self.control_labels.get(control_label_key(label))
        if target is None:
            warn_message(f"slide-show label ${label} is not defined")
            self._show_temporary_status_overlay(f"Label ${label} not found", 3.0)
            return False
        if not self._guard_control_flow():
            return True
        self._schedule_callback(
            0.0,
            lambda: self._jump_to_playlist_row(target, reconstruct_control=False),
        )
        return True

    def _execute_control_actions(
        self,
        directive: ControlDirective,
        row_index: int,
        action_index: int = 0,
        on_complete: Optional[Callable[[], None]] = None,
    ) -> bool:
        """Execute ordered CONTROL actions; return True when playback was deferred."""
        actions = directive.actions
        position = int(action_index)
        while position < len(actions):
            action = actions[position]
            kind = action.kind
            if kind == "label":
                position += 1
                continue
            if kind == "duration":
                object.__setattr__(self.config, "duration", float(action.value))
                self._show_temporary_status_overlay(
                    f"Duration {float(action.value):g}s",
                    2.0,
                )
                position += 1
                continue
            if kind == "transition":
                target_style = normalize_control_transition(action.value)
                self.playback_style_override = None
                current_style = self._playback_style_name()
                next_row = row_index + 1
                if target_style != current_style:
                    if (
                        self.time_lapse_stage is not None
                        and self.time_lapse_active
                        and target_style != "TIME_LAPSE"
                    ):
                        self._assign_playback_style(target_style)
                        def leave_time_lapse() -> None:
                            self._cancel_time_lapse_stage()
                            self.playlist_index = next_row
                            self._schedule_callback(0.0, self._advance)

                        self._execute_control_actions(
                            directive,
                            row_index,
                            position + 1,
                            leave_time_lapse,
                        )
                        return True
                    if (
                        getattr(self, "standard_route_tracking_active", False)
                        and target_style == "TIME_LAPSE"
                    ):
                        self.standard_route_tracking_active = False
                        self._assign_playback_style(target_style)
                        self._raise_time_lapse_views()
                        self._set_time_lapse_views()
                    elif self.time_lapse_stage is None and target_style == "TIME_LAPSE":
                        next_display_row = next(
                            (
                                index
                                for index in range(next_row, len(self.playlist_lines))
                                if parse_map_directive(self.playlist_lines[index]) is not None
                                or not self.playlist_lines[index].startswith("#")
                            ),
                            None,
                        )
                        if next_display_row is not None:
                            stage_index = stage_index_for_playlist_row(self.stages, next_display_row)
                            stage = self.stages[stage_index] if stage_index is not None else None
                            if stage is not None and next_display_row in stage.media_indexes:
                                self._assign_playback_style(target_style)
                                def enter_time_lapse() -> None:
                                    self._schedule_callback(
                                        0.0,
                                        lambda row=next_display_row: self._jump_to_playlist_row(
                                            row,
                                            reconstruct_control=False,
                                        ),
                                    )

                                self._execute_control_actions(
                                    directive,
                                    row_index,
                                    position + 1,
                                    enter_time_lapse,
                                )
                                return True
                        self._assign_playback_style(target_style)
                    else:
                        self._assign_playback_style(target_style)
                self._show_temporary_status_overlay(
                    f"Style {target_style.replace('_', '-')}",
                    2.0,
                )
                position += 1
                continue
            if kind == "pause":
                if not self._guard_control_flow():
                    return True
                if float(action.value) > 0.0:
                    self.control_flow_steps = 0
                completion = on_complete or self._advance
                continuation = lambda pos=position + 1: self._execute_control_actions(
                    directive,
                    row_index,
                    pos,
                    completion,
                )
                self._schedule_control_pause(float(action.value), continuation)
                return True
            if kind == "goto":
                return self._goto_control_label(action.value)
            if kind == "end":
                self._handle_playlist_end()
                return True
            position += 1
        if on_complete is not None:
            on_complete()
        return False

    def _run_repeated_directives(
        self,
        row_index: int,
        target: str,
        continuation: Callable[[], None],
    ) -> bool:
        """Re-execute active generic repeat scopes before one display boundary."""
        scopes = repeat_ranges_at_row(
            getattr(self, "repeat_ranges", ()), int(row_index), target
        )
        if not scopes:
            return False
        self.active_caption_font = self._font_state_for_boundary(row_index)
        position = 0

        def process_next() -> None:
            nonlocal position
            while position < len(scopes):
                scope = scopes[position]
                position += 1
                if scope.family in {"music", "play"}:
                    self.music_controller.repeat_row(scope.source_row)
                    continue
                if scope.family == "narrator":
                    self.narration_controller.repeat_row(scope.source_row)
                    continue
                if scope.family == "control":
                    self._execute_control_actions(
                        scope.directive,
                        scope.source_row,
                        on_complete=process_next,
                    )
                    return
                # FONT has persistent normal semantics. CAPTION is selected
                # when the compatible media target is assembled.
            continuation()

        process_next()
        return True

    def _font_state_for_boundary(self, row_index: int) -> CaptionFontState:
        """Return persistent FONT state after active repeat scopes are reapplied."""
        default = getattr(self, "default_caption_font", CaptionFontState(30.0, "bold", "System"))
        state = getattr(self, "font_state_by_row", {}).get(int(row_index), default)
        for scope in repeat_ranges_at_row(
            getattr(self, "repeat_ranges", ()), int(row_index), "all"
        ):
            if scope.family == "font":
                state = apply_caption_font_directive(state, scope.directive, default)
        return state

    def _repeated_caption_for_row(self, row_index: int):
        scopes = repeat_ranges_at_row(
            getattr(self, "repeat_ranges", ()), int(row_index), "media"
        )
        captions = [scope.directive for scope in scopes if scope.family == "caption"]
        if not captions:
            return None
        directive = captions[-1]
        return directive, self._font_state_for_boundary(row_index)

    def _advance(self) -> None:
        debug_print(self.config, f"Advance called at playlist index {self.playlist_index}")
        if not self.running:
            return
        self._cancel_control_pause(False)
        while self.running:
            if self.playlist_index >= len(self.playlist_lines):
                self._handle_playlist_end()
                return

            row_index = self.playlist_index
            line = self.playlist_lines[row_index]
            content = line.strip()
            default_caption_font = getattr(
                self,
                "default_caption_font",
                CaptionFontState(float(getattr(self.config, "font_size", 30)), "bold", "System"),
            )
            self.active_caption_font = getattr(self, "font_state_by_row", {}).get(
                row_index,
                default_caption_font,
            )
            GPSTrackShowApp._sync_audio_row(self, row_index)
            self.playlist_index += 1
            debug_print(self.config, f"Processing line: {line}")
            if is_disabled_control_line(line):
                if not self._guard_control_flow():
                    return
                continue
            if is_music_directive(content) or is_play_directive(content) or is_narrator_directive(content):
                if not self._guard_control_flow():
                    return
                continue
            if is_control_directive(content):
                directive = self.control_directives.get(row_index)
                if directive is None:
                    continue
                if not self._guard_control_flow():
                    return
                if self._execute_control_actions(directive, row_index):
                    return
                continue
            if content.upper().startswith(("#FONT:", "#CAPTION:")):
                if not self._guard_control_flow():
                    return
                continue
            if content.startswith("#Overviewmap:"):
                self._handle_overview(content.partition(":")[2].strip())
                if not self._guard_control_flow():
                    return
                continue
            if content.startswith("#Datum:"):
                self.current_date = content.partition(":")[2].strip()
                if self.active_transition == Transition.QUAD:
                    self._reset_photo_layouts(Transition.QUAD)
                elif self.active_transition == Transition.COLLAGE:
                    self._reset_photo_layouts(Transition.COLLAGE)
                if not self._guard_control_flow():
                    return
                continue
            map_directive = parse_map_directive(line)
            if map_directive is not None:
                self.pending_display_index = row_index
                if self.time_lapse_active:
                    self.current_display_index = row_index
                    start_fraction = 0.0
                    resume_media = None
                    if self.resume_start_pending:
                        start_fraction = self.resume_progress_pending or 0.0
                        media_index = self.resume_media_index_pending
                        if (
                            media_index is not None
                            and 0 <= media_index < len(self.playlist_lines)
                            and not self.playlist_lines[media_index].startswith("#")
                        ):
                            resume_media = (media_index, parse_photo_entry(self.playlist_lines[media_index]))
                        self.resume_start_pending = False
                        self.resume_progress_pending = None
                        self.resume_media_index_pending = None
                    self.control_flow_steps = 0
                    self._start_time_lapse_stage(
                        row_index,
                        map_directive.filename,
                        start_fraction=start_fraction,
                        resume_media=resume_media,
                        relation=map_directive.relation,
                    )
                    return
                self.control_flow_steps = 0
                self._handle_map(map_directive.filename, map_directive.relation)
                self.resume_start_pending = False
                return
            if content.startswith("#"):
                if not self._guard_control_flow():
                    return
                continue
            entry = parse_photo_entry(line)
            if self.time_lapse_active and self.time_lapse_stage is None:
                stage_index = stage_index_for_playlist_row(self.stages, row_index)
                stage = self.stages[stage_index] if stage_index is not None else None
                if stage is not None and row_index in stage.media_indexes:
                    self.resume_start_pending = False
                    self.control_flow_steps = 0
                    self._start_time_lapse_at_media_row(
                        stage_index,
                        row_index,
                        entry,
                    )
                    return
            self.pending_display_index = row_index
            self.resume_start_pending = False
            self.control_flow_steps = 0
            self._handle_photo(entry)
            return

    def _handle_overview(self, filename: str) -> None:
        image_path = resolve_path(self._track_asset_dir(), filename)
        if self.current_overview_path == image_path and self.current_overview_image is not None:
            debug_print(self.config, f"Reusing overview image {image_path}")
            return
        self.compact_track_summary_loaded = False
        self.compact_track_summary = None
        self.compact_track_summary_path = None
        self.summary_tracks_by_map_cache = None
        self.stage_start_distance_cache.clear()
        self.stage_length_cache.clear()
        self.tour_total_distance_cache = None
        debug_print(self.config, f"Loading overview image {image_path}")
        self.current_overview_image = load_nsimage(image_path)
        self.current_overview_path = image_path
        metadata_path = image_path.with_suffix(".json")
        self.current_overview_metadata = try_read_plot_metadata(metadata_path)
        if any(parse_track_context(line) for line in self.playlist_lines):
            summary = self._load_compact_track_summary() or {}
            self.current_overview_metadata = overview_hidden_track_policy(self.current_overview_metadata,
                summary.get("tracks", []), getattr(self.config, "include_hidden_tracks", False))
        if self.current_overview_metadata is not None:
            debug_print(self.config, f"Overview metadata loaded from {metadata_path}")
            self.current_overview_image = draw_dynamic_map_overlay(
                self.current_overview_image,
                self.current_overview_metadata,
                self.config,
                show_header=False,
            )
        else:
            debug_print(self.config, "Overview metadata missing; continuing without overview markers")

    def _handle_map(self, filename: str, relation_title: Optional[str] = None) -> None:
        if self.current_overview_image is None:
            raise RuntimeError("encountered #Map before #Overviewmap")
        self._choose_random_transition_for_track()
        if self.active_transition == Transition.QUAD:
            self._reset_photo_layouts(Transition.QUAD)
        elif self.active_transition == Transition.COLLAGE:
            self._reset_photo_layouts(Transition.COLLAGE)

        canonical_track_path = resolve_path(self._track_asset_dir(), filename)
        track_path = resolve_track_map_variant(canonical_track_path, prefer_time_lapse=False) or canonical_track_path
        debug_print(self.config, f"Loading track map {track_path}")
        self.current_track_image = load_nsimage(track_path)
        self.current_track_path = track_path
        self.current_elevation_profile_image = None
        metadata_path = track_path.with_suffix(".json")
        self.current_track_metadata = self._load_stage_metadata(track_path)
        block_index = stage_index_for_playlist_row(self.stages, self.pending_display_index if self.pending_display_index is not None else self.playlist_index - 1)
        if block_index is not None:
            descriptor = self.stages[block_index]
            self.current_track_metadata = shared_stage_block_metadata(
                self.current_track_metadata, self.playlist_lines, descriptor.map_index, descriptor.next_index)
        track_start = self._apply_selected_track_start(self.stages[block_index].map_index, standard=True) if block_index is not None else None
        if track_start is not None:
            self.playlist_index = track_start["row_index"]
        if self.current_track_metadata is not None:
            debug_print(self.config, f"Track map metadata loaded from {metadata_path}")
            self.current_track_image = draw_dynamic_map_overlay(
                self.current_track_image,
                self.current_track_metadata,
                self.config,
                show_header=False,
                relation_title=relation_title,
            )
        else:
            debug_print(self.config, "Track map metadata missing; continuing without track markers")
        debug_print(self.config, "Creating rendered overview image for current stage")
        if self.current_overview_metadata is not None and self.current_track_metadata is not None:
            overview_image = draw_overview_overlay(
                self.current_overview_image,
                self.current_overview_metadata,
                self.current_track_metadata,
                self.current_date,
                self.config,
                header_background=False,
                show_caption=False,
            )
        else:
            overview_image = self.current_overview_image
            warn_message("overview or stage metadata missing; skipping stage highlighting")
        debug_print(self.config, "Overview image ready; preparing stage display sequence")
        track_image = (
            self.current_track_image
            if self._uses_persistent_dual_profile()
            else self._stage_map_with_elevation_profile(relation_title)
        )

        if self.photo_presenter is not None:
            # Always show the overview as a full-screen single image on the photo side,
            # even when the active photo transition is QUAD or COLLAGE.
            self.photo_presenter.reset_photo_layout(None)

        stage_index = stage_index_for_playlist_row(
            self.stages,
            self.pending_display_index if self.pending_display_index is not None else self.playlist_index - 1,
        )
        self.current_stage_index = stage_index
        self.current_stage_media_position = None
        tracking_start_fraction = (
            float(self.resume_progress_pending or 0.0)
            if self.resume_start_pending
            else 0.0
        )
        if track_start is not None:
            tracking_start_fraction = track_start["fraction"]
        tracking_resume_media = None
        if self.resume_start_pending and self.resume_media_index_pending is not None:
            media_index = self.resume_media_index_pending
            if (
                0 <= media_index < len(self.playlist_lines)
                and not self.playlist_lines[media_index].startswith("#")
            ):
                tracking_resume_media = (
                    media_index,
                    parse_photo_entry(self.playlist_lines[media_index]),
                )
        if self.resume_phase_pending == PlaybackPhase.STAGE_OVERVIEW.value:
            self.resume_phase_pending = None
            self._show_standard_stage_overview(overview_image)
            return
        self.resume_phase_pending = None
        if self.map_presenter is not None:
            self.current_phase = PlaybackPhase.STAGE_MAP
            targets = [
                WindowTarget("photo", track_image, self.active_transition),
                WindowTarget(
                    "map",
                    overview_image,
                    Transition.FADE,
                    **(
                        self._dual_profile_target_values(
                            overview_image,
                            self.current_overview_metadata,
                            pilgrim_state=self._profile_track_state_at_distance(0.0),
                        )
                        if relation_title is None
                        else {}
                    ),
                ),
            ]
            next_callback = (
                lambda index=stage_index, media=tracking_resume_media, fraction=tracking_start_fraction, anchor=track_start: self._start_standard_route_tracking_stage(
                    index,
                    media,
                    fraction,
                    track_start=anchor,
                )
                if stage_index is not None
                and self._standard_route_tracking_requested(relation_title)
                else self._advance()
            )
            description = "Stage map and Tour overview"
        else:
            self.current_phase = PlaybackPhase.STAGE_MAP
            targets = [WindowTarget("photo", track_image, self.active_transition)]
            next_callback = lambda: self._show_standard_stage_overview(overview_image)
            description = "Stage map"
        self._display_state(
            DisplayState(
                targets=targets,
                next_callback=next_callback,
                auto_delay=self.config.duration,
                description=description,
                playlist_index=self.playlist_index,
            )
        )

    def _show_standard_stage_overview(self, overview_image=None) -> None:
        """Show the marked Tour Overview after the Stage Map in one-window mode."""
        if overview_image is None:
            if self.current_overview_image is None:
                self._advance()
                return
            if self.current_overview_metadata is not None and self.current_track_metadata is not None:
                overview_image = draw_overview_overlay(
                    self.current_overview_image,
                    self.current_overview_metadata,
                    self.current_track_metadata,
                    self.current_date,
                    self.config,
                    header_background=False,
                    show_caption=False,
                )
            else:
                overview_image = self.current_overview_image
        self.current_phase = PlaybackPhase.STAGE_OVERVIEW
        self.current_stage_media_position = None
        self._display_state(
            DisplayState(
                targets=[WindowTarget("photo", overview_image, Transition.FADE)],
                next_callback=self._advance,
                auto_delay=self.config.duration,
                description="Tour overview",
                playlist_index=self.playlist_index,
            )
        )

    def _handle_photo(self, entry: PhotoListEntry) -> None:
        photo_path = resolve_path(self.config.photodir, entry.source_name)
        row_index = (
            self.pending_display_index
            if self.pending_display_index is not None
            else max(0, self.playlist_index - 1)
        )
        self.current_stage_index = stage_index_for_playlist_row(self.stages, row_index)
        if isinstance(self.current_track_metadata, dict) and self.current_track_metadata.get("stage_member_data"):
            context = next((parse_track_context(self.playlist_lines[index])
                            for index in range(row_index - 1, -1, -1)
                            if parse_track_context(self.playlist_lines[index])), None)
            if context:
                self.current_track_metadata = active_stage_member(self.current_track_metadata, context[0])
        self.current_phase = PlaybackPhase.MEDIA
        self.current_stage_media_position = None
        if self.current_stage_index is not None:
            stage = self.stages[self.current_stage_index]
            try:
                self.current_stage_media_position = stage.media_indexes.index(row_index)
            except ValueError:
                pass
        debug_print(self.config, f"Handling photo entry source={entry.source_name} resolved={photo_path}")
        metadata_path: Optional[Path] = None
        if photo_path.suffix.lower() == ".json":
            try:
                metadata_path = photo_path
                photo_path, photo_metadata = resolve_photo_from_json(self.config.photodir, photo_path)
                debug_print(self.config, f"Resolved JSON-controlled photo path to {photo_path}")
            except Exception as exc:
                warn_message(f"could not use JSON playlist entry {photo_path}: {exc}")
                self._schedule_next(self.config.duration)
                return
        else:
            metadata_path = media_sidecar_path(photo_path)
            photo_metadata = try_read_photo_metadata(metadata_path, photo_path) or {}
            if photo_metadata:
                debug_print(self.config, f"Loaded photo metadata from {metadata_path}")
            else:
                debug_print(self.config, "Photo metadata missing; falling back to list coordinates only")

        video_path = photo_path if is_video_path(photo_path) else None
        video_delay = self.config.duration
        try:
            if video_path is not None:
                photo_image = load_video_first_frame(video_path)
                try:
                    video_delay = video_duration_seconds(video_path)
                except Exception as exc:
                    warn_message(f"could not determine video duration for {video_path}; using configured duration: {exc}")
                    video_delay = self.config.duration
                debug_print(self.config, f"Loaded video first frame {video_path}; duration={video_delay:.2f}s")
            else:
                photo_image = load_nsimage(photo_path)
                debug_print(self.config, f"Loaded photo image {photo_path}")
        except Exception as exc:
            warn_message(f"could not load media {photo_path}: {exc}")
            self._schedule_next(self.config.duration)
            return
        info_text = build_photo_info_text(photo_path, metadata_path, photo_metadata, entry)
        latitude = safe_float(photo_metadata.get("latitude"))
        longitude = safe_float(photo_metadata.get("longitude"))
        if latitude is None or longitude is None:
            latitude = entry.latitude
            longitude = entry.longitude
        debug_print(self.config, f"Photo coordinates lat={latitude} lon={longitude}")

        clock_time = parse_clock_time(entry.time_text)
        if clock_time is None:
            clock_time = parse_clock_time(photo_metadata.get("time"))
        clock_date_text = derive_clock_date_text(photo_metadata, self.current_date)
        if self.config.clock and clock_time is not None:
            debug_print(
                self.config,
                f"Showing clock overlay for time {clock_time[0]:02d}:{clock_time[1]:02d} "
                f"(source={'playlist' if parse_clock_time(entry.time_text) is not None else 'metadata'})",
            )
        transition_change_pending = self.transition_change_armed
        place_text = None
        raw_place = photo_metadata.get("place")
        if not isinstance(raw_place, str) or not raw_place.strip():
            raw_place = entry.place
        if isinstance(raw_place, str):
            cleaned_place = raw_place.strip()
            if cleaned_place and cleaned_place.lower() not in {"kein ort", "unknown"}:
                place_text = format_place_for_slideshow(cleaned_place)
        photo_transition = self._effective_photo_transition()
        photo_identity = str(photo_path.resolve())
        caption_data = self.caption_by_row.get(row_index)
        caption = caption_data[0] if caption_data else None
        caption_font_state = (
            self._font_state_for_boundary(row_index) if caption_data else None
        )

        header_lines = selected_stage_header_lines(
            self.current_track_metadata,
            self.config,
            place_text=place_text,
        )
        distance_before_stage = 0.0
        if self.current_stage_index is not None and 0 <= self.current_stage_index < len(self.stages):
            distance_before_stage = self._time_lapse_distance_before_stage(
                self.stages[self.current_stage_index].map_index
            )
        # Retain available statistics even when currently hidden so a live
        # Settings Apply can reveal them without advancing to another medium.
        media_datetime = parse_iso_datetime(photo_metadata.get("datetime_iso"))
        media_weather = weather_snapshot_from_metadata(photo_metadata)
        profile_media_state = photo_track_state(
            self.current_track_metadata,
            latitude,
            longitude,
            media_datetime,
        )
        header_metrics = photo_track_metrics(
            self.current_track_metadata,
            latitude,
            longitude,
            distance_before_stage,
            media_datetime,
        )
        running_speed_kmh, speedometer_maximum_kmh = photo_track_speedometer(
            self.current_track_metadata,
            latitude,
            longitude,
            media_datetime,
        )

        def make_photo_target(transition: Transition) -> WindowTarget:
            return WindowTarget(
                presenter_name="photo",
                image=photo_image,
                transition=transition,
                clock_time=clock_time,
                clock_date_text=clock_date_text,
                running_speed_kmh=running_speed_kmh,
                speedometer_maximum_kmh=speedometer_maximum_kmh,
                weather=media_weather,
                place_text=place_text,
                place_variants=place_header_variants(place_text, photo_metadata),
                info_text=info_text,
                photo_identity=photo_identity,
                video_path=video_path,
                video_duration=video_delay if video_path is not None else None,
                header_lines=header_lines,
                header_metrics=header_metrics,
                header_metadata=self.current_track_metadata,
                caption=caption,
                caption_font=caption_font_state,
            )

        preview_duplicate = (
            not self.transition_change_armed
            and self.startup_preview_identity == photo_identity
            and self._current_photo_identity() == photo_identity
        )
        if preview_duplicate:
            debug_print(self.config, f"Photo {photo_path.name} already visible; suppressing duplicate transition")
            photo_transition = Transition.SWITCH
            self.startup_preview_identity = None

        marked_track = None
        needs_marked_track = self.map_presenter is not None or self.config.track_map_before_media
        if self.current_track_image is not None and needs_marked_track:
            marked_track = self.current_track_image
            if (latitude is not None and longitude is not None
                    and map_coordinate_is_visible(self.current_track_metadata, latitude, longitude)):
                pixel_x, pixel_y = coordinate_to_pixel(latitude, longitude, self.current_track_metadata)
                scaled_x, scaled_y = scale_metadata_pixel_to_image(
                    pixel_x,
                    pixel_y,
                    self.current_track_metadata,
                    self.current_track_image,
                )
                debug_print(
                    self.config,
                    f"Drawing track marker at metadata pixel x={pixel_x:.1f} y={pixel_y:.1f} scaled x={scaled_x:.1f} y={scaled_y:.1f}",
                )
                track_width, track_height = image_size_tuple(self.current_track_image)
                debug_print(
                    self.config,
                    f"Track image size width={track_width:.1f} height={track_height:.1f} marker_in_bounds={0 <= scaled_x <= track_width and 0 <= scaled_y <= track_height}",
                )
                if not (0 <= scaled_x <= track_width and 0 <= scaled_y <= track_height):
                    warn_message(
                        f"photo marker for {photo_path.name} lies outside track image bounds: "
                        f"x={scaled_x:.1f}, y={scaled_y:.1f}, width={track_width:.1f}, height={track_height:.1f}"
                    )
                if self.current_track_metadata.get("map_kind") == "media":
                    marked_track = draw_media_location_marker(
                        marked_track,
                        scaled_x,
                        scaled_y,
                        self.config.dot_color,
                        self.config.dot_size,
                        self.config.arrow_length,
                    )
                else:
                    marked_track = draw_track_photo_marker(
                        marked_track,
                        scaled_x,
                        scaled_y,
                        self.current_track_metadata,
                        self.config.dot_color,
                        self.config.dot_size,
                        self.config.arrow_length,
                        self.config,
                    )
            elif self.current_track_metadata is None:
                warn_message("track metadata missing; skipping photo position marker on track map")

        if self.map_presenter is not None and marked_track is not None:
            profile_allowed = bool(
                self.current_stage_index is not None
                and 0 <= self.current_stage_index < len(self.stages)
                and self.stages[self.current_stage_index].directive.relation is None
            )
            final_state = DisplayState(
                targets=[
                    make_photo_target(photo_transition),
                    WindowTarget(
                        "map",
                        marked_track,
                        self.config.transition,
                        **(
                            self._dual_profile_target_values(
                                marked_track,
                                self.current_track_metadata,
                                media_state=profile_media_state,
                            )
                            if profile_allowed
                            else {}
                        ),
                    ),
                ],
                next_callback=self._advance,
                auto_delay=video_delay if video_path is not None else self.config.duration,
                description=f"Photo {photo_path.name}",
                playlist_index=self.playlist_index,
            )
            self._display_photo_state_with_transition_change(final_state, map_image=marked_track, info_text=info_text)
            return

        if marked_track is not None and self.config.track_map_before_media:
            if transition_change_pending:
                final_state = DisplayState(
                    targets=[make_photo_target(photo_transition)],
                    next_callback=self._advance,
                    auto_delay=video_delay if video_path is not None else self.config.duration,
                    description=f"Photo {photo_path.name}",
                    playlist_index=self.playlist_index,
                )
                self._display_photo_state_with_transition_change(final_state, info_text=info_text)
                return

            preview_seconds = min(self.config.duration, max(1.0, self.config.duration / 2.0))

            def show_photo() -> None:
                final_state = DisplayState(
                    targets=[make_photo_target(photo_transition)],
                    next_callback=self._advance,
                    auto_delay=video_delay if video_path is not None else self.config.duration,
                    description=f"Photo {photo_path.name}",
                    playlist_index=self.playlist_index,
                )
                self._display_photo_state_with_transition_change(final_state, info_text=info_text)

            self._display_state(
                DisplayState(
                    targets=[WindowTarget("photo", marked_track, Transition.SWITCH)],
                    next_callback=show_photo,
                    auto_delay=preview_seconds,
                    description="Track marker preview",
                    playlist_index=self.playlist_index,
                )
            )
            return

        final_state = DisplayState(
            targets=[make_photo_target(photo_transition)],
            next_callback=self._advance,
            auto_delay=video_delay if video_path is not None else self.config.duration,
            description=f"Photo {photo_path.name}",
            playlist_index=self.playlist_index,
        )
        self._display_photo_state_with_transition_change(final_state, info_text=info_text)

    def _show_targets(self, targets: list[WindowTarget], on_complete: Optional[Callable[[], None]] = None) -> None:
        debug_print(
            self.config,
            "Displaying targets: " + ", ".join(f"{target.presenter_name}:{target.transition}" for target in targets),
        )

        def done() -> None:
            # A transition completion queued just before T must never restart
            # standard playlist advancement underneath time-lapse playback.
            time_lapse_running = self.time_lapse_active and self.time_lapse_stage is not None
            if on_complete is not None and slideshow_transition_completion_allowed(
                time_lapse_running,
                self.time_lapse_overview_preview_active,
            ):
                on_complete()

        active_font = getattr(
            self,
            "active_caption_font",
            CaptionFontState(
                float(getattr(self.config, "font_size", 30)),
                str(getattr(self.config, "font_style", "bold")),
                str(getattr(self.config, "font_family", "System")),
            ),
        )
        logical_photo_target = next(
            (target for target in targets if target.presenter_name == "photo"),
            None,
        )
        shared_header_state = (
            self._header_state_for_target(logical_photo_target)
            if logical_photo_target is not None
            else None
        )
        if shared_header_state is None:
            self.current_header_state = None
        active_photo_presenter = None
        active_info_presenter = None
        active_presenters = []
        for target in targets:
            if (
                self.config.mapwindow
                and not self.config.join_windows
                and self.map_presenter is not None
                and self.screen_swap
            ):
                presenter = self.map_presenter if target.presenter_name == "photo" else self.photo_presenter
            else:
                presenter = self.photo_presenter if target.presenter_name == "photo" else self.map_presenter
            if presenter is None:
                continue
            if all(presenter is not current for current in active_presenters):
                active_presenters.append(presenter)
            if target.presenter_name == "photo":
                active_photo_presenter = presenter
                active_info_presenter = presenter
            debug_print(self.config, f"Sending image to presenter '{target.presenter_name}' with transition {target.transition}")
            effective_transition = Transition.SWITCH if target.presenter_name == "map" else target.transition
            map_content = self._header_role_for_target(target) == "map"
            map_metadata = self._map_metadata_for_target(target) if map_content else None
            presenter.set_header_reference_image(
                target.image,
                effective_transition in {Transition.COLLAGE, Transition.QUAD},
                map_content,
                map_metadata,
            )
            presenter.apply_header_state(
                shared_header_state,
                enabled=True,
                mode=self._header_mode_for_target(target),
            )
            if hasattr(presenter, "set_elevation_profile"):
                presenter.set_elevation_profile(
                    target.image,
                    map_metadata,
                    target.elevation_profile_image,
                    target.elevation_profile_metadata,
                    target.profile_pilgrim_marker,
                    target.profile_media_marker,
                    visible=bool(
                        target.presenter_name == "map"
                        and self._uses_persistent_dual_profile()
                        and target.elevation_profile_image is not None
                    ),
                    route_color=type_route_color((target.elevation_profile_metadata or {}).get("track_type"),
                        getattr(self.config, "track_type_colors", tuple(TYPE_COLORS.items()))),
                )
            presenter.set_place_text(None, False, int(active_font.size), self.config.font_color)
            presenter.set_info_text(target.info_text if target.presenter_name == "photo" else None)
            if target.presenter_name == "photo":
                def photo_complete(current_presenter=presenter, current_target=target, transition=effective_transition) -> None:
                    time_lapse_running = self.time_lapse_active and self.time_lapse_stage is not None
                    if not slideshow_transition_completion_allowed(
                        time_lapse_running,
                        self.time_lapse_overview_preview_active,
                    ):
                        return
                    if current_target.video_path is not None:
                        frame_rect = current_presenter.last_media_rect if transition in {Transition.COLLAGE, Transition.QUAD} else None
                        current_presenter.play_video(
                            current_target.video_path,
                            frame_rect,
                            playback_path=self._video_playback_path(current_target.video_path),
                            volume=self._video_gain(),
                        )
                    current_presenter.set_caption(
                        current_target.caption,
                        current_target.caption_font,
                        current_target.image,
                    )
                    done()

                presenter.transition_to(
                    target.image,
                    effective_transition,
                    photo_complete if (on_complete is not None or target.video_path is not None or target.caption is not None) else None,
                    media_is_video=target.video_path is not None,
                )
            else:
                presenter.transition_to(target.image, effective_transition)
        self.active_photo_presenter = active_photo_presenter
        if self.transition_key_down:
            self._set_transition_overlay_visible(True)
        if self.photo_presenter is not None and all(
            self.photo_presenter is not current for current in active_presenters
        ):
            self.photo_presenter.apply_header_state(None, enabled=False)
        if self.map_presenter is not None and all(
            self.map_presenter is not current for current in active_presenters
        ):
            self.map_presenter.apply_header_state(None, enabled=False)
        if self.photo_presenter is not None and self.photo_presenter is not active_info_presenter:
            self.photo_presenter.set_info_text(None)
        if self.map_presenter is not None and self.map_presenter is not active_info_presenter:
            self.map_presenter.set_info_text(None)
        if self.photo_presenter is not None and self.photo_presenter is not active_photo_presenter:
            self.photo_presenter.set_status_visible(False)
        if self.map_presenter is not None and self.map_presenter is not active_photo_presenter:
            self.map_presenter.set_status_visible(False)
        self._debug_assert_header_state_applied(
            shared_header_state,
            *active_presenters,
        )
        self._raise_global_overlay_layers()

    def _schedule_next(self, seconds: float) -> None:
        self._schedule_callback(seconds, self._advance)

    def _schedule_callback(self, seconds: float, callback: Callable[[], None]) -> None:
        if self.active_callback is not None:
            self.active_callback.cancel()
        self.active_callback = self.schedule_callback(seconds, callback)

    def _handle_sigint(self, _signum: int, _frame: object) -> None:
        self.schedule_callback(0.0, self.quit)

    def _checkpoint_display_snapshot(
        self,
        playlist_index: int,
        media_index: Optional[int],
    ) -> dict:
        """Capture human-readable media details without extracting metadata."""
        row_index = media_index if isinstance(media_index, int) else playlist_index
        if 0 <= row_index < len(self.playlist_lines):
            line = self.playlist_lines[row_index]
            if not line.startswith("#"):
                entry = parse_photo_entry(line)
                media_path = resolve_path(
                    getattr(self.config, "photodir", self.config.inputlist.parent),
                    entry.source_name,
                )
                metadata = try_read_photo_metadata(
                    media_sidecar_path(media_path),
                    media_path,
                ) or {}
                raw_place = metadata.get("place")
                if not isinstance(raw_place, str) or not raw_place.strip():
                    raw_place = entry.place or ""
                media_date = metadata.get("datetime_iso")
                if not isinstance(media_date, str) or not media_date.strip():
                    media_date = " ".join(
                        value
                        for value in (getattr(self, "current_date", None), entry.time_text)
                        if isinstance(value, str) and value.strip()
                    )
                return {
                    "media_name": Path(entry.source_name).name,
                    "place": str(raw_place or "").strip(),
                    "media_date": str(media_date or "").strip(),
                    "asset_path": str(media_path),
                }
        directive = (
            parse_map_directive(self.playlist_lines[playlist_index])
            if 0 <= playlist_index < len(self.playlist_lines)
            else None
        )
        stage_name = ""
        current_track_metadata = getattr(self, "current_track_metadata", None)
        if isinstance(current_track_metadata, dict):
            stage_name = track_display_title(
                current_track_metadata,
                getattr(self.config, "track_title_mode", "endpoint_places"),
                getattr(self.config, "track_name_prefix", ""),
            ) or ""
        if not stage_name and directive is not None:
            stage_name = Path(directive.filename).stem
        return {
            "media_name": stage_name,
            "place": "",
            "media_date": str(getattr(self, "current_date", None) or "").strip(),
            "asset_path": (
                str(resolve_path(self._track_asset_dir(), directive.filename))
                if directive is not None
                else ""
            ),
        }

    def _resume_state_payload(self) -> dict:
        """Capture a stable control-list position before Cocoa objects are released."""
        control_file = self.config.inputlist.resolve(strict=False)
        control_identity = {"path": str(control_file)}
        try:
            control_stat = control_file.stat()
            control_identity.update(
                {
                    "size": int(control_stat.st_size),
                    "mtime_ns": int(control_stat.st_mtime_ns),
                }
            )
        except OSError:
            pass
        if self.completed_naturally:
            return {
                "version": SLIDESHOW_CHECKPOINT_VERSION,
                "completed": True,
                "control_file": str(control_file),
                "control_file_identity": control_identity,
                "stopped_at": datetime.now().astimezone().isoformat(),
            }

        media_index = None
        progress = None
        if (
            (self.time_lapse_active or self.standard_route_tracking_active)
            and self.time_lapse_stage is not None
        ):
            playlist_index = self.time_lapse_stage.map_index
            progress = max(0.0, min(1.0, float(self.time_lapse_progress)))
            if self.time_lapse_current_media is not None:
                media_index = self.time_lapse_current_media[0]
        else:
            phase = getattr(self, "current_phase", None)
            stage_index = getattr(self, "current_stage_index", None)
            if (
                phase in {PlaybackPhase.STAGE_MAP, PlaybackPhase.STAGE_OVERVIEW}
                and isinstance(stage_index, int)
                and 0 <= stage_index < len(self.stages)
            ):
                playlist_index = self.stages[stage_index].map_index
            elif phase in {PlaybackPhase.INTRO_INFO, PlaybackPhase.INTRO_OVERVIEW} and self.stages:
                playlist_index = self.stages[0].map_index
            else:
                playlist_index = self.current_display_index
            if playlist_index is None:
                playlist_index = max(0, min(self.playlist_index - 1, len(self.playlist_lines) - 1))
            if 0 <= playlist_index < len(self.playlist_lines) and not self.playlist_lines[playlist_index].startswith("#"):
                media_index = playlist_index

        line_text = self.playlist_lines[playlist_index] if 0 <= playlist_index < len(self.playlist_lines) else None
        display_snapshot = self._checkpoint_display_snapshot(
            playlist_index,
            media_index,
        )
        return {
            "version": SLIDESHOW_CHECKPOINT_VERSION,
            "completed": False,
            "control_file": str(control_file),
            "control_file_identity": control_identity,
            "playlist_index": playlist_index,
            "line_text": line_text,
            "mode": "time-lapse" if self.time_lapse_active else "standard",
            "style": (
                "TIME_LAPSE"
                if self.time_lapse_active
                else ("RANDOM" if self.random_transition_mode else self.active_transition.value)
            ),
            "stage_index": getattr(self, "current_stage_index", None),
            "member_internal_id": (getattr(self, "current_track_metadata", None) or {}).get("active_member_id"),
            "block_map_index": (self.stages[self.current_stage_index].map_index
                if isinstance(getattr(self, "current_stage_index", None), int)
                and 0 <= self.current_stage_index < len(self.stages) else None),
            "phase": (
                PlaybackPhase.STAGE_MAP.value
                if getattr(self, "current_phase", None)
                in {PlaybackPhase.INTRO_INFO, PlaybackPhase.INTRO_OVERVIEW}
                else (
                    self.current_phase.value
                    if getattr(self, "current_phase", None) is not None
                    else None
                )
            ),
            "stage_media_position": getattr(
                self,
                "current_stage_media_position",
                None,
            ),
            "time_lapse_progress": progress,
            "media_index": media_index,
            "stopped_at": datetime.now().astimezone().isoformat(),
            "display": display_snapshot,
            "audio": (
                self.music_controller.resume_state_snapshot()
                if hasattr(
                    getattr(self, "music_controller", None),
                    "resume_state_snapshot",
                )
                else None
            ),
            "narration": (
                self.narration_controller.resume_state_snapshot()
                if hasattr(
                    getattr(self, "narration_controller", None),
                    "resume_state_snapshot",
                )
                else None
            ),
            "control": self._control_state_snapshot(),
        }

    def _publish_live_state(self) -> None:
        """Publish row/phase changes for a synchronized open control editor."""
        if self.config.state_file is None or not self.running:
            return
        payload = self._resume_state_payload()
        row_index = payload.get("media_index")
        if not isinstance(row_index, int):
            row_index = payload.get("playlist_index")
        phase = payload.get("phase")
        signature = (
            row_index,
            phase,
            payload.get("stage_index"),
            payload.get("style"),
        )
        if signature == self.live_state_signature:
            return
        self.live_state_signature = signature
        self.live_state_sequence += 1
        payload.update(
            {
                "live": True,
                "sequence": self.live_state_sequence,
                "active_row": row_index,
                "active_media": payload.get("media_index"),
                "control_file": str(self.config.inputlist.resolve(strict=False)),
            }
        )
        if self.settings_request_sequence:
            payload.update(
                {
                    "request": "open_settings",
                    "settings_section": "Slide Show",
                    "request_sequence": self.settings_request_sequence,
                }
            )
        try:
            stat = self.config.inputlist.stat()
            payload["control_file_signature"] = {
                "size": int(stat.st_size),
                "mtime_ns": int(stat.st_mtime_ns),
            }
            write_json_atomic(self.config.state_file, payload)
        except Exception as exc:
            debug_exception(self.config, "write live slideshow state", exc)

    def _publish_settings_request(self) -> None:
        """Ask the parent myCamino GUI to open its Slide Show settings."""
        if self.config.state_file is None:
            self._show_temporary_status_overlay(
                "Slide Show settings are available in the myCamino window",
                3.0,
            )
            return
        self.settings_display_snapshot = {
            "map_window": getattr(self, "map_window", None) is not None,
            "fullscreen": bool(getattr(self, "fullscreen_active", False)),
            "fullscreen_roles": set(
                getattr(self, "fullscreen_window_roles", set())
            ),
            "screen_swap": bool(getattr(self, "screen_swap", False)),
        }
        self.settings_request_sequence += 1
        self.live_state_sequence += 1
        payload = self._resume_state_payload()
        payload.update(
            {
                "live": True,
                "sequence": self.live_state_sequence,
                "request": "open_settings",
                "settings_section": "Slide Show",
                "request_sequence": self.settings_request_sequence,
                "control_file": str(self.config.inputlist.resolve(strict=False)),
            }
        )
        try:
            write_json_atomic(self.config.state_file, payload)
            self._show_temporary_status_overlay("Opening Slide Show settings", 2.0)
        except Exception as exc:
            debug_exception(self.config, "request Slide Show settings", exc)

    def _restore_display_after_settings(self) -> None:
        """Return both slideshow windows to their pre-Settings presentation."""
        snapshot = self.settings_display_snapshot or {}
        self.settings_display_snapshot = None
        wants_map_window = bool(snapshot.get("map_window", self.map_window is not None))
        if wants_map_window and self.map_window is None and not self.config.join_windows:
            self._create_separate_map_window()
        self.screen_swap = bool(snapshot.get("screen_swap", self.screen_swap))

        windows = (
            ("photo", self.photo_window),
            ("map", self.map_window),
        )
        for _role, window in windows:
            if window is not None:
                window.orderFrontRegardless()
        if self.photo_window is not None:
            self.photo_window.makeKeyAndOrderFront_(None)
        self.app.activateIgnoringOtherApps_(True)

        if bool(snapshot.get("fullscreen", self.fullscreen_active)):
            expected_roles = set(snapshot.get("fullscreen_roles") or ())
            if not expected_roles:
                expected_roles.add("photo")
                if self.map_window is not None and len(self._available_screens()) > 1:
                    expected_roles.add("map")
            for index, (role, window) in enumerate(windows):
                if window is None or role not in expected_roles:
                    continue
                if role not in self.fullscreen_window_roles:
                    self.schedule_callback(
                        0.10 + 0.20 * index,
                        lambda current_window=window: current_window.toggleFullScreen_(None),
                    )

        self.schedule_callback(0.12, self._refresh_header_layouts)
        if self.map_window is not None:
            self.schedule_callback(0.35, self._refresh_separate_map_window_content)

    def _apply_runtime_settings(self, values: dict, *, restore_display: bool = False) -> None:
        """Apply supported Adventure settings without restarting playback."""
        simple_values = {
            "slideshow.header_mode": ("header_mode", str),
            "slideshow.map_header_enabled": ("map_header_enabled", bool),
            "slideshow.clock": ("clock", bool),
            "slideshow.speedometer": ("speedometer", normalize_speedometer_mode),
            "slideshow.weather": ("weather", bool),
            "slideshow.weather_condition_icon": ("weather_condition_icon", bool),
            "slideshow.weather_primary": ("weather_primary", str),
            "slideshow.weather_secondary": ("weather_secondary", str),
            "slideshow.header_stage_name": ("header_stage_name", bool),
            "slideshow.header_stage_name_style": ("header_stage_name_style", str),
            "slideshow.header_stage_statistics_style": ("header_stage_statistics_style", str),
            "slideshow.header_location_style": ("header_location_style", str),
            "slideshow.header_track_details": ("header_track_details", bool),
            "slideshow.header_place_name": ("header_place_name", bool),
            "slideshow.header_track_stats": ("header_track_stats", bool),
            "slideshow.header_background": ("header_background", str),
            "slideshow.font_size": ("font_size", int),
            "slideshow.font_family": ("font_family", str),
            "slideshow.font_style": ("font_style", str),
            "slideshow.marker_radius": ("dot_size", int),
            "slideshow.arrow_scale": ("arrow_length", float),
            "slideshow.dual_screen_route_tracking": (
                "dual_screen_route_tracking",
                bool,
            ),
            "slideshow.transition_duration_ms": ("transition_duration_ms", int),
            "slideshow.collage_max_images": ("collage_max_images", int),
            "timelapse.stage_duration_seconds": ("time_lapse_duration", float),
            "timelapse.media_min_fraction": ("time_lapse_media_min_fraction", float),
            "timelapse.adaptive_media_overlap": ("time_lapse_adaptive_media_overlap", bool),
            "timelapse.marker_style": ("time_lapse_marker", str),
            "timelapse.marker_source": ("time_lapse_marker_source", str),
            "timelapse.overview_as_media": ("time_lapse_overview_as_media", bool),
            "timelapse.overview_on_stage_map_dual": ("time_lapse_overview_on_stage_map_dual", bool),
            "trackmaps.gpx_overlay": ("gpx_overlay_mode", str),
            "trackmaps.route_width": ("route_width", float),
            "trackmaps.font_factor": ("map_header_font_factor", float),
            "trackmaps.track_title": ("track_title_mode", str),
            "slideshow.remove_name_prefix": ("track_name_prefix", str),
            "slideshow.title_number": ("title_number", str),
            "slideshow.title_number_format": ("title_number_format", str),
            "slideshow.include_hidden_tracks": ("include_hidden_tracks", bool),
        }
        for key, (attribute, converter) in simple_values.items():
            if key in values:
                converted = converter(values[key])
                if attribute == "header_background":
                    converted = "black" if converted == "reserved" else converted
                    if converted not in {"off", "transparent", "black"}:
                        continue
                if attribute == "header_mode":
                    converted = normalize_header_mode(converted)
                if attribute == "track_title_mode" and converted not in {
                    "endpoint_places",
                    "track_name",
                }:
                    continue
                object.__setattr__(self.config, attribute, converted)

        if "slideshow.header_mode" in values:
            self.header_mode = normalize_header_mode(values["slideshow.header_mode"])
            self.header_visible = self.header_mode != "off"

        if "slideshow.dual_screen_route_tracking" in values:
            self.dual_screen_route_tracking_enabled = bool(
                values["slideshow.dual_screen_route_tracking"]
            )

        if any(key in values for key in ("slideshow.font_size", "slideshow.font_family", "slideshow.font_style")):
            self.default_caption_font = CaptionFontState(
                float(self.config.font_size),
                str(self.config.font_style),
                str(self.config.font_family),
            )
            self.caption_by_row, self.font_state_by_row = build_caption_plan(
                self.playlist_lines,
                self.default_caption_font,
            )

        color_values = {
            "slideshow.background_color": "background_color",
            "slideshow.font_color": "font_color",
            "slideshow.header_shadow_color": "header_shadow_color",
            "slideshow.marker_color": "dot_color",
            "trackmaps.route_color": "route_color",
        }
        type_colors = dict(getattr(self.config, "track_type_colors", TYPE_COLORS.items()))
        for kind in TYPE_COLORS:
            key = f"track_types.{kind}_color"
            if key in values:
                type_colors[kind] = values[key]
        object.__setattr__(self.config, "track_type_colors", tuple(type_colors.items()))
        for key, attribute in color_values.items():
            if key in values:
                try:
                    object.__setattr__(
                        self.config,
                        attribute,
                        parse_color_option(values[key], key),
                    )
                except ValueError:
                    continue

        if "slideshow.media_duration_seconds" in values:
            object.__setattr__(
                self.config,
                "duration",
                max(0.1, float(values["slideshow.media_duration_seconds"])),
            )
        if "slideshow.collage_size_range" in values:
            try:
                collage_min, collage_max = parse_percentage_range_option(
                    str(values["slideshow.collage_size_range"])
                )
                object.__setattr__(self.config, "collage_size_min", collage_min)
                object.__setattr__(self.config, "collage_size_max", collage_max)
            except ValueError:
                pass
        if "slideshow.transition" in values:
            try:
                self._select_playback_style(
                    str(values["slideshow.transition"]).upper(),
                    show_status=False,
                )
            except (ControlSyntaxError, ValueError):
                pass

        for presenter in (self.photo_presenter, self.map_presenter):
            if presenter is None:
                continue
            presenter.background_color = self.config.background_color
            presenter.transition_duration_ms = self.config.transition_duration_ms
            presenter.collage_size_min = self.config.collage_size_min
            presenter.collage_size_max = self.config.collage_size_max
            presenter.collage_max_images = self.config.collage_max_images
            presenter.host_view.layer().setBackgroundColor_(
                background_cgcolor(self.config.background_color)
            )
        self._refresh_photo_overlays()
        self._show_temporary_status_overlay("Settings applied", 2.0)
        if restore_display:
            self._restore_display_after_settings()

    def _restart_current_display(self) -> None:
        """Rebuild the active control row without starting a second player."""
        payload = self._resume_state_payload()
        row_index = payload.get("media_index")
        if not isinstance(row_index, int):
            row_index = payload.get("playlist_index")
        if isinstance(row_index, int) and 0 <= row_index < len(self.playlist_lines):
            self._jump_to_playlist_row(row_index)
            self._show_temporary_status_overlay("Restarted at current position", 2.0)
        else:
            self._show_temporary_status_overlay("Current position is not available", 2.0)
        self._restore_display_after_settings()

    def _poll_external_commands(self) -> None:
        """Consume editor-to-player commands without sharing the live-state file."""
        self.command_poll_handle = None
        if not self.running or self.config.command_file is None:
            return
        try:
            with self.config.command_file.open("r", encoding="utf-8") as handle:
                payload = json.load(handle)
            command = external_jump_command_row(
                payload,
                self.config.inputlist,
                self.last_command_sequence,
                len(self.playlist_lines),
            )
            if command is not None:
                self.last_command_sequence, row_index = command
                self._jump_to_playlist_row(row_index)
            else:
                settings_command = external_settings_command(
                    payload,
                    self.last_command_sequence,
                )
                if settings_command is not None:
                    self.last_command_sequence, values, restore_display = settings_command
                    self._apply_runtime_settings(
                        values,
                        restore_display=restore_display,
                    )
                else:
                    restart_sequence = external_restart_command(
                        payload,
                        self.last_command_sequence,
                    )
                    if restart_sequence is not None:
                        self.last_command_sequence = restart_sequence
                        self._restart_current_display()
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass
        if self.running:
            self.command_poll_handle = self.schedule_callback(
                0.15,
                self._poll_external_commands,
            )

    def _write_resume_state(self) -> None:
        if self.config.state_file is None:
            return
        try:
            write_json_atomic(self.config.state_file, self._resume_state_payload())
        except Exception as exc:
            debug_exception(self.config, "write resume state", exc)

    def quit(self) -> None:
        if not self.running:
            return
        debug_print(self.config, "Quitting application")
        self.running = False
        self.stage_navigation_generation += 1
        self._cancel_stage_navigation_handles()
        self._write_resume_state()
        self.music_controller.dispose()
        self.narration_controller.dispose()
        for handle in self.narration_video_gain_handles:
            handle.cancel()
        self.narration_video_gain_handles = []
        if self.active_callback is not None:
            self.active_callback.cancel()
            self.active_callback = None
        if self.memory_watchdog_handle is not None:
            self.memory_watchdog_handle.cancel()
            self.memory_watchdog_handle = None
        if self.command_poll_handle is not None:
            self.command_poll_handle.cancel()
            self.command_poll_handle = None
        for handle in list(self.timer_handles.values()):
            handle.cancel()
        self.timer_handles.clear()
        if self.photo_presenter is not None:
            self.photo_presenter.cancel_pending(detach_video=False)
        if self.map_presenter is not None:
            self.map_presenter.cancel_pending(detach_video=False)
        if getattr(self, "event_monitor", None) is not None:
            NSEvent.removeMonitor_(self.event_monitor)
            self.event_monitor = None
        if getattr(self, "event_monitor_up", None) is not None:
            NSEvent.removeMonitor_(self.event_monitor_up)
            self.event_monitor_up = None
        if self.photo_presenter is not None:
            self.photo_presenter.dispose()
        if self.map_presenter is not None:
            self.map_presenter.dispose()
        parked = self.parked_map_resource
        if parked is not None:
            parked_presenter = parked.get("presenter")
            if parked_presenter is not None:
                parked_presenter.dispose()
            parked_window = parked.get("window")
            if parked_window is not None:
                try:
                    parked_window.setDelegate_(None)
                    parked_window.orderOut_(None)
                    parked_window.close()
                except Exception:
                    pass
            self.parked_map_resource = None
        for window_name in ("photo_window", "map_window"):
            window = getattr(self, window_name, None)
            if window is not None:
                try:
                    window.setDelegate_(None)
                    window.orderOut_(None)
                    window.close()
                except Exception:
                    pass
                setattr(self, window_name, None)
        self.photo_presenter = None
        self.map_presenter = None
        self.window_delegates.clear()
        self.role_targets.clear()
        self.stage_presentation_cache.clear()
        self.current_state = None
        self.current_display_index = None
        self.pending_display_index = None
        self.active_photo_presenter = None
        if self.on_quit is not None and not self._quit_notified:
            self._quit_notified = True
            try:
                self.on_quit(self)
            except Exception as exc:
                debug_exception(self.config, "on_quit", exc)
        if self.owns_run_loop:
            os._exit(0)


def run_with_options(
    photodir: str | Path,
    *,
    inputlist: str | Path | None = None,
    run_loop: bool = True,
    **options,
) -> GPSTrackShowApp:
    """Start the slideshow from Python and return the retained app controller."""
    if not APPKIT_AVAILABLE:
        raise RuntimeError(
            "PyObjC Cocoa bindings are required. Install them with: python3 -m pip install pyobjc-framework-Cocoa"
        )
    on_quit = options.pop("on_quit", None)
    config = config_from_options(photodir, inputlist=inputlist, **options)
    app = GPSTrackShowApp(config)
    app.on_quit = on_quit
    app.start(run_loop=run_loop)
    return app


def main(argv: Optional[list[str]] = None) -> int:
    """Run the slideshow CLI."""
    if not external_runtime_tool_allowed("ps"):
        from security_scoped_access import activate_helper_project_access

        if not activate_helper_project_access():
            print(
                "Error: the slideshow could not obtain access to the Adventure folder.",
                file=sys.stderr,
            )
            return 2
    args = sys.argv[1:] if argv is None else argv
    config = parse_args(args)
    if not APPKIT_AVAILABLE:
        print(
            "Error: PyObjC Cocoa bindings are required. "
            "Install them with: python3 -m pip install pyobjc-framework-Cocoa",
            file=sys.stderr,
        )
        return 2
    app = GPSTrackShowApp(config)
    app.start(run_loop=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
