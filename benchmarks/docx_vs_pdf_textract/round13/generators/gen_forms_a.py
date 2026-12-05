#!/usr/bin/env python3
"""Generate realistic .docx form documents and matching .truth.json ground truth."""

from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import sys

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


CHECKBOX_UNCHECKED = "\u2610"
CHECKBOX_CHECKED = "\u2612"


def checkbox_text(checked: bool, label: str) -> str:
    glyph = CHECKBOX_CHECKED if checked else CHECKBOX_UNCHECKED
    return f"{glyph} {label}"


def strip_checkbox_glyphs(text: str) -> str:
    cleaned = text.replace(CHECKBOX_CHECKED, "").replace(CHECKBOX_UNCHECKED, "")
    return " ".join(cleaned.split())


def join_lines(text: str) -> str:
    return " ".join(part.strip() for part in text.splitlines() if part.strip())


def format_currency(amount: Decimal) -> str:
    quantized = amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return f"${quantized:,.2f}"


def hex_to_rgb(hex_color: str) -> RGBColor:
    clean = hex_color.lstrip("#")
    return RGBColor(int(clean[0:2], 16), int(clean[2:4], 16), int(clean[4:6], 16))


def set_rfonts(rpr, font_name: str) -> None:
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:ascii"), font_name)
    rfonts.set(qn("w:hAnsi"), font_name)
    rfonts.set(qn("w:cs"), font_name)


def style_run(
    run,
    font_name: str,
    size_pt: float,
    bold: bool = False,
    italic: bool = False,
    color_hex: str | None = None,
) -> None:
    run.font.name = font_name
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    if color_hex:
        run.font.color.rgb = hex_to_rgb(color_hex)
    set_rfonts(run._r.get_or_add_rPr(), font_name)


def set_paragraph_bottom_border(paragraph, color_hex: str, size_eighths: int = 12) -> None:
    ppr = paragraph._p.get_or_add_pPr()
    existing = ppr.find(qn("w:pBdr"))
    if existing is not None:
        ppr.remove(existing)
    pbdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), str(size_eighths))
    bottom.set(qn("w:space"), "4")
    bottom.set(qn("w:color"), color_hex.lstrip("#"))
    pbdr.append(bottom)
    ppr.append(pbdr)


def set_cell_shading(cell, fill_hex: str) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    existing = tcpr.find(qn("w:shd"))
    if existing is not None:
        tcpr.remove(existing)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex.lstrip("#"))
    tcpr.append(shd)


def set_cell_width(cell, width_inches: float) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    existing = tcpr.find(qn("w:tcW"))
    if existing is not None:
        tcpr.remove(existing)
    tcw = OxmlElement("w:tcW")
    tcw.set(qn("w:w"), str(int(round(width_inches * 1440))))
    tcw.set(qn("w:type"), "dxa")
    tcpr.insert(0, tcw)


def set_cell_borders(cell, edges: dict[str, tuple[str, int, str]]) -> None:
    tcpr = cell._tc.get_or_add_tcPr()
    existing = tcpr.find(qn("w:tcBorders"))
    if existing is not None:
        tcpr.remove(existing)
    borders = OxmlElement("w:tcBorders")
    for side in ("top", "left", "bottom", "right"):
        if side in edges:
            val, sz, color = edges[side]
            el = OxmlElement(f"w:{side}")
            el.set(qn("w:val"), val)
            el.set(qn("w:sz"), str(sz))
            el.set(qn("w:space"), "0")
            el.set(qn("w:color"), color.lstrip("#"))
            borders.append(el)
    tcpr.append(borders)


def configure_table_layout(
    table,
    col_widths_in: list[float],
    border_style: str = "grid",
    border_color: str = "B0BEC5",
    cell_pad_tb_pt: float = 3.5,
    cell_pad_lr_pt: float = 6.0,
) -> None:
    table.alignment = WD_TABLE_ALIGNMENT.LEFT
    table.autofit = False

    tbl = table._tbl
    tblpr = tbl.tblPr

    total_dxa = int(round(sum(col_widths_in) * 1440))
    for tag in ("w:tblW", "w:tblBorders", "w:tblLayout", "w:tblCellMar"):
        existing = tblpr.find(qn(tag))
        if existing is not None:
            tblpr.remove(existing)

    tblw = OxmlElement("w:tblW")
    tblw.set(qn("w:w"), str(total_dxa))
    tblw.set(qn("w:type"), "dxa")
    tblpr.append(tblw)

    borders = OxmlElement("w:tblBorders")
    clean_color = border_color.lstrip("#")
    if border_style == "none":
        edge_map = {
            side: ("none", "0", "auto")
            for side in ("top", "left", "bottom", "right", "insideH", "insideV")
        }
    elif border_style == "horizontal":
        edge_map = {
            "top": ("single", "6", clean_color),
            "bottom": ("single", "6", clean_color),
            "left": ("none", "0", "auto"),
            "right": ("none", "0", "auto"),
            "insideH": ("single", "4", clean_color),
            "insideV": ("none", "0", "auto"),
        }
    else:
        edge_map = {
            side: ("single", "4", clean_color)
            for side in ("top", "left", "bottom", "right", "insideH", "insideV")
        }

    for side, (val, sz, color) in edge_map.items():
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:val"), val)
        el.set(qn("w:sz"), sz)
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), color)
        borders.append(el)
    tblpr.append(borders)

    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tblpr.append(layout)

    cell_mar = OxmlElement("w:tblCellMar")
    tb_dxa = str(int(round(cell_pad_tb_pt * 20)))
    lr_dxa = str(int(round(cell_pad_lr_pt * 20)))
    for side, val in (("top", tb_dxa), ("bottom", tb_dxa), ("left", lr_dxa), ("right", lr_dxa)):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), val)
        el.set(qn("w:type"), "dxa")
        cell_mar.append(el)
    tblpr.append(cell_mar)

    tblgrid = tbl.find(qn("w:tblGrid"))
    if tblgrid is not None:
        tbl.remove(tblgrid)
    new_grid = OxmlElement("w:tblGrid")
    for w_in in col_widths_in:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(int(round(w_in * 1440))))
        new_grid.append(gc)
    tblpr.addnext(new_grid)


