# Test-document generator written by Google Gemini (Gemini app, Neon model, high thinking) on request for this
# benchmark (prompt: write the .docx files and their ground truth from the same data); reviewed before use (imports:
# python-docx, Pillow, json, standard library; it only writes <name>.docx and <name>.truth.json into OUTPUT_DIR).
# Documents: medical_intake policy_excerpt project_status shipping_manifest travel_itinerary 
# Kept unchanged so the documents can be regenerated.
#!/usr/bin/env python3
"""Generate benchmark .docx files and matching ground-truth .truth.json files."""

import json
import os
import sys
from decimal import Decimal
from xml.sax.saxutils import escape as xml_escape

import docx
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"

COLOR_NAVY = RGBColor(0x1B, 0x36, 0x5D)
COLOR_SLATE = RGBColor(0x44, 0x54, 0x6A)
COLOR_DARK = RGBColor(0x22, 0x22, 0x22)
COLOR_MUTED = RGBColor(0x59, 0x59, 0x59)

STATUS_STYLES = {
    "Green": {"fill": "C6EFCE", "color": RGBColor(0x00, 0x61, 0x00)},
    "Amber": {"fill": "FFEB9C", "color": RGBColor(0x9C, 0x65, 0x00)},
    "Red": {"fill": "FFC7CE", "color": RGBColor(0x9C, 0x00, 0x06)},
}


def set_section_page_layout(
    section,
    width_in: float = 8.5,
    height_in: float = 11.0,
    margin_top_in: float = 0.75,
    margin_bottom_in: float = 0.75,
    margin_left_in: float = 0.75,
    margin_right_in: float = 0.75,
) -> None:
    section.orientation = WD_ORIENT.PORTRAIT
    section.page_width = Inches(width_in)
    section.page_height = Inches(height_in)
    section.top_margin = Inches(margin_top_in)
    section.bottom_margin = Inches(margin_bottom_in)
    section.left_margin = Inches(margin_left_in)
    section.right_margin = Inches(margin_right_in)


def set_section_columns(section, num_cols: int, space_twips: int = 720) -> None:
    sect_pr = section._sectPr
    cols = sect_pr.find(qn("w:cols"))
    if cols is None:
        cols = parse_xml(
            f'<w:cols xmlns:w="{W_NS}" w:num="{num_cols}" w:space="{space_twips}"/>'
        )
        doc_grid = sect_pr.find(qn("w:docGrid"))
        if doc_grid is not None:
            doc_grid.addprevious(cols)
        else:
            sect_pr.append(cols)
    else:
        cols.set(qn("w:num"), str(num_cols))
        cols.set(qn("w:space"), str(space_twips))


def configure_base_styles(doc: docx.Document, font_name: str, body_pt: float = 10.0) -> None:
    normal = doc.styles["Normal"]
    normal.font.name = font_name
    normal.font.size = Pt(body_pt)
    normal.font.color.rgb = COLOR_DARK
    normal.paragraph_format.space_before = Pt(0)
    normal.paragraph_format.space_after = Pt(4)
    normal.paragraph_format.line_spacing = 1.12

    title = doc.styles["Title"]
    title.font.name = font_name
    title.font.size = Pt(17)
    title.font.bold = True
    title.font.color.rgb = COLOR_NAVY
    title.paragraph_format.space_before = Pt(0)
    title.paragraph_format.space_after = Pt(6)

    h1 = doc.styles["Heading 1"]
    h1.font.name = font_name
    h1.font.size = Pt(12.5)
    h1.font.bold = True
    h1.font.color.rgb = COLOR_NAVY
    h1.paragraph_format.space_before = Pt(10)
    h1.paragraph_format.space_after = Pt(4)
    h1.paragraph_format.keep_with_next = True

    h2 = doc.styles["Heading 2"]
    h2.font.name = font_name
    h2.font.size = Pt(10.5)
    h2.font.bold = True
    h2.font.color.rgb = COLOR_SLATE
    h2.paragraph_format.space_before = Pt(7)
    h2.paragraph_format.space_after = Pt(2)
    h2.paragraph_format.keep_with_next = True

    for list_style_name in ("List Bullet", "List Number"):
        st = doc.styles[list_style_name]
        st.font.name = font_name
        st.font.size = Pt(body_pt)
        st.font.color.rgb = COLOR_DARK
        st.paragraph_format.space_before = Pt(0)
        st.paragraph_format.space_after = Pt(2)
        st.paragraph_format.line_spacing = 1.1


def ensure_caption_style(doc: docx.Document, font_name: str) -> None:
    existing = {s.name for s in doc.styles}
    if "Caption" not in existing:
        st = doc.styles.add_style("Caption", WD_STYLE_TYPE.PARAGRAPH)
        st.base_style = doc.styles["Normal"]
    else:
        st = doc.styles["Caption"]
    st.font.name = font_name
    st.font.size = Pt(9.5)
    st.font.italic = True
    st.font.bold = False
    st.font.color.rgb = COLOR_SLATE
    st.paragraph_format.space_before = Pt(6)
    st.paragraph_format.space_after = Pt(3)
    st.paragraph_format.keep_with_next = True


