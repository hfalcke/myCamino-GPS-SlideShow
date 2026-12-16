"""Transfer the original Word front matter without reflowing it as diary text."""

# SPDX-License-Identifier: GPL-3.0-or-later

from copy import deepcopy
from pathlib import Path, PurePosixPath
import posixpath
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree

from gpx_pdf_summary import check_cancelled
from report_diary import A, CT, PKG, R, WP, DIARY_PREFACE_BOOKMARK, entry, tag, val, w


_MAIN = "word/document.xml"
_STYLES = "word/styles.xml"
_NUMBERING = "word/numbering.xml"
_SETTINGS = "word/settings.xml"
_TYPES = "[Content_Types].xml"
_RELS = "word/_rels/document.xml.rels"
_STYLE_REFS = {w(key) for key in ("pStyle", "rStyle", "tblStyle", "basedOn", "next", "link",
                                  "styleLink", "numStyleLink")}


def _paras(node):
    return node.find(w("pPr"))


def _trim_transition(nodes):
    """The report section replaces a final manual page break, not interior ones."""
    for node in reversed(nodes):
        if node.tag != w("p") or _section(node) is not None:
            break
        tail = tuple(node.iter(w("br"), w("t"), w("drawing"), w("pict"), w("object")))
        if tail:
            last = tail[-1]
            if last.tag == w("br") and val(last, "type") == "page":
                last.getparent().remove(last)
            break


def _section(node):
    return node if node.tag == w("sectPr") else node.find(f"{w('pPr')}/{w('sectPr')}")


def _source_nodes(body, sections):
    nodes = tuple(body)
    if not sections or any(not s.is_preface or not s.source_range for s in sections):
        raise ValueError("The original diary front matter could not be located.")
    ranges = tuple(section.source_range for section in sections)
    if any(not 0 <= start < end <= len(nodes) for start, end in ranges):
        raise ValueError("The diary front matter changed after review.")
    return nodes, ranges


def _start_properties(p):
    props = _paras(p)
    if props is None:
        props = etree.Element(w("pPr"))
        p.insert(0, props)
    return props


def _close_section(node, properties):
    paragraph = node
    if node.tag != w("p") or _section(node) is not None:
        paragraph = etree.Element(w("p"))
        node.addnext(paragraph)
        etree.SubElement(_start_properties(paragraph), w("spacing"),
                         {w("before"): "0", w("after"): "0", w("line"): "20", w("lineRule"): "exact"})
    _start_properties(paragraph).append(properties)
    return paragraph


def _mark(node, name, ident, *, first):
    p = node if node.tag == w("p") else next(node.iter(w("p")), None)
    if p is None:
        p = etree.Element(w("p"))
        (node.addprevious if first else node.addnext)(p)
    start = etree.Element(w("bookmarkStart"), {w("name"): name, w("id"): str(ident)})
    end = etree.Element(w("bookmarkEnd"), {w("id"): str(ident)})
    index = int(first and _paras(p) is not None) if first else len(p)
    p.insert(index, start)
    p.insert(index + 1, end)


def _serialize(node):
    return etree.tostring(node, encoding="UTF-8", xml_declaration=True, standalone=True)


def _rel_path(part):
    path = PurePosixPath(part)
    return str(path.parent / "_rels" / (path.name + ".rels"))


def _target(part, target):
    return posixpath.normpath(target.lstrip("/") if target.startswith("/") else
                             posixpath.join(posixpath.dirname(part), target))


