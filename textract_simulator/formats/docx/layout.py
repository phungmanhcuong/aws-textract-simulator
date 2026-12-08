"""Lay a .docx out into pages the way Word does: line breaking, pagination, tables, headers, notes."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Callable, Optional

from ...core.fonts import _TEXT_ASCENT, _char_w, _checkbox, _ink, _line_h
from ...core.model import TableInfo, _CellOut, _LineOut, _Page, _Rec, _SelOut, _TableOut, _union, _WordOut
from ...core.ocr import reading_kind
from .reader import _HEADING, _fmt_num, _Img, _num, _on, _Para, _Reader, _Table, _TCell, _Tok, _true, _tw


# ----------------------------------------------------------------------------------------------- line breaking
def _all_bold(o) -> bool:
    fonts = [t.font for e in o.cell.content if isinstance(e, _Para) for t in e.toks if t.k == "c"]
    return bool(fonts) and all(f.bold for f in fonts)


class _LineBox:
    __slots__ = ("items", "h", "base", "rpb", "hard", "col", "fns", "floats", "brk_after")

    def __init__(self, rpb=False, hard=False, col=False):
        self.items: list = []   # [kind, x, w, size_or_h, payload, font]  kind: w word, img, chk
        self.h = self.base = 0.0
        self.rpb, self.hard, self.col = rpb, hard, col
        self.brk_after = False
        self.fns: list = []
        self.floats: list = []


_JC = {"start": "left", "end": "right", "both": "justify", "distribute": "justify", "lowKashida": "justify",
       "mediumKashida": "justify", "highKashida": "justify", "thaiDistribute": "justify"}


class _Wrap:
    """Greedy line breaking of one paragraph within a given width; x positions are relative to the text area."""

    def __init__(self, para: _Para, width: float, default_tab: float, field_value: Callable):
        self.para, self.field_value, self.default_tab = para, field_value, default_tab
        ind = para.props.get("ind") or {}
        self.left = _tw(ind.get("left", ind.get("start")))
        right = _tw(ind.get("right", ind.get("end")))
        self.first = _tw(ind.get("firstLine")) - _tw(ind.get("hanging"))
        self.limit = max(width - right, self.left + 18.0)
        self.jc = _JC.get((para.props.get("jc") or {}).get("val", "left"), (para.props.get("jc") or {}).get("val", "left"))
        self.stops = sorted((pos, kind) for kind, pos in (para.props.get("tabs") or {}).get("stops", [])
                            if kind not in ("clear", "bar"))
        self.lines: list = []
        self._start(first=True)

    def _start(self, first=False, **flags):
        self.cur = _LineBox(**flags)
        self.x = self.left + (self.first if first else 0.0)
        self.line_x0 = self.x
        self.pending = 0.0
        self.seg = None
        self.is_first = first

    def _end(self, hard_end=False):
        self._close_seg()
        items = self.cur.items
        if items and self.jc in ("center", "right", "justify"):
            used_end = items[-1][1] + items[-1][2]
            free = self.limit - used_end
            if free > 0:
                if self.jc == "center":
                    for it in items:
                        it[1] += free / 2
                elif self.jc == "right":
                    for it in items:
                        it[1] += free
                elif not hard_end and len(items) > 1:
                    for k, it in enumerate(items):
                        it[1] += free * k / (len(items) - 1)
        self.lines.append(self.cur)

    def _break(self, **flags):
        self._end()
        self._start(**flags)

    def _next_tab(self):
        x = self.x + self.pending
        cands = [(pos, kind) for pos, kind in self.stops if pos > x + 0.01]
        if self.is_first and self.first < 0 and x < self.left - 0.01:
            cands.append((self.left, "left"))
        if cands:
            return min(cands)
        return (math.floor(x / self.default_tab + 1e-6) + 1) * self.default_tab, "left"

    def _close_seg(self):
        if not self.seg:
            return
        i, kind, pos, x0 = self.seg
        self.seg = None
        items = self.cur.items[i:]
        if not items:
            return
        start, end = items[0][1], items[-1][1] + items[-1][2]
        target = pos - (end - start) / 2 if kind == "center" else pos - (end - start)
        shift = max(target, x0) - start
        for it in items:
            it[1] += shift
        self.x = end + shift

    def _place(self, kind, w, size, payload, font):
        if self.cur.items and self.x + self.pending + w > self.limit + 0.01:
            self._break()
        x = self.x + self.pending
        self.cur.items.append([kind, x, w, size, payload, font])
        self.x, self.pending = x + w, 0.0

    def word(self, toks, kind=None):
        """Place one word. Real Textract output on Word PDFs (27 pages): a lone "|" is not a WORD and splits the
        LINE (8/8); runs of underscores are not WORDs (8/8); em/en dashes are read as "-" (40/40)."""
        text = "".join(t.ch for t in toks)
        w = sum(_char_w(t.ch, t.font) for t in toks)
        size = max(t.font.size for t in toks)
        if kind is None and self.cur.items and self.x + self.pending + w > self.limit + 0.01:
            # Word breaks a line after a hyphen inside a word; Textract then reads two WORDs ("climate-" "controlled")
            acc, cut = self.x + self.pending, None
            for i, t in enumerate(toks[:-1]):
                acc += _char_w(t.ch, t.font)
                if t.ch in "-\u2010" and acc <= self.limit + 0.01:
                    cut = i
            if cut is not None:
                self.word(toks[:cut + 1])
                self.word(toks[cut + 1:])
                return
        if kind is None:
            kind, text = reading_kind(text)
        self._place(kind, w, size, text, toks[0].font)

    def tab(self):
        self._close_seg()
        pos, kind = self._next_tab()
        if pos > self.limit + 0.01:
            if self.cur.items:
                self._break()
            return
        x0 = self.x + self.pending
        self.x, self.pending = max(pos, x0), 0.0
        if kind in ("right", "end", "center", "decimal"):
            self.x = x0
            self.seg = (len(self.cur.items), kind, pos, x0)

    def run(self) -> list:
        para = self.para
        if para.label:
            lf = para.label_font or para.mark_font
            for k, part in enumerate(para.label.split(" ")):
                if k:
                    self.pending += _char_w(" ", lf)
                if part:
                    # bullet glyphs take their place on the line but are not WORDs in real Textract output (19/19);
                    # number labels ("1.", "4.") are
                    self.word([_Tok("c", c, lf) for c in part], kind="blank" if para.bullet else None)
            if para.suff == "tab":
                self.tab()
            elif para.suff == "space":
                self.pending += _char_w(" ", lf)
        buf: list = []
        for tok in para.toks:
            k = tok.k
            if k == "c":
                buf.append(tok)
                continue
            if k == "fld":
                buf.extend(_Tok("c", c, tok.font) for c in self.field_value(tok.data))
                continue
            if k == "fnref":
                # the note number is its own WORD in real Textract output ("cycle." "1")
                if buf:
                    self.word(buf)
                    buf = []
                self.cur.fns.append(tok.data)
                continue
            if buf:
                self.word(buf)
                buf = []
            if k == "wb":
                continue
            if k == "sp":
                self.pending += _char_w(" ", tok.font)
            elif k == "tab":
                self.tab()
            elif k == "br":
                self._end(hard_end=True)
                self._start()
            elif k in ("pb", "cb"):
                self._end(hard_end=True)
                self._start(hard=k == "pb", col=k == "cb")
            elif k == "rpb":
                if self.cur.items:
                    self._break(rpb=True)
                else:
                    self.cur.rpb = True
            elif k == "img":
                img = tok.data
                self._place("img", img.w, img.h, img, tok.font)
            elif k == "chk":
                # advance of the checkbox glyph in Word's PDF: 0.861 em (Segoe UI Symbol), 1.0 em (MS Gothic); the
                # space after it is the document's own
                s = tok.font.size if tok.font else 10.0
                self._place("chk", _checkbox(tok.font)[0] * s, 0.8 * s, tok.data, tok.font)
            elif k == "flt":
                self.cur.floats.append((tok.data, self.x + self.pending))
        if buf:
            self.word(buf)
        self._end(hard_end=True)
        last = self.lines[-1]
        if len(self.lines) > 1 and last.hard and not last.items and not last.floats and not last.fns:
            self.lines.pop()
            self.lines[-1].brk_after = True
        self._heights()
        return self.lines

    def _heights(self):
        sp = self.para.props.get("spacing") or {}
        rule, val = sp.get("lineRule") or "auto", sp.get("line")
        for ln in self.lines:
            # bullet glyphs, separators and underscores are not WORDs but still set the line height
            fonts = [it[5] for it in ln.items if it[0] in ("w", "blank", "sep") and it[5] is not None] or [self.para.mark_font]
            nat = max(_line_h(f) for f in fonts)
            # a checkbox glyph's symbol font is taller: largest ascent + largest descent of the line's fonts
            chk = [it[5] for it in ln.items if it[0] == "chk" and it[5] is not None]
            if chk:
                asc = max([_TEXT_ASCENT * f.size for f in fonts] + [_checkbox(g)[5] * g.size for g in chk])
                desc = max([_line_h(f) - _TEXT_ASCENT * f.size for f in fonts] + [_checkbox(g)[6] * g.size for g in chk])
                nat = max(nat, asc + desc)
            size = max(f.size for f in fonts)
            img = max((it[3] for it in ln.items if it[0] == "img"), default=0.0)
            if rule == "exact" and val:
                h = _tw(val)
            elif rule == "atLeast" and val:
                h = max(nat, img + 0.25 * size, _tw(val))
            else:
                mult = _num(val, 240) / 240.0 if val else 1.0
                # an inline picture is not stretched by "multiple" line spacing (real Textract / Word PDF: text after
                # a 108 pt picture sat 16 pt higher than with the multiplied height)
                h = max(nat * mult, img + 0.25 * size)
                # "multiple" spacing adds its extra space below the text: the baseline stays at the single-line
                # position (baseline error vs Word's PDF on 2,533 words: 0.70 pt mean, against 1.36 pt with it above)
                ln.h, ln.base = h, max(nat, img + 0.25 * size) - 0.22 * size
                continue
            ln.h, ln.base = h, h - 0.22 * size


def _para_box(para: _Para, width: float, default_tab: float, field_value: Callable):
    lines = _Wrap(para, width, default_tab, field_value).run()
    bdr = para.props.get("pBdr") or {}
    if lines and (bdr.get("top") or bdr.get("bottom")):
        # a top/bottom paragraph border takes its width plus its w:space (points) inside the paragraph
        # (Title style: 4 pt + 1 pt below the text, seen as a 5-6 pt shift in Word's PDF)
        top, bottom = bdr.get("top", 0.0), bdr.get("bottom", 0.0)
        lines[0].h += top
        lines[0].base += top
        lines[-1].h += bottom
    sp = para.props.get("spacing") or {}
    auto = lambda k: sp.get(k) is not None and _true(sp.get(k))
    before = 14.0 if auto("beforeAutospacing") else _tw(sp.get("before"))
    after = 14.0 if auto("afterAutospacing") else _tw(sp.get("after"))
    return lines, before, after


# ----------------------------------------------------------------------------------------------- page layout
_GAP = 1.8          # a gap wider than this many font sizes starts a new LINE (Textract splits separated text)
_ASC, _DESC = 0.75, 0.20


@dataclass
class _Origin:
    r: int
    c: int
    rs: int
    cs: int
    cell: _TCell
    entries: list = field(default_factory=list)
    content_h: float = 0.0
    rpb: bool = False


@dataclass
class _TMeas:
    widths: list
    xs: list
    origins: list
    row_h: list
    row_rpb: list
    x_off: float

    @property
    def height(self):
        return sum(self.row_h)
_PAGE_NO = re.compile(r"(?i)^\W*(page\s*)?([0-9]+|[ivxlcdm]+)(\s*(of|/)\s*[0-9]+)?\W*$")
_PARTY = re.compile(r"(?:\b(inc|corp|corporation|llc|l\.l\.c|ltd|limited|plc|gmbh|co|company|lp|llp)\b\.?)|(?:\([^)]+\)\s*$)", re.I)


class _Layout:
    def __init__(self, rd: _Reader, sections: list, rendered: bool, hf: Optional[list] = None):
        self.rd, self.sections, self.rendered, self.hf = rd, sections, rendered, hf
        self.hf_h: dict = {}
        self.body_bottom: dict = {}
        self.si, self.sect = 0, sections[0]
        self.pages: list = []
        self.collectors: list = []
        self.fields_now: Optional[dict] = None
        self.prev: Optional[_Para] = None
        self.title_used = False
        self.body_texts = 0
        self.table_infos: dict = {}
        self.region_gap = None
        self.col = 0
        self._new_page(sections[0].pg_start or 1, first=True)

    # -- geometry
    @property
    def ncols(self):
        return max(1, self.sect.cols)

    def col_w(self):
        s = self.sect
        return max((self.page.pw - s.m_left - s.m_right - (self.ncols - 1) * s.col_space) / self.ncols, 36.0)

    def col_x(self):
        return self.sect.m_left + self.col * (self.col_w() + self.sect.col_space)

    def fits(self, h):
        return self.fits_at(self.y, h)

    def fits_at(self, y, h):
        # without Word's saved page breaks, a line or row must end within the body (no tolerance: with 0.5 pt a 37th
        # s2 row that Word moved to page 2 stayed on page 1, and box agreement with real Textract was lower)
        slack = self.sect.m_bottom * 0.75 if self.rendered else 0.0
        return y + h <= self.body_bottom[self.page.idx] - self.page.fn_h + slack

    def _hf_type(self, pg) -> str:
        s = pg.sect
        return "first" if (pg.first and s.title_pg) else "even" if (self.rd.even_odd and pg.number % 2 == 0) else "default"

    def _hf_heights(self, pg) -> tuple:
        """Heights of the page's header and footer stories (measured once per section and page type)."""
        k = (pg.si, self._hf_type(pg))
        if k not in self.hf_h:
            hs = []
            for kind in ("header", "footer"):
                part = self.hf[pg.si][kind].get(k[1]) if self.hf and pg.si < len(self.hf) else None
                width = pg.pw - pg.sect.m_left - pg.sect.m_right
                hs.append(self.measure_story(self.rd.read_part_story(part, part.element), width)[1] if part else 0.0)
            self.hf_h[k] = tuple(hs)
        return self.hf_h[k]

    def reserve_note(self, kind, nid):
        """Footnotes take space at the bottom of the page of their reference (plus one separator line)."""
        page = self.page
        if kind != "fn" or (kind, nid) in page.fn_seen:
            return
        width = page.pw - self.sect.m_left - self.sect.m_right
        h = self.measure_story(self.rd.read_note(kind, nid), width)[1]
        if not page.fn_seen:
            h += _line_h(self.rd.font(self.rd.styles.doc_r))
        page.fn_seen.add((kind, nid))
        page.fn_h += h

    def _new_page(self, number=None, first=False):
        if number is None:
            number = self.pages[-1].number + 1 if self.pages else 1
        self.page = _Page(len(self.pages), self.sect, number, self.si, first)
        self.pages.append(self.page)
        self.col = 0
        # a header or footer taller than its margin moves the body: Word's PDF of a probe started the body where a
        # 4-line (8-line) header ended, 89.8 (143.6) pt instead of the 72 pt margin, and ended it above a footer's
        # top (45 and 37 lines a page instead of 48)
        s = self.sect
        head_h, foot_h = self._hf_heights(self.page)
        self.body_bottom[self.page.idx] = min(self.page.ph - s.m_bottom, self.page.ph - s.footer - foot_h)
        self.region_top = self.y = max(s.m_top, s.header + head_h)
        self.at_top, self.pending_after = True, 0.0

    def brk(self, kind):
        if kind != "hard" and self.ncols > 1 and self.col < self.ncols - 1:
            self.col += 1
            self.y, self.at_top, self.pending_after = self.region_top, True, 0.0
            return
        if kind == "rendered" and self.at_top:
            return
        self._new_page()

    def next_section(self):
        if self.si + 1 >= len(self.sections):
            return
        self.si += 1
        self.sect = new = self.sections[self.si]
        if new.start == "continuous":
            # at a continuous section break Word adds the previous space after AND the next space before (measured:
            # taking only the larger moved the newsletter's columns 10 pt too high)
            self.col = 0
            self.region_top = self.y = self.y + self.pending_after
            self.pending_after = 0.0
            return
        if new.start in ("evenPage", "oddPage"):
            nxt = new.pg_start or self.page.number + 1
            if (nxt % 2 == 1) != (new.start == "oddPage"):
                self._new_page()
        self._new_page(new.pg_start, first=True)

    def field_value(self, name):
        if self.fields_now is not None:
            return self.fields_now.get(name, "")
        if name == "PAGE":
            return _fmt_num(self.page.number, self.page.sect.pg_fmt)
        return str(len(self.pages))

    # -- body flow
    def run(self, items: list):
        for i, it in enumerate(items):
            if isinstance(it, _Para):
                nxt_sect = self.sections[self.si + 1] if it.sect is not None and self.si + 1 < len(self.sections) else None
                empty = not any(t.k in ("c", "img", "flt", "chk", "fld") for t in it.toks)
                if not (empty and nxt_sect is not None and nxt_sect.start == "continuous"):
                    # an empty paragraph that only carries a continuous section break takes no height in Word
                    # (newsletter: text after the break sat 26 pt higher in Word's PDF than with a line for it)
                    self.place_para(it, items[i + 1] if i + 1 < len(items) else None)
                if it.sect is not None:
                    self.next_section()
            else:
                self.place_table(it)

    def _spacing(self, para, before):
        prev = self.prev
        if prev is not None and prev.names[-1:] == para.names[-1:]:
            if _on(para.props, "contextualSpacing"):
                before = 0.0
            if _on(prev.props, "contextualSpacing"):
                self.pending_after = 0.0
        return before

    def place_para(self, para: _Para, nxt=None):
        lines, before, after = _para_box(para, self.col_w(), self.rd.default_tab, self.field_value)
        before = self._spacing(para, before)
        if _on(para.props, "pageBreakBefore") and not self.at_top:
            self.brk("hard")
        # Word uses the larger of the previous paragraph's space after and this one's space before, not the sum
        # (probe_spacing.py: 12 of 12 pairs in compatibilityMode 14 and 15 within 0.24 pt of the max)
        gap = 0.0 if (self.at_top and not self.page.first) else max(self.pending_after, before)
        if (not self.rendered and nxt is not None and not self.at_top and _on(para.props, "keepNext")
                and not self.fits(gap + sum(l.h for l in lines) + self._first_h(nxt))):
            self.brk("overflow")
            gap = 0.0
        self.y += gap
        split_at = self._widow_split(para, lines)
        placed: list = []
        for i, ln in enumerate(lines):
            if ln.hard:
                self.brk("hard")
            elif ln.col:
                self.brk("column")
            elif ln.rpb:
                self.brk("rendered")
            if not self.at_top and (i == split_at or not self.fits(ln.h)):
                self.brk("overflow")
            placed.append((self.page, self.put_line(ln, self.col_x(), self.y, "body")))
            self.y += ln.h
            self.at_top = False
        self.pending_after = after
        if lines and lines[-1].brk_after:
            # a paragraph that ends in a page break: Word starts the next paragraph on the new page, with no
            # line for the empty rest of this one (measured with Word's PDF export)
            self.brk("hard")
        self.prev = para
        self.add_recs(para, placed, "body", sum(1 for l in lines if any(i[0] == "w" for i in l.items)))

    def _widow_split(self, para: _Para, lines: list):
        """Widow/orphan control (estimated pages only, when the paragraph sets it): the index of the line that
        must start the next page, or None. A paragraph never leaves one line alone at the bottom or top."""
        wc = para.props.get("widowControl")
        # ISO/IEC 29500 17.3.1.44: if never specified in the style hierarchy, widow control applies
        if self.rendered or (wc is not None and not _true(wc.get("val"))) or len(lines) < 2 or self.at_top:
            return None
        if any(l.hard or l.col or l.rpb for l in lines):
            return None
        y, k = self.y, 0
        for ln in lines:
            if not self.fits_at(y, ln.h):
                break
            y += ln.h
            k += 1
        n = len(lines)
        if k == 0 or k == n:
            return None
        if k == 1:
            return 0
        if n - k == 1:
            return k - 1 if k - 1 >= 2 else 0
        return None

    def _first_h(self, item) -> float:
        """Height of the first line of the next item (keep-with-next)."""
        if isinstance(item, _Para):
            lines, before, _ = _para_box(item, self.col_w(), self.rd.default_tab, self.field_value)
            return before + (lines[0].h if lines else 0.0)
        tm = self.measure_table(item, self.col_w())
        n_head = 0
        while n_head < len(item.rows) - 1 and item.rows[n_head].header:
            n_head += 1
        return sum(tm.row_h[:n_head + 1]) if tm.row_h else 0.0

    def put_line(self, ln: _LineBox, x0: float, y0: float, zone: str, cell: Optional[_CellOut] = None) -> list:
        page = self.page
        base = y0 + ln.base
        segs: list = []
        marks: list = []
        last_end, last_size = None, 0.0
        for kind, x, w, h, payload, font in ln.items:
            ax = x0 + x
            if kind == "blank" and font is not None:
                if set(payload) <= {"_"}:
                    # the stroke of a "____" run: real key/value blocks end 0.31-0.33 em below its baseline
                    marks.append((ax, base + 0.2 * font.size, w, 0.12 * font.size))
                else:
                    up, down = _ink("x", font)          # a bullet sits within the x-height
                    marks.append((ax, base - up, w, up + down))
            if kind == "w":
                up, down = _ink(payload, font) if font is not None else (_ASC * h, _DESC * h)
                wo = _WordOut(payload, ax, base - _ASC * h, w, (_ASC + _DESC) * h, ink=(base - up, up + down))
                if last_end is None or ax - last_end > _GAP * max(h, last_size):
                    segs.append([])
                segs[-1].append(wo)
                last_end, last_size = ax + w, h
                if cell is not None:
                    cell.words.append(wo)
            elif kind == "sep":
                last_end = None          # a "|" separator starts a new LINE
            elif kind == "img":
                self.figure(payload, ax, base - h, w, h, zone, in_table=cell is not None)
            elif kind == "chk":
                s = font.size if font is not None else h / 0.8
                _, bearing, top, bw, bh, _, _ = _checkbox(font)
                sel = _SelOut(ax + bearing * s, base - top * s, bw * s, bh * s, payload)
                (cell.sels if cell is not None else page.sels).append(sel)
        page.fn_ids.extend(ln.fns)
        if zone == "body" and self.fields_now is None:
            for kind, nid in ln.fns:
                self.reserve_note(kind, nid)
        outs = [_LineOut(s) for s in segs]
        for m in marks:
            # to the nearest LINE of this row (a label's "____" follows it; a bullet leads the text)
            gaps = [max(0.0, o.box()[0] - (m[0] + m[2]), m[0] - (o.box()[0] + o.box()[2])) for o in outs]
            if outs:
                outs[gaps.index(min(gaps))].marks.append(m)
        page.lines[zone].extend(outs)
        for c in self.collectors:
            c.extend(outs)
        for img, xr in ln.floats:
            self.float(img, x0 + xr, y0, zone, cell)
        return outs

    def add_recs(self, para: _Para, placed: list, zone: str, nvis: int):
        """One layout region per paragraph and page; a single visual row split into several LINEs (tab or wide
        gap separated) gives one region per LINE, as Textract does for separated text."""
        by_page: list = []
        for page, outs in placed:
            if by_page and by_page[-1][0] is page:
                by_page[-1][1].extend(outs)
            else:
                by_page.append((page, list(outs)))
        para.placed.extend(by_page)
        role = self.role(para, nvis, zone)
        if zone == "body" and by_page and any(outs for _, outs in by_page):
            # with no Title style in the document, real Textract calls the first heading-like line of page 1
            # LAYOUT_TITLE (5/5 documents); body text before it rules this out
            if role == "SECTION_HEADER" and not self.rd.has_title and not self.title_used and self.page.idx == 0 \
                    and self.body_texts == 0:
                role = "TITLE"
            if role in ("SECTION_HEADER", "TITLE"):
                self.title_used = True
            elif role == "TEXT":
                self.body_texts += 1
        for page, outs in by_page:
            if not outs:
                continue
            same_row = len(outs) > 1 and len({round(o.box()[1]) for o in outs}) == 1
            for g in ([[o] for o in outs] if same_row else [outs]):
                kind = role
                if zone in ("head", "foot"):
                    text = " ".join(w.text for l in g for w in l.words)
                    kind = "PAGE_NUMBER" if _PAGE_NO.match(text) else ("HEADER" if zone == "head" else "FOOTER")
                page.recs[zone].append(_Rec(kind, g, group=para.group))

    def role(self, para: _Para, nvis: int, zone: str) -> str:
        if zone in ("head", "foot"):
            return "HEADER" if zone == "head" else "FOOTER"
        names = para.names
        if "title" in names:
            return "TITLE"
        if "subtitle" in names or any(_HEADING.fullmatch(n) for n in names):
            return "SECTION_HEADER"
        if _num((para.props.get("outlineLvl") or {}).get("val"), 9) < 9:
            return "SECTION_HEADER"
        if para.label:
            return "LIST_ITEM"
        if para.form_cell:
            # signature/form tables: a bold company name ("Meridian Cloud Systems, Inc. (Provider)") is a section
            # header (2 of 2); role and field labels ("Applicant Signature", "Landlord: ...") are part of the one
            # key/value block (7 of 7)
            text = para.text().strip()
            fonts = [t.font for t in para.toks if t.k == "c"]
            if fonts and all(f.bold for f in fonts) and len(text.split()) <= 12 and text[-1:] not in ".:;," \
                    and ":" not in text and _PARTY.search(text):
                return "SECTION_HEADER"
            return "KEY_VALUE"
        if para.group is not None:
            return "KEY_VALUE" if para.form else "TEXT"
        if para.caption or "caption" in names:
            return "TEXT"          # captions are LAYOUT_TEXT in real output, even when bold and short
        text = para.text().strip()
        words = text.split()
        if nvis == 1 and 0 < len(words) <= 12 and text[-1:] not in ".:;,":
            fonts = [t.font for t in para.toks if t.k == "c"]
            if fonts and (all(f.bold for f in fonts) or min(f.size for f in fonts) >= 1.2 * self.rd.body_size):
                return "SECTION_HEADER"
        # "Label: value" paragraphs are LAYOUT_TEXT in real Textract output (6/6); no LAYOUT_KEY_VALUE for them
        return "TEXT"

    # -- figures, floats, text boxes
    def figure(self, img: _Img, x, y, w, h, zone, in_table=False):
        page = self.page
        if img.figure:
            lines = self._ocr(img.blob, x, y, w, h, zone) if (img.blob is not None and self.rd.ocr_images) else []
            if not in_table:
                page.recs[zone].append(_Rec("FIGURE", lines, (x, y, w, h)))
        if img.story:
            l, t, r, b = img.insets
            entries, _ = self.measure_story(img.story, max(w - l - r, 12.0))
            self.place_entries(entries, x + l, y + t, zone, recs=not in_table)

    def float(self, img: _Img, x_char, line_top, zone, cell):
        page, s = self.page, self.sect
        pw, ph = page.pw, page.ph
        (hrel, hmode, hval), (vrel, vmode, vval) = img.pos
        if hrel == "page":
            bx, bw = 0.0, pw
        elif hrel == "margin":
            bx, bw = s.m_left, pw - s.m_left - s.m_right
        elif hrel == "leftMargin":
            bx, bw = 0.0, s.m_left
        elif hrel == "rightMargin":
            bx, bw = pw - s.m_right, s.m_right
        elif hrel == "character":
            bx, bw = x_char, 0.0
        else:
            bx, bw = self.col_x(), self.col_w()
        if hmode == "offset":
            x = bx + hval
        else:
            x = {"center": bx + (bw - img.w) / 2, "right": bx + bw - img.w, "outside": bx + bw - img.w}.get(hval, bx)
        if vrel == "page":
            by, bh = 0.0, ph
        elif vrel == "margin":
            by, bh = s.m_top, ph - s.m_top - s.m_bottom
        elif vrel == "topMargin":
            by, bh = 0.0, s.m_top
        elif vrel == "bottomMargin":
            by, bh = ph - s.m_bottom, s.m_bottom
        else:
            by, bh = line_top, 0.0
        if vmode == "offset":
            y = by + vval
        else:
            y = {"center": by + (bh - img.h) / 2, "bottom": by + bh - img.h}.get(vval, by)
        self.figure(img, x, y, img.w, img.h, zone, in_table=cell is not None)

    def _ocr(self, blob, x, y, w, h, zone) -> list:
        resp = self.rd.ocr_images(blob) or {}
        by_id = {b["Id"]: b for b in resp.get("Blocks", [])}
        outs = []
        for b in resp.get("Blocks", []):
            if b.get("BlockType") != "LINE":
                continue
            words = []
            for rel in b.get("Relationships") or []:
                if rel.get("Type") != "CHILD":
                    continue
                for wid in rel["Ids"]:
                    wb = by_id.get(wid)
                    if wb and wb.get("BlockType") == "WORD":
                        bb = wb["Geometry"]["BoundingBox"]
                        words.append(_WordOut(wb.get("Text", ""), x + bb["Left"] * w, y + bb["Top"] * h,
                                              bb["Width"] * w, bb["Height"] * h))
            if words:
                outs.append(_LineOut(words))
        self.page.lines[zone].extend(outs)
        for c in self.collectors:
            c.extend(outs)
        return outs

    # -- stories placed at a fixed position (cells, headers, footers, notes, text boxes)
    def measure_story(self, items: list, width: float, cell: bool = False):
        entries, y, pending, prev = [], 0.0, 0.0, None
        for i, it in enumerate(items):
            if (cell and isinstance(it, _Para) and i == len(items) - 1 and i > 0 and isinstance(items[i - 1], _Table)
                    and not any(t.k in ("c", "img", "chk", "flt") for t in it.toks)):
                # the empty paragraph that must close a cell after a nested table takes no height in Word
                # (measured: 27.1 pt row = text line + nested row, no third line)
                continue
            if isinstance(it, _Para):
                lines, before, after = _para_box(it, width, self.rd.default_tab, self.field_value)
                if prev is not None and prev.names[-1:] == it.names[-1:]:
                    if _on(it.props, "contextualSpacing"):
                        before = 0.0
                    if _on(prev.props, "contextualSpacing"):
                        pending = 0.0
                y += max(pending, before)
                entries.append(("p", it, lines, y))
                y += sum(l.h for l in lines)
                pending, prev = after, it
            else:
                y += pending
                tm = self.measure_table(it, width, nested=cell)
                entries.append(("t", it, tm, y))
                y += tm.height
                pending, prev = 0.0, None
        return entries, y + pending

    def place_entries(self, entries, x, y, zone, cell: Optional[_CellOut] = None, recs=True):
        for kind, it, payload, dy in entries:
            if kind == "p":
                yy, placed = y + dy, []
                for ln in payload:
                    placed.extend(self.put_line(ln, x, yy, zone, cell))
                    yy += ln.h
                if recs:
                    self.add_recs(it, [(self.page, placed)], zone,
                                  sum(1 for l in payload if any(i[0] == "w" for i in l.items)))
                else:
                    it.placed.append((self.page, placed))
            else:
                rows, yy = [], y + dy
                for r, h in enumerate(payload.row_h):
                    rows.append((r, yy, False))
                    yy += h
                # Textract never nests tables: a table inside a cell gives its words to that cell
                self.emit_table(it, payload, rows, x + payload.x_off, zone, register=zone == "body" and cell is None,
                                rec=False, cell_recs=recs and zone != "body", owner=cell)

    # -- tables
    def measure_table(self, tbl: _Table, avail: float, nested: bool = False) -> _TMeas:
        ncols = max([len(tbl.grid)] + [r.before + sum(c.span for c in r.cells) + r.after for r in tbl.rows] + [1])
        widths = list(tbl.grid) + [0.0] * (ncols - len(tbl.grid))
        # Word sizes the columns from the cells' own widths (w:tcW) when w:tblGrid is clearly not their layout: in
        # Word's PDF of a probe (grid 3 x 150 pt, cells 75 / 150 / 225 pt) the columns started at +75.1 / +225.1 pt
        # (fixed layout) and +74.2 / +221.8 pt (autofit), not at the grid's +150 / +300 pt, although the cells were
        # wider than the text. The grid stays when it is Word's own fitted layout of the cells: within 2% of them (files
        # Word saved: grid 107.9 pt, cells 108 pt, its PDF 107.76 pt apart), or a table nested in a cell that the cells
        # do not fit (cells 2 x 72 pt in 133 pt, grid 2 x 66.3 pt)
        from_cells = [0.0] * ncols
        for row in tbl.rows:
            c = row.before
            for cell in row.cells:
                if cell.span == 1 and cell.width and c < ncols and not from_cells[c]:
                    from_cells[c] = cell.width
                c += cell.span
        if (all(from_cells) and (not nested or sum(from_cells) <= avail + 0.5)
                and any(abs(c - g) > 0.02 * c for c, g in zip(from_cells, widths))):
            widths = from_cells
        known = [w for w in widths if w > 0]
        if not known:
            widths = [avail / ncols] * ncols
        else:
            widths = [w if w > 0 else sum(known) / len(known) for w in widths]
        if tbl.width and tbl.width[0] == "pct":
            target = avail * _num(str(tbl.width[1]).rstrip("%"), 5000) / (5000 if "%" not in str(tbl.width[1]) else 100)
            widths = [w * target / sum(widths) for w in widths]
        xs = [0.0]
        for w in widths:
            xs.append(xs[-1] + w)
        origins, owner = [], [[None] * ncols for _ in tbl.rows]
        for r, row in enumerate(tbl.rows):
            c = row.before
            for cell in row.cells:
                span = min(cell.span, max(ncols - c, 1))
                if cell.vmerge == "continue" and r > 0 and c < ncols:
                    above = owner[r - 1][c]
                    if above is not None and above.c == c and above.cs == span:
                        above.rs += 1
                        for k in range(span):
                            owner[r][c + k] = above
                        c += span
                        continue
                o = _Origin(r, c, 1, span, cell)
                origins.append(o)
                for k in range(span):
                    if c + k < ncols:
                        owner[r][c + k] = o
                c += span
        for o in origins:
            m = o.cell.mar
            cw = xs[min(o.c + o.cs, ncols)] - xs[o.c] - m["left"] - m["right"]
            o.entries, h = self.measure_story(o.cell.content, max(cw, 6.0), cell=True)
            o.content_h = h + m["top"] + m["bottom"]
            o.rpb = any(ln.rpb for e in o.entries if e[0] == "p" for ln in e[2])
        row_h = [0.0] * len(tbl.rows)
        for o in origins:
            if o.rs == 1:
                row_h[o.r] = max(row_h[o.r], o.content_h)
        for r, row in enumerate(tbl.rows):
            if row.height and row.height[0] > 0:
                row_h[r] = row.height[0] if row.height[1] == "exact" else max(row_h[r], row.height[0])
            if row_h[r] <= 0:
                row_h[r] = _line_h(self.rd.font(self.rd.styles.doc_r))
            if not (row.height and row.height[1] == "exact"):
                row_h[r] += tbl.border
        for o in origins:
            if o.rs > 1:
                tot = sum(row_h[o.r:o.r + o.rs])
                if o.content_h > tot:
                    row_h[o.r + o.rs - 1] += o.content_h - tot
        row_rpb = [any(o.rpb for o in origins if o.r == r) for r in range(len(tbl.rows))]
        total = xs[-1]
        x_off = tbl.ind
        if self.rd.compat < 15 and tbl.rows and tbl.rows[0].cells:
            # before Word 2013 layout (compatibilityMode < 15) the table edge sits one cell margin left of the
            # text margin, so cell text lines up with body text (measured: 5.4 pt in Word's PDF of a mode-14 file)
            x_off -= tbl.rows[0].cells[0].mar["left"]
        if tbl.jc == "center":
            x_off = (avail - total) / 2
        elif tbl.jc in ("right", "end"):
            x_off = avail - total
        return _TMeas(widths, xs, origins, row_h, row_rpb, x_off)

    def place_table(self, tbl: _Table):
        self.y += 0.0 if self.at_top else self.pending_after
        self.pending_after, self.prev = 0.0, None
        tm = self.measure_table(tbl, self.col_w())
        nrows = len(tbl.rows)
        n_head = 0
        while n_head < nrows and tbl.rows[n_head].header:
            n_head += 1
        if n_head == nrows:
            n_head = 0
        if n_head and not self.rendered and not self.at_top and not self.fits(sum(tm.row_h[:n_head + 1])):
            # Word does not leave repeating header rows alone at the bottom of a page (meeting minutes: Word and
            # real Textract have the whole table on page 2)
            self.brk("overflow")
        frag: list = []
        first = True
        for r in range(nrows):
            h = tm.row_h[r]
            kind = None
            if self.rendered and tm.row_rpb[r] and (frag or not self.at_top):
                kind = "rendered"
            elif (frag or not self.at_top) and not self.fits(h):
                kind = "overflow"
            if kind:
                if frag:
                    self.emit_table(tbl, tm, frag, self.col_x() + tm.x_off, "body", first=first,
                                    rec=not tbl.form, cell_recs=tbl.form)
                    first, frag = False, []
                self.brk(kind)
                if n_head and r >= n_head:
                    for hr in range(n_head):
                        frag.append((hr, self.y, True))
                        self.y += tm.row_h[hr]
            frag.append((r, self.y, False))
            self.y += h
            self.at_top = False
        if frag:
            self.emit_table(tbl, tm, frag, self.col_x() + tm.x_off, "body", first=first, last=True,
                            rec=not tbl.form, cell_recs=tbl.form)

    def _info(self, tbl) -> TableInfo:
        """One TableInfo per source table, shared by its fragments (title/footer paragraphs are placed by then)."""
        info = self.table_infos.get(id(tbl))
        if info is None:
            info = self.table_infos[id(tbl)] = TableInfo(
                tbl.first_row_styled, False, tbl.title.placed if tbl.title is not None else None,
                tbl.footer.placed if tbl.footer is not None else None)
        return info

    def emit_table(self, tbl, tm: _TMeas, frag: list, x0: float, zone: str, first=True, last=False,
                   register=True, rec=True, cell_recs=False, owner: Optional[_CellOut] = None):
        cells = []
        collector: list = []
        self.collectors.append(collector)
        row0 = [o for o in tm.origins if o.r == 0 and any(isinstance(e, _Para) and e.text().strip()
                                                         for e in o.cell.content)]
        party_head = tbl.form and bool(row0) and all(
            _all_bold(o) and _PARTY.search(" ".join(e.text() for e in o.cell.content if isinstance(e, _Para)))
            for o in row0)
        try:
            for fi, (r, y, _rep) in enumerate(frag):
                for o in tm.origins:
                    if o.r == r:
                        content = True
                    elif fi == 0 and o.r < r < o.r + o.rs:
                        content = False
                    else:
                        continue
                    n = 0
                    while (fi + n < len(frag) and o.r <= frag[fi + n][0] < o.r + o.rs
                           and (n == 0 or frag[fi + n][0] == frag[fi + n - 1][0] + 1)):
                        n += 1
                    n = max(n, 1)
                    cx = x0 + tm.xs[o.c]
                    cw = tm.xs[min(o.c + o.cs, len(tm.xs) - 1)] - tm.xs[o.c]
                    ch = sum(tm.row_h[frag[j][0]] for j in range(fi, min(fi + n, len(frag))))
                    # a signature/form table has a column header row in real output only when Word repeats its first
                    # row as a header (1 of 1) or that row names the parties (company names, 1 of 1); in a two-column
                    # one a bold or shaded first row alone is not one (0 of 4)
                    plain = tbl.form and not party_head
                    cell = _CellOut(cx, y, cw, ch, fi, n, tbl.rows[r].header, o,
                                    bold=_all_bold(o) and not plain, shaded=o.cell.shaded and not plain)
                    cells.append(cell)
                    if content:
                        m = o.cell.mar
                        off = 0.0
                        if o.cell.valign == "center":
                            off = max(0.0, (ch - o.content_h) / 2)
                        elif o.cell.valign == "bottom":
                            off = max(0.0, ch - o.content_h)
                        self.place_entries(o.entries, cx + m["left"], y + m["top"] + off, zone,
                                           owner if owner is not None else cell, recs=cell_recs)
        finally:
            self.collectors.pop()
        last_r, last_y, _ = frag[-1]
        to = _TableOut(self._info(tbl), cells, [y for _, y, _ in frag] + [last_y + tm.row_h[last_r]], first, last, collector)
        if register:
            self.page.tables.append(to)
        if rec:
            box = _union((c.x, c.y, c.w, c.h) for c in cells)
            self.page.recs[zone].append(_Rec("TABLE", collector, box))
        return to

    # -- headers, footers, notes
    def decorate(self, hf: list):
        total = len(self.pages)
        per_section: dict = {}
        for pg in self.pages:
            per_section[pg.si] = per_section.get(pg.si, 0) + 1
        for pg in self.pages:
            self.page, self.sect, self.si, self.col = pg, pg.sect, pg.si, 0
            s = pg.sect
            self.fields_now = {"PAGE": _fmt_num(pg.number, s.pg_fmt), "NUMPAGES": str(total),
                               "SECTIONPAGES": str(per_section[pg.si])}
            typ = self._hf_type(pg)
            width = pg.pw - s.m_left - s.m_right
            for kind, zone in (("header", "head"), ("footer", "foot")):
                part = hf[pg.si][kind].get(typ)
                if part is None:
                    continue
                items = self.rd.read_part_story(part, part.element)
                entries, h = self.measure_story(items, width)
                y = s.header if kind == "header" else pg.ph - s.footer - h
                self.place_entries(entries, s.m_left, y, zone)
            ids = list(dict.fromkeys(i for i in pg.fn_ids if i[0] == "fn"))
            if ids:
                stories = [self.measure_story(self.rd.read_note("fn", nid), width) for _, nid in ids]
                y = self.body_bottom[pg.idx] - sum(h for _, h in stories)
                for entries, h in stories:
                    # footnotes at the page bottom are LAYOUT_FOOTER in real Textract output
                    self.place_entries(entries, s.m_left, y, "foot")
                    y += h
        self.fields_now = None

    def endnotes(self):
        for nid in list(self.rd.note_num["en"]):
            self.run(self.rd.read_note("en", nid))


def _header_footer_table(doc, sections: list) -> list:
    res, prev = [], {"header": {}, "footer": {}}
    rel_parts = doc.part.related_parts
    for s in sections:
        cur = {"header": dict(prev["header"]), "footer": dict(prev["footer"])}
        for kind, refs in (("header", s.hdr), ("footer", s.ftr)):
            for typ, rid in refs.items():
                part = rel_parts.get(rid) if hasattr(rel_parts, "get") else None
                if part is not None:
                    cur[kind][typ] = part
        res.append(cur)
        prev = cur
    return res
