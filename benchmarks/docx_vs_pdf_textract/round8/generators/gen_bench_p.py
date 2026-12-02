#!/usr/bin/env python3
"""Generate realistic business .docx benchmark files with exact ground-truth JSON."""

import json
import os
import sys

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
UNCHECKED_GLYPH = "\u2610"
CHECKED_GLYPH = "\u2612"


def _set_rfonts(rpr, font_name):
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
        rfonts.set(qn(attr), font_name)


def configure_style_font(
    style,
    font_name,
    size_pt=None,
    bold=None,
    italic=None,
    color_rgb=None,
    space_before=None,
    space_after=None,
    keep_with_next=None,
):
    style.font.name = font_name
    if size_pt is not None:
        style.font.size = Pt(size_pt)
    if bold is not None:
        style.font.bold = bold
    if italic is not None:
        style.font.italic = italic
    if color_rgb is not None:
        style.font.color.rgb = RGBColor(*color_rgb)

    rpr = style.element.find(qn("w:rPr"))
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        style.element.append(rpr)
    _set_rfonts(rpr, font_name)

    pf = style.paragraph_format
    if space_before is not None:
        pf.space_before = Pt(space_before)
    if space_after is not None:
        pf.space_after = Pt(space_after)
    if keep_with_next is not None:
        pf.keep_with_next = keep_with_next


def set_run_font(run, font_name, size_pt=None, bold=None, italic=None, color_rgb=None):
    run.font.name = font_name
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color_rgb is not None:
        run.font.color.rgb = RGBColor(*color_rgb)
    rpr = run._r.find(qn("w:rPr"))
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        run._r.insert(0, rpr)
    _set_rfonts(rpr, font_name)


def _insert_tblpr_child(tblpr, elem, before_tags):
    for tag in before_tags:
        anchor = tblpr.find(qn(tag))
        if anchor is not None:
            tblpr.insert(list(tblpr).index(anchor), elem)
            return
    tblpr.append(elem)


def set_table_cell_margins(table, top=70, bottom=70, left=110, right=110):
    tblpr = table._tbl.tblPr
    for old in tblpr.findall(qn("w:tblCellMar")):
        tblpr.remove(old)
    mar = parse_xml(
        f'<w:tblCellMar xmlns:w="{W_NS}">'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f"</w:tblCellMar>"
    )
    _insert_tblpr_child(tblpr, mar, ("w:tblLook",))


def set_table_borderless(table):
    tblpr = table._tbl.tblPr
    for old in tblpr.findall(qn("w:tblBorders")):
        tblpr.remove(old)
    borders = parse_xml(
        f'<w:tblBorders xmlns:w="{W_NS}">'
        '<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        "</w:tblBorders>"
    )
    _insert_tblpr_child(tblpr, borders, ("w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook"))


def set_cell_shading(cell, fill_hex):
    tc = cell._tc
    tcpr = tc.find(qn("w:tcPr"))
    if tcpr is None:
        tcpr = OxmlElement("w:tcPr")
        tc.insert(0, tcpr)
    for old in tcpr.findall(qn("w:shd")):
        tcpr.remove(old)
    shd = parse_xml(
        f'<w:shd xmlns:w="{W_NS}" w:val="clear" w:color="auto" w:fill="{fill_hex}"/>'
    )
    for tag in ("w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign"):
        anchor = tcpr.find(qn(tag))
        if anchor is not None:
            tcpr.insert(list(tcpr).index(anchor), shd)
            return
    tcpr.append(shd)


def set_row_properties(row, is_header=False, cant_split=True):
    tr = row._tr
    trpr = tr.find(qn("w:trPr"))
    if trpr is None:
        trpr = OxmlElement("w:trPr")
        tr.insert(0, trpr)
    if cant_split and trpr.find(qn("w:cantSplit")) is None:
        trpr.append(OxmlElement("w:cantSplit"))
    if is_header and trpr.find(qn("w:tblHeader")) is None:
        trpr.append(OxmlElement("w:tblHeader"))


def _strip_checkboxes(text):
    return text.replace(UNCHECKED_GLYPH, "").replace(CHECKED_GLYPH, "").strip()


