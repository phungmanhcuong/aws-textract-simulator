# Test-document generator written by Google Gemini (Gemini app, Neon model, high thinking) on request for
# this project; reviewed before use (imports: python-docx, Pillow, standard library; it only writes invoice.docx, contract.docx, hr_form.docx
# into OUTPUT_DIR). Kept unchanged so the fixtures can be regenerated.
"""Generate realistic business .docx test files for AWS Textract evaluation.

Usage:
    python gen_a.py OUTPUT_DIR
"""

from decimal import Decimal
from pathlib import Path
import sys

import docx
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"

TBL_PR_ORDER = [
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
    "tblCaption",
    "tblDescription",
]

TR_PR_ORDER = [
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

TC_PR_ORDER = [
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

P_PR_ORDER = [
    "pStyle",
    "keepNext",
    "keepLines",
    "pageBreakBefore",
    "framePr",
    "widowControl",
    "numPr",
    "suppressLineNumbers",
    "pBdr",
    "shd",
    "tabs",
    "suppressAutoHyphens",
    "kinsoku",
    "wordWrap",
    "overflowPunct",
    "topLinePunct",
    "autoSpaceDE",
    "autoSpaceDN",
    "bidi",
    "adjustRightInd",
    "snapToGrid",
    "spacing",
    "ind",
    "contextualSpacing",
    "mirrorIndents",
    "suppressOverlap",
    "jc",
]


def insert_ordered(parent, child, order):
    """Insert an OOXML child element respecting schema element order."""
    tag_name = child.tag.split("}", 1)[-1]
    existing = parent.find(child.tag)
    if existing is not None:
        parent.remove(existing)
    if tag_name not in order:
        parent.append(child)
        return
    target_idx = order.index(tag_name)
    for sibling in parent:
        sib_name = sibling.tag.split("}", 1)[-1]
        if sib_name in order and order.index(sib_name) > target_idx:
            sibling.addprevious(child)
            return
    parent.append(child)


def configure_page(doc, top=0.8, bottom=0.8, left=0.8, right=0.8):
    """Configure US Letter page geometry and base Normal style."""
    section = doc.sections[0]
    section.page_width = Inches(8.5)
    section.page_height = Inches(11.0)
    section.top_margin = Inches(top)
    section.bottom_margin = Inches(bottom)
    section.left_margin = Inches(left)
    section.right_margin = Inches(right)
    section.header_distance = Inches(0.4)
    section.footer_distance = Inches(0.4)

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10)
    normal.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)
    return section


def set_table_borderless(table):
    """Explicitly remove all borders from a table."""
    tbl_pr = table._tbl.tblPr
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
    insert_ordered(tbl_pr, borders, TBL_PR_ORDER)


def set_table_cell_margins(table, top=70, bottom=70, left=110, right=110):
    """Set consistent table cell padding in twips."""
    tbl_pr = table._tbl.tblPr
    cell_mar = parse_xml(
        f'<w:tblCellMar xmlns:w="{W_NS}">'
        f'  <w:top w:w="{top}" w:type="dxa"/>'
        f'  <w:left w:w="{left}" w:type="dxa"/>'
        f'  <w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'  <w:right w:w="{right}" w:type="dxa"/>'
        "</w:tblCellMar>"
    )
    insert_ordered(tbl_pr, cell_mar, TBL_PR_ORDER)


def set_table_fixed_layout(table):
    """Force fixed column widths so Word honors explicit cell widths."""
    tbl_pr = table._tbl.tblPr
    layout = parse_xml(f'<w:tblLayout xmlns:w="{W_NS}" w:type="fixed"/>')
    insert_ordered(tbl_pr, layout, TBL_PR_ORDER)


def set_row_header(row):
    """Mark a table row as a repeating header row (w:tblHeader)."""
    tr_pr = row._tr.get_or_add_trPr()
    insert_ordered(tr_pr, OxmlElement("w:tblHeader"), TR_PR_ORDER)


def set_row_cant_split(row):
    """Prevent a table row from splitting across page boundaries."""
    tr_pr = row._tr.get_or_add_trPr()
    insert_ordered(tr_pr, OxmlElement("w:cantSplit"), TR_PR_ORDER)


def set_cell_shading(cell, fill_hex):
    """Apply background shading to a table cell."""
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = parse_xml(
        f'<w:shd xmlns:w="{W_NS}" w:val="clear" w:color="auto" w:fill="{fill_hex}"/>'
    )
    insert_ordered(tc_pr, shd, TC_PR_ORDER)


def set_paragraph_bottom_border(paragraph, color_hex="CBD5E1", sz="6"):
    """Add a bottom border rule under a paragraph."""
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = parse_xml(
        f'<w:pBdr xmlns:w="{W_NS}">'
        f'  <w:bottom w:val="single" w:sz="{sz}" w:space="4" w:color="{color_hex}"/>'
        "</w:pBdr>"
    )
    insert_ordered(p_pr, p_bdr, P_PR_ORDER)


def add_complex_field(paragraph, instr_text, cached_text, font_size_pt=9, color_hex="4B5563"):
    """Append an OOXML complex field (begin / instrText / separate / cached / end)."""
    sz_half_pt = int(font_size_pt * 2)
    rpr_inner = (
        f'<w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/>'
        f'<w:color w:val="{color_hex}"/>'
        f'<w:sz w:val="{sz_half_pt}"/><w:szCs w:val="{sz_half_pt}"/></w:rPr>'
    )
    elements = [
        parse_xml(
            f'<w:r xmlns:w="{W_NS}">{rpr_inner}<w:fldChar w:fldCharType="begin"/></w:r>'
        ),
        parse_xml(
            f'<w:r xmlns:w="{W_NS}">{rpr_inner}'
            f'<w:instrText xml:space="preserve"> {instr_text} </w:instrText></w:r>'
        ),
        parse_xml(
            f'<w:r xmlns:w="{W_NS}">{rpr_inner}<w:fldChar w:fldCharType="separate"/></w:r>'
        ),
        parse_xml(
            f'<w:r xmlns:w="{W_NS}">{rpr_inner}<w:t>{cached_text}</w:t></w:r>'
        ),
        parse_xml(
            f'<w:r xmlns:w="{W_NS}">{rpr_inner}<w:fldChar w:fldCharType="end"/></w:r>'
        ),
    ]
    for el in elements:
        paragraph._p.append(el)


