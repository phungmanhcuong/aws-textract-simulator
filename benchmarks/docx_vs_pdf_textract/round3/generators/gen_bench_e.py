#!/usr/bin/env python3
"""Generate benchmark .docx files and synchronized .truth.json ground truth."""

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import sys
from typing import Any

import docx
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Mm, Pt, RGBColor

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"

BALLOT_UNCHECKED = "\u2610"
BALLOT_CHECKED = "\u2612"

FIXED_TIMESTAMP = datetime(2025, 5, 2, 12, 0, 0, tzinfo=timezone.utc)


def _insert_before_any(parent: Any, child: Any, following_tags: tuple[str, ...]) -> None:
    """Insert child before the first matching tag in following_tags, else append."""
    for tag in following_tags:
        target = parent.find(qn(tag))
        if target is not None:
            target.addprevious(child)
            return
    parent.append(child)


def set_paragraph_bottom_border(paragraph: Any, color: str = "4A607A", sz: str = "8") -> None:
    """Add a clean bottom rule under a paragraph (used for letterhead separation)."""
    pPr = paragraph._p.get_or_add_pPr()
    existing = pPr.find(qn("w:pBdr"))
    if existing is not None:
        pPr.remove(existing)
    pBdr = parse_xml(
        f'<w:pBdr xmlns:w="{W_NS}">'
        f'  <w:bottom w:val="single" w:sz="{sz}" w:space="4" w:color="{color}"/>'
        f"</w:pBdr>"
    )
    _insert_before_any(pPr, pBdr, ("w:shd", "w:tabs", "w:spacing", "w:ind", "w:jc"))


def set_table_borderless(table: Any) -> None:
    """Remove all borders from a Word table."""
    tblPr = table._tbl.tblPr
    existing = tblPr.find(qn("w:tblBorders"))
    if existing is not None:
        tblPr.remove(existing)
    borders = parse_xml(
        f'<w:tblBorders xmlns:w="{W_NS}">'
        '  <w:top w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '  <w:left w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '  <w:bottom w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '  <w:right w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '  <w:insideH w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        '  <w:insideV w:val="none" w:sz="0" w:space="0" w:color="auto"/>'
        "</w:tblBorders>"
    )
    _insert_before_any(tblPr, borders, ("w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook"))


def set_table_cell_margins(
    table: Any,
    top: int = 70,
    bottom: int = 70,
    left: int = 110,
    right: int = 110,
) -> None:
    """Set uniform table cell padding in twips."""
    tblPr = table._tbl.tblPr
    existing = tblPr.find(qn("w:tblCellMar"))
    if existing is not None:
        tblPr.remove(existing)
    mar = parse_xml(
        f'<w:tblCellMar xmlns:w="{W_NS}">'
        f'  <w:top w:w="{top}" w:type="dxa"/>'
        f'  <w:left w:w="{left}" w:type="dxa"/>'
        f'  <w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'  <w:right w:w="{right}" w:type="dxa"/>'
        "</w:tblCellMar>"
    )
    _insert_before_any(tblPr, mar, ("w:tblLook", "w:tblCaption", "w:tblDescription"))


def set_cell_shading(cell: Any, fill_hex: str) -> None:
    """Apply solid background fill to a table cell."""
    tcPr = cell._tc.get_or_add_tcPr()
    existing = tcPr.find(qn("w:shd"))
    if existing is not None:
        tcPr.remove(existing)
    shd = parse_xml(
        f'<w:shd xmlns:w="{W_NS}" w:val="clear" w:color="auto" w:fill="{fill_hex}"/>'
    )
    _insert_before_any(tcPr, shd, ("w:noWrap", "w:tcMar", "w:textDirection", "w:tcFitText", "w:vAlign"))


def set_row_tbl_header(row: Any) -> None:
    """Mark a table row as a repeating header row (w:tblHeader)."""
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn("w:tblHeader")) is None:
        trPr.append(parse_xml(f'<w:tblHeader xmlns:w="{W_NS}"/>'))


def set_row_cant_split(row: Any) -> None:
    """Prevent a table row from splitting across a page break."""
    trPr = row._tr.get_or_add_trPr()
    if trPr.find(qn("w:cantSplit")) is None:
        trPr.append(parse_xml(f'<w:cantSplit xmlns:w="{W_NS}"/>'))


def enable_update_fields_on_open(doc: docx.Document) -> None:
    """Tell Word to refresh PAGE/NUMPAGES fields on open and export."""
    settings_el = doc.settings.element
    if settings_el.find(qn("w:updateFields")) is None:
        settings_el.append(parse_xml(f'<w:updateFields xmlns:w="{W_NS}" w:val="true"/>'))


def add_checkbox_content_control(paragraph: Any, checked: bool, sdt_id: int) -> None:
    """Insert an inline Word w14:checkbox content control into paragraph."""
    val_str = "1" if checked else "0"
    glyph = BALLOT_CHECKED if checked else BALLOT_UNCHECKED
    sdt = parse_xml(
        f'<w:sdt xmlns:w="{W_NS}" xmlns:w14="{W14_NS}">'
        "  <w:sdtPr>"
        f'    <w:id w:val="{sdt_id}"/>'
        "    <w14:checkbox>"
        f'      <w14:checked w14:val="{val_str}"/>'
        '      <w14:checkedState w14:val="2612" w14:font="MS Gothic"/>'
        '      <w14:uncheckedState w14:val="2610" w14:font="MS Gothic"/>'
        "    </w14:checkbox>"
        "  </w:sdtPr>"
        "  <w:sdtContent>"
        "    <w:r>"
        "      <w:rPr>"
        '        <w:rFonts w:ascii="MS Gothic" w:eastAsia="MS Gothic" w:hAnsi="MS Gothic" w:cs="MS Gothic"/>'
        '        <w:sz w:val="22"/>'
        '        <w:szCs w:val="22"/>'
        "      </w:rPr>"
        f"      <w:t>{glyph}</w:t>"
        "    </w:r>"
        "  </w:sdtContent>"
        "</w:sdt>"
    )
    paragraph._p.append(sdt)


def add_custom_multilevel_numbering(doc: docx.Document) -> int:
    """Add a custom abstractNum + num (level 0 '1.', level 1 '(a)') to numbering.xml."""
    numbering_el = doc.part.numbering_part._element

    abstract_ids = [
        int(el.get(qn("w:abstractNumId")))
        for el in numbering_el.findall(qn("w:abstractNum"))
        if el.get(qn("w:abstractNumId")) is not None
    ]
    num_ids = [
        int(el.get(qn("w:numId")))
        for el in numbering_el.findall(qn("w:num"))
        if el.get(qn("w:numId")) is not None
    ]
    abstract_id = max(abstract_ids, default=-1) + 1
    num_id = max(num_ids, default=0) + 1

    abstract_el = parse_xml(
        f'<w:abstractNum xmlns:w="{W_NS}" w:abstractNumId="{abstract_id}">'
        '  <w:multiLevelType w:val="multilevel"/>'
        '  <w:lvl w:ilvl="0">'
        '    <w:start w:val="1"/>'
        '    <w:numFmt w:val="decimal"/>'
        '    <w:lvlText w:val="%1."/>'
        '    <w:lvlJc w:val="left"/>'
        "    <w:pPr>"
        '      <w:ind w:left="360" w:hanging="360"/>'
        "    </w:pPr>"
        "  </w:lvl>"
        '  <w:lvl w:ilvl="1">'
        '    <w:start w:val="1"/>'
        '    <w:numFmt w:val="lowerLetter"/>'
        '    <w:lvlRestart w:val="1"/>'
        '    <w:lvlText w:val="(%2)"/>'
        '    <w:lvlJc w:val="left"/>'
        "    <w:pPr>"
        '      <w:ind w:left="720" w:hanging="360"/>'
        "    </w:pPr>"
        "  </w:lvl>"
        "</w:abstractNum>"
    )
    num_el = parse_xml(
        f'<w:num xmlns:w="{W_NS}" w:numId="{num_id}">'
        f'  <w:abstractNumId w:val="{abstract_id}"/>'
        "</w:num>"
    )

    first_num = numbering_el.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(abstract_el)
    else:
        numbering_el.append(abstract_el)
    numbering_el.append(num_el)
    return num_id