class DocBuilder:
    """Builds a .docx document and its matching ground-truth structure together."""

    def __init__(self, name, font_name="Calibri", margin_in=0.8):
        self.name = name
        self.font_name = font_name
        self.doc = docx.Document()

        section = self.doc.sections[0]
        section.page_width = Inches(8.5)
        section.page_height = Inches(11.0)
        section.top_margin = Inches(margin_in)
        section.bottom_margin = Inches(margin_in)
        section.left_margin = Inches(margin_in)
        section.right_margin = Inches(margin_in)

        configure_style_font(
            self.doc.styles["Normal"],
            font_name,
            size_pt=10.5,
            color_rgb=(30, 30, 30),
            space_before=0,
            space_after=5,
        )
        configure_style_font(
            self.doc.styles["Title"],
            font_name,
            size_pt=18,
            bold=True,
            color_rgb=(20, 48, 84),
            space_before=0,
            space_after=10,
            keep_with_next=True,
        )
        configure_style_font(
            self.doc.styles["Heading 1"],
            font_name,
            size_pt=13,
            bold=True,
            color_rgb=(25, 60, 102),
            space_before=12,
            space_after=5,
            keep_with_next=True,
        )
        configure_style_font(
            self.doc.styles["Heading 2"],
            font_name,
            size_pt=11,
            bold=True,
            color_rgb=(45, 75, 115),
            space_before=8,
            space_after=3,
            keep_with_next=True,
        )
        configure_style_font(
            self.doc.styles["List Bullet"],
            font_name,
            size_pt=10.5,
            color_rgb=(30, 30, 30),
            space_before=0,
            space_after=3,
        )
        configure_style_font(
            self.doc.styles["List Number"],
            font_name,
            size_pt=10.5,
            color_rgb=(30, 30, 30),
            space_before=0,
            space_after=4,
        )

        self.headings = []
        self.list_items = []
        self.tables = []
        self.checkboxes = []
        self._numbered_counter = 0

    def _record_checkboxes_in_text(self, text, in_table):
        for ch in text:
            if ch == CHECKED_GLYPH:
                self.checkboxes.append(
                    {"checked": True, "in_table": in_table, "kind": "glyph"}
                )
            elif ch == UNCHECKED_GLYPH:
                self.checkboxes.append(
                    {"checked": False, "in_table": in_table, "kind": "glyph"}
                )

    def add_title(self, text):
        p = self.doc.add_paragraph(style="Title")
        run = p.add_run(text)
        set_run_font(run, self.font_name, size_pt=18, bold=True, color_rgb=(20, 48, 84))
        self.headings.append({"text": text, "level": 0})
        return p

    def add_heading(self, text, level=1):
        style_name = f"Heading {level}"
        p = self.doc.add_paragraph(style=style_name)
        size_pt = 13 if level == 1 else 11
        color = (25, 60, 102) if level == 1 else (45, 75, 115)
        run = p.add_run(text)
        set_run_font(run, self.font_name, size_pt=size_pt, bold=True, color_rgb=color)
        self.headings.append({"text": text, "level": level})
        return p

    def add_paragraph(self, text, italic=False, space_before=0, space_after=5, keep_with_next=False):
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.keep_with_next = keep_with_next
        run = p.add_run(text)
        set_run_font(run, self.font_name, size_pt=10.5, italic=italic)
        self._record_checkboxes_in_text(text, in_table=False)
        return p

    def add_label_value(self, label, value, space_after=3):
        p = self.doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after)
        r_label = p.add_run(f"{label}: ")
        set_run_font(r_label, self.font_name, size_pt=10.5, bold=True)
        r_val = p.add_run(value)
        set_run_font(r_val, self.font_name, size_pt=10.5, bold=False)
        self._record_checkboxes_in_text(f"{label}: {value}", in_table=False)
        return p

    def add_bullet_list(self, items):
        for text in items:
            p = self.doc.add_paragraph(style="List Bullet")
            run = p.add_run(text)
            set_run_font(run, self.font_name, size_pt=10.5)
            self.list_items.append({"text": text, "label": None})
            self._record_checkboxes_in_text(text, in_table=False)

    def add_numbered_list(self, items):
        for text in items:
            self._numbered_counter += 1
            p = self.doc.add_paragraph(style="List Number")
            run = p.add_run(text)
            set_run_font(run, self.font_name, size_pt=10.5)
            self.list_items.append({"text": text, "label": f"{self._numbered_counter}."})
            self._record_checkboxes_in_text(text, in_table=False)

    def add_table(
        self,
        rows,
        col_widths,
        header_rows=1,
        caption=None,
        merges=None,
        bordered=True,
        header_fill=None,
        bold_header=True,
        bold_col0=False,
        bold_rows=None,
        col_alignments=None,
        cell_alignments=None,
        font_size_pt=9.5,
    ):
        """Add a Word table and record its exact logical grid, merges, and checkboxes.

        rows: list of lists of cell values (str, list[str] for multi-paragraph, or None for covered cells).
        merges: list of [row, col, row_span, col_span] (0-based).
        """
        merges = merges or []
        bold_rows = set(bold_rows or [])
        col_alignments = col_alignments or {}
        cell_alignments = cell_alignments or {}

        if caption is not None:
            p_cap = self.doc.add_paragraph(style="Normal")
            p_cap.paragraph_format.space_before = Pt(6)
            p_cap.paragraph_format.space_after = Pt(3)
            p_cap.paragraph_format.keep_with_next = True
            r_cap = p_cap.add_run(caption)
            set_run_font(
                r_cap,
                self.font_name,
                size_pt=10,
                bold=False,
                italic=True,
                color_rgb=(60, 60, 60),
            )

        nrows = len(rows)
        ncols = len(col_widths)
        table = self.doc.add_table(rows=nrows, cols=ncols)
        table.alignment = WD_TABLE_ALIGNMENT.LEFT
        table.autofit = False

        if bordered:
            table.style = "Table Grid"
        else:
            set_table_borderless(table)

        set_table_cell_margins(table, top=65, bottom=65, left=100, right=100)

        for c, width_in in enumerate(col_widths):
            table.columns[c].width = Inches(width_in)
            for r in range(nrows):
                table.cell(r, c).width = Inches(width_in)

        covered = set()
        merge_spans = {}
        for r0, c0, rspan, cspan in merges:
            merge_spans[(r0, c0)] = (rspan, cspan)
            table.cell(r0, c0).merge(table.cell(r0 + rspan - 1, c0 + cspan - 1))
            for rr in range(r0, r0 + rspan):
                for cc in range(c0, c0 + cspan):
                    if (rr, cc) != (r0, c0):
                        covered.add((rr, cc))

        truth_cells = [[None for _ in range(ncols)] for _ in range(nrows)]

        for r in range(nrows):
            set_row_properties(table.rows[r], is_header=(r < header_rows), cant_split=True)
            for c in range(ncols):
                if (r, c) in covered:
                    truth_cells[r][c] = None
                    continue

                cell = table.cell(r, c)
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

                if (r, c) in merge_spans:
                    _, cspan = merge_spans[(r, c)]
                    cell.width = Inches(sum(col_widths[c : c + cspan]))

                if r < header_rows and header_fill:
                    set_cell_shading(cell, header_fill)

                raw_val = rows[r][c]
                if raw_val is None:
                    paras = [""]
                elif isinstance(raw_val, (list, tuple)):
                    paras = list(raw_val)
                else:
                    paras = [str(raw_val)]

                is_bold = (
                    (r < header_rows and bold_header)
                    or (bold_col0 and c == 0)
                    or (r in bold_rows)
                )
                align = cell_alignments.get(
                    (r, c),
                    col_alignments.get(c, WD_ALIGN_PARAGRAPH.LEFT),
                )

                cleaned_paras = []
                for idx, para_text in enumerate(paras):
                    p = cell.paragraphs[0] if idx == 0 else cell.add_paragraph()
                    p.alignment = align
                    p.paragraph_format.space_before = Pt(0)
                    p.paragraph_format.space_after = Pt(0)

                    is_checkbox_only = para_text in (UNCHECKED_GLYPH, CHECKED_GLYPH)
                    run = p.add_run(para_text)
                    set_run_font(
                        run,
                        self.font_name,
                        size_pt=12 if is_checkbox_only else font_size_pt,
                        bold=False if is_checkbox_only else is_bold,
                        color_rgb=(20, 20, 20),
                    )
                    self._record_checkboxes_in_text(para_text, in_table=True)
                    cleaned = _strip_checkboxes(para_text)
                    if cleaned:
                        cleaned_paras.append(cleaned)

                truth_cells[r][c] = " ".join(cleaned_paras)

        spacer = self.doc.add_paragraph(style="Normal")
        spacer.paragraph_format.space_before = Pt(0)
        spacer.paragraph_format.space_after = Pt(4)

        self.tables.append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": [list(m) for m in merges],
            }
        )
        return table

    def save(self, output_dir):
        docx_path = os.path.join(output_dir, f"{self.name}.docx")
        truth_path = os.path.join(output_dir, f"{self.name}.truth.json")

        self.doc.save(docx_path)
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


