#!/usr/bin/env python3
"""Generate deterministic benchmark PDFs and matching Textract-style ground truth."""

from __future__ import annotations

import json
import os
import re
import sys
from typing import Any

import pymupdf

# Page dimensions in points
LETTER_W, LETTER_H = 612.0, 792.0
A4_W, A4_H = 595.0, 842.0
MARGIN = 54.0  # >= 50 pt on all four sides

FIXED_PDF_DATE = "D:20250215120000Z"

# High-contrast dark ink palette (no white or invisible text)
INK = (0.08, 0.09, 0.11)
MUTED = (0.30, 0.33, 0.38)
RULE_COLOR = (0.48, 0.51, 0.56)
GRID_COLOR = (0.24, 0.27, 0.31)
HEADER_FILL = (0.91, 0.93, 0.96)
KPI_FILL = (0.96, 0.97, 0.98)
TOTAL_FILL = (0.94, 0.95, 0.97)

SUP_TOKEN_RE = re.compile(r"(\[\^\d+\])")


def text_width(text: str, fontname: str, fontsize: float) -> float:
    """Measure string width in points using PyMuPDF Base-14 font metrics."""
    if not text:
        return 0.0
    return float(pymupdf.get_text_length(text, fontname=fontname, fontsize=fontsize))


def wrap_text(text: str, max_width: float, fontname: str, fontsize: float) -> list[str]:
    """Word-wrap plain text to fit within max_width points."""
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}" if current else word
        if text_width(candidate, fontname, fontsize) <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
                current = ""
            if text_width(word, fontname, fontsize) <= max_width:
                current = word
            else:
                chunk = ""
                for ch in word:
                    if chunk and text_width(chunk + ch, fontname, fontsize) > max_width:
                        lines.append(chunk)
                        chunk = ch
                    else:
                        chunk += ch
                current = chunk
    if current:
        lines.append(current)
    return lines


def parse_rich_word(word: str) -> list[tuple[str, bool]]:
    """Split a word containing [^N] footnote markers into (text, is_superscript) segments."""
    parts = SUP_TOKEN_RE.split(word)
    runs: list[tuple[str, bool]] = []
    for part in parts:
        if not part:
            continue
        if part.startswith("[^") and part.endswith("]"):
            runs.append((part[2:-1], True))
        else:
            runs.append((part, False))
    return runs


def merge_adjacent_runs(runs: list[tuple[str, bool]]) -> list[tuple[str, bool]]:
    """Coalesce adjacent runs with the same superscript flag for a clean PDF text layer."""
    merged: list[tuple[str, bool]] = []
    for seg, is_sup in runs:
        if merged and merged[-1][1] == is_sup:
            merged[-1] = (merged[-1][0] + seg, is_sup)
        else:
            merged.append((seg, is_sup))
    return merged


def rich_runs_width(
    runs: list[tuple[str, bool]], fontname: str, fontsize: float, sup_size: float
) -> float:
    """Measure total width of mixed normal/superscript runs."""
    total = 0.0
    for seg, is_sup in runs:
        total += text_width(seg, fontname, sup_size if is_sup else fontsize)
    return total


def wrap_rich_text(
    text: str, max_width: float, fontname: str, fontsize: float, sup_size: float
) -> list[list[tuple[str, bool]]]:
    """Word-wrap paragraph text that may contain [^N] inline superscript markers."""
    words = text.split()
    if not words:
        return [[]]
    space_w = text_width(" ", fontname, fontsize)
    lines: list[list[tuple[str, bool]]] = []
    cur_runs: list[tuple[str, bool]] = []
    cur_w = 0.0

    for word in words:
        word_runs = parse_rich_word(word)
        word_w = rich_runs_width(word_runs, fontname, fontsize, sup_size)
        needed = word_w if not cur_runs else (space_w + word_w)
        if cur_runs and cur_w + needed > max_width:
            lines.append(merge_adjacent_runs(cur_runs))
            cur_runs = list(word_runs)
            cur_w = word_w
        else:
            if cur_runs:
                cur_runs.append((" ", False))
                cur_w += space_w
            cur_runs.extend(word_runs)
            cur_w += word_w

    if cur_runs:
        lines.append(merge_adjacent_runs(cur_runs))
    return lines


def draw_rich_line(
    page: Any,
    x: float,
    baseline_y: float,
    runs: list[tuple[str, bool]],
    fontname: str,
    fontsize: float,
    sup_size: float,
    sup_raise: float,
    color: tuple[float, float, float] = INK,
) -> None:
    """Render a line containing normal text and raised superscript markers."""
    cur_x = x
    for seg, is_sup in runs:
        fs = sup_size if is_sup else fontsize
        y = baseline_y - sup_raise if is_sup else baseline_y
        page.insert_text((cur_x, y), seg, fontname=fontname, fontsize=fs, color=color)
        cur_x += text_width(seg, fontname, fs)


