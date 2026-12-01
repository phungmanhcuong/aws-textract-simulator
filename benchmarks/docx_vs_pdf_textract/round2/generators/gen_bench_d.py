# Test-document generator written by Google Gemini (Gemini app, Neon model, high thinking) on request for this
# benchmark (prompt: write the .docx files and their ground truth from the same data); reviewed before use (imports:
# python-docx, Pillow, json, standard library; it only writes <name>.docx and <name>.truth.json into OUTPUT_DIR).
# Documents: maintenance_checklist meeting_agenda product_catalog sales_report supplier_onboarding 
# Kept unchanged so the documents can be regenerated.
#!/usr/bin/env python3
"""Generate realistic .docx benchmark documents and exact ground-truth JSON files."""

import io
import json
import os
import sys

import docx
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from PIL import Image, ImageDraw

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"

CHECKED_GLYPH = "\u2612"
UNCHECKED_GLYPH = "\u2610"


def set_run_font(run, font_name, size_pt=None, bold=None, italic=None, color_rgb=None):
    run.font.name = font_name
    r_pr = run._r.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is None:
        r_fonts = OxmlElement("w:rFonts")
        r_pr.insert(0, r_fonts)
    r_fonts.set(qn("w:ascii"), font_name)
    r_fonts.set(qn("w:hAnsi"), font_name)
    r_fonts.set(qn("w:eastAsia"), font_name)
    r_fonts.set(qn("w:cs"), font_name)
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color_rgb is not None:
        run.font.color.rgb = RGBColor(*color_rgb)


def set_cell_shading(cell, fill_hex):
    tc_pr = cell._tc.get_or_add_tcPr()
    existing = tc_pr.find(qn("w:shd"))
    if existing is not None:
        tc_pr.remove(existing)
    shd = parse_xml(
        f'<w:shd xmlns:w="{W_NS}" w:val="clear" w:color="auto" w:fill="{fill_hex}"/>'
    )
    tc_pr.append(shd)


def set_cell_margins(cell, top=75, bottom=75, left=110, right=110):
    tc_pr = cell._tc.get_or_add_tcPr()
    existing = tc_pr.find(qn("w:tcMar"))
    if existing is not None:
        tc_pr.remove(existing)
    tc_mar = parse_xml(
        f'<w:tcMar xmlns:w="{W_NS}">'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f"</w:tcMar>"
    )
    tc_pr.append(tc_mar)


def set_row_cant_split(row):
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(parse_xml(f'<w:cantSplit xmlns:w="{W_NS}"/>'))


def set_row_header(row):
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:tblHeader")) is None:
        tr_pr.append(parse_xml(f'<w:tblHeader xmlns:w="{W_NS}"/>'))


def set_table_widths(table, col_widths):
    total_twips = sum(int(round(w * 1440)) for w in col_widths)
    tbl_pr = table._tbl.tblPr
    tbl_w = tbl_pr.find(qn("w:tblW"))
    if tbl_w is None:
        tbl_w = OxmlElement("w:tblW")
        tbl_pr.append(tbl_w)
    tbl_w.set(qn("w:w"), str(total_twips))
    tbl_w.set(qn("w:type"), "dxa")

    tbl_grid = table._tbl.tblGrid
    if tbl_grid is not None:
        grid_cols = tbl_grid.findall(qn("w:gridCol"))
        for gc, width_in in zip(grid_cols, col_widths):
            gc.set(qn("w:w"), str(int(round(width_in * 1440))))


def make_checkbox_sdt(checked, sdt_id, size_half_pts=22):
    val = "1" if checked else "0"
    glyph = CHECKED_GLYPH if checked else UNCHECKED_GLYPH
    return parse_xml(
        f'<w:sdt xmlns:w="{W_NS}" xmlns:w14="{W14_NS}">'
        f"<w:sdtPr>"
        f"<w:rPr>"
        f'<w:rFonts w:ascii="MS Gothic" w:eastAsia="MS Gothic" w:hAnsi="MS Gothic" w:cs="MS Gothic"/>'
        f'<w:sz w:val="{size_half_pts}"/>'
        f'<w:szCs w:val="{size_half_pts}"/>'
        f"</w:rPr>"
        f'<w:id w:val="{sdt_id}"/>'
        f"<w14:checkbox>"
        f'<w14:checked w14:val="{val}"/>'
        f'<w14:checkedState w14:val="2612" w14:font="MS Gothic"/>'
        f'<w14:uncheckedState w14:val="2610" w14:font="MS Gothic"/>'
        f"</w14:checkbox>"
        f"</w:sdtPr>"
        f"<w:sdtContent>"
        f"<w:r>"
        f"<w:rPr>"
        f'<w:rFonts w:ascii="MS Gothic" w:eastAsia="MS Gothic" w:hAnsi="MS Gothic" w:cs="MS Gothic"/>'
        f'<w:sz w:val="{size_half_pts}"/>'
        f'<w:szCs w:val="{size_half_pts}"/>'
        f"</w:rPr>"
        f"<w:t>{glyph}</w:t>"
        f"</w:r>"
        f"</w:sdtContent>"
        f"</w:sdt>"
    )


def add_custom_multilevel_numbering(doc):
    """Add custom abstractNum (level 0 '1.', level 1 'a.') + num before first w:num."""
    numbering_el = doc.part.numbering_part.element
    abs_ids = [
        int(el.get(qn("w:abstractNumId")))
        for el in numbering_el.findall(qn("w:abstractNum"))
    ]
    num_ids = [
        int(el.get(qn("w:numId"))) for el in numbering_el.findall(qn("w:num"))
    ]
    new_abs_id = (max(abs_ids) + 1) if abs_ids else 1
    new_num_id = (max(num_ids) + 1) if num_ids else 1

    abstract_num = parse_xml(
        f'<w:abstractNum xmlns:w="{W_NS}" w:abstractNumId="{new_abs_id}">'
        f'<w:multiLevelType w:val="multilevel"/>'
        f'<w:lvl w:ilvl="0">'
        f'<w:start w:val="1"/>'
        f'<w:numFmt w:val="decimal"/>'
        f'<w:lvlText w:val="%1."/>'
        f'<w:lvlJc w:val="left"/>'
        f"<w:pPr>"
        f'<w:ind w:left="360" w:hanging="360"/>'
        f"</w:pPr>"
        f"</w:lvl>"
        f'<w:lvl w:ilvl="1">'
        f'<w:start w:val="1"/>'
        f'<w:numFmt w:val="lowerLetter"/>'
        f'<w:lvlText w:val="%2."/>'
        f'<w:lvlJc w:val="left"/>'
        f"<w:pPr>"
        f'<w:ind w:left="720" w:hanging="360"/>'
        f"</w:pPr>"
        f"</w:lvl>"
        f"</w:abstractNum>"
    )
    num_el = parse_xml(
        f'<w:num xmlns:w="{W_NS}" w:numId="{new_num_id}">'
        f'<w:abstractNumId w:val="{new_abs_id}"/>'
        f"</w:num>"
    )

    first_num = numbering_el.find(qn("w:num"))
    if first_num is not None:
        idx = list(numbering_el).index(first_num)
        numbering_el.insert(idx, abstract_num)
    else:
        numbering_el.append(abstract_num)
    numbering_el.append(num_el)
    return new_num_id