def build_warranty_claim_form(output_dir):
    customer_details = [
        ("Claim Reference", "WC-2025-04819"),
        ("Submission Date", "October 14, 2025"),
        ("Customer Name", "Margaret Ellen Dawson"),
        ("Company", "Northridge Architectural Studio LLC"),
        ("Email Address", "m.dawson@northridgearch.com"),
        ("Phone Number", "(503) 555-0194"),
        ("Return Address", "1420 NW Flanders Street, Suite 310, Portland, OR 97209"),
    ]

    products = [
        [
            "ProView 32-Inch 4K Studio Monitor (PV-3200U)",
            "PV32-2409-88412",
            "March 18, 2024",
            "Cascade Business Electronics",
        ],
        [
            "ThunderDock Pro 140W USB-C Hub (TD-140)",
            "TD14-2408-51904",
            "March 18, 2024",
            "Cascade Business Electronics",
        ],
        [
            "180W Original External AC Power Supply (PS-180B)",
            "PS18-2408-77320",
            "March 18, 2024",
            "Cascade Business Electronics",
        ],
    ]

    # (symptom, is_yes)
    defect_items = [
        ("Display fails to power on after sleep mode without unplugging AC power", True),
        ("Intermittent screen flickering or complete video signal dropout", True),
        ("USB-C upstream port fails to deliver charging power to host laptop", False),
        ("Audible high-pitched buzzing or electrical hum during normal operation", False),
        ("Excessive chassis heat or thermal shutdown within 30 minutes of use", True),
        ("Visible impact cracks, bent connectors, or liquid exposure", False),
        ("On-screen menu buttons or power indicator LED fail to respond", False),
        ("Issue persists after factory reset, cable swap, and firmware update", True),
    ]

    declaration_text = (
        "I hereby declare that the hardware listed above was purchased from an authorized "
        "retailer, has been operated solely under standard indoor office conditions, and "
        "has not been subjected to unauthorized repair, modification, or accidental damage. "
        "I confirm that all statements and symptom selections in this warranty claim form "
        "are accurate to the best of my knowledge, and I authorize the service center to "
        "inspect, diagnose, and repair or replace the covered units under the terms of the "
        "three-year commercial limited warranty."
    )

    builder = DocBuilder("warranty_claim_form", font_name="Arial", margin_in=0.8)
    builder.add_title("Commercial Hardware Warranty Claim Form")

    builder.add_heading("Customer Details", level=1)
    for label, value in customer_details:
        builder.add_label_value(label, value)

    builder.add_heading("Covered Products", level=1)
    builder.add_paragraph(
        "Complete the product identification table below for every serial-numbered item "
        "returned under this warranty claim."
    )
    builder.add_table(
        rows=[["Product", "Serial No.", "Purchase date", "Retailer"]] + products,
        col_widths=[2.5, 1.4, 1.2, 1.8],
        header_rows=1,
        caption="Table 1: Products Submitted for Warranty Evaluation",
        bordered=True,
        bold_header=True,
    )

    builder.add_heading("Defect Symptom Checklist", level=1)
    builder.add_paragraph(
        "Indicate whether each reported symptom was observed during troubleshooting "
        "prior to shipment."
    )
    checklist_rows = [["Symptom", "Yes", "No"]]
    for symptom, is_yes in defect_items:
        yes_mark = CHECKED_GLYPH if is_yes else UNCHECKED_GLYPH
        no_mark = UNCHECKED_GLYPH if is_yes else CHECKED_GLYPH
        checklist_rows.append([symptom, yes_mark, no_mark])

    builder.add_table(
        rows=checklist_rows,
        col_widths=[5.3, 0.8, 0.8],
        header_rows=1,
        caption="Table 2: Observed Hardware Defect Symptoms",
        bordered=True,
        bold_header=True,
        col_alignments={
            0: WD_ALIGN_PARAGRAPH.LEFT,
            1: WD_ALIGN_PARAGRAPH.CENTER,
            2: WD_ALIGN_PARAGRAPH.CENTER,
        },
    )

    builder.add_heading("Customer Declaration", level=1)
    builder.add_paragraph(declaration_text, space_after=14)
    builder.add_paragraph("Signature: ____________  Date: ________", space_before=6, space_after=4)

    builder.save(output_dir)


