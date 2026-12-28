"""Six business documents written straight to PDF with PyMuPDF, with their true content.

Everything in them is invented. Truth is recorded by the same calls that print the text.
Run with no arguments.
"""
import os
import json
import re
from pathlib import Path

import pymupdf

R = Path(__file__).resolve().parents[1]
SUP = os.environ.get("FONTS", "fonts") + "/"  # folder with the TrueType files named below
FAMILIES = {
    "helv": {"r": "helv", "b": "hebo", "i": "heit"},
    "times": {"r": "tiro", "b": "tibo", "i": "tiit"},
    "tahoma": {"r": SUP + "Tahoma.ttf", "b": SUP + "Tahoma Bold.ttf", "i": SUP + "Tahoma.ttf"},
    "georgia": {"r": SUP + "Georgia.ttf", "b": SUP + "Georgia Bold.ttf", "i": SUP + "Georgia Italic.ttf"},
    "verdana": {"r": SUP + "Verdana.ttf", "b": SUP + "Verdana Bold.ttf", "i": SUP + "Verdana Italic.ttf"},
    "trebuchet": {"r": SUP + "Trebuchet MS.ttf", "b": SUP + "Trebuchet MS Bold.ttf",
                  "i": SUP + "Trebuchet MS Italic.ttf"},
}
A4, LETTER = (595, 842), (612, 792)
BLACK, GREY, WHITE = (0, 0, 0), (0.4, 0.4, 0.4), (1, 1, 1)


def rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


class Box:
    """A checkbox alone in a table cell."""

    def __init__(self, checked):
        self.checked = checked


