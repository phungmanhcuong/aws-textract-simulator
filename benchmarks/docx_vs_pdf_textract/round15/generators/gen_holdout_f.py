#!/usr/bin/env python3
"""Generate five realistic HTML business documents and matching ground-truth JSON files."""

import html
import json
import pathlib
import sys

EXT = "html"


def esc(text):
    return html.escape(str(text), quote=True)


def fmt_money(cents):
    dollars = cents // 100
    rem = cents % 100
    return f"${dollars:,}.{rem:02d}"


class DocumentBuilder:
    """Builds HTML body fragments and ground-truth records from the same data."""

    def __init__(self, stem, title, css):
        self.stem = stem
        self.title = title
        self.css = css
        self.parts = []
        self.truth = {
            "document": f"{stem}.{EXT}",
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
            "fields": [],
        }

    def raw(self, html_str):
        self.parts.append(html_str)

    def add_heading(self, text, level, css_class=""):
        self.truth["headings"].append({"text": text, "level": level})
        tag = f"h{level + 1}"
        cls = f' class="{esc(css_class)}"' if css_class else ""
        self.parts.append(f"<{tag}{cls}>{esc(text)}</{tag}>")

    def add_paragraph(self, text, css_class=""):
        cls = f' class="{esc(css_class)}"' if css_class else ""
        self.parts.append(f"<p{cls}>{esc(text)}</p>")

    def add_bullet_list(self, items, css_class=""):
        cls = f' class="{esc(css_class)}"' if css_class else ""
        li_html = []
        for item in items:
            self.truth["list_items"].append({"text": item, "label": None})
            li_html.append(f"  <li>{esc(item)}</li>")
        self.parts.append(f"<ul{cls}>\n" + "\n".join(li_html) + "\n</ul>")

    def add_text_field_html(self, key, value, in_table=False):
        self.truth["fields"].append(
            {
                "key": key,
                "value": value,
                "kind": "text",
                "in_table": in_table,
            }
        )
        return (
            f'<span class="field-key">{esc(key)}</span> '
            f'<span class="field-val">{esc(value)}</span>'
        )

    def add_blank_field_html(self, key, blank_class="blank", in_table=False):
        self.truth["fields"].append(
            {
                "key": key,
                "value": "",
                "kind": "blank",
                "in_table": in_table,
            }
        )
        return (
            f'<span class="field-key">{esc(key)}</span> '
            f'<span class="{esc(blank_class)}"></span>'
        )

    def add_checkbox_field_html(self, label, checked, label_class="cb-label", in_table=False):
        self.truth["checkboxes"].append(
            {
                "checked": bool(checked),
                "in_table": in_table,
                "kind": "input",
            }
        )
        self.truth["fields"].append(
            {
                "key": label,
                "value": "SELECTED" if checked else "NOT_SELECTED",
                "kind": "checkbox",
                "in_table": in_table,
            }
        )
        chk = " checked" if checked else ""
        cls = f' class="{esc(label_class)}"' if label_class else ""
        return f'<label{cls}><input type="checkbox"{chk}> {esc(label)}</label>'

    def add_table_checkbox_html(self, checked):
        self.truth["checkboxes"].append(
            {
                "checked": bool(checked),
                "in_table": True,
                "kind": "input",
            }
        )
        chk = " checked" if checked else ""
        return f'<input type="checkbox"{chk}>'

    def record_table(self, caption, header_rows, cells, merges=None):
        self.truth["tables"].append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": cells,
                "merges": merges if merges is not None else [],
            }
        )

    def render_html(self):
        body = "\n".join(self.parts)
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '<meta charset="utf-8">\n'
            f"<title>{esc(self.title)}</title>\n"
            "<style>\n"
            f"{self.css.strip()}\n"
            "</style>\n"
            "</head>\n"
            "<body>\n"
            f"{body}\n"
            "</body>\n"
            "</html>\n"
        )

    def write(self, out_dir):
        html_path = out_dir / f"{self.stem}.{EXT}"
        truth_path = out_dir / f"{self.stem}.truth.json"
        html_path.write_text(self.render_html(), encoding="utf-8")
        with truth_path.open("w", encoding="utf-8") as fh:
            json.dump(self.truth, fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def build_company_newsletter():
    css = """
@page {
  size: letter;
  margin: 0.6in 0.6in 0.65in 0.6in;
}
body {
  font-family: Georgia, serif;
  font-size: 9.5pt;
  line-height: 1.42;
  color: #1f2429;
  margin: 0;
}
.masthead {
  border-top: 3px solid #1b365d;
  border-bottom: 1.5px solid #1b365d;
  padding: 10px 0 8px 0;
  margin-bottom: 16px;
  text-align: center;
}
h1 {
  font-size: 22pt;
  font-weight: bold;
  color: #1b365d;
  margin: 0 0 4px 0;
  letter-spacing: 0.4px;
}
.subtitle {
  font-size: 9.5pt;
  font-style: italic;
  color: #4f5d6b;
  margin: 0;
}
.columns {
  column-count: 3;
  column-gap: 22px;
  column-rule: 1px solid #c5cfd9;
}
.article {
  margin-bottom: 14px;
}
.columns h2 {
  font-size: 11pt;
  font-weight: bold;
  color: #1b365d;
  border-bottom: 1.5px solid #8c6d1f;
  padding-bottom: 3px;
  margin: 0 0 7px 0;
  break-after: avoid;
  page-break-after: avoid;
}
.article p {
  margin: 0 0 8px 0;
  text-align: left;
}
.article ul {
  margin: 4px 0 8px 0;
  padding-left: 16px;
}
.article li {
  margin-bottom: 4px;
}
.page-two {
  break-before: page;
  page-break-before: always;
}
.page-two h2 {
  font-size: 14pt;
  font-weight: bold;
  color: #1b365d;
  border-bottom: 2px solid #1b365d;
  padding-bottom: 4px;
  margin: 0 0 10px 0;
}
.events-intro {
  margin: 0 0 14px 0;
  color: #36414d;
}
.table-caption {
  font-size: 10.5pt;
  font-weight: bold;
  color: #1b365d;
  margin: 0 0 6px 0;
}
table.events-table {
  width: 100%;
  border-collapse: collapse;
  margin-top: 4px;
}
table.events-table th {
  text-align: left;
  font-weight: bold;
  color: #1b365d;
  padding: 8px 10px;
  border-top: 2px solid #1b365d;
  border-bottom: 1.5px solid #1b365d;
  background-color: #f4f6f9;
}
table.events-table td {
  padding: 8px 10px;
  border-bottom: 1px solid #cfd8e3;
  vertical-align: top;
}
"""
    title = "Northstar Logistics Quarterly Chronicle"
    subtitle = "Autumn 2026 Edition - Volume 11, Issue 3 - Internal Staff Publication"

    articles = [
        {
            "heading": "Tacoma Cold-Chain Hub Opens Ahead of Schedule",
            "paragraphs": [
                (
                    "Our new 140,000-square-foot cold-chain transfer facility in Tacoma "
                    "began commercial dispatch operations on October 5, three weeks ahead "
                    "of the original construction baseline. The site adds twenty-four "
                    "temperature-controlled dock doors serving Pacific Northwest produce "
                    "and pharmaceutical shippers."
                ),
                (
                    "Regional operations director Elena Novak credited the early launch to "
                    "coordinated vendor commissioning and overnight systems testing by the "
                    "warehouse automation team. Daily outbound volume has already reached "
                    "sixty-eight percent of first-quarter capacity targets."
                ),
            ],
            "bullets": [],
        },
        {
            "heading": "Fleet Electrification Reaches Forty Regional Vans",
            "paragraphs": [
                (
                    "Twelve additional battery-electric delivery vans entered service in "
                    "Minneapolis and Denver during September, bringing our short-haul zero-"
                    "tailpipe fleet to forty vehicles. Depot charging pedestals installed "
                    "over the summer now replenish the vans during off-peak overnight windows."
                ),
                (
                    "Maintenance records from the first six months show a twenty-nine percent "
                    "reduction in routine brake and fluid service visits compared with diesel "
                    "vans assigned to comparable urban routes."
                ),
            ],
            "bullets": [],
        },
        {
            "heading": "Five Priorities for Peak-Season Readiness",
            "paragraphs": [
                (
                    "As retail freight volumes climb toward November, every regional hub is "
                    "standardizing dispatch and yard procedures. Facility leads have aligned "
                    "on five operational priorities for the upcoming peak window:"
                ),
            ],
            "bullets": [
                "Complete winter tire and battery inspections across all line-haul tractors.",
                "Cross-train twenty-five dock coordinators on automated parcel sorting lanes.",
                "Verify backup generator fuel reserves at all coastal and mountain depots.",
                "Publish updated two-hour appointment windows with top carrier partners.",
                "Audit handheld scanner spares and thermal label stock before November 1.",
            ],
        },
        {
            "heading": "Customer On-Time Score Hits 98.4 Percent",
            "paragraphs": [
                (
                    "Third-quarter service audits recorded a company-wide on-time delivery "
                    "rate of 98.4 percent across more than 410,000 tracked shipments. "
                    "Midwest cross-dock transfers led all divisions after introducing "
                    "standardized pre-staging lanes for multi-stop pallet freight."
                ),
            ],
            "bullets": [],
        },
        {
            "heading": "Mentorship Cohort Welcomes Thirty-Two Associates",
            "paragraphs": [
                (
                    "Human Resources launched the sixth annual Operations Leadership "
                    "Mentorship Cohort this month, pairing thirty-two warehouse leads, "
                    "dispatchers, and route analysts with senior managers across six states. "
                    "Participants will meet biweekly through April to complete applied "
                    "process-improvement projects."
                ),
                (
                    "Graduates from last year's cohort implemented pallet-wrapping standards "
                    "and dock-scheduling checklists that lowered freight damage claims by "
                    "fourteen percent company-wide."
                ),
            ],
            "bullets": [],
        },
    ]

    events_heading = "Upcoming Company Events"
    events_intro = (
        "All staff are invited to mark the following regional briefings, safety workshops, "
        "and community service dates on their calendars. Registration details are distributed "
        "by site managers two weeks prior to each session."
    )
    events_caption = "Table 1: Northstar Logistics Events Calendar (November 2026 - March 2027)"
    events_headers = ["Event", "Date", "Location"]
    events_rows = [
        ["Peak-Season Safety Stand-Down", "November 12, 2026", "All Regional Depots"],
        ["Q4 All-Hands Town Hall", "December 3, 2026", "Seattle HQ Auditorium and Livestream"],
        ["Annual Carrier Partner Forum", "January 21, 2027", "Chicago Riverfront Center"],
        ["Cold-Chain Compliance Workshop", "February 9, 2027", "Tacoma Transfer Hub, Room B"],
        ["Regional Driver Recognition Banquet", "February 26, 2027", "Minneapolis Civic Hall"],
        ["Spring Logistics Innovation Summit", "March 18, 2027", "Denver Operations Center"],
    ]

    doc = DocumentBuilder("company_newsletter", title, css)
    doc.raw('<div class="masthead">')
    doc.add_heading(title, level=0)
    doc.add_paragraph(subtitle, css_class="subtitle")
    doc.raw("</div>")

    doc.raw('<div class="columns">')
    for art in articles:
        doc.raw('<div class="article">')
        doc.add_heading(art["heading"], level=1)
        for para in art["paragraphs"]:
            doc.add_paragraph(para)
        if art["bullets"]:
            doc.add_bullet_list(art["bullets"])
        doc.raw("</div>")
    doc.raw("</div>")

    doc.raw('<div class="page-two">')
    doc.add_heading(events_heading, level=1)
    doc.add_paragraph(events_intro, css_class="events-intro")
    doc.add_paragraph(events_caption, css_class="table-caption")

    table_cells = [list(events_headers)] + [list(r) for r in events_rows]
    doc.record_table(caption=events_caption, header_rows=1, cells=table_cells, merges=[])

    t_lines = ['<table class="events-table">', "  <thead>", "    <tr>"]
    for h in events_headers:
        t_lines.append(f"      <th>{esc(h)}</th>")
    t_lines.extend(["    </tr>", "  </thead>", "  <tbody>"])
    for row in events_rows:
        t_lines.append("    <tr>")
        for cell in row:
            t_lines.append(f"      <td>{esc(cell)}</td>")
        t_lines.append("    </tr>")
    t_lines.extend(["  </tbody>", "</table>"])
    doc.raw("\n".join(t_lines))
    doc.raw("</div>")
    return doc


def build_service_work_order():
    css = """
@page {
  size: letter;
  margin: 0.55in 0.6in 0.55in 0.6in;
}
body {
  font-family: Arial, sans-serif;
  font-size: 9.5pt;
  line-height: 1.38;
  color: #1f2933;
  margin: 0;
}
.header-row {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  border-bottom: 2.5px solid #2c3e50;
  padding-bottom: 8px;
  margin-bottom: 14px;
}
h1 {
  font-size: 18pt;
  font-weight: bold;
  color: #2c3e50;
  margin: 0;
}
.wo-number {
  font-size: 10.5pt;
  color: #2c3e50;
}
.wo-number .field-key {
  font-weight: bold;
}
.info-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  margin-bottom: 16px;
}
.info-card {
  border: 1px solid #cbd5e1;
  background-color: #f8fafc;
  padding: 10px 12px;
}
.info-card h2 {
  font-size: 10.5pt;
  font-weight: bold;
  color: #2c3e50;
  border-bottom: 1px solid #cbd5e1;
  padding-bottom: 4px;
  margin: 0 0 8px 0;
}
.detail-line {
  margin: 0 0 4px 0;
}
.detail-line .field-key {
  font-weight: bold;
  color: #334155;
}
h2.section-title {
  font-size: 11pt;
  font-weight: bold;
  color: #2c3e50;
  margin: 14px 0 7px 0;
}
table.parts-table {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 14px;
}
table.parts-table th,
table.parts-table td {
  border: 1px solid #94a3b8;
  padding: 5.5px 8px;
}
table.parts-table th {
  background-color: #2c3e50;
  color: #ffffff;
  font-weight: bold;
  text-align: left;
}
table.parts-table th.num,
table.parts-table td.num {
  text-align: right;
}
table.parts-table td.total-label {
  text-align: right;
  font-weight: bold;
  background-color: #f1f5f9;
}
table.parts-table tr.grand-total td {
  font-weight: bold;
  background-color: #e2e8f0;
}
.status-row {
  display: flex;
  flex-wrap: nowrap;
  gap: 20px;
  align-items: center;
  padding: 8px 10px;
  border: 1px solid #cbd5e1;
  background-color: #f8fafc;
  margin-bottom: 16px;
}
.cb-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  white-space: nowrap;
}
.cb-label input[type="checkbox"] {
  width: 13px;
  height: 13px;
  margin: 0;
}
.sig-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 24px;
  margin-top: 12px;
}
.sig-item {
  padding-top: 8px;
}
.sig-item .field-key {
  font-weight: bold;
  color: #334155;
}
.blank {
  display: inline-block;
  width: 185px;
  border-bottom: 1px solid #1f2933;
  height: 1em;
  vertical-align: bottom;
}
"""
    title = "Cascade Mechanical Service Work Order"
    wo_key = "Work Order No:"
    wo_val = "WO-2026-4812"

    customer_details = [
        ("Customer Name:", "Briarwood Medical Clinic"),
        ("Account Number:", "ACC-7049"),
        ("Contact Person:", "Dr. Hannah Morales"),
        ("Phone Number:", "(503) 555-0148"),
    ]
    site_details = [
        ("Service Address:", "840 Cedar Avenue, Suite 210"),
        ("City and Postal:", "Portland, OR 97205"),
        ("Equipment Unit:", "Carrier Rooftop HVAC 48TC"),
        ("Service Date:", "October 14, 2026"),
    ]

    headers = ["Item", "Description", "Qty", "Unit price", "Amount"]
    # (item_code, description, qty, unit_price_cents)
    line_items = [
        ("LAB-01", "On-site HVAC diagnostic inspection", 2, 9500),
        ("LAB-02", "Compressor relay replacement labour", 3, 11000),
        ("PRT-104", "Dual-run capacitor 45/5 MFD", 2, 4250),
        ("PRT-218", "Contactor switch 24V 40A", 1, 6800),
        ("PRT-309", "Condenser fan motor assembly", 1, 24500),
        ("PRT-412", "Pleated MERV-11 air filter 20x25", 4, 1850),
        ("MAT-055", "R-410A refrigerant recharge (lb)", 3, 6200),
        ("MAT-089", "Insulated copper line seal kit", 1, 7200),
    ]

    subtotal_cents = 0
    rendered_rows = []
    for code, desc, qty, unit_cents in line_items:
        amt_cents = qty * unit_cents
        subtotal_cents += amt_cents
        rendered_rows.append(
            [code, desc, str(qty), fmt_money(unit_cents), fmt_money(amt_cents)]
        )

    # 8% sales/parts-service tax on $1,250.00 = $100.00 exact
    tax_cents = (subtotal_cents * 8) // 100
    total_cents = subtotal_cents + tax_cents
    totals_rows = [
        ("Subtotal", fmt_money(subtotal_cents), False),
        ("Tax", fmt_money(tax_cents), False),
        ("Total", fmt_money(total_cents), True),
    ]

    statuses = [
        ("Completed", True),
        ("Parts on order", False),
        ("Follow-up required", False),
        ("Customer declined repair", False),
    ]

    signatures = [
        "Technician Signature:",
        "Customer Signature:",
    ]

    doc = DocumentBuilder("service_work_order", title, css)

    doc.raw('<div class="header-row">')
    doc.add_heading(title, level=0)
    wo_html = doc.add_text_field_html(wo_key, wo_val, in_table=False)
    doc.raw(f'<div class="wo-number">{wo_html}</div>')
    doc.raw("</div>")

    doc.raw('<div class="info-grid">')
    doc.raw('<div class="info-card">')
    doc.add_heading("Customer Details", level=1)
    for k, v in customer_details:
        f_html = doc.add_text_field_html(k, v, in_table=False)
        doc.raw(f'<p class="detail-line">{f_html}</p>')
    doc.raw("</div>")

    doc.raw('<div class="info-card">')
    doc.add_heading("Site Details", level=1)
    for k, v in site_details:
        f_html = doc.add_text_field_html(k, v, in_table=False)
        doc.raw(f'<p class="detail-line">{f_html}</p>')
    doc.raw("</div>")
    doc.raw("</div>")

    doc.add_heading("Labour and Parts", level=1, css_class="section-title")

    table_cells = [list(headers)]
    merges = []
    t_lines = ['<table class="parts-table">', "  <thead>", "    <tr>"]
    for idx, h in enumerate(headers):
        cls = ' class="num"' if idx >= 2 else ""
        t_lines.append(f"      <th{cls}>{esc(h)}</th>")
    t_lines.extend(["    </tr>", "  </thead>", "  <tbody>"])

    for row in rendered_rows:
        table_cells.append(list(row))
        t_lines.append("    <tr>")
        for idx, val in enumerate(row):
            cls = ' class="num"' if idx >= 2 else ""
            t_lines.append(f"      <td{cls}>{esc(val)}</td>")
        t_lines.append("    </tr>")

    for label, amount_str, is_grand in totals_rows:
        row_idx = len(table_cells)
        table_cells.append([label, None, None, None, amount_str])
        merges.append([row_idx, 0, 1, 4])
        doc.truth["fields"].append(
            {
                "key": label,
                "value": amount_str,
                "kind": "text",
                "in_table": True,
            }
        )
        tr_cls = ' class="grand-total"' if is_grand else ""
        t_lines.append(f"    <tr{tr_cls}>")
        t_lines.append(f'      <td colspan="4" class="total-label">{esc(label)}</td>')
        t_lines.append(f'      <td class="num">{esc(amount_str)}</td>')
        t_lines.append("    </tr>")

    t_lines.extend(["  </tbody>", "</table>"])
    doc.record_table(caption=None, header_rows=1, cells=table_cells, merges=merges)
    doc.raw("\n".join(t_lines))

    doc.add_heading("Job Status", level=1, css_class="section-title")
    cb_html_list = [
        doc.add_checkbox_field_html(label, checked, label_class="cb-label", in_table=False)
        for label, checked in statuses
    ]
    doc.raw('<div class="status-row">\n  ' + "\n  ".join(cb_html_list) + "\n</div>")

    doc.add_heading("Authorization Signatures", level=1, css_class="section-title")
    doc.raw('<div class="sig-grid">')
    for sig_key in signatures:
        b_html = doc.add_blank_field_html(sig_key, blank_class="blank", in_table=False)
        doc.raw(f'<div class="sig-item">{b_html}</div>')
    doc.raw("</div>")
    return doc


def build_annual_benefits_enrollment():
    css = """
@page {
  size: A4;
  margin: 18mm 18mm 18mm 18mm;
}
body {
  font-family: Verdana, sans-serif;
  font-size: 9pt;
  line-height: 1.45;
  color: #1e293b;
  margin: 0;
}
.title-banner {
  border-left: 5px solid #0f5c6e;
  padding: 6px 0 6px 12px;
  margin-bottom: 14px;
}
h1 {
  font-size: 16pt;
  font-weight: bold;
  color: #0f5c6e;
  margin: 0 0 4px 0;
}
.intro {
  margin: 0 0 14px 0;
  color: #334155;
}
h2 {
  font-size: 11pt;
  font-weight: bold;
  color: #0f5c6e;
  border-bottom: 1.5px solid #0f5c6e;
  padding-bottom: 3px;
  margin: 16px 0 8px 0;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 12px;
}
table.emp-table td {
  border: 1px solid #94a3b8;
  padding: 6px 8px;
}
table.emp-table td.emp-label {
  background-color: #e6f0f3;
  font-weight: bold;
  color: #0f3d4a;
  width: 19%;
}
table.emp-table td.emp-val {
  width: 31%;
}
table.plan-table th,
table.plan-table td,
table.dep-table th,
table.dep-table td {
  border: 1px solid #94a3b8;
  padding: 7px 8px;
}
table.plan-table th,
table.dep-table th {
  background-color: #0f5c6e;
  color: #ffffff;
  font-weight: bold;
  text-align: left;
}
table.plan-table th.center,
table.plan-table td.center {
  text-align: center;
  width: 21%;
}
table.plan-table input[type="checkbox"] {
  width: 13px;
  height: 13px;
  vertical-align: middle;
  margin: 0;
}
.note-box {
  background-color: #f4f9fa;
  border: 1px solid #b8d4dc;
  padding: 8px 10px;
  margin-top: 8px;
  color: #334155;
}
.page-two {
  break-before: page;
  page-break-before: always;
}
.ack-item {
  display: block;
  margin: 0 0 10px 0;
  line-height: 1.5;
}
.ack-item input[type="checkbox"] {
  width: 13px;
  height: 13px;
  vertical-align: middle;
  margin: 0 6px 2px 0;
}
.sig-block {
  margin-top: 20px;
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 20px;
}
.sig-field .field-key {
  font-weight: bold;
  color: #0f3d4a;
}
.blank-wide {
  display: inline-block;
  width: 220px;
  border-bottom: 1px solid #1e293b;
  height: 1em;
  vertical-align: bottom;
}
.blank-date {
  display: inline-block;
  width: 140px;
  border-bottom: 1px solid #1e293b;
  height: 1em;
  vertical-align: bottom;
}
"""
    title = "Veridian Industries 2027 Annual Benefits Enrollment"
    intro = (
        "Complete this form to record your benefit elections for the 2027 plan year. "
        "Elections submitted during open enrollment take effect on January 1, 2027, and "
        "remain in force through December 31, 2027, unless a qualifying life event occurs."
    )

    employee_rows = [
        ("Employee Name", "Marcus Holloway", "Employee ID", "EMP-30942"),
        ("Department", "Product Operations", "Work Location", "Chicago Headquarters"),
        ("Hire Date", "March 12, 2021", "Pay Frequency", "Biweekly"),
        ("Work Email", "m.holloway@veridianind.com", "Phone Number", "(312) 555-0194"),
    ]

    plan_headers = ["Plan", "Employee only", "Employee + family", "Waive"]
    # (plan_name, selected_col_index_0_based_among_the_3_options)
    plan_rows = [
        ("Medical PPO Plan", 1),
        ("Dental Premier Plan", 1),
        ("Vision Care Plan", 0),
        ("Basic Life Insurance", 0),
        ("Short-Term Disability", 2),
    ]

    plan_note = (
        "Employer contributions cover eighty percent of Employee only premiums and seventy "
        "percent of Employee + family premiums for Medical, Dental, and Vision plans. "
        "Waiving coverage requires proof of alternative group coverage only for Medical plans."
    )

    dep_headers = ["Name", "Relationship", "Date of birth"]
    dep_rows = [
        ["Clara Holloway", "Spouse", "July 19, 1989"],
        ["Owen Holloway", "Child", "November 4, 2016"],
        ["Nora Holloway", "Child", "April 22, 2019"],
    ]

    acknowledgements = [
        (
            "I certify that the employee and dependent information provided on this form "
            "is accurate and complete to the best of my knowledge.",
            True,
        ),
        (
            "I authorize Veridian Industries to deduct my elected benefit contributions "
            "from payroll on a pre-tax basis where permitted by plan rules.",
            True,
        ),
    ]

    doc = DocumentBuilder("annual_benefits_enrollment", title, css)
    doc.raw('<div class="title-banner">')
    doc.add_heading(title, level=0)
    doc.raw("</div>")
    doc.add_paragraph(intro, css_class="intro")

    # Section 1: Employee Details (4 rows, label | value | label | value, no colons)
    doc.add_heading("Employee Details", level=1)
    emp_cells = []
    emp_lines = ['<table class="emp-table">', "  <tbody>"]
    for k1, v1, k2, v2 in employee_rows:
        emp_cells.append([k1, v1, k2, v2])
        doc.truth["fields"].append(
            {"key": k1, "value": v1, "kind": "text", "in_table": True}
        )
        doc.truth["fields"].append(
            {"key": k2, "value": v2, "kind": "text", "in_table": True}
        )
        emp_lines.append("    <tr>")
        emp_lines.append(f'      <td class="emp-label">{esc(k1)}</td>')
        emp_lines.append(f'      <td class="emp-val">{esc(v1)}</td>')
        emp_lines.append(f'      <td class="emp-label">{esc(k2)}</td>')
        emp_lines.append(f'      <td class="emp-val">{esc(v2)}</td>')
        emp_lines.append("    </tr>")
    emp_lines.extend(["  </tbody>", "</table>"])
    doc.record_table(caption=None, header_rows=0, cells=emp_cells, merges=[])
    doc.raw("\n".join(emp_lines))

    # Section 2: Plan Choices
    doc.add_heading("Plan Choices", level=1)
    doc.add_paragraph("Mark one coverage tier for each benefit plan listed below.")
    plan_cells = [list(plan_headers)]
    p_lines = ['<table class="plan-table">', "  <thead>", "    <tr>"]
    for idx, h in enumerate(plan_headers):
        cls = ' class="center"' if idx > 0 else ""
        p_lines.append(f"      <th{cls}>{esc(h)}</th>")
    p_lines.extend(["    </tr>", "  </thead>", "  <tbody>"])

    for plan_name, chosen_idx in plan_rows:
        plan_cells.append([plan_name, "", "", ""])
        p_lines.append("    <tr>")
        p_lines.append(f"      <td>{esc(plan_name)}</td>")
        for opt_idx in range(3):
            cb_html = doc.add_table_checkbox_html(checked=(opt_idx == chosen_idx))
            p_lines.append(f'      <td class="center">{cb_html}</td>')
        p_lines.append("    </tr>")
    p_lines.extend(["  </tbody>", "</table>"])
    doc.record_table(caption=None, header_rows=1, cells=plan_cells, merges=[])
    doc.raw("\n".join(p_lines))
    doc.add_paragraph(plan_note, css_class="note-box")

    # Page 2: Dependents, Acknowledgements, Signature and Date
    doc.raw('<div class="page-two">')
    doc.add_heading("Covered Dependents", level=1)
    dep_cells = [list(dep_headers)] + [list(r) for r in dep_rows]
    doc.record_table(caption=None, header_rows=1, cells=dep_cells, merges=[])

    d_lines = ['<table class="dep-table">', "  <thead>", "    <tr>"]
    for h in dep_headers:
        d_lines.append(f"      <th>{esc(h)}</th>")
    d_lines.extend(["    </tr>", "  </thead>", "  <tbody>"])
    for row in dep_rows:
        d_lines.append("    <tr>")
        for cell in row:
            d_lines.append(f"      <td>{esc(cell)}</td>")
        d_lines.append("    </tr>")
    d_lines.extend(["  </tbody>", "</table>"])
    doc.raw("\n".join(d_lines))

    doc.add_heading("Employee Acknowledgements", level=1)
    for sentence, is_checked in acknowledgements:
        cb_html = doc.add_checkbox_field_html(
            sentence, is_checked, label_class="ack-item", in_table=False
        )
        doc.raw(cb_html)

    doc.add_heading("Authorization", level=1)
    sig_html = doc.add_blank_field_html(
        "Employee Signature:", blank_class="blank-wide", in_table=False
    )
    date_html = doc.add_blank_field_html(
        "Date:", blank_class="blank-date", in_table=False
    )
    doc.raw(
        '<div class="sig-block">\n'
        f'  <div class="sig-field">{sig_html}</div>\n'
        f'  <div class="sig-field">{date_html}</div>\n'
        "</div>"
    )
    doc.raw("</div>")
    return doc


def build_inventory_reorder_report():
    css = """
@page {
  size: letter;
  margin: 0.65in 0.65in 0.75in 0.65in;
  @bottom-right {
    content: "Page " counter(page) " of " counter(pages);
    font-family: Helvetica, sans-serif;
    font-size: 9pt;
    color: #4b5563;
  }
}
body {
  font-family: Helvetica, sans-serif;
  font-size: 9.5pt;
  line-height: 1.38;
  color: #111827;
  margin: 0;
}
h1 {
  font-size: 16pt;
  font-weight: bold;
  color: #111827;
  border-bottom: 2px solid #111827;
  padding-bottom: 6px;
  margin: 0 0 10px 0;
}
.summary {
  margin: 0 0 14px 0;
  color: #374151;
}
table.inv-table {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 14px;
}
table.inv-table thead {
  display: table-header-group;
}
table.inv-table tr {
  break-inside: avoid;
  page-break-inside: avoid;
}
table.inv-table th {
  text-align: left;
  font-weight: bold;
  padding: 7px 8px;
  border-top: 1.5px solid #111827;
  border-bottom: 1.5px solid #111827;
  background-color: #f3f4f6;
}
table.inv-table td {
  padding: 6.5px 8px;
  border-bottom: 1px solid #d1d5db;
}
table.inv-table th.num,
table.inv-table td.num {
  text-align: right;
  white-space: nowrap;
}
table.inv-table td.sku {
  white-space: nowrap;
}
.note {
  margin: 10px 0 0 0;
  color: #374151;
}
"""
    title = "Midwest Distribution Center Inventory Reorder Report"
    headers = ["SKU", "Item", "On hand", "Reorder point", "Order qty"]

    # 34 SKUs with realistic warehouse stock numbers (on_hand < reorder_point)
    inventory_items = [
        ("EL-1004", "LED High-Bay Fixture 150W", 6, 15, 20),
        ("EL-1019", "Heavy-Duty Extension Cord 50ft", 11, 25, 30),
        ("EL-1042", "Industrial Surge Protector 8-Outlet", 8, 20, 24),
        ("EL-1088", "Replacement Ballast 277V Dual", 4, 12, 16),
        ("PK-2011", "Corrugated Shipping Box 18x14x12", 140, 300, 400),
        ("PK-2025", "Corrugated Shipping Box 24x18x18", 95, 250, 300),
        ("PK-2038", "Clear Acrylic Packing Tape 2in", 36, 96, 120),
        ("PK-2054", "Stretch Pallet Wrap 80-Gauge", 14, 40, 48),
        ("PK-2077", "Kraft Void-Fill Paper Roll 30in", 7, 18, 24),
        ("PK-2093", "Thermal Shipping Labels 4x6 (Roll)", 22, 60, 80),
        ("PK-2110", "Poly Mailer Padded 12x15", 180, 400, 500),
        ("PK-2126", "Corner Board Pallet Protector 48in", 64, 150, 200),
        ("SF-3005", "Nitrile Coated Work Gloves (Large)", 28, 75, 100),
        ("SF-3018", "High-Visibility Safety Vest Class 2", 9, 24, 30),
        ("SF-3031", "Anti-Fog Safety Glasses Clear", 19, 50, 60),
        ("SF-3049", "Foam Earplug Dispenser Refill", 5, 16, 20),
        ("SF-3062", "Steel-Toe Overshoe Guard Medium", 3, 10, 12),
        ("SF-3074", "Universal Spill Absorbent Pads", 12, 30, 40),
        ("SF-3090", "First Aid Cabinet Refill Kit", 2, 8, 10),
        ("MH-4012", "Pallet Jack Polyurethane Wheel", 4, 12, 16),
        ("MH-4027", "Retractable Utility Knife Metal", 15, 40, 50),
        ("MH-4039", "Replacement Utility Blades (100pk)", 8, 25, 30),
        ("MH-4055", "Ratchet Cargo Strap 2in x 27ft", 10, 28, 36),
        ("MH-4068", "Aluminum Dock Plate Edge Pin", 6, 16, 20),
        ("MH-4083", "Magnetic Warehouse Aisle Sign", 14, 35, 40),
        ("MH-4099", "Steel Shelving Clip Pack (24ct)", 11, 30, 36),
        ("JN-5014", "Industrial Floor Degreaser 1-Gal", 9, 24, 32),
        ("JN-5028", "Heavy-Duty Push Broom 24in", 4, 12, 12),
        ("JN-5041", "Microfiber Cleaning Cloth (50pk)", 13, 30, 40),
        ("JN-5056", "Trash Liner 55-Gallon Black (100ct)", 7, 20, 25),
        ("OF-6010", "Barcode Scanner Battery Pack", 5, 15, 20),
        ("OF-6024", "Laser Printer Toner Cartridge Black", 3, 10, 12),
        ("OF-6037", "Clipboard Storage Case Aluminum", 6, 18, 24),
        ("OF-6052", "Permanent Black Marker (12pk)", 16, 40, 48),
    ]

    total_skus = len(inventory_items)
    total_order_units = sum(item[4] for item in inventory_items)
    summary = (
        f"This report lists {total_skus} active warehouse SKUs that fell below their "
        f"established reorder points during the October 2026 cycle count. Approved "
        f"replenishment quantities total {total_order_units:,} units across electrical, "
        f"packaging, safety, material handling, janitorial, and office supply categories."
    )
    note_text = (
        "Note: All replenishment orders listed above are scheduled for automated vendor "
        "release at 14:00 Central Time. Shift supervisors must verify physical bin counts "
        "for any SKU showing fewer than five units on hand prior to final purchase approval."
    )

    doc = DocumentBuilder("inventory_reorder_report", title, css)
    doc.add_heading(title, level=0)
    doc.add_paragraph(summary, css_class="summary")

    table_cells = [list(headers)]
    t_lines = ['<table class="inv-table">', "  <thead>", "    <tr>"]
    for idx, h in enumerate(headers):
        cls = ' class="num"' if idx >= 2 else ""
        t_lines.append(f"      <th{cls}>{esc(h)}</th>")
    t_lines.extend(["    </tr>", "  </thead>", "  <tbody>"])

    for sku, item_name, on_hand, reorder_pt, order_qty in inventory_items:
        row_vals = [sku, item_name, str(on_hand), str(reorder_pt), str(order_qty)]
        table_cells.append(row_vals)
        t_lines.append("    <tr>")
        t_lines.append(f'      <td class="sku">{esc(sku)}</td>')
        t_lines.append(f"      <td>{esc(item_name)}</td>")
        t_lines.append(f'      <td class="num">{esc(str(on_hand))}</td>')
        t_lines.append(f'      <td class="num">{esc(str(reorder_pt))}</td>')
        t_lines.append(f'      <td class="num">{esc(str(order_qty))}</td>')
        t_lines.append("    </tr>")

    t_lines.extend(["  </tbody>", "</table>"])
    doc.record_table(caption=None, header_rows=1, cells=table_cells, merges=[])
    doc.raw("\n".join(t_lines))

    doc.add_paragraph(note_text, css_class="note")
    return doc


def build_training_feedback_form():
    css = """
@page {
  size: A4;
  margin: 16mm 18mm 16mm 18mm;
}
body {
  font-family: "Times New Roman", serif;
  font-size: 10.5pt;
  line-height: 1.38;
  color: #1f1a1c;
  margin: 0;
}
h1 {
  font-size: 18pt;
  font-weight: bold;
  color: #5b2333;
  border-bottom: 2px solid #5b2333;
  padding-bottom: 5px;
  margin: 0 0 12px 0;
}
.course-details {
  background-color: #faf6f7;
  border: 1px solid #d9c5cb;
  padding: 9px 12px;
  margin-bottom: 14px;
}
.detail-line {
  margin: 0 0 4px 0;
}
.detail-line .field-key {
  font-weight: bold;
  color: #5b2333;
}
h2 {
  font-size: 12pt;
  font-weight: bold;
  color: #5b2333;
  margin: 14px 0 6px 0;
}
.scale-note {
  font-style: italic;
  color: #4a3f43;
  margin: 0 0 6px 0;
}
table.rating-table {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 14px;
}
table.rating-table th,
table.rating-table td {
  border: 1px solid #b59aa2;
  padding: 6px 8px;
}
table.rating-table th {
  background-color: #5b2333;
  color: #ffffff;
  font-weight: bold;
  text-align: left;
}
table.rating-table th.num,
table.rating-table td.num {
  text-align: center;
  width: 7%;
}
table.rating-table input[type="checkbox"] {
  width: 13px;
  height: 13px;
  vertical-align: middle;
  margin: 0;
}
.recommend-row {
  display: flex;
  align-items: center;
  gap: 18px;
  padding: 8px 10px;
  border: 1px solid #d9c5cb;
  background-color: #faf6f7;
  margin-bottom: 12px;
}
.question-text {
  font-weight: bold;
  color: #3d1822;
}
.cb-inline {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.cb-inline input[type="checkbox"] {
  width: 13px;
  height: 13px;
  margin: 0;
}
.topics-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 7px 14px;
  margin-bottom: 12px;
}
.cb-topic {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}
.cb-topic input[type="checkbox"] {
  width: 13px;
  height: 13px;
  margin: 0;
}
.comments-text {
  border-left: 3px solid #5b2333;
  padding: 4px 0 4px 10px;
  margin: 0 0 16px 0;
  color: #2c2427;
}
.optional-name {
  margin-top: 12px;
}
.optional-name .field-key {
  font-weight: bold;
  color: #3d1822;
}
.blank {
  display: inline-block;
  width: 220px;
  border-bottom: 1px solid #1f1a1c;
  height: 1em;
  vertical-align: bottom;
}
"""
    title = "Professional Development Training Feedback Form"

    course_details = [
        ("Course Title:", "Applied Project Risk Management"),
        ("Instructor:", "Rebecca Lindqvist"),
        ("Session Date:", "November 18, 2026"),
        ("Location:", "Meridian Conference Center, Room 4B"),
    ]

    rating_headers = ["Statement", "1", "2", "3", "4", "5"]
    # (statement, chosen_rating_1_to_5)
    rating_rows = [
        ("The course objectives were clearly communicated at the start.", 5),
        ("The instructional materials were well organized and relevant.", 4),
        ("The instructor answered participant questions effectively.", 5),
        ("Practical exercises reinforced the key concepts covered.", 4),
        ("The pacing allowed enough time for group discussion.", 3),
        ("I can apply these methods directly in my daily work.", 5),
    ]

    recommend_question = "Would you recommend this course?"
    recommend_options = [
        ("Yes", True),
        ("No", False),
    ]

    topics = [
        ("Budget Forecasting", True),
        ("Agile Scheduling", False),
        ("Vendor Negotiation", True),
        ("Stakeholder Communication", False),
        ("Quality Assurance", False),
        ("Compliance Auditing", True),
        ("Data Visualization", False),
        ("Change Management", False),
        ("Resource Allocation", False),
    ]

    comments_para = (
        "The tabletop risk-register walkthrough in the afternoon session was especially "
        "useful for comparing mitigation thresholds across departments. Adding ten extra "
        "minutes to the final case debrief would let teams share lessons from their own "
        "active schedules."
    )

    doc = DocumentBuilder("training_feedback_form", title, css)
    doc.add_heading(title, level=0)

    doc.raw('<div class="course-details">')
    for k, v in course_details:
        f_html = doc.add_text_field_html(k, v, in_table=False)
        doc.raw(f'  <p class="detail-line">{f_html}</p>')
    doc.raw("</div>")

    doc.add_heading("Course Evaluation", level=1)
    doc.add_paragraph(
        "Rate each statement from 1 (Strongly disagree) to 5 (Strongly agree).",
        css_class="scale-note",
    )

    rating_cells = [list(rating_headers)]
    r_lines = ['<table class="rating-table">', "  <thead>", "    <tr>"]
    for idx, h in enumerate(rating_headers):
        cls = ' class="num"' if idx > 0 else ""
        r_lines.append(f"      <th{cls}>{esc(h)}</th>")
    r_lines.extend(["    </tr>", "  </thead>", "  <tbody>"])

    for statement, rating_val in rating_rows:
        rating_cells.append([statement, "", "", "", "", ""])
        r_lines.append("    <tr>")
        r_lines.append(f"      <td>{esc(statement)}</td>")
        for score in range(1, 6):
            cb_html = doc.add_table_checkbox_html(checked=(score == rating_val))
            r_lines.append(f'      <td class="num">{cb_html}</td>')
        r_lines.append("    </tr>")
    r_lines.extend(["  </tbody>", "</table>"])
    doc.record_table(caption=None, header_rows=1, cells=rating_cells, merges=[])
    doc.raw("\n".join(r_lines))

    rec_cbs = [
        doc.add_checkbox_field_html(label, checked, label_class="cb-inline", in_table=False)
        for label, checked in recommend_options
    ]
    doc.raw(
        '<div class="recommend-row">\n'
        f'  <span class="question-text">{esc(recommend_question)}</span>\n'
        "  " + "\n  ".join(rec_cbs) + "\n"
        "</div>"
    )

    doc.add_heading("Topics of Interest", level=1)
    topic_cbs = [
        doc.add_checkbox_field_html(label, checked, label_class="cb-topic", in_table=False)
        for label, checked in topics
    ]
    doc.raw('<div class="topics-grid">\n  ' + "\n  ".join(topic_cbs) + "\n</div>")

    doc.add_heading("Comments", level=1)
    doc.add_paragraph(comments_para, css_class="comments-text")

    blank_html = doc.add_blank_field_html(
        "Name (optional):", blank_class="blank", in_table=False
    )
    doc.raw(f'<p class="optional-name">{blank_html}</p>')
    return doc


def main():
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_holdout_f.py OUTPUT_DIR\n")
        sys.exit(1)

    out_dir = pathlib.Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        build_company_newsletter,
        build_service_work_order,
        build_annual_benefits_enrollment,
        build_inventory_reorder_report,
        build_training_feedback_form,
    ]
    for builder in builders:
        doc = builder()
        doc.write(out_dir)


if __name__ == "__main__":
    main()