def build_quarterly_kpi_report(output_dir):
    quarterly_rev_m = [14.2, 15.1, 16.0, 17.5]
    total_rev_m = sum(quarterly_rev_m)  # 62.8
    new_accounts = [42, 48, 53, 61]
    total_accounts = sum(new_accounts)  # 204

    kpi_rows = [
        ["KPI", "Q1", "Q2", "Q3", "Q4", "Target"],
        ["Quarterly Revenue ($M)"] + [f"{v:.1f}" for v in quarterly_rev_m] + ["16.5"],
        ["Gross Margin (%)", "68.4%", "69.1%", "70.2%", "71.0%", "70.0%"],
        ["Operating Margin (%)", "18.5%", "19.2%", "20.8%", "22.1%", "20.0%"],
        ["New Enterprise Accounts"] + [str(v) for v in new_accounts] + ["55"],
        ["Net Revenue Retention (%)", "112.0%", "113.5%", "114.2%", "115.8%", "114.0%"],
        ["Quarterly Churn Rate (%)", "2.4%", "2.1%", "1.9%", "1.7%", "2.0%"],
        ["Avg. Ticket Resolution (hrs)", "6.8", "6.1", "5.4", "4.9", "5.5"],
        ["Employee Engagement Score", "78", "80", "82", "84", "82"],
    ]

    # Regional data in $K; current revenue totals 62,800 ($62.8M)
    regional_data = [
        ("North America", "Core Platform", 18400, 21400, 5136.0),
        ("North America", "Managed Services", 10000, 11200, 1904.0),
        ("Europe", "Core Platform", 11200, 12800, 2688.0),
        ("Europe", "Managed Services", 5800, 6400, 992.0),
        ("Asia-Pacific", "Core Platform", 6100, 7500, 1500.0),
        ("Asia-Pacific", "Managed Services", 3000, 3500, 507.5),
    ]

    total_prior_k = sum(item[2] for item in regional_data)
    total_curr_k = sum(item[3] for item in regional_data)
    total_op_inc_k = sum(item[4] for item in regional_data)
    total_yoy_pct = (total_curr_k - total_prior_k) / total_prior_k * 100.0
    total_margin_pct = total_op_inc_k / total_curr_k * 100.0

    na_curr_k = sum(item[3] for item in regional_data if item[0] == "North America")
    apac_core_yoy = (7500 - 6100) / 6100 * 100.0

    regional_rows = [
        ["Region", "Business Line", "FY 2025 Revenue ($K)", "YoY Growth", "Operating Margin"]
    ]
    regional_merges = []
    for idx, (region, segment, prior_k, curr_k, op_inc_k) in enumerate(regional_data):
        row_idx = idx + 1
        yoy_pct = (curr_k - prior_k) / prior_k * 100.0
        margin_pct = op_inc_k / curr_k * 100.0
        is_first_in_region = idx % 2 == 0
        if is_first_in_region:
            regional_merges.append([row_idx, 0, 2, 1])
            region_cell = region
        else:
            region_cell = None
        regional_rows.append(
            [
                region_cell,
                segment,
                f"{curr_k:,}",
                f"+{yoy_pct:.1f}%",
                f"{margin_pct:.1f}%",
            ]
        )

    regional_rows.append(
        [
            "Total",
            "All Business Lines",
            f"{total_curr_k:,}",
            f"+{total_yoy_pct:.1f}%",
            f"{total_margin_pct:.1f}%",
        ]
    )

    highlights = [
        (
            f"Full-year revenue reached ${total_rev_m:.1f}M (${total_curr_k:,}K), representing "
            f"+{total_yoy_pct:.1f}% year-over-year growth with Q4 closing at "
            f"${quarterly_rev_m[3]:.1f}M against the $16.5M target."
        ),
        (
            "Gross margin expanded steadily from 68.4% in Q1 to 71.0% in Q4, driven by "
            "cloud infrastructure optimization and lower third-party licensing costs."
        ),
        (
            f"Enterprise sales added {total_accounts} new accounts across FY 2025, lifting "
            "net revenue retention from 112.0% to 115.8%."
        ),
        (
            "Customer support modernization cut average ticket resolution time from 6.8 hours "
            "to 4.9 hours while lowering quarterly churn to 1.7%."
        ),
        (
            f"North America remained the largest contributor at ${na_curr_k:,}K, while "
            f"Asia-Pacific Core Platform delivered the fastest expansion at +{apac_core_yoy:.1f}%."
        ),
    ]

    builder = DocBuilder("quarterly_kpi_report", font_name="Calibri", margin_in=0.8)
    builder.add_title("FY 2025 Quarterly KPI Performance Report")

    builder.add_heading("Executive Overview", level=1)
    builder.add_paragraph(
        f"Meridian Cloud Systems closed FY 2025 with ${total_rev_m:.1f}M in total revenue, "
        f"exceeding its fourth-quarter benchmark on all eight tracked operational and "
        f"financial indicators. Disciplined cost management paired with enterprise expansion "
        f"lifted full-year consolidated operating margin to {total_margin_pct:.1f}%."
    )
    builder.add_paragraph(
        "This report summarizes quarterly company-wide KPI progression against target "
        "benchmarks, highlights key operational drivers, and breaks down full-year "
        "financial results across North America, Europe, and Asia-Pacific."
    )

    builder.add_heading("Company-Wide KPI Performance", level=1)
    builder.add_heading("Quarterly Metrics Against Target", level=2)
    builder.add_table(
        rows=kpi_rows,
        col_widths=[2.4, 0.9, 0.9, 0.9, 0.9, 0.9],
        header_rows=1,
        caption="Table 1: FY 2025 Quarterly Key Performance Indicators",
        bordered=True,
        bold_header=True,
        col_alignments={
            0: WD_ALIGN_PARAGRAPH.LEFT,
            1: WD_ALIGN_PARAGRAPH.RIGHT,
            2: WD_ALIGN_PARAGRAPH.RIGHT,
            3: WD_ALIGN_PARAGRAPH.RIGHT,
            4: WD_ALIGN_PARAGRAPH.RIGHT,
            5: WD_ALIGN_PARAGRAPH.RIGHT,
        },
    )

    builder.add_heading("Key Operational Highlights", level=2)
    builder.add_bullet_list(highlights)

    builder.add_heading("Regional Financial Performance", level=1)
    builder.add_heading("Revenue and Margin by Region and Business Line", level=2)
    builder.add_paragraph(
        "Core Platform subscriptions accounted for the majority of operating profit in "
        "every region, while Managed Services continued to support enterprise onboarding "
        "and multi-year contract renewals."
    )
    builder.add_table(
        rows=regional_rows,
        col_widths=[1.4, 1.6, 1.5, 1.1, 1.3],
        header_rows=1,
        caption="Table 2: FY 2025 Regional Revenue, Growth, and Operating Margin",
        merges=regional_merges,
        bordered=True,
        bold_header=True,
        bold_rows=[len(regional_rows) - 1],
        col_alignments={
            0: WD_ALIGN_PARAGRAPH.LEFT,
            1: WD_ALIGN_PARAGRAPH.LEFT,
            2: WD_ALIGN_PARAGRAPH.RIGHT,
            3: WD_ALIGN_PARAGRAPH.RIGHT,
            4: WD_ALIGN_PARAGRAPH.RIGHT,
        },
    )

    builder.add_heading("FY 2026 Strategic Priorities", level=1)
    builder.add_paragraph(
        "Entering FY 2026, leadership will allocate incremental engineering capacity to "
        "automated deployment tooling in Asia-Pacific and European regulatory compliance "
        "modules. Management expects quarterly revenue to cross $19.0M by Q2 2026 while "
        "holding gross margin above 71.0%."
    )
    builder.add_paragraph(
        "Customer success teams will focus on converting Managed Services engagements "
        "into multi-year Core Platform expansions, targeting a full-year net revenue "
        "retention rate of at least 116.0% and quarterly churn below 1.6%."
    )

    builder.save(output_dir)


