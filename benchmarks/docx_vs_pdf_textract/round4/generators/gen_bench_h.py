#!/usr/bin/env python3
"""Generate realistic PDF benchmarks and exact ground-truth JSON files using PyMuPDF."""

import json
import os
import sys
import pymupdf


LETTER_SIZE = pymupdf.paper_size("letter")  # (612, 792)
A4_SIZE = pymupdf.paper_size("a4")          # (595, 842)
MARGIN = 54.0                               # >= 50 pt on all four sides

BLACK = (0.0, 0.0, 0.0)
DARK_GREY = (0.30, 0.30, 0.30)
RULE_GREY = (0.72, 0.72, 0.72)
BORDER_GREY = (0.28, 0.28, 0.28)
HEADER_FILL = (0.90, 0.90, 0.90)
ZEBRA_HEADER_FILL = (0.86, 0.86, 0.86)
ZEBRA_ROW_FILL = (0.94, 0.94, 0.94)
SUBTLE_FILL = (0.95, 0.95, 0.95)
WHITE = (1.0, 1.0, 1.0)

FIXED_DATE = "D:20250115120000Z"


def normalize_spaces(text):
    return " ".join(text.split())


def wrap_text(text, fontname, fontsize, max_width):
    """Wrap text strictly on whitespace using PyMuPDF font width measurements."""
    cleaned = normalize_spaces(text)
    if not cleaned:
        return []
    words = cleaned.split(" ")
    lines = []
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


def draw_aligned_text(page, x, y_top, text, fontname, fontsize, color=BLACK, align="left", box_w=None):
    """Draw a single line of text with deterministic baseline placement."""
    tw = pymupdf.get_text_length(text, fontname=fontname, fontsize=fontsize)
    if align == "right" and box_w is not None:
        x_draw = x + box_w - tw
    elif align == "center" and box_w is not None:
        x_draw = x + (box_w - tw) / 2.0
    else:
        x_draw = x
    y_base = y_top + fontsize * 0.90
    page.insert_text(
        pymupdf.Point(x_draw, y_base),
        text,
        fontname=fontname,
        fontsize=fontsize,
        color=color,
    )


