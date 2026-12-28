#!/usr/bin/env python3
"""Six invented office documents made with ReportLab: R/pdf/u16a_*.pdf and R/truth/u16a_*.truth.json.

Each document is laid out from the same strings that go into its truth file.
"""
import os
import json
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, LETTER, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Paragraph, Table

R = Path(__file__).resolve().parent.parent
FONTS = Path(os.environ.get("FONTS", "fonts"))  # folder with the TrueType files named below
for short, file in {"Arial": "Arial", "ArialNarrow": "Arial Narrow", "Georgia": "Georgia",
                    "Trebuchet": "Trebuchet MS"}.items():
    pdfmetrics.registerFont(TTFont(short, str(FONTS / f"{file}.ttf")))
    pdfmetrics.registerFont(TTFont(short + "-Bold", str(FONTS / f"{file} Bold.ttf")))
    pdfmetrics.registerFont(TTFont(short + "-Italic", str(FONTS / f"{file} Italic.ttf")))

BOLD = {"Times-Roman": "Times-Bold"}
ALIGN = {"L": TA_LEFT, "R": TA_RIGHT, "C": TA_CENTER, "J": TA_JUSTIFY}
N = None  # a cell covered by a merge


def bold(font):
    return BOLD.get(font, font + "-Bold")


class Box(Flowable):
    """A drawn checkbox: a square, with a cross or a tick when checked."""

    def __init__(self, checked, size=9, mark="x"):
        super().__init__()
        self.checked, self.size, self.mark = checked, size, mark
        self.hAlign = "CENTER"

    def wrap(self, *_):
        return self.size, self.size

    def draw(self):
        c, s = self.canv, self.size
        c.saveState()
        c.setStrokeColor(black)
        c.setLineWidth(0.8)
        c.rect(0, 0, s, s)
        if self.checked:
            c.setLineWidth(1.3)
            if self.mark == "x":
                c.line(1.8, 1.8, s - 1.8, s - 1.8)
                c.line(1.8, s - 1.8, s - 1.8, 1.8)
            else:
                c.lines([(1.8, s * .5, s * .42, 2), (s * .42, 2, s - 1.4, s - 1.6)])
        c.restoreState()


