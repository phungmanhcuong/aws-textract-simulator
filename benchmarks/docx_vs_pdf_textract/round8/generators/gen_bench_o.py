#!/usr/bin/env python3
"""Generate realistic business .docx test documents and synchronized ground truth JSON.

Usage:
    python gen_bench_o.py OUTPUT_DIR
"""

from __future__ import annotations

import argparse
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

CHECKBOX_UNCHECKED = "\u2610"
CHECKBOX_CHECKED = "\u2612"

TBL_PR_ORDER = [
    "tblStyle",
    "tblpPr",
    "tblOverlap",
    "bidiVisual",
    "tblStyleRowBandSize",
    "tblStyleColBandSize",
    "tblW",
    "jc",
    "tblCellSpacing",
    "tblInd",
    "tblBorders",
    "shd",
    "tblLayout",
    "tblCellMar",
    "tblLook",
]

TC_PR_ORDER = [
    "cnfStyle",
    "tcW",
    "gridSpan",
    "hMerge",
    "vMerge",
    "tcBorders",
    "shd",
    "noWrap",
    "tcMar",
    "textDirection",
    "tcFitText",
    "vAlign",
]

SECT_PR_ORDER = [
    "headerReference",
    "footerReference",
    "footnotePr",
    "endnotePr",
    "type",
    "pgSz",
    "pgMar",
    "paperSrc",
    "pgBorders",
    "lnNumType",
    "pgNumType",
    "cols",
    "formProt",
    "vAlign",
    "noEndnote",
    "titlePg",
    "textDirection",
    "bidi",
    "rtlGutter",
    "docGrid",
]


def _insert_in_schema_order(parent: Any, child: Any, order: list[str]) -> None:
    """Replace any existing sibling of the same tag and insert in OOXML schema order."""
    existing = parent.find(child.tag)
    if existing is not None:
        parent.remove(existing)

    local_name = child.tag.split("}")[-1]
    if local_name not in order:
        parent.append(child)
        return

    target_idx = order.index(local_name)
    for i, elem in enumerate(list(parent)):
        elem_local = elem.tag.split("}")[-1]
        if elem_local in order and order.index(elem_local) > target_idx:
            parent.insert(i, child)
            return
    parent.append(child)


def _set_style_font(
    style: Any,
    font_name: str,
    size_pt: float | None = None,
    bold: bool | None = None,
    italic: bool | None = None,
    color_rgb: tuple[int, int, int] | None = None,
) -> None:
    """Apply consistent font properties and rFonts mappings to a Word style."""
    style.font.name = font_name
    if size_pt is not None:
        style.font.size = Pt(size_pt)
    if bold is not None:
        style.font.bold = bold
    if italic is not None:
        style.font.italic = italic
    if color_rgb is not None:
        style.font.color.rgb = RGBColor(*color_rgb)

    rPr = style._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)
    rFonts.set(qn("w:cs"), font_name)


def _set_table_borders_none(table: Any) -> None:
    """Remove all table borders explicitly via w:tblBorders."""
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f"<w:tblBorders {W_NS}>"
        '<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        "</w:tblBorders>"
    )
    _insert_in_schema_order(tblPr, borders, TBL_PR_ORDER)


def _set_table_grid_borders(table: Any, color: str = "BFBFBF", sz: int = 4) -> None:
    """Apply clean subtle borders on top of Table Grid style."""
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f"<w:tblBorders {W_NS}>"
        f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        "</w:tblBorders>"
    )
    _insert_in_schema_order(tblPr, borders, TBL_PR_ORDER)


def _set_table_cell_margins(
    table: Any, top: int = 75, bottom: int = 75, left: int = 110, right: int = 110
) -> None:
    """Set uniform table cell padding in twips."""
    tblPr = table._tbl.tblPr
    cell_mar = parse_xml(
        f"<w:tblCellMar {W_NS}>"
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        "</w:tblCellMar>"
    )
    _insert_in_schema_order(tblPr, cell_mar, TBL_PR_ORDER)


def _set_table_widths(table: Any, col_widths_in: list[float]) -> list[int]:
    """Configure fixed table layout, total width, and tblGrid column widths in twips."""
    col_widths_dxa = [int(round(w * 1440)) for w in col_widths_in]
    total_dxa = sum(col_widths_dxa)

    tblPr = table._tbl.tblPr
    tblW = parse_xml(f'<w:tblW {W_NS} w:w="{total_dxa}" w:type="dxa"/>')
    _insert_in_schema_order(tblPr, tblW, TBL_PR_ORDER)

    tblLayout = parse_xml(f'<w:tblLayout {W_NS} w:type="fixed"/>')
    _insert_in_schema_order(tblPr, tblLayout, TBL_PR_ORDER)

    tblGrid = table._tbl.tblGrid
    if tblGrid is not None:
        for gc in list(tblGrid):
            tblGrid.remove(gc)
        for dxa in col_widths_dxa:
            gc = OxmlElement("w:gridCol")
            gc.set(qn("w:w"), str(dxa))
            tblGrid.append(gc)

    return col_widths_dxa


def _set_cell_width_dxa(cell: Any, dxa: int) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcW = parse_xml(f'<w:tcW {W_NS} w:w="{dxa}" w:type="dxa"/>')
    _insert_in_schema_order(tcPr, tcW, TC_PR_ORDER)


def _set_cell_shading(cell: Any, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd {W_NS} w:val="clear" w:color="auto" w:fill="{fill_hex}"/>')
    _insert_in_schema_order(tcPr, shd, TC_PR_ORDER)


def _set_cell_bottom_border(cell: Any, color: str = "2F5496", sz: int = 12) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f"<w:tcBorders {W_NS}>"
        '<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
        '<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        "</w:tcBorders>"
    )
    _insert_in_schema_order(tcPr, borders, TC_PR_ORDER)


def _set_paragraph_bottom_border(paragraph: Any, color: str = "2F5496", sz: int = 8) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    existing = pPr.find(qn("w:pBdr"))
    if existing is not None:
        pPr.remove(existing)
    pBdr = parse_xml(
        f"<w:pBdr {W_NS}>"
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="4" w:color="{color}"/>'
        "</w:pBdr>"
    )
    pPr.append(pBdr)


def _set_row_header(row: Any) -> None:
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn("w:tblHeader")) is None:
        trPr.append(OxmlElement("w:tblHeader"))


def _set_row_cant_split(row: Any) -> None:
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn("w:cantSplit")) is None:
        trPr.append(OxmlElement("w:cantSplit"))


def _set_section_columns(section: Any, num_cols: int, space_twips: int = 720) -> None:
    sectPr = section._sectPr
    cols = sectPr.find(qn("w:cols"))
    if cols is None:
        cols = parse_xml(
            f'<w:cols {W_NS} w:num="{num_cols}" w:space="{space_twips}" w:equalWidth="1"/>'
        )
        _insert_in_schema_order(sectPr, cols, SECT_PR_ORDER)
    else:
        cols.set(qn("w:num"), str(num_cols))
        cols.set(qn("w:space"), str(space_twips))
        cols.set(qn("w:equalWidth"), "1")


