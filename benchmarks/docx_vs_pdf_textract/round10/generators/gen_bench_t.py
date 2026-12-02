#!/usr/bin/env python3
"""Generate realistic benchmark PDFs and exact ground-truth JSON files."""

import json
import os
import sys
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (
    BaseDocTemplate,
    Flowable,
    Frame,
    FrameBreak,
    PageBreak,
    PageTemplate,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def normalize_text(text):
    """Collapse whitespace so printed lines joined with one space match truth."""
    return " ".join(str(text).split())


def fmt_usd(amount):
    """Format an integer dollar amount consistently."""
    return f"${amount:,}"


def write_truth(out_dir, stem, truth):
    """Write ground-truth JSON using the exact required serialization."""
    path = os.path.join(out_dir, f"{stem}.truth.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(truth, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


class TruthRecorder:
    """Single-source-of-truth builder shared between PDF story and truth JSON."""

    def __init__(self, pdf_filename):
        self.data = {
            "document": pdf_filename,
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
        }

    def add_heading(self, story, text, level, style):
        clean = normalize_text(text)
        self.data["headings"].append({"text": clean, "level": int(level)})
        story.append(Paragraph(xml_escape(clean), style))

    def add_list_item(self, story, text, label, bullet_text, style):
        clean = normalize_text(text)
        self.data["list_items"].append({"text": clean, "label": label})
        story.append(Paragraph(xml_escape(clean), style, bulletText=bullet_text))

    def add_table(
        self,
        story,
        raw_rows,
        header_rows,
        col_widths,
        style_cmds,
        caption=None,
        caption_style=None,
        merges=None,
        row_heights=None,
        repeat_rows=0,
        cell_styles=None,
        h_align="LEFT",
        space_before=0,
        space_after=8,
    ):
        merges = list(merges or [])
        num_rows = len(raw_rows)
        num_cols = len(raw_rows[0]) if num_rows else 0

        if caption is not None:
            clean_caption = normalize_text(caption)
            story.append(Paragraph(xml_escape(clean_caption), caption_style))
        else:
            clean_caption = None

        covered = set()
        span_cmds = []
        norm_merges = []
        for r, c, rs, cs in merges:
            if r < 0 or c < 0 or rs < 1 or cs < 1 or r + rs > num_rows or c + cs > num_cols:
                raise ValueError(f"Invalid merge {(r, c, rs, cs)} for {num_rows}x{num_cols}")
            norm_merges.append([r, c, rs, cs])
            span_cmds.append(("SPAN", (c, r), (c + cs - 1, r + rs - 1)))
            for dr in range(rs):
                for dc in range(cs):
                    if dr == 0 and dc == 0:
                        continue
                    covered.add((r + dr, c + dc))

        truth_cells = []
        render_rows = []
        for r in range(num_rows):
            t_row = []
            p_row = []
            for c in range(num_cols):
                if (r, c) in covered:
                    t_row.append(None)
                    p_row.append("")
                    continue
                val = raw_rows[r][c]
                clean = "" if val is None or val == "" else normalize_text(val)
                t_row.append(clean)
                p_style = cell_styles.get((r, c)) if cell_styles else None
                if p_style is not None:
                    p_row.append(Paragraph(xml_escape(clean), p_style) if clean else "")
                else:
                    p_row.append(clean)
            truth_cells.append(t_row)
            render_rows.append(p_row)

        self.data["tables"].append(
            {
                "caption": clean_caption,
                "header_rows": int(header_rows),
                "cells": truth_cells,
                "merges": norm_merges,
            }
        )

        tbl = Table(
            render_rows,
            colWidths=col_widths,
            rowHeights=row_heights,
            repeatRows=repeat_rows,
            hAlign=h_align,
        )
        tbl.spaceBefore = space_before
        tbl.spaceAfter = space_after
        tbl.setStyle(TableStyle(list(style_cmds) + span_cmds))
        story.append(tbl)
        return tbl

    def record_checkbox(self, checked, in_table, kind):
        self.data["checkboxes"].append(
            {
                "checked": bool(checked),
                "in_table": bool(in_table),
                "kind": kind,
            }
        )


class DrawnCheckboxLine(Flowable):
    """Horizontal line of drawn checkboxes and text labels outside any table."""

    def __init__(self, prefix, items, width=512, height=24):
        super().__init__()
        self.prefix = prefix
        self.items = items
        self.width = width
        self.height = height
        self.box_size = 11.0

    def draw(self):
        c = self.canv
        c.saveState()
        y_box = (self.height - self.box_size) / 2.0
        y_text = y_box + 2.0

        x = 0.0
        if self.prefix:
            c.setFont("Helvetica-Bold", 10)
            c.setFillColor(colors.HexColor("#1E293B"))
            c.drawString(x, y_text, self.prefix)
            x += c.stringWidth(self.prefix, "Helvetica-Bold", 10) + 18.0

        for label, checked in self.items:
            c.setStrokeColor(colors.HexColor("#1E293B"))
            c.setFillColor(colors.white)
            c.setLineWidth(1.0)
            c.rect(x, y_box, self.box_size, self.box_size, stroke=1, fill=1)

            if checked:
                c.setLineWidth(1.6)
                c.setLineCap(1)
                c.line(
                    x + 2.2,
                    y_box + 5.6,
                    x + 4.7,
                    y_box + 2.5,
                )
                c.line(
                    x + 4.7,
                    y_box + 2.5,
                    x + 9.0,
                    y_box + 8.8,
                )

            c.setFont("Helvetica", 10)
            c.setFillColor(colors.HexColor("#1E293B"))
            label_x = x + self.box_size + 6.0
            c.drawString(label_x, y_text, label)
            x = label_x + c.stringWidth(label, "Helvetica", 10) + 28.0

        c.restoreState()


def make_styles():
    """Shared built-in font ParagraphStyles."""
    slate = colors.HexColor("#1E293B")
    muted = colors.HexColor("#475569")
    navy = colors.HexColor("#0F2942")

    return {
        "title": ParagraphStyle(
            "Title",
            fontName="Helvetica-Bold",
            fontSize=17,
            leading=21,
            textColor=navy,
            spaceAfter=6,
        ),
        "title_large": ParagraphStyle(
            "TitleLarge",
            fontName="Helvetica-Bold",
            fontSize=22,
            leading=26,
            textColor=navy,
            spaceAfter=5,
        ),
        "h1": ParagraphStyle(
            "Heading1",
            fontName="Helvetica-Bold",
            fontSize=12.5,
            leading=16,
            textColor=navy,
            spaceBefore=12,
            spaceAfter=5,
        ),
        "body": ParagraphStyle(
            "Body",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13.5,
            textColor=slate,
            spaceAfter=6,
        ),
        "subtitle": ParagraphStyle(
            "Subtitle",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13,
            textColor=muted,
            spaceAfter=6,
        ),
        "note": ParagraphStyle(
            "Note",
            fontName="Helvetica-Oblique",
            fontSize=8.8,
            leading=12.5,
            textColor=muted,
            spaceBefore=4,
            spaceAfter=6,
        ),
        "caption": ParagraphStyle(
            "Caption",
            fontName="Helvetica-Bold",
            fontSize=9.2,
            leading=13,
            textColor=slate,
            spaceBefore=4,
            spaceAfter=4,
        ),
        "bullet_l1": ParagraphStyle(
            "BulletL1",
            fontName="Helvetica",
            fontSize=9.5,
            leading=13.5,
            textColor=slate,
            leftIndent=20,
            bulletIndent=8,
            bulletFontName="Helvetica-Bold",
            bulletFontSize=9.5,
            spaceAfter=4,
        ),
        "bullet_l2": ParagraphStyle(
            "BulletL2",
            fontName="Helvetica",
            fontSize=9.0,
            leading=12.8,
            textColor=slate,
            leftIndent=36,
            bulletIndent=24,
            bulletFontName="Helvetica",
            bulletFontSize=9.0,
            spaceAfter=3,
        ),
        "rule_num": ParagraphStyle(
            "RuleNum",
            fontName="Helvetica",
            fontSize=9.2,
            leading=13.2,
            textColor=slate,
            leftIndent=21,
            bulletIndent=0,
            bulletFontName="Helvetica-Bold",
            bulletFontSize=9.2,
            spaceAfter=9,
        ),
        "cell_left": ParagraphStyle(
            "CellLeft",
            fontName="Helvetica",
            fontSize=8.8,
            leading=11.2,
            textColor=slate,
            alignment=TA_LEFT,
        ),
        "cell_bold_left": ParagraphStyle(
            "CellBoldLeft",
            fontName="Helvetica-Bold",
            fontSize=8.8,
            leading=11.2,
            textColor=navy,
            alignment=TA_LEFT,
        ),
        "cell_right": ParagraphStyle(
            "CellRight",
            fontName="Helvetica",
            fontSize=8.8,
            leading=11.2,
            textColor=slate,
            alignment=TA_RIGHT,
        ),
        "cell_bold_right": ParagraphStyle(
            "CellBoldRight",
            fontName="Helvetica-Bold",
            fontSize=8.8,
            leading=11.2,
            textColor=navy,
            alignment=TA_RIGHT,
        ),
        "cell_header_left": ParagraphStyle(
            "CellHeaderLeft",
            fontName="Helvetica-Bold",
            fontSize=8.8,
            leading=11.2,
            textColor=colors.white,
            alignment=TA_LEFT,
        ),
        "cell_header_right": ParagraphStyle(
            "CellHeaderRight",
            fontName="Helvetica-Bold",
            fontSize=8.8,
            leading=11.2,
            textColor=colors.white,
            alignment=TA_RIGHT,
        ),
        "cell_header_center": ParagraphStyle(
            "CellHeaderCenter",
            fontName="Helvetica-Bold",
            fontSize=8.8,
            leading=11.2,
            textColor=colors.white,
            alignment=TA_CENTER,
        ),
        "cell_center": ParagraphStyle(
            "CellCenter",
            fontName="Helvetica",
            fontSize=8.8,
            leading=11.2,
            textColor=slate,
            alignment=TA_CENTER,
        ),
    }


def build_grant_budget(out_dir, styles):
    """1. grant_budget.pdf (2 pages, Letter)."""
    stem = "grant_budget"
    pdf_path = os.path.join(out_dir, f"{stem}.pdf")
    truth = TruthRecorder(f"{stem}.pdf")
    story = []

    salary_items = [
        ("Principal Investigator (0.25 FTE)", 36000, 37500, 39000),
        ("Lead Hydrologist (0.50 FTE)", 48000, 49500, 51000),
        ("Field Research Technician (1.00 FTE)", 54000, 55800, 57600),
        ("Data Systems Analyst (0.40 FTE)", 32000, 33200, 34400),
    ]
    sal_y1 = sum(x[1] for x in salary_items)
    sal_y2 = sum(x[2] for x in salary_items)
    sal_y3 = sum(x[3] for x in salary_items)
    fringe_item = (
        "Fringe Benefits (24% of salaries)",
        round(sal_y1 * 0.24),
        round(sal_y2 * 0.24),
        round(sal_y3 * 0.24),
    )

    budget_groups = [
        ("Personnel", salary_items + [fringe_item]),
        (
            "Equipment",
            [
                ("Multiparameter Water Quality Sondes (8 units)", 38400, 4800, 4800),
                ("Cellular Telemetry Gateways and Solar Kits", 16200, 2400, 2400),
                ("Portable Acoustic Flow Meter", 14500, 0, 0),
                ("Field Calibration Standards and Spare Sensors", 4200, 4600, 5000),
            ],
        ),
        (
            "Travel",
            [
                ("Regional Field Sampling Trips (18 sites)", 9600, 10200, 10200),
                ("Annual Watershed Research Conference (2 staff)", 4400, 4600, 4800),
                ("Stakeholder Advisory Workshops", 2500, 2500, 3200),
            ],
        ),
    ]

    rows = [["Category", "Year 1", "Year 2", "Year 3", "Total"]]
    merges = []
    group_row_indices = []
    cell_styles = {}

    for c_idx in range(5):
        cell_styles[(0, c_idx)] = (
            styles["cell_header_left"] if c_idx == 0 else styles["cell_header_right"]
        )

    tot_y1 = 0
    tot_y2 = 0
    tot_y3 = 0
    group_totals = {}

    for group_name, items in budget_groups:
        g_row = len(rows)
        group_row_indices.append(g_row)
        rows.append([group_name, None, None, None, None])
        merges.append((g_row, 0, 1, 5))
        cell_styles[(g_row, 0)] = styles["cell_bold_left"]

        g_sum = 0
        for label, y1, y2, y3 in items:
            row_tot = y1 + y2 + y3
            tot_y1 += y1
            tot_y2 += y2
            tot_y3 += y3
            g_sum += row_tot
            r_idx = len(rows)
            rows.append([label, fmt_usd(y1), fmt_usd(y2), fmt_usd(y3), fmt_usd(row_tot)])
            cell_styles[(r_idx, 0)] = styles["cell_left"]
            for c_idx in range(1, 5):
                cell_styles[(r_idx, c_idx)] = styles["cell_right"]
        group_totals[group_name] = g_sum

    grand_total = tot_y1 + tot_y2 + tot_y3
    total_row_idx = len(rows)
    rows.append(
        [
            "Total direct costs",
            fmt_usd(tot_y1),
            fmt_usd(tot_y2),
            fmt_usd(tot_y3),
            fmt_usd(grand_total),
        ]
    )
    cell_styles[(total_row_idx, 0)] = styles["cell_bold_left"]
    for c_idx in range(1, 5):
        cell_styles[(total_row_idx, c_idx)] = styles["cell_bold_right"]

    # Page 1 content
    truth.add_heading(
        story,
        "Applied Watershed Monitoring Grant Budget Proposal",
        0,
        styles["title"],
    )
    story.append(
        Paragraph(
            xml_escape(
                "Applicant: Northbridge Environmental Research Institute | Grant Reference: NERI-2026-041 | Performance Period: 36 Months"
            ),
            styles["subtitle"],
        )
    )

    truth.add_heading(story, "1. Project Summary", 1, styles["h1"])
    story.append(
        Paragraph(
            xml_escape(
                "Northbridge Environmental Research Institute requests three-year direct funding of "
                f"{fmt_usd(grand_total)} to establish a continuous hydrological and water-quality "
                "monitoring network across 18 tributary stations in the Cascade Basin. Automated "
                "multiparameter sondes and cellular telemetry gateways will stream turbidity, dissolved "
                "oxygen, nitrate, and discharge measurements to an open municipal dashboard."
            ),
            styles["body"],
        )
    )
    story.append(
        Paragraph(
            xml_escape(
                "Year 1 concentrates capital purchases and field installation, while Years 2 and 3 "
                "sustain routine sensor calibration, seasonal storm sampling, and open-data modeling "
                "with partner water utilities."
            ),
            styles["body"],
        )
    )

    truth.add_heading(story, "2. Direct Cost Schedule", 1, styles["h1"])

    tbl_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B365D")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")),
        ("BOX", (0, 0), (-1, -1), 0.9, colors.HexColor("#334155")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("BACKGROUND", (0, total_row_idx), (-1, total_row_idx), colors.HexColor("#E2E8F0")),
        ("LINEABOVE", (0, total_row_idx), (-1, total_row_idx), 1.0, colors.HexColor("#1B365D")),
    ]
    for g_row in group_row_indices:
        tbl_style.append(("BACKGROUND", (0, g_row), (-1, g_row), colors.HexColor("#EEF3F8")))

    truth.add_table(
        story=story,
        raw_rows=rows,
        header_rows=1,
        col_widths=[236, 68, 68, 68, 72],
        style_cmds=tbl_style,
        caption="Table 1: Three-Year Direct Cost Budget (USD)",
        caption_style=styles["caption"],
        merges=merges,
        cell_styles=cell_styles,
        space_after=4,
    )

    story.append(
        Paragraph(
            "<b>Note:</b> "
            + xml_escape(
                "All amounts are stated in US dollars and cover direct project expenses only. "
                "Institutional indirect overhead (15% of modified total direct costs) is covered "
                "under a separate negotiated agreement and is excluded from the schedule above."
            ),
            styles["note"],
        )
    )

    # Page 2 content
    story.append(PageBreak())

    truth.add_heading(story, "3. Budget Justification", 1, styles["h1"])
    story.append(
        Paragraph(
            xml_escape(
                "Each direct cost category aligns with quarterly technical milestones and vendor "
                "quotes obtained during project scoping:"
            ),
            styles["body"],
        )
    )

    justifications = [
        (
            f"Personnel ({fmt_usd(group_totals['Personnel'])} total): Supports four core project "
            "roles across 36 months, with annual 3.5% to 4.2% step adjustments and institutional "
            f"fringe benefits calculated strictly at 24% of direct salaries ({fmt_usd(fringe_item[1] + fringe_item[2] + fringe_item[3])} total)."
        ),
        (
            "Principal Investigator and Lead Hydrologist: Oversee experimental site design, QA/QC "
            "protocols, peer-reviewed publications, and quarterly briefings for watershed utilities."
        ),
        (
            "Field Research Technician and Data Systems Analyst: Maintain the 18 monitoring stations, "
            "perform monthly sensor verification, and operate the automated telemetry ingestion pipeline."
        ),
        (
            f"Equipment ({fmt_usd(group_totals['Equipment'])} total): Covers initial purchase of "
            "eight multiparameter sondes, ruggedized cellular telemetry gateways with solar charging "
            "kits, one portable acoustic flow meter for discharge rating curves, and ongoing calibration reagents."
        ),
        (
            "Year 2 and Year 3 Equipment Maintenance: Funds scheduled replacement of dissolved-oxygen "
            "optical caps, wiper brushes, and battery packs to maintain greater than 98% uptime."
        ),
        (
            f"Travel ({fmt_usd(group_totals['Travel'])} total): Covers vehicle mileage and overnight "
            "per diem for monthly sampling across all 18 regional sites, attendance for two staff at "
            "the Annual Watershed Research Conference, and three annual stakeholder workshops."
        ),
    ]
    for item in justifications:
        truth.add_list_item(story, item, None, "\u2022", styles["bullet_l1"])

    truth.add_heading(story, "4. Financial Oversight and Reporting", 1, styles["h1"])
    story.append(
        Paragraph(
            xml_escape(
                "Grant funds will be tracked in a dedicated cost center under Northbridge's sponsored "
                "programs accounting system. Expenditures exceeding 10% variance within any major "
                "category require written authorization from the program officer prior to reallocation."
            ),
            styles["body"],
        )
    )
    story.append(
        Paragraph(
            xml_escape(
                "Quarterly financial statements and annual equipment inventory audits will be submitted "
                "within 30 calendar days after each reporting period, accompanied by raw time-and-effort "
                "certifications for all personnel charged to the award."
            ),
            styles["body"],
        )
    )

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=letter,
        leftMargin=50,
        rightMargin=50,
        topMargin=46,
        bottomMargin=46,
        invariant=1,
    )
    doc.build(story)
    write_truth(out_dir, stem, truth.data)