class _Dependencies:
    def __init__(self, source, rels, types, names):
        self.source, self.rels, self.types = source, rels, types
        self.names = set(names)
        self.extra, self.changed, self.parts = {}, {}, {}
        self.main_ids = {rel.get("Id"): rel for rel in entry(source, _RELS)}
        self.used_ids = {rel.get("Id") for rel in rels}
        self.id_map, self.blank = {}, {}
        ct = entry(source, _TYPES)
        self.overrides = {n.get("PartName", "").lstrip("/"): n.get("ContentType") for n in ct
                          if n.tag == tag(CT, "Override")}
        self.defaults = {n.get("Extension", "").casefold(): n.get("ContentType") for n in ct
                         if n.tag == tag(CT, "Default")}

    def _content_type(self, source, destination):
        value = self.overrides.get(source) or self.defaults.get(PurePosixPath(source).suffix[1:].casefold())
        if value:
            etree.SubElement(self.types, tag(CT, "Override"), PartName="/" + destination, ContentType=value)

    def part(self, path):
        if path not in self.source.NameToInfo:
            raise ValueError("A part of the original diary front matter is missing.")
        if path in self.parts:
            return self.parts[path]
        prefix = "word/mycamino-preface/"
        name = f"{prefix}{len(self.parts) + 1}-{PurePosixPath(path).name}"
        while name in self.names:
            name = prefix + "_" + name.removeprefix(prefix)
        self.parts[path] = name
        self.names.add(name)
        self.extra[name] = path
        self._content_type(path, name)
        if (rels := entry(self.source, _rel_path(path))) is not None:
            for rel in rels:
                if rel.get("TargetMode") != "External":
                    dest = self.part(_target(path, rel.get("Target", "")))
                    rel.set("Target", posixpath.relpath(dest, posixpath.dirname(name)))
            self.changed[_rel_path(name)] = rels
        return name

    def add_relationship(self, kind, target, external=False):
        i = len(self.used_ids)
        while (identity := f"rIdMCPreface{i}") in self.used_ids:
            i += 1
        self.used_ids.add(identity)
        rel = etree.SubElement(self.rels, tag(PKG, "Relationship"), Id=identity, Type=kind, Target=target)
        if external:
            rel.set("TargetMode", "External")
        return identity

    def remap(self, root):
        for node in root.iter():
            for attr, old in tuple(node.attrib.items()):
                if not attr.startswith("{" + R + "}") or old not in self.main_ids:
                    continue
                if old not in self.id_map:
                    rel = self.main_ids[old]
                    target = rel.get("Target", "")
                    external = rel.get("TargetMode") == "External"
                    if not external:
                        target = posixpath.relpath(self.part(_target(_MAIN, target)), "word")
                    self.id_map[old] = self.add_relationship(rel.get("Type"), target, external)
                node.set(attr, self.id_map[old])

    def isolate_headers(self, properties, *, inherited=None):
        # A section with no explicit header/footer inherits the one before it.
        # The imported and generated documents must not inherit from each other.
        inherited = {} if inherited is None else inherited
        present = {(node.tag, val(node, "type")): node.get(tag(R, "id")) for node in properties
                   if node.tag in {w("headerReference"), w("footerReference")}}
        for family in ("header", "footer"):
            reference = w(family + "Reference")
            for role in ("default", "even", "first"):
                key = reference, role
                if key in present:
                    inherited[key] = present[key]
                    continue
                if key not in inherited:
                    if family not in self.blank:
                        prefix = "word/mycamino-preface/"
                        name = f"{prefix}blank-{family}.xml"
                        while name in self.names:
                            name = prefix + "_" + name.removeprefix(prefix)
                        root = etree.Element(w("hdr" if family == "header" else "ftr"))
                        etree.SubElement(root, w("p"))
                        self.changed[name] = root
                        etree.SubElement(self.types, tag(CT, "Override"), PartName="/" + name,
                                         ContentType=f"application/vnd.openxmlformats-officedocument.wordprocessingml.{family}+xml")
                        self.blank[family] = self.add_relationship(R + "/" + family, name.removeprefix("word/"))
                    inherited[key] = self.blank[family]
                properties.insert(0 if family == "header" else sum(n.tag == w("headerReference") for n in properties),
                                  etree.Element(reference, {w("type"): role, tag(R, "id"): inherited[key]}))


