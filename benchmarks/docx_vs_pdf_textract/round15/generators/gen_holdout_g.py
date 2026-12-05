#!/usr/bin/env python3
"""Generate five realistic business PDF documents and their exact ground-truth JSON files."""

import json
import os
import sys

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

EXT = "pdf"


class HorizontalRuleFlowable(Flowable):
    """Draw a full-width horizontal rule."""

    def __init__(self, thickness=0.8, color=colors.HexColor("#444444")):
        super().__init__()
        self.thickness = thickness
        self.color = color
        self.width = 0
        self.height = thickness

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        self.height = self.thickness
        return self.width, self.height

    def draw(self):
        self.canv.saveState()
        self.canv.setStrokeColor(self.color)
        self.canv.setLineWidth(self.thickness)
        y = self.thickness / 2.0
        self.canv.line(0, y, self.width, y)
        self.canv.restoreState()


class UnderlinedHeading(Flowable):
    """Draw a heading paragraph underlined by a short horizontal rule."""

    def __init__(
        self,
        text,
        style,
        rule_width=64.0,
        rule_gap=4.0,
        rule_thickness=1.2,
        rule_color=colors.HexColor("#222222"),
    ):
        super().__init__()
        self.text = text
        self.style = style
        self.rule_width = rule_width
        self.rule_gap = rule_gap
        self.rule_thickness = rule_thickness
        self.rule_color = rule_color
        self.para = None
        self.para_h = 0.0

    def wrap(self, availWidth, availHeight):
        self.para = Paragraph(self.text, self.style)
        _, ph = self.para.wrap(availWidth, availHeight)
        self.para_h = ph
        self.width = availWidth
        self.height = ph + self.rule_gap + self.rule_thickness
        return self.width, self.height

    def draw(self):
        self.para.drawOn(self.canv, 0, self.rule_gap + self.rule_thickness)
        self.canv.saveState()
        self.canv.setStrokeColor(self.rule_color)
        self.canv.setLineWidth(self.rule_thickness)
        y = self.rule_thickness / 2.0
        self.canv.line(0, y, min(self.rule_width, self.width), y)
        self.canv.restoreState()


class TwoColumnFlowable(Flowable):
    """Render two lists of flowables side by side, with an optional center vertical rule."""

    def __init__(
        self,
        left_items,
        right_items,
        gap=28.0,
        draw_rule=False,
        rule_width=0.6,
        rule_color=colors.HexColor("#666666"),
    ):
        super().__init__()
        self.left_items = left_items
        self.right_items = right_items
        self.gap = gap
        self.draw_rule = draw_rule
        self.rule_width = rule_width
        self.rule_color = rule_color
        self.col_w = 0.0
        self.left_heights = []
        self.right_heights = []

    def wrap(self, availWidth, availHeight):
        self.col_w = (availWidth - self.gap) / 2.0
        self.left_heights = []
        left_total = 0.0
        for item in self.left_items:
            _, h = item.wrap(self.col_w, availHeight)
            self.left_heights.append(h)
            left_total += h

        self.right_heights = []
        right_total = 0.0
        for item in self.right_items:
            _, h = item.wrap(self.col_w, availHeight)
            self.right_heights.append(h)
            right_total += h

        self.width = availWidth
        self.height = max(left_total, right_total)
        return self.width, self.height

    def draw(self):
        y = self.height
        for item, h in zip(self.left_items, self.left_heights):
            y -= h
            item.drawOn(self.canv, 0, y)

        x_right = self.col_w + self.gap
        y = self.height
        for item, h in zip(self.right_items, self.right_heights):
            y -= h
            item.drawOn(self.canv, x_right, y)

        if self.draw_rule:
            self.canv.saveState()
            self.canv.setStrokeColor(self.rule_color)
            self.canv.setLineWidth(self.rule_width)
            x_mid = self.col_w + self.gap / 2.0
            self.canv.line(x_mid, 0, x_mid, self.height)
            self.canv.restoreState()


class TwoColumnFieldsFlowable(Flowable):
    """Draw 'Label: value' lines side by side in two columns with bold labels."""

    def __init__(
        self,
        rows,
        font_name="Helvetica",
        bold_font="Helvetica-Bold",
        font_size=9.5,
        row_height=22.0,
        gap=22.0,
        text_color=colors.HexColor("#111111"),
    ):
        super().__init__()
        self.rows = rows
        self.font_name = font_name
        self.bold_font = bold_font
        self.font_size = font_size
        self.row_height = row_height
        self.gap = gap
        self.text_color = text_color
        self.col_w = 0.0

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        self.col_w = (availWidth - self.gap) / 2.0
        self.height = len(self.rows) * self.row_height
        return self.width, self.height

    def draw(self):
        self.canv.saveState()
        self.canv.setFillColor(self.text_color)
        space_w = self.canv.stringWidth(" ", self.font_name, self.font_size)
        for row_idx, (left_pair, right_pair) in enumerate(self.rows):
            y_base = (
                self.height
                - (row_idx + 1) * self.row_height
                + (self.row_height - self.font_size) / 2.0
                + 1.5
            )
            for col_idx, (key, val) in enumerate((left_pair, right_pair)):
                x = 0.0 if col_idx == 0 else self.col_w + self.gap
                self.canv.setFont(self.bold_font, self.font_size)
                self.canv.drawString(x, y_base, key)
                key_w = self.canv.stringWidth(key, self.bold_font, self.font_size)
                self.canv.setFont(self.font_name, self.font_size)
                self.canv.drawString(x + key_w + space_w, y_base, val)
        self.canv.restoreState()