class Doc:
    def __init__(self, name, size, family, body=10):
        self.name, self.size, self.body = name, size, body
        self.family = FAMILIES[family]
        self.fonts = {s: pymupdf.Font(fontfile=f) if "/" in f else pymupdf.Font(f)
                      for s, f in self.family.items()}
        self.pdf = pymupdf.open()
        self.nwidget = 0
        self.truth = {"document": name + ".pdf", "headings": [], "list_items": [], "tables": [],
                      "checkboxes": [], "fields": []}
        self.new_page()

    def new_page(self):
        self.page = self.pdf.new_page(width=self.size[0], height=self.size[1])

    # ---- plain drawing
    def w(self, text, style="r", size=None):
        return self.fonts[style].text_length(text, size or self.body)

    def t(self, x, y, text, style="r", size=None, color=BLACK, align="l", width=0):
        """One line; y is the baseline."""
        size = size or self.body
        if align == "r":
            x += width - self.w(text, style, size)
        elif align == "c":
            x += (width - self.w(text, style, size)) / 2
        f = self.family[style]
        if "/" in f:
            self.page.insert_text((x, y), text, fontsize=size, fontname="F" + style, fontfile=f, color=color)
        else:
            self.page.insert_text((x, y), text, fontsize=size, fontname=f, color=color)

    def wrap(self, text, width, style="r", size=None):
        lines, cur = [], ""
        for word in text.split():
            trial = (cur + " " + word).strip()
            if cur and self.w(trial, style, size) > width:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        return lines + [cur] if cur else lines or [""]

    def para(self, x, y, width, text, style="r", size=None, color=BLACK, lead=1.35, align="l"):
        """Wrapped text; y is the top. Returns the y below it."""
        size = size or self.body
        for line in self.wrap(text, width, style, size):
            self.t(x, y + size, line, style, size, color, align, width)
            y += size * lead
        return y

    def line(self, x0, y0, x1, y1, color=BLACK, width=0.6):
        self.page.draw_line((x0, y0), (x1, y1), color=color, width=width)

    def rect(self, x0, y0, x1, y1, color=None, fill=None, width=0.6):
        self.page.draw_rect(pymupdf.Rect(x0, y0, x1, y1), color=color, fill=fill, width=width)

    # ---- things that are in the truth
    def heading(self, x, y, width, text, level, size, color=BLACK, style="b", align="l"):
        self.truth["headings"].append({"text": text, "level": level})
        return self.para(x, y, width, text, style, size, color, 1.25, align)

    def item(self, x, y, width, text, label=None, indent=14, size=None, bullet="\u2022", color=BLACK, lead=1.35):
        self.truth["list_items"].append({"text": text, "label": label})
        size = size or self.body
        self.t(x, y + size, label or bullet, "r", size, color)
        return self.para(x + indent, y, width - indent, text, size=size, lead=lead)

    def field(self, x, y, key, value, gap=5, vx=None, kstyle="b", vstyle="r", size=None, color=BLACK):
        """'key value' on one line; y is the baseline."""
        self.truth["fields"].append({"key": key, "value": value, "kind": "text"})
        self.t(x, y, key, kstyle, size, color)
        self.t(vx if vx is not None else x + self.w(key, kstyle, size) + gap, y, value, vstyle, size)

    def blank(self, x, y, key, x1, gap=5, vx=None, kstyle="r", size=None):
        """key followed by a line to write on, up to x1."""
        self.truth["fields"].append({"key": key, "value": "", "kind": "blank"})
        self.t(x, y, key, kstyle, size)
        self.line(vx if vx is not None else x + self.w(key, kstyle, size) + gap, y + 2, x1, y + 2)

    def box(self, x, y, side, checked, kind, in_table=False, label=""):
        """A checkbox with its top left at x, y."""
        self.truth["checkboxes"].append({"checked": checked, "in_table": in_table, "kind": kind})
        r = pymupdf.Rect(x, y, x + side, y + side)
        if kind == "widget":
            self.nwidget += 1
            wd = pymupdf.Widget()
            wd.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
            wd.field_name = f"check_{self.nwidget}"
            wd.field_label = label or wd.field_name
            wd.rect, wd.border_color, wd.border_width = r, BLACK, 0.8
            wd.fill_color, wd.text_color = WHITE, BLACK
            wd.field_value = checked
            self.page.add_widget(wd)
        else:
            self.page.draw_rect(r, color=BLACK, width=0.8)
            if checked:
                m = side * 0.2
                self.line(x + m, y + m, x + side - m, y + side - m, width=1.2)
                self.line(x + side - m, y + m, x + m, y + side - m, width=1.2)

    def option(self, x, y, text, checked, kind, side=10, gap=5, size=None):
        """Checkbox followed by its option text; y is the baseline. Returns the x after it."""
        size = size or self.body
        self.truth["fields"].append({"key": text, "value": "SELECTED" if checked else "NOT_SELECTED",
                                     "kind": "checkbox"})
        self.box(x, y - size * 0.36 - side / 2, side, checked, kind, label=text)
        self.t(x + side + gap, y, text, size=size)
        return x + side + gap + self.w(text, size=size)

    def text_input(self, x0, y0, x1, y1):
        """An empty fillable text box."""
        self.nwidget += 1
        wd = pymupdf.Widget()
        wd.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
        wd.field_name = f"text_{self.nwidget}"
        wd.rect, wd.border_color, wd.border_width = pymupdf.Rect(x0, y0, x1, y1), GREY, 0.7
        wd.field_value = ""
        self.page.add_widget(wd)

    def table(self, x, y, widths, rows, header=1, merges=(), align=None, size=None, pad=4, vpad=3.5, lead=1.25,
              rules="grid", rule_color=BLACK, rule_width=0.6, head_fill=None, head_color=BLACK, fills=None,
              bold_rows=(), valign="m", caption=None, box_side=9, min_h=0, box_kind="drawn"):
        """Print a table and record it. rules: grid, rows, none. Returns the y below it."""
        size = size or self.body
        align = align or "l" * len(widths)
        span = {(r, c): (rs, cs) for r, c, rs, cs in merges}
        fills = fills or {}
        xs = [x]
        for cw in widths:
            xs.append(xs[-1] + cw)
        bold_rows = {b % len(rows) for b in bold_rows}

        def style(r):
            return "b" if r < header or r in bold_rows else "r"

        heights, laid = [], {}
        for r, row in enumerate(rows):
            h = max(min_h, size * lead + 2 * vpad)
            for c, cell in enumerate(row):
                if cell is None or isinstance(cell, Box):
                    continue
                rs, cs = span.get((r, c), (1, 1))
                laid[r, c] = self.wrap(cell, xs[c + cs] - xs[c] - 2 * pad, style(r), size)
                if rs == 1:
                    h = max(h, len(laid[r, c]) * size * lead + 2 * vpad)
            heights.append(h)
        ys = [y]
        for h in heights:
            ys.append(ys[-1] + h)
        for r in range(len(rows)):
            fill = fills.get(r, head_fill if r < header else None)
            if fill:
                self.rect(x, ys[r], xs[-1], ys[r + 1], fill=fill)
        for r, row in enumerate(rows):
            for c, cell in enumerate(row):
                if cell is None:
                    continue
                rs, cs = span.get((r, c), (1, 1))
                x0, x1, y0, y1 = xs[c], xs[c + cs], ys[r], ys[r + rs]
                if rules == "grid":
                    self.rect(x0, y0, x1, y1, color=rule_color, width=rule_width)
                if isinstance(cell, Box):
                    self.box((x0 + x1 - box_side) / 2, (y0 + y1 - box_side) / 2, box_side, cell.checked,
                             box_kind, True, label=f"{row[0]} {rows[0][c]}")
                    continue
                a = "c" if cs > 1 and r < header else align[c]
                block = len(laid[r, c]) * size * lead
                top = y0 + vpad if valign == "t" else (y0 + y1 - block) / 2
                for k, text in enumerate(laid[r, c]):
                    if text:
                        self.t(x0 + pad, top + k * size * lead + size * (0.36 + lead / 2), text, style(r), size,
                               head_color if r < header else BLACK, a, x1 - x0 - 2 * pad)
        if rules == "rows":
            for r in range(len(rows) + 1):
                strong = r in (0, header, len(rows))
                self.line(x, ys[r], xs[-1], ys[r], rule_color if strong else (0.75, 0.75, 0.75),
                          0.9 if strong else 0.4)
        self.truth["tables"].append({
            "caption": caption, "header_rows": header,
            "cells": [["" if isinstance(c, Box) else c for c in row] for row in rows],
            "merges": [list(m) for m in merges]})
        return ys[-1]

    def each_page(self, fn):
        n = len(self.pdf)
        for i in range(n):
            self.page = self.pdf[i]
            fn(i + 1, n)

    def fix_unicode(self):
        """Some fonts share one glyph between look-alikes (hyphen and soft hyphen, semicolon and Greek question mark)
        and MuPDF names the wrong one. Map them back to the characters that were typed."""
        for xref in range(1, self.pdf.xref_length()):
            kind, ref = self.pdf.xref_get_key(xref, "ToUnicode")
            if kind == "xref":
                cmap = int(ref.split()[0])
                old = self.pdf.xref_stream(cmap)
                new = old
                for got, typed in ((b"00ad", b"002d"), (b"2010", b"002d"), (b"00a0", b"0020"), (b"037e", b"003b")):
                    new = re.sub(rb"(?i)<" + got + rb">(?=\s*\n)", b"<" + typed + b">", new)
                if new != old:
                    self.pdf.update_stream(cmap, new)

    def save(self, title):
        self.pdf.set_metadata({"title": title, "producer": "PyMuPDF", "creator": "gen_unseen_pymupdf.py"})
        self.pdf.subset_fonts()
        self.fix_unicode()
        for d in ("pdf", "truth"):
            (R / d).mkdir(exist_ok=True)
        self.pdf.save(R / "pdf" / (self.name + ".pdf"), garbage=4, deflate=True)
        (R / "truth" / (self.name + ".truth.json")).write_text(
            json.dumps(self.truth, indent=1, ensure_ascii=False) + "\n")
        print(self.name, len(self.pdf), "page(s)")


def money(v):
    return f"{v:,.2f}"