def _style_number_maps(source, styles, numbering, roots):
    src = entry(source, _STYLES)
    if src is None:
        return
    default = next((val(node, "styleId") for node in src.findall(w("style"))
                    if val(node, "type") == "paragraph" and val(node, "default") == "1"), None)
    copies = {val(node, "styleId"): deepcopy(node) for node in src.findall(w("style"))}
    defined = {val(node, "styleId") for node in styles.findall(w("style"))}
    namespace = "MCPreface"
    while any(key and key.startswith(namespace) for key in defined):
        namespace += "X"
    style_ids = {key: f"{namespace}{i}" for i, key in enumerate(copies)}
    for key, node in copies.items():
        node.set(w("styleId"), style_ids[key])
        node.attrib.pop(w("default"), None)
        name = node.find(w("name"))
        if name is not None:
            name.set(w("val"), f"{namespace} {val(name)}")
        styles.append(node)
    imported_numbers = []
    number_ids = {}
    source_numbering = entry(source, _NUMBERING)
    if source_numbering is not None and numbering is not None:
        maps = {}
        for child_type, key in (("numPicBullet", "numPicBulletId"), ("abstractNum", "abstractNumId"), ("num", "numId")):
            items = source_numbering.findall(w(child_type))
            maximum = max((int(val(n, key)) for n in numbering.findall(w(child_type))
                           if (val(n, key) or "").isdecimal()), default=0)
            maps[child_type] = {val(n, key): str(maximum + i) for i, n in enumerate(items, 1)}
            for item in items:
                clone = deepcopy(item)
                clone.set(w(key), maps[child_type][val(item, key)])
                before = next((n for n in numbering if n.tag in
                               {"numPicBullet": {w("abstractNum"), w("num")}, "abstractNum": {w("num")},
                                "num": {w("numIdMacAtCleanup")}}[child_type]), None)
                (before.addprevious if before is not None else numbering.append)(clone)
                imported_numbers.append(clone)
        number_ids = maps["num"]
        for clone in imported_numbers:
            for key, mapping in (("abstractNumId", maps["abstractNum"]), ("lvlPicBulletId", maps["numPicBullet"])):
                for node in clone.iter(w(key)):
                    if val(node) in mapping:
                        node.set(w("val"), mapping[val(node)])
            for node in clone.iter():
                if any(attr.startswith("{" + R + "}") for attr in node.attrib):
                    raise ValueError("Picture bullets in the diary front matter are not supported.")
    defaults = src.find(w("docDefaults"))
    if default in copies and defaults is not None:
        # The report has its own document defaults. Anchor the original defaults
        # to its cloned Normal style rather than changing the report's typography.
        node = copies[default]
        for kind in ("pPr", "rPr"):
            base = defaults.find(f"{w(kind + 'Default')}/{w(kind)}")
            if base is None:
                continue
            props = node.find(w(kind))
            if props is None:
                node.append(deepcopy(base))
            else:
                for item in base:
                    if props.find(item.tag) is None:
                        props.append(deepcopy(item))
    for root in (*roots, *copies.values(), *imported_numbers):
        for node in root.iter():
            if node.tag in _STYLE_REFS and val(node) in style_ids:
                node.set(w("val"), style_ids[val(node)])
            elif node.tag == w("numId") and val(node) in number_ids:
                node.set(w("val"), number_ids[val(node)])
    if default in style_ids:
        for root in roots:
            for p in root.iter(w("p")):
                props = _start_properties(p)
                if props.find(w("pStyle")) is None:
                    props.insert(0, etree.Element(w("pStyle"), {w("val"): style_ids[default]}))


def _bookmark_ids(body):
    return 1 + max((int(value) for n in body.iter(w("bookmarkStart"))
                    if (value := val(n, "id") or "").isdecimal()), default=0)


