#!/usr/bin/env python3
"""Generate five realistic business PDFs and matching ground truth JSON files."""

import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pymupdf

EXT = "pdf"

LETTER_W, LETTER_H = 612.0, 792.0
A4_W, A4_H = 595.28, 841.89

FIXED_DATE = "D:20261015090000Z"

COLOR_BLACK = (0.0, 0.0, 0.0)
COLOR_CHARCOAL = (0.12, 0.14, 0.18)
COLOR_NAVY = (0.09, 0.18, 0.31)
COLOR_FOREST = (0.10, 0.28, 0.20)
COLOR_SLATE = (0.32, 0.36, 0.42)
COLOR_RULE = (0.45, 0.49, 0.54)
COLOR_GRID = (0.25, 0.28, 0.32)
COLOR_LIGHT_FILL = (0.93, 0.95, 0.97)
COLOR_HEADER_FILL = (0.91, 0.93, 0.96)


def normalize_spaces(text: str) -> str:
    return " ".join(text.split())


def measure_text(text: str, fontname: str, fontsize: float) -> float:
    return float(pymupdf.get_text_length(text, fontname=fontname, fontsize=fontsize))


def wrap_text(text: str, fontname: str, fontsize: float, max_width: float) -> List[str]:
    words = text.split()
    if not words:
        return [""]
    lines: List[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if measure_text(candidate, fontname, fontsize) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def wrap_text_prefixed(
    prefix: str,
    prefix_font: str,
    body: str,
    body_font: str,
    fontsize: float,
    max_width: float,
) -> Tuple[str, List[str]]:
    """Wrap body text where line 1 starts immediately after a bold prefix."""
    prefix_w = measure_text(prefix + " ", prefix_font, fontsize)
    first_avail = max(40.0, max_width - prefix_w)
    words = body.split()
    if not words:
        return "", []

    first_words: List[str] = []
    idx = 0
    while idx < len(words):
        cand = " ".join(first_words + [words[idx]])
        if measure_text(cand, body_font, fontsize) <= first_avail:
            first_words.append(words[idx])
            idx += 1
        else:
            if not first_words:
                first_words.append(words[idx])
                idx += 1
            break

    first_line = " ".join(first_words)
    rest_text = " ".join(words[idx:])
    rest_lines = wrap_text(rest_text, body_font, fontsize, max_width) if rest_text else []
    return first_line, rest_lines


class TruthDocument:
    """Builds a PyMuPDF document and its synchronized ground-truth record."""

    def __init__(self, name: str, width: float, height: float, author: str, subject: str) -> None:
        self.name = name
        self.width = width
        self.height = height
        self.author = author
        self.subject = subject
        self.doc = pymupdf.open()
        self.page: pymupdf.Page = self.doc.new_page(width=width, height=height)
        self.headings: List[Dict[str, Any]] = []
        self.list_items: List[Dict[str, Any]] = []
        self.tables: List[Dict[str, Any]] = []
        self.checkboxes: List[Dict[str, Any]] = []
        self.fields: List[Dict[str, Any]] = []

    def new_page(self) -> pymupdf.Page:
        self.page = self.doc.new_page(width=self.width, height=self.height)
        return self.page

    def draw_text(
        self,
        x: float,
        baseline_y: float,
        text: str,
        fontname: str,
        fontsize: float,
        color: Tuple[float, float, float] = COLOR_BLACK,
        align: str = "left",
        col_width: Optional[float] = None,
    ) -> None:
        draw_x = x
        if align == "right" and col_width is not None:
            w = measure_text(text, fontname, fontsize)
            draw_x = x + col_width - w
        elif align == "center" and col_width is not None:
            w = measure_text(text, fontname, fontsize)
            draw_x = x + (col_width - w) / 2.0
        self.page.insert_text(
            pymupdf.Point(draw_x, baseline_y),
            text,
            fontname=fontname,
            fontsize=fontsize,
            color=color,
        )

    def draw_heading(
        self,
        x: float,
        top_y: float,
        text: str,
        level: int,
        fontname: str,
        fontsize: float,
        max_width: float,
        color: Tuple[float, float, float] = COLOR_BLACK,
        line_height: Optional[float] = None,
        underline_width: Optional[float] = None,
        underline_color: Tuple[float, float, float] = COLOR_RULE,
        bg_fill: Optional[Tuple[float, float, float]] = None,
    ) -> float:
        """Render a heading, record it in ground truth, and return the next y."""
        lines = wrap_text(text, fontname, fontsize, max_width)
        lh = line_height if line_height is not None else fontsize * 1.25

        if bg_fill is not None:
            box_h = len(lines) * lh + 6.0
            self.page.draw_rect(
                pymupdf.Rect(x, top_y, x + max_width, top_y + box_h),
                color=None,
                fill=bg_fill,
                width=0.0,
            )
            cur_y = top_y + 3.0 + fontsize * 0.82
            text_x = x + 6.0
        else:
            cur_y = top_y + fontsize * 0.82
            text_x = x

        for line in lines:
            self.draw_text(text_x, cur_y, line, fontname, fontsize, color=color)
            cur_y += lh

        last_baseline = cur_y - lh
        self.headings.append({"text": " ".join(lines), "level": level})

        if bg_fill is not None:
            return top_y + len(lines) * lh + 6.0

        end_y = last_baseline + fontsize * 0.25
        if underline_width is not None:
            rule_y = last_baseline + 4.5
            self.page.draw_line(
                pymupdf.Point(x, rule_y),
                pymupdf.Point(x + underline_width, rule_y),
                color=underline_color,
                width=1.1,
            )
            end_y = rule_y + 2.0
        return end_y

    def draw_paragraph(
        self,
        x: float,
        top_y: float,
        text: str,
        fontname: str,
        fontsize: float,
        max_width: float,
        line_height: float,
        color: Tuple[float, float, float] = COLOR_CHARCOAL,
    ) -> float:
        lines = wrap_text(text, fontname, fontsize, max_width)
        cur_y = top_y + fontsize * 0.82
        for line in lines:
            self.draw_text(x, cur_y, line, fontname, fontsize, color=color)
            cur_y += line_height
        return cur_y - line_height + fontsize * 0.28

    def draw_list_item(
        self,
        x: float,
        top_y: float,
        text: str,
        label: Optional[str],
        fontname: str,
        fontsize: float,
        max_width: float,
        line_height: float,
        indent: float = 16.0,
        bullet_char: str = "\u2022",
        label_font: Optional[str] = None,
        color: Tuple[float, float, float] = COLOR_CHARCOAL,
    ) -> float:
        """Render a bulleted or numbered list item and record it in ground truth."""
        marker = label if label is not None else bullet_char
        m_font = label_font if label_font is not None else fontname
        lines = wrap_text(text, fontname, fontsize, max_width - indent)
        cur_y = top_y + fontsize * 0.82
        self.draw_text(x, cur_y, marker, m_font, fontsize, color=color)
        for line in lines:
            self.draw_text(x + indent, cur_y, line, fontname, fontsize, color=color)
            cur_y += line_height
        self.list_items.append({"text": " ".join(lines), "label": label})
        return cur_y - line_height + fontsize * 0.28

    def draw_kv_field(
        self,
        x: float,
        baseline_y: float,
        key: str,
        value: str,
        key_font: str,
        val_font: str,
        fontsize: float,
        color: Tuple[float, float, float] = COLOR_BLACK,
        gap: float = 4.0,
    ) -> None:
        self.draw_text(x, baseline_y, key, key_font, fontsize, color=color)
        kw = measure_text(key, key_font, fontsize)
        self.draw_text(x + kw + gap, baseline_y, value, val_font, fontsize, color=color)
        self.fields.append(
            {"key": key, "value": value, "kind": "text", "in_table": False}
        )

    def draw_blank_field(
        self,
        x: float,
        baseline_y: float,
        key: str,
        key_font: str,
        fontsize: float,
        line_length: float,
        gap: float = 6.0,
        color: Tuple[float, float, float] = COLOR_BLACK,
    ) -> None:
        self.draw_text(x, baseline_y, key, key_font, fontsize, color=color)
        kw = measure_text(key, key_font, fontsize)
        line_x0 = x + kw + gap
        line_y = baseline_y + 1.5
        self.page.draw_line(
            pymupdf.Point(line_x0, line_y),
            pymupdf.Point(line_x0 + line_length, line_y),
            color=color,
            width=0.8,
        )
        self.fields.append(
            {"key": key, "value": "", "kind": "blank", "in_table": False}
        )

    def draw_checkbox(
        self,
        x: float,
        baseline_y: float,
        label: str,
        checked: bool,
        fontname: str,
        fontsize: float,
        box_size: float = 9.0,
        in_table: bool = False,
        color: Tuple[float, float, float] = COLOR_BLACK,
    ) -> None:
        by = baseline_y - 0.36 * fontsize - box_size / 2.0
        rect = pymupdf.Rect(x, by, x + box_size, by + box_size)
        self.page.draw_rect(rect, color=COLOR_BLACK, fill=None, width=0.85)
        if checked:
            pad = 1.6
            self.page.draw_line(
                pymupdf.Point(x + pad, by + pad),
                pymupdf.Point(x + box_size - pad, by + box_size - pad),
                color=COLOR_BLACK,
                width=0.9,
            )
            self.page.draw_line(
                pymupdf.Point(x + pad, by + box_size - pad),
                pymupdf.Point(x + box_size - pad, by + pad),
                color=COLOR_BLACK,
                width=0.9,
            )
        self.draw_text(x + box_size + 6.0, baseline_y, label, fontname, fontsize, color=color)
        self.checkboxes.append({"checked": checked, "in_table": in_table})
        self.fields.append(
            {
                "key": label,
                "value": "SELECTED" if checked else "NOT_SELECTED",
                "kind": "checkbox",
                "in_table": in_table,
            }
        )

    def draw_table(
        self,
        x: float,
        top_y: float,
        col_widths: Sequence[float],
        col_aligns: Sequence[str],
        rows: Sequence[Sequence[Optional[str]]],
        header_rows: int = 1,
        merges: Optional[Sequence[Sequence[int]]] = None,
        caption: Optional[str] = None,
        style: str = "grid",  # "grid", "horizontal", "none"
        header_font: str = "hebo",
        body_font: str = "helv",
        fontsize: float = 9.5,
        header_fontsize: Optional[float] = None,
        min_header_h: float = 24.0,
        min_row_h: float = 22.0,
        h_pad: float = 5.0,
        v_pad: float = 4.0,
        line_height: Optional[float] = None,
        header_fill: Optional[Tuple[float, float, float]] = None,
        total_row_index: Optional[int] = None,
        rule_color: Tuple[float, float, float] = COLOR_GRID,
        header_rule_width: float = 1.1,
        row_rule_width: float = 0.6,
        allow_page_break: bool = False,
        bottom_margin: float = 54.0,
        continuation_top_y: float = 54.0,
        repeat_header: bool = False,
        bold_rows: Optional[Sequence[int]] = None,
        cell_align_overrides: Optional[Dict[Tuple[int, int], str]] = None,
    ) -> float:
        """Render a table (optionally spanning pages) and record its exact truth."""
        h_fs = header_fontsize if header_fontsize is not None else fontsize
        lh = line_height if line_height is not None else fontsize * 1.25
        merges_list: List[List[int]] = [list(m) for m in (merges or [])]
        bold_set = set(bold_rows or [])
        overrides = cell_align_overrides or {}

        # Map covered cells and spans
        span_map: Dict[Tuple[int, int], Tuple[int, int]] = {}
        covered: set = set()
        for r0, c0, rs, cs in merges_list:
            span_map[(r0, c0)] = (rs, cs)
            for rr in range(r0, r0 + rs):
                for cc in range(c0, c0 + cs):
                    if (rr, cc) != (r0, c0):
                        covered.add((rr, cc))

        col_x: List[float] = [x]
        for w in col_widths:
            col_x.append(col_x[-1] + w)
        table_w = sum(col_widths)

        # Pre-wrap every cell and compute row heights
        wrapped_grid: List[List[Optional[List[str]]]] = []
        row_heights: List[float] = []
        truth_cells: List[List[Optional[str]]] = []

        for r_idx, row in enumerate(rows):
            is_hdr = r_idx < header_rows
            is_bold = is_hdr or (r_idx in bold_set)
            font = header_font if is_bold else body_font
            fs = h_fs if is_hdr else fontsize
            cur_lh = fs * 1.25 if is_hdr else lh

            wrapped_row: List[Optional[List[str]]] = []
            truth_row: List[Optional[str]] = []
            max_lines = 1

            for c_idx in range(len(col_widths)):
                if (r_idx, c_idx) in covered:
                    wrapped_row.append(None)
                    truth_row.append(None)
                    continue
                raw = row[c_idx]
                txt = "" if raw is None else normalize_spaces(str(raw))
                _, cs = span_map.get((r_idx, c_idx), (1, 1))
                cell_w = sum(col_widths[c_idx : c_idx + cs])
                avail_w = max(10.0, cell_w - 2.0 * h_pad)
                lines = wrap_text(txt, font, fs, avail_w) if txt else [""]
                wrapped_row.append(lines)
                truth_row.append(" ".join(lines) if txt else "")
                if len(lines) > max_lines:
                    max_lines = len(lines)

            wrapped_grid.append(wrapped_row)
            truth_cells.append(truth_row)
            min_h = min_header_h if is_hdr else min_row_h
            needed_h = max_lines * cur_lh + 2.0 * v_pad
            row_heights.append(max(min_h, needed_h))

        def render_single_row(r_idx: int, row_top: float, is_top_of_block: bool) -> float:
            is_hdr = r_idx < header_rows
            is_bold = is_hdr or (r_idx in bold_set)
            font = header_font if is_bold else body_font
            fs = h_fs if is_hdr else fontsize
            cur_lh = fs * 1.25 if is_hdr else lh
            rh = row_heights[r_idx]
            row_bottom = row_top + rh

            if is_hdr and header_fill is not None:
                self.page.draw_rect(
                    pymupdf.Rect(x, row_top, x + table_w, row_bottom),
                    color=None,
                    fill=header_fill,
                    width=0.0,
                )

            # Draw cell borders for grid style
            if style == "grid":
                if is_top_of_block:
                    self.page.draw_line(
                        pymupdf.Point(x, row_top),
                        pymupdf.Point(x + table_w, row_top),
                        color=rule_color,
                        width=row_rule_width,
                    )
                self.page.draw_line(
                    pymupdf.Point(x, row_bottom),
                    pymupdf.Point(x + table_w, row_bottom),
                    color=rule_color,
                    width=header_rule_width if is_hdr else row_rule_width,
                )
                # Left outer border
                self.page.draw_line(
                    pymupdf.Point(col_x[0], row_top),
                    pymupdf.Point(col_x[0], row_bottom),
                    color=rule_color,
                    width=row_rule_width,
                )
                # Internal and right vertical lines (skip interior edges of horizontal merges)
                for c_idx in range(len(col_widths)):
                    if (r_idx, c_idx) in covered:
                        continue
                    _, cs = span_map.get((r_idx, c_idx), (1, 1))
                    right_x = col_x[c_idx + cs]
                    self.page.draw_line(
                        pymupdf.Point(right_x, row_top),
                        pymupdf.Point(right_x, row_bottom),
                        color=rule_color,
                        width=row_rule_width,
                    )
            elif style == "horizontal":
                self.page.draw_line(
                    pymupdf.Point(x, row_bottom),
                    pymupdf.Point(x + table_w, row_bottom),
                    color=rule_color,
                    width=header_rule_width if is_hdr else row_rule_width,
                )

            # Draw cell text
            for c_idx in range(len(col_widths)):
                lines = wrapped_grid[r_idx][c_idx]
                if lines is None or (len(lines) == 1 and lines[0] == ""):
                    continue
                _, cs = span_map.get((r_idx, c_idx), (1, 1))
                cell_x = col_x[c_idx]
                cell_w = sum(col_widths[c_idx : c_idx + cs])
                align = overrides.get((r_idx, c_idx), col_aligns[c_idx])

                n = len(lines)
                block_h = (n - 1) * cur_lh + 0.72 * fs
                first_baseline = row_top + (rh - block_h) / 2.0 + 0.72 * fs

                for i, line in enumerate(lines):
                    by = first_baseline + i * cur_lh
                    if align == "right":
                        self.draw_text(
                            cell_x + h_pad,
                            by,
                            line,
                            font,
                            fs,
                            color=COLOR_BLACK,
                            align="right",
                            col_width=cell_w - 2.0 * h_pad,
                        )
                    elif align == "center":
                        self.draw_text(
                            cell_x + h_pad,
                            by,
                            line,
                            font,
                            fs,
                            color=COLOR_BLACK,
                            align="center",
                            col_width=cell_w - 2.0 * h_pad,
                        )
                    else:
                        self.draw_text(cell_x + h_pad, by, line, font, fs, color=COLOR_BLACK)

            return row_bottom

        cur_y = top_y
        bottom_limit = self.height - bottom_margin

        # Render header rows on initial page
        for h_idx in range(header_rows):
            cur_y = render_single_row(h_idx, cur_y, is_top_of_block=(h_idx == 0))

        # Render body rows with optional page break + repeated header
        for r_idx in range(header_rows, len(rows)):
            if allow_page_break and (cur_y + row_heights[r_idx] > bottom_limit):
                self.new_page()
                cur_y = continuation_top_y
                if repeat_header:
                    for h_idx in range(header_rows):
                        cur_y = render_single_row(h_idx, cur_y, is_top_of_block=(h_idx == 0))
            cur_y = render_single_row(
                r_idx, cur_y, is_top_of_block=(header_rows == 0 and r_idx == 0)
            )

        self.tables.append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": merges_list,
            }
        )

        # Record total row as a table-backed field if specified
        if total_row_index is not None:
            t_row = truth_cells[total_row_index]
            non_empty = [c for c in t_row if c is not None and c != ""]
            if len(non_empty) >= 2:
                self.fields.append(
                    {
                        "key": non_empty[0],
                        "value": non_empty[-1],
                        "kind": "text",
                        "in_table": True,
                    }
                )

        return cur_y

    def save(self, output_dir: str) -> None:
        title = self.headings[0]["text"] if self.headings else self.name
        self.doc.set_metadata(
            {
                "title": title,
                "author": self.author,
                "subject": self.subject,
                "keywords": "",
                "creator": "gen_holdout_h.py",
                "producer": "PyMuPDF",
                "creationDate": FIXED_DATE,
                "modDate": FIXED_DATE,
            }
        )
        pdf_path = os.path.join(output_dir, f"{self.name}.{EXT}")
        self.doc.save(pdf_path, garbage=3, deflate=True, no_new_id=True)
        self.doc.close()

        truth = {
            "document": f"{self.name}.{EXT}",
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
            "fields": self.fields,
        }
        truth_path = os.path.join(output_dir, f"{self.name}.truth.json")
        with open(truth_path, "w", encoding="utf-8") as fh:
            json.dump(truth, fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def build_warehouse_receiving_log(output_dir: str) -> None:
    """1. warehouse_receiving_log.pdf (2 pages): horizontal-rules-only multi-page table."""
    data = {
        "title": "Northgate Logistics - Warehouse Receiving Log",
        "subtitle": "Dock B inbound shipment verification register for October 2026.",
        "headers": ["Receipt", "Supplier", "Item", "Qty received", "Unit cost"],
        "rows": [
            ["RCV-26101", "Brampton Fasteners Co.", "M8 Hex Flange Bolts (Box)", "120", "$18.40"],
            ["RCV-26102", "Crestline Packaging Ltd.", "Corrugated Cartons 18x14", "450", "$2.15"],
            ["RCV-26103", "Redwood Electric Supply", "24V Relay Modules", "65", "$34.00"],
            ["RCV-26104", "Kestrel Hydraulics", "Braided Pressure Hose 6ft", "32", "$47.50"],
            ["RCV-26105", "Alder Steel Works", "Cold-Rolled Angle Bar 10ft", "80", "$29.75"],
            ["RCV-26106", "Monarch Safety Gear", "Cut-Resistant Work Gloves", "240", "$6.80"],
            ["RCV-26107", "Summit Bearings Group", "Sealed Ball Bearings 6204", "180", "$9.25"],
            ["RCV-26108", "Brampton Fasteners Co.", "Stainless Lock Washers", "300", "$11.60"],
            ["RCV-26109", "Clearwater Adhesives", "Industrial Epoxy Cartridges", "96", "$14.90"],
            ["RCV-26110", "Pacific Thermal Corp.", "Silicone Gasket Sheets", "50", "$22.30"],
            ["RCV-26111", "Crestline Packaging Ltd.", "Pallet Stretch Wrap 80ga", "75", "$19.50"],
            ["RCV-26112", "Halcyon Pneumatics", "Quick-Connect Air Couplers", "140", "$8.45"],
            ["RCV-26113", "Redwood Electric Supply", "Shielded Control Cable 50m", "24", "$86.00"],
            ["RCV-26114", "Timberline Woodcraft", "Heat-Treated Euro Pallets", "60", "$24.00"],
            ["RCV-26115", "Kestrel Hydraulics", "Hydraulic Oil ISO 46 (20L)", "18", "$94.20"],
            ["RCV-26116", "Verve Industrial Labels", "Thermal Shipping Roll 4x6", "200", "$12.10"],
            ["RCV-26117", "Alder Steel Works", "Aluminum Mounting Rails", "110", "$16.85"],
            ["RCV-26118", "Monarch Safety Gear", "High-Vis Mesh Vests (L)", "90", "$13.50"],
            ["RCV-26119", "Summit Bearings Group", "Flanged Pillow Block Unit", "40", "$41.75"],
            ["RCV-26120", "Clearwater Adhesives", "Threadlocker Blue 50ml", "85", "$15.40"],
            ["RCV-26121", "Halcyon Pneumatics", "Inline Air Filter Assembly", "28", "$53.60"],
            ["RCV-26122", "Pacific Thermal Corp.", "Ceramic Fiber Tape Roll", "64", "$27.90"],
            ["RCV-26123", "Brampton Fasteners Co.", "Socket Head Cap Screws", "250", "$14.20"],
            ["RCV-26124", "Redwood Electric Supply", "DIN Rail Terminal Blocks", "160", "$4.65"],
            ["RCV-26125", "Verve Industrial Labels", "Barcode Ribbon Wax 110mm", "120", "$7.80"],
            ["RCV-26126", "Crestline Packaging Ltd.", "Kraft Void Fill Paper Roll", "45", "$31.00"],
            ["RCV-26127", "Timberline Woodcraft", "Plywood Crating Panels", "55", "$38.50"],
            ["RCV-26128", "Kestrel Hydraulics", "Stainless Check Valve 1/2in", "36", "$62.40"],
        ],
    }

    margin_x = 54.0
    margin_y = 54.0
    usable_w = LETTER_W - 2.0 * margin_x

    doc = TruthDocument(
        name="warehouse_receiving_log",
        width=LETTER_W,
        height=LETTER_H,
        author="Northgate Logistics Operations",
        subject="Warehouse Receiving Log",
    )

    y = doc.draw_heading(
        x=margin_x,
        top_y=margin_y,
        text=data["title"],
        level=0,
        fontname="hebo",
        fontsize=15.5,
        max_width=usable_w,
        color=COLOR_NAVY,
    )
    y = doc.draw_paragraph(
        x=margin_x,
        top_y=y + 4.0,
        text=data["subtitle"],
        fontname="heit",
        fontsize=9.5,
        max_width=usable_w,
        line_height=13.0,
        color=COLOR_SLATE,
    )

    col_widths = [76.0, 146.0, 158.0, 62.0, 62.0]
    col_aligns = ["left", "left", "left", "right", "right"]
    all_rows = [data["headers"]] + data["rows"]

    doc.draw_table(
        x=margin_x,
        top_y=y + 14.0,
        col_widths=col_widths,
        col_aligns=col_aligns,
        rows=all_rows,
        header_rows=1,
        style="horizontal",
        header_font="hebo",
        body_font="helv",
        fontsize=9.2,
        header_fontsize=9.5,
        min_header_h=26.0,
        min_row_h=30.0,
        h_pad=4.0,
        v_pad=4.0,
        rule_color=COLOR_RULE,
        header_rule_width=1.2,
        row_rule_width=0.55,
        allow_page_break=True,
        bottom_margin=margin_y,
        continuation_top_y=margin_y,
        repeat_header=True,
    )
    doc.save(output_dir)


def build_community_notice(output_dir: str) -> None:
    """2. community_notice.pdf (1 page): full-width title, two columns with vertical rule."""
    data = {
        "title": "Oakridge Business Park - Autumn Utility Maintenance Notice",
        "subtitle": "Issued by Oakridge Property Management for all commercial tenants and building coordinators.",
        "left_sections": [
            {
                "heading": "Scheduled Water Main Inspection",
                "paragraphs": [
                    (
                        "Municipal engineers and campus facilities crews will perform a planned "
                        "isolation valve test across Buildings A through D on Saturday, November 7, "
                        "between 6:00 AM and 1:30 PM. Domestic water supply to restrooms, kitchenettes, "
                        "and cooling makeup lines will be paused during this window."
                    ),
                    (
                        "Fire suppression risers will remain pressurized on an independent bypass "
                        "circuit throughout the maintenance period. Once service resumes, brief air "
                        "entrapment or mild discoloration may appear in cold taps for up to fifteen "
                        "minutes; running faucets gently will clear the lines."
                    ),
                ],
            },
            {
                "heading": "Parking Deck Access Changes",
                "paragraphs": [
                    (
                        "Service trucks and mobile pressure rigs will stage along the lower east "
                        "ramp starting Friday evening at 8:00 PM. The east entry gate will close "
                        "to passenger vehicles until Saturday afternoon at 3:00 PM, and directional "
                        "barricades will guide drivers toward the north boulevard entrance."
                    ),
                    (
                        "Reserved spaces on Deck Levels 2 and 3 remain fully available for weekend "
                        "staff and authorized contractors. Loading dock deliveries scheduled for "
                        "Saturday morning should be rescheduled to Monday or rerouted through the "
                        "west service apron after notifying campus security."
                    ),
                ],
            },
            {
                "heading": "HVAC and Chilled Water Loop",
                "paragraphs": [
                    (
                        "Base building air handlers will operate in ventilation-only mode while "
                        "condenser makeup water is offline. Interior suite temperatures may drift "
                        "by two to three degrees depending on equipment load, so server closets "
                        "with supplemental units should be checked prior to Friday close."
                    ),
                ],
            },
        ],
        "right_sections": [
            {
                "heading": "Tenant Preparation Steps",
                "intro": (
                    "Suite coordinators should complete the following precautions before departing "
                    "on Friday afternoon to prevent minor fixture leaks when pressure returns:"
                ),
                "bullets": [
                    "Shut off inline supply valves on breakroom coffee brewers, ice makers, and under-sink filters.",
                    "Confirm that all laboratory or studio utility faucets are fully closed and free of loose hoses.",
                    "Store drinking water in advance for any staff working Saturday morning shifts on site.",
                    "Notify weekend cleaning vendors and IT contractors about the temporary east ramp closure.",
                    "Post the building notice near suite exits so late-shift personnel know restoration timing.",
                ],
            },
            {
                "heading": "On-Site Support and Restoration",
                "paragraphs": [
                    (
                        "A dedicated engineering crew will remain stationed in the Building B "
                        "mechanical lobby throughout the outage to monitor gauge pressure and "
                        "verify each riser zone as valves reopen. Automated status bulletins will "
                        "be emailed to registered tenant contacts at 9:30 AM and 12:30 PM."
                    ),
                    (
                        "If any suite experiences persistent low flow, weeping fittings, or "
                        "unusual pipe noise after 2:00 PM on Saturday, contact the Oakridge "
                        "Facilities Dispatch Desk immediately through the tenant portal or by "
                        "calling the twenty-four-hour maintenance line listed on lobby placards."
                    ),
                ],
            },
        ],
    }

    margin_x = 54.0
    margin_y = 54.0
    usable_w = A4_W - 2.0 * margin_x
    gutter = 28.0
    col_w = (usable_w - gutter) / 2.0
    left_x = margin_x
    right_x = margin_x + col_w + gutter
    mid_x = margin_x + col_w + gutter / 2.0

    doc = TruthDocument(
        name="community_notice",
        width=A4_W,
        height=A4_H,
        author="Oakridge Property Management",
        subject="Autumn Utility Maintenance Notice",
    )

    y = doc.draw_heading(
        x=margin_x,
        top_y=margin_y,
        text=data["title"],
        level=0,
        fontname="tibo",
        fontsize=16.0,
        max_width=usable_w,
        color=COLOR_FOREST,
    )
    y = doc.draw_paragraph(
        x=margin_x,
        top_y=y + 4.0,
        text=data["subtitle"],
        fontname="tiro",
        fontsize=9.5,
        max_width=usable_w,
        line_height=13.0,
        color=COLOR_SLATE,
    )

    sep_y = y + 8.0
    doc.page.draw_line(
        pymupdf.Point(margin_x, sep_y),
        pymupdf.Point(A4_W - margin_x, sep_y),
        color=COLOR_FOREST,
        width=1.0,
    )

    col_top_y = sep_y + 16.0
    short_rule_w = 68.0

    # Left column
    ly = col_top_y
    for idx, sec in enumerate(data["left_sections"]):
        if idx > 0:
            ly += 14.0
        ly = doc.draw_heading(
            x=left_x,
            top_y=ly,
            text=sec["heading"],
            level=1,
            fontname="tibo",
            fontsize=11.5,
            max_width=col_w,
            color=COLOR_FOREST,
            underline_width=short_rule_w,
            underline_color=COLOR_FOREST,
        )
        ly += 8.0
        for p_idx, para in enumerate(sec["paragraphs"]):
            if p_idx > 0:
                ly += 7.0
            ly = doc.draw_paragraph(
                x=left_x,
                top_y=ly,
                text=para,
                fontname="tiro",
                fontsize=9.6,
                max_width=col_w,
                line_height=13.5,
                color=COLOR_CHARCOAL,
            )

    # Right column
    ry = col_top_y
    for idx, sec in enumerate(data["right_sections"]):
        if idx > 0:
            ry += 14.0
        ry = doc.draw_heading(
            x=right_x,
            top_y=ry,
            text=sec["heading"],
            level=1,
            fontname="tibo",
            fontsize=11.5,
            max_width=col_w,
            color=COLOR_FOREST,
            underline_width=short_rule_w,
            underline_color=COLOR_FOREST,
        )
        ry += 8.0
        if "intro" in sec:
            ry = doc.draw_paragraph(
                x=right_x,
                top_y=ry,
                text=sec["intro"],
                fontname="tiro",
                fontsize=9.6,
                max_width=col_w,
                line_height=13.5,
                color=COLOR_CHARCOAL,
            )
            ry += 7.0
        if "bullets" in sec:
            for item in sec["bullets"]:
                ry = doc.draw_list_item(
                    x=right_x + 2.0,
                    top_y=ry,
                    text=item,
                    label=None,
                    fontname="tiro",
                    fontsize=9.5,
                    max_width=col_w - 2.0,
                    line_height=13.2,
                    indent=12.0,
                    color=COLOR_CHARCOAL,
                )
                ry += 5.0
        for p_idx, para in enumerate(sec.get("paragraphs", [])):
            if p_idx > 0:
                ry += 7.0
            ry = doc.draw_paragraph(
                x=right_x,
                top_y=ry,
                text=para,
                fontname="tiro",
                fontsize=9.6,
                max_width=col_w,
                line_height=13.5,
                color=COLOR_CHARCOAL,
            )

    # Thin vertical rule spanning from the top of the column text to its bottom
    col_bottom_y = max(ly, ry)
    doc.page.draw_line(
        pymupdf.Point(mid_x, col_top_y),
        pymupdf.Point(mid_x, col_bottom_y),
        color=COLOR_RULE,
        width=0.6,
    )

    doc.save(output_dir)


def build_quarterly_headcount(output_dir: str) -> None:
    """3. quarterly_headcount.pdf (1 page): ruleless table + small captioned grid table."""
    dept_records = [
        ("Platform Engineering", "Seattle", 9, 84),
        ("Data Infrastructure", "Seattle", 5, 42),
        ("Product Design", "Seattle", 3, 28),
        ("Cloud Security", "Seattle", 4, 31),
        ("Enterprise Sales", "Chicago", 7, 56),
        ("Customer Onboarding", "Chicago", 4, 38),
        ("Revenue Operations", "Chicago", 2, 19),
        ("Regional Support", "Chicago", 6, 47),
        ("Financial Planning", "Boston", 2, 24),
        ("Legal and Compliance", "Boston", 1, 16),
        ("People Operations", "Boston", 3, 22),
        ("Research Analytics", "Boston", 5, 35),
    ]

    # Aggregate Table 2 directly from Table 1 so all numbers add up exactly
    hub_order = ["Seattle", "Chicago", "Boston"]
    hub_totals: List[List[str]] = []
    for hub in hub_order:
        open_sum = sum(r[2] for r in dept_records if r[1] == hub)
        staff_sum = sum(r[3] for r in dept_records if r[1] == hub)
        hub_totals.append([hub, str(open_sum), str(staff_sum)])

    data = {
        "title": "Meridian Systems - Q3 2026 Quarterly Headcount Report",
        "intro": (
            "Active full-time employee counts and approved open requisitions across operating "
            "departments as of September 30, 2026."
        ),
        "table1_headers": ["Department", "Location", "Open roles", "Total staff"],
        "table1_rows": [[d, loc, str(o), str(s)] for d, loc, o, s in dept_records],
        "section2_heading": "Regional Distribution",
        "section2_text": (
            "Hiring demand remains concentrated in engineering and regional support hubs. "
            "Aggregated office figures below reconcile directly with the departmental roster above."
        ),
        "table2_caption": "Table 2: Consolidated open roles and total staff by primary office hub.",
        "table2_headers": ["Location", "Open roles", "Total staff"],
        "table2_rows": hub_totals,
    }

    margin_x = 56.0
    margin_y = 54.0
    usable_w = LETTER_W - 2.0 * margin_x

    doc = TruthDocument(
        name="quarterly_headcount",
        width=LETTER_W,
        height=LETTER_H,
        author="Meridian Systems People Analytics",
        subject="Q3 2026 Quarterly Headcount Report",
    )

    y = doc.draw_heading(
        x=margin_x,
        top_y=margin_y,
        text=data["title"],
        level=0,
        fontname="hebo",
        fontsize=15.5,
        max_width=usable_w,
        color=COLOR_CHARCOAL,
    )
    y = doc.draw_paragraph(
        x=margin_x,
        top_y=y + 6.0,
        text=data["intro"],
        fontname="helv",
        fontsize=9.5,
        max_width=usable_w,
        line_height=13.5,
        color=COLOR_SLATE,
    )

    # Table 1: completely ruleless; two-word headers ("Open roles", "Total staff") wider than numbers
    y = doc.draw_table(
        x=margin_x,
        top_y=y + 18.0,
        col_widths=[180.0, 110.0, 105.0, 105.0],
        col_aligns=["left", "left", "right", "right"],
        rows=[data["table1_headers"]] + data["table1_rows"],
        header_rows=1,
        caption=None,
        style="none",
        header_font="hebo",
        body_font="helv",
        fontsize=9.5,
        header_fontsize=10.0,
        min_header_h=24.0,
        min_row_h=20.0,
        h_pad=4.0,
        v_pad=3.0,
    )

    y = doc.draw_heading(
        x=margin_x,
        top_y=y + 24.0,
        text=data["section2_heading"],
        level=1,
        fontname="hebo",
        fontsize=11.5,
        max_width=usable_w,
        color=COLOR_CHARCOAL,
    )
    y = doc.draw_paragraph(
        x=margin_x,
        top_y=y + 5.0,
        text=data["section2_text"],
        fontname="helv",
        fontsize=9.5,
        max_width=usable_w,
        line_height=13.5,
        color=COLOR_CHARCOAL,
    )

    # Caption directly above Table 2
    caption_y = doc.draw_paragraph(
        x=margin_x,
        top_y=y + 14.0,
        text=data["table2_caption"],
        fontname="heit",
        fontsize=9.5,
        max_width=usable_w,
        line_height=13.0,
        color=COLOR_SLATE,
    )

    # Table 2: small 3-column, 4-row grid table (1 header + 3 hub rows)
    doc.draw_table(
        x=margin_x,
        top_y=caption_y + 6.0,
        col_widths=[190.0, 115.0, 115.0],
        col_aligns=["left", "right", "right"],
        rows=[data["table2_headers"]] + data["table2_rows"],
        header_rows=1,
        caption=data["table2_caption"],
        style="grid",
        header_font="hebo",
        body_font="helv",
        fontsize=9.5,
        header_fontsize=9.5,
        min_header_h=24.0,
        min_row_h=22.0,
        h_pad=6.0,
        v_pad=4.0,
        header_fill=COLOR_HEADER_FILL,
        rule_color=COLOR_GRID,
        header_rule_width=1.0,
        row_rule_width=0.6,
    )

    doc.save(output_dir)


def build_grant_application_form(output_dir: str) -> None:
    """4. grant_application_form.pdf (1 page): 2-col KV fields, 3-col checkboxes, budget table, blanks."""
    budget_items = [
        ("Equipment", "Microcontroller starter kits", 30, 5400),
        ("Equipment", "Benchtop soldering stations", 10, 3200),
        ("Instruction", "Lead workshop instructor stipend", 1, 8500),
        ("Supplies", "Sensors, wiring, and consumables", 1, 4100),
        ("Facilities", "Community lab rental and utilities", 6, 3300),
    ]
    total_requested = sum(item[3] for item in budget_items)
    total_str = f"${total_requested:,}"

    data = {
        "title": "Alderbrook Civic Foundation - Community Grant Application",
        "subtitle": "Submit completed applications to the Civic Grants Review Committee prior to the cycle deadline.",
        "sec1_heading": "Applicant and Project Information",
        "kv_rows": [
            (("Organization:", "Harborview Youth Robotics"), ("Tax ID:", "84-3920147")),
            (("Project Title:", "After-School STEM Workshop"), ("Grant Cycle:", "Fall 2026")),
            (("Applicant Name:", "Claire Donovan"), ("Role:", "Program Director")),
            (("Email:", "cdonovan@harborviewstem.org"), ("Phone:", "(503) 555-0148")),
            (("City:", "Portland, OR"), ("Start Date:", "2026-11-01")),
            (("Requested Grant:", total_str), ("Matching Funds:", "$6,000")),
        ],
        "sec2_heading": "Program Focus Areas",
        "checkbox_rows": [
            [("Youth Education", True), ("Public Health", False), ("Housing Support", False)],
            [("Workforce Training", True), ("Arts and Culture", False), ("Senior Services", False)],
            [("Clean Energy", False), ("Digital Literacy", True), ("Food Security", False)],
        ],
        "sec3_heading": "Proposed Project Budget",
        "table_headers": ["Category", "Item Description", "Qty", "Amount"],
        "table_rows": [[cat, desc, str(qty), f"${amt:,}"] for cat, desc, qty, amt in budget_items],
        "total_label": "Total:",
        "total_value": total_str,
        "sec4_heading": "Applicant Certification",
        "cert_text": (
            "I certify that the statements and budget figures provided in this grant application "
            "are accurate, complete, and authorized by the applicant organization."
        ),
        "signature_label": "Applicant Signature:",
        "date_label": "Date:",
    }

    margin_x = 54.0
    margin_y = 52.0
    usable_w = LETTER_W - 2.0 * margin_x

    doc = TruthDocument(
        name="grant_application_form",
        width=LETTER_W,
        height=LETTER_H,
        author="Alderbrook Civic Foundation",
        subject="Community Grant Application",
    )

    y = doc.draw_heading(
        x=margin_x,
        top_y=margin_y,
        text=data["title"],
        level=0,
        fontname="hebo",
        fontsize=15.0,
        max_width=usable_w,
        color=COLOR_NAVY,
    )
    y = doc.draw_paragraph(
        x=margin_x,
        top_y=y + 3.0,
        text=data["subtitle"],
        fontname="heit",
        fontsize=9.0,
        max_width=usable_w,
        line_height=12.5,
        color=COLOR_SLATE,
    )

    # Section 1: 2-column form fields (6 rows, 12 fields)
    y = doc.draw_heading(
        x=margin_x,
        top_y=y + 12.0,
        text=data["sec1_heading"],
        level=1,
        fontname="hebo",
        fontsize=10.5,
        max_width=usable_w,
        color=COLOR_NAVY,
        bg_fill=COLOR_LIGHT_FILL,
    )

    col_left_x = margin_x + 4.0
    col_right_x = margin_x + 264.0
    cur_base = y + 18.0
    for (lk, lv), (rk, rv) in data["kv_rows"]:
        doc.draw_kv_field(col_left_x, cur_base, lk, lv, "hebo", "helv", 9.5)
        doc.draw_kv_field(col_right_x, cur_base, rk, rv, "hebo", "helv", 9.5)
        cur_base += 20.5

    # Section 2: 3-column checkboxes (9 options, 3 checked)
    y = doc.draw_heading(
        x=margin_x,
        top_y=cur_base + 4.0,
        text=data["sec2_heading"],
        level=1,
        fontname="hebo",
        fontsize=10.5,
        max_width=usable_w,
        color=COLOR_NAVY,
        bg_fill=COLOR_LIGHT_FILL,
    )

    cb_xs = [margin_x + 4.0, margin_x + 174.0, margin_x + 344.0]
    cur_base = y + 19.0
    for row in data["checkbox_rows"]:
        for c_idx, (label, is_checked) in enumerate(row):
            doc.draw_checkbox(
                x=cb_xs[c_idx],
                baseline_y=cur_base,
                label=label,
                checked=is_checked,
                fontname="helv",
                fontsize=9.5,
                box_size=9.0,
                in_table=False,
            )
        cur_base += 21.0

    # Section 3: Budget table with grid lines, headers, 5 rows, and merged total row
    y = doc.draw_heading(
        x=margin_x,
        top_y=cur_base + 5.0,
        text=data["sec3_heading"],
        level=1,
        fontname="hebo",
        fontsize=10.5,
        max_width=usable_w,
        color=COLOR_NAVY,
        bg_fill=COLOR_LIGHT_FILL,
    )

    total_row = [data["total_label"], None, None, data["total_value"]]
    all_rows = [data["table_headers"]] + data["table_rows"] + [total_row]
    total_idx = len(all_rows) - 1

    y = doc.draw_table(
        x=margin_x,
        top_y=y + 10.0,
        col_widths=[106.0, 260.0, 48.0, 90.0],
        col_aligns=["left", "left", "right", "right"],
        rows=all_rows,
        header_rows=1,
        merges=[[total_idx, 0, 1, 3]],
        caption=None,
        style="grid",
        header_font="hebo",
        body_font="helv",
        fontsize=9.3,
        header_fontsize=9.5,
        min_header_h=23.0,
        min_row_h=21.5,
        h_pad=6.0,
        v_pad=4.0,
        header_fill=COLOR_HEADER_FILL,
        total_row_index=total_idx,
        rule_color=COLOR_GRID,
        header_rule_width=1.0,
        row_rule_width=0.6,
        bold_rows=[total_idx],
        cell_align_overrides={(total_idx, 0): "right"},
    )

    # Section 4: Certification + Signature and Date blanks
    y = doc.draw_heading(
        x=margin_x,
        top_y=y + 18.0,
        text=data["sec4_heading"],
        level=1,
        fontname="hebo",
        fontsize=10.5,
        max_width=usable_w,
        color=COLOR_NAVY,
        bg_fill=COLOR_LIGHT_FILL,
    )
    y = doc.draw_paragraph(
        x=margin_x + 4.0,
        top_y=y + 10.0,
        text=data["cert_text"],
        fontname="helv",
        fontsize=9.3,
        max_width=usable_w - 8.0,
        line_height=13.5,
        color=COLOR_CHARCOAL,
    )

    sig_base = y + 34.0
    doc.draw_blank_field(
        x=margin_x + 4.0,
        baseline_y=sig_base,
        key=data["signature_label"],
        key_font="hebo",
        fontsize=9.5,
        line_length=205.0,
    )
    doc.draw_blank_field(
        x=margin_x + 338.0,
        baseline_y=sig_base,
        key=data["date_label"],
        key_font="hebo",
        fontsize=9.5,
        line_length=132.0,
    )

    doc.save(output_dir)


def build_site_access_policy(output_dir: str) -> None:
    """5. site_access_policy.pdf (2 pages): 2-col numbered list, numbered headings, horiz table, Note."""
    data = {
        "title": "Vanguard BioLabs - Facility Site Access and Security Policy",
        "rules": [
            "Every employee and resident contractor must display a photo access badge above the waist at all times inside secure corridors.",
            "Tailgating through card-controlled doors is strictly prohibited, even when accompanying known colleagues from the same department.",
            "External visitors must present government identification at the main lobby desk and remain under continuous staff escort.",
            "Lost, damaged, or unreadable access badges must be reported to site security within two hours so credentials can be disabled.",
            "Personal laptops, removable USB media, and recording cameras may not enter cleanroom or analytical laboratory zones without clearance.",
            "Loading dock personnel must log vehicle license plates and seal numbers before opening any interior receiving bay doors.",
            "After-hours entry between 9:00 PM and 6:00 AM requires advance supervisor approval recorded in the facility access ledger.",
            "Shared master keys and temporary contractor passes must be signed back into the security cabinet before leaving the campus.",
        ],
        "page1_sections": [
            (
                "1. Badge Issuance and Activation",
                (
                    "New staff receive proximity credentials only after completing facility safety "
                    "orientation and submitting manager sign-off to the Security Operations Desk. "
                    "Default badge profiles grant entry strictly to the employee's assigned building "
                    "wing and common administrative areas during regular business hours."
                ),
            ),
            (
                "2. Visitor Escort and Sign-In Controls",
                (
                    "All non-badged guests, auditors, and equipment service technicians must register "
                    "at the primary reception console upon arrival. Host employees are responsible for "
                    "meeting guests in the lobby, remaining within visual contact throughout the visit, "
                    "and collecting temporary adhesive passes upon departure."
                ),
            ),
            (
                "3. After-Hours and Restricted Lab Entry",
                (
                    "Entry to biological containment rooms, solvent storage suites, and telecom closets "
                    "outside standard operating hours requires secondary PIN authentication in addition "
                    "to badge verification. Facilities security reviews every after-hours unlock event "
                    "during the next morning shift briefing."
                ),
            ),
        ],
        "page2_sections": [
            (
                "4. Credential Revocation and Audit Logging",
                (
                    "Human Resources transmits separation notices and role transfer updates directly "
                    "to the physical security system so obsolete permissions terminate immediately. "
                    "Door controller transaction logs are retained in immutable archive storage for "
                    "thirty-six months to support regulatory inspections and client compliance audits."
                ),
            ),
            (
                "5. Security Zone Clearance Schedule",
                (
                    "Campus interiors are segmented into distinct access tiers aligned with biosafety "
                    "containment, data sensitivity, and operational risk. Access windows and escort "
                    "obligations enforced by the door management system are summarized below."
                ),
            ),
        ],
        "table_headers": ["Security Zone", "Clearance Tier", "Escort Required", "Access Window"],
        "table_rows": [
            ["Main Reception Lobby", "Tier 0 - Public", "No", "Mon-Fri 07:00-19:00"],
            ["Administrative Offices", "Tier 1 - Staff", "Visitors only", "Mon-Fri 06:30-21:00"],
            ["Shipping and Receiving Bay", "Tier 2 - Logistics", "Drivers only", "Mon-Sat 06:00-18:00"],
            ["Dry Assembly Wing", "Tier 2 - Operations", "Visitors only", "Daily 06:00-22:00"],
            ["Cleanroom Corridor A", "Tier 3 - Controlled", "All non-certified", "Authorized shift"],
            ["Analytical Testing Lab", "Tier 3 - Controlled", "All non-certified", "Authorized shift"],
            ["Cold Storage Vault", "Tier 4 - Restricted", "Dual custody", "Approved ticket only"],
            ["Server and Telecom Room", "Tier 4 - Restricted", "IT Lead required", "Approved ticket only"],
        ],
        "note_prefix": "Note:",
        "note_body": (
            "Temporary access exceptions for emergency equipment repair require written approval "
            "from both the Site Security Director and the Facility Operations Manager prior to "
            "badge activation. All exception logs are audited quarterly."
        ),
    }

    margin_x = 54.0
    margin_y = 54.0
    usable_w = A4_W - 2.0 * margin_x
    gutter = 26.0
    col_w = (usable_w - gutter) / 2.0
    left_x = margin_x
    right_x = margin_x + col_w + gutter

    doc = TruthDocument(
        name="site_access_policy",
        width=A4_W,
        height=A4_H,
        author="Vanguard BioLabs Corporate Security",
        subject="Facility Site Access and Security Policy",
    )

    # Full-width title
    y = doc.draw_heading(
        x=margin_x,
        top_y=margin_y,
        text=data["title"],
        level=0,
        fontname="hebo",
        fontsize=15.5,
        max_width=usable_w,
        color=COLOR_NAVY,
    )
    rule_y = y + 6.0
    doc.page.draw_line(
        pymupdf.Point(margin_x, rule_y),
        pymupdf.Point(A4_W - margin_x, rule_y),
        color=COLOR_NAVY,
        width=1.2,
    )

    # Two-column numbered list (items 1-4 left, 5-8 right)
    list_top_y = rule_y + 14.0
    ly = list_top_y
    for idx in range(4):
        ly = doc.draw_list_item(
            x=left_x,
            top_y=ly,
            text=data["rules"][idx],
            label=f"{idx + 1}.",
            fontname="tiro",
            fontsize=9.4,
            max_width=col_w,
            line_height=13.0,
            indent=16.0,
            label_font="tibo",
            color=COLOR_CHARCOAL,
        )
        ly += 8.0

    ry = list_top_y
    for idx in range(4, 8):
        ry = doc.draw_list_item(
            x=right_x,
            top_y=ry,
            text=data["rules"][idx],
            label=f"{idx + 1}.",
            fontname="tiro",
            fontsize=9.4,
            max_width=col_w,
            line_height=13.0,
            indent=16.0,
            label_font="tibo",
            color=COLOR_CHARCOAL,
        )
        ry += 8.0

    y = max(ly, ry) + 6.0
    doc.page.draw_line(
        pymupdf.Point(margin_x, y),
        pymupdf.Point(A4_W - margin_x, y),
        color=COLOR_RULE,
        width=0.6,
    )
    y += 16.0

    # Page 1 numbered section headings (bold, larger than body text) + paragraphs
    for heading, para in data["page1_sections"]:
        y = doc.draw_heading(
            x=margin_x,
            top_y=y,
            text=heading,
            level=1,
            fontname="hebo",
            fontsize=12.0,
            max_width=usable_w,
            color=COLOR_NAVY,
        )
        y = doc.draw_paragraph(
            x=margin_x,
            top_y=y + 5.0,
            text=para,
            fontname="tiro",
            fontsize=10.0,
            max_width=usable_w,
            line_height=14.2,
            color=COLOR_CHARCOAL,
        )
        y += 16.0

    # Page 2
    doc.new_page()
    y = margin_y
    for heading, para in data["page2_sections"]:
        y = doc.draw_heading(
            x=margin_x,
            top_y=y,
            text=heading,
            level=1,
            fontname="hebo",
            fontsize=12.0,
            max_width=usable_w,
            color=COLOR_NAVY,
        )
        y = doc.draw_paragraph(
            x=margin_x,
            top_y=y + 5.0,
            text=para,
            fontname="tiro",
            fontsize=10.0,
            max_width=usable_w,
            line_height=14.2,
            color=COLOR_CHARCOAL,
        )
        y += 16.0

    # Horizontal-rules-only table (4 columns, 8 data rows)
    y = doc.draw_table(
        x=margin_x,
        top_y=y,
        col_widths=[152.0, 108.0, 98.0, usable_w - 358.0],
        col_aligns=["left", "left", "left", "left"],
        rows=[data["table_headers"]] + data["table_rows"],
        header_rows=1,
        caption=None,
        style="horizontal",
        header_font="hebo",
        body_font="tiro",
        fontsize=9.5,
        header_fontsize=9.5,
        min_header_h=25.0,
        min_row_h=24.0,
        h_pad=5.0,
        v_pad=4.0,
        rule_color=COLOR_RULE,
        header_rule_width=1.2,
        row_rule_width=0.55,
    )

    # "Note:" paragraph (not a form field)
    note_fs = 9.8
    note_lh = 14.0
    first_body, rest_lines = wrap_text_prefixed(
        prefix=data["note_prefix"],
        prefix_font="tibo",
        body=data["note_body"],
        body_font="tiro",
        fontsize=note_fs,
        max_width=usable_w,
    )
    note_base = y + 26.0
    doc.draw_text(margin_x, note_base, data["note_prefix"], "tibo", note_fs, color=COLOR_NAVY)
    prefix_w = measure_text(data["note_prefix"] + " ", "tibo", note_fs)
    doc.draw_text(
        margin_x + prefix_w,
        note_base,
        first_body,
        "tiro",
        note_fs,
        color=COLOR_CHARCOAL,
    )
    cur_base = note_base + note_lh
    for line in rest_lines:
        doc.draw_text(margin_x, cur_base, line, "tiro", note_fs, color=COLOR_CHARCOAL)
        cur_base += note_lh

    doc.save(output_dir)


def main(argv: Sequence[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_holdout_h.py OUTPUT_DIR\n")
        return 2
    output_dir = argv[1]
    os.makedirs(output_dir, exist_ok=True)

    build_warehouse_receiving_log(output_dir)
    build_community_notice(output_dir)
    build_quarterly_headcount(output_dir)
    build_grant_application_form(output_dir)
    build_site_access_policy(output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
