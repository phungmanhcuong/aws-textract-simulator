#!/usr/bin/env python3
"""Generate realistic business PDF test files and synchronized ground truth JSON."""

import json
import pathlib
import sys
import pymupdf

ALLOWED_FONTS = frozenset({"helv", "hebo", "heit", "tiro", "tibo", "cour", "cobo"})
FIXED_DATE = "D:20250115120000Z"

LETTER_PORTRAIT = (612.0, 792.0)
LETTER_LANDSCAPE = (792.0, 612.0)
A4_PORTRAIT = (595.0, 842.0)

DARK_TEXT = (0.10, 0.12, 0.15)
MUTED_TEXT = (0.35, 0.38, 0.43)
WHITE = (1.0, 1.0, 1.0)
BORDER_GRAY = (0.68, 0.72, 0.77)
LIGHT_RULE = (0.80, 0.83, 0.87)
HEADER_LIGHT = (0.90, 0.92, 0.95)
NAVY_BAND = (0.12, 0.22, 0.36)
BOX_TINT = (0.96, 0.97, 0.99)


def text_width(text: str, fontname: str, fontsize: float) -> float:
    assert fontname in ALLOWED_FONTS, f"Disallowed font: {fontname}"
    return float(pymupdf.get_text_length(text, fontname=fontname, fontsize=fontsize))


def wrap_text(text: str, fontname: str, fontsize: float, max_width: float) -> list[str]:
    assert fontname in ALLOWED_FONTS, f"Disallowed font: {fontname}"
    words = text.split()
    if not words:
        return []
    lines: list[str] = []
    current = ""
    for word in words:
        if not current:
            if text_width(word, fontname, fontsize) <= max_width:
                current = word
            else:
                chunk = ""
                for ch in word:
                    cand = chunk + ch
                    if chunk and text_width(cand, fontname, fontsize) > max_width:
                        lines.append(chunk)
                        chunk = ch
                    else:
                        chunk = cand
                current = chunk
        else:
            cand = f"{current} {word}"
            if text_width(cand, fontname, fontsize) <= max_width:
                current = cand
            else:
                lines.append(current)
                if text_width(word, fontname, fontsize) <= max_width:
                    current = word
                else:
                    chunk = ""
                    for ch in word:
                        c2 = chunk + ch
                        if chunk and text_width(c2, fontname, fontsize) > max_width:
                            lines.append(chunk)
                            chunk = ch
                        else:
                            chunk = c2
                    current = chunk
    if current:
        lines.append(current)
    return lines


def draw_text(
    page: pymupdf.Page,
    x: float,
    baseline_y: float,
    text: str,
    fontname: str = "helv",
    fontsize: float = 10.0,
    color: tuple[float, float, float] = DARK_TEXT,
    align: str = "left",
    box_width: float | None = None,
) -> None:
    assert fontname in ALLOWED_FONTS, f"Disallowed font: {fontname}"
    if not text:
        return
    draw_x = x
    if align != "left":
        assert box_width is not None
        tw = text_width(text, fontname, fontsize)
        if align == "center":
            draw_x = x + (box_width - tw) / 2.0
        elif align == "right":
            draw_x = x + box_width - tw
    page.insert_text(
        pymupdf.Point(draw_x, baseline_y),
        text,
        fontname=fontname,
        fontsize=fontsize,
        color=color,
    )


def draw_wrapped_block(
    page: pymupdf.Page,
    x: float,
    top_y: float,
    text: str,
    max_width: float,
    fontname: str = "helv",
    fontsize: float = 9.5,
    line_height: float | None = None,
    color: tuple[float, float, float] = DARK_TEXT,
    align: str = "left",
) -> tuple[float, list[str]]:
    lh = line_height if line_height is not None else fontsize * 1.35
    lines = wrap_text(text, fontname, fontsize, max_width)
    y = top_y
    for line in lines:
        draw_text(
            page,
            x,
            y + fontsize * 0.82,
            line,
            fontname=fontname,
            fontsize=fontsize,
            color=color,
            align=align,
            box_width=max_width if align != "left" else None,
        )
        y += lh
    return y, lines


def new_truth(filename: str) -> dict:
    return {
        "document": filename,
        "headings": [],
        "list_items": [],
        "tables": [],
        "checkboxes": [],
    }


def record_and_draw_heading(
    page: pymupdf.Page,
    truth: dict,
    text: str,
    level: int,
    x: float,
    top_y: float,
    max_width: float,
    fontname: str,
    fontsize: float,
    color: tuple[float, float, float] = DARK_TEXT,
    align: str = "left",
    space_after: float = 6.0,
) -> float:
    lines = wrap_text(text, fontname, fontsize, max_width)
    lh = fontsize * 1.25
    y = top_y
    for line in lines:
        draw_text(
            page,
            x,
            y + fontsize * 0.82,
            line,
            fontname=fontname,
            fontsize=fontsize,
            color=color,
            align=align,
            box_width=max_width if align != "left" else None,
        )
        y += lh
    truth["headings"].append({"text": " ".join(lines), "level": level})
    return y + space_after


def record_and_draw_list_item(
    page: pymupdf.Page,
    truth: dict,
    text: str,
    label: str | None,
    x: float,
    top_y: float,
    max_width: float,
    fontname: str = "helv",
    fontsize: float = 9.5,
    indent: float = 18.0,
    line_height: float | None = None,
    space_after: float = 5.0,
    color: tuple[float, float, float] = DARK_TEXT,
) -> float:
    lh = line_height if line_height is not None else fontsize * 1.35
    marker = "\u2022" if label is None else label
    marker_font = "helv" if label is None else fontname
    draw_text(page, x, top_y + fontsize * 0.82, marker, fontname=marker_font, fontsize=fontsize, color=color)
    text_x = x + indent
    lines = wrap_text(text, fontname, fontsize, max_width - indent)
    y = top_y
    for line in lines:
        draw_text(page, text_x, y + fontsize * 0.82, line, fontname=fontname, fontsize=fontsize, color=color)
        y += lh
    truth["list_items"].append({"text": " ".join(lines), "label": label})
    return y + space_after


def record_and_draw_drawn_checkbox(
    page: pymupdf.Page,
    truth: dict,
    cx: float,
    cy: float,
    size: float,
    checked: bool,
    in_table: bool,
) -> None:
    half = size / 2.0
    rect = pymupdf.Rect(cx - half, cy - half, cx + half, cy + half)
    page.draw_rect(rect, color=(0.15, 0.15, 0.15), fill=WHITE, width=0.85)
    if checked:
        inset = 1.6
        page.draw_line(
            pymupdf.Point(rect.x0 + inset, rect.y0 + inset),
            pymupdf.Point(rect.x1 - inset, rect.y1 - inset),
            color=(0.10, 0.10, 0.10),
            width=1.1,
        )
        page.draw_line(
            pymupdf.Point(rect.x0 + inset, rect.y1 - inset),
            pymupdf.Point(rect.x1 - inset, rect.y0 + inset),
            color=(0.10, 0.10, 0.10),
            width=1.1,
        )
    truth["checkboxes"].append(
        {"checked": bool(checked), "in_table": bool(in_table), "kind": "drawn"}
    )


def record_and_draw_widget_checkbox(
    page: pymupdf.Page,
    truth: dict,
    x0: float,
    y0: float,
    size: float,
    checked: bool,
    in_table: bool,
    field_name: str,
) -> None:
    widget = pymupdf.Widget()
    widget.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
    widget.field_name = field_name
    widget.rect = pymupdf.Rect(x0, y0, x0 + size, y0 + size)
    widget.field_value = bool(checked)
    widget.border_color = (0.20, 0.20, 0.20)
    widget.border_width = 0.85
    widget.fill_color = WHITE
    widget.text_color = DARK_TEXT
    page.add_widget(widget)
    truth["checkboxes"].append(
        {"checked": bool(checked), "in_table": bool(in_table), "kind": "widget"}
    )


