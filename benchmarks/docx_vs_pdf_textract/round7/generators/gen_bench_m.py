#!/usr/bin/env python3
"""Generate deterministic HTML test documents and matching ground-truth JSON."""

import html
import json
from pathlib import Path
import sys

_UNSET = object()


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def collapse_ws(text: str) -> str:
    return " ".join(text.split())


def fmt_money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"


def to_lower_roman(n: int) -> str:
    pairs = [
        (1000, "m"),
        (900, "cm"),
        (500, "d"),
        (400, "cd"),
        (100, "c"),
        (90, "xc"),
        (50, "l"),
        (40, "xl"),
        (10, "x"),
        (9, "ix"),
        (5, "v"),
        (4, "iv"),
        (1, "i"),
    ]
    out = []
    rem = n
    for val, sym in pairs:
        while rem >= val:
            out.append(sym)
            rem -= val
    return "".join(out)


class DocBuilder:
    """Builds HTML body fragments and ground-truth structures from the same data."""

    def __init__(self, name: str, title: str, css: str) -> None:
        self.name = name
        self.title = collapse_ws(title)
        self.css = css
        self.parts: list[str] = []
        self.headings: list[dict] = []
        self.list_items: list[dict] = []
        self.tables: list[dict] = []
        self.checkboxes: list[dict] = []

    def raw(self, fragment: str) -> None:
        self.parts.append(fragment)

    def heading(self, level: int, text: str, css_class: str = "") -> None:
        if level not in (0, 1, 2):
            raise ValueError("Heading level must be 0 (h1), 1 (h2), or 2 (h3).")
        clean = collapse_ws(text)
        tag = f"h{level + 1}"
        cls_attr = f' class="{esc(css_class)}"' if css_class else ""
        self.headings.append({"text": clean, "level": level})
        self.parts.append(f"<{tag}{cls_attr}>{esc(clean)}</{tag}>")

    def paragraph(self, text: str, css_class: str = "") -> None:
        clean = collapse_ws(text)
        cls_attr = f' class="{esc(css_class)}"' if css_class else ""
        self.parts.append(f"<p{cls_attr}>{esc(clean)}</p>")

    def list_block(
        self,
        items: list[str],
        ordered: bool = False,
        style: str = "decimal",
        css_class: str = "",
    ) -> None:
        tag = "ol" if ordered else "ul"
        classes = []
        if css_class:
            classes.append(css_class)
        if ordered and style != "decimal":
            classes.append(f"list-{style}")
        cls_attr = f' class="{esc(" ".join(classes))}"' if classes else ""
        lines = [f"<{tag}{cls_attr}>"]
        for idx, item in enumerate(items, start=1):
            clean = collapse_ws(item)
            if not ordered:
                label = None
            elif style == "lower-roman":
                label = f"{to_lower_roman(idx)}."
            elif style == "lower-alpha":
                label = f"{chr(ord('a') + idx - 1)}."
            else:
                label = f"{idx}."
            self.list_items.append({"text": clean, "label": label})
            lines.append(f"  <li>{esc(clean)}</li>")
        lines.append(f"</{tag}>")
        self.parts.append("\n".join(lines))

    def definition_list(self, pairs: list[tuple[str, str]], css_class: str = "") -> None:
        cls_attr = f' class="{esc(css_class)}"' if css_class else ""
        lines = [f"<dl{cls_attr}>"]
        for term, definition in pairs:
            lines.append(f"  <dt>{esc(collapse_ws(term))}</dt>")
            lines.append(f"  <dd>{esc(collapse_ws(definition))}</dd>")
        lines.append("</dl>")
        self.parts.append("\n".join(lines))

    def _cell_truth_text(self, cell: dict) -> str:
        if "lines" in cell:
            pieces = [collapse_ws(seg_text) for seg_text, _ in cell["lines"]]
            return collapse_ws(" ".join(p for p in pieces if p))
        return collapse_ws(cell.get("text", ""))

    def _render_cell_html(self, cell: dict, default_tag: str) -> str:
        tag = "th" if cell.get("is_header", default_tag == "th") else "td"
        attrs = []
        cs = cell.get("colspan", 1)
        rs = cell.get("rowspan", 1)
        if cs > 1:
            attrs.append(f'colspan="{cs}"')
        if rs > 1:
            attrs.append(f'rowspan="{rs}"')
        if cell.get("css_class"):
            attrs.append(f'class="{esc(cell["css_class"])}"')
        attr_str = (" " + " ".join(attrs)) if attrs else ""

        inner_parts = []
        cb = cell.get("checkbox")
        if cb is not None:
            checked = bool(cb["checked"])
            kind = cb["kind"]
            self.checkboxes.append(
                {"checked": checked, "in_table": True, "kind": kind}
            )
            if kind == "input":
                chk_attr = " checked" if checked else ""
                inner_parts.append(f'<input type="checkbox"{chk_attr}>')
            else:
                inner_parts.append("☒" if checked else "☐")

        if "lines" in cell:
            line_html = []
            for seg_text, seg_cls in cell["lines"]:
                c_attr = f' class="{esc(seg_cls)}"' if seg_cls else ""
                line_html.append(f"<div{c_attr}>{esc(collapse_ws(seg_text))}</div>")
            inner_parts.append(" ".join(line_html))
        elif cell.get("text"):
            inner_parts.append(esc(collapse_ws(cell["text"])))

        return f"<{tag}{attr_str}>{' '.join(inner_parts)}</{tag}>"

    def table(
        self,
        thead_rows: list[list[dict]],
        tbody_rows: list[list[dict]],
        tfoot_rows: list[list[dict]] | None = None,
        caption: str | None = None,
        css_class: str = "",
        wrapper_class: str = "",
    ) -> None:
        tfoot_rows = tfoot_rows or []
        all_rows = thead_rows + tbody_rows + tfoot_rows

        grid: list[list] = []
        merges: list[list[int]] = []
        for r_idx, row in enumerate(all_rows):
            while len(grid) <= r_idx:
                grid.append([])
            c_idx = 0
            for cell in row:
                while c_idx < len(grid[r_idx]) and grid[r_idx][c_idx] is not _UNSET:
                    c_idx += 1
                rs = cell.get("rowspan", 1)
                cs = cell.get("colspan", 1)
                text = self._cell_truth_text(cell)
                if rs > 1 or cs > 1:
                    merges.append([r_idx, c_idx, rs, cs])
                for dr in range(rs):
                    rr = r_idx + dr
                    while len(grid) <= rr:
                        grid.append([])
                    while len(grid[rr]) < c_idx + cs:
                        grid[rr].append(_UNSET)
                    for dc in range(cs):
                        cc = c_idx + dc
                        grid[rr][cc] = text if (dr == 0 and dc == 0) else None
                c_idx += cs

        max_cols = max((len(r) for r in grid), default=0)
        for row in grid:
            while len(row) < max_cols:
                row.append("")
            for i, val in enumerate(row):
                if val is _UNSET:
                    row[i] = ""

        clean_caption = collapse_ws(caption) if caption is not None else None
        self.tables.append(
            {
                "caption": clean_caption,
                "header_rows": len(thead_rows),
                "cells": grid,
                "merges": merges,
            }
        )

        cls_attr = f' class="{esc(css_class)}"' if css_class else ""
        html_lines = []
        if wrapper_class:
            html_lines.append(f'<div class="{esc(wrapper_class)}">')
        html_lines.append(f"<table{cls_attr}>")
        if clean_caption is not None:
            html_lines.append(f"  <caption>{esc(clean_caption)}</caption>")

        def emit_section(sec_tag: str, rows: list[list[dict]], def_cell_tag: str) -> None:
            if not rows:
                return
            html_lines.append(f"  <{sec_tag}>")
            for row in rows:
                row_cls = ""
                if row and row[0].get("row_class"):
                    row_cls = f' class="{esc(row[0]["row_class"])}"'
                cells_html = "".join(
                    self._render_cell_html(c, def_cell_tag) for c in row
                )
                html_lines.append(f"    <tr{row_cls}>{cells_html}</tr>")
            html_lines.append(f"  </{sec_tag}>")

        emit_section("thead", thead_rows, "th")
        emit_section("tbody", tbody_rows, "td")
        emit_section("tfoot", tfoot_rows, "td")
        html_lines.append("</table>")
        if wrapper_class:
            html_lines.append("</div>")
        self.parts.append("\n".join(html_lines))

    def render_html(self) -> str:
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

    def build_truth(self) -> dict:
        return {
            "document": f"{self.name}.pdf",
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
        }


