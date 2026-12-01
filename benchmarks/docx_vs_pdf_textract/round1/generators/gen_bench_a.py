# Test-document generator written by Google Gemini (Gemini app, Neon model, high thinking) on request for this
# benchmark (prompt: write the .docx files and their ground truth from the same data); reviewed before use (imports:
# python-docx, Pillow, json, standard library; it only writes <name>.docx and <name>.truth.json into OUTPUT_DIR).
# Documents: bank_statement insurance_claim lab_report product_spec purchase_order 
# Kept unchanged so the documents can be regenerated.
#!/usr/bin/env python3
"""Generate realistic business .docx test documents and exact ground-truth JSON files."""

import io
import json
import os
import sys
from decimal import Decimal

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image, ImageDraw


W_NS = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
W14_NS = 'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml"'


def make_logo_bytes():
    """Draw a purely geometric company emblem in memory (no letters or digits)."""
    size = 120
    img = Image.new("RGBA", (size, size), (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle([8, 8, 112, 112], radius=18, fill=(24, 58, 96, 255))
    draw.polygon([(26, 84), (60, 28), (74, 28), (40, 84)], fill=(56, 163, 165, 255))
    draw.polygon([(52, 84), (86, 28), (100, 28), (66, 84)], fill=(235, 179, 52, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def set_cell_shading(cell, hex_color):
    shd = parse_xml(f'<w:shd {W_NS} w:fill="{hex_color}"/>')
    cell._tc.get_or_add_tcPr().append(shd)


def set_cell_margins(cell, top=60, bottom=60, left=100, right=100):
    tc_mar = parse_xml(
        f'<w:tcMar {W_NS}>'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f'</w:tcMar>'
    )
    cell._tc.get_or_add_tcPr().append(tc_mar)


def set_table_borders(table, mode="grid", color="BFBFBF", sz="4"):
    if mode == "none":
        val = "none"
        borders_xml = (
            f'<w:tblBorders {W_NS}>'
            f'<w:top w:val="{val}" w:sz="0" w:space="0" w:color="auto"/>'
            f'<w:left w:val="{val}" w:sz="0" w:space="0" w:color="auto"/>'
            f'<w:bottom w:val="{val}" w:sz="0" w:space="0" w:color="auto"/>'
            f'<w:right w:val="{val}" w:sz="0" w:space="0" w:color="auto"/>'
            f'<w:insideH w:val="{val}" w:sz="0" w:space="0" w:color="auto"/>'
            f'<w:insideV w:val="{val}" w:sz="0" w:space="0" w:color="auto"/>'
            f'</w:tblBorders>'
        )
    else:
        borders_xml = (
            f'<w:tblBorders {W_NS}>'
            f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
            f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
            f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
            f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
            f'<w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
            f'<w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color}"/>'
            f'</w:tblBorders>'
        )
    tbl_pr = table._tbl.tblPr
    existing = tbl_pr.find(qn("w:tblBorders"))
    if existing is not None:
        tbl_pr.remove(existing)
    tbl_pr.append(parse_xml(borders_xml))


def set_row_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    tr_pr.append(parse_xml(f'<w:tblHeader {W_NS}/>'))


def set_row_cant_split(row):
    tr_pr = row._tr.get_or_add_trPr()
    tr_pr.append(parse_xml(f'<w:cantSplit {W_NS}/>'))


def add_complex_field(paragraph, field_name, cached_text, font_name="Calibri", font_size=9, color=None):
    def _styled_run():
        r = paragraph.add_run()
        r.font.name = font_name
        r.font.size = Pt(font_size)
        if color is not None:
            r.font.color.rgb = color
        return r

    r_begin = _styled_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    r_begin._r.append(fld_begin)

    r_instr = _styled_run()
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = f" {field_name} "
    r_instr._r.append(instr)

    r_sep = _styled_run()
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    r_sep._r.append(fld_sep)

    r_val = paragraph.add_run(cached_text)
    r_val.font.name = font_name
    r_val.font.size = Pt(font_size)
    if color is not None:
        r_val.font.color.rgb = color

    r_end = _styled_run()
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    r_end._r.append(fld_end)


def append_checkbox_sdt(paragraph, checked):
    val_str = "1" if checked else "0"
    glyph = "\u2612" if checked else "\u2610"
    sdt_xml = (
        f'<w:sdt {W_NS} {W14_NS}>'
        f'<w:sdtPr>'
        f'<w:rPr>'
        f'<w:rFonts w:ascii="MS Gothic" w:eastAsia="MS Gothic" w:hAnsi="MS Gothic" w:cs="MS Gothic"/>'
        f'</w:rPr>'
        f'<w14:checkbox>'
        f'<w14:checked w14:val="{val_str}"/>'
        f'<w14:checkedState w14:val="2612" w14:font="MS Gothic"/>'
        f'<w14:uncheckedState w14:val="2610" w14:font="MS Gothic"/>'
        f'</w14:checkbox>'
        f'</w:sdtPr>'
        f'<w:sdtContent>'
        f'<w:r>'
        f'<w:rPr>'
        f'<w:rFonts w:ascii="MS Gothic" w:eastAsia="MS Gothic" w:hAnsi="MS Gothic" w:cs="MS Gothic"/>'
        f'</w:rPr>'
        f'<w:t>{glyph}</w:t>'
        f'</w:r>'
        f'</w:sdtContent>'
        f'</w:sdt>'
    )
    paragraph._p.append(parse_xml(sdt_xml))


def append_checkbox_glyph(paragraph, checked, font_size=10):
    glyph = "\u2612" if checked else "\u2610"
    r = paragraph.add_run(glyph)
    r.font.name = "MS Gothic"
    r.font.size = Pt(font_size)


def run_spec(text, bold=False, italic=False, vert=None, color=None, size=None, font_name=None):
    return {
        "text": text,
        "bold": bold,
        "italic": italic,
        "vert": vert,
        "color": color,
        "size": size,
        "font_name": font_name,
    }


def checkbox_spec(checked, kind="glyph"):
    return {
        "checkbox": True,
        "checked": bool(checked),
        "kind": kind,
    }


def cell_spec(
    paragraphs,
    row_span=1,
    col_span=1,
    align=WD_ALIGN_PARAGRAPH.LEFT,
    bg_color=None,
    v_align=WD_ALIGN_VERTICAL.CENTER,
):
    norm_paras = []
    for p in paragraphs:
        if isinstance(p, str):
            norm_paras.append([run_spec(p)])
        elif isinstance(p, dict):
            norm_paras.append([p])
        else:
            norm_paras.append(list(p))
    return {
        "paragraphs": norm_paras,
        "row_span": row_span,
        "col_span": col_span,
        "align": align,
        "bg_color": bg_color,
        "v_align": v_align,
    }


class DocBuilder:
    """Builds a python-docx Document and its synchronized ground-truth dictionary."""

    def __init__(
        self,
        filename,
        font_name="Calibri",
        font_size=10,
        page_width=8.5,
        page_height=11.0,
        top_margin=0.7,
        bottom_margin=0.7,
        left_margin=0.7,
        right_margin=0.7,
    ):
        self.filename = filename
        self.default_font = font_name
        self.default_size = font_size
        self.doc = docx.Document()

        sec = self.doc.sections[0]
        sec.page_width = Inches(page_width)
        sec.page_height = Inches(page_height)
        sec.top_margin = Inches(top_margin)
        sec.bottom_margin = Inches(bottom_margin)
        sec.left_margin = Inches(left_margin)
        sec.right_margin = Inches(right_margin)

        normal_style = self.doc.styles["Normal"]
        normal_style.font.name = font_name
        normal_style.font.size = Pt(font_size)

        self.headings = []
        self.list_items = []
        self.tables = []
        self.checkboxes = []
        self._pending_caption = None

    def _apply_run_style(self, run, spec):
        run.font.name = spec.get("font_name") or self.default_font
        run.font.size = Pt(spec.get("size") or self.default_size)
        run.bold = bool(spec.get("bold", False))
        run.italic = bool(spec.get("italic", False))
        vert = spec.get("vert")
        if vert == "sup":
            run.font.superscript = True
        elif vert == "sub":
            run.font.subscript = True
        if spec.get("color") is not None:
            run.font.color.rgb = spec["color"]

    def add_picture_centered(self, img_stream, width_inches=0.65, space_after=4):
        self._pending_caption = None
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after)
        run = p.add_run()
        run.add_picture(img_stream, width=Inches(width_inches))

    def add_title(self, text, size=18, color=RGBColor(0x1B, 0x36, 0x5D), space_after=6):
        self._pending_caption = None
        p = self.doc.add_paragraph(style="Title")
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(space_after)
        r = p.add_run(text)
        r.font.name = self.default_font
        r.font.size = Pt(size)
        r.bold = True
        r.font.color.rgb = color
        self.headings.append({"text": text, "level": 0})
        return p

    def add_heading(self, text, level=1, size=None, color=RGBColor(0x1B, 0x36, 0x5D), space_before=10, space_after=4):
        self._pending_caption = None
        style_name = f"Heading {level}"
        p = self.doc.add_paragraph(style=style_name)
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        r = p.add_run(text)
        r.font.name = self.default_font
        r.font.size = Pt(size if size is not None else (13 if level == 1 else 11))
        r.bold = True
        r.font.color.rgb = color
        self.headings.append({"text": text, "level": level})
        return p

    def add_bold_section_label(self, text, size=11, color=RGBColor(0x1B, 0x36, 0x5D), space_before=8, space_after=3):
        self._pending_caption = None
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        r = p.add_run(text)
        r.font.name = self.default_font
        r.font.size = Pt(size)
        r.bold = True
        r.font.color.rgb = color
        self.headings.append({"text": text, "level": 1})
        return p

    def add_paragraph(
        self,
        items,
        align=WD_ALIGN_PARAGRAPH.LEFT,
        space_before=0,
        space_after=4,
        line_spacing=1.15,
    ):
        self._pending_caption = None
        if isinstance(items, str):
            items = [run_spec(items)]
        elif isinstance(items, dict):
            items = [items]

        p = self.doc.add_paragraph()
        p.alignment = align
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.line_spacing = line_spacing

        for item in items:
            if item.get("checkbox"):
                if item["kind"] == "content_control":
                    append_checkbox_sdt(p, item["checked"])
                else:
                    append_checkbox_glyph(p, item["checked"], font_size=self.default_size)
                self.checkboxes.append(
                    {
                        "checked": bool(item["checked"]),
                        "in_table": False,
                        "kind": item["kind"],
                    }
                )
            else:
                r = p.add_run(item["text"])
                self._apply_run_style(r, item)
        return p

    def add_list_item(self, items, ordered=True, label=None, space_after=2):
        self._pending_caption = None
        if isinstance(items, str):
            items = [run_spec(items)]
        elif isinstance(items, dict):
            items = [items]

        style_name = "List Number" if ordered else "List Bullet"
        p = self.doc.add_paragraph(style=style_name)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after)

        text_parts = []
        for item in items:
            r = p.add_run(item["text"])
            self._apply_run_style(r, item)
            text_parts.append(item["text"])

        self.list_items.append(
            {
                "text": "".join(text_parts),
                "label": label if ordered else None,
            }
        )
        return p

    def add_caption(self, text, space_before=8, space_after=3):
        p = self.doc.add_paragraph(style="Caption")
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        r = p.add_run(text)
        r.font.name = self.default_font
        r.font.size = Pt(9.5)
        r.italic = True
        r.font.color.rgb = RGBColor(0x33, 0x33, 0x33)
        self._pending_caption = text
        return p

    def add_page_break(self):
        self._pending_caption = None
        self.doc.add_page_break()

    def add_table(
        self,
        grid_specs,
        header_rows=0,
        style="Table Grid",
        col_widths=None,
        border_mode="grid",
        repeat_header_rows=0,
        cell_padding=(55, 55, 90, 90),
    ):
        caption = self._pending_caption
        self._pending_caption = None

        num_rows = len(grid_specs)
        num_cols = len(grid_specs[0]) if num_rows > 0 else 0
        table = self.doc.add_table(rows=num_rows, cols=num_cols)
        if style:
            table.style = style
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False

        if border_mode == "none":
            set_table_borders(table, mode="none")
        elif border_mode == "grid":
            set_table_borders(table, mode="grid", color="BFBFBF", sz="4")

        for r_idx in range(repeat_header_rows):
            set_row_header(table.rows[r_idx])

        for r_idx, row in enumerate(table.rows):
            set_row_cant_split(row)
            if col_widths:
                for c_idx, w_in in enumerate(col_widths):
                    row.cells[c_idx].width = Inches(w_in)

        merges = []
        for r_idx in range(num_rows):
            for c_idx in range(num_cols):
                spec = grid_specs[r_idx][c_idx]
                if spec is None:
                    continue
                r_span = spec.get("row_span", 1)
                c_span = spec.get("col_span", 1)
                if r_span > 1 or c_span > 1:
                    merges.append([r_idx, c_idx, r_span, c_span])
                    top_left = table.cell(r_idx, c_idx)
                    bottom_right = table.cell(r_idx + r_span - 1, c_idx + c_span - 1)
                    top_left.merge(bottom_right)

        truth_cells = [[None for _ in range(num_cols)] for _ in range(num_rows)]

        for r_idx in range(num_rows):
            for c_idx in range(num_cols):
                spec = grid_specs[r_idx][c_idx]
                if spec is None:
                    truth_cells[r_idx][c_idx] = None
                    continue

                cell = table.cell(r_idx, c_idx)
                cell.vertical_alignment = spec.get("v_align", WD_ALIGN_VERTICAL.CENTER)
                set_cell_margins(cell, *cell_padding)
                if spec.get("bg_color"):
                    set_cell_shading(cell, spec["bg_color"])

                para_texts = []
                for p_idx, p_items in enumerate(spec["paragraphs"]):
                    p = cell.paragraphs[0] if p_idx == 0 else cell.add_paragraph()
                    p.alignment = spec.get("align", WD_ALIGN_PARAGRAPH.LEFT)
                    p.paragraph_format.space_before = Pt(0)
                    p.paragraph_format.space_after = Pt(1 if p_idx < len(spec["paragraphs"]) - 1 else 0)
                    p.paragraph_format.line_spacing = 1.08

                    run_texts = []
                    for item in p_items:
                        if item.get("checkbox"):
                            if item["kind"] == "content_control":
                                append_checkbox_sdt(p, item["checked"])
                            else:
                                append_checkbox_glyph(p, item["checked"], font_size=self.default_size)
                            self.checkboxes.append(
                                {
                                    "checked": bool(item["checked"]),
                                    "in_table": True,
                                    "kind": item["kind"],
                                }
                            )
                        else:
                            r = p.add_run(item["text"])
                            self._apply_run_style(r, item)
                            run_texts.append(item["text"])

                    p_joined = "".join(run_texts).strip()
                    para_texts.append(p_joined)

                non_empty = [t for t in para_texts if t != ""]
                truth_cells[r_idx][c_idx] = " ".join(non_empty) if non_empty else ""

        self.tables.append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": merges,
            }
        )
        return table

    def write(self, output_dir):
        docx_path = os.path.join(output_dir, f"{self.filename}.docx")
        truth_path = os.path.join(output_dir, f"{self.filename}.truth.json")

        self.doc.save(docx_path)
        truth = {
            "document": f"{self.filename}.docx",
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
        }
        with open(truth_path, "w", encoding="utf-8") as f:
            json.dump(truth, f, ensure_ascii=False, indent=1)