# ------------------------------------------------------------------ 1. vehicle inspection
def vehicle_inspection():
    d = Doc("u16b_vehicle_inspection", LETTER, "helv", 9.5)
    L, W = 45, 522
    d.t(L, 48, "Pinebrook Haulage Cooperative", "b", 11)
    d.t(L, 61, "Fleet Safety Office, Yard 3, 410 Quarry Loop, Eastmere", size=8.5, color=GREY)
    d.t(L, 48, "Form FS-12", "b", 9, align="r", width=W)
    d.t(L, 61, "Revision 7", size=8.5, color=GREY, align="r", width=W)
    d.line(L, 69, L + W, 69, width=1.5)
    d.heading(L, 80, W, "Daily Vehicle Inspection Checklist", 0, 17, align="c")

    y = 122
    for row in [(("Unit No.:", "T-218"), ("Date:", "14 October 2026"), ("Odometer:", "184,302 mi")),
                (("Plate:", "EM 40771"), ("Start time:", "05:40"), ("Trailer No.:", "R-0935")),
                (("Driver:", "Callum Reyes"), ("Depot:", "Eastmere North"), ("Fuel level:", "3/4"))]:
        for x, (k, v) in zip((L, L + 180, L + 365), row):
            d.field(x, y, k, v)
        y += 17
    y += 6
    d.t(L, y, "Inspection type:", "b")
    x = L + 88
    for text, on in [("Pre-trip", True), ("Post-trip", False), ("Roadside", False), ("After repair", False)]:
        x = d.option(x, y, text, on, "widget") + 24

    y = d.heading(L, y + 14, W, "Items checked", 1, 12)
    y = d.para(L, y, W, "Tick one box for every item. Any item marked Defect must be described in the remarks "
               "column and reported to the workshop before the vehicle leaves the yard.", size=9)
    # state: 0 = OK, 1 = Defect, 2 = N/A
    groups = [
        ("Engine compartment", [("Oil, coolant and washer fluid levels", 0, ""), ("Belts and hoses", 0, ""),
                                ("Battery and cable connections", 0, "")]),
        ("Cab", [("Seat belts and seat mounting", 0, ""), ("Horn and wipers", 1, "Left wiper blade split"),
                 ("Mirrors and windshield", 0, ""),
                 ("Warning triangles and extinguisher", 0, "Extinguisher tag to 03/2027")]),
        ("Exterior", [("Headlights, turn signals and brake lights", 0, ""),
                      ("Tires: tread depth and pressure", 1, "Right rear outer at 82 psi, inflated to 100 psi"),
                      ("Wheel nuts and rims", 0, ""), ("Lift gate", 2, "Not fitted")]),
        ("Brakes and coupling", [("Air pressure build-up and leakage", 0, ""), ("Parking brake", 0, ""),
                                 ("Fifth wheel and locking jaws", 0, ""), ("Trailer air lines and cable", 0, "")]),
    ]
    rows, merges, fills = [["Item", "OK", "Defect", "N/A", "Remarks"]], [], {}
    for name, items in groups:
        merges.append((len(rows), 0, 1, 5))
        fills[len(rows)] = rgb("E6E6E6")
        rows.append([name, None, None, None, None])
        for text, state, remark in items:
            rows.append([text] + [Box(state == k) for k in range(3)] + [remark])
    d.table(L, y + 4, [212, 40, 46, 40, 184], rows, merges=merges, align="lcccl", size=9, fills=fills,
            bold_rows=[m[0] for m in merges], head_fill=rgb("C9CED6"), box_kind="widget", vpad=3.2)

    d.new_page()
    y = d.heading(L, 82, W, "Defects reported", 1, 12) + 2
    for k, text in enumerate([
            "Left wiper blade split along 6 in. Replacement blade fitted from yard stock at 05:55.",
            "Right rear outer tire low. Inflated and checked again after 20 minutes with no loss of pressure. "
            "Workshop to inspect the valve at the next service.",
            "Small chip in the lower corner of the windshield, outside the wiped area. No action today."], 1):
        y = d.item(L, y, W, text, f"{k}.", 18) + 3
    y = d.heading(L, y + 12, W, "Result of inspection", 1, 12) + 12
    for text, on in [("Vehicle is safe to operate", False),
                     ("Vehicle is safe to operate after the repairs listed above", True),
                     ("Vehicle is out of service", False)]:
        d.option(L, y, text, on, "widget")
        y += 18
    y = d.heading(L, y + 6, W, "Driver statement", 1, 12)
    y = d.para(L, y + 2, W, "I have inspected the vehicle and trailer named on this form and have recorded every "
               "defect that I found. I understand that a copy stays in the cab until the next inspection.")
    y += 24
    d.blank(L, y, "Driver signature:", L + 320)
    d.blank(L + 340, y, "Date:", L + W)
    y = d.heading(L, y + 26, W, "Workshop review", 1, 12) + 12
    d.t(L, y, "Repairs needed before next trip:")
    x = d.option(L + 155, y, "Yes", False, "widget") + 24
    d.option(x, y, "No", False, "widget")
    y += 26
    d.blank(L, y, "Work order No.:", L + 220)
    d.blank(L + 240, y, "Parts ordered:", L + W)
    y += 28
    d.blank(L, y, "Mechanic name:", L + 220)
    d.blank(L + 240, y, "Signature:", L + W)
    y += 30
    d.para(L, y, W, "Keep completed forms for 90 days. White copy: Fleet Safety Office. Yellow copy: vehicle.",
           "i", 8.5, GREY)

    def furniture(i, n):
        d.t(L, 768, "FS-12 Daily Vehicle Inspection", size=8, color=GREY)
        d.t(L, 768, f"Page {i} of {n}", size=8, color=GREY, align="r", width=W)
        if i > 1:
            d.t(L, 50, "Unit T-218, 14 October 2026", size=8.5, color=GREY)
            d.line(L, 57, L + W, 57, GREY)
    d.each_page(furniture)
    d.save("Daily Vehicle Inspection Checklist")