def build_fleet_dashboard() -> DocBuilder:
    css = """
@page {
  size: A4 landscape;
  margin: 13mm 15mm;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  color: #1f2937;
  margin: 0;
  line-height: 1.35;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 17pt;
  margin: 0 0 3px 0;
  color: #0f2942;
}
.subtitle {
  margin: 0 0 12px 0;
  font-size: 9pt;
  color: #4b5563;
}
h2 {
  font-size: 11.5pt;
  margin: 14px 0 6px 0;
  color: #0f2942;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
  margin-bottom: 10px;
}
.kpi-card {
  border: 1px solid #cbd5e1;
  border-left: 4px solid #1d4ed8;
  background-color: #f8fafc;
  padding: 9px 12px;
  break-inside: avoid;
}
.kpi-label {
  font-size: 8.5pt;
  color: #475569;
  margin-bottom: 3px;
}
.kpi-value {
  font-size: 15pt;
  font-weight: bold;
  color: #0f172a;
}
table.fleet-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 9pt;
}
table.fleet-table th,
table.fleet-table td {
  border: 1px solid #94a3b8;
  padding: 5px 8px;
  text-align: left;
}
table.fleet-table thead {
  display: table-header-group;
  break-inside: avoid;
}
table.fleet-table tfoot {
  display: table-row-group;
}
table.fleet-table tr {
  break-inside: avoid;
}
table.fleet-table thead th {
  background-color: #0f2942;
  color: #ffffff;
  font-weight: bold;
}
table.fleet-table tbody tr:nth-child(even) {
  background-color: #f8fafc;
}
table.fleet-table tfoot td {
  background-color: #e2e8f0;
  font-weight: bold;
}
.num {
  text-align: right;
}
.foot-note {
  margin-top: 8px;
  font-size: 8.5pt;
  color: #4b5563;
}
"""
    vehicles = [
        ("VH-101 Ford Transit 350", "Marcus Bell", 42600, 84, "2026-04-06"),
        ("VH-102 Mercedes Sprinter 2500", "Hannah Ortiz", 58200, 92, "2026-04-11"),
        ("VH-103 RAM ProMaster 2500", "Devon Brooks", 31800, 78, "2026-05-04"),
        ("VH-104 Isuzu NPR-HD Box", "Priya Subramanian", 67400, 106, "2026-04-09"),
        ("VH-105 Ford Transit 350", "Trevor Kowalski", 49500, 89, "2026-05-15"),
        ("VH-106 Hino 268 Regional", "Angela Morales", 73200, 114, "2026-04-03"),
        ("VH-107 Chevrolet Express 3500", "Samuel Boateng", 38400, 81, "2026-05-22"),
        ("VH-108 Mercedes Sprinter 3500", "Rachel Lin", 54600, 95, "2026-04-19"),
        ("VH-109 Isuzu NRR Refrigerated", "Carlos Mendoza", 61800, 102, "2026-05-08"),
        ("VH-110 Ford E-Transit Cargo", "Natalie Foster", 45000, 86, "2026-06-02"),
        ("VH-111 Freightliner M2 106", "Gregory Hayes", 82500, 121, "2026-04-01"),
        ("VH-112 RAM ProMaster 3500", "Keiko Takahashi", 51400, 92, "2026-05-19"),
    ]

    total_vehicles = len(vehicles)
    total_odo = sum(v[2] for v in vehicles)
    avg_odo = total_odo // total_vehicles
    avg_fuel_tenths = sum(v[3] for v in vehicles) // total_vehicles
    min_fuel_tenths = min(v[3] for v in vehicles)
    april_due = sum(1 for v in vehicles if v[4].startswith("2026-04-"))
    earliest_service = min(v[4] for v in vehicles)

    kpis = [
        ("Active Fleet Units", f"{total_vehicles} vehicles"),
        ("Combined Fleet Odometer", f"{total_odo:,} km"),
        ("Average Vehicle Odometer", f"{avg_odo:,} km"),
        ("Average Fuel Consumption", f"{avg_fuel_tenths / 10:.1f} L/100km"),
        ("Best Unit Fuel Economy", f"{min_fuel_tenths / 10:.1f} L/100km"),
        ("Services Scheduled in April 2026", f"{april_due} vehicles"),
    ]

    doc = DocBuilder(
        name="fleet_dashboard",
        title="Northstar Logistics - Q1 2026 Fleet Operations Dashboard",
        css=css,
    )
    doc.heading(0, "Northstar Logistics - Q1 2026 Fleet Operations Dashboard")
    doc.paragraph(
        "Depot: Pacific Northwest Regional Hub | Reporting Period: January 1, 2026 to March 31, 2026 | Prepared by Fleet Operations",
        css_class="subtitle",
    )

    card_html = ['<div class="kpi-grid">']
    for label, value in kpis:
        card_html.append(
            '  <div class="kpi-card">'
            f'<div class="kpi-label">{esc(label)}</div>'
            f'<div class="kpi-value">{esc(value)}</div>'
            "</div>"
        )
    card_html.append("</div>")
    doc.raw("\n".join(card_html))

    doc.heading(1, "Active Vehicle Utilization and Preventive Maintenance Schedule")

    thead = [
        [
            {"text": "Vehicle"},
            {"text": "Driver"},
            {"text": "Odometer km", "css_class": "num"},
            {"text": "Fuel L/100km", "css_class": "num"},
            {"text": "Next service"},
        ]
    ]
    tbody = []
    for vehicle, driver, odo, fuel_tenths, next_svc in vehicles:
        tbody.append(
            [
                {"text": vehicle},
                {"text": driver},
                {"text": f"{odo:,}", "css_class": "num"},
                {"text": f"{fuel_tenths / 10:.1f}", "css_class": "num"},
                {"text": next_svc},
            ]
        )
    tfoot = [
        [
            {"text": "Fleet average", "colspan": 2},
            {"text": f"{avg_odo:,}", "css_class": "num"},
            {"text": f"{avg_fuel_tenths / 10:.1f}", "css_class": "num"},
            {"text": ""},
        ]
    ]
    doc.table(thead, tbody, tfoot_rows=tfoot, css_class="fleet-table")
    doc.paragraph(
        f"Earliest upcoming preventive maintenance appointment: {earliest_service}. "
        "Fuel averages are calculated across all twelve active delivery units on verified depot fuel card logs.",
        css_class="foot-note",
    )
    return doc


