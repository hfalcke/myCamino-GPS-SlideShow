# myCamino GPX Editor User Guide

## Creating a Track

Starting GPX Editor without an input file creates an untitled document with one
empty track and immediately opens its progressively loaded world map for
editing. **New Track** adds another empty track. Right-click anywhere and choose
**Create Waypoint Here** to create the first point; the map then centers at the
normal track-editing zoom. Further points can be added on a segment, after the
selected point, or at the track end.

`Cmd-I` opens coordinate entry when the track is empty. **Add Points From
Clipboard** and `Cmd-V` recognize decimal coordinates, hemisphere and DMS
notation, `geo:` links, expanded Google Maps/Earth URLs, KML coordinates, and
GPX point fragments. A preview is shown before insertion. Shortened map links
are not followed; paste their expanded URL or the coordinates instead.

**Add Media Points** accepts photos, videos, and folders. It reuses current
extension-aware sidecars and uses the canonical batched metadata extractor only
for selected media whose sidecar is missing, invalid, or changed. Reverse
geocoding, weather retrieval, map generation, and slideshow generation are not
run. Every located selected medium becomes a raw GPX point linked to its
original file. A sortable review table confirms inclusion before extraction;
you can also drop files, folders, or a slide-show control file onto a
destination track row or directly onto its open Track Map. Media listed in a
dropped control file are collected for the same review. Timed media are
inserted chronologically. If the destination
contains untimed points, the editor asks before estimating their times by route
distance; known timestamps are never replaced.

For an existing route whose points have no timestamps, **Estimate Route Times
from Media** provides the complementary workflow: media with exposure times
and GPS positions within the configured **Photo-to-route distance** (100 m by
default) become timing anchors for the route's existing points. The route
geometry is not changed and the media is not inserted as extra GPX points.
More distant media remains available to the Adventure and slideshow but is
ignored for timing. This offer also appears automatically when media is added
to a selected untimed route, or when one untimed route is added to an Adventure
that already contains media. The automatic offer only appears when all route
points lack timestamps; recorded tracks, including the bundled demo, do not
need this step. Choose **Not Now** to import the media without estimating route
times. To deliberately retime a track that already has timestamps, use the
**Estimate Route Times from Media** command explicitly.

Media links are ordinary GPX `<link>` elements. They are relative when the
media is below the saved GPX directory and file URLs otherwise. Map pins mark
linked media. Press `p` to switch between selected-photo and all-photo
thumbnails; double-click a linked point or use **View Media** to open it. Press
`s` to save a map or elevation profile as PNG.

The Map, Track Editor, and Control File reuse the same media viewer window in
an Adventure. Left/Up and Right/Down browse the current source's list. The
filename updates immediately; the photo and saved date, time, and place may
appear separately while loading. Right-click for commands and shortcuts.
Press `i` for details, `h` for help, or `f` to select the current file in Finder.
Videos have inline playback where supported, or can be opened in
the default application.

## Grouping Tracks Into Stages

Select the tracks and choose **Assign to Stage…** beside the selection controls,
from the **Track** menu, or from the track-table context menu. Enter one Stage
number and preview the labels before applying. Two tracks in Stage 7 become
**7a** and **7b** automatically. They remain separate tracks. The same date or
adjacent table rows do not group tracks. To assign consecutive numbers instead
of a shared number, use **Renumber…**.

You can also edit a Stage Number cell directly. Suffixes follow Sort Order and
include hidden members, so sorting the table won't change them. The preview
shows any unselected tracks whose labels would change. Hover over any column
header for a quick explanation, or read the column descriptions in Track
Editor Help.

## Planning and Editing Points

- `Cmd-I` inserts a point after the selected waypoint rows, or opens coordinate
  entry for an empty track.
- `Shift-Cmd-I` inserts a point before the selected waypoint rows.
- Interior points are inserted halfway between their neighbors. At a track end,
  the first or last two points are extrapolated.
- `Cmd-C`, `Cmd-X`, `Cmd-V`, and `Cmd-Z` copy, cut, paste, and undo complete
  waypoint records, including elevation, time, and extensions.
