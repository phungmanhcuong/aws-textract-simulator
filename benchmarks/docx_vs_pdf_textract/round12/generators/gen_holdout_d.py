#!/usr/bin/env python3
"""Generate realistic deterministic test PDFs and matching ground-truth JSONs."""

from decimal import Decimal
import json
import os
import sys
import pymupdf


FIXED_CREATION_DATE = "D:20250115090000Z"
MARGIN_X = 54.0
MARGIN_TOP = 54.0
MARGIN_BOTTOM = 54.0

BLACK = (0.0, 0.0, 0.0)
DARK_GREY = (0.25, 0.25, 0.25)
MID_GREY = (0.45, 0.45, 0.45)
RULE_GREY = (0.72, 0.72, 0.72)
HEADER_FILL_GRID = (0.91, 0.93, 0.95)
HEADER_FILL_BAND = (0.86, 0.88, 0.90)
TOTAL_FILL = (0.95, 0.96, 0.97)


def normalize_text(text):
    return " ".join(text.split())


def wrap_text(text, fontname, fontsize, max_width):
    normalized = normalize_text(text)
    if not normalized:
        return [""]
    words = normalized.split(" ")
    lines = []
    current = words[0]
    for word in words[1:]:
        candidate = current + " " + word
        if pymupdf.get_text_length(candidate, fontname=fontname, fontsize=fontsize) <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def format_currency(amount):
    return f"${amount:,.2f}"


def format_variance(value):
    if value > 0:
        return f"+{value}"
    return str(value)