class ThreeColumnCheckboxesFlowable(Flowable):
    """Draw a grid of square checkboxes with crosses when checked and labels to the right."""

    def __init__(
        self,
        options,
        cols=3,
        box_size=9.0,
        font_name="Helvetica",
        font_size=9.5,
        row_height=22.0,
        color=colors.HexColor("#111111"),
    ):
        super().__init__()
        self.options = options
        self.cols = cols
        self.box_size = box_size
        self.font_name = font_name
        self.font_size = font_size
        self.row_height = row_height
        self.color = color
        self.col_w = 0.0

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        self.col_w = availWidth / float(self.cols)
        n_rows = (len(self.options) + self.cols - 1) // self.cols
        self.height = n_rows * self.row_height
        return self.width, self.height

    def draw(self):
        self.canv.saveState()
        self.canv.setStrokeColor(self.color)
        self.canv.setFillColor(self.color)
        for idx, opt in enumerate(self.options):
            row_idx = idx // self.cols
            col_idx = idx % self.cols
            x = col_idx * self.col_w
            y_box = (
                self.height
                - (row_idx + 1) * self.row_height
                + (self.row_height - self.box_size) / 2.0
            )
            self.canv.setLineWidth(0.85)
            self.canv.rect(x, y_box, self.box_size, self.box_size, stroke=1, fill=0)
            if opt["checked"]:
                pad = 1.6
                self.canv.setLineWidth(1.0)
                self.canv.line(
                    x + pad,
                    y_box + pad,
                    x + self.box_size - pad,
                    y_box + self.box_size - pad,
                )
                self.canv.line(
                    x + pad,
                    y_box + self.box_size - pad,
                    x + self.box_size - pad,
                    y_box + pad,
                )
            self.canv.setFont(self.font_name, self.font_size)
            self.canv.drawString(x + self.box_size + 5.5, y_box + 1.2, opt["label"])
        self.canv.restoreState()


class SignatureBlanksFlowable(Flowable):
    """Draw side-by-side form labels followed by horizontal fill-in lines (>= 100 pt)."""

    def __init__(
        self,
        items,
        font_name="Helvetica-Bold",
        font_size=9.5,
        gap_between=32.0,
        label_line_gap=6.0,
        height=28.0,
        color=colors.HexColor("#111111"),
    ):
        super().__init__()
        self.items = items
        self.font_name = font_name
        self.font_size = font_size
        self.gap_between = gap_between
        self.label_line_gap = label_line_gap
        self.height = height
        self.color = color

    def wrap(self, availWidth, availHeight):
        self.width = availWidth
        return self.width, self.height

    def draw(self):
        self.canv.saveState()
        self.canv.setFont(self.font_name, self.font_size)
        self.canv.setFillColor(self.color)
        self.canv.setStrokeColor(self.color)
        self.canv.setLineWidth(0.8)

        y_base = 8.0
        x = 0.0
        for label, line_len in self.items:
            self.canv.drawString(x, y_base, label)
            lw = self.canv.stringWidth(label, self.font_name, self.font_size)
            x_start = x + lw + self.label_line_gap
            x_end = x_start + line_len
            self.canv.line(x_start, y_base - 1.5, x_end, y_base - 1.5)
            x = x_end + self.gap_between
        self.canv.restoreState()


def make_table_data_and_truth(grid, header_rows, merges=None, caption=None):
    """Build synchronized ReportLab rows and ground-truth table metadata."""
    merges = merges or []
    truth_cells = [list(row) for row in grid]
    rl_rows = [list(row) for row in grid]
    for r, c, rs, cs in merges:
        for rr in range(r, r + rs):
            for cc in range(c, c + cs):
                if rr == r and cc == c:
                    continue
                truth_cells[rr][cc] = None
                rl_rows[rr][cc] = ""
    truth_table = {
        "caption": caption,
        "header_rows": header_rows,
        "cells": truth_cells,
        "merges": [list(m) for m in merges],
    }
    return rl_rows, truth_table


