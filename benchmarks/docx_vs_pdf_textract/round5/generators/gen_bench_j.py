#!/usr/bin/env python3
"""Generate self-contained HTML test documents and matching ground-truth JSON."""

import html
import json
from pathlib import Path
import sys


def collapse_ws(text: str) -> str:
    return " ".join(text.split())


def to_roman(num: int) -> str:
    pairs = [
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
    ]
    out = []
    n = num
    for value, symbol in pairs:
        while n >= value:
            out.append(symbol)
            n -= value
    return "".join(out)


def to_alpha(num: int) -> str:
    chars = []
    n = num
    while n > 0:
        n, rem = divmod(n - 1, 26)
        chars.append(chr(ord("a") + rem))
    return "".join(reversed(chars))


def format_list_label(index_1: int, list_style: str) -> str:
    if list_style == "decimal":
        return f"{index_1}."
    if list_style == "upper-roman":
        return f"{to_roman(index_1)}."
    if list_style == "lower-roman":
        return f"{to_roman(index_1).lower()}."
    if list_style == "lower-alpha":
        return f"{to_alpha(index_1)}."
    if list_style == "upper-alpha":
        return f"{to_alpha(index_1).upper()}."
    raise ValueError(f"Unsupported ordered list style: {list_style}")


def fmt_money(cents: int) -> str:
    if cents < 0:
        return f"-${abs(cents) / 100:,.2f}"
    return f"${cents / 100:,.2f}"


def cell(
    text: str = "",
    *,
    rowspan: int = 1,
    colspan: int = 1,
    cls: str | None = None,
    checkbox: dict | None = None,
    bold: bool = False,
) -> dict:
    return {
        "text": text,
        "rowspan": rowspan,
        "colspan": colspan,
        "cls": cls,
        "checkbox": checkbox,
        "bold": bold,
    }


class DocBuilder:
    """Builds HTML and ground truth simultaneously from shared Python data."""

    def __init__(self, name: str, title: str, css: str) -> None:
        self.name = name
        self.title = title
        self.css = css
        self.parts: list[str] = []
        self.headings: list[dict] = []
        self.list_items: list[dict] = []
        self.tables: list[dict] = []
        self.checkboxes: list[dict] = []

    def heading(self, level: int, text: str, cls: str | None = None) -> None:
        if level not in (0, 1, 2):
            raise ValueError(f"Heading level must be 0, 1, or 2; got {level}")
        clean = collapse_ws(text)
        self.headings.append({"text": clean, "level": level})
        tag = f"h{level + 1}"
        attr = f' class="{html.escape(cls, quote=True)}"' if cls else ""
        self.parts.append(f"<{tag}{attr}>{html.escape(clean)}</{tag}>")

    def paragraph(self, text: str, cls: str | None = None) -> None:
        attr = f' class="{html.escape(cls, quote=True)}"' if cls else ""
        self.parts.append(f"<p{attr}>{html.escape(text)}</p>")

    def labeled_paragraph(
        self, label: str, text: str, cls: str | None = None
    ) -> None:
        attr = f' class="{html.escape(cls, quote=True)}"' if cls else ""
        self.parts.append(
            f"<p{attr}><strong>{html.escape(label)}</strong> "
            f"{html.escape(text)}</p>"
        )

    def lines_block(
        self, lines: list[tuple[str, str | None]], wrapper_cls: str
    ) -> None:
        inner = []
        for text, line_cls in lines:
            attr = (
                f' class="{html.escape(line_cls, quote=True)}"'
                if line_cls
                else ""
            )
            inner.append(f"  <div{attr}>{html.escape(text)}</div>")
        self.parts.append(
            f'<div class="{html.escape(wrapper_cls, quote=True)}">\n'
            + "\n".join(inner)
            + "\n</div>"
        )

    def _render_list(
        self,
        items: list,
        ordered: bool,
        list_style: str | None = None,
        cls: str | None = None,
    ) -> str:
        tag = "ol" if ordered else "ul"
        attrs = []
        if cls:
            attrs.append(f'class="{html.escape(cls, quote=True)}"')
        if ordered and list_style and list_style != "decimal":
            attrs.append(f'style="list-style-type: {list_style};"')
        attr_str = (" " + " ".join(attrs)) if attrs else ""

        rendered_items = []
        for idx, item in enumerate(items, start=1):
            if isinstance(item, dict):
                text = collapse_ws(item["text"])
                sub = item.get("sub")
            else:
                text = collapse_ws(str(item))
                sub = None

            label = (
                format_list_label(idx, list_style or "decimal")
                if ordered
                else None
            )
            self.list_items.append({"text": text, "label": label})

            li_body = html.escape(text)
            if sub:
                sub_html = self._render_list(
                    sub["items"],
                    ordered=sub.get("ordered", False),
                    list_style=sub.get("list_style"),
                    cls=sub.get("cls"),
                )
                li_body += "\n" + sub_html
            rendered_items.append(f"  <li>{li_body}</li>")

        return f"<{tag}{attr_str}>\n" + "\n".join(rendered_items) + f"\n</{tag}>"

    def ul(self, items: list, cls: str | None = None) -> None:
        self.parts.append(self._render_list(items, ordered=False, cls=cls))

    def ol(
        self,
        items: list,
        list_style: str = "decimal",
        cls: str | None = None,
    ) -> None:
        self.parts.append(
            self._render_list(
                items, ordered=True, list_style=list_style, cls=cls
            )
        )

    def _render_checkbox(self, cb: dict, in_table: bool) -> str:
        checked = bool(cb["checked"])
        kind = cb.get("kind", "input")
        self.checkboxes.append(
            {"checked": checked, "in_table": in_table, "kind": kind}
        )
        if kind == "input":
            chk = " checked" if checked else ""
            return f'<input type="checkbox"{chk}>'
        if kind == "glyph":
            return "\u2612" if checked else "\u2610"
        raise ValueError(f"Unsupported checkbox kind: {kind}")

    def table(
        self,
        head_rows: list[list],
        body_rows: list[list],
        *,
        caption: str | None = None,
        caption_as_p: bool = False,
        cls: str | None = None,
        col_widths: list[str] | None = None,
    ) -> None:
        all_rows = head_rows + body_rows
        num_rows = len(all_rows)
        occupied: dict[tuple[int, int], bool] = {}
        grid_values: dict[tuple[int, int], str | None] = {}
        merges: list[list[int]] = []
        max_col = 0

        def normalize_spec(raw) -> dict:
            if isinstance(raw, dict):
                return raw
            return cell(str(raw))

        def render_section(
            rows: list[list], start_row: int, default_tag: str
        ) -> list[str]:
            nonlocal max_col
            html_rows = []
            for offset, row in enumerate(rows):
                r = start_row + offset
                c = 0
                html_cells = []
                for raw_spec in row:
                    spec = normalize_spec(raw_spec)
                    while occupied.get((r, c), False):
                        c += 1
                    rs = int(spec.get("rowspan", 1))
                    cs = int(spec.get("colspan", 1))
                    if rs < 1 or cs < 1:
                        raise ValueError("rowspan and colspan must be >= 1")
                    for dr in range(rs):
                        for dc in range(cs):
                            pos = (r + dr, c + dc)
                            if occupied.get(pos, False):
                                raise ValueError(
                                    f"Overlapping cell in {self.name} at {pos}"
                                )
                            occupied[pos] = True
                            if dr == 0 and dc == 0:
                                grid_values[pos] = collapse_ws(
                                    spec.get("text", "")
                                )
                            else:
                                grid_values[pos] = None
                    if rs > 1 or cs > 1:
                        merges.append([r, c, rs, cs])

                    attrs = []
                    if rs > 1:
                        attrs.append(f'rowspan="{rs}"')
                    if cs > 1:
                        attrs.append(f'colspan="{cs}"')
                    if spec.get("cls"):
                        attrs.append(
                            f'class="{html.escape(spec["cls"], quote=True)}"'
                        )
                    attr_str = (" " + " ".join(attrs)) if attrs else ""

                    pieces = []
                    if spec.get("checkbox") is not None:
                        pieces.append(
                            self._render_checkbox(
                                spec["checkbox"], in_table=True
                            )
                        )
                    raw_text = collapse_ws(spec.get("text", ""))
                    if raw_text:
                        escaped = html.escape(raw_text)
                        if spec.get("bold"):
                            escaped = f"<strong>{escaped}</strong>"
                        pieces.append(escaped)

                    inner_html = " ".join(pieces)
                    html_cells.append(
                        f"    <{default_tag}{attr_str}>{inner_html}</{default_tag}>"
                    )
                    c += cs
                    if c > max_col:
                        max_col = c
                html_rows.append("  <tr>\n" + "\n".join(html_cells) + "\n  </tr>")
            return html_rows

        head_html = (
            render_section(head_rows, 0, "th") if head_rows else []
        )
        body_html = (
            render_section(body_rows, len(head_rows), "td")
            if body_rows
            else []
        )

        # Verify complete rectangular grid
        cells_matrix: list[list[str | None]] = []
        for r in range(num_rows):
            row_vals: list[str | None] = []
            for c in range(max_col):
                if not occupied.get((r, c), False):
                    raise ValueError(
                        f"Incomplete table grid in {self.name} at ({r}, {c})"
                    )
                row_vals.append(grid_values[(r, c)])
            cells_matrix.append(row_vals)

        clean_caption = collapse_ws(caption) if caption is not None else None
        self.tables.append(
            {
                "caption": clean_caption,
                "header_rows": len(head_rows),
                "cells": cells_matrix,
                "merges": merges,
            }
        )

        if clean_caption is not None and caption_as_p:
            self.parts.append(
                f'<p class="caption">{html.escape(clean_caption)}</p>'
            )

        t_attr = f' class="{html.escape(cls, quote=True)}"' if cls else ""
        lines = [f"<table{t_attr}>"]
        if clean_caption is not None and not caption_as_p:
            lines.append(f"  <caption>{html.escape(clean_caption)}</caption>")
        if col_widths:
            if len(col_widths) != max_col:
                raise ValueError(
                    f"col_widths length {len(col_widths)} != columns {max_col}"
                )
            lines.append("  <colgroup>")
            for w in col_widths:
                lines.append(f'    <col style="width: {w};">')
            lines.append("  </colgroup>")
        if head_html:
            lines.append("  <thead>")
            lines.extend(head_html)
            lines.append("  </thead>")
        if body_html:
            lines.append("  <tbody>")
            lines.extend(body_html)
            lines.append("  </tbody>")
        lines.append("</table>")
        self.parts.append("\n".join(lines))

    def render_html(self) -> str:
        body = "\n\n".join(self.parts)
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '<meta charset="utf-8">\n'
            f"<title>{html.escape(self.title)}</title>\n"
            "<style>\n"
            f"{self.css.strip()}\n"
            "</style>\n"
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


