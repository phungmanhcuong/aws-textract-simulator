#!/usr/bin/env python3
"""Generate self-contained HTML benchmark documents and matching ground truth JSON.

Usage:
    python gen_bench_u.py OUTPUT_DIR
"""

import html
import json
import pathlib
import sys


def norm(text: str) -> str:
    """Collapse internal whitespace to single spaces and strip ends."""
    return " ".join(text.split())


def esc(text: str) -> str:
    """Escape text for safe inclusion in HTML content and attributes."""
    return html.escape(text, quote=True)


def fmt_cents(cents: int, parens_negative: bool = True) -> str:
    """Format an integer cent amount as USD currency."""
    neg = cents < 0
    abs_cents = abs(cents)
    dollars, rem = divmod(abs_cents, 100)
    formatted = f"${dollars:,}.{rem:02d}"
    if neg:
        return f"({formatted})" if parens_negative else f"-{formatted}"
    return formatted


def fmt_scaled(
    value: int,
    scale: int,
    prefix: str = "",
    suffix: str = "",
    signed: bool = False,
    parens_negative: bool = True,
) -> str:
    """Format a fixed-point integer scaled by 10**k without float drift."""
    decimals = 0
    tmp = scale
    while tmp > 1:
        tmp //= 10
        decimals += 1
    neg = value < 0
    abs_val = abs(value)
    whole, frac = divmod(abs_val, scale)
    num = f"{whole:,}.{frac:0{decimals}d}" if decimals > 0 else f"{whole:,}"
    body = f"{prefix}{num}{suffix}"
    if neg:
        return f"({body})" if parens_negative else f"-{body}"
    if signed and value > 0:
        return f"+{body}"
    return body


def to_lower_roman(n: int) -> str:
    """Convert a positive integer to a lowercase Roman numeral."""
    pairs = (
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
    )
    out = []
    rem = n
    for val, sym in pairs:
        while rem >= val:
            out.append(sym)
            rem -= val
    return "".join(out)


def list_marker(ordered: bool, style: str, index: int) -> str | None:
    """Return the exact list marker Chrome prints, or None for bullets."""
    if not ordered:
        return None
    if style == "decimal":
        return f"{index}."
    if style == "lower-alpha":
        if not 1 <= index <= 26:
            raise ValueError(f"lower-alpha index out of range: {index}")
        return f"{chr(ord('a') + index - 1)}."
    if style == "lower-roman":
        return f"{to_lower_roman(index)}."
    raise ValueError(f"Unsupported ordered list style: {style}")


def render_checkbox_html(cb: dict) -> str:
    """Render an input or glyph checkbox without altering native input look."""
    kind = cb["kind"]
    checked = bool(cb["checked"])
    if kind == "input":
        return '<input type="checkbox" checked>' if checked else '<input type="checkbox">'
    if kind == "glyph":
        return "\u2612" if checked else "\u2610"
    raise ValueError(f"Unsupported checkbox kind: {kind}")


def render_table(block: dict, truth: dict) -> str:
    """Render a table to HTML and record its exact grid, merges, and checkboxes."""
    parts = []
    caption_spec = block.get("caption")
    caption_text = None
    if caption_spec is not None:
        caption_text = norm(caption_spec["text"])
        if caption_spec.get("mode") == "paragraph":
            parts.append(f'<p class="caption">{esc(caption_text)}</p>')

    classes = block.get("classes", [])
    cls_attr = f' class="{esc(" ".join(classes))}"' if classes else ""
    parts.append(f"<table{cls_attr}>")

    if caption_spec is not None and caption_spec.get("mode", "element") == "element":
        parts.append(f"  <caption>{esc(caption_text)}</caption>")

    col_widths = block.get("col_widths")
    if col_widths:
        parts.append("  <colgroup>")
        for w in col_widths:
            parts.append(f'    <col style="width: {esc(w)};">')
        parts.append("  </colgroup>")

    thead_rows = block.get("thead", [])
    tbody_rows = block.get("tbody", [])
    all_rows = [(True, row) for row in thead_rows] + [(False, row) for row in tbody_rows]

    occupied: dict[tuple[int, int], str | None] = {}
    merges: list[list[int]] = []

    def render_section(tag_name: str, rows: list[list[dict]], start_row: int) -> None:
        if not rows:
            return
        parts.append(f"  <{tag_name}>")
        for offset, row in enumerate(rows):
            r = start_row + offset
            c = 0
            row_cls = ""
            if isinstance(row, dict):
                row_cls = f' class="{esc(row["class"])}"' if row.get("class") else ""
                cells_in_row = row["cells"]
            else:
                cells_in_row = row
            parts.append(f"    <tr{row_cls}>")
            for cell in cells_in_row:
                while (r, c) in occupied:
                    c += 1
                rs = int(cell.get("rowspan", 1))
                cs = int(cell.get("colspan", 1))
                cell_tag = cell.get("tag", "th" if tag_name == "thead" else "td")

                attrs = []
                if rs > 1:
                    attrs.append(f'rowspan="{rs}"')
                if cs > 1:
                    attrs.append(f'colspan="{cs}"')
                if cell.get("class"):
                    attrs.append(f'class="{esc(cell["class"])}"')
                attr_str = (" " + " ".join(attrs)) if attrs else ""

                inner_html_parts = []
                text_pieces = []

                if "checkbox" in cell and cell["checkbox"] is not None:
                    cb = cell["checkbox"]
                    inner_html_parts.append(render_checkbox_html(cb))
                    truth["checkboxes"].append(
                        {
                            "checked": bool(cb["checked"]),
                            "in_table": True,
                            "kind": cb["kind"],
                        }
                    )

                if "paragraphs" in cell:
                    for p_text in cell["paragraphs"]:
                        p_norm = norm(p_text)
                        inner_html_parts.append(f"<p>{esc(p_norm)}</p>")
                        text_pieces.append(p_norm)
                elif "text" in cell and cell["text"] != "":
                    t_norm = norm(cell["text"])
                    inner_html_parts.append(esc(t_norm))
                    text_pieces.append(t_norm)

                cell_text = norm(" ".join(text_pieces)) if text_pieces else ""
                occupied[(r, c)] = cell_text
                for dr in range(rs):
                    for dc in range(cs):
                        if dr == 0 and dc == 0:
                            continue
                        if (r + dr, c + dc) in occupied:
                            raise ValueError(f"Overlapping merge at ({r + dr}, {c + dc})")
                        occupied[(r + dr, c + dc)] = None
                if rs > 1 or cs > 1:
                    merges.append([r, c, rs, cs])

                parts.append(f"      <{cell_tag}{attr_str}>{''.join(inner_html_parts)}</{cell_tag}>")
                c += cs
            parts.append("    </tr>")
        parts.append(f"  </{tag_name}>")

    render_section("thead", thead_rows, 0)
    render_section("tbody", tbody_rows, len(thead_rows))
    parts.append("</table>")

    num_rows = len(all_rows)
    if num_rows == 0 or not occupied:
        grid: list[list[str | None]] = []
    else:
        max_row = max(r for r, _ in occupied)
        max_col = max(c for _, c in occupied)
        if max_row >= num_rows:
            raise ValueError(f"Rowspan overflows table height: {max_row} >= {num_rows}")
        num_cols = max_col + 1
        grid = []
        for r in range(num_rows):
            row_vals: list[str | None] = []
            for c in range(num_cols):
                if (r, c) not in occupied:
                    raise ValueError(f"Missing cell at ({r}, {c}) in table")
                row_vals.append(occupied[(r, c)])
            grid.append(row_vals)

    truth["tables"].append(
        {
            "caption": caption_text,
            "header_rows": len(thead_rows),
            "cells": grid,
            "merges": merges,
        }
    )
    return "\n".join(parts)


