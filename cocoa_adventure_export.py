"""One retained Cocoa dialog for Adventure and standalone track exports."""

# SPDX-License-Identifier: GPL-3.0-or-later

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from threading import Event

import objc
from AppKit import (
    NSAlert, NSAlertFirstButtonReturn, NSAlertSecondButtonReturn, NSBackingStoreBuffered, NSButton,
    NSButtonTypeSwitch, NSControlStateValueOn, NSImage, NSLineBreakByTruncatingTail, NSMakeRect,
    NSModalResponseOK, NSOpenPanel, NSPopUpButton, NSProgressIndicator, NSSavePanel, NSScrollView, NSTextField,
    NSView, NSWindow, NSWindowStyleMaskClosable, NSWindowStyleMaskMiniaturizable,
    NSWindowStyleMaskTitled, NSWorkspace,
)
from Foundation import NSLocale, NSObject, NSTimer, NSURL

from adventure_parameters import DIARY_EXPORT_SECTION
from adventure_report import (
    AdventureReportOptions, ReportTrack, checkpoint_phase_enabled, eligible_word_volumes, export_adventure_report,
    adventure_volumes, prepare_report_print_images, refresh_report_snapshots, report_blocks,
    report_destination_signature, select_report_content,
)
from gpx_pdf_summary import (
    DEFAULT_PDF_COLUMNS, PDF_CHECKPOINT_OPTIONS, PDF_COLUMNS, PDFExportCancelled, SummaryOptions,
    SummarySnapshot, pdf_report_parameters, report_output_path, summary_track,
)
from map_provider_utils import TileCacheMissError, TileRequestCancelled
from photo_report import DEFAULT_DENSITY, MAX_DENSITY, WORD_VOLUME_PHOTO_LIMIT, inspect_photos, read_photo_sections
from report_progress import ReportProgress
from track_types import track_ids
from window_lifecycle import WINDOW_REGISTRY


_WORKER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mycamino-export")
_SCOPES = ("visible", "selected", "stages")
_SAVED_SCOPE_INDEXES = (0, 2, 3)  # Keep old persisted Selected / Stage Numbers indexes.
_SPLIT_CHOICES = ("ask", "always", "never")
_EXPORT_HELP = {
    "diary": ("Diary Help", "Tagebuch-Hilfe", "MYCAMINO_DIARY_HELP"),
    "export": ("Export Help", "Export-Hilfe", "MYCAMINO_EXPORT_HELP"),
}
_COLUMN_HELP = {
    "row": "Row position in the track table.",
    "track_id": "Full stage-based Track ID, including any letter suffix.",
    "count": "Whether the track contributes to report totals and averages.",
    "name": "Track name, after applying Remove name prefix.",
    "date": "Recording date of the track.",
    "time": "Recording start time of the track.",
    "length": "Distance along the track, in kilometres.",
    "duration": "Elapsed time along the track, including stops.",
    "sum": "Running total of the lengths of tracks that count.",
    "distance": "Straight-line distance from the track endpoint to the anchor.",
    "speed": "Average speed including stops, in kilometres per hour.",
    "moving_speed": "Average speed while moving, in kilometres per hour.",
    "ascent": "Total elevation gained, in metres.",
    "descent": "Total elevation lost, in metres.",
    "npoints": "Number of points in the track.",
}


def open_export_help(topic, preferred_languages=None):
    from cocoa_help_document import show_help_document

    languages = NSLocale.preferredLanguages() if preferred_languages is None else preferred_languages
    primary = str(next(iter(languages), "en")).lower().split("-")[0].split("_")[0]
    english, german, filename = _EXPORT_HELP[topic]
    if primary == "de":
        return show_help_document(german, f"{filename}_DE.txt")
    return show_help_document(english, f"{filename}.txt")


@dataclass(frozen=True)
class ReportSelectionTrack:
    nr: int
    stage_number: int | None
    hidden: bool


def read_export_catalog(source, parse_row, cancel):
    from gpx_pdf_summary import check_cancelled

    check_cancelled(cancel)
    lines = source.lines
    if lines is None:
        lines = tuple(source.control_file.read_text(encoding="utf-8-sig").splitlines())
    snapshot = replace(source, lines=lines)
    return lines, read_photo_sections(snapshot, parse_row, cancel, resolve_legacy=False)


def prepare_export_photos(source, parse_row, selection, snapshot, options, ordered, cancel, progress):
    """Resolve older track associations and then inspect actual media, after approval."""
    from report_photo_cache import ReportPhotoCache

    progress("Matching photos to tracks...")
    tracks, scope, selected, numbers, unassigned, known_stages = selection
    sections = read_photo_sections(source, parse_row, cancel)
    _, photos = select_report_content(tracks, sections, scope, selected, numbers, unassigned=unassigned,
                                     known_stage_numbers=known_stages,
                                     include_date_chapters=options.include_date_chapters)
    if not photos:
        return (), ()
    cache = ReportPhotoCache()
    resolved, errors = inspect_photos(source, photos, cancel, progress, cache=cache)
    prepared, unreadable = prepare_report_print_images(resolved, snapshot, options, ordered, cache, cancel, progress)
    return prepared, errors + unreadable


def _read_diary_review(path, tracks, selection, dates, allow_new_dates, cancel, progress):
    from report_diary import diary_track_targets, match_diary, read_diary

    progress("Reading diary headings and image references...")
    diary = read_diary(path, cancel)
    targets = diary_track_targets(tracks, selection)
    return diary, match_diary(diary, targets, dates, allow_new_dates=allow_new_dates), targets


def _read_merge_review(report_path, diary_path, tracks, cancel, progress):
    from report_diary import DIARY_REVIEW_MESSAGES, DiaryTarget, diary_track_targets, match_diary, read_diary
    from report_diary_word import existing_targets, read_existing_report

    progress("Reading chapter headings from the existing report...")
    report = read_existing_report(report_path, cancel)
    diary = read_diary(diary_path, cancel)
    candidates, available = existing_targets(report, tracks)
    date_keys = tuple(key[1] for key in candidates if key[0] == "date")
    if tracks:
        targets = tuple(replace(t, enabled=False, unavailable="track_not_in_report")
                        if t.enabled and t.key not in candidates else t for t in diary_track_targets(tracks))
    else:
        # Without Adventure tracks, dates can identify chapters; old printed numbers cannot.
        date_chapters = {value.key for key, value in candidates.items() if key[0] == "date"}
        targets = tuple(target for target in available if target.key not in date_chapters)
        candidates.update((chapter.key, chapter) for chapter in report.chapters)
    matches = match_diary(diary, targets, date_keys)
    by_key = {target.key: target for target in targets}

    def report_candidate(target):
        chapter = candidates.get(target.key)
        return replace(target, key=chapter.key) if chapter is not None else target

    resolved = []
    for match in matches:
        key = match.target
        if key in candidates:
            chapter = candidates[key]
            if chapter.insertion is None:
                resolved.append(replace(match, target=None, excluded=True, review_reason="insertion_unclear",
                                        status=DIARY_REVIEW_MESSAGES["insertion_unclear"][0],
                                        candidates=(report_candidate(by_key.get(key) or
                                                    DiaryTarget(chapter.key, chapter.title)),)))
            else:
                resolved.append(replace(match, target=chapter.key))
        else:
            resolved.append(replace(match, candidates=tuple(report_candidate(t) for t in match.candidates)))
    return report, diary, tuple(resolved), available