def write_truth(out_dir, name, headings, list_items, tables, checkboxes, fields):
    """Write <name>.truth.json with the exact required schema."""
    truth = {
        "document": f"{name}.{EXT}",
        "headings": headings,
        "list_items": list_items,
        "tables": tables,
        "checkboxes": checkboxes,
        "fields": fields,
    }
    path = os.path.join(out_dir, f"{name}.truth.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(truth, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def build_pdf(out_dir, name, pagesize, margins, story):
    """Build a deterministic PDF document with invariant=1."""
    left_m, right_m, top_m, bottom_m = margins
    path = os.path.join(out_dir, f"{name}.{EXT}")
    doc = SimpleDocTemplate(
        path,
        pagesize=pagesize,
        leftMargin=left_m,
        rightMargin=right_m,
        topMargin=top_m,
        bottomMargin=bottom_m,
        invariant=1,
    )
    doc.build(story)


def generate_fleet_fuel_log(out_dir):
    """1. fleet_fuel_log.pdf (2 pages): horizontal-rules-only multi-page table."""
    name = "fleet_fuel_log"
    title = "Northbridge Logistics Fleet Fuel Log - October 2026"
    intro = (
        "Monthly fuel purchase ledger for commercial delivery vehicles operating "
        "out of the Eastgate Distribution Depot."
    )
    headers = ["Date", "Vehicle", "Driver", "Litres", "Cost"]
    entries = [
        ("2026-10-01", "VAN-104", "Hannah Mercer", 54.20, 1.75),
        ("2026-10-02", "TRK-211", "David Okafor", 118.50, 1.80),
        ("2026-10-03", "UTE-087", "Priya Nair", 48.00, 1.75),
        ("2026-10-04", "VAN-109", "Tomasz Kowalski", 62.40, 1.75),
        ("2026-10-05", "TRK-214", "Claire Bennett", 132.00, 1.80),
        ("2026-10-06", "VAN-104", "Hannah Mercer", 51.80, 1.75),
        ("2026-10-07", "TRK-208", "Marcus Delgado", 124.60, 1.80),
        ("2026-10-08", "UTE-091", "Keiko Sato", 45.50, 1.76),
        ("2026-10-09", "VAN-112", "Samuel Boateng", 58.90, 1.76),
        ("2026-10-10", "TRK-211", "David Okafor", 115.00, 1.82),
        ("2026-10-12", "VAN-109", "Tomasz Kowalski", 60.20, 1.76),
        ("2026-10-13", "UTE-087", "Priya Nair", 49.40, 1.76),
        ("2026-10-14", "TRK-214", "Claire Bennett", 128.50, 1.82),
        ("2026-10-15", "VAN-104", "Hannah Mercer", 55.00, 1.78),
        ("2026-10-16", "TRK-208", "Marcus Delgado", 121.00, 1.82),
        ("2026-10-17", "UTE-091", "Keiko Sato", 46.80, 1.78),
        ("2026-10-19", "VAN-112", "Samuel Boateng", 61.50, 1.78),
        ("2026-10-20", "TRK-211", "David Okafor", 119.20, 1.84),
        ("2026-10-21", "VAN-109", "Tomasz Kowalski", 57.60, 1.78),
        ("2026-10-22", "UTE-087", "Priya Nair", 50.10, 1.80),
        ("2026-10-23", "TRK-214", "Claire Bennett", 134.40, 1.84),
        ("2026-10-24", "VAN-104", "Hannah Mercer", 53.70, 1.80),
        ("2026-10-26", "TRK-208", "Marcus Delgado", 126.00, 1.84),
        ("2026-10-27", "UTE-091", "Keiko Sato", 47.20, 1.80),
        ("2026-10-28", "VAN-112", "Samuel Boateng", 59.80, 1.80),
        ("2026-10-30", "TRK-211", "David Okafor", 116.50, 1.85),
    ]

    grid = [headers]
    for dt, veh, drv, litres, rate in entries:
        cost = round(litres * rate, 2)
        grid.append([dt, veh, drv, f"{litres:.2f}", f"${cost:.2f}"])

    rl_rows, truth_table = make_table_data_and_truth(grid, header_rows=1)

    title_style = ParagraphStyle(
        "FuelTitle",
        fontName="Helvetica-Bold",
        fontSize=15.5,
        leading=19.5,
        textColor=colors.HexColor("#1F2933"),
        spaceBefore=0,
        spaceAfter=0,
    )
    intro_style = ParagraphStyle(
        "FuelIntro",
        fontName="Helvetica",
        fontSize=9.5,
        leading=13.0,
        textColor=colors.HexColor("#4A5568"),
        spaceBefore=0,
        spaceAfter=0,
    )

    col_widths = [86, 86, 152, 82, 86]
    row_heights = [28] + [30] * len(entries)
    table = Table(rl_rows, colWidths=col_widths, rowHeights=row_heights, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 9.5),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1F2933")),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 9.5),
                ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor("#222222")),
                ("ALIGN", (0, 0), (2, -1), "LEFT"),
                ("ALIGN", (3, 0), (4, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LINEBELOW", (0, 0), (-1, 0), 1.2, colors.HexColor("#1F2933")),
                ("LINEBELOW", (0, 1), (-1, -1), 0.5, colors.HexColor("#9AA5B1")),
            ]
        )
    )

    story = [
        Paragraph(title, title_style),
        Spacer(1, 6),
        Paragraph(intro, intro_style),
        Spacer(1, 16),
        table,
    ]
    build_pdf(out_dir, name, letter, (60, 60, 60, 60), story)
    write_truth(
        out_dir,
        name,
        headings=[{"text": title, "level": 0}],
        list_items=[],
        tables=[truth_table],
        checkboxes=[],
        fields=[],
    )