class DocBuilder:
    """Builds a python-docx Document and its ground truth dict simultaneously."""

    def __init__(self, filename, font_name="Calibri", font_size=10.5):
        self.filename = filename
        self.font_name = font_name
        self.font_size = font_size
        self.doc = docx.Document()
        self._sdt_counter = 100001
        self.truth = {
            "document": filename,
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
        }
        self._configure_page_and_styles()

    def _configure_page_and_styles(self):
        for section in self.doc.sections:
            section.page_width = Inches(8.5)
            section.page_height = Inches(11.0)
            section.top_margin = Inches(0.85)
            section.bottom_margin = Inches(0.85)
            section.left_margin = Inches(0.85)
            section.right_margin = Inches(0.85)

        normal = self.doc.styles["Normal"]
        normal.font.name = self.font_name
        normal.font.size = Pt(self.font_size)
        normal.font.color.rgb = RGBColor(0x1F, 0x29, 0x33)
        normal.paragraph_format.space_before = Pt(0)
        normal.paragraph_format.space_after = Pt(6)
        normal.paragraph_format.line_spacing = 1.15

        title_style = self.doc.styles["Title"]
        title_style.font.name = self.font_name
        title_style.font.size = Pt(20)
        title_style.font.bold = True
        title_style.font.color.rgb = RGBColor(0x10, 0x2A, 0x43)
        title_style.paragraph_format.space_before = Pt(0)
        title_style.paragraph_format.space_after = Pt(10)

        h1 = self.doc.styles["Heading 1"]
        h1.font.name = self.font_name
        h1.font.size = Pt(13.5)
        h1.font.bold = True
        h1.font.color.rgb = RGBColor(0x10, 0x2A, 0x43)
        h1.paragraph_format.space_before = Pt(12)
        h1.paragraph_format.space_after = Pt(5)
        h1.paragraph_format.keep_with_next = True

        h2 = self.doc.styles["Heading 2"]
        h2.font.name = self.font_name
        h2.font.size = Pt(11.5)
        h2.font.bold = True
        h2.font.color.rgb = RGBColor(0x24, 0x3B, 0x53)
        h2.paragraph_format.space_before = Pt(9)
        h2.paragraph_format.space_after = Pt(4)
        h2.paragraph_format.keep_with_next = True

        for list_style_name in ("List Bullet", "List Number"):
            if list_style_name in self.doc.styles:
                st = self.doc.styles[list_style_name]
                st.font.name = self.font_name
                st.font.size = Pt(self.font_size)
                st.font.color.rgb = RGBColor(0x1F, 0x29, 0x33)
                st.paragraph_format.space_before = Pt(1)
                st.paragraph_format.space_after = Pt(3)

        self._ensure_caption_style()

    def _ensure_caption_style(self):
        try:
            style = self.doc.styles["Caption"]
        except KeyError:
            style = self.doc.styles.add_style("Caption", WD_STYLE_TYPE.PARAGRAPH)
            style.base_style = self.doc.styles["Normal"]
        style.font.name = self.font_name
        style.font.size = Pt(9.5)
        style.font.italic = True
        style.font.bold = False
        style.font.color.rgb = RGBColor(0x33, 0x4E, 0x68)
        style.paragraph_format.space_before = Pt(8)
        style.paragraph_format.space_after = Pt(4)
        style.paragraph_format.keep_with_next = True
        return style

    def add_title(self, text):
        p = self.doc.add_paragraph(style="Title")
        r = p.add_run(text)
        set_run_font(r, self.font_name, 20, bold=True, color_rgb=(0x10, 0x2A, 0x43))
        self.truth["headings"].append({"text": text, "level": 0})
        return p

    def add_heading(self, text, level=1):
        style_name = f"Heading {level}"
        p = self.doc.add_paragraph(style=style_name)
        size = 13.5 if level == 1 else 11.5
        color = (0x10, 0x2A, 0x43) if level == 1 else (0x24, 0x3B, 0x53)
        r = p.add_run(text)
        set_run_font(r, self.font_name, size, bold=True, color_rgb=color)
        self.truth["headings"].append({"text": text, "level": level})
        return p

    def add_paragraph(self, text, space_before=0, space_after=6, italic=False):
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        r = p.add_run(text)
        set_run_font(r, self.font_name, self.font_size, italic=italic)
        return p

    def add_paragraph_with_superscripts(self, segments, space_before=0, space_after=6):
        """segments: list of (text, is_superscript) tuples."""
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        for text, is_sup in segments:
            r = p.add_run(text)
            set_run_font(r, self.font_name, self.font_size)
            if is_sup:
                r.font.superscript = True
        return p

    def add_label_value_line(self, label, value):
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(2)
        r_label = p.add_run(f"{label}: ")
        set_run_font(r_label, self.font_name, self.font_size, bold=True)
        r_val = p.add_run(value)
        set_run_font(r_val, self.font_name, self.font_size, bold=False)
        return p

    def add_bullet_items(self, items):
        for text in items:
            p = self.doc.add_paragraph(style="List Bullet")
            r = p.add_run(text)
            set_run_font(r, self.font_name, self.font_size)
            self.truth["list_items"].append({"text": text, "label": None})

    def add_numbered_items(self, items):
        for idx, text in enumerate(items, start=1):
            p = self.doc.add_paragraph(style="List Number")
            r = p.add_run(text)
            set_run_font(r, self.font_name, self.font_size)
            self.truth["list_items"].append({"text": text, "label": f"{idx}."})

    def add_custom_multilevel_items(self, num_id, groups):
        """groups: list of {'text': str, 'subitems': [str, ...]}."""
        for idx, group in enumerate(groups, start=1):
            p = self.doc.add_paragraph()
            p_pr = p._p.get_or_add_pPr()
            p_pr.append(
                parse_xml(
                    f'<w:numPr xmlns:w="{W_NS}">'
                    f'<w:ilvl w:val="0"/>'
                    f'<w:numId w:val="{num_id}"/>'
                    f"</w:numPr>"
                )
            )
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(2)
            r = p.add_run(group["text"])
            set_run_font(r, self.font_name, self.font_size, bold=False)
            self.truth["list_items"].append({"text": group["text"], "label": f"{idx}."})

            for sub_idx, sub_text in enumerate(group.get("subitems", [])):
                sub_label = f"{chr(ord('a') + sub_idx)}."
                sp = self.doc.add_paragraph()
                sp_pr = sp._p.get_or_add_pPr()
                sp_pr.append(
                    parse_xml(
                        f'<w:numPr xmlns:w="{W_NS}">'
                        f'<w:ilvl w:val="1"/>'
                        f'<w:numId w:val="{num_id}"/>'
                        f"</w:numPr>"
                    )
                )
                sp.paragraph_format.space_before = Pt(1)
                sp.paragraph_format.space_after = Pt(2)
                sr = sp.add_run(sub_text)
                set_run_font(sr, self.font_name, self.font_size)
                self.truth["list_items"].append({"text": sub_text, "label": sub_label})

    def add_inline_picture(self, image_bytes, width_inches):
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(6)
        run = p.add_run()
        run.add_picture(image_bytes, width=Inches(width_inches))
        return p

    def _write_checkbox(self, paragraph, checked, kind, in_table):
        if kind == "glyph":
            glyph = CHECKED_GLYPH if checked else UNCHECKED_GLYPH
            r = paragraph.add_run(glyph)
            set_run_font(r, "MS Gothic", 11)
        elif kind == "content_control":
            sdt = make_checkbox_sdt(checked, self._sdt_counter, size_half_pts=22)
            self._sdt_counter += 1
            paragraph._p.append(sdt)
        else:
            raise ValueError(f"Unknown checkbox kind: {kind}")
        self.truth["checkboxes"].append(
            {"checked": bool(checked), "in_table": bool(in_table), "kind": kind}
        )

    def add_table(
        self,
        rows_spec,
        col_widths,
        header_rows=1,
        caption=None,
        merges=None,
        style="Table Grid",
        cell_font_size=9.5,
    ):
        merges = merges or []
        nrows = len(rows_spec)
        ncols = len(rows_spec[0])

        # Map merged secondary coordinates and top-left span dimensions
        covered = set()
        merge_spans = {}
        for r, c, rs, cs in merges:
            assert 0 <= r and r + rs <= nrows
            assert 0 <= c and c + cs <= ncols
            assert rs >= 1 and cs >= 1 and (rs > 1 or cs > 1)
            merge_spans[(r, c)] = (rs, cs)
            for rr in range(r, r + rs):
                for cc in range(c, c + cs):
                    if (rr, cc) != (r, c):
                        assert (rr, cc) not in covered
                        covered.add((rr, cc))

        if caption is not None:
            cp = self.doc.add_paragraph(style="Caption")
            cr = cp.add_run(caption)
            set_run_font(
                cr, self.font_name, 9.5, italic=True, color_rgb=(0x33, 0x4E, 0x68)
            )

        table = self.doc.add_table(rows=nrows, cols=ncols)
        table.style = style
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        set_table_widths(table, col_widths)

        # Apply merges before populating cell text
        for r, c, rs, cs in merges:
            table.cell(r, c).merge(table.cell(r + rs - 1, c + cs - 1))

        truth_cells = [[None for _ in range(ncols)] for _ in range(nrows)]

        for r in range(nrows):
            row_obj = table.rows[r]
            set_row_cant_split(row_obj)
            if r < header_rows:
                set_row_header(row_obj)

            for c in range(ncols):
                if (r, c) in covered:
                    truth_cells[r][c] = None
                    continue

                spec = rows_spec[r][c]
                if isinstance(spec, str):
                    spec = {"text": spec}
                elif spec is None:
                    spec = {"text": ""}

                cell = table.cell(r, c)
                _, cs = merge_spans.get((r, c), (1, 1))
                cell.width = Inches(sum(col_widths[c : c + cs]))

                is_header = r < header_rows
                fill = spec.get("fill")
                if fill is None and is_header:
                    fill = "D9E2EC"
                if fill is not None:
                    set_cell_shading(cell, fill)

                set_cell_margins(cell, top=65, bottom=65, left=100, right=100)
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

                bold = spec.get("bold", is_header)
                align = spec.get(
                    "align",
                    WD_ALIGN_PARAGRAPH.CENTER if is_header else WD_ALIGN_PARAGRAPH.LEFT,
                )
                checkbox = spec.get("checkbox")
                raw_text = spec.get("text", "")
                paragraphs_list = (
                    list(raw_text) if isinstance(raw_text, (list, tuple)) else [raw_text]
                )

                p0 = cell.paragraphs[0]
                p0.alignment = align
                p0.paragraph_format.space_before = Pt(0)
                p0.paragraph_format.space_after = Pt(0)
                p0.paragraph_format.line_spacing = 1.1

                recorded_parts = []
                if checkbox is not None:
                    self._write_checkbox(
                        p0,
                        checked=checkbox["checked"],
                        kind=checkbox["kind"],
                        in_table=True,
                    )
                    first_text = paragraphs_list[0] if paragraphs_list else ""
                    if first_text:
                        tr = p0.add_run(" " + first_text)
                        set_run_font(tr, self.font_name, cell_font_size, bold=bold)
                        recorded_parts.append(first_text)
                    for extra in paragraphs_list[1:]:
                        ep = cell.add_paragraph()
                        ep.alignment = align
                        ep.paragraph_format.space_before = Pt(2)
                        ep.paragraph_format.space_after = Pt(0)
                        ep.paragraph_format.line_spacing = 1.1
                        er = ep.add_run(extra)
                        set_run_font(er, self.font_name, cell_font_size, bold=bold)
                        recorded_parts.append(extra)
                else:
                    for idx_p, part in enumerate(paragraphs_list):
                        tp = p0 if idx_p == 0 else cell.add_paragraph()
                        tp.alignment = align
                        tp.paragraph_format.space_before = Pt(0 if idx_p == 0 else 2)
                        tp.paragraph_format.space_after = Pt(0)
                        tp.paragraph_format.line_spacing = 1.1
                        if part:
                            tr = tp.add_run(part)
                            set_run_font(tr, self.font_name, cell_font_size, bold=bold)
                        recorded_parts.append(part)

                cell_truth_text = " ".join(recorded_parts) if recorded_parts else ""
                truth_cells[r][c] = cell_truth_text

        self.truth["tables"].append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": [[r, c, rs, cs] for (r, c, rs, cs) in merges],
            }
        )

        # Small trailing spacing paragraph after tables to separate blocks cleanly
        spacer = self.doc.add_paragraph()
        spacer.paragraph_format.space_before = Pt(0)
        spacer.paragraph_format.space_after = Pt(4)
        return table

    def save(self, output_dir):
        stem = os.path.splitext(self.filename)[0]
        docx_path = os.path.join(output_dir, self.filename)
        truth_path = os.path.join(output_dir, f"{stem}.truth.json")
        self.doc.save(docx_path)
        with open(truth_path, "w", encoding="utf-8") as f:
            json.dump(self.truth, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------------------
# In-memory Pillow illustrations (strictly no letters or digits)
# ---------------------------------------------------------------------------


def draw_regional_bar_chart(values):
    """Draw a clean corporate bar chart in memory with zero text, letters, or digits."""
    width, height = 900, 380
    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)

    # Outer frame
    draw.rectangle([2, 2, width - 3, height - 3], outline=(210, 218, 226), width=2)

    left, top, right, bottom = 75, 40, width - 55, height - 55
    plot_w = right - left
    plot_h = bottom - top

    # Horizontal gridlines and Y-axis ticks
    grid_steps = 5
    for i in range(grid_steps + 1):
        y = bottom - int(round(plot_h * i / grid_steps))
        if i > 0:
            draw.line([(left, y), (right, y)], fill=(230, 236, 242), width=2)
        draw.line([(left - 8, y), (left, y)], fill=(90, 106, 122), width=2)

    # Axes
    draw.line([(left, top), (left, bottom)], fill=(70, 86, 102), width=3)
    draw.line([(left, bottom), (right, bottom)], fill=(70, 86, 102), width=3)

    # Bars
    colors = [
        (31, 78, 121),
        (46, 117, 182),
        (74, 144, 217),
        (112, 173, 71),
        (217, 119, 6),
    ]
    max_val = max(values) * 1.12
    n = len(values)
    slot_w = plot_w / n
    bar_w = int(slot_w * 0.52)

    for idx, val in enumerate(values):
        cx = left + int(round((idx + 0.5) * slot_w))
        x0 = cx - bar_w // 2
        x1 = cx + bar_w // 2
        bar_h = int(round((val / max_val) * plot_h))
        y0 = bottom - bar_h
        color = colors[idx % len(colors)]
        draw.rectangle([x0, y0, x1, bottom - 2], fill=color, outline=(40, 52, 66), width=2)
        # Subtle lighter highlight bar on left edge
        highlight = tuple(min(255, ch + 28) for ch in color)
        draw.rectangle([x0 + 2, y0 + 2, x0 + 10, bottom - 4], fill=highlight)
        # X-axis tick
        draw.line([(cx, bottom), (cx, bottom + 8)], fill=(90, 106, 122), width=2)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def draw_product_placeholder():
    """Draw a stylized industrial LED high-bay luminaire placeholder (no text/digits)."""
    width, height = 760, 400
    img = Image.new("RGB", (width, height), (244, 247, 250))
    draw = ImageDraw.Draw(img)

    # Subtle studio backdrop bands
    draw.rectangle([0, 295, width, height], fill=(230, 236, 242))
    draw.line([(0, 295), (width, 295)], fill=(208, 217, 226), width=2)
    draw.rectangle([2, 2, width - 3, height - 3], outline=(196, 206, 218), width=2)

    cx = width // 2

    # Floor shadow
    draw.ellipse([cx - 170, 322, cx + 170, 362], fill=(205, 214, 224))
    draw.ellipse([cx - 120, 330, cx + 120, 354], fill=(186, 197, 210))

    # Hanging eye-bolt ring
    draw.ellipse([cx - 22, 28, cx + 22, 72], outline=(62, 76, 89), width=7)
    draw.rectangle([cx - 14, 68, cx + 14, 92], fill=(82, 96, 109), outline=(45, 58, 70), width=2)

    # Upper power driver housing
    draw.rounded_rectangle(
        [cx - 72, 90, cx + 72, 166],
        radius=12,
        fill=(50, 63, 75),
        outline=(31, 41, 51),
        width=3,
    )
    # Driver cooling grooves
    for gx in range(cx - 52, cx + 56, 16):
        draw.line([(gx, 102), (gx, 154)], fill=(82, 96, 109), width=4)

    # Flared aluminum heat-sink housing
    draw.polygon(
        [
            (cx - 95, 166),
            (cx + 95, 166),
            (cx + 158, 222),
            (cx - 158, 222),
        ],
        fill=(72, 88, 104),
        outline=(31, 41, 51),
    )
    # Radial heat-sink fin accents
    for offset in (-110, -78, -46, -16, 16, 46, 78, 110):
        top_x = cx + int(offset * 0.62)
        bot_x = cx + offset
        draw.line([(top_x, 170), (bot_x, 218)], fill=(116, 134, 152), width=3)

    # Wide optical reflector rim
    draw.rounded_rectangle(
        [cx - 178, 218, cx + 178, 250],
        radius=10,
        fill=(40, 52, 64),
        outline=(24, 34, 44),
        width=3,
    )

    # Glowing diffuser lens underside
    draw.ellipse(
        [cx - 160, 240, cx + 160, 294],
        fill=(255, 246, 214),
        outline=(176, 186, 198),
        width=3,
    )
    draw.ellipse(
        [cx - 122, 248, cx + 122, 286],
        fill=(255, 251, 235),
        outline=(235, 224, 184),
        width=2,
    )
    draw.ellipse(
        [cx - 70, 256, cx + 70, 278],
        fill=(255, 255, 248),
    )

    # Side mounting bracket accents
    draw.rectangle([cx - 190, 224, cx - 176, 244], fill=(217, 119, 6))
    draw.rectangle([cx + 176, 224, cx + 190, 244], fill=(217, 119, 6))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


