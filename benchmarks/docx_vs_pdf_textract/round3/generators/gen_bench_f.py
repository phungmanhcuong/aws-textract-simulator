#!/usr/bin/env python3
"""Generate deterministic benchmark PDFs and exact ground-truth JSON files."""

from dataclasses import dataclass, field
import io
import json
import os
from pathlib import Path
import sys
from typing import Any, List, Optional, Sequence, Tuple, Union
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    Flowable,
    HRFlowable,
    KeepTogether,
    ListFlowable,
    ListItem,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

PAGE_SIZE = letter
MARGIN_LEFT = 54.0
MARGIN_RIGHT = 54.0
MARGIN_TOP = 54.0
MARGIN_BOTTOM = 60.0
USABLE_WIDTH = PAGE_SIZE[0] - MARGIN_LEFT - MARGIN_RIGHT  # 504.0 pt


@dataclass(frozen=True)
class CheckboxSpec:
    checked: bool
    kind: str = "drawn"
    in_table: bool = True


CellValue = Union[str, CheckboxSpec, None]


@dataclass
class TableSpec:
    rows: List[List[CellValue]]
    header_rows: int
    col_widths: List[float]
    alignments: List[str]
    merges: List[Tuple[int, int, int, int]] = field(default_factory=list)
    caption: Optional[str] = None
    grid: bool = True
    repeat_rows: int = 0
    bold_last_row: bool = False
    bold_col0: bool = False
    compact: bool = False
    cell_alignments: dict = field(default_factory=dict)


@dataclass
class DocSpec:
    name: str
    blocks: List[dict]
    with_footer: bool = False
    pagesize: Tuple[float, float] = PAGE_SIZE


class DrawnCheckbox(Flowable):
    """Vector square checkbox drawn as a Flowable; checked state has a cross."""

    def __init__(self, checked: bool = False, size: float = 10.0):
        super().__init__()
        self.checked = bool(checked)
        self.size = float(size)
        self.width = self.size
        self.height = self.size

    def draw(self) -> None:
        c = self.canv
        c.saveState()
        c.setStrokeColor(colors.black)
        c.setFillColor(colors.white)
        c.setLineWidth(0.9)
        c.rect(0.0, 0.0, self.size, self.size, stroke=1, fill=1)
        if self.checked:
            pad = 2.0
            c.setLineWidth(1.1)
            c.line(pad, pad, self.size - pad, self.size - pad)
            c.line(pad, self.size - pad, self.size - pad, pad)
        c.restoreState()