def add_checkbox_sdt(paragraph, sdt_id, checked=False):
    """Append a Word 2010+ checkbox content control (w:sdt + w14:checkbox)."""
    val = "1" if checked else "0"
    glyph = "\u2612" if checked else "\u2610"
    sdt = parse_xml(
        f'<w:sdt xmlns:w="{W_NS}" xmlns:w14="{W14_NS}">'
        "  <w:sdtPr>"
        f'    <w:id w:val="{sdt_id}"/>'
        "    <w14:checkbox>"
        f'      <w14:checked w14:val="{val}"/>'
        '      <w14:checkedState w14:val="2612" w14:font="MS Gothic"/>'
        '      <w14:uncheckedState w14:val="2610" w14:font="MS Gothic"/>'
        "    </w14:checkbox>"
        "  </w:sdtPr>"
        "  <w:sdtContent>"
        "    <w:r>"
        "      <w:rPr>"
        '        <w:rFonts w:ascii="MS Gothic" w:eastAsia="MS Gothic" '
        'w:hAnsi="MS Gothic" w:cs="MS Gothic"/>'
        '        <w:sz w:val="20"/><w:szCs w:val="20"/>'
        "      </w:rPr>"
        f"      <w:t>{glyph}</w:t>"
        "    </w:r>"
        "  </w:sdtContent>"
        "</w:sdt>"
    )
    paragraph._p.append(sdt)


def add_custom_multilevel_numbering(doc):
    """Add a 3-level numbering definition (1., 1.1, (a)) to numbering.xml."""
    numbering_elm = doc.part.numbering_part.element

    existing_abs_ids = [
        int(el.get(qn("w:abstractNumId")))
        for el in numbering_elm.findall(qn("w:abstractNum"))
        if el.get(qn("w:abstractNumId")) is not None
    ]
    existing_num_ids = [
        int(el.get(qn("w:numId")))
        for el in numbering_elm.findall(qn("w:num"))
        if el.get(qn("w:numId")) is not None
    ]
    abs_id = (max(existing_abs_ids) + 1) if existing_abs_ids else 1
    num_id = (max(existing_num_ids) + 1) if existing_num_ids else 1

    abstract_num = parse_xml(
        f'<w:abstractNum xmlns:w="{W_NS}" w:abstractNumId="{abs_id}">'
        '  <w:multiLevelType w:val="multilevel"/>'
        '  <w:lvl w:ilvl="0">'
        '    <w:start w:val="1"/>'
        '    <w:numFmt w:val="decimal"/>'
        '    <w:lvlText w:val="%1."/>'
        '    <w:lvlJc w:val="left"/>'
        '    <w:pPr><w:ind w:left="360" w:hanging="360"/></w:pPr>'
        '    <w:rPr><w:b/></w:rPr>'
        "  </w:lvl>"
        '  <w:lvl w:ilvl="1">'
        '    <w:start w:val="1"/>'
        '    <w:numFmt w:val="decimal"/>'
        '    <w:lvlText w:val="%1.%2"/>'
        '    <w:lvlJc w:val="left"/>'
        '    <w:pPr><w:ind w:left="720" w:hanging="420"/></w:pPr>'
        "  </w:lvl>"
        '  <w:lvl w:ilvl="2">'
        '    <w:start w:val="1"/>'
        '    <w:numFmt w:val="lowerLetter"/>'
        '    <w:lvlText w:val="(%3)"/>'
        '    <w:lvlJc w:val="left"/>'
        '    <w:pPr><w:ind w:left="1140" w:hanging="360"/></w:pPr>'
        "  </w:lvl>"
        "</w:abstractNum>"
    )
    num = parse_xml(
        f'<w:num xmlns:w="{W_NS}" w:numId="{num_id}">'
        f'  <w:abstractNumId w:val="{abs_id}"/>'
        "</w:num>"
    )

    first_num = numbering_elm.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(abstract_num)
    else:
        numbering_elm.append(abstract_num)

    all_nums = numbering_elm.findall(qn("w:num"))
    if all_nums:
        all_nums[-1].addnext(num)
    else:
        numbering_elm.append(num)

    return num_id


def apply_num_pr(paragraph, num_id, level):
    """Attach a custom numId and indentation level to a paragraph."""
    p_pr = paragraph._p.get_or_add_pPr()
    num_pr = parse_xml(
        f'<w:numPr xmlns:w="{W_NS}">'
        f'  <w:ilvl w:val="{level}"/>'
        f'  <w:numId w:val="{num_id}"/>'
        "</w:numPr>"
    )
    insert_ordered(p_pr, num_pr, P_PR_ORDER)


def format_currency(amount):
    """Format a Decimal amount as USD currency."""
    return f"${amount:,.2f}"