# ------------------------------------------------------------------ 2. maintenance log
def maintenance_log():
    d = Doc("u16b_maintenance_log", (842, 595), "tahoma", 9)
    L, W = 48, 746
    green = rgb("1F5A3C")
    d.heading(L, 34, W, "Equipment Maintenance Log", 0, 19, green)
    d.t(L, 46, "Hollin Vale Dairy", "b", 10, align="r", width=W)
    d.t(L, 59, "Engineering stores, Building C", size=8.5, color=GREY, align="r", width=W)
    y = 84
    for row in [(("Equipment", "Plate heat exchanger, line 2"), ("Asset number", "HX-0207"),
                 ("Installed", "March 2019")),
                (("Manufacturer", "Orrin Thermal"), ("Serial number", "OT-55-81934"),
                 ("Location", "Pasteuriser hall"))]:
        for x, off, (k, v) in zip((L, L + 290, L + 540), (78, 84, 62), row):
            d.field(x, y, k, v, vx=x + off, kstyle="r", vstyle="b", color=GREY)
        y += 16

    entries = [
        ("08/01/2026", "WO-4410", "Monthly check. Tightened frame bolts to 85 Nm.", "None", 1.5, "P. Lindqvist", 0),
        ("05/02/2026", "WO-4467", "Replaced inlet gasket set after weeping seen at plates 14 to 17.",
         "Gasket set GS-207 (1)", 4.0, "P. Lindqvist", 318.40),
        ("06/03/2026", "WO-4521", "Monthly check. No faults.", "None", 1.0, "A. Moreau", 0),
        ("02/04/2026", "WO-4588", "Chemical clean of product side; flow rate back to 11,800 l/h.",
         "Descaler 20 l (2)", 6.5, "A. Moreau", 142.00),
        ("07/05/2026", "WO-4630", "Temperature probe TT-3 reading 1.8 °C high. Probe changed and calibrated.",
         "Pt100 probe (1), cable gland (1)", 2.5, "S. Okoro", 96.75),
        ("04/06/2026", "WO-4702", "Monthly check. Drip tray cleaned.", "None", 1.0, "P. Lindqvist", 0),
        ("23/06/2026", "WO-4739", "Emergency call: hot water pump tripped. Motor bearing seized; pump swapped "
         "with spare.", "Pump HWP-2 (1), coupling (1)", 5.0, "S. Okoro", 1284.10),
        ("09/07/2026", "WO-4771", "Monthly check. Pump alignment confirmed.", "None", 1.5, "S. Okoro", 0),
        ("06/08/2026", "WO-4826", "Annual pressure test at 10 bar for 30 minutes. Passed.", "Test plugs (4)", 3.0,
         "A. Moreau", 38.60),
        ("03/09/2026", "WO-4880", "Replaced two cracked plates and refitted the pack to 412 mm.",
         "Plate P-31 (2), gasket (2)", 7.5, "P. Lindqvist", 604.00),
    ]
    y = d.heading(L, y + 6, W, "Work carried out, January to September 2026", 1, 11.5, green)
    rows = [["Date", "Work order", "Description of work", "Parts used", "Hours", "Technician", "Cost (EUR)"]]
    for e in entries:
        rows.append([e[0], e[1], e[2], e[3], f"{e[4]:.1f}", e[5], money(e[6])])
    rows.append(["Total", "", "", "", f"{sum(e[4] for e in entries):.1f}", "", money(sum(e[6] for e in entries))])
    d.table(L - 4, y + 2, [72, 72, 252, 154, 46, 88, 70], rows, align="llllrlr", rules="none",
            valign="t", bold_rows=[-1], vpad=3, size=9)

    d.new_page()
    y = d.heading(L, 60, W, "Service planned", 1, 11.5, green)
    y = d.table(L - 4, y + 2, [90, 270, 110, 110], [
        ["Due", "Task", "Interval", "Assigned to"],
        ["01/10/2026", "Monthly check", "1 month", "A. Moreau"],
        ["15/10/2026", "Chemical clean, product and service sides", "6 months", "S. Okoro"],
        ["05/11/2026", "Calibrate probes TT-1 to TT-4", "12 months", "S. Okoro"],
        ["14/01/2027", "Full gasket change", "24 months", "P. Lindqvist"]], rules="none", valign="t", vpad=3)
    y = d.heading(L, y + 14, W, "Notes for the next shift", 1, 11.5, green) + 2
    for text in ["The spare hot water pump is now in use. A new spare is on order and is due in week 42.",
                 "Do not tighten the plate pack below 408 mm. The minimum is stamped on the frame.",
                 "Isolate steam valve SV-11 and lock it off before opening the frame. The key is held in the "
                 "control room, and the permit must be signed by the shift engineer.",
                 "Enter every job in this log on the same day, even when no parts are used."]:
        y = d.item(L, y, 560, text) + 3
    y += 26
    d.blank(L, y, "Checked by", L + 250)
    d.blank(L + 280, y, "Date", L + 420)

    def furniture(i, n):
        d.t(L, 566, "HX-0207 maintenance log", size=7.5, color=GREY)
        d.t(L, 566, f"Sheet {i} of {n}", size=7.5, color=GREY, align="r", width=W)
    d.each_page(furniture)
    d.save("Equipment Maintenance Log")


