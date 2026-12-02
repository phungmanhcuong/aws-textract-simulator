#!/usr/bin/env python3
"""Generate realistic benchmark .docx files and matching .truth.json ground truth."""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import sys
from typing import Any

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


UNCHECKED_GLYPH = "\u2610"
CHECKED_GLYPH = "\u2612"


def format_currency(amount: Decimal) -> str:
    return f"${amount:,.2f}"


def strip_checkbox_glyphs(text: str) -> str:
    cleaned = text.replace(UNCHECKED_GLYPH, "").replace(CHECKED_GLYPH, "")
    return " ".join(cleaned.split())


def set_table_width(table: Any, total_width_in: float) -> None:
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(int(round(total_width_in * 1440))))
    tbl_w.set(qn("w:type"), "dxa")


def set_table_cell_margins(
    table: Any,
    top: int = 65,
    bottom: int = 65,
    left: int = 100,
    right: int = 100,
) -> None:
    tbl_pr = table._tbl.tblPr
    for old in tbl_pr.findall(qn("w:tblCellMar")):
        tbl_pr.remove(old)
    tbl_cell_mar = OxmlElement("w:tblCellMar")
    for side, val in (
        ("top", top),
        ("bottom", bottom),
        ("left", left),
        ("right", right),
    ):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tbl_cell_mar.append(node)
    tbl_look = tbl_pr.find(qn("w:tblLook"))
    if tbl_look is not None:
        tbl_look.addprevious(tbl_cell_mar)
    else:
        tbl_pr.append(tbl_cell_mar)


