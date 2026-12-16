"""Read diary content and match it to exported chapters without accessing media metadata."""

# SPDX-License-Identifier: GPL-3.0-or-later

from collections import Counter
from dataclasses import dataclass, replace
from datetime import date
from hashlib import sha256
from pathlib import Path, PurePosixPath
import re
import unicodedata
from zipfile import ZipFile

from lxml import etree as ET

from gpx_pdf_summary import check_cancelled


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
PIC = "http://schemas.openxmlformats.org/drawingml/2006/picture"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"


def tag(ns, name):
    return f"{{{ns}}}{name}"


def w(name):
    return tag(W, name)


def val(node, attr="val"):
    return node.get(w(attr)) if node is not None else None


def xml(data):
    return ET.fromstring(data, parser=ET.XMLParser(resolve_entities=False, no_network=True))


def entry(z, name):
    return xml(z.read(name)) if name in z.NameToInfo else None


def para_text(p):
    return "".join((node.text or "") if node.tag == w("t") else " "
                   for node in p.iter() if node.tag in {w("t"), w("tab"), w("br")}).strip()


def property_on(node):
    return node is not None and val(node) not in {"0", "false", "off"}


def normalized(value):
    value = unicodedata.normalize("NFKD", str(value or "").casefold())
    return " ".join(re.sub(r"[^\w]+", " ", "".join(c for c in value if not unicodedata.combining(c))).split())


def same_route(left, right):
    left, right = normalized(left), normalized(right)
    if not left or not right:
        return False
    small, large = sorted((left, right), key=len)
    return small == large or (len(small.split()) >= 2 and large.endswith(" " + small))


_NUMBER = r"[1-9]\d{0,7}[a-z]*"
_STAGE = r"(?:Stage|Etappe)"
_STAGE_REFERENCE = re.compile(
    rf"(?<![\w./-])(?:(?P<leading>{_NUMBER})\s*\.\s*{_STAGE}\b"
    rf"|{_STAGE}\b(?:\s*#?\s*(?P<trailing>{_NUMBER})\b(?![./-]\s*\d))?"
    rf"|#\s*(?P<hash>{_NUMBER})\b(?![./-]\s*\d))", re.I,
)
_DATE_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_DATE_NUM = re.compile(r"(?<![\d.-])(\d{1,2})([./-])\s*(\d{1,2})(?:\s*\2\s*(\d{4}|\d{2})(?!\d)|(\.)?(?!\s*\2\s*\d))(?![\d-])")
_MONTHS = {normalized(word): i + 1 for i, words in enumerate((
    "January Januar Jan", "February Februar Feb", "March Maerz Marz Mar Mrz", "April Apr",
    "May Mai", "June Juni Jun", "July Juli Jul", "August Aug", "September Sept Sep",
    "October Oktober Oct Okt", "November Nov", "December Dezember Dec Dez",
)) for word in words.split()}
_MONTH = "|".join(sorted((*_MONTHS, "März"), key=len, reverse=True))
_DATE_TEXT = re.compile(
    rf"\b(?:(\d{{1,2}})(?:st|nd|rd|th)?\.?\s+({_MONTH})\.?|({_MONTH})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?)(?:,?\s+(\d{{4}}))?\b",
    re.I,
)


def stage_heading_number(title):
    last = None
    for last in _STAGE_REFERENCE.finditer(title):
        pass
    return last[last.lastgroup].casefold() if last and last.lastgroup else ""


