"""Editable table of contents for the diary review, independent of Cocoa."""

# SPDX-License-Identifier: GPL-3.0-or-later

from dataclasses import dataclass, replace

from report_diary import DIARY_PREFACE, DIARY_REVIEW_MESSAGES, date_label, dated_photo_chapter_title, diary_assignments


@dataclass(frozen=True)
class ReviewChapter:
    key: tuple
    title: str
    target: tuple | None
    before: tuple | None = None
    standalone: bool = False
    own_diary: str | None = None
    track_date: str = ""
    photo_day: object = None
    date_title_owner: str | None = None
    managed_date_title: bool = False
    first_diary: str | None = None


@dataclass(frozen=True)
class ReviewRow:
    title: str
    detail: str
    slot: tuple | None
    uid: str | None = None
    heading: bool = False
    track_date: str = ""


FRONT = ("diary-front",)
END = ("diary-end",)
SKIP = ("diary-skip",)
REVIEW = ("diary-review",)


class DiaryReview:
    def __init__(self, chapters, dates, matches, assignments, *, imported=None, language="en"):
        self.chapters = tuple(chapters)
        self.dates = {c.key: c for c in dates}
        self.matches = {m.section.uid: m for m in matches}
        self.imported = imported or {}
        self.language = language
        self.replace_imported = False
        self.date_anchors = {c.key: c.before for c in dates}
        self.slots = {slot: [item.uid for item in sections] for slot, sections in assignments.items()}
        placed = {uid for items in self.slots.values() for uid in items}
        self.slots[SKIP], self.slots[REVIEW] = [], []
        for uid, match in self.matches.items():
            if uid not in placed and uid not in self.imported:
                self.slots[REVIEW if match.review_reason else SKIP].append(uid)

    def text(self, english, german):
        return german if self.language == "de" else english

    def rows(self):
        result = []
        imported_by_chapter = {}
        for uid, (key, position) in self.imported.items():
            if not self.matches[uid].review_reason:
                imported_by_chapter.setdefault(key, []).append((uid, position))
        review_uids = list(self.slots[REVIEW])
        if not self.replace_imported:
            review_uids.extend(uid for uid in self.imported if self.matches[uid].review_reason)
        chapter_order = {key: (i, c.key) for i, c in enumerate(self.chapters)
                         for key in (c.key, c.target) if key is not None}
        review_groups = {}
        for uid in review_uids:
            match = self.matches[uid]
            candidates = [chapter_order[t.key] for t in match.candidates if t.enabled and t.key in chapter_order]
            before = min(candidates)[1] if candidates else None
            review_groups.setdefault(before, []).append(uid)

        def append_reviews(before):
            if not (uids := review_groups.get(before)):
                return
            result.append(ReviewRow(self.text("Review assignments", "Zuordnung prüfen"), "", REVIEW, heading=True))
            for uid in uids:
                match = self.matches[uid]
                detail = self.review_status(match)
                if uid in self.imported and not self.replace_imported:
                    detail = f"{detail} {self.text('Already in report; enable replacement to move it.', 'Bereits im Bericht; zum Verschieben Ersetzen aktivieren.')}"
                result.append(ReviewRow(match.section.display_title, detail, REVIEW, uid))

        def append(slot, *, skip=(), heading_for_first=False):
            for i, uid in enumerate(self.slots.get(slot, ())):
                if uid in skip:
                    continue
                match = self.matches[uid]
                detail = (match.status if slot == SKIP else
                          self.text("Diary chapter", "Tagebuchkapitel") if heading_for_first and i == 0 else
                          self.text("Diary", "Tagebuch"))
                title = match.section.display_title or self.text(
                    "Diary introduction (before contents)", "Tagebuch-Einleitung (vor dem Inhaltsverzeichnis)")
                result.append(ReviewRow(title, detail, slot, uid, match.section.is_preface or heading_for_first and i == 0))

        def chapter_rows(chapter):
            slot = chapter.target
            if chapter.standalone:
                append(slot, heading_for_first=True)
                return
            title, promoted = chapter.title, None
            owner = chapter.date_title_owner
            imported_slots = imported_by_chapter.get(chapter.key, ())
            if chapter.photo_day is not None:
                preferred = owner or chapter.first_diary
                replacement = next(((uid, position) for uid, position in imported_slots
                                    if position[1] == preferred), None)
                replaced = (replacement[0] if self.replace_imported and replacement and
                            next(iter(self.slots.get(replacement[1], ())), None) == replacement[0] else None)
                if replaced is not None:
                    promoted = replaced
                elif not preferred:
                    promoted = next(iter(self.slots.get(slot, ())), None)
                if promoted and (not owner or chapter.managed_date_title):
                    title = dated_photo_chapter_title(chapter.photo_day, self.matches[promoted].section, self.language)
                elif owner and replacement and chapter.managed_date_title and any(
                    replacement[0] in values for key, values in self.slots.items() if key not in {SKIP, REVIEW}):
                    title = date_label(chapter.photo_day, self.language)
            result.append(ReviewRow(title, self.text("Report chapter", "Berichtskapitel"),
                                    ("chapter-head", chapter.key), uid=promoted, heading=True,
                                    track_date=chapter.track_date))
            if slot is None:
                for phase, label in (("start", self.text("After heading", "Nach der Überschrift")),
                                     ("end", self.text("End of chapter", "Kapitelende"))):
                    dest = chapter.key + (phase,)
                    result.append(ReviewRow(label, "", dest))
                    append(dest)
            else:
                append(slot, skip=(chapter.own_diary, promoted))
            for uid, position in imported_slots:
                if self.replace_imported:
                    append(position, skip=(chapter.own_diary, promoted))
                elif uid != chapter.own_diary and self.imported[uid][1][1] != owner:
                    result.append(ReviewRow(self.matches[uid].section.display_title,
                                            self.text("Already in report", "Bereits im Bericht"), None))

        dates = {}
        for key, before in self.date_anchors.items():
            dates.setdefault(before, []).append(self.dates[key])

        def dated(chapter):
            append(("diary-before", chapter.key))
            chapter_rows(chapter)
            append(("diary-after", chapter.key))

        append(DIARY_PREFACE)
        for uid, (key, position) in self.imported.items():
            if key == DIARY_PREFACE:
                if self.replace_imported:
                    append(position)
                else:
                    title = self.matches[uid].section.display_title or self.text("Diary introduction", "Tagebuch-Einleitung")
                    result.append(ReviewRow(title,
                                            self.text("Already in report", "Bereits im Bericht"), None, heading=True))
        append_reviews(None)
        append(FRONT)
        for chapter in self.chapters:
            for date_chapter in dates.get(chapter.key, ()):
                dated(date_chapter)
            append(("diary-before", chapter.key))
            append_reviews(chapter.key)
            chapter_rows(chapter)
            append(("diary-after", chapter.key))
        for chapter in dates.get(None, ()):
            dated(chapter)
        append(END)
        result.append(ReviewRow(self.text("Not included", "Nicht übernommen"), "", SKIP, heading=True))
        append(SKIP)
        return tuple(result)

    def review_status(self, match):
        reason = self.text(*DIARY_REVIEW_MESSAGES[match.review_reason])
        identifiers = [t.aliases[0] for t in match.candidates if t.aliases]
        if identifiers:
            reason = f"{' / '.join(identifiers)}: {reason}"
        candidates = [t.title + (f" ({self.text(*DIARY_REVIEW_MESSAGES[t.unavailable])})" if t.unavailable else "")
                      for t in match.candidates]
        return f"{reason} {'; '.join(candidates)}" if candidates else reason

    def candidate_slots(self, uid):
        """Return usable, named review choices without changing chapter order."""
        if uid not in self.slots[REVIEW]:
            return ()
        match = self.matches[uid]
        chapters = {key: chapter for chapter in self.chapters for key in (chapter.key, chapter.target) if key is not None}
        slots = []
        for candidate in match.candidates:
            chapter = chapters.get(candidate.key)
            if not candidate.enabled or chapter is None:
                continue
            if chapter.target is not None:
                slots.append((candidate.title, chapter.target))
            else:
                slots.extend((f"{candidate.title} ({label})", chapter.key + (phase,)) for label, phase in (
                    (self.text("after heading", "nach der Überschrift"), "start"),
                    (self.text("end of chapter", "Kapitelende"), "end")))
        return tuple(slots)

    def editable(self, uids):
        fixed = {c.own_diary for c in self.chapters if c.own_diary}
        present = {uid for items in self.slots.values() for uid in items}
        return bool(uids) and all(uid in present and uid not in fixed and not self.matches[uid].section.is_preface
                                  for uid in uids)

    def move(self, uids, slot, before=None):
        if slot is None or not self.editable(uids) or before in uids:
            return False
        moving = set(uids)
        for items in self.slots.values():
            items[:] = [uid for uid in items if uid not in moving]
        items = self.slots.setdefault(slot, [])
        index = items.index(before) if before in items else len(items)
        items[index:index] = uids
        return True

    def boundary(self, row, *, on=False):
        rows = self.rows()
        if not 0 <= row < len(rows):
            return SKIP, None
        item = rows[row]
        if item.slot == REVIEW or item.uid and self.matches[item.uid].section.is_preface:
            return None, None
        if item.slot and item.slot[0] == "chapter-head":
            key = item.slot[1]
            if on:
                chapter = next(c for c in (*self.chapters, *self.dates.values()) if c.key == key)
                return chapter.target or key + ("start",), None
            return ("diary-before", key), None
        if on or not item.heading:
            return item.slot, item.uid if not on else None
        if item.slot == SKIP:
            return END, None
        if item.slot and item.slot[0].startswith("diary-"):
            return item.slot, item.uid
        return ("diary-before", item.slot), None

    def drop(self, uids, row, *, on=False):
        slot, before = self.boundary(row, on=on)
        if (slot and (slot == END or slot[0] == "diary-before") and len(uids) == 1 and self.editable(uids)):
            key = next((key for key, chapter in self.dates.items()
                        if chapter.standalone and uids[0] in self.slots.get(key, ())), None)
            if key is not None:
                anchor = slot[1] if slot != END else None
                if anchor == key:
                    return False
                if anchor in self.dates:
                    days = list(self.date_anchors)
                    days.remove(key)
                    days.insert(days.index(anchor), key)
                    self.date_anchors[key] = self.date_anchors[anchor]
                    self.date_anchors = {day: self.date_anchors[day] for day in days}
                else:
                    self.date_anchors[key] = anchor
                return True
        return self.move(uids, slot, before)

    def paste_on(self, uids, row):
        rows = self.rows()
        is_date = any(c.standalone and any(uid in self.slots.get(key, ()) for uid in uids)
                      for key, c in self.dates.items())
        return self.drop(uids, row, on=rows[row].uid is None and not is_date)

    def export(self):
        """Freeze the displayed order and discard skipped rows."""
        slots = dict.fromkeys(row.slot for row in self.rows() if row.slot is not None)
        slots.update(dict.fromkeys(self.slots))
        return {slot: tuple(self.matches[uid].section for uid in self.slots[slot])
                for slot in slots if slot not in {SKIP, REVIEW} and self.slots.get(slot)}

    def export_dates(self):
        return {key[1]: before for key, before in self.date_anchors.items() if self.dates[key].standalone}

    def enable_replacement(self, enabled):
        if not enabled:
            for items in self.slots.values():
                items[:] = [uid for uid in items if uid not in self.imported]
        if enabled and not self.replace_imported:
            fixed = {chapter.own_diary for chapter in self.chapters if chapter.own_diary}
            for uid, (chapter, slot) in self.imported.items():
                if uid in fixed:
                    continue
                match = self.matches[uid]
                if match.section.is_preface:
                    slot = DIARY_PREFACE
                elif match.review_reason:
                    slot = REVIEW
                elif match.target and match.target[0] == "existing" and match.target != chapter:
                    slot = match.target
                self.slots.setdefault(slot, []).append(uid)
            order = {uid: i for i, uid in enumerate(self.matches)}
            self.slots.get(DIARY_PREFACE, []).sort(key=order.__getitem__)
        self.replace_imported = enabled


