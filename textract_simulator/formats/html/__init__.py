"""HTML -> Textract-shaped output.

Textract does not read HTML; people print the page to PDF first. This simulator reads the HTML itself: headings,
paragraphs, lists, tables (with spans and header rows), checkboxes and blanks become a Word document in memory, which the
.docx simulator lays out and turns into Textract blocks. The structure and the text are those of the HTML; positions are
those of a Word-like layout, not of a browser's print layout (see docs/limits.md).

Read: the document's own <style> rules (tag, class and id selectors, descendants), inline styles, @page size and
margins. Not read: external style sheets, scripts, images, floats, absolute positioning, multi-column and grid
placement (their content is kept, in document order).
"""
from __future__ import annotations

import hashlib
import html.parser
import io
import re
from typing import Callable, Optional

NAME = "html"
EXTENSIONS = (".html", ".htm")

_VOID = {"br", "input", "hr", "img", "meta", "link", "col", "wbr", "source", "area", "base"}
_BLOCK = {"html", "body", "div", "p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "li", "table", "thead", "tbody",
          "tfoot", "tr", "td", "th", "caption", "section", "article", "header", "footer", "main", "nav", "aside", "dl",
          "dt", "dd", "form", "fieldset", "hr", "blockquote", "pre", "figure", "figcaption", "address", "legend"}
_SKIP = {"script", "style", "head", "title", "template", "noscript", "svg", "canvas", "select", "textarea", "colgroup"}
_INHERIT = ("font-size", "font-weight", "font-style", "font-family", "text-align", "list-style-type", "line-height")
_CLOSES = {"p": {"p"}, "li": {"li"}, "tr": {"tr", "td", "th"}, "td": {"td", "th"}, "th": {"td", "th"},
           "dt": {"dt", "dd"}, "dd": {"dt", "dd"}, "thead": {"tr", "td", "th"}, "tbody": {"tr", "td", "th", "thead"},
           "tfoot": {"tr", "td", "th", "tbody"}}
_HEADING = {"h1": (2.0, 0.67), "h2": (1.5, 0.83), "h3": (1.17, 1.0), "h4": (1.0, 1.33), "h5": (0.83, 1.67),
            "h6": (0.67, 2.33)}


def sniff(data: bytes) -> bool:
    head = data[:2048].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return head.startswith((b"<!doctype html", b"<html")) or (head.startswith(b"<") and b"<body" in head)


# ---------------------------------------------------------------------------------------------------------- DOM
class _El:
    __slots__ = ("tag", "attrs", "kids", "parent", "style")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.kids, self.parent, self.style = tag, dict(attrs or {}), [], parent, {}

    def classes(self) -> set:
        return set((self.attrs.get("class") or "").split())