class PDFTruthBuilder:
    """Draws PDF content with PyMuPDF while recording matching ground truth."""

    def __init__(self, filename, paper_name, title_meta, subject_meta, footer_space=0.0):
        self.filename = filename
        self.width, self.height = pymupdf.paper_size(paper_name)
        self.margin_x = MARGIN_X
        self.margin_top = MARGIN_TOP
        self.margin_bottom = MARGIN_BOTTOM
        self.footer_space = footer_space
        self.usable_width = self.width - 2.0 * self.margin_x
        self.content_bottom = self.height - self.margin_bottom - self.footer_space

        self.doc = pymupdf.open()
        self.title_meta = title_meta
        self.subject_meta = subject_meta
        self.page = None
        self.y = self.margin_top
        self.new_page()

        self.truth = {
            "document": filename,
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
        }

    def new_page(self):
        self.page = self.doc.new_page(width=self.width, height=self.height)
        self.y = self.margin_top
        return self.page

    def ensure_space(self, needed_height):
        if self.y + needed_height > self.content_bottom:
            self.new_page()

    def add_spacer(self, height):
        self.y += height

    def draw_rule(self, color=RULE_GREY, width=0.6, space_before=4.0, space_after=8.0):
        self.y += space_before
        self.page.draw_line(
            (self.margin_x, self.y),
            (self.width - self.margin_x, self.y),
            color=color,
            width=width,
        )
        self.y += space_after

    def draw_lines(self, lines, fontname="helv", fontsize=10.0, line_height=None,
                   color=BLACK, x=None, space_after=0.0):
        if line_height is None:
            line_height = fontsize * 1.38
        start_x = self.margin_x if x is None else x
        for line in lines:
            self.ensure_space(line_height)
            baseline = self.y + fontsize * 0.82
            self.page.insert_text(
                (start_x, baseline),
                line,
                fontname=fontname,
                fontsize=fontsize,
                color=color,
            )
            self.y += line_height
        self.y += space_after

    def add_heading(self, text, level, fontname="hebo", fontsize=14.0,
                    line_height=None, space_before=10.0, space_after=6.0, color=BLACK):
        clean = normalize_text(text)
        if line_height is None:
            line_height = fontsize * 1.30
        lines = wrap_text(clean, fontname, fontsize, self.usable_width)
        block_h = len(lines) * line_height + space_after
        if self.y > self.margin_top:
            if self.y + space_before + block_h > self.content_bottom:
                self.new_page()
            else:
                self.y += space_before
        else:
            self.ensure_space(block_h)

        for line in lines:
            baseline = self.y + fontsize * 0.82
            self.page.insert_text(
                (self.margin_x, baseline),
                line,
                fontname=fontname,
                fontsize=fontsize,
                color=color,
            )
            self.y += line_height
        self.y += space_after
        self.truth["headings"].append({"text": clean, "level": level})

    def add_paragraph(self, text, fontname="helv", fontsize=10.0,
                      line_height=None, space_after=7.0, color=BLACK, x=None, max_width=None):
        clean = normalize_text(text)
        if line_height is None:
            line_height = fontsize * 1.38
        start_x = self.margin_x if x is None else x
        avail_w = (self.width - self.margin_x - start_x) if max_width is None else max_width
        lines = wrap_text(clean, fontname, fontsize, avail_w)
        self.draw_lines(
            lines,
            fontname=fontname,
            fontsize=fontsize,
            line_height=line_height,
            color=color,
            x=start_x,
            space_after=space_after,
        )
        return lines

    def add_label_value(self, label, value, label_font="hebo", value_font="helv",
                        fontsize=10.0, line_height=15.0, space_after=0.0):
        clean_label = normalize_text(label)
        clean_value = normalize_text(value)
        label_prefix = clean_label + " "
        label_w = pymupdf.get_text_length(label_prefix, fontname=label_font, fontsize=fontsize)
        first_max_w = self.usable_width - label_w
        value_lines = wrap_text(clean_value, value_font, fontsize, first_max_w)
        self.ensure_space(len(value_lines) * line_height)

        first_baseline = self.y + fontsize * 0.82
        self.page.insert_text(
            (self.margin_x, first_baseline),
            label_prefix,
            fontname=label_font,
            fontsize=fontsize,
            color=BLACK,
        )
        for idx, vline in enumerate(value_lines):
            baseline = self.y + fontsize * 0.82
            vx = self.margin_x + label_w
            self.page.insert_text(
                (vx, baseline),
                vline,
                fontname=value_font,
                fontsize=fontsize,
                color=BLACK,
            )
            self.y += line_height
        self.y += space_after

    def add_list_item(self, text, label=None, fontname="helv", fontsize=10.0,
                      line_height=14.0, indent=12.0, label_gap=16.0, space_after=4.5):
        clean = normalize_text(text)
        text_x = self.margin_x + indent + label_gap
        max_w = self.width - self.margin_x - text_x
        lines = wrap_text(clean, fontname, fontsize, max_w)
        self.ensure_space(len(lines) * line_height + space_after)

        marker = "\u2022" if label is None else label
        marker_font = "helv" if label is None else fontname
        first_baseline = self.y + fontsize * 0.82
        self.page.insert_text(
            (self.margin_x + indent, first_baseline),
            marker,
            fontname=marker_font,
            fontsize=fontsize,
            color=BLACK,
        )
        for line in lines:
            baseline = self.y + fontsize * 0.82
            self.page.insert_text(
                (text_x, baseline),
                line,
                fontname=fontname,
                fontsize=fontsize,
                color=BLACK,
            )
            self.y += line_height
        self.y += space_after
        self.truth["list_items"].append({"text": clean, "label": label})

    def draw_checkbox_at(self, x0, y0, size, checked, in_table):
        rect = pymupdf.Rect(x0, y0, x0 + size, y0 + size)
        self.page.draw_rect(rect, color=BLACK, fill=None, width=0.9)
        if checked:
            inset = size * 0.20
            self.page.draw_line(
                (x0 + inset, y0 + inset),
                (x0 + size - inset, y0 + size - inset),
                color=BLACK,
                width=1.1,
            )
            self.page.draw_line(
                (x0 + inset, y0 + size - inset),
                (x0 + size - inset, y0 + inset),
                color=BLACK,
                width=1.1,
            )
        self.truth["checkboxes"].append(
            {
                "checked": bool(checked),
                "in_table": bool(in_table),
                "kind": "drawn",
            }
        )

    def add_inline_checkbox_row(self, lead_label, options, lead_font="hebo",
                                label_font="helv", fontsize=10.0, box_size=10.0,
                                space_after=10.0):
        """Draw a single horizontal line with a lead label and inline drawn checkboxes."""
        row_h = max(fontsize * 1.5, box_size + 6.0)
        self.ensure_space(row_h)
        baseline = self.y + fontsize * 0.90
        box_y0 = baseline - box_size * 0.82

        cursor_x = self.margin_x
        lead_text = normalize_text(lead_label)
        self.page.insert_text(
            (cursor_x, baseline),
            lead_text,
            fontname=lead_font,
            fontsize=fontsize,
            color=BLACK,
        )
        cursor_x += pymupdf.get_text_length(lead_text, fontname=lead_font, fontsize=fontsize) + 16.0

        for opt_label, is_checked in options:
            self.draw_checkbox_at(cursor_x, box_y0, box_size, is_checked, in_table=False)
            cursor_x += box_size + 6.0
            clean_opt = normalize_text(opt_label)
            self.page.insert_text(
                (cursor_x, baseline),
                clean_opt,
                fontname=label_font,
                fontsize=fontsize,
                color=BLACK,
            )
            cursor_x += pymupdf.get_text_length(clean_opt, fontname=label_font, fontsize=fontsize) + 26.0

        self.y += row_h + space_after

    def add_table(self, rows, col_widths, col_aligns, header_rows=1, style="grid",
                  merges=None, caption=None, caption_font="heit", caption_size=10.0,
                  header_font="hebo", body_font="helv", fontsize=9.5, line_height=13.0,
                  pad_x=6.0, pad_y=5.5, min_row_height=24.0, header_height=24.0,
                  header_fill=HEADER_FILL_GRID, bold_rows=None, row_fills=None,
                  checkbox_cells=None, space_after=12.0):
        """Draw a table with optional page-splitting, repeated headers, merges, and checkboxes."""
        merges = [] if merges is None else [list(m) for m in merges]
        bold_rows = set() if bold_rows is None else set(bold_rows)
        row_fills = {} if row_fills is None else dict(row_fills)
        checkbox_cells = {} if checkbox_cells is None else dict(checkbox_cells)

        num_rows = len(rows)
        num_cols = len(col_widths)

        merge_map = {}
        covered = set()
        for r, c, rs, cs in merges:
            merge_map[(r, c)] = (rs, cs)
            for rr in range(r, r + rs):
                for cc in range(c, c + cs):
                    if (rr, cc) != (r, c):
                        covered.add((rr, cc))

        col_x = [self.margin_x]
        for w in col_widths:
            col_x.append(col_x[-1] + w)
        table_x0 = col_x[0]
        table_x1 = col_x[-1]

        truth_cells = []
        wrapped_grid = []
        row_heights = []

        for r in range(num_rows):
            is_header = r < header_rows
            is_bold = is_header or (r in bold_rows)
            font_for_row = header_font if is_bold else body_font
            truth_row = []
            wrapped_row = []
            max_lines = 1

            for c in range(num_cols):
                if (r, c) in covered:
                    truth_row.append(None)
                    wrapped_row.append(None)
                    continue

                if (r, c) in checkbox_cells:
                    truth_row.append("")
                    wrapped_row.append([])
                    continue

                raw_val = rows[r][c]
                clean_val = "" if raw_val is None else normalize_text(str(raw_val))
                truth_row.append(clean_val)

                _, cs = merge_map.get((r, c), (1, 1))
                cell_w = col_x[c + cs] - col_x[c]
                max_w = max(10.0, cell_w - 2.0 * pad_x)
                lines = wrap_text(clean_val, font_for_row, fontsize, max_w) if clean_val else []
                wrapped_row.append(lines)
                if len(lines) > max_lines:
                    max_lines = len(lines)

            truth_cells.append(truth_row)
            wrapped_grid.append(wrapped_row)
            base_min = header_height if is_header else min_row_height
            needed_h = max(base_min, max_lines * line_height + 2.0 * pad_y)
            row_heights.append(needed_h)

        clean_caption = normalize_text(caption) if caption is not None else None
        self.truth["tables"].append(
            {
                "caption": clean_caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": merges,
            }
        )

        # Ensure caption + header + first body row fit together before starting.
        initial_needed = sum(row_heights[: min(num_rows, header_rows + 1)])
        if clean_caption is not None:
            initial_needed += caption_size * 1.35 + 4.0
        self.ensure_space(initial_needed)

        if clean_caption is not None:
            cap_lines = wrap_text(clean_caption, caption_font, caption_size, self.usable_width)
            self.draw_lines(
                cap_lines,
                fontname=caption_font,
                fontsize=caption_size,
                line_height=caption_size * 1.35,
                color=BLACK,
                space_after=4.0,
            )

        def draw_single_row(r_idx, y_top, is_last_on_page=False):
            r_h = row_heights[r_idx]
            y_bot = y_top + r_h
            is_header = r_idx < header_rows
            is_bold = is_header or (r_idx in bold_rows)
            font_for_row = header_font if is_bold else body_font
            fill_color = header_fill if is_header else row_fills.get(r_idx)

            if fill_color is not None:
                self.page.draw_rect(
                    pymupdf.Rect(table_x0, y_top, table_x1, y_bot),
                    color=None,
                    fill=fill_color,
                    width=0.0,
                )

            for c_idx in range(num_cols):
                if (r_idx, c_idx) in covered:
                    continue
                _, cs = merge_map.get((r_idx, c_idx), (1, 1))
                cx0 = col_x[c_idx]
                cx1 = col_x[c_idx + cs]
                cell_w = cx1 - cx0

                if style == "grid":
                    self.page.draw_rect(
                        pymupdf.Rect(cx0, y_top, cx1, y_bot),
                        color=DARK_GREY,
                        fill=None,
                        width=0.6,
                    )

                if (r_idx, c_idx) in checkbox_cells:
                    box_size = 10.0
                    bx = cx0 + (cell_w - box_size) / 2.0
                    by = y_top + (r_h - box_size) / 2.0
                    self.draw_checkbox_at(
                        bx, by, box_size, checkbox_cells[(r_idx, c_idx)], in_table=True
                    )
                    continue

                lines = wrapped_grid[r_idx][c_idx]
                if not lines:
                    continue

                align = "right" if (r_idx in bold_rows and cs > 1) else col_aligns[c_idx]
                text_block_h = len(lines) * line_height
                if len(lines) == 1:
                    first_top = y_top + (r_h - line_height) / 2.0
                else:
                    first_top = y_top + pad_y

                for line_i, line in enumerate(lines):
                    lw = pymupdf.get_text_length(line, fontname=font_for_row, fontsize=fontsize)
                    if align == "right":
                        tx = cx1 - pad_x - lw
                    elif align == "center":
                        tx = cx0 + (cell_w - lw) / 2.0
                    else:
                        tx = cx0 + pad_x
                    ty = first_top + line_i * line_height + fontsize * 0.85
                    self.page.insert_text(
                        (tx, ty),
                        line,
                        fontname=font_for_row,
                        fontsize=fontsize,
                        color=BLACK,
                    )

            if style == "horizontal":
                if is_header and r_idx == 0:
                    self.page.draw_line(
                        (table_x0, y_top), (table_x1, y_top), color=MID_GREY, width=0.7
                    )
                if is_header:
                    self.page.draw_line(
                        (table_x0, y_bot), (table_x1, y_bot), color=DARK_GREY, width=0.9
                    )
                else:
                    line_color = MID_GREY if is_last_on_page else RULE_GREY
                    line_w = 0.8 if is_last_on_page else 0.55
                    self.page.draw_line(
                        (table_x0, y_bot), (table_x1, y_bot), color=line_color, width=line_w
                    )

            return y_bot

        def draw_headers():
            for hr in range(header_rows):
                self.y = draw_single_row(hr, self.y, is_last_on_page=False)

        draw_headers()

        for r in range(header_rows, num_rows):
            if self.y + row_heights[r] > self.content_bottom:
                self.new_page()
                draw_headers()
            next_splits = (r + 1 < num_rows) and (
                self.y + row_heights[r] + row_heights[r + 1] > self.content_bottom
            )
            is_last = (r == num_rows - 1) or next_splits
            self.y = draw_single_row(r, self.y, is_last_on_page=is_last)

        self.y += space_after
        return wrapped_grid

    def add_page_footers(self, fontname="helv", fontsize=9.0):
        total = len(self.doc)
        rule_y = self.height - self.margin_bottom - 13.0
        baseline_y = self.height - self.margin_bottom
        for idx, page in enumerate(self.doc, start=1):
            page.draw_line(
                (self.margin_x, rule_y),
                (self.width - self.margin_x, rule_y),
                color=RULE_GREY,
                width=0.5,
            )
            text = f"Page {idx} of {total}"
            tw = pymupdf.get_text_length(text, fontname=fontname, fontsize=fontsize)
            tx = (self.width - tw) / 2.0
            page.insert_text(
                (tx, baseline_y),
                text,
                fontname=fontname,
                fontsize=fontsize,
                color=MID_GREY,
            )

    def save(self, output_dir):
        self.doc.set_metadata(
            {
                "title": self.title_meta,
                "author": "Holdout Generator D",
                "subject": self.subject_meta,
                "keywords": "",
                "creator": "gen_holdout_d.py",
                "producer": "PyMuPDF",
                "creationDate": FIXED_CREATION_DATE,
                "modDate": FIXED_CREATION_DATE,
            }
        )
        base_name = os.path.splitext(self.filename)[0]
        pdf_path = os.path.join(output_dir, self.filename)
        truth_path = os.path.join(output_dir, base_name + ".truth.json")

        self.doc.save(pdf_path, garbage=3, deflate=True, no_new_id=True)
        page_count = len(self.doc)
        self.doc.close()

        with open(truth_path, "w", encoding="utf-8") as fh:
            json.dump(self.truth, fh, ensure_ascii=False, indent=1)
            fh.write("\n")

        return page_count