def show_adventure_export(owner, directory, title, *, editor, parameters, settings,
                          source=None, parse_row=None, weather=None):
    controller = getattr(owner, "adventure_export_controller", None)
    if controller is None:
        controller = AdventureExportController.alloc().init()
        owner.adventure_export_controller = controller
    map_owner = hasattr(owner, "adventure_payload")
    key = owner.adventure_file if map_owner else getattr(owner, "current_project_file", None)
    settings_payload = ((owner.adventure_payload or {}).get("export_options") if map_owner
                        else getattr(owner, "adventure_export_options", None))

    def remember(values):
        if not key or key != (owner.adventure_file if map_owner else owner.current_project_file):
            return
        if map_owner:
            if owner.adventure_payload is None or owner.adventure_payload.get("export_options", {}) == values:
                return
            owner.adventure_payload["export_options"] = values
            owner.workspaceDocumentDidChange_("Export options")
        elif owner.adventure_export_options != values:
            owner.adventure_export_options = values
            owner.mark_dirty()

    def control_lines(path):
        editor_owner = owner.full_gui_controller if map_owner else owner
        read = getattr(editor_owner, "photo_report_control_lines", None)
        return read(path) if read is not None else None

    controller.present(Path(directory), title, editor, parameters, settings, source, parse_row, weather,
                       key=key, saved=settings_payload, remember=remember if key else None, control_lines=control_lines,
                       current_parameters=lambda: getattr(owner, "parameters", parameters))


def reset_adventure_export(owner):
    controller = getattr(owner, "adventure_export_controller", None)
    if controller is not None:
        controller.reset()


def word_volume_offer(options, blocks):
    return eligible_word_volumes(options, blocks)


def confirm_available_photos(sections, errors, has_track_content):
    count = sum(len(section.photos) for section in sections)
    can_proceed = count or has_track_content
    alert = NSAlert.alloc().init()
    alert.setMessageText_("Some photos could not be read." if count else "No selected photos could be read.")
    next_step = (f"Continue with the {count:,} readable photos?" if count else
                 "Export the table and maps without photos?" if can_proceed else "Nothing was saved.")
    alert.setInformativeText_(f"{len(errors):,} photo rows are unavailable. " + next_step)
    scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(0, 0, 475, 145))
    scroll.setHasVerticalScroller_(True)
    details = NSTextView.alloc().initWithFrame_(NSMakeRect(0, 0, 462, 145))
    details.setString_("\n".join(errors))
    details.setEditable_(False)
    scroll.setDocumentView_(details)
    alert.setAccessoryView_(scroll)
    if can_proceed:
        alert.addButtonWithTitle_("Export Available Content")
    alert.addButtonWithTitle_("Cancel" if can_proceed else "OK")
    return alert.runModal() == NSAlertFirstButtonReturn and bool(can_proceed)


