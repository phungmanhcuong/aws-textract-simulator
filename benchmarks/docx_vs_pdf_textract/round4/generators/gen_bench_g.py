#!/usr/bin/env python3
"""Generate realistic self-contained HTML test documents and matching JSON ground truth.

Usage:
    python gen_bench_g.py OUTPUT_DIR
"""

import html
import json
import pathlib
import sys


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def collapse_ws(text: str) -> str:
    return " ".join(text.split())


def fmt_cents(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"


def fmt_usd(dollars: int) -> str:
    sign = "-" if dollars < 0 else ""
    return f"{sign}${abs(dollars):,}"


class DocumentBuilder:
    """Builds self-contained HTML and matching ground truth from one data stream."""

    def __init__(self, name: str, doc_title: str, css: str) -> None:
        self.name = name
        self.doc_title = doc_title
        self.css = css
        self.body_parts: list[str] = []
        self.headings: list[dict] = []
        self.list_items: list[dict] = []
        self.tables: list[dict] = []
        self.checkboxes: list[dict] = []

    def heading(self, level: int, text: str) -> None:
        if level not in (0, 1, 2):
            raise ValueError(f"Unsupported heading level: {level}")
        clean = collapse_ws(text)
        self.headings.append({"text": clean, "level": level})
        tag = f"h{level + 1}"
        self.body_parts.append(f"<{tag}>{esc(clean)}</{tag}>")

    def p(self, text: str, cls: str | None = None) -> None:
        cls_attr = f' class="{esc(cls)}"' if cls else ""
        self.body_parts.append(f"<p{cls_attr}>{esc(text)}</p>")

    def kv_paragraph(self, label: str, value: str, cls: str | None = None) -> None:
        cls_attr = f' class="{esc(cls)}"' if cls else ""
        self.body_parts.append(
            f"<p{cls_attr}><b>{esc(label)}:</b> {esc(value)}</p>"
        )

    def div_lines(self, lines: list[tuple[str, str | None]], cls: str) -> None:
        inner = []
        for text, line_cls in lines:
            l_attr = f' class="{esc(line_cls)}"' if line_cls else ""
            inner.append(f"  <div{l_attr}>{esc(text)}</div>")
        self.body_parts.append(
            f'<div class="{esc(cls)}">\n' + "\n".join(inner) + "\n</div>"
        )

    def open_div(self, cls: str) -> None:
        self.body_parts.append(f'<div class="{esc(cls)}">')

    def close_div(self) -> None:
        self.body_parts.append("</div>")

    def _emit_checkbox(self, checked: bool, kind: str, in_table: bool) -> str:
        if kind not in ("input", "glyph"):
            raise ValueError(f"Unsupported checkbox kind: {kind}")
        self.checkboxes.append(
            {
                "checked": bool(checked),
                "in_table": bool(in_table),
                "kind": kind,
            }
        )
        if kind == "input":
            return '<input type="checkbox" checked>' if checked else '<input type="checkbox">'
        return "\u2612" if checked else "\u2610"

    def checkbox_paragraph(
        self, checked: bool, kind: str, text: str, cls: str = "cb-line"
    ) -> None:
        cb_html = self._emit_checkbox(checked=checked, kind=kind, in_table=False)
        self.body_parts.append(f'<p class="{esc(cls)}">{cb_html} {esc(text)}</p>')

    def _render_list(
        self,
        items: list,
        ordered: bool = False,
        list_style: str | None = None,
        indent: int = 0,
    ) -> str:
        pad = " " * indent
        tag = "ol" if ordered else "ul"
        cls_attr = ""
        if ordered and list_style == "lower-alpha":
            cls_attr = ' class="alpha"'
        lines = [f"{pad}<{tag}{cls_attr}>"]
        for idx, item in enumerate(items, start=1):
            if isinstance(item, str):
                text = item
                sublist = None
            else:
                text = item["text"]
                sublist = item.get("children")

            if not ordered:
                label = None
            elif list_style == "lower-alpha":
                label = f"{chr(ord('a') + idx - 1)}."
            else:
                label = f"{idx}."

            clean = collapse_ws(text)
            self.list_items.append({"text": clean, "label": label})

            if sublist:
                sub_html = self._render_list(
                    sublist["items"],
                    ordered=sublist.get("ordered", False),
                    list_style=sublist.get("list_style"),
                    indent=indent + 4,
                )
                lines.append(f"{pad}  <li>{esc(clean)}\n{sub_html}\n{pad}  </li>")
            else:
                lines.append(f"{pad}  <li>{esc(clean)}</li>")
        lines.append(f"{pad}</{tag}>")
        return "\n".join(lines)

    def add_list(
        self,
        items: list,
        ordered: bool = False,
        list_style: str | None = None,
    ) -> None:
        self.body_parts.append(
            self._render_list(items, ordered=ordered, list_style=list_style)
        )

    def table(
        self,
        head_rows: list,
        body_rows: list,
        caption: str | None = None,
        caption_mode: str = "tag",
        table_cls: str | None = None,
        col_widths: list[str] | None = None,
    ) -> None:
        all_specs = [("head", r) for r in head_rows] + [("body", r) for r in body_rows]
        num_rows = len(all_specs)

        grid_map: dict[tuple[int, int], str | None] = {}
        merges: list[list[int]] = []
        max_cols = 0

        rendered_head: list[str] = []
        rendered_body: list[str] = []

        for r_idx, (section, row_spec) in enumerate(all_specs):
            if isinstance(row_spec, dict):
                row_cells = row_spec["cells"]
                row_cls = row_spec.get("cls")
            else:
                row_cells = row_spec
                row_cls = None

            cell_tag = "th" if section == "head" else "td"
            c_idx = 0
            tr_cells: list[str] = []

            for raw_cell in row_cells:
                while (r_idx, c_idx) in grid_map:
                    c_idx += 1

                if isinstance(raw_cell, dict):
                    text = raw_cell.get("text", "")
                    rs = int(raw_cell.get("rowspan", 1))
                    cs = int(raw_cell.get("colspan", 1))
                    cell_cls = raw_cell.get("cls")
                    bold = bool(raw_cell.get("bold", False))
                    cb = raw_cell.get("checkbox")
                else:
                    text = str(raw_cell)
                    rs = 1
                    cs = 1
                    cell_cls = None
                    bold = False
                    cb = None

                clean_text = collapse_ws(text)

                if rs > 1 or cs > 1:
                    merges.append([r_idx, c_idx, rs, cs])

                for dr in range(rs):
                    for dc in range(cs):
                        pos = (r_idx + dr, c_idx + dc)
                        if pos in grid_map:
                            raise ValueError(f"Overlapping table merge at {pos}")
                        grid_map[pos] = clean_text if (dr == 0 and dc == 0) else None

                max_cols = max(max_cols, c_idx + cs)

                parts: list[str] = []
                if cb is not None:
                    parts.append(
                        self._emit_checkbox(
                            checked=cb["checked"],
                            kind=cb["kind"],
                            in_table=True,
                        )
                    )
                if clean_text:
                    escaped = esc(clean_text)
                    parts.append(f"<strong>{escaped}</strong>" if bold else escaped)
                inner_html = " ".join(parts)

                attrs: list[str] = []
                if cell_cls:
                    attrs.append(f'class="{esc(cell_cls)}"')
                if rs > 1:
                    attrs.append(f'rowspan="{rs}"')
                if cs > 1:
                    attrs.append(f'colspan="{cs}"')
                attr_str = (" " + " ".join(attrs)) if attrs else ""
                tr_cells.append(f"      <{cell_tag}{attr_str}>{inner_html}</{cell_tag}>")

                c_idx += cs

            row_cls_attr = f' class="{esc(row_cls)}"' if row_cls else ""
            tr_html = f"    <tr{row_cls_attr}>\n" + "\n".join(tr_cells) + "\n    </tr>"
            if section == "head":
                rendered_head.append(tr_html)
            else:
                rendered_body.append(tr_html)

        cells_grid: list[list[str | None]] = []
        for r in range(num_rows):
            row_out: list[str | None] = []
            for c in range(max_cols):
                if (r, c) not in grid_map:
                    raise ValueError(f"Non-rectangular table {self.name}: missing cell ({r}, {c})")
                row_out.append(grid_map[(r, c)])
            cells_grid.append(row_out)

        clean_caption = collapse_ws(caption) if caption is not None else None
        self.tables.append(
            {
                "caption": clean_caption,
                "header_rows": len(head_rows),
                "cells": cells_grid,
                "merges": merges,
            }
        )

        if clean_caption is not None and caption_mode == "p":
            self.body_parts.append(f'<p class="caption">{esc(clean_caption)}</p>')

        t_cls_attr = f' class="{esc(table_cls)}"' if table_cls else ""
        t_lines = [f"<table{t_cls_attr}>"]
        if clean_caption is not None and caption_mode == "tag":
            t_lines.append(f"  <caption>{esc(clean_caption)}</caption>")
        if col_widths:
            t_lines.append("  <colgroup>")
            for w in col_widths:
                t_lines.append(f'    <col style="width: {esc(w)};">')
            t_lines.append("  </colgroup>")
        if rendered_head:
            t_lines.append("  <thead>")
            t_lines.extend(rendered_head)
            t_lines.append("  </thead>")
        if rendered_body:
            t_lines.append("  <tbody>")
            t_lines.extend(rendered_body)
            t_lines.append("  </tbody>")
        t_lines.append("</table>")
        self.body_parts.append("\n".join(t_lines))

    def render_html(self) -> str:
        body = "\n\n".join(self.body_parts)
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '  <meta charset="utf-8">\n'
            f"  <title>{esc(self.doc_title)}</title>\n"
            "  <style>\n"
            f"{self.css}\n"
            "  </style>\n"
            "</head>\n"
            "<body>\n"
            f"{body}\n"
            "</body>\n"
            "</html>\n"
        )

    def truth_dict(self) -> dict:
        return {
            "document": f"{self.name}.pdf",
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
        }