def apply_num_pr(paragraph: Any, num_id: int, ilvl: int) -> None:
    """Attach w:numPr (numId + ilvl) to a paragraph in valid OOXML order."""
    pPr = paragraph._p.get_or_add_pPr()
    numPr = parse_xml(
        f'<w:numPr xmlns:w="{W_NS}">'
        f'  <w:ilvl w:val="{ilvl}"/>'
        f'  <w:numId w:val="{num_id}"/>'
        "</w:numPr>"
    )
    pStyle = pPr.find(qn("w:pStyle"))
    if pStyle is not None:
        pStyle.addnext(numPr)
    else:
        pPr.insert(0, numPr)


def add_page_x_of_y_footer(doc: docx.Document, font_name: str, cached_total: str = "2") -> None:
    """Add a centered 'Page X of Y' footer using PAGE and NUMPAGES complex fields."""
    footer = doc.sections[0].footer
    p = footer.paragraphs[0]
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(0)

    def add_plain(text: str) -> None:
        run = p.add_run(text)
        run.font.name = font_name
        run.font.size = Pt(9)
        run.font.color.rgb = RGBColor(0x55, 0x55, 0x55)

    def add_complex_field(field_name: str, cached_val: str) -> None:
        rpr_xml = (
            "<w:rPr>"
            f'  <w:rFonts w:ascii="{font_name}" w:hAnsi="{font_name}" w:cs="{font_name}"/>'
            '  <w:color w:val="555555"/>'
            '  <w:sz w:val="18"/>'
            '  <w:szCs w:val="18"/>'
            "</w:rPr>"
        )
        runs = [
            parse_xml(f'<w:r xmlns:w="{W_NS}">{rpr_xml}<w:fldChar w:fldCharType="begin"/></w:r>'),
            parse_xml(
                f'<w:r xmlns:w="{W_NS}">{rpr_xml}'
                f'<w:instrText xml:space="preserve"> {field_name} </w:instrText></w:r>'
            ),
            parse_xml(f'<w:r xmlns:w="{W_NS}">{rpr_xml}<w:fldChar w:fldCharType="separate"/></w:r>'),
            parse_xml(f'<w:r xmlns:w="{W_NS}">{rpr_xml}<w:t>{cached_val}</w:t></w:r>'),
            parse_xml(f'<w:r xmlns:w="{W_NS}">{rpr_xml}<w:fldChar w:fldCharType="end"/></w:r>'),
        ]
        for r_el in runs:
            p._p.append(r_el)

    add_plain("Page ")
    add_complex_field("PAGE", "1")
    add_plain(" of ")
    add_complex_field("NUMPAGES", cached_total)
    enable_update_fields_on_open(doc)