def build_hotel_folio() -> DocBuilder:
    css = """
@page {
  size: A4;
  margin: 14mm 16mm;
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  line-height: 1.38;
  color: #1f2933;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
.hotel-header {
  border-bottom: 2px solid #243b53;
  padding-bottom: 8px;
  margin-bottom: 12px;
}
.hotel-name {
  font-size: 15pt;
  font-weight: bold;
  color: #102a43;
}
.hotel-meta {
  font-size: 9pt;
  color: #486581;
}
h1 {
  font-size: 15pt;
  color: #102a43;
  margin: 10px 0 10px 0;
}
h2 {
  font-size: 11pt;
  color: #243b53;
  margin: 14px 0 6px 0;
  border-bottom: 1px solid #d9e2ec;
  padding-bottom: 2px;
}
p {
  margin: 6px 0;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 6px 0 10px 0;
  font-size: 9pt;
}
tr {
  break-inside: avoid;
}
table.borderless td {
  border: none;
  padding: 2.5px 6px 2.5px 0;
  vertical-align: top;
}
table.borderless td.lbl {
  font-weight: bold;
  color: #334e68;
}
table.grid th,
table.grid td {
  border: 1px solid #9fb3c8;
  padding: 4.5px 6px;
  vertical-align: middle;
}
table.grid thead th {
  background-color: #e6eff6;
  color: #102a43;
  font-weight: bold;
  text-align: left;
}
.num {
  text-align: right;
}
.center {
  text-align: center;
}
.balance-row td {
  background-color: #f0f4f8;
  font-weight: bold;
  color: #102a43;
}
.footnote {
  font-size: 8.5pt;
  color: #486581;
  margin-top: 10px;
}
"""
    doc = DocBuilder("hotel_folio", "Guest Folio & Tax Invoice", css)

    doc.lines_block(
        [
            ("Harborview Grand Hotel", "hotel-name"),
            ("420 Embarcadero Plaza, Suite 100, Seattle, WA 98101", "hotel-meta"),
            ("Telephone: +1 (206) 555-0194 | Reservations: +1 (206) 555-0140", "hotel-meta"),
        ],
        wrapper_cls="hotel-header",
    )

    doc.heading(0, "Guest Folio & Tax Invoice")

    guest_rows = [
        ("Guest name", "Claire Henderson"),
        ("Company", "Northwind Industrial Components Inc."),
        ("Folio number", "HV-2026-09418"),
        ("Confirmation code", "CNF-774120"),
        ("Room number", "1108 (Deluxe King, Bay View)"),
        ("Arrival date", "May 11, 2026"),
        ("Departure date", "May 16, 2026 (5 nights)"),
        ("Guests", "1 Adult"),
    ]
    doc.table(
        [],
        [
            [cell(k, cls="lbl"), cell(v)]
            for k, v in guest_rows
        ],
        cls="borderless",
        col_widths=["26%", "74%"],
    )

    doc.heading(1, "Itemized Charges")

    # (date, description, reference, charge_cents, credit_cents, category)
    # category in {"room", "incidental", "tax", "credit"}
    line_items = [
        ("2026-05-11", "Advance room deposit", "PAY-8810", 0, 35000, "credit"),
        ("2026-05-11", "Airport shuttle transfer", "TRN-4012", 4500, 0, "incidental"),
        ("2026-05-11", "Harbor Bistro dinner", "POS-1184", 6850, 0, "incidental"),
        ("2026-05-11", "Room charge", "RM-1108-1", 26000, 0, "room"),
        ("2026-05-12", "Breakfast buffet", "POS-1209", 2800, 0, "incidental"),
        ("2026-05-12", "Valet laundry and pressing", "HK-0314", 3650, 0, "incidental"),
        ("2026-05-12", "Room charge", "RM-1108-2", 26000, 0, "room"),
        ("2026-05-13", "Breakfast buffet", "POS-1261", 2800, 0, "incidental"),
        ("2026-05-13", "Business center printing", "BC-0082", 1400, 0, "incidental"),
        ("2026-05-13", "Room service dinner", "POS-1298", 5400, 0, "incidental"),
        ("2026-05-13", "Room charge", "RM-1108-3", 26000, 0, "room"),
        ("2026-05-14", "Breakfast buffet", "POS-1315", 2800, 0, "incidental"),
        ("2026-05-14", "Spa and fitness day pass", "SPA-0441", 4000, 0, "incidental"),
        ("2026-05-14", "Harbor Bistro client lunch", "POS-1342", 7800, 0, "incidental"),
        ("2026-05-14", "Room charge", "RM-1108-4", 26000, 0, "room"),
        ("2026-05-15", "Room charge", "RM-1108-5", 26000, 0, "room"),
        ("2026-05-15", "Municipal occupancy tax (10% of room)", "TAX-501", 13000, 0, "tax"),
        ("2026-05-15", "State hospitality levy (5 nights)", "TAX-502", 3000, 0, "tax"),
        ("2026-05-15", "Corporate loyalty credit", "CRD-2041", 0, 5000, "credit"),
    ]

    room_count = sum(1 for row in line_items if row[1] == "Room charge")
    assert room_count == 5

    room_total = sum(r[3] for r in line_items if r[5] == "room")
    incidental_total = sum(r[3] for r in line_items if r[5] == "incidental")
    tax_total = sum(r[3] for r in line_items if r[5] == "tax")
    total_charges = sum(r[3] for r in line_items)
    total_credits = sum(r[4] for r in line_items)
    assert room_total + incidental_total + tax_total == total_charges
    balance_due = total_charges - total_credits

    charges_head = [[
        cell("Date"),
        cell("Description"),
        cell("Reference"),
        cell("Charges", cls="num"),
        cell("Credits", cls="num"),
    ]]
    charges_body = [
        [
            cell(dt),
            cell(desc),
            cell(ref),
            cell(fmt_money(chg) if chg else "", cls="num"),
            cell(fmt_money(crd) if crd else "", cls="num"),
        ]
        for dt, desc, ref, chg, crd, _cat in line_items
    ]
    doc.table(
        charges_head,
        charges_body,
        cls="grid",
        col_widths=["15%", "41%", "16%", "14%", "14%"],
    )

    doc.heading(1, "Account Summary")

    totals_head = [[
        cell("Room Charges", cls="num"),
        cell("Incidentals", cls="num"),
        cell("Taxes & Fees", cls="num"),
        cell("Total Charges", cls="num"),
        cell("Total Credits", cls="num"),
    ]]
    totals_body = [
        [
            cell(fmt_money(room_total), cls="num"),
            cell(fmt_money(incidental_total), cls="num"),
            cell(fmt_money(tax_total), cls="num"),
            cell(fmt_money(total_charges), cls="num"),
            cell(fmt_money(total_credits), cls="num"),
        ],
        [
            cell("Balance due", colspan=4, cls="num", bold=True),
            cell(fmt_money(balance_due), cls="num", bold=True),
        ],
    ]
    doc.table(
        totals_head,
        totals_body,
        cls="grid",
        col_widths=["20%", "20%", "20%", "20%", "20%"],
    )

    doc.heading(1, "Payment Method")

    payment_methods = [
        ("Card", True, "Visa ending 4821 — authorized at check-in"),
        ("Cash", False, "Settled in USD at front desk prior to departure"),
        ("Invoice", False, "Direct bill to approved corporate account (Net 30)"),
    ]
    assert sum(1 for _, chk, _ in payment_methods if chk) == 1

    doc.table(
        [[cell("Method"), cell("Selected", cls="center"), cell("Settlement Notes")]],
        [
            [
                cell(name),
                cell(
                    "",
                    cls="center",
                    checkbox={"checked": checked, "kind": "input"},
                ),
                cell(note),
            ]
            for name, checked, note in payment_methods
        ],
        cls="grid",
        col_widths=["20%", "14%", "66%"],
    )

    doc.paragraph(
        "Thank you for staying at Harborview Grand Hotel. Please review all "
        "charges before departure and contact the front desk with any billing "
        "inquiries within 14 days of checkout.",
        cls="footnote",
    )

    return doc