def set_cell_shading(cell, fill_hex: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for existing in tc_pr.findall(qn("w:shd")):
        tc_pr.remove(existing)
    shd = parse_xml(
        f'<w:shd xmlns:w="{W_NS}" w:val="clear" w:color="auto" w:fill="{fill_hex}"/>'
    )
    for after_tag in ("w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign"):
        anchor = tc_pr.find(qn(after_tag))
        if anchor is not None:
            anchor.addprevious(shd)
            return
    tc_pr.append(shd)


def set_cell_margins(cell, top_twips: int = 55, bottom_twips: int = 55, left_twips: int = 90, right_twips: int = 90) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    for existing in tc_pr.findall(qn("w:tcMar")):
        tc_pr.remove(existing)
    tc_mar = parse_xml(
        f'<w:tcMar xmlns:w="{W_NS}">'
        f'<w:top w:w="{top_twips}" w:type="dxa"/>'
        f'<w:left w:w="{left_twips}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom_twips}" w:type="dxa"/>'
        f'<w:right w:w="{right_twips}" w:type="dxa"/>'
        f"</w:tcMar>"
    )
    for after_tag in ("w:textDirection", "w:tcFitText", "w:vAlign"):
        anchor = tc_pr.find(qn(after_tag))
        if anchor is not None:
            anchor.addprevious(tc_mar)
            return
    tc_pr.append(tc_mar)


def set_cell_width_twips(cell, width_twips: int) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_w = tc_pr.find(qn("w:tcW"))
    if tc_w is None:
        tc_w = OxmlElement("w:tcW")
        tc_pr.insert(0, tc_w)
    tc_w.set(qn("w:w"), str(width_twips))
    tc_w.set(qn("w:type"), "dxa")


def set_table_borders(table, borderless: bool = False, color_hex: str = "BFBFBF", sz: int = 4) -> None:
    tbl_pr = table._tbl.tblPr
    for existing in tbl_pr.findall(qn("w:tblBorders")):
        tbl_pr.remove(existing)
    if borderless:
        borders_xml = (
            f'<w:tblBorders xmlns:w="{W_NS}">'
            '<w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '<w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '<w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '<w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '<w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            '<w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
            "</w:tblBorders>"
        )
    else:
        borders_xml = (
            f'<w:tblBorders xmlns:w="{W_NS}">'
            f'<w:top w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
            f'<w:left w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
            f'<w:bottom w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
            f'<w:right w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
            f'<w:insideH w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
            f'<w:insideV w:val="single" w:sz="{sz}" w:space="0" w:color="{color_hex}"/>'
            "</w:tblBorders>"
        )
    tbl_borders = parse_xml(borders_xml)
    for after_tag in ("w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook"):
        anchor = tbl_pr.find(qn(after_tag))
        if anchor is not None:
            anchor.addprevious(tbl_borders)
            return
    tbl_pr.append(tbl_borders)


def set_row_repeat_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:tblHeader")) is None:
        tr_pr.append(parse_xml(f'<w:tblHeader xmlns:w="{W_NS}"/>'))


def set_row_cant_split(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    if tr_pr.find(qn("w:cantSplit")) is None:
        tr_pr.append(parse_xml(f'<w:cantSplit xmlns:w="{W_NS}"/>'))


def add_paragraph_bottom_border(paragraph, color_hex: str = "B4C6E7", sz: int = 6) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = parse_xml(
        f'<w:pBdr xmlns:w="{W_NS}">'
        f'<w:bottom w:val="single" w:sz="{sz}" w:space="4" w:color="{color_hex}"/>'
        "</w:pBdr>"
    )
    p_pr.append(p_bdr)


def add_complex_field(
    paragraph,
    instr: str,
    cached_text: str,
    font_name: str,
    font_size_pt: float,
    color_rgb: RGBColor = COLOR_MUTED,
) -> None:
    def make_run(text=None):
        r = paragraph.add_run(text)
        r.font.name = font_name
        r.font.size = Pt(font_size_pt)
        r.font.color.rgb = color_rgb
        return r

    r_begin = make_run()
    r_begin._r.append(parse_xml(f'<w:fldChar xmlns:w="{W_NS}" w:fldCharType="begin"/>'))

    r_instr = make_run()
    r_instr._r.append(
        parse_xml(
            f'<w:instrText xmlns:w="{W_NS}" xml:space="preserve"> {xml_escape(instr)} </w:instrText>'
        )
    )

    r_sep = make_run()
    r_sep._r.append(parse_xml(f'<w:fldChar xmlns:w="{W_NS}" w:fldCharType="separate"/>'))

    make_run(cached_text)

    r_end = make_run()
    r_end._r.append(parse_xml(f'<w:fldChar xmlns:w="{W_NS}" w:fldCharType="end"/>'))


def add_multilevel_numbering(doc: docx.Document) -> int:
    """Add custom multilevel abstractNum (1., 1.1, (a)) + num to numbering.xml."""
    numbering = doc.part.numbering_part.element
    existing_abs = {
        int(el.get(qn("w:abstractNumId")))
        for el in numbering.findall(qn("w:abstractNum"))
        if el.get(qn("w:abstractNumId")) is not None
    }
    existing_nums = {
        int(el.get(qn("w:numId")))
        for el in numbering.findall(qn("w:num"))
        if el.get(qn("w:numId")) is not None
    }
    abs_id = max(existing_abs, default=0) + 1
    num_id = max(existing_nums, default=0) + 1

    abstract_num = parse_xml(
        f'<w:abstractNum xmlns:w="{W_NS}" w:abstractNumId="{abs_id}">'
        '<w:multiLevelType w:val="multilevel"/>'
        '<w:lvl w:ilvl="0">'
        '<w:start w:val="1"/>'
        '<w:numFmt w:val="decimal"/>'
        '<w:lvlText w:val="%1."/>'
        '<w:lvlJc w:val="left"/>'
        '<w:pPr><w:ind w:left="360" w:hanging="360"/></w:pPr>'
        "</w:lvl>"
        '<w:lvl w:ilvl="1">'
        '<w:start w:val="1"/>'
        '<w:numFmt w:val="decimal"/>'
        '<w:lvlText w:val="%1.%2"/>'
        '<w:lvlJc w:val="left"/>'
        '<w:pPr><w:ind w:left="780" w:hanging="420"/></w:pPr>'
        "</w:lvl>"
        '<w:lvl w:ilvl="2">'
        '<w:start w:val="1"/>'
        '<w:numFmt w:val="lowerLetter"/>'
        '<w:lvlText w:val="(%3)"/>'
        '<w:lvlJc w:val="left"/>'
        '<w:pPr><w:ind w:left="1200" w:hanging="420"/></w:pPr>'
        "</w:lvl>"
        "</w:abstractNum>"
    )
    num_el = parse_xml(
        f'<w:num xmlns:w="{W_NS}" w:numId="{num_id}">'
        f'<w:abstractNumId w:val="{abs_id}"/>'
        "</w:num>"
    )

    first_num = numbering.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(abstract_num)
    else:
        numbering.append(abstract_num)
    numbering.append(num_el)
    return num_id


def attach_numbering(paragraph, num_id: int, ilvl: int) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    for existing in p_pr.findall(qn("w:numPr")):
        p_pr.remove(existing)
    num_pr = parse_xml(
        f'<w:numPr xmlns:w="{W_NS}">'
        f'<w:ilvl w:val="{ilvl}"/>'
        f'<w:numId w:val="{num_id}"/>'
        "</w:numPr>"
    )
    p_style = p_pr.find(qn("w:pStyle"))
    if p_style is not None:
        p_style.addnext(num_pr)
    else:
        p_pr.insert(0, num_pr)


def append_checkbox_sdt(paragraph, checked: bool, sdt_id: int, sz_half_pt: int = 22) -> None:
    checked_val = "1" if checked else "0"
    glyph = "\u2612" if checked else "\u2610"
    sdt = parse_xml(
        f'<w:sdt xmlns:w="{W_NS}" xmlns:w14="{W14_NS}">'
        "<w:sdtPr>"
        f'<w:id w:val="{sdt_id}"/>'
        "<w14:checkbox>"
        f'<w14:checked w14:val="{checked_val}"/>'
        '<w14:checkedState w14:val="2612" w14:font="MS Gothic"/>'
        '<w14:uncheckedState w14:val="2610" w14:font="MS Gothic"/>'
        "</w14:checkbox>"
        "</w:sdtPr>"
        "<w:sdtContent>"
        "<w:r>"
        "<w:rPr>"
        '<w:rFonts w:ascii="MS Gothic" w:eastAsia="MS Gothic" w:hAnsi="MS Gothic"/>'
        f'<w:sz w:val="{sz_half_pt}"/>'
        f'<w:szCs w:val="{sz_half_pt}"/>'
        "</w:rPr>"
        f"<w:t>{glyph}</w:t>"
        "</w:r>"
        "</w:sdtContent>"
        "</w:sdt>"
    )
    paragraph._p.append(sdt)


def append_checkbox_glyph(paragraph, checked: bool, font_size_pt: float = 11.0) -> None:
    glyph = "\u2612" if checked else "\u2610"
    run = paragraph.add_run(glyph)
    run.font.name = "MS Gothic"
    run.font.size = Pt(font_size_pt)
    r_pr = run._r.get_or_add_rPr()
    r_fonts = r_pr.find(qn("w:rFonts"))
    if r_fonts is not None:
        r_fonts.set(qn("w:eastAsia"), "MS Gothic")
        r_fonts.set(qn("w:hAnsi"), "MS Gothic")


class TruthDocBuilder:
    """Constructs a .docx document and its matching ground-truth dict in lockstep."""

    def __init__(self, filename: str, font_name: str = "Calibri", body_pt: float = 10.0):
        self.filename = filename
        self.font_name = font_name
        self.body_pt = body_pt
        self.doc = docx.Document()
        configure_base_styles(self.doc, font_name=font_name, body_pt=body_pt)
        self.headings = []
        self.list_items = []
        self.tables = []
        self.checkboxes = []
        self._sdt_counter = 200000
        self._list_number_counter = 0

    def next_sdt_id(self) -> int:
        self._sdt_counter += 1
        return self._sdt_counter

    def add_title(self, text: str):
        p = self.doc.add_paragraph(text, style="Title")
        self.headings.append({"text": text, "level": 0})
        return p

    def add_heading(self, text: str, level: int):
        style_name = f"Heading {level}"
        p = self.doc.add_paragraph(text, style=style_name)
        self.headings.append({"text": text, "level": level})
        return p

    def add_body(self, text: str, italic: bool = False, font_size_pt=None, color_rgb=None, space_after_pt=None):
        p = self.doc.add_paragraph()
        run = p.add_run(text)
        run.font.name = self.font_name
        run.italic = italic
        if font_size_pt is not None:
            run.font.size = Pt(font_size_pt)
        if color_rgb is not None:
            run.font.color.rgb = color_rgb
        if space_after_pt is not None:
            p.paragraph_format.space_after = Pt(space_after_pt)
        return p

    def add_label_value_line(self, label: str, value: str, bold_label: bool = True, space_after_pt: float = 2.0):
        p = self.doc.add_paragraph()
        p.paragraph_format.space_after = Pt(space_after_pt)
        r_lbl = p.add_run(f"{label}: ")
        r_lbl.font.name = self.font_name
        r_lbl.bold = bold_label
        r_val = p.add_run(value)
        r_val.font.name = self.font_name
        return p

    def add_rich_body(self, segments, space_after_pt=None):
        """Add a normal paragraph built from run dicts (text, bold, italic, superscript)."""
        p = self.doc.add_paragraph()
        if space_after_pt is not None:
            p.paragraph_format.space_after = Pt(space_after_pt)
        for seg in segments:
            r = p.add_run(seg["text"])
            r.font.name = self.font_name
            if seg.get("bold"):
                r.bold = True
            if seg.get("italic"):
                r.italic = True
            if seg.get("superscript"):
                r.font.superscript = True
        return p

    def add_bullet(self, text: str, font_size_pt=None):
        p = self.doc.add_paragraph(style="List Bullet")
        r = p.add_run(text)
        r.font.name = self.font_name
        if font_size_pt is not None:
            r.font.size = Pt(font_size_pt)
        self.list_items.append({"text": text, "label": None})
        return p

    def add_numbered_item(self, text: str):
        self._list_number_counter += 1
        p = self.doc.add_paragraph(style="List Number")
        r = p.add_run(text)
        r.font.name = self.font_name
        self.list_items.append({"text": text, "label": f"{self._list_number_counter}."})
        return p

    def add_custom_clause(self, text: str, num_id: int, ilvl: int, label: str):
        p = self.doc.add_paragraph()
        attach_numbering(p, num_id=num_id, ilvl=ilvl)
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(3)
        r = p.add_run(text)
        r.font.name = self.font_name
        self.list_items.append({"text": text, "label": label})
        return p

    def add_inline_checkbox_paragraph(self, checked: bool, kind: str, text_after: str):
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(6)
        if kind == "content_control":
            append_checkbox_sdt(p, checked=checked, sdt_id=self.next_sdt_id(), sz_half_pt=22)
        else:
            append_checkbox_glyph(p, checked=checked, font_size_pt=11.0)
        self.checkboxes.append({"checked": checked, "in_table": False, "kind": kind})
        r = p.add_run(f" {text_after}")
        r.font.name = self.font_name
        return p

    def add_table(
        self,
        rows_data,
        col_widths,
        header_rows: int = 1,
        caption=None,
        merges=None,
        repeat_header: bool = False,
        borderless: bool = False,
        header_fill: str = "D9E2F3",
        font_size_pt: float = 9.5,
        pad_tb: int = 55,
        pad_lr: int = 85,
        space_after_table_pt: float = 4.0,
    ):
        merges = merges or []
        if caption is not None:
            ensure_caption_style(self.doc, self.font_name)
            self.doc.add_paragraph(caption, style="Caption")

        num_rows = len(rows_data)
        num_cols = len(col_widths)
        table = self.doc.add_table(rows=num_rows, cols=num_cols)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False

        # Set table grid widths
        for c_idx, w_in in enumerate(col_widths):
            table.columns[c_idx].width = Inches(w_in)

        set_table_borders(table, borderless=borderless)

        # Build lookup of covered cells and merge spans
        covered = set()
        merge_map = {}
        for mr, mc, r_span, c_span in merges:
            merge_map[(mr, mc)] = (r_span, c_span)
            for rr in range(mr, mr + r_span):
                for cc in range(mc, mc + c_span):
                    if (rr, cc) != (mr, mc):
                        covered.add((rr, cc))
            top_left = table.cell(mr, mc)
            bottom_right = table.cell(mr + r_span - 1, mc + c_span - 1)
            top_left.merge(bottom_right)
            # Clean any extra empty paragraphs left by merge
            for extra_p in list(top_left.paragraphs)[1:]:
                extra_p._element.getparent().remove(extra_p._element)

        truth_cells = [[None for _ in range(num_cols)] for _ in range(num_rows)]

        for r_idx in range(num_rows):
            row = table.rows[r_idx]
            set_row_cant_split(row)
            if repeat_header and r_idx < header_rows:
                set_row_repeat_header(row)

            for c_idx in range(num_cols):
                if (r_idx, c_idx) in covered:
                    truth_cells[r_idx][c_idx] = None
                    continue

                cell = table.cell(r_idx, c_idx)
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                set_cell_margins(cell, top_twips=pad_tb, bottom_twips=pad_tb, left_twips=pad_lr, right_twips=pad_lr)

                if (r_idx, c_idx) in merge_map:
                    _, c_span = merge_map[(r_idx, c_idx)]
                    span_w_in = sum(col_widths[c_idx : c_idx + c_span])
                else:
                    span_w_in = col_widths[c_idx]
                set_cell_width_twips(cell, int(round(span_w_in * 1440)))

                is_header = r_idx < header_rows
                if is_header and header_fill and not borderless:
                    set_cell_shading(cell, header_fill)

                spec = rows_data[r_idx][c_idx]
                cell_text = self._populate_cell(
                    cell=cell,
                    spec=spec,
                    is_header=is_header,
                    font_size_pt=font_size_pt,
                )
                truth_cells[r_idx][c_idx] = cell_text

        self.tables.append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": merges,
            }
        )

        if space_after_table_pt > 0:
            spacer = self.doc.add_paragraph()
            spacer.paragraph_format.space_before = Pt(0)
            spacer.paragraph_format.space_after = Pt(space_after_table_pt)
            spacer.paragraph_format.line_spacing = 1.0
            r_sp = spacer.add_run("")
            r_sp.font.size = Pt(2)

        return table

    def _populate_cell(self, cell, spec, is_header: bool, font_size_pt: float) -> str:
        p0 = cell.paragraphs[0]
        p0.paragraph_format.space_before = Pt(0)
        p0.paragraph_format.space_after = Pt(0)
        p0.paragraph_format.line_spacing = 1.08

        if spec is None:
            return ""

        if isinstance(spec, str):
            r = p0.add_run(spec)
            r.font.name = self.font_name
            r.font.size = Pt(font_size_pt)
            if is_header:
                r.bold = True
                r.font.color.rgb = COLOR_NAVY
            return spec

        if isinstance(spec, list):
            # Multi-paragraph cell
            parts = []
            for idx, line in enumerate(spec):
                p = p0 if idx == 0 else cell.add_paragraph()
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(1 if idx < len(spec) - 1 else 0)
                p.paragraph_format.line_spacing = 1.08
                r = p.add_run(line)
                r.font.name = self.font_name
                r.font.size = Pt(font_size_pt)
                if idx == 0 and is_header:
                    r.bold = True
                    r.font.color.rgb = COLOR_NAVY
                parts.append(line)
            return " ".join(parts)

        if isinstance(spec, dict):
            if spec.get("type") == "checkbox":
                p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
                checked = bool(spec["checked"])
                cb_kind = spec["kind"]
                if cb_kind == "content_control":
                    append_checkbox_sdt(p0, checked=checked, sdt_id=self.next_sdt_id(), sz_half_pt=22)
                else:
                    append_checkbox_glyph(p0, checked=checked, font_size_pt=11.0)
                self.checkboxes.append({"checked": checked, "in_table": True, "kind": cb_kind})
                return ""

            if "fill" in spec and spec["fill"]:
                set_cell_shading(cell, spec["fill"])

            align = spec.get("align")
            if align == "right":
                p0.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            elif align == "center":
                p0.alignment = WD_ALIGN_PARAGRAPH.CENTER

            if "runs" in spec:
                parts = []
                for run_spec in spec["runs"]:
                    r = p0.add_run(run_spec["text"])
                    r.font.name = self.font_name
                    r.font.size = Pt(font_size_pt)
                    if is_header or run_spec.get("bold") or spec.get("bold"):
                        r.bold = True
                    if run_spec.get("superscript"):
                        r.font.superscript = True
                    if is_header:
                        r.font.color.rgb = COLOR_NAVY
                    elif "color" in spec and spec["color"] is not None:
                        r.font.color.rgb = spec["color"]
                    parts.append(run_spec["text"])
                return "".join(parts)

            text = spec.get("text", "")
            r = p0.add_run(text)
            r.font.name = self.font_name
            r.font.size = Pt(font_size_pt)
            if is_header or spec.get("bold"):
                r.bold = True
            if "color" in spec and spec["color"] is not None:
                r.font.color.rgb = spec["color"]
            elif is_header:
                r.font.color.rgb = COLOR_NAVY
            return text

        raise TypeError(f"Unsupported cell spec: {type(spec)}")

    def truth_dict(self) -> dict:
        return {
            "document": self.filename,
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
        }

    def save(self, out_dir: str) -> None:
        docx_path = os.path.join(out_dir, self.filename)
        base_name = os.path.splitext(self.filename)[0]
        truth_path = os.path.join(out_dir, f"{base_name}.truth.json")
        self.doc.save(docx_path)
        with open(truth_path, "w", encoding="utf-8") as fh:
            json.dump(self.truth_dict(), fh, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------------------
# Document 1: travel_itinerary.docx
# ---------------------------------------------------------------------------

def build_travel_itinerary(out_dir: str) -> None:
    data = {
        "title": "Executive Business Travel Itinerary",
        "traveler_details": [
            ("Traveler", "Elena M. Vance, VP of Operations (Northwind Logistics)"),
            ("Trip Reference", "NWL-2025-0418"),
            ("Destinations", "Chicago, IL and Toronto, ON"),
            ("Travel Dates", "May 12, 2025 - May 15, 2025"),
            ("Hotel (Chicago)", "The Langham Chicago, 330 N Wabash Ave (Conf. #LHG-88412)"),
            ("Hotel (Toronto)", "Fairmont Royal York, 100 Front St W (Conf. #FRY-55209)"),
        ],
        "flights": [
            ["Flight", "From", "To", "Departs", "Arrives", "Seat"],
            ["UA 412", "BOS (Boston)", "ORD (Chicago)", "May 12, 07:15", "May 12, 08:55", "4A"],
            ["AC 7582", "ORD (Chicago)", "YYZ (Toronto)", "May 14, 07:40", "May 14, 10:15", "2C"],
            ["AC 7614", "YYZ (Toronto)", "BOS (Boston)", "May 15, 17:30", "May 15, 19:05", "3A"],
        ],
        "days": [
            {
                "heading": "Day 1 - Monday, May 12 (Chicago)",
                "blocks": [
                    (
                        "10:30 AM - Midwest Distribution Center Review",
                        [
                            "Tour outbound cold-chain bays with site director Marcus Bell.",
                            "Audit Q1 on-time dispatch metrics and carrier dwell logs.",
                            "Confirm summer surge staffing plan for lines 4 and 5.",
                        ],
                    ),
                    (
                        "06:30 PM - Great Lakes Freight Partner Dinner",
                        [
                            "Review intermodal rail capacity commitments at River Roast.",
                            "Confirm joint Q3 peak-season lane allocations.",
                        ],
                    ),
                ],
            },
            {
                "heading": "Day 2 - Tuesday, May 13 (Chicago)",
                "blocks": [
                    (
                        "09:00 AM - Carrier Contract Negotiations",
                        [
                            "Finalize linehaul base rates and fuel surcharge caps.",
                            "Align quarterly SLA penalty thresholds and claims turnaround.",
                            "Collect redlined master agreement for legal sign-off.",
                        ],
                    ),
                    (
                        "02:00 PM - Warehouse Automation Vendor Demo",
                        [
                            "Evaluate autonomous pallet shuttles in staging zone B.",
                            "Verify 24-month capital payback model with finance lead.",
                        ],
                    ),
                ],
            },
            {
                "heading": "Day 3 - Wednesday, May 14 (Toronto)",
                "blocks": [
                    (
                        "11:45 AM - Cross-Border Customs Briefing",
                        [
                            "Review updated HS tariff classifications with broker team.",
                            "Verify USMCA certificates of origin for Q2 shipments.",
                            "Resolve Windsor-Detroit bridge pre-clearance queue delays.",
                        ],
                    ),
                    (
                        "04:00 PM - Toronto Regional Office Town Hall",
                        [
                            "Present H2 North American network expansion roadmap.",
                            "Host open Q&A with operations and customer support leads.",
                        ],
                    ),
                ],
            },
            {
                "heading": "Day 4 - Thursday, May 15 (Toronto & Return)",
                "blocks": [
                    (
                        "09:30 AM - Executive Steering Wrap-Up",
                        [
                            "Approve Q3 engineering and dispatch headcount requisitions.",
                            "Sign off on quarterly compliance and safety audit summary.",
                            "Submit consolidated trip receipts to corporate travel portal.",
                        ],
                    ),
                    (
                        "03:15 PM - Airport Transfer & Return Flight",
                        [
                            "Depart Fairmont Royal York via UP Express to Pearson Terminal 1.",
                            "Clear US Customs Preclearance prior to boarding AC 7614.",
                        ],
                    ),
                ],
            },
        ],
        "emergency_contacts": [
            ["Role", "Contact Name", "Phone", "Email"],
            ["24/7 Travel Desk", "Apex Corporate Travel", "+1 (800) 555-0199", "urgent@apextravel.example.com"],
            ["Executive Assistant", "Hannah Kowalski", "+1 (617) 555-0142", "h.kowalski@northwind.example.com"],
            ["Chicago Site Lead", "Marcus Bell", "+1 (312) 555-0185", "m.bell@northwind.example.com"],
            ["Toronto Site Lead", "Priya Subramanian", "+1 (416) 555-0163", "p.subramanian@northwind.example.com"],
        ],
    }

    b = TruthDocBuilder("travel_itinerary.docx", font_name="Calibri", body_pt=9.5)
    set_section_page_layout(
        b.doc.sections[0],
        width_in=8.5,
        height_in=11.0,
        margin_top_in=0.7,
        margin_bottom_in=0.7,
        margin_left_in=0.7,
        margin_right_in=0.7,
    )

    b.add_title(data["title"])
    b.add_heading("Traveler Overview", 1)
    for label, value in data["traveler_details"]:
        b.add_label_value_line(label, value, bold_label=True, space_after_pt=1.5)

    b.add_heading("Flight Schedule", 1)
    b.add_body("Confirmed commercial reservations are listed below in local departure and arrival times.", space_after_pt=4)
    b.add_table(
        rows_data=data["flights"],
        col_widths=[0.8, 1.35, 1.35, 1.4, 1.4, 0.8],
        header_rows=1,
        font_size_pt=9.0,
        pad_tb=45,
        pad_lr=65,
        space_after_table_pt=4,
    )

    # Continuous section break into 2-column daily schedule
    sec_two_col = b.doc.add_section(WD_SECTION.CONTINUOUS)
    set_section_page_layout(
        sec_two_col,
        width_in=8.5,
        height_in=11.0,
        margin_top_in=0.7,
        margin_bottom_in=0.7,
        margin_left_in=0.7,
        margin_right_in=0.7,
    )
    set_section_columns(sec_two_col, num_cols=2, space_twips=432)

    for day in data["days"]:
        b.add_heading(day["heading"], 2)
        for time_header, bullets in day["blocks"]:
            time_part, sep, desc_part = time_header.partition(" - ")
            b.add_rich_body(
                [
                    {"text": time_part, "bold": True},
                    {"text": f"{sep}{desc_part}"},
                ],
                space_after_pt=1.5,
            )
            for item in bullets:
                b.add_bullet(item, font_size_pt=9.0)

    # Continuous section break back to 1-column emergency contacts
    sec_one_col = b.doc.add_section(WD_SECTION.CONTINUOUS)
    set_section_page_layout(
        sec_one_col,
        width_in=8.5,
        height_in=11.0,
        margin_top_in=0.7,
        margin_bottom_in=0.7,
        margin_left_in=0.7,
        margin_right_in=0.7,
    )
    set_section_columns(sec_one_col, num_cols=1, space_twips=720)

    b.add_heading("Emergency Contacts", 1)
    b.add_body("Contact the 24/7 travel desk first for itinerary disruptions, medical assistance, or lost credentials.", space_after_pt=4)
    b.add_table(
        rows_data=data["emergency_contacts"],
        col_widths=[1.45, 1.65, 1.55, 2.45],
        header_rows=1,
        font_size_pt=9.0,
        pad_tb=45,
        pad_lr=65,
        space_after_table_pt=0,
    )

    b.save(out_dir)


# ---------------------------------------------------------------------------
# Document 2: policy_excerpt.docx
# ---------------------------------------------------------------------------

def build_policy_excerpt(out_dir: str) -> None:
    data = {
        "title": "Enterprise Information Security Policy (Excerpt)",
        "metadata": "Policy ID: INF-SEC-042 | Version: 3.2 | Effective Date: April 1, 2025 | Owner: Office of the CISO",
        "intro_segments": [
            {"text": "This policy establishes baseline technical and administrative controls governing corporate information assets, cloud infrastructure, and employee endpoints."},
            {"text": "1", "superscript": True},
            {"text": " Compliance is mandatory across all operating divisions, wholly owned subsidiaries, and authorized third-party service providers."},
            {"text": "2", "superscript": True},
        ],
        "tracked_revision": {
            "before": "Following the Q1 2025 external security audit, the mandatory remediation window for high-severity vulnerabilities in customer-facing services was revised from ",
            "del_text": "thirty (30) calendar days",
            "ins_text": "fifteen (15) business days",
            "after": " across all production environments. Any temporary deferral requires documented risk acceptance.",
            "author": "Claire Henderson",
            "date": "2025-03-14T10:30:00Z",
        },
        "sections": [
            {
                "h1": "Access Control and Data Protection",
                "subsections": [
                    {
                        "h2": "Identity and Privilege Governance",
                        "lead": "Access to corporate networks and applications follows strict identity verification and periodic entitlement review.",
                        "clauses": [
                            (0, "All production and corporate information systems must enforce least-privilege access based on approved job roles."),
                            (1, "Privileged accounts require phishing-resistant multi-factor authentication prior to session establishment."),
                            (2, "Hardware security keys supporting FIDO2 are mandatory for cloud root and domain administrator identities."),
                            (2, "SMS-based one-time passcodes are prohibited for privileged administrative access."),
                            (2, "Interactive administrative sessions must terminate automatically after 15 minutes of inactivity."),
                            (1, "System owners must complete quarterly access recertification and revoke orphaned entitlements within 48 hours."),
                        ],
                    },
                    {
                        "h2": "Data Classification and Cryptography",
                        "lead": "Information assets must be classified at creation so encryption and retention rules are applied consistently.",
                        "clauses": [
                            (0, "Every corporate repository must carry one of four sensitivity labels: Public, Internal, Confidential, or Restricted."),
                            (1, "Confidential and Restricted records must be encrypted both in transit and at rest using approved cryptographic modules."),
                            (2, "External APIs and web portals must enforce TLS 1.3 with forward-secret cipher suites."),
                            (2, "Database volumes and object storage buckets must use AES-256 encryption with annual key rotation."),
                            (1, "Unencrypted removable storage media may not be used to transport Confidential or Restricted information."),
                        ],
                    },
                ],
            },
            {
                "h1": "Incident Response and Compliance",
                "subsections": [
                    {
                        "h2": "Escalation and Remediation Standards",
                        "lead_segments": [
                            {"text": "Timely detection and containment limit operational disruption and regulatory exposure. Exceptions to the timelines below follow the formal waiver governance process."},
                            {"text": "3", "superscript": True},
                        ],
                        "clauses": [
                            (0, "Personnel must report suspected security incidents or lost devices to the Security Operations Center immediately upon discovery."),
                            (1, "Severity 1 incidents trigger emergency containment within 30 minutes of triage confirmation."),
                            (2, "Isolate compromised endpoints from internal corporate subnets and external gateways."),
                            (2, "Preserve volatile memory snapshots and authentication logs for forensic chain-of-custody review."),
                            (2, "Notify Legal Counsel and Privacy Officers whenever personal data exposure is suspected."),
                            (1, "Critical vulnerabilities rated CVSS 9.0 or higher must be remediated or mitigated with compensating controls within 72 hours."),
                            (1, "Post-incident root cause analyses must be completed and archived within ten business days of incident closure."),
                        ],
                    }
                ],
            },
        ],
        "definitions": [
            ["Term", "Meaning"],
            ["Confidential Data", "Non-public business information whose unauthorized disclosure could cause material financial or competitive harm."],
            ["Least Privilege", "Security principle restricting user and service accounts to the minimum permissions required to perform authorized duties."],
            ["Multi-Factor Authentication", "Verification requiring at least two independent credential factors from knowledge, possession, or inherence categories."],
            ["Privileged Account", "An administrative or service identity capable of modifying system configurations, security controls, or access policies."],
            ["Remediation Window", "Maximum elapsed time permitted between verified vulnerability discovery and deployment of an approved fix."],
            ["Restricted Data", "Highly sensitive regulated records including payment credentials, health records, and cryptographic private keys."],
            ["Security Operations Center", "Dedicated 24/7 monitoring and incident response team responsible for threat detection and containment."],
        ],
        "notes": [
            "Control baselines align with NIST Special Publication 800-53 Revision 5, Access Control (AC) and System and Communications Protection (SC) families.",
            "Third-party coverage applies to contractors and managed service providers operating under a signed Master Services Agreement and Data Processing Addendum.",
            "Policy exceptions require joint written approval from the Chief Information Security Officer and VP of Legal Compliance, valid for no more than 180 calendar days.",
        ],
    }

    b = TruthDocBuilder("policy_excerpt.docx", font_name="Cambria", body_pt=10.0)
    set_section_page_layout(
        b.doc.sections[0],
        width_in=8.5,
        height_in=11.0,
        margin_top_in=0.8,
        margin_bottom_in=0.8,
        margin_left_in=0.85,
        margin_right_in=0.85,
    )

    num_id = add_multilevel_numbering(b.doc)
    counters = [0, 0, 0]

    b.add_title(data["title"])
    b.add_body(data["metadata"], font_size_pt=9.0, color_rgb=COLOR_MUTED, space_after_pt=6)

    b.add_heading("Purpose and Scope", 1)
    b.add_rich_body(data["intro_segments"], space_after_pt=5)

    # Tracked change paragraph (w:del + w:ins) under Heading 2
    b.add_heading("Recent Policy Revision", 2)
    rev = data["tracked_revision"]
    p_rev = b.doc.add_paragraph()
    p_rev.paragraph_format.space_after = Pt(5)
    r_before = p_rev.add_run(rev["before"])
    r_before.font.name = b.font_name

    del_el = parse_xml(
        f'<w:del xmlns:w="{W_NS}" w:id="1" '
        f'w:author="{xml_escape(rev["author"])}" w:date="{rev["date"]}">'
        "<w:r>"
        '<w:rPr><w:rFonts w:ascii="Cambria" w:hAnsi="Cambria"/><w:sz w:val="20"/></w:rPr>'
        f'<w:delText xml:space="preserve">{xml_escape(rev["del_text"])}</w:delText>'
        "</w:r>"
        "</w:del>"
    )
    p_rev._p.append(del_el)

    r_space = p_rev.add_run(" ")
    r_space.font.name = b.font_name

    ins_el = parse_xml(
        f'<w:ins xmlns:w="{W_NS}" w:id="2" '
        f'w:author="{xml_escape(rev["author"])}" w:date="{rev["date"]}">'
        "<w:r>"
        '<w:rPr><w:rFonts w:ascii="Cambria" w:hAnsi="Cambria"/><w:sz w:val="20"/></w:rPr>'
        f'<w:t xml:space="preserve">{xml_escape(rev["ins_text"])}</w:t>'
        "</w:r>"
        "</w:ins>"
    )
    p_rev._p.append(ins_el)

    r_after = p_rev.add_run(rev["after"])
    r_after.font.name = b.font_name

    # Sections with custom multi-level numbered clauses
    for sec in data["sections"]:
        b.add_heading(sec["h1"], 1)
        for sub in sec["subsections"]:
            b.add_heading(sub["h2"], 2)
            if "lead" in sub:
                b.add_body(sub["lead"], space_after_pt=4)
            elif "lead_segments" in sub:
                b.add_rich_body(sub["lead_segments"], space_after_pt=4)

            for ilvl, clause_text in sub["clauses"]:
                if ilvl == 0:
                    counters[0] += 1
                    counters[1] = 0
                    counters[2] = 0
                    label = f"{counters[0]}."
                elif ilvl == 1:
                    counters[1] += 1
                    counters[2] = 0
                    label = f"{counters[0]}.{counters[1]}"
                else:
                    counters[2] += 1
                    label = f"({chr(ord('a') + counters[2] - 1)})"
                b.add_custom_clause(clause_text, num_id=num_id, ilvl=ilvl, label=label)

    # Definitions table
    b.add_heading("Definitions", 1)
    b.add_body("Capitalized terms used throughout this excerpt carry the meanings set forth below.", space_after_pt=4)
    b.add_table(
        rows_data=data["definitions"],
        col_widths=[1.85, 4.95],
        header_rows=1,
        font_size_pt=9.5,
        pad_tb=50,
        pad_lr=75,
        space_after_table_pt=6,
    )

    # Numbered notes at the end (no footnote part)
    b.add_heading("Notes", 1)
    for note in data["notes"]:
        b.add_numbered_item(note)

    b.save(out_dir)


# ---------------------------------------------------------------------------
# Document 3: shipping_manifest.docx
# ---------------------------------------------------------------------------

def _generate_cargo_items():
    catalog = [
        ("Hydraulic Ball Valve 2in", "8481.80", Decimal("6.4"), Decimal("0.04")),
        ("Stainless Needle Valve 1in", "8481.80", Decimal("3.2"), Decimal("0.02")),
        ("Deep Groove Ball Bearing 6208", "8482.10", Decimal("1.8"), Decimal("0.01")),
        ("Tapered Roller Bearing Set", "8482.20", Decimal("4.5"), Decimal("0.03")),
        ("Pneumatic Linear Actuator 100mm", "8412.31", Decimal("5.6"), Decimal("0.05")),
        ("Rotary Vane Compressor Unit", "8414.80", Decimal("18.5"), Decimal("0.14")),
        ("Industrial Pressure Transmitter", "9026.20", Decimal("1.4"), Decimal("0.02")),
        ("Differential Flow Meter 3in", "9026.10", Decimal("7.2"), Decimal("0.06")),
        ("Variable Frequency Drive 5kW", "8504.40", Decimal("9.8"), Decimal("0.08")),
        ("DIN Rail Power Supply 24VDC", "8504.40", Decimal("2.1"), Decimal("0.02")),
        ("Programmable Logic Relay Module", "8537.10", Decimal("1.6"), Decimal("0.02")),
        ("Heavy-Duty Contactor 40A", "8536.49", Decimal("2.4"), Decimal("0.02")),
        ("Planetary Gearbox 10:1 Ratio", "8483.40", Decimal("14.2"), Decimal("0.09")),
        ("Flexible Jaw Shaft Coupling", "8483.60", Decimal("3.5"), Decimal("0.03")),
        ("Viton Mechanical Shaft Seal", "8484.20", Decimal("0.9"), Decimal("0.01")),
        ("Brazed Plate Heat Exchanger", "8419.50", Decimal("12.8"), Decimal("0.07")),
        ("Stainless Centrifugal Pump Head", "8413.70", Decimal("16.4"), Decimal("0.11")),
        ("Cartridge Hydraulic Filter Kit", "8421.29", Decimal("2.9"), Decimal("0.03")),
        ("NEMA 4X Control Enclosure", "8538.10", Decimal("11.5"), Decimal("0.12")),
        ("Shielded Servo Motor Cable 15m", "8544.49", Decimal("4.1"), Decimal("0.04")),
        ("Brushless DC Servo Motor 750W", "8501.52", Decimal("8.3"), Decimal("0.06")),
        ("Thermocouple Probe Type K", "9025.19", Decimal("0.8"), Decimal("0.01")),
        ("Aluminum Pneumatic Manifold 6-Port", "8481.90", Decimal("3.7"), Decimal("0.03")),
        ("Solenoid Directional Valve 24V", "8481.20", Decimal("2.6"), Decimal("0.02")),
        ("Precision Linear Guide Rail 1.2m", "8482.50", Decimal("6.9"), Decimal("0.05")),
    ]
    items = []
    for idx in range(50):
        base_desc, hs_code, unit_wt, unit_vol = catalog[idx % len(catalog)]
        series = "Rev-A" if idx < 25 else "Rev-B"
        qty = 6 + ((idx * 7 + 3) % 19) * 2  # deterministic even quantities 6..42
        wt = (unit_wt * Decimal(qty)).quantize(Decimal("0.1"))
        vol = (unit_vol * Decimal(qty)).quantize(Decimal("0.01"))
        items.append(
            {
                "line": str(idx + 1),
                "sku": f"PPC-{1001 + idx}",
                "desc": f"{base_desc} ({series})",
                "qty": qty,
                "weight": wt,
                "volume": vol,
                "hs": hs_code,
            }
        )
    return items


def build_shipping_manifest(out_dir: str) -> None:
    cargo_items = _generate_cargo_items()
    total_qty = sum(it["qty"] for it in cargo_items)
    total_weight = sum((it["weight"] for it in cargo_items), Decimal("0.0"))
    total_volume = sum((it["volume"] for it in cargo_items), Decimal("0.00"))

    shipper_consignee = [
        ["Shipper", "Consignee"],
        [
            [
                "Pacific Precision Components Ltd.",
                "480 Harbor Industrial Parkway, Suite 210",
                "Tacoma, WA 98421, United States",
                "Tel: +1 (253) 555-0148 | EIN: 91-4820319",
            ],
            [
                "EuroTech Industrial Systems GmbH",
                "Am Sandtorkai 64, HafenCity",
                "20457 Hamburg, Germany",
                "Tel: +49 40 5550 8210 | EORI: DE482910374",
            ],
        ],
    ]

    voyage_details = [
        [
            {"text": "Manifest Number:", "bold": True},
            "MNF-2025-88412",
            {"text": "Bill of Lading:", "bold": True},
            "BOL-PAC-992041",
        ],
        [
            {"text": "Vessel / Voyage:", "bold": True},
            "MV Northern Horizon / V-418E",
            {"text": "Container No.:", "bold": True},
            "MSCU 492817-3 (40' HC)",
        ],
        [
            {"text": "Port of Loading:", "bold": True},
            "Tacoma, WA (USTIW)",
            {"text": "Port of Discharge:", "bold": True},
            "Hamburg, Germany (DEHAM)",
        ],
        [
            {"text": "Departure Date:", "bold": True},
            "June 4, 2025",
            {"text": "Estimated Arrival:", "bold": True},
            "June 26, 2025",
        ],
    ]

    cargo_header = [
        "Line",
        "SKU",
        "Description",
        {"text": "Qty", "align": "right"},
        {"text": "Weight (kg)", "align": "right"},
        {
            "runs": [
                {"text": "Volume (m"},
                {"text": "3", "superscript": True},
                {"text": ")"},
            ],
            "align": "right",
        },
        "HS Code",
    ]

    cargo_rows = [cargo_header]
    for it in cargo_items:
        cargo_rows.append(
            [
                {"text": it["line"], "align": "center"},
                it["sku"],
                it["desc"],
                {"text": str(it["qty"]), "align": "right"},
                {"text": f"{it['weight']:.1f}", "align": "right"},
                {"text": f"{it['volume']:.2f}", "align": "right"},
                it["hs"],
            ]
        )

    totals_row_idx = len(cargo_rows)
    cargo_rows.append(
        [
            {"text": f"Total Cargo ({len(cargo_items)} Lines)", "bold": True, "fill": "EDF2F8"},
            None,
            None,
            {"text": f"{total_qty:,}", "bold": True, "align": "right", "fill": "EDF2F8"},
            {"text": f"{total_weight:,.1f}", "bold": True, "align": "right", "fill": "EDF2F8"},
            {"text": f"{total_volume:.2f}", "bold": True, "align": "right", "fill": "EDF2F8"},
            {"text": "", "fill": "EDF2F8"},
        ]
    )

    signature_rows = [
        ["Shipper Signature: ________________________", "Carrier Signature: ________________________"],
        ["Printed Name: ____________________________", "Printed Name: ____________________________"],
        ["Date & Stamp: ____________________________", "Date & Stamp: ____________________________"],
    ]

    b = TruthDocBuilder("shipping_manifest.docx", font_name="Arial", body_pt=9.5)
    set_section_page_layout(
        b.doc.sections[0],
        width_in=8.5,
        height_in=11.0,
        margin_top_in=0.6,
        margin_bottom_in=0.6,
        margin_left_in=0.6,
        margin_right_in=0.6,
    )

    b.add_title("Commercial Ocean Freight Shipping Manifest")

    b.add_table(
        rows_data=shipper_consignee,
        col_widths=[3.65, 3.65],
        header_rows=1,
        font_size_pt=9.0,
        pad_tb=45,
        pad_lr=75,
        space_after_table_pt=4,
    )

    b.add_table(
        rows_data=voyage_details,
        col_widths=[1.35, 2.30, 1.40, 2.25],
        header_rows=0,
        borderless=True,
        font_size_pt=9.0,
        pad_tb=25,
        pad_lr=40,
        space_after_table_pt=4,
    )

    b.add_heading("Cargo Itemization", 1)
    b.add_body("All packages are export-crated, ISPM-15 heat-treated, and stowed under deck.", font_size_pt=9.0, space_after_pt=4)

    b.add_table(
        rows_data=cargo_rows,
        col_widths=[0.48, 0.88, 2.74, 0.58, 0.90, 0.92, 0.80],
        header_rows=1,
        merges=[[totals_row_idx, 0, 1, 3]],
        repeat_header=True,
        font_size_pt=8.5,
        pad_tb=34,
        pad_lr=50,
        space_after_table_pt=8,
    )

    b.add_heading("Authorization and Carrier Receipt", 1)
    b.add_table(
        rows_data=signature_rows,
        col_widths=[3.65, 3.65],
        header_rows=0,
        borderless=True,
        font_size_pt=9.0,
        pad_tb=60,
        pad_lr=40,
        space_after_table_pt=0,
    )

    b.save(out_dir)


# ---------------------------------------------------------------------------
# Document 4: project_status.docx
# ---------------------------------------------------------------------------

def build_project_status(out_dir: str) -> None:
    data = {
        "header_text": "Project Atlas - Status Report",
        "title": "Project Atlas - Monthly Executive Status Report",
        "meta": "Reporting Period: May 1 - May 31, 2025 | Program Manager: David Okafor | Sponsor: Sarah Jenkins (CIO)",
        "summary": (
            "Project Atlas remains on track for the July pilot launch in EMEA, with overall program health rated Amber "
            "due to legacy ERP data cleansing delays and third-party sandbox throttling during integration testing. "
            "Four of six workstreams met all May sprint targets."
        ),
        "accomplishments": [
            "Completed production cloud landing zone provisioning across EU-West and US-East regions.",
            "Signed off on canonical customer and billing data schema with finance stakeholders.",
            "Passed independent OWASP penetration test for the customer identity portal with zero critical findings.",
            "Trained 42 regional super-users on the updated order-to-cash workflow.",
        ],
        "priorities": [
            "Resolve remaining 1,420 duplicate vendor records in the legacy SAP staging extract.",
            "Complete automated nightly reconciliation between Atlas billing and the general ledger.",
            "Execute full-volume 50,000-order synthetic load test prior to pilot readiness review.",
            "Finalize cutover runbook and rollback checkpoints with EMEA operations leads.",
        ],
        "workstreams": [
            ["Workstream", "Owner", "Status", "Comment"],
            ["Cloud Infrastructure", "Nadia Benali", "Green", "Multi-region cluster failover validated under 90 seconds."],
            ["ERP Integration", "Maja Lindqvist", "Amber", "API batch throughput throttled at 70% of target; tuning underway."],
            ["Identity & SSO", "Sofia Alvarez", "Green", "Okta SAML federation verified for all 12 business units."],
            ["Data Migration", "Kenji Takahashi", "Red", "Legacy vendor deduplication behind schedule by 8 business days."],
            ["Quality Assurance", "Rachel Patel", "Amber", "Regression suite 82% automated; blocked on staging refresh."],
            ["Change Management", "Tom Lindholm", "Green", "EMEA pilot training curriculum and playbooks approved."],
        ],
        "milestones": [
            ["Phase", "Milestone", "Target Date", "Owner"],
            ["Phase 1: Discovery", "Enterprise Architecture Sign-Off", "Apr 18, 2025", "R. Patel"],
            ["Phase 2: Integration", "Core ERP Connector Complete", "Jun 06, 2025", "M. Lindqvist"],
            [None, "Identity SSO Federation Live", "Jun 20, 2025", "S. Alvarez"],
            [None, "End-to-End Load Test Passed", "Jul 04, 2025", "K. Takahashi"],
            ["Phase 3: Rollout", "EMEA Pilot Site Go-Live", "Jul 25, 2025", "D. Okafor"],
            ["Phase 4: Closure", "Global Cutover and Handover", "Aug 15, 2025", "D. Okafor"],
        ],
        "risks_caption": "Table 1: Project Atlas Active Risks and Mitigation Plans",
        "risks": [
            ["ID", "Risk Description", "Severity", "Mitigation Plan"],
            ["R-01", "Legacy vendor duplicates delay cutover mock run.", "High", "Added two data stewards and daily automated profiling checks."],
            ["R-02", "ERP sandbox rate limits stall performance testing.", "Medium", "Vendor provisioned dedicated high-throughput test tenant for June."],
            ["R-03", "Key payroll interface engineer scheduled on leave.", "Medium", "Completed cross-training handover and shadow pairing in May."],
            ["R-04", "Regional tax rule updates pending July statute.", "Low", "Externalized VAT lookup tables for zero-code configuration update."],
        ],
    }

    b = TruthDocBuilder("project_status.docx", font_name="Calibri", body_pt=9.5)
    sec = b.doc.sections[0]
    set_section_page_layout(
        sec,
        width_in=8.5,
        height_in=11.0,
        margin_top_in=0.75,
        margin_bottom_in=0.75,
        margin_left_in=0.7,
        margin_right_in=0.7,
    )

    # Header
    hdr_p = sec.header.paragraphs[0]
    hdr_p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hdr_run = hdr_p.add_run(data["header_text"])
    hdr_run.font.name = b.font_name
    hdr_run.font.size = Pt(9.0)
    hdr_run.font.color.rgb = COLOR_SLATE
    add_paragraph_bottom_border(hdr_p, color_hex="B4C6E7", sz=6)

    # Footer: "Page X of Y" with complex PAGE and NUMPAGES fields
    ftr_p = sec.footer.paragraphs[0]
    ftr_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_pg = ftr_p.add_run("Page ")
    r_pg.font.name = b.font_name
    r_pg.font.size = Pt(9.0)
    r_pg.font.color.rgb = COLOR_MUTED
    add_complex_field(ftr_p, "PAGE", "1", b.font_name, 9.0, COLOR_MUTED)
    r_of = ftr_p.add_run(" of ")
    r_of.font.name = b.font_name
    r_of.font.size = Pt(9.0)
    r_of.font.color.rgb = COLOR_MUTED
    add_complex_field(ftr_p, "NUMPAGES", "2", b.font_name, 9.0, COLOR_MUTED)

    b.add_title(data["title"])
    b.add_body(data["meta"], font_size_pt=9.0, color_rgb=COLOR_MUTED, space_after_pt=6)

    b.add_heading("Executive Summary", 1)
    b.add_body(data["summary"], space_after_pt=4)

    b.add_heading("Key Accomplishments", 2)
    for item in data["accomplishments"]:
        b.add_bullet(item)

    b.add_heading("Priorities for Next Reporting Cycle", 2)
    for item in data["priorities"]:
        b.add_numbered_item(item)

    b.add_heading("Workstream Status", 1)
    b.add_body("Current RAG status and weekly commentary for each active delivery stream:", space_after_pt=4)

    status_rows = [data["workstreams"][0]]
    for ws_name, owner, status, comment in data["workstreams"][1:]:
        st_style = STATUS_STYLES[status]
        status_rows.append(
            [
                ws_name,
                owner,
                {
                    "text": status,
                    "bold": True,
                    "align": "center",
                    "fill": st_style["fill"],
                    "color": st_style["color"],
                },
                comment,
            ]
        )

    b.add_table(
        rows_data=status_rows,
        col_widths=[1.45, 1.25, 0.85, 3.55],
        header_rows=1,
        font_size_pt=9.0,
        pad_tb=45,
        pad_lr=65,
        space_after_table_pt=5,
    )

    b.add_heading("Program Milestones", 1)
    b.add_body("Key schedule gates across all four delivery phases are tracked below.", space_after_pt=4)
    b.add_table(
        rows_data=data["milestones"],
        col_widths=[1.55, 2.75, 1.35, 1.45],
        header_rows=1,
        merges=[[2, 0, 3, 1]],
        font_size_pt=9.0,
        pad_tb=45,
        pad_lr=65,
        space_after_table_pt=5,
    )

    b.add_heading("Risk Register", 1)
    b.add_table(
        rows_data=data["risks"],
        col_widths=[0.6, 2.45, 0.85, 3.2],
        header_rows=1,
        caption=data["risks_caption"],
        font_size_pt=9.0,
        pad_tb=45,
        pad_lr=65,
        space_after_table_pt=0,
    )

    b.save(out_dir)


# ---------------------------------------------------------------------------
# Document 5: medical_intake.docx
# ---------------------------------------------------------------------------

def build_medical_intake(out_dir: str) -> None:
    data = {
        "title": "New Patient Medical Intake Form",
        "clinic_line": "Harborview Family Medicine Clinic | 1420 Madison Ave, Suite 400, Seattle, WA 98104 | Tel: (206) 555-0192",
        "patient_details": [
            ("Full Name", "Marcus A. Chen"),
            ("Date of Birth", "September 14, 1982"),
            ("Biological Sex", "Male"),
            ("Phone Number", "(206) 555-0174"),
            ("Email Address", "marcus.chen@example.com"),
            ("Home Address", "742 Cedar Ridge Lane, Bellevue, WA 98004"),
            ("Emergency Contact", "Priya Chen (Spouse) - (206) 555-0188"),
            ("Insurance Provider & ID", "Pacific BlueCross PPO - Policy #PBC-90482716"),
        ],
        # (condition, has_condition, checkbox_kind)
        "medical_history": [
            ("Hypertension (High Blood Pressure)", True, "content_control"),
            ("Type 1 or Type 2 Diabetes", False, "glyph"),
            ("Asthma or Chronic Bronchitis", True, "content_control"),
            ("Coronary Artery Disease", False, "glyph"),
            ("Thyroid Disorder", False, "content_control"),
            ("Seasonal Allergic Rhinitis", True, "glyph"),
            ("Gastroesophageal Reflux (GERD)", False, "content_control"),
            ("Migraine Headaches", True, "glyph"),
            ("Kidney or Liver Disease", False, "content_control"),
            ("Anxiety or Depression", False, "glyph"),
            ("Major Surgery Within Past 10 Years", True, "content_control"),
            ("History of Blood Clots (DVT or PE)", False, "glyph"),
        ],
        "medications": [
            ["Medication", "Dose", "Frequency"],
            ["Lisinopril", "10 mg", "Once daily in the morning"],
            ["Albuterol HFA Inhaler", "90 mcg (2 puffs)", "As needed for shortness of breath"],
            ["Cetirizine Hydrochloride", "10 mg", "Once daily during spring allergy season"],
            ["Sumatriptan", "50 mg", "At migraine onset (maximum 200 mg per day)"],
        ],
        "allergies": [
            "Penicillin - generalized hives and mild facial swelling (moderate allergic reaction).",
            "Natural rubber latex - localized contact dermatitis on hands after glove exposure.",
            "Birch and alder tree pollen - seasonal nasal congestion and ocular itching.",
        ],
        "consent_paragraph": (
            "I certify that the medical history, current medications, and allergy disclosures provided on this form "
            "are accurate and complete to the best of my knowledge. I authorize Harborview Family Medicine Clinic "
            "and its licensed clinicians to perform diagnostic evaluations and administer medically necessary care, "
            "and I understand that my health information is protected under federal HIPAA privacy regulations."
        ),
        "consent_checkbox_text": "I acknowledge receipt of the Clinic Notice of Privacy Practices and consent to treatment.",
        "signature_rows": [
            ["Signature: ____________________________", "Date: ____________________"],
            ["Printed Name: _________________________", "Staff Initials: ____________"],
        ],
    }

    b = TruthDocBuilder("medical_intake.docx", font_name="Calibri", body_pt=9.5)
    set_section_page_layout(
        b.doc.sections[0],
        width_in=8.5,
        height_in=11.0,
        margin_top_in=0.65,
        margin_bottom_in=0.65,
        margin_left_in=0.7,
        margin_right_in=0.7,
    )

    b.add_title(data["title"])
    b.add_body(data["clinic_line"], font_size_pt=9.0, color_rgb=COLOR_MUTED, space_after_pt=6)

    b.add_heading("Patient Information", 1)
    for label, value in data["patient_details"]:
        b.add_label_value_line(label, value, bold_label=True, space_after_pt=1.5)

    b.add_heading("Medical History", 1)
    b.add_body(
        "Indicate whether you have ever been diagnosed with or treated for each condition (check exactly one box per row):",
        space_after_pt=4,
    )

    hist_rows = [
        [
            "Condition",
            {"text": "Yes", "align": "center"},
            {"text": "No", "align": "center"},
        ]
    ]
    for cond, is_yes, cb_kind in data["medical_history"]:
        hist_rows.append(
            [
                cond,
                {"type": "checkbox", "checked": is_yes, "kind": cb_kind},
                {"type": "checkbox", "checked": not is_yes, "kind": cb_kind},
            ]
        )

    b.add_table(
        rows_data=hist_rows,
        col_widths=[5.3, 0.9, 0.9],
        header_rows=1,
        font_size_pt=9.5,
        pad_tb=40,
        pad_lr=70,
        space_after_table_pt=5,
    )

    b.add_heading("Current Medications", 1)
    b.add_body("List all prescription medications, inhalers, and regular over-the-counter drugs.", space_after_pt=4)
    b.add_table(
        rows_data=data["medications"],
        col_widths=[2.2, 1.5, 3.4],
        header_rows=1,
        font_size_pt=9.5,
        pad_tb=42,
        pad_lr=70,
        space_after_table_pt=5,
    )

    b.add_heading("Known Allergies", 1)
    for allergy in data["allergies"]:
        b.add_bullet(allergy)

    b.add_heading("Patient Consent and Acknowledgment", 1)
    b.add_body(data["consent_paragraph"], space_after_pt=4)
    b.add_inline_checkbox_paragraph(
        checked=True,
        kind="content_control",
        text_after=data["consent_checkbox_text"],
    )

    b.add_table(
        rows_data=data["signature_rows"],
        col_widths=[3.75, 3.35],
        header_rows=0,
        borderless=True,
        font_size_pt=9.5,
        pad_tb=65,
        pad_lr=40,
        space_after_table_pt=0,
    )

    b.save(out_dir)


def main() -> None:
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_bench_b.py OUTPUT_DIR\n")
        sys.exit(2)

    out_dir = sys.argv[1]
    os.makedirs(out_dir, exist_ok=True)

    build_travel_itinerary(out_dir)
    build_policy_excerpt(out_dir)
    build_shipping_manifest(out_dir)
    build_project_status(out_dir)
    build_medical_intake(out_dir)


if __name__ == "__main__":
    main()