def _rekey_objects(body, nodes):
    book_id = _bookmark_ids(body)
    draw_tag = tag(WP, "docPr")
    draw_id = 1 + max((int(value) for n in body.iter(draw_tag)
                       if (value := n.get("id", "")).isdecimal()), default=0)
    starts = {}
    for root in nodes:
        for node in root.iter(w("bookmarkStart"), w("bookmarkEnd"), draw_tag):
            if node.tag == draw_tag:
                node.set("id", str(draw_id))
                draw_id += 1
            elif node.tag == w("bookmarkStart"):
                starts[val(node, "id")] = str(book_id)
                node.set(w("id"), str(book_id))
                book_id += 1
            elif val(node, "id") in starts:
                node.set(w("id"), starts.pop(val(node, "id")))
            else:
                node.getparent().remove(node)
    if starts:
        for root in nodes:
            for node in tuple(root.iter(w("bookmarkStart"))):
                if val(node, "id") in starts.values():
                    node.getparent().remove(node)
    return book_id


def _remap_theme(source, roots):
    theme = entry(source, "word/theme/theme1.xml")
    if theme is None:
        return
    fonts = next(theme.iter(tag(A, "fontScheme")), None)
    if fonts is not None:
        families = {level + script: face.get("typeface") for level in ("major", "minor")
                    for script, key in (("Ascii", "latin"), ("HAnsi", "latin"),
                                        ("EastAsia", "ea"), ("Bidi", "cs"))
                    if (face := fonts.find(f"{tag(A, level + 'Font')}/{tag(A, key)}")) is not None}
        for root in roots:
            for node in root.iter(w("rFonts")):
                for attr, direct in (("asciiTheme", "ascii"), ("hAnsiTheme", "hAnsi"),
                                     ("eastAsiaTheme", "eastAsia"), ("cstheme", "cs")):
                    if family := families.get(val(node, attr)):
                        node.set(w(direct), family)
                        node.attrib.pop(w(attr), None)


def transplant_preface(source, sections, body, positions, styles, numbering, rels, types, names):
    """Replace reserved paragraphs with original content and isolated Word sections."""
    src_body = entry(source, _MAIN).find(w("body"))
    nodes, ranges = _source_nodes(src_body, sections)
    deps = _Dependencies(source, rels, types, names)
    selected = tuple((section, tuple(deepcopy(n) for n in nodes[start:end]))
                     for section, (start, end) in zip(sections, ranges))
    copies = tuple(node for _, block in selected for node in block)
    _trim_transition(copies)
    end = ranges[-1][1]
    outgoing = next((_section(n) for n in nodes[end:] if _section(n) is not None), None)
    if outgoing is None:
        outgoing = etree.Element(w("sectPr"))
    else:
        outgoing = deepcopy(outgoing)
    if _section(copies[-1]) is not None:
        outgoing = None
    roots = (*copies, outgoing) if outgoing is not None else copies
    for root in roots:
        deps.remap(root)
    section_headers = {}
    for section in (*(_section(node) for node in copies), outgoing):
        if section is not None:
            deps.isolate_headers(section, inherited=section_headers)
    old_styles = set(styles)
    # Header/footer paragraphs use the same style and numbering tables as the body.
    xml_parts = {name: entry(source, original) for name, original in deps.extra.items()
                 if deps.overrides.get(original, "").endswith(("header+xml", "footer+xml"))}
    _style_number_maps(source, styles, numbering, (*roots, *xml_parts.values()))
    _remap_theme(source, (*roots, *xml_parts.values(), *(node for node in styles if node not in old_styles)))
    deps.changed.update(xml_parts)
    ident = _rekey_objects(body, copies)
    anchor = positions[0]
    report_section = next((_section(n) for n in anchor.itersiblings() if _section(n) is not None), None)
    if report_section is None:
        raise ValueError("The Word report has no page setup.")
    for index, (section, block) in enumerate(selected):
        for node in block:
            anchor.addprevious(node)
        _mark(block[0], "MCDiaryStart_" + section.uid, ident, first=True)
        _mark(block[0], DIARY_PREFACE_BOOKMARK + section.uid, ident + 1, first=True)
        last = block[-1]
        if index == len(selected) - 1:
            if outgoing is not None:
                last = _close_section(last, outgoing)
            _mark(last, "MCPrefaceBoundary", ident + 2, first=False)
            ident += 1
        _mark(last, "MCDiaryEnd_" + section.uid, ident + 2, first=False)
        ident += 3
    for p in positions:
        body.remove(p)
    typ = report_section.find(w("type"))
    if typ is None:
        typ = etree.Element(w("type"))
        first = next((node for node in report_section if node.tag not in {
            w("headerReference"), w("footerReference"), w("footnotePr"), w("endnotePr")}), None)
        (first.addprevious if first is not None else report_section.append)(typ)
    typ.set(w("val"), "nextPage")
    deps.isolate_headers(report_section)
    return deps


