#!/usr/bin/env python3
"""Generate six holdout business .docx documents and matching Textract-style truth JSON files.

Usage:
    python gen_holdout_e.py OUTPUT_DIR
"""

import json
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

EXT = "docx"
CHECKBOX_UNCHECKED = "\u2610"
CHECKBOX_CHECKED = "\u2612"


def twips(inches_val: float) -> str:
    return str(int(round(inches_val * 1440)))


def set_rfonts(rPr, font_name: str) -> None:
    """Explicitly set w:rFonts ascii, hAnsi, cs, eastAsia and strip theme overrides."""
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rStyle = rPr.find(qn("w:rStyle"))
        if rStyle is not None:
            rStyle.addnext(rFonts)
        else:
            rPr.insert(0, rFonts)
    for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
        rFonts.set(qn(f"w:{attr}"), font_name)
    for theme_attr in ("asciiTheme", "hAnsiTheme", "csTheme", "eastAsiaTheme"):
        key = qn(f"w:{theme_attr}")
        if key in rFonts.attrib:
            del rFonts.attrib[key]


def strip_paragraph_borders(pPr) -> None:
    existing = pPr.find(qn("w:pBdr"))
    if existing is not None:
        pPr.remove(existing)


def set_paragraph_bottom_border(paragraph, color_hex: str, sz: str = "12") -> None:
    pPr = paragraph._p.get_or_add_pPr()
    strip_paragraph_borders(pPr)
    pBdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), sz)
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), color_hex)
    pBdr.append(bottom)
    pPr.append(pBdr)


def set_cell_shading(cell, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    existing = tcPr.find(qn("w:shd"))
    if existing is not None:
        tcPr.remove(existing)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    vAlign = tcPr.find(qn("w:vAlign"))
    if vAlign is not None:
        vAlign.addprevious(shd)
    else:
        tcPr.append(shd)


def set_row_cant_split(row) -> None:
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn("w:cantSplit")) is None:
        trPr.append(OxmlElement("w:cantSplit"))


def configure_table_xml(
    table,
    col_widths: list[float],
    bordered: bool,
    border_color: str = "BFBFBF",
    border_sz: str = "4",
    cell_pad_v_dxa: int = 80,
    cell_pad_h_dxa: int = 110,
) -> None:
    """Configure fixed layout, column grid, borders, and cell padding in OOXML order."""
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False

    tbl = table._tbl
    tblPr = tbl.tblPr

    total_w = twips(sum(col_widths))
    tblW = tblPr.find(qn("w:tblW"))
    if tblW is None:
        tblW = OxmlElement("w:tblW")
        tblPr.append(tblW)
    tblW.set(qn("w:w"), total_w)
    tblW.set(qn("w:type"), "dxa")

    existing_borders = tblPr.find(qn("w:tblBorders"))
    if existing_borders is not None:
        tblPr.remove(existing_borders)
    tblBorders = OxmlElement("w:tblBorders")
    sides = ("top", "left", "bottom", "right", "insideH", "insideV")
    for side in sides:
        el = OxmlElement(f"w:{side}")
        if bordered:
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), border_sz)
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), border_color)
        else:
            el.set(qn("w:val"), "none")
            el.set(qn("w:sz"), "0")
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), "auto")
        tblBorders.append(el)
    tblPr.append(tblBorders)

    existing_layout = tblPr.find(qn("w:tblLayout"))
    if existing_layout is not None:
        tblPr.remove(existing_layout)
    tblLayout = OxmlElement("w:tblLayout")
    tblLayout.set(qn("w:type"), "fixed")
    tblPr.append(tblLayout)

    existing_mar = tblPr.find(qn("w:tblCellMar"))
    if existing_mar is not None:
        tblPr.remove(existing_mar)
    tblCellMar = OxmlElement("w:tblCellMar")
    for side, val in (
        ("top", cell_pad_v_dxa),
        ("left", cell_pad_h_dxa),
        ("bottom", cell_pad_v_dxa),
        ("right", cell_pad_h_dxa),
    ):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(val))
        el.set(qn("w:type"), "dxa")
        tblCellMar.append(el)
    tblPr.append(tblCellMar)

    tblGrid = tbl.tblGrid
    for child in list(tblGrid):
        tblGrid.remove(child)
    for w in col_widths:
        gridCol = OxmlElement("w:gridCol")
        gridCol.set(qn("w:w"), twips(w))
        tblGrid.append(gridCol)


def hex_to_rgb(hex_str: str) -> RGBColor:
    h = hex_str.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


