# myCamino GPS Track Show Programmer Guide

## Guided demo resources

The packaged demo is stored under
`demo/St-Jean-Pied-de-Port-to-Roncesvalles`. Build it reproducibly with
`scripts/prepare_demo_assets.py`; the script extracts the named GPX track,
selects still photographs from the corresponding control-file stage, converts
them to 1920-pixel JPEGs at quality 82 in sRGB, retains only useful capture/GPS
metadata, and writes a SHA-256/dimension manifest. The main PyInstaller spec
bundles this directory. Distribution verification must run the script's
`--verify` mode.

`GuidedDemoCoordinator` creates a disposable temporary Adventure and wraps the
existing workspace drop handlers. It must not implement a second metadata or
control-file pipeline. Demo mode disables place names, weather, recent-project
updates, and recovery snapshots. Completion stores a versioned `NSUserDefaults`
choice; source launches never show the automatic offer.

The Adventure Map's `CircularProgressView` consumes the same phase/current/total
state used by workspace background processing. Determinate work is drawn as a
clockwise pie sector and unknown totals as a rotating quarter sector. The
Advanced Interface retains its horizontal `NSProgressIndicator`; producers must
continue reporting through the existing progress callbacks rather than update
either view directly.

## Media-Derived Tracks and Planning

`media_metadata_service.py` is the shared sidecar-backed preparation boundary
used by GPX Editor and `media_track_builder.py`. It validates extension-aware
sidecars, reuses current records, batches embedded metadata extraction for only
missing/invalid/changed files, and deliberately performs no place, weather,
track-inference, map, or control-file work. `gpx_coordinate_input.py` parses the
clipboard and link formats accepted by the editor.

`media_track_builder.py` retains its non-GUI grouping and GPX-writing APIs for
automation and compatibility. Interactive creation inserts every selected
medium directly into the chosen editable track instead of creating a temporary
reduced GPX file.

Track-table and Track Map file drops share the same Cocoa review and
`media_metadata_service.py` preparation path. Drops may contain media, folders,
or a `.lst` control file; control rows are resolved relative to that file and
deduplicated before review. The open Track Map's track is made the destination
before the deferred review starts, avoiding modal work inside AppKit's drag
session.

`gpx_point_editing.py` contains segment-aware XML operations used by the point
table and Track Map: Web Mercator interpolation/extrapolation, insertion,
chronological media merging, standard GPX media links, clipboard serialization,
deletion, and same-segment movement. `cocoa_media_viewer.py` provides the small
reusable linked-media viewer. UI code should use these helpers rather than
duplicating GPX child-order or boundary logic.

`gpx_routing.py` defines the deliberately small future routing-provider
boundary. A future Valhalla, OSRM, or openrouteservice implementation returns
candidate points; it must not mutate editor XML directly. No external routing
server or API dependency is introduced in the current release.

## Licensing and release artifacts

Original project content is GPL-3.0-or-later, copyright 2026 Heino Falcke.
`LICENSE`, `COPYRIGHT`, `SOURCE_CODE.md`, and `THIRD_PARTY_NOTICES.md` are the
repository-level declarations. New first-party source files should include
`SPDX-License-Identifier: GPL-3.0-or-later`.

`APP_STORE_DISTRIBUTION_EXCEPTION.md` grants a narrow GPL section 7 permission
for official Apple App Store builds. `APP_STORE_EULA_DRAFT.md` is not active
until its completion checklist and legal review are finished.
`CONTRIBUTOR_AGREEMENT.md` preserves contributor ownership while granting the
maintainer the relicensing rights needed for official App Store and possible
future dual-licensed distributions. Signed copies are handled privately as
described in `CONTRIBUTING.md`.

`scripts/prepare_license_bundle.py` collects the exact Python runtime package
versions and their supplied license files, locates the Python license, verifies
the pinned FFmpeg source checksum, and creates an archive from the actual Git
worktree. `build_dmg.sh` runs this before PyInstaller, embeds the resulting
documents in every application, copies the source archives into the DMG, and
mounts the completed DMG to verify required resources. Keep the explicit
runtime distribution list synchronized with dependencies added to the
PyInstaller specifications; a release intentionally fails if a required
license cannot be found.

The bundle preparation also fails when any first-party legal document is
missing. `license_resources.py` is the single development/frozen lookup used
by the main interface, Adventure Map, and standalone GPX Editor.

### App Store build lane

`build_app_store.sh` is deliberately separate from `build_dmg.sh`. It selects
the `app-store` runtime distribution, embeds `PrivacyInfo.xcprivacy`, applies
the sandbox entitlements in `packaging/app-store`, installs a Mac App Store
provisioning profile, signs nested code, performs a fail-closed bundle
preflight, and creates the upload `.pkg`. It requires Apple Distribution and
Mac Installer identities plus a provisioning profile; the normal direct build
does not require or inherit these settings.

`runtime_distribution.py` is the central runtime boundary. Store builds do not
launch separately installed `exiftool`, `mdls`, `sips`, `security`, or `ps`
commands. They use ImageIO and AVFoundation through
`apple_media_metadata.py`, ImageIO image conversion, and the public
Security.framework wrapper in `macos_keychain.py`. Direct builds retain the
existing command-line fallbacks for compatibility with uncommon camera
metadata. FFmpeg and the Slide Show executable are bundled application helpers,
not tools discovered on `PATH`.

`security_scoped_access.py` owns the active Adventure-directory scope and its
persisted bookmark. The map-first controller starts the scope before loading a
project and keeps it active for embedded editors and background work. The Slide
Show helper receives the bookmark explicitly and resolves it before opening
project assets. Every new Store workflow that reads or writes outside the app
container must pass through this shared authorization rather than accepting an
unscoped stored pathname.

Build a Store package only after installing the required Apple credentials:

```bash
APPLE_DISTRIBUTION_IDENTITY="Apple Distribution: ..." \
MAC_INSTALLER_IDENTITY="3rd Party Mac Developer Installer: ..." \
MYCAMINO_PROVISIONING_PROFILE="/path/to/myCamino.provisionprofile" \
./build_app_store.sh
```

The generated package is still a development artifact until it passes Apple
validation, sandbox testing on a clean Mac, and TestFlight. Run the direct DMG
build separately to ensure Store restrictions never regress that distribution.

This project is a native macOS/PyObjC workflow for building a GPS-aware photo
and video slide show from one adventure: a project directory, one combined GPX
track file, imported media, generated map images, geolocation metadata, and a
slide-show control list.

Deferred provider and workflow ideas are recorded in
[`FUTURE_ENHANCEMENTS.md`](FUTURE_ENHANCEMENTS.md) so they are not confused
with currently implemented behavior.

The active source files are:

- `GPSTrackShowGUI.py`: main Cocoa GUI for creating and managing an adventure.
- `slideshow_startup.py`: shared UI-independent startup validation/preparation cache.
  The existing successful-validation key and compact prepared-track hint persist
  atomically in `.mycamino/cache/slideshow-startup-*.json`. Source/control identity,
  relevant processing options, required map/sidecar signatures, and fingerprint/map
  algorithm versions gate reuse. Signatures include size, nanosecond modification
  and change times, and inode. Corrupt/obsolete/unwritable caches are harmless misses;
  no failed validation is recorded as successful. Bump `STARTUP_CACHE_VERSION` when
  validation semantics change without a corresponding algorithm-version change.
  Adventure loading reuses the same prepared hint only while derived signatures
  match. Startup joins an existing derived-data Future on its worker, then validates
  the returned hint against the current source/settings. It does not duplicate that
  preparation or block AppKit. Missing/stale canonical data is repaired before use.
  `StartupMetadataReader` holds per-pass compact projections, not complete point
  arrays, sharing reads across identity, speed and presentation checks. Unchanged
  files are decoded once; presentation patches reload changed full payloads so
  geometry and unknown fields survive. Unchanged derived data and summary files
  are not replaced. Canonical derived sidecars supply speed data; old copies in
  map JSON do not force upgrades. Required dependencies include implicit Time-Lapse
  partners and external references, not unrelated cached profiles or exports.
  Map geometry/format, ordered overview identities, and final race checks remain
  mandatory. Changes during validation retry; harmless rendering preferences do
  not invalidate processed geometry. Phase timings include presentation refresh
  and shared preparation, and startup logs count decoded metadata sidecars.
  AppKit callbacks display startup progress in the visible Adventure Map until
  the player's first live display state (or failure). The Advanced Interface's
  background GPX status scan waits cooperatively during this preparation, so it
  does not process the same tracks concurrently. The title-screen timer
  advances after 10 seconds; ordinary slide and time-lapse durations are separate.
- `cocoa_adventure_map.py`: default map-first application controller. It wraps
  the existing editable GPX controller and exposes asset drops, native macOS
  project menus, one retained overview/focused-track canvas, transparent map
  guidance, background media preparation, and the processing journal.
  Startup deliberately finishes staged track plotting before indexing or drawing
  media. After the media-marker redraw has reached AppKit, derived-track work,
  metadata preparation, and the directory watcher start in the background.
- `cocoa_native_menus.py`: shared myCamino process branding, native-menu helpers,
  and the dynamic Window menu used by map-first, full-GUI, and standalone GPX
  launches.
- `adventure_map_workspace.py`: AppKit-independent clustering, temporary
  control-model, rotating-journal, geometry simplification, and versioned
  unsaved-recovery services.
- `project_media_watcher.py`: recursive, generated-directory-aware media
  inventory with macOS directory events, one-second file-settling, event
  coalescing, and a 60-second reconciliation fallback. Both map-first and
  direct Advanced Interface launches use it; a map-hosted Advanced Interface
  leaves ownership with the map controller.
- `GPSTrackShow.py`: standalone Cocoa slide-show player.
- `GPXEditor.py`: native GPX track editor, usable standalone or embedded from
  the GUI.
- `GetGeoLocations.py`: media metadata, sidecar, sorted-list, reverse
  geolocation, and merge logic.
- `gpx_tracks_table.py`: GPX parsing, table summaries, track sorting, map plot
  generation, and track summary JSON generation.
- `plot_metadata_utils.py`: shared JSON and coordinate/plot metadata helpers.
- `adventure_parameters.py`: typed project parameter registry, defaults,
  normalization, validation, and versioned `.adv` payload support.
- `cocoa_parameter_editor.py`: reusable section-filtered native parameter UI.
- `json_storage.py`: atomic Adventure/preference writing and standalone
  parameter-subset loading.
- `map_provider_utils.py`: shared Contextily provider construction and bounded
  tile-request handling.
- `audio_playlist.py`: recursive audio discovery, `$`-label playlist
  parsing/generation/update, album membership, and pure transport progression.
- `slideshow_control_format.py`: strict CSV-style `#MUSIC:`, `#CONTROL:`,
  `#CAPTION:`, and `#FONT:` parsing, disabled-line handling, and normalization.
- `video_audio_normalization.py`: generated-directory exclusion, FFmpeg
  discovery, two-pass loudness normalization, atomic manifests, freshness
  checks, and runtime normalized-video resolution.
- `gpxjoin.py`, `gpxlist.py`, `editGPXTrack.py`: older or supporting GPX tools.

## Runtime Model

All GUI code uses PyObjC/Cocoa/AppKit. Tkinter is intentionally not used.

Media discovery is deliberately separate from map freshness. A discovered
batch receives a path-scoped identity and metadata pass, then either enters the
existing control-file review or creates an initial control list from sidecars.
It does not call map rendering. `control_media_inventory.py` remains the source
of truth for included, excluded, pending, and genuinely new membership, while
`ProjectMediaWatcher` only reports stable filesystem changes.

`GPSTrackShowGUI.py` remains the executable entry point. By default it installs
`AdventureMapAppDelegate`; `--full-gui` installs the traditional
`GPSTrackShowGUIAppDelegate`. The map shell retains one `GPXEditorController`,
so revealing Track Editor does not parse the GPX again. The shell uses small
delegate hooks on `PlotView` for workspace drops, selection, overlay drawing,
and keyboard commands; standalone GPX Editor behavior is unchanged when those
hooks are absent.

`GPXEditorController.set_track_selection(...)` publishes map/table selection
using stable internal IDs, synchronizing highlighted rows and retained views
without dirty state, metric invalidation, map rendering or viewport changes.
User selection paints in the table first; cross-window updates coalesce on the
next run-loop turn. Map highlights can use compact cached geometry while the
existing GPX worker prepares full detail. Media clusters are reused until the
viewport or media index changes. Show and Count update their cells and mark the
document dirty immediately; the totals worker reads a snapshot of cached metrics
and publishes only to the same table model.
The workspace selection callback changes the active subject of an already open
profile, not its window. `PlotView` records a bounded route hit on mouse-down and
commits track selection only on a short release. Crossing the existing 5-point
pan threshold cancels the pending click; Option-drag bypasses selection. Media
and info-box hit targets take precedence. Command-click toggles tracks, while
Command-drag from empty space remains media selection. Only a sole selected track
can arm waypoint editing; selected-point/range clicks and Shift markers commit
on release, and the existing long-press mutation/Undo path remains unchanged.

The full GUI imports and calls:

- `GetGeoLocations.run_with_options(...)`
- `gpx_tracks_table.prepare_with_options(...)`
- `gpx_tracks_table.run_with_options(...)`
- `GPXEditor.show_gpx_editor_from_cli_args(...)`
- `GPXEditor.export_pdf_summary_from_paths(...)`

`GPSTrackShow.py` is not imported by the GUI. It is launched as a separate
Python process with `subprocess.Popen(...)`. This is deliberate. Running the
slide show in-process previously caused macOS/PyObjC AppKit or AVKit lifetime
crashes on quit. Keep the process boundary.

`GPXEditor.py` is also built as a standalone app for the DMG, because it is
useful outside the full slide-show workflow.

Validation commands:

```bash
./.venv/bin/python -m py_compile GPSTrackShow.py GPSTrackShowGUI.py GPXEditor.py GetGeoLocations.py gpx_tracks_table.py plot_metadata_utils.py
./.venv/bin/python GPSTrackShowGUI.py --help
python3 GPSTrackShow.py --help
rg -n "TrackDiaShow|GPXTrackerShow|GPX Tracker Show" --glob '!__pycache__/**' .
```