def save_doc_and_truth(
    doc: pymupdf.Document,
    truth: dict,
    out_dir: pathlib.Path,
    stem: str,
    title: str,
    subject: str,
) -> None:
    doc.set_metadata(
        {
            "title": title,
            "author": "Benchmark Document Generator",
            "subject": subject,
            "creator": "PyMuPDF",
            "producer": "PyMuPDF",
            "creationDate": FIXED_DATE,
            "modDate": FIXED_DATE,
        }
    )
    pdf_path = out_dir / f"{stem}.pdf"
    truth_path = out_dir / f"{stem}.truth.json"
    doc.save(str(pdf_path), garbage=3, deflate=True, no_new_id=True)
    doc.close()
    with truth_path.open("w", encoding="utf-8") as fh:
        json.dump(truth, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def draw_page_footer(page: pymupdf.Page, page_num: int, total_pages: int, margin: float) -> None:
    w = page.rect.width
    h = page.rect.height
    footer_y = h - margin + 2.0
    page.draw_line(
        pymupdf.Point(margin, footer_y - 12.0),
        pymupdf.Point(w - margin, footer_y - 12.0),
        color=LIGHT_RULE,
        width=0.5,
    )
    draw_text(
        page,
        margin,
        footer_y,
        f"Page {page_num} of {total_pages}",
        fontname="helv",
        fontsize=8.5,
        color=MUTED_TEXT,
        align="center",
        box_width=w - 2.0 * margin,
    )


# ---------------------------------------------------------------------------
# 1. utility_statement.pdf (2 pages, Letter)
# ---------------------------------------------------------------------------
def build_utility_statement(out_dir: pathlib.Path) -> None:
    stem = "utility_statement"
    filename = f"{stem}.pdf"
    truth = new_truth(filename)
    page_w, page_h = LETTER_PORTRAIT
    margin = 54.0
    content_w = page_w - 2.0 * margin

    # Source data
    letterhead_lines = [
        "NORTHRIDGE MUNICIPAL UTILITIES",
        "420 Civic Center Plaza, Suite 300, Columbus, OH 43215",
        "Customer Service: (614) 555-0192  |  billing@northridgeutilities.org",
    ]
    charge_items = [
        {
            "service": "Electric - On-Peak",
            "meter": "EL-44902",
            "prev": "48,120",
            "curr": "52,620",
            "usage_num": 4500,
            "usage_label": "4,500 kWh",
            "rate": 0.1450,
            "rate_label": "$0.1450",
        },
        {
            "service": "Electric - Off-Peak",
            "meter": "EL-44902",
            "prev": "71,340",
            "curr": "77,540",
            "usage_num": 6200,
            "usage_label": "6,200 kWh",
            "rate": 0.0950,
            "rate_label": "$0.0950",
        },
        {
            "service": "Electric Demand Charge",
            "meter": "EL-44902",
            "prev": "-",
            "curr": "-",
            "usage_num": 42,
            "usage_label": "42 kW",
            "rate": 8.5000,
            "rate_label": "$8.5000",
        },
        {
            "service": "Water - Commercial",
            "meter": "WT-88214",
            "prev": "12,410",
            "curr": "12,445",
            "usage_num": 35,
            "usage_label": "35 CCF",
            "rate": 4.2000,
            "rate_label": "$4.2000",
        },
        {
            "service": "Sewer Service",
            "meter": "WT-88214",
            "prev": "12,410",
            "curr": "12,445",
            "usage_num": 35,
            "usage_label": "35 CCF",
            "rate": 3.1000,
            "rate_label": "$3.1000",
        },
        {
            "service": "Stormwater Flat Fee",
            "meter": "-",
            "prev": "-",
            "curr": "-",
            "usage_num": 1,
            "usage_label": "1 Month",
            "rate": 28.0000,
            "rate_label": "$28.0000",
        },
    ]

    computed_rows: list[list[str]] = []
    subtotal = 0.0
    oct_kwh = 0
    for item in charge_items:
        amt = round(item["usage_num"] * item["rate"], 2)
        subtotal = round(subtotal + amt, 2)
        if item["usage_label"].endswith("kWh"):
            oct_kwh += item["usage_num"]
        computed_rows.append(
            [
                item["service"],
                item["meter"],
                item["prev"],
                item["curr"],
                item["usage_label"],
                item["rate_label"],
                f"${amt:,.2f}",
            ]
        )

    tax_rate = 0.04
    tax_amt = round(subtotal * tax_rate, 2)
    total_due = round(subtotal + tax_amt, 2)
    computed_rows.append(
        ["Municipal Utility Tax (4%)", "-", "-", "-", "-", "4.00%", f"${tax_amt:,.2f}"]
    )
    computed_rows.append(
        ["Total Current Charges", "", "", "", "", "", f"${total_due:,.2f}"]
    )

    account_lines = [
        "Account Number: 4820-9173-04",
        "Customer Name: Harborview Logistics LLC",
        "Service Address: 1185 Industrial Parkway, Columbus, OH 43228",
        "Billing Period: October 1, 2024 - October 31, 2024",
        "Statement Date: November 4, 2024",
        "Payment Due Date: November 25, 2024",
        f"Total Amount Due: ${total_due:,.2f}",
    ]

    monthly_kwh = [
        ("Nov", 9420),
        ("Dec", 10180),
        ("Jan", 10850),
        ("Feb", 9910),
        ("Mar", 9340),
        ("Apr", 8760),
        ("May", 9120),
        ("Jun", 10450),
        ("Jul", 11680),
        ("Aug", 11420),
        ("Sep", 10290),
        ("Oct", oct_kwh),
    ]
    annual_kwh = sum(v for _, v in monthly_kwh)
    avg_kwh = round(annual_kwh / len(monthly_kwh))
    peak_month, peak_val = max(monthly_kwh, key=lambda kv: kv[1])

    payment_bullets = [
        "Online Portal: Pay with checking account or commercial card at portal.northridgeutilities.org with zero processing fee for ACH.",
        "Mail Remittance: Make checks payable to Northridge Municipal Utilities and include account number 4820-9173-04 on the memo line.",
        "Late Payment Fee: Balances unpaid after November 25, 2024 incur a 1.5% monthly late fee per Municipal Code Section 14.08.",
        "Meter Access: Keep electric and water meter enclosures unobstructed to ensure accurate monthly reads.",
    ]

    preferences = [
        ("pref_autopay", True, "Enrolled in AutoPay (Commercial checking account ending in 4108)"),
        ("pref_paperless", False, "Paperless Statement Only (Discontinue mailed paper statements)"),
    ]

    doc = pymupdf.open()

    # ---------------- Page 1 ----------------
    p1 = doc.new_page(width=page_w, height=page_h)
    y = margin
    for idx, lh_line in enumerate(letterhead_lines):
        fs = 10.0 if idx == 0 else 8.5
        col = DARK_TEXT if idx == 0 else MUTED_TEXT
        draw_text(p1, margin, y + fs * 0.82, lh_line, fontname="helv", fontsize=fs, color=col)
        y += fs + 4.0
    y += 4.0
    p1.draw_line(pymupdf.Point(margin, y), pymupdf.Point(page_w - margin, y), color=NAVY_BAND, width=1.4)
    y += 14.0

    # Title (level 0)
    y = record_and_draw_heading(
        p1,
        truth,
        "Monthly Electric & Water Utility Statement",
        level=0,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="hebo",
        fontsize=15.5,
        color=NAVY_BAND,
        space_after=12.0,
    )

    # Account box (rectangle with label/value lines; truth: NO table)
    box_pad_x = 12.0
    box_pad_y = 10.0
    box_line_h = 14.0
    box_h = box_pad_y * 2.0 + len(account_lines) * box_line_h
    box_rect = pymupdf.Rect(margin, y, page_w - margin, y + box_h)
    p1.draw_rect(box_rect, color=BORDER_GRAY, fill=BOX_TINT, width=0.9)
    by = y + box_pad_y
    for idx, line in enumerate(account_lines):
        fn = "hebo" if idx == len(account_lines) - 1 else "helv"
        draw_text(p1, margin + box_pad_x, by + 9.5 * 0.82, line, fontname=fn, fontsize=9.5, color=DARK_TEXT)
        by += box_line_h
    y += box_h + 18.0

    # Section heading (level 1)
    y = record_and_draw_heading(
        p1,
        truth,
        "Current Period Charges & Metered Usage",
        level=1,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="hebo",
        fontsize=12.0,
        color=DARK_TEXT,
        space_after=5.0,
    )

    y, _ = draw_wrapped_block(
        p1,
        margin,
        y,
        "Meter readings below reflect actual commercial consumption recorded during the October 2024 billing cycle.",
        content_w,
        fontname="helv",
        fontsize=9.0,
        color=MUTED_TEXT,
    )
    y += 8.0

    # Table 1 caption
    t1_caption = "Table 1: Metered Electric and Water Charges for October 2024"
    y, cap1_lines = draw_wrapped_block(
        p1, margin, y, t1_caption, content_w, fontname="heit", fontsize=9.0, color=DARK_TEXT
    )
    y += 3.0

    # Usage table: dark filled header band with WHITE bold text, thin horizontal lines only between rows
    t1_headers = ["Service", "Meter ID", "Prev Read", "Curr Read", "Usage", "Rate", "Amount"]
    t1_widths = [132.0, 62.0, 62.0, 62.0, 66.0, 56.0, 64.0]  # sum = 504.0
    t1_aligns = ["left", "left", "right", "right", "right", "right", "right"]

    hdr_h = 24.0
    p1.draw_rect(
        pymupdf.Rect(margin, y, margin + sum(t1_widths), y + hdr_h),
        color=NAVY_BAND,
        fill=NAVY_BAND,
        width=0.5,
    )
    cx = margin
    for col_i, htxt in enumerate(t1_headers):
        cw = t1_widths[col_i]
        draw_text(
            p1,
            cx + 4.0,
            y + (hdr_h - 8.5) / 2.0 + 8.5 * 0.82,
            htxt,
            fontname="hebo",
            fontsize=8.5,
            color=WHITE,
            align=t1_aligns[col_i],
            box_width=cw - 8.0,
        )
        cx += cw
    y += hdr_h

    t1_cells: list[list[str | None]] = [list(t1_headers)]
    row_h = 23.0
    for r_idx, row in enumerate(computed_rows):
        is_total = r_idx == len(computed_rows) - 1
        fn = "hebo" if is_total else "helv"
        if r_idx > 0:
            line_w = 1.0 if is_total else 0.55
            line_col = NAVY_BAND if is_total else LIGHT_RULE
            p1.draw_line(
                pymupdf.Point(margin, y),
                pymupdf.Point(margin + sum(t1_widths), y),
                color=line_col,
                width=line_w,
            )
        cx = margin
        recorded_row: list[str] = []
        for col_i, val in enumerate(row):
            cw = t1_widths[col_i]
            lines = wrap_text(val, fn, 8.5, cw - 8.0)
            joined = " ".join(lines)
            recorded_row.append(joined)
            if lines:
                draw_text(
                    p1,
                    cx + 4.0,
                    y + (row_h - 8.5) / 2.0 + 8.5 * 0.82,
                    lines[0],
                    fontname=fn,
                    fontsize=8.5,
                    color=DARK_TEXT,
                    align=t1_aligns[col_i],
                    box_width=cw - 8.0,
                )
            cx += cw
        t1_cells.append(recorded_row)
        y += row_h

    truth["tables"].append(
        {
            "caption": " ".join(cap1_lines),
            "header_rows": 1,
            "cells": t1_cells,
            "merges": [],
        }
    )

    y += 16.0
    summary_note = (
        f"Account Balance Summary: Previous Balance $0.00  |  Payments Received $0.00  |  "
        f"Subtotal ${subtotal:,.2f}  |  Utility Tax ${tax_amt:,.2f}  |  Total Due ${total_due:,.2f}"
    )
    draw_wrapped_block(p1, margin, y, summary_note, content_w, fontname="helv", fontsize=9.0, color=DARK_TEXT)
    draw_page_footer(p1, 1, 2, margin)

    # ---------------- Page 2 ----------------
    p2 = doc.new_page(width=page_w, height=page_h)
    y = margin
    draw_text(
        p2,
        margin,
        y + 8.5 * 0.82,
        "NORTHRIDGE MUNICIPAL UTILITIES  |  Account 4820-9173-04  |  Statement Date: November 4, 2024",
        fontname="helv",
        fontsize=8.5,
        color=MUTED_TEXT,
    )
    y += 14.0
    p2.draw_line(pymupdf.Point(margin, y), pymupdf.Point(page_w - margin, y), color=LIGHT_RULE, width=0.8)
    y += 16.0

    y = record_and_draw_heading(
        p2,
        truth,
        "12-Month Electric Usage History",
        level=1,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="hebo",
        fontsize=12.0,
        color=DARK_TEXT,
        space_after=6.0,
    )

    history_prose = (
        f"Over the trailing 12-month period, Harborview Logistics LLC consumed {annual_kwh:,} kWh "
        f"in total electricity, averaging {avg_kwh:,} kWh per month. Peak demand occurred in "
        f"{peak_month} at {peak_val:,} kWh, while October 2024 usage totaled {oct_kwh:,} kWh "
        f"(4,500 kWh on-peak plus 6,200 kWh off-peak)."
    )
    y, _ = draw_wrapped_block(p2, margin, y, history_prose, content_w, fontname="helv", fontsize=9.5)
    y += 10.0

    # Table 2 caption
    t2_caption = "Table 2: Monthly Electric Consumption (kWh), Nov 2023 - Oct 2024"
    y, cap2_lines = draw_wrapped_block(
        p2, margin, y, t2_caption, content_w, fontname="heit", fontsize=9.0, color=DARK_TEXT
    )
    y += 4.0

    # 12-column 2-row full-grid table
    col_w = content_w / 12.0  # 42.0 pt each
    m_hdr_h = 22.0
    m_val_h = 24.0
    months_row = [m for m, _ in monthly_kwh]
    vals_row = [f"{v:,}" for _, v in monthly_kwh]

    # Row 0 (headers)
    for ci, mtxt in enumerate(months_row):
        rx = margin + ci * col_w
        p2.draw_rect(
            pymupdf.Rect(rx, y, rx + col_w, y + m_hdr_h),
            color=BORDER_GRAY,
            fill=HEADER_LIGHT,
            width=0.7,
        )
        draw_text(
            p2,
            rx,
            y + (m_hdr_h - 8.5) / 2.0 + 8.5 * 0.82,
            mtxt,
            fontname="hebo",
            fontsize=8.5,
            color=DARK_TEXT,
            align="center",
            box_width=col_w,
        )
    y += m_hdr_h

    # Row 1 (kWh values)
    for ci, vtxt in enumerate(vals_row):
        rx = margin + ci * col_w
        p2.draw_rect(
            pymupdf.Rect(rx, y, rx + col_w, y + m_val_h),
            color=BORDER_GRAY,
            fill=WHITE,
            width=0.7,
        )
        draw_text(
            p2,
            rx,
            y + (m_val_h - 8.5) / 2.0 + 8.5 * 0.82,
            vtxt,
            fontname="helv",
            fontsize=8.5,
            color=DARK_TEXT,
            align="center",
            box_width=col_w,
        )
    y += m_val_h + 24.0

    truth["tables"].append(
        {
            "caption": " ".join(cap2_lines),
            "header_rows": 1,
            "cells": [months_row, vals_row],
            "merges": [],
        }
    )

    # Payment instructions (bulleted list)
    y = record_and_draw_heading(
        p2,
        truth,
        "Payment Methods & Billing Notices",
        level=1,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="hebo",
        fontsize=12.0,
        color=DARK_TEXT,
        space_after=8.0,
    )
    for item_txt in payment_bullets:
        y = record_and_draw_list_item(
            p2,
            truth,
            item_txt,
            label=None,
            x=margin + 4.0,
            top_y=y,
            max_width=content_w - 4.0,
            fontname="helv",
            fontsize=9.5,
            indent=14.0,
            space_after=6.0,
        )
    y += 16.0

    # Account Preferences with AcroForm widget checkboxes
    y = record_and_draw_heading(
        p2,
        truth,
        "Account Billing Preferences",
        level=1,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="hebo",
        fontsize=12.0,
        color=DARK_TEXT,
        space_after=8.0,
    )
    cb_size = 11.0
    for field_name, checked, label_txt in preferences:
        record_and_draw_widget_checkbox(
            p2,
            truth,
            x0=margin + 4.0,
            y0=y,
            size=cb_size,
            checked=checked,
            in_table=False,
            field_name=field_name,
        )
        draw_text(
            p2,
            margin + 4.0 + cb_size + 8.0,
            y + cb_size * 0.82,
            label_txt,
            fontname="helv",
            fontsize=9.5,
            color=DARK_TEXT,
        )
        y += 22.0

    draw_page_footer(p2, 2, 2, margin)
    save_doc_and_truth(
        doc,
        truth,
        out_dir,
        stem,
        title="Monthly Electric & Water Utility Statement",
        subject="Utility Statement Benchmark Document",
    )


# ---------------------------------------------------------------------------
# 2. incident_log.pdf (2 pages, A4)
# ---------------------------------------------------------------------------
def build_incident_log(out_dir: pathlib.Path) -> None:
    stem = "incident_log"
    filename = f"{stem}.pdf"
    truth = new_truth(filename)
    page_w, page_h = A4_PORTRAIT
    margin = 54.0
    content_w = page_w - 2.0 * margin  # 487.0 pt
    content_bottom = page_h - margin - 20.0

    incidents = [
        {
            "id": "INC-041",
            "date": "2024-10-02",
            "location": "Loading Dock B",
            "desc": "Hydraulic dock leveler failed to lock flush with trailer bed during pallet unloading; operator halted transfer and isolated control switch.",
            "sev": "High",
        },
        {
            "id": "INC-042",
            "date": "2024-10-04",
            "location": "Assembly Line 2",
            "desc": "Overhead LED luminaire flickered intermittently above inspection bench, reducing task illumination below standard floor guidelines.",
            "sev": "Low",
        },
        {
            "id": "INC-043",
            "date": "2024-10-07",
            "location": "Chemical Store",
            "desc": "Five-gallon coolant drum developed pinhole seam leak inside secondary containment tray; spill kit deployed within four minutes.",
            "sev": "Med",
        },
        {
            "id": "INC-044",
            "date": "2024-10-09",
            "location": "North Corridor",
            "desc": "Roof condensation dripped onto polished concrete walkway near stairwell door, creating localized slip hazard prior to shift change.",
            "sev": "Med",
        },
        {
            "id": "INC-045",
            "date": "2024-10-11",
            "location": "CNC Bay 4",
            "desc": "Safety interlock latch on sliding enclosure door loosened from vibration and triggered fault alarm before spindle ramp-up.",
            "sev": "High",
        },
        {
            "id": "INC-046",
            "date": "2024-10-14",
            "location": "Packaging Zone",
            "desc": "Carton taper guide rail drifted out of alignment, jamming three consecutive shipping boxes and bending one aluminum roller.",
            "sev": "Low",
        },
        {
            "id": "INC-047",
            "date": "2024-10-16",
            "location": "Battery Room",
            "desc": "Forklift charger cable insulation showed surface abrasion near strain relief boot during scheduled pre-shift visual inspection.",
            "sev": "Med",
        },
        {
            "id": "INC-048",
            "date": "2024-10-18",
            "location": "Warehouse Aisle 7",
            "desc": "Pallet rack upright protector sustained impact dent from reach truck rear wheel; bay was cleared and barricaded for structural check.",
            "sev": "High",
        },
        {
            "id": "INC-049",
            "date": "2024-10-21",
            "location": "Quality Lab",
            "desc": "Compressed air regulator gauge needle stuck at 40 psi after line purge, preventing accurate pressure verification on test rig.",
            "sev": "Low",
        },
        {
            "id": "INC-050",
            "date": "2024-10-23",
            "location": "Shipping Office",
            "desc": "Portable space heater was found plugged into multi-outlet power strip beneath desk in violation of facility electrical policy.",
            "sev": "Med",
        },
        {
            "id": "INC-051",
            "date": "2024-10-25",
            "location": "Compressor Shed",
            "desc": "Discharge pressure relief valve vented briefly during peak shift load; maintenance verified pressure switch calibration drift.",
            "sev": "High",
        },
        {
            "id": "INC-052",
            "date": "2024-10-27",
            "location": "Break Room East",
            "desc": "Under-sink supply braided hose seeped onto cabinet base, dampening paper supplies stored beneath the kitchen basin.",
            "sev": "Low",
        },
        {
            "id": "INC-053",
            "date": "2024-10-29",
            "location": "Paint Booth 1",
            "desc": "Exhaust differential pressure manometer indicated clogged intake pre-filter bank during afternoon primer batch run.",
            "sev": "Med",
        },
        {
            "id": "INC-054",
            "date": "2024-10-30",
            "location": "Yard Gate West",
            "desc": "Motorized perimeter gate photo-eye sensor misaligned after heavy rainfall, causing gate leaf to reverse mid-cycle.",
            "sev": "Low",
        },
        {
            "id": "INC-055",
            "date": "2024-10-31",
            "location": "Welding Cell 3",
            "desc": "Fume extraction arm swivel joint lost tension and drifted away from weld zone; job paused until spring strut was tightened.",
            "sev": "Med",
        },
    ]

    follow_up_actions = [
        "Replace hydraulic locking pawl on Loading Dock B leveler (INC-041) and complete load-test certification with maintenance supervisor.",
        "Install thread-locked mounting hardware on CNC Bay 4 safety interlock (INC-045) and audit all remaining machining enclosure latches.",
        "Complete structural engineering inspection of Warehouse Aisle 7 rack upright (INC-048) before lifting barricade tape.",
        "Recalibrate main air compressor pressure switch and replace relief valve cartridge (INC-051) during weekend shutdown.",
        "Swap worn forklift charger cable assembly in Battery Room (INC-047) and issue facility reminder prohibiting personal space heaters (INC-050).",
        "Schedule preventive filter bank replacement for Paint Booth 1 (INC-053) and realign West Yard Gate photo-eye sensor (INC-054).",
    ]

    # Columns: ID, Date, Location, Description, Low, Med, High (sum = 487.0)
    col_widths = [48.0, 58.0, 82.0, 209.0, 30.0, 30.0, 30.0]
    col_xs = [margin]
    for cw in col_widths[:-1]:
        col_xs.append(col_xs[-1] + cw)

    hdr_top_h = 18.0
    hdr_sub_h = 18.0
    hdr_total_h = hdr_top_h + hdr_sub_h

    def draw_incident_header(pg: pymupdf.Page, start_y: float) -> float:
        # Left 4 vertically merged headers (rows 0..1)
        left_labels = ["ID", "Date", "Location", "Description"]
        for ci, lbl in enumerate(left_labels):
            rect = pymupdf.Rect(col_xs[ci], start_y, col_xs[ci] + col_widths[ci], start_y + hdr_total_h)
            pg.draw_rect(rect, color=BORDER_GRAY, fill=HEADER_LIGHT, width=0.75)
            draw_text(
                pg,
                col_xs[ci],
                start_y + (hdr_total_h - 8.5) / 2.0 + 8.5 * 0.82,
                lbl,
                fontname="hebo",
                fontsize=8.5,
                color=DARK_TEXT,
                align="center",
                box_width=col_widths[ci],
            )
        # Merged "Severity" spanning cols 4..6 on row 0
        sev_w = sum(col_widths[4:7])
        sev_rect = pymupdf.Rect(col_xs[4], start_y, col_xs[4] + sev_w, start_y + hdr_top_h)
        pg.draw_rect(sev_rect, color=BORDER_GRAY, fill=HEADER_LIGHT, width=0.75)
        draw_text(
            pg,
            col_xs[4],
            start_y + (hdr_top_h - 8.5) / 2.0 + 8.5 * 0.82,
            "Severity",
            fontname="hebo",
            fontsize=8.5,
            color=DARK_TEXT,
            align="center",
            box_width=sev_w,
        )
        # Sub-headers "Low", "Med", "High" on row 1
        for offset, sub_lbl in enumerate(["Low", "Med", "High"]):
            ci = 4 + offset
            sub_rect = pymupdf.Rect(
                col_xs[ci],
                start_y + hdr_top_h,
                col_xs[ci] + col_widths[ci],
                start_y + hdr_total_h,
            )
            pg.draw_rect(sub_rect, color=BORDER_GRAY, fill=HEADER_LIGHT, width=0.75)
            draw_text(
                pg,
                col_xs[ci],
                start_y + hdr_top_h + (hdr_sub_h - 8.0) / 2.0 + 8.0 * 0.82,
                sub_lbl,
                fontname="hebo",
                fontsize=8.0,
                color=DARK_TEXT,
                align="center",
                box_width=col_widths[ci],
            )
        return start_y + hdr_total_h

    doc = pymupdf.open()
    page = doc.new_page(width=page_w, height=page_h)
    y = margin

    y = record_and_draw_heading(
        page,
        truth,
        "Workplace Safety & Operations Incident Log",
        level=0,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="hebo",
        fontsize=15.0,
        color=NAVY_BAND,
        space_after=6.0,
    )

    meta_text = (
        f"Facility: Westside Distribution & Assembly Plant  |  Reporting Period: October 2024  |  "
        f"Total Logged Events: {len(incidents)}"
    )
    y, _ = draw_wrapped_block(page, margin, y, meta_text, content_w, fontname="helv", fontsize=9.0, color=MUTED_TEXT)
    y += 10.0

    y = record_and_draw_heading(
        page,
        truth,
        "Recorded Incidents",
        level=1,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="hebo",
        fontsize=11.5,
        color=DARK_TEXT,
        space_after=6.0,
    )

    y = draw_incident_header(page, y)

    table_cells: list[list[str | None]] = [
        ["ID", "Date", "Location", "Description", "Severity", None, None],
        [None, None, None, None, "Low", "Med", "High"],
    ]
    table_merges = [
        [0, 0, 2, 1],
        [0, 1, 2, 1],
        [0, 2, 2, 1],
        [0, 3, 2, 1],
        [0, 4, 1, 3],
    ]

    body_fs = 8.2
    body_lh = 10.8
    pad_x = 4.0
    pad_y = 5.0
    cb_size = 9.0

    for inc in incidents:
        id_lines = wrap_text(inc["id"], "hebo", body_fs, col_widths[0] - 2.0 * pad_x)
        date_lines = wrap_text(inc["date"], "helv", body_fs, col_widths[1] - 2.0 * pad_x)
        loc_lines = wrap_text(inc["location"], "helv", body_fs, col_widths[2] - 2.0 * pad_x)
        desc_lines = wrap_text(inc["desc"], "helv", body_fs, col_widths[3] - 2.0 * pad_x)
        max_lines = max(len(id_lines), len(date_lines), len(loc_lines), len(desc_lines), 1)
        row_h = max(24.0, max_lines * body_lh + 2.0 * pad_y)

        if y + row_h > content_bottom:
            page = doc.new_page(width=page_w, height=page_h)
            y = margin
            y = draw_incident_header(page, y)

        # Draw grid boxes for all 7 columns
        for ci in range(7):
            rect = pymupdf.Rect(col_xs[ci], y, col_xs[ci] + col_widths[ci], y + row_h)
            page.draw_rect(rect, color=BORDER_GRAY, fill=WHITE, width=0.65)

        # Draw text in cols 0..3
        col_specs = [
            (0, id_lines, "hebo"),
            (1, date_lines, "helv"),
            (2, loc_lines, "helv"),
            (3, desc_lines, "helv"),
        ]
        for ci, lines, fn in col_specs:
            ty = y + pad_y
            for ln in lines:
                draw_text(
                    page,
                    col_xs[ci] + pad_x,
                    ty + body_fs * 0.82,
                    ln,
                    fontname=fn,
                    fontsize=body_fs,
                    color=DARK_TEXT,
                )
                ty += body_lh

        # Draw checkboxes in cols 4..6
        for offset, level_name in enumerate(["Low", "Med", "High"]):
            ci = 4 + offset
            cx = col_xs[ci] + col_widths[ci] / 2.0
            cy = y + row_h / 2.0
            record_and_draw_drawn_checkbox(
                page,
                truth,
                cx=cx,
                cy=cy,
                size=cb_size,
                checked=(inc["sev"] == level_name),
                in_table=True,
            )

        table_cells.append(
            [
                " ".join(id_lines),
                " ".join(date_lines),
                " ".join(loc_lines),
                " ".join(desc_lines),
                "",
                "",
                "",
            ]
        )
        y += row_h

    truth["tables"].append(
        {
            "caption": None,
            "header_rows": 2,
            "cells": table_cells,
            "merges": table_merges,
        }
    )

    # Numbered list of follow-up actions with labels "1)", "2)", ...
    y += 18.0
    if y + 60.0 > content_bottom:
        page = doc.new_page(width=page_w, height=page_h)
        y = margin

    y = record_and_draw_heading(
        page,
        truth,
        "Follow-Up Actions",
        level=1,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="hebo",
        fontsize=11.5,
        color=DARK_TEXT,
        space_after=8.0,
    )

    for idx, action in enumerate(follow_up_actions, start=1):
        label = f"{idx})"
        est_lines = wrap_text(action, "helv", 9.2, content_w - 22.0)
        est_h = len(est_lines) * (9.2 * 1.35) + 6.0
        if y + est_h > content_bottom:
            page = doc.new_page(width=page_w, height=page_h)
            y = margin
        y = record_and_draw_list_item(
            page,
            truth,
            action,
            label=label,
            x=margin + 2.0,
            top_y=y,
            max_width=content_w - 2.0,
            fontname="helv",
            fontsize=9.2,
            indent=20.0,
            space_after=6.0,
        )

    total_pages = len(doc)
    for pi in range(total_pages):
        draw_page_footer(doc[pi], pi + 1, total_pages, margin)

    save_doc_and_truth(
        doc,
        truth,
        out_dir,
        stem,
        title="Workplace Safety & Operations Incident Log",
        subject="Incident Log Benchmark Document",
    )


# ---------------------------------------------------------------------------
# 3. shipping_label_sheet.pdf (1 page, Letter)
# ---------------------------------------------------------------------------
def build_shipping_label_sheet(out_dir: pathlib.Path) -> None:
    stem = "shipping_label_sheet"
    filename = f"{stem}.pdf"
    truth = new_truth(filename)
    page_w, page_h = LETTER_PORTRAIT
    margin = 54.0
    content_w = page_w - 2.0 * margin  # 504.0 pt

    shipments = [
        {
            "label": "SHP-01",
            "carrier": "UPS Ground",
            "tracking": "1Z999AA10123456784",
            "weight_kg": 4.25,
            "from_lines": [
                "Cascade Medical Supply Co.",
                "810 Harbor Industrial Way",
                "Seattle, WA 98134",
            ],
            "to_lines": [
                "Dr. Hannah Cho - Summit Clinic",
                "1420 NW Flanders Street, Suite 210",
                "Portland, OR 97209",
            ],
        },
        {
            "label": "SHP-02",
            "carrier": "FedEx 2Day",
            "tracking": "748902145632",
            "weight_kg": 1.80,
            "from_lines": [
                "Cascade Medical Supply Co.",
                "810 Harbor Industrial Way",
                "Seattle, WA 98134",
            ],
            "to_lines": [
                "Marcus Delgado - Valley Diagnostics",
                "305 South Capitol Boulevard",
                "Boise, ID 83702",
            ],
        },
        {
            "label": "SHP-03",
            "carrier": "DHL Express",
            "tracking": "8421950316",
            "weight_kg": 6.50,
            "from_lines": [
                "Cascade Medical Supply Co.",
                "810 Harbor Industrial Way",
                "Seattle, WA 98134",
            ],
            "to_lines": [
                "Priya Nair - Pacific Research Labs",
                "950 East Main Street, Bldg C",
                "Salt Lake City, UT 84102",
            ],
        },
        {
            "label": "SHP-04",
            "carrier": "USPS Priority",
            "tracking": "9405511899223104829105",
            "weight_kg": 2.45,
            "from_lines": [
                "Cascade Medical Supply Co.",
                "810 Harbor Industrial Way",
                "Seattle, WA 98134",
            ],
            "to_lines": [
                "Owen Brooks - Inland Dental Group",
                "612 West Sprague Avenue",
                "Spokane, WA 99201",
            ],
        },
    ]

    total_weight = round(sum(s["weight_kg"] for s in shipments), 2)

    doc = pymupdf.open()
    page = doc.new_page(width=page_w, height=page_h)
    y = margin

    y = record_and_draw_heading(
        page,
        truth,
        "Outbound Shipping Labels & Dispatch Manifest",
        level=0,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="hebo",
        fontsize=15.0,
        color=NAVY_BAND,
        space_after=4.0,
    )

    y, _ = draw_wrapped_block(
        page,
        margin,
        y,
        f"Dispatch Batch: B-2024-1104  |  Origin Warehouse: Seattle Hub  |  Packages: {len(shipments)}",
        content_w,
        fontname="helv",
        fontsize=9.0,
        color=MUTED_TEXT,
    )
    y += 12.0

    # Four shipping labels drawn as 2 x 2 separated rectangles (truth: no table)
    gap_x = 18.0
    gap_y = 16.0
    card_w = (content_w - gap_x) / 2.0  # 243.0 pt
    card_h = 172.0

    for idx, shp in enumerate(shipments):
        grid_r = idx // 2
        grid_c = idx % 2
        cx0 = margin + grid_c * (card_w + gap_x)
        cy0 = y + grid_r * (card_h + gap_y)
        card_rect = pymupdf.Rect(cx0, cy0, cx0 + card_w, cy0 + card_h)
        page.draw_rect(card_rect, color=(0.25, 0.28, 0.32), fill=WHITE, width=1.0)

        # Card header strip (light gray tint, small courier text)
        strip_h = 22.0
        page.draw_rect(
            pymupdf.Rect(cx0, cy0, cx0 + card_w, cy0 + strip_h),
            color=(0.25, 0.28, 0.32),
            fill=BOX_TINT,
            width=0.8,
        )
        draw_text(
            page,
            cx0 + 8.0,
            cy0 + 14.5,
            f"{shp['label']}  -  {shp['carrier']}",
            fontname="cobo",
            fontsize=8.8,
            color=DARK_TEXT,
        )
        draw_text(
            page,
            cx0 + 8.0,
            cy0 + 14.5,
            f"{shp['weight_kg']:.2f} kg",
            fontname="cour",
            fontsize=8.5,
            color=DARK_TEXT,
            align="right",
            box_width=card_w - 16.0,
        )

        # From block
        ly = cy0 + strip_h + 10.0
        draw_text(page, cx0 + 10.0, ly + 8.5 * 0.82, "From:", fontname="hebo", fontsize=8.5, color=MUTED_TEXT)
        ly += 11.5
        for addr_line in shp["from_lines"]:
            draw_text(page, cx0 + 14.0, ly + 8.5 * 0.82, addr_line, fontname="helv", fontsize=8.5, color=DARK_TEXT)
            ly += 11.0

        ly += 6.0
        # To block
        draw_text(page, cx0 + 10.0, ly + 8.5 * 0.82, "To:", fontname="hebo", fontsize=8.5, color=MUTED_TEXT)
        ly += 11.5
        for addr_line in shp["to_lines"]:
            draw_text(page, cx0 + 14.0, ly + 8.8 * 0.82, addr_line, fontname="helv", fontsize=8.8, color=DARK_TEXT)
            ly += 11.5

        # Bottom tracking strip line
        bot_line_y = cy0 + card_h - 22.0
        page.draw_line(
            pymupdf.Point(cx0 + 8.0, bot_line_y),
            pymupdf.Point(cx0 + card_w - 8.0, bot_line_y),
            color=LIGHT_RULE,
            width=0.6,
        )
        draw_text(
            page,
            cx0 + 10.0,
            bot_line_y + 13.5,
            f"Tracking: {shp['tracking']}",
            fontname="cour",
            fontsize=8.0,
            color=DARK_TEXT,
        )

    y += 2.0 * card_h + gap_y + 22.0

    # Manifest table below the labels (full grid)
    y = record_and_draw_heading(
        page,
        truth,
        "Dispatch Manifest",
        level=1,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="hebo",
        fontsize=12.0,
        color=DARK_TEXT,
        space_after=8.0,
    )

    m_headers = ["Label", "Carrier", "Tracking No.", "Weight kg"]
    m_widths = [76.0, 118.0, 220.0, 90.0]  # sum = 504.0
    m_aligns = ["left", "left", "left", "right"]

    m_rows: list[list[str]] = []
    for shp in shipments:
        m_rows.append(
            [
                shp["label"],
                shp["carrier"],
                shp["tracking"],
                f"{shp['weight_kg']:.2f}",
            ]
        )
    m_rows.append(["Total", "", "", f"{total_weight:.2f}"])

    m_hdr_h = 23.0
    cx = margin
    for ci, htxt in enumerate(m_headers):
        cw = m_widths[ci]
        page.draw_rect(
            pymupdf.Rect(cx, y, cx + cw, y + m_hdr_h),
            color=BORDER_GRAY,
            fill=HEADER_LIGHT,
            width=0.75,
        )
        draw_text(
            page,
            cx + 6.0,
            y + (m_hdr_h - 9.0) / 2.0 + 9.0 * 0.82,
            htxt,
            fontname="hebo",
            fontsize=9.0,
            color=DARK_TEXT,
            align=m_aligns[ci],
            box_width=cw - 12.0,
        )
        cx += cw
    y += m_hdr_h

    m_cells: list[list[str | None]] = [list(m_headers)]
    m_row_h = 22.0
    for r_idx, rdata in enumerate(m_rows):
        is_total = r_idx == len(m_rows) - 1
        row_fill = BOX_TINT if is_total else WHITE
        cx = margin
        rec_row: list[str] = []
        for ci, val in enumerate(rdata):
            cw = m_widths[ci]
            page.draw_rect(
                pymupdf.Rect(cx, y, cx + cw, y + m_row_h),
                color=BORDER_GRAY,
                fill=row_fill,
                width=0.7,
            )
            if is_total:
                fn = "hebo"
            elif ci == 2:
                fn = "cour"
            else:
                fn = "helv"
            lines = wrap_text(val, fn, 8.8, cw - 12.0)
            rec_row.append(" ".join(lines))
            if lines:
                draw_text(
                    page,
                    cx + 6.0,
                    y + (m_row_h - 8.8) / 2.0 + 8.8 * 0.82,
                    lines[0],
                    fontname=fn,
                    fontsize=8.8,
                    color=DARK_TEXT,
                    align=m_aligns[ci],
                    box_width=cw - 12.0,
                )
            cx += cw
        m_cells.append(rec_row)
        y += m_row_h

    truth["tables"].append(
        {
            "caption": None,
            "header_rows": 1,
            "cells": m_cells,
            "merges": [],
        }
    )

    y += 14.0
    draw_wrapped_block(
        page,
        margin,
        y,
        "Carrier Pickup Verification: All four parcels inspected, weighed, and staged at Bay 3 for 16:30 dispatch.",
        content_w,
        fontname="helv",
        fontsize=8.5,
        color=MUTED_TEXT,
    )

    save_doc_and_truth(
        doc,
        truth,
        out_dir,
        stem,
        title="Outbound Shipping Labels & Dispatch Manifest",
        subject="Shipping Label Sheet Benchmark Document",
    )


# ---------------------------------------------------------------------------
# 4. menu_card.pdf (1-2 pages, A4)
# ---------------------------------------------------------------------------
def build_menu_card(out_dir: pathlib.Path) -> None:
    stem = "menu_card"
    filename = f"{stem}.pdf"
    truth = new_truth(filename)
    page_w, page_h = A4_PORTRAIT
    margin = 56.0
    content_w = page_w - 2.0 * margin  # 483.0 pt
    content_bottom = page_h - margin

    menu_sections = [
        {
            "heading": "Starters",
            "dishes": [
                (
                    "Roasted Parsnip & Apple Veloute",
                    "Crisp sage leaves, toasted hazelnuts, and brown butter drizzle",
                    "$12",
                ),
                (
                    "Dungeness Crab Cakes",
                    "Fennel slaw, Meyer lemon aioli, and pickled shallots",
                    "$19",
                ),
                (
                    "Wood-Fired Maitake Mushrooms",
                    "Whipped ricotta, thyme oil, and grilled sourdough toast",
                    "$15",
                ),
                (
                    "Heirloom Beet & Chicory Salad",
                    "Aged goat cheese, blood orange segments, and walnut vinaigrette",
                    "$14",
                ),
                (
                    "Steamed Penn Cove Mussels",
                    "Dry cider broth, smoked bacon, leeks, and charred baguette",
                    "$18",
                ),
            ],
        },
        {
            "heading": "Mains",
            "dishes": [
                (
                    "Cedar-Plank Wild King Salmon",
                    "Charred broccolini, fingerling potatoes, and dill creme fraiche",
                    "$34",
                ),
                (
                    "Dry-Aged Ribeye Steak",
                    "Roasted bone marrow butter, crispy shallots, and thyme jus",
                    "$46",
                ),
                (
                    "Pan-Roasted Half Heritage Chicken",
                    "Creamy polenta, glazed heirloom carrots, and pan gravy",
                    "$28",
                ),
                (
                    "Braised Lamb Shank",
                    "White bean cassoulet, rosemary gremolata, and roasted garlic",
                    "$36",
                ),
                (
                    "Butternut Squash Agnolotti",
                    "Sage brown butter, toasted pumpkin seeds, and aged Parmigiano",
                    "$25",
                ),
                (
                    "Seared Pacific Halibut",
                    "Saffron fennel broth, Manila clams, and Yukon gold puree",
                    "$38",
                ),
            ],
        },
        {
            "heading": "Desserts",
            "dishes": [
                (
                    "Warm Dark Chocolate Tart",
                    "Salted caramel glaze, espresso chantilly, and cacao nibs",
                    "$12",
                ),
                (
                    "Honeycrisp Apple Galette",
                    "Flaky butter pastry and house-churned vanilla bean ice cream",
                    "$11",
                ),
                (
                    "Toasted Hazelnut Panna Cotta",
                    "Poached Comice pear, spiced cider reduction, and crisp tuile",
                    "$11",
                ),
                (
                    "Artisanal Pacific Northwest Cheese Plate",
                    "Three regional cheeses, quince paste, honeycomb, and walnut crackers",
                    "$16",
                ),
            ],
        },
    ]

    footer_note = (
        "Please inform your server of any food allergies or dietary restrictions. "
        "Consuming raw or undercooked meats or seafood may increase your risk of foodborne illness. "
        "An 18% service charge is added to parties of six or more."
    )

    doc = pymupdf.open()
    page = doc.new_page(width=page_w, height=page_h)
    y = margin

    # Large centred restaurant title (level 0)
    y = record_and_draw_heading(
        page,
        truth,
        "THE ALDERWOOD BISTRO",
        level=0,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="tibo",
        fontsize=21.0,
        color=DARK_TEXT,
        align="center",
        space_after=2.0,
    )

    y, _ = draw_wrapped_block(
        page,
        margin,
        y,
        "Seasonal Kitchen & Wood-Fired Fare  -  Portland, Oregon",
        content_w,
        fontname="heit",
        fontsize=9.5,
        color=MUTED_TEXT,
        align="center",
    )
    y += 6.0
    page.draw_line(
        pymupdf.Point(margin + 90.0, y),
        pymupdf.Point(page_w - margin - 90.0, y),
        color=BORDER_GRAY,
        width=0.8,
    )
    y += 14.0

    dish_col_w = 405.0
    price_col_w = content_w - dish_col_w  # 78.0 pt
    price_x = margin + dish_col_w

    for sec_idx, sec in enumerate(menu_sections):
        if sec_idx > 0:
            y += 8.0
        # Ensure heading + first dish fit together
        if y + 60.0 > content_bottom - 38.0:
            page = doc.new_page(width=page_w, height=page_h)
            y = margin

        y = record_and_draw_heading(
            page,
            truth,
            sec["heading"],
            level=1,
            x=margin,
            top_y=y,
            max_width=content_w,
            fontname="tibo",
            fontsize=13.5,
            color=DARK_TEXT,
            align="center",
            space_after=6.0,
        )

        sec_cells: list[list[str | None]] = []
        for dish_name, desc, price in sec["dishes"]:
            name_lines = wrap_text(dish_name, "tibo", 10.5, dish_col_w - 8.0)
            desc_lines = wrap_text(desc, "tiro", 8.8, dish_col_w - 8.0)
            item_h = len(name_lines) * 13.0 + len(desc_lines) * 11.2 + 8.0
            if y + item_h > content_bottom - 38.0:
                page = doc.new_page(width=page_w, height=page_h)
                y = margin

            # Dish name (left) and Price (right-aligned on first line)
            first_baseline = y + 10.5 * 0.82
            draw_text(
                page,
                price_x,
                first_baseline,
                price,
                fontname="tibo",
                fontsize=10.5,
                color=DARK_TEXT,
                align="right",
                box_width=price_col_w,
            )
            ny = y
            for nl in name_lines:
                draw_text(page, margin, ny + 10.5 * 0.82, nl, fontname="tibo", fontsize=10.5, color=DARK_TEXT)
                ny += 13.0
            for dl in desc_lines:
                draw_text(page, margin, ny + 8.8 * 0.82, dl, fontname="tiro", fontsize=8.8, color=MUTED_TEXT)
                ny += 11.2

            dish_cell_text = " ".join(name_lines + desc_lines)
            sec_cells.append([dish_cell_text, price])
            y = ny + 8.0

        truth["tables"].append(
            {
                "caption": None,
                "header_rows": 0,
                "cells": sec_cells,
                "merges": [],
            }
        )

    # Footer note in italics (heit)
    footer_lines = wrap_text(footer_note, "heit", 8.2, content_w - 20.0)
    footer_block_h = len(footer_lines) * 10.8 + 10.0
    if y + footer_block_h > content_bottom:
        page = doc.new_page(width=page_w, height=page_h)
        footer_y = content_bottom - footer_block_h
    else:
        footer_y = max(y + 10.0, content_bottom - footer_block_h)

    page.draw_line(
        pymupdf.Point(margin + 60.0, footer_y - 6.0),
        pymupdf.Point(page_w - margin - 60.0, footer_y - 6.0),
        color=LIGHT_RULE,
        width=0.6,
    )
    fy = footer_y
    for fl in footer_lines:
        draw_text(
            page,
            margin + 10.0,
            fy + 8.2 * 0.82,
            fl,
            fontname="heit",
            fontsize=8.2,
            color=MUTED_TEXT,
            align="center",
            box_width=content_w - 20.0,
        )
        fy += 10.8

    save_doc_and_truth(
        doc,
        truth,
        out_dir,
        stem,
        title="The Alderwood Bistro Dinner Menu",
        subject="Restaurant Menu Benchmark Document",
    )


# ---------------------------------------------------------------------------
# 5. training_certificate_register.pdf (2 pages, Letter, landscape)
# ---------------------------------------------------------------------------
def build_training_certificate_register(out_dir: pathlib.Path) -> None:
    stem = "training_certificate_register"
    filename = f"{stem}.pdf"
    truth = new_truth(filename)
    page_w, page_h = LETTER_LANDSCAPE
    margin = 54.0
    content_w = page_w - 2.0 * margin  # 684.0 pt
    content_bottom = page_h - margin - 20.0  # 538.0 pt

    # 30 employees with realistic courses, valid completion dates, and consistent expiry dates
    courses = [
        ("OSHA 10-Hour General Industry Safety", 2),
        ("Powered Industrial Truck (Forklift) Operator", 3),
        ("Lockout/Tagout (LOTO) Authorized Employee", 1),
        ("Hazardous Waste Operations (HAZWOPER 8-Hr)", 1),
        ("CPR, AED & Workplace First Aid", 2),
        ("Confined Space Entry & Rescue Fundamentals", 2),
    ]
    employees = [
        "Catherine Alvarez",
        "Benjamin Brooks",
        "Nadia Chakraborty",
        "David Kowalski",
        "Elena Morales",
        "Franklin Okafor",
        "Grace Takahashi",
        "Hector Ramirez",
        "Isabelle Laurent",
        "Jason Lindholm",
        "Keiko Watanabe",
        "Liam O'Sullivan",
        "Maya Deshmukh",
        "Nathaniel Price",
        "Olivia Lindqvist",
        "Patrick Gallagher",
        "Rachel Rosenfeld",
        "Samuel Mensah",
        "Tessa Van Der Berg",
        "Umar Farooq",
        "Victoria Castellano",
        "William Sorensen",
        "Ximena Delgado",
        "Yusuf Al-Mansoor",
        "Zoe Papadopoulos",
        "Arthur Pendelton",
        "Brianna Holloway",
        "Carlos Echeverria",
        "Diana Novak",
        "Ethan Callahan",
    ]

    records: list[list[str]] = []
    for idx, emp in enumerate(employees, start=1):
        course_name, valid_years = courses[(idx - 1) % len(courses)]
        month = ((idx - 1) % 10) + 1  # Jan..Oct 2024
        day = ((idx * 5) % 26) + 2    # 2..27
        comp_date = f"2024-{month:02d}-{day:02d}"
        exp_date = f"{2024 + valid_years}-{month:02d}-{day:02d}"
        cert_id = f"CERT-2024-{idx:04d}"
        records.append([str(idx), emp, course_name, comp_date, exp_date, cert_id])

    headers = ["No.", "Employee", "Course", "Completed", "Expires", "Certificate ID"]
    col_widths = [34.0, 134.0, 250.0, 80.0, 80.0, 106.0]  # sum = 684.0
    col_aligns = ["center", "left", "left", "center", "center", "left"]
    col_xs = [margin]
    for cw in col_widths[:-1]:
        col_xs.append(col_xs[-1] + cw)

    hdr_h = 24.0
    row_h = 23.0

    def draw_reg_header(pg: pymupdf.Page, start_y: float) -> float:
        for ci, htxt in enumerate(headers):
            rect = pymupdf.Rect(col_xs[ci], start_y, col_xs[ci] + col_widths[ci], start_y + hdr_h)
            pg.draw_rect(rect, color=BORDER_GRAY, fill=HEADER_LIGHT, width=0.75)
            draw_text(
                pg,
                col_xs[ci] + 5.0,
                start_y + (hdr_h - 8.8) / 2.0 + 8.8 * 0.82,
                htxt,
                fontname="hebo",
                fontsize=8.8,
                color=DARK_TEXT,
                align=col_aligns[ci],
                box_width=col_widths[ci] - 10.0,
            )
        return start_y + hdr_h

    doc = pymupdf.open()
    page = doc.new_page(width=page_w, height=page_h)
    y = margin

    y = record_and_draw_heading(
        page,
        truth,
        "Employee Safety & Compliance Training Certificate Register",
        level=0,
        x=margin,
        top_y=y,
        max_width=content_w,
        fontname="hebo",
        fontsize=14.5,
        color=NAVY_BAND,
        space_after=4.0,
    )

    y, _ = draw_wrapped_block(
        page,
        margin,
        y,
        f"Organization: Meridian Manufacturing Corp.  |  Compliance Audit Cycle: FY 2024  |  Total Certificates: {len(records)}",
        content_w,
        fontname="helv",
        fontsize=9.0,
        color=MUTED_TEXT,
    )
    y += 10.0

    y = draw_reg_header(page, y)

    table_cells: list[list[str | None]] = [list(headers)]
    for rec in records:
        if y + row_h > content_bottom:
            page = doc.new_page(width=page_w, height=page_h)
            y = margin
            y = draw_reg_header(page, y)

        recorded_row: list[str] = []
        for ci, val in enumerate(rec):
            cw = col_widths[ci]
            rect = pymupdf.Rect(col_xs[ci], y, col_xs[ci] + cw, y + row_h)
            page.draw_rect(rect, color=BORDER_GRAY, fill=WHITE, width=0.65)
            fn = "cour" if ci == 5 else "helv"
            fs = 8.4 if ci == 5 else 8.6
            lines = wrap_text(val, fn, fs, cw - 10.0)
            recorded_row.append(" ".join(lines))
            if lines:
                draw_text(
                    page,
                    col_xs[ci] + 5.0,
                    y + (row_h - fs) / 2.0 + fs * 0.82,
                    lines[0],
                    fontname=fn,
                    fontsize=fs,
                    color=DARK_TEXT,
                    align=col_aligns[ci],
                    box_width=cw - 10.0,
                )
        table_cells.append(recorded_row)
        y += row_h

    truth["tables"].append(
        {
            "caption": None,
            "header_rows": 1,
            "cells": table_cells,
            "merges": [],
        }
    )

    # "Note:" line directly below the table on page 2
    y += 10.0
    note_text = (
        "Note: Employees whose certifications expire within 60 days must complete refresher training "
        "through the HR Learning Portal prior to the listed expiration date."
    )
    draw_wrapped_block(page, margin, y, note_text, content_w, fontname="heit", fontsize=8.8, color=DARK_TEXT)

    total_pages = len(doc)
    for pi in range(total_pages):
        draw_page_footer(doc[pi], pi + 1, total_pages, margin)

    save_doc_and_truth(
        doc,
        truth,
        out_dir,
        stem,
        title="Employee Safety & Compliance Training Certificate Register",
        subject="Training Certificate Register Benchmark Document",
    )


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_n.py OUTPUT_DIR\n")
        return 2
    out_dir = pathlib.Path(argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    build_utility_statement(out_dir)
    build_incident_log(out_dir)
    build_shipping_label_sheet(out_dir)
    build_menu_card(out_dir)
    build_training_certificate_register(out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
