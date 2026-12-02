import html
import json
from pathlib import Path
import sys


_UNSET = object()


def collapse_ws(text: str) -> str:
    return " ".join(text.split())


def fmt_money(cents: int) -> str:
    if cents < 0:
        return f"-${abs(cents) / 100:,.2f}"
    return f"${cents / 100:,.2f}"


def to_roman(num: int) -> str:
    pairs = (
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    )
    out = []
    remaining = num
    for val, sym in pairs:
        while remaining >= val:
            out.append(sym)
            remaining -= val
    return "".join(out)


def list_marker(idx: int, ordered: bool, list_type: str | None) -> str | None:
    if not ordered:
        return None
    if list_type is None or list_type == "1":
        return f"{idx}."
    if list_type == "a":
        return f"{chr(ord('a') + idx - 1)}."
    if list_type == "A":
        return f"{chr(ord('A') + idx - 1)}."
    if list_type == "i":
        return f"{to_roman(idx).lower()}."
    if list_type == "I":
        return f"{to_roman(idx)}."
    raise ValueError(f"Unsupported list type: {list_type}")


class Cell:
    def __init__(
        self,
        text: str = "",
        rowspan: int = 1,
        colspan: int = 1,
        checkbox: dict | None = None,
        align: str | None = None,
        bold: bool = False,
        cls: str = "",
    ) -> None:
        self.text = text
        self.rowspan = rowspan
        self.colspan = colspan
        self.checkbox = checkbox
        self.align = align
        self.bold = bold
        self.cls = cls


def _as_cell(value: str | Cell) -> Cell:
    if isinstance(value, Cell):
        return value
    return Cell(text=value)


def _render_checkbox(cb: dict) -> str:
    checked = bool(cb["checked"])
    kind = cb["kind"]
    if kind == "input":
        return '<input type="checkbox" checked>' if checked else '<input type="checkbox">'
    if kind == "glyph":
        return "☒" if checked else "☐"
    raise ValueError(f"Unsupported checkbox kind: {kind}")


