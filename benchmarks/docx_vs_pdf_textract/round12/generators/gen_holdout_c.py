#!/usr/bin/env python3
"""Generate deterministic ReportLab test PDFs and matching ground-truth JSON files.

Usage:
    python gen_holdout_c.py OUTPUT_DIR
"""

from dataclasses import dataclass
import json
import os
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    Flowable,
    HRFlowable,
    ListFlowable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


@dataclass(frozen=True)
class CheckboxCell:
    """Data-level specification for a drawn checkbox inside a table cell."""

    checked: bool


TableCellInput = Union[str, CheckboxCell, None]


class DrawnCheckbox(Flowable):
    """Vector square checkbox with an optional drawn checkmark (no text)."""

    def __init__(self, size: float = 11.0, checked: bool = False) -> None:
        super().__init__()
        self.size = size
        self.checked = checked
        self.width = size
        self.height = size

    def wrap(self, availWidth: float, availHeight: float) -> Tuple[float, float]:
        return self.size, self.size

    def draw(self) -> None:
        canv = self.canv
        s = self.size
        canv.saveState()
        canv.setStrokeColor(colors.black)
        canv.setFillColor(colors.white)
        canv.setLineWidth(1.0)
        canv.rect(0, 0, s, s, stroke=1, fill=1)
        if self.checked:
            canv.setStrokeColor(colors.black)
            canv.setLineWidth(1.6)
            canv.setLineCap(1)
            canv.setLineJoin(1)
            path = canv.beginPath()
            path.moveTo(s * 0.20, s * 0.50)
            path.lineTo(s * 0.42, s * 0.24)
            path.lineTo(s * 0.82, s * 0.78)
            canv.drawPath(path, stroke=1, fill=0)
        canv.restoreState()


