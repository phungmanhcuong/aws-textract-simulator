#!/usr/bin/env python3
"""Build the hand-written test .docx files in ../documents/ and ../expected.json (what each file must and must not
show). Needs python-docx and Pillow.

s1_report.docx       title, headings, wrapped text, key/value lines, bullet + numbered lists, a captioned table with
                     merged cells (gridSpan, vMerge), header row and Total row, an image, a footnote, a tracked
                     insertion and deletion, hidden text, header text and a "Page X of Y" footer with fields
s2_long_table.docx   a 70-row table that crosses pages with a repeated header row, checkboxes in cells (content
                     controls and glyphs), a nested table, an explicit page break, a landscape section
s3_plain.docx        5+ pages of plain paragraphs and no table (must give zero TABLE blocks)
s4_tables.docx       an embedded title row, a label/value grid, a "Note:" paragraph and a caption below a table
"""
import io
import json
import random
from pathlib import Path

import docx
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.opc.constants import CONTENT_TYPE as CT
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn
from docx.shared import Inches
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "documents"
EXPECTED = Path(__file__).resolve().parent.parent / "expected.json"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W14_NS = "http://schemas.microsoft.com/office/word/2010/wordml"
LOREM = ("Operations improved across all regions this quarter while costs stayed within the approved budget. "
         "The team closed most open incidents within the agreed service levels and documented the remaining "
         "risks for the next review cycle.")


def field(par, instr, cached="1"):
    for kind, text in (("begin", None), ("instr", instr), ("separate", None), ("text", cached), ("end", None)):
        run = par.add_run()
        if kind == "instr":
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = f" {text} "
            run._r.append(el)
        elif kind == "text":
            run.text = text
        else:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
            run._r.append(el)


def header_row(row):
    tr_pr = row._tr.get_or_add_trPr()
    el = OxmlElement("w:tblHeader")
    el.set(qn("w:val"), "true")
    tr_pr.append(el)


def checkbox_sdt(checked: bool):
    glyph = "☒" if checked else "☐"
    return parse_xml(
        f'<w:sdt xmlns:w="{W_NS}" xmlns:w14="{W14_NS}"><w:sdtPr><w14:checkbox>'
        f'<w14:checked w14:val="{1 if checked else 0}"/><w14:checkedState w14:val="2612" w14:font="MS Gothic"/>'
        f'<w14:uncheckedState w14:val="2610" w14:font="MS Gothic"/></w14:checkbox></w:sdtPr>'
        f'<w:sdtContent><w:r><w:rPr><w:rFonts w:ascii="MS Gothic" w:hAnsi="MS Gothic"/></w:rPr>'
        f'<w:t>{glyph}</w:t></w:r></w:sdtContent></w:sdt>')


def add_footnotes(doc, notes: dict):
    body = "".join(
        f'<w:footnote w:id="{i}"><w:p><w:pPr><w:pStyle w:val="FootnoteText"/></w:pPr><w:r><w:rPr>'
        f'<w:vertAlign w:val="superscript"/></w:rPr><w:footnoteRef/></w:r><w:r><w:t xml:space="preserve"> {t}</w:t>'
        f'</w:r></w:p></w:footnote>' for i, t in notes.items())
    xml = (f'<w:footnotes xmlns:w="{W_NS}"><w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r>'
           f'</w:p></w:footnote><w:footnote w:type="continuationSeparator" w:id="0"><w:p><w:r>'
           f'<w:continuationSeparator/></w:r></w:p></w:footnote>{body}</w:footnotes>')
    part = Part(PackURI("/word/footnotes.xml"), CT.WML_FOOTNOTES, xml.encode(), doc.part.package)
    doc.part.relate_to(part, RT.FOOTNOTES)


def footnote_ref(par, nid):
    run = par.add_run()
    rpr = run._r.get_or_add_rPr()
    va = OxmlElement("w:vertAlign")
    va.set(qn("w:val"), "superscript")
    rpr.append(va)
    ref = OxmlElement("w:footnoteReference")
    ref.set(qn("w:id"), str(nid))
    run._r.append(ref)


def tracked(par, inserted: str, deleted: str):
    par._p.append(parse_xml(f'<w:ins xmlns:w="{W_NS}" w:id="91" w:author="t" w:date="2026-12-01T00:00:00Z">'
                            f'<w:r><w:t xml:space="preserve">{inserted} </w:t></w:r></w:ins>'))
    par._p.append(parse_xml(f'<w:del xmlns:w="{W_NS}" w:id="92" w:author="t" w:date="2026-12-01T00:00:00Z">'
                            f'<w:r><w:delText xml:space="preserve">{deleted} </w:delText></w:r></w:del>'))


