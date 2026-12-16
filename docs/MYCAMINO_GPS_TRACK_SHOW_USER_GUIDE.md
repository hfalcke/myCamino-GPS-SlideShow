# myCamino GPS Track Show User Guide

## Quick Start and guided demo

Choose **Help > Quick Start** for the short basic workflow. Packaged builds also
offer a guided demo on first launch. Choose **Start Demo** to build a disposable
St-Jean-Pied-de-Port to Roncesvalles Adventure from supplied inputs, **Not Now**
to defer it, or **Never Show Again** to suppress the startup offer. The demo can
always be started later with **Help > Start Guided Demo**.

The demo opens numbered Finder folders and asks you to drag the GPX track first,
then all photographs onto the Adventure Map. It deliberately uses the normal
drop, metadata, and control-file workflow. It does not open the Track Table;
the instructions only explain that tracks can be edited both on the map and in
the Track and Waypoint tables. Weather and place-name network enrichment are
disabled so the demo remains quick and private. Its temporary Adventure is not
added to Recent Adventures or crash recovery and is removed when myCamino exits.

The bundled photographs are reduced-quality copies licensed under CC BY 4.0;
the demo directory contains the attribution and exact asset manifest.

## Photo-Derived GPX Tracks

Use **Create Tracks from Photos** to open GPX Editor's **Add Media Points**
workflow. For a new media-only journey, the editor supplies an empty destination
track. With an existing GPX, select the destination track before adding media.
Only selected photos and videos are processed, current sidecars are reused, and
each accepted medium remains a raw linked waypoint. Save the edited GPX before
making it the Adventure's journey source.

## License and source code

myCamino is free and open-source software licensed under GPL-3.0-or-later.
Choose **Help**, then **License**, **Third-Party Notices**, or **Source Code** to
read the documents installed with the application. Release DMGs also contain
the exact source archive used for that build. Donations may be invited in the
future, but are voluntary and do not change available features or GPL rights.

The **myCamino** application menu provides the complete GPL, the limited Apple
App Store distribution exception, the draft App Store EULA, the Contributor
Agreement, and the third-party notices. Direct beta and DMG releases remain
governed by GPL-3.0-or-later. The App Store EULA is not active while it is
marked as a draft.

`myCamino GPS Track Show` helps you assemble one adventure from GPX tracks,
photos, videos, map images, geolocation metadata, and a final slide-show
control file.

An adventure is one project directory. The project directory contains all files
created or imported by the workflow.

## Adventure Map

The normal starting screen is the Adventure Map. Drop an `.adv` file or an
Adventure directory to load it. Existing tracks appear as a lightweight
overview and media are grouped into numbered location markers. Click a track
to select its Track Table row without changing zoom. Command-click a track adds
or removes it from the track selection. Selection stays synchronized with the
table and elevation profile. A short click on an already selected track chooses
a waypoint or moves a marked range's endpoint; Shift-click retains its marker
behavior. Hold a selected waypoint or segment to edit it, or start dragging
immediately to pan without changing selection. Media and information-box clicks
take priority over tracks underneath. Double-click a track to open the Track Table. From there,
double-click its row to open the Waypoint Table; the map context menu can open
either table directly. Nearby tracks remain visible but subdued. Double-click empty map space or press
`Cmd-0` to return to the complete overview. The map preserves geographic
proportions while resizing. The complete square world projection is surrounded
by an ocean-colored background in a wide window instead of stretching map
tiles; the added background is decorative and has no map coordinates. During
zooming, panning, track fitting, and Adventure loading, already loaded map tiles
remain visible at their correct geographic positions until sharper or broader
tiles replace them. The map therefore does not pass through a black frame while
the replacement tiles are loading.

Select a track or waypoint and choose **Start Slide Show Here** from the map's
context menu. A track selection starts at that track's beginning; a waypoint
starts at its timestamp. In Time-Lapse the walker starts at that exact time,
including within a shared-stage block. Standard playback starts with the next
applicable medium in authored control-file order. A waypoint without a timestamp
falls back to the track beginning. Normal saving and map-freshness checks still
run before launch; hidden tracks must first be shown or enabled for slideshow
playback in Settings.

Click a numbered media group to select all media in it. Command-click adds or
removes another group. Command-drag from empty map space to draw a black selection
rectangle and add the enclosed groups or thumbnails; a simple empty-map click
clears the media selection without changing selected tracks. Selected media have a red outline. Right-click a media
group to fit all selected media to the map or create a new track from their
GPS positions. The map context menu can hide all media icons and show them
again without changing the control file or media selection. Ordinary dragging
and two-finger scrolling pan the map. The four arrow keys move backward or
forward through whichever waypoint or media icon is selected; a newly selected
medium is drawn on top. If the destination is outside the current viewport, the
map pans just enough to reveal it without changing scale. Command-arrow selects
the previous or next visible track and fits it to the window. Option-arrow
continues to pan the map directly.

You may also drop GPX tracks, photos, videos, audio, a control file, or a media
folder. Fast media metadata preparation runs in the background and never
regenerates map images. The small activity indicator shows the current phase;
click it for the complete processing journal. Work that has not yet
been saved is regularly placed in temporary crash-recovery snapshots.

If no Adventure is open when GPX files are dropped, myCamino first explains
that a project folder is needed. You can name a new Adventure and select or
create its folder, open an existing Adventure instead, or cancel without
changing anything. The normal GPX import, autosave, and recovery mechanisms are
then used; this step does not create a separate kind of project.

myCamino also checks the active Adventure at startup and while it remains open.
After a newly copied photo or video has stopped changing, metadata is prepared
once. An existing edited control file is never changed silently: new media is
shown in **Review Control File Updates** first. If there is no control file,
myCamino creates an initial one from the available media and opens the editor.
Previously excluded media is remembered and is not proposed repeatedly.

Choose **myCamino > Settings** or press `Cmd-,` at any time, including before
creating an Adventure. Pre-Adventure changes remain in memory and are written
as the initial Adventure settings when it is created. The first genuinely new
medium that needs metadata also asks once whether historical weather should be
included. Free non-commercial retrieval needs no Open-Meteo account or API key.
Customer access requires an Open-Meteo account, a suitable paid plan, and an API
key, which myCamino stores in macOS Keychain. The answer is remembered and can
be changed later in Settings.

The native **Track**, **Media**, **Maps**, **Control File**, **Audio**, and
**Slide Show** menus expose the normal workflow directly, without showing the
Advanced Interface. **Adventure > Adventure Properties** edits the protected
name, project directory, description, and Intro title image. Contextual Settings
entries open the one shared Settings window at the appropriate section; the
canonical command remains **myCamino > Settings** (`Cmd-,`). The **Window** menu
shows tools you have opened, not internal preparation windows or retired
Adventures. Reopening Track Table or Settings from another interface returns
to the same document or draft. Closing a reusable tool hides it safely; it
can be restored without creating another copy. The Window menu
lists visible, hidden, minimized, processing, and unsaved windows and restores a
selected one. **Adventure > Advanced Interface** remains available for detailed
status and uncommon operations.

myCamino checks its project website at most once per day for published news and
update notices. A newly received item is announced once; unread items remain
visible as a count under **myCamino > News and Updates** and on the application
Dock icon. Opening the News window marks the downloaded items as read. The
request sends the application version but no installation identifier, Adventure
name, media, location, or usage information. Use **Automatically Check for
News** in the myCamino menu to disable or re-enable background checks; manual
checking remains available.
Checks run in the background with a short connection timeout. If there is no
Internet connection or the project website is unavailable, startup and all
other functions continue without an alert. The News window retains downloaded
items and shows a small line with the last successful server connection; a
temporary unavailable indication appears there after a failed manual check.

The map itself has no permanent button strip. Its transparent startup message
also reminds you that `h` opens a scrollable list of all Adventure Map and map
editing keys. The main shortcuts include `Cmd-O`, `Cmd-G`, `Cmd-E`, `Cmd-L`,
`Cmd-S`, `Cmd-,`, `Cmd-0`, Space, and `h`. A plain `q` closes the map and quits
when it is the last window; `Cmd-Q` always quits myCamino. Two-finger scrolling
moves the map in the same direction as your fingers, while dragging continues
to grab and move the map directly. Experts who prefer the former control-first
startup can pass `--full-gui`.