# ------------------------------------------------------------------ 3. loan letter
def loan_letter():
    d = Doc("u16b_loan_amortisation", A4, "times", 11)
    L, W = 68, 459
    navy = rgb("1B2A52")
    d.t(L, 58, "Carrick & Lowe Savings Bank", "b", 15, navy)
    d.t(L, 73, "Business Lending, 22 Tannery Street, Port Ellery PE4 9XX", "i", 9.5)
    d.t(L, 86, "Telephone 0100 555 0142, lending@carricklowe.example", "i", 9.5)
    d.line(L, 94, L + W, 94, navy, 1)
    y = 118
    for text in ["Ms Hanna Brightwell", "Brightwell Joinery Ltd", "Unit 6, Saltmarsh Works", "Port Ellery PE2 7YY"]:
        d.t(L, y, text)
        y += 14
    d.field(L + 285, 118, "Date:", "2 November 2026", vx=L + 350)
    d.field(L + 285, 132, "Our ref:", "BL/77120/HB", vx=L + 350)
    d.field(L + 285, 146, "Loan No:", "4400-0917-3", vx=L + 350)
    d.t(L, 196, "Dear Ms Brightwell")
    y = d.heading(L, 207, W, "Repayment schedule for your equipment loan", 0, 14, navy)
    y = d.para(L, y + 4, W, "Thank you for signing the loan agreement for your new panel saw. We paid the money to "
               "your business account on 30 October 2026. This letter sets out what you will pay each month, and how "
               "much of each payment goes to interest and how much reduces the loan.")
    y = d.heading(L, y + 9, W, "Loan summary", 1, 12, navy) + 13

    principal, rate, n = 24000.0, 0.069, 30
    pay = round(principal * rate / 12 / (1 - (1 + rate / 12) ** -n), 2)
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    sched, bal, m, yr = [], principal, 11, 2026
    for k in range(1, n + 1):
        interest = round(bal * rate / 12, 2)
        p = pay if k < n else round(bal + interest, 2)
        closing = round(bal - (p - interest), 2)
        due = f"{28 if m == 2 else 30} {months[m - 1]} {yr}"
        if (m, yr) == (2, 2028):
            due = "29 Feb 2028"
        sched.append((k, due, bal, p, interest, p - interest, closing))
        bal, m = closing, m + 1
        if m == 13:
            m, yr = 1, yr + 1
    tot_pay, tot_int = sum(s[3] for s in sched), sum(s[4] for s in sched)
    left = [("Amount borrowed:", "£" + money(principal)), ("Interest rate:", "6.90% a year, fixed"),
            ("Term:", f"{n} months")]
    right = [("Monthly payment:", "£" + money(pay)), ("Total interest:", "£" + money(tot_int)),
             ("Last payment:", sched[-1][1])]
    for a, b in zip(left, right):
        d.field(L, y, *a, vx=L + 100, kstyle="r", vstyle="b")
        d.field(L + 245, y, *b, vx=L + 345, kstyle="r", vstyle="b")
        y += 15.5
    y = d.heading(L, y + 1, W, "Payment schedule", 1, 12, navy)
    head = ["No.", "Due date", "Opening balance (£)", "Payment (£)", "Interest (£)", "Capital (£)",
            "Closing balance (£)"]
    body = [[str(s[0]), s[1]] + [money(v) for v in s[2:]] for s in sched]
    widths = [30, 74, 77, 68, 62, 68, 80]
    kw = dict(align="llrrrrr", size=10, rules="rows", rule_color=navy, vpad=2.3, lead=1.2)
    cut = 17
    d.table(L, y + 4, widths, [head] + body[:cut], **kw)
    d.new_page()
    y = d.table(L, 74, widths, [head] + body[cut:] + [
        ["Total", None, "", money(tot_pay), money(tot_int), money(principal), ""]],
        merges=[(n - cut + 1, 0, 1, 2)], bold_rows=[-1], **kw)
    y = d.heading(L, y + 14, W, "What you need to know", 1, 12, navy) + 2
    for k, text in enumerate([
            "We collect each payment by direct debit on the due date. If that is not a working day, we collect it on "
            "the next working day.",
            "You may repay all or part of the loan early. We charge one month of interest on the amount repaid early.",
            "If a payment is missed we will write to you within five working days. Interest is added to the overdue "
            "amount at the same rate."], 1):
        y = d.item(L, y, W, text, f"{k}.", 18, lead=1.25) + 3
    y = d.para(L, y + 7, W, "Please keep this letter with your loan agreement. If any figure does not match your "
               "records, call us on the number above before the first payment is due.")
    d.t(L, y + 24, "Yours sincerely")
    d.t(L, y + 70, "Tobias Ferrand", "b")
    d.t(L, y + 84, "Lending Manager")

    def furniture(i, n):
        d.line(L, 796, L + W, 796, navy, 0.5)
        d.t(L, 808, "Carrick & Lowe Savings Bank. Lending is subject to status and to our business terms.",
            size=8, color=GREY)
        d.t(L, 808, f"Page {i} of {n}", size=8, color=GREY, align="r", width=W)
        if i > 1:
            d.t(L, 52, "Ms Hanna Brightwell, loan 4400-0917-3", size=9, color=GREY)
            d.t(L, 52, "2 November 2026", size=9, color=GREY, align="r", width=W)
    d.each_page(furniture)
    d.save("Repayment schedule for your equipment loan")