class Document:
    def __init__(self, name: str, page_title: str, css: str) -> None:
        self.name = name
        self.page_title = page_title
        self.css = css
        self.parts: list[str] = []
        self.truth: dict = {
            "document": f"{name}.pdf",
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
        }

    def open_div(self, cls: str = "") -> None:
        attr = f' class="{html.escape(cls, quote=True)}"' if cls else ""
        self.parts.append(f"<div{attr}>")

    def close_div(self) -> None:
        self.parts.append("</div>")

    def heading(self, level: int, text: str, cls: str = "") -> None:
        if level not in (0, 1, 2):
            raise ValueError(f"Heading level must be 0, 1, or 2; got {level}")
        clean = collapse_ws(text)
        self.truth["headings"].append({"text": clean, "level": level})
        tag = f"h{level + 1}"
        attr = f' class="{html.escape(cls, quote=True)}"' if cls else ""
        self.parts.append(f"<{tag}{attr}>{html.escape(clean)}</{tag}>")

    def paragraph(
        self,
        text: str,
        cls: str = "",
        bold_prefix: str | None = None,
        checkbox: dict | None = None,
    ) -> None:
        clean = collapse_ws(text)
        attr = f' class="{html.escape(cls, quote=True)}"' if cls else ""
        fragments: list[str] = []
        if checkbox is not None:
            self.truth["checkboxes"].append(
                {
                    "checked": bool(checkbox["checked"]),
                    "in_table": False,
                    "kind": checkbox["kind"],
                }
            )
            fragments.append(_render_checkbox(checkbox))
        if bold_prefix is not None:
            fragments.append(f"<b>{html.escape(collapse_ws(bold_prefix))}</b>")
        if clean:
            fragments.append(html.escape(clean))
        self.parts.append(f"<p{attr}>{' '.join(fragments)}</p>")

    def list_block(
        self,
        items: list,
        ordered: bool = False,
        list_type: str | None = None,
        cls: str = "",
    ) -> None:
        self.parts.append(self._render_list(items, ordered=ordered, list_type=list_type, cls=cls))

    def _render_list(
        self,
        items: list,
        ordered: bool = False,
        list_type: str | None = None,
        cls: str = "",
    ) -> str:
        tag = "ol" if ordered else "ul"
        attrs: list[str] = []
        if ordered and list_type is not None:
            attrs.append(f'type="{html.escape(list_type, quote=True)}"')
        if cls:
            attrs.append(f'class="{html.escape(cls, quote=True)}"')
        attr_str = (" " + " ".join(attrs)) if attrs else ""
        rendered_items: list[str] = []
        for idx, item in enumerate(items, start=1):
            if isinstance(item, dict):
                raw_text = item["text"]
                sublist = item.get("sublist")
            else:
                raw_text = item
                sublist = None
            clean = collapse_ws(raw_text)
            self.truth["list_items"].append(
                {
                    "text": clean,
                    "label": list_marker(idx, ordered=ordered, list_type=list_type),
                }
            )
            inner = html.escape(clean)
            if sublist is not None:
                sub_html = self._render_list(
                    sublist["items"],
                    ordered=sublist.get("ordered", False),
                    list_type=sublist.get("list_type"),
                    cls=sublist.get("cls", ""),
                )
                inner = f"{inner}\n{sub_html}"
            rendered_items.append(f"<li>{inner}</li>")
        return f"<{tag}{attr_str}>\n" + "\n".join(rendered_items) + f"\n</{tag}>"

    def table(
        self,
        thead_rows: list[list[str | Cell]],
        tbody_rows: list[list[str | Cell]],
        caption: str | None = None,
        caption_mode: str = "tag",
        cls: str = "",
        col_widths: list[str] | None = None,
    ) -> None:
        norm_head = [[_as_cell(c) for c in row] for row in thead_rows]
        norm_body = [[_as_cell(c) for c in row] for row in tbody_rows]
        all_rows = norm_head + norm_body

        grid: list[list] = []
        merges: list[list[int]] = []
        for r_idx, row in enumerate(all_rows):
            while len(grid) <= r_idx:
                grid.append([])
            c_idx = 0
            for cell in row:
                while c_idx < len(grid[r_idx]) and grid[r_idx][c_idx] is not _UNSET:
                    c_idx += 1
                rs = cell.rowspan
                cs = cell.colspan
                for rr in range(r_idx, r_idx + rs):
                    while len(grid) <= rr:
                        grid.append([])
                    while len(grid[rr]) < c_idx + cs:
                        grid[rr].append(_UNSET)
                for rr in range(r_idx, r_idx + rs):
                    for cc in range(c_idx, c_idx + cs):
                        if grid[rr][cc] is not _UNSET:
                            raise ValueError(f"Overlapping cells at ({rr}, {cc}) in {self.name}")
                        grid[rr][cc] = None
                grid[r_idx][c_idx] = collapse_ws(cell.text)
                if rs > 1 or cs > 1:
                    merges.append([r_idx, c_idx, rs, cs])
                c_idx += cs

        num_cols = max((len(r) for r in grid), default=0)
        for row_vals in grid:
            while len(row_vals) < num_cols:
                row_vals.append("")
            for val in row_vals:
                if val is _UNSET:
                    raise ValueError(f"Unfilled grid slot in {self.name}")

        clean_caption = collapse_ws(caption) if caption is not None else None
        self.truth["tables"].append(
            {
                "caption": clean_caption,
                "header_rows": len(norm_head),
                "cells": grid,
                "merges": merges,
            }
        )

        if clean_caption is not None and caption_mode == "p":
            self.parts.append(f'<p class="caption">{html.escape(clean_caption)}</p>')

        cls_attr = f' class="{html.escape(cls, quote=True)}"' if cls else ""
        out: list[str] = [f"<table{cls_attr}>"]
        if clean_caption is not None and caption_mode == "tag":
            out.append(f"<caption>{html.escape(clean_caption)}</caption>")
        if col_widths:
            cols_html = "".join(
                f'<col style="width: {html.escape(w, quote=True)};">' for w in col_widths
            )
            out.append(f"<colgroup>{cols_html}</colgroup>")

        def render_section(rows: list[list[Cell]], cell_tag: str) -> list[str]:
            section_lines: list[str] = []
            for row in rows:
                tds: list[str] = []
                for cell in row:
                    c_attrs: list[str] = []
                    if cell.rowspan > 1:
                        c_attrs.append(f'rowspan="{cell.rowspan}"')
                    if cell.colspan > 1:
                        c_attrs.append(f'colspan="{cell.colspan}"')
                    classes: list[str] = []
                    if cell.cls:
                        classes.append(cell.cls)
                    if cell.align:
                        classes.append(f"align-{cell.align}")
                    if classes:
                        c_attrs.append(f'class="{html.escape(" ".join(classes), quote=True)}"')
                    c_attr_str = (" " + " ".join(c_attrs)) if c_attrs else ""

                    content_parts: list[str] = []
                    if cell.checkbox is not None:
                        self.truth["checkboxes"].append(
                            {
                                "checked": bool(cell.checkbox["checked"]),
                                "in_table": True,
                                "kind": cell.checkbox["kind"],
                            }
                        )
                        content_parts.append(_render_checkbox(cell.checkbox))
                    clean_text = collapse_ws(cell.text)
                    if clean_text:
                        escaped = html.escape(clean_text)
                        if cell.bold and cell_tag == "td":
                            escaped = f"<b>{escaped}</b>"
                        content_parts.append(escaped)
                    tds.append(f"<{cell_tag}{c_attr_str}>{' '.join(content_parts)}</{cell_tag}>")
                section_lines.append("<tr>" + "".join(tds) + "</tr>")
            return section_lines

        if norm_head:
            out.append("<thead>")
            out.extend(render_section(norm_head, "th"))
            out.append("</thead>")
        if norm_body:
            out.append("<tbody>")
            out.extend(render_section(norm_body, "td"))
            out.append("</tbody>")
        out.append("</table>")
        self.parts.append("\n".join(out))

    def render_html(self) -> str:
        body = "\n".join(self.parts)
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '<meta charset="utf-8">\n'
            f"<title>{html.escape(self.page_title)}</title>\n"
            "<style>\n"
            f"{self.css}\n"
            "</style>\n"
            "</head>\n"
            "<body>\n"
            f"{body}\n"
            "</body>\n"
            "</html>\n"
        )

    def write(self, out_dir: Path) -> None:
        html_path = out_dir / f"{self.name}.html"
        truth_path = out_dir / f"{self.name}.truth.json"
        html_path.write_text(self.render_html(), encoding="utf-8")
        with truth_path.open("w", encoding="utf-8") as fh:
            json.dump(self.truth, fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def build_hosting_invoice() -> Document:
    css = """
@page {
  size: A4;
  margin: 16mm 16mm;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  line-height: 1.4;
  color: #1c2430;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.provider {
  border-bottom: 2px solid #1d4e89;
  padding-bottom: 8px;
  margin-bottom: 14px;
}
.provider p {
  margin: 2px 0;
}
.provider .provider-name {
  font-size: 13pt;
  font-weight: bold;
  color: #1d4e89;
}
h1 {
  font-size: 17pt;
  margin: 6px 0 12px 0;
  color: #102a43;
}
h2 {
  font-size: 11.5pt;
  margin: 16px 0 6px 0;
  color: #1d4e89;
  border-bottom: 1px solid #d9e2ec;
  padding-bottom: 3px;
}
p {
  margin: 5px 0;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 8px 0 12px 0;
  font-size: 9pt;
}
table.meta-table td {
  border: none;
  padding: 3px 6px 3px 0;
  vertical-align: top;
}
table.meta-table td.meta-label {
  font-weight: bold;
  color: #334e68;
}
table.bordered th,
table.bordered td {
  border: 1px solid #9fb3c8;
  padding: 6px 7px;
  vertical-align: top;
}
table.bordered thead th {
  background-color: #e6eff8;
  color: #102a43;
  text-align: left;
  font-weight: bold;
}
table.bordered tr.due-row td {
  background-color: #f0f5fa;
  font-weight: bold;
}
.align-right {
  text-align: right;
}
.align-center {
  text-align: center;
}
.payment-box {
  background-color: #f7f9fc;
  border: 1px solid #bcccdc;
  padding: 10px 12px;
  margin-top: 8px;
}
"""
    doc = Document("hosting_invoice", "Cloud Hosting Invoice", css.strip())

    doc.open_div("provider")
    doc.paragraph("Northstar Cloud Infrastructure Ltd.", cls="provider-name")
    doc.paragraph("440 Market Street, Suite 1200, San Francisco, CA 94111, USA")
    doc.paragraph("Phone: +1 (415) 555-0194 | Billing Desk: billing@northstarcloud.example")
    doc.close_div()

    doc.heading(0, "Cloud Hosting Invoice")

    invoice_meta = [
        ("Invoice number", "INV-2026-01482"),
        ("Issue date", "February 1, 2026"),
        ("Payment due date", "March 3, 2026"),
        ("Billing period", "January 1, 2026 to January 31, 2026"),
        ("Customer account", "AC-88412 - Meridian Logistics Corp."),
        ("Customer address", "780 Westlake Avenue North, Seattle, WA 98109"),
        ("Purchase order", "PO-2026-00914"),
    ]
    doc.table(
        thead_rows=[],
        tbody_rows=[[Cell(k, cls="meta-label"), Cell(v)] for k, v in invoice_meta],
        cls="meta-table",
        col_widths=["28%", "72%"],
    )

    doc.heading(1, "Monthly Usage Charges")

    period = "Jan 1 - Jan 31, 2026"
    usage_items = [
        ("Dedicated Compute Cluster (c6i.4xlarge)", period, 744, "hrs", 250),
        ("Managed PostgreSQL Primary (db.r6g.2xlarge)", period, 744, "hrs", 150),
        ("Load Balancer and TLS Termination", period, 744, "hrs", 25),
        ("NVMe Block Storage (Provisioned IOPS)", period, 4200, "GB", 14),
        ("Object Storage Archive (Multi-AZ)", period, 20000, "GB", 2),
        ("Outbound Data Transfer (CDN and Internet)", period, 5000, "GB", 8),
        ("Managed DDoS Protection and WAF", period, 1, "month", 25000),
    ]

    usage_tbody = []
    usage_subtotal_cents = 0
    for service, svc_period, qty, unit, unit_cents in usage_items:
        line_cents = qty * unit_cents
        usage_subtotal_cents += line_cents
        usage_tbody.append(
            [
                Cell(service),
                Cell(svc_period),
                Cell(f"{qty:,} {unit}", align="right"),
                Cell(fmt_money(unit_cents), align="right"),
                Cell(fmt_money(line_cents), align="right"),
            ]
        )

    doc.table(
        thead_rows=[
            [
                Cell("Service"),
                Cell("Period"),
                Cell("Quantity", align="right"),
                Cell("Unit price", align="right"),
                Cell("Amount", align="right"),
            ]
        ],
        tbody_rows=usage_tbody,
        cls="bordered",
        col_widths=["39%", "20%", "14%", "13%", "14%"],
    )

    support_fee_cents = 40000
    pre_discount_cents = usage_subtotal_cents + support_fee_cents
    assert (pre_discount_cents * 5) % 100 == 0
    discount_cents = -(pre_discount_cents * 5 // 100)
    taxable_cents = pre_discount_cents + discount_cents
    assert (taxable_cents * 85) % 1000 == 0
    tax_cents = taxable_cents * 85 // 1000
    amount_due_cents = taxable_cents + tax_cents

    doc.heading(1, "Invoice Totals")
    doc.table(
        thead_rows=[
            [
                Cell("Summary item"),
                Cell("Calculation basis"),
                Cell("Rate", align="right"),
                Cell("Amount", align="right"),
            ]
        ],
        tbody_rows=[
            [
                Cell("Metered usage subtotal"),
                Cell(f"{len(usage_items)} billable hosting services"),
                Cell("Standard", align="right"),
                Cell(fmt_money(usage_subtotal_cents), align="right"),
            ],
            [
                Cell("Enterprise support plan"),
                Cell("24/7 response SLA"),
                Cell("Monthly", align="right"),
                Cell(fmt_money(support_fee_cents), align="right"),
            ],
            [
                Cell("Committed-use discount"),
                Cell(f"Applied to {fmt_money(pre_discount_cents)}"),
                Cell("-5.0%", align="right"),
                Cell(fmt_money(discount_cents), align="right"),
            ],
            [
                Cell("State and local sales tax"),
                Cell(f"Taxable subtotal {fmt_money(taxable_cents)}"),
                Cell("8.5%", align="right"),
                Cell(fmt_money(tax_cents), align="right"),
            ],
            [
                Cell("Amount due", colspan=3, align="right", bold=True),
                Cell(fmt_money(amount_due_cents), align="right", bold=True),
            ],
        ],
        cls="bordered",
        col_widths=["32%", "38%", "14%", "16%"],
    )

    doc.heading(1, "Payment Instructions")
    doc.open_div("payment-box")
    doc.paragraph(
        f"Please remit {fmt_money(amount_due_cents)} in US dollars on or before March 3, 2026 "
        "by ACH transfer or domestic wire. Reference invoice number INV-2026-01482 on all payments."
    )
    doc.paragraph("Pacific Commercial Bank, 100 California Street, San Francisco, CA 94111", bold_prefix="Bank name:")
    doc.paragraph("121000358 | Account number: 4092817460 | SWIFT: PCBMUS6S", bold_prefix="ABA routing:")
    doc.paragraph("Northstar Cloud Infrastructure Ltd.", bold_prefix="Beneficiary:")
    doc.paragraph(
        "Unpaid balances more than 30 days past due accrue a monthly service charge of 1.5%. "
        "For billing inquiries or credit adjustments, contact billing@northstarcloud.example "
        "within 15 business days of the invoice date."
    )
    doc.close_div()

    return doc


def build_warehouse_safety_audit() -> Document:
    css = """
@page {
  size: letter;
  margin: 0.65in 0.7in;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Verdana, Arial, sans-serif;
  font-size: 9pt;
  line-height: 1.42;
  color: #1f2933;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 16pt;
  color: #102a43;
  border-bottom: 2px solid #243b53;
  padding-bottom: 6px;
  margin: 0 0 10px 0;
}
h2 {
  font-size: 11.5pt;
  color: #243b53;
  margin: 14px 0 6px 0;
}
h3 {
  font-size: 9.8pt;
  color: #334e68;
  margin: 10px 0 4px 0;
}
p {
  margin: 5px 0;
}
.meta-grid {
  background-color: #f4f7fa;
  border: 1px solid #cbd2d9;
  padding: 8px 11px;
  margin-bottom: 12px;
}
.meta-grid p {
  margin: 2px 0;
  font-size: 8.6pt;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 6px 0 12px 0;
  font-size: 8.4pt;
}
caption,
p.caption {
  caption-side: top;
  text-align: left;
  font-weight: bold;
  font-size: 8.8pt;
  color: #243b53;
  margin: 8px 0 4px 0;
}
th,
td {
  border: 1px solid #829ab1;
  padding: 5px 6px;
  vertical-align: top;
  text-align: left;
}
thead th {
  background-color: #e4ebf2;
  color: #102a43;
  font-weight: bold;
}
.align-center {
  text-align: center;
}
ol {
  margin: 6px 0 12px 0;
  padding-left: 22px;
}
ol li {
  margin: 4px 0;
}
ol ol {
  margin-top: 4px;
  margin-bottom: 4px;
}
.page-break {
  break-before: page;
}
.status-line {
  margin: 5px 0;
  font-size: 8.8pt;
}
input[type="checkbox"] {
  vertical-align: middle;
}
"""
    doc = Document("warehouse_safety_audit", "Warehouse Safety Audit Report", css.strip())

    doc.heading(0, "Warehouse Safety Audit Report")

    doc.open_div("meta-grid")
    doc.paragraph("Midwest Distribution Center #04, 2150 Alum Creek Drive, Columbus, OH 43207", bold_prefix="Facility:")
    doc.paragraph("January 18, 2026 (08:30 to 14:45 EST)", bold_prefix="Inspection date:")
    doc.paragraph("Hannah Morales, CSP (Corporate EHS) and Trevor Lin (Facility Operations Manager)", bold_prefix="Audit team:")
    doc.paragraph("120,000 sq ft dry goods warehouse, 14 dock doors, 18 powered industrial trucks", bold_prefix="Site profile:")
    doc.close_div()

    doc.heading(1, "1. Executive Overview")
    doc.paragraph(
        "This scheduled semi-annual safety audit evaluated material handling controls, rack structural "
        "integrity, battery charging ventilation, emergency egress, and cold-room procedures at Midwest "
        "Distribution Center #04. The facility achieved an overall compliance score of 84%, compared with "
        "88% during the July 2025 inspection. Six open findings were logged: two High risk, three Medium "
        "risk, and one Low risk."
    )

    doc.heading(2, "1.1 Inspection Methodology")
    doc.paragraph(
        "Auditors conducted physical floor walkthroughs across all six operational zones, reviewed the last "
        "90 days of forklift pre-shift inspection sheets, tested emergency eyewash flow rates, and "
        "interviewed twelve shift associates covering both day and evening crews."
    )

    doc.heading(2, "1.2 Summary of Risk Ratings")
    doc.paragraph(
        "High-risk items require immediate interim mitigation within 48 hours and permanent closure within "
        "14 calendar days. Medium-risk items must be closed within 30 calendar days, and Low-risk items "
        "within 60 calendar days. All closures require photo evidence and EHS sign-off."
    )

    doc.heading(1, "2. Audit Findings")

    findings = [
        (
            "Aisle B Pallet Racking",
            "Bent upright post and two loose baseplate anchor bolts at bay B-14 caused by forklift strike.",
            "High",
            "Unload bays B-12 to B-16 immediately; replace upright frame and install steel column guards.",
        ),
        (
            "Receiving Bay 3",
            "Faded pedestrian crosswalk markings and obstructed sightline near dock door 3 ramp.",
            "High",
            "Repaint high-visibility walkways, install convex intersection mirrors, and add forklift alarms.",
        ),
        (
            "Battery Charging Station",
            "Eyewash station valve sluggish and spill neutralization kit missing two absorbent socks.",
            "Medium",
            "Flush and service eyewash mixing valve; restock acid spill kit and log weekly checks.",
        ),
        (
            "Cold Storage Unit 2",
            "Ice buildup along threshold floor panel creating slip hazard during pallet jack entry.",
            "Medium",
            "Clear ice accumulation, inspect door gasket heater strip, and deploy anti-slip mats.",
        ),
        (
            "Packing Mezzanine",
            "Toe-board gap of 18 cm near conveyor transfer chute permits loose carton straps to fall.",
            "Medium",
            "Fabricate and bolt galvanized kick-plate extension flush with mezzanine decking.",
        ),
        (
            "East Emergency Exit",
            "Exit sign backup battery test log missing entries for November and December 2025.",
            "Low",
            "Run 90-minute discharge test, update monthly fire-life-safety binder, and assign backup owner.",
        ),
    ]

    doc.table(
        thead_rows=[[Cell("Area"), Cell("Finding"), Cell("Risk"), Cell("Action")]],
        tbody_rows=[[Cell(a), Cell(f), Cell(r, align="center"), Cell(act)] for a, f, r, act in findings],
        caption="Table 1: Safety audit findings recorded during the January 18, 2026 walkthrough",
        caption_mode="tag",
        col_widths=["19%", "34%", "10%", "37%"],
    )

    doc.open_div("page-break")
    doc.heading(1, "3. Corrective Action Plan")
    doc.paragraph(
        "Facility operations must execute the following corrective actions in strict priority sequence. "
        "Completion dates are tracked weekly in the regional EHS compliance ledger."
    )

    corrective_actions = [
        "Isolate Aisle B bays B-12 through B-16 with rigid barricade tape, transfer all 38 pallets to overflow zone D, and contract certified rack technicians to replace the damaged upright by January 25, 2026.",
        {
            "text": "Upgrade pedestrian and powered-industrial-truck separation along Receiving Bay 3 by February 1, 2026:",
            "sublist": {
                "ordered": True,
                "list_type": "a",
                "items": [
                    "Strip worn floor tape, paint 10 cm high-visibility yellow walkways, and mount two 60 cm convex mirrors at dock door 3.",
                    "Install audible directional backup alarms on all six counterbalance forklifts assigned to inbound receiving.",
                ],
            },
        },
        "Service the battery charging room emergency eyewash valve to restore 1.5 GPM continuous tepid flow and replenish the acid spill kit by February 6, 2026.",
        "Replace the worn perimeter door heater gasket on Cold Storage Unit 2 and add twice-daily floor ice inspections to the shift supervisor log by February 10, 2026.",
        "Bolt a 15 cm galvanized steel toe-board across the packing mezzanine chute opening and complete the overdue East Emergency Exit battery discharge test by February 14, 2026.",
    ]
    doc.list_block(corrective_actions, ordered=True)

    doc.heading(1, "4. Verification Checklist")
    doc.heading(2, "4.1 Core Compliance Controls")

    checklist_rows = [
        ("CHK-01", "All 18 forklifts have signed pre-shift inspection sheets on file for current week.", "R. Patel", True),
        ("CHK-02", "Load capacity plaques clearly posted on every pallet rack aisle end-frame.", "M. Kowalski", True),
        ("CHK-03", "Emergency eyewash station in charging bay tested and logged within past 7 days.", "T. Lin", False),
        ("CHK-04", "All 14 dock locks and wheel chocks inspected and functional during live unloading.", "R. Patel", True),
        ("CHK-05", "Cold storage floor threshold free of frost, condensation, and standing water.", "S. Okafor", False),
        ("CHK-06", "Fire extinguishers unobstructed with current annual inspection tags intact.", "T. Lin", True),
        ("CHK-07", "High-visibility vests worn by all associates and visiting drivers inside dock apron.", "M. Kowalski", True),
    ]

    doc.table(
        thead_rows=[
            [
                Cell("Control ID"),
                Cell("Safety Requirement"),
                Cell("Owner"),
                Cell("Verified", align="center"),
            ]
        ],
        tbody_rows=[
            [
                Cell(cid),
                Cell(req),
                Cell(owner),
                Cell("", checkbox={"checked": checked, "kind": "input"}, align="center"),
            ]
            for cid, req, owner, checked in checklist_rows
        ],
        caption="Table 2: On-site safety control verification checklist",
        caption_mode="p",
        col_widths=["13%", "57%", "17%", "13%"],
    )

    doc.heading(2, "4.2 Auditor Follow-Up Determination")
    doc.paragraph(
        "Follow-up verification walkthrough scheduled for February 15, 2026 to confirm closure of High-risk items.",
        cls="status-line",
        checkbox={"checked": True, "kind": "glyph"},
    )
    doc.paragraph(
        "Full-facility operational suspension recommended pending executive EHS review.",
        cls="status-line",
        checkbox={"checked": False, "kind": "glyph"},
    )
    doc.paragraph(
        "Report approved by Hannah Morales, CSP (Regional EHS Lead) on January 19, 2026.",
        cls="status-line",
    )
    doc.close_div()

    return doc


def build_product_roadmap() -> Document:
    css = """
@page {
  size: A4 landscape;
  margin: 13mm 14mm;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Helvetica, Arial, sans-serif;
  font-size: 9pt;
  line-height: 1.38;
  color: #1a202c;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 16pt;
  color: #1a365d;
  margin: 0 0 6px 0;
}
h2 {
  font-size: 11pt;
  color: #1a365d;
  margin: 14px 0 6px 0;
}
p.subtitle {
  margin: 0 0 12px 0;
  color: #4a5568;
  font-size: 9pt;
}
table.roadmap {
  width: 100%;
  border-collapse: collapse;
  margin: 6px 0 14px 0;
  font-size: 8.6pt;
}
table.roadmap th,
table.roadmap td {
  border: none;
  padding: 7px 9px;
  vertical-align: top;
  text-align: left;
}
table.roadmap thead tr:first-child th {
  background-color: #1a365d;
  color: #ffffff;
  font-weight: bold;
}
table.roadmap thead tr:nth-child(2) th {
  background-color: #2c5282;
  color: #ffffff;
  font-weight: bold;
  text-align: center;
}
table.roadmap thead th.year-header {
  text-align: center;
}
table.roadmap tbody tr:nth-child(odd) td {
  background-color: #ffffff;
}
table.roadmap tbody tr:nth-child(even) td {
  background-color: #edf2f7;
}
table.roadmap tbody td:first-child {
  font-weight: bold;
  color: #1a365d;
}
ul {
  margin: 4px 0 0 0;
  padding-left: 20px;
}
ul li {
  margin: 4px 0;
}
"""
    doc = Document("product_roadmap", "2026 Enterprise Platform Product Roadmap", css.strip())

    doc.heading(0, "2026 Enterprise Platform Product Roadmap")
    doc.paragraph(
        "Horizon Analytics Inc. | Engineering and Product Management Plan | Revision 2.1 (Published January 12, 2026)",
        cls="subtitle",
    )

    initiatives = [
        (
            "Identity and SSO Modernization",
            "SAML 2.0 federation beta for top 25 enterprise tenants",
            "SCIM 2.0 automated user provisioning general availability",
            "FIDO2 hardware passkey MFA enforcement",
            "External SOC 2 Type II surveillance audit completion",
        ),
        (
            "Real-Time Event Ingestion",
            "Kafka partition autoscaling across US-East clusters",
            "Schema registry v2 with backward-compatibility checks",
            "Sub-second streaming joins for telemetry pipelines",
            "Active-active multi-region failover drill",
        ),
        (
            "Self-Serve Reporting Studio",
            "Visual metric builder with shared team templates",
            "Scheduled PDF and CSV report delivery",
            "Custom fiscal calendar and currency conversion rules",
            "White-label embedded customer analytics portal",
        ),
        (
            "Billing and Usage Metering",
            "Real-time active seat counter and usage ledger",
            "Automated 80% and 100% quota overage notifications",
            "Signed webhook events for ERP invoice reconciliation",
            "Multi-currency settlement for EUR and GBP accounts",
        ),
        (
            "Data Governance and Privacy",
            "Policy-based column masking for sensitive fields",
            "Automated PII classification on newly ingested tables",
            "EU Frankfurt data residency deployment",
            "Customer-managed KMS encryption key support",
        ),
        (
            "Developer API and SDKs",
            "Published OpenAPI 3.1 contract and sandbox keys",
            "Official Python and TypeScript v3 client libraries",
            "Self-service webhook replay and dead-letter console",
            "Per-endpoint latency and rate-limit analytics view",
        ),
        (
            "Mobile Companion App",
            "iOS incident alert inbox private beta",
            "Android push notifications and deep links",
            "Offline executive KPI snapshot caching",
            "Biometric approval workflow for access requests",
        ),
    ]

    doc.table(
        thead_rows=[
            [
                Cell("Initiative", rowspan=2),
                Cell("2026", colspan=4, cls="year-header"),
            ],
            [
                Cell("Q1"),
                Cell("Q2"),
                Cell("Q3"),
                Cell("Q4"),
            ],
        ],
        tbody_rows=[[Cell(name), Cell(q1), Cell(q2), Cell(q3), Cell(q4)] for name, q1, q2, q3, q4 in initiatives],
        cls="roadmap",
        col_widths=["20%", "20%", "20%", "20%", "20%"],
    )

    doc.heading(1, "Planning Assumptions")
    assumptions = [
        "Core product engineering capacity stays at 42 full-time engineers through Q1 and expands to 46 engineers following four approved Q2 hires.",
        "Annual cloud infrastructure spend remains within the approved $1,450,000 FY 2026 budget, assuming a 15% reserved-instance savings rate.",
        "EU Frankfurt data residency in Q3 depends on completing third-party legal sign-off on updated data processing addenda by May 15, 2026.",
        "All database schema migrations will execute with zero scheduled customer downtime during standard weekday release windows.",
        "Mobile Companion App capabilities launch exclusively to Pro and Enterprise plans during 2026; Starter tier access will be evaluated for FY 2027.",
    ]
    doc.list_block(assumptions, ordered=False)

    return doc


def build_member_renewal_form() -> Document:
    css = """
@page {
  size: letter;
  margin: 0.7in 0.75in;
}
* {
  box-sizing: border-box;
}
body {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 10pt;
  line-height: 1.45;
  color: #1f2421;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.org-banner {
  border-bottom: 2px solid #2b4c3f;
  padding-bottom: 6px;
  margin-bottom: 12px;
}
.org-banner p {
  margin: 2px 0;
  font-size: 9pt;
  color: #495057;
}
h1 {
  font-size: 17pt;
  color: #1b3a2f;
  margin: 4px 0 4px 0;
}
h2 {
  font-size: 11.5pt;
  color: #2b4c3f;
  margin: 14px 0 6px 0;
  border-bottom: 1px solid #ced4da;
  padding-bottom: 2px;
}
p {
  margin: 4px 0;
}
p.field {
  margin: 3px 0;
  font-size: 9.6pt;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 8px 0 12px 0;
  font-size: 9.2pt;
}
th,
td {
  border: 1px solid #6c757d;
  padding: 6px 8px;
  vertical-align: top;
  text-align: left;
}
thead th {
  background-color: #e9f0ec;
  color: #1b3a2f;
  font-weight: bold;
}
.align-right {
  text-align: right;
}
.align-center {
  text-align: center;
}
.declaration {
  background-color: #f8f9fa;
  border: 1px solid #ced4da;
  padding: 9px 11px;
  margin: 8px 0 10px 0;
  font-size: 9.3pt;
}
p.pref-line {
  margin: 8px 0 14px 0;
  font-size: 9.4pt;
}
.sig-block {
  margin-top: 18px;
}
.sig-block p {
  margin: 12px 0;
  font-size: 9.8pt;
}
input[type="checkbox"] {
  vertical-align: middle;
}
"""
    doc = Document("member_renewal_form", "Annual Membership Renewal Form", css.strip())

    doc.open_div("org-banner")
    doc.heading(0, "Annual Membership Renewal Form")
    doc.paragraph("Pacific Northwest Trade Association | Membership Term: April 1, 2026 to March 31, 2027")
    doc.close_div()

    doc.heading(1, "Member Information")

    member_fields = [
        ("Member ID:", "PNW-2019-04721"),
        ("Full name:", "David K. Takahashi"),
        ("Organization:", "Cascade Precision Components LLC"),
        ("Job title:", "Director of Supply Chain Operations"),
        ("Email address:", "d.takahashi@cascadeprecision.example"),
        ("Telephone:", "+1 (206) 555-0148"),
        ("Mailing address:", "1420 Elliott Avenue West, Suite 310, Seattle, WA 98119"),
        ("Current membership tier:", "Corporate Standard (Expires March 31, 2026)"),
    ]
    for label, value in member_fields:
        doc.paragraph(value, cls="field", bold_prefix=label)

    doc.heading(1, "Membership Options")
    doc.paragraph(
        "Review the available membership tiers below and confirm your selection for the 2026-2027 term."
    )

    tiers = [
        (
            "Individual Associate",
            "Quarterly trade journal, online member directory access, and discounted regional workshop registration.",
            18500,
            False,
        ),
        (
            "Professional Member",
            "All Associate benefits plus monthly customs and tariff briefings and two annual summit passes.",
            39000,
            False,
        ),
        (
            "Corporate Standard",
            "Up to five named staff seats, full research archive, quarterly salary and freight benchmarks, and priority committee seating.",
            125000,
            True,
        ),
        (
            "Corporate Patron",
            "Unlimited staff seats, executive roundtable invitations, annual conference sponsorship credit, and dedicated policy liaison.",
            280000,
            False,
        ),
    ]

    selected_tiers = [t for t in tiers if t[3]]
    assert len(selected_tiers) == 1
    selected_tier_name, _, selected_fee_cents, _ = selected_tiers[0]

    doc.table(
        thead_rows=[
            [
                Cell("Tier"),
                Cell("Benefits"),
                Cell("Annual fee", align="right"),
                Cell("Select", align="center"),
            ]
        ],
        tbody_rows=[
            [
                Cell(name, bold=is_selected),
                Cell(benefits),
                Cell(fmt_money(fee_cents), align="right"),
                Cell("", checkbox={"checked": is_selected, "kind": "input"}, align="center"),
            ]
            for name, benefits, fee_cents, is_selected in tiers
        ],
        col_widths=["22%", "54%", "14%", "10%"],
    )

    doc.heading(1, "Member Declaration")
    doc.open_div("declaration")
    doc.paragraph(
        f"I hereby apply to renew my membership in the Pacific Northwest Trade Association under the "
        f"{selected_tier_name} tier for the period April 1, 2026 through March 31, 2027. I confirm that "
        f"the member details listed above are complete and accurate, agree to comply with the Association "
        f"bylaws and code of professional conduct, and authorize billing of the annual membership fee of "
        f"{fmt_money(selected_fee_cents)}, payable within 30 days of invoice receipt."
    )
    doc.close_div()

    doc.paragraph(
        "Deliver my renewal invoice and digital membership certificate electronically to d.takahashi@cascadeprecision.example.",
        cls="pref-line",
        checkbox={"checked": True, "kind": "input"},
    )

    doc.open_div("sig-block")
    doc.paragraph("____________", bold_prefix="Member signature:")
    doc.paragraph("____________", bold_prefix="Printed name and title:")
    doc.paragraph("____________", bold_prefix="Date signed:")
    doc.close_div()

    return doc


def build_quarterly_newsletter() -> Document:
    css = """
@page {
  size: A4;
  margin: 16mm 15mm;
}
* {
  box-sizing: border-box;
}
body {
  font-family: "Times New Roman", Georgia, serif;
  font-size: 10pt;
  line-height: 1.44;
  color: #1f2429;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.masthead {
  border-top: 3px solid #1e3a5f;
  border-bottom: 1.5px solid #1e3a5f;
  padding: 8px 0;
  margin-bottom: 14px;
}
h1 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 17pt;
  color: #1e3a5f;
  margin: 0 0 4px 0;
}
.masthead p {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 8.6pt;
  color: #4a5568;
  margin: 0;
}
.columns {
  column-count: 2;
  column-gap: 8mm;
  column-rule: 1px solid #d0d7de;
}
h2 {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 11pt;
  color: #1e3a5f;
  margin: 10px 0 5px 0;
  break-after: avoid;
}
.columns > h2:first-child {
  margin-top: 0;
}
p {
  margin: 0 0 8px 0;
  text-align: left;
}
.span-all {
  column-span: all;
  margin: 14px 0;
  padding: 10px 0;
  border-top: 1px solid #b0bec5;
  border-bottom: 1px solid #b0bec5;
  break-inside: avoid;
}
.span-all h2 {
  margin-top: 0;
}
table {
  width: 100%;
  border-collapse: collapse;
  font-family: Arial, Helvetica, sans-serif;
  font-size: 8.6pt;
  margin: 4px 0 2px 0;
}
caption {
  caption-side: top;
  text-align: left;
  font-weight: bold;
  font-size: 8.8pt;
  color: #2c3e50;
  margin-bottom: 5px;
}
th,
td {
  border: 1px solid #8a99ad;
  padding: 6px 7px;
  vertical-align: top;
  text-align: left;
}
thead th {
  background-color: #e6eef7;
  color: #1e3a5f;
  font-weight: bold;
}
ul {
  margin: 4px 0 0 0;
  padding-left: 18px;
}
ul li {
  margin: 5px 0;
}
"""
    doc = Document("quarterly_newsletter", "Vanguard Engineering Quarterly - Q1 2026", css.strip())

    doc.open_div("masthead")
    doc.heading(0, "Vanguard Engineering Quarterly - Q1 2026")
    doc.paragraph("Volume 9, Issue 1 | March 2026 | Internal Engineering and Operations Digest")
    doc.close_div()

    doc.open_div("columns")

    doc.heading(1, "Core Infrastructure Migration Complete")
    doc.paragraph(
        "During the first quarter of 2026, our platform engineering groups finished migrating all fourteen "
        "production clusters from legacy virtual machines to the third-generation container platform. The "
        "final cutover for the European settlement cluster completed on February 24 with zero dropped "
        "transactions and no customer-visible downtime."
    )
    doc.paragraph(
        "Early telemetry from the new clusters confirms strong performance and efficiency gains. Median API "
        "response times declined from 78 ms to 41 ms, while 95th-percentile latency improved from 184 ms to "
        "62 ms under peak weekday traffic. Automated bin-packing and right-sized node pools lowered monthly "
        "compute spend by $41,500, putting the division ahead of its annual cost-efficiency target."
    )
    doc.paragraph(
        "With the legacy hypervisor fleet scheduled for decommissioning on April 10, teams no longer need "
        "to maintain dual deployment manifests. Documentation for the unified Helm chart templates has been "
        "published in the internal engineering handbook."
    )

    doc.heading(1, "Customer Reliability Milestones")
    doc.paragraph(
        "Service availability reached 99.98% across all Tier-1 customer endpoints in Q1, surpassing our "
        "quarterly objective of 99.95%. No Severity-1 incidents occurred during January or February, and "
        "mean time to recovery for Severity-2 alerts dropped from 28 minutes in Q4 2025 to 11 minutes."
    )
    doc.paragraph(
        "A key driver of this improvement was the rollout of standardized runbooks linked directly from "
        "on-call alerts. Sixty-four percent of high-priority incidents were resolved by the primary on-call "
        "engineer without secondary escalation, reducing nighttime paging volume by nearly one-third."
    )
    doc.paragraph(
        "During March, Site Reliability partnered with Customer Support to introduce automated status page "
        "updates for degraded regional gateways. Enterprise clients reported faster visibility during "
        "upstream telecom maintenance windows."
    )

    doc.heading(1, "Security and Compliance Update")
    doc.paragraph(
        "Security Operations completed mandatory rotation of 100% of production service tokens and migrated "
        "all CI build pipelines to short-lived OIDC credentials. Static secret usage across our 92 active "
        "repositories fell by 87% compared with the end of 2025."
    )
    doc.paragraph(
        "Automated container image scanning now blocks critical vulnerability merges prior to staging "
        "promotion. Teams resolved 146 third-party package advisories within the 14-day SLA, preparing the "
        "platform for our external penetration test scheduled for late April."
    )

    doc.heading(1, "Developer Productivity Benchmarks")
    doc.paragraph(
        "Build cache partitioning and parallel unit-test shards cut median pull-request validation time "
        "from 19 minutes to 7.5 minutes across the core monorepo. Weekly production deployments rose from "
        "112 in Q4 2025 to 148 in Q1 2026 while change failure rates held steady below 1.8%."
    )
    doc.paragraph(
        "Internal developer survey scores climbed by 14 points on local environment reliability, driven by "
        "reproducible container workspaces and one-command synthetic test database seeding."
    )

    doc.open_div("span-all")
    doc.heading(1, "Q1 Team Contributions")

    contributions = [
        (
            "Platform Core",
            "Elena Rostova",
            "Completed 14-cluster container migration and lowered monthly compute bills by $41,500.",
        ),
        (
            "Data Pipeline",
            "Marcus Vance",
            "Reduced nightly warehouse batch runtimes from 3.4 hours to 55 minutes using incremental snapshots.",
        ),
        (
            "Payments and Billing",
            "Priya Nair",
            "Shipped automated VAT validation for 27 EU member states and eliminated manual invoice retries.",
        ),
        (
            "Security Operations",
            "Daniel Osei",
            "Transitioned 92 repositories to short-lived OIDC tokens and achieved 100% credential rotation.",
        ),
        (
            "Developer Experience",
            "Claire Beaumont",
            "Cut median CI validation from 19 minutes to 7.5 minutes via distributed build caching.",
        ),
        (
            "Site Reliability",
            "Kenji Sato",
            "Delivered 99.98% Tier-1 uptime and reduced Severity-2 mean time to recovery to 11 minutes.",
        ),
    ]

    doc.table(
        thead_rows=[[Cell("Team"), Cell("Lead"), Cell("Highlight")]],
        tbody_rows=[[Cell(t), Cell(lead), Cell(hl)] for t, lead, hl in contributions],
        caption="Table 1: Notable engineering team deliverables in Q1 2026",
        caption_mode="tag",
        col_widths=["22%", "20%", "58%"],
    )
    doc.close_div()

    doc.heading(1, "Upcoming Q2 Architecture Reviews")
    doc.paragraph(
        "The Architecture Review Board will evaluate four major proposals during April and May: regional "
        "read-replica routing for Asia-Pacific traffic, event-driven billing ledger compaction, unified "
        "feature-flag evaluation at the edge, and zero-trust mutual TLS for internal gRPC services."
    )
    doc.paragraph(
        "Design documents should be circulated at least five business days before each Wednesday review "
        "slot so reviewers can assess operational failure modes, rollback paths, and storage cost impacts."
    )

    doc.heading(1, "Spotlight: Automated Canary Rollbacks")
    doc.paragraph(
        "Starting in April, every customer-facing microservice will deploy through progressive 5%, 25%, "
        "and 100% traffic rings monitored by automated error-budget gates. If HTTP 5xx rates exceed 0.4% "
        "or p95 latency rises more than 35% above baseline for three consecutive minutes, the deployment "
        "controller halts rollout and restores the prior release automatically."
    )
    doc.paragraph(
        "During shadow testing in March, the canary controller caught two subtle serialization regressions "
        "before they reached 10% of production traffic, saving an estimated four hours of manual triage."
    )

    doc.heading(1, "Important Q2 Reminders")
    reminders = [
        "Submit Q2 OKR drafts and cross-team dependency requests in the planning portal by April 3, 2026.",
        "Decommission any remaining sandbox workloads on legacy hypervisor hosts prior to the April 10 shutdown.",
        "Complete the mandatory annual secure coding refresher course in the learning portal before April 24, 2026.",
        "Confirm summer on-call rotation handoffs and backup coverage with your engineering manager by May 8, 2026.",
        "Register lightning-talk proposals for the May 21 Engineering Summit before the call closes on May 1, 2026.",
        "Archive unused staging databases older than 45 days to keep Q2 storage utilization within budget.",
    ]
    doc.list_block(reminders, ordered=False)

    doc.close_div()

    return doc


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write(f"Usage: python {argv[0]} OUTPUT_DIR\n")
        return 1

    out_dir = Path(argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    builders = (
        build_hosting_invoice,
        build_warehouse_safety_audit,
        build_product_roadmap,
        build_member_renewal_form,
        build_quarterly_newsletter,
    )
    for build in builders:
        doc = build()
        doc.write(out_dir)

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
