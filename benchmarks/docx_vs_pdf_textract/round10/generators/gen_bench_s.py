#!/usr/bin/env python3
"""Generate realistic benchmark PDFs and matching ground-truth JSON files using PyMuPDF."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import sys
from typing import Any

import pymupdf

LETTER = (612.0, 792.0)
LETTER_LANDSCAPE = (792.0, 612.0)
A4 = (595.0, 842.0)

MARGIN = 54.0
FIXED_PDF_DATE = "D:20250215120000Z"

COLOR_BLACK = (0.08, 0.08, 0.08)
COLOR_MUTED = (0.35, 0.35, 0.35)
COLOR_NAVY = (0.14, 0.24, 0.38)
COLOR_GRID = (0.45, 0.45, 0.45)
COLOR_RULE_LIGHT = (0.76, 0.76, 0.76)
COLOR_HEADER_FILL = (0.87, 0.90, 0.95)
COLOR_ROW_HEADER_FILL = (0.95, 0.96, 0.98)
COLOR_TOTAL_FILL = (0.92, 0.94, 0.97)
COLOR_ZEBRA_FILL = (0.94, 0.96, 0.98)


@dataclass
class TruthCollector:
    document: str
    headings: list[dict[str, Any]] = field(default_factory=list)
    list_items: list[dict[str, Any]] = field(default_factory=list)
    tables: list[dict[str, Any]] = field(default_factory=list)
    checkboxes: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "document": self.document,
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
        }


@dataclass
class CellSpec:
    text: str = ""
    checkbox: bool | None = None
    checkbox_kind: str = "drawn"
    align: str = "left"
    fontname: str | None = None
    fontsize: float | None = None
    fill: tuple[float, float, float] | None = None


@dataclass
class TableSpec:
    rows: list[list[CellSpec]]
    col_widths: list[float]
    header_rows: int = 1
    caption: str | None = None
    merges: list[list[int]] = field(default_factory=list)
    style: str = "full_grid"  # "full_grid" | "horizontal_only" | "zebra_no_lines"
    body_font: str = "helv"
    header_font: str = "hebo"
    fontsize: float = 9.5
    header_fontsize: float = 9.5
    line_height: float = 12.5
    pad_x: float = 6.0
    pad_y: float = 5.0
    min_row_height: float = 22.0
    min_header_height: float = 22.0
    header_fill: tuple[float, float, float] | None = COLOR_HEADER_FILL
    zebra_fill: tuple[float, float, float] | None = COLOR_ZEBRA_FILL
    bold_rows: set[int] = field(default_factory=set)
    row_fills: dict[int, tuple[float, float, float]] = field(default_factory=dict)


def wrap_text(text: str, fontname: str, fontsize: float, max_width: float) -> list[str]:
    """Word-wrap text using PyMuPDF font width metrics."""
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if pymupdf.get_text_length(candidate, fontname=fontname, fontsize=fontsize) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def insert_aligned_text(
    page: pymupdf.Page,
    text: str,
    x0: float,
    x1: float,
    baseline: float,
    fontname: str,
    fontsize: float,
    color: tuple[float, float, float] = COLOR_BLACK,
    align: str = "left",
    pad_x: float = 0.0,
) -> None:
    """Place a single line of text aligned within [x0 + pad_x, x1 - pad_x]."""
    if not text:
        return
    width = pymupdf.get_text_length(text, fontname=fontname, fontsize=fontsize)
    inner_left = x0 + pad_x
    inner_right = x1 - pad_x
    if align == "right":
        x = max(inner_left, inner_right - width)
    elif align == "center":
        x = inner_left + max(0.0, (inner_right - inner_left - width) / 2.0)
    else:
        x = inner_left
    page.insert_text(
        pymupdf.Point(x, baseline),
        text,
        fontname=fontname,
        fontsize=fontsize,
        color=color,
    )


def draw_checkbox(
    page: pymupdf.Page,
    x: float,
    y: float,
    size: float,
    checked: bool,
    in_table: bool,
    truth: TruthCollector,
    kind: str = "drawn",
    field_name: str | None = None,
) -> None:
    """Draw a vector or AcroForm checkbox and record it in ground truth."""
    rect = pymupdf.Rect(x, y, x + size, y + size)
    if kind == "widget":
        widget = pymupdf.Widget()
        widget.rect = rect
        widget.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
        widget.field_name = field_name or f"checkbox_{len(truth.checkboxes) + 1}"
        widget.field_value = bool(checked)
        widget.border_color = COLOR_BLACK
        widget.border_width = 0.9
        page.add_widget(widget)
    else:
        page.draw_rect(rect, color=COLOR_BLACK, fill=None, width=0.9)
        if checked:
            inset = 2.0
            page.draw_line(
                pymupdf.Point(x + inset, y + inset),
                pymupdf.Point(x + size - inset, y + size - inset),
                color=COLOR_BLACK,
                width=1.1,
            )
            page.draw_line(
                pymupdf.Point(x + size - inset, y + inset),
                pymupdf.Point(x + inset, y + size - inset),
                color=COLOR_BLACK,
                width=1.1,
            )
    truth.checkboxes.append(
        {
            "checked": bool(checked),
            "in_table": bool(in_table),
            "kind": kind,
        }
    )


def draw_heading(
    page: pymupdf.Page,
    text: str,
    level: int,
    x: float,
    y_top: float,
    max_width: float,
    fontname: str,
    fontsize: float,
    truth: TruthCollector,
    color: tuple[float, float, float] = COLOR_BLACK,
    line_height: float | None = None,
) -> float:
    """Draw a heading (wrapping if needed), record it in truth, and return bottom y."""
    lh = line_height if line_height is not None else fontsize * 1.28
    lines = wrap_text(text, fontname, fontsize, max_width)
    baseline = y_top + fontsize * 0.82
    for line in lines:
        page.insert_text(
            pymupdf.Point(x, baseline),
            line,
            fontname=fontname,
            fontsize=fontsize,
            color=color,
        )
        baseline += lh
    truth.headings.append({"text": " ".join(lines), "level": level})
    return y_top + len(lines) * lh


def draw_paragraph(
    page: pymupdf.Page,
    text: str,
    x: float,
    y_top: float,
    max_width: float,
    fontname: str,
    fontsize: float,
    line_height: float,
    color: tuple[float, float, float] = COLOR_BLACK,
) -> tuple[float, list[str]]:
    """Wrap and draw a paragraph, returning (bottom_y, wrapped_lines)."""
    lines = wrap_text(text, fontname, fontsize, max_width)
    baseline = y_top + fontsize * 0.82
    for line in lines:
        page.insert_text(
            pymupdf.Point(x, baseline),
            line,
            fontname=fontname,
            fontsize=fontsize,
            color=color,
        )
        baseline += line_height
    return y_top + len(lines) * line_height, lines


def draw_list_items(
    page: pymupdf.Page,
    items: list[tuple[str | None, str]],
    label_x: float,
    text_x: float,
    right_x: float,
    y_top: float,
    fontname: str,
    fontsize: float,
    line_height: float,
    item_gap: float,
    truth: TruthCollector,
    color: tuple[float, float, float] = COLOR_BLACK,
) -> float:
    """Draw bulleted or numbered list items with hanging indents and record them in truth."""
    y = y_top
    text_width = right_x - text_x
    for label, text in items:
        lines = wrap_text(text, fontname, fontsize, text_width)
        baseline = y + fontsize * 0.82
        if label is None:
            page.insert_text(
                pymupdf.Point(label_x, baseline),
                "\u2022",
                fontname="helv",
                fontsize=fontsize,
                color=color,
            )
        else:
            page.insert_text(
                pymupdf.Point(label_x, baseline),
                label,
                fontname=fontname,
                fontsize=fontsize,
                color=color,
            )
        for line in lines:
            page.insert_text(
                pymupdf.Point(text_x, baseline),
                line,
                fontname=fontname,
                fontsize=fontsize,
                color=color,
            )
            baseline += line_height
        truth.list_items.append({"text": " ".join(lines), "label": label})
        y += len(lines) * line_height + item_gap
    return y


def draw_table(
    doc: pymupdf.Document,
    page: pymupdf.Page,
    spec: TableSpec,
    x_start: float,
    y_start: float,
    page_size: tuple[float, float],
    max_y: float,
    truth: TruthCollector,
    caption_font: str = "heit",
    caption_fontsize: float = 10.0,
    caption_gap: float = 7.0,
    continuation_top_y: float = MARGIN,
    max_body_rows_first_page: int | None = None,
) -> tuple[pymupdf.Page, float]:
    """Render a single- or multi-page table from TableSpec and append its ground truth."""
    n_rows = len(spec.rows)
    n_cols = len(spec.col_widths)
    col_xs = [x_start]
    for w in spec.col_widths:
        col_xs.append(col_xs[-1] + w)
    table_right = col_xs[-1]

    merge_origin: dict[tuple[int, int], tuple[int, int]] = {}
    merge_covered: set[tuple[int, int]] = set()
    for r, c, rs, cs in spec.merges:
        merge_origin[(r, c)] = (rs, cs)
        for rr in range(r, r + rs):
            for cc in range(c, c + cs):
                if (rr, cc) != (r, c):
                    merge_covered.add((rr, cc))

    wrapped_grid: list[list[list[str]]] = [[[] for _ in range(n_cols)] for _ in range(n_rows)]
    truth_cells: list[list[str | None]] = [["" for _ in range(n_cols)] for _ in range(n_rows)]
    row_heights: list[float] = [
        spec.min_header_height if r < spec.header_rows else spec.min_row_height
        for r in range(n_rows)
    ]

    for r in range(n_rows):
        is_header = r < spec.header_rows
        for c in range(n_cols):
            if (r, c) in merge_covered:
                truth_cells[r][c] = None
                continue
            cell = spec.rows[r][c]
            rs, cs = merge_origin.get((r, c), (1, 1))
            span_w = sum(spec.col_widths[c : c + cs]) - 2.0 * spec.pad_x
            if cell.checkbox is not None:
                truth_cells[r][c] = ""
                wrapped_grid[r][c] = []
                continue
            font = cell.fontname or (
                spec.header_font if (is_header or r in spec.bold_rows) else spec.body_font
            )
            fsize = cell.fontsize or (spec.header_fontsize if is_header else spec.fontsize)
            lines = wrap_text(cell.text, font, fsize, span_w)
            wrapped_grid[r][c] = lines
            truth_cells[r][c] = " ".join(lines)
            needed_h = max(1, len(lines)) * spec.line_height + 2.0 * spec.pad_y
            if rs == 1:
                row_heights[r] = max(row_heights[r], needed_h)
            else:
                current_span_h = sum(row_heights[r : r + rs])
                if needed_h > current_span_h:
                    extra = (needed_h - current_span_h) / rs
                    for rr in range(r, r + rs):
                        row_heights[rr] += extra

    y = y_start
    caption_text: str | None = None
    if spec.caption is not None:
        cap_lines = wrap_text(spec.caption, caption_font, caption_fontsize, table_right - x_start)
        caption_text = " ".join(cap_lines)
        baseline = y + caption_fontsize * 0.82
        for line in cap_lines:
            page.insert_text(
                pymupdf.Point(x_start, baseline),
                line,
                fontname=caption_font,
                fontsize=caption_fontsize,
                color=COLOR_BLACK,
            )
            baseline += caption_fontsize * 1.25
        y += len(cap_lines) * caption_fontsize * 1.25 + caption_gap

    header_indices = list(range(spec.header_rows))
    body_indices = list(range(spec.header_rows, n_rows))
    header_total_h = sum(row_heights[r] for r in header_indices)

    chunks: list[list[int]] = []
    idx = 0
    page_num_in_table = 0
    while idx < len(body_indices) or (not body_indices and page_num_in_table == 0):
        avail_y_top = y if page_num_in_table == 0 else continuation_top_y
        avail_h = max_y - avail_y_top - header_total_h
        chunk_body: list[int] = []
        used_h = 0.0
        while idx < len(body_indices):
            r = body_indices[idx]
            rh = row_heights[r]
            if (
                page_num_in_table == 0
                and max_body_rows_first_page is not None
                and len(chunk_body) >= max_body_rows_first_page
            ):
                break
            if chunk_body and used_h + rh > avail_h:
                break
            chunk_body.append(r)
            used_h += rh
            idx += 1
        chunks.append(header_indices + chunk_body)
        page_num_in_table += 1
        if not body_indices:
            break

    cur_page = page
    cur_y = y
    for chunk_i, row_list in enumerate(chunks):
        if chunk_i > 0:
            cur_page = doc.new_page(width=page_size[0], height=page_size[1])
            cur_y = continuation_top_y

        row_y_top: dict[int, float] = {}
        row_y_bot: dict[int, float] = {}
        running_y = cur_y
        for r in row_list:
            row_y_top[r] = running_y
            running_y += row_heights[r]
            row_y_bot[r] = running_y
        chunk_bottom = running_y

        for local_idx, r in enumerate(row_list):
            is_header = r < spec.header_rows
            body_ordinal = r - spec.header_rows

            if spec.style == "zebra_no_lines":
                row_fill = spec.row_fills.get(r)
                if row_fill is None:
                    if is_header:
                        row_fill = spec.header_fill
                    elif body_ordinal % 2 == 1:
                        row_fill = spec.zebra_fill
                if row_fill is not None:
                    cur_page.draw_rect(
                        pymupdf.Rect(x_start, row_y_top[r], table_right, row_y_bot[r]),
                        color=None,
                        fill=row_fill,
                        width=0,
                    )

            for c in range(n_cols):
                if (r, c) in merge_covered:
                    continue
                cell = spec.rows[r][c]
                rs, cs = merge_origin.get((r, c), (1, 1))
                cx0 = col_xs[c]
                cx1 = col_xs[c + cs]
                cy0 = row_y_top[r]
                cy1 = row_y_bot[r + rs - 1]
                cell_rect = pymupdf.Rect(cx0, cy0, cx1, cy1)

                cell_fill = cell.fill
                if cell_fill is None and spec.style != "zebra_no_lines":
                    if r in spec.row_fills:
                        cell_fill = spec.row_fills[r]
                    elif is_header:
                        cell_fill = spec.header_fill

                if cell_fill is not None and spec.style != "zebra_no_lines":
                    cur_page.draw_rect(cell_rect, color=None, fill=cell_fill, width=0)

                if spec.style == "full_grid":
                    cur_page.draw_rect(cell_rect, color=COLOR_GRID, fill=None, width=0.6)

                if cell.checkbox is not None:
                    cb_size = 10.0
                    cb_x = cx0 + (cx1 - cx0 - cb_size) / 2.0
                    cb_y = cy0 + (cy1 - cy0 - cb_size) / 2.0
                    draw_checkbox(
                        cur_page,
                        cb_x,
                        cb_y,
                        cb_size,
                        checked=cell.checkbox,
                        in_table=True,
                        truth=truth,
                        kind=cell.checkbox_kind,
                    )
                else:
                    lines = wrapped_grid[r][c]
                    if lines:
                        font = cell.fontname or (
                            spec.header_font
                            if (is_header or r in spec.bold_rows)
                            else spec.body_font
                        )
                        fsize = cell.fontsize or (
                            spec.header_fontsize if is_header else spec.fontsize
                        )
                        n_lines = len(lines)
                        box_h = cy1 - cy0
                        first_base = (
                            cy0 + (box_h - (n_lines - 1) * spec.line_height) / 2.0 + 0.34 * fsize
                        )
                        for line_i, line in enumerate(lines):
                            insert_aligned_text(
                                cur_page,
                                line,
                                cx0,
                                cx1,
                                first_base + line_i * spec.line_height,
                                fontname=font,
                                fontsize=fsize,
                                color=COLOR_BLACK,
                                align=cell.align,
                                pad_x=spec.pad_x,
                            )

            if spec.style == "horizontal_only":
                if local_idx == 0:
                    cur_page.draw_line(
                        pymupdf.Point(x_start, row_y_top[r]),
                        pymupdf.Point(table_right, row_y_top[r]),
                        color=COLOR_BLACK,
                        width=1.0,
                    )
                if r == spec.header_rows - 1:
                    cur_page.draw_line(
                        pymupdf.Point(x_start, row_y_bot[r]),
                        pymupdf.Point(table_right, row_y_bot[r]),
                        color=COLOR_BLACK,
                        width=1.0,
                    )
                elif local_idx == len(row_list) - 1:
                    cur_page.draw_line(
                        pymupdf.Point(x_start, row_y_bot[r]),
                        pymupdf.Point(table_right, row_y_bot[r]),
                        color=COLOR_BLACK,
                        width=0.9,
                    )
                elif not is_header:
                    cur_page.draw_line(
                        pymupdf.Point(x_start, row_y_bot[r]),
                        pymupdf.Point(table_right, row_y_bot[r]),
                        color=COLOR_RULE_LIGHT,
                        width=0.5,
                    )

        if spec.style == "full_grid":
            cur_page.draw_rect(
                pymupdf.Rect(x_start, cur_y, table_right, chunk_bottom),
                color=COLOR_BLACK,
                fill=None,
                width=0.9,
            )

        cur_y = chunk_bottom

    truth.tables.append(
        {
            "caption": caption_text,
            "header_rows": spec.header_rows,
            "cells": truth_cells,
            "merges": [list(m) for m in spec.merges],
        }
    )
    return cur_page, cur_y


def save_document(
    doc: pymupdf.Document,
    truth: TruthCollector,
    output_dir: Path,
    stem: str,
    title: str,
    subject: str,
) -> None:
    """Attach fixed metadata, save deterministic PDF, and write matching truth JSON."""
    doc.set_metadata(
        {
            "title": title,
            "author": "Benchmark Document Generator",
            "subject": subject,
            "creator": "gen_bench_s.py",
            "producer": "PyMuPDF",
            "creationDate": FIXED_PDF_DATE,
            "modDate": FIXED_PDF_DATE,
        }
    )
    pdf_path = output_dir / f"{stem}.pdf"
    truth_path = output_dir / f"{stem}.truth.json"
    doc.save(str(pdf_path), garbage=3, deflate=True, no_new_id=True)
    doc.close()
    with truth_path.open("w", encoding="utf-8") as fh:
        json.dump(truth.to_dict(), fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def fmt_currency(val: Decimal) -> str:
    return f"${val:,.2f}"


def fmt_signed_currency(val: Decimal) -> str:
    if val < 0:
        return f"-${abs(val):,.2f}"
    return f"+${val:,.2f}"


def build_payroll_summary(output_dir: Path) -> None:
    stem = "payroll_summary"
    title = "Biweekly Payroll Summary"
    truth = TruthCollector(document=f"{stem}.pdf")
    doc = pymupdf.open()
    page = doc.new_page(width=LETTER_LANDSCAPE[0], height=LETTER_LANDSCAPE[1])

    usable_w = LETTER_LANDSCAPE[0] - 2.0 * MARGIN
    y = draw_heading(
        page,
        title,
        level=0,
        x=MARGIN,
        y_top=MARGIN,
        max_width=usable_w,
        fontname="hebo",
        fontsize=16.0,
        truth=truth,
        color=COLOR_NAVY,
    )
    pay_period_line = (
        "Pay Period: January 1, 2025 to January 14, 2025 | "
        "Pay Date: January 17, 2025 | Division: Operations & Engineering"
    )
    y, _ = draw_paragraph(
        page,
        pay_period_line,
        x=MARGIN,
        y_top=y + 3.0,
        max_width=usable_w,
        fontname="helv",
        fontsize=10.0,
        line_height=13.5,
        color=COLOR_MUTED,
    )

    # (name, emp_id, hours, hourly_rate, tax_rate)
    employees = [
        ("Avery Patterson", "EMP-1001", "80.0", "52.00", "0.24"),
        ("Brandon Morales", "EMP-1002", "78.5", "46.50", "0.22"),
        ("Catherine Lin", "EMP-1003", "80.0", "64.00", "0.26"),
        ("Daniel Okafor", "EMP-1004", "82.0", "41.00", "0.20"),
        ("Elena Kowalski", "EMP-1005", "80.0", "58.50", "0.24"),
        ("Franklyn Reid", "EMP-1006", "75.0", "39.00", "0.18"),
        ("Grace Takahashi", "EMP-1007", "80.0", "61.00", "0.26"),
        ("Henry Alvarez", "EMP-1008", "84.0", "44.00", "0.22"),
        ("Isabelle Laurent", "EMP-1009", "80.0", "53.50", "0.24"),
        ("Julian Mercer", "EMP-1010", "76.0", "38.50", "0.18"),
        ("Kendra Brooks", "EMP-1011", "80.0", "49.00", "0.22"),
        ("Liam Gallagher", "EMP-1012", "81.5", "55.00", "0.24"),
        ("Maya Deshmukh", "EMP-1013", "80.0", "67.50", "0.28"),
        ("Nathaniel Cho", "EMP-1014", "79.0", "43.00", "0.20"),
        ("Olivia Henderson", "EMP-1015", "80.0", "50.00", "0.22"),
        ("Patrick Brennan", "EMP-1016", "74.5", "36.50", "0.18"),
        ("Quinn Sato", "EMP-1017", "80.0", "59.00", "0.24"),
        ("Rachel Goldstein", "EMP-1018", "83.0", "47.50", "0.22"),
        ("Samuel Adeyemi", "EMP-1019", "80.0", "62.50", "0.26"),
        ("Tessa Lindqvist", "EMP-1020", "77.5", "45.00", "0.20"),
        ("Umar Farooq", "EMP-1021", "80.0", "54.00", "0.24"),
        ("Valerie Novak", "EMP-1022", "80.0", "42.00", "0.20"),
        ("Wesley Harper", "EMP-1023", "85.0", "48.00", "0.22"),
        ("Ximena Castillo", "EMP-1024", "80.0", "56.50", "0.24"),
        ("Yusuf Mansour", "EMP-1025", "79.5", "40.50", "0.20"),
        ("Zoe Pemberton", "EMP-1026", "80.0", "51.50", "0.22"),
    ]

    header_row_0 = [
        CellSpec("Employee", align="left"),
        CellSpec("ID", align="center"),
        CellSpec("Earnings", align="center"),
        CellSpec(""),
        CellSpec(""),
        CellSpec("Deductions", align="center"),
        CellSpec(""),
    ]
    header_row_1 = [
        CellSpec(""),
        CellSpec(""),
        CellSpec("Hours", align="right"),
        CellSpec("Rate", align="right"),
        CellSpec("Gross", align="right"),
        CellSpec("Tax", align="right"),
        CellSpec("Net", align="right"),
    ]

    table_rows: list[list[CellSpec]] = [header_row_0, header_row_1]
    total_hours = Decimal("0.0")
    total_gross = Decimal("0.00")
    total_tax = Decimal("0.00")
    total_net = Decimal("0.00")

    for name, emp_id, hrs_s, rate_s, tax_rate_s in employees:
        hrs = Decimal(hrs_s)
        rate = Decimal(rate_s)
        tax_rate = Decimal(tax_rate_s)
        gross = (hrs * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        tax = (gross * tax_rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        net = gross - tax

        total_hours += hrs
        total_gross += gross
        total_tax += tax
        total_net += net

        table_rows.append(
            [
                CellSpec(name, align="left"),
                CellSpec(emp_id, align="center"),
                CellSpec(f"{hrs:.1f}", align="right"),
                CellSpec(fmt_currency(rate), align="right"),
                CellSpec(fmt_currency(gross), align="right"),
                CellSpec(fmt_currency(tax), align="right"),
                CellSpec(fmt_currency(net), align="right"),
            ]
        )

    totals_row_idx = len(table_rows)
    table_rows.append(
        [
            CellSpec("Totals", align="left"),
            CellSpec("", align="center"),
            CellSpec(f"{total_hours:,.1f}", align="right"),
            CellSpec("", align="right"),
            CellSpec(fmt_currency(total_gross), align="right"),
            CellSpec(fmt_currency(total_tax), align="right"),
            CellSpec(fmt_currency(total_net), align="right"),
        ]
    )

    spec = TableSpec(
        rows=table_rows,
        col_widths=[184.0, 74.0, 72.0, 82.0, 92.0, 88.0, 92.0],
        header_rows=2,
        caption=None,
        merges=[
            [0, 0, 2, 1],
            [0, 1, 2, 1],
            [0, 2, 1, 3],
            [0, 5, 1, 2],
        ],
        style="full_grid",
        body_font="helv",
        header_font="hebo",
        fontsize=9.5,
        header_fontsize=9.5,
        min_row_height=24.0,
        min_header_height=21.0,
        bold_rows={totals_row_idx},
        row_fills={totals_row_idx: COLOR_TOTAL_FILL},
    )

    draw_table(
        doc=doc,
        page=page,
        spec=spec,
        x_start=MARGIN,
        y_start=y + 12.0,
        page_size=LETTER_LANDSCAPE,
        max_y=LETTER_LANDSCAPE[1] - MARGIN,
        truth=truth,
        continuation_top_y=MARGIN,
        max_body_rows_first_page=14,
    )

    save_document(doc, truth, output_dir, stem, title, "Biweekly Payroll Summary Report")


def build_maintenance_request(output_dir: Path) -> None:
    stem = "maintenance_request"
    title = "Facilities Maintenance Request"
    truth = TruthCollector(document=f"{stem}.pdf")
    doc = pymupdf.open()
    page = doc.new_page(width=A4[0], height=A4[1])

    usable_w = A4[0] - 2.0 * MARGIN
    right_x = A4[0] - MARGIN

    y = draw_heading(
        page,
        title,
        level=0,
        x=MARGIN,
        y_top=MARGIN,
        max_width=usable_w,
        fontname="hebo",
        fontsize=16.0,
        truth=truth,
        color=COLOR_NAVY,
    )
    y, _ = draw_paragraph(
        page,
        "Submit completed requests to Building Operations for scheduling and technician assignment.",
        x=MARGIN,
        y_top=y + 3.0,
        max_width=usable_w,
        fontname="helv",
        fontsize=9.5,
        line_height=13.0,
        color=COLOR_MUTED,
    )
    page.draw_line(
        pymupdf.Point(MARGIN, y + 6.0),
        pymupdf.Point(right_x, y + 6.0),
        color=COLOR_NAVY,
        width=1.0,
    )

    y = draw_heading(
        page,
        "Requester Information",
        level=1,
        x=MARGIN,
        y_top=y + 22.0,
        max_width=usable_w,
        fontname="hebo",
        fontsize=12.0,
        truth=truth,
        color=COLOR_BLACK,
    )

    fields = [
        ("Request ID:", "MR-2025-0418"),
        ("Date Submitted:", "February 12, 2025"),
        ("Requester Name:", "Hannah Gallagher"),
        ("Department:", "Product Design"),
        ("Building / Floor:", "North Annex, Floor 3"),
        ("Room / Location:", "Conference Room 3B"),
        ("Phone Extension:", "x4821 (415-555-0194)"),
        ("Email Address:", "h.gallagher@meridianops.com"),
    ]

    value_x = MARGIN + 132.0
    line_start_x = MARGIN + 126.0
    row_y = y + 14.0
    for label, value in fields:
        baseline = row_y + 10.0
        page.insert_text(
            pymupdf.Point(MARGIN, baseline),
            label,
            fontname="helv",
            fontsize=10.0,
            color=COLOR_MUTED,
        )
        page.insert_text(
            pymupdf.Point(value_x, baseline),
            value,
            fontname="helv",
            fontsize=10.5,
            color=COLOR_BLACK,
        )
        page.draw_line(
            pymupdf.Point(line_start_x, baseline + 3.0),
            pymupdf.Point(right_x, baseline + 3.0),
            color=COLOR_GRID,
            width=0.75,
        )
        row_y += 30.0

    y = draw_heading(
        page,
        "Priority Level",
        level=1,
        x=MARGIN,
        y_top=row_y + 16.0,
        max_width=usable_w,
        fontname="hebo",
        fontsize=12.0,
        truth=truth,
        color=COLOR_BLACK,
    )

    priorities = [
        ("Low", False, MARGIN),
        ("Medium", True, MARGIN + 125.0),
        ("High", False, MARGIN + 265.0),
    ]
    cb_size = 10.0
    cb_top = y + 12.0
    label_baseline = cb_top + 8.5
    for label, is_checked, px in priorities:
        draw_checkbox(
            page,
            x=px,
            y=cb_top,
            size=cb_size,
            checked=is_checked,
            in_table=False,
            truth=truth,
            kind="drawn",
        )
        page.insert_text(
            pymupdf.Point(px + cb_size + 7.0, label_baseline),
            label,
            fontname="helv",
            fontsize=10.5,
            color=COLOR_BLACK,
        )

    y = draw_heading(
        page,
        "Issue Description",
        level=1,
        x=MARGIN,
        y_top=cb_top + cb_size + 26.0,
        max_width=usable_w,
        fontname="hebo",
        fontsize=12.0,
        truth=truth,
        color=COLOR_BLACK,
    )

    box_top = y + 10.0
    box_pad_x = 12.0
    box_pad_y = 12.0
    desc_font = "helv"
    desc_size = 10.5
    desc_lh = 16.0
    desc_text = (
        "The ceiling air conditioning unit in Conference Room 3B has been blowing warm air "
        "since Monday morning, leaving the room uncomfortably warm during afternoon meetings. "
        "A light rattling noise is also audible from the supply vent near the projector screen "
        "whenever the fan starts. Please inspect the damper and clean the intake filter."
    )
    desc_lines = wrap_text(desc_text, desc_font, desc_size, usable_w - 2.0 * box_pad_x)
    box_height = max(88.0, len(desc_lines) * desc_lh + 2.0 * box_pad_y + 4.0)
    page.draw_rect(
        pymupdf.Rect(MARGIN, box_top, right_x, box_top + box_height),
        color=COLOR_BLACK,
        fill=None,
        width=0.85,
    )
    baseline = box_top + box_pad_y + desc_size * 0.82
    for line in desc_lines:
        page.insert_text(
            pymupdf.Point(MARGIN + box_pad_x, baseline),
            line,
            fontname=desc_font,
            fontsize=desc_size,
            color=COLOR_BLACK,
        )
        baseline += desc_lh

    draw_paragraph(
        page,
        (
            "For emergency water leaks, electrical hazards, or security lockouts, "
            "contact Facilities Dispatch immediately at extension 4000."
        ),
        x=MARGIN,
        y_top=box_top + box_height + 24.0,
        max_width=usable_w,
        fontname="heit",
        fontsize=9.0,
        line_height=13.0,
        color=COLOR_MUTED,
    )

    save_document(doc, truth, output_dir, stem, title, "Facilities Maintenance Request Form")


def build_supplier_comparison(output_dir: Path) -> None:
    stem = "supplier_comparison"
    title = "Enterprise Cloud Backup Supplier Comparison"
    truth = TruthCollector(document=f"{stem}.pdf")
    doc = pymupdf.open()
    page = doc.new_page(width=A4[0], height=A4[1])

    usable_w = A4[0] - 2.0 * MARGIN
    right_x = A4[0] - MARGIN

    y = draw_heading(
        page,
        title,
        level=0,
        x=MARGIN,
        y_top=MARGIN,
        max_width=usable_w,
        fontname="hebo",
        fontsize=16.0,
        truth=truth,
        color=COLOR_NAVY,
    )
    y, _ = draw_paragraph(
        page,
        (
            "This evaluation compares three shortlisted enterprise backup providers across "
            "commercial terms, recovery service levels, and security controls. Checked boxes "
            "indicate capabilities included in the standard enterprise tier without add-on fees."
        ),
        x=MARGIN,
        y_top=y + 6.0,
        max_width=usable_w,
        fontname="helv",
        fontsize=10.0,
        line_height=14.0,
        color=COLOR_BLACK,
    )

    header_row = [
        CellSpec("Criterion", align="left"),
        CellSpec("Apex Vault Systems", align="center"),
        CellSpec("Crestline Data Services", align="center"),
        CellSpec("HarborCloud Storage", align="center"),
    ]

    criteria_rows: list[tuple[str, Any, Any, Any]] = [
        ("Annual Base Subscription", "$48,000", "$42,500", "$54,000"),
        ("Additional Storage (per TB/mo)", "$18.50", "$22.00", "$16.00"),
        ("Minimum Contract Term", "24 months", "12 months", "36 months"),
        ("Guaranteed Uptime SLA", "99.99%", "99.95%", "99.99%"),
        ("Recovery Time Objective (RTO)", "2 hours", "4 hours", "1 hour"),
        ("Recovery Point Objective (RPO)", "15 minutes", "60 minutes", "5 minutes"),
        ("SOC 2 Type II Certified", True, True, True),
        ("ISO 27001 Compliance", True, False, True),
        ("AES-256 Encryption at Rest", True, True, True),
        ("Immutable Ransomware Snapshots", True, False, True),
        ("Multi-Region Active Replication", True, False, True),
        ("Automated Failover Testing", True, True, False),
        ("Role-Based Access Control", True, True, True),
        ("HIPAA BAA Included", False, False, True),
        ("24/7 Live Phone Support", True, False, True),
        ("Dedicated Account Engineer", False, False, True),
        ("Average Onboarding Time", "3 weeks", "2 weeks", "5 weeks"),
        ("Maximum Retention Window", "7 years", "5 years", "10 years"),
    ]

    table_rows: list[list[CellSpec]] = [header_row]
    for criterion, v1, v2, v3 in criteria_rows:
        row_cells = [
            CellSpec(
                criterion,
                align="left",
                fontname="hebo",
                fontsize=9.0,
                fill=COLOR_ROW_HEADER_FILL,
            )
        ]
        for val in (v1, v2, v3):
            if isinstance(val, bool):
                row_cells.append(CellSpec(checkbox=val, checkbox_kind="drawn", align="center"))
            else:
                row_cells.append(CellSpec(str(val), align="center", fontname="helv", fontsize=9.0))
        table_rows.append(row_cells)

    spec = TableSpec(
        rows=table_rows,
        col_widths=[175.0, 104.0, 104.0, 104.0],
        header_rows=1,
        caption="Table 1: Shortlisted Supplier Feature and Pricing Matrix",
        style="full_grid",
        body_font="helv",
        header_font="hebo",
        fontsize=9.0,
        header_fontsize=9.5,
        line_height=12.0,
        min_row_height=27.0,
        min_header_height=32.0,
    )

    draw_table(
        doc=doc,
        page=page,
        spec=spec,
        x_start=MARGIN,
        y_start=y + 14.0,
        page_size=A4,
        max_y=A4[1] - MARGIN,
        truth=truth,
        caption_font="heit",
        caption_fontsize=10.0,
        caption_gap=6.0,
    )

    page2 = doc.new_page(width=A4[0], height=A4[1])
    y2 = draw_heading(
        page2,
        "Recommendations",
        level=1,
        x=MARGIN,
        y_top=MARGIN,
        max_width=usable_w,
        fontname="hebo",
        fontsize=13.0,
        truth=truth,
        color=COLOR_NAVY,
    )
    y2, _ = draw_paragraph(
        page2,
        (
            "Based on the weighted technical scoring and three-year total cost analysis, "
            "the procurement committee recommends the following actions:"
        ),
        x=MARGIN,
        y_top=y2 + 6.0,
        max_width=usable_w,
        fontname="helv",
        fontsize=10.5,
        line_height=15.0,
        color=COLOR_BLACK,
    )

    recommendations = [
        (
            "1.",
            "Select Apex Vault Systems as the primary backup provider to balance strong security "
            "compliance, 2-hour recovery targets, and predictable annual licensing costs.",
        ),
        (
            "2.",
            "Negotiate a 36-month rate lock with Apex Vault Systems to lower additional storage "
            "fees from $18.50 to $16.50 per terabyte before signing the master agreement.",
        ),
        (
            "3.",
            "Schedule a two-week pilot migration for non-production workloads in March to verify "
            "automated failover testing and validate restore speeds prior to full cutover.",
        ),
    ]

    y2 = draw_list_items(
        page2,
        items=recommendations,
        label_x=MARGIN + 10.0,
        text_x=MARGIN + 30.0,
        right_x=right_x,
        y_top=y2 + 12.0,
        fontname="helv",
        fontsize=10.5,
        line_height=15.0,
        item_gap=12.0,
        truth=truth,
        color=COLOR_BLACK,
    )

    y2 = draw_heading(
        page2,
        "Implementation Next Steps",
        level=2,
        x=MARGIN,
        y_top=y2 + 12.0,
        max_width=usable_w,
        fontname="hebo",
        fontsize=11.0,
        truth=truth,
        color=COLOR_BLACK,
    )
    draw_paragraph(
        page2,
        (
            "Legal and Information Security will complete redlines on the Data Processing Addendum "
            "by February 28, 2025. Upon executive sign-off, Infrastructure Engineering will "
            "provision the isolated staging vault and present pilot verification metrics to the "
            "architecture review board before retiring legacy tape archives."
        ),
        x=MARGIN,
        y_top=y2 + 6.0,
        max_width=usable_w,
        fontname="helv",
        fontsize=10.5,
        line_height=15.0,
        color=COLOR_BLACK,
    )

    save_document(doc, truth, output_dir, stem, title, "Cloud Backup Supplier Evaluation")


def build_visitor_log(output_dir: Path) -> None:
    stem = "visitor_log"
    title = "Headquarters Visitor Sign-In Log"
    truth = TruthCollector(document=f"{stem}.pdf")
    doc = pymupdf.open()
    page = doc.new_page(width=LETTER[0], height=LETTER[1])

    usable_w = LETTER[0] - 2.0 * MARGIN

    y = draw_heading(
        page,
        title,
        level=0,
        x=MARGIN,
        y_top=MARGIN,
        max_width=usable_w,
        fontname="hebo",
        fontsize=16.0,
        truth=truth,
        color=COLOR_NAVY,
    )
    y, _ = draw_paragraph(
        page,
        "Main Lobby Reception, Building A | Week of February 10, 2025",
        x=MARGIN,
        y_top=y + 3.0,
        max_width=usable_w,
        fontname="helv",
        fontsize=9.5,
        line_height=13.0,
        color=COLOR_MUTED,
    )

    visitors = [
        ("2025-02-10", "Claire Donovan", "Northstar Logistics", "David Park", "08:30", "10:15"),
        ("2025-02-10", "Arthur Pendelton", "Cobalt Mechanical", "Hannah Cho", "08:55", "11:05"),
        ("2025-02-10", "Sonia Alvarez", "Redwood Advisory", "Marcus Vance", "09:15", "10:45"),
        ("2025-02-10", "Trevor Lindholm", "Summit Packaging", "Priya Nair", "09:40", "12:00"),
        ("2025-02-10", "Nadia Benali", "Vanguard Controls", "David Park", "10:20", "11:50"),
        ("2025-02-10", "Gregory Walsh", "Clearview Audit LLP", "Karen Ortiz", "11:10", "14:30"),
        ("2025-02-10", "Melissa Freeman", "Bayside Catering", "Lucas Bennett", "11:45", "13:15"),
        ("2025-02-10", "Kenneth Osei", "Pacific Fiber Net", "Samuel Kim", "13:30", "16:10"),
        ("2025-02-11", "Hannah Sterling", "Keystone Legal", "Karen Ortiz", "08:40", "10:30"),
        ("2025-02-11", "victor Ramirez", "Metro Courier Co.", "Lucas Bennett", "09:05", "09:35"),
        ("2025-02-11", "Beatrice Hoffman", "Oakridge Capital", "Marcus Vance", "09:30", "11:20"),
        ("2025-02-11", "Derek Takahashi", "Apex Sensor Labs", "Priya Nair", "10:00", "12:40"),
        ("2025-02-11", "Lauren Gallagher", "Harbor Staffing", "Elena Ross", "10:45", "12:15"),
        ("2025-02-11", "Omar Farouk", "Atlas Cloud Corp", "Samuel Kim", "13:00", "15:20"),
        ("2025-02-11", "Patricia Mendez", "Greenleaf Design", "Hannah Cho", "13:45", "15:10"),
        ("2025-02-11", "Raymond Brooks", "Beacon Security", "David Park", "14:30", "16:45"),
        ("2025-02-12", "Caroline Wu", "Meridian Freight", "Priya Nair", "08:25", "10:05"),
        ("2025-02-12", "Stephen Abbott", "Granite Builders", "Hannah Cho", "09:00", "11:45"),
        ("2025-02-12", "Fiona McAllister", "Brightpath Media", "Elena Ross", "09:40", "11:10"),
        ("2025-02-12", "Carlos Delgado", "Solstice Energy", "Marcus Vance", "10:15", "12:30"),
        ("2025-02-12", "Rebecca Thornton", "Silverline Print", "Lucas Bennett", "11:05", "12:20"),
        ("2025-02-12", "Jonathan Kalu", "Ironclad Cyber", "Samuel Kim", "13:15", "15:50"),
        ("2025-02-12", "Natalie Kowal", "Clearview Audit LLP", "Karen Ortiz", "13:40", "16:30"),
        ("2025-02-12", "Peter Lindstrom", "Delta HVAC Group", "David Park", "14:20", "16:00"),
        ("2025-02-13", "Aisha Siddiqui", "Pinnacle Health", "Elena Ross", "08:50", "10:40"),
        ("2025-02-13", "Martin Sorensen", "Nordic Marine Co.", "Marcus Vance", "09:20", "11:35"),
        ("2025-02-13", "Diane Kowalski", "Crestview Supply", "Priya Nair", "10:10", "11:55"),
        ("2025-02-13", "Albert Morales", "Apex Sensor Labs", "Samuel Kim", "10:50", "13:20"),
        ("2025-02-13", "Jessica Harper", "Cascade Telecom", "David Park", "12:30", "14:45"),
        ("2025-02-13", "Howard Zimmerman", "Keystone Legal", "Karen Ortiz", "13:25", "15:40"),
        ("2025-02-13", "Valerie Cho", "Redwood Advisory", "Marcus Vance", "14:10", "16:15"),
        ("2025-02-13", "Benjamin Ortiz", "Metro Courier Co.", "Lucas Bennett", "15:05", "15:30"),
        ("2025-02-14", "Michelle Novak", "Horizon Staffing", "Elena Ross", "08:35", "10:25"),
        ("2025-02-14", "Edward Sinclair", "Cobalt Mechanical", "Hannah Cho", "09:10", "11:30"),
        ("2025-02-14", "Priyanka Rao", "Atlas Cloud Corp", "Samuel Kim", "09:50", "12:15"),
        ("2025-02-14", "Timothy Bauer", "Northstar Logistics", "Priya Nair", "10:30", "12:05"),
        ("2025-02-14", "Sandra Lindqvist", "Oakridge Capital", "Marcus Vance", "11:15", "13:00"),
        ("2025-02-14", "George Pappas", "Granite Builders", "Hannah Cho", "13:05", "14:50"),
        ("2025-02-14", "Stephanie Cole", "Brightpath Media", "Elena Ross", "13:55", "15:25"),
        ("2025-02-14", "Douglas Mercer", "Beacon Security", "David Park", "14:40", "16:20"),
    ]
    # Normalize capitalization cleanly in source data
    visitors = [
        (d, name[0].upper() + name[1:], comp, host, tin, tout)
        for d, name, comp, host, tin, tout in visitors
    ]

    header_row = [
        CellSpec("Date", align="left"),
        CellSpec("Name", align="left"),
        CellSpec("Company", align="left"),
        CellSpec("Host", align="left"),
        CellSpec("Time in", align="center"),
        CellSpec("Time out", align="center"),
    ]

    table_rows: list[list[CellSpec]] = [header_row]
    for date_s, name, company, host, time_in, time_out in visitors:
        table_rows.append(
            [
                CellSpec(date_s, align="left"),
                CellSpec(name, align="left"),
                CellSpec(company, align="left"),
                CellSpec(host, align="left"),
                CellSpec(time_in, align="center"),
                CellSpec(time_out, align="center"),
            ]
        )

    spec = TableSpec(
        rows=table_rows,
        col_widths=[68.0, 112.0, 120.0, 104.0, 50.0, 50.0],
        header_rows=1,
        caption=None,
        style="horizontal_only",
        body_font="helv",
        header_font="hebo",
        fontsize=9.0,
        header_fontsize=9.5,
        line_height=12.0,
        min_row_height=25.0,
        min_header_height=24.0,
        header_fill=None,
    )

    last_page, table_end_y = draw_table(
        doc=doc,
        page=page,
        spec=spec,
        x_start=MARGIN,
        y_start=y + 12.0,
        page_size=LETTER,
        max_y=LETTER[1] - MARGIN,
        truth=truth,
        continuation_top_y=MARGIN,
        max_body_rows_first_page=20,
    )

    draw_paragraph(
        last_page,
        "Source: front desk register",
        x=MARGIN,
        y_top=table_end_y + 10.0,
        max_width=usable_w,
        fontname="heit",
        fontsize=9.0,
        line_height=12.0,
        color=COLOR_MUTED,
    )

    save_document(doc, truth, output_dir, stem, title, "Headquarters Visitor Sign-In Register")


def build_account_statement_letter(output_dir: Path) -> None:
    stem = "account_statement_letter"
    title = "January 2025 Commercial Account Statement"
    truth = TruthCollector(document=f"{stem}.pdf")
    doc = pymupdf.open()
    page = doc.new_page(width=LETTER[0], height=LETTER[1])

    usable_w = LETTER[0] - 2.0 * MARGIN
    right_x = LETTER[0] - MARGIN
    content_max_y = LETTER[1] - MARGIN - 28.0  # Reserve clear space above footer

    # Bank letterhead (name, address, phone)
    page.insert_text(
        pymupdf.Point(MARGIN, MARGIN + 11.0),
        "FIRST HARBOR COMMERCIAL BANK",
        fontname="tibo",
        fontsize=11.5,
        color=COLOR_NAVY,
    )
    page.insert_text(
        pymupdf.Point(MARGIN, MARGIN + 24.0),
        "200 Harbor Plaza, Suite 1400, Seattle, WA 98101",
        fontname="tiro",
        fontsize=9.0,
        color=COLOR_MUTED,
    )
    page.insert_text(
        pymupdf.Point(MARGIN, MARGIN + 36.0),
        "Commercial Client Services: (206) 555-0148 | firstharborbank.example.com",
        fontname="tiro",
        fontsize=9.0,
        color=COLOR_MUTED,
    )
    rule_y = MARGIN + 44.0
    page.draw_line(
        pymupdf.Point(MARGIN, rule_y),
        pymupdf.Point(right_x, rule_y),
        color=COLOR_NAVY,
        width=0.9,
    )

    # Date
    y = rule_y + 14.0
    y, _ = draw_paragraph(
        page,
        "February 3, 2025",
        x=MARGIN,
        y_top=y,
        max_width=usable_w,
        fontname="tiro",
        fontsize=10.5,
        line_height=14.0,
        color=COLOR_BLACK,
    )

    # Recipient address block
    recipient_lines = [
        "Ms. Evelyn Brooks",
        "Chief Financial Officer",
        "Alder & Pine Manufacturing Inc.",
        "420 Industrial Parkway, Suite 210",
        "Portland, OR 97209",
    ]
    y += 8.0
    for rline in recipient_lines:
        page.insert_text(
            pymupdf.Point(MARGIN, y + 8.6),
            rline,
            fontname="tiro",
            fontsize=10.5,
            color=COLOR_BLACK,
        )
        y += 14.0

    # Title (level 0 heading)
    y = draw_heading(
        page,
        title,
        level=0,
        x=MARGIN,
        y_top=y + 14.0,
        max_width=usable_w,
        fontname="tibo",
        fontsize=14.0,
        truth=truth,
        color=COLOR_NAVY,
    )

    opening_balance = Decimal("84250.00")
    transactions = [
        ("2025-01-02", "Incoming Wire - Cascade Retail Group", Decimal("24800.00")),
        ("2025-01-03", "ACH Debit - Pacific Industrial Lease", Decimal("-8450.00")),
        ("2025-01-05", "ACH Credit - Northwest Supply Settlement", Decimal("14250.00")),
        ("2025-01-06", "Payroll Funding - Biweekly Cycle 01", Decimal("-31620.00")),
        ("2025-01-08", "Check #4412 - Harbor Steel & Alloy", Decimal("-6340.00")),
        ("2025-01-10", "Incoming Wire - Meridian Distributors", Decimal("19500.00")),
        ("2025-01-11", "ACH Debit - Puget Sound Commercial Power", Decimal("-1875.50")),
        ("2025-01-13", "Merchant Settlement - Batch 0113", Decimal("7640.25")),
        ("2025-01-15", "ACH Debit - Commercial Liability Insurance", Decimal("-2910.00")),
        ("2025-01-16", "Check #4413 - Summit Packaging Solutions", Decimal("-4180.00")),
        ("2025-01-17", "Incoming Wire - Evergreen Hardware Co.", Decimal("28900.00")),
        ("2025-01-20", "Payroll Funding - Biweekly Cycle 02", Decimal("-31980.00")),
        ("2025-01-22", "ACH Debit - Apex Cloud Infrastructure", Decimal("-1640.00")),
        ("2025-01-24", "ACH Credit - Olympic Parts Rebate", Decimal("3420.00")),
        ("2025-01-26", "Check #4414 - Northstar Freight Lines", Decimal("-5290.75")),
        ("2025-01-28", "Incoming Wire - Timberline Builders", Decimal("16750.00")),
        ("2025-01-29", "ACH Debit - Quarterly Equipment Maintenance", Decimal("-2450.00")),
        ("2025-01-31", "Monthly Commercial Account Analysis Fee", Decimal("-65.00")),
    ]

    total_credits = sum((amt for _, _, amt in transactions if amt > 0), Decimal("0.00"))
    total_debits = sum((-amt for _, _, amt in transactions if amt < 0), Decimal("0.00"))
    net_change = total_credits - total_debits
    ending_balance = opening_balance + net_change

    # Salutation and opening letter body
    y, _ = draw_paragraph(
        page,
        "Dear Ms. Brooks,",
        x=MARGIN,
        y_top=y + 10.0,
        max_width=usable_w,
        fontname="tiro",
        fontsize=10.5,
        line_height=14.5,
        color=COLOR_BLACK,
    )
    y, _ = draw_paragraph(
        page,
        (
            f"Please find below the January 2025 transaction summary for Commercial Checking "
            f"Account #4089-2217. Your account opened on January 1, 2025 with a balance of "
            f"{fmt_currency(opening_balance)}, recorded total credits of {fmt_currency(total_credits)} "
            f"and total debits of {fmt_currency(total_debits)}, and closed on January 31, 2025 "
            f"with an ending ledger balance of {fmt_currency(ending_balance)}."
        ),
        x=MARGIN,
        y_top=y + 8.0,
        max_width=usable_w,
        fontname="tiro",
        fontsize=10.5,
        line_height=14.5,
        color=COLOR_BLACK,
    )
    y, _ = draw_paragraph(
        page,
        (
            "All posted wires, ACH entries, cleared checks, and account service fees for the "
            "statement cycle are itemized chronologically in the schedule below."
        ),
        x=MARGIN,
        y_top=y + 8.0,
        max_width=usable_w,
        fontname="tiro",
        fontsize=10.5,
        line_height=14.5,
        color=COLOR_BLACK,
    )

    header_row = [
        CellSpec("Date", align="left"),
        CellSpec("Description", align="left"),
        CellSpec("Amount", align="right"),
    ]
    table_rows: list[list[CellSpec]] = [header_row]
    for date_s, desc, amt in transactions:
        table_rows.append(
            [
                CellSpec(date_s, align="left"),
                CellSpec(desc, align="left"),
                CellSpec(fmt_signed_currency(amt), align="right"),
            ]
        )

    net_row_idx = len(table_rows)
    table_rows.append(
        [
            CellSpec("", align="left"),
            CellSpec("Net Change for Period", align="left"),
            CellSpec(fmt_signed_currency(net_change), align="right"),
        ]
    )

    spec = TableSpec(
        rows=table_rows,
        col_widths=[86.0, 310.0, 108.0],
        header_rows=1,
        caption=None,
        style="zebra_no_lines",
        body_font="tiro",
        header_font="tibo",
        fontsize=9.5,
        header_fontsize=9.5,
        line_height=12.0,
        min_row_height=21.5,
        min_header_height=23.0,
        header_fill=COLOR_HEADER_FILL,
        zebra_fill=COLOR_ZEBRA_FILL,
        bold_rows={net_row_idx},
        row_fills={net_row_idx: COLOR_TOTAL_FILL},
    )

    last_page, y_end = draw_table(
        doc=doc,
        page=page,
        spec=spec,
        x_start=MARGIN,
        y_start=y + 12.0,
        page_size=LETTER,
        max_y=content_max_y,
        truth=truth,
        continuation_top_y=MARGIN,
        max_body_rows_first_page=12,
    )

    y2, _ = draw_paragraph(
        last_page,
        (
            f"All deposited funds included in the {fmt_currency(ending_balance)} closing balance "
            f"are fully collected and available for disbursement. No overdraft, wire return, or "
            f"insufficient-funds charges were assessed during this statement period."
        ),
        x=MARGIN,
        y_top=y_end + 18.0,
        max_width=usable_w,
        fontname="tiro",
        fontsize=10.5,
        line_height=14.5,
        color=COLOR_BLACK,
    )
    y2, _ = draw_paragraph(
        last_page,
        (
            "Please review these entries against your internal ledger and notify Commercial Client "
            "Services at (206) 555-0148 within 30 calendar days if you identify any discrepancy. "
            "Thank you for your continued partnership with First Harbor Commercial Bank."
        ),
        x=MARGIN,
        y_top=y2 + 10.0,
        max_width=usable_w,
        fontname="tiro",
        fontsize=10.5,
        line_height=14.5,
        color=COLOR_BLACK,
    )

    # Signature block
    sig_y = y2 + 22.0
    last_page.insert_text(
        pymupdf.Point(MARGIN, sig_y),
        "Sincerely,",
        fontname="tiro",
        fontsize=10.5,
        color=COLOR_BLACK,
    )
    sig_y += 38.0
    for sline in (
        "Marcus T. Delgado",
        "Vice President, Commercial Banking",
        "First Harbor Commercial Bank",
    ):
        last_page.insert_text(
            pymupdf.Point(MARGIN, sig_y),
            sline,
            fontname="tiro",
            fontsize=10.5,
            color=COLOR_BLACK,
        )
        sig_y += 14.5

    # Footer "Page N of 2" on every page within >= 50 pt bottom margin
    total_pages = len(doc)
    footer_baseline = LETTER[1] - MARGIN
    for p_idx in range(total_pages):
        p = doc[p_idx]
        footer_text = f"Page {p_idx + 1} of {total_pages}"
        insert_aligned_text(
            p,
            footer_text,
            MARGIN,
            right_x,
            footer_baseline,
            fontname="tiro",
            fontsize=9.0,
            color=COLOR_MUTED,
            align="center",
        )

    save_document(doc, truth, output_dir, stem, title, "Commercial Account Statement Letter")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_s.py OUTPUT_DIR\n")
        return 1
    output_dir = Path(argv[1])
    output_dir.mkdir(parents=True, exist_ok=True)

    build_payroll_summary(output_dir)
    build_maintenance_request(output_dir)
    build_supplier_comparison(output_dir)
    build_visitor_log(output_dir)
    build_account_statement_letter(output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
