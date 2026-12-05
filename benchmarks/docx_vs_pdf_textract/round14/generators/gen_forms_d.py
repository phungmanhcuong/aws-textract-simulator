#!/usr/bin/env python3
"""Generate five realistic PDF form documents and matching ground-truth JSON files."""

import json
import os
import sys
import pymupdf

EXT = "pdf"
PAGE_W = 612.0
PAGE_H = 792.0
MARGIN_L = 54.0
MARGIN_R = 54.0
MARGIN_T = 54.0
MARGIN_B = 54.0
CONTENT_W = PAGE_W - MARGIN_L - MARGIN_R  # 504.0 pt

FIXED_DATE = "D:20250115120000Z"

BLACK = (0.0, 0.0, 0.0)
DARK_TEXT = (0.10, 0.12, 0.15)
MUTED_TEXT = (0.32, 0.35, 0.40)
RULE_GREY = (0.68, 0.70, 0.74)
LINE_DARK = (0.18, 0.20, 0.24)


def wrap_text(text, fontname, fontsize, max_width):
    """Wrap text into lines fitting within max_width using PyMuPDF font metrics."""
    if not text:
        return [""]
    words = text.split(" ")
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


def draw_checkbox_glyph(page, x, baseline_y, checked, size=9.0):
    """Draw a black-outlined checkbox square with an X inside when checked."""
    y0 = baseline_y - 7.8
    y1 = y0 + size
    rect = pymupdf.Rect(x, y0, x + size, y1)
    page.draw_rect(rect, color=BLACK, fill=None, width=0.85)
    if checked:
        inset = 1.6
        page.draw_line((x + inset, y0 + inset), (x + size - inset, y1 - inset), color=BLACK, width=1.1)
        page.draw_line((x + size - inset, y0 + inset), (x + inset, y1 - inset), color=BLACK, width=1.1)


