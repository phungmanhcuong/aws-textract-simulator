"""Read a .docx (WordprocessingML) into paragraphs, tables and sections, with the text as it prints."""
from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field, replace
from typing import Any, Optional

from lxml import etree

from ...core.fonts import _Font

# ----------------------------------------------------------------------------------------------- XML names
NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "v": "urn:schemas-microsoft-com:vml",
    "o": "urn:schemas-microsoft-com:office:office",
    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
}


def q(name: str) -> str:
    prefix, local = name.split(":")
    return "{%s}%s" % (NS[prefix], local)


P, TBL, TR, TC, R, T = q("w:p"), q("w:tbl"), q("w:tr"), q("w:tc"), q("w:r"), q("w:t")
PPR, RPR, TCPR, TRPR, TBLPR = q("w:pPr"), q("w:rPr"), q("w:tcPr"), q("w:trPr"), q("w:tblPr")
SDT, SDTPR, SDTCONTENT, CUSTOMXML = q("w:sdt"), q("w:sdtPr"), q("w:sdtContent"), q("w:customXml")
ALT, CHOICE = q("mc:AlternateContent"), q("mc:Choice")
LRPB, FLDCHAR, INSTR, FLDSIMPLE = q("w:lastRenderedPageBreak"), q("w:fldChar"), q("w:instrText"), q("w:fldSimple")
TAB, PTAB, BR, CR, SYM = q("w:tab"), q("w:ptab"), q("w:br"), q("w:cr"), q("w:sym")
NBH, SOFTH = q("w:noBreakHyphen"), q("w:softHyphen")
DRAWING, PICT, OBJECT = q("w:drawing"), q("w:pict"), q("w:object")
FNREF, ENREF, FNMARK, ENMARK = q("w:footnoteReference"), q("w:endnoteReference"), q("w:footnoteRef"), q("w:endnoteRef")
OMATH, OMATHPARA, MT = q("m:oMath"), q("m:oMathPara"), q("m:t")
W14_CHECKBOX, W14_CHECKED = q("w14:checkbox"), q("w14:checked")
RUN_WRAPPERS = {q("w:hyperlink"), q("w:ins"), q("w:moveTo"), q("w:smartTag"), CUSTOMXML, q("w:dir"), q("w:bdo")}
PAGE_FIELDS = {"PAGE", "NUMPAGES", "SECTIONPAGES"}

# ----------------------------------------------------------------------------------------------- small helpers
_UNIT_TWIPS = {"pt": 20.0, "in": 1440.0, "cm": 566.929, "mm": 56.6929, "pc": 240.0, "pi": 240.0}


def _tw(value, default: float = 0.0) -> float:
    """An OOXML length (twips, or a number with a unit) in points."""
    if value is None:
        return default
    m = re.fullmatch(r"(-?[\d.]+)\s*([a-z]*)", str(value).strip())
    if not m:
        return default
    num, unit = float(m.group(1)), m.group(2)
    return (num * _UNIT_TWIPS[unit] if unit in _UNIT_TWIPS else num) / 20.0