# ---------------------------------------------------------------------------
# 1. sales_report.docx (2-3 pages)
# ---------------------------------------------------------------------------


def build_sales_report(output_dir):
    b = DocBuilder("sales_report.docx", font_name="Calibri", font_size=10.5)

    # Core financial dataset (all totals computed programmatically)
    quarters = ["Q1", "Q2", "Q3", "Q4"]
    q_rev = [4120, 4480, 4650, 5150]
    q_cogs = [2472, 2643, 2744, 2987]
    q_gp = [r - c for r, c in zip(q_rev, q_cogs)]
    q_opex = [1180, 1210, 1245, 1315]
    q_opinc = [g - o for g, o in zip(q_gp, q_opex)]
    q_accts = [14, 18, 16, 22]

    tot_rev = sum(q_rev)
    tot_cogs = sum(q_cogs)
    tot_gp = sum(q_gp)
    tot_opex = sum(q_opex)
    tot_opinc = sum(q_opinc)
    tot_accts = sum(q_accts)

    regions = [
        {"name": "Northeast", "rev": 4600, "cogs": 2668, "accounts": 112},
        {"name": "Midwest", "rev": 3450, "cogs": 2070, "accounts": 89},
        {"name": "Southeast", "rev": 3120, "cogs": 1872, "accounts": 84},
        {"name": "Southwest", "rev": 2880, "cogs": 1728, "accounts": 71},
        {"name": "West", "rev": 4350, "cogs": 2508, "accounts": 104},
    ]
    assert sum(r["rev"] for r in regions) == tot_rev
    assert sum(r["cogs"] for r in regions) == tot_cogs
    reg_tot_accounts = sum(r["accounts"] for r in regions)
    full_gm_pct = (tot_gp / tot_rev) * 100.0
    full_om_pct = (tot_opinc / tot_rev) * 100.0

    b.add_title("FY 2025 Annual Commercial Sales Report")

    b.add_heading("Executive Summary", level=1)
    b.add_paragraph(
        f"Northwind Industrial Supply closed fiscal year 2025 with gross revenue of "
        f"${tot_rev:,} thousand and gross profit of ${tot_gp:,} thousand, representing a "
        f"consolidated gross margin of {full_gm_pct:.1f}%. Sequential revenue expanded in "
        f"every quarter, rising from ${q_rev[0]:,} thousand in Q1 to ${q_rev[3]:,} thousand "
        f"in Q4 as industrial automation orders accelerated across North American plants."
    )
    b.add_paragraph(
        f"Operating income reached ${tot_opinc:,} thousand ({full_om_pct:.1f}% operating margin) "
        f"after ${tot_opex:,} thousand in disciplined selling, distribution, and administrative "
        f"expenses. Commercial teams onboarded {tot_accts} new enterprise accounts during the "
        f"year, bringing total active accounts to {reg_tot_accounts} with a net revenue "
        f"retention rate of 108.4%."
    )

    b.add_heading("Quarterly KPI Summary", level=1)
    b.add_paragraph(
        "The table below summarizes quarterly financial performance and new enterprise account "
        "additions across the first and second halves of fiscal year 2025. All dollar values "
        "are stated in thousands of U.S. dollars."
    )

    def fmt_num(val):
        return f"{val:,}"

    kpi_rows = [
        [
            {"text": "Metric", "align": WD_ALIGN_PARAGRAPH.LEFT},
            {"text": "First Half (H1)", "align": WD_ALIGN_PARAGRAPH.CENTER},
            None,
            {"text": "Second Half (H2)", "align": WD_ALIGN_PARAGRAPH.CENTER},
            None,
            {"text": "Full Year", "align": WD_ALIGN_PARAGRAPH.CENTER},
        ],
        [
            None,
            {"text": quarters[0], "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": quarters[1], "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": quarters[2], "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": quarters[3], "align": WD_ALIGN_PARAGRAPH.RIGHT},
            None,
        ],
    ]
    kpi_metrics = [
        ("Gross Revenue ($K)", q_rev, tot_rev, False),
        ("Cost of Goods Sold ($K)", q_cogs, tot_cogs, False),
        ("Gross Profit ($K)", q_gp, tot_gp, True),
        ("Operating Expenses ($K)", q_opex, tot_opex, False),
        ("Operating Income ($K)", q_opinc, tot_opinc, True),
        ("New Enterprise Accounts", q_accts, tot_accts, False),
    ]
    for label, q_vals, total_val, highlight in kpi_metrics:
        fill = "F0F4F8" if highlight else None
        row = [{"text": label, "bold": highlight, "fill": fill, "align": WD_ALIGN_PARAGRAPH.LEFT}]
        for v in q_vals:
            row.append(
                {
                    "text": fmt_num(v),
                    "bold": highlight,
                    "fill": fill,
                    "align": WD_ALIGN_PARAGRAPH.RIGHT,
                }
            )
        row.append(
            {
                "text": fmt_num(total_val),
                "bold": True,
                "fill": fill,
                "align": WD_ALIGN_PARAGRAPH.RIGHT,
            }
        )
        kpi_rows.append(row)

    b.add_table(
        rows_spec=kpi_rows,
        col_widths=[2.0, 0.9, 0.9, 0.9, 0.9, 1.2],
        header_rows=2,
        caption=None,
        merges=[[0, 0, 2, 1], [0, 1, 1, 2], [0, 3, 1, 2], [0, 5, 2, 1]],
    )

    b.add_heading("Regional Performance Analysis", level=1)
    b.add_paragraph(
        "Sales remained well balanced across all five North American territories. The Northeast "
        "and West territories together generated 48.6% of total annual revenue, supported by "
        "multi-site capital equipment contracts in pharmaceuticals, semiconductor fabrication, "
        "and food processing facilities."
    )

    chart_buf = draw_regional_bar_chart([r["rev"] for r in regions])
    b.add_inline_picture(chart_buf, width_inches=5.6)
    b.add_paragraph(
        "The chart above illustrates relative FY 2025 gross revenue across the five operating "
        "territories from left to right: Northeast (dark navy), Midwest (medium blue), "
        "Southeast (light blue), Southwest (green), and West (amber).",
        space_before=0,
        space_after=8,
        italic=True,
    )

    b.add_heading("Territory Results Breakdown", level=2)
    reg_rows = [
        [
            {"text": "Region", "align": WD_ALIGN_PARAGRAPH.LEFT},
            {"text": "Revenue ($K)", "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": "COGS ($K)", "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": "Gross Profit ($K)", "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": "Gross Margin", "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": "Active Accounts", "align": WD_ALIGN_PARAGRAPH.RIGHT},
        ]
    ]
    for r in regions:
        gp = r["rev"] - r["cogs"]
        gm = (gp / r["rev"]) * 100.0
        reg_rows.append(
            [
                {"text": r["name"], "align": WD_ALIGN_PARAGRAPH.LEFT},
                {"text": fmt_num(r["rev"]), "align": WD_ALIGN_PARAGRAPH.RIGHT},
                {"text": fmt_num(r["cogs"]), "align": WD_ALIGN_PARAGRAPH.RIGHT},
                {"text": fmt_num(gp), "align": WD_ALIGN_PARAGRAPH.RIGHT},
                {"text": f"{gm:.1f}%", "align": WD_ALIGN_PARAGRAPH.RIGHT},
                {"text": fmt_num(r["accounts"]), "align": WD_ALIGN_PARAGRAPH.RIGHT},
            ]
        )
    reg_rows.append(
        [
            {"text": "Total", "bold": True, "fill": "F0F4F8", "align": WD_ALIGN_PARAGRAPH.LEFT},
            {"text": fmt_num(tot_rev), "bold": True, "fill": "F0F4F8", "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": fmt_num(tot_cogs), "bold": True, "fill": "F0F4F8", "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": fmt_num(tot_gp), "bold": True, "fill": "F0F4F8", "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": f"{full_gm_pct:.1f}%", "bold": True, "fill": "F0F4F8", "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": fmt_num(reg_tot_accounts), "bold": True, "fill": "F0F4F8", "align": WD_ALIGN_PARAGRAPH.RIGHT},
        ]
    )

    b.add_table(
        rows_spec=reg_rows,
        col_widths=[1.25, 1.15, 1.05, 1.25, 1.0, 1.1],
        header_rows=1,
        caption="Table 1: FY 2025 Regional Revenue, Gross Profit, and Active Accounts by Territory",
    )

    b.add_heading("Channel and Margin Drivers", level=2)
    b.add_paragraph(
        "Gross margin expansion in the second half of the year stemmed from two operational "
        "shifts: direct sales of proprietary sensor assemblies grew to 34% of total revenue, "
        "and freight consolidation across the Chicago and Reno distribution hubs reduced "
        "inbound logistics cost by 110 basis points."
    )
    b.add_paragraph(
        "Regional discounting remained tightly governed under the revised approval matrix "
        "introduced in February 2025. Average realized price on recurring maintenance kits "
        "rose 3.2% year over year without elevating customer churn."
    )

    b.add_heading("Management Commentary", level=1)
    b.add_paragraph(
        "Commercial leadership identified six primary execution themes shaping full-year results:"
    )
    b.add_bullet_items(
        [
            "Second-half revenue of $9,800 thousand exceeded first-half revenue of $8,600 thousand by 14.0% following completion of the western warehouse expansion.",
            "Enterprise contract length averaged 28 months in FY 2025, up from 21 months in FY 2024, improving backlog visibility entering Q1 2026.",
            "West territory delivered the highest gross margin at 42.3% due to strong adoption of bundled preventive maintenance subscriptions.",
            "Midwest and Southeast sales teams added 31 mid-market manufacturing accounts after launching localized technical workshops.",
            "Inventory turns improved from 5.4x to 6.1x through automated reorder thresholds for high-velocity pneumatic and electrical components.",
            "Customer on-time-in-full delivery averaged 97.6% across all four quarters, surpassing the annual service target of 96.0%.",
        ]
    )

    b.add_heading("FY 2026 Strategic Priorities", level=1)
    b.add_paragraph(
        "For fiscal year 2026, management plans to expand field application engineering headcount "
        "in the Southwest and Southeast territories to capture growing industrial construction "
        "demand. Capital allocation will prioritize automated pick-to-light shelving and "
        "self-service EDI ordering portals for top-tier enterprise buyers."
    )
    b.add_paragraph(
        "Based on confirmed Q1 backlog and scheduled contract renewals, leadership targets "
        "10% to 12% top-line revenue growth in FY 2026 while maintaining consolidated gross "
        "margin above 41.0% and holding operating expense growth below 7.0%."
    )

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 2. maintenance_checklist.docx (2 pages)
# ---------------------------------------------------------------------------