class FormBuilder:
    """Builds a PDF form and records matching ground truth from the same data."""

    def __init__(self, stem, title_meta, subject_meta, accent_color):
        self.stem = stem
        self.title_meta = title_meta
        self.subject_meta = subject_meta
        self.accent = accent_color
        self.doc = pymupdf.open()
        self.page = None
        self.y = MARGIN_T
        self.truth = {
            "document": f"{stem}.{EXT}",
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
            "fields": [],
        }
        self.new_page()

    def new_page(self):
        self.page = self.doc.new_page(width=PAGE_W, height=PAGE_H)
        self.y = MARGIN_T

    def _assert_bounds(self, bottom_y=None):
        check_y = self.y if bottom_y is None else bottom_y
        if check_y > PAGE_H - MARGIN_B + 0.5:
            raise ValueError(f"{self.stem}: content exceeded bottom margin ({check_y:.1f} > {PAGE_H - MARGIN_B})")

    def spacer(self, pts):
        self.y += pts
        self._assert_bounds()

    def add_rule(self, color=None, width=0.8, pad_before=4.0, pad_after=8.0):
        self.y += pad_before
        self.page.draw_line(
            (MARGIN_L, self.y),
            (PAGE_W - MARGIN_R, self.y),
            color=color if color is not None else self.accent,
            width=width,
        )
        self.y += pad_after
        self._assert_bounds()

    def add_title(self, text, fontname="hebo", fontsize=15.5, subtitle=None, subtitle_font="helv",
                  right_field=None, bar_fill=None, rule_width=1.6):
        """Render document title (level 0), optional top-right field, and optional subtitle."""
        if bar_fill is not None:
            box_h = 34.0 if subtitle else 26.0
            rect = pymupdf.Rect(MARGIN_L, self.y, PAGE_W - MARGIN_R, self.y + box_h)
            self.page.draw_rect(rect, color=self.accent, fill=bar_fill, width=0.8)
            baseline = self.y + fontsize * 0.95 + 2.0
            self.page.insert_text((MARGIN_L + 8.0, baseline), text, fontname=fontname, fontsize=fontsize, color=DARK_TEXT)
            self.truth["headings"].append({"text": text, "level": 0})
            if subtitle:
                self.page.insert_text(
                    (MARGIN_L + 8.0, baseline + 13.0),
                    subtitle,
                    fontname=subtitle_font,
                    fontsize=8.5,
                    color=MUTED_TEXT,
                )
            self.y += box_h + 12.0
            self._assert_bounds()
            return

        baseline = self.y + fontsize * 0.85
        self.page.insert_text((MARGIN_L, baseline), text, fontname=fontname, fontsize=fontsize, color=self.accent)
        self.truth["headings"].append({"text": text, "level": 0})

        if right_field is not None:
            r_key, r_val, r_kfont, r_vfont, r_size = right_field
            kw = pymupdf.get_text_length(r_key, fontname=r_kfont, fontsize=r_size)
            vw = pymupdf.get_text_length(r_val, fontname=r_vfont, fontsize=r_size)
            gap = 4.0
            rx = PAGE_W - MARGIN_R - (kw + gap + vw)
            self.page.insert_text((rx, baseline), r_key, fontname=r_kfont, fontsize=r_size, color=DARK_TEXT)
            self.page.insert_text((rx + kw + gap, baseline), r_val, fontname=r_vfont, fontsize=r_size, color=DARK_TEXT)
            self.truth["fields"].append({
                "key": r_key,
                "value": r_val,
                "kind": "text",
                "in_table": False,
            })

        self.y = baseline + 5.0
        if subtitle:
            sub_base = self.y + 8.5
            self.page.insert_text((MARGIN_L, sub_base), subtitle, fontname=subtitle_font, fontsize=8.8, color=MUTED_TEXT)
            self.y = sub_base + 5.0

        self.page.draw_line((MARGIN_L, self.y), (PAGE_W - MARGIN_R, self.y), color=self.accent, width=rule_width)
        self.y += 12.0
        self._assert_bounds()

    def add_heading(self, text, level=1, fontname="hebo", fontsize=11.0, underline=True, fill_bg=None):
        """Render a section heading and append it to truth['headings']."""
        if fill_bg is not None:
            bar_h = fontsize + 8.0
            rect = pymupdf.Rect(MARGIN_L, self.y, PAGE_W - MARGIN_R, self.y + bar_h)
            self.page.draw_rect(rect, color=None, fill=fill_bg, width=0)
            self.page.draw_line((MARGIN_L, self.y), (MARGIN_L, self.y + bar_h), color=self.accent, width=2.5)
            base = self.y + fontsize * 0.85 + 3.0
            self.page.insert_text((MARGIN_L + 7.0, base), text, fontname=fontname, fontsize=fontsize, color=DARK_TEXT)
            self.y += bar_h + 7.0
        else:
            base = self.y + fontsize * 0.88
            self.page.insert_text((MARGIN_L, base), text, fontname=fontname, fontsize=fontsize, color=self.accent)
            self.y = base + 3.5
            if underline:
                self.page.draw_line((MARGIN_L, self.y), (PAGE_W - MARGIN_R, self.y), color=RULE_GREY, width=0.6)
                self.y += 6.5
            else:
                self.y += 4.5
        self.truth["headings"].append({"text": text, "level": level})
        self._assert_bounds()

    def add_paragraph(self, text, fontname="helv", fontsize=9.5, line_h=13.5, color=DARK_TEXT, space_after=6.0):
        """Render a wrapped body paragraph (not a heading or field)."""
        lines = wrap_text(text, fontname, fontsize, CONTENT_W)
        for line in lines:
            base = self.y + fontsize * 0.85
            self.page.insert_text((MARGIN_L, base), line, fontname=fontname, fontsize=fontsize, color=color)
            self.y += line_h
        self.y += space_after
        self._assert_bounds()
        return len(lines)

    def add_list(self, items, ordered=False, fontname="helv", fontsize=9.2, line_h=13.0, space_after=6.0):
        """Render a bulleted or numbered list and record each item in truth['list_items']."""
        indent_x = MARGIN_L + 18.0
        text_w = PAGE_W - MARGIN_R - indent_x
        for idx, item_text in enumerate(items, start=1):
            label_str = f"{idx}." if ordered else None
            marker = label_str if ordered else "\u2022"
            lines = wrap_text(item_text, fontname, fontsize, text_w)
            for li, line in enumerate(lines):
                base = self.y + fontsize * 0.85
                if li == 0:
                    m_x = MARGIN_L + 4.0
                    self.page.insert_text((m_x, base), marker, fontname="hebo" if ordered else fontname,
                                          fontsize=fontsize, color=DARK_TEXT)
                self.page.insert_text((indent_x, base), line, fontname=fontname, fontsize=fontsize, color=DARK_TEXT)
                self.y += line_h
            self.y += 2.5
            self.truth["list_items"].append({
                "text": " ".join(lines),
                "label": label_str,
            })
        self.y += space_after
        self._assert_bounds()

    def add_kv_lines(self, pairs, label_col_w=138.0, label_font="hebo", val_font="helv",
                     fontsize=9.5, line_h=13.5, row_gap=3.5):
        """Render single-column 'Label: value' lines with wrapping on long values."""
        val_x = MARGIN_L + label_col_w
        val_w = PAGE_W - MARGIN_R - val_x
        for key, value in pairs:
            lines = wrap_text(value, val_font, fontsize, val_w)
            for li, line in enumerate(lines):
                base = self.y + fontsize * 0.85
                if li == 0:
                    self.page.insert_text((MARGIN_L, base), key, fontname=label_font, fontsize=fontsize, color=DARK_TEXT)
                if line:
                    self.page.insert_text((val_x, base), line, fontname=val_font, fontsize=fontsize, color=DARK_TEXT)
                self.y += line_h
            self.y += row_gap
            self.truth["fields"].append({
                "key": key,
                "value": " ".join(lines) if value else "",
                "kind": "text" if value else "blank",
                "in_table": False,
            })
        self._assert_bounds()

    def add_two_col_kv(self, pairs, label_font="hebo", val_font="helv", fontsize=9.3,
                       line_h=13.5, row_gap=4.0, col_gap=18.0):
        """Render two columns of 'Label: value' lines in row-by-row document order."""
        col_w = (CONTENT_W - col_gap) / 2.0
        for i in range(0, len(pairs), 2):
            row_pairs = pairs[i:i + 2]
            row_lines_counts = []
            prepared = []
            for ci, (key, value) in enumerate(row_pairs):
                col_x = MARGIN_L + ci * (col_w + col_gap)
                kw = pymupdf.get_text_length(key, fontname=label_font, fontsize=fontsize)
                vx = col_x + kw + 4.5
                vw = (col_x + col_w) - vx
                lines = wrap_text(value, val_font, fontsize, vw)
                prepared.append((col_x, vx, key, lines))
                row_lines_counts.append(len(lines))

            max_lines = max(row_lines_counts)
            for col_x, vx, key, lines in prepared:
                for li, line in enumerate(lines):
                    base = self.y + li * line_h + fontsize * 0.85
                    if li == 0:
                        self.page.insert_text((col_x, base), key, fontname=label_font, fontsize=fontsize, color=DARK_TEXT)
                    if line:
                        self.page.insert_text((vx, base), line, fontname=val_font, fontsize=fontsize, color=DARK_TEXT)
                self.truth["fields"].append({
                    "key": key,
                    "value": " ".join(lines),
                    "kind": "text",
                    "in_table": False,
                })
            self.y += max_lines * line_h + row_gap
        self._assert_bounds()

    def add_side_by_side_blocks(self, left_title, left_pairs, right_title, right_pairs,
                                heading_font="hebo", label_font="hebo", val_font="helv",
                                heading_size=10.5, fontsize=9.2, line_h=14.5, col_gap=20.0,
                                box_fill=None):
        """Render two side-by-side titled field blocks (left block then right block)."""
        col_w = (CONTENT_W - col_gap) / 2.0
        start_y = self.y
        blocks = [
            (MARGIN_L, left_title, left_pairs),
            (MARGIN_L + col_w + col_gap, right_title, right_pairs),
        ]
        max_rows = max(len(left_pairs), len(right_pairs))
        block_h = 26.0 + max_rows * line_h + 8.0

        for bx, btitle, bpairs in blocks:
            if box_fill is not None:
                rect = pymupdf.Rect(bx, start_y, bx + col_w, start_y + block_h)
                self.page.draw_rect(rect, color=RULE_GREY, fill=box_fill, width=0.6)
            self.page.draw_line((bx, start_y), (bx + col_w, start_y), color=self.accent, width=1.8)
            h_base = start_y + 16.0
            self.page.insert_text((bx + 8.0, h_base), btitle, fontname=heading_font, fontsize=heading_size, color=self.accent)
            self.truth["headings"].append({"text": btitle, "level": 1})

            cur_y = start_y + 26.0
            for key, value in bpairs:
                base = cur_y + fontsize * 0.85
                self.page.insert_text((bx + 8.0, base), key, fontname=label_font, fontsize=fontsize, color=DARK_TEXT)
                kw = pymupdf.get_text_length(key, fontname=label_font, fontsize=fontsize)
                self.page.insert_text((bx + 8.0 + kw + 4.5, base), value, fontname=val_font, fontsize=fontsize, color=DARK_TEXT)
                self.truth["fields"].append({
                    "key": key,
                    "value": value,
                    "kind": "text",
                    "in_table": False,
                })
                cur_y += line_h

        self.y = start_y + block_h + 10.0
        self._assert_bounds()

    def add_checkbox_row(self, options, prefix_text=None, prefix_font="hebo", fontname="helv",
                         fontsize=9.3, box_size=9.0, fixed_step=None, space_after=8.0):
        """Render checkboxes on a single horizontal line."""
        base = self.y + fontsize * 0.88
        x = MARGIN_L
        if prefix_text:
            self.page.insert_text((x, base), prefix_text, fontname=prefix_font, fontsize=fontsize, color=DARK_TEXT)
            x += pymupdf.get_text_length(prefix_text, fontname=prefix_font, fontsize=fontsize) + 14.0

        if fixed_step is None and not prefix_text:
            step = CONTENT_W / len(options)
        else:
            step = fixed_step

        for idx, (label, checked) in enumerate(options):
            bx = (MARGIN_L + idx * step) if (step is not None and not prefix_text) else x
            draw_checkbox_glyph(self.page, bx, base, checked, size=box_size)
            lx = bx + box_size + 5.0
            self.page.insert_text((lx, base), label, fontname=fontname, fontsize=fontsize, color=DARK_TEXT)
            self.truth["checkboxes"].append({"checked": bool(checked), "in_table": False})
            self.truth["fields"].append({
                "key": label,
                "value": "SELECTED" if checked else "NOT_SELECTED",
                "kind": "checkbox",
                "in_table": False,
            })
            if step is not None and prefix_text:
                x += step
            else:
                x = lx + pymupdf.get_text_length(label, fontname=fontname, fontsize=fontsize) + 22.0

        self.y = base + 5.0 + space_after
        self._assert_bounds()

    def add_checkbox_list(self, options, fontname="helv", fontsize=9.3, line_h=13.2,
                          box_size=9.0, item_gap=5.5, space_after=6.0):
        """Render checkboxes stacked vertically, supporting multi-line labels."""
        text_x = MARGIN_L + box_size + 6.0
        max_w = PAGE_W - MARGIN_R - text_x
        for label, checked in options:
            lines = wrap_text(label, fontname, fontsize, max_w)
            first_base = self.y + fontsize * 0.85
            draw_checkbox_glyph(self.page, MARGIN_L, first_base, checked, size=box_size)
            for li, line in enumerate(lines):
                base = self.y + li * line_h + fontsize * 0.85
                self.page.insert_text((text_x, base), line, fontname=fontname, fontsize=fontsize, color=DARK_TEXT)
            self.y += len(lines) * line_h + item_gap
            self.truth["checkboxes"].append({"checked": bool(checked), "in_table": False})
            self.truth["fields"].append({
                "key": " ".join(lines),
                "value": "SELECTED" if checked else "NOT_SELECTED",
                "kind": "checkbox",
                "in_table": False,
            })
        self.y += space_after
        self._assert_bounds()

    def add_checkbox_two_col(self, options, fontname="helv", fontsize=9.3, line_h=17.0,
                             box_size=9.0, col_gap=18.0, space_after=6.0):
        """Render checkboxes in two columns, recorded in row-by-row document order."""
        col_w = (CONTENT_W - col_gap) / 2.0
        for i in range(0, len(options), 2):
            row_opts = options[i:i + 2]
            base = self.y + fontsize * 0.85
            for ci, (label, checked) in enumerate(row_opts):
                bx = MARGIN_L + ci * (col_w + col_gap)
                draw_checkbox_glyph(self.page, bx, base, checked, size=box_size)
                self.page.insert_text((bx + box_size + 5.5, base), label, fontname=fontname, fontsize=fontsize, color=DARK_TEXT)
                self.truth["checkboxes"].append({"checked": bool(checked), "in_table": False})
                self.truth["fields"].append({
                    "key": label,
                    "value": "SELECTED" if checked else "NOT_SELECTED",
                    "kind": "checkbox",
                    "in_table": False,
                })
            self.y += line_h
        self.y += space_after
        self._assert_bounds()

    def add_summary_lines(self, items, x_start=MARGIN_L, x_end=PAGE_W - MARGIN_R,
                          fontname="helv", bold_font="hebo", amount_font="helv", bold_amount_font="hebo",
                          fontsize=9.5, line_h=17.5, dotted=False, bold_last=True, space_after=8.0):
        """Render borderless label + right-aligned amount lines (optionally with dotted leaders)."""
        for idx, (label, amount) in enumerate(items):
            is_last = bold_last and (idx == len(items) - 1)
            l_font = bold_font if is_last else fontname
            a_font = bold_amount_font if is_last else amount_font
            base = self.y + fontsize * 0.85

            self.page.insert_text((x_start, base), label, fontname=l_font, fontsize=fontsize, color=DARK_TEXT)
            lw = pymupdf.get_text_length(label, fontname=l_font, fontsize=fontsize)
            aw = pymupdf.get_text_length(amount, fontname=a_font, fontsize=fontsize)
            ax = x_end - aw
            self.page.insert_text((ax, base), amount, fontname=a_font, fontsize=fontsize, color=DARK_TEXT)

            if dotted:
                dot_x = x_start + lw + 7.0
                dot_end = ax - 7.0
                while dot_x + 1.0 <= dot_end:
                    self.page.draw_line((dot_x, base - 0.5), (dot_x + 1.0, base - 0.5), color=MUTED_TEXT, width=0.9)
                    dot_x += 4.5

            self.truth["fields"].append({
                "key": label,
                "value": amount,
                "kind": "text",
                "in_table": False,
            })
            self.y += line_h
        self.y += space_after
        self._assert_bounds()

    def add_blanks_row(self, labels, label_font="hebo", fontsize=9.2, gap_between=16.0,
                       fixed_lengths=None, space_after=8.0):
        """Render one horizontal row of 'Label: ________' blanks (each line >= 100 pt)."""
        label_widths = [pymupdf.get_text_length(lbl, fontname=label_font, fontsize=fontsize) for lbl in labels]
        pad_after_label = 5.0
        n = len(labels)

        if fixed_lengths is not None:
            line_lengths = list(fixed_lengths)
        else:
            used = sum(label_widths) + n * pad_after_label + (n - 1) * gap_between
            rem = CONTENT_W - used
            per_line = rem / n
            line_lengths = [per_line] * n

        for ll in line_lengths:
            if ll < 100.0:
                raise ValueError(f"{self.stem}: blank line shorter than 100 pt ({ll:.1f})")

        base = self.y + fontsize * 0.88
        x = MARGIN_L
        for lbl, lw, ll in zip(labels, label_widths, line_lengths):
            self.page.insert_text((x, base), lbl, fontname=label_font, fontsize=fontsize, color=DARK_TEXT)
            lx0 = x + lw + pad_after_label
            lx1 = lx0 + ll
            if lx1 > PAGE_W - MARGIN_R + 0.5:
                raise ValueError(f"{self.stem}: blank line exceeded right margin ({lx1:.1f})")
            self.page.draw_line((lx0, base + 1.5), (lx1, base + 1.5), color=LINE_DARK, width=0.8)
            self.truth["fields"].append({
                "key": lbl,
                "value": "",
                "kind": "blank",
                "in_table": False,
            })
            x = lx1 + gap_between

        self.y = base + 6.0 + space_after
        self._assert_bounds()

    def add_table(self, col_widths, rows, header_rows=0, caption=None, border_mode="grid",
                  fontsize=9.2, line_h=12.5, pad_x=6.0, pad_y=4.5, min_row_h=20.5,
                  header_fill=None, col_fills=None, col_fonts=None, col_aligns=None,
                  zebra_fill=None, table_kind="data", checkbox_label_col=0, space_after=10.0):
        """
        Render a table and record its exact structure, checkboxes, and fields in truth.

        Each item in `rows` is a dict:
          - "cells": list of cell specs (length == n_cols, or shorter if spans cover trailing cols).
            A cell spec is either a string, or a dict:
              {"text": "...", "span": 1, "checkbox": None or bool,
               "checkbox_label": None or str, "font": None, "align": None, "fill": None}
          - "is_header": bool (optional)
          - "is_section": bool (optional, full-row merged section banner)
          - "is_total": bool (optional, totals row under line items -> recorded as field)
          - "fill": RGB tuple (optional row background fill)
        """
        n_cols = len(col_widths)
        if abs(sum(col_widths) - CONTENT_W) > 0.5:
            raise ValueError(f"{self.stem}: table col_widths sum {sum(col_widths)} != {CONTENT_W}")

        if caption is not None:
            cap_base = self.y + 9.0 * 0.85
            self.page.insert_text((MARGIN_L, cap_base), caption, fontname="heit", fontsize=9.0, color=MUTED_TEXT)
            self.y += 14.0

        col_xs = [MARGIN_L]
        for w in col_widths:
            col_xs.append(col_xs[-1] + w)

        n_rows = len(rows)
        truth_cells = [[None for _ in range(n_cols)] for _ in range(n_rows)]
        truth_merges = []

        # Pass 1: Normalize rows, compute wrapped lines, row heights, and truth grid.
        normalized_rows = []
        for r_idx, row_def in enumerate(rows):
            is_hdr = r_idx < header_rows or row_def.get("is_header", False)
            is_sec = row_def.get("is_section", False)
            is_tot = row_def.get("is_total", False)
            row_fill = row_def.get("fill")
            if row_fill is None and is_hdr:
                row_fill = header_fill
            elif row_fill is None and zebra_fill is not None and not is_sec and not is_tot and ((r_idx - header_rows) % 2 == 1):
                row_fill = zebra_fill

            raw_cells = row_def["cells"]
            norm_cells = []
            c_idx = 0
            max_lines = 1
            for spec in raw_cells:
                if isinstance(spec, str):
                    spec = {"text": spec}
                span = spec.get("span", 1)
                if span > 1:
                    truth_merges.append([r_idx, c_idx, 1, span])

                cell_w = sum(col_widths[c_idx:c_idx + span])
                default_font = "hebo" if (is_hdr or is_sec or is_tot) else (col_fonts[c_idx] if col_fonts else "helv")
                c_font = spec.get("font") or default_font
                default_align = col_aligns[c_idx] if (col_aligns and not is_sec) else "left"
                c_align = spec.get("align") or default_align
                c_fill = spec.get("fill")
                if c_fill is None:
                    if is_hdr or is_sec or is_tot:
                        c_fill = row_fill
                    elif col_fills and col_fills[c_idx] is not None:
                        c_fill = col_fills[c_idx]
                    else:
                        c_fill = row_fill

                cb = spec.get("checkbox")
                cb_label = spec.get("checkbox_label")
                text = spec.get("text", "")

                if cb is not None and cb_label is not None:
                    lines = [cb_label]
                    truth_cells[r_idx][c_idx] = cb_label
                elif cb is not None:
                    lines = [""]
                    truth_cells[r_idx][c_idx] = ""
                else:
                    lines = wrap_text(text, c_font, fontsize, cell_w - 2.0 * pad_x)
                    truth_cells[r_idx][c_idx] = " ".join(lines) if text else ""

                max_lines = max(max_lines, len(lines))
                norm_cells.append({
                    "c": c_idx,
                    "span": span,
                    "x0": col_xs[c_idx],
                    "x1": col_xs[c_idx + span],
                    "lines": lines,
                    "font": c_font,
                    "align": c_align,
                    "fill": c_fill,
                    "checkbox": cb,
                    "checkbox_label": cb_label,
                })
                c_idx += span

            row_h = max(min_row_h, max_lines * line_h + 2.0 * pad_y)
            normalized_rows.append({
                "r": r_idx,
                "h": row_h,
                "is_hdr": is_hdr,
                "is_sec": is_sec,
                "is_tot": is_tot,
                "cells": norm_cells,
            })

        # Pass 2: Draw backgrounds, text, checkboxes, and borders; emit checkboxes & fields.
        table_top = self.y
        cur_y = table_top
        for nrow in normalized_rows:
            r_idx = nrow["r"]
            rh = nrow["h"]
            y0 = cur_y
            y1 = cur_y + rh

            # Draw cell fills and borders
            for cell in nrow["cells"]:
                rect = pymupdf.Rect(cell["x0"], y0, cell["x1"], y1)
                if border_mode == "grid":
                    stroke = LINE_DARK if nrow["is_hdr"] else RULE_GREY
                    sw = 0.75 if nrow["is_hdr"] else 0.55
                    self.page.draw_rect(rect, color=stroke, fill=cell["fill"], width=sw)
                elif cell["fill"] is not None:
                    self.page.draw_rect(rect, color=None, fill=cell["fill"], width=0)

                # Draw content
                n_lines = len(cell["lines"])
                block_h = n_lines * line_h
                top_text_y = y0 + (rh - block_h) / 2.0

                if cell["checkbox"] is not None:
                    base = top_text_y + fontsize * 0.80
                    box_size = 9.0
                    if cell["checkbox_label"] is not None:
                        bx = cell["x0"] + pad_x + 4.0
                        draw_checkbox_glyph(self.page, bx, base, cell["checkbox"], size=box_size)
                        self.page.insert_text(
                            (bx + box_size + 5.0, base),
                            cell["checkbox_label"],
                            fontname=cell["font"],
                            fontsize=fontsize,
                            color=DARK_TEXT,
                        )
                    else:
                        bx = cell["x0"] + (cell["x1"] - cell["x0"] - box_size) / 2.0
                        draw_checkbox_glyph(self.page, bx, base, cell["checkbox"], size=box_size)

                    self.truth["checkboxes"].append({"checked": bool(cell["checkbox"]), "in_table": True})
                    field_key = cell["checkbox_label"] if cell["checkbox_label"] is not None else truth_cells[r_idx][checkbox_label_col]
                    self.truth["fields"].append({
                        "key": field_key,
                        "value": "SELECTED" if cell["checkbox"] else "NOT_SELECTED",
                        "kind": "checkbox",
                        "in_table": True,
                    })
                else:
                    for li, line in enumerate(cell["lines"]):
                        if not line:
                            continue
                        base = top_text_y + li * line_h + fontsize * 0.80
                        lw = pymupdf.get_text_length(line, fontname=cell["font"], fontsize=fontsize)
                        if cell["align"] == "right":
                            tx = cell["x1"] - pad_x - lw
                        elif cell["align"] == "center":
                            tx = cell["x0"] + (cell["x1"] - cell["x0"] - lw) / 2.0
                        else:
                            tx = cell["x0"] + pad_x
                        self.page.insert_text((tx, base), line, fontname=cell["font"], fontsize=fontsize, color=DARK_TEXT)

            if border_mode == "horizontal":
                if r_idx == 0:
                    self.page.draw_line((MARGIN_L, y0), (PAGE_W - MARGIN_R, y0), color=LINE_DARK, width=0.9)
                rule_w = 0.9 if (r_idx == header_rows - 1 or r_idx == n_rows - 1) else 0.5
                rule_c = LINE_DARK if (r_idx == header_rows - 1 or r_idx == n_rows - 1) else RULE_GREY
                self.page.draw_line((MARGIN_L, y1), (PAGE_W - MARGIN_R, y1), color=rule_c, width=rule_w)

            # Record non-checkbox table fields
            if not nrow["is_hdr"] and not nrow["is_sec"]:
                if table_kind == "kv_2col":
                    k_text = truth_cells[r_idx][0]
                    v_text = truth_cells[r_idx][1]
                    self.truth["fields"].append({
                        "key": k_text,
                        "value": v_text,
                        "kind": "blank" if v_text == "" else "text",
                        "in_table": True,
                    })
                elif table_kind == "kv_4col":
                    for pair_col in (0, 2):
                        k_text = truth_cells[r_idx][pair_col]
                        v_text = truth_cells[r_idx][pair_col + 1]
                        self.truth["fields"].append({
                            "key": k_text,
                            "value": v_text,
                            "kind": "blank" if v_text == "" else "text",
                            "in_table": True,
                        })
                elif nrow["is_tot"]:
                    k_text = truth_cells[r_idx][0]
                    v_text = truth_cells[r_idx][-1]
                    self.truth["fields"].append({
                        "key": k_text,
                        "value": v_text,
                        "kind": "text",
                        "in_table": True,
                    })

            cur_y = y1

        if border_mode == "grid":
            outer = pymupdf.Rect(MARGIN_L, table_top, PAGE_W - MARGIN_R, cur_y)
            self.page.draw_rect(outer, color=LINE_DARK, fill=None, width=0.85)

        self.truth["tables"].append({
            "caption": caption,
            "header_rows": header_rows,
            "cells": truth_cells,
            "merges": truth_merges,
        })

        self.y = cur_y + space_after
        self._assert_bounds()

    def save(self, output_dir):
        self.doc.set_metadata({
            "title": self.title_meta,
            "author": "Form Document Generator",
            "subject": self.subject_meta,
            "creator": "gen_forms_d.py",
            "producer": "PyMuPDF",
            "creationDate": FIXED_DATE,
            "modDate": FIXED_DATE,
        })
        pdf_path = os.path.join(output_dir, f"{self.stem}.{EXT}")
        truth_path = os.path.join(output_dir, f"{self.stem}.truth.json")
        self.doc.save(pdf_path, garbage=3, deflate=True, no_new_id=True)
        self.doc.close()
        with open(truth_path, "w", encoding="utf-8") as f:
            json.dump(self.truth, f, ensure_ascii=False, indent=1)
            f.write("\n")