def render_list(block: dict, truth: dict) -> str:
    """Render an unordered or ordered list and record list items in document order."""
    ordered = bool(block.get("ordered", False))
    style = block.get("style", "decimal" if ordered else "disc")
    tag = "ol" if ordered else "ul"
    classes = list(block.get("classes", []))
    if ordered:
        classes.append(f"list-{style}")
    cls_attr = f' class="{esc(" ".join(classes))}"' if classes else ""
    parts = [f"<{tag}{cls_attr}>"]

    for idx, item in enumerate(block["items"], start=1):
        if isinstance(item, str):
            text = norm(item)
            sublist = None
        else:
            text = norm(item["text"])
            sublist = item.get("sublist")
        marker = list_marker(ordered, style, idx)
        truth["list_items"].append({"text": text, "label": marker})
        if sublist is not None:
            sub_html = render_list(sublist, truth)
            parts.append(f"  <li>{esc(text)}\n{sub_html}\n  </li>")
        else:
            parts.append(f"  <li>{esc(text)}</li>")

    parts.append(f"</{tag}>")
    return "\n".join(parts)


def render_blocks(blocks: list[dict], truth: dict) -> str:
    """Render a flat list of document AST blocks into HTML while updating truth."""
    out = []
    for block in blocks:
        btype = block["type"]
        if btype == "masthead":
            spans = "".join(f"<span>{esc(norm(part))}</span>" for part in block["parts"])
            out.append(f'<div class="masthead">{spans}</div>')
        elif btype == "heading":
            level = int(block["level"])
            if level not in (0, 1, 2):
                raise ValueError(f"Heading level must be 0, 1, or 2; got {level}")
            tag = f"h{level + 1}"
            text = norm(block["text"])
            cls_attr = f' class="{esc(block["class"])}"' if block.get("class") else ""
            out.append(f"<{tag}{cls_attr}>{esc(text)}</{tag}>")
            truth["headings"].append({"text": text, "level": level})
        elif btype == "paragraph":
            cls_attr = f' class="{esc(block["class"])}"' if block.get("class") else ""
            lead = block.get("lead_bold")
            body = norm(block["text"])
            if lead:
                lead_norm = norm(lead)
                out.append(f"<p{cls_attr}><strong>{esc(lead_norm)}</strong> {esc(body)}</p>")
            else:
                out.append(f"<p{cls_attr}>{esc(body)}</p>")
        elif btype == "list":
            out.append(render_list(block, truth))
        elif btype == "table":
            out.append(render_table(block, truth))
        elif btype == "checkbox_line":
            cb = {"checked": bool(block["checked"]), "kind": block["kind"]}
            text = norm(block["text"])
            cb_html = render_checkbox_html(cb)
            cls_attr = f' class="{esc(block["class"])}"' if block.get("class") else ' class="checkbox-line"'
            out.append(f"<p{cls_attr}>{cb_html} <span>{esc(text)}</span></p>")
            truth["checkboxes"].append(
                {
                    "checked": cb["checked"],
                    "in_table": False,
                    "kind": cb["kind"],
                }
            )
        elif btype == "container":
            cls_attr = f' class="{esc(block["class"])}"' if block.get("class") else ""
            inner = render_blocks(block["children"], truth)
            out.append(f"<div{cls_attr}>\n{inner}\n</div>")
        else:
            raise ValueError(f"Unknown block type: {btype}")
    return "\n".join(out)


def render_document(spec: dict) -> tuple[str, dict]:
    """Build self-contained HTML and matching ground truth dict from one spec."""
    truth = {
        "document": f"{spec['name']}.pdf",
        "headings": [],
        "list_items": [],
        "tables": [],
        "checkboxes": [],
    }
    body_html = render_blocks(spec["blocks"], truth)
    doc_html = "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="en">',
            "<head>",
            '  <meta charset="utf-8">',
            f"  <title>{esc(norm(spec['title']))}</title>",
            "  <style>",
            spec["css"].strip(),
            "  </style>",
            "</head>",
            "<body>",
            body_html,
            "</body>",
            "</html>",
            "",
        ]
    )
    return doc_html, truth


BASE_LIST_CSS = """
.list-decimal { list-style-type: decimal; }
.list-lower-alpha { list-style-type: lower-alpha; }
.list-lower-roman { list-style-type: lower-roman; }
"""