class _Dom(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _El("#root")
        self.cur = self.root
        self.css: list = []
        self._style = None

    def handle_starttag(self, tag, attrs):
        if tag == "style":
            self._style = []
            return
        closes = _CLOSES.get(tag)
        if closes:
            e = self.cur
            while e is not self.root and e.tag not in {"table", "ul", "ol", "dl", "body"} | closes:
                e = e.parent
            if e.tag in closes:
                self.cur = e.parent
        el = _El(tag, attrs, self.cur)
        self.cur.kids.append(el)
        if tag not in _VOID:
            self.cur = el

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in _VOID and self.cur.tag == tag:
            self.cur = self.cur.parent

    def handle_endtag(self, tag):
        if tag == "style":
            if self._style is not None:
                self.css.append("".join(self._style))
            self._style = None
            return
        e = self.cur
        while e is not self.root and e.tag != tag:
            e = e.parent
        if e is not self.root:
            self.cur = e.parent

    def handle_data(self, data):
        if self._style is not None:
            self._style.append(data)
        else:
            self.cur.kids.append(data)


# ---------------------------------------------------------------------------------------------------------- CSS
_BRACE = re.compile(r"[{}]")
_MEDIA, _OPEN = re.compile("@media"), re.compile(r"\{")
_AT_RULE, _OPEN_OR_END = re.compile(r"@[a-z-]"), re.compile(r"[{;]")
_COMBINATORS = str.maketrans(">+~", "   ")              # a child or sibling is matched like a descendant
_FONT_TAIL = re.compile(r"(px|pt|em|rem|%)(?:/[\w.%]+)?(\s+)")
_PAGE_UNITS = ("in", "cm", "mm", "pt", "px")


def _decls(text: str) -> dict:
    out = {}
    for part in text.split(";"):
        k, sep, v = part.partition(":")
        if sep and k.strip():
            *before, last = v.split("!important")
            out[k.strip().lower()] = ("".join(piece.rstrip() for piece in before) + last).strip()
    return out


def _block_end(css: str, brace: int) -> int:
    """The index after the } that closes the block opened at `brace`, or -1. Blocks inside it may not hold blocks."""
    pos = brace + 1
    while True:
        first = _BRACE.search(css, pos)
        if first is None:
            return -1
        if first.group() == "}":
            return first.end()
        second = _BRACE.search(css, first.end())
        if second is None or second.group() == "{":
            return -1
        pos = second.end()


def _cut_at_rules(css: str, head: re.Pattern, stop: re.Pattern, unwrap: bool) -> str:
    """`css` without its at-rules: `head`, then text with no `stop` character, then a block. With unwrap, only the
    rules with "print" before the block are taken, and what their block holds stays."""
    out, pos = [], 0
    while (at := head.search(css, pos)) and (cut := stop.search(css, at.end())):
        end = -1
        if cut.group() == "{" and (not unwrap or "print" in css[at.end():cut.start()]):
            end = _block_end(css, cut.start())
        if end < 0:                         # no rule starts before this character: go on behind it
            out.append(css[pos:cut.end()])
            pos = cut.end()
            continue
        out.append(css[pos:at.start()])
        if unwrap:
            out.append(css[cut.end():end - 1])
        pos = end
    return "".join(out) + css[pos:]


def _rules(css: str) -> tuple:
    """([(specificity, order, selector parts, declarations)], @page declarations). @media print rules are kept, other
    at-rules dropped."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    page: dict = {}
    at_page = r"@page[^{]*\{((?:[^{}]*\{[^{}]*\})*[^{}]*)\}"
    for m in re.finditer(at_page, css):
        body = m.group(1)
        for box in re.finditer(r"@(top|bottom)-(left|center|right)\s*\{([^{}]*)\}", body):
            content = _decls(box.group(3)).get("content", "")
            if content and content != "none":
                page[f"@{box.group(1)}"] = (box.group(2), content, _decls(box.group(3)))
        page.update(_decls(re.sub(r"@[a-z-]+\s*\{[^{}]*\}", "", body)))
    css = re.sub(at_page, "", css)
    css = _cut_at_rules(css, _MEDIA, _OPEN, unwrap=True)
    css = _cut_at_rules(css, _AT_RULE, _OPEN_OR_END, unwrap=False)
    rules = []
    for n, m in enumerate(re.finditer(r"([^{}]+)\{([^{}]*)\}", css)):
        decl = _decls(m.group(2))
        for sel in m.group(1).split(","):
            sel = sel.strip()
            if not sel or "::" in sel or re.search(r":(?!first-child|last-child)[a-z-]+", sel):
                continue
            parts = sel.translate(_COMBINATORS).split()
            spec = (sel.count("#"), sel.count(".") + sel.count(":"), len(re.findall(r"(?:^|[\s>+~])[a-z]", sel)))
            rules.append((spec, n, parts, decl))
    rules.sort(key=lambda r: (r[0], r[1]))
    return rules, page


def _matches(el: _El, part: str) -> bool:
    m = re.fullmatch(r"([a-z0-9*]*)((?:[.#][\w-]+)*)(:first-child|:last-child)?", part, re.I)
    if not m:
        return False
    tag, quals, pseudo = m.group(1).lower(), m.group(2), m.group(3)
    if tag and tag != "*" and tag != el.tag:
        return False
    for q in re.findall(r"[.#][\w-]+", quals):
        if q[0] == "." and q[1:] not in el.classes():
            return False
        if q[0] == "#" and el.attrs.get("id") != q[1:]:
            return False
    if pseudo and el.parent is not None:
        sibs = [k for k in el.parent.kids if isinstance(k, _El)]
        if sibs and sibs[0 if pseudo == ":first-child" else -1] is not el:
            return False
    return True


def _selected(el: _El, parts: list) -> bool:
    if not _matches(el, parts[-1]):
        return False
    anc = el.parent
    for part in reversed(parts[:-1]):
        while anc is not None and not _matches(anc, part):
            anc = anc.parent
        if anc is None:
            return False
        anc = anc.parent
    return True


def _px(value: str, em: float, base: float = 0.0) -> Optional[float]:
    """A CSS length in CSS pixels (96 per inch)."""
    m = re.fullmatch(r"(-?[\d.]+)(px|pt|em|rem|%|in|cm|mm)?", (value or "").strip())
    if not m:
        return None
    n, unit = float(m.group(1)), m.group(2) or "px"
    return n * {"px": 1.0, "pt": 96 / 72, "em": em, "rem": 16.0, "%": base / 100, "in": 96.0, "cm": 96 / 2.54,
                "mm": 96 / 25.4}[unit]


def _font_shorthand(value: str) -> Optional[tuple]:
    """(font-size, font-family) of a `font` value: the first length with blank space behind it and then a family
    that runs to the end of the value on the same line."""
    end = len(value.removesuffix("\n"))
    line = value.rfind("\n", 0, end) + 1                # where the last line starts
    for number in re.finditer(r"[\d.]+", value):
        tail = _FONT_TAIL.match(value, number.end())
        if tail and max(line, tail.start(2) + 1) <= min(tail.end(), end - 1):
            return number.group() + tail.group(1), value[min(tail.end(), end - 1):end]
    return None


def _compute(el: _El, rules: list, parent: dict):
    """el.style: the declared properties plus the inherited ones, font-size resolved to pixels."""
    own: dict = {}
    if el.tag in ("b", "strong", "th") or el.tag in _HEADING:
        own["font-weight"] = "bold"
    if el.tag in ("i", "em", "cite"):
        own["font-style"] = "italic"
    if el.tag in _HEADING:
        own["font-size"] = f"{_HEADING[el.tag][0]}em"
    if el.tag == "small":
        own["font-size"] = "0.83em"
    if el.tag == "th":
        own["text-align"] = "center"
    for _, _, parts, decl in rules:
        if _selected(el, parts):
            own.update(decl)
    own.update(_decls(el.attrs.get("style") or ""))
    if "font" in own and "font-family" not in own:
        font = _font_shorthand(own["font"])
        if font:
            own.setdefault("font-size", font[0])
            own["font-family"] = font[1]
    style = {k: parent[k] for k in _INHERIT if k in parent}
    psize = parent.get("_size", 16.0)
    size = _px(own.get("font-size", ""), psize, psize)
    names = {"small": 13.0, "medium": 16.0, "large": 18.0, "x-large": 24.0, "smaller": psize * 0.83, "larger": psize * 1.2}
    style.update(own)
    style["_size"] = size if size else names.get(own.get("font-size", ""), psize)
    el.style = style
    for k in el.kids:
        if isinstance(k, _El):
            _compute(k, rules, style)


def _bold(style: dict) -> bool:
    w = style.get("font-weight", "normal")
    return w in ("bold", "bolder") or (w.isdigit() and int(w) >= 600)


def _font(style: dict) -> str:
    fam = (style.get("font-family") or "").lower()
    first = fam.split(",")[0].strip(" \"'")
    known = {"arial": "Arial", "helvetica": "Arial", "verdana": "Arial", "tahoma": "Arial", "calibri": "Calibri",
             "cambria": "Cambria", "georgia": "Times New Roman", "times new roman": "Times New Roman",
             "times": "Times New Roman", "courier new": "Courier New", "courier": "Courier New"}
    if first in known:
        return known[first]
    return "Arial" if "sans" in fam else "Times New Roman"


def _display(el: _El) -> str:
    d = el.style.get("display", "")
    if d == "none" or "hidden" in el.attrs:
        return "none"
    if d in ("inline", "inline-block", "inline-flex"):
        return "inline"
    if d in ("block", "flex", "grid", "list-item", "table"):
        return "block"
    return "block" if el.tag in _BLOCK else "inline"


def _bordered(style: dict) -> bool:
    for k, v in style.items():
        if k.startswith("border") and "radius" not in k and "collapse" not in k and "spacing" not in k:
            if re.search(r"\b(solid|dashed|dotted|double)\b", v) and not re.search(r"(^|\s)0(px)?(\s|$)", v):
                return True
    return False


# ---------------------------------------------------------------------------------------------------- to .docx
class _Builder:
    def __init__(self, root: _El, page: dict):
        import docx
        from docx.shared import Pt
        self.docx, self.Pt = docx, Pt
        self.doc = docx.Document()
        self.title_used = False
        self.break_next = False
        sec = self.doc.sections[0]
        w, h = 8.5 * 72, 11 * 72
        size = (page.get("size") or "").lower()
        if "a4" in size:
            w, h = 595.3, 841.9
        m = [n.group() + size[n.end():n.end() + 2] for n in re.finditer(r"[\d.]+", size)
             if size.startswith(_PAGE_UNITS, n.end())]
        if len(m) == 2:
            w, h = (_px(v, 16.0) * 0.75 for v in m)
        if "landscape" in size and w < h:
            w, h = h, w
        sec.page_width, sec.page_height = Pt(w), Pt(h)
        mar = [_px(v, 16.0) for v in (page.get("margin") or "").split()]
        mar = [v * 0.75 for v in mar if v is not None] or [0.4 * 72]
        top, right, bottom, left = (mar * 4)[:4] if len(mar) == 1 else (mar[0], mar[1], mar[0], mar[1]) \
            if len(mar) == 2 else (mar[0], mar[1], mar[2], mar[1]) if len(mar) == 3 else mar[:4]
        for side, v in (("top", top), ("right", right), ("bottom", bottom), ("left", left)):
            v = _px(page.get(f"margin-{side}", ""), 16.0)
            v = v * 0.75 if v is not None else {"top": top, "right": right, "bottom": bottom, "left": left}[side]
            setattr(sec, f"{side}_margin", Pt(v + 6.0))          # plus the body's default 8 px margin
        self.width = w - (sec.left_margin.pt + sec.right_margin.pt)
        for where in ("top", "bottom"):
            if f"@{where}" in page:
                self.margin_box(sec.header if where == "top" else sec.footer, *page[f"@{where}"])
        for p in list(self.doc.paragraphs):
            p._p.getparent().remove(p._p)
        self.block(root, self.doc, 0)
        if not self.doc.paragraphs and not self.doc.tables:
            self.doc.add_paragraph()

    def margin_box(self, part, side: str, content: str, decl: dict):
        """A CSS page-margin box ('content: "Page " counter(page) " of " counter(pages)') as a header or footer."""
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        part.is_linked_to_previous = False
        p = part.paragraphs[0]
        p.paragraph_format.alignment = {"left": 0, "center": 1, "right": 2}[side]
        size = (_px(decl.get("font-size", ""), 16.0) or 13.33) * 0.75
        for m in re.finditer(r'"((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\'|counter\(\s*(pages?)\s*\)', content):
            if m.group(3):
                fld = OxmlElement("w:fldSimple")
                fld.set(qn("w:instr"), "PAGE" if m.group(3) == "page" else "NUMPAGES")
                r = OxmlElement("w:r")
                rpr = OxmlElement("w:rPr")
                sz = OxmlElement("w:sz")
                sz.set(qn("w:val"), str(int(round(size * 2))))
                rpr.append(sz)
                tx = OxmlElement("w:t")
                tx.text = "1"
                r.append(rpr)
                r.append(tx)
                fld.append(r)
                p._p.append(fld)
            else:
                run = p.add_run(m.group(1) if m.group(1) is not None else m.group(2))
                run.font.size = self.Pt(size)
                run.font.name = _font(decl)

    # -- blocks
    def block(self, el: _El, into, depth: int, lst: Optional[dict] = None):
        if el.tag in _SKIP or _display(el) == "none":
            return
        if re.search(r"\b(page|always)\b", el.style.get("break-before", "") + " " + el.style.get("page-break-before", "")):
            self.break_next = True
        if el.tag == "table":
            return self.table(el, into)
        if el.tag in ("ul", "ol"):
            lst = {"ordered": el.tag == "ol", "num": None, "depth": depth}
            depth += 1
        kids_el = [k for k in el.kids if isinstance(k, _El) and k.tag not in _SKIP and _display(k) != "none"]
        disp = el.style.get("display", "")
        if into is self.doc and disp in ("flex", "grid") and len(kids_el) >= 2 and \
                all(_display(k) == "block" and k.tag != "table" for k in kids_el) and \
                not any(isinstance(k, str) and k.strip() for k in el.kids) and \
                "column" not in el.style.get("flex-direction", ""):
            n = len(kids_el)
            if disp == "grid":
                tpl = re.sub(r"repeat\(\s*(\d+)\s*,([^)]*)\)", lambda m: (m.group(2) + " ") * int(m.group(1)),
                             el.style.get("grid-template-columns", ""))
                n = len(tpl.split()) or 1
            if 2 <= n <= 4:
                gap = (_px((el.style.get("column-gap") or el.style.get("gap") or "16px").split()[-1], 16.0) or 16.0) * 0.75
                return self.columns([kids_el[j::n] for j in range(n)], into, depth, gap)
        inline: list = []
        for k in el.kids:
            if isinstance(k, _El) and k.tag not in _SKIP and _display(k) == "block":
                self.para(el, inline, into, lst if el.tag == "li" else None)
                inline = []
                self.block(k, into, depth, lst)
            else:
                inline.append(k)
        self.para(el, inline, into, lst if el.tag == "li" else None)
        if re.search(r"\b(page|always)\b", el.style.get("break-after", "") + " " + el.style.get("page-break-after", "")):
            self.break_next = True

    def para(self, el: _El, inline: list, into, lst: Optional[dict]):
        runs: list = []
        self.runs(inline, el.style, runs)
        while runs and runs[0][0] == "t" and not runs[0][1].strip():
            runs.pop(0)
        while runs and runs[-1][0] == "t" and not runs[-1][1].strip():
            runs.pop()
        if not runs:
            return
        Pt = self.Pt
        style = el.style
        owner = el
        while owner is not None and owner.tag not in _HEADING and owner.tag not in ("li", "caption", "td", "th", "p"):
            owner = owner.parent
        tag = owner.tag if owner is not None else "p"
        first_in_cell = hasattr(into, "_tc") and len(into.paragraphs) == 1 and not into.paragraphs[0].runs \
            and not getattr(into, "_used", False)
        p = into.paragraphs[0] if first_in_cell else into.add_paragraph()
        if hasattr(into, "_tc"):
            into._used = True
        size = style.get("_size", 16.0) * 0.75
        fmt = p.paragraph_format
        before = after = 0.0
        if tag in _HEADING:
            name = "Title" if (tag == "h1" and not self.title_used) else f"Heading {min(int(tag[1]), 9)}"
            self.title_used = self.title_used or tag == "h1"
            p.style = self.doc.styles[name]
            before = after = _HEADING[tag][1] * size
        elif tag == "caption":
            p.style = self.doc.styles["Caption"]
            after = 4.0
        elif tag == "li" and lst is not None and el.tag == "li":
            p.style = self.doc.styles["List Number" if lst["ordered"] else "List Bullet"]
            if lst["ordered"]:
                if lst["num"] is None:
                    lst["num"] = self.new_list(p)
                self.use_list(p, lst["num"])
            if lst["depth"]:
                fmt.left_indent = Pt(18.0 * (lst["depth"] + 1))
        elif tag == "p":
            before = after = size
        for side, cur in (("margin-top", before), ("margin-bottom", after)):
            v = _px(style.get(side, ""), style.get("_size", 16.0))
            if v is None and "margin" in style:
                parts = style["margin"].split()
                v = _px(parts[0 if side == "margin-top" else (2 if len(parts) > 2 else 0)], style.get("_size", 16.0))
            if side == "margin-top":
                before = v * 0.75 if v is not None else cur
            else:
                after = v * 0.75 if v is not None else cur
        if hasattr(into, "_tc"):
            before = after = 0.0
        fmt.space_before, fmt.space_after = Pt(max(before, 0)), Pt(max(after, 0))
        lh = style.get("line-height", "")
        factor = float(lh) if re.fullmatch(r"[\d.]+", lh) else None
        px = _px(lh, style.get("_size", 16.0), style.get("_size", 16.0)) if factor is None else None
        big = max((st.get("_size", 16.0) for kind, _, st in runs if kind != "br"), default=style.get("_size", 16.0))
        if factor is not None or px is not None:
            fmt.line_spacing = Pt(max((factor * big if factor is not None else px) * 0.75, 4.0))    # exact, as CSS
        else:
            fmt.line_spacing = 1.0
        align = style.get("text-align", "")
        if align in ("center", "right", "justify"):
            fmt.alignment = {"center": 1, "right": 2, "justify": 3}[align]
        if self.break_next:
            fmt.page_break_before = True
            self.break_next = False
        for kind, text, st in runs:
            if kind == "br":
                p.add_run().add_break()
                continue
            r = p.add_run(text)
            r.font.size = Pt(max(st.get("_size", 16.0) * 0.75, 4.0))
            r.font.name = "Segoe UI Symbol" if kind == "chk" else _font(st)
            r.font.bold = _bold(st) if kind != "chk" else False
            r.font.italic = st.get("font-style") == "italic"

    def runs(self, nodes: list, style: dict, out: list):
        """Inline content as ("t" text | "chk" glyph | "br", text, style), white space collapsed."""
        for k in nodes:
            if isinstance(k, str):
                text = re.sub(r"\s+", " ", k)
                if out and out[-1][0] == "t" and out[-1][1].endswith(" ") and text.startswith(" "):
                    text = text[1:]
                if not out or out[-1][0] == "br":
                    text = text.lstrip(" ")
                if text:
                    out.append(("t", text, style))
                continue
            if k.tag in _SKIP or _display(k) == "none":
                continue
            if k.tag == "br":
                out.append(("br", "", style))
            elif k.tag == "input":
                if (k.attrs.get("type") or "").lower() in ("checkbox", "radio"):
                    out.append(("chk", "☒" if "checked" in k.attrs else "☐", k.style or style))
            elif not any(isinstance(c, _El) or c.strip() for c in k.kids) and k.tag in ("span", "div", "u", "i", "b") \
                    and any(key.startswith("border-bottom") for key in k.style):
                width = _px(k.style.get("width", "") or k.style.get("min-width", ""), k.style.get("_size", 16.0),
                            self.width / 0.75) or 160.0
                out.append(("t", "_" * max(12, int(width * 0.75 / 5.5)), k.style))
            else:
                self.runs(k.kids, k.style, out)

    # -- lists
    def new_list(self, p):
        """A numbering instance of the List Number style that starts at 1 (each <ol> counts on its own)."""
        numbering = self.doc.part.numbering_part.numbering_definitions._numbering
        num_id = p.style.element.pPr.numPr.numId.val
        abstract = numbering.num_having_numId(num_id).abstractNumId.val
        num = numbering.add_num(abstract)
        num.add_lvlOverride(ilvl=0).add_startOverride(1)
        return num.numId

    @staticmethod
    def use_list(p, num_id):
        num_pr = p._p.get_or_add_pPr().get_or_add_numPr()
        num_pr.get_or_add_ilvl().val = 0
        num_pr.get_or_add_numId().val = num_id

    @staticmethod
    def col_widths(el: _El, placed: list, ncols: int, width: float) -> list:
        """Column widths as a browser's automatic table layout gives them: <col> or cell widths where set, else each
        column as wide as its content wants (the longest cell line), never narrower than its longest word, the
        table as wide as the space it has."""
        def text(node) -> str:
            return " ".join(text(k) if isinstance(k, _El) else k for k in node.kids) if isinstance(node, _El) else node

        fixed: dict = {}
        cols = [c for c in _iter(el) if c.tag == "col"]
        n = 0
        for c in cols:
            w = _px(c.style.get("width", "") or c.attrs.get("width", ""), 16.0, width / 0.75)
            span = max(1, int(re.sub(r"\D", "", c.attrs.get("span") or "") or 1))
            for _ in range(span):
                if w is not None and n < ncols:
                    fixed[n] = w * 0.75
                n += 1
        want, least = [0.0] * ncols, [0.0] * ncols
        for r, col, rs, cs, c in placed:
            if cs != 1:
                continue
            size = c.style.get("_size", 16.0) * 0.75
            per = size * (0.56 if _bold(c.style) else 0.52)
            pad = _sides(c.style, "padding")
            extra = (pad[1] if pad[1] is not None else 1.0) + (pad[3] if pad[3] is not None else 1.0) + 1.0
            words = " ".join(text(c).split()).split(" ")
            w = _px(c.style.get("width", ""), 16.0, width / 0.75)
            if w is not None and col not in fixed and r == 0:
                fixed[col] = w * 0.75
            want[col] = max(want[col], sum(len(x) for x in words) * per + (len(words) - 1) * 0.28 * size + extra)
            least[col] = max(least[col], max((len(x) for x in words), default=0) * per + extra)
        out = [fixed.get(k, 0.0) for k in range(ncols)]
        free = [k for k in range(ncols) if k not in fixed]
        rest = width - sum(out)
        if free:
            need = sum(want[k] for k in free)
            if need <= rest or rest <= sum(least[k] for k in free):
                for k in free:
                    out[k] = rest * (want[k] / need) if need else rest / len(free)
            else:
                slack = rest - sum(least[k] for k in free)
                grow = sum(want[k] - least[k] for k in free) or 1.0
                for k in free:
                    out[k] = least[k] + slack * (want[k] - least[k]) / grow
        total = sum(out) or 1.0
        return [max(v * width / total, 12.0) for v in out] if total > width or not free else [max(v, 12.0) for v in out]

    def margins(self, cell, style: dict):
        """A cell's CSS padding as Word cell margins (twentieths of a point)."""
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        pad = _sides(style, "padding")
        if not any(v is not None for v in pad):
            return
        mar = OxmlElement("w:tcMar")
        for side, v in zip(("top", "right", "bottom", "left"), pad):
            e = OxmlElement(f"w:{'start' if side == 'left' else 'end' if side == 'right' else side}")
            e.set(qn("w:w"), str(int(round((v if v is not None else 1.0) * 20))))
            e.set(qn("w:type"), "dxa")
            mar.append(e)
        cell._tc.get_or_add_tcPr().append(mar)

    # -- side-by-side blocks
    def columns(self, groups: list, into, depth: int, gap: float):
        """Blocks a flex row or a grid sets side by side: a continuous section of that many columns, a column break
        between them."""
        from docx.enum.section import WD_SECTION
        from docx.enum.text import WD_BREAK
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn

        def cols(section, n):
            pr = section._sectPr
            c = pr.find(qn("w:cols"))
            if c is None:
                c = OxmlElement("w:cols")
                pr.append(c)
            c.set(qn("w:num"), str(n))
            c.set(qn("w:space"), str(int(gap * 20)))

        cols(self.doc.add_section(WD_SECTION.CONTINUOUS), len(groups))
        for n, group in enumerate(groups):
            if n:
                brk = self.doc.add_paragraph()
                brk.paragraph_format.space_before = brk.paragraph_format.space_after = self.Pt(0)
                brk.add_run().add_break(WD_BREAK.COLUMN)
                self._break_para = brk
            for k in group:
                self.block(k, into, depth)
        cols(self.doc.add_section(WD_SECTION.CONTINUOUS), 1)

    # -- tables
    def table(self, el: _El, into):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        rows, caption = [], None

        def collect(node, head):
            nonlocal caption
            for k in node.kids:
                if not isinstance(k, _El) or _display(k) == "none":
                    continue
                if k.tag == "caption":
                    caption = k
                elif k.tag in ("thead", "tbody", "tfoot"):
                    collect(k, head or k.tag == "thead")
                elif k.tag == "tr":
                    cells = [c for c in k.kids if isinstance(c, _El) and c.tag in ("td", "th") and _display(c) != "none"]
                    if cells:
                        rows.append((k, cells, head or all(c.tag == "th" for c in cells)))

        collect(el, False)
        if caption is not None:
            self.para(caption, caption.kids, into, None)
        if not rows:
            return
        span = lambda c, a: max(1, int(re.sub(r"\D", "", c.attrs.get(a) or "") or 1))
        taken: set = set()
        placed = []
        for r, (_, cells, _) in enumerate(rows):
            col = 0
            for c in cells:
                while (r, col) in taken:
                    col += 1
                rs, cs = min(span(c, "rowspan"), len(rows) - r), span(c, "colspan")
                taken.update((r + i, col + j) for i in range(rs) for j in range(cs))
                placed.append((r, col, rs, cs, c))
                col += cs
        ncols = max(c for _, c in taken) + 1
        table = into.add_table(rows=len(rows), cols=ncols)
        if _bordered(el.style) or any(_bordered(c.style) for _, cells, _ in rows[:2] for c in cells):
            table.style = self.doc.styles["Table Grid"]
        table.autofit = False
        width = self.width if not hasattr(into, "_tc") else self.width / 2
        widths = self.col_widths(el, placed, ncols, width)
        for row in table.rows:
            for n, cell in enumerate(row.cells):
                cell.width = self.Pt(widths[min(n, ncols - 1)])
        for r, (tr, _, head) in enumerate(rows):
            if head and all(h for _, _, h in rows[:r + 1]):
                tr_pr = table.rows[r]._tr.get_or_add_trPr()
                tr_pr.append(OxmlElement("w:tblHeader"))
        for r, col, rs, cs, c in placed:
            cell = table.cell(r, col)
            if rs > 1 or cs > 1:
                cell = cell.merge(table.cell(r + rs - 1, col + cs - 1))
            bg = c.style.get("background-color") or c.style.get("background") or \
                rows[r][0].style.get("background-color") or rows[r][0].style.get("background") or ""
            if bg and not re.search(r"transparent|#fff\b|#ffffff|white|none", bg, re.I):
                shd = OxmlElement("w:shd")
                shd.set(qn("w:val"), "clear")
                shd.set(qn("w:color"), "auto")
                shd.set(qn("w:fill"), "D9D9D9")
                cell._tc.get_or_add_tcPr().append(shd)
            self.margins(cell, c.style)
            self.block(c, cell, 0)


def _sides(style: dict, prop: str) -> list:
    """top, right, bottom, left of a CSS box property, in points (None where not set)."""
    em = style.get("_size", 16.0)
    vals = [_px(v, em) for v in (style.get(prop) or "").split()]
    vals = [v for v in vals if v is not None]
    if len(vals) == 1:
        vals = vals * 4
    elif len(vals) == 2:
        vals = [vals[0], vals[1], vals[0], vals[1]]
    elif len(vals) == 3:
        vals = [vals[0], vals[1], vals[2], vals[1]]
    out = (vals + [None] * 4)[:4]
    for i, side in enumerate(("top", "right", "bottom", "left")):
        v = _px(style.get(f"{prop}-{side}", ""), em)
        if v is not None:
            out[i] = v
    return [None if v is None else v * 0.75 for v in out]


def simulate(data: bytes, feats: set, response: str, confidence: float,
             ocr_images: Optional[Callable[[bytes], dict]] = None) -> dict:
    """Textract-shaped response for the HTML bytes."""
    from ..docx import simulate as docx_simulate

    m = re.search(rb"charset=[\"']?([\w-]+)", data[:2048])
    text = data.decode(m.group(1).decode("ascii", "replace") if m else "utf-8", errors="replace")
    dom = _Dom()
    dom.feed(text)
    dom.close()
    rules, page = _rules("\n".join(dom.css))
    body = next((e for e in _iter(dom.root) if e.tag == "body"), dom.root)
    _compute(body, rules, {"_size": 16.0, "font-family": "Times New Roman"})
    _label_lists(body)
    doc = _Builder(body, page).doc
    buf = io.BytesIO()
    doc.save(buf)
    out = docx_simulate(buf.getvalue(), feats, response, confidence, ocr_images)
    # ids depend on the source bytes, not on the intermediate document (python-docx writes the current time into it)
    return _reseed(out, hashlib.sha256(data + ",".join(sorted(feats)).encode() + response.encode()).digest())


def _plain_text(el) -> str:
    return el if isinstance(el, str) else " ".join("".join(map(_plain_text, el.kids)).split())


def _label_lists(root: _El):
    """Two or more rows one after another, each a flex or grid box with a short label and its value ("Landlord" beside "Juniper
    Court Holdings LLC", no colon): a list in two columns, laid out as a table without borders."""
    def row(e) -> Optional[tuple]:
        if isinstance(e, str) or e.tag in ("tr", "table", "ul", "ol", "label"):
            return None
        kids = [k for k in e.kids if not (isinstance(k, str) and not k.strip())]
        if len(kids) != 2 or any(isinstance(k, str) or k.tag in ("input", "img", "table") or any(x.tag == "input" for x in _iter(k)) for k in kids):
            return None
        first = kids[0].style
        if e.style.get("display", "") not in ("flex", "grid", "inline-flex") and not (
                {"width", "min-width", "flex"} & set(first) or first.get("display") in ("inline-block", "table-cell")):
            return None                             # two pieces of one sentence
        label, value = map(_plain_text, kids)
        return tuple(kids) if value and 0 < len(label.split()) <= 5 and label[-1] not in ".;,?" else None

    for el in [root, *_iter(root)]:
        out, run = [], []

        def close():
            if len(run) >= 2:
                table = _El("table", parent=el)
                table.style = {k: v for k, v in run[0][0].style.items() if k in _INHERIT or k[0] == "_"}
                for e, pair in run:
                    tr = _El("tr", parent=table)
                    tr.style = dict(table.style)
                    for k in pair:
                        td = _El("td", parent=tr)
                        td.style = {a: b for a, b in k.style.items() if a in _INHERIT or a[0] == "_"}
                        td.kids = [k]
                        k.parent = td
                        tr.kids.append(td)
                    table.kids.append(tr)
                out.append(table)
            else:
                out.extend(e for e, _ in run)
            run.clear()
        for k in el.kids:
            pair = row(k)
            if pair:
                run.append((k, pair))
            elif isinstance(k, str) and not k.strip() and run:
                continue
            else:
                close()
                out.append(k)
        close()
        el.kids = out


def _iter(el: _El):
    for k in el.kids:
        if isinstance(k, _El):
            yield k
            yield from _iter(k)


def _reseed(resp: dict, seed: bytes) -> dict:
    import uuid
    mapping: dict = {}

    def new(old: str) -> str:
        if old not in mapping:
            mapping[old] = str(uuid.UUID(bytes=hashlib.sha256(seed + len(mapping).to_bytes(4, "big")).digest()[:16],
                                         version=4))
        return mapping[old]

    for b in resp["Blocks"]:
        b["Id"] = new(b["Id"])
    for b in resp["Blocks"]:
        for rel in b.get("Relationships") or []:
            rel["Ids"] = [mapping.get(i, i) for i in rel["Ids"]]
    rid = new(resp["ResponseMetadata"]["RequestId"])
    resp["ResponseMetadata"]["RequestId"] = rid
    resp["ResponseMetadata"]["HTTPHeaders"]["x-amzn-requestid"] = rid
    return resp