# ---------------------------------------------------------------------------
# Document 1: bank_account_opening.pdf (2 pages)
# ---------------------------------------------------------------------------
def build_bank_account_opening(output_dir):
    navy = (0.09, 0.21, 0.39)
    ice = (0.91, 0.94, 0.97)

    applicant_fields = [
        ("Legal Name:", "Rachel M. Thornton"),
        ("Business Name:", "Thornton Logistics LLC"),
        ("Date of Birth:", "04/18/1982"),
        ("Tax ID (EIN):", "47-3829104"),
        ("Street Address:", "1420 Harborview Blvd, Suite 310"),
        ("City, State, ZIP:", "Tacoma, WA 98402"),
        ("Primary Phone:", "(253) 555-0148"),
        ("Email Address:", "rachel@thorntonlog.com"),
        ("Occupation:", "Managing Director"),
        ("Annual Revenue:", "$1,850,000"),
    ]

    account_types = [
        ("Business Checking", True),
        ("Commercial Savings", False),
        ("Money Market", False),
        ("Escrow Account", False),
    ]

    id_rows = [
        ("Primary ID Type", "Washington Driver License"),
        ("Document Number", "WDL-904-882-117"),
        ("Issuing Authority", "WA Dept. of Licensing"),
        ("Issue Date", "06/14/2021"),
        ("Expiration Date", "04/18/2027"),
    ]

    deposits = [
        ("Wire Transfer - Pacific Trust", "WT-20250108-441", 25000.00),
        ("Certified Cashier Check", "CHK-884120", 12500.00),
        ("ACH Transfer - Operating Reserve", "ACH-9920415", 8750.00),
        ("Branch Cash Deposit", "DEP-00419", 1250.00),
    ]
    total_deposit = sum(amt for _, _, amt in deposits)

    account_terms = [
        "Minimum daily balance of $2,500.00 waives the monthly account maintenance fee.",
        "Electronic statements are issued on the first business day of each calendar month.",
        "Wire transfer and ACH limits are governed by the executed Treasury Services Schedule.",
    ]

    declarations = [
        (
            "I certify that all applicant and beneficial ownership details provided in this form are accurate and complete to the best of my knowledge.",
            True,
        ),
        (
            "I acknowledge receipt of the Commercial Deposit Account Agreement and agree to the fee schedule, dispute procedures, and privacy notice.",
            True,
        ),
    ]

    fb = FormBuilder(
        stem="bank_account_opening",
        title_meta="Meridian Commercial Bank - Business Account Opening Form",
        subject_meta="Commercial Bank Account Opening Application",
        accent_color=navy,
    )

    # Page 1
    fb.add_title(
        "Meridian Commercial Bank - Business Account Opening Form",
        fontname="tibo",
        fontsize=14.5,
        subtitle="Commercial Deposit Operations - Branch Application Copy",
        subtitle_font="helv",
        bar_fill=ice,
    )

    fb.add_heading("1. Applicant Details", level=1, fontname="tibo", fontsize=11.5)
    fb.add_two_col_kv(applicant_fields, label_font="hebo", val_font="helv", fontsize=9.2, line_h=13.5, row_gap=5.0)
    fb.spacer(10.0)

    fb.add_heading("2. Account Type Selection", level=1, fontname="tibo", fontsize=11.5)
    fb.add_paragraph("Select one primary commercial deposit product for this application.", fontsize=9.0, color=MUTED_TEXT, space_after=5.0)
    fb.add_checkbox_row(account_types, fontname="helv", fontsize=9.2, space_after=10.0)

    fb.add_heading("3. Applicant Identification", level=1, fontname="tibo", fontsize=11.5)
    fb.add_table(
        col_widths=[172.0, 332.0],
        rows=[{"cells": [k, v]} for k, v in id_rows],
        header_rows=0,
        border_mode="grid",
        col_fonts=["hebo", "helv"],
        col_fills=[ice, None],
        min_row_h=23.0,
        table_kind="kv_2col",
    )

    # Page 2
    fb.new_page()
    fb.add_heading("4. Initial Funding Deposits", level=1, fontname="tibo", fontsize=11.5)
    deposit_table_rows = [{"cells": ["Source", "Reference", "Amount"], "is_header": True}]
    for src, ref, amt in deposits:
        deposit_table_rows.append({"cells": [src, ref, f"${amt:,.2f}"]})
    deposit_table_rows.append({
        "cells": [
            {"text": "Total", "span": 2, "align": "right", "font": "hebo"},
            {"text": f"${total_deposit:,.2f}", "align": "right", "font": "hebo"},
        ],
        "is_total": True,
        "fill": ice,
    })

    fb.add_table(
        col_widths=[240.0, 154.0, 110.0],
        rows=deposit_table_rows,
        header_rows=1,
        caption="Table 1: Schedule of Opening Deposit Transfers",
        border_mode="grid",
        header_fill=ice,
        col_fonts=["helv", "cour", "helv"],
        col_aligns=["left", "left", "right"],
        min_row_h=22.0,
        table_kind="data",
        space_after=16.0,
    )

    fb.add_heading("5. Account Terms and Declarations", level=1, fontname="tibo", fontsize=11.5)
    fb.add_list(account_terms, ordered=False, fontname="helv", fontsize=9.1, line_h=13.0, space_after=10.0)
    fb.add_checkbox_list(declarations, fontname="helv", fontsize=9.2, line_h=13.5, item_gap=9.0, space_after=14.0)

    fb.add_heading("6. Applicant Authorization", level=1, fontname="tibo", fontsize=11.5)
    fb.spacer(10.0)
    fb.add_blanks_row(
        ["Applicant Signature:", "Date:"],
        label_font="hebo",
        fontsize=9.3,
        gap_between=24.0,
        fixed_lengths=[225.0, 125.0],
    )

    fb.save(output_dir)