def build_styles() -> dict:
    return {
        "company_name": ParagraphStyle(
            "CompanyName",
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=13.0,
            textColor=colors.HexColor("#1F2937"),
            spaceAfter=1,
        ),
        "company_meta": ParagraphStyle(
            "CompanyMeta",
            fontName="Helvetica",
            fontSize=8.5,
            leading=11.5,
            textColor=colors.HexColor("#4B5563"),
            spaceAfter=1,
        ),
        "title": ParagraphStyle(
            "DocTitle",
            fontName="Helvetica-Bold",
            fontSize=16.0,
            leading=20.0,
            textColor=colors.HexColor("#111827"),
            spaceBefore=2,
            spaceAfter=10,
            keepWithNext=True,
        ),
        "h1": ParagraphStyle(
            "Heading1Custom",
            fontName="Helvetica-Bold",
            fontSize=12.0,
            leading=15.5,
            textColor=colors.HexColor("#111827"),
            spaceBefore=10,
            spaceAfter=5,
            keepWithNext=True,
        ),
        "h2": ParagraphStyle(
            "Heading2Custom",
            fontName="Helvetica-Bold",
            fontSize=10.5,
            leading=13.5,
            textColor=colors.HexColor("#1F2937"),
            spaceBefore=8,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "body": ParagraphStyle(
            "BodyCustom",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13.5,
            textColor=colors.HexColor("#111827"),
            spaceAfter=6,
        ),
        "kv": ParagraphStyle(
            "KVCustom",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13.0,
            textColor=colors.HexColor("#111827"),
            spaceAfter=3,
        ),
        "list_item": ParagraphStyle(
            "ListItemCustom",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13.0,
            textColor=colors.HexColor("#111827"),
            spaceAfter=4,
        ),
        "caption": ParagraphStyle(
            "TableCaption",
            fontName="Helvetica-BoldOblique",
            fontSize=9.5,
            leading=12.5,
            textColor=colors.HexColor("#1F2937"),
            spaceBefore=4,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "signature": ParagraphStyle(
            "SignatureLine",
            fontName="Helvetica",
            fontSize=10.0,
            leading=14.0,
            textColor=colors.HexColor("#111827"),
            spaceBefore=10,
            spaceAfter=4,
        ),
        "cell_L": ParagraphStyle(
            "CellLeft",
            fontName="Helvetica",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_LEFT,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_R": ParagraphStyle(
            "CellRight",
            fontName="Helvetica",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_RIGHT,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_C": ParagraphStyle(
            "CellCenter",
            fontName="Helvetica",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_bold_L": ParagraphStyle(
            "CellBoldLeft",
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_LEFT,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_bold_R": ParagraphStyle(
            "CellBoldRight",
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_RIGHT,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_bold_C": ParagraphStyle(
            "CellBoldCenter",
            fontName="Helvetica-Bold",
            fontSize=9.0,
            leading=11.5,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_compact_L": ParagraphStyle(
            "CellCompactLeft",
            fontName="Helvetica",
            fontSize=8.5,
            leading=10.5,
            alignment=TA_LEFT,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_compact_R": ParagraphStyle(
            "CellCompactRight",
            fontName="Helvetica",
            fontSize=8.5,
            leading=10.5,
            alignment=TA_RIGHT,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_compact_C": ParagraphStyle(
            "CellCompactCenter",
            fontName="Helvetica",
            fontSize=8.5,
            leading=10.5,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_compact_bold_L": ParagraphStyle(
            "CellCompactBoldLeft",
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=10.5,
            alignment=TA_LEFT,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_compact_bold_R": ParagraphStyle(
            "CellCompactBoldRight",
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=10.5,
            alignment=TA_RIGHT,
            textColor=colors.HexColor("#111827"),
        ),
        "cell_compact_bold_C": ParagraphStyle(
            "CellCompactBoldCenter",
            fontName="Helvetica-Bold",
            fontSize=8.5,
            leading=10.5,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#111827"),
        ),
    }


def fmt_cents(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    abs_cents = abs(cents)
    return f"{sign}${abs_cents // 100:,}.{abs_cents % 100:02d}"


def fmt_dollars(amount: int, signed: bool = False) -> str:
    if signed:
        if amount > 0:
            return f"+${amount:,}"
        if amount < 0:
            return f"-${abs(amount):,}"
        return "$0"
    if amount < 0:
        return f"-${abs(amount):,}"
    return f"${amount:,}"


def normalize_cell_text(text: str) -> str:
    return " ".join(text.splitlines()).strip()


def compute_covered_cells(
    num_rows: int, num_cols: int, merges: Sequence[Tuple[int, int, int, int]]
) -> set:
    covered = set()
    for r0, c0, rs, cs in merges:
        if rs < 1 or cs < 1:
            raise ValueError(f"Invalid span dimensions: {(r0, c0, rs, cs)}")
        if r0 < 0 or c0 < 0 or r0 + rs > num_rows or c0 + cs > num_cols:
            raise ValueError(f"Span out of bounds: {(r0, c0, rs, cs)}")
        for r in range(r0, r0 + rs):
            for c in range(c0, c0 + cs):
                if (r, c) != (r0, c0):
                    if (r, c) in covered:
                        raise ValueError(f"Overlapping span at {(r, c)}")
                    covered.add((r, c))
    return covered


def extract_truth(spec: DocSpec) -> dict:
    headings: List[dict] = []
    list_items: List[dict] = []
    tables: List[dict] = []
    checkboxes: List[dict] = []

    def walk(blocks: Sequence[dict]) -> None:
        for blk in blocks:
            kind = blk["kind"]
            if kind == "group":
                walk(blk["blocks"])
            elif kind == "heading":
                headings.append({"text": blk["text"], "level": int(blk["level"])})
            elif kind == "list":
                ordered = bool(blk["ordered"])
                for idx, item_text in enumerate(blk["items"], start=1):
                    label = f"{idx}." if ordered else None
                    list_items.append({"text": item_text, "label": label})
            elif kind == "table":
                tspec: TableSpec = blk["spec"]
                num_rows = len(tspec.rows)
                num_cols = len(tspec.rows[0]) if num_rows else 0
                covered = compute_covered_cells(num_rows, num_cols, tspec.merges)
                cells_grid: List[List[Optional[str]]] = []
                for r, row in enumerate(tspec.rows):
                    if len(row) != num_cols:
                        raise ValueError("Inconsistent row width in TableSpec")
                    out_row: List[Optional[str]] = []
                    for c, val in enumerate(row):
                        if (r, c) in covered:
                            if val not in (None, ""):
                                raise ValueError(
                                    f"Non-empty value in covered cell ({r}, {c})"
                                )
                            out_row.append(None)
                        elif isinstance(val, CheckboxSpec):
                            out_row.append("")
                            checkboxes.append(
                                {
                                    "checked": bool(val.checked),
                                    "in_table": True,
                                    "kind": val.kind,
                                }
                            )
                        elif val is None:
                            out_row.append("")
                        else:
                            out_row.append(normalize_cell_text(str(val)))
                    cells_grid.append(out_row)

                tables.append(
                    {
                        "caption": tspec.caption,
                        "header_rows": int(tspec.header_rows),
                        "cells": cells_grid,
                        "merges": [[r, c, rs, cs] for (r, c, rs, cs) in tspec.merges],
                    }
                )

    walk(spec.blocks)
    return {
        "document": f"{spec.name}.pdf",
        "headings": headings,
        "list_items": list_items,
        "tables": tables,
        "checkboxes": checkboxes,
    }


def build_table_flowable(tspec: TableSpec, styles: dict) -> Table:
    num_rows = len(tspec.rows)
    num_cols = len(tspec.rows[0]) if num_rows else 0
    covered = compute_covered_cells(num_rows, num_cols, tspec.merges)
    checkbox_size = 9.5 if tspec.compact else 10.5

    data: List[List[Any]] = []
    checkbox_coords: List[Tuple[int, int]] = []
    for r, row in enumerate(tspec.rows):
        is_header = r < tspec.header_rows
        is_last_bold = tspec.bold_last_row and (r == num_rows - 1)
        rendered_row: List[Any] = []
        for c, val in enumerate(row):
            if (r, c) in covered:
                rendered_row.append("")
            elif isinstance(val, CheckboxSpec):
                rendered_row.append(
                    DrawnCheckbox(checked=val.checked, size=checkbox_size)
                )
                checkbox_coords.append((c, r))
            elif val is None or val == "":
                rendered_row.append("")
            else:
                text = normalize_cell_text(str(val))
                align = tspec.cell_alignments.get((r, c), tspec.alignments[c])
                bold = is_header or is_last_bold or (tspec.bold_col0 and c == 0)
                prefix = "cell_compact" if tspec.compact else "cell"
                style_key = f"{prefix}_bold_{align}" if bold else f"{prefix}_{align}"
                rendered_row.append(Paragraph(xml_escape(text), styles[style_key]))
        data.append(rendered_row)

    pad_v = 2.5 if tspec.compact else 4.5
    pad_h = 5.0 if tspec.grid else 4.0
    style_cmds: List[Tuple[Any, ...]] = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
        ("LEFTPADDING", (0, 0), (-1, -1), pad_h),
        ("RIGHTPADDING", (0, 0), (-1, -1), pad_h),
    ]

    if not tspec.grid:
        style_cmds.append(("LEFTPADDING", (0, 0), (0, -1), 0))
        style_cmds.append(("RIGHTPADDING", (-1, 0), (-1, -1), 0))

    if tspec.grid:
        style_cmds.append(("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#7B8794")))
        style_cmds.append(("BOX", (0, 0), (-1, -1), 0.9, colors.HexColor("#334155")))
        if tspec.header_rows > 0:
            style_cmds.append(
                (
                    "BACKGROUND",
                    (0, 0),
                    (-1, tspec.header_rows - 1),
                    colors.HexColor("#E8EEF5"),
                )
            )
        if tspec.bold_last_row and num_rows > tspec.header_rows:
            style_cmds.append(
                (
                    "BACKGROUND",
                    (0, num_rows - 1),
                    (-1, num_rows - 1),
                    colors.HexColor("#F3F6FA"),
                )
            )

    for r0, c0, rs, cs in tspec.merges:
        style_cmds.append(("SPAN", (c0, r0), (c0 + cs - 1, r0 + rs - 1)))

    for col_idx, row_idx in checkbox_coords:
        style_cmds.append(("ALIGN", (col_idx, row_idx), (col_idx, row_idx), "CENTER"))

    tbl = Table(data, colWidths=tspec.col_widths, repeatRows=tspec.repeat_rows)
    tbl.setStyle(TableStyle(style_cmds))
    tbl.hAlign = "LEFT"
    return tbl


def build_story(spec: DocSpec, styles: dict) -> List[Flowable]:
    def render_blocks(blocks: Sequence[dict]) -> List[Flowable]:
        out: List[Flowable] = []
        for blk in blocks:
            kind = blk["kind"]
            if kind == "group":
                out.append(KeepTogether(render_blocks(blk["blocks"])))
            elif kind == "company_header":
                out.append(
                    Paragraph(xml_escape(blk["name"]), styles["company_name"])
                )
                out.append(
                    Paragraph(xml_escape(blk["address"]), styles["company_meta"])
                )
                out.append(
                    Paragraph(xml_escape(blk["contact"]), styles["company_meta"])
                )
                out.append(
                    HRFlowable(
                        width="100%",
                        thickness=0.8,
                        color=colors.HexColor("#CBD5E1"),
                        spaceBefore=4,
                        spaceAfter=8,
                    )
                )
            elif kind == "heading":
                level = int(blk["level"])
                style_key = "title" if level == 0 else ("h1" if level == 1 else "h2")
                out.append(Paragraph(xml_escape(blk["text"]), styles[style_key]))
            elif kind == "paragraph":
                out.append(Paragraph(xml_escape(blk["text"]), styles["body"]))
            elif kind == "kv_paragraph":
                markup = (
                    f"<b>{xml_escape(blk['label'])}:</b> {xml_escape(blk['value'])}"
                )
                out.append(Paragraph(markup, styles["kv"]))
            elif kind == "prefixed_paragraph":
                markup = (
                    f"<b>{xml_escape(blk['prefix'])}:</b> {xml_escape(blk['text'])}"
                )
                out.append(Paragraph(markup, styles["body"]))
            elif kind == "signature":
                markup = xml_escape(blk["text"]).replace("   ", "   ")
                out.append(Paragraph(markup, styles["signature"]))
            elif kind == "list":
                items_flow = [
                    ListItem(Paragraph(xml_escape(txt), styles["list_item"]))
                    for txt in blk["items"]
                ]
                if blk["ordered"]:
                    out.append(
                        ListFlowable(
                            items_flow,
                            bulletType="1",
                            start=1,
                            bulletFormat="%s.",
                            bulletFontName="Helvetica",
                            bulletFontSize=9.5,
                            leftIndent=24,
                            bulletDedent="auto",
                            spaceBefore=3,
                            spaceAfter=8,
                        )
                    )
                else:
                    out.append(
                        ListFlowable(
                            items_flow,
                            bulletType="bullet",
                            start="bulletchar",
                            bulletFontName="Helvetica",
                            bulletFontSize=9.5,
                            leftIndent=20,
                            bulletDedent="auto",
                            spaceBefore=3,
                            spaceAfter=8,
                        )
                    )
            elif kind == "table":
                tspec: TableSpec = blk["spec"]
                if tspec.caption is not None:
                    out.append(
                        Paragraph(xml_escape(tspec.caption), styles["caption"])
                    )
                out.append(build_table_flowable(tspec, styles))
                out.append(Spacer(1, 8))
            elif kind == "spacer":
                out.append(Spacer(1, float(blk["height"])))
            else:
                raise ValueError(f"Unknown block kind: {kind}")
        return out

    return render_blocks(spec.blocks)


def render_document(spec: DocSpec, output_dir: Path, styles: dict) -> None:
    pdf_path = output_dir / f"{spec.name}.pdf"
    truth_path = output_dir / f"{spec.name}.truth.json"

    truth = extract_truth(spec)

    if spec.with_footer:
        probe_buf = io.BytesIO()
        probe_doc = SimpleDocTemplate(
            probe_buf,
            pagesize=spec.pagesize,
            leftMargin=MARGIN_LEFT,
            rightMargin=MARGIN_RIGHT,
            topMargin=MARGIN_TOP,
            bottomMargin=MARGIN_BOTTOM,
            invariant=1,
        )
        probe_doc.build(build_story(spec, styles))
        total_pages = probe_doc.page

        def draw_footer(canv, doc_obj) -> None:
            canv.saveState()
            canv.setFont("Helvetica", 8.5)
            canv.setFillColor(colors.HexColor("#4B5563"))
            page_w, _ = spec.pagesize
            canv.drawCentredString(
                page_w / 2.0, 28.0, f"Page {doc_obj.page} of {total_pages}"
            )
            canv.restoreState()

        doc = SimpleDocTemplate(
            str(pdf_path),
            pagesize=spec.pagesize,
            leftMargin=MARGIN_LEFT,
            rightMargin=MARGIN_RIGHT,
            topMargin=MARGIN_TOP,
            bottomMargin=MARGIN_BOTTOM,
            invariant=1,
        )
        doc.build(
            build_story(spec, styles),
            onFirstPage=draw_footer,
            onLaterPages=draw_footer,
        )
    else:
        doc = SimpleDocTemplate(
            str(pdf_path),
            pagesize=spec.pagesize,
            leftMargin=MARGIN_LEFT,
            rightMargin=MARGIN_RIGHT,
            topMargin=MARGIN_TOP,
            bottomMargin=MARGIN_BOTTOM,
            invariant=1,
        )
        doc.build(build_story(spec, styles))

    with open(truth_path, "w", encoding="utf-8") as fh:
        json.dump(truth, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


# ---------------------------------------------------------------------------
# Document 1: utility_bill.pdf
# ---------------------------------------------------------------------------
def make_utility_bill() -> DocSpec:
    intervals = [
        ("Oct 01 - Oct 03", 90, 14),
        ("Oct 04 - Oct 06", 85, 14),
        ("Oct 07 - Oct 09", 95, 14),
        ("Oct 10 - Oct 12", 110, 16),
        ("Oct 13 - Oct 15", 105, 16),
        ("Oct 16 - Oct 18", 100, 16),
        ("Oct 19 - Oct 21", 95, 14),
        ("Oct 22 - Oct 24", 115, 16),
        ("Oct 25 - Oct 27", 105, 16),
        ("Oct 28 - Oct 30", 100, 14),
    ]

    meter_pos = 48210
    usage_rows: List[List[CellValue]] = [
        ["Period", "Meter start", "Meter end", "kWh", "Rate", "Amount"]
    ]
    total_kwh = 0
    energy_charge_cents = 0
    for period, kwh, rate_cents in intervals:
        m_start = meter_pos
        m_end = meter_pos + kwh
        meter_pos = m_end
        amt_cents = kwh * rate_cents
        total_kwh += kwh
        energy_charge_cents += amt_cents
        usage_rows.append(
            [
                period,
                f"{m_start:,}",
                f"{m_end:,}",
                f"{kwh:,}",
                fmt_cents(rate_cents),
                fmt_cents(amt_cents),
            ]
        )

    assert total_kwh == 1000
    assert energy_charge_cents == 15070

    basic_service_cents = 1850
    distribution_rate_cents = 4
    distribution_cents = total_kwh * distribution_rate_cents
    transmission_rate_cents = 2
    transmission_cents = total_kwh * transmission_rate_cents
    clean_energy_rider_cents = 680

    pretax_cents = (
        energy_charge_cents
        + basic_service_cents
        + distribution_cents
        + transmission_cents
        + clean_energy_rider_cents
    )
    assert pretax_cents == 23600
    assert (pretax_cents * 5) % 100 == 0
    tax_cents = (pretax_cents * 5) // 100
    total_due_cents = pretax_cents + tax_cents
    assert total_due_cents == 24780

    account_summary_rows: List[List[CellValue]] = [
        ["Account Number", "8421-9034-12"],
        ["Account Holder", "Northwind Bakery and Roasters LLC"],
        ["Service Address", "2140 NW Flanders Street, Portland, OR 97210"],
        ["Meter Identifier", "CMP-774029 (Commercial Smart Meter)"],
        ["Billing Cycle", "October 1, 2025 to October 30, 2025 (30 days)"],
        ["Total Electricity Used", f"{total_kwh:,} kWh"],
        ["Statement Date", "November 3, 2025"],
        ["Payment Due Date", "November 24, 2025"],
        ["Total Amount Due", fmt_cents(total_due_cents)],
    ]

    charges_rows: List[List[CellValue]] = [
        ["Charge Description", "Rate Basis", "Quantity", "Amount"],
        [
            "Energy Supply Charge",
            "Interval Tiered Rate",
            f"{total_kwh:,} kWh",
            fmt_cents(energy_charge_cents),
        ],
        [
            "Basic Service and Metering Charge",
            "Flat Monthly",
            "1 month",
            fmt_cents(basic_service_cents),
        ],
        [
            "Distribution Delivery Charge",
            f"{fmt_cents(distribution_rate_cents)} / kWh",
            f"{total_kwh:,} kWh",
            fmt_cents(distribution_cents),
        ],
        [
            "Transmission System Fee",
            f"{fmt_cents(transmission_rate_cents)} / kWh",
            f"{total_kwh:,} kWh",
            fmt_cents(transmission_cents),
        ],
        [
            "Clean Energy Program Rider",
            "Flat Monthly",
            "1 month",
            fmt_cents(clean_energy_rider_cents),
        ],
        [
            "Municipal Utility Tax (5%)",
            "5.0% of Pre-Tax Charges",
            fmt_cents(pretax_cents),
            fmt_cents(tax_cents),
        ],
        ["Total amount due", None, None, fmt_cents(total_due_cents)],
    ]
    total_row_idx = len(charges_rows) - 1

    blocks = [
        {
            "kind": "company_header",
            "name": "Cascade Metro Power and Light",
            "address": "450 Harborview Boulevard, Suite 300, Portland, OR 97204",
            "contact": "Customer Service: (503) 555-0148 | Billing Inquiries: billing@cascademetropower.example",
        },
        {"kind": "heading", "level": 0, "text": "Monthly Electric Utility Statement"},
        {"kind": "heading", "level": 1, "text": "Account Summary"},
        {
            "kind": "table",
            "spec": TableSpec(
                rows=account_summary_rows,
                header_rows=0,
                col_widths=[170.0, 334.0],
                alignments=["L", "L"],
                grid=False,
                bold_col0=True,
            ),
        },
        {"kind": "heading", "level": 1, "text": "Electricity Usage Details"},
        {
            "kind": "paragraph",
            "text": (
                "Interval consumption below reflects verified three-day automated readings from "
                "meter CMP-774029 under Commercial General Service Schedule 24."
            ),
        },
        {
            "kind": "table",
            "spec": TableSpec(
                rows=usage_rows,
                header_rows=1,
                col_widths=[108.0, 82.0, 82.0, 68.0, 74.0, 90.0],
                alignments=["L", "R", "R", "R", "R", "R"],
                grid=True,
                repeat_rows=1,
            ),
        },
        {
            "kind": "paragraph",
            "text": (
                f"Cumulative meter advancement from 48,210 to 49,210 confirms total metered delivery "
                f"of {total_kwh:,} kWh across the 30-day cycle, generating {fmt_cents(energy_charge_cents)} "
                f"in direct energy supply charges."
            ),
        },
        {
            "kind": "group",
            "blocks": [
                {"kind": "heading", "level": 1, "text": "Current Charges"},
                {
                    "kind": "paragraph",
                    "text": (
                        "The itemized charges below combine interval energy supply, regulated "
                        "delivery fees, monthly metering charges, and municipal utility tax."
                    ),
                },
                {
                    "kind": "table",
                    "spec": TableSpec(
                        rows=charges_rows,
                        header_rows=1,
                        col_widths=[206.0, 118.0, 90.0, 90.0],
                        alignments=["L", "L", "R", "R"],
                        merges=[(total_row_idx, 0, 1, 3)],
                        grid=True,
                        bold_last_row=True,
                        cell_alignments={(total_row_idx, 0): "R"},
                    ),
                },
            ],
        },
        {"kind": "heading", "level": 1, "text": "Important Billing Notice"},
        {
            "kind": "paragraph",
            "text": (
                f"Please remit {fmt_cents(total_due_cents)} on or before November 24, 2025 to avoid a "
                "1.5% monthly late payment assessment. Payments may be submitted by ACH bank transfer, "
                "commercial billing portal, or check payable to Cascade Metro Power and Light with "
                "account number 8421-9034-12 noted on the remittance line."
            ),
        },
        {
            "kind": "paragraph",
            "text": (
                "If you notice an unexpected change in usage or need to report a meter outage, "
                "contact Commercial Support at (503) 555-0148 Monday through Friday between 7:00 AM "
                "and 6:00 PM Pacific Time."
            ),
        },
    ]

    return DocSpec(name="utility_bill", blocks=blocks, with_footer=True)


# ---------------------------------------------------------------------------
# Document 2: warranty_registration.pdf
# ---------------------------------------------------------------------------
def make_warranty_registration() -> DocSpec:
    customer_fields = [
        ("Customer Name", "Margaret H. Caldwell"),
        ("Organization", "Caldwell Precision Instruments LLC"),
        ("Street Address", "1180 Oakridge Parkway, Suite 210"),
        ("City, State, ZIP", "Columbus, OH 43215"),
        ("Email Address", "m.caldwell@caldwellprecision.example"),
        ("Telephone", "(614) 555-0192"),
        ("Registration Date", "November 14, 2025"),
    ]

    products = [
        ("CP-420", "Dry-Well Temperature Calibrator", "SN-2025-88412", "2025-11-04", 145000),
        ("DM-910", "True-RMS Benchtop Multimeter", "SN-2025-88459", "2025-11-04", 68000),
        ("PS-305", "Triple-Output DC Power Supply", "SN-2025-88503", "2025-11-08", 52000),
        ("TK-100", "Insulated Thermocouple Probe Kit", "SN-2025-88547", "2025-11-08", 19500),
    ]
    total_purchase_cents = sum(p[4] for p in products)
    assert total_purchase_cents == 284500

    product_rows: List[List[CellValue]] = [
        ["Model", "Product Description", "Serial Number", "Purchase Date", "Purchase Price"]
    ]
    for model, desc, serial, pdate, price_cents in products:
        product_rows.append([model, desc, serial, pdate, fmt_cents(price_cents)])

    referral_channels = [
        ("Authorized distributor or dealer", False),
        ("Manufacturer website", True),
        ("Colleague or industry referral", False),
        ("Online search engine", False),
        ("Trade show or technical seminar", False),
        ("Print catalog or trade journal", False),
    ]
    assert sum(1 for _, is_checked in referral_channels if is_checked) == 1

    referral_rows: List[List[CellValue]] = [["Selected", "Referral Channel"]]
    for channel_label, is_checked in referral_channels:
        referral_rows.append([CheckboxSpec(checked=is_checked, kind="drawn"), channel_label])

    blocks: List[dict] = [
        {"kind": "heading", "level": 0, "text": "Product Warranty Registration Form"},
        {"kind": "heading", "level": 1, "text": "Customer Information"},
    ]
    for label, value in customer_fields:
        blocks.append({"kind": "kv_paragraph", "label": label, "value": value})

    blocks.extend(
        [
            {"kind": "spacer", "height": 4},
            {"kind": "heading", "level": 1, "text": "Registered Products"},
            {
                "kind": "table",
                "spec": TableSpec(
                    rows=product_rows,
                    header_rows=1,
                    col_widths=[64.0, 184.0, 96.0, 80.0, 80.0],
                    alignments=["L", "L", "L", "C", "R"],
                    grid=True,
                ),
            },
            {"kind": "heading", "level": 1, "text": "How Did You Hear About Us"},
            {
                "kind": "table",
                "spec": TableSpec(
                    rows=referral_rows,
                    header_rows=1,
                    col_widths=[74.0, 430.0],
                    alignments=["C", "L"],
                    grid=True,
                ),
            },
            {"kind": "heading", "level": 1, "text": "Customer Declaration"},
            {
                "kind": "paragraph",
                "text": (
                    f"I hereby certify that the {len(products)} instruments listed above with a "
                    f"combined purchase value of {fmt_cents(total_purchase_cents)} were acquired new "
                    "from an authorized commercial distributor and that all registration details "
                    "submitted on this form are complete and accurate. Standard two-year limited "
                    "hardware warranty coverage takes effect on the original purchase date."
                ),
            },
            {"kind": "signature", "text": "Signature: ________   Date: ________"},
        ]
    )

    return DocSpec(name="warranty_registration", blocks=blocks, with_footer=False)


# ---------------------------------------------------------------------------
# Document 3: training_attendance.pdf
# ---------------------------------------------------------------------------
def make_training_attendance() -> DocSpec:
    roster = [
        ("Daniel Alvarez", "Engineering", True, 94),
        ("Hannah Brooks", "Finance", True, 88),
        ("Marcus Chen", "Engineering", True, 96),
        ("Priya Deshmukh", "Operations", True, 91),
        ("Owen Gallagher", "Sales", False, None),
        ("Rachel Holloway", "Human Resources", True, 85),
        ("Victor Ivanov", "Engineering", True, 92),
        ("Natalie Jacobs", "Legal", True, 98),
        ("Kevin Kim", "Operations", True, 84),
        ("Lauren Lindqvist", "Finance", True, 90),
        ("Samuel Mensah", "Sales", True, 82),
        ("Claire Morales", "Engineering", False, None),
        ("Ethan Nakamura", "Engineering", True, 95),
        ("Sophia Okafor", "Human Resources", True, 89),
        ("Benjamin Parker", "Operations", True, 87),
        ("Grace Patel", "Finance", True, 93),
        ("Trevor Quinn", "Sales", True, 81),
        ("Melissa Ramirez", "Legal", True, 97),
        ("Derek Sanders", "Engineering", True, 90),
        ("Audrey Sato", "Operations", False, None),
        ("Caleb Simmons", "Sales", True, 86),
        ("Fiona Stewart", "Finance", True, 92),
        ("Julian Torres", "Engineering", True, 94),
        ("Nora Vance", "Human Resources", True, 88),
        ("Gregory Wallace", "Operations", True, 83),
        ("Maya Xu", "Engineering", True, 99),
        ("Lucas Young", "Sales", False, None),
        ("Elena Zimmerman", "Legal", True, 95),
        ("Aaron Bennett", "Finance", True, 89),
        ("Chloe Carter", "Operations", True, 86),
        ("Devon Diaz", "Engineering", True, 91),
        ("Tessa Edwards", "Sales", True, 84),
        ("Isaac Flores", "Operations", True, 88),
        ("Valerie Grant", "Human Resources", False, None),
        ("Patrick Hayes", "Finance", True, 93),
        ("Leah Ingram", "Engineering", True, 97),
        ("Noah Jensen", "Sales", True, 80),
        ("Beatrice Keller", "Legal", True, 96),
        ("Ryan Lambert", "Operations", True, 85),
        ("Camille Martin", "Finance", False, None),
        ("Gabriel Nguyen", "Engineering", True, 92),
        ("Kendra Olson", "Human Resources", True, 90),
        ("Malcolm Price", "Sales", True, 87),
        ("Sonia Reyes", "Operations", False, None),
        ("Wesley Tran", "Engineering", True, 95),
    ]
    assert len(roster) == 45

    table_rows: List[List[CellValue]] = [
        ["No.", "Name", "Department", "Attended", "Score"]
    ]
    for idx, (name, dept, attended, score) in enumerate(roster, start=1):
        score_str = f"{score}%" if (attended and score is not None) else "N/A"
        table_rows.append(
            [
                str(idx),
                name,
                dept,
                CheckboxSpec(checked=attended, kind="drawn"),
                score_str,
            ]
        )

    total_enrolled = len(roster)
    attended_count = sum(1 for _, _, att, _ in roster if att)
    absent_count = total_enrolled - attended_count
    attendance_rate = (attended_count / total_enrolled) * 100.0
    scores = [sc for _, _, att, sc in roster if att and sc is not None]
    mean_score = sum(scores) / len(scores)
    passed_count = sum(1 for sc in scores if sc >= 80)

    blocks = [
        {
            "kind": "heading",
            "level": 0,
            "text": "Annual Information Security Training Attendance Record",
        },
        {"kind": "heading", "level": 1, "text": "Course Details"},
        {
            "kind": "kv_paragraph",
            "label": "Course Title",
            "value": "SEC-204 Data Handling, Phishing Defense, and Incident Escalation",
        },
        {
            "kind": "kv_paragraph",
            "label": "Session Date and Venue",
            "value": "October 16, 2025 | Main Auditorium B and Remote Live Stream",
        },
        {
            "kind": "kv_paragraph",
            "label": "Lead Instructor",
            "value": "Dr. Evelyn Harper, Information Security Compliance Office",
        },
        {
            "kind": "kv_paragraph",
            "label": "Completion Requirement",
            "value": "Verified attendance and minimum post-session assessment score of 80%",
        },
        {"kind": "spacer", "height": 4},
        {"kind": "heading", "level": 1, "text": "Attendance Roster"},
        {
            "kind": "table",
            "spec": TableSpec(
                rows=table_rows,
                header_rows=1,
                col_widths=[40.0, 166.0, 144.0, 78.0, 76.0],
                alignments=["R", "L", "L", "C", "R"],
                grid=True,
                repeat_rows=1,
                compact=True,
            ),
        },
        {
            "kind": "group",
            "blocks": [
                {"kind": "heading", "level": 1, "text": "Attendance Summary"},
                {
                    "kind": "paragraph",
                    "text": (
                        f"Of {total_enrolled} enrolled employees, {attended_count} attended "
                        f"({attendance_rate:.1f}%) and {absent_count} were recorded as absent. "
                        f"Among the {attended_count} attendees who completed the post-session "
                        f"assessment, {passed_count} achieved the 80% passing standard with a "
                        f"mean score of {mean_score:.1f}%. Absent personnel have been scheduled "
                        "for the November 6, 2025 make-up session."
                    ),
                },
            ],
        },
    ]

    return DocSpec(name="training_attendance", blocks=blocks, with_footer=True)


# ---------------------------------------------------------------------------
# Document 4: quarterly_budget.pdf
# ---------------------------------------------------------------------------
def make_quarterly_budget() -> DocSpec:
    departments = [
        ("Engineering", 420000, 432500, 440000, 448200),
        ("Product Management", 165000, 158400, 170000, 167900),
        ("Sales and Marketing", 310000, 324800, 330000, 318500),
        ("Customer Support", 145000, 141200, 150000, 148600),
        ("Operations and IT", 190000, 186900, 195000, 201400),
        ("General and Administrative", 120000, 117600, 125000, 122800),
    ]

    q1_plan_total = sum(d[1] for d in departments)
    q1_actual_total = sum(d[2] for d in departments)
    q2_plan_total = sum(d[3] for d in departments)
    q2_actual_total = sum(d[4] for d in departments)

    q1_var = q1_actual_total - q1_plan_total
    q2_var = q2_actual_total - q2_plan_total
    h1_plan_total = q1_plan_total + q2_plan_total
    h1_actual_total = q1_actual_total + q2_actual_total
    h1_var = h1_actual_total - h1_plan_total

    q1_var_pct = (q1_var / q1_plan_total) * 100.0
    q2_var_pct = (q2_var / q2_plan_total) * 100.0
    h1_var_pct = (h1_var / h1_plan_total) * 100.0

    assert q1_plan_total == 1350000
    assert q1_actual_total == 1361400
    assert q2_plan_total == 1410000
    assert q2_actual_total == 1407400
    assert h1_plan_total == 2760000
    assert h1_actual_total == 2768800

    budget_rows: List[List[CellValue]] = [
        ["Department", "Q1", None, "Q2", None],
        [None, "Plan", "Actual", "Plan", "Actual"],
    ]
    for dept, q1p, q1a, q2p, q2a in departments:
        budget_rows.append(
            [
                dept,
                fmt_dollars(q1p),
                fmt_dollars(q1a),
                fmt_dollars(q2p),
                fmt_dollars(q2a),
            ]
        )
    budget_rows.append(
        [
            "Total",
            fmt_dollars(q1_plan_total),
            fmt_dollars(q1_actual_total),
            fmt_dollars(q2_plan_total),
            fmt_dollars(q2_actual_total),
        ]
    )

    eng_h1_var = (432500 - 420000) + (448200 - 440000)
    sm_q1_var = 324800 - 310000
    sm_q2_var = 318500 - 330000
    ops_q2_var = 201400 - 195000

    notes = [
        (
            f"Engineering finished the first half {fmt_dollars(eng_h1_var, signed=True)} above plan "
            "due to accelerated GPU cluster provisioning for the spring product launch."
        ),
        (
            f"Sales and Marketing pulled a major trade campaign forward into Q1 "
            f"({fmt_dollars(sm_q1_var, signed=True)}), which was offset by lower Q2 media spend "
            f"({fmt_dollars(sm_q2_var, signed=True)})."
        ),
        (
            f"Operations and IT recorded a {fmt_dollars(ops_q2_var, signed=True)} Q2 variance "
            "driven by multi-year security software license renewals billed upfront."
        ),
        (
            "Product Management, Customer Support, and General and Administrative each stayed "
            "below budget in both quarters through disciplined contractor management."
        ),
        (
            "Unspent Q2 contingency reserves will be held centrally to absorb third-quarter "
            "cloud hosting expansion without revising full-year operating targets."
        ),
    ]

    variance_rows: List[List[CellValue]] = [
        ["Q1 Planned Operating Spend", fmt_dollars(q1_plan_total)],
        ["Q1 Actual Operating Spend", fmt_dollars(q1_actual_total)],
        [
            "Q1 Net Variance (Actual vs. Plan)",
            f"{fmt_dollars(q1_var, signed=True)} ({q1_var_pct:+.2f}%)",
        ],
        ["Q2 Planned Operating Spend", fmt_dollars(q2_plan_total)],
        ["Q2 Actual Operating Spend", fmt_dollars(q2_actual_total)],
        [
            "Q2 Net Variance (Actual vs. Plan)",
            f"{fmt_dollars(q2_var, signed=True)} ({q2_var_pct:+.2f}%)",
        ],
        ["Combined H1 Planned Spend", fmt_dollars(h1_plan_total)],
        ["Combined H1 Actual Spend", fmt_dollars(h1_actual_total)],
        [
            "Combined H1 Net Variance",
            f"{fmt_dollars(h1_var, signed=True)} ({h1_var_pct:+.2f}%)",
        ],
    ]

    blocks = [
        {
            "kind": "heading",
            "level": 0,
            "text": "FY 2026 Mid-Year Departmental Budget Review",
        },
        {"kind": "heading", "level": 1, "text": "1. First-Half Financial Performance"},
        {
            "kind": "paragraph",
            "text": (
                "This mid-year operating review compares approved departmental budgets against "
                "actual ledger expenditures for Q1 (January through March 2026) and Q2 (April "
                "through June 2026). All figures are presented in US dollars on an accrual basis."
            ),
        },
        {"kind": "heading", "level": 2, "text": "1.1 Departmental Plan vs. Actuals"},
        {
            "kind": "table",
            "spec": TableSpec(
                rows=budget_rows,
                header_rows=2,
                col_widths=[184.0, 80.0, 80.0, 80.0, 80.0],
                alignments=["L", "R", "R", "R", "R"],
                merges=[
                    (0, 0, 2, 1),
                    (0, 1, 1, 2),
                    (0, 3, 1, 2),
                ],
                grid=True,
                repeat_rows=2,
                bold_last_row=True,
                cell_alignments={(0, 1): "C", (0, 3): "C"},
            ),
        },
        {"kind": "heading", "level": 2, "text": "1.2 Quarterly Pacing Context"},
        {
            "kind": "paragraph",
            "text": (
                f"Company-wide expenditures exceeded plan by {fmt_dollars(q1_var)} ({q1_var_pct:+.2f}%) "
                f"in Q1, primarily reflecting timing shifts in marketing campaigns and engineering "
                f"infrastructure. Stronger cost discipline in Q2 produced a favorable variance of "
                f"{fmt_dollars(q2_var, signed=True)} ({q2_var_pct:+.2f}%), keeping combined H1 spend "
                f"within {h1_var_pct:+.2f}% of the {fmt_dollars(h1_plan_total)} operating plan."
            ),
        },
        {
            "kind": "heading",
            "level": 1,
            "text": "2. Key Budget Notes and Variance Analysis",
        },
        {"kind": "heading", "level": 2, "text": "2.1 Operational Notes"},
        {"kind": "list", "ordered": False, "items": notes},
        {
            "kind": "group",
            "blocks": [
                {"kind": "heading", "level": 2, "text": "2.2 Summary Variance Metrics"},
                {
                    "kind": "table",
                    "spec": TableSpec(
                        rows=variance_rows,
                        header_rows=0,
                        col_widths=[274.0, 230.0],
                        alignments=["L", "R"],
                        grid=False,
                        bold_col0=True,
                    ),
                },
            ],
        },
    ]

    return DocSpec(name="quarterly_budget", blocks=blocks, with_footer=False)


# ---------------------------------------------------------------------------
# Document 5: research_brief.pdf
# ---------------------------------------------------------------------------
def make_research_brief() -> DocSpec:
    # (tier_name, median_latency, throughput, monthly_cost_cents_per_tb, share_pct)
    tiers = [
        ("Hot Standard", "12 ms", "420 MB/s", 2300, 20),
        ("Warm Infrequent", "24 ms", "310 MB/s", 1250, 30),
        ("Cold Archive", "180 ms", "160 MB/s", 400, 30),
        ("Deep Glacier", "12,000 ms", "95 MB/s", 100, 20),
    ]

    total_share_pct = sum(t[4] for t in tiers)
    assert total_share_pct == 100

    weighted_cost_num = sum(t[3] * t[4] for t in tiers)
    assert weighted_cost_num % 100 == 0
    weighted_cost_cents_per_tb = weighted_cost_num // 100
    assert weighted_cost_cents_per_tb == 975  # $9.75 / TB

    corpus_tb = 120
    hot_baseline_monthly_cents = corpus_tb * tiers[0][3]
    tiered_monthly_cents = corpus_tb * weighted_cost_cents_per_tb
    monthly_savings_cents = hot_baseline_monthly_cents - tiered_monthly_cents
    annual_savings_cents = monthly_savings_cents * 12
    savings_pct = (monthly_savings_cents / hot_baseline_monthly_cents) * 100.0

    assert hot_baseline_monthly_cents == 276000
    assert tiered_monthly_cents == 117000
    assert annual_savings_cents == 1908000

    findings = [
        (
            "Over 78% of enterprise object data in the benchmark corpus went unaccessed after "
            "day 45, confirming that static hot-tier storage severely overprovisions capacity."
        ),
        (
            f"Applying automated 30-day and 90-day lifecycle transitions reduced blended storage "
            f"unit cost from {fmt_cents(tiers[0][3])}/TB to {fmt_cents(weighted_cost_cents_per_tb)}/TB "
            f"per month, a {savings_pct:.1f}% expenditure decrease."
        ),
        (
            "Warm Infrequent storage delivered 24 ms median first-byte latency, satisfying "
            "interactive business-intelligence queries without noticeable user degradation."
        ),
        (
            "Cold Archive tiers proved optimal for quarterly compliance audits where sub-second "
            "retrieval is acceptable and restore frequencies remain below twice per year."
        ),
        (
            f"For a {corpus_tb} TB production workload, policy-driven tiering yielded "
            f"{fmt_cents(annual_savings_cents)} in annualized storage savings even before "
            "accounting for deduplication or lossless compression."
        ),
    ]

    results_rows: List[List[CellValue]] = [
        [
            "Storage Tier",
            "Median Latency",
            "Read Throughput",
            "Monthly Cost / TB",
            "Corpus Share",
        ]
    ]
    for tier_name, lat, tput, cost_cents, share in tiers:
        results_rows.append(
            [tier_name, lat, tput, fmt_cents(cost_cents), f"{share}%"]
        )
    results_rows.append(
        [
            "Weighted Summary",
            "N/A",
            "N/A",
            fmt_cents(weighted_cost_cents_per_tb),
            f"{total_share_pct}%",
        ]
    )

    workload_rows: List[List[CellValue]] = [
        ["Reference Corpus Size", f"{corpus_tb} TB (18.4 million objects)"],
        ["Measurement Window", "90 consecutive calendar days"],
        ["Hot-Only Monthly Baseline", fmt_cents(hot_baseline_monthly_cents)],
        [
            "Tiered Monthly Storage Cost",
            f"{fmt_cents(tiered_monthly_cents)} ({fmt_cents(weighted_cost_cents_per_tb)} / TB)",
        ],
        [
            "Estimated Annualized Savings",
            f"{fmt_cents(annual_savings_cents)} ({savings_pct:.1f}% reduction)",
        ],
    ]

    blocks = [
        {
            "kind": "heading",
            "level": 0,
            "text": "Enterprise Cloud Storage Tiering: Performance and Cost Analysis",
        },
        {
            "kind": "heading",
            "level": 1,
            "text": "1. Background and Evaluation Scope",
        },
        {
            "kind": "paragraph",
            "text": (
                "Enterprise analytics pipelines, telemetry archives, and document repositories now "
                "expand by 30% to 45% annually across mid-market and large organizations. Retaining "
                "all historical objects in default high-availability tiers creates compounding "
                "infrastructure overhead that frequently outpaces compute expenditure."
            ),
        },
        {
            "kind": "heading",
            "level": 2,
            "text": "1.1 Lifecycle Access Patterns",
        },
        {
            "kind": "paragraph",
            "text": (
                "Access telemetry collected across multi-tenant production buckets demonstrates "
                "steep temporal decay. Most read operations concentrate within the first two weeks "
                "after object ingestion, while compliance artifacts and quarterly financial snapshots "
                "experience sporadic batch reads separated by several months of inactivity."
            ),
        },
        {
            "kind": "heading",
            "level": 2,
            "text": "1.2 Benchmarking Methodology",
        },
        {
            "kind": "paragraph",
            "text": (
                f"To quantify performance trade-offs, we evaluated a {corpus_tb} TB synthetic "
                "enterprise corpus spanning four managed object tiers over a 90-day observation "
                "window. Latency and sustained read throughput were measured under steady-state "
                "concurrency, and unit economics were computed using published list storage rates."
            ),
        },
        {"kind": "heading", "level": 1, "text": "2. Principal Research Findings"},
        {
            "kind": "paragraph",
            "text": (
                "Five empirical conclusions emerged from the controlled tiering evaluation:"
            ),
        },
        {"kind": "list", "ordered": True, "items": findings},
        {
            "kind": "group",
            "blocks": [
                {
                    "kind": "heading",
                    "level": 1,
                    "text": "3. Benchmark Results and Workload Model",
                },
                {
                    "kind": "heading",
                    "level": 2,
                    "text": "3.1 Storage Tier Performance and Unit Economics",
                },
                {
                    "kind": "table",
                    "spec": TableSpec(
                        rows=results_rows,
                        header_rows=1,
                        col_widths=[122.0, 96.0, 102.0, 104.0, 80.0],
                        alignments=["L", "R", "R", "R", "R"],
                        caption=(
                            "Table 1: Cloud Storage Tier Latency, Throughput, and Monthly "
                            "Unit Cost Comparison"
                        ),
                        grid=True,
                        bold_last_row=True,
                    ),
                },
            ],
        },
        {
            "kind": "heading",
            "level": 2,
            "text": "3.2 Reference Workload Assumptions",
        },
        {
            "kind": "paragraph",
            "text": (
                "The summary parameters below anchor the annualized cost projection derived from "
                "the weighted tier allocation in Table 1."
            ),
        },
        {
            "kind": "table",
            "spec": TableSpec(
                rows=workload_rows,
                header_rows=0,
                col_widths=[214.0, 290.0],
                alignments=["L", "L"],
                grid=False,
                bold_col0=True,
            ),
        },
        {"kind": "spacer", "height": 4},
        {
            "kind": "prefixed_paragraph",
            "prefix": "Sources",
            "text": (
                '(1) Meridian Systems Research Group, "Enterprise Unstructured Storage Economics '
                '2025," Technical Report MSR-2025-14, pp. 18-34. '
                '(2) A. Patel and R. Lindholm, "Automated Lifecycle Policies for Multi-Tier '
                'Object Stores," Journal of Cloud Infrastructure Engineering, Vol. 11, No. 3, '
                "2025, pp. 112-129."
            ),
        },
    ]

    return DocSpec(name="research_brief", blocks=blocks, with_footer=False)


def main(argv: Sequence[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_f.py OUTPUT_DIR\n")
        return 2

    output_dir = Path(argv[1])
    os.makedirs(output_dir, exist_ok=True)
    styles = build_styles()

    specs = [
        make_utility_bill(),
        make_warranty_registration(),
        make_training_attendance(),
        make_quarterly_budget(),
        make_research_brief(),
    ]

    for spec in specs:
        render_document(spec, output_dir, styles)

    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