def set_row_flags(row, cant_split: bool = True, is_header: bool = False) -> None:
    trpr = row._tr.get_or_add_trPr()
    if cant_split and trpr.find(qn("w:cantSplit")) is None:
        trpr.append(OxmlElement("w:cantSplit"))
    if is_header and trpr.find(qn("w:tblHeader")) is None:
        trpr.append(OxmlElement("w:tblHeader"))


class FormBuilder:
    """Builds a .docx document and its .truth.json structure in lockstep."""

    def __init__(
        self,
        filename: str,
        font_name: str,
        body_size_pt: float,
        accent_hex: str,
        text_hex: str = "1F2933",
        margins_in: tuple[float, float, float, float] = (0.65, 0.65, 0.7, 0.7),
    ) -> None:
        self.filename = filename
        self.font_name = font_name
        self.body_size_pt = body_size_pt
        self.accent_hex = accent_hex
        self.text_hex = text_hex

        self.doc = Document()
        section = self.doc.sections[0]
        section.page_width = Inches(8.5)
        section.page_height = Inches(11.0)
        section.top_margin = Inches(margins_in[0])
        section.bottom_margin = Inches(margins_in[1])
        section.left_margin = Inches(margins_in[2])
        section.right_margin = Inches(margins_in[3])

        self._configure_base_styles()

        self.truth = {
            "document": filename,
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
            "fields": [],
        }
        self._list_counter = 0

    def _configure_base_styles(self) -> None:
        for style_name in ("Normal", "Title", "Heading 1", "Heading 2", "List Number"):
            if style_name in self.doc.styles:
                style = self.doc.styles[style_name]
                style.font.name = self.font_name
                set_rfonts(style._element.get_or_add_rPr(), self.font_name)
        normal = self.doc.styles["Normal"]
        normal.font.size = Pt(self.body_size_pt)
        normal.font.color.rgb = hex_to_rgb(self.text_hex)

    def add_title(
        self,
        text: str,
        align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT,
        bottom_rule: bool = True,
        size_pt: float = 16.0,
    ) -> None:
        p = self.doc.add_paragraph(style="Title")
        p.alignment = align
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(6)
        p.paragraph_format.keep_with_next = True
        run = p.add_run(text)
        style_run(run, self.font_name, size_pt, bold=True, color_hex=self.accent_hex)
        if bottom_rule:
            set_paragraph_bottom_border(p, self.accent_hex, size_eighths=12)
        self.truth["headings"].append({"text": text, "level": 0})

    def add_heading(
        self,
        text: str,
        level: int = 1,
        page_break_before: bool = False,
        bottom_rule: bool = False,
    ) -> None:
        style_name = "Heading 1" if level == 1 else "Heading 2"
        p = self.doc.add_paragraph(style=style_name)
        p.paragraph_format.space_before = Pt(8 if not page_break_before else 0)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.page_break_before = page_break_before
        size_pt = 12.0 if level == 1 else 11.0
        run = p.add_run(text)
        style_run(run, self.font_name, size_pt, bold=True, color_hex=self.accent_hex)
        if bottom_rule:
            set_paragraph_bottom_border(p, self.accent_hex, size_eighths=6)
        self.truth["headings"].append({"text": text, "level": level})

    def add_paragraph(
        self,
        text: str,
        italic: bool = False,
        bold: bool = False,
        space_after_pt: float = 4.0,
        align: WD_ALIGN_PARAGRAPH = WD_ALIGN_PARAGRAPH.LEFT,
        keep_with_next: bool = False,
        color_hex: str | None = None,
    ) -> None:
        p = self.doc.add_paragraph(style="Normal")
        p.alignment = align
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after_pt)
        p.paragraph_format.keep_with_next = keep_with_next
        run = p.add_run(text)
        style_run(
            run,
            self.font_name,
            self.body_size_pt,
            bold=bold,
            italic=italic,
            color_hex=color_hex or self.text_hex,
        )

    def add_caption(self, text: str) -> None:
        self.add_paragraph(
            text,
            italic=True,
            bold=True,
            space_after_pt=3.0,
            keep_with_next=True,
            color_hex=self.accent_hex,
        )

    def add_numbered_list(self, items: list[str]) -> None:
        for item in items:
            self._list_counter += 1
            p = self.doc.add_paragraph(style="List Number")
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.line_spacing = 1.15
            run = p.add_run(item)
            style_run(run, self.font_name, self.body_size_pt, color_hex=self.text_hex)
            self.truth["list_items"].append(
                {"text": join_lines(item), "label": f"{self._list_counter}."}
            )

    def add_kv_line(
        self,
        label: str,
        value: str | None,
        bold_label: bool = True,
        blank_len: int = 24,
        space_after_pt: float = 3.0,
    ) -> None:
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after_pt)
        p.paragraph_format.line_spacing = 1.12

        r_label = p.add_run(label)
        style_run(
            r_label,
            self.font_name,
            self.body_size_pt,
            bold=bold_label,
            color_hex=self.text_hex,
        )

        is_blank = value is None or value == ""
        printed_val = ("_" * max(blank_len, 12)) if is_blank else value
        r_val = p.add_run(f" {printed_val}")
        style_run(r_val, self.font_name, self.body_size_pt, bold=False, color_hex=self.text_hex)

        self.truth["fields"].append(
            {
                "key": label,
                "value": "" if is_blank else join_lines(value),
                "kind": "blank" if is_blank else "text",
                "in_table": False,
            }
        )

    def add_checkbox_lines(
        self,
        lines: list[list[tuple[str, bool]]],
        separator: str = "    ",
        space_after_pt: float = 4.0,
    ) -> None:
        for line in lines:
            p = self.doc.add_paragraph(style="Normal")
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(space_after_pt)
            p.paragraph_format.line_spacing = 1.15
            for idx, (label, checked) in enumerate(line):
                if idx > 0:
                    sep_run = p.add_run(separator)
                    style_run(sep_run, self.font_name, self.body_size_pt, color_hex=self.text_hex)
                run = p.add_run(checkbox_text(checked, label))
                style_run(run, self.font_name, self.body_size_pt, color_hex=self.text_hex)
                self.truth["checkboxes"].append({"checked": checked, "in_table": False})
                self.truth["fields"].append(
                    {
                        "key": label,
                        "value": "SELECTED" if checked else "NOT_SELECTED",
                        "kind": "checkbox",
                        "in_table": False,
                    }
                )

    def add_kv_grid_table(
        self,
        rows: list[list[tuple[str, str | None]]],
        col_widths_in: list[float],
        bold_labels: bool = True,
        label_fill_hex: str | None = None,
        border_style: str = "grid",
        border_color: str = "B0BEC5",
        caption: str | None = None,
    ) -> None:
        """Add a 2-column or 4-column label|value table without column headers."""
        if caption:
            self.add_caption(caption)
        num_cols = len(col_widths_in)
        table = self.doc.add_table(rows=len(rows), cols=num_cols)
        configure_table_layout(
            table,
            col_widths_in=col_widths_in,
            border_style=border_style,
            border_color=border_color,
        )

        truth_cells: list[list[str | None]] = []
        for r_idx, row_pairs in enumerate(rows):
            row = table.rows[r_idx]
            set_row_flags(row, cant_split=True, is_header=False)
            grid_row: list[str | None] = []
            for p_idx, (label, val) in enumerate(row_pairs):
                c_label = row.cells[p_idx * 2]
                c_val = row.cells[p_idx * 2 + 1]
                set_cell_width(c_label, col_widths_in[p_idx * 2])
                set_cell_width(c_val, col_widths_in[p_idx * 2 + 1])
                c_label.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                c_val.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                if label_fill_hex:
                    set_cell_shading(c_label, label_fill_hex)

                p_lbl = c_label.paragraphs[0]
                p_lbl.paragraph_format.space_before = Pt(0)
                p_lbl.paragraph_format.space_after = Pt(0)
                r_lbl = p_lbl.add_run(label)
                style_run(
                    r_lbl,
                    self.font_name,
                    self.body_size_pt,
                    bold=bold_labels,
                    color_hex=self.text_hex,
                )

                is_blank = val is None or val == ""
                val_text = "" if is_blank else val
                p_val = c_val.paragraphs[0]
                p_val.paragraph_format.space_before = Pt(0)
                p_val.paragraph_format.space_after = Pt(0)
                if val_text:
                    r_val = p_val.add_run(val_text)
                    style_run(r_val, self.font_name, self.body_size_pt, color_hex=self.text_hex)

                grid_row.append(join_lines(label))
                grid_row.append(join_lines(val_text))
                self.truth["fields"].append(
                    {
                        "key": label,
                        "value": "" if is_blank else join_lines(val_text),
                        "kind": "blank" if is_blank else "text",
                        "in_table": True,
                    }
                )
            truth_cells.append(grid_row)

        self.truth["tables"].append(
            {
                "caption": caption,
                "header_rows": 0,
                "cells": truth_cells,
                "merges": [],
            }
        )

    def add_inline_kv_table(
        self,
        rows: list[list[tuple[str, str | None, int]]],
        col_widths_in: list[float],
        bold_labels: bool = True,
        border_style: str = "none",
        caption: str | None = None,
    ) -> None:
        """Add a borderless layout table where each cell holds a 'Label: value' or blank field."""
        if caption:
            self.add_caption(caption)
        num_cols = len(col_widths_in)
        table = self.doc.add_table(rows=len(rows), cols=num_cols)
        configure_table_layout(
            table,
            col_widths_in=col_widths_in,
            border_style=border_style,
            cell_pad_tb_pt=3.0,
            cell_pad_lr_pt=4.0,
        )

        truth_cells: list[list[str | None]] = []
        for r_idx, row_fields in enumerate(rows):
            row = table.rows[r_idx]
            set_row_flags(row, cant_split=True, is_header=False)
            grid_row: list[str | None] = []
            for c_idx, (label, val, blank_len) in enumerate(row_fields):
                cell = row.cells[c_idx]
                set_cell_width(cell, col_widths_in[c_idx])
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                r_lbl = p.add_run(label)
                style_run(
                    r_lbl,
                    self.font_name,
                    self.body_size_pt,
                    bold=bold_labels,
                    color_hex=self.text_hex,
                )

                is_blank = val is None or val == ""
                printed_val = ("_" * max(blank_len, 12)) if is_blank else val
                r_val = p.add_run(f" {printed_val}")
                style_run(r_val, self.font_name, self.body_size_pt, color_hex=self.text_hex)

                grid_row.append(join_lines(f"{label} {printed_val}"))
                self.truth["fields"].append(
                    {
                        "key": label,
                        "value": "" if is_blank else join_lines(val),
                        "kind": "blank" if is_blank else "text",
                        "in_table": True,
                    }
                )
            truth_cells.append(grid_row)

        self.truth["tables"].append(
            {
                "caption": caption,
                "header_rows": 0,
                "cells": truth_cells,
                "merges": [],
            }
        )

    def add_structured_table(
        self,
        headers: list[str],
        rows: list[list],
        col_widths_in: list[float],
        caption: str | None = None,
        header_fill_hex: str = "EBF1F6",
        header_text_hex: str | None = None,
        stripe_fill_hex: str | None = None,
        border_style: str = "grid",
        border_color: str = "B0BEC5",
        col_aligns: list[WD_ALIGN_PARAGRAPH] | None = None,
        totals_rows: list[tuple[str, str]] | None = None,
        totals_fill_hex: str | None = None,
    ) -> None:
        """Add a data, checkbox-matrix, or line-item table with optional merged totals rows.

        Each cell item in `rows` is either:
          - str: plain text cell
          - dict {"checkbox": True, "label": str, "checked": bool}: checkbox cell
        """
        if caption:
            self.add_caption(caption)

        num_cols = len(headers)
        totals_rows = totals_rows or []
        total_grid_rows = 1 + len(rows) + len(totals_rows)
        table = self.doc.add_table(rows=total_grid_rows, cols=num_cols)
        configure_table_layout(
            table,
            col_widths_in=col_widths_in,
            border_style=border_style,
            border_color=border_color,
        )

        aligns = col_aligns or [WD_ALIGN_PARAGRAPH.LEFT] * num_cols
        truth_cells: list[list[str | None]] = []
        merges: list[list[int]] = []

        # Header row
        hdr_row = table.rows[0]
        set_row_flags(hdr_row, cant_split=True, is_header=True)
        hdr_grid: list[str | None] = []
        for c_idx, h_text in enumerate(headers):
            cell = hdr_row.cells[c_idx]
            set_cell_width(cell, col_widths_in[c_idx])
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            set_cell_shading(cell, header_fill_hex)
            if border_style == "horizontal":
                set_cell_borders(
                    cell,
                    {
                        "top": ("single", 8, self.accent_hex),
                        "bottom": ("single", 8, self.accent_hex),
                        "left": ("none", 0, "auto"),
                        "right": ("none", 0, "auto"),
                    },
                )
            p = cell.paragraphs[0]
            p.alignment = aligns[c_idx]
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            run = p.add_run(h_text)
            style_run(
                run,
                self.font_name,
                self.body_size_pt,
                bold=True,
                color_hex=header_text_hex or self.accent_hex,
            )
            hdr_grid.append(join_lines(h_text))
        truth_cells.append(hdr_grid)

        # Body rows
        for r_offset, row_data in enumerate(rows):
            r_idx = 1 + r_offset
            row = table.rows[r_idx]
            set_row_flags(row, cant_split=True, is_header=False)
            grid_row: list[str | None] = []
            apply_stripe = stripe_fill_hex is not None and (r_offset % 2 == 1)

            for c_idx, cell_spec in enumerate(row_data):
                cell = row.cells[c_idx]
                set_cell_width(cell, col_widths_in[c_idx])
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                if apply_stripe:
                    set_cell_shading(cell, stripe_fill_hex)

                p = cell.paragraphs[0]
                p.alignment = aligns[c_idx]
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)

                if isinstance(cell_spec, dict) and cell_spec.get("checkbox"):
                    lbl = cell_spec["label"]
                    checked = bool(cell_spec["checked"])
                    printed = checkbox_text(checked, lbl)
                    run = p.add_run(printed)
                    style_run(run, self.font_name, self.body_size_pt, color_hex=self.text_hex)
                    grid_row.append(strip_checkbox_glyphs(printed))
                    self.truth["checkboxes"].append({"checked": checked, "in_table": True})
                    self.truth["fields"].append(
                        {
                            "key": lbl,
                            "value": "SELECTED" if checked else "NOT_SELECTED",
                            "kind": "checkbox",
                            "in_table": True,
                        }
                    )
                else:
                    text_val = str(cell_spec)
                    if text_val:
                        run = p.add_run(text_val)
                        style_run(run, self.font_name, self.body_size_pt, color_hex=self.text_hex)
                    grid_row.append(join_lines(text_val))

            truth_cells.append(grid_row)

        # Merged totals rows (label merged across first num_cols - 1 columns)
        span_cols = num_cols - 1
        merged_width_in = sum(col_widths_in[:span_cols])
        for t_offset, (t_label, t_val) in enumerate(totals_rows):
            r_idx = 1 + len(rows) + t_offset
            row = table.rows[r_idx]
            set_row_flags(row, cant_split=True, is_header=False)
            is_final = t_offset == len(totals_rows) - 1

            merged_cell = row.cells[0]
            merged_cell.merge(row.cells[span_cols - 1])
            set_cell_width(merged_cell, merged_width_in)
            merged_cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

            val_cell = row.cells[num_cols - 1]
            set_cell_width(val_cell, col_widths_in[num_cols - 1])
            val_cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

            if totals_fill_hex:
                set_cell_shading(merged_cell, totals_fill_hex)
                set_cell_shading(val_cell, totals_fill_hex)
            if border_style == "horizontal":
                top_sz = 8 if t_offset == 0 else 4
                bot_sz = 10 if is_final else 4
                edge_spec = {
                    "top": ("single", top_sz, self.accent_hex if t_offset == 0 else border_color),
                    "bottom": ("single", bot_sz, self.accent_hex if is_final else border_color),
                    "left": ("none", 0, "auto"),
                    "right": ("none", 0, "auto"),
                }
                set_cell_borders(merged_cell, edge_spec)
                set_cell_borders(val_cell, edge_spec)

            p_lbl = merged_cell.paragraphs[0]
            p_lbl.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p_lbl.paragraph_format.space_before = Pt(0)
            p_lbl.paragraph_format.space_after = Pt(0)
            r_lbl = p_lbl.add_run(t_label)
            style_run(
                r_lbl,
                self.font_name,
                self.body_size_pt,
                bold=True,
                color_hex=self.accent_hex if is_final else self.text_hex,
            )

            p_val = val_cell.paragraphs[0]
            p_val.alignment = aligns[num_cols - 1]
            p_val.paragraph_format.space_before = Pt(0)
            p_val.paragraph_format.space_after = Pt(0)
            r_val = p_val.add_run(t_val)
            style_run(
                r_val,
                self.font_name,
                self.body_size_pt,
                bold=is_final,
                color_hex=self.accent_hex if is_final else self.text_hex,
            )

            grid_row = [join_lines(t_label)] + [None] * (span_cols - 1) + [join_lines(t_val)]
            truth_cells.append(grid_row)
            merges.append([r_idx, 0, 1, span_cols])
            self.truth["fields"].append(
                {
                    "key": t_label,
                    "value": join_lines(t_val),
                    "kind": "text",
                    "in_table": True,
                }
            )

        self.truth["tables"].append(
            {
                "caption": caption,
                "header_rows": 1,
                "cells": truth_cells,
                "merges": merges,
            }
        )

    def save(self, output_dir: Path) -> None:
        docx_path = output_dir / self.filename
        truth_path = output_dir / f"{Path(self.filename).stem}.truth.json"
        self.doc.save(str(docx_path))
        with truth_path.open("w", encoding="utf-8") as fh:
            json.dump(self.truth, fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def build_vendor_onboarding_form(output_dir: Path) -> None:
    data = {
        "filename": "vendor_onboarding_form.docx",
        "title": "Vendor Onboarding Form",
        "subtitle": "Submit completed supplier profile and settlement banking records to Accounts Payable.",
        "company_details": [
            ("Legal Company Name:", "Cascadia Precision Components LLC"),
            ("Doing Business As:", "Cascadia Precision"),
            ("Street Address:", "1480 Harbor Industrial Parkway, Suite 210"),
            ("City, State, ZIP:", "Tacoma, WA 98421"),
            ("Primary Contact Name:", "Hannah Kowalski"),
            ("Contact Title:", "Director of Commercial Accounts"),
            ("Business Email:", "accounts@cascadiaprecision.example"),
            ("Telephone Number:", "(253) 555-0194"),
        ],
        "tax_grid_rows": [
            [("Federal EIN", "91-4820371"), ("DUNS Number", "08-419-7724")],
            [("State Tax ID", "WA-604-819-203"), ("Payment Terms", "Net 30")],
            [("Currency", "USD"), ("Remittance Method", "ACH Electronic")],
            [("Annual Revenue Tier", "$10M - $25M"), ("Employee Count", "84")],
            [("W-9 Status", "Verified on File"), ("Insurance Expiry", "2026-09-30")],
        ],
        "business_types": [
            ("Sole Proprietorship", False),
            ("LLC", True),
            ("Corporation", False),
            ("Partnership", False),
        ],
        "banking_headers": ["Bank", "Account type", "Last 4 digits"],
        "banking_rows": [
            ["Pacific Crest Commercial Bank", "Operating Checking", "4829"],
            ["Cascade Regional Trust", "USD Wire Reserve", "7104"],
        ],
        "signatures": [
            ("Authorized signature:", None, 28),
            ("Date:", None, 20),
        ],
    }

    fb = FormBuilder(
        filename=data["filename"],
        font_name="Calibri",
        body_size_pt=10.0,
        accent_hex="1B365D",
        margins_in=(0.55, 0.55, 0.7, 0.7),
    )
    fb.add_title(data["title"], align=WD_ALIGN_PARAGRAPH.LEFT, bottom_rule=True, size_pt=16.0)
    fb.add_paragraph(data["subtitle"], italic=True, space_after_pt=6.0)

    fb.add_heading("Company Details", level=1)
    for label, value in data["company_details"]:
        fb.add_kv_line(label, value, bold_label=True, space_after_pt=2.0)

    fb.add_heading("Tax and Compliance Details", level=1)
    fb.add_paragraph(
        "The following registration and settlement parameters apply to all issued purchase orders.",
        space_after_pt=4.0,
    )
    fb.add_kv_grid_table(
        rows=data["tax_grid_rows"],
        col_widths_in=[1.55, 2.0, 1.55, 2.0],
        bold_labels=True,
        label_fill_hex="EBF1F6",
        border_style="grid",
        border_color="B0BEC5",
        caption=None,
    )

    fb.add_heading("Business Type", level=1)
    fb.add_checkbox_lines([data["business_types"]], separator="    ", space_after_pt=4.0)

    fb.add_heading("Banking Information", level=1)
    fb.add_structured_table(
        headers=data["banking_headers"],
        rows=data["banking_rows"],
        col_widths_in=[3.3, 2.3, 1.5],
        caption="Table 1: Authorized Settlement Bank Accounts",
        header_fill_hex="1B365D",
        header_text_hex="FFFFFF",
        border_style="grid",
        border_color="B0BEC5",
        col_aligns=[WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER],
    )

    fb.add_heading("Vendor Authorization", level=1)
    fb.add_paragraph(
        "I certify that the supplier and banking details above are accurate and authorized for payment.",
        space_after_pt=6.0,
    )
    for label, value, blank_len in data["signatures"]:
        fb.add_kv_line(label, value, bold_label=True, blank_len=blank_len, space_after_pt=6.0)

    fb.save(output_dir)


def build_patient_registration(output_dir: Path) -> None:
    data = {
        "filename": "patient_registration.docx",
        "title": "New Patient Registration Form",
        "clinic_banner": "Meridian Family Medical Clinic  |  420 Cedar Grove Avenue, Portland, OR 97205",
        "patient_rows": [
            [("Full Legal Name:", "Evelyn Grace Thornton")],
            [("Date of Birth:", "April 19, 1984")],
            [("Gender:", "Female")],
            [("Home Address:", "815 Laurelhurst Drive, Apt 4B, Portland, OR 97214")],
            [("Mobile Phone:", "(503) 555-0148")],
            [("Email Address:", "evelyn.thornton@mailservice.example")],
            [("Emergency Contact:", "Marcus Thornton (Spouse) - (503) 555-0199")],
            [("Primary Insurance:", "Pacific Northwest Health Plan")],
            [("Policy Number:", "PNW-884210-03")],
            [("Primary Care Physician:", "Dr. Priya Nair, MD")],
        ],
        "screening_headers": ["Question", "Yes", "No"],
        "screening_questions": [
            ("Have you been hospitalized or had surgery within the past 12 months?", False),
            ("Do you have any known allergies to prescription medications or latex?", True),
            ("Are you currently being treated for high blood pressure or heart disease?", False),
            ("Have you experienced frequent migraines or dizziness in the past 6 months?", True),
            ("Do you have a family history of diabetes or thyroid disorders?", True),
            ("Have you received an influenza vaccination during the current season?", False),
        ],
        "medications_headers": ["Medication", "Dosage", "Frequency", "Prescribing Doctor"],
        "medications_rows": [
            ["Levothyroxine", "50 mcg", "Once daily in morning", "Dr. Priya Nair"],
            ["Sumatriptan", "50 mg", "As needed for migraine", "Dr. Samuel Ortega"],
            ["Cetirizine", "10 mg", "Once daily during spring", "Over-the-counter"],
            ["Vitamin D3", "2000 IU", "Once daily with food", "Dr. Priya Nair"],
            ["Magnesium Glycinate", "200 mg", "Once nightly", "Over-the-counter"],
        ],
        "consents": [
            (
                "I consent to medical examination, diagnostic testing, and routine treatment provided by Meridian Family Medical Clinic.",
                True,
            ),
            (
                "I authorize the clinic to submit insurance claims and release necessary clinical records to my listed health plan.",
                True,
            ),
            (
                "I acknowledge receipt of the Notice of Privacy Practices describing how my protected health information is handled.",
                True,
            ),
            (
                "I opt in to receive automated appointment reminders via SMS text messages to my mobile phone number.",
                False,
            ),
        ],
        "signatures": [
            ("Patient or Legal Guardian Signature:", None, 28),
            ("Date Signed:", None, 20),
        ],
    }

    fb = FormBuilder(
        filename=data["filename"],
        font_name="Calibri",
        body_size_pt=10.5,
        accent_hex="0F5C5C",
        margins_in=(0.65, 0.65, 0.75, 0.75),
    )
    fb.add_title(data["title"], align=WD_ALIGN_PARAGRAPH.CENTER, bottom_rule=True, size_pt=16.5)
    fb.add_paragraph(
        data["clinic_banner"],
        align=WD_ALIGN_PARAGRAPH.CENTER,
        italic=True,
        space_after_pt=6.0,
    )

    fb.add_heading("Patient Information", level=1)
    fb.add_paragraph(
        "Please verify all demographic, emergency contact, and insurance details prior to your visit.",
        space_after_pt=4.0,
    )
    fb.add_kv_grid_table(
        rows=data["patient_rows"],
        col_widths_in=[2.2, 4.8],
        bold_labels=True,
        label_fill_hex="E8F4F4",
        border_style="grid",
        border_color="9EBFBF",
        caption=None,
    )

    fb.add_heading("Medical History Screening", level=1)
    screening_table_rows = [
        [
            question,
            {"checkbox": True, "label": "Yes", "checked": answer_yes},
            {"checkbox": True, "label": "No", "checked": not answer_yes},
        ]
        for question, answer_yes in data["screening_questions"]
    ]
    fb.add_structured_table(
        headers=data["screening_headers"],
        rows=screening_table_rows,
        col_widths_in=[5.1, 0.95, 0.95],
        caption="Table 1: Medical History Questionnaire",
        header_fill_hex="0F5C5C",
        header_text_hex="FFFFFF",
        stripe_fill_hex="F4FAFA",
        border_style="grid",
        border_color="9EBFBF",
        col_aligns=[WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER, WD_ALIGN_PARAGRAPH.CENTER],
    )

    fb.add_heading("Current Medications", level=1, page_break_before=True)
    fb.add_structured_table(
        headers=data["medications_headers"],
        rows=data["medications_rows"],
        col_widths_in=[1.8, 1.1, 2.2, 1.9],
        caption="Table 2: Active Prescriptions and Supplements",
        header_fill_hex="0F5C5C",
        header_text_hex="FFFFFF",
        stripe_fill_hex="F4FAFA",
        border_style="grid",
        border_color="9EBFBF",
    )

    fb.add_heading("Patient Consent and Authorization", level=1)
    fb.add_paragraph(
        "Review each statement carefully and confirm your selections before signing below.",
        space_after_pt=6.0,
    )
    fb.add_checkbox_lines(
        [[item] for item in data["consents"]],
        space_after_pt=6.0,
    )

    fb.add_heading("Signature", level=1)
    for label, value, blank_len in data["signatures"]:
        fb.add_kv_line(label, value, bold_label=True, blank_len=blank_len, space_after_pt=8.0)

    fb.save(output_dir)


def build_expense_reimbursement(output_dir: Path) -> None:
    line_items = [
        ("2025-10-06", "Round-trip economy airfare (ORD to BOS)", "Airfare", Decimal("412.50")),
        ("2025-10-06", "Harborview Business Hotel (3 nights)", "Lodging", Decimal("645.00")),
        ("2025-10-06", "Airport shuttle to downtown conference hotel", "Transit", Decimal("38.00")),
        ("2025-10-07", "Client implementation lunch (3 attendees)", "Meals", Decimal("114.50")),
        ("2025-10-07", "Local commuter rail and taxi fares", "Transit", Decimal("26.00")),
        ("2025-10-08", "Technical workshop pass and handbook", "Registration", Decimal("185.00")),
        ("2025-10-09", "Long-term airport garage parking (4 days)", "Parking", Decimal("79.00")),
    ]
    subtotal = sum((item[3] for item in line_items), Decimal("0.00"))
    tax = (subtotal * Decimal("0.08")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total = subtotal + tax

    data = {
        "filename": "expense_reimbursement.docx",
        "title": "Employee Expense Reimbursement Form",
        "intro": "Attach original itemized receipts and submit within 14 business days of travel completion.",
        "employee_grid": [
            [("Employee Name:", "Daniela Ortiz", 0), ("Employee ID:", "EMP-4821", 0)],
            [("Department:", "Enterprise Solutions", 0), ("Cost Center:", "CC-3104", 0)],
            [("Manager:", "Kenneth Cho", 0), ("Trip Purpose:", "Boston Client Kickoff", 0)],
            [("Submission Date:", "October 13, 2025", 0), ("Report Number:", "EXP-2025-0914", 0)],
        ],
        "table_headers": ["Date", "Description", "Category", "Amount"],
        "table_rows": [
            [dt, desc, cat, format_currency(amt)] for dt, desc, cat, amt in line_items
        ],
        "totals": [
            ("Subtotal", format_currency(subtotal)),
            ("Tax", format_currency(tax)),
            ("Total", format_currency(total)),
        ],
        "payment_methods": [
            ("Direct Deposit to Payroll Account on File", True),
            ("Paper Check Mailed to Home Address", False),
            ("Credit to Corporate Travel Card", False),
        ],
        "approvals": [
            ("Approving Manager Name:", None, 26),
            ("Manager Signature:", None, 30),
            ("Approval Date:", None, 20),
        ],
    }

    fb = FormBuilder(
        filename=data["filename"],
        font_name="Cambria",
        body_size_pt=10.0,
        accent_hex="2C3E50",
        margins_in=(0.55, 0.55, 0.7, 0.7),
    )
    fb.add_title(data["title"], align=WD_ALIGN_PARAGRAPH.LEFT, bottom_rule=True, size_pt=16.0)
    fb.add_paragraph(data["intro"], italic=True, space_after_pt=6.0)

    fb.add_heading("Employee Details", level=1)
    fb.add_paragraph(
        "Confirm your payroll identification and cost center assignment below.",
        space_after_pt=3.0,
    )
    fb.add_inline_kv_table(
        rows=data["employee_grid"],
        col_widths_in=[3.65, 3.45],
        bold_labels=True,
        border_style="none",
        caption=None,
    )

    fb.add_heading("Itemized Expenses", level=1)
    fb.add_structured_table(
        headers=data["table_headers"],
        rows=data["table_rows"],
        col_widths_in=[1.05, 3.65, 1.25, 1.15],
        caption="Table 1: Expense Line Items",
        header_fill_hex="ECEFF1",
        header_text_hex="2C3E50",
        border_style="horizontal",
        border_color="CFD8DC",
        col_aligns=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
        totals_rows=data["totals"],
        totals_fill_hex="F5F7F8",
    )

    fb.add_heading("Payment Method", level=1)
    fb.add_checkbox_lines(
        [[item] for item in data["payment_methods"]],
        space_after_pt=3.0,
    )

    fb.add_heading("Manager Approval", level=1)
    for label, value, blank_len in data["approvals"]:
        fb.add_kv_line(label, value, bold_label=True, blank_len=blank_len, space_after_pt=5.0)

    fb.save(output_dir)


def build_equipment_loan_agreement(output_dir: Path) -> None:
    data = {
        "filename": "equipment_loan_agreement.docx",
        "title": "Corporate Equipment Loan Agreement",
        "terms_paragraph": (
            "This Corporate Equipment Loan Agreement governs the temporary assignment of company-owned "
            "computing and field-testing hardware issued by Redstone Engineering Systems Inc. to the "
            "designated borrower named below. Title and ownership of all listed hardware remain solely "
            "with the company throughout the loan period. The borrower accepts custodial responsibility "
            "upon physical handover and agrees to maintain each asset in good working condition until "
            "formal return inspection is completed by IT Asset Management."
        ),
        "conditions": [
            "All loaned hardware shall be used exclusively for authorized company projects, client demonstrations, and approved remote engineering tasks.",
            "The borrower shall not install unlicensed software, bypass endpoint encryption policies, or open hardware enclosures without written IT authorization.",
            "Any loss, theft, accidental liquid spill, or physical malfunction must be reported to the IT Service Desk within twenty-four hours of discovery.",
            "Equipment must not be transferred, sub-loaned, or left unattended in unlocked vehicles or unsecured public venues during domestic or international travel.",
            "All assigned items, power adapters, and accessories must be returned to the Asset Control Office on or before the scheduled return date or immediately upon separation.",
        ],
        "borrower_details": [
            ("Borrower Full Name:", "Nathaniel Brooks"),
            ("Employee Badge ID:", "RES-77402"),
            ("Department:", "Field Systems Engineering"),
            ("Loan Period:", "November 3, 2025 through February 27, 2026"),
            (
                "Worksite Delivery Address:",
                "Redstone Engineering Systems Inc., North Campus Building 4, East Receiving Dock B, 2940 Innovation Boulevard, Suite 310, Austin, TX 78758",
            ),
            (
                "Authorized Project Scope:",
                "On-site telemetry calibration, industrial gateway firmware validation, and offline diagnostics support for the Gulf Coast Substation Upgrade Phase Two rollout",
            ),
        ],
        "checklist_headers": ["Item", "Serial number", "Returned"],
        "checklist_items": [
            ("ThinkPad P16 Mobile Workstation", "PF4K9281A", True),
            ("USB-C 170W Power Adapter and Cable", "PWR-882014", True),
            ("Fluke 87V Industrial Digital Multimeter", "FLK-5039182", True),
            ("Ruggedized USB-to-RS485 Field Adapter", "RS4-219044", False),
            ("Portable 2TB Encrypted NVMe Drive", "SSD-994120", True),
            ("Pelican 1510 Equipment Transit Case", "PLC-304811", False),
        ],
        "signature_table": [
            [
                ("Borrower Signature:", None, 18),
                ("Issuer Signature:", None, 18),
            ],
            [
                ("Borrower Printed Name:", None, 15),
                ("Issuer Printed Name:", None, 15),
            ],
            [
                ("Borrower Date:", None, 20),
                ("Issuer Date:", None, 20),
            ],
        ],
    }

    fb = FormBuilder(
        filename=data["filename"],
        font_name="Cambria",
        body_size_pt=11.0,
        accent_hex="5C1A1B",
        text_hex="1A1A1A",
        margins_in=(0.7, 0.7, 0.75, 0.75),
    )
    fb.add_title(data["title"], align=WD_ALIGN_PARAGRAPH.CENTER, bottom_rule=True, size_pt=16.5)

    fb.add_heading("Agreement Terms", level=1, bottom_rule=True)
    fb.add_paragraph(
        data["terms_paragraph"],
        align=WD_ALIGN_PARAGRAPH.JUSTIFY,
        space_after_pt=6.0,
    )

    fb.add_heading("Loan Conditions", level=1, bottom_rule=True)
    fb.add_numbered_list(data["conditions"])

    fb.add_heading("Borrower Details", level=1, bottom_rule=True)
    for label, value in data["borrower_details"]:
        fb.add_kv_line(label, value, bold_label=True, space_after_pt=4.0)

    fb.add_heading("Loaned Equipment Checklist", level=1, page_break_before=True, bottom_rule=True)
    checklist_rows = [
        [
            item_name,
            serial_no,
            {"checkbox": True, "label": "Returned", "checked": is_returned},
        ]
        for item_name, serial_no, is_returned in data["checklist_items"]
    ]
    fb.add_structured_table(
        headers=data["checklist_headers"],
        rows=checklist_rows,
        col_widths_in=[3.6, 2.0, 1.4],
        caption="Table 1: Assigned Hardware Inventory",
        header_fill_hex="F2EAE8",
        header_text_hex="5C1A1B",
        border_style="grid",
        border_color="B8A6A6",
        col_aligns=[WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.CENTER],
    )

    fb.add_heading("Execution and Signatures", level=1, bottom_rule=True)
    fb.add_paragraph(
        "By signing below, both parties acknowledge delivery of the listed equipment and acceptance of all terms above.",
        space_after_pt=8.0,
    )
    fb.add_inline_kv_table(
        rows=data["signature_table"],
        col_widths_in=[3.5, 3.5],
        bold_labels=True,
        border_style="none",
        caption=None,
    )

    fb.save(output_dir)


def build_customer_feedback_survey(output_dir: Path) -> None:
    rating_levels = ["Poor", "Fair", "Good", "Excellent"]
    data = {
        "filename": "customer_feedback_survey.docx",
        "title": "Customer Feedback Survey",
        "intro": "Thank you for partnering with Silverline Cloud Hosting. Your candid feedback helps us improve.",
        "respondent_details": [
            ("Respondent Name:", "David Morales", 0),
            ("Organization:", "Northstar Logistics Inc.", 0),
            ("Account Reference:", None, 24),
            ("Survey Date:", "October 14, 2025", 0),
        ],
        "rating_headers": ["Statement"] + rating_levels,
        "ratings": [
            ("Onboarding documentation was clear and easy to follow.", "Excellent"),
            ("Support engineers responded within the promised service window.", "Good"),
            ("Platform uptime and response speed met operational expectations.", "Excellent"),
            ("Monthly billing invoices were accurate and transparent.", "Good"),
            ("Account manager check-ins provided actionable guidance.", "Fair"),
            ("Overall satisfaction with Silverline Cloud Hosting services.", "Good"),
        ],
        "referral_lines": [
            [
                ("Industry Conference", False),
                ("Colleague Referral", True),
                ("Online Search", False),
            ],
            [
                ("Trade Publication", False),
                ("Sales Representative", False),
            ],
        ],
        "comments_heading": "Additional Comments",
        "comments_paragraph": (
            "Our migration from legacy on-premises servers finished two days ahead of schedule thanks "
            "to the responsive engineering team. We would appreciate an automated weekly cost digest "
            "emailed to our finance coordinator so department leads can review storage growth earlier "
            "each billing cycle."
        ),
    }

    fb = FormBuilder(
        filename=data["filename"],
        font_name="Calibri",
        body_size_pt=10.0,
        accent_hex="1E5631",
        margins_in=(0.55, 0.55, 0.7, 0.7),
    )
    fb.add_title(data["title"], align=WD_ALIGN_PARAGRAPH.LEFT, bottom_rule=True, size_pt=16.0)
    fb.add_paragraph(data["intro"], space_after_pt=5.0)

    fb.add_heading("Respondent Details", level=1)
    for label, value, blank_len in data["respondent_details"]:
        fb.add_kv_line(label, value, bold_label=True, blank_len=blank_len, space_after_pt=2.5)

    fb.add_heading("Service Quality Evaluation", level=1)
    matrix_rows = [
        [statement]
        + [
            {"checkbox": True, "label": lvl, "checked": (lvl == selected)}
            for lvl in rating_levels
        ]
        for statement, selected in data["ratings"]
    ]
    fb.add_structured_table(
        headers=data["rating_headers"],
        rows=matrix_rows,
        col_widths_in=[3.3, 0.85, 0.85, 0.9, 1.2],
        caption="Table 1: Service Quality Rating Matrix",
        header_fill_hex="EAF2EC",
        header_text_hex="1E5631",
        stripe_fill_hex="F7FAF8",
        border_style="grid",
        border_color="C2D4C6",
        col_aligns=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
    )

    fb.add_heading("How did you hear about us?", level=1)
    fb.add_checkbox_lines(data["referral_lines"], separator="    ", space_after_pt=3.0)

    fb.add_heading(data["comments_heading"], level=1)
    fb.add_paragraph(data["comments_paragraph"], space_after_pt=4.0)

    fb.save(output_dir)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write(f"Usage: python {argv[0]} OUTPUT_DIR\n")
        return 1

    output_dir = Path(argv[1])
    output_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        build_vendor_onboarding_form,
        build_patient_registration,
        build_expense_reimbursement,
        build_equipment_loan_agreement,
        build_customer_feedback_survey,
    ]
    for builder in builders:
        builder(output_dir)

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