def set_cell_shading(cell: Any, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for old in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(old)
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tc_pr.append(shd)


def set_row_header(row: Any) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:tblHeader")) is None:
        tr_pr.append(OxmlElement("w:tblHeader"))


def set_row_cant_split(row: Any) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(OxmlElement("w:cantSplit"))


class DocBuilder:
    """Builds a .docx and its exact .truth.json simultaneously from shared data."""

    def __init__(
        self,
        name: str,
        *,
        font_name: str = "Arial",
        body_size_pt: float = 10.5,
        margin_tb_in: float = 0.70,
        margin_lr_in: float = 0.75,
        accent_rgb: tuple[int, int, int] = (0x1B, 0x36, 0x5D),
    ) -> None:
        self.name = name
        self.font_name = font_name
        self.body_size_pt = body_size_pt
        self.accent_color = RGBColor(*accent_rgb)
        self.doc = docx.Document()

        self.headings: list[dict[str, Any]] = []
        self.list_items: list[dict[str, Any]] = []
        self.tables: list[dict[str, Any]] = []
        self.checkboxes: list[dict[str, Any]] = []
        self._list_number_counter = 0

        self._configure_page(margin_tb_in, margin_lr_in)
        self._configure_styles()

    def _configure_page(self, margin_tb_in: float, margin_lr_in: float) -> None:
        section = self.doc.sections[0]
        section.page_width = Inches(8.5)
        section.page_height = Inches(11.0)
        section.top_margin = Inches(margin_tb_in)
        section.bottom_margin = Inches(margin_tb_in)
        section.left_margin = Inches(margin_lr_in)
        section.right_margin = Inches(margin_lr_in)

    def _configure_styles(self) -> None:
        dark_text = RGBColor(0x1F, 0x24, 0x2B)

        normal = self.doc.styles["Normal"]
        normal.font.name = self.font_name
        normal.font.size = Pt(self.body_size_pt)
        normal.font.color.rgb = dark_text
        normal.paragraph_format.space_before = Pt(0)
        normal.paragraph_format.space_after = Pt(5)
        normal.paragraph_format.line_spacing = 1.15

        title = self.doc.styles["Title"]
        title.font.name = self.font_name
        title.font.size = Pt(17)
        title.font.bold = True
        title.font.color.rgb = self.accent_color
        title.paragraph_format.space_before = Pt(0)
        title.paragraph_format.space_after = Pt(8)

        h1 = self.doc.styles["Heading 1"]
        h1.font.name = self.font_name
        h1.font.size = Pt(13)
        h1.font.bold = True
        h1.font.color.rgb = self.accent_color
        h1.paragraph_format.space_before = Pt(11)
        h1.paragraph_format.space_after = Pt(4)
        h1.paragraph_format.keep_with_next = True

        h2 = self.doc.styles["Heading 2"]
        h2.font.name = self.font_name
        h2.font.size = Pt(11)
        h2.font.bold = True
        h2.font.color.rgb = RGBColor(0x2F, 0x4F, 0x75)
        h2.paragraph_format.space_before = Pt(8)
        h2.paragraph_format.space_after = Pt(3)
        h2.paragraph_format.keep_with_next = True

        for list_style_name in ("List Bullet", "List Bullet 2", "List Number"):
            lst = self.doc.styles[list_style_name]
            lst.font.name = self.font_name
            lst.font.size = Pt(self.body_size_pt)
            lst.font.color.rgb = dark_text
            lst.paragraph_format.space_before = Pt(1)
            lst.paragraph_format.space_after = Pt(3)
            lst.paragraph_format.line_spacing = 1.12

    def _record_checkboxes(self, text: str, *, in_table: bool) -> None:
        for ch in text:
            if ch == UNCHECKED_GLYPH:
                self.checkboxes.append(
                    {"checked": False, "in_table": in_table, "kind": "glyph"}
                )
            elif ch == CHECKED_GLYPH:
                self.checkboxes.append(
                    {"checked": True, "in_table": in_table, "kind": "glyph"}
                )

    def add_title(self, text: str, *, space_before_pt: float | None = None) -> None:
        p = self.doc.add_paragraph(style="Title")
        if space_before_pt is not None:
            p.paragraph_format.space_before = Pt(space_before_pt)
        run = p.add_run(text)
        run.font.name = self.font_name
        self.headings.append({"text": text, "level": 0})

    def add_heading(
        self,
        text: str,
        level: int,
        *,
        page_break_before: bool = False,
    ) -> None:
        if level not in (1, 2):
            raise ValueError(f"Unsupported heading level: {level}")
        p = self.doc.add_paragraph(style=f"Heading {level}")
        if page_break_before:
            p.paragraph_format.page_break_before = True
        run = p.add_run(text)
        run.font.name = self.font_name
        self.headings.append({"text": text, "level": level})

    def add_paragraph(
        self,
        text: str,
        *,
        font_size_pt: float | None = None,
        italic: bool = False,
        bold: bool = False,
        color_rgb: tuple[int, int, int] | None = None,
        space_before_pt: float | None = None,
        space_after_pt: float | None = None,
        keep_with_next: bool = False,
        align: Any = None,
    ) -> None:
        p = self.doc.add_paragraph(style="Normal")
        if space_before_pt is not None:
            p.paragraph_format.space_before = Pt(space_before_pt)
        if space_after_pt is not None:
            p.paragraph_format.space_after = Pt(space_after_pt)
        if keep_with_next:
            p.paragraph_format.keep_with_next = True
        if align is not None:
            p.alignment = align
        run = p.add_run(text)
        run.font.name = self.font_name
        if font_size_pt is not None:
            run.font.size = Pt(font_size_pt)
        if italic:
            run.italic = True
        if bold:
            run.bold = True
        if color_rgb is not None:
            run.font.color.rgb = RGBColor(*color_rgb)
        self._record_checkboxes(text, in_table=False)

    def add_label_value(
        self,
        label: str,
        value: str,
        *,
        space_after_pt: float = 2.5,
    ) -> None:
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after_pt)
        label_run = p.add_run(f"{label}: ")
        label_run.font.name = self.font_name
        label_run.bold = True
        val_run = p.add_run(value)
        val_run.font.name = self.font_name
        self._record_checkboxes(f"{label}: {value}", in_table=False)

    def add_multiline_block(
        self,
        lines: list[str],
        *,
        first_line_bold: bool = False,
        first_line_size_pt: float | None = None,
        first_line_color_rgb: tuple[int, int, int] | None = None,
        space_after_pt: float = 8.0,
    ) -> None:
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after_pt)
        p.paragraph_format.line_spacing = 1.15
        for idx, line in enumerate(lines):
            run = p.add_run(line)
            run.font.name = self.font_name
            if idx == 0:
                if first_line_bold:
                    run.bold = True
                if first_line_size_pt is not None:
                    run.font.size = Pt(first_line_size_pt)
                if first_line_color_rgb is not None:
                    run.font.color.rgb = RGBColor(*first_line_color_rgb)
            if idx < len(lines) - 1:
                run.add_break()
            self._record_checkboxes(line, in_table=False)

    def add_bullet(self, text: str, *, level: int = 1) -> None:
        style_name = "List Bullet" if level == 1 else "List Bullet 2"
        p = self.doc.add_paragraph(style=style_name)
        run = p.add_run(text)
        run.font.name = self.font_name
        self.list_items.append({"text": text, "label": None})
        self._record_checkboxes(text, in_table=False)

    def add_numbered_item(self, text: str) -> None:
        self._list_number_counter += 1
        p = self.doc.add_paragraph(style="List Number")
        run = p.add_run(text)
        run.font.name = self.font_name
        self.list_items.append(
            {"text": text, "label": f"{self._list_number_counter}."}
        )
        self._record_checkboxes(text, in_table=False)

    def add_table(
        self,
        rows: list[list[str | None]],
        col_widths: list[float],
        *,
        header_rows: int = 1,
        caption: str | None = None,
        merges: list[tuple[int, int, int, int]] | None = None,
        alignments: list[Any] | None = None,
        header_fill: str | None = None,
        bold_last_row: bool = False,
        font_size_pt: float = 9.5,
        cell_margins: tuple[int, int, int, int] = (65, 65, 100, 100),
    ) -> None:
        if not rows or not rows[0]:
            raise ValueError("Table must contain at least one row and column.")
        n_rows = len(rows)
        n_cols = len(rows[0])
        if len(col_widths) != n_cols:
            raise ValueError("col_widths length must match table column count.")
        for row in rows:
            if len(row) != n_cols:
                raise ValueError("All table rows must have equal column count.")

        merge_list = list(merges or [])
        covered: set[tuple[int, int]] = set()
        merge_spans: dict[tuple[int, int], tuple[int, int]] = {}
        for r0, c0, r_span, c_span in merge_list:
            if r_span < 1 or c_span < 1 or (r_span == 1 and c_span == 1):
                raise ValueError(f"Invalid merge span: {(r0, c0, r_span, c_span)}")
            if r0 < 0 or c0 < 0 or r0 + r_span > n_rows or c0 + c_span > n_cols:
                raise ValueError(f"Out-of-bounds merge: {(r0, c0, r_span, c_span)}")
            if rows[r0][c0] is None:
                raise ValueError(f"Merged origin {(r0, c0)} must have string text.")
            merge_spans[(r0, c0)] = (r_span, c_span)
            for r in range(r0, r0 + r_span):
                for c in range(c0, c0 + c_span):
                    if (r, c) != (r0, c0):
                        if rows[r][c] is not None:
                            raise ValueError(
                                f"Covered cell {(r, c)} must be None in input data."
                            )
                        covered.add((r, c))

        for r in range(n_rows):
            for c in range(n_cols):
                if (r, c) not in covered and rows[r][c] is None:
                    raise ValueError(f"Unmerged cell {(r, c)} cannot be None.")

        if caption is not None:
            self.add_paragraph(
                caption,
                font_size_pt=9.5,
                italic=True,
                color_rgb=(0x33, 0x3D, 0x4B),
                space_before_pt=5,
                space_after_pt=3,
                keep_with_next=True,
            )

        table = self.doc.add_table(rows=n_rows, cols=n_cols)
        table.style = "Table Grid"
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        set_table_width(table, sum(col_widths))
        set_table_cell_margins(table, *cell_margins)

        for c, width_in in enumerate(col_widths):
            table.columns[c].width = Inches(width_in)
        for r in range(n_rows):
            row_obj = table.rows[r]
            set_row_cant_split(row_obj)
            if r < header_rows:
                set_row_header(row_obj)
            for c, width_in in enumerate(col_widths):
                table.cell(r, c).width = Inches(width_in)

        for r0, c0, r_span, c_span in merge_list:
            top_left = table.cell(r0, c0)
            bottom_right = table.cell(r0 + r_span - 1, c0 + c_span - 1)
            merged_cell = top_left.merge(bottom_right)
            merged_cell.text = ""
            merged_cell.width = Inches(sum(col_widths[c0 : c0 + c_span]))

        truth_cells: list[list[str | None]] = []
        for r in range(n_rows):
            truth_row: list[str | None] = []
            is_header = r < header_rows
            is_bold_row = is_header or (bold_last_row and r == n_rows - 1)
            for c in range(n_cols):
                if (r, c) in covered:
                    truth_row.append(None)
                    continue
                raw_text = rows[r][c]
                assert raw_text is not None
                self._record_checkboxes(raw_text, in_table=True)
                truth_row.append(strip_checkbox_glyphs(raw_text))

                cell = table.cell(r, c)
                if is_header and header_fill is not None:
                    set_cell_shading(cell, header_fill)
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.08
                if alignments is not None and alignments[c] is not None:
                    p.alignment = alignments[c]
                elif is_header:
                    p.alignment = WD_ALIGN_PARAGRAPH.LEFT

                run = p.add_run(raw_text)
                run.font.name = self.font_name
                run.font.size = Pt(font_size_pt)
                run.bold = is_bold_row
            truth_cells.append(truth_row)

        spacer = self.doc.add_paragraph(style="Normal")
        spacer.paragraph_format.space_before = Pt(0)
        spacer.paragraph_format.space_after = Pt(3)
        spacer.paragraph_format.line_spacing = 1.0

        self.tables.append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": [[r0, c0, rs, cs] for (r0, c0, rs, cs) in merge_list],
            }
        )

    def save(self, output_dir: Path) -> None:
        docx_path = output_dir / f"{self.name}.docx"
        truth_path = output_dir / f"{self.name}.truth.json"
        self.doc.save(str(docx_path))

        truth = {
            "document": f"{self.name}.docx",
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
        }
        with open(truth_path, "w", encoding="utf-8") as fh:
            json.dump(truth, fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def build_insurance_quote(output_dir: Path) -> None:
    builder = DocBuilder("insurance_quote", font_name="Calibri", body_size_pt=10.5)

    applicant_details = [
        ("Quote Reference", "QTE-2026-08419"),
        ("Issue Date", "October 5, 2026"),
        ("Quote Expiration", "November 4, 2026"),
        ("Applicant", "Northbridge Precision Manufacturing LLC"),
        ("Primary Contact", "Hannah Gallagher, Operations Director"),
        ("Insured Location", "1420 Harbor View Parkway, Suite 300, Portland, OR 97201"),
        ("Proposed Policy Term", "November 1, 2026 to November 1, 2027 (12 Months)"),
        ("Underwriter", "Marcus Chen, CPCU — Pacific Mutual Commercial Lines"),
    ]

    coverages = [
        ("Commercial General Liability", "$2,000,000 / $4,000,000", "$1,000", Decimal("245.00")),
        ("Commercial Property (Building & Contents)", "$1,500,000", "$2,500", Decimal("310.50")),
        ("Business Income & Extra Expense", "$500,000", "72-Hour Waiting", Decimal("118.25")),
        ("Equipment Breakdown", "$250,000", "$1,000", Decimal("64.75")),
        ("Cyber & Data Breach Liability", "$1,000,000", "$5,000", Decimal("142.00")),
        ("Commercial Umbrella Liability", "$5,000,000", "$10,000 SIR", Decimal("169.50")),
    ]
    total_monthly = sum((item[3] for item in coverages), Decimal("0.00"))
    total_annual = total_monthly * 12

    exclusions = [
        "Loss or damage caused directly or indirectly by flood, surface water, mudslide, or earth movement, unless endorsed separately.",
        "Bodily injury or property damage expected or intended from the standpoint of any insured.",
        "Claims arising from professional engineering, design, or consulting errors and omissions.",
        "Statutory workers' compensation obligations or employer liability covered under separate state-mandated policies.",
        "Gradual wear and tear, rust, corrosion, hidden mechanical defects, or routine maintenance expenses.",
        "Loss resulting from war, hostile military action, nuclear reaction, or radioactive contamination.",
    ]

    builder.add_title("Commercial Business Insurance Quote")
    builder.add_paragraph(
        "Pacific Mutual Commercial Lines has prepared the following commercial package "
        "quote based on the underwriting application submitted on September 28, 2026.",
        space_after_pt=6,
    )

    for label, value in applicant_details:
        builder.add_label_value(label, value)

    builder.add_heading("Proposed Coverage Options", 1)
    builder.add_paragraph(
        "Coverage limits, applicable deductibles, and monthly installment premiums for "
        "the requested policy term are itemized below. Annualized total premium equals "
        f"{format_currency(total_annual)} when billed on a 12-month installment schedule."
    )

    coverage_rows: list[list[str | None]] = [
        ["Coverage", "Limit", "Deductible", "Monthly premium"]
    ]
    for cov_name, limit_str, ded_str, premium in coverages:
        coverage_rows.append([cov_name, limit_str, ded_str, format_currency(premium)])
    total_row_idx = len(coverage_rows)
    coverage_rows.append(
        ["Total monthly premium", None, None, format_currency(total_monthly)]
    )

    builder.add_table(
        coverage_rows,
        col_widths=[2.75, 1.65, 1.35, 1.25],
        header_rows=1,
        caption="Table 1: Commercial Coverage Options and Monthly Premiums",
        merges=[(total_row_idx, 0, 1, 3)],
        alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
        bold_last_row=True,
        font_size_pt=9.5,
    )

    builder.add_heading("Key Policy Exclusions", 1)
    builder.add_paragraph(
        "This quotation is subject to standard ISO commercial policy forms and excludes "
        "the following exposures unless added by written endorsement:"
    )
    for item in exclusions:
        builder.add_bullet(item, level=1)

    builder.add_heading("Binding Instructions", 1)
    builder.add_paragraph(
        "To bind coverage prior to the expiration date above, return a signed application "
        "confirmation along with the initial monthly installment of "
        f"{format_currency(total_monthly)} and a five-year currently valued loss run "
        "from your prior carrier. Coverage cannot be bound by voicemail or automated email."
    )

    builder.add_paragraph(
        "Disclaimer: This document is a non-binding quotation prepared solely for "
        "illustration and underwriting review. No coverage is in force until confirmed "
        "in writing by an authorized Pacific Mutual Commercial Lines underwriter. Final "
        "premiums, limits, terms, and conditions remain subject to satisfactory physical "
        "inspection, verification of payroll and revenue figures, and full policy wording. "
        "In the event of any discrepancy between this quote summary and the issued policy, "
        "the terms and exclusions of the issued policy shall govern.",
        font_size_pt=8.5,
        color_rgb=(0x4B, 0x55, 0x63),
        space_before_pt=8,
        space_after_pt=0,
    )

    builder.save(output_dir)


def build_conference_schedule(output_dir: Path) -> None:
    builder = DocBuilder("conference_schedule", font_name="Arial", body_size_pt=10.0)

    day1_sessions = [
        ("08:00 - 09:00", "Registration, Badge Pickup, and Morning Coffee", "Main Concourse", False),
        (
            "09:00 - 10:00",
            "Opening Keynote: Resilient Cloud Data Platforms at Global Scale — Dr. Elena Rostova (Grand Ballroom)",
            None,
            True,
        ),
        ("10:15 - 11:15", "Streaming Ingestion Patterns with Partitioned Logs — David Park", "Room 204A", False),
        ("11:30 - 12:30", "Zero-Downtime Schema Migrations in Multi-Tenant Stores — Priya Nair", "Room 204B", False),
        ("12:30 - 13:30", "Networking Lunch and Sponsor Showcase", "Exhibition Hall C", False),
        ("13:30 - 14:30", "Evaluating Document OCR and Table Extraction Pipelines — Mateo Silva", "Room 301", False),
        ("14:45 - 15:45", "Cost Governance for Analytical Warehouse Workloads — Rachel Kim", "Room 204A", False),
        ("16:00 - 17:00", "Panel: Security and Privacy in Enterprise AI Workflows", "Auditorium B", False),
        ("17:15 - 18:45", "Welcome Reception and Lightning Demos", "Skyline Terrace", False),
    ]

    day2_sessions = [
        ("08:30 - 09:15", "Breakfast Roundtables by Industry Vertical", "Exhibition Hall C", False),
        ("09:15 - 10:15", "Deterministic Testing for Distributed Batch Pipelines — Owen Brooks", "Room 204A", False),
        ("10:30 - 11:30", "Columnar Storage Internals and Compression Tradeoffs — Mei-Ling Zhou", "Room 301", False),
        ("11:45 - 12:45", "Hands-On Workshop: Observability for Event-Driven Microservices", "Lab 105", False),
        ("12:45 - 13:45", "Lunch and Community Birds-of-a-Feather Tables", "Exhibition Hall C", False),
        ("13:45 - 14:45", "Disaster Recovery Drills Without Production Disruption — Samuel Osei", "Room 204B", False),
        ("15:00 - 16:00", "Case Study: Migrating Legacy ERP Reports to Real-Time Analytics", "Auditorium B", False),
        (
            "16:15 - 17:15",
            "Closing Keynote: Building Maintainable Engineering Organizations — Jordan Patel (Grand Ballroom)",
            None,
            True,
        ),
    ]

    venue_notes = [
        "Attendees must wear their conference badge at all times to enter session rooms, workshops, and dining areas.",
        "Complimentary high-speed Wi-Fi is available throughout the venue on network Summit2026-Guest using access code PacificData26.",
        "All rooms are wheelchair accessible; live captioning is provided in the Grand Ballroom and Auditorium B, and assistive listening receivers are available at the West Info Desk.",
        "Vegetarian, vegan, gluten-free, and halal meal options are labeled at every buffet station; pre-registered dietary meals can be picked up at Station 4.",
        "Breakout sessions and keynotes are recorded and will be posted to the attendee portal within five business days, except hands-on labs.",
        "Emergency exits are marked at the rear of every room, and first-aid personnel are stationed beside the Main Concourse security desk from 07:30 to 19:00.",
    ]

    builder.add_title("2026 Pacific Cloud & Data Engineering Summit Schedule")
    builder.add_paragraph(
        "October 14-15, 2026 | Seattle Convention Center, 705 Pike Street, Seattle, WA 98101. "
        "All session times are listed in Pacific Daylight Time (PDT).",
        space_after_pt=6,
    )

    def _build_day_table(
        sessions: list[tuple[str, str, str | None, bool]],
    ) -> tuple[list[list[str | None]], list[tuple[int, int, int, int]]]:
        rows: list[list[str | None]] = [["Time", "Session", "Room"]]
        merges: list[tuple[int, int, int, int]] = []
        for time_slot, session_title, room, is_keynote in sessions:
            row_idx = len(rows)
            if is_keynote:
                rows.append([time_slot, session_title, None])
                merges.append((row_idx, 1, 1, 2))
            else:
                rows.append([time_slot, session_title, room or ""])
        return rows, merges

    builder.add_heading("Day 1: Wednesday, October 14, 2026", 1)
    builder.add_paragraph(
        "Opening day focuses on platform architecture, data ingestion reliability, and "
        "document processing systems."
    )
    day1_rows, day1_merges = _build_day_table(day1_sessions)
    builder.add_table(
        day1_rows,
        col_widths=[1.25, 4.35, 1.40],
        header_rows=1,
        caption=None,
        merges=day1_merges,
        alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
        ],
        font_size_pt=9.5,
    )

    builder.add_heading("Day 2: Thursday, October 15, 2026", 1, page_break_before=True)
    builder.add_paragraph(
        "Day two covers pipeline verification, storage optimization, resilience drills, "
        "and engineering leadership."
    )
    day2_rows, day2_merges = _build_day_table(day2_sessions)
    builder.add_table(
        day2_rows,
        col_widths=[1.25, 4.35, 1.40],
        header_rows=1,
        caption=None,
        merges=day2_merges,
        alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
        ],
        font_size_pt=9.5,
    )

    builder.add_heading("Venue Notes", 1)
    for note in venue_notes:
        builder.add_numbered_item(note)

    builder.save(output_dir)