def build_employee_handbook_excerpt() -> DocBuilder:
    css = """
@page {
  size: Letter;
  margin: 18mm 20mm;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 10.5pt;
  color: #1f2937;
  margin: 0;
  line-height: 1.48;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 18pt;
  color: #1e3a5f;
  margin: 0 0 6px 0;
  padding-bottom: 6px;
  border-bottom: 2px solid #1e3a5f;
}
.meta {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9pt;
  color: #4b5563;
  margin: 0 0 14px 0;
}
h2 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 13pt;
  color: #1e3a5f;
  margin: 18px 0 8px 0;
  break-after: avoid;
}
h3 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 11pt;
  color: #334155;
  margin: 14px 0 6px 0;
  break-after: avoid;
}
p {
  margin: 0 0 10px 0;
}
dl.glossary {
  margin: 8px 0 14px 0;
}
dl.glossary dt {
  font-weight: bold;
  color: #0f172a;
  margin-top: 8px;
}
dl.glossary dd {
  margin: 2px 0 6px 26px;
  color: #374151;
}
table.holiday-table {
  width: 100%;
  border-collapse: collapse;
  margin: 10px 0 14px 0;
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
}
table.holiday-table caption {
  caption-side: top;
  text-align: left;
  font-weight: bold;
  color: #1e3a5f;
  margin-bottom: 6px;
}
table.holiday-table th,
table.holiday-table td {
  border: 1px solid #9ca3af;
  padding: 6px 9px;
  text-align: left;
}
table.holiday-table thead {
  display: table-header-group;
  break-inside: avoid;
}
table.holiday-table tfoot {
  display: table-row-group;
}
table.holiday-table tr {
  break-inside: avoid;
}
table.holiday-table thead th {
  background-color: #e6eef7;
  color: #1e3a5f;
}
table.holiday-table tfoot td {
  background-color: #f3f4f6;
  font-weight: bold;
}
.num {
  text-align: right;
}
ol.list-lower-roman {
  list-style-type: lower-roman;
  margin: 8px 0 12px 26px;
  padding-left: 8px;
}
ol.list-lower-roman li {
  margin-bottom: 6px;
}
"""
    glossary_items = [
        (
            "Core Collaboration Hours",
            "The daily window from 10:00 AM to 3:00 PM local office time during which all full-time staff are expected to be reachable for synchronous meetings and team reviews.",
        ),
        (
            "Exempt Employee",
            "A salaried team member whose role meets statutory administrative, executive, or professional criteria and who is compensated on a fixed annual salary basis.",
        ),
        (
            "Floating Holiday",
            "One paid day off per calendar year that an employee may schedule on any business day to observe a personal, cultural, or religious occasion not listed in the standard schedule.",
        ),
        (
            "Non-Exempt Employee",
            "An hourly team member who records all hours worked in the timekeeping portal and receives overtime pay for authorized hours exceeding 40 in a standard workweek.",
        ),
        (
            "On-Call Stipend",
            "A flat weekly allowance paid to engineering and infrastructure staff assigned to after-hours incident response rotations, separate from regular base compensation.",
        ),
        (
            "Probationary Period",
            "The initial 90 calendar days of employment used to evaluate role alignment, complete mandatory compliance training, and confirm long-term performance expectations.",
        ),
        (
            "Remote Work Agreement",
            "A written schedule approved by a department director defining primary work location, equipment security standards, and quarterly in-person collaboration dates.",
        ),
        (
            "Sabbatical Leave",
            "Four consecutive weeks of paid renewal leave granted upon completion of five full years of continuous service, scheduled with at least 90 days of advance notice.",
        ),
    ]

    holidays = [
        ("New Year's Day", "January 1, 2026", "Thursday", 8),
        ("Martin Luther King Jr. Day", "January 19, 2026", "Monday", 8),
        ("Presidents' Day", "February 16, 2026", "Monday", 8),
        ("Memorial Day", "May 25, 2026", "Monday", 8),
        ("Juneteenth National Independence Day", "June 19, 2026", "Friday", 8),
        ("Independence Day (Observed)", "July 3, 2026", "Friday", 8),
        ("Labor Day", "September 7, 2026", "Monday", 8),
        ("Thanksgiving Day", "November 26, 2026", "Thursday", 8),
        ("Day After Thanksgiving", "November 27, 2026", "Friday", 8),
        ("Christmas Day", "December 25, 2026", "Friday", 8),
    ]
    total_hours = sum(h[3] for h in holidays)

    leave_steps = [
        "Verify your current accrued paid time off balance and team blackout calendar in the HR self-service portal before selecting dates.",
        "Confirm coverage for recurring meetings, client deliverables, and on-call duties with at least one designated peer backup.",
        "Submit a formal leave request at least ten business days in advance for absences lasting three or more consecutive working days.",
        "Obtain written approval from your direct manager through the HR portal prior to booking non-refundable personal travel.",
        "Publish an out-of-office calendar block and automated email reply listing your return date and primary escalation contact.",
        "Reconcile actual hours taken on your final timesheet for the pay period within two business days of returning to work.",
    ]

    doc = DocBuilder(
        name="employee_handbook_excerpt",
        title="Meridian Systems Employee Handbook: Leave and Workplace Policies",
        css=css,
    )
    doc.heading(0, "Meridian Systems Employee Handbook: Leave and Workplace Policies")
    doc.paragraph(
        "Document Reference: HR-POL-2026-04 | Effective Date: January 1, 2026 | Applies to Full-Time and Regular Part-Time Staff",
        css_class="meta",
    )
    doc.paragraph(
        "This handbook excerpt outlines standard workplace terminology, the observed paid holiday schedule for calendar year 2026, "
        "and the mandatory workflow for requesting scheduled paid time off. Questions regarding regional statutory leave entitlements "
        "should be directed to People Operations."
    )

    doc.heading(1, "1. Workplace Terms and Definitions")
    doc.paragraph(
        "The following definitions govern how employment classifications, schedules, and special leave benefits are interpreted across company policies."
    )
    doc.definition_list(glossary_items, css_class="glossary")

    doc.heading(1, "2. Paid Company Holidays")
    doc.heading(2, "2.1 Observed Schedule for 2026")
    doc.paragraph(
        "Meridian Systems observes ten paid company holidays each year. When a fixed-date holiday falls on a Saturday, "
        "the preceding Friday is observed; when it falls on a Sunday, the following Monday is observed."
    )

    thead = [
        [
            {"text": "Holiday"},
            {"text": "Observed Date"},
            {"text": "Day of Week"},
            {"text": "Paid Hours", "css_class": "num"},
        ]
    ]
    tbody = [
        [
            {"text": name},
            {"text": date_str},
            {"text": weekday},
            {"text": str(hours), "css_class": "num"},
        ]
        for name, date_str, weekday, hours in holidays
    ]
    tfoot = [
        [
            {"text": "Total Paid Holiday Hours", "colspan": 3},
            {"text": str(total_hours), "css_class": "num"},
        ]
    ]
    doc.table(
        thead,
        tbody,
        tfoot_rows=tfoot,
        caption="Table 1: 2026 Paid Company Holidays (United States Operations)",
        css_class="holiday-table",
    )

    doc.heading(2, "2.2 Holiday Pay Eligibility and Coverage")
    doc.paragraph(
        f"Regular full-time employees receive {total_hours} paid holiday hours across the ten observed dates listed above, "
        "plus one additional floating holiday of 8 hours. Regular part-time employees scheduled for at least 20 hours per week "
        "receive pro-rated holiday pay proportional to their standard weekly schedule."
    )
    doc.paragraph(
        "Non-exempt employees who are specifically authorized by a department manager to support critical customer operations "
        "on an observed company holiday receive holiday pay plus one and one-half times their regular hourly rate for hours worked."
    )

    doc.heading(1, "3. Leave Request and Approval Procedure")
    doc.paragraph(
        "To ensure equitable staffing and uninterrupted service levels, all planned vacation and floating holiday requests "
        "must follow the six-step procedure below:"
    )
    doc.list_block(leave_steps, ordered=True, style="lower-roman")

    doc.heading(2, "3.1 Carryover and Year-End Balance Policy")
    doc.paragraph(
        "Unused accrued paid time off up to 40 hours carries over automatically into the following calendar year on January 1. "
        "Floating holidays do not roll over and must be used by December 31 of the year granted. Employees are encouraged to "
        "review remaining balances with their managers at the start of the fourth quarter."
    )
    return doc