def new_report_review(matches, targets, options, order, photos):
    from adventure_report import _report_day, report_date_placements
    from gpx_pdf_summary import report_name
    from report_diary import diary_date_anchors
    from report_language import report_text
    from track_types import report_stage_title

    language = options.summary.language
    selected = {t.key: t for t in targets if t.enabled}
    track_keys = {("track", track.nr): ("track-entry", track.nr) for track in order}
    titles = {track.nr: report_stage_title(report_name(track.name, options.summary.name_prefix),
                                         track.report_stage, track.track_id, label=report_text(language, "Stage"))
              for track in order}
    dates = tuple(dict.fromkeys(m.target[1] for m in matches if m.target and m.target[0] == "date"))
    anchors = {day: track_keys[key] for day, key in
               diary_date_anchors(matches, tuple(selected[key] for key in track_keys if key in selected)).items()}
    by_day = report_date_placements(order, photos, dates, anchors)
    existing_dates = report_date_placements(order, photos, (), {})
    assignments = diary_assignments(matches)
    chapters = tuple(ReviewChapter(("track-entry", track.nr), titles[track.nr], ("track", track.nr),
                                   track_date=date_label(_report_day(track.date), language))
                     for track in order)
    chapter_keys = {c.key for c in chapters}

    normalized = {}
    for key, sections in assignments.items():
        if key[0] in {"diary-before", "diary-after"}:
            key = key[0], track_keys.get(key[1], key[1])
        normalized.setdefault(key, []).extend(sections)
    date_chapters = []
    for day, after in by_day.items():
        before = ("track-entry", after)
        if before not in chapter_keys:
            before = None
        key = "date", day
        date_chapters.append(ReviewChapter(key, date_label(day, language), key, before,
                                           standalone=day not in existing_dates,
                                           photo_day=day if day in existing_dates else None))
    return DiaryReview(chapters, date_chapters, matches, normalized, language=language)