def generate_staff_bulletin(out_dir):
    """2. staff_bulletin.pdf (1 page): full-width title, two columns with vertical rule."""
    name = "staff_bulletin"
    title = "Alderbrook Manufacturing - Monthly Staff Bulletin"
    subtitle = "November 2026 Edition | Operations and Workplace Communications"

    left_sections = [
        {
            "heading": "Warehouse Relocation Schedule",
            "paragraphs": [
                (
                    "Finished goods inventory from Building C will transfer to the new "
                    "Riverfront Annex over the first two weekends of November. Pallet "
                    "racking installation was completed ahead of schedule, and barcode "
                    "scanners have already been paired with the updated aisle map."
                ),
                (
                    "Shipping coordinators should finalize outgoing freight manifests by "
                    "Thursday at 3:00 PM during transition weeks. Supervisors will post "
                    "revised loading dock assignments on the breakroom notice board each "
                    "Monday morning before shift handover."
                ),
            ],
        },
        {
            "heading": "Annual Safety Refresher",
            "paragraphs": [
                (
                    "All production and maintenance personnel must complete the thirty-minute "
                    "ergonomics and lockout verification workshop prior to November 25. "
                    "Small group sessions run every Tuesday and Thursday in Training Room B "
                    "across day, swing, and overnight shifts."
                ),
                (
                    "Department leads are tracking attendance sheets directly through the "
                    "learning calendar. Employees who recently completed forklift renewal "
                    "certification still need to attend the electrical isolation briefing "
                    "to remain compliant for the upcoming audit."
                ),
            ],
        },
    ]

    right_sections = [
        {
            "heading": "IT Support Portal Upgrades",
            "paragraphs": [
                (
                    "The internal service desk migrated to a unified ticketing portal on "
                    "November 1 to cut response times for workstation and badge issues. "
                    "Staff can now track hardware replacement requests in real time using "
                    "their standard company email login without creating a separate profile."
                ),
            ],
            "bullets": [],
            "closing": None,
        },
        {
            "heading": "Quarter Four Reminders",
            "paragraphs": [
                (
                    "Please review the following administrative deadlines before the holiday "
                    "production peak begins next month:"
                ),
            ],
            "bullets": [
                "Submit unused floating holiday requests to your manager by November 14.",
                "Verify direct deposit routing details inside the payroll self-service page.",
                "Return temporary visitor access badges to main reception before Friday evening.",
                "Register dependents for the winter flu vaccination clinic held in Nurse Station 2.",
                "Clear personal items from shared locker bays ahead of the annual deep cleaning.",
            ],
            "closing": (
                "Questions regarding scheduling or benefits enrollment may be directed to "
                "Human Resources on extension 4102 between 8:00 AM and 4:30 PM on weekdays."
            ),
        },
    ]

    title_style = ParagraphStyle(
        "BullTitle",
        fontName="Times-Bold",
        fontSize=17.5,
        leading=21.0,
        textColor=colors.HexColor("#111111"),
        spaceBefore=0,
        spaceAfter=0,
    )
    sub_style = ParagraphStyle(
        "BullSub",
        fontName="Times-Italic",
        fontSize=10.0,
        leading=13.0,
        textColor=colors.HexColor("#444444"),
        spaceBefore=0,
        spaceAfter=0,
    )
    heading_style = ParagraphStyle(
        "BullHead",
        fontName="Times-Bold",
        fontSize=12.0,
        leading=15.0,
        textColor=colors.HexColor("#111111"),
        spaceBefore=0,
        spaceAfter=0,
    )
    body_style = ParagraphStyle(
        "BullBody",
        fontName="Times-Roman",
        fontSize=9.5,
        leading=13.2,
        textColor=colors.HexColor("#222222"),
        spaceBefore=0,
        spaceAfter=0,
    )
    bullet_style = ParagraphStyle(
        "BullItem",
        fontName="Times-Roman",
        fontSize=9.5,
        leading=13.0,
        textColor=colors.HexColor("#222222"),
        leftIndent=14,
        bulletIndent=4,
        bulletFontName="Times-Roman",
        bulletFontSize=9.5,
        spaceBefore=0,
        spaceAfter=0,
    )

    headings = [{"text": title, "level": 0}]
    list_items = []

    left_flow = []
    for idx, sec in enumerate(left_sections):
        if idx > 0:
            left_flow.append(Spacer(1, 16))
        headings.append({"text": sec["heading"], "level": 1})
        left_flow.append(UnderlinedHeading(sec["heading"], heading_style, rule_width=62))
        left_flow.append(Spacer(1, 8))
        for p_idx, p_text in enumerate(sec["paragraphs"]):
            if p_idx > 0:
                left_flow.append(Spacer(1, 9))
            left_flow.append(Paragraph(p_text, body_style))

    right_flow = []
    for idx, sec in enumerate(right_sections):
        if idx > 0:
            right_flow.append(Spacer(1, 16))
        headings.append({"text": sec["heading"], "level": 1})
        right_flow.append(UnderlinedHeading(sec["heading"], heading_style, rule_width=62))
        right_flow.append(Spacer(1, 8))
        for p_idx, p_text in enumerate(sec["paragraphs"]):
            if p_idx > 0:
                right_flow.append(Spacer(1, 9))
            right_flow.append(Paragraph(p_text, body_style))
        if sec["bullets"]:
            right_flow.append(Spacer(1, 6))
            for b_idx, b_text in enumerate(sec["bullets"]):
                if b_idx > 0:
                    right_flow.append(Spacer(1, 4))
                list_items.append({"text": b_text, "label": None})
                right_flow.append(Paragraph(b_text, bullet_style, bulletText="\u2022"))
        if sec["closing"]:
            right_flow.append(Spacer(1, 10))
            right_flow.append(Paragraph(sec["closing"], body_style))

    story = [
        Paragraph(title, title_style),
        Spacer(1, 4),
        Paragraph(subtitle, sub_style),
        Spacer(1, 8),
        HorizontalRuleFlowable(thickness=1.2, color=colors.HexColor("#222222")),
        Spacer(1, 16),
        TwoColumnFlowable(
            left_flow,
            right_flow,
            gap=28.0,
            draw_rule=True,
            rule_width=0.6,
            rule_color=colors.HexColor("#666666"),
        ),
    ]
    build_pdf(out_dir, name, letter, (54, 54, 54, 54), story)
    write_truth(
        out_dir,
        name,
        headings=headings,
        list_items=list_items,
        tables=[],
        checkboxes=[],
        fields=[],
    )


