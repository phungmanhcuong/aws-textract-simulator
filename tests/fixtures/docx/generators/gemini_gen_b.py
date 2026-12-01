#!/usr/bin/env python3
# Test-document generator written by Google Gemini (Gemini app, Neon model, high thinking) on request for
# this project; reviewed before use (imports: python-docx, Pillow, standard library; it only writes financial_report.docx, meeting_minutes.docx, newsletter.docx
# into OUTPUT_DIR). Kept unchanged so the fixtures can be regenerated.
"""Generate realistic .docx test fixtures for AWS Textract (LAYOUT + TABLES) validation.

Usage:
    python gen_b.py OUTPUT_DIR
"""

import io
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont
import docx
from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HYPERLINK_REL_TYPE = (
    "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
)

NAVY = RGBColor(0x1F, 0x4E, 0x79)
DARK_TEXT = RGBColor(0x22, 0x22, 0x22)
MUTED_GRAY = RGBColor(0x59, 0x59, 0x59)


# ---------------------------------------------------------------------------
# Shared OOXML and styling helpers
# ---------------------------------------------------------------------------


def configure_normal_style(doc: Document, font_name: str = "Calibri", size_pt: float = 10.5) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = font_name
    normal.font.size = Pt(size_pt)
    normal.font.color.rgb = DARK_TEXT
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15


def ensure_caption_style(doc: Document) -> None:
    try:
        style = doc.styles["Caption"]
    except KeyError:
        style = doc.styles.add_style("Caption", WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(9.5)
    style.font.italic = True
    style.font.bold = True
    style.font.color.rgb = NAVY
    style.paragraph_format.space_before = Pt(6)
    style.paragraph_format.space_after = Pt(4)


def set_page_letter_portrait(
    section,
    top: float = 0.85,
    bottom: float = 0.85,
    left: float = 0.85,
    right: float = 0.85,
) -> None:
    section.orientation = WD_ORIENT.PORTRAIT
    section.page_width = Inches(8.5)
    section.page_height = Inches(11.0)
    section.top_margin = Inches(top)
    section.bottom_margin = Inches(bottom)
    section.left_margin = Inches(left)
    section.right_margin = Inches(right)


def set_section_columns(section, num: int, space_twips: int) -> None:
    sect_pr = section._sectPr
    cols = sect_pr.find(qn("w:cols"))
    if cols is not None:
        cols.set(qn("w:num"), str(num))
        cols.set(qn("w:space"), str(space_twips))
    else:
        cols = parse_xml(
            f'<w:cols xmlns:w="{W_NS}" w:num="{num}" w:space="{space_twips}"/>'
        )
        doc_grid = sect_pr.find(qn("w:docGrid"))
        if doc_grid is not None:
            doc_grid.addprevious(cols)
        else:
            sect_pr.append(cols)


def add_page_number_field(paragraph, font_size_pt: float = 9.0) -> None:
    """Insert a Word PAGE complex field (begin / instrText / separate / value / end)."""
    r_begin = paragraph.add_run()
    r_begin._r.append(
        parse_xml(f'<w:fldChar xmlns:w="{W_NS}" w:fldCharType="begin"/>')
    )

    r_instr = paragraph.add_run()
    r_instr._r.append(
        parse_xml(
            f'<w:instrText xmlns:w="{W_NS}" xml:space="preserve"> PAGE </w:instrText>'
        )
    )

    r_sep = paragraph.add_run()
    r_sep._r.append(
        parse_xml(f'<w:fldChar xmlns:w="{W_NS}" w:fldCharType="separate"/>')
    )

    r_val = paragraph.add_run("1")
    r_val.font.size = Pt(font_size_pt)
    r_val.font.color.rgb = MUTED_GRAY

    r_end = paragraph.add_run()
    r_end._r.append(
        parse_xml(f'<w:fldChar xmlns:w="{W_NS}" w:fldCharType="end"/>')
    )


def set_row_cant_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(parse_xml(f'<w:cantSplit xmlns:w="{W_NS}"/>'))


def set_row_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:tblHeader")) is None:
        tr_pr.append(parse_xml(f'<w:tblHeader xmlns:w="{W_NS}"/>'))


def set_cell_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    existing = tc_pr.find(qn("w:shd"))
    if existing is not None:
        tc_pr.remove(existing)
    shd = parse_xml(
        f'<w:shd xmlns:w="{W_NS}" w:val="clear" w:color="auto" w:fill="{fill_hex}"/>'
    )
    tc_pr.append(shd)


def set_cell_margins(
    cell, top: int = 45, bottom: int = 45, left: int = 90, right: int = 90
) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    existing = tc_pr.find(qn("w:tcMar"))
    if existing is not None:
        tc_pr.remove(existing)
    tc_mar = parse_xml(
        f'<w:tcMar xmlns:w="{W_NS}">'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f"</w:tcMar>"
    )
    tc_pr.append(tc_mar)


def set_table_widths(table, col_widths_in: list[float]) -> None:
    table.autofit = False
    total_twips = int(round(sum(col_widths_in) * 1440))
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(total_twips))
    tbl_w.set(qn("w:type"), "dxa")

    for idx, width_in in enumerate(col_widths_in):
        table.columns[idx].width = Inches(width_in)


def set_table_no_borders(table) -> None:
    tbl_pr = table._tbl.tblPr
    tbl_style = tbl_pr.find(qn("w:tblStyle"))
    if tbl_style is not None:
        tbl_pr.remove(tbl_style)

    existing_borders = tbl_pr.find(qn("w:tblBorders"))
    if existing_borders is not None:
        tbl_pr.remove(existing_borders)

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

    anchor = None
    for tag in ("w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook"):
        anchor = tbl_pr.find(qn(tag))
        if anchor is not None:
            break
    if anchor is not None:
        anchor.addprevious(borders)
    else:
        tbl_pr.append(borders)