## Main GUI Architecture

`GPSTrackShowGUI.py` contains one controller class:

- `GPXTrackerController`: main application controller. The name is historical,
  but the file and user-visible program name are now GPS Track Show.

Important GUI support classes:

- `GPSTrackShowGUITableDataSource`: generic table data source.
- `GPSTrackShowGUIMediaBrowserDataSource`: sortable media browser data source.
- `SlideShowControlTableDataSource`: editable slide-show control-file table.
- `SlideShowControlTableView`: table subclass for delete, drag, copy, paste,
  undo, and redo keyboard handling.
- `GPSTrackShowGUIPlotViewerView`: key-aware plot image viewer.
- `SlideShowMediaViewerView`: key-aware media viewer.
- `WorkflowAssistantBubbleView`: retained in-window speech-bubble overlay for
  first-time workflow guidance.
- Window delegate classes retain lifecycle hooks and should be kept alive while
  their windows are open.

Adventure discovery keeps strict format-2 validation separate from opening.
`resolve_adventure_location()` is read-only and accepts a relocated file only
when its recorded root is the sole validation problem. It rebases project-local
absolute paths, preserving external paths, names, relative assets, resume history
and media-identity provenance. `discover_adventure_candidates()` returns all
openable records together, a relocation subset, and errors, without writing files.
After authorization and switch safeguards, `open_adventure()` atomically repairs
the selected existing `.adv`; on write failure it returns corrected in-memory
state and `location_save_error`, which the UI warns about and keeps dirty.
Normal `load_adventure()` remains strict. Explicit copy/create APIs retain
their no-overwrite safeguards and are never invoked by normal opening.

`cocoa_adventure_chooser.choose_adventure()` is shared by both interfaces:
one file opens directly; multiple files always show Open Selected/Cancel.
Explicit `.adv` requests bypass folder selection. Directory inspection uses
temporary security-scoped access without releasing the active project's scope;
cancelled or invalid requests do not stop watchers or enrichment. Recent entries
support both legacy directory paths and selected `.adv` paths.

The main window is built manually in `_build_window()` and positioned in
`layout_window()`. Help text is mostly in `_configure_tooltips()`.

The sections are:

- Adventure
- GPX Files
- Photos and Video Clips
- Map Generation
- Slide Show Control File
- Start Slide Show
- Show-type selector, Start/PDF/Quit controls, status line, and progress
  bar. Help is in the header beside Settings.

Each section has a non-editable status checkbox. It is used as a visual
completion indicator:

- Adventure: project directory exists.
- GPX Files: the user explicitly accepted a usable GPX source or selected
  media-only mode.
- Map Generation: overview plus all Standard and Time-Lapse stage maps exist and
  are current.
- Photos and Video Clips: supported media exists and the user explicitly
  accepted the project folder as the collection.
- Slide Show Control File: control file exists and contains at least one image
  or video.

`_workflow_readiness()` is the shared readiness source for these indicators
and the workflow assistant. Do not add a separate assistant-only file check;
otherwise the bubble and colored marks can disagree. The pure helpers in
`workflow_assistant.py` normalize persisted state, choose the first incomplete
stage, and calculate an in-window bubble placement suitable for unit tests.

New Adventures save `workflow_assistant.enabled`,
`journey_source_confirmed`, `media_confirmed`, `metadata_prepared`,
`place_names_requested`, `place_names_completed`, and `slideshow_started`.
Missing newer fields in an existing Adventure normalize as confirmed to avoid
restarting onboarding. `detected_gpx_choices(...)` supplies the two explicit
journey-source decisions, independent of how many GPX files are already in the
folder. The retained bubble renders choices as mutually exclusive radio rows plus action controls;
the controller dispatches them without opening a modal onboarding wizard.
The media stage uses three radio rows and one Continue action. Place-name
selection is not a separate assistant stage: `locations.add_place_names` is
shown in the Photos and Video Clips section and defaults to true.
The explicit **No GPX file - use only photos** checkbox lives in the main GPX section and
persists through `trackmaps.route_source = "media"`; it is intentionally not an
assistant-only choice.

Audio has an independent compact section. `audio.enabled` defaults to false
for new Adventures and controls whether both music and narration arguments are
passed to the player. The GUI always creates `<project>/audio` and
`<project>/narration`; each selected `.playlist` must be a direct child of its
corresponding directory. The small Help link beside No Audio calls the retained
`showMusicDirectiveHelp_()` controller used when a `MUS` row is edited, so the
main window and control-file editor cannot develop different command
references. Loading an older Adventure without `audio.enabled` enables music
only when that Adventure already references a music source.

Video normalization remains available when music is disabled. It runs only
after the explicit GUI action, writes into `normalized-videos`, and commits
each manifest update atomically. The manifest binds outputs to source size and
nanosecond modification time plus the LUFS/boost/true-peak settings. Playback
never invokes FFmpeg: it validates the manifest and falls back to the original.
`scripts/build_ffmpeg_lgpl.sh` builds the pinned non-GPL FFmpeg executable that
`GPSTrackShow.spec` includes with its LGPL notice.

Guided metadata preparation wraps `discover_media_update_candidates(...)`,
`analyze_control_file_updates(...)`, and `commit_control_file_update_plan(...)`
with no active control file. It therefore reuses valid sidecars and writes only
missing, invalid, legacy-unsigned, or signature-changed metadata. The guided
control/assets worker stages the list, generates the compact GPX summary when
needed, requests both map layouts, and atomically installs the list. Map errors
are accumulated in `media_map_options["map_failures"]`; a valid list remains
installed while map readiness stays incomplete.

## Track-ordered slideshow stage plans

`slideshow_stages.py` is the shared pure planner. Compact GPX summaries declare
`stage_plan_version: 1` and preserve `source_table_position` independently of
internal identity and visible numbering. Groups own shared backgrounds; consecutive
blocks follow source row order. `GetGeoLocations.ProjectMapPlan` carries both
date-only media-map specs and stage-map specs through the existing renderer.
Stage asset keys depend on member identities, not mutable Stage numbers or titles.
The same compact summary contains a point-free `stages` manifest for preview
titles, shared statistics and map lookup; detailed member geometry stays in the
canonical derived sidecars.

New control files contain one `#Map` per block and structural member rows such as
`#Track: internal_id=12`. Optional relations are `before`, `after`, `between`,
`adjacent_before`, and `adjacent_after`; omitted relation means `route`.
Track contexts cannot carry REPEAT_UNTIL and are declared non-repeatable in the
shared directive capability registry. Editor, update preview and serializer retain
them. Legacy files without contexts retain their original date/map behavior.

Ownership is determined before hidden filtering. Timed matches take precedence;
same-date boundaries use elapsed-time proximity and GPS tie-breaking. The old
adjacent-day radius rule remains the final attachment pass. Leftovers form date
blocks. Runtime exclusion leaves authored rows and structural labels intact.
Reviewed legacy conversion carries original directive/media bundles, including
intentional duplicate media rows; it never runs merely to open a project.

The player loads verified canonical per-track derived data into its existing
five-stage LRU. Block fractions are monotonic while real member timestamps may
go backward. Binary-search interpolation never crosses member/segment boundaries.
Repeated blocks reuse the retained base image; their gray masks are presentation
overlays. Stage totals use actual visibility, not those gray masks. Resume
checkpoints are version 7, with control-row and block-fraction context.

`missing_stage_route_insertions` detects absent media-free member contexts in
unambiguous consecutive source blocks. Startup raises `StageRoutesIncomplete`
and defers the original request through the existing control-review path, not
map generation. Only explicit Apply writes the proposed contexts. Repeated or
ambiguous authored blocks and explicitly disabled routes are not guessed.

Retained views reuse the pilgrim's fixed start-to-end marker heading for every
directional symbol. Resolve endpoints from the active member's cached span,
not from the combined block, and project them only when track/map context changes.
The overview uses the same member reference in its own map projection. Individual
GPS edges never change heading or mirroring; vector markers still account for
their artwork's native facing direction. Timeline interpolation does no heading
calculation, and no map, thumbnail or sidecar work occurs on ticks.

Map **Start Slide Show Here** captures an immutable internal ID and optional
waypoint timestamp, then uses the existing Save/required-preparation path.
`slideshow_track_start_position` resolves the current control-file block only
after preparation and review. The internal `--resume-track-start` payload is
consumed once against prepared member spans; it does not rewrite control rows,
timestamps or resume history. Standard playback chooses the next authored media
row at or after the selected time; Time-Lapse starts at the exact member fraction.

`bounded_media_extent` preserves aspect and caps every edge at 20 percent of the
route-only extent. Only the resulting fitted extent affects the map signature:
new media already inside the frame, or beyond the admission limit, needs no new
background. Startup also checks authored attached-media coordinates against that
extent, without decoding media or requesting enrichment.
Stage/map regeneration uses the existing provider checks, serialized renderer,
tile cache and atomic PNG/JSON installation; failures preserve the previous pair.
Title-number settings are display-only and do not enter asset identities.

## Adventure Files

Adventure files use the extension `.adv`, contain JSON, and require
`adventure_format_version: 2`. Older formats are deliberately unsupported.

The GUI saves and loads them with:

- `save_project_configuration()`
- `load_project_configuration(...)`
- `_activate_project_directory(...)`

`adventure_files.py` validates and discovers format-2 files, sorts them by
modification time, and implements transactional rename/copy operations. An
empty directory remains active without an Adventure until its suggested or
typed name is committed. In map-first Adventure mode, `workspace_mutations.py`
classifies GPX, control-file, playlist, and parameter changes by their actual
impact. A fixed, configurable checkpoint timer defaults to 60 seconds; edits do
not continually restart it. GPX serialization and identity calculation run on
the workspace worker. Changed referenced documents are installed before the
`.adv` payload, while a one-second recovery snapshot protects the interval.
The hosted Advanced Interface delegates autosave to that coordinator, and its
standalone Adventure mode uses the same fixed interval. Manual Save, project
switching, slideshow launch, and quit still flush immediately. Standalone GPX
and control editors retain explicit Save and Revert behavior.
`atomic_write_json(...)` and the GPX writer use temporary
siblings followed by `os.replace(...)`. `current_project_file`, `gpx_file`, `control_file`, and
`track_map_base` are authoritative. Adventure-name edits are never autosaved
as ordinary text changes; committing them invokes Rename/Copy/Cancel.

`slideshow.transition` stores the initial playback style and now includes
`time_lapse`. Schema-5 Adventures containing `slideshow.start_mode` are
normalized once: Time-Lapse becomes `slideshow.transition=time_lapse`, while
Standard retains its stored standard transition.
`slideshow.window_mode` stores `auto`, `single`, or `multiple`. Automatic mode
resolves against `NSScreen.screens()` in the player: one screen uses one window
and two or more screens create the separate overview window. Legacy
`slideshow.map_window` booleans are migrated when an Adventure is loaded:
the former enabled default becomes `auto`, while disabled becomes `single`.
`slideshow.track_map_before_media` defaults to false and controls the optional
single-window Standard preview of a marked track map before every medium.
`slideshow.dual_screen_route_tracking` defaults to true. In Standard playback
with independent photo and map presenters, it reuses the Time-Lapse timeline,
event queue, retained map view, and Time-Lapse map asset while media continue
through the selected Standard transition. It is deliberately not another
`slideshow.transition` value. The session-only `g` key toggles the runtime
state; video events suspend timeline progress until playback completes.

The main GUI reuses one retained Adventure Processing window across
`assistant_metadata`, `automatic_maps`, manual map generation, control
creation, and control update.
Map-first processing separates required work from optional enrichment. Core
metadata, derived tracks, maps, and the control file complete first. Weather
then runs in priority-aware batches and reverse geocoding advances one sidecar
at a time. Slideshow live-state changes reorder pending work to the current
medium and ten following control rows; playback never waits for the result.
`_continue_adventure_processing(...)` ends a phase without releasing the
window or clearing its text; the next `_prepare_geolocations_window(...)`
appends a heading and updates the title. Completed sidecars and maps remain
installed if a later phase is cancelled or fails. The output `NSTextView` has
all automatic spelling and replacement services disabled. Worker output is
queued asynchronously through `GeoLocationsOutputWriter`; do not make those
line callbacks synchronous because AppKit text checking can otherwise create
a main-thread/background-operation mutex cycle during long place-name runs.
Track start/end place enrichment atomically checkpoints both map variants after
each completed track, so cancelling or terminating a long tour resumes from the
next unfinished endpoint rather than discarding the complete pass.
Project status compares both current map variants against the active track
fingerprint and `locations.reuse_radius_m`. Missing start/end entries are
reported in both metadata and map status, mark **Update Metadata**
with an asterisk, and make the Assistant metadata stage incomplete without
marking otherwise valid map pixels stale.

`GPSTrackShow.py` preparses map blocks with `parse_stage_descriptors(...)`.
Command-arrow stage navigation keeps a pending descriptor index and uses a
300 ms settling timer. During rapid browsing, retained canvases show the raw
stage map and a lightweight overview-route overlay; generation tokens reject
obsolete asynchronous geometry loads. Only the settled stage reconstructs
CONTROL/audio state and prepares media timing and profiles. A five-stage LRU
retains validated map assets, rendered overlays, profiles, and media queues.
`PlaybackPhase` records Intro information, clean Intro overview, Stage Map,
marked Stage Overview, Media, and Time-Lapse states. Resume files version 7
store the stage, phase, medium position, style, and Time-Lapse progress rather
than depending on retained rendered-image history.

The optional Adventure `title_image` is resolved project-relatively by the GUI
and passed as `--adventure-title-image`. An absent value deliberately falls
back to the first still image in the control file. The Intro information layout
measures its wrapped description and optional image before choosing its height,
but draws no background panel. It uses black text with a light shadow and an
AppKit drop shadow for the title image. Images are aspect-fitted to at most 35%
of both screen dimensions. Intro
information and clean-overview phases use `SWITCH`, keeping the identical
basemap visible instead of fading through the slideshow background. In
dual-window mode the map presenter receives the clean Tour Overview throughout
both Intro phases.