# ---------------------------------------------------------------------------
# Document 2: vehicle_rental_agreement.pdf (1 page)
# ---------------------------------------------------------------------------
def build_vehicle_rental_agreement(output_dir):
    teal = (0.06, 0.34, 0.38)
    soft_teal = (0.91, 0.96, 0.96)
    card_bg = (0.97, 0.98, 0.98)

    rental_days = 4
    base_daily = 68.00

    renter_info = [
        ("Full Name:", "Daniel K. Okafor"),
        ("Driver License:", "CA-D7749201"),
        ("Phone Number:", "(415) 555-0193"),
        ("Pickup Date:", "02/10/2025 09:00"),
        ("Return Date:", "02/14/2025 09:00"),
    ]

    vehicle_info = [
        ("Make and Model:", "2024 Toyota Camry SE"),
        ("License Plate:", "8XKT492"),
        ("VIN (Last 8):", "RU109482"),
        ("Odometer Out:", "18,420 mi"),
        ("Fuel Level Out:", "Full (8/8)"),
    ]

    options_data = [
        ("Collision Damage Waiver", 22.00, True),
        ("Supplemental Liability Insurance", 14.50, False),
        ("GPS Navigation Unit", 11.00, True),
        ("Child Safety Seat", 9.00, False),
        ("Additional Authorized Driver", 10.00, False),
        ("Roadside Assistance Plus", 7.50, True),
    ]

    selected_daily = sum(rate for _, rate, sel in options_data if sel)
    base_total = rental_days * base_daily
    options_total = rental_days * selected_daily
    tax_total = round((base_total + options_total) * 0.10, 2)
    grand_total = round(base_total + options_total + tax_total, 2)

    fuel_policies = [
        ("Return with full tank (no refueling charge)", True),
        ("Prepay full tank at pickup ($58.00 flat rate)", False),
        ("Summit refuels at return ($6.25 per gallon)", False),
    ]

    charges = [
        (f"Base rental ({rental_days} days at ${base_daily:,.2f})", f"${base_total:,.2f}"),
        (f"Selected options ({rental_days} days at ${selected_daily:,.2f})", f"${options_total:,.2f}"),
        ("Taxes and airport fees (10%)", f"${tax_total:,.2f}"),
        ("Total due", f"${grand_total:,.2f}"),
    ]

    fb = FormBuilder(
        stem="vehicle_rental_agreement",
        title_meta="Summit Mobility Vehicle Rental Agreement",
        subject_meta="Vehicle Rental Agreement SMR-2025-88412",
        accent_color=teal,
    )

    fb.add_title(
        "Summit Mobility Vehicle Rental Agreement",
        fontname="hebo",
        fontsize=14.0,
        right_field=("Agreement No:", "SMR-2025-88412", "hebo", "cour", 9.5),
        rule_width=2.0,
    )

    fb.add_side_by_side_blocks(
        "Renter Information",
        renter_info,
        "Vehicle Information",
        vehicle_info,
        heading_font="hebo",
        label_font="hebo",
        val_font="helv",
        box_fill=card_bg,
    )

    fb.add_heading("Optional Equipment and Coverage", level=1, fontname="hebo", fontsize=10.5)
    opt_rows = [{"cells": ["Option", "Daily rate", "Selected"], "is_header": True}]
    for name, rate, selected in options_data:
        opt_rows.append({
            "cells": [
                name,
                f"${rate:,.2f}",
                {"checkbox": selected},
            ]
        })

    fb.add_table(
        col_widths=[314.0, 105.0, 85.0],
        rows=opt_rows,
        header_rows=1,
        border_mode="grid",
        header_fill=soft_teal,
        col_fonts=["helv", "cour", "helv"],
        col_aligns=["left", "right", "center"],
        min_row_h=20.5,
        table_kind="data",
        checkbox_label_col=0,
        space_after=12.0,
    )

    fb.add_heading("Fuel Policy", level=1, fontname="hebo", fontsize=10.5)
    fb.add_checkbox_list(fuel_policies, fontname="helv", fontsize=9.2, line_h=13.5, item_gap=4.5, space_after=10.0)

    fb.add_heading("Charges Summary", level=1, fontname="hebo", fontsize=10.5, underline=False)
    fb.add_summary_lines(
        charges,
        x_start=MARGIN_L + 160.0,
        x_end=PAGE_W - MARGIN_R,
        fontname="helv",
        bold_font="hebo",
        amount_font="cour",
        bold_amount_font="cobo",
        fontsize=9.5,
        line_h=17.0,
        dotted=False,
        bold_last=True,
        space_after=14.0,
    )

    fb.add_heading("Renter Authorization", level=1, fontname="hebo", fontsize=10.5)
    fb.spacer(8.0)
    fb.add_blanks_row(
        ["Renter Signature:", "Date:"],
        label_font="hebo",
        fontsize=9.3,
        gap_between=26.0,
        fixed_lengths=[230.0, 125.0],
    )

    fb.save(output_dir)