def set_paragraph_border(
    paragraph, side: str, color_hex: str = "1F4E79", sz: str = "12", space: str = "6"
) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    existing = p_pr.find(qn("w:pBdr"))
    if existing is not None:
        p_pr.remove(existing)
    p_bdr = parse_xml(
        f'<w:pBdr xmlns:w="{W_NS}">'
        f'<w:{side} w:val="single" w:sz="{sz}" w:space="{space}" w:color="{color_hex}"/>'
        f"</w:pBdr>"
    )
    anchor = None
    for tag in ("w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc"):
        anchor = p_pr.find(qn(tag))
        if anchor is not None:
            break
    if anchor is not None:
        anchor.addprevious(p_bdr)
    else:
        p_pr.append(p_bdr)


def add_hyperlink(paragraph, url: str, display_text: str) -> None:
    r_id = paragraph.part.relate_to(url, HYPERLINK_REL_TYPE, is_external=True)
    hyperlink = parse_xml(
        f'<w:hyperlink xmlns:w="{W_NS}" xmlns:r="{R_NS}" r:id="{r_id}">'
        "<w:r>"
        "<w:rPr>"
        '<w:color w:val="0563C1"/>'
        '<w:u w:val="single"/>'
        "</w:rPr>"
        f"<w:t>{display_text}</w:t>"
        "</w:r>"
        "</w:hyperlink>"
    )
    paragraph._p.append(hyperlink)


def write_cell_text(
    cell,
    text: str,
    bold: bool = False,
    align=WD_ALIGN_PARAGRAPH.LEFT,
    font_size_pt: float = 9.0,
    color: RGBColor = DARK_TEXT,
    width_in: float | None = None,
) -> None:
    if width_in is not None:
        cell.width = Inches(width_in)
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    p = cell.paragraphs[0]
    p.alignment = align
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)
    p.paragraph_format.line_spacing = 1.05
    run = p.add_run(text)
    run.bold = bold
    run.font.size = Pt(font_size_pt)
    run.font.color.rgb = color


# ---------------------------------------------------------------------------
# In-memory Pillow bar chart renderer
# ---------------------------------------------------------------------------


def _load_font(size: int) -> tuple[object, bool]:
    try:
        return ImageFont.load_default(size=size), True
    except TypeError:
        return ImageFont.load_default(), False