def _fmt_money(amount: Decimal, symbol: str = "$") -> str:
    quantized = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"{symbol}{quantized:,.2f}"


def _clean_cell_text(raw: str) -> str:
    """Strip checkbox glyphs from cell text per ground truth rules."""
    cleaned = raw.replace(CHECKBOX_UNCHECKED, "").replace(CHECKBOX_CHECKED, "")
    return " ".join(cleaned.split())


class DocBuilder:
    """Builds a .docx file and its exact ground truth JSON simultaneously from the same data."""

    def __init__(
        self,
        filename: str,
        font_name: str = "Calibri",
        body_size_pt: float = 10.5,
        margin_in: float = 0.8,
        page_width_in: float = 8.5,
        page_height_in: float = 11.0,
        accent_rgb: tuple[int, int, int] = (31, 78, 121),
    ) -> None:
        self.filename = filename
        self.font_name = font_name
        self.body_size_pt = body_size_pt
        self.margin_in = margin_in
        self.page_width_in = page_width_in
        self.page_height_in = page_height_in
        self.accent_rgb = accent_rgb
        self.doc = Document()
        self._numbered_list_used = False

        self.truth: dict[str, Any] = {
            "document": filename,
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
        }

        self._configure_page(self.doc.sections[0])
        self._configure_styles()

    def _configure_page(self, section: Any) -> None:
        section.page_width = Inches(self.page_width_in)
        section.page_height = Inches(self.page_height_in)
        section.top_margin = Inches(self.margin_in)
        section.bottom_margin = Inches(self.margin_in)
        section.left_margin = Inches(self.margin_in)
        section.right_margin = Inches(self.margin_in)

    def _configure_styles(self) -> None:
        _set_style_font(
            self.doc.styles["Normal"],
            self.font_name,
            size_pt=self.body_size_pt,
            color_rgb=(34, 34, 34),
        )
        normal_pf = self.doc.styles["Normal"].paragraph_format
        normal_pf.space_before = Pt(0)
        normal_pf.space_after = Pt(5)
        normal_pf.line_spacing = 1.15

        _set_style_font(
            self.doc.styles["Title"],
            self.font_name,
            size_pt=18,
            bold=True,
            color_rgb=self.accent_rgb,
        )
        title_pf = self.doc.styles["Title"].paragraph_format
        title_pf.space_before = Pt(0)
        title_pf.space_after = Pt(8)
        title_pf.keep_with_next = True

        _set_style_font(
            self.doc.styles["Heading 1"],
            self.font_name,
            size_pt=13,
            bold=True,
            color_rgb=self.accent_rgb,
        )
        h1_pf = self.doc.styles["Heading 1"].paragraph_format
        h1_pf.space_before = Pt(11)
        h1_pf.space_after = Pt(4)
        h1_pf.keep_with_next = True

        _set_style_font(
            self.doc.styles["Heading 2"],
            self.font_name,
            size_pt=11,
            bold=True,
            color_rgb=(47, 84, 150),
        )
        h2_pf = self.doc.styles["Heading 2"].paragraph_format
        h2_pf.space_before = Pt(8)
        h2_pf.space_after = Pt(3)
        h2_pf.keep_with_next = True

        _set_style_font(
            self.doc.styles["Caption"],
            self.font_name,
            size_pt=9.5,
            bold=False,
            italic=True,
            color_rgb=(68, 84, 106),
        )
        cap_pf = self.doc.styles["Caption"].paragraph_format
        cap_pf.space_before = Pt(6)
        cap_pf.space_after = Pt(3)
        cap_pf.keep_with_next = True

        for list_style_name in ("List Bullet", "List Bullet 2", "List Number"):
            _set_style_font(
                self.doc.styles[list_style_name],
                self.font_name,
                size_pt=self.body_size_pt,
                color_rgb=(34, 34, 34),
            )
            lpf = self.doc.styles[list_style_name].paragraph_format
            lpf.space_before = Pt(0)
            lpf.space_after = Pt(3)
            lpf.line_spacing = 1.15

    def add_title(self, text: str, space_before_pt: float = 0, space_after_pt: float = 8) -> Any:
        p = self.doc.add_paragraph(text, style="Title")
        p.paragraph_format.space_before = Pt(space_before_pt)
        p.paragraph_format.space_after = Pt(space_after_pt)
        self.truth["headings"].append({"text": text, "level": 0})
        return p

    def add_heading(self, text: str, level: int) -> Any:
        if level not in (1, 2):
            raise ValueError(f"Unsupported heading level: {level}")
        p = self.doc.add_paragraph(text, style=f"Heading {level}")
        self.truth["headings"].append({"text": text, "level": level})
        return p

    def add_section_label(self, text: str, space_before_pt: float = 8, space_after_pt: float = 4) -> Any:
        """Add a bold one-line section label paragraph (recorded as heading level 1)."""
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(space_before_pt)
        p.paragraph_format.space_after = Pt(space_after_pt)
        p.paragraph_format.keep_with_next = True
        run = p.add_run(text)
        run.bold = True
        run.font.name = self.font_name
        run.font.size = Pt(self.body_size_pt + 0.5)
        run.font.color.rgb = RGBColor(*self.accent_rgb)
        self.truth["headings"].append({"text": text, "level": 1})
        return p

    def add_paragraph(
        self,
        text: str = "",
        space_before_pt: float = 0,
        space_after_pt: float = 5,
        italic: bool = False,
        size_pt: float | None = None,
    ) -> Any:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(space_before_pt)
        p.paragraph_format.space_after = Pt(space_after_pt)
        if text:
            run = p.add_run(text)
            run.italic = italic
            if size_pt is not None:
                run.font.size = Pt(size_pt)
        return p

    def add_labeled_line(
        self,
        label: str,
        value: str,
        space_before_pt: float = 0,
        space_after_pt: float = 2,
    ) -> Any:
        """Add a paragraph starting with a bold label followed by normal text."""
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(space_before_pt)
        p.paragraph_format.space_after = Pt(space_after_pt)
        r_lbl = p.add_run(label)
        r_lbl.bold = True
        p.add_run(f" {value}")
        return p

    def add_letterhead(self, company: str, address: str, phone: str) -> Any:
        """Add a 3-line letterhead block in a single paragraph with soft line breaks."""
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(12)
        p.paragraph_format.line_spacing = 1.15

        r1 = p.add_run(company)
        r1.bold = True
        r1.font.size = Pt(13.5)
        r1.font.color.rgb = RGBColor(*self.accent_rgb)
        r1.add_break()

        r2 = p.add_run(address)
        r2.font.size = Pt(9.5)
        r2.font.color.rgb = RGBColor(80, 80, 80)
        r2.add_break()

        r3 = p.add_run(phone)
        r3.font.size = Pt(9.5)
        r3.font.color.rgb = RGBColor(80, 80, 80)

        _set_paragraph_bottom_border(p, color="2F5496", sz=8)
        return p

    def add_address_block(self, lines: list[str], space_after_pt: float = 10) -> Any:
        """Add a multi-line address block using soft line breaks."""
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after_pt)
        p.paragraph_format.line_spacing = 1.15
        for idx, line in enumerate(lines):
            r = p.add_run(line)
            if idx < len(lines) - 1:
                r.add_break()
        return p

    def add_checkbox_paragraph(self, text: str, checked: bool) -> Any:
        """Add a typed glyph checkbox paragraph (outside a table) and record truth."""
        glyph = CHECKBOX_CHECKED if checked else CHECKBOX_UNCHECKED
        p = self.doc.add_paragraph()
        p.paragraph_format.left_indent = Inches(0.15)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(3)
        p.add_run(f"{glyph} {text}")
        self.truth["checkboxes"].append(
            {"checked": bool(checked), "in_table": False, "kind": "glyph"}
        )
        return p

    def add_bullet_list(self, items: list[tuple[str, int]]) -> None:
        """Add a bulleted list (level 1 = List Bullet, level 2 = List Bullet 2)."""
        for text, level in items:
            style_name = "List Bullet" if level == 1 else "List Bullet 2"
            self.doc.add_paragraph(text, style=style_name)
            self.truth["list_items"].append({"text": text, "label": None})

    def add_numbered_list(self, items: list[str]) -> None:
        """Add a numbered list (List Number). At most one per document for clean 1..N numbering."""
        if self._numbered_list_used:
            raise RuntimeError("Only one List Number sequence per document is supported.")
        self._numbered_list_used = True
        for idx, text in enumerate(items, start=1):
            self.doc.add_paragraph(text, style="List Number")
            self.truth["list_items"].append({"text": text, "label": f"{idx}."})

    def start_two_column_section(self, space_twips: int = 540) -> Any:
        """Insert a continuous section break and configure a 2-column section."""
        new_sec = self.doc.add_section(WD_SECTION.CONTINUOUS)
        self._configure_page(new_sec)
        _set_section_columns(new_sec, num_cols=2, space_twips=space_twips)
        return new_sec

    def add_column_break(self) -> Any:
        """Insert a standalone column break paragraph to start column 2 cleanly."""
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(0)
        p.add_run().add_break(WD_BREAK.COLUMN)
        return p

    def add_table(
        self,
        rows_data: list[list[Any]],
        col_widths_in: list[float],
        header_rows: int = 1,
        merges: list[tuple[int, int, int, int]] | None = None,
        caption: str | None = None,
        style_mode: str = "grid",
        col_alignments: list[WD_ALIGN_PARAGRAPH] | None = None,
        cell_styles: dict[tuple[int, int], dict[str, Any]] | None = None,
        row_styles: dict[int, dict[str, Any]] | None = None,
        font_size_pt: float = 9.5,
        repeat_header: bool = True,
        cell_padding: tuple[int, int, int, int] = (70, 70, 100, 100),
    ) -> Any:
        """Add a table (and optional Caption directly above it) and record exact truth.

        style_mode:
            - "grid": Table Grid style with clean borders
            - "borderless": No borders on any cell
            - "header_underline": No borders except a bottom border under row 0
        """
        if caption is not None:
            self.doc.add_paragraph(caption, style="Caption")

        merges_list = merges or []
        cell_styles = cell_styles or {}
        row_styles = row_styles or {}

        num_rows = len(rows_data)
        num_cols = len(col_widths_in)

        table = self.doc.add_table(rows=num_rows, cols=num_cols)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False

        if style_mode == "grid":
            table.style = "Table Grid"
            _set_table_grid_borders(table)
        elif style_mode in ("borderless", "header_underline"):
            _set_table_borders_none(table)
        else:
            raise ValueError(f"Unknown style_mode: {style_mode}")

        _set_table_cell_margins(table, *cell_padding)
        col_widths_dxa = _set_table_widths(table, col_widths_in)

        # Pre-set initial cell widths on every logical grid cell before merging.
        for r in range(num_rows):
            _set_row_cant_split(table.rows[r])
            if repeat_header and r < header_rows:
                _set_row_header(table.rows[r])
            for c in range(num_cols):
                _set_cell_width_dxa(table.cell(r, c), col_widths_dxa[c])

        covered: set[tuple[int, int]] = set()
        merge_top_left: dict[tuple[int, int], tuple[int, int]] = {}
        truth_merges: list[list[int]] = []

        for r, c, rs, cs in merges_list:
            if rs < 1 or cs < 1 or (rs == 1 and cs == 1):
                raise ValueError(f"Invalid merge span: {(r, c, rs, cs)}")
            table.cell(r, c).merge(table.cell(r + rs - 1, c + cs - 1))
            merge_top_left[(r, c)] = (rs, cs)
            truth_merges.append([r, c, rs, cs])
            for rr in range(r, r + rs):
                for cc in range(c, c + cs):
                    if (rr, cc) != (r, c):
                        covered.add((rr, cc))
            if cs > 1:
                _set_cell_width_dxa(table.cell(r, c), sum(col_widths_dxa[c : c + cs]))

        truth_cells: list[list[str | None]] = []
        for r in range(num_rows):
            truth_row: list[str | None] = []
            r_style = row_styles.get(r, {})
            is_header = r < header_rows

            for c in range(num_cols):
                if (r, c) in covered:
                    truth_row.append(None)
                    continue

                raw_val = rows_data[r][c]
                if raw_val is None:
                    paras: list[str] = [""]
                elif isinstance(raw_val, list):
                    paras = [str(x) for x in raw_val]
                else:
                    paras = [str(raw_val)]

                cell = table.cell(r, c)
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

                c_style = cell_styles.get((r, c), {})
                fill = c_style.get("fill", r_style.get("fill"))
                if fill:
                    _set_cell_shading(cell, fill)

                if style_mode == "header_underline" and r == 0:
                    _set_cell_bottom_border(cell, color="2F5496", sz=12)

                bold = c_style.get("bold", r_style.get("bold", is_header))
                italic = c_style.get("italic", r_style.get("italic", False))
                text_color = c_style.get("color", r_style.get("color"))
                default_align = (
                    col_alignments[c] if col_alignments is not None else WD_ALIGN_PARAGRAPH.LEFT
                )
                align = c_style.get("align", r_style.get("align", default_align))

                for p_idx, p_text in enumerate(paras):
                    p = cell.paragraphs[0] if p_idx == 0 else cell.add_paragraph()
                    p.alignment = align
                    p.paragraph_format.space_before = Pt(0)
                    p.paragraph_format.space_after = Pt(0)
                    p.paragraph_format.line_spacing = 1.1
                    if p_text:
                        run = p.add_run(p_text)
                        run.bold = bold
                        run.italic = italic
                        run.font.name = self.font_name
                        run.font.size = Pt(font_size_pt)
                        if text_color is not None:
                            run.font.color.rgb = RGBColor(*text_color)

                joined = " ".join(p for p in paras if p != "")
                truth_row.append(_clean_cell_text(joined))

            truth_cells.append(truth_row)

        self.truth["tables"].append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": truth_merges,
            }
        )
        return table

    def save(self, output_dir: Path) -> None:
        docx_path = output_dir / self.filename
        stem = Path(self.filename).stem
        truth_path = output_dir / f"{stem}.truth.json"

        self.doc.save(str(docx_path))
        with truth_path.open("w", encoding="utf-8") as f:
            json.dump(self.truth, f, ensure_ascii=False, indent=1)
            f.write("\n")