def build_board_minutes() -> DocBuilder:
    css = """
@page {
  size: letter;
  margin: 0.72in 0.75in;
}
body {
  font-family: Georgia, "Times New Roman", serif;
  font-size: 10pt;
  line-height: 1.42;
  color: #1a202c;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 16pt;
  color: #1a202c;
  margin: 0 0 6px 0;
  border-bottom: 2px solid #2d3748;
  padding-bottom: 6px;
}
h2 {
  font-size: 12pt;
  color: #2d3748;
  margin: 16px 0 6px 0;
}
p {
  margin: 6px 0 8px 0;
}
.meta-block {
  font-size: 9.5pt;
  color: #2d3748;
  margin-bottom: 10px;
}
ul.attendees {
  column-count: 2;
  column-gap: 28px;
  margin: 6px 0 10px 0;
  padding-left: 20px;
}
ul.attendees li {
  margin-bottom: 4px;
  break-inside: avoid;
}
ol.resolutions {
  margin: 6px 0 10px 0;
  padding-left: 22px;
}
ol.resolutions li {
  margin-bottom: 8px;
}
table.actions {
  width: 100%;
  border-collapse: collapse;
  margin: 8px 0 12px 0;
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9pt;
}
table.actions tr {
  break-inside: avoid;
}
table.actions th,
table.actions td {
  border: 1px solid #94a3b8;
  padding: 5.5px 7px;
  vertical-align: top;
  text-align: left;
}
table.actions thead th {
  background-color: #e2e8f0;
  color: #1a202c;
  font-weight: bold;
}
td.status-green {
  background-color: #d4edda;
  color: #1b262c;
  font-weight: bold;
}
td.status-amber {
  background-color: #fff3cd;
  color: #1b262c;
  font-weight: bold;
}
td.status-red {
  background-color: #f8d7da;
  color: #1b262c;
  font-weight: bold;
}
.signoff {
  margin-top: 16px;
  font-size: 9.5pt;
}
"""
    doc = DocBuilder(
        "board_minutes",
        "Meridian Logistics Group — Board of Directors Meeting Minutes",
        css,
    )

    doc.heading(0, "Meridian Logistics Group — Board of Directors Meeting Minutes")

    doc.lines_block(
        [
            ("Date: April 23, 2026 | Time: 9:00 AM – 11:45 AM EDT", None),
            ("Location: Corporate Headquarters, Boardroom 14A, Boston, MA", None),
            ("Quorum: Confirmed (12 of 12 invited participants present)", None),
        ],
        wrapper_cls="meta-block",
    )

    doc.heading(1, "1. Attendance")
    doc.paragraph(
        "The Chair called the regular quarterly meeting to order at 9:02 AM EDT "
        "and confirmed that a full quorum was present."
    )

    attendees = [
        "Margaret Chen (Board Chair)",
        "David Okafor (Chief Executive Officer)",
        "Patricia Alvarez (Chief Financial Officer)",
        "Thomas Lindstrom (Independent Director)",
        "Nadia Benali (Audit Committee Chair)",
        "Kenneth Brooks (Compensation Committee Chair)",
        "Priya Ramanathan (Independent Director)",
        "Samuel Goldstein (Risk Committee Chair)",
        "Helen Kowalski (Independent Director)",
        "Marcus Reid (Chief Operating Officer)",
        "Fiona Gallagher (General Counsel)",
        "Daniel Cho (Corporate Secretary)",
    ]
    assert len(attendees) == 12
    doc.ul(attendees, cls="attendees")

    doc.heading(1, "2. Approval of Prior Minutes and CEO Update")
    doc.paragraph(
        "Minutes from the January 22, 2026 meeting were circulated in advance "
        "and approved without amendment. Mr. Okafor reported that on-time "
        "freight delivery reached 97.4% in Q1 2026, up from 95.8% in Q4 2025, "
        "driven by automated route scheduling at the Columbus and Newark hubs."
    )
    doc.paragraph(
        "Customer retention across top-tier enterprise accounts stood at 96.2% "
        "for the trailing twelve months. Management noted tighter cold-chain "
        "capacity in the Midwest corridor and presented a phased warehouse "
        "lease expansion plan scheduled for Q3 2026."
    )

    doc.heading(1, "3. Q1 2026 Financial Review")
    # Consistent Q1 numbers (in $M): 9.6 + 5.2 = 14.8; 14.8 - 11.4 = 3.4; 20.4 + 2.1 = 22.5
    sub_rev, svc_rev = 9.6, 5.2
    total_rev = round(sub_rev + svc_rev, 1)
    opex = 11.4
    op_inc = round(total_rev - opex, 1)
    op_margin = round((op_inc / total_rev) * 100, 1)
    prior_cash, cash_delta = 20.4, 2.1
    ending_cash = round(prior_cash + cash_delta, 1)

    doc.paragraph(
        f"Ms. Alvarez presented the unaudited Q1 2026 financial statements. "
        f"Total quarterly revenue reached ${total_rev:.1f} million, comprising "
        f"${sub_rev:.1f} million in recurring contract logistics and "
        f"${svc_rev:.1f} million in brokerage and value-added services. Total "
        f"operating expenses were ${opex:.1f} million, producing operating "
        f"income of ${op_inc:.1f} million (an operating margin of {op_margin:.1f}%)."
    )
    doc.paragraph(
        f"Unrestricted cash and short-term investments closed the quarter at "
        f"${ending_cash:.1f} million, an increase of ${cash_delta:.1f} million "
        f"over the ${prior_cash:.1f} million balance at year-end 2025. Days "
        f"sales outstanding improved by four days to 38 days following automated "
        f"electronic invoicing rollout."
    )

    doc.heading(1, "4. Action Items")

    action_items = [
        (
            "AI-01",
            "Finalize Newark cross-dock automation vendor contract and delivery milestones",
            "Marcus Reid",
            "2026-05-08",
            "Completed",
            "status-green",
        ),
        (
            "AI-02",
            "Deliver revised Midwest cold-storage lease sensitivity model to Audit Committee",
            "Patricia Alvarez",
            "2026-05-15",
            "In progress",
            "status-amber",
        ),
        (
            "AI-03",
            "Complete SOC 2 Type II penetration remediation items for dispatch portal",
            "Samuel Goldstein",
            "2026-04-30",
            "Overdue",
            "status-red",
        ),
        (
            "AI-04",
            "Publish updated supplier fuel-surcharge index policy for enterprise contracts",
            "David Okafor",
            "2026-05-22",
            "Completed",
            "status-green",
        ),
        (
            "AI-05",
            "Prepare executive succession benchmark study for Compensation Committee",
            "Kenneth Brooks",
            "2026-06-05",
            "In progress",
            "status-amber",
        ),
        (
            "AI-06",
            "Submit environmental emissions baseline audit for fleet electrification grant",
            "Fiona Gallagher",
            "2026-05-01",
            "At risk",
            "status-red",
        ),
        (
            "AI-07",
            "Approve Q3 regional driver recruitment budget and retention bonus structure",
            "Marcus Reid",
            "2026-05-29",
            "On track",
            "status-green",
        ),
        (
            "AI-08",
            "Review insurance cyber-liability coverage limits ahead of July renewal",
            "Nadia Benali",
            "2026-06-12",
            "Pending review",
            "status-amber",
        ),
    ]

    doc.table(
        [[cell("No."), cell("Action"), cell("Owner"), cell("Due date"), cell("Status")]],
        [
            [
                cell(no),
                cell(action),
                cell(owner),
                cell(due),
                cell(status, cls=st_cls),
            ]
            for no, action, owner, due, status, st_cls in action_items
        ],
        cls="actions",
        col_widths=["9%", "44%", "18%", "13%", "16%"],
    )

    doc.heading(1, "5. Resolutions Adopted")

    resolutions = [
        (
            "RESOLVED, that the Board hereby approves the Q1 2026 unaudited "
            "financial statements as presented by the Chief Financial Officer "
            "and authorizes management to distribute the quarterly shareholder "
            "summary report on May 4, 2026 following final Audit Committee sign-off."
        ),
        (
            "RESOLVED, that capital expenditures of up to $3.2 million are "
            "authorized for Phase II automated sorting equipment at the Columbus "
            "distribution hub, subject to fixed-price vendor warranties, quarterly "
            "milestone reviews by the Chief Operating Officer, and compliance with "
            "the 2026 capital allocation policy."
        ),
        (
            "RESOLVED, that the Chief Executive Officer and General Counsel are "
            "authorized to negotiate and execute a five-year commercial lease "
            "for up to 140,000 square feet of temperature-controlled warehouse "
            "space in Indianapolis, provided total annual base rent does not "
            "exceed $1.65 million during the initial term."
        ),
        (
            "RESOLVED, that the revised Information Security and Vendor Access "
            "Governance Policy dated April 2026 is adopted effective immediately, "
            "requiring mandatory quarterly access recertification for all "
            "privileged enterprise systems and immediate remediation of critical "
            "audit findings within thirty calendar days."
        ),
        (
            "RESOLVED, that the Board approves renewal of the company's "
            "$15.0 million revolving credit facility with First Harbor Bank "
            "through June 30, 2029 on the terms summarized in the Treasury "
            "memorandum distributed to directors prior to the meeting."
        ),
    ]
    doc.ol(resolutions, list_style="decimal", cls="resolutions")

    doc.heading(1, "6. Adjournment")
    doc.paragraph(
        "There being no further business to come before the Board, the Chair "
        "adjourned the meeting at 11:45 AM EDT."
    )
    doc.labeled_paragraph(
        "Next meeting:",
        "Thursday, July 23, 2026, at 9:00 AM EDT in Boardroom 14A at Corporate "
        "Headquarters, Boston, MA, with remote video participation available "
        "for independent directors.",
    )
    doc.paragraph(
        "Respectfully submitted, Daniel Cho, Corporate Secretary.",
        cls="signoff",
    )

    return doc