class DocumentBuilder:
    """Builds a .docx file and its matching ground-truth dict from the same data."""

    def __init__(
        self,
        name: str,
        font_name: str,
        body_pt: float,
        table_pt: float,
        accent_hex: str,
        text_hex: str = "1A1A1A",
        margin_tb: float = 0.75,
        margin_lr: float = 0.75,
        title_pt: float = 16.0,
        h1_pt: float = 13.0,
        h2_pt: float = 11.5,
        title_rule: bool = True,
    ) -> None:
        self.name = name
        self.font_name = font_name
        self.body_pt = body_pt
        self.table_pt = table_pt
        self.accent_hex = accent_hex
        self.accent_rgb = hex_to_rgb(accent_hex)
        self.text_rgb = hex_to_rgb(text_hex)
        self.title_pt = title_pt
        self.h1_pt = h1_pt
        self.h2_pt = h2_pt
        self.title_rule = title_rule

        self.doc = Document()
        section = self.doc.sections[0]
        section.page_width = Inches(8.5)
        section.page_height = Inches(11.0)
        section.top_margin = Inches(margin_tb)
        section.bottom_margin = Inches(margin_tb)
        section.left_margin = Inches(margin_lr)
        section.right_margin = Inches(margin_lr)

        self._configure_styles()

        self.truth = {
            "document": f"{name}.{EXT}",
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
            "fields": [],
        }

    def _configure_styles(self) -> None:
        style_specs = [
            ("Normal", self.body_pt, False, self.text_rgb),
            ("Title", self.title_pt, True, self.accent_rgb),
            ("Heading 1", self.h1_pt, True, self.accent_rgb),
            ("Heading 2", self.h2_pt, True, self.accent_rgb),
            ("List Bullet", self.body_pt, False, self.text_rgb),
            ("List Number", self.body_pt, False, self.text_rgb),
        ]
        for style_name, size_pt, is_bold, color_rgb in style_specs:
            if style_name not in self.doc.styles:
                continue
            st = self.doc.styles[style_name]
            st.font.name = self.font_name
            st.font.size = Pt(size_pt)
            st.font.bold = is_bold
            st.font.color.rgb = color_rgb
            rPr = st.element.get_or_add_rPr()
            set_rfonts(rPr, self.font_name)
            if style_name == "Title":
                pPr = st.element.get_or_add_pPr()
                strip_paragraph_borders(pPr)

    def _add_run(
        self,
        paragraph,
        text: str,
        size_pt: float | None = None,
        bold: bool = False,
        italic: bool = False,
        color_rgb: RGBColor | None = None,
    ):
        run = paragraph.add_run(text)
        run.font.name = self.font_name
        run.font.size = Pt(self.body_pt if size_pt is None else size_pt)
        run.bold = bold
        run.italic = italic
        run.font.color.rgb = self.text_rgb if color_rgb is None else color_rgb
        set_rfonts(run._r.get_or_add_rPr(), self.font_name)
        return run

    def add_heading(
        self,
        text: str,
        level: int,
        space_before: float | None = None,
        space_after: float | None = None,
        align=WD_ALIGN_PARAGRAPH.LEFT,
    ) -> None:
        if level == 0:
            style_name = "Title"
            size_pt = self.title_pt
            sb = 0.0 if space_before is None else space_before
            sa = 8.0 if space_after is None else space_after
        elif level == 1:
            style_name = "Heading 1"
            size_pt = self.h1_pt
            sb = 11.0 if space_before is None else space_before
            sa = 4.0 if space_after is None else space_after
        else:
            style_name = "Heading 2"
            size_pt = self.h2_pt
            sb = 8.0 if space_before is None else space_before
            sa = 3.0 if space_after is None else space_after

        p = self.doc.add_paragraph(style=style_name)
        p.alignment = align
        p.paragraph_format.space_before = Pt(sb)
        p.paragraph_format.space_after = Pt(sa)
        p.paragraph_format.keep_with_next = True
        if level == 0 and self.title_rule:
            set_paragraph_bottom_border(p, self.accent_hex, sz="12")
        self._add_run(p, text, size_pt=size_pt, bold=True, color_rgb=self.accent_rgb)
        self.truth["headings"].append({"text": text, "level": level})

    def add_paragraph(
        self,
        text: str,
        bold: bool = False,
        italic: bool = False,
        space_before: float = 0.0,
        space_after: float = 6.0,
        line_spacing: float = 1.15,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        color_rgb: RGBColor | None = None,
        keep_with_next: bool = False,
    ) -> None:
        p = self.doc.add_paragraph(style="Normal")
        p.alignment = align
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.line_spacing = line_spacing
        p.paragraph_format.keep_with_next = keep_with_next
        self._add_run(
            p,
            text,
            size_pt=self.body_pt,
            bold=bold,
            italic=italic,
            color_rgb=color_rgb,
        )

    def add_kv_line(
        self,
        key: str,
        value: str,
        space_after: float = 3.0,
        bold_key: bool = True,
    ) -> None:
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(0.0)
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.line_spacing = 1.12
        self._add_run(p, key, size_pt=self.body_pt, bold=bold_key)
        self._add_run(p, f" {value}", size_pt=self.body_pt, bold=False)
        self.truth["fields"].append(
            {"key": key, "value": value, "kind": "text", "in_table": False}
        )

    def add_blank_line(
        self,
        key: str,
        underscores: int = 28,
        space_before: float = 6.0,
        space_after: float = 6.0,
        bold_key: bool = True,
    ) -> None:
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        self._add_run(p, key, size_pt=self.body_pt, bold=bold_key)
        self._add_run(p, f" {'_' * underscores}", size_pt=self.body_pt, bold=False)
        self.truth["fields"].append(
            {"key": key, "value": "", "kind": "blank", "in_table": False}
        )

    def add_checkbox_line(
        self,
        label: str,
        checked: bool,
        space_before: float = 2.0,
        space_after: float = 3.0,
    ) -> None:
        glyph = CHECKBOX_CHECKED if checked else CHECKBOX_UNCHECKED
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.line_spacing = 1.15
        self._add_run(p, f"{glyph} {label}", size_pt=self.body_pt)
        self.truth["checkboxes"].append({"checked": checked, "in_table": False})
        self.truth["fields"].append(
            {
                "key": label,
                "value": "SELECTED" if checked else "NOT_SELECTED",
                "kind": "checkbox",
                "in_table": False,
            }
        )

    def add_checkbox_row_inline(
        self,
        options: list[tuple[str, bool]],
        separator: str = "    ",
        space_before: float = 2.0,
        space_after: float = 8.0,
    ) -> None:
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        parts = []
        for label, checked in options:
            glyph = CHECKBOX_CHECKED if checked else CHECKBOX_UNCHECKED
            parts.append(f"{glyph} {label}")
            self.truth["checkboxes"].append({"checked": checked, "in_table": False})
            self.truth["fields"].append(
                {
                    "key": label,
                    "value": "SELECTED" if checked else "NOT_SELECTED",
                    "kind": "checkbox",
                    "in_table": False,
                }
            )
        self._add_run(p, separator.join(parts), size_pt=self.body_pt)

    def add_list(
        self,
        items: list[str],
        ordered: bool = False,
        space_after: float = 4.0,
    ) -> None:
        style_name = "List Number" if ordered else "List Bullet"
        for idx, text in enumerate(items, start=1):
            p = self.doc.add_paragraph(style=style_name)
            p.paragraph_format.space_before = Pt(0.0)
            p.paragraph_format.space_after = Pt(space_after)
            p.paragraph_format.line_spacing = 1.15
            self._add_run(p, text, size_pt=self.body_pt)
            self.truth["list_items"].append(
                {"text": text, "label": f"{idx}." if ordered else None}
            )

    def _populate_cell(
        self,
        cell,
        text: str,
        width_in: float,
        bold: bool = False,
        italic: bool = False,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        color_rgb: RGBColor | None = None,
        fill_hex: str | None = None,
        size_pt: float | None = None,
    ) -> None:
        cell.width = Inches(width_in)
        if fill_hex is not None:
            set_cell_shading(cell, fill_hex)
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = cell.paragraphs[0]
        p.alignment = align
        p.paragraph_format.space_before = Pt(0.0)
        p.paragraph_format.space_after = Pt(0.0)
        p.paragraph_format.line_spacing = 1.12
        if text:
            self._add_run(
                p,
                text,
                size_pt=self.table_pt if size_pt is None else size_pt,
                bold=bold,
                italic=italic,
                color_rgb=color_rgb,
            )

    def add_kv_table(
        self,
        rows: list[list[tuple[str, str]]],
        col_widths: list[float],
        bordered: bool = False,
        bold_labels: bool = True,
        label_fill_hex: str | None = None,
        border_color: str = "CCCCCC",
        pad_v_dxa: int = 70,
    ) -> None:
        """Table where each row is 1 or 2 (label, value) pairs across 2 or 4 columns."""
        n_rows = len(rows)
        n_cols = len(col_widths)
        table = self.doc.add_table(rows=n_rows, cols=n_cols)
        configure_table_xml(
            table,
            col_widths,
            bordered=bordered,
            border_color=border_color,
            cell_pad_v_dxa=pad_v_dxa,
            cell_pad_h_dxa=100,
        )
        grid_cells: list[list[str | None]] = []
        for r_idx, row_pairs in enumerate(rows):
            set_row_cant_split(table.rows[r_idx])
            row_texts: list[str | None] = []
            c_idx = 0
            for key, val in row_pairs:
                self._populate_cell(
                    table.cell(r_idx, c_idx),
                    key,
                    col_widths[c_idx],
                    bold=bold_labels,
                    fill_hex=label_fill_hex,
                )
                row_texts.append(key)
                c_idx += 1
                self._populate_cell(
                    table.cell(r_idx, c_idx),
                    val,
                    col_widths[c_idx],
                    bold=False,
                )
                row_texts.append(val)
                c_idx += 1
                self.truth["fields"].append(
                    {"key": key, "value": val, "kind": "text", "in_table": True}
                )
            grid_cells.append(row_texts)

        self.truth["tables"].append(
            {
                "caption": None,
                "header_rows": 0,
                "cells": grid_cells,
                "merges": [],
            }
        )

    def add_inline_kv_table(
        self,
        rows: list[list[tuple[str, str, str]]],
        col_widths: list[float],
        bordered: bool = False,
        underscores: int = 16,
        bold_labels: bool = True,
        pad_v_dxa: int = 65,
    ) -> None:
        """Borderless multi-column layout table where each cell holds 'Label: value' or 'Label: ____'."""
        n_rows = len(rows)
        n_cols = len(col_widths)
        table = self.doc.add_table(rows=n_rows, cols=n_cols)
        configure_table_xml(
            table,
            col_widths,
            bordered=bordered,
            cell_pad_v_dxa=pad_v_dxa,
            cell_pad_h_dxa=70,
        )
        grid_cells: list[list[str | None]] = []
        for r_idx, row_specs in enumerate(rows):
            set_row_cant_split(table.rows[r_idx])
            row_texts: list[str | None] = []
            for c_idx, (key, val, kind) in enumerate(row_specs):
                cell = table.cell(r_idx, c_idx)
                cell.width = Inches(col_widths[c_idx])
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(0.0)
                p.paragraph_format.space_after = Pt(0.0)
                p.paragraph_format.line_spacing = 1.15
                self._add_run(p, key, size_pt=self.body_pt, bold=bold_labels)
                if kind == "blank":
                    blank_str = "_" * underscores
                    self._add_run(p, f" {blank_str}", size_pt=self.body_pt, bold=False)
                    row_texts.append(f"{key} {blank_str}")
                    self.truth["fields"].append(
                        {"key": key, "value": "", "kind": "blank", "in_table": True}
                    )
                else:
                    self._add_run(p, f" {val}", size_pt=self.body_pt, bold=False)
                    row_texts.append(f"{key} {val}")
                    self.truth["fields"].append(
                        {"key": key, "value": val, "kind": "text", "in_table": True}
                    )
            grid_cells.append(row_texts)

        self.truth["tables"].append(
            {
                "caption": None,
                "header_rows": 0,
                "cells": grid_cells,
                "merges": [],
            }
        )

    def add_data_table(
        self,
        headers: list[str],
        data_rows: list[list[str]],
        col_widths: list[float],
        bordered: bool = True,
        caption: str | None = None,
        header_fill_hex: str | None = None,
        header_text_rgb: RGBColor | None = None,
        stripe_fill_hex: str | None = None,
        border_color: str = "BFBFBF",
        col_aligns: list | None = None,
        bold_last_data_row: bool = False,
        last_row_fill_hex: str | None = None,
        totals_rows: list[tuple[str, str, int, bool]] | None = None,
        pad_v_dxa: int = 70,
    ) -> None:
        """Standard table with 1 header row, optional caption, and optional merged totals rows.

        totals_rows items: (label, value, merge_col_span, is_bold)
        """
        if caption is not None:
            self.add_paragraph(
                caption,
                bold=True,
                space_before=6.0,
                space_after=4.0,
                keep_with_next=True,
            )

        n_cols = len(headers)
        totals_list = totals_rows or []
        n_rows = 1 + len(data_rows) + len(totals_list)
        aligns = col_aligns or [WD_ALIGN_PARAGRAPH.LEFT] * n_cols

        table = self.doc.add_table(rows=n_rows, cols=n_cols)
        configure_table_xml(
            table,
            col_widths,
            bordered=bordered,
            border_color=border_color,
            cell_pad_v_dxa=pad_v_dxa,
            cell_pad_h_dxa=95,
        )

        grid_cells: list[list[str | None]] = []
        merges: list[list[int]] = []

        # Header row
        set_row_cant_split(table.rows[0])
        for c_idx, h_text in enumerate(headers):
            self._populate_cell(
                table.cell(0, c_idx),
                h_text,
                col_widths[c_idx],
                bold=True,
                align=aligns[c_idx],
                color_rgb=header_text_rgb if header_text_rgb is not None else self.text_rgb,
                fill_hex=header_fill_hex,
            )
        grid_cells.append(list(headers))

        # Data rows
        for idx, row_vals in enumerate(data_rows):
            r_idx = 1 + idx
            set_row_cant_split(table.rows[r_idx])
            is_last = bold_last_data_row and (idx == len(data_rows) - 1)
            row_fill = None
            if is_last and last_row_fill_hex is not None:
                row_fill = last_row_fill_hex
            elif stripe_fill_hex is not None and (idx % 2 == 1) and not is_last:
                row_fill = stripe_fill_hex
            for c_idx, val in enumerate(row_vals):
                self._populate_cell(
                    table.cell(r_idx, c_idx),
                    val,
                    col_widths[c_idx],
                    bold=is_last,
                    align=aligns[c_idx],
                    fill_hex=row_fill,
                )
            grid_cells.append(list(row_vals))

        # Merged totals rows (each is label merged across merge_span cols + value in last col)
        for t_idx, (t_label, t_val, merge_span, t_bold) in enumerate(totals_list):
            r_idx = 1 + len(data_rows) + t_idx
            set_row_cant_split(table.rows[r_idx])
            merged_cell = table.cell(r_idx, 0)
            if merge_span > 1:
                merged_cell.merge(table.cell(r_idx, merge_span - 1))
                merges.append([r_idx, 0, 1, merge_span])
            merged_cell.text = ""
            t_fill = last_row_fill_hex if t_bold else None
            self._populate_cell(
                merged_cell,
                t_label,
                sum(col_widths[:merge_span]),
                bold=t_bold,
                align=WD_ALIGN_PARAGRAPH.RIGHT,
                fill_hex=t_fill,
            )
            val_col = merge_span
            self._populate_cell(
                table.cell(r_idx, val_col),
                t_val,
                col_widths[val_col],
                bold=t_bold,
                align=WD_ALIGN_PARAGRAPH.RIGHT,
                fill_hex=t_fill,
            )
            row_grid: list[str | None] = [t_label] + [None] * (merge_span - 1) + [t_val]
            grid_cells.append(row_grid)
            self.truth["fields"].append(
                {"key": t_label, "value": t_val, "kind": "text", "in_table": True}
            )

        self.truth["tables"].append(
            {
                "caption": caption,
                "header_rows": 1,
                "cells": grid_cells,
                "merges": merges,
            }
        )

    def add_checkbox_grid_table(
        self,
        headers: list[str],
        rows: list[tuple[str, list[bool], str]],
        col_widths: list[float],
        header_fill_hex: str = "EAEAEA",
        border_color: str = "999999",
        pad_v_dxa: int = 75,
    ) -> None:
        """Room-by-room table: col 0 = label, middle cols = checkboxes, last col = notes."""
        n_cols = len(headers)
        n_rows = 1 + len(rows)
        table = self.doc.add_table(rows=n_rows, cols=n_cols)
        configure_table_xml(
            table,
            col_widths,
            bordered=True,
            border_color=border_color,
            cell_pad_v_dxa=pad_v_dxa,
            cell_pad_h_dxa=85,
        )

        grid_cells: list[list[str | None]] = []

        # Header row
        set_row_cant_split(table.rows[0])
        for c_idx, h_text in enumerate(headers):
            align = (
                WD_ALIGN_PARAGRAPH.CENTER
                if 0 < c_idx < n_cols - 1
                else WD_ALIGN_PARAGRAPH.LEFT
            )
            self._populate_cell(
                table.cell(0, c_idx),
                h_text,
                col_widths[c_idx],
                bold=True,
                align=align,
                fill_hex=header_fill_hex,
            )
        grid_cells.append(list(headers))

        # Body rows
        for idx, (room_name, checks, notes) in enumerate(rows):
            r_idx = 1 + idx
            set_row_cant_split(table.rows[r_idx])
            row_grid: list[str | None] = []

            self._populate_cell(
                table.cell(r_idx, 0),
                room_name,
                col_widths[0],
                bold=True,
            )
            row_grid.append(room_name)

            for cb_offset, is_checked in enumerate(checks):
                c_idx = 1 + cb_offset
                glyph = CHECKBOX_CHECKED if is_checked else CHECKBOX_UNCHECKED
                self._populate_cell(
                    table.cell(r_idx, c_idx),
                    glyph,
                    col_widths[c_idx],
                    align=WD_ALIGN_PARAGRAPH.CENTER,
                )
                # Checkbox glyphs are omitted from table cell text in ground truth.
                row_grid.append("")
                self.truth["checkboxes"].append(
                    {"checked": is_checked, "in_table": True}
                )

            self._populate_cell(
                table.cell(r_idx, n_cols - 1),
                notes,
                col_widths[n_cols - 1],
            )
            row_grid.append(notes)
            grid_cells.append(row_grid)

        self.truth["tables"].append(
            {
                "caption": None,
                "header_rows": 1,
                "cells": grid_cells,
                "merges": [],
            }
        )

    def save(self, out_dir: Path) -> None:
        docx_path = out_dir / f"{self.name}.{EXT}"
        truth_path = out_dir / f"{self.name}.truth.json"
        self.doc.save(str(docx_path))
        with truth_path.open("w", encoding="utf-8") as fh:
            json.dump(self.truth, fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def build_supplier_quality_audit(out_dir: Path) -> None:
    """Document 1: Arial, 2 pages."""
    data = {
        "title": "Supplier Quality Audit Report",
        "auditor_details": [
            ("Audit Reference:", "SQA-2026-0418"),
            ("Supplier Name:", "Veridian Precision Components Ltd."),
            ("Facility Address:", "4120 Industrial Parkway, Columbus, OH 43228"),
            ("Lead Auditor:", "Clara Jensen"),
            ("Audit Date:", "April 14, 2026"),
            ("Audit Scope:", "ISO 9001:2015 Incoming Inspection, Calibration, and Lot Traceability"),
        ],
        "findings_intro": (
            "An on-site quality management audit was conducted across receiving inspection, "
            "CNC machining, metrology, and final packaging. Nine observations requiring formal "
            "remediation are recorded below."
        ),
        "findings_headers": ["Clause", "Finding", "Severity", "Due date"],
        "findings_rows": [
            [
                "7.1.5.2",
                "Three digital micrometers in CNC Cell B displayed expired calibration stickers "
                "from February 2026, and no out-of-tolerance impact assessment was documented "
                "for stainless housing batches measured since expiration.",
                "Major",
                "2026-05-05",
            ],
            [
                "7.2",
                "Training matrices for second-shift incoming inspectors did not include current "
                "proficiency records for optical comparator measurements introduced after the "
                "January 2026 fixture upgrade.",
                "Minor",
                "2026-05-19",
            ],
            [
                "7.5.3.2",
                "Work instruction WI-408 at Assembly Station 4 remained at Revision C while the "
                "controlled engineering repository had superseded the procedure with Revision E "
                "two months earlier.",
                "Major",
                "2026-05-01",
            ],
            [
                "8.4.2",
                "Certificates of analysis for raw aluminum bar stock from two Tier-2 mills were "
                "archived without verifying chemical composition values against the purchase "
                "specification tolerances.",
                "Minor",
                "2026-05-26",
            ],
            [
                "8.5.1",
                "Preventive maintenance logs for Press Line 2 omitted hydraulic pressure checks "
                "during weeks 10 and 11, leaving gaps in routine equipment verification evidence "
                "prior to high-volume production runs.",
                "Minor",
                "2026-05-22",
            ],
            [
                "8.5.2",
                "Two pallets of anodized brackets awaiting final coating inspection lacked "
                "traveler tags linking the parts to heat lot numbers, creating a traceability "
                "break between anodizing and pack-out.",
                "Major",
                "2026-05-08",
            ],
            [
                "8.5.4",
                "Humidity monitoring charts inside the precision bearing storage cabinet were "
                "not reviewed weekly as mandated by SOP-119, and one excursion above 60 percent "
                "relative humidity went uninvestigated.",
                "Observation",
                "2026-06-02",
            ],
            [
                "8.7.1",
                "The quarantine cage in Receiving Bay 1 remained unlocked during audit walkthroughs "
                "and contained four unmarked cartons of rejected fasteners alongside approved "
                "customer return stock.",
                "Major",
                "2026-04-30",
            ],
            [
                "10.2.1",
                "Closure packages for two prior corrective actions lacked objective effectiveness "
                "verification data after 60 days of operation, relying solely on supervisor "
                "verbal confirmation.",
                "Minor",
                "2026-05-29",
            ],
        ],
        "corrective_actions": [
            "Quarantine all measuring instruments with expired calibration dates, complete retroactive product impact reviews, and deploy automated 14-day advance alerts in the metrology database.",
            "Remove obsolete hardcopy work instructions from all manufacturing cells and implement barcode revision checks at the start of every shift.",
            "Install keycard access control on the Receiving Bay 1 quarantine cage and apply red non-conforming disposition tags to every segregated carton.",
            "Require incoming quality technicians to verify mill certificate chemistry against drawing limits before releasing raw material lots into ERP inventory.",
            "Update the corrective action closure checklist to mandate documented 60-day audit sampling before any major or minor finding may be marked closed.",
        ],
        "signoff_rows": [
            [("Audit Lead Approval:", "Clara Jensen, Principal Quality Auditor")],
            [("Supplier Representative:", "Marcus Thorne, Director of Quality Assurance")],
            [("Sign-Off Date:", "April 21, 2026")],
        ],
    }

    b = DocumentBuilder(
        name="supplier_quality_audit",
        font_name="Arial",
        body_pt=11.0,
        table_pt=10.5,
        accent_hex="1B365D",
        margin_tb=0.75,
        margin_lr=0.75,
        title_pt=16.5,
        h1_pt=13.0,
    )
    b.add_heading(data["title"], level=0)
    for k, v in data["auditor_details"]:
        b.add_kv_line(k, v, space_after=2.5)

    b.add_heading("Audit Findings", level=1, space_before=10.0)
    b.add_paragraph(data["findings_intro"], space_after=6.0)
    b.add_data_table(
        headers=data["findings_headers"],
        data_rows=data["findings_rows"],
        col_widths=[0.85, 4.15, 0.95, 1.05],
        bordered=True,
        header_fill_hex="DCE6F1",
        stripe_fill_hex="F7F9FC",
        border_color="9EB3C8",
        col_aligns=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
        pad_v_dxa=85,
    )

    b.add_heading("Corrective Actions", level=1, space_before=12.0)
    b.add_list(data["corrective_actions"], ordered=True, space_after=5.0)

    b.add_heading("Audit Sign-Off", level=1, space_before=12.0)
    b.add_kv_table(
        rows=data["signoff_rows"],
        col_widths=[2.15, 4.85],
        bordered=False,
        bold_labels=True,
        pad_v_dxa=75,
    )
    b.save(out_dir)


def build_hotel_booking_confirmation(out_dir: Path) -> None:
    """Document 2: Arial, 1 page."""
    line_items = [
        ("2026-05-12", "Deluxe Harbor King - Night 1", 1, 240.00),
        ("2026-05-13", "Deluxe Harbor King - Night 2", 1, 240.00),
        ("2026-05-14", "Deluxe Harbor King - Night 3", 1, 260.00),
        ("2026-05-15", "Deluxe Harbor King - Night 4", 1, 260.00),
        ("2026-05-12", "Daily Breakfast Package", 4, 35.00),
        ("2026-05-12", "Valet Parking Pass", 4, 40.00),
    ]
    charge_rows = []
    subtotal = 0.0
    for dt, desc, nights, rate in line_items:
        amount = nights * rate
        subtotal += amount
        charge_rows.append(
            [dt, desc, str(nights), f"${rate:,.2f}", f"${amount:,.2f}"]
        )
    tax = round(subtotal * 0.12, 2)
    total = round(subtotal + tax, 2)

    data = {
        "title": "Hotel Booking Confirmation",
        "property_line": "Harborview Grand Hotel - 850 Embarcadero Way, Seattle, WA 98101 | Tel: (206) 555-0148",
        "guest_rows": [
            [("Guest Name", "Elena Rostova"), ("Confirmation Number", "HVG-784920")],
            [("Check-In Date", "May 12, 2026"), ("Check-Out Date", "May 16, 2026")],
            [("Room Type", "Deluxe Harbor King"), ("Guests", "2 Adults")],
            [("Loyalty Tier", "Gold Member"), ("Booking Channel", "Direct Corporate")],
        ],
        "charges_headers": ["Date", "Description", "Nights", "Rate", "Amount"],
        "charges_rows": charge_rows,
        "totals_rows": [
            ("Subtotal", f"${subtotal:,.2f}", 4, False),
            ("Tax", f"${tax:,.2f}", 4, False),
            ("Total", f"${total:,.2f}", 4, True),
        ],
        "preferences": [
            ("High floor", True),
            ("Non-smoking", True),
            ("Feather-free pillows", False),
            ("Late check-out", False),
        ],
        "blanks": [
            "Guest signature:",
            "Date signed:",
        ],
    }

    b = DocumentBuilder(
        name="hotel_booking_confirmation",
        font_name="Arial",
        body_pt=10.5,
        table_pt=10.5,
        accent_hex="0F4C5C",
        margin_tb=0.65,
        margin_lr=0.65,
        title_pt=16.5,
        h1_pt=12.5,
    )
    b.add_heading(data["title"], level=0, space_after=4.0)
    b.add_paragraph(
        data["property_line"],
        italic=True,
        space_after=10.0,
        color_rgb=hex_to_rgb("4A5568"),
    )

    b.add_kv_table(
        rows=data["guest_rows"],
        col_widths=[1.50, 2.10, 1.55, 2.05],
        bordered=True,
        bold_labels=True,
        label_fill_hex="EDF6F7",
        border_color="C7D8DC",
        pad_v_dxa=65,
    )

    b.add_heading("Summary of Charges", level=1, space_before=12.0, space_after=5.0)
    b.add_data_table(
        headers=data["charges_headers"],
        data_rows=data["charges_rows"],
        col_widths=[1.10, 3.20, 0.70, 1.05, 1.15],
        bordered=True,
        header_fill_hex="0F4C5C",
        header_text_rgb=RGBColor(255, 255, 255),
        stripe_fill_hex="F7FAFA",
        border_color="B8CFD4",
        col_aligns=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
        last_row_fill_hex="E6F2F4",
        totals_rows=data["totals_rows"],
        pad_v_dxa=60,
    )

    b.add_heading("Stay Preferences", level=1, space_before=12.0, space_after=5.0)
    b.add_checkbox_row_inline(data["preferences"], separator="    ", space_after=10.0)

    b.add_paragraph(
        "By signing below, the guest acknowledges the cancellation window of 48 hours prior to arrival "
        "and authorizes incidental charges to the card on file.",
        space_after=8.0,
    )
    for blank_label in data["blanks"]:
        b.add_blank_line(blank_label, underscores=30, space_before=6.0, space_after=6.0)

    b.save(out_dir)


def build_research_grant_summary(out_dir: Path) -> None:
    """Document 3: Times New Roman, 2 pages."""
    budget_items = [
        ("Principal Investigator Salary", 48000, 49500),
        ("Graduate Research Assistants", 36000, 37200),
        ("Field Telemetry Hardware", 28500, 12400),
        ("Cloud Compute and Storage", 9600, 10800),
        ("Site Travel and Conferences", 6400, 7100),
        ("Institutional Indirect Costs", 19200, 17500),
    ]
    budget_rows = []
    sum_y1 = 0
    sum_y2 = 0
    for cat, y1, y2 in budget_items:
        sum_y1 += y1
        sum_y2 += y2
        budget_rows.append([cat, f"${y1:,.0f}", f"${y2:,.0f}", f"${y1 + y2:,.0f}"])
    budget_rows.append(
        ["Total", f"${sum_y1:,.0f}", f"${sum_y2:,.0f}", f"${sum_y1 + sum_y2:,.0f}"]
    )

    data = {
        "title": "Research Grant Summary: Coastal Microgrid Resilience",
        "abstract": (
            "Coastal distribution feeders face compounding outage risks from salt-air insulator "
            "degradation, extreme wind gusts, and tidal substation flooding. This two-year applied "
            "research program develops an edge-assisted microgrid dispatch architecture capable of "
            "islanding critical municipal facilities within 150 milliseconds of upstream fault "
            "detection. Working with two coastal utility cooperatives in Oregon, the research team "
            "will instrument twelve distribution feeders, calibrate probabilistic outage forecasts, "
            "and release open-source controller firmware validated under hardware-in-the-loop storm "
            "scenarios."
        ),
        "scope_intro": (
            "The investigation integrates high-frequency electrical telemetry with local meteorological "
            "measurements to anticipate feeder instability before protective relays lock out. Rather "
            "than relying on centralized cloud polling that often degrades during severe storms, "
            "inference models will execute directly on hardened substation gateways."
        ),
        "field_sensors_text": (
            "Twelve three-phase phasor measurement nodes and six corrosive-aerosol weather stations "
            "will be installed along coastal feeders serving emergency shelters, water treatment pumps, "
            "and community clinics. Each node streams synchronized voltage, current, and harmonic "
            "signatures at 120 samples per second over dual-path cellular and licensed radio links, "
            "storing 72 hours of encrypted ring-buffer history locally."
        ),
        "modeling_text": (
            "Historical fault logs spanning eight winter storm seasons will be paired with real-time "
            "impedance drift indicators to train gradient-boosted survival models for component "
            "failure probability. When feeder risk exceeds operational thresholds, the microgrid "
            "controller pre-charges battery inverters and balances phase loads to ensure seamless "
            "transition into autonomous island mode without shedding critical life-safety circuits."
        ),
        "budget_intro": (
            "Direct and indirect costs are allocated across two 12-month performance periods to align "
            "hardware procurement with Year 1 installation and software validation with Year 2 field "
            "trials."
        ),
        "budget_headers": ["Category", "Year 1", "Year 2", "Total"],
        "budget_rows": budget_rows,
        "milestones": [
            "Complete utility interconnection safety agreements and finalize feeder instrumentation schematics by Month 3.",
            "Procure, bench-calibrate, and weatherproof all twelve phasor telemetry units and six aerosol sensor assemblies by Month 6.",
            "Deploy field sensors across both coastal utility territories and validate continuous data ingestion pipelines by Month 10.",
            "Publish Version 1.0 of the feeder fault survival model and benchmark sub-200 millisecond islanding latency by Month 15.",
            "Execute two live switchover drills with municipal emergency management partners during winter storm readiness exercises by Month 20.",
            "Deliver the final technical report, open-source controller repository, and peer-reviewed journal manuscript by Month 24.",
        ],
        "investigator_details": [
            ("Grant Identifier:", "NSF-CMR-2026-0891"),
            ("Principal Investigator:", "Dr. Nathaniel Brooks"),
            ("Co-Investigator:", "Prof. Mei-Ling Zhou"),
            (
                "Host Institution:",
                "Pacific Northwest Institute of Marine and Energy Systems, Department of Electrical "
                "and Computer Engineering, 1400 University Boulevard, Portland, OR 97201",
            ),
            ("Sponsor Program:", "Resilient Grid Infrastructure Initiative"),
            ("Performance Period:", "July 1, 2026 to June 30, 2028"),
        ],
    }

    b = DocumentBuilder(
        name="research_grant_summary",
        font_name="Times New Roman",
        body_pt=11.5,
        table_pt=10.5,
        accent_hex="6B1D1D",
        margin_tb=0.85,
        margin_lr=0.85,
        title_pt=16.0,
        h1_pt=13.5,
        h2_pt=12.0,
    )
    b.add_heading(data["title"], level=0, space_after=8.0)
    b.add_paragraph(data["abstract"], space_after=8.0, line_spacing=1.18)

    b.add_heading("Project Scope and Methodology", level=1)
    b.add_paragraph(data["scope_intro"], space_after=6.0, line_spacing=1.18)

    b.add_heading("Field Sensor Deployment", level=2)
    b.add_paragraph(data["field_sensors_text"], space_after=6.0, line_spacing=1.18)

    b.add_heading("Predictive Outage Modeling", level=2)
    b.add_paragraph(data["modeling_text"], space_after=8.0, line_spacing=1.18)

    b.add_heading("Budget Allocation", level=1)
    b.add_paragraph(data["budget_intro"], space_after=6.0, line_spacing=1.15)
    b.add_data_table(
        headers=data["budget_headers"],
        data_rows=data["budget_rows"],
        col_widths=[3.20, 1.20, 1.20, 1.20],
        bordered=True,
        header_fill_hex="F2E6E6",
        border_color="BFA6A6",
        col_aligns=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
        bold_last_data_row=True,
        last_row_fill_hex="F9F2F2",
        pad_v_dxa=70,
    )

    b.add_heading("Project Milestones", level=1, space_before=12.0)
    b.add_list(data["milestones"], ordered=False, space_after=5.0)

    b.add_heading("Investigator Details", level=1, space_before=12.0)
    for k, v in data["investigator_details"]:
        b.add_kv_line(k, v, space_after=4.0)

    b.save(out_dir)


def build_tenancy_inspection_report(out_dir: Path) -> None:
    """Document 4: Times New Roman, 1 page."""
    data = {
        "title": "Residential Tenancy Inspection Report",
        "property_details": [
            ("Property Address:", "218 Maplewood Terrace, Apt 4B, Austin, TX 78704"),
            ("Inspection Type:", "Move-In Condition Audit"),
            ("Inspection Date:", "March 28, 2026"),
            ("Landlord Name:", "Arthur Pendelton"),
            ("Tenant Name:", "Priya Nair"),
        ],
        "room_headers": ["Room", "Good", "Fair", "Poor", "Notes"],
        "room_rows": [
            ("Entryway", [True, False, False], "Front deadbolt operates smoothly; hardwood flooring clean."),
            ("Living Room", [True, False, False], "Freshly painted walls; window blinds intact on both frames."),
            ("Kitchen", [False, True, False], "Minor scuff on lower sink cabinet door; all appliances tested."),
            ("Primary Bedroom", [True, False, False], "Carpet freshly steam-cleaned; closet sliding doors aligned."),
            ("Second Bedroom", [True, False, False], "No wall marks; ceiling fan and overhead dimmer functional."),
            ("Main Bathroom", [False, True, False], "Light grout wear near shower corner; exhaust fan clear."),
            ("Utility Balcony", [False, False, True], "Exterior railing paint peeling; maintenance scheduled for April."),
        ],
        "declaration": (
            "Both parties confirm that this report accurately records the condition of the premises "
            "at handover and serves as the baseline for end-of-lease deposit assessment."
        ),
        "signature_grid": [
            [("Landlord signature:", "", "blank"), ("Tenant signature:", "", "blank")],
            [("Landlord date:", "", "blank"), ("Tenant date:", "", "blank")],
        ],
    }

    b = DocumentBuilder(
        name="tenancy_inspection_report",
        font_name="Times New Roman",
        body_pt=10.5,
        table_pt=10.5,
        accent_hex="222222",
        margin_tb=0.65,
        margin_lr=0.65,
        title_pt=16.0,
        h1_pt=12.5,
        title_rule=True,
    )
    b.add_heading(data["title"], level=0, align=WD_ALIGN_PARAGRAPH.CENTER, space_after=8.0)

    for k, v in data["property_details"]:
        b.add_kv_line(k, v, space_after=2.5)

    b.add_heading("Room-by-Room Condition Checklist", level=1, space_before=10.0, space_after=5.0)
    b.add_checkbox_grid_table(
        headers=data["room_headers"],
        rows=data["room_rows"],
        col_widths=[1.35, 0.65, 0.65, 0.65, 3.90],
        header_fill_hex="EAEAEA",
        border_color="8C8C8C",
        pad_v_dxa=75,
    )

    b.add_checkbox_line(data["declaration"], checked=True, space_before=10.0, space_after=8.0)

    b.add_heading("Signatures", level=1, space_before=8.0, space_after=5.0)
    b.add_inline_kv_table(
        rows=data["signature_grid"],
        col_widths=[3.60, 3.60],
        bordered=False,
        underscores=16,
        bold_labels=True,
        pad_v_dxa=90,
    )

    b.save(out_dir)


def build_product_return_form(out_dir: Path) -> None:
    """Document 5: Aptos, 1 page."""
    return_items = [
        ("NP-KB-204", "Wireless Mechanical Keyboard (Tactile)", 1, 89.50),
        ("NP-MS-118", "Ergonomic Vertical Mouse", 2, 37.00),
        ("NP-HB-042", "USB-C 7-Port Aluminum Hub", 1, 45.00),
        ("NP-CB-310", "Braided USB-C Power Cable (2 m)", 3, 8.00),
        ("NP-PD-088", "Under-Desk Cable Management Tray", 1, 32.00),
    ]
    item_rows = []
    total_refund = 0.0
    for sku, item_name, qty, unit_price in return_items:
        refund = qty * unit_price
        total_refund += refund
        item_rows.append([sku, item_name, str(qty), f"${refund:,.2f}"])

    data = {
        "title": "Product Return Authorization Form",
        "customer_grid": [
            [("Customer Name:", "Hannah Alverez", "text"), ("Order Number:", "ORD-88421", "text")],
            [("Email Address:", "h.alverez@northpine.example", "text"), ("Purchase Date:", "March 14, 2026", "text")],
            [("Phone Number:", "(503) 555-0194", "text"), ("RMA Number:", "RMA-2026-4109", "text")],
        ],
        "return_reasons": [
            ("Item arrived damaged in transit", False),
            ("Incorrect model or specification shipped", True),
            ("Missing accessories or documentation", False),
            ("Product did not match online description", False),
            ("No longer needed within return window", False),
        ],
        "items_headers": ["SKU", "Item", "Qty", "Refund"],
        "items_rows": item_rows,
        "totals_rows": [
            ("Total refund", f"${total_refund:,.2f}", 3, True),
        ],
        "signature_label": "Customer signature:",
    }

    b = DocumentBuilder(
        name="product_return_form",
        font_name="Aptos",
        body_pt=10.5,
        table_pt=10.5,
        accent_hex="2B3A67",
        margin_tb=0.65,
        margin_lr=0.65,
        title_pt=16.5,
        h1_pt=12.5,
    )
    b.add_heading(data["title"], level=0, space_after=8.0)

    b.add_inline_kv_table(
        rows=data["customer_grid"],
        col_widths=[3.75, 3.45],
        bordered=False,
        bold_labels=True,
        pad_v_dxa=55,
    )

    b.add_heading("Reason for Return", level=1, space_before=12.0, space_after=4.0)
    for label, checked in data["return_reasons"]:
        b.add_checkbox_line(label, checked=checked, space_before=1.5, space_after=2.5)

    b.add_heading("Returned Items", level=1, space_before=12.0, space_after=5.0)
    b.add_data_table(
        headers=data["items_headers"],
        data_rows=data["items_rows"],
        col_widths=[1.25, 3.85, 0.80, 1.30],
        bordered=True,
        header_fill_hex="E8ECF5",
        stripe_fill_hex="F9FAFD",
        border_color="B7C2DB",
        col_aligns=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
        last_row_fill_hex="E8ECF5",
        totals_rows=data["totals_rows"],
        pad_v_dxa=70,
    )

    b.add_paragraph(
        "Please include this form inside the return parcel. Refunds are issued to the original "
        "payment method within five business days of warehouse inspection.",
        space_before=10.0,
        space_after=8.0,
    )
    b.add_blank_line(data["signature_label"], underscores=32, space_before=6.0, space_after=4.0)

    b.save(out_dir)


def build_weekly_status_report(out_dir: Path) -> None:
    """Document 6: Aptos, 2 pages."""
    data = {
        "title": "Weekly Program Status Report: Core Ledger Migration",
        "exec_summary": (
            "Program health remains Green for Week 14 of the Core Ledger Migration. The parallel "
            "settlement shadow run processed 1.42 million daily journal entries with zero balance "
            "discrepancies across retail and commercial accounts. Database failover drills in the "
            "staging region completed inside the four-minute recovery objective, keeping the May "
            "production cutover window on schedule."
        ),
        "tasks_intro": (
            "Ten active workstream deliverables are tracked across platform engineering, treasury "
            "reconciliation, and security assurance. Status values reflect progress verified during "
            "the Friday readiness review."
        ),
        "tasks_headers": ["Task", "Owner", "Status", "Due"],
        "tasks_rows": [
            ["Complete 12-month historical journal backfill for Region West", "Devon Patel", "Completed", "2026-04-10"],
            ["Validate end-of-day trial balance parity across 18 currency books", "Sonia Lindqvist", "In Progress", "2026-04-17"],
            ["Finalize IAM least-privilege roles for settlement batch workers", "Kenji Takahashi", "Completed", "2026-04-11"],
            ["Run peak-load stress test at 3x month-end posting throughput", "Alicia Romero", "In Progress", "2026-04-18"],
            ["Reconcile exception queues for reversed wire transfers", "Owen Gallagher", "At Risk", "2026-04-16"],
            ["Sign off regulatory audit log retention encryption policies", "Farah Al-Mansoor", "Completed", "2026-04-12"],
            ["Deploy automated schema drift checks to staging CI pipeline", "Devon Patel", "Completed", "2026-04-13"],
            ["Train treasury operations staff on new dispute adjustment console", "Sonia Lindqvist", "Scheduled", "2026-04-22"],
            ["Complete penetration test remediation for partner webhook gateway", "Kenji Takahashi", "In Progress", "2026-04-19"],
            ["Publish cutover runbook and rollback decision checkpoints", "Alicia Romero", "Scheduled", "2026-04-24"],
        ],
        "risks_intro": (
            "Four delivery risks are actively monitored with assigned mitigation owners. Two high-impact "
            "items require cross-team sign-off before the change freeze begins."
        ),
        "risks": [
            "Legacy wire-reversal error codes are inconsistently mapped in downstream statements.",
            (
                "Third-party clearinghouse sandbox maintenance scheduled for next weekend may compress "
                "the final end-to-end settlement soak test window unless synthetic replay fixtures are "
                "approved by compliance before Wednesday."
            ),
            "Month-end reporting queries exhibit elevated read latency during concurrent batch exports.",
            (
                "Pending security review comments on the partner webhook mutual-TLS certificate rotation "
                "script could delay staging sign-off if key vault automation is not verified across "
                "both failover availability zones."
            ),
        ],
        "next_steps_intro": (
            "Engineering and operations leads will prioritize the following five actions during Week 15 "
            "to close remaining staging exit criteria."
        ),
        "next_steps": [
            "Resolve the reversed wire exception mapping defect and rerun the 30-day parity suite.",
            "Execute the 3x peak-load benchmark and archive latency histograms for capacity sign-off.",
            "Approve synthetic clearinghouse replay payloads with compliance ahead of weekend maintenance.",
            "Close all remaining webhook gateway penetration test findings and retest mutual-TLS rotation.",
            "Conduct a tabletop walkthrough of the production cutover runbook with treasury and SRE leads.",
        ],
        "metrics_intro": (
            "Weekly delivery indicators compare current sprint throughput and quality telemetry against "
            "the prior reporting period to verify stabilization ahead of cutover."
        ),
        "metrics_caption": "Table 2: Weekly Delivery Metrics",
        "metrics_headers": ["Metric", "This week", "Last week"],
        "metrics_rows": [
            ["Completed Story Points", "42", "38"],
            ["Reconciliation Match Rate", "99.94%", "99.81%"],
            ["Open High-Severity Defects", "2", "5"],
            ["Automated Regression Pass Rate", "98.6%", "97.4%"],
        ],
    }

    b = DocumentBuilder(
        name="weekly_status_report",
        font_name="Aptos",
        body_pt=11.0,
        table_pt=10.5,
        accent_hex="1F4E79",
        margin_tb=0.80,
        margin_lr=0.75,
        title_pt=16.5,
        h1_pt=13.0,
    )
    b.add_heading(data["title"], level=0, space_after=8.0)

    b.add_heading("Executive Summary", level=1)
    b.add_paragraph(data["exec_summary"], space_after=6.0)

    b.add_heading("Active Workstream Tasks", level=1)
    b.add_paragraph(data["tasks_intro"], space_after=6.0)
    b.add_data_table(
        headers=data["tasks_headers"],
        data_rows=data["tasks_rows"],
        col_widths=[3.45, 1.35, 1.15, 1.05],
        bordered=True,
        header_fill_hex="D9E2F3",
        stripe_fill_hex="F7F9FC",
        border_color="9FB4D9",
        col_aligns=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
        pad_v_dxa=72,
    )

    b.add_heading("Key Risks and Mitigations", level=1, space_before=12.0)
    b.add_paragraph(data["risks_intro"], space_after=5.0)
    b.add_list(data["risks"], ordered=False, space_after=5.0)

    b.add_heading("Next Steps", level=1, space_before=10.0)
    b.add_paragraph(data["next_steps_intro"], space_after=5.0)
    b.add_list(data["next_steps"], ordered=True, space_after=4.5)

    b.add_heading("Delivery Metrics", level=1, space_before=10.0)
    b.add_paragraph(data["metrics_intro"], space_after=4.0)
    b.add_data_table(
        headers=data["metrics_headers"],
        data_rows=data["metrics_rows"],
        col_widths=[3.60, 1.70, 1.70],
        bordered=False,
        caption=data["metrics_caption"],
        col_aligns=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
        pad_v_dxa=65,
    )

    b.save(out_dir)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_holdout_e.py OUTPUT_DIR\n")
        return 1

    out_dir = Path(argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        build_supplier_quality_audit,
        build_hotel_booking_confirmation,
        build_research_grant_summary,
        build_tenancy_inspection_report,
        build_product_return_form,
        build_weekly_status_report,
    ]
    for fn in builders:
        fn(out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