def blank_preface(document, sections):
    from report_diary_word import _bookmark

    for section in sections:
        paragraph = document.add_paragraph()
        _bookmark(paragraph, "MCPrefacePlaceholder_" + section.uid)
    return paragraph


def _placeholder_groups(body, sections):
    by_id = {section.uid: section for section in sections}
    group = []
    for p in body:
        key = next((name.removeprefix("MCPrefacePlaceholder_") for node in p.iter(w("bookmarkStart"))
                    if (name := val(node, "name") or "").startswith("MCPrefacePlaceholder_")), None)
        if key in by_id:
            group.append((p, by_id[key]))
    if group:
        return tuple(zip(*group))
    return (), ()


def install_preface(source, sections, body, styles, numbering, rels, types, names):
    positions, picked = _placeholder_groups(body, sections)
    if not positions:
        return None
    return transplant_preface(source, picked, body, positions, styles, numbering, rels, types, names)


def save_word_with_preface(path, draft, diary, sections, title, language, cancel):
    from report_diary_word import _copy_member, diary_package
    from report_word_contents import ensure_word_contents

    with diary_package(diary) as diary_zip, ZipFile(draft) as report:
        document, styles, numbering, settings, rels, types = (
            entry(report, key) for key in (_MAIN, _STYLES, _NUMBERING, _SETTINGS, _RELS, _TYPES))
        body = document.find(w("body"))
        deps = install_preface(diary_zip, sections, body, styles, numbering, rels, types, report.namelist())
        ensure_word_contents(body, styles, settings, language, fallback_title=title)
        changed = dict(zip((_MAIN, _STYLES, _NUMBERING, _SETTINGS, _RELS, _TYPES),
                           (document, styles, numbering, settings, rels, types)))
        changed.update(deps.changed)
        with ZipFile(path, "w", compression=ZIP_DEFLATED) as output:
            for info in report.infolist():
                check_cancelled(cancel)
                if info.filename not in changed:
                    with report.open(info) as reader:
                        _copy_member(output, info.filename, reader, cancel, info=info)
            for name, node in changed.items():
                if node is not None:
                    output.writestr(name, _serialize(node))
            for name, source in deps.extra.items():
                if name not in changed:
                    with diary_zip.open(source) as reader:
                        _copy_member(output, name, reader, cancel)


