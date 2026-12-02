#!/usr/bin/env python3
"""Generate five realistic business .docx test documents and matching .truth.json files.

Usage:
    python gen_holdout_a.py OUTPUT_DIR
"""

import json
import sys
from pathlib import Path

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
UNCHECKED_GLYPH = "\u2610"
CHECKED_GLYPH = "\u2612"

TBLPR_ORDER = [
    "w:tblStyle",
    "w:tblpPr",
    "w:tblOverlap",
    "w:bidiVisual",
    "w:tblStyleRowBandSize",
    "w:tblStyleColBandSize",
    "w:tblW",
    "w:jc",
    "w:tblCellSpacing",
    "w:tblInd",
    "w:tblBorders",
    "w:shd",
    "w:tblLayout",
    "w:tblCellMar",
    "w:tblLook",
]

TCPR_ORDER = [
    "w:cnfStyle",
    "w:tcW",
    "w:gridSpan",
    "w:hMerge",
    "w:vMerge",
    "w:tcBorders",
    "w:shd",
    "w:noWrap",
    "w:tcMar",
    "w:textDirection",
    "w:tcFitText",
    "w:vAlign",
]


def _upsert_ordered_child(parent, element, order):
    """Replace any existing child of the same tag and insert in OOXML schema order."""
    tag = element.tag
    existing = parent.find(tag)
    if existing is not None:
        parent.remove(existing)
    order_qns = [qn(name) for name in order]
    target_idx = order_qns.index(tag) if tag in order_qns else len(order_qns)
    insert_pos = len(parent)
    for idx, child in enumerate(parent):
        child_rank = order_qns.index(child.tag) if child.tag in order_qns else len(order_qns)
        if child_rank > target_idx:
            insert_pos = idx
            break
    parent.insert(insert_pos, element)


def _set_style_font(style, font_name, size_pt, bold=None, italic=None, color_rgb=None):
    font = style.font
    font.name = font_name
    font.size = Pt(size_pt)
    if bold is not None:
        font.bold = bold
    if italic is not None:
        font.italic = italic
    if color_rgb is not None:
        font.color.rgb = RGBColor(*color_rgb)

    rPr = style._element.find(qn("w:rPr"))
    if rPr is None:
        rPr = OxmlElement("w:rPr")
        style._element.append(rPr)
    existing_rFonts = rPr.find(qn("w:rFonts"))
    if existing_rFonts is not None:
        rPr.remove(existing_rFonts)
    rFonts = parse_xml(
        f'<w:rFonts xmlns:w="{W_NS}" w:ascii="{font_name}" '
        f'w:hAnsi="{font_name}" w:cs="{font_name}"/>'
    )
    rPr.insert(0, rFonts)


def _remove_style_paragraph_border(style):
    pPr = style._element.find(qn("w:pPr"))
    if pPr is not None:
        pBdr = pPr.find(qn("w:pBdr"))
        if pBdr is not None:
            pPr.remove(pBdr)


def _set_run_font(run, font_name, size_pt=None, bold=None, italic=None, color_rgb=None):
    run.font.name = font_name
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color_rgb is not None:
        run.font.color.rgb = RGBColor(*color_rgb)
    rPr = run._r.find(qn("w:rPr"))
    if rPr is None:
        rPr = OxmlElement("w:rPr")
        run._r.insert(0, rPr)
    existing_rFonts = rPr.find(qn("w:rFonts"))
    if existing_rFonts is not None:
        rPr.remove(existing_rFonts)
    rFonts = parse_xml(
        f'<w:rFonts xmlns:w="{W_NS}" w:ascii="{font_name}" '
        f'w:hAnsi="{font_name}" w:cs="{font_name}"/>'
    )
    rPr.insert(0, rFonts)


def _set_table_no_borders(table):
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders xmlns:w="{W_NS}">'
        '  <w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '  <w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '  <w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '  <w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '  <w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '  <w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        "</w:tblBorders>"
    )
    _upsert_ordered_child(tblPr, borders, TBLPR_ORDER)


def _set_table_cell_margins(table, top=55, bottom=55, left=100, right=100):
    tblPr = table._tbl.tblPr
    mar = parse_xml(
        f'<w:tblCellMar xmlns:w="{W_NS}">'
        f'  <w:top w:w="{top}" w:type="dxa"/>'
        f'  <w:left w:w="{left}" w:type="dxa"/>'
        f'  <w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'  <w:right w:w="{right}" w:type="dxa"/>'
        "</w:tblCellMar>"
    )
    _upsert_ordered_child(tblPr, mar, TBLPR_ORDER)


def _set_table_grid_and_width(table, col_widths_dxa):
    table.autofit = False
    total_dxa = sum(col_widths_dxa)
    tblPr = table._tbl.tblPr
    tblW = parse_xml(f'<w:tblW xmlns:w="{W_NS}" w:w="{total_dxa}" w:type="dxa"/>')
    _upsert_ordered_child(tblPr, tblW, TBLPR_ORDER)
    tblLayout = parse_xml(f'<w:tblLayout xmlns:w="{W_NS}" w:type="fixed"/>')
    _upsert_ordered_child(tblPr, tblLayout, TBLPR_ORDER)

    tblGrid = table._tbl.tblGrid
    for gc in list(tblGrid):
        tblGrid.remove(gc)
    for width_dxa in col_widths_dxa:
        gc = OxmlElement("w:gridCol")
        gc.set(qn("w:w"), str(width_dxa))
        tblGrid.append(gc)


