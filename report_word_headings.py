"""Editable Word heading typography and measured line breaking."""

# SPDX-License-Identifier: GPL-3.0-or-later

from functools import lru_cache
from pathlib import Path
import re


FONT = "Abadi"
SIZE = 20
LINE = 25
_DATE = r"(?:[0-9]{1,2}\.[0-9]{1,2}\.[0-9]{4}|[0-9]{1,2}/[0-9]{1,2}/[0-9]{4})"
_LENGTH = r"[0-9]+(?:[.,][0-9]+)? km"
_STAGE_DETAILS = re.compile(rf" (\((?:{_DATE}(?:, {_LENGTH})?|{_LENGTH})\))$")


@lru_cache(maxsize=1)
def _office_abadi_descriptors():
    """Word's cloud fonts are not necessarily visible to other macOS apps."""
    import objc
    from Foundation import NSBundle, NSURL

    folder = (Path.home() / "Library/Group Containers/UBF8T346G9.Office/FontCache/4/CloudFonts" / FONT)
    try:
        paths = sorted(folder.glob("*.ttf"))
    except OSError:
        return ()
    if not paths:
        return ()
    bundle = NSBundle.bundleWithPath_("/System/Library/Frameworks/CoreText.framework")
    functions = {}
    objc.loadBundleFunctions(bundle, functions, [("CTFontManagerCreateFontDescriptorsFromURL", b"@@")],
                             skip_undefined=True)
    descriptors = functions.get("CTFontManagerCreateFontDescriptorsFromURL")
    if descriptors is None:
        return ()
    return tuple(descriptor for path in paths
                 for descriptor in descriptors(NSURL.fileURLWithPath_(str(path))) or ())


@lru_cache(maxsize=16)
def word_abadi_font(size, bold=False, italic=False):
    """Use installed or Office-cached Abadi without registering or copying fonts."""
    from AppKit import NSBoldFontMask, NSFont, NSFontManager, NSItalicFontMask

    manager = NSFontManager.sharedFontManager()
    mask = NSBoldFontMask | NSItalicFontMask
    traits = (NSBoldFontMask if bold else 0) | (NSItalicFontMask if italic else 0)
    font = manager.fontWithFamily_traits_weight_size_(FONT, traits, 9 if bold else 5, size)
    if font is not None and str(font.familyName()).casefold() == FONT.casefold():
        return font
    choices = []
    for descriptor in _office_abadi_descriptors():
        candidate = NSFont.fontWithDescriptor_size_(descriptor, size)
        if candidate is not None and str(candidate.familyName()).casefold() == FONT.casefold():
            mismatch = (manager.traitsOfFont_(candidate) & mask) ^ traits
            choices.append((bool(mismatch & NSBoldFontMask), bool(mismatch & NSItalicFontMask), candidate))
    return min(choices, key=lambda item: item[:2])[2] if choices else None


def configure_heading_styles(styles):
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt

    for level, alignment in ((1, WD_ALIGN_PARAGRAPH.LEFT), (2, WD_ALIGN_PARAGRAPH.CENTER)):
        style = styles[f"Heading {level}"]
        style.font.name = FONT
        style.font.size = Pt(SIZE)
        style.font.bold = True
        props = style.element.rPr
        for key in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            props.rFonts.attrib.pop(qn("w:" + key), None)
        for key in ("eastAsia", "cs"):
            props.rFonts.set(qn("w:" + key), FONT)
        complex_size = props.find(qn("w:szCs"))
        if complex_size is None:
            complex_size = OxmlElement("w:szCs")
            props.sz.addnext(complex_size)
        complex_size.set(qn("w:val"), str(SIZE * 2))
        style.paragraph_format.alignment = alignment
        style.paragraph_format.line_spacing = Pt(LINE)
        style.paragraph_format.keep_together = True
        style.paragraph_format.keep_with_next = True