def fmt_money(val):
    return f"${val:,.2f}"


def build_purchase_order(output_dir):
    b = DocBuilder("purchase_order", font_name="Calibri", font_size=9.5, top_margin=0.6, bottom_margin=0.6)

    b.add_picture_centered(make_logo_bytes(), width_inches=0.55, space_after=2)
    b.add_paragraph(
        [run_spec("Meridian Industrial Supply Co.", bold=False, size=12, color=RGBColor(0x1B, 0x36, 0x5D))],
        space_after=1,
    )
    b.add_paragraph(
        [run_spec("4800 Harborview Parkway, Suite 300, Seattle, WA 98104 | Tel: (206) 555-0148", size=8.5, color=RGBColor(0x55, 0x55, 0x55))],
        space_after=6,
    )

    b.add_title("PURCHASE ORDER", size=17, space_after=6)

    meta_rows = [
        ("PO Number:", "PO-2025-08412"),
        ("Order Date:", "March 14, 2025"),
        ("Vendor:", "Apex Precision Components Ltd."),
        ("Payment Terms:", "Net 30 Days"),
    ]
    meta_grid = [
        [
            cell_spec([[run_spec(k, bold=True)]]),
            cell_spec([[run_spec(v)]]),
        ]
        for k, v in meta_rows
    ]
    b.add_table(meta_grid, header_rows=0, style=None, col_widths=[1.5, 5.6], border_mode="none", cell_padding=(30, 30, 40, 40))

    b.add_paragraph([run_spec(" ", size=4)], space_after=2)

    ship_bill_grid = [
        [
            cell_spec([[run_spec("Ship To", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Bill To", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
        ],
        [
            cell_spec(
                [
                    "Meridian West Distribution Center",
                    "Attn: Receiving Dock B",
                    "1290 Logistics Way, Tacoma, WA 98421",
                ]
            ),
            cell_spec(
                [
                    "Meridian Industrial Supply Co.",
                    "Accounts Payable Department",
                    "4800 Harborview Parkway, Suite 300, Seattle, WA 98104",
                ]
            ),
        ],
    ]
    b.add_table(ship_bill_grid, header_rows=1, style="Table Grid", col_widths=[3.55, 3.55], cell_padding=(45, 45, 80, 80))

    b.add_paragraph([run_spec(" ", size=4)], space_after=2)

    line_items = [
        ("SKU-1042", "Stainless Steel Ball Bearings (Box of 50)", 10, Decimal("85.00")),
        ("SKU-1188", "High-Torque Servo Motor 24V DC", 6, Decimal("320.00")),
        ("SKU-2031", "Anodized Aluminum Extrusion Rail 2m", 25, Decimal("44.00")),
        ("SKU-2190", "Industrial Proximity Sensor M18", 15, Decimal("62.00")),
        ("SKU-3055", "Shielded Control Cable 18 AWG (100m Spool)", 8, Decimal("145.00")),
        ("SKU-3412", "Pneumatic Solenoid Valve Manifold 4-Port", 4, Decimal("410.00")),
        ("SKU-4019", "Heavy-Duty Castor Wheel Set (4-Pack)", 12, Decimal("75.00")),
        ("SKU-4502", "Digital Pressure Transducer 0-100 PSI", 5, Decimal("230.00")),
        ("SKU-5110", "DIN Rail Power Supply 480W 24V", 8, Decimal("195.00")),
        ("SKU-5890", "Nitrile O-Ring Assortment Kit (400-Piece)", 20, Decimal("62.00")),
    ]

    subtotal = Decimal("0.00")
    item_grid = [
        [
            cell_spec([[run_spec("Item", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Description", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Qty", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
            cell_spec([[run_spec("Unit Price", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
            cell_spec([[run_spec("Amount", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
        ]
    ]

    for sku, desc, qty, unit_price in line_items:
        amount = unit_price * qty
        subtotal += amount
        item_grid.append(
            [
                cell_spec([sku]),
                cell_spec([desc]),
                cell_spec([str(qty)], align=WD_ALIGN_PARAGRAPH.RIGHT),
                cell_spec([fmt_money(unit_price)], align=WD_ALIGN_PARAGRAPH.RIGHT),
                cell_spec([fmt_money(amount)], align=WD_ALIGN_PARAGRAPH.RIGHT),
            ]
        )

    tax = (subtotal * Decimal("0.08")).quantize(Decimal("0.01"))
    shipping = Decimal("275.00")
    total = subtotal + tax + shipping

    summary_rows = [
        ("Subtotal", subtotal, False, None),
        ("Tax (8%)", tax, False, None),
        ("Shipping", shipping, False, None),
        ("Total", total, True, "EAF0F8"),
    ]
    for label, val, is_bold, bg in summary_rows:
        item_grid.append(
            [
                cell_spec([[run_spec(label, bold=is_bold)]], col_span=4, align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color=bg),
                None,
                None,
                None,
                cell_spec([[run_spec(fmt_money(val), bold=is_bold)]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color=bg),
            ]
        )

    b.add_table(
        item_grid,
        header_rows=1,
        style="Table Grid",
        col_widths=[0.95, 3.35, 0.55, 1.1, 1.15],
        repeat_header_rows=1,
        cell_padding=(40, 40, 65, 65),
    )

    b.add_heading("Terms and Conditions", level=1, space_before=8, space_after=3)
    terms = [
        "Please reference PO-2025-08412 on all packing slips, commercial invoices, and shipping labels.",
        "Deliveries are accepted Monday through Friday between 07:00 and 16:00 PST at Receiving Dock B.",
        "All goods must meet ISO 9001 quality tolerances and include material certificates upon arrival.",
        "Invoices are payable Net 30 Days from receipt and inspection of conforming goods.",
    ]
    for idx, term in enumerate(terms, start=1):
        b.add_list_item(term, ordered=True, label=f"{idx}.")

    b.add_paragraph([run_spec(" ", size=4)], space_after=4)

    approval_grid = [
        [
            cell_spec(["Approved by: ____________________________"]),
            cell_spec(["Date: ____________________________"]),
        ],
        [
            cell_spec(["Authorized Buyer: _______________________"]),
            cell_spec(["Department: ______________________"]),
        ],
    ]
    b.add_table(approval_grid, header_rows=0, style=None, col_widths=[3.55, 3.55], border_mode="none", cell_padding=(50, 50, 40, 40))

    b.write(output_dir)


def build_insurance_claim(output_dir):
    b = DocBuilder("insurance_claim", font_name="Arial", font_size=9.5, top_margin=0.6, bottom_margin=0.6)

    b.add_title("COMMERCIAL PROPERTY & AUTO LOSS CLAIM FORM", size=16, space_after=6)

    claimant_details = [
        ("Policy Number", "CMP-774920-04"),
        ("Claim Reference", "CLM-2025-03918"),
        ("Named Insured", "Northstar Logistics & Warehousing Inc."),
        ("Date of Loss", "February 22, 2025"),
        ("Primary Contact", "Elena Rostova, Risk & Compliance Manager (503-555-0192)"),
    ]
    for label, val in claimant_details:
        b.add_paragraph(
            [
                run_spec(f"{label}: ", bold=True),
                run_spec(val, bold=False),
            ],
            space_after=2,
        )

    b.add_heading("Type of Loss", level=1, space_before=8, space_after=3)

    loss_types = [
        [
            (True, "content_control", "Commercial Auto Collision"),
            (False, "content_control", "Theft or Vandalism"),
        ],
        [
            (True, "glyph", "Cargo & Transit Damage"),
            (False, "glyph", "Fire or Smoke Damage"),
        ],
        [
            (False, "content_control", "Water or Flood Intrusion"),
            (True, "glyph", "Weather / Windstorm Impact"),
        ],
    ]
    loss_grid = []
    for row in loss_types:
        row_cells = []
        for checked, kind, label in row:
            row_cells.append(
                cell_spec(
                    [[checkbox_spec(checked, kind=kind), run_spec(f" {label}")]]
                )
            )
        loss_grid.append(row_cells)

    b.add_table(loss_grid, header_rows=0, style="Table Grid", col_widths=[3.55, 3.55], cell_padding=(45, 45, 80, 80))

    b.add_heading("Incident Description", level=1, space_before=8, space_after=3)
    b.add_paragraph(
        "On February 22, 2025 at approximately 14:35 PST, insured tractor-trailer Unit #14 was traveling northbound on Interstate 5 near Milepost 284 outside Portland, Oregon during severe windstorm gusts exceeding 55 mph. A sudden crosswind displaced an adjacent commercial vehicle into Lane 2, causing an unavoidable collision with the front right assembly and side trailer panel of Unit #14.",
        space_after=4,
    )
    b.add_paragraph(
        "Oregon State Police responded to the scene (Incident Report #OSP-25-11408) and arranged heavy-duty flatbed towing to Cascade Fleet Repair Depot. Fourteen palletized cartons of commercial electronics inside the box trailer suffered impact damage and were transferred to certified inspection storage.",
        space_after=4,
    )

    b.add_heading("Itemized Damages Schedule", level=1, space_before=8, space_after=2)
    b.add_paragraph("Verified repair estimates and cargo valuation schedules are itemized below:", space_after=3)

    damages_items = [
        ("Section A: Fleet Vehicle Repairs", [
            ("DMG-01", "Tractor Unit", "Front bumper, radiator assembly, and headlight housing replacement", Decimal("4850.00")),
            ("DMG-02", "Box Trailer", "Rear door frame realignment and hydraulic liftgate cylinder repair", Decimal("3200.00")),
            ("DMG-03", "Towing & Recovery", "Heavy-duty flatbed recovery from Milepost 284 to repair depot", Decimal("950.00")),
        ]),
        ("Section B: Cargo & Transit Losses", [
            ("DMG-04", "Palletized Electronics", "14 damaged commercial barcode scanners (Invoice #INV-9921)", Decimal("3640.00")),
            ("DMG-05", "Inspection & Handling", "Emergency transfer and certified marine/cargo surveyor inspection", Decimal("610.00")),
        ]),
    ]

    damages_grid = [
        [
            cell_spec([[run_spec("Item Code", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Damage Category", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Description of Loss", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Claimed Amount", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
        ]
    ]

    grand_total = Decimal("0.00")
    for section_title, items in damages_items:
        damages_grid.append(
            [
                cell_spec([[run_spec(section_title, bold=True)]], col_span=4, bg_color="E8EEF5"),
                None,
                None,
                None,
            ]
        )
        for code, cat, desc, amt in items:
            grand_total += amt
            damages_grid.append(
                [
                    cell_spec([code]),
                    cell_spec([cat]),
                    cell_spec([desc]),
                    cell_spec([fmt_money(amt)], align=WD_ALIGN_PARAGRAPH.RIGHT),
                ]
            )

    damages_grid.append(
        [
            cell_spec([[run_spec("Total Claimed Damages", bold=True)]], col_span=3, align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="F2F4F8"),
            None,
            None,
            cell_spec([[run_spec(fmt_money(grand_total), bold=True)]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="F2F4F8"),
        ]
    )

    b.add_table(damages_grid, header_rows=1, style="Table Grid", col_widths=[0.95, 1.55, 3.45, 1.15], cell_padding=(35, 35, 65, 65))

    b.add_heading("Claimant Declaration", level=1, space_before=8, space_after=3)
    b.add_paragraph(
        "I hereby certify that the foregoing statements, loss descriptions, and supporting repair invoices are true, accurate, and complete to the best of my knowledge and belief. I understand that any material misrepresentation may void coverage under Policy CMP-774920-04.",
        space_after=4,
    )

    b.add_page_break()

    b.add_heading("Authorization and Signatures", level=1, space_before=4, space_after=4)
    b.add_paragraph(
        "Please sign and date below to authorize claim processing and direct settlement disbursement.",
        space_after=8,
    )

    sig_grid = [
        [
            cell_spec(["Claimant Signature: _________________________"]),
            cell_spec(["Date Signed: _________________________"]),
        ],
        [
            cell_spec(["Printed Name & Title: _______________________"]),
            cell_spec(["Assigned Adjuster: ___________________"]),
        ],
    ]
    b.add_table(sig_grid, header_rows=0, style="Table Grid", col_widths=[3.55, 3.55], cell_padding=(90, 90, 80, 80))

    b.write(output_dir)


def build_lab_report(output_dir):
    b = DocBuilder("lab_report", font_name="Arial", font_size=9.5, top_margin=0.65, bottom_margin=0.65)

    sec = b.doc.sections[0]
    hdr = sec.header
    hp = hdr.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    hr1 = hp.add_run("PACIFIC DIAGNOSTIC & CLINICAL LABORATORIES")
    hr1.font.name = "Arial"
    hr1.font.size = Pt(11)
    hr1.bold = True
    hr1.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)
    hp2 = hdr.add_paragraph()
    hr2 = hp2.add_run("CLIA ID: 50D2094811 | 2100 NW Flanders St, Portland, OR 97210 | Lab Director: Dr. H. Lindqvist, MD, PhD")
    hr2.font.name = "Arial"
    hr2.font.size = Pt(8)
    hr2.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

    b.add_title("CLINICAL LABORATORY TEST REPORT", size=16, space_after=6)

    patient_rows = [
        [("Patient Name:", True), ("Marcus Vance", False), ("Accession ID:", True), ("LAB-2025-44109", False)],
        [("Date of Birth:", True), ("1978-06-19 (46 yrs)", False), ("Collection Date:", True), ("2025-03-10 07:45", False)],
        [("Sex:", True), ("Male", False), ("Received Date:", True), ("2025-03-10 09:12", False)],
        [("Ordering Physician:", True), ("Dr. Priya Nair, MD", False), ("Specimen Type:", True), ("Whole Blood / Serum", False)],
    ]
    patient_grid = [
        [cell_spec([[run_spec(txt, bold=is_b)]]) for txt, is_b in row]
        for row in patient_rows
    ]
    b.add_table(patient_grid, header_rows=0, style=None, col_widths=[1.4, 2.15, 1.35, 2.2], border_mode="none", cell_padding=(30, 30, 40, 40))

    b.add_paragraph([run_spec(" ", size=4)], space_after=2)

    red = RGBColor(0xB0, 0x00, 0x20)
    blue = RGBColor(0x0D, 0x47, 0xA1)

    results_rows = [
        (
            [run_spec("WBC Count"), run_spec("1", vert="sup")],
            [run_spec("12.4", bold=True)],
            [run_spec("10"), run_spec("9", vert="sup"), run_spec("/L")],
            [run_spec("4.0 - 11.0")],
            [run_spec("H", bold=True, color=red)],
        ),
        (
            [run_spec("RBC Count")],
            [run_spec("4.72")],
            [run_spec("10"), run_spec("12", vert="sup"), run_spec("/L")],
            [run_spec("4.50 - 5.90")],
            [run_spec("")],
        ),
        (
            [run_spec("Hemoglobin")],
            [run_spec("14.6")],
            [run_spec("g/dL")],
            [run_spec("13.5 - 17.5")],
            [run_spec("")],
        ),
        (
            [run_spec("Platelet Count"), run_spec("2", vert="sup")],
            [run_spec("138", bold=True)],
            [run_spec("10"), run_spec("9", vert="sup"), run_spec("/L")],
            [run_spec("150 - 400")],
            [run_spec("L", bold=True, color=blue)],
        ),
        (
            [run_spec("Sodium")],
            [run_spec("140")],
            [run_spec("mmol/L")],
            [run_spec("136 - 145")],
            [run_spec("")],
        ),
        (
            [run_spec("Potassium")],
            [run_spec("4.3")],
            [run_spec("mmol/L")],
            [run_spec("3.5 - 5.1")],
            [run_spec("")],
        ),
        (
            [run_spec("CO"), run_spec("2", vert="sub"), run_spec(" (Bicarbonate)")],
            [run_spec("21", bold=True)],
            [run_spec("mmol/L")],
            [run_spec("22 - 29")],
            [run_spec("L", bold=True, color=blue)],
        ),
        (
            [run_spec("Glucose, Fasting"), run_spec("3", vert="sup")],
            [run_spec("118", bold=True)],
            [run_spec("mg/dL")],
            [run_spec("70 - 99")],
            [run_spec("H", bold=True, color=red)],
        ),
        (
            [run_spec("HbA"), run_spec("1c", vert="sub")],
            [run_spec("6.3", bold=True)],
            [run_spec("%")],
            [run_spec("4.0 - 5.6")],
            [run_spec("H", bold=True, color=red)],
        ),
        (
            [run_spec("Creatinine")],
            [run_spec("0.98")],
            [run_spec("mg/dL")],
            [run_spec("0.74 - 1.35")],
            [run_spec("")],
        ),
    ]

    results_grid = [
        [
            cell_spec([[run_spec("Test", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Result", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
            cell_spec([[run_spec("Units", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Reference Range", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Flag", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.CENTER, bg_color="1B365D"),
        ]
    ]
    for test_runs, res_runs, unit_runs, ref_runs, flag_runs in results_rows:
        results_grid.append(
            [
                cell_spec([test_runs]),
                cell_spec([res_runs], align=WD_ALIGN_PARAGRAPH.RIGHT),
                cell_spec([unit_runs]),
                cell_spec([ref_runs]),
                cell_spec([flag_runs], align=WD_ALIGN_PARAGRAPH.CENTER),
            ]
        )

    b.add_table(results_grid, header_rows=1, style="Table Grid", col_widths=[2.1, 1.0, 1.25, 1.85, 0.9], cell_padding=(40, 40, 65, 65))

    b.add_bold_section_label("Interpretation Notes", size=10.5, space_before=10, space_after=3)
    gray = RGBColor(0x59, 0x59, 0x59)
    b.add_paragraph(
        [
            run_spec("Mild leukocytosis", size=8, color=gray),
            run_spec("1", vert="sup", size=8, color=gray),
            run_spec(" and borderline thrombocytopenia", size=8, color=gray),
            run_spec("2", vert="sup", size=8, color=gray),
            run_spec(" observed on automated hematology analyzer; peripheral smear reviewed and confirmed free of platelet clumping.", size=8, color=gray),
        ],
        space_after=3,
    )
    b.add_paragraph(
        [
            run_spec("Elevated fasting plasma glucose", size=8, color=gray),
            run_spec("3", vert="sup", size=8, color=gray),
            run_spec(" together with HbA1c of 6.3% falls within the prediabetic range (5.7% - 6.4%); repeat metabolic testing in 3 months is advised.", size=8, color=gray),
        ],
        space_after=6,
    )

    b.add_bold_section_label("Reference Notes", size=10.5, space_before=6, space_after=3)
    notes = [
        "Automated differential verified by Sysmex XN-1000 analyzer; manual slide review performed per laboratory protocol.",
        "Low platelet count confirmed on citrate-anticoagulated specimen to exclude EDTA-induced pseudothrombocytopenia.",
        "Fasting status (>= 8 hours) self-reported at phlebotomy draw; enzymatic hexokinase assay calibrated to NIST SRM 965.",
    ]
    for idx, note in enumerate(notes, start=1):
        b.add_list_item(note, ordered=True, label=f"{idx}.")

    b.write(output_dir)


def build_bank_statement(output_dir):
    b = DocBuilder("bank_statement", font_name="Calibri", font_size=9.5, top_margin=0.65, bottom_margin=0.65)

    sec = b.doc.sections[0]
    hdr = sec.header
    hp = hdr.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.LEFT
    hr = hp.add_run("HARBORVIEW COMMERCIAL BANK N.A.  |  Commercial Treasury Services")
    hr.font.name = "Calibri"
    hr.font.size = Pt(10)
    hr.bold = True
    hr.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)

    ftr = sec.footer
    fp = ftr.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    gray = RGBColor(0x59, 0x59, 0x59)
    r_pre = fp.add_run("Page ")
    r_pre.font.name = "Calibri"
    r_pre.font.size = Pt(9)
    r_pre.font.color.rgb = gray
    add_complex_field(fp, "PAGE", "1", font_name="Calibri", font_size=9, color=gray)
    r_mid = fp.add_run(" of ")
    r_mid.font.name = "Calibri"
    r_mid.font.size = Pt(9)
    r_mid.font.color.rgb = gray
    add_complex_field(fp, "NUMPAGES", "3", font_name="Calibri", font_size=9, color=gray)

    b.add_title("MONTHLY COMMERCIAL CHECKING STATEMENT", size=16, space_after=4)
    b.add_paragraph(
        "Account Holder: Cascade Precision Manufacturing LLC | 740 Industrial Way, Everett, WA 98201",
        space_after=6,
    )

    opening_balance = Decimal("42500.00")

    base_templates = [
        ("ACH Credit - Pacific Aerospace Corp", Decimal("0.00"), Decimal("8450.00")),
        ("Wire Debit - Apex Steel & Alloys", Decimal("3210.00"), Decimal("0.00")),
        ("ACH Debit - Puget Sound Energy", Decimal("640.00"), Decimal("0.00")),
        ("Check #4102 - Northwest Freight Lines", Decimal("1480.00"), Decimal("0.00")),
        ("Merchant Settlement - Stripe Commercial", Decimal("0.00"), Decimal("4120.00")),
        ("ACH Debit -ADP Commercial Payroll", Decimal("9850.00"), Decimal("0.00")),
        ("ACH Credit - Soundview Medical Devices", Decimal("0.00"), Decimal("6300.00")),
        ("Card Purchase - Grainger Industrial", Decimal("415.00"), Decimal("0.00")),
        ("ACH Debit - ComCast Business Fiber", Decimal("245.00"), Decimal("0.00")),
        ("ACH Credit - Evergreen Robotics Inc", Decimal("0.00"), Decimal("5980.00")),
        ("Check #4103 - Metro Tool & Die Supply", Decimal("1890.00"), Decimal("0.00")),
        ("Wire Debit - Harborview Equipment Lease", Decimal("2750.00"), Decimal("0.00")),
        ("ACH Credit - Olympic Marine Systems", Decimal("0.00"), Decimal("7200.00")),
        ("ACH Debit - Travelers Commercial Ins", Decimal("1120.00"), Decimal("0.00")),
        ("Card Purchase - Uline Shipping Supplies", Decimal("530.00"), Decimal("0.00")),
    ]

    transactions = []
    balance = opening_balance
    total_debits = Decimal("0.00")
    total_credits = Decimal("0.00")

    for i in range(60):
        day = (i // 3) + 1
        if day > 28:
            day = 28
        date_str = f"2025-02-{day:02d}"
        desc_base, debit, credit = base_templates[i % len(base_templates)]
        ref_num = 1001 + i
        desc = f"{desc_base} (Ref #{ref_num})"
        balance = balance - debit + credit
        total_debits += debit
        total_credits += credit
        transactions.append((date_str, desc, debit, credit, balance))

    closing_balance = balance

    b.add_heading("Account Summary", level=1, space_before=6, space_after=2)
    b.add_paragraph("Summary of commercial checking balances for statement cycle February 1 - February 28, 2025:", space_after=3)

    summary_grid = [
        [
            cell_spec([[run_spec("Account Number", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Statement Period", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Opening Balance", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
            cell_spec([[run_spec("Total Credits", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
            cell_spec([[run_spec("Total Debits", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
            cell_spec([[run_spec("Closing Balance", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
        ],
        [
            cell_spec(["8840-2910-44"]),
            cell_spec(["Feb 1 - Feb 28, 2025"]),
            cell_spec([fmt_money(opening_balance)], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec([fmt_money(total_credits)], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec([fmt_money(total_debits)], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec([[run_spec(fmt_money(closing_balance), bold=True)]], align=WD_ALIGN_PARAGRAPH.RIGHT),
        ],
    ]
    b.add_table(summary_grid, header_rows=1, style="Table Grid", col_widths=[1.15, 1.35, 1.15, 1.15, 1.15, 1.15], cell_padding=(40, 40, 50, 50))

    b.add_heading("Transaction History", level=1, space_before=8, space_after=2)
    b.add_paragraph("Chronological ledger of posted debits, credits, and running daily balances:", space_after=3)

    tx_grid = [
        [
            cell_spec([[run_spec("Date", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Description", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Debit", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
            cell_spec([[run_spec("Credit", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
            cell_spec([[run_spec("Balance", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
        ]
    ]

    for idx, (date_str, desc, debit, credit, run_bal) in enumerate(transactions):
        bg = "F7F9FC" if idx % 2 == 1 else None
        debit_str = fmt_money(debit) if debit > 0 else ""
        credit_str = fmt_money(credit) if credit > 0 else ""
        tx_grid.append(
            [
                cell_spec([date_str], bg_color=bg),
                cell_spec([desc], bg_color=bg),
                cell_spec([debit_str], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color=bg),
                cell_spec([credit_str], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color=bg),
                cell_spec([fmt_money(run_bal)], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color=bg),
            ]
        )

    b.add_table(
        tx_grid,
        header_rows=1,
        style="Table Grid",
        col_widths=[0.95, 3.15, 0.95, 0.95, 1.1],
        repeat_header_rows=1,
        cell_padding=(28, 28, 50, 50),
    )

    b.add_paragraph(
        "For billing inquiries, wire verification, or unauthorized transaction reporting, please contact Harborview Commercial Client Services at 1-800-555-0199 (Monday - Friday, 06:00 - 20:00 PST) or visit harborviewbank.example.com.",
        space_before=8,
        space_after=4,
    )

    b.write(output_dir)


def build_product_spec(output_dir):
    b = DocBuilder("product_spec", font_name="Calibri", font_size=10, top_margin=0.65, bottom_margin=0.65)

    b.add_title("VX-400 INDUSTRIAL EDGE GATEWAY SPECIFICATION", size=16, space_after=6)

    b.add_heading("System Overview", level=1, space_before=6, space_after=3)
    b.add_paragraph(
        "The VX-400 Series Industrial Edge Gateway provides deterministic protocol translation, local time-series buffering, and TLS 1.3 telemetry uplink for discrete manufacturing lines and remote substation assets.",
        space_after=4,
    )

    b.add_heading("Architecture and Connectivity", level=2, space_before=6, space_after=2)
    b.add_paragraph(
        "Powered by a quad-core ARM Cortex-A53 processor with 4 GB ECC LPDDR4 memory and 32 GB industrial eMMC flash, the platform supports dual isolated Gigabit Ethernet ports, two RS-485 serial interfaces, and CAN-FD fieldbus integration.",
        space_after=4,
    )

    b.add_heading("Environmental and Compliance", level=2, space_before=6, space_after=2)
    b.add_paragraph(
        "All VX-400 variants operate fanlessly across -40 C to +75 C ambient temperatures and comply with IEC 61000-6-2 industrial immunity, UL 61010-1 safety, and FCC Part 15 Class A emissions standards.",
        space_after=4,
    )

    b.add_heading("Electrical and Mechanical Specifications", level=1, space_before=8, space_after=2)
    b.add_paragraph("Comparison of power input, galvanic isolation, and enclosure ratings across VX-400 hardware configurations:", space_after=3)

    spec_grid = [
        [
            cell_spec([[run_spec("Electrical", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], col_span=3, align=WD_ALIGN_PARAGRAPH.CENTER, bg_color="1B365D"),
            None,
            None,
            cell_spec([[run_spec("Mechanical", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], col_span=2, align=WD_ALIGN_PARAGRAPH.CENTER, bg_color="274E82"),
            None,
        ],
        [
            cell_spec([[run_spec("Input Voltage", bold=True)]], bg_color="D9E2F3"),
            cell_spec([[run_spec("Max Power", bold=True)]], bg_color="D9E2F3"),
            cell_spec([[run_spec("Isolation Rating", bold=True)]], bg_color="D9E2F3"),
            cell_spec([[run_spec("Enclosure Material", bold=True)]], bg_color="E2EFDA"),
            cell_spec([[run_spec("IP Rating", bold=True)]], bg_color="E2EFDA"),
        ],
        [
            cell_spec(["12 - 24 V DC"]),
            cell_spec(["18 W"]),
            cell_spec(["2.5 kV RMS"]),
            cell_spec(["Anodized Aluminum"]),
            cell_spec(["IP65"]),
        ],
        [
            cell_spec(["24 - 48 V DC"]),
            cell_spec(["24 W"]),
            cell_spec(["3.0 kV RMS"]),
            cell_spec(["Anodized Aluminum"]),
            cell_spec(["IP65"]),
        ],
        [
            cell_spec(["100 - 240 V AC"]),
            cell_spec(["30 W"]),
            cell_spec(["4.0 kV RMS"]),
            cell_spec(["316 Stainless Steel"]),
            cell_spec(["IP67"]),
        ],
        [
            cell_spec(["12 - 48 V DC PoE+"]),
            cell_spec(["25.5 W"]),
            cell_spec(["2.5 kV RMS"]),
            cell_spec(["Die-Cast Zinc Alloy"]),
            cell_spec(["IP66"]),
        ],
    ]
    b.add_table(
        spec_grid,
        header_rows=2,
        style="Table Grid",
        col_widths=[1.45, 1.1, 1.35, 1.95, 1.25],
        repeat_header_rows=2,
        cell_padding=(40, 40, 65, 65),
    )

    b.add_heading("Key Hardware and Firmware Features", level=1, space_before=8, space_after=3)
    features = [
        "Hardware TPM 2.0 cryptographic module with secure boot and X.509 certificate storage.",
        "Native protocol drivers for Modbus TCP/RTU, OPC UA, EtherNet/IP, and MQTT Sparkplug B.",
        "Dual redundant DC power inputs with automatic failover switching under 2 milliseconds.",
        "Integrated DIN-rail clip and wall-mount flange kit included in standard packaging.",
        "Watchdog timer with hardware-enforced recovery and local store-and-forward ring buffer.",
    ]
    for feat in features:
        b.add_list_item(feat, ordered=False)

    b.add_caption("Table 1: Physical Dimensions and Net Weight by Model Variant", space_before=8, space_after=3)
    dim_grid = [
        [
            cell_spec([[run_spec("Model Variant", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], bg_color="1B365D"),
            cell_spec([[run_spec("Width (mm)", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
            cell_spec([[run_spec("Height (mm)", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
            cell_spec([[run_spec("Depth (mm)", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
            cell_spec([[run_spec("Net Weight (g)", bold=True, color=RGBColor(0xFF, 0xFF, 0xFF))]], align=WD_ALIGN_PARAGRAPH.RIGHT, bg_color="1B365D"),
        ],
        [
            cell_spec(["VX-400A"]),
            cell_spec(["140"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["105"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["42"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["620"], align=WD_ALIGN_PARAGRAPH.RIGHT),
        ],
        [
            cell_spec(["VX-400B"]),
            cell_spec(["140"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["105"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["48"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["680"], align=WD_ALIGN_PARAGRAPH.RIGHT),
        ],
        [
            cell_spec(["VX-400E"]),
            cell_spec(["165"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["120"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["55"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["1,150"], align=WD_ALIGN_PARAGRAPH.RIGHT),
        ],
        [
            cell_spec(["VX-400H"]),
            cell_spec(["150"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["110"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["46"], align=WD_ALIGN_PARAGRAPH.RIGHT),
            cell_spec(["790"], align=WD_ALIGN_PARAGRAPH.RIGHT),
        ],
    ]
    b.add_table(dim_grid, header_rows=1, style="Table Grid", col_widths=[1.7, 1.35, 1.35, 1.35, 1.35], cell_padding=(40, 40, 65, 65))

    b.write(output_dir)


def main():
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_bench_a.py OUTPUT_DIR\n")
        sys.exit(1)

    output_dir = sys.argv[1]
    os.makedirs(output_dir, exist_ok=True)

    build_purchase_order(output_dir)
    build_insurance_claim(output_dir)
    build_lab_report(output_dir)
    build_bank_statement(output_dir)
    build_product_spec(output_dir)


if __name__ == "__main__":
    main()