def build_tenant_newsletter() -> dict:
    """2-page Letter newsletter with masthead, 2-column body, bullet list, notice box."""
    zone_north = 16500
    zone_central = 14200
    zone_south = 11300
    total_kwh = zone_north + zone_central + zone_south

    existing_ev = 8
    p1_ev = 6
    p2_ev = 6
    new_ev = p1_ev + p2_ev
    total_ev = existing_ev + new_ev

    css = (
        """
@page {
  size: letter;
  margin: 0.65in;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 0;
  font-family: Georgia, "Times New Roman", serif;
  font-size: 9.8pt;
  line-height: 1.44;
  color: #1a1a1a;
  background: #ffffff;
}
.masthead {
  display: flex;
  justify-content: space-between;
  font-family: Arial, Helvetica, sans-serif;
  font-size: 8.5pt;
  font-weight: bold;
  letter-spacing: 0.4pt;
  color: #2c4a6b;
  border-bottom: 2pt solid #2c4a6b;
  padding-bottom: 5pt;
  margin-bottom: 10pt;
}
h1 {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 20pt;
  line-height: 1.2;
  color: #12263a;
  margin: 0 0 6pt 0;
}
.subtitle {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  color: #4a5568;
  margin: 0 0 14pt 0;
  padding-bottom: 8pt;
  border-bottom: 0.75pt solid #cbd5e0;
}
.columns {
  column-count: 2;
  column-gap: 0.34in;
}
h2 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 11.2pt;
  line-height: 1.25;
  color: #1c3d5a;
  margin: 12pt 0 5pt 0;
  padding-bottom: 2pt;
  border-bottom: 0.75pt solid #d8e1ea;
  break-after: avoid;
}
.columns > h2:first-child {
  margin-top: 0;
}
.col-break {
  break-before: column;
  margin-top: 0;
}
p {
  margin: 0 0 8pt 0;
  text-align: left;
}
ul {
  margin: 4pt 0 9pt 0;
  padding-left: 16pt;
}
li {
  margin-bottom: 4.5pt;
}
.notice-box {
  border: 1.25pt solid #2c4a6b;
  background-color: #f4f7fa;
  padding: 9pt 10pt;
  margin-top: 10pt;
  break-inside: avoid;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.notice-box p:last-child {
  margin-bottom: 0;
}
"""
        + BASE_LIST_CSS
    )

    blocks = [
        {
            "type": "masthead",
            "parts": [
                "HARBORVIEW COMMERCIAL PLAZA",
                "QUARTERLY TENANT NEWSLETTER",
                "ISSUE 14 | AUTUMN 2025",
            ],
        },
        {
            "type": "heading",
            "level": 0,
            "text": "Harborview Commercial Plaza Autumn Operations and Building Update",
        },
        {
            "type": "paragraph",
            "class": "subtitle",
            "text": "Property Management Bulletin for Floors 1 through 18 | Prepared by Harborview Asset Operations",
        },
        {
            "type": "container",
            "class": "columns",
            "children": [
                {
                    "type": "heading",
                    "level": 1,
                    "text": "Main Lobby Flooring Refresh and Turnstile Schedule",
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Refinishing work on the east lobby terrazzo floor begins Friday evening, October 10, "
                        "at 7:00 PM and concludes Sunday afternoon at 4:00 PM. During weekend hours, tenants "
                        "should enter through the South Courtyard vestibule using standard proximity badges. "
                        "Security staff will remain stationed at both entrances to assist guests and couriers."
                    ),
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Optical turnstiles in the central bank will receive updated contactless readers on "
                        "Monday, October 20, between 6:00 AM and 7:30 AM. Existing access credentials remain "
                        "fully compatible and require no re-issuance. Office managers onboarding new staff "
                        "should submit badge requests at least two business days in advance via the tenant portal."
                    ),
                },
                {
                    "type": "heading",
                    "level": 1,
                    "text": "Seasonal HVAC Switchover and Energy Performance",
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Building engineering will transition the central plant from summer chilled-water "
                        "operation to autumn economizer and perimeter heating mode starting October 15. "
                        "Thermostat setpoints across common corridors will adjust to 70 degrees Fahrenheit "
                        "during core business hours from 7:00 AM to 7:00 PM Monday through Friday."
                    ),
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Thanks to tenant participation in after-hours lighting schedules, third-quarter "
                        f"electrical savings reached {total_kwh:,} kWh compared with the prior-year baseline. "
                        f"Measured reductions totaled {zone_north:,} kWh in the North Wing, {zone_central:,} kWh "
                        f"in the Central Tower, and {zone_south:,} kWh in the South Atrium."
                    ),
                },
                {
                    "type": "heading",
                    "level": 1,
                    "class": "col-break",
                    "text": "Autumn Preventive Maintenance Priorities",
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Engineering teams have scheduled five targeted preventive inspections across the "
                        "building before winter weather arrives. No unplanned daytime utility interruptions "
                        "are expected during these inspections."
                    ),
                },
                {
                    "type": "list",
                    "ordered": False,
                    "items": [
                        "Roof membrane seam inspection and storm drain clearing on October 18.",
                        "Domestic hot-water booster pump calibration and valve flushing on October 22.",
                        "Exterior window washing for east and north elevations from October 27 to October 30.",
                        "Standby diesel generator full-load transfer test on Saturday, November 1, at 6:30 AM.",
                        "Perimeter freeze-protection sensor verification in garage ramps on November 6.",
                    ],
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Suite administrators who operate dedicated server closets or temperature-sensitive "
                        "laboratory rooms should notify the chief engineer before October 16 so supplemental "
                        "cooling loops can be verified independently."
                    ),
                },
                {
                    "type": "heading",
                    "level": 1,
                    "text": "Loading Dock Booking and Freight Rules",
                },
                {
                    "type": "paragraph",
                    "text": (
                        "All furniture deliveries, office moves, and palletized shipments must be reserved "
                        "through the dock scheduling calendar at least 24 hours ahead of arrival. Standard "
                        "daytime dock slots run in 45-minute windows between 8:00 AM and 4:30 PM, while "
                        "large contractor deliveries are restricted to evenings after 6:00 PM."
                    ),
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Freight elevator pads must remain installed whenever hand trucks, rolling racks, "
                        "or construction materials are transported. Vendors arriving without a valid "
                        "certificate of insurance on file with property management will not be granted "
                        "dock clearance."
                    ),
                },
                {
                    "type": "heading",
                    "level": 1,
                    "text": "Parking Garage LED Retrofit and EV Expansion",
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Installation of occupancy-sensing LED fixtures across garage levels P1 through P3 "
                        "finished ahead of schedule on September 26. Brighter uniform illumination improves "
                        "pedestrian visibility near elevator vestibules while reducing overnight garage "
                        "lighting load by roughly 38 percent."
                    ),
                },
                {
                    "type": "paragraph",
                    "text": (
                        f"Property management also commissioned {new_ev} new dual-port Level 2 electric "
                        f"vehicle charging bays, adding {p1_ev} stalls on Level P1 and {p2_ev} stalls on "
                        f"Level P2. With {existing_ev} stations already operating near the west ramp, "
                        f"Harborview Plaza now provides {total_ev} dedicated charging spaces. Drivers are "
                        "asked to relocate vehicles within 30 minutes after a charging session finishes so "
                        "colleagues can access open ports during afternoon peaks."
                    ),
                },
                {
                    "type": "heading",
                    "level": 1,
                    "text": "Bicycle Cage Registration and Locker Renewals",
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Annual renewal for the secured P1 bicycle room and shower lockers opens October 13. "
                        "Current commuters may retain existing locker assignments by completing the online "
                        "waiver before October 31. Unclaimed lockers will be cleared on November 5 and "
                        "reassigned to waitlisted tenants in order of request."
                    ),
                },
                {
                    "type": "paragraph",
                    "text": (
                        "A new wall-mounted repair stand and calibrated floor pump have been installed next "
                        "to the north rack entrance. Please note that electric scooters and detachable "
                        "lithium-ion batteries may not be charged inside tenant suites or stairwell landings."
                    ),
                },
                {
                    "type": "heading",
                    "level": 1,
                    "text": "Semi-Annual Fire Safety Drill and Floor Wardens",
                },
                {
                    "type": "paragraph",
                    "text": (
                        "The autumn fire evacuation drill is scheduled for Thursday, November 13, at 10:15 AM. "
                        "Tenants on floors 2 through 9 will practice full stairwell evacuation to the West "
                        "Plaza assembly point, while floors 10 through 18 will perform a supervised two-floor "
                        "relocation exercise coordinated with local fire officials."
                    ),
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Each tenant suite must designate one primary floor warden and one alternate warden "
                        "per 40 occupants. Updated warden rosters and mobility-assistance notifications are "
                        "due to the life-safety desk by October 24. A 20-minute warden briefing will be "
                        "held in Conference Room B on November 4 at 2:00 PM."
                    ),
                },
                {
                    "type": "heading",
                    "level": 1,
                    "text": "Holiday Hours and Management Office Contact",
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Harborview Commercial Plaza will operate on holiday weekend schedules for "
                        "Thanksgiving Day, November 27, and the following Friday, November 28. Standard "
                        "HVAC and janitorial services will pause on Thursday and resume normal weekday "
                        "operation Monday morning at 6:00 AM. Tenants requiring overtime air conditioning "
                        "during the holiday should submit requests by Tuesday, November 25, at noon."
                    ),
                },
                {
                    "type": "container",
                    "class": "notice-box",
                    "children": [
                        {
                            "type": "paragraph",
                            "lead_bold": "Important Tenant Notice:",
                            "text": (
                                "Beginning November 1, 2025, all routine maintenance work orders, after-hours "
                                "HVAC requests, and visitor pre-registrations will move exclusively to the "
                                "Harborview Tenant Portal. Legacy email intake addresses will stop accepting "
                                "tickets at 5:00 PM on October 31."
                            ),
                        },
                        {
                            "type": "paragraph",
                            "text": (
                                "For urgent building emergencies such as water leaks, electrical outages, or "
                                "elevator entrapments, call the 24-hour Security Control Desk directly at "
                                "(312) 555-0148 or visit Suite 110 in the main lobby."
                            ),
                        },
                    ],
                },
            ],
        },
    ]

    return {
        "name": "tenant_newsletter",
        "title": "Harborview Commercial Plaza Autumn Operations and Building Update",
        "css": css,
        "blocks": blocks,
    }