def generate_sales_by_region(out_dir):
    """3. sales_by_region.pdf (1 page): ruleless regional table + gridded channel table."""
    name = "sales_by_region"
    title = "Meridian Industrial Supply - Q3 2026 Sales by Region"
    intro = (
        "Consolidated unit shipments and net invoiced revenue across twelve "
        "North American territories from July 1 through September 30, 2026."
    )

    region_headers = ["Region", "Manager", "Units sold", "Net revenue"]
    region_data = [
        ("Northeast", "Margaret Ellis", 480, 92),
        ("Mid-Atlantic", "Gregory Vance", 525, 88),
        ("Southeast", "Cynthia Brooks", 610, 95),
        ("Great Lakes", "Martin Gallagher", 445, 90),
        ("Midwest", "Valerie Cho", 390, 86),
        ("South Central", "Kenneth Morales", 560, 91),
        ("Mountain West", "Diane Holloway", 315, 94),
        ("Pacific Northwest", "Victor Ramirez", 470, 89),
        ("Northern California", "Lauren Foster", 640, 96),
        ("Southern California", "Patrick Donnelly", 695, 93),
        ("New England", "Naomi Takahashi", 360, 92),
        ("Southwest", "Arthur Lindholm", 510, 87),
    ]

    region_grid = [region_headers]
    total_units = 0
    total_revenue = 0
    for region, manager, units, unit_price in region_data:
        rev = units * unit_price
        total_units += units
        total_revenue += rev
        region_grid.append([region, manager, f"{units:,}", f"${rev:,}"])

    rl_region_rows, truth_region_table = make_table_data_and_truth(
        region_grid, header_rows=1, caption=None
    )

    channel_caption = "Table 2: Q3 2026 Revenue Reconciliation by Sales Channel"
    channel_headers = ["Sales Channel", "Units Sold", "Net Revenue"]
    direct_units, direct_rev = 2950, 274250
    distrib_units, distrib_rev = 1920, 173415
    online_units = total_units - direct_units - distrib_units
    online_rev = total_revenue - direct_rev - distrib_rev

    channel_grid = [
        channel_headers,
        ["Direct Enterprise", f"{direct_units:,}", f"${direct_rev:,}"],
        ["Regional Distributors", f"{distrib_units:,}", f"${distrib_rev:,}"],
        ["Online B2B Portal", f"{online_units:,}", f"${online_rev:,}"],
    ]
    rl_channel_rows, truth_channel_table = make_table_data_and_truth(
        channel_grid, header_rows=1, caption=channel_caption
    )

    title_style = ParagraphStyle(
        "SalesTitle",
        fontName="Helvetica-Bold",
        fontSize=15.5,
        leading=19.5,
        textColor=colors.HexColor("#1B365D"),
        spaceBefore=0,
        spaceAfter=0,
    )
    intro_style = ParagraphStyle(
        "SalesIntro",
        fontName="Helvetica",
        fontSize=9.5,
        leading=13.0,
        textColor=colors.HexColor("#333333"),
        spaceBefore=0,
        spaceAfter=0,
    )
    caption_style = ParagraphStyle(
        "SalesCaption",
        fontName="Helvetica-Oblique",
        fontSize=10.0,
        leading=13.5,
        textColor=colors.HexColor("#1B365D"),
        spaceBefore=0,
        spaceAfter=0,
    )

    # Ruleless table: no lines, two-word right-aligned numeric headers wider than values below.
    region_table = Table(
        rl_region_rows,
        colWidths=[145, 158, 86, 94],
        rowHeights=[24] + [21] * len(region_data),
    )
    region_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 10.0),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1B365D")),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 10.0),
                ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor("#222222")),
                ("ALIGN", (0, 0), (1, -1), "LEFT"),
                ("ALIGN", (2, 0), (3, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ]
        )
    )

    # Small table with full grid lines (3 columns, 4 rows total).
    channel_table = Table(
        rl_channel_rows,
        colWidths=[223, 120, 140],
        rowHeights=[24, 22, 22, 22],
    )
    channel_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 9.5),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1B365D")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EAEFF5")),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 9.5),
                ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor("#222222")),
                ("ALIGN", (0, 0), (0, -1), "LEFT"),
                ("ALIGN", (1, 0), (2, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#4A5568")),
            ]
        )
    )

    story = [
        Paragraph(title, title_style),
        Spacer(1, 6),
        Paragraph(intro, intro_style),
        Spacer(1, 18),
        region_table,
        Spacer(1, 26),
        Paragraph(channel_caption, caption_style),
        Spacer(1, 8),
        channel_table,
    ]
    build_pdf(out_dir, name, A4, (56, 56, 56, 56), story)
    write_truth(
        out_dir,
        name,
        headings=[{"text": title, "level": 0}],
        list_items=[],
        tables=[truth_region_table, truth_channel_table],
        checkboxes=[],
        fields=[],
    )


