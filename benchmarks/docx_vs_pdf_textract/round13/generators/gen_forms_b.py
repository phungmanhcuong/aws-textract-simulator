#!/usr/bin/env python3
"""Generate realistic business FORM PDFs and exact ground truth JSON files.

Usage:
    python generate_forms.py OUTPUT_DIR
"""

import json
import os
import sys
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    Flowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

EXT = "pdf"

ALIGN_MAP = {
    "LEFT": TA_LEFT,
    "CENTER": TA_CENTER,
    "RIGHT": TA_RIGHT,
}


def norm_text(text):
    """Normalize internal whitespace to match single-space line joining."""
    if text is None:
        return None
    return " ".join(str(text).split())


def measure_text(canv, text, font_name, font_size):
    """Measure string width using the active canvas when available."""
    if canv is not None:
        return canv.stringWidth(text, font_name, font_size)
    return len(text) * font_size * 0.52


def draw_checkbox_square(canv, x, y, size, checked, stroke_color, mark_style="check"):
    """Draw a vector checkbox square with an optional check or cross mark."""
    canv.saveState()
    canv.setStrokeColor(stroke_color)
    canv.setLineWidth(0.9)
    canv.rect(x, y, size, size, stroke=1, fill=0)
    if checked:
        canv.setLineWidth(1.3)
        canv.setLineCap(1)
        if mark_style == "cross":
            inset = size * 0.20
            canv.line(x + inset, y + inset, x + size - inset, y + size - inset)
            canv.line(x + inset, y + size - inset, x + size - inset, y + inset)
        else:
            canv.line(
                x + size * 0.18,
                y + size * 0.50,
                x + size * 0.42,
                y + size * 0.22,
            )
            canv.line(
                x + size * 0.42,
                y + size * 0.22,
                x + size * 0.84,
                y + size * 0.78,
            )
    canv.restoreState()


class CheckboxGraphic(Flowable):
    """Standalone drawn 9 pt checkbox square for placement inside table cells."""

    def __init__(self, checked, size=9.0, stroke_color=colors.black, mark_style="check"):
        super().__init__()
        self.checked = bool(checked)
        self.size = float(size)
        self.stroke_color = stroke_color
        self.mark_style = mark_style
        self.width = self.size
        self.height = self.size

    def wrap(self, availWidth, availHeight):
        return self.size, self.size

    def draw(self):
        draw_checkbox_square(
            self.canv,
            0.0,
            0.0,
            self.size,
            self.checked,
            self.stroke_color,
            self.mark_style,
        )


class RuleLineFlowable(Flowable):
    """Simple decorative horizontal rule (single or double)."""

    def __init__(self, color=colors.black, thickness=1.0, double=False, space_after=6.0):
        super().__init__()
        self.color = color
        self.thickness = float(thickness)
        self.double = bool(double)
        self.space_after = float(space_after)
        self.width = 0.0
        self.height = (self.thickness * 2.0 + 2.5 if self.double else self.thickness) + self.space_after

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.saveState()
        c.setStrokeColor(self.color)
        c.setLineWidth(self.thickness)
        y_top = self.height - self.thickness / 2.0
        c.line(0.0, y_top, self.width, y_top)
        if self.double:
            c.setLineWidth(max(0.6, self.thickness * 0.5))
            y_second = y_top - self.thickness - 2.0
            c.line(0.0, y_second, self.width, y_second)
        c.restoreState()


class TitleRightFieldFlowable(Flowable):
    """Document title on the left with a single Label: value field at top right."""

    def __init__(self, title, field_key, field_value, theme):
        super().__init__()
        self.title = title
        self.field_key = field_key
        self.field_value = field_value
        self.theme = theme
        self.width = 0.0
        self.height = 30.0

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return self.width, self.height

    def draw(self):
        c = self.canv
        t = self.theme
        c.saveState()

        # Left title
        c.setFont(t["heading_font"], 16.0)
        c.setFillColor(t["primary"])
        c.drawString(0.0, 12.0, self.title)

        # Right document number field
        kv_size = 10.0
        key_text = f"{self.field_key} "
        key_w = measure_text(c, key_text, t["bold_font"], kv_size)
        val_w = measure_text(c, self.field_value, t["body_font"], kv_size)
        x_start = self.width - (key_w + val_w)

        c.setFont(t["bold_font"], kv_size)
        c.setFillColor(t["text"])
        c.drawString(x_start, 14.0, key_text)
        c.setFont(t["body_font"], kv_size)
        c.drawString(x_start + key_w, 14.0, self.field_value)

        # Double rule beneath header
        c.setStrokeColor(t["primary"])
        c.setLineWidth(1.6)
        c.line(0.0, 5.0, self.width, 5.0)
        c.setLineWidth(0.6)
        c.line(0.0, 2.2, self.width, 2.2)

        c.restoreState()


class TwoColKVFlowable(Flowable):
    """Two-column Label: value lines laid out across the page without a Table."""

    def __init__(self, items, style, col_gap=18.0, row_gap=4.0):
        super().__init__()
        self.items = items
        self.style = style
        self.col_gap = float(col_gap)
        self.row_gap = float(row_gap)
        self.width = 0.0
        self.height = 0.0
        self._rows = []

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        col_w = (availWidth - self.col_gap) / 2.0
        self._rows = []
        total_h = 0.0
        for idx in range(0, len(self.items), 2):
            pair = self.items[idx : idx + 2]
            row_paras = []
            row_h = 0.0
            for key, val in pair:
                markup = f"<b>{escape(key)}</b> {escape(val)}"
                p = Paragraph(markup, self.style)
                _, ph = p.wrap(col_w, availHeight)
                row_paras.append((p, ph))
                row_h = max(row_h, ph)
            self._rows.append((row_paras, row_h, col_w))
            total_h += row_h
        if len(self._rows) > 1:
            total_h += self.row_gap * (len(self._rows) - 1)
        self.height = total_h
        return self.width, self.height

    def draw(self):
        cur_top = self.height
        for row_paras, row_h, col_w in self._rows:
            for col_idx, (p, ph) in enumerate(row_paras):
                x = col_idx * (col_w + self.col_gap)
                p.drawOn(self.canv, x, cur_top - ph)
            cur_top -= row_h + self.row_gap