def _set_row_cant_split(row):
    trPr = row._tr.find(qn("w:trPr"))
    if trPr is None:
        trPr = OxmlElement("w:trPr")
        row._tr.insert(0, trPr)
    if trPr.find(qn("w:cantSplit")) is None:
        trPr.append(OxmlElement("w:cantSplit"))


def _set_cell_width_dxa(cell, width_dxa):
    tcPr = cell._tc.find(qn("w:tcPr"))
    if tcPr is None:
        tcPr = OxmlElement("w:tcPr")
        cell._tc.insert(0, tcPr)
    tcW = OxmlElement("w:tcW")
    tcW.set(qn("w:w"), str(width_dxa))
    tcW.set(qn("w:type"), "dxa")
    _upsert_ordered_child(tcPr, tcW, TCPR_ORDER)


def _set_cell_shading(cell, fill_hex):
    tcPr = cell._tc.find(qn("w:tcPr"))
    if tcPr is None:
        tcPr = OxmlElement("w:tcPr")
        cell._tc.insert(0, tcPr)
    shd = parse_xml(
        f'<w:shd xmlns:w="{W_NS}" w:val="clear" w:color="auto" w:fill="{fill_hex}"/>'
    )
    _upsert_ordered_child(tcPr, shd, TCPR_ORDER)