Stored values include:

- project name
- project directory
- format version 2
- project-relative GPX and control-file basenames
- Track Map output base
- last picture import directory
- `time_lapse_media_min_fraction` (currently stored with a default of `0.5`;
  the legacy `time_lapse_media_max_fraction` key is accepted while loading)
- description and other GUI state that belongs to the adventure
- fixed project-relative `music_source` (`audio`) and an optional
  `music_playlist` path directly inside that folder; both are stored relative
  to the project
- `parameters`: a versioned object containing normalized values from the
  central registry

The three development Adventures were migrated directly to format 2; runtime
legacy Adventure migration is intentionally absent. Parameter-registry
normalization remains independent of the Adventure file-format version.

## Adventure Parameter Editor

Track-name prefix removal is presentation-only: `slideshow.remove_name_prefix`
is in Slide Show/Header, `pdf.remove_name_prefix` in Diary Export. The latter seeds
the retained report field, whose custom override is preserved on Settings Apply.
`track_name_utils.display_track_name` removes one exact, case-sensitive prefix
after leading whitespace. Slideshow Python uses `track_name_prefix`; the CLI
uses `--remove-track-name-prefix`, including live Apply and stage-cache refresh.
The old `trackmaps.remove_name_prefix` spec is hidden, retained unchanged for
existing map filenames and processing signatures, and seeds missing new keys.
Changing either display setting never changes this compatibility value or map
freshness. PDF table and detached map-track names each apply the report prefix
once, without an additional legacy prefix pass.

Track presentation refresh synchronizes scalar type/visibility and every
Standard/Time-Lapse segment-style entry, even when the scalar fields already
match. Overview styles remain per segment in document order. A single-track
slideshow renderer treats scalar track state as authoritative over stale arrays.
`PRESENTATION_REFRESH_VERSION` in the startup validation signature triggers one
metadata-only recheck of older successful validations, preserving prepared-track
cache entries, fingerprints, PNGs, geometry and unknown JSON fields. Subsequent
unchanged launches retain the existing no-read/no-write cache fast path.

`adventure_parameters.py` is the only source of parameter defaults. Each
`ParameterSpec` defines its key, section, label, type, range or choices, inline
help, unit, and whether it is advanced. `CocoaParameterEditor` generates the
native controls from this registry and edits a draft until Apply. The main GUI
shows every section; GPX Editor filters it to GPX Processing, Diary Export, and
Map Service.

The registry currently propagates settings to:

- `GPSTrackShow.py` through explicit CLI options for both playback modes.
- `gpx_tracks_table.py` for filtering, sorting, rendering, provider choice,
  timeout, dimensions, and styling.
- embedded `GPXEditor.py` instances for autosave, map behavior, PDF rendering,
  provider choice, cache retention, timestamp fallback, and shared GPX
  processing.
- `GetGeoLocations.py` for known-place radius, timeout, and request pacing.

Track-map sidecars store `adventure_render_parameters`; the track summary stores
`adventure_processing_parameters`. Freshness checks compare these normalized
signatures. Legacy outputs remain current only while the corresponding settings
still equal their old defaults. `normalize_parameter_signature(...)` provides
an explicit alias registry for renamed settings, currently including
`maps.provider` to `maps.output_provider`.

Processed tracks expose versioned `track_geometry_fingerprint` and
`track_data_fingerprint` values. The geometry identity includes segment
boundaries and processed latitude/longitude only; the data identity adds
processed elevation and timing. Stage-map freshness uses the former, while
derived sidecars, GPS inference, profiles, and playback use the latter.
`track_asset_relink.reconcile_legacy_track_sidecars(...)` reconstructs legacy
geometry identities from stored segment data and upgrades only unique matches.
It never renders or modifies a PNG. Filename relinking then uses geometry as
the stable asset identity. Overview metadata is modernized only when the full
geometry set is unchanged.

Media sidecars contain `source_file_signature` for the size/mtime fast path and
version-1 `source_file_identity` with a full SHA-256 digest as the authoritative
identity. Same-size timestamp changes trigger hashing; a matching digest patches
only the signature atomically. `index_media_file_identities(...)` incrementally
backfills current legacy sidecars without calling ExifTool, Spotlight, GPX
inference, or reverse geocoding. New or refreshed sidecars always receive both
identities.

Map access is centralized in `map_provider_utils.py`. Settings distinguish
`maps.interactive_provider` from `maps.output_provider`; credentials are read
from macOS Keychain using only `maps.credential_id` from the Adventure. The
provider catalog and non-secret machine preference live in
`map_provider_setup.py`; the latter stores only provider, credential identifier,
and validation status under Application Support. `cocoa_map_provider_setup.py`
implements the shared first-use flow. Hosted keys are validated with one minimal
tile request before Keychain storage. Offline storage is marked unverified and
must pass validation before automatic rendering. Esri and Custom XYZ return to
Map Service Settings; Custom XYZ requires HTTPS, XYZ placeholders, attribution,
and a successful test tile. Provider dashboard pages are opened in the browser
but never scraped or automated. The shared Contextily cache, stable identifying
User-Agent, serial request pacing,
OSM seven-day minimum retention, terminal 403 handling, and 429 reporting apply
to GPX Editor, generated maps, and PDF maps. Automatic whole-project jobs never
fetch missing public OSM tiles; that endpoint is limited to interactive use and
one explicitly selected map plan.

## Shared GPX Processing

`track_time_estimation.py` is the pure segment-aware GPX repair planner. Frozen
points, missing ranges and timestamp patches keep source row indexes. Fill
preserves all existing times; refresh treats only generated times as targets.
Processed source distances drive interpolation, with same-segment speed samples,
anchor-pair speed and configured fallback for open ends. UTC arithmetic handles
DST, no calendar time is invented without an anchor, and conflicts remain
unresolved. It reuses the media matcher in forward-only mode and excludes
track-time-inferred GPS; it does not change `track_timing_utils` playback repair.

`cocoa_track_timing.py` retains one diagnostics window and one estimation window
per editor. The executor receives detached XML/settings, reuses sidecars and
prepares basic metadata only if unbounded/unresolved gaps need media. Existing
map media indexes and control references provide inputs without a file chooser.
AppKit polls results and validates source XML, settings and Adventure context
before applying. Cancellation and superseded jobs cannot install late results.
Diagnostics are prepared during background loading and invalidated per track.
Timestamp Undo stores only time/provenance deltas, preserves XML child order,
checks for newer edits, and synchronizes the main and open inspector histories.
GPX editor and timestamp CLI writes use `format_gpx_timestamp`, retaining
microseconds in UTC. A distance plateau may legitimately share its preceding
anchor's fractional timestamp; truncating it to whole seconds would cause the
importer to reject that repaired point as backwards. Regression tests therefore
exercise Apply, actual GPX writing, and repeated normalized reloads.
After Apply the tool enables Save Tracks, invoking the editor's canonical
`save_current`/Save As workflow rather than exporting the selection or writing a
second GPX variant. Save cancellation and failures retain the in-memory edits
and allow retry; successful saving leaves the timestamp Undo history intact.
`save_current` delegates saves of the active managed GPX to the Adventure's
`save_gpx_editor_document` and existing workspace flush. The GPX file, `.adv`
identity, mutation acknowledgements, recovery cleanup and dirty flags therefore
complete together rather than leaving a saved GPX marked pending in its host.
Standalone and separate Save As exports retain their existing file-save path.
Failed Adventure commits and newer GPX generations remain dirty and retryable.
Timing mutations retain display geometry and follow normal autosave/derived-data
invalidation without rendering maps or requesting tiles.

Automatic partial/untimed offers share the existing Adventure suppression field,
using raw segment-preserving geometry identities. Only explicit Ignore with the
checkbox writes suppression; standalone decisions are namespaced by document
path in the v2 preference dictionary. Legacy global decisions do not suppress
new unrelated documents. Explicit tools/new-media offers bypass suppression.

`media_route_timing.py` provides the geometry-preserving route-timing service.
It projects dated media onto GPX segments within the configured
`gpx.media_timing_max_distance_m`, selects a forward monotonic set of anchors,
and interpolates timestamps by route distance. The service returns a proposal
only; `GPXEditorController` owns confirmation, Undo, and writing `<time>`
elements to the existing points. Media files are not attached to or inserted
into the route by this workflow.

`gpx_import.py` is the common document-level importer. It accepts GPX 1.0 and
1.1 core namespaces plus namespace-free documents that declare one of those
versions. It normalizes core elements to GPX 1.1, converts routes into tracks,
and converts waypoint-only documents into one ordered track. Extension
namespaces remain unchanged. Invalid coordinates are removed, but absent,
malformed, or backward timestamps never remove valid geometry.

`gpx_processing.py` is the single source for GPX geometry and quality metrics.
It defines `ProcessingOptions`, `RawTrackPoint`, `ProcessedPoint`,
`ProcessedSegment`, and `ProcessedTrack`. The processor keeps `<trkseg>`
boundaries, filters horizontal and vertical quality independently, smooths XY
and elevation over separate route-distance kernels, applies retained-point
spacing, interpolates missing/rejected elevations only between valid anchors,
and computes length/ascent/descent from the resulting geometry.
It also derives a distance-centered running speed from intervals bounded by
recorded timestamps. Speeds below the stationary threshold are excluded from
the whole-track moving average; no speed is extrapolated beyond recorded time
anchors.

Consumers must not recalculate point-to-point geometry independently.
`GPXEditor.py`, `gpx_tracks_table.py`, `gpxlist.py`, `track_timing_utils.py`,
PDF output, generated maps, and slideshow timing all use the shared output.
`elevation_metrics.py` remains only as a compatibility re-export. Editor caches
are keyed by the semantic track fingerprint and complete processing-parameter
signature; XML edits invalidate only the affected track. Parameter changes are
processed on one background worker using XML snapshots, with AppKit updates
returned to the main thread.

The compact summary points to one map-independent derived-data sidecar per
track. Those sidecars record processing options, raw/retained counts, rejection
counts, segment-preserving geometry, processed elevation, timed points, and
running speed. Retained point records also preserve explicit horizontal/vertical
uncertainty, HDOP, VDOP, PDOP, satellite count, and fix type when present; PDOP,
satellites, and fix are metadata only in this version. Geometry parameters are
part of map freshness signatures. Running-speed window and stationary-threshold
changes update these small sidecars without touching PNG maps.

When a project directory is selected, the GUI creates it if needed, discovers
all valid `.adv` files, and loads the newest one. Adventure, GPX, and control
file use editable combo boxes populated from that directory. Explicit stored
references, not the visible title, drive GPX processing and slide-show output.

## GPX Plot Pipeline

The GPX section uses `gpx_tracks_table.py` directly as a Python module. Do not
shell out for plot creation.

Main functions:

- `parse_gpx_file(...)`: parse GPX tracks and metrics.
- `prepare_with_options(...)`: build a run context without executing all output.
- `run_with_options(...)`: execute table/plot/JSON output from Python.
- `selected_track_numbers(...)`: parse selected track numbers.

The GUI creates `trackimages/` under the project directory. It generates:

- overview image: `<projectname>.png`
- overview sidecar metadata: `<projectname>.json`
- summary JSON: `<projectname>-summary.json`
- per-track images: four-digit numbered PNG files, for example
  `0001_track-name.png`
- per-track sidecar JSON files

`gpx_tracks_table.py` writes stable per-track fingerprints into:

- `<projectname>-summary.json`
- each per-track plot sidecar
- the overview plot sidecar as `source_track_fingerprints`

The GUI uses these fingerprints to detect stale track maps per track. It falls
back to modification times only for older metadata that does not contain
fingerprints.

The global `*-summary.json` intentionally contains only compact per-track
statistics, endpoints, processing settings, fingerprints, plot filenames, and
`track_data_sidecar` references. Point-by-point processed geometry and
`timed_track_points` live in `<base>-trackdata/NNNN.json`; map sidecars retain
image projection/layout metadata and remain a transition fallback. This avoids
duplicating data and allows timing/GPS inference to remain current while an
expensive PNG is visibly stale.

After `GPXEditor.py` saves an accepted changed GPX file, the main GUI returns
immediately and regenerates the compact summary and all derived sidecars in one
background traversal without rendering maps. Progress is reported per track.
Closing the editor does not repeat work for the same file version.

The GUI deliberately tolerates legacy plot file names when detecting existing
plots. Matching code normalizes track plot names so old zero-padding variants
are not counted as missing duplicates.

Map Generation controls:

- The default requested basemap zoom is 16. Compact stage maps retain a
  2.25-km minimum short dimension so zoom-16 tiles are not enlarged at the
  default 1920x1080 output size.

- `Generate and Update Maps`: opens one logical-stage selection with
  an initially disabled table, then prepares GPX tracks, reconciles stable
  identities, relinks files, and calculates freshness on a cancellable worker.
  The completed model marks missing/stale rows with `*` and preselects them.
  Selection analysis does not write the compact summary or render maps. Each
  selected stage later renders Standard followed immediately by Time-Lapse from
  the prepared GPX context.
- `View Maps`: indexes existing images from control-file and compact-summary
  references, then opens the overview followed by Standard and Time-Lapse maps
  paired per stage. It never calls GPX preparation merely to discover filenames.
- folder icon: open `trackimages/` in Finder.

Automatic generation uses the same `ProjectMapPlan` after media metadata
preparation and again as a final control-file creation preflight. It renders
only missing/stale assets. Manual selection can force regeneration of current
stages.

Before rendering, obsolete numbered map `.png` and `.json` files are removed
if they no longer match any current GPX track. Obsolete media-stage maps are
removed only within the active Adventure's sanitized `<base>-media-...` family.
Both valid variants are retained. Cleanup intentionally does not remove the
overview image, summary JSON, other Adventure families, or unrelated files.
`protected_control_map_paths` also protects image/JSON pairs referenced by every
project `.lst`, including disabled rows and implicit Time-Lapse partners. Unsaved
control edits or unreadable control files defer cleanup rather than risk loss.

