#!/usr/bin/env python3
"""Generate realistic HTML test documents and matching ground-truth JSON files.

Usage:
    python gen_bench_q.py OUTPUT_DIR
"""

import html
import json
from pathlib import Path
import sys


def clean_text(text):
    """Collapse internal whitespace to single spaces and strip ends."""
    return " ".join(str(text).split())


def esc(text):
    """HTML-escape text for safe embedding."""
    return html.escape(str(text), quote=True)


def fmt_money(cents):
    """Format integer cents as USD/CAD currency; negatives in parentheses."""
    dollars, rem = divmod(abs(cents), 100)
    formatted = f"${dollars:,}.{rem:02d}"
    if cents < 0:
        return f"({formatted})"
    return formatted


def to_roman_lower(num):
    """Convert a positive integer to a lowercase Roman numeral."""
    pairs = [
        (1000, "m"), (900, "cm"), (500, "d"), (400, "cd"),
        (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
        (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"),
    ]
    out = []
    n = num
    for val, sym in pairs:
        while n >= val:
            out.append(sym)
            n -= val
    return "".join(out)


def list_marker(index, style):
    """Return the exact marker string Chrome prints for an <ol> item."""
    if style == "decimal":
        return f"{index}."
    if style == "lower-alpha":
        return f"{chr(96 + index)}."
    if style == "upper-alpha":
        return f"{chr(64 + index)}."
    if style == "lower-roman":
        return f"{to_roman_lower(index)}."
    if style == "upper-roman":
        return f"{to_roman_lower(index).upper()}."
    return f"{index}."


class Cell:
    """Single table cell descriptor used for both HTML and ground truth."""

    def __init__(
        self,
        text="",
        colspan=1,
        rowspan=1,
        css_class="",
        badge_class="",
        checkbox=None,
    ):
        self.text = str(text)
        self.colspan = int(colspan)
        self.rowspan = int(rowspan)
        self.css_class = css_class
        self.badge_class = badge_class
        # Optional dict: {"checked": bool, "kind": "input" | "glyph"}
        self.checkbox = checkbox


class Row:
    """Single table row descriptor."""

    def __init__(self, cells, css_class=""):
        self.cells = [c if isinstance(c, Cell) else Cell(c) for c in cells]
        self.css_class = css_class


class DocumentBuilder:
    """Builds HTML and ground truth simultaneously from shared Python data."""

    def __init__(self, name):
        self.name = name
        self.parts = []
        self.headings = []
        self.list_items = []
        self.tables = []
        self.checkboxes = []

    def open_div(self, css_class=""):
        cls = f' class="{esc(css_class)}"' if css_class else ""
        self.parts.append(f"<div{cls}>")

    def close_div(self):
        self.parts.append("</div>")

    def heading(self, level_tag, text, css_class=""):
        if level_tag not in (1, 2, 3):
            raise ValueError("Only h1, h2, h3 headings are supported.")
        cleaned = clean_text(text)
        self.headings.append({"text": cleaned, "level": level_tag - 1})
        cls = f' class="{esc(css_class)}"' if css_class else ""
        self.parts.append(f"<h{level_tag}{cls}>{esc(cleaned)}</h{level_tag}>")

    def h1(self, text, css_class=""):
        self.heading(1, text, css_class=css_class)

    def h2(self, text, css_class=""):
        self.heading(2, text, css_class=css_class)

    def h3(self, text, css_class=""):
        self.heading(3, text, css_class=css_class)

    def p(self, text, css_class=""):
        cls = f' class="{esc(css_class)}"' if css_class else ""
        self.parts.append(f"<p{cls}>{esc(clean_text(text))}</p>")

    def p_segments(self, segments, css_class=""):
        """Emit a paragraph from (tag_or_None, css_class, text) tuples."""
        cls = f' class="{esc(css_class)}"' if css_class else ""
        chunks = []
        for tag, seg_cls, text in segments:
            escaped = esc(text)
            if tag:
                s_cls = f' class="{esc(seg_cls)}"' if seg_cls else ""
                chunks.append(f"<{tag}{s_cls}>{escaped}</{tag}>")
            else:
                chunks.append(escaped)
        self.parts.append(f"<p{cls}>{''.join(chunks)}</p>")

    def add_checkbox_paragraph(self, label_text, checked, kind="input", css_class="checkbox-row"):
        """Add a paragraph-level checkbox (outside any table)."""
        self.checkboxes.append({
            "checked": bool(checked),
            "in_table": False,
            "kind": kind,
        })
        cls = f' class="{esc(css_class)}"' if css_class else ""
        cleaned = clean_text(label_text)
        if kind == "input":
            chk = " checked" if checked else ""
            self.parts.append(
                f'<p{cls}><label><input type="checkbox"{chk}> {esc(cleaned)}</label></p>'
            )
        elif kind == "glyph":
            glyph = "\u2612" if checked else "\u2610"
            self.parts.append(f"<p{cls}>{glyph} {esc(cleaned)}</p>")
        else:
            raise ValueError(f"Unknown checkbox kind: {kind}")

    def _render_list_html(self, items, ordered=False, style="decimal", css_class=""):
        tag = "ol" if ordered else "ul"
        attrs = []
        if css_class:
            attrs.append(f'class="{esc(css_class)}"')
        if ordered and style != "decimal":
            attrs.append(f'style="list-style-type: {esc(style)};"')
        attr_str = (" " + " ".join(attrs)) if attrs else ""
        lines = [f"<{tag}{attr_str}>"]
        for idx, item in enumerate(items, start=1):
            if isinstance(item, tuple):
                text, sub_items, sub_ordered, sub_style = item
            else:
                text, sub_items, sub_ordered, sub_style = item, None, False, "decimal"
            cleaned = clean_text(text)
            marker = list_marker(idx, style) if ordered else None
            self.list_items.append({"text": cleaned, "label": marker})
            if sub_items:
                nested = self._render_list_html(
                    sub_items, ordered=sub_ordered, style=sub_style
                )
                lines.append(f"<li>{esc(cleaned)}\n{nested}\n</li>")
            else:
                lines.append(f"<li>{esc(cleaned)}</li>")
        lines.append(f"</{tag}>")
        return "\n".join(lines)

    def add_list(self, items, ordered=False, style="decimal", css_class=""):
        self.parts.append(
            self._render_list_html(
                items, ordered=ordered, style=style, css_class=css_class
            )
        )

    def add_table(
        self,
        head_rows,
        body_rows,
        foot_rows=None,
        caption=None,
        caption_mode="p",
        css_class="",
    ):
        """Emit an HTML table and record its exact logical grid and merges."""
        head_rows = [r if isinstance(r, Row) else Row(r) for r in (head_rows or [])]
        body_rows = [r if isinstance(r, Row) else Row(r) for r in (body_rows or [])]
        foot_rows = [r if isinstance(r, Row) else Row(r) for r in (foot_rows or [])]

        all_rows = head_rows + body_rows + foot_rows
        grid = []
        occupied = {}
        merges = []
        max_cols = 0

        for r_idx, row in enumerate(all_rows):
            while len(grid) <= r_idx:
                grid.append([])
            c_idx = 0
            for cell in row.cells:
                while (r_idx, c_idx) in occupied:
                    c_idx += 1
                rs = cell.rowspan
                cs = cell.colspan
                needed_rows = r_idx + rs
                while len(grid) < needed_rows:
                    grid.append([])
                needed_cols = c_idx + cs
                if needed_cols > max_cols:
                    max_cols = needed_cols
                cell_text = clean_text(cell.text)
                if cell.checkbox is not None:
                    self.checkboxes.append({
                        "checked": bool(cell.checkbox["checked"]),
                        "in_table": True,
                        "kind": cell.checkbox["kind"],
                    })
                for rr in range(r_idx, r_idx + rs):
                    while len(grid[rr]) < needed_cols:
                        grid[rr].append("")
                    for cc in range(c_idx, c_idx + cs):
                        if (rr, cc) in occupied:
                            raise ValueError(f"Overlapping table cell at ({rr}, {cc})")
                        occupied[(rr, cc)] = True
                        if rr == r_idx and cc == c_idx:
                            grid[rr][cc] = cell_text
                        else:
                            grid[rr][cc] = None
                if rs > 1 or cs > 1:
                    merges.append([r_idx, c_idx, rs, cs])
                c_idx += cs

        for row_vals in grid:
            while len(row_vals) < max_cols:
                row_vals.append("")

        cleaned_caption = clean_text(caption) if caption is not None else None
        self.tables.append({
            "caption": cleaned_caption,
            "header_rows": len(head_rows),
            "cells": grid,
            "merges": merges,
        })

        def render_section(section_tag, rows, cell_tag):
            if not rows:
                return ""
            out = [f"<{section_tag}>"]
            for row in rows:
                r_cls = f' class="{esc(row.css_class)}"' if row.css_class else ""
                out.append(f"<tr{r_cls}>")
                for cell in row.cells:
                    attrs = []
                    if cell.css_class:
                        attrs.append(f'class="{esc(cell.css_class)}"')
                    if cell.colspan > 1:
                        attrs.append(f'colspan="{cell.colspan}"')
                    if cell.rowspan > 1:
                        attrs.append(f'rowspan="{cell.rowspan}"')
                    attr_str = (" " + " ".join(attrs)) if attrs else ""
                    text_clean = clean_text(cell.text)
                    content_parts = []
                    if cell.checkbox is not None:
                        if cell.checkbox["kind"] == "input":
                            chk = " checked" if cell.checkbox["checked"] else ""
                            content_parts.append(f'<input type="checkbox"{chk}>')
                        elif cell.checkbox["kind"] == "glyph":
                            content_parts.append(
                                "\u2612" if cell.checkbox["checked"] else "\u2610"
                            )
                    if text_clean:
                        if cell.badge_class:
                            content_parts.append(
                                f'<span class="{esc(cell.badge_class)}">{esc(text_clean)}</span>'
                            )
                        else:
                            content_parts.append(esc(text_clean))
                    inner = " ".join(content_parts)
                    out.append(f"<{cell_tag}{attr_str}>{inner}</{cell_tag}>")
                out.append("</tr>")
            out.append(f"</{section_tag}>")
            return "\n".join(out)

        if cleaned_caption is not None and caption_mode == "p":
            self.parts.append(f'<p class="caption">{esc(cleaned_caption)}</p>')

        t_cls = f' class="{esc(css_class)}"' if css_class else ""
        t_lines = [f"<table{t_cls}>"]
        if cleaned_caption is not None and caption_mode == "caption":
            t_lines.append(f"<caption>{esc(cleaned_caption)}</caption>")
        if head_rows:
            t_lines.append(render_section("thead", head_rows, "th"))
        if body_rows:
            t_lines.append(render_section("tbody", body_rows, "td"))
        if foot_rows:
            t_lines.append(render_section("tfoot", foot_rows, "td"))
        t_lines.append("</table>")
        self.parts.append("\n".join(t_lines))

    def render_html(self, title, css):
        body_html = "\n".join(self.parts)
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '<meta charset="utf-8">\n'
            f"<title>{esc(clean_text(title))}</title>\n"
            "<style>\n"
            f"{css.strip()}\n"
            "</style>\n"
            "</head>\n"
            "<body>\n"
            f"{body_html}\n"
            "</body>\n"
            "</html>\n"
        )

    def truth_dict(self):
        return {
            "document": f"{self.name}.pdf",
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
        }


# ---------------------------------------------------------------------------
# 1. bank_reconciliation.html (2 pages, A4)
# ---------------------------------------------------------------------------

def build_bank_reconciliation():
    doc = DocumentBuilder("bank_reconciliation")

    css = """
@page {
  size: A4;
  margin: 16mm 16mm 18mm 16mm;
  @bottom-right {
    content: "Page " counter(page) " of " counter(pages);
    font-family: Arial, Helvetica, sans-serif;
    font-size: 8.5pt;
    color: #555555;
  }
}
* {
  box-sizing: border-box;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  line-height: 1.4;
  color: #1f2937;
  margin: 0;
}
h1 {
  font-size: 17pt;
  color: #111827;
  margin: 0 0 4px 0;
  border-bottom: 2px solid #1e3a5f;
  padding-bottom: 6px;
}
.subtitle {
  font-size: 9.5pt;
  color: #4b5563;
  margin: 0 0 14px 0;
}
h2 {
  font-size: 11.5pt;
  color: #1e3a5f;
  margin: 14px 0 6px 0;
  break-after: avoid;
}
table.account-info {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 12px;
}
table.account-info td {
  border: none;
  padding: 3.5px 6px 3.5px 0;
  vertical-align: top;
}
table.account-info td.key {
  width: 28%;
  font-weight: bold;
  color: #374151;
}
table.recon-table {
  width: 100%;
  border-collapse: collapse;
  margin-top: 4px;
  margin-bottom: 12px;
  font-size: 9pt;
}
table.recon-table thead {
  display: table-header-group;
}
table.recon-table tr {
  break-inside: avoid;
}
table.recon-table th,
table.recon-table td {
  border: 1px solid #cbd5e1;
  padding: 5.5px 8px;
  vertical-align: middle;
}
table.recon-table th {
  background-color: #1e3a5f;
  color: #ffffff;
  text-align: left;
  font-weight: bold;
}
table.recon-table th.num,
table.recon-table td.num {
  text-align: right;
  white-space: nowrap;
}
table.recon-table td.center {
  text-align: center;
  white-space: nowrap;
}
table.recon-table tr.section-row td {
  background-color: #e8eef5;
  font-weight: bold;
  color: #1e3a5f;
}
table.recon-table tr.subtotal-row td {
  background-color: #f8fafc;
  font-weight: bold;
}
table.recon-table tr.reconciled-row td {
  background-color: #dbeafe;
  font-weight: bold;
  border-top: 2px solid #1e3a5f;
  border-bottom: 2px solid #1e3a5f;
}
.note-box {
  background-color: #f9fafb;
  border-left: 3px solid #1e3a5f;
  padding: 9px 12px;
  margin: 10px 0 14px 0;
  font-size: 9pt;
}
.approval-strip {
  display: flex;
  justify-content: space-between;
  gap: 24px;
  margin-top: 18px;
  padding-top: 10px;
  border-top: 1px solid #d1d5db;
  font-size: 9pt;
}
.approval-col {
  flex: 1;
}
.approval-col p {
  margin: 3px 0;
}
"""

    bank_balance = 14872045  # $148,720.45

    deposits = [
        ("Customer EFT — Halcyon Construction Ltd.", "DEP-1041", "2025-10-29", 845000),
        ("Cheque deposit — Redline Logistics Corp.", "DEP-1042", "2025-10-29", 412550),
        ("Merchant card batch settlement #418", "DEP-1043", "2025-10-30", 289075),
        ("Customer EFT — Cascade Millwork Inc.", "DEP-1044", "2025-10-30", 634000),
        ("Cheque deposit — Boreal Mechanical Services", "DEP-1045", "2025-10-30", 197520),
        ("Customer wire — Pacific Valve & Fitting", "DEP-1046", "2025-10-30", 1120000),
        ("Merchant card batch settlement #419", "DEP-1047", "2025-10-31", 341560),
        ("Counter cheque deposit — Elmwood Builders", "DEP-1048", "2025-10-31", 268000),
        ("Customer EFT — Summit Fabrication Group", "DEP-1049", "2025-10-31", 591040),
        ("Cheque deposit — Harborview Utilities", "DEP-1050", "2025-10-31", 154085),
        ("Merchant card batch settlement #420", "DEP-1051", "2025-10-31", 219530),
        ("Night depository drop — Branch #014", "DEP-1052", "2025-10-31", 378000),
    ]

    cheques = [
        ("Apex Fasteners & Hardware", "CHQ-8814", "2025-10-08", -142000),
        ("Metro Freight & Cartage Ltd.", "CHQ-8821", "2025-10-14", -318540),
        ("Clearwater Packaging Solutions", "CHQ-8829", "2025-10-17", -264000),
        ("Granite Steel Distributors", "CHQ-8834", "2025-10-20", -987550),
        ("City Power & Water Utility", "CHQ-8837", "2025-10-21", -189215),
        ("Vanguard Safety Gear Co.", "CHQ-8840", "2025-10-22", -114500),
        ("Precision Tool Grinding Inc.", "CHQ-8842", "2025-10-23", -231075),
        ("Northern Office Interiors", "CHQ-8845", "2025-10-24", -89025),
        ("Pacific Lubricants & Oils", "CHQ-8848", "2025-10-25", -426000),
        ("Ironclad Equipment Rentals", "CHQ-8850", "2025-10-27", -575000),
        ("Westcoast Industrial Gases", "CHQ-8853", "2025-10-28", -163580),
        ("Sterling Legal LLP — Monthly Retainer", "CHQ-8855", "2025-10-28", -350000),
        ("Beacon Janitorial Services", "CHQ-8857", "2025-10-29", -128000),
        ("Kestrel Courier & Express", "CHQ-8859", "2025-10-29", -74260),
        ("Summit Hydraulics & Seals", "CHQ-8861", "2025-10-30", -491500),
        ("Allied Calibration Labs", "CHQ-8863", "2025-10-30", -156000),
        ("Riverfront Warehouse Leasing", "CHQ-8865", "2025-10-31", -1240000),
        ("Bayside Fire & Alarm Systems", "CHQ-8867", "2025-10-31", -98550),
    ]

    deposits_total = sum(item[3] for item in deposits)
    cheques_total = sum(item[3] for item in cheques)
    reconciled_balance = bank_balance + deposits_total + cheques_total

    interest_earned = 18425  # $184.25
    bank_service_fee = -6500  # ($65.00)
    gl_unadjusted = reconciled_balance - interest_earned - bank_service_fee

    doc.h1("Bank Reconciliation Statement")
    doc.p(
        "Northbridge Industrial Supply Ltd. — Monthly Cash Control Schedule",
        css_class="subtitle",
    )

    doc.h2("Account Details")
    account_rows = [
        ("Company Name", "Northbridge Industrial Supply Ltd."),
        ("Financial Institution", "First Meridian Bank — Downtown Commercial Branch"),
        ("Account Title", "Operating Chequing Account (GL 1010-CAD)"),
        ("Account Number", "409-88214-07"),
        ("Currency", "Canadian Dollars (CAD)"),
        ("Statement Period", "October 1, 2025 to October 31, 2025"),
        ("Prepared By", "M. Alvarez, CPA — Senior Staff Accountant"),
        ("Reconciliation Date", "November 4, 2025"),
    ]
    doc.add_table(
        head_rows=[],
        body_rows=[
            Row([Cell(k, css_class="key"), Cell(v)]) for k, v in account_rows
        ],
        css_class="account-info",
    )

    doc.h2("Reconciliation Schedule")
    recon_head = [
        Row([
            Cell("Item"),
            Cell("Reference"),
            Cell("Date"),
            Cell("Amount", css_class="num"),
        ])
    ]
    recon_body = [
        Row([
            Cell("Balance per bank statement"),
            Cell("STMT-2025-10", css_class="center"),
            Cell("2025-10-31", css_class="center"),
            Cell(fmt_money(bank_balance), css_class="num"),
        ]),
        Row([Cell("Add: deposits in transit", colspan=4)], css_class="section-row"),
    ]
    for item, ref, dt, amt in deposits:
        recon_body.append(
            Row([
                Cell(item),
                Cell(ref, css_class="center"),
                Cell(dt, css_class="center"),
                Cell(fmt_money(amt), css_class="num"),
            ])
        )
    recon_body.append(
        Row(
            [
                Cell("Subtotal — deposits in transit"),
                Cell(""),
                Cell(""),
                Cell(fmt_money(deposits_total), css_class="num"),
            ],
            css_class="subtotal-row",
        )
    )
    recon_body.append(
        Row([Cell("Less: outstanding cheques", colspan=4)], css_class="section-row")
    )
    for item, ref, dt, amt in cheques:
        recon_body.append(
            Row([
                Cell(item),
                Cell(ref, css_class="center"),
                Cell(dt, css_class="center"),
                Cell(fmt_money(amt), css_class="num"),
            ])
        )
    recon_body.append(
        Row(
            [
                Cell("Subtotal — outstanding cheques"),
                Cell(""),
                Cell(""),
                Cell(fmt_money(cheques_total), css_class="num"),
            ],
            css_class="subtotal-row",
        )
    )
    recon_body.append(
        Row(
            [
                Cell("Reconciled balance"),
                Cell(""),
                Cell("2025-10-31", css_class="center"),
                Cell(fmt_money(reconciled_balance), css_class="num"),
            ],
            css_class="reconciled-row",
        )
    )

    doc.add_table(
        head_rows=recon_head,
        body_rows=recon_body,
        css_class="recon-table",
    )

    note_body = (
        f" The reconciled balance of {fmt_money(reconciled_balance)} agrees exactly with the "
        f"adjusted General Ledger cash balance (Account 1010-CAD), calculated from the unadjusted "
        f"book balance of {fmt_money(gl_unadjusted)} plus October bank interest income of "
        f"{fmt_money(interest_earned)} less monthly commercial account fees of "
        f"{fmt_money(abs(bank_service_fee))}. All twelve deposits in transit cleared between "
        "November 1 and November 3, 2025. Outstanding cheques are monitored monthly and any item "
        "uncleared after 180 days is investigated for reissue or stop-payment."
    )
    doc.p_segments(
        [("strong", "", "Note:"), (None, "", note_body)],
        css_class="note-box",
    )

    doc.open_div("approval-strip")
    doc.open_div("approval-col")
    doc.p_segments([("strong", "", "Prepared by: "), (None, "", "M. Alvarez, CPA")])
    doc.p_segments([("strong", "", "Date: "), (None, "", "November 4, 2025")])
    doc.close_div()
    doc.open_div("approval-col")
    doc.p_segments([("strong", "", "Reviewed & Approved by: "), (None, "", "D. Chen, Controller")])
    doc.p_segments([("strong", "", "Date: "), (None, "", "November 5, 2025")])
    doc.close_div()
    doc.close_div()

    return doc, doc.render_html("Bank Reconciliation Statement", css)


# ---------------------------------------------------------------------------
# 2. job_posting.html (1-2 pages, Letter)
# ---------------------------------------------------------------------------

def build_job_posting():
    doc = DocumentBuilder("job_posting")

    css = """
@page {
  size: Letter;
  margin: 0.65in 0.72in 0.7in 0.72in;
  @bottom-right {
    content: "Page " counter(page) " of " counter(pages);
    font-family: Arial, Helvetica, sans-serif;
    font-size: 8.5pt;
    color: #6b7280;
  }
}
* {
  box-sizing: border-box;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.8pt;
  line-height: 1.48;
  color: #1f2937;
  margin: 0;
}
.company-banner {
  background-color: #0f2942;
  color: #ffffff;
  padding: 14px 18px;
  border-radius: 4px;
  margin-bottom: 16px;
}
.company-banner .brand-name {
  font-size: 13pt;
  font-weight: bold;
  margin: 0 0 2px 0;
}
.company-banner .brand-sub {
  font-size: 9pt;
  color: #cbd5e1;
  margin: 0;
}
h1 {
  font-size: 18pt;
  color: #111827;
  margin: 0 0 12px 0;
}
.details-strip {
  display: flex;
  justify-content: space-between;
  background-color: #f3f6fa;
  border: 1px solid #d7e0ea;
  border-radius: 4px;
  padding: 10px 12px;
  margin-bottom: 16px;
}
.detail-item {
  flex: 1;
  padding: 0 10px;
  border-right: 1px solid #cbd5e1;
}
.detail-item:first-child {
  padding-left: 2px;
}
.detail-item:last-child {
  border-right: none;
  padding-right: 2px;
}
.detail-label {
  font-size: 8pt;
  font-weight: bold;
  color: #4b5563;
  margin: 0 0 2px 0;
}
.detail-value {
  font-size: 9.5pt;
  font-weight: bold;
  color: #0f2942;
  margin: 0;
}
h2 {
  font-size: 12pt;
  color: #0f2942;
  margin: 16px 0 6px 0;
  border-bottom: 1px solid #dbe4ee;
  padding-bottom: 3px;
  break-after: avoid;
}
p {
  margin: 0 0 8px 0;
}
ul, ol {
  margin: 4px 0 10px 0;
  padding-left: 22px;
}
li {
  margin-bottom: 5px;
}
table.benefits-table {
  width: 100%;
  border-collapse: collapse;
  margin: 8px 0 14px 0;
  font-size: 9.3pt;
}
table.benefits-table thead {
  display: table-header-group;
}
table.benefits-table tr {
  break-inside: avoid;
}
table.benefits-table th,
table.benefits-table td {
  border: none;
  padding: 7px 10px;
  text-align: left;
  vertical-align: top;
}
table.benefits-table th {
  background-color: #dce6f2;
  color: #0f2942;
  font-weight: bold;
}
table.benefits-table tbody tr:nth-child(odd) {
  background-color: #ffffff;
}
table.benefits-table tbody tr:nth-child(even) {
  background-color: #f4f7fb;
}
table.benefits-table td.benefit-name {
  width: 30%;
  font-weight: bold;
  color: #111827;
}
.eeo-note {
  margin-top: 14px;
  padding-top: 10px;
  border-top: 1px solid #e5e7eb;
  font-size: 8.5pt;
  color: #4b5563;
}
"""

    doc.open_div("company-banner")
    doc.p("Verve Robotics & Automation Inc.", css_class="brand-name")
    doc.p("Careers — Autonomous Fleet Platform & Core Infrastructure", css_class="brand-sub")
    doc.close_div()

    doc.h1("Senior Distributed Systems Engineer")

    strip_items = [
        ("Location", "Seattle, WA (Hybrid)"),
        ("Type", "Full-Time"),
        ("Salary", "$175,000 – $210,000 / yr"),
        ("Posted", "October 14, 2025"),
    ]
    doc.open_div("details-strip")
    for label, value in strip_items:
        doc.open_div("detail-item")
        doc.p(label, css_class="detail-label")
        doc.p(value, css_class="detail-value")
        doc.close_div()
    doc.close_div()

    doc.h2("About the Role")
    doc.p(
        "Verve Robotics builds warehouse orchestration software that coordinates more than "
        "14,000 autonomous mobile robots across fulfillment centers in North America and Europe. "
        "As a Senior Distributed Systems Engineer on our Fleet Control Platform team, you will "
        "architect low-latency routing, telemetry ingestion, and state-replication services that "
        "operate reliably under strict real-time constraints."
    )
    doc.p(
        "You will partner closely with embedded robotics engineers, site reliability specialists, "
        "and product managers to take high-throughput backend systems from architectural design "
        "through multi-region production rollout."
    )

    doc.h2("Key Responsibilities")
    responsibilities = [
        "Design, implement, and maintain fault-tolerant distributed services handling over 120,000 robot telemetry events per second with sub-50 ms p99 latency.",
        "Lead architecture reviews for state synchronization, consensus protocols, and graceful degradation during intermittent warehouse network partitions.",
        "Build automated load-testing harnesses and fault-injection suites that simulate peak holiday fulfillment traffic before every major release.",
        "Collaborate with embedded firmware teams to evolve binary wire protocols and backward-compatible API contracts across heterogeneous robot fleets.",
        "Improve observability across microservices through structured logging, distributed tracing, and actionable SLO alerting dashboards.",
        "Mentor mid-level and junior engineers through constructive code reviews, design feedback, and pairing sessions.",
        "Participate in a balanced primary on-call rotation (one week every eight weeks) with compensated recovery time and blameless postmortems.",
    ]
    doc.add_list(responsibilities, ordered=False)

    doc.h2("Requirements")
    requirements = [
        "Six or more years of professional software engineering experience building production distributed backend systems.",
        "Strong proficiency in Go, Rust, or Java, with deep familiarity with concurrency primitives, memory profiling, and network I/O.",
        "Demonstrated experience operating event-streaming platforms such as Apache Kafka, NATS, or Amazon Kinesis at high throughput.",
        "Hands-on expertise with relational and time-series datastores (PostgreSQL, ClickHouse, or TimescaleDB) including query optimization and partitioning.",
        "Proven track record diagnosing subtle production incidents involving distributed locks, clock skew, tail latency, or cascading retries.",
        "Clear written and verbal communication skills, including authoring concise technical design documents for cross-functional stakeholders.",
    ]
    doc.add_list(requirements, ordered=True, style="decimal")

    doc.h2("Preferred Qualifications")
    preferred = [
        "Experience with Kubernetes operator development, Envoy proxies, or gRPC streaming architectures.",
        "Background in robotics, industrial IoT, logistics dispatch, or real-time geospatial routing systems.",
        "Familiarity with formal verification tools (TLA+) or deterministic simulation testing.",
        "Prior contributions to open-source networking, storage, or observability projects.",
    ]
    doc.add_list(preferred, ordered=False)

    doc.h2("Compensation & Benefits")
    doc.p(
        "In addition to base salary, this role includes annual performance bonus eligibility, "
        "equity grants, and a comprehensive benefits package starting on day one:"
    )
    benefits = [
        ("Health, Dental & Vision", "100% employer-paid medical, dental, and vision premiums for employees and 85% coverage for eligible dependents."),
        ("401(k) Retirement Plan", "Automatic 4% employer match with immediate vesting on all employee and company contributions."),
        ("Equity & Annual Bonus", "Initial four-year RSU grant plus a target 15% annual performance bonus tied to company and team goals."),
        ("Paid Time Off", "20 days of accrued vacation, 11 paid company holidays, and 10 paid sick and mental-health days per year."),
        ("Parental Leave", "16 weeks of fully paid parental leave for all birth, adoptive, and foster parents, plus a phased return schedule."),
        ("Learning & Conferences", "$3,000 annual stipend for books, technical courses, certifications, and industry conference travel."),
        ("Home Office Setup", "$1,500 one-time workstation allowance for ergonomic furniture, monitors, and peripherals, plus $100/month internet reimbursement."),
        ("Commuter & Wellness", "$150/month transit or parking benefit for hybrid Seattle days and $100/month fitness or wellness reimbursement."),
    ]
    doc.add_table(
        head_rows=[Row([Cell("Benefit"), Cell("Details")])],
        body_rows=[
            Row([Cell(b, css_class="benefit-name"), Cell(d)]) for b, d in benefits
        ],
        css_class="benefits-table",
    )

    doc.h2("Hiring Process")
    hiring_steps = [
        "30-minute introductory call with a technical recruiter to discuss role scope, compensation range, and mutual expectations.",
        "60-minute practical coding and debugging session focused on concurrent data processing in your preferred language.",
        "Two 60-minute virtual panel interviews covering distributed systems architecture and a past-project deep dive with senior engineers.",
        "45-minute conversation with the VP of Platform Engineering covering roadmap priorities and team culture.",
    ]
    doc.add_list(hiring_steps, ordered=True, style="decimal")

    doc.p(
        "Verve Robotics & Automation Inc. is an equal opportunity employer. All qualified "
        "applicants receive consideration for employment regardless of race, color, religion, "
        "sex, sexual orientation, gender identity, national origin, disability, or veteran status. "
        "Requisition ID: ENG-2025-412.",
        css_class="eeo-note",
    )

    return doc, doc.render_html("Senior Distributed Systems Engineer — Verve Robotics", css)


# ---------------------------------------------------------------------------
# 3. lab_equipment_inventory.html (2-3 pages, A4 landscape)
# ---------------------------------------------------------------------------

def build_lab_equipment_inventory():
    doc = DocumentBuilder("lab_equipment_inventory")

    css = """
@page {
  size: A4 landscape;
  margin: 12mm 12mm 14mm 12mm;
  @bottom-right {
    content: "Page " counter(page) " of " counter(pages);
    font-family: Verdana, Arial, sans-serif;
    font-size: 7.5pt;
    color: #555555;
  }
}
* {
  box-sizing: border-box;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
body {
  font-family: Verdana, Arial, sans-serif;
  font-size: 8.5pt;
  line-height: 1.38;
  color: #1f2937;
  margin: 0;
}
h1 {
  font-size: 14.5pt;
  color: #111827;
  margin: 0 0 4px 0;
}
.meta-line {
  font-size: 8.2pt;
  color: #4b5563;
  margin: 0 0 10px 0;
  padding-bottom: 6px;
  border-bottom: 1.5px solid #334155;
}
p.caption {
  font-size: 8.5pt;
  font-weight: bold;
  color: #1e293b;
  margin: 4px 0 5px 0;
}
table.inventory-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 8pt;
  line-height: 1.35;
}
table.inventory-table thead {
  display: table-header-group;
}
table.inventory-table tr {
  break-inside: avoid;
}
table.inventory-table th,
table.inventory-table td {
  border: 1px solid #cbd5e1;
  padding: 5.5px 6px;
  text-align: left;
  vertical-align: middle;
}
table.inventory-table th {
  background-color: #1e293b;
  color: #ffffff;
  font-weight: bold;
  white-space: nowrap;
}
table.inventory-table tbody tr:nth-child(even) {
  background-color: #f8fafc;
}
table.inventory-table td.nowrap {
  white-space: nowrap;
}
table.inventory-table td.status-cell {
  text-align: center;
  white-space: nowrap;
}
.badge {
  display: inline-block;
  padding: 2px 7px;
  border-radius: 10px;
  font-size: 7.5pt;
  font-weight: bold;
}
.badge-active {
  background-color: #d1fae5;
  color: #065f46;
}
.badge-due-soon {
  background-color: #fef3c7;
  color: #92400e;
}
.badge-overdue {
  background-color: #fee2e2;
  color: #991b1b;
}
.badge-maintenance {
  background-color: #dbeafe;
  color: #1e40af;
}
.badge-retired {
  background-color: #e5e7eb;
  color: #374151;
}
h2 {
  font-size: 10.5pt;
  color: #1e293b;
  margin: 14px 0 4px 0;
  break-after: avoid;
}
.summary-text {
  font-size: 8.2pt;
  margin: 0;
}
"""

    status_badge_map = {
        "Active": "badge badge-active",
        "Due Soon": "badge badge-due-soon",
        "Overdue": "badge badge-overdue",
        "Maintenance": "badge badge-maintenance",
        "Retired": "badge badge-retired",
    }

    records = [
        ("LAB-0101", "HPLC Chromatography System", "Agilent Technologies", "1260 Infinity II", "Bldg B — Rm 204", "2025-06-12", "2025-12-12", "Due Soon"),
        ("LAB-0102", "Triple Quadrupole LC-MS/MS", "Waters Corporation", "Xevo TQ-S micro", "Bldg B — Rm 204", "2025-08-18", "2026-02-18", "Active"),
        ("LAB-0103", "Gas Chromatograph Mass Spectrometer", "Shimadzu", "GCMS-QP2020 NX", "Bldg B — Rm 206", "2025-04-03", "2025-10-03", "Overdue"),
        ("LAB-0104", "FTIR Infrared Spectrometer", "Thermo Fisher Scientific", "Nicolet iS20", "Bldg B — Rm 208", "2025-09-10", "2026-03-10", "Active"),
        ("LAB-0105", "Analytical Microbalance (0.01 mg)", "Mettler Toledo", "XPR205", "Bldg B — Rm 201", "2025-10-01", "2026-04-01", "Active"),
        ("LAB-0106", "Analytical Balance (0.1 mg)", "Sartorius", "Cubis II MCA224S", "Bldg B — Rm 201", "2025-06-20", "2025-12-20", "Due Soon"),
        ("LAB-0107", "UV-Vis Dual-Beam Spectrophotometer", "PerkinElmer", "Lambda 365+", "Bldg B — Rm 208", "2025-07-14", "2026-01-14", "Active"),
        ("LAB-0108", "ICP-OES Optical Emission Spectrometer", "Agilent Technologies", "5800 VDV", "Bldg B — Rm 210", "2025-05-08", "2025-11-08", "Maintenance"),
        ("LAB-0109", "Karl Fischer Coulometric Titrator", "Metrohm", "917 Coulometer", "Bldg B — Rm 205", "2025-09-22", "2026-03-22", "Active"),
        ("LAB-0110", "Automated Potentiometric Titrator", "Mettler Toledo", "Excellence T7", "Bldg B — Rm 205", "2025-08-05", "2026-02-05", "Active"),
        ("LAB-0111", "Benchtop pH / Conductivity Meter #1", "Thermo Fisher Scientific", "Orion Star A215", "Bldg B — Rm 202", "2025-10-15", "2026-01-15", "Active"),
        ("LAB-0112", "Benchtop pH / Conductivity Meter #2", "Hach", "HQ4300 Multi", "Bldg B — Rm 202", "2025-07-01", "2025-10-01", "Overdue"),
        ("LAB-0113", "Refrigerated High-Speed Centrifuge", "Eppendorf", "5910 Ri", "Bldg A — Rm 112", "2025-09-04", "2026-03-04", "Active"),
        ("LAB-0114", "Ultracentrifuge Floor Unit", "Beckman Coulter", "Optima XPN-90", "Bldg A — Rm 114", "2025-06-25", "2025-12-25", "Due Soon"),
        ("LAB-0115", "Steam Sterilizer Autoclave (120 L)", "Tuttnauer", "5075ELV-D", "Bldg A — Rm 118", "2025-08-29", "2026-02-28", "Active"),
        ("LAB-0116", "Ultrapure Water Purification System", "MilliporeSigma", "Milli-Q IQ 7000", "Bldg B — Rm 203", "2025-10-09", "2026-04-09", "Active"),
        ("LAB-0117", "Differential Scanning Calorimeter", "TA Instruments", "Discovery DSC 250", "Bldg C — Rm 302", "2025-07-19", "2026-01-19", "Active"),
        ("LAB-0118", "Thermogravimetric Analyzer", "TA Instruments", "Discovery TGA 550", "Bldg C — Rm 302", "2025-05-30", "2025-11-30", "Due Soon"),
        ("LAB-0119", "Rotary Viscometer & Rheometer", "Anton Paar", "MCR 302e", "Bldg C — Rm 304", "2025-08-11", "2026-02-11", "Active"),
        ("LAB-0120", "Digital Density Meter", "Anton Paar", "DMA 4501", "Bldg C — Rm 304", "2025-09-16", "2026-03-16", "Active"),
        ("LAB-0121", "Benchtop NMR Spectrometer (60 MHz)", "Bruker", "Fourier 80", "Bldg C — Rm 306", "2025-04-28", "2025-10-28", "Maintenance"),
        ("LAB-0122", "Real-Time PCR Thermal Cycler", "Bio-Rad", "CFX Opus 96", "Bldg A — Rm 109", "2025-09-02", "2026-03-02", "Active"),
        ("LAB-0123", "Microplate Absorbance & Fluorescence Reader", "BioTek", "Synergy H1", "Bldg A — Rm 109", "2025-07-24", "2026-01-24", "Active"),
        ("LAB-0124", "CO2 Incubator (170 L Jacketed)", "Memmert", "ICO150med", "Bldg A — Rm 110", "2025-06-15", "2025-12-15", "Due Soon"),
        ("LAB-0125", "Biosafety Cabinet Class II Type A2", "Labconco", "Purifier Logic+ 6ft", "Bldg A — Rm 110", "2025-08-08", "2026-02-08", "Active"),
        ("LAB-0126", "Stability Test Chamber (25 C / 60% RH)", "Binder", "KBF 720", "Bldg C — Rm 310", "2025-09-12", "2026-03-12", "Active"),
        ("LAB-0127", "Stability Test Chamber (40 C / 75% RH)", "Binder", "KBF 720", "Bldg C — Rm 310", "2025-09-12", "2026-03-12", "Active"),
        ("LAB-0128", "Vacuum Drying Oven", "Memmert", "VO49", "Bldg C — Rm 308", "2025-03-14", "2025-09-14", "Overdue"),
        ("LAB-0129", "Orbital Incubator Shaker", "Eppendorf", "Innova S44i", "Bldg A — Rm 112", "2025-07-30", "2026-01-30", "Active"),
        ("LAB-0130", "Ion Chromatography System", "Thermo Fisher Scientific", "Dionex Integrion HPIC", "Bldg B — Rm 206", "2025-10-03", "2026-04-03", "Active"),
        ("LAB-0131", "Total Organic Carbon Analyzer", "Shimadzu", "TOC-L CPH", "Bldg B — Rm 203", "2025-08-21", "2026-02-21", "Active"),
        ("LAB-0132", "Dissolution Testing Apparatus (8-Vessel)", "Agilent Technologies", "708-DS", "Bldg C — Rm 305", "2025-06-28", "2025-12-28", "Due Soon"),
        ("LAB-0133", "Osmometer Freezing Point Analyzer", "Advanced Instruments", "OsmoPRO MAX", "Bldg A — Rm 115", "2025-09-25", "2026-03-25", "Active"),
        ("LAB-0134", "Precision Digital Reference Thermometer", "Fluke Calibration", "1524-156", "Bldg B — Rm 201", "2025-10-10", "2026-10-10", "Active"),
        ("LAB-0135", "Legacy Flame Atomic Absorption Unit", "PerkinElmer", "AAnalyst 400", "Bldg C — Storage", "2024-02-11", "2024-08-11", "Retired"),
    ]

    counts = {k: 0 for k in status_badge_map}
    for rec in records:
        counts[rec[7]] += 1
    total_assets = len(records)

    doc.h1("Analytical Laboratory Equipment & Calibration Inventory")
    doc.p(
        f"Facility: Meridian BioSciences Quality Control Labs | Audit Cycle: Q4 2025 | "
        f"Controlled Assets: {total_assets} | ISO/IEC 17025 Register",
        css_class="meta-line",
    )

    head = [
        Row([
            Cell("Asset ID"),
            Cell("Equipment"),
            Cell("Manufacturer"),
            Cell("Model"),
            Cell("Location"),
            Cell("Calibrated"),
            Cell("Next due"),
            Cell("Status"),
        ])
    ]
    body = []
    for asset_id, equip, mfg, model, loc, cal, due, status in records:
        body.append(
            Row([
                Cell(asset_id, css_class="nowrap"),
                Cell(equip),
                Cell(mfg),
                Cell(model),
                Cell(loc, css_class="nowrap"),
                Cell(cal, css_class="nowrap"),
                Cell(due, css_class="nowrap"),
                Cell(
                    status,
                    css_class="status-cell",
                    badge_class=status_badge_map[status],
                ),
            ])
        )

    doc.add_table(
        head_rows=head,
        body_rows=body,
        caption=f"Table 1: Master Laboratory Instrumentation Register ({total_assets} Assets)",
        caption_mode="p",
        css_class="inventory-table",
    )

    doc.h2("Calibration Compliance Summary")
    doc.p(
        f"Of the {total_assets} tracked instruments, {counts['Active']} are Active and within "
        f"calibration tolerance, {counts['Due Soon']} are Due Soon (scheduled within 60 days), "
        f"{counts['Overdue']} are Overdue and quarantined from GMP sample testing, "
        f"{counts['Maintenance']} are undergoing scheduled vendor Maintenance, and "
        f"{counts['Retired']} is Retired pending decommissioning sign-off.",
        css_class="summary-text",
    )

    return doc, doc.render_html("Analytical Laboratory Equipment & Calibration Inventory", css)


# ---------------------------------------------------------------------------
# 4. school_newsletter.html (2 pages, Letter)
# ---------------------------------------------------------------------------

def build_school_newsletter():
    doc = DocumentBuilder("school_newsletter")

    css = """
@page {
  size: Letter;
  margin: 0.58in 0.62in 0.62in 0.62in;
  @bottom-right {
    content: "Page " counter(page) " of " counter(pages);
    font-family: Georgia, "Times New Roman", serif;
    font-size: 8.5pt;
    color: #555555;
  }
}
* {
  box-sizing: border-box;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
body {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 9.2pt;
  line-height: 1.44;
  color: #1f2937;
  margin: 0;
}
.masthead {
  border-top: 3px solid #1b4332;
  border-bottom: 2px solid #1b4332;
  padding: 8px 0;
  margin-bottom: 10px;
  text-align: center;
}
.masthead .school-name {
  font-size: 16pt;
  font-weight: bold;
  color: #1b4332;
  letter-spacing: 0.4px;
  margin: 0 0 2px 0;
}
.masthead .issue-line {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 8.5pt;
  color: #4b5563;
  margin: 0;
}
h1 {
  font-size: 15.5pt;
  color: #111827;
  text-align: center;
  margin: 0 0 12px 0;
}
.multi-col {
  column-count: 3;
  column-gap: 18px;
  column-rule: 1px solid #d1d5db;
}
h2 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 10.5pt;
  color: #1b4332;
  margin: 10px 0 4px 0;
  border-bottom: 1px solid #b7e4c7;
  padding-bottom: 2px;
  break-after: avoid;
}
.multi-col > h2:first-child {
  margin-top: 0;
}
p {
  margin: 0 0 7px 0;
  text-align: left;
}
.span-all {
  column-span: all;
  margin: 12px 0 12px 0;
  padding: 10px 12px;
  background-color: #f4f9f6;
  border: 1px solid #b7e4c7;
  break-inside: avoid;
}
.span-all h2 {
  margin-top: 0;
  margin-bottom: 6px;
}
table.events-table {
  width: 100%;
  border-collapse: collapse;
  font-family: Arial, Helvetica, sans-serif;
  font-size: 8.8pt;
  background-color: #ffffff;
}
table.events-table caption {
  caption-side: top;
  text-align: left;
  font-weight: bold;
  color: #1b4332;
  margin-bottom: 5px;
  font-size: 9pt;
}
table.events-table th,
table.events-table td {
  border: 1px solid #9ca3af;
  padding: 5px 8px;
  text-align: left;
  vertical-align: middle;
}
table.events-table th {
  background-color: #1b4332;
  color: #ffffff;
  font-weight: bold;
}
table.events-table td.nowrap {
  white-space: nowrap;
}
ul.reminders {
  margin: 4px 0 8px 0;
  padding-left: 16px;
}
ul.reminders li {
  margin-bottom: 4px;
}
"""

    books_by_grade = [("Grade 6", 142), ("Grade 7", 168), ("Grade 8", 195)]
    total_books = sum(count for _, count in books_by_grade)

    bake_sale_cents = 148500
    raffle_cents = 92000
    arts_fund_total = bake_sale_cents + raffle_cents

    doc.open_div("masthead")
    doc.p("Oakridge Preparatory Academy", css_class="school-name")
    doc.p(
        "Volume 14, Issue 3 — November 2025 | Monthly Parent & Community Dispatch",
        css_class="issue-line",
    )
    doc.close_div()

    doc.h1("Autumn Term Highlights & Winter Preview")

    doc.open_div("multi-col")

    doc.h2("Principal's Message")
    doc.p(
        "As November arrives and the maples along Oakridge Lane shed their final leaves, our "
        "campus is humming with inquiry, music rehearsals, and spirited athletic competition. "
        "Thank you to every family who attended October's curriculum evenings and shared thoughtful "
        "feedback with our faculty."
    )
    doc.p(
        "Over the next six weeks, students will complete first-trimester portfolios and prepare "
        "for winter showcases. Please review the calendar below closely, particularly the early "
        "dismissal schedule ahead of the Thanksgiving break."
    )

    doc.h2("STEM Fair Winners Announced")
    doc.p(
        "Forty-two student teams presented original experiments at the annual Oakridge STEM Fair "
        "on October 24. Judges from local engineering firms praised the rigor of student data "
        "collection, statistical analysis, and prototype craftsmanship across all divisions."
    )
    doc.p(
        "First place in the Upper Middle division went to Maya Lin and Owen Brooks for their "
        "low-cost acoustic soil moisture sensor, which reduced test-bed irrigation usage by 28 "
        "percent. Second place honored Priya Nair for her biodegradable algae-based packaging film."
    )

    doc.h2("Library Book Drive Results")
    doc.p(
        f"Our annual Community Library Book Drive exceeded every expectation, collecting a grand "
        f"total of {total_books} gently used titles for regional youth reading rooms. "
        f"Contributions came from {books_by_grade[0][0]} ({books_by_grade[0][1]} books), "
        f"{books_by_grade[1][0]} ({books_by_grade[1][1]} books), and "
        f"{books_by_grade[2][0]} ({books_by_grade[2][1]} books)."
    )
    doc.p(
        "Student council volunteers sorted and boxed the entire collection by reading level, "
        "and deliveries to three partner neighborhood libraries will conclude on November 12."
    )

    doc.h2("Winter Athletics Registration")
    doc.p(
        "Sign-ups for indoor track, basketball, fencing, and winter swimming remain open in the "
        "Family Portal through November 14. Practice schedules begin the week of November 17 "
        "immediately following eighth period."
    )
    doc.p(
        "Every participating student must have an updated sports physical uploaded to the school "
        "nurse's office before taking the court or pool deck. Loaner fencing jackets and masks "
        "are available through Coach Delgado in the Field House."
    )

    doc.open_div("span-all")
    doc.h2("Upcoming School Events")
    events = [
        ("November 11, 2025", "Veterans Day Assembly — Main Auditorium", "9:00 AM – 10:15 AM"),
        ("November 14, 2025", "Winter Athletics Registration Closes", "5:00 PM"),
        ("November 18, 2025", "Parent-Teacher Conferences (Evening Session)", "4:30 PM – 8:00 PM"),
        ("November 20, 2025", "Middle School Robotics Scrimmage", "3:30 PM – 6:00 PM"),
        ("November 25, 2025", "Early Dismissal for Thanksgiving Recess", "12:15 PM"),
        ("December 4, 2025", "Winter Chamber & Choral Concert", "7:00 PM – 8:45 PM"),
        ("December 12, 2025", "First Trimester Report Cards Published", "3:00 PM"),
        ("December 19, 2025", "All-School Winter Assembly & Term Close", "10:30 AM – 12:00 PM"),
    ]
    doc.add_table(
        head_rows=[Row([Cell("Date"), Cell("Event"), Cell("Time")])],
        body_rows=[
            Row([
                Cell(dt, css_class="nowrap"),
                Cell(ev),
                Cell(tm, css_class="nowrap"),
            ])
            for dt, ev, tm in events
        ],
        caption="November and December 2025 Campus Schedule",
        caption_mode="caption",
        css_class="events-table",
    )
    doc.close_div()

    doc.h2("Music Conservatory Concert")
    doc.p(
        "Rehearsals are in full swing for the December 4 Winter Chamber and Choral Concert. This "
        "year's program features pieces by Vivaldi, Florence Price, and a premier arrangement "
        "composed by our eighth-grade music theory seminar."
    )
    doc.p(
        f"Thanks to our autumn arts boosters, the harvest bake sale raised "
        f"{fmt_money(bake_sale_cents)} and the concert seating raffle added "
        f"{fmt_money(raffle_cents)}, bringing total instrument-fund proceeds to "
        f"{fmt_money(arts_fund_total)}. These funds will purchase two student cellos and "
        "refurbish the percussion ensemble's marimba."
    )

    doc.h2("Cafeteria Menu Updates")
    doc.p(
        "Chef Morales and the dining team have introduced a rotating winter soup bar every "
        "Tuesday and Thursday, featuring roasted squash, lentil-spinach, and chicken noodle "
        "options prepared daily from local farm produce."
    )
    doc.p(
        "Allergen cards are posted at every serving station and refreshed online each Friday "
        "afternoon. Families managing new dietary accommodations are encouraged to email the "
        "dining coordinator before the start of each month."
    )

    doc.h2("Parent-Teacher Conferences")
    doc.p(
        "Conference booking slots open in the Family Portal on November 7 at 8:00 AM. Each "
        "fifteen-minute session gives parents and advisors time to review academic progress, "
        "study habits, and goals for the winter trimester."
    )
    doc.p(
        "Families who prefer a remote video conference instead of an in-person visit may select "
        "the virtual option during sign-up. Complimentary childcare for younger siblings will be "
        "staffed by Upper School honor society students in the Library Commons."
    )

    doc.h2("Important Reminders")
    reminders = [
        "Label all winter coats, fleece pullovers, and lunch boxes clearly with your student's full name.",
        "Morning drop-off lanes close promptly at 8:15 AM; late arrivals must sign in at the Main Office.",
        "Submit absence or early-pickup notices before 9:00 AM through the attendance desk.",
        "Update emergency contact phone numbers and authorized pickup lists in the Family Portal.",
        "Return overdue library materials before November 24 to clear accounts ahead of term close.",
        "Check local weather alerts by 6:15 AM on snow days for delayed-opening announcements.",
    ]
    doc.add_list(reminders, ordered=False, css_class="reminders")

    doc.h2("Debate & Model UN Highlights")
    doc.p(
        "Twelve Oakridge delegates traveled to the Regional Autumn Invitational on November 1, "
        "earning Best Position Paper awards in both the Environmental Policy and Maritime Trade "
        "committees. Weekly club meetings continue every Wednesday afternoon in Room 214, and "
        "newcomers interested in public speaking are welcome to observe any session."
    )

    doc.h2("Campus Volunteer Opportunities")
    doc.p(
        "The Parent Association is seeking twelve volunteers to assist with coat check, ushering, "
        "and refreshment tables during the December 4 concert, as well as eight reading mentors "
        "for Friday morning lower-school literacy circles. Sign-up sheets are posted in the "
        "Parent Portal under Community Service."
    )

    doc.close_div()

    return doc, doc.render_html("Oakridge Preparatory Academy — November 2025 Newsletter", css)


# ---------------------------------------------------------------------------
# 5. purchase_order_form.html (1-2 pages, Letter)
# ---------------------------------------------------------------------------

def build_purchase_order_form():
    doc = DocumentBuilder("purchase_order_form")

    css = """
@page {
  size: Letter;
  margin: 0.6in 0.68in 0.65in 0.68in;
  @bottom-right {
    content: "Page " counter(page) " of " counter(pages);
    font-family: Arial, Helvetica, sans-serif;
    font-size: 8.5pt;
    color: #555555;
  }
}
* {
  box-sizing: border-box;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.4pt;
  line-height: 1.42;
  color: #1f2937;
  margin: 0;
}
h1 {
  font-size: 17pt;
  color: #111827;
  margin: 0 0 4px 0;
  border-bottom: 2.5px solid #1e3a8a;
  padding-bottom: 6px;
}
.po-meta {
  font-size: 9pt;
  color: #4b5563;
  margin: 0 0 14px 0;
}
.parties {
  display: flex;
  justify-content: space-between;
  gap: 18px;
  margin-bottom: 16px;
}
.party-box {
  flex: 1;
  border: 1px solid #cbd5e1;
  background-color: #f8fafc;
  border-radius: 4px;
  padding: 10px 12px;
}
.party-box h2 {
  font-size: 10.5pt;
  color: #1e3a8a;
  margin: 0 0 6px 0;
  border-bottom: 1px solid #dbe4ee;
  padding-bottom: 3px;
}
.party-box p.kv {
  margin: 2.5px 0;
  font-size: 8.9pt;
}
.kv-label {
  font-weight: bold;
  color: #374151;
}
h2 {
  font-size: 11.2pt;
  color: #1e3a8a;
  margin: 14px 0 6px 0;
  break-after: avoid;
}
table.po-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 8.8pt;
  margin-bottom: 14px;
}
table.po-table thead {
  display: table-header-group;
}
table.po-table tr {
  break-inside: avoid;
}
table.po-table th,
table.po-table td {
  border: 1px solid #cbd5e1;
  padding: 5.5px 7px;
  vertical-align: middle;
}
table.po-table th {
  background-color: #1e3a8a;
  color: #ffffff;
  text-align: left;
  font-weight: bold;
}
table.po-table th.num,
table.po-table td.num {
  text-align: right;
  white-space: nowrap;
}
table.po-table th.center,
table.po-table td.center {
  text-align: center;
  white-space: nowrap;
}
table.po-table tfoot td {
  background-color: #f8fafc;
  font-weight: bold;
}
table.po-table tfoot td.label-cell {
  text-align: right;
  color: #374151;
}
table.po-table tfoot tr.grand-total td {
  background-color: #dbeafe;
  color: #111827;
  border-top: 2px solid #1e3a8a;
}
.checkbox-list {
  margin: 4px 0 10px 0;
  padding: 8px 12px;
  background-color: #f9fafb;
  border: 1px solid #e5e7eb;
  border-radius: 4px;
}
p.checkbox-row {
  margin: 4px 0;
  font-size: 9.2pt;
}
p.checkbox-row input[type="checkbox"] {
  margin-right: 6px;
  vertical-align: middle;
}
ol.terms-list {
  margin: 4px 0 12px 0;
  padding-left: 20px;
  font-size: 8.9pt;
}
ol.terms-list li {
  margin-bottom: 5px;
}
.sig-row {
  display: flex;
  justify-content: space-between;
  gap: 28px;
  margin-top: 22px;
  break-inside: avoid;
}
.sig-box {
  flex: 1;
  border-top: 1px solid #4b5563;
  padding-top: 6px;
  font-size: 8.8pt;
}
.sig-box p {
  margin: 2px 0;
}
"""

    items = [
        (1, "WS-4402", "27-inch 4K IPS USB-C Docking Monitor", 8, "ea", 48500),
        (2, "KB-1190", "Wireless Ergonomic Split Keyboard & Mouse Kit", 12, "set", 12900),
        (3, "DK-2088", "Thunderbolt 4 Dual-Display Workstation Dock", 8, "ea", 24500),
        (4, "CH-7710", "Mesh Task Chair with Adjustable Lumbar Support", 6, "ea", 61500),
        (5, "SD-5030", "Electric Sit-Stand Desk Frame (60 in x 30 in)", 6, "ea", 54000),
        (6, "CB-0815", "Cat6A Shielded Patch Cable Bundle (10-Pack, 6 ft)", 15, "pack", 3400),
        (7, "UP-3100", "1500VA Line-Interactive Sine Wave UPS", 4, "ea", 29500),
        (8, "HD-9204", "Noise-Canceling USB-C Conference Headset", 14, "ea", 16500),
        (9, "LB-6012", "Direct Thermal Shipping Label Rolls (1,000/roll)", 20, "roll", 1850),
        (10, "MT-4510", "Heavy-Duty Dual Articulating Monitor Arm", 8, "ea", 11200),
    ]

    subtotal_cents = sum(qty * unit_price for _, _, _, qty, _, unit_price in items)
    freight_cents = 48500  # $485.00
    total_cents = subtotal_cents + freight_cents

    doc.h1("Purchase Order — PO-2025-04189")
    doc.p(
        "Issue Date: October 21, 2025 | Requested Delivery: November 7, 2025 | "
        "Payment Terms: Net 30 | Currency: USD",
        css_class="po-meta",
    )

    buyer_lines = [
        ("Company:", "Cascade Precision Manufacturing LLC"),
        ("Department:", "IT & Workplace Operations"),
        ("Address:", "1420 Harbor Parkway, Suite 400, Portland, OR 97209"),
        ("Buyer Contact:", "Hannah Ortiz, Senior Procurement Specialist"),
        ("Email / Phone:", "hortiz@cascadeprecision.example | (503) 555-0148"),
        ("Cost Center:", "CC-4100 — Portland HQ Expansion"),
    ]
    supplier_lines = [
        ("Company:", "Meridian Commercial Office & Tech Supply Co."),
        ("Vendor ID:", "VND-00874"),
        ("Address:", "890 Industrial Way, Building C, Tacoma, WA 98421"),
        ("Account Rep:", "Marcus Bennett, Enterprise Sales"),
        ("Email / Phone:", "mbennett@meridiansupply.example | (253) 555-0192"),
        ("Quote Ref:", "Q-2025-11942 (Valid through Nov 15, 2025)"),
    ]

    doc.open_div("parties")
    doc.open_div("party-box")
    doc.h2("Buyer")
    for k, v in buyer_lines:
        doc.p_segments([("span", "kv-label", k), (None, "", " " + v)], css_class="kv")
    doc.close_div()
    doc.open_div("party-box")
    doc.h2("Supplier")
    for k, v in supplier_lines:
        doc.p_segments([("span", "kv-label", k), (None, "", " " + v)], css_class="kv")
    doc.close_div()
    doc.close_div()

    doc.h2("Order Items")
    po_head = [
        Row([
            Cell("Line", css_class="center"),
            Cell("SKU"),
            Cell("Description"),
            Cell("Qty", css_class="num"),
            Cell("Unit", css_class="center"),
            Cell("Unit price", css_class="num"),
            Cell("Amount", css_class="num"),
        ])
    ]
    po_body = []
    for line_no, sku, desc, qty, unit, unit_price in items:
        line_total = qty * unit_price
        po_body.append(
            Row([
                Cell(str(line_no), css_class="center"),
                Cell(sku),
                Cell(desc),
                Cell(str(qty), css_class="num"),
                Cell(unit, css_class="center"),
                Cell(fmt_money(unit_price), css_class="num"),
                Cell(fmt_money(line_total), css_class="num"),
            ])
        )
    po_foot = [
        Row([
            Cell("Subtotal", colspan=6, css_class="label-cell"),
            Cell(fmt_money(subtotal_cents), css_class="num"),
        ]),
        Row([
            Cell("Freight", colspan=6, css_class="label-cell"),
            Cell(fmt_money(freight_cents), css_class="num"),
        ]),
        Row(
            [
                Cell("Total", colspan=6, css_class="label-cell"),
                Cell(fmt_money(total_cents), css_class="num"),
            ],
            css_class="grand-total",
        ),
    ]

    doc.add_table(
        head_rows=po_head,
        body_rows=po_body,
        foot_rows=po_foot,
        css_class="po-table",
    )

    doc.h2("Delivery Terms")
    doc.open_div("checkbox-list")
    doc.add_checkbox_paragraph("Partial shipments allowed", checked=True, kind="input")
    doc.add_checkbox_paragraph("Signature required", checked=False, kind="input")
    doc.close_div()

    doc.p(
        "Ship To: Cascade Precision Manufacturing LLC — Receiving Dock B, 1420 Harbor Parkway, "
        "Portland, OR 97209. Receiving hours are Monday through Friday, 7:30 AM to 4:00 PM PT. "
        "All cartons and packing slips must clearly display Purchase Order PO-2025-04189 and "
        "individual SKU labels."
    )

    doc.h2("Standard Purchase Conditions")
    conditions = [
        "Prices shown on this Purchase Order are firm and reflect Quote Q-2025-11942; any substitution or price adjustment requires written buyer approval prior to shipment.",
        "Title and risk of loss pass to Buyer upon delivery and inspection at Receiving Dock B (FOB Destination, freight prepaid and added as specified above).",
        "Invoices must reference PO-2025-04189, match line-item quantities and unit prices, and be submitted electronically to ap@cascadeprecision.example.",
        "Defective, damaged, or non-conforming goods may be returned at Supplier's expense within 30 calendar days of receipt for replacement or full credit.",
        "Supplier warrants that all hardware and furnishings are new, free from defects in material and workmanship, and covered by standard manufacturer warranties.",
    ]
    doc.add_list(conditions, ordered=True, style="decimal", css_class="terms-list")

    doc.open_div("sig-row")
    doc.open_div("sig-box")
    doc.p_segments([("strong", "", "Authorized Buyer: "), (None, "", "Hannah Ortiz")])
    doc.p("Title: Senior Procurement Specialist | Date: October 21, 2025")
    doc.close_div()
    doc.open_div("sig-box")
    doc.p_segments([("strong", "", "Budget Approval: "), (None, "", "Derek Cho")])
    doc.p("Title: Director of Workplace Operations | Date: October 21, 2025")
    doc.close_div()
    doc.close_div()

    return doc, doc.render_html("Purchase Order PO-2025-04189", css)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv):
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_q.py OUTPUT_DIR\n")
        return 1

    out_dir = Path(argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        build_bank_reconciliation,
        build_job_posting,
        build_lab_equipment_inventory,
        build_school_newsletter,
        build_purchase_order_form,
    ]

    for builder in builders:
        doc, html_content = builder()
        html_path = out_dir / f"{doc.name}.html"
        truth_path = out_dir / f"{doc.name}.truth.json"

        with html_path.open("w", encoding="utf-8") as fh:
            fh.write(html_content)

        with truth_path.open("w", encoding="utf-8") as ft:
            json.dump(doc.truth_dict(), ft, ensure_ascii=False, indent=1)
            ft.write("\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