def ensure_caption_style(doc: docx.Document, font_name: str) -> None:
    """Ensure the 'Caption' paragraph style exists and is styled cleanly."""
    try:
        style = doc.styles["Caption"]
    except KeyError:
        style = doc.styles.add_style("Caption", WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = doc.styles["Normal"]
    style.font.name = font_name
    style.font.size = Pt(9.5)
    style.font.italic = True
    style.font.bold = False
    style.font.color.rgb = RGBColor(0x33, 0x41, 0x55)
    style.paragraph_format.space_before = Pt(8)
    style.paragraph_format.space_after = Pt(4)
    style.paragraph_format.keep_with_next = True


def format_currency(amount: Decimal) -> str:
    """Format a Decimal amount as USD currency (e.g. $1,250.00 or -$1,250.00)."""
    if amount < 0:
        return f"-${abs(amount):,.2f}"
    return f"${amount:,.2f}"


class DocTruthBuilder:
    """Builds a .docx document and its exact .truth.json structure from the same calls."""

    def __init__(
        self,
        name: str,
        font_name: str,
        body_size_pt: float = 10.5,
        page_size: str = "letter",
        margin_inches: float = 0.75,
    ) -> None:
        self.name = name
        self.filename = f"{name}.docx"
        self.font_name = font_name
        self.body_size_pt = body_size_pt

        self.doc = docx.Document()
        self.doc.core_properties.author = "Benchmark Generator"
        self.doc.core_properties.created = FIXED_TIMESTAMP
        self.doc.core_properties.modified = FIXED_TIMESTAMP
        self.doc.core_properties.title = name.replace("_", " ").title()

        section = self.doc.sections[0]
        if page_size == "a4":
            section.page_width = Mm(210)
            section.page_height = Mm(297)
        else:
            section.page_width = Inches(8.5)
            section.page_height = Inches(11.0)
        section.top_margin = Inches(margin_inches)
        section.bottom_margin = Inches(margin_inches)
        section.left_margin = Inches(margin_inches)
        section.right_margin = Inches(margin_inches)

        self._configure_styles()

        self.headings: list[dict[str, Any]] = []
        self.list_items: list[dict[str, Any]] = []
        self.tables: list[dict[str, Any]] = []
        self.checkboxes: list[dict[str, Any]] = []
        self._sdt_id = 100001

    def _configure_styles(self) -> None:
        normal = self.doc.styles["Normal"]
        normal.font.name = self.font_name
        normal.font.size = Pt(self.body_size_pt)
        normal.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
        normal.paragraph_format.space_before = Pt(0)
        normal.paragraph_format.space_after = Pt(5)
        normal.paragraph_format.line_spacing = 1.15

        title = self.doc.styles["Title"]
        title.font.name = self.font_name
        title.font.size = Pt(18)
        title.font.bold = True
        title.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)
        title.paragraph_format.space_before = Pt(4)
        title.paragraph_format.space_after = Pt(8)

        h1 = self.doc.styles["Heading 1"]
        h1.font.name = self.font_name
        h1.font.size = Pt(13)
        h1.font.bold = True
        h1.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)
        h1.paragraph_format.space_before = Pt(12)
        h1.paragraph_format.space_after = Pt(4)
        h1.paragraph_format.keep_with_next = True

        h2 = self.doc.styles["Heading 2"]
        h2.font.name = self.font_name
        h2.font.size = Pt(11.5)
        h2.font.bold = True
        h2.font.color.rgb = RGBColor(0x2C, 0x52, 0x82)
        h2.paragraph_format.space_before = Pt(9)
        h2.paragraph_format.space_after = Pt(3)
        h2.paragraph_format.keep_with_next = True

        for list_style_name in ("List Bullet", "List Number"):
            ls = self.doc.styles[list_style_name]
            ls.font.name = self.font_name
            ls.font.size = Pt(self.body_size_pt)
            ls.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
            ls.paragraph_format.space_before = Pt(0)
            ls.paragraph_format.space_after = Pt(4)
            ls.paragraph_format.line_spacing = 1.15

    def add_page_header(self, text: str) -> None:
        header = self.doc.sections[0].header
        p = header.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        p.paragraph_format.space_after = Pt(4)
        run = p.add_run(text)
        run.font.name = self.font_name
        run.font.size = Pt(9.5)
        run.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

    def add_title(self, text: str) -> Any:
        p = self.doc.add_paragraph(text, style="Title")
        self.headings.append({"text": text, "level": 0})
        return p

    def add_heading(self, text: str, level: int) -> Any:
        assert level in (1, 2)
        p = self.doc.add_paragraph(text, style=f"Heading {level}")
        self.headings.append({"text": text, "level": level})
        return p

    def add_paragraph(
        self,
        text: str,
        size_pt: float | None = None,
        color_rgb: tuple[int, int, int] | None = None,
        space_before: float | None = None,
        space_after: float | None = None,
        bottom_border: bool = False,
    ) -> Any:
        p = self.doc.add_paragraph()
        if space_before is not None:
            p.paragraph_format.space_before = Pt(space_before)
        if space_after is not None:
            p.paragraph_format.space_after = Pt(space_after)
        run = p.add_run(text)
        run.font.name = self.font_name
        if size_pt is not None:
            run.font.size = Pt(size_pt)
        if color_rgb is not None:
            run.font.color.rgb = RGBColor(*color_rgb)
        if bottom_border:
            set_paragraph_bottom_border(p)
        return p

    def add_label_value_line(self, label: str, value: str, space_after: float = 3.0) -> Any:
        p = self.doc.add_paragraph()
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after)
        r_label = p.add_run(f"{label}: ")
        r_label.bold = True
        r_label.font.name = self.font_name
        r_val = p.add_run(value)
        r_val.font.name = self.font_name
        return p

    def add_bullet_list(self, items: list[str]) -> None:
        for text in items:
            self.doc.add_paragraph(text, style="List Bullet")
            self.list_items.append({"text": text, "label": None})

    def add_numbered_list(self, items: list[str]) -> None:
        for idx, text in enumerate(items, start=1):
            self.doc.add_paragraph(text, style="List Number")
            self.list_items.append({"text": text, "label": f"{idx}."})

    def add_custom_multilevel_list(
        self,
        num_id: int,
        entries: list[dict[str, Any]],
    ) -> None:
        """Render custom multilevel numbered list (level 0 '1.', level 1 '(a)')."""
        for top_idx, entry in enumerate(entries, start=1):
            top_text = entry["text"]
            p = self.doc.add_paragraph()
            apply_num_pr(p, num_id=num_id, ilvl=0)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(4)
            run = p.add_run(top_text)
            run.font.name = self.font_name
            self.list_items.append({"text": top_text, "label": f"{top_idx}."})

            for sub_idx, sub_text in enumerate(entry.get("subitems", [])):
                letter = chr(ord("a") + sub_idx)
                sp = self.doc.add_paragraph()
                apply_num_pr(sp, num_id=num_id, ilvl=1)
                sp.paragraph_format.space_before = Pt(1)
                sp.paragraph_format.space_after = Pt(3)
                srun = sp.add_run(sub_text)
                srun.font.name = self.font_name
                self.list_items.append({"text": sub_text, "label": f"({letter})"})

    def add_caption(self, text: str) -> str:
        ensure_caption_style(self.doc, self.font_name)
        self.doc.add_paragraph(text, style="Caption")
        return text

    def add_table(
        self,
        rows: list[list[Any]],
        header_rows: int = 1,
        caption: str | None = None,
        merges: list[tuple[int, int, int, int]] | None = None,
        style: str | None = "Table Grid",
        borderless: bool = False,
        col_widths: list[float] | None = None,
        header_fill: str | None = None,
        repeat_header: bool = False,
        bold_first_col: bool = False,
        right_align_cols: set[int] | None = None,
        center_align_cols: set[int] | None = None,
        bold_rows: set[int] | None = None,
        right_align_merged_rows: set[int] | None = None,
        font_size_pt: float | None = None,
        risk_col: int | None = None,
    ) -> Any:
        merges = list(merges or [])
        right_align_cols = right_align_cols or set()
        center_align_cols = center_align_cols or set()
        bold_rows = bold_rows or set()
        right_align_merged_rows = right_align_merged_rows or set()

        nrows = len(rows)
        ncols = len(rows[0])
        assert all(len(r) == ncols for r in rows), "All table rows must have equal column count"

        covered_positions: set[tuple[int, int]] = set()
        merge_origins: set[tuple[int, int]] = set()
        for r0, c0, rs, cs in merges:
            assert rs >= 1 and cs >= 1 and (rs > 1 or cs > 1)
            merge_origins.add((r0, c0))
            for rr in range(r0, r0 + rs):
                for cc in range(c0, c0 + cs):
                    if (rr, cc) != (r0, c0):
                        assert rows[rr][cc] is None, f"Merged covered cell ({rr},{cc}) must be None"
                        covered_positions.add((rr, cc))

        table = self.doc.add_table(rows=nrows, cols=ncols)
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        if style and not borderless:
            table.style = style
        if borderless:
            set_table_borderless(table)
        set_table_cell_margins(table, top=60, bottom=60, left=95, right=95)

        if col_widths is not None:
            assert len(col_widths) == ncols
            for c_idx, width_in in enumerate(col_widths):
                w = Inches(width_in)
                table.columns[c_idx].width = w
                for r_idx in range(nrows):
                    table.cell(r_idx, c_idx).width = w

        # Apply merges before inserting text so python-docx never concatenates stray paragraphs.
        for r0, c0, rs, cs in merges:
            table.cell(r0, c0).merge(table.cell(r0 + rs - 1, c0 + cs - 1))

        truth_cells: list[list[str | None]] = []
        cell_size = font_size_pt if font_size_pt is not None else max(9.0, self.body_size_pt - 0.5)

        for r_idx, row_data in enumerate(rows):
            row_obj = table.rows[r_idx]
            set_row_cant_split(row_obj)
            if r_idx < header_rows and repeat_header:
                set_row_tbl_header(row_obj)

            truth_row: list[str | None] = []
            for c_idx, spec in enumerate(row_data):
                if (r_idx, c_idx) in covered_positions:
                    truth_row.append(None)
                    continue

                cell = table.cell(r_idx, c_idx)
                cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
                p = cell.paragraphs[0]
                p.paragraph_format.space_before = Pt(0)
                p.paragraph_format.space_after = Pt(0)
                p.paragraph_format.line_spacing = 1.1

                is_header = r_idx < header_rows
                if is_header and header_fill:
                    set_cell_shading(cell, header_fill)

                if c_idx in center_align_cols:
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                elif c_idx in right_align_cols:
                    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                elif (r_idx, c_idx) in merge_origins and r_idx in right_align_merged_rows:
                    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                else:
                    p.alignment = WD_ALIGN_PARAGRAPH.LEFT

                if isinstance(spec, dict) and spec.get("checkbox"):
                    checked = bool(spec["checked"])
                    kind = str(spec["kind"])
                    assert kind in ("glyph", "content_control")
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    if kind == "content_control":
                        add_checkbox_content_control(p, checked=checked, sdt_id=self._sdt_id)
                        self._sdt_id += 1
                    else:
                        glyph = BALLOT_CHECKED if checked else BALLOT_UNCHECKED
                        run = p.add_run(glyph)
                        run.font.name = self.font_name
                        run.font.size = Pt(11)
                    self.checkboxes.append(
                        {"checked": checked, "in_table": True, "kind": kind}
                    )
                    truth_row.append("")
                else:
                    paragraphs_text = spec if isinstance(spec, list) else [str(spec)]
                    for p_i, line in enumerate(paragraphs_text):
                        tp = p if p_i == 0 else cell.add_paragraph()
                        tp.paragraph_format.space_before = Pt(0)
                        tp.paragraph_format.space_after = Pt(0)
                        tp.paragraph_format.line_spacing = 1.1
                        tp.alignment = p.alignment
                        run = tp.add_run(line)
                        run.font.name = self.font_name
                        run.font.size = Pt(cell_size)
                        if (
                            is_header
                            or r_idx in bold_rows
                            or (bold_first_col and c_idx == 0)
                        ):
                            run.bold = True
                        if risk_col is not None and not is_header and c_idx == risk_col:
                            if line == "High":
                                run.bold = True
                                run.font.color.rgb = RGBColor(0x99, 0x1B, 0x1B)
                            elif line == "Medium":
                                run.bold = True
                                run.font.color.rgb = RGBColor(0x9A, 0x34, 0x12)
                            elif line == "Low":
                                run.bold = True
                                run.font.color.rgb = RGBColor(0x16, 0x65, 0x34)
                    joined = " ".join(paragraphs_text)
                    truth_row.append(joined)

            truth_cells.append(truth_row)

        self.tables.append(
            {
                "caption": caption,
                "header_rows": header_rows,
                "cells": truth_cells,
                "merges": [[r0, c0, rs, cs] for (r0, c0, rs, cs) in merges],
            }
        )
        return table

    def truth_dict(self) -> dict[str, Any]:
        return {
            "document": self.filename,
            "headings": self.headings,
            "list_items": self.list_items,
            "tables": self.tables,
            "checkboxes": self.checkboxes,
        }

    def save(self, output_dir: Path) -> None:
        docx_path = output_dir / self.filename
        truth_path = output_dir / f"{self.name}.truth.json"
        self.doc.save(str(docx_path))
        with truth_path.open("w", encoding="utf-8") as fh:
            json.dump(self.truth_dict(), fh, ensure_ascii=False, indent=1)
            fh.write("\n")