def build_freight_invoice() -> DocumentBuilder:
    css = """\
@page {
  size: A4;
  margin: 16mm 15mm 20mm 15mm;
  @bottom-right {
    content: "Page " counter(page) " of " counter(pages);
    font-family: Arial, Helvetica, sans-serif;
    font-size: 9pt;
    color: #555555;
  }
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  line-height: 1.35;
  color: #1f2933;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.company-block {
  border-bottom: 2px solid #1b365d;
  padding-bottom: 8px;
  margin-bottom: 12px;
}
.company-name {
  font-size: 14pt;
  font-weight: bold;
  color: #1b365d;
}
.company-detail {
  font-size: 8.5pt;
  color: #4a5568;
}
h1 {
  font-size: 16pt;
  color: #1b365d;
  margin: 0 0 10px 0;
}
table {
  width: 100%;
  border-collapse: collapse;
}
table.meta-table {
  width: 62%;
  margin-bottom: 14px;
}
table.meta-table td {
  border: none;
  padding: 2.5px 8px 2.5px 0;
  vertical-align: top;
}
table.meta-table td.lbl {
  font-weight: bold;
  width: 28%;
  color: #334e68;
}
table.bordered {
  margin-bottom: 14px;
}
table.bordered thead {
  display: table-header-group;
}
table.bordered tr {
  break-inside: avoid;
  page-break-inside: avoid;
}
table.bordered th,
table.bordered td {
  border: 1px solid #8a99ad;
  padding: 5.5px 7px;
  vertical-align: top;
}
table.bordered th {
  background-color: #e6eef7;
  color: #102a43;
  font-weight: bold;
  text-align: left;
}
table.totals {
  margin-top: 8px;
  margin-bottom: 14px;
  break-inside: avoid;
  page-break-inside: avoid;
}
table.totals th,
table.totals td {
  border: 1px solid #8a99ad;
  padding: 5.5px 7px;
}
table.totals th {
  background-color: #f0f4f8;
  color: #102a43;
  text-align: left;
}
table.totals tr.grand-total td {
  background-color: #e6eef7;
  font-size: 10pt;
}
.num {
  text-align: right;
  white-space: nowrap;
}
.center {
  text-align: center;
}
p.payment {
  margin-top: 10px;
  padding: 9px 11px;
  background-color: #f7f9fc;
  border: 1px solid #cbd5e1;
  font-size: 9pt;
  break-inside: avoid;
  page-break-inside: avoid;
}"""

    doc = DocumentBuilder("freight_invoice", "Freight Invoice INV-2025-08419", css)

    doc.div_lines(
        [
            ("Meridian Global Freight Inc.", "company-name"),
            ("420 Harbor Parkway, Suite 310, Newark, NJ 07105, USA", "company-detail"),
            ("Tel: +1 (973) 555-0148 | Billing: billing@meridianfreight.example | EIN: 42-8190432", "company-detail"),
        ],
        cls="company-block",
    )

    doc.heading(0, "Freight Invoice")

    meta_rows = [
        [{"text": "Invoice No.", "cls": "lbl"}, "INV-2025-08419"],
        [{"text": "Date", "cls": "lbl"}, "2025-10-14"],
        [{"text": "Due date", "cls": "lbl"}, "2025-11-13"],
        [{"text": "Customer", "cls": "lbl"}, "Alderbrook Industrial Supply Co. (Acct #AIS-4402)"],
    ]
    doc.table(head_rows=[], body_rows=meta_rows, table_cls="meta-table")

    # 30 shipment lines: weights are multiples of 5 kg, rates are multiples of 5 cents,
    # guaranteeing exact integer cent amounts and an exact 8.0% fuel surcharge.
    shipments = [
        ("Hydraulic Control Valve Assemblies — Pallet A1", 180, 240),
        ("CNC Machined Aluminum Housings — Crate 02", 240, 225),
        ("Industrial Pressure Transmitters — Boxed Lot", 65, 340),
        ("Stainless Steel Flange Kits (316L) — Pallet B1", 310, 195),
        ("Brushless Servo Motors 2.4 kW — Crate 05", 195, 260),
        ("Rotary Screw Compressor Spare Filters — Carton Set", 85, 310),
        ("Reinforced Braided Hydraulic Hose Reels", 220, 215),
        ("High-Torque Planetary Gearboxes — Crate 08", 275, 235),
        ("PLC Expansion I/O Modules — Anti-Static Cases", 45, 420),
        ("Heavy-Duty Conveyor Roller Bearings — Pallet C2", 340, 185),
        ("Pneumatic Solenoid Manifold Blocks", 95, 290),
        ("Precision Ground Linear Guide Rails (2.5m)", 260, 250),
        ("Variable Frequency Drive Enclosures — Crate 11", 210, 245),
        ("Heat Exchanger Titanium Plate Packs", 165, 280),
        ("Industrial Ethernet Managed Switches", 55, 390),
        ("Cast Iron Centrifugal Pump Casings — Pallet D1", 390, 175),
        ("Calibration Torque Wrench Sets — Hard Cases", 70, 355),
        ("Thermal Imaging Inspection Cameras — Foam Crate", 40, 450),
        ("Epoxy Coated Cable Tray Sections — Bundle 19", 290, 190),
        ("Three-Phase Isolation Transformers — Skid 20", 350, 205),
        ("Ultrasonic Flow Meter Sensors — Boxed Units", 60, 365),
        ("Hardened Alloy Drive Chains — Steel Drums", 285, 200),
        ("Automated Lubrication Reservoir Units", 135, 270),
        ("Silicone High-Temp Gasket Sheets — Pallet E3", 115, 265),
        ("Explosion-Proof Junction Boxes — Crate 25", 175, 255),
        ("Digital Panel Power Analyzers — Carton Lot", 50, 410),
        ("Stainless Steel Sanitary Ball Valves", 155, 275),
        ("Magnetic Particle Brake Assemblies — Skid 28", 230, 230),
        ("Laser Distance Measurement Modules", 45, 430),
        ("Vibration Isolation Mounting Pads — Pallet F1", 250, 195),
    ]
    assert len(shipments) == 30

    shipment_head = [
        [
            {"text": "Line", "cls": "center"},
            "Description",
            {"text": "Weight kg", "cls": "num"},
            {"text": "Rate", "cls": "num"},
            {"text": "Amount", "cls": "num"},
        ]
    ]
    shipment_body = []
    total_weight = 0
    subtotal_cents = 0
    for idx, (desc, weight_kg, rate_cents) in enumerate(shipments, start=1):
        amount_cents = weight_kg * rate_cents
        total_weight += weight_kg
        subtotal_cents += amount_cents
        shipment_body.append(
            [
                {"text": str(idx), "cls": "center"},
                desc,
                {"text": f"{weight_kg:,}", "cls": "num"},
                {"text": fmt_cents(rate_cents), "cls": "num"},
                {"text": fmt_cents(amount_cents), "cls": "num"},
            ]
        )

    doc.table(
        head_rows=shipment_head,
        body_rows=shipment_body,
        table_cls="bordered",
        col_widths=["7%", "53%", "13%", "12%", "15%"],
    )

    assert (subtotal_cents * 8) % 100 == 0
    fuel_cents = (subtotal_cents * 8) // 100
    customs_cents = 34500
    total_due_cents = subtotal_cents + fuel_cents + customs_cents

    totals_head = [
        [
            {"text": "Code", "cls": "center"},
            "Charge Summary",
            {"text": "Basis", "cls": "num"},
            {"text": "Rate", "cls": "num"},
            {"text": "Amount", "cls": "num"},
        ]
    ]
    totals_body = [
        [
            {"text": "FRT", "cls": "center"},
            "Freight Charges Subtotal (30 lines)",
            {"text": f"{total_weight:,} kg", "cls": "num"},
            {"text": "Itemized", "cls": "num"},
            {"text": fmt_cents(subtotal_cents), "cls": "num"},
        ],
        [
            {"text": "FSC", "cls": "center"},
            "Fuel Surcharge",
            {"text": fmt_cents(subtotal_cents), "cls": "num"},
            {"text": "8.0%", "cls": "num"},
            {"text": fmt_cents(fuel_cents), "cls": "num"},
        ],
        [
            {"text": "CUS", "cls": "center"},
            "Customs Clearance and Documentation Fee",
            {"text": "1 entry", "cls": "num"},
            {"text": fmt_cents(customs_cents), "cls": "num"},
            {"text": fmt_cents(customs_cents), "cls": "num"},
        ],
        {
            "cls": "grand-total",
            "cells": [
                {"text": "Total due", "colspan": 4, "bold": True, "cls": "num"},
                {"text": fmt_cents(total_due_cents), "bold": True, "cls": "num"},
            ],
        },
    ]

    doc.table(
        head_rows=totals_head,
        body_rows=totals_body,
        table_cls="totals",
        col_widths=["7%", "53%", "13%", "12%", "15%"],
    )

    doc.p(
        f"Payment Instructions: Please remit {fmt_cents(total_due_cents)} in USD by 2025-11-13 via ACH or wire transfer "
        "to First Harbor Commercial Bank, Routing No. 021000089, Account No. 8842-1903-4417, SWIFT FHCBUS33. "
        "Include Invoice No. INV-2025-08419 in the payment reference and email remittance advice to "
        "billing@meridianfreight.example. Late balances accrue interest at 1.5% per month.",
        cls="payment",
    )

    return doc