def build_tax_invoice(output_dir):
    data = {
        "letterhead": [
            "Harbourline Industrial Supply Pty Ltd",
            "Level 4, 218 Clarence Street, Sydney NSW 2000, Australia",
            "ABN 47 612 849 305 | Phone: +61 2 9044 7210 | accounts@harbourlinesupply.com.au",
        ],
        "title": "TAX INVOICE",
        "meta": [
            ("Invoice Number:", "INV-2025-0418"),
            ("Invoice Date:", "14 March 2025"),
            ("Due Date:", "13 April 2025"),
            ("Purchase Order:", "PO-88412"),
        ],
        "buyer_heading": "Bill To",
        "buyer_lines": [
            "Bayside Civil Engineering Pty Ltd",
            "Attn: Accounts Payable",
            "74 Industrial Avenue, Port Melbourne VIC 3207, Australia",
            "ABN 83 509 214 672",
        ],
        "items": [
            ("1", "Galvanised steel anchor bolts M16 x 200mm (box of 50)", 12, Decimal("85.00")),
            ("2", "Heavy-duty safety barrier mesh 1.2m x 50m roll", 8, Decimal("145.00")),
            ("3", "Stainless steel hose clamps 50-70mm (pack of 25)", 15, Decimal("42.00")),
            ("4", "High-visibility reflective traffic cones 700mm", 40, Decimal("24.50")),
            ("5", "Industrial concrete sealant 20L drum", 6, Decimal("210.00")),
            ("6", "On-site freight and pallet delivery to Port Melbourne", 1, Decimal("180.00")),
        ],
        "gst_rate": Decimal("0.10"),
        "payment_heading": "Payment Terms",
        "payment_terms": (
            "Payment is due within 30 calendar days of the invoice date by electronic funds "
            "transfer to Harbourline Industrial Supply Pty Ltd, BSB 062-000, Account 1489 3320. "
            "Please quote invoice number INV-2025-0418 as the remittance reference and email "
            "remittance advice to accounts@harbourlinesupply.com.au. Overdue balances may incur "
            "a late payment administration fee of 1.5% per month."
        ),
    }

    builder = PDFTruthBuilder(
        filename="tax_invoice.pdf",
        paper_name="a4",
        title_meta=data["title"],
        subject_meta="Tax Invoice INV-2025-0418",
    )

    builder.draw_lines(data["letterhead"], fontname="helv", fontsize=9.5, line_height=13.5, color=DARK_GREY)
    builder.draw_rule(color=RULE_GREY, width=0.7, space_before=4.0, space_after=12.0)

    builder.add_heading(data["title"], level=0, fontname="hebo", fontsize=18.0, space_before=0.0, space_after=10.0)

    for label, value in data["meta"]:
        builder.add_label_value(label, value, label_font="hebo", value_font="helv", fontsize=10.0, line_height=14.5)

    builder.add_heading(data["buyer_heading"], level=1, fontname="hebo", fontsize=12.0, space_before=12.0, space_after=4.0)
    builder.draw_lines(data["buyer_lines"], fontname="helv", fontsize=10.0, line_height=14.5, space_after=14.0)

    table_rows = [["No.", "Description", "Qty", "Unit price", "GST", "Total"]]
    grand_total = Decimal("0.00")
    for no_str, desc, qty, unit_price in data["items"]:
        net = (Decimal(qty) * unit_price).quantize(Decimal("0.01"))
        gst = (net * data["gst_rate"]).quantize(Decimal("0.01"))
        line_total = net + gst
        grand_total += line_total
        table_rows.append(
            [
                no_str,
                desc,
                str(qty),
                format_currency(unit_price),
                format_currency(gst),
                format_currency(line_total),
            ]
        )

    total_row_idx = len(table_rows)
    table_rows.append(["Grand total", None, None, None, None, format_currency(grand_total)])

    builder.add_table(
        rows=table_rows,
        col_widths=[32.0, 205.0, 38.0, 74.0, 64.0, 74.0],
        col_aligns=["center", "left", "right", "right", "right", "right"],
        header_rows=1,
        style="grid",
        merges=[[total_row_idx, 0, 1, 5]],
        caption=None,
        fontsize=9.5,
        line_height=13.0,
        pad_x=6.0,
        pad_y=5.5,
        min_row_height=24.0,
        header_height=24.0,
        header_fill=HEADER_FILL_GRID,
        bold_rows={total_row_idx},
        row_fills={total_row_idx: TOTAL_FILL},
        space_after=14.0,
    )

    builder.add_heading(data["payment_heading"], level=1, fontname="hebo", fontsize=12.0, space_before=6.0, space_after=5.0)
    builder.add_paragraph(data["payment_terms"], fontname="helv", fontsize=10.0, line_height=14.5, space_after=0.0)

    pages = builder.save(output_dir)
    assert pages == 1, f"Expected 1 page for tax_invoice.pdf, got {pages}"