def build_vehicle_inspection(output_dir: Path) -> None:
    """1. vehicle_inspection.docx (2 pages)."""
    vehicle_details = [
        ["Inspection ID", "VFI-2025-0318-07"],
        ["Inspection Date", "March 18, 2025"],
        ["Vehicle Unit / VIN", "Unit #412  /  1FDWE3FN4NDC28419"],
        ["Year / Make / Model", "2022 Ford E-350 Super Duty Box Van"],
        ["License Plate", "OH-9482-FL"],
        ["Odometer Reading", "64,285 miles"],
        ["Home Terminal", "Midwest Regional Depot — Columbus, OH"],
        ["Inspector", "Marcus T. Holloway (ASE Master Tech #448912)"],
    ]

    # Each item: (component, passed, checkbox_kind, notes)
    inspection_items = [
        ("Headlights and High Beams", True, "content_control", "Left and right lenses clear; beam alignment within spec."),
        ("Turn Signals and Hazard Flashers", True, "glyph", "Front, side, and rear indicators flash at normal cadence."),
        ("Brake Lights and Rear Reflectors", True, "content_control", "All stop lamps illuminate immediately on pedal press."),
        ("Service Brake Pads and Rotors", False, "content_control", "Front right pad at 2.5 mm; replace pads and resurface rotor."),
        ("Parking Brake Engagement", True, "glyph", "Holds vehicle firmly on 15% test ramp with no creep."),
        ("Front Tire Tread Depth", True, "content_control", "Left 8/32 in., right 8/32 in.; pressure set to 65 PSI."),
        ("Rear Tire Tread Depth", False, "glyph", "Inner right dual at 3/32 in. with shoulder wear; replace pair."),
        ("Wheel Lug Nuts and Rims", True, "content_control", "All lugs torqued to 150 ft-lb; no rim cracks detected."),
        ("Steering Linkage and Free Play", True, "glyph", "Steering wheel free play under 1.5 in.; tie rods tight."),
        ("Front and Rear Suspension", True, "content_control", "Leaf springs intact; shock absorbers dry with no leaks."),
        ("Windshield Glass and Wipers", False, "content_control", "Passenger wiper blade torn; hairline chip outside sweep."),
        ("Side and Convex Mirrors", True, "glyph", "Brackets secure; heated glass elements functional."),
        ("Horn and Reverse Backup Alarm", True, "content_control", "Cab horn clear; backup alarm audible at 30 feet."),
        ("Engine Oil and Coolant Levels", True, "glyph", "Oil clean at full mark; coolant freeze point at -34 F."),
        ("Transmission and Brake Fluid", True, "content_control", "Fluids clean and within operating range; reservoir caps tight."),
        ("Battery Terminals and Alternator", True, "glyph", "Resting 12.6 V, charging 14.2 V; terminals corrosion-free."),
        ("Exhaust Pipes and Muffler", False, "glyph", "Minor pinhole leak at rear muffler seam; weld or replace."),
        ("Seatbelts, Fire Extinguisher, and Kit", True, "content_control", "Belts latch securely; 5 lb ABC gauge green; kit sealed."),
    ]

    failed_count = sum(1 for _, passed, _, _ in inspection_items if not passed)
    passed_count = len(inspection_items) - failed_count
    assert passed_count == 14 and failed_count == 4

    remarks = [
        (
            f"Overall assessment: Unit #412 passed {passed_count} of {len(inspection_items)} inspected "
            f"components and failed {failed_count} items. Because two failed items involve service brakes "
            "and rear tire tread depth, the vehicle is placed on temporary Out-of-Service hold until "
            "corrective repairs are completed and verified."
        ),
        (
            "Priority shop work order #WO-2025-1194 has been opened to replace the front brake pads, "
            "resurface the front rotors, replace the rear right dual tire pair, install a new passenger-side "
            "wiper blade, and repair the rear muffler seam leak. Estimated shop turnaround is one business day."
        ),
        (
            "Preventive maintenance recommendation: Schedule a four-wheel alignment after installing the new "
            "rear dual tires to address the observed outer shoulder wear, and re-inspect the windshield chip "
            "at the next 5,000-mile oil service interval."
        ),
    ]

    signature_rows = [
        ["Certified Fleet Inspector", "Fleet Maintenance Supervisor"],
        ["Signature: ________________________", "Signature: ________________________"],
        ["Printed Name: Marcus T. Holloway", "Printed Name: Denise K. Patel"],
        ["Date: March 18, 2025", "Date: ________________________"],
    ]

    builder = DocTruthBuilder(
        name="vehicle_inspection",
        font_name="Calibri",
        body_size_pt=10.5,
        page_size="letter",
        margin_inches=0.75,
    )
    builder.add_title("Commercial Fleet Vehicle Inspection Report")
    builder.add_paragraph(
        "Routine quarterly safety and mechanical inspection performed prior to interstate route assignment."
    )
    builder.add_table(
        rows=vehicle_details,
        header_rows=0,
        borderless=True,
        col_widths=[2.1, 4.9],
        bold_first_col=True,
        font_size_pt=10.0,
    )

    builder.add_heading("Component Inspection Checklist", level=1)
    builder.add_paragraph(
        "Each system component below is marked in exactly one column (Pass or Fail) based on physical inspection."
    )

    checklist_rows: list[list[Any]] = [["Component", "Pass", "Fail", "Notes"]]
    for component, passed, kind, notes in inspection_items:
        assert isinstance(passed, bool)
        checklist_rows.append(
            [
                component,
                {"checkbox": True, "checked": passed, "kind": kind},
                {"checkbox": True, "checked": not passed, "kind": kind},
                notes,
            ]
        )

    builder.add_table(
        rows=checklist_rows,
        header_rows=1,
        style="Table Grid",
        col_widths=[2.0, 0.65, 0.65, 3.7],
        header_fill="E6EEF8",
        repeat_header=True,
        center_align_cols={1, 2},
        font_size_pt=9.5,
    )

    builder.add_heading("Inspector Remarks", level=1)
    for para in remarks:
        builder.add_paragraph(para)

    builder.add_heading("Inspection Sign-Off", level=1)
    builder.add_paragraph(
        "I certify that the inspection findings recorded above accurately reflect the condition of the vehicle at the time of examination."
    )
    builder.add_table(
        rows=signature_rows,
        header_rows=0,
        borderless=True,
        col_widths=[3.5, 3.5],
        bold_rows={0},
        font_size_pt=10.0,
    )

    builder.save(output_dir)