def generate_membership_application(out_dir):
    """4. membership_application.pdf (1 page): 2-col fields, 3-col checkboxes, gridded table, blanks."""
    name = "membership_application"
    title = "Harborview Business Council - Membership Application"
    sec_applicant = "Applicant Information"
    sec_options = "Committees and Program Selections"
    sec_fees = "Annual Dues and Fee Schedule"
    sec_auth = "Applicant Authorization"

    form_rows = [
        (("Full Name:", "Catherine Morales"), ("Member ID:", "HBC-2026-419")),
        (("Company:", "Crestline Logistics Inc."), ("Job Title:", "Operations Director")),
        (("Work Email:", "c.morales@crestline.io"), ("Phone:", "(415) 555-0184")),
        (("Street Address:", "742 Harbor Way"), ("Suite:", "Suite 410")),
        (("City:", "San Francisco"), ("Postal Code:", "94107")),
        (("Industry:", "Supply Chain"), ("Effective Date:", "2026-11-01")),
    ]

    checkbox_options = [
        {"label": "Policy Roundtable", "checked": True},
        {"label": "Export Advisory", "checked": False},
        {"label": "Annual Summit", "checked": False},
        {"label": "Mentorship Network", "checked": False},
        {"label": "Trade Directory", "checked": True},
        {"label": "Regional Briefings", "checked": False},
        {"label": "Legal Clinic", "checked": False},
        {"label": "Quarterly Gala", "checked": True},
        {"label": "Research Reports", "checked": False},
    ]

    fee_items = [
        ("Corporate Annual Membership", 1, 350.00),
        ("Additional Executive Passes", 2, 75.00),
        ("Trade Directory Listing", 1, 45.00),
    ]
    total_due = sum(qty * unit_fee for _, qty, unit_fee in fee_items)
    total_label = "Total Due:"
    total_value = f"${total_due:,.2f}"

    fee_grid = [["Fee Item", "Quantity", "Unit Fee", "Amount"]]
    for item_name, qty, unit_fee in fee_items:
        amount = qty * unit_fee
        fee_grid.append([item_name, str(qty), f"${unit_fee:,.2f}", f"${amount:,.2f}"])
    total_row_idx = len(fee_grid)
    fee_grid.append([total_label, "", "", total_value])
    fee_merges = [[total_row_idx, 0, 1, 3]]

    rl_fee_rows, truth_fee_table = make_table_data_and_truth(
        fee_grid, header_rows=1, merges=fee_merges, caption=None
    )

    declaration = (
        "I certify that the information submitted in this application is accurate "
        "and agree to abide by the Harborview Business Council bylaws and fee terms."
    )
    blank_items = [
        ("Applicant Signature:", 185.0),
        ("Date:", 148.0),
    ]

    headings = [
        {"text": title, "level": 0},
        {"text": sec_applicant, "level": 1},
        {"text": sec_options, "level": 1},
        {"text": sec_fees, "level": 1},
        {"text": sec_auth, "level": 1},
    ]

    checkboxes = []
    fields = []
    for left_pair, right_pair in form_rows:
        for key, val in (left_pair, right_pair):
            fields.append({"key": key, "value": val, "kind": "text", "in_table": False})

    for opt in checkbox_options:
        checkboxes.append({"checked": opt["checked"], "in_table": False})
        fields.append(
            {
                "key": opt["label"],
                "value": "SELECTED" if opt["checked"] else "NOT_SELECTED",
                "kind": "checkbox",
                "in_table": False,
            }
        )

    fields.append(
        {"key": total_label, "value": total_value, "kind": "text", "in_table": True}
    )

    for blank_label, _ in blank_items:
        fields.append({"key": blank_label, "value": "", "kind": "blank", "in_table": False})

    accent = colors.HexColor("#1E4E5F")
    title_style = ParagraphStyle(
        "AppTitle",
        fontName="Helvetica-Bold",
        fontSize=15.5,
        leading=19.0,
        textColor=accent,
        spaceBefore=0,
        spaceAfter=0,
    )
    sec_style = ParagraphStyle(
        "AppSec",
        fontName="Helvetica-Bold",
        fontSize=11.0,
        leading=14.0,
        textColor=accent,
        spaceBefore=0,
        spaceAfter=0,
    )
    body_style = ParagraphStyle(
        "AppBody",
        fontName="Helvetica",
        fontSize=9.5,
        leading=13.0,
        textColor=colors.HexColor("#222222"),
        spaceBefore=0,
        spaceAfter=0,
    )

    fee_table = Table(
        rl_fee_rows,
        colWidths=[244, 72, 92, 96],
        rowHeights=[24] * len(rl_fee_rows),
    )
    fee_style_cmds = [
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 9.5),
        ("TEXTCOLOR", (0, 0), (-1, 0), accent),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8F1F3")),
        ("FONTNAME", (0, 1), (-1, total_row_idx - 1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, -1), 9.5),
        ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor("#111111")),
        ("FONTNAME", (0, total_row_idx), (-1, total_row_idx), "Helvetica-Bold"),
        ("BACKGROUND", (0, total_row_idx), (-1, total_row_idx), colors.HexColor("#F5F8F9")),
        ("ALIGN", (0, 0), (0, total_row_idx - 1), "LEFT"),
        ("ALIGN", (1, 0), (3, -1), "RIGHT"),
        ("ALIGN", (0, total_row_idx), (2, total_row_idx), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#4A5568")),
    ]
    for r, c, rs, cs in fee_merges:
        fee_style_cmds.append(("SPAN", (c, r), (c + cs - 1, r + rs - 1)))
    fee_table.setStyle(TableStyle(fee_style_cmds))

    story = [
        Paragraph(title, title_style),
        Spacer(1, 6),
        HorizontalRuleFlowable(thickness=1.4, color=accent),
        Spacer(1, 14),
        Paragraph(sec_applicant, sec_style),
        Spacer(1, 6),
        TwoColumnFieldsFlowable(form_rows, row_height=22.0, gap=22.0),
        Spacer(1, 14),
        Paragraph(sec_options, sec_style),
        Spacer(1, 6),
        ThreeColumnCheckboxesFlowable(checkbox_options, cols=3, box_size=9.0, row_height=22.0),
        Spacer(1, 16),
        Paragraph(sec_fees, sec_style),
        Spacer(1, 8),
        fee_table,
        Spacer(1, 18),
        Paragraph(sec_auth, sec_style),
        Spacer(1, 6),
        Paragraph(declaration, body_style),
        Spacer(1, 16),
        SignatureBlanksFlowable(blank_items),
    ]
    build_pdf(out_dir, name, letter, (54, 54, 52, 52), story)
    write_truth(
        out_dir,
        name,
        headings=headings,
        list_items=[],
        tables=[truth_fee_table],
        checkboxes=checkboxes,
        fields=fields,
    )