def word_report_review(report, diary, matches, targets, language):
    from report_diary import diary_date_anchors
    from report_diary_word import existing_diary_aliases, new_date_destination

    aliases = existing_diary_aliases(report, diary)
    positions = dict(report.import_positions)
    titles = {t.key: t.title for t in targets}
    imported, own = {}, {}
    for match in matches:
        uid = match.section.uid
        original = aliases.get(uid, uid)
        if original in positions:
            position = positions[original]
            if match.section.is_preface:
                imported[uid] = DIARY_PREFACE, ("existing-diary", original)
                continue
            chapter = next((c for c in report.chapters if c.index <= position < c.end), None)
            if chapter is not None:
                imported[uid] = chapter.key, ("existing-diary", original)
                if chapter.date_chapter and position == chapter.index:
                    own[chapter.key] = uid
    chapters = tuple(ReviewChapter(chapter.key, titles.get(chapter.key, chapter.title),
                                   chapter.key if chapter.insertion is not None else None,
                                   own_diary=own.get(chapter.key),
                                   track_date=date_label(chapter.day, language),
                                   photo_day=chapter.day if chapter.photo_date_heading else None,
                                   date_title_owner=chapter.date_title_owner,
                                   managed_date_title=chapter.managed_date_title,
                                   first_diary=chapter.first_diary) for chapter in report.chapters)
    anchors = diary_date_anchors(matches, targets)
    dates = []
    for day in dict.fromkeys(m.target[1] for m in matches if m.target and m.target[0] == "date"):
        destination = new_date_destination(report, day, anchors)
        key = "date", day
        dates.append(ReviewChapter(key, date_label(day, language), key, destination.key if destination else None, True))

    # Already-inserted sections keep their position and still help place their neighbours.
    effective = tuple(replace(match, target=imported[match.section.uid][1])
                      if match.section.uid in imported and not match.section.is_preface else match
                      for match in matches)
    by_position = {position: chapter for chapter, position in imported.values()}
    excluded = {m.section.uid: None for m in matches if aliases.get(m.section.uid, m.section.uid) in report.imported}
    assignments = diary_assignments(effective, excluded,
                                    chapters=lambda key: by_position.get(key, key))
    return DiaryReview(chapters, dates, matches, assignments, imported=imported, language=language), aliases