class DocumentBuilder:
    """Builds a PyMuPDF document and its ground truth simultaneously from the same data."""

    def __init__(self, filename, page_size, title, has_footer=False):
        self.filename = filename
        self.page_w = float(page_size[0])
        self.page_h = float(page_size[1])
        self.title = title
        self.has_footer = has_footer

        self.margin = MARGIN
        self.content_w = self.page_w - 2.0 * self.margin
        self.body_max_y = (self.page_h - 74.0) if has_footer else (self.page_h - self.margin)

        self.doc = pymupdf.open()
        self.page = None
        self.y = self.margin
        self._widget_counter = 0

        self.headings = []
        self.list_items = []
        self.tables = []
        self.checkboxes = []

        self.new_page()

    def new_page(self):
        self.page = self.doc.new_page(width=self.page_w, height=self.page_h)
        self.y = self.margin
        return self.page

    def ensure_space(self, needed_h):
        if self.y + needed_h > self.body_max_y:
            self.new_page()

    def add_spacer(self, pts):
        self.y += pts

    def add_heading(self, text, level, fontname="hebo", fontsize=12.0,
                    space_before=10.0, space_after=5.0, color=BLACK, align="left",
                    x=None, max_width=None, record=True):
        clean = normalize_spaces(text)
        x_left = self.margin if x is None else x
        width = self.content_w if max_width is None else max_width
        lines = wrap_text(clean, fontname, fontsize, width)
        line_h = fontsize * 1.30
        total_h = len(lines) * line_h

        if self.y > self.margin + 0.1:
            self.y += space_before
        self.ensure_space(total_h + space_after)

        for line in lines:
            draw_aligned_text(
                self.page, x_left, self.y, line,
                fontname=fontname, fontsize=fontsize, color=color,
                align=align, box_w=width,
            )
            self.y += line_h
        self.y += space_after

        if record:
            self.headings.append({"text": " ".join(lines), "level": level})

    def add_paragraph(self, text, fontname="helv", fontsize=9.5,
                      space_after=6.0, color=BLACK, align="left",
                      x=None, max_width=None, line_scale=1.35):
        clean = normalize_spaces(text)
        x_left = self.margin if x is None else x
        width = self.content_w if max_width is None else max_width
        lines = wrap_text(clean, fontname, fontsize, width)
        line_h = fontsize * line_scale
        for line in lines:
            self.ensure_space(line_h)
            draw_aligned_text(
                self.page, x_left, self.y, line,
                fontname=fontname, fontsize=fontsize, color=color,
                align=align, box_w=width,
            )
            self.y += line_h
        self.y += space_after

    def add_label_value_inline(self, label, value, fontsize=10.0, space_after=4.0,
                               label_font="hebo", value_font="helv", color=BLACK):
        label_str = f"{label}: "
        line_h = fontsize * 1.38
        self.ensure_space(line_h)
        lw = pymupdf.get_text_length(label_str, fontname=label_font, fontsize=fontsize)
        draw_aligned_text(self.page, self.margin, self.y, label_str,
                          fontname=label_font, fontsize=fontsize, color=color)
        avail_w = self.content_w - lw
        val_lines = wrap_text(value, value_font, fontsize, avail_w)
        if not val_lines:
            self.y += line_h + space_after
            return
        draw_aligned_text(self.page, self.margin + lw, self.y, val_lines[0],
                          fontname=value_font, fontsize=fontsize, color=color)
        self.y += line_h
        for extra in val_lines[1:]:
            self.ensure_space(line_h)
            draw_aligned_text(self.page, self.margin + lw, self.y, extra,
                              fontname=value_font, fontsize=fontsize, color=color)
            self.y += line_h
        self.y += space_after

    def add_list_item(self, text, label=None, bullet_char="\u2022", indent=12.0,
                      marker_gap=14.0, fontname="helv", fontsize=9.5, space_after=4.0):
        clean = normalize_spaces(text)
        marker = label if label is not None else bullet_char
        marker_font = "helv"
        x_marker = self.margin + indent
        marker_w = pymupdf.get_text_length(marker, fontname=marker_font, fontsize=fontsize)
        effective_gap = max(marker_gap, marker_w + 5.0)
        x_text = x_marker + effective_gap
        max_w = (self.margin + self.content_w) - x_text

        lines = wrap_text(clean, fontname, fontsize, max_w)
        line_h = fontsize * 1.35
        self.ensure_space(len(lines) * line_h)

        draw_aligned_text(self.page, x_marker, self.y, marker,
                          fontname=marker_font, fontsize=fontsize, color=BLACK)
        for line in lines:
            draw_aligned_text(self.page, x_text, self.y, line,
                              fontname=fontname, fontsize=fontsize, color=BLACK)
            self.y += line_h
        self.y += space_after

        self.list_items.append({"text": " ".join(lines), "label": label})

    def draw_checkbox(self, page, x, y, size, checked, in_table, kind="drawn"):
        if kind == "drawn":
            rect = pymupdf.Rect(x, y, x + size, y + size)
            page.draw_rect(rect, color=BLACK, fill=WHITE, width=0.9)
            if checked:
                pad = 1.8
                page.draw_line(
                    pymupdf.Point(x + pad, y + pad),
                    pymupdf.Point(x + size - pad, y + size - pad),
                    color=BLACK, width=1.1,
                )
                page.draw_line(
                    pymupdf.Point(x + size - pad, y + pad),
                    pymupdf.Point(x + pad, y + size - pad),
                    color=BLACK, width=1.1,
                )
        elif kind == "widget":
            self._widget_counter += 1
            widget = pymupdf.Widget()
            widget.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
            widget.field_name = f"cb_{self._widget_counter}"
            widget.rect = pymupdf.Rect(x, y, x + size, y + size)
            widget.border_width = 1.0
            widget.border_color = BLACK
            widget.fill_color = WHITE
            widget.text_color = BLACK
            widget.field_value = bool(checked)
            page.add_widget(widget)
        else:
            raise ValueError(f"Unsupported checkbox kind: {kind}")

        self.checkboxes.append({
            "checked": bool(checked),
            "in_table": bool(in_table),
            "kind": kind,
        })

    def add_table(self, rows, col_widths, header_rows=1, merges=None, caption=None,
                  col_aligns=None, style="grid", fontsize=9.0, header_font="hebo",
                  body_font="helv", pad_x=5.0, pad_y=4.0, allow_page_break=False,
                  space_after=10.0, cell_styles=None):
        """Draw a structured table and record its exact ground truth simultaneously."""
        merges = [] if merges is None else [list(m) for m in merges]
        cell_styles = {} if cell_styles is None else cell_styles
        n_rows = len(rows)
        n_cols = len(col_widths)
        if col_aligns is None:
            col_aligns = ["left"] * n_cols

        # Map merges and validate that covered cells are None
        span_map = {}
        covered = set()
        for r, c, rs, cs in merges:
            span_map[(r, c)] = (rs, cs)
            for rr in range(r, r + rs):
                for cc in range(c, c + cs):
                    if (rr, cc) != (r, c):
                        covered.add((rr, cc))
                        if rows[rr][cc] is not None:
                            raise ValueError(f"Covered cell ({rr}, {cc}) must be None")

        # Normalize cells, wrap lines, and build truth cells simultaneously
        parsed = {}
        truth_cells = []
        line_h = fontsize * 1.30
        cb_default_size = 10.5

        for r in range(n_rows):
            truth_row = []
            for c in range(n_cols):
                if (r, c) in covered:
                    truth_row.append(None)
                    continue
                raw = rows[r][c]
                rs, cs = span_map.get((r, c), (1, 1))
                cell_w = sum(col_widths[c:c + cs])

                is_header = r < header_rows
                c_style = cell_styles.get((r, c), {})
                c_font = c_style.get("font", header_font if is_header else body_font)
                c_align = c_style.get("align", "center" if (is_header and cs > 1) else col_aligns[c])
                c_fill = c_style.get("fill", None)

                checkbox_spec = None
                if isinstance(raw, dict):
                    raw_text = raw.get("text", "")
                    checkbox_spec = raw.get("checkbox")
                elif raw is None:
                    raw_text = ""
                else:
                    raw_text = str(raw)

                lines = wrap_text(raw_text, c_font, fontsize, max(cell_w - 2.0 * pad_x, 10.0))
                joined_text = " ".join(lines) if lines else ""
                truth_row.append(joined_text)

                parsed[(r, c)] = {
                    "rs": rs,
                    "cs": cs,
                    "lines": lines,
                    "font": c_font,
                    "align": c_align,
                    "fill": c_fill,
                    "checkbox": checkbox_spec,
                    "cell_w": cell_w,
                }
            truth_cells.append(truth_row)

        # Compute row heights (single-row cells first, then enforce multi-row span minimums)
        row_heights = [0.0] * n_rows
        for r in range(n_rows):
            row_pad_y = pad_y + (1.0 if r < header_rows else 0.0)
            min_h = line_h + 2.0 * row_pad_y
            row_heights[r] = min_h
            for c in range(n_cols):
                if (r, c) not in parsed:
                    continue
                info = parsed[(r, c)]
                if info["rs"] == 1:
                    text_h = len(info["lines"]) * line_h if info["lines"] else line_h
                    need = text_h + 2.0 * row_pad_y
                    if info["checkbox"] is not None:
                        cb_sz = info["checkbox"].get("size", cb_default_size)
                        need = max(need, cb_sz + 2.0 * row_pad_y)
                    if need > row_heights[r]:
                        row_heights[r] = need

        for (r, c), info in parsed.items():
            rs = info["rs"]
            if rs > 1:
                text_h = len(info["lines"]) * line_h if info["lines"] else line_h
                need = text_h + 2.0 * pad_y
                current_span_h = sum(row_heights[r:r + rs])
                if need > current_span_h:
                    extra = (need - current_span_h) / rs
                    for rr in range(r, r + rs):
                        row_heights[rr] += extra

        # Column X offsets
        col_x = [self.margin]
        for w in col_widths:
            col_x.append(col_x[-1] + w)
        table_x0 = col_x[0]
        table_x1 = col_x[-1]

        # Caption metrics
        caption_font = "heit"
        caption_size = 9.5
        caption_lines = wrap_text(caption, caption_font, caption_size, self.content_w) if caption else []
        caption_line_h = caption_size * 1.30
        caption_h = (len(caption_lines) * caption_line_h + 4.0) if caption_lines else 0.0
        header_h = sum(row_heights[:header_rows])

        def draw_row_block(start_r, end_r, is_first_on_page, is_last_on_page):
            """Draw rows [start_r, end_r) starting at self.y."""
            y_positions = [self.y]
            for rr in range(start_r, end_r):
                y_positions.append(y_positions[-1] + row_heights[rr])

            # 1) Background fills
            for idx_r, rr in enumerate(range(start_r, end_r)):
                ry0 = y_positions[idx_r]
                ry1 = y_positions[idx_r + 1]
                if style == "horizontal_only":
                    if rr < header_rows:
                        self.page.draw_rect(
                            pymupdf.Rect(table_x0, ry0, table_x1, ry1),
                            color=None, fill=HEADER_FILL,
                        )
                elif style == "zebra_borderless":
                    if rr < header_rows:
                        self.page.draw_rect(
                            pymupdf.Rect(table_x0, ry0, table_x1, ry1),
                            color=None, fill=ZEBRA_HEADER_FILL,
                        )
                    elif (rr - header_rows) % 2 == 1:
                        self.page.draw_rect(
                            pymupdf.Rect(table_x0, ry0, table_x1, ry1),
                            color=None, fill=ZEBRA_ROW_FILL,
                        )

            # 2) Cells (borders for grid, text, checkboxes)
            for idx_r, rr in enumerate(range(start_r, end_r)):
                for cc in range(n_cols):
                    if (rr, cc) not in parsed:
                        continue
                    info = parsed[(rr, cc)]
                    rs = info["rs"]
                    cs = info["cs"]
                    x0 = col_x[cc]
                    x1 = col_x[cc + cs]
                    y0 = y_positions[idx_r]
                    y1 = y_positions[idx_r + rs]
                    cell_h = y1 - y0

                    if style == "grid":
                        fill = info["fill"]
                        if fill is None and rr < header_rows:
                            fill = HEADER_FILL
                        self.page.draw_rect(
                            pymupdf.Rect(x0, y0, x1, y1),
                            color=BORDER_GREY, fill=fill, width=0.6,
                        )

                    # Draw text lines centered vertically within cell
                    lines = info["lines"]
                    if lines:
                        text_block_h = len(lines) * line_h
                        ty = y0 + (cell_h - text_block_h) / 2.0
                        inner_w = (x1 - x0) - 2.0 * pad_x
                        for line in lines:
                            draw_aligned_text(
                                self.page, x0 + pad_x, ty, line,
                                fontname=info["font"], fontsize=fontsize,
                                color=BLACK, align=info["align"], box_w=inner_w,
                            )
                            ty += line_h

                    # Draw checkbox if present
                    cb = info["checkbox"]
                    if cb is not None:
                        cb_sz = cb.get("size", cb_default_size)
                        cb_x = x0 + ((x1 - x0) - cb_sz) / 2.0
                        cb_y = y0 + (cell_h - cb_sz) / 2.0
                        self.draw_checkbox(
                            self.page, cb_x, cb_y, cb_sz,
                            checked=cb["checked"],
                            in_table=True,
                            kind=cb.get("kind", "drawn"),
                        )

            # 3) Horizontal separator lines for horizontal_only style
            if style == "horizontal_only":
                if is_first_on_page and start_r == 0:
                    self.page.draw_line(
                        pymupdf.Point(table_x0, y_positions[0]),
                        pymupdf.Point(table_x1, y_positions[0]),
                        color=BORDER_GREY, width=0.7,
                    )
                for idx_r, rr in enumerate(range(start_r, end_r)):
                    ry1 = y_positions[idx_r + 1]
                    if rr == header_rows - 1:
                        self.page.draw_line(
                            pymupdf.Point(table_x0, ry1),
                            pymupdf.Point(table_x1, ry1),
                            color=BORDER_GREY, width=0.8,
                        )
                    elif rr >= header_rows:
                        is_seg_end = is_last_on_page and (rr == end_r - 1)
                        self.page.draw_line(
                            pymupdf.Point(table_x0, ry1),
                            pymupdf.Point(table_x1, ry1),
                            color=BORDER_GREY if is_seg_end else RULE_GREY,
                            width=0.8 if is_seg_end else 0.5,
                        )

            self.y = y_positions[-1]

        # Ensure space for caption + header + first body row (or full table if not breakable)
        if not allow_page_break:
            total_table_h = caption_h + sum(row_heights)
            self.ensure_space(total_table_h)
        else:
            first_body_h = row_heights[header_rows] if header_rows < n_rows else 0.0
            self.ensure_space(caption_h + header_h + first_body_h)

        # Draw caption once directly above the table
        if caption_lines:
            for cl in caption_lines:
                draw_aligned_text(
                    self.page, self.margin, self.y, cl,
                    fontname=caption_font, fontsize=caption_size, color=BLACK,
                )
                self.y += caption_line_h
            self.y += 4.0

        # Render table
        if not allow_page_break:
            draw_row_block(0, n_rows, is_first_on_page=True, is_last_on_page=True)
        else:
            if header_rows > 0:
                draw_row_block(0, header_rows, is_first_on_page=True, is_last_on_page=False)
            r = header_rows
            while r < n_rows:
                # Keep any multi-row merged block together
                chunk_end = r + 1
                changed = True
                while changed:
                    changed = False
                    for rr in range(r, chunk_end):
                        for cc in range(n_cols):
                            if (rr, cc) in parsed:
                                end_span = rr + parsed[(rr, cc)]["rs"]
                                if end_span > chunk_end:
                                    chunk_end = end_span
                                    changed = True
                chunk_h = sum(row_heights[r:chunk_end])
                if self.y + chunk_h > self.body_max_y:
                    # Finish subtle bottom border on previous page if horizontal_only
                    if style == "horizontal_only":
                        self.page.draw_line(
                            pymupdf.Point(table_x0, self.y),
                            pymupdf.Point(table_x1, self.y),
                            color=BORDER_GREY, width=0.7,
                        )
                    self.new_page()
                    if header_rows > 0:
                        draw_row_block(0, header_rows, is_first_on_page=True, is_last_on_page=False)
                is_last = (chunk_end == n_rows)
                draw_row_block(r, chunk_end, is_first_on_page=(header_rows == 0 and r == 0), is_last_on_page=is_last)
                r = chunk_end

        self.y += space_after

        self.tables.append({
            "caption": " ".join(caption_lines) if caption_lines else None,
            "header_rows": header_rows,
            "cells": truth_cells,
            "merges": merges,
        })

    def add_footers(self):
        if not self.has_footer:
            return
        total = len(self.doc)
        footer_font = "helv"
        footer_size = 9.0
        y_top = self.page_h - 56.0 - footer_size * 0.90
        for idx, page in enumerate(self.doc, start=1):
            label = f"Page {idx} of {total}"
            draw_aligned_text(
                page, self.margin, y_top, label,
                fontname=footer_font, fontsize=footer_size,
                color=DARK_GREY, align="center", box_w=self.content_w,
            )

    def save(self, output_dir):
        self.add_footers()
        self.doc.set_metadata({
            "title": self.title,
            "author": "Benchmark Generator",
            "subject": "PDF Layout and Table Extraction Benchmark",
            "keywords": "benchmark, layout, tables",
            "creator": "gen_bench_h.py",
            "producer": "PyMuPDF",
            "creationDate": FIXED_DATE,
            "modDate": FIXED_DATE,
        })

        pdf_path = os.path.join(output_dir, self.filename)
        stem = os.path.splitext(self.filename)[0]
        truth_path = os.path.join(output_dir, f"{stem}.truth.json")

        self.doc.save(pdf_path, garbage=3, deflate=True, no_new_id=True)
        self.doc.close()

        truth = {
            "document": self.filename,
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
        }
        with open(truth_path, "w", encoding="utf-8") as f:
            json.dump(truth, f, ensure_ascii=False, indent=1)
            f.write("\n")