def build_clinic_intake() -> DocumentBuilder:
    css = """\
@page {
  size: letter;
  margin: 0.6in 0.65in;
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  line-height: 1.38;
  color: #1a202c;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.clinic-banner {
  border-bottom: 2px solid #2b6cb0;
  padding-bottom: 6px;
  margin-bottom: 10px;
}
.clinic-name {
  font-size: 13pt;
  font-weight: bold;
  color: #2b6cb0;
}
.clinic-sub {
  font-size: 8.5pt;
  color: #4a5568;
}
h1 {
  font-size: 15.5pt;
  color: #1a365d;
  margin: 0 0 10px 0;
}
h2 {
  font-size: 11.5pt;
  color: #2b6cb0;
  border-bottom: 1px solid #cbd5e0;
  padding-bottom: 3px;
  margin: 14px 0 8px 0;
}
p {
  margin: 0 0 5px 0;
}
p.kv {
  margin: 0 0 3.5px 0;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 6px 0 10px 0;
}
thead {
  display: table-header-group;
}
tr {
  break-inside: avoid;
  page-break-inside: avoid;
}
th, td {
  border: 1px solid #a0aec0;
  padding: 4.5px 7px;
  vertical-align: middle;
}
th {
  background-color: #ebf4ff;
  color: #1a365d;
  text-align: left;
  font-weight: bold;
}
.cb-cell {
  text-align: center;
  width: 11%;
}
.glyph-cell {
  text-align: center;
  font-size: 12pt;
  width: 14%;
}
input[type="checkbox"] {
  margin: 0;
  vertical-align: middle;
}
p.cb-line {
  margin: 6px 0;
}
p.consent {
  margin: 6px 0 10px 0;
  text-align: left;
}
p.signature {
  margin-top: 22px;
  font-size: 10pt;
  white-space: pre-wrap;
}"""

    doc = DocumentBuilder("clinic_intake", "New Patient Medical Intake Form", css)

    doc.div_lines(
        [
            ("Westside Family Medical Clinic", "clinic-name"),
            ("1480 Cedar Avenue, Suite 200, Portland, OR 97205 | Tel: (503) 555-0194 | Fax: (503) 555-0199", "clinic-sub"),
        ],
        cls="clinic-banner",
    )

    doc.heading(0, "New Patient Medical Intake Form")

    doc.heading(1, "Patient Information")
    patient_fields = [
        ("Full Name", "Margaret Ellen Holloway"),
        ("Date of Birth", "1978-04-22"),
        ("Legal Sex", "Female"),
        ("Primary Phone", "(503) 555-0142"),
        ("Email Address", "m.holloway@example.org"),
        ("Home Address", "2714 NW Thurman Street, Portland, OR 97210"),
        ("Emergency Contact", "David Holloway (Spouse) — (503) 555-0188"),
        ("Insurance Plan", "Pacific Northwest Health PPO — Policy #PNW-7749201"),
    ]
    for label, value in patient_fields:
        doc.kv_paragraph(label, value, cls="kv")

    doc.heading(1, "Medical History")
    doc.p("Check Yes or No for each medical condition or history item listed below.")

    conditions = [
        ("Hypertension (High Blood Pressure)", True),
        ("Type 1 or Type 2 Diabetes", False),
        ("Asthma or Reactive Airway Disease", True),
        ("Coronary Artery Disease", False),
        ("Hypothyroidism or Thyroid Disorder", True),
        ("Chronic Migraine Headaches", False),
        ("Seasonal Allergic Rhinitis", True),
        ("Osteoarthritis or Joint Disorder", False),
        ("Gastroesophageal Reflux Disease (GERD)", False),
        ("History of Kidney Stones", False),
        ("Obstructive Sleep Apnea", False),
        ("Iron-Deficiency Anemia", True),
        ("Prior Inpatient Surgery (Last 10 Years)", True),
        ("History of Blood Clots (DVT / PE)", False),
        ("Current Tobacco or Nicotine Use", False),
        ("Autoimmune or Connective Tissue Disorder", False),
    ]

    mh_head = [
        [
            "Condition",
            {"text": "Yes", "cls": "cb-cell"},
            {"text": "No", "cls": "cb-cell"},
        ]
    ]
    mh_body = []
    for cond_name, has_cond in conditions:
        mh_body.append(
            [
                cond_name,
                {
                    "text": "",
                    "cls": "cb-cell",
                    "checkbox": {"checked": has_cond, "kind": "input"},
                },
                {
                    "text": "",
                    "cls": "cb-cell",
                    "checkbox": {"checked": not has_cond, "kind": "input"},
                },
            ]
        )

    doc.table(head_rows=mh_head, body_rows=mh_body, col_widths=["78%", "11%", "11%"])

    doc.heading(1, "Allergies and Adverse Reactions")
    doc.p("Marked boxes indicate confirmed allergy status for each substance listed below.")

    allergies = [
        ("Penicillin / Amoxicillin", True, "Generalized hives and mild facial flushing"),
        ("Sulfonamide Antibiotics", False, "No known reaction"),
        ("Natural Rubber Latex", True, "Contact dermatitis on hands"),
        ("Peanuts and Tree Nuts", False, "No known reaction"),
        ("Shellfish", False, "No known reaction"),
        ("Aspirin / NSAIDs", False, "No known reaction"),
        ("Iodinated Contrast Media", True, "Transient nausea and skin rash in 2019"),
        ("Codeine / Opioid Analgesics", False, "No known reaction"),
        ("Medical Adhesive Tape", True, "Local redness after prolonged wear"),
    ]

    allergy_head = [
        [
            "Allergen",
            {"text": "Confirmed", "cls": "glyph-cell"},
            {"text": "No Reaction", "cls": "glyph-cell"},
            "Observed Reaction / Notes",
        ]
    ]
    allergy_body = []
    for allergen, is_confirmed, reaction in allergies:
        allergy_body.append(
            [
                allergen,
                {
                    "text": "",
                    "cls": "glyph-cell",
                    "checkbox": {"checked": is_confirmed, "kind": "glyph"},
                },
                {
                    "text": "",
                    "cls": "glyph-cell",
                    "checkbox": {"checked": not is_confirmed, "kind": "glyph"},
                },
                reaction,
            ]
        )

    doc.table(
        head_rows=allergy_head,
        body_rows=allergy_body,
        col_widths=["27%", "14%", "14%", "45%"],
    )

    doc.heading(1, "Consent and Authorization")
    doc.p(
        "I voluntarily consent to routine medical evaluation, diagnostic laboratory testing, and clinical "
        "care provided by the physicians and licensed staff of Westside Family Medical Clinic. I acknowledge "
        "that I have received a copy of the Notice of Privacy Practices and authorize the clinic to submit "
        "billing claims to my designated health insurance carrier on my behalf.",
        cls="consent",
    )

    doc.checkbox_paragraph(
        checked=True,
        kind="input",
        text="I certify that the patient information, medical history, and allergy disclosures above are accurate.",
    )
    doc.checkbox_paragraph(
        checked=False,
        kind="input",
        text="I opt in to automated SMS text appointment reminders sent to my primary phone number.",
    )

    doc.p("Signature: ____________   Date: ________", cls="signature")

    return doc