def build_order_confirmation() -> DocBuilder:
    css = """
@page {
  size: A4;
  margin: 15mm 18mm;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  color: #1f2937;
  margin: 0;
  line-height: 1.4;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.letterhead {
  border-bottom: 2px solid #0f2942;
  padding-bottom: 10px;
  margin-bottom: 14px;
}
.seller-name {
  font-size: 14pt;
  font-weight: bold;
  color: #0f2942;
}
.seller-details {
  font-size: 9pt;
  color: #4b5563;
  margin-top: 2px;
}
h1 {
  font-size: 16pt;
  color: #111827;
  margin: 0 0 8px 0;
}
.order-meta {
  display: flex;
  justify-content: space-between;
  background-color: #f3f4f6;
  border: 1px solid #d1d5db;
  padding: 8px 12px;
  margin-bottom: 16px;
  font-size: 9pt;
}
.meta-label {
  font-weight: bold;
  color: #374151;
}
.address-row {
  display: flex;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 18px;
}
.address-box {
  flex: 1;
  border: 1px solid #d1d5db;
  padding: 10px 12px;
  background-color: #fafafa;
}
.address-box h3 {
  font-size: 10.5pt;
  color: #0f2942;
  margin: 0 0 6px 0;
  padding-bottom: 4px;
  border-bottom: 1px solid #e5e7eb;
}
.address-line {
  margin: 2px 0;
  font-size: 9pt;
}
table.order-lines {
  width: 100%;
  border-collapse: collapse;
  margin-bottom: 14px;
  font-size: 9pt;
}
table.order-lines th,
table.order-lines td {
  border: 1px solid #9ca3af;
  padding: 7px 8px;
  vertical-align: top;
  text-align: left;
}
table.order-lines thead {
  display: table-header-group;
  break-inside: avoid;
}
table.order-lines tr {
  break-inside: avoid;
}
table.order-lines thead th {
  background-color: #0f2942;
  color: #ffffff;
}
.prod-name {
  font-weight: bold;
  color: #111827;
}
.sku-line {
  font-size: 8pt;
  color: #6b7280;
  margin-top: 2px;
}
.num {
  text-align: right;
  white-space: nowrap;
}
.totals-wrap {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 16px;
}
table.totals-table {
  width: 260px;
  border-collapse: collapse;
  font-size: 9.5pt;
}
table.totals-table td {
  border: none;
  padding: 4px 6px;
}
table.totals-table tr.total-row td {
  font-weight: bold;
  font-size: 10.5pt;
  color: #0f2942;
  padding-top: 7px;
}
h2 {
  font-size: 11pt;
  color: #0f2942;
  margin: 14px 0 6px 0;
}
.notes {
  font-size: 8.8pt;
  color: #374151;
  margin: 0 0 6px 0;
}
"""
    line_items = [
        ("1", "Heavy-Duty Steel Pallet Racking Beam (96 in)", "SKU: AIS-PR96-ORG", 8, 6450),
        ("2", "Galvanized Upright Frame (144 in x 42 in)", "SKU: AIS-UF144-GV", 4, 18500),
        ("3", "Wire Decking Panel (42 in x 46 in)", "SKU: AIS-WD4246-ZN", 16, 2825),
        ("4", "Industrial Torque Wrench Set (1/2 in Drive)", "SKU: AIS-TW500-CR", 2, 14900),
        ("5", "Anti-Fatigue Workshop Floor Mat (3 ft x 5 ft)", "SKU: AIS-FM35-BLK", 6, 5400),
        ("6", "LED High-Bay Warehouse Luminaire (150W)", "SKU: AIS-LED150-5K", 5, 11200),
        ("7", "Safety Bollard Anchor Bolt Kit (Pack of 12)", "SKU: AIS-AB12-SS", 4, 2750),
    ]

    subtotal_cents = sum(qty * unit for _, _, _, qty, unit in line_items)
    shipping_cents = 18500
    tax_cents = (subtotal_cents * 8) // 100
    total_cents = subtotal_cents + shipping_cents + tax_cents

    doc = DocBuilder(
        name="order_confirmation",
        title="Order Confirmation #OC-2026-04819",
        css=css,
    )

    doc.raw(
        '<div class="letterhead">\n'
        f'  <div class="seller-name">{esc("Alderbrook Industrial Supply Co.")}</div>\n'
        f'  <div class="seller-details">{esc("742 Harborview Parkway, Suite 400, Portland, OR 97209")}</div>\n'
        f'  <div class="seller-details">{esc("Phone: +1 (503) 555-0194 | Email: orders@alderbrooksupply.example")}</div>\n'
        "</div>"
    )

    doc.heading(0, "Order Confirmation #OC-2026-04819")

    meta_pairs = [
        ("Order Date:", "March 18, 2026"),
        ("Customer PO:", "PO-88342"),
        ("Payment Terms:", "Net 30"),
        ("Carrier:", "Cascade Freight LTL"),
    ]
    meta_html = ['<div class="order-meta">']
    for k, v in meta_pairs:
        meta_html.append(f'  <div><span class="meta-label">{esc(k)}</span> {esc(v)}</div>')
    meta_html.append("</div>")
    doc.raw("\n".join(meta_html))

    bill_to_lines = [
        "Cascadia Precision Manufacturing Inc.",
        "Attn: Accounts Payable",
        "1905 Evergreen Boulevard, Floor 3",
        "Tacoma, WA 98421",
        "Phone: +1 (253) 555-0148",
    ]
    ship_to_lines = [
        "Cascadia Precision Manufacturing - South Dock",
        "Attn: Jordan Alvarez (Receiving)",
        "4410 Port Industrial Way, Bay 6",
        "Tacoma, WA 98421",
        "Delivery Hours: Mon-Fri, 07:00 to 15:30",
    ]

    doc.raw('<div class="address-row">')
    doc.raw('  <div class="address-box">')
    doc.heading(2, "Bill to")
    for line in bill_to_lines:
        doc.raw(f'    <div class="address-line">{esc(line)}</div>')
    doc.raw("  </div>")
    doc.raw('  <div class="address-box">')
    doc.heading(2, "Ship to")
    for line in ship_to_lines:
        doc.raw(f'    <div class="address-line">{esc(line)}</div>')
    doc.raw("  </div>")
    doc.raw("</div>")

    thead = [
        [
            {"text": "Line", "css_class": "num"},
            {"text": "Description"},
            {"text": "Qty", "css_class": "num"},
            {"text": "Unit Price", "css_class": "num"},
            {"text": "Line Total", "css_class": "num"},
        ]
    ]
    tbody = []
    for line_no, prod_name, sku, qty, unit_cents in line_items:
        line_total = qty * unit_cents
        tbody.append(
            [
                {"text": line_no, "css_class": "num"},
                {"lines": [(prod_name, "prod-name"), (sku, "sku-line")]},
                {"text": str(qty), "css_class": "num"},
                {"text": fmt_money(unit_cents), "css_class": "num"},
                {"text": fmt_money(line_total), "css_class": "num"},
            ]
        )
    doc.table(thead, tbody, css_class="order-lines")

    totals_rows = [
        [{"text": "Subtotal"}, {"text": fmt_money(subtotal_cents), "css_class": "num"}],
        [{"text": "Shipping"}, {"text": fmt_money(shipping_cents), "css_class": "num"}],
        [{"text": "Tax"}, {"text": fmt_money(tax_cents), "css_class": "num"}],
        [
            {"text": "Total", "row_class": "total-row"},
            {"text": fmt_money(total_cents), "css_class": "num"},
        ],
    ]
    doc.table([], totals_rows, css_class="totals-table", wrapper_class="totals-wrap")

    doc.heading(1, "Fulfillment and Delivery Notes")
    doc.paragraph(
        "Estimated dispatch date is March 23, 2026 from our Portland distribution center. "
        "Washington destination sales tax is calculated at 8.0% of the merchandise subtotal; freight charges are exempt. "
        "Please inspect all palletized racking components upon delivery and note any transit exceptions on the bill of lading.",
        css_class="notes",
    )
    doc.paragraph(
        "To modify delivery appointment windows or request material test certificates, contact our commercial order desk "
        "and reference Order Confirmation #OC-2026-04819.",
        css_class="notes",
    )
    return doc