class SideBySideKVBlocksFlowable(Flowable):
    """Two side-by-side titled blocks of Label: value lines (no Table)."""

    def __init__(self, left_block, right_block, heading_style, kv_style, divider_color, col_gap=20.0):
        super().__init__()
        self.left_block = left_block
        self.right_block = right_block
        self.heading_style = heading_style
        self.kv_style = kv_style
        self.divider_color = divider_color
        self.col_gap = float(col_gap)
        self.width = 0.0
        self.height = 0.0
        self._left_items = []
        self._right_items = []
        self._col_w = 0.0

    def _build_column(self, block, col_w, availHeight):
        rendered = []
        h_para = Paragraph(escape(block["heading"]), self.heading_style)
        _, hh = h_para.wrap(col_w, availHeight)
        rendered.append((h_para, hh, 4.0))
        total_h = hh + 4.0
        for key, val in block["items"]:
            p = Paragraph(f"<b>{escape(key)}</b> {escape(val)}", self.kv_style)
            _, ph = p.wrap(col_w, availHeight)
            rendered.append((p, ph, 2.5))
            total_h += ph + 2.5
        return rendered, total_h

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        self._col_w = (availWidth - self.col_gap) / 2.0
        self._left_items, left_h = self._build_column(self.left_block, self._col_w, availHeight)
        self._right_items, right_h = self._build_column(self.right_block, self._col_w, availHeight)
        self.height = max(left_h, right_h) + 8.0
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.saveState()

        # Subtle vertical divider between Shipper and Consignee
        mid_x = self._col_w + self.col_gap / 2.0
        c.setStrokeColor(self.divider_color)
        c.setLineWidth(0.6)
        c.line(mid_x, 4.0, mid_x, self.height - 2.0)

        for start_x, items in ((0.0, self._left_items), (self._col_w + self.col_gap, self._right_items)):
            cur_top = self.height - 2.0
            for p, ph, gap in items:
                p.drawOn(c, start_x, cur_top - ph)
                cur_top -= ph + gap

        c.restoreState()


class CheckboxRowFlowable(Flowable):
    """Single horizontal line of drawn checkboxes with labels to the right."""

    def __init__(
        self,
        options,
        font_name,
        font_size=9.5,
        text_color=colors.black,
        box_size=9.0,
        mark_style="check",
    ):
        super().__init__()
        self.options = options
        self.font_name = font_name
        self.font_size = float(font_size)
        self.text_color = text_color
        self.box_size = float(box_size)
        self.mark_style = mark_style
        self.width = 0.0
        self.height = max(self.box_size + 5.0, self.font_size + 5.0)
        self.text_gap = 4.5

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.saveState()
        c.setFont(self.font_name, self.font_size)

        widths = [
            self.box_size + self.text_gap + measure_text(c, label, self.font_name, self.font_size)
            for label, _ in self.options
        ]
        total_items_w = sum(widths)
        n = len(self.options)
        if n > 1:
            natural_gap = (self.width - total_items_w) / (n - 1)
            gap = min(28.0, max(10.0, natural_gap))
        else:
            gap = 0.0

        cur_x = 0.0
        y_box = (self.height - self.box_size) / 2.0
        y_text = y_box + 1.2

        for (label, checked), item_w in zip(self.options, widths):
            draw_checkbox_square(
                c,
                cur_x,
                y_box,
                self.box_size,
                checked,
                self.text_color,
                self.mark_style,
            )
            c.setFillColor(self.text_color)
            c.setFont(self.font_name, self.font_size)
            c.drawString(cur_x + self.box_size + self.text_gap, y_text, label)
            cur_x += item_w + gap

        c.restoreState()


class CheckboxListFlowable(Flowable):
    """1-column or 2-column list of drawn checkboxes with wrapped labels."""

    def __init__(
        self,
        options,
        label_style,
        columns=1,
        box_size=9.0,
        mark_style="check",
        row_gap=5.5,
        col_gap=18.0,
    ):
        super().__init__()
        self.options = options
        self.label_style = label_style
        self.columns = int(columns)
        self.box_size = float(box_size)
        self.mark_style = mark_style
        self.row_gap = float(row_gap)
        self.col_gap = float(col_gap)
        self.text_gap = 6.0
        self.width = 0.0
        self.height = 0.0
        self._rows = []
        self._col_w = 0.0

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        if self.columns == 1:
            self._col_w = availWidth
        else:
            self._col_w = (availWidth - self.col_gap * (self.columns - 1)) / self.columns
        text_w = self._col_w - self.box_size - self.text_gap

        self._rows = []
        total_h = 0.0
        for idx in range(0, len(self.options), self.columns):
            chunk = self.options[idx : idx + self.columns]
            row_items = []
            row_h = self.box_size + 2.0
            for label, checked in chunk:
                p = Paragraph(escape(label), self.label_style)
                _, ph = p.wrap(text_w, availHeight)
                row_items.append((p, ph, checked))
                row_h = max(row_h, ph)
            self._rows.append((row_items, row_h))
            total_h += row_h
        if len(self._rows) > 1:
            total_h += self.row_gap * (len(self._rows) - 1)
        self.height = total_h
        return self.width, self.height

    def draw(self):
        c = self.canv
        stroke_color = self.label_style.textColor
        cur_top = self.height
        first_line_offset = min(self.label_style.fontSize + 0.5, 10.5)

        for row_items, row_h in self._rows:
            for col_idx, (p, ph, checked) in enumerate(row_items):
                x_base = col_idx * (self._col_w + self.col_gap)
                p.drawOn(c, x_base + self.box_size + self.text_gap, cur_top - ph)
                y_box = cur_top - min(first_line_offset, ph)
                draw_checkbox_square(
                    c,
                    x_base,
                    y_box,
                    self.box_size,
                    checked,
                    stroke_color,
                    self.mark_style,
                )
            cur_top -= row_h + self.row_gap


class BlankFieldsRowFlowable(Flowable):
    """One row of fill-in-the-blank fields with drawn horizontal lines >= 100 pt."""

    def __init__(self, items, font_name, font_size=9.5, text_color=colors.black, line_color=colors.black):
        super().__init__()
        for label, line_len in items:
            if line_len < 100.0:
                raise ValueError(f"Blank line for '{label}' must be at least 100 pt.")
        self.items = items
        self.font_name = font_name
        self.font_size = float(font_size)
        self.text_color = text_color
        self.line_color = line_color
        self.width = 0.0
        self.height = self.font_size + 13.0

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return self.width, self.height

    def draw(self):
        c = self.canv
        c.saveState()
        c.setFont(self.font_name, self.font_size)

        label_gap = 6.0
        item_gap = 20.0
        cur_x = 0.0
        y_text = 4.5
        y_line = 3.2

        for label, line_len in self.items:
            c.setFillColor(self.text_color)
            c.setFont(self.font_name, self.font_size)
            c.drawString(cur_x, y_text, label)
            lw = measure_text(c, label, self.font_name, self.font_size)
            line_start = cur_x + lw + label_gap
            line_end = min(self.width, line_start + line_len)
            if line_end - line_start < 100.0:
                line_end = line_start + 100.0
            c.setStrokeColor(self.line_color)
            c.setLineWidth(0.8)
            c.line(line_start, y_line, line_end, y_line)
            cur_x = line_end + item_gap

        c.restoreState()