def png_bytes():
    im = Image.new("RGB", (400, 200), (235, 240, 250))
    d = ImageDraw.Draw(im)
    for i, h in enumerate((60, 120, 90, 150)):
        d.rectangle([40 + i * 85, 180 - h, 100 + i * 85, 180], fill=(40, 90, 180))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def s1(path):
    doc = docx.Document()
    sec = doc.sections[0]
    sec.header.paragraphs[0].text = "ACME Corp Confidential"
    fp = sec.footer.paragraphs[0]
    fp.add_run("Page ")
    field(fp, "PAGE")
    fp.add_run(" of ")
    field(fp, "NUMPAGES")
    doc.add_paragraph("Quarterly Operations Report", style="Title")
    doc.add_paragraph("Prepared by: Jane Doe")
    doc.add_paragraph("Date: 2026-11-30")
    doc.add_heading("Summary", level=1)
    p = doc.add_paragraph(LOREM + " " + LOREM)
    footnote_ref(p, 1)
    p = doc.add_paragraph("Change log: ")
    tracked(p, "approved wording", "removed wording")
    p.add_run("secret hidden words").font.hidden = True
    p.add_run("final text.")
    doc.add_heading("Key points", level=2)
    for t in ("Revenue grew in every region", "Costs stayed flat", "Two new sites opened"):
        doc.add_paragraph(t, style="List Bullet")
    doc.add_paragraph("North site opened in October", style="List Bullet 2")
    for t in ("Review the budget", "Hire two engineers", "Close the audit"):
        doc.add_paragraph(t, style="List Number")
    doc.add_paragraph("Table 1: Regional results", style="Caption")
    rows = [["Region", "Q3", "Q4", "Change"], ["North", "120", "135", "12%"], ["South", "merged value", "", "5%"],
            ["East", "80", "88", "10%"], ["", "70", "75", "7%"], ["Total", "380", "418", "10%"]]
    t = doc.add_table(rows=len(rows), cols=4)
    t.style = "Table Grid"
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            t.cell(r, c).text = val
    for cell in t.rows[0].cells:
        for run in cell.paragraphs[0].runs:
            run.bold = True
    header_row(t.rows[0])
    t.cell(2, 1).merge(t.cell(2, 2))
    t.cell(3, 0).merge(t.cell(4, 0))
    doc.add_paragraph("Source: internal data")
    doc.add_heading("Chart", level=1)
    doc.add_picture(io.BytesIO(png_bytes()), width=Inches(3))
    doc.add_paragraph(LOREM)
    add_footnotes(doc, {1: "Figures are unaudited."})
    doc.save(path)
    return {
        "must_contain": ["Quarterly Operations Report", "Prepared by: Jane Doe", "Summary", "approved wording",
                         "final text.", "Revenue grew in every region", "1. Review the budget", "2. Hire two engineers",
                         "Table 1: Regional results", "Source: internal data", "Figures are unaudited.",
                         "ACME Corp Confidential", "Page 1 of"],
        "must_not_contain": ["removed wording", "secret hidden words", "NUMPAGES", "PAGE "],
        "tables": [{"rows": [["Region", "Q3", "Q4", "Change"], ["North", "120", "135", "12%"],
                             ["South", "merged value", "5%"], ["East", "80", "88", "10%"], ["70", "75", "7%"],
                             ["Total", "380", "418", "10%"]],
                    "merged": 2, "title": "Table 1: Regional results", "footer": "Source: internal data",
                    "column_header_row": 1, "summary_row": 6}],
        "layout": ["LAYOUT_TITLE", "LAYOUT_SECTION_HEADER", "LAYOUT_LIST", "LAYOUT_TABLE", "LAYOUT_FIGURE",
                   "LAYOUT_HEADER", "LAYOUT_PAGE_NUMBER", "LAYOUT_TEXT"],
        "every_page": ["ACME Corp Confidential"],
    }