def build_rental_application(output_dir: Path) -> None:
    """2. rental_application.docx (2 pages)."""
    applicant_details = [
        ("Property Applied For", "Oakridge Commons Apartments, Unit 304B, 742 Elmwood Ave, Austin, TX 78704"),
        ("Desired Move-In Date", "June 1, 2025"),
        ("Lease Term", "12 Months (June 1, 2025 – May 31, 2026)"),
        ("Monthly Base Rent", "$2,150.00"),
        ("Full Legal Name", "Jordan M. Alvarez"),
        ("Date of Birth", "September 14, 1991"),
        ("Primary Phone", "(512) 555-0148"),
        ("Email Address", "jordan.alvarez@example.com"),
        ("Current Street Address", "1180 Barton Creek Blvd, Apt 210, Austin, TX 78746"),
        ("Current Monthly Rent", "$1,925.00"),
        ("Reason for Moving", "Relocating closer to downtown medical campus"),
        ("Total Occupants", "1 Adult (no additional adult co-applicants)"),
        ("Pets", "One neutered domestic cat (9 lbs, indoor only)"),
    ]

    employment_rows = [
        ["Employer", "Position", "Start", "End", "Monthly income"],
        ["Lone Star Health Systems", "Senior Clinical Data Analyst", "Mar 2022", "Present", "$7,200.00"],
        ["Brazos Medical Analytics", "Healthcare Data Analyst", "Aug 2019", "Feb 2022", "$5,850.00"],
        ["Capital City Diagnostics", "Operations Coordinator", "Jun 2017", "Jul 2019", "$4,400.00"],
        ["Travis County Clinic", "Patient Records Specialist", "May 2016", "May 2017", "$3,500.00"],
    ]

    reference_rows = [
        ["Name", "Relationship", "Phone", "Email", "Years Known"],
        ["Sandra Chen", "Current Property Manager", "(512) 555-0192", "schen@bartoncreekpm.com", "3"],
        ["Robert Gallagher", "Prior Landlord", "(512) 555-0177", "rgallagher@austinrentals.net", "2"],
        ["Dr. Priya Nair", "Direct Supervisor", "(512) 555-0131", "pnair@lonestarhealth.org", "3"],
        ["Hannah Morales", "Personal Reference", "(512) 555-0164", "hmorales@example.com", "7"],
    ]

    rental_terms = [
        "A non-refundable application and screening fee of $55.00 per adult applicant is due upon submission of this form.",
        "Applicants must demonstrate verifiable gross monthly income equal to at least three times the monthly base rent ($6,450.00 minimum).",
        "Upon application approval, a refundable security deposit equal to one month's rent ($2,150.00) must be paid within 48 hours to hold the unit.",
        "Occupancy is strictly limited to individuals listed on the executed lease agreement; subleasing or short-term vacation rentals are prohibited.",
        "Approved pets require a one-time pet fee of $300.00 and monthly pet rent of $25.00, plus current veterinary vaccination records.",
        "Tenants must maintain active renters liability insurance with minimum coverage of $100,000 naming Oakridge Commons LLC as an interested party.",
        "Monthly rent is due on the first day of each calendar month; payments received after the third day incur a $75.00 late fee.",
        "Failure to sign the lease agreement within five business days of approval releases the unit back to the open rental market.",
    ]

    authorization_text = (
        "I hereby certify that all information provided in this Residential Lease Rental Application is "
        "true, complete, and accurate to the best of my knowledge. I understand that any false statement "
        "or material omission is grounds for immediate denial of this application or termination of any "
        "resulting lease agreement. I authorize Oakridge Commons Property Management LLC and its "
        "designated screening agency to obtain consumer credit reports, criminal and eviction history "
        "records, and to contact my current and former employers, landlords, and references to verify "
        "the statements made herein."
    )

    signature_rows = [
        ["Applicant Signature", "Leasing Office Verification"],
        ["Signature: ________________________", "Received By: ________________________"],
        ["Printed Name: Jordan M. Alvarez", "Agent Name: Claire E. Bowman"],
        ["Date: April 24, 2025", "Date: April 24, 2025"],
    ]

    builder = DocTruthBuilder(
        name="rental_application",
        font_name="Arial",
        body_size_pt=10.0,
        page_size="letter",
        margin_inches=0.75,
    )
    builder.add_title("Residential Lease Rental Application")

    builder.add_heading("Applicant Information", level=1)
    for label, value in applicant_details:
        builder.add_label_value_line(label, value, space_after=2.5)

    builder.add_heading("Employment History", level=1)
    builder.add_paragraph(
        "Current and prior employment positions held over the preceding nine years are listed below."
    )
    builder.add_table(
        rows=employment_rows,
        header_rows=1,
        style="Table Grid",
        col_widths=[1.75, 1.85, 0.95, 0.95, 1.5],
        header_fill="E8EEF5",
        repeat_header=True,
        right_align_cols={4},
        font_size_pt=9.5,
    )

    builder.add_heading("References", level=1)
    builder.add_paragraph(
        "Landlord, professional, and personal references authorized for rental verification follow."
    )
    builder.add_table(
        rows=reference_rows,
        header_rows=1,
        style="Table Grid",
        col_widths=[1.3, 1.55, 1.15, 2.05, 0.95],
        header_fill="E8EEF5",
        repeat_header=True,
        center_align_cols={4},
        font_size_pt=9.5,
    )

    builder.add_heading("Rental Terms and Conditions", level=1)
    builder.add_numbered_list(rental_terms)

    builder.add_heading("Applicant Authorization", level=1)
    builder.add_paragraph(authorization_text)
    builder.add_table(
        rows=signature_rows,
        header_rows=0,
        borderless=True,
        col_widths=[3.5, 3.5],
        bold_rows={0},
        font_size_pt=9.5,
    )

    builder.save(output_dir)