def build_house_rules_notice(out_dir, styles):
    """2. house_rules_notice.pdf (1 page, A4, two columns via BaseDocTemplate)."""
    stem = "house_rules_notice"
    pdf_path = os.path.join(out_dir, f"{stem}.pdf")
    truth = TruthRecorder(f"{stem}.pdf")

    page_w, page_h = A4
    margin_x = 44.0
    gutter = 24.0
    usable_w = page_w - 2 * margin_x
    col_w = (usable_w - gutter) / 2.0

    top_frame = Frame(
        margin_x,
        718.0,
        usable_w,
        84.0,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
        id="header",
    )
    left_col = Frame(
        margin_x,
        126.0,
        col_w,
        580.0,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
        id="col_left",
    )
    right_col = Frame(
        margin_x + col_w + gutter,
        126.0,
        col_w,
        580.0,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
        id="col_right",
    )
    bottom_frame = Frame(
        margin_x,
        42.0,
        usable_w,
        72.0,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
        id="footer",
    )

    def draw_dividers(canv, _doc):
        canv.saveState()
        canv.setStrokeColor(colors.HexColor("#CBD5E1"))
        canv.setLineWidth(0.8)
        canv.line(margin_x, 712.0, page_w - margin_x, 712.0)
        canv.line(margin_x, 120.0, page_w - margin_x, 120.0)
        canv.restoreState()

    rules = [
        "Quiet hours are strictly observed from 22:00 to 07:00 on weekdays and from 23:00 to 08:00 on weekends across all apartments, balconies, and corridors.",
        "Building access fobs and lobby entry codes are personal and non-transferable; residents must never prop open exterior doors or admit unknown visitors.",
        "Household waste must be sealed in tied bags before placement in the basement compactors, and flattened cardboard must be stacked inside the blue recycling bins.",
        "Hallways, stairwells, and fire exits must remain clear at all times; bicycles, strollers, shoes, and delivery boxes may not be stored in common corridors.",
        "Bicycles and e-scooters must be parked in the ground-floor bike room; charging lithium-ion batteries in hallways or shared lobbies is strictly prohibited.",
        "Smoking and vaping are not permitted anywhere inside the building, including balconies, elevators, stairwells, and within five meters of any main entrance.",
        "Pets must be registered with building management prior to move-in, kept on a short leash in common areas, and cleaned up after immediately on the grounds.",
        "Balcony railings may not be used for hanging laundry, rugs, or unsecured planters, and open-flame charcoal or propane grills are forbidden on all balconies.",
        "Move-ins, furniture deliveries, and noisy renovation work are permitted only between 08:30 and 17:30 Monday through Saturday with 48 hours advance elevator booking.",
        "Shared laundry rooms operate from 07:00 to 22:00 daily; residents should clean lint traps after each cycle and remove clothing promptly once machines finish.",
        "Assigned underground parking stalls are reserved for registered resident vehicles only; unauthorized vehicles parked in fire lanes or visitor bays will be towed.",
        "Water leaks, electrical faults, broken locks, or safety hazards must be reported promptly to building management so preventive repairs can be scheduled quickly.",
    ]

    story = []
    truth.add_heading(
        story,
        "Harborview Residences House Rules",
        0,
        styles["title_large"],
    )
    story.append(
        Paragraph(
            xml_escape(
                "Effective 1 January 2026 | Applies to all residents, leaseholders, and guests at 420 Harborview Avenue"
            ),
            styles["subtitle"],
        )
    )
    story.append(FrameBreak())

    for idx, rule_text in enumerate(rules, start=1):
        label = f"{idx}."
        truth.add_list_item(story, rule_text, label, label, styles["rule_num"])
        if idx == 6:
            story.append(FrameBreak())

    story.append(FrameBreak())
    story.append(
        Paragraph(
            "<b>Building Management Contact:</b> "
            + xml_escape(
                "For maintenance requests, elevator bookings, or rule inquiries, contact the "
                "Resident Services Office at Suite 101 (Monday to Friday, 08:30 to 17:30), call "
                "(555) 234-8910, or email management@harborview-residences.example. For after-hours "
                "building emergencies, dial the 24-hour duty desk at (555) 234-8999."
            ),
            styles["body"],
        )
    )

    doc = BaseDocTemplate(pdf_path, pagesize=A4, invariant=1)
    doc.addPageTemplates(
        [
            PageTemplate(
                id="TwoColNotice",
                frames=[top_frame, left_col, right_col, bottom_frame],
                onPage=draw_dividers,
            )
        ]
    )
    doc.build(story)
    write_truth(out_dir, stem, truth.data)