# ---------------------------------------------------------------------------
# Document 1: travel_expense_claim.docx
# ---------------------------------------------------------------------------
def build_travel_expense_claim(output_dir: Path) -> None:
    data: dict[str, Any] = {
        "title": "Travel Expense Reimbursement Claim",
        "subtitle": (
            "Form AP-204: Submit completed claim with original itemized receipts "
            "to Accounts Payable within 15 business days of trip completion."
        ),
        "claimant_rows": [
            ["Employee Name:", "Elena Rostova", "Employee ID:", "EMP-4821"],
            ["Department:", "Enterprise Solutions", "Cost Center:", "CC-310"],
            ["Trip Destination:", "Chicago, IL", "Claim Number:", "TEC-2025-0914"],
            ["Travel Dates:", "Oct 6 - Oct 9, 2025", "Approving Manager:", "Marcus Vance"],
            ["Business Purpose:", "Q4 Enterprise Client Summit", "Submission Date:", "Oct 13, 2025"],
        ],
        "expense_categories": [
            {
                "name": "Transportation",
                "items": [
                    ("2025-10-06", "Transportation", "Round-trip economy airfare (BOS to ORD)", "USD", Decimal("468.50")),
                    ("2025-10-06", "Transportation", "CTA Blue Line rail transit (O'Hare to Loop)", "USD", Decimal("5.00")),
                    ("2025-10-07", "Transportation", "Client site rideshare (Loop to Oak Brook)", "USD", Decimal("42.75")),
                    ("2025-10-08", "Transportation", "Return rideshare (Oak Brook to Loop)", "USD", Decimal("39.50")),
                    ("2025-10-09", "Transportation", "Metered taxi to O'Hare International Airport", "USD", Decimal("58.25")),
                ],
            },
            {
                "name": "Lodging",
                "items": [
                    ("2025-10-06", "Lodging", "Palmer House Hilton - Night 1 (room and occupancy tax)", "USD", Decimal("264.80")),
                    ("2025-10-07", "Lodging", "Palmer House Hilton - Night 2 (room and occupancy tax)", "USD", Decimal("264.80")),
                    ("2025-10-08", "Lodging", "Palmer House Hilton - Night 3 (room and occupancy tax)", "USD", Decimal("264.80")),
                ],
            },
            {
                "name": "Meals",
                "items": [
                    ("2025-10-06", "Meals", "Arrival dinner - single traveler meal", "USD", Decimal("46.20")),
                    ("2025-10-07", "Meals", "Working breakfast with Midwest account team", "USD", Decimal("34.60")),
                    ("2025-10-07", "Meals", "Client dinner (3 attendees - Northstar Manufacturing)", "USD", Decimal("186.40")),
                    ("2025-10-08", "Meals", "Summit working lunch - single traveler meal", "USD", Decimal("24.90")),
                    ("2025-10-09", "Meals", "Airport breakfast prior to return departure", "USD", Decimal("18.50")),
                ],
            },
        ],
        "acknowledgements": [
            (True, "All itemized expenses listed above were incurred strictly for authorized company business."),
            (True, "Original itemized receipts are attached for every single expense exceeding $25.00."),
            (True, "Airfare, ground transport, and hotel rates complied with the Corporate Travel Policy (Rev. 4.2)."),
            (False, "A corporate cash travel advance was issued for this trip and requires balance reconciliation."),
            (False, "Foreign currency conversion statements are attached for non-USD transactions."),
        ],
        "signatures": [
            ["Claimant Signature: ________________________", "Date: ________________"],
            ["Printed Name: Elena Rostova", "Title: Senior Solutions Architect"],
            ["Manager Signature: ________________________", "Date: ________________"],
            ["Printed Name: Marcus Vance", "Title: Director of Enterprise Solutions"],
        ],
    }

    b = DocBuilder(
        filename="travel_expense_claim.docx",
        font_name="Calibri",
        body_size_pt=10.5,
        margin_in=0.75,
    )
    b.add_title(data["title"])
    b.add_paragraph(data["subtitle"], italic=True, size_pt=9.5, space_after_pt=8)

    # Borderless 4-column label/value claimant details table.
    claimant_cell_styles: dict[tuple[int, int], dict[str, Any]] = {}
    for r_idx in range(len(data["claimant_rows"])):
        claimant_cell_styles[(r_idx, 0)] = {"bold": True}
        claimant_cell_styles[(r_idx, 2)] = {"bold": True}

    b.add_table(
        rows_data=data["claimant_rows"],
        col_widths_in=[1.35, 2.25, 1.45, 1.95],
        header_rows=0,
        style_mode="borderless",
        cell_styles=claimant_cell_styles,
        font_size_pt=9.5,
        cell_padding=(45, 45, 70, 70),
    )

    b.add_heading("Itemized Expenses", level=1)
    b.add_paragraph(
        "All reimbursable expenses are listed chronologically within each category in United States dollars. "
        "Category subtotals and the grand total reflect verified receipt amounts.",
        space_after_pt=6,
    )

    expense_rows: list[list[Any]] = [["Date", "Category", "Description", "Currency", "Amount"]]
    expense_merges: list[tuple[int, int, int, int]] = []
    expense_row_styles: dict[int, dict[str, Any]] = {
        0: {"bold": True, "fill": "D9E2F3"},
    }
    expense_cell_styles: dict[tuple[int, int], dict[str, Any]] = {}

    grand_total = Decimal("0.00")
    for cat in data["expense_categories"]:
        cat_subtotal = Decimal("0.00")
        for dt, cat_name, desc, curr, amt in cat["items"]:
            expense_rows.append([dt, cat_name, desc, curr, _fmt_money(amt, symbol="")])
            cat_subtotal += amt
        grand_total += cat_subtotal

        sub_row_idx = len(expense_rows)
        expense_rows.append(
            [f"Subtotal - {cat['name']}", None, None, None, _fmt_money(cat_subtotal, symbol="")]
        )
        expense_merges.append((sub_row_idx, 0, 1, 4))
        expense_row_styles[sub_row_idx] = {"bold": True, "fill": "F2F5FA"}
        expense_cell_styles[(sub_row_idx, 0)] = {"align": WD_ALIGN_PARAGRAPH.RIGHT}

    total_row_idx = len(expense_rows)
    expense_rows.append(
        ["Total Reimbursement Requested (USD)", None, None, None, _fmt_money(grand_total, symbol="$")]
    )
    expense_merges.append((total_row_idx, 0, 1, 4))
    expense_row_styles[total_row_idx] = {"bold": True, "fill": "D9E2F3"}
    expense_cell_styles[(total_row_idx, 0)] = {"align": WD_ALIGN_PARAGRAPH.RIGHT}

    b.add_table(
        rows_data=expense_rows,
        col_widths_in=[0.95, 1.10, 3.30, 0.70, 0.95],
        header_rows=1,
        merges=expense_merges,
        style_mode="grid",
        col_alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
        row_styles=expense_row_styles,
        cell_styles=expense_cell_styles,
        font_size_pt=9.0,
        repeat_header=True,
    )

    b.add_heading("Policy Acknowledgements", level=1)
    b.add_paragraph(
        "Review each compliance declaration below before signing and routing this claim for approval.",
        space_after_pt=4,
    )
    for is_checked, statement in data["acknowledgements"]:
        b.add_checkbox_paragraph(statement, checked=is_checked)

    b.add_heading("Authorizations and Signatures", level=1)
    b.add_paragraph(
        "By signing below, the claimant certifies accuracy and the approving manager authorizes "
        "reimbursement against Cost Center CC-310.",
        space_after_pt=6,
    )

    b.add_table(
        rows_data=data["signatures"],
        col_widths_in=[4.30, 2.70],
        header_rows=0,
        style_mode="borderless",
        font_size_pt=9.5,
        cell_padding=(90, 55, 60, 60),
    )

    b.save(output_dir)