class Doc:
    def __init__(self, name, size, margins, font, fsize, decorate, total=None):
        self.name, self.total, self.decorate = name, total, decorate
        self.W, self.H = size
        self.left, self.right, self.top, self.bottom = margins
        self.font, self.fsize = font, fsize
        self.c = Canvas(str(R / "pdf" / f"{name}.pdf"), pagesize=size, invariant=1)
        self.t = {"document": f"{name}.pdf", "headings": [], "list_items": [], "tables": [], "checkboxes": [],
                  "fields": []}
        self.page = 1
        self.full()
        self.y = self.H - self.top
        decorate(self)

    # --- page ---
    def full(self):
        self.x, self.w = self.left, self.W - self.left - self.right

    def column(self, x, w, y):
        self.x, self.w, self.y = x, w, y

    def newpage(self):
        self.c.showPage()
        self.page += 1
        self.y = self.H - self.top
        self.decorate(self)

    def finish(self):
        self.c.showPage()
        self.c.save()
        (R / "truth" / f"{self.name}.truth.json").write_text(
            json.dumps(self.t, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    def gap(self, h):
        self.y -= h

    def text(self, x, y, s, font=None, size=None, color=black, align="L"):
        self.c.setFont(font or self.font, size or self.fsize)
        self.c.setFillColor(color)
        {"L": self.c.drawString, "R": self.c.drawRightString, "C": self.c.drawCentredString}[align](x, y, s)

    def rule(self, y=None, color=black, width=0.6, x0=None, x1=None):
        y = self.y if y is None else y
        self.c.setStrokeColor(color)
        self.c.setLineWidth(width)
        self.c.line(self.x if x0 is None else x0, y, self.x + self.w if x1 is None else x1, y)

    # --- running text ---
    def style(self, font=None, size=None, color=black, align="L", lead=1.28, **kw):
        size = size or self.fsize
        return ParagraphStyle("s", fontName=font or self.font, fontSize=size, leading=size * lead, textColor=color,
                              alignment=ALIGN[align], bulletFontName=font or self.font, bulletFontSize=size, **kw)

    def para(self, s, after=6, w=None, bullet=None, **kw):
        p = Paragraph(escape(s), self.style(**kw), bulletText=bullet)
        _, h = p.wrap(w or self.w, 9999)
        assert self.y - h >= self.bottom - 1, (self.name, self.page, "no room", s[:50])
        p.drawOn(self.c, self.x, self.y - h)
        self.y -= h + after

    def heading(self, s, level, after=5, before=8, **kw):
        self.y -= before
        self.t["headings"].append({"text": s, "level": level})
        self.para(s, after=after, **{"font": bold(self.font), **kw})

    def item(self, s, label=None, bullet="\u2022", indent=0, hang=14, after=3, **kw):
        self.t["list_items"].append({"text": s, "label": label})
        self.para(s, after=after, bullet=label or bullet, leftIndent=indent + hang, bulletIndent=indent, **kw)

    # --- form fields ---
    def field(self, x, key, value, key_w, y, w, key_font=None, val_font=None, size=None):
        """One printed pair. value None = a line to fill in, w points wide. Returns the height used."""
        size = size or self.fsize
        key_font = key_font or bold(self.font)
        self.text(x, y, key, key_font, size)
        assert pdfmetrics.stringWidth(key, key_font, size) < key_w - 1, (self.name, key)
        if value is None:
            self.rule(y - 2, black, 0.5, x + key_w, x + key_w + w)
            self.t["fields"].append({"key": key, "value": "", "kind": "blank"})
            return size * 1.28
        p = Paragraph(escape(value), self.style(font=val_font, size=size))
        _, h = p.wrap(w, 999)
        p.drawOn(self.c, x + key_w, y - h + size)
        self.t["fields"].append({"key": key, "value": value, "kind": "text"})
        return h

    def fields(self, rows, cols, row_gap=4, **kw):
        """rows of (key, value) pairs; cols = [(x, key width, value width)]."""
        for row in rows:
            base = self.y - (kw.get("size") or self.fsize)
            hs = [self.field(x, k, v, kw_, base, vw, **kw) for (k, v), (x, kw_, vw) in zip(row, cols)]
            self.y -= max(hs) + row_gap
        assert self.y >= self.bottom - row_gap - 1, (self.name, self.page, "fields run off")

    def check(self, x, y, option, checked, mark="x", size=None):
        Box(checked, mark=mark).drawOn(self.c, x, y - 1.2)
        self.t["checkboxes"].append({"checked": checked, "in_table": False, "kind": "drawn"})
        self.text(x + 14, y, option, size=size)
        self.t["fields"].append({"key": option, "value": "SELECTED" if checked else "NOT_SELECTED",
                                 "kind": "checkbox"})
        return x + 14 + pdfmetrics.stringWidth(option, self.font, size or self.fsize)

    # --- tables ---
    def table(self, rows, widths, align, style, header=1, merges=(), caption=None, size=None, bold_rows=(),
              head_color=black, head_align=None, pad=3, after=10, cell_align=None, split=False, x=None,
              valign="MIDDLE"):
        """rows: strings, None under a merge, True/False for a drawn checkbox. split: go on over the page end."""
        size, cell_align = size or self.fsize, cell_align or {}
        data = []
        for r, row in enumerate(rows):
            assert len(row) == len(widths), row
            head, out = r < header, []
            for c, v in enumerate(row):
                if v is None or v == "":
                    out.append("")
                elif isinstance(v, bool):
                    out.append(Box(v, size=8))
                else:
                    a = cell_align.get((r, c)) or ((head_align or align)[c] if head else align[c])
                    out.append(Paragraph(escape(v), self.style(
                        font=bold(self.font) if head or r in bold_rows else self.font, size=size, align=a, lead=1.2,
                        color=head_color if head else black)))
            data.append(out)
        cmds = [("VALIGN", (0, 0), (-1, -1), valign), ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("FONTSIZE", (0, 0), (-1, -1), size), ("LEADING", (0, 0), (-1, -1), size * 1.2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4), ("TOPPADDING", (0, 0), (-1, -1), pad),
                ("BOTTOMPADDING", (0, 0), (-1, -1), pad + 1)]
        cmds += [("SPAN", (c, r), (c + cs - 1, r + rs - 1)) for r, c, rs, cs in merges] + list(style)
        t = Table(data, colWidths=widths, style=cmds, repeatRows=header)
        x, total_w = self.x if x is None else x, sum(widths)
        assert x + total_w <= self.W - self.right + 1, (self.name, "table too wide", total_w)
        _, h = t.wrapOn(self.c, total_w, 9999)
        room = self.y - self.bottom
        if h <= room:
            t.drawOn(self.c, x, self.y - h)
            self.y -= h + after
            self._table(rows, 0, len(rows), header, merges, caption)
            return
        assert split, (self.name, self.page, "table does not fit", h, room)
        first, second = t.split(total_w, room)
        n = len(first._cellvalues)
        assert len(second._cellvalues) == header + len(rows) - n
        _, h = first.wrapOn(self.c, total_w, room)
        first.drawOn(self.c, x, self.y - h)
        self._table(rows, 0, n, header, merges, caption)
        self.newpage()
        _, h = second.wrapOn(self.c, total_w, 9999)
        assert h <= self.y - self.bottom
        second.drawOn(self.c, x, self.y - h)
        self.y -= h + after
        self._table(rows, n, len(rows), header, merges, None)

    def _table(self, rows, a, b, header, merges, caption):
        """Truth of rows a..b as printed on one page, with the repeated header when a > 0."""
        index = list(range(a, b)) if a == 0 else list(range(header)) + list(range(a, b))
        self.t["checkboxes"] += [{"checked": v, "in_table": True, "kind": "drawn"}
                                 for i in index for v in rows[i] if isinstance(v, bool)]
        self.t["tables"].append({
            "caption": caption, "header_rows": header,
            "cells": [["" if isinstance(v, bool) else v for v in rows[i]] for i in index],
            "merges": [[index.index(r), c, rs, cs] for r, c, rs, cs in merges if r in index]})


def build(name, size, margins, font, fsize, decorate, body):
    total = None
    for _ in range(2):  # the first pass counts the pages
        d = Doc(name, size, margins, font, fsize, decorate, total)
        body(d)
        d.finish()
        total = d.page
    print(name, total, "pages")


# ---------------------------------------------------------------- 1. laboratory report
TEAL = HexColor("#0F5E66")


def lab_page(d):
    d.c.setFillColor(TEAL)
    d.c.rect(0, d.H - 14, d.W, 14, stroke=0, fill=1)
    if d.page == 1:
        d.text(d.left, d.H - 44, "Brackenfield Diagnostic Laboratory", "Arial-Bold", 15, TEAL)
        d.text(d.left, d.H - 57, "2180 Orchard Mill Road, Suite 4, Fenwick Hollow, OH 43099", size=8)
        d.text(d.W - d.right, d.H - 44, "Client services 555-0148", size=8, align="R")
        d.text(d.W - d.right, d.H - 57, "results@brackenfield-lab.example", size=8, align="R")
        d.y = d.H - 70
    else:
        d.text(d.left, d.H - 34, "Marguerite Oakhurst, BD-26-118407", "Arial-Bold", 8.5)
        d.text(d.W - d.right, d.H - 34, "Laboratory report, continued", size=8.5, align="R")
        d.rule(d.H - 40, TEAL, 0.8)
        d.y = d.H - 56
    d.rule(42, TEAL, 0.8)
    d.text(d.left, 31, "Laboratory director Dr. Helena Strand. Printed 14 Oct 2026 16:42.", size=7.5)
    d.text(d.W - d.right, 31, f"Page {d.page} of {d.total}", size=7.5, align="R")


def lab(d):
    d.heading("Laboratory Results Report", 0, size=17, before=4, after=8)
    d.fields([
        [("Patient:", "Marguerite Oakhurst"), ("Report No:", "BD-26-118407")],
        [("Date of birth:", "03/22/1971"), ("Collected:", "10/13/2026 08:15")],
        [("Sex:", "Female"), ("Received:", "10/13/2026 11:02")],
        [("Patient ID:", "OAK-55102"), ("Reported:", "10/14/2026 16:40")],
        [("Ordered by:", "Dr. Tobias Renner, Fenwick Family Practice"), ("Specimen:", "Whole blood, serum, urine")],
        [("Fasting:", "Yes, 11 hours"), ("Status:", "Final")],
    ], [(d.left, 74, 200), (d.left + 300, 62, 154)], size=9, row_gap=3)
    d.gap(2)
    d.heading("Hematology and Chemistry", 1, size=11.5, color=TEAL)

    def sec(s):
        return [s, N, N, N, N]

    rows = [["Test", "Result", "Flag", "Units", "Reference range"],
            sec("COMPLETE BLOOD COUNT"),
            ["White blood cells", "6.8", "", "10^3/uL", "4.0 - 11.0"],
            ["Red blood cells", "4.12", "", "10^6/uL", "3.80 - 5.20"],
            ["Hemoglobin", "11.4", "L", "g/dL", "11.7 - 15.5"],
            ["Hematocrit", "34.6", "L", "%", "35.0 - 45.0"],
            ["Mean corpuscular volume", "84.0", "", "fL", "80.0 - 100.0"],
            ["Platelet count", "268", "", "10^3/uL", "150 - 400"],
            sec("COMPREHENSIVE METABOLIC PANEL"),
            ["Glucose, fasting", "118", "H", "mg/dL", "70 - 99"],
            ["Urea nitrogen", "17", "", "mg/dL", "7 - 25"],
            ["Creatinine", "0.88", "", "mg/dL", "0.50 - 1.05"],
            ["Sodium", "139", "", "mmol/L", "135 - 146"],
            ["Potassium", "4.3", "", "mmol/L", "3.5 - 5.3"],
            ["Calcium", "9.4", "", "mg/dL", "8.6 - 10.4"],
            ["Alanine aminotransferase (ALT)", "41", "H", "U/L", "6 - 29"],
            ["Albumin", "4.2", "", "g/dL", "3.6 - 5.1"],
            sec("LIPID PANEL"),
            ["Cholesterol, total", "214", "H", "mg/dL", "Less than 200"],
            ["HDL cholesterol", "52", "", "mg/dL", "Greater than 49"],
            ["Triglycerides", "145", "", "mg/dL", "Less than 150"],
            ["LDL cholesterol, calculated", "133", "H", "mg/dL", "Less than 100"]]
    secs = [i for i, r in enumerate(rows) if r[1] is None]
    st = [("LINEABOVE", (0, 0), (-1, 0), 1, TEAL), ("LINEBELOW", (0, 0), (-1, 0), 1, TEAL),
          ("LINEBELOW", (0, 1), (-1, -1), 0.25, HexColor("#B8C6C8"))]
    st += [("BACKGROUND", (0, i), (-1, i), HexColor("#E3EFF0")) for i in secs]
    d.table(rows, [190, 65, 45, 90, 126], "LRCLL", st, merges=[[i, 0, 1, 5] for i in secs], bold_rows=secs, size=9,
            pad=2.5, head_color=TEAL)
    d.para("L = below the reference range. H = above the reference range. Reference ranges apply to adult females.",
           font="Arial-Italic", size=7.5)

    d.newpage()
    d.heading("Urine Culture", 1, size=11.5, color=TEAL, before=0)
    d.fields([[("Source:", "Clean catch midstream"), ("Colony count:", "Over 100,000 CFU/mL")],
              [("Organism:", "Escherichia coli"), ("Culture status:", "Final, 48 hours")]],
             [(d.left, 62, 200), (d.left + 290, 84, 142)], size=9, row_gap=3)
    d.gap(6)
    cap = "Table 1. Antibiotic susceptibility"
    d.para(cap, font="Arial-Bold", size=8.5, after=3)
    d.table([["Antibiotic", "MIC (ug/mL)", "Interpretation"], ["Ampicillin", ">=32", "Resistant"],
             ["Cefazolin", "<=4", "Susceptible"], ["Ceftriaxone", "<=1", "Susceptible"],
             ["Ciprofloxacin", "0.5", "Intermediate"], ["Nitrofurantoin", "<=16", "Susceptible"],
             ["Trimethoprim/sulfamethoxazole", "<=20", "Susceptible"]], [180, 90, 100], "LRL",
            [("GRID", (0, 0), (-1, -1), 0.5, HexColor("#7F9A9D")), ("BACKGROUND", (0, 0), (-1, 0), HexColor("#E3EFF0"))],
            size=9, caption=cap)
    d.heading("Interpretive Comments", 1, size=11.5, color=TEAL)
    for s in ["Hemoglobin and hematocrit are slightly low with a normal cell volume. Ferritin and reticulocyte count may "
              "be useful if the finding persists.",
              "Fasting glucose is in the range associated with impaired fasting glucose. Hemoglobin A1c is suggested.",
              "ALT is mildly raised. Repeat in six to eight weeks and review current medicines and alcohol intake."]:
        d.item(s, size=9.5, after=4)
    d.heading("Tests Pending", 1, size=11.5, color=TEAL)
    d.table([["Test", "Specimen", "Expected", "Method"],
             ["25-hydroxy vitamin D", "Serum", "10/16/2026", "Liquid chromatography, tandem mass spectrometry"],
             ["Thyroid stimulating hormone", "Serum", "10/15/2026", "Chemiluminescent immunoassay"]],
            [150, 70, 76, 190], "LLLL", [("LINEBELOW", (0, 0), (-1, 0), 0.8, black)], size=9)
    d.heading("Review", 1, size=11.5, color=TEAL)
    d.fields([[("Verified by:", "Priya Lindqvist, MLS"), ("Released by:", "Dr. Helena Strand")]],
             [(d.left, 68, 190), (d.left + 290, 72, 150)], size=9)
    d.gap(8)
    d.fields([[("Reviewed by provider:", None), ("Date:", None)]],
             [(d.left, 112, 160), (d.left + 290, 34, 110)], size=9)
    d.gap(14)
    d.para("This report is confidential and is meant only for the ordering provider and the patient. Results must be read "
           "together with the clinical history. Tests marked as calculated are derived from measured values and were not "
           "measured directly. Specimens are kept for seven days after the report date; additional tests can be requested "
           "within that time if enough material remains.", size=7, color=HexColor("#444444"), align="J")


# ---------------------------------------------------------------- 2. construction progress report
RUST = HexColor("#8A3B12")


def con_page(d):
    if d.page > 1:
        d.text(d.left, d.H - 36, "Tarn Street Library Extension", "Georgia-Italic", 8.5)
        d.text(d.W - d.right, d.H - 36, "Progress Report No. 9", "Georgia-Italic", 8.5, align="R")
        d.rule(d.H - 42, RUST, 0.7)
        d.y = d.H - 58
    d.text(d.W / 2, 30, f"Corrigan & Vale Building Contractors  |  {d.page}", size=8, align="C")


def con(d):
    H1 = dict(size=12.5, color=RUST)
    d.text(d.left, d.H - 58, "CORRIGAN & VALE", "Georgia-Bold", 13, RUST)
    d.text(d.left, d.H - 71, "Building Contractors, Unit 6 Weir Yard, Aldermouth", size=8.5)
    d.rule(d.H - 80, RUST, 1.5)
    d.y = d.H - 96
    d.heading("Monthly Construction Progress Report", 0, size=18, before=0, after=10)
    d.fields([[("Project:", "Tarn Street Library Extension"), ("Report No.:", "9")],
              [("Client:", "Aldermouth District Council"), ("Period:", "1 to 30 September 2026")],
              [("Contract No.:", "ADC/L/2241"), ("Issued:", "5 October 2026")],
              [("Site manager:", "Rowan Ellery"), ("Contract sum:", "£2,486,000.00")]],
             [(d.left, 84, 180), (d.left + 280, 84, 131)], size=9.5)
    d.heading("1. Summary", 1, **H1)
    d.para("The works are 61 percent complete against a planned 64 percent. The roof covering was finished on 18 September, "
           "which makes the main hall weathertight. The three-point gap is due to the late delivery of the curtain wall "
           "frames for the north elevation. Internal partitions have been brought forward to recover part of the time, and "
           "the contract completion date of 26 February 2027 is unchanged.", align="J", lead=1.4)
    d.heading("2. Work done this period", 1, **H1)
    for s in ["Standing seam zinc roof completed, including gutters and lightning protection tapes.",
              "Ground floor slab insulation and screed laid in zones A to C.",
              "First fix electrical containment installed to the reading room and the plant room.",
              "Temporary works to the existing east wall removed after inspection by the structural engineer."]:
        d.item(s, bullet="\u2013", after=3)
    d.heading("3. Programme", 1, **H1)
    cap = "Table 1. Schedule status at 30 September 2026"
    d.para(cap, font="Georgia-Italic", size=9, after=4)
    rows = [["ID", "Activity", "Planned start", "Planned finish", "Done %", "Float (days)", "Remarks"],
            ["A10", "Site set-up and hoarding", "12 Jan 26", "23 Jan 26", "100", "0", ""],
            ["A20", "Demolition of rear annexe", "26 Jan 26", "13 Feb 26", "100", "0", "Asbestos survey clear"],
            ["A30", "Bored piling, 46 no.", "16 Feb 26", "20 Mar 26", "100", "0", "Two piles re-tested and passed"],
            ["A40", "Pile caps and ground beams", "23 Mar 26", "24 Apr 26", "100", "2", ""],
            ["A50", "Ground floor slab", "27 Apr 26", "15 May 26", "100", "0", ""],
            ["B10", "Structural steel frame", "18 May 26", "26 Jun 26", "100", "0", "Last bolts torqued 30 June"],
            ["B20", "Precast stairs and landings", "29 Jun 26", "10 Jul 26", "100", "5", ""],
            ["B30", "Metal deck and first floor slab", "29 Jun 26", "24 Jul 26", "100", "0", ""],
            ["B40", "Roof structure and zinc covering", "27 Jul 26", "18 Sep 26", "100", "0", "Finished on programme"],
            ["C10", "Brickwork, south and west elevations", "10 Aug 26", "9 Oct 26", "85", "6", ""],
            ["C20", "Curtain wall, north elevation", "7 Sep 26", "16 Oct 26", "20", "-8",
             "Frames delivered 14 days late; second crew starts 6 October"],
            ["C30", "Windows and external doors", "28 Sep 26", "23 Oct 26", "10", "3", ""],
            ["D10", "Screed and floor insulation", "7 Sep 26", "2 Oct 26", "75", "4", "Zone D after drainage test"],
            ["D20", "Partitions and dry lining", "5 Oct 26", "20 Nov 26", "15", "7", "Started early, zones A and B"],
            ["D30", "First fix mechanical", "14 Sep 26", "30 Oct 26", "30", "2", ""],
            ["D40", "First fix electrical", "14 Sep 26", "30 Oct 26", "35", "2", ""],
            ["D50", "Passenger lift installation", "2 Nov 26", "27 Nov 26", "0", "5", "Lift car approved by client"],
            ["E10", "Joinery and fitted shelving", "23 Nov 26", "15 Jan 27", "0", "0", ""],
            ["E20", "Decoration", "7 Dec 26", "29 Jan 27", "0", "0", ""],
            ["E30", "External works and planting", "4 Jan 27", "5 Feb 27", "0", "10", "Weather dependent"],
            ["F10", "Commissioning and testing", "18 Jan 27", "12 Feb 27", "0", "0", ""],
            ["F20", "Snagging and handover", "15 Feb 27", "26 Feb 27", "0", "0", ""]]
    d.table(rows, [32, 140, 58, 58, 40, 44, 123], "LLLLRRL",
            [("GRID", (0, 0), (-1, -1), 0.4, HexColor("#9A8878")), ("BACKGROUND", (0, 0), (-1, 0), RUST)],
            head_color=white, size=8.3, split=True, caption=cap, valign="TOP", pad=4.5)
    d.heading("4. Cost report", 1, **H1)
    cost = [("Preliminaries", 268000, 163480), ("Substructure", 341500, 341500), ("Frame and roof", 702300, 688250),
            ("Envelope", 418900, 176400), ("Internal finishes", 372600, 41900), ("Building services", 382700, 98300)]
    ta, tb = sum(a for _, a, _ in cost), sum(b for _, _, b in cost)
    assert ta == 2486000
    rows = [["Work section", "Contract value (£)", "Certified to date (£)", "Remaining (£)"]]
    rows += [[n, f"{a:,.2f}", f"{b:,.2f}", f"{a - b:,.2f}"] for n, a, b in cost + [("Total", ta, tb)]]
    d.table(rows, [150, 110, 120, 110], "LRRR",
            [("LINEABOVE", (0, 0), (-1, 0), 1, black), ("LINEBELOW", (0, 0), (-1, 0), 0.5, black),
             ("LINEABOVE", (0, -1), (-1, -1), 0.5, black), ("LINEBELOW", (0, -1), (-1, -1), 1.4, black)],
            bold_rows=[len(rows) - 1], size=9.2)
    d.heading("5. Matters needing a decision", 1, **H1)
    for i, s in enumerate(["Colour of the acoustic ceiling panels in the reading room. A reply is needed by 16 October.",
                           "Approval of the revised drainage route around the lime tree, drawing TSL-C-114 revision C.",
                           "Permission for Saturday working from 10 October to 14 November, 8 am to 2 pm."], 1):
        d.item(s, f"{i}.", hang=18)
    if d.y < 240:
        d.newpage()
    d.heading("6. Health and safety", 1, **H1)
    d.para("No reportable accidents took place. One near miss was logged on 9 September, when a pallet of blocks was left "
           "beyond the marked loading zone. The zone has been repainted and all drivers have been briefed again.",
           align="J", lead=1.4)
    d.gap(4)
    d.fields([[("Operatives on site (average):", "34"), ("Hours worked:", "5,712")],
              [("Toolbox talks held:", "8"), ("Days lost to weather:", "2")]],
             [(d.left, 168, 80), (d.left + 280, 122, 90)], size=9.5)
    d.gap(20)
    d.fields([[("Prepared by:", "Rowan Ellery"), ("Signature:", None)],
              [("Accepted for the client:", None), ("Date:", None)]],
             [(d.left, 134, 130), (d.left + 290, 62, 140)], size=9.5, row_gap=16)


# ---------------------------------------------------------------- 3. school timetable and notices
GREEN = HexColor("#1E6B3A")


def school_page(d):
    d.text(d.left, 28, "Larkmoor Primary School, Spring Term 2027", size=7.5, color=GREEN)
    d.text(d.W - d.right, 28, f"Page {d.page}", size=7.5, color=GREEN, align="R")


def school(d):
    title = "Class 5 Timetable and Notices"
    d.c.setFillColor(GREEN)
    d.c.rect(d.left, d.H - 92, d.w, 56, stroke=0, fill=1)
    d.t["headings"].append({"text": title, "level": 0})
    d.text(d.W / 2, d.H - 60, title, "Trebuchet-Bold", 20, white, "C")
    d.text(d.W / 2, d.H - 80, "Larkmoor Primary School, Spring Term, 5 January to 26 March 2027", size=10.5, color=white,
           align="C")
    d.y = d.H - 104
    d.fields([[("Class teacher:", "Ms. Imogen Farrant"), ("Room:", "12"), ("Assistant:", "Mr. Dele Whitcombe")]],
             [(d.left, 74, 110), (d.left + 225, 36, 40), (d.left + 345, 54, 120)], size=9.5)
    d.heading("Weekly timetable", 1, size=13, color=GREEN, before=4)
    tt = [["Time", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"],
          ["8.50 - 9.10", "Registration and assembly", N, N, N, N],
          ["9.10 - 10.10", "Mathematics", "English", "Mathematics", "English", "Mathematics"],
          ["10.10 - 10.30", "Morning break", N, N, N, N],
          ["10.30 - 11.30", "English", "Mathematics", "English", "Mathematics", "Spelling and handwriting"],
          ["11.30 - 12.20", "Science", "History", "Swimming (bus leaves 11.30)", "Science", "Music"],
          ["12.20 - 1.20", "Lunch", N, N, N, N],
          ["1.20 - 2.15", "Geography", "Physical education", "Art and design", "Computing", "French"],
          ["2.15 - 3.10", "Reading circle", "Religious studies", "Art and design", "Physical education", "Golden time"]]
    wide = (1, 3, 6)
    d.table(tt, [73, 90, 90, 90, 90, 90], "LCCCCC",
            [("GRID", (0, 0), (-1, -1), 0.7, GREEN), ("BACKGROUND", (0, 0), (-1, 0), HexColor("#CFE5D5"))]
            + [("BACKGROUND", (1, i), (-1, i), HexColor("#F4EFD9")) for i in wide],
            merges=[[i, 1, 1, 5] for i in wide], size=9, pad=4)
    gut = 22
    cw = (d.w - gut) / 2
    x1, x2, top = d.left, d.left + cw + gut, d.y - 2

    def h(s):
        d.heading(s, 1, size=12, color=GREEN, before=6, after=4)

    def p(s):
        d.para(s, size=9.3, after=5, lead=1.32)

    d.column(x1, cw, top)
    h("Welcome back")
    p("We hope every family had a restful holiday. This term Class 5 will study rivers, the Tudors, and forces in science. "
      "A reading record goes home each day and should be signed by an adult at least three times a week.")
    h("What to bring")
    for s in ["A named water bottle, plain water only", "Reading book and record, every day",
              "Swimming kit and towel on Wednesdays", "Outdoor shoes and joggers on Tuesdays and Thursdays"]:
        d.item(s, size=9.3, hang=12)
    h("Homework")
    p("Mathematics is set on Friday and is due on Wednesday. Spellings are tested each Friday morning. If homework takes "
      "more than forty minutes, please stop and write a short note in the record.")
    d.column(x2, cw, top)
    h("Dates for the diary")
    d.table([["Date", "Event"], ["Tue 5 January", "Term starts"], ["Fri 22 January", "Tudor day, costumes welcome"],
             ["Thu 4 February", "Parents' evening, 4 to 7 pm"], ["15 - 19 February", "Half-term holiday"],
             ["Wed 10 March", "River trip to Sallow Weir"], ["Fri 26 March", "Term ends at 2 pm"]],
            [90, cw - 90], "LL", [("LINEBELOW", (0, 0), (-1, 0), 0.8, GREEN),
                                  ("LINEBELOW", (0, 1), (-1, -1), 0.25, HexColor("#A9C7B2"))], size=9, pad=2.5, after=4)
    h("Clubs after school")
    p("Clubs run from 3.15 to 4.15 pm and start in the second week of term. Places are given in the order that forms are "
      "received. Children who are not collected by 4.25 pm will wait in the front office.")
    d.full()

    d.newpage()
    d.heading("Clubs and costs", 1, size=13, color=GREEN, before=0)
    d.table([["Club", "Day", "Leader", "Places", "Cost per term"], ["Chess", "Monday", "Mr. Whitcombe", "16", "Free"],
             ["Recorder group", "Tuesday", "Mrs. Osei-Lamb", "12", "£18.00"],
             ["Netball", "Wednesday", "Miss Tranter", "20", "£24.00"],
             ["Coding", "Thursday", "Ms. Farrant", "14", "£15.50"], ["Gardening", "Friday", "Mr. Pascoe", "10", "£9.00"]],
            [130, 90, 130, 70, 103], "LLLRR", [("BACKGROUND", (0, 0), (-1, 0), GREEN)]
            + [("BACKGROUND", (0, i), (-1, i), HexColor("#EAF3EC")) for i in (2, 4)], head_color=white, size=9.5, pad=4)
    top = d.y
    d.column(x1, cw, top)
    h("Lunches")
    p("Hot lunches cost £2.65 a day and are ordered by the week. Orders close at noon on the Thursday before. Please tell "
      "the office in writing about any allergy, even if we were told last year.")
    h("Absence")
    p("If your child is ill, ring the office on 555 0163 before 9.15 am on each day of absence. After sickness, children "
      "should stay at home for 48 hours.")
    p("Leave in term time can only be agreed by the head teacher. Ask for the leave form at least three weeks ahead.")
    d.column(x2, cw, top)
    h("Rules for the river trip")
    for i, s in enumerate(["Wear a waterproof coat and strong shoes or boots.", "Bring a packed lunch with no glass bottles.",
                           "Stay with your group leader at all times.", "Spending money is not needed.",
                           "The bus returns to school at about 3.40 pm."], 1):
        d.item(s, f"{i}.", size=9.3, hang=15)
    h("Lost property")
    p("Named items are returned to the classroom each Friday. Items without a name are kept in the hall for four weeks and "
      "then given to the school sale.")
    d.full()
    d.y = 330
    d.c.setDash(4, 3)
    d.rule(d.y, GREEN, 0.8)
    d.c.setDash()
    d.heading("River trip reply slip", 1, size=13, color=GREEN, before=10)
    d.para("Please return this slip to Ms. Farrant by Friday 26 February 2027.", size=9.5, after=12)
    cols = [(d.left, 104, 186), (d.left + 315, 62, 130)]
    d.fields([[("Child's name:", None), ("Class:", "5")], [("Emergency contact:", None), ("Telephone:", None)]], cols,
             size=9.5, row_gap=12)
    y = d.y - 10
    x = d.check(d.left, y, "I give permission for my child to go", False, "tick", 9.5)
    d.check(x + 30, y, "I can help as a volunteer", False, "tick", 9.5)
    y -= 20
    d.check(d.left, y, "My child needs a school packed lunch", False, "tick", 9.5)
    d.y = y - 22
    d.fields([[("Signed:", None), ("Date:", None)]], cols, size=9.5)


# ---------------------------------------------------------------- 4. packing declaration
def pack_page(d):
    d.text(d.left, 30, "Form HQ-17 rev. 04/2026", size=7)
    d.text(d.W / 2, 30, "White copy, customs. Yellow copy, carrier. Pink copy, shipper.", size=7, align="C")
    d.text(d.W - d.right, 30, f"Sheet {d.page} of {d.total}", size=7, align="R")


def pack(d):
    d.text(d.left, d.H - 46, "HARROWGATE QUAY FORWARDING CO.", "Helvetica-Bold", 12)
    d.text(d.left, d.H - 58, "Berth 9 Annex, 77 Saltmarsh Parkway, Port Ellery, WA 98199", size=8)
    d.rule(d.H - 66, black, 2)
    d.y = d.H - 72
    d.heading("PACKING DECLARATION", 0, size=16, before=2, after=3, align="C")
    d.para("To be completed by the shipper or its agent before the goods are presented for export", size=8, align="C",
           after=8)
    F = dict(size=8.5, val_font="Courier", key_font="Helvetica")
    left, right = (d.left, 92, 180), (d.left + 290, 100, 148)

    def sect(s, before=7):
        d.gap(before)
        d.c.setFillColor(HexColor("#D9D9D9"))
        d.c.rect(d.left, d.y - 14, d.w, 14, stroke=0, fill=1)
        d.t["headings"].append({"text": s, "level": 1})
        d.text(d.left + 4, d.y - 10.5, s, "Helvetica-Bold", 9)
        d.y -= 20

    sect("SECTION A - PARTIES AND TRANSPORT", 0)
    d.fields([[("Shipper", "Dunmere Ceramics Works Inc."), ("Declaration No.", "HQ-2026-07731")],
              [("Shipper address", "410 Kilnhouse Lane, Port Ellery, WA 98198"), ("Date of issue", "19 NOV 2026")],
              [("Consignee", "Van der Loew Tafelgoed B.V."), ("Vessel / voyage", "MV Solvana Reach / 118W")],
              [("Consignee address", "Havenkade 212, 3099 ZX Oosterdam"), ("Port of loading", "Port Ellery")],
              [("Notify party", "Same as consignee"), ("Port of discharge", "Oosterdam")],
              [("Container No.", "HQFU 402871 6"), ("Bill of lading No.", None)],
              [("Seal No.", None), ("Customs entry No.", None)]], [left, right], row_gap=5, **F)
    d.gap(2)

    def options(label, opts, xs):
        y = d.y - 9
        d.text(d.left, y, label, "Helvetica-Bold", 8.5)
        for x, (o, v) in zip(xs, opts):
            d.check(d.left + x, y, o, v, size=8.5)
        d.y -= 17

    options("Mode of transport", [("Sea", True), ("Air", False), ("Road", False), ("Rail", False)], (120, 200, 280, 360))
    options("Load type", [("Full container", True), ("Part container", False), ("Loose cargo", False)], (120, 230, 340))
    sect("SECTION B - GOODS DECLARED")
    goods = [("1-14", "Carton", "Glazed stoneware dinner plates, 27 cm, packed 12 per carton", "6912.00", 14, 302.4, 268.8),
             ("15-32", "Carton", "Stoneware soup bowls, 16 cm", "6912.00", 18, 324.0, 279.0),
             ("33-40", "Crate", "Terracotta garden planters, large", "6914.90", 8, 508.0, 440.0),
             ("41-46", "Carton", "Porcelain teapots with lids, individually wrapped in paper", "6911.10", 6, 81.6, 63.0),
             ("47-48", "Pallet", "Printed catalogues, no commercial value", "4911.10", 2, 96.0, 84.0)]
    rows = [["Marks and Nos.", "Package", "Description of goods", "Tariff code", "Qty", "Gross kg", "Net kg"]]
    rows += [[a, b, c, t, str(q), f"{g:.1f}", f"{n:.1f}"] for a, b, c, t, q, g, n in goods]
    rows += [["Total packages and weight", N, N, N, str(sum(g[4] for g in goods)),
              f"{sum(g[5] for g in goods):,.1f}", f"{sum(g[6] for g in goods):,.1f}"]]
    last = len(rows) - 1
    d.table(rows, [70, 50, 190, 62, 38, 66, 64], "LLLLRRR",
            [("BOX", (0, 0), (-1, -1), 1, black), ("INNERGRID", (0, 0), (-1, -1), 0.5, black)],
            merges=[[last, 0, 1, 4]], cell_align={(last, 0): "R"}, bold_rows=[last], size=8.5, after=2)
    sect("SECTION C - PACKING MATERIAL")
    d.para("Tick one box for each question. A question left open will delay release of the container.", size=8,
           font="Helvetica-Oblique", after=2)
    for label, q, yes in [("1.", "Has straw, peat, hay or used fruit cartons been used as packing?", False),
                          ("2.", "Has solid timber, such as crates or pallets, been used?", True),
                          ("3.", "If timber was used, is it treated and marked to the ISPM 15 standard?", True),
                          ("4.", "Were the goods packed at more than one address?", False)]:
        y = d.y - 9
        d.t["list_items"].append({"text": q, "label": label})
        d.text(d.left, y, label, size=8.5)
        d.text(d.left + 14, y, q, size=8.5)
        d.check(d.left + 400, y, "Yes", yes, size=8.5)
        d.check(d.left + 460, y, "No", not yes, size=8.5)
        d.y -= 16

    d.newpage()
    sect("SECTION D - DOCUMENTS ENCLOSED", 0)
    d.table([["Document", "Enclosed", "Copies", "Reference"], ["Commercial invoice", True, "3", "DCW-90412"],
             ["Packing list", True, "3", "DCW-90412-P"], ["Certificate of origin", False, "", ""],
             ["Fumigation certificate", True, "1", "FC-3387"], ["Insurance certificate", False, "", ""]],
            [190, 70, 60, 220], "LCRL", [("GRID", (0, 0), (-1, -1), 0.5, black), ("ALIGN", (1, 1), (1, -1), "CENTER")],
            size=8.5, pad=3.5, after=2)
    sect("SECTION E - SPECIAL HANDLING")
    y = d.y - 9
    for i, (o, v) in enumerate([("Keep dry", True), ("Fragile", True), ("Do not stack", False),
                                ("Temperature controlled", False), ("Dangerous goods", False), ("Oversize", False)]):
        d.check(d.left + 170 * (i % 3), y - 17 * (i // 3), o, v, size=8.5)
    d.y = y - 17 - 12
    d.fields([[("Other instructions", None)]], [(d.left, 92, 448)], row_gap=6, **F)
    sect("SECTION F - DECLARATION")
    d.para("I declare that", size=9, after=3)
    for a, s in [("(a)", "the particulars given on this form are true and complete;"),
                 ("(b)", "the container was clean and free of soil, plant material and pests when it was packed, and it was "
                         "closed and sealed in my presence;"),
                 ("(c)", "I will tell the forwarder at once if any of these particulars change before the vessel sails.")]:
        d.item(s, a, hang=20, indent=8, size=9)
    d.gap(12)
    sign = (d.left + 290, 76, 172)
    d.fields([[("Name", "Corwin Aldanto"), ("Position", "Export Supervisor")], [("Signature", None), ("Date", None)],
              [("Place", None), ("Company stamp", None)]], [left, sign], row_gap=13, **F)
    sect("FOR CUSTOMS USE ONLY")
    y = d.y - 9
    for x, o in [(0, "Released"), (100, "Held for inspection"), (240, "Refused")]:
        d.check(d.left + x, y, o, False, size=8.5)
    d.y = y - 20
    d.fields([[("Officer No.", None), ("Time", None)]], [left, sign], row_gap=10, **F)
    d.gap(6)
    d.para("False statements may lead to seizure of the goods and a penalty under the export control rules in force on the "
           "date of signature. Keep a copy of this form for five years. The forwarder acts as agent only and accepts no "
           "liability for errors made by the shipper.", size=7, align="J")


# ---------------------------------------------------------------- 5. council agenda and minutes
def council_page(d):
    if d.page > 1:
        d.text(d.left, d.H - 40, "Town of Pellham Ferry", "Times-Italic", 9.5)
        d.text(d.W - d.right, d.H - 40, "Regular Council Meeting, November 9, 2026", "Times-Italic", 9.5, align="R")
        d.y = d.H - 62
    d.text(d.W / 2, 34, f"- {d.page} -", size=10, align="C")


def council(d):
    d.text(d.W / 2, d.H - 64, "TOWN OF PELLHAM FERRY", "Times-Bold", 15, align="C")
    d.text(d.W / 2, d.H - 79, "Office of the Town Clerk, 15 Granary Square, Pellham Ferry", size=10, align="C")
    d.rule(d.H - 87, black, 0.8)
    d.rule(d.H - 89.5, black, 0.8)
    d.y = d.H - 100
    d.heading("Regular Council Meeting: Agenda and Extract of Minutes", 0, size=15, align="C", before=2, after=10)
    d.fields([[("Date:", "Monday, November 9, 2026")], [("Time:", "6:30 p.m.")],
              [("Place:", "Council Chamber, Second Floor, Town Hall")], [("Presiding:", "Mayor Lorna Castellane")]],
             [(d.left, 62, 380)], row_gap=2)
    d.heading("AGENDA", 1, size=12)
    for label, level, s in [
            ("1.", 0, "Call to Order"), ("2.", 0, "Adoption of the Agenda"), ("3.", 0, "Minutes of Previous Meetings"),
            ("3.1", 1, "Regular meeting of October 26, 2026"), ("3.2", 1, "Special budget meeting of November 2, 2026"),
            ("4.", 0, "Public Hearings"), ("4.1", 1, "Zoning Bylaw Amendment 26-14, 300 block of Cooper Street"),
            ("(a)", 2, "Report of the planning officer"), ("(b)", 2, "Written submissions"),
            ("(c)", 2, "Speakers from the public"), ("4.2", 1, "Heritage designation of the Old Ropewalk"),
            ("5.", 0, "Reports of Committees"), ("5.1", 1, "Public Works Committee"),
            ("(a)", 2, "Contract award for the Mill Bridge deck repair"), ("(b)", 2, "Winter road maintenance plan"),
            ("5.2", 1, "Finance Committee, third quarter statement"), ("6.", 0, "New Business"), ("7.", 0, "Adjournment")]:
        d.item(s, label, indent=[8, 30, 58][level], hang=[22, 28, 22][level], after=2.5)
    d.gap(4)
    d.para("Persons who wish to speak at a public hearing should give their name to the clerk before 6:15 p.m. Each speaker "
           "has up to five minutes. Large print copies of this agenda are kept at the front desk.", font="Times-Italic",
           size=10)

    d.newpage()
    d.heading("EXTRACT OF MINUTES", 1, size=12, before=0)
    d.fields([[("Members present:", "Mayor Castellane; Councillors Adair, Brandvold, Iyer, Montrose, Pell and Quist")],
              [("Absent with notice:", "None")],
              [("Staff present:", "Edwin Harcastle, Town Manager; Sunniva Bright, Town Clerk")]],
             [(d.left, 108, 360)], row_gap=3)
    B = dict(align="J", lead=1.25)

    def h2(s):
        d.heading(s, 2, size=11.5, before=7, after=4)

    h2("4.1 Zoning Bylaw Amendment 26-14")
    d.para("The planning officer described the request to rezone three lots on Cooper Street from Light Industrial to Mixed "
           "Use. Eleven written submissions were received, eight in favor and three opposed. Two residents spoke about "
           "parking and evening noise.", **B)
    d.para("Moved by Councillor Iyer, seconded by Councillor Pell, that Bylaw Amendment 26-14 be given second reading, "
           "subject to the following conditions:", after=4, **B)
    for a, deep, s in [("(a)", 0, "that at least 24 off-street parking spaces be provided, of which:"),
                       ("(i)", 1, "two are accessible spaces next to the main entrance; and"),
                       ("(ii)", 1, "four have wiring for vehicle charging;"),
                       ("(b)", 0, "that deliveries take place only between 7:00 a.m. and 8:00 p.m.; and"),
                       ("(c)", 0, "that a landscape plan be filed before a building permit is issued.")]:
        d.item(s, a, indent=44 if deep else 20, hang=24)
    d.gap(3)
    d.para("Motion carried, 5 to 2.", font="Times-Bold")
    h2("5.1 Public Works Committee")
    d.para("Councillor Brandvold presented the bids for the Mill Bridge deck repair. The engineer's estimate was "
           "$412,000.00. All three bids included the required security.", **B)
    bids = [("Stonecroft Bridgeworks Ltd.", 378450, 21900), ("Ravensby Civil Inc.", 391200, 18750),
            ("Tidewell and Sons", 425000, 24300)]
    d.table([["Bidder", "Base bid", "Alternate 1", "Total"]]
            + [[n, f"${a:,.2f}", f"${b:,.2f}", f"${a + b:,.2f}"] for n, a, b in bids], [180, 90, 90, 90], "LRRR",
            [("LINEBELOW", (0, 0), (-1, 0), 0.6, black)], x=d.left + 9, pad=2, size=10.5)
    d.para("Moved by Councillor Brandvold, seconded by Councillor Quist, that the contract be awarded to Stonecroft "
           f"Bridgeworks Ltd. for the total of ${378450 + 21900:,.2f}, and that the Town Manager be authorized to sign it.",
           **B)
    d.para("Motion carried unanimously.", font="Times-Bold")

    d.newpage()
    h2("5.2 Finance Committee")
    d.para("The Finance Committee tabled the statement for the quarter ended September 30, 2026. Revenue from building "
           "permits was above budget, and snow removal costs will fall in the fourth quarter.", **B)
    fin = [("Property tax", 1840000, 1838215), ("Permits and fees", 96500, 121340),
           ("Provincial grants", 310000, 310000), ("Interest", 14200, 16905)]
    fin.append(("Total revenue", sum(x[1] for x in fin), sum(x[2] for x in fin)))

    def v(n):
        return f"({-n:,})" if n < 0 else f"{n:,}"

    d.table([["Revenue", "Budget ($)", "Actual ($)", "Variance ($)"]] + [[n, v(a), v(b), v(b - a)] for n, a, b in fin],
            [168, 100, 100, 100], "LRRR",
            [("BOX", (0, 0), (-1, -1), 0.8, black), ("LINEBELOW", (0, 0), (-1, 0), 0.8, black),
             ("LINEAFTER", (0, 0), (-2, -1), 0.4, black), ("LINEABOVE", (0, -1), (-1, -1), 0.8, black)],
            bold_rows=[5], pad=2.5, size=10.5)
    h2("6. New Business")
    for a, s in [("6.1", "Councillor Montrose asked for a report on the condition of the public dock. The Town Manager will "
                         "report on December 14, 2026."),
                 ("6.2", "Councillor Adair gave notice of a motion to extend library hours on Saturdays from January 2027."),
                 ("6.3", "The clerk reminded members that:")]:
        d.item(s, a, hang=28, **B)
    for a, s in [("(a)", "declarations of interest are due by November 30, 2026; and"),
                 ("(b)", "the next regular meeting starts one hour early, at 5:30 p.m.")]:
        d.item(s, a, indent=28, hang=24)
    h2("Recorded vote on Item 4.1")
    d.table([["Member", "For", "Against"], ["Mayor Castellane", "X", ""], ["Councillor Adair", "", "X"],
             ["Councillor Brandvold", "X", ""], ["Councillor Iyer", "X", ""], ["Councillor Montrose", "", "X"],
             ["Councillor Pell", "X", ""], ["Councillor Quist", "X", ""]], [160, 60, 60], "LCC",
            [("GRID", (0, 0), (-1, -1), 0.5, black)], pad=1.5, size=10.5)
    h2("7. Adjournment")
    d.para("The meeting was adjourned at 8:52 p.m. on a motion by Councillor Pell.", **B)
    d.gap(14)
    cols = [(d.left, 88, 130), (d.left + 244, 66, 150)]
    d.fields([[("Mayor:", None), ("Town Clerk:", None)], [("Date approved:", None)]], cols, row_gap=14)


# ---------------------------------------------------------------- 6. utility tariff sheet
BLUE = HexColor("#1F3F77")


def tariff_page(d):
    d.c.setFillColor(BLUE)
    d.c.rect(0, 0, 16, d.H, stroke=0, fill=1)
    d.text(d.left, 24, "Quillmere Water and Power, annual tariff sheet 2027. All prices exclude sales tax unless stated.",
           size=8)
    d.text(d.W - d.right, 24, f"{d.page} / {d.total}", "ArialNarrow-Bold", 9, align="R")


def tariff(d):
    H1 = dict(size=14, color=BLUE)
    grid = ("GRID", (0, 0), (-1, -1), 0.5, HexColor("#7D8FB0"))
    d.text(d.W - d.right, d.H - 44, "QUILLMERE WATER AND POWER", "ArialNarrow-Bold", 12, BLUE, "R")
    d.text(d.W - d.right, d.H - 57, "Regulated services division", size=9, align="R")
    d.heading("Annual Tariff Sheet 2027", 0, size=22, color=BLUE, before=0, after=6, w=430)
    d.fields([[("Valid from:", "1 January 2027"), ("Tariff code:", "QWP-T27"), ("Approved by:", "Regional Utilities Board"),
               ("Decision:", "RUB 26/0418")]],
             [(d.left, 52, 90), (d.left + 170, 56, 80), (d.left + 330, 60, 130), (d.left + 550, 46, 90)], size=10)
    d.heading("Electricity", 1, before=4, **H1)
    rows = [["Tariff", "Customer class", "Standing charge (€/month)", "Energy price (€/kWh)", N, N, N,
             "Demand charge (€/kW)", N],
            [N, N, N, "Winter (Nov - Mar)", N, "Summer (Apr - Oct)", N, "Winter", "Summer"],
            [N, N, N, "Peak", "Off-peak", "Peak", "Off-peak", N, N],
            ["E1", "Household, single rate", "9.80", "0.2140", N, "0.1985", N, "-", "-"],
            ["E2", "Household, day and night", "11.25", "0.2465", "0.1520", "0.2210", "0.1390", "-", "-"],
            ["E3", "Household with heat pump", "11.25", "0.2280", "0.1375", "0.2095", "0.1290", "-", "-"],
            ["E4", "Small business up to 50 kW", "18.60", "0.2315", "0.1640", "0.2120", "0.1505", "4.10", "2.85"],
            ["E5", "Business 51 to 500 kW", "64.00", "0.1890", "0.1310", "0.1745", "0.1225", "7.95", "5.60"],
            ["E6", "Industry above 500 kW, medium voltage", "215.00", "0.1605", "0.1140", "0.1490", "0.1075", "9.40", "6.75"],
            ["E7", "Street lighting, unmetered", "3.50", "0.1720", N, "0.1580", N, "-", "-"]]
    merges = [[0, 0, 3, 1], [0, 1, 3, 1], [0, 2, 3, 1], [0, 3, 1, 4], [0, 7, 1, 2], [1, 3, 1, 2], [1, 5, 1, 2],
              [1, 7, 2, 1], [1, 8, 2, 1]] + [[r, c, 1, 2] for r in (3, 9) for c in (3, 5)]
    d.table(rows, [40, 205, 90, 70, 70, 70, 70, 70, 70], "LLRRRRRRR",
            [grid, ("BACKGROUND", (0, 0), (-1, 2), HexColor("#DCE4F2"))], header=3, merges=merges, head_align="LLCCCCCCC",
            head_color=BLUE, cell_align={(r, c): "C" for r in (3, 9) for c in (3, 5)}, size=10)
    d.para("Peak hours are 7 am to 9 pm on working days. All other hours and public holidays are off-peak. Demand is the "
           "highest quarter-hour value measured in the month.", size=9, after=4)
    d.heading("Example bill, tariff E1, 300 kWh in January", 2, size=11, color=BLUE, before=5, after=3)
    standing, energy = 9.80, round(300 * .2140, 2)
    tax = round((standing + energy) * .2, 2)
    d.table([["Item", "Quantity", "Price (€)", "Amount (€)"], ["Standing charge", "1 month", "9.80", f"{standing:.2f}"],
             ["Energy, single rate", "300 kWh", "0.2140", f"{energy:.2f}"], ["Sales tax 20%", "", "", f"{tax:.2f}"],
             ["Total to pay", "", "", f"{standing + energy + tax:.2f}"]], [170, 80, 80, 80], "LRRR",
            [("LINEBELOW", (0, 0), (-1, 0), 0.8, BLUE), ("LINEABOVE", (0, -1), (-1, -1), 0.8, BLUE)], bold_rows=[4],
            size=10, pad=2)

    d.newpage()
    d.heading("Water and wastewater", 1, before=0, **H1)
    d.table([["Meter size (mm)", "Fixed charge (€/quarter)", N, "Volume price (€/m³)", N, N],
             [N, "Water", "Wastewater", "First 30 m³", "31 to 100 m³", "Above 100 m³"],
             ["15", "14.20", "17.90", "1.38", "1.72", "2.15"], ["20", "19.60", "24.75", "1.38", "1.72", "2.15"],
             ["25", "31.40", "39.10", "1.38", "1.72", "2.15"], ["40", "68.00", "84.50", "1.31", "1.64", "2.02"],
             ["50 and above", "112.50", "140.00", "1.31", "1.64", "2.02"]],
            [110, 100, 100, 100, 100, 100], "LRRRRR",
            [("LINEABOVE", (0, 0), (-1, 0), 1, BLUE), ("LINEBELOW", (1, 0), (2, 0), 0.5, BLUE),
             ("LINEBELOW", (3, 0), (5, 0), 0.5, BLUE), ("LINEBELOW", (0, 1), (-1, 1), 1, BLUE),
             ("LINEBELOW", (0, -1), (-1, -1), 1, BLUE)]
            + [("BACKGROUND", (0, i), (-1, i), HexColor("#F0F3F9")) for i in (3, 5)], header=2,
            merges=[[0, 0, 2, 1], [0, 1, 1, 2], [0, 3, 1, 3]], head_align="LCCRRR", cell_align={(0, 3): "C", (1, 1): "R",
                                                                                              (1, 2): "R"},
            head_color=BLUE, size=10)
    d.para("Wastewater volume is taken as 95 percent of the metered water volume.", size=9)
    top, gut = d.y, 26
    cw = (d.w - gut) / 2
    d.column(d.left, cw, top)
    d.heading("Service fees", 1, before=4, **H1)
    d.table([["Service", "Fee (€)"], ["New connection, standard, up to 10 m", "640.00"],
             ["Each further metre of trench", "48.00"], ["Meter test at the customer's request", "55.00"],
             ["Reconnection, working hours", "35.00"], ["Reconnection, evenings and weekends", "90.00"],
             ["Paper bill by post", "1.50"], ["Second payment reminder", "6.00"]], [cw - 80, 80], "LR",
            [grid, ("BACKGROUND", (0, 0), (-1, 0), BLUE)], head_color=white, size=10, pad=2.5)
    d.column(d.left + cw + gut, cw, top)
    d.heading("Conditions", 1, before=4, **H1)
    for label, s in [("1)", "Bills are sent every quarter and are due within 21 days."),
                     ("2)", "A change of tariff is possible once in twelve months and starts on the first day of the next "
                            "month."),
                     ("3)", "The meter test fee is refunded if the error is greater than 3 percent."),
                     ("4)", "A social discount of 15 percent on standing charges applies to:"),
                     (None, "households with a valid care certificate"),
                     (None, "customers aged 75 or over who live alone"),
                     ("5)", "Prices may change during the year only by decision of the Regional Utilities Board.")]:
        d.item(s, label, indent=0 if label else 18, hang=18 if label else 12, size=10)
    d.heading("Contact", 1, before=6, **H1)
    d.fields([[("Customer desk:", "555 0177, Monday to Friday, 8 am to 6 pm")], [("Faults, day and night:", "555 0199")],
              [("Email:", "tariffs@quillmere.example")]], [(d.x, 108, 240)], size=10, row_gap=2)


if __name__ == "__main__":
    build("u16a_clinical_lab_results", LETTER, (48, 48, 60, 50), "Arial", 9.5, lab_page, lab)
    build("u16a_construction_progress", A4, (50, 50, 60, 50), "Georgia", 9.8, con_page, con)
    build("u16a_school_timetable_notices", A4, (36, 36, 44, 44), "Trebuchet", 9.5, school_page, school)
    build("u16a_packing_declaration", LETTER, (36, 36, 40, 44), "Helvetica", 8.5, pack_page, pack)
    build("u16a_council_agenda_minutes", LETTER, (72, 72, 62, 54), "Times-Roman", 11, council_page, council)
    build("u16a_utility_tariff", landscape(A4), (46, 36, 34, 40), "ArialNarrow", 10, tariff_page, tariff)