def build_project_status() -> DocumentBuilder:
    css = """\
@page {
  size: A4;
  margin: 18mm 18mm;
}
body {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 10pt;
  line-height: 1.45;
  color: #1f2933;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 17pt;
  color: #102a43;
  margin: 0 0 6px 0;
  border-bottom: 2px solid #243b53;
  padding-bottom: 6px;
}
.meta {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9pt;
  color: #486581;
  margin: 0 0 14px 0;
}
h2 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 12.5pt;
  color: #102a43;
  margin: 16px 0 6px 0;
}
h3 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 10.5pt;
  color: #334e68;
  margin: 10px 0 4px 0;
}
p {
  margin: 0 0 8px 0;
}
table.zebra {
  width: 100%;
  border-collapse: collapse;
  margin: 10px 0 14px 0;
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9pt;
  border-top: 2px solid #243b53;
  border-bottom: 2px solid #243b53;
}
table.zebra caption {
  caption-side: top;
  text-align: left;
  font-weight: bold;
  font-size: 9.5pt;
  color: #243b53;
  margin-bottom: 6px;
}
table.zebra thead th {
  background-color: #243b53;
  color: #ffffff;
  font-weight: bold;
  padding: 6px 7px;
  border: none;
  text-align: left;
}
table.zebra thead th.group-head {
  text-align: center;
  background-color: #334e68;
}
table.zebra thead th.sub-head {
  background-color: #486581;
  text-align: center;
}
table.zebra tbody td {
  padding: 6px 7px;
  border: none;
}
table.zebra tbody tr:nth-child(odd) {
  background-color: #ffffff;
}
table.zebra tbody tr:nth-child(even) {
  background-color: #e8eef5;
}
table.zebra tr {
  break-inside: avoid;
  page-break-inside: avoid;
}
.dt {
  text-align: center;
  white-space: nowrap;
}
ul {
  margin: 6px 0 10px 20px;
  padding: 0;
}
li {
  margin-bottom: 5px;
}
ul ul {
  margin-top: 4px;
  margin-bottom: 4px;
}"""

    doc = DocumentBuilder(
        "project_status",
        "Orion Core Platform Modernization — Project Status Report",
        css,
    )

    approved_budget = 1_450_000
    spent_to_date = 812_500
    remaining_forecast = 605_000
    eac = spent_to_date + remaining_forecast
    variance = approved_budget - eac
    assert eac == 1_417_500 and variance == 32_500

    doc.heading(0, "Orion Core Platform Modernization — Monthly Project Status Report")
    doc.p(
        "Reporting Period: October 2025 | Program Code: PRJ-4092 | Sponsor: Hannah Lindqvist | Overall Status: Amber",
        cls="meta",
    )

    doc.heading(1, "Executive Summary")
    doc.heading(2, "Budget and Financial Position")
    doc.p(
        f"Through October 2025, the Orion Core Platform Modernization program has spent {fmt_usd(spent_to_date)} "
        f"against an approved baseline budget of {fmt_usd(approved_budget)}. Current remaining forecast is "
        f"{fmt_usd(remaining_forecast)}, placing the Estimate at Completion at {fmt_usd(eac)} — a favorable "
        f"variance of {fmt_usd(variance)} driven by lower cloud staging utilization during Phase 2."
    )

    doc.heading(2, "Key Accomplishments This Period")
    doc.p(
        "Engineering completed the Core Ledger API freeze four days ahead of schedule and verified automated "
        "failover across two active availability zones. External security assessors finished gray-box testing "
        "on the customer identity federation gateway with zero critical findings."
    )

    doc.heading(1, "Delivery Milestones")
    ms_head = [
        [
            {"text": "Milestone", "rowspan": 2},
            {"text": "Plan", "colspan": 2, "cls": "group-head"},
            {"text": "Actual", "colspan": 2, "cls": "group-head"},
            {"text": "Status", "rowspan": 2},
        ],
        [
            {"text": "Start", "cls": "sub-head"},
            {"text": "End", "cls": "sub-head"},
            {"text": "Start", "cls": "sub-head"},
            {"text": "End", "cls": "sub-head"},
        ],
    ]

    milestones = [
        ("Target Architecture Sign-Off", "2025-05-05", "2025-05-23", "2025-05-05", "2025-05-22", "Completed"),
        ("Identity Provider Migration", "2025-05-26", "2025-06-27", "2025-05-27", "2025-06-30", "Completed"),
        ("Core Ledger API Build", "2025-06-30", "2025-08-15", "2025-07-01", "2025-08-11", "Completed"),
        ("Historical Data Pipeline Cutover", "2025-08-04", "2025-09-12", "2025-08-06", "2025-09-19", "Completed"),
        ("External Security Penetration Test", "2025-09-15", "2025-10-03", "2025-09-15", "2025-10-02", "Completed"),
        ("Billing Reconciliation Adapter", "2025-09-22", "2025-10-24", "2025-09-24", "2025-10-29", "Completed"),
        ("User Acceptance Testing (UAT)", "2025-10-20", "2025-11-14", "2025-10-21", "", "In Progress"),
        ("Load and Soak Benchmarking", "2025-11-03", "2025-11-21", "2025-11-04", "", "In Progress"),
        ("Disaster Recovery Failover Drill", "2025-11-17", "2025-11-26", "", "", "Scheduled"),
        ("Production Cutover Weekend", "2025-12-05", "2025-12-07", "", "", "Scheduled"),
        ("Hypercare Exit and Handover", "2025-12-08", "2025-12-19", "", "", "Scheduled"),
    ]
    ms_body = [
        [
            m[0],
            {"text": m[1], "cls": "dt"},
            {"text": m[2], "cls": "dt"},
            {"text": m[3], "cls": "dt"},
            {"text": m[4], "cls": "dt"},
            m[5],
        ]
        for m in milestones
    ]

    doc.table(
        head_rows=ms_head,
        body_rows=ms_body,
        caption="Table 1: Phase 2 Delivery Schedule and Milestone Tracking",
        caption_mode="tag",
        table_cls="zebra",
        col_widths=["32%", "13%", "13%", "13%", "13%", "16%"],
    )

    doc.heading(1, "Active Risks and Mitigation Plan")
    risks = [
        "Third-party settlement bank sandbox downtime may compress the final week of UAT regression cycles; a mock replay harness has been provisioned as fallback.",
        {
            "text": "Legacy mainframe nightly batch dependencies could extend the December cutover window beyond the approved 36-hour freeze.",
            "children": {
                "ordered": False,
                "items": [
                    "Parallel dual-run validation scripts require 6.5 hours on peak Friday closing volumes.",
                    "Mainframe COBOL extract jobs share tape-staging capacity with quarterly regulatory archiving.",
                    "Rollback checkpoint verification must finish before 04:00 UTC Sunday to meet Monday branch opening.",
                ],
            },
        },
        "Regional operations teams in Frankfurt and Singapore still require role-based training completion for 18 branch supervisors prior to go-live.",
        "Elevated cross-region database replication lag observed during synthetic 3x load tests; engineering is tuning WAL compression and connection pooling.",
        "Pending legal sign-off on updated data retention schedules for archived pre-2020 ledger records.",
    ]
    doc.add_list(risks, ordered=False)

    doc.heading(2, "Governance and Escalation Thresholds")
    doc.p(
        "Any critical-path slip exceeding five business days or projected budget variance above $75,000 triggers "
        "an immediate Steering Committee review. The next Go/No-Go readiness checkpoint is scheduled for 2025-11-28."
    )

    return doc


