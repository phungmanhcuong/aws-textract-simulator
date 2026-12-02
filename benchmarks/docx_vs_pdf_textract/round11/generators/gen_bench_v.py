#!/usr/bin/env python3
"""Generate deterministic ReportLab benchmark PDFs and matching ground-truth JSON."""

from decimal import Decimal
import json
from pathlib import Path
import sys
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    Flowable,
    HRFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def esc(text: str) -> str:
    """Escape plain text for ReportLab Paragraph XML markup."""
    return xml_escape(text, {'"': "&quot;", "'": "&#39;"})   # entities restored: the page capture decoded them


def fmt_money(amount: Decimal) -> str:
    """Format a Decimal amount as US dollars with thousands separators."""
    return f"${amount:,.2f}"


class CheckboxSpec:
    """Declarative specification for a checkbox cell."""

    def __init__(self, checked: bool, kind: str = "drawn") -> None:
        self.checked = bool(checked)
        self.kind = kind


class DrawnCheckbox(Flowable):
    """Vector square checkbox with an optional drawn cross mark (no text)."""

    def __init__(self, checked: bool = False, size: float = 11.0) -> None:
        super().__init__()
        self.checked = bool(checked)
        self.size = float(size)
        self.width = self.size
        self.height = self.size

    def draw(self) -> None:
        c = self.canv
        s = self.size
        c.saveState()
        c.setStrokeColor(colors.black)
        c.setFillColor(colors.white)
        c.setLineWidth(0.9)
        c.rect(0, 0, s, s, stroke=1, fill=1)
        if self.checked:
            c.setLineWidth(1.3)
            pad = 2.2
            c.line(pad, pad, s - pad, s - pad)
            c.line(pad, s - pad, s - pad, pad)
        c.restoreState()