def build_product_catalog() -> DocBuilder:
    css = """
@page {
  size: A4;
  margin: 15mm 16mm;
}
body {
  font-family: Verdana, Arial, sans-serif;
  font-size: 9pt;
  line-height: 1.38;
  color: #1f2937;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 16pt;
  color: #111827;
  margin: 0 0 6px 0;
  border-bottom: 2px solid #374151;
  padding-bottom: 6px;
}
.subtitle {
  font-size: 9pt;
  color: #4b5563;
  margin: 0 0 12px 0;
}
h2 {
  font-size: 11.5pt;
  color: #1f2937;
  margin: 14px 0 4px 0;
}
p.cat-intro {
  margin: 2px 0 6px 0;
  color: #374151;
}
table.catalog {
  width: 100%;
  border-collapse: collapse;
  margin: 4px 0 12px 0;
  font-size: 8.8pt;
}
table.catalog caption {
  caption-side: top;
  text-align: left;
  font-weight: bold;
  font-size: 9pt;
  color: #374151;
  margin-bottom: 4px;
}
table.catalog tr {
  break-inside: avoid;
}
table.catalog th,
table.catalog td {
  border: 1px solid #9ca3af;
  padding: 5px 7px;
  vertical-align: middle;
}
table.catalog thead th {
  background-color: #e5e7eb;
  color: #111827;
  text-align: left;
  font-weight: bold;
}
th.price,
td.price {
  text-align: right;
}
ul.notes {
  margin: 6px 0;
  padding-left: 20px;
}
ul.notes li {
  margin-bottom: 4px;
}
"""
    doc = DocBuilder(
        "product_catalog",
        "Alder & Brass Commercial Kitchen Catalog 2026",
        css,
    )

    doc.heading(0, "Alder & Brass Commercial Kitchen Supply — 2026 Catalog")
    doc.paragraph(
        "Wholesale price schedule effective May 1, 2026. All prices are listed "
        "in US dollars (USD) per unit and exclude applicable freight and local "
        "sales tax.",
        cls="subtitle",
    )

    categories = [
        {
            "heading": "Stainless Steel Cookware",
            "intro": (
                "Heavy-gauge 18/8 tri-ply stainless steel cookware built for "
                "induction, gas, and electric commercial ranges."
            ),
            "caption": "Table 1: Stainless Steel Cookware — Sizes and Unit Pricing",
            "products": [
                (
                    "CW-101",
                    "Tri-Ply Heavy Stock Pot with Lid",
                    [
                        ("12 Qt (26 cm)", 7800),
                        ("20 Qt (32 cm)", 11400),
                        ("32 Qt (38 cm)", 16200),
                    ],
                ),
                (
                    "CW-108",
                    "Straight-Sided Saute Pan",
                    [
                        ("3 Qt (24 cm)", 4650),
                        ("5 Qt (28 cm)", 6200),
                        ("7 Qt (32 cm)", 7950),
                    ],
                ),
                (
                    "CW-115",
                    "Riveted Commercial Fry Pan",
                    [
                        ("10 in (25 cm)", 3400),
                        ("12 in (30 cm)", 4350),
                    ],
                ),
                (
                    "CW-122",
                    "Tapered Reduction Saucepan",
                    [
                        ("2 Qt (18 cm)", 3100),
                        ("4 Qt (22 cm)", 4200),
                    ],
                ),
            ],
        },
        {
            "heading": "Food Storage Containers",
            "intro": (
                "NSF-listed polycarbonate and polypropylene storage vessels "
                "with graduated metric and US volume markings."
            ),
            "caption": "Table 2: Commercial Food Storage Containers — Sizes and Unit Pricing",
            "products": [
                (
                    "FS-204",
                    "Clear Square Polycarbonate Container",
                    [
                        ("4 Qt", 850),
                        ("8 Qt", 1325),
                        ("12 Qt", 1790),
                    ],
                ),
                (
                    "FS-212",
                    "Round Translucent Ingredient Tub",
                    [
                        ("6 Qt", 720),
                        ("12 Qt", 1180),
                    ],
                ),
                (
                    "FS-220",
                    "Heavy-Duty Bulk Ingredient Bin with Lid",
                    [
                        ("21 Gal (Mobile)", 14800),
                        ("27 Gal (Mobile)", 17400),
                        ("36 Gal (Mobile)", 21200),
                    ],
                ),
                (
                    "FS-231",
                    "Steam Table Polycarbonate Food Pan",
                    [
                        ("1/3 Size, 4 in Deep", 940),
                        ("1/2 Size, 6 in Deep", 1360),
                    ],
                ),
            ],
        },
        {
            "heading": "Commercial Bakeware",
            "intro": (
                "16-gauge anodized aluminum pans engineered for even heat "
                "distribution in high-volume deck and convection ovens."
            ),
            "caption": "Table 3: Commercial Aluminum Bakeware — Sizes and Unit Pricing",
            "products": [
                (
                    "BK-305",
                    "Wire-Reinforced Aluminum Sheet Pan",
                    [
                        ("Quarter Size (9 x 13 in)", 890),
                        ("Half Size (13 x 18 in)", 1350),
                        ("Full Size (18 x 26 in)", 2150),
                    ],
                ),
                (
                    "BK-314",
                    "Anodized Round Layer Cake Pan",
                    [
                        ("8 in Diameter x 2 in", 1120),
                        ("10 in Diameter x 2 in", 1480),
                    ],
                ),
                (
                    "BK-322",
                    "Aluminized Steel Pullman Loaf Pan",
                    [
                        ("9 x 4 x 4 in", 1840),
                        ("13 x 4 x 4 in", 2460),
                        ("16 x 4 x 4 in", 2990),
                    ],
                ),
                (
                    "BK-330",
                    "Perforated Baguette Baking Tray",
                    [
                        ("4-Channel (18 x 26 in)", 2850),
                        ("5-Channel (18 x 26 in)", 3150),
                    ],
                ),
            ],
        },
        {
            "heading": "Tabletop & Serving Ware",
            "intro": (
                "Vitrified porcelain and brushed stainless serving pieces "
                "designed for banquet halls and full-service dining rooms."
            ),
            "caption": "Table 4: Tabletop & Serving Ware — Sizes and Unit Pricing",
            "products": [
                (
                    "TS-402",
                    "Vitrified White Porcelain Rim Plate (Case of 12)",
                    [
                        ("7 in Appetizer", 4200),
                        ("10.5 in Dinner", 6800),
                        ("12 in Charger", 8400),
                    ],
                ),
                (
                    "TS-411",
                    "Double-Wall Insulated Beverage Server",
                    [
                        ("1.0 L (34 oz)", 3650),
                        ("1.5 L (50 oz)", 4400),
                    ],
                ),
                (
                    "TS-419",
                    "Satin Stainless Oval Banquet Platter",
                    [
                        ("14 in", 1950),
                        ("18 in", 2680),
                        ("22 in", 3450),
                    ],
                ),
                (
                    "TS-427",
                    "Roll-Top Rectangular Chafer with Fuel Holders",
                    [
                        ("4 Qt Half-Size", 11800),
                        ("8 Qt Full-Size", 16900),
                    ],
                ),
            ],
        },
    ]

    for cat in categories:
        doc.heading(1, cat["heading"])
        doc.paragraph(cat["intro"], cls="cat-intro")

        body_rows = []
        for sku, prod_name, variants in cat["products"]:
            span = len(variants)
            assert span in (2, 3)
            for idx, (size_label, price_cents) in enumerate(variants):
                if idx == 0:
                    body_rows.append(
                        [
                            cell(sku, rowspan=span),
                            cell(prod_name, rowspan=span),
                            cell(size_label),
                            cell(fmt_money(price_cents), cls="price"),
                        ]
                    )
                else:
                    body_rows.append(
                        [
                            cell(size_label),
                            cell(fmt_money(price_cents), cls="price"),
                        ]
                    )

        doc.table(
            [[
                cell("SKU"),
                cell("Product"),
                cell("Size"),
                cell("Price", cls="price"),
            ]],
            body_rows,
            caption=cat["caption"],
            cls="catalog",
            col_widths=["13%", "45%", "27%", "15%"],
        )

    doc.heading(1, "Ordering Notes")
    ordering_notes = [
        "Minimum wholesale purchase order is $250.00 before freight and taxes.",
        "Volume discounts apply automatically: 5% off orders over $2,500 and 10% off orders over $7,500.",
        "In-stock items ship within two business days from our Newark, Dallas, or Portland warehouses.",
        "Orders exceeding $1,500 qualify for complimentary standard dock-to-dock LTL freight within the contiguous United States.",
        "Damaged or short-shipped cartons must be noted on the carrier bill of lading and reported within five business days.",
        "Approved commercial accounts receive Net 30 payment terms; new accounts require prepayment by card or ACH.",
    ]
    doc.ul(ordering_notes, cls="notes")

    return doc