class AdventureExportController(NSObject):
    def init(self):
        self = objc.super(AdventureExportController, self).init()
        if self is None:
            return None
        self.project = self.timer = self.future = self.result = None
        self.sections = ()
        self.catalog_lines = None
        self.project_key = None
        self._build()
        return self

    @objc.python_method
    def _build(self):
        self.window = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            NSMakeRect(0, 0, 780, 600),
            NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable,
            NSBackingStoreBuffered, False,
        )
        self.window.setTitle_("Export")
        self.window.setReleasedWhenClosed_(False)
        self.window.setDelegate_(self)
        self.window.center()
        root = self.window.contentView()
        self.scroll = NSScrollView.alloc().initWithFrame_(NSMakeRect(0, 100, 780, 500))
        self.scroll.setHasVerticalScroller_(True)
        self.scroll.setAutohidesScrollers_(True)
        root.addSubview_(self.scroll)
        self.body = NSView.alloc().init()
        self.scroll.setDocumentView_(self.body)
        self.rows, self.switches = [], {}

        def place(view, x, row, width, group=None, height=24, *, tip):
            self.rows.append((view, x, row, width, height, group))
            self.body.addSubview_(view)
            view.setToolTip_(tip)
            return view

        def label(value, x, row, width, group=None, *, tip):
            return place(NSTextField.labelWithString_(value), x, row, width, group, tip=tip)

        def button(value, action, x, row, width, *, tip, group=None, view=place):
            options = {"group": group} if group else {}
            return view(NSButton.buttonWithTitle_target_action_(value, self, action), x, row, width, tip=tip, **options)

        def field(value, x, row, width, group=None, *, tip):
            item = place(NSTextField.alloc().init(), x, row, width, group, tip=tip)
            item.setStringValue_(str(value))
            item.setTarget_(self)
            item.setAction_("optionsChanged:")
            item.cell().setSendsActionOnEndEditing_(True)
            return item

        def popup(choices, x, row, width, *, tip):
            item = place(NSPopUpButton.alloc().initWithFrame_pullsDown_(NSMakeRect(0, 0, 0, 0), False), x, row, width, tip=tip)
            for title, description in choices:
                item.addItemWithTitle_(title)
                item.lastItem().setToolTip_(description)
            item.setTarget_(self)
            item.setAction_("optionsChanged:")
            return item

        def check(value, x, row, width, enabled=False, group=None, *, tip):
            item = place(NSButton.buttonWithTitle_target_action_(value, self, "optionsChanged:"),
                         x, row, width, group, tip=tip)
            item.setButtonType_(NSButtonTypeSwitch)
            item.setState_(enabled)
            return item

        def section(key, name, row, enabled, *, tip, width=725):
            self.switches[key] = check(name, 20, row, width, enabled, tip=tip)

        label("Export maps, photos and a diary in one document.", 20, 0, 565,
              tip="Combine the enabled sections in one PDF or editable Word report.")
        self.export_help_button = button("Help", "exportHelp:", 621, 0, 84,
                                         tip="Explain every export option, including maps, photos, and diary chapters.")
        gear = button("Settings", "exportSettings:", 711, 0, 46,
                      tip=f"Open {DIARY_EXPORT_SECTION} settings for defaults, map providers, and report layout.")
        system_image = getattr(NSImage, "imageWithSystemSymbolName_accessibilityDescription_", None)
        image = system_image("gearshape", f"{DIARY_EXPORT_SECTION} settings") if system_image else None
        if image is not None:
            gear.setImage_(image)
            gear.setTitle_("")
        title_tip = "Set the title printed at the start of the report. Leave blank to use the Adventure name."
        label("Report title", 20, 1, 120, tip=title_tip)
        self.title_field = field("", 142, 1, 615, tip=title_tip)
        scope_tip = "Choose the tracks and associated content for all enabled sections. Hidden tracks are excluded."
        label("Stages", 20, 2, 120, tip=scope_tip)
        self.scope = popup((("All Shown", "Export all shown tracks."),
                            ("Selected Tracks", "Export only shown tracks selected in the Track Editor."),
                            ("Stage Numbers", "Export the shown tracks in the specified stages.")), 142, 2, 154, tip=scope_tip)
        self.numbers = field("", 306, 2, 270, tip="Enter stage numbers and inclusive ranges separated by commas, e.g. 2, 5-7, 11.")
        self.numbers.setPlaceholderString_("e.g. 2, 5-7, 11")
        self.select_tracks = button("Select Tracks\N{HORIZONTAL ELLIPSIS}", "selectTracks:", 590, 2, 167,
                                    tip="Open the Track Editor and use its current selection for export.")
        label("Output", 20, 3, 120, tip="Choose the format, page orientation, and language of the report.")
        self.format = popup((("PDF", "Write a fixed-layout PDF."), ("Word (.docx)", "Write an editable Word document.")),
                            142, 3, 134, tip="Choose PDF for fixed layout or Word for editable text and tables.")
        self.orientation = popup((("A4 Portrait", "Use upright A4 pages."), ("A4 Landscape", "Use wide A4 pages.")),
                                 282, 3, 147, tip="Choose the orientation of the report pages.")
        self.language = popup((("English", "Use English report labels and formatting."),
                               ("Deutsch", "Use German report labels and formatting.")), 438, 3, 110,
                              tip="Choose the report language. Track names and diary text are not translated.")
        destination_tip = "Set the path to the exported report. Existing reports are replaced only after confirmation."
        label("Output file", 20, 4, 120, tip=destination_tip)
        self.destination = field("", 142, 4, 502, tip=destination_tip)
        self.browse = button("Browse\N{HORIZONTAL ELLIPSIS}", "browseOutput:", 657, 4, 100,
                             tip="Choose the output filename and folder in the standard save dialog.")
        self.page_numbers = check("Page numbers", 20, 5, 160, True, tip="Print page numbers at the bottom of the report.")
        self.stage_header = check("Stage name and number in header", 181, 5, 260, True,
                                  tip="Repeat the current stage name and number in the page header.")
        self.adventure_header = check("Adventure name on every page", 460, 5, 296,
                                      tip="Repeat the Adventure report title in the page header.")
        self.offline = check("Work offline (use saved maps and checkpoint data)", 20, 6.5, 442,
                             tip="Use saved maps, usable cached tiles, and saved checkpoint data without requesting any online data.")
        split_tip = "Choose whether eligible large Word reports are split into volumes without dividing a stage."
        label("Split large files", 470, 6.5, 120, tip=split_tip)
        self.split_large_files = popup((("Ask", "Ask before splitting an eligible Word report."),
                                        ("Always", "Split eligible Word reports automatically."),
                                        ("Never", "Keep all content in one file.")), 590, 6.5, 167, tip=split_tip)
        self.resolutions = {}
        for label_text, key, x, value, tip in (
            ("Photo DPI", "photo_dpi", 20, 200, "Resolution of the photo pages at print size; higher values increase file size."),
            ("Output / profile DPI", "document_dpi", 246, 200, "Output resolution for rasterized PDF content and Word elevation profiles."),
            ("Map DPI", "map_dpi", 508, 600, "Resolution of embedded maps, separate from photos and profiles."),
        ):
            label(label_text, x, 6, 126, tip=tip)
            self.resolutions[key] = field(value, x + 128, 6, 65, tip=tip)
        section("A", "Overview", 7, True, tip="Include a track table, an overview map, or both.")
        self.include_table = check("Summary table", 36, 8, 205, True, "A",
                                   tip="Include the selected table columns and the totals and averages for counting tracks.")
        self.include_overview = check("Overview map", 247, 8, 205, False, "A",
                                      tip="Include one map covering all tracks in the report selection.")
        self.overview_profile = check("Overview elevation profile", 460, 8, 280, True, "A",
                                      tip="Show the combined elevation profile on the overview page when available.")
        self.columns = {}
        for index, (key, title, _) in enumerate(PDF_COLUMNS):
            if key == "nr":
                continue
            index = len(self.columns)
            self.columns[key] = check(title, 36 + (index % 4) * 178, 9 + index // 4, 176,
                                      key in DEFAULT_PDF_COLUMNS, "A", tip=_COLUMN_HELP[key])
        section("B", "Stage maps and statistics", 13, False,
                tip="Include an individual map page for each shown track in the selection.")
        self.stage_profile = check("Stage elevation profiles", 36, 14, 255, True, "B",
                                   tip="Add a profile of the track elevation below each individual map when available.")
        self.rotate_maps = check("Rotate maps", 312, 14, 220, False, "B",
                                 tip="Allow individual maps to rotate to make better use of the page.")
        self.statistics = check("Stage statistics", 36, 15, 255, True, "B",
                                tip="Show track statistics such as length, duration, speeds, ascent, and descent.")
        self.information = check("Stage information box", 312, 15, 236, True, "B",
                                 tip="Show the individual track's information box, including enabled checkpoints.")
        spec = (
            ("include_checkpoints", "Include checkpoints", 36, 16, "Show timed checkpoints and breaks on individual track pages."),
            ("include_checkpoint_places", "Include checkpoint names", 36, 17, "Show available place names for the checkpoints."),
            ("retrieve_checkpoint_places", "Retrieve missing names", 402, 17, "Look up missing checkpoint place names when online."),
            ("include_checkpoint_weather", "Include checkpoint weather", 36, 18, "Show available historical weather for the checkpoints."),
            ("retrieve_checkpoint_weather", "Retrieve missing weather", 402, 18, "Request missing historical weather when online."),
        )
        self.checkpoints = {key: check(title, x, row, 334, True, "B", tip=tip) for key, title, x, row, tip in spec}
        section("C", "Photos", 19, False, tip="Include selected photos in slideshow Control File order within each track.")
        density_tip = ("The layout may use fewer photos per page for balance, or exceed this limit by up to 10% "
                       "(at least one photo) only if it saves a page.")
        label("Max. photos per page", 36, 20, 168, "C", tip=density_tip)
        self.density = field(DEFAULT_DENSITY, 209, 20, 54, "C", tip=density_tip)
        self.unassigned = check("Include photos without an assigned stage", 283, 20, 465, False, "C",
                                tip="Include photos that could not be linked to a track in separate date sections.")
        self.photo_count = label("", 36, 21, 700, "C",
                                 tip="Count photo rows in the Control File before track selection and photo readability checks.")
        self.date_chapters = check("Include independent date chapters in a track selection", 20, 22, 700,
                                   tip="Keep date-only photo and diary chapters when exporting selected tracks or stage numbers.")
        prefix_tip = "Remove an exact leading prefix from track names in the report only. The original names stay unchanged."
        label("Remove name prefix", 20, 23, 185, tip=prefix_tip)
        self.prefix = field("", 209, 23, 548, tip=prefix_tip)
        self.refresh_snapshots = button("Refresh Map Snapshots...", "refreshMapSnapshots:", 20, 24, 222,
                                        tip="Refresh the selected Geoapify report backgrounds online without changing existing reports.")
        section("D", "Diary (Word document)", 25, False, width=233,
                tip="Include text and embedded pictures from a Word diary. Review their proposed destinations before export.")
        self.diary_help_button = button("\N{CIRCLED LATIN SMALL LETTER I}", "diaryHelp:", 259, 25, 30,
                                        tip="Explain how to format a Word diary, match dates and Track IDs, and include pictures.")
        image = system_image("info.circle", "Diary formatting help") if system_image else None
        if image is not None:
            self.diary_help_button.setImage_(image)
            self.diary_help_button.setTitle_("")
        self.diary_help_button.setAccessibilityLabel_("Diary formatting help")
        self.diary_path = field("", 36, 26, 602, "D", tip="Set the path to the Word (.docx) diary to include.")
        self.diary_path.setPlaceholderString_("Choose a Word diary (.docx)")
        self.diary_browse = button("Choose...", "browseDiary:", 647, 26, 110, group="D", tip="Choose an existing Word (.docx) diary.")
        self.merge_button = button("Insert into Existing Word Report...", "mergeDiary:", 36, 27, 305, group="D",
                                   tip="Add the diary to a new copy of an existing Word report without rebuilding its maps or photos.")

        def footer(view, x, y, width, height=28, *, tip):
            view.setFrame_(NSMakeRect(x, y, width, height))
            root.addSubview_(view)
            view.setToolTip_(tip)
            return view

        self.status = footer(NSTextField.labelWithString_(""), 20, 72, 737, 19, tip="See the current export status or any warnings.")
        self.status.setLineBreakMode_(NSLineBreakByTruncatingTail)
        self.progress_bar = footer(NSProgressIndicator.alloc().init(), 20, 52, 737, 12,
                                   tip="Track progress through preparation, writing, and saving.")
        self.progress_bar.setDisplayedWhenStopped_(True)
        self.progress_bar.setHidden_(True)
        self.open_button = button("Open", "openReport:", 20, 14, 78, view=footer, tip="Open the completed report in the default application.")
        self.reveal_button = button("Show in Finder", "revealReport:", 104, 14, 135, view=footer,
                                    tip="Reveal the completed file or volume folder in Finder.")
        self.reset_button = button("Reset Export Options", "resetExportOptions:", 242, 14, 170, view=footer,
                                   tip="Restore export defaults and clear this Adventure's saved export choices without deleting any files.")
        self.retry_button = button("Resume Online", "retryReport:", 242, 14, 170, view=footer,
                                   tip="Allow online map requests and resume the paused export from the current map.")
        self.cancel_button = button("Cancel Export", "cancelReport:", 417, 14, 138, view=footer,
                                    tip="Stop the export without replacing the previous report.")
        self.export_button = button("Export", "exportReport:", 564, 14, 90, view=footer,
                                    tip="Review any diary assignments and write the enabled sections to the chosen destination.")
        self.export_button.setKeyEquivalent_("\r")
        button("Close", "closeReport:", 663, 14, 94, view=footer, tip="Close this dialog and cancel an active export.")
        self._layout(reset=True)
        self._controls()

    @objc.python_method
    def _layout(self, *, reset=False):
        clip = self.scroll.contentView()
        old_height = self.body.frame().size.height
        old_y = clip.bounds().origin.y
        expanded = {key for key, switch in self.switches.items() if switch.state() and self._section_available(key)}
        visible = sorted({row for _, _, row, _, _, group in self.rows if group is None or group in expanded})
        positions = {row: index for index, row in enumerate(visible)}
        height = max(500, len(visible) * 32 + 28)
        self.body.setFrame_(NSMakeRect(0, 0, 765, height))
        for view, x, row, width, item_height, group in self.rows:
            show = group is None or group in expanded
            view.setHidden_(not show)
            if show:
                view.setFrame_(NSMakeRect(x, height - 34 - positions[row] * 32, width, item_height))
        from AppKit import NSMakePoint
        clip.scrollToPoint_(NSMakePoint(0, max(0, height - clip.bounds().size.height if reset
                                             else old_y + height - old_height)))
        self.scroll.reflectScrolledClipView_(clip)

    @objc.python_method
    def _section_available(self, key):
        if key == "D":
            return self.project is not None
        return getattr(self, "source" if key == "C" else "editor", None) is not None

    @objc.python_method
    def _preference_fields(self):
        text = dict(title=self.title_field, destination=self.destination, numbers=self.numbers, diary_path=self.diary_path,
                    prefix=self.prefix, density=self.density, **self.resolutions)
        checks = dict(include_table=self.include_table, include_overview=self.include_overview,
                      overview_profile=self.overview_profile, stage_profile=self.stage_profile,
                      rotate_maps=self.rotate_maps, statistics=self.statistics, information=self.information,
                      unassigned=self.unassigned, adventure_header=self.adventure_header,
                      stage_header=self.stage_header, page_numbers=self.page_numbers, work_offline=self.offline,
                      include_date_chapters=self.date_chapters,
                      **self.checkpoints, **{f"section_{key}": switch for key, switch in self.switches.items()},
                      **{f"column_{key}": check for key, check in self.columns.items()})
        popups = dict(scope=self.scope, format=self.format, orientation=self.orientation, language=self.language)
        return text, checks, popups

    @objc.python_method
    def _load_preferences(self, saved):
        text, checks, popups = self._preference_fields()
        defaults = pdf_report_parameters(self.parameters, SummaryOptions())
        has_tracks = self.editor is not None
        default_maps = has_tracks and self.remember is not None
        suggested_diary = self.project / "Jakobsweg-Tagebuch.docx"
        values = dict(title=self.default_title, destination=(self.default_title.replace("/", "-") or "Adventure") + ".pdf",
                      diary_path=str(suggested_diary) if suggested_diary.is_file() else "",
                      numbers="", prefix=self.parameters.get("pdf.remove_name_prefix", ""), density=str(DEFAULT_DENSITY),
                      document_dpi=str(self.parameters.get("pdf.document_dpi", 200)),
                      map_dpi=str(self.parameters.get("pdf.map_dpi", 600)), photo_dpi="200",
                      include_table=True, include_overview=default_maps, overview_profile=True, stage_profile=True,
                      rotate_maps=False, statistics=self.parameters.get("pdf.track_statistics", True),
                      information=self.parameters.get("pdf.track_info", True), unassigned=False,
                      adventure_header=False, stage_header=True, page_numbers=True, work_offline=False,
                      section_A=has_tracks, section_B=default_maps, section_C=self.source is not None and not has_tracks,
                      section_D=False, include_date_chapters=False,
                      scope=0, format=0, orientation=0, language=int(self.parameters.get("pdf.language") == "de"))
        values.update({key: defaults[parameter] for key, parameter in PDF_CHECKPOINT_OPTIONS})
        values.update({f"column_{key}": key in DEFAULT_PDF_COLUMNS for key in self.columns})
        saved = saved if isinstance(saved, dict) else {}
        for key, field in text.items():
            value = saved.get(key)
            value = value if isinstance(value, str) else values[key]
            if key in {"destination", "diary_path"} and value:
                value = str(self.project / Path(value).expanduser())
            field.setStringValue_(value)
        for key, field in checks.items():
            value = saved.get(key, saved.get("column_show") if key == "column_count" else None)
            field.setState_(value if type(value) is bool else values[key])
        for key, field in popups.items():
            value = saved.get(key)
            if key == "scope":
                value = _SAVED_SCOPE_INDEXES.index(value) if value in _SAVED_SCOPE_INDEXES else 0
            field.selectItemAtIndex_(value if type(value) is int and 0 <= value < field.numberOfItems() else values[key])
        choice = saved.get("split_large_files", "ask")
        self.split_large_files.selectItemAtIndex_(_SPLIT_CHOICES.index(choice) if choice in _SPLIT_CHOICES else 0)

    @objc.python_method
    def _remember_preferences(self):
        if self.project is None or self.remember is None:
            return
        text, checks, popups = self._preference_fields()
        values = {key: str(field.stringValue()) for key, field in text.items()}
        for key in ("destination", "diary_path"):
            if (value := values.get(key, "").strip()):
                try:
                    path = (self.project / Path(value).expanduser()).resolve()
                    values[key] = str(path.relative_to(self.project.resolve()) if path.is_relative_to(self.project.resolve()) else path)
                except (OSError, ValueError, RuntimeError):
                    pass
        values.update({key: bool(field.state()) for key, field in checks.items()})
        values.update({key: field.indexOfSelectedItem() for key, field in popups.items()})
        values["scope"] = _SAVED_SCOPE_INDEXES[values["scope"]]
        values["split_large_files"] = _SPLIT_CHOICES[self.split_large_files.indexOfSelectedItem()]
        self.remember(values)

    @objc.python_method
    def present(self, directory, title, editor, parameters, settings, source, parse_row, weather,
                *, key=None, saved=None, remember=None, control_lines=None, current_parameters=None):
        self.window.makeKeyAndOrderFront_(None)
        if self.future is not None:
            return
        project_key = key or directory
        fresh = self.project_key != project_key
        self.project_key, self.default_title, self.remember = project_key, title, remember
        self.project, self.editor, self.parameters, self.settings = directory, editor, parameters, settings
        self.source, self.parse_row, self.weather = source, parse_row, weather
        self.control_lines = control_lines
        self.current_parameters = current_parameters
        self.sections = ()
        self.catalog_lines = None
        if fresh:
            self._load_preferences(saved)
            self.result = None
        self._layout(reset=fresh)
        if source is not None:
            self._load_catalog()
        else:
            self._selection_status()

    @objc.python_method
    def reset(self):
        if self.timer is not None:
            self.timer.invalidate()
            self.timer = None
        if self.future is not None:
            self.cancel.set()
            self.future = None
        self.project = self.result = None
        self.project_key = self.remember = None
        self.control_lines = self.current_parameters = None
        self.sections = ()
        self.catalog_lines = None
        self.editor = self.source = self.settings = self.weather = None
        self.pending = self.retry = None
        self.window.orderOut_(None)
        WINDOW_REGISTRY.dismiss(self.window)

    @objc.python_method
    def _status(self, message):
        self.status.setStringValue_(message)
        self.status.setToolTip_(message or "See the current export status or any warnings.")

    @objc.python_method
    def _controls(self):
        busy = self.future is not None
        for item, *_ in self.rows:
            if isinstance(item, (NSButton, NSPopUpButton)) or (
                    isinstance(item, NSTextField) and item.isEditable()):
                item.setEnabled_(not busy)
        self.export_help_button.setEnabled_(True)
        self.diary_help_button.setEnabled_(True)
        editor = getattr(self, "editor", None)
        source = getattr(self, "source", None)
        for key in ("A", "B"):
            self.switches[key].setEnabled_(editor is not None and not busy)
        self.switches["C"].setEnabled_(source is not None and not busy)
        self.switches["D"].setEnabled_(self.project is not None and not busy)
        self.date_chapters.setEnabled_(not busy and self.scope.indexOfSelectedItem() != 0)
        self.select_tracks.setEnabled_(editor is not None and not busy)
        self.numbers.setEnabled_(not busy and self.scope.indexOfSelectedItem() == 2)
        has_maps = self.switches["B"].state() or (self.switches["A"].state() and self.include_overview.state())
        from adventure_parameters import effective_map_source
        current = getattr(self, "current_parameters", None)
        provider, _ = effective_map_source(current() if current else getattr(self, "parameters", {}), "report")
        project = (getattr(editor, "media_context", None) or {}).get("project_directory")
        self.refresh_snapshots.setEnabled_(bool(not busy and editor is not None and has_maps and not self.offline.state()
                                                and project and provider == "geoapify"))
        self.split_large_files.setEnabled_(bool(not busy and self.format.indexOfSelectedItem() == 1))
        self.resolutions["photo_dpi"].setEnabled_(bool(not busy and self.switches["C"].state()))
        self.resolutions["map_dpi"].setEnabled_(bool(not busy and has_maps))
        for button in (self.open_button, self.reveal_button):
            button.setHidden_(busy or self.result is None)
        self.cancel_button.setHidden_(not busy)
        self.export_button.setEnabled_(not busy and any(item.state() and self._section_available(key)
                                                       for key, item in self.switches.items()))
        self.reset_button.setHidden_(busy)
        self.retry_button.setHidden_(not busy or not self.progress.snapshot().retry_available)
        checkpoints = self.switches["B"].state() and self.checkpoints["include_checkpoints"].state()
        for item in ("places", "weather"):
            show = self.checkpoints[f"include_checkpoint_{item}"]
            show.setEnabled_(bool(checkpoints and not busy))
            self.checkpoints[f"retrieve_checkpoint_{item}"].setEnabled_(
                bool(checkpoints and show.state() and not busy and not self.offline.state()))
        total = sum(len(section.photos) for section in self.sections)
        known_ids = {track.nr for track in getattr(editor, "tracks", ())}
        unmatched = sum(ref.track_id not in known_ids
                        and not (len(section.track_ids) == 1 and section.track_ids[0] in known_ids)
                        for section in self.sections for ref in section.photos)
        note = f" ({unmatched:,} without an assigned stage)" if editor is not None and unmatched else ""
        self.photo_count.setStringValue_(f"{total:,} photos in the control file{note}.")

    @objc.python_method
    def _catalog_signature(self):
        try:
            stat = self.source.control_file.stat()
            return stat.st_ino, stat.st_size, stat.st_mtime_ns
        except OSError:
            return None

    @objc.python_method
    def _load_catalog(self, *, then_export=False):
        self.catalog_signature = self._catalog_signature()
        self._refresh_catalog_tracks()
        self._run("export_catalog" if then_export else "catalog", read_export_catalog,
                  (self.source, self.parse_row), inspect=False)

    @objc.python_method
    def _refresh_catalog_tracks(self):
        if self.editor is not None and not self._track_data_loading():
            self.source = replace(self.source, track_rows=tuple(
                dict(internal_id=track.nr, track_name=track.name,
                     stage_number=track.stage_number, hidden=track.hidden)
                for track in self.editor.tracks))

    @objc.python_method
    def _selection(self):
        sections = self.sections if self.switches["C"].state() and self.source is not None else ()
        tracks, scope, selected, numbers, unassigned = self._selection_inputs()
        return select_report_content(tracks, sections, scope, selected, numbers, unassigned=unassigned, estimate=True,
                                     include_date_chapters=bool(self.date_chapters.state()))

    @objc.python_method
    def _selection_inputs(self):
        return (tuple(self.editor.tracks) if self.editor is not None else (),
                _SCOPES[self.scope.indexOfSelectedItem()], tuple(getattr(self.editor, "selected_nrs", ())),
                str(self.numbers.stringValue()) if self.scope.indexOfSelectedItem() == 2 else "",
                bool(self.unassigned.state()))

    @objc.python_method
    def _track_data_loading(self):
        return bool(self.editor is not None and (getattr(self.editor, "track_load_timer", None) is not None
                    or getattr(self.editor, "processing_future", None) is not None))

    @objc.python_method
    def _selection_status(self):
        self._controls()
        if self.future is not None:
            return
        try:
            tracks, photos = self._selection()
            if self.result is None:
                if self._track_data_loading():
                    self._status("Preparing tracks in the background. You can still configure the report.")
                else:
                    self._status(f"{len(tracks):,} tracks, about {sum(len(s.photos) for s in photos):,} photos selected.")
        except ValueError as exc:
            self._status(str(exc))

    @objc.IBAction
    def optionsChanged_(self, sender):
        if sender is self.format:
            value = str(self.destination.stringValue()).strip()
            if value:
                self.destination.setStringValue_(str(report_output_path(value, self._format())))
        if sender in self.switches.values():
            self._layout()
        self._remember_preferences()
        self._selection_status()

    @objc.IBAction
    def resetExportOptions_(self, _sender):
        if self.future is not None:
            return
        current = getattr(self, "current_parameters", None)
        if current is not None:
            self.parameters = current()
        self._load_preferences(None)
        if self.remember is not None:
            self.remember({})
        self._layout()
        self._selection_status()

    @objc.IBAction
    def selectTracks_(self, _sender):
        if self.editor is not None:
            self.scope.selectItemAtIndex_(1)
            self._remember_preferences()
            self.editor.pdf_only_loading = False
            self.editor.show()

    @objc.IBAction
    def exportSettings_(self, _sender):
        self.settings(DIARY_EXPORT_SECTION)

    @objc.IBAction
    def diaryHelp_(self, _sender):
        open_export_help("diary")

    @objc.IBAction
    def exportHelp_(self, _sender):
        open_export_help("export")

    @objc.python_method
    def _format(self):
        return "docx" if self.format.indexOfSelectedItem() == 1 else "pdf"

    @objc.python_method
    def _output(self):
        value = str(self.destination.stringValue()).strip()
        if not value:
            raise ValueError("Choose an output file.")
        path = Path(value).expanduser()
        return report_output_path(self.project / path, self._format()).resolve()

    @objc.IBAction
    def browseOutput_(self, _sender):
        panel = NSSavePanel.savePanel()
        panel.setAllowedFileTypes_([self._format()])
        panel.setCanCreateDirectories_(True)
        try:
            current = self._output()
        except ValueError:
            current = self.project / f"Adventure.{self._format()}"
        panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(current.parent)))
        panel.setNameFieldStringValue_(current.name)
        if panel.runModal() in (NSModalResponseOK, NSAlertFirstButtonReturn) and panel.URL() is not None:
            self.destination.setStringValue_(str(panel.URL().path()))
            self._remember_preferences()

    @objc.python_method
    def _choose_word(self, message):
        panel = NSOpenPanel.openPanel()
        panel.setMessage_(message)
        panel.setAllowedFileTypes_(["docx"])
        panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(self.project)))
        return Path(str(panel.URL().path())) if panel.runModal() == NSModalResponseOK else None

    @objc.IBAction
    def browseDiary_(self, _sender):
        if path := self._choose_word("Choose the Word diary."):
            self.diary_path.setStringValue_(str(path))
            self._remember_preferences()

    @objc.python_method
    def _diary_source(self):
        name = str(self.diary_path.stringValue()).strip()
        path = (self.project / Path(name).expanduser()).resolve()
        if not name or path.suffix.casefold() != ".docx" or not path.is_file():
            raise ValueError("Choose an existing Word diary (.docx).")
        return path

    @objc.python_method
    def _diary_tracks(self, tracks, ids):
        from report_diary import DiaryReportTrack
        return tuple(DiaryReportTrack(track.nr, track.stage_number, ids[track.nr], track.name,
                                      (track.metrics or {}).get("time"), track.hidden) for track in tracks)

    @objc.IBAction
    def mergeDiary_(self, _sender):
        if self.future is not None or not self.window.makeFirstResponder_(None):
            return
        try:
            diary = self._diary_source()
            if self._track_data_loading():
                raise ValueError("Track data is still loading. Please try again in a moment.")
            if not (report := self._choose_word("Choose the existing Word report to extend.")):
                return
            if report.resolve() == diary:
                raise ValueError("The report and diary must be different files.")
            panel = NSSavePanel.savePanel()
            panel.setAllowedFileTypes_(["docx"])
            panel.setCanCreateDirectories_(True)
            panel.setDirectoryURL_(NSURL.fileURLWithPath_(str(report.parent)))
            language = ("en", "de")[self.language.indexOfSelectedItem()]
            label = "mit Tagebuch" if language == "de" else "with diary"
            panel.setNameFieldStringValue_(f"{report.stem} \u2013 {label}.docx")
            if panel.runModal() != NSModalResponseOK:
                return
            output = Path(str(panel.URL().path())).resolve()
            if output in {report.resolve(), diary}:
                raise ValueError("Choose a new file, not the existing report or diary.")
            tracks = tuple(getattr(self.editor, "tracks", ()))
            signature = report_destination_signature(output)
            self.pending = output, signature, language
            self.result = self.retry = None
            self._remember_preferences()
            self._run("merge_review", _read_merge_review, (report, diary, self._diary_tracks(tracks, track_ids(tracks))))
        except (OSError, ValueError, RuntimeError) as exc:
            self._status(str(exc))

    @objc.python_method
    def _options(self):
        def integer(field, title, low, high):
            value = str(field.stringValue()).strip()
            if not (value.isascii() and value.isdecimal() and len(value) <= 4 and low <= int(value) <= high):
                raise ValueError(f"{title} must be a whole number between {low} and {high}.")
            return int(value)
        overview, maps, photos = (bool(self.switches[key].state()) and self._section_available(key) for key in ("A", "B", "C"))
        summary = SummaryOptions(
            columns=tuple(key for key, col in self.columns.items() if col.state() == NSControlStateValueOn),
            orientation=("portrait", "landscape")[self.orientation.indexOfSelectedItem()],
            include_overview=overview and bool(self.include_overview.state()), include_track_maps=maps,
            elevation_profile=bool(self.stage_profile.state()), rotate_maps=bool(self.rotate_maps.state()),
            name_prefix=str(self.prefix.stringValue()), output_format=self._format(),
            language=("en", "de")[self.language.indexOfSelectedItem()],
            work_offline=bool(self.offline.state()),
            **{key: bool(field.state()) for key, field in self.checkpoints.items()},
        )
        return AdventureReportOptions(
            summary, table=overview and bool(self.include_table.state()), photos=photos,
            unassigned_photos=bool(self.unassigned.state()),
            density=integer(self.density, "Photos per page", 1, MAX_DENSITY) if photos else DEFAULT_DENSITY,
            photo_dpi=integer(self.resolutions["photo_dpi"], "Photo DPI", 72, 1200) if photos else 200,
            document_dpi=integer(self.resolutions["document_dpi"], "Output DPI", 72, 1200),
            map_dpi=(integer(self.resolutions["map_dpi"], "Map DPI", 72, 2400)
                     if summary.include_overview or maps else 600),
            page_numbers=bool(self.page_numbers.state()), stage_header=bool(self.stage_header.state()),
            adventure_header=bool(self.adventure_header.state()),
            overview_profile=bool(self.overview_profile.state()), statistics=bool(self.statistics.state()),
            information=bool(self.information.state()),
            split_large_files=_SPLIT_CHOICES[self.split_large_files.indexOfSelectedItem()],
            include_date_chapters=bool(self.date_chapters.state()),
        )

    @objc.IBAction
    def exportReport_(self, _sender):
        if self.future is not None or not self.window.makeFirstResponder_(None):
            return
        self._remember_preferences()
        if self.switches["C"].state() and self.source is not None:
            lines = self.control_lines(self.source.control_file) if self.control_lines else self.source.lines
            if lines != self.source.lines or self.catalog_signature != self._catalog_signature():
                self.source = replace(self.source, lines=lines)
                self._load_catalog(then_export=True)
                return
        try:
            options, output = self._options(), self._output()
            diary_path = self._diary_source() if "D" in self.switches and self.switches["D"].state() else None
            if output == diary_path:
                raise ValueError("Choose a filename different from the diary.")
            selection = self._selection_inputs()
            editor_tracks, scope, selected_ids, stage_numbers, unassigned = selection
            tracks, photos = select_report_content(editor_tracks, self.sections if options.photos else (), scope,
                selected_ids, stage_numbers, unassigned=unassigned, estimate=True,
                include_date_chapters=options.include_date_chapters)
            map_count = options.summary.include_overview or options.summary.include_track_maps
            use_tracks = options.table or map_count
            if use_tracks and self._track_data_loading():
                raise ValueError("Track data is still loading. Please try again in a moment.")
            if use_tracks and not tracks:
                raise ValueError("Choose tracks, or turn off the table and map sections.")
            if options.table and not options.summary.columns:
                raise ValueError("Choose at least one column for the summary table.")
            if not (use_tracks or photos or diary_path):
                raise ValueError("No matching content. Enable a section and select tracks or photos.")
            if options.summary.output_format == "docx" or diary_path is not None:
                from gpx_word_summary import require_word_export
                require_word_export()
            if use_tracks and any(not item.metrics or item.metrics_dirty for item in tracks):
                raise ValueError("Track data is still loading. Please try again in a moment.")
            if self.source is not None and output == self.source.control_file.resolve():
                raise ValueError("Choose a filename different from the control file.")
            if self.editor is not None and (saved := self.editor.current_output_path()) is not None:
                if output == Path(saved).resolve():
                    raise ValueError("Choose a filename different from the track document.")
            title = str(self.title_field.stringValue()).strip() or self.project.name
            selected = {track.nr for track in tracks} if use_tracks else set()
            identities = track_ids(editor_tracks)
            snapshot = SummarySnapshot(title, tuple(summary_track(track, index, identities)
                for index, track in enumerate(editor_tracks, 1) if track.nr in selected), options.summary)
            order = tuple(ReportTrack(track.nr, track.stage_number, identities[track.nr], track.name,
                                      (track.metrics or {}).get("time")) for track in tracks)
            estimated_blocks = report_blocks(snapshot, options, photos, ordered_tracks=order)
            destination = self._approve_output(output, options, estimated_blocks)
            if destination is None:
                self._status("Export cancelled. No output files were replaced.")
                return
            split, expected_destination = destination
            renderer = None
            if map_count:
                renderer = self._map_renderer(output, options, tracks)
            self.pending = output, snapshot, options, renderer, order, split, expected_destination
        except (OSError, ValueError, RuntimeError) as exc:
            self._status(str(exc))
            return
        self.result = self.retry = None
        self.progress = ReportProgress()
        phases = []
        if diary_path:
            phases.append("Reviewing diary")
        if photos:
            phases.extend(("Checking photos", "Preparing print images", "Planning photo pages"))
        if renderer is not None and checkpoint_phase_enabled(options, renderer.project_parameters):
            phases.append("Preparing checkpoints")
        self.progress.configure((*phases, "Writing report", "Saving"))
        if diary_path:
            from adventure_report import _report_day
            self.pending_photo_context = editor_tracks, scope, selected_ids, stage_numbers, unassigned, photos
            dates = tuple(day for section in photos if section.independent_date and (day := _report_day(section.date)))
            self.progress.start_phase("Reviewing diary", 1, "Reading diary")
            self._run("diary_review", _read_diary_review,
                      (diary_path, self._diary_tracks(editor_tracks, identities), {t.nr for t in tracks}, dates,
                       scope == "visible" or options.include_date_chapters), progress=self.progress)
            return
        AdventureExportController._start_photo_preparation(self, editor_tracks, scope, selected_ids, stage_numbers,
                                                           unassigned, photos)

    @objc.python_method
    def _start_photo_preparation(self, editor_tracks, scope, selected_ids, stage_numbers, unassigned, photos):
        _, snapshot, options, _, order, _, _ = self.pending
        if photos:
            self._refresh_catalog_tracks()
            source = replace(self.source, lines=self.catalog_lines)
            track_selection = tuple(ReportSelectionTrack(track.nr, track.stage_number, track.hidden) for track in editor_tracks)
            known_stages = frozenset(section.number for section in self.sections if section.number is not None)
            self._run("inspect", prepare_export_photos,
                      (source, self.parse_row, (track_selection, scope, selected_ids, stage_numbers, unassigned, known_stages),
                       snapshot, options, order),
                      progress=self.progress)
        else:
            self._begin_write(())

    @objc.python_method
    def _confirm(self, title, details, buttons):
        alert = NSAlert.alloc().init()
        alert.setMessageText_(title)
        alert.setInformativeText_(details)
        for button in buttons:
            alert.addButtonWithTitle_(button)
        alert.buttons()[-1].setKeyEquivalent_("\N{ESCAPE}")
        return alert.runModal()

    @objc.python_method
    def _approve_output(self, path, options, estimated_blocks):
        split = False
        preference = None
        proposed = word_volume_offer(options, estimated_blocks)
        if proposed and options.split_large_files == "always":
            split = True
        elif proposed:
            counts = [sum(len(s.photos) for b in group for s in b.photos) for group in proposed]
            extra = ("\nSome consecutive stage content exceeds 1,000 photos but will remain together."
                     if max(counts) > WORD_VOLUME_PHOTO_LIMIT else "")
            response = self._confirm(f"Split this Word export of about {sum(counts):,} photos?",
                f"Save about {len(proposed)} numbered volumes in a new folder, or keep one document. "
                "The final count may change after the photos are checked. The overview appears in the first volume only." + extra,
                ("Yes", "No", "Never", "Always Split", "Cancel"))
            choice = response - NSAlertFirstButtonReturn
            if choice in (2, 3):
                preference = "never" if choice == 2 else "always"
            if choice in (0, 3):
                split = True
            elif choice not in (1, 2):
                return None
        signature = None
        if not split:
            signature = report_destination_signature(path)
            if path.is_dir():
                raise ValueError("Choose a report filename, not an existing directory.")
            if signature is not None and self._confirm("Replace existing report?", str(path),
                                                      ("Replace", "Cancel")) != NSAlertFirstButtonReturn:
                return None
        if preference is not None:
            self.split_large_files.selectItemAtIndex_(_SPLIT_CHOICES.index(preference))
            self._remember_preferences()
        return split, signature

    @objc.python_method
    def _begin_write(self, sections):
        path, snapshot, options, renderer, ordered, split, expected_destination = self.pending
        self.pending = None
        blocks = report_blocks(snapshot, options, sections, ordered_tracks=ordered)
        if not blocks:
            self._status("No readable content remains to export.")
            return
        volumes = adventure_volumes(blocks) if split else (blocks,)
        if renderer is not None and self.weather and options.summary.include_track_maps and options.information:
            flags = renderer.project_parameters
            if (flags["pdf.checkpoints"] and flags["pdf.checkpoint_weather"]
                    and flags["pdf.retrieve_checkpoint_data"] and flags["pdf.retrieve_checkpoint_weather"]):
                self.weather()
                self.editor.sync_pdf_project_settings()
                for key, value in self.editor.project_parameters.items():
                    if key.startswith("weather."):
                        flags[key] = value
        self.retry = (path, snapshot, options, volumes, renderer, split, expected_destination)
        self._write()

    @objc.python_method
    def _map_renderer(self, path, options, tracks):
        from GPXEditor import PDFMapRenderer
        self.editor.sync_pdf_project_settings()
        return PDFMapRenderer(self.editor, tracks, options.summary, Event(), ReportProgress(),
                              checkpoint_sidecar_path=path.with_name(path.stem + "-checkpoints.json"))

    @objc.python_method
    def _write(self, *, allow_osm=False):
        path, snapshot, options, volumes, renderer, split, expected_destination = self.retry
        cancel, progress = Event(), self.progress
        if renderer is not None:
            renderer.cancel = cancel
            renderer.progress = progress
            renderer.map_pause_on_transfer_failure = True
            if allow_osm:
                renderer.map_cache_only = False
        self._run("write", partial(export_adventure_report, split=split, expected_destination=expected_destination),
                  (path, snapshot, options, volumes, renderer),
                  cancel=cancel, progress=progress)

    @objc.python_method
    def _run(self, kind, work, args, *, inspect=True, cancel=None, progress=None):
        self.cancel, self.progress = cancel or Event(), progress or ReportProgress()
        self.kind = kind
        params = (*args, self.cancel, self.progress) if inspect else (*args, self.cancel)
        self.future = _WORKER.submit(work, *params)
        self.progress_bar.setHidden_(False)
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            .1, self, "pollExport:", None, True)
        self._controls()
        self._status("Reading the control file..." if kind in {"catalog", "export_catalog"} else "Preparing export...")

    def pollExport_(self, _timer):
        if self.future is None:
            return
        state = self.progress.snapshot()
        if not self.future.done():
            self.retry_button.setHidden_(not state.retry_available or self.cancel.is_set())
            if self.kind not in {"catalog", "export_catalog"}:
                self._status("Cancelling..." if self.cancel.is_set() else state.label)
            fraction = state.fraction
            self.progress_bar.setIndeterminate_(fraction is None)
            if fraction is None:
                self.progress_bar.startAnimation_(None)
            else:
                self.progress_bar.stopAnimation_(None)
                self.progress_bar.setMaxValue_(1.0)
                self.progress_bar.setDoubleValue_(fraction)
            return
        self.timer.invalidate()
        self.timer = None
        self.progress_bar.stopAnimation_(None)
        future, self.future = self.future, None
        self._controls()
        try:
            result = future.result()
            if self.kind not in {"write", "refresh", "merge_write"} and self.cancel.is_set():
                raise PDFExportCancelled()
            if self.kind in {"catalog", "export_catalog"}:
                self.progress_bar.setHidden_(True)
                self.catalog_lines, self.sections = result
                self._selection_status()
                if self.kind == "export_catalog":
                    self.exportReport_(None)
            elif self.kind == "diary_review":
                from cocoa_diary_review import review_diary_table
                from report_diary_review import new_report_review

                diary, matches, targets = result
                output, snapshot, options, renderer, order, split, signature = self.pending
                review = new_report_review(matches, targets, options, order, self.pending_photo_context[-1])
                approved = review_diary_table(diary, review)
                if approved is None:
                    raise PDFExportCancelled()
                assignments, anchors = approved
                options = replace(options, diary=diary, diary_sections=tuple(assignments.items()),
                                  diary_date_anchors=tuple(anchors.items()))
                self.pending = output, snapshot, options, renderer, order, split, signature
                self.progress.add_warnings(diary.warnings)
                self.progress.advance_phase()
                self._start_photo_preparation(*self.pending_photo_context)
            elif self.kind == "merge_review":
                from cocoa_diary_review import review_diary_table
                from report_diary_review import word_report_review
                from report_diary_word import merge_diary_groups, merge_existing_report

                report, diary, matches, targets = result
                output, expected, language = self.pending
                self.pending = None
                review, aliases = word_report_review(report, diary, matches, targets, language)
                approved = review_diary_table(diary, review)
                if approved is None:
                    raise PDFExportCancelled()
                assignments, anchors = approved
                groups = merge_diary_groups(report, assignments, date_anchors=anchors)
                if not groups and self._confirm(
                        "Refresh Word layout only?",
                        "No diary sections will be changed. Write a new copy with flowing photo rows "
                        "and a refreshed table of contents?",
                        ("Refresh in Copy", "Cancel")) != NSAlertFirstButtonReturn:
                    self.progress_bar.setHidden_(True)
                    self._status("No output files were replaced.")
                    return
                self._run("merge_write", partial(merge_existing_report, replace_imported=True, aliases=aliases,
                                                 refresh_layout=not groups),
                          (report, diary, groups, output, expected, language))
            elif self.kind == "inspect":
                sections, errors = result
                options = self.pending[2]
                track_content = (options.table or options.summary.include_overview or options.summary.include_track_maps
                                 or options.diary_sections)
                if errors and not confirm_available_photos(sections, errors, track_content):
                    self.pending = None
                    self._status("Export cancelled. No output files were replaced.")
                else:
                    self._begin_write(sections)
            elif self.kind == "refresh":
                self.retry = None
                self.progress_bar.setIndeterminate_(False)
                self.progress_bar.setDoubleValue_(1.0)
                self._status(f"Refreshed {result} map snapshot(s).")
            else:
                if self.kind == "merge_write":
                    result, warnings = result
                else:
                    warnings = self.progress.warnings()
                self.result = result
                self.retry = None
                self._controls()
                self.progress_bar.setIndeterminate_(False)
                self.progress_bar.setDoubleValue_(1.0)
                name = result[0].parent.name if isinstance(result, tuple) else result.name
                self._status(f"Saved {name}." + (f" {len(warnings)} diary warning(s)." if warnings else ""))
                if warnings:
                    self.status.setToolTip_("\n".join(warnings))
                    self._confirm("Diary export notes", "\n".join(warnings), ("OK",))
                self.openReport_(None)
        except (PDFExportCancelled, TileRequestCancelled):
            self.pending = None
            self.retry = None
            self._status("Export cancelled. No output files were replaced.")
        except TileCacheMissError:
            if self.kind != "write" or not self.retry or not self.retry[4].map_cache_only:
                self.retry = None
                self._status("A required map is not available offline. Enable network access and try again.")
                return
            response = self.editor.confirm_pdf_osm_downloads()
            if response == NSAlertSecondButtonReturn:
                self._write(allow_osm=True)
            elif response == NSAlertFirstButtonReturn:
                self.settings("Map Service")
                self.retry = None
                self._status("Choose a map provider in Settings and try Export again.")
            else:
                self.retry = None
                self._status("Export cancelled.")
        except Exception as exc:
            self.pending = self.retry = None
            self._status(f"Export failed: {exc}")

    @objc.IBAction
    def retryReport_(self, _sender):
        if self.future is None or self.kind not in {"write", "refresh"} or not self.progress.snapshot().retry_available:
            return
        renderer = self.retry[4]
        if renderer.map_cache_only:
            response = self.editor.confirm_pdf_osm_downloads()
            if response == NSAlertFirstButtonReturn:
                self.cancel.set()
                self.settings("Map Service")
                return
            if response != NSAlertSecondButtonReturn:
                return
            renderer.map_cache_only = False
        self.retry_button.setHidden_(True)
        renderer.map_retry_requested.set()

    @objc.IBAction
    def refreshMapSnapshots_(self, _sender):
        if self.future is not None or not self.window.makeFirstResponder_(None):
            return
        try:
            options, output = self._options(), self._output()
            tracks, _ = self._selection()
            if not tracks or not (options.summary.include_overview or options.summary.include_track_maps):
                raise ValueError("Select tracks and at least one map to refresh.")
            if any(not track.metrics or track.metrics_dirty for track in tracks):
                raise ValueError("Track data is still loading. Please try again in a moment.")
            renderer = self._map_renderer(output, options, tracks)
            if renderer.map_snapshots is None or options.summary.work_offline:
                raise ValueError("Refreshing requires Geoapify, an Adventure, and an online export.")
        except (ValueError, RuntimeError) as exc:
            self._status(str(exc))
            return
        if self._confirm("Refresh selected map snapshots?",
                         "This contacts Geoapify for the selected report views. The previous snapshots remain "
                         "available until their replacements are ready. No report or slideshow maps will be changed.",
                         ("Refresh", "Cancel")) != NSAlertFirstButtonReturn:
            return
        self.retry = (None, None, None, None, renderer)
        progress = ReportProgress()
        phases = ("Preparing checkpoints",) if checkpoint_phase_enabled(options, renderer.project_parameters) else ()
        progress.configure((*phases, "Writing report", "Saving"))
        self._run("refresh", refresh_report_snapshots, (renderer, options), progress=progress)

    @objc.IBAction
    def cancelReport_(self, _sender):
        if self.future is not None:
            self.cancel.set()

    @objc.IBAction
    def closeReport_(self, _sender):
        self.window.performClose_(None)

    def windowShouldClose_(self, window):
        if not window.makeFirstResponder_(None):
            return False
        self.cancelReport_(None)
        window.orderOut_(None)
        WINDOW_REGISTRY.dismiss(window)
        return False

    @objc.IBAction
    def openReport_(self, _sender):
        path = self.result[0] if isinstance(self.result, tuple) else self.result
        if path:
            NSWorkspace.sharedWorkspace().openURL_(NSURL.fileURLWithPath_(str(path)))

    @objc.IBAction
    def revealReport_(self, _sender):
        path = self.result[0].parent if isinstance(self.result, tuple) else self.result
        if path:
            NSWorkspace.sharedWorkspace().activateFileViewerSelectingURLs_([NSURL.fileURLWithPath_(str(path))])