def make_styles(theme):
    """Create consistent ParagraphStyle objects for a document theme."""
    return {
        "title": ParagraphStyle(
            "DocTitle",
            fontName=theme["heading_font"],
            fontSize=16.0,
            leading=20.0,
            textColor=theme["primary"],
            spaceAfter=4.0,
        ),
        "h1": ParagraphStyle(
            "SectionH1",
            fontName=theme["heading_font"],
            fontSize=11.0,
            leading=14.0,
            textColor=theme["primary"],
            spaceBefore=10.0,
            spaceAfter=5.0,
        ),
        "h2": ParagraphStyle(
            "SectionH2",
            fontName=theme["heading_font"],
            fontSize=10.0,
            leading=13.0,
            textColor=theme["text"],
            spaceBefore=6.0,
            spaceAfter=4.0,
        ),
        "block_h1": ParagraphStyle(
            "BlockH1",
            fontName=theme["heading_font"],
            fontSize=10.5,
            leading=13.0,
            textColor=theme["primary"],
        ),
        "body": ParagraphStyle(
            "BodyText",
            fontName=theme["body_font"],
            fontSize=9.5,
            leading=13.0,
            textColor=theme["text"],
            spaceAfter=4.0,
        ),
        "kv": ParagraphStyle(
            "KVLine",
            fontName=theme["body_font"],
            fontSize=9.2,
            leading=12.5,
            textColor=theme["text"],
            spaceAfter=2.5,
        ),
        "checkbox_label": ParagraphStyle(
            "CheckboxLabel",
            fontName=theme["body_font"],
            fontSize=9.2,
            leading=12.5,
            textColor=theme["text"],
        ),
        "caption": ParagraphStyle(
            "TableCaption",
            fontName=theme["italic_font"],
            fontSize=8.8,
            leading=11.5,
            textColor=theme["muted"],
            spaceBefore=2.0,
            spaceAfter=4.0,
        ),
        "list_item": ParagraphStyle(
            "ListItem",
            fontName=theme["body_font"],
            fontSize=9.2,
            leading=12.5,
            textColor=theme["text"],
            leftIndent=18.0,
            bulletIndent=5.0,
            bulletFontName=theme["bold_font"],
            bulletFontSize=9.2,
            spaceAfter=3.0,
        ),
    }


def make_cell_paragraph(text, font_name, font_size, text_color, align="LEFT"):
    """Build a wrapped Paragraph for a table cell."""
    style = ParagraphStyle(
        f"Cell_{font_name}_{align}",
        fontName=font_name,
        fontSize=font_size,
        leading=font_size + 2.8,
        textColor=text_color,
        alignment=ALIGN_MAP[align],
    )
    return Paragraph(escape(text), style)