def build_board_resolution(output_dir: Path) -> None:
    """3. board_resolution.docx (1-2 pages)."""
    company_name = "Meridian Logistics Holdings, Inc."
    meeting_details = [
        ("Resolution No.", "BR-2025-04"),
        ("Corporation", company_name),
        ("Meeting Type", "Regular Quarterly Meeting of the Board of Directors"),
        ("Date and Time", "April 10, 2025, at 10:00 AM EDT"),
        ("Location", "Executive Boardroom, 1200 Harbor Plaza, Suite 1400, Boston, MA 02110"),
        ("Quorum", "Present (7 of 7 Directors attending in person)"),
    ]

    credit_draw = Decimal("1200000")
    cash_reserves = Decimal("650000")
    total_capex = credit_draw + cash_reserves
    assert total_capex == Decimal("1850000")

    recitals = [
        (
            "WHEREAS, the Board of Directors of Meridian Logistics Holdings, Inc. (the \"Corporation\") "
            "has reviewed management's engineering feasibility study and financial return analysis for "
            "the Northeast Distribution Center Automation Upgrade Project (the \"Project\");"
        ),
        (
            f"WHEREAS, the total estimated capital expenditure for the Project is ${total_capex:,.0f}, "
            f"comprising ${credit_draw:,.0f} to be funded via a draw on the Corporation's existing "
            f"Senior Revolving Credit Facility and ${cash_reserves:,.0f} to be funded from unrestricted "
            "corporate operating cash reserves; and"
        ),
        (
            "WHEREAS, the Board has determined that executing the Project is in the best commercial and "
            "long-term financial interest of the Corporation and its stockholders."
        ),
    ]

    resolutions = [
        {
            "text": (
                f"RESOLVED, that the Board hereby approves the Capital Expenditure Plan for the "
                f"Northeast Distribution Center Automation Upgrade in an aggregate amount not to exceed "
                f"${total_capex:,.0f}, to be financed through the following sources:"
            ),
            "subitems": [
                f"Up to ${credit_draw:,.0f} drawn under the Senior Revolving Credit Facility with Harbor National Bank;",
                f"Up to ${cash_reserves:,.0f} allocated from unrestricted corporate operating cash reserves.",
            ],
        },
        {
            "text": (
                "RESOLVED, that the Chief Executive Officer and the Chief Financial Officer, acting "
                "jointly or severally, are authorized to negotiate, execute, and deliver all instruments "
                "necessary to implement the Project, including:"
            ),
            "subitems": [
                "Master equipment purchase and systems integration agreements with vetted automation vendors;",
                "Borrowing notices, compliance certificates, and customary closing documents required by Harbor National Bank;",
                "Commercial installation risk and property insurance endorsements covering all acquired equipment.",
            ],
        },
        {
            "text": (
                "RESOLVED, that the Chief Financial Officer shall provide quarterly budget-to-actual "
                "expenditure and schedule variance reports to the Audit and Finance Committee until "
                "final commissioning is certified."
            ),
            "subitems": [],
        },
        {
            "text": (
                "RESOLVED, that all prior lawful actions taken by the officers of the Corporation in "
                "connection with preliminary engineering, vendor solicitation, and lender consultation "
                "for the Project are hereby ratified, confirmed, and approved in all respects."
            ),
            "subitems": [],
        },
    ]

    # (Director, For, Against, Abstain)
    director_votes = [
        ("Arthur J. Vance (Chair)", 1, 0, 0),
        ("Evelyn S. Cho", 1, 0, 0),
        ("Martin L. Kowalski", 1, 0, 0),
        ("Patricia A. Okonkwo", 1, 0, 0),
        ("Samuel D. Reyes", 1, 0, 0),
        ("Gregory P. Thornton", 0, 1, 0),
        ("Nadia B. Haddad", 0, 0, 1),
    ]
    total_for = sum(v[1] for v in director_votes)
    total_against = sum(v[2] for v in director_votes)
    total_abstain = sum(v[3] for v in director_votes)
    assert all(v[1] + v[2] + v[3] == 1 for v in director_votes)
    assert total_for + total_against + total_abstain == len(director_votes)

    vote_rows: list[list[str]] = [["Director", "For", "Against", "Abstain"]]
    for name, v_for, v_against, v_abstain in director_votes:
        vote_rows.append([name, str(v_for), str(v_against), str(v_abstain)])
    vote_rows.append(["Total", str(total_for), str(total_against), str(total_abstain)])

    certification_text = (
        "I, Catherine R. Delgado, duly elected Corporate Secretary of Meridian Logistics Holdings, Inc., "
        "hereby certify that the foregoing is a true, complete, and correct copy of a resolution duly "
        "adopted by the Board of Directors at a regular meeting held on April 10, 2025, at which a quorum "
        "was present and acting throughout, and that said resolution remains in full force and effect."
    )

    builder = DocTruthBuilder(
        name="board_resolution",
        font_name="Times New Roman",
        body_size_pt=10.5,
        page_size="letter",
        margin_inches=0.85,
    )
    builder.add_page_header("MERIDIAN LOGISTICS HOLDINGS, INC.")
    builder.add_title("Resolution of the Board of Directors")

    for label, value in meeting_details:
        builder.add_label_value_line(label, value, space_after=2.5)

    builder.add_heading("Recitals", level=1)
    for recital in recitals:
        builder.add_paragraph(recital)

    builder.add_heading("Adopted Resolutions", level=1)
    builder.add_paragraph("NOW, THEREFORE, BE IT RESOLVED THAT:", space_after=4)
    num_id = add_custom_multilevel_numbering(builder.doc)
    builder.add_custom_multilevel_list(num_id=num_id, entries=resolutions)

    builder.add_heading("Vote Tally", level=1)
    builder.add_paragraph(
        f"The resolution passed by a vote of {total_for} in favor, {total_against} against, and {total_abstain} abstention:"
    )
    builder.add_table(
        rows=vote_rows,
        header_rows=1,
        style="Table Grid",
        col_widths=[3.2, 1.2, 1.2, 1.2],
        header_fill="E5E7EB",
        repeat_header=True,
        center_align_cols={1, 2, 3},
        bold_rows={len(vote_rows) - 1},
        font_size_pt=10.0,
    )

    builder.add_heading("Secretary's Certification", level=1)
    builder.add_paragraph(certification_text, space_after=16)
    builder.add_paragraph(
        "Signature: __________________________________      Date: April 10, 2025",
        space_after=4,
    )
    builder.add_paragraph("Catherine R. Delgado, Corporate Secretary", space_after=0)

    builder.save(output_dir)