def build_research_poster_summary() -> DocBuilder:
    css = """
@page {
  size: Letter;
  margin: 15mm 16mm;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 9.8pt;
  color: #1f2937;
  margin: 0;
  line-height: 1.44;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 16.5pt;
  color: #0f2942;
  margin: 0 0 5px 0;
  line-height: 1.25;
}
.authors {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.2pt;
  color: #4b5563;
  margin: 0 0 12px 0;
  padding-bottom: 8px;
  border-bottom: 2px solid #0f2942;
}
.two-col {
  column-count: 2;
  column-gap: 22px;
  column-rule: 1px solid #d1d5db;
}
h2 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 11pt;
  color: #0f2942;
  margin: 12px 0 5px 0;
  break-after: avoid;
}
.two-col > h2:first-child {
  margin-top: 0;
}
p {
  margin: 0 0 9px 0;
  text-align: left;
}
ul {
  margin: 4px 0 10px 18px;
  padding-left: 6px;
}
ul li {
  margin-bottom: 5px;
}
.span-all-wrap {
  column-span: all;
  break-inside: avoid;
  margin: 14px 0;
}
table.results-table {
  width: 100%;
  border-collapse: collapse;
  font-family: Arial, Helvetica, sans-serif;
  font-size: 8.8pt;
}
table.results-table caption {
  caption-side: top;
  text-align: left;
  font-weight: bold;
  color: #0f2942;
  margin-bottom: 5px;
}
table.results-table th,
table.results-table td {
  border: 1px solid #94a3b8;
  padding: 5px 7px;
  text-align: left;
}
table.results-table thead {
  display: table-header-group;
  break-inside: avoid;
}
table.results-table tfoot {
  display: table-row-group;
}
table.results-table tr {
  break-inside: avoid;
}
table.results-table thead th {
  background-color: #0f2942;
  color: #ffffff;
}
table.results-table tbody tr:nth-child(even) {
  background-color: #f8fafc;
}
table.results-table tfoot td {
  background-color: #e2e8f0;
  font-weight: bold;
}
.num {
  text-align: right;
  white-space: nowrap;
}
"""
    zones = [
        ("Zone A - Civic Core", 18400, 542, 398, 192),
        ("Zone B - Logistics Park", 26600, 576, 414, 228),
        ("Zone C - Retail Corridor", 14200, 528, 402, 164),
        ("Zone D - Tech Campus", 20800, 554, 406, 200),
    ]
    n_zones = len(zones)
    total_area = sum(z[1] for z in zones)
    mean_base_t = sum(z[2] for z in zones) // n_zones
    mean_post_t = sum(z[3] for z in zones) // n_zones
    mean_delta_t = mean_post_t - mean_base_t
    mean_savings_t = sum(z[4] for z in zones) // n_zones

    interventions = [
        "Elastomeric acrylic high-albedo membrane coatings rated at 0.84 initial solar reflectance over low-slope EPDM roofs.",
        "Thermoplastic polyolefin (TPO) mechanical overlays installed across aging warehouse decks requiring simultaneous waterproofing.",
        "Reflective gravel ballast substitution around rooftop air-handling units to curb intake air pre-heating during afternoon peaks.",
        "Scheduled semiannual wash protocols designed to limit particulate soiling losses to less than 0.05 reflectance units.",
        "Sub-metered HVAC compressor monitoring paired with shaded rooftop weather stations at two-meter elevation.",
    ]

    doc = DocBuilder(
        name="research_poster_summary",
        title="Urban Heat Island Mitigation Through Cool-Roof Retrofits in Mid-Latitude Commercial Districts",
        css=css,
    )
    doc.heading(
        0,
        "Urban Heat Island Mitigation Through Cool-Roof Retrofits in Mid-Latitude Commercial Districts",
    )
    doc.paragraph(
        "Dr. Elena Vance, Marcus Lindqvist, and Dr. Priya Nair | Center for Urban Climate Engineering, Meridian Institute of Technology | Poster Session B-14, 2026",
        css_class="authors",
    )

    doc.raw('<div class="two-col">')

    doc.heading(1, "1. Background and Study Design")
    doc.paragraph(
        "Commercial warehouses, retail centers, and office parks typically feature dark, low-slope membranes that absorb "
        "over 85% of incident solar radiation during clear summer afternoons. Surface temperatures regularly exceed 55 °C, "
        "transferring conductive heat into conditioned spaces while raising local rooftop boundary-layer temperatures. "
        f"Between May 2024 and September 2025, our team evaluated cool-roof retrofits across {total_area:,} m² of commercial "
        "roofing spanning four distinct metropolitan sub-districts with comparable solar insolation."
    )

    doc.heading(1, "2. Retrofit Measures Implemented")
    doc.paragraph(
        "Each participating building underwent a standardized pre-retrofit baseline audit followed by one or more of the "
        "five field interventions summarized below:"
    )
    doc.list_block(interventions, ordered=False)

    doc.heading(1, "3. Instrumentation and Data Protocol")
    doc.paragraph(
        "Sixteen calibrated thermistor arrays were bonded directly to membrane substrates and paired with aspirated radiation "
        "shields positioned 1.5 meters above each roof plane. Data loggers sampled surface temperature, ambient dry-bulb "
        "temperature, relative humidity, and wind velocity at five-minute intervals across both baseline and post-retrofit summers."
    )
    doc.paragraph(
        "Electrical demand was captured at 15-minute resolution from dedicated rooftop chiller and packaged-unit sub-meters. "
        "To isolate retrofit performance from inter-annual weather variation, cooling load reductions were normalized against "
        "cooling degree-days and coincident solar irradiance recorded at the municipal reference station."
    )
    doc.paragraph(
        "Building occupancy schedules, thermostat setpoints, and ventilation rates remained locked across both measurement "
        "seasons under facility management agreements. Any day with more than 2 mm of precipitation or sensor downtime exceeding "
        "15 minutes was excluded from the peak-hour comparative cohort."
    )

    thead = [
        [
            {"text": "Commercial Zone"},
            {"text": "Roof Area (m²)", "css_class": "num"},
            {"text": "Baseline Peak (°C)", "css_class": "num"},
            {"text": "Post-Retrofit Peak (°C)", "css_class": "num"},
            {"text": "Delta T (°C)", "css_class": "num"},
            {"text": "HVAC Savings (%)", "css_class": "num"},
        ]
    ]
    tbody = []
    for zname, area, base_t, post_t, sav_t in zones:
        delta_t = post_t - base_t
        tbody.append(
            [
                {"text": zname},
                {"text": f"{area:,}", "css_class": "num"},
                {"text": f"{base_t / 10:.1f}", "css_class": "num"},
                {"text": f"{post_t / 10:.1f}", "css_class": "num"},
                {"text": f"{delta_t / 10:.1f}", "css_class": "num"},
                {"text": f"{sav_t / 10:.1f}%", "css_class": "num"},
            ]
        )
    tfoot = [
        [
            {"text": "All Zones (Total / Mean)"},
            {"text": f"{total_area:,}", "css_class": "num"},
            {"text": f"{mean_base_t / 10:.1f}", "css_class": "num"},
            {"text": f"{mean_post_t / 10:.1f}", "css_class": "num"},
            {"text": f"{mean_delta_t / 10:.1f}", "css_class": "num"},
            {"text": f"{mean_savings_t / 10:.1f}%", "css_class": "num"},
        ]
    ]
    doc.table(
        thead,
        tbody,
        tfoot_rows=tfoot,
        caption="Table 1: Rooftop Surface Peak Temperature Reductions and Cooling Energy Savings Across Four Zones (Summer 2025)",
        css_class="results-table",
        wrapper_class="span-all-wrap",
    )

    doc.heading(1, "4. Thermal Performance Findings")
    doc.paragraph(
        f"Across all four zones, mean peak rooftop membrane temperature dropped from {mean_base_t / 10:.1f} °C to "
        f"{mean_post_t / 10:.1f} °C, yielding an average reduction of {abs(mean_delta_t) / 10:.1f} °C during peak solar "
        "hours between 13:00 and 16:00 local time. The largest single-zone drop occurred in Zone B (Logistics Park), where "
        "wide-span, minimally insulated steel decks saw surface temperatures decline by 16.2 °C following TPO overlay installation."
    )
    doc.paragraph(
        "Aspirated sensors positioned at rooftop intake height recorded concurrent ambient air cooling of 1.4 °C to 2.1 °C "
        "under calm wind conditions below 2.5 m/s. Lower condenser entering-air temperatures directly improved coefficient of "
        "performance on packaged rooftop cooling units, amplifying overall electricity savings beyond envelope conduction gains alone."
    )

    doc.heading(1, "5. Cooling Demand and Grid Impact")
    doc.paragraph(
        f"Weather-normalized summer HVAC electricity consumption decreased by an average of {mean_savings_t / 10:.1f}% across "
        "the study portfolio, ranging from 16.4% in shaded multi-story structures within the Retail Corridor to 22.8% in "
        "single-story distribution facilities in the Logistics Park. Utility interval meters confirmed that coincident peak "
        "demand between 15:00 and 18:00 fell by 14.8 kW per 1,000 m² of treated roof area."
    )
    doc.paragraph(
        "Reducing commercial cooling demand during late-afternoon utility peaks lowers transformer thermal stress and defers "
        "substation capacity upgrades. Under local time-of-use commercial tariffs, demand-charge reductions accounted for "
        "nearly 42% of total monthly electricity bill savings observed by building owners."
    )

    doc.heading(1, "6. Winter Heating Penalty and Net Annual Balance")
    doc.paragraph(
        "A common concern in mid-latitude cities is whether high solar reflectance increases winter space-heating loads. "
        "Sub-metered natural gas and heat-pump records collected from November 2024 through March 2025 showed a modest winter "
        "heating penalty equivalent to 3.1% of annual cooling savings. Low winter sun angles, shorter daylight hours, and "
        "persistent seasonal cloud cover strongly limited reflected solar losses."
    )
    doc.paragraph(
        "When evaluated on a full-year basis, every participating site achieved net positive primary energy savings and net "
        "carbon emissions reductions. Simple payback periods ranged from 3.4 years for fluid-applied elastomeric coatings on "
        "sound membranes to 6.8 years for full mechanical TPO replacements."
    )

    doc.heading(1, "7. Durability and Soiling Observations")
    doc.paragraph(
        "Portable reflectometer measurements taken at six-month intervals indicated that untreated sections near arterial "
        "roadways experienced an initial solar reflectance decline from 0.84 to 0.75 within twelve months due to tire wear "
        "and diesel soot deposition. Sections enrolled in the semiannual low-pressure wash protocol retained reflectance above "
        "0.80 throughout the monitoring window."
    )
    doc.paragraph(
        "Infrared thermography inspections confirmed zero blistering, seam delamination, or ponding-related adhesion failures "
        "after two freeze-thaw cycles. Reduced daily thermal cycling amplitude on the treated membranes is expected to extend "
        "roof assembly service life by five to seven years compared with unrefurbished black EPDM controls."
    )

    doc.heading(1, "8. Municipal Policy Recommendations")
    doc.paragraph(
        "Municipal energy codes should prioritize reflective roof requirements during scheduled re-roofing permits for "
        "single-story commercial and industrial buildings exceeding 1,500 m², where return on investment and peak-load relief "
        "are highest. Pairing utility demand-response rebates with basic maintenance guidelines ensures long-term urban "
        "cooling benefits at modest capital cost."
    )

    doc.raw("</div>")
    return doc