def build_maintenance_checklist(output_dir):
    b = DocBuilder("maintenance_checklist.docx", font_name="Arial", font_size=10.0)

    b.add_title("Preventive Maintenance Inspection Checklist")

    b.add_heading("Equipment Identification", level=1)
    equipment_details = [
        ("Asset ID", "CMP-402-B"),
        ("Equipment Description", "Variable Speed Rotary Screw Air Compressor"),
        ("Manufacturer / Model", "Atlas Industrial Systems / GA-75 VSD+"),
        ("Serial Number", "AIS-2021-088419"),
        ("Facility Location", "Plant 2, Utility Bay West"),
        ("Inspection Interval", "Quarterly (2,000 Operating Hours)"),
        ("Inspection Date", "October 14, 2025"),
        ("Lead Technician", "Marcus Reynolds, Senior Maintenance Engineer"),
    ]
    for label, value in equipment_details:
        b.add_label_value_line(label, value)

    b.add_heading("Inspection Checklist", level=1)
    b.add_paragraph(
        "Complete each inspection step with power isolated where required by Lockout/Tagout "
        "Procedure LOTO-14. Select exactly one status box per inspection item and document "
        "any corrective actions in the Technician Notes section below."
    )

    # (item_text, status_index: 0=OK, 1=Needs repair, 2=N/A, checkbox_kind)
    checklist_items = [
        ("Inspect primary air intake filter housing and differential pressure gauge", 1, "glyph"),
        ("Verify compressor lubricant level and inspect sight glass for emulsification", 0, "content_control"),
        ("Check air-oil separator differential pressure under full load", 0, "glyph"),
        ("Inspect cooling fan blades, shroud fasteners, and aftercooler fin cleanliness", 0, "content_control"),
        ("Test automatic zero-loss condensate drain valve cycle and discharge line", 1, "glyph"),
        ("Verify main drive motor bearing temperature and acoustic vibration signature", 0, "content_control"),
        ("Inspect flexible coupling alignment and elastomer insert wear", 0, "glyph"),
        ("Test emergency stop pushbutton and verify immediate control relay drop-out", 0, "content_control"),
        ("Review electronic controller alarm history and confirm sensor calibration", 0, "glyph"),
        ("Inspect high-pressure safety relief valve tag date and manual lift lever", 0, "content_control"),
        ("Verify auxiliary water-cooled heat exchanger flow rate (water-cooled units only)", 2, "glyph"),
        ("Check remote telemetry cellular antenna signal strength (outdoor enclosures only)", 2, "content_control"),
    ]

    chk_rows = [
        [
            {"text": "Item", "align": WD_ALIGN_PARAGRAPH.LEFT},
            {"text": "OK", "align": WD_ALIGN_PARAGRAPH.CENTER},
            {"text": "Needs repair", "align": WD_ALIGN_PARAGRAPH.CENTER},
            {"text": "N/A", "align": WD_ALIGN_PARAGRAPH.CENTER},
        ]
    ]
    for idx, (item_text, checked_col, kind) in enumerate(checklist_items):
        fill = "F8FAFC" if idx % 2 == 1 else None
        row = [{"text": item_text, "fill": fill, "align": WD_ALIGN_PARAGRAPH.LEFT}]
        for status_idx in range(3):
            row.append(
                {
                    "text": "",
                    "fill": fill,
                    "align": WD_ALIGN_PARAGRAPH.CENTER,
                    "checkbox": {"checked": status_idx == checked_col, "kind": kind},
                }
            )
        chk_rows.append(row)

    b.add_table(
        rows_spec=chk_rows,
        col_widths=[4.1, 0.85, 1.05, 0.8],
        header_rows=1,
        caption=None,
        cell_font_size=9.5,
    )

    b.add_heading("Technician Notes", level=1)
    b.add_paragraph(
        "Item 1 (Air Intake Filter): Differential pressure gauge read 11.4 inches H2O under "
        "normal load, exceeding the 10.0-inch replacement threshold. Filter cartridge showed "
        "heavy particulate accumulation from nearby pallet-wrapping operations. Replacement "
        "element part number AF-7520 has been requisitioned from central stores under Work "
        "Order WO-2025-1942 for installation during the Friday evening shift changeover."
    )
    b.add_paragraph(
        "Item 5 (Condensate Drain Valve): The automatic zero-loss drain valve cycled slowly "
        "during manual test actuation and exhibited minor weeping around the diaphragm seat. "
        "The manual bypass drain was opened to clear accumulated moisture from the receiver "
        "vessel. Rebuild kit CDV-310 is scheduled for replacement alongside the intake filter "
        "service; unit remains safe for supervised operation in the interim."
    )
    b.add_paragraph(
        "General Condition: Motor winding temperatures stabilized at 68 C at 85% load, oil "
        "clarity was normal with no metallic debris on the magnetic drain plug, and cabinet "
        "vibration readings stayed below 2.1 mm/s RMS. Items 11 and 12 are not applicable "
        "because CMP-402-B is an air-cooled indoor unit connected via plant Ethernet."
    )

    b.add_heading("Verification and Sign-Off", level=1)
    b.add_paragraph(
        "Signatures below confirm that all inspection points were evaluated in accordance "
        "with facility maintenance standards and that open repair items have been logged "
        "in the computerized maintenance management system."
    )

    signoff_rows = [
        [
            {"text": "Lead Technician Signature", "bold": True, "fill": "F0F4F8"},
            {"text": "____"},
        ],
        [
            {"text": "Technician Date Signed", "bold": True, "fill": "F0F4F8"},
            {"text": "____"},
        ],
        [
            {"text": "Maintenance Supervisor Signature", "bold": True, "fill": "F0F4F8"},
            {"text": "____"},
        ],
        [
            {"text": "Supervisor Approval Date", "bold": True, "fill": "F0F4F8"},
            {"text": "____"},
        ],
    ]
    b.add_table(
        rows_spec=signoff_rows,
        col_widths=[2.6, 4.2],
        header_rows=0,
        caption=None,
        cell_font_size=10.0,
    )

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 3. meeting_agenda.docx (1-2 pages)
# ---------------------------------------------------------------------------