def build_kv_table_and_truth(block, theme, styles):
    """Build a Platypus Table and matching ground truth entries for a KV layout table."""
    story_parts = []
    caption = norm_text(block.get("caption"))
    if caption:
        story_parts.append(Paragraph(escape(caption), styles["caption"]))

    variant = block["style_variant"]
    rows = block["rows"]
    col_widths = block["col_widths"]
    font_size = 9.0

    table_data = []
    truth_cells = []
    truth_fields = []

    for r_idx, row in enumerate(rows):
        p_row = []
        t_row = []
        is_last = r_idx == len(rows) - 1
        for c_idx, raw_val in enumerate(row):
            val = norm_text(raw_val)
            t_row.append(val)
            is_label_col = (c_idx % 2) == 0

            if variant == "fee_summary":
                font_name = theme["bold_font"] if (is_last or is_label_col) else theme["body_font"]
                align = "LEFT" if is_label_col else "RIGHT"
            else:
                font_name = theme["bold_font"] if is_label_col else theme["body_font"]
                align = "LEFT"

            p_row.append(make_cell_paragraph(val, font_name, font_size, theme["text"], align))
        table_data.append(p_row)
        truth_cells.append(t_row)

        # Extract label -> value pairs in document reading order
        for c_idx in range(0, len(t_row), 2):
            key_text = t_row[c_idx]
            val_text = t_row[c_idx + 1]
            truth_fields.append(
                {
                    "key": key_text,
                    "value": val_text,
                    "kind": "blank" if val_text == "" else "text",
                    "in_table": True,
                }
            )

    tbl = Table(table_data, colWidths=col_widths, hAlign=block.get("halign", "LEFT"))
    style_cmds = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]

    if variant == "shaded_2col":
        style_cmds.extend(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#E6E9ED")),
                ("GRID", (0, 0), (-1, -1), 0.6, theme["border"]),
            ]
        )
    elif variant in ("borderless_4col", "borderless_2col"):
        style_cmds.extend(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    elif variant == "fee_summary":
        style_cmds.extend(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )

    tbl.setStyle(TableStyle(style_cmds))
    story_parts.append(tbl)

    truth_table = {
        "caption": caption,
        "header_rows": 0,
        "cells": truth_cells,
        "merges": [],
    }
    return story_parts, truth_table, truth_fields


def build_data_table_and_truth(block, theme, styles):
    """Build a headered Platypus Table and matching ground truth from one data spec."""
    story_parts = []
    caption = norm_text(block.get("caption"))
    if caption:
        story_parts.append(Paragraph(escape(caption), styles["caption"]))

    headers = [norm_text(h) for h in block["headers"]]
    ncols = len(headers)
    col_widths = block["col_widths"]
    col_aligns = block.get("col_aligns", ["LEFT"] * ncols)
    variant = block["style_variant"]
    font_size = block.get("font_size", 8.8)

    table_data = []
    truth_cells = []
    truth_merges = []
    truth_checkboxes = []
    truth_fields = []

    style_cmds = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]

    # Header row (row 0)
    hdr_text_color = colors.white if variant == "grid" else theme["primary"]
    table_data.append(
        [
            make_cell_paragraph(h, theme["bold_font"], font_size, hdr_text_color, col_aligns[i])
            for i, h in enumerate(headers)
        ]
    )
    truth_cells.append(headers)

    if variant == "grid":
        style_cmds.extend(
            [
                ("BACKGROUND", (0, 0), (-1, 0), theme["primary"]),
                ("GRID", (0, 0), (-1, -1), 0.6, theme["border"]),
            ]
        )
    elif variant == "hlines":
        style_cmds.extend(
            [
                ("LINEABOVE", (0, 0), (-1, 0), 1.1, theme["primary"]),
                ("LINEBELOW", (0, 0), (-1, 0), 1.0, theme["primary"]),
                ("LINEBELOW", (0, 1), (-1, -1), 0.5, theme["border"]),
                ("LINEBELOW", (0, -1), (-1, -1), 1.0, theme["primary"]),
            ]
        )

    # Body, section, and totals rows
    for row_spec in block["rows"]:
        r_idx = len(table_data)
        kind = row_spec["kind"]

        if kind == "section":
            sec_text = norm_text(row_spec["text"])
            p_row = [make_cell_paragraph(sec_text, theme["bold_font"], font_size, theme["primary"], "LEFT")]
            p_row.extend([""] * (ncols - 1))
            table_data.append(p_row)

            t_row = [sec_text] + [None] * (ncols - 1)
            truth_cells.append(t_row)
            truth_merges.append([r_idx, 0, 1, ncols])

            style_cmds.append(("SPAN", (0, r_idx), (ncols - 1, r_idx)))
            style_cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), theme["tint"]))

        elif kind == "data":
            p_row = []
            t_row = []
            for c_idx, cell in enumerate(row_spec["values"]):
                if isinstance(cell, dict) and "checkbox" in cell:
                    checked = bool(cell["checkbox"])
                    p_row.append(
                        CheckboxGraphic(
                            checked=checked,
                            size=9.0,
                            stroke_color=theme["text"],
                            mark_style=theme["mark_style"],
                        )
                    )
                    t_row.append("")
                    truth_checkboxes.append({"checked": checked, "in_table": True})
                    style_cmds.append(("ALIGN", (c_idx, r_idx), (c_idx, r_idx), "CENTER"))
                else:
                    val = norm_text(cell)
                    p_row.append(
                        make_cell_paragraph(val, theme["body_font"], font_size, theme["text"], col_aligns[c_idx])
                    )
                    t_row.append(val)
            table_data.append(p_row)
            truth_cells.append(t_row)

        elif kind == "total_span":
            label = norm_text(row_spec["label"])
            val = norm_text(row_spec["value"])
            span_cols = ncols - 1
            p_row = [make_cell_paragraph(label, theme["bold_font"], font_size, theme["text"], "RIGHT")]
            p_row.extend([""] * (span_cols - 1))
            p_row.append(make_cell_paragraph(val, theme["bold_font"], font_size, theme["text"], col_aligns[-1]))
            table_data.append(p_row)

            t_row = [label] + [None] * (span_cols - 1) + [val]
            truth_cells.append(t_row)
            truth_merges.append([r_idx, 0, 1, span_cols])
            truth_fields.append({"key": label, "value": val, "kind": "text", "in_table": True})

            style_cmds.append(("SPAN", (0, r_idx), (span_cols - 1, r_idx)))
            style_cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), theme["tint"]))

        elif kind == "total_multi":
            t_row = [""] * ncols
            p_row = [""] * ncols
            for key_col, key_str, val_col, val_str in row_spec["pairs"]:
                k_norm = norm_text(key_str)
                v_norm = norm_text(val_str)
                t_row[key_col] = k_norm
                t_row[val_col] = v_norm
                key_align = "RIGHT" if key_col > 0 else "LEFT"
                p_row[key_col] = make_cell_paragraph(k_norm, theme["bold_font"], font_size, theme["text"], key_align)
                p_row[val_col] = make_cell_paragraph(
                    v_norm, theme["bold_font"], font_size, theme["text"], col_aligns[val_col]
                )
                truth_fields.append({"key": k_norm, "value": v_norm, "kind": "text", "in_table": True})

            if "inline_cell" in row_spec:
                ic_col, ic_key, ic_val = row_spec["inline_cell"]
                k_norm = norm_text(ic_key)
                v_norm = norm_text(ic_val)
                cell_text = f"{k_norm} {v_norm}"
                t_row[ic_col] = cell_text
                p_row[ic_col] = make_cell_paragraph(
                    cell_text, theme["bold_font"], font_size, theme["text"], col_aligns[ic_col]
                )
                truth_fields.append({"key": k_norm, "value": v_norm, "kind": "text", "in_table": True})

            table_data.append(p_row)
            truth_cells.append(t_row)
            style_cmds.append(("BACKGROUND", (0, r_idx), (-1, r_idx), theme["tint"]))

    tbl = Table(table_data, colWidths=col_widths, hAlign="LEFT", repeatRows=1)
    tbl.setStyle(TableStyle(style_cmds))
    story_parts.append(tbl)

    truth_table = {
        "caption": caption,
        "header_rows": 1,
        "cells": truth_cells,
        "merges": truth_merges,
    }
    return story_parts, truth_table, truth_checkboxes, truth_fields