def draw_dotted_leader_line(
    page: Any,
    x_left: float,
    x_right: float,
    baseline_y: float,
    left_text: str,
    right_text: str,
    left_font: str,
    right_font: str,
    fontsize: float,
    dot_font: str = "helv",
    color: tuple[float, float, float] = INK,
    dot_color: tuple[float, float, float] = MUTED,
    gap: float = 5.0,
    leader_end_cap: float | None = None,
) -> None:
    """Draw left text, a run of '.' leader characters, then right-aligned text in reading order."""
    left_w = text_width(left_text, left_font, fontsize)
    right_w = text_width(right_text, right_font, fontsize)
    right_x = x_right - right_w

    page.insert_text((x_left, baseline_y), left_text, fontname=left_font, fontsize=fontsize, color=color)

    dot_start = x_left + left_w + gap
    dot_limit = right_x - gap
    if leader_end_cap is not None:
        dot_limit = min(dot_limit, leader_end_cap)

    dot_w = text_width(".", dot_font, fontsize)
    avail = dot_limit - dot_start
    if dot_w > 0 and avail >= dot_w * 3:
        count = int(avail // dot_w)
        dots = "." * count
        while count > 0 and text_width(dots, dot_font, fontsize) > avail:
            count -= 1
            dots = "." * count
        if dots:
            page.insert_text((dot_start, baseline_y), dots, fontname=dot_font, fontsize=fontsize, color=dot_color)

    page.insert_text((right_x, baseline_y), right_text, fontname=right_font, fontsize=fontsize, color=color)


def make_truth(pdf_filename: str) -> dict[str, Any]:
    """Create the ground-truth dictionary with exact required top-level keys."""
    return {
        "document": pdf_filename,
        "headings": [],
        "list_items": [],
        "tables": [],
        "checkboxes": [],
    }


def record_heading(truth: dict[str, Any], text: str, level: int) -> None:
    truth["headings"].append({"text": text, "level": level})


def record_list_item(truth: dict[str, Any], text: str, label: str | None) -> None:
    truth["list_items"].append({"text": text, "label": label})


def record_table(
    truth: dict[str, Any],
    caption: str | None,
    header_rows: int,
    cells: list[list[str | None]],
    merges: list[list[int]],
) -> None:
    truth["tables"].append(
        {
            "caption": caption,
            "header_rows": header_rows,
            "cells": cells,
            "merges": merges,
        }
    )


def record_checkbox(truth: dict[str, Any], checked: bool, in_table: bool, kind: str) -> None:
    truth["checkboxes"].append({"checked": checked, "in_table": in_table, "kind": kind})


def save_document(
    doc: Any, truth: dict[str, Any], out_dir: str, stem: str, title: str
) -> None:
    """Save deterministic PDF and matching truth JSON into out_dir."""
    doc.set_metadata(
        {
            "title": title,
            "author": "Benchmark Document Generator",
            "subject": f"Synthetic benchmark document: {stem}",
            "keywords": "benchmark, layout, tables",
            "creator": "gen_bench_k.py",
            "producer": "PyMuPDF",
            "creationDate": FIXED_PDF_DATE,
            "modDate": FIXED_PDF_DATE,
        }
    )
    pdf_path = os.path.join(out_dir, f"{stem}.pdf")
    truth_path = os.path.join(out_dir, f"{stem}.truth.json")
    doc.save(pdf_path, garbage=3, deflate=True, no_new_id=True)
    doc.close()
    with open(truth_path, "w", encoding="utf-8") as fh:
        json.dump(truth, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


# ---------------------------------------------------------------------------
# 1. annual_letter.pdf (2 pages, Letter)
# ---------------------------------------------------------------------------

def build_annual_letter(out_dir: str) -> None:
    stem = "annual_letter"
    doc = pymupdf.open()
    truth = make_truth(f"{stem}.pdf")

    letterhead = {
        "company": "MERIDIAN INDUSTRIAL HOLDINGS, INC.",
        "address": "420 Harborview Plaza, Suite 1400, Boston, MA 02110",
        "phone": "Tel: (617) 555-0194  |  www.meridianholdings.example",
    }
    doc_title = "2024 Annual Shareholder Letter"
    letter_date = "February 14, 2025"

    # Financial figures constructed so every breakdown adds up exactly
    rev_components = 812.4
    rev_automation = 607.6
    rev_total = rev_components + rev_automation  # 1420.0
    op_income = 264.1
    op_margin = round(op_income / rev_total * 100.0, 1)  # 18.6%
    fcf_dividends = 92.0
    fcf_buybacks = 64.5
    fcf_debt = 62.0
    fcf_total = fcf_dividends + fcf_buybacks + fcf_debt  # 218.5
    rd_core = 39.4
    rd_software = 18.6
    rd_total = rd_core + rd_software  # 58.0

    footnotes = [
        ("1", "Organic revenue and Adjusted EBITDA figures exclude the divested Specialty Coatings unit sold in March 2024."),
        ("2", "Operating margin is presented on a non-GAAP basis excluding $8.4 million in facility consolidation expenses."),
    ]

    blocks: list[tuple[str, str]] = [
        ("para", "Dear Fellow Shareholders,"),
        (
            "para",
            "Fiscal 2024 was a year of steady execution across every business unit at Meridian Industrial Holdings. "
            "Despite uneven freight costs in the first half and prolonged customer destocking in European markets, our "
            "teams delivered record revenue, expanded margins, and strengthened the balance sheet. The results reflect "
            "three years of disciplined capital investment in automated machining lines and direct field service.",
        ),
        ("heading", "Financial Performance"),
        (
            "para",
            f"Consolidated revenue reached ${rev_total:,.1f} million[^1], representing 7.4 percent growth over the prior "
            f"year. Industrial Components generated ${rev_components:.1f} million on resilient aftermarket replacement "
            f"demand, while Precision Automation contributed ${rev_automation:.1f} million as food processing and "
            "medical device manufacturers accelerated factory upgrades. Together, these two segments delivered balanced "
            "quarterly cadence with book-to-bill ratios remaining above 1.04 throughout all four quarters.",
        ),
        (
            "para",
            f"Adjusted operating income rose to ${op_income:.1f} million, producing an operating margin of "
            f"{op_margin:.1f} percent[^2], an improvement of 110 basis points compared with 2023. Margin expansion was "
            "driven by higher plant utilization in Ohio and North Carolina, selective pricing adjustments on custom "
            "assemblies, and lower warranty claims following our quality engineering initiative.",
        ),
        ("heading", "Operational Discipline"),
        (
            "para",
            "Across our fourteen manufacturing sites, on-time delivery climbed from 93.8 percent to 97.2 percent while "
            "recordable safety incidents declined by 22 percent. Plant managers standardized preventive maintenance "
            "schedules and introduced real-time spindle monitoring on high-volume CNC work cells, cutting unplanned "
            "downtime by nearly 4,800 machine hours over the full year.",
        ),
        (
            "para",
            "Working capital discipline remained equally sharp. By reorganizing raw material replenishment into weekly "
            "kanban cycles with our top thirty alloy suppliers, we reduced raw inventory days by nine days without "
            "compromising lead times on rush orders. Shorter production cycles enabled regional service depots to fulfill "
            "94 percent of standard spare-parts shipments within twenty-four hours.",
        ),
        ("heading", "Supply Chain and Manufacturing"),
        (
            "para",
            "During the second quarter, we completed the expansion of our Columbus assembly center, adding 48,000 square "
            "feet of climate-controlled testing floor and four automated calibration benches. All production transfers "
            "from two leased satellite warehouses concluded ahead of schedule in September, eliminating redundant freight "
            "shuttles and reducing annual occupancy costs by $3.6 million.",
        ),
        (
            "para",
            "We also qualified twelve secondary domestic suppliers for precision castings and servo housings. Dual "
            "sourcing now covers 86 percent of our critical bill-of-materials spend, up from 64 percent two years ago. "
            "That resilience proved valuable during autumn port disruptions, when our fulfillment schedules remained "
            "intact and customer backlogs did not slip.",
        ),
        ("heading", "Engineering and Product Innovation"),
        (
            "para",
            f"Research and development investment totaled ${rd_total:.1f} million, or 4.1 percent of revenue, split "
            f"between ${rd_core:.1f} million in mechanical actuator platforms and ${rd_software:.1f} million in embedded "
            "diagnostics firmware. Our engineers filed 19 utility patents covering low-friction valve seals and "
            "predictive wear sensors that alert plant operators weeks before a component requires scheduled replacement.",
        ),
        (
            "para",
            "Customer adoption of our remote diagnostics module exceeded initial expectations, reaching 420 installed "
            "production lines by December. Recurring software and calibration subscriptions now contribute a growing, "
            "high-margin revenue stream that deepens multi-year relationships with our largest industrial accounts.",
        ),
        ("heading", "Capital Allocation"),
        (
            "para",
            f"Strong earnings conversion and disciplined inventory control generated ${fcf_total:.1f} million in free "
            "cash flow, equal to 108 percent of net income. We deployed that cash across three priorities: "
            f"${fcf_dividends:.1f} million in regular quarterly dividends to shareholders, ${fcf_buybacks:.1f} million "
            f"in open-market share repurchases at an average price of $68.40 per share, and ${fcf_debt:.1f} million in "
            "voluntary term-loan principal repayments.",
        ),
        (
            "para",
            "At year-end, net debt stood at 1.1 times Adjusted EBITDA, giving us substantial flexibility to fund organic "
            "engineering roadmaps and evaluate bolt-on acquisitions. Our acquisition criteria remain unchanged: we look "
            "for niche engineered-component businesses with high switching costs, recurring aftermarket sales, and "
            "cultural alignment with our decentralized operating model.",
        ),
        ("heading", "People and Sustainability"),
        (
            "para",
            "Building durable industrial franchises starts with skilled technicians and engineers. In 2024, we expanded "
            "our registered apprenticeship partnership with four technical colleges, graduating 68 certified machinists "
            "and mechatronics specialists who transitioned directly into full-time plant roles. Voluntary turnover "
            "among hourly production staff fell to 7.8 percent, the lowest level in company history.",
        ),
        (
            "para",
            "On the environmental front, closed-loop coolant filtration and rooftop solar installations at three "
            "Midwest facilities lowered Scope 1 and Scope 2 emissions intensity by 13 percent relative to our 2022 "
            "baseline while trimming annual utility bills by $1.9 million. Each project met our internal three-year "
            "payback threshold.",
        ),
        ("heading", "Governance and Risk Oversight"),
        (
            "para",
            "Sound governance underpins every operational target we set. During 2024, the Board of Directors welcomed "
            "two independent members with deep experience in industrial automation and global treasury management. "
            "The Audit Committee also completed a comprehensive cybersecurity tabletop exercise across all fourteen "
            "sites, validating backup recovery objectives and tightening vendor access reviews.",
        ),
        (
            "para",
            "Executive compensation remains tightly linked to long-term shareholder returns: 65 percent of senior "
            "leadership incentive awards depend on three-year return on invested capital and free cash flow conversion. "
            "Every business unit president holds meaningful equity ownership, reinforcing a culture of prudent "
            "stewardship rather than short-term quarterly optimization.",
        ),
        ("heading", "Outlook for 2025"),
        (
            "para",
            "We enter 2025 with a funded backlog of $418.0 million, up 9.2 percent from the start of last year. Our "
            "engineering teams are preparing to launch six new modular actuator families designed for lower energy draw "
            "and simpler field diagnostics. Early customer trials across North American packaging plants have confirmed "
            "14 percent power savings and faster commissioning times.",
        ),
        (
            "para",
            "Macroeconomic conditions will inevitably present fresh variables, including shifting tariff schedules and "
            "tight skilled-labor markets. Nevertheless, our regional manufacturing footprint, recurring service base, "
            "and conservative leverage position Meridian to compound earnings steadily through the cycle. For full-year "
            "2025, we expect organic revenue growth between 5 percent and 7 percent alongside continued margin progress.",
        ),
        (
            "para",
            "None of these milestones would be possible without the dedication of our 3,450 employees across North "
            "America and Europe. Their daily attention to craftsmanship, safety, and customer service is the foundation "
            "of our long-term value creation. Thank you for your continued trust and partnership.",
        ),
        ("para", "Sincerely,"),
        ("para", "Marcus V. Ellison"),
        ("para", "President and Chief Executive Officer"),
    ]

    gutter = 12.0
    usable_w = LETTER_W - 2 * MARGIN
    col_w = (usable_w - gutter) / 2.0
    col_xs = [MARGIN, MARGIN + col_w + gutter]

    body_font = "tiro"
    body_size = 9.5
    body_lh = 13.0
    sup_size = 6.5
    sup_raise = 3.2
    head_font = "hebo"
    head_size = 11.0
    head_lh = 14.5

    # Page 1: letterhead, title, date, and reserved bottom footnotes
    page1 = doc.new_page(width=LETTER_W, height=LETTER_H)
    y = MARGIN
    page1.insert_text((MARGIN, y + 8.0), letterhead["company"], fontname="helv", fontsize=9.5, color=INK)
    addr_w = text_width(letterhead["address"], "helv", 8.5)
    page1.insert_text((LETTER_W - MARGIN - addr_w, y + 7.5), letterhead["address"], fontname="helv", fontsize=8.5, color=MUTED)
    y += 13.0
    phone_w = text_width(letterhead["phone"], "helv", 8.5)
    page1.insert_text((LETTER_W - MARGIN - phone_w, y + 7.5), letterhead["phone"], fontname="helv", fontsize=8.5, color=MUTED)
    y += 14.0
    page1.draw_line((MARGIN, y), (LETTER_W - MARGIN, y), color=RULE_COLOR, width=0.8)
    y += 22.0

    # Document title (level 0)
    page1.insert_text((MARGIN, y + 12.5), doc_title, fontname="hebo", fontsize=16.0, color=INK)
    record_heading(truth, doc_title, 0)
    y += 20.0
    page1.insert_text((MARGIN, y + 8.0), letter_date, fontname="heit", fontsize=9.5, color=MUTED)
    y += 20.0
    col_top_p1 = y

    # Measure and render Page 1 footnotes at the bottom under a short rule
    fn_font = "tiro"
    fn_size = 8.0
    fn_lh = 10.5
    fn_rendered: list[tuple[str, list[str]]] = []
    fn_total_h = 10.0
    for num, fn_text in footnotes:
        prefix_w = text_width(f"{num} ", fn_font, fn_size)
        wrapped = wrap_text(fn_text, usable_w - prefix_w, fn_font, fn_size)
        fn_rendered.append((num, wrapped))
        fn_total_h += len(wrapped) * fn_lh + 2.0

    fn_rule_y = LETTER_H - MARGIN - fn_total_h
    p1_col_bottom = fn_rule_y - 12.0

    page1.draw_line((MARGIN, fn_rule_y), (MARGIN + 144.0, fn_rule_y), color=RULE_COLOR, width=0.6)
    fy = fn_rule_y + 8.0
    for num, wrapped in fn_rendered:
        prefix_w = text_width(f"{num} ", fn_font, fn_size)
        page1.insert_text((MARGIN, fy + 4.0), num, fontname=fn_font, fontsize=6.0, color=MUTED)
        for line in wrapped:
            page1.insert_text((MARGIN + prefix_w, fy + 6.5), line, fontname=fn_font, fontsize=fn_size, color=MUTED)
            fy += fn_lh
        fy += 2.0

    # Two-column flow: left column fills first, then right column
    cur_page = page1
    page_idx = 0
    col_idx = 0
    cur_y = col_top_p1
    col_bottom = p1_col_bottom

    def advance_column() -> None:
        nonlocal cur_page, page_idx, col_idx, cur_y, col_bottom
        if col_idx == 0:
            col_idx = 1
            cur_y = col_top_p1 if page_idx == 0 else MARGIN
        else:
            cur_page = doc.new_page(width=LETTER_W, height=LETTER_H)
            page_idx += 1
            col_idx = 0
            cur_y = MARGIN
            col_bottom = LETTER_H - MARGIN

    for kind, content in blocks:
        if kind == "heading":
            col_start_y = col_top_p1 if page_idx == 0 else MARGIN
            top_pad = 8.0 if cur_y > col_start_y else 0.0
            h_lines = wrap_text(content, col_w, head_font, head_size)
            needed_h = top_pad + len(h_lines) * head_lh + 4.0 + 2 * body_lh
            if cur_y + needed_h > col_bottom:
                advance_column()
                top_pad = 0.0
            cur_y += top_pad
            for line in h_lines:
                cur_page.insert_text(
                    (col_xs[col_idx], cur_y + head_size * 0.8),
                    line,
                    fontname=head_font,
                    fontsize=head_size,
                    color=INK,
                )
                cur_y += head_lh
            record_heading(truth, content, 1)
            cur_y += 3.0
        else:
            rich_lines = wrap_rich_text(content, col_w, body_font, body_size, sup_size)
            for line_runs in rich_lines:
                if cur_y + body_lh > col_bottom:
                    advance_column()
                draw_rich_line(
                    cur_page,
                    col_xs[col_idx],
                    cur_y + body_size * 0.8,
                    line_runs,
                    body_font,
                    body_size,
                    sup_size,
                    sup_raise,
                    INK,
                )
                cur_y += body_lh
            cur_y += 2.0 if content in ("Sincerely,", "Marcus V. Ellison") else 6.0

    save_document(doc, truth, out_dir, stem, doc_title)


# ---------------------------------------------------------------------------
# 2. price_list.pdf (2 pages, A4)
# ---------------------------------------------------------------------------

def build_price_list(out_dir: str) -> None:
    stem = "price_list"
    doc = pymupdf.open()
    truth = make_truth(f"{stem}.pdf")

    doc_title = "2025 Wholesale Hardware Price List"
    subtitle = "Northstar Industrial Supply  |  Effective January 1, 2025  |  All Prices in USD"

    sections: list[tuple[str, list[tuple[str, float]]]] = [
        (
            "Fasteners",
            [
                ("Stainless Hex Bolt M8 x 40mm (Box of 100)", 18.50),
                ("Stainless Hex Bolt M10 x 60mm (Box of 100)", 26.40),
                ("Zinc-Plated Carriage Bolt 3/8 x 3 in (Box of 50)", 19.75),
                ("Flanged Lock Nut M8 Grade 8.8 (Box of 200)", 14.20),
                ("Nylon Insert Lock Nut M10 (Box of 100)", 12.80),
                ("Flat Fender Washer 3/8 in Galvanized (Box of 250)", 11.60),
                ("Split Lock Washer M12 Stainless (Box of 100)", 13.90),
                ("Self-Drilling Sheet Metal Screw #10 x 1 in (Box of 500)", 22.30),
                ("Socket Head Cap Screw M6 x 25mm Black Oxide (Box of 100)", 16.45),
            ],
        ),
        (
            "Hinges",
            [
                ("Heavy-Duty Ball Bearing Butt Hinge 4.5 x 4.5 in", 17.80),
                ("Stainless Continuous Piano Hinge 48 in", 31.25),
                ("Weld-On Barrel Hinge 5/8 in Steel (Pair)", 15.60),
                ("Spring-Loaded Self-Closing Door Hinge 4 in", 21.90),
                ("Concealed European Cup Hinge 110-Degree (Pair)", 12.40),
                ("Strap Barn Gate Hinge 12 in Black Powder Coat", 24.50),
                ("Lift-Off Flag Hinge 3.5 in Left-Hand Stainless", 19.10),
                ("T-Hinge Galvanized 8 in Heavy Gauge (Pair)", 16.75),
                ("Double-Acting Swinging Cafe Door Hinge 5 in", 28.60),
            ],
        ),
        (
            "Brackets & Supports",
            [
                ("Corner Reinforcing Angle Bracket 3 x 3 in (Pack of 10)", 14.90),
                ("Heavy-Duty Shelving L-Bracket 12 x 14 in", 13.40),
                ("Galvanized Joist Hanger 2 x 8 in (Pack of 25)", 38.50),
                ("Slotted Strut Channel 90-Degree Gusset Plate", 9.85),
                ("Stainless Marine Cleat Mounting Backing Plate", 16.20),
                ("Adjustable Post Base Stand-Off 4 x 4 in", 22.75),
                ("Folding Workbench Wall Bracket 18 in (Pair)", 34.90),
                ("Mending Flat Steel Plate 6 x 1.25 in (Pack of 20)", 17.30),
                ("Z-Clip French Cleat Hanger Rail 36 in Aluminum", 23.60),
            ],
        ),
        (
            "Latches & Locks",
            [
                ("Stainless Draw Toggle Latch 350 lb Capacity", 14.35),
                ("Heavy-Duty Padlock Hasp and Staple 4.5 in", 11.95),
                ("Spring-Loaded Barrel Bolt Slide Latch 6 in", 15.80),
                ("Compression Panel Latch Key-Locking Chrome", 29.40),
                ("Magnetic Cabinet Catch 25 lb Pull (Pack of 10)", 18.25),
                ("Gate Gravity Latch Self-Locking Zinc Steel", 16.50),
                ("Flush Slam Latch Marine Grade 316 Stainless", 36.80),
                ("Cam Lock Cylinder 7/8 in Keyed Alike (Pack of 5)", 24.10),
                ("Quarter-Turn Enclosure Wing Knob Latch", 13.70),
            ],
        ),
    ]

    # Single source of truth: 1 header row + 40 body rows (4 section rows + 36 product rows)
    table_headers = ["Product", "Unit Price"]
    table_cells: list[list[str | None]] = [list(table_headers)]
    table_merges: list[list[int]] = []
    draw_rows: list[tuple[str, str, str | None]] = []

    for sec_name, items in sections:
        row_idx = len(table_cells)
        table_cells.append([sec_name, None])
        table_merges.append([row_idx, 0, 1, 2])
        draw_rows.append(("section", sec_name, None))
        for prod_name, price in items:
            price_str = f"${price:,.2f}"
            table_cells.append([prod_name, price_str])
            draw_rows.append(("item", prod_name, price_str))

    record_table(truth, caption=None, header_rows=1, cells=table_cells, merges=table_merges)

    x_left = MARGIN
    x_right = A4_W - MARGIN
    price_col_w = 74.0
    leader_cap = x_right - price_col_w

    footer_font = "helv"
    footer_size = 8.5
    footer_baseline = A4_H - MARGIN
    body_bottom_limit = footer_baseline - 22.0

    page = doc.new_page(width=A4_W, height=A4_H)
    pages = [page]
    y = MARGIN
    page.insert_text((x_left, y + 13.0), doc_title, fontname="hebo", fontsize=16.0, color=INK)
    record_heading(truth, doc_title, 0)
    y += 22.0
    page.insert_text((x_left, y + 8.0), subtitle, fontname="helv", fontsize=9.5, color=MUTED)
    y += 24.0

    # Header row in bold (NO lines anywhere in the table)
    hdr_font = "hebo"
    hdr_size = 10.0
    page.insert_text((x_left, y + 8.5), table_headers[0], fontname=hdr_font, fontsize=hdr_size, color=INK)
    hdr_p_w = text_width(table_headers[1], hdr_font, hdr_size)
    page.insert_text((x_right - hdr_p_w, y + 8.5), table_headers[1], fontname=hdr_font, fontsize=hdr_size, color=INK)
    y += 18.0

    item_font = "helv"
    item_size = 9.5
    item_h = 22.0
    sec_font = "hebo"
    sec_size = 10.0
    sec_h = 26.0

    for row_kind, col0, col1 in draw_rows:
        if row_kind == "section":
            extra_top = 8.0 if y > MARGIN + 30.0 else 0.0
            if y + extra_top + sec_h + item_h > body_bottom_limit:
                page = doc.new_page(width=A4_W, height=A4_H)
                pages.append(page)
                y = MARGIN
                extra_top = 0.0
            y += extra_top
            page.insert_text((x_left, y + 10.0), col0, fontname=sec_font, fontsize=sec_size, color=INK)
            y += sec_h
        else:
            if y + item_h > body_bottom_limit:
                # Continue onto page 2 WITHOUT repeating the header
                page = doc.new_page(width=A4_W, height=A4_H)
                pages.append(page)
                y = MARGIN
            assert col1 is not None
            draw_dotted_leader_line(
                page=page,
                x_left=x_left,
                x_right=x_right,
                baseline_y=y + 9.0,
                left_text=col0,
                right_text=col1,
                left_font=item_font,
                right_font=item_font,
                fontsize=item_size,
                dot_font="helv",
                color=INK,
                dot_color=MUTED,
                gap=5.0,
                leader_end_cap=leader_cap,
            )
            y += item_h

    total_pages = len(pages)
    for idx, p in enumerate((doc[i] for i in range(len(pages))), start=1):   # local fix: stored pages lose their doc
        footer_text = f"Page {idx} of {total_pages}"
        fw = text_width(footer_text, footer_font, footer_size)
        p.insert_text(((A4_W - fw) / 2.0, footer_baseline), footer_text, fontname=footer_font, fontsize=footer_size, color=MUTED)

    save_document(doc, truth, out_dir, stem, doc_title)


# ---------------------------------------------------------------------------
# 3. audit_findings.pdf (2 pages, Letter)
# ---------------------------------------------------------------------------

def build_audit_findings(out_dir: str) -> None:
    stem = "audit_findings"
    doc = pymupdf.open()
    truth = make_truth(f"{stem}.pdf")

    doc_title = "Annual IT General Controls Audit Report"
    meta_line = "Engagement ID: IA-2024-09  |  Review Period: Jan 1 - Dec 31, 2024  |  Issued: January 28, 2025"

    findings_rows = [
        (
            "F-01",
            "Privileged administrator accounts for 14 departed contractors remained active in the ERP directory between 9 and 41 days past termination due to manual offboarding handoffs.",
            "High",
            "IAM Operations",
        ),
        (
            "F-02",
            "Emergency production database patches applied on three weekend maintenance windows lacked post-implementation approval tickets from the Change Advisory Board within the 48-hour policy window.",
            "High",
            "Database Admin",
        ),
        (
            "F-03",
            "Quarterly user access recertifications for the billing subsystem were completed 23 days late in Q3, and manager sign-off records for two regional offices could not be retrieved.",
            "Medium",
            "Platform Security",
        ),
        (
            "F-04",
            "Shared service accounts supporting nightly batch ETL jobs did not rotate credentials on the required 90-day schedule, with four accounts exceeding 180 days without password renewal.",
            "Medium",
            "Data Engineering",
        ),
        (
            "F-05",
            "Firewall rule change logs for the secondary disaster recovery gateway were retained locally for only 30 days instead of forwarding to the central SIEM archive for 365-day retention.",
            "Medium",
            "Network Ops",
        ),
        (
            "F-06",
            "Standard workstation build checklists omitted the updated disk encryption verification step from the October OS baseline.",
            "Low",
            "IT Infrastructure",
        ),
    ]

    high_n = sum(1 for r in findings_rows if r[2] == "High")
    med_n = sum(1 for r in findings_rows if r[2] == "Medium")
    low_n = sum(1 for r in findings_rows if r[2] == "Low")
    total_n = len(findings_rows)

    table_caption = "Table 1: Summary of FY2024 IT General Control Findings"
    table_source = "Source: Internal Audit Testing Workpapers and System Access Logs, Q4 2024 Review."

    verification_items = [
        (
            "1.1",
            "Obtain system-generated configuration exports or automated ticket logs demonstrating that the remediated control operated effectively for at least 30 consecutive days.",
        ),
        (
            "1.2",
            "Re-perform sample testing across at least 15 percent of in-scope production accounts or change records using independent read-only extraction queries.",
        ),
        (
            "1.3",
            "Secure written sign-off from both the assigned control owner and the Vice President of Information Security before changing the issue status to Closed.",
        ),
    ]

    usable_w = LETTER_W - 2 * MARGIN
    bottom_limit = LETTER_H - MARGIN
    page = doc.new_page(width=LETTER_W, height=LETTER_H)
    y = MARGIN

    def ensure_space(needed: float) -> None:
        nonlocal page, y
        if y + needed > bottom_limit:
            page = doc.new_page(width=LETTER_W, height=LETTER_H)
            y = MARGIN

    def draw_heading_block(text: str, level: int) -> None:
        nonlocal y
        size = 16.0 if level == 0 else (13.0 if level == 1 else 11.0)
        lh = size + 4.5
        pad_top = 0.0 if y == MARGIN else (12.0 if level == 1 else 9.0)
        ensure_space(pad_top + lh + 26.0)
        y += pad_top
        for line in wrap_text(text, usable_w, "hebo", size):
            page.insert_text((MARGIN, y + size * 0.8), line, fontname="hebo", fontsize=size, color=INK)
            y += lh
        record_heading(truth, text, level)
        y += 3.0

    def draw_paragraph(
        text: str,
        fontsize: float = 10.0,
        fontname: str = "helv",
        color: tuple[float, float, float] = INK,
        after: float = 7.0,
    ) -> None:
        nonlocal y
        lh = fontsize + 4.0
        for line in wrap_text(text, usable_w, fontname, fontsize):
            ensure_space(lh)
            page.insert_text((MARGIN, y + fontsize * 0.8), line, fontname=fontname, fontsize=fontsize, color=color)
            y += lh
        y += after

    draw_heading_block(doc_title, 0)
    draw_paragraph(meta_line, fontsize=9.0, fontname="helv", color=MUTED, after=10.0)
    page.draw_line((MARGIN, y - 4.0), (LETTER_W - MARGIN, y - 4.0), color=RULE_COLOR, width=0.6)
    y += 4.0

    draw_heading_block("1 Scope", 1)
    draw_paragraph(
        "Internal Audit performed an independent evaluation of Information Technology General Controls (ITGCs) "
        "supporting the enterprise resource planning platform, customer billing system, and core production "
        "databases for fiscal year 2024. The engagement covered logical access management, program change "
        "controls, batch job operations, and security event logging across corporate headquarters and two regional "
        "data centers."
    )

    draw_heading_block("1.1 Objectives", 2)
    draw_paragraph(
        "Our primary objective was to assess whether key preventive and detective IT controls were suitably "
        "designed and operated consistently throughout the review period to safeguard financial reporting integrity "
        "and system availability. Specifically, testing evaluated user provisioning, timely revocation of terminated "
        "accounts, segregation of duties between developers and release administrators, and retention of audit logs."
    )

    draw_heading_block("1.2 Approach", 2)
    draw_paragraph(
        "Audit procedures combined structured walkthroughs with engineering leads, inspection of ticketing and "
        "identity-management configurations, and attribute sampling across 420 user access requests, 185 production "
        "change tickets, and 12 monthly backup recovery drills. Exceptions were validated with system owners and "
        "classified as High, Medium, or Low severity based on likelihood of exploitation and potential financial or "
        "operational impact."
    )

    draw_heading_block("2 Findings", 1)
    draw_paragraph(
        f"Testing identified {total_n} control exceptions in total: {high_n} High severity, {med_n} Medium severity, "
        f"and {low_n} Low severity findings. Management concurred with all observations and assigned remediation "
        "owners with target completion dates in Q1 and Q2 2025. Table 1 summarizes each exception and its assigned "
        "owner."
    )

    # Full-grid findings table (ID, Finding, Severity, Owner)
    headers = ["ID", "Finding", "Severity", "Owner"]
    col_widths = [48.0, 280.0, 66.0, 110.0]  # sum = 504.0
    cell_pad_x = 6.0
    cell_pad_y = 5.0
    tbl_font = "helv"
    tbl_hdr_font = "hebo"
    tbl_size = 9.0
    tbl_lh = 12.2

    header_h = tbl_lh + 2 * cell_pad_y
    measured_body: list[tuple[list[list[str]], float]] = []
    for row in findings_rows:
        wrapped_cols = [
            wrap_text(str(val), col_widths[ci] - 2 * cell_pad_x, tbl_font, tbl_size)
            for ci, val in enumerate(row)
        ]
        max_lines = max(len(c) for c in wrapped_cols)
        rh = max_lines * tbl_lh + 2 * cell_pad_y
        measured_body.append((wrapped_cols, rh))

    min_start_h = 16.0 + header_h + measured_body[0][1] + measured_body[1][1]
    if y + min_start_h > bottom_limit:
        page = doc.new_page(width=LETTER_W, height=LETTER_H)
        y = MARGIN

    page.insert_text((MARGIN, y + 8.0), table_caption, fontname="heit", fontsize=9.5, color=INK)
    y += 14.0

    def draw_grid_header(cur_p: Any, top_y: float) -> float:
        x = MARGIN
        cur_p.draw_rect(
            pymupdf.Rect(MARGIN, top_y, MARGIN + usable_w, top_y + header_h),
            color=GRID_COLOR,
            fill=HEADER_FILL,
            width=0.7,
        )
        for ci, htext in enumerate(headers):
            cw = col_widths[ci]
            if ci > 0:
                cur_p.draw_line((x, top_y), (x, top_y + header_h), color=GRID_COLOR, width=0.6)
            cur_p.insert_text(
                (x + cell_pad_x, top_y + cell_pad_y + tbl_size * 0.8),
                htext,
                fontname=tbl_hdr_font,
                fontsize=tbl_size,
                color=INK,
            )
            x += cw
        return top_y + header_h

    y = draw_grid_header(page, y)
    for wrapped_cols, rh in measured_body:
        if y + rh > bottom_limit:
            page = doc.new_page(width=LETTER_W, height=LETTER_H)
            y = MARGIN
            y = draw_grid_header(page, y)
        page.draw_rect(
            pymupdf.Rect(MARGIN, y, MARGIN + usable_w, y + rh),
            color=GRID_COLOR,
            fill=None,
            width=0.6,
        )
        x = MARGIN
        for ci, lines in enumerate(wrapped_cols):
            cw = col_widths[ci]
            if ci > 0:
                page.draw_line((x, y), (x, y + rh), color=GRID_COLOR, width=0.6)
            ly = y + cell_pad_y
            for line in lines:
                page.insert_text(
                    (x + cell_pad_x, ly + tbl_size * 0.8),
                    line,
                    fontname=tbl_font,
                    fontsize=tbl_size,
                    color=INK,
                )
                ly += tbl_lh
            x += cw
        y += rh

    truth_cells: list[list[str | None]] = [list(headers)] + [[str(v) for v in row] for row in findings_rows]
    record_table(truth, caption=table_caption, header_rows=1, cells=truth_cells, merges=[])

    # "Source: ..." line directly below the table
    y += 4.0
    ensure_space(14.0)
    page.insert_text((MARGIN, y + 7.5), table_source, fontname="heit", fontsize=8.5, color=MUTED)
    y += 18.0

    # Section 3 + numbered list using "1.1", "1.2", "1.3" labels
    draw_heading_block("3 Remediation Steps", 1)
    draw_paragraph(
        "Control owners submitted corrective action plans targeting automated deprovisioning webhooks for IAM "
        "Operations, mandatory ServiceNow escalation checks for emergency database changes, and automated SIEM "
        "log-forwarding alerts across all gateway appliances. High-severity items are scheduled for completion "
        "within 45 days."
    )

    draw_heading_block("3.1 Verification Protocol", 2)
    draw_paragraph(
        "Before closing any finding in the audit tracking register, Internal Audit requires completion of the "
        "following baseline verification steps:"
    )

    label_x = MARGIN + 12.0
    text_x = MARGIN + 38.0
    item_w = (LETTER_W - MARGIN) - text_x
    item_size = 9.5
    item_lh = 13.5

    for lbl, item_text in verification_items:
        lines = wrap_text(item_text, item_w, "helv", item_size)
        ensure_space(len(lines) * item_lh + 4.0)
        page.insert_text((label_x, y + item_size * 0.8), lbl, fontname="helv", fontsize=item_size, color=INK)
        for line in lines:
            page.insert_text((text_x, y + item_size * 0.8), line, fontname="helv", fontsize=item_size, color=INK)
            y += item_lh
        record_list_item(truth, item_text, lbl)
        y += 4.0

    save_document(doc, truth, out_dir, stem, doc_title)


# ---------------------------------------------------------------------------
# 4. purchase_requisition.pdf (1 page, A4)
# ---------------------------------------------------------------------------

def build_purchase_requisition(out_dir: str) -> None:
    stem = "purchase_requisition"
    doc = pymupdf.open()
    truth = make_truth(f"{stem}.pdf")

    doc_title = "Purchase Requisition"
    form_no = "Form No. PR-2025-0418"

    requester_fields = [
        ("Requested by:", "Jane Doe"),
        ("Department:", "Facilities & Plant Engineering"),
        ("Cost center:", "CC-4120 (North Campus Operations)"),
        ("Requisition date:", "February 12, 2025"),
        ("Approving manager:", "David Kowalski"),
        ("Preferred vendor:", "Apex Industrial Supply Co."),
    ]

    line_items = [
        (1, "Digital Torque Wrench 1/2-inch Drive", 4, 185.00),
        (2, "Heavy-Duty Steel Tool Cabinet (7-Drawer)", 2, 640.00),
        (3, "Infrared Thermal Imaging Thermometer", 3, 215.50),
        (4, "LED High-Bay Work Light Fixture (150W)", 12, 78.25),
        (5, "ANSI Class 2 High-Visibility Safety Vests (10-Pack)", 5, 64.00),
        (6, "Industrial Spill Containment Kit (65-Gallon)", 2, 312.00),
    ]

    grand_total = sum(qty * unit for _, _, qty, unit in line_items)

    checkbox_specs = [
        ("Budget approved", True),
        ("Quote attached", True),
        ("Urgent", False),
    ]

    page = doc.new_page(width=A4_W, height=A4_H)
    x_left = MARGIN
    x_right = A4_W - MARGIN
    usable_w = x_right - x_left
    y = MARGIN

    # Title (level 0) and form number
    page.insert_text((x_left, y + 14.0), doc_title, fontname="hebo", fontsize=17.0, color=INK)
    record_heading(truth, doc_title, 0)
    fn_w = text_width(form_no, "helv", 9.5)
    page.insert_text((x_right - fn_w, y + 13.0), form_no, fontname="helv", fontsize=9.5, color=MUTED)
    y += 24.0
    page.draw_line((x_left, y), (x_right, y), color=RULE_COLOR, width=0.9)
    y += 18.0

    # Requester & approval label/value pairs with dotted leaders (NOT a table in truth)
    field_size = 9.5
    field_h = 18.5
    for label, value in requester_fields:
        draw_dotted_leader_line(
            page=page,
            x_left=x_left,
            x_right=x_right,
            baseline_y=y + 8.5,
            left_text=label,
            right_text=value,
            left_font="helv",
            right_font="helv",
            fontsize=field_size,
            dot_font="helv",
            color=INK,
            dot_color=MUTED,
            gap=5.0,
        )
        y += field_h

    y += 16.0

    # Items table with full grid and merged "Grand total" row
    tbl_caption = "Requested Line Items"
    page.insert_text((x_left, y + 8.0), tbl_caption, fontname="heit", fontsize=9.5, color=INK)
    y += 14.0

    headers = ["No.", "Item", "Qty", "Unit cost", "Total"]
    col_widths = [36.0, 235.0, 46.0, 85.0, 85.0]  # sum = 487.0
    alignments = ["center", "left", "right", "right", "right"]

    pad_x = 6.0
    pad_y = 5.5
    tbl_size = 9.2
    tbl_lh = 12.5

    truth_cells: list[list[str | None]] = [list(headers)]
    rendered_rows: list[tuple[list[str], float]] = []

    for num, desc, qty, unit in line_items:
        row_total = qty * unit
        row_strs = [str(num), desc, str(qty), f"${unit:,.2f}", f"${row_total:,.2f}"]
        truth_cells.append(row_strs)
        wrapped = [
            wrap_text(row_strs[ci], col_widths[ci] - 2 * pad_x, "helv", tbl_size)
            for ci in range(len(headers))
        ]
        rh = max(len(c) for c in wrapped) * tbl_lh + 2 * pad_y
        rendered_rows.append((row_strs, rh))

    total_row_idx = len(truth_cells)
    grand_total_str = f"${grand_total:,.2f}"
    truth_cells.append(["Grand total", None, None, None, grand_total_str])
    table_merges = [[total_row_idx, 0, 1, 4]]

    record_table(truth, caption=tbl_caption, header_rows=1, cells=truth_cells, merges=table_merges)

    hdr_h = tbl_lh + 2 * pad_y
    page.draw_rect(pymupdf.Rect(x_left, y, x_right, y + hdr_h), color=GRID_COLOR, fill=HEADER_FILL, width=0.7)
    cx = x_left
    for ci, htext in enumerate(headers):
        cw = col_widths[ci]
        if ci > 0:
            page.draw_line((cx, y), (cx, y + hdr_h), color=GRID_COLOR, width=0.6)
        tw = text_width(htext, "hebo", tbl_size)
        if alignments[ci] == "right":
            tx = cx + cw - pad_x - tw
        elif alignments[ci] == "center":
            tx = cx + (cw - tw) / 2.0
        else:
            tx = cx + pad_x
        page.insert_text((tx, y + pad_y + tbl_size * 0.8), htext, fontname="hebo", fontsize=tbl_size, color=INK)
        cx += cw
    y += hdr_h

    for row_strs, rh in rendered_rows:
        page.draw_rect(pymupdf.Rect(x_left, y, x_right, y + rh), color=GRID_COLOR, fill=None, width=0.6)
        cx = x_left
        for ci, val in enumerate(row_strs):
            cw = col_widths[ci]
            if ci > 0:
                page.draw_line((cx, y), (cx, y + rh), color=GRID_COLOR, width=0.6)
            lines = wrap_text(val, cw - 2 * pad_x, "helv", tbl_size)
            ly = y + pad_y
            for line in lines:
                tw = text_width(line, "helv", tbl_size)
                if alignments[ci] == "right":
                    tx = cx + cw - pad_x - tw
                elif alignments[ci] == "center":
                    tx = cx + (cw - tw) / 2.0
                else:
                    tx = cx + pad_x
                page.insert_text((tx, ly + tbl_size * 0.8), line, fontname="helv", fontsize=tbl_size, color=INK)
                ly += tbl_lh
            cx += cw
        y += rh

    # Merged "Grand total" row (cols 0..3 merged)
    tot_h = tbl_lh + 2 * pad_y
    merged_w = sum(col_widths[:4])
    page.draw_rect(pymupdf.Rect(x_left, y, x_right, y + tot_h), color=GRID_COLOR, fill=TOTAL_FILL, width=0.7)
    page.draw_line((x_left + merged_w, y), (x_left + merged_w, y + tot_h), color=GRID_COLOR, width=0.6)
    gt_lbl = "Grand total"
    gt_lbl_w = text_width(gt_lbl, "hebo", tbl_size)
    page.insert_text(
        (x_left + merged_w - pad_x - gt_lbl_w, y + pad_y + tbl_size * 0.8),
        gt_lbl,
        fontname="hebo",
        fontsize=tbl_size,
        color=INK,
    )
    gt_val_w = text_width(grand_total_str, "hebo", tbl_size)
    page.insert_text(
        (x_right - pad_x - gt_val_w, y + pad_y + tbl_size * 0.8),
        grand_total_str,
        fontname="hebo",
        fontsize=tbl_size,
        color=INK,
    )
    y += tot_h + 26.0

    # Three drawn checkboxes in a row OUTSIDE any table
    cb_heading = "Approval Checklist"
    page.insert_text((x_left, y + 9.5), cb_heading, fontname="hebo", fontsize=11.5, color=INK)
    record_heading(truth, cb_heading, 1)
    y += 20.0

    box_size = 10.0
    slot_w = usable_w / len(checkbox_specs)
    for idx, (cb_label, is_checked) in enumerate(checkbox_specs):
        bx = x_left + idx * slot_w
        by = y
        page.draw_rect(pymupdf.Rect(bx, by, bx + box_size, by + box_size), color=INK, fill=None, width=0.9)
        if is_checked:
            inset = 2.0
            page.draw_line((bx + inset, by + inset), (bx + box_size - inset, by + box_size - inset), color=INK, width=1.1)
            page.draw_line((bx + box_size - inset, by + inset), (bx + inset, by + box_size - inset), color=INK, width=1.1)
        page.insert_text((bx + box_size + 6.0, by + 8.5), cb_label, fontname="helv", fontsize=9.5, color=INK)
        record_checkbox(truth, checked=is_checked, in_table=False, kind="drawn")

    y += 32.0

    just_heading = "Business Justification"
    page.insert_text((x_left, y + 9.5), just_heading, fontname="hebo", fontsize=11.5, color=INK)
    record_heading(truth, just_heading, 1)
    y += 18.0

    just_text = (
        f"This requisition of {grand_total_str} equips the North Campus Building B preventive maintenance shop "
        "with calibrated torque tooling, diagnostic thermometers, and upgraded high-bay lighting prior to the "
        "spring equipment overhaul. Vendor quote #Q-88412 is valid through March 15, 2025, and all items fall "
        "within the approved Q1 facilities maintenance budget."
    )
    for line in wrap_text(just_text, usable_w, "helv", 9.5):
        page.insert_text((x_left, y + 7.5), line, fontname="helv", fontsize=9.5, color=INK)
        y += 13.5

    sig_y = A4_H - MARGIN - 30.0
    sig_w = 210.0
    page.draw_line((x_left, sig_y), (x_left + sig_w, sig_y), color=RULE_COLOR, width=0.7)
    page.insert_text((x_left, sig_y + 12.0), "Requester Signature / Date", fontname="helv", fontsize=8.5, color=MUTED)
    page.draw_line((x_right - sig_w, sig_y), (x_right, sig_y), color=RULE_COLOR, width=0.7)
    page.insert_text((x_right - sig_w, sig_y + 12.0), "Approving Manager Signature / Date", fontname="helv", fontsize=8.5, color=MUTED)

    save_document(doc, truth, out_dir, stem, doc_title)


# ---------------------------------------------------------------------------
# 5. warehouse_report.pdf (2-3 pages, Letter)
# ---------------------------------------------------------------------------

def build_warehouse_report(out_dir: str) -> None:
    stem = "warehouse_report"
    doc = pymupdf.open()
    truth = make_truth(f"{stem}.pdf")

    doc_title = "Quarterly Warehouse Operations Report"
    subtitle = "Midwest Distribution Center  |  Q4 2024 Summary  |  Report Date: January 10, 2025"

    inventory_raw = [
        ("Corrugated Shipping Box 18x14x12", "PKG-1042", 1840, 600),
        ("Corrugated Shipping Box 24x18x18", "PKG-1048", 410, 500),
        ("Heavy-Duty Stretch Wrap 80 Gauge", "PKG-2110", 620, 250),
        ("Reinforced Kraft Packing Tape 3 in", "PKG-2205", 980, 400),
        ("Heat-Treated Wood Pallet 48x40", "PLT-3001", 315, 350),
        ("Plastic Nestable Export Pallet", "PLT-3014", 240, 150),
        ("Polypropylene Strapping Roll 1/2 in", "STR-4102", 185, 120),
        ("Steel Strapping Seals 1/2 in (Box)", "STR-4118", 95, 100),
        ("Anti-Static Bubble Cushioning Roll", "CTN-5020", 430, 200),
        ("Foam Corner Protectors (Pack of 50)", "CTN-5034", 510, 200),
        ("Thermal Direct Shipping Labels 4x6", "LBL-6004", 1250, 500),
        ("Hazardous Material Placard Set", "LBL-6019", 140, 100),
        ("Nitrile Cut-Resistant Work Gloves (L)", "PPE-7102", 78, 120),
        ("Clear Anti-Fog Safety Glasses", "PPE-7115", 260, 150),
        ("High-Visibility Mesh Safety Vest", "PPE-7128", 190, 100),
        ("Cordless Barcode Scanner Battery", "EQP-8011", 34, 40),
        ("Pallet Jack Polyurethane Load Wheel", "EQP-8024", 46, 30),
        ("Forklift Amber LED Strobe Beacon", "EQP-8039", 28, 20),
        ("Dock Leveler Rubber Bumper Pad", "EQP-8052", 16, 20),
        ("Floor Marking Tape 2 in Yellow", "FAC-9003", 145, 80),
        ("Industrial Spill Absorbent Pads (Bale)", "FAC-9017", 64, 50),
        ("Lithium-Ion Handheld Terminal Cradle", "EQP-8065", 22, 15),
        ("Moisture Barrier Foil Liner Bag", "PKG-1190", 390, 250),
        ("Desiccant Silica Gel Packs (Case)", "PKG-1204", 110, 150),
        ("Tamper-Evident Security Seal (Pack)", "SEC-3302", 680, 300),
        ("Steel Wire Decking Panel 42x46", "RCK-4408", 128, 80),
        ("Pallet Rack Safety Locking Pin", "RCK-4415", 860, 400),
        ("Cold-Storage Insulated Thermal Blanket", "CLD-5501", 42, 50),
        ("Digital Bench Scale Calibration Weight", "QA-6604", 18, 12),
        ("Returnable Plastic Tote Bin 24x16", "BIN-7709", 540, 300),
    ]

    inventory_rows: list[list[str]] = []
    total_units = 0
    reorder_count = 0
    for item_name, sku, on_hand, reorder_pt in inventory_raw:
        total_units += on_hand
        status = "Reorder" if on_hand <= reorder_pt else "In Stock"
        if status == "Reorder":
            reorder_count += 1
        inventory_rows.append([item_name, sku, f"{on_hand:,}", f"{reorder_pt:,}", status])

    kpi_grid = [
        [
            ("Total Active SKUs", str(len(inventory_rows))),
            ("Total Units on Hand", f"{total_units:,}"),
            ("Order Fill Rate", "98.4%"),
        ],
        [
            ("Items at Reorder", str(reorder_count)),
            ("Dock-to-Stock Time", "4.2 hrs"),
            ("Cycle Count Accuracy", "99.6%"),
        ],
    ]

    highlights_bullets = [
        f"Closed Q4 with {total_units:,} total units on hand across {len(inventory_rows)} core warehouse supply SKUs, maintaining a 98.4 percent same-day fulfillment rate.",
        "Reduced average inbound dock-to-stock cycle time from 5.1 hours to 4.2 hours after introducing dedicated cross-dock staging lanes on Bays 4 and 5.",
        "Completed 100 percent of scheduled Class A cycle counts with 99.6 percent unit accuracy, eliminating year-end inventory write-offs.",
        "Operated 92 consecutive calendar days without a lost-time safety incident following mandatory pedestrian aisle audits and forklift speed limiters.",
        "Consolidated regional parcel pickups with two primary carriers, cutting outbound dock congestion during the 3:00 PM to 5:30 PM cutoff window.",
    ]

    action_plan_items = [
        ("a)", f"Release replenishment purchase orders for all {reorder_count} SKUs currently at or below reorder point before January 17, 2025."),
        ("b)", "Re-slot fast-moving corrugated cartons and thermal shipping labels into forward pick zones A1 through A4 to cut picker travel distance by 15 percent."),
        ("c)", "Deploy eight replacement cordless scanner batteries and verify charging cradle amperage across the night-shift staging desk."),
        ("d)", "Conduct quarterly preventive maintenance on all six hydraulic dock levelers and replace worn rubber bumper pads on Bay 2."),
        ("e)", "Audit cold-storage thermal blanket inventory ahead of February promotional shipments and raise the seasonal reorder threshold from 50 to 65 units."),
    ]

    usable_w = LETTER_W - 2 * MARGIN
    bottom_limit = LETTER_H - MARGIN
    page = doc.new_page(width=LETTER_W, height=LETTER_H)
    y = MARGIN

    def ensure_space(needed: float) -> None:
        nonlocal page, y
        if y + needed > bottom_limit:
            page = doc.new_page(width=LETTER_W, height=LETTER_H)
            y = MARGIN

    def draw_heading(text: str, level: int) -> None:
        nonlocal y
        size = 16.0 if level == 0 else 12.5
        lh = size + 4.5
        pad_top = 0.0 if y == MARGIN else 14.0
        ensure_space(pad_top + lh + 24.0)
        y += pad_top
        page.insert_text((MARGIN, y + size * 0.8), text, fontname="hebo", fontsize=size, color=INK)
        record_heading(truth, text, level)
        y += lh + 3.0

    draw_heading(doc_title, 0)
    page.insert_text((MARGIN, y + 7.5), subtitle, fontname="helv", fontsize=9.5, color=MUTED)
    y += 16.0
    page.draw_line((MARGIN, y), (LETTER_W - MARGIN, y), color=RULE_COLOR, width=0.7)
    y += 8.0

    draw_heading("Performance Overview", 1)
    intro_text = (
        "Fourth-quarter warehouse throughput increased 11.2 percent year over year during peak holiday shipping. "
        "The summary cards below reflect end-of-quarter inventory counts and operational service levels."
    )
    for line in wrap_text(intro_text, usable_w, "helv", 9.5):
        page.insert_text((MARGIN, y + 7.5), line, fontname="helv", fontsize=9.5, color=INK)
        y += 13.5
    y += 8.0

    # 2 x 3 KPI box grid drawn with rectangles; truth records one 2x3 table with "label number" cells
    kpi_cols = 3
    kpi_rows = 2
    kpi_w = usable_w / kpi_cols
    kpi_h = 54.0
    ensure_space(kpi_rows * kpi_h + 12.0)

    kpi_truth_cells: list[list[str | None]] = []
    for r in range(kpi_rows):
        row_cells: list[str | None] = []
        for c in range(kpi_cols):
            lbl, val = kpi_grid[r][c]
            rx0 = MARGIN + c * kpi_w
            ry0 = y + r * kpi_h
            page.draw_rect(
                pymupdf.Rect(rx0, ry0, rx0 + kpi_w, ry0 + kpi_h),
                color=RULE_COLOR,
                fill=KPI_FILL,
                width=0.8,
            )
            page.insert_text((rx0 + 12.0, ry0 + 18.0), lbl, fontname="helv", fontsize=8.5, color=MUTED)
            page.insert_text((rx0 + 12.0, ry0 + 40.0), val, fontname="hebo", fontsize=15.5, color=INK)
            row_cells.append(f"{lbl} {val}")
        kpi_truth_cells.append(row_cells)

    record_table(truth, caption=None, header_rows=0, cells=kpi_truth_cells, merges=[])
    y += kpi_rows * kpi_h + 10.0

    # Inventory table: ONLY an outer border and a line under the header (no inner lines)
    draw_heading("Inventory Status", 1)
    inv_caption = "Table 1: Active Warehouse Inventory and Reorder Status"
    inv_headers = ["Item", "SKU", "On hand", "Reorder point", "Status"]
    inv_widths = [214.0, 80.0, 64.0, 82.0, 64.0]  # sum = 504.0
    inv_align = ["left", "left", "right", "right", "left"]

    pad_x = 6.0
    hdr_h = 22.0
    row_h = 18.5
    tbl_size = 9.0

    ensure_space(16.0 + hdr_h + 3 * row_h)
    page.insert_text((MARGIN, y + 8.0), inv_caption, fontname="heit", fontsize=9.5, color=INK)
    y += 14.0

    row_idx = 0
    total_inv_rows = len(inventory_rows)
    while row_idx < total_inv_rows:
        avail_h = bottom_limit - y
        max_rows_here = int((avail_h - hdr_h) // row_h)
        if max_rows_here < 1:
            page = doc.new_page(width=LETTER_W, height=LETTER_H)
            y = MARGIN
            avail_h = bottom_limit - y
            max_rows_here = int((avail_h - hdr_h) // row_h)

        slice_rows = inventory_rows[row_idx : row_idx + max_rows_here]
        slice_top = y
        slice_bottom = slice_top + hdr_h + len(slice_rows) * row_h

        # Outer border ONLY
        page.draw_rect(
            pymupdf.Rect(MARGIN, slice_top, MARGIN + usable_w, slice_bottom),
            color=GRID_COLOR,
            fill=None,
            width=0.9,
        )
        # Single horizontal line under the header (NO other inner lines)
        page.draw_line(
            (MARGIN, slice_top + hdr_h),
            (MARGIN + usable_w, slice_top + hdr_h),
            color=GRID_COLOR,
            width=0.8,
        )

        cx = MARGIN
        for ci, htext in enumerate(inv_headers):
            cw = inv_widths[ci]
            tw = text_width(htext, "hebo", tbl_size)
            tx = (cx + cw - pad_x - tw) if inv_align[ci] == "right" else (cx + pad_x)
            page.insert_text((tx, slice_top + 14.5), htext, fontname="hebo", fontsize=tbl_size, color=INK)
            cx += cw

        ry = slice_top + hdr_h
        for row in slice_rows:
            cx = MARGIN
            for ci, val in enumerate(row):
                cw = inv_widths[ci]
                tw = text_width(val, "helv", tbl_size)
                tx = (cx + cw - pad_x - tw) if inv_align[ci] == "right" else (cx + pad_x)
                page.insert_text((tx, ry + 12.5), val, fontname="helv", fontsize=tbl_size, color=INK)
                cx += cw
            ry += row_h

        y = slice_bottom + 10.0
        row_idx += len(slice_rows)
        if row_idx < total_inv_rows:
            page = doc.new_page(width=LETTER_W, height=LETTER_H)
            y = MARGIN

    inv_truth_cells: list[list[str | None]] = [list(inv_headers)] + [list(r) for r in inventory_rows]
    record_table(truth, caption=inv_caption, header_rows=1, cells=inv_truth_cells, merges=[])

    # Bulleted list with "•" drawn in helv
    draw_heading("Operational Highlights", 1)
    bullet_x = MARGIN + 10.0
    text_x = MARGIN + 24.0
    list_w = (LETTER_W - MARGIN) - text_x
    list_size = 9.5
    list_lh = 13.5

    for item_text in highlights_bullets:
        lines = wrap_text(item_text, list_w, "helv", list_size)
        ensure_space(len(lines) * list_lh + 4.0)
        page.insert_text((bullet_x, y + list_size * 0.8), "•", fontname="helv", fontsize=list_size, color=INK)
        for line in lines:
            page.insert_text((text_x, y + list_size * 0.8), line, fontname="helv", fontsize=list_size, color=INK)
            y += list_lh
        record_list_item(truth, item_text, None)
        y += 4.0

    # Numbered list with "a)" labels
    draw_heading("Q1 2025 Action Plan", 1)
    lbl_x = MARGIN + 10.0
    a_text_x = MARGIN + 30.0
    a_list_w = (LETTER_W - MARGIN) - a_text_x

    for lbl, item_text in action_plan_items:
        lines = wrap_text(item_text, a_list_w, "helv", list_size)
        ensure_space(len(lines) * list_lh + 4.0)
        page.insert_text((lbl_x, y + list_size * 0.8), lbl, fontname="helv", fontsize=list_size, color=INK)
        for line in lines:
            page.insert_text((a_text_x, y + list_size * 0.8), line, fontname="helv", fontsize=list_size, color=INK)
            y += list_lh
        record_list_item(truth, item_text, lbl)
        y += 4.0

    save_document(doc, truth, out_dir, stem, doc_title)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_k.py OUTPUT_DIR\n")
        return 2
    out_dir = argv[1]
    os.makedirs(out_dir, exist_ok=True)

    build_annual_letter(out_dir)
    build_price_list(out_dir)
    build_audit_findings(out_dir)
    build_purchase_requisition(out_dir)
    build_warehouse_report(out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