def build_meeting_agenda(output_dir):
    b = DocBuilder("meeting_agenda.docx", font_name="Cambria", font_size=10.5)

    b.add_title("Q4 Product Launch Readiness Review Agenda")

    meeting_details = [
        ("Date", "November 6, 2025"),
        ("Time", "10:00 AM - 11:30 AM EST (90 minutes)"),
        ("Location", "Conference Room 4B / Enterprise Video Bridge"),
        ("Meeting Chair", "Elena Vance, VP of Product Management"),
        ("Recorder", "David Chen, Senior Program Manager"),
    ]
    for label, value in meeting_details:
        b.add_label_value_line(label, value)

    b.add_heading("Schedule Overview", level=1)
    agenda_schedule = [
        ("10:00 - 10:10", "Opening Remarks and Release Scope Confirmation", "Elena Vance"),
        ("10:10 - 10:30", "Engineering Verification and Firmware Sign-Off", "Priya Nair"),
        ("10:30 - 10:50", "Manufacturing Yield and Initial Stock Allocation", "Thomas Lindqvist"),
        ("10:50 - 11:05", "Regulatory Certifications and Labeling Audit", "Claire Beaumont"),
        ("11:05 - 11:20", "Commercial Launch Plan and Partner Enablement", "Jordan Brooks"),
        ("11:20 - 11:30", "Go/No-Go Risk Review and Action Items", "Elena Vance"),
    ]
    agenda_rows = [
        [
            {"text": "Time", "align": WD_ALIGN_PARAGRAPH.LEFT},
            {"text": "Item", "align": WD_ALIGN_PARAGRAPH.LEFT},
            {"text": "Presenter", "align": WD_ALIGN_PARAGRAPH.LEFT},
        ]
    ]
    for idx, (t_str, item_str, pres_str) in enumerate(agenda_schedule):
        fill = "F8FAFC" if idx % 2 == 1 else None
        agenda_rows.append(
            [
                {"text": t_str, "fill": fill},
                {"text": item_str, "fill": fill},
                {"text": pres_str, "fill": fill},
            ]
        )

    b.add_table(
        rows_spec=agenda_rows,
        col_widths=[1.25, 3.65, 1.9],
        header_rows=1,
        caption=None,
        cell_font_size=9.5,
    )

    b.add_heading("Detailed Agenda Items", level=1)
    custom_num_id = add_custom_multilevel_numbering(b.doc)
    detailed_items = [
        {
            "text": "Engineering Verification and Quality Gate Review",
            "subitems": [
                "Confirm closure of all severity-1 and severity-2 firmware defects from Beta Cycle 3.",
                "Review thermal soak and 72-hour continuous load endurance test reports.",
                "Approve final production firmware checksum for factory flashing.",
            ],
        },
        {
            "text": "Supply Chain Readiness and Launch Inventory",
            "subitems": [
                "Review pilot production yield rate (target 98.5%) from the Guadalajara assembly line.",
                "Confirm allocation of the first 2,500 finished units across regional distribution centers.",
                "Verify contingency lead times for power management integrated circuits.",
            ],
        },
        {
            "text": "Compliance, Documentation, and Packaging Sign-Off",
            "subitems": [
                "Confirm receipt of final FCC, UL, and CE test certificates.",
                "Approve multilingual quick-start guide and carton barcode specifications.",
            ],
        },
        {
            "text": "Go-to-Market Execution and Customer Support Readiness",
            "subitems": [
                "Finalize November 18 press briefing materials and distributor price sheets.",
                "Verify Tier-2 technical support training completion and spare-parts staging.",
            ],
        },
    ]
    b.add_custom_multilevel_items(custom_num_id, detailed_items)

    b.add_heading("Invited Attendees", level=1)
    attendees = [
        "Elena Vance - VP of Product Management (Chair)",
        "Priya Nair - Director of Embedded Engineering",
        "Thomas Lindqvist - Head of Global Manufacturing Operations",
        "Claire Beaumont - Regulatory Compliance Manager",
        "Jordan Brooks - Commercial Marketing Director",
        "Samuel Okafor - Technical Support Lead",
        "David Chen - Senior Program Manager (Recorder)",
    ]
    b.add_bullet_items(attendees)

    b.add_paragraph(
        "Please upload all readiness scorecards and open risk logs to the shared launch "
        "workspace no later than 5:00 PM EST on November 5, 2025 so that the review can "
        "focus strictly on unresolved blockers and final release authorization.",
        space_before=8,
        space_after=4,
    )

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 4. supplier_onboarding.docx (2-3 pages)
# ---------------------------------------------------------------------------