# ---------------------------------------------------------------------------
# Document 3: employee_timesheet.pdf (1 page)
# ---------------------------------------------------------------------------
def build_employee_timesheet(output_dir):
    charcoal = (0.18, 0.21, 0.25)
    amber = (0.72, 0.43, 0.07)
    slate_bg = (0.91, 0.92, 0.94)
    zebra = (0.97, 0.97, 0.98)

    emp_rows = [
        ["Employee Name:", "Hannah L. Novak", "Employee ID:", "NEG-4108"],
        ["Department:", "Structural Systems", "Supervisor:", "Martin G. Alvarez"],
        ["Pay Period:", "01/13/2025 - 01/19/2025", "Cost Center:", "CC-302-WEST"],
    ]

    hours_entries = [
        ("Monday", "PRJ-204 Bridge Retrofit", "08:00", "16:30", 8.5),
        ("Tuesday", "PRJ-204 Bridge Retrofit", "08:00", "17:00", 9.0),
        ("Wednesday", "PRJ-204 Bridge Retrofit", "08:00", "16:30", 8.5),
        ("Thursday", "PRJ-219 Seismic Audit", "08:00", "17:30", 9.5),
        ("Friday", "PRJ-219 Seismic Audit", "08:00", "16:00", 8.0),
        ("Saturday", "PRJ-204 Bridge Retrofit", "09:00", "11:00", 2.0),
        ("Sunday", "None", "-", "-", 0.0),
    ]
    total_hours = sum(h for _, _, _, _, h in hours_entries)

    overtime_options = [
        ("Yes", True),
        ("No", False),
    ]

    supervisor_note = (
        "Hannah completed the pier reinforcement inspection ahead of schedule and resolved the Saturday "
        "crane scheduling conflict. Overtime of 5.5 hours is approved under project budget PRJ-204."
    )

    fb = FormBuilder(
        stem="employee_timesheet",
        title_meta="Northstar Engineering Group - Weekly Employee Timesheet",
        subject_meta="Weekly Employee Timesheet for Hannah L. Novak",
        accent_color=charcoal,
    )

    fb.add_title(
        "Northstar Engineering Group - Weekly Employee Timesheet",
        fontname="hebo",
        fontsize=14.0,
        subtitle="Operations Payroll Record - Submit by Monday 10:00 AM",
        subtitle_font="helv",
        rule_width=2.0,
    )

    fb.add_table(
        col_widths=[102.0, 158.0, 88.0, 156.0],
        rows=[{"cells": r} for r in emp_rows],
        header_rows=0,
        border_mode="none",
        col_fonts=["hebo", "helv", "hebo", "helv"],
        min_row_h=19.5,
        pad_x=4.0,
        pad_y=3.0,
        table_kind="kv_4col",
        space_after=10.0,
    )

    fb.add_heading("Daily Time Log", level=1, fontname="hebo", fontsize=10.5, fill_bg=slate_bg)
    hours_rows = [{"cells": ["Day", "Project", "Start", "End", "Hours"], "is_header": True}]
    for day, proj, start, end, hrs in hours_entries:
        hours_rows.append({"cells": [day, proj, start, end, f"{hrs:.1f}"]})
    hours_rows.append({
        "cells": [
            {"text": "Total hours", "span": 4, "align": "right", "font": "hebo"},
            {"text": f"{total_hours:.1f}", "align": "right", "font": "cobo"},
        ],
        "is_total": True,
        "fill": slate_bg,
    })

    fb.add_table(
        col_widths=[80.0, 214.0, 70.0, 70.0, 70.0],
        rows=hours_rows,
        header_rows=1,
        caption="Table 1: Recorded Work Hours by Day and Project",
        border_mode="grid",
        header_fill=slate_bg,
        zebra_fill=zebra,
        col_fonts=["helv", "helv", "cour", "cour", "cour"],
        col_aligns=["left", "left", "center", "center", "right"],
        min_row_h=21.5,
        table_kind="data",
        space_after=14.0,
    )

    fb.add_checkbox_row(
        overtime_options,
        prefix_text="Overtime approved?",
        prefix_font="hebo",
        fontname="helv",
        fontsize=9.5,
        fixed_step=58.0,
        space_after=12.0,
    )

    fb.add_heading("Supervisor Comments", level=1, fontname="hebo", fontsize=10.5, underline=True)
    fb.add_paragraph(supervisor_note, fontname="helv", fontsize=9.3, line_h=14.0, space_after=16.0)

    fb.add_rule(color=amber, width=1.2, pad_before=2.0, pad_after=14.0)
    fb.add_heading("Approval Signatures", level=1, fontname="hebo", fontsize=10.5, underline=False)
    fb.spacer(8.0)
    fb.add_blanks_row(
        ["Employee:", "Supervisor:", "Date:"],
        label_font="hebo",
        fontsize=9.0,
        gap_between=14.0,
    )

    fb.save(output_dir)