# ---------------------------------------------------------------------------
# 1. invoice.docx
# ---------------------------------------------------------------------------
def build_invoice(output_path):
    doc = docx.Document()
    section = configure_page(doc, top=0.85, bottom=0.85, left=0.8, right=0.8)
    printable_width = Inches(6.9)

    # Header: company name left, INVOICE right via right-aligned tab stop
    header = section.header
    header.is_linked_to_previous = False
    hp = header.paragraphs[0]
    hp.style = doc.styles["Normal"]
    hp.paragraph_format.space_after = Pt(6)
    hp.paragraph_format.tab_stops.add_tab_stop(printable_width, WD_TAB_ALIGNMENT.RIGHT)
    r_co = hp.add_run("MERIDIAN CLOUD SYSTEMS, INC.")
    r_co.bold = True
    r_co.font.size = Pt(12)
    r_co.font.color.rgb = RGBColor(0x1E, 0x3A, 0x5F)
    hp.add_run("\t")
    r_inv = hp.add_run("INVOICE")
    r_inv.bold = True
    r_inv.font.size = Pt(16)
    r_inv.font.color.rgb = RGBColor(0x1E, 0x3A, 0x5F)
    set_paragraph_bottom_border(hp, color_hex="1E3A5F", sz="12")

    # Sender address block
    addr_p = doc.add_paragraph()
    addr_p.paragraph_format.space_before = Pt(4)
    addr_p.paragraph_format.space_after = Pt(10)
    addr_r = addr_p.add_run(
        "1200 Market Street, Suite 1400, San Francisco, CA 94102\n"
        "Tax ID: 84-2910452  |  billing@meridiancloud.example  |  +1 (415) 555-0192"
    )
    addr_r.font.size = Pt(9)
    addr_r.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

    # Borderless 2-column metadata table
    meta_rows = [
        ("Invoice No:", "INV-2025-0318"),
        ("Date:", "March 15, 2025"),
        ("Due:", "April 14, 2025 (Net 30)"),
        (
            "Customer:",
            "Northwind Logistics Corp.\n"
            "Attn: Accounts Payable — Purchase Order #PO-88421\n"
            "450 Harbor Boulevard, Suite 800, Seattle, WA 98104",
        ),
    ]
    meta_tbl = doc.add_table(rows=len(meta_rows), cols=2)
    meta_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    meta_tbl.autofit = False
    set_table_borderless(meta_tbl)
    set_table_fixed_layout(meta_tbl)
    set_table_cell_margins(meta_tbl, top=40, bottom=40, left=60, right=60)

    meta_widths = [Inches(1.35), Inches(5.55)]
    for col_idx, w in enumerate(meta_widths):
        meta_tbl.columns[col_idx].width = w

    for r_idx, (label, val) in enumerate(meta_rows):
        row = meta_tbl.rows[r_idx]
        set_row_cant_split(row)
        c0, c1 = row.cells[0], row.cells[1]
        c0.width, c1.width = meta_widths[0], meta_widths[1]
        c0.vertical_alignment = WD_ALIGN_VERTICAL.TOP
        c1.vertical_alignment = WD_ALIGN_VERTICAL.TOP

        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_before = Pt(1)
        p0.paragraph_format.space_after = Pt(1)
        rl = p0.add_run(label)
        rl.bold = True
        rl.font.color.rgb = RGBColor(0x1E, 0x3A, 0x5F)

        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_before = Pt(1)
        p1.paragraph_format.space_after = Pt(1)
        p1.add_run(val)

    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_before = Pt(4)
    spacer.paragraph_format.space_after = Pt(4)

    # Line-item table (Table Grid) with repeating header row, 8 items, merged totals
    line_items = [
        ("Cloud Infrastructure Migration & Architecture Review (hrs)", 40, Decimal("185.00")),
        ("Enterprise API Gateway Production Configuration", 1, Decimal("4250.00")),
        ("Automated Document Pipeline Integration (hrs)", 24, Decimal("175.00")),
        ("Application Security & Penetration Testing Assessment", 1, Decimal("3600.00")),
        ("PostgreSQL Schema Optimization & Query Indexing (hrs)", 16, Decimal("165.00")),
        ("Dedicated Staging Environment Provisioning (Annual)", 2, Decimal("950.00")),
        ("Engineering Team Technical Onboarding Workshop (Full Day)", 2, Decimal("1200.00")),
        ("Managed SLA Production Support Retainer (Q1 2025, mos)", 3, Decimal("850.00")),
    ]

    total_rows = 1 + len(line_items) + 3
    item_tbl = doc.add_table(rows=total_rows, cols=4)
    item_tbl.style = "Table Grid"
    item_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    item_tbl.autofit = False
    set_table_fixed_layout(item_tbl)
    set_table_cell_margins(item_tbl, top=65, bottom=65, left=95, right=95)

    col_widths = [Inches(3.75), Inches(0.75), Inches(1.15), Inches(1.25)]
    for col_idx, w in enumerate(col_widths):
        item_tbl.columns[col_idx].width = w

    # Header row
    headers = ["Description", "Qty", "Unit price", "Amount"]
    hdr_row = item_tbl.rows[0]
    set_row_header(hdr_row)
    set_row_cant_split(hdr_row)
    for col_idx, text in enumerate(headers):
        cell = hdr_row.cells[col_idx]
        cell.width = col_widths[col_idx]
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        set_cell_shading(cell, "E8EEF5")
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(2)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if col_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
        run = p.add_run(text)
        run.bold = True
        run.font.color.rgb = RGBColor(0x1E, 0x3A, 0x5F)

    # 8 line-item rows
    subtotal = Decimal("0.00")
    for idx, (desc, qty, unit_price) in enumerate(line_items, start=1):
        amount = (Decimal(qty) * unit_price).quantize(Decimal("0.01"))
        subtotal += amount
        row = item_tbl.rows[idx]
        set_row_cant_split(row)
        values = [desc, str(qty), format_currency(unit_price), format_currency(amount)]
        for col_idx, val in enumerate(values):
            cell = row.cells[col_idx]
            cell.width = col_widths[col_idx]
            cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            p.alignment = (
                WD_ALIGN_PARAGRAPH.LEFT if col_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
            )
            p.add_run(val)

    tax_rate = Decimal("0.09")
    tax = (subtotal * tax_rate).quantize(Decimal("0.01"))
    grand_total = (subtotal + tax).quantize(Decimal("0.01"))

    summary_rows = [
        ("Subtotal", format_currency(subtotal), False, None),
        ("Tax (9%)", format_currency(tax), False, None),
        ("Total", format_currency(grand_total), True, "E8EEF5"),
    ]
    merged_label_width = Inches(3.75 + 0.75 + 1.15)
    for offset, (label, amount_str, is_bold, fill) in enumerate(summary_rows):
        row = item_tbl.rows[1 + len(line_items) + offset]
        set_row_cant_split(row)
        label_cell = row.cells[0].merge(row.cells[2])
        amount_cell = row.cells[3]
        label_cell.width = merged_label_width
        amount_cell.width = col_widths[3]

        if fill:
            set_cell_shading(label_cell, fill)
            set_cell_shading(amount_cell, fill)

        lp = label_cell.paragraphs[0]
        lp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        lp.paragraph_format.space_before = Pt(2)
        lp.paragraph_format.space_after = Pt(2)
        lr = lp.add_run(label)
        lr.bold = True

        ap = amount_cell.paragraphs[0]
        ap.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        ap.paragraph_format.space_before = Pt(2)
        ap.paragraph_format.space_after = Pt(2)
        ar = ap.add_run(amount_str)
        ar.bold = is_bold

    # Payment terms paragraph
    pay_p = doc.add_paragraph()
    pay_p.paragraph_format.space_before = Pt(14)
    pay_p.paragraph_format.space_after = Pt(10)
    r_pt = pay_p.add_run("Payment terms: ")
    r_pt.bold = True
    pay_p.add_run(
        "Net 30 days from the invoice date. Remit via ACH or domestic wire to First Pacific "
        "Commercial Bank (Routing: 121000358, Account: 4820195734, SWIFT: FPCBUs66XXX) and "
        "reference Invoice INV-2025-0318. Remittance advice should be sent to "
        "ar@meridiancloud.example."
    )

    # Notes heading + List Bullet items
    notes_h = doc.add_heading("Notes", level=2)
    notes_h.paragraph_format.space_before = Pt(6)
    notes_h.paragraph_format.space_after = Pt(4)

    notes = [
        "All consulting hours listed above are backed by approved weekly timesheets under SOW-2025-02.",
        "Annual staging environment fees cover the period from March 1, 2025 through February 28, 2026.",
        "Late balances exceeding 30 days past due incur a finance charge of 1.5% per month.",
        "Please direct billing inquiries within 10 business days of receipt to billing@meridiancloud.example.",
    ]
    for note in notes:
        bp = doc.add_paragraph(note, style="List Bullet")
        bp.paragraph_format.space_before = Pt(1)
        bp.paragraph_format.space_after = Pt(2)

    # Footer: Page X of Y using PAGE and NUMPAGES complex fields
    footer = section.footer
    footer.is_linked_to_previous = False
    fp = footer.paragraphs[0]
    fp.style = doc.styles["Normal"]
    fp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    r_prefix = fp.add_run("Page ")
    r_prefix.font.size = Pt(9)
    r_prefix.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)
    add_complex_field(fp, "PAGE", "1", font_size_pt=9, color_hex="4B5563")
    r_mid = fp.add_run(" of ")
    r_mid.font.size = Pt(9)
    r_mid.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)
    add_complex_field(fp, "NUMPAGES", "1", font_size_pt=9, color_hex="4B5563")

    doc.save(output_path)