def build_exam_timetable(out_dir, styles):
    """3. exam_timetable.pdf (2 pages, A4 landscape, 30 exam rows, repeatRows=1)."""
    stem = "exam_timetable"
    pdf_path = os.path.join(out_dir, f"{stem}.pdf")
    truth = TruthRecorder(f"{stem}.pdf")
    story = []

    schedule = [
        (
            "Monday 8 June",
            [
                ("08 Jun 2026", "09:00 - 12:00", "CS-101", "Introduction to Programming", "Main Hall A", "Dr. Eleanor Vance"),
                ("08 Jun 2026", "09:00 - 12:00", "MA-201", "Linear Algebra and Matrices", "Main Hall B", "Prof. Marcus Reid"),
                ("08 Jun 2026", "09:00 - 11:00", "EE-104", "Circuit Analysis Fundamentals", "Lecture Room 12", "Dr. Priya Nair"),
                ("08 Jun 2026", "14:00 - 17:00", "ME-210", "Engineering Thermodynamics", "Main Hall A", "Prof. Thomas Keller"),
                ("08 Jun 2026", "14:00 - 16:30", "CE-205", "Structural Mechanics I", "Main Hall B", "Dr. Hannah Brooks"),
                ("08 Jun 2026", "14:00 - 16:00", "ST-110", "Probability for Engineers", "Eng. Theatre 2", "Dr. Samuel Ortiz"),
            ],
        ),
        (
            "Tuesday 9 June",
            [
                ("09 Jun 2026", "09:00 - 12:00", "CS-204", "Algorithms and Data Structures", "Main Hall A", "Prof. Claire Bennett"),
                ("09 Jun 2026", "09:00 - 11:30", "PH-202", "Electromagnetism and Optics", "Main Hall B", "Dr. David Chen"),
                ("09 Jun 2026", "09:00 - 11:00", "CH-115", "Applied Materials Chemistry", "Science Hall 1", "Dr. Rachel Foster"),
                ("09 Jun 2026", "14:00 - 17:00", "EE-212", "Signals and Linear Systems", "Main Hall A", "Prof. Kenneth Park"),
                ("09 Jun 2026", "14:00 - 16:00", "ME-220", "Fluid Mechanics I", "Lecture Room 14", "Dr. Olivia Grant"),
                ("09 Jun 2026", "14:00 - 16:30", "IE-208", "Operations Research Methods", "Eng. Theatre 1", "Dr. Victor Morales"),
            ],
        ),
        (
            "Wednesday 10 June",
            [
                ("10 Jun 2026", "09:00 - 12:00", "CS-301", "Operating Systems Design", "Main Hall A", "Dr. Natalie Shaw"),
                ("10 Jun 2026", "09:00 - 11:30", "MA-305", "Differential Equations", "Main Hall B", "Prof. Andrew Walsh"),
                ("10 Jun 2026", "09:00 - 11:00", "CE-302", "Geotechnical Engineering", "Lecture Room 11", "Dr. Grace Kim"),
                ("10 Jun 2026", "14:00 - 17:00", "EE-310", "Digital Microelectronics", "Main Hall A", "Prof. Simon Patel"),
                ("10 Jun 2026", "14:00 - 16:30", "ME-314", "Heat and Mass Transfer", "Main Hall B", "Dr. Laura Jenkins"),
                ("10 Jun 2026", "14:00 - 16:00", "SE-220", "Software Verification Testing", "Eng. Theatre 2", "Dr. Paul Henderson"),
            ],
        ),
        (
            "Thursday 11 June",
            [
                ("11 Jun 2026", "09:00 - 12:00", "CS-312", "Database Management Systems", "Main Hall A", "Prof. Rebecca Lin"),
                ("11 Jun 2026", "09:00 - 11:30", "EE-324", "Control Systems Engineering", "Main Hall B", "Dr. George Miller"),
                ("11 Jun 2026", "09:00 - 11:00", "CE-318", "Hydrology and Water Systems", "Science Hall 2", "Dr. Megan Turner"),
                ("11 Jun 2026", "14:00 - 17:00", "CS-325", "Computer Networks and Security", "Main Hall A", "Dr. Ian Douglas"),
                ("11 Jun 2026", "14:00 - 16:30", "ME-330", "Machine Component Design", "Lecture Room 12", "Prof. Julia Ross"),
                ("11 Jun 2026", "14:00 - 16:00", "IE-315", "Quality Control Systems", "Eng. Theatre 1", "Dr. Eric Zimmerman"),
            ],
        ),
        (
            "Friday 12 June",
            [
                ("12 Jun 2026", "09:00 - 12:00", "CS-402", "Distributed Systems Architecture", "Main Hall A", "Prof. Owen Carter"),
                ("12 Jun 2026", "09:00 - 11:30", "EE-405", "Power Systems Analysis", "Main Hall B", "Dr. Fiona Hughes"),
                ("12 Jun 2026", "09:00 - 11:00", "CE-410", "Transportation Infrastructure", "Lecture Room 14", "Dr. Martin Alvarez"),
                ("12 Jun 2026", "14:00 - 17:00", "CS-418", "Machine Learning Foundations", "Main Hall A", "Dr. Sophia Al-Mansoor"),
                ("12 Jun 2026", "14:00 - 16:30", "ME-412", "Finite Element Modeling", "Main Hall B", "Prof. Daniel Wright"),
                ("12 Jun 2026", "14:00 - 16:00", "EN-400", "Engineering Ethics and Law", "Eng. Theatre 2", "Dr. Carolyne Mercer"),
            ],
        ),
    ]

    truth.add_heading(
        story,
        "Spring 2026 Final Examination Timetable",
        0,
        styles["title"],
    )
    story.append(
        Paragraph(
            xml_escape(
                "Faculty of Engineering and Applied Sciences. Candidates must be seated 15 minutes "
                "before the scheduled start time and display a valid university photo ID."
            ),
            styles["subtitle"],
        )
    )

    headers = ["Date", "Time", "Course code", "Course name", "Room", "Invigilator"]
    rows = [headers]
    row_heights = [23.0]
    merges = []
    group_rows = []

    for day_label, exams in schedule:
        g_idx = len(rows)
        group_rows.append(g_idx)
        rows.append([day_label, None, None, None, None, None])
        merges.append((g_idx, 0, 1, 6))
        row_heights.append(21.0)
        for exam in exams:
            rows.append(list(exam))
            row_heights.append(20.5)

    tbl_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B365D")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8.8),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, -1), 8.5),
        ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor("#1E293B")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")),
        ("BOX", (0, 0), (-1, -1), 0.9, colors.HexColor("#334155")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "LEFT"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]
    for g_idx in group_rows:
        tbl_style.append(("BACKGROUND", (0, g_idx), (-1, g_idx), colors.HexColor("#E8EFF7")))
        tbl_style.append(("FONTNAME", (0, g_idx), (-1, g_idx), "Helvetica-Bold"))
        tbl_style.append(("TEXTCOLOR", (0, g_idx), (-1, g_idx), colors.HexColor("#0F2942")))

    truth.add_table(
        story=story,
        raw_rows=rows,
        header_rows=1,
        col_widths=[72, 86, 76, 260, 118, 148],
        style_cmds=tbl_style,
        caption=None,
        merges=merges,
        row_heights=row_heights,
        repeat_rows=1,
        space_after=0,
    )

    page_w, _ = landscape(A4)

    def draw_footer(canv, doc):
        canv.saveState()
        canv.setFont("Helvetica", 8.5)
        canv.setFillColor(colors.HexColor("#475569"))
        canv.drawCentredString(page_w / 2.0, 22.0, f"Page {doc.page}")
        canv.restoreState()

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=landscape(A4),
        leftMargin=40,
        rightMargin=40,
        topMargin=38,
        bottomMargin=44,
        invariant=1,
    )
    doc.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    write_truth(out_dir, stem, truth.data)