def generate_laboratory_safety_rules(out_dir):
    """5. laboratory_safety_rules.pdf (2 pages): 2-col numbered list, numbered sections, table, Note."""
    name = "laboratory_safety_rules"
    title = "Bramble Research Laboratories - Analytical Safety Rules"
    subtitle = (
        "Mandatory compliance manual for all chemists, technicians, and visiting "
        "auditors working within the West Wing analytical suites."
    )

    rules = [
        (
            "Wear impact-rated safety goggles and a fastened cotton laboratory coat "
            "at all times inside active wet-chemistry benches and reagent storage bays."
        ),
        (
            "Verify fume hood sash height and airflow gauge indicators before opening "
            "any volatile organic solvent bottle or heating acidic digestion mixtures."
        ),
        (
            "Label every secondary flask, sample vial, and wash bottle with full chemical "
            "name, concentration, preparation date, and the responsible analyst initials."
        ),
        (
            "Keep food, beverages, cosmetics, and personal drink containers strictly outside "
            "the laboratory corridor and never store lunch items inside reagent chillers."
        ),
        (
            "Inspect glassware for hairline cracks, star fractures, or chipped rims prior to "
            "vacuum filtration and discard damaged vessels into rigid glass disposal boxes."
        ),
        (
            "Transport winchester bottles and pressurized gas cylinders exclusively inside "
            "secondary spill carriers or chained cylinder carts with valve caps secured."
        ),
        (
            "Neutralize or segregate spent aqueous streams according to compatibility charts "
            "and log every carboy addition on the bench hazardous waste manifest sheet."
        ),
        (
            "Locate the nearest eyewash fountain, safety shower pull ring, and dry-chemical "
            "extinguisher before starting unsupervised evening or weekend instrumentation runs."
        ),
    ]

    sections = [
        (
            "1. Personal Protective Equipment",
            (
                "Standard protective attire forms the baseline defense against thermal burns, "
                "chemical splashes, and broken glass hazards across all analytical workstations. "
                "Analysts must wear closed-toe leather or chemical-resistant footwear, full-length "
                "trousers, and nitrile or neoprene gloves matched to the solvent permeation chart "
                "posted beside each dispensing cabinet. Contaminated gloves must be removed before "
                "touching door handles, telephones, instrument keyboards, or shared logbooks to "
                "prevent cross-contamination throughout administrative corridors."
            ),
        ),
        (
            "2. Hazardous Chemical Handling",
            (
                "All reagent transfers involving fuming acids, strong oxidizers, or low-boiling "
                "hydrocarbons shall be performed behind a calibrated fume hood sash lowered to "
                "the marked safety stop. Pipetting by mouth is strictly prohibited under any "
                "circumstance, and mechanical pipette aids must be fitted with hydrophobic filters "
                "to protect internal seals. Incompatible classes such as concentrated nitric acid "
                "and flammable ketones must never share a benchtop spill tray or temporary staging "
                "shelf during sample preparation workflows."
            ),
        ),
        (
            "3. Emergency Spill Response",
            (
                "Minor non-toxic solvent spills under two hundred milliliters may be contained by "
                "trained staff using inert absorbent pads stored inside the yellow corridor spill "
                "stations. If a release involves corrosive fumes, mercury, hydrofluoric acid, or "
                "unknown mixtures, personnel must immediately alert neighboring benches, evacuate "
                "the affected room, close the fire door, and contact the on-duty Environmental "
                "Health and Safety officer. Re-entry is permitted only after air monitoring confirms "
                "vapor levels have returned below permissible occupational exposure thresholds."
            ),
        ),
        (
            "4. Waste Segregation and Storage Limits",
            (
                "Routine monthly inspections verify that benchtop reagent quantities remain within "
                "fire-code cabinet limits and that segregated waste containers stay capped whenever "
                "funnel transfers are not actively underway. Each hazard category listed below must "
                "be returned to its designated secondary containment locker at the close of every "
                "shift so that emergency responders have accurate room inventories."
            ),
        ),
    ]

    storage_grid = [
        ["Hazard Class", "Storage Cabinet", "Required PPE", "Max Volume"],
        ["Flammable Solvents", "Yellow Vented Bay A", "Nitrile gloves, safety goggles", "20 L"],
        ["Corrosive Acids", "Blue Acid Cabinet B", "Neoprene gloves, face shield", "10 L"],
        ["Caustic Bases", "Blue Base Cabinet C", "Butyl gloves, splash apron", "10 L"],
        ["Oxidizing Agents", "Stainless Locker D", "Nitrile gloves, lab coat", "5 L"],
        ["Toxic Organics", "Locked Poison Vault E", "Double nitrile, fume hood", "2 L"],
        ["Water-Reactive Solids", "Dry Desiccator Bay F", "Leather gloves, face shield", "1 kg"],
        ["Cryogenic Liquids", "Dewar Floor Bay G", "Cryo gloves, face shield", "50 L"],
    ]
    rl_storage_rows, truth_storage_table = make_table_data_and_truth(
        storage_grid, header_rows=1, caption=None
    )

    note_body = (
        "All laboratory incidents, near misses, broken mercury thermometers, and safety "
        "equipment defects must be reported to the Laboratory Safety Officer within two "
        "hours using Form LAB-09 at the West Wing reception desk."
    )

    accent = colors.HexColor("#7A1C1C")
    title_style = ParagraphStyle(
        "LabTitle",
        fontName="Helvetica-Bold",
        fontSize=16.0,
        leading=20.0,
        textColor=accent,
        spaceBefore=0,
        spaceAfter=0,
    )
    sub_style = ParagraphStyle(
        "LabSub",
        fontName="Times-Italic",
        fontSize=10.0,
        leading=13.0,
        textColor=colors.HexColor("#444444"),
        spaceBefore=0,
        spaceAfter=0,
    )
    rule_style = ParagraphStyle(
        "LabRule",
        fontName="Times-Roman",
        fontSize=9.5,
        leading=12.6,
        textColor=colors.HexColor("#222222"),
        leftIndent=18,
        bulletIndent=0,
        bulletFontName="Times-Bold",
        bulletFontSize=9.5,
        spaceBefore=0,
        spaceAfter=0,
    )
    sec_heading_style = ParagraphStyle(
        "LabSecHead",
        fontName="Helvetica-Bold",
        fontSize=12.5,
        leading=16.0,
        textColor=colors.HexColor("#1A1A1A"),
        spaceBefore=0,
        spaceAfter=0,
    )
    body_style = ParagraphStyle(
        "LabBody",
        fontName="Times-Roman",
        fontSize=10.0,
        leading=14.0,
        textColor=colors.HexColor("#222222"),
        spaceBefore=0,
        spaceAfter=0,
    )

    headings = [{"text": title, "level": 0}]
    list_items = []

    left_rules = []
    right_rules = []
    for idx, text in enumerate(rules, start=1):
        label = f"{idx}."
        list_items.append({"text": text, "label": label})
        para = Paragraph(text, rule_style, bulletText=label)
        if idx <= 4:
            if left_rules:
                left_rules.append(Spacer(1, 8))
            left_rules.append(para)
        else:
            if right_rules:
                right_rules.append(Spacer(1, 8))
            right_rules.append(para)

    storage_table = Table(
        rl_storage_rows,
        colWidths=[120, 130, 165, 85],
        rowHeights=[24] * len(rl_storage_rows),
    )
    storage_table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 9.5),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#1A1A1A")),
                ("FONTNAME", (0, 1), (-1, -1), "Times-Roman"),
                ("FONTSIZE", (0, 1), (-1, -1), 9.5),
                ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor("#222222")),
                ("ALIGN", (0, 0), (2, -1), "LEFT"),
                ("ALIGN", (3, 0), (3, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LINEABOVE", (0, 0), (-1, 0), 1.0, colors.HexColor("#1A1A1A")),
                ("LINEBELOW", (0, 0), (-1, 0), 1.0, colors.HexColor("#1A1A1A")),
                ("LINEBELOW", (0, 1), (-1, -1), 0.5, colors.HexColor("#888888")),
            ]
        )
    )

    story = [
        Paragraph(title, title_style),
        Spacer(1, 5),
        Paragraph(subtitle, sub_style),
        Spacer(1, 8),
        HorizontalRuleFlowable(thickness=1.2, color=accent),
        Spacer(1, 14),
        TwoColumnFlowable(left_rules, right_rules, gap=24.0, draw_rule=False),
        Spacer(1, 18),
    ]

    for s_idx, (sec_title, sec_para) in enumerate(sections):
        headings.append({"text": sec_title, "level": 1})
        block = [
            Paragraph(sec_title, sec_heading_style),
            Spacer(1, 5),
            Paragraph(sec_para, body_style),
        ]
        if s_idx < len(sections) - 1:
            block.append(Spacer(1, 14))
        story.append(KeepTogether(block))

    story.extend(
        [
            Spacer(1, 16),
            storage_table,
            Spacer(1, 18),
            Paragraph(f"<b>Note:</b> {note_body}", body_style),
        ]
    )

    build_pdf(out_dir, name, letter, (56, 56, 56, 56), story)
    write_truth(
        out_dir,
        name,
        headings=headings,
        list_items=list_items,
        tables=[truth_storage_table],
        checkboxes=[],
        fields=[],
    )


def main():
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_holdout_g.py OUTPUT_DIR\n")
        sys.exit(1)
    out_dir = sys.argv[1]
    os.makedirs(out_dir, exist_ok=True)

    generate_fleet_fuel_log(out_dir)
    generate_staff_bulletin(out_dir)
    generate_sales_by_region(out_dir)
    generate_membership_application(out_dir)
    generate_laboratory_safety_rules(out_dir)


if __name__ == "__main__":
    main()