def make_styles() -> dict[str, ParagraphStyle]:
    """Create shared ParagraphStyles using only ReportLab built-in fonts."""
    return {
        "letterhead_name": ParagraphStyle(
            "letterhead_name",
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=colors.HexColor("#1B2A4A"),
            spaceAfter=1,
        ),
        "letterhead_detail": ParagraphStyle(
            "letterhead_detail",
            fontName="Helvetica",
            fontSize=8.5,
            leading=11,
            textColor=colors.HexColor("#444444"),
            spaceAfter=1,
        ),
        "title": ParagraphStyle(
            "title",
            fontName="Helvetica-Bold",
            fontSize=15,
            leading=19,
            textColor=colors.HexColor("#111111"),
            spaceBefore=4,
            spaceAfter=8,
            keepWithNext=True,
        ),
        "h1": ParagraphStyle(
            "h1",
            fontName="Helvetica-Bold",
            fontSize=11.5,
            leading=15,
            textColor=colors.HexColor("#1B2A4A"),
            spaceBefore=10,
            spaceAfter=5,
            keepWithNext=True,
        ),
        "h2": ParagraphStyle(
            "h2",
            fontName="Helvetica-Bold",
            fontSize=10,
            leading=13.5,
            textColor=colors.HexColor("#2C3E50"),
            spaceBefore=8,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "body": ParagraphStyle(
            "body",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13,
            textColor=colors.black,
            spaceAfter=5,
        ),
        "meta": ParagraphStyle(
            "meta",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#333333"),
            spaceAfter=4,
        ),
        "note": ParagraphStyle(
            "note",
            fontName="Helvetica-Oblique",
            fontSize=8.5,
            leading=12,
            textColor=colors.HexColor("#333333"),
            spaceBefore=6,
            spaceAfter=4,
        ),
        "caption": ParagraphStyle(
            "caption",
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=12.5,
            textColor=colors.HexColor("#222222"),
            spaceBefore=6,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "list_num": ParagraphStyle(
            "list_num",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13,
            leftIndent=26,
            bulletIndent=6,
            bulletFontName="Helvetica-Bold",
            bulletFontSize=9.5,
            spaceAfter=4,
        ),
        "list_bullet": ParagraphStyle(
            "list_bullet",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13,
            leftIndent=20,
            bulletIndent=8,
            bulletFontName="Helvetica",
            bulletFontSize=9.5,
            spaceAfter=3.5,
        ),
        "label_val": ParagraphStyle(
            "label_val",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13,
            spaceAfter=3.5,
        ),
        "cell": ParagraphStyle(
            "cell",
            fontName="Helvetica",
            fontSize=8.5,
            leading=11,
            alignment=TA_LEFT,
        ),
        "cell_right": ParagraphStyle(
            "cell_right",
            fontName="Helvetica",
            fontSize=8.5,
            leading=11,
            alignment=TA_RIGHT,
        ),
        "cell_center": ParagraphStyle(
            "cell_center",
            fontName="Helvetica",
            fontSize=8.5,
            leading=11,
            alignment=TA_CENTER,
        ),
        "cell_bold": ParagraphStyle(
            "cell_bold",
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            alignment=TA_LEFT,
        ),
        "cell_bold_right": ParagraphStyle(
            "cell_bold_right",
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            alignment=TA_RIGHT,
        ),
        "cell_bold_center": ParagraphStyle(
            "cell_bold_center",
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            alignment=TA_CENTER,
        ),
        "cell_header": ParagraphStyle(
            "cell_header",
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            textColor=colors.white,
            alignment=TA_LEFT,
        ),
        "cell_header_right": ParagraphStyle(
            "cell_header_right",
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            textColor=colors.white,
            alignment=TA_RIGHT,
        ),
        "cell_header_center": ParagraphStyle(
            "cell_header_center",
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            textColor=colors.white,
            alignment=TA_CENTER,
        ),
        "cell_body_normal": ParagraphStyle(
            "cell_body_normal",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13,
            alignment=TA_LEFT,
        ),
        "cell_body_bold": ParagraphStyle(
            "cell_body_bold",
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=13,
            alignment=TA_LEFT,
        ),
    }


class DocumentBuilder:
    """Build a ReportLab story and its ground-truth structure from the same data."""

    def __init__(self, filename: str, styles: dict[str, ParagraphStyle]) -> None:
        self.filename = filename
        self.styles = styles
        self.story: list[Flowable] = []
        self.truth: dict = {
            "document": filename,
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
        }

    def add_spacer(self, height: float) -> None:
        self.story.append(Spacer(1, height))

    def add_hr(self, color=colors.HexColor("#1B2A4A"), thickness: float = 0.8) -> None:
        self.story.append(
            HRFlowable(
                width="100%",
                thickness=thickness,
                color=color,
                spaceBefore=3,
                spaceAfter=6,
            )
        )

    def add_page_break(self) -> None:
        self.story.append(PageBreak())

    def add_heading(self, text: str, level: int, style_name: str) -> None:
        self.story.append(Paragraph(esc(text), self.styles[style_name]))
        self.truth["headings"].append({"text": text, "level": level})

    def add_paragraph(self, text: str, style_name: str = "body") -> None:
        self.story.append(Paragraph(esc(text), self.styles[style_name]))

    def add_label_value(
        self, label: str, value: str, style_name: str = "label_val"
    ) -> None:
        markup = f"<b>{esc(label)}</b> {esc(value)}"
        self.story.append(Paragraph(markup, self.styles[style_name]))

    def add_list_items(
        self, items: list[tuple[str | None, str]], style_name: str
    ) -> None:
        style = self.styles[style_name]
        for label, text in items:
            bullet_glyph = "\u2022" if label is None else label
            self.story.append(Paragraph(esc(text), style, bulletText=bullet_glyph))
            self.truth["list_items"].append({"text": text, "label": label})

    def add_table(
        self,
        rows: list[list],
        col_widths: list[float],
        style_cmds: list[tuple],
        header_rows: int = 1,
        caption: str | None = None,
        merges: list[list[int]] | None = None,
        repeat_rows: int = 0,
        cell_style_fn=None,
        row_heights: list[float] | None = None,
    ) -> None:
        if caption is not None:
            self.story.append(Paragraph(esc(caption), self.styles["caption"]))

        merge_list = [list(m) for m in (merges or [])]
        covered: set[tuple[int, int]] = set()
        span_cmds: list[tuple] = []
        for r, c, rs, cs in merge_list:
            span_cmds.append(("SPAN", (c, r), (c + cs - 1, r + rs - 1)))
            for rr in range(r, r + rs):
                for cc in range(c, c + cs):
                    if (rr, cc) != (r, c):
                        covered.add((rr, cc))

        rl_rows: list[list] = []
        truth_cells: list[list[str | None]] = []

        for r_idx, row in enumerate(rows):
            rl_row = []
            t_row: list[str | None] = []
            for c_idx, raw in enumerate(row):
                if (r_idx, c_idx) in covered:
                    rl_row.append("")
                    t_row.append(None)
                    continue

                if isinstance(raw, CheckboxSpec):
                    rl_row.append(DrawnCheckbox(checked=raw.checked, size=11.0))
                    t_row.append("")
                    self.truth["checkboxes"].append(
                        {
                            "checked": raw.checked,
                            "in_table": True,
                            "kind": raw.kind,
                        }
                    )
                    continue

                if raw is None or raw == "":
                    rl_row.append("")
                    t_row.append("")
                    continue

                c_style = (
                    cell_style_fn(r_idx, c_idx)
                    if cell_style_fn is not None
                    else self.styles["cell"]
                )
                if isinstance(raw, list):
                    markup = "<br/>".join(esc(line) for line in raw)
                    rl_row.append(Paragraph(markup, c_style))
                    t_row.append(" ".join(raw))
                else:
                    text = str(raw)
                    rl_row.append(Paragraph(esc(text), c_style))
                    t_row.append(text)

            rl_rows.append(rl_row)
            truth_cells.append(t_row)

        table = Table(
            rl_rows,
            colWidths=col_widths,
            rowHeights=row_heights,
            repeatRows=repeat_rows,
            hAlign="LEFT",
            style=TableStyle(list(style_cmds) + span_cmds),
        )
        self.story.append(table)
        self.truth["tables"].append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": merge_list,
            }
        )

    def write(
        self,
        out_dir: Path,
        pagesize,
        margins: tuple[float, float, float, float],
        on_page=None,
    ) -> None:
        left, right, top, bottom = margins
        pdf_path = out_dir / self.filename
        truth_path = out_dir / f"{Path(self.filename).stem}.truth.json"

        doc = SimpleDocTemplate(
            str(pdf_path),
            pagesize=pagesize,
            leftMargin=left,
            rightMargin=right,
            topMargin=top,
            bottomMargin=bottom,
            title=self.truth["headings"][0]["text"] if self.truth["headings"] else self.filename,
            author="Benchmark Generator",
            creator="gen_bench_v.py",
            invariant=1,
        )
        if on_page is not None:
            doc.build(self.story, onFirstPage=on_page, onLaterPages=on_page)
        else:
            doc.build(self.story)

        with truth_path.open("w", encoding="utf-8") as f:
            json.dump(self.truth, f, ensure_ascii=False, indent=1)
            f.write("\n")


