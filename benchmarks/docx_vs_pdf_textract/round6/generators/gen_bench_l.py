#!/usr/bin/env python3
"""Generate benchmark PDF documents and matching ground truth JSON files.

Usage:
    python gen_bench_l.py OUTPUT_DIR
"""

from decimal import Decimal
import json
from pathlib import Path
import sys
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    FrameBreak,
    HRFlowable,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

NAVY = colors.HexColor("#1F3864")
SLATE = colors.HexColor("#44546A")
LIGHT_BG = colors.HexColor("#EDF2F8")
TOTAL_BG = colors.HexColor("#D9E2F3")
HEADER_LIGHT = colors.HexColor("#E8EEF5")
GRID_GRAY = colors.HexColor("#8C96A0")
RULE_GRAY = colors.HexColor("#A0A8B0")
TEXT_DARK = colors.HexColor("#1A1A1A")
TEXT_MUTED = colors.HexColor("#4A4A4A")


def norm_text(value: Any) -> str:
    """Normalize cell or text content to a single-spaced string."""
    if value is None:
        return ""
    return " ".join(str(value).split())


def fmt_usd(amount: Decimal) -> str:
    """Format a Decimal amount as USD currency."""
    return f"${amount:,.2f}"


class DrawnCheckboxLine(Flowable):
    """A horizontal line of vector-drawn checkboxes with text labels."""

    def __init__(
        self,
        items: list[tuple[str, bool]],
        col_step: float = 195.0,
        box_size: float = 11.0,
        font_name: str = "Helvetica",
        font_size: float = 10.0,
    ) -> None:
        super().__init__()
        self.items = items
        self.col_step = col_step
        self.box_size = box_size
        self.font_name = font_name
        self.font_size = font_size
        self.width = max(col_step * len(items), 100.0)
        self.height = 18.0

    def draw(self) -> None:
        canv = self.canv
        canv.saveState()
        y_box = 3.0
        for idx, (label, checked) in enumerate(self.items):
            x_box = idx * self.col_step
            canv.setStrokeColor(colors.black)
            canv.setFillColor(colors.white)
            canv.setLineWidth(1.0)
            canv.rect(x_box, y_box, self.box_size, self.box_size, stroke=1, fill=1)
            if checked:
                canv.setStrokeColor(colors.black)
                canv.setLineWidth(1.6)
                canv.setLineCap(1)
                canv.line(x_box + 2.2, y_box + 5.6, x_box + 4.6, y_box + 2.5)
                canv.line(x_box + 4.6, y_box + 2.5, x_box + 9.0, y_box + 8.6)
            canv.setFillColor(TEXT_DARK)
            canv.setFont(self.font_name, self.font_size)
            canv.drawString(x_box + self.box_size + 7.0, y_box + 2.0, label)
        canv.restoreState()