# ---------------------------------------------------------------------------
# Document 4: insurance_claim_form.pdf (2 pages)
# ---------------------------------------------------------------------------
def build_insurance_claim_form(output_dir):
    burgundy = (0.47, 0.11, 0.16)
    rose_tint = (0.95, 0.91, 0.92)
    light_grey = (0.91, 0.91, 0.91)

    policyholder_fields = [
        ("Policy Number:", "BMP-7049218"),
        ("Policyholder Name:", "Evelyn S. Callahan"),
        ("Contact Phone:", "(617) 555-0174"),
        ("Email Address:", "e.callahan@callahanstudio.org"),
        (
            "Insured Property Address:",
            "482 Commonwealth Avenue, Apartment 4B, Back Bay Historic District, Boston, Massachusetts 02215 (Corner Unit, Fourth Floor)",
        ),
        ("Claim Reference:", "CLM-2025-03194"),
    ]

    incident_rows = [
        ("Date of Loss", "01/22/2025"),
        ("Time of Incident", "06:45 AM"),
        ("Cause of Loss", "Burst supply pipe above kitchen ceiling"),
        ("Location of Damage", "Kitchen and adjoining dining area"),
        ("Police or Fire Report No.", ""),
        ("Temporary Repairs Made", "Main water shut off; plumber patched copper riser"),
    ]

    yes_no_questions = [
        ("Was the property occupied at the time of the loss?", True),
        ("Was a municipal fire or police department notified?", False),
        ("Is any other insurance policy covering this property?", False),
        ("Have you contracted a licensed mitigation company?", True),
        ("Were photographs of the damaged items captured?", True),
    ]

    claimed_items = [
        ("Solid Oak Dining Table (6-seat)", "09/14/2020", 1450.00),
        ("Bosch 800 Series Dishwasher", "03/08/2022", 1120.00),
        ("Hand-Woven Wool Area Rug (8x10)", "11/20/2021", 680.00),
        ("Custom Maple Upper Cabinet Set", "05/12/2019", 2350.00),
        ("KitchenAid Stand Mixer (Pro 600)", "12/04/2023", 425.00),
    ]
    total_claimed = sum(val for _, _, val in claimed_items)

    damage_types = [
        ("Water / Plumbing Leak", True),
        ("Fire / Smoke", False),
        ("Structural / Cabinetry", True),
        ("Wind / Hail", False),
        ("Appliance / Electrical", True),
        ("Theft / Vandalism", False),
    ]

    instructions = [
        "Attach repair estimates from a licensed contractor along with clear photographs of all damaged property.",
        "Retain damaged items for inspection until an assigned Beacon Mutual adjuster confirms disposal approval.",
        "Submit the signed claim form within 30 calendar days of the reported date of loss.",
    ]

    fb = FormBuilder(
        stem="insurance_claim_form",
        title_meta="Beacon Mutual Property Insurance - Property Damage Claim Form",
        subject_meta="Property Damage Claim Form CLM-2025-03194",
        accent_color=burgundy,
    )

    # Page 1
    fb.add_title(
        "Beacon Mutual Property Insurance - Property Damage Claim Form",
        fontname="tibo",
        fontsize=13.5,
        subtitle="Personal Lines Claims Department - Policyholder Intake Form",
        subtitle_font="tiro",
        rule_width=1.8,
    )

    fb.add_heading("Section A: Policyholder Details", level=1, fontname="tibo", fontsize=11.0)
    fb.add_kv_lines(policyholder_fields, label_col_w=138.0, label_font="hebo", val_font="helv", fontsize=9.3, line_h=13.5, row_gap=3.5)
    fb.spacer(10.0)

    fb.add_heading("Section B: Incident Details", level=1, fontname="tibo", fontsize=11.0)
    fb.add_table(
        col_widths=[176.0, 328.0],
        rows=[{"cells": [k, v]} for k, v in incident_rows],
        header_rows=0,
        border_mode="grid",
        col_fonts=["hebo", "helv"],
        col_fills=[light_grey, None],
        min_row_h=22.0,
        table_kind="kv_2col",
        space_after=14.0,
    )

    fb.add_heading("Section C: Claim Eligibility Questions", level=1, fontname="tibo", fontsize=11.0)
    yn_rows = [{"cells": ["Question", "Yes", "No"], "is_header": True}]
    for q_text, is_yes in yes_no_questions:
        yn_rows.append({
            "cells": [
                q_text,
                {"checkbox": is_yes, "checkbox_label": "Yes"},
                {"checkbox": not is_yes, "checkbox_label": "No"},
            ]
        })

    fb.add_table(
        col_widths=[364.0, 70.0, 70.0],
        rows=yn_rows,
        header_rows=1,
        border_mode="horizontal",
        header_fill=rose_tint,
        col_fonts=["helv", "helv", "helv"],
        col_aligns=["left", "left", "left"],
        min_row_h=22.0,
        table_kind="data",
        space_after=10.0,
    )

    # Page 2
    fb.new_page()
    fb.add_heading("Section D: Schedule of Claimed Items", level=1, fontname="tibo", fontsize=11.0)
    claim_rows = [{"cells": ["Item", "Purchase date", "Value"], "is_header": True}]
    for item_name, pdate, val in claimed_items:
        claim_rows.append({"cells": [item_name, pdate, f"${val:,.2f}"]})
    claim_rows.append({
        "cells": [
            {"text": "Total Claimed Value", "span": 2, "align": "right", "font": "hebo"},
            {"text": f"${total_claimed:,.2f}", "align": "right", "font": "hebo"},
        ],
        "is_total": True,
        "fill": rose_tint,
    })

    fb.add_table(
        col_widths=[284.0, 110.0, 110.0],
        rows=claim_rows,
        header_rows=1,
        caption="Table 1: Itemized Damaged Property Valuation",
        border_mode="grid",
        header_fill=rose_tint,
        col_fonts=["helv", "cour", "helv"],
        col_aligns=["left", "center", "right"],
        min_row_h=22.0,
        table_kind="data",
        space_after=16.0,
    )

    fb.add_heading("Section E: Damage Type", level=1, fontname="tibo", fontsize=11.0)
    fb.add_checkbox_two_col(damage_types, fontname="helv", fontsize=9.3, line_h=18.5, space_after=14.0)

    fb.add_heading("Section F: Submission Instructions", level=1, fontname="tibo", fontsize=11.0)
    fb.add_list(instructions, ordered=True, fontname="helv", fontsize=9.2, line_h=13.5, space_after=16.0)

    fb.add_heading("Section G: Claimant Signature", level=1, fontname="tibo", fontsize=11.0)
    fb.spacer(10.0)
    fb.add_blanks_row(
        ["Claimant Signature:", "Date:"],
        label_font="hebo",
        fontsize=9.3,
        gap_between=26.0,
        fixed_lengths=[225.0, 125.0],
    )

    fb.save(output_dir)