def build_survey_results() -> DocBuilder:
    css = """
@page {
  size: letter;
  margin: 0.72in 0.72in;
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  line-height: 1.4;
  color: #1e293b;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 16pt;
  color: #0f172a;
  margin: 0 0 6px 0;
  border-bottom: 2px solid #334155;
  padding-bottom: 6px;
}
.report-meta {
  font-size: 9pt;
  color: #475569;
  margin: 0 0 12px 0;
}
h2 {
  font-size: 12pt;
  color: #0f172a;
  margin: 15px 0 6px 0;
}
h3 {
  font-size: 10pt;
  color: #334155;
  margin: 10px 0 4px 0;
}
p {
  margin: 4px 0 8px 0;
}
table.likert {
  width: 100%;
  border-collapse: collapse;
  margin: 8px 0 12px 0;
  font-size: 8.8pt;
  border: 1px solid #94a3b8;
}
table.likert tr {
  break-inside: avoid;
}
table.likert th,
table.likert td {
  border: none;
  padding: 6px 7px;
  vertical-align: middle;
}
table.likert thead th {
  background-color: #dbe6f2;
  color: #0f172a;
  font-weight: bold;
}
table.likert tbody tr:nth-child(odd) td {
  background-color: #ffffff;
}
table.likert tbody tr:nth-child(even) td {
  background-color: #eef4fa;
}
.center {
  text-align: center;
}
.left {
  text-align: left;
}
ol.findings {
  margin: 6px 0 10px 0;
  padding-left: 28px;
}
ol.findings li {
  margin-bottom: 7px;
}
"""
    doc = DocBuilder(
        "survey_results",
        "2026 Annual Employee Engagement Survey Results",
        css,
    )

    invited = 480
    responded = 414
    response_rate = round((responded / invited) * 100, 1)

    # (Question, Strongly agree, Agree, Neutral, Disagree, Strongly disagree)
    likert_rows = [
        ("I understand how my role contributes to company goals.", 38, 46, 10, 4, 2),
        ("My direct manager provides clear and timely feedback.", 34, 43, 13, 7, 3),
        ("I have the tools and software required to work efficiently.", 26, 44, 16, 10, 4),
        ("Cross-departmental teams collaborate effectively on shared projects.", 18, 37, 22, 16, 7),
        ("Senior leadership communicates strategic priorities transparently.", 24, 41, 19, 11, 5),
        ("My workload is sustainable over the long term.", 15, 36, 21, 19, 9),
        ("I see realistic opportunities for career growth within the company.", 21, 35, 22, 14, 8),
        ("My workplace environment promotes respect and inclusion.", 42, 43, 9, 4, 2),
        ("Recognition and rewards fairly reflect individual contributions.", 19, 34, 24, 15, 8),
        ("I would recommend this organization as a strong place to work.", 31, 45, 14, 6, 4),
    ]
    for q, sa, a, n, d, sd in likert_rows:
        assert sa + a + n + d + sd == 100, f"Row does not sum to 100: {q}"

    fav_scores = [(q, sa + a, d + sd) for q, sa, a, _n, d, sd in likert_rows]
    avg_fav = round(sum(f for _, f, _ in fav_scores) / len(fav_scores), 1)
    top_q, top_fav, _ = max(fav_scores, key=lambda x: x[1])
    low_q, low_fav, low_unfav = min(fav_scores, key=lambda x: x[1])
    recommend_fav = likert_rows[-1][1] + likert_rows[-1][2]
    workload_unfav = likert_rows[5][4] + likert_rows[5][5]
    collab_unfav = likert_rows[3][4] + likert_rows[3][5]
    manager_fav = likert_rows[1][1] + likert_rows[1][2]

    doc.heading(0, "2026 Annual Employee Engagement Survey Results")
    doc.paragraph(
        "Prepared by People Analytics | Survey Window: March 9 – March 27, 2026 "
        "| All Offices Combined",
        cls="report-meta",
    )

    doc.heading(1, "Executive Summary")

    doc.heading(2, "Methodology and Participation")
    doc.paragraph(
        f"The 2026 engagement survey was administered confidentially across "
        f"all six regional offices. Out of {invited} eligible full-time "
        f"employees, {responded} submitted completed questionnaires, yielding "
        f"a {response_rate:.1f}% participation rate compared with 81.5% in 2025. "
        f"Each core statement was rated on a five-point Likert scale ranging "
        f"from Strongly agree to Strongly disagree."
    )

    doc.heading(2, "Overall Sentiment Snapshot")
    doc.paragraph(
        f"Across all ten core items, average favorable sentiment (Strongly agree "
        f"plus Agree) reached {avg_fav:.1f}%. Overall advocacy remains healthy, "
        f"with {recommend_fav}% of respondents indicating they would recommend "
        f"the company as a strong place to work. Highest agreement was recorded "
        f"on workplace respect and inclusion ({top_fav}%), while long-term "
        f"workload sustainability ({low_fav}% favorable; {low_unfav}% unfavorable) "
        f"emerged as the primary area requiring executive attention."
    )

    doc.heading(1, "Likert Scale Response Distribution")
    doc.heading(2, "Core Workplace and Leadership Items")

    likert_head = [
        [
            cell("Question", rowspan=2, cls="left"),
            cell("Responses (%)", colspan=5, cls="center"),
        ],
        [
            cell("Strongly agree", cls="center"),
            cell("Agree", cls="center"),
            cell("Neutral", cls="center"),
            cell("Disagree", cls="center"),
            cell("Strongly disagree", cls="center"),
        ],
    ]
    likert_body = [
        [
            cell(q, cls="left"),
            cell(str(sa), cls="center"),
            cell(str(a), cls="center"),
            cell(str(n), cls="center"),
            cell(str(d), cls="center"),
            cell(str(sd), cls="center"),
        ]
        for q, sa, a, n, d, sd in likert_rows
    ]
    doc.table(
        likert_head,
        likert_body,
        cls="likert",
        col_widths=["45%", "11%", "11%", "11%", "11%", "11%"],
    )

    doc.heading(1, "Key Findings")

    findings = [
        (
            f"Culture and alignment anchor employee engagement: {top_fav}% "
            f"agreed or strongly agreed that the workplace promotes respect and "
            f"inclusion, and {likert_rows[0][1] + likert_rows[0][2]}% clearly "
            f"connect their daily role to company objectives."
        ),
        (
            f"Frontline management performance improved year over year, with "
            f"{manager_fav}% reporting that direct managers provide clear and "
            f"timely feedback following last year's coaching workshops."
        ),
        (
            f"Workload sustainability represents the sharpest risk factor: only "
            f"{low_fav}% rated their workload sustainable, while {workload_unfav}% "
            f"disagreed or strongly disagreed, concentrated primarily in client "
            f"implementation and finance operations."
        ),
        (
            f"Cross-functional handoffs show persistent friction, with "
            f"{collab_unfav}% expressing dissatisfaction with inter-departmental "
            f"collaboration and citing unclear ownership during quarterly launches."
        ),
        (
            f"Career progression ({likert_rows[6][1] + likert_rows[6][2]}% "
            f"favorable) and recognition fairness "
            f"({likert_rows[8][1] + likert_rows[8][2]}% favorable) recorded the "
            f"highest Neutral shares (22% and 24%), signaling an opportunity to "
            f"publish clearer competency ladders."
        ),
        (
            f"Overall employer advocacy held steady at {recommend_fav}% favorable "
            f"with only {likert_rows[-1][4] + likert_rows[-1][5]}% unfavorable, "
            f"indicating strong organizational loyalty despite operational strain."
        ),
    ]
    doc.ol(findings, list_style="upper-roman", cls="findings")

    doc.heading(1, "Recommended Action Plan")

    doc.heading(2, "Short-Term Priorities (Q2 – Q3 2026)")
    doc.paragraph(
        "Department heads will conduct workload capacity audits in client "
        "implementation and finance by June 15, 2026, reallocating recurring "
        "manual reporting tasks and approving two backfill requisitions. "
        "Product and operations leads will institute standardized RACI charters "
        "for all multi-department initiatives."
    )

    doc.heading(2, "Medium-Term Initiatives (Q4 2026 – Q1 2027)")
    doc.paragraph(
        "Human Resources will roll out transparent role leveling frameworks "
        "across engineering, operations, and commercial teams prior to the "
        "annual review cycle, paired with bi-annual pulse checks to track "
        "progress against the workload and collaboration benchmarks established "
        "in this report."
    )

    return doc