class TruthBuilder:
    """Collects ground truth directly from the same data used to build flowables."""

    def __init__(self, pdf_filename: str) -> None:
        self.document = pdf_filename
        self.headings: list[dict[str, Any]] = []
        self.list_items: list[dict[str, Any]] = []
        self.tables: list[dict[str, Any]] = []
        self.checkboxes: list[dict[str, Any]] = []

    def heading(self, text: str, level: int, style: ParagraphStyle) -> Paragraph:
        clean = norm_text(text)
        self.headings.append({"text": clean, "level": level})
        return Paragraph(escape(clean), style)

    def list_item(
        self,
        text: str,
        label: str | None,
        style: ParagraphStyle,
        bullet_char: str = "•",
    ) -> Paragraph:
        clean = norm_text(text)
        self.list_items.append({"text": clean, "label": label})
        printed_bullet = label if label is not None else bullet_char
        return Paragraph(escape(clean), style, bulletText=printed_bullet)

    def table(
        self,
        rows: list[list[Any]],
        col_widths: list[float],
        header_rows: int,
        style_cmds: list[tuple[Any, ...]],
        cell_style_fn: Any,
        merges: list[tuple[int, int, int, int]] | None = None,
        caption: str | None = None,
        repeat_rows: int = 0,
    ) -> Table:
        merges = merges or []
        nrows = len(rows)
        ncols = len(col_widths)

        truth_cells: list[list[str | None]] = []
        rl_rows: list[list[Any]] = []
        for r in range(nrows):
            if len(rows[r]) != ncols:
                raise ValueError(f"Row {r} length {len(rows[r])} != {ncols}")
            truth_cells.append([norm_text(val) for val in rows[r]])
            rl_rows.append([None] * ncols)

        covered: set[tuple[int, int]] = set()
        truth_merges: list[list[int]] = []
        span_cmds: list[tuple[Any, ...]] = []
        for r, c, rs, cs in merges:
            if r < 0 or c < 0 or r + rs > nrows or c + cs > ncols or (rs <= 1 and cs <= 1):
                raise ValueError(f"Invalid merge {(r, c, rs, cs)} for {nrows}x{ncols}")
            truth_merges.append([r, c, rs, cs])
            span_cmds.append(("SPAN", (c, r), (c + cs - 1, r + rs - 1)))
            for rr in range(r, r + rs):
                for cc in range(c, c + cs):
                    if (rr, cc) != (r, c):
                        if (rr, cc) in covered:
                            raise ValueError(f"Overlapping merge at {(rr, cc)}")
                        covered.add((rr, cc))
                        truth_cells[rr][cc] = None

        for r in range(nrows):
            for c in range(ncols):
                if (r, c) in covered:
                    rl_rows[r][c] = ""
                else:
                    text = truth_cells[r][c] or ""
                    if text == "":
                        rl_rows[r][c] = ""
                    else:
                        p_style = cell_style_fn(r, c)
                        rl_rows[r][c] = Paragraph(escape(text), p_style)

        self.tables.append(
            {
                "caption": norm_text(caption) if caption is not None else None,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": truth_merges,
            }
        )

        all_cmds = list(style_cmds) + span_cmds
        return Table(
            rl_rows,
            colWidths=col_widths,
            repeatRows=repeat_rows,
            hAlign="LEFT",
            style=TableStyle(all_cmds),
        )

    def drawn_checkbox_line(
        self,
        items: list[tuple[str, bool]],
        col_step: float = 195.0,
    ) -> DrawnCheckboxLine:
        for _, checked in items:
            self.checkboxes.append(
                {"checked": bool(checked), "in_table": False, "kind": "drawn"}
            )
        return DrawnCheckboxLine(items, col_step=col_step)

    def register_widget_checkbox(self, checked: bool, in_table: bool = False) -> None:
        self.checkboxes.append(
            {"checked": bool(checked), "in_table": bool(in_table), "kind": "widget"}
        )

    def write_truth(self, out_path: Path) -> None:
        payload = {
            "document": self.document,
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
        }
        with out_path.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def make_common_styles() -> dict[str, ParagraphStyle]:
    """Create reusable built-in-font paragraph styles."""
    return {
        "title": ParagraphStyle(
            "Title",
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            textColor=NAVY,
            spaceBefore=0,
            spaceAfter=10,
        ),
        "h1": ParagraphStyle(
            "H1",
            fontName="Helvetica-Bold",
            fontSize=13,
            leading=16,
            textColor=NAVY,
            spaceBefore=12,
            spaceAfter=5,
            keepWithNext=True,
        ),
        "h2": ParagraphStyle(
            "H2",
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=13.5,
            textColor=SLATE,
            spaceBefore=8,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "body": ParagraphStyle(
            "Body",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13,
            textColor=TEXT_DARK,
            spaceBefore=0,
            spaceAfter=6,
        ),
        "body_col": ParagraphStyle(
            "BodyCol",
            fontName="Helvetica",
            fontSize=9.0,
            leading=12.5,
            textColor=TEXT_DARK,
            spaceBefore=0,
            spaceAfter=6,
        ),
        "caption": ParagraphStyle(
            "Caption",
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=13,
            textColor=TEXT_DARK,
            spaceBefore=6,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "note": ParagraphStyle(
            "Note",
            fontName="Helvetica-Oblique",
            fontSize=8.5,
            leading=11.5,
            textColor=TEXT_MUTED,
            spaceBefore=4,
            spaceAfter=8,
        ),
        "cell_l": ParagraphStyle(
            "CellL",
            fontName="Helvetica",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_LEFT,
            textColor=TEXT_DARK,
        ),
        "cell_r": ParagraphStyle(
            "CellR",
            fontName="Helvetica",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_RIGHT,
            textColor=TEXT_DARK,
        ),
        "cell_c": ParagraphStyle(
            "CellC",
            fontName="Helvetica",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_CENTER,
            textColor=TEXT_DARK,
        ),
        "cell_b_l": ParagraphStyle(
            "CellBL",
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_LEFT,
            textColor=TEXT_DARK,
        ),
        "cell_b_r": ParagraphStyle(
            "CellBR",
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_RIGHT,
            textColor=TEXT_DARK,
        ),
        "cell_b_c": ParagraphStyle(
            "CellBC",
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_CENTER,
            textColor=TEXT_DARK,
        ),
        "cell_w_l": ParagraphStyle(
            "CellWL",
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_LEFT,
            textColor=colors.white,
        ),
        "cell_w_r": ParagraphStyle(
            "CellWR",
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_RIGHT,
            textColor=colors.white,
        ),
    }


def build_tender_notice(out_dir: Path) -> None:
    """1. tender_notice.pdf (2 pages, A4): two-column page 2, key dates table, (1)-(3) list."""
    name = "tender_notice"
    pdf_path = out_dir / f"{name}.pdf"
    truth_path = out_dir / f"{name}.truth.json"
    tb = TruthBuilder(f"{name}.pdf")
    st = make_common_styles()

    page_w, page_h = A4
    margin = 54.0
    usable_w = page_w - 2 * margin
    usable_h = page_h - 2 * margin
    gutter = 18.0
    col_w = (usable_w - gutter) / 2.0

    single_frame = Frame(
        margin, margin, usable_w, usable_h,
        leftPadding=0, bottomPadding=0, rightPadding=0, topPadding=0,
        id="single",
    )
    left_frame = Frame(
        margin, margin, col_w, usable_h,
        leftPadding=0, bottomPadding=0, rightPadding=0, topPadding=0,
        id="col_left",
    )
    right_frame = Frame(
        margin + col_w + gutter, margin, col_w, usable_h,
        leftPadding=0, bottomPadding=0, rightPadding=0, topPadding=0,
        id="col_right",
    )

    doc = BaseDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title="Invitation to Tender: Municipal Smart Lighting Upgrade",
        author="Benchmark Generator",
        invariant=1,
    )
    doc.addPageTemplates(
        [
            PageTemplate(id="SingleCol", frames=[single_frame]),
            PageTemplate(id="TwoCol", frames=[left_frame, right_frame]),
        ]
    )

    num_list_style = ParagraphStyle(
        "NumList",
        parent=st["body"],
        bulletFontName="Helvetica-Bold",
        bulletFontSize=9.5,
        bulletIndent=10,
        leftIndent=32,
        spaceAfter=5,
    )

    key_dates_rows = [
        ["Milestone", "Date", "Location"],
        ["Tender Notice Publication", "2025-09-08", "Municipal Procurement Portal"],
        ["Mandatory Site Walkthrough", "2025-09-18", "Civic Operations Depot, Gate B"],
        ["Written Clarification Deadline", "2025-09-26", "procurement@westbrook-city.example"],
        ["Final Bid Submission Deadline", "2025-10-14", "City Hall Tender Box, Room 204"],
        ["Expected Contract Award Notice", "2025-11-03", "Municipal Procurement Portal"],
    ]

    submission_items = [
        (
            "(1)",
            "Completed Technical Compliance Matrix detailing luminaire efficacy, surge protection, "
            "and central management protocol certifications for every proposed fixture model.",
        ),
        (
            "(2)",
            "Itemized Pricing Schedule separating hardware supply, pole retrofitting labor, "
            "commissioning software licenses, and five-year preventive maintenance rates.",
        ),
        (
            "(3)",
            "Audited financial statements for the last three fiscal years together with proof "
            "of commercial liability coverage of at least $5,000,000 per occurrence.",
        ),
    ]

    page2_sections = [
        (
            1,
            "4. Technical Specifications and Network Controls",
            [
                (
                    "4.1 Luminaire Optical and Electrical Standards",
                    [
                        "All replacement roadway and pedestrian luminaires must deliver a minimum "
                        "system efficacy of 140 lumens per watt at a correlated color temperature "
                        "of 3000K with a color rendering index of at least 70. Optical assemblies "
                        "shall achieve full cut-off dark-sky compliance to restrict upward light.",
                        "Driver modules must accept universal input voltages between 120V and 277V "
                        "AC, incorporate 10kV surge suppression, and carry an IP66 ingress rating "
                        "with IK08 impact resistance suitable for coastal winter weather.",
                    ],
                ),
                (
                    "4.2 Adaptive Dimming and Telemetry",
                    [
                        "Each fixture shall include an ANSI C136.41 seven-pin receptacle fitted "
                        "with a wireless control node reporting lamp status, active power draw, "
                        "voltage anomalies, and cumulative burn hours every fifteen minutes.",
                        "The central management platform must be cloud-hosted, expose an open REST "
                        "API for integration with the city work-order system, and allow district "
                        "operators to schedule dimming profiles without per-seat license fees.",
                    ],
                ),
            ],
        ),
        (
            1,
            "5. Evaluation Criteria and Commercial Terms",
            [
                (
                    "5.1 Proposal Scoring Methodology",
                    [
                        "Compliant bids will be evaluated using a weighted total score consisting "
                        "of 60 percent technical merit and 40 percent evaluated ten-year lifecycle "
                        "cost. Proposals scoring below 70 percent on technical compliance will not "
                        "advance to financial opening.",
                        "Lifecycle cost calculations will combine initial capital expenditure, "
                        "projected annual electricity consumption at $0.14 per kilowatt-hour, and "
                        "scheduled maintenance fees over the ten-year baseline period.",
                    ],
                ),
                (
                    "5.2 Warranty and Service Level Commitments",
                    [
                        "The successful contractor shall provide a ten-year replacement warranty "
                        "covering luminaires, power supplies, and wireless controllers against "
                        "premature lumen depreciation below L80 or electrical failure.",
                        "Critical outage alerts along arterial corridors must be resolved within "
                        "48 hours of fault detection, while non-critical residential outages must "
                        "be corrected within five business days under agreed liquidated damages.",
                    ],
                ),
            ],
        ),
    ]

    story: list[Any] = [
        tb.heading("Invitation to Tender: Municipal Smart Lighting Upgrade", 0, st["title"]),
        Paragraph(
            escape(
                "Tender Reference: WBK-INF-2025-042 | Issuing Authority: City of Westbrook "
                "Department of Public Works. Sealed proposals are invited from qualified "
                "electrical and smart-infrastructure contractors for a turnkey street lighting "
                "modernization program across four municipal districts."
            ),
            st["body"],
        ),
        tb.heading("1. Procurement Overview", 1, st["h1"]),
        tb.heading("1.1 Scope of Work", 2, st["h2"]),
        Paragraph(
            escape(
                "The contractor shall design, supply, install, and commission 4,200 high-efficiency "
                "LED streetlights equipped with networked dimming nodes, replace 380 corroded "
                "aluminum poles, and deploy a city-wide central lighting management system with "
                "five years of preventive maintenance."
            ),
            st["body"],
        ),
        tb.heading("1.2 Contract Value and Funding", 2, st["h2"]),
        Paragraph(
            escape(
                "The estimated project budget is $3,850,000, funded jointly through the Municipal "
                "Capital Renewal Reserve ($2,350,000) and the Regional Clean Energy Infrastructure "
                "Grant ($1,500,000). Fixed-price milestone billing applies throughout construction."
            ),
            st["body"],
        ),
        tb.heading("2. Key Procurement Dates", 1, st["h1"]),
        tb.table(
            rows=key_dates_rows,
            col_widths=[185.0, 92.0, usable_w - 277.0],
            header_rows=1,
            style_cmds=[
                ("BACKGROUND", (0, 0), (-1, 0), HEADER_LIGHT),
                ("GRID", (0, 0), (-1, -1), 0.5, GRID_GRAY),
                ("BOX", (0, 0), (-1, -1), 0.8, NAVY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ],
            cell_style_fn=lambda r, c: st["cell_b_l"] if r == 0 else st["cell_l"],
            caption=None,
        ),
        Spacer(1, 6),
        tb.heading("3. Mandatory Submission Requirements", 1, st["h1"]),
        Paragraph(
            escape("Each bidder must submit one signed original and one digital copy containing:"),
            st["body"],
        ),
    ]

    for lbl, text in submission_items:
        story.append(tb.list_item(text, lbl, num_list_style))

    story.append(NextPageTemplate("TwoCol"))
    story.append(PageBreak())

    for h1_level, h1_title, subsections in page2_sections:
        story.append(tb.heading(h1_title, h1_level, st["h1"]))
        for h2_title, paragraphs in subsections:
            story.append(tb.heading(h2_title, 2, st["h2"]))
            for p_text in paragraphs:
                story.append(Paragraph(escape(p_text), st["body_col"]))

    doc.build(story)
    tb.write_truth(truth_path)


def build_expense_report(out_dir: Path) -> None:
    """2. expense_report.pdf (1 page, Letter): dark header, category subtotals, drawn checkboxes."""
    name = "expense_report"
    pdf_path = out_dir / f"{name}.pdf"
    truth_path = out_dir / f"{name}.truth.json"
    tb = TruthBuilder(f"{name}.pdf")
    st = make_common_styles()

    page_w, _ = letter
    margin = 54.0
    usable_w = page_w - 2 * margin

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=letter,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title="Travel and Business Expense Report",
        author="Benchmark Generator",
        invariant=1,
    )

    detail_style = ParagraphStyle(
        "DetailLine",
        parent=st["body"],
        spaceAfter=3,
    )

    employee_details = [
        ("Employee Name", "Elena Vance"),
        ("Employee ID", "EMP-4082"),
        ("Department", "Enterprise Solutions"),
        ("Cost Center", "CC-2104"),
        ("Trip Purpose", "Q4 Client Implementation Workshop (Chicago, IL)"),
        ("Report Period", "2025-10-06 to 2025-10-09"),
        ("Approving Manager", "Marcus Chen"),
    ]

    expense_groups: list[tuple[str, list[tuple[str, str, Decimal]]]] = [
        (
            "Travel",
            [
                ("2025-10-06", "Round-trip airfare SFO to ORD (Economy)", Decimal("418.50")),
                ("2025-10-06", "Airport shuttle to downtown Chicago", Decimal("34.00")),
                ("2025-10-08", "Commuter rail pass to client facility", Decimal("18.75")),
                ("2025-10-09", "Taxi from hotel to ORD terminal", Decimal("52.25")),
            ],
        ),
        (
            "Lodging",
            [
                ("2025-10-06", "Riverfront Business Hotel (3 nights standard room)", Decimal("687.00")),
                ("2025-10-09", "Municipal occupancy taxes and lodging fees", Decimal("112.40")),
            ],
        ),
        (
            "Meals",
            [
                ("2025-10-06", "Arrival dinner (solo travel meal)", Decimal("38.60")),
                ("2025-10-07", "Client working lunch with Northstar Engineering (3 guests)", Decimal("126.80")),
                ("2025-10-08", "Breakfast prior to technical workshop", Decimal("19.45")),
                ("2025-10-08", "Project review dinner with implementation team", Decimal("64.15")),
            ],
        ),
    ]

    table_rows: list[list[Any]] = [["Date", "Category", "Description", "Amount"]]
    merges: list[tuple[int, int, int, int]] = []
    subtotal_row_indices: list[int] = []
    grand_total = Decimal("0.00")

    for category, entries in expense_groups:
        cat_total = Decimal("0.00")
        for exp_date, desc, amt in entries:
            table_rows.append([exp_date, category, desc, fmt_usd(amt)])
            cat_total += amt
        sub_idx = len(table_rows)
        table_rows.append([f"Subtotal - {category}", None, None, fmt_usd(cat_total)])
        merges.append((sub_idx, 0, 1, 3))
        subtotal_row_indices.append(sub_idx)
        grand_total += cat_total

    total_row_idx = len(table_rows)
    table_rows.append(["Total reimbursable", None, None, fmt_usd(grand_total)])
    merges.append((total_row_idx, 0, 1, 3))

    style_cmds: list[tuple[Any, ...]] = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("GRID", (0, 0), (-1, -1), 0.5, GRID_GRAY),
        ("BOX", (0, 0), (-1, -1), 0.8, NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    for sub_idx in subtotal_row_indices:
        style_cmds.append(("BACKGROUND", (0, sub_idx), (-1, sub_idx), LIGHT_BG))
    style_cmds.append(("BACKGROUND", (0, total_row_idx), (-1, total_row_idx), TOTAL_BG))

    def cell_style(r: int, c: int) -> ParagraphStyle:
        if r == 0:
            return st["cell_w_r"] if c == 3 else st["cell_w_l"]
        if r in subtotal_row_indices or r == total_row_idx:
            return st["cell_b_r"] if c == 3 else st["cell_b_l"]
        return st["cell_r"] if c == 3 else st["cell_l"]

    checkbox_items = [
        ("Receipts attached", True),
        ("Advance received", False),
    ]

    story: list[Any] = [
        tb.heading("Travel and Business Expense Report", 0, st["title"]),
        tb.heading("Employee Details", 1, st["h1"]),
    ]
    for lbl, val in employee_details:
        story.append(Paragraph(f"<b>{escape(lbl)}:</b> {escape(val)}", detail_style))

    story.extend(
        [
            Spacer(1, 4),
            tb.heading("Itemized Expenses", 1, st["h1"]),
            tb.table(
                rows=table_rows,
                col_widths=[74.0, 74.0, usable_w - 228.0, 80.0],
                header_rows=1,
                style_cmds=style_cmds,
                cell_style_fn=cell_style,
                merges=merges,
                caption=None,
            ),
            Spacer(1, 10),
            tb.heading("Documentation and Certification", 1, st["h1"]),
            tb.drawn_checkbox_line(checkbox_items, col_step=195.0),
            Spacer(1, 8),
            Paragraph(
                escape(
                    "I certify that all expenses listed above were incurred strictly for "
                    "authorized company business and comply with corporate travel policy."
                ),
                st["body"],
            ),
        ]
    )

    doc.build(story)
    tb.write_truth(truth_path)


def build_clinical_trial_summary(out_dir: Path) -> None:
    """3. clinical_trial_summary.pdf (3 pages, Letter): 2-row headers, caption+note, repeatRows=2."""
    name = "clinical_trial_summary"
    pdf_path = out_dir / f"{name}.pdf"
    truth_path = out_dir / f"{name}.truth.json"
    tb = TruthBuilder(f"{name}.pdf")
    st = make_common_styles()

    page_w, _ = letter
    margin = 54.0
    usable_w = page_w - 2 * margin

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=letter,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title="Phase III Clinical Trial Interim Safety and Demographics Summary",
        author="Benchmark Generator",
        invariant=1,
    )

    n_arm = 150

    def pct_str(count: int) -> str:
        return f"{(count / n_arm) * 100.0:.1f}"

    # Every subgroup sums cleanly to 150 (100.0%) in both Treatment and Placebo arms.
    demo_entries = [
        ("Total Randomized", 150, 150),
        ("Sex: Female", 78, 75),
        ("Sex: Male", 72, 75),
        ("Age Group: 18-44 years", 36, 39),
        ("Age Group: 45-64 years", 75, 72),
        ("Age Group: 65 years and older", 39, 39),
        ("Region: North America", 66, 63),
        ("Region: Europe", 51, 54),
        ("Region: Asia-Pacific", 33, 33),
        ("Baseline Severity: Moderate", 96, 93),
        ("Baseline Severity: Severe", 54, 57),
    ]

    demo_rows: list[list[Any]] = [
        ["Characteristic", "Treatment", None, "Placebo", None],
        [None, "n", "%", "n", "%"],
    ]
    for label, n_trt, n_plb in demo_entries:
        demo_rows.append([label, str(n_trt), pct_str(n_trt), str(n_plb), pct_str(n_plb)])

    demo_merges = [(0, 0, 2, 1), (0, 1, 1, 2), (0, 3, 1, 2)]
    demo_caption = "Table 1: Baseline Participant Demographics (Intent-to-Treat Population)"
    demo_note = (
        "Note: Percentages are calculated using the randomized population per treatment arm "
        "(N = 150) as the denominator. All participants completed baseline screening prior to dosing."
    )

    ae_entries = [
        ("Headache", 27, 21),
        ("Fatigue", 24, 18),
        ("Nausea", 21, 12),
        ("Nasopharyngitis", 18, 15),
        ("Dizziness", 15, 9),
        ("Diarrhea", 15, 12),
        ("Upper respiratory tract infection", 12, 15),
        ("Arthralgia", 12, 9),
        ("Back pain", 12, 12),
        ("Insomnia", 9, 6),
        ("Cough", 9, 9),
        ("Injection site erythema", 18, 6),
        ("Injection site pruritus", 12, 3),
        ("Abdominal pain", 9, 6),
        ("Dyspepsia", 9, 6),
        ("Myalgia", 9, 6),
        ("Rash", 9, 3),
        ("Pruritus", 6, 3),
        ("Dry mouth", 6, 6),
        ("Constipation", 6, 3),
        ("Vomiting", 6, 3),
        ("Decreased appetite", 6, 3),
        ("Peripheral edema", 6, 3),
        ("Anxiety", 6, 6),
        ("Somnolence", 6, 3),
        ("Hypertension", 6, 6),
        ("Urinary tract infection", 6, 6),
        ("Sinusitis", 3, 6),
        ("Oropharyngeal pain", 3, 3),
        ("Muscle spasms", 3, 3),
        ("Palpitations", 3, 3),
        ("Blurred vision", 3, 0),
        ("Chills", 3, 3),
        ("Hyperhidrosis", 3, 0),
    ]

    ae_rows: list[list[Any]] = [
        ["Adverse Event", "Treatment (N=150)", None, "Placebo (N=150)", None],
        [None, "n", "%", "n", "%"],
    ]
    for term, n_trt, n_plb in ae_entries:
        ae_rows.append([term, str(n_trt), pct_str(n_trt), str(n_plb), pct_str(n_plb)])

    ae_merges = [(0, 0, 2, 1), (0, 1, 1, 2), (0, 3, 1, 2)]
    ae_caption = "Table 2: Treatment-Emergent Adverse Events Through Week 24"

    two_row_header_cmds: list[tuple[Any, ...]] = [
        ("BACKGROUND", (0, 0), (-1, 1), HEADER_LIGHT),
        ("GRID", (0, 0), (-1, -1), 0.5, GRID_GRAY),
        ("BOX", (0, 0), (-1, -1), 0.8, NAVY),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]

    def two_row_cell_style(r: int, c: int) -> ParagraphStyle:
        if r == 0:
            return st["cell_b_l"] if c == 0 else st["cell_b_c"]
        if r == 1:
            return st["cell_b_r"] if c > 0 else st["cell_b_l"]
        return st["cell_l"] if c == 0 else st["cell_r"]

    col_widths = [usable_w - 220.0, 55.0, 55.0, 55.0, 55.0]

    story: list[Any] = [
        tb.heading(
            "Phase III Clinical Trial Interim Safety and Demographics Summary",
            0,
            st["title"],
        ),
        Paragraph(
            escape(
                "Protocol ID: CT-2025-884 | Investigational Agent: Verilumab 150 mg Subcutaneous | "
                "Data Cutoff: 2025-10-31. Prepared for the Independent Data Monitoring Committee."
            ),
            st["body"],
        ),
        tb.heading("1. Study Overview", 1, st["h1"]),
        tb.heading("1.1 Protocol Design and Objectives", 2, st["h2"]),
        Paragraph(
            escape(
                "Study CT-2025-884 is a multicenter, randomized, double-blind, placebo-controlled "
                "Phase III trial evaluating the efficacy and safety of subcutaneous verilumab "
                "administered every four weeks in adult patients with moderate-to-severe chronic "
                "inflammatory disease. The interim analysis covers the 24-week double-blind period."
            ),
            st["body"],
        ),
        tb.heading("1.2 Enrollment and Randomization", 2, st["h2"]),
        Paragraph(
            escape(
                "A total of 300 eligible participants across 28 clinical sites in North America, "
                "Europe, and Asia-Pacific were randomized 1:1 to receive active treatment (N = 150) "
                "or matching placebo (N = 150), stratified by geographic region and baseline "
                "disease severity."
            ),
            st["body"],
        ),
        tb.heading("2. Baseline Demographics", 1, st["h1"]),
        Paragraph(
            escape(
                "Demographic and baseline clinical characteristics were well balanced across "
                "the two randomized arms, with no statistically meaningful imbalance observed "
                "across age, sex, geographic region, or disease severity strata."
            ),
            st["body"],
        ),
        Paragraph(escape(demo_caption), st["caption"]),
        tb.table(
            rows=demo_rows,
            col_widths=col_widths,
            header_rows=2,
            style_cmds=two_row_header_cmds,
            cell_style_fn=two_row_cell_style,
            merges=demo_merges,
            caption=demo_caption,
            repeat_rows=0,
        ),
        Paragraph(escape(demo_note), st["note"]),
        tb.heading("3. Adverse Events Summary", 1, st["h1"]),
        tb.heading("3.1 Treatment-Emergent Adverse Events", 2, st["h2"]),
        Paragraph(
            escape(
                "All adverse events occurring on or after the first dose of study medication "
                "through Week 24 were coded using standard medical terminology. Most events "
                "were mild to moderate in intensity and resolved without treatment discontinuation. "
                "Table 2 summarizes individual event incidence across both study arms."
            ),
            st["body"],
        ),
        Paragraph(escape(ae_caption), st["caption"]),
        tb.table(
            rows=ae_rows,
            col_widths=col_widths,
            header_rows=2,
            style_cmds=two_row_header_cmds,
            cell_style_fn=two_row_cell_style,
            merges=ae_merges,
            caption=ae_caption,
            repeat_rows=2,
        ),
        Spacer(1, 10),
        tb.heading("4. Safety Monitoring Conclusions", 1, st["h1"]),
        Paragraph(
            escape(
                "No unexpected safety signals or treatment-related fatal events were identified "
                "during the interim review period. Local injection site reactions occurred more "
                "frequently in the active treatment arm but were self-limiting. The monitoring "
                "committee recommends continuing the trial to Week 52 without protocol modification."
            ),
            st["body"],
        ),
    ]

    doc.build(story)
    tb.write_truth(truth_path)


def build_delivery_note(out_dir: Path) -> None:
    """4. delivery_note.pdf (1 page, A4): letterhead, 4-col info table, LINEBELOW goods, signature."""
    name = "delivery_note"
    pdf_path = out_dir / f"{name}.pdf"
    truth_path = out_dir / f"{name}.truth.json"
    tb = TruthBuilder(f"{name}.pdf")
    st = make_common_styles()

    page_w, _ = A4
    margin = 54.0
    usable_w = page_w - 2 * margin

    doc = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title="Delivery Note",
        author="Benchmark Generator",
        invariant=1,
    )

    lh_company = ParagraphStyle(
        "LHCompany",
        fontName="Helvetica-Bold",
        fontSize=12,
        leading=15,
        textColor=NAVY,
        spaceAfter=2,
    )
    lh_detail = ParagraphStyle(
        "LHDetail",
        fontName="Helvetica",
        fontSize=8.5,
        leading=11.5,
        textColor=TEXT_MUTED,
        spaceAfter=1,
    )

    info_rows = [
        ["Delivery Note No.:", "DN-2025-08419", "Delivery Date:", "2025-11-14"],
        ["Purchase Order:", "PO-77412", "Dispatch Date:", "2025-11-12"],
        ["Customer:", "Harborline Manufacturing Ltd.", "Carrier:", "EuroFreight Express"],
        [
            "Delivery Address:",
            "Unit 14, Docklands Park, Bristol BS1 6AA",
            "Tracking Ref.:",
            "EFE-9021844-UK",
        ],
    ]

    goods_items = [
        ("Stainless Steel Hex Bolt M10x40 (Box of 100)", 40, 40),
        ("Nylon Insert Lock Nut M10 (Box of 100)", 40, 40),
        ("Heavy-Duty Flange Washer M10 (Pack of 200)", 25, 25),
        ("CNC Machined Aluminum Mounting Bracket", 60, 48),
        ("EPDM Weatherproof Gasket Strip (10m Roll)", 15, 15),
        ("24V DC Brushless Cooling Fan 120mm", 30, 24),
        ("DIN Rail Terminal Block 16mm2 (Pack of 20)", 12, 12),
        ("IP67 Polycarbonate Control Enclosure 300x200mm", 18, 18),
    ]

    goods_rows: list[list[Any]] = [["Item", "Ordered", "Delivered", "Back-order"]]
    tot_ord = 0
    tot_del = 0
    tot_bo = 0
    for desc, ordered, delivered in goods_items:
        back_order = ordered - delivered
        tot_ord += ordered
        tot_del += delivered
        tot_bo += back_order
        goods_rows.append([desc, str(ordered), str(delivered), str(back_order)])
    goods_rows.append(["Total Units", str(tot_ord), str(tot_del), str(tot_bo)])

    goods_style_cmds: list[tuple[Any, ...]] = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 0), (-1, 0), 1.2, NAVY),
    ]
    for r in range(1, len(goods_rows)):
        line_w = 1.0 if r == len(goods_rows) - 1 else 0.5
        line_col = NAVY if r == len(goods_rows) - 1 else RULE_GRAY
        goods_style_cmds.append(("LINEBELOW", (0, r), (-1, r), line_w, line_col))

    def goods_cell_style(r: int, c: int) -> ParagraphStyle:
        if r == 0 or r == len(goods_rows) - 1:
            return st["cell_b_l"] if c == 0 else st["cell_b_r"]
        return st["cell_l"] if c == 0 else st["cell_r"]

    sig_rows = [
        ["Received by: ____________", "Date: ________"],
        ["Print Name: ____________", "Condition on Arrival: ________"],
    ]

    story: list[Any] = [
        Paragraph(escape("Meridian Industrial Components Ltd."), lh_company),
        Paragraph(
            escape("42 Queensway Industrial Estate, Birmingham B4 7LR, United Kingdom"),
            lh_detail,
        ),
        Paragraph(
            escape(
                "Tel: +44 121 555 0148 | VAT Reg.: GB 842 1903 55 | "
                "dispatch@meridiancomponents.example"
            ),
            lh_detail,
        ),
        HRFlowable(width="100%", thickness=1.0, color=NAVY, spaceBefore=6, spaceAfter=12),
        tb.heading("Delivery Note", 0, st["title"]),
        tb.table(
            rows=info_rows,
            col_widths=[96.0, 170.0, 82.0, usable_w - 348.0],
            header_rows=0,
            style_cmds=[
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ],
            cell_style_fn=lambda r, c: st["cell_b_l"] if c in (0, 2) else st["cell_l"],
            caption=None,
        ),
        Spacer(1, 14),
        tb.table(
            rows=goods_rows,
            col_widths=[usable_w - 195.0, 65.0, 65.0, 65.0],
            header_rows=1,
            style_cmds=goods_style_cmds,
            cell_style_fn=goods_cell_style,
            caption=None,
        ),
        Spacer(1, 14),
        Paragraph(
            escape(
                "Inspection Notice: Please verify carton counts and part numbers upon receipt. "
                "Back-ordered items (18 units total) are scheduled for dispatch on 2025-11-21 "
                "under original Purchase Order PO-77412 at no additional freight charge."
            ),
            st["body"],
        ),
        Spacer(1, 20),
        tb.table(
            rows=sig_rows,
            col_widths=[usable_w * 0.55, usable_w * 0.45],
            header_rows=0,
            style_cmds=[
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ],
            cell_style_fn=lambda r, c: st["cell_l"],
            caption=None,
        ),
    ]

    doc.build(story)
    tb.write_truth(truth_path)