def render_document(doc_spec, output_dir):
    """Build both the PDF file and its exact ground truth JSON from one spec."""
    name = doc_spec["name"]
    theme = doc_spec["theme"]
    styles = make_styles(theme)

    pdf_path = os.path.join(output_dir, f"{name}.{EXT}")
    truth_path = os.path.join(output_dir, f"{name}.truth.json")

    story = []
    headings = []
    list_items = []
    tables = []
    checkboxes = []
    fields = []

    for block in doc_spec["blocks"]:
        btype = block["type"]

        if btype == "title":
            title_text = norm_text(block["text"])
            headings.append({"text": title_text, "level": 0})
            story.append(Paragraph(escape(title_text), styles["title"]))
            rule_style = theme.get("title_rule", "single")
            if rule_style == "double":
                story.append(RuleLineFlowable(color=theme["primary"], thickness=1.5, double=True, space_after=8.0))
            elif rule_style == "thick":
                story.append(RuleLineFlowable(color=theme["accent"], thickness=2.2, double=False, space_after=8.0))
            else:
                story.append(RuleLineFlowable(color=theme["primary"], thickness=1.0, double=False, space_after=8.0))

        elif btype == "title_with_right_field":
            title_text = norm_text(block["title"])
            fk = norm_text(block["field_key"])
            fv = norm_text(block["field_value"])
            headings.append({"text": title_text, "level": 0})
            fields.append({"key": fk, "value": fv, "kind": "text", "in_table": False})
            story.append(TitleRightFieldFlowable(title_text, fk, fv, theme))
            story.append(Spacer(1, 6.0))

        elif btype == "heading":
            h_text = norm_text(block["text"])
            level = int(block["level"])
            headings.append({"text": h_text, "level": level})
            style_key = "h1" if level == 1 else "h2"
            story.append(Paragraph(escape(h_text), styles[style_key]))
            if level == 1 and theme.get("section_rules"):
                story.append(RuleLineFlowable(color=theme["accent"], thickness=0.7, double=False, space_after=4.0))

        elif btype == "paragraph":
            p_text = norm_text(block["text"])
            story.append(Paragraph(escape(p_text), styles["body"]))

        elif btype == "kv_lines":
            items = [(norm_text(k), norm_text(v)) for k, v in block["items"]]
            for k, v in items:
                fields.append({"key": k, "value": v, "kind": "text", "in_table": False})
            if block.get("columns", 1) == 2:
                story.append(TwoColKVFlowable(items, styles["kv"]))
                story.append(Spacer(1, 4.0))
            else:
                for k, v in items:
                    story.append(Paragraph(f"<b>{escape(k)}</b> {escape(v)}", styles["kv"]))
                story.append(Spacer(1, 3.0))

        elif btype == "side_by_side_kv_blocks":
            left_blk = {
                "heading": norm_text(block["left"]["heading"]),
                "level": int(block["left"]["level"]),
                "items": [(norm_text(k), norm_text(v)) for k, v in block["left"]["items"]],
            }
            right_blk = {
                "heading": norm_text(block["right"]["heading"]),
                "level": int(block["right"]["level"]),
                "items": [(norm_text(k), norm_text(v)) for k, v in block["right"]["items"]],
            }
            for blk in (left_blk, right_blk):
                headings.append({"text": blk["heading"], "level": blk["level"]})
                for k, v in blk["items"]:
                    fields.append({"key": k, "value": v, "kind": "text", "in_table": False})
            story.append(
                SideBySideKVBlocksFlowable(
                    left_blk,
                    right_blk,
                    styles["block_h1"],
                    styles["kv"],
                    theme["border"],
                )
            )
            story.append(Spacer(1, 4.0))

        elif btype == "list":
            ordered = bool(block["ordered"])
            for idx, raw_item in enumerate(block["items"], 1):
                item_text = norm_text(raw_item)
                label = f"{idx}." if ordered else None
                bullet = label if ordered else "\u2022"
                list_items.append({"text": item_text, "label": label})
                story.append(Paragraph(escape(item_text), styles["list_item"], bulletText=bullet))
            story.append(Spacer(1, 3.0))

        elif btype == "checkbox_group":
            options = [(norm_text(lbl), bool(chk)) for lbl, chk in block["options"]]
            for lbl, chk in options:
                checkboxes.append({"checked": chk, "in_table": False})
                fields.append(
                    {
                        "key": lbl,
                        "value": "SELECTED" if chk else "NOT_SELECTED",
                        "kind": "checkbox",
                        "in_table": False,
                    }
                )
            layout = block["layout"]
            if layout == "row":
                story.append(
                    CheckboxRowFlowable(
                        options,
                        font_name=theme["body_font"],
                        font_size=9.2,
                        text_color=theme["text"],
                        box_size=9.0,
                        mark_style=theme["mark_style"],
                    )
                )
            elif layout == "two_col":
                story.append(
                    CheckboxListFlowable(
                        options,
                        label_style=styles["checkbox_label"],
                        columns=2,
                        box_size=9.0,
                        mark_style=theme["mark_style"],
                        row_gap=6.0,
                    )
                )
            else:
                story.append(
                    CheckboxListFlowable(
                        options,
                        label_style=styles["checkbox_label"],
                        columns=1,
                        box_size=9.0,
                        mark_style=theme["mark_style"],
                        row_gap=block.get("row_gap", 5.5),
                    )
                )
            story.append(Spacer(1, 5.0))

        elif btype == "blank_row":
            items = [(norm_text(lbl), float(length)) for lbl, length in block["items"]]
            for lbl, _ in items:
                fields.append({"key": lbl, "value": "", "kind": "blank", "in_table": False})
            story.append(
                BlankFieldsRowFlowable(
                    items,
                    font_name=theme["bold_font"],
                    font_size=9.2,
                    text_color=theme["text"],
                    line_color=theme["text"],
                )
            )
            story.append(Spacer(1, 6.0))

        elif btype == "kv_table":
            parts, t_table, t_fields = build_kv_table_and_truth(block, theme, styles)
            story.extend(parts)
            story.append(Spacer(1, 6.0))
            tables.append(t_table)
            fields.extend(t_fields)

        elif btype == "data_table":
            parts, t_table, t_cbs, t_fields = build_data_table_and_truth(block, theme, styles)
            story.extend(parts)
            story.append(Spacer(1, 6.0))
            tables.append(t_table)
            checkboxes.extend(t_cbs)
            fields.extend(t_fields)

        elif btype == "spacer":
            story.append(Spacer(1, float(block["height"])))

        elif btype == "page_break":
            story.append(PageBreak())

        else:
            raise ValueError(f"Unknown block type: {btype}")

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=letter,
        leftMargin=theme["margin_x"],
        rightMargin=theme["margin_x"],
        topMargin=theme["margin_y"],
        bottomMargin=theme["margin_y"],
        invariant=1,
        title=headings[0]["text"] if headings else name,
        author="Form Document Generator",
    )
    doc.build(story)

    truth = {
        "document": f"{name}.{EXT}",
        "headings": headings,
        "list_items": list_items,
        "tables": tables,
        "checkboxes": checkboxes,
        "fields": fields,
    }
    with open(truth_path, "w", encoding="utf-8") as fh:
        json.dump(truth, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def spec_loan_application():
    """1. loan_application.pdf (2 pages)."""
    debts = [
        ("First Horizon Bank", "Mortgage", 245000.00, 1620.00),
        ("Summit Auto Finance", "Auto Loan", 14850.00, 385.00),
        ("Crestline Credit Union", "Credit Card", 4200.00, 125.00),
        ("Great Lakes Education", "Student Loan", 18400.00, 210.00),
        ("Harbor Retail Card", "Credit Card", 1950.00, 65.00),
    ]
    total_monthly = sum(row[3] for row in debts)

    debt_rows = [
        {
            "kind": "data",
            "values": [lender, dtype, f"${bal:,.2f}", f"${monthly:,.2f}"],
        }
        for lender, dtype, bal, monthly in debts
    ]
    debt_rows.append(
        {
            "kind": "total_span",
            "label": "Total monthly obligations",
            "value": f"${total_monthly:,.2f}",
        }
    )

    return {
        "name": "loan_application",
        "theme": {
            "heading_font": "Helvetica-Bold",
            "body_font": "Helvetica",
            "bold_font": "Helvetica-Bold",
            "italic_font": "Helvetica-Oblique",
            "primary": colors.HexColor("#1B365D"),
            "accent": colors.HexColor("#3B6998"),
            "tint": colors.HexColor("#EDF2F7"),
            "border": colors.HexColor("#94A3B8"),
            "text": colors.HexColor("#111827"),
            "muted": colors.HexColor("#4B5563"),
            "mark_style": "check",
            "title_rule": "thick",
            "section_rules": True,
            "margin_x": 54.0,
            "margin_y": 50.0,
        },
        "blocks": [
            {"type": "title", "text": "Personal Loan Application"},
            {"type": "heading", "level": 1, "text": "Applicant Details"},
            {
                "type": "kv_lines",
                "columns": 2,
                "items": [
                    ("Full Name:", "Rachel M. Donovan"),
                    ("Date of Birth:", "1987-04-19"),
                    ("Email Address:", "r.donovan@northstar.example"),
                    ("Phone Number:", "(312) 555-0194"),
                    ("Street Address:", "2840 N. Lakewood Ave"),
                    ("City, State, ZIP:", "Chicago, IL 60657"),
                    ("Housing Status:", "Homeowner"),
                    ("Years at Address:", "6"),
                ],
            },
            {"type": "heading", "level": 1, "text": "Employment Details"},
            {
                "type": "kv_table",
                "style_variant": "borderless_4col",
                "col_widths": [112.0, 140.0, 112.0, 140.0],
                "rows": [
                    ["Employer Name", "Midwest Precision Logistics", "Employment Status", "Full-Time"],
                    ["Job Title", "Operations Manager", "Start Date", "2019-08-12"],
                    ["Annual Gross Income", "$118,500.00", "Pay Frequency", "Biweekly"],
                    ["Work Phone", "(312) 555-0142", "Supervisor Name", "Kenneth Alvarez"],
                ],
            },
            {"type": "heading", "level": 1, "text": "Loan Purpose"},
            {
                "type": "checkbox_group",
                "layout": "row",
                "options": [
                    ("Home Repair", True),
                    ("Debt Payoff", False),
                    ("Auto Purchase", False),
                    ("Education", False),
                    ("Medical", False),
                ],
            },
            {"type": "heading", "level": 1, "text": "Existing Debt Obligations"},
            {
                "type": "data_table",
                "caption": "Table 1: Summary of Existing Monthly Debts",
                "style_variant": "grid",
                "headers": ["Lender", "Type", "Balance", "Monthly payment"],
                "col_widths": [184.0, 100.0, 110.0, 110.0],
                "col_aligns": ["LEFT", "LEFT", "RIGHT", "RIGHT"],
                "rows": debt_rows,
            },
            {"type": "page_break"},
            {"type": "heading", "level": 1, "text": "Required Supporting Documents"},
            {
                "type": "list",
                "ordered": True,
                "items": [
                    "Two most recent consecutive pay stubs showing year-to-date earnings.",
                    "Government-issued photo identification such as a driver's license or passport.",
                    "Most recent 60 days of primary checking and savings account statements.",
                ],
            },
            {"type": "heading", "level": 1, "text": "Applicant Declarations"},
            {
                "type": "checkbox_group",
                "layout": "stack",
                "row_gap": 7.0,
                "options": [
                    (
                        "I certify that all information provided in this loan application is complete and accurate to the best of my knowledge.",
                        True,
                    ),
                    (
                        "I authorize Heartland Valley Credit to verify my employment, income, and credit history with consumer reporting agencies.",
                        True,
                    ),
                    (
                        "I acknowledge receipt of the electronic disclosure notice and consent to receive account communications electronically.",
                        True,
                    ),
                    (
                        "I elect optional payment protection coverage and understand that separate policy terms and monthly fees apply.",
                        False,
                    ),
                ],
            },
            {"type": "spacer", "height": 10.0},
            {"type": "heading", "level": 1, "text": "Authorization and Signature"},
            {
                "type": "blank_row",
                "items": [
                    ("Applicant Signature:", 220.0),
                    ("Date:", 120.0),
                ],
            },
        ],
    }


def spec_shipping_bill_of_lading():
    """2. shipping_bill_of_lading.pdf (1 page)."""
    cargo = [
        ("PTE-01/12", 12, "Kiln-dried Douglas fir planks", 4200.0, 8.40),
        ("PTE-13/20", 8, "Laminated cedar beams", 3650.0, 7.20),
        ("PTE-21/35", 15, "Marine-grade birch plywood", 2880.0, 5.60),
        ("PTE-36/41", 6, "Finished oak stair treads", 1940.0, 3.85),
        ("PTE-42/51", 10, "Brass architectural hinges", 620.0, 1.15),
        ("PTE-52/55", 4, "Exterior wood sealant", 860.0, 1.30),
    ]
    total_pkgs = sum(item[1] for item in cargo)
    total_weight = sum(item[3] for item in cargo)
    total_volume = sum(item[4] for item in cargo)

    cargo_rows = [
        {
            "kind": "data",
            "values": [marks, str(pkgs), desc, f"{wt:,.1f}", f"{vol:.2f}"],
        }
        for marks, pkgs, desc, wt, vol in cargo
    ]
    cargo_rows.append(
        {
            "kind": "total_multi",
            "pairs": [
                (0, "Total Pkgs:", 1, str(total_pkgs)),
                (2, "Total Weight (kg):", 3, f"{total_weight:,.1f}"),
            ],
            "inline_cell": (4, "Total m3:", f"{total_volume:.2f}"),
        }
    )

    return {
        "name": "shipping_bill_of_lading",
        "theme": {
            "heading_font": "Times-Bold",
            "body_font": "Times-Roman",
            "bold_font": "Times-Bold",
            "italic_font": "Times-Italic",
            "primary": colors.HexColor("#1F2937"),
            "accent": colors.HexColor("#374151"),
            "tint": colors.HexColor("#F3F4F6"),
            "border": colors.HexColor("#374151"),
            "text": colors.HexColor("#111111"),
            "muted": colors.HexColor("#4B5563"),
            "mark_style": "cross",
            "title_rule": "double",
            "section_rules": False,
            "margin_x": 54.0,
            "margin_y": 48.0,
        },
        "blocks": [
            {
                "type": "title_with_right_field",
                "title": "Ocean Bill of Lading",
                "field_key": "B/L No:",
                "field_value": "PACL-2025-88412",
            },
            {
                "type": "side_by_side_kv_blocks",
                "left": {
                    "heading": "Shipper",
                    "level": 1,
                    "items": [
                        ("Company:", "Pacific Timber Exports Ltd."),
                        ("Address:", "1420 Harbor Way, Tacoma, WA 98421"),
                        ("Contact:", "Martin Lindqvist"),
                        ("Phone:", "+1-253-555-0148"),
                    ],
                },
                "right": {
                    "heading": "Consignee",
                    "level": 1,
                    "items": [
                        ("Company:", "Nordic Joinery Imports GmbH"),
                        ("Address:", "Am Sandtorkai 48, 20457 Hamburg"),
                        ("Contact:", "Hanna Lindemann"),
                        ("Phone:", "+49-40-555-0192"),
                    ],
                },
            },
            {"type": "heading", "level": 1, "text": "Cargo Particulars"},
            {
                "type": "data_table",
                "caption": None,
                "style_variant": "grid",
                "font_size": 8.6,
                "headers": ["Marks", "Packages", "Description", "Weight kg", "Volume m3"],
                "col_widths": [76.0, 58.0, 200.0, 80.0, 90.0],
                "col_aligns": ["LEFT", "RIGHT", "LEFT", "RIGHT", "RIGHT"],
                "rows": cargo_rows,
            },
            {"type": "heading", "level": 1, "text": "Freight Terms"},
            {
                "type": "checkbox_group",
                "layout": "row",
                "options": [
                    ("Prepaid", True),
                    ("Collect", False),
                ],
            },
            {"type": "heading", "level": 1, "text": "Carrier Conditions"},
            {
                "type": "list",
                "ordered": False,
                "items": [
                    "Goods received in apparent good order and condition unless exceptions are noted on the manifest.",
                    "Claims for shortage or transit damage must be submitted in writing within 14 days of delivery.",
                    "Shipper warrants that declared package counts, gross weights, and cargo descriptions are accurate.",
                ],
            },
            {"type": "heading", "level": 1, "text": "Carrier Execution"},
            {
                "type": "blank_row",
                "items": [
                    ("Carrier Signature:", 280.0),
                ],
            },
            {
                "type": "blank_row",
                "items": [
                    ("Place of Issue:", 165.0),
                    ("Date of Issue:", 140.0),
                ],
            },
        ],
    }


def spec_job_application():
    """3. job_application.pdf (2 pages)."""
    questions = [
        ("Are you legally authorized to work in the United States?", True, False),
        ("Will you now or in the future require sponsorship for an employment visa?", False, True),
        ("Have you previously been employed by Meridian Ridge Technologies?", False, True),
        ("Are you willing to undergo a standard pre-employment background check?", True, False),
        ("Can you travel up to 15 percent of the time for regional client meetings?", True, False),
    ]
    question_rows = [
        {
            "kind": "data",
            "values": [q_text, {"checkbox": yes_chk}, {"checkbox": no_chk}],
        }
        for q_text, yes_chk, no_chk in questions
    ]

    education = [
        ("University of Washington", "M.S.", "Information Systems", "2018"),
        ("Oregon State University", "B.S.", "Computer Science", "2016"),
        ("Pacific Cloud Institute", "Certificate", "Enterprise Architecture", "2021"),
        ("Cascadia Technical High School", "Diploma", "General Studies", "2012"),
    ]
    education_rows = [{"kind": "data", "values": list(row)} for row in education]

    return {
        "name": "job_application",
        "theme": {
            "heading_font": "Helvetica-Bold",
            "body_font": "Helvetica",
            "bold_font": "Helvetica-Bold",
            "italic_font": "Helvetica-Oblique",
            "primary": colors.HexColor("#115E59"),
            "accent": colors.HexColor("#0D9488"),
            "tint": colors.HexColor("#F0FDFA"),
            "border": colors.HexColor("#9CA3AF"),
            "text": colors.HexColor("#111827"),
            "muted": colors.HexColor("#4B5563"),
            "mark_style": "check",
            "title_rule": "single",
            "section_rules": False,
            "margin_x": 54.0,
            "margin_y": 50.0,
        },
        "blocks": [
            {"type": "title", "text": "Employment Application Form"},
            {"type": "heading", "level": 1, "text": "Personal Details"},
            {
                "type": "kv_table",
                "style_variant": "shaded_2col",
                "col_widths": [168.0, 336.0],
                "rows": [
                    ["Full Legal Name", "Samuel K. Bennett"],
                    ["Preferred Name", ""],
                    ["Email Address", "s.bennett@veridianmail.example"],
                    ["Mobile Phone", "(206) 555-0175"],
                    ["Street Address", "915 Mercer Street, Unit 304"],
                    ["City and State", "Seattle, WA"],
                    ["Postal Code", "98109"],
                    ["Position Applied For", "Senior Systems Analyst"],
                    ["Desired Start Date", "2025-07-07"],
                ],
            },
            {"type": "spacer", "height": 6.0},
            {"type": "heading", "level": 1, "text": "Eligibility Questions"},
            {
                "type": "data_table",
                "caption": None,
                "style_variant": "grid",
                "headers": ["Question", "Yes", "No"],
                "col_widths": [404.0, 50.0, 50.0],
                "col_aligns": ["LEFT", "CENTER", "CENTER"],
                "rows": question_rows,
            },
            {"type": "page_break"},
            {"type": "heading", "level": 1, "text": "Education History"},
            {
                "type": "data_table",
                "caption": "Table 1: Academic Degrees and Professional Credentials",
                "style_variant": "grid",
                "headers": ["Institution", "Credential", "Field of Study", "Graduation Year"],
                "col_widths": [184.0, 92.0, 146.0, 82.0],
                "col_aligns": ["LEFT", "LEFT", "LEFT", "CENTER"],
                "rows": education_rows,
            },
            {"type": "spacer", "height": 6.0},
            {"type": "heading", "level": 1, "text": "Work Availability"},
            {
                "type": "checkbox_group",
                "layout": "stack",
                "row_gap": 6.0,
                "options": [
                    ("Full-time (40 hours per week)", True),
                    ("Part-time (20 to 30 hours per week)", False),
                    ("Hybrid schedule (3 days on-site)", True),
                    ("Weekend or evening rotation", False),
                ],
            },
            {"type": "spacer", "height": 6.0},
            {"type": "heading", "level": 1, "text": "Additional information"},
            {
                "type": "paragraph",
                "text": (
                    "Over the past seven years I have led enterprise ERP migrations and automated "
                    "compliance reporting pipelines for multi-site logistics teams. I hold active "
                    "ITIL Foundation and Project Management Professional certifications, and I am "
                    "available to start on the requested date without relocation assistance."
                ),
            },
        ],
    }


def spec_lab_test_requisition():
    """4. lab_test_requisition.pdf (1 page)."""
    panel_spec = [
        (
            "Hematology Panel",
            [
                ("Complete Blood Count (CBC)", "85025", True),
                ("Hemoglobin A1c", "83036", True),
                ("Prothrombin Time (PT/INR)", "85610", False),
            ],
        ),
        (
            "Chemistry and Lipid Panel",
            [
                ("Comprehensive Metabolic Panel", "80053", True),
                ("Lipid Panel (Fasting)", "80061", True),
                ("Thyroid Stimulating Hormone (TSH)", "84443", False),
                ("Vitamin D, 25-Hydroxy", "82306", True),
            ],
        ),
        (
            "Immunology and Urinalysis",
            [
                ("Urinalysis, Complete", "81001", False),
                ("C-Reactive Protein (CRP)", "86140", True),
                ("Hepatitis B Surface Antigen", "87340", False),
            ],
        ),
    ]

    test_rows = []
    for section_name, tests in panel_spec:
        test_rows.append({"kind": "section", "text": section_name})
        for test_name, code, requested in tests:
            test_rows.append(
                {
                    "kind": "data",
                    "values": [test_name, code, {"checkbox": requested}],
                }
            )

    return {
        "name": "lab_test_requisition",
        "theme": {
            "heading_font": "Helvetica-Bold",
            "body_font": "Helvetica",
            "bold_font": "Helvetica-Bold",
            "italic_font": "Helvetica-Oblique",
            "primary": colors.HexColor("#7F1D1D"),
            "accent": colors.HexColor("#991B1B"),
            "tint": colors.HexColor("#F9ECEE"),
            "border": colors.HexColor("#9CA3AF"),
            "text": colors.HexColor("#111827"),
            "muted": colors.HexColor("#4B5563"),
            "mark_style": "cross",
            "title_rule": "thick",
            "section_rules": False,
            "margin_x": 54.0,
            "margin_y": 42.0,
        },
        "blocks": [
            {"type": "title", "text": "Clinical Laboratory Test Requisition"},
            {"type": "heading", "level": 1, "text": "Patient Details"},
            {
                "type": "kv_lines",
                "columns": 1,
                "items": [
                    ("Patient Name:", "Elena Rostova"),
                    ("Date of Birth:", "1984-09-14"),
                    ("Medical Record No:", "MRN-604912"),
                    ("Sex:", "Female"),
                    ("Phone Number:", "(617) 555-0183"),
                    ("Insurance Provider:", "Beacon Mutual Health"),
                    ("Policy ID:", "BMH-9924180"),
                ],
            },
            {"type": "heading", "level": 1, "text": "Requested Test Panel"},
            {
                "type": "data_table",
                "caption": None,
                "style_variant": "grid",
                "font_size": 8.5,
                "headers": ["Test", "Code", "Requested"],
                "col_widths": [334.0, 90.0, 80.0],
                "col_aligns": ["LEFT", "CENTER", "CENTER"],
                "rows": test_rows,
            },
            {"type": "heading", "level": 1, "text": "Specimen Type"},
            {
                "type": "checkbox_group",
                "layout": "row",
                "options": [
                    ("Whole Blood", True),
                    ("Serum", True),
                    ("Plasma", False),
                    ("Urine", False),
                ],
            },
            {"type": "heading", "level": 1, "text": "Clinician Authorization"},
            {
                "type": "blank_row",
                "items": [
                    ("Ordering clinician:", 280.0),
                ],
            },
            {
                "type": "blank_row",
                "items": [
                    ("Signature:", 210.0),
                    ("Date:", 130.0),
                ],
            },
        ],
    }


def spec_utility_service_request():
    """5. utility_service_request.pdf (1 page)."""
    readings = [
        ("Electric (kWh)", 14280, 14915),
        ("Water (gal)", 38400, 41150),
        ("Irrigation (gal)", 5120, 5490),
        ("Gas (therms)", 1842, 1896),
    ]
    meter_rows = [
        {
            "kind": "data",
            "values": [meter, f"{prev:,}", f"{curr:,}", f"{curr - prev:,}"],
        }
        for meter, prev, curr in readings
    ]

    connection_fee = 45.00
    deposit = 125.00
    total_due = connection_fee + deposit

    return {
        "name": "utility_service_request",
        "theme": {
            "heading_font": "Helvetica-Bold",
            "body_font": "Times-Roman",
            "bold_font": "Times-Bold",
            "italic_font": "Times-Italic",
            "primary": colors.HexColor("#1E293B"),
            "accent": colors.HexColor("#B45309"),
            "tint": colors.HexColor("#FEF3C7"),
            "border": colors.HexColor("#CBD5E1"),
            "text": colors.HexColor("#111827"),
            "muted": colors.HexColor("#475569"),
            "mark_style": "check",
            "title_rule": "single",
            "section_rules": True,
            "margin_x": 54.0,
            "margin_y": 44.0,
        },
        "blocks": [
            {"type": "title", "text": "Municipal Utility Service Request"},
            {"type": "heading", "level": 1, "text": "Account Details"},
            {
                "type": "kv_table",
                "style_variant": "borderless_2col",
                "col_widths": [150.0, 354.0],
                "rows": [
                    ["Account Number:", "U-408291-07"],
                    ["Account Holder:", "David Okafor"],
                    ["Service Address:", "742 Birchwood Lane, Apt 4B, Portland, OR 97205"],
                    ["Billing Email:", "d.okafor@cedarvale.example"],
                    ["Contact Phone:", "(503) 555-0164"],
                    ["Effective Date:", "2025-06-01"],
                ],
            },
            {"type": "heading", "level": 1, "text": "Service Type"},
            {
                "type": "checkbox_group",
                "layout": "two_col",
                "options": [
                    ("Residential Electric", True),
                    ("Commercial Electric", False),
                    ("Municipal Water", True),
                    ("Natural Gas", False),
                    ("Stormwater Drainage", False),
                    ("Curbside Recycling", False),
                ],
            },
            {"type": "heading", "level": 1, "text": "Meter Readings"},
            {
                "type": "data_table",
                "caption": None,
                "style_variant": "hlines",
                "headers": ["Meter", "Previous", "Current", "Usage"],
                "col_widths": [194.0, 105.0, 105.0, 100.0],
                "col_aligns": ["LEFT", "RIGHT", "RIGHT", "RIGHT"],
                "rows": meter_rows,
            },
            {"type": "heading", "level": 1, "text": "Fee Summary"},
            {
                "type": "kv_table",
                "style_variant": "fee_summary",
                "col_widths": [180.0, 100.0],
                "rows": [
                    ["Connection fee", f"${connection_fee:,.2f}"],
                    ["Deposit", f"${deposit:,.2f}"],
                    ["Total due", f"${total_due:,.2f}"],
                ],
            },
            {"type": "heading", "level": 1, "text": "Notes"},
            {
                "type": "paragraph",
                "text": (
                    "Please provide unobstructed access to the exterior meter enclosure between "
                    "8:00 AM and 4:00 PM on the effective date. The refundable security deposit "
                    "will be credited automatically after twelve consecutive on-time monthly payments."
                ),
            },
            {"type": "spacer", "height": 8.0},
            {
                "type": "blank_row",
                "items": [
                    ("Customer Signature:", 260.0),
                ],
            },
        ],
    }


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(f"Usage: python {argv[0]} OUTPUT_DIR\n")
        return 1

    output_dir = argv[1]
    os.makedirs(output_dir, exist_ok=True)

    builders = [
        spec_loan_application,
        spec_shipping_bill_of_lading,
        spec_job_application,
        spec_lab_test_requisition,
        spec_utility_service_request,
    ]
    for build_spec in builders:
        render_document(build_spec(), output_dir)

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
