#!/usr/bin/env python3
"""Four invented office documents made with ReportLab, each with a truth file built from the same data.

    python gen_unseen_a.py      -> ../pdf/u17a_*.pdf and ../truth/u17a_*.truth.json
"""
import json
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, LETTER, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Flowable, Paragraph, Table

ROOT = Path(__file__).resolve().parent.parent
ALIGN = {"l": TA_LEFT, "c": TA_CENTER, "r": TA_RIGHT}


def style(font="Helvetica", size=9.5, lead=None, color=black, align="l"):
    return ParagraphStyle("s", fontName=font, fontSize=size, leading=lead or size * 1.27, textColor=color,
                          alignment=ALIGN[align])


class Box(Flowable):
    """A drawn square, for a table cell."""

    def __init__(self, checked, size=9, align="CENTER"):
        super().__init__()
        self.checked, self.size, self.hAlign = checked, size, align

    def wrap(self, aw, ah):
        return self.size, self.size

    def draw(self):
        draw_box(self.canv, 0, 0, self.size, self.checked)


def draw_box(c, x, y, s, checked):
    c.saveState()
    c.setStrokeColor(black)
    c.setLineWidth(0.8)
    c.rect(x, y, s, s, stroke=1, fill=0)
    if checked:
        c.setLineWidth(1.3)
        c.line(x + s * .2, y + s * .5, x + s * .42, y + s * .22)
        c.line(x + s * .42, y + s * .22, x + s * .82, y + s * .82)
    c.restoreState()