def build_site_visit_report(output_dir):
    data = {
        "title": "Site Visit Inspection Report",
        "visit_details": [
            ("Project:", "Northgate Logistics Warehouse Expansion"),
            ("Site Address:", "410 Mercer Parkway, Tacoma, WA 98421"),
            ("Visit Date:", "28 February 2025"),
            ("Inspector:", "Rachel Lin, Senior Structural Engineer"),
            ("Client Representative:", "David Kowalski, Facilities Director"),
            ("Weather Conditions:", "Overcast, 9 C, light wind, dry pavement"),
        ],
        "page1_sections": [
            (
                "Executive Summary",
                [
                    (
                        "A scheduled Phase 2 engineering walk-through was completed across Loading "
                        "Bay B, the east mezzanine platform, and the exterior stormwater apron to "
                        "verify readiness prior to tenant handover. Overall primary framing and "
                        "fire-suppression mains complied with approved construction drawings."
                    ),
                    (
                        "Six localized maintenance and safety items were documented during the "
                        "visit. None of the findings restrict structural occupancy, but two High "
                        "severity defects around pedestrian and forklift circulation zones should "
                        "be corrected before dock operations begin on 17 March 2025."
                    ),
                ],
            ),
            (
                "Inspection Scope and Methodology",
                [
                    (
                        "Visual inspection covered slab-on-grade expansion joints, protective bay "
                        "bollards, mezzanine guardrail assemblies, perimeter trench drains, high-bay "
                        "lighting circuits, and illuminated egress signage. Fastener torque and "
                        "recessed grate clearances were checked using calibrated hand gauges."
                    ),
                    (
                        "Each non-conforming item was logged with a unique photograph reference "
                        "and assigned a severity rating of Low, Medium, or High based on potential "
                        "worker injury risk, water ingress exposure, and expected remediation lead time."
                    ),
                ],
            ),
            (
                "Summary of Site Conditions",
                [
                    (
                        "Interior warehouse floors were swept clear and all loading dock levelers "
                        "were parked in the neutral stowed position, allowing unobstructed access "
                        "to anchor plates and perimeter curbing. Exterior paving was dry throughout "
                        "the two-hour inspection window."
                    ),
                    (
                        "Facility staff confirmed that temporary contractor trailers will clear the "
                        "west yard by 5 March 2025, providing full vehicle access for concrete joint "
                        "sealing and bollard re-anchoring crews."
                    ),
                ],
            ),
        ],
        "obs_heading": "Inspection Observations",
        "obs_intro": (
            "The table below records each physical defect or compliance item identified "
            "during the walk-through along with its severity rating and photograph reference."
        ),
        "obs_caption": "Table 1: Site Inspection Observations",
        "observations": [
            (
                "1",
                "Hairline shrinkage cracks up to 2 mm wide along the west loading apron expansion "
                "joint; seal with flexible polyurethane elastomer before winter rain.",
                "Medium",
                "IMG-014",
            ),
            (
                "2",
                "Protective yellow steel bollards at Bay B-03 show impact deformation near base "
                "bolts and require re-anchoring to maintain forklift clearance.",
                "High",
                "IMG-019",
            ),
            (
                "3",
                "Stormwater trench grate outside Door 4 is seated 15 mm below grade, creating a "
                "trip hazard for pallet jack operators during shift changes.",
                "High",
                "IMG-023",
            ),
            (
                "4",
                "Mezzanine guardrail mid-rail near Staircase 2 is missing two locknuts on the "
                "east stanchion; tighten and replace with grade-8 fasteners.",
                "Medium",
                "IMG-028",
            ),
            (
                "5",
                "Overhead LED high-bay fixture over Aisle 6 flickers intermittently during "
                "warm-up and reduces floor illuminance below warehouse safety thresholds.",
                "Low",
                "IMG-031",
            ),
            (
                "6",
                "Emergency exit signage above the south shipping door has a dim battery backup "
                "indicator and failed the 30-second manual push-button test.",
                "Medium",
                "IMG-035",
            ),
        ],
        "next_steps_heading": "Next Steps",
        "next_steps_intro": "Recommended closeout actions for the facilities and general contracting teams:",
        "next_steps": [
            "Issue a priority work order to reset the Bay B-03 bollards and shim the Door 4 trench grate flush with surrounding concrete by 10 March 2025.",
            "Replace missing guardrail locknuts at Staircase 2 and verify all adjacent mezzanine railing bolts before lifting staging restrictions.",
            "Schedule an electrical technician to swap the Aisle 6 LED driver and replace the backup battery pack in the south shipping exit sign.",
            "Complete polyurethane joint sealing along the west loading apron during the next 24-hour dry weather window.",
            "Submit dated completion photographs referencing IMG-014 through IMG-035 to the structural engineer for sign-off prior to handover.",
        ],
    }

    builder = PDFTruthBuilder(
        filename="site_visit_report.pdf",
        paper_name="letter",
        title_meta=data["title"],
        subject_meta="Northgate Logistics Warehouse Site Visit Report",
        footer_space=24.0,
    )

    # Headings distinguished purely by larger font size (regular helv 19 pt title, 14.5 pt sections, 10 pt body).
    builder.add_heading(data["title"], level=0, fontname="helv", fontsize=19.0, space_before=0.0, space_after=10.0)

    for label, value in data["visit_details"]:
        builder.add_label_value(label, value, label_font="hebo", value_font="helv", fontsize=10.0, line_height=15.0)
    builder.add_spacer(6.0)

    for sec_title, paragraphs in data["page1_sections"]:
        builder.add_heading(sec_title, level=1, fontname="helv", fontsize=14.5, space_before=10.0, space_after=5.0)
        for para in paragraphs:
            builder.add_paragraph(para, fontname="helv", fontsize=10.0, line_height=14.0, space_after=6.5)

    builder.new_page()

    builder.add_heading(data["obs_heading"], level=1, fontname="helv", fontsize=14.5, space_before=0.0, space_after=5.0)
    builder.add_paragraph(data["obs_intro"], fontname="helv", fontsize=10.0, line_height=14.0, space_after=8.0)

    obs_rows = [["No.", "Observation", "Severity", "Photo ref"]]
    for row in data["observations"]:
        obs_rows.append(list(row))

    wrapped = builder.add_table(
        rows=obs_rows,
        col_widths=[36.0, 312.0, 78.0, 78.0],
        col_aligns=["center", "left", "center", "center"],
        header_rows=1,
        style="grid",
        caption=data["obs_caption"],
        caption_font="heit",
        caption_size=10.0,
        fontsize=9.5,
        line_height=13.0,
        pad_x=6.0,
        pad_y=5.5,
        min_row_height=24.0,
        header_height=24.0,
        header_fill=HEADER_FILL_GRID,
        space_after=12.0,
    )
    for r_idx in range(1, len(obs_rows)):
        obs_lines = wrapped[r_idx][1]
        assert 2 <= len(obs_lines) <= 3, f"Observation row {r_idx} wrapped to {len(obs_lines)} lines"

    builder.add_heading(data["next_steps_heading"], level=1, fontname="helv", fontsize=14.5, space_before=4.0, space_after=5.0)
    builder.add_paragraph(data["next_steps_intro"], fontname="helv", fontsize=10.0, line_height=14.0, space_after=6.0)
    for step in data["next_steps"]:
        builder.add_list_item(step, label=None, fontname="helv", fontsize=10.0, line_height=13.8, space_after=4.5)

    builder.add_page_footers(fontname="helv", fontsize=9.0)
    pages = builder.save(output_dir)
    assert pages == 2, f"Expected 2 pages for site_visit_report.pdf, got {pages}"