def build_clinic_price_list() -> dict:
    """2-page A4 clinic fee schedule with borderless tables, captions, 2-line cells."""
    categories = [
        {
            "heading": "General Consultations and Preventive Visits",
            "caption": "Table 1: Standard Out-of-Pocket Fees for General Medical Consultations",
            "rows": [
                (
                    "Comprehensive New Patient Primary Care Consultation Including Medical History Review and Baseline Physical Examination",
                    "CPT-99204",
                    21500,
                ),
                (
                    "Established Patient Standard Follow-Up Visit for Acute Symptom Assessment",
                    "CPT-99213",
                    12500,
                ),
                (
                    "Extended Established Patient Chronic Condition Management Consultation with Multi-Medication Reconciliation Plan",
                    "CPT-99214",
                    17500,
                ),
                (
                    "Annual Adult Preventive Wellness Examination with Cardiovascular Risk Counseling and Age-Appropriate Screening Review",
                    "CPT-99396",
                    24000,
                ),
                (
                    "Same-Day Urgent Nurse Practitioner Triage Visit",
                    "CPT-99212",
                    9500,
                ),
                (
                    "Pre-Employment Physical Clearance Examination Including Vision Acuity Check and Official Employer Form Completion",
                    "BFM-1042",
                    14500,
                ),
            ],
        },
        {
            "heading": "Diagnostic Laboratory and Imaging Panels",
            "caption": "Table 2: In-Clinic Laboratory Blood Panels and Point-of-Care Diagnostics",
            "rows": [
                (
                    "Comprehensive Metabolic Panel and Complete Blood Count with Automated Five-Part White Cell Differential",
                    "LAB-80053",
                    6800,
                ),
                (
                    "Fasting Lipid Profile Including Total Cholesterol, HDL, Calculated LDL, and Triglycerides",
                    "LAB-80061",
                    4500,
                ),
                (
                    "Glycated Hemoglobin A1c Point-of-Care Monitoring Test",
                    "LAB-83036",
                    3800,
                ),
                (
                    "Thyroid Function Screening Panel Measuring Thyroid-Stimulating Hormone and Free Thyroxine Levels",
                    "LAB-84443",
                    7200,
                ),
                (
                    "Twelve-Lead Resting Electrocardiogram Tracing with Physician Interpretation and Written Summary Report",
                    "IMG-93000",
                    9500,
                ),
                (
                    "Digital Two-View Chest Radiograph Study with Board-Certified Radiologist Review",
                    "IMG-71046",
                    13500,
                ),
            ],
        },
        {
            "heading": "Immunizations and Travel Medicine",
            "caption": "Table 3: Routine Adult Vaccines and International Travel Consultation Fees",
            "rows": [
                (
                    "Seasonal Quadrivalent Influenza Vaccination Including Clinical Screening and Nurse Administration Fee",
                    "VAC-90686",
                    4800,
                ),
                (
                    "Tetanus, Diphtheria, and Acellular Pertussis Booster Dose (Tdap) with Immunization Registry Entry",
                    "VAC-90715",
                    7800,
                ),
                (
                    "Hepatitis A and Hepatitis B Combined Adult Vaccine Dose",
                    "VAC-90636",
                    11800,
                ),
                (
                    "Recombinant Zoster Shingles Vaccine Single Dose Including Cold-Chain Handling and Post-Injection Observation",
                    "VAC-90750",
                    22500,
                ),
                (
                    "Pre-Travel Health Risk Assessment Consultation with Destination-Specific Prophylaxis Prescription Guidance",
                    "TRV-99402",
                    11000,
                ),
                (
                    "Inactivated Typhoid Polysaccharide Injection for International Travelers",
                    "VAC-90691",
                    10500,
                ),
            ],
        },
        {
            "heading": "Minor Outpatient Procedures and Wound Care",
            "caption": "Table 4: Scheduled Minor Clinic Procedures and Post-Procedure Dressings",
            "rows": [
                (
                    "Simple Superficial Laceration Repair up to 2.5 Centimeters Using Local Anesthetic and Absorbable Sutures",
                    "PRC-12001",
                    26000,
                ),
                (
                    "Cryotherapy Destruction of Benign Skin Lesions (First Lesion Through Third Lesion in Single Session)",
                    "PRC-17110",
                    15500,
                ),
                (
                    "Bilateral Impacted Cerumen Ear Canal Irrigation and Otoscopic Clearance Verification",
                    "PRC-69209",
                    8500,
                ),
                (
                    "Incision and Drainage of Uncomplicated Cutaneous Abscess with Sterile Packing and Follow-Up Dressing Kit",
                    "PRC-10060",
                    23500,
                ),
                (
                    "Standard Suture or Surgical Staple Removal Visit",
                    "PRC-15853",
                    6500,
                ),
                (
                    "Therapeutic Intramuscular Injection Administration Including Medication Verification and Fifteen-Minute Monitoring",
                    "PRC-96372",
                    5200,
                ),
            ],
        },
    ]

    css = """
@page {
  size: A4;
  margin: 18mm;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 0;
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.2pt;
  line-height: 1.38;
  color: #1f2933;
  background: #ffffff;
}
h1 {
  font-size: 16.5pt;
  line-height: 1.2;
  color: #102a43;
  margin: 0 0 4pt 0;
}
.intro {
  font-size: 9pt;
  color: #486581;
  margin: 0 0 12pt 0;
}
.category-block {
  margin-bottom: 14pt;
  break-inside: avoid;
}
h2 {
  font-size: 11.2pt;
  color: #102a43;
  margin: 0 0 4pt 0;
  break-after: avoid;
}
table.borderless {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  border: none;
  margin: 0;
}
table.borderless caption {
  caption-side: top;
  text-align: left;
  font-size: 8.6pt;
  font-style: italic;
  color: #486581;
  margin-bottom: 4pt;
  break-after: avoid;
}
table.borderless th,
table.borderless td {
  border: none;
  padding: 4pt 6pt;
  vertical-align: top;
  text-align: left;
}
table.borderless thead th {
  font-weight: bold;
  color: #102a43;
  padding-bottom: 5pt;
}
table.borderless th.num,
table.borderless td.num {
  text-align: right;
  white-space: nowrap;
}
table.borderless td.code {
  font-family: Verdana, Arial, sans-serif;
  font-size: 8.4pt;
  color: #334e68;
  white-space: nowrap;
}
.source-note {
  font-size: 8.5pt;
  color: #486581;
  margin-top: 8pt;
}
"""

    blocks: list[dict] = [
        {
            "type": "heading",
            "level": 0,
            "text": "Bayside Family Medical Clinic Standard Self-Pay Price List (2025)",
        },
        {
            "type": "paragraph",
            "class": "intro",
            "text": (
                "Published fee schedule for uninsured and self-pay outpatient services rendered at "
                "Bayside Family Medical Clinic, 420 Shoreline Drive, Portland, OR 97204. Prices shown "
                "below apply to appointments scheduled between January 1, 2025 and December 31, 2025."
            ),
        },
    ]

    for cat in categories:
        tbody_rows = []
        for service, code, cents in cat["rows"]:
            tbody_rows.append(
                [
                    {"text": service},
                    {"text": code, "class": "code"},
                    {"text": fmt_cents(cents), "class": "num"},
                ]
            )
        blocks.append(
            {
                "type": "container",
                "class": "category-block",
                "children": [
                    {"type": "heading", "level": 1, "text": cat["heading"]},
                    {
                        "type": "table",
                        "classes": ["borderless"],
                        "col_widths": ["68%", "17%", "15%"],
                        "caption": {"text": cat["caption"], "mode": "element"},
                        "thead": [
                            [
                                {"text": "Service"},
                                {"text": "Code"},
                                {"text": "Price", "class": "num"},
                            ]
                        ],
                        "tbody": tbody_rows,
                    },
                ],
            }
        )

    blocks.append(
        {
            "type": "paragraph",
            "class": "source-note",
            "text": (
                "Source: Bayside Family Medical Clinic Master Self-Pay Charge Schedule (Document "
                "BFMC-2025-01, approved December 12, 2024). Fees are stated in US dollars and exclude "
                "external reference laboratory pathology or hospital specialist consultations."
            ),
        }
    )

    return {
        "name": "clinic_price_list",
        "title": "Bayside Family Medical Clinic Standard Self-Pay Price List (2025)",
        "css": css,
        "blocks": blocks,
    }