class DocumentBuilder:
    """Builds a python-docx Document and its ground-truth dict from the same data."""

    def __init__(
        self,
        stem,
        font_name="Arial",
        body_pt=10.5,
        title_pt=17.0,
        margin_top=0.85,
        margin_bottom=0.85,
        margin_left=0.95,
        margin_right=0.95,
    ):
        self.stem = stem
        self.font_name = font_name
        self.body_pt = body_pt
        self.doc = docx.Document()
        self._numbered_count = 0
        self.truth = {
            "document": f"{stem}.docx",
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
        }

        section = self.doc.sections[0]
        section.page_width = Inches(8.5)
        section.page_height = Inches(11.0)
        section.top_margin = Inches(margin_top)
        section.bottom_margin = Inches(margin_bottom)
        section.left_margin = Inches(margin_left)
        section.right_margin = Inches(margin_right)

        normal = self.doc.styles["Normal"]
        _set_style_font(normal, font_name, body_pt, bold=False, color_rgb=(28, 28, 28))
        normal.paragraph_format.space_before = Pt(0)
        normal.paragraph_format.space_after = Pt(6)
        normal.paragraph_format.line_spacing = 1.15

        title_style = self.doc.styles["Title"]
        _set_style_font(title_style, font_name, title_pt, bold=True, color_rgb=(20, 42, 76))
        _remove_style_paragraph_border(title_style)
        title_style.paragraph_format.space_before = Pt(0)
        title_style.paragraph_format.space_after = Pt(8)
        title_style.paragraph_format.keep_with_next = True

        h1 = self.doc.styles["Heading 1"]
        _set_style_font(h1, font_name, 13.5, bold=True, color_rgb=(20, 42, 76))
        h1.paragraph_format.space_before = Pt(12)
        h1.paragraph_format.space_after = Pt(5)
        h1.paragraph_format.keep_with_next = True

        h2 = self.doc.styles["Heading 2"]
        _set_style_font(h2, font_name, 11.5, bold=True, color_rgb=(42, 68, 108))
        h2.paragraph_format.space_before = Pt(10)
        h2.paragraph_format.space_after = Pt(4)
        h2.paragraph_format.keep_with_next = True

        for list_style_name in ("List Bullet", "List Bullet 2", "List Number"):
            if list_style_name in self.doc.styles:
                ls = self.doc.styles[list_style_name]
                _set_style_font(ls, font_name, body_pt, bold=False, color_rgb=(28, 28, 28))
                ls.paragraph_format.space_before = Pt(1)
                ls.paragraph_format.space_after = Pt(4)
                ls.paragraph_format.line_spacing = 1.15

    def add_heading(self, text, level, page_break_before=False, space_before=None, space_after=None):
        style_map = {0: "Title", 1: "Heading 1", 2: "Heading 2"}
        if level not in style_map:
            raise ValueError(f"Unsupported heading level: {level}")
        p = self.doc.add_paragraph(text, style=style_map[level])
        if page_break_before:
            p.paragraph_format.page_break_before = True
        if space_before is not None:
            p.paragraph_format.space_before = Pt(space_before)
        if space_after is not None:
            p.paragraph_format.space_after = Pt(space_after)
        self.truth["headings"].append({"text": text, "level": level})
        return p

    def add_paragraph(
        self,
        text,
        space_before=0,
        space_after=6,
        italic=False,
        font_pt=None,
        color_rgb=None,
        alignment=WD_ALIGN_PARAGRAPH.LEFT,
        keep_with_next=False,
    ):
        p = self.doc.add_paragraph(style="Normal")
        p.alignment = alignment
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.keep_with_next = keep_with_next
        run = p.add_run(text)
        _set_run_font(
            run,
            self.font_name,
            size_pt=font_pt if font_pt is not None else self.body_pt,
            bold=False,
            italic=italic,
            color_rgb=color_rgb,
        )
        for ch in text:
            if ch == CHECKED_GLYPH:
                self.truth["checkboxes"].append(
                    {"checked": True, "in_table": False, "kind": "glyph"}
                )
            elif ch == UNCHECKED_GLYPH:
                self.truth["checkboxes"].append(
                    {"checked": False, "in_table": False, "kind": "glyph"}
                )
        return p

    def add_label_value(self, label, value, space_before=0, space_after=3):
        """Add a 'Label: value' paragraph with a bold label and regular value."""
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        r_label = p.add_run(f"{label}: ")
        _set_run_font(r_label, self.font_name, size_pt=self.body_pt, bold=True)
        r_val = p.add_run(value)
        _set_run_font(r_val, self.font_name, size_pt=self.body_pt, bold=False)
        return p

    def add_bullet(self, text, level=1):
        style_name = "List Bullet" if level == 1 else "List Bullet 2"
        p = self.doc.add_paragraph(text, style=style_name)
        self.truth["list_items"].append({"text": text, "label": None})
        return p

    def add_numbered_item(self, text):
        self._numbered_count += 1
        p = self.doc.add_paragraph(text, style="List Number")
        self.truth["list_items"].append({"text": text, "label": f"{self._numbered_count}."})
        return p

    def add_table(
        self,
        rows_spec,
        col_widths_inches,
        style="Table Grid",
        header_rows=1,
        merges=None,
        caption=None,
        borderless=False,
        col_alignments=None,
        bold_rows=None,
        cell_font_pt=9.5,
        cell_pad_v=50,
    ):
        merges = [list(m) for m in (merges or [])]
        num_rows = len(rows_spec)
        num_cols = len(col_widths_inches)
        bold_rows_set = set(bold_rows or [])

        covered = set()
        merge_spans = {}
        for r, c, rs, cs in merges:
            merge_spans[(r, c)] = (rs, cs)
            if rows_spec[r][c] is None:
                raise ValueError(f"Merge anchor ({r}, {c}) cannot be None")
            for rr in range(r, r + rs):
                for cc in range(c, c + cs):
                    if (rr, cc) != (r, c):
                        if rows_spec[rr][cc] is not None:
                            raise ValueError(
                                f"Merged non-anchor cell ({rr}, {cc}) must be None"
                            )
                        covered.add((rr, cc))

        if caption is not None:
            self.add_paragraph(
                caption,
                space_before=4,
                space_after=4,
                italic=True,
                font_pt=9.5,
                color_rgb=(65, 65, 65),
                keep_with_next=True,
            )

        table = self.doc.add_table(rows=num_rows, cols=num_cols)
        if not borderless and style:
            table.style = style
        table.alignment = WD_TABLE_ALIGNMENT.LEFT
        if borderless:
            _set_table_no_borders(table)

        col_widths_dxa = [int(round(w * 1440)) for w in col_widths_inches]
        _set_table_grid_and_width(table, col_widths_dxa)
        _set_table_cell_margins(table, top=cell_pad_v, bottom=cell_pad_v, left=95, right=95)

        for r in range(num_rows):
            _set_row_cant_split(table.rows[r])
            for c in range(num_cols):
                _set_cell_width_dxa(table.cell(r, c), col_widths_dxa[c])

        for r, c, rs, cs in merges:
            top_left = table.cell(r, c)
            bottom_right = table.cell(r + rs - 1, c + cs - 1)
            top_left.merge(bottom_right)
            if cs > 1:
                _set_cell_width_dxa(top_left, sum(col_widths_dxa[c : c + cs]))

        truth_cells = []
        for r in range(num_rows):
            row_truth = []
            is_header = r < header_rows
            is_bold = is_header or (r in bold_rows_set)
            for c in range(num_cols):
                if (r, c) in covered:
                    row_truth.append(None)
                    continue

                spec = rows_spec[r][c]
                cell = table.cell(r, c)
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

                if not borderless:
                    if is_header:
                        _set_cell_shading(cell, "E7EDF5")
                    elif r in bold_rows_set:
                        _set_cell_shading(cell, "F4F6F9")

                align = WD_ALIGN_PARAGRAPH.LEFT
                if col_alignments is not None and c < len(col_alignments):
                    align = col_alignments[c]

                if isinstance(spec, dict) and "checkbox" in spec:
                    checked = bool(spec["checkbox"])
                    glyph = CHECKED_GLYPH if checked else UNCHECKED_GLYPH
                    p = cell.paragraphs[0]
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    p.paragraph_format.space_before = Pt(1)
                    p.paragraph_format.space_after = Pt(1)
                    run = p.add_run(glyph)
                    _set_run_font(run, self.font_name, size_pt=12.0, bold=False)
                    self.truth["checkboxes"].append(
                        {"checked": checked, "in_table": True, "kind": "glyph"}
                    )
                    row_truth.append("")
                else:
                    paragraphs = spec if isinstance(spec, list) else [str(spec)]
                    cleaned_parts = []
                    for idx, text in enumerate(paragraphs):
                        p = cell.paragraphs[0] if idx == 0 else cell.add_paragraph()
                        p.alignment = align
                        p.paragraph_format.space_before = Pt(1)
                        p.paragraph_format.space_after = Pt(1)
                        p.paragraph_format.line_spacing = 1.1
                        run = p.add_run(text)
                        _set_run_font(
                            run,
                            self.font_name,
                            size_pt=cell_font_pt,
                            bold=is_bold,
                            color_rgb=(20, 42, 76) if is_header else (28, 28, 28),
                        )
                        for ch in text:
                            if ch == CHECKED_GLYPH:
                                self.truth["checkboxes"].append(
                                    {"checked": True, "in_table": True, "kind": "glyph"}
                                )
                            elif ch == UNCHECKED_GLYPH:
                                self.truth["checkboxes"].append(
                                    {"checked": False, "in_table": True, "kind": "glyph"}
                                )
                        cleaned = (
                            text.replace(CHECKED_GLYPH, "")
                            .replace(UNCHECKED_GLYPH, "")
                            .strip()
                        )
                        if cleaned:
                            cleaned_parts.append(cleaned)
                    row_truth.append(" ".join(cleaned_parts))
            truth_cells.append(row_truth)

        self.truth["tables"].append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": merges,
            }
        )
        return table

    def save(self, output_dir):
        out_path = Path(output_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        docx_path = out_path / f"{self.stem}.docx"
        truth_path = out_path / f"{self.stem}.truth.json"
        self.doc.save(str(docx_path))
        with truth_path.open("w", encoding="utf-8") as fh:
            json.dump(self.truth, fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def build_service_level_report(output_dir):
    sla_records = [
        ("Core API Gateway", 99.95, 99.98, "%", "gte"),
        ("Customer Web Portal", 99.90, 99.94, "%", "gte"),
        ("Single Sign-On Service", 99.95, 99.99, "%", "gte"),
        ("Payment Processing Engine", 99.99, 99.99, "%", "gte"),
        ("Order Fulfillment Service", 99.90, 99.84, "%", "gte"),
        ("Automated Reporting Pipeline", 99.50, 99.72, "%", "gte"),
        ("Enterprise Email Relay", 99.90, 99.96, "%", "gte"),
        ("Cloud File Storage", 99.95, 99.97, "%", "gte"),
        ("Data Warehouse Sync", 99.50, 99.38, "%", "gte"),
        ("Priority Support First Response", 15, 11, "min", "lte"),
    ]

    sla_rows = [["Service", "Target", "Achieved", "Status"]]
    met_count = 0
    missed_services = []
    for name, target, achieved, unit, comp in sla_records:
        if comp == "gte":
            passed = achieved >= target
            target_str = f"{target:.2f}%"
            achieved_str = f"{achieved:.2f}%"
        else:
            passed = achieved <= target
            target_str = f"Up to {target} {unit}"
            achieved_str = f"{achieved} {unit}"
        status = "Met" if passed else "Missed"
        if passed:
            met_count += 1
        else:
            missed_services.append(name)
        sla_rows.append([name, target_str, achieved_str, status])

    total_services = len(sla_records)
    missed_count = total_services - met_count
    compliance_pct = round(100.0 * met_count / total_services)

    incidents = [
        "July 18, 2025 (Order Fulfillment Service): A connection pool exhaustion bug following release 4.12.2 caused 74 minutes of degraded checkout throughput before rollback.",
        "August 4, 2025 (Data Warehouse Sync): Upstream schema drift in the billing feed paused nightly ETL jobs for 5 hours and 20 minutes until a hotfix parser was deployed.",
        "August 19, 2025 (Customer Web Portal): Elevated latency on the East Coast edge node lasted 14 minutes during a CDN routing failover; availability stayed above target.",
        "September 2, 2025 (Order Fulfillment Service): A locked database migration delayed asynchronous shipment confirmations for 62 minutes during morning peak volume.",
        "September 14, 2025 (Data Warehouse Sync): Storage quota saturation on the staging cluster interrupted two consecutive intraday sync batches for a combined 3 hours and 40 minutes.",
        "September 26, 2025 (Enterprise Email Relay): A third-party DKIM rotation delay briefly queued outbound notifications for 9 minutes with zero message loss.",
    ]

    b = DocumentBuilder("service_level_report", font_name="Arial", body_pt=10.5)
    b.add_heading("Q3 2025 Service Level Agreement Report", level=0)
    b.add_paragraph(
        "Reporting Period: July 1, 2025 to September 30, 2025 | Prepared by Platform Reliability Engineering",
        space_after=8,
        font_pt=9.5,
        color_rgb=(80, 80, 80),
    )

    b.add_heading("Executive Summary", level=1)
    b.add_paragraph(
        f"During Q3 2025, Platform Reliability Engineering tracked {total_services} contracted "
        f"production services against enterprise service level targets. Across the full quarter, "
        f"{met_count} of {total_services} services ({compliance_pct}%) met or exceeded their "
        f"commitments, while {missed_count} services ({', '.join(missed_services)}) fell below "
        f"target due to isolated deployment and pipeline capacity incidents."
    )
    b.add_paragraph(
        "Customer-facing authentication, payment processing, and core API routing maintained high "
        "stability throughout peak back-to-school transaction volume. Priority support response "
        "times improved from 13 minutes in Q2 to 11 minutes in Q3 following weekend shift rebalancing."
    )

    b.add_heading("Quarterly SLA Performance", level=1)
    b.add_paragraph(
        "The table below summarizes measured availability and responsiveness across all ten "
        "monitored services for the third quarter."
    )
    b.add_table(
        rows_spec=sla_rows,
        col_widths_inches=[2.75, 1.35, 1.35, 1.15],
        style="Table Grid",
        header_rows=1,
        caption="Table 1: Q3 2025 Production Service Level Results",
        col_alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
        cell_font_pt=9.5,
        cell_pad_v=45,
    )
    b.add_label_value(
        "Note",
        f"Availability percentages exclude pre-approved Sunday maintenance windows (maximum 30 "
        f"minutes per month). The {missed_count} missed targets qualify for standard quarterly "
        f"service reviews under Section 6.2 of the Master Services Agreement.",
        space_before=6,
        space_after=6,
    )

    b.add_heading("Incident Review and Follow-Up", level=1, page_break_before=True)
    b.add_paragraph(
        "All severity-1 and severity-2 operational events recorded during the quarter underwent "
        "blameless post-incident review within five business days of resolution."
    )

    b.add_heading("Logged Service Incidents", level=2)
    for item in incidents:
        b.add_bullet(item, level=1)

    b.add_heading("Q4 2025 Reliability Initiatives", level=2)
    b.add_paragraph(
        "To eliminate repeat breaches on the Order Fulfillment Service, engineering is introducing "
        "automated canary rollbacks tied to database lock wait thresholds and expanding staging "
        "load tests to mirror peak Monday traffic profiles. Both safeguards are scheduled to enter "
        "production by October 24, 2025."
    )
    b.add_paragraph(
        "For the Data Warehouse Sync pipeline, data engineering has enabled automated schema "
        "contract validation in CI and raised staging cluster capacity by 60% with alerting set at "
        "70% disk utilization. Monthly failover drills will continue on the second Tuesday of each "
        "month to validate recovery runbooks."
    )

    b.save(output_dir)


def build_new_hire_checklist(output_dir):
    employee_details = [
        ("Employee Name", "Hannah Brooks"),
        ("Job Title", "Senior Product Analyst"),
        ("Department", "Commercial Analytics"),
        ("Hiring Manager", "David Chen"),
        ("Start Date", "November 3, 2025"),
        ("Office Location", "Chicago Headquarters, Floor 12"),
    ]

    checklist_items = [
        ("Sign offer letter, confidentiality agreement, and employee handbook", "HR Operations", True),
        ("Submit I-9 verification and direct deposit banking details", "Payroll", True),
        ("Provision corporate email, SSO, and MFA security key", "IT Service Desk", True),
        ("Configure encrypted laptop and dual-monitor desk setup", "IT Service Desk", True),
        ("Issue building access badge and floor keycard", "Workplace Facilities", True),
        ("Grant read access to analytics data warehouse and BI workspace", "Data Platform", True),
        ("Complete mandatory information security and privacy training", "Compliance", False),
        ("Enroll in medical, dental, and 401(k) benefit elections", "Benefits Team", False),
        ("Review 30-60-90 day performance milestones with hiring manager", "David Chen", False),
        ("Shadow weekly commercial metrics review meeting", "Commercial Analytics", False),
        ("Schedule introductory sessions with product and finance leads", "Hannah Brooks", False),
    ]

    completed_count = sum(1 for _, _, done in checklist_items if done)
    total_count = len(checklist_items)

    table_rows = [["Task", "Owner", "Done"]]
    for task, owner, done in checklist_items:
        table_rows.append([task, owner, {"checkbox": done}])

    first_week_steps = [
        "Arrive at the Floor 12 reception desk at 9:00 AM on Monday to collect your security badge and welcome packet.",
        "Meet with IT Service Desk in Room 12B at 9:45 AM to activate your laptop, VPN profile, and hardware security key.",
        "Attend the New Hire Orientation session from 10:30 AM to 12:00 PM covering company history, workplace tools, and benefits timelines.",
        "Join your hiring manager and immediate team for a welcome lunch at 12:15 PM to review current quarterly priorities.",
        "Complete the mandatory information security course in the learning portal before Wednesday at 5:00 PM.",
        "Submit your first analytics pull request in the sandbox repository and review results with your onboarding buddy on Friday afternoon.",
    ]

    b = DocumentBuilder("new_hire_checklist", font_name="Arial", body_pt=10.5)
    b.add_heading("New Hire Onboarding Checklist", level=0)
    b.add_paragraph(
        f"Welcome to Northbridge Analytics. This document tracks pre-boarding and early onboarding "
        f"readiness ({completed_count} of {total_count} tasks completed as of start date)."
    )

    for label, value in employee_details:
        b.add_label_value(label, value, space_before=0, space_after=2.5)

    b.add_heading("Onboarding Task Tracker", level=1)
    b.add_paragraph(
        "Coordinate with the assigned owner for each open item below and confirm completion by the "
        "end of your second week."
    )
    b.add_table(
        rows_spec=table_rows,
        col_widths_inches=[4.15, 1.65, 0.80],
        style="Table Grid",
        header_rows=1,
        caption=None,
        col_alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
        ],
        cell_font_pt=9.5,
        cell_pad_v=45,
    )

    b.add_heading("First-Week Orientation Steps", level=1, page_break_before=True)
    b.add_paragraph(
        "Follow the sequence below during your first five business days to get set up smoothly "
        "across systems, teams, and workflows."
    )
    for step in first_week_steps:
        b.add_numbered_item(step)

    b.add_paragraph(
        "If any system access request remains pending after 24 hours, contact the IT Service Desk "
        "on extension 4400 or notify HR Operations so the ticket can be expedited.",
        space_before=8,
    )

    b.save(output_dir)


def build_office_move_plan(output_dir):
    schedule_rows = [
        ["Phase", "Start", "End", "Lead"],
        ["Phase 1: Lease Handover & Space Audit", "2026-01-05", "2026-01-16", "Claire Bennett"],
        ["Phase 2: IT & Network Cutover", "2026-01-19", "2026-01-23", "Rajesh Patel (Core Network)"],
        [None, "2026-01-24", "2026-01-30", "Keiko Takahashi (Workstations)"],
        ["Phase 3: Furniture & Asset Packing", "2026-02-02", "2026-02-06", "Marcus Bell"],
        ["Phase 4: Weekend Physical Move", "2026-02-07", "2026-02-08", "Elena Rostova"],
        ["Phase 5: Day-One Operations & Punch List", "2026-02-09", "2026-02-13", "Claire Bennett"],
    ]
    schedule_merges = [[2, 0, 2, 1]]

    prep_outline = [
        (
            "Information Technology and Telecom",
            [
                "Verify redundant fiber circuits and wireless access point coverage on Floors 8 and 9.",
                "Label every docking station, monitor arm, and conference room display with destination seat codes.",
            ],
        ),
        (
            "Employee Desk Packing",
            [
                "Place personal items and loose stationery in the two color-coded crates issued to each workstation.",
                "Back up local project files to cloud storage before powering down machines on Friday, February 6.",
            ],
        ),
        (
            "Facilities and Building Access",
            [
                "Distribute activated Harbor Tower keycards to all department leads by Wednesday, February 4.",
                "Reserve freight elevators and loading dock bays for continuous 48-hour weekend mover access.",
            ],
        ),
        (
            "Vendor and Mail Redirection",
            [
                "Submit USPS and courier address change notices effective February 9, 2026.",
                "Notify building security and catering vendors of updated delivery instructions and badge rosters.",
            ],
        ),
    ]

    contact_rows = [
        ["Name", "Role", "Phone"],
        ["Claire Bennett", "Relocation Program Director", "(312) 555-0142"],
        ["Rajesh Patel", "Network Infrastructure Lead", "(312) 555-0188"],
        ["Keiko Takahashi", "Endpoint & Desk Setup Lead", "(312) 555-0164"],
        ["Marcus Bell", "Facilities & Logistics Manager", "(312) 555-0119"],
        ["Elena Rostova", "Move Weekend Operations Coordinator", "(312) 555-0195"],
    ]

    b = DocumentBuilder("office_move_plan", font_name="Arial", body_pt=10.5)
    b.add_heading("Headquarters Office Relocation Plan", level=0)
    b.add_paragraph(
        "Move Window: January 5, 2026 to February 13, 2026 | Destination: Harbor Tower, Suites 800 and 900",
        space_after=8,
        font_pt=9.5,
        color_rgb=(80, 80, 80),
    )

    b.add_heading("Relocation Scope and Objectives", level=1)
    b.add_paragraph(
        "Northbridge Operations is consolidating 185 headquarters staff from the West Loop office "
        "into two contiguous floors at Harbor Tower. The primary objective is to complete all "
        "network provisioning, workstation cabling, and physical crate transport with zero weekday "
        "disruption to customer-facing teams."
    )
    b.add_paragraph(
        "Employees will work remotely on Friday, February 6, 2026 while movers stage shared "
        "equipment, and report to the new Harbor Tower suites at 8:30 AM on Monday, February 9, "
        "2026. Department leads are responsible for confirming floor seating maps before packing begins."
    )

    b.add_heading("Relocation Schedule", level=1)
    b.add_paragraph(
        "Workstreams run sequentially across five phases. Phase 2 is split into two overlapping "
        "technical tracks covering core network activation followed by desk hardware staging."
    )
    b.add_table(
        rows_spec=schedule_rows,
        col_widths_inches=[2.25, 1.05, 1.05, 2.25],
        style="Table Grid",
        header_rows=1,
        merges=schedule_merges,
        caption="Table 1: Office Relocation Schedule by Phase",
        col_alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.LEFT,
        ],
        cell_font_pt=9.5,
        cell_pad_v=50,
    )
    b.add_paragraph(
        "Weekly readiness stand-ups will be held every Tuesday at 10:00 AM to track milestone "
        "sign-offs and resolve vendor dependencies prior to move weekend.",
        space_before=6,
    )

    b.add_heading("Departmental Preparation Tasks", level=1, page_break_before=True)
    b.add_paragraph(
        "Each functional group must complete the items below before the Friday packing cutoff so "
        "move weekend crews can place equipment accurately."
    )
    for top_item, sub_items in prep_outline:
        b.add_bullet(top_item, level=1)
        for sub in sub_items:
            b.add_bullet(sub, level=2)

    b.add_heading("Relocation Contacts", level=1)
    b.add_paragraph(
        "Reach out to the lead listed below for escalations, freight scheduling, or badge issues "
        "during the relocation window. On move weekend, the operations desk is staffed from 7:00 AM "
        "to 8:00 PM both days."
    )
    b.add_table(
        rows_spec=contact_rows,
        col_widths_inches=[1.75, 3.15, 1.70],
        style=None,
        header_rows=1,
        caption=None,
        borderless=True,
        col_alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.LEFT,
        ],
        cell_font_pt=10.0,
        cell_pad_v=40,
    )

    b.save(output_dir)