def build_annual_general_meeting_notice(
    out_dir: Path, styles: dict[str, ParagraphStyle]
) -> None:
    """1. annual_general_meeting_notice.pdf (2 pages, A4)."""
    builder = DocumentBuilder("annual_general_meeting_notice.pdf", styles)

    letterhead_lines = [
        ("Northbridge Industrial Holdings PLC", "letterhead_name"),
        (
            "Registered Office: 42 Bishopsgate Plaza, London EC2N 4AH, United Kingdom",
            "letterhead_detail",
        ),
        (
            "Company Registration No. 08472915  |  Tel: +44 (0)20 7946 0821  |  investor.relations@northbridge-holdings.co.uk",
            "letterhead_detail",
        ),
    ]
    for text, st in letterhead_lines:
        builder.add_paragraph(text, st)
    builder.add_hr()

    builder.add_heading("Notice of Annual General Meeting 2025", level=0, style_name="title")

    notice_paragraphs = [
        ("Date of Notice: 14 April 2025", "meta"),
        (
            "Notice is hereby given that the Twelfth Annual General Meeting of Northbridge Industrial Holdings PLC will be held at the Guildhall Conference Suite, 18 Aldermanbury, London EC2V 7HH, on Wednesday, 21 May 2025 at 10:30 AM (BST) to consider and, if thought fit, pass the resolutions set out in the agenda below.",
            "body",
        ),
        (
            "Shareholders registered on the Company's register of members at 6:00 PM on Monday, 19 May 2025 are entitled to attend and vote in person or by proxy. Copies of the 2024 Annual Report, audited financial statements, and Directors' Remuneration Report are available for inspection at the registered office during normal business hours.",
            "body",
        ),
    ]
    for text, st in notice_paragraphs:
        builder.add_paragraph(text, st)

    builder.add_heading("Agenda and Ordinary Business", level=1, style_name="h1")

    agenda_items = [
        (
            "1.",
            "To receive and consider the audited consolidated financial statements of the Company for the financial year ended 31 December 2024, together with the reports of the Directors and the independent external auditor thereon.",
        ),
        (
            "2.",
            "To approve the Directors' Remuneration Report for the financial year ended 31 December 2024, as set out on pages 54 to 71 of the 2024 Annual Report, in accordance with section 439 of the Companies Act 2006.",
        ),
        (
            "3.",
            "To declare a final ordinary dividend of 14.5 pence per ordinary share for the year ended 31 December 2024, payable on 12 June 2025 to shareholders on the register at the close of business on 23 May 2025.",
        ),
        (
            "4.",
            "To re-elect Margaret E. Holloway as Non-Executive Chair of the Board, who retires by rotation in accordance with Article 84 of the Company's Articles of Association and, being eligible, offers herself for re-election.",
        ),
        (
            "5.",
            "To re-elect David K. Osei as Chief Executive Officer and Executive Director of the Company, following the annual Board performance evaluation conducted by the Nomination Committee in February 2025.",
        ),
        (
            "6.",
            "To re-appoint Hargreaves, Finch & Partners LLP as independent statutory auditors of the Company to hold office from the conclusion of this meeting until the conclusion of the next Annual General Meeting.",
        ),
        (
            "7.",
            "To authorise the Audit and Risk Committee to determine the remuneration of the independent statutory auditors for the financial year ending 31 December 2025 on behalf of the Board of Directors.",
        ),
        (
            "8.",
            "To authorise the Directors, pursuant to section 551 of the Companies Act 2006, to allot ordinary shares up to an aggregate nominal amount of GBP 12,500,000, representing approximately one-third of the issued ordinary share capital.",
        ),
    ]
    builder.add_list_items(agenda_items, "list_num")

    builder.add_page_break()

    builder.add_heading("Proxy Voting Form", level=1, style_name="h1")
    builder.add_paragraph(
        "A shareholder who is unable to attend the Annual General Meeting may appoint the Chair of the meeting or another named individual as proxy to exercise all or any rights to attend, speak, and vote on their behalf.",
        "body",
    )
    builder.add_paragraph(
        "Completed proxy forms must reach the Company Registrar, Veridian Share Services Ltd, 10 St Bride Street, London EC4A 4AD, no later than 10:30 AM on Monday, 19 May 2025.",
        "body",
    )
    builder.add_spacer(4)
    builder.add_paragraph(
        "Shareholder Name: ____________________________________   Account Ref: ________________",
        "meta",
    )
    builder.add_paragraph(
        "Appointed Proxy:  ____________________________________   Shares Held: ________________",
        "meta",
    )
    builder.add_spacer(4)

    # (resolution_label, choice) where choice in {"For", "Against", "Abstain"}
    proxy_votes = [
        ("1. Receive 2024 audited financial statements and reports", "For"),
        ("2. Approve Directors' Remuneration Report for 2024", "For"),
        ("3. Declare final dividend of 14.5 pence per ordinary share", "For"),
        ("4. Re-elect Margaret E. Holloway as Non-Executive Chair", "For"),
        ("5. Re-elect David K. Osei as Chief Executive Officer", "Abstain"),
        ("6. Re-appoint Hargreaves, Finch & Partners LLP as auditors", "For"),
        ("7. Authorise Audit Committee to determine auditor remuneration", "For"),
        ("8. Authorise Directors to allot shares under section 551", "Against"),
    ]
    proxy_rows: list[list] = [["Resolution", "For", "Against", "Abstain"]]
    for res_text, vote in proxy_votes:
        proxy_rows.append(
            [
                res_text,
                CheckboxSpec(checked=(vote == "For"), kind="drawn"),
                CheckboxSpec(checked=(vote == "Against"), kind="drawn"),
                CheckboxSpec(checked=(vote == "Abstain"), kind="drawn"),
            ]
        )

    def proxy_cell_style(r: int, c: int) -> ParagraphStyle:
        if r == 0:
            return styles["cell_header"] if c == 0 else styles["cell_header_center"]
        return styles["cell"]

    proxy_style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B2A4A")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F5F7FA")]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#888888")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 0), (-1, -1), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]
    builder.add_table(
        rows=proxy_rows,
        col_widths=[295.27, 64.0, 64.0, 64.0],
        style_cmds=proxy_style_cmds,
        header_rows=1,
        caption="Table 1: Proxy Voting Instructions",
        cell_style_fn=proxy_cell_style,
    )

    builder.add_spacer(14)
    builder.add_paragraph(
        "Signature of Shareholder: _______________________________   Date: ___________________",
        "body",
    )
    builder.add_paragraph(
        "Note: An abstention is not a vote in law and will not be counted in the calculation of the proportion of votes for and against a resolution.",
        "note",
    )

    builder.write(out_dir, pagesize=A4, margins=(54, 54, 50, 50))