def build_board_report_kpis() -> dict:
    """1-2 page A4 landscape board report with 2-row merged KPI header and lower-alpha list."""
    # Exact scaled integer definitions:
    # (name, target, actual, scale, prefix, suffix, var_prefix, var_suffix, status)
    kpi_specs = [
        ("Quarterly Revenue ($M)", 4850, 5025, 100, "$", "", "$", "", "Exceeds Target"),
        ("Gross Margin (%)", 420, 406, 10, "", "%", "", " pp", "Watch"),
        ("Adjusted EBITDA ($M)", 1120, 1165, 100, "$", "", "$", "", "On Track"),
        ("Operating Cash Flow ($M)", 980, 895, 100, "$", "", "$", "", "Action Required"),
        ("Net Revenue Retention (%)", 1120, 1145, 10, "", "%", "", " pp", "Exceeds Target"),
        ("Enterprise New Bookings ($M)", 1400, 1260, 100, "$", "", "$", "", "Watch"),
        ("On-Time Delivery Rate (%)", 975, 963, 10, "", "%", "", " pp", "Watch"),
        ("Manufacturing Plant Utilization (%)", 860, 882, 10, "", "%", "", " pp", "On Track"),
        ("Customer Support SLA Compliance (%)", 980, 991, 10, "", "%", "", " pp", "Exceeds Target"),
        ("Employee Retention Rate (%)", 940, 928, 10, "", "%", "", " pp", "Watch"),
    ]

    kpi_rows = []
    for name, target, actual, scale, pfx, sfx, vpfx, vsfx, status in kpi_specs:
        variance = actual - target
        kpi_rows.append(
            [
                {"text": name},
                {"text": fmt_scaled(target, scale, pfx, sfx), "class": "num"},
                {"text": fmt_scaled(actual, scale, pfx, sfx), "class": "num"},
                {
                    "text": fmt_scaled(
                        variance,
                        scale,
                        vpfx,
                        vsfx,
                        signed=True,
                        parens_negative=True,
                    ),
                    "class": "num",
                },
                {"text": status, "class": "status"},
            ]
        )

    rev_actual = fmt_scaled(5025, 100, "$", "M")
    rev_var = fmt_scaled(5025 - 4850, 100, "$", "M", signed=True)
    ebitda_actual = fmt_scaled(1165, 100, "$", "M")
    ocf_actual = fmt_scaled(895, 100, "$", "M")
    ocf_gap = fmt_scaled(980 - 895, 100, "$", "M")

    capex_auto = 150
    capex_test = 90
    capex_total = capex_auto + capex_test

    css = (
        """
@page {
  size: A4 landscape;
  margin: 15mm;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 0;
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  line-height: 1.4;
  color: #1a202c;
  background: #ffffff;
}
h1 {
  font-size: 16.5pt;
  color: #14365d;
  margin: 0 0 3pt 0;
}
.meta {
  font-size: 8.8pt;
  color: #4a5568;
  margin: 0 0 10pt 0;
  padding-bottom: 6pt;
  border-bottom: 1.5pt solid #14365d;
}
h2 {
  font-size: 11.5pt;
  color: #14365d;
  margin: 12pt 0 5pt 0;
  break-after: avoid;
}
p {
  margin: 0 0 8pt 0;
}
p.caption {
  font-size: 8.8pt;
  font-weight: bold;
  color: #2d3748;
  margin: 4pt 0 4pt 0;
  break-after: avoid;
}
table.kpi-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  margin: 0 0 10pt 0;
}
table.kpi-table th,
table.kpi-table td {
  border: 0.75pt solid #718096;
  padding: 4.5pt 7pt;
  vertical-align: middle;
}
table.kpi-table thead th {
  background-color: #edf2f7;
  color: #14365d;
  font-weight: bold;
  text-align: center;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
table.kpi-table td {
  text-align: left;
}
table.kpi-table td.num {
  text-align: right;
  font-family: Verdana, Arial, sans-serif;
  font-size: 8.8pt;
}
table.kpi-table td.status {
  text-align: center;
  font-weight: bold;
  font-size: 8.6pt;
}
.page-break-section {
  break-before: page;
}
ol {
  margin: 4pt 0 10pt 0;
  padding-left: 20pt;
}
li {
  margin-bottom: 6pt;
}
"""
        + BASE_LIST_CSS
    )

    blocks = [
        {
            "type": "heading",
            "level": 0,
            "text": "Northstar Industrial Systems Ltd. Q3 2025 Board KPI Report",
        },
        {
            "type": "paragraph",
            "class": "meta",
            "text": "Meeting Date: October 24, 2025 | Prepared by Office of the Chief Financial Officer | Classification: Board of Directors",
        },
        {
            "type": "heading",
            "level": 1,
            "text": "Executive Performance Overview",
        },
        {
            "type": "paragraph",
            "text": (
                f"Consolidated third-quarter revenue reached {rev_actual}, finishing {rev_var} ahead of "
                f"board plan on strong aftermarket parts demand and high plant utilization. Adjusted "
                f"EBITDA closed at {ebitda_actual}, exceeding target despite temporary freight surcharges "
                f"that compressed gross margin by 1.4 percentage points. Operating cash flow ended at "
                f"{ocf_actual}, trailing plan by {ocf_gap} due to elevated working-capital inventory "
                "held ahead of fourth-quarter turbine shipments."
            ),
        },
        {
            "type": "heading",
            "level": 1,
            "text": "Quarterly Key Performance Indicators",
        },
        {
            "type": "table",
            "classes": ["kpi-table"],
            "col_widths": ["36%", "15%", "15%", "16%", "18%"],
            "caption": {
                "text": "Table 1: Q3 2025 Consolidated KPI Results Against Approved Board Plan",
                "mode": "paragraph",
            },
            "thead": [
                [
                    {"text": "KPI", "rowspan": 2},
                    {"text": "Results", "colspan": 3},
                    {"text": "Status", "rowspan": 2},
                ],
                [
                    {"text": "Target"},
                    {"text": "Actual"},
                    {"text": "Variance"},
                ],
            ],
            "tbody": kpi_rows,
        },
        {
            "type": "container",
            "class": "page-break-section",
            "children": [
                {
                    "type": "heading",
                    "level": 1,
                    "text": "Variance Drivers and Operational Commentary",
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Enterprise new bookings trailed plan by $1.40M because two European utility "
                        "contracts slipped from late September into the second week of October. Both "
                        "agreements remain in final legal review with no competitive loss. On-time "
                        "delivery stood at 96.3% after a three-day port customs delay affected specialty "
                        "alloy forgings inbound to the Cleveland assembly facility."
                    ),
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Management expects gross margin to recover by roughly 0.9 percentage points in "
                        "Q4 as revised regional carrier contracts take effect on November 1 and safety "
                        "stock normalizes following scheduled customer acceptances."
                    ),
                },
                {
                    "type": "heading",
                    "level": 1,
                    "text": "Board Decisions and Approved Resolutions",
                },
                {
                    "type": "paragraph",
                    "text": (
                        "Following review of the Q3 financial statements and operating scorecard, the "
                        "Board of Directors formally recorded the following decisions for immediate "
                        "execution during Q4 2025:"
                    ),
                },
                {
                    "type": "list",
                    "ordered": True,
                    "style": "lower-alpha",
                    "items": [
                        (
                            f"Approve a targeted Q4 capital expenditure release of "
                            f"{fmt_scaled(capex_total, 100, '$', 'M')}, allocated as "
                            f"{fmt_scaled(capex_auto, 100, '$', 'M')} for Cleveland assembly line "
                            f"automation and {fmt_scaled(capex_test, 100, '$', 'M')} for automated "
                            "thermal-cycling test benches."
                        ),
                        (
                            "Direct the Chief Financial Officer to implement a 60-day receivables "
                            "acceleration program aimed at recovering $0.85M in operating cash flow "
                            "prior to fiscal year-end."
                        ),
                        (
                            "Authorize dual-source qualification of a secondary North American forging "
                            "supplier by December 15, 2025 to restore on-time delivery above the 97.5% "
                            "board benchmark."
                        ),
                        (
                            "Approve a retention and shift-differential adjustment for certified CNC "
                            "machinists effective November 3, 2025 to bring annual employee retention "
                            "back above 94.0%."
                        ),
                        (
                            "Schedule an interim Audit and Finance Committee checkpoint on November 21, "
                            "2025 to verify enterprise bookings closure and updated 2026 operating budgets."
                        ),
                    ],
                },
            ],
        },
    ]

    return {
        "name": "board_report_kpis",
        "title": "Northstar Industrial Systems Ltd. Q3 2025 Board KPI Report",
        "css": css,
        "blocks": blocks,
    }


