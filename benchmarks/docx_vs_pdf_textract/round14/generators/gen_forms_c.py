#!/usr/bin/env python3
"""Generate five realistic HTML form documents and exact ground-truth JSON files.

Usage:
    python gen_forms_c.py OUTPUT_DIR
"""

import html
import json
from pathlib import Path
import sys


EXT = "html"


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def fmt_usd(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    return f"{sign}${whole:,}.{frac:02d}"


def normalize_text(text: str) -> str:
    return " ".join(text.split())


class FormDocument:
    """Builds an HTML form and its exact ground-truth record from the same data."""

    def __init__(self, name: str, page_title: str, css: str) -> None:
        self.name = name
        self.page_title = page_title
        self.css = css
        self.body_parts: list[str] = []
        self.headings: list[dict] = []
        self.list_items: list[dict] = []
        self.tables: list[dict] = []
        self.checkboxes: list[dict] = []
        self.fields: list[dict] = []

    def add_raw_html(self, snippet: str) -> None:
        self.body_parts.append(snippet)

    def add_heading(self, text: str, level: int, css_class: str = "") -> None:
        tag = {0: "h1", 1: "h2", 2: "h3"}[level]
        cls_attr = f' class="{esc(css_class)}"' if css_class else ""
        self.body_parts.append(f"<{tag}{cls_attr}>{esc(text)}</{tag}>")
        self.headings.append({"text": text, "level": level})

    def add_title_with_right_field(
        self, title: str, key: str, value: str, css_class: str = "doc-banner"
    ) -> None:
        self.headings.append({"text": title, "level": 0})
        self.fields.append(
            {"key": key, "value": normalize_text(value), "kind": "text", "in_table": False}
        )
        self.body_parts.append(
            f'<div class="{esc(css_class)}">'
            f"<h1>{esc(title)}</h1>"
            f'<div class="banner-meta">'
            f'<span class="meta-label">{esc(key)}</span> '
            f'<span class="meta-value">{esc(value)}</span>'
            f"</div>"
            f"</div>"
        )

    def add_paragraph(self, text: str, css_class: str = "") -> None:
        cls_attr = f' class="{esc(css_class)}"' if css_class else ""
        self.body_parts.append(f"<p{cls_attr}>{esc(text)}</p>")

    def add_kv_grid(
        self, pairs: list[tuple[str, str]], css_class: str = "kv-grid"
    ) -> None:
        items_html: list[str] = []
        for key, value in pairs:
            self.fields.append(
                {
                    "key": key,
                    "value": normalize_text(value),
                    "kind": "text",
                    "in_table": False,
                }
            )
            items_html.append(
                f'<div class="kv-item">'
                f'<span class="kv-label">{esc(key)}</span> '
                f'<span class="kv-value">{esc(value)}</span>'
                f"</div>"
            )
        self.body_parts.append(
            f'<div class="{esc(css_class)}">' + "".join(items_html) + "</div>"
        )

    def add_kv_lines(
        self, pairs: list[tuple[str, str]], css_class: str = "kv-lines"
    ) -> None:
        rows_html: list[str] = []
        for key, value in pairs:
            self.fields.append(
                {
                    "key": key,
                    "value": normalize_text(value),
                    "kind": "text",
                    "in_table": False,
                }
            )
            rows_html.append(
                f'<div class="kv-line">'
                f'<span class="kv-label">{esc(key)}</span> '
                f'<span class="kv-value">{esc(value)}</span>'
                f"</div>"
            )
        self.body_parts.append(
            f'<div class="{esc(css_class)}">' + "".join(rows_html) + "</div>"
        )

    def add_checkbox_group(
        self,
        options: list[tuple[str, bool]],
        css_class: str = "cb-group",
        item_class: str = "cb-item",
    ) -> None:
        items_html: list[str] = []
        for label, checked in options:
            self.checkboxes.append(
                {"checked": checked, "in_table": False, "kind": "input"}
            )
            self.fields.append(
                {
                    "key": label,
                    "value": "SELECTED" if checked else "NOT_SELECTED",
                    "kind": "checkbox",
                    "in_table": False,
                }
            )
            chk = " checked" if checked else ""
            items_html.append(
                f'<div class="{esc(item_class)}">'
                f'<input type="checkbox"{chk}> {esc(label)}'
                f"</div>"
            )
        self.body_parts.append(
            f'<div class="{esc(css_class)}">' + "".join(items_html) + "</div>"
        )

    def add_checkbox_sentence(
        self, sentence: str, checked: bool, css_class: str = "cb-sentence"
    ) -> None:
        self.checkboxes.append(
            {"checked": checked, "in_table": False, "kind": "input"}
        )
        self.fields.append(
            {
                "key": sentence,
                "value": "SELECTED" if checked else "NOT_SELECTED",
                "kind": "checkbox",
                "in_table": False,
            }
        )
        chk = " checked" if checked else ""
        self.body_parts.append(
            f'<p class="{esc(css_class)}">'
            f'<input type="checkbox"{chk}> {esc(sentence)}'
            f"</p>"
        )

    def add_blanks_row(
        self,
        blanks: list[tuple[str, int]],
        css_class: str = "blanks-row",
    ) -> None:
        parts: list[str] = []
        for label, width_px in blanks:
            if width_px < 120:
                raise ValueError("Blank width must be at least 120px.")
            self.fields.append(
                {"key": label, "value": "", "kind": "blank", "in_table": False}
            )
            parts.append(
                f'<div class="blank-field">'
                f'<span class="blank-label">{esc(label)}</span> '
                f'<span class="blank-line" style="width: {width_px}px;"></span>'
                f"</div>"
            )
        self.body_parts.append(
            f'<div class="{esc(css_class)}">' + "".join(parts) + "</div>"
        )

    def add_ordered_list(
        self, items: list[str], css_class: str = "terms-list"
    ) -> None:
        li_html: list[str] = []
        for idx, text in enumerate(items, start=1):
            self.list_items.append({"text": text, "label": f"{idx}."})
            li_html.append(f"<li>{esc(text)}</li>")
        self.body_parts.append(
            f'<ol class="{esc(css_class)}">' + "".join(li_html) + "</ol>"
        )

    def add_table(
        self,
        rows: list[list[dict]],
        header_rows: int = 0,
        caption: str | None = None,
        table_class: str = "",
        field_specs: list[tuple[str, str, str]] | None = None,
    ) -> None:
        """Render a table and record its logical grid, merges, checkboxes, and fields.

        Each cell dict supports:
            text (str): printed text (default "")
            colspan (int): default 1
            rowspan (int): default 1
            is_header (bool): default False
            checkbox (bool | None): None for no checkbox, True/False for input checkbox
            blank_width (int | None): optional inline-block blank span width (>= 120)
            cls (str): optional CSS class
            row_cls (str): optional CSS class on the parent <tr> (read from first cell)
        """
        if caption is not None:
            self.body_parts.append(f'<p class="table-caption">{esc(caption)}</p>')

        grid: list[list[str | None]] = []
        occupied: list[list[bool]] = []
        merges: list[list[int]] = []
        html_rows: list[str] = []

        def ensure_size(num_r: int, num_c: int) -> None:
            while len(grid) < num_r:
                cur_w = len(grid[0]) if grid else num_c
                grid.append([""] * cur_w)
                occupied.append([False] * cur_w)
            for r_idx in range(len(grid)):
                if len(grid[r_idx]) < num_c:
                    extra = num_c - len(grid[r_idx])
                    grid[r_idx].extend([""] * extra)
                    occupied[r_idx].extend([False] * extra)

        for r_idx, row in enumerate(rows):
            row_cls = row[0].get("row_cls", "") if row else ""
            row_cls_attr = f' class="{esc(row_cls)}"' if row_cls else ""
            cells_html: list[str] = []
            col_cursor = 0

            for cell in row:
                ensure_size(r_idx + 1, col_cursor + 1)
                while col_cursor < len(occupied[r_idx]) and occupied[r_idx][col_cursor]:
                    col_cursor += 1
                    ensure_size(r_idx + 1, col_cursor + 1)

                colspan = int(cell.get("colspan", 1))
                rowspan = int(cell.get("rowspan", 1))
                ensure_size(r_idx + rowspan, col_cursor + colspan)

                cb_val = cell.get("checkbox", None)
                text = cell.get("text", "")
                blank_width = cell.get("blank_width", None)

                if cb_val is not None:
                    self.checkboxes.append(
                        {"checked": bool(cb_val), "in_table": True, "kind": "input"}
                    )
                    chk = " checked" if cb_val else ""
                    inner_html = f'<input type="checkbox"{chk}>'
                    cell_truth = ""
                elif blank_width is not None:
                    if blank_width < 120:
                        raise ValueError("Blank width must be at least 120px.")
                    inner_html = (
                        f'<span class="blank-line" style="width: {blank_width}px;"></span>'
                    )
                    cell_truth = ""
                else:
                    inner_html = esc(text)
                    cell_truth = normalize_text(text) if text else ""

                grid[r_idx][col_cursor] = cell_truth
                for dr in range(rowspan):
                    for dc in range(colspan):
                        occupied[r_idx + dr][col_cursor + dc] = True
                        if dr != 0 or dc != 0:
                            grid[r_idx + dr][col_cursor + dc] = None

                if rowspan > 1 or colspan > 1:
                    merges.append([r_idx, col_cursor, rowspan, colspan])

                tag = "th" if cell.get("is_header", False) else "td"
                attrs: list[str] = []
                if cell.get("cls"):
                    attrs.append(f'class="{esc(cell["cls"])}"')
                if colspan > 1:
                    attrs.append(f'colspan="{colspan}"')
                if rowspan > 1:
                    attrs.append(f'rowspan="{rowspan}"')
                attr_str = (" " + " ".join(attrs)) if attrs else ""
                cells_html.append(f"<{tag}{attr_str}>{inner_html}</{tag}>")

                col_cursor += colspan

            html_rows.append(f"<tr{row_cls_attr}>" + "".join(cells_html) + "</tr>")

        cls_attr = f' class="{esc(table_class)}"' if table_class else ""
        if header_rows > 0:
            thead = "<thead>" + "".join(html_rows[:header_rows]) + "</thead>"
            tbody = "<tbody>" + "".join(html_rows[header_rows:]) + "</tbody>"
            self.body_parts.append(f"<table{cls_attr}>{thead}{tbody}</table>")
        else:
            tbody = "<tbody>" + "".join(html_rows) + "</tbody>"
            self.body_parts.append(f"<table{cls_attr}>{tbody}</table>")

        self.tables.append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": grid,
                "merges": merges,
            }
        )

        if field_specs:
            for key, value, kind in field_specs:
                self.fields.append(
                    {
                        "key": key,
                        "value": normalize_text(value) if value else "",
                        "kind": kind,
                        "in_table": True,
                    }
                )

    def render_html(self) -> str:
        body = "\n".join(self.body_parts)
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '<meta charset="utf-8">\n'
            f"<title>{esc(self.page_title)}</title>\n"
            "<style>\n"
            f"{self.css}\n"
            "</style>\n"
            "</head>\n"
            "<body>\n"
            f"{body}\n"
            "</body>\n"
            "</html>\n"
        )

    def build_truth(self) -> dict:
        return {
            "document": f"{self.name}.{EXT}",
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
            "fields": self.fields,
        }

    def write(self, out_dir: Path) -> None:
        html_path = out_dir / f"{self.name}.{EXT}"
        truth_path = out_dir / f"{self.name}.truth.json"
        html_path.write_text(self.render_html(), encoding="utf-8")
        with truth_path.open("w", encoding="utf-8") as fh:
            json.dump(self.build_truth(), fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def build_conference_registration() -> FormDocument:
    css = """
@page {
  size: letter;
  margin: 0.5in 0.6in;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  line-height: 1.35;
  color: #1c2430;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 16pt;
  color: #173a5e;
  margin: 0 0 12px 0;
  padding-bottom: 6px;
  border-bottom: 3px solid #173a5e;
}
h2 {
  font-size: 11pt;
  color: #173a5e;
  margin: 13px 0 6px 0;
  padding-bottom: 2px;
  border-bottom: 1px solid #bfd0e0;
}
.kv-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 24px;
  row-gap: 5px;
  margin-bottom: 6px;
}
.kv-label {
  font-weight: bold;
  color: #173a5e;
}
.cb-row-inline {
  display: flex;
  flex-wrap: nowrap;
  gap: 22px;
  margin: 6px 0 4px 0;
}
.cb-stack {
  display: block;
  margin: 4px 0;
}
.cb-stack .cb-item {
  margin-bottom: 3px;
}
.cb-item input[type="checkbox"] {
  width: 12px;
  height: 12px;
  vertical-align: middle;
  margin: 0 5px 1px 0;
}
.table-caption {
  font-size: 9pt;
  font-style: italic;
  color: #425266;
  margin: 2px 0 5px 0;
}
table.bordered {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 6px;
  font-size: 9pt;
}
table.bordered th,
table.bordered td {
  border: 1px solid #9eb2c7;
  padding: 5px 7px;
  text-align: left;
}
table.bordered th {
  background-color: #e9f1f8;
  color: #173a5e;
  font-weight: bold;
}
table.bordered td.cb-cell,
table.bordered th.cb-col {
  text-align: center;
  width: 66px;
}
table.bordered td.cb-cell input[type="checkbox"] {
  width: 12px;
  height: 12px;
  margin: 0;
  vertical-align: middle;
}
table.fee-table {
  width: 55%;
  border-collapse: collapse;
  border: none;
  margin: 4px 0 12px 0;
  font-size: 9.5pt;
}
table.fee-table td {
  border: none;
  padding: 3px 6px 3px 0;
}
table.fee-table td.amt {
  text-align: right;
  padding-right: 0;
}
table.fee-table tr.total-row td {
  font-weight: bold;
  color: #173a5e;
  padding-top: 6px;
}
.blanks-row {
  display: flex;
  gap: 32px;
  margin-top: 16px;
  align-items: baseline;
}
.blank-label {
  font-weight: bold;
  color: #173a5e;
}
.blank-line {
  display: inline-block;
  height: 12px;
  border-bottom: 1px solid #1c2430;
  vertical-align: baseline;
}
""".strip()

    doc = FormDocument(
        name="conference_registration",
        page_title="Northstar Cloud & Systems Summit 2026 — Registration Form",
        css=css,
    )

    doc.add_heading("Northstar Cloud & Systems Summit 2026 — Registration Form", level=0)

    attendee_details = [
        ("Full Name:", "Elena M. Kovacs"),
        ("Job Title:", "Principal Systems Engineer"),
        ("Organization:", "Helios Telemetry Corp."),
        ("Work Email:", "e.kovacs@heliostelemetry.example"),
        ("Phone:", "(206) 555-0184"),
        ("Badge ID:", "NS26-4419"),
    ]
    doc.add_heading("Attendee Details", level=1)
    doc.add_kv_grid(attendee_details)

    ticket_types = [
        ("Full Conference", True),
        ("Single Day", False),
        ("Workshop Only", False),
        ("Student Pass", False),
    ]
    doc.add_heading("Ticket Type", level=1)
    doc.add_checkbox_group(ticket_types, css_class="cb-row-inline")

    sessions = [
        ("Distributed Storage Internals", "Infrastructure", "09:00 - 10:00", True),
        ("Zero-Trust Service Mesh Design", "Security", "10:15 - 11:15", True),
        ("High-Cardinality Observability", "Operations", "11:30 - 12:30", False),
        ("Deterministic Simulation Testing", "Reliability", "13:30 - 14:30", True),
        ("Multi-Region Failover Drills", "Infrastructure", "14:45 - 15:45", False),
        ("FinOps for Serverless Workloads", "Architecture", "16:00 - 17:00", True),
        ("Supply Chain Attestation in CI", "Security", "17:15 - 18:00", False),
    ]
    session_rows: list[list[dict]] = [
        [
            {"text": "Session", "is_header": True},
            {"text": "Track", "is_header": True},
            {"text": "Time", "is_header": True},
            {"text": "Attend", "is_header": True, "cls": "cb-col"},
        ]
    ]
    for title, track, slot, attend in sessions:
        session_rows.append(
            [
                {"text": title},
                {"text": track},
                {"text": slot},
                {"checkbox": attend, "cls": "cb-cell"},
            ]
        )
    doc.add_heading("Session Selection", level=1)
    doc.add_table(
        rows=session_rows,
        header_rows=1,
        caption="Table 1: Day 1 Technical Sessions",
        table_class="bordered",
    )

    dietary_options = [
        ("No dietary restrictions", False),
        ("Vegetarian", True),
        ("Vegan", False),
        ("Gluten-free", True),
        ("Nut allergy", False),
    ]
    doc.add_heading("Dietary Needs", level=1)
    doc.add_checkbox_group(dietary_options, css_class="cb-stack")

    reg_cents = 85000
    workshop_cents = 22500
    discount_cents = -10000
    total_cents = reg_cents + workshop_cents + discount_cents
    fee_items = [
        ("Registration", fmt_usd(reg_cents), False),
        ("Workshop add-on", fmt_usd(workshop_cents), False),
        ("Discount", fmt_usd(discount_cents), False),
        ("Total due", fmt_usd(total_cents), True),
    ]
    fee_rows: list[list[dict]] = []
    fee_fields: list[tuple[str, str, str]] = []
    for label, amount, is_total in fee_items:
        row_cls = "total-row" if is_total else ""
        fee_rows.append(
            [
                {"text": label, "row_cls": row_cls},
                {"text": amount, "cls": "amt"},
            ]
        )
        fee_fields.append((label, amount, "text"))
    doc.add_heading("Fee Summary", level=1)
    doc.add_table(
        rows=fee_rows,
        header_rows=0,
        table_class="fee-table",
        field_specs=fee_fields,
    )

    doc.add_blanks_row([("Attendee Signature:", 230), ("Date:", 140)])
    return doc


def build_tenant_maintenance_request() -> FormDocument:
    css = """
@page {
  size: letter;
  margin: 0.55in 0.65in;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 9.8pt;
  line-height: 1.4;
  color: #22262a;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 15pt;
  text-align: center;
  color: #2c353d;
  margin: 0 0 14px 0;
  padding: 8px 0;
  border-top: 2px solid #2c353d;
  border-bottom: 2px solid #2c353d;
  letter-spacing: 0.5px;
}
h2 {
  font-size: 11pt;
  color: #2c353d;
  margin: 15px 0 7px 0;
  padding-left: 8px;
  border-left: 3px solid #2c353d;
}
table.prop-table,
table.issue-table {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 8px;
  font-size: 9.3pt;
}
table.prop-table td,
table.issue-table th,
table.issue-table td {
  border: 1px solid #7f8992;
  padding: 6px 8px;
}
table.prop-table td.lbl-cell {
  background-color: #e6e9ec;
  font-weight: bold;
  width: 19%;
  color: #1f262c;
}
table.prop-table td.val-cell {
  width: 31%;
}
table.issue-table th {
  background-color: #dce1e6;
  text-align: left;
  font-weight: bold;
  color: #1f262c;
}
table.issue-table th.cb-col,
table.issue-table td.cb-cell {
  text-align: center;
  width: 15%;
}
table.issue-table td.cb-cell input[type="checkbox"] {
  width: 13px;
  height: 13px;
  margin: 0;
  vertical-align: middle;
}
p.desc-box {
  margin: 4px 0 12px 0;
  padding: 9px 11px;
  border: 1px solid #b5bdc4;
  background-color: #fafbfc;
}
p.cb-sentence {
  margin: 10px 0 16px 0;
}
p.cb-sentence input[type="checkbox"] {
  width: 13px;
  height: 13px;
  vertical-align: middle;
  margin: 0 6px 2px 0;
}
.blanks-row {
  display: flex;
  gap: 28px;
  margin-top: 14px;
  align-items: baseline;
}
.blank-label {
  font-weight: bold;
  color: #2c353d;
}
.blank-line {
  display: inline-block;
  height: 12px;
  border-bottom: 1px solid #22262a;
  vertical-align: baseline;
}
""".strip()

    doc = FormDocument(
        name="tenant_maintenance_request",
        page_title="RESIDENTIAL MAINTENANCE REQUEST",
        css=css,
    )

    doc.add_heading("RESIDENTIAL MAINTENANCE REQUEST", level=0)

    prop_pairs = [
        (("Property Name", "Oakridge Terrace Apartments"), ("Unit Number", "4B")),
        (("Tenant Name", "Marcus D. Holloway"), ("Lease ID", "OT-2025-0418")),
        (("Email Address", "m.holloway@oakmail.example"), ("Daytime Phone", "(503) 555-0147")),
        (("Request Date", "October 14, 2025"), ("Preferred Window", "9:00 AM - 12:00 PM")),
    ]
    prop_rows: list[list[dict]] = []
    prop_fields: list[tuple[str, str, str]] = []
    for (k1, v1), (k2, v2) in prop_pairs:
        prop_rows.append(
            [
                {"text": k1, "cls": "lbl-cell"},
                {"text": v1, "cls": "val-cell"},
                {"text": k2, "cls": "lbl-cell"},
                {"text": v2, "cls": "val-cell"},
            ]
        )
        prop_fields.append((k1, v1, "text"))
        prop_fields.append((k2, v2, "text"))

    doc.add_heading("Property Details", level=1)
    doc.add_table(
        rows=prop_rows,
        header_rows=0,
        table_class="prop-table",
        field_specs=prop_fields,
    )

    issues = [
        ("Plumbing and Water Leaks", True, False),
        ("Electrical and Lighting", False, True),
        ("Heating, Ventilation, and Cooling", False, True),
        ("Kitchen Appliances and Fixtures", False, True),
        ("Doors, Locks, and Windows", True, False),
        ("Flooring, Walls, and Paint", False, True),
    ]
    issue_rows: list[list[dict]] = [
        [
            {"text": "Category", "is_header": True},
            {"text": "Urgent", "is_header": True, "cls": "cb-col"},
            {"text": "Routine", "is_header": True, "cls": "cb-col"},
        ]
    ]
    for cat, urgent, routine in issues:
        issue_rows.append(
            [
                {"text": cat},
                {"checkbox": urgent, "cls": "cb-cell"},
                {"checkbox": routine, "cls": "cb-cell"},
            ]
        )
    doc.add_heading("Issue Category", level=1)
    doc.add_table(rows=issue_rows, header_rows=1, table_class="issue-table")

    doc.add_heading("Description of problem", level=1)
    doc.add_paragraph(
        "The cold-water shutoff valve under the kitchen sink has developed a steady drip that "
        "fills a small catch tray every four hours, and dampness is beginning to stain the cabinet "
        "base. In addition, the balcony deadbolt sticks when turned from the inside and requires "
        "alignment so the door latches securely.",
        css_class="desc-box",
    )

    doc.add_checkbox_sentence(
        "I authorize property management and licensed maintenance staff to enter the apartment "
        "between 9:00 AM and 5:00 PM if I am not home.",
        checked=True,
    )

    doc.add_blanks_row([("Tenant signature:", 240), ("Date:", 140)])
    doc.add_blanks_row([("Phone:", 180)])
    return doc


def build_purchase_requisition() -> FormDocument:
    css = """
@page {
  size: letter;
  margin: 0.55in 0.6in;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Verdana, Helvetica, sans-serif;
  font-size: 9pt;
  line-height: 1.38;
  color: #1f2824;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.doc-banner {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  background-color: #e9f2ee;
  border-bottom: 3px solid #1d4d3b;
  padding: 10px 12px;
  margin-bottom: 12px;
}
.doc-banner h1 {
  font-size: 15pt;
  color: #1d4d3b;
  margin: 0;
}
.banner-meta {
  font-size: 9.5pt;
  color: #1d4d3b;
}
.meta-label {
  font-weight: bold;
}
h2 {
  font-size: 10.2pt;
  color: #1d4d3b;
  background-color: #eef5f2;
  padding: 4px 8px;
  margin: 12px 0 7px 0;
  border-left: 4px solid #1d4d3b;
}
.page-break {
  page-break-before: always;
  break-before: page;
}
.kv-lines {
  margin: 0 0 8px 4px;
}
.kv-line {
  margin-bottom: 3px;
}
.kv-label {
  font-weight: bold;
  color: #1d4d3b;
}
.table-caption {
  font-size: 8.5pt;
  color: #465750;
  margin: 2px 0 5px 0;
}
table.items-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 8.5pt;
  margin-bottom: 8px;
}
table.items-table th,
table.items-table td {
  border: 1px solid #9db2a9;
  padding: 4px 6px;
}
table.items-table th {
  background-color: #1d4d3b;
  color: #ffffff;
  font-weight: bold;
  text-align: left;
}
table.items-table th.num,
table.items-table td.num {
  text-align: right;
  white-space: nowrap;
}
table.items-table td.code {
  width: 68px;
  white-space: nowrap;
}
table.items-table tr.alt-row td {
  background-color: #f6faf8;
}
table.items-table td.tot-lbl {
  text-align: right;
  font-weight: bold;
  background-color: #eef5f2;
  color: #1d4d3b;
}
table.items-table tr.grand-total td {
  font-weight: bold;
  background-color: #dcebe4;
  color: #133528;
}
table.budget-table {
  width: 68%;
  border-collapse: collapse;
  border: none;
  margin: 6px 0 14px 4px;
  font-size: 9pt;
}
table.budget-table td {
  border: none;
  padding: 5px 10px 5px 0;
}
table.budget-table td.b-lbl {
  font-weight: bold;
  color: #1d4d3b;
  width: 150px;
}
.cb-row-inline {
  display: flex;
  gap: 30px;
  margin: 8px 0 14px 4px;
}
.cb-item input[type="checkbox"] {
  width: 13px;
  height: 13px;
  vertical-align: middle;
  margin: 0 5px 1px 0;
}
.blanks-row {
  display: flex;
  gap: 28px;
  margin: 16px 0 6px 4px;
  align-items: baseline;
}
.blank-label {
  font-weight: bold;
  color: #1d4d3b;
}
.blank-line {
  display: inline-block;
  height: 12px;
  border-bottom: 1px solid #1f2824;
  vertical-align: baseline;
}
.policy-note {
  margin-top: 18px;
  font-size: 8.5pt;
  color: #465750;
}
""".strip()

    doc = FormDocument(
        name="purchase_requisition",
        page_title="Purchase Requisition",
        css=css,
    )

    doc.add_title_with_right_field(
        title="Purchase Requisition",
        key="Requisition No:",
        value="PR-2026-0842",
    )

    requester_details = [
        ("Requester Name:", "Daniel R. Okafor"),
        ("Department:", "Platform Infrastructure Engineering"),
        ("Email:", "d.okafor@veridian-labs.example"),
        ("Request Date:", "November 3, 2025"),
        ("Needed By:", "November 21, 2025"),
        ("Preferred Vendor:", "Cascadia Office & Hardware Supply LLC"),
    ]
    doc.add_heading("Requester Details", level=1)
    doc.add_kv_lines(requester_details)

    line_items = [
        ("EQ-101", "27-inch 4K IPS Monitor (USB-C)", 6, 42000),
        ("EQ-102", "Thunderbolt 4 Docking Station", 6, 24000),
        ("EQ-103", "Ergonomic Mechanical Keyboard", 8, 11500),
        ("EQ-104", "Wireless Precision Mouse", 8, 6500),
        ("EQ-105", "Dual-Monitor Desk Mount Arm", 6, 9500),
        ("NW-201", "24-Port Managed Gigabit Switch", 2, 38000),
        ("NW-202", "Cat6A Shielded Patch Cable (3m, 10-pack)", 4, 5500),
        ("NW-203", "SFP+ 10G Fiber Transceiver Module", 4, 8500),
        ("PW-301", "1500VA Rack-Mount UPS Battery Backup", 2, 49000),
        ("PW-302", "8-Outlet Surge Protected PDU", 4, 7500),
        ("AV-401", "Conference Room 4K Bar Camera", 2, 64000),
        ("OF-501", "Mesh Task Chair with Lumbar Support", 5, 33000),
    ]

    table_rows: list[list[dict]] = [
        [
            {"text": "Item", "is_header": True},
            {"text": "Description", "is_header": True},
            {"text": "Qty", "is_header": True, "cls": "num"},
            {"text": "Unit price", "is_header": True, "cls": "num"},
            {"text": "Amount", "is_header": True, "cls": "num"},
        ]
    ]
    subtotal_cents = 0
    for idx, (code, desc, qty, unit_cents) in enumerate(line_items):
        amount_cents = qty * unit_cents
        subtotal_cents += amount_cents
        row_cls = "alt-row" if idx % 2 == 1 else ""
        table_rows.append(
            [
                {"text": code, "cls": "code", "row_cls": row_cls},
                {"text": desc},
                {"text": str(qty), "cls": "num"},
                {"text": fmt_usd(unit_cents), "cls": "num"},
                {"text": fmt_usd(amount_cents), "cls": "num"},
            ]
        )

    tax_rate_pct = 8
    if (subtotal_cents * tax_rate_pct) % 100 != 0:
        raise ValueError("Tax calculation must yield exact cents.")
    shipping_cents = 18500
    tax_cents = (subtotal_cents * tax_rate_pct) // 100
    total_cents = subtotal_cents + shipping_cents + tax_cents

    totals = [
        ("Subtotal", fmt_usd(subtotal_cents), ""),
        ("Shipping", fmt_usd(shipping_cents), ""),
        ("Tax", fmt_usd(tax_cents), ""),
        ("Total", fmt_usd(total_cents), "grand-total"),
    ]
    totals_fields: list[tuple[str, str, str]] = []
    for lbl, val, row_cls in totals:
        table_rows.append(
            [
                {"text": lbl, "colspan": 4, "cls": "tot-lbl", "row_cls": row_cls},
                {"text": val, "cls": "num"},
            ]
        )
        totals_fields.append((lbl, val, "text"))

    doc.add_heading("Line Items", level=1)
    doc.add_table(
        rows=table_rows,
        header_rows=1,
        caption="Table 1: Workstation, Networking, and Office Equipment Order",
        table_class="items-table",
        field_specs=totals_fields,
    )

    doc.add_raw_html('<div class="page-break"></div>')

    budget_entries = [
        ("Cost Center:", "CC-4410-INFRA"),
        ("GL Account:", "6240-HW-EQUIP"),
        ("Project Code:", "PRJ-2026-DC04"),
        ("Fiscal Year:", "FY2026"),
        ("PO Reference:", ""),
    ]
    budget_rows: list[list[dict]] = []
    budget_fields: list[tuple[str, str, str]] = []
    for key, val in budget_entries:
        if val == "":
            budget_rows.append(
                [
                    {"text": key, "cls": "b-lbl"},
                    {"blank_width": 180},
                ]
            )
            budget_fields.append((key, "", "blank"))
        else:
            budget_rows.append(
                [
                    {"text": key, "cls": "b-lbl"},
                    {"text": val},
                ]
            )
            budget_fields.append((key, val, "text"))

    doc.add_heading("Budget Allocation", level=1)
    doc.add_table(
        rows=budget_rows,
        header_rows=0,
        table_class="budget-table",
        field_specs=budget_fields,
    )

    approval_options = [
        ("Approved", True),
        ("Rejected", False),
        ("On hold", False),
    ]
    doc.add_heading("Approval Status", level=1)
    doc.add_checkbox_group(approval_options, css_class="cb-row-inline")

    doc.add_heading("Approver Sign-Off", level=1)
    doc.add_blanks_row([("Approver Name:", 220), ("Title:", 180)])
    doc.add_blanks_row([("Approver Signature:", 220), ("Date:", 150)])

    doc.add_paragraph(
        "Completed requisitions exceeding $10,000 require Finance Director countersignature "
        "before a purchase order is issued to the vendor.",
        css_class="policy-note",
    )
    return doc


def build_medical_history_questionnaire() -> FormDocument:
    css = """
@page {
  size: letter;
  margin: 0.55in 0.6in;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Helvetica, Arial, sans-serif;
  font-size: 9.5pt;
  line-height: 1.4;
  color: #1f2b2c;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 15pt;
  background-color: #0d6b6e;
  color: #ffffff;
  margin: 0 0 14px 0;
  padding: 10px 14px;
}
h2 {
  font-size: 11pt;
  color: #0d6b6e;
  margin: 14px 0 7px 0;
  padding-bottom: 3px;
  border-bottom: 1.5px solid #96c7c8;
}
.page-break {
  page-break-before: always;
  break-before: page;
}
.kv-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 24px;
  row-gap: 6px;
  margin-bottom: 10px;
}
.kv-label {
  font-weight: bold;
  color: #0d6b6e;
}
.table-caption {
  font-size: 8.8pt;
  color: #425a5b;
  margin: 2px 0 5px 0;
}
table.med-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 9.2pt;
  margin-bottom: 10px;
}
table.med-table th,
table.med-table td {
  border: 1px solid #a6cbcc;
  padding: 6px 8px;
  text-align: left;
}
table.med-table th {
  background-color: #e6f4f4;
  color: #0b5659;
  font-weight: bold;
}
table.med-table th.yn-col,
table.med-table td.cb-cell {
  text-align: center;
  width: 58px;
}
table.med-table td.cb-cell input[type="checkbox"] {
  width: 13px;
  height: 13px;
  margin: 0;
  vertical-align: middle;
}
.cb-grid-3 {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  column-gap: 16px;
  row-gap: 7px;
  margin: 8px 0 14px 0;
}
.cb-item input[type="checkbox"] {
  width: 13px;
  height: 13px;
  vertical-align: middle;
  margin: 0 5px 1px 0;
}
p.cb-sentence {
  margin: 8px 0;
}
p.cb-sentence input[type="checkbox"] {
  width: 13px;
  height: 13px;
  vertical-align: middle;
  margin: 0 6px 2px 0;
}
.blanks-row {
  display: flex;
  gap: 32px;
  margin-top: 22px;
  align-items: baseline;
}
.blank-label {
  font-weight: bold;
  color: #0d6b6e;
}
.blank-line {
  display: inline-block;
  height: 12px;
  border-bottom: 1px solid #1f2b2c;
  vertical-align: baseline;
}
""".strip()

    doc = FormDocument(
        name="medical_history_questionnaire",
        page_title="Harborview Medical Clinic — Patient History Questionnaire",
        css=css,
    )

    doc.add_heading("Harborview Medical Clinic — Patient History Questionnaire", level=0)

    patient_details = [
        ("Patient Name:", "Priya N. Subramanian"),
        ("Date of Birth:", "March 18, 1984"),
        ("Patient ID:", "HMC-773920"),
        ("Phone Number:", "(617) 555-0193"),
        ("Primary Physician:", "Dr. Samuel T. Lindholm"),
        ("Visit Date:", "October 22, 2025"),
        ("Insurance Plan:", "Harborview Health Select"),
        ("Member ID:", "HV-90841255"),
    ]
    doc.add_heading("Patient Information", level=1)
    doc.add_kv_grid(patient_details)

    yn_questions = [
        ("Have you been diagnosed with high blood pressure or hypertension?", False, True),
        ("Have you ever been diagnosed with diabetes or elevated blood sugar?", False, True),
        ("Do you have a history of asthma, bronchitis, or chronic lung disease?", True, False),
        ("Have you had any surgeries or hospital admissions in the past five years?", True, False),
        ("Are you currently taking any prescription medications on a daily basis?", True, False),
        ("Do you have a family history of heart disease or stroke before age 60?", False, True),
        ("Have you experienced unexplained weight loss or persistent fever recently?", False, True),
        ("Do you currently use tobacco or nicotine products?", False, True),
    ]
    yn_rows: list[list[dict]] = [
        [
            {"text": "Question", "is_header": True},
            {"text": "Yes", "is_header": True, "cls": "yn-col"},
            {"text": "No", "is_header": True, "cls": "yn-col"},
        ]
    ]
    for question, is_yes, is_no in yn_questions:
        yn_rows.append(
            [
                {"text": question},
                {"checkbox": is_yes, "cls": "cb-cell"},
                {"checkbox": is_no, "cls": "cb-cell"},
            ]
        )
    doc.add_heading("Medical History", level=1)
    doc.add_table(rows=yn_rows, header_rows=1, table_class="med-table")

    doc.add_raw_html('<div class="page-break"></div>')

    symptoms = [
        ("Fatigue", True),
        ("Shortness of breath", False),
        ("Persistent cough", True),
        ("Chest discomfort", False),
        ("Frequent headaches", True),
        ("Dizziness or vertigo", False),
        ("Joint stiffness", False),
        ("Skin rash or itching", False),
        ("Sleep disturbance", False),
    ]
    doc.add_heading("Current symptoms", level=1)
    doc.add_checkbox_group(symptoms, css_class="cb-grid-3")

    allergies = [
        ("Penicillin", "Hives and facial swelling", "Severe"),
        ("Sulfonamides", "Widespread skin rash", "Moderate"),
        ("Walnuts", "Throat tightness and itching", "Severe"),
        ("Dust mites", "Nasal congestion and sneezing", "Mild"),
    ]
    allergy_rows: list[list[dict]] = [
        [
            {"text": "Allergen", "is_header": True},
            {"text": "Reaction", "is_header": True},
            {"text": "Severity", "is_header": True},
        ]
    ]
    for allergen, reaction, severity in allergies:
        allergy_rows.append(
            [
                {"text": allergen},
                {"text": reaction},
                {"text": severity},
            ]
        )
    doc.add_heading("Known Allergies", level=1)
    doc.add_table(
        rows=allergy_rows,
        header_rows=1,
        caption="Table 1: Documented Drug, Food, and Environmental Allergies",
        table_class="med-table",
    )

    doc.add_heading("Patient Consent", level=1)
    doc.add_checkbox_sentence(
        "I confirm that the medical history, symptom details, and allergies listed above are "
        "accurate and complete to the best of my knowledge.",
        checked=True,
    )
    doc.add_checkbox_sentence(
        "I consent to Harborview Medical Clinic storing this questionnaire in my medical record "
        "for clinical evaluation and care coordination.",
        checked=True,
    )

    doc.add_blanks_row([("Patient Signature:", 240), ("Date:", 150)])
    return doc


def build_volunteer_application() -> FormDocument:
    css = """
@page {
  size: letter;
  margin: 0.48in 0.6in;
}
* {
  box-sizing: border-box;
}
body {
  font-family: "Times New Roman", Georgia, serif;
  font-size: 9.8pt;
  line-height: 1.32;
  color: #241c1e;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 16pt;
  color: #6b2737;
  margin: 0 0 8px 0;
  padding-left: 11px;
  border-left: 5px solid #6b2737;
}
p.intro {
  margin: 0 0 10px 0;
  color: #3d3235;
}
h2 {
  font-size: 11pt;
  color: #6b2737;
  margin: 11px 0 5px 0;
  padding-bottom: 2px;
  border-bottom: 1px solid #d7b9c0;
}
.kv-lines {
  max-width: 520px;
  margin-bottom: 6px;
}
.kv-line {
  display: flex;
  gap: 8px;
  margin-bottom: 3px;
}
.kv-label {
  font-weight: bold;
  color: #6b2737;
  flex: 0 0 130px;
}
.kv-value {
  flex: 1 1 auto;
}
table.avail-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 9.2pt;
  margin-bottom: 6px;
}
table.avail-table th,
table.avail-table td {
  border: 1px solid #c6a5ad;
  padding: 4px 7px;
  text-align: left;
}
table.avail-table th {
  background-color: #f6ecef;
  color: #6b2737;
  font-weight: bold;
}
table.avail-table th.slot-col,
table.avail-table td.cb-cell {
  text-align: center;
  width: 18%;
}
table.avail-table td.cb-cell input[type="checkbox"] {
  width: 12px;
  height: 12px;
  margin: 0;
  vertical-align: middle;
}
.cb-grid-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  column-gap: 24px;
  row-gap: 4px;
  margin: 4px 0 6px 0;
}
.cb-item input[type="checkbox"] {
  width: 12px;
  height: 12px;
  vertical-align: middle;
  margin: 0 5px 1px 0;
}
table.contact-table {
  width: 65%;
  border-collapse: collapse;
  border: none;
  margin: 2px 0 6px 0;
  font-size: 9.5pt;
}
table.contact-table td {
  border: none;
  padding: 2px 8px 2px 0;
}
table.contact-table td.c-lbl {
  font-weight: bold;
  color: #6b2737;
  width: 135px;
}
ol.terms-list {
  margin: 4px 0 12px 0;
  padding-left: 20px;
}
ol.terms-list li {
  margin-bottom: 3px;
}
.blanks-row {
  display: flex;
  margin-top: 12px;
  align-items: baseline;
}
.blank-label {
  font-weight: bold;
  color: #6b2737;
}
.blank-line {
  display: inline-block;
  height: 12px;
  border-bottom: 1px solid #241c1e;
  vertical-align: baseline;
}
""".strip()

    doc = FormDocument(
        name="volunteer_application",
        page_title="Meadowbrook Public Library — Volunteer Application",
        css=css,
    )

    doc.add_heading("Meadowbrook Public Library — Volunteer Application", level=0)
    doc.add_paragraph(
        "Thank you for your interest in supporting community reading and public programs at "
        "Meadowbrook Public Library. Please review your contact information, weekly availability, "
        "and volunteer terms below before signing.",
        css_class="intro",
    )

    personal_details = [
        ("Applicant Name:", "Gabriel S. Morales"),
        ("Email Address:", "g.morales@cedarmail.example"),
        ("Phone Number:", "(360) 555-0139"),
        (
            "Mailing Address:",
            "1480 Meadowbrook Parkway North, Apartment 12C, Cedar Grove District, Bellingham, WA 98225",
        ),
    ]
    doc.add_heading("Personal Details", level=1)
    doc.add_kv_lines(personal_details)

    availability = [
        ("Monday", False, True, True),
        ("Tuesday", False, False, True),
        ("Wednesday", True, True, False),
        ("Thursday", False, True, False),
        ("Friday", False, False, True),
        ("Saturday", True, True, False),
        ("Sunday", True, False, False),
    ]
    avail_rows: list[list[dict]] = [
        [
            {"text": "Day", "is_header": True},
            {"text": "Morning", "is_header": True, "cls": "slot-col"},
            {"text": "Afternoon", "is_header": True, "cls": "slot-col"},
            {"text": "Evening", "is_header": True, "cls": "slot-col"},
        ]
    ]
    for day, morning, afternoon, evening in availability:
        avail_rows.append(
            [
                {"text": day},
                {"checkbox": morning, "cls": "cb-cell"},
                {"checkbox": afternoon, "cls": "cb-cell"},
                {"checkbox": evening, "cls": "cb-cell"},
            ]
        )
    doc.add_heading("Weekly Availability", level=1)
    doc.add_table(rows=avail_rows, header_rows=1, table_class="avail-table")

    skills = [
        ("Book shelving and cataloging", True),
        ("Children's storytime reading", False),
        ("Adult literacy tutoring", True),
        ("Basic computer assistance", True),
        ("Event setup and registration", False),
        ("Bilingual visitor support", False),
        ("Local archive digitization", True),
        ("Homebound book delivery", False),
    ]
    doc.add_heading("Volunteer Skills", level=1)
    doc.add_checkbox_group(skills, css_class="cb-grid-2")

    emergency_contact = [
        ("Contact Name:", "Hannah L. Morales"),
        ("Relationship:", "Sister"),
        ("Phone Number:", "(360) 555-0182"),
    ]
    ec_rows: list[list[dict]] = []
    ec_fields: list[tuple[str, str, str]] = []
    for key, val in emergency_contact:
        ec_rows.append(
            [
                {"text": key, "cls": "c-lbl"},
                {"text": val},
            ]
        )
        ec_fields.append((key, val, "text"))
    doc.add_heading("Emergency Contact", level=1)
    doc.add_table(
        rows=ec_rows,
        header_rows=0,
        table_class="contact-table",
        field_specs=ec_fields,
    )

    terms = [
        "Volunteers agree to complete a two-hour library orientation prior to their first shift.",
        "Schedule changes or absences must be reported to the coordinator at least 24 hours ahead.",
        "All patron records and borrowing histories remain confidential and may not be disclosed.",
        "Volunteers represent Meadowbrook Public Library and uphold a welcoming environment.",
    ]
    doc.add_heading("Volunteer Terms", level=1)
    doc.add_ordered_list(terms)

    doc.add_blanks_row([("Applicant Signature:", 250)])
    return doc


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_forms_c.py OUTPUT_DIR\n")
        return 1

    out_dir = Path(argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        build_conference_registration,
        build_tenant_maintenance_request,
        build_purchase_requisition,
        build_medical_history_questionnaire,
        build_volunteer_application,
    ]
    for builder in builders:
        doc = builder()
        doc.write(out_dir)

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