def build_equipment_rental_agreement(
    out_dir: Path, styles: dict[str, ParagraphStyle]
) -> None:
    """2. equipment_rental_agreement.pdf (2 pages, Letter)."""
    builder = DocumentBuilder("equipment_rental_agreement.pdf", styles)

    builder.add_heading("Commercial Equipment Rental Agreement", level=0, style_name="title")
    builder.add_paragraph(
        'Agreement No. ERA-2025-0418. This Commercial Equipment Rental Agreement ("Agreement") is entered into as of 05 May 2025 between the Owner and Renter identified below for the temporary lease of industrial construction equipment.',
        "body",
    )

    builder.add_heading("1. Contracting Parties", level=1, style_name="h1")
    parties_rows = [
        ["Owner", "Renter"],
        [
            [
                "Apex Heavy Rentals LLC",
                "1450 Industrial Parkway, Suite 200",
                "Columbus, OH 43228",
                "Contact: Raymond Mercer, Operations Manager",
                "Phone: (614) 555-0194",
            ],
            [
                "Midwest Civil Contractors Inc.",
                "890 Scioto River Boulevard",
                "Dublin, OH 43017",
                "Contact: Elena Vance, Project Director",
                "Phone: (614) 555-0148",
            ],
        ],
    ]
    parties_style_cmds = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    builder.add_table(
        rows=parties_rows,
        col_widths=[252.0, 252.0],
        style_cmds=parties_style_cmds,
        header_rows=1,
        caption=None,
        cell_style_fn=lambda r, c: (
            styles["cell_body_bold"] if r == 0 else styles["cell_body_normal"]
        ),
    )

    builder.add_heading("2. Rental Schedule and Charges", level=1, style_name="h1")
    builder.add_paragraph(
        "The Owner agrees to rent to the Renter the equipment itemized below for deployment at the Westside Transit Depot project site, commencing on 12 May 2025.",
        "body",
    )

    rental_items = [
        ("Skid Steer Loader (Bobcat S650)", "BS650-22-4819", Decimal("245.00"), 10),
        ("Mini Excavator 3.5-Ton (Kubota KX040)", "KX040-23-1104", Decimal("310.00"), 10),
        ("Towable Diesel Generator 45 kVA", "DG45-21-7732", Decimal("165.00"), 12),
        ("Walk-Behind Plate Compactor (Wacker WP1550)", "WP15-24-0593", Decimal("75.00"), 8),
        ("Hydraulic Concrete Breaker Attachment", "HCB-23-3390", Decimal("120.00"), 6),
        ("Portable LED Light Tower (4x320W)", "LT32-22-9041", Decimal("95.00"), 12),
    ]
    rental_rows: list[list] = [["Item", "Serial No.", "Daily rate", "Days", "Total"]]
    grand_total = Decimal("0.00")
    for item_name, serial_no, daily_rate, days in rental_items:
        line_total = daily_rate * days
        grand_total += line_total
        rental_rows.append(
            [
                item_name,
                serial_no,
                fmt_money(daily_rate),
                str(days),
                fmt_money(line_total),
            ]
        )
    total_row_idx = len(rental_rows)
    rental_rows.append(["Total due", None, None, None, fmt_money(grand_total)])

    def rental_cell_style(r: int, c: int) -> ParagraphStyle:
        if r == 0:
            return styles["cell_header_right"] if c >= 2 else styles["cell_header"]
        if r == total_row_idx:
            return styles["cell_bold_right"]
        return styles["cell_right"] if c >= 2 else styles["cell"]

    rental_style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B2A4A")),
        ("BACKGROUND", (0, total_row_idx), (-1, total_row_idx), colors.HexColor("#EAEFF5")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#777777")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    builder.add_table(
        rows=rental_rows,
        col_widths=[196.0, 88.0, 74.0, 52.0, 94.0],
        style_cmds=rental_style_cmds,
        header_rows=1,
        caption="Table 1: Scheduled Rental Equipment and Fees",
        merges=[[total_row_idx, 0, 1, 4]],
        cell_style_fn=rental_cell_style,
    )
    builder.add_paragraph(
        "All rates exclude applicable Ohio state sales tax (5.75%) and fuel replenishment charges. Payment is due within 15 calendar days of invoice date.",
        "note",
    )

    builder.add_heading("3. General Terms and Conditions", level=1, style_name="h1")
    terms = [
        (
            "(a)",
            "Delivery and Inspection: Equipment shall be delivered to the designated job site in good operating condition. The Renter shall inspect each unit upon receipt and report any defects in writing within 24 hours; otherwise, the equipment is deemed accepted as serviceable.",
        ),
        (
            "(b)",
            "Authorized Operation: Only trained and properly licensed personnel employed by the Renter may operate the equipment. Subleasing, lending, or relocating any unit to an unlisted job site without prior written consent from the Owner is strictly prohibited.",
        ),
        (
            "(c)",
            "Maintenance and Fuel: The Renter is responsible for daily fluid checks, greasing, tire pressure inspection, and supplying clean ultra-low-sulfur diesel fuel. Major mechanical repairs caused by normal wear and tear remain the responsibility of the Owner.",
        ),
        (
            "(d)",
            "Liability and Insurance: The Renter assumes full risk of loss, theft, or physical damage from delivery until documented return. The Renter shall maintain commercial general liability coverage of at least $2,000,000 per occurrence and name the Owner as loss payee.",
        ),
        (
            "(e)",
            "Overtime Usage: Daily rental rates are based on a single shift of up to 8 operating hours per day or 40 hours per week. Equipment hour-meter readings exceeding these allowances will be billed at 15% of the daily rate per additional operating hour.",
        ),
        (
            "(f)",
            "Return Condition: Upon expiration of the rental period, the Renter shall return all equipment clean, free of concrete or asphalt buildup, and with full fuel tanks. Cleaning fees of $150.00 per unit and refueling at $6.50 per gallon apply to non-compliant returns.",
        ),
        (
            "(g)",
            "Early Termination and Default: Either party may terminate this Agreement upon 48 hours written notice, subject to a minimum charge of three rental days per unit. Failure to remit payment when due entitles the Owner to repossess the equipment without liability for project delays.",
        ),
        (
            "(h)",
            "Governing Law: This Agreement shall be governed by and construed in accordance with the laws of the State of Ohio, without regard to conflict-of-law principles. Any dispute arising hereunder shall be resolved exclusively in the courts of Franklin County, Ohio.",
        ),
    ]
    builder.add_list_items(terms, "list_num")

    builder.add_heading("4. Execution and Signatures", level=1, style_name="h1")
    builder.add_paragraph(
        "IN WITNESS WHEREOF, the authorized representatives of the Owner and Renter have executed this Agreement as of the date first written above.",
        "body",
    )
    builder.add_spacer(4)

    sig_rows = [
        ["Owner (Apex Heavy Rentals LLC)", "Renter (Midwest Civil Contractors Inc.)"],
        ["Signature: ____________", "Signature: ____________"],
        ["Name: Raymond Mercer", "Name: Elena Vance"],
        ["Title: Operations Manager", "Title: Project Director"],
        ["Date: ____________", "Date: ____________"],
    ]
    sig_style_cmds = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]
    builder.add_table(
        rows=sig_rows,
        col_widths=[252.0, 252.0],
        style_cmds=sig_style_cmds,
        header_rows=1,
        caption=None,
        cell_style_fn=lambda r, c: (
            styles["cell_body_bold"] if r == 0 else styles["cell_body_normal"]
        ),
    )

    builder.write(out_dir, pagesize=letter, margins=(54, 54, 50, 50))