# ---------------------------------------------------------------------------
# Document 2: vendor_scorecard.docx
# ---------------------------------------------------------------------------
def build_vendor_scorecard(output_dir: Path) -> None:
    criteria: list[dict[str, Any]] = [
        {"name": "On-Time In-Full (OTIF) Delivery", "weight_pct": Decimal("25"), "score": Decimal("4.6")},
        {"name": "Order and Shipment Accuracy", "weight_pct": Decimal("15"), "score": Decimal("4.4")},
        {"name": "Freight Damage and Claims Rate", "weight_pct": Decimal("10"), "score": Decimal("4.2")},
        {"name": "Cost Competitiveness and Rate Stability", "weight_pct": Decimal("15"), "score": Decimal("3.8")},
        {"name": "Invoice Accuracy and EDI Compliance", "weight_pct": Decimal("10"), "score": Decimal("3.4")},
        {"name": "Capacity Flexibility and Surge Response", "weight_pct": Decimal("10"), "score": Decimal("4.0")},
        {"name": "Account Management and Escalation SLA", "weight_pct": Decimal("10"), "score": Decimal("4.5")},
        {"name": "Sustainability and Emissions Reporting", "weight_pct": Decimal("5"), "score": Decimal("3.2")},
    ]

    total_weight = sum(c["weight_pct"] for c in criteria)
    assert total_weight == Decimal("100"), f"Weights must sum to 100%, got {total_weight}"

    scorecard_rows: list[list[Any]] = [
        ["Criterion", "Evaluation", None, None],
        [None, "Weight", "Score (1-5)", "Weighted"],
    ]
    total_weighted = Decimal("0.00")
    for c in criteria:
        weighted = ((c["weight_pct"] / Decimal("100")) * c["score"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        total_weighted += weighted
        scorecard_rows.append(
            [c["name"], f"{int(c['weight_pct'])}%", f"{c['score']:.1f}", f"{weighted:.2f}"]
        )

    totals_row_idx = len(scorecard_rows)
    scorecard_rows.append(["Total Weighted Score", f"{int(total_weight)}%", "", f"{total_weighted:.2f}"])

    strengths: list[tuple[str, int]] = [
        ("Consistent on-time delivery performance across primary freight corridors", 1),
        ("Achieved 98.4% OTIF across 1,420 full-truckload shipments, outperforming the 96.0% SLA baseline.", 2),
        ("Maintained zero missed cross-dock cutoffs at the Dallas and Columbus regional distribution hubs.", 2),
        ("Proactive account governance and rapid disruption escalation", 1),
        ("Average escalation acknowledgment time improved from 4.2 hours in Q2 to 1.8 hours in Q3.", 2),
        ("Dedicated operations lead conducted weekly capacity reviews ahead of the August retail surge.", 2),
        ("Strong cargo protection on temperature-controlled warehouse lanes", 1),
        ("Filed freight claims represented 0.18% of total cargo value, well below the 0.50% contractual threshold.", 2),
    ]

    weaknesses: list[tuple[str, int]] = [
        ("Recurring billing discrepancies on detention and accessorial invoices", 1),
        ("11.6% of accessorial invoices required manual credit memos due to missing yard arrival timestamps.", 2),
        ("EDI 210 electronic freight invoice batches experienced two schema validation failures in August.", 2),
        ("Incomplete Scope 3 emissions telemetry from subcontracted drayage partners", 1),
        ("Regional drayage carriers lacked standardized fuel-consumption logs for 28% of coastal moves.", 2),
        ("Quarterly carbon intensity summaries arrived nine business days past the contractual deadline.", 2),
        ("Delayed pass-through of declining fuel surcharge benchmarks", 1),
        ("Weekly DOE diesel index reductions required two billing cycles to appear on lane rate cards.", 2),
    ]

    b = DocBuilder(
        filename="vendor_scorecard.docx",
        font_name="Arial",
        body_size_pt=10.0,
        margin_in=0.85,
    )

    b.add_title("Annual Vendor Performance Scorecard: Meridian Logistics Group")
    b.add_paragraph(
        "Prepared by Strategic Procurement | Review Period: Q3 FY2025 (Jul 1 - Sep 30, 2025) | "
        "Vendor ID: VND-10482 | Service Tier: Tier 1 Freight & Warehousing Partner",
        italic=True,
        size_pt=9.0,
        space_after_pt=8,
    )

    b.add_heading("Executive Summary", level=1)
    b.add_paragraph(
        f"Meridian Logistics Group achieved an overall weighted score of {total_weighted:.2f} out of 5.00 "
        "during Q3 FY2025, placing the supplier in the Preferred Partner tier (threshold: 4.00 or higher). "
        "Core transportation execution remained strong across all six North American distribution centers, "
        "supporting a 14% seasonal volume increase without unplanned expedited freight spend."
    )
    b.add_paragraph(
        "While physical logistics reliability and account responsiveness exceeded contract benchmarks, "
        "administrative billing accuracy and Scope 3 sustainability reporting lagged peer Tier 1 carriers. "
        "Targeted remediation milestones have been scheduled for Q4 ahead of the annual rate renewal."
    )

    b.add_heading("Weighted Performance Evaluation", level=1)
    b.add_paragraph(
        "Each evaluation criterion is scored on a 1.0 to 5.0 scale (1.0 = Unacceptable, 3.0 = Meets Expectations, "
        "5.0 = Consistently Exceeds Expectations) and multiplied by its assigned category weight."
    )

    b.add_table(
        rows_data=scorecard_rows,
        col_widths_in=[3.60, 1.00, 1.10, 1.10],
        header_rows=2,
        merges=[(0, 0, 2, 1), (0, 1, 1, 3)],
        style_mode="grid",
        col_alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
        row_styles={
            0: {"bold": True, "fill": "D9E2F3"},
            1: {"bold": True, "fill": "E9EFF8"},
            totals_row_idx: {"bold": True, "fill": "D9E2F3"},
        },
        cell_styles={
            (0, 0): {"align": WD_ALIGN_PARAGRAPH.LEFT},
            (0, 1): {"align": WD_ALIGN_PARAGRAPH.CENTER},
            (1, 1): {"align": WD_ALIGN_PARAGRAPH.CENTER},
            (1, 2): {"align": WD_ALIGN_PARAGRAPH.CENTER},
            (1, 3): {"align": WD_ALIGN_PARAGRAPH.CENTER},
        },
        font_size_pt=9.5,
        repeat_header=True,
    )

    b.add_heading("Key Strengths", level=1)
    b.add_paragraph(
        "Operational telemetry and distribution center feedback highlighted three areas where Meridian "
        "consistently outperformed contractual service-level agreements:"
    )
    b.add_bullet_list(strengths)

    b.add_heading("Areas for Improvement", level=1)
    b.add_paragraph(
        "Procurement and Accounts Payable identified three recurring gaps that require documented "
        "corrective actions prior to Q4 contract extension discussions:"
    )
    b.add_bullet_list(weaknesses)

    b.add_heading("Q4 Corrective Action Plan and Targets", level=1)
    b.add_paragraph(
        "Meridian's billing systems team will implement automated gate-in/gate-out timestamp validation "
        "on all EDI 210 transmissions by November 14, 2025, targeting an accessorial invoice exception rate "
        "below 3.0% by year-end. Procurement will audit a random 10% sample of monthly invoices to verify compliance."
    )
    b.add_paragraph(
        "For sustainability reporting, Meridian agreed to onboard its remaining coastal drayage subcontractors "
        "to the unified telematics portal by December 5, 2025. Achieving both remediation milestones is expected "
        "to raise Meridian's composite Q4 scorecard rating above 4.35."
    )

    b.save(output_dir)


# ---------------------------------------------------------------------------
# Document 3: project_charter.docx
# ---------------------------------------------------------------------------
def build_project_charter(output_dir: Path) -> None:
    budget_phases: list[tuple[str, Decimal]] = [
        ("Discovery and Architecture", Decimal("280000")),
        ("Core Build and Integrations", Decimal("1120000")),
        ("Testing, Data Reconciliation, and Training", Decimal("610000")),
        ("Production Cutover and Hypercare", Decimal("440000")),
    ]
    total_budget = sum(amt for _, amt in budget_phases)

    objectives: list[str] = [
        "Migrate all twelve regional legal entities from the legacy on-premises ERP platform to the cloud target architecture with zero unscheduled downtime during month-end financial close.",
        "Reduce monthly corporate financial consolidation cycle time from nine business days to four business days by automating intercompany eliminations and multi-currency ledger reconciliations.",
        "Decommission fourteen legacy database servers and custom middleware connectors within ninety days of production cutover to capture $680,000 in recurring annual infrastructure savings.",
        "Establish automated role-based access controls and continuous SOX audit logging across all general ledger, purchasing, and disbursement workflows prior to external auditor sign-off.",
        "Deliver role-specific instructor training and hands-on sandbox certification to at least 95 percent of the 340 active finance, procurement, and supply chain users before go-live.",
        "Complete historical data migration for five full fiscal years of trial balances and open purchase orders with zero unexplained ledger reconciliation variance.",
    ]

    stakeholders: list[list[str]] = [
        ["Name", "Project Role", "Department", "Primary Responsibility"],
        ["Catherine Morales", "Executive Sponsor", "Information Technology", "Approves charter, budget releases, and phase gates"],
        ["Arthur Pendelton", "Program Manager", "Enterprise PMO", "Owns integrated schedule, RAID log, and vendor delivery"],
        ["Nadia Al-Mansoor", "Lead Enterprise Architect", "Cloud Engineering", "Governs integration design, security, and cutover runbook"],
        ["Gregory Sato", "Finance Functional Lead", "Corporate Controllership", "Signs off chart of accounts, close scripts, and SOX controls"],
        ["Tessa Lindholm", "Change Management Lead", "People & Operations", "Leads stakeholder communications and end-user training"],
        ["Malcolm Briggs", "Internal Audit Advisor", "Risk & Compliance", "Reviews pre-cutover access controls and data migration evidence"],
    ]

    risk_level_fills = {
        "High": "F4CCCC",
        "Medium": "FFF2CC",
        "Low": "D9EAD3",
    }

    risks: list[list[str]] = [
        ["ID", "Risk", "Likelihood", "Impact", "Mitigation"],
        [
            "RSK-01",
            "Legacy vendor master records contain duplicate tax IDs and inactive bank details.",
            "High",
            "High",
            "Run automated profiling scripts in Discovery and enforce finance data stewardship cleanse 60 days pre-cutover.",
        ],
        [
            "RSK-02",
            "Custom warehouse EDI interfaces fail volume stress testing under peak quarter-end loads.",
            "Medium",
            "High",
            "Execute two full-volume performance rehearsals in staging using anonymized Q4 peak transaction logs.",
        ],
        [
            "RSK-03",
            "Regional accounting teams experience competing workload peaks during annual audit.",
            "High",
            "Medium",
            "Schedule UAT waves outside month-end close windows and fund temporary backfill analysts for key controllers.",
        ],
        [
            "RSK-04",
            "Third-party tax engine API schema updates require unanticipated connector rework.",
            "Medium",
            "Medium",
            "Pin supported API minor versions contractually and maintain an automated nightly contract test suite.",
        ],
        [
            "RSK-05",
            "End-user adoption lags in newly acquired European sales subsidiaries.",
            "Medium",
            "Low",
            "Embed bilingual super-users in each regional office and hold daily office hours during the 30-day hypercare window.",
        ],
        [
            "RSK-06",
            "Cloud identity federation certificates expire during the cutover weekend window.",
            "Low",
            "High",
            "Rotate SSO certificates 30 days ahead of production freeze and verify failover authentication in dress rehearsal.",
        ],
        [
            "RSK-07",
            "Minor formatting differences in legacy PDF remittance advices prompt supplier inquiries.",
            "Low",
            "Low",
            "Distribute sample remittance layouts to top 100 suppliers four weeks prior to go-live.",
        ],
    ]

    risk_cell_styles: dict[tuple[int, int], dict[str, Any]] = {}
    for r_idx in range(1, len(risks)):
        like_val = risks[r_idx][2]
        imp_val = risks[r_idx][3]
        risk_cell_styles[(r_idx, 2)] = {
            "fill": risk_level_fills[like_val],
            "bold": True,
            "align": WD_ALIGN_PARAGRAPH.CENTER,
        }
        risk_cell_styles[(r_idx, 3)] = {
            "fill": risk_level_fills[imp_val],
            "bold": True,
            "align": WD_ALIGN_PARAGRAPH.CENTER,
        }

    b = DocBuilder(
        filename="project_charter.docx",
        font_name="Cambria",
        body_size_pt=10.5,
        margin_in=0.85,
    )

    b.add_title("Project Charter: Core ERP Cloud Migration")
    b.add_paragraph(
        "Project Code: PRJ-2025-042 | Executive Sponsor: Chief Information Officer | "
        "Charter Version: 1.2 | Effective Date: September 15, 2025",
        italic=True,
        size_pt=9.5,
        space_after_pt=8,
    )

    b.add_heading("1. Project Overview", level=1)
    b.add_heading("1.1 Business Justification", level=2)
    b.add_paragraph(
        "Our current on-premises enterprise resource planning platform was deployed in 2013 and reaches "
        "vendor extended support sunset in December 2026. Maintaining customized database clusters, batch "
        "interfaces, and manual consolidation spreadsheets currently consumes $1.42 million annually in "
        "infrastructure hosting, software maintenance, and overtime finance labor."
    )
    b.add_paragraph(
        "Transitioning to a multi-tenant cloud ERP suite modernizes core financial controls, eliminates "
        "end-of-life hardware exposure, and provides real-time multi-entity visibility across North American "
        "and European subsidiaries without adding administrative headcount."
    )

    b.add_heading("1.2 Scope Boundaries", level=2)
    b.add_paragraph(
        "In-scope capabilities encompass General Ledger, Accounts Payable, Accounts Receivable, Fixed Assets, "
        "Indirect Procurement, Inventory Costing, and thirty-two priority integrations with banking, tax, and "
        "warehouse execution systems across all twelve operating entities."
    )
    b.add_paragraph(
        "Explicitly out of scope for this charter are global payroll processing, shop-floor robotics telemetry, "
        "and customer-facing e-commerce storefronts, each of which will remain on existing dedicated platforms "
        "and connect via standard published REST endpoints."
    )

    b.add_heading("2. Project Objectives", level=1)
    b.add_paragraph(
        "Program success will be evaluated against the following six measurable objectives upon completion "
        "of the 30-day post-cutover hypercare period:"
    )
    b.add_numbered_list(objectives)

    b.add_heading("3. Governance and Stakeholders", level=1)
    b.add_heading("3.1 Steering Committee and Key Roles", level=2)
    b.add_paragraph(
        "The ERP Steering Committee convenes monthly to review milestone health, resolve cross-functional "
        "policy escalations, and authorize stage-gate funding transitions. Table 1 identifies primary "
        "decision-makers and operational leads."
    )

    b.add_table(
        rows_data=stakeholders,
        col_widths_in=[1.45, 1.50, 1.35, 2.50],
        header_rows=1,
        caption="Table 1: Core Project Stakeholders and Governance Responsibilities",
        style_mode="header_underline",
        row_styles={0: {"bold": True}},
        font_size_pt=9.5,
        repeat_header=True,
        cell_padding=(60, 60, 80, 80),
    )

    b.add_heading("3.2 Budget and Milestone Summary", level=2)
    phase_summary = ", ".join(
        f"{name} ({_fmt_money(amt, symbol='$').replace('.00', '')})" for name, amt in budget_phases
    )
    b.add_paragraph(
        f"The approved capital and operating budget totals {_fmt_money(total_budget, symbol='$').replace('.00', '')}, "
        f"allocated across four gated delivery phases: {phase_summary}. "
        "Target production cutover is scheduled for the first weekend of August 2026 following two full "
        "mock cutover rehearsals and formal Steering Committee go/no-go authorization."
    )

    b.add_heading("4. Risk Management", level=1)
    b.add_paragraph(
        "Program risks are tracked weekly in the central RAID register and rated by Likelihood and Impact "
        "(High, Medium, Low). Any risk rated High on either dimension requires a named owner and active "
        "mitigation milestones reviewed at every Steering Committee meeting."
    )

    b.add_table(
        rows_data=risks,
        col_widths_in=[0.65, 2.05, 0.80, 0.75, 2.55],
        header_rows=1,
        caption="Table 2: Project Risk Register and Mitigation Plan",
        style_mode="grid",
        col_alignments=[
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
        ],
        row_styles={0: {"bold": True, "fill": "D9E2F3"}},
        cell_styles=risk_cell_styles,
        font_size_pt=9.0,
        repeat_header=True,
    )

    b.add_heading("5. Charter Authorization", level=1)
    b.add_paragraph(
        "Approval of this charter by the Executive Sponsor and Corporate Controller authorizes immediate "
        "mobilization of Phase 1 Discovery resources, release of the initial $280,000 phase allocation, "
        "and initiation of system integrator onboarding under Master Services Agreement MSA-2024-118."
    )

    b.save(output_dir)


# ---------------------------------------------------------------------------
# Document 4: meeting_agenda.docx
# ---------------------------------------------------------------------------
def build_meeting_agenda(output_dir: Path) -> None:
    metadata: list[tuple[str, str]] = [
        ("Date:", "Thursday, October 16, 2025"),
        ("Time:", "10:00 AM - 11:30 AM CDT"),
        ("Location:", "Conference Room 4B (Chicago HQ) and Microsoft Teams"),
        ("Facilitator:", "Priya Nair, VP of Product Management"),
    ]

    agenda_rows: list[list[str]] = [
        ["Time", "Item", "Presenter"],
        ["10:00 - 10:10", "Welcome, attendance, and review of prior action items", "Priya Nair"],
        ["10:10 - 10:30", "Platform v5.2 engineering release readiness and QA defect burn-down", "David Kowalski"],
        ["10:30 - 10:50", "Enterprise pilot customer feedback and migration blockers", "Hannah Cho"],
        ["10:50 - 11:10", "Go-to-market launch timeline, pricing FAQ, and sales enablement", "Samuel Okafor"],
        ["11:10 - 11:25", "Support staffing plan and post-launch escalation runbook", "Rachel Delgado"],
        ["11:25 - 11:30", "Decisions recap, owners, and next meeting date", "Priya Nair"],
    ]

    prereading: list[tuple[str, int]] = [
        ("Platform v5.2 Release Candidate QA Sign-Off Report (v2.1)", 1),
        ("Enterprise Pilot Survey Summary (14 Participating Accounts)", 1),
        ("Draft Launch Press Release and Customer Migration FAQ", 1),
        ("Tier 2 Support On-Call Coverage Schedule for November", 1),
    ]

    action_items: list[str] = [
        "David Kowalski to close remaining P1 API latency tickets before October 14.",
        "Hannah Cho to confirm migration window availability with three anchor accounts.",
        "Samuel Okafor to circulate final sales battlecards for legal compliance review.",
        "Rachel Delgado to publish updated Sev-1 paging thresholds in the support wiki.",
    ]

    b = DocBuilder(
        filename="meeting_agenda.docx",
        font_name="Calibri",
        body_size_pt=10.0,
        margin_in=0.70,
    )

    b.add_title("Q4 Product Strategy & Launch Readiness Meeting", space_after_pt=6)

    for label, value in metadata:
        b.add_labeled_line(label, value, space_after_pt=2)

    b.add_paragraph(
        "Purpose: Finalize release readiness criteria for Platform v5.2, resolve remaining enterprise "
        "pilot migration blockers, and align on November launch communications.",
        space_before_pt=6,
        space_after_pt=8,
    )

    b.add_table(
        rows_data=agenda_rows,
        col_widths_in=[1.15, 4.45, 1.50],
        header_rows=1,
        style_mode="borderless",
        row_styles={0: {"bold": True}},
        font_size_pt=9.5,
        repeat_header=True,
        cell_padding=(65, 65, 60, 60),
    )

    b.start_two_column_section(space_twips=540)

    b.add_section_label("Pre-reading", space_before_pt=10, space_after_pt=4)
    b.add_bullet_list(prereading)

    b.add_column_break()

    b.add_section_label("Action items from last meeting", space_before_pt=10, space_after_pt=4)
    b.add_numbered_list(action_items)

    b.save(output_dir)


# ---------------------------------------------------------------------------
# Document 5: lease_renewal_notice.docx
# ---------------------------------------------------------------------------
def build_lease_renewal_notice(output_dir: Path) -> None:
    lease_terms: list[tuple[str, Decimal]] = [
        ("Year 1 (Jan 1, 2026 - Dec 31, 2026)", Decimal("7200.00")),
        ("Year 2 (Jan 1, 2027 - Dec 31, 2027)", Decimal("7416.00")),
        ("Year 3 (Jan 1, 2028 - Dec 31, 2028)", Decimal("7638.48")),
    ]

    rent_rows: list[list[Any]] = [["Term", "Monthly rent", "Annual rent"]]
    total_over_term = Decimal("0.00")
    for term_label, monthly in lease_terms:
        annual = (monthly * Decimal("12")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_over_term += annual
        rent_rows.append([term_label, _fmt_money(monthly), _fmt_money(annual)])

    total_row_idx = len(rent_rows)
    rent_rows.append(["Total over term", None, _fmt_money(total_over_term)])

    b = DocBuilder(
        filename="lease_renewal_notice.docx",
        font_name="Times New Roman",
        body_size_pt=11.0,
        margin_in=1.0,
    )

    b.add_letterhead(
        company="HARBORVIEW COMMERCIAL PROPERTIES LLC",
        address="450 Market Street, Suite 1800, San Francisco, CA 94105",
        phone="Tel: (415) 555-0194 | leasing@harborviewcommercial.example.com",
    )

    b.add_paragraph("October 1, 2025", space_after_pt=8)
    b.add_address_block(
        [
            "VIA CERTIFIED MAIL AND ELECTRONIC DELIVERY",
            "Ms. Claire Bennett, Chief Operating Officer",
            "Alderbrook Analytics Inc.",
            "450 Market Street, Suite 920",
            "San Francisco, CA 94105",
        ],
        space_after_pt=10,
    )

    b.add_title("Notice of Commercial Lease Renewal Terms — Suite 920", space_before_pt=2, space_after_pt=10)

    b.add_paragraph("Dear Ms. Bennett,", space_after_pt=6)
    b.add_paragraph(
        "Pursuant to Section 18.2 (Option to Renew) of the Commercial Office Lease dated January 1, 2021 "
        "(the \"Lease\") between Harborview Commercial Properties LLC (\"Landlord\") and Alderbrook Analytics Inc. "
        "(\"Tenant\") for approximately 2,400 rentable square feet known as Suite 920 at 450 Market Street, "
        "San Francisco, California, Landlord hereby delivers formal notice of renewal terms for a three-year "
        "renewal term commencing January 1, 2026 and expiring December 31, 2028."
    )
    b.add_paragraph(
        "The proposed renewal rent schedule reflects prevailing Class A financial district office rates with "
        "a fixed 3.0% annual escalation. In recognition of Tenant's five-year tenancy in good standing, "
        "Landlord will update the operating expense Base Year to calendar year 2026 and provide a $12,000.00 "
        "turnkey allowance toward suite carpet replacement and conference room acoustic treatment."
    )

    b.add_table(
        rows_data=rent_rows,
        col_widths_in=[3.30, 1.60, 1.60],
        header_rows=1,
        merges=[(total_row_idx, 0, 1, 2)],
        style_mode="grid",
        col_alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
        row_styles={
            0: {"bold": True, "fill": "E8EEF5"},
            total_row_idx: {"bold": True, "fill": "F2F2F2"},
        },
        cell_styles={
            (total_row_idx, 0): {"align": WD_ALIGN_PARAGRAPH.RIGHT},
        },
        font_size_pt=10.5,
        repeat_header=True,
    )

    b.add_labeled_line(
        "Note:",
        "Base rent figures above exclude Tenant's proportionate share (4.8%) of building operating expense "
        "and real property tax increases over the 2026 Base Year, as well as separately metered suite electricity. "
        "The existing security deposit of $14,400.00 held by Landlord will roll forward with no additional deposit required.",
        space_before_pt=6,
        space_after_pt=8,
    )

    b.add_paragraph(
        "To exercise this renewal option under the terms set forth above, please sign and return a copy of "
        "this notice on or before November 15, 2025. Upon receipt of your written election, Landlord will "
        "prepare a formal Second Amendment to Commercial Office Lease incorporating these terms for mutual "
        "execution prior to December 5, 2025."
    )
    b.add_paragraph(
        "Please contact our leasing office at (415) 555-0194 if you wish to schedule a suite walkthrough "
        "with building engineering to scope the tenant improvement work."
    )

    b.add_paragraph("Sincerely,", space_before_pt=6, space_after_pt=18)
    b.add_paragraph("________________________________________", space_after_pt=2)
    b.add_paragraph("Jonathan Mercer", space_after_pt=1)
    b.add_paragraph("Managing Director, Harborview Commercial Properties LLC", space_after_pt=1)
    b.add_paragraph("Date: ________________________", space_after_pt=14)

    b.add_section_label("Tenant Renewal Acceptance", space_before_pt=4, space_after_pt=6)
    b.add_paragraph(
        "Alderbrook Analytics Inc. hereby elects to renew the Lease for Suite 920 on the renewal terms "
        "stated in this notice, subject to execution of the formal Lease Amendment.",
        space_after_pt=14,
    )
    b.add_paragraph("Authorized Signature: ____________________________________", space_after_pt=6)
    b.add_paragraph("Printed Name and Title: __________________________________", space_after_pt=6)
    b.add_paragraph("Date: ________________________", space_after_pt=0)

    b.save(output_dir)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate benchmark .docx files and matching .truth.json files."
    )
    parser.add_argument("output_dir", type=Path, help="Directory where .docx and .truth.json files are written.")
    args = parser.parse_args()

    output_dir: Path = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        build_travel_expense_claim,
        build_vendor_scorecard,
        build_project_charter,
        build_meeting_agenda,
        build_lease_renewal_notice,
    ]
    for builder in builders:
        builder(output_dir)


if __name__ == "__main__":
    main()