def build_policy_renewal(out_dir: Path) -> None:
    """5. policy_renewal.pdf (2 pages, Letter): policy/coverage tables, 2-line bullets, AcroForm."""
    name = "policy_renewal"
    pdf_path = out_dir / f"{name}.pdf"
    truth_path = out_dir / f"{name}.truth.json"
    tb = TruthBuilder(f"{name}.pdf")
    st = make_common_styles()

    page_w, page_h = letter
    margin = 54.0
    usable_w = page_w - 2 * margin
    usable_h = page_h - 2 * margin

    # Exact geometry for Page 2 frames so AcroForm checkboxes in onPage align with statements.
    decl_frame_bottom = 60.0
    decl_frame_height = 240.0
    decl_frame_top = decl_frame_bottom + decl_frame_height  # 300.0 pt
    top_frame_bottom = 320.0
    top_frame_height = (page_h - margin) - top_frame_bottom  # 418.0 pt

    h_decl_heading = 16.0
    sa_decl_heading = 10.0
    h_decl_intro = 14.0
    sa_decl_intro = 12.0
    h_decl_stmt = 14.0
    sa_decl_stmt = 14.0
    cb_size = 12.0

    declarations: list[tuple[str, str, bool]] = [
        (
            "decl_ops_unchanged",
            "I confirm that insured business operations and locations remain unchanged.",
            True,
        ),
        (
            "decl_exclusions_ack",
            "I acknowledge receipt of the renewal exclusions and deductible schedule.",
            True,
        ),
        (
            "decl_umbrella_quote",
            "I request a separate quote for optional excess umbrella coverage.",
            False,
        ),
    ]

    # Pre-compute exact vertical positions of each declaration statement line.
    first_stmt_bottom = (
        decl_frame_top
        - h_decl_heading
        - sa_decl_heading
        - h_decl_intro
        - sa_decl_intro
        - h_decl_stmt
    )
    stmt_step = h_decl_stmt + sa_decl_stmt

    def on_page_declarations(canv: Any, _doc: Any) -> None:
        form = canv.acroForm
        for idx, (field_name, statement_text, is_checked) in enumerate(declarations):
            y_line_bottom = first_stmt_bottom - idx * stmt_step
            form.checkbox(
                name=field_name,
                tooltip=statement_text,
                x=margin,
                y=y_line_bottom + 1.0,
                size=cb_size,
                checked=is_checked,
                buttonStyle="check",
                shape="square",
                borderStyle="solid",
                borderWidth=1,
                borderColor=colors.black,
                fillColor=colors.white,
                textColor=colors.black,
                forceBorder=True,
            )

    page1_frame = Frame(
        margin, margin, usable_w, usable_h,
        leftPadding=0, bottomPadding=0, rightPadding=0, topPadding=0,
        id="p1_frame",
    )
    page2_top_frame = Frame(
        margin, top_frame_bottom, usable_w, top_frame_height,
        leftPadding=0, bottomPadding=0, rightPadding=0, topPadding=0,
        id="p2_top",
    )
    page2_decl_frame = Frame(
        margin, decl_frame_bottom, usable_w, decl_frame_height,
        leftPadding=0, bottomPadding=0, rightPadding=0, topPadding=0,
        id="p2_decl",
    )

    doc = BaseDocTemplate(
        str(pdf_path),
        pagesize=letter,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title="Commercial General Liability Policy Renewal Notice",
        author="Benchmark Generator",
        invariant=1,
    )
    doc.addPageTemplates(
        [
            PageTemplate(id="Page1", frames=[page1_frame]),
            PageTemplate(
                id="Page2",
                frames=[page2_top_frame, page2_decl_frame],
                onPage=on_page_declarations,
            ),
        ]
    )

    policy_details_rows = [
        ["Policy Number", "CGL-2026-449102"],
        ["Named Insured", "Alder & Pine Logistics Inc."],
        ["Policy Period", "2026-01-01 to 2027-01-01 (12:01 AM Standard Time)"],
        ["Issuing Carrier", "Meridian Commercial Indemnity Company"],
        ["Broker of Record", "Summit Risk Advisors LLC"],
        ["Billing Plan", "Annual Direct Bill (Net 30 Days)"],
        ["Renewal Status", "Offered - Pending Policyholder Confirmation"],
    ]

    coverage_items: list[tuple[str, str, str, Decimal]] = [
        ("General Aggregate Limit", "$2,000,000", "$2,500", Decimal("2450.00")),
        ("Products-Completed Operations Aggregate", "$2,000,000", "$2,500", Decimal("1180.00")),
        ("Personal and Advertising Injury", "$1,000,000", "$1,000", Decimal("620.00")),
        ("Each Occurrence Limit", "$1,000,000", "$2,500", Decimal("1540.00")),
        ("Damage to Premises Rented to You", "$300,000", "$1,000", Decimal("390.00")),
        ("Medical Expense Limit (Any One Person)", "$10,000", "$0", Decimal("220.00")),
    ]

    coverage_rows: list[list[Any]] = [["Coverage", "Limit", "Deductible", "Premium"]]
    total_premium = Decimal("0.00")
    for cov_name, limit_str, ded_str, prem in coverage_items:
        coverage_rows.append([cov_name, limit_str, ded_str, fmt_usd(prem)])
        total_premium += prem

    total_prem_idx = len(coverage_rows)
    coverage_rows.append(["Total annual premium", None, None, fmt_usd(total_premium)])
    coverage_merges = [(total_prem_idx, 0, 1, 3)]

    exclusions = [
        (
            "Expected or intended bodily injury or property damage caused directly by or at "
            "the active direction of any named insured, partner, or corporate executive officer."
        ),
        (
            "Discharge, dispersal, seepage, migration, release, or escape of industrial "
            "pollutants, hazardous waste, or chemical contaminants at any owned or leased premises."
        ),
        (
            "Liability assumed under any third-party contract or indemnity agreement, except "
            "for qualifying insured contracts explicitly endorsed on the declarations schedule."
        ),
        (
            "Claims arising from unauthorized network access, data breach, ransomware extortion, "
            "or electronic corruption of stored digital customer or business records."
        ),
        (
            "War, invasion, hostile military action, civil insurrection, nuclear radiation, or "
            "radioactive contamination regardless of any concurrent contributing cause."
        ),
    ]

    bullet_style = ParagraphStyle(
        "ExclusionBullet",
        fontName="Helvetica",
        fontSize=10,
        leading=13.5,
        textColor=TEXT_DARK,
        bulletFontName="Helvetica-Bold",
        bulletFontSize=10,
        bulletIndent=10,
        leftIndent=26,
        spaceBefore=0,
        spaceAfter=8,
    )

    decl_h1_style = ParagraphStyle(
        "DeclH1",
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=h_decl_heading,
        textColor=NAVY,
        spaceBefore=0,
        spaceAfter=sa_decl_heading,
    )
    decl_intro_style = ParagraphStyle(
        "DeclIntro",
        fontName="Helvetica",
        fontSize=10,
        leading=h_decl_intro,
        textColor=TEXT_DARK,
        spaceBefore=0,
        spaceAfter=sa_decl_intro,
    )
    decl_stmt_style = ParagraphStyle(
        "DeclStmt",
        fontName="Helvetica",
        fontSize=10,
        leading=h_decl_stmt,
        textColor=TEXT_DARK,
        leftIndent=22,
        spaceBefore=0,
        spaceAfter=sa_decl_stmt,
    )

    def cov_cell_style(r: int, c: int) -> ParagraphStyle:
        if r == 0 or r == total_prem_idx:
            return st["cell_b_l"] if c == 0 else st["cell_b_r"]
        return st["cell_l"] if c == 0 else st["cell_r"]

    story: list[Any] = [
        tb.heading("Commercial General Liability Policy Renewal Notice", 0, st["title"]),
        Paragraph(
            escape(
                "Your commercial general liability policy is eligible for annual renewal under "
                "the terms summarized below. Review the coverage limits, exclusions, and "
                "declarations carefully before submitting confirmation prior to 2025-12-18."
            ),
            st["body"],
        ),
        tb.heading("1. Policy Details", 1, st["h1"]),
        tb.table(
            rows=policy_details_rows,
            col_widths=[155.0, usable_w - 155.0],
            header_rows=0,
            style_cmds=[
                ("BACKGROUND", (0, 0), (0, -1), LIGHT_BG),
                ("GRID", (0, 0), (-1, -1), 0.5, GRID_GRAY),
                ("BOX", (0, 0), (-1, -1), 0.8, NAVY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ],
            cell_style_fn=lambda r, c: st["cell_b_l"] if c == 0 else st["cell_l"],
            caption=None,
        ),
        Spacer(1, 10),
        tb.heading("2. Renewal Coverage Schedule", 1, st["h1"]),
        tb.table(
            rows=coverage_rows,
            col_widths=[usable_w - 240.0, 80.0, 80.0, 80.0],
            header_rows=1,
            style_cmds=[
                ("BACKGROUND", (0, 0), (-1, 0), HEADER_LIGHT),
                ("BACKGROUND", (0, total_prem_idx), (-1, total_prem_idx), TOTAL_BG),
                ("GRID", (0, 0), (-1, -1), 0.5, GRID_GRAY),
                ("BOX", (0, 0), (-1, -1), 0.8, NAVY),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ],
            cell_style_fn=cov_cell_style,
            merges=coverage_merges,
            caption=None,
        ),
        NextPageTemplate("Page2"),
        PageBreak(),
        tb.heading("3. Principal Policy Exclusions", 1, st["h1"]),
        Paragraph(
            escape(
                "Coverage under this renewal policy does not apply to losses, defense costs, "
                "or claims arising directly or indirectly from the following excluded exposures:"
            ),
            st["body"],
        ),
    ]

    for excl_text in exclusions:
        story.append(tb.list_item(excl_text, None, bullet_style, bullet_char="•"))

    story.append(FrameBreak())
    story.append(tb.heading("4. Policyholder Declarations", 1, decl_h1_style))
    story.append(
        Paragraph(
            escape("Review and confirm the statements below to authorize policy renewal:"),
            decl_intro_style,
        )
    )

    for _, stmt_text, is_checked in declarations:
        tb.register_widget_checkbox(checked=is_checked, in_table=False)
        story.append(Paragraph(escape(stmt_text), decl_stmt_style))

    story.append(
        Paragraph(
            escape(
                "Underwriting Support: renewals@meridiancommercial.example | "
                "Policy Service Desk: (800) 555-0194"
            ),
            st["note"],
        )
    )

    doc.build(story)
    tb.write_truth(truth_path)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_l.py OUTPUT_DIR\n")
        return 1

    out_dir = Path(argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    build_tender_notice(out_dir)
    build_expense_report(out_dir)
    build_clinical_trial_summary(out_dir)
    build_delivery_note(out_dir)
    build_policy_renewal(out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