After installation, start the application by clicking the
**myCamino GPS Track Show** icon in Applications. Because the beta is unsigned,
macOS may say that Apple cannot check it for malicious software. Dismiss that
warning without moving the app to the Bin. Within about one hour, open **Apple
menu → System Settings → Privacy & Security**, scroll to **Security**, click
**Open Anyway**, authenticate, and confirm **Open**. After this one-time
approval, a normal click opens it. Only approve a DMG obtained from the official
myCamino website whose SHA-256 checksum matches the value published there. See
[Apple's Gatekeeper instructions](https://support.apple.com/guide/mac-help/open-a-mac-app-from-an-unknown-developer-mh40616/mac).

Experts working directly from the source code can instead use the command-line
interface (CLI):

```bash
./.venv/bin/python GPSTrackShowGUI.py
```

Experts can also preload a project:

```bash
./.venv/bin/python GPSTrackShowGUI.py --project-directory /path/to/project
./.venv/bin/python GPSTrackShowGUI.py /path/to/project
./.venv/bin/python GPSTrackShowGUI.py /path/to/project/adventure.adv
./.venv/bin/python GPSTrackShowGUI.py --full-gui /path/to/project
```

When a project directory is supplied, the GUI loads its most recently modified
valid Adventure file. If the directory has no Adventure yet, it opens the
directory as a new project.

## Basic Workflow

The normal order is:

1. Choose or create the adventure directory.
2. Enter the adventure title and optional description.
3. Confirm a detected GPX file, choose other GPX files, or select
   **no GPX file - use only photos**. One detected file is used directly;
   several detected files can be joined in the GPX Editor.
4. Confirm media already in the folder or import photos and videos.
5. The retained **Adventure Processing** window prepares metadata, optionally
   adds place names, generates both map variants, and then creates or reviews
   the control file. It keeps the output from every phase; **Skip** appears only
   during the slower place-name phase.
6. Existing edited control files are never replaced automatically. After maps
   are ready, choose whether to review an Update Control File operation.
7. Review and edit the control file.
8. Export a PDF track summary if desired.
9. Start the slide show.

Audio is optional. New Adventures start with **No Audio** selected, which
disables both music and narration and hides both playlist rows. Every project
has fixed `audio` and `narration` folders, recreated automatically if removed.
Clear **No Audio**, open either folder, and add supported recordings or folder
groups. Both selected playlists are saved with the Adventure.

In the **GPX Files** section, select **No GPX file - use only photos** when the Adventure has
no recorded GPX track. The GPX filename controls are then hidden and the
program builds journey stages from GPS positions stored with the photos and
videos. This choice is saved with the Adventure. If several GPX files are
selected instead, the GPX Editor joins them into one Adventure file and allows
individual tracks to be rearranged, split, joined, inspected, plotted, and
edited.

When exactly one GPX file is already present in a new project folder, the
Assistant offers that filename as the default. Continue accepts it immediately
without opening another chooser. Cancelling Choose or the GPX Editor leaves the
journey source unconfirmed.

Green check marks beside sections show that the minimum required step for that
section is complete. Red marks show what is still missing.

New Adventures also start with the **Assistant** enabled. Its yellow speech
bubble now contains recommended actions as well as an explanation. It guides
project directory and name, a GPX choice or the GPX section's explicit
**No GPX file - use only photos** option, explicit use or
import of media, smart metadata preparation, combined control/map creation,
and the first slide-show start. When existing media is found, three radio-style
rows offer Use Existing Media, Import More, or Not Yet, followed by one
Continue button. Return activates the recommended choice. Click
its `x`, or clear **Assistant** in the header, to disable it for the active
Adventure. Choices and completed steps are saved automatically.

## Adventure Section

Use this section to choose the project directory and describe the adventure.

Controls:

- Project directory field: type or choose the adventure folder.
- Folder icon: opens a directory chooser. A missing selected directory is
  created when selected.
- Adventure name: a menu of the Adventures in the selected folder. A new name
  is editable until it is first committed. Existing names are protected; click
  **Edit** before deliberately renaming or copying an Adventure.
  Selecting one loads it immediately. A folder with one Adventure opens it
  automatically; with several, **Open Adventure** lists their names and filenames
  and offers **Open Selected** or **Cancel**.
- Description: optional two-line description.

Files created:

- `<projectname>.adv`: adventure settings file. This is JSON content with a
  `.adv` extension.

The `.adv` file explicitly stores its project directory, GPX filename, active
`.lst` file, generated map family, settings, description, import directory, and
last stopped slide-show position. After creation or loading, every relevant
change is saved automatically.

Moved, copied or renamed project folders open their existing `.adv` files in
place. myCamino corrects the saved folder and project-local absolute references
without creating another Adventure, renaming assets, or clearing Continue
positions. The Adventure name and internal filenames do not need to match the
folder name. External references stay external, and another existing copy is
not modified. If the corrected location cannot be saved, the Adventure opens
with corrected in-memory paths and a warning; normal Save/autosave retries.
Recent Adventures remembers the selected `.adv`, so choosing that entry opens
it directly. Opening a folder with multiple Adventures always asks which one.

In an empty folder, confirm the suggested Adventure name to create the first
`.adv`. Committing a changed name for an existing Adventure offers **Rename**,
**Copy**, or **Cancel**. The related-files checkbox is enabled by default and
renames/copies GPX, control list, overview, summaries, and all Standard and
Time-Lapse maps consistently. Photos and videos remain shared. Turning
the checkbox off intentionally shares GPX, list, and maps; the GUI warns before
an operation modifies data used by another Adventure. A related-data Rename is
refused while another Adventure shares those files; use Copy or turn off the
related-data option instead.

### Adventure Settings

Press the gear immediately left of the myCamino logo to open **Adventure
Settings**. Choose a section in the left sidebar. The right side shows each
setting together with a short explanation.

- Common settings are visible initially. Enable **Show Advanced Settings** for
  technical GPX, PDF, request, cache, and custom map-server controls.
- The reset arrow beside one row restores only that setting. **Reset All**
  restores all parameter defaults without changing project files or names.
- **Apply** validates, applies, and auto-saves the draft to this adventure.
  **Cancel** discards the draft.
- When Settings was opened with `s` from a running dual-screen show, Apply
  returns focus to the player and restores the same windows and fullscreen
  arrangement that were active before Settings opened.
- Invalid entries are explained at the bottom and disable Apply.

Settings cover Standard and Time-Lapse playback, Track Map appearance and
ordering, GPX processing, PDF output resolution, place-name lookup, and map
providers. Interactive GPX Editor maps and generated PNG/PDF maps have separate
provider choices. Public OpenStreetMap remains the interactive default and may
also generate one manually selected map plan, but it is never used for an
automatic whole-project download. Geoapify is the recommended production
provider; Thunderforest, Stadia, Esri, and Custom XYZ are also available. Before
the first automatic Map Generation, myCamino offers these services in a guided
setup. For Geoapify, Thunderforest, and Stadia it opens the provider's official
account page, validates the pasted API key with one small map request, and stores
the key in macOS Keychain. Esri and Custom XYZ transfer to Map Service Settings
for manual configuration. **Manage Map Provider...** reopens this setup later.
The chosen provider becomes this Mac's default for new Adventures, while each
Adventure can override it. API keys are never stored in an Adventure and must be
entered again on another Mac when they are not available in that Mac's Keychain.
A custom provider requires an HTTPS tile address containing
`{z}`, `{x}`, and `{y}`, plus attribution. Numerical settings can be typed or
adjusted with the adjacent up/down stepper. All providers share a persistent
tile cache; public OSM tiles are retained for at least seven days.

GPX Processing separates horizontal smoothing (default 10 m), retained-point
spacing (10 m), and elevation smoothing (50 m). Horizontal/vertical uncertainty
limits default to 10/20 m, and HDOP/VDOP limits to 20/20. Missing quality data
is accepted. Setting any individual smoothing, spacing, or quality limit to
zero disables it. The same processed geometry drives statistics, generated maps,
PDFs, timing, and Time-Lapse motion; the original GPX points are not rewritten.

The Time-Lapse **Moving marker** setting offers the animated walking pilgrim,
bicycle, car, airplane, and traditional arrow. The pilgrim is the default. It uses a
standing pose while the GPS marker remains within the screen-scaled motion
tolerance, then resumes its walking cycle from frame 3. At the start of each
stage it adopts the fixed arrow angle and is mirrored when necessary so that it
faces from the stage start toward its end. The overview keeps an arrow when the
pilgrim is selected; transport symbols appear on both stage and overview maps.

**Show elevation profile** is enabled by default. With one window, every
GPX-backed stage retains the existing introductory profile phase. With a
separate map window, the profile instead remains visible throughout the stage
on the map that does not display photos or videos. It is placed in the largest
route-free area. A solid red dot follows the Time-Lapse pilgrim and a red ring
marks the currently displayed photo or video. Its vertical axis follows the
track minimum and maximum with five percent headroom rather than starting at
zero. The first use creates a PNG under `trackimages/elevation-profiles`; later
shows reuse it until the track or its GPX processing settings change. Press
`e` during a show to toggle all elevation-profile displays for the session.

**GPS route tracking** is also enabled by default. During Standard
playback with a separate map window, photos and videos retain the selected
Blend, Fade, Switch, or other transition while the second display uses the
roomier Time-Lapse map and moves the route marker according to recorded track
times. Photos have the configured minimum duration; videos hold the route until
they finish. Press `g` to toggle GPS route tracking for the running show. It has no
effect when only one slideshow window is available.

The Locations radius groups nearby GPS positions under an already determined
place name. A larger radius reduces the number of lookups and can speed up
place-name extraction, while a smaller radius gives more locally specific names.

Changing a map-rendering or GPX-filtering setting marks affected maps or the
track summary as needing generation/update. Slide-show and place-name settings do not
force map recreation. Keyboard changes made while a slide show is running are
temporary and do not overwrite the saved project settings.

Main controls:

- Assistant, beside Help: show or hide the guided next-step bubble for the
  active Adventure.
- Help, beside Settings in the header: show the workflow and files used by the
  program.
- Quit: flush any pending auto-save and quit. If writing fails, the program
  offers Retry, Quit Without Saving, or Cancel.

## GPX Files Section

Use this section to select, edit, summarize, and plot the GPX tracks.

Controls:

- GPX file field: editable menu of `.gpx` files in the project directory, or
  selected input files before editing.
- Choose: select one or more `.gpx` files.
- Folder icon: open Finder for GPX files in the project directory.
- Add & Edit Tracks: opens `myCamino GPX Editor`.

Behavior:

- In a new project containing GPX files, **Choose** first offers all detected
  files as the default selection. One file is used directly; several files are
  opened together in the GPX Editor.
- If one existing GPX file in the project directory is selected, the GUI uses
  it directly.
- If a GPX file outside the project directory is selected, the GUI asks whether
  to copy it into the project directory.
- If multiple GPX files are selected, the GUI opens the GPX Editor so you can
  produce one combined GPX file.
- If the selected GPX file does not exist, the GPX Editor opens with the default
  output file.
- If the GPX file directory does not exist, the GUI shows an error.
- When the GPX Editor saves, the GUI immediately returns control and updates
  compact summary plus per-track derived geometry/timing data once in the
  background. It never downloads maps as part of Save.

The summary line shows the number of tracks, track/date range information, how
many track plot images exist, and whether an overview plot exists.

## Maps Section

Map Generation normally runs automatically after media have been accepted or
imported and their metadata has been prepared. It maintains one shared overview
plus Standard and Time-Lapse variants for every required GPX or media stage.
Only missing or outdated maps are rendered.

Automatic project generation requires a configured production provider. With
Public OpenStreetMap selected, missing maps remain pending and the GUI directs
you to choose a production provider or manually generate one selected overview
or stage (both Standard and Time-Lapse variants are produced together). Provider
setup may be deferred; this retains policy-limited OSM access but does
not enable automatic whole-project downloads. Every installation uses the
user's own hosted-provider account and quota; myCamino does not distribute a
shared API key. Before a manual OSM request, a confirmation reports estimated required, cached, and
downloadable tiles. HTTP
403 blocks stop the provider job without retry; HTTP 429 responses report the
provider's delay. Existing map images remain usable while changed tracks are
clearly marked outdated.

Newly created maps separate the downloaded basemap from the route and header.
The PNG stores the basemap pixels; Standard maps include their normal title
margin while Time-Lapse basemaps fill the frame. The slideshow, map viewer, and
PDF export draw routes, location dots, endpoints, and titles from the matching
map information. Therefore changing route colors, line widths, point styles,
or header visibility in Settings no longer requires downloading the basemap
again.

GPX-stage maps reserve a 25% taller black header. By default their title uses
the reverse-geocoded start and destination of the track (`PLACE1 - PLACE2`);
**Settings > Slide Show > Header > Track title** can instead select the GPX track
name. If either endpoint name is unavailable, the GPX track name is used as a
safe fallback. The subtitle shows
`DATE · NN.N km - HH:MM h`. During Time-Lapse, an active clock removes the
repeated date and leaves `NN.N km - HH:MM h`, with the current place on the
third line in the same subtitle size.

**Slide Show > Header > Remove track name prefix** removes exact leading text
from GPX track names in the shared stage headers. Matching is case-sensitive;
include a trailing space if it is part of the prefix. Endpoint place names are
not changed. **Diary Export > Remove track name prefix** is independent and sets
the default for the Export window's per-report prefix field, including report
titles and map labels. These controls do not rename tracks or map files and do
not regenerate maps. Existing Adventures inherit their former Map Generation
prefix in both settings; that control is no longer shown under Map Generation.

**Slide Show > Header > Title number** offers None, Stage number (the default),
or Track ID. **Number format** chooses `7. Title` / `7b. Title` or `#7 Title` /
`#7b Title`, without leading zeros. The active track supplies the title on both
maps and media. These are display choices only and never change filenames.

### Track-ordered stages and media outside track times

New control files follow the current Track Table order, including tracks recorded
on different dates. Consecutive tracks sharing a Stage form a playback block.
They use one shared stage map; returning to that Stage later shows the same map
again. Tracks outside the current block are gray, without becoming hidden in the
editor. Command-arrow navigates blocks; each block receives the configured
Time-Lapse motion duration. Each member retains its own clock and route timeline.

Stage statistics combine the members of the entire Stage with both Show and Count checked,
not only the current block. **Include hidden tracks in slideshow** defaults off:
hidden tracks and reliably associated media are omitted, including all-hidden
stages. When included, hidden routes stay gray and do not enter the totals.
Shown tracks with Count unchecked still play normally and use dashed routes
in their transportation color; their distance does not increase journey totals.

Media is first matched to individual track time ranges. Remaining same-date
media before the earliest track start, after the latest end, or between tracks
stays with that Stage and is shown without walker movement at the corresponding
boundary. If several Stages qualify, the nearest time boundary wins; GPS resolves
time ties, and ambiguous media remains separate. The previous/next-day attachment
rule is retained for dates without tracks, including its endpoint-distance limit
of half the track length. Remaining media forms independent date blocks.

Shared maps can expand by at most 20 percent at each edge to include nearby GPS
positions of attached out-of-track media. Distant photos still play with their
Stage, but do not enlarge the map or acquire an artificial on-map marker.

Older control files remain playable unchanged. Previously all media on a track
date was collected into a date section; the new generator explicitly separates
track, before/after/between, adjacent-day and leftover media. **Review Control
File Updates** previews conversion to the new shared-stage structure before
changing an existing file. Playback never silently sorts authored rows.

The Control File editor's **Track** column shows each assigned track's ID,
name, and hidden status. **All Tracks** is the default; **Visible Tracks Only**
filters the editor without changing the saved file. Hiding a track in the
Track Editor does not remove its photos from the Control File. **Include hidden
tracks in slideshow** controls playback separately and does not re-enable
rows explicitly disabled in the Control File. To clean up duplicate date
headers from earlier imports, use **Remove Redundant Date Rows…** in
**Review Control File Updates**. That action does not prepare maps.

If a generated shared-stage block is missing route entries for a visible member,
Start opens **Review Control File Updates** rather than silently parking its
marker or downloading maps again. The proposed repair restores unambiguous
missing route entries without moving media or directives; apply it to continue
the requested start. Explicitly disabled route entries remain disabled.
Directional markers use the pilgrim's stable start-to-end heading for each
active track, rather than turning or flipping with individual GPS samples.
Vehicles account for their artwork's facing direction. Symbols stay offset
from the position dot so that both remain visible.

Under **Settings > Map Generation**, **Journey source** controls how stages are
formed:

- **Automatic** uses the selected GPX when one is available and otherwise uses
  media locations.
- **GPX tracks** requires a GPX file and retains the traditional workflow.
- **Media locations** groups media by local calendar date even if a GPX file is
  present.

For media stages, **Media route display** offers **Photo dots**, **Interpolated
line**, and **Hidden**. Photo dots are the default because they represent
measured locations. An interpolated line only connects successive photo
locations and must not be interpreted as a measured walking route.

### Adventures Without a GPX Track

1. In the Assistant choose **no GPX file - use only photos**.
2. Accept media already in the project folder or import more.
3. Metadata preparation starts automatically. Keep **Add place names** selected
   unless you only want metadata; current sidecars are reused and only missing,
   invalid, or changed metadata is extracted.
4. Map Generation starts automatically. Media are grouped by date and the
   program creates one overview plus Standard and Time-Lapse variants for every
   located stage.
5. Choose **Continue** to create the control file.
6. Start the slide show or choose Later. The initial style defaults to
   Time-Lapse and can be changed in Settings or during playback.

Media without GPS remain in their date section but do not create a dot. A
media-derived Time-Lapse stage is static: it shows media positions and the
current media marker but does not pretend that a measured GPX route exists.
Media position dots are vivid blue with a white edge and use the same visible
radius as the moving slide-show marker. If cached free-corner information is
missing, all media coordinates in the map sidecar are used as placement
obstacles so framed media avoids the known locations.

Controls:

- Generate and Update Maps: open a selection window with missing or outdated
  stages preselected. Selecting a current stage deliberately regenerates it.
  Standard and Time-Lapse variants are always generated together and directly
  after one another.
- View Maps: view the overview followed by Standard and Time-Lapse maps paired per
  stage. This reads the existing control-file and compact-summary references;
  it does not reprocess the GPX file.
- Folder icon: open the `trackimages` folder in Finder.
- Track ordering is configured under **Settings > Map Generation**. Choose
  `date` or `track number` for generated map order and control-file insertion.
- Cancel: shown only while map generation is running.

Files created:

- `trackimages/`: subdirectory in the project directory.
- `<projectname>.png`: overview map image.
- `<projectname>.json`: overview map metadata sidecar.
- `<projectname>-summary.json`: track summary used later by the control-file
  section.
- `0001_...png`, `0002_...png`, etc.: centered Standard per-track maps.
- `0001_...-timelapse.png`, etc.: Time-Lapse maps shifted to leave a large
  practical route-free area for photos and videos.
- Matching `.json` files: timing, map coordinates, track identity, and cached
  route-free placement rectangles. The player compares the four corners with
  center-left, center, center-right, top-center, and bottom-center, then uses
  the position that displays each photo or video largest without covering the
  route. It recalculates the rectangles only when cached data is missing or
  invalid.

The summary and map sidecar files store separate versioned identities for route
geometry and for timing/elevation data. Map images depend only on processed
route geometry. Renaming, renumbering, copying a project, or harmless GPX XML
normalization therefore does not redraw an unchanged map. The map-selection
window opens immediately, then myCamino verifies old sidecars against current
geometry in the background and repairs unique matches without downloading
tiles. The window remains movable and can cancel this analysis. The overview is still
updated when the complete route set or its extent changed.

Media sidecars use the file's full SHA-256 content identity in addition to the
quick size and modification-time signature. A Finder copy with an altered file
date is hashed once; matching content reuses the existing date, GPS, place name,
and provenance. Existing current sidecars are indexed incrementally in the
**Indexing media identity** phase. This phase reads files but does not extract
EXIF data or repeat place-name lookups.

When maps are created or updated, obsolete numbered track-map files in
`trackimages/` are removed only within the active map family and if they no
longer match any current GPX track or any control-file reference. Hidden control
rows and their Time-Lapse partners remain protected. The
same check removes obsolete media-stage maps from the active Adventure's map
family. The overview, summary, other Adventures, and unrelated files are not
removed.

If a control file still uses older map filenames, automatic slideshow preparation
checks the current missing/stale maps rather than repeatedly doing nothing.
It then offers **Review Control File Updates** before playback. Accept the map
reference changes and start the slideshow again; authored rows are never silently
rewritten. A map that remains unavailable after preparation stops playback with
an explanation instead of starting another repair loop.

Generate and Update Maps window:

- Opens when you press **Generate and Update Maps**.
- Initially shows `Analyzing track N of M`; selection and Generate become
  available when this background check finishes.
- Shows overview as number `0` and all tracks as numbered rows.
- Rows marked with `*` need update.
- Missing or outdated maps are preselected and listed in the Range field.
- You can regenerate all maps, select rows manually, or type a range such as
  `1,2,3-6,8`.
- Manual row selection automatically disables the all-images checkbox.
- **Mark Selected Up to Date** accepts existing selected maps without redrawing
  them. It is useful after changing providers when older maps should retain
  their original appearance. Only maps whose geometry, media positions, and
  required sidecar structure still match are accepted; missing or genuinely
  changed maps remain marked for generation. Original provider attribution is
  preserved.
- For more than one map with Public OpenStreetMap selected, choose a configured
  production provider or **Use Cached OSM Tiles Only**. Cache-only mode sends no
  network requests and stops safely if a required tile is missing. GPX Editor
  map views remain available as interactive, explicitly requested plots.

Plot viewer window:

- Opens while plots are created and updates after each new image.
- Also opens from Track images View.
- Arrow keys move through images.
- `h` toggles help.
- `q` hides/closes the viewer.
- The window keeps the image aspect ratio while resizing.

## Media Section

Use this section to import and inspect the media files for the adventure.

Controls:

- Import: choose images and videos to import into the project directory.
- View: open the project media browser.
- Folder icon: open project media in Finder.
- Update Metadata: refresh only missing, invalid, or changed
  companion metadata. The button is separated at the right of the section
  because it is a maintenance action rather than an import/view action.
- If current Track Map sidecars are missing start or destination place names,
  the Photos and Map Generation status lines report the number missing and
  **Update Metadata** receives an `*`. Run it again to continue the
  place-name pass. Completed endpoints are retained and each completed track is
  saved immediately.
- Add place names: selected by default; after metadata preparation, obtain
  readable names for stored GPS positions. For GPX Adventures this resolves
  each track's start and end first and stores those names with both map
  variants, then processes the media. These endpoint names provide the default
  stage titles.

Existing valid place names are retained. If GPS changes sufficiently, its old
place name is invalidated automatically and can be looked up again. For a
deliberate complete metadata rebuild, remove that media file's companion
metadata file in Finder and run **Update Metadata**.

Files created:

- Imported image/video files are copied directly into the project directory.
- A file already present under the destination name is reported as
  **Skipping existing** and is not copied or counted as newly imported.
- Existing files are skipped so duplicates are not imported.
- Companion metadata files are prepared when media is added and can be refreshed
  with **Update Metadata**, **Create**, or **Update Control File**.
  Opening the media browser never scans the media or creates metadata.
- When companion metadata is created, the embedded exposure timestamp is
  preferred: the original photo time first, then the camera-supplied creation
  time, followed by a GPS timestamp when available. Generic video-track dates,
  Spotlight, and filesystem dates are used only as fallbacks.

Media browser window:

- Shows media files in the project directory.
- Columns include included status, type, metadata status, name, time, GPS, and
  place.
- Metadata status is **Available**, **Missing**, or **Invalid**. Every media file
  remains visible; date, GPS, and place stay blank when its metadata is not
  usable.
- Missing dates are sorted after valid dates. The browser never substitutes a
  file creation or modification time.
- Sort rows by clicking a column header.
- Double-click a row or press View to open the media viewer.
- The normal **Update Control File** workflow analyzes clear changes automatically.
  Use **Choose Other Media...** only when you deliberately want to re-read an
  otherwise unchanged file.

Media viewer window:

- Displays one image or video.
- Shows filename, creation/taken date, GPS coordinates, and place name when
  available.
- Arrow keys move backward and forward.
- `i` toggles the information overlay.
- `h` toggles help.
- `f` reveals and selects the current file in Finder.
- Right-click a photo or video to see the available commands and shortcuts.
- `s` toggles sorting between filename and creation date.
- `q` closes the viewer.

The status line below the buttons shows how many photos and videos are present.

## Control File Section

This section creates and edits the file that tells the slide show what to show
and in what order.

Controls:

- Control file: editable menu of `.lst` files in the project folder. Select an
  existing list, or enter the name that **Create** should produce.
- Create: run geolocation/metadata processing and create the sorted control
  file.
- Edit: open the editable control-file table.
- Update Control File: check Track Map references and media together. It adds,
  replaces, or removes map references that no longer agree with the current
  generated maps, inventories newly discovered media, finds missing, invalid,
  legacy, or changed metadata, and shows one review before writing. **Add**,
  **Update Metadata**, and **Move** are independent choices. It does not render
  maps; use **Generate and Update Maps** for that.

During **Create** and **Update Control File**, a photo or video without embedded
GPS can receive a position from its exposure time. The program first compares
that time only with the start and end of each stage. If it falls inside exactly
one stage, the two surrounding timed track points are loaded from the current
map information and the position is interpolated. Media outside a stage,
inside overlapping stages, or associated with missing/outdated maps is left
without GPS rather than guessed. **Generate and Update Maps** makes its timing
information available again.

The inferred position is saved in the media's companion metadata together
with the source stage. A real camera GPS position is never replaced. If the
source track later changes, Create or Update Control File refreshes only positions
that were previously inferred. Place-name extraction from **Update Metadata
Extraction** does not scan tracks; it uses the position already stored with
each medium and obtains a readable place name from it. It also never re-reads
the media through Spotlight or ExifTool.

During Create and Update Control File, media from a date without its own track can
be associated with a stage on the next or previous day. With GPS data, the
location must be within half the stage length of the appropriate start or end
point. Without GPS data, the date alone is used. The list labels these sections
as **Day before** or **Day after**. Media that does not qualify remains in a
date-sorted section for manual placement.

After this assignment, the program makes a location map for every remaining
date group that contains at least one usable photo or video position. The map
shows the date rather than a track name and is inserted at the date's proper
place in the show. Day-before and Day-after groups always stay attached to
their track. Media without any usable position remains in a mapless date
section. These generated maps are stored in the `trackimages` folder with
names ending in `-media-YYYY-MM-DD.png`.

Like track maps, location maps have Standard and Time-Lapse versions. Map
Generation always maintains both variants together. Time-Lapse versions shift
the mapped positions at the same scale to maximize useful free space for
framed media. They appear as **Media locations** in the Generate and Update
Maps list and receive an `*` when either required version is missing or out of
date.

In the editor, a location map has type `LOC`. During Time-Lapse playback it is
a static stage: there is no walking pilgrim, but every displayed image or video
is marked on the location map and, when visible, on the overview. The marker
uses a fixed arrow so it is easy to find. The framed image or video is drawn
above map markers and may cover one when the selected corner overlaps it.

While the control-file table is edited, the program regularly writes recovery
copies in a private backup folder. If the application or computer stops before
Save is pressed, reopening the list offers to restore the latest edits. Save
updates the real control file and clears the active recovery copy.
Closing the editor with unsaved changes offers **Save**, **Don't Save**, and
**Cancel**. This check also runs when quitting the main application.

The search field at the top right finds text or numbers anywhere in the saved
control-file rows, including filenames, times, GPS coordinates, place names,
and map directives. Use its up/down arrows to move through the matches.
`Command-F` focuses the search and advances to the next match;
`Shift-Command-F` moves to the previous match. Search wraps at both ends.

Right-click a table row to Delete, Cut, Copy, Paste, Preview, or Open in
Finder. Finder opens the containing folder with the selected image, video, or
map file already highlighted. The **Previews** popup at the top left offers
**Off**, **Small**, **Medium**, and **Large**. Off keeps every row compact and
is the default on first use. The other choices enlarge only rows that can show
a preview; directive and date rows remain compact. The choice is remembered
for the current macOS user.

Music control uses separate `MUS` rows rather than an extra column. Slide-show
flow and timing use `CTL` rows. Press **Insert Row** or Command-I, choose the
desired Type, and enter the comma-separated commands in **File / Date / Map**.
A nonmodal command reference opens for a `MUS` or `CTL` row. The music reference
is also available from the small **Help** link beside **No Audio** in the main
window. The filter popup offers All Rows, No Media, Media, Maps,
`MUS - Music control`, `CTL - Slide-show control`, each individual
image/video/map type, and Date. **Reset Filter** returns to All Rows. The selected row remains visible
where possible; otherwise the nearest preceding matching row is selected.
Filtering never changes the saved row order, and search uses only visible rows.

Press **Choose** in the main window's Start Slide Show section to open the
control-file editor. **Start Slide Show Here** is available both at the bottom
and in the row context menu. **Jump to Show** immediately selects the latest row reported by
the running player and then follows playback. In a filtered view it follows the
nearest preceding matching row, such as the current Track Map or Music command.
While following, selecting one different row jumps the running slide show to
that exact control-file location and following continues from there. Editing a
cell or selecting multiple rows stops following; press **Jump to Show** again
to return to the live position.

The compact Type column shows only its short code. Its dropdown menu shows both
the short type and its meaning, for example `TRK - Track map` and
`MUS - Music control`. Saved directives use the corresponding full keyword,
for example `#MUSIC` for `MUS`, `#CONTROL` for `CTL`, and `#Track` for `CTX`.

Press `h` while not editing text, or click the question-mark button beside
**Close**, for **Control File Help**. It lists every row type, editor shortcuts,
and directive syntax. The retained, scrollable help window stays open until
closed; closing the control editor hides its help as well. While editing a
cell or the search field, `h` remains ordinary text input.

`CTX` means **context** and represents a structural `#Track` row, such as
`#Track: internal_id=9`. It selects the active track within a shared stage map
and the context for following media; it does not display a second map.
`internal_id` is the permanent track identifier stored in the GPX extensions,
unique within that document. It is not the table row, editable Sort Order,
Stage Number, or displayed Track ID such as `7c`. Sorting, hiding, and
renumbering do not change it, and deleted IDs are not reused for other tracks.
Normally leave these generated values unchanged and use **Track Table &
Editor** to change stages or visible numbers.

While a table cell is being edited, both Command-C/X/V and Control-C/X/V act
on the text inside that cell. With no active cell editor, the same shortcuts
copy, cut, or paste complete selected rows.

When the media viewer moves with the arrow keys, the corresponding control-file
row is selected and scrolled into view. Videos open at their first frame in an
embedded player with native playback controls. Space or Return toggles
Play/Pause.

Files created:

- The selected `.lst` name: final slide-show control file.
- `<mediafile>.json`: metadata sidecar for each photo or video, including the
  original extension, for example `IMG_4104.mov.json` or
  `IMG_4104.jpeg.json`.

The status line below the buttons says either `No control file available yet`
or shows statistics such as number of images, videos, track maps, date rows,
whether an overview map is present, how many images have place names, and the
last modification date.

Adventure Processing window:

- Is reused for metadata, place names, map generation, and control-file work.
- Keeps phase headings and prior output so the whole operation can be followed.
- Shows the active phase, progress, and current filename in its title.
- Reports extracted dates/GPS values, skipped files, map work, warnings, and
  control-file actions.
- Always scrolls to the latest line.
- Cancel remains available throughout processing and preserves completed
  metadata and maps.
- Skip appears during place-name extraction and omits only that phase for the
  current run without changing the selected Add place names option.
- Close becomes available after completion.
- The progress bar in the main window is shown only while useful.

If the track summary JSON does not exist, the GUI asks whether to run plot
creation first or continue without tracks.

## Control-File Editor Window

The Edit button opens the slide-show control-file table.

Rows can be:

- `IMG`: image.
- `VID`: video clip.
- `MAP`: overview map.
- `TRK`: track map.
- `BEF` / `AFT`: legacy maps for media before or after a stage.
- `CTX`: member of a shared stage, identified by its stable internal track ID.
- `DAT`: date section row.

When you open an older list with **Control File > Edit Control File**, myCamino
checks for redundant track-context rows in the background. The status at the
bottom of the editor explains if the check is waiting or cannot proceed. Safe
changes open **Review Control File Updates**. **Cancel** leaves the list unchanged.
Rows needed for authored timing or map coverage stay in place. New lists
use a plain `#Track: internal_id=N` once for each member in a playback block.

Table features:

- Scrollable vertically and horizontally.
- Off, Small, Medium, and Large thumbnail previews.
- Previews appear progressively without blocking scrolling. Compact cached
  thumbnails are reused when the editor is opened again.
- File date column from media or track sidecars.
- DAT rows are bold.
- MAP and TRK rows are italic.
- Rows are selectable.
- Drag rows to reorder them.
- Edit cells directly.
- Copy and Cut buttons duplicate or move selected rows through the clipboard.
- Backspace/Delete removes selected rows.
- Cmd-C, Cmd-X, Cmd-V copy, cut, and paste rows.
- Undo and redo buttons use standard arrow icons.
- Save writes the edited table back to `<projectname>-sorted.lst`.
- Revert reloads the file from disk and discards unsaved table edits.
- Close closes the editor window.
- Double-click media rows to open the media viewer.
- Sort by clicking table headers.

Editing this table is how you fine-tune the final slide-show order.

## Updating The Control File

Update Control File:

- Reads the active control file and current Track Map summary once.
- Reports overview/stage-map references to add, replace, or remove. It
  preserves `Day before`/`Day after` section types and does not duplicate maps.
- A map recreated under the same filename needs no reference update.
- If maps or their summary are outdated, choose **Prepare Maps and Continue**
  directly in the review. Your Add/Metadata/Move choices, filter, sorting, and
  scroll position are retained while the existing processing workflow prepares
  maps and rechecks placement. **Apply Updates** offers to prepare maps first
  and then apply your confirmed choices.
- Start prepares required maps before playback and starts automatically when
  they are current. Larger jobs ask for confirmation; a public OSM configuration
  opens provider setup rather than requiring manual map selection. Copied-project
  references pointing to an old directory are reviewed before changing them;
  Apply then continues the waiting slideshow. Cancelling retains the control file.
- Compares project media with a companion
  `<control-file>.mycamino-state.json` inventory. GUI imports and files first
  discovered after an established inventory are recommended additions. On the
  first legacy scan, media already in the control file is included; other files
  are unclassified and remain unchecked unless they match an otherwise empty
  stage unambiguously.
- Keeps **Add**, **Update Metadata**, and **Move** independent. Repairing a
  sidecar never inserts an intentionally excluded medium into the show.
- Provides Recommended, New, Unclassified, Excluded, Included Updates, and All
  filters with visible-row selection controls and a count beside every filter.
  Unchecked absent media is remembered as excluded after Apply and is hidden
  from the normal review, but remains available through the Excluded filter;
  select **Add** there to restore it to the control file.
- Inventory decisions also persist for media in subfolders. Known generated
  overview/stage maps are excluded from media discovery, including older maps
  outside `trackimages`; ordinary PNG photographs remain eligible.
- Treats disabled photo/video rows as included. If the control file was edited
  outside myCamino, removed media is shown as unclassified for confirmation
  rather than silently treated as a deliberate exclusion.
- Shows the exact myCamino import/discovery time when known. A legacy filesystem
  creation/copy date is marked as estimated rather than presented as exposure
  metadata.
- Use **Choose Other Media...** and **Recheck Selected** to inspect a Current
  file again when you nevertheless suspect its embedded metadata changed.
- Shows filename/type, membership reason, added-to-project time, exposure date,
  GPS, place, and proposed control section before writing; recommended updates
  are checked and can be disabled per row.
- Inserts new media and proposes repositioning changed rows through the same
  classifier used by Create. Repositioning can be rejected per file.
- Preserves an existing place when GPS remains within the configured
  **Place-name search radius** (150 m by default). A larger GPS change proposes
  a targeted place lookup; if declined, stale place fields are cleared so
  Update Metadata can fill them later.
- Applies required Track Map corrections and selected media changes to one
  staged model. It writes sidecars and affected media maps first, backs up the
  active control file, and replaces that file last.
- Creates Day before/Day after sections when the adjacent-date and distance
  rules qualify.
- Avoids duplicate media entries.
- Cancel or failure leaves the active project unchanged.

## Audio, Music, and Narration

The Slide Show control file can contain directives of the form
`#MUSIC: Parameters`. They can jump to a playlist location, play a particular
piece, select loop behavior, change the internal volume, or switch music off
and on at that point in the show. Playlists are editable text files and contain
`$LABEL` entries for songs and albums. You can add your own labels for useful
jump locations. Music is stored in the project's `audio` subdirectory as
individual files or album folders. **No Audio** disables both music and
narration. Click **Help** beside it for the
complete command reference and the labels currently available in the selected
playlist.

`#PLAY:` accepts a comma-separated mixture of labels, pathnames, and inclusive
label ranges such as `$A - $D`. It plays that finite music selection and then
resumes the interrupted title at its saved position. `#NARRATOR:` uses the same
syntax with the separate playlist in the project's `narration` folder. It plays
the selected recordings once while the visuals continue, then waits for the
next narrator row. Quote or backslash-escape pathnames containing separators or
blanks.

`#JUMP $LABEL` and `#GOTO $LABEL` are equivalent music commands.

## Slide-Show Control Commands

The control-file editor also supports `CTL – Slide-show control` rows, saved as
`#CONTROL: Parameters`. Editing a CTL row opens a command reference. Commands
and `$LABEL` names are case-insensitive, and multiple commands are separated by
commas.

- `#LABEL $NAME` defines a destination in the slide-show list.
- `#GOTO $NAME` or `#JUMP $NAME` continues from that destination.
- `#DURATION NN` changes how long following slides and map insets remain visible.
- `#TRANSITION STYLE` selects `TIME_LAPSE`, `BLEND`, `FADE`, `SWITCH`, `EXPAND`, `COLLAGE`, `QUAD`, or `RANDOM`, like pressing `t` or `Shift-t`.
- `#PAUSE NN` holds the current picture for the requested seconds while music continues.
- `#SET_TIME HH:MM[:SS]` replaces the next medium's time for walker motion only.
- `#SET_DATE YYYY-MM-DD` replaces its date for walker motion only.
- `#IGNORE_TIME` shows the next medium without advancing the walker.
- `#END` applies the Adventure's configured black, loop-once, or loop-forever ending.

Duration and transition settings remain active until another command changes
them or the show restarts from its title page. Use the editor's CTL filter to
find these rows quickly.

Time-Lapse always retains control-file media order. A future timestamp advances
the walker; a missing or earlier timestamp shows the medium at the current
walker position. Times outside the track are clamped to its beginning or end.
SET_TIME, SET_DATE, and IGNORE_TIME never change the media clock or metadata.

Append `#REPEAT_UNTIL $LABEL` as the final comma-separated item to repeat a
CONTROL, MUSIC, PLAY, NARRATOR, CAPTION, or FONT directive at every following
visible display before that forward label. Repeated audio selections restart.
CAPTION repeats only on photos and videos. Flow transfers such as LABEL,
GOTO/JUMP, and END cannot be repeated.

## Hidden Media, Captions, and Fonts

Choose **Hide Media** from an image or video row's context menu to retain that
row while excluding it from playback. Hidden rows are gray and are saved with
`# ` before the original line. Choose **Unhide Media** to restore them. The
prefix can also disable any other control-file line when entered manually.

`CAP – Photo/video caption` rows are saved as `#CAPTION:` and label only the
immediately following enabled photo or video. Captions default to bottom
center. Add `#TOP`, `#MIDDLE`, or `#BOTTOM` and `#LEFT`, `#CENTER`, or `#RIGHT`
to position and align them. Use `\\n` for line breaks and double quotes around
text containing commas. Video captions remain visible for the complete clip.

`FNT – Label font` rows are saved as `#FONT:`. Use `#SIZE`, `#STYLE`, and
`#FAMILY` independently; `#DEFAULT` restores the Adventure's Header settings.
These settings also control following automatic stage headers. Captions use the
configured text color and shadow without covering the image with a box.

The Audio section contains separate Music and Narration playlist rows:

Use the `+`/`−` button beside **Audio** to expand or collapse those rows. The
choice is remembered for each Adventure. **No Audio** disables both music and
narration independently; **Normalize Video Audio** remains available in the
compact header row.

- Audio folder icon: open the project's fixed `audio` folder in Finder. Copy
  MP3, M4A, AAC, WAV, AIFF, CAF, or FLAC files into it. Subdirectories that
  contain audio files are treated as albums.
- Playlist field and Choose: show and select an existing `.playlist` file
  directly inside the `audio` folder. Without a selected playlist, all audio
  files play in case-insensitive relative-path order.
- Create Playlist: choose a new playlist filename in the `audio` folder and
  write an editable playlist. Each album folder and filename receives a unique
  short `$LABEL`.
- Update Playlist: keep existing text and append newly discovered files,
  grouped by folder, with new unique album and file labels.
- Edit Playlist: open the active playlist in TextEdit. If no playlist exists
  yet, it is first created from the supported audio files in the directory.
- Normalize Video Audio: explicitly prepare reusable copies of project videos
  with a consistent sound level. Originals are never modified. Current copies
  are skipped, stale copies are rebuilt, and cancellation retains every
  completed result. Generated copies live in `normalized-videos` and are
  excluded from media import and control files.
- Settings > Audio controls music and video playback percentages, whether
  prepared copies are preferred at startup, the `-16 LUFS` target, maximum
  boost, true-peak ceiling, and music crossfade duration.
- The Adventure stores `audio` as its fixed music source and the explicit
  selected playlist path.
- Narration uses the fixed `narration` folder and the same recursive Create,
  Update, Edit, album-label, and file-label implementation as music.
- Settings > Audio chooses whether music remains parallel, is reduced to 25%
  by default, or is faded out and paused while narration speaks. Video sound is
  reduced to 25% by default during narration.
  Renaming or copying an Adventure with related files enabled also renames or
  copies its playlist; the audio recordings themselves remain unchanged.
  Moving or copying the Adventure folder in Finder keeps the selected playlist's
  filename, even when it still contains the old Adventure name. Relative audio
  entries keep working inside the copied folder. Selecting another playlist is
  remembered in the Adventure; an Adventure-named default may be empty and is
  not a replacement for an explicitly selected older playlist.

Accented filenames are matched across the equivalent Unicode spellings often
used by Finder and other applications. The real filenames and authored playlist
paths are preserved. If multiple files match, myCamino reports ambiguity rather
than silently choosing one; use an explicit relative audio path to distinguish
them. Reimporting identically named media still checks file contents before reuse.

## Start Slide Show

The Start Slide Show section contains:

- Start: launches from the beginning using the initial style saved in Settings.
- Preparation progress appears in the Adventure Map (or the Advanced Interface
  when used on its own), showing track checks, map checks, and player startup.
  Completed or ongoing Adventure loading supplies the same prepared track data,
  avoiding duplicate processing. Successful checks are reused across application
  restarts while the tracks, processing settings, control file, required maps,
  and metadata remain unchanged. Missing or stale data is still checked and repaired
  before playback; unrelated cached profiles and display-style choices do not
  cause full track preparation. The disposable startup cache is stored under
  `.mycamino/cache/` in the Adventure. A genuinely changed or unprepared large
  Adventure can still require preparation. Startup timings are
  recorded in the Adventure's processing log.
- Continue: opens a table of up to twenty automatically saved checkpoints,
  newest first. The table shows the last playback time, image or map, place,
  media date, and availability. Select a valid entry and press Return,
  double-click it, or choose **Play**. **Abort** and Escape leave the GUI
  unchanged. If a slide show is already running, Continue does not launch a
  second process; it rebuilds the running show at its current control-file row.
- The initial style defaults to Time-Lapse. During playback, `t` cycles forward
  and `Shift-t` backward through Time-Lapse, Blend, Fade, Switch, Expand,
  Collage, Quad, and Random.
- Settings > Slide Show > **At end** controls completion. **Black final slide**
  ends on black, **Loop once** replays the complete show once and then ends on
  black, and **Loop forever** continuously replays it. Loop forever is the
  default. Every replay starts again with the title slide.
- A fresh Start first shows the Adventure title, date/place/distance summary,
  description, and title image directly over the Tour Overview without a
  background panel. The text is black with a light readability shadow, and the
  title image has a soft drop shadow. Choose the title image below Description
  in the Adventure section;
  **Use First** uses the first still image in the control file. The title image
  is limited to 35% of the screen width and height. Descriptions shorter than
  five displayed lines are centered. At show startup, the temporary `h` help
  hint is placed at the bottom and disappears after five seconds. The title information disappears without fading the
  unchanged background map through black, followed by the first Stage Map.
  Press Space or Right/Down to advance from the title immediately. Without a
  key press, it advances automatically after 10 seconds. Continue does not
  replay the introduction, while end-of-show loops do.
- In one-window mode each Standard stage is Stage Map, marked Tour Overview,
  then media. Cursor navigation crosses stage boundaries in both directions;
  Command-cursor jumps directly between Stage Maps.
- Time-Lapse plays each track map as a moving GPS time-lapse. The track map
  becomes the main background, the overview map remains visible on the other
  display when a separate overview window is active, and photos or videos
  appear over the moving map. The
  standard display-swap key still swaps these two display roles. For every
  stage, the player calculates track-free width and height choices in all nine
  supported positions. Each photo or video uses the position where its own shape
  can be shown largest. If that track-clear layout is smaller than 45% of the
  usable width for a landscape medium or height for a portrait medium, the
  default adaptive mode displays it at 48-60% in a corner opposite the walker.
  It can move to another corner as the walker approaches. Press `z` to force
  Track Clear or Large Overlay for the current stage; the next stage returns to
  adaptive placement. Where map
  metadata is available, placement
  remains below the map header and keeps a 5% margin inside the actual map
  area. The moving arrow keeps one fixed orientation, perpendicular to the line
  from the stage start to its end. While media is visible, a red dot with a
  white edge marks the route position where it first appeared. Its reverse-
  geocoded place can appear as one of the three centered title lines. When the
  clock option is enabled, Stage Map and Stage Overview show the track's recorded
  start date/time. If unavailable, they use the first enabled photo/video in
  control-file order. Without a usable time, they show the available track,
  first-medium, or stage date only; without a date, only a known time is shown.
  Missing information never implies midnight or today's date. Turning off
  Show clock hides both the clock and date.
  During Time-Lapse motion the analog clock in the upper-left follows the moving GPX marker time
  and the optional speedometer beside it follows the 500 m running mean. It is
  shown only when recorded GPX timestamps support a meaningful speed. Changing
  its window or stationary threshold updates small sidecar metadata files and
  does not regenerate or download maps. The separate date subtitle is omitted
  when the header already shows it. The upper-right map header shows Total,
  Stage, and Height values.
  Fade, Blend, Collage, Quad, and every other media style use this same clock,
  three-line title area, sizing, and track-statistics layout. Settings have
  separate controls for the initial Full, Simple, or Off presentation header,
  the persistent logical map header, clock, stage name, track length and
  duration, place name, and statistics. Press `c` to cycle the presentation
  header for the current session; the map header follows its content if the
  physical displays are swapped. Stage Map, Stage Overview, and media retain the
  same header area and three fixed rows: stage name, basic stage statistics,
  and location. Disabled or unavailable rows stay empty. Central text is centered
  on the window, with space reserved for configured side widgets even when their
  values are temporarily unavailable. Under Slide Show > Header, Stage name style,
  Stage statistics style, and Location style offer Normal, Bold, Italic, or
  Bold Italic; their defaults are Bold, Italic, and Normal respectively. These
  choices are independent of caption font commands.
  One Header layout setting controls photos, Time-Lapse maps, and overview maps.
  No box and Semi-transparent overlay leave pictures and maps full-frame, with
  header geometry based on the window rather than the fitted image. Header area is the default; it
  uses the selected slideshow background color and fits the display beneath
  it. Maps always remain fully visible without stretching; on a 4:3 display,
  additional black space can remain below the map. Header text and gauges adapt
  to the available width. Long locations lose street/regional detail before text
  is reduced or shortened; full details remain available in Info. Compact displays
  omit secondary weather without changing its setting.
  Speedometer offers On, Off, or Time-Lapse Only (the default). The last option hides it in
  Standard styles, even with dual-screen GPS route tracking. Simple and Off
  headers still suppress the gauge. Existing enabled/disabled choices are retained.
  Font color also controls the clock marks and hands, time, and
  date. Shadow color is configurable and defaults to black. Apply changes the
  active slide show immediately, and `c` cycles Full, Off, and Simple for the
  presentation header only.
- **Adventure > Diary Export…** combines **Overview** (table and/or map),
  **Stage maps and statistics**, **Photos**, and **Diary**. Enabling a section shows its
  options. Choose **PDF** for a fixed layout or **Word** for
  editable headings and tables and individually replaceable maps and photos.
  **Help** explains the export controls; the circled **i** next to **Diary**
  explains how to prepare a Word diary. The gear opens **Diary Export** settings.
  New Adventures with tracks default to the summary table, overview map, and
  individual stage maps and statistics, with both elevation profile options on.
  Saved report choices are kept. Photo DPI defaults to **200** in either
  format. Set the photo, document/profile and map resolution separately for
  the current report.
  **Work offline** uses saved map backgrounds, compatible cached tiles, and
  saved checkpoint information without requesting tiles, place names, or weather.
  If a required tile is missing or needs revalidation, **Resume Online** resumes
  at that map without rebuilding completed pages. An online export that loses
  connectivity resumes automatically once the connection returns. Cancel leaves
  the previous report untouched.
  In **Settings > Map Service**, Interactive and PDF / Word can inherit the
  slideshow provider and style, or use their own. The shared tile cache keeps
  styles separate and obeys the provider's HTTP revalidation rules. Compatible
  Geoapify report backgrounds are also kept in the Adventure as dated map
  snapshots. Clearing tiles does not remove snapshots. In Export, **Refresh
  Map Snapshots…** updates only the selected report views; it does not change
  slideshow maps or existing reports.
  The progress bar covers photo checks, page layout, checkpoints, report
  writing, and saving. **Split large files** is remembered for each Adventure:
  **Ask** (default), **Always**, or **Never**. Splitting applies only to Word
  reports above 1,000 selected photo rows when the stages can be kept together.
  myCamino asks about splitting and replacing an existing report before checking
  image files or maps. It estimates the volume count from the control file; the
  final count may be smaller if some photos are unavailable.
  Photo preparation checks readability at export resolution and keeps those
  print images for PDF or Word. Repeat exports reuse compatible print images
  and cached dimensions for unchanged photos. New, changed, or evicted images
  are prepared when needed; unreadable photos are listed before writing begins.
  **All Shown**, **Selected Tracks**, or **Stage Numbers** such as `2, 5-7, 11`
  apply to all enabled sections. Hidden tracks and their linked photos are
  omitted. Shown non-counting tracks keep their pages and photos, with gray
  table text, dashed routes, and no contribution to totals or averages.
  The summary has one Track ID column, not separate Stage and ID columns. IDs
  such as 3b retain their suffix even when only that track and its photos are
  exported. The overview comes first, then the selected tracks in table order,
  with each Stage map followed by its photos in control-file order. A Stage
  appears only once in the Word contents, not again on its photo pages.
  Independent date blocks from the control file are separate chapters headed
  only by their date. A date row inside a track context does not move its photos
  out of the stage. To include independent dates when exporting selected tracks
  or stage numbers, enable **Include independent date chapters**.
  In **Diary**, choose a Word file and review the proposed destinations for its
  opening text and stage entries. Text before the first heading appears just
  after the Word table of contents, without an added heading; in PDF it appears
  at the beginning of the report.
  Stage entries begin with Heading 1 or a bold dated or numbered line. The review table follows report
  order, with bold chapter headings and indented diary rows. Drag diary rows
  onto a chapter or between other rows, or use **Cut** and **Paste**. **Skip**
  moves a row to the not-included section. A dated entry stays
  between its neighboring matched stages when the dates and report order agree.
  For a stage with multiple tracks, type its full Track ID in the Word heading,
  for example `Etappe 30c, 17.7.2021`. If a heading has multiple stage references,
  the last one determines the match. The displayed diary heading keeps only that
  reference and omits the letter; track headings still show their full IDs and dates.
  If only `Etappe 30` is given and more than
  one track matches the date, **Review assignments** lists the candidates next
  to the relevant chapters. The button above the table jumps to pending rows. Use
  **Choose Track** or move the row to a chapter; unresolved rows are not exported.
  A diary-only date chapter uses its original diary headline as Heading 1.
  When a date chapter contains both diary text and Slideshow photos, it uses
  one Heading 1: the first diary title, prefixed with the date only if needed.
  Other diary titles retain their original text and list numbers as Heading 2
  in Word. Unmatched sections follow diary order by default. The diary appears after the
  first stage map and before the photos. Its own pictures keep their
  orientation and appear in equal-height rows of up to three above the text.
  In a new report, a track chapter with no separate photo pages can use spare
  space to enlarge its diary pictures. If needed, the first picture appears
  alone above the text and the others below. This never requires an extra page.
  **Insert into Existing Word Report…** adds the diary to a new copy of a
  finished report without rebuilding its maps or photos. The preview shows
  changed track numbers and lets you resolve ambiguous matches. Existing
  chapter headings and numbers are kept, except that a clearly identified
  photo-only date heading can be combined with its new diary title. To refresh existing diary
  sections in place, enable replacement in the review. This reimports only
  the confirmed sections and replaces any manual edits inside them.
  Word reports include an automatic contents page with dotted leaders and both
  heading levels. If Word does not refresh it automatically, use **Update Table
  of Contents > Update entire table** to calculate page numbers. Updating only
  page numbers does not rebuild the entries. Word keeps each photo mosaic row
  together and fits it under the diary text when there is room. To fix older
  anchored mosaics and the contents without replacing diary text, start a
  diary merge, skip the diary sections, and choose **Refresh in Copy**.
  Page numbers and the small stage header are on by default. The Adventure
  name appears once unless its repeated header is enabled. Break
  detection defaults to stationary periods longer than 20 minutes, adjustable
  under Diary Export. Older saved 30-minute defaults adopt 20 minutes; other custom
  thresholds remain unchanged.
  Export opens the completed report in your default application and offers
  **Open Report** and **Show in Finder**. The Advanced Interface also has an
  **Export** button. Both formats use the same Diary Export and map settings.
  **Checkpoint details (this report only)** starts with those global settings.
  Independently choose whether to include checkpoints, checkpoint names, and
  checkpoint weather, and whether to retrieve missing names or missing weather.
  Turning retrieval off still reuses compatible existing sidecars. These choices
  do not alter Adventure settings or grant weather consent; lookups follow the
  existing place-name and Open-Meteo settings. Adventure exports share one
  checkpoint cache in `.mycamino/pdf-checkpoints.json`, regardless of the report's
  name or destination. Earlier report checkpoint sidecars in the Adventure are
  imported automatically and left intact. Old checkpoints remain reusable after
  changing break detection or marker spacing: names within 1 km, weather within
  1 km and 30 minutes. Standalone exports keep their separate PDF checkpoint
  sidecar. Turning checkpoints off omits their table and map/profile
  markers without performing checkpoint lookups.
  The options scroll on smaller screens; Export, Cancel and the status remain
  visible below them.
  PDF tile downloads retry temporary connection, timeout and server failures up
  to three attempts per tile, with increasing delays shown in the status.
  The rounded retry delay is only the pause before the next attempt. When that
  attempt starts, the status changes to Downloading tile and shows separate
  connection/data timeouts, then reports receipt and continued map preparation.
  Geoapify and other hosted PDF providers allow at least 30 seconds to receive
  tile data; a larger Map Service timeout remains effective. Interactive-map
  timing and public OSM pacing are unchanged. Rate limits honor Retry-After;
  access or credential rejections stop immediately. Cancel interrupts retry
  waits. An unsuccessful export preserves the previous PDF and successfully
  cached tiles, so the next export needs only the tiles still missing.
  For a photo-only report, enable just **Photos**, even without a GPX. If photos do
  not have an assigned stage, enable **Include photos without an assigned
  stage**. Repeated photos are kept; videos and disabled media rows are skipped.
  Photos are balanced across each stage's pages up to the configured maximum,
  with thin white borders and no crops. You can review missing photos before
  continuing. With more than 1,000 selected photo rows, Word offers numbered
  volumes or one document. Stage contents stay together and the overview
  appears only in the first volume.
- Quit: auto-save pending Adventure changes and close the main GUI.

The control-file editor also offers **Start Slide Show Here** in the
right-click menu. It starts at the selected map, media, date, or music row. If
the table has unsaved edits, choose **Save and Start** first. This is a one-time
start location; the existing Continue history is not changed until the running
player later records where it actually stopped.

Window behavior is **Automatic** by default. A computer with one display starts
with one slide-show window. At the beginning of every new Time-Lapse stage, the
overview is shown by default as a framed medium over the stage map for the
current media duration, including when a separate overview window is active.
The current stage route is projected into that smaller overview and highlighted
there, followed by the animated route. The separate overview map retains the
elevation profile throughout the stage. Settings can
disable the duplicate inset for a separate display or restore a full-screen
overview instead. In a Standard show, the single-window sequence is
Stage Map, marked Tour Overview, then media. The marked overview uses a runtime
black title panel; the Intro uses the same full-tile overview without a
duplicated baked-in title. A computer with two or more displays starts
with a separate overview window. Settings can force either Single window or
Separate overview window regardless of display count.

In Standard two-window playback, GPS route tracking is independent of `t` and
`Shift-t`: changing the photo transition does not stop the moving map. The
`t`/`Shift-t` cycle therefore remains Time-Lapse, Blend, Fade, Switch, Expand,
Collage, Quad, and Random; GPS route tracking is controlled separately with `g`.

In single-window automatic Time-Lapse playback, the temporary overview advances
to the elevation profile and then to the moving stage after the configured media
duration for each static phase. In separate-window playback the persistent
profile does not add another phase. Left/Right step through the visible phases;
going left from the overview enters the previous stage rather than merely
rewinding the moving marker. In Standard playback,
the track map is shown once at the beginning of each stage. The Settings option
**Track map before each medium** can show the
marked track map before every photo or video; it is off by default.

On two screens, Time-Lapse uses the same single runtime header overlay for the
Stage Map and marked Tour Overview. The Overview no longer retains a second
embedded gray caption beneath that header.

Press `w` during playback to switch between one window and a separate overview
window. Closing only the overview window has the same effect as switching to
one window and does not stop the slide show.

The GUI passes these values to the slide-show player:

- the project directory
- the sorted control file as `--inputlist`
- the full `trackimages` directory as `--trackdir`
- the saved time-lapse media minimum size

The slide show reads the control file, media files, map images, and sidecar
metadata.

When a slide show is stopped before reaching its end, the player returns its
current control-file row, stage and phase, visible medium, Time-Lapse progress,
exact background-music state, active display duration, and transition style. The main GUI adds this checkpoint to the
Adventure's newest-first history and keeps at most twenty. **Continue** lets
you choose any still-valid checkpoint; stale entries remain visible with a
reason but cannot be played. **Start** begins at the beginning without deleting
history. A show that reaches its natural end adds no checkpoint and leaves
earlier history unchanged. Music restoration includes the current title and
elapsed time, queue or loop, control-file audio gate, manual Audio Off state,
and `#VOLUME` level. If songs or playlist entries changed, the slide show still
resumes and reconstructs music from preceding `#MUSIC:` directives.

Common slide-show keys:

- Space: pause or resume automatic playback.
- `m`: switch between automatic and manual stepping.
- `a`: fade background music out and pause it, or resume it at the same
  position with a fade-in. Space-pausing automatic playback also pauses music;
  videos pause it temporarily without changing the `a` setting.
- Right or Down: advance to the next item; in manual time-lapse mode, advance
  to the next scheduled media pause or the end of the stage. Arrow-key
  navigation retains the current automatic or manual playback mode.
- Left or Up: previous item. In Time-Lapse this first walks backward through
  media in the current stage, then to the previous stage. Previous items are
  reloaded from the control list instead of being retained as large images.
  At the beginning, backward navigation returns through the Tour Overview,
  Stage Map, and Intro title page. The startup help hint is not shown again
  during backward navigation.
- Command-Left or Command-Right: jump to the previous or next map-backed stage,
  including media-only stages without a GPX track. Command-Left at the first
  stage returns to the Intro title page. Repeated presses browse lightweight
  stage previews immediately; full media, audio, profile, and timing setup runs
  only for the stage where you stop.
- `+` or `-`: change media duration. In Time-Lapse this is a minimum; the
  current image remains visible longer whenever no newer image is due.
- Command-`+` or Command-`-`: change the active stage time-lapse duration by
  five seconds.
- Control-`+` or Control-`-`: raise or lower all slideshow audio by five percentage
  points, including music, narration, and video. This session-only master level
  ranges from 0% to 100% of the configured channel levels, initially 100%.
  It preserves relative volume settings, crossfades, narration ducking, and
  authored music-volume commands. It does not change macOS volume or saved settings.
- `t`: cycle forward through Time-Lapse and the Standard transition styles.
- `T` (Shift-`t`): cycle backward through the same styles.
  The chosen style survives stage jumps and backward/forward navigation. Later
  explicit control-file transition commands can change it; active repeated
  transition directives also retain their authored behavior.
- `w`: switch between one slide-show window and a separate overview window.
  Closing the overview window also returns to one-window playback without
  stopping the show.
- `i`: show photo metadata overlay.
- `c`: cycle the logical presentation header through Full, Off, and Simple.
  A separate logical map display keeps the configured map header.
- `f`: toggle fullscreen.
- `d` and `D`: move or swap the configured displays.
- `e`: switch the Stage Map elevation-profile introduction on or off. The
  Adventure setting is on by default; the key changes only the running show.
- `z`: switch between Track-Clear and Large Photo placement for the current
  Time-Lapse stage. The next stage returns to adaptive placement.
- `n`: switch subsequent videos between valid normalized copies and originals.
  If a video is active, playback resumes at the same time and in the same
  paused/playing state. If no current normalized copy exists, playback is left
  unchanged.
- `h`: show help while held; it remains visible for five seconds after release.
- `s`: open Adventure Settings directly at the combined Slide Show section in
  the main myCamino window. Header and Time-Lapse options are grouped in their
  own subsections, separated by thin lines. Apply updates the running show.
  It also restores the previous dual-screen/fullscreen display state.
- `q` or Escape: quit slide show.

Because the slide show runs separately, quitting it should not close or crash
the main GUI.

### Music playlists and directives

A playlist is a plain text file. Blank lines are ignored, paths are relative to
the project's `audio` directory, and a line such as `$MORNING` labels the next
audio file. Several labels may precede one file. Labels are case-insensitive;
ambiguous extensionless names are skipped with a warning. Subfolders that
directly contain audio are albums and receive an `$ALB_...` label when a
playlist is created.

Add a standalone line such as `#MUSIC: #JUMP $MORNING` to the control file.
Entries are CSV-style comma-separated; quote a pathname containing commas.
Available commands are:

- `#PLAY: $A, $B - $D, "Song.mp3"`: temporarily play a finite mixed selection,
  then resume the interrupted playlist title at its saved position.
- `#JUMP $LABEL`: discard a queue or loop and continue from the label.
- `#ON` / `#OFF`: open or close the control-file audio gate.
- `#CONTINUE`: cancel the active queue or loop without a hard cut.
- `#LOOPLINE`: repeat labels/files later on the same line.
- `#LOOPONE`: repeat the current or most recently played title.
- `#LOOPRANGE $A $B`: repeat the inclusive playlist range.
- `#LOOPALBUM, $LABEL`: repeat the target's album; without a target it uses the
  next album after the current position.
- `#LOOPALL`: repeat the complete playlist.
- `#VOLUME+`, `#VOLUME-`, or `#VOLUME N`: change the internal level from 0–9.

Targets, jumps, continue, and loop commands replace the active transport mode;
gate and volume commands do not. A valid target opens the control gate. A
manual `a` toggle to Audio Off always has priority, so no control-file command
can restart audio until `a` is pressed again. The crossfade duration is set in
**Settings > Audio**. Missing labels or files warn and leave playback running.

The time-lapse uses recorded GPX point times where available. Gaps in a partly
timed track are estimated along travelled distance. A completely untimed track
uses a relative distance-based timeline and the configured fallback walking
speed; no artificial calendar date is created. Its map, elevation profile,
distance, PDF output, and moving marker remain available, but its clock and
date are omitted. Photos cannot be assigned to that track by exposure time and
missing photo GPS cannot be inferred until the user supplies and saves a track
start time in the GPX Editor. Creating or playing a time-lapse does not change
the GPX file.

The position marker normally continues moving while a photo or video is shown.
If it reaches the scheduled position of another medium before the current one
has received its full display time, the marker waits at that position. The next
medium then starts there after the previous one has finished. If the marker has
already reached the final track time but later-dated media remain in the stage,
the marker stays at the endpoint while the analog clock advances to the capture
time and date of each displayed medium.

In new shared-stage lists, media plays in control-file order. A timestamp before
the track holds the walker before it starts; a later timestamp holds it at the
end. A missing time does not advance it, and out-of-order media cannot move it
backward. `#IGNORE_TIME`, `#SET_TIME`, and `#SET_DATE` still steer motion
without changing the media clock, map coverage, or the track that owns a row.

Legacy adjacent-day map sections are static in Time-Lapse mode. The related stage map is
shown first with **Day before** or **Day after** in the second header line,
where the normal track length and duration would appear. If the clock is
visible, media-only stage headers also omit their separate date line because
the clock already shows it. Framed media then appears in the available map
corners. No pilgrim, arrow, or travelled-distance figures are added to this
special section. A media GPS position is still marked when available, and the
overview window continues to highlight the associated route. These sections
do not count as extra travelled stages.

## Standalone GPX Editor App

### Find and Estimate Missing Times

**Track > Find Missing Timestamps…** lists gaps in all tracks, including hidden
tracks in gray. Choose Selected Tracks to narrow the results. Double-click a
gap to open the waypoint table at its original rows; Previous Missing and Next
Missing navigate without renumbering points or opening another map. The Time
Source column distinguishes recorded, manual and estimated timestamps.

Loading fully or partly untimed tracks opens one non-blocking offer with
Inspect, Estimate Times and Ignore. **Do not ask again for these tracks** is
saved only when you press Ignore. Without it, Ignore applies to this load only.
Closing or Escape saves no suppression choice. Adventure choices stay in that
Adventure; standalone choices stay local to the document. Renaming or moving an
Adventure does not reset its choices. Ask Again in the results window restores
reminders for selected tracks. Explicit tools and newly dropped-media offers
remain available even when startup reminders are suppressed.

**Track > Estimate Track Times…** defaults to Fill Missing Times, preserving
valid existing timestamps, geometry and direction. Refresh Previously Estimated
Times is an explicit alternative that still preserves recorded/manual values.
Bounded gaps use route-distance interpolation within a GPX segment. Open ends
use nearby measured speeds or the configured fallback, initially 3.5 km/h.
Segments without an absolute time remain unresolved; Set Start Time opens the
specific waypoint time cell rather than retiming the whole track. Analyze again
after entering a time, then Apply the proposal. **Save Tracks** becomes available
after Apply and saves the complete GPX document through the normal Save workflow,
opening Save As when needed. Saving is optional; cancelling a save or a failed
write keeps the applied changes in the editor for retry. Adventure autosave
continues normally. Saving the active Adventure GPX also commits its Adventure
identity and shared save state, so quitting immediately afterward does not ask
to save the same changes again. Undo/Redo remains available after saving.

Adventure media and control-file references are used automatically where needed;
Choose Additional Media is optional. Current sidecars are reused, and only
missing basic metadata is prepared. No places, weather, tiles or maps are
downloaded. Photos beyond the configured Photo-to-route distance (initially
100 m), conflicting times, duplicate evidence and GPS inferred from track times
cannot steer the repair. Counts and unresolved reasons appear before Apply.
**Rebuild Route Times from Media…** retains the separate deliberate full-retiming
and route-direction workflow; ordinary gap repair never reverses a track.

The DMG also contains `myCamino GPX Editor.app`. Start it by clicking the
**myCamino GPX Editor** icon in Applications. This is the same GPX editor
that opens from Add & Edit Tracks, but it can also be launched directly for GPX
work that is not part of a slide-show project. Its gear button edits GPX
Processing, Diary Export, and Map Service settings. Standalone settings are kept
for future sessions; when opened from an Adventure, they are auto-saved in that
Adventure instead.

In the main track table, right-click one selected track or a multiple selection
to inspect, plot, sort, duplicate, move, show/hide, join, or delete it. A
right-click on an unselected row first selects only that track. **Sort Selected
Tracks…** lets you choose a metric and direction while leaving every unselected
row in place. Duplicated tracks are inserted together after the last selected
row and receive unique copy names. Every ordering, visibility, duplication,
join, and deletion operation can be undone with the editor's Undo command.

**Renumber…** offers Sort Order or Stage Number for Selected or All tracks,
with **Action: Assign Numbers / Clear Numbers**, an Include Hidden choice and
a first number for assignment. Blank uses the preceding participating row's
number plus one. Clearing also offers **Both Sort Order and Stage Number** and
disables the first-number field. Review the preview before applying; numbers
already used outside the chosen scope are blocked. Stage renumbering gives each
participating track its own stage. To group tracks deliberately, edit their
**Stage Number** cells to the same number instead.

Sort Order is an editable ordering label, separate from the permanent internal
identity. Tracks sharing Stage 3 have derived
IDs `3a`, `3b`, and so on, continuing with `3aa` after `3z`. Hidden tracks count
when assigning these IDs; sorting and exporting subsets do not renumber them.
Suffixes follow Sort Order, then unnumbered tracks in permanent
identity order. Changing visible numbers does not automatically reorder the table.
PDF titles and the Track column always use the full Track ID, even when the
report contains only one member of a multi-track Stage. Grouping does not join
the underlying GPX tracks; slideshow blocks share maps and whole-stage statistics.
Sort Order, Stage Number and Type changes do not rename assets or rewrite control rows.
Permanent internal IDs survive Save, restart and recovery; deleted IDs are never
assigned to a different track. Importing or duplicating tracks allocates fresh IDs.

**Invert Selection** selects all currently unselected tracks, including hidden
tracks, and deselects the others. Use **Renumber… > Clear Numbers** to remove
Sort Order, Stage Number, or both for the chosen scope. You can also clear
an individual Stage Number cell. Cleared numbers
stay unassigned after saving and reopening; **Renumber…** assigns them again.
These changes support Undo. Clearing a number does not delete a track or change
its permanent internal identity, maps, or control-file references. Tracks without
a stage are not grouped together, and their PDF Track ID cells remain blank.

Use **Set Type…** or **Set Track Type…** to assign Unassigned, Hiking,
Pilgrimage, Bike, Horse, Car, Bus, Train, Metro, Airplane, Rest, or Sightseeing. **Select by Type…**
replaces the selection with tracks of that type. Both offer hidden-track scope.
Settings > Track Types controls colors and the default for newly created tracks
(initially Pilgrimage). Existing and imported tracks without a recognized type
stay Unassigned; unknown imported values remain in the GPX until explicitly changed.
Visible Unassigned tracks are neutral gray. Hidden tracks are lighter gray with
dashed lines and remain excluded from totals. Selection adds a stronger outlined
stroke; marked waypoint ranges remain red. Escape cancels a Stage/name/date edit.

Time-Lapse and dual-screen GPS tracking choose their moving symbol by Track Type.
Settings > Slide Show > Time-Lapse > Marker source can instead select Global
Override, retaining the earlier global marker choice. PDF pages use matching
vector type symbols. The Export gear opens the shared Diary Export settings for both formats.

Managed maps are background-only assets. Old maps with routes baked into their
pixels, and unsupported formats, are treated as missing and regenerated when
needed. They cannot be made current using Mark Up to Date. Existing files are
not cleaned up or converted at startup. Finished PDF and manual PNG exports
still include routes.

The **Show** column is a checkbox. Clicking it changes visibility immediately
without changing the track selection. Adventure edits are checkpointed at the
fixed **Autosave interval** in Settings, which defaults to one minute. Manual
Save, starting the slideshow, changing projects, and quitting still save
immediately.

## What Files Are in a Finished Project Directory

A typical finished adventure directory contains:

- `<projectname>.adv`: saved adventure settings.
- `<projectname>.gpx`: active combined GPX track file.
- photos and videos copied into the project directory.
- `<mediafile>.json`: media sidecar metadata; the full media filename remains
  part of the sidecar name, for example `IMG_4104.mov.json`.
- `<projectname>.lst`: intermediate list.
- `<projectname>-sorted.lst`: final slide-show control file.
- `trackimages/`: map images and their metadata.

Inside `trackimages/`:

- `<projectname>.png`: overview map.
- `<projectname>.json`: overview sidecar.
- `<projectname>-summary.json`: track summary.
- `0001_...png`, `0002_...png`, etc.: track maps.
- matching `.json` sidecars for track maps.

Current map sidecars also identify whether the PNG is a background-only map
and contain the route or ordered media positions used for dynamic drawing.
For a media-only Adventure, the same folder contains one date map per
`#MediaMap:` section; a GPX summary file is not required.

## Historical weather

Select **Add historical weather** in Media to enrich valid media sidecars from
Open-Meteo. This is optional because the request sends the media coordinate and
exposure time to an external service. The free endpoint is limited to
non-commercial use and needs no account or API key. Customer access requires an
Open-Meteo account and suitable paid plan; its API key is stored in macOS
Keychain rather than in the Adventure.

Weather retrieval is a separate Adventure Processing phase. Current weather is
reused, nearby media are grouped, and missing weather does not cause EXIF
metadata or place names to be recalculated. The slideshow can show a condition
icon and up to two selected values beside the speedometer. During Time-Lapse,
the latest reached weather remains visible for up to one hour of track/media
time. Weather data is an historical model estimate, not a camera measurement.

Place names and weather are optional finishing work. myCamino first prepares
metadata, track data, maps, and the control file, so playback can start without
waiting for online enrichment. During a running show, the current and next ten
media items receive priority. The show never pauses when optional information
is late. **Show background enrichment progress** can show this work on the
Adventure Map; it is off by default, while Adventure Processing and its log
always retain the details.

Weather data: [Open-Meteo](https://open-meteo.com/), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Troubleshooting

- If the GPX section says no GPX file is available, choose or create a GPX file
  first, or select **Journey source: Media locations** when the Adventure has
  no measured GPX track.
- If maps are missing or outdated, use **Generate and Update Maps**. Missing or
  stale stages are preselected.
- If the Slide Show Control File status says its references need updating, use
  Update Control File. If it instead says maps need regeneration, run
  **Generate and Update Maps** first and then Update Control File.
- If the control file cannot be created with tracks, check that
  `trackimages/<projectname>-summary.json` exists.
- If media have GPS metadata but no place names, use Update Metadata
  with Add place names selected.
- If the media browser reports **Missing** or **Invalid** metadata, select the
  files in Update Control File or use Update Metadata; place-name
  extraction does not repair missing media metadata by itself.
- If the slide show does not start, check that the control file and
  `trackimages/` directory both exist.