# ------------------------------------------------------------------ 4. research newsletter
def newsletter():
    d = Doc("u16b_research_newsletter", LETTER, "georgia", 9.5)
    L, W, GAP = 46, 520, 24
    CW = (W - GAP) / 2
    teal = rgb("0B5563")
    d.rect(0, 0, 612, 12, fill=teal)
    d.heading(L, 28, W, "Coastal Soils Research Bulletin", 0, 25, teal)
    d.t(L, 78, "News from the Larkfield Institute field programme", "i", 10.5)
    d.t(L, 78, "Issue 31, Autumn 2026", "b", 9.5, align="r", width=W)
    d.line(L, 87, L + W, 87, teal, 1.2)

    H1, H2, P, LI, NL, TB = "h1", "h2", "p", "li", "nl", "table"
    story = [
        (H1, "Salt marsh trial enters its third year"),
        (P, "The marsh restoration trial at Dunmore Creek now has two full years of data. Plots that were planted with "
            "cordgrass in spring 2024 have gained an average of 11 mm of sediment, while the bare control plots lost "
            "3 mm over the same period."),
        (P, "The team, led by Dr Ines Valcourt, measured the surface height at 96 fixed pins every six weeks. The pins "
            "were read by the same two people each time to keep the error small. Three early results stand out:"),
        (LI, "Planted plots trapped most of their sediment between October and January, when storms stirred up the "
             "bay."),
        (LI, "Plots with a brush fence on the seaward side gained twice as much as plots without one."),
        (LI, "Soil salinity fell by about a fifth in the upper 10 cm of planted plots."),
        (P, "The trial runs until March 2028. A full report on the first two years will be sent to the land owners "
            "before the end of the year."),
        (H1, "New methods in the soil laboratory"),
        (P, "Two changes were made to the laboratory routine this summer. Both came from suggestions by technicians, "
            "and both have been checked against the old method on a set of 60 stored samples."),
        (H2, "Faster carbon measurements"),
        (P, "Samples are now dried at 60 degrees for 24 hours instead of 48. The difference in measured carbon was "
            "below 0.1 percentage points for every soil type except peat, which still needs the longer time."),
        (H2, "Shared sample labels"),
        (P, "Every sample bag now carries a printed label with the plot number, depth and date. Field teams should "
            "note the following:"),
        (LI, "Print labels before leaving the office; the field printer has been withdrawn."),
        (LI, "Put one label inside the bag and one outside."),
        (LI, "Write the depth in centimetres, not in inches."),
        (H1, "Yields under cover crops"),
        (P, "Growers often ask whether a winter cover crop lowers the yield of the crop that follows. Four farms on "
            "sandy loam took part in a side by side comparison in 2025 and 2026. Barley after clover gave slightly "
            "more grain than barley after bare soil, and barley after rye gave slightly less."),
        (TB, "Table 1. Barley yield, mean of four farms (t/ha)", [
            ["Winter cover", "2025", "2026", "Mean"], ["Bare soil", "5.8", "6.2", "6.0"],
            ["Clover", "6.1", "6.5", "6.3"], ["Rye", "5.5", "6.1", "5.8"], ["Clover and rye", "5.9", "6.3", "6.1"]]),
        (P, "The differences are small, and two seasons are not enough to be sure of them. The comparison will continue "
            "for two more years with three extra farms on heavier soils."),
        (H1, "How to take part"),
        (P, "We are looking for farms within 40 km of the institute that can set aside a strip of land for the next "
            "stage. To join the comparison:"),
        (NL, "Send the size, soil type and last three crops of the field to the programme office by 15 January."),
        (NL, "Agree a date for a first visit, when we will take 12 soil cores."),
        (NL, "Sow the seed mix that we supply before 20 September."),
        (P, "Seed, sampling and analysis are free of charge. Each farm receives its own results together with the "
            "averages for the whole group."),
        (H1, "People"),
        (LI, "Marguerite Oduya joins the hydrology group in January from the Tarn Valley survey."),
        (LI, "Piotr Hallam has completed his thesis on root growth in compacted clay."),
        (LI, "Dr Ines Valcourt will spend the spring term as a guest lecturer in Norhaven."),
        (H1, "Dates for your diary"),
        (LI, "12 January: open laboratory afternoon, from 14:00"),
        (LI, "9 February: talk on tidal gauges, lecture room 2"),
        (LI, "18 March: field walk at Dunmore Creek; bring boots"),
        (P, "Write to bulletin@larkfield.example to receive the next issue or to suggest a topic."),
    ]
    frames = [(L, 100, 738), (L + CW + GAP, 100, 738), (L, 64, 738), (L + CW + GAP, 64, 738)]
    fi, y, num, lead = 0, frames[0][1], 0, 1.4

    def height(b):
        if b[0] == H1:
            return 13 * 1.25 * len(d.wrap(b[1], CW, "b", 13)) + 12
        if b[0] == H2:
            return 10.5 * 1.25 * len(d.wrap(b[1], CW, "b", 10.5)) + 5
        if b[0] == P:
            return 9.5 * lead * 2
        if b[0] == TB:
            return 24 + len(b[2]) * 18
        return 9.5 * lead * len(d.wrap(b[1], CW - 14)) + 3

    def advance():
        nonlocal fi, y
        fi += 1
        if fi == 2:
            d.new_page()
        y = frames[fi][1]

    for i, b in enumerate(story):
        need = height(b) + (height(story[i + 1]) if b[0] in (H1, H2) else 0)
        if y + need > frames[fi][2]:
            advance()
        x, top, _ = frames[fi]
        if b[0] == H1:
            y = d.heading(x, y + (8 if y > top else 0), CW, b[1], 1, 13, teal) + 3
        elif b[0] == H2:
            y = d.heading(x, y + 2, CW, b[1], 2, 10.5) + 2
        elif b[0] == P:
            for line in d.wrap(b[1], CW):
                if y + 9.5 * lead > frames[fi][2]:
                    advance()
                d.t(frames[fi][0], y + 9.5, line)
                y += 9.5 * lead
            y += 5
        elif b[0] == TB:
            y = d.para(x, y + 2, CW, b[1], "i", 8.5) + 2
            y = d.table(x, y, [107, 47, 47, 47], b[2], align="lrrr", size=9, rules="rows", rule_color=teal,
                        caption=b[1]) + 9
        else:
            num = num + 1 if b[0] == NL else 0
            y = d.item(x, y, CW, b[1], f"{num}." if num else None, 14, lead=lead) + 3
        if i + 1 < len(story) and b[0] in (LI, NL) and story[i + 1][0] == P:
            y += 3

    def furniture(i, n):
        d.line(L, 752, L + W, 752, teal, 0.6)
        d.t(L, 764, "Coastal Soils Research Bulletin, Issue 31", "i", 8, GREY)
        d.t(L, 764, str(i), "r", 8, GREY, "r", W)
        if i > 1:
            d.t(L, 46, "Larkfield Institute", "i", 8.5, GREY)
            d.line(L, 53, L + W, 53, teal, 0.6)
    d.each_page(furniture)
    d.save("Coastal Soils Research Bulletin")