`select_map_repair_numbers` narrows automatic slideshow repairs only when all
requested names resolve to the current plan. Older authored filenames retain the
complete missing/stale selection, not an empty intersection. After rendering,
the worker verifies the requested control dependencies again. Unresolved current
assets are failures; outdated references set `control_review_required`, cancel
the deferred launch, and route to the existing review after status refresh.
Neither path recursively restarts playback or silently rewrites authored rows.

Map generation runs on a background thread. The GUI shows a Cancel button that
sets an event. Cancellation is cooperative and stops after the current image.
Each created image is pushed into the plot viewer immediately.

Public OSM permits a single explicitly selected project map with the existing
estimate and confirmation. A multi-map selection offers production-provider
setup, cache-only OSM, or a return to the unchanged selection. Cache-only mode
sets `map_cache_only` on track and media renderers; the patched request layer
raises `TileCacheMissError` before any uncached request. A cache miss preserves
completed images and offers provider setup or the previous selection. GPX
Editor viewport plots are interactive and intentionally remain separate from
this project-map safeguard.

Interactive GPX and Adventure Map navigation uses one retained XYZ tile store
rather than a special startup transition image. `PlotView` keeps a bounded
least-recently-used set of decoded tiles for the active provider. Every viewport
change redraws intersecting retained tiles at their true Web Mercator bounds:
lower-zoom parents provide an immediate cropped preview while zooming in, and
higher-zoom children form a temporary mosaic while zooming out. Exact target
tiles are drawn last as they arrive. Only the currently visible target tiles are
requested from the provider, and changing providers clears the retained store.
This policy applies equally to world, overview, fitted-track, wheel, pinch, and
pan transitions and prevents black intermediate frames without distorting or
stretching the old map.

The viewport probes the shared raster cache on a separate disk worker. Fresh
entries are read from atomically installed files without waiting on the cleanup
lease or being decoded and encoded again. Missing, expired, and legacy entries
go through the normal transfer workers and provider freshness policy. On opening
an Adventure with tracks, control-file parsing, timing prompts, and media indexing
wait for the first viewport's tiles, with a short deadline for cold/offline maps.

Tile requests belong to settled viewports, not mouse-interaction flags. Gesture
previews cancel the pending request timer; gesture completion or an explicit
zoom schedules a new request in the main run loop's common modes. Obsolete
timer callbacks are ignored. A leftover pan flag must never discard a settled
request. Tile and thumbnail workers live until an explicit plot-window close
(including bulk editor cleanup), not a temporary view detachment/reparenting.
Keyboard zoom also cancels pending wheel and pinch completion callbacks.

Closing the shared Adventure Map while another editor is visible hides its one
retained window without shutting down its workers. Both `q` and the close button
go through `windowShouldClose:`. Opening a track restores that same live map;
closing the Track Table restores it too if necessary. An actual plot disposal
sets `plot_closed` before shutting down workers, so late draws, thumbnail
requests, and tile/thumbnail completions cannot revive the disposed view.

**Mark Selected Up to Date** records a bounded
`accepted_render_signatures` list in eligible map sidecars. Freshness accepts
either the actual `adventure_render_parameters` or one matching acceptance;
the original provider and attribution remain rendering provenance. Eligibility
still requires current geometry fingerprints, current overview membership or
media coordinates, the current map-content version, and both map variants.
The sidecar updates run on the selection worker and never render images or call
the tile layer.

## Geolocation and Control-File Pipeline

`GetGeoLocations.py` owns media metadata extraction, sidecar JSON writing,
sorted list creation, reverse geocoding, and merge operations.

Important callable entry point:

- `run_with_options(...)`

Important constants used by the GUI:

- `GPS_NOT_AVAILABLE`
- `PLACE_NOT_AVAILABLE`
- `PLACE_FAILED`
- `PLACE_NOT_REQUESTED`

Use these constants instead of hard-coded text when deciding whether GPS or
place data is missing.

The normal Create action calls `GetGeoLocations.py` with equivalent options:

- project directory as positional photo directory
- `photolist=<projectname>-sorted.lst`
- `tracks=<projectdir>/trackimages/<projectname>-summary.json`
- track-order sorting based on the GUI track ordering selection

Create and Update Control File enable lazy media GPS inference. The compact track
summary supplies only each stage's start/end time, name, fingerprint, map names,
and derived-sidecar path. `LazyTrackGpsResolver` performs this inexpensive
interval check before opening any detailed data. Only a media timestamp inside
exactly one valid interval can proceed. The matching derived sidecar is loaded
on demand and must have the current fingerprint and valid monotonic
`timed_track_points`; Standard and Time-Lapse map sidecars are fallback inputs
for projects not yet refreshed. The parsed timeline
is cached once per track and surrounding points are found with binary search.
The resolver never reparses the GPX file and never extrapolates beyond a stage.
At a `<trkseg>` boundary it selects the nearer endpoint instead of
interpolating across the gap.

Control-file media membership is independent of metadata freshness.
`control_media_inventory.py` stores a versioned companion file named
`<control-file>.mycamino-state.json`. It records normalized media names,
included/excluded state, first discovery, exact GUI import time when known, an
estimated filesystem copy/birth time, and the control snapshot identity.
`discover_control_media_membership(...)` inventories project media without
running ExifTool or reverse geocoding. On bootstrap, existing media rows
(including disabled rows) are included and absent project media is
unclassified. Once established, unknown filenames are new and unchecked absent
items committed by the review become excluded. A control identity mismatch
caused by external editing turns removed formerly included rows back into
unclassified items requiring confirmation.

`MediaUpdateItem` carries independent `add_to_control`, `update_metadata`, and
`reposition` decisions. `analyze_control_file_updates(...)` combines metadata
candidates with membership candidates and reuses current sidecars. Strong
recommendations are GUI imports, files new since the inventory, and uniquely
classified unclassified media for an otherwise empty stage. Commit stages
sidecars and affected media maps, then the control file and inventory; rollback
restores both. Editor Save also refreshes the inventory so deliberate row
deletions are recorded, while disabled rows remain members. Related-file
Adventure rename/copy operations carry the companion inventory with the control
file; shared-control mode intentionally shares it.

Discovery, inventory commit, media counts, and map media indexing use
`discover_project_media(...)` recursively. It identifies managed images from
Adventure/map-summary/control documents, including legacy root-level overviews,
without classifying all PNGs as generated. Exclusion keys use shared Unicode
comparison helpers; actual paths and cache identities remain unchanged.

Review-triggered map preparation uses `startAutomaticMapGeneration_`, not a
second renderer. `media_review_map_preparation` retains presentation choices
until fresh project status arrives, then invokes the existing append-analysis
and choice-merging path using current sidecars. No control file is committed
until explicit Apply (or previously confirmed Prepare-and-Apply). A waiting
slideshow request survives necessary reference review with `awaiting_review`
and resumes through normal dependency validation after commit. Provider failure,
cancellation and project switching clear deferred callbacks and retain the review.
Old absolute map references require review even when their basename matches a
newly prepared local asset; otherwise copied Adventures can repeatedly repair the
local map while continuing to validate the obsolete location.

New media sidecars use one GPS-independent timestamp-selection path. Embedded
ExifTool fields are authoritative in this order: `DateTimeOriginal`, then the
camera/container-key `CreationDate`. If those are absent, `GPSDateTime` or
`GPSDateStamp` plus `GPSTimeStamp` is interpreted as UTC and normalized to local
time. Generic track `MediaCreateDate` and `CreateDate` follow because exports
can replace them. Only then does processing fall back to Spotlight
content/filesystem creation dates and finally filesystem birth/modification
time. Debug processing uses the identical order and records the selected source.

Bulk metadata preparation first identifies media whose sidecars are missing,
invalid, or explicitly being refreshed. `MediaMetadataBundle` then collects
the required ExifTool fields in bounded multi-file batches and all Spotlight
fields in one `mdls` process per candidate. GPS and timestamp selection share
that payload, so a medium is not reopened for each field. Reverse geocoding is
a separate serial phase; its randomized request pacing is deliberately not
part of this optimization.

Inferred sidecars contain `gps_source: track_time_interpolation` and a nested
`gps_inference` object with the track identity/fingerprint, bounding times,
fraction, timing-estimation flag, and source derived-data sidecar (or transitional
map-sidecar fallback). Embedded GPS always
wins. A changed fingerprint causes only inferred GPS to be revalidated; a
changed coordinate clears its old reverse-geocoded place so metadata
maintenance can resolve it again. Place-name writes must preserve this
provenance.

The place-name phase of Update Metadata is a dedicated sidecar-only
pass. It validates the
extension-aware sidecar, reverse-geocodes only coordinates already stored
there, and patches only place-related fields. It does not create a temporary
control list, read a compact track summary, open Track Map sidecars, parse GPX,
or call Spotlight/ExifTool. Missing, malformed, ownership-mismatched,
invalid-date, and GPS-less sidecars are counted and skipped. The writer starts
from the original JSON object, preserving GPS inference provenance and unknown
future fields.

The media browser is also a strict sidecar consumer. It opens directly without
a `GetGeoLocations.py` worker. `validate_media_sidecar(...)` supplies the
shared `available`, `missing`, or `invalid` state; unavailable metadata leaves
date, GPS, and place blank, with no filesystem timestamp fallback. Merge New
Media remains the intentional writer for selected missing/invalid rows and
passes the current summary separately from `merge_tracks`, allowing position
inference without turning the operation into Track Map synchronization.

Created files in the project directory:

- `<projectname>.lst`: unsorted/intermediate list
- `<projectname>-sorted.lst`: slide-show control file used by the slide show
- `<mediafile>.json`: per-media sidecar metadata, where `<mediafile>` includes
  the original extension (`IMG_4104.mov.json`, not `IMG_4104.json`)

Use `migrate_media_sidecars(project_dir)` or the
`--migrate-media-sidecars` CLI flag to upgrade old stem-only media sidecars.
Migration accepts a legacy sidecar only when its `source_filename` and
`photo_path` identify exactly one current media file; ambiguous metadata is
preserved under a `.legacy-sidecar` filename instead of being overwritten.

Merge actions use:

- `merge_tracks=<summary-json>`
- `merge_media=[media paths]`

Merge logic should avoid duplicate media and duplicate track maps. Track map
duplicate detection must normalize legacy/new track plot numbering.

Initial sorting and Update Control File share `assign_adjacent_day_track(...)`.
Only media dates without an exact-date track are considered. GPS media must be
within `0.5 * track_length` of the next track's start (`before`) or previous
track's end (`after`); media without GPS is accepted by date. Candidate ties
prefer the next track. `build_control_sections(...)` emits qualifying media as
`#MapBefore:` or `#MapAfter:` sections. A third pass turns remaining GPS-bearing
date groups into `#MediaMap:` sections and inserts each complete section by
date without splitting a before/track/after group. Groups without any usable
GPS coordinate remain mapless. Merge applies the same classification without
reordering existing user-edited rows.

Media-only maps are written to `trackimages` as
`<control-base>-media-YYYY-MM-DD.png` for Standard and
`<control-base>-media-YYYY-MM-DD-timelapse.png` for Time-Lapse, with matching
JSON sidecars. The control file always keeps the canonical Standard filename;
playback resolves the preferred variant with fallback exactly like a track map.
They use the same map provider and rendering parameters as track maps. Their
header contains the date and, when available, a stage name derived from the
first and last resolved media place. They store `map_kind: media`, all media coordinates,
normalized clear boxes, and coordinate-to-pixel metadata. Per-track and media-only map extents
have a fixed 10 km minimum short dimension. This value is a conservative lower
bound derived from the smaller dimensions of the existing Santiago standard
track maps; it prevents very short routes or tightly grouped photos from
producing an excessively magnified, low-context map. Overview maps are not
affected.

Time-Lapse media maps call the same `optimized_track_extent(...)` and clear-box
functions as track maps, passing time-ordered media coordinates in place of GPX
points. Standard media maps use the same centered extent as Standard track
maps. `render_media_map_specs(...)` is the only variant-aware media-map render
path and is shared by initial control-file creation, Update Control File, and
automatic/manual Map Generation. Merge classification calls
`build_control_sections(...)`,
so exact-date, adjacent-day, and remaining-media passes cannot drift from
initial creation.

The GUI and update review use the shared side-effect-free
`analyze_track_map_reference_updates(...)` preflight for:

- current track maps missing from the control file
- old `#Overviewmap:` or `#Map:` entries that no longer match the current track
  summary
- map entries whose files no longer exist

The Slide Show Control File status line reports these problems.
`analyze_control_file_updates(...)` parses the control file and summary once
and combines a `TrackMapReferenceUpdatePlan` with the selective media plan.
`commit_control_file_update_plan(...)` applies required map corrections first,
then approved media changes to the same in-memory model, stages sidecars and
affected media maps, and atomically replaces the control file last. Cancelled
or failed updates leave it unchanged. The reusable Cocoa table window
is retained and hidden on close so reopening it never addresses a released
Objective-C window.

`SlideShowControlTableWindow.performKeyEquivalent_(...)` handles `Cmd-F` and
`Shift-Cmd-F` at window scope, including while a cell or the search field has
focus. `control_table_search_indexes(...)` searches serialized control rows so
the UI matches the actual `.lst` representation. Navigation selects and
scrolls the matching row into view and wraps in both directions.

`SlideShowControlTableView.menuForEvent_(...)` selects the right-clicked row
and constructs the row-editing context menu. Preview and Finder actions use
`resolve_control_row_path(...)`, including Standard/Time-Lapse map fallback;
Finder receives file URLs through `activateFileViewerSelectingURLs_(...)`.

Control-file viewer items retain their source row index. Every viewer
navigation calls `sync_control_table_to_media_viewer_item(...)` to select and
scroll that row. Video items use one retained `AVPlayer`/`AVPlayerView` with
inline controls; switching items pauses, detaches, and clears the previous
player before creating another one.