def clean_stage_heading(title, *, remove_all=False):
    """Keep the last reference in place, but omit its member suffix from the printed title."""
    references = tuple(_STAGE_REFERENCE.finditer(title))
    if not references:
        return title
    last = references[-1]
    ranges = []
    for reference in references if remove_all else references[:-1]:
        start, end = reference.span()
        # Consume the punctuation separating a removed reference from the rest.
        end += re.match(r"\s*[,;:]?\s*", title[end:]).end()
        if end == len(title):
            start -= len(re.match(r"\s*[,;:]?\s*", title[:start][::-1])[0])
        ranges.append((start, end))
    if not remove_all and last.lastgroup:
        number = last[last.lastgroup]
        first_letter = re.match(r"\d+", number).end()
        ranges.append((last.start(last.lastgroup) + first_letter, last.end(last.lastgroup)))
    if not ranges:
        return title
    parts, cursor = [], 0
    for start, end in ranges:
        if start > cursor:
            parts.append(title[cursor:start])
        cursor = max(cursor, end)
    parts.append(title[cursor:])
    return "".join(parts).strip(" ,;:")


@dataclass(frozen=True)
class DiaryDate:
    year: int | None
    month: int
    day: int

    def matches(self, other):
        return (other is not None and (self.month, self.day) == (other.month, other.day)
                and (self.year is None or self.year == other.year))

    @property
    def full(self):
        return date(self.year, self.month, self.day) if self.year is not None else None


def _date_hints(text):
    """Yield interpretations for each date, in the existing matching priority."""
    def hints(year, pairs):
        year = int(year) if year else None
        if year is not None and year < 100:
            year += 2000 if year < 70 else 1900
        for month, day in pairs:
            try:
                date(year if year is not None else 2000, int(month), int(day))
            except ValueError:
                continue
            yield DiaryDate(year, int(month), int(day))

    spans = []
    for match in _DATE_ISO.finditer(text):
        results = tuple(hints(match[1], ((match[2], match[3]),)))
        if results:
            spans.append(match.span())
            yield results
    for match in _DATE_TEXT.finditer(text):
        results = tuple(hints(match[5], ((_MONTHS[normalized(match[2] or match[3])], match[1] or match[4]),)))
        if results:
            spans.append(match.span())
            yield results
    for match in _DATE_NUM.finditer(text):
        # A bare decimal (e.g. "20.4 km") is not a date.
        if (not (match[4] or match[5] or match[2] == "/")
                or any(start < match.end() and match.start() < end for start, end in spans)):
            continue
        pairs = ((match[3], match[1]),) if match[2] != "/" else ((match[3], match[1]), (match[1], match[3]))
        results = tuple(dict.fromkeys(hints(match[4], pairs)))
        if results:
            yield results


def date_hint(text):
    """Return possible interpretations of the preferred date in a heading."""
    return next(_date_hints(text), ())


def full_date(value):
    if isinstance(value, date):
        return value.date() if hasattr(value, "date") else value
    days = date_hint(str(value or ""))
    return days[0].full if len(days) == 1 else None


DIARY_TEXT_STYLE = "Tagebuch Text"
DIARY_TEXT_FONT = "Abadi"
DIARY_TEXT_SIZE = 11
DIARY_IMAGE_TEXT_GAP = 6
DIARY_PREFACE_ID = "mycamino_preface"
DIARY_PREFACE_BOOKMARK = "MCDiaryPreface_"


def date_label(day, language):
    return (day.strftime("%d.%m.%Y") if language == "de" else day.isoformat()) if day else ""


def dated_photo_chapter_title(day, section, language):
    """Keep the original display title if it already names the chapter day."""
    title = section.display_title.strip()
    if any(hint.matches(day) for hints in _date_hints(title) for hint in hints):
        return title
    label = date_label(day, language)
    return f"{label} \u2013 {title}" if title else label


@dataclass(frozen=True)
class DiaryRun:
    text: str = ""
    bold: bool = False
    italic: bool = False
    underline: bool = False
    image: str = ""
    size: tuple[int, int] = (0, 0)
    alt: str = ""
    rotation: int = 0
    flip_h: bool = False
    flip_v: bool = False


@dataclass(frozen=True)
class DiaryParagraph:
    runs: tuple[DiaryRun, ...]
    bullet: str = ""


@dataclass(frozen=True)
class DiaryTable:
    rows: tuple