def build_price_quotation(output_dir: Path) -> None:
    """4. price_quotation.docx (1-2 pages)."""
    letterhead_lines = [
        ("NORTHSTAR INDUSTRIAL SUPPLY CO.", 11.5, (0x1B, 0x36, 0x5D), False),
        ("480 Commerce Parkway, Suite 210, Columbus, OH 43215", 9.5, (0x4B, 0x55, 0x63), False),
        ("Tel: (614) 555-0194  |  quotes@northstarsupply.com  |  www.northstarsupply.com", 9.5, (0x4B, 0x55, 0x63), True),
    ]

    quote_meta = [
        ["Quote No.", "Q-2025-0419"],
        ["Date", "April 19, 2025"],
        ["Valid until", "May 19, 2025"],
        ["Prepared for", "Apex Precision Manufacturing LLC — Attn: David K. Lin, Plant Operations Manager"],
    ]

    # 9 items: (item_code, description, qty, unit_price)
    raw_items = [
        ("NS-4100", "Heavy-Duty Hydraulic Lift Table (4,000 lb capacity)", 2, Decimal("3250.00")),
        ("NS-4120", "Programmable Safety Light Curtain Kit (48 in. span)", 4, Decimal("850.00")),
        ("NS-4205", "Variable Frequency Drive Enclosure (15 HP, NEMA 4X)", 2, Decimal("1950.00")),
        ("NS-4310", "Modular Belt Conveyor Section (12 ft, stainless frame)", 3, Decimal("1400.00")),
        ("NS-4355", "Optical Barcode Scanner Assembly with Mounting Bracket", 4, Decimal("425.00")),
        ("NS-4402", "Industrial Refrigerated Air Compressor Dryer (60 CFM)", 1, Decimal("2100.00")),
        ("NS-4480", "Emergency Stop Pushbutton Control Station (IP65 rated)", 6, Decimal("125.00")),
        ("NS-4510", "On-Site Mechanical and Electrical Installation (per day)", 2, Decimal("950.00")),
        ("NS-4520", "Operator Training and Commissioning Verification", 1, Decimal("550.00")),
    ]
    assert len(raw_items) == 9

    line_rows: list[list[Any]] = [["Item", "Description", "Qty", "Unit price", "Line total"]]
    subtotal = Decimal("0.00")
    for code, desc, qty, unit_price in raw_items:
        line_total = unit_price * qty
        subtotal += line_total
        line_rows.append(
            [code, desc, str(qty), format_currency(unit_price), format_currency(line_total)]
        )

    discount_rate = Decimal("0.05")
    tax_rate = Decimal("0.07")
    discount = (subtotal * discount_rate).quantize(Decimal("0.01"))
    taxable = subtotal - discount
    tax = (taxable * tax_rate).quantize(Decimal("0.01"))
    grand_total = taxable + tax

    assert subtotal == Decimal("25000.00")
    assert discount == Decimal("1250.00")
    assert tax == Decimal("1662.50")
    assert grand_total == Decimal("25412.50")

    summary_start = len(line_rows)
    summary_entries = [
        ("Subtotal", format_currency(subtotal)),
        ("Discount (5%)", format_currency(-discount)),
        ("Tax (7%)", format_currency(tax)),
        ("Total", format_currency(grand_total)),
    ]
    merges: list[tuple[int, int, int, int]] = []
    for offset, (label, amount_str) in enumerate(summary_entries):
        row_idx = summary_start + offset
        line_rows.append([label, None, None, None, amount_str])
        merges.append((row_idx, 0, 1, 4))

    inclusions = [
        "Freight, crating, and insured dock-to-dock delivery to customer's Columbus facility.",
        "24-month limited parts and workmanship warranty covering all mechanical and electrical assemblies.",
        "Complete electrical schematics, PLC wiring diagrams, and printed operation and maintenance manuals.",
        "Pre-shipment Factory Acceptance Test (FAT) inspection report and calibration certificates.",
        "UL 508A control panel labeling and OSHA machine-guarding compliance documentation.",
        "90-day priority telephone and remote diagnostic technical support following commissioning.",
    ]

    deposit_30 = (grand_total * Decimal("0.30")).quantize(Decimal("0.01"))
    delivery_50 = (grand_total * Decimal("0.50")).quantize(Decimal("0.01"))
    final_20 = grand_total - deposit_30 - delivery_50
    assert deposit_30 + delivery_50 + final_20 == grand_total

    payment_terms_p1 = (
        f"Payment schedule: 30% purchase order deposit ({format_currency(deposit_30)}) due upon "
        f"order confirmation; 50% equipment delivery milestone ({format_currency(delivery_50)}) due "
        f"upon arrival at the customer's receiving dock; and the remaining 20% balance "
        f"({format_currency(final_20)}) due Net 30 days after commissioning sign-off."
    )
    payment_terms_p2 = (
        "Standard lead time is four weeks from receipt of signed purchase order and initial deposit. "
        "Payments may be remitted via ACH wire transfer or corporate check payable to Northstar "
        "Industrial Supply Co. Overdue balances beyond Net 30 are subject to a 1.5% monthly finance charge."
    )

    builder = DocTruthBuilder(
        name="price_quotation",
        font_name="Calibri",
        body_size_pt=10.5,
        page_size="letter",
        margin_inches=0.75,
    )
    for text, size_pt, color_rgb, has_border in letterhead_lines:
        builder.add_paragraph(
            text,
            size_pt=size_pt,
            color_rgb=color_rgb,
            space_before=0,
            space_after=2 if not has_border else 8,
            bottom_border=has_border,
        )

    builder.add_title("Price Quotation")
    builder.add_paragraph(
        "Commercial equipment and installation proposal submitted in response to RFP #2025-118."
    )
    builder.add_table(
        rows=quote_meta,
        header_rows=0,
        borderless=True,
        col_widths=[1.45, 5.55],
        bold_first_col=True,
        font_size_pt=10.0,
    )

    builder.add_heading("Quoted Line Items", level=1)
    builder.add_paragraph(
        "All unit prices and extended totals are stated in U.S. Dollars (USD). The 5% commercial volume discount applies before 7% Ohio sales tax."
    )
    builder.add_table(
        rows=line_rows,
        header_rows=1,
        merges=merges,
        style="Table Grid",
        col_widths=[0.85, 3.45, 0.55, 1.05, 1.1],
        header_fill="E6EEF8",
        repeat_header=True,
        right_align_cols={2, 3, 4},
        bold_rows={summary_start + 3},
        right_align_merged_rows={summary_start, summary_start + 1, summary_start + 2, summary_start + 3},
        font_size_pt=9.5,
    )

    builder.add_heading("Standard Inclusions", level=1)
    builder.add_bullet_list(inclusions)

    builder.add_heading("Payment Terms", level=1)
    builder.add_paragraph(payment_terms_p1)
    builder.add_paragraph(payment_terms_p2)

    add_page_x_of_y_footer(builder.doc, font_name="Calibri", cached_total="2")
    builder.save(output_dir)