def build_supplier_onboarding(output_dir):
    b = DocBuilder("supplier_onboarding.docx", font_name="Times New Roman", font_size=10.5)

    b.add_title("New Supplier Onboarding and Compliance Form")
    b.add_paragraph(
        "All prospective vendors must complete this onboarding packet prior to receiving a "
        "purchase order from Cascade Precision Manufacturing Inc. Completed forms and "
        "supporting certificates are reviewed by Procurement and Supplier Risk Management "
        "within five business days of submission."
    )

    b.add_heading("Company Details", level=1)
    company_fields = [
        ("Legal Business Name", "Meridian Precision Components LLC"),
        ("Trade Name / DBA", "Meridian Components"),
        ("Federal Tax ID (EIN)", "84-2917463"),
        ("DUNS Number", "09-482-7714"),
        ("Street Address", "1450 Industrial Parkway, Suite 210"),
        ("City, State, Postal Code", "Columbus, OH 43228"),
        ("Primary Account Contact", "Robert K. Holloway, Chief Operating Officer"),
        ("Contact Email Address", "r.holloway@meridiancomponents.example"),
        ("Telephone Number", "+1 (614) 555-0184"),
        ("Remittance Terms / Currency", "Net 45 Days / USD (ACH Electronic Transfer)"),
    ]
    company_rows = [
        [
            {"text": label, "bold": True, "fill": "F0F4F8"},
            {"text": val},
        ]
        for label, val in company_fields
    ]
    b.add_table(
        rows_spec=company_rows,
        col_widths=[2.3, 4.5],
        header_rows=0,
        caption=None,
        cell_font_size=10.0,
    )

    b.add_heading("Business Type Classification", level=1)
    b.add_paragraph(
        "Indicate the supplier's legal entity classification for federal tax reporting "
        "and master vendor setup (select one):"
    )

    entity_types = [
        ("Sole Proprietorship / Single-Member Individual", "IRS Form 1040 Schedule C", False),
        ("General or Limited Partnership", "IRS Form 1065", False),
        ("C Corporation", "IRS Form 1120", False),
        ("S Corporation", "IRS Form 1120-S", False),
        ("Limited Liability Company (Multi-Member LLC)", "IRS Form 1065 / Form W-9", True),
        ("Tax-Exempt / Non-Profit Organization", "IRS Form 990", False),
    ]
    entity_rows = [
        [
            {"text": "Select", "align": WD_ALIGN_PARAGRAPH.CENTER},
            {"text": "Business Entity Type", "align": WD_ALIGN_PARAGRAPH.LEFT},
            {"text": "Primary Federal Tax Form", "align": WD_ALIGN_PARAGRAPH.LEFT},
        ]
    ]
    for idx, (etype, tax_form, is_checked) in enumerate(entity_types):
        fill = "F8FAFC" if idx % 2 == 1 else None
        entity_rows.append(
            [
                {
                    "text": "",
                    "fill": fill,
                    "align": WD_ALIGN_PARAGRAPH.CENTER,
                    "checkbox": {"checked": is_checked, "kind": "glyph"},
                },
                {"text": etype, "fill": fill},
                {"text": tax_form, "fill": fill},
            ]
        )
    b.add_table(
        rows_spec=entity_rows,
        col_widths=[0.8, 3.3, 2.7],
        header_rows=1,
        caption=None,
        cell_font_size=9.5,
    )

    b.add_heading("Compliance and Risk Questionnaire", level=1)
    b.add_paragraph(
        "Answer every compliance question below by selecting either Yes or No. Exactly one "
        "response must be marked for each row."
    )

    compliance_questions = [
        ("Does the company maintain active ISO 9001:2015 or AS9100D quality management certification?", True),
        ("Does the company carry commercial general liability insurance of at least $2,000,000 per occurrence?", True),
        ("Has the company implemented a written anti-bribery and anti-corruption compliance policy?", True),
        ("Do supplied components require conflict minerals (3TG) country-of-origin reporting?", False),
        ("Are customer drawings and ERP transmissions protected under documented cybersecurity controls?", True),
        ("Is the company or any principal officer currently listed on any federal debarment or sanctions list?", False),
        ("Will the company flow down buyer quality and confidentiality terms to approved tier-2 subcontractors?", True),
        ("Has the primary manufacturing facility passed an environmental safety inspection within the past 24 months?", True),
    ]
    comp_rows = [
        [
            {"text": "Question", "align": WD_ALIGN_PARAGRAPH.LEFT},
            {"text": "Yes", "align": WD_ALIGN_PARAGRAPH.CENTER},
            {"text": "No", "align": WD_ALIGN_PARAGRAPH.CENTER},
        ]
    ]
    for idx, (q_text, is_yes) in enumerate(compliance_questions):
        fill = "F8FAFC" if idx % 2 == 1 else None
        comp_rows.append(
            [
                {"text": q_text, "fill": fill},
                {
                    "text": "",
                    "fill": fill,
                    "align": WD_ALIGN_PARAGRAPH.CENTER,
                    "checkbox": {"checked": is_yes, "kind": "content_control"},
                },
                {
                    "text": "",
                    "fill": fill,
                    "align": WD_ALIGN_PARAGRAPH.CENTER,
                    "checkbox": {"checked": not is_yes, "kind": "content_control"},
                },
            ]
        )
    b.add_table(
        rows_spec=comp_rows,
        col_widths=[5.2, 0.8, 0.8],
        header_rows=1,
        caption=None,
        cell_font_size=9.5,
    )

    b.add_heading("Required Supporting Documents", level=1)
    b.add_paragraph(
        "Attach current copies of the following six documents when returning this form:"
    )
    b.add_numbered_items(
        [
            "Signed and dated IRS Form W-9 (or applicable IRS Form W-8BEN-E for non-U.S. entities).",
            "Certificate of Insurance naming Cascade Precision Manufacturing Inc. as certificate holder.",
            "Bank-issued ACH verification letter or voided company check matching the legal entity name.",
            "Current ISO 9001:2015 quality management system certificate and scope addendum.",
            "Countersigned Mutual Non-Disclosure Agreement (Form NDA-2025).",
            "Three commercial trade references or most recent reviewed annual financial statement.",
        ]
    )

    b.add_heading("Supplier Declaration and Authorization", level=1)
    b.add_paragraph(
        "I hereby certify that the information provided in this onboarding form and all "
        "attached documentation is accurate, complete, and current as of the date signed "
        "below. The supplier agrees to notify Cascade Precision Manufacturing Inc. in "
        "writing within fifteen business days of any material change to its legal ownership, "
        "banking instructions, insurance coverage, or regulatory compliance status, and "
        "authorizes the buyer to verify trade references and compliance records."
    )

    sig_rows = [
        [
            {"text": "Authorized Officer: Robert K. Holloway", "fill": "F8FAFC"},
            {"text": "Title: Chief Operating Officer", "fill": "F8FAFC"},
        ],
        [
            {"text": "Signature: ____"},
            {"text": "Date: ____"},
        ],
        [
            {"text": "Procurement Reviewer: Hannah Park", "fill": "F8FAFC"},
            {"text": "Title: Supplier Risk Manager", "fill": "F8FAFC"},
        ],
        [
            {"text": "Signature: ____"},
            {"text": "Date: ____"},
        ],
    ]
    b.add_table(
        rows_spec=sig_rows,
        col_widths=[3.4, 3.4],
        header_rows=0,
        caption=None,
        cell_font_size=10.0,
    )

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 5. product_catalog.docx (1-2 pages)
# ---------------------------------------------------------------------------