`_resolve_unsaved_control_table_changes()` is shared by the editor Close
action and application termination. It first commits any active cell editor,
then offers Save, Don't Save, or Cancel. Don't Save reloads the on-disk list
and removes the recovery state so reopening cannot expose discarded rows.

Reverse geocoding uses a temporary list so the user-edited sorted list is not
overwritten. After completion, the GUI updates place names in memory from
sidecar files and the user can save the control table.

## Slide-Show Control File Format

The control file is a text file, normally `<projectname>-sorted.lst`.

Supported line types:

- normal media line: image or video filename plus time/GPS/place columns.
- `#Overviewmap: filename`: overview map image.
- `#Map: filename`: per-track map image.
- `#MapBefore: filename`: associated track map for media on the day before.
- `#MapAfter: filename`: associated track map for media on the day after.
- `#MediaMap: filename`: date-only location map for media not assigned to a track.
- `#Date:` or `#Datum:`: date section line.
- `#MUSIC: command, target, ...`: ordered non-display music transport commands.
- `#PLAY: target, $A - $D, ...`: finite music selection followed by exact
  return to the interrupted title.
- `#NARRATOR: target, $A - $D, ...`: finite narration selection on the retained
  narrator channel.
- `#CONTROL: command, ...`: ordered non-display slide-show timing, style,
  label, jump, pause, walker-time, and end commands.
- `#CAPTION: command, ..., text`: a retained visual caption for the immediately
  following enabled image or video.
- `#FONT: command, ...`: persistent partial caption/header font changes or
  `#DEFAULT`.
- `# original line`: a disabled line retained for later restoration.

Media lines have exactly the normal filename/time/GPS/place fields; directives
are never attached to another row. The shared parsers use strict CSV quoting,
normalize case-insensitive `$LABEL` references, and reject malformed command
syntax. `#CONTROL` labels are indexed once; duplicate labels warn and the first
definition wins in direct-player launches. GetGeoLocations merge/sync and
Adventure rename/copy and control-file maintenance preserve disabled rows and
all directive families without interpreting their payload as a map path.
The player precomputes caption targets and font state by model row so Start
Here, resume, jumps, backward navigation, and Time-Lapse use identical state.

`#REPEAT_UNTIL $LABEL` is parsed as a shared final modifier rather than as an
action owned by one directive parser. `compile_repeat_ranges()` resolves its
forward positional scope, and `DIRECTIVE_REPEAT_CAPABILITIES` requires every
directive family to declare compatible display targets and forbidden transfer
actions. Active ranges are reconstructed from the destination row, making
jumps and resume deterministic. Repetition occurs at display boundaries, never
at Time-Lapse animation ticks.

Time-Lapse media queues retain control-file order. Their target fractions are
made monotonically nondecreasing; missing, ignored, and past times therefore
hold the walker rather than reorder or reverse it. SET_DATE and SET_TIME alter
only this steering timestamp. The media marker uses the actual sidecar GPS
coordinate, while the profile ring is omitted when no position within 150 m of
the route can be established.

The control-table window intercepts Command- and Control-C/X/V before row
commands and sends them to the shared field editor whenever a cell is actively
being edited. Media filtering does not call AppKit's unreliable hidden-row API:
the data source publishes an explicit view-to-model index list instead. Every
selection, edit, search, preview, and drag callback translates through that
list, while serialization continues to use the complete unchanged model.

The GUI table maps these to row types:

- `IMG`: image
- `VID`: video
- `MAP`: overview map
- `TRK`: track map
- `BEF`: day-before track map
- `AFT`: day-after track map
- `LOC`: media-only location map
- `DAT`: date row
- `MUS`: music directive
- `PLY`: temporary music selection
- `NAR`: narrator selection
- `CTL`: slide-show control directive

The editable Type combo displays the canonical short code in its closed cell
and `<code> - <description>` in its dropdown menu.
`normalize_control_row_type(...)` keeps only the canonical short code in the
row model, keeping serialization independent of the UI label.

`parse_slideshow_control_line(...)` and `serialize_slideshow_control_row(...)`
are the key conversion functions. Keep them compatible with
`GetGeoLocations.py`.

Opening the control-file editor derives the Track Map summary path directly
from `track_map_base`; it must not prepare or parse the GPX file. The retained
editor model is reused when the control-file path, size, and nanosecond
modification time are unchanged and no newer recovery copy exists. Save,
Discard, and Revert must keep that signature state synchronized.

## GPX Editor Integration

The GUI opens `GPXEditor.py` with:

- `show_gpx_editor_from_cli_args(...)`
- `on_close` callback
- `on_save` callback
- `on_initial_load_complete` callback

While a newly created editor performs its staged initial track load, the main
GUI pauses only the GPX part of its asynchronous project-status refresh. The
shared `threading.Event` is checked through `parse_gpx_file(...)` before each
track, so waiting releases the GIL and obsolete status generations can stop.
The editor's one-shot initial-load callback resumes the status refresh as soon
as its table is ready, including empty-input, failure, cancellation, and close
paths. Merely raising an existing editor never pauses status processing.

The asynchronous status refresh creates one `gpx_tracks_table` preparation
context and derives both the GPX summary label and map freshness from
its tracks. Do not add a separate `_format_gpx_summary(...)` traversal to that
path; synchronous callers may continue to use it directly.

The editor must return the most recently saved GPX path. The main GUI then
updates the GPX field, refreshes GPX statistics, regenerates the track summary
JSON, refreshes Map Generation status, and refreshes the control-file track-map
sync status.

Export reuses the active GPX controller, including unsaved edits, without
raising its editor window. Adventure Map calls that controller directly; the
hosted Advanced Interface shares it. A standalone Advanced Interface creates a
hidden controller only when none is available.
`export_pdf_summary_from_paths(...)` returns a retained nonmodal controller,
opens the report options immediately, and loads GPX data asynchronously.
The embedding helpers accept `show_window=False, open_pdf_summary=True` to
reuse the normal load/save callbacks while keeping the track table hidden.

`gpx_pdf_summary.py` owns frozen report options and numerical snapshots, scope
selection, visible-only aggregate calculation, glyph-measured table layout,
and atomic PDF installation. A single process-wide export worker serializes
reports. `PDFMapRenderer` detaches XML and settings before using the existing
map/profile renderer, with progress and cancellation callbacks instead of
AppKit calls. AppKit polls progress and completion on the main thread; closing
the panel cancels work and stops its polling timer. Export never writes GPX
or Adventure data. Table-only reports need no geometry processing or tiles.

The shared tile cache stores provider raster bytes plus HTTP metadata under
`tiles/raster-v1`, keyed by a digest of the concrete URL and request headers.
Retry arguments and Contextily/Joblib code fingerprints are not part of that
identity. The reader can import compatible NumPy rasters from the previous
Contextily cache without running its function-code invalidation, and does not
log or copy credentials into new metadata. Tile freshness follows the response
headers (public OSM falls back to seven days when they are unavailable).
Conditional revalidation reuses the saved payload on 304. Map jobs hold a
shared filesystem lease; background cleanup takes an exclusive lease before
deleting anything. The local Tile Cache preferences default to a 5 GiB LRU
limit and no age-based deletion; Adventure retention values are historical only.

The Export worker publishes a thread-safe progress snapshot for the existing
AppKit poll timer. A summary table, each complete map section, and the final
atomic save contribute one unit each; tile events and retries are separate
diagnostic counts. No worker calls AppKit and no unsuccessful export reaches 100%.

Word export uses `gpx_word_summary.py` and the same detached report data,
checkpoint tables, render jobs, and caches as PDF. It writes native Word text
and tables and crops the map and profile axes into separate inline images.
Both writers share atomic installation and cancellation. The existing
`pdf.*` settings apply to both formats. For source launches, install Word
support with `./.venv/bin/python -m pip install -r requirements-report.txt`;
the DMG and App Store build environments require these packages and include
the DOCX template and dependency notices.

PDF renderers opt into `contextily_request_timeout` with three maximum attempts,
their cancellation event, worker progress, and a 30-second minimum read timeout
for non-OSM providers. The configured connection timeout and any larger read
timeout are preserved. Interactive requests retain the default single-attempt
policy and configured timeout. Retries occur inside the existing cached tile
fetch, not around whole maps; cache keys and successful entries remain unchanged.
Transient connection/timeouts and HTTP 408/500/502/503/504 use increasing delays
with jitter. Progress rounds the backoff to one decimal place, replaces it with
the active attempt and connection/read timeouts immediately before the request,
and reports receipt afterward; the backoff is not a download-duration estimate.
HTTP 429 retries at most once with a valid numeric or HTTP-date
Retry-After; 401/403 and other terminal provider errors never retry. Retry waits
and offline waits are cancellation-aware; PDF jobs fail resumably when offline
rather than waiting indefinitely. `TileRequestCancelled` remains unwrapped during
rendering and becomes `PDFExportCancelled` at the export boundary. Errors and
retry progress contain provider names but no raw URLs, keys or underlying request
exception strings. Threads outside a request-policy context bypass the temporary
process-wide requests patch entirely.

`gpx_pdf_details.py` builds frozen checkpoints and detects breaks on accepted
raw observations, so spacing/smoothing cannot erase stationary periods. Break
candidates are scanned once; raw-to-processed distance mapping is linear and
performed only when needed. Markers and interval moving-speed integrals use
canonical processed geometry and thresholds without mutating it. Start/end
markers are retained, longest breaks are prioritized, and their count never
exceeds half the final markers. UTC elapsed intervals avoid DST arithmetic
errors; display labels use local clock time and day offsets.

PDF and Word share the physical-point track page planner in `gpx_pdf_layout.py`.
It budgets map and profile space before packing the shared statistics and
checkpoint table. Dense pages fold Place to one line, then select fewer
checkpoints for both the table and plotted markers. Interval speeds run between
the retained checkpoints; neither the canonical markers nor enrichment caches
are trimmed. Report language is frozen in `SummaryOptions`. `report_language.py`
localizes generated text and values without changing the app locale or tile keys.

The Adventure Export snapshots active control rows and track labels without
running playback commands. `adventure_report.py` plans overview and stage
blocks once for both formats. Photo rows retain their track context and source
order. `photo_report.py` resolves enabled photos, plans justified rows in
physical points, and shares those rectangles between a streaming Quartz PDF
and editable, page-anchored Word pictures. Word uses native headings only at
the start of each report block and section headers for the running stage label.
ImageIO applies the source orientation and supplies print-sized images; Word
spools image parts to temporary storage rather than keeping all bytes in memory.
Both writers share report progress, cancellation, and atomic replacement.

The export-scoped `PDFMediaIndex` uses the canonical sidecar validator, reads
each distinct related sidecar once, and spatially indexes existing place and
weather records. Its PDF-only radius defaults to 1 km, with the weather time
window is thirty minutes. Reuse also checks original query coordinates to avoid
chaining spatial matches beyond the radius. The index itself remains read-only.

`gpx_pdf_enrichment.py` prepares missing checkpoint data before the serialized
plotting phase. It reuses `resolve_place_for_coordinate` with configured jitter
and explicit cancellation, and `enrich_weather_sidecars` with the media service's
same batching/sampling/backoff. Weather consent/settings and Keychain accounts
are unchanged. Adventure exports use the versioned
`.mycamino/pdf-checkpoints.json`; standalone exports retain
`<PDF name>-checkpoints.json`. `prepare_checkpoint_cache` imports existing
report sidecars in the Adventure, plus the current report companion even outside
the project, without requests or changes to the originals. Import signatures
avoid rereading unchanged files. Unused historical records remain available
under the existing spatial/temporal reuse rules. Records are keyed by coordinates
and UTC timestamp, preserving unknown fields and intact weather provenance.
Per-path locks serialize imports and enrichment. Writes are atomic and coalesced
during fast batches, flushed on normal
return and cancellation. Media/GPX files are never written. Offline exports use
cached data and remain retryable; future unknown cache versions are not replaced.
`export_prepared_summary_pdf` runs enrichment outside `PLOT_RENDER_LOCK`; map,
profile and table rendering retain the existing serialized path.