def build_catering_order(output_dir):
    event_details = [
        ("Order Number", "CAT-2025-1108"),
        ("Client Organization", "Harborview Financial Partners"),
        ("Event Name", "Annual Client Advisory Luncheon"),
        ("Event Date and Time", "Thursday, November 13, 2025, 11:30 AM - 2:00 PM"),
        ("Venue", "Bayfront Conference Center, Room 4B, 210 Market Street"),
        ("On-Site Contact", "David Chen, Events Coordinator - (415) 555-0148"),
        ("Guaranteed Guest Count", "65 guests"),
    ]

    # (item, quantity, unit_price)
    menu_items = [
        ("Herb-Roasted Chicken Breast Entree Platter", 65, 24.00),
        ("Wild Mushroom Risotto (Vegetarian Option)", 15, 21.00),
        ("Seasonal Mixed Greens Salad Bowl (serves 10)", 7, 32.00),
        ("Artisan Sourdough Roll Basket with Whipped Butter", 7, 18.00),
        ("Assorted Miniature Pastries and Fruit Tarts (dozen)", 6, 42.00),
        ("Freshly Brewed Coffee and Hot Tea Service (per guest)", 65, 4.50),
        ("Chilled Sparkling Water and Citrus Carafes (set of 10)", 7, 15.00),
    ]

    menu_rows = [["Item", "Quantity", "Unit price", "Total"]]
    grand_total = 0.0
    for item_name, qty, unit_price in menu_items:
        line_total = qty * unit_price
        grand_total += line_total
        menu_rows.append(
            [
                item_name,
                str(qty),
                f"${unit_price:,.2f}",
                f"${line_total:,.2f}",
            ]
        )

    grand_total_row_idx = len(menu_rows)
    menu_rows.append(["Grand total", None, None, f"${grand_total:,.2f}"])

    delivery_instructions = [
        (
            "Check in at the South Loading Dock off Spear Street no later than 10:30 AM "
            "and present order number CAT-2025-1108 to building security."
        ),
        (
            "Use Freight Elevator B to move insulated food warmers, chafing stands, and "
            "beverage carts directly to the fourth floor."
        ),
        (
            "Arrange two parallel buffet stations along the north wall of Room 4B with "
            "vegetarian entrees and allergen cards clearly separated."
        ),
        (
            "Confirm final table placement and coffee station readiness with David Chen "
            "at least 20 minutes before guests arrive at 11:30 AM."
        ),
        (
            "Return at 2:30 PM to clear chafing dishes, serving utensils, linens, and "
            "empty beverage carafes after the luncheon concludes."
        ),
    ]

    builder = DocBuilder("catering_order", font_name="Cambria", margin_in=0.7)
    builder.add_title("Corporate Catering Order Confirmation")

    for label, value in event_details:
        builder.add_label_value(label, value, space_after=2)

    builder.add_table(
        rows=menu_rows,
        col_widths=[3.7, 0.9, 1.2, 1.3],
        header_rows=1,
        caption="Table 1: Catering Menu Items and Pricing",
        merges=[[grand_total_row_idx, 0, 1, 3]],
        bordered=True,
        bold_header=True,
        bold_rows=[grand_total_row_idx],
        col_alignments={
            0: WD_ALIGN_PARAGRAPH.LEFT,
            1: WD_ALIGN_PARAGRAPH.RIGHT,
            2: WD_ALIGN_PARAGRAPH.RIGHT,
            3: WD_ALIGN_PARAGRAPH.RIGHT,
        },
        cell_alignments={(grand_total_row_idx, 0): WD_ALIGN_PARAGRAPH.RIGHT},
        font_size_pt=9.5,
    )

    builder.add_heading("Delivery and Setup Instructions", level=1)
    builder.add_numbered_list(delivery_instructions)

    builder.save(output_dir)