def build_inspection_report(output_dir: Path) -> None:
    builder = DocBuilder("inspection_report", font_name="Arial", body_size_pt=10.0)

    metadata = [
        ("Report ID", "EHS-2026-Q3-018"),
        ("Facility", "Alder Creek Distribution Center — Building B, Tacoma, WA"),
        ("Inspection Date", "September 22, 2026"),
        ("Lead Inspector", "Teresa Morales, CSP (Environmental Health & Safety)"),
    ]

    checklist_items = [
        ("Emergency exit doors unobstructed and illuminated signage functional", "Pass"),
        ("Portable fire extinguishers mounted, sealed, and within annual inspection date", "Pass"),
        ("Main electrical panels maintain 36-inch front clearance", "Fail"),
        ("Flammable liquids stored in self-closing UL-listed safety cabinets", "Pass"),
        ("Emergency eyewash and shower stations flushed and weekly log current", "Fail"),
        ("Forklift daily pre-shift inspection logs completed for active fleet", "Pass"),
        ("Loading dock wheel chocks and dock locks deployed during trailer loading", "Pass"),
        ("Pallet racking load-capacity placards visible on all storage bays", "Fail"),
        ("Personal protective equipment (high-vis vests, safety footwear) worn in yard", "Pass"),
        ("Spill containment kits stocked and positioned near battery charging bay", "Pass"),
        ("Compressed gas cylinders chained upright with valve caps installed", "Fail"),
        ("Rooftop ammonia refrigeration leak detectors calibrated", "N/A"),
    ]

    pass_count = sum(1 for _, status in checklist_items if status == "Pass")
    fail_count = sum(1 for _, status in checklist_items if status == "Fail")
    na_count = sum(1 for _, status in checklist_items if status == "N/A")

    findings = [
        (
            "Finding 1 — Blocked Electrical Panel Clearance (Aisle 4 East): Two shrink-wrapped "
            "pallets of corrugated packaging were staged 14 inches in front of 480V distribution "
            "panel EP-4B, violating the mandatory 36-inch unobstructed working clearance."
        ),
        (
            "Finding 2 — Overdue Eyewash Inspection Log (Battery Charging Bay): Station EW-02 "
            "delivered adequate water pressure during testing, but the weekly activation tag "
            "showed no entries since August 28, 2026, leaving three consecutive weeks undocumented."
        ),
        (
            "Finding 3 — Missing Pallet Rack Capacity Placards (Bays C-14 through C-18): Five "
            "selective racking uprights installed during the August layout expansion lacked "
            "manufacturer beam-level load placards specifying maximum pallet weight."
        ),
        (
            "Finding 4 — Unsecured Spare Propane Cylinders (Exterior Cage South): Two reserve "
            "forklift LPG cylinders were resting outside the locked storage rack without "
            "retaining straps, creating a tip-over hazard adjacent to the pedestrian walkway."
        ),
    ]

    corrective_actions = [
        (
            "Blocked clearance at panel EP-4B",
            "Relocate staged pallets, paint 36-inch yellow hatch floor zone, and brief shift leads.",
            "R. Henderson (Warehouse Mgr)",
            "Sep 25, 2026",
        ),
        (
            "Overdue eyewash log at EW-02",
            "Assign weekly flush checks to Monday preventive maintenance route with supervisor sign-off.",
            "L. Kowalski (Facilities Lead)",
            "Sep 29, 2026",
        ),
        (
            "Missing rack capacity placards (C-14 to C-18)",
            "Obtain engineering load ratings from rack vendor and bolt aluminum placards to end frames.",
            "D. Ramirez (Site Engineer)",
            "Oct 9, 2026",
        ),
        (
            "Unsecured LPG cylinders at south cage",
            "Transfer cylinders into locked cage, install replacement strap latches, and audit nightly.",
            "R. Henderson (Warehouse Mgr)",
            "Sep 24, 2026",
        ),
    ]

    builder.add_title("Quarterly Facility Safety Inspection Report")
    for label, value in metadata:
        builder.add_label_value(label, value, space_after_pt=2.0)

    builder.add_heading("Inspection Scope and Summary", 1)
    builder.add_paragraph(
        "A scheduled third-quarter workplace safety walk-through was conducted across "
        "receiving, bulk storage, battery charging, and exterior yard zones. Of the "
        f"{len(checklist_items)} checklist criteria evaluated, {pass_count} passed, "
        f"{fail_count} failed and require corrective action, and {na_count} was not "
        "applicable because Building B operates dry ambient storage without ammonia refrigeration."
    )

    builder.add_heading("Inspection Checklist", 1)
    checklist_rows: list[list[str | None]] = [["Item", "Pass", "Fail", "N/A"]]
    for desc, status in checklist_items:
        checklist_rows.append(
            [
                desc,
                CHECKED_GLYPH if status == "Pass" else UNCHECKED_GLYPH,
                CHECKED_GLYPH if status == "Fail" else UNCHECKED_GLYPH,
                CHECKED_GLYPH if status == "N/A" else UNCHECKED_GLYPH,
            ]
        )

    builder.add_table(
        checklist_rows,
        col_widths=[4.90, 0.70, 0.70, 0.70],
        header_rows=1,
        caption="Table 1: Facility Safety Inspection Checklist",
        alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
        font_size_pt=9.5,
        cell_margins=(55, 55, 85, 85),
    )

    builder.add_heading("Detailed Inspection Findings", 1, page_break_before=True)
    for finding_text in findings:
        builder.add_paragraph(finding_text, space_after_pt=6)

    builder.add_heading("Corrective Action Plan", 1)
    builder.add_paragraph(
        "Assigned owners must upload photographic verification to the EHS tracking log "
        "on or before the target due date listed below."
    )

    action_rows: list[list[str | None]] = [["Finding", "Action", "Owner", "Due"]]
    for finding_short, action_desc, owner, due_date in corrective_actions:
        action_rows.append([finding_short, action_desc, owner, due_date])

    builder.add_table(
        action_rows,
        col_widths=[1.75, 2.75, 1.55, 0.95],
        header_rows=1,
        caption="Table 2: Required Corrective Actions",
        alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
        ],
        header_fill="D9E2F3",
        font_size_pt=9.5,
    )

    builder.add_paragraph(
        "Follow-up verification walk-through is scheduled for October 13, 2026 to confirm "
        "closure of all four open items.",
        space_before_pt=4,
    )

    builder.save(output_dir)