def build_safety_audit(output_dir: Path) -> None:
    """5. safety_audit.docx (2-3 pages)."""
    audit_meta = [
        ("Facility", "Great Lakes Metal Fabrication Plant — Building B, Milwaukee, WI"),
        ("Audit Date", "April 28–30, 2025"),
        ("Reference Standard", "OSHA 29 CFR 1910 General Industry & ISO 45001:2018"),
        ("Lead Auditor", "Elena Vance, CSP — Corporate Environment, Health & Safety"),
        ("Overall Audit Status", "Conditional Pass (10 findings identified; 3 High-risk items require immediate action)"),
    ]

    findings_rows = [
        ["Area", "Finding", "Risk", "Action", "Owner"],
        [
            "Loading Dock",
            "Dock leveler #3 hydraulic lip lock failed to engage during trailer loading simulation.",
            "High",
            "Lock out Dock #3 immediately and replace hydraulic latch assembly.",
            "R. Kowalczyk",
        ],
        [
            "Chemical Storage",
            "Two 55-gallon solvent drums lacked secondary spill containment pallets and GHS labels.",
            "High",
            "Transfer drums onto 110% containment pallets and affix compliant GHS labels.",
            "M. Alvarez",
        ],
        [
            "CNC Machining Bay",
            "Interlock switch on Mill #4 enclosure door was bypassed with adhesive tape.",
            "High",
            "Remove bypass, test safety interlock circuit, and retrain shift operators.",
            "D. Okafor",
        ],
        [
            "Welding Shop",
            "Local fume extraction hood on Booth #2 measured 58 fpm face velocity (below 100 fpm target).",
            "Medium",
            "Replace clogged HEPA pre-filters and rebalance exhaust damper.",
            "T. Lindholm",
        ],
        [
            "Electrical Room",
            "Cardboard shipping pallets stored within the 36-inch clearance zone of Panel MDP-2.",
            "Medium",
            "Clear obstruction, paint yellow floor hatch markings, and post clearance sign.",
            "R. Kowalczyk",
        ],
        [
            "Packaging Line",
            "Emergency pull-cord stop on Conveyor B required excessive force to trip at tail pulley.",
            "Medium",
            "Adjust tension spring and calibrate switch actuation per manufacturer spec.",
            "D. Okafor",
        ],
        [
            "Warehouse Racking",
            "Aisle 6 upright column showed minor forklift scuffing without load capacity plaque.",
            "Medium",
            "Inspect upright plumbness, install steel column guard, and mount load plaque.",
            "S. Patel",
        ],
        [
            "Maintenance Shop",
            "Bench grinder tool rest gap measured 1/4 inch (exceeds 1/8 inch maximum clearance).",
            "Low",
            "Re-adjust work rest to 1/8 inch and tongue guard to 1/4 inch.",
            "T. Lindholm",
        ],
        [
            "Compressed Gas Yard",
            "Empty argon cylinders were commingled with full cylinders in the same chained rack.",
            "Low",
            "Segregate full and empty racks with weatherproof signage.",
            "M. Alvarez",
        ],
        [
            "East Emergency Exit",
            "Exit illumination sign battery test log had no recorded monthly check for March 2025.",
            "Low",
            "Perform 30-second test immediately and add digital calendar reminder.",
            "S. Patel",
        ],
    ]

    risk_values = [row[2] for row in findings_rows[1:]]
    assert set(risk_values) == {"High", "Medium", "Low"}
    high_cnt = risk_values.count("High")
    med_cnt = risk_values.count("Medium")
    low_cnt = risk_values.count("Low")
    assert (high_cnt, med_cnt, low_cnt) == (3, 4, 3)

    positive_observations = [
        "100% of floor personnel observed during two shift walks wore ANSI Z87.1 safety glasses and steel-toe footwear.",
        "Lockout/Tagout shadow boards in the CNC Bay were fully stocked with individually keyed locks and current energy-control diagrams.",
        "Eyewash and emergency shower stations in the Chemical Storage area passed weekly flow tests with up-to-date inspection tags.",
        "Forklift pre-shift inspection tablets showed 98% completion compliance across the preceding 60 operating days.",
    ]

    behavioral_observations = [
        "Two temporary warehouse associates lifted 45 lb carton bundles without using the adjacent vacuum lift assist.",
        "Pedestrian walkway stripes near the Packaging Line intersection were worn faint and require epoxy repainting.",
        "Three hearing-protection dispensers near the Welding Shop entrance were below 15% capacity during second shift.",
        "Extension cords used for portable inspection lamps in Maintenance Bay 2 crossed a walkway without cable ramps.",
        "First-aid cabinet #2 lacked burn-gel dressings even though its exterior inspection seal had not been updated.",
    ]

    timeline_caption = "Table 1: Corrective-Action Implementation Timeline"
    timeline_rows = [
        ["Phase", "Target Window", "Scope of Findings", "Verification Method", "Responsible Lead"],
        [
            "Phase 1: Immediate Containment",
            "Days 1–7 (by May 7, 2025)",
            "All 3 High-risk items (Dock #3, Chemical Storage, CNC Mill #4)",
            "Physical EHS sign-off, photo evidence, and functional interlock test",
            "Plant Operations Manager",
        ],
        [
            "Phase 2: Short-Term Remediation",
            "Days 8–30 (by May 30, 2025)",
            "Medium-risk operational items (Electrical clearance, Conveyor B, Racking)",
            "Floor inspection checklist and calibrated pull-force measurement",
            "Maintenance Supervisor",
        ],
        [
            "Phase 3: Engineering & Hygiene",
            "Days 31–45 (by June 14, 2025)",
            "Welding Booth #2 fume extraction restoration and walkway repainting",
            "Anemometer airflow report (>=100 fpm) and facility walk-through",
            "Facilities Engineering Lead",
        ],
        [
            "Phase 4: Housekeeping & Training",
            "Days 46–60 (by June 29, 2025)",
            "All 3 Low-risk items plus ergonomics and LOTO refresher briefings",
            "Signed training rosters and updated monthly inspection logs",
            "EHS Coordinator",
        ],
        [
            "Phase 5: Closure Verification",
            "Day 90 (July 29, 2025)",
            "Full follow-up verification across all 10 findings and 5 observations",
            "Formal Audit Closure Memo submitted to Corporate EHS",
            "Elena Vance, CSP",
        ],
    ]

    builder = DocTruthBuilder(
        name="safety_audit",
        font_name="Cambria",
        body_size_pt=10.0,
        page_size="a4",
        margin_inches=0.78,
    )
    builder.add_title("Annual Workplace Health and Safety Audit Report")
    for label, value in audit_meta:
        builder.add_label_value_line(label, value, space_after=2.5)

    builder.add_heading("Executive Summary", level=1)
    builder.add_paragraph(
        f"Corporate EHS conducted a comprehensive three-day workplace health and safety audit of "
        f"Building B from April 28 through April 30, 2025. The audit identified {len(risk_values)} "
        f"formal findings: {high_cnt} High-risk, {med_cnt} Medium-risk, and {low_cnt} Low-risk "
        "nonconformities, alongside nine qualitative field observations covering ergonomics, PPE, "
        "and housekeeping."
    )
    builder.add_paragraph(
        "Management initiated immediate containment on all three High-risk findings prior to the "
        "closing conference. Full closure of all corrective actions is scheduled within 60 days, "
        "followed by an independent 90-day verification audit on July 29, 2025."
    )

    builder.add_heading("Audit Scope and Methodology", level=1)
    builder.add_heading("Inspected Operational Zones", level=2)
    builder.add_paragraph(
        "Auditors evaluated ten functional zones across Building B: the Shipping and Loading Dock, "
        "Chemical Storage Vault, CNC Machining Bay, Welding Shop, Main Electrical Room, Automated "
        "Packaging Line, High-Bay Warehouse Racking, Maintenance Workshop, Compressed Gas Yard, and "
        "Emergency Egress Corridors. Evidence was gathered through physical walkthroughs, airflow "
        "measurements, equipment interlock testing, training record sampling, and employee interviews."
    )
    builder.add_heading("Risk Rating Criteria", level=2)
    builder.add_paragraph(
        "Each finding is categorized into one of three risk tiers. High indicates an imminent hazard "
        "capable of causing serious injury, amputation, or uncontrolled hazardous release requiring "
        "containment within 7 days. Medium reflects a moderate exposure or degraded safeguard "
        "requiring remediation within 30 to 45 days. Low represents a minor procedural, labeling, "
        "or recordkeeping gap scheduled for closure within 60 days."
    )

    builder.add_heading("Audit Findings Register", level=1)
    builder.add_paragraph(
        "The table below details every recorded audit finding, its assigned risk tier, required corrective action, and action owner."
    )
    builder.add_table(
        rows=findings_rows,
        header_rows=1,
        style="Table Grid",
        col_widths=[1.1, 2.0, 0.7, 1.95, 0.95],
        header_fill="DCE6F2",
        repeat_header=True,
        center_align_cols={2},
        font_size_pt=9.0,
        risk_col=2,
    )

    builder.add_heading("Field Observations", level=1)
    builder.add_heading("Positive Safety Practices", level=2)
    builder.add_bullet_list(positive_observations)

    builder.add_heading("Behavioral and Housekeeping Observations", level=2)
    builder.add_bullet_list(behavioral_observations)

    builder.add_heading("Corrective-Action Plan", level=1)
    builder.add_paragraph(
        "Corrective actions are sequenced by risk severity so imminent hazards are eliminated before longer-lead engineering upgrades."
    )
    cap_text = builder.add_caption(timeline_caption)
    builder.add_table(
        rows=timeline_rows,
        header_rows=1,
        caption=cap_text,
        style="Table Grid",
        col_widths=[1.25, 1.15, 1.65, 1.55, 1.1],
        header_fill="DCE6F2",
        repeat_header=True,
        font_size_pt=9.0,
    )

    builder.add_paragraph(
        "Audit Sign-Off: Elena Vance, CSP (Lead EHS Auditor) — Signature: ________________________ — Date: May 2, 2025",
        space_before=14,
        space_after=0,
    )

    builder.save(output_dir)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("Usage: python gen_bench_e.py OUTPUT_DIR\n")
        return 2

    output_dir = Path(argv[1])
    output_dir.mkdir(parents=True, exist_ok=True)

    builders = [
        build_vehicle_inspection,
        build_rental_application,
        build_board_resolution,
        build_price_quotation,
        build_safety_audit,
    ]
    for fn in builders:
        fn(output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