def build_it_change_request(output_dir):
    change_details = [
        ["Change ID", "CHG-2025-0842"],
        ["Change Title", "Upgrade Billing Database Cluster from PostgreSQL 15.6 to 16.4"],
        ["Change Category", "Normal - Standard CAB Approval Required"],
        ["Priority / Risk Level", "High Priority / Medium Risk"],
        ["Requested By", "Priya Nair, Principal Infrastructure Engineer"],
        ["Implementation Owner", "Marcus Vance, Senior Database Administrator"],
        ["Scheduled Window", "Saturday, November 22, 2025, 01:00 - 03:30 UTC"],
        ["Estimated Duration", "150 minutes (including 45-minute validation buffer)"],
        ["Target Environment", "Production (us-east-1 primary and us-west-2 standby)"],
        ["Linked Ticket", "INFRA-4419 (security patching and query planner upgrade)"],
    ]

    impact_rows = [
        ["System", "Impact", "Downtime", "Owner"],
        [
            "Billing Core API",
            "Read-only mode during cutover; new invoice generation paused",
            "25 minutes",
            "Hannah Brooks",
        ],
        [
            "Customer Self-Service Portal",
            "Invoice downloads and payment method updates temporarily unavailable",
            "25 minutes",
            "Daniel Okafor",
        ],
        [
            "Subscription Renewal Worker",
            "Scheduled batch jobs deferred until post-upgrade checks pass",
            "40 minutes",
            "Priya Nair",
        ],
        [
            "ERP Financial Sync",
            "Nightly ledger export queued in message broker without data loss",
            "0 minutes (queued)",
            "Rachel Lindholm",
        ],
        [
            "Analytics Warehouse ETL",
            "Incremental replication paused; automatic catch-up after cutover",
            "35 minutes",
            "Kevin Morales",
        ],
        [
            "Public Marketing Website",
            "No dependency on billing database; service unaffected",
            "0 minutes",
            "Sophia Park",
        ],
    ]

    rollback_steps = [
        (
            "Halt application traffic to the PostgreSQL 16.4 target cluster by switching "
            "the PgBouncer virtual endpoint into maintenance mode."
        ),
        (
            "Confirm that the pre-cutover PostgreSQL 15.6 primary instance remains online "
            "and has accepted zero write transactions since quiesce."
        ),
        (
            "Repoint the PgBouncer upstream host configuration and internal DNS record "
            "billing-db.internal back to the PostgreSQL 15.6 primary."
        ),
        (
            "Flush stale connection pools across all Billing Core API pods and verify "
            "healthy database handshakes on the restored primary."
        ),
        (
            "Replay queued webhook notifications and pending invoice jobs captured during "
            "the failed cutover from the dead-letter queue."
        ),
        (
            "Execute the automated billing smoke-test suite and notify the Change Advisory "
            "Board and on-call incident channel once normal operation is restored."
        ),
    ]

    approvals_rows = [
        ["Role", "Approver Name", "Signature", "Date"],
        ["Change Owner", "Priya Nair", "________________", "________"],
        ["Database Engineering Lead", "Marcus Vance", "________________", "________"],
        ["Security and Compliance", "Elena Rostova", "________________", "________"],
        ["CAB Chair", "Thomas Gallagher", "________________", "________"],
    ]

    builder = DocBuilder("it_change_request", font_name="Calibri", margin_in=0.8)
    builder.add_title("IT Production Change Request")

    builder.add_heading("Change Overview", level=1)
    builder.add_paragraph(
        "This change migrates the production billing database cluster from PostgreSQL 15.6 "
        "to PostgreSQL 16.4 using logical replication cutover. Pre-upgrade dry runs were "
        "completed in staging on November 15, 2025 with zero schema compatibility errors."
    )
    builder.add_table(
        rows=change_details,
        col_widths=[2.1, 4.8],
        header_rows=0,
        caption=None,
        bordered=True,
        bold_col0=True,
    )

    builder.add_heading("Impact Assessment", level=1)
    builder.add_paragraph(
        "Customer-facing billing writes will be paused briefly during the logical slot "
        "switchover. Asynchronous downstream consumers will buffer events safely until "
        "replication resumes."
    )
    builder.add_table(
        rows=impact_rows,
        col_widths=[1.7, 2.8, 1.2, 1.2],
        header_rows=1,
        caption="Table 1: Downstream System Impact and Expected Downtime",
        bordered=True,
        header_fill="D9E2F3",
        bold_header=True,
    )

    builder.add_heading("Validation and Go/No-Go Criteria", level=1)
    builder.add_paragraph(
        "Immediately after cutover, the database engineering team will verify row-count "
        "checksums across the twelve core billing tables, confirm standby replication lag "
        "remains under 2 seconds, and validate that p95 checkout query latency stays below "
        "45 milliseconds. If any check fails by 02:30 UTC, the rollback plan will be "
        "triggered immediately."
    )

    builder.add_heading("Rollback Plan", level=1)
    builder.add_paragraph(
        "Execute the following steps in strict order if rollback criteria are met during "
        "the maintenance window:"
    )
    builder.add_numbered_list(rollback_steps)

    builder.add_heading("Change Approvals", level=1)
    builder.add_paragraph(
        "All required technical and governance approvals must be signed before Friday, "
        "November 21, 2025 at 17:00 UTC."
    )
    builder.add_table(
        rows=approvals_rows,
        col_widths=[1.9, 1.8, 2.0, 1.2],
        header_rows=1,
        caption=None,
        bordered=True,
        header_fill="EDEDED",
        bold_header=True,
    )

    builder.save(output_dir)