def build_stock_take_variance(output_dir):
    items = [
        ("SKU-1001 Hex Bolt M10 Zinc (Box)", "Aisle A-01", 140, 138),
        ("SKU-1004 Hex Nut M10 Zinc (Box)", "Aisle A-01", 165, 165),
        ("SKU-1008 Flat Washer M10 (Pack)", "Aisle A-02", 220, 224),
        ("SKU-1012 Nylon Locknut M12 (Box)", "Aisle A-02", 95, 92),
        ("SKU-1019 Anchor Stud M16 x 180mm", "Aisle A-03", 80, 80),
        ("SKU-1025 Masonry Screw 8 x 60mm", "Aisle A-03", 310, 304),
        ("SKU-1031 Copper Pipe Clip 22mm", "Aisle B-01", 190, 193),
        ("SKU-1037 Brass Ball Valve 25mm", "Aisle B-01", 64, 62),
        ("SKU-1042 PVC Elbow 90 Deg 50mm", "Aisle B-02", 240, 240),
        ("SKU-1048 PVC Coupling 50mm", "Aisle B-02", 215, 211),
        ("SKU-1053 PTFE Thread Tape 12mm", "Aisle B-03", 400, 405),
        ("SKU-1060 Silicone Sealant Clear", "Aisle B-04", 128, 125),
        ("SKU-1066 Conduit Saddle 20mm", "Aisle C-01", 350, 350),
        ("SKU-1071 Cable Gland M20 IP68", "Aisle C-01", 180, 176),
        ("SKU-1075 Junction Box 100x100mm", "Aisle C-02", 72, 74),
        ("SKU-1082 Din Rail Circuit Breaker", "Aisle C-02", 56, 56),
        ("SKU-1088 Twin Core Cable 2.5mm", "Aisle C-03", 45, 43),
        ("SKU-1094 Terminal Block 12-Way", "Aisle C-03", 130, 130),
        ("SKU-1102 LED Batten 1200mm 40W", "Aisle D-01", 48, 46),
        ("SKU-1109 Emergency Exit Sign LED", "Aisle D-01", 30, 31),
        ("SKU-1114 Motion Sensor Ceiling", "Aisle D-02", 42, 42),
        ("SKU-1120 Nitrile Gloves Size L", "Aisle E-01", 260, 252),
        ("SKU-1126 Safety Glasses Clear", "Aisle E-01", 150, 150),
        ("SKU-1133 Hi-Vis Vest Size XL", "Aisle E-02", 85, 87),
        ("SKU-1139 Earplugs Foam (Box 200)", "Aisle E-02", 60, 58),
        ("SKU-1145 Dust Mask P2 (Box 20)", "Aisle E-03", 110, 110),
        ("SKU-1151 First Aid Refill Kit", "Aisle E-03", 24, 23),
        ("SKU-1158 Heavy Packing Tape 48mm", "Aisle F-01", 320, 316),
        ("SKU-1164 Stretch Wrap 500mm Roll", "Aisle F-01", 90, 92),
        ("SKU-1170 Corrugated Carton Medium", "Aisle F-02", 450, 444),
        ("SKU-1176 Corrugated Carton Large", "Aisle F-02", 280, 280),
        ("SKU-1182 Thermal Shipping Labels", "Aisle F-03", 175, 178),
        ("SKU-1189 Pallet Strapping 15mm", "Aisle F-03", 38, 37),
        ("SKU-1194 Hydraulic Oil ISO 46 20L", "Bay G-01", 22, 22),
        ("SKU-1199 Industrial Degreaser 5L", "Bay G-02", 54, 51),
    ]
    assert len(items) == 35

    data = {
        "title": "Annual Stock-Take Variance Report",
        "subtitle": "Distribution Centre East - Physical Cycle Count | Count Date: 31 January 2025",
        "source": "Source: Warehouse Management System (WMS) Cycle Count Export #CC-2025-01, verified 31 January 2025.",
    }

    builder = PDFTruthBuilder(
        filename="stock_take_variance.pdf",
        paper_name="a4",
        title_meta=data["title"],
        subject_meta="Annual Warehouse Stock-Take Variance Report",
    )

    builder.add_heading(data["title"], level=0, fontname="hebo", fontsize=16.0, space_before=0.0, space_after=4.0)
    builder.add_paragraph(data["subtitle"], fontname="helv", fontsize=9.5, line_height=13.5, space_after=10.0, color=DARK_GREY)

    table_rows = [["Item", "Location", "Book qty", "Counted", "Variance"]]
    for item_name, location, book_qty, counted_qty in items:
        variance = counted_qty - book_qty
        table_rows.append(
            [
                item_name,
                location,
                str(book_qty),
                str(counted_qty),
                format_variance(variance),
            ]
        )

    builder.add_table(
        rows=table_rows,
        col_widths=[215.0, 82.0, 63.0, 63.0, 64.0],
        col_aligns=["left", "left", "right", "right", "right"],
        header_rows=1,
        style="horizontal",
        caption=None,
        fontsize=9.5,
        line_height=12.5,
        pad_x=6.0,
        pad_y=5.0,
        min_row_height=31.0,
        header_height=26.0,
        header_fill=HEADER_FILL_BAND,
        space_after=12.0,
    )

    builder.add_paragraph(data["source"], fontname="heit", fontsize=9.5, line_height=13.5, color=DARK_GREY, space_after=0.0)

    pages = builder.save(output_dir)
    assert pages == 2, f"Expected 2 pages for stock_take_variance.pdf, got {pages}"