def build_policy_handbook() -> DocumentBuilder:
    css = """\
@page {
  size: letter;
  margin: 0.7in 0.72in;
}
body {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 10pt;
  line-height: 1.44;
  color: #1f2933;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-family: Verdana, Arial, sans-serif;
  font-size: 16pt;
  color: #1b365d;
  border-bottom: 2px solid #1b365d;
  padding-bottom: 6px;
  margin: 0 0 12px 0;
}
h2 {
  font-family: Verdana, Arial, sans-serif;
  font-size: 12pt;
  color: #1b365d;
  margin: 16px 0 6px 0;
}
h3 {
  font-family: Verdana, Arial, sans-serif;
  font-size: 10pt;
  color: #334e68;
  margin: 10px 0 4px 0;
}
p {
  margin: 0 0 8px 0;
}
ol {
  margin: 6px 0 10px 22px;
  padding: 0;
}
ol.alpha {
  list-style-type: lower-alpha;
  margin-top: 4px;
  margin-bottom: 4px;
}
li {
  margin-bottom: 5px;
}
.two-col {
  column-count: 2;
  column-gap: 24px;
  margin: 8px 0 14px 0;
}
.two-col p {
  text-align: left;
  margin-bottom: 8px;
}
p.caption {
  font-family: Verdana, Arial, sans-serif;
  font-size: 9.5pt;
  font-weight: bold;
  color: #1b365d;
  margin: 10px 0 5px 0;
  break-after: avoid;
  page-break-after: avoid;
}
table.policy-table {
  width: 100%;
  border-collapse: collapse;
  margin: 0 0 12px 0;
  font-family: Verdana, Arial, sans-serif;
  font-size: 8.8pt;
}
table.policy-table th,
table.policy-table td {
  border: 1px solid #7b8794;
  padding: 6px 7px;
}
table.policy-table th {
  background-color: #e6eef7;
  color: #102a43;
  font-weight: bold;
  text-align: left;
}
table.policy-table tr {
  break-inside: avoid;
  page-break-inside: avoid;
}
.num {
  text-align: right;
}"""

    doc = DocumentBuilder(
        "policy_handbook",
        "Northbridge Industrial Group — Employee Policy Handbook",
        css,
    )

    doc.heading(0, "Northbridge Industrial Group — Employee Policy Handbook")

    doc.heading(1, "Workplace Standards and Business Ethics")
    doc.heading(2, "Professional Conduct and Mutual Respect")
    doc.p(
        "Every employee, contractor, and officer of Northbridge Industrial Group is expected to maintain a "
        "safe, respectful, and inclusive work environment across all offices, plants, and customer sites. "
        "Decisions regarding hiring, training, compensation, and promotion are based solely on job-related "
        "qualifications, demonstrated performance, and business need."
    )
    doc.p(
        "Harassment, intimidation, retaliation against good-faith reporters, or unsafe operating practices are "
        "strictly prohibited. Employees who observe potential policy violations may report concerns directly "
        "to their manager, Human Resources, or the confidential Ethics Compliance Desk."
    )

    doc.heading(2, "Conflicts of Interest and External Engagements")
    doc.p(
        "Employees must avoid financial, commercial, or personal relationships that impair or appear to impair "
        "objective judgment on behalf of the company. Before accepting any outside advisory role, board seat, "
        "or equity stake exceeding 2% in a supplier or customer, employees must submit a written disclosure "
        "through the annual compliance portal for Legal Department review."
    )
    doc.p(
        "Modest business meals and promotional items valued below $75 may be accepted occasionally when "
        "consistent with customary hospitality. Cash gifts, travel subsidies, and entertainment offered during "
        "an active procurement tender must always be declined and logged within five business days."
    )

    doc.heading(1, "Performance Review and Corrective Action")
    doc.p(
        "When performance or conduct falls short of documented role expectations, Northbridge applies a "
        "structured progressive review process designed to give employees clear feedback and fair opportunity "
        "to improve:"
    )

    corrective_steps = [
        {
            "text": "Informal Coaching and Verbal Guidance: The manager addresses early performance gaps promptly in a private one-on-one meeting.",
            "children": {
                "ordered": True,
                "list_style": "lower-alpha",
                "items": [
                    "Clarify specific role expectations and reference recent concrete work examples.",
                    "Agree on practical coaching resources, mentoring, or training adjustments.",
                    "Record a brief date-stamped summary in the manager notebook for follow-up in 30 days.",
                ],
            },
        },
        {
            "text": "Written Performance Improvement Notice: Issued in coordination with Human Resources if informal coaching does not resolve the concern.",
            "children": {
                "ordered": True,
                "list_style": "lower-alpha",
                "items": [
                    "Define measurable 60-day deliverables and objective quality criteria in writing.",
                    "Schedule bi-weekly check-in reviews to track documented progress and remove blockers.",
                    "Allow the employee to attach written comments to the Human Resources personnel file.",
                ],
            },
        },
        {
            "text": "Final Written Warning and Executive Review: Applied when serious policy breaches occur or written improvement milestones are missed.",
            "children": {
                "ordered": True,
                "list_style": "lower-alpha",
                "items": [
                    "Suspend discretionary bonus eligibility during the active 90-day monitoring window.",
                    "Require joint review by the department vice president and Human Resources director.",
                ],
            },
        },
        "Separation of Employment: Executed if required standards remain unmet after formal notice, or immediately in cases of gross misconduct such as theft, fraud, or willful safety violations.",
    ]
    doc.add_list(corrective_steps, ordered=True)

    doc.heading(1, "Information Security and Hybrid Work")
    doc.heading(2, "Operational Controls for Corporate and Remote Environments")

    doc.open_div("two-col")
    two_col_paragraphs = [
        "Device Protection: Company laptops and mobile handsets must run approved endpoint detection software with full-disk encryption enabled at all times. Screen locks are configured to activate automatically after five minutes of inactivity, and personal USB storage drives may not be connected to corporate hardware.",
        "Network Access: Remote access to internal repositories, ERP modules, and customer databases requires hardware-backed multi-factor authentication over the corporate VPN. Public Wi-Fi networks in airports, cafes, and hotels must never be used to transmit confidential files without an active encrypted tunnel.",
        "Data Classification: All technical drawings, pricing schedules, and employee records are classified as Confidential or Restricted. Documents may only be stored in authorized company cloud workspaces and must never be forwarded to personal email accounts or consumer file-sharing services.",
        "Hybrid Schedule Standards: Eligible corporate staff may work remotely up to two days per week with manager approval, maintaining core collaboration hours from 09:30 to 15:30 local office time. Employees working from home must maintain a dedicated workspace free from unauthorized viewing of sensitive screens.",
        "Security Incident Reporting: Suspected phishing emails, lost devices, or accidental disclosures must be reported to the IT Security Operations Center within two hours of discovery. Prompt good-faith reporting enables rapid credential revocation and is never penalized.",
        "Asset Return and Offboarding: Upon role transfer or separation, employees must return all corporate laptops, security keys, and facility badges on or before their final working day. Access tokens and shared mailbox permissions are automatically revoked at 17:00 on the termination date.",
    ]
    for para in two_col_paragraphs:
        doc.p(para)
    doc.close_div()

    doc.heading(1, "Annual Leave and Paid Time Off")
    doc.p(
        "Full-time regular employees accrue paid vacation, sick leave, and personal days according to completed "
        "years of continuous service. Accruals are credited in equal monthly installments on the final business "
        "day of each month and are pro-rated during the initial year of hire."
    )

    leave_tiers = [
        ("0-2 Years", 15, 8, 2, 5),
        ("3-5 Years", 18, 10, 2, 8),
        ("6-9 Years", 21, 10, 3, 10),
        ("10-14 Years", 24, 12, 3, 12),
        ("15+ Years", 27, 12, 4, 15),
    ]
    leave_head = [
        [
            "Tenure Tier",
            {"text": "Vacation Days", "cls": "num"},
            {"text": "Sick Days", "cls": "num"},
            {"text": "Personal Days", "cls": "num"},
            {"text": "Total Paid Days", "cls": "num"},
            {"text": "Max Carryover", "cls": "num"},
        ]
    ]
    leave_body = []
    for tier, vac, sick, pers, carry in leave_tiers:
        total_days = vac + sick + pers
        leave_body.append(
            [
                tier,
                {"text": str(vac), "cls": "num"},
                {"text": str(sick), "cls": "num"},
                {"text": str(pers), "cls": "num"},
                {"text": str(total_days), "cls": "num"},
                {"text": str(carry), "cls": "num"},
            ]
        )

    doc.table(
        head_rows=leave_head,
        body_rows=leave_body,
        caption="Table 1: Annual Paid Leave Entitlement by Completed Years of Service",
        caption_mode="p",
        table_cls="policy-table",
        col_widths=["20%", "16%", "15%", "16%", "17%", "16%"],
    )

    doc.heading(2, "Scheduling, Approval, and Year-End Carryover")
    doc.p(
        "Planned absences exceeding three consecutive business days should be submitted in the HR portal at "
        "least two weeks in advance so teams can arrange coverage. Unused vacation days up to the tier "
        "maximum carry over automatically on January 1; balances exceeding the carryover cap expire unless "
        "local statutory law requires full payout or extended deferral."
    )
    doc.p(
        "In addition to the entitlements in Table 1, Northbridge observes eleven paid public holidays per "
        "calendar year and offers up to twelve weeks of paid parental leave following twelve months of service."
    )

    return doc