def _draw_text(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    size: int,
    fill: tuple[int, int, int],
    anchor: str = "lt",
) -> None:
    font, scalable = _load_font(size)
    if scalable:
        bbox = draw.textbbox((0, 0), text, font=font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        x, y = xy
        if anchor[0] == "m":
            x -= tw / 2.0
        elif anchor[0] == "r":
            x -= tw
        if anchor[1] == "m":
            y -= th / 2.0
        elif anchor[1] == "b":
            y -= th
        draw.text((x - bbox[0], y - bbox[1]), text, fill=fill, font=font)
        return

    # Fallback scaling for Pillow versions older than 10.1
    scale = max(1, int(round(size / 11.0)))
    tmp = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    tmp_draw = ImageDraw.Draw(tmp)
    bbox = tmp_draw.textbbox((0, 0), text, font=font)
    raw_w = max(1, bbox[2] - bbox[0] + 2)
    raw_h = max(1, bbox[3] - bbox[1] + 2)
    patch = Image.new("RGBA", (raw_w, raw_h), (0, 0, 0, 0))
    patch_draw = ImageDraw.Draw(patch)
    patch_draw.text((-bbox[0], -bbox[1]), text, fill=fill + (255,), font=font)
    scaled = patch.resize((raw_w * scale, raw_h * scale), Image.NEAREST)
    tw, th = scaled.size
    x, y = xy
    if anchor[0] == "m":
        x -= tw / 2.0
    elif anchor[0] == "r":
        x -= tw
    if anchor[1] == "m":
        y -= th / 2.0
    elif anchor[1] == "b":
        y -= th
    canvas.paste(scaled, (int(round(x)), int(round(y))), scaled)


def render_quarterly_bar_chart(quarters: list[tuple[str, int]]) -> io.BytesIO:
    width, height = 1500, 880
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    # Outer frame
    draw.rectangle([1, 1, width - 2, height - 2], outline=(215, 220, 228), width=2)

    # Title and subtitle
    _draw_text(
        img,
        draw,
        (width / 2, 42),
        "Northstar Industrial Group — FY2025 Revenue by Quarter",
        size=34,
        fill=(31, 78, 121),
        anchor="mt",
    )
    _draw_text(
        img,
        draw,
        (width / 2, 88),
        "Consolidated revenue in USD thousands ($K)",
        size=22,
        fill=(95, 105, 118),
        anchor="mt",
    )

    left, top, right, bottom = 195, 150, 1410, 755
    plot_w = right - left
    plot_h = bottom - top

    max_val = max(v for _, v in quarters)
    step = 10000
    y_max = int(math.ceil((max_val * 1.18) / step) * step)
    num_ticks = y_max // step

    # Horizontal gridlines and Y-axis tick labels
    for i in range(num_ticks + 1):
        val = i * step
        y = bottom - (val / y_max) * plot_h
        grid_color = (120, 130, 145) if i == 0 else (226, 231, 238)
        line_w = 3 if i == 0 else 2
        draw.line([(left, y), (right, y)], fill=grid_color, width=line_w)
        label = f"${val:,}"
        _draw_text(
            img,
            draw,
            (left - 18, y),
            label,
            size=22,
            fill=(70, 78, 88),
            anchor="rm",
        )

    # Y-axis line
    draw.line([(left, top), (left, bottom)], fill=(120, 130, 145), width=3)

    # Bars
    bar_colors = [
        (47, 107, 158),
        (38, 92, 140),
        (31, 78, 121),
        (22, 58, 92),
    ]
    slot_w = plot_w / len(quarters)
    bar_w = int(slot_w * 0.52)

    for idx, (q_label, value) in enumerate(quarters):
        cx = left + slot_w * (idx + 0.5)
        bar_h = (value / y_max) * plot_h
        x0 = int(round(cx - bar_w / 2))
        x1 = int(round(cx + bar_w / 2))
        y0 = int(round(bottom - bar_h))
        y1 = bottom - 2

        draw.rectangle([x0, y0, x1, y1], fill=bar_colors[idx % len(bar_colors)])
        draw.rectangle([x0, y0, x1, y1], outline=(20, 48, 76), width=2)

        # Value label above bar
        _draw_text(
            img,
            draw,
            (cx, y0 - 12),
            f"${value:,}K",
            size=24,
            fill=(31, 78, 121),
            anchor="mb",
        )
        # X-axis label
        _draw_text(
            img,
            draw,
            (cx, bottom + 22),
            q_label,
            size=24,
            fill=(45, 52, 60),
            anchor="mt",
        )

    # Footer caption note inside chart margin
    _draw_text(
        img,
        draw,
        (left, height - 38),
        "Source: Internal finance data (audited FY2025 regional ledger)",
        size=18,
        fill=(115, 122, 132),
        anchor="lt",
    )

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# File 1: financial_report.docx
# ---------------------------------------------------------------------------


def build_financial_report(output_path: str) -> None:
    doc = Document()
    configure_normal_style(doc, size_pt=10.0)
    ensure_caption_style(doc)

    sec1 = doc.sections[0]
    set_page_letter_portrait(sec1, top=0.8, bottom=0.8, left=0.85, right=0.85)
    sec1.header_distance = Inches(0.4)
    sec1.footer_distance = Inches(0.4)

    # Page header with report name
    hdr_p = sec1.header.paragraphs[0]
    hdr_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    set_paragraph_border(hdr_p, "bottom", color_hex="BFBFBF", sz="6", space="4")
    hdr_run = hdr_p.add_run("Northstar Industrial Group — FY2025 Financial Performance Report")
    hdr_run.font.size = Pt(9.0)
    hdr_run.font.color.rgb = MUTED_GRAY

    # Page footer with PAGE complex field
    ftr_p = sec1.footer.paragraphs[0]
    ftr_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    ftr_prefix = ftr_p.add_run("Confidential — Corporate Finance   |   Page ")
    ftr_prefix.font.size = Pt(9.0)
    ftr_prefix.font.color.rgb = MUTED_GRAY
    add_page_number_field(ftr_p, font_size_pt=9.0)

    # Deterministic 44 regional territories -> 44 + 1 Total row = 45 data rows
    territories: list[tuple[str, int, int, int, int]] = [
        ("US — Northeast Metro", 1420, 1485, 1510, 1640),
        ("US — New England", 890, 925, 950, 1020),
        ("US — Mid-Atlantic", 1260, 1310, 1345, 1460),
        ("US — Southeast Coastal", 1140, 1195, 1220, 1315),
        ("US — Florida Peninsula", 980, 1030, 1045, 1140),
        ("US — Great Lakes East", 1075, 1120, 1150, 1235),
        ("US — Great Lakes West", 1190, 1245, 1280, 1380),
        ("US — Midwest Plains", 760, 795, 815, 880),
        ("US — Texas Gulf", 1380, 1440, 1490, 1610),
        ("US — Texas North & Central", 1020, 1065, 1105, 1195),
        ("US — South Central", 710, 740, 765, 825),
        ("US — Mountain North", 640, 675, 700, 755),
        ("US — Mountain South", 785, 820, 845, 915),
        ("US — California North", 1510, 1580, 1630, 1765),
        ("US — California South", 1460, 1525, 1560, 1690),
        ("US — Pacific Northwest", 940, 985, 1015, 1105),
        ("Canada — Ontario", 1090, 1140, 1175, 1270),
        ("Canada — Quebec", 810, 845, 870, 945),
        ("Canada — Western Provinces", 870, 910, 935, 1015),
        ("Canada — Atlantic", 430, 455, 470, 510),
        ("UK — Greater London", 1320, 1375, 1410, 1530),
        ("UK — Midlands & North", 840, 880, 905, 980),
        ("Ireland & Scotland", 590, 615, 635, 690),
        ("Germany — Bavaria & South", 1290, 1350, 1390, 1505),
        ("Germany — Rhine-Ruhr", 1160, 1210, 1245, 1345),
        ("Germany — North & Berlin", 820, 855, 880, 955),
        ("France — Ile-de-France", 1040, 1085, 1115, 1205),
        ("France — Regional Markets", 745, 780, 800, 865),
        ("Netherlands & Belgium", 960, 1005, 1035, 1120),
        ("Switzerland & Austria", 885, 925, 955, 1035),
        ("Nordics — Sweden & Norway", 910, 950, 980, 1060),
        ("Nordics — Denmark & Finland", 680, 710, 730, 795),
        ("Italy — Northern Industrial", 860, 895, 920, 995),
        ("Spain & Portugal", 730, 765, 785, 850),
        ("Central & Eastern Europe", 695, 730, 755, 820),
        ("Japan — Kanto & Kansai", 1210, 1265, 1300, 1410),
        ("South Korea", 930, 975, 1005, 1090),
        ("Australia — East Coast", 850, 890, 915, 995),
        ("Australia — West & New Zealand", 540, 565, 585, 635),
        ("Singapore & Malaysia", 790, 830, 860, 935),
        ("India — Metro Hubs", 880, 935, 980, 1075),
        ("Mexico — Industrial Belt", 770, 805, 835, 905),
        ("Brazil — Southeast", 830, 865, 895, 970),
        ("Andean & Southern Cone", 515, 540, 560, 610),
    ]
    assert len(territories) == 44

    tot_q1 = sum(r[1] for r in territories)
    tot_q2 = sum(r[2] for r in territories)
    tot_q3 = sum(r[3] for r in territories)
    tot_q4 = sum(r[4] for r in territories)
    grand_total = tot_q1 + tot_q2 + tot_q3 + tot_q4
    q1_to_q4_pct = ((tot_q4 - tot_q1) / tot_q1) * 100.0

    # Segment breakdown matching grand_total exactly
    segment_specs = [
        ("Automated Controls & Drives", 0.24, 0.56, 0.22, 412),
        ("Precision Fluid Systems", 0.19, 0.58, 0.20, 345),
        ("Power Distribution Hardware", 0.16, 0.63, 0.16, 290),
        ("Industrial Sensors & IoT", 0.14, 0.48, 0.27, 268),
        ("Thermal Management Units", 0.11, 0.61, 0.18, 214),
        ("Field Service & Retrofits", 0.09, 0.52, 0.25, 256),
        ("Specialty Components", 0.07, 0.59, 0.19, 145),
    ]
    segment_rows: list[tuple[str, int, int, int, float, int, int]] = []
    allocated_rev = 0
    for idx, (seg_name, rev_share, cogs_ratio, oi_ratio, fte) in enumerate(segment_specs):
        if idx < len(segment_specs) - 1:
            rev = int(round(grand_total * rev_share))
            allocated_rev += rev
        else:
            rev = grand_total - allocated_rev
        cogs = int(round(rev * cogs_ratio))
        gp = rev - cogs
        gm_pct = (gp / rev) * 100.0
        oi = int(round(rev * oi_ratio))
        segment_rows.append((seg_name, rev, cogs, gp, gm_pct, oi, fte))

    tot_seg_rev = sum(r[1] for r in segment_rows)
    tot_seg_cogs = sum(r[2] for r in segment_rows)
    tot_seg_gp = sum(r[3] for r in segment_rows)
    tot_seg_gm = (tot_seg_gp / tot_seg_rev) * 100.0
    tot_seg_oi = sum(r[5] for r in segment_rows)
    tot_seg_fte = sum(r[6] for r in segment_rows)
    assert tot_seg_rev == grand_total

    # Document Title & Executive Summary
    doc.add_heading("FY2025 Financial Performance Report", level=1)
    meta_p = doc.add_paragraph()
    meta_p.paragraph_format.space_after = Pt(10)
    meta_r = meta_p.add_run(
        "Northstar Industrial Group  |  Fiscal Year Ended September 30, 2025  |  Published October 15, 2025"
    )
    meta_r.font.size = Pt(9.5)
    meta_r.font.color.rgb = MUTED_GRAY

    doc.add_heading("1. Executive Summary", level=1)
    doc.add_paragraph(
        f"Northstar Industrial Group generated ${grand_total:,}K in consolidated revenue across "
        f"44 operating territories in FY2025. Quarterly demand strengthened steadily throughout the "
        f"year, rising from ${tot_q1:,}K in Q1 to ${tot_q4:,}K in Q4—an expansion of "
        f"{q1_to_q4_pct:.1f}% from first-quarter baseline levels. Consolidated gross profit "
        f"reached ${tot_seg_gp:,}K ({tot_seg_gm:.1f}% gross margin), supporting ${tot_seg_oi:,}K "
        f"in full-year operating income across a workforce of {tot_seg_fte:,} full-time employees."
    )

    doc.add_heading("1.1 Commercial Drivers and Margin Discipline", level=2)
    doc.add_paragraph(
        "Revenue acceleration in the second half reflected multi-site factory modernization "
        "contracts in North America and Northern Europe, combined with improved lead times in "
        "Automated Controls & Drives and Industrial Sensors & IoT. Disciplined component sourcing "
        "and freight consolidation preserved gross margins despite mid-year logistics surcharges."
    )

    doc.add_heading("2. Regional Revenue Performance", level=1)
    doc.add_paragraph(
        "Table 1 details quarterly revenue across all 44 commercial territories. North American "
        "metro corridors remained the largest contributor, while APAC metro hubs delivered the "
        "fastest sequential quarterly cadence."
    )

    # Caption directly above Table 1
    cap1 = doc.add_paragraph("Table 1: Quarterly revenue by region", style="Caption")
    cap1.paragraph_format.keep_with_next = True

    # Long Table (5 columns, 1 bold repeating header row + 45 data rows = 46 rows)
    t1_widths = [2.6, 1.05, 1.05, 1.05, 1.05]
    table1 = doc.add_table(rows=1 + len(territories) + 1, cols=5)
    table1.style = "Table Grid"
    table1.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_widths(table1, t1_widths)

    t1_headers = ["Region / Territory", "Q1 ($K)", "Q2 ($K)", "Q3 ($K)", "Q4 ($K)"]
    hdr_row = table1.rows[0]
    set_row_cant_split(hdr_row)
    set_row_header(hdr_row)
    for col_idx, label in enumerate(t1_headers):
        cell = hdr_row.cells[col_idx]
        set_cell_shading(cell, "1F4E79")
        set_cell_margins(cell, top=55, bottom=55, left=80, right=80)
        align = WD_ALIGN_PARAGRAPH.LEFT if col_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
        write_cell_text(
            cell,
            label,
            bold=True,
            align=align,
            font_size_pt=9.0,
            color=RGBColor(0xFF, 0xFF, 0xFF),
            width_in=t1_widths[col_idx],
        )

    for r_idx, (region, q1, q2, q3, q4) in enumerate(territories, start=1):
        row = table1.rows[r_idx]
        set_row_cant_split(row)
        shade = "F4F7FA" if r_idx % 2 == 0 else None
        vals = [region, f"{q1:,}", f"{q2:,}", f"{q3:,}", f"{q4:,}"]
        for c_idx, val in enumerate(vals):
            cell = row.cells[c_idx]
            if shade:
                set_cell_shading(cell, shade)
            set_cell_margins(cell, top=32, bottom=32, left=80, right=80)
            align = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
            write_cell_text(
                cell,
                val,
                bold=False,
                align=align,
                font_size_pt=8.5,
                width_in=t1_widths[c_idx],
            )

    # 45th data row: Total Consolidated
    tot_row = table1.rows[len(territories) + 1]
    set_row_cant_split(tot_row)
    tot_vals = [
        "Total Consolidated",
        f"{tot_q1:,}",
        f"{tot_q2:,}",
        f"{tot_q3:,}",
        f"{tot_q4:,}",
    ]
    for c_idx, val in enumerate(tot_vals):
        cell = tot_row.cells[c_idx]
        set_cell_shading(cell, "D9E2F3")
        set_cell_margins(cell, top=50, bottom=50, left=80, right=80)
        align = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
        write_cell_text(
            cell,
            val,
            bold=True,
            align=align,
            font_size_pt=9.0,
            color=NAVY,
            width_in=t1_widths[c_idx],
        )

    # Source paragraph directly below Table 1
    src_p = doc.add_paragraph()
    src_p.paragraph_format.space_before = Pt(4)
    src_p.paragraph_format.space_after = Pt(10)
    src_r = src_p.add_run("Source: Internal finance data")
    src_r.font.size = Pt(8.5)
    src_r.italic = True
    src_r.font.color.rgb = MUTED_GRAY

    # Section 3: Quarterly chart
    doc.add_heading("3. Consolidated Quarterly Trajectory", level=1)
    doc.add_paragraph(
        f"Quarterly bookings converted smoothly into recognized revenue across all four periods, "
        f"with Q2 climbing by ${tot_q2 - tot_q1:,}K over Q1, Q3 adding ${tot_q3 - tot_q2:,}K, "
        f"and Q4 accelerating by ${tot_q4 - tot_q3:,}K during year-end capital expenditure cycles."
    )

    chart_stream = render_quarterly_bar_chart(
        [
            ("Q1 2025", tot_q1),
            ("Q2 2025", tot_q2),
            ("Q3 2025", tot_q3),
            ("Q4 2025", tot_q4),
        ]
    )
    img_p = doc.add_paragraph()
    img_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    img_p.paragraph_format.space_before = Pt(6)
    img_p.paragraph_format.space_after = Pt(2)
    img_p.paragraph_format.keep_with_next = True
    img_p.add_run().add_picture(chart_stream, width=Inches(5.0))

    cap2 = doc.add_paragraph("Figure 1: Revenue by quarter", style="Caption")
    cap2.alignment = WD_ALIGN_PARAGRAPH.CENTER

    doc.add_heading("3.1 FY2026 Working Capital Outlook", level=2)
    doc.add_paragraph(
        "Management projects low-double-digit revenue growth in FY2026 supported by a record "
        "year-end backlog and expanded regional assembly capacity in North America and EMEA. "
        "Capital investment will prioritize automated test benches and inventory optimization."
    )

    # New landscape section for wide 7-column table
    sec2 = doc.add_section(WD_SECTION.NEW_PAGE)
    sec2.orientation = WD_ORIENT.LANDSCAPE
    sec2.page_width, sec2.page_height = sec1.page_height, sec1.page_width
    sec2.top_margin = Inches(0.8)
    sec2.bottom_margin = Inches(0.8)
    sec2.left_margin = Inches(0.75)
    sec2.right_margin = Inches(0.75)
    sec2.header.is_linked_to_previous = True
    sec2.footer.is_linked_to_previous = True

    doc.add_heading("4. Business Segment Profitability and Headcount", level=1)
    doc.add_paragraph(
        "The landscape schedule below reconciles full-year consolidated revenue to segment-level "
        "cost of goods sold, gross profit, gross margin, operating income, and year-end headcount."
    )

    t2_widths = [2.35, 1.25, 1.15, 1.25, 1.1, 1.3, 1.1]
    table2 = doc.add_table(rows=1 + len(segment_rows) + 1, cols=7)
    table2.style = "Table Grid"
    table2.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_widths(table2, t2_widths)

    t2_headers = [
        "Business Segment",
        "FY25 Revenue ($K)",
        "COGS ($K)",
        "Gross Profit ($K)",
        "Gross Margin (%)",
        "Operating Income ($K)",
        "Headcount (FTE)",
    ]
    t2_hdr = table2.rows[0]
    set_row_cant_split(t2_hdr)
    set_row_header(t2_hdr)
    for c_idx, label in enumerate(t2_headers):
        cell = t2_hdr.cells[c_idx]
        set_cell_shading(cell, "1F4E79")
        set_cell_margins(cell, top=65, bottom=65, left=85, right=85)
        align = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
        write_cell_text(
            cell,
            label,
            bold=True,
            align=align,
            font_size_pt=9.5,
            color=RGBColor(0xFF, 0xFF, 0xFF),
            width_in=t2_widths[c_idx],
        )

    for r_idx, (seg, rev, cogs, gp, gm, oi, fte) in enumerate(segment_rows, start=1):
        row = table2.rows[r_idx]
        set_row_cant_split(row)
        shade = "F4F7FA" if r_idx % 2 == 0 else None
        vals = [
            seg,
            f"{rev:,}",
            f"{cogs:,}",
            f"{gp:,}",
            f"{gm:.1f}%",
            f"{oi:,}",
            f"{fte:,}",
        ]
        for c_idx, val in enumerate(vals):
            cell = row.cells[c_idx]
            if shade:
                set_cell_shading(cell, shade)
            set_cell_margins(cell, top=55, bottom=55, left=85, right=85)
            align = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
            write_cell_text(
                cell,
                val,
                bold=False,
                align=align,
                font_size_pt=9.5,
                width_in=t2_widths[c_idx],
            )

    t2_tot = table2.rows[len(segment_rows) + 1]
    set_row_cant_split(t2_tot)
    t2_tot_vals = [
        "Total Consolidated",
        f"{tot_seg_rev:,}",
        f"{tot_seg_cogs:,}",
        f"{tot_seg_gp:,}",
        f"{tot_seg_gm:.1f}%",
        f"{tot_seg_oi:,}",
        f"{tot_seg_fte:,}",
    ]
    for c_idx, val in enumerate(t2_tot_vals):
        cell = t2_tot.cells[c_idx]
        set_cell_shading(cell, "D9E2F3")
        set_cell_margins(cell, top=65, bottom=65, left=85, right=85)
        align = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
        write_cell_text(
            cell,
            val,
            bold=True,
            align=align,
            font_size_pt=9.5,
            color=NAVY,
            width_in=t2_widths[c_idx],
        )

    doc.save(output_path)


# ---------------------------------------------------------------------------
# File 2: meeting_minutes.docx
# ---------------------------------------------------------------------------


def build_meeting_minutes(output_path: str) -> None:
    doc = Document()
    configure_normal_style(doc, size_pt=10.5)

    set_page_letter_portrait(doc.sections[0], top=0.85, bottom=0.85, left=0.85, right=0.85)

    # Title style title
    title_p = doc.add_paragraph(
        "Q4 Operations & Product Launch Review — Meeting Minutes", style="Title"
    )
    title_p.paragraph_format.space_after = Pt(10)

    # Metadata lines: Date:, Time:, Location:, Attendees:
    meta_lines = [
        ("Date:", " November 12, 2025"),
        ("Time:", " 10:00 AM – 11:30 AM EST"),
        ("Location:", " Conference Room 4B (Boston HQ) and Microsoft Teams"),
        (
            "Attendees:",
            " Jane Doe (VP Operations), John Lee (Director of Engineering), "
            "Priya Patel (Product Manager), Marcus Grant (Finance Lead), "
            "Elena Morales (Customer Success Manager)",
        ),
    ]
    for idx, (label, value) in enumerate(meta_lines):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(3 if idx < len(meta_lines) - 1 else 10)
        r_lbl = p.add_run(label)
        r_lbl.bold = True
        r_lbl.font.color.rgb = NAVY
        p.add_run(value)
        if idx == len(meta_lines) - 1:
            set_paragraph_border(p, "bottom", color_hex="BFBFBF", sz="6", space="6")

    # Agenda Section 1 with two-level bulleted list
    doc.add_heading("1. Operational Readiness and Supply Chain Status", level=2)
    doc.add_paragraph(
        "Regional fulfillment readiness is tracking on schedule for the Series-4 controller release, "
        "with minor adapter replenishment still in transit to the Midwest depot."
    )
    bullets_sec1 = [
        (
            "List Bullet",
            "Warehouse finished-goods inventory reached 94% of launch target across three depots.",
        ),
        (
            "List Bullet 2",
            "East Coast distribution center holds 12,400 tested units staged for carrier pickup.",
        ),
        (
            "List Bullet 2",
            "Midwest hub requires 1,800 supplemental power adapters scheduled to arrive November 19.",
        ),
        (
            "List Bullet",
            "Primary freight carrier service-level agreements were executed for Q4 and Q1.",
        ),
        (
            "List Bullet 2",
            "Standard two-day parcel rates are locked at $11.40 per unit through March 31, 2026.",
        ),
        (
            "List Bullet 2",
            "Dedicated overflow trailer capacity is reserved for the final two weeks of November.",
        ),
    ]
    for style_name, text in bullets_sec1:
        bp = doc.add_paragraph(text, style=style_name)
        bp.paragraph_format.space_after = Pt(3)

    # Agenda Section 2 with two-level bulleted list
    doc.add_heading("2. Engineering Milestones and QA Sign-Off", level=2)
    doc.add_paragraph(
        "Firmware build 4.2.1 entered final release-candidate verification on November 10 with no "
        "blocker defects remaining in automated hardware-in-the-loop suites."
    )
    bullets_sec2 = [
        (
            "List Bullet",
            "Automated regression testing passed 1,480 of 1,484 cases on the first full cycle.",
        ),
        (
            "List Bullet 2",
            "Four telemetry timeout warnings were traced to a mock-sensor test harness configuration.",
        ),
        (
            "List Bullet 2",
            "Full re-run with updated harness thresholds is scheduled for November 14 at 6:00 PM.",
        ),
        (
            "List Bullet",
            "Customer documentation and field installation quick-start guides completed legal review.",
        ),
        (
            "List Bullet 2",
            "English, French, and Spanish PDF manuals will publish to the partner portal on November 20.",
        ),
    ]
    for style_name, text in bullets_sec2:
        bp = doc.add_paragraph(text, style=style_name)
        bp.paragraph_format.space_after = Pt(3)

    # Agenda Section 3 with numbered decisions
    doc.add_heading("3. Key Decisions", level=2)
    decisions = [
        "Confirm November 24, 2025 as the commercial launch date, subject to zero critical defects in the November 14 regression re-run.",
        "Approve $42,000 from the Q4 operations contingency reserve to fund expedited air freight for the 1,800 Midwest power adapters.",
        "Limit week-one shipments to North American enterprise accounts before opening general partner ordering on December 1.",
        "Distribute the updated tier-2 engineering escalation roster to all regional support desks no later than November 18.",
    ]
    for decision in decisions:
        dp = doc.add_paragraph(decision, style="List Number")
        dp.paragraph_format.space_after = Pt(4)

    # Agenda Section 4 with Action Items table
    doc.add_heading("4. Action Items", level=2)

    action_items = [
        (
            "Jane Doe",
            "Authorize air-freight purchase order for 1,800 Midwest power adapters and confirm dock delivery slot.",
            "Nov 14, 2025",
        ),
        (
            "John Lee",
            "Complete regression re-run for firmware 4.2.1 and circulate formal QA sign-off memo.",
            "Nov 15, 2025",
        ),
        (
            "Elena Morales",
            "Publish updated tier-2 escalation matrix and brief regional support leads.",
            "Nov 18, 2025",
        ),
        (
            "Priya Patel",
            "Upload localized quick-start guides to the partner portal and notify launch-cohort accounts.",
            "Nov 20, 2025",
        ),
        (
            "Marcus Grant",
            "Reconcile Q4 contingency reserve ledger and issue updated launch cost variance summary.",
            "Nov 21, 2025",
        ),
    ]
    assert len(action_items) == 5

    col_widths = [1.45, 4.15, 1.2]
    table = doc.add_table(rows=2 + len(action_items), cols=3)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_widths(table, col_widths)

    # Row 0: single cell merged across all 3 columns with "Action items"
    row0 = table.rows[0]
    set_row_cant_split(row0)
    merged = table.cell(0, 0).merge(table.cell(0, 2))
    set_cell_shading(merged, "1F4E79")
    set_cell_margins(merged, top=65, bottom=65, left=100, right=100)
    write_cell_text(
        merged,
        "Action items",
        bold=True,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        font_size_pt=10.5,
        color=RGBColor(0xFF, 0xFF, 0xFF),
        width_in=sum(col_widths),
    )

    # Row 1: bold column headers Owner / Task / Due
    row1 = table.rows[1]
    set_row_cant_split(row1)
    set_row_header(row1)
    for c_idx, header_text in enumerate(["Owner", "Task", "Due"]):
        cell = row1.cells[c_idx]
        set_cell_shading(cell, "D9E2F3")
        set_cell_margins(cell, top=55, bottom=55, left=90, right=90)
        write_cell_text(
            cell,
            header_text,
            bold=True,
            align=WD_ALIGN_PARAGRAPH.LEFT,
            font_size_pt=9.5,
            color=NAVY,
            width_in=col_widths[c_idx],
        )

    # Rows 2..6: 5 action item rows
    for r_idx, (owner, task, due) in enumerate(action_items, start=2):
        row = table.rows[r_idx]
        set_row_cant_split(row)
        shade = "F8FAFC" if r_idx % 2 == 1 else None
        for c_idx, val in enumerate([owner, task, due]):
            cell = row.cells[c_idx]
            if shade:
                set_cell_shading(cell, shade)
            set_cell_margins(cell, top=55, bottom=55, left=90, right=90)
            write_cell_text(
                cell,
                val,
                bold=(c_idx == 0),
                align=WD_ALIGN_PARAGRAPH.LEFT,
                font_size_pt=9.5,
                width_in=col_widths[c_idx],
            )

    # Sign-off line with left tab stops at 0, 1.5 in, 3.5 in, 5 in
    sig_p = doc.add_paragraph()
    sig_p.paragraph_format.space_before = Pt(18)
    sig_p.paragraph_format.space_after = Pt(0)
    for pos_in in (0.0, 1.5, 3.5, 5.0):
        sig_p.paragraph_format.tab_stops.add_tab_stop(
            Inches(pos_in), WD_TAB_ALIGNMENT.LEFT
        )
    sig_run = sig_p.add_run("Prepared by:\tJane Doe\tApproved by:\tJohn Lee")
    sig_run.font.size = Pt(10.0)

    doc.save(output_path)


# ---------------------------------------------------------------------------
# File 3: newsletter.docx
# ---------------------------------------------------------------------------


def build_newsletter(output_path: str) -> None:
    doc = Document()
    configure_normal_style(doc, size_pt=10.0)

    # Section 1: One-column masthead (Letter portrait)
    sec1 = doc.sections[0]
    set_page_letter_portrait(sec1, top=0.75, bottom=0.75, left=0.75, right=0.75)

    masthead_p = doc.add_paragraph()
    masthead_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    masthead_p.paragraph_format.space_before = Pt(0)
    masthead_p.paragraph_format.space_after = Pt(2)
    masthead_r = masthead_p.add_run("THE MERIDIAN DISPATCH")
    masthead_r.bold = True
    masthead_r.font.size = Pt(26)
    masthead_r.font.color.rgb = NAVY

    issue_p = doc.add_paragraph()
    issue_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    issue_p.paragraph_format.space_before = Pt(0)
    issue_p.paragraph_format.space_after = Pt(10)
    set_paragraph_border(issue_p, "bottom", color_hex="1F4E79", sz="12", space="6")
    issue_r = issue_p.add_run(
        "Volume 14, Issue 3   |   Autumn 2025   |   Employee & Partner Newsletter"
    )
    issue_r.font.size = Pt(10.5)
    issue_r.font.color.rgb = MUTED_GRAY

    # Continuous section break into a 2-column Letter portrait section
    sec2 = doc.add_section(WD_SECTION.CONTINUOUS)
    set_page_letter_portrait(sec2, top=0.75, bottom=0.75, left=0.75, right=0.75)
    set_section_columns(sec2, num=2, space_twips=720)

    # Article 1
    doc.add_heading("Austin Automation Lab Opens Its Doors", level=2)
    doc.add_paragraph(
        "After fourteen months of construction and equipment commissioning, Meridian's new "
        "18,000-square-foot Automation Validation Lab officially opened in north Austin on "
        "October 20. The facility houses twelve climate-controlled endurance chambers, an "
        "acoustic testing bay, and dedicated workspaces for forty-five electrical and firmware "
        "engineers supporting North American product lines."
    )
    doc.add_paragraph(
        "Bringing environmental screening in-house trims prototype qualification cycles from "
        "nine weeks to under four weeks. Customer engineering teams can now observe live "
        "load-cycling trials either on site or through high-definition telemetry streams, "
        "accelerating joint integration reviews ahead of 2026 platform launches."
    )

    # Article 2
    doc.add_heading("Packaging Redesign Cuts Waste by 40 Percent", level=2)
    doc.add_paragraph(
        "A cross-functional packaging audit launched in January has eliminated single-use foam "
        "inserts across ninety percent of domestic hardware shipments. Replacing expanded "
        "polystyrene with molded recycled pulp trays reduced total annual packaging weight by "
        "38 metric tons while improving pallet density on outbound freight lanes."
    )
    doc.add_paragraph(
        "Transit damage claims simultaneously declined by eighteen percent during the third "
        "quarter because the nested pulp geometry absorbs corner impacts more evenly. Lessons "
        "from the North American rollout will guide similar supplier transitions across our "
        "European distribution centers beginning in Q1 2026."
    )

    # Pull-quote paragraph in 14 pt italic
    pq = doc.add_paragraph()
    pq.paragraph_format.left_indent = Inches(0.18)
    pq.paragraph_format.right_indent = Inches(0.1)
    pq.paragraph_format.space_before = Pt(8)
    pq.paragraph_format.space_after = Pt(10)
    set_paragraph_border(pq, "left", color_hex="1F4E79", sz="18", space="8")
    pq_run = pq.add_run(
        "\u201cCutting packaging waste by forty percent proved that operational efficiency "
        "and environmental stewardship reinforce each other.\u201d \u2014 Maya Lin, Head of Supply Chain"
    )
    pq_run.italic = True
    pq_run.font.size = Pt(14)
    pq_run.font.color.rgb = NAVY

    # Article 3
    doc.add_heading("Mentorship Program Welcomes Third Cohort", level=2)
    doc.add_paragraph(
        "Sixty-four employees across nine offices have paired up for the third annual Meridian "
        "Cross-Discipline Mentorship Cohort. Participants meet twice a month over six months "
        "to share leadership habits, explore adjacent technical tracks, and collaborate on "
        "practical process-improvement proposals."
    )
    doc.add_paragraph(
        "Alumni feedback from the 2024 cohort highlighted stronger cross-site relationships "
        "and faster onboarding for newly promoted team leads. Program coordinators also added "
        "optional monthly roundtables on customer discovery, financial literacy, and technical "
        "writing open to all staff."
    )

    # Article 4
    doc.add_heading("Winter Town Hall and Benefits Enrollment", level=2)
    doc.add_paragraph(
        "The Q4 All-Hands Town Hall will convene on December 4 at 11:00 AM EST with live "
        "translation captions and regional watch rooms in Boston, Austin, Munich, and Singapore. "
        "Executive leadership will review FY2025 milestones, preview next year's research "
        "priorities, and take live questions submitted through the intranet portal."
    )
    doc.add_paragraph(
        "Employees are also reminded that the annual benefits election window closes at 5:00 PM "
        "EST on December 12. Human Resources will host daily virtual drop-in clinics during "
        "the first two weeks of December to assist with health plan comparisons and retirement "
        "contribution updates."
    )

    # Small 3x3 table with no borders (no table style, no borders)
    tbl_label = doc.add_paragraph()
    tbl_label.paragraph_format.space_before = Pt(6)
    tbl_label.paragraph_format.space_after = Pt(3)
    tbl_label.paragraph_format.keep_with_next = True
    tbl_label_r = tbl_label.add_run("Key Upcoming Dates")
    tbl_label_r.bold = True
    tbl_label_r.font.size = Pt(10.0)
    tbl_label_r.font.color.rgb = NAVY

    nb_widths = [1.25, 0.95, 0.95]
    nb_table = doc.add_table(rows=3, cols=3)
    set_table_no_borders(nb_table)
    set_table_widths(nb_table, nb_widths)

    nb_data = [
        ("Event", "Date", "Format"),
        ("All-Hands Town Hall", "Dec 4, 2025", "Hybrid"),
        ("Benefits Deadline", "Dec 12, 2025", "Portal"),
    ]
    for r_idx, row_vals in enumerate(nb_data):
        row = nb_table.rows[r_idx]
        set_row_cant_split(row)
        for c_idx, val in enumerate(row_vals):
            cell = row.cells[c_idx]
            set_cell_margins(cell, top=30, bottom=30, left=40, right=40)
            write_cell_text(
                cell,
                val,
                bold=(r_idx == 0),
                align=WD_ALIGN_PARAGRAPH.LEFT,
                font_size_pt=9.0,
                color=NAVY if r_idx == 0 else DARK_TEXT,
                width_in=nb_widths[c_idx],
            )

    # Closing line with URL
    closing_p = doc.add_paragraph()
    closing_p.paragraph_format.space_before = Pt(10)
    closing_p.paragraph_format.space_after = Pt(0)
    closing_p.add_run("Read the full archive and submit story ideas at ")
    url = "https://intranet.meridian-industrial.example/dispatch"
    add_hyperlink(closing_p, url, url)
    closing_p.add_run(".")

    doc.save(output_path)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_b.py OUTPUT_DIR\n")
        return 2

    output_dir = argv[1]
    os.makedirs(output_dir, exist_ok=True)

    build_financial_report(os.path.join(output_dir, "financial_report.docx"))
    build_meeting_minutes(os.path.join(output_dir, "meeting_minutes.docx"))
    build_newsletter(os.path.join(output_dir, "newsletter.docx"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))