def build_event_registration(output_dir):
    data = {
        "title": "Annual Operations Summit - Attendee Registration",
        "details": [
            ("Event:", "2025 Regional Operations & Supply Chain Summit"),
            ("Date:", "Thursday, 15 May 2025"),
            ("Venue:", "Harbourview Convention Centre, 88 Convention Way, Seattle, WA 98101"),
            ("Attendee:", "Jordan Patel (Operations Manager, Cascade Freight Group)"),
            ("Registration ID:", "REG-2025-1047"),
        ],
        "sessions_heading": "Session Selection",
        "sessions_intro": "Mark the checkbox in the Register column for each breakout session you plan to attend.",
        "sessions": [
            ("Opening Keynote: Resilient Supply Networks", "09:00 - 10:00", "Grand Hall A", True),
            ("Warehouse Automation and Robotics ROI", "10:15 - 11:15", "Room 204", True),
            ("Cold Chain Compliance Workshop", "10:15 - 11:15", "Room 208", False),
            ("Last-Mile Fleet Electrification Panel", "11:30 - 12:30", "Grand Hall B", True),
            ("Inventory Forecasting with Demand Signals", "13:45 - 14:45", "Room 204", False),
            ("Port Congestion and Multimodal Routing", "13:45 - 14:45", "Room 210", True),
            ("Supplier Risk Audits and ESG Reporting", "15:00 - 16:00", "Room 208", False),
            ("Closing Roundtable: 2026 Industry Outlook", "16:15 - 17:15", "Grand Hall A", False),
        ],
        "dietary_heading": "Dietary Requirements",
        "dietary_label": "Dietary preference:",
        "dietary_options": [
            ("Vegetarian", True),
            ("Vegan", False),
            ("None", False),
        ],
        "footer_note": (
            "Please send any session changes or allergy updates to events@cascadefreight.example "
            "at least 72 hours before the summit opening."
        ),
    }

    builder = PDFTruthBuilder(
        filename="event_registration.pdf",
        paper_name="letter",
        title_meta=data["title"],
        subject_meta="Attendee Registration REG-2025-1047",
    )

    builder.add_heading(data["title"], level=0, fontname="hebo", fontsize=17.0, space_before=0.0, space_after=10.0)

    for label, value in data["details"]:
        builder.add_label_value(label, value, label_font="hebo", value_font="helv", fontsize=10.0, line_height=15.0)

    builder.add_heading(data["sessions_heading"], level=1, fontname="hebo", fontsize=12.5, space_before=14.0, space_after=4.0)
    builder.add_paragraph(data["sessions_intro"], fontname="helv", fontsize=10.0, line_height=14.0, space_after=8.0)

    table_rows = [["Session", "Time", "Room", "Register"]]
    checkbox_cells = {}
    for row_idx, (session_name, time_slot, room, is_registered) in enumerate(data["sessions"], start=1):
        table_rows.append([session_name, time_slot, room, ""])
        checkbox_cells[(row_idx, 3)] = is_registered

    builder.add_table(
        rows=table_rows,
        col_widths=[240.0, 102.0, 92.0, 70.0],
        col_aligns=["left", "left", "left", "center"],
        header_rows=1,
        style="grid",
        caption=None,
        fontsize=9.5,
        line_height=13.0,
        pad_x=6.0,
        pad_y=5.5,
        min_row_height=28.0,
        header_height=24.0,
        header_fill=HEADER_FILL_GRID,
        checkbox_cells=checkbox_cells,
        space_after=16.0,
    )

    builder.add_heading(data["dietary_heading"], level=1, fontname="hebo", fontsize=12.5, space_before=4.0, space_after=6.0)
    builder.add_inline_checkbox_row(
        lead_label=data["dietary_label"],
        options=data["dietary_options"],
        lead_font="hebo",
        label_font="helv",
        fontsize=10.0,
        box_size=10.0,
        space_after=14.0,
    )

    builder.add_paragraph(data["footer_note"], fontname="helv", fontsize=9.5, line_height=14.0, color=DARK_GREY, space_after=0.0)

    pages = builder.save(output_dir)
    assert 1 <= pages <= 2, f"Expected 1-2 pages for event_registration.pdf, got {pages}"