def build_student_progress_report(output_dir):
    student_details = [
        ["Student Name", "Lucas Benjamin Morales"],
        ["Student ID", "STD-2025-07314"],
        ["Grade Level", "Grade 10 (Sophomore)"],
        ["Academic Year", "2024-2025 (Final Cumulative Report)"],
        ["Homeroom Advisor", "Ms. Katherine Albright"],
        ["Attendance Record", "176 / 180 days present (97.8%)"],
    ]

    # (subject, term1, term2, term3)
    subject_scores = [
        ("English Literature", 87, 90, 93),
        ("Algebra II", 84, 86, 91),
        ("Chemistry", 88, 91, 91),
        ("World History", 92, 94, 93),
        ("Spanish III", 81, 84, 87),
        ("Computer Science", 95, 96, 97),
        ("Studio Art", 89, 88, 90),
        ("Physical Education", 94, 95, 96),
        ("Economics Foundations", 85, 88, 91),
        ("Concert Band", 91, 92, 93),
    ]

    grades_rows = [["Subject", "Term 1", "Term 2", "Term 3", "Average"]]
    score_lookup = {}
    all_averages = []
    for subject, t1, t2, t3 in subject_scores:
        avg = (t1 + t2 + t3) / 3.0
        all_averages.append(avg)
        score_lookup[subject] = (t1, t2, t3, avg)
        grades_rows.append([subject, str(t1), str(t2), str(t3), f"{avg:.1f}"])

    overall_avg = sum(all_averages) / len(all_averages)
    eng = score_lookup["English Literature"]
    alg = score_lookup["Algebra II"]
    cs = score_lookup["Computer Science"]
    spa = score_lookup["Spanish III"]

    teacher_comments = [
        (
            "English Literature - Ms. Evelyn Cho",
            (
                f"Lucas demonstrated steady analytical growth throughout the year, raising "
                f"his term score from {eng[0]} in Term 1 to {eng[2]} in Term 3 for a "
                f"{eng[3]:.1f} average. His final comparative essay on twentieth-century "
                f"drama showed clear thesis structure and thoughtful textual evidence. "
                f"Continuing to revise rough drafts early will prepare him well for "
                f"upper-level composition."
            ),
        ),
        (
            "Algebra II - Mr. Robert Henderson",
            (
                f"Lucas showed strong determination in Algebra II, improving from {alg[0]} "
                f"to {alg[2]} across the three terms ({alg[3]:.1f} average). After attending "
                f"weekly review sessions in Term 2, his accuracy on logarithmic functions "
                f"and matrix systems increased substantially. He is ready to advance into "
                f"Honors Pre-Calculus next fall."
            ),
        ),
        (
            "Computer Science - Dr. Amira Patel",
            (
                f"With a {cs[3]:.1f} cumulative average ({cs[0]}, {cs[1]}, and {cs[2]}), "
                f"Lucas consistently produced clean, well-documented Python programs. He "
                f"led his lab group during the Term 3 data structures capstone and helped "
                f"classmates debug recursive algorithms with patience and clarity."
            ),
        ),
        (
            "Spanish III - Ms. Carla Mendez",
            (
                f"Lucas improved steadily from {spa[0]} in Term 1 to {spa[2]} in Term 3 "
                f"({spa[3]:.1f} average). His reading comprehension and verb conjugation "
                f"accuracy are solid, and his spoken fluency improved markedly during "
                f"partner dialogues in the spring."
            ),
        ),
    ]

    goals = [
        "Maintain an overall academic average above 90.0 while transitioning into Honors Pre-Calculus and AP English Language.",
        "Practice spoken Spanish for at least 20 minutes three times per week over the summer to build conversational speed.",
        "Join the school programming team next semester to apply Python algorithm skills in regional competitions.",
        "Draft outline checkpoints one week ahead of major humanities essays to allow time for peer and teacher feedback.",
        "Continue maintaining strong daily attendance and weekly assignment planning in Grade 11.",
    ]

    builder = DocBuilder("student_progress_report", font_name="Times New Roman", margin_in=0.8)
    builder.add_title("Academic Student Progress Report")

    builder.add_table(
        rows=student_details,
        col_widths=[2.0, 4.9],
        header_rows=0,
        caption=None,
        bordered=False,
        bold_col0=True,
        font_size_pt=10.5,
    )

    builder.add_heading("Academic Performance Summary", level=1)
    builder.add_paragraph(
        f"Lucas completed Grade 10 with a cumulative ten-subject average of "
        f"{overall_avg:.1f}, showing consistent upward momentum across all three grading "
        f"terms."
    )
    builder.add_table(
        rows=grades_rows,
        col_widths=[2.9, 1.0, 1.0, 1.0, 1.0],
        header_rows=1,
        caption="Table 1: Subject Grades by Term (100-Point Scale)",
        bordered=True,
        bold_header=True,
        col_alignments={
            0: WD_ALIGN_PARAGRAPH.LEFT,
            1: WD_ALIGN_PARAGRAPH.RIGHT,
            2: WD_ALIGN_PARAGRAPH.RIGHT,
            3: WD_ALIGN_PARAGRAPH.RIGHT,
            4: WD_ALIGN_PARAGRAPH.RIGHT,
        },
    )

    builder.add_heading("Teacher Comments", level=1)
    for heading_text, comment_text in teacher_comments:
        builder.add_heading(heading_text, level=2)
        builder.add_paragraph(comment_text)

    builder.add_heading("Goals for Next Academic Year", level=1)
    builder.add_bullet_list(goals)

    builder.save(output_dir)


def main():
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_bench_p.py OUTPUT_DIR\n")
        sys.exit(2)

    output_dir = sys.argv[1]
    os.makedirs(output_dir, exist_ok=True)

    build_warranty_claim_form(output_dir)
    build_quarterly_kpi_report(output_dir)
    build_catering_order(output_dir)
    build_it_change_request(output_dir)
    build_student_progress_report(output_dir)


if __name__ == "__main__":
    main()