@lru_cache(maxsize=1)
def _heading_font():
    from AppKit import NSFont

    return (word_abadi_font(SIZE, bold=True) or NSFont.fontWithName_size_("Arial-BoldMT", SIZE)
            or NSFont.boldSystemFontOfSize_(SIZE))


def _measure(text):
    import objc
    from AppKit import NSFontAttributeName
    from Foundation import NSAttributedString

    with objc.autorelease_pool():
        return NSAttributedString.alloc().initWithString_attributes_(
            text, {NSFontAttributeName: _heading_font()}).size().width


def fit_heading_with_details(title, details, width, measure):
    """Keep the title intact on one line, moving only its details if needed."""
    inline = " ".join(filter(None, (title, details)))
    if not inline:
        return ()
    if measure(inline) <= width:
        return (inline,)
    if title and details and measure(title) <= width and measure(details) <= width:
        return title, details
    return None


def balanced_heading(text, width, measure=None, *, level=1, trailing_details=""):
    """Keep a level-one title intact before balancing a multi-line heading."""
    title = " ".join(text.split())
    details = " ".join(trailing_details.split())
    if level == 1 and not details and (suffix := _STAGE_DETAILS.search(title)):
        title, details = title[:suffix.start()], suffix[1]
    if measure is None:
        measure = _measure
        width -= 8  # Leave a little room for Word's font substitution and rounding.
    if not title and not details:
        return ()
    text = " ".join(filter(None, (title, details)))
    if (fitted := fit_heading_with_details(title, details, width, measure) if level == 1 else
            fit_heading_with_details(text, "", width, measure)) is not None:
        return fitted
    words = title.split()
    if details:
        words.append(details)
    total_width = measure(text)
    n = len(words)
    choices = []
    for start in range(n):
        lines = []
        for end in range(start + 1, n + 1):
            line = " ".join(words[start:end])
            length = measure(line)
            if length > width and end > start + 1:
                break
            lines.append((end, line, length))
        choices.append(lines)
    fewest = [0] * (n + 1)
    for start in range(n - 1, -1, -1):
        fewest[start] = 1 + min(fewest[end] for end, _, _ in choices[start])

    # Prefer the fewest lines, but allow one more if that is the only way to
    # keep the first line longest without leaving an orphan at the end.
    line_count = fewest[0]
    for count, strict in ((line_count, True), (line_count + 1, True), (line_count, False)):
        target = total_width / count

        @lru_cache(maxsize=None)
        def finish(start, remaining, first, previous):
            if not remaining:
                return (0., ()) if start == n else None
            if fewest[start] > remaining or n - start < remaining:
                return None
            best = None
            for end, line, length in choices[start]:
                longer = max(0., length - first) if start else 0.
                short = max(0., previous / 3 - length) if remaining == 1 else 0.
                if strict and (longer > .01 or short > .01):
                    continue
                tail = finish(end, remaining - 1, first if start else length, length)
                if tail is None:
                    continue
                score = (length - target) ** 2 + 8 * (longer ** 2 + short ** 2) + tail[0]
                if best is None or score < best[0]:
                    best = score, (line,) + tail[1]
            return best

        result = finish(0, count, 0., 0.)
        if result is not None:
            return result[1]
    return (text,)


def add_word_heading(document, layout, text, *, level=1, lines=None, new_page=False, direct=False):
    width = (layout.page_width - layout.left_margin - layout.right_margin) / 12700
    if lines is None:
        lines = balanced_heading(text, width, level=level)
    heading = document.add_heading("\n".join(lines), level=level)
    if new_page:
        heading.paragraph_format.page_break_before = True
    if direct:
        # A merge may target a document with custom heading styles. Format
        # only the imported paragraph, rather than overwriting those styles.
        heading.paragraph_format.alignment = heading.style.paragraph_format.alignment
        heading.paragraph_format.line_spacing = heading.style.paragraph_format.line_spacing
        heading.paragraph_format.keep_together = True
        for run in heading.runs:
            run.font.name = FONT
            run.font.size = heading.style.font.size
            run.bold = True
    return heading