- Drag selected rows to reorder points inside the same GPX segment.
- Right-click the waypoint table for insert, duplicate, clipboard, delete,
  split, timing, and map-fit commands.
- On a Track Map, hold near a point or segment for one second. Drag the armed or
  inserted point and release to keep it; press Escape to cancel.
- `Shift-Z` fits the map back to the complete track, including points moved
  beyond the previous map boundary.

Automatic road-following route planning is intentionally deferred. OpenStreetMap
road data can support a future Valhalla, OSRM, or openrouteservice provider, but
the current editor never silently changes a hand-planned path.

## License and source code

The GPX Editor is part of the GPL-3.0-or-later licensed myCamino project. Open
**Help** and use **License**, **Third-Party Notices**, or **Source Code** to read
the documents included with the installed application.

`myCamino GPX Editor` edits one or more GPX files and saves one combined GPX
file in the current table order. It is a native macOS Cocoa application and can
run standalone or be opened from `myCamino GPS Track Show`.

After installation, start the editor by clicking the **myCamino GPX Editor**
icon in Applications. Because the beta is unsigned, macOS may say that Apple
cannot check it for malicious software. Dismiss that warning without moving the
app to the Bin. Within about one hour, open **Apple menu → System Settings →
Privacy & Security**, scroll to **Security**, click **Open Anyway**,
authenticate, and confirm **Open**. This exception is separate from the one for
the main GPS Track Show app. After the one-time approval, a normal click opens
the editor. Only approve a DMG obtained from the official myCamino website whose
SHA-256 checksum matches the published value. See
[Apple's Gatekeeper instructions](https://support.apple.com/guide/mac-help/open-a-mac-app-from-an-unknown-developer-mh40616/mac).

Experts working directly from the source code can instead use the command-line
interface (CLI):

```bash
./.venv/bin/python GPXEditor.py
./.venv/bin/python GPXEditor.py input.gpx --output-file output.gpx
```

When opened from the main GPS Track Show GUI, it receives input GPX files and a
default output file automatically.

If the editor is already open from the main GUI, pressing Add & Edit Tracks
again brings the existing editor window to the front instead of opening a
second editor.

## Main Window

The main window contains:

- Output GPX file field and folder button.
- Project name field.
- Track table.
- Selection field.
- Action buttons.
- Status line.
- A gear button beside the logo for editor settings.

The output field shows where Save and Save & Exit will write the GPX file.
Edit the field, press Enter, or use the folder button to choose an output file.

The project name is stored in GPX metadata when saved.

## Settings

The gear button opens **GPX Editor Settings** with four sections:

- GPX Processing: separate horizontal and elevation smoothing, retained-point
  spacing, horizontal/vertical error and HDOP/VDOP limits, timestamp fallback,
  running-speed window and stationary threshold, recovery interval, and
  interactive map behavior. The table shows both overall and moving average
  speed; the point inspector shows the local running mean.
- Diary Export: resolution, zoom, tile limits, track information, timed checkpoints,
  and break detection. Links lead to the shared provider and formatting settings.
- Map Service: separate interactive, slideshow-map, and PDF provider choices,
  Geoapify PDF style, and Keychain credential account name.
- Map Generation: shared route colors/widths, endpoints, name prefixes, and
  overview labels. These formatting choices also apply to PDF maps.

Numerical values can be typed or changed with the adjacent up/down stepper.
Each row has a reset arrow, and Reset All resets only these editor sections.
Custom map services require an HTTP(S) URL containing `{z}`, `{x}`, and `{y}`
plus attribution.

When the editor runs standalone, Apply stores these settings in macOS
Application Support for the next session. When opened from myCamino GPS Track
Show, Apply updates and auto-saves the active Adventure instead. Parameter
changes do not mark the GPX track data as edited.

## Loading Tracks

Use Add Tracks to choose one or more `.gpx` files.

Behavior:

- Multiple files can be selected.
- Selection order is preserved.
- GPX 1.0 and GPX 1.1 files are accepted, including files that use XML
  namespace prefixes or omit the namespace while declaring a supported
  version.
- Standard tracks retain their segment boundaries. GPX routes are converted
  into editable tracks. A file containing only waypoints becomes one track in
  the waypoint order stored in the file.
- Trackpoint timestamps are optional. Missing timestamps never remove otherwise
  valid coordinates.
- The first loaded GPX basename becomes the project name if the table was
  empty.
- Original GPX structure and metadata are preserved as much as possible.
- Every track receives a unique `Nr.` that is not changed by sorting.
- Large files are processed one track at a time. The status line and progress
  bar show the current track while the window remains responsive; Help and
  Quit remain available during loading.

If an autosave recovery file exists from a previous session, the editor offers
to load it.

## Track Table

The table shows one row per track plus a final summary row.

Columns include:

- Row
- Nr.
- Show
- Name
- Date & Time
- Length
- Duration
- Sum
- Distance
- Avg Speed
- Ascent
- Descent
- NPoints

Important behavior:

- Name and Date & Time are editable.
- Click a track's **Type** cell to choose its activity or transport from the
  dropdown. Use **Set Track Type** from the context menu to change several tracks.
- Show controls ordinary map, report, and slideshow visibility. Count controls
  whether a shown track contributes to journey statistics.
- Numeric values, plots, Track Maps, PDFs, and Time-Lapse timing all use the
  same segment-aware processed geometry. Raw GPX points remain unchanged.
- Horizontal coordinates are smoothed over 10 m by default, and retained
  output points are spaced by at least 10 m. Elevation uses its own 50 m
  smoothing distance because GPS height is less precise.
- Explicit horizontal/vertical uncertainty and HDOP/VDOP can reject unreliable
  coordinates or elevations independently. Missing quality values are allowed.
  A value of zero disables the corresponding filter or smoothing operation.
- Ascent and descent use the processed elevation profile so normal altitude
  jitter is not counted as repeated climbing.
- Distance is measured from the current anchor point.
- The final row summarizes tracks with both **Show** and **Count** checked.
- Turn off **Count** to keep a track visible in its type color with a dashed
  route, without adding it to totals. Turn off **Show** to hide the track from
  normal maps and reports. The editor keeps its row, struck through. A hidden
  track never counts, even when revealed for editing.
- Tracks with the old **Show** unchecked load as shown but not counted. Save
  normally to persist the separate flags.
- Click a column header to sort.
- If multiple rows are selected, sorting reorders only the selected rows.
- Drag selected rows to reorder tracks manually.
- Backspace/Delete deletes selected tracks after confirmation.
- Double-click a track row to open its waypoint table and fit that track in
  the map, just like pressing Plot. The waypoint table stays in front. In the map-first
  Adventure Map, double-click a track to open this Track Table first; its
  context menu can open either table directly.
- **Save Selected Tracks As…** in the Track menu or row context menu writes the
  selected tracks, in current table order, to a separate GPX file. Exported
  copies are numbered from 1 while the source Adventure and its track numbers
  remain unchanged. Media links are rewritten relative to the new file when
  possible.

The processing summary above the table always shows the active XY smoothing,
spacing, elevation smoothing, error, and DOP limits. At the right end of the
waypoint inspector, the compact **XY use** and **Elevation use** columns explain
how each raw point was processed. `Used` means retained in the processed
geometry, while `Smooth` is a valid point used only during smoothing. `Interp`
includes the reason for elevation interpolation; other short values identify
rejection reasons. The inspector header shows retained/raw point counts.

Date sorting uses a special rule for tracks with missing, zero, or invalid
duration: those tracks are placed by distance from the anchor among the regular
date-sorted tracks.

## Track Selection

Use normal table selection with mouse clicks, Shift-click, or drag.

The selection field accepts Sort Order numbers and ranges:

```text
1,3-5,8
```

Buttons:

- Select All: select all tracks.
- Unselect All: clear the selection.

Selected tracks affect Join Tracks, Plot Track(s), Plot Overview highlighting,
and some exports.

Plotting a hidden track from its waypoint inspector shows it in the focused map
without changing its Show setting. Readjust Time marks recalculated waypoint
timestamps as Manual; unchanged reference timestamps retain their source.

## Saving

Buttons:

- Save: save to the current output file.
- Save & Exit: save and close the editor.
- Quit: ask whether to save unsaved changes.

In Adventure Map, `q` or the close button hides the map while another editor is
open. Closing the final map window or choosing Quit asks **Save / Don't Save /
Cancel** when tracks or the Adventure have unsaved changes. Cancel, cancelling
the save dialog, or a failed save keeps the application open. Don't Save skips
the final autosave; it does not undo changes already saved earlier.

If the output file already exists, the editor creates a `.bak` backup before
overwriting it.

The editor periodically writes a recovery autosave to:

```text
/tmp/myCamino-GPXEditor-recovery.gpx
```

Clean saves remove the recovery file.

## Editing Track Metadata

Editable table fields:

- Name
- Date & Time

Changing a track date/time updates track metadata and shifts track point times
as needed. If timing information is incomplete, the editor estimates timestamps
from distance and speed.

After loading completely untimed tracks, the editor offers **Set Track Time**
or **Continue Without Time**. Continuing keeps maps, distance, elevation, PDF
output, and distance-based Time-Lapse available. Entering a start in the
**Date & Time** column creates an explicit absolute timeline when the GPX file
is saved.

Undo and Redo support recent main-table actions.

## Joining Tracks

To join tracks:

1. Select at least two tracks.
2. Press Join Tracks.
3. Choose which selected track provides the metadata.

The editor merges the selected tracks into the first selected track and removes
the other selected tracks from the table. Metrics and plots are refreshed.

## Anchor Point

The anchor point is used for distance calculations.

Ways to set it:

- Press Set Anchorpoint to use the first point of the first selected track.
- In a plot window, move the cursor to a point and press `a`.

The anchor is stored in GPX metadata/extensions when saved.

## Plot Overview Window

Press Plot Overview to open an OpenStreetMap overview.

Behavior:

- Shows all visible tracks.
- Selected tracks are dark blue, unselected tracks are gray, and marked
  waypoint ranges remain red.
- Selecting tracks in the table updates the highlight.
- Click a track on the map to select it in the table.
- In the Adventure Map, double-click a track to open the Track Table, then
  double-click its row to open the waypoint table.
- In the Adventure Map context menu, **Fit Entire Adventure** frames all visible
  tracks, regardless of the current zoom. In a focused track view,
  **Return to Adventure Overview** instead restores the overview's previous
  zoom and position.

Common keys:

- `i`: toggle point information overlay.
- `I` (Shift-I): interpolate height across the selected point range.
- `h`: show help.
- `a`: set anchor at current cursor point.
- `+` / `-`: zoom in/out.
- Cmd-+ / Cmd--: zoom two steps in or out.
- `c`: center on cursor.
- `z`: zoom to current selection.
- Shift-`Z`: fit the complete current track.
- `A` (Shift-A): show all visible Adventure tracks.
- `p`: toggle linked-photo thumbnail display on a track map.
- `s`: save the current map or profile as PNG.
- `u`: clear plot selection.
- `e`: open or focus elevation profile.
- Cmd-Z / Shift-Cmd-Z: undo or redo the last track edit.
- Cmd-X: cut a track after the current cursor point in a track plot.
- `q`: close plot window.

Mouse:

- Click or drag to move the white cursor dot to the nearest waypoint.
- Scroll/pan behavior depends on the plot mode and current map view.

## Plot Track(s) Window

Press Plot Track(s) to open a detailed map for selected tracks.

Behavior:

- Shows selected track maps.
- Arrow keys switch between selected tracks.
- Click or drag to move the cursor to the nearest waypoint.
- Double-click a point to open the waypoint inspector.

Track editing keys:

- `m` or Shift-click: set a square marker, the same size as the round cursor.
- `M` (Shift-M): swap the marker and cursor, keeping the selected range.
- Click another point in the selected track to move the range end, including
  points already inside the red range. Holding the range still allows dragging it.
- Holding a point or marked range shows grab feedback without making an edit;
  releasing without movement does not add an Undo step or save the GPX.
- `m` does not open the point information overlay.
- Delete/Backspace: delete the point range from marker to cursor after
  confirmation.
- `x`: cut the track after the cursor after confirmation.
- `a`, `A`, `i`, `h`, `+`, `-`, `c`, `z`, Shift-`Z`, `p`, `e`, `q`: same general behavior
  as the overview plot.

When points are deleted or a track is cut, the table and open plots are updated.
If an inspector table edit changes or deletes points, the open track plot and
elevation profile for that track are refreshed.

## Elevation Profile Window

Plot windows can open an elevation profile.

The profile shows elevation versus distance and follows the current plot cursor
and selection. It can also open the waypoint inspector by double-clicking when
appropriate.

Press `h` to open the separate elevation-profile key reference. It remains
open until you close it, and closes automatically with its parent profile.
In track view, the profile follows the active track, not the neighbouring
tracks retained on the Adventure Map. The profile supports the same cursor,
selection, editing, track-navigation, PNG export, undo, and redo controls as
the track plot. In addition, `y` fits the height axis to the elevations in the
currently visible distance range with five percent headroom above and below.
Press `0` to restore the zero-based default height axis; this does not change
the current distance zoom.

In both map and profile, `z` fits the current selection, Shift-`Z` fits the
complete current track, and `A` (Shift-A) shows all visible Adventure tracks.
The profile's All Tracks view is independent of the map viewport; Shift-`Z`
returns it to the current track. Lowercase `a` remains the map anchor command.

To correct an unnatural elevation spike, mark the range around it with `m`
or Shift-click, then move the cursor to the range's other end. Press `I`
(Shift-I), or choose **Interpolate Height** from the profile or marked-range
context menu. Heights between the first and last selected points become a
straight line over route distance; the endpoint heights remain unchanged.
Coordinates and timestamps are untouched. Separate GPX segments and disjoint
waypoint-table selections are handled independently, each requiring valid
endpoint heights. Coincident points use evenly spaced interpolation when
the entire selected range has zero length. The action is one Undo step and
does not change the map zoom. It is also available in the waypoint table's
context menu.

When the editor closes, plot and elevation windows close with it. Closing a
track plot also closes its associated elevation profile, and closing an
inspector closes the plot/elevation windows associated with that track.

## Waypoint Inspector

Open the inspector by:

- Double-clicking a track row.
- Pressing Inspect Track after selecting one track.
- Double-clicking a point in a plot window.

The inspector shows all waypoints of one track.

Inspector actions:

- Edit waypoint cells and press Enter.
- Delete selected waypoints with Backspace/Delete after confirmation.
- Undo inspector edits.
- Plot the inspected track.
- Save inspector edits to memory.
- Save & Exit to save edits to memory and close the inspector.
- Readjust Time to recalculate selected waypoint timestamps.
- Split Track Above to move the selected waypoint and all following waypoints into
  a new track.

The main editor Save writes all accepted inspector edits to disk.

## File Exports

PNG:

- Saves the current plot.
- If a multi-track plot is active, the editor can save multiple track PNGs.

Export:

- Creates a track report with optional overview maps, individual track maps,
  and elevation profiles. Open **Export** or **File > Diary Export…** in standalone
  GPX Editor, or **Adventure > Diary Export…** in myCamino. Under **Output format**,
  choose **PDF (.pdf)** for a fixed layout or **Word (.docx)** to edit the
  report's headings and tables. Maps and elevation profiles are separate
  images in Word; their internal labels and routes cannot be edited there.
- **All Shown / Selected Tracks / Stage Numbers** controls the entire report. Choose
  **Select Tracks** to open the track table when you want a custom selection.
- Hidden tracks and their linked photos are omitted in every scope. Shown
  non-counting tracks keep their pages and photos but appear as gray rows and
  dashed routes. The optional **Count** column shows their setting.
- Date and time are separate columns on the same row. The No. and Length
  columns fit their actual values, leaving more room for names. Separate Total
  and Average rows summarize shown, counted tracks; speed columns show averages.
- In Word, the summary, overview map, and individual track headings use
  Heading 1 so they are included when you insert a table of contents.
- Adventure Export remembers the report options and output destination for
  that Adventure. Tick a section to see its options. **Reset Export Options**
  uses the Adventure's current defaults without modifying any previous report.
- Photos follow their authored order within each track. For older control
  files with several maps before the photos, the export uses existing
  timestamps and GPS to identify the track. Enable **Include photos without
  an assigned stage** to append unresolved photos by date.
- **Remove name prefix** shortens names in the report only; GPX names stay intact.
- Export runs in the background and can be cancelled. The completed report opens
  in the default application; **Open Report** and **Show in Finder** remain available.
- Closing Export leaves the main map and editor open. Compatible saved
  backgrounds and cached tiles are reused without lowering print resolution.
  If a required map fails, the previous report is kept rather than replaced with
  a report containing missing-map error pages.
- The progress bar shows table, map, and save progress for PDF and Word.
  The current map reports tiles reused, downloaded, revalidated, or unavailable,
  and counts retries separately. The bar is full only after the file is saved.
- Overview detail adapts to the exported tracks' extent, not the size of the
  entire Adventure. Small selections can use the PDF Track zoom; large areas
  automatically lower the zoom to respect Maximum PDF map tiles. A higher
  Overview zoom can request extra detail, still within that tile limit.
- The overview map heading shows the number of visible tracks in the report.
  Totals and means are aligned in two rows, with average and moving speed
  together in the last column. The map uses the remaining printable space;
  an absent or disabled elevation profile leaves more room for the map.
- **Settings > Diary Export > Elevation Profile** controls the vertical scale in
  both PDF and Word. The default starts at the lowest elevation and uses a
  vertical span of at least **500 m**. Choose **Zero** for a sea-level reference,
  or **Maximum** to fit the highest plotted elevation without a minimum span.
  Below-sea-level elevations stay visible. Checkpoint times sit just above
  their markers, moving upward to avoid collisions. The frame adds space at
  the top only if a label needs it, without changing the elevation range.
  When the 250 m scale bar fits, it appears to the right of the frame.
- **Settings > Map Service > PDF provider** can override the slideshow-map
  provider for both report formats. For Geoapify, choose **OSM Bright** or **OSM Carto**.
  Interactive maps and generated slideshow maps keep their own provider settings.
  Both Geoapify styles use the existing Keychain credential; changing style needs
  different cached tiles on the first export.
- The Credential name is an account label, not one shared API key. Each provider
  has its own Keychain secret; PDFs and slideshow maps using that provider and
  account can reuse it. OSM needs no credential. The separate setup buttons
  change only the selected interactive, slideshow, or PDF provider.
- **Settings > Map Service > Tile Cache** shows local disk use. The default
  size limit is **5 GiB**, and automatic deletion by age is off. Enter **0** to
  disable either limit; otherwise the cache evicts least-recently-used eligible
  tiles when it needs space. These preferences belong to the computer, not the
  Adventure. **Clear Tile Cache** asks for confirmation and waits for active map
  work to finish. It does not remove generated maps, reports, or metadata.
  Provider freshness still applies independently: for example, public
  OpenStreetMap tiles may need revalidation even if they are kept on disk.
- **Report language** selects English or German for either format. Set the default
  under **Settings > Diary Export**. An Adventure can remember a different report
  language in Export without changing that default; names,
  map tile labels, and provider credits are not translated.
- PDF and Word give each track its own page, even when several tracks share a
  stage. The heading uses a short recording date. The assigned type is shown
  as a small symbol beside the statistics, which also summarize the visible
  tracks on the overview map. Long places use at most two lines.
  Start/end and roughly hourly markers share clock labels between the map,
  elevation profile's upper interior, and table, without checkpoint numbering.
  The table shows cumulative
  track distance, elevation, and average/moving speeds **since the previous
  checkpoint**; the first checkpoint has no interval speed.
- Defaults are 10 markers including endpoints, 60-minute spacing, a 100 m
  stationary radius, and breaks longer than 20 minutes. Adjust them under
  **Diary Export**. Breaks have amber double-circle markers, arrival/departure
  time ranges; the longest breaks take priority and occupy no more than
  half the markers. Untimed tracks have endpoints but no invented clock times.
- Short locality names and compact weather values with the slideshow's condition
  symbols appear on checkpoint rows, without separate Start/End/Break labels.
  Weather shows temperature in degrees, wind and precipitation; pressure,
  humidity and numerical cloud cover are omitted. Streets or landmarks are
  added where the location column has room. Without a locality, available
  district, street or landmark information is used; without a matching place
  record, the checkpoint's coordinates are printed rather than an invented name.
  PDF checkpoints reuse stored places and weather within **1 km**. Weather must
  also be within **30 minutes**; this does not loosen media-sidecar freshness.
  An Open-Meteo link appears at the weather column; full source and licence
  credits appear once at the end of the report.
  **Diary Export > Retrieve missing checkpoint information** fills gaps before
  rendering, following the Locations and Weather settings and weather consent.
  An undecided Adventure asks about weather on its first such PDF export.
  Results are saved only in **`<PDF name>-checkpoints.json`**, beside the report,
  for reuse on later exports. GPX and media sidecars remain unchanged. Keep this
  companion file to avoid repeating lookups. Disable retrieval for cache-only
  export, or disable either kind of enrichment in Diary Export.
  Offline and unavailable values remain unresolved rather than invented; completed
  lookups survive cancellation and can be continued by exporting again.
  A dense table keeps the endpoints and favors the longest breaks before evenly
  spaced checkpoints. It lists how many were omitted, and the map and profile
  show the same retained checkpoints. Day offsets mark midnight crossings.
- On Adventure Map, **Show Hidden Tracks / Hide Hidden Tracks** in the context
  menu displays hidden tracks in dashed light gray without changing their saved visibility
  or totals. Fit Entire Adventure includes their extents while they are displayed.
- **Map Generation > Overview labels** controls generated and PDF overviews.
  Automatic is the default for an unset choice: labels appear only when their
  combined measured width is at most 70% of the displayed routes' combined
  length. Closed tracks and separate segments count correctly. Explicit saved
  None or Track/date/length choices are preserved.
- Multi-map exports using public OpenStreetMap first try existing backgrounds
  and cached tiles without downloading. If tiles are missing, choose another
  provider, cancel, or explicitly proceed at your own responsibility. The
  warning explains that bulk downloading is prohibited by the OSM tile policy;
  confirmation is not permission from OSM. It applies only to this export, and
  server blocks are never bypassed. After changing provider settings, click
  Export again; your report options remain unchanged.

View File:

- Opens the source GPX file of the selected track in TextEdit.
- If unsaved edits exist, the editor asks whether to save first.

## Files Created by GPXEditor

Normal output:

- `<output>.gpx`: combined edited GPX.
- `<output>.gpx.bak`: backup of overwritten output.

Temporary recovery:

- `/tmp/myCamino-GPXEditor-recovery.gpx`

Optional exports:

- PNG plot images.
- PDF reports.

Embedded use from GPS Track Show:

- The editor returns the most recently saved GPX file to the main GUI.
- The main GUI uses that returned path as the active GPX track file.
- The main GUI then regenerates the track summary file, checks which track maps
  are stale, and checks whether the slide-show control file needs track-map
  updates.

## Troubleshooting

- If Save does nothing, check that an output file is set.
- If plotting is unavailable, required plotting dependencies may be missing.
- If map tiles are slow, the editor may be waiting for OpenStreetMap tile
  downloads.
- If a track has no time information, date edits may estimate point timestamps.
- Untimed tracks cannot automatically receive photos by exposure time, infer
  missing photo GPS, or participate in Day before/Day after matching until a
  start time has been confirmed and saved.
- If the main GUI opened the editor, use Save or Save & Exit so the saved GPX
  path is returned to the main GUI.
- If settings cannot be stored, check write access to the Adventure directory
  or to `~/Library/Application Support/myCamino GPX Editor` in standalone mode.