# ------------------------------------------------------------------ 5. expense claim
def expense_claim():
    d = Doc("u16b_expense_claim", A4, "verdana", 8.5)
    L, W = 40, 515
    plum = rgb("5B2A5E")
    d.rect(L, 34, L + W, 66, fill=plum)
    d.heading(L + 10, 40, 300, "Employee Expense Claim", 0, 15, WHITE)
    d.t(L, 54, "Mossgate Signs Ltd", "r", 9, WHITE, "r", W - 10)
    y = d.para(L, 73, W, "Complete one form for each month and send it with your receipts to the finance team by the "
               "5th of the following month.", size=8)

    def boxed(x, y, key, value, x0, x1):
        """Label, then its own bordered box."""
        d.truth["fields"].append({"key": key, "value": value, "kind": "text" if value else "blank"})
        d.t(x, y + 12, key)
        if value:
            d.rect(x0, y, x1, y + 17, color=GREY, width=0.7)
            d.t(x0 + 5, y + 12, value, "b")
        else:
            d.text_input(x0, y, x1, y + 17)

    y = d.heading(L, y + 9, W, "1. Your details", 1, 10.5, plum) + 4
    for a, b in [(("Name", "Lena Achterberg"), ("Employee No", "20466")),
                 (("Department", "Installations"), ("Claim month", "October 2026")),
                 (("Line manager", "Rupert Osei"), ("Cost centre", "")),
                 (("Email", "l.achterberg@mossgate.example"), ("Phone ext.", ""))]:
        boxed(L, y, *a, L + 82, L + 290)
        boxed(L + 310, y, *b, L + 392, L + W)
        y += 23

    y = d.heading(L, y + 8, W, "2. Expenses", 1, 10.5, plum) + 4
    items = [("05/10", "Train to Wexcombe, site survey", "Travel", 41.00, 0.0, True),
             ("05/10", "Lunch, Wexcombe", "Meals", 9.58, 1.92, True),
             ("12/10", "Hotel, one night, Harrow Bay library job", "Lodging", 74.17, 14.83, True),
             ("13/10", "Parking, Harrow Bay", "Travel", 6.67, 1.33, False),
             ("20/10", "Drill bits and wall plugs bought on site because the van stock had run out", "Materials",
              23.25, 4.65, True)]
    rows = [["Date", "Description", "Type", "Amount (£)", None, None, "Receipt"],
            [None, None, None, "Net", "VAT", "Gross", None]]
    for a, b, c, net, vat, rec in items:
        rows.append([a, b, c, money(net), money(vat), money(net + vat), Box(rec)])
    for _ in range(3):
        rows.append([""] * 6 + [Box(False)])
    net, vat = sum(i[3] for i in items), sum(i[4] for i in items)
    gross = net + vat
    rows.append(["Total", None, None, money(net), money(vat), money(gross), ""])
    last = len(rows) - 1
    y = d.table(L, y, [42, 184, 64, 55, 55, 60, 55], rows, header=2, align="lllrrrc", size=8.5,
                merges=[(0, 0, 2, 1), (0, 1, 2, 1), (0, 2, 2, 1), (0, 3, 1, 3), (0, 6, 2, 1), (last, 0, 1, 3)],
                head_fill=rgb("EADFEA"), rule_color=rgb("8A7A8C"), bold_rows=[-1], min_h=19)

    y = d.heading(L, y + 12, W, "3. Mileage in your own car", 1, 10.5, plum) + 14
    miles, per, advance = 64, 0.45, 50.0
    d.field(L, y, "Miles driven:", str(miles), kstyle="r", vstyle="b")
    d.field(L + 150, y, "Rate per mile:", f"£{per:.2f}", kstyle="r", vstyle="b")
    d.field(L + 320, y, "Mileage claimed:", "£" + money(miles * per), kstyle="r", vstyle="b")
    y += 18
    d.field(L, y, "Advance received:", "£" + money(advance), kstyle="r", vstyle="b")
    d.field(L + 320, y, "Amount to be paid:", "£" + money(gross + miles * per - advance), kstyle="r", vstyle="b")

    y = d.heading(L, y + 13, W, "4. How we should pay you", 1, 10.5, plum) + 15
    x = L
    for text, on in [("With my next salary", True), ("Bank transfer", False), ("Petty cash (under £30)", False)]:
        x = d.option(x, y, text, on, "drawn") + 28

    y = d.heading(L, y + 13, W, "5. Declaration and approval", 1, 10.5, plum)
    y = d.para(L, y + 2, W, "I paid these costs for company business and have not claimed them elsewhere. Receipts are "
               "attached for every item marked in the table.") + 20
    for a, b in [("Employee signature", "Date"), ("Manager signature", "Date")]:
        d.blank(L, y, a, L + 330, vx=L + 105)
        d.blank(L + 350, y, b, L + W, vx=L + 382)
        y += 28

    y -= 10
    d.rect(L, y, L + W, y + 62, fill=rgb("F1F1F1"))
    d.heading(L + 10, y + 6, 200, "For finance use only", 1, 10.5, plum)
    x = d.option(L + 230, y + 16, "Receipts checked", False, "drawn") + 24
    d.option(x, y + 16, "VAT reclaimed", False, "drawn")
    d.blank(L + 10, y + 46, "Voucher No:", L + 170)
    d.blank(L + 185, y + 46, "Paid on:", L + 325)
    d.blank(L + 340, y + 46, "Paid by:", L + W - 10)
    d.t(L, 818, "Form FIN-03, version 4", size=7, color=GREY)
    d.t(L, 818, "Page 1 of 1", size=7, color=GREY, align="r", width=W)
    d.save("Employee Expense Claim")