def _num(value, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _local(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _val(el, attr: str = "w:val"):
    return None if el is None else el.get(q(attr))


def _find(el, path: str):
    for part in path.split("/"):
        if el is None:
            return None
        el = el.find(q(part))
    return el


def _true(v) -> bool:
    """OOXML on/off value; an absent value means on."""
    return v is None or str(v).lower() not in ("0", "false", "off", "none")


def _flag(el) -> bool:
    return el is not None and _true(_val(el))


def _on(props: dict, name: str) -> bool:
    a = props.get(name)
    return a is not None and _true(a.get("val"))


# ----------------------------------------------------------------------------------------------- properties
def _props(pr) -> dict:
    """Flatten a w:pPr / w:rPr / w:tblPr / w:tcPr element into {name: {attribute: value}}."""
    out: dict = {}
    if pr is None:
        return out
    for ch in pr:
        name = _local(ch.tag)
        if not name or name in ("rPr", "sectPr", "pPrChange", "rPrChange", "tblPrChange", "tcPrChange", "trPrChange"):
            continue
        if name == "numPr":
            attrs = {_local(s.tag): _val(s) for s in ch}
        elif name == "tabs":
            attrs = {"stops": [(_val(t), _tw(t.get(q("w:pos")))) for t in ch if _local(t.tag) == "tab"]}
        elif name in ("tblCellMar", "tcMar"):
            attrs = {_local(s.tag): _tw(s.get(q("w:w"))) for s in ch}
        elif name == "pBdr":   # paragraph borders: {side: points taken (border width + space)}
            attrs = {_local(s.tag): _num(s.get(q("w:sz")), 4) / 8.0 + _num(s.get(q("w:space")), 0)
                     for s in ch if _val(s) not in (None, "nil", "none")}
        else:
            attrs = {_local(k): v for k, v in ch.attrib.items()}
        out[name] = attrs
    return out


def _merge(base: dict, over: dict) -> dict:
    if not over:
        return base
    res = dict(base)
    for k, v in over.items():
        old = res.get(k)
        if old is None:
            res[k] = v
        elif k == "tabs":
            clear = {pos for kind, pos in v["stops"] if kind == "clear"}
            res[k] = {"stops": [s for s in old["stops"] if s[1] not in clear] + [s for s in v["stops"] if s[0] != "clear"]}
        elif k == "ind":
            m = dict(old)
            if "firstLine" in v:
                m.pop("hanging", None)
            if "hanging" in v:
                m.pop("firstLine", None)
            m.update(v)
            res[k] = m
        elif k == "rFonts":
            m = dict(old)
            for plain, theme in (("ascii", "asciiTheme"), ("hAnsi", "hAnsiTheme")):
                if plain in v and theme not in v:
                    m.pop(theme, None)
            m.update(v)
            res[k] = m
        elif k in ("spacing", "numPr", "tblCellMar", "tcMar"):
            res[k] = {**old, **v}
        else:
            res[k] = v
    return res


class _Styles:
    def __init__(self, doc):
        root = doc.styles.element
        self.by_id: dict = {}
        self.default: dict = {}
        for s in root.findall(q("w:style")):
            sid = s.get(q("w:styleId"))
            self.by_id[sid] = s
            if s.get(q("w:default")) is not None and _true(s.get(q("w:default"))):
                self.default[s.get(q("w:type"))] = sid
        dd = root.find(q("w:docDefaults"))
        self.doc_r = _props(_find(dd, "w:rPrDefault/w:rPr"))
        self.doc_p = _props(_find(dd, "w:pPrDefault/w:pPr"))
        self._cache: dict = {}

    def chain(self, sid) -> list:
        out, seen = [], set()
        while sid and sid in self.by_id and sid not in seen:
            seen.add(sid)
            s = self.by_id[sid]
            out.append(s)
            sid = _val(_find(s, "w:basedOn"))
        return out[::-1]

    def layer(self, sid, kind: str) -> dict:
        key = (sid, kind)
        if key not in self._cache:
            merged: dict = {}
            for s in self.chain(sid):
                merged = _merge(merged, _props(_find(s, "w:" + kind)))
            self._cache[key] = merged
        return self._cache[key]

    def names(self, sid) -> tuple:
        return tuple((_val(_find(s, "w:name")) or s.get(q("w:styleId")) or "").lower() for s in self.chain(sid))


# ----------------------------------------------------------------------------------------------- numbering
_ROMAN = [(1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
          (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")]
_BULLETS = {"": "•", "": "▪", "": "❖", "": "➢", "": "✓", "": "■",
            "": "□", "": "➔", "": "•", "•": "•"}


def _fmt_num(n: int, fmt: str) -> str:
    if fmt in ("lowerRoman", "upperRoman") and n > 0:
        s = ""
        for v, r in _ROMAN:
            while n >= v:
                s, n = s + r, n - v
        return s if fmt == "lowerRoman" else s.upper()
    if fmt in ("lowerLetter", "upperLetter") and n > 0:
        s = chr(ord("a") + (n - 1) % 26) * ((n - 1) // 26 + 1)
        return s if fmt == "lowerLetter" else s.upper()
    if fmt == "decimalZero":
        return f"{n:02d}"
    if fmt == "none":
        return ""
    return str(n)


def _bullet(text: str) -> str:
    return "".join(_BULLETS.get(c, "•" if 0xF000 <= ord(c) <= 0xF0FF else c) for c in text)


class _Numbering:
    def __init__(self, doc, styles: _Styles):
        self.styles = styles
        self.abstract: dict = {}
        self.nums: dict = {}
        self.cnt: dict = {}
        self.seen: set = set()
        try:
            root = doc.part.numbering_part.element
        except Exception:  # no numbering part
            return
        for an in root.findall(q("w:abstractNum")):
            levels = {_num(lv.get(q("w:ilvl"))): self._lvl(lv) for lv in an.findall(q("w:lvl"))}
            self.abstract[an.get(q("w:abstractNumId"))] = (levels, _val(_find(an, "w:numStyleLink")))
        for n in root.findall(q("w:num")):
            starts, levels = {}, {}
            for o in n.findall(q("w:lvlOverride")):
                il = _num(o.get(q("w:ilvl")))
                so = o.find(q("w:startOverride"))
                if so is not None:
                    starts[il] = _num(_val(so), 1)
                lv = o.find(q("w:lvl"))
                if lv is not None:
                    levels[il] = self._lvl(lv)
            self.nums[n.get(q("w:numId"))] = (_val(_find(n, "w:abstractNumId")), starts, levels)

    @staticmethod
    def _lvl(lv) -> dict:
        start = lv.find(q("w:start"))
        return {"start": _num(_val(start), 1) if start is not None else 1,
                "fmt": _val(_find(lv, "w:numFmt")) or "decimal",
                "text": _val(_find(lv, "w:lvlText")) or "",
                "suff": _val(_find(lv, "w:suff")) or "tab",
                "restart": _val(_find(lv, "w:lvlRestart")),
                "lgl": lv.find(q("w:isLgl")) is not None,
                "ppr": _props(lv.find(PPR)), "rpr": _props(lv.find(RPR))}

    def _levels(self, nid):
        if nid not in self.nums:
            return None, {}
        aid, _, over = self.nums[nid]
        levels, link = self.abstract.get(aid, ({}, None))
        if link and not levels:
            snid = (self.styles.layer(link, "pPr").get("numPr") or {}).get("numId")
            if snid and snid != nid and snid in self.nums:
                aid = self.nums[snid][0]
                levels = self.abstract.get(aid, ({}, None))[0]
        return aid, {**levels, **over}

    def next_label(self, nid, ilvl: int):
        aid, levels = self._levels(nid)
        if not levels or ilvl not in levels:
            return None
        cnt = self.cnt.setdefault(aid, [None] * 10)
        if nid not in self.seen:
            self.seen.add(nid)
            for il, st in self.nums[nid][1].items():
                if 0 <= il < 10:
                    cnt[il] = st - 1
        lv = levels[ilvl]
        cnt[ilvl] = lv["start"] if cnt[ilvl] is None else cnt[ilvl] + 1
        for d in range(ilvl + 1, 10):
            r = (levels.get(d) or {}).get("restart")
            if r is None or (r != "0" and ilvl < _num(r)):
                cnt[d] = None

        def rep(m):
            k = int(m.group(1)) - 1
            other = levels.get(k) or {}
            v = cnt[k] if cnt[k] is not None else other.get("start", 1)
            return _fmt_num(v, "decimal" if lv["lgl"] else other.get("fmt", "decimal"))

        if lv["fmt"] == "bullet":
            text = _bullet(lv["text"])
        elif lv["fmt"] == "none":
            text = ""
        else:
            text = re.sub(r"%(\d)", rep, lv["text"])
        return text, lv


# ----------------------------------------------------------------------------------------------- document model
class _Tok:
    """One inline item: c char, sp space, tab, br, pb page break, cb column break, rpb Word's rendered page break,
    img inline drawing, flt floating drawing, chk checkbox, fld PAGE/NUMPAGES field, fnref note reference."""
    __slots__ = ("k", "ch", "font", "data")

    def __init__(self, k, ch="", font=None, data=None):
        self.k, self.ch, self.font, self.data = k, ch, font, data


@dataclass
class _Img:
    w: float
    h: float
    inline: bool
    blob: Optional[bytes] = None
    story: Optional[list] = None
    pos: Any = None
    insets: tuple = (7.2, 3.6, 7.2, 3.6)
    figure: bool = True


@dataclass
class _Para:
    toks: list
    props: dict
    names: tuple
    mark_font: _Font
    label: Optional[str] = None
    label_font: Optional[_Font] = None
    suff: str = "tab"
    bullet: bool = False
    group: Optional[int] = None      # run of stacked form-field lines that Textract reads as one block
    form: bool = False               # that run holds a blank to fill in ("____"): LAYOUT_KEY_VALUE
    form_cell: bool = False          # paragraph inside a signature/form table
    sect: Any = None
    caption: Optional[str] = None
    placed: list = field(default_factory=list)

    def text(self) -> str:
        return "".join(t.ch for t in self.toks if t.k in ("c", "sp"))


@dataclass
class _TCell:
    span: int
    vmerge: Optional[str]
    valign: str
    content: list
    mar: dict
    shaded: bool
    width: Optional[float] = None      # the cell's own width (w:tcW in twips), in points


@dataclass
class _TRow:
    cells: list
    header: bool
    before: int
    after: int
    height: Optional[tuple]


@dataclass
class _Table:
    grid: list
    rows: list
    structured: bool
    jc: str
    ind: float
    width: Optional[tuple]
    first_row_styled: bool
    form: bool = False               # a signature/form table (cells hold "____" blanks)
    border: float = 0.0
    title: Optional[_Para] = None
    footer: Optional[_Para] = None


@dataclass
class _Sect:
    page_w: float = 612.0
    page_h: float = 792.0
    m_top: float = 72.0
    m_bottom: float = 72.0
    m_left: float = 72.0
    m_right: float = 72.0
    header: float = 36.0
    footer: float = 36.0
    start: str = "nextPage"
    title_pg: bool = False
    hdr: dict = field(default_factory=dict)
    ftr: dict = field(default_factory=dict)
    pg_start: Optional[int] = None
    pg_fmt: str = "decimal"
    cols: int = 1
    col_space: float = 36.0


def _sect(el) -> _Sect:
    s = _Sect()
    if el is None:
        return s
    sz = el.find(q("w:pgSz"))
    if sz is not None:
        s.page_w = _tw(sz.get(q("w:w")), 612.0) or 612.0
        s.page_h = _tw(sz.get(q("w:h")), 792.0) or 792.0
    mar = el.find(q("w:pgMar"))
    if mar is not None:
        g = lambda a, d: abs(_tw(mar.get(q("w:" + a)), d))
        s.m_top, s.m_bottom = g("top", 72.0), g("bottom", 72.0)
        s.m_left, s.m_right = g("left", 72.0) + g("gutter", 0.0), g("right", 72.0)
        s.header, s.footer = g("header", 36.0), g("footer", 36.0)
    s.start = _val(el.find(q("w:type"))) or "nextPage"
    s.title_pg = _flag(el.find(q("w:titlePg")))
    for tag, d in (("w:headerReference", s.hdr), ("w:footerReference", s.ftr)):
        for ref in el.findall(q(tag)):
            d[ref.get(q("w:type")) or "default"] = ref.get(q("r:id"))
    pg = el.find(q("w:pgNumType"))
    if pg is not None:
        if pg.get(q("w:start")) is not None:
            s.pg_start = _num(pg.get(q("w:start")), 1)
        s.pg_fmt = pg.get(q("w:fmt")) or "decimal"
    cols = el.find(q("w:cols"))
    if cols is not None:
        s.cols = max(1, _num(cols.get(q("w:num")), 1))
        s.col_space = _tw(cols.get(q("w:space")), 36.0)
    return s


def _blocks(container):
    """w:p and w:tbl of a story in order, looking through content controls and custom XML."""
    if container is None:
        return
    for el in container:
        tag = el.tag
        if tag == P or tag == TBL:
            yield el
        elif tag == SDT:
            yield from _blocks(el.find(SDTCONTENT))
        elif tag == CUSTOMXML:
            yield from _blocks(el)
        elif tag == ALT:
            yield from _blocks(el.find(CHOICE))


def _children(el, tag):
    if el is None:
        return
    for ch in el:
        if ch.tag == tag:
            yield ch
        elif ch.tag in (SDT, CUSTOMXML):
            yield from _children(ch.find(SDTCONTENT) if ch.tag == SDT else ch, tag)


def _borders_on(el) -> bool:
    return el is not None and any(_val(b) not in (None, "nil", "none") for b in el)


def _border_w(tpr, style_tprs) -> float:
    """Width in points of the horizontal border between rows (w:sz is in eighths of a point); Word adds it to
    every row (measured: 13.44 pt row for a 12.89 pt Cambria line with Table Grid's 0.5 pt borders)."""
    for pr in [tpr] + list(reversed(style_tprs)):
        b = _find(pr, "w:tblBorders")
        if b is None:
            continue
        for name in ("insideH", "bottom", "top"):
            e = b.find(q("w:" + name))
            if e is not None and _val(e) not in (None, "nil", "none"):
                return _num(e.get(q("w:sz")), 4) / 8.0
    return 0.5


def _css(style: str) -> dict:
    out = {}
    for part in style.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _css_len(v) -> float:
    m = re.fullmatch(r"(-?[\d.]+)\s*([a-z%]*)", (v or "").strip())
    if not m:
        return 0.0
    n, unit = float(m.group(1)), m.group(2)
    return n * {"pt": 1.0, "in": 72.0, "cm": 28.3465, "mm": 2.83465, "px": 0.75, "emu": 1 / 12700}.get(unit, 1.0)


def _theme_fonts(doc) -> dict:
    for rel in doc.part.rels.values():
        if not rel.is_external and rel.reltype.endswith("/theme"):
            try:
                root = etree.fromstring(rel.target_part.blob)
            except Exception:
                return {}
            out = {}
            for key, tag in (("major", "a:majorFont"), ("minor", "a:minorFont")):
                latin = root.find(".//" + q(tag) + "/" + q("a:latin"))
                if latin is not None and latin.get("typeface"):
                    out[key] = latin.get("typeface")
            return out
    return {}


def _note_parts(doc, rel_suffix: str, tag: str) -> dict:
    for rel in doc.part.rels.values():
        if not rel.is_external and rel.reltype.endswith("/" + rel_suffix):
            part = rel.target_part
            root = part.element if hasattr(part, "element") else etree.fromstring(part.blob)
            return {n.get(q("w:id")): (n, part) for n in root.findall(q("w:" + tag))
                    if n.get(q("w:type")) in (None, "normal")}
    return {}


def _field_name(instr: str) -> str:
    parts = (instr or "").strip().split()
    return parts[0].upper() if parts else ""


_CHECK_GLYPHS = {"☐": False, "☑": True, "☒": True}
_CHECK_SYMS = {0xF0A8: False, 0xF06F: False, 0xF0FE: True, 0xF078: True, 0xF0FD: True}


class _Reader:
    """Reads stories (body, cells, headers, notes, text boxes) into _Para / _Table items."""

    def __init__(self, doc, ocr_images):
        self.doc = doc
        self.styles = _Styles(doc)
        self.numbering = _Numbering(doc, self.styles)
        self.theme = _theme_fonts(doc)
        st = doc.settings.element
        self.default_tab = _tw(_val(_find(st, "w:defaultTabStop")), 36.0) or 36.0
        self.even_odd = _flag(_find(st, "w:evenAndOddHeaders"))
        self.note_fmt = {"fn": _val(_find(st, "w:footnotePr/w:numFmt")) or "decimal",
                         "en": _val(_find(st, "w:endnotePr/w:numFmt")) or "lowerRoman"}
        self.notes = {"fn": _note_parts(doc, "footnotes", "footnote"), "en": _note_parts(doc, "endnotes", "endnote")}
        self.note_num: dict = {"fn": {}, "en": {}}
        self.cur_note = ""
        self.part = doc.part
        self.fields: list = []
        self._group_ids = itertools.count(1)
        self.ocr_images = ocr_images
        cm = next((c.get(q("w:val")) for c in st.iter(q("w:compatSetting")) if c.get(q("w:name")) == "compatibilityMode"), None)
        self.compat = _num(cm, 12)   # [MS-DOCX]: 12 when absent; python-docx's template says 14, Word 2013+ writes 15
        self._fonts: dict = {}
        normal = self.styles.layer(self.styles.default.get("paragraph"), "rPr")
        self.body_size = self.font(_merge(self.styles.doc_r, normal)).size

    # -- fonts
    def font(self, props: dict) -> _Font:
        rf = props.get("rFonts") or {}
        key = ((props.get("sz") or {}).get("val"), tuple(sorted(rf.items())), _on(props, "b"), _on(props, "i"),
               _on(props, "caps") or _on(props, "smallCaps"), _on(props, "vanish"),
               (props.get("vertAlign") or {}).get("val"))
        f = self._fonts.get(key)
        if f is None:
            size = _num(key[0], 20) / 2.0 or 10.0
            if key[6] in ("superscript", "subscript"):
                size *= 0.65
            fam = None
            for attr in ("asciiTheme", "hAnsiTheme"):
                if rf.get(attr):
                    fam = self.theme.get("major" if rf[attr].startswith("major") else "minor")
                    if fam:
                        break
            fam = fam or rf.get("ascii") or rf.get("hAnsi") or self.theme.get("minor") or "Calibri"
            f = self._fonts[key] = _Font(size, fam, key[2], key[3], key[4], key[5])
        return f

    # -- stories
    def read_story(self, container, table_style=None) -> list:
        items: list = []
        for el in _blocks(container):
            items.append(self.read_para(el, table_style) if el.tag == P else self.read_table(el))
        for i, it in enumerate(items):
            if isinstance(it, _Table):
                prev = items[i - 1] if i > 0 else None
                nxt = items[i + 1] if i + 1 < len(items) else None
                # Real Textract on 18 tables: TABLE_TITLE is the caption directly above, else the nearest heading
                # above with at most one text paragraph between (15/18 with this rule, 8/18 with captions only);
                # TABLE_FOOTER is a "Source:"/"Note:" paragraph directly below (14/18); a caption below is neither.
                if isinstance(prev, _Para) and prev.caption is None and _is_caption(prev, "title"):
                    it.title, prev.caption = prev, "title"
                else:
                    between = 0
                    for back in range(i - 1, -1, -1):
                        cand = items[back]
                        if not isinstance(cand, _Para):
                            break
                        if not cand.text().strip():
                            continue
                        if _heading_like(cand):
                            if cand.caption is None:
                                it.title = cand
                            break
                        between += 1
                        if between > 1:
                            break
                if isinstance(nxt, _Para) and nxt.caption is None and _is_caption(nxt, "footer"):
                    it.footer, nxt.caption = nxt, "footer"
        self._mark_label_runs(items)
        return items

    def _mark_label_runs(self, items: list):
        """Real Textract reads stacked form-field lines ("Start Date: April 1, 2025" with a bold label of at most three
        words, or a "____" blank) as ONE block: LAYOUT_KEY_VALUE when the run holds a blank to fill in, else one
        LAYOUT_TEXT (all 11 paragraph pairs real Textract joined are such lines; 5 of 5 pairs with longer or plain
        labels stayed separate)."""
        run: list = []

        def close():
            blank = any(_BLANK.search(p.text()) for p in run)
            if len(run) >= 2 or blank:
                gid = next(self._group_ids)
                for p in run:
                    p.group, p.form = gid, blank
            run.clear()

        for it in items:
            if isinstance(it, _Para) and it.text().strip() and not it.label and _form_line(it):
                run.append(it)
            else:
                close()
        close()

    def read_part_story(self, part, element) -> list:
        saved, self.part, self.fields = self.part, part, []
        try:
            return self.read_story(element)
        finally:
            self.part = saved

    def read_note(self, kind: str, nid) -> list:
        entry = self.notes[kind].get(nid)
        if entry is None:
            return []
        self.cur_note = _fmt_num(self.note_num[kind][nid], self.note_fmt[kind])
        return self.read_part_story(entry[1], entry[0])

    def read_para(self, p, table_style=None) -> _Para:
        ppr = p.find(PPR)
        direct = _props(ppr)
        sid = (direct.get("pStyle") or {}).get("val") or self.styles.default.get("paragraph")
        base_p = self.styles.doc_p
        rbase = self.styles.doc_r
        if table_style:
            base_p = _merge(base_p, self.styles.layer(table_style, "pPr"))
            rbase = _merge(rbase, self.styles.layer(table_style, "rPr"))
        base_p = _merge(base_p, self.styles.layer(sid, "pPr"))
        rbase = _merge(rbase, self.styles.layer(sid, "rPr"))
        mark = _merge(rbase, _props(_find(ppr, "w:rPr")))
        para = _Para([], _merge(base_p, direct), self.styles.names(sid), self.font(mark))
        num = para.props.get("numPr") or {}
        nid = num.get("numId")
        if nid and nid != "0":
            res = self.numbering.next_label(nid, _num(num.get("ilvl"), 0))
            if res is not None:
                text, lvl = res
                # indentation of the numbering level beats the style; direct formatting beats both
                para.props = _merge(_merge(base_p, lvl["ppr"]), direct)
                para.label = text
                para.label_font = self.font(_merge(mark, lvl["rpr"]))
                para.suff = lvl["suff"]
                para.bullet = lvl["fmt"] == "bullet"
        para.sect = _find(ppr, "w:sectPr")
        self._runs(p, para.toks, rbase)
        return para

    def read_table(self, tbl) -> _Table:
        tpr = tbl.find(TBLPR)
        direct = _props(tpr)
        tsid = (direct.get("tblStyle") or {}).get("val") or self.styles.default.get("table")
        props = _merge(self.styles.layer(tsid, "tblPr"), direct)
        grid = [_tw(g.get(q("w:w"))) for g in tbl.findall(q("w:tblGrid") + "/" + q("w:gridCol"))]
        cm = props.get("tblCellMar") or {}
        mar = {"left": cm.get("left", cm.get("start", 5.4)), "right": cm.get("right", cm.get("end", 5.4)),
               "top": cm.get("top", 0.0), "bottom": cm.get("bottom", 0.0)}
        structured = (_borders_on(_find(tpr, "w:tblBorders"))
                      or any(_borders_on(_find(s, "w:tblPr/w:tblBorders")) for s in self.styles.chain(tsid))
                      or any(_borders_on(b) for b in tbl.iter(q("w:tcBorders"))))
        look = _find(tpr, "w:tblLook")
        first_row = False
        if look is not None:
            if look.get(q("w:firstRow")) is not None:
                first_row = _true(look.get(q("w:firstRow")))
            else:
                try:
                    first_row = bool(int(look.get(q("w:val")) or "0", 16) & 0x20)
                except ValueError:
                    first_row = False
        styled = first_row and any(
            sp.get(q("w:type")) == "firstRow"
            and (_find(sp, "w:rPr/w:b") is not None or _find(sp, "w:tcPr/w:shd") is not None)
            for s in self.styles.chain(tsid) for sp in s.findall(q("w:tblStylePr")))
        tw = props.get("tblW") or {}
        width = (tw.get("type"), tw.get("w")) if tw.get("type") in ("pct", "dxa") else None
        rows = []
        for tr in _children(tbl, TR):
            trpr = tr.find(TRPR)
            th = _find(trpr, "w:trHeight")
            height = (_tw(th.get(q("w:val"))), th.get(q("w:hRule")) or "atLeast") if th is not None else None
            cells = []
            for tc in _children(tr, TC):
                tcpr = tc.find(TCPR)
                vm = _find(tcpr, "w:vMerge")
                shd = _find(tcpr, "w:shd")
                fill = shd.get(q("w:fill")) if shd is not None else None
                cmar = dict(mar)
                tm = _props(tcpr).get("tcMar") or {}
                for k, alt in (("left", "start"), ("right", "end"), ("top", "top"), ("bottom", "bottom")):
                    if k in tm or alt in tm:
                        cmar[k] = tm.get(k, tm.get(alt))
                tcw = _find(tcpr, "w:tcW")
                cell_w = _tw(tcw.get(q("w:w"))) if tcw is not None and (tcw.get(q("w:type")) or "dxa") == "dxa" else 0.0
                cells.append(_TCell(max(1, _num(_val(_find(tcpr, "w:gridSpan")), 1)),
                                    None if vm is None else (_val(vm) or "continue"),
                                    _val(_find(tcpr, "w:vAlign")) or "top",
                                    self.read_story(tc, tsid), cmar,
                                    (fill or "auto").lower() not in ("auto", "ffffff"), cell_w or None))
            rows.append(_TRow(cells, _flag(_find(trpr, "w:tblHeader")), _num(_val(_find(trpr, "w:gridBefore"))),
                              _num(_val(_find(trpr, "w:gridAfter"))), height))
        cell_paras = [p for row in rows for c in row.cells for p in c.content if isinstance(p, _Para)]
        # a signature table has two columns; with three or more labelled columns it is an ordinary table (2 of 2)
        form = any(_BLANK.search(p.text()) for p in cell_paras) and len(grid) <= 2
        if form:
            # a signature table: real Textract lays it out as section headers plus one key/value block, not a table
            for p in cell_paras:
                p.form_cell = True
        return _Table(grid, rows, structured, (props.get("jc") or {}).get("val", "left"),
                      _tw((props.get("tblInd") or {}).get("w")), width, styled, form=form,
                      border=_border_w(tpr, [_find(s, "w:tblPr") for s in self.styles.chain(tsid)]) if structured else 0.0)

    # -- runs
    def _suppressed(self, skip_last=False) -> bool:
        fs = self.fields[:-1] if skip_last else self.fields
        return any(f["code"] or f["replaced"] for f in fs)

    def _runs(self, el, out: list, rbase: dict):
        for ch in el:
            tag = ch.tag
            if tag == R:
                self._run(ch, out, rbase)
            elif tag in RUN_WRAPPERS:
                self._runs(ch, out, rbase)
            elif tag == SDT:
                pr = ch.find(SDTPR)
                cb = pr.find(W14_CHECKBOX) if pr is not None else None
                if cb is not None:
                    if not self._suppressed():
                        c = cb.find(W14_CHECKED)
                        on = c is not None and _true(c.get(q("w14:val")))
                        out.append(_Tok("chk", font=self._checkbox_font(ch, cb, on, rbase), data=on))
                    continue
                content = ch.find(SDTCONTENT)
                if content is not None:
                    self._runs(content, out, rbase)
            elif tag == FLDSIMPLE:
                name = _field_name(ch.get(q("w:instr")))
                if name in PAGE_FIELDS:
                    if not self._suppressed():
                        out.append(_Tok("fld", font=self.font(rbase), data=name))
                else:
                    self._runs(ch, out, rbase)
            elif tag == ALT:
                choice = ch.find(CHOICE)
                if choice is not None:
                    self._runs(choice, out, rbase)
            elif tag in (OMATH, OMATHPARA):
                if not self._suppressed():
                    font = self.font(rbase)
                    for t in ch.iter(MT):
                        self._text(t.text or "", font, out)

    def _run_props(self, r, rbase: dict) -> dict:
        direct = _props(r.find(RPR))
        props = rbase
        cs = (direct.get("rStyle") or {}).get("val")
        if cs:
            props = _merge(props, self.styles.layer(cs, "rPr"))
        if direct:
            props = _merge(props, direct)
        return props

    def _run(self, r, out: list, rbase: dict):
        self._run_items(r, out, self.font(self._run_props(r, rbase)))

    def _checkbox_font(self, sdt, cb, on: bool, rbase: dict) -> _Font:
        """A content-control checkbox prints in the typeface of its checked/unchecked state (MS Gothic by default,
        as in Word's PDF) at the size of the run it shows."""
        content = sdt.find(SDTCONTENT)
        r = next(content.iter(R), None) if content is not None else None
        props = self._run_props(r, rbase) if r is not None else rbase
        state = cb.find(q("w14:checkedState" if on else "w14:uncheckedState"))
        face = state.get(q("w14:font")) if state is not None else None
        return replace(self.font(props), family=face or "MS Gothic")

    def _run_items(self, items, out: list, font: _Font):
        for ch in items:
            tag = ch.tag
            if tag == FLDCHAR:
                self._fldchar(ch, out, font)
                continue
            if tag == INSTR:
                if self.fields:
                    self.fields[-1]["instr"] += ch.text or ""
                continue
            if tag == ALT:
                choice = ch.find(CHOICE)
                if choice is not None:
                    self._run_items(choice, out, font)
                continue
            if self._suppressed():
                continue
            if tag == LRPB:
                out.append(_Tok("rpb"))
                continue
            if font.hidden:
                continue
            if tag == T:
                self._text(ch.text or "", font, out)
            elif tag in (TAB, PTAB):
                out.append(_Tok("tab", font=font))
            elif tag == BR:
                typ = ch.get(q("w:type"))
                out.append(_Tok("pb" if typ == "page" else "cb" if typ == "column" else "br", font=font))
            elif tag == CR:
                out.append(_Tok("br", font=font))
            elif tag == NBH:
                out.append(_Tok("c", "-", font))
            elif tag == SYM:
                code = int(ch.get(q("w:char")) or "0", 16)
                if code in _CHECK_SYMS:
                    out.append(_Tok("chk", font=font, data=_CHECK_SYMS[code]))
                else:
                    self._text(_bullet(chr(code)), font, out)
            elif tag == DRAWING:
                self._drawing(ch, out, font)
            elif tag in (PICT, OBJECT):
                self._pict(ch, out, font)
            elif tag in (FNREF, ENREF):
                kind = "fn" if tag == FNREF else "en"
                nid = ch.get(q("w:id"))
                nums = self.note_num[kind]
                n = nums.setdefault(nid, len(nums) + 1)
                out.append(_Tok("fnref", data=(kind, nid)))
                self._text(_fmt_num(n, self.note_fmt[kind]), font, out)
                out.append(_Tok("wb"))
            elif tag in (FNMARK, ENMARK):
                self._text(self.cur_note, font, out)

    def _text(self, s: str, font: _Font, out: list):
        if font.caps:
            s = s.upper()
        for c in s:
            if c in "     　":
                out.append(_Tok("sp", " ", font))
            elif c == "\t":
                out.append(_Tok("tab", font=font))
            elif c in _CHECK_GLYPHS:
                out.append(_Tok("chk", font=font, data=_CHECK_GLYPHS[c]))
            elif c in "­​":
                continue
            else:
                out.append(_Tok("c", c, font))

    def _fldchar(self, el, out: list, font: _Font):
        typ = el.get(q("w:fldCharType"))
        if typ == "begin":
            chk = None
            cb = _find(el, "w:ffData/w:checkBox")
            if cb is not None:
                v = cb.find(q("w:checked"))
                if v is None:
                    v = cb.find(q("w:default"))
                chk = v is not None and _true(_val(v))
                if not self._suppressed():
                    out.append(_Tok("chk", font=font, data=chk))
            self.fields.append({"instr": "", "code": True, "replaced": chk is not None})
        elif typ == "separate" and self.fields:
            f = self.fields[-1]
            f["code"] = False
            if not f["replaced"] and _field_name(f["instr"]) in PAGE_FIELDS:
                if not self._suppressed(skip_last=True):
                    out.append(_Tok("fld", font=font, data=_field_name(f["instr"])))
                f["replaced"] = True
        elif typ == "end" and self.fields:
            f = self.fields.pop()
            if f["code"] and not f["replaced"] and _field_name(f["instr"]) in PAGE_FIELDS and not self._suppressed():
                out.append(_Tok("fld", font=font, data=_field_name(f["instr"])))

    # -- drawings
    def _drawing(self, d, out: list, font: _Font):
        for holder in d:
            kind = _local(holder.tag)
            if kind not in ("inline", "anchor"):
                continue
            pr = holder.find(q("wp:docPr"))
            if pr is not None and pr.get("hidden") in ("1", "true"):
                continue
            ext = holder.find(q("wp:extent"))
            w = _num(ext.get("cx")) / 12700.0 if ext is not None else 0.0
            h = _num(ext.get("cy")) / 12700.0 if ext is not None else 0.0
            gd = holder.find(".//" + q("a:graphicData"))
            uri = gd.get("uri", "") if gd is not None else ""
            blip = holder.find(".//" + q("a:blip"))
            img = self._shape(w, h, kind == "inline", blip.get(q("r:embed")) if blip is not None else None,
                              holder.findall(".//" + q("w:txbxContent")),
                              blip is not None or uri.endswith(("/chart", "/diagram", "/chartex")))
            if img is None:
                continue
            body = holder.find(".//" + q("wps:bodyPr"))
            if body is not None:
                e = lambda a, d: _num(body.get(a), d) / 12700.0
                img.insets = (e("lIns", 91440), e("tIns", 45720), e("rIns", 91440), e("bIns", 45720))
            if kind == "anchor":
                img.pos = _anchor_pos(holder)
            out.append(_Tok("img" if kind == "inline" else "flt", font=font, data=img))

    def _pict(self, pict, out: list, font: _Font):
        shape = next((el for el in pict.iter() if isinstance(el.tag, str) and el.tag.startswith("{%s}" % NS["v"])
                      and _local(el.tag) in ("shape", "rect", "roundrect", "oval")), None)
        if shape is None or shape.get(q("o:hr")) in ("t", "true"):
            return
        style = _css(shape.get("style", ""))
        imagedata = shape.find(".//" + q("v:imagedata"))
        img = self._shape(_css_len(style.get("width")), _css_len(style.get("height")),
                          style.get("position") != "absolute",
                          imagedata.get(q("r:id")) if imagedata is not None else None,
                          shape.findall(".//" + q("w:txbxContent")), imagedata is not None)
        if img is None:
            return
        if not img.inline:
            img.pos = (("column", "offset", _css_len(style.get("margin-left"))),
                       ("paragraph", "offset", _css_len(style.get("margin-top"))))
        out.append(_Tok("img" if img.inline else "flt", font=font, data=img))

    def _shape(self, w, h, inline, rid, txbx_list, is_figure):
        story = []
        if txbx_list:
            saved, self.fields = self.fields, []
            try:
                for txbx in txbx_list:
                    story.extend(self.read_story(txbx))
            finally:
                self.fields = saved
        if not is_figure and not story:
            return None
        blob = None
        if rid and self.ocr_images is not None:
            try:
                blob = self.part.related_parts[rid].blob
            except (KeyError, AttributeError):
                blob = None
        return _Img(w, h, inline, blob, story or None, None, (7.2, 3.6, 7.2, 3.6), is_figure)


def _anchor_pos(a):
    def one(p, default_rel):
        if p is None:
            return (default_rel, "offset", 0.0)
        rel = p.get("relativeFrom", default_rel)
        off, al = p.find(q("wp:posOffset")), p.find(q("wp:align"))
        if off is not None:
            return (rel, "offset", _num(off.text) / 12700.0)
        return (rel, "align", (al.text or "").strip() if al is not None else "left")

    return one(a.find(q("wp:positionH")), "column"), one(a.find(q("wp:positionV")), "paragraph")


_BLANK = re.compile(r"_{3,}")     # a fill-in blank; signature tables print "____" (4), as in the PDF format
_FIELD_LABEL = re.compile(r"^\s*([^:\n]{1,40}?)\s*:")


def _form_line(para: _Para) -> bool:
    """A form-field line: holds a "____" blank, or starts with a bold label of at most three words ending in ":"."""
    text = para.text()
    if _BLANK.search(text):
        return True
    m = _FIELD_LABEL.match(text)
    if not m or len(m.group(1).split()) > 3:
        return False
    toks = [t for t in para.toks if t.k in ("c", "sp")]
    label = [t for t in toks[:len(m.group(0))] if t.k == "c"]
    value = [t for t in toks[len(m.group(0)):] if t.k == "c"]
    # bold label, plain value ("Section 1: Employee Identification", bold throughout, is a heading)
    return bool(label) and all(t.font.bold for t in label) and bool(value) and not all(t.font.bold for t in value)


def _is_caption(para: _Para, where: str) -> bool:
    text = para.text().strip()
    if not text or len(text) > 200:
        return False
    cap = "caption" in para.names
    table_n = bool(re.match(r"(?i)^(table|tab\.)\s*[\dIVX]+", text))
    if where == "title":
        return table_n or (cap and not re.match(r"(?i)^fig", text))
    return bool(re.match(r"(?i)^(sources?|notes?)\s*:", text))


def _heading_like(para: _Para) -> bool:
    """A heading by style, outline level, or a short one-line bold paragraph."""
    names = para.names
    if "title" in names or "subtitle" in names or any(_HEADING.fullmatch(n) for n in names):
        return True
    if _num((para.props.get("outlineLvl") or {}).get("val"), 9) < 9:
        return True
    text = para.text().strip()
    fonts = [t.font for t in para.toks if t.k == "c"]
    return bool(fonts) and len(text.split()) <= 12 and text[-1:] not in ".:;," and all(f.bold for f in fonts)


_HEADING = re.compile(r"heading [1-9]")