def build_invoice_dispute_letter(output_dir):
    disputed_items = [
        (
            "INV-2025-8814",
            "2025-08-12",
            425000,
            "Duplicate line item for regional freight surcharge",
        ),
        (
            "INV-2025-8902",
            "2025-08-29",
            318050,
            "Billed at standard list rate instead of Tier 2 contract schedule",
        ),
        (
            "INV-2025-9041",
            "2025-09-10",
            564000,
            "12 returned pallets under RMA-4092 omitted from credit",
        ),
        (
            "INV-2025-9117",
            "2025-09-24",
            174950,
            "Expedited delivery fee charged on ground shipment order",
        ),
    ]

    total_cents = sum(cents for _, _, cents, _ in disputed_items)
    total_str = f"${total_cents / 100:,.2f}"
    item_count = len(disputed_items)

    table_rows = [["Invoice No.", "Date", "Amount", "Reason"]]
    for inv_no, inv_date, cents, reason in disputed_items:
        table_rows.append([inv_no, inv_date, f"${cents / 100:,.2f}", reason])
    total_row_idx = len(table_rows)
    table_rows.append(["Total disputed", None, total_str, ""])

    b = DocumentBuilder(
        "invoice_dispute_letter",
        font_name="Times New Roman",
        body_pt=10.5,
        title_pt=13.5,
        margin_top=0.75,
        margin_bottom=0.75,
        margin_left=0.95,
        margin_right=0.95,
    )

    b.add_paragraph("Northbridge Logistics Inc.", space_after=1, font_pt=11.0)
    b.add_paragraph("420 West Monroe Street, Suite 1400, Chicago, IL 60606", space_after=1, font_pt=9.5)
    b.add_paragraph("Tel: (312) 555-0130 | accounts.payable@northbridgelogistics.example", space_after=12, font_pt=9.5)

    b.add_paragraph("October 14, 2025", space_after=10)

    b.add_paragraph("Ms. Catherine Holloway", space_after=1)
    b.add_paragraph("Accounts Receivable Manager, Crestline Freight & Supply Co.", space_after=1)
    b.add_paragraph("1180 Industrial Parkway, Building C", space_after=1)
    b.add_paragraph("Indianapolis, IN 46219", space_after=12)

    b.add_heading(
        "Formal Notice of Invoice Billing Dispute - Account #AC-44819",
        level=0,
        space_before=0,
        space_after=10,
    )

    b.add_paragraph("Dear Ms. Holloway,", space_after=8)
    b.add_paragraph(
        f"During our Q3 accounts payable reconciliation, we identified billing discrepancies across "
        f"{item_count} recent invoices issued under Master Supply Agreement #MSA-2024-118. In "
        f"accordance with Section 9.3 of our agreement, we are remitting payment in full for all "
        f"undisputed charges and formally placing {total_str} under dispute pending review."
    )
    b.add_paragraph(
        "The table below details each disputed invoice, the contested dollar amount, and the "
        "supporting reason identified by our procurement audit team."
    )

    b.add_table(
        rows_spec=table_rows,
        col_widths_inches=[1.25, 0.95, 1.05, 3.35],
        style="Table Grid",
        header_rows=1,
        merges=[[total_row_idx, 0, 1, 2]],
        caption=None,
        col_alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.LEFT,
        ],
        bold_rows=[total_row_idx],
        cell_font_pt=9.5,
        cell_pad_v=45,
    )

    b.add_paragraph(
        f"Copies of the signed return authorization (RMA-4092), Tier 2 rate addendum, and original "
        f"bills of lading are available upon request. Please issue revised credit memos totaling "
        f"{total_str} or provide a written response within ten business days so we can close our "
        f"Q3 ledger without delay.",
        space_before=8,
        space_after=10,
    )

    b.add_paragraph("Sincerely,", space_after=24)
    b.add_paragraph("____________", space_after=3)
    b.add_paragraph("Marcus Vance", space_after=1)
    b.add_paragraph("Director of Procurement, Northbridge Logistics Inc.", space_after=0)

    b.save(output_dir)