def build_donor_acknowledgement(output_dir: Path) -> None:
    builder = DocBuilder(
        "donor_acknowledgement",
        font_name="Times New Roman",
        body_size_pt=11.0,
        margin_tb_in=0.75,
        margin_lr_in=0.85,
        accent_rgb=(0x1F, 0x3A, 0x5F),
    )

    org_lines = [
        "Cascade Valley Community Foundation",
        "410 Oakridge Avenue, Suite 210",
        "Eugene, OR 97401 | EIN: 93-4182756",
    ]
    donor_lines = [
        "Ms. Sofia Alvarez",
        "882 Willamette Heights Drive",
        "Eugene, OR 97405",
    ]

    gifts = [
        ("February 18, 2026", "Youth Literacy & Library Fund", Decimal("1500.00"), "CVCF-2026-0142"),
        ("June 9, 2026", "Emergency Housing Assistance Fund", Decimal("750.00"), "CVCF-2026-0519"),
        ("October 12, 2026", "Annual Community Impact Endowment", Decimal("2000.00"), "CVCF-2026-0884"),
    ]
    total_gifts = sum((g[2] for g in gifts), Decimal("0.00"))

    builder.add_multiline_block(
        org_lines,
        first_line_bold=True,
        first_line_size_pt=13.0,
        first_line_color_rgb=(0x1F, 0x3A, 0x5F),
        space_after_pt=14,
    )

    builder.add_paragraph("October 16, 2026", space_after_pt=10)
    builder.add_multiline_block(donor_lines, space_after_pt=14)

    builder.add_title("Charitable Gift Acknowledgement and Tax Receipt", space_before_pt=2)

    builder.add_paragraph("Dear Ms. Alvarez,", space_after_pt=8)
    builder.add_paragraph(
        "On behalf of the Board of Directors and staff of the Cascade Valley Community "
        "Foundation, thank you for your generous philanthropic support during the 2026 "
        f"calendar year. Your contributions totaling {format_currency(total_gifts)} "
        "directly expand after-school reading programs, stabilize families facing sudden "
        "housing insecurity, and strengthen our permanent community grantmaking endowment.",
        space_after_pt=8,
    )
    builder.add_paragraph(
        "The summary below documents each tax-deductible gift received from you to date "
        "in 2026. Please retain this acknowledgement for your federal and state income "
        "tax records.",
        space_after_pt=8,
    )

    gift_rows: list[list[str | None]] = [["Date", "Fund", "Amount", "Receipt No."]]
    for gift_date, fund_name, amount, receipt_no in gifts:
        gift_rows.append([gift_date, fund_name, format_currency(amount), receipt_no])
    gift_rows.append(["Total", "", format_currency(total_gifts), ""])

    builder.add_table(
        gift_rows,
        col_widths=[1.35, 2.85, 1.15, 1.45],
        header_rows=1,
        caption=None,
        alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.LEFT,
        ],
        bold_last_row=True,
        font_size_pt=10.0,
        cell_margins=(60, 60, 90, 90),
    )

    builder.add_paragraph(
        "Cascade Valley Community Foundation is a tax-exempt public charity under Section "
        "501(c)(3) of the Internal Revenue Code (Federal Tax ID 93-4182756). No goods or "
        "services were provided to you in whole or in part in exchange for these "
        "contributions, making the full amount eligible for charitable tax deduction as "
        "permitted by law.",
        space_after_pt=10,
    )

    builder.add_paragraph("With sincere appreciation,", space_after_pt=22)
    builder.add_paragraph("____________", space_after_pt=4)
    builder.add_multiline_block(
        [
            "Claire Bennett",
            "Director of Development",
            "Cascade Valley Community Foundation",
        ],
        space_after_pt=0,
    )

    builder.save(output_dir)


