# Test-document generator written by Google Gemini (Gemini app, Neon model, high thinking) on request for this
# benchmark (prompt: write the .docx files and their ground truth from the same data); reviewed before use (imports:
# python-docx, Pillow, json, standard library; it only writes <name>.docx and <name>.truth.json into OUTPUT_DIR).
# Documents: course_transcript employee_timesheet event_registration incident_report lease_summary 
# Kept unchanged so the documents can be regenerated.
#!/usr/bin/env python3
"""Generate benchmark .docx files and matching .truth.json ground truth files."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import json
import os
import sys
from typing import Any

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"

CHECKBOX_UNCHECKED = "\u2610"
CHECKBOX_CHECKED = "\u2612"

TBLPR_ORDER = [
    "tblStyle",
    "tblpPr",
    "tblOverlap",
    "bidiVisual",
    "tblStyleRowBandSize",
    "tblStyleColBandSize",
    "tblW",
    "jc",
    "tblCellSpacing",
    "tblInd",
    "tblBorders",
    "shd",
    "tblLayout",
    "tblCellMar",
    "tblLook",
]

TCPR_ORDER = [
    "cnfStyle",
    "tcW",
    "gridSpan",
    "hMerge",
    "vMerge",
    "tcBorders",
    "shd",
    "noWrap",
    "tcMar",
    "textDirection",
    "tcFitText",
    "vAlign",
    "hideMark",
]

TRPR_ORDER = [
    "cnfStyle",
    "divId",
    "gridBefore",
    "gridAfter",
    "wBefore",
    "wAfter",
    "cantSplit",
    "trHeight",
    "tblHeader",
    "tblCellSpacing",
    "jc",
    "hidden",
]

ALIGN_MAP = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
}


def _insert_ordered(parent: Any, new_elm: Any, order: list[str]) -> None:
    """Replace or insert a w:* child element into parent respecting OOXML schema order."""
    tag_local = new_elm.tag.split("}", 1)[-1]
    existing = parent.find(qn(f"w:{tag_local}"))
    if existing is not None:
        parent.remove(existing)
    if tag_local not in order:
        parent.append(new_elm)
        return
    target_idx = order.index(tag_local)
    for child in list(parent):
        child_local = child.tag.split("}", 1)[-1]
        if child_local in order and order.index(child_local) > target_idx:
            child.addprevious(new_elm)
            return
    parent.append(new_elm)


def _set_run_font(
    run: Any,
    font_name: str,
    size_pt: float | None = None,
    bold: bool | None = None,
    italic: bool | None = None,
    color_hex: str | None = None,
) -> None:
    run.font.name = font_name
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)
    rFonts.set(qn("w:cs"), font_name)
    if size_pt is not None:
        run.font.size = Pt(size_pt)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color_hex is not None:
        run.font.color.rgb = RGBColor.from_string(color_hex)


def _set_style_font(doc: docx.Document, style_name: str, font_name: str, size_pt: float | None = None, color_hex: str | None = None) -> None:
    if style_name not in doc.styles:
        return
    style = doc.styles[style_name]
    style.font.name = font_name
    rPr = style._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    rFonts.set(qn("w:ascii"), font_name)
    rFonts.set(qn("w:hAnsi"), font_name)
    rFonts.set(qn("w:cs"), font_name)
    if size_pt is not None:
        style.font.size = Pt(size_pt)
    if color_hex is not None:
        style.font.color.rgb = RGBColor.from_string(color_hex)


def _set_paragraph_bottom_border(paragraph: Any, color_hex: str = "BFBFBF", sz: int = 6) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    pBdr = parse_xml(
        f'<w:pBdr xmlns:w="{W_NS}">'
        f'  <w:bottom w:val="single" w:sz="{sz}" w:space="4" w:color="{color_hex}"/>'
        f"</w:pBdr>"
    )
    existing = pPr.find(qn("w:pBdr"))
    if existing is not None:
        pPr.remove(existing)
    pPr.append(pBdr)


def _append_complex_field(
    paragraph: Any,
    instr: str,
    cached_text: str,
    font_name: str,
    size_pt: float = 9.0,
    color_hex: str = "595959",
) -> None:
    sz_half = int(round(size_pt * 2))
    rpr_xml = (
        f"<w:rPr>"
        f'  <w:rFonts w:ascii="{font_name}" w:hAnsi="{font_name}" w:cs="{font_name}"/>'
        f'  <w:color w:val="{color_hex}"/>'
        f'  <w:sz w:val="{sz_half}"/>'
        f'  <w:szCs w:val="{sz_half}"/>'
        f"</w:rPr>"
    )
    parts = [
        f'<w:r xmlns:w="{W_NS}">{rpr_xml}<w:fldChar w:fldCharType="begin"/></w:r>',
        f'<w:r xmlns:w="{W_NS}">{rpr_xml}<w:instrText xml:space="preserve"> {instr} </w:instrText></w:r>',
        f'<w:r xmlns:w="{W_NS}">{rpr_xml}<w:fldChar w:fldCharType="separate"/></w:r>',
        f'<w:r xmlns:w="{W_NS}">{rpr_xml}<w:t>{cached_text}</w:t></w:r>',
        f'<w:r xmlns:w="{W_NS}">{rpr_xml}<w:fldChar w:fldCharType="end"/></w:r>',
    ]
    for xml_str in parts:
        paragraph._p.append(parse_xml(xml_str))


def _append_checkbox_sdt(paragraph: Any, checked: bool, sdt_id: int, size_pt: float = 11.0) -> None:
    checked_val = "1" if checked else "0"
    glyph = CHECKBOX_CHECKED if checked else CHECKBOX_UNCHECKED
    sz_half = int(round(size_pt * 2))
    sdt_xml = (
        f'<w:sdt xmlns:w="{W_NS}" xmlns:w14="{W14_NS}">'
        f"  <w:sdtPr>"
        f'    <w:id w:val="{sdt_id}"/>'
        f"    <w14:checkbox>"
        f'      <w14:checked w14:val="{checked_val}"/>'
        f'      <w14:checkedState w14:val="2612" w14:font="MS Gothic"/>'
        f'      <w14:uncheckedState w14:val="2610" w14:font="MS Gothic"/>'
        f"    </w14:checkbox>"
        f"  </w:sdtPr>"
        f"  <w:sdtContent>"
        f"    <w:r>"
        f"      <w:rPr>"
        f'        <w:rFonts w:ascii="MS Gothic" w:eastAsia="MS Gothic" w:hAnsi="MS Gothic" w:hint="eastAsia"/>'
        f'        <w:sz w:val="{sz_half}"/>'
        f'        <w:szCs w:val="{sz_half}"/>'
        f"      </w:rPr>"
        f"      <w:t>{glyph}</w:t>"
        f"    </w:r>"
        f"  </w:sdtContent>"
        f"</w:sdt>"
    )
    paragraph._p.append(parse_xml(sdt_xml))


def _add_custom_multilevel_numbering(doc: docx.Document) -> int:
    """Insert a custom two-level numbering definition (level 0 '1.', level 1 '(a)')."""
    numbering = doc.part.numbering_part._element
    existing_abs = [
        int(el.get(qn("w:abstractNumId")))
        for el in numbering.findall(qn("w:abstractNum"))
        if el.get(qn("w:abstractNumId")) is not None
    ]
    existing_nums = [
        int(el.get(qn("w:numId")))
        for el in numbering.findall(qn("w:num"))
        if el.get(qn("w:numId")) is not None
    ]
    abs_id = (max(existing_abs) + 1) if existing_abs else 100
    num_id = (max(existing_nums) + 1) if existing_nums else 100

    abstract_xml = (
        f'<w:abstractNum xmlns:w="{W_NS}" w:abstractNumId="{abs_id}">'
        f'  <w:multiLevelType w:val="multilevel"/>'
        f'  <w:lvl w:ilvl="0">'
        f'    <w:start w:val="1"/>'
        f'    <w:numFmt w:val="decimal"/>'
        f'    <w:lvlText w:val="%1."/>'
        f'    <w:lvlJc w:val="left"/>'
        f"    <w:pPr>"
        f'      <w:ind w:left="360" w:hanging="360"/>'
        f"    </w:pPr>"
        f"  </w:lvl>"
        f'  <w:lvl w:ilvl="1">'
        f'    <w:start w:val="1"/>'
        f'    <w:numFmt w:val="lowerLetter"/>'
        f'    <w:lvlRestart w:val="1"/>'
        f'    <w:lvlText w:val="(%2)"/>'
        f'    <w:lvlJc w:val="left"/>'
        f"    <w:pPr>"
        f'      <w:ind w:left="720" w:hanging="360"/>'
        f"    </w:pPr>"
        f"  </w:lvl>"
        f"</w:abstractNum>"
    )
    num_xml = (
        f'<w:num xmlns:w="{W_NS}" w:numId="{num_id}">'
        f'  <w:abstractNumId w:val="{abs_id}"/>'
        f"</w:num>"
    )
    abstract_elm = parse_xml(abstract_xml)
    num_elm = parse_xml(num_xml)

    first_num = numbering.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(abstract_elm)
    else:
        numbering.append(abstract_elm)
    numbering.append(num_elm)
    return num_id


def _apply_num_pr(paragraph: Any, num_id: int, level: int) -> None:
    pPr = paragraph._p.get_or_add_pPr()
    num_pr = parse_xml(
        f'<w:numPr xmlns:w="{W_NS}">'
        f'  <w:ilvl w:val="{level}"/>'
        f'  <w:numId w:val="{num_id}"/>'
        f"</w:numPr>"
    )
    existing = pPr.find(qn("w:numPr"))
    if existing is not None:
        pPr.remove(existing)
    pStyle = pPr.find(qn("w:pStyle"))
    if pStyle is not None:
        pStyle.addnext(num_pr)
    else:
        pPr.insert(0, num_pr)


def _set_table_borders_none(table: Any) -> None:
    tblPr = table._tbl.tblPr
    borders = parse_xml(
        f'<w:tblBorders xmlns:w="{W_NS}">'
        f'  <w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'  <w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'  <w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'  <w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'  <w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f'  <w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        f"</w:tblBorders>"
    )
    _insert_ordered(tblPr, borders, TBLPR_ORDER)


def _set_table_cell_margins(table: Any, top: int = 60, bottom: int = 60, left: int = 100, right: int = 100) -> None:
    tblPr = table._tbl.tblPr
    mar = parse_xml(
        f'<w:tblCellMar xmlns:w="{W_NS}">'
        f'  <w:top w:w="{top}" w:type="dxa"/>'
        f'  <w:left w:w="{left}" w:type="dxa"/>'
        f'  <w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'  <w:right w:w="{right}" w:type="dxa"/>'
        f"</w:tblCellMar>"
    )
    _insert_ordered(tblPr, mar, TBLPR_ORDER)


def _set_table_widths(table: Any, col_widths_in: list[float]) -> list[int]:
    twips = [int(round(w * 1440)) for w in col_widths_in]
    total_twips = sum(twips)
    tblPr = table._tbl.tblPr
    tblW = parse_xml(f'<w:tblW xmlns:w="{W_NS}" w:w="{total_twips}" w:type="dxa"/>')
    tblLayout = parse_xml(f'<w:tblLayout xmlns:w="{W_NS}" w:type="fixed"/>')
    _insert_ordered(tblPr, tblW, TBLPR_ORDER)
    _insert_ordered(tblPr, tblLayout, TBLPR_ORDER)

    tblGrid = table._tbl.tblGrid
    if tblGrid is not None:
        for child in list(tblGrid):
            tblGrid.remove(child)
        for w in twips:
            gridCol = OxmlElement("w:gridCol")
            gridCol.set(qn("w:w"), str(w))
            tblGrid.append(gridCol)
    return twips


def _set_cell_width(cell: Any, width_twips: int) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcW = parse_xml(f'<w:tcW xmlns:w="{W_NS}" w:w="{width_twips}" w:type="dxa"/>')
    _insert_ordered(tcPr, tcW, TCPR_ORDER)


def _set_cell_shading(cell: Any, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(f'<w:shd xmlns:w="{W_NS}" w:val="clear" w:color="auto" w:fill="{fill_hex}"/>')
    _insert_ordered(tcPr, shd, TCPR_ORDER)


def _set_row_flags(row: Any, is_header: bool = False, cant_split: bool = True) -> None:
    trPr = row._tr.get_or_add_trPr()
    if cant_split:
        _insert_ordered(trPr, parse_xml(f'<w:cantSplit xmlns:w="{W_NS}"/>'), TRPR_ORDER)
    if is_header:
        _insert_ordered(trPr, parse_xml(f'<w:tblHeader xmlns:w="{W_NS}"/>'), TRPR_ORDER)


def _strip_checkbox_glyphs(text: str) -> str:
    return text.replace(CHECKBOX_CHECKED, "").replace(CHECKBOX_UNCHECKED, "").strip()


class DocBuilder:
    """Simultaneously builds a .docx document and its matching ground-truth structure."""

    def __init__(
        self,
        filename: str,
        font_name: str,
        body_size_pt: float = 10.5,
        page_size: str = "letter",
        margins_in: tuple[float, float, float, float] = (0.75, 0.75, 0.75, 0.75),
    ) -> None:
        self.filename = filename
        self.font_name = font_name
        self.body_size_pt = body_size_pt
        self.doc = docx.Document()
        self._sdt_counter = 100000
        self._list_number_counter = 0

        section = self.doc.sections[0]
        if page_size == "a4":
            section.page_width = Inches(8.27)
            section.page_height = Inches(11.69)
        else:
            section.page_width = Inches(8.5)
            section.page_height = Inches(11.0)
        top, bottom, left, right = margins_in
        section.top_margin = Inches(top)
        section.bottom_margin = Inches(bottom)
        section.left_margin = Inches(left)
        section.right_margin = Inches(right)
        section.header_distance = Inches(0.35)
        section.footer_distance = Inches(0.35)

        _set_style_font(self.doc, "Normal", font_name, body_size_pt, "1F1F1F")
        _set_style_font(self.doc, "Title", font_name, 18.0, "1B365D")
        _set_style_font(self.doc, "Heading 1", font_name, 13.0, "1B365D")
        _set_style_font(self.doc, "Heading 2", font_name, 11.5, "2F5597")
        _set_style_font(self.doc, "List Bullet", font_name, body_size_pt, "1F1F1F")
        _set_style_font(self.doc, "List Number", font_name, body_size_pt, "1F1F1F")

        self.truth: dict[str, Any] = {
            "document": filename,
            "headings": [],
            "list_items": [],
            "tables": [],
            "checkboxes": [],
        }

    def set_header(self, primary_line: str, secondary_line: str | None = None) -> None:
        header = self.doc.sections[0].header
        p = header.paragraphs[0]
        p.text = ""
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(2)
        r1 = p.add_run(primary_line)
        _set_run_font(r1, self.font_name, 10.0, bold=True, color_hex="1B365D")
        if secondary_line:
            p2 = header.add_paragraph()
            p2.paragraph_format.space_before = Pt(0)
            p2.paragraph_format.space_after = Pt(4)
            r2 = p2.add_run(secondary_line)
            _set_run_font(r2, self.font_name, 8.5, bold=False, color_hex="595959")
            _set_paragraph_bottom_border(p2, "BFBFBF", sz=4)
        else:
            _set_paragraph_bottom_border(p, "BFBFBF", sz=4)

    def set_footer_page_of(self, cached_page: str = "1", cached_total: str = "2") -> None:
        footer = self.doc.sections[0].footer
        p = footer.paragraphs[0]
        p.text = ""
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r_pre = p.add_run("Page ")
        _set_run_font(r_pre, self.font_name, 9.0, color_hex="595959")
        _append_complex_field(p, "PAGE", cached_page, self.font_name, 9.0, "595959")
        r_mid = p.add_run(" of ")
        _set_run_font(r_mid, self.font_name, 9.0, color_hex="595959")
        _append_complex_field(p, "NUMPAGES", cached_total, self.font_name, 9.0, "595959")

    def set_footer_page_only(self, prefix: str = "Page ", cached_page: str = "1") -> None:
        footer = self.doc.sections[0].footer
        p = footer.paragraphs[0]
        p.text = ""
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        if prefix:
            r_pre = p.add_run(prefix)
            _set_run_font(r_pre, self.font_name, 9.0, color_hex="595959")
        _append_complex_field(p, "PAGE", cached_page, self.font_name, 9.0, "595959")

    def add_title(self, text: str) -> None:
        p = self.doc.add_paragraph(style="Title")
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.keep_with_next = True
        r = p.add_run(text)
        _set_run_font(r, self.font_name, 18.0, bold=True, color_hex="1B365D")
        self.truth["headings"].append({"text": text, "level": 0})

    def add_heading(self, text: str, level: int = 1) -> None:
        style_name = "Heading 1" if level == 1 else "Heading 2"
        p = self.doc.add_paragraph(style=style_name)
        p.paragraph_format.space_before = Pt(11 if level == 1 else 8)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.keep_with_next = True
        size = 13.0 if level == 1 else 11.5
        color = "1B365D" if level == 1 else "2F5597"
        r = p.add_run(text)
        _set_run_font(r, self.font_name, size, bold=True, color_hex=color)
        self.truth["headings"].append({"text": text, "level": level})

    def add_bold_section_label(self, text: str) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.keep_with_next = True
        r = p.add_run(text)
        _set_run_font(r, self.font_name, self.body_size_pt + 0.5, bold=True, color_hex="1B365D")
        self.truth["headings"].append({"text": text, "level": 1})

    def add_paragraph(
        self,
        text: str,
        size_pt: float | None = None,
        italic: bool = False,
        color_hex: str = "1F1F1F",
        space_before: float = 0.0,
        space_after: float = 5.0,
        keep_with_next: bool = False,
    ) -> Any:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(space_before)
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.keep_with_next = keep_with_next
        r = p.add_run(text)
        _set_run_font(r, self.font_name, size_pt or self.body_size_pt, bold=False, italic=italic, color_hex=color_hex)
        return p

    def add_label_value_line(self, label: str, value: str) -> None:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(2.5)
        r_label = p.add_run(f"{label}: ")
        _set_run_font(r_label, self.font_name, self.body_size_pt, bold=True, color_hex="1F1F1F")
        r_val = p.add_run(value)
        _set_run_font(r_val, self.font_name, self.body_size_pt, bold=False, color_hex="1F1F1F")

    def add_bullet_list(self, items: list[str]) -> None:
        for text in items:
            p = self.doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(3)
            r = p.add_run(text)
            _set_run_font(r, self.font_name, self.body_size_pt, color_hex="1F1F1F")
            self.truth["list_items"].append({"text": text, "label": None})

    def add_numbered_list(self, items: list[str]) -> None:
        for text in items:
            self._list_number_counter += 1
            label = f"{self._list_number_counter}."
            p = self.doc.add_paragraph(style="List Number")
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(3)
            r = p.add_run(text)
            _set_run_font(r, self.font_name, self.body_size_pt, color_hex="1F1F1F")
            self.truth["list_items"].append({"text": text, "label": label})

    def add_custom_multilevel_clauses(self, clauses: list[dict[str, Any]]) -> None:
        """Render a two-level numbered list (level 0 '1.', level 1 '(a)') via custom numbering."""
        num_id = _add_custom_multilevel_numbering(self.doc)
        lvl0 = 0
        for clause in clauses:
            lvl0 += 1
            text0 = clause["text"]
            p0 = self.doc.add_paragraph()
            _apply_num_pr(p0, num_id, 0)
            p0.paragraph_format.space_before = Pt(4)
            p0.paragraph_format.space_after = Pt(2.5)
            r0 = p0.add_run(text0)
            _set_run_font(r0, self.font_name, self.body_size_pt, color_hex="1F1F1F")
            self.truth["list_items"].append({"text": text0, "label": f"{lvl0}."})

            lvl1 = 0
            for sub_text in clause.get("subclauses", []):
                lvl1 += 1
                sub_label = f"({chr(ord('a') + lvl1 - 1)})"
                p1 = self.doc.add_paragraph()
                _apply_num_pr(p1, num_id, 1)
                p1.paragraph_format.space_before = Pt(0)
                p1.paragraph_format.space_after = Pt(2.5)
                r1 = p1.add_run(sub_text)
                _set_run_font(r1, self.font_name, self.body_size_pt, color_hex="1F1F1F")
                self.truth["list_items"].append({"text": sub_text, "label": sub_label})

    def add_table(
        self,
        rows_spec: list[list[Any]],
        col_widths_in: list[float],
        header_rows: int = 1,
        caption: str | None = None,
        style: str | None = "Table Grid",
        borderless: bool = False,
        font_size_pt: float | None = None,
        cell_pad_v: int = 55,
        cell_pad_h: int = 90,
        repeat_header: bool = True,
    ) -> None:
        """Build a Word table and record its exact grid, merges, and checkboxes in truth.

        Each item in rows_spec[r] is either:
          - None (covered by a merge whose top-left appeared earlier)
          - str (plain cell text)
          - dict with optional keys:
              text (str), paragraphs (list[str]), bold (bool), italic (bool),
              align ("left"|"center"|"right"), fill (hex str), color (hex str),
              colspan (int), rowspan (int),
              checkbox ({"checked": bool, "kind": "glyph"|"content_control"})
        """
        if caption is not None:
            self.add_paragraph(
                caption,
                size_pt=self.body_size_pt - 0.5,
                italic=True,
                color_hex="404040",
                space_before=4.0,
                space_after=3.0,
                keep_with_next=True,
            )

        n_rows = len(rows_spec)
        n_cols = len(col_widths_in)
        tbl = self.doc.add_table(rows=n_rows, cols=n_cols)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.autofit = False

        if style and not borderless:
            tbl.style = style
        if borderless:
            _set_table_borders_none(tbl)

        col_twips = _set_table_widths(tbl, col_widths_in)
        _set_table_cell_margins(tbl, top=cell_pad_v, bottom=cell_pad_v, left=cell_pad_h, right=cell_pad_h)

        # Normalize cell specs onto the full n_rows x n_cols logical grid.
        normalized: list[list[dict[str, Any] | None]] = [[None] * n_cols for _ in range(n_rows)]
        occupied = [[False] * n_cols for _ in range(n_rows)]
        merges: list[list[int]] = []

        for r_idx, raw_row in enumerate(rows_spec):
            c_idx = 0
            for item in raw_row:
                while c_idx < n_cols and occupied[r_idx][c_idx]:
                    c_idx += 1
                if item is None:
                    c_idx += 1
                    continue
                if isinstance(item, str):
                    spec: dict[str, Any] = {"text": item}
                else:
                    spec = dict(item)
                rs = int(spec.get("rowspan", 1))
                cs = int(spec.get("colspan", 1))
                if r_idx + rs > n_rows or c_idx + cs > n_cols:
                    raise ValueError(f"Merge out of bounds at ({r_idx}, {c_idx}) span ({rs}, {cs})")
                for dr in range(rs):
                    for dc in range(cs):
                        if occupied[r_idx + dr][c_idx + dc]:
                            raise ValueError(f"Overlapping merge at ({r_idx + dr}, {c_idx + dc})")
                        occupied[r_idx + dr][c_idx + dc] = True
                normalized[r_idx][c_idx] = spec
                if rs > 1 or cs > 1:
                    merges.append([r_idx, c_idx, rs, cs])
                c_idx += cs

        # Execute Word merges before writing cell content.
        for r0, c0, rs, cs in merges:
            tbl.cell(r0, c0).merge(tbl.cell(r0 + rs - 1, c0 + cs - 1))

        # Apply row flags (cantSplit + tblHeader on leading header rows).
        for r_idx in range(n_rows):
            is_hdr = repeat_header and (r_idx < header_rows)
            _set_row_flags(tbl.rows[r_idx], is_header=is_hdr, cant_split=True)

        cell_size = font_size_pt if font_size_pt is not None else (self.body_size_pt - 0.5)
        truth_cells: list[list[str | None]] = [[None] * n_cols for _ in range(n_rows)]

        for r_idx in range(n_rows):
            for c_idx in range(n_cols):
                spec = normalized[r_idx][c_idx]
                if spec is None:
                    truth_cells[r_idx][c_idx] = None
                    continue

                rs = int(spec.get("rowspan", 1))
                cs = int(spec.get("colspan", 1))
                cell = tbl.cell(r_idx, c_idx)
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER

                span_width = sum(col_twips[c_idx : c_idx + cs])
                for dr in range(rs):
                    _set_cell_width(tbl.cell(r_idx + dr, c_idx), span_width)

                fill = spec.get("fill")
                if fill is None and r_idx < header_rows:
                    fill = "D9E2F3"
                if fill:
                    _set_cell_shading(cell, fill)

                is_bold = bool(spec.get("bold", r_idx < header_rows))
                is_italic = bool(spec.get("italic", False))
                color_hex = spec.get("color", "1F1F1F")
                align_key = spec.get("align", "left")
                alignment = ALIGN_MAP[align_key]

                paragraphs_list: list[str]
                if "paragraphs" in spec:
                    paragraphs_list = list(spec["paragraphs"])
                else:
                    paragraphs_list = [spec.get("text", "")]

                checkbox = spec.get("checkbox")
                p = cell.paragraphs[0]
                p.text = ""
                p.alignment = alignment
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)

                recorded_paras: list[str] = []
                if checkbox is not None:
                    checked = bool(checkbox["checked"])
                    kind = checkbox["kind"]
                    self.truth["checkboxes"].append(
                        {"checked": checked, "in_table": True, "kind": kind}
                    )
                    first_text = paragraphs_list[0] if paragraphs_list else ""
                    if kind == "content_control":
                        self._sdt_counter += 1
                        _append_checkbox_sdt(p, checked=checked, sdt_id=self._sdt_counter, size_pt=cell_size + 1.0)
                        if first_text:
                            run_txt = p.add_run(" " + first_text)
                            _set_run_font(run_txt, self.font_name, cell_size, bold=is_bold, italic=is_italic, color_hex=color_hex)
                    elif kind == "glyph":
                        glyph = CHECKBOX_CHECKED if checked else CHECKBOX_UNCHECKED
                        run_g = p.add_run(glyph)
                        _set_run_font(run_g, "MS Gothic", cell_size + 0.5, bold=False, color_hex="1F1F1F")
                        if first_text:
                            run_txt = p.add_run(" " + first_text)
                            _set_run_font(run_txt, self.font_name, cell_size, bold=is_bold, italic=is_italic, color_hex=color_hex)
                    else:
                        raise ValueError(f"Unknown checkbox kind: {kind}")

                    cleaned = _strip_checkbox_glyphs(first_text)
                    if cleaned:
                        recorded_paras.append(cleaned)
                    extra_paras = paragraphs_list[1:]
                else:
                    first_text = paragraphs_list[0] if paragraphs_list else ""
                    if first_text:
                        run_txt = p.add_run(first_text)
                        _set_run_font(run_txt, self.font_name, cell_size, bold=is_bold, italic=is_italic, color_hex=color_hex)
                    cleaned = _strip_checkbox_glyphs(first_text)
                    if cleaned:
                        recorded_paras.append(cleaned)
                    extra_paras = paragraphs_list[1:]

                for extra in extra_paras:
                    pe = cell.add_paragraph()
                    pe.alignment = alignment
                    pe.paragraph_format.space_before = Pt(1)
                    pe.paragraph_format.space_after = Pt(0)
                    re_txt = pe.add_run(extra)
                    _set_run_font(re_txt, self.font_name, cell_size, bold=is_bold, italic=is_italic, color_hex=color_hex)
                    cleaned_extra = _strip_checkbox_glyphs(extra)
                    if cleaned_extra:
                        recorded_paras.append(cleaned_extra)

                truth_cells[r_idx][c_idx] = " ".join(recorded_paras) if recorded_paras else ""

        self.truth["tables"].append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": merges,
            }
        )

    def save(self, output_dir: str) -> None:
        base = self.filename[:-5] if self.filename.endswith(".docx") else self.filename
        docx_path = os.path.join(output_dir, f"{base}.docx")
        truth_path = os.path.join(output_dir, f"{base}.truth.json")
        self.doc.save(docx_path)
        with open(truth_path, "w", encoding="utf-8") as fh:
            json.dump(self.truth, fh, ensure_ascii=False, indent=1)


def _minutes_between(start_hhmm: str, end_hhmm: str) -> int:
    sh, sm = (int(x) for x in start_hhmm.split(":"))
    eh, em = (int(x) for x in end_hhmm.split(":"))
    return (eh * 60 + em) - (sh * 60 + sm)


def _fmt_money(val: Decimal) -> str:
    q = val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if q < 0:
        return f"-${abs(q):,.2f}"
    return f"${q:,.2f}"


# ---------------------------------------------------------------------------
# 1. employee_timesheet.docx
# ---------------------------------------------------------------------------
def build_employee_timesheet(output_dir: str) -> None:
    data = {
        "title": "Biweekly Employee Timesheet",
        "subtitle": "Pay Period: March 2, 2026 to March 15, 2026 | Northstar Engineering Solutions LLC",
        "employee_details": [
            ("Employee Name", "Hannah Morales", "Employee ID", "EMP-4821"),
            ("Department", "Cloud Infrastructure", "Manager", "David Chen"),
            ("Work Location", "Seattle, WA (Hybrid)", "Pay Frequency", "Biweekly"),
            ("Standard Schedule", "40.0 hrs / week", "Submission Date", "2026-03-16"),
        ],
        "weeks": [
            (
                "Week 1",
                [
                    ("2026-03-02", "Mon", "08:30", "17:00", 30, "INF-204"),
                    ("2026-03-03", "Tue", "08:30", "17:30", 30, "INF-204"),
                    ("2026-03-04", "Wed", "09:00", "17:30", 30, "INF-204"),
                    ("2026-03-05", "Thu", "08:30", "17:00", 30, "SEC-118"),
                    ("2026-03-06", "Fri", "08:30", "16:30", 30, "SEC-118"),
                ],
            ),
            (
                "Week 2",
                [
                    ("2026-03-09", "Mon", "08:30", "17:00", 30, "INF-204"),
                    ("2026-03-10", "Tue", "08:30", "17:00", 30, "INF-204"),
                    ("2026-03-11", "Wed", "08:30", "17:30", 30, "MIG-310"),
                    ("2026-03-12", "Thu", "08:30", "17:00", 30, "MIG-310"),
                    ("2026-03-13", "Fri", "08:30", "16:30", 30, "MIG-310"),
                    ("2026-03-14", "Sat", "09:00", "11:30", 0, "MIG-310"),
                ],
            ),
        ],
        "approvals": [
            ("Approved by manager", True, "David Chen", "2026-03-16"),
            ("Overtime pre-approved", True, "David Chen", "2026-03-13"),
            ("Project codes verified", True, "Priya Nair", "2026-03-16"),
            ("Payroll adjustment required", False, "Payroll Operations", "Pending"),
        ],
        "signature_lines": [
            "Employee Signature: ____________________________     Date: 2026-03-16",
            "Manager Signature:  ____________________________     Date: 2026-03-16",
        ],
    }

    b = DocBuilder("employee_timesheet.docx", font_name="Calibri", body_size_pt=10.5)
    b.add_title(data["title"])
    b.add_paragraph(data["subtitle"], size_pt=9.5, color_hex="595959", space_after=8.0)

    # Borderless employee details label/value table
    emp_rows = []
    for k1, v1, k2, v2 in data["employee_details"]:
        emp_rows.append(
            [
                {"text": k1, "bold": True, "color": "1B365D"},
                {"text": v1},
                {"text": k2, "bold": True, "color": "1B365D"},
                {"text": v2},
            ]
        )
    b.add_table(
        emp_rows,
        col_widths_in=[1.45, 2.15, 1.45, 1.95],
        header_rows=0,
        caption=None,
        borderless=True,
        cell_pad_v=40,
        cell_pad_h=60,
    )

    b.add_heading("Daily Time Log", level=1)

    ts_rows: list[list[Any]] = [
        [
            {"text": "Date", "bold": True},
            {"text": "Day", "bold": True},
            {"text": "Start", "bold": True, "align": "center"},
            {"text": "End", "bold": True, "align": "center"},
            {"text": "Break (min)", "bold": True, "align": "right"},
            {"text": "Hours", "bold": True, "align": "right"},
            {"text": "Project code", "bold": True},
        ]
    ]
    total_hours = Decimal("0.00")
    for week_label, entries in data["weeks"]:
        ts_rows.append(
            [{"text": week_label, "colspan": 7, "bold": True, "fill": "F2F2F2", "color": "1B365D"}]
        )
        for dt, day, start, end, brk_min, proj in entries:
            worked_min = _minutes_between(start, end) - brk_min
            hrs = (Decimal(worked_min) / Decimal(60)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            total_hours += hrs
            ts_rows.append(
                [
                    dt,
                    day,
                    {"text": start, "align": "center"},
                    {"text": end, "align": "center"},
                    {"text": str(brk_min), "align": "right"},
                    {"text": f"{hrs:.2f}", "align": "right"},
                    proj,
                ]
            )

    ts_rows.append(
        [
            {"text": "Total Hours (Two-Week Period)", "colspan": 5, "bold": True, "align": "right", "fill": "E9EDF4"},
            {"text": f"{total_hours:.2f}", "bold": True, "align": "right", "fill": "E9EDF4"},
            {"text": "", "fill": "E9EDF4"},
        ]
    )

    b.add_table(
        ts_rows,
        col_widths_in=[1.05, 0.70, 0.80, 0.80, 1.00, 0.90, 1.75],
        header_rows=1,
        caption="Table 1: Biweekly Hours Worked by Project Code",
        style="Table Grid",
        cell_pad_v=50,
    )

    b.add_heading("Approvals and Verification", level=1)
    appr_rows: list[list[Any]] = [
        [
            {"text": "Approval Item", "bold": True},
            {"text": "Reviewer", "bold": True},
            {"text": "Date", "bold": True, "align": "center"},
        ]
    ]
    for label, checked, reviewer, dt in data["approvals"]:
        appr_rows.append(
            [
                {"text": label, "checkbox": {"checked": checked, "kind": "glyph"}},
                reviewer,
                {"text": dt, "align": "center"},
            ]
        )
    b.add_table(
        appr_rows,
        col_widths_in=[3.50, 2.10, 1.40],
        header_rows=1,
        caption="Table 2: Manager and Payroll Verification Checklist",
        style="Table Grid",
        cell_pad_v=55,
    )

    b.add_bold_section_label("Employee and Manager Signatures")
    b.add_paragraph(
        "I certify that the hours reported above are accurate and represent actual time worked during the specified pay period.",
        size_pt=9.5,
        color_hex="404040",
        space_after=10.0,
    )
    for line in data["signature_lines"]:
        b.add_paragraph(line, space_before=6.0, space_after=8.0)

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 2. event_registration.docx
# ---------------------------------------------------------------------------
def build_event_registration(output_dir: str) -> None:
    data = {
        "title": "2026 Pacific Cloud & Data Summit — Attendee Registration",
        "subtitle": "Confirmation Reference: PCDS-2026-09412 | October 14–15, 2026 | Portland Convention Center, Portland, OR",
        "attendee_details": [
            ("Full Name", "Claire Lindholm"),
            ("Job Title", "Principal Data Architect"),
            ("Organization", "Cascadia FinTech Group"),
            ("Email Address", "c.lindholm@cascadiafintech.example"),
            ("Phone Number", "(503) 555-0194"),
            ("Badge Tier", "Full Access Conference Pass"),
            ("Emergency Contact", "Martin Lindholm — (503) 555-0148"),
        ],
        "sessions": [
            ("Keynote: Lakehouse Architecture at Petabyte Scale", "Day 1, 09:00–10:15", "Grand Ballroom", True),
            ("Zero-Downtime PostgreSQL Partitioning Workshop", "Day 1, 10:45–12:15", "Room 204B", True),
            ("Real-Time Fraud Detection with Streaming SQL", "Day 1, 13:30–14:45", "Room 108A", False),
            ("Evaluating Document Extraction Pipelines in Production", "Day 1, 15:15–16:30", "Room 204B", True),
            ("FinOps Governance for Multi-Region Workloads", "Day 2, 09:00–10:15", "Room 112C", False),
            ("Zero-Trust Identity and Key Rotation Patterns", "Day 2, 10:45–12:00", "Room 108A", True),
            ("Hands-On Lab: Automated Schema Drift Testing", "Day 2, 13:30–15:00", "Lab 301", True),
            ("Closing Panel: Engineering Leadership in 2027", "Day 2, 15:30–16:45", "Grand Ballroom", False),
        ],
        "dietary_items": [
            "Vegetarian lunch options requested for both conference days.",
            "Strict peanut and tree-nut allergy; no nut oils in meal preparation.",
            "Dairy-free oat milk alternative preferred for morning coffee service.",
            "Standard auditorium seating requested; no mobility or audio-loop accommodations needed.",
        ],
        "fees": [
            ("Full Access Conference Pass (Early Bird)", 1, Decimal("895.00")),
            ("Hands-On Lab Add-On (Automated Schema Drift)", 1, Decimal("175.00")),
            ("Evening Networking Reception Ticket", 1, Decimal("85.00")),
            ("Group Registration Discount (10% on Pass)", 1, Decimal("-89.50")),
        ],
        "terms": [
            "Full payment is due within 15 business days of registration confirmation or prior to badge pickup, whichever occurs first.",
            "Cancellations submitted in writing at least 30 days before the event receive a full refund less a $50.00 administrative fee.",
            "Substitutions to another attendee within the same organization are permitted at no charge up to 48 hours before check-in.",
            "Workshop seating is guaranteed only for sessions marked as attended and paid in full prior to September 30, 2026.",
            "All attendees agree to observe the Pacific Cloud & Data Summit Code of Conduct across conference venues and official receptions.",
            "Event organizers reserve the right to adjust session rooms or speaker schedules and will notify registered attendees by email.",
        ],
    }

    b = DocBuilder(
        "event_registration.docx",
        font_name="Calibri",
        body_size_pt=10.5,
        margins_in=(0.8, 0.8, 0.85, 0.85),
    )
    b.set_footer_page_of(cached_page="1", cached_total="2")

    b.add_title(data["title"])
    b.add_paragraph(data["subtitle"], size_pt=9.5, color_hex="595959", space_after=8.0)

    b.add_heading("Attendee Details", level=1)
    for label, value in data["attendee_details"]:
        b.add_label_value_line(label, value)

    b.add_heading("Session Selection", level=1)
    b.add_paragraph(
        "Confirm breakout session attendance below. Seats in hands-on labs are reserved in order of confirmed registration.",
        space_after=4.0,
    )

    sess_rows: list[list[Any]] = [
        [
            {"text": "Session", "bold": True},
            {"text": "Time", "bold": True},
            {"text": "Room", "bold": True},
            {"text": "Attend", "bold": True, "align": "center"},
        ]
    ]
    for title, time_slot, room, attend in data["sessions"]:
        sess_rows.append(
            [
                title,
                time_slot,
                room,
                {
                    "text": "",
                    "align": "center",
                    "checkbox": {"checked": attend, "kind": "content_control"},
                },
            ]
        )
    b.add_table(
        sess_rows,
        col_widths_in=[3.20, 1.50, 1.25, 0.85],
        header_rows=1,
        caption="Table 1: Breakout Session Schedule and Attendance Selection",
        style="Table Grid",
        cell_pad_v=50,
    )

    b.add_heading("Dietary Requirements", level=1)
    b.add_bullet_list(data["dietary_items"])

    b.add_heading("Fee Summary", level=1)
    fee_rows: list[list[Any]] = [
        [
            {"text": "Description", "bold": True},
            {"text": "Qty", "bold": True, "align": "center"},
            {"text": "Unit Price", "bold": True, "align": "right"},
            {"text": "Line Total", "bold": True, "align": "right"},
        ]
    ]
    grand_total = Decimal("0.00")
    for desc, qty, unit_price in data["fees"]:
        line_total = (unit_price * qty).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        grand_total += line_total
        fee_rows.append(
            [
                desc,
                {"text": str(qty), "align": "center"},
                {"text": _fmt_money(unit_price), "align": "right"},
                {"text": _fmt_money(line_total), "align": "right"},
            ]
        )
    fee_rows.append(
        [
            {"text": "Total Registration Fee (USD)", "colspan": 3, "bold": True, "align": "right", "fill": "E9EDF4"},
            {"text": _fmt_money(grand_total), "bold": True, "align": "right", "fill": "E9EDF4"},
        ]
    )
    b.add_table(
        fee_rows,
        col_widths_in=[3.60, 0.65, 1.25, 1.30],
        header_rows=1,
        caption="Table 2: Registration Charges and Discounts",
        style="Table Grid",
        cell_pad_v=50,
    )

    b.add_heading("Terms and Conditions", level=1)
    b.add_numbered_list(data["terms"])

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 3. lease_summary.docx
# ---------------------------------------------------------------------------
def build_lease_summary(output_dir: str) -> None:
    rsf = Decimal("4200")
    yr1_psf = Decimal("33.00")
    yr1_monthly = (rsf * yr1_psf / Decimal(12)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sec_deposit = (yr1_monthly * Decimal(2)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    escalation = Decimal("1.03")

    schedule_periods = [
        "Year 1 (May 1, 2026 – Apr 30, 2027)",
        "Year 2 (May 1, 2027 – Apr 30, 2028)",
        "Year 3 (May 1, 2028 – Apr 30, 2029)",
        "Year 4 (May 1, 2029 – Apr 30, 2030)",
        "Year 5 (May 1, 2030 – Apr 30, 2031)",
    ]
    rent_schedule = []
    cur_monthly = yr1_monthly
    for idx, period_label in enumerate(schedule_periods):
        if idx > 0:
            cur_monthly = (cur_monthly * escalation).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        annual = (cur_monthly * Decimal(12)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        rent_schedule.append((period_label, cur_monthly, annual))

    data = {
        "header_company": "Meridian Commercial Properties, LLC",
        "header_contact": "1200 Market Street, Suite 400, Denver, CO 80202 | (303) 555-0172 | leasing@meridianproperties.example",
        "title": "Commercial Office Lease Abstract and Summary",
        "subtitle": "Lease Agreement #MCP-2026-0418 | Effective Date: May 1, 2026",
        "key_terms": [
            ("Landlord", "Meridian Commercial Properties, LLC"),
            ("Tenant", "Redline Analytics Inc., a Delaware corporation"),
            ("Premises", "1200 Market Street, Suite 620, Denver, CO 80202 (4,200 RSF)"),
            ("Lease Term", "60 months (May 1, 2026 through April 30, 2031)"),
            ("Base Rent (Year 1)", f"{_fmt_money(yr1_monthly)} per month ({_fmt_money(yr1_psf)} per RSF annually)"),
            ("Annual Escalation", "3.0% fixed increase on each lease anniversary"),
            ("Security Deposit", f"{_fmt_money(sec_deposit)} (equal to two months of Year 1 base rent)"),
            ("Operating Expenses", "Modified gross; Tenant pays 3.5% pro-rata share over 2026 Base Year"),
            ("Renewal Option", "One 3-year option at 95% of prevailing Fair Market Value with 180 days notice"),
        ],
        "clauses": [
            {
                "text": "Rent Payment and Late Charges. Base rent is payable in advance on the first calendar day of each month via ACH transfer to the account designated by Landlord.",
                "subclauses": [
                    "A five-day grace period applies to each monthly installment; payments received after the fifth calendar day incur a late charge equal to 4.0% of the overdue amount.",
                    "Balances remaining unpaid for more than fifteen calendar days accrue default interest at 10.0% per annum until paid in full.",
                ],
            },
            {
                "text": "Operating Expense Pass-Throughs. Commencing on January 1, 2027, Tenant shall pay its 3.5% pro-rata share of increases in building taxes, insurance, and common area maintenance above the 2026 Base Year.",
                "subclauses": [
                    "Landlord shall deliver an itemized annual reconciliation statement within 90 days after the close of each calendar year.",
                    "Controllable operating expenses are subject to a cumulative annual cap of 5.0%.",
                    "Tenant retains the right to inspect Landlord's expense records once per calendar year upon 30 days prior written notice.",
                ],
            },
            {
                "text": "Assignment and Subleasing. Tenant may not assign this lease or sublease any portion of the Premises without Landlord's prior written consent, which shall not be unreasonably withheld.",
                "subclauses": [
                    "Permitted transfers to a corporate affiliate or successor by merger require written notice within 15 business days but do not require Landlord consent.",
                    "Landlord is entitled to 50% of any net sublease profit after deducting Tenant's reasonable brokerage and tenant-improvement costs.",
                ],
            },
            {
                "text": "Default, Remedies, and Surrender. Failure to pay rent within 10 days after written notice or failure to cure a non-monetary default within 30 days constitutes an Event of Default.",
                "subclauses": [
                    "Upon an Event of Default, Landlord may terminate the lease, re-enter the Premises, and recover unpaid rent together with reasonable reletting expenses.",
                    "Upon lease expiration or earlier termination, Tenant shall surrender the Premises broom-clean, remove trade fixtures, and restore any non-standard cabling.",
                ],
            },
        ],
        "rent_schedule": rent_schedule,
        "signatures": [
            ("Landlord: Meridian Commercial Properties, LLC", "Tenant: Redline Analytics Inc."),
            ("Signature: ________________________", "Signature: ________________________"),
            ("Printed Name: Robert Vance", "Printed Name: Elena Rostova"),
            ("Title: Vice President, Asset Management", "Title: Chief Operating Officer"),
            ("Date: ________________________", "Date: ________________________"),
        ],
    }

    b = DocBuilder(
        "lease_summary.docx",
        font_name="Cambria",
        body_size_pt=10.5,
        margins_in=(0.85, 0.85, 0.85, 0.85),
    )
    b.set_header(data["header_company"], data["header_contact"])

    b.add_title(data["title"])
    b.add_paragraph(data["subtitle"], size_pt=9.5, color_hex="595959", space_after=8.0)

    b.add_heading("Executive Summary and Key Terms", level=1)
    b.add_paragraph(
        "This abstract summarizes the core commercial, financial, and operational provisions of the office lease executed between Meridian Commercial Properties, LLC and Redline Analytics Inc. for Suite 620 at Meridian Tower.",
        space_after=6.0,
    )

    kt_rows: list[list[Any]] = [
        [{"text": "Term", "bold": True}, {"text": "Detail", "bold": True}]
    ]
    for term, detail in data["key_terms"]:
        kt_rows.append([{"text": term, "bold": True}, detail])
    b.add_table(
        kt_rows,
        col_widths_in=[2.00, 4.80],
        header_rows=1,
        caption="Table 1: Principal Commercial Lease Terms",
        style="Table Grid",
        cell_pad_v=50,
    )

    b.add_heading("Premises, Use, and Maintenance", level=1)
    b.add_heading("Permitted Use and Building Access", level=2)
    b.add_paragraph(
        "The Premises shall be used solely for general executive, administrative, and software engineering office operations in compliance with municipal zoning ordinances. Building HVAC and concierge services operate Monday through Friday from 07:00 to 19:00, with 24/7 electronic keycard access for registered personnel. Tenant is allocated 12 unreserved garage parking passes at $145.00 per pass per month.",
        space_after=5.0,
    )
    b.add_heading("Repairs, Alterations, and Insurance", level=2)
    b.add_paragraph(
        "Landlord maintains the structural shell, roof, elevators, base-building HVAC, and common lobbies at building expense. Tenant is responsible for routine interior upkeep and non-structural repairs within Suite 620. Prior to occupancy, Tenant shall furnish certificates evidencing Commercial General Liability coverage of at least $2,000,000 per occurrence naming Landlord as an additional insured.",
        space_after=5.0,
    )

    b.add_heading("Operative Lease Clauses", level=1)
    b.add_paragraph(
        "The numbered provisions below govern payment administration, expense pass-throughs, transfer restrictions, and surrender obligations throughout the 60-month term.",
        space_after=4.0,
    )
    b.add_custom_multilevel_clauses(data["clauses"])

    b.add_heading("Base Rent Schedule", level=1)
    b.add_heading("Five-Year Escalation Summary", level=2)
    b.add_paragraph(
        "Base rent adjusts upward by 3.0% on each May 1 lease anniversary. Monthly figures are rounded to the nearest cent, and annual totals equal twelve times the applicable monthly installment.",
        space_after=4.0,
    )

    rs_rows: list[list[Any]] = [
        [
            {"text": "Period", "bold": True},
            {"text": "Monthly rent", "bold": True, "align": "right"},
            {"text": "Annual total", "bold": True, "align": "right"},
        ]
    ]
    total_5yr = Decimal("0.00")
    for period_label, monthly, annual in data["rent_schedule"]:
        total_5yr += annual
        rs_rows.append(
            [
                period_label,
                {"text": _fmt_money(monthly), "align": "right"},
                {"text": _fmt_money(annual), "align": "right"},
            ]
        )
    rs_rows.append(
        [
            {"text": "Total Five-Year Base Rent", "bold": True, "fill": "E9EDF4"},
            {"text": "", "fill": "E9EDF4"},
            {"text": _fmt_money(total_5yr), "bold": True, "align": "right", "fill": "E9EDF4"},
        ]
    )
    b.add_table(
        rs_rows,
        col_widths_in=[3.20, 1.80, 1.80],
        header_rows=1,
        caption="Table 2: Five-Year Base Rent Schedule",
        style="Table Grid",
        cell_pad_v=50,
    )

    b.add_heading("Execution and Signatures", level=1)
    b.add_paragraph(
        "By signing below, the authorized representatives of Landlord and Tenant confirm that this summary accurately reflects the executed lease terms.",
        space_after=6.0,
    )

    sig_rows: list[list[Any]] = [
        [
            {"text": data["signatures"][0][0], "bold": True},
            {"text": data["signatures"][0][1], "bold": True},
        ]
    ]
    for left_txt, right_txt in data["signatures"][1:]:
        sig_rows.append([left_txt, right_txt])

    b.add_table(
        sig_rows,
        col_widths_in=[3.40, 3.40],
        header_rows=1,
        caption=None,
        style="Table Grid",
        cell_pad_v=70,
    )

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 4. incident_report.docx
# ---------------------------------------------------------------------------
def build_incident_report(output_dir: str) -> None:
    data = {
        "title": "Post-Incident Review Report: Payment Gateway Timeout",
        "subtitle": "Incident ID: INC-2026-0847 | Prepared by Site Reliability Engineering | April 9, 2026",
        "summary_fields": [
            ("Incident ID", "INC-2026-0847", None, None),
            ("Severity", "SEV-2 (High — Degraded Checkout Processing)", "F8CBAD", "9C0006"),
            ("Date and Window", "April 7, 2026, 14:12 UTC – 15:04 UTC (52 minutes)", None, None),
            ("Affected Service", "Checkout Payment Gateway API (us-east-1)", None, None),
            ("Customer Impact", "1,482 failed authorization requests (4.3% of peak hourly volume)", None, None),
            ("Incident Commander", "Marcus Delgado, Staff SRE", None, None),
            ("Current Status", "Resolved — Rollback Verified and Fix Scheduled", None, None),
        ],
        "narrative": (
            "On April 7, 2026, release v4.18.2 of the Checkout Payment Gateway API was rolled out to the us-east-1 production cluster at 14:08 UTC. "
            "Within four minutes, elevated 504 Gateway Timeout errors triggered paging alerts as worker threads saturated waiting on half-closed upstream TLS sockets. "
            "Engineers correlated the spike to an HTTP client idle-timeout reduction included in v4.18.2 and initiated an automated rollback to v4.18.1 at 14:51 UTC. "
            "Error rates returned below 0.05% by 15:04 UTC with no duplicate customer charges or data loss."
        ),
        "timeline": [
            ("14:08 UTC", "Release v4.18.2 deployed to us-east-1 payment-api cluster with updated HTTP client pool settings.", "CI/CD Pipeline"),
            ("14:12 UTC", "Synthetic checkout monitor triggered elevated 504 Gateway Timeout alerts exceeding the 2% threshold.", "Monitoring Bot"),
            ("14:16 UTC", "On-call engineer acknowledged page and declared a SEV-2 incident in the response channel.", "Rachel Kim"),
            ("14:24 UTC", "Marcus Delgado assumed Incident Commander role; customer support published an advisory banner.", "Marcus Delgado"),
            ("14:35 UTC", "Log correlation isolated TCP connection reset spikes to the reduced 15-second idle timeout.", "Rachel Kim"),
            ("14:51 UTC", "Initiated automated rollback to v4.18.1 across all 18 production gateway instances.", "Tariq Hassan"),
            ("15:04 UTC", "Error rate returned below 0.05% across all availability zones; incident officially resolved.", "Marcus Delgado"),
        ],
        "findings": [
            "Release v4.18.2 lowered the HTTP client idle connection timeout from 60 seconds to 15 seconds while the load balancer keep-alive remained at 45 seconds.",
            "Race conditions during stale-connection reuse caused upstream authorization calls to stall until the 30-second gateway read timeout elapsed.",
            "Pre-production load tests relied on steady synthetic traffic that did not reproduce the bursty connection churn observed during afternoon retail peaks.",
            "Automated canary rollback did not fire because the canary bake window was configured for 5 minutes while pool saturation required 9 minutes to manifest.",
        ],
        "actions": [
            "Set the HTTP client idle timeout to 50 seconds across all gateway services so sockets close cleanly before load-balancer keep-alive expiry (Owner: Tariq Hassan, Due: April 14, 2026).",
            "Extend the automated canary bake duration from 5 minutes to 15 minutes with a 1.0% 5xx automatic rollback gate (Owner: Rachel Kim, Due: April 18, 2026).",
            "Add a burst-traffic replay profile to the staging load-test suite modeled on anonymized peak checkout patterns (Owner: Priya Subramanian, Due: April 24, 2026).",
            "Add dashboard panels tracking TCP reset rates and connection-pool wait latency per gateway pod (Owner: Marcus Delgado, Due: April 21, 2026).",
            "Require SRE peer review on all pull requests modifying networking, retry, or timeout configurations in payment services (Owner: Rachel Kim, Due: April 15, 2026).",
        ],
        "sign_off": "Sign-off: Approved by Marcus Delgado (Staff SRE) and Sandra Okafor (VP of Engineering) on April 9, 2026.",
    }

    b = DocBuilder(
        "incident_report.docx",
        font_name="Arial",
        body_size_pt=10.0,
        margins_in=(0.75, 0.75, 0.8, 0.8),
    )
    b.add_title(data["title"])
    b.add_paragraph(data["subtitle"], size_pt=9.0, color_hex="595959", space_after=8.0)

    b.add_heading("Incident Summary", level=1)
    sum_rows: list[list[Any]] = [
        [{"text": "Field", "bold": True}, {"text": "Value", "bold": True}]
    ]
    for field, val, fill_hex, color_hex in data["summary_fields"]:
        val_spec: dict[str, Any] = {"text": val}
        if fill_hex:
            val_spec["fill"] = fill_hex
            val_spec["bold"] = True
        if color_hex:
            val_spec["color"] = color_hex
        sum_rows.append([{"text": field, "bold": True}, val_spec])

    b.add_table(
        sum_rows,
        col_widths_in=[1.90, 5.00],
        header_rows=1,
        caption="Table 1: Incident Classification and Impact Summary",
        style="Table Grid",
        cell_pad_v=50,
    )

    b.add_heading("Executive Overview", level=1)
    b.add_paragraph(data["narrative"], space_after=6.0)

    b.add_heading("Incident Timeline", level=1)
    tl_rows: list[list[Any]] = [
        [
            {"text": "Time", "bold": True},
            {"text": "Event", "bold": True},
            {"text": "Owner", "bold": True},
        ]
    ]
    for ts, event, owner in data["timeline"]:
        tl_rows.append([{"text": ts, "bold": True}, event, owner])

    b.add_table(
        tl_rows,
        col_widths_in=[1.05, 4.45, 1.40],
        header_rows=1,
        caption="Table 2: Chronological Incident Response Timeline (UTC)",
        style="Table Grid",
        cell_pad_v=48,
    )

    b.add_heading("Root Cause and Findings", level=1)
    b.add_bullet_list(data["findings"])

    b.add_heading("Corrective Actions", level=1)
    b.add_numbered_list(data["actions"])

    p_sign = b.add_paragraph(
        data["sign_off"],
        size_pt=9.5,
        italic=True,
        color_hex="404040",
        space_before=12.0,
        space_after=0.0,
    )
    _set_paragraph_bottom_border(p_sign, "D9D9D9", sz=4)

    b.save(output_dir)


# ---------------------------------------------------------------------------
# 5. course_transcript.docx
# ---------------------------------------------------------------------------
GRADE_POINTS: dict[str, Decimal] = {
    "A": Decimal("4.0"),
    "A-": Decimal("3.7"),
    "B+": Decimal("3.3"),
    "B": Decimal("3.0"),
    "B-": Decimal("2.7"),
    "C+": Decimal("2.3"),
    "C": Decimal("2.0"),
}


def build_course_transcript(output_dir: str) -> None:
    terms_data: list[tuple[str, list[tuple[str, str, Decimal, str]]]] = [
        (
            "Fall 2022",
            [
                ("CS 101", "Introduction to Computer Science", Decimal("4.0"), "A"),
                ("MATH 151", "Calculus I", Decimal("4.0"), "A-"),
                ("ENGL 105", "Academic Writing and Rhetoric", Decimal("3.0"), "B+"),
                ("PHYS 121", "Mechanics and Wave Motion", Decimal("3.0"), "B+"),
                ("HIST 110", "Modern World History", Decimal("3.0"), "A"),
                ("UNIV 101", "First-Year Academic Seminar", Decimal("1.0"), "A"),
            ],
        ),
        (
            "Spring 2023",
            [
                ("CS 102", "Data Structures and Abstraction", Decimal("4.0"), "A"),
                ("MATH 152", "Calculus II", Decimal("4.0"), "A"),
                ("PHYS 122", "Electricity and Magnetism", Decimal("3.0"), "B+"),
                ("ECON 101", "Principles of Microeconomics", Decimal("3.0"), "A-"),
                ("PHIL 120", "Formal Logic and Critical Reasoning", Decimal("3.0"), "A"),
                ("CS 140", "Unix Tools and Software Craft", Decimal("1.0"), "A"),
            ],
        ),
        (
            "Fall 2023",
            [
                ("CS 201", "Computer Organization and Assembly", Decimal("4.0"), "A-"),
                ("CS 215", "Discrete Structures for Computing", Decimal("3.0"), "A"),
                ("MATH 210", "Linear Algebra", Decimal("3.0"), "A"),
                ("STAT 205", "Probability and Statistical Inference", Decimal("3.0"), "A-"),
                ("ART 112", "Introduction to Digital Design", Decimal("3.0"), "B+"),
                ("CS 240", "Version Control and Testing Lab", Decimal("1.0"), "A"),
            ],
        ),
        (
            "Spring 2024",
            [
                ("CS 220", "Design and Analysis of Algorithms", Decimal("4.0"), "A"),
                ("CS 230", "Systems Programming in C", Decimal("3.0"), "A-"),
                ("MATH 251", "Multivariable Calculus", Decimal("3.0"), "B+"),
                ("MATH 260", "Differential Equations", Decimal("3.0"), "A-"),
                ("PSYC 101", "Introduction to Cognitive Psychology", Decimal("3.0"), "A"),
                ("CS 245", "Competitive Programming Practicum", Decimal("1.0"), "A"),
            ],
        ),
        (
            "Fall 2024",
            [
                ("CS 301", "Operating Systems", Decimal("3.0"), "A-"),
                ("CS 310", "Database Management Systems", Decimal("3.0"), "A"),
                ("CS 320", "Software Engineering Principles", Decimal("3.0"), "A"),
                ("MATH 310", "Numerical Analysis", Decimal("3.0"), "B+"),
                ("ETHC 210", "Ethics in Technology and Society", Decimal("3.0"), "A"),
                ("CS 340", "Technical Communication Workshop", Decimal("1.0"), "A"),
            ],
        ),
        (
            "Spring 2025",
            [
                ("CS 330", "Computer Networks and Protocols", Decimal("3.0"), "A"),
                ("CS 345", "Programming Language Design", Decimal("3.0"), "A-"),
                ("CS 355", "Introduction to Machine Learning", Decimal("3.0"), "A"),
                ("MATH 330", "Applied Graph Theory", Decimal("3.0"), "A-"),
                ("ECON 240", "Economics of Digital Markets", Decimal("3.0"), "B+"),
            ],
        ),
        (
            "Fall 2025",
            [
                ("CS 401", "Distributed Systems Architecture", Decimal("3.0"), "A"),
                ("CS 415", "Information Retrieval and Search", Decimal("3.0"), "A"),
                ("CS 425", "Applied Cryptography and Security", Decimal("3.0"), "A-"),
                ("MATH 360", "Optimization Methods", Decimal("3.0"), "A"),
                ("MGMT 280", "Product Management Fundamentals", Decimal("3.0"), "A-"),
            ],
        ),
        (
            "Spring 2026",
            [
                ("CS 490", "Senior Computer Science Capstone", Decimal("4.0"), "A"),
                ("CS 430", "Cloud Infrastructure and Compilers", Decimal("3.0"), "A"),
                ("CS 440", "Natural Language Processing", Decimal("3.0"), "A-"),
                ("MATH 410", "Stochastic Processes", Decimal("3.0"), "B+"),
                ("SOC 215", "Organizations and Innovation", Decimal("3.0"), "A"),
            ],
        ),
    ]

    total_course_count = sum(len(courses) for _, courses in terms_data)
    assert total_course_count == 45, f"Expected 45 courses, got {total_course_count}"

    student_details = [
        ("Student Name", "Daniel K. Osei", "Student ID", "WBU-2022-77419"),
        ("Degree Program", "B.S. in Computer Science", "Admission Term", "Fall 2022"),
        ("Minor", "Applied Mathematics", "Academic Standing", "Good Standing — Dean's List"),
        ("Date Issued", "May 22, 2026", "Degree Conferred", "May 16, 2026"),
    ]

    b = DocBuilder(
        "course_transcript.docx",
        font_name="Times New Roman",
        body_size_pt=10.0,
        margins_in=(0.75, 0.75, 0.75, 0.75),
    )
    b.set_header(
        "WESTBRIDGE UNIVERSITY — OFFICE OF THE REGISTRAR",
        "Official Academic Transcript | 450 College Avenue, Burlington, VT 05401",
    )
    b.set_footer_page_only(prefix="Page ", cached_page="1")

    b.add_title("Official Undergraduate Academic Transcript")

    stu_rows = []
    for k1, v1, k2, v2 in student_details:
        stu_rows.append(
            [
                {"text": k1, "bold": True, "color": "1B365D"},
                {"text": v1},
                {"text": k2, "bold": True, "color": "1B365D"},
                {"text": v2},
            ]
        )
    b.add_table(
        stu_rows,
        col_widths_in=[1.35, 2.20, 1.40, 2.05],
        header_rows=0,
        caption=None,
        borderless=True,
        font_size_pt=9.5,
        cell_pad_v=35,
        cell_pad_h=55,
    )

    b.add_heading("Academic Course Record", level=1)

    course_rows: list[list[Any]] = [
        [
            {"text": "Term", "bold": True},
            {"text": "Course code", "bold": True},
            {"text": "Course title", "bold": True},
            {"text": "Credits", "bold": True, "align": "right"},
            {"text": "Grade", "bold": True, "align": "center"},
        ]
    ]

    # Category accumulators for GPA summary
    cat_stats: dict[str, dict[str, Any]] = {
        "Computer Science Major (CS)": {"courses": 0, "credits": Decimal("0.0"), "qp": Decimal("0.00")},
        "Applied Mathematics Minor (MATH)": {"courses": 0, "credits": Decimal("0.0"), "qp": Decimal("0.00")},
        "General Education and Sciences": {"courses": 0, "credits": Decimal("0.0"), "qp": Decimal("0.00")},
    }

    for term_name, courses in terms_data:
        term_credits = Decimal("0.0")
        term_qp = Decimal("0.00")
        for code, title, credits, grade in courses:
            qp = (credits * GRADE_POINTS[grade]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            term_credits += credits
            term_qp += qp

            if code.startswith("CS "):
                cat_key = "Computer Science Major (CS)"
            elif code.startswith("MATH "):
                cat_key = "Applied Mathematics Minor (MATH)"
            else:
                cat_key = "General Education and Sciences"
            cat_stats[cat_key]["courses"] += 1
            cat_stats[cat_key]["credits"] += credits
            cat_stats[cat_key]["qp"] += qp

            course_rows.append(
                [
                    term_name,
                    code,
                    title,
                    {"text": f"{credits:.1f}", "align": "right"},
                    {"text": grade, "align": "center"},
                ]
            )

        term_gpa = (term_qp / term_credits).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        course_rows.append(
            [
                {
                    "text": f"{term_name} Term Subtotal",
                    "colspan": 3,
                    "bold": True,
                    "align": "right",
                    "fill": "F2F2F2",
                },
                {"text": f"{term_credits:.1f}", "bold": True, "align": "right", "fill": "F2F2F2"},
                {"text": f"{term_gpa:.2f} GPA", "bold": True, "align": "center", "fill": "F2F2F2"},
            ]
        )

    b.add_table(
        course_rows,
        col_widths_in=[0.95, 0.95, 3.55, 0.70, 0.85],
        header_rows=1,
        caption="Table 1: Complete Term-by-Term Coursework Record",
        style="Table Grid",
        font_size_pt=9.0,
        cell_pad_v=36,
        cell_pad_h=70,
        repeat_header=True,
    )

    b.add_heading("Cumulative GPA Summary", level=1)
    gpa_rows: list[list[Any]] = [
        [
            {"text": "Category", "bold": True},
            {"text": "Courses", "bold": True, "align": "right"},
            {"text": "Credits Earned", "bold": True, "align": "right"},
            {"text": "Quality Points", "bold": True, "align": "right"},
            {"text": "GPA", "bold": True, "align": "right"},
        ]
    ]
    tot_courses = 0
    tot_credits = Decimal("0.0")
    tot_qp = Decimal("0.00")
    for cat_name, st in cat_stats.items():
        tot_courses += st["courses"]
        tot_credits += st["credits"]
        tot_qp += st["qp"]
        cat_gpa = (st["qp"] / st["credits"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        gpa_rows.append(
            [
                cat_name,
                {"text": str(st["courses"]), "align": "right"},
                {"text": f"{st['credits']:.1f}", "align": "right"},
                {"text": f"{st['qp']:.2f}", "align": "right"},
                {"text": f"{cat_gpa:.2f}", "align": "right"},
            ]
        )

    cum_gpa = (tot_qp / tot_credits).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    gpa_rows.append(
        [
            {"text": "Cumulative Total", "bold": True, "fill": "E9EDF4"},
            {"text": str(tot_courses), "bold": True, "align": "right", "fill": "E9EDF4"},
            {"text": f"{tot_credits:.1f}", "bold": True, "align": "right", "fill": "E9EDF4"},
            {"text": f"{tot_qp:.2f}", "bold": True, "align": "right", "fill": "E9EDF4"},
            {"text": f"{cum_gpa:.2f}", "bold": True, "align": "right", "fill": "E9EDF4"},
        ]
    )

    b.add_table(
        gpa_rows,
        col_widths_in=[2.60, 0.90, 1.25, 1.25, 1.00],
        header_rows=1,
        caption="Table 2: Cumulative Credit and Grade Point Summary",
        style="Table Grid",
        font_size_pt=9.5,
        cell_pad_v=48,
    )

    b.save(output_dir)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_c.py OUTPUT_DIR\n")
        return 2
    output_dir = argv[1]
    os.makedirs(output_dir, exist_ok=True)

    build_employee_timesheet(output_dir)
    build_event_registration(output_dir)
    build_lease_summary(output_dir)
    build_incident_report(output_dir)
    build_course_transcript(output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))