def build_course_registration_form() -> dict:
    """1-page Letter registration form with borderless info table, checkboxes, signature."""
    student_fields = [
        ("Student Name:", "Elena M. Vance", "Student ID:", "WPI-2024-8841"),
        ("Academic Program:", "B.S. Computer Engineering", "Class Standing:", "Junior (Year 3)"),
        ("Faculty Advisor:", "Dr. Marcus Thorne", "Enrollment Status:", "Full-Time"),
        ("Campus Email:", "evance@westbrookpoly.edu", "Phone Number:", "(617) 555-0194"),
        ("Registration Term:", "Spring 2026", "Submission Date:", "November 14, 2025"),
    ]

    courses = [
        ("CE-310", "Digital Signal Processing and Linear Systems", 4, True),
        ("CE-324", "Embedded Microcontroller Architecture", 4, True),
        ("CS-305", "Operating Systems and Concurrency", 3, True),
        ("CS-342", "Database Management and Query Optimization", 3, False),
        ("EE-318", "Analog Circuit Analysis and Laboratory", 4, False),
        ("MA-312", "Probability and Stochastic Processes", 3, True),
        ("HU-220", "Engineering Ethics and Technology Policy", 2, True),
        ("MG-215", "Technical Project Management Fundamentals", 3, False),
    ]

    selected_courses = [c for c in courses if c[3]]
    selected_count = len(selected_courses)
    selected_credits = sum(c[2] for c in selected_courses)

    css = """
@page {
  size: letter;
  margin: 0.65in;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 0;
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  line-height: 1.4;
  color: #1a1a1a;
  background: #ffffff;
}
h1 {
  font-size: 16pt;
  color: #1a365d;
  margin: 0 0 3pt 0;
}
.form-sub {
  font-size: 8.8pt;
  color: #4a5568;
  margin: 0 0 12pt 0;
  padding-bottom: 6pt;
  border-bottom: 1.5pt solid #1a365d;
}
h2 {
  font-size: 11pt;
  color: #1a365d;
  margin: 12pt 0 6pt 0;
  break-after: avoid;
}
p {
  margin: 0 0 8pt 0;
}
table.student-info {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  border: none;
  margin-bottom: 8pt;
}
table.student-info td {
  border: none;
  padding: 3.5pt 5pt;
  vertical-align: top;
}
table.student-info td.field-label {
  font-weight: bold;
  color: #2d3748;
}
table.course-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  margin-bottom: 10pt;
}
table.course-table th,
table.course-table td {
  border: 0.75pt solid #718096;
  padding: 5pt 6pt;
  vertical-align: middle;
}
table.course-table thead th {
  background-color: #edf2f7;
  color: #1a365d;
  font-weight: bold;
  text-align: left;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
table.course-table th.center,
table.course-table td.center {
  text-align: center;
}
table.course-table td.code {
  font-family: Verdana, Arial, sans-serif;
  font-size: 8.6pt;
}
p.checkbox-line {
  margin: 0 0 7pt 0;
}
p.checkbox-line input[type="checkbox"] {
  vertical-align: middle;
  margin-right: 6pt;
}
.signature-block {
  margin-top: 18pt;
  padding-top: 8pt;
  border-top: 0.75pt solid #cbd5e0;
  break-inside: avoid;
}
.sig-line {
  font-family: "Times New Roman", Georgia, serif;
  font-size: 10.5pt;
  margin: 14pt 0 6pt 0;
}
"""

    student_rows = []
    for l1, v1, l2, v2 in student_fields:
        student_rows.append(
            [
                {"text": l1, "class": "field-label"},
                {"text": v1},
                {"text": l2, "class": "field-label"},
                {"text": v2},
            ]
        )

    course_rows = []
    for code, title, credits, is_selected in courses:
        course_rows.append(
            [
                {"text": code, "class": "code"},
                {"text": title},
                {"text": str(credits), "class": "center"},
                {
                    "checkbox": {"checked": is_selected, "kind": "input"},
                    "class": "center",
                },
            ]
        )

    blocks = [
        {
            "type": "heading",
            "level": 0,
            "text": "Westbrook Polytechnic Institute Course Registration Form",
        },
        {
            "type": "paragraph",
            "class": "form-sub",
            "text": "Office of the Registrar | Form REG-2026-SP | Submit Completed Copy Before November 21, 2025",
        },
        {
            "type": "heading",
            "level": 1,
            "text": "Student Information",
        },
        {
            "type": "table",
            "classes": ["student-info"],
            "col_widths": ["20%", "32%", "20%", "28%"],
            "thead": [],
            "tbody": student_rows,
        },
        {
            "type": "heading",
            "level": 1,
            "text": "Course Selection",
        },
        {
            "type": "paragraph",
            "text": (
                "Mark the box in the Select column for each course you wish to add to your Spring "
                "2026 schedule. Full-time students must enroll in 12 to 18 credit hours per term. "
                f"Current selection: {selected_count} courses totaling {selected_credits} credits."
            ),
        },
        {
            "type": "table",
            "classes": ["course-table"],
            "col_widths": ["16%", "58%", "13%", "13%"],
            "thead": [
                [
                    {"text": "Course code"},
                    {"text": "Title"},
                    {"text": "Credits", "class": "center"},
                    {"text": "Select", "class": "center"},
                ]
            ],
            "tbody": course_rows,
        },
        {
            "type": "heading",
            "level": 1,
            "text": "Student Declaration and Waitlist Preference",
        },
        {
            "type": "checkbox_line",
            "checked": True,
            "kind": "input",
            "text": (
                "I certify that I have satisfied all course prerequisites and discussed this "
                f"{selected_credits}-credit Spring 2026 registration plan with my assigned faculty advisor."
            ),
        },
        {
            "type": "checkbox_line",
            "checked": False,
            "kind": "input",
            "text": (
                "I authorize the Registrar to place me automatically on the department waitlist if "
                "any selected laboratory section reaches capacity prior to tuition billing."
            ),
        },
        {
            "type": "container",
            "class": "signature-block",
            "children": [
                {
                    "type": "paragraph",
                    "class": "sig-line",
                    "text": "Student Signature: ________________________    Date: ____________",
                },
                {
                    "type": "paragraph",
                    "class": "sig-line",
                    "text": "Advisor Approval: ________________________    Date: ____________",
                },
            ],
        },
    ]

    return {
        "name": "course_registration_form",
        "title": "Westbrook Polytechnic Institute Course Registration Form",
        "css": css,
        "blocks": blocks,
    }