class Doc:
    def __init__(self, name, size, margins, pages, furniture, title):
        self.name, self.pages, self.furniture = name, pages, furniture
        self.W, self.H = size
        self.left, self.right, self.top, self.bottom = margins
        self.width = self.W - self.left - self.right
        self.c = Canvas(str(ROOT / "pdf" / f"{name}.pdf"), pagesize=size, invariant=1)
        self.c.setTitle(title)
        self.truth = {"document": f"{name}.pdf", "headings": [], "list_items": [], "tables": [], "checkboxes": [],
                      "fields": []}
        self.page = 1
        self.y = self.H - self.top
        furniture(self)

    def new_page(self):
        self.c.showPage()
        self.page += 1
        self.y = self.H - self.top
        self.furniture(self)

    def room(self, h):
        if self.y - h < self.bottom:
            self.new_page()

    def put(self, text, st, x=None, w=None, y=None):
        """Draw a wrapped paragraph with its top at y; return the height."""
        p = Paragraph(escape(text), st)
        _, h = p.wrap(w or self.width, 2000)
        p.drawOn(self.c, self.left if x is None else x, (self.y if y is None else y) - h)
        return h

    def para(self, text, st, after=6, x=None, w=None):
        h = Paragraph(escape(text), st).wrap(w or self.width, 2000)[1]
        self.room(h)
        self.y -= self.put(text, st, x, w) + after

    def heading(self, text, st, level=1, after=4, keep=50):
        h = Paragraph(escape(text), st).wrap(self.width, 2000)[1]
        self.room(h + keep)
        self.truth["headings"].append({"text": text, "level": level})
        self.y -= self.put(text, st) + after

    def items(self, items, st, labels=None, indent=16, after=3, x=None, w=None):
        x, w = self.left if x is None else x, w or self.width
        for i, t in enumerate(items):
            h = Paragraph(escape(t), st).wrap(w - indent, 2000)[1]
            self.room(h)
            self.put(labels[i] if labels else "\u2022", st, x, indent + 10)
            self.put(t, st, x + indent, w - indent)
            self.truth["list_items"].append({"text": t, "label": labels[i] if labels else None})
            self.y -= h + after

    def table(self, rows, widths, aligns, cmds, body, head=None, header_rows=1, merges=(), caption=None, cap_style=None,
              bold_rows=(), after=10, x=None, head_aligns=None):
        head = head or body
        if caption:
            capt_h = Paragraph(escape(caption), cap_style).wrap(sum(widths), 2000)[1] + 3
        data, cells = [], []
        for r, row in enumerate(rows):
            out, tr = [], []
            for j, v in enumerate(row):
                if isinstance(v, bool):
                    out.append(Box(v))
                    tr.append("")
                    continue
                base = head if r < header_rows else body
                a = (head_aligns or aligns)[j] if r < header_rows else aligns[j]
                if any(m[0] == r and m[1] == j and m[3] > 1 for m in merges) and r < header_rows:
                    a = "c"
                font = base.fontName
                if r in bold_rows:
                    font = {"Helvetica": "Helvetica-Bold", "Times-Roman": "Times-Bold"}.get(font, font)
                out.append(Paragraph(escape(v or ""), ParagraphStyle("c", parent=base, alignment=ALIGN[a],
                                                                     fontName=font)))
                tr.append(v)
            data.append(out)
            cells.append(tr)
        spans = [("SPAN", (c, r), (c + cs - 1, r + rs - 1)) for r, c, rs, cs in merges]
        t = Table(data, colWidths=widths)
        t.setStyle(list(cmds) + spans)
        _, h = t.wrapOn(self.c, sum(widths), 2000)
        self.room(h + (capt_h if caption else 0))
        x = self.left if x is None else x
        if caption:
            self.y -= self.put(caption, cap_style, x, sum(widths)) + 3
        t.drawOn(self.c, x, self.y - h)
        self.y -= h + after
        self.truth["tables"].append({"caption": caption, "header_rows": header_rows, "cells": cells,
                                     "merges": [list(m) for m in merges]})
        for row in rows:
            self.truth["checkboxes"] += [{"checked": v, "in_table": True, "kind": "drawn"} for v in row
                                         if isinstance(v, bool)]

    def field(self, key, value, x, y, label_w, lab, val, line_to=None):
        """A label and its value on one baseline; without a value a line up to line_to."""
        c = self.c
        c.setFillColor(lab.textColor)
        c.setFont(lab.fontName, lab.fontSize)
        c.drawString(x, y, key)
        if value:
            c.setFillColor(val.textColor)
            c.setFont(val.fontName, val.fontSize)
            c.drawString(x + label_w, y, value)
        else:
            c.setStrokeColor(black)
            c.setLineWidth(0.5)
            c.line(x + label_w, y - 2, line_to, y - 2)
        self.truth["fields"].append({"key": key, "value": value, "kind": "text" if value else "blank"})

    def tick(self, text, checked, x, y, st, size=9, widget=False, field=True):
        """A checkbox with its option text to the right, on baseline y."""
        if widget:
            self.c.acroForm.checkbox(name=f"cb{len(self.truth['checkboxes'])}", tooltip=text, checked=checked,
                                     x=x, y=y - 2, size=size, buttonStyle="check", borderWidth=0.8, borderColor=black,
                                     fillColor=white, textColor=black, forceBorder=True)
        else:
            draw_box(self.c, x, y - 1.2, size, checked)
        self.c.setFillColor(st.textColor)
        self.c.setFont(st.fontName, st.fontSize)
        self.c.drawString(x + size + 5, y, text)
        self.truth["checkboxes"].append({"checked": checked, "in_table": False, "kind": "widget" if widget else "drawn"})
        self.truth["fields"].append({"key": text, "value": "SELECTED" if checked else "NOT_SELECTED",
                                     "kind": "checkbox"})

    def save(self):
        assert self.page == self.pages, (self.name, self.page, self.pages)
        self.c.save()
        (ROOT / "truth" / f"{self.name}.truth.json").write_text(
            json.dumps(self.truth, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


# ------------------------------------------------------------------------------------------------ discharge summary

def discharge():
    navy, grey = HexColor("#12355b"), HexColor("#555555")

    def furniture(d):
        c = d.c
        if d.page > 1:
            c.setFont("Helvetica", 8)
            c.setFillColor(grey)
            c.drawString(d.left, d.H - 34, "ILLINGHAM, Dorothea M  -  MGH 440217")
            c.drawRightString(d.W - d.right, d.H - 34, "Discharge summary")
            c.setStrokeColor(grey)
            c.setLineWidth(0.4)
            c.line(d.left, d.H - 39, d.W - d.right, d.H - 39)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(grey)
        c.drawString(d.left, 30, "Confidential patient information. If found, return to Health Records, Marrowdale General.")
        c.drawRightString(d.W - d.right, 30, f"Page {d.page} of {d.pages}")

    d = Doc("u17a_discharge_summary", A4, (50, 50, 54, 52), 2, furniture, "Discharge summary")
    c = d.c
    body, small = style(size=9.5, lead=12.6), style(size=8.5, lead=10.8)
    h1 = style("Helvetica-Bold", 11, 14, navy)

    c.setFillColor(navy)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(d.left, d.H - 52, "Marrowdale General Hospital")
    c.setFont("Helvetica", 9)
    c.drawString(d.left, d.H - 65, "Respiratory Medicine, Ward 7 East")
    c.setFillColor(grey)
    c.setFont("Helvetica", 8.5)
    for i, t in enumerate(("Beacon Rise, Marrowdale MX4 9QQ", "01632 960 417", "ward7east@marrowdale-general.example")):
        c.drawRightString(d.W - d.right, d.H - 46 - 11 * i, t)
    c.setStrokeColor(navy)
    c.setLineWidth(1.5)
    c.line(d.left, d.H - 76, d.W - d.right, d.H - 76)
    d.y = d.H - 90
    d.heading("Hospital Discharge Summary", style("Helvetica-Bold", 16, 20), 0, after=14)

    lab, val = style("Helvetica-Bold", 9), style(size=9)
    left = [("Patient:", "Dorothea M. Illingham"), ("Date of birth:", "14 March 1951"), ("Hospital No:", "MGH 440217"),
            ("Address:", "8 Tansy Court, Marrowdale MX2 5LP"), ("Usual GP:", "Dr P. Osterley, Quarry Lane Surgery")]
    right = [("Admitted:", "3 November 2026"), ("Discharged:", "9 November 2026"), ("Admission type:", "Emergency"),
             ("Consultant:", "Dr Imogen Hallworth"), ("Discharged to:", "Own home")]
    top = d.y
    for i, (a, b) in enumerate(zip(left, right)):
        d.field(*a, d.left, top - 15 * i, 72, lab, val)
        d.field(*b, d.left + 288, top - 15 * i, 82, lab, val)
    d.y = top - 15 * len(left) - 6

    d.heading("Diagnoses", h1)
    d.items(["Community-acquired pneumonia, right lower lobe",
             "Acute kidney injury, stage 1, resolved before discharge",
             "Type 2 diabetes mellitus (known)"], body, ["1.", "2.", "3."])
    d.y -= 5
    d.heading("Reason for admission", h1)
    d.para("Mrs Illingham was brought in by ambulance after four days of productive cough, fever and increasing "
           "breathlessness. Her daughter had noticed new confusion on the morning of admission. Oxygen saturation was "
           "89% on air and the CURB-65 score was 3.", body, 9)
    d.heading("Hospital course", h1)
    d.para("Chest X-ray showed consolidation of the right lower lobe. Intravenous co-amoxiclav and oral clarithromycin "
           "were given for 48 hours, then changed to oral antibiotics. Oxygen was weaned off by day three. Kidney "
           "function returned to its usual level with intravenous fluids and after ramipril was withheld.", body)
    d.para("The physiotherapy team saw her daily. On discharge she was walking 60 metres with one stick, which is her "
           "normal level, and was managing stairs with supervision.", body, 9)
    d.heading("Key results", h1, keep=130)
    d.table([["Test", "On admission", "At discharge", "Reference range"],
             ["C-reactive protein (mg/L)", "214", "31", "0 - 5"],
             ["White cell count (10^9/L)", "17.8", "8.9", "4.0 - 11.0"],
             ["Creatinine (umol/L)", "148", "82", "45 - 84"],
             ["Potassium (mmol/L)", "5.2", "4.4", "3.5 - 5.3"],
             ["HbA1c (mmol/mol)", "61", "", "20 - 41"]],
            [185, 100, 100, 110], "lrrr",
            [("LINEABOVE", (0, 0), (-1, 0), 0.9, navy), ("LINEBELOW", (0, 0), (-1, 0), 0.5, navy),
             ("LINEBELOW", (0, -1), (-1, -1), 0.9, navy), ("TOPPADDING", (0, 0), (-1, -1), 2.5),
             ("BOTTOMPADDING", (0, 0), (-1, -1), 3)],
            style(size=9), style("Helvetica-Bold", 9))
    d.heading("Medicines on discharge", h1, keep=150)
    d.table([["Medicine", "Dose", "Route", "Frequency", "Status", "Comments"],
             ["Doxycycline", "100 mg", "Oral", "Once daily", "New", "Last dose 12 November. Take with a full glass of water."],
             ["Metformin", "500 mg", "Oral", "Twice daily", "Unchanged", ""],
             ["Atorvastatin", "20 mg", "Oral", "At night", "Restarted", "Withheld while taking clarithromycin."],
             ["Amlodipine", "5 mg", "Oral", "Once daily", "Unchanged", ""],
             ["Ramipril", "5 mg", "Oral", "Once daily", "Stopped", "GP to restart after repeat kidney function test."],
             ["Paracetamol", "1 g", "Oral", "Up to four times daily", "New", "When needed for chest wall pain. 7 days supplied."]],
            [78, 45, 38, 82, 62, 190], "llllll",
            [("GRID", (0, 0), (-1, -1), 0.5, HexColor("#8a9bb0")), ("BACKGROUND", (0, 0), (-1, 0), HexColor("#dce5ef")),
             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)],
            small, style("Helvetica-Bold", 8.5, 10.8), after=12)
    d.heading("Allergies and adverse reactions", h1)
    d.para("Widespread rash after trimethoprim in 2009. No other known drug allergies.", body, 9)
    d.heading("Actions for the GP", h1)
    d.items(["Repeat urea and electrolytes in the week of 16 November and restart ramipril if creatinine is below 90.",
             "Review diabetes control; HbA1c has risen since the last clinic letter.",
             "Offer pneumococcal vaccination once fully recovered."], body)
    d.y -= 5
    d.heading("Hospital follow-up", h1)
    d.items(["Repeat chest X-ray in six weeks. The appointment will be posted to the patient.",
             "Respiratory clinic with Dr Hallworth on 6 January 2027 at 10:20, Outpatients Suite C."], body)
    d.y -= 5
    d.heading("Information given to the patient", h1, keep=70)
    d.y -= 9
    for i, (t, on) in enumerate((("Medicines explained", True), ("Pneumonia leaflet provided", True),
                                 ("Copy of this summary given", True), ("Fit note issued", False),
                                 ("Smoking cessation advice", False), ("Carer informed of discharge", True))):
        d.tick(t, on, d.left + 165 * (i % 3), d.y - 17 * (i // 3), style(size=9))
    d.y -= 17 * 2 + 12
    d.room(70)
    d.field("Completed by:", "Dr Callum Renshaw", d.left, d.y, 72, lab, val)
    d.field("Grade:", "Foundation Year 2", d.left + 288, d.y, 50, lab, val)
    d.field("Signature:", "", d.left, d.y - 26, 72, lab, val, d.left + 250)
    d.field("Date:", "9 November 2026", d.left + 288, d.y - 26, 50, lab, val)
    d.save()


# ------------------------------------------------------------------------------------------------ energy audit

def energy():
    green, pale, grey = HexColor("#2f6b3c"), HexColor("#e6f0e4"), HexColor("#666666")

    def furniture(d):
        c = d.c
        c.setFillColor(grey)
        c.setFont("Times-Italic", 9)
        if d.page > 1:
            c.drawString(d.left, d.H - 40, "Tamarack Falls School District")
            c.drawRightString(d.W - d.right, d.H - 40, "Quarterly Energy Audit, July - September 2026")
        c.setFont("Times-Roman", 9)
        c.drawCentredString(d.W / 2, 34, f"- {d.page} -")

    d = Doc("u17a_energy_audit_q3", LETTER, (63, 63, 62, 58), 2, furniture, "Quarterly Energy Audit Report")
    c = d.c
    body = style("Times-Roman", 11, 14.2)
    h1, h2 = style("Times-Bold", 14, 17, green), style("Times-BoldItalic", 11.5, 14.5)
    c.setFillColor(green)
    c.rect(0, d.H - 14, d.W, 14, stroke=0, fill=1)
    d.y = d.H - 48
    d.heading("Quarterly Energy Audit Report", style("Times-Bold", 22, 26, green), 0, after=2)
    d.para("Third quarter 2026 (July 1 to September 30)", style("Times-Italic", 12, 15), 14)
    lab, val = style("Times-Bold", 10.5), style("Times-Roman", 10.5)
    for i, (k, v) in enumerate((("Prepared for", "Tamarack Falls School District, Facilities Office"),
                                ("Prepared by", "Lodestar Building Analytics LLC"),
                                ("Report number", "LBA-26-Q3-118"), ("Issue date", "October 19, 2026"))):
        d.field(k, v, d.left, d.y - 9 - 15 * i, 95, lab, val)
    d.y -= 76

    d.heading("1. Summary", h1)
    raw = [("Senior High School", 412300, 57722, 3180, 3943, 2.9), ("Middle School", 236850, 33159, 1945, 2412, -4.1),
           ("Birch Street Elementary", 118420, 16579, 870, 1079, -7.6), ("Lakeview Elementary", 124910, 17487, 905, 1122, 0.8),
           ("Bus Garage and Workshop", 48275, 6759, 1260, 1562, 11.3), ("District Office", 31640, 4430, 210, 260, -2.0)]
    kwh, ec, th, gc = (sum(r[i] for r in raw) for i in range(1, 5))
    d.para(f"The six audited sites used {kwh:,} kWh of electricity and {th:,} therms of natural gas in the quarter, at a "
           f"combined cost of ${ec + gc:,}. Weather-adjusted use fell at three sites. The Bus Garage and Workshop "
           "rose by more than ten percent and is the main concern of this report.", body, 12)
    d.heading("2. Consumption and cost by site", h1, keep=200)
    rows = [["Site", "Electricity", None, "Natural gas", None, "Total cost ($)", "Change on Q3 2025"],
            [None, "kWh", "Cost ($)", "Therms", "Cost ($)", None, None]]
    rows += [[n, f"{a:,}", f"{b:,}", f"{t:,}", f"{g:,}", f"{b + g:,}", f"{p:+.1f}%"] for n, a, b, t, g, p in raw]
    rows.append(["All sites", f"{kwh:,}", f"{ec:,}", f"{th:,}", f"{gc:,}", f"{ec + gc:,}", "+0.4%"])
    n = len(rows) - 1
    d.table(rows, [136, 60, 56, 52, 52, 62, 68], "lrrrrrr",
            [("BACKGROUND", (0, 0), (-1, 1), green), ("BACKGROUND", (0, n), (-1, n), pale),
             ("LINEBELOW", (0, 2), (-1, n - 1), 0.4, HexColor("#b5c7b3")), ("LINEABOVE", (0, n), (-1, n), 1, green),
             ("LINEBELOW", (0, n), (-1, n), 1, green), ("LINEBELOW", (1, 0), (4, 0), 0.5, white),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 5),
             ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)],
            style("Times-Roman", 10, 12), style("Times-Bold", 10, 12, white), header_rows=2,
            merges=[(0, 0, 2, 1), (0, 1, 1, 2), (0, 3, 1, 2), (0, 5, 2, 1), (0, 6, 2, 1)], bold_rows=(n,),
            caption="Table 1. Metered use and billed cost, third quarter 2026", cap_style=style("Times-Bold", 10, 13), after=4)
    d.para("Costs include demand and delivery charges and exclude late fees. Changes are adjusted for cooling degree days.",
           style("Times-Italic", 9, 11.5, grey), 12)
    d.heading("3. Findings", h1)
    d.heading("Bus Garage and Workshop", h2, 2, after=2)
    d.para("Interval data show that the compressed air system runs through every night and weekend. A leak survey on "
           "September 9 found eleven leaks, two of them larger than a quarter inch. The unit heaters were also found "
           "switched on in August with the bay doors open.", body, 9)
    d.heading("Senior High School", h2, 2, after=2)
    d.para("The east wing chiller starts at 4:00 a.m. although the first occupants arrive at 6:45 a.m. The outside air "
           "dampers on air handlers 3 and 5 are stuck at about 60 percent open.", body, 9)
    d.heading("Birch Street Elementary", h2, 2, after=2)
    d.para("The LED lighting project finished in June. Lighting use is down by 38 percent against the same weeks of last "
           "year, which is slightly better than the design estimate.", body, 12)
    d.heading("4. Recommended measures", h1, keep=190)
    ms = [("E-1", "Repair compressed air leaks and fit an automatic shut-off valve", "Bus Garage", 1850, 4120),
          ("E-2", "Reset chiller start time and holiday schedule", "Senior High", 0, 5300),
          ("E-3", "Replace damper actuators on air handlers 3 and 5", "Senior High", 6400, 3750),
          ("E-4", "Interlock unit heaters with bay door switches", "Bus Garage", 2975, 1240),
          ("E-5", "Seal and insulate exposed ductwork in the crawl space", "Middle School", 8200, 2180)]
    rows = [["Ref.", "Measure", "Site", "Cost ($)", "Yearly saving ($)", "Payback (years)"]]
    rows += [[r, m, s, f"{a:,}", f"{b:,}", f"{a / b:.1f}" if a else "Immediate"] for r, m, s, a, b in ms]
    ta, tb = sum(m[3] for m in ms), sum(m[4] for m in ms)
    rows.append(["Total", None, None, f"{ta:,}", f"{tb:,}", f"{ta / tb:.1f}"])
    n = len(rows) - 1
    d.table(rows, [34, 190, 76, 54, 66, 66], "lllrrr",
            [("GRID", (0, 0), (-1, -1), 0.5, HexColor("#7f957f")), ("BACKGROUND", (0, 0), (-1, 0), pale),
             ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 5),
             ("RIGHTPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)],
            style("Times-Roman", 10, 12), style("Times-Bold", 10, 12), merges=[(n, 0, 1, 3)], bold_rows=(n,),
            caption="Table 2. Measures in order of priority", cap_style=style("Times-Bold", 10, 13), after=14)
    d.heading("5. Next steps", h1)
    d.items(["District to approve measures E-1 and E-2 by November 13, 2026.",
             "Lodestar to issue bid documents for E-3 within three weeks of approval.",
             "Site custodians to send weekly meter readings from December onward.",
             "Lodestar to make the next audit visit in the week of January 11, 2027."], body, ["1)", "2)", "3)", "4)"], indent=20)
    d.save()


# ------------------------------------------------------------------------------------------------ union form

def union():
    red, tint = HexColor("#a3201d"), HexColor("#f7ecea")

    def furniture(d):
        c = d.c
        c.setFont("Helvetica", 7.5)
        c.setFillColor(HexColor("#444444"))
        c.drawString(d.left, 26, "Form M1 (rev. 04/26)")
        c.drawCentredString(d.W / 2, 26, "Allied Dock, Depot and Transport Workers' Union")
        c.drawRightString(d.W - d.right, 26, f"{d.page}/{d.pages}")

    d = Doc("u17a_union_membership_form", A4, (42, 42, 44, 46), 2, furniture, "Application for membership")
    c = d.c
    body, lab = style(size=9, lead=11.6), style(size=8.5)
    typed = style("Courier", 10)

    def band(text, keep=60):
        d.room(20 + keep)
        c.setFillColor(red)
        c.rect(d.left, d.y - 17, d.width, 17, stroke=0, fill=1)
        c.setFillColor(white)
        c.setFont("Helvetica-Bold", 10.5)
        c.drawString(d.left + 6, d.y - 12.5, text)
        d.truth["headings"].append({"text": text, "level": 1})
        d.y -= 23

    def boxed(entries, h=19, gap=7):
        """One line of fields: (label, value, label width, box width)."""
        x = d.left
        for key, value, lw, bw in entries:
            c.setFillColor(black)
            c.setFont("Helvetica", 8.5)
            c.drawString(x, d.y - 12.5, key)
            c.setStrokeColor(HexColor("#777777"))
            c.setLineWidth(0.7)
            c.rect(x + lw, d.y - h, bw, h, stroke=1, fill=0)
            if value:
                c.setFont("Courier", 10)
                c.drawString(x + lw + 5, d.y - 12.8, value)
            d.truth["fields"].append({"key": key, "value": value, "kind": "text" if value else "blank"})
            x += lw + bw + 14
        d.y -= h + gap

    def options(question, opts, x0, step, st=style(size=9)):
        c.setFillColor(black)
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(d.left, d.y - 9, question)
        for i, (t, on) in enumerate(opts):
            d.tick(t, on, x0 + step * i, d.y - 9, st, 10, widget=True)
        d.y -= 20

    c.setFillColor(red)
    c.circle(d.left + 20, d.H - 58, 20, stroke=0, fill=1)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(d.left + 20, d.H - 62.5, "ADT")
    c.setFillColor(black)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(d.left + 52, d.H - 50, "Allied Dock, Depot and Transport Workers' Union")
    d.y = d.H - 55
    st = style("Helvetica-Bold", 18, 22, red)
    d.truth["headings"].append({"text": "Application for Membership", "level": 0})
    d.put("Application for Membership", st, d.left + 52, 400)
    d.y = d.H - 92
    d.para("Please complete every section in block capitals and hand the form to your branch secretary, or post it to "
           "Membership Services, 3 Gantry Street, Port Ellery PE1 7ZZ. Membership starts on the day the form is received.",
           body, 9)

    band("1. Your details")
    boxed([("Title", "MS", 45, 50), ("First name(s)", "ROSALIND JANE", 62, 133), ("Surname", "TREVANNICK", 42, 137)])
    boxed([("Address", "27 COOPERAGE ROW, PORT ELLERY", 45, 466)])
    boxed([("Postcode", "PE3 4KD", 45, 90), ("Date of birth", "22/08/1989", 58, 90), ("Mobile", "", 42, 158)])
    boxed([("Email", "R.TREVANNICK@POSTBOX.EXAMPLE", 45, 466)], gap=11)

    band("2. Your work")
    boxed([("Employer", "ELLERY BONDED WAREHOUSING", 72, 220), ("Payroll no.", "", 55, 150)])
    boxed([("Place of work", "NORTH QUAY DEPOT", 72, 220), ("Start date", "06/2024", 55, 150)])
    boxed([("Job title", "FORKLIFT OPERATOR", 72, 439)])
    options("Hours", [("Full time", True), ("Part time", False), ("Zero hours", False), ("Agency", False)], d.left + 72, 95)
    options("Shift", [("Days", False), ("Nights", False), ("Rotating", True)], d.left + 72, 95)
    d.y -= 5

    band("3. Subscription rate", keep=130)
    d.para("Tick the band that matches your basic yearly pay before overtime.", body, 5)
    d.table([["Band", "Basic yearly pay", "Monthly", "Weekly", "Tick one"],
             ["A", "Up to 14,999", "7.40", "1.71", False], ["B", "15,000 to 24,999", "11.85", "2.73", False],
             ["C", "25,000 to 34,999", "15.20", "3.51", True], ["D", "35,000 and above", "18.60", "4.29", False],
             ["S", "Apprentice or student", "2.00", "0.46", False]],
            [45, 190, 90, 90, 96], "clrrc",
            [("BOX", (0, 0), (-1, -1), 0.9, red), ("INNERGRID", (0, 0), (-1, -1), 0.4, HexColor("#c08f8d")),
             ("BACKGROUND", (0, 0), (-1, 0), tint), ("ALIGN", (4, 1), (4, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("TOPPADDING", (0, 0), (-1, -1), 2.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5)],
            style(size=9), style("Helvetica-Bold", 9), after=12)

    band("4. How you will pay", keep=60)
    options("Method", [("Deduction from pay", True), ("Direct debit", False), ("Yearly by cheque", False)], d.left + 72, 135)
    d.para("If you chose direct debit, fill in the bank details below. We will write to you ten working days before the "
           "first payment is taken.", body, 7)
    boxed([("Account holder", "", 72, 439)])

    def comb(key, x, lw, groups):
        c.setFillColor(black)
        c.setFont("Helvetica", 8.5)
        c.drawString(x, d.y - 12.5, key)
        x += lw
        c.setStrokeColor(HexColor("#777777"))
        c.setLineWidth(0.7)
        for g in groups:
            for _ in range(g):
                c.rect(x, d.y - 19, 17, 19, stroke=1, fill=0)
                x += 17
            x += 7
        d.truth["fields"].append({"key": key, "value": "", "kind": "blank"})
    comb("Sort code", d.left, 72, (2, 2, 2))
    comb("Account number", d.left + 268, 72, (8,))
    d.y -= 30

    d.new_page()
    band("5. Previous union membership")
    options("Have you been a member of another union?", [("Yes", False), ("No", True)], d.left + 200, 60)
    boxed([("Name of union", "", 72, 220), ("Year left", "", 55, 150)], gap=11)
    band("6. Getting involved")
    d.para("Tell us if you would like to hear more about any of these roles. Training is paid and in work time.", body, 6)
    d.y -= 9
    for i, (t, on) in enumerate((("Workplace representative", False), ("Health and safety representative", True),
                                 ("Learning representative", False), ("Branch committee", False),
                                 ("Equality officer", False), ("Young members' network", False))):
        d.tick(t, on, d.left + 260 * (i % 2), d.y - 17 * (i // 2), style(size=9), 10, widget=True)
    d.y -= 17 * 3 + 5
    band("7. Data protection")
    d.para("The union keeps your details to run your membership, to represent you and to meet its duties in law. We never "
           "sell them. You may ask at any time to see the record we hold. We would like to contact you as follows.", body, 6)
    d.y -= 9
    for i, (t, on) in enumerate((("Email newsletter", True), ("Text messages", False), ("Post", False),
                                 ("Phone calls", False))):
        d.tick(t, on, d.left + 128 * i, d.y, style(size=9), 10, widget=True)
    d.y -= 16
    band("8. Declaration", keep=140)
    d.para("By signing this form I confirm that", body, 4)
    d.items(["I apply to join the union and agree to keep to its rule book;",
             "the pay band I have ticked is correct, and I will tell the union if it changes;",
             "I allow my employer to take the subscription from my pay and to send it to the union, if I chose that method."],
            body, ["(a)", "(b)", "(c)"], indent=20)
    d.y -= 20
    ls = style("Helvetica-Bold", 9)
    d.field("Signature", "", d.left, d.y, 55, ls, typed, d.left + 300)
    d.field("Date", "", d.left + 330, d.y, 30, ls, typed, d.W - d.right)
    d.y -= 22
    # office box
    d.truth["headings"].append({"text": "For branch use only", "level": 1})
    h = 92
    c.setFillColor(tint)
    c.setStrokeColor(red)
    c.setLineWidth(0.8)
    c.rect(d.left, d.y - h, d.width, h, stroke=1, fill=1)
    c.setFillColor(red)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(d.left + 8, d.y - 15, "For branch use only")
    x2 = d.left + 270
    d.field("Branch:", "Port Ellery No. 2", d.left + 8, d.y - 36, 85, lab, typed)
    d.field("Branch code:", "0417", x2, d.y - 36, 85, lab, typed)
    d.field("Membership no.:", "", d.left + 8, d.y - 58, 85, lab, typed, d.left + 245)
    d.field("Date received:", "", x2, d.y - 58, 85, lab, typed, d.W - d.right - 10)
    d.field("Secretary:", "", d.left + 8, d.y - 80, 85, lab, typed, d.left + 245)
    d.tick("Card issued", False, x2, d.y - 80, style(size=8.5), 10, widget=True)
    d.y -= h + 10
    d.save()


# ------------------------------------------------------------------------------------------------ exam timetable

def exams():
    purple, band = HexColor("#4b2e6f"), HexColor("#ece7f3")

    def furniture(d):
        c = d.c
        c.setStrokeColor(purple)
        c.setLineWidth(0.6)
        c.line(d.left, 36, d.W - d.right, 36)
        c.setFillColor(HexColor("#444444"))
        c.setFont("Times-Roman", 8.5)
        c.drawString(d.left, 25, "Issue 2, 30 November 2026. Replaces all earlier versions.")
        c.drawRightString(d.W - d.right, 25, f"Page {d.page} of {d.pages}")
        if d.page > 1:
            c.drawString(d.left, d.H - 30, "Pellworth College")
            c.drawRightString(d.W - d.right, d.H - 30, "Winter Examination Timetable")

    d = Doc("u17a_exam_timetable", landscape(A4), (48, 48, 42, 44), 2, furniture, "Winter Examination Timetable")
    c = d.c
    c.setFillColor(purple)
    c.setFont("Times-Bold", 12)
    c.drawRightString(d.W - d.right, d.H - 50, "Pellworth College")
    c.setFont("Times-Roman", 9.5)
    c.drawRightString(d.W - d.right, d.H - 62, "Examinations Office, Room A05")
    d.y = d.H - 34
    d.heading("Winter Examination Timetable", style("Times-Bold", 20, 24, purple), 0, after=12)
    lab, val = style("Times-Bold", 10), style("Times-Roman", 10)
    for x, k, v, w in ((0, "Series:", "January 2027", 36), (150, "Year groups:", "12 and 13", 62),
                       (320, "Exams officer:", "Mrs T. Quillfeather", 68), (540, "Extension:", "2214", 52)):
        d.field(k, v, d.left + x, d.y - 8, w, lab, val)
    d.y -= 20
    head = ["Date", "Session", "Start", "Code", "Paper", "Length", "Rooms", "Entries"]
    p1 = [("Monday 11 January", [("Morning", "09:00", "MA-31", "Mathematics: Pure 1", "2 h", "Main Hall", "112"),
                                 ("Morning", "09:00", "HI-22", "History: Europe 1815 to 1914", "1 h 30 min", "Gymnasium", "46"),
                                 ("Afternoon", "13:30", "BI-11", "Biology: Cells and Systems", "1 h 45 min", "Main Hall", "87")]),
          ("Tuesday 12 January", [("Morning", "09:00", "EN-14", "English Literature: Drama and Poetry", "2 h 15 min", "Main Hall", "64"),
                                  ("Afternoon", "13:30", "CS-20", "Computer Science: Theory", "2 h", "Gymnasium", "39"),
                                  ("Afternoon", "13:30", "FR-08", "French: Listening and Reading", "1 h 50 min", "B12, B14", "21")]),
          ("Wednesday 13 January", [("Morning", "09:00", "CH-11", "Chemistry: Physical and Inorganic", "1 h 45 min", "Main Hall", "79"),
                                    ("Morning", "09:00", "AR-05", "History of Art: Themes", "1 h 30 min", "B12", "14")]),
          ("Thursday 14 January", [("Morning", "09:00", "EC-17", "Economics: Markets", "2 h", "Main Hall", "71"),
                                   ("Afternoon", "13:30", "PH-11", "Physics: Mechanics and Materials", "1 h 45 min", "Main Hall", "58"),
                                   ("Afternoon", "13:30", "GE-09", "Geography: Physical", "1 h 30 min", "Gymnasium", "43")]),
          ("Friday 15 January", [("Morning", "09:00", "PS-13", "Psychology: Approaches and Methods", "2 h", "Main Hall", "94"),
                                 ("Afternoon", "13:30", "MU-02", "Music: Listening and Analysis", "1 h 40 min", "Recital Room", "11")])]
    p2 = [("Monday 18 January", [("Morning", "09:00", "MA-32", "Mathematics: Statistics and Mechanics", "2 h", "Main Hall, Gymnasium", "112"),
                                 ("Afternoon", "13:30", "HI-23", "History: Britain since 1945", "1 h 30 min", "Gymnasium", "46")]),
          ("Tuesday 19 January", [("Morning", "09:00", "BI-12", "Biology: Genetics and Ecology", "1 h 45 min", "Main Hall", "87"),
                                  ("Afternoon", "13:30", "FR-09", "French: Writing", "1 h 20 min", "B12", "21")]),
          ("Wednesday 20 January", [("Morning", "09:00", "CH-12", "Chemistry: Organic and Analytical", "1 h 45 min", "Main Hall", "79"),
                                    ("Afternoon", "13:30", "PH-12", "Physics: Fields and Waves", "1 h 45 min", "Main Hall", "58")])]

    def block(days, caption):
        rows, merges, cmds = [head], [], []
        for k, (day, papers) in enumerate(days):
            r = len(rows)
            merges.append((r, 0, len(papers), 1))
            for i, p in enumerate(papers):
                rows.append([day if i == 0 else None, *p])
            if k % 2:
                cmds.append(("BACKGROUND", (0, r), (-1, len(rows) - 1), band))
        d.table(rows, [118, 66, 46, 52, 226, 74, 116, 47], "lllllllr",
                [("BACKGROUND", (0, 0), (-1, 0), purple), ("GRID", (0, 0), (-1, -1), 0.5, HexColor("#9384a8")),
                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4.2),
                 ("BOTTOMPADDING", (0, 0), (-1, -1), 6)] + cmds,
                style("Times-Roman", 10.5, 12.5), style("Times-Bold", 10.5, 12.5, white), merges=merges, caption=caption,
                cap_style=style("Times-Italic", 10.5, 14), after=10)
    block(p1, "Written papers, week 1")
    d.para("Papers are listed by published start time. Candidates with extra time finish later than the length shown.",
           style("Times-Roman", 10, 12.5))
    d.new_page()
    block(p2, "Written papers, week 2")
    h1 = style("Times-Bold", 13, 16, purple)
    d.heading("Room allocations", h1, after=5)
    top = d.y
    d.table([["Room", "Seats", "Rows", "Lead invigilator"], ["Main Hall", "120", "A to K", "Mr O. Fennimore"],
             ["Gymnasium", "64", "L to Q", "Ms D. Harkaway"], ["Recital Room", "18", "R", "Mr S. Undercliffe"],
             ["B12", "24", "S and T", "Mrs V. Lomasney"], ["B14 (extra time)", "16", "U", "Miss A. Pinkerly"]],
            [105, 45, 62, 118], "lrll",
            [("LINEBELOW", (0, 0), (-1, 0), 1, purple), ("LINEBELOW", (0, 1), (-1, -1), 0.3, HexColor("#b9aecb")),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)],
            style("Times-Roman", 10.5, 12.5), style("Times-Bold", 10.5, 12.5), after=8)
    end = d.y
    # the notes stand beside the room table
    x = d.left + 372
    w = d.W - d.right - x
    d.y = top + 21
    d.truth["headings"].append({"text": "Notes for candidates", "level": 1})
    d.y -= d.put("Notes for candidates", h1, x, w) + 5
    d.items(["Be outside your room ten minutes before the start. Late arrivals may not be admitted.",
             "Bring your candidate card and place it face up on the desk.",
             "Phones, smart watches and notes must be left in the locker area.",
             "Report any clash of papers to the Examinations Office by Friday 11 December."],
            style("Times-Roman", 10.5, 13), ["1.", "2.", "3.", "4."], x=x, w=w)
    d.y = min(d.y, end)
    d.save()


if __name__ == "__main__":
    for sub in ("pdf", "truth"):
        (ROOT / sub).mkdir(exist_ok=True)
    discharge()
    energy()
    union()
    exams()