def build_sales_report() -> DocumentBuilder:
    css = """\
@page {
  size: A4;
  margin: 18mm 17mm;
}
body {
  font-family: Helvetica, Arial, sans-serif;
  font-size: 9.8pt;
  line-height: 1.42;
  color: #1f2933;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 17pt;
  color: #0f2942;
  border-bottom: 2px solid #0f2942;
  padding-bottom: 6px;
  margin: 0 0 12px 0;
}
h2 {
  font-size: 12pt;
  color: #0f2942;
  margin: 16px 0 7px 0;
}
p {
  margin: 0 0 8px 0;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 8px 0 6px 0;
  font-size: 9.2pt;
}
tr {
  break-inside: avoid;
  page-break-inside: avoid;
}
table.rules-only th,
table.rules-only td {
  border-left: none;
  border-right: none;
  padding: 6px 7px;
}
table.rules-only thead th {
  border-top: 2px solid #0f2942;
  border-bottom: 1.5px solid #0f2942;
  color: #0f2942;
  font-weight: bold;
  text-align: left;
}
table.rules-only tbody td {
  border-top: none;
  border-bottom: 1px solid #d9e2ec;
}
table.rules-only tbody tr.total-row td {
  border-top: 1.5px solid #0f2942;
  border-bottom: 2px solid #0f2942;
  font-weight: bold;
  color: #0f2942;
}
table.borderless {
  margin-top: 8px;
  margin-bottom: 12px;
}
table.borderless th,
table.borderless td {
  border: none;
  padding: 5.5px 7px;
}
table.borderless thead th {
  color: #334e68;
  font-weight: bold;
  text-align: left;
  padding-bottom: 7px;
}
.num {
  text-align: right;
  white-space: nowrap;
}
.rank {
  text-align: center;
}
p.source {
  font-size: 8.5pt;
  color: #52606d;
  margin: 4px 0 14px 0;
}
ol {
  margin: 6px 0 10px 22px;
  padding: 0;
}
li {
  margin-bottom: 6px;
}"""

    doc = DocumentBuilder(
        "sales_report",
        "FY2025 Annual Commercial Sales Report",
        css,
    )

    regions = [
        ("North America East", 3_120_000, 3_340_000, 3_480_000, 4_110_000),
        ("North America West", 2_680_000, 2_890_000, 3_015_000, 3_565_000),
        ("Western Europe", 2_410_000, 2_530_000, 2_490_000, 3_020_000),
        ("United Kingdom & Nordics", 1_540_000, 1_620_000, 1_685_000, 2_005_000),
        ("Asia-Pacific", 1_890_000, 2_050_000, 2_240_000, 2_670_000),
        ("Latin America", 840_000, 910_000, 965_000, 1_135_000),
        ("Middle East & Africa", 620_000, 660_000, 725_000, 845_000),
    ]

    q_totals = [0, 0, 0, 0]
    reg_rows = []
    grand_total = 0
    for name, q1, q2, q3, q4 in regions:
        row_total = q1 + q2 + q3 + q4
        q_totals[0] += q1
        q_totals[1] += q2
        q_totals[2] += q3
        q_totals[3] += q4
        grand_total += row_total
        reg_rows.append(
            [
                name,
                {"text": fmt_usd(q1), "cls": "num"},
                {"text": fmt_usd(q2), "cls": "num"},
                {"text": fmt_usd(q3), "cls": "num"},
                {"text": fmt_usd(q4), "cls": "num"},
                {"text": fmt_usd(row_total), "cls": "num"},
            ]
        )
    assert sum(q_totals) == grand_total

    reg_rows.append(
        {
            "cls": "total-row",
            "cells": [
                {"text": "Total", "bold": True},
                {"text": fmt_usd(q_totals[0]), "cls": "num", "bold": True},
                {"text": fmt_usd(q_totals[1]), "cls": "num", "bold": True},
                {"text": fmt_usd(q_totals[2]), "cls": "num", "bold": True},
                {"text": fmt_usd(q_totals[3]), "cls": "num", "bold": True},
                {"text": fmt_usd(grand_total), "cls": "num", "bold": True},
            ],
        }
    )

    products = [
        ("Apex-900 Industrial Controller", 2_400, 3_200),
        ("FlowGuard Smart Valve Series", 4_150, 1_400),
        ("VoltEdge Modular Inverter", 1_920, 2_650),
        ("ThermoSense Pro Array", 5_600, 820),
        ("ClearLink Industrial Gateway", 3_800, 1_050),
        ("TorqueMaster Brushless Drive", 1_450, 2_400),
        ("SafeGrid Isolation Relay Pack", 6_200, 480),
        ("HydroTrack Ultrasonic Meter", 2_150, 1_240),
        ("OptiScan Inline Vision Module", 860, 2_850),
        ("CryoSeal Cryogenic Manifold", 1_120, 1_950),
    ]
    product_revenues = [units * price for _, units, price in products]
    assert product_revenues == sorted(product_revenues, reverse=True)
    top10_revenue = sum(product_revenues)
    assert top10_revenue < grand_total

    top_region_name = regions[0][0]
    top_region_rev = sum(regions[0][1:])
    q4_share = (q_totals[3] * 100.0) / grand_total

    doc.heading(0, "FY2025 Annual Commercial Sales Report")

    doc.heading(1, "Executive Overview")
    doc.p(
        f"Global commercial revenue reached {fmt_usd(grand_total)} in FY2025 across all seven operating regions, "
        f"supported by strong fourth-quarter capital equipment deliveries totaling {fmt_usd(q_totals[3])} "
        f"({q4_share:.1f}% of annual bookings). {top_region_name} remained the largest revenue contributor at "
        f"{fmt_usd(top_region_rev)}, while Asia-Pacific delivered the fastest sequential quarterly acceleration "
        "from Q1 through Q4."
    )
    doc.p(
        f"The top ten hardware product lines generated {fmt_usd(top10_revenue)}, representing "
        f"{(top10_revenue * 100.0) / grand_total:.1f}% of total company revenue, led by the "
        f"{products[0][0]} at {fmt_usd(product_revenues[0])} across {products[0][1]:,} shipped units."
    )

    doc.heading(1, "Regional Quarterly Performance")
    reg_head = [
        [
            "Region",
            {"text": "Q1", "cls": "num"},
            {"text": "Q2", "cls": "num"},
            {"text": "Q3", "cls": "num"},
            {"text": "Q4", "cls": "num"},
            {"text": "Total", "cls": "num"},
        ]
    ]
    doc.table(
        head_rows=reg_head,
        body_rows=reg_rows,
        table_cls="rules-only",
        col_widths=["27%", "14%", "14%", "14%", "14%", "17%"],
    )
    doc.p(
        "Source: Global Commercial ERP Revenue Ledger, audited FY2025 close (amounts in US dollars).",
        cls="source",
    )

    doc.heading(1, "Top-Performing Products")
    doc.p(
        "The table below ranks the ten highest-grossing hardware product lines by recognized FY2025 revenue "
        "and net invoiced shipment volume."
    )

    prod_head = [
        [
            {"text": "Rank", "cls": "rank"},
            "Product",
            {"text": "Units", "cls": "num"},
            {"text": "Revenue", "cls": "num"},
        ]
    ]
    prod_body = [
        [
            {"text": str(rank), "cls": "rank"},
            prod_name,
            {"text": f"{units:,}", "cls": "num"},
            {"text": fmt_usd(units * unit_price), "cls": "num"},
        ]
        for rank, (prod_name, units, unit_price) in enumerate(products, start=1)
    ]
    doc.table(
        head_rows=prod_head,
        body_rows=prod_body,
        table_cls="borderless",
        col_widths=["10%", "50%", "18%", "22%"],
    )

    doc.heading(1, "FY2026 Strategic Recommendations")
    recommendations = [
        "Expand direct enterprise field engineering headcount in Asia-Pacific by 20% to sustain quarterly growth momentum in semiconductor and utilities accounts.",
        "Bundle multi-year predictive maintenance subscriptions with every Apex-900 Industrial Controller and VoltEdge Modular Inverter shipment to lift recurring margin.",
        "Establish a regional distribution hub in Rotterdam to trim Western Europe Q3 seasonal fulfillment lead times from 14 days to under 6 days.",
        "Introduce tiered volume rebates on FlowGuard Smart Valve Series and SafeGrid Isolation Relay Pack orders placed in Q1 and Q2 to smooth Q4 manufacturing bottlenecks.",
        "Certify three additional local systems integrators in Latin America and Middle East & Africa to accelerate adoption of ClearLink Industrial Gateway deployments.",
        "Prioritize component dual-sourcing for OptiScan Inline Vision Module optics to remove supply constraints identified during peak Q4 demand.",
    ]
    doc.add_list(recommendations, ordered=True)

    return doc


def main() -> int:
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_bench_g.py OUTPUT_DIR\n")
        return 1

    out_dir = pathlib.Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        build_freight_invoice,
        build_clinic_intake,
        build_project_status,
        build_policy_handbook,
        build_sales_report,
    ]

    for build_fn in builders:
        doc = build_fn()
        html_path = out_dir / f"{doc.name}.html"
        truth_path = out_dir / f"{doc.name}.truth.json"

        html_path.write_text(doc.render_html(), encoding="utf-8")
        with truth_path.open("w", encoding="utf-8") as fh:
            json.dump(doc.truth_dict(), fh, ensure_ascii=False, indent=1)
            fh.write("\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