def build_quarterly_tax_summary() -> dict:
    """2-page A4 tax summary with h2/h3, multi-paragraph cells, colspan 2 subtotal, ol."""
    taxable_income_cents = 64200000  # $642,000.00
    fed_income_cents = taxable_income_cents * 21 // 100  # $134,820.00
    state_excise_cents = 2465000  # $24,650.00
    fica_wages_cents = 118500000  # $1,185,000.00
    fica_ss_cents = fica_wages_cents * 62 // 1000  # $73,470.00
    medicare_wages_cents = 142000000  # $1,420,000.00
    medicare_cents = medicare_wages_cents * 145 // 10000  # $20,590.00
    unemployment_cents = 384000  # $3,840.00
    local_assess_cents = 843000  # $8,430.00

    gross_lines = [
        (
            "1",
            [
                (
                    "Quarterly estimated federal corporate income tax at the 21.0% statutory rate "
                    f"on Q3 adjusted taxable income of {fmt_cents(taxable_income_cents)}."
                ),
                (
                    "Calculated under the annualized income installment method per IRC Section "
                    "6655(e) using closed general-ledger trial balances through September 30, 2025."
                ),
            ],
            fed_income_cents,
        ),
        (
            "2",
            [
                (
                    "Multi-state apportioned corporate excise and franchise tax across California, "
                    "Texas, and Illinois single-sales-factor nexus jurisdictions."
                )
            ],
            state_excise_cents,
        ),
        (
            "3",
            [
                (
                    "Employer matching Social Security (OASDI) tax at 6.2% on "
                    f"{fmt_cents(fica_wages_cents)} of Q3 eligible employee wages below the annual wage cap."
                ),
                (
                    "Excludes senior management wages that surpassed the 2025 statutory Social "
                    "Security wage base during Q1 and Q2 payroll cycles."
                ),
            ],
            fica_ss_cents,
        ),
        (
            "4",
            [
                (
                    "Employer matching Medicare payroll tax at 1.45% applied to total Q3 covered "
                    f"gross payroll of {fmt_cents(medicare_wages_cents)}."
                )
            ],
            medicare_cents,
        ),
        (
            "5",
            [
                (
                    "Quarterly federal (FUTA) and state (SUTA) unemployment insurance obligations "
                    "for newly onboarded production technicians and warehouse staff."
                )
            ],
            unemployment_cents,
        ),
        (
            "6",
            [
                (
                    "Municipal business gross receipts levy and county tangible personal property "
                    "installment for the Oakridge precision machining facility."
                ),
                (
                    "Reflects the approved 2025 industrial equipment abatement credit of $1,250.00 "
                    "issued by the county assessor on August 12, 2025."
                ),
            ],
            local_assess_cents,
        ),
    ]

    gross_subtotal_cents = sum(amt for _, _, amt in gross_lines)
    rd_credit_cents = -1420000  # ($14,200.00)
    prior_overpay_cents = -960000  # ($9,600.00)
    total_credits_cents = -(rd_credit_cents + prior_overpay_cents)  # $23,800.00
    net_due_cents = gross_subtotal_cents + rd_credit_cents + prior_overpay_cents

    tax_tbody = []
    for line_no, paragraphs, amount_cents in gross_lines:
        cell_desc = {"paragraphs": paragraphs} if len(paragraphs) > 1 else {"text": paragraphs[0]}
        tax_tbody.append(
            [
                {"text": line_no, "class": "center"},
                cell_desc,
                {"text": fmt_cents(amount_cents), "class": "num"},
            ]
        )

    tax_tbody.append(
        {
            "class": "subtotal-row",
            "cells": [
                {
                    "text": "Subtotal: Q3 Gross Tax Liability (Lines 1 through 6)",
                    "colspan": 2,
                    "class": "subtotal-label",
                },
                {"text": fmt_cents(gross_subtotal_cents), "class": "num subtotal-amt"},
            ],
        }
    )

    tax_tbody.append(
        [
            {"text": "7", "class": "center"},
            {
                "text": (
                    "Less: Section 41 federal research and development credit carryforward "
                    "applied against Q3 corporate income tax."
                )
            },
            {"text": fmt_cents(rd_credit_cents), "class": "num"},
        ]
    )
    tax_tbody.append(
        [
            {"text": "8", "class": "center"},
            {
                "text": (
                    "Less: Confirmed Q2 2025 EFTPS estimated tax overpayment carried forward "
                    "per Form 1120-W reconciliation."
                )
            },
            {"text": fmt_cents(prior_overpay_cents), "class": "num"},
        ]
    )
    tax_tbody.append(
        {
            "class": "total-row",
            "cells": [
                {
                    "text": "Net Q3 Tax Remittance Due (Subtotal less Lines 7 and 8)",
                    "colspan": 2,
                    "class": "subtotal-label",
                },
                {"text": fmt_cents(net_due_cents), "class": "num subtotal-amt"},
            ],
        }
    )

    css = (
        """
@page {
  size: A4;
  margin: 18mm;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  padding: 0;
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.2pt;
  line-height: 1.4;
  color: #1a202c;
  background: #ffffff;
}
h1 {
  font-size: 16pt;
  color: #1b365d;
  margin: 0 0 3pt 0;
}
.meta {
  font-size: 8.6pt;
  color: #4a5568;
  margin: 0 0 10pt 0;
  padding-bottom: 6pt;
  border-bottom: 1.5pt solid #1b365d;
}
h2 {
  font-size: 11.4pt;
  color: #1b365d;
  margin: 12pt 0 5pt 0;
  break-after: avoid;
}
h3 {
  font-size: 9.8pt;
  color: #2c5282;
  margin: 8pt 0 4pt 0;
  break-after: avoid;
}
p {
  margin: 0 0 7pt 0;
}
table.tax-table {
  width: 100%;
  border-collapse: collapse;
  table-layout: fixed;
  margin: 4pt 0 6pt 0;
}
table.tax-table caption {
  caption-side: top;
  text-align: left;
  font-size: 8.8pt;
  font-weight: bold;
  color: #2d3748;
  margin-bottom: 4pt;
  break-after: avoid;
}
table.tax-table th,
table.tax-table td {
  border: 0.75pt solid #718096;
  padding: 4.5pt 6pt;
  vertical-align: top;
}
table.tax-table thead th {
  background-color: #edf2f7;
  color: #1b365d;
  font-weight: bold;
  text-align: left;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
table.tax-table th.center,
table.tax-table td.center {
  text-align: center;
}
table.tax-table th.num,
table.tax-table td.num {
  text-align: right;
  font-family: Verdana, Arial, sans-serif;
  font-size: 8.6pt;
  white-space: nowrap;
}
table.tax-table td p {
  margin: 0 0 4pt 0;
}
table.tax-table td p:last-child {
  margin-bottom: 0;
}
table.tax-table tr.subtotal-row td {
  background-color: #f7fafc;
  font-weight: bold;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
table.tax-table tr.total-row td {
  background-color: #ebf4ff;
  font-weight: bold;
  color: #1b365d;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
p.note {
  font-size: 8.6pt;
  color: #2d3748;
  margin: 4pt 0 12pt 0;
}
ol {
  margin: 4pt 0 10pt 0;
  padding-left: 20pt;
}
li {
  margin-bottom: 5pt;
}
"""
        + BASE_LIST_CSS
    )

    blocks = [
        {
            "type": "heading",
            "level": 0,
            "text": "Meridian Precision Components Inc. Q3 2025 Quarterly Tax Summary",
        },
        {
            "type": "paragraph",
            "class": "meta",
            "text": "Employer Identification Number: 47-3920184 | Tax Period: July 1, 2025 to September 30, 2025 | Filing Deadline: October 15, 2025",
        },
        {
            "type": "heading",
            "level": 1,
            "text": "Reporting Period Overview",
        },
        {
            "type": "paragraph",
            "text": (
                "This summary consolidates federal corporate income tax installments, multi-state "
                "excise accruals, employer payroll taxes, and municipal facility assessments for "
                f"Q3 2025. Total gross quarterly tax liability equals {fmt_cents(gross_subtotal_cents)}. "
                f"After applying {fmt_cents(total_credits_cents)} in verified tax credits and prior-quarter "
                f"overpayments, the net remittance payable is {fmt_cents(net_due_cents)}."
            ),
        },
        {
            "type": "heading",
            "level": 2,
            "text": "Accounting Basis and Nexus Footprint",
        },
        {
            "type": "paragraph",
            "text": (
                "Meridian Precision Components Inc. reports on a calendar-year accrual basis. "
                "Manufacturing operations remain headquartered in Ohio, with economic sales nexus "
                "established in California, Texas, and Illinois. Payroll tax computations reconcile "
                "directly to bi-weekly payroll registers closed on September 26, 2025."
            ),
        },
        {
            "type": "heading",
            "level": 2,
            "text": "Taxable Income Adjustments",
        },
        {
            "type": "paragraph",
            "text": (
                "Quarterly taxable income incorporates bonus depreciation on two five-axis CNC "
                "machining centers placed in service during August 2025 and excludes nondeductible "
                "client entertainment expenses recorded in general ledger account 6410."
            ),
        },
        {
            "type": "heading",
            "level": 1,
            "text": "Quarterly Tax Computation Schedule",
        },
        {
            "type": "table",
            "classes": ["tax-table"],
            "col_widths": ["9%", "73%", "18%"],
            "caption": {
                "text": "Table 1: Q3 2025 Federal, State, Payroll, and Local Tax Computation",
                "mode": "element",
            },
            "thead": [
                [
                    {"text": "Line", "class": "center"},
                    {"text": "Description"},
                    {"text": "Amount", "class": "num"},
                ]
            ],
            "tbody": tax_tbody,
        },
        {
            "type": "paragraph",
            "class": "note",
            "text": (
                "Note: All figures are stated in US dollars on an accrual basis as of September 30, "
                "2025. Electronic tax payments must be initiated before 5:00 PM Eastern Time on "
                "October 14, 2025 to guarantee same-day settlement on the October 15 statutory due date."
            ),
        },
        {
            "type": "heading",
            "level": 1,
            "text": "Quarterly Filing and Remittance Procedures",
        },
        {
            "type": "heading",
            "level": 2,
            "text": "Internal Controller Sign-Off Requirements",
        },
        {
            "type": "paragraph",
            "text": (
                "Before releasing electronic transfers, the Corporate Controller and External Tax "
                "Director must verify that payroll tax lines agree with draft Form 941 totals and "
                "that state apportionment worksheets match audited Q3 customer shipment logs."
            ),
        },
        {
            "type": "heading",
            "level": 2,
            "text": "Sequential Filing Steps",
        },
        {
            "type": "list",
            "ordered": True,
            "style": "decimal",
            "items": [
                (
                    "Export the finalized Q3 2025 trial balance and lock sub-ledger posting periods "
                    "in the ERP system to prevent retroactive journal entries."
                ),
                (
                    "Reconcile Lines 3 through 5 against third-party payroll provider Form 941 "
                    "Schedule B deposit reports and confirm zero prior-deposit discrepancies."
                ),
                (
                    "Obtain written dual approval from the Corporate Controller and Vice President "
                    f"of Finance for the net remittance voucher of {fmt_cents(net_due_cents)}."
                ),
                (
                    "Initiate the federal corporate estimated installment (Line 1 net of Lines 7 "
                    "and 8) and employer payroll settlements through the IRS EFTPS portal."
                ),
                (
                    "Submit state corporate excise vouchers and electronic funds transfers to the "
                    "California Franchise Tax Board, Texas Comptroller, and Illinois Department of Revenue."
                ),
                (
                    "Remit the Oakridge municipal business assessment and county property installment "
                    "through the county treasurer online ACH system."
                ),
                (
                    "Archive all payment confirmation numbers, stamped return PDFs, and bank debit "
                    "advices in the Compliance Tax Vault under folder FY2025-Q3."
                ),
            ],
        },
        {
            "type": "heading",
            "level": 2,
            "text": "Record Retention and Audit Readiness",
        },
        {
            "type": "paragraph",
            "text": (
                "Under Meridian corporate retention policy, all quarterly tax workpapers, EFTPS "
                "acknowledgment receipts, and research credit substantiation files must be preserved "
                "in read-only archival storage for at least seven years from the filing date."
            ),
        },
    ]

    return {
        "name": "quarterly_tax_summary",
        "title": "Meridian Precision Components Inc. Q3 2025 Quarterly Tax Summary",
        "css": css,
        "blocks": blocks,
    }


BUILDERS = (
    build_tenant_newsletter,
    build_clinic_price_list,
    build_board_report_kpis,
    build_course_registration_form,
    build_quarterly_tax_summary,
)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_u.py OUTPUT_DIR\n")
        return 1

    out_dir = pathlib.Path(argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    for builder in BUILDERS:
        spec = builder()
        html_text, truth = render_document(spec)
        name = spec["name"]

        html_path = out_dir / f"{name}.html"
        truth_path = out_dir / f"{name}.truth.json"

        html_path.write_text(html_text, encoding="utf-8")
        with truth_path.open("w", encoding="utf-8") as f:
            json.dump(truth, f, ensure_ascii=False, indent=1)
            f.write("\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
