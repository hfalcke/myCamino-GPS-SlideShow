"""The review table edits placements, not tracks or immutable Word headings."""

from dataclasses import replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest

from docx import Document

from adventure_report import AdventureReportOptions, ReportTrack, report_blocks
from gpx_pdf_summary import SummaryOptions, SummarySnapshot
from report_diary import DiaryReportTrack, diary_track_targets, match_diary, read_diary
from report_diary_review import REVIEW, SKIP, new_report_review, word_report_review
from report_diary_word import mark_chapter, mark_insertion, merge_diary_groups, merge_existing_report
from report_progress import ReportProgress


class DiaryReviewTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.root = Path(directory)
        self.source = self.root / "diary.docx"
        doc = Document()
        for title in ("Etappe 31, 03.01.2022", "Etappe 30a, 01.01.2022", "Notes, 02.01.2022"):
            doc.add_heading(title, 1)
            doc.add_paragraph("Diary text.")
        doc.save(self.source)
        self.diary = read_diary(self.source)
        self.ids = tuple(entry.uid for entry in self.diary.sections)
        self.tracks = (DiaryReportTrack(1, 30, "30a", "First route", date(2022, 1, 1), False),
                       DiaryReportTrack(2, 30, "30b", "Second route", date(2022, 1, 1), False),
                       DiaryReportTrack(3, 31, "31", "Third route", date(2022, 1, 3), False))
        self.order = tuple(ReportTrack(t.nr, t.report_stage, t.track_id, t.name, t.date) for t in self.tracks)
        self.options = AdventureReportOptions(SummaryOptions(include_track_maps=True, language="de"), table=False)
        self.snapshot = SummarySnapshot("Tour", (), self.options.summary)
        targets = diary_track_targets(self.tracks)
        self.model = new_report_review(match_diary(self.diary, targets), targets, self.options, self.order, ())

    def row(self, model, key):
        return next(i for i, row in enumerate(model.rows()) if row.slot == key)

    def test_rows_follow_report_not_diary_source_and_30a_is_one_main_heading(self):
        rows = self.model.rows()
        self.assertEqual([r.title for r in rows if r.heading and r.slot != SKIP],
                         ["Etappe 30a: First route", "Etappe 30b: Second route",
                          "Notes, 02.01.2022", "Etappe 31: Third route"])
        self.assertEqual([r.uid for r in rows if r.uid], [self.ids[1], self.ids[2], self.ids[0]])
        self.assertEqual(rows[1].detail, "Tagebuch")
        self.assertFalse(rows[1].heading)

    def test_move_to_second_member_reorder_within_chapter_and_skip(self):
        first, second, dated = self.ids
        self.assertTrue(self.model.drop((second,), self.row(self.model, ("chapter-head", ("track-entry", 2))), on=True))
        self.assertTrue(self.model.paste_on((first,), self.row(self.model, ("track", 2))))
        self.assertTrue(self.model.move((dated,), SKIP))
        assignments = self.model.export()
        self.assertEqual([s.uid for s in assignments["track", 2]], [first, second])
        self.assertNotIn(dated, [s.uid for entries in assignments.values() for s in entries])
        blocks = report_blocks(self.snapshot, replace(self.options, diary_sections=tuple(assignments.items())), (), self.order)
        self.assertEqual([b.track_id for b in blocks if b.kind == "track"], [1, 2, 3])
        self.assertEqual([(b.track_id, tuple(s.uid for s in b.diary_sections)) for b in blocks if b.kind == "diary"],
                         [(2, (first, second))])

    def test_move_standalone_date_before_specific_member_without_changing_title(self):
        dated = self.ids[2]
        self.assertTrue(self.model.paste_on((dated,), self.row(self.model, ("chapter-head", ("track-entry", 2)))))
        options = replace(self.options, diary_sections=tuple(self.model.export().items()),
                          diary_date_anchors=tuple(self.model.export_dates().items()))
        blocks = report_blocks(self.snapshot, options, (), self.order)
        row = next(i for i, b in enumerate(blocks) if b.stage_key == ("date", date(2022, 1, 2)))
        self.assertEqual(blocks[row].title, "Notes, 02.01.2022")
        self.assertEqual(blocks[row + 1].track_id, 2)

    def test_word_merge_uses_review_order_without_renaming_existing_chapters(self):
        from cocoa_adventure_export import _read_merge_review

        source, output = self.root / "existing.docx", self.root / "merged.docx"
        doc = Document()
        title_a, title_b = "Stage 30a: First route (01/01/2022)", "Stage 31: Third route (01/03/2022)"
        for title in (title_a, title_b):
            doc.add_heading(title, 1)
            doc.add_paragraph("Original text.")
        doc.save(source)
        report, diary, matches, targets = _read_merge_review(source, self.source, self.tracks, None, lambda _: None)
        model, _ = word_report_review(report, diary, matches, targets, "en")
        chapter_a = report.chapters[0].key
        self.assertTrue(model.drop((self.ids[0],), self.row(model, ("chapter-head", chapter_a)), on=True))
        groups = merge_diary_groups(report, model.export(), date_anchors=model.export_dates())
        merge_existing_report(report, diary, groups, output, None, "en", Event(), ReportProgress())
        headings = [(p.text, p.style.name) for p in Document(output).paragraphs if p.style.name.startswith("Heading")]
        self.assertEqual(headings, [(title_a, "Heading 1"), ("Etappe 30, 01.01.2022", "Heading 2"),
                                    ("Etappe 31, 03.01.2022", "Heading 2"), ("Notes, 02.01.2022", "Heading 1"),
                                    (title_b, "Heading 1")])


class DiaryTrackMatchingTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.root = Path(directory)
        self.tracks = (DiaryReportTrack(34, 30, "30a", "Is-sur-Tille - Dijon", date(2021, 7, 16), False),
                       DiaryReportTrack(35, 30, "30b", "Dijon - Chenove", date(2021, 7, 17), False),
                       DiaryReportTrack(36, 30, "30c", "Chenove - Nuits-Saint-Georges", date(2021, 7, 17), False))
        self.options = AdventureReportOptions(SummaryOptions(include_track_maps=True, language="de"))
        self.order = tuple(ReportTrack(t.nr, t.report_stage, t.track_id, t.name, t.date) for t in self.tracks)

    def make_diary(self, headings):
        source = self.root / "diary.docx"
        doc = Document()
        for heading in headings:
            doc.add_heading(heading, 1)
            doc.add_paragraph("Diary text.")
        doc.save(source)
        return read_diary(source)

    def test_explicit_member_formats_never_drop_the_letter(self):
        diary = self.make_diary(("Etappe 30c, 17.7.2021", "30c. Etappe, 17.7.2021", "Stage #30C, 17.7.2021",
                                 "#30c, 17.7.2021", "Etappe 30b, 17.7.2021", "Etappe 30, 16.7.2021"))
        self.assertEqual([m.target for m in match_diary(diary, diary_track_targets(self.tracks))],
                         [("track", 36)] * 4 + [("track", 35), ("track", 34)])
        self.assertTrue(all(not s.automatic for s in diary.sections))

    def test_last_reference_wins_and_only_the_exported_title_loses_the_suffix(self):
        title = "Etappe, Etappe 30c, 17.7.2021 von Chenove nach Nuits St. Georges 29 km"
        diary = self.make_diary((title, "30a. Etappe, 17.7.2021: A walk; Etappe 30b",
                                 "Stage #30a; Stage #30C, 17.7.2021", "30b. Etappe 30c. Etappe"))
        document = Document(diary.path)
        props = document.paragraphs[0]._p.get_or_add_pPr().get_or_add_numPr()
        props.get_or_add_ilvl().val = 0
        props.get_or_add_numId().val = 7
        document.save(diary.path)
        diary = read_diary(diary.path)
        self.assertEqual(diary.sections[0].title, title)
        self.assertFalse(diary.sections[0].automatic)
        self.assertEqual([s.number for s in diary.sections], ["30c", "30b", "30c", "30c"])
        self.assertEqual([s.display_title for s in diary.sections], [
            "Etappe 30, 17.7.2021 von Chenove nach Nuits St. Georges 29 km",
            "17.7.2021: A walk; Etappe 30", "Stage #30, 17.7.2021", "30. Etappe"])
        matches = match_diary(diary, diary_track_targets(self.tracks))
        self.assertEqual([m.target for m in matches], [("track", 36), ("track", 35), ("track", 36), ("track", 36)])

    def test_review_shows_each_track_date_even_for_members_of_one_stage(self):
        diary = self.make_diary(("Etappe 30c, 17.7.2021",))
        targets = diary_track_targets(self.tracks)
        rows = new_report_review(match_diary(diary, targets), targets, self.options, self.order, ()).rows()
        self.assertEqual([r.track_date for r in rows if r.slot[0] == "chapter-head"],
                         ["16.07.2021", "17.07.2021", "17.07.2021"])

    def test_ambiguity_lists_only_date_matches_and_requires_a_choice(self):
        diary = self.make_diary(("30. Etappe, 17.7.2021",))
        targets = diary_track_targets(self.tracks)
        for automatic in (False, True):
            section = replace(diary.sections[0], automatic=automatic)
            matches = match_diary(replace(diary, sections=(section,)), targets)
            self.assertIsNone(matches[0].target)
            self.assertEqual(matches[0].review_reason, "track_ambiguous")
            model = new_report_review(matches, targets, self.options, self.order, ())
            rows = model.rows()
            i = next(i for i, row in enumerate(rows) if row.uid == section.uid)
            row = rows[i]
            self.assertEqual(row.slot, REVIEW)
            self.assertEqual(rows[i-1].title, "Zuordnung prüfen")
            self.assertEqual(rows[i+1].slot, ("chapter-head", ("track-entry", 35)))
            self.assertTrue(row.detail.startswith("30b / 30c:"))
            self.assertIn("30b: Dijon - Chenove", row.detail)
            self.assertIn("30c: Chenove - Nuits-Saint-Georges", row.detail)
            self.assertNotIn("30a", row.detail)
            self.assertFalse(model.export())
            slots = model.candidate_slots(section.uid)
            self.assertEqual([key for _, key in slots], [("track", 35), ("track", 36)])
            self.assertTrue(model.move((section.uid,), slots[1][1]))
            options = replace(self.options, diary_sections=tuple(model.export().items()))
            blocks = report_blocks(SummarySnapshot("Report", (), options.summary), options, (), self.order)
            self.assertEqual([b.track_id for b in blocks if b.kind == "diary"], [36])
            self.assertEqual([b.track_id for b in blocks if b.kind == "track"], [34, 35, 36])

    def test_unavailable_or_conflicting_track_does_not_fall_back_to_visible_sibling(self):
        diary = self.make_diary(("Etappe 30c, 16.7.2021", "Etappe 30c, 17.7.2021", "Etappe 30z, 17.7.2021",
                                 "Etappe 30, 17.7.2021"))
        matches = match_diary(diary, diary_track_targets(self.tracks, {34, 35}))
        self.assertEqual([m.review_reason for m in matches],
                         ["track_date_conflict", "track_outside_export", "track_unknown", "track_ambiguous"])
        self.assertTrue(all(m.target is None and m.excluded for m in matches))
        tracks = (*self.tracks[:2], replace(self.tracks[2], hidden=True))
        self.assertEqual(match_diary(diary, diary_track_targets(tracks))[1].review_reason, "track_hidden")

    def test_word_merge_uses_bookmarks_or_unique_date_and_name_never_old_number(self):
        from cocoa_adventure_export import _read_merge_review

        diary = self.make_diary(("Etappe 30c, 17.7.2021", "Etappe 30b, 17.7.2021", "Etappe 30, 17.7.2021"))
        path = self.root / "old-report.docx"
        doc = Document()
        doc.add_heading("Etappe 30c: A different route (17.07.2021)", 1)
        doc.add_paragraph("Keep this text.")
        doc.add_heading("Etappe 12: Dijon - Chenove (17.07.2021)", 1)
        doc.add_paragraph("Keep this too.")
        doc.save(path)
        read = lambda: _read_merge_review(path, diary.path, self.tracks, None, lambda _: None)
        report, _, matches, targets = read()
        self.assertEqual(matches[0].review_reason, "track_not_in_report")
        self.assertEqual(matches[1].target, report.chapters[1].key)
        model, _ = word_report_review(report, diary, matches, targets, "de")
        self.assertEqual([key for _, key in model.candidate_slots(diary.sections[2].uid)], [report.chapters[1].key])
        chapter = doc.add_heading("Etappe 13: Newly titled route (18.07.2021)", 1)
        mark_chapter(chapter, ("track", 36), 36)
        doc.add_paragraph("Keep the reworded report chapter.")
        doc.save(path)
        report, _, matches, targets = read()
        self.assertEqual(matches[0].target, report.chapters[2].key)
        model, _ = word_report_review(report, diary, matches, targets, "de")
        self.assertEqual([r.track_date for r in model.rows() if r.slot and r.slot[0] == "chapter-head"],
                         ["17.07.2021", "17.07.2021", "18.07.2021"])
        self.assertEqual([key for _, key in model.candidate_slots(diary.sections[2].uid)],
                         [report.chapters[1].key, report.chapters[2].key])
        no_context = _read_merge_review(path, diary.path, (), None, lambda _: None)[2]
        self.assertEqual(no_context[0].review_reason, "track_unknown")

    def test_previously_imported_ambiguous_entry_is_visible_before_first_candidate(self):
        from cocoa_adventure_export import _read_merge_review

        diary = self.make_diary(("30. Etappe, 17.7.2021",))
        source, intermediate = (self.root / f"{name}.docx" for name in ("report", "imported"))
        doc = Document()
        for track in self.tracks:
            heading = doc.add_heading(f"Etappe {track.track_id}: {track.name} ({track.date:%d.%m.%Y})", 1)
            mark_chapter(heading, ("track", track.nr), track.nr)
            doc.add_paragraph(f"Map for {track.track_id}.")
        doc.save(source)
        report = _read_merge_review(source, diary.path, self.tracks, None, lambda _: None)[0]
        merge_existing_report(report, diary, merge_diary_groups(report, {report.chapters[0].key: diary.sections}),
                              intermediate, None, "de", Event(), ReportProgress())
        report, _, matches, targets = _read_merge_review(intermediate, diary.path, self.tracks, None, lambda _: None)
        model, _ = word_report_review(report, diary, matches, targets, "de")
        uid = diary.sections[0].uid
        for replace_imported in (False, True, False):
            model.enable_replacement(replace_imported)
            rows = model.rows()
            matching = [i for i, row in enumerate(rows) if row.title == diary.sections[0].title]
            self.assertEqual(len(matching), 1)
            i = matching[0]
            self.assertEqual(rows[i].slot, REVIEW)
            self.assertEqual(rows[i+1].slot, ("chapter-head", report.chapters[1].key))
            self.assertEqual(bool(model.candidate_slots(uid)), replace_imported)
            self.assertFalse(model.export())

    def test_correcting_an_imported_heading_moves_the_section_without_duplicating_it(self):
        from cocoa_adventure_export import _read_merge_review

        title = "Etappe, 17.7.2021 von Chenove nach Nuits St. Georges 29 km"
        diary = self.make_diary((title,))
        source, intermediate, output = (self.root / f"{name}.docx" for name in ("report", "imported", "fixed"))
        doc = Document()
        for track in self.tracks:
            heading = doc.add_heading(f"Etappe {track.track_id}: {track.name} ({track.date:%d.%m.%Y})", 1)
            mark_chapter(heading, ("track", track.nr), track.nr)
            page = doc.add_paragraph(f"Map for {track.track_id}.")
            mark_insertion(page, ("track", track.nr), track.nr, after=True)
        doc.save(source)
        report = _read_merge_review(source, diary.path, self.tracks, None, lambda _: None)[0]
        groups = merge_diary_groups(report, {report.chapters[0].key: diary.sections})
        merge_existing_report(report, diary, groups, intermediate, None, "de", Event(), ReportProgress())
        corrected = self.make_diary((title.replace("Etappe,", "Etappe, Etappe 30c,"),))
        report, _, matches, targets = _read_merge_review(intermediate, corrected.path, self.tracks, None, lambda _: None)
        model, aliases = word_report_review(report, corrected, matches, targets, "de")
        self.assertEqual(aliases, {corrected.sections[0].uid: diary.sections[0].uid})
        self.assertFalse(model.export())
        model.enable_replacement(True)
        self.assertEqual(tuple(model.export()), (report.chapters[2].key,))
        groups = merge_diary_groups(report, model.export())
        merge_existing_report(report, corrected, groups, output, None, "de", Event(), ReportProgress(),
                              replace_imported=True, aliases=aliases)
        paragraphs = [" ".join(p.text.split()) for p in Document(output).paragraphs]
        self.assertNotIn(title, paragraphs)
        self.assertEqual(paragraphs.count(corrected.sections[0].display_title), 1)
        self.assertGreater(paragraphs.index(corrected.sections[0].display_title), paragraphs.index("Map for 30c."))