# ---------------------------------------------------------------------------
# 2. contract.docx
# ---------------------------------------------------------------------------
def build_contract(output_path):
    doc = docx.Document()
    section = configure_page(doc, top=0.85, bottom=0.85, left=0.9, right=0.9)

    # Different first-page header (w:titlePg): page 1 empty, subsequent pages labeled
    section.different_first_page_header_footer = True
    first_hdr = section.first_page_header
    first_hdr.is_linked_to_previous = False
    first_hdr.paragraphs[0].text = ""

    other_hdr = section.header
    other_hdr.is_linked_to_previous = False
    ohp = other_hdr.paragraphs[0]
    ohp.style = doc.styles["Normal"]
    ohp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    ohr = ohp.add_run("CONFIDENTIAL - Service Agreement")
    ohr.font.size = Pt(9)
    ohr.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)
    set_paragraph_bottom_border(ohp, color_hex="D1D5DB", sz="4")

    # Custom multi-level numbering (1., 1.1, (a))
    num_id = add_custom_multilevel_numbering(doc)

    def add_justified(text, space_after=6):
        p = doc.add_paragraph(text)
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.space_after = Pt(space_after)
        p.paragraph_format.line_spacing = 1.15
        return p

    def add_clause(level, text, bold_lead=None):
        p = doc.add_paragraph()
        apply_num_pr(p, num_id, level)
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.space_before = Pt(4 if level == 0 else 2)
        p.paragraph_format.space_after = Pt(5 if level == 0 else 4)
        p.paragraph_format.line_spacing = 1.15
        if bold_lead:
            lead = p.add_run(bold_lead)
            lead.bold = True
        p.add_run(text)
        return p

    # Title style heading
    title_p = doc.add_paragraph("MASTER SERVICES AGREEMENT", style="Title")
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_p.paragraph_format.space_after = Pt(4)

    sub_p = doc.add_paragraph("Agreement Reference: MSA-2025-0412  |  Effective Date: April 1, 2025")
    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub_p.paragraph_format.space_after = Pt(14)
    for r in sub_p.runs:
        r.font.size = Pt(10)
        r.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

    # Recitals (Heading 1)
    doc.add_heading("Parties and Background", level=1)
    add_justified(
        'This Master Services Agreement ("Agreement") is entered into as of April 1, 2025 '
        '("Effective Date") by and between Meridian Cloud Systems, Inc., a Delaware corporation '
        'with principal offices at 1200 Market Street, Suite 1400, San Francisco, CA 94102 '
        '("Provider"), and Northwind Logistics Corp., a Washington corporation with principal '
        'offices at 450 Harbor Boulevard, Suite 800, Seattle, WA 98104 ("Client"). Provider and '
        'Client are each referred to individually as a "Party" and collectively as the "Parties."'
    )
    add_justified(
        "WHEREAS, Provider possesses specialized technical expertise in cloud architecture, "
        "enterprise software integration, and managed infrastructure operations; and WHEREAS, "
        "Client desires to retain Provider to perform professional services and deliver software "
        "artifacts under mutually executed Statements of Work subject to the terms set forth "
        "herein; NOW, THEREFORE, in consideration of the mutual covenants and agreements contained "
        "herein, the Parties agree as follows:"
    )

    # Section 1: Scope & Governance (Heading 1 + Heading 2 + multilevel clauses)
    doc.add_heading("Scope of Services and Delivery Governance", level=1)

    add_clause(0, "Engagement Structure and Statements of Work.", bold_lead="")
    add_clause(
        1,
        "Provider shall perform the professional, advisory, and engineering services described "
        "in one or more written Statements of Work (each, an \"SOW\") executed by authorized "
        "representatives of both Parties. Each SOW shall incorporate this Agreement by reference "
        "and shall define project objectives, deliverables, acceptance criteria, milestone dates, "
        "and applicable fee schedules.",
        bold_lead="Statements of Work. ",
    )
    add_clause(
        1,
        "No SOW shall be binding unless signed by both Parties. In the event of any express "
        "conflict between the terms of this Agreement and an SOW, the terms of this Agreement "
        "shall govern unless the SOW expressly identifies the section being modified and states "
        "that such modification applies solely to that SOW.",
        bold_lead="Order of Precedence. ",
    )
    add_clause(
        2,
        "Technical specifications, service levels, and operational schedules set forth in an "
        "executed SOW shall supersede general operational descriptions in this Agreement solely "
        "with respect to the deliverables covered by that SOW.",
    )
    add_clause(
        2,
        "Commercial terms relating to limitation of liability, indemnification, confidentiality, "
        "and intellectual property ownership may not be altered except by a formal written "
        "amendment referencing this Section.",
    )
    add_clause(
        2,
        "Pre-printed terms on any Client purchase order or Provider invoice shall have no legal "
        "effect and are hereby expressly rejected by both Parties.",
    )

    doc.add_heading("Change Management and Acceptance", level=2)
    add_justified(
        "Both Parties recognize that complex enterprise engineering engagements may require "
        "controlled adjustments to scope, resource allocation, or delivery schedules as system "
        "dependencies evolve during implementation."
    )
    add_clause(
        1,
        "Either Party may request modifications to an active SOW by submitting a written Change "
        "Order detailing the proposed scope change, schedule impact, and fee adjustment. "
        "Provider shall have no obligation to perform out-of-scope work until the corresponding "
        "Change Order is executed by both Parties.",
        bold_lead="Change Orders. ",
    )
    add_clause(
        1,
        "Upon delivery of any milestone artifact, Client shall have ten (10) business days "
        "(\"Review Period\") to evaluate conformance against the written acceptance criteria in "
        "the applicable SOW. If Client identifies a material non-conformity in writing during "
        "the Review Period, Provider shall remediate the defect at no additional cost within a "
        "mutually agreed cure window.",
        bold_lead="Deliverable Acceptance. ",
    )

    # Section 2: Fees and Payment
    doc.add_heading("Commercial Terms and Intellectual Property", level=1)

    add_clause(0, "Fees, Expenses, and Invoicing.")
    add_clause(
        1,
        "Client shall pay Provider the fees specified in each SOW on either a time-and-materials "
        "or fixed-milestone basis. Unless otherwise specified, invoices are issued monthly in "
        "arrears and are due within thirty (30) calendar days from the invoice date in United "
        "States Dollars.",
        bold_lead="Payment Terms. ",
    )
    add_clause(
        1,
        "All fees are exclusive of applicable sales, use, value-added, or withholding taxes. "
        "Client shall be responsible for all transaction taxes imposed on the Services, excluding "
        "taxes measured solely by Provider's net income or payroll obligations.",
        bold_lead="Taxes and Reimbursable Expenses. ",
    )
    add_clause(
        2,
        "Reasonable out-of-pocket travel and lodging expenses pre-approved in writing by Client "
        "shall be reimbursed at actual documented cost without administrative markup.",
    )
    add_clause(
        2,
        "Client may withhold payment solely for the disputed portion of an invoice provided that "
        "Client delivers written notice specifying the basis of the dispute within fifteen (15) "
        "calendar days of invoice receipt and timely remits all undisputed amounts.",
    )

    doc.add_heading("Ownership of Work Product and Pre-Existing IP", level=2)
    add_clause(0, "Intellectual Property Rights.")
    add_clause(
        1,
        "Subject to receipt of full payment of all fees due under the relevant SOW, Provider "
        "hereby assigns to Client all right, title, and interest in and to custom software code, "
        "architecture diagrams, and written documentation created exclusively for Client under "
        "this Agreement (\"Client Deliverables\").",
        bold_lead="Assignment of Deliverables. ",
    )
    add_clause(
        1,
        "Provider retains sole and exclusive ownership of all methodologies, software libraries, "
        "deployment templates, scripts, and know-how developed prior to or independently of this "
        "Agreement (\"Provider Background IP\"). To the extent Provider Background IP is embedded "
        "in any Client Deliverable, Provider grants Client a perpetual, worldwide, non-exclusive, "
        "royalty-free license to use such Background IP internally in connection with the "
        "Client Deliverable.",
        bold_lead="Background Technology License. ",
    )

    # Section 3: Confidentiality, Warranties, Liability, Term
    doc.add_heading("Confidentiality, Liability, and Term", level=1)

    add_clause(0, "Confidential Information and Data Protection.")
    add_clause(
        1,
        "Each Party shall maintain in strict confidence all non-public technical, financial, "
        "security, and commercial information disclosed by the other Party in connection with "
        "this Agreement (\"Confidential Information\") using at least the same degree of care it "
        "uses to protect its own confidential material of similar sensitivity, and in no event "
        "less than reasonable care.",
        bold_lead="Standard of Care. ",
    )
    add_clause(
        1,
        "Confidentiality obligations shall not apply to information that the receiving Party can "
        "demonstrate by contemporaneous written records falls within any of the following "
        "exceptions:",
        bold_lead="Exclusions. ",
    )
    add_clause(
        2,
        "Information that is or becomes generally available to the public through no breach of "
        "this Agreement by the receiving Party or its representatives;",
    )
    add_clause(
        2,
        "Information independently developed by personnel of the receiving Party without use of "
        "or reference to the disclosing Party's Confidential Information; or",
    )
    add_clause(
        2,
        "Information required to be disclosed pursuant to a valid court order or regulatory "
        "subpoena, provided that the receiving Party gives prompt advance written notice where "
        "legally permissible.",
    )

    doc.add_heading("Limitation of Liability and Termination", level=2)
    add_clause(0, "Term, Termination, and Risk Allocation.")
    add_clause(
        1,
        "This Agreement commences on the Effective Date and continues for an initial term of "
        "twenty-four (24) months, renewing automatically for successive twelve (12) month periods "
        "unless either Party provides written notice of non-renewal at least sixty (60) days "
        "prior to the end of the then-current term.",
        bold_lead="Term and Renewal. ",
    )
    add_clause(
        1,
        "Either Party may terminate this Agreement or any SOW for cause upon thirty (30) days' "
        "written notice of a material breach that remains uncured at the expiration of such notice "
        "period. Client may terminate an SOW for convenience upon thirty (30) days' written notice, "
        "subject to payment for all Services performed and non-cancellable commitments incurred "
        "through the effective termination date.",
        bold_lead="Termination Rights. ",
    )
    add_clause(
        1,
        "EXCEPT FOR BREACHES OF CONFIDENTIALITY OR INDEMNIFICATION OBLIGATIONS, NEITHER PARTY "
        "SHALL BE LIABLE FOR ANY INDIRECT, INCIDENTAL, SPECIAL, CONSEQUENTIAL, OR PUNITIVE "
        "DAMAGES, INCLUDING LOST PROFITS OR BUSINESS INTERRUPTION. EACH PARTY'S AGGREGATE "
        "LIABILITY ARISING OUT OF THIS AGREEMENT SHALL NOT EXCEED THE TOTAL FEES PAID OR PAYABLE "
        "BY CLIENT UNDER THE APPLICABLE SOW DURING THE TWELVE (12) MONTHS IMMEDIATELY PRECEDING "
        "THE EVENT GIVING RISE TO LIABILITY.",
        bold_lead="Limitation of Liability. ",
    )

    add_clause(0, "Governing Law and General Provisions.")
    add_clause(
        1,
        "This Agreement shall be governed by and construed in accordance with the laws of the "
        "State of Delaware, without regard to its conflict-of-laws principles. Any dispute not "
        "resolved informally by senior executives within thirty (30) days shall be submitted to "
        "the exclusive jurisdiction of the state and federal courts located in Wilmington, Delaware.",
        bold_lead="Governing Law. ",
    )
    add_clause(
        1,
        "This Agreement, together with all executed SOWs, constitutes the entire understanding "
        "between the Parties and supersedes all prior oral or written proposals. Neither Party "
        "may assign this Agreement without the prior written consent of the other Party, except "
        "to a successor in interest in connection with a merger, acquisition, or sale of "
        "substantially all assets.",
        bold_lead="Entire Agreement and Assignment. ",
    )

    # Execution & Signature Block (borderless 2-column table)
    doc.add_heading("Execution", level=1)
    add_justified(
        "IN WITNESS WHEREOF, the Parties have caused this Master Services Agreement to be "
        "executed by their duly authorized representatives as of the Effective Date written above.",
        space_after=12,
    )

    sig_tbl = doc.add_table(rows=5, cols=2)
    sig_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    sig_tbl.autofit = False
    set_table_borderless(sig_tbl)
    set_table_fixed_layout(sig_tbl)
    set_table_cell_margins(sig_tbl, top=60, bottom=60, left=60, right=120)

    sig_widths = [Inches(3.35), Inches(3.35)]
    for col_idx, w in enumerate(sig_widths):
        sig_tbl.columns[col_idx].width = w

    sig_data = [
        ("MERIDIAN CLOUD SYSTEMS, INC. (Provider)", "NORTHWIND LOGISTICS CORP. (Client)"),
        ("Signed: ____________________________", "Signed: ____________________________"),
        ("Name:   Elena Rostova", "Name:   Marcus Vance"),
        ("Title:  VP of Professional Services", "Title:  Chief Information Officer"),
        ("Date:   ____________________________", "Date:   ____________________________"),
    ]
    for r_idx, (left_txt, right_txt) in enumerate(sig_data):
        row = sig_tbl.rows[r_idx]
        set_row_cant_split(row)
        for c_idx, txt in enumerate((left_txt, right_txt)):
            cell = row.cells[c_idx]
            cell.width = sig_widths[c_idx]
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(3 if r_idx == 1 else 1)
            p.paragraph_format.space_after = Pt(3)
            run = p.add_run(txt)
            if r_idx == 0:
                run.bold = True
                run.font.color.rgb = RGBColor(0x1E, 0x3A, 0x5F)

    doc.save(output_path)