@dataclass(frozen=True)
class DiarySection:
    uid: str
    title: str
    number: str
    automatic: bool
    dates: tuple[DiaryDate, ...]
    blocks: tuple
    list_label: str = ""
    is_preface: bool = False
    source_range: tuple[int, int] | None = None

    @property
    def display_title(self):
        title = clean_stage_heading(self.title)
        return f"{self.list_label} {title}" if self.list_label else title


@dataclass(frozen=True)
class Diary:
    path: Path
    signature: tuple
    sections: tuple[DiarySection, ...]
    warnings: tuple[str, ...]
    preface: DiarySection | None = None


def source_signature(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def style_map(z):
    styles = entry(z, "word/styles.xml")
    return {val(node, "styleId"): node for node in styles.findall(w("style"))} if styles is not None else {}


def style_chain(paragraph, styles):
    name = val(paragraph.find(f"{w('pPr')}/{w('pStyle')}"))
    seen = set()
    while name and name not in seen and name in styles:
        seen.add(name)
        node = styles[name]
        yield node
        name = val(node.find(w("basedOn")))


def is_heading(paragraph, styles, level=1):
    name = val(paragraph.find(f"{w('pPr')}/{w('pStyle')}"))
    def named(value):
        return normalized(value).replace(" ", "") in {f"heading{level}", f"uberschrift{level}"}
    if named(name) or val(paragraph.find(f"{w('pPr')}/{w('outlineLvl')}")) == str(level - 1):
        return True
    return any(named(val(s.find(w("name")))) or val(s.find(f"{w('pPr')}/{w('outlineLvl')}")) == str(level - 1)
               for s in style_chain(paragraph, styles))


class _Numbering:
    def __init__(self, tree, styles):
        self.styles, self.counters = styles, {}
        self.numbers = {val(n, "numId"): n for n in tree.findall(w("num"))} if tree is not None else {}
        self.abstract = {val(n, "abstractNumId"): n for n in tree.findall(w("abstractNum"))} if tree is not None else {}

    def label(self, p):
        props = p.find(f"{w('pPr')}/{w('numPr')}")
        if props is None:
            props = next((node for style in style_chain(p, self.styles)
                          if (node := style.find(f"{w('pPr')}/{w('numPr')}")) is not None), None)
        if props is None:
            return "", ""
        key, depth = val(props.find(w("numId"))), val(props.find(w("ilvl"))) or "0"
        num = self.numbers.get(key)
        if num is None:
            return "", ""
        definition = self.abstract.get(val(num.find(w("abstractNumId"))))
        if definition is None:
            return "", ""
        override = next((n for n in num.findall(w("lvlOverride")) if val(n, "ilvl") == depth), None)
        level = override.find(w("lvl")) if override is not None else None
        if level is None:
            level = next((n for n in definition.findall(w("lvl")) if val(n, "ilvl") == depth), None)
        if level is None:
            return "", ""
        kind = val(level.find(w("numFmt")))
        if kind == "bullet":
            return "\u2022", ""
        if kind != "decimal":
            return "", ""
        start = val(override.find(w("startOverride"))) if override is not None else None
        start = int(start or val(level.find(w("start"))) or 1)
        number = self.counters.get((key, depth), start - 1) + 1
        for k in tuple(self.counters):
            if k[0] == key and int(k[1]) > int(depth):
                del self.counters[k]
        self.counters[key, depth] = number
        pattern = val(level.find(w("lvlText"))) or f"%{int(depth) + 1}."
        label = re.sub(r"%([1-9])", lambda m: str(self.counters.get((key, str(int(m[1]) - 1)), 1)), pattern)
        return label, str(number) if depth == "0" else ""


def _bold_run(run, p, styles):
    direct = run.find(f"{w('rPr')}/{w('b')}")
    if direct is not None:
        return property_on(direct)
    char_style = styles.get(val(run.find(f"{w('rPr')}/{w('rStyle')}")))
    for style in ([char_style] if char_style is not None else []) + list(style_chain(p, styles)):
        flag = style.find(f"{w('rPr')}/{w('b')}")
        if flag is not None:
            return property_on(flag)
    return False


def _media_targets(z):
    rels = entry(z, "word/_rels/document.xml.rels")
    result = {}
    if rels is not None:
        for rel in rels:
            if rel.get("Type", "").endswith("/image") and rel.get("TargetMode") != "External":
                target = PurePosixPath(rel.get("Target", ""))
                part = str(target).lstrip("/") if target.is_absolute() else str(PurePosixPath("word") / target)
                if part in z.NameToInfo:
                    result[rel.get("Id")] = part
    return result


def _paragraph(p, bullet, styles, targets, warnings):
    runs = []
    for run in p.iter(w("r")):
        bold = _bold_run(run, p, styles)
        italic = property_on(run.find(f"{w('rPr')}/{w('i')}"))
        underline = val(run.find(f"{w('rPr')}/{w('u')}")) not in (None, "none")
        for node in run:
            if node.tag == w("t") and node.text:
                runs.append(DiaryRun(node.text, bold, italic, underline))
            elif node.tag == w("tab"):
                runs.append(DiaryRun("\t", bold, italic, underline))
            elif node.tag == w("br") and node.get(w("type"), "textWrapping") == "textWrapping":
                runs.append(DiaryRun("\n", bold, italic, underline))
            elif node.tag == w("drawing"):
                extent = next(node.iter(tag(WP, "extent")), None)
                props = next(node.iter(tag(WP, "docPr")), None)
                size = tuple(int(extent.get(dim, 0)) for dim in ("cx", "cy")) if extent is not None else (0, 0)
                alt = props.get("descr", "") if props is not None else ""
                blips = list(node.iter(tag(A, "blip")))
                for blip in blips:
                    image = targets.get(blip.get(tag(R, "embed")))
                    if image:
                        picture = next((p for p in blip.iterancestors() if p.tag == tag(PIC, "pic")), None)
                        transform = picture.find(f"{tag(PIC, 'spPr')}/{tag(A, 'xfrm')}") if picture is not None else None
                        rotation = transform.get("rot", "0") if transform is not None else "0"
                        rotation = int(rotation) if re.fullmatch(r"-?\d{1,10}", rotation) else 0
                        runs.append(DiaryRun(image=image, size=size, alt=alt, rotation=rotation,
                                             flip_h=transform is not None and transform.get("flipH") in {"1", "true"},
                                             flip_v=transform is not None and transform.get("flipV") in {"1", "true"}))
                    else:
                        warnings.add("A linked or missing diary image was omitted.")
                if not blips:
                    warnings.add("A diary drawing without an embedded image was omitted.")
            elif node.tag in {w("pict"), w("object"), w("footnoteReference"), w("endnoteReference")}:
                warnings.add("A legacy drawing, embedded object or note reference was omitted.")
    return DiaryParagraph(tuple(runs), bullet)


def read_diary(path, cancel=None):
    path = Path(path)
    signature = source_signature(path)
    sections, body, counts, warnings = [], [], Counter(), set()
    header = None
    start = 0
    preface = None

    def finish(end):
        nonlocal preface
        if header is not None:
            title, number, automatic, dates, label = header
            key = normalized(title)
            counts[key] += 1
            uid = sha256(f"{key}\n{counts[key]}".encode()).hexdigest()[:24]
            sections.append(DiarySection(uid, title, number, automatic, dates, tuple(body), label,
                                         source_range=(start, end)))
        elif end > start and (end < len(container) - int(container[-1].tag == w("sectPr"))
                              or any(not isinstance(p, DiaryParagraph) or p.runs for p in body)
                              or any(child.tag in {w("sdt"), w("drawing"), w("pict"), w("object")}
                                     for node in container[start:end] for child in node.iter())):
            preface = DiarySection(DIARY_PREFACE_ID, "", "", False, (), tuple(body), is_preface=True,
                                   source_range=(start, end))
        body.clear()

    with ZipFile(path) as z:
        root = entry(z, "word/document.xml")
        styles, targets = style_map(z), _media_targets(z)
        numbering = _Numbering(entry(z, "word/numbering.xml"), styles)
        container = root.find(w("body")) if root is not None else None
        if container is None:
            raise ValueError("The diary is not a Word document with a readable body.")
        at_page_start = True
        for index, node in enumerate(container):
            check_cancelled(cancel)
            if node.tag == w("tbl"):
                body.append(DiaryTable(tuple(tuple(tuple(_paragraph(p, numbering.label(p)[0], styles, targets, warnings)
                                                        for p in cell.findall(w("p")))
                                                  for cell in row.findall(w("tc"))) for row in node.findall(w("tr")))))
                at_page_start = False
            elif node.tag == w("p"):
                title = para_text(node)
                label, auto = numbering.label(node)
                explicit = stage_heading_number(title)
                dates = date_hint(title)
                text_runs = [run for run in node.iter(w("r")) if para_text(run)]
                bold = bool(text_runs) and all(_bold_run(run, node, styles) for run in text_runs)
                at_start = at_page_start or property_on(node.find(f"{w('pPr')}/{w('pageBreakBefore')}"))
                has_break = False
                saw_content = False
                for child in node.iter():
                    if child.tag == w("lastRenderedPageBreak") or child.tag == w("br") and child.get(w("type")) == "page":
                        has_break = True
                        at_start |= not saw_content
                    elif (child.tag == w("t") and (child.text or "").strip()) or child.tag == w("drawing"):
                        saw_content = True
                has_break |= node.find(f"{w('pPr')}/{w('sectPr')}") is not None
                short = len(title) <= 165 and len(title.split()) <= 24
                if title and (is_heading(node, styles) or (bold and short and (
                        explicit or dates or (auto and re.match(rf"^{_STAGE}\b", title, re.I))
                        or at_start and len(normalized(title)) > 2))):
                    finish(index)
                    start = index
                    typed = explicit or re.match(r"^\s*\d+[.)]\s+(?!\d)", title)
                    header = title, explicit or auto, bool(auto and not explicit), dates, (
                        label.strip() if auto and not typed else "")
                    figures = tuple(run for run in _paragraph(node, "", styles, targets, warnings).runs if run.image)
                    if figures:
                        body.append(DiaryParagraph(figures))
                else:
                    paragraph = _paragraph(node, label, styles, targets, warnings)
                    if paragraph.runs or title or not has_break:
                        body.append(paragraph)
                if saw_content or has_break:
                    at_page_start = has_break and not saw_content
            elif node.tag != w("sectPr"):
                if header is not None:
                    warnings.add("An unsupported diary block was omitted.")
        finish(len(container) - int(len(container) > 0 and container[-1].tag == w("sectPr")))
    if source_signature(path) != signature:
        raise ValueError("The diary changed while it was being read. Open it again.")
    if not sections and preface is None:
        raise ValueError("No diary headings could be identified.")
    boundary = next((i for i, section in enumerate(sections) if section.number or section.dates), None)
    if boundary:
        sections[:boundary] = [replace(section, is_preface=True) for section in sections[:boundary]]
    return Diary(path, signature, tuple(sections), tuple(sorted(warnings)), preface)


@dataclass(frozen=True)
class DiaryTarget:
    key: tuple
    title: str
    number: str = ""
    dates: tuple[date, ...] = ()
    route: str = ""
    enabled: bool = True
    aliases: tuple[str, ...] = ()
    unavailable: str = ""


@dataclass(frozen=True)
class DiaryReportTrack:
    nr: int
    report_stage: int | None
    track_id: str
    name: str
    date: object
    hidden: bool


@dataclass(frozen=True)
class DiaryMatch:
    section: DiarySection
    target: tuple | None
    status: str
    excluded: bool = False
    review_reason: str = ""
    candidates: tuple[DiaryTarget, ...] = ()


def match_diary(diary, tracks, dates=(), *, allow_new_dates=True):
    """Resolve against the complete Adventure, preferring real date chapters to hidden tracks."""
    tracks = tuple(tracks)
    days = set(dates)
    results = []

    def requires_review(section, reason, candidates=()):
        return DiaryMatch(section, None, DIARY_REVIEW_MESSAGES[reason][0], True, reason, tuple(candidates))

    for section in diary.sections:
        if section.is_preface:
            results.append(DiaryMatch(section, DIARY_PREFACE, "Matched"))
            continue
        number = section.number.casefold()
        timed = tuple(item for item in tracks if any(hint.matches(day) for hint in section.dates for day in item.dates))
        timed_keys = {item.key for item in timed}
        numbered = tuple(item for item in tracks if number and (item.number == number or number in item.aliases))
        typed_member = not section.automatic and bool(re.fullmatch(r"\d+[a-z]+", number))
        matches = tuple(item for item in numbered if item.key in timed_keys)
        chosen = None
        status = "Choose a chapter or skip this section."
        if typed_member:
            if not numbered:
                results.append(requires_review(section, "track_unknown"))
                continue
            if section.dates and not matches and any(item.dates for item in numbered):
                results.append(requires_review(section, "track_date_conflict", numbered))
                continue
            matches = matches or numbered
        elif not matches and (not number or section.automatic) and timed:
            matches = timed
        elif not matches and numbered and (not section.dates or not any(item.dates for item in numbered)):
            matches = numbered
        elif not matches and number and section.dates and not section.automatic and numbered:
            results.append(requires_review(section, "stage_date_conflict", numbered))
            continue
        elif not matches and not timed and section.dates and (not number or section.automatic):
            possible = {day for day in days if any(h.matches(day) for h in section.dates)}
            if len(possible) != 1 and not possible and allow_new_dates:
                possible = {h.full for h in section.dates if h.full is not None}
            if len(possible) == 1:
                chosen = ("date", next(iter(possible)))
        if matches and not typed_member and all(item.unavailable == "track_hidden" for item in matches):
            possible = {day for day in days if any(h.matches(day) for h in section.dates)}
            if len(possible) == 1:
                results.append(DiaryMatch(section, ("date", next(iter(possible))), "Matched"))
                continue
        if len(matches) > 1:
            results.append(requires_review(section, "track_ambiguous", matches))
            continue
        if matches:
            item = matches[0]
            if not item.enabled:
                results.append(requires_review(section, item.unavailable or "track_outside_export", matches))
                continue
            chosen = item.key
        results.append(DiaryMatch(section, chosen, "Matched" if chosen is not None else status))
    if diary.preface is not None:
        results.insert(0, DiaryMatch(diary.preface, DIARY_PREFACE, "Matched"))
    return tuple(results)


def diary_track_targets(tracks, selected=None):
    """Keep the identity, date and availability of every individual track."""
    targets = []
    for track in tracks:
        value = getattr(track, "date", None)
        day = full_date(value.astimezone() if hasattr(value, "astimezone") else value)
        identifier = str(getattr(track, "track_id", "") or "").casefold()
        unavailable = ("track_hidden" if track.hidden else "track_outside_export"
                       if selected is not None and track.nr not in selected else "")
        title = f"{identifier}: {track.name}" if identifier else track.name
        targets.append(DiaryTarget(("track", track.nr), title, str(track.report_stage or ""), (day,) if day else (),
                                   track.name, not unavailable, (identifier,) if identifier else (), unavailable))
    return tuple(targets)


DIARY_REVIEW_MESSAGES = {
    "track_ambiguous": ("Several tracks match. Choose a destination.", "Mehrere Tracks passen. Bitte ein Ziel wählen."),
    "track_date_conflict": ("The typed Track ID and date conflict.", "Die eingetippte Track-ID und das Datum widersprechen sich."),
    "stage_date_conflict": ("The typed stage number and date conflict.", "Die eingetippte Etappennummer und das Datum widersprechen sich."),
    "track_unknown": ("The typed Track ID was not found.", "Die eingetippte Track-ID wurde nicht gefunden."),
    "track_hidden": ("The matching track is hidden.", "Der passende Track ist ausgeblendet."),
    "track_outside_export": ("The matching track is not selected for export.", "Der passende Track ist nicht für den Export ausgewählt."),
    "track_not_in_report": ("The matching track is not in this report.", "Der passende Track fehlt in diesem Bericht."),
    "insertion_unclear": ("Choose where to insert in this chapter.", "Bitte die Einfügestelle im Kapitel wählen."),
}


DIARY_ORDER = ("diary-order",)
DIARY_FRONT = ("diary-front",)
DIARY_PREFACE = ("diary-preface",)


def diary_date_anchors(matches, targets):
    """Use enclosing diary stages when they also enclose the date in report order."""
    order = {item.key: (i, item.dates) for i, item in enumerate(targets) if item.dates and item.enabled}
    following = []
    next_key = None
    for match in reversed(matches):
        following.append(next_key)
        if match.target in order:
            next_key = match.target
    anchors = {}
    previous = None
    for match, after in zip(matches, reversed(following)):
        key = match.target
        if key in order:
            previous = key
        elif key and key[0] == "date" and previous and after:
            left, start = order[previous]
            right, end = order[after]
            if left < right and max(start) < key[1] < min(end):
                anchors.setdefault(key[1], after)
    return anchors


def date_destination_label(day, language, *, before=None, existing=False):
    label = "Existing date chapter" if existing else "New date chapter"
    if language == "de":
        label = "Vorhandenes Datumskapitel" if existing else "Neues Datumskapitel"
        where = f", vor {before}" if before else ", nach den Etappen"
    else:
        where = f", before {before}" if before else ", after the stages"
    return f"{label}: {date_label(day, language)}{where}"


def reviewed_diary_dates(choices, anchors):
    """Keep a standalone chapter even when its preferred following stage is changed."""
    explicit = {}
    result = {}
    for uid, key in choices.items():
        if key and key[0] == "date-before":
            _, day, before = key
            if explicit.setdefault(day, before) != before:
                raise ValueError("Choose one position for all diary sections on the same date.")
            key = ("date", day)
        result[uid] = key
    return result, {**anchors, **explicit}


def diary_assignments(matches, choices=None, *, chapters=None):
    """Anchor diary-only runs against neighbouring sections, not report sort order."""
    chapters = chapters or (lambda key: key)
    grouped = {}
    choices = choices or {}
    rows = tuple((match, choices.get(match.section.uid, match.target if match.target is not None
                                    or match.excluded else DIARY_ORDER)) for match in matches)
    following = [None] * len(rows)
    next_key = None
    for i in range(len(rows) - 1, -1, -1):
        match, target = rows[i]
        following[i] = next_key
        anchor = target if target is not None else match.target if (
            match.target and match.target[0] == "existing-diary" and not match.excluded) else None
        if anchor and anchor not in {DIARY_ORDER, DIARY_PREFACE}:
            next_key = anchor
    previous = None
    for (match, target), after in zip(rows, following):
        if target == DIARY_ORDER:
            if previous and after and chapters(previous) == chapters(after):
                key = after
            elif after:
                key = ("diary-before", after)
            elif previous:
                key = ("diary-after", previous)
            else:
                key = DIARY_FRONT
        else:
            key = target
            if anchor := target or (match.target if match.target and match.target[0] == "existing-diary"
                                   and not match.excluded else None):
                if anchor not in {DIARY_ORDER, DIARY_PREFACE}:
                    previous = anchor
        if key is not None:
            grouped.setdefault(key, []).append(match.section)
    return {key: tuple(value) for key, value in grouped.items()}