# ---------------------------------------------------------------------------
# Document 5: event_catering_order.pdf (1 page)
# ---------------------------------------------------------------------------
def build_event_catering_order(output_dir):
    forest = (0.11, 0.31, 0.21)
    sage = (0.91, 0.95, 0.92)
    header_tint = (0.86, 0.92, 0.88)

    guests = 60

    client_fields = [
        ("Client Name:", "Priya Subramanian"),
        ("Organization:", "Alderbrook Biotech Inc."),
        ("Event Date:", "03/21/2025"),
        ("Guest Count:", str(guests)),
        ("Venue Name:", "Cascade Pavilion, Hall B"),
        ("Contact Phone:", "(503) 555-0162"),
    ]

    menu_sections = [
        (
            "Starters and Salads",
            [
                ("Roasted Beet and Goat Cheese Salad", "150 g", 9.00, True),
                ("Wild Mushroom Crostini", "3 pcs", 7.50, True),
                ("Butternut Squash Bisque", "200 ml", 6.50, False),
            ],
        ),
        (
            "Main Entrees and Desserts",
            [
                ("Herb-Crusted Atlantic Salmon", "180 g", 24.00, True),
                ("Braised Short Rib with Polenta", "200 g", 26.00, False),
                ("Roasted Cauliflower Risotto (Vegan)", "220 g", 18.00, False),
                ("Lemon Mascarpone Tart", "120 g", 8.50, True),
                ("Dark Chocolate Mousse", "110 g", 8.00, False),
            ],
        ),
    ]

    per_guest_price = sum(
        price for _, items in menu_sections for _, _, price, ordered in items if ordered
    )
    menu_subtotal = guests * per_guest_price
    service_fee = round(menu_subtotal * 0.18, 2)
    equipment_fee = 210.80
    estimated_total = round(menu_subtotal + service_fee + equipment_fee, 2)

    service_styles = [
        ("Buffet", False),
        ("Plated", True),
        ("Family style", False),
    ]

    cost_lines = [
        (f"Menu subtotal ({guests} guests at ${per_guest_price:,.2f})", f"${menu_subtotal:,.2f}"),
        ("Service and setup fee (18%)", f"${service_fee:,.2f}"),
        ("Equipment and linen rental", f"${equipment_fee:,.2f}"),
        ("Estimated total", f"${estimated_total:,.2f}"),
    ]

    notes_text = (
        "Catering staff will arrive at Cascade Pavilion Hall B at 10:30 AM for setup prior to the noon "
        "luncheon. Four gluten-free plated meals will be labeled separately and held at the service station."
    )

    fb = FormBuilder(
        stem="event_catering_order",
        title_meta="Briarwood Kitchen Catering - Event Order Form",
        subject_meta="Event Catering Order for Alderbrook Biotech Inc.",
        accent_color=forest,
    )

    fb.add_title(
        "Briarwood Kitchen Catering - Event Order Form",
        fontname="tibo",
        fontsize=15.0,
        subtitle="Seasonal Corporate Catering - Portland, Oregon",
        subtitle_font="heit",
        bar_fill=sage,
    )

    fb.add_heading("Client and Event Details", level=1, fontname="hebo", fontsize=10.2)
    fb.add_two_col_kv(client_fields, label_font="hebo", val_font="helv", fontsize=9.1, line_h=13.0, row_gap=3.5)
    fb.spacer(6.0)

    fb.add_heading("Menu Selection", level=1, fontname="hebo", fontsize=10.2)
    menu_rows = [{"cells": ["Dish", "Portion", "Price", "Order"], "is_header": True}]
    for sec_title, dishes in menu_sections:
        menu_rows.append({
            "cells": [{"text": sec_title, "span": 4, "font": "hebo", "align": "left"}],
            "is_section": True,
            "fill": sage,
        })
        for dish_name, portion, price, ordered in dishes:
            menu_rows.append({
                "cells": [
                    dish_name,
                    portion,
                    f"${price:,.2f}",
                    {"checkbox": ordered},
                ]
            })

    fb.add_table(
        col_widths=[274.0, 80.0, 80.0, 70.0],
        rows=menu_rows,
        header_rows=1,
        border_mode="grid",
        header_fill=header_tint,
        col_fonts=["helv", "helv", "cour", "helv"],
        col_aligns=["left", "center", "right", "center"],
        fontsize=8.9,
        line_h=11.5,
        pad_y=3.5,
        min_row_h=18.0,
        table_kind="data",
        checkbox_label_col=0,
        space_after=9.0,
    )

    fb.add_heading("Service Style", level=1, fontname="hebo", fontsize=10.2)
    fb.add_checkbox_row(service_styles, fontname="helv", fontsize=9.2, fixed_step=120.0, space_after=8.0)

    fb.add_heading("Cost Summary", level=1, fontname="hebo", fontsize=10.2, underline=False)
    fb.add_summary_lines(
        cost_lines,
        x_start=MARGIN_L,
        x_end=PAGE_W - MARGIN_R,
        fontname="helv",
        bold_font="hebo",
        amount_font="cour",
        bold_amount_font="cobo",
        fontsize=9.2,
        line_h=15.5,
        dotted=True,
        bold_last=True,
        space_after=9.0,
    )

    fb.add_heading("Delivery and Dietary Notes", level=1, fontname="hebo", fontsize=10.2)
    fb.add_paragraph(notes_text, fontname="helv", fontsize=9.0, line_h=12.8, space_after=12.0)

    fb.add_blanks_row(
        ["Client Approval Signature:"],
        label_font="hebo",
        fontsize=9.2,
        fixed_lengths=[240.0],
        space_after=4.0,
    )

    fb.save(output_dir)


def main():
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_forms_d.py OUTPUT_DIR\n")
        sys.exit(2)
    output_dir = sys.argv[1]
    os.makedirs(output_dir, exist_ok=True)

    build_bank_account_opening(output_dir)
    build_vehicle_rental_agreement(output_dir)
    build_employee_timesheet(output_dir)
    build_insurance_claim_form(output_dir)
    build_event_catering_order(output_dir)


if __name__ == "__main__":
    main()