# ---------------------------------------------------------------------------
# 3. hr_form.docx
# ---------------------------------------------------------------------------
def build_hr_form(output_path):
    doc = docx.Document()
    configure_page(doc, top=0.7, bottom=0.7, left=0.75, right=0.75)

    def add_bold_section_heading(text):
        """One-line bold paragraph in Normal style (not a Heading style)."""
        p = doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(10)
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.keep_with_next = True
        r = p.add_run(text)
        r.bold = True
        r.font.size = Pt(10.5)
        r.font.color.rgb = RGBColor(0x1E, 0x3A, 0x5F)
        set_paragraph_bottom_border(p, color_hex="CBD5E1", sz="6")
        return p

    def add_label_value(label, value):
        p = doc.add_paragraph(style="Normal")
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(2)
        rl = p.add_run(f"{label}: ")
        rl.bold = True
        p.add_run(value)
        return p

    # Form Title
    t_p = doc.add_paragraph(style="Normal")
    t_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    t_p.paragraph_format.space_before = Pt(0)
    t_p.paragraph_format.space_after = Pt(2)
    t_r = t_p.add_run("EMPLOYEE ONBOARDING & BENEFITS ENROLLMENT FORM")
    t_r.bold = True
    t_r.font.size = Pt(14)
    t_r.font.color.rgb = RGBColor(0x1E, 0x3A, 0x5F)

    sub_p = doc.add_paragraph(style="Normal")
    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub_p.paragraph_format.space_after = Pt(8)
    sub_r = sub_p.add_run("Form HR-104 (Rev. 2025.01)  |  Human Resources Operations — Confidential")
    sub_r.font.size = Pt(8.5)
    sub_r.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

    # Section 1: Label: value lines outside tables
    add_bold_section_heading("Section 1: Employee Identification")
    label_values = [
        ("Employee Name", "Daniel K. Chen"),
        ("Employee ID", "EMP-2025-0418"),
        ("Department", "Platform Engineering"),
        ("Position Title", "Senior Systems Engineer"),
        ("Start Date", "April 1, 2025"),
        ("Reporting Manager", "Priya Nair (Director of Infrastructure)"),
        ("Primary Office", "Seattle Operations Center — Floor 9, Desk 9B-14"),
    ]
    for lbl, val in label_values:
        add_label_value(lbl, val)

    # Section 2: Table Grid with BOTH Unicode checkboxes and w:sdt checkboxes
    add_bold_section_heading("Section 2: Employment Classification & Benefits Election")

    cb_tbl = doc.add_table(rows=7, cols=2)
    cb_tbl.style = "Table Grid"
    cb_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    cb_tbl.autofit = False
    set_table_fixed_layout(cb_tbl)
    set_table_cell_margins(cb_tbl, top=55, bottom=55, left=90, right=90)

    cb_widths = [Inches(2.15), Inches(4.85)]
    for col_idx, w in enumerate(cb_widths):
        cb_tbl.columns[col_idx].width = w

    # Header row
    hdr = cb_tbl.rows[0]
    set_row_header(hdr)
    set_row_cant_split(hdr)
    for col_idx, txt in enumerate(("Category", "Selection (Check All That Apply)")):
        cell = hdr.cells[col_idx]
        cell.width = cb_widths[col_idx]
        set_cell_shading(cell, "E8EEF5")
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(1)
        r = p.add_run(txt)
        r.bold = True
        r.font.color.rgb = RGBColor(0x1E, 0x3A, 0x5F)

    # Rows 1-3: Plain Unicode checkbox glyphs (☐ / ☒)
    unicode_rows = [
        ("Employment Status", "\u2612 Full-Time (Exempt)    \u2610 Part-Time    \u2610 Fixed-Term Contractor"),
        ("Work Arrangement", "\u2612 Hybrid (3 Days On-Site)    \u2610 Fully On-Site    \u2610 Remote"),
        ("Payroll Frequency", "\u2612 Bi-Weekly    \u2610 Semi-Monthly    \u2610 Monthly"),
    ]
    for offset, (cat, opts) in enumerate(unicode_rows, start=1):
        row = cb_tbl.rows[offset]
        set_row_cant_split(row)
        c0, c1 = row.cells[0], row.cells[1]
        c0.width, c1.width = cb_widths[0], cb_widths[1]
        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_after = Pt(1)
        r0 = p0.add_run(cat)
        r0.bold = True
        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_after = Pt(1)
        p1.add_run(opts)

    # Rows 4-6: Word checkbox content controls (w:sdt + w14:checkbox)
    sdt_rows = [
        (
            "Medical & Dental Plan",
            [("PPO Gold Medical", True), ("HDHP + HSA", False), ("Dental Plus", True)],
        ),
        (
            "Retirement & Transit",
            [("401(k) 6% Match", True), ("Commuter Pre-Tax Pass", True), ("ESPP Enrollment", False)],
        ),
        (
            "IT Equipment Issued",
            [("14-inch Laptop", True), ("Dual 27-inch Monitors", True), ("Corporate Mobile Phone", False)],
        ),
    ]
    next_sdt_id = 1001
    for offset, (cat, choices) in enumerate(sdt_rows, start=4):
        row = cb_tbl.rows[offset]
        set_row_cant_split(row)
        c0, c1 = row.cells[0], row.cells[1]
        c0.width, c1.width = cb_widths[0], cb_widths[1]

        p0 = c0.paragraphs[0]
        p0.paragraph_format.space_after = Pt(1)
        r0 = p0.add_run(cat)
        r0.bold = True

        p1 = c1.paragraphs[0]
        p1.paragraph_format.space_after = Pt(1)
        for idx, (label, is_checked) in enumerate(choices):
            if idx > 0:
                p1.add_run("    ")
            add_checkbox_sdt(p1, next_sdt_id, checked=is_checked)
            next_sdt_id += 1
            p1.add_run(f" {label}")

    # Section 3: Table with merged section-title row + vertically merged cells (vMerge)
    add_bold_section_heading("Section 3: Emergency Contacts & Direct Deposit")

    merge_tbl = doc.add_table(rows=8, cols=4)
    merge_tbl.style = "Table Grid"
    merge_tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    merge_tbl.autofit = False
    set_table_fixed_layout(merge_tbl)
    set_table_cell_margins(merge_tbl, top=50, bottom=50, left=80, right=80)

    m_widths = [Inches(1.55), Inches(1.85), Inches(1.75), Inches(1.85)]
    for col_idx, w in enumerate(m_widths):
        merge_tbl.columns[col_idx].width = w

    def fill_cell(cell, text, width=None, bold=False, fill=None, align=WD_ALIGN_PARAGRAPH.LEFT):
        if width is not None:
            cell.width = width
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        if fill:
            set_cell_shading(cell, fill)
        p = cell.paragraphs[0]
        p.alignment = align
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(1)
        r = p.add_run(text)
        r.bold = bold
        if fill == "1E3A5F":
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        elif fill == "E8EEF5":
            r.font.color.rgb = RGBColor(0x1E, 0x3A, 0x5F)

    for row in merge_tbl.rows:
        set_row_cant_split(row)

    # Row 0: Section-title row merged across all 4 columns
    sec_title_cell = merge_tbl.rows[0].cells[0].merge(merge_tbl.rows[0].cells[3])
    fill_cell(
        sec_title_cell,
        "EMERGENCY CONTACT & DEPENDENT INFORMATION",
        width=Inches(7.0),
        bold=True,
        fill="1E3A5F",
    )

    # Rows 1-2: Vertically merged cell in column 0 (Primary Emergency Contact)
    vm_contact = merge_tbl.cell(1, 0).merge(merge_tbl.cell(2, 0))
    fill_cell(vm_contact, "Primary Emergency Contact", width=m_widths[0], bold=True, fill="F3F6FA")
    fill_cell(merge_tbl.cell(1, 1), "Name: Mei-Ling Chen", width=m_widths[1])
    fill_cell(merge_tbl.cell(1, 2), "Relationship: Spouse", width=m_widths[2])
    fill_cell(merge_tbl.cell(1, 3), "Mobile: (206) 555-0148", width=m_widths[3])
    fill_cell(merge_tbl.cell(2, 1), "Alt. Phone: (206) 555-0199", width=m_widths[1])
    fill_cell(merge_tbl.cell(2, 2), "Email: mchen@example.net", width=m_widths[2])
    fill_cell(merge_tbl.cell(2, 3), "City: Bellevue, WA 98004", width=m_widths[3])

    # Rows 3-4: Vertically merged cell in column 0 (Covered Dependents)
    vm_dep = merge_tbl.cell(3, 0).merge(merge_tbl.cell(4, 0))
    fill_cell(vm_dep, "Covered Dependents", width=m_widths[0], bold=True, fill="F3F6FA")
    fill_cell(merge_tbl.cell(3, 1), "Mei-Ling Chen", width=m_widths[1])
    fill_cell(merge_tbl.cell(3, 2), "Spouse (DOB: 1991-07-19)", width=m_widths[2])
    fill_cell(merge_tbl.cell(3, 3), "Medical + Dental", width=m_widths[3])
    fill_cell(merge_tbl.cell(4, 1), "Lucas Chen", width=m_widths[1])
    fill_cell(merge_tbl.cell(4, 2), "Child (DOB: 2021-11-03)", width=m_widths[2])
    fill_cell(merge_tbl.cell(4, 3), "Medical + Dental", width=m_widths[3])

    # Row 5: Second section-title row merged across all 4 columns
    dd_title_cell = merge_tbl.rows[5].cells[0].merge(merge_tbl.rows[5].cells[3])
    fill_cell(
        dd_title_cell,
        "DIRECT DEPOSIT PAYROLL ALLOCATION",
        width=Inches(7.0),
        bold=True,
        fill="E8EEF5",
    )

    # Rows 6-7: Direct deposit split rows
    dd_rows = [
        ("Primary Checking", "Pacific Northwest Credit Union", "Acct Ending: ****4821", "80% of Net Pay"),
        ("Secondary Savings", "Cascade Federal Savings", "Acct Ending: ****9034", "20% of Net Pay"),
    ]
    for r_idx, row_vals in enumerate(dd_rows, start=6):
        for c_idx, val in enumerate(row_vals):
            fill_cell(
                merge_tbl.cell(r_idx, c_idx),
                val,
                width=m_widths[c_idx],
                bold=(c_idx == 0),
                align=(WD_ALIGN_PARAGRAPH.RIGHT if c_idx == 3 else WD_ALIGN_PARAGRAPH.LEFT),
            )

    # Explicit page break before final Declaration section
    doc.add_page_break()

    # Page 2: Declaration section with signature line
    add_bold_section_heading("Declaration")

    decl_paragraphs = [
        (
            "I hereby certify that all personal, employment, dependent, and banking information "
            "provided on this Employee Onboarding & Benefits Enrollment Form is complete, true, "
            "and accurate to the best of my knowledge. I understand that any intentional "
            "misrepresentation or omission of material facts may result in administrative action, "
            "including revocation of benefit elections or termination of employment."
        ),
        (
            "I acknowledge receipt of the Employee Handbook (2025 Edition), the Information "
            "Security & Acceptable Use Policy, and the Mutual Confidentiality and Inventions "
            "Assignment Agreement. I authorize Human Resources and Payroll Operations to initiate "
            "electronic direct deposits to the accounts specified in Section 3 and to make "
            "applicable pre-tax and post-tax payroll deductions corresponding to the benefit "
            "selections recorded in Section 2."
        ),
        (
            "I further agree to notify Human Resources within thirty (30) calendar days of any "
            "qualifying life event, change in residential address, or update to my emergency "
            "contact or banking instructions."
        ),
    ]
    for text in decl_paragraphs:
        p = doc.add_paragraph(text, style="Normal")
        p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(7)
        p.paragraph_format.line_spacing = 1.15

    # Summary confirmation lines outside tables
    add_label_value("Tax Withholding Form W-4 Status", "Submitted electronically via HR Portal")
    add_label_value("I-9 Employment Eligibility Verification", "Scheduled for April 1, 2025 at 09:30 AM")

    sig_spacer = doc.add_paragraph(style="Normal")
    sig_spacer.paragraph_format.space_before = Pt(18)
    sig_spacer.paragraph_format.space_after = Pt(4)

    sig_line_1 = doc.add_paragraph(style="Normal")
    sig_line_1.paragraph_format.space_after = Pt(16)
    r_es = sig_line_1.add_run("Employee Signature: ")
    r_es.bold = True
    sig_line_1.add_run("________________________________________     ")
    r_dt = sig_line_1.add_run("Date: ")
    r_dt.bold = True
    sig_line_1.add_run("___________________")

    sig_line_2 = doc.add_paragraph(style="Normal")
    sig_line_2.paragraph_format.space_after = Pt(22)
    r_pn = sig_line_2.add_run("Printed Name: ")
    r_pn.bold = True
    sig_line_2.add_run("Daniel K. Chen                                            ")
    r_id = sig_line_2.add_run("Employee ID: ")
    r_id.bold = True
    sig_line_2.add_run("EMP-2025-0418")

    # HR Verification block
    add_bold_section_heading("For Human Resources Use Only")
    add_label_value("Processed By", "Hannah Morales, HR Onboarding Specialist")
    add_label_value("Verification Status", "Pending Day-1 Original Document Check")

    hr_sig = doc.add_paragraph(style="Normal")
    hr_sig.paragraph_format.space_before = Pt(14)
    r_hs = hr_sig.add_run("HR Representative Signature: ")
    r_hs.bold = True
    hr_sig.add_run("_________________________________     ")
    r_hd = hr_sig.add_run("Date: ")
    r_hd.bold = True
    hr_sig.add_run("___________________")

    doc.save(output_path)


def main():
    if len(sys.argv) != 2:
        sys.stderr.write("Usage: python gen_a.py OUTPUT_DIR\n")
        sys.exit(2)

    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)

    build_invoice(out_dir / "invoice.docx")
    build_contract(out_dir / "contract.docx")
    build_hr_form(out_dir / "hr_form.docx")


if __name__ == "__main__":
    main()