# ------------------------------------------------------------------ 6. food safety audit
def food_audit():
    d = Doc("u16b_food_safety_audit", LETTER, "trebuchet", 10)
    L, W = 54, 504
    red, pale = rgb("8C2F1B"), rgb("F6E9E4")
    d.heading(L, 62, W, "Food Safety Audit Report", 0, 21, red)
    d.t(L, 104, "Saffron Row Kitchens, central production unit", size=11.5)
    y = 132
    for a, b in [(("Audit date:", "22 September 2026"), ("Report No.:", "FSA-2026-118")),
                 (("Auditor:", "Beatrix Nolan"), ("Site contact:", "Emil Santoro")),
                 (("Audit type:", "Unannounced, full scope"), ("Overall rating:", "Satisfactory"))]:
        d.field(L, y, *a, vx=L + 72)
        d.field(L + 270, y, *b, vx=L + 358)
        y += 16
    y = d.heading(L, y + 4, W, "Summary", 1, 13, red)
    y = d.para(L, y + 2, W, "The site prepares about 2,400 chilled meals a day for schools and care homes. Food was "
               "handled safely during the visit and staff could explain the controls for their own work. Four points "
               "need attention; one of them, the temperature of cold store 2, had to be corrected on the day.")

    areas = [("Receiving and supplier approval", 20, 19), ("Cold storage and temperature control", 30, 21),
             ("Preparation and cross-contamination", 30, 28), ("Cooking, cooling and reheating", 30, 29),
             ("Personal hygiene and hand washing", 20, 18), ("Cleaning and pest control", 25, 20),
             ("Allergen management", 25, 24), ("Records and staff training", 20, 16)]

    def rating(p):
        return "Good" if p >= 90 else "Satisfactory" if p >= 75 else "Needs improvement"
    rows = [["Area audited", "Maximum", "Score", "Percent", "Rating"]]
    for a, m, s in areas:
        rows.append([a, str(m), str(s), f"{100 * s / m:.0f}%", rating(100 * s / m)])
    m, s = sum(a[1] for a in areas), sum(a[2] for a in areas)
    rows.append(["Total", str(m), str(s), f"{100 * s / m:.1f}%", "Satisfactory"])
    assert 75 <= 100 * s / m < 90
    y = d.heading(L, y + 10, W, "Scores by area", 1, 13, red) + 4
    fills = {r: pale for r in range(2, len(rows) - 1, 2)}
    fills[len(rows) - 1] = rgb("E3C8BE")
    y = d.table(L, y, [212, 64, 54, 62, 112], rows, align="lrrrl", rules="none", head_fill=red, head_color=WHITE,
                fills=fills, bold_rows=[-1], pad=7, vpad=4.2, size=9.5)
    y = d.para(L, y + 5, W, "Good: 90% or more. Satisfactory: 75% to 89%. Needs improvement: below 75%.", "i", 8.5,
               GREY)
    y = d.heading(L, y + 12, W, "What the site does well", 1, 13, red) + 2
    for text in ["Allergen information is printed on every tray label and matches the recipe sheets that were checked.",
                 "Cooking temperatures are recorded for each batch, and all 36 records sampled were above 75 °C.",
                 "Raw and cooked foods are prepared in separate rooms with colour-coded boards and knives."]:
        y = d.item(L, y, W, text) + 3

    d.new_page()
    y = d.heading(L, 62, W, "Findings", 1, 13, red) + 2
    for title, text, subs in [
            ("Finding 1: Cold store 2 above the limit",
             "The air temperature was 9.4 °C at 10:15 and the core of a tray of cooked rice was 8.1 °C. The limit is "
             "5 °C. The door seal was torn and the alarm had been silenced. The site:",
             ["moved all food to cold store 1 within 20 minutes;",
              "discarded 14 trays that had been above 8 °C for an unknown time;",
              "called the refrigeration contractor, who replaced the seal the same afternoon."]),
            ("Finding 2: Gaps in the cleaning record",
             "The cleaning record for the slicer was not signed on six of the last 30 days. The slicer was clean when "
             "inspected.", []),
            ("Finding 3: Hand wash basin blocked",
             "Empty crates were stacked in front of the basin at the packing line. They were removed during the visit.",
             []),
            ("Finding 4: Refresher training overdue",
             "Five of 41 food handlers had not completed the yearly refresher course.", [])]:
        y = d.heading(L, y + 4, W, title, 2, 10.5)
        y = d.para(L, y + 1, W, text)
        for k, sub in enumerate(subs):
            y = d.item(L + 14, y + 2, W - 14, sub, "abc"[k] + ")", 18)
        y += 3
    y = d.heading(L, y + 9, W, "Corrective action plan", 1, 13, red) + 4
    y = d.table(L, y, [58, 224, 110, 112], [
        ["Finding", "Action required", "Responsible", "Complete by"],
        ["1", "Reconnect the alarm to the duty phone and test it weekly. Add door seals to the monthly inspection.",
         "Maintenance lead", "29 September 2026"],
        ["2", "Supervisor to check and countersign the cleaning record at the end of each shift.",
         "Shift supervisors", "6 October 2026"],
        ["3", "Mark the floor around the basin as a no-storage area.", "Packing manager", "6 October 2026"],
        ["4", "Book the refresher course for the five staff members and send the certificates to the auditor.",
         "Human resources", "30 October 2026"]],
        align="clll", rules="none", head_fill=red, head_color=WHITE, fills={2: pale, 4: pale}, pad=7, vpad=4.2,
        size=9.5, valign="t")
    y = d.para(L, y + 12, W, "A follow-up visit will take place within eight weeks. The site must keep evidence of each "
               "completed action for the auditor to see.")
    y += 32
    d.blank(L, y, "Auditor signature:", L + 300)
    d.blank(L + 320, y, "Date:", L + W)
    y += 28
    d.blank(L, y, "Site representative:", L + 300)
    d.blank(L + 320, y, "Date:", L + W)

    def furniture(i, n):
        d.t(L, 40, "Tarrant Food Assurance", "b", 9, GREY)
        d.t(L, 40, "Confidential", "r", 9, GREY, "r", W)
        d.line(L, 47, L + W, 47, red, 0.8)
        d.t(L, 760, f"FSA-2026-118  |  Page {i} of {n}", size=8, color=GREY, align="c", width=W)
    d.each_page(furniture)
    d.save("Food Safety Audit Report")


if __name__ == "__main__":
    for make in (vehicle_inspection, maintenance_log, loan_letter, newsletter, expense_claim, food_audit):
        make()