def build_compliance_checklist() -> DocBuilder:
    css = """
@page {
  size: A4;
  margin: 14mm 15mm;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.2pt;
  color: #1f2937;
  margin: 0;
  line-height: 1.38;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 16pt;
  color: #0f2942;
  margin: 0 0 4px 0;
}
.audit-meta {
  font-size: 8.8pt;
  color: #4b5563;
  margin: 0 0 12px 0;
  padding-bottom: 6px;
  border-bottom: 1.5px solid #cbd5e1;
}
table.checklist-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 8.8pt;
}
table.checklist-table th,
table.checklist-table td {
  border: 1px solid #94a3b8;
  padding: 6px 7px;
  vertical-align: middle;
  text-align: left;
}
table.checklist-table thead {
  display: table-header-group;
  break-inside: avoid;
}
table.checklist-table tr {
  break-inside: avoid;
}
table.checklist-table thead th {
  background-color: #0f2942;
  color: #ffffff;
  font-weight: bold;
}
table.checklist-table td.sec-cell {
  background-color: #dbeafe;
  color: #1e3a8a;
  font-weight: bold;
  font-size: 9.4pt;
  padding: 6px 8px;
}
.col-ctrl {
  width: 11%;
  font-weight: bold;
  white-space: nowrap;
}
.col-desc {
  width: 47%;
}
.col-comp {
  width: 12%;
  text-align: center;
}
.col-evid {
  width: 30%;
}
.signoff {
  margin-top: 14px;
  padding: 10px 12px;
  border: 1px solid #cbd5e1;
  background-color: #f8fafc;
  font-size: 9pt;
  break-inside: avoid;
}
"""
    sections = [
        (
            "Access Control",
            [
                (
                    "AC-01",
                    "Multi-factor authentication is enforced for all privileged cloud console and VPN logins.",
                    True,
                    "IdP policy export MFA-2026-Q1",
                ),
                (
                    "AC-02",
                    "Quarterly user access recertification is completed and signed off by system owners.",
                    True,
                    "Access review log AR-2026-01",
                ),
                (
                    "AC-03",
                    "Terminated employee accounts are revoked automatically within four hours of HR offboarding.",
                    True,
                    "SCIM sync audit sample (12 users)",
                ),
                (
                    "AC-04",
                    "Production SSH access relies solely on short-lived certificates rather than static keys.",
                    False,
                    "Legacy bastion host pending migration (SEC-412)",
                ),
                (
                    "AC-05",
                    "Role-based access control enforces separation between developers and release approvers.",
                    True,
                    "CI/CD branch protection report",
                ),
                (
                    "AC-06",
                    "Shared administrative credentials are vaulted with break-glass alerting enabled.",
                    True,
                    "PAM vault rotation log VR-884",
                ),
                (
                    "AC-07",
                    "Idle interactive sessions on administrative portals lock automatically after 15 minutes.",
                    True,
                    "SSO session timeout configuration",
                ),
                (
                    "AC-08",
                    "Third-party vendor accounts carry explicit expiration dates not exceeding 90 days.",
                    False,
                    "Two contractor accounts lack auto-expiry (SEC-418)",
                ),
            ],
        ),
        (
            "Data Protection",
            [
                (
                    "DP-01",
                    "All production relational databases and object stores use AES-256 encryption at rest.",
                    True,
                    "Cloud KMS inventory snapshot",
                ),
                (
                    "DP-02",
                    "External API endpoints enforce TLS 1.2 or higher with modern forward-secret ciphers.",
                    True,
                    "SSL Labs scan report 2026-03-10",
                ),
                (
                    "DP-03",
                    "Encryption keys in hardware security modules rotate automatically every 365 days.",
                    True,
                    "KMS key policy audit KP-2026",
                ),
                (
                    "DP-04",
                    "Automated nightly backups are replicated to an isolated secondary geographic region.",
                    True,
                    "Backup replication health log",
                ),
                (
                    "DP-05",
                    "Full database restore drills are executed and timed at least once per quarter.",
                    False,
                    "Q1 restore drill delayed to April 2 (OPS-209)",
                ),
                (
                    "DP-06",
                    "Personally identifiable information is masked before datasets are copied to staging.",
                    True,
                    "ETL anonymization verification run",
                ),
                (
                    "DP-07",
                    "Data retention schedules purge expired customer transaction records automatically.",
                    True,
                    "Lifecycle purge job log LP-0318",
                ),
                (
                    "DP-08",
                    "Data loss prevention rules block unapproved bulk exports from BI dashboards.",
                    False,
                    "DLP rule tuning still in monitor mode (SEC-425)",
                ),
            ],
        ),
        (
            "Logging",
            [
                (
                    "LG-01",
                    "Authentication successes, failures, and privilege escalations stream to central SIEM.",
                    True,
                    "SIEM ingestion check SI-2026-03",
                ),
                (
                    "LG-02",
                    "Centralized audit logs are stored in write-once immutable buckets for 365 days.",
                    True,
                    "Object lock retention policy check",
                ),
                (
                    "LG-03",
                    "All production servers synchronize clocks via authenticated NTP stratum-2 sources.",
                    True,
                    "Chrony fleet drift report (< 8 ms)",
                ),
                (
                    "LG-04",
                    "High-severity SIEM correlation alerts page the on-call security engineer within 5 minutes.",
                    True,
                    "PagerDuty test alert PD-9041",
                ),
                (
                    "LG-05",
                    "Application logs scrub bearer tokens, passwords, and payment card numbers at source.",
                    True,
                    "Log sanitizer unit test suite pass",
                ),
                (
                    "LG-06",
                    "Cloud infrastructure configuration changes generate traceable audit trail events.",
                    True,
                    "CloudTrail multi-region status check",
                ),
                (
                    "LG-07",
                    "Database schema modifications and bulk query exports are logged with actor identity.",
                    False,
                    "Analytics warehouse audit plugin pending (DATA-114)",
                ),
                (
                    "LG-08",
                    "Security analysts document weekly reviews of anomalous egress and firewall alerts.",
                    True,
                    "SOC review tracker weeks 01-11",
                ),
            ],
        ),
    ]

    doc = DocBuilder(
        name="compliance_checklist",
        title="ISO/IEC 27001 Internal Security Compliance Checklist",
        css=css,
    )
    doc.heading(0, "ISO/IEC 27001 Internal Security Compliance Checklist")
    doc.paragraph(
        "Audit Cycle: Q1 2026 | Scope: Production Cloud Platform | Lead Auditor: Claire Henderson, CISA | Review Date: March 20, 2026",
        css_class="audit-meta",
    )

    thead = [
        [
            {"text": "Control", "css_class": "col-ctrl"},
            {"text": "Description", "css_class": "col-desc"},
            {"text": "Compliant", "css_class": "col-comp"},
            {"text": "Evidence", "css_class": "col-evid"},
        ]
    ]
    tbody = []
    total_controls = 0
    compliant_controls = 0

    for sec_name, rows in sections:
        tbody.append(
            [{"text": sec_name, "colspan": 4, "css_class": "sec-cell"}]
        )
        for ctrl_id, desc, is_compliant, evidence in rows:
            total_controls += 1
            if is_compliant:
                compliant_controls += 1
            tbody.append(
                [
                    {"text": ctrl_id, "css_class": "col-ctrl"},
                    {"text": desc, "css_class": "col-desc"},
                    {
                        "checkbox": {"checked": is_compliant, "kind": "input"},
                        "css_class": "col-comp",
                    },
                    {"text": evidence, "css_class": "col-evid"},
                ]
            )

    doc.table(thead, tbody, css_class="checklist-table")

    open_findings = total_controls - compliant_controls
    pct = (compliant_controls * 100.0) / total_controls
    doc.paragraph(
        f"Audit Summary and Sign-Off: {compliant_controls} of {total_controls} controls ({pct:.1f}%) are verified compliant "
        f"as of March 20, 2026, with {open_findings} open findings tracked for remediation within 30 calendar days. "
        "Reviewed and approved by Claire Henderson (Lead Internal Auditor) and David Kowalski (VP of Information Security).",
        css_class="signoff",
    )
    return doc


def main() -> int:
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_bench_m.py OUTPUT_DIR\n")
        return 1

    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        build_fleet_dashboard,
        build_employee_handbook_excerpt,
        build_order_confirmation,
        build_research_poster_summary,
        build_compliance_checklist,
    ]

    for build_fn in builders:
        doc = build_fn()
        html_path = out_dir / f"{doc.name}.html"
        truth_path = out_dir / f"{doc.name}.truth.json"
        html_path.write_text(doc.render_html(), encoding="utf-8")
        with truth_path.open("w", encoding="utf-8") as fh:
            json.dump(doc.build_truth(), fh, ensure_ascii=False, indent=1)
            fh.write("\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