def build_sprint_review(output_dir: Path) -> None:
    builder = DocBuilder("sprint_review", font_name="Calibri", body_size_pt=10.0)

    completed_stories = [
        ("ENG-412: Implement OAuth2 token refresh retry middleware", 5, "A. Kapoor", "Done"),
        ("ENG-415: Add CSV export for monthly billing invoices", 3, "J. Morales", "Done"),
        ("ENG-418: Migrate webhook delivery queue to dead-letter topics", 8, "K. Lindholm", "Done"),
        ("ENG-421: Display invoice tax breakdown on customer portal", 5, "M. Okafor", "Done"),
        ("ENG-424: Enforce rate limits on public lookup endpoints", 3, "S. Chen", "Done"),
        ("ENG-427: Fix timezone offset bug in scheduled digest emails", 2, "J. Morales", "Done"),
        ("ENG-430: Build role-based audit log search filters", 5, "A. Kapoor", "Done"),
        ("ENG-433: Upgrade PostgreSQL read replica connection pooler", 8, "K. Lindholm", "Done"),
        ("ENG-436: Add automated accessibility checks to CI pipeline", 3, "M. Okafor", "Done"),
        ("ENG-439: Trim idle container image layers for faster deploys", 2, "S. Chen", "Done"),
        ("ENG-441: Support partial refunds in payment reconciliation job", 5, "A. Kapoor", "Done"),
        ("ENG-444: Document webhook signature verification for partners", 3, "M. Okafor", "Done"),
    ]
    sprint24_completed = sum(story[1] for story in completed_stories)
    sprint24_committed = 54
    completion_pct = (sprint24_completed / sprint24_committed) * 100.0

    velocity_history = [
        ("Sprint 20", 48, 44),
        ("Sprint 21", 50, 48),
        ("Sprint 22", 52, 49),
        ("Sprint 23", 50, 50),
        ("Sprint 24", sprint24_committed, sprint24_completed),
    ]
    avg_completed = sum(item[2] for item in velocity_history) / len(velocity_history)

    went_well = [
        (
            "Pull request turnaround time dropped below four hours across the team.",
            [
                "Morning review triage prevented medium-sized PRs from sitting overnight.",
                "Automated lint and accessibility checks caught formatting issues before human review.",
            ],
        ),
        (
            "Zero production incidents occurred following the webhook queue migration.",
            [
                "Shadow traffic replay validated message ordering across 120,000 test events.",
                "Incremental percentage rollouts allowed immediate latency verification.",
            ],
        ),
    ]

    improvements = [
        (
            "Staging database seed data diverged from recent billing schema updates.",
            [
                "Refresh synthetic billing fixtures automatically after each migration merges.",
                "Assign a rotating weekly owner to verify staging smoke test health.",
            ],
        ),
        (
            "Partner API documentation was finalized only on the last afternoon of the sprint.",
            [
                "Include a draft docs checklist item in story acceptance criteria before QA sign-off.",
                "Schedule a brief product-engineering doc walkthrough on Day 7 of each sprint.",
            ],
        ),
    ]

    builder.add_title("Sprint 24 Review and Engineering Retrospective")
    builder.add_paragraph(
        "Core Platform Squad | Sprint Dates: September 28 - October 9, 2026 | "
        "Scrum Master: Priya Subramanian",
        color_rgb=(0x4B, 0x55, 0x63),
        space_after_pt=6,
    )

    builder.add_heading("Sprint Overview", 1)
    builder.add_paragraph(
        f"The Core Platform Squad completed {len(completed_stories)} user stories "
        f"totaling {sprint24_completed} story points out of {sprint24_committed} "
        f"committed points ({completion_pct:.1f}% completion). One 2-point stretch "
        "ticket for legacy log archival was deferred to Sprint 25 so the team could "
        "complete end-to-end load testing on the upgraded read replica pool."
    )

    builder.add_heading("Completed User Stories", 1)
    builder.add_heading("Sprint 24 Delivery Breakdown", 2)
    builder.add_paragraph(
        "All twelve delivered stories passed QA verification, automated regression "
        "suites, and product owner acceptance prior to the October 9 release window."
    )

    story_rows: list[list[str | None]] = [["Story", "Points", "Owner", "Status"]]
    for title, pts, owner, status in completed_stories:
        story_rows.append([title, str(pts), owner, status])

    builder.add_table(
        story_rows,
        col_widths=[4.35, 0.70, 1.15, 0.80],
        header_rows=1,
        caption="Table 1: Sprint 24 Completed Stories",
        alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
        font_size_pt=9.2,
        cell_margins=(50, 50, 85, 85),
    )

    builder.add_heading("Team Velocity Trend", 1, page_break_before=True)
    builder.add_paragraph(
        "Five-sprint throughput remains steady with a trailing average of "
        f"{avg_completed:.1f} completed points per sprint, supporting a planned "
        "Sprint 25 commitment ceiling of 50 to 52 points."
    )

    velocity_rows: list[list[str | None]] = [
        ["Sprint"] + [item[0] for item in velocity_history],
        ["Committed"] + [str(item[1]) for item in velocity_history],
        ["Completed"] + [str(item[2]) for item in velocity_history],
    ]
    builder.add_table(
        velocity_rows,
        col_widths=[1.50, 1.10, 1.10, 1.10, 1.10, 1.10],
        header_rows=1,
        caption="Table 2: Five-Sprint Velocity Comparison",
        alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
        font_size_pt=9.5,
    )

    builder.add_heading("Sprint Retrospective", 1)
    builder.add_heading("What Went Well", 2)
    for parent_note, sub_notes in went_well:
        builder.add_bullet(parent_note, level=1)
        for sub_note in sub_notes:
            builder.add_bullet(sub_note, level=2)

    builder.add_heading("Areas for Improvement", 2)
    for parent_note, sub_notes in improvements:
        builder.add_bullet(parent_note, level=1)
        for sub_note in sub_notes:
            builder.add_bullet(sub_note, level=2)

    builder.save(output_dir)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_r.py OUTPUT_DIR\n")
        return 2

    output_dir = Path(argv[1])
    output_dir.mkdir(parents=True, exist_ok=True)

    build_insurance_quote(output_dir)
    build_conference_schedule(output_dir)
    build_inspection_report(output_dir)
    build_donor_acknowledgement(output_dir)
    build_sprint_review(output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