def make_styles() -> Dict[str, ParagraphStyle]:
    """Create built-in font ParagraphStyles shared across documents."""
    dark = colors.HexColor("#1B2631")
    muted = colors.HexColor("#4D5656")
    return {
        "letterhead_company": ParagraphStyle(
            "letterhead_company",
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=dark,
            spaceAfter=1,
        ),
        "letterhead_line": ParagraphStyle(
            "letterhead_line",
            fontName="Helvetica",
            fontSize=8.5,
            leading=11.5,
            textColor=muted,
            spaceAfter=1,
        ),
        "title": ParagraphStyle(
            "title",
            fontName="Helvetica-Bold",
            fontSize=16,
            leading=20,
            textColor=dark,
            spaceBefore=4,
            spaceAfter=8,
        ),
        "h1": ParagraphStyle(
            "h1",
            fontName="Helvetica-Bold",
            fontSize=12,
            leading=15,
            textColor=dark,
            spaceBefore=12,
            spaceAfter=5,
            keepWithNext=True,
        ),
        "h2": ParagraphStyle(
            "h2",
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=13.5,
            textColor=dark,
            spaceBefore=9,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "body": ParagraphStyle(
            "body",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13.5,
            textColor=colors.black,
            spaceAfter=6,
        ),
        "body_tight": ParagraphStyle(
            "body_tight",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13,
            textColor=colors.black,
            spaceAfter=3,
        ),
        "meta": ParagraphStyle(
            "meta",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=muted,
            spaceAfter=10,
        ),
        "list_item": ParagraphStyle(
            "list_item",
            fontName="Helvetica",
            fontSize=10,
            leading=13.5,
            textColor=colors.black,
            spaceAfter=4,
        ),
        "caption": ParagraphStyle(
            "caption",
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=13,
            textColor=dark,
            spaceBefore=8,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "cell": ParagraphStyle(
            "cell",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=colors.black,
            alignment=TA_LEFT,
        ),
        "cell_right": ParagraphStyle(
            "cell_right",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=colors.black,
            alignment=TA_RIGHT,
        ),
        "cell_center": ParagraphStyle(
            "cell_center",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=colors.black,
            alignment=TA_CENTER,
        ),
        "cell_bold": ParagraphStyle(
            "cell_bold",
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=12,
            textColor=colors.black,
            alignment=TA_LEFT,
        ),
        "cell_bold_right": ParagraphStyle(
            "cell_bold_right",
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=12,
            textColor=colors.black,
            alignment=TA_RIGHT,
        ),
        "cell_header": ParagraphStyle(
            "cell_header",
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=12,
            textColor=dark,
            alignment=TA_LEFT,
        ),
        "cell_header_right": ParagraphStyle(
            "cell_header_right",
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=12,
            textColor=dark,
            alignment=TA_RIGHT,
        ),
        "cell_header_center": ParagraphStyle(
            "cell_header_center",
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=12,
            textColor=dark,
            alignment=TA_CENTER,
        ),
        "cell_small": ParagraphStyle(
            "cell_small",
            fontName="Helvetica",
            fontSize=8.5,
            leading=11,
            textColor=colors.black,
            alignment=TA_LEFT,
        ),
        "cell_small_header": ParagraphStyle(
            "cell_small_header",
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=11,
            textColor=dark,
            alignment=TA_LEFT,
        ),
    }


def normalize_text(text: str) -> str:
    """Normalize internal line breaks/runs of whitespace to a single space."""
    return " ".join(text.split())


def fmt_cents(cents: int) -> str:
    """Format an integer cent amount as USD with two decimal places."""
    if cents < 0:
        return f"-${abs(cents) / 100:,.2f}"
    return f"${cents / 100:,.2f}"


def fmt_dollars(amount: int) -> str:
    """Format an integer dollar amount as USD."""
    if amount < 0:
        return f"-${abs(amount):,}"
    return f"${amount:,}"


def fmt_percent(value: float) -> str:
    """Format a percentage with one decimal place, avoiding -0.0%."""
    rounded = round(value, 1)
    if rounded == 0.0:
        rounded = 0.0
    return f"{rounded:.1f}%"


class DocumentBuilder:
    """Builds a ReportLab PDF and its exact ground-truth dict from the same data."""

    def __init__(
        self,
        stem: str,
        pagesize: Tuple[float, float],
        margins: Tuple[float, float, float, float] = (50, 50, 48, 48),
    ) -> None:
        self.stem = stem
        self.pagesize = pagesize
        self.margins = margins  # left, right, top, bottom
        self.styles = make_styles()
        self.story: List[Any] = []
        self.truth: Dict[str, Any] = {
            "document": f"{stem}.pdf",
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
        }

    def add_flowable(self, flowable: Flowable) -> None:
        self.story.append(flowable)

    def add_spacer(self, height: float) -> None:
        self.story.append(Spacer(1, height))

    def add_page_break(self) -> None:
        self.story.append(PageBreak())

    def add_heading(self, text: str, level: int) -> None:
        clean = normalize_text(text)
        style_map = {0: "title", 1: "h1", 2: "h2"}
        if level not in style_map:
            raise ValueError(f"Unsupported heading level: {level}")
        self.truth["headings"].append({"text": clean, "level": level})
        self.story.append(Paragraph(escape(clean), self.styles[style_map[level]]))

    def add_paragraph(self, text: str, style_name: str = "body") -> None:
        clean = normalize_text(text)
        self.story.append(Paragraph(escape(clean), self.styles[style_name]))

    def add_labeled_line(self, label: str, value: str) -> None:
        clean_label = normalize_text(label)
        clean_value = normalize_text(value)
        markup = f"<b>{escape(clean_label)}:</b> {escape(clean_value)}"
        self.story.append(Paragraph(markup, self.styles["body_tight"]))

    def add_note_paragraph(self, text: str) -> None:
        clean = normalize_text(text)
        markup = f"<b>Note:</b> {escape(clean)}"
        self.story.append(Paragraph(markup, self.styles["body"]))

    def add_bullet_list(self, items: Sequence[str], style_name: str = "body") -> None:
        flow_items = []
        for item in items:
            clean = normalize_text(item)
            self.truth["list_items"].append({"text": clean, "label": None})
            flow_items.append(Paragraph(escape(clean), self.styles[style_name]))
        self.story.append(
            ListFlowable(
                flow_items,
                bulletType="bullet",
                start="bulletchar",
                bulletFontName="Helvetica",
                bulletFontSize=9.5,
                leftIndent=18,
                spaceBefore=2,
                spaceAfter=6,
            )
        )

    def add_numbered_list(
        self, items: Sequence[str], style_name: str = "list_item"
    ) -> None:
        flow_items = []
        for idx, item in enumerate(items, start=1):
            clean = normalize_text(item)
            self.truth["list_items"].append({"text": clean, "label": f"{idx}."})
            flow_items.append(Paragraph(escape(clean), self.styles[style_name]))
        self.story.append(
            ListFlowable(
                flow_items,
                bulletType="1",
                bulletFormat="%s.",
                start=1,
                bulletFontName="Helvetica",
                bulletFontSize=10,
                leftIndent=22,
                spaceBefore=2,
                spaceAfter=8,
            )
        )

    def add_table(
        self,
        rows: Sequence[Sequence[TableCellInput]],
        col_widths: Sequence[float],
        *,
        header_rows: int = 1,
        caption: Optional[str] = None,
        merges: Sequence[Tuple[int, int, int, int]] = (),
        grid_mode: str = "grid",
        repeat_rows: int = 0,
        col_alignments: Optional[Sequence[str]] = None,
        bold_cols: Sequence[int] = (),
        bold_rows: Sequence[int] = (),
        shaded_rows: Sequence[int] = (),
        compact: bool = False,
        row_padding: Tuple[float, float] = (5, 5),
        h_padding: Tuple[float, float] = (6, 6),
    ) -> None:
        """Render a Platypus Table and record its exact logical grid in truth."""
        num_rows = len(rows)
        if num_rows == 0:
            raise ValueError("Table must have at least one row.")
        num_cols = len(rows[0])
        if len(col_widths) != num_cols:
            raise ValueError("col_widths length must match column count.")
        for row in rows:
            if len(row) != num_cols:
                raise ValueError("All table rows must have identical column counts.")

        covered_non_anchor: set[Tuple[int, int]] = set()
        for r, c, rs, cs in merges:
            if rs < 1 or cs < 1 or r < 0 or c < 0 or r + rs > num_rows or c + cs > num_cols:
                raise ValueError(f"Invalid merge bounds: {(r, c, rs, cs)}")
            if rows[r][c] is None:
                raise ValueError(f"Merge anchor {(r, c)} cannot be None.")
            for rr in range(r, r + rs):
                for cc in range(c, c + cs):
                    if (rr, cc) == (r, c):
                        continue
                    if (rr, cc) in covered_non_anchor:
                        raise ValueError(f"Overlapping merge at {(rr, cc)}")
                    if rows[rr][cc] is not None:
                        raise ValueError(
                            f"Covered cell {(rr, cc)} must be None in source data."
                        )
                    covered_non_anchor.add((rr, cc))

        if caption is not None:
            clean_caption = normalize_text(caption)
            self.story.append(Paragraph(escape(clean_caption), self.styles["caption"]))
        else:
            clean_caption = None

        aligns = list(col_alignments) if col_alignments is not None else ["left"] * num_cols
        bold_col_set = set(bold_cols)
        bold_row_set = set(bold_rows)

        pdf_rows: List[List[Any]] = []
        truth_cells: List[List[Optional[str]]] = []
        checkbox_coords: List[Tuple[int, int]] = []

        for r_idx, row in enumerate(rows):
            pdf_row: List[Any] = []
            truth_row: List[Optional[str]] = []
            is_header = r_idx < header_rows
            is_bold_row = r_idx in bold_row_set

            for c_idx, cell in enumerate(row):
                if (r_idx, c_idx) in covered_non_anchor:
                    pdf_row.append("")
                    truth_row.append(None)
                    continue

                if isinstance(cell, CheckboxCell):
                    pdf_row.append(DrawnCheckbox(size=11.0, checked=cell.checked))
                    truth_row.append("")
                    checkbox_coords.append((c_idx, r_idx))
                    self.truth["checkboxes"].append(
                        {"checked": cell.checked, "in_table": True, "kind": "drawn"}
                    )
                    continue

                if cell is None:
                    raise ValueError(
                        f"Unexpected None outside merge at {(r_idx, c_idx)}"
                    )

                clean_text = normalize_text(cell)
                truth_row.append(clean_text)

                if clean_text == "":
                    pdf_row.append("")
                    continue

                align = aligns[c_idx]
                if compact:
                    style_key = "cell_small_header" if is_header else "cell_small"
                elif is_header:
                    if align == "right":
                        style_key = "cell_header_right"
                    elif align == "center":
                        style_key = "cell_header_center"
                    else:
                        style_key = "cell_header"
                elif is_bold_row or c_idx in bold_col_set:
                    style_key = "cell_bold_right" if align == "right" else "cell_bold"
                else:
                    if align == "right":
                        style_key = "cell_right"
                    elif align == "center":
                        style_key = "cell_center"
                    else:
                        style_key = "cell"

                pdf_row.append(Paragraph(escape(clean_text), self.styles[style_key]))

            pdf_rows.append(pdf_row)
            truth_cells.append(truth_row)

        self.truth["tables"].append(
            {
                "caption": clean_caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": [list(m) for m in merges],
            }
        )

        style_cmds: List[Tuple[Any, ...]] = [
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), row_padding[0]),
            ("BOTTOMPADDING", (0, 0), (-1, -1), row_padding[1]),
            ("LEFTPADDING", (0, 0), (-1, -1), h_padding[0]),
            ("RIGHTPADDING", (0, 0), (-1, -1), h_padding[1]),
        ]

        if grid_mode == "grid":
            style_cmds.append(("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#7F8C8D")))
            if header_rows > 0:
                style_cmds.append(
                    (
                        "BACKGROUND",
                        (0, 0),
                        (-1, header_rows - 1),
                        colors.HexColor("#EBF0F5"),
                    )
                )
        elif grid_mode == "horizontal":
            rule_dark = colors.HexColor("#2C3E50")
            rule_light = colors.HexColor("#BDC3C7")
            style_cmds.append(("LINEABOVE", (0, 0), (-1, 0), 1.2, rule_dark))
            if header_rows > 0:
                style_cmds.append(
                    ("LINEBELOW", (0, header_rows - 1), (-1, header_rows - 1), 1.0, rule_dark)
                )
            if num_rows > header_rows + 1:
                style_cmds.append(
                    ("LINEBELOW", (0, header_rows), (-1, num_rows - 2), 0.5, rule_light)
                )
            style_cmds.append(("LINEBELOW", (0, -1), (-1, -1), 1.2, rule_dark))
        elif grid_mode == "none":
            pass
        else:
            raise ValueError(f"Unsupported grid_mode: {grid_mode}")

        for r_idx in shaded_rows:
            style_cmds.append(
                ("BACKGROUND", (0, r_idx), (-1, r_idx), colors.HexColor("#F2F4F4"))
            )

        for r, c, rs, cs in merges:
            style_cmds.append(("SPAN", (c, r), (c + cs - 1, r + rs - 1)))

        for c_idx, r_idx in checkbox_coords:
            style_cmds.append(("ALIGN", (c_idx, r_idx), (c_idx, r_idx), "CENTER"))

        table = Table(
            pdf_rows,
            colWidths=list(col_widths),
            repeatRows=repeat_rows,
            hAlign="LEFT",
        )
        table.setStyle(TableStyle(style_cmds))
        self.story.append(table)

    def register_widget_checkbox(self, checked: bool, in_table: bool = False) -> None:
        self.truth["checkboxes"].append(
            {"checked": checked, "in_table": in_table, "kind": "widget"}
        )

    def build(
        self,
        out_dir: str,
        *,
        on_first_page: Optional[Callable[[Any, Any], None]] = None,
        on_later_pages: Optional[Callable[[Any, Any], None]] = None,
    ) -> None:
        pdf_path = os.path.join(out_dir, f"{self.stem}.pdf")
        truth_path = os.path.join(out_dir, f"{self.stem}.truth.json")
        left_m, right_m, top_m, bottom_m = self.margins
        doc = SimpleDocTemplate(
            pdf_path,
            pagesize=self.pagesize,
            leftMargin=left_m,
            rightMargin=right_m,
            topMargin=top_m,
            bottomMargin=bottom_m,
            invariant=1,
        )
        build_kwargs: Dict[str, Any] = {}
        if on_first_page is not None:
            build_kwargs["onFirstPage"] = on_first_page
        if on_later_pages is not None:
            build_kwargs["onLaterPages"] = on_later_pages
        doc.build(self.story, **build_kwargs)

        with open(truth_path, "w", encoding="utf-8") as fh:
            json.dump(self.truth, fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def generate_freight_quote(out_dir: str) -> None:
    """1. freight_quote.pdf (1-2 pages, Letter)."""
    builder = DocumentBuilder("freight_quote", letter, margins=(50, 50, 44, 44))

    letterhead = [
        ("Meridian Freight and Logistics Inc.", "letterhead_company"),
        ("410 Harbor Boulevard, Suite 800, Long Beach, CA 90802", "letterhead_line"),
        (
            "Tel: (562) 555-0194 | quotes@meridianfreight.example | USDOT 2849103",
            "letterhead_line",
        ),
    ]
    for line_text, style_name in letterhead:
        builder.add_paragraph(line_text, style_name)
    builder.add_flowable(
        HRFlowable(
            width="100%",
            thickness=1.0,
            color=colors.HexColor("#2C3E50"),
            spaceBefore=4,
            spaceAfter=8,
        )
    )

    builder.add_heading("Domestic LTL Freight Rate Quote", level=0)

    builder.add_heading("Shipment Details", level=1)
    shipment_details: List[List[TableCellInput]] = [
        ["Quote Number:", "MFQ-2026-0418", "Issue Date:", "March 12, 2026"],
        ["Customer:", "Northstar Industrial Supply", "Valid Until:", "April 11, 2026"],
        ["Origin Terminal:", "Long Beach, CA 90802", "Service Level:", "Standard LTL"],
        ["Commodity:", "Machined Steel Fittings", "Freight Class:", "Class 70 (Palletized)"],
    ]
    builder.add_table(
        shipment_details,
        col_widths=[92, 158, 92, 158],
        header_rows=0,
        grid_mode="none",
        bold_cols=[0, 2],
        row_padding=(3, 3),
        h_padding=(2, 6),
    )

    builder.add_heading("Rate Schedule", level=1)
    builder.add_paragraph(
        "All linehaul rates below include an 18.0% regional fuel surcharge calculated on the base rate."
    )

    lane_specs = [
        ("Los Angeles, CA to Phoenix, AZ", "1,000 - 1,999 lbs", 48000),
        ("Los Angeles, CA to Denver, CO", "2,000 - 4,999 lbs", 92000),
        ("Los Angeles, CA to Dallas, TX", "2,000 - 4,999 lbs", 115000),
        ("Los Angeles, CA to Seattle, WA", "1,000 - 1,999 lbs", 76000),
        ("Los Angeles, CA to Chicago, IL", "5,000 - 9,999 lbs", 164000),
    ]

    rate_rows: List[List[TableCellInput]] = [
        ["Lane", "Weight band", "Rate", "Fuel surcharge", "Total"]
    ]
    grand_total_cents = 0
    for lane, band, rate_cents in lane_specs:
        fsc_cents = (rate_cents * 18) // 100
        total_cents = rate_cents + fsc_cents
        grand_total_cents += total_cents
        rate_rows.append(
            [
                lane,
                band,
                fmt_cents(rate_cents),
                fmt_cents(fsc_cents),
                fmt_cents(total_cents),
            ]
        )

    total_row_idx = len(rate_rows)
    rate_rows.append(["Total quote", None, None, None, fmt_cents(grand_total_cents)])

    builder.add_table(
        rate_rows,
        col_widths=[170, 105, 72, 81, 72],
        header_rows=1,
        merges=[(total_row_idx, 0, 1, 4)],
        grid_mode="grid",
        col_alignments=["left", "left", "right", "right", "right"],
        bold_rows=[total_row_idx],
        shaded_rows=[total_row_idx],
        row_padding=(5, 5),
        h_padding=(5, 5),
    )

    builder.add_heading("Terms and Conditions", level=1)
    conditions = [
        "Quoted rates apply strictly to standard palletized freight tendered with a single bill of lading per lane.",
        "Fuel surcharge percentages are indexed weekly to the U.S. Department of Energy West Coast diesel average.",
        "Standard carrier cargo liability is limited to $5.00 per pound unless excess valuation coverage is requested in writing prior to pickup.",
        "Detention beyond 45 minutes at pickup or delivery is billed at $85.00 per hour in 15-minute increments.",
        "Payment terms are Net 30 days from invoice date for approved commercial accounts.",
    ]
    builder.add_bullet_list(conditions, style_name="body")

    builder.build(out_dir)


def generate_training_plan(out_dir: str) -> None:
    """2. training_plan.pdf (2 pages, A4)."""
    builder = DocumentBuilder("training_plan", A4, margins=(50, 50, 48, 48))

    schedule_data = [
        ("Week 1", "Cloud Networking and VPC Architecture", "A. Lindqvist", 6),
        ("Week 2", "Infrastructure as Code with Declarative Modules", "M. Okafor", 8),
        ("Week 3", "Container Orchestration and Workload Scheduling", "S. Takahashi", 8),
        ("Week 4", "Identity Federation and Secrets Management", "R. Fernandez", 6),
        ("Week 5", "Observability Pipelines, Metrics, and Tracing", "S. Takahashi", 8),
        ("Week 6", "Automated CI/CD and Progressive Delivery", "M. Okafor", 6),
        ("Week 7", "Incident Response, Chaos Testing, and Recovery", "A. Lindqvist", 8),
        ("Week 8", "Cost Governance and Capstone Readiness Review", "R. Fernandez", 6),
    ]
    total_hours = sum(row[3] for row in schedule_data)

    builder.add_heading("Enterprise Cloud Operations Training Plan", level=0)
    builder.add_paragraph(
        f"This eight-week technical curriculum provides {total_hours} instructor-led hours for platform "
        "and site reliability engineers migrating core production services to managed cloud infrastructure."
    )

    builder.add_heading("Program Overview and Curriculum", level=1)
    builder.add_heading("Weekly Delivery Schedule", level=2)
    builder.add_paragraph(
        "Sessions combine architecture lectures with guided sandbox labs held every Tuesday and Thursday."
    )

    schedule_rows: List[List[TableCellInput]] = [["Week", "Module", "Trainer", "Hours"]]
    for week, module, trainer, hours in schedule_data:
        schedule_rows.append([week, module, trainer, str(hours)])

    builder.add_table(
        schedule_rows,
        col_widths=[58, 240, 125, 55],
        header_rows=1,
        grid_mode="grid",
        col_alignments=["left", "left", "left", "right"],
        row_padding=(6, 6),
        h_padding=(6, 6),
    )

    builder.add_heading("Delivery Format and Prerequisites", level=2)
    builder.add_paragraph(
        "Participants must hold active access to the corporate training sandbox and have at least one year "
        "of Linux administration and Git workflow experience. Attendance of at least 85% of live sessions "
        "is required to sit for the final capstone review."
    )

    builder.add_page_break()

    builder.add_heading("Learning Outcomes and Evaluation", level=1)
    builder.add_heading("Core Learning Outcomes", level=2)
    outcomes = [
        "Provision repeatable multi-region cloud environments using infrastructure-as-code templates, modular state management, and automated peer review checks.",
        "Configure centralized log aggregation, distributed tracing, and metric alerts that detect service degradation before customer impact.",
        "Execute structured incident triage workflows, lead post-incident root cause analyses, and publish remediation items with measurable delivery targets.",
        "Design zero-downtime deployment pipelines incorporating blue-green rollouts, automated smoke tests, and deterministic rollback verification steps.",
        "Enforce least-privilege identity policies, secret rotation schedules, and automated compliance scanning across staging and production accounts.",
        "Forecast monthly cloud infrastructure spend, eliminate idle compute capacity, and establish departmental budget anomaly alerts across workloads.",
    ]
    builder.add_numbered_list(outcomes, style_name="list_item")

    builder.add_heading("Assessment Framework", level=2)
    assessments = [
        ("Weekly Hands-On Lab Exercises", 25),
        ("Mid-Course Architecture Design Review", 20),
        ("Incident Response Simulation Drill", 25),
        ("Final Capstone Deployment and Oral Defense", 30),
    ]
    total_weight = sum(weight for _, weight in assessments)
    builder.add_paragraph(
        f"Completion certification requires a minimum combined score of 75% across four graded components "
        f"totaling {total_weight}%."
    )

    assessment_rows: List[List[TableCellInput]] = [["Assessment", "Weight"]]
    for name, weight in assessments:
        assessment_rows.append([name, f"{weight}%"])

    builder.add_table(
        assessment_rows,
        col_widths=[360, 118],
        header_rows=1,
        caption="Table 2: Graded Assessment Components and Weights",
        grid_mode="none",
        col_alignments=["left", "right"],
        row_padding=(5, 5),
        h_padding=(4, 6),
    )

    builder.add_spacer(8)
    builder.add_paragraph(
        "Digital completion certificates are issued by Engineering Enablement within five business days "
        "after final capstone scoring is approved."
    )

    builder.build(out_dir)


def generate_incident_report_form(out_dir: str) -> None:
    """3. incident_report_form.pdf (2 pages, Letter)."""
    builder = DocumentBuilder("incident_report_form", letter, margins=(50, 50, 48, 48))

    builder.add_heading("Workplace Safety Incident Report Form", level=0)

    builder.add_heading("Reporter and Incident Details", level=1)
    reporter_details = [
        ("Report ID", "IR-2026-0114"),
        ("Date of Incident", "February 18, 2026"),
        ("Time of Incident", "14:35 PST"),
        ("Facility Location", "Building B, Receiving Bay 3"),
        ("Reported By", "Hannah Morales, Shift Supervisor"),
        ("Department", "Warehouse Operations"),
        ("Contact Phone", "(503) 555-0148"),
        ("Contact Email", "h.morales@cascade-logistics.example"),
    ]
    for label, value in reporter_details:
        builder.add_labeled_line(label, value)

    builder.add_heading("Incident Classification", level=1)
    builder.add_paragraph(
        "Mark the single primary category that best describes the reported workplace event."
    )

    incident_types = [
        ("Near Miss / Hazard Observation", False),
        ("Minor First-Aid Injury", True),
        ("Equipment or Property Damage", False),
        ("Chemical Spill or Environmental Release", False),
        ("Forklift or Powered Vehicle Incident", False),
        ("Security or Unauthorized Access", False),
    ]
    type_rows: List[List[TableCellInput]] = [["Type", "Selected"]]
    for label, is_checked in incident_types:
        type_rows.append([label, CheckboxCell(checked=is_checked)])

    builder.add_table(
        type_rows,
        col_widths=[390, 110],
        header_rows=1,
        grid_mode="grid",
        col_alignments=["left", "center"],
        row_padding=(6, 6),
        h_padding=(8, 8),
    )

    builder.add_page_break()

    builder.add_heading("Incident Summary and Immediate Actions", level=1)
    builder.add_paragraph(
        "While unloading inbound palletized cartons at Receiving Bay 3, an associate grasped a damaged "
        "steel strapping band that snapped under tension, causing a superficial laceration on the left "
        "palm. Work in the bay was paused immediately and the area was inspected for additional loose bands."
    )
    builder.add_paragraph(
        "On-site first-aid personnel cleaned and bandaged the laceration within ten minutes, and the "
        "associate declined external clinic referral. Damaged pallets from the same shipment were moved "
        "to the quarantine lane, cut-resistant gloves were verified for all dock crew members, and the "
        "supplier quality team was notified for corrective packaging action."
    )

    builder.add_heading("Witness Information", level=1)
    builder.add_paragraph(
        "Individuals present in Receiving Bay 3 at the time of the event are listed below."
    )

    witnesses = [
        ("David Chen", "(503) 555-0172 / d.chen@cascade-logistics.example", "Yes"),
        ("Priya Nair", "(503) 555-0189 / p.nair@cascade-logistics.example", "Yes"),
        ("Marcus Bell", "(503) 555-0134 / m.bell@cascade-logistics.example", "No"),
        ("Elena Kowalski", "(503) 555-0161 / e.kowalski@cascade-logistics.example", "Yes"),
    ]
    witness_rows: List[List[TableCellInput]] = [["Name", "Contact", "Statement taken"]]
    for name, contact, taken in witnesses:
        witness_rows.append([name, contact, taken])

    builder.add_table(
        witness_rows,
        col_widths=[125, 275, 100],
        header_rows=1,
        grid_mode="grid",
        col_alignments=["left", "left", "center"],
        row_padding=(6, 6),
        h_padding=(6, 6),
    )

    builder.add_heading("Supervisor Verification", level=1)
    builder.add_paragraph(
        "I confirm that the facts recorded in this report accurately describe the incident and immediate "
        "containment measures completed on site."
    )
    builder.add_spacer(14)
    builder.add_paragraph("Signature: ____________", style_name="body")
    builder.add_labeled_line("Printed Name", "Hannah Morales")
    builder.add_labeled_line("Date Signed", "February 18, 2026")

    builder.build(out_dir)


def generate_monthly_budget_report(out_dir: str) -> None:
    """4. monthly_budget_report.pdf (2 pages, A4 landscape)."""
    builder = DocumentBuilder(
        "monthly_budget_report", landscape(A4), margins=(40, 40, 38, 38)
    )

    builder.add_heading("Monthly Departmental Budget Variance Report - March 2026", level=0)
    builder.add_paragraph(
        "Reporting Period: March 2026 | Prepared by: Corporate Financial Planning and Analysis | Currency: USD",
        style_name="meta",
    )

    divisions: List[Tuple[str, List[Tuple[str, int, int]]]] = [
        (
            "Division: Engineering and Product",
            [
                ("Core Platform Engineering", 185000, 179450),
                ("Cloud Infrastructure", 142000, 148390),
                ("Data Engineering", 118000, 114460),
                ("Security Engineering", 96000, 92160),
                ("Quality Assurance", 74000, 72520),
                ("Product Management", 88000, 86240),
            ],
        ),
        (
            "Division: Commercial and Revenue",
            [
                ("Enterprise Sales", 164000, 170560),
                ("Mid-Market Sales", 112000, 108640),
                ("Solutions Architecture", 82000, 79540),
                ("Customer Success", 94000, 91180),
                ("Demand Generation", 105000, 111300),
                ("Brand and Communications", 62000, 59520),
            ],
        ),
        (
            "Division: Operations and Supply Chain",
            [
                ("Procurement and Sourcing", 68000, 65960),
                ("Warehouse Fulfillment", 126000, 131040),
                ("Freight and Distribution", 134000, 128640),
                ("Field Support Services", 78000, 76440),
                ("Facilities Management", 64000, 62080),
            ],
        ),
        (
            "Division: Corporate and Administration",
            [
                ("Finance and Accounting", 92000, 89240),
                ("Legal and Compliance", 84000, 88200),
                ("Human Resources", 76000, 74480),
                ("Corporate IT Support", 72000, 69840),
                ("Executive Office", 66000, 64680),
            ],
        ),
    ]

    # 1 header + 4 division rows + 22 department rows + 1 grand total = 28 rows total.
    table_rows: List[List[TableCellInput]] = [
        ["Department", "Budget", "Actual", "Variance", "%"]
    ]
    merges: List[Tuple[int, int, int, int]] = []
    bold_rows: List[int] = []
    shaded_rows: List[int] = []

    total_budget = 0
    total_actual = 0

    for div_name, depts in divisions:
        div_row_idx = len(table_rows)
        table_rows.append([div_name, None, None, None, None])
        merges.append((div_row_idx, 0, 1, 5))
        bold_rows.append(div_row_idx)
        shaded_rows.append(div_row_idx)

        for dept_name, budget_usd, actual_usd in depts:
            variance_usd = budget_usd - actual_usd
            pct = (variance_usd / budget_usd) * 100.0
            total_budget += budget_usd
            total_actual += actual_usd
            table_rows.append(
                [
                    dept_name,
                    fmt_dollars(budget_usd),
                    fmt_dollars(actual_usd),
                    fmt_dollars(variance_usd),
                    fmt_percent(pct),
                ]
            )

    total_variance = total_budget - total_actual
    total_pct = (total_variance / total_budget) * 100.0
    total_row_idx = len(table_rows)
    table_rows.append(
        [
            "Total Company",
            fmt_dollars(total_budget),
            fmt_dollars(total_actual),
            fmt_dollars(total_variance),
            fmt_percent(total_pct),
        ]
    )
    bold_rows.append(total_row_idx)
    shaded_rows.append(total_row_idx)

    builder.add_table(
        table_rows,
        col_widths=[290, 115, 115, 115, 114],
        header_rows=1,
        merges=merges,
        grid_mode="grid",
        repeat_rows=1,
        col_alignments=["left", "right", "right", "right", "right"],
        bold_rows=bold_rows,
        shaded_rows=shaded_rows,
        row_padding=(6, 6),
        h_padding=(6, 6),
    )

    builder.add_spacer(12)
    builder.add_note_paragraph(
        "Variance is calculated as Budget minus Actual; positive values indicate favorable spending "
        "below budget and negative values indicate overspend above budget. Percentage variance equals "
        "Variance divided by Budget. Unfavorable variances exceeding 4.0% require a written department "
        "commentary before the quarterly close."
    )

    builder.build(out_dir)


def generate_vendor_contact_sheet(out_dir: str) -> None:
    """5. vendor_contact_sheet.pdf (1 page, A4)."""
    builder = DocumentBuilder("vendor_contact_sheet", A4, margins=(45, 45, 48, 48))

    builder.add_heading("Approved Vendor Contact Sheet", level=0)
    builder.add_paragraph(
        "Effective Date: April 1, 2026 | Procurement Office | Internal Reference Only",
        style_name="meta",
    )

    vendors = [
        ("Summit Logistics Group", "Rachel Lin", "(206) 555-0112", "r.lin@summitlog.example", "Logistics"),
        ("Apex Packaging Corp", "Rajiv Patel", "(503) 555-0145", "r.patel@apexpack.example", "Packaging"),
        ("Crestline IT Hardware", "Thomas Grant", "(415) 555-0183", "t.grant@crestlineit.example", "IT Hardware"),
        ("Harbor Office Supply", "Sofia Reyes", "(206) 555-0129", "s.reyes@harboroff.example", "Office Supply"),
        ("Northwind Facilities", "Owen Brooks", "(425) 555-0167", "o.brooks@northwind.example", "Facilities"),
        ("Stratos Cloud Systems", "Naomi Sato", "(415) 555-0194", "n.sato@stratoscloud.example", "Cloud Hosting"),
        ("Vanguard Site Security", "Derrick Cole", "(503) 555-0158", "d.cole@vanguardsec.example", "Security"),
        ("Redwood Print Works", "Claire Bennett", "(206) 555-0176", "c.bennett@redwoodpr.example", "Printing"),
    ]
    contact_rows: List[List[TableCellInput]] = [
        ["Vendor", "Contact", "Phone", "Email", "Category"]
    ]
    for vendor in vendors:
        contact_rows.append(list(vendor))

    builder.add_table(
        contact_rows,
        col_widths=[112, 82, 82, 144, 72],
        header_rows=1,
        grid_mode="horizontal",
        compact=True,
        row_padding=(6, 6),
        h_padding=(4, 4),
    )

    preferred_vendors = [
        (
            "pref_summit",
            "Preferred vendor: Summit Logistics Group (Primary Freight Carrier)",
            True,
        ),
        (
            "pref_apex",
            "Preferred vendor: Apex Packaging Corp (Corrugated and Pallet Supplies)",
            True,
        ),
        (
            "pref_crestline",
            "Preferred vendor: Crestline IT Hardware (Workstations and Peripherals)",
            False,
        ),
    ]

    for _, _, is_checked in preferred_vendors:
        builder.register_widget_checkbox(checked=is_checked, in_table=False)

    def draw_preferred_checkboxes(canv: Any, doc: Any) -> None:
        canv.saveState()
        left_x = doc.leftMargin + 6
        start_y = 468.0
        row_step = 26.0

        canv.setFont("Helvetica-Bold", 10)
        canv.setFillColor(colors.HexColor("#1B2631"))
        canv.drawString(left_x, start_y + 26.0, "Annual Preferred Vendor Designations")

        form = canv.acroForm
        for idx, (field_name, line_label, is_checked) in enumerate(preferred_vendors):
            y_text = start_y - idx * row_step
            form.checkbox(
                name=field_name,
                tooltip=line_label,
                checked=is_checked,
                x=left_x,
                y=y_text - 2.0,
                size=12,
                buttonStyle="check",
                shape="square",
                borderStyle="solid",
                borderWidth=1,
                borderColor=colors.black,
                fillColor=colors.white,
                textColor=colors.black,
                forceBorder=True,
            )
            canv.setFont("Helvetica", 10)
            canv.setFillColor(colors.black)
            canv.drawString(left_x + 20.0, y_text, line_label)

        canv.restoreState()

    builder.build(out_dir, on_first_page=draw_preferred_checkboxes)


def main(argv: Sequence[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_holdout_c.py OUTPUT_DIR\n")
        return 1

    out_dir = argv[1]
    os.makedirs(out_dir, exist_ok=True)

    generate_freight_quote(out_dir)
    generate_training_plan(out_dir)
    generate_incident_report_form(out_dir)
    generate_monthly_budget_report(out_dir)
    generate_vendor_contact_sheet(out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