def build_sales_commission_report(
    out_dir: Path, styles: dict[str, ParagraphStyle]
) -> None:
    """3. sales_commission_report.pdf (2 pages, A4 landscape)."""
    builder = DocumentBuilder("sales_commission_report.pdf", styles)

    builder.add_heading(
        "Quarterly Sales Commission Report - Q1 2025", level=0, style_name="title"
    )
    builder.add_paragraph(
        "Reporting Period: 01 January 2025 to 31 March 2025  |  Currency: USD  |  Prepared by: Commercial Finance & Payroll Operations",
        "meta",
    )

    # 4 region groups x 6 reps = 24 rep rows + 4 region header rows + 1 header + 1 total = 30 rows
    region_groups = [
        (
            "North America",
            [
                ("Hannah Brooks", Decimal("184000"), Decimal("7.5")),
                ("Daniel Alvarez", Decimal("226000"), Decimal("8.0")),
                ("Rachel Kim", Decimal("142000"), Decimal("6.0")),
                ("Trevor Wallace", Decimal("290000"), Decimal("8.5")),
                ("Megan O'Connor", Decimal("168000"), Decimal("7.5")),
                ("Nathaniel Price", Decimal("195000"), Decimal("8.0")),
            ],
        ),
        (
            "Europe & UK",
            [
                ("Oliver Grant", Decimal("210000"), Decimal("8.0")),
                ("Claire Beaumont", Decimal("176000"), Decimal("7.5")),
                ("Lukas Weber", Decimal("248000"), Decimal("8.5")),
                ("Sofia Lindqvist", Decimal("134000"), Decimal("6.0")),
                ("Matteo Conti", Decimal("162000"), Decimal("7.5")),
                ("Freya Nielsen", Decimal("188000"), Decimal("8.0")),
            ],
        ),
        (
            "Asia-Pacific",
            [
                ("Kenneth Tan", Decimal("232000"), Decimal("8.5")),
                ("Priya Nair", Decimal("192000"), Decimal("8.0")),
                ("Haruto Sato", Decimal("156000"), Decimal("7.5")),
                ("Mei-Ling Zhou", Decimal("204000"), Decimal("8.0")),
                ("Liam Gallagher", Decimal("128000"), Decimal("6.0")),
                ("Aisha Rahman", Decimal("172000"), Decimal("7.5")),
            ],
        ),
        (
            "Latin America",
            [
                ("Carlos Mendoza", Decimal("146000"), Decimal("6.0")),
                ("Beatriz Silva", Decimal("164000"), Decimal("7.5")),
                ("Diego Morales", Decimal("138000"), Decimal("6.0")),
                ("Valeria Rojas", Decimal("182000"), Decimal("8.0")),
                ("Gabriel Costa", Decimal("152000"), Decimal("7.5")),
                ("Camila Herrera", Decimal("124000"), Decimal("6.0")),
            ],
        ),
    ]

    table_rows: list[list] = [["Rep", "Region", "Sales", "Rate", "Commission"]]
    merges: list[list[int]] = []
    group_row_indices: set[int] = set()
    row_heights: list[float] = [22.0]

    total_sales = Decimal("0.00")
    total_commission = Decimal("0.00")

    for region_name, reps in region_groups:
        g_idx = len(table_rows)
        group_row_indices.add(g_idx)
        merges.append([g_idx, 0, 1, 5])
        table_rows.append([f"{region_name} Region", None, None, None, None])
        row_heights.append(20.0)

        for rep_name, sales, rate_pct in reps:
            commission = (sales * rate_pct / Decimal("100")).quantize(Decimal("0.01"))
            total_sales += sales
            total_commission += commission
            table_rows.append(
                [
                    rep_name,
                    region_name,
                    fmt_money(sales),
                    f"{rate_pct:.1f}%",
                    fmt_money(commission),
                ]
            )
            row_heights.append(19.5)

    total_idx = len(table_rows)
    table_rows.append(
        [
            "Grand Total",
            "",
            fmt_money(total_sales),
            "",
            fmt_money(total_commission),
        ]
    )
    row_heights.append(22.0)

    def comm_cell_style(r: int, c: int) -> ParagraphStyle:
        if r == 0:
            return styles["cell_header_right"] if c >= 2 else styles["cell_header"]
        if r in group_row_indices:
            return styles["cell_bold"]
        if r == total_idx:
            return styles["cell_bold_right"] if c >= 2 else styles["cell_bold"]
        return styles["cell_right"] if c >= 2 else styles["cell"]

    comm_style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B2A4A")),
        ("BACKGROUND", (0, total_idx), (-1, total_idx), colors.HexColor("#DDE6F0")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#888888")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    for g_idx in sorted(group_row_indices):
        comm_style_cmds.append(
            ("BACKGROUND", (0, g_idx), (-1, g_idx), colors.HexColor("#EEF2F7"))
        )

    builder.add_table(
        rows=table_rows,
        col_widths=[195.0, 145.0, 150.0, 105.0, 162.89],
        style_cmds=comm_style_cmds,
        header_rows=1,
        caption="Table 1: Representative Sales and Earned Commissions by Region",
        merges=merges,
        repeat_rows=1,
        cell_style_fn=comm_cell_style,
        row_heights=row_heights,
    )

    builder.add_paragraph(
        "Note: Commission rates reflect Q1 2025 tier thresholds (6.0% standard, 7.5% senior, 8.0% enterprise, and 8.5% strategic accounts). Payouts are scheduled for the 15 April 2025 payroll cycle, subject to final accounts receivable clearance.",
        "note",
    )

    builder.write(out_dir, pagesize=landscape(A4), margins=(42, 42, 42, 42))


def build_safety_data_sheet_excerpt(
    out_dir: Path, styles: dict[str, ParagraphStyle]
) -> None:
    """4. safety_data_sheet_excerpt.pdf (2-3 pages, Letter)."""
    builder = DocumentBuilder("safety_data_sheet_excerpt.pdf", styles)

    builder.add_heading("Safety Data Sheet (Excerpt)", level=0, style_name="title")
    builder.add_paragraph(
        "Prepared in accordance with OSHA Hazard Communication Standard (29 CFR 1910.1200) and GHS Revision 7.",
        "meta",
    )

    builder.add_heading("1. Identification", level=1, style_name="h1")
    section_1_fields = [
        ("Product identifier:", "SolvaClean Industrial Degreaser (Formula SC-440)"),
        ("Chemical family:", "Aliphatic hydrocarbon and citrus terpene solvent blend"),
        ("Recommended use:", "Heavy-duty metal parts degreasing and industrial surface preparation"),
        (
            "Restrictions on use:",
            "Not for consumer household use or enclosed spaces without mechanical exhaust ventilation",
        ),
        (
            "Supplier:",
            "ChemCore Industrial Solutions Inc., 2700 Bayport Industrial Blvd, Pasadena, TX 77507",
        ),
        ("Emergency telephone:", "+1 (800) 555-0199 (24-Hour Chemical Response Center)"),
    ]
    for label, val in section_1_fields:
        builder.add_label_value(label, val)

    builder.add_heading("2. Hazard identification", level=1, style_name="h1")
    section_2_fields = [
        ("Signal word:", "Danger"),
        (
            "Classification basis:",
            "Evaluated using mixture bridging principles and component acute toxicity estimates",
        ),
        (
            "Primary routes of exposure:",
            "Inhalation of solvent vapors, prolonged skin contact, and accidental eye splash",
        ),
    ]
    for label, val in section_2_fields:
        builder.add_label_value(label, val)

    hazard_rows = [
        ["Hazard class", "Category", "Statement"],
        ["Flammable liquids", "Category 3", "H226: Flammable liquid and vapor."],
        [
            "Aspiration hazard",
            "Category 1",
            "H304: May be fatal if swallowed and enters airways.",
        ],
        ["Skin corrosion/irritation", "Category 2", "H315: Causes skin irritation."],
        [
            "Serious eye damage/irritation",
            "Category 2A",
            "H319: Causes serious eye irritation.",
        ],
        [
            "Skin sensitization",
            "Category 1",
            "H317: May cause an allergic skin reaction.",
        ],
        [
            "Specific target organ toxicity (single exposure)",
            "Category 3",
            "H336: May cause drowsiness or dizziness.",
        ],
    ]
    hazard_style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#7A1C1C")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#FDF6F6")]),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#888888")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    builder.add_table(
        rows=hazard_rows,
        col_widths=[164.0, 80.0, 260.0],
        style_cmds=hazard_style_cmds,
        header_rows=1,
        caption="Table 1: GHS Hazard Classification Summary",
        cell_style_fn=lambda r, c: styles["cell_header"] if r == 0 else styles["cell"],
    )

    builder.add_heading("2.1 Precautionary statements", level=2, style_name="h2")
    precautions = [
        (
            None,
            "P210 Keep away from heat, hot surfaces, sparks, open flames, and other ignition sources. No smoking.",
        ),
        (None, "P233 Keep container tightly closed when not in active use."),
        (
            None,
            "P240 Ground and bond container and receiving equipment during bulk transfer operations.",
        ),
        (
            None,
            "P261 Avoid breathing mist, vapors, or spray generated during pressurized cleaning.",
        ),
        (
            None,
            "P280 Wear nitrile chemical-resistant gloves, protective clothing, and splash-proof eye protection.",
        ),
        (
            None,
            "P301+P310 IF SWALLOWED: Immediately call a poison center or physician. Do NOT induce vomiting.",
        ),
        (
            None,
            "P303+P361+P353 IF ON SKIN (or hair): Take off immediately all contaminated clothing and rinse skin with water.",
        ),
        (
            None,
            "P305+P351+P338 IF IN EYES: Rinse cautiously with water for several minutes; remove contact lenses if present and easy to do.",
        ),
        (
            None,
            "P370+P378 In case of fire: Use dry chemical powder, carbon dioxide, or alcohol-resistant foam to extinguish.",
        ),
        (
            None,
            "P403+P235 Store in a well-ventilated place and keep cool away from direct sunlight.",
        ),
        (
            None,
            "P501 Dispose of contents and empty containers through a licensed hazardous waste contractor.",
        ),
    ]
    builder.add_list_items(precautions, "list_bullet")

    builder.add_heading("3. First-aid measures", level=1, style_name="h1")
    first_aid_fields = [
        (
            "Inhalation:",
            "Move the exposed individual to fresh air immediately and keep at rest in a position comfortable for breathing. Administer oxygen if breathing is labored and seek medical attention if dizziness persists.",
        ),
        (
            "Skin contact:",
            "Wash affected area thoroughly with mild soap and lukewarm water for at least 15 minutes. Launder contaminated work clothing before reuse and consult a physician if redness or rash develops.",
        ),
        (
            "Eye contact:",
            "Flush eyes immediately under an emergency eyewash station for at least 15 minutes while holding eyelids open. Seek prompt ophthalmological evaluation if irritation continues.",
        ),
        (
            "Ingestion:",
            "Do not induce vomiting due to severe aspiration risk into the lungs. Rinse mouth with water only if the person is fully conscious and obtain urgent emergency medical care.",
        ),
    ]
    for label, val in first_aid_fields:
        builder.add_label_value(label, val)

    builder.add_heading("4. Fire-fighting measures", level=1, style_name="h1")
    fire_fields = [
        (
            "Suitable extinguishing media:",
            "Alcohol-resistant foam, dry chemical powder (ABC), or carbon dioxide (CO2).",
        ),
        (
            "Unsuitable extinguishing media:",
            "High-pressure direct water jet, which may scatter and spread burning floating solvent.",
        ),
        (
            "Specific hazards during fire:",
            "Vapors are heavier than air and may travel along floor surfaces to distant ignition sources and flash back. Thermal decomposition yields carbon monoxide and irritating hydrocarbon fumes.",
        ),
        (
            "Protective equipment for firefighters:",
            "Self-contained breathing apparatus (SCBA) with full-face piece operated in positive-pressure mode and full structural turnout gear.",
        ),
    ]
    for label, val in fire_fields:
        builder.add_label_value(label, val)

    builder.add_heading(
        "5. Handling, storage, and physical properties", level=1, style_name="h1"
    )
    prop_fields = [
        (
            "Safe handling:",
            "Use only with explosion-proof local exhaust ventilation and non-sparking tools. Prevent electrostatic charge accumulation during drum pumping.",
        ),
        (
            "Storage conditions:",
            "Store in tightly sealed original steel or HDPE containers between 10 deg C and 30 deg C, segregated from strong oxidizers and mineral acids.",
        ),
        ("Appearance and odor:", "Clear, pale straw liquid with a mild citrus-hydrocarbon odor."),
        ("Flash point:", "43 deg C (109 deg F), Pensky-Martens closed cup (ASTM D93)."),
        ("Boiling range:", "158 deg C to 192 deg C at 101.3 kPa."),
        ("Relative density:", "0.815 at 20 deg C (water = 1.00)."),
        ("Water solubility:", "Practically insoluble (less than 0.01 g/L at 20 deg C)."),
    ]
    for label, val in prop_fields:
        builder.add_label_value(label, val)

    builder.add_heading("6. Accidental release measures", level=1, style_name="h1")
    spill_fields = [
        (
            "Personal precautions:",
            "Evacuate non-essential personnel, eliminate all open flames or static ignition sources, and verify adequate ventilation before entering the spill zone.",
        ),
        (
            "Environmental precautions:",
            "Prevent spilled liquid from entering storm drains, surface waterways, or sanitary sewers by deploying chemical-resistant perimeter dikes.",
        ),
        (
            "Containment and cleanup:",
            "Absorb liquid with inert vermiculite or polypropylene spill pads and transfer collected residue into labeled, spark-proof salvage drums for regulated disposal.",
        ),
    ]
    for label, val in spill_fields:
        builder.add_label_value(label, val)

    def draw_sds_footer(canvas_obj, doc_obj) -> None:
        canvas_obj.saveState()
        canvas_obj.setStrokeColor(colors.HexColor("#CCCCCC"))
        canvas_obj.setLineWidth(0.5)
        canvas_obj.line(
            doc_obj.leftMargin,
            38,
            doc_obj.pagesize[0] - doc_obj.rightMargin,
            38,
        )
        canvas_obj.setFont("Helvetica", 8)
        canvas_obj.setFillColor(colors.HexColor("#555555"))
        canvas_obj.drawString(
            doc_obj.leftMargin,
            26,
            "SolvaClean Industrial Degreaser (SC-440) - Safety Data Sheet Excerpt",
        )
        canvas_obj.drawRightString(
            doc_obj.pagesize[0] - doc_obj.rightMargin,
            26,
            f"Revision Date: 18 February 2025  |  Page {canvas_obj.getPageNumber()}",
        )
        canvas_obj.restoreState()

    builder.write(
        out_dir, pagesize=letter, margins=(54, 54, 50, 58), on_page=draw_sds_footer
    )