def build_product_catalog(output_dir):
    b = DocBuilder("product_catalog.docx", font_name="Calibri", font_size=10.5)

    b.add_title("Commercial LED Lighting & Controls Catalog")

    b.add_paragraph_with_superscripts(
        [
            (
                "LuminaGrid Industrial introduces its 2026 commercial lighting and networked "
                "controls portfolio engineered for warehouses, manufacturing bays, and "
                "logistics campuses. Every luminaire in this catalog is UL-listed, DLC "
                "Premium qualified, and backed by a five-year limited commercial warranty",
                False,
            ),
            ("1", True),
            (
                ". Standard wholesale unit prices are listed below; tiered volume discounts "
                "apply automatically to single-SKU project orders exceeding 50 units",
                False,
            ),
            ("2", True),
            (".", False),
        ],
        space_before=0,
        space_after=6,
    )

    photo_buf = draw_product_placeholder()
    b.add_inline_picture(photo_buf, width_inches=4.0)

    b.add_heading("Product Lineup and Pricing", level=1)

    catalog_groups = [
        (
            "Indoor LED Luminaires",
            [
                ("LG-HB150", "Apex High-Bay 150W", "22,500 lm, 5000K, IP65 die-cast aluminum housing, 0-10V dimming", "$148.00", "420"),
                ("LG-HB240", "Apex High-Bay 240W", "36,000 lm, 5000K, narrow aisle optics, 120-277V universal driver", "$212.00", "285"),
                ("LG-LN080", "Linear Vapor-Tight 8ft", "10,400 lm, 4000K, polycarbonate frosted lens, stainless clips", "$96.00", "510"),
                ("LG-TP040", "Backlit Troffer 2x4", "5,200 lm, field-selectable 3500K/4000K/5000K, low-glare diffuser", "$64.00", "740"),
            ],
        ),
        (
            "Outdoor and Area Fixtures",
            [
                ("LG-FL100", "SitePro Floodlight 100W", "14,200 lm, 5000K, slip-fitter mount, 10kV surge protection", "$134.00", "310"),
                ("LG-WP060", "Full-Cutoff Wall Pack 60W", "8,100 lm, 4000K, dark-sky compliant housing, integrated photocell", "$108.00", "390"),
                ("LG-PK200", "Parking Area Luminaire 200W", "28,800 lm, Type III distribution, bronze powder-coat finish", "$265.00", "165"),
            ],
        ),
        (
            "Lighting Controls and Sensors",
            [
                ("LG-MS010", "Microwave Occupancy Sensor", "High-bay screw-in sensor, 40 ft mounting height, IP65 rated", "$42.00", "640"),
                ("LG-GW200", "Bluetooth Mesh Gateway", "Bridges up to 250 luminaire nodes to BACnet/IP building systems", "$315.00", "95"),
                ("LG-WD005", "Wireless Wall Dimmer Switch", "5-scene battery-free kinetic switch with matte white faceplate", "$58.00", "480"),
            ],
        ),
    ]

    prod_rows = [
        [
            {"text": "SKU", "align": WD_ALIGN_PARAGRAPH.LEFT},
            {"text": "Product", "align": WD_ALIGN_PARAGRAPH.LEFT},
            {"text": "Description", "align": WD_ALIGN_PARAGRAPH.LEFT},
            {"text": "Unit price", "align": WD_ALIGN_PARAGRAPH.RIGHT},
            {"text": "Stock", "align": WD_ALIGN_PARAGRAPH.RIGHT},
        ]
    ]
    merges = []

    for group_name, products in catalog_groups:
        cat_row_idx = len(prod_rows)
        prod_rows.append(
            [
                {
                    "text": group_name,
                    "bold": True,
                    "fill": "E6EEF6",
                    "align": WD_ALIGN_PARAGRAPH.LEFT,
                },
                None,
                None,
                None,
                None,
            ]
        )
        merges.append([cat_row_idx, 0, 1, 5])
        for sku, name, desc, price, stock in products:
            prod_rows.append(
                [
                    {"text": sku, "align": WD_ALIGN_PARAGRAPH.LEFT},
                    {"text": name, "bold": True, "align": WD_ALIGN_PARAGRAPH.LEFT},
                    {"text": desc, "align": WD_ALIGN_PARAGRAPH.LEFT},
                    {"text": price, "align": WD_ALIGN_PARAGRAPH.RIGHT},
                    {"text": stock, "align": WD_ALIGN_PARAGRAPH.RIGHT},
                ]
            )

    b.add_table(
        rows_spec=prod_rows,
        col_widths=[0.95, 1.55, 2.55, 0.95, 0.8],
        header_rows=1,
        caption=None,
        merges=merges,
        cell_font_size=9.0,
    )

    b.add_paragraph_with_superscripts(
        [
            (
                "All listed inventory counts reflect available stock at the Louisville central "
                "distribution center as of January 5, 2026 and ship within two business days "
                "for standard voltage configurations",
                False,
            ),
            ("3", True),
            (
                ". For photometric IES files or custom 480V step-down transformer options, "
                "contact the commercial applications desk.",
                False,
            ),
        ],
        space_before=2,
        space_after=6,
    )

    b.add_heading("Notes", level=1)
    b.add_numbered_items(
        [
            "Five-year limited commercial warranty covers LED arrays, constant-current drivers, and structural housings under continuous operation up to 12 hours per day.",
            "Volume pricing provides a 6% discount for 51 to 150 units and an 11% discount for orders above 150 units of the same SKU.",
            "Stock levels exclude custom emergency battery backup kits and factory-installed cord-and-plug whips, which carry a standard 10-business-day assembly lead time.",
        ]
    )

    b.save(output_dir)


def main():
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_bench_d.py OUTPUT_DIR\n")
        sys.exit(1)

    output_dir = sys.argv[1]
    os.makedirs(output_dir, exist_ok=True)

    build_sales_report(output_dir)
    build_maintenance_checklist(output_dir)
    build_meeting_agenda(output_dir)
    build_supplier_onboarding(output_dir)
    build_product_catalog(output_dir)


if __name__ == "__main__":
    main()