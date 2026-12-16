#!/usr/bin/env python3
"""Typed project parameter registry shared by the myCamino applications."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable
from track_types import TRACK_TYPES
from report_language import REPORT_LANGUAGES

from gpx_processing import (
    DEFAULT_RUNNING_SPEED_WINDOW_DISTANCE_M,
    DEFAULT_STATIONARY_SPEED_THRESHOLD_KMH,
)


PARAMETER_SCHEMA_VERSION = 30
DIARY_EXPORT_SECTION = "Diary Export"
PARAMETER_SIGNATURE_ALIASES = {
    "maps.provider": "maps.output_provider",
}


@dataclass(frozen=True)
class ParameterSpec:
    key: str
    section: str
    label: str
    default: Any
    value_type: str
    help_text: str
    minimum: float | None = None
    maximum: float | None = None
    choices: tuple[tuple[str, str], ...] = ()
    advanced: bool = False
    unit: str = ""
    subsection: str = ""
    hidden: bool = False


def _choice(*items: tuple[str, str]) -> tuple[tuple[str, str], ...]:
    return items


PARAMETER_SPECS = (
    ParameterSpec("adventure.autosave_interval_seconds", "Adventure", "Autosave interval", 60.0, "float", "Save changed Adventure files at this fixed interval. Immediate Save, slideshow launch, project switching, and quitting still save at once.", 15.0, 600.0, unit="s"),
    ParameterSpec("slideshow.media_duration_seconds", "Slide Show", "Media duration", 3.0, "float", "Minimum display time for a photo in automatic playback.", 0.1, 3600.0, unit="s"),
    ParameterSpec("slideshow.transition", "Slide Show", "Initial style", "time_lapse", "choice", "Initial playback style. Use t/T during playback to cycle through all styles.", choices=_choice(("time_lapse", "Time-Lapse"), ("blend", "Blend"), ("fade", "Fade"), ("switch", "Switch"), ("expand", "Expand"), ("collage", "Collage"), ("quad", "Quad"), ("random", "Random"))),
    ParameterSpec("slideshow.transition_duration_ms", "Slide Show", "Transition duration", 700, "int", "Duration of animated image transitions.", 0, 10000, advanced=True, unit="ms"),
    ParameterSpec("slideshow.background_color", "Slide Show", "Background color", "#000000", "color", "Color behind maps and media."),
    ParameterSpec("slideshow.marker_color", "Slide Show", "Marker color", "#FF0000", "color", "Color of the moving GPS marker."),
    ParameterSpec("slideshow.marker_radius", "Slide Show", "Marker radius", 6, "int", "Radius of the GPS marker.", 1, 100, unit="px"),
    ParameterSpec("slideshow.arrow_scale", "Slide Show", "Arrow scale", 1.0, "float", "Scale factor for the direction arrow; zero hides it.", 0.0, 10.0),
    ParameterSpec("slideshow.font_color", "Slide Show", "Font color", "#FFFFFF", "color", "Color used for header text, clock marks and hands, time, and date.", subsection="Header"),
    ParameterSpec("slideshow.header_shadow_color", "Slide Show", "Shadow color", "#000000", "color", "Color used for header text, clock, time, and date shadows.", subsection="Header"),
    ParameterSpec("slideshow.font_size", "Slide Show", "Font size", 30, "int", "Base header font size.", 8, 200, unit="pt", subsection="Header"),
    ParameterSpec("slideshow.font_family", "Slide Show", "Font family", "System", "str", "Font family used for automatic headers and #CAPTION text.", subsection="Header"),
    ParameterSpec("slideshow.font_style", "Slide Show", "Font style", "bold", "choice", "Default style used for automatic headers and #CAPTION text.", choices=_choice(("regular", "Regular"), ("bold", "Bold"), ("italic", "Italic"), ("bold-italic", "Bold Italic")), subsection="Header"),
    ParameterSpec("slideshow.header_mode", "Slide Show", "Initial presentation header", "full", "choice", "Initial header style for the logical media display. Press c during playback to cycle Full, Off, and Simple for the current session.", choices=_choice(("full", "Full"), ("simple", "Simple"), ("off", "Off")), subsection="Header"),
    ParameterSpec("slideshow.header_stage_name_style", "Slide Show", "Stage name style", "bold", "choice", "Style of the fixed first central header row.", choices=_choice(("regular", "Normal"), ("bold", "Bold"), ("italic", "Italic"), ("bold-italic", "Bold Italic")), subsection="Header"),
    ParameterSpec("slideshow.header_stage_statistics_style", "Slide Show", "Stage statistics style", "italic", "choice", "Style of the fixed second central header row.", choices=_choice(("regular", "Normal"), ("bold", "Bold"), ("italic", "Italic"), ("bold-italic", "Bold Italic")), subsection="Header"),
    ParameterSpec("slideshow.header_location_style", "Slide Show", "Location style", "regular", "choice", "Style of the fixed third central header row.", choices=_choice(("regular", "Normal"), ("bold", "Bold"), ("italic", "Italic"), ("bold-italic", "Bold Italic")), subsection="Header"),
    ParameterSpec("slideshow.map_header_enabled", "Slide Show", "Show header on map display", True, "bool", "Keep the full configured header on the logical map display, independently of the c key.", subsection="Header"),
    ParameterSpec("slideshow.clock", "Slide Show", "Clock", True, "bool", "Show the analog clock at the left of the slide-show header when timing is available.", subsection="Header"),
    ParameterSpec("slideshow.header_stage_name", "Slide Show", "Stage name", True, "bool", "Show the stage name as the first available line in the middle of the header.", subsection="Header"),
    ParameterSpec("slideshow.header_track_details", "Slide Show", "Track length & duration", True, "bool", "Show the stage track length and duration as the next available header line.", subsection="Header"),
    ParameterSpec("slideshow.header_place_name", "Slide Show", "Place name", True, "bool", "Show the current reverse-geocoded place as the next available header line.", subsection="Header"),
    ParameterSpec("slideshow.header_track_stats", "Slide Show", "Track statistics", True, "bool", "Show total distance, stage distance, and elevation at the right of the header when available.", subsection="Header"),
    ParameterSpec("slideshow.header_background", "Slide Show", "Header layout", "black", "choice", "Use one layout for photos, Time-Lapse maps, and overview maps. No box and Semi-transparent remain full-frame; Header area fits content below an opaque band in the selected background color.", choices=_choice(("off", "No box"), ("transparent", "Semi-transparent overlay"), ("black", "Header area (background color)")), subsection="Header"),
    ParameterSpec("slideshow.elevation_profile", "Slide Show", "Show elevation profile", True, "bool", "Show the cached min/max elevation profile at each GPX stage. With a separate map window it remains visible there and marks current route and media positions."),
    ParameterSpec("slideshow.dual_screen_route_tracking", "Slide Show", "GPS route tracking", True, "bool", "During Standard playback with a separate map window, follow the recorded GPS route on the Time-Lapse map while media use the selected transition on the other display."),
    ParameterSpec("slideshow.fullscreen", "Slide Show", "Fullscreen", "auto", "choice", "Choose automatic, always-on, or windowed startup.", choices=_choice(("auto", "Auto"), ("on", "On"), ("off", "Off"))),
    ParameterSpec("slideshow.window_mode", "Slide Show", "Window mode", "auto", "choice", "Automatic uses one window on one screen and a separate overview window when multiple screens are available.", choices=_choice(("auto", "Automatic"), ("single", "Single window"), ("multiple", "Separate overview window"))),
    ParameterSpec("slideshow.track_map_before_media", "Slide Show", "Track map before each medium", False, "bool", "In single-window Standard playback, briefly show the marked track map before every photo or video. The stage map is always shown once at the beginning of its stage."),
    ParameterSpec("slideshow.join_windows", "Slide Show", "Join windows", False, "bool", "Place photo and map roles side-by-side in one window."),
    ParameterSpec("slideshow.display_swap", "Slide Show", "Swap displays", False, "bool", "Swap the initial photo and map display assignment."),
    ParameterSpec("slideshow.end_behavior", "Slide Show", "At end", "loop_forever", "choice", "Show a black final slide, replay the complete show once, or loop forever. Every replay starts with the title slide.", choices=_choice(("black", "Black final slide"), ("loop_once", "Loop once"), ("loop_forever", "Loop forever"))),
    ParameterSpec("slideshow.manual_start", "Slide Show", "Start manually", False, "bool", "Start in manual rather than automatic playback mode."),
    ParameterSpec("slideshow.collage_size_range", "Slide Show", "Collage size range", "33-66", "range", "Minimum and maximum collage image size in percent, for example 33-66.", unit="%"),
    ParameterSpec("slideshow.collage_max_images", "Slide Show", "Maximum collage images", 9, "int", "Clear the collage after this many images.", 1, 100),

    ParameterSpec("audio.enabled", "Audio", "Audio playback", False, "bool", "Enable background music and narration for this Adventure."),
    ParameterSpec("audio.crossfade_seconds", "Audio", "Crossfade duration", 2.0, "float", "Fade duration for normal music changes, marker jumps, pause, and resume.", 0.0, 30.0, unit="s"),
    ParameterSpec("audio.music_volume_percent", "Audio", "Music volume", 65.0, "float", "Maximum internal background-music level. Device volume remains authoritative.", 0.0, 100.0, unit="%"),
    ParameterSpec("audio.video_volume_percent", "Audio", "Video volume", 100.0, "float", "Playback level for the sound contained in videos.", 0.0, 100.0, unit="%"),
    ParameterSpec("audio.narration_volume_percent", "Audio", "Narration volume", 100.0, "float", "Maximum internal narrator level.", 0.0, 100.0, unit="%"),
    ParameterSpec("audio.narration_music_behavior", "Audio", "Music during narration", "reduce", "choice", "Keep music unchanged, reduce it, or fade it out and pause while narration speaks.", choices=_choice(("parallel", "Parallel"), ("reduce", "Reduce music"), ("pause", "Fade out and pause"))),
    ParameterSpec("audio.narration_music_reduction_percent", "Audio", "Reduced music level", 25.0, "float", "Percentage of the current music level retained during narration.", 0.0, 100.0, unit="%"),
    ParameterSpec("audio.narration_video_reduction_percent", "Audio", "Reduced video level", 25.0, "float", "Percentage of video sound retained while narration speaks.", 0.0, 100.0, unit="%"),
    ParameterSpec("audio.narration_transition_seconds", "Audio", "Narration transition", 0.25, "float", "Fade duration when narrator recordings start or replace one another.", 0.0, 5.0, unit="s"),
    ParameterSpec("audio.use_normalized_videos", "Audio", "Use normalized video audio", True, "bool", "Prefer current prepared video copies with normalized audio during playback."),
    ParameterSpec("audio.video_normalization_target_lufs", "Audio", "Video normalization target", -16.0, "float", "Target integrated loudness for prepared video audio.", -40.0, -5.0, unit="LUFS"),
    ParameterSpec("audio.video_normalization_max_boost_db", "Audio", "Maximum video boost", 12.0, "float", "Maximum gain applied to a quiet video during normalization.", 0.0, 30.0, unit="dB"),
    ParameterSpec("audio.video_normalization_true_peak_db", "Audio", "Maximum true peak", -1.5, "float", "True-peak ceiling used while preparing normalized video audio.", -10.0, 0.0, unit="dBTP"),

    ParameterSpec("timelapse.stage_duration_seconds", "Slide Show", "Stage duration", 30.0, "float", "Active arrow-motion duration for one consecutive stage block. Returning to a Stage later starts another block with the same duration.", 1.0, 3600.0, unit="s", subsection="Time-Lapse"),
    ParameterSpec("timelapse.media_min_fraction", "Slide Show", "Preferred media minimum", 0.5, "fraction", "Preferred minimum framed-media size; track-free space can allow larger media.", 0.01, 1.0, unit="%", subsection="Time-Lapse"),
    ParameterSpec("timelapse.adaptive_media_overlap", "Slide Show", "Automatically enlarge small Time-Lapse media", True, "bool", "Allow a photo or video to overlap the route at 48-60% size when track-clear placement would be smaller than 45%.", subsection="Time-Lapse"),
    ParameterSpec("timelapse.overview_as_media", "Slide Show", "Overview inside track map", True, "bool", "In single-window mode, show the overview as a framed medium over the stage map. Disable this to show it full-screen before the stage.", subsection="Time-Lapse"),
    ParameterSpec("timelapse.overview_on_stage_map_dual", "Slide Show", "Overview inset with second display", True, "bool", "Also show the overview as the first Stage Map inset when a separate overview display is active.", subsection="Time-Lapse"),
    ParameterSpec("timelapse.marker_style", "Slide Show", "Moving marker", "pilgrim", "choice", "Choose the moving symbol shown at the current track position.", choices=_choice(("pilgrim", "Walking pilgrim"), ("bike", "Bicycle"), ("car", "Car"), ("plane", "Airplane"), ("arrow", "Arrow")), subsection="Time-Lapse"),
    ParameterSpec("timelapse.marker_source", "Slide Show", "Marker source", "track_type", "choice", "Use the track type, or override all tracks with the existing moving-marker choice.", choices=(("track_type", "Track Type"), ("global", "Global Override")), subsection="Time-Lapse"),
    ParameterSpec("slideshow.speedometer", "Slide Show", "Show speedometer", "timelapse", "choice", "Show recorded running speed in all playback styles, never, or only in Time-Lapse (default). Requires available timing data and a Full header.", choices=_choice(("on", "On"), ("off", "Off"), ("timelapse", "Time-Lapse Only")), subsection="Time-Lapse"),

    ParameterSpec("slideshow.weather", "Slide Show", "Show historical weather", True, "bool", "Show stored historical weather beside the speedometer while media timing is available.", subsection="Header"),
    ParameterSpec("slideshow.weather_condition_icon", "Slide Show", "Weather condition icon", True, "bool", "Show a compact condition icon derived from the stored WMO weather code.", subsection="Header"),
    ParameterSpec("slideshow.weather_primary", "Slide Show", "Primary weather value", "temperature", "choice", "Primary historical-weather value shown in the header.", choices=_choice(("temperature", "Temperature"), ("wind", "Wind"), ("precipitation", "Precipitation"), ("humidity", "Humidity"), ("pressure", "Pressure"), ("cloud_cover", "Cloud cover"), ("none", "None")), subsection="Header"),
    ParameterSpec("slideshow.weather_secondary", "Slide Show", "Secondary weather value", "none", "choice", "Optional second historical-weather value shown when space permits.", choices=_choice(("none", "None"), ("temperature", "Temperature"), ("wind", "Wind"), ("precipitation", "Precipitation"), ("humidity", "Humidity"), ("pressure", "Pressure"), ("cloud_cover", "Cloud cover")), subsection="Header"),

    ParameterSpec("trackmaps.ordering", "Map Generation", "Track ordering", "track_number", "choice", "Order the batch map/table listing by recording date or Sort Order. New slideshow control files always follow the current Track Table order; this does not reorder playback.", choices=_choice(("date", "Date"), ("track_number", "Sort Order"))),
    ParameterSpec("trackmaps.route_source", "Map Generation", "Journey source", "automatic", "choice", "Use GPX tracks when available, require GPX tracks, or build date stages from media locations.", choices=_choice(("automatic", "Automatic"), ("gpx", "GPX tracks"), ("media", "Media locations"))),
    ParameterSpec("trackmaps.gpx_overlay", "Map Generation", "GPX route display", "line", "choice", "Draw the measured GPX route dynamically or hide it.", choices=_choice(("line", "Line"), ("hidden", "Hidden"))),
    ParameterSpec("trackmaps.media_overlay", "Map Generation", "Media route display", "dots", "choice", "Show measured photo positions as dots, connect them by an estimated line, or hide them.", choices=_choice(("dots", "Photo dots"), ("interpolated", "Interpolated line"), ("hidden", "Hidden"))),
    ParameterSpec("trackmaps.dynamic_header", "Map Generation", "Show map header", True, "bool", "Draw map titles and dates dynamically so their appearance can be changed without rebuilding the basemap."),
    ParameterSpec("trackmaps.track_title", "Slide Show", "Track title", "endpoint_places", "choice", "Choose the first GPX-stage header line: reverse-geocoded start and destination places, with the GPX track name as fallback, or always the original GPX track name.", choices=_choice(("endpoint_places", "Start - destination"), ("track_name", "GPX track name")), subsection="Header"),
    ParameterSpec("slideshow.remove_name_prefix", "Slide Show", "Remove track name prefix", "", "text", "Remove this exact leading text from displayed GPX track names, including the name fallback for endpoint titles. Does not change place names, tracks, or map files.", subsection="Header"),
    ParameterSpec("slideshow.title_number", "Slide Show", "Title number", "stage", "choice", "Prefix the active track title with its Stage Number or stable Track ID. Display only; filenames and identities never change.", choices=_choice(("none", "None"), ("stage", "Stage Number"), ("track", "Track ID")), subsection="Header"),
    ParameterSpec("slideshow.title_number_format", "Slide Show", "Number format", "period", "choice", "Use 7. TITLE / 7b. TITLE or #7 TITLE / #7b TITLE, without leading zeros.", choices=_choice(("period", "Number with period"), ("hash", "Hash prefix")), subsection="Header"),
    ParameterSpec("slideshow.include_hidden_tracks", "Slide Show", "Include hidden tracks in slideshow", False, "bool", "Include hidden tracks and their associated media when starting generated-stage playback. Hidden routes remain gray and never contribute to stage statistics. Takes effect on the next Start; legacy authored control files retain their existing behavior."),
    ParameterSpec("trackmaps.image_size", "Map Generation", "Image size", "1920x1080", "image_size", "Output map dimensions in pixels."),
    ParameterSpec("trackmaps.zoom", "Map Generation", "Map zoom", 16, "int", "Requested basemap zoom level.", 0, 22),
    ParameterSpec("trackmaps.route_width", "Map Generation", "Route width", 4.0, "float", "Width of the plotted route line.", 0.1, 50.0),
    ParameterSpec("trackmaps.route_color", "Map Generation", "Route color", "#0000FF", "color", "General route fallback. GPX route, profile and symbol colors are configured under Track Types."),
    ParameterSpec("trackmaps.endpoint_color", "Map Generation", "Endpoint color", "#FFFFFF", "color", "Color of start/end point dots."),
    ParameterSpec("trackmaps.endpoint_size", "Map Generation", "Endpoint size", 0.0, "float", "Size of start/end dots; zero hides them.", 0.0, 500.0),
    ParameterSpec("trackmaps.media_point_color", "Map Generation", "Media point color", "#0066FF", "color", "Color used for media-derived location dots and estimated routes."),
    ParameterSpec("trackmaps.background_color", "Map Generation", "Background color", "#000000", "color", "Background outside the map axes."),
    ParameterSpec("trackmaps.title_color", "Map Generation", "Title color", "#FFFFFF", "color", "Track map title and subtitle color."),
    ParameterSpec("trackmaps.font_factor", "Map Generation", "Font factor", 2.2, "float", "Multiplier for automatically selected map label sizes.", 0.1, 10.0),
    ParameterSpec("trackmaps.overview_labels", "Map Generation", "Overview labels", "automatic", "choice", "Shared by generated and PDF overviews. Automatic shows labels only when their total width is at most 70% of the displayed route length.", choices=_choice(("none", "None"), ("default", "Track, date, length"), ("automatic", "Automatic"))),
    # Preserve the old asset-naming input without exposing it as a display control.
    ParameterSpec("trackmaps.remove_name_prefix", "Map Generation", "Legacy name prefix", "", "text", "Retained for existing asset names and processing signatures.", hidden=True),
    ParameterSpec("trackmaps.edge_margin_fraction", "Map Generation", "Time-Lapse edge margin", 0.05, "fraction", "Minimum route distance from the plotting-area edge.", 0.0, 0.49, advanced=True, unit="%"),

    ParameterSpec("gpx.fallback_walking_speed_kmh", "GPX Processing", "Fallback walking speed", 3.5, "float", "Speed used when missing timestamps cannot be anchored.", 0.1, 50.0, unit="km/h"),
    ParameterSpec("gpx.media_timing_max_distance_m", "GPX Processing", "Photo-to-route distance", 100.0, "float", "Maximum distance from an untimed route at which a photo may provide a timestamp anchor.", 1.0, 10000.0, unit="m"),
    ParameterSpec("gpx.horizontal_smoothing_distance_m", "GPX Processing", "Horizontal smoothing", 10.0, "float", "Smooth horizontal GPS coordinates over this route distance before spacing and length calculations. Set to zero to disable.", 0.0, 10000.0, unit="m"),
    ParameterSpec("gpx.minimum_point_spacing_m", "GPX Processing", "Minimum point spacing", 10.0, "float", "Retain processed points at least this far apart. Set to zero to retain every quality-accepted point.", 0.0, 10000.0, unit="m"),
    ParameterSpec("gpx.maximum_accuracy_m", "GPX Processing", "Maximum horizontal error", 10.0, "float", "Reject coordinates whose explicit horizontal uncertainty exceeds this value. Set to zero to disable.", 0.0, 10000.0, unit="m"),
    ParameterSpec("gpx.maximum_vertical_accuracy_m", "GPX Processing", "Maximum vertical error", 20.0, "float", "Ignore elevations whose explicit vertical uncertainty exceeds this value. Set to zero to disable.", 0.0, 10000.0, unit="m"),
    ParameterSpec("gpx.maximum_hdop", "GPX Processing", "Maximum HDOP", 20.0, "float", "Reject coordinates above this horizontal dilution of precision. Set to zero to disable.", 0.0, 10000.0),
    ParameterSpec("gpx.maximum_vdop", "GPX Processing", "Maximum VDOP", 20.0, "float", "Ignore elevations above this vertical dilution of precision. Set to zero to disable.", 0.0, 10000.0),
    ParameterSpec("gpx.running_speed_window_distance_m", "GPX Processing", "Running-speed window", DEFAULT_RUNNING_SPEED_WINDOW_DISTANCE_M, "float", "Calculate each displayed speed over this centered route distance.", 0.0, 10000.0, unit="m"),
    ParameterSpec("gpx.stationary_speed_threshold_kmh", "GPX Processing", "Stationary speed threshold", DEFAULT_STATIONARY_SPEED_THRESHOLD_KMH, "float", "Intervals slower than this are excluded from moving-average speed. Set to zero to include them.", 0.0, 100.0, unit="km/h"),
    ParameterSpec("gpx.editor_autosave_seconds", "GPX Processing", "Editor autosave interval", 300.0, "float", "Interval between GPX Editor recovery saves.", 10.0, 86400.0, unit="s"),
    ParameterSpec("gpx.map_padding_fraction", "GPX Processing", "Map padding", 0.08, "fraction", "Padding around tracks in interactive maps.", 0.0, 1.0, unit="%"),
    ParameterSpec("gpx.overview_zoom", "GPX Processing", "Overview zoom", 8, "int", "Default GPX Editor overview tile zoom.", 0, 22),
    ParameterSpec("gpx.track_zoom", "GPX Processing", "Track zoom", 14, "int", "Default GPX Editor track tile zoom.", 0, 22),
    ParameterSpec("gpx.elevation_smoothing_distance_m", "GPX Processing", "Elevation smoothing", 50.0, "float", "Smooth GPS elevations over this route distance before calculating ascent and descent. Set to zero to use raw point-to-point elevations.", 0.0, 1000.0, unit="m"),
    ParameterSpec("gpx.elevation_headroom_fraction", "GPX Processing", "Elevation headroom", 0.08, "fraction", "Vertical headroom above and below elevation profiles.", 0.0, 1.0, unit="%"),
    ParameterSpec("gpx.maximum_map_tiles", "GPX Processing", "Maximum interactive tiles", 48, "int", "Lower zoom automatically when an interactive map would exceed this tile count.", 1, 1000, advanced=True),

    ParameterSpec("pdf.track_info", DIARY_EXPORT_SECTION, "Track information box", True, "bool", "Show detailed information below each track title."),
    ParameterSpec("pdf.language", DIARY_EXPORT_SECTION, "Report language", "en", "choice", "Default language for PDF and Word reports. The Export window can override it for one report.", choices=REPORT_LANGUAGES),
    ParameterSpec("pdf.remove_name_prefix", DIARY_EXPORT_SECTION, "Remove track name prefix", "", "text", "Default prefix removed from exported track names, map labels, and titles only. The Export window may override it for one report."),
    ParameterSpec("pdf.track_statistics", DIARY_EXPORT_SECTION, "Track statistics", True, "bool", "Include recording time, distances, speeds, elevation statistics, and point count."),
    ParameterSpec("pdf.stage_heading_identity", DIARY_EXPORT_SECTION, "Stage number and name", "both", "choice",
                  "Choose whether the heading above the stage statistics shows the stage-based Track ID, the stage name, both, or neither. Applies to Word and PDF.",
                  choices=_choice(("both", "Both"), ("number", "Stage number only"), ("name", "Name only"), ("none", "Neither")),
                  subsection="Stage Heading"),
    ParameterSpec("pdf.stage_heading_details", DIARY_EXPORT_SECTION, "Date and length", "both", "choice",
                  "Choose whether the heading above the stage statistics shows the recording date, the track length, both, or neither. Applies to Word and PDF.",
                  choices=_choice(("both", "Both"), ("date", "Date only"), ("length", "Length only"), ("none", "Neither")),
                  subsection="Stage Heading"),
    ParameterSpec("pdf.profile_y_start", DIARY_EXPORT_SECTION, "Y-axis start", "minimum", "choice", "Start at the lowest plotted elevation or at zero. Below-sea-level elevations always remain visible.", choices=_choice(("minimum", "Lowest elevation"), ("zero", "Zero")), subsection="Elevation Profile"),
    ParameterSpec("pdf.profile_y_span_mode", DIARY_EXPORT_SECTION, "Y-axis span", "minimum", "choice", "Keep at least the configured span, or choose Maximum to fit the highest plotted elevation exactly.", choices=_choice(("minimum", "Minimum span"), ("maximum", "Maximum")), subsection="Elevation Profile"),
    ParameterSpec("pdf.profile_min_span_m", DIARY_EXPORT_SECTION, "Minimum Y-axis span", 500, "int", "Minimum vertical range of the profile in Minimum span mode. Maximum does not use this value.", 1, 20000, unit="m", subsection="Elevation Profile"),
    ParameterSpec("pdf.checkpoints", DIARY_EXPORT_SECTION, "Timed checkpoints", True, "bool", "Mark checkpoints and breaks on individual track maps and profiles and list their details."),
    ParameterSpec("pdf.checkpoint_weather", DIARY_EXPORT_SECTION, "Checkpoint weather", True, "bool", "Reuse nearby weather. Missing weather may be retrieved when historical weather is enabled and checkpoint retrieval is allowed."),
    ParameterSpec("pdf.checkpoint_places", DIARY_EXPORT_SECTION, "Checkpoint places", True, "bool", "Reuse nearby places, adding street or landmark detail when space permits."),
    ParameterSpec("pdf.retrieve_checkpoint_data", DIARY_EXPORT_SECTION, "Retrieve missing checkpoint information", True, "bool", "Retrieve missing places and weather before rendering, following Locations and Weather consent/settings. Store results only in a separate PDF checkpoint sidecar."),
    ParameterSpec("pdf.checkpoint_reuse_radius_m", DIARY_EXPORT_SECTION, "Checkpoint reuse radius", 1000.0, "float", "Reuse place/weather records within this radius in exported reports. Weather must also be within thirty minutes. Media freshness rules remain unchanged.", 0.0, 100000.0, unit="m"),
    ParameterSpec("pdf.maximum_markers", DIARY_EXPORT_SECTION, "Maximum checkpoint markers", 10, "int", "Includes start and end. Breaks use no more than half the final markers.", 2, 100),
    ParameterSpec("pdf.marker_interval_minutes", DIARY_EXPORT_SECTION, "Preferred checkpoint spacing", 60.0, "float", "Increase spacing automatically when the marker limit is reached.", 1.0, 10080.0, unit="min"),
    ParameterSpec("pdf.break_duration_minutes", DIARY_EXPORT_SECTION, "Minimum break duration", 20.0, "float", "A stationary run must last longer than this duration to count as a break.", 1.0, 10080.0, unit="min"),
    ParameterSpec("pdf.break_radius_m", DIARY_EXPORT_SECTION, "Break radius", 100.0, "float", "Positions must remain within this distance of a break's arrival position.", 1.0, 10000.0, unit="m"),
    ParameterSpec("pdf.document_dpi", DIARY_EXPORT_SECTION, "Document DPI", 200, "int", "Rendering resolution for PDF pages and Word map and profile images.", 72, 1200),
    ParameterSpec("pdf.map_dpi", DIARY_EXPORT_SECTION, "Embedded map DPI", 600, "int", "Pixel density used for embedded PDF maps.", 72, 2400),
    ParameterSpec("pdf.overview_zoom", DIARY_EXPORT_SECTION, "Overview zoom", 8, "int", "Detail ceiling for PDF overview maps, automatically raised to at least the PDF track zoom for small areas. The tile limit lowers zoom to fit the exported extent.", 0, 22),
    ParameterSpec("pdf.track_zoom", DIARY_EXPORT_SECTION, "Track zoom", 14, "int", "Tile zoom for PDF track maps.", 0, 22),
    ParameterSpec("pdf.maximum_map_tiles", DIARY_EXPORT_SECTION, "Maximum PDF map tiles", 24, "int", "Maximum tile count for one embedded PDF map.", 1, 1000, advanced=True),

    ParameterSpec("locations.add_place_names", "Locations", "Add place names", True, "bool", "Add readable place names while media metadata is prepared or updated."),
    ParameterSpec("locations.reuse_radius_m", "Locations", "Place-name search radius", 150.0, "float", "GPS positions within this radius reuse the same place name. This reduces map lookups and speeds up place-name extraction.", 0.0, 100000.0, unit="m"),
    ParameterSpec("locations.timeout_seconds", "Locations", "Request timeout", 10.0, "float", "Maximum wait for one Apple reverse-geocoding request.", 1.0, 300.0, advanced=True, unit="s"),
    ParameterSpec("locations.pacing_min_seconds", "Locations", "Minimum request spacing", 1.0, "float", "Minimum delay between reverse-geocoding requests.", 0.0, 60.0, advanced=True, unit="s"),
    ParameterSpec("locations.pacing_max_seconds", "Locations", "Maximum request spacing", 5.0, "float", "Maximum delay between reverse-geocoding requests.", 0.0, 60.0, advanced=True, unit="s"),
    ParameterSpec("locations.show_background_enrichment_progress", "Locations", "Show background enrichment progress", False, "bool", "Show optional place-name and weather work in the Adventure Map progress indicator. Processing details and logs always include it."),

    ParameterSpec("weather.enabled", "Weather", "Add historical weather", False, "bool", "Send media coordinates and exposure times to Open-Meteo and store historical weather in media sidecars."),
    ParameterSpec("weather.access", "Weather", "Open-Meteo access", "free", "choice", "Use the non-commercial free endpoint or a paid customer historical endpoint.", choices=_choice(("free", "Free non-commercial"), ("customer", "Customer API"))),
    ParameterSpec("weather.credential_id", "Weather", "Credential name", "default", "text", "macOS Keychain account name for an Open-Meteo customer API key; the key is never stored in the Adventure."),
    ParameterSpec("weather.timeout_seconds", "Weather", "Request timeout", 20.0, "float", "Maximum wait for one historical-weather request.", 1.0, 300.0, advanced=True, unit="s"),

    ParameterSpec("maps.interactive_provider", "Map Service", "Interactive provider", "osm", "choice", "Choose a provider or inherit the slideshow provider and style.", choices=_choice(("output", "Use slideshow provider and style"), ("osm", "OpenStreetMap (public)"), ("geoapify", "Geoapify"), ("thunderforest", "Thunderforest"), ("stadia", "Stadia Maps"), ("esri", "Esri World Street Map"), ("custom", "Custom XYZ"))),
    ParameterSpec("maps.output_provider", "Map Service", "Slideshow-map provider", "osm", "choice", "Provider for generated slideshow PNGs and reports that inherit this provider.", choices=_choice(("osm", "OpenStreetMap (manual only)"), ("geoapify", "Geoapify (recommended)"), ("thunderforest", "Thunderforest"), ("stadia", "Stadia Maps"), ("esri", "Esri World Street Map"), ("custom", "Custom XYZ"))),
    ParameterSpec("pdf.map_provider", "Map Service", "PDF / Word provider", "output", "choice", "Override the map source for reports, or inherit the slideshow provider and style.", choices=_choice(("output", "Use slideshow provider and style"), ("osm", "OpenStreetMap (public)"), ("geoapify", "Geoapify"), ("thunderforest", "Thunderforest"), ("stadia", "Stadia Maps"), ("esri", "Esri World Street Map"), ("custom", "Custom XYZ"))),
    ParameterSpec("maps.output_geoapify_style", "Map Service", "Slideshow Geoapify style", "osm-bright", "choice", "Used for slideshow maps and map sources that inherit from them.", choices=_choice(("osm-bright", "OSM Bright"), ("osm-carto", "OSM Carto"))),
    ParameterSpec("maps.interactive_geoapify_style", "Map Service", "Interactive Geoapify style", "osm-bright", "choice", "Used only when Geoapify is selected explicitly for interactive maps.", choices=_choice(("osm-bright", "OSM Bright"), ("osm-carto", "OSM Carto"))),
    ParameterSpec("pdf.geoapify_style", "Map Service", "PDF / Word Geoapify style", "osm-bright", "choice", "Used when Geoapify is selected explicitly for reports. Styles have separate entries in the shared tile cache.", choices=_choice(("osm-bright", "OSM Bright"), ("osm-carto", "OSM Carto"))),
    ParameterSpec("maps.credential_id", "Map Service", "Credential name", "default", "text", "Keychain account label, not an API key. Each provider has a separate secret under this name; PDF and slideshow maps can reuse it. OSM needs none."),
    ParameterSpec("maps.custom_url", "Map Service", "Custom URL template", "", "text", "HTTPS tile URL containing {z}, {x}, and {y}.", advanced=True),
    ParameterSpec("maps.custom_attribution", "Map Service", "Custom attribution", "", "text", "Required map attribution for a custom provider.", advanced=True),
    ParameterSpec("maps.maximum_zoom", "Map Service", "Maximum provider zoom", 19, "int", "Maximum supported tile zoom.", 0, 30),
    ParameterSpec("maps.request_timeout_seconds", "Map Service", "Tile request timeout", 12.0, "float", "Wait for connecting to a map service or receiving tile data. Hosted PDF maps allow at least 30 seconds for tile data; larger values here are respected.", 1.0, 300.0, advanced=True, unit="s"),
    ParameterSpec("maps.cache_retention_hours", "Map Service", "Legacy tile cache retention", 720.0, "float", "Retained for compatibility with earlier versions; cleanup now uses local Tile Cache settings.", 0.0, 8760.0, hidden=True, unit="h"),
    ParameterSpec("track_types.new_track_default", "Track Types", "Default type for new tracks", "pilgrimage", "choice", "Used only for newly created tracks. Imported and existing tracks keep their types.", choices=tuple((key, label) for key, label, _, _ in TRACK_TYPES)),
    *(ParameterSpec(f"track_types.{key}_color", "Track Types", label, color, "color", "Route, profile and symbol color. Hidden tracks remain light gray.") for key, label, color, _ in TRACK_TYPES),
)


SPECS_BY_KEY = {spec.key: spec for spec in PARAMETER_SPECS}
SECTION_ORDER = tuple(dict.fromkeys(spec.section for spec in PARAMETER_SPECS))
EDITOR_PARAMETER_SECTIONS = ("GPX Processing", DIARY_EXPORT_SECTION, "Map Service", "Map Generation", "Track Types")
EDITOR_PARAMETER_KEYS = tuple(
    spec.key for spec in PARAMETER_SPECS if spec.section in EDITOR_PARAMETER_SECTIONS
)
COLOR_NAMES = {"black", "white", "red", "blue", "green", "yellow", "gray", "grey", "orange", "cyan", "magenta"}


def default_parameters() -> dict[str, Any]:
    return {spec.key: spec.default for spec in PARAMETER_SPECS}


def specs_for_section(section: str, include_advanced: bool = False) -> tuple[ParameterSpec, ...]:
    return tuple(
        spec
        for spec in PARAMETER_SPECS
        if spec.section == section and not spec.hidden and (include_advanced or not spec.advanced)
    )


def effective_map_source(values, use):
    output = values.get("maps.output_provider", "osm")
    style = values.get("maps.output_geoapify_style", "osm-bright")
    if use == "interactive" and values.get("maps.interactive_provider", "osm") != "output":
        return values.get("maps.interactive_provider", "osm"), values.get("maps.interactive_geoapify_style", "osm-bright")
    if use == "report" and values.get("pdf.map_provider", "output") != "output":
        return values["pdf.map_provider"], values.get("pdf.geoapify_style", "osm-bright")
    return output, style


def visible_specs_for_section(
    section: str,
    values: dict[str, Any] | None = None,
    include_advanced: bool = False,
) -> tuple[ParameterSpec, ...]:
    """Return settings visible for a section and its current dependent choices."""
    values = values or {}
    providers = {
        values.get("maps.interactive_provider", "osm"),
        values.get("maps.output_provider", "osm"),
        values.get("pdf.map_provider", "output"),
    }
    custom_provider = "custom" in providers
    keyed_provider = bool(providers & {"geoapify", "thunderforest", "stadia"})
    custom_keys = {"maps.custom_url", "maps.custom_attribution"}
    return tuple(
        spec
        for spec in PARAMETER_SPECS
        if spec.section == section
        and not spec.hidden
        and (
            (spec.key in custom_keys and custom_provider)
            or (spec.key == "maps.credential_id" and keyed_provider)
            or (spec.key not in custom_keys | {"maps.credential_id"} and (include_advanced or not spec.advanced))
        )
    )


def _normalize_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "yes", "on", "1"}:
            return True
        if lowered in {"false", "no", "off", "0"}:
            return False
    raise ValueError("must be on or off")


def normalize_speedometer_mode(value: Any) -> str:
    """Accept legacy switches and the new playback-specific display policy."""
    if isinstance(value, bool):
        return "on" if value else "off"
    mode = str(value).strip().lower().replace("_", "").replace("-", "")
    mode = {"true": "on", "yes": "on", "1": "on", "false": "off", "no": "off", "0": "off"}.get(mode, mode)
    if mode not in {"on", "off", "timelapse"}:
        raise ValueError("speedometer must be on, off, or timelapse")
    return mode


def normalize_parameter_value(spec: ParameterSpec, value: Any) -> Any:
    if spec.key in {"slideshow.remove_name_prefix", "pdf.remove_name_prefix"}:
        return "" if value is None else str(value)
    if spec.key == "slideshow.speedometer":
        return normalize_speedometer_mode(value)
    if spec.value_type == "bool":
        return _normalize_bool(value)
    if spec.value_type == "int":
        if isinstance(value, bool):
            raise ValueError("must be a whole number")
        try:
            numeric = float(str(value).strip().replace(",", "."))
        except ValueError as exc:
            raise ValueError("must be a whole number") from exc
        if not numeric.is_integer():
            raise ValueError("must be a whole number")
        number = int(numeric)
        normalized: Any = number
    elif spec.value_type in {"float", "fraction"}:
        if isinstance(value, bool):
            raise ValueError("must be a number")
        normalized = float(str(value).strip().replace(",", "."))
        if spec.value_type == "fraction" and normalized > 1.0:
            normalized /= 100.0
    elif spec.value_type == "choice":
        normalized = str(value).strip()
        allowed = {item[0] for item in spec.choices}
        if normalized not in allowed:
            raise ValueError(f"must be one of: {', '.join(sorted(allowed))}")
        return normalized
    elif spec.value_type == "color":
        normalized = str(value).strip()
        if normalized.lower() not in COLOR_NAMES and not re.fullmatch(r"#[0-9A-Fa-f]{6}", normalized):
            raise ValueError("must be a named color or #RRGGBB")
        return normalized.upper() if normalized.startswith("#") else normalized.lower()
    elif spec.value_type == "image_size":
        normalized = str(value).lower().replace(" ", "")
        match = re.fullmatch(r"(\d+)x(\d+)", normalized)
        if not match or int(match.group(1)) < 100 or int(match.group(2)) < 100:
            raise ValueError("must look like WIDTHxHEIGHT with both dimensions at least 100")
        return normalized
    elif spec.value_type == "range":
        normalized = str(value).strip().replace("%", "")
        match = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*[-,]\s*(\d+(?:[.,]\d+)?)\s*", normalized)
        if not match:
            raise ValueError("must look like MIN-MAX")
        minimum, maximum = (float(item.replace(",", ".")) for item in match.groups())
        if minimum <= 0.0 or maximum > 100.0 or minimum > maximum:
            raise ValueError("must satisfy 0 < MIN <= MAX <= 100")
        return f"{minimum:g}-{maximum:g}"
    else:
        return str(value)

    if spec.minimum is not None and normalized < spec.minimum:
        raise ValueError(f"must be at least {spec.minimum:g}")
    if spec.maximum is not None and normalized > spec.maximum:
        raise ValueError(f"must be at most {spec.maximum:g}")
    return normalized


def validate_parameters(values: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    normalized = default_parameters()
    for spec in PARAMETER_SPECS:
        try:
            normalized[spec.key] = normalize_parameter_value(spec, values.get(spec.key, spec.default))
        except (TypeError, ValueError) as exc:
            errors[spec.key] = str(exc)
    if not errors:
        if normalized["locations.pacing_min_seconds"] > normalized["locations.pacing_max_seconds"]:
            message = "minimum spacing must not exceed maximum spacing"
            errors["locations.pacing_min_seconds"] = message
            errors["locations.pacing_max_seconds"] = message
        if "custom" in {
            normalized["maps.interactive_provider"],
            normalized["maps.output_provider"],
            normalized["pdf.map_provider"],
        }:
            template = normalized["maps.custom_url"]
            if not template.startswith("https://") or not all(token in template for token in ("{z}", "{x}", "{y}")):
                errors["maps.custom_url"] = "custom URL must use HTTPS and contain {z}, {x}, and {y}"
            if not normalized["maps.custom_attribution"].strip():
                errors["maps.custom_attribution"] = "attribution is required for a custom provider"
    return errors


def normalize_parameters(raw: Any) -> dict[str, Any]:
    source_version = raw.get("version", 1) if isinstance(raw, dict) else 1
    values = raw.get("values", {}) if isinstance(raw, dict) and isinstance(raw.get("values"), dict) else raw
    values = values if isinstance(values, dict) else {}
    values = dict(values)
    legacy_prefix = values.get("trackmaps.remove_name_prefix", "")
    values.setdefault("slideshow.remove_name_prefix", legacy_prefix)
    values.setdefault("pdf.remove_name_prefix", legacy_prefix)
    legacy_map_provider = str(values.pop("maps.provider", "") or "").strip().casefold()
    if legacy_map_provider:
        values.setdefault("maps.interactive_provider", legacy_map_provider)
        values.setdefault("maps.output_provider", legacy_map_provider)
    if ("maps.output_geoapify_style" not in values and values.get("maps.output_provider") == "geoapify"
            and values.get("pdf.map_provider", "output") == "output" and values.get("pdf.geoapify_style") == "osm-carto"):
        values["pdf.map_provider"] = "geoapify"
    if "slideshow.header_background" not in values and "timelapse.header_background" in values:
        values["slideshow.header_background"] = values["timelapse.header_background"]
    values.pop("timelapse.header_background", None)
    if str(values.get("slideshow.header_background", "")).strip().casefold() == "reserved":
        values["slideshow.header_background"] = "black"
    if "slideshow.header_title" in values:
        legacy_title = values.pop("slideshow.header_title")
        values.setdefault("slideshow.header_stage_name", legacy_title)
        values.setdefault("slideshow.header_track_details", legacy_title)
    if "slideshow.place_names" in values:
        values.setdefault(
            "slideshow.header_place_name",
            values.pop("slideshow.place_names"),
        )
    if "slideshow.start_mode" in values:
        start_mode = str(values.get("slideshow.start_mode") or "").strip().casefold()
        if start_mode == "time_lapse":
            values["slideshow.transition"] = "time_lapse"
        elif "slideshow.transition" not in values:
            values["slideshow.transition"] = "blend"
        values.pop("slideshow.start_mode", None)
    if "slideshow.end_behavior" not in values and "slideshow.repeat" in values:
        # The former bool was normally stored even when the user never chose it.
        # Adopt the new requested default for all pre-schema-12 Adventures.
        values["slideshow.end_behavior"] = "loop_forever"
    values.pop("slideshow.repeat", None)
    try:
        legacy_schema = int(source_version or 1) < 2
    except (TypeError, ValueError):
        legacy_schema = True
    if legacy_schema and str(values.get("trackmaps.media_point_color", "")).upper() == "#FF8C00":
        values["trackmaps.media_point_color"] = "#0066FF"
    try:
        pre_zoom_16_schema = int(source_version or 1) < 8
    except (TypeError, ValueError):
        pre_zoom_16_schema = True
    if pre_zoom_16_schema and values.get("trackmaps.zoom") == 15:
        values["trackmaps.zoom"] = 16
    try:
        pre_speed_window_500_schema = int(source_version or 1) < 17
    except (TypeError, ValueError):
        pre_speed_window_500_schema = True
    if (
        pre_speed_window_500_schema
        and values.get("gpx.running_speed_window_distance_m") == 100.0
    ):
        values["gpx.running_speed_window_distance_m"] = (
            DEFAULT_RUNNING_SPEED_WINDOW_DISTANCE_M
        )
    # Full older payloads stored defaults too. Update their former default,
    # without treating current unversioned settings drafts as legacy payloads.
    if isinstance(raw, dict) and isinstance(raw.get("values"), dict):
        try:
            old_break_default = int(source_version or 1) < 28 and float(values.get("pdf.break_duration_minutes", 20)) == 30
        except (TypeError, ValueError):
            old_break_default = False
        if old_break_default:
            values["pdf.break_duration_minutes"] = 20.0
    normalized = default_parameters()
    for spec in PARAMETER_SPECS:
        if spec.key not in values:
            continue
        try:
            normalized[spec.key] = normalize_parameter_value(spec, values[spec.key])
        except (TypeError, ValueError):
            normalized[spec.key] = spec.default
    return normalized


def parameter_payload(values: dict[str, Any]) -> dict[str, Any]:
    normalized = normalize_parameters(values)
    return {"version": PARAMETER_SCHEMA_VERSION, "values": normalized}


def changed_parameter_keys(before: dict[str, Any], after: dict[str, Any]) -> set[str]:
    return {key for key in SPECS_BY_KEY if before.get(key) != after.get(key)}


def map_affecting_parameter_keys() -> frozenset[str]:
    overlay_only = {
        "trackmaps.gpx_overlay",
        "trackmaps.media_overlay",
        "trackmaps.dynamic_header",
        "trackmaps.track_title",
        "trackmaps.route_width",
        "trackmaps.route_color",
        "trackmaps.endpoint_color",
        "trackmaps.endpoint_size",
        "trackmaps.media_point_color",
        "trackmaps.title_color",
        "trackmaps.font_factor",
        "trackmaps.overview_labels",
    }
    return frozenset(
        {
            *(
                spec.key
                for spec in PARAMETER_SPECS
                if spec.section == "Map Generation"
                and spec.key not in overlay_only
                and spec.key != "trackmaps.route_source"
            ),
            "gpx.fallback_walking_speed_kmh",
            "gpx.horizontal_smoothing_distance_m",
            "gpx.minimum_point_spacing_m",
            "gpx.maximum_accuracy_m",
            "gpx.maximum_vertical_accuracy_m",
            "gpx.maximum_hdop",
            "gpx.maximum_vdop",
            "gpx.elevation_smoothing_distance_m",
            "maps.output_provider",
            "maps.output_geoapify_style",
            "maps.custom_url",
            "maps.custom_attribution",
            "maps.maximum_zoom",
        }
    )


def parameter_subset(values: dict[str, Any], keys: Iterable[str]) -> dict[str, Any]:
    return {key: values[key] for key in keys if key in values}


def normalize_parameter_signature(signature: dict[str, Any]) -> dict[str, Any]:
    """Return a canonical saved signature across renamed parameter keys."""
    normalized = dict(signature)
    if normalized.get("maps.output_geoapify_style") == "osm-bright":
        normalized.pop("maps.output_geoapify_style")
    for legacy_key, current_key in PARAMETER_SIGNATURE_ALIASES.items():
        if legacy_key not in normalized:
            continue
        legacy_value = normalized.pop(legacy_key)
        normalized.setdefault(current_key, legacy_value)
    return normalized


def parameter_signatures_match(saved: object, expected: object) -> bool:
    if not isinstance(saved, dict) or not isinstance(expected, dict):
        return False
    return normalize_parameter_signature(saved) == normalize_parameter_signature(expected)


MAP_RENDER_ACCEPTANCE_VERSION = 1
MAX_ACCEPTED_RENDER_SIGNATURES = 8


def accepted_render_signature_matches(metadata: object, expected: object) -> bool:
    """Return whether map metadata explicitly accepts the current render settings."""
    if not isinstance(metadata, dict) or not isinstance(expected, dict):
        return False
    records = metadata.get("accepted_render_signatures")
    if not isinstance(records, list):
        return False
    for record in records:
        if not isinstance(record, dict):
            continue
        if int(record.get("version", 0) or 0) != MAP_RENDER_ACCEPTANCE_VERSION:
            continue
        if parameter_signatures_match(record.get("parameters"), expected):
            return True
    return False


def map_render_signature_matches(metadata: object, expected: object) -> bool:
    """Match actual render settings or a deliberate user acceptance record."""
    from map_overlay import map_uses_dynamic_overlays
    if not map_uses_dynamic_overlays(metadata):
        return False
    return parameter_signatures_match(
        metadata.get("adventure_render_parameters"), expected
    ) or accepted_render_signature_matches(metadata, expected)


def add_accepted_render_signature(
    metadata: dict[str, Any],
    expected: dict[str, Any],
    *,
    accepted_at: str,
) -> bool:
    """Add one bounded acceptance record while preserving render provenance."""
    from map_overlay import map_uses_dynamic_overlays
    if not map_uses_dynamic_overlays(metadata):
        return False
    if map_render_signature_matches(metadata, expected):
        return False
    normalized = normalize_parameter_signature(expected)
    records = []
    for record in metadata.get("accepted_render_signatures", []):
        if not isinstance(record, dict):
            continue
        parameters = record.get("parameters")
        if not isinstance(parameters, dict):
            continue
        if normalize_parameter_signature(parameters) == normalized:
            continue
        records.append(record)
    records.append(
        {
            "version": MAP_RENDER_ACCEPTANCE_VERSION,
            "accepted_at": str(accepted_at),
            "parameters": normalized,
        }
    )
    metadata["accepted_render_signatures"] = records[-MAX_ACCEPTED_RENDER_SIGNATURES:]
    return True