def build_it_access_request() -> DocBuilder:
    css = """
@page {
  size: letter;
  margin: 0.72in 0.72in 0.85in 0.72in;
  @bottom-center {
    content: "Page " counter(page) " of " counter(pages);
    font-family: Arial, Helvetica, sans-serif;
    font-size: 9pt;
    color: #4b5563;
  }
}
body {
  font-family: Arial, Helvetica, sans-serif;
  font-size: 9.5pt;
  line-height: 1.42;
  color: #111827;
  margin: 0;
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}
h1 {
  font-size: 16pt;
  color: #111827;
  margin: 0 0 6px 0;
  border-bottom: 2px solid #1f2937;
  padding-bottom: 6px;
}
.form-intro {
  font-size: 9pt;
  color: #4b5563;
  margin: 0 0 12px 0;
}
h2 {
  font-size: 11.5pt;
  color: #1f2937;
  margin: 16px 0 6px 0;
}
p {
  margin: 6px 0 10px 0;
}
table {
  width: 100%;
  border-collapse: collapse;
  margin: 6px 0 12px 0;
  font-size: 9pt;
}
tr {
  break-inside: avoid;
}
table.borderless td {
  border: none;
  padding: 4px 8px 4px 0;
  vertical-align: top;
}
table.borderless td.lbl {
  font-weight: bold;
  color: #374151;
}
table.bordered th,
table.bordered td {
  border: 1px solid #9ca3af;
  padding: 6px 8px;
  vertical-align: middle;
}
table.bordered thead th {
  background-color: #e5e7eb;
  color: #111827;
  font-weight: bold;
  text-align: left;
}
th.center,
td.center {
  text-align: center;
}
table.approvals td {
  padding: 12px 8px;
}
"""
    doc = DocBuilder(
        "it_access_request",
        "IT System Access Request Form",
        css,
    )

    doc.heading(0, "IT System Access Request Form")
    doc.paragraph(
        "Identity & Access Management (IAM) — Form IAM-204. Complete all "
        "sections and obtain required approvals prior to ticket provisioning.",
        cls="form-intro",
    )

    doc.heading(1, "Requester Details")

    requester_pairs = [
        ("Request ID", "IAM-2026-0418", "Request Date", "May 18, 2026"),
        ("Employee Name", "Hannah Lindqvist", "Employee ID", "EMP-08412"),
        ("Department", "Financial Operations", "Cost Center", "CC-4100"),
        ("Job Title", "Senior Revenue Analyst", "Work Location", "Chicago HQ"),
        ("Direct Manager", "Robert Takahashi", "Effective Date", "June 1, 2026"),
        ("Employment Type", "Full-Time Regular", "Request Type", "Role Modification"),
    ]
    doc.table(
        [],
        [
            [
                cell(l1, cls="lbl"),
                cell(v1),
                cell(l2, cls="lbl"),
                cell(v2),
            ]
            for l1, v1, l2, v2 in requester_pairs
        ],
        cls="borderless",
        col_widths=["18%", "32%", "18%", "32%"],
    )

    doc.heading(1, "Requested System Permissions")

    # (System name, Read, Write, Admin)
    systems = [
        ("ERP General Ledger (SAP S/4HANA)", True, True, False),
        ("Billing & Invoicing Portal", True, True, False),
        ("CRM Customer Account Records", True, False, False),
        ("Enterprise Data Warehouse (Analytics)", True, True, False),
        ("Revenue Recognition Engine", True, True, True),
        ("Expense Management System", True, False, False),
        ("Document Repository (Finance SharePoint)", True, True, False),
        ("Treasury Banking Gateway", True, False, False),
        ("Payroll & HRIS Portal", False, False, False),
        ("Production Cloud Console (AWS)", False, False, False),
    ]

    read_cnt = sum(1 for _, r, _, _ in systems if r)
    write_cnt = sum(1 for _, _, w, _ in systems if w)
    admin_cnt = sum(1 for _, _, _, a in systems if a)

    doc.paragraph(
        f"Select only the minimum privilege levels required for the requester's "
        f"assigned responsibilities. This submission requests {read_cnt} Read, "
        f"{write_cnt} Write, and {admin_cnt} Admin entitlements across "
        f"{len(systems)} enterprise systems."
    )

    doc.table(
        [[
            cell("System"),
            cell("Read", cls="center"),
            cell("Write", cls="center"),
            cell("Admin", cls="center"),
        ]],
        [
            [
                cell(sys_name),
                cell(
                    "",
                    cls="center",
                    checkbox={"checked": r, "kind": "input"},
                ),
                cell(
                    "",
                    cls="center",
                    checkbox={"checked": w, "kind": "input"},
                ),
                cell(
                    "",
                    cls="center",
                    checkbox={"checked": a, "kind": "input"},
                ),
            ]
            for sys_name, r, w, a in systems
        ],
        cls="bordered",
        col_widths=["58%", "14%", "14%", "14%"],
    )

    doc.heading(1, "Business Justification")
    doc.paragraph(
        "Effective June 1, 2026, Hannah Lindqvist transitions from Staff "
        "Accountant to Senior Revenue Analyst within Financial Operations. "
        "Her expanded duties include preparing monthly ASC 606 deferred "
        "revenue schedules, posting approved revenue journal adjustments in "
        "the ERP General Ledger, reconciling contract billing milestones "
        "against CRM records, and maintaining recognition rule templates in "
        "the Revenue Recognition Engine."
    )
    doc.paragraph(
        "Read-only access to the Treasury Banking Gateway and Expense "
        "Management System is required strictly for cash-receipt matching and "
        "quarter-end audit tie-outs. No access to Payroll, HRIS, or Production "
        "Cloud infrastructure is requested, maintaining strict segregation of "
        "duties under the company's SOX internal control framework."
    )

    doc.heading(1, "Data Governance & Security Acknowledgment")
    doc.paragraph(
        "All granted entitlements are subject to quarterly manager "
        "recertification and automated inactivity revocation after 90 days. "
        "The Admin entitlement for the Revenue Recognition Engine is scoped to "
        "configuration rules only and remains paired with mandatory dual-control "
        "approval before period close."
    )

    doc.heading(1, "Approvals")

    approvers = [
        ("Line Manager", "Robert Takahashi", "____________", ""),
        ("Finance Data Owner", "Denise Morales", "____________", ""),
        ("Information Security", "Arjun Patel", "____________", ""),
        ("IT Provisioning Lead", "Kevin O'Connor", "____________", ""),
    ]
    doc.table(
        [[cell("Role"), cell("Approver Name"), cell("Signature"), cell("Date")]],
        [
            [cell(role), cell(name), cell(sig, cls="center"), cell(dt)]
            for role, name, sig, dt in approvers
        ],
        cls="bordered approvals",
        col_widths=["26%", "26%", "28%", "20%"],
    )

    return doc


def write_document(doc: DocBuilder, out_dir: Path) -> None:
    html_path = out_dir / f"{doc.name}.html"
    truth_path = out_dir / f"{doc.name}.truth.json"

    html_path.write_text(doc.render_html(), encoding="utf-8")
    with truth_path.open("w", encoding="utf-8") as fh:
        json.dump(doc.truth_dict(), fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_j.py OUTPUT_DIR\n")
        return 1

    out_dir = Path(argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        build_hotel_folio,
        build_board_minutes,
        build_product_catalog,
        build_survey_results,
        build_it_access_request,
    ]
    for build_fn in builders:
        doc = build_fn()
        write_document(doc, out_dir)

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