def build_annual_leave_summary(output_dir):
    # (employee_name, entitlement_days, taken_days)
    leave_records = [
        ("Aisha Rahman", 22.0, 14.0),
        ("Benjamin Carter", 20.0, 11.5),
        ("Camila Morales", 25.0, 18.0),
        ("Daniel Okafor", 20.0, 9.0),
        ("Emily Zhang", 22.0, 16.5),
        ("Farid Al-Mansoor", 25.0, 19.0),
        ("Grace Kowalski", 20.0, 13.0),
        ("Henry Lindholm", 22.0, 10.5),
        ("Isabella Rossi", 20.0, 15.0),
        ("Jason Brooks", 25.0, 21.0),
        ("Kavita Nair", 22.0, 12.0),
        ("Liam Gallagher", 20.0, 8.5),
        ("Mei-Ling Zhou", 25.0, 17.5),
        ("Nathaniel Price", 20.0, 14.0),
        ("Olivia Tremblay", 22.0, 11.0),
        ("Samuel Adeyemi", 20.0, 12.5),
    ]

    table_rows = [["Employee", "Entitlement", "Taken", "Balance"]]
    total_entitlement = 0.0
    total_taken = 0.0
    total_balance = 0.0
    for emp, entitlement, taken in leave_records:
        balance = round(entitlement - taken, 1)
        total_entitlement += entitlement
        total_taken += taken
        total_balance += balance
        table_rows.append(
            [
                emp,
                f"{entitlement:.1f} days",
                f"{taken:.1f} days",
                f"{balance:.1f} days",
            ]
        )

    total_entitlement = round(total_entitlement, 1)
    total_taken = round(total_taken, 1)
    total_balance = round(total_balance, 1)
    employee_count = len(leave_records)
    high_balance_count = sum(1 for _, ent, tkn in leave_records if (ent - tkn) > 10.0)

    policy_reminders = [
        "Submit all Q4 paid time off requests in the HR portal at least 15 business days prior to departure.",
        "Limit standard year-end carryover to a maximum of 5.0 unused days unless written VP approval is filed by December 1, 2025.",
        "Coordinate with your direct manager to ensure at least 60% team coverage during the final two weeks of December.",
        "Record half-day absences accurately in 0.5-day increments so monthly payroll accruals remain synchronized.",
        "Verify that approved public holidays are not entered against your personal annual leave balance.",
        "Review your updated statement after each monthly close and report any discrepancy to People Operations within 10 business days.",
    ]

    b = DocumentBuilder("annual_leave_summary", font_name="Arial", body_pt=10.5)
    b.add_heading("FY 2025 Annual Leave Summary", level=0)
    b.add_paragraph(
        f"Department: Product & Engineering Operations | As of September 30, 2025. This report "
        f"summarizes annual leave entitlements, approved days taken through Q3, and remaining "
        f"balances for all {employee_count} full-time staff members."
    )

    b.add_table(
        rows_spec=table_rows,
        col_widths_inches=[2.45, 1.40, 1.35, 1.40],
        style="Table Grid",
        header_rows=1,
        caption="Table 1: FY 2025 Employee Annual Leave Balances",
        col_alignments=[
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
            WD_ALIGN_PARAGRAPH.RIGHT,
        ],
        cell_font_pt=9.5,
        cell_pad_v=36,
    )

    b.add_paragraph(
        f"Department totals across all {employee_count} employees stand at {total_entitlement:.1f} "
        f"entitled days, {total_taken:.1f} days taken, and {total_balance:.1f} days remaining "
        f"entering the fourth quarter. Currently, {high_balance_count} employees hold balances "
        f"above 10.0 days and should schedule Q4 rest periods promptly to avoid forfeiting days "
        f"above the carryover cap.",
        space_before=7,
    )

    b.add_heading("Carryover and Accrual Notes", level=2, page_break_before=True)
    b.add_paragraph(
        "Annual leave entitlements reflect employee tenure bands as of January 1, 2025: 20.0 days "
        "for staff with fewer than three years of service, 22.0 days for three to five years, and "
        "25.0 days for six or more years. Unused leave up to 5.0 days automatically carries forward "
        "into FY 2026 and must be used before March 31, 2026."
    )
    b.add_paragraph(
        "Balances above the 5.0-day cap expire on December 31, 2025 unless a documented project "
        "deferral has been countersigned by the department vice president and People Operations. "
        "Deferred days are tracked separately in the payroll system."
    )

    b.add_heading("Year-End Coverage Guidelines", level=2)
    b.add_paragraph(
        "Managers should review team leave calendars during October one-on-ones to balance holiday "
        "time off fairly across on-call rotations and release milestones. Where overlapping requests "
        "occur during peak holiday weeks, earlier submissions and prior-year rotation records will "
        "be used to finalize coverage."
    )
    b.add_paragraph(
        "Emergency on-call shifts reassigned due to approved leave must be updated in the incident "
        "paging schedule at least seven days before the leave period begins."
    )

    b.add_heading("Policy Reminders", level=2)
    b.add_paragraph(
        "All employees and people managers should follow the six policy reminders below during the "
        "fourth-quarter leave planning cycle:"
    )
    for reminder in policy_reminders:
        b.add_numbered_item(reminder)

    b.save(output_dir)


def main(argv):
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_holdout_a.py OUTPUT_DIR\n")
        return 2
    output_dir = Path(argv[1])
    output_dir.mkdir(parents=True, exist_ok=True)

    build_service_level_report(output_dir)
    build_new_hire_checklist(output_dir)
    build_office_move_plan(output_dir)
    build_invoice_dispute_letter(output_dir)
    build_annual_leave_summary(output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