def build_inventory_count_sheet(
    out_dir: Path, styles: dict[str, ParagraphStyle]
) -> None:
    """5. inventory_count_sheet.pdf (1-2 pages, A4)."""
    builder = DocumentBuilder("inventory_count_sheet.pdf", styles)

    builder.add_heading(
        "Warehouse Cycle Inventory Count Sheet", level=0, style_name="title"
    )
    builder.add_paragraph(
        "Facility: Eastgate Distribution Center (Zone B - Fasteners & Electrical)  |  Count Batch: CYC-2025-0519",
        "meta",
    )
    builder.add_paragraph(
        "Scheduled Count Date: 19 May 2025  |  Cut-off Time: 06:00 AM  |  Assigned Team: Shift A Inventory Control",
        "meta",
    )

    builder.add_heading("Count Instructions", level=1, style_name="h1")
    instructions = [
        (
            None,
            "Freeze all bin put-away and order picking transactions in Zone B prior to beginning the physical count.",
        ),
        (
            None,
            "Verify the physical shelf barcode against the Bin column before recording stock counts.",
        ),
        (
            None,
            "Count sealed master cartons by multiplying carton quantity by inner pack size, and count open partial cartons individually.",
        ),
        (
            None,
            "Write the physical count clearly in ink under Counted qty and compute Variance as Counted qty minus System qty.",
        ),
        (
            None,
            "Flag any variance exceeding 5 units or 10% of System qty for immediate supervisor recount before posting.",
        ),
    ]
    builder.add_list_items(instructions, "list_bullet")

    # (bin, sku, description, system_qty, counted_qty_or_none) -> 5 rows with empty Counted qty
    stock_items: list[tuple[str, str, str, int, int | None]] = [
        ("B-01-A", "FST-1042", "M8x30 Stainless Hex Bolt (Box 100)", 48, 48),
        ("B-01-B", "FST-1088", "M10 Nylon Insert Lock Nut (Box 200)", 35, 33),
        ("B-02-A", "FST-2210", "1/4-20 Zinc Fender Washer (Pack 50)", 120, 120),
        ("B-02-C", "ELC-3015", "20A Single-Pole Circuit Breaker", 64, 66),
        ("B-03-A", "ELC-3090", "12 AWG THHN Copper Wire (500 ft Spool)", 18, 18),
        ("B-03-B", "ELC-4120", "Weatherproof Duplex Outlet Box (Gray)", 42, 39),
        ("B-04-A", "ELC-4405", "LED High-Bay Fixture 150W 5000K", 26, 26),
        ("B-04-B", "CON-5012", "3/4 in EMT Steel Conduit Coupling", 210, 205),
        ("B-05-A", "CON-5084", "1 in Liquid-Tight Conduit (100 ft)", 14, 15),
        ("B-05-B", "CON-5190", "4-Inch Octagon Steel Junction Box", 85, None),
        ("B-06-A", "SAF-6021", "Lockout Tagout Padlock Set (6-Pack)", 19, None),
        ("B-06-B", "SAF-6110", "Arc-Flash Safety Glasses (Clear)", 72, None),
        ("B-07-A", "TOL-7044", "Insulated Wire Stripper 10-22 AWG", 31, None),
        ("B-07-B", "TOL-7180", "Digital Clamp Multimeter True-RMS", 12, None),
    ]

    count_rows: list[list] = [
        ["Bin", "SKU", "Description", "System qty", "Counted qty", "Variance"]
    ]
    for bin_code, sku, desc, sys_qty, cnt_qty in stock_items:
        if cnt_qty is None:
            cnt_str = ""
            var_str = ""
        else:
            cnt_str = str(cnt_qty)
            diff = cnt_qty - sys_qty
            var_str = f"+{diff}" if diff > 0 else str(diff)
        count_rows.append([bin_code, sku, desc, str(sys_qty), cnt_str, var_str])

    def count_cell_style(r: int, c: int) -> ParagraphStyle:
        if r == 0:
            return styles["cell_bold_right"] if c >= 3 else styles["cell_bold"]
        return styles["cell_right"] if c >= 3 else styles["cell"]

    # Horizontal rules only (no vertical lines, no outer box)
    count_style_cmds = [
        ("LINEABOVE", (0, 0), (-1, 0), 1.0, colors.HexColor("#1B2A4A")),
        ("LINEBELOW", (0, 0), (-1, 0), 1.0, colors.HexColor("#1B2A4A")),
        ("LINEBELOW", (0, 1), (-1, -1), 0.5, colors.HexColor("#B0B8C1")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F2F4F7")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]
    builder.add_table(
        rows=count_rows,
        col_widths=[54.0, 74.0, 199.27, 58.0, 58.0, 56.0],
        style_cmds=count_style_cmds,
        header_rows=1,
        caption="Table 1: Zone B Physical Count Schedule",
        cell_style_fn=count_cell_style,
    )

    builder.add_spacer(16)
    builder.add_paragraph(
        "Counted by: ____________  Verified by: ____________",
        "body",
    )

    builder.write(out_dir, pagesize=A4, margins=(48, 48, 48, 48))


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_v.py OUTPUT_DIR\n")
        return 2

    out_dir = Path(argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    styles = make_styles()
    build_annual_general_meeting_notice(out_dir, styles)
    build_equipment_rental_agreement(out_dir, styles)
    build_sales_commission_report(out_dir, styles)
    build_safety_data_sheet_excerpt(out_dir, styles)
    build_inventory_count_sheet(out_dir, styles)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