def s2(path):
    doc = docx.Document()
    doc.add_heading("Inventory", level=1)
    doc.add_paragraph("Items checked during the stock count.")
    n = 70
    t = doc.add_table(rows=n + 1, cols=3)
    t.style = "Table Grid"
    for c, h in enumerate(("Item", "Quantity", "Checked")):
        t.cell(0, c).text = h
    header_row(t.rows[0])
    for r in range(1, n + 1):
        t.cell(r, 0).text = f"Item {r:03d}"
        t.cell(r, 1).text = str(r * 7 % 50 + 1)
        cp = t.cell(r, 2).paragraphs[0]
        if r % 3 == 0:
            cp._p.append(checkbox_sdt(r % 2 == 0))
        else:
            cp.add_run("☒ yes" if r % 2 == 0 else "☐ no")
    inner_cell = t.cell(5, 1)
    inner = inner_cell.add_table(rows=1, cols=2)
    inner.style = "Table Grid"
    inner.cell(0, 0).text = "inner A"
    inner.cell(0, 1).text = "inner B"
    p = doc.add_paragraph("Before the break.")
    p.add_run().add_break(docx.enum.text.WD_BREAK.PAGE)
    doc.add_paragraph("After the break.")
    sec = doc.add_section(WD_SECTION.NEW_PAGE)
    sec.orientation = WD_ORIENT.LANDSCAPE
    sec.page_width, sec.page_height = sec.page_height, sec.page_width
    doc.add_paragraph("This page is landscape.")
    doc.save(path)
    return {
        "must_contain": ["Inventory", "Item 001", "inner A", "inner B", "Item 070", "Before the break.",
                         "After the break.", "This page is landscape."],
        "must_not_contain": ["☒", "☐"],
        "repeated_header": "Item Quantity Checked",
        "checkboxes": {"total": n, "selected": sum(1 for r in range(1, n + 1) if r % 2 == 0)},
        "landscape_last_page": True,
    }


def s3(path):
    doc = docx.Document()
    rnd = random.Random(7)
    words = LOREM.replace(".", "").lower().split()
    texts = []
    for i in range(40):
        t = f"Paragraph {i + 1}. " + " ".join(rnd.choice(words) for _ in range(rnd.randint(40, 90))) + "."
        doc.add_paragraph(t)
        texts.append(t)
    doc.save(path)
    return {"must_contain": ["Paragraph 1.", "Paragraph 20.", "Paragraph 40."], "must_not_contain": [],
            "no_tables": True}


def s4(path):
    """Tables Textract labels from inside: an embedded title row with the header row under it and an embedded
    footer row; a 2-column label/value grid; a "Table N" caption below a table; a prose "Note:" paragraph."""
    doc = docx.Document()
    doc.add_heading("Quarterly figures", level=1)
    rows = [["Balance Sheet", "", ""], ["Item", "2025", "2026"], ["Cash", "120", "140"], ["Debt", "80", "60"],
            ["Figures in USD thousands, unaudited", "", ""]]
    t = doc.add_table(rows=len(rows), cols=3)
    t.style = "Table Grid"
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            if val:
                t.cell(r, c).text = val
    for cell in t.rows[1].cells:
        for run in cell.paragraphs[0].runs:
            run.bold = True
    t.cell(0, 0).merge(t.cell(0, 2))
    t.cell(4, 0).merge(t.cell(4, 2))
    doc.add_paragraph("Note: the balance sheet above was prepared for internal review only and is not final.")
    kv = doc.add_table(rows=3, cols=2)
    kv.style = "Table Grid"
    for r, (k, v) in enumerate((("Name:", "Jane Doe"), ("Department:", "Finance"), ("Phone:", "555 0100"))):
        kv.cell(r, 0).text = k
        kv.cell(r, 1).text = v
    doc.add_paragraph("")
    t3 = doc.add_table(rows=2, cols=2)
    t3.style = "Table Grid"
    for r, row in enumerate((("Plan", "Cost"), ("Basic", "10"))):
        for c, val in enumerate(row):
            t3.cell(r, c).text = val
    doc.add_paragraph("Table 3: Price list", style="Caption")
    doc.save(path)
    return {
        "must_contain": ["Quarterly figures", "Balance Sheet", "Item 2025 2026", "Figures in USD thousands",
                         "Name:", "Jane Doe", "Table 3: Price list"],
        "must_not_contain": [],
        # expectations taken from REAL Textract output for this file (real/sync/s4_tables.p1.json)
        "table_checks": [
            {"index": 0, "title_block": "Balance Sheet",
             "footer_block": "Note: the balance sheet above was prepared for internal review only and is not final.",
             "type": "STRUCTURED_TABLE"},
            {"index": 1, "header_row": None, "type": "SEMI_STRUCTURED_TABLE"},
            {"index": 2, "no_title": True},
        ],
        "layout_text": ["Note: the balance sheet above was prepared for internal review only and is not final."],
    }


def main():
    OUT.mkdir(exist_ok=True)
    expected = {}
    for name, fn in (("s1_report", s1), ("s2_long_table", s2), ("s3_plain", s3), ("s4_tables", s4)):
        expected[name] = fn(OUT / f"{name}.docx")
    EXPECTED.write_text(json.dumps(expected, indent=1, ensure_ascii=False))
    print("wrote", ", ".join(sorted(expected)))


if __name__ == "__main__":
    main()