def build_product_datasheet(out_dir, styles):
    """4. product_datasheet.pdf (2 pages, Letter)."""
    stem = "product_datasheet"
    pdf_path = os.path.join(out_dir, f"{stem}.pdf")
    truth = TruthRecorder(f"{stem}.pdf")
    story = []

    truth.add_heading(
        story,
        "AeroSense Pro X400 Industrial Air Quality Monitor",
        0,
        styles["title"],
    )
    story.append(
        Paragraph(
            xml_escape(
                "The AeroSense Pro X400 delivers continuous particulate and trace-gas monitoring "
                "for manufacturing floors, logistics hubs, cleanrooms, and outdoor industrial "
                "perimeters. Engineered for multi-year field reliability, each unit pairs laser "
                "scattering optics with field-swappable electrochemical gas cartridges."
            ),
            styles["body"],
        )
    )

    truth.add_heading(story, "Key Specifications", 1, styles["h1"])
    story.append(
        Paragraph(
            xml_escape(
                "All technical ratings below apply to factory-calibrated units operating within "
                "standard environmental limits."
            ),
            styles["subtitle"],
        )
    )

    specs = [
        ["Particulates Measured", "PM1.0, PM2.5, PM4.0, and PM10 (laser scattering)"],
        ["Gas Sensor Channels", "CO2 (NDIR), TVOC, NO2, and O3 electrochemical cells"],
        ["PM2.5 Measurement Range", "0 to 1,000 ug/m3 (resolution 0.1 ug/m3)"],
        ["Operating Temperature", "-20 to 60 deg C (non-condensing)"],
        ["Operating Humidity", "5% to 95% relative humidity"],
        ["Power Supply", "12 to 24 VDC nominal, 3.6 W typical consumption"],
        ["Backup Battery", "Internal LiFePO4 pack, 18-hour continuous runtime"],
        ["Communications", "Ethernet (PoE), RS-485 Modbus RTU, and LTE-M cellular"],
        ["Data Logging Capacity", "32 GB onboard flash (5 years at 1-minute intervals)"],
        ["Enclosure Rating", "IP66 weatherproof anodized aluminum chassis"],
        ["Calibration Interval", "12 months with tool-free sensor cartridge exchange"],
        ["Standard Warranty", "3 years hardware replacement and firmware updates"],
    ]
    spec_cell_styles = {}
    for r_idx in range(len(specs)):
        spec_cell_styles[(r_idx, 0)] = styles["cell_bold_left"]
        spec_cell_styles[(r_idx, 1)] = styles["cell_left"]

    borderless_style = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    truth.add_table(
        story=story,
        raw_rows=specs,
        header_rows=0,
        col_widths=[168, 344],
        style_cmds=borderless_style,
        caption=None,
        cell_styles=spec_cell_styles,
        space_after=8,
    )

    truth.add_heading(story, "Product Features", 1, styles["h1"])
    features = [
        (
            "Multi-pollutant continuous sensing for indoor and outdoor sites",
            [
                "Simultaneous six-channel optical and electrochemical sampling at 1 Hz",
                "Automatic baseline drift compensation across seasonal temperature shifts",
            ],
        ),
        (
            "Ruggedized industrial connectivity and resilient edge buffering",
            [
                "Automatic failover from Power over Ethernet to LTE-M cellular uplink",
                "Non-volatile ring buffer preserves telemetry during prolonged outages",
            ],
        ),
        (
            "Modular maintenance with minimal operational downtime",
            [
                "Factory-calibrated sensor pods swap in under two minutes without tools",
                "Onboard serial verification logs replacement dates automatically",
            ],
        ),
        (
            "Enterprise cybersecurity and building-management integration",
            [
                "Mutual TLS 1.3 transport encryption with hardware key storage",
                "Native REST API and MQTT support for SCADA and BMS dashboards",
            ],
        ),
    ]
    for main_feat, sub_feats in features:
        truth.add_list_item(story, main_feat, None, "\u2022", styles["bullet_l1"])
        for sub in sub_feats:
            truth.add_list_item(story, sub, None, "\u2013", styles["bullet_l2"])

    # Page 2
    story.append(PageBreak())

    truth.add_heading(story, "Mechanical Dimensions", 1, styles["h1"])
    dim_rows = [
        ["Model", "Width", "Depth", "Height", "Weight"],
        ["X400-Base", "180 mm", "95 mm", "220 mm", "1.45 kg"],
        ["X400-Pro", "180 mm", "110 mm", "245 mm", "1.80 kg"],
        ["X400-Outdoor", "215 mm", "135 mm", "280 mm", "2.65 kg"],
        ["X400-Rack", "482 mm", "210 mm", "88 mm", "3.20 kg"],
    ]
    dim_cell_styles = {}
    for c_idx in range(5):
        dim_cell_styles[(0, c_idx)] = (
            styles["cell_header_left"] if c_idx == 0 else styles["cell_header_right"]
        )
    for r_idx in range(1, len(dim_rows)):
        dim_cell_styles[(r_idx, 0)] = styles["cell_bold_left"]
        for c_idx in range(1, 5):
            dim_cell_styles[(r_idx, c_idx)] = styles["cell_right"]

    dim_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B365D")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")),
        ("BOX", (0, 0), (-1, -1), 0.9, colors.HexColor("#334155")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    truth.add_table(
        story=story,
        raw_rows=dim_rows,
        header_rows=1,
        col_widths=[132, 95, 95, 95, 95],
        style_cmds=dim_style,
        caption="Table 1: Model Dimensions and Shipping Weight",
        caption_style=styles["caption"],
        cell_styles=dim_cell_styles,
        space_after=10,
    )

    truth.add_heading(story, "Regulatory Compliance", 1, styles["h1"])
    story.append(
        Paragraph(
            xml_escape(
                "Current compliance status for the standard X400-Pro hardware revision (Rev. 2.4) "
                "is indicated below. Regional RoHS 3 documentation is pending final laboratory sign-off."
            ),
            styles["body"],
        )
    )

    compliance_items = [("CE", True), ("UL", True), ("RoHS", False)]
    for _label, is_checked in compliance_items:
        truth.record_checkbox(checked=is_checked, in_table=False, kind="drawn")

    story.append(Spacer(1, 4))
    story.append(DrawnCheckboxLine("Compliance:", compliance_items, width=512, height=24))
    story.append(Spacer(1, 10))

    truth.add_heading(story, "Ordering and Technical Support", 1, styles["h1"])
    story.append(
        Paragraph(
            xml_escape(
                "To request volume pricing, NIST-traceable calibration certificates, or custom "
                "mounting brackets, contact AeroSense Industrial Systems at sales@aerosense-tech.example "
                "and reference part family AS-X400-2026."
            ),
            styles["body"],
        )
    )

    doc = SimpleDocTemplate(
        pdf_path,
        pagesize=letter,
        leftMargin=50,
        rightMargin=50,
        topMargin=46,
        bottomMargin=46,
        invariant=1,
    )
    doc.build(story)
    write_truth(out_dir, stem, truth.data)


def build_volunteer_signup(out_dir, styles):
    """5. volunteer_signup.pdf (1 page, A4, AcroForm checkboxes drawn in onPage)."""
    stem = "volunteer_signup"
    pdf_path = os.path.join(out_dir, f"{stem}.pdf")
    truth = TruthRecorder(f"{stem}.pdf")

    margin_x = 45.0
    usable_w = 505.0

    event_details = [
        ("Event", "Riverside Park Spring Cleanup and Tree Planting"),
        ("Date", "Saturday, 18 April 2026"),
        ("Location", "Riverside Park North Pavilion, 88 River Road"),
        ("Check-in", "Starts 20 minutes before each assigned shift"),
        ("Coordinator", "Maya Patel, Community Stewardship Office"),
        ("Contact", "volunteers@riverside-parks.example | (555) 412-7700"),
    ]

    shifts = [
        {"shift": "Shift 1", "time": "07:30 - 09:30", "role": "Site Setup and Tool Distribution", "needed": 4, "checked": True},
        {"shift": "Shift 2", "time": "08:00 - 10:00", "role": "Volunteer Registration Desk", "needed": 3, "checked": False},
        {"shift": "Shift 3", "time": "08:30 - 11:00", "role": "Riverbank Litter Collection Team A", "needed": 8, "checked": True},
        {"shift": "Shift 4", "time": "08:30 - 11:00", "role": "Riverbank Litter Collection Team B", "needed": 8, "checked": False},
        {"shift": "Shift 5", "time": "09:30 - 12:00", "role": "Native Sapling Planting Crew", "needed": 6, "checked": False},
        {"shift": "Shift 6", "time": "10:00 - 12:30", "role": "Invasive Ivy Removal Squad", "needed": 5, "checked": True},
        {"shift": "Shift 7", "time": "11:00 - 13:30", "role": "Refreshments and Water Station", "needed": 3, "checked": False},
        {"shift": "Shift 8", "time": "12:00 - 14:30", "role": "Recycling Sorting and Weighing", "needed": 4, "checked": True},
        {"shift": "Shift 9", "time": "13:00 - 15:30", "role": "Trail Mulching and Edging Crew", "needed": 6, "checked": False},
        {"shift": "Shift 10", "time": "14:30 - 16:30", "role": "Equipment Return and Site Packdown", "needed": 4, "checked": False},
    ]
    total_volunteers = sum(s["needed"] for s in shifts)

    col_widths = [65.0, 95.0, 195.0, 90.0, 60.0]
    row_height = 26.0
    row_heights = [row_height] * (len(shifts) + 1)

    table_frame_y = 260.0
    table_frame_h = 335.0
    table_top_y = table_frame_y + table_frame_h  # 595.0 pt

    header_frame = Frame(
        margin_x,
        605.0,
        usable_w,
        192.0,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
        id="event_header",
    )
    table_frame = Frame(
        margin_x,
        table_frame_y,
        usable_w,
        table_frame_h,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
        id="shifts_table",
    )
    closing_frame = Frame(
        margin_x,
        50.0,
        usable_w,
        240.0,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
        id="closing",
    )

    detail_style = ParagraphStyle(
        "EventDetail",
        fontName="Helvetica",
        fontSize=9.8,
        leading=14,
        textColor=colors.HexColor("#1E293B"),
        spaceAfter=3,
    )

    story = []
    truth.add_heading(
        story,
        "Riverside Community Cleanup Volunteer Sign-Up",
        0,
        styles["title"],
    )
    for label, value in event_details:
        story.append(
            Paragraph(
                f"<b>{xml_escape(label)}:</b> {xml_escape(value)}",
                detail_style,
            )
        )
    story.append(Spacer(1, 4))
    story.append(
        Paragraph(
            xml_escape(
                "Check the Sign-up box next to every shift you can attend. Work gloves, safety "
                "vests, and drinking water will be provided at the North Pavilion."
            ),
            styles["subtitle"],
        )
    )
    story.append(FrameBreak())

    table_rows = [["Shift", "Time", "Role", "Volunteers needed", "Sign-up"]]
    cell_styles = {
        (0, 0): styles["cell_header_left"],
        (0, 1): styles["cell_header_left"],
        (0, 2): styles["cell_header_left"],
        (0, 3): styles["cell_header_center"],
        (0, 4): styles["cell_header_center"],
    }
    for idx, shift in enumerate(shifts, start=1):
        table_rows.append(
            [
                shift["shift"],
                shift["time"],
                shift["role"],
                str(shift["needed"]),
                "",
            ]
        )
        cell_styles[(idx, 0)] = styles["cell_bold_left"]
        cell_styles[(idx, 1)] = styles["cell_left"]
        cell_styles[(idx, 2)] = styles["cell_left"]
        cell_styles[(idx, 3)] = styles["cell_center"]
        cell_styles[(idx, 4)] = styles["cell_center"]
        truth.record_checkbox(checked=shift["checked"], in_table=True, kind="widget")

    tbl_style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1B365D")),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#94A3B8")),
        ("BOX", (0, 0), (-1, -1), 0.9, colors.HexColor("#334155")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]
    truth.add_table(
        story=story,
        raw_rows=table_rows,
        header_rows=1,
        col_widths=col_widths,
        style_cmds=tbl_style,
        caption=None,
        row_heights=row_heights,
        cell_styles=cell_styles,
        h_align="LEFT",
        space_before=0,
        space_after=0,
    )
    story.append(FrameBreak())

    story.append(
        Paragraph(
            xml_escape(
                f"Across all ten scheduled shifts, we aim to fill {total_volunteers} volunteer "
                "slots to complete the spring restoration before 16:30. Please wear closed-toe "
                "boots and weather-appropriate clothing. Return your completed form to the "
                "Community Stewardship Office by Wednesday, 15 April 2026, or bring a signed "
                "copy to the North Pavilion on event morning."
            ),
            styles["body"],
        )
    )

    cb_size = 12.0
    signup_col_x = margin_x + sum(col_widths[:4])
    cb_x = signup_col_x + (col_widths[4] - cb_size) / 2.0

    def draw_signup_checkboxes(canv, doc):
        if doc.page != 1:
            return
        canv.saveState()
        for i, shift in enumerate(shifts):
            row_bottom = table_top_y - (i + 2) * row_height
            cb_y = row_bottom + (row_height - cb_size) / 2.0
            canv.acroForm.checkbox(
                name=f"signup_shift_{i + 1}",
                tooltip=f"Sign up for {shift['shift']}: {shift['role']}",
                x=cb_x,
                y=cb_y,
                size=cb_size,
                checked=bool(shift["checked"]),
                buttonStyle="check",
                shape="square",
                borderStyle="solid",
                borderWidth=1,
                borderColor=colors.HexColor("#1E293B"),
                fillColor=colors.white,
                textColor=colors.HexColor("#1E293B"),
                forceBorder=True,
            )
        canv.restoreState()

    doc = BaseDocTemplate(pdf_path, pagesize=A4, invariant=1)
    doc.addPageTemplates(
        [
            PageTemplate(
                id="VolunteerPage",
                frames=[header_frame, table_frame, closing_frame],
                onPage=draw_signup_checkboxes,
            )
        ]
    )
    doc.build(story)
    write_truth(out_dir, stem, truth.data)


def main(argv):
    if len(argv) != 2:
        sys.stderr.write(f"Usage: python {os.path.basename(argv[0])} OUTPUT_DIR\n")
        return 1

    out_dir = argv[1]
    os.makedirs(out_dir, exist_ok=True)
    styles = make_styles()

    build_grant_budget(out_dir, styles)
    build_house_rules_notice(out_dir, styles)
    build_exam_timetable(out_dir, styles)
    build_product_datasheet(out_dir, styles)
    build_volunteer_signup(out_dir, styles)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