def _standalone_preface(path, diary, sections, cancel):
    from report_diary_word import _copy_member, diary_package

    with diary_package(diary) as source:
        document = entry(source, _MAIN)
        body = document.find(w("body"))
        nodes, ranges = _source_nodes(body, sections)
        selected = {i for start, end in ranges for i in range(start, end)}
        trailing = next((_section(n) for n in nodes[ranges[-1][1]:] if _section(n) is not None), None)
        props = deepcopy(trailing if trailing is not None else _section(nodes[-1]))
        for i, node in enumerate(nodes):
            if i not in selected:
                body.remove(node)
        _trim_transition(tuple(body))
        if (last_properties := _section(body[-1])) is not None:
            # A terminal section break becomes the final section properties.
            props = last_properties
        body.append(props if props is not None else etree.Element(w("sectPr")))
        rels = entry(source, _RELS)
        used = {value for node in document.iter() for key, value in node.attrib.items()
                if key.startswith("{" + R + "}")}
        discard = []
        explicit = {"image", "header", "footer", "chart", "hyperlink", "oleObject", "package", "aFChunk",
                    "diagramData", "diagramLayout", "diagramQuickStyle", "diagramColors", "diagramDrawing"}
        for rel in tuple(rels):
            kind = rel.get("Type", "").rsplit("/", 1)[-1]
            if kind in explicit and rel.get("Id") not in used:
                rels.remove(rel)
                if rel.get("TargetMode") != "External":
                    discard.append(_target(_MAIN, rel.get("Target", "")))
        # A media part may also belong to a retained header or drawing.
        candidates = set(discard)
        retained = {_target(_MAIN, rel.get("Target", "")) for rel in rels if rel.get("TargetMode") != "External"}
        for name in source.namelist():
            if name == _RELS or not name.endswith(".rels"):
                continue
            directory, file = posixpath.split(name)
            part = posixpath.join(posixpath.dirname(directory), file.removesuffix(".rels"))
            if part not in candidates:
                retained.update(_target(part, rel.get("Target", "")) for rel in entry(source, name)
                                if rel.get("TargetMode") != "External")
        omit = {name for name in candidates - retained if name.startswith("word/media/")}
        with ZipFile(path, "w", compression=ZIP_DEFLATED) as output:
            for info in source.infolist():
                check_cancelled(cancel)
                if info.filename == _MAIN or info.filename in omit:
                    continue
                if info.filename.endswith(".rels"):
                    root = rels if info.filename == _RELS else entry(source, info.filename)
                    for rel in tuple(root):
                        if rel.get("TargetMode") == "External" and not rel.get("Type", "").endswith("/hyperlink"):
                            rid = rel.get("Id")
                            root.remove(rel)
                            if info.filename == _RELS:
                                for node in body.iter():
                                    for key, value in tuple(node.attrib.items()):
                                        if key.startswith("{" + R + "}") and value == rid:
                                            node.attrib.pop(key)
                    output.writestr(info.filename, _serialize(root))
                elif not info.filename.startswith("word/vba"):
                    with source.open(info) as reader:
                        _copy_member(output, info.filename, reader, cancel, info=info)
            output.writestr(_MAIN, _serialize(document))


def _libreoffice():
    from runtime_distribution import external_runtime_tool_allowed

    if not external_runtime_tool_allowed("libreoffice"):
        return None
    executable = shutil.which("soffice") or shutil.which("libreoffice")
    if executable:
        return executable
    path = Path("/Applications/LibreOffice.app/Contents/MacOS/soffice")
    return str(path) if path.is_file() else None


def render_preface_pdf(diary, sections, directory, cancel, warnings):
    executable = _libreoffice()
    if not executable:
        warnings.add("LibreOffice was not available. The PDF front matter was laid out as diary text; "
                     "use Word to keep the original layout.")
        return None
    directory = Path(directory)
    path = directory / "front-matter.docx"
    destination = path.with_suffix(".pdf")
    command = [executable, "-env:UserInstallation=" + (directory / "profile").as_uri(),
               "--headless", "--convert-to", "pdf:writer_pdf_Export", "--outdir", str(directory), str(path)]
    try:
        _standalone_preface(path, diary, sections, cancel)
        with subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as process:
            try:
                deadline = monotonic() + 120.
                while True:
                    check_cancelled(cancel)
                    try:
                        code = process.wait(timeout=.25)
                        break
                    except subprocess.TimeoutExpired:
                        if monotonic() >= deadline:
                            raise
            finally:
                if process.poll() is None:
                    process.kill()
        if not code and destination.is_file() and destination.stat().st_size:
            return destination
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    warnings.add("The original front matter could not be rendered. The PDF uses the standard diary layout.")
    return None