def build_policy_acknowledgement(output_dir):
    data = {
        "title": "Information Security Policy Acknowledgement",
        "meta_line": "Policy Code: POL-SEC-2025-04 | Effective Date: 1 January 2025 | Review Cycle: Annual",
        "summary_heading": "Policy Summary",
        "summary_paragraphs": [
            (
                "This policy establishes mandatory standards for protecting confidential company "
                "information, client records, and network infrastructure across all offices and "
                "remote workstations. It applies to all full-time employees, part-time staff, and "
                "contractors who access corporate systems."
            ),
            (
                "Every team member is responsible for safeguarding login credentials, handling "
                "personal and financial data in accordance with internal retention rules, and "
                "reporting suspected security incidents promptly. Violations may result in "
                "revocation of system access and formal disciplinary action."
            ),
        ],
        "obligations_heading": "Key Employee Obligations",
        "obligations": [
            ("1.", "Use strong, unique passphrases and enable multi-factor authentication on every corporate account and cloud service."),
            ("2.", "Store business records exclusively on approved company drives and never transfer client data to personal USB devices or personal email accounts."),
            ("3.", "Lock workstation screens whenever stepping away from a desk and keep physical access badges visible inside restricted areas."),
            ("4.", "Install operating system and browser security updates within 48 hours of deployment notices issued by the IT Security team."),
            ("5.", "Report phishing messages, lost laptops, or suspected unauthorized access to security@meridiantech.example within two hours of discovery."),
            ("6.", "Complete the mandatory annual cybersecurity awareness training module and pass the verification assessment by 30 June each year."),
        ],
        "ack_heading": "Employee Acknowledgement",
        "ack_intro": (
            "By signing below, each listed employee confirms that they have read, understood, "
            "and agreed to comply with Policy POL-SEC-2025-04."
        ),
        "employees": [
            ("Hannah Brooks", "EMP-4019"),
            ("Marcus Chen", "EMP-4082"),
            ("Priya Nair", "EMP-4115"),
            ("Thomas Gallagher", "EMP-4167"),
        ],
    }

    builder = PDFTruthBuilder(
        filename="policy_acknowledgement.pdf",
        paper_name="letter",
        title_meta=data["title"],
        subject_meta="Policy POL-SEC-2025-04 Acknowledgement Form",
    )

    builder.add_heading(data["title"], level=0, fontname="tibo", fontsize=16.0, space_before=0.0, space_after=4.0)
    builder.add_paragraph(data["meta_line"], fontname="tiro", fontsize=9.5, line_height=13.5, color=DARK_GREY, space_after=10.0)

    builder.add_heading(data["summary_heading"], level=1, fontname="tibo", fontsize=12.5, space_before=4.0, space_after=4.0)
    for para in data["summary_paragraphs"]:
        builder.add_paragraph(para, fontname="tiro", fontsize=10.0, line_height=13.8, space_after=6.0)

    builder.add_heading(data["obligations_heading"], level=1, fontname="tibo", fontsize=12.5, space_before=8.0, space_after=5.0)
    for label, text in data["obligations"]:
        builder.add_list_item(
            text=text,
            label=label,
            fontname="tiro",
            fontsize=10.0,
            line_height=13.5,
            indent=10.0,
            label_gap=18.0,
            space_after=4.5,
        )

    builder.add_heading(data["ack_heading"], level=1, fontname="tibo", fontsize=12.5, space_before=10.0, space_after=4.0)
    builder.add_paragraph(data["ack_intro"], fontname="tiro", fontsize=10.0, line_height=13.8, space_after=8.0)

    ack_rows = [["Employee name", "Employee ID", "Signature", "Date"]]
    for emp_name, emp_id in data["employees"]:
        ack_rows.append([emp_name, emp_id, "", ""])

    builder.add_table(
        rows=ack_rows,
        col_widths=[156.0, 92.0, 156.0, 100.0],
        col_aligns=["left", "center", "left", "center"],
        header_rows=1,
        style="grid",
        caption=None,
        header_font="tibo",
        body_font="tiro",
        fontsize=10.0,
        line_height=13.5,
        pad_x=6.0,
        pad_y=5.5,
        min_row_height=30.0,
        header_height=24.0,
        header_fill=HEADER_FILL_GRID,
        space_after=0.0,
    )

    pages = builder.save(output_dir)
    assert pages == 1, f"Expected 1 page for policy_acknowledgement.pdf, got {pages}"


def main():
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_holdout_d.py OUTPUT_DIR\n")
        sys.exit(2)

    output_dir = sys.argv[1]
    os.makedirs(output_dir, exist_ok=True)

    build_tax_invoice(output_dir)
    build_site_visit_report(output_dir)
    build_stock_take_variance(output_dir)
    build_event_registration(output_dir)
    build_policy_acknowledgement(output_dir)


if __name__ == "__main__":
    main()