def fmt_usd(cents):
    return f"${cents / 100.0:,.2f}"


# ---------------------------------------------------------------------------
# 1. bank_statement.pdf (2 pages, Letter)
# ---------------------------------------------------------------------------
def build_bank_statement(output_dir):
    opening_cents = 2485000  # $24,850.00

    # 40 realistic transactions (date, description, debit_cents, credit_cents)
    raw_txns = [
        ("10/01/2024", "ACH Credit - Apex Retail Group", 0, 645000),
        ("10/01/2024", "Commercial Lease - Bayfront Plaza", 385000, 0),
        ("10/02/2024", "Pacific Gas & Electric AutoPay", 41280, 0),
        ("10/03/2024", "Card Purchase - Office Depot #412", 18450, 0),
        ("10/03/2024", "Wire Deposit - Summit Distribution", 0, 520000),
        ("10/04/2024", "Fleet Fuel Card Settlement", 63240, 0),
        ("10/04/2024", "Cloud Hosting - AWS US-West", 74890, 0),
        ("10/05/2024", "ACH Debit - Harbor Insurance Co", 92500, 0),
        ("10/07/2024", "Merchant Batch Settlement #1007", 0, 289050),
        ("10/07/2024", "UPS Ground Freight Billing", 51420, 0),
        ("10/08/2024", "Check #1408 - Westside Packaging", 118000, 0),
        ("10/09/2024", "ACH Credit - Redwood Medical Supply", 0, 415000),
        ("10/10/2024", "Telecom Fiber Service - Comcast", 26500, 0),
        ("10/10/2024", "Card Purchase - Grainger Industrial", 34975, 0),
        ("10/11/2024", "Biweekly Payroll - ADP Direct", 842000, 0),
        ("10/11/2024", "Payroll Tax Transfer - EFTPS", 214560, 0),
        ("10/12/2024", "Merchant Batch Settlement #1012", 0, 194525),
        ("10/14/2024", "ACH Debit - Cintas Uniform Service", 17840, 0),
        ("10/15/2024", "ACH Credit - Cascade Hardware Co", 0, 378000),
        ("10/15/2024", "Warehouse Security Monitoring", 14500, 0),
        ("10/16/2024", "Check #1409 - Metro Forklift Repair", 68500, 0),
        ("10/17/2024", "SaaS Billing - QuickBooks Online", 11500, 0),
        ("10/17/2024", "Wire Deposit - Pacific Coast Foods", 0, 610000),
        ("10/18/2024", "FedEx Express Commercial Account", 42830, 0),
        ("10/19/2024", "Card Purchase - Costco Business Ctr", 29640, 0),
        ("10/21/2024", "ACH Credit - Golden Gate Logistics", 0, 325000),
        ("10/21/2024", "Municipal Water & Sewer Utility", 16215, 0),
        ("10/22/2024", "Check #1410 - Bay Area Legal LLP", 145000, 0),
        ("10/23/2024", "Equipment Lease - Crown Lift Trucks", 98000, 0),
        ("10/23/2024", "Merchant Batch Settlement #1023", 0, 241075),
        ("10/24/2024", "Card Purchase - Uline Shipping Supp", 47620, 0),
        ("10/25/2024", "Biweekly Payroll - ADP Direct", 846500, 0),
        ("10/25/2024", "Payroll Tax Transfer - EFTPS", 216140, 0),
        ("10/26/2024", "ACH Credit - Northbay Distributors", 0, 492000),
        ("10/28/2024", "Commercial Auto Fleet Insurance", 74000, 0),
        ("10/28/2024", "Card Purchase - Home Depot Pro", 22185, 0),
        ("10/29/2024", "ACH Debit - Waste Management Corp", 19400, 0),
        ("10/30/2024", "Wire Deposit - Sierra Tech Systems", 0, 385000),
        ("10/31/2024", "Monthly Account Analysis Fee", 4500, 0),
        ("10/31/2024", "Interest Earned - Business Checking", 0, 2480),
    ]

    total_debits = sum(d for _, _, d, _ in raw_txns)
    total_credits = sum(c for _, _, _, c in raw_txns)

    running = opening_cents
    table_rows = [["Date", "Description", "Debit", "Credit", "Balance"]]
    for dt, desc, debit, credit in raw_txns:
        running = running - debit + credit
        table_rows.append([
            dt,
            desc,
            fmt_usd(debit) if debit > 0 else "",
            fmt_usd(credit) if credit > 0 else "",
            fmt_usd(running),
        ])
    closing_cents = running
    assert closing_cents == opening_cents + total_credits - total_debits

    b = DocumentBuilder(
        filename="bank_statement.pdf",
        page_size=LETTER_SIZE,
        title="Monthly Business Checking Statement",
        has_footer=True,
    )

    # Bank letterhead at top (plain text, non-heading)
    letterhead_lines = [
        ("Meridian Commercial Bank", 10.5, BLACK),
        ("420 Market Street, Suite 1800, San Francisco, CA 94105", 8.5, DARK_GREY),
        ("Member FDIC  |  Routing: 121000358  |  Support: (800) 555-0194", 8.5, DARK_GREY),
    ]
    for text, sz, col in letterhead_lines:
        draw_aligned_text(b.page, b.margin, b.y, text, fontname="helv", fontsize=sz, color=col)
        b.y += sz * 1.32
    b.add_spacer(10.0)

    # Title (level 0)
    b.add_heading("Monthly Business Checking Statement", level=0, fontname="hebo",
                  fontsize=16.0, space_before=0.0, space_after=4.0)
    b.add_paragraph(
        "Account Holder: Harborview Logistics LLC   |   Account No.: 4082-9174-63   |   Statement Period: Oct 1, 2024 - Oct 31, 2024",
        fontname="helv", fontsize=9.0, space_after=10.0, color=DARK_GREY,
    )

    # Account Summary section (label/value pairs, no lines, right-aligned values)
    b.add_heading("Account Summary", level=1, fontname="hebo",
                  fontsize=11.5, space_before=2.0, space_after=5.0)

    summary_pairs = [
        ("Opening balance", fmt_usd(opening_cents)),
        ("Deposits", fmt_usd(total_credits)),
        ("Withdrawals", fmt_usd(total_debits)),
        ("Closing balance", fmt_usd(closing_cents)),
    ]
    summary_w = 270.0
    for idx, (lbl, val) in enumerate(summary_pairs):
        fnt = "hebo" if idx == len(summary_pairs) - 1 else "helv"
        draw_aligned_text(b.page, b.margin, b.y, lbl, fontname=fnt, fontsize=9.5, color=BLACK)
        draw_aligned_text(
            b.page, b.margin, b.y, val,
            fontname=fnt, fontsize=9.5, color=BLACK, align="right", box_w=summary_w,
        )
        b.y += 14.5
    b.add_spacer(10.0)

    # Transactions table (40 rows, horizontal lines only, repeats header on page 2)
    b.add_heading("Transaction Activity", level=1, fontname="hebo",
                  fontsize=11.5, space_before=2.0, space_after=3.0)
    b.add_paragraph(
        "Posted account transactions are listed chronologically with running end-of-entry balances.",
        fontname="helv", fontsize=8.8, space_after=6.0, color=DARK_GREY,
    )

    b.add_table(
        rows=table_rows,
        col_widths=[66.0, 218.0, 72.0, 72.0, 76.0],
        header_rows=1,
        merges=[],
        caption=None,
        col_aligns=["left", "left", "right", "right", "right"],
        style="horizontal_only",
        fontsize=8.5,
        header_font="hebo",
        body_font="helv",
        pad_x=5.0,
        pad_y=3.5,
        allow_page_break=True,
        space_after=8.0,
    )

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 2. packing_list.pdf (1 page, A4)
# ---------------------------------------------------------------------------
def build_packing_list(output_dir):
    b = DocumentBuilder(
        filename="packing_list.pdf",
        page_size=A4_SIZE,
        title="Export Packing List",
        has_footer=False,
    )

    # Title (level 0)
    b.add_heading("Export Packing List", level=0, fontname="hebo",
                  fontsize=17.0, space_before=0.0, space_after=4.0)
    b.add_paragraph(
        "Packing List No.: PL-2024-8841   |   Shipment Date: November 6, 2024   |   PO Reference: PO-55219   |   Incoterms: CIF Seattle",
        fontname="helv", fontsize=9.0, space_after=12.0, color=DARK_GREY,
    )

    # Shipper and Consignee side-by-side in two text columns
    gutter = 23.0
    col_w = (b.content_w - gutter) / 2.0
    left_x = b.margin
    right_x = b.margin + col_w + gutter
    block_top_y = b.y

    shipper_lines = [
        "Northstar Precision Manufacturing Ltd.",
        "1480 Industrial Parkway, Building C",
        "Birmingham, B6 7ES, United Kingdom",
        "Contact: Gareth Evans | Tel: +44 121 496 0218",
    ]
    consignee_lines = [
        "Cascade Robotics & Automation Inc.",
        "7900 East Marginal Way South, Dock 4",
        "Seattle, WA 98108, United States",
        "Contact: Rachel Kim | Tel: +1 (206) 555-0147",
    ]

    # Left column: Shipper
    b.y = block_top_y
    b.add_heading("Shipper", level=1, fontname="hebo", fontsize=11.0,
                  space_before=0.0, space_after=4.0, x=left_x, max_width=col_w)
    for line in shipper_lines:
        b.add_paragraph(line, fontname="helv", fontsize=9.0, space_after=1.5,
                        x=left_x, max_width=col_w, line_scale=1.28)
    left_end_y = b.y

    # Right column: Consignee
    b.y = block_top_y
    b.add_heading("Consignee", level=1, fontname="hebo", fontsize=11.0,
                  space_before=0.0, space_after=4.0, x=right_x, max_width=col_w)
    for line in consignee_lines:
        b.add_paragraph(line, fontname="helv", fontsize=9.0, space_after=1.5,
                        x=right_x, max_width=col_w, line_scale=1.28)
    right_end_y = b.y

    b.y = max(left_end_y, right_end_y) + 12.0

    # Packing table with full grid and merged "Totals" row across first 3 columns
    b.add_heading("Shipment Contents", level=1, fontname="hebo",
                  fontsize=11.5, space_before=2.0, space_after=6.0)

    # (carton, item_code, description, qty, net_tenths_kg, gross_tenths_kg)
    items = [
        ("CTN-01", "NS-4012", "Brushless Servo Motor 400W, IP65 Rated", 12, 288, 314),
        ("CTN-02", "NS-4018", "Planetary Gearbox 10:1 Reduction Ratio", 12, 216, 240),
        ("CTN-03", "NS-4105", "Optical Rotary Encoder Kit, 2500 PPR", 24, 96, 118),
        ("CTN-04", "NS-4220", "Shielded Power & Feedback Cable 5m", 36, 162, 185),
        ("CTN-05", "NS-4310", "DIN-Rail Servo Drive Controller 240V", 8, 144, 168),
        ("CTN-06", "NS-4402", "Anodized Aluminum Mounting Bracket Set", 40, 120, 138),
        ("CTN-07", "NS-4515", "Precision Linear Guide Rail 800mm", 10, 265, 295),
        ("CTN-08", "NS-4608", "Industrial Emergency Stop Relay Module", 16, 88, 106),
    ]

    total_qty = sum(it[3] for it in items)
    total_net = sum(it[4] for it in items)
    total_gross = sum(it[5] for it in items)

    rows = [["Carton", "Item code", "Description", "Qty", "Net kg", "Gross kg"]]
    for carton, code, desc, qty, net_t, gross_t in items:
        rows.append([
            carton,
            code,
            desc,
            str(qty),
            f"{net_t / 10.0:.1f}",
            f"{gross_t / 10.0:.1f}",
        ])

    totals_row_idx = len(rows)
    rows.append([
        "Totals",
        None,
        None,
        str(total_qty),
        f"{total_net / 10.0:.1f}",
        f"{total_gross / 10.0:.1f}",
    ])

    merges = [[totals_row_idx, 0, 1, 3]]
    cell_styles = {
        (totals_row_idx, 0): {"font": "hebo", "align": "right", "fill": SUBTLE_FILL},
        (totals_row_idx, 3): {"font": "hebo", "align": "right", "fill": SUBTLE_FILL},
        (totals_row_idx, 4): {"font": "hebo", "align": "right", "fill": SUBTLE_FILL},
        (totals_row_idx, 5): {"font": "hebo", "align": "right", "fill": SUBTLE_FILL},
    }

    b.add_table(
        rows=rows,
        col_widths=[52.0, 66.0, 203.0, 44.0, 61.0, 61.0],
        header_rows=1,
        merges=merges,
        caption=None,
        col_aligns=["center", "left", "left", "right", "right", "right"],
        style="grid",
        fontsize=8.8,
        header_font="hebo",
        body_font="helv",
        pad_x=4.5,
        pad_y=4.5,
        allow_page_break=False,
        space_after=14.0,
        cell_styles=cell_styles,
    )

    # Numbered handling-instructions list with labels "a)", "b)", "c)"
    b.add_heading("Handling Instructions", level=1, fontname="hebo",
                  fontsize=11.5, space_before=2.0, space_after=6.0)

    instructions = [
        ("a)", "Keep all cartons upright and dry during ocean transit and warehouse staging; do not stack more than three pallets high."),
        ("b)", "Cartons CTN-03 and CTN-05 contain electrostatic-sensitive optical and electronic assemblies; open only inside ESD-protected work areas."),
        ("c)", "Inspect tamper-evident security seals on every carton upon arrival and report any external damage on the carrier delivery receipt within 24 hours."),
    ]
    for lbl, txt in instructions:
        b.add_list_item(txt, label=lbl, indent=10.0, marker_gap=18.0,
                        fontname="helv", fontsize=9.5, space_after=5.0)

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 3. employee_timesheet.pdf (1 page, Letter)
# ---------------------------------------------------------------------------
def build_employee_timesheet(output_dir):
    b = DocumentBuilder(
        filename="employee_timesheet.pdf",
        page_size=LETTER_SIZE,
        title="Weekly Employee Timesheet",
        has_footer=False,
    )

    b.add_heading("Weekly Employee Timesheet", level=0, fontname="hebo",
                  fontsize=16.5, space_before=0.0, space_after=10.0)

    # Employee details as "Label: value" lines with bold labels
    b.add_heading("Employee Details", level=1, fontname="hebo",
                  fontsize=11.5, space_before=0.0, space_after=5.0)

    details = [
        ("Employee Name", "Daniel Carter"),
        ("Employee ID", "EMP-2048"),
        ("Department", "Field Engineering"),
        ("Pay Period", "October 14, 2024 - October 20, 2024"),
        ("Supervisor", "Patricia Morales"),
    ]
    for lbl, val in details:
        b.add_label_value_inline(lbl, val, fontsize=9.8, space_after=3.5)

    b.add_spacer(10.0)

    # Weekly hours table with full grid and two-row header
    b.add_heading("Daily Time Log", level=1, fontname="hebo",
                  fontsize=11.5, space_before=0.0, space_after=6.0)

    # (day_label, reg_in_min, reg_out_min, ot_in_min, ot_out_min)
    schedule = [
        ("Mon 10/14", 8 * 60, 16 * 60, None, None),
        ("Tue 10/15", 8 * 60, 16 * 60, 16 * 60 + 30, 18 * 60 + 30),
        ("Wed 10/16", 8 * 60, 16 * 60, None, None),
        ("Thu 10/17", 8 * 60, 16 * 60, 16 * 60 + 30, 19 * 60),
        ("Fri 10/18", 8 * 60, 16 * 60, None, None),
        ("Sat 10/19", None, None, 9 * 60, 12 * 60),
        ("Sun 10/20", None, None, None, None),
    ]

    def fmt_hm(mins):
        if mins is None:
            return ""
        return f"{mins // 60:02d}:{mins % 60:02d}"

    reg_minutes = 0
    ot_minutes = 0
    hours_rows = [
        ["Day", "Regular", None, "Overtime", None],
        [None, "In", "Out", "In", "Out"],
    ]
    for day_lbl, r_in, r_out, o_in, o_out in schedule:
        if r_in is not None and r_out is not None:
            reg_minutes += (r_out - r_in)
        if o_in is not None and o_out is not None:
            ot_minutes += (o_out - o_in)
        hours_rows.append([
            day_lbl,
            fmt_hm(r_in),
            fmt_hm(r_out),
            fmt_hm(o_in),
            fmt_hm(o_out),
        ])

    hours_merges = [
        [0, 0, 2, 1],  # "Day" merged over 2 rows
        [0, 1, 1, 2],  # "Regular" merged over 2 columns
        [0, 3, 1, 2],  # "Overtime" merged over 2 columns
    ]
    hours_styles = {
        (0, 0): {"align": "center"},
        (0, 1): {"align": "center"},
        (0, 3): {"align": "center"},
        (1, 1): {"align": "center"},
        (1, 2): {"align": "center"},
        (1, 3): {"align": "center"},
        (1, 4): {"align": "center"},
    }

    b.add_table(
        rows=hours_rows,
        col_widths=[120.0, 96.0, 96.0, 96.0, 96.0],
        header_rows=2,
        merges=hours_merges,
        caption=None,
        col_aligns=["left", "center", "center", "center", "center"],
        style="grid",
        fontsize=9.2,
        header_font="hebo",
        body_font="helv",
        pad_x=5.0,
        pad_y=4.5,
        allow_page_break=False,
        space_after=8.0,
        cell_styles=hours_styles,
    )

    reg_hrs = reg_minutes / 60.0
    ot_hrs = ot_minutes / 60.0
    total_hrs = (reg_minutes + ot_minutes) / 60.0
    b.add_paragraph(
        f"Summary Totals:   Regular Hours: {reg_hrs:.1f}   |   Overtime Hours: {ot_hrs:.1f}   |   Total Hours Worked: {total_hrs:.1f}",
        fontname="hebo", fontsize=9.5, space_after=14.0, color=BLACK,
    )

    # Approval table with drawn checkboxes (exactly one checked)
    b.add_heading("Supervisor Approval", level=1, fontname="hebo",
                  fontsize=11.5, space_before=0.0, space_after=6.0)

    approval_rows = [
        ["Decision", "Selection"],
        ["Approved", {"text": "", "checkbox": {"checked": True, "kind": "drawn", "size": 10.0}}],
        ["Rejected", {"text": "", "checkbox": {"checked": False, "kind": "drawn", "size": 10.0}}],
        ["Needs review", {"text": "", "checkbox": {"checked": False, "kind": "drawn", "size": 10.0}}],
    ]
    b.add_table(
        rows=approval_rows,
        col_widths=[220.0, 100.0],
        header_rows=1,
        merges=[],
        caption=None,
        col_aligns=["left", "center"],
        style="grid",
        fontsize=9.5,
        header_font="hebo",
        body_font="helv",
        pad_x=6.0,
        pad_y=5.0,
        allow_page_break=False,
        space_after=24.0,
    )

    # Signature line
    b.add_paragraph("Supervisor: ____________", fontname="helv", fontsize=10.0, space_after=6.0)
    b.add_paragraph("Date: October 21, 2024", fontname="helv", fontsize=9.5, space_after=0.0, color=DARK_GREY)

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 4. event_agenda.pdf (2 pages, A4)
# ---------------------------------------------------------------------------
def build_event_agenda(output_dir):
    b = DocumentBuilder(
        filename="event_agenda.pdf",
        page_size=A4_SIZE,
        title="Annual Cloud Architecture Summit 2025",
        has_footer=False,
    )

    # All headings styled by font size only (regular helv, NOT bold)
    b.add_heading("Annual Cloud Architecture Summit 2025", level=0, fontname="helv",
                  fontsize=20.0, space_before=0.0, space_after=4.0)
    b.add_paragraph(
        "May 14-15, 2025   |   Convention Center East, Austin, Texas",
        fontname="helv", fontsize=9.5, space_after=12.0, color=DARK_GREY,
    )

    # Page 1: Day 1
    b.add_heading("Day 1: Core Infrastructure and Reliability", level=1, fontname="helv",
                  fontsize=15.0, space_before=2.0, space_after=6.0)
    b.add_heading("Morning and Afternoon Schedule", level=2, fontname="helv",
                  fontsize=12.0, space_before=0.0, space_after=6.0)

    day1_rows = [
        ["Time", "Session", "Speaker", "Room"],
        ["08:30 - 09:15", "Registration and Welcome Coffee", "Conference Host Team", "Main Atrium"],
        ["09:15 - 10:15", "Keynote: Designing Multi-Region Active-Active Systems", "Dr. Maya Lin", "Grand Hall A"],
        ["10:30 - 11:30", "Zero-Downtime Database Migrations at Petabyte Scale", "Tomasz Kowalski", "Room 201"],
        ["11:45 - 12:30", "Observability Pipelines with OpenTelemetry", "Priya Subramanian", "Room 204"],
        ["12:30 - 13:45", "Networking Lunch and Partner Expo", "All Attendees", "Exhibition Floor"],
        ["13:45 - 14:45", "Chaos Engineering Beyond Synthetic Fault Injection", "Marcus Vance", "Grand Hall A"],
        ["15:00 - 16:00", "Kubernetes Cost Governance for Platform Teams", "Hannah Lindqvist", "Room 201"],
        ["16:15 - 17:00", "Panel: Incident Postmortems That Change Culture", "Moderator: David Chen", "Grand Hall A"],
    ]

    b.add_table(
        rows=day1_rows,
        col_widths=[76.0, 201.0, 122.0, 88.0],
        header_rows=1,
        merges=[],
        caption="Table 1: Day 1 sessions",
        col_aligns=["left", "left", "left", "left"],
        style="zebra_borderless",
        fontsize=8.8,
        header_font="hebo",
        body_font="helv",
        pad_x=5.0,
        pad_y=4.5,
        allow_page_break=False,
        space_after=14.0,
    )

    # Day 1 speaker notes (includes second-level bullet list indented further with "–")
    b.add_heading("Day 1 Speaker Notes", level=2, fontname="helv",
                  fontsize=12.0, space_before=2.0, space_after=6.0)

    b.add_list_item(
        "Dr. Maya Lin will distribute architecture reference blueprints after the morning keynote via the attendee portal.",
        label=None, bullet_char="\u2022", indent=10.0, fontsize=9.3, space_after=4.0,
    )
    b.add_list_item(
        "Tomasz Kowalski's database migration session includes live benchmark walk-throughs covering three failure scenarios:",
        label=None, bullet_char="\u2022", indent=10.0, fontsize=9.3, space_after=3.0,
    )
    # Level 2 bullets indented further with en-dash "–"
    b.add_list_item(
        "Cross-region replication lag spikes during peak checkout traffic.",
        label=None, bullet_char="\u2013", indent=28.0, fontsize=9.1, space_after=2.5,
    )
    b.add_list_item(
        "Dual-write consistency checks and automated rollback triggers.",
        label=None, bullet_char="\u2013", indent=28.0, fontsize=9.1, space_after=2.5,
    )
    b.add_list_item(
        "Schema lock contention mitigation on high-throughput ledger tables.",
        label=None, bullet_char="\u2013", indent=28.0, fontsize=9.1, space_after=4.0,
    )
    b.add_list_item(
        "Priya Subramanian requests that attendees bring a laptop if they wish to inspect the sample OpenTelemetry collector configuration.",
        label=None, bullet_char="\u2022", indent=10.0, fontsize=9.3, space_after=4.0,
    )
    b.add_list_item(
        "Marcus Vance's chaos engineering talk will reserve the final fifteen minutes for audience questions on game-day scheduling.",
        label=None, bullet_char="\u2022", indent=10.0, fontsize=9.3, space_after=4.0,
    )

    # Page 2: Day 2
    b.new_page()

    b.add_heading("Day 2: Data Platforms and Security", level=1, fontname="helv",
                  fontsize=15.0, space_before=0.0, space_after=6.0)
    b.add_heading("Workshop and Breakout Schedule", level=2, fontname="helv",
                  fontsize=12.0, space_before=0.0, space_after=6.0)

    day2_rows = [
        ["Time", "Session", "Speaker", "Room"],
        ["09:00 - 10:00", "Streaming Lakehouse Architectures in Production", "Sofia Alvarez", "Grand Hall A"],
        ["10:15 - 11:15", "Zero-Trust Service Meshes and Workload Identity", "Kenji Takahashi", "Room 201"],
        ["11:30 - 12:30", "Automated Supply-Chain Signing with Sigstore", "Claire Beaumont", "Room 204"],
        ["12:30 - 13:30", "Lunch Break and Lightning Demos", "Community Speakers", "Exhibition Floor"],
        ["13:30 - 14:45", "Hands-On Lab: Policy-as-Code with OPA", "Nikhil Rao", "Lab Suite B"],
        ["15:00 - 16:00", "Practical Encryption Key Rotation Without Outages", "Olivia Brooks", "Room 201"],
        ["16:15 - 17:00", "Closing Remarks and Architecture Awards", "Summit Committee", "Grand Hall A"],
    ]

    b.add_table(
        rows=day2_rows,
        col_widths=[76.0, 201.0, 122.0, 88.0],
        header_rows=1,
        merges=[],
        caption="Table 2: Day 2 sessions",
        col_aligns=["left", "left", "left", "left"],
        style="zebra_borderless",
        fontsize=8.8,
        header_font="hebo",
        body_font="helv",
        pad_x=5.0,
        pad_y=4.5,
        allow_page_break=False,
        space_after=14.0,
    )

    b.add_heading("Day 2 Speaker Notes", level=2, fontname="helv",
                  fontsize=12.0, space_before=2.0, space_after=6.0)

    day2_notes = [
        "Sofia Alvarez will share anonymized query latency metrics from a 120-terabyte streaming ingestion deployment.",
        "Kenji Takahashi's workload identity session assumes basic familiarity with mutual TLS certificates and SPIFFE IDs.",
        "Nikhil Rao's Policy-as-Code lab seats sixty participants on a first-come basis; sandbox credentials are printed on seat cards.",
        "Olivia Brooks will publish the Terraform key-rotation module immediately following the closing remarks.",
    ]
    for note in day2_notes:
        b.add_list_item(note, label=None, bullet_char="\u2022", indent=10.0,
                        fontsize=9.3, space_after=4.0)

    b.add_heading("Venue Logistics", level=2, fontname="helv",
                  fontsize=12.0, space_before=8.0, space_after=5.0)
    b.add_paragraph(
        "Conference badges are required for entry into all technical tracks and laboratory suites. Complimentary wireless access is provided under the network name Summit2025-Attendee, and full slide decks will be archived in the event portal for ninety days following the conference.",
        fontname="helv", fontsize=9.3, space_after=4.0,
    )

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 5. vendor_onboarding.pdf (2 pages, Letter)
# ---------------------------------------------------------------------------
def build_vendor_onboarding(output_dir):
    b = DocumentBuilder(
        filename="vendor_onboarding.pdf",
        page_size=LETTER_SIZE,
        title="Vendor Onboarding and Compliance Form",
        has_footer=True,
    )

    # Page 1
    b.add_heading("Vendor Onboarding and Compliance Form", level=0, fontname="hebo",
                  fontsize=16.5, space_before=0.0, space_after=4.0)
    b.add_paragraph(
        "Form ID: VND-2024-09   |   Corporate Procurement Operations   |   Submission Date: November 12, 2024",
        fontname="helv", fontsize=9.0, space_after=12.0, color=DARK_GREY,
    )

    # Section 1: 4-column label/value grid with lines (label, value, label, value)
    b.add_heading("Vendor Information", level=1, fontname="hebo",
                  fontsize=12.0, space_before=0.0, space_after=6.0)

    vendor_grid = [
        ["Legal Name", "Silverline Cloud Analytics Inc.", "Tax ID / EIN", "84-2917465"],
        ["DBA Name", "Silverline Analytics", "Entity Type", "Delaware C-Corporation"],
        ["Primary Contact", "Elena Rostova", "Phone Number", "+1 (415) 555-0182"],
        ["Billing Email", "ar@silverline-analytics.example", "DUNS Number", "08-419-2731"],
        ["Street Address", "650 California St, Suite 2100", "City / State / ZIP", "San Francisco, CA 94108"],
        ["Payment Terms", "Net 30 Days", "Settlement Currency", "USD ($)"],
        ["Depository Bank", "First Pacific Business Bank", "ACH Routing No.", "121140399"],
    ]

    grid_styles = {}
    for r_idx in range(len(vendor_grid)):
        grid_styles[(r_idx, 0)] = {"font": "hebo", "fill": SUBTLE_FILL}
        grid_styles[(r_idx, 2)] = {"font": "hebo", "fill": SUBTLE_FILL}

    b.add_table(
        rows=vendor_grid,
        col_widths=[94.0, 158.0, 96.0, 156.0],
        header_rows=0,
        merges=[],
        caption=None,
        col_aligns=["left", "left", "left", "left"],
        style="grid",
        fontsize=8.8,
        header_font="hebo",
        body_font="helv",
        pad_x=5.0,
        pad_y=5.0,
        allow_page_break=False,
        space_after=14.0,
        cell_styles=grid_styles,
    )

    b.add_heading("Onboarding Scope and Settlement Policy", level=1, fontname="hebo",
                  fontsize=12.0, space_before=2.0, space_after=5.0)
    b.add_paragraph(
        "All new suppliers must complete vendor registration and submit mandatory tax, banking, insurance, and information security artifacts prior to issuance of the first purchase order. Electronic invoices must reference an active purchase order number and match the contracted unit pricing.",
        fontname="helv", fontsize=9.5, space_after=8.0,
    )
    b.add_paragraph(
        "Approved invoices are settled via automated clearing house transfer on the next scheduled payment run following maturity of the agreed Net 30 payment term. Any modification to remittance instructions or depository bank details requires secondary callback verification with the vendor's finance officer.",
        fontname="helv", fontsize=9.5, space_after=12.0,
    )

    b.add_heading("Audit and Review Schedule", level=1, fontname="hebo",
                  fontsize=12.0, space_before=2.0, space_after=5.0)
    b.add_paragraph(
        "Vendor compliance records are reviewed annually by Procurement Risk Management. Suppliers handling confidential customer or operational datasets must maintain current independent security attestations and notify our security team within 48 hours of any confirmed data incident.",
        fontname="helv", fontsize=9.5, space_after=8.0,
    )

    # Page 2: Compliance checklist table with AcroForm checkbox widgets + Declaration
    b.new_page()

    b.add_heading("Compliance Documentation Checklist", level=1, fontname="hebo",
                  fontsize=12.0, space_before=0.0, space_after=4.0)
    b.add_paragraph(
        "Mark each compliance requirement that has been uploaded to the supplier onboarding portal.",
        fontname="helv", fontsize=9.2, space_after=8.0, color=DARK_GREY,
    )

    compliance_items = [
        ("Signed IRS Form W-9 (or W-8BEN-E for non-US entities)", True),
        ("Certificate of Commercial General Liability Insurance ($2,000,000 aggregate)", True),
        ("SOC 2 Type II Audit Report or ISO/IEC 27001 Certificate", False),
        ("Executed Master Services Agreement (MSA)", True),
        ("Data Processing Addendum (DPA) and Subprocessor List", True),
        ("Voided Check or Bank Account Verification Letter", True),
        ("Workers Compensation Insurance Certificate", False),
        ("Anti-Bribery and Supplier Code of Conduct Acknowledgment", True),
        ("Completed Vendor Information Security Questionnaire", False),
        ("Business Continuity and Disaster Recovery Summary", True),
    ]

    checklist_rows = [["Requirement", "Provided"]]
    for req_text, is_checked in compliance_items:
        checklist_rows.append([
            req_text,
            {"text": "", "checkbox": {"checked": is_checked, "kind": "widget", "size": 11.0}},
        ])

    b.add_table(
        rows=checklist_rows,
        col_widths=[414.0, 90.0],
        header_rows=1,
        merges=[],
        caption=None,
        col_aligns=["left", "center"],
        style="grid",
        fontsize=9.0,
        header_font="hebo",
        body_font="helv",
        pad_x=6.0,
        pad_y=5.5,
        allow_page_break=False,
        space_after=16.0,
    )

    # Declaration paragraph
    b.add_heading("Vendor Declaration", level=1, fontname="hebo",
                  fontsize=12.0, space_before=2.0, space_after=6.0)
    b.add_paragraph(
        "The undersigned authorized representative certifies that all legal, tax, banking, and compliance information provided in this Vendor Onboarding and Compliance Form is accurate and complete as of the submission date. The vendor agrees to notify Corporate Procurement Operations in writing within fifteen business days of any material change in corporate ownership, tax classification, insurance coverage, or remittance banking details.",
        fontname="helv", fontsize=9.4, space_after=8.0,
    )
    b.add_paragraph(
        "By submitting this form, the vendor acknowledges compliance with all applicable anti-corruption, export control, labor, and data protection statutes governing the contracted services.",
        fontname="helv", fontsize=9.4, space_after=14.0,
    )
    b.add_paragraph(
        "Authorized Signatory: Elena Rostova   |   Title: Vice President of Finance   |   Date: November 12, 2024",
        fontname="hebo", fontsize=9.3, space_after=0.0,
    )

    b.save(output_dir)


def main():
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_bench_h.py OUTPUT_DIR\n")
        sys.exit(1)

    output_dir = sys.argv[1]
    os.makedirs(output_dir, exist_ok=True)

    build_bank_statement(output_dir)
    build_packing_list(output_dir)
    build_employee_timesheet(output_dir)
    build_event_agenda(output_dir)
    build_vendor_onboarding(output_dir)


if __name__ == "__main__":
    main()