`gpx_pdf_layout.py` measures a four-column/two-row summary and attached
compact checkpoint table. It shortens locality and weather text, measures numeric
columns and bold headers, and wraps only enrichment when necessary. Overflow
uses continuation pages. Map/profile markers share immutable checkpoints and
clock labels (inside the profile's upper edge), not printed checkpoint numbers.
Labels stay inside the axes and use additional lanes only when needed to avoid
overlap. The location cell can append a measured street/landmark detail without
wrapping; missing names fall back to other stored place fields or coordinates.
Compact weather omits humidity, pressure, cloud percentage and the Celsius C.
`weather_symbols.py` shares WMO categories with the slideshow and draws vector
PDF icons without relying on installed weather-symbol fonts.

Adventure Map's `show_hidden_tracks` is session-only display state. It includes
hidden tracks in vector overlays and explicit Fit Entire Adventure extents,
using dashed gray strokes, without changing GPX visibility, totals, or dirty state.

Provider controls reside only in Map Service, preserving the existing
`pdf.map_provider`/`pdf.geoapify_style` storage keys. Diary Export links navigate
the retained settings draft. The Keychain account label is shared, but service
names remain provider-specific. Shared Map Generation formatting is available
in standalone editor settings too. `map_label_layout.py` compares padded label
widths with clipped, segment-preserving route length in display pixels for both
PNG and PDF Automatic overview labels; it must not use endpoint separation.

`plot_rendering.py` selects the noninteractive backend before plotting imports,
creates explicit `FigureCanvasAgg` figures, and supplies the reentrant lock
shared by PDF and PNG render jobs. Do not switch Matplotlib backends in a worker
or call pyplot's global figure/draw/close functions. Contextily's automatic
attribution calls global `pyplot.draw()`, so `add_headless_basemap()` disables
that path and draws the same attribution on the explicit axes instead.

PDF cache diagnostics use the production provider, not the interactive one.
The panel synchronizes its retained GPX controller with Adventure settings on
opening and before export without replacing the editable document. Multi-map
OSM renderers start with `map_cache_only=True`. Only `TileCacheMissError`
returns to a main-thread provider/proceed/cancel dialog; rendering and cache
checks stay on the export worker. A one-export consent retries the same frozen
snapshot with network access; it changes no saved settings. Cache interception,
identification, pacing, 403/429 handling and atomic PDF replacement remain in
the shared provider/export layers. Cancelled jobs never show a late warning.
Existing background-only PNGs may be reused when geometry fingerprints,
provider, complete attributed extent, aspect ratio, and resolution match. Other
layouts/DPI settings render from cached tiles rather than stretching or
upsampling a saved map. A failed required basemap aborts atomic PDF installation
and leaves the previous report unchanged. Native export checks must verify that
the application's delegate and main map survive success, failure and closing
the panel during rendering; a stubbed basemap does not test this boundary.

If multiple GPX files are selected, the GUI passes all existing files as input
and passes a single output file. The editor combines/edit tracks and saves one
active GPX.

## GPSTrackShow Slide Show

`GPSTrackShow.py` is a standalone AppKit slide-show program.

The GUI launches it with:

```bash
python GPSTrackShow.py <project-dir> --inputlist <projectname>-sorted.lst --trackdir <project-dir>/trackimages
```

It reads:

- media files from the project directory
- the sorted list passed by `--inputlist`
- track and overview map images plus sidecars from `--trackdir`

It supports keyboard navigation, media overlays, clock/place overlays, and map
windows. Since it is a separate process, quitting it must not affect the main
GUI.

`BackgroundMusicController` retains at most two `AVPlayer` instances for
crossfades and uses one 250-ms polling timer for title completion. It parses
`#MUSIC:` rows once and delegates deterministic title progression to
`MusicTransportState`. It must be disposed before presenter and window
teardown. Standard and Time-Lapse activation paths call `synchronize_row()`;
Time-Lapse also executes directives crossed internally before each media event.
Backward navigation and Continue reconstruct gate, volume, queue, and loop
state by replaying preceding directives without rendering slides or repeatedly
crossfading. Videos and Space pause audio transiently, while `a` changes the
independent user-enabled state. This manual state always has priority over the
control-file gate.

`#PLAY:` and `#NARRATOR:` share one selection parser and playlist resolver.
Selections preserve order and duplicates and expand inclusive label ranges.
The narration controller retains at most two additional players, plays only
the requested finite sequence, and reports active-state changes to music and
video gain. Music may remain parallel, be reduced, or be faded and paused;
video gain is independently reduced during narration. Both playlist-generation
workflows call the same recursive discovery, label generation, and append-only
update functions.
`filename_matching.py` supplies comparison-only NFC keys and per-operation
multimaps. Case sensitivity is explicit: audio and viewer fallback lookups opt
into case folding; control-inventory keys retain their existing case-sensitive
NFC format. Lookups return original discovered `Path` objects. Never construct
paths, hashes, fingerprints, or persistent cache identities from comparison keys.
Ambiguous candidates remain separate: inventory/update/import boundaries reject
collisions rather than using the last dictionary entry. No inventory/cache format
or version changes are involved. Media imports still require same-file identity
or equal size and SHA-256 before reuse; different bytes receive numbered names.

The incremental audit covers playlist resolution, media import, control review
and membership, viewer ordering, media-derived track grouping, sidecar declared
names, and GPX recovery-name ranking. Actual map filenames, asset ownership,
source signatures, watcher identities and persistent cache keys deliberately
retain their existing rules. Sorting, directive keywords and extension checks
are not identity comparisons and are not globally rewritten.

Audio filename lookup compares NFC-normalized, case-folded strings for absolute,
relative, basename and extensionless matches, returning the actual discovered
path. It never renames files or rewrites playlist spelling. Canonically equivalent
but distinct ambiguous candidates remain errors; compatibility characters are not
folded. Repeated references to the same physical pathname retain their authored
playlist positions without becoming ambiguous lookup candidates.

The effective music gain is the configured music percentage multiplied by the
0–9 directive level and the retained slot's crossfade envelope. A level change
therefore updates both players during a crossfade. Video players use the
separate configured video percentage. Runtime `n` replaces an active player
item with the normalized/original counterpart, seeks to the prior timestamp,
and restores its playing state.
`Ctrl-+/-` changes `Config.session_volume_percent` in five-point steps between
0 and 100. `playback_audio_gain` multiplies music, narration and video gains
without altering configured channel levels, authored directives, or transport.
Music and narration retain per-player fade envelopes so live changes, including
mute followed by unmute during a fade, preserve the mix. Existing video ducking
also remains multiplicative. The master resets to 100 when a new player session
is constructed and is not saved in Adventure settings or resume checkpoints.
`Cmd-+/-` continues to adjust Time-Lapse stage duration; both shortcuts appear
in the retained `h` help overlay.

The transport supports ordered target queues that return to the interrupted
playlist title and time position, permanent playlist jumps, continue,
single/line/range/album/all loops, a 0–9 gain level, and `#ON/#OFF`. Targets
open the control gate; volume and gate actions do not cancel transport modes.
The player reports unresolved targets but keeps the current title running.

Player entry points accept music and narration sources/playlists, crossfade,
music/video gain, normalized-video preference, and normalization-signature
settings. CLI equivalents include `--music`, `--music-playlist`, `--narration`,
`--narration-playlist`, narration gain/reduction options,
`--audio-crossfade-seconds`, `--music-volume-percent`,
`--video-volume-percent`, `--use-normalized-videos`, and
`--no-normalized-videos`. A directory without an explicit playlist
looks for the control-list stem (without `-sorted`) plus `.playlist`, then
falls back to recursive case-insensitive relative-path order.

The player atomically publishes active control-row changes to its state file.
The main GUI watcher reads sequence-numbered updates while the subprocess is
alive. Control-editor synchronization validates control-file identity and
signature, and maps the active model index through the current filter. While
**Jump to Show** following is active, a unique manual row selection is sent to
the player through a separate atomic command file and following continues from
that row. Cell editing or multiple selection suspends following. Time-Lapse
animation frames do not write state unless their active row or display phase
changed.

The same command file carries sequence-numbered `settings` and `restart`
commands. A Settings request snapshots the active map-window, screen-swap, and
fullscreen roles in the player. The Apply acknowledgement may contain no
changed values; its `restore_display` flag still reactivates the player,
restores missing fullscreen roles, and redraws the retained overview. Pressing
Continue while that player is already alive sends `restart` so the current
control row is rebuilt instead of launching a second subprocess.

`GPSTrackShowApp` initializes both window and presenter handles to `None` before
resume preparation or native window creation. Single and joined layouts retain
`map_window = None`; fullscreen waits and restart/settings restoration may read
it unconditionally. Startup profile placement resolves an unselected stage by
its map filename (or loads the variant directly when outside the stage list),
so an unpopulated stage cache is not reported as a missing map image.

`GPSTrackShowWindowDelegate` gives every Cocoa window a stable `photo` or `map`
role. Closing the primary photo window quits playback. Closing the secondary
map window calls `_deactivate_separate_map_window()` and reroutes playback into
the photo window. Window closure and disposal of heavyweight presenter/view
content are deferred until `windowWillClose_` has returned to avoid PyObjC
autorelease-pool crashes. The
`w` key creates or removes this secondary window at runtime. Secondary windows
use `NSWindowCollectionBehaviorFullScreenAuxiliary`, allowing one created after
startup to appear over the primary full-screen Space.

Programmatic removal with `w` does not close the native window. It removes an
optional child-window relationship, calls `orderOut_()`, and stores the intact
window/view/presenter/delegate group in `parked_map_resource`. A later `w`
restores that same group instead of allocating another Cocoa window. This
avoids both AppKit full-screen lifecycle races and zombie PyObjC wrappers.

If the user closes the map through its window control, AppKit has already begun
the native close. In that path, disposal of heavyweight presenter/view content
is deferred until `windowWillClose_` has returned. Timer callbacks are bound
controller methods and never closures that capture Cocoa objects. Lightweight
bridged wrappers remain retained in `retired_map_resources` until the player
process exits. All created windows also set `releasedWhenClosed` to false.
These lifetime rules prevent Python 3.14/PyObjC from calling `objc_release` or
`object_getClass` for an AppKit object that has already been destroyed.

### Stage Time-Lapse Mode

`--time-lapse-stages` starts the player in stage-map mode. A stage consists of
one map directive and its following media rows until the next map directive. The stage
map is rendered by a retained `TimeLapseMapView`; the overview is drawn in the
map role with the complete active route and current position. This avoids
allocating a new full-screen image for every 20 ms animation tick.
When recorded timing provides running speeds, a retained analog speedometer
interpolates `running_speed_kmh` beside the clock. Its scale is selected from
the current track maximum, rounded upward to a readable value of at least
7 km/h; the needle takes one second to traverse the complete scale.

GPX-backed stages optionally begin with an elevation-profile inset. The player
reads `processed_track_segments` from the selected Track Map sidecar, so it
does not parse the GPX file during playback. `elevation_profile_cache.py` owns
sample extraction, the same min/max-plus-five-percent range used by
`ElevationProfileView`, cache naming, and freshness signatures. The native
renderer writes one shared Standard/Time-Lapse PNG and manifest under
`trackimages/elevation-profiles`. Track fingerprint, GPX processing parameters,
retained-point count, and renderer version invalidate the cache. The inset uses
the shared route-free placement frontier but omits the normal white media
frame. Standard playback composites it into the roomier Time-Lapse map variant
for the initial Stage Map without replacing the centered map context retained
for the other display. Time-Lapse presents the overview inset first, then the
profile, then route motion. `PlaybackPhase.ELEVATION_PROFILE` makes this order
and reverse navigation explicit. `e` changes the retained session preference
without rewriting the Adventure.

`parse_map_directive(...)` distinguishes canonical stages from
`#MapBefore:`/`#MapAfter:` and `#MediaMap:`. Adjacent-day and media-only
directives create static Time-Lapse
stages: the map is shown alone for one media duration, then media is shown
sequentially in route-aware white frames. Their route remains highlighted in
the overview, but they have no moving marker or travelled-distance metrics and
do not contribute to `_time_lapse_distance_before_stage(...)`. Media markers
use the media sidecar coordinates, with control-row coordinates as fallback.
Standard playback draws the fixed English relation title on the associated
map. Resume, history, `T`, and `w` use the common directive parser.

Media-only stages have no route highlight, moving pilgrim/arrow, distance, or
height metrics. Every displayed medium marks its GPS position on the location
map and overview. The location map uses the standard marker plus a fixed
45-degree arrow. In both regular and media-only Time-Lapse stages, markers and
arrows are drawn before the framed medium, so the medium may cover them. The
standalone editor writes a debounced recovery file and minute-spaced snapshots
under `.mycamino-control-backups`; when a newer recovery file is found,
reopening the table offers to restore it. In Adventure mode, valid edits also
auto-save the real list and media inventory through the shared workspace
coordinator. Invalid intermediate directives remain recovery-only. Saving
replaces the real list atomically and removes the active recovery file.

`--time-lapse-duration SECONDS` controls active route motion and defaults to
30 seconds. In time-lapse mode, the existing `--duration` setting is the
minimum display time for media. Timed media is
scheduled from its extension-aware media sidecar; untimed media remains in list
order at the end of its stage. Lowercase `t` cycles forward and uppercase `T`
backward through Time-Lapse and Standard transition styles without
intentionally skipping a media row. Entering Time-Lapse cancels the standard
continuation timer and presenter transitions, then hides every standard
content layer so both modes cannot animate concurrently.

Every fresh single-window Time-Lapse stage first displays the overview in the
stage view as a framed medium for `--duration`, then the optional elevation
profile for the same duration, and finally starts route motion. With a separate
map window, a retained profile overlay instead stays on the non-photo map for
the entire stage and the duplicate profile phase is skipped. The overlay reuses
the cached PNG and the existing clear-box placement geometry. Only its solid
pilgrim marker and media-position ring are redrawn during playback.
`timelapse.overview_on_stage_map_dual` defaults to true and controls only this
additional dual-display inset; single-window playback always retains the
overview phase.
`draw_time_lapse_overview_media(...)` projects the active stage's repaired
track points through the overview sidecar coordinates before the rendered
overview is scaled into its media frame, preserving the route highlight.
The separately displayed Time-Lapse overview is likewise rendered without an
embedded caption because both retained map views draw the same runtime header;
this prevents an older translucent caption from appearing underneath it.
`timelapse.overview_as_media=false` or `--time-lapse-overview-fullscreen`
retains the former full-window presentation. A resumed stage starts at its
saved progress without replaying that overview. Standard single-window
playback uses Stage Map, marked Tour Overview, and media. The overview PNG is a
full-tile basemap; `_handle_overview(...)` and `draw_overview_overlay(...)`
suppress legacy bitmap captions during playback. Standard and Time-Lapse then
apply the same shared runtime header state without modifying or stretching the
map image. The
shared transition-completion guard explicitly permits the temporary Time-Lapse
overview callback while rejecting stale Standard callbacks.

`--time-lapse-media-min-fraction FRACTION` sets the preferred minimum size of
the complete white-framed medium and defaults to `0.5`. It is not an upper
limit: each medium grows to the largest route-free rectangle available. Track
safety remains authoritative, so a congested map can still require a smaller
medium. The old `--time-lapse-media-max-fraction` spelling remains a compatible
alias. Per-track plotting supports `map_layout="standard"|"time-lapse"` and
`track_edge_margin_fraction`. Standard maps retain the canonical centered
extent and filename. Time-Lapse maps retain the same scale but evaluate legal
extreme extent shifts and use the `-timelapse` filename suffix. The shared
overview is never variant-specific.

`track_map_layout_utils.py` owns variant naming, obstruction rasterization,
placement frontiers, extent optimization, cache validation, and normalized/view
coordinate conversion. Plot sidecars store `media_clear_boxes` version 3 in
`image_fraction_bottom_left` coordinates. The cache covers the four corners
plus center-left, center, center-right, top-center, and bottom-center. Each
position contains a largest-area `maximum` and a width/height `frontier`,
together with image size, margin, grid size, and track fingerprint. The player
validates those fields and converts the normalized rectangles into the current
aspect-fit image rectangle. Legacy, malformed, stale, or wrong-size caches fall
back to the same shared nine-position runtime calculation. Every medium is
aspect-fitted against the frontier member that produces the largest display
area.

Canonical `#Map:` control rows continue to name the Standard file. Standard
playback resolves Standard then Time-Lapse; Time-Lapse playback resolves the
reverse order and loads the sidecar belonging to the selected image. Thus `T`
switching reloads the appropriate variant without duplicate control rows.

Media display deadlines run alongside the 20 ms motion tick. The arrow keeps
moving while one item is visible. Once its minimum duration has elapsed, the
item remains visible until the next medium replaces it or the stage ends. If
the next media fraction is reached too early, progress is held exactly there
until the minimum duration is complete. The arrow orientation is fixed for the
stage from its start/end line, and the established renderer keeps it
perpendicular to that line. While media is visible, its initial route location
is retained as a red dot with a white outline. Backward navigation stores playlist row
numbers rather than rendered `NSImage` objects. Normal mode reloads the prior
map or medium from its source, and time-lapse mode first walks back through the
media events of the active stage. This permits navigation beyond four items
without restoring the former full-resolution image retention. Arrow-key steps
never modify `manual_mode`; `_continue_time_lapse_after_navigation()` restarts
the 20 ms timer only when playback was already automatic and unpaused.

`TimeLapseMapView` owns a retained clock `NSImageView` above its optional
AVPlayer child. Clock content is rebuilt only when time, date, or view height
changes, not on each 20 ms tick. `draw_runtime_header(...)` is shared with the
full-window media presenter, keeping its compact three-line title area, clock
geometry, and three track-statistics rows identical across every playback
style. `SlideshowHeaderState` always retains the complete content snapshot;
renderers receive a separate Full, Simple, or Off mode based on the target's
logical role. The `c` key changes only the media/presentation role. The map
role follows `slideshow.map_header_enabled`, so swapping physical displays
does not swap header policy. Simple mode keeps text, statistics, and the clock
while suppressing weather and the speedometer.
Generated Time-Lapse basemaps continue beneath the runtime header. Off and
Semi-transparent retain the full presentation frame. Header geometry always uses
window bounds, not the fitted image edge. Header area creates a real band in the configured slideshow
background color and fits media beneath it. Maps always preserve their aspect
ratio and top-align in the available rectangle, leaving surplus space below or
beside them. Standard presenters receive the displayed image's own map metadata,
including when a profile composite uses the Time-Lapse variant. Shared header
metadata supplies content, not another window's geometry. GPS and profile overlays
use the same fitted coordinates, without regenerating map assets. For modern
background-only maps, the display transform excludes only the metadata-declared
unused upper margin; geographic content and bottom attribution remain visible.
`responsive_header_layout` measures statistics and reserves disjoint clock/date,
speedometer, center-text, weather, and statistics columns. Its immutable view-local
result keeps the central rectangle symmetric around the window midpoint, limited
by the larger side reservation. Configured widgets retain their slots when values
are absent. Stage-level numerical reservations prevent layout changes as the
walker moves. Measurements are cached by bounds, font, content and visibility.
Stage name, stage statistics and location retain three semantic row slots, including
empty rows. `SlideshowHeaderState.central_styles` carries their independent styles
(bold, italic, regular by default), overriding general or caption font styling.
The settings use `slideshow.header_stage_name_style`,
`slideshow.header_stage_statistics_style`, and `slideshow.header_location_style`;
standalone playback exposes corresponding `--header-stage-name-style`,
`--header-stage-statistics-style`, and `--header-location-style` options and Python
parameters. `fitted_header_text` caches fitting and uses display-only
place variants before reducing font size or ellipsizing; original metadata and
Info content remain intact. Narrow views omit secondary weather locally, without
altering the saved option. Component frames refresh together after layout changes.
`create_clock_overlay_image(...)` applies the configured shadow color at 50%
opacity, offset down/right by one stroke width, before drawing the clock and
date in the configured header font color. Optional hour/minute values permit
date-only drawing; `reserve_date_space=True` keeps the clock/date slots fixed
even when either is absent. `SlideshowHeaderState.date_visible` is independent
of `clock_visible`, but both follow the existing Clock setting and header policy.
Introductory map/profile phases resolve time through `stage_start_clock_values`:
recorded track start, then the first enabled medium in authored order, then
date-only track/media/stage fallback. Relative timeline origins are excluded.
`_stage_start_clock_values` reuses the stage presentation cache, keyed by timing
metadata, first control row and sidecar/source signatures; the Standard path also
retains a one-entry memo. It reads existing sidecars only and performs no extraction
or enrichment. Motion and media phases bypass that resolver.
During route motion, the clock time comes from the interpolated current
track-point time. Once progress reaches the track endpoint,
`time_lapse_clock_datetime(...)` advances it to the current medium's later
capture timestamp while leaving the marker at the endpoint. The view draws the
current medium's reverse-geocoded place in
the enlarged stage header with the same font size as the optional date subtitle
and draws total distance, stage distance, and elevation as three right-aligned
header lines. When a usable clock is active, the dynamic GPX heading omits its
duplicate date. These text layers are drawn directly by the retained view and
do not allocate per-frame overlay images.

### Slide-Show Resume Protocol

The GUI launches the separate player with a project-local `--state-file`.
During orderly quit, the player atomically writes the active zero-based control-
file row, its exact line text, mode, stage/phase, Time-Lapse progress, optional
visible-media row, a control-file identity, a human-readable display snapshot,
and a timezone-aware stop timestamp. It captures music before releasing
AVPlayer objects: playlist/path identity, elapsed seconds, path-based transport
sequence and position, continuation and interrupted-queue positions, gate,
manual audio state, and volume. Natural completion writes `completed: true`.
The GUI watcher reads and removes the transient file on the main thread and
prepends non-completed version-4 checkpoints to `slideshow_resume_history` in
the `.adv`, retaining at most twenty.

Before a later launch, the GUI validates the control-file path, size, nanosecond
modification time, row range, exact row text, and required media/map assets.
Stale entries remain visible but disabled in the Continue table. **Start**
deliberately omits resume arguments and leaves history unchanged. **Continue**
passes `--resume-index`, `--resume-progress`, `--resume-media-index`, phase, and
the hidden JSON `--resume-audio-state` and `--resume-control-state` after selection. The same optional values
are available to `config_from_options(...)` and `run_with_options(...)`.
Standard playback reopens the exact media/map row; Time-Lapse reconstructs the
containing stage, marker progress, and visible medium. Music state remaps saved
paths after playlist reordering and falls back to replaying preceding
`#MUSIC:` directives when exact restoration is impossible.
The control snapshot restores the effective media duration and playback style.
Keyboard/live-settings transition choices are retained as a session style
override anchored to the current control row. Reconstruction ignores earlier
transition assignments already superseded by that choice, while later authored
assignments and active repeated transitions end the override. The optional
`style_override` field in the version-1 control snapshot preserves this through
Continue; older snapshots still restore their saved effective style. A full
replay from the title retains its existing reset-to-startup behavior.

Only checkpoint format version 6 is accepted. Older
`slideshow_resume_position` data and unsupported history entries are ignored
and are omitted by the next Adventure save. Copying an Adventure clears its
history; renaming preserves it. Natural completion neither adds a checkpoint
nor clears earlier ones.

The control-table **Start Slide Show Here** action constructs a transient
resume payload with the selected model-row index and exact line text. It passes
that payload through the same `--resume-index` path without replacing the
Adventure's saved Continue position before launch. Time-Lapse rewinds media
rows to their owning map, but starts non-display directives such as `#Datum:`,
`#MUSIC:`, and `#CONTROL:` at their exact row so they execute normally.

`track_timing_utils.py` is the single timestamp-repair policy shared by the
GPX editor, `gpx_tracks_table.py`, and the player. It preserves usable GPX
times, interpolates missing intervals by cumulative distance, and falls back to
3.5 km/h when a duration cannot be derived. Completely untimed tracks retain
`time=None` and receive monotonic `elapsed_seconds`; the routine must never use
the current time as a fabricated absolute anchor. It returns repaired in-memory
values only. GPX files are changed only by an explicit GPX Editor save.

Derived track-data sidecars include `timed_track_points`, an ordered list of latitude,
longitude, elapsed seconds, optional ISO timestamp, absolute-time flag,
estimated-time flag, elevation in metres, segment identity, and cumulative
stage distance. Summaries carry `timing_status` and `has_absolute_time`.
Calendar-based media assignment, track-time GPS inference, and adjacent-day
classification must skip untimed tracks. Control-file creation still emits
their map stages and orders each beside the preceding dated track from its
original GPX sequence.

The Adventure settings window now persists the global slide-show parameters in
`.adv` files: media and stage durations, time-lapse media minimum size,
transition, background/marker/arrow styling, font and clock/place overlays,
fullscreen/display swap/map-window/joined-window/end-behavior options, and collage
size and maximum. Playback key changes remain session-only by design.

`timelapse.marker_style` selects `pilgrim` (default), `bike`, `car`, `plane`,
or `arrow`. The player
loads `pilgrim-frame00-rigged-512.png` through
`pilgrim-frame08-rigged-512.png` once and draws retained images in
`TimeLapseMapView`. Frame 0 is the standing pose; movement after a stationary
interval resumes at frame 3. Motion tolerance scales with the map view
diagonal, and the 0.1-second sprite cadence is independent of the 50 Hz GPS
position updates. The view calculates and caches one orientation per stage
from the same fixed normal used by the arrow. It mirrors the right-facing
source frames when their transformed facing direction opposes the route. The
bicycle, car, and airplane are drawn as vector markers and rotate with the
route. They remain visible on the overview; the animated pilgrim is represented
there by an arrow. Missing pilgrim animation assets also fall back to the arrow.

## GPXEditor Architecture

### Logical Window Lifetime

`window_lifecycle.py` tracks logical tools with weak native-window references.
`cocoa_native_menus.WindowMenuCoordinator` lists presented tools, including
reusable hidden tools, but excludes never-presented internal windows, closed
windows, transient panels, and retired project windows. Menu activation checks
the registry again so an old menu item cannot resurrect a retired tool.

Adventure Map owns the editable GPX controller and Adventure Settings draft;
the hosted Advanced Interface and embedded GPX Editor reveal these same
instances. Reopening Settings must not discard an already-visible draft.
Hidden plots/profiles/inspectors remain in their owner's lookup until their
close delegate unregisters them. Help, PDF options, and media viewers hide and
reuse their native windows rather than allocating replacements on each visit.

On project replacement or Stop Demo, `retire_for_workspace()` cancels jobs,
timers, observers and preview requests, hides all owned windows, and rejects
late worker callbacks. Deferred cleanup waits for tracked workers to finish
before detaching window contents and releasing project models/caches. Native
controller/delegate wrappers remain retained for the existing PyObjC crash
protection; do not release this graph inside an AppKit close/drop callback.

`GPXEditor.py` is both standalone and embeddable.

Main entry points:

- `show_gpx_editor(...)`
- `show_gpx_editor_from_cli_args(...)`
- `export_pdf_summary_from_paths(...)`
- `run_gpx_editor_from_cli_args(...)`

`show_gpx_editor(...)` and `show_gpx_editor_from_cli_args(...)` accept an
`on_settings_change` callback. Embedded settings are returned as the
editor-owned subset and merged into the active Adventure, which auto-saves
them. Standalone mode instead reads and atomically writes:

`~/Library/Application Support/myCamino GPX Editor/settings.json`

Core classes:

- `TrackRecord`: in-memory track plus source XML and cached metrics.
- `PointInfo`: one parsed GPX point.
- `GPXEditorController`: main editor controller.
- `EditorTableDataSource` and `EditorTableView`: main track table.
- `PlotView`: overview/track map display with cursor, zoom, selection, delete,
  cut, anchor handling, and media/control-file drops.
- `ElevationProfileView`: elevation profile window linked to a plot view. It
  shares selection and edit commands with `PlotView`, supports independent
  distance and visible-elevation scaling, and retains its own persistent help
  window until explicit dismissal or parent-profile closure. A track profile
  gets its subject from `PlotView.current_track_for_title()`, not
  `display_tracks()`, which includes map-first neighbours. Replacing map state
  resynchronizes the profile title, data and visible distance range.
  Map and profile use `plot_zoom_key_action()` for `z` (selection), Shift-Z
  (current track), and `A` (all visible tracks). An explicit profile scope
  overrides the map's track/overview mode without changing its viewport.
  `I` shares the `interpolated_height_updates()` planner and the controller's
  elevation-only mutation path across maps, profiles and waypoint tables.
  The planner validates every selected range before changing XML, preserves
  anchors and segment boundaries, and interpolates against route distance.
  `PlotView.set_selection_marker()` shares marker placement and endpoint
  swapping across the map/profile. Short clicks inside a marked range move
  its cursor endpoint on release, without disrupting long-press range dragging.
  Settled tile requests calculate resolution from the live viewport rather
  than trusting a saved/gesture-preview tile level; retained tiles remain
  visible until the new level arrives.
  Info-overlay presses consume their entire mouse sequence, and unrelated
  help panels do not overwrite its close/drag hit rectangles. Drag Undo is
  created only on actual movement (or insertion), contains just the affected
  track, and doubles as the Escape snapshot. Waypoint-table rebuilding waits
  until release. Selected-range metrics use a bounded per-track memory cache
  invalidated by point edits and keyed by the processing settings.
  Replacing the map subject cancels old pan/pinch/wheel/hold state before
  fitting the next track. The waypoint Plot action passes its track explicitly
  and detaches the previous table from the reused canvas. Fitted tile zoom is
  refreshed in both the live model and its per-track entry; old tiles remain
  placeholders rather than becoming the new track's authoritative resolution.
- `TrackInspectorController`: waypoint-level editor for one track.

An input-free launch creates one empty track and immediately opens its world
viewport without an elevation-profile companion. The ordinary `New Track`
command remains nonintrusive and does not force another map window open.

`EditorTableView.menuForEvent_()` applies standard macOS context-click
selection and asks the controller for a freshly validated Track menu. Shared
helpers handle disjoint-group movement, block duplication, and copy naming.
Context and header sorting both call `sort_by_column()`; selected-row sorting
replaces only the selected slots and includes processed moving-average speed.
`Renumber…` assigns or clears visible `order_number` and `stage_number` values
through the same scope, preview and confirmation workflow. These presentation
attributes are excluded from semantic fingerprints. Renumbering is METADATA,
not ORDER: it never invokes asset renaming or authored control-row relinking.
The separate existing asset reconciliation handles genuine structural/order
changes and never guesses ownership when geometry matches are ambiguous.
`Save Selected Tracks As…` deep-copies only the selected records, assigns the
copies order numbers from one, rewrites local media links for the destination,
and installs the new GPX atomically without touching source records.

The editor writes:

- one combined `.gpx` file in current table order
- `.bak` backup when overwriting an existing GPX file
- temporary recovery autosave at
  `/tmp/myCamino-GPXEditor-recovery.gpx`
- optional PNG map exports
- optional PDF report exports

Auxiliary windows must be tracked explicitly and closed during editor shutdown.
This includes plot windows, elevation profile windows, and inspector windows.
Do not rely on AppKit cleanup alone.

## Metadata and Sidecars

`plot_metadata_utils.py` provides JSON helpers and coordinate transforms shared
by plots, media, and the slide show.

Common sidecar patterns:

- `<image-or-video>.json`: media metadata from `GetGeoLocations.py`; retain
  the media extension in this name to avoid JPEG/video stem collisions
- `<plot>.json`: plot metadata from `gpx_tracks_table.py`
- `<projectname>-summary.json`: track summary used by control-file creation

Plot sidecars include enough information to map latitude/longitude to image
pixels. Media sidecars include filename, datetime, GPS, place, and extraction
debug/status fields.

### Dynamic Map Overlays

`map_overlay.py` is the renderer-independent boundary between generated
basemaps and visible route information. `MapOverlayScene` normalizes GPX
segments, media points, overlay mode, and header lines. It deliberately has no
AppKit, Matplotlib, GPX-parser, or tile-provider dependency.

Map sidecars with `background_only: true` describe
PNGs containing only basemap pixels and the existing reserved header area.
Their `overlay_geometry`, `header_lines`, and stage metadata are rendered by:

- `GPSTrackShow.draw_dynamic_map_overlay(...)` for Standard and Time-Lapse
  playback;
- the main GUI plot viewer for previews;
- the PDF Matplotlib path, which uses the same scene semantics while retaining
  vector lines and text at PDF resolution.

Unsupported or baked-route map assets are treated as missing.
`map_uses_dynamic_overlays(...)` accepts only `MAP_CONTENT_VERSION` and literal
`background_only: true`; it is used by launch validation, PDF reuse, map status,
media-map freshness, identity reconciliation, and manual acceptance. No baked
generation switch or legacy identity-upgrade path remains. Geometry, extent, provider, zoom, layout, and
background remain map-affecting; colors, widths, point styles, overview labels,
track-title choice, and header presentation are runtime overlay parameters.
`render_track_plot(..., defer_install=True)` stages a PNG until its final metadata
is ready. `write_plot_metadata` installs the pair with rollback through
`install_map_pair`; failed installs restore both previous files. The normal
missing-map workflow regenerates only requested assets, preserving tile-cache and
provider safeguards. Final PDF/manual PNG output continues drawing vector routes.

### Track Types and Stage Labels

`track_types.py` owns normalization, type colors, derived stage IDs and pure
numbering proposals. Standard GPX `<type>` preserves unsupported imported text
until explicit assignment. `mycamino_gpx_editor.stage_number` is optional and
falls back to the persistent Sort Order. IDs use bijective alphabetic suffixes
in complete-document Sort Order, including hidden tracks. Report subsets
never relabel IDs. PDF summary tables use one Track ID column, including for
singleton exported subsets; legacy Stage-column requests map to that column
without duplicates. Individual track-page titles retain their Stage naming.

An explicitly empty `stage_number` or `order_number` means unassigned. Legacy
`track_number_unassigned="yes"` is read and normalized to an empty order number.
`TrackRecord.nr` remains the immutable internal lookup key; `internal_id` exposes
it explicitly. GPX track extensions store `internal_id`, while the document's
editor extension stores `identity_version=1` and `next_internal_id`. The counter
never decreases during deletion, Undo, failed imports or recovery. Loading the
same document preserves IDs; importing into an existing document allocates fresh
destination IDs. Legacy files seed IDs from unique old order numbers when possible.
Normal Adventure saves, standalone Save and recovery persist the counter.
Visible numbers are read through `track_number`; selection-field input maps them
to immutable IDs. Numbering, identity and type metadata are excluded from
calculation fingerprints.
Unassigned stages never form a group or receive suffix IDs. PDF snapshots carry
assignment flags so older snapshot callers retain their default-number behavior.

Stage/type fields are excluded from processing and semantic fingerprints.
The GPX editor extension stores `hidden` and `count` independently. Without
`count`, an old `hidden=yes` becomes shown but not counted. `track_contributes`
is the common totals rule. Visibility and counting use compact Undo deltas;
their presentation metadata can be refreshed without rebuilding route geometry.
`TrackMetadataUndoEntry` stores small metadata deltas rather than point XML;
metadata changes reuse metrics and retained geometry. Numbering proposals reject
collisions with assigned visible numbers outside the scope before mutation;
unassigned fields do not reserve a number. All numbering changes are METADATA
only and leave open view identities, selection and geometry caches intact.

`cocoa_table_editing.py` provides shared text/combo cells for the track,
waypoint and control-file tables. After AppKit initializes the shared field
editor, they restore semantic text/background, caret, selection and typing
colors independently of selected/hidden row styling. Factories retain the
editable/selectable defaults of native table cells; column and delegate rules
still decide which fields may be edited. Display fonts and formatting remain intact.

`track_symbols.py` provides cached, font-independent vector paths for Cocoa and
Matplotlib. Pilgrimage playback retains the existing animated pilgrim artwork.
`timelapse.marker_source` defaults to `track_type`; `global` uses the unchanged
`timelapse.marker_style` value. Presentation metadata can be refreshed in current
map/derived sidecars without rendering PNGs or blessing unsupported maps.

`trackmaps.track_title` selects `endpoint_places` (default) or `track_name`.
`track_header_lines(...)` formats the chosen title and compact
`DATE · NN.N km - HH:MM h` subtitle, omitting the date when the Time-Lapse
clock is active. The sidecar-only place-name pass loads the compact track
summary, resolves each current track's start and end before media, and writes
`track_endpoint_places.start/end` into both fingerprint-matching map sidecars.
Map regeneration preserves this object only when the track fingerprint still
matches, preventing stale endpoint names from moving to edited tracks.

`GetGeoLocations.py` reuses `#MediaMap:` as the first-class media-stage format.
When no `TracksSummary` is supplied, all dated groups are media stages and
`create_media_overview_for_records(...)` produces a shared overview from their
available GPS coordinates. Media map sidecars store ordered `media_points`
with optional source names and times. No synthetic GPX file is created and GPX
processing is not invoked. The GUI's Media-only Create/Update/View path reads
the active control file once and rerenders only its overview and media-map
specifications.

`render_media_map_specs(...)` accepts either one `map_layout` or a
`map_layouts=("standard", "time-lapse")` sequence. Guided first creation uses
the sequence and per-layout render signatures. In Time-Lapse playback,
`placement_obstacle_points(...)` falls back from animated route points to all
sidecar `media_points`/`overlay_geometry` points before calculating route-free
placement rectangles. Adventure parameter schema 2 removes the redundant
media-dot size; the GUI passes twice `slideshow.marker_radius` as the diameter.
The old default orange migrates to blue while custom colors are preserved.

`validate_media_sidecar(...)` is the common read boundary for metadata
consumers. Fresh metadata extraction is restricted to Create, Update Control
File, explicit sidecar migration, and explicit `--ignorejson` maintenance runs.

Selective media analysis uses `analyze_media_updates(...)`; the public GUI
workflow wraps it with `analyze_control_file_updates(...)` and commits through
`commit_control_file_update_plan(...)`.
`discover_media_update_candidates(...)` first finds imported, missing, invalid,
legacy-unsigned, and signature-changed media without extracting metadata.
Analysis is side-effect free and extracts only automatic candidates
or files deliberately chosen for rechecking. It reads the compact track summary once and
uses `LazyTrackGpsResolver` without parsing GPX. The commit reuses the normal
classification functions, ignores unchecked `MediaUpdateItem` objects, stages
affected media maps, backs up replaced files, and replaces the control file last.
Legacy verification recommends targeted reverse geocoding only for new or
changed GPS, or for an existing place whose lookup coordinate is stale; an
unchanged GPS without a place remains for the place-name phase of Update
Metadata Extraction.

Newly generated sidecars may contain `source_file_signature` (size and
nanosecond mtime), `datetime_source`, and `metadata_updated_at`. Reverse
geocoding writes `place_coordinate`; a place is stale when this coordinate is
farther from the current GPS than `locations.reuse_radius_m` (150 m by
default). The same threshold is passed to selective analysis, lazy track-time
GPS inference, and the sidecar-only place-name pass. Accepted coordinate
changes retain the place and rewrite `place_coordinate`. Legacy sidecars
without signatures are extracted once to establish freshness; signed current
sidecars remain source-of-truth inputs.

## Developer Notes

- Prefer internal Python calls for `GetGeoLocations.py` and
  `gpx_tracks_table.py`.
- Keep `GPSTrackShow.py` isolated as a subprocess.
- Use AppKit on the main thread for UI changes.
- Long operations should run in worker threads and update the GUI through
  `performSelectorOnMainThread...`.
- Use progress bars only while long operations are active.
- Control-table previews are generated by `control_preview_cache.py`. ImageIO
  downsamples originals to a Retina-ready 144-pixel PNG on one of two workers;
  AppKit only loads that compact result on the main thread. Requests are
  limited to the visible table neighborhood, deduplicated, and cancelled when
  they move out of range.
- The disposable preview cache lives in
  `~/Library/Caches/myCamino/control-previews/`, uses source path/size/mtime in
  its versioned key, retains 256 AppKit images in memory, and prunes disk use
  from 256 MB to 192 MB. A completed thumbnail reloads only its preview cell.
- Maintain compatibility between sorted-list parsing in `GPSTrackShowGUI.py`
  and sorted-list writing/merging in `GetGeoLocations.py`.
- Avoid changing the default GPX path after the user manually edits the GPX
  field.

## Historical weather enrichment

`historical_weather.py` is a sidecar-only Open-Meteo client. It groups media
within 100 m and 10 minutes, batches representative coordinates by UTC date,
uses mixed hourly interpolation, and atomically patches only the `weather`
object. Sidecars are the persistent cache; playback performs no weather network
access. The request function is injectable so automated tests use deterministic
responses. Time-Lapse retains the latest reached snapshot for at most one hour
of reconstructed media/track time.

## Packaging

Use `./build_dmg.sh` to build the distribution from the CLI. It performs syntax
checks, builds the slide-show player, builds the standalone GPX editor app,
builds the main GUI app, creates the DMG root, writes the DMG, and verifies it.

For a complete tested release, use:

```bash
./release.sh -m "Describe the stable release"
```

`release.sh` shows the current branch and worktree, asks for confirmation, runs
`git diff --check` and the complete unit-test suite, calls `build_dmg.sh`, then
stages all repository changes, commits them, and pushes the current branch to
its configured upstream. After that push succeeds, it calls
`scripts/publish_website_release.sh`, which uploads the verified DMG, validates
its size and SHA-256 on the server, registers its metadata, and atomically
changes the protected website download to the new artifact. Use `--yes` for a
non-interactive invocation. The DMG also remains at
`dist/myCamino-GPS-Track-Show.dmg`; `dist/` is ignored and therefore the binary
is not pushed to GitHub. A failed test or DMG build occurs before Git staging
and prevents the commit.

Relevant specs:

- `GPSTrackShow.spec`: bundled slide-show player executable.
- `myCamino GPX Editor.spec`: standalone GPX editor app.
- `myCamino GPS Track Show.spec`: main GUI app with bundled player resources.
## Application news channel

`application_news.py` validates and retrieves the public version-1 feed at
`https://mycamino.heinofalcke.de/api/app-news/v1/`. It sends the application
version in a generic User-Agent but no persistent client identifier or Adventure
data. `cocoa_application_news.py` owns the process-wide asynchronous checker,
local `NSUserDefaults` read state, first-arrival alert, Dock badge, retained News
window, and native-menu entries. Automatic checks run at most once per 24 hours
and can be disabled without disabling manual checks. Attempts and successful
connections use separate `NSUserDefaults` timestamps: an offline attempt does
not retry on every startup, while the News window can still report the last
successful contact. Retrieval has a three-second network timeout and always
runs on a daemon worker; automatic failures create no alert or startup delay.

The Django `ApplicationNews` model supplies the feed. Its stable slug is the
client-visible identity; unpublished and future-dated rows are excluded. The
endpoint is deliberately read-only and publicly cacheable for 15 minutes.

Operators create and publish messages through the guarded Django management
command rather than editing the database directly:

```bash
python website/manage.py app_news list --all
python website/manage.py app_news put release-1-0 --title "myCamino 1.0" \
  --summary "The new release is available."
python website/manage.py app_news publish release-1-0
```

The FediOps **myCamino Website > Application News** page invokes this same
command on the deployed website. Its companion
`scripts/ops/mycamino_app_news.sh` wrapper provides list, draft, publish,
withdraw, and confirmation-protected delete operations from an administrator's
terminal. This separation keeps validation in the website application and
prevents the control panel from depending on the database schema directly.
