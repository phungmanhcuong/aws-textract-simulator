"""Twelve invented one-page papers (ten bills and receipts, two identity papers) with their true content.

Every printed value is recorded in the truth at the place where it is drawn. Half of the papers are made with
ReportLab, half with PyMuPDF. All people, firms, addresses and numbers are invented.
"""
import json
import re
from pathlib import Path

import pymupdf
from reportlab.lib.colors import Color
from reportlab.pdfgen import canvas
from reportlab.platypus import Table

ROOT = Path(__file__).resolve().parent.parent / "papers"
PDF, TRUTH = ROOT / "pdf", ROOT / "truth"
A4, LETTER = (595.28, 841.89), (612.0, 792.0)
BLACK, GREY, WHITE = (0, 0, 0), (0.4, 0.4, 0.4), (1, 1, 1)
RL_FONTS = {"H": "Helvetica", "HB": "Helvetica-Bold", "HI": "Helvetica-Oblique", "T": "Times-Roman",
            "TB": "Times-Bold", "TI": "Times-Italic", "C": "Courier", "CB": "Courier-Bold"}
MU_FONTS = {"H": "helv", "HB": "hebo", "HI": "heit", "T": "tiro", "TB": "tibo", "TI": "tiit", "C": "cour", "CB": "cobo"}


class Paper:
    """A page with its origin at the top left; y is the text baseline."""

    def __init__(self, name, size, kind="expense"):
        self.name, (self.w, self.h), self.path = name, size, PDF / f"{name}.pdf"
        self.truth = {"kind": kind, "summary": {}, "items": []} if kind == "expense" else {"kind": kind, "fields": {}}

    def true(self, key, value):
        """Record a value and give it back to be printed."""
        self.truth["summary" if "summary" in self.truth else "fields"][key] = value
        return value

    def item(self, name, qty=None, unit=None, price=None):
        row = {"ITEM": name, "QUANTITY": qty, "UNIT_PRICE": unit, "PRICE": price}
        self.truth["items"].append({k: v for k, v in row.items() if v is not None})

    def block(self, x, y, value, font="H", size=9, lead=None, **kw):
        """Lines of text under each other; gives the baseline after the last one."""
        for part in value.split("\n"):
            self.text(x, y, part, font, size, **kw)
            y += lead or size * 1.3
        return y


class RL(Paper):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.c = canvas.Canvas(str(self.path), pagesize=(self.w, self.h), invariant=1)
        self.c.setTitle(self.name)

    def text(self, x, y, s, font="H", size=9, color=BLACK, align="l"):
        self.c.setFont(RL_FONTS[font], size)
        self.c.setFillColor(Color(*color))
        {"l": self.c.drawString, "r": self.c.drawRightString, "c": self.c.drawCentredString}[align](x, self.h - y, s)

    def line(self, x0, y0, x1, y1, width=0.6, color=BLACK, dash=None):
        self.c.setStrokeColor(Color(*color))
        self.c.setLineWidth(width)
        self.c.setDash(dash or [])
        self.c.line(x0, self.h - y0, x1, self.h - y1)

    def rect(self, x0, y0, x1, y1, fill=None, stroke=None, width=0.6):
        if fill:
            self.c.setFillColor(Color(*fill))
        if stroke:
            self.c.setStrokeColor(Color(*stroke))
        self.c.setLineWidth(width)
        self.c.setDash([])
        self.c.rect(x0, self.h - y1, x1 - x0, y1 - y0, fill=int(bool(fill)), stroke=int(bool(stroke)))

    def table(self, x, y, rows, widths, style):
        """A ReportLab table with its top at y; gives its bottom."""
        t = Table(rows, colWidths=widths)
        t.setStyle(style)
        _, height = t.wrapOn(self.c, sum(widths), self.h)
        t.drawOn(self.c, x, self.h - y - height)
        return y + height

    def save(self):
        self.c.showPage()
        self.c.save()


class MU(Paper):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.doc = pymupdf.open()
        self.page = self.doc.new_page(width=self.w, height=self.h)

    def text(self, x, y, s, font="H", size=9, color=BLACK, align="l"):
        # PyMuPDF measures the yen sign too narrow; it is as wide as a digit.
        width = pymupdf.get_text_length(s.replace("¥", "0"), fontname=MU_FONTS[font], fontsize=size)
        x -= {"l": 0, "r": width, "c": width / 2}[align]
        self.page.insert_text((x, y), s, fontname=MU_FONTS[font], fontsize=size, color=color)

    def line(self, x0, y0, x1, y1, width=0.6, color=BLACK, dash=None):
        self.page.draw_line((x0, y0), (x1, y1), color=color, width=width, dashes=f"[{dash[0]} {dash[1]}] 0" if dash else None)

    def rect(self, x0, y0, x1, y1, fill=None, stroke=None, width=0.6):
        self.page.draw_rect(pymupdf.Rect(x0, y0, x1, y1), color=stroke, fill=fill, width=width if stroke else 0)

    def save(self):
        self.doc.set_metadata({"title": self.name, "producer": "PyMuPDF", "creator": ""})
        self.doc.save(self.path, garbage=3, deflate=True, no_new_id=True)
        self.doc.close()


def en(v, digits=2):
    return f"{v:,.{digits}f}"


def german(v):
    return en(v).translate(str.maketrans(",.", ".,"))


def swiss(v):
    return en(v).replace(",", "'")


def indian(v):
    whole, cents = f"{v:.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    return ",".join(re.findall(r"\d{1,2}(?=(?:\d\d)*$)", head) + [tail]) + "." + cents


def plumbing_gb():
    """Vendor at the right; labels with colons beside their values; fully ruled table."""
    p = RL("u17d_plumbing_invoice_gb", A4)
    navy = (0.1, 0.2, 0.42)
    p.text(48, 78, "INVOICE", "HB", 26, navy)
    p.text(547, 62, p.true("VENDOR_NAME", "Pellbrook Heating & Plumbing Ltd"), "HB", 13, navy, "r")
    y = p.block(547, 78, p.true("VENDOR_ADDRESS", "Unit 4, Tannery Yard\nMill Lane\nOtterby\nYO99 4ZQ"), size=9, lead=12, align="r")
    p.text(547, y, "Tel: " + p.true("VENDOR_PHONE", "01632 960 418"), size=9, align="r")
    p.text(547, y + 12, "accounts@pellbrook.example", size=9, align="r")
    p.text(547, y + 24, "VAT Reg No: GB 000 1234 00", size=9, align="r")
    p.line(48, 172, 547, 172, 1.5, navy)
    p.text(48, 194, "Bill to:", "HB", 9.5)
    p.text(48, 208, p.true("RECEIVER_NAME", "Marchmont Lettings"), size=9.5)
    p.block(48, 221, p.true("RECEIVER_ADDRESS", "17 Corn Exchange Street\nOtterby\nYO99 1BD"), size=9.5, lead=13)
    p.text(210, 194, "Work carried out at:", "HB", 9.5)
    p.block(210, 208, "Flat 2, 63 Quarry Road\nOtterby\nYO99 6LT", size=9.5, lead=13)
    for i, (label, key, value) in enumerate([
            ("Invoice No:", "INVOICE_RECEIPT_ID", "PHP-20418"), ("Invoice Date:", "INVOICE_RECEIPT_DATE", "09/11/2026"),
            ("Your Order No:", "PO_NUMBER", "ML/7730"), ("Payment Terms:", "PAYMENT_TERMS", "30 days net"),
            ("Due Date:", "DUE_DATE", "09/12/2026")]):
        p.text(380, 194 + i * 15, label, "HB", 9.5)
        p.text(466, 194 + i * 15, p.true(key, value), size=9.5)
    rows, total = [["Description", "Qty", "Unit Price", "Amount"]], 0
    for name, qty, unit in [
            ("Call-out and fault finding, first hour", 1, 78.00),
            ("Labour, two engineers: drain down system,\nremove failed cylinder and make good", 6.5, 54.00),
            ("Unvented hot water cylinder, 210 litre,\nstainless steel, with fittings kit", 1, 742.50),
            ("22 mm copper pipe, 3 m length", 4, 21.35),
            ("Pressure reducing valve, 3 bar", 1, 46.80),
            ("Removal and disposal of old cylinder", 1, 35.00)]:
        total += qty * unit
        row = [name, f"{qty:g}", "£" + en(unit), "£" + en(qty * unit)]
        p.item(*row)
        rows.append(row)
    y = p.table(48, 288, rows, [279, 50, 80, 90], [
        ("FONT", (0, 0), (-1, -1), "Helvetica", 9.5, 12), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 9.5, 12),
        ("GRID", (0, 0), (-1, -1), 0.6, Color(*navy)), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)])
    vat = round(total * 0.2, 2)
    for label, key, value, font in [("Subtotal:", "SUBTOTAL", total, "H"), ("VAT @ 20%:", "TAX", vat, "H"),
                                    ("Total:", "TOTAL", total + vat, "HB")]:
        y += 18
        p.text(451, y, label, font, 10, align="r")
        p.text(541, y, p.true(key, "£" + en(value)), font, 10, align="r")
    p.line(380, y + 7, 547, y + 7, 1.5, navy)
    y += 44
    p.text(48, y, "Payment by bank transfer", "HB", 9.5)
    p.block(48, y + 14, "Account name: Pellbrook Heating & Plumbing Ltd\nSort code: 00-00-00\nAccount number: 00001234", size=9.5, lead=13)
    p.text(48, y + 66, "Please quote the invoice number with your payment. All work is guaranteed for twelve months.", "HI", 9, GREY)
    p.text(297.6, 806, "Registered in England and Wales No. 00001234", size=7.5, color=GREY, align="c")
    p.save()
    return p


def vet_us():
    """Vendor in the centre; labels above their values in a strip; shaded rows without rules."""
    p = MU("u17d_vet_clinic_invoice_us", LETTER)
    green, pale = (0.13, 0.4, 0.33), (0.91, 0.96, 0.94)
    p.text(306, 62, p.true("VENDOR_NAME", "Juniper Hollow Animal Hospital"), "TB", 21, green, "c")
    y = p.block(306, 80, p.true("VENDOR_ADDRESS", "2280 Saddle Creek Road\nBirch Falls, OR 97999"), "T", 10.5, 14, align="c")
    p.text(306, y, p.true("VENDOR_PHONE", "(541) 555-0136"), "T", 10.5, align="c")
    p.rect(54, 130, 558, 170, fill=green)
    strip = [("INVOICE NUMBER", "INVOICE_RECEIPT_ID", "118-6042"), ("INVOICE DATE", "INVOICE_RECEIPT_DATE", "Oct 9, 2026"),
             ("CLIENT ID", None, "30577"), ("DUE DATE", "DUE_DATE", "Oct 23, 2026")]
    for i, (label, key, value) in enumerate(strip):
        p.text(66 + i * 126, 145, label, "H", 7.5, (0.85, 0.94, 0.9))
        p.text(66 + i * 126, 161, p.true(key, value) if key else value, "HB", 11, WHITE)
    p.text(54, 196, "CLIENT", "HB", 8, green)
    p.text(54, 211, p.true("RECEIVER_NAME", "Theodora Winslade"), "H", 10.5)
    p.block(54, 225, p.true("RECEIVER_ADDRESS", "915 Larkspur Court, Apt 6\nBirch Falls, OR 97998"), "H", 10.5, 14)
    p.text(320, 196, "PATIENT", "HB", 8, green)
    p.block(320, 211, "Biscuit - canine, beagle mix\nMale, neutered, 7 years\nWeight 28.4 lb", "H", 10.5, 14)
    y = 278
    for x, s, a in [(62, "Service or Product", "l"), (380, "Qty", "r"), (462, "Price Each", "r"), (550, "Total", "r")]:
        p.text(x, y, s, "HB", 10, green, a)
    p.line(54, y + 7, 558, y + 7, 1.2, green)
    y += 8
    total = 0
    for i, (name, qty, unit) in enumerate([
            ("Office examination", 1, 68.00),
            ("Dental cleaning under anesthesia,\ngrade 2, with full-mouth radiographs", 1, 415.00),
            ("Pre-anesthetic blood panel", 1, 122.50),
            ("Tooth extraction, single root", 2, 47.25),
            ("Carprofen 75 mg chewable tablets,\nbottle of 30", 1, 38.90),
            ("Rabies vaccine, 3 year", 1, 29.00),
            ("Nail trim", 1, 0.00)]):
        lines = name.count("\n") + 1
        height = 10 + 13 * lines
        if i % 2 == 0:
            p.rect(54, y, 558, y + height, fill=pale)
        row = [name, str(qty), en(unit), en(qty * unit)]
        p.item(*row)
        p.block(62, y + 15, name, "H", 10, 13)
        for x, s in zip((380, 462, 550), row[1:]):
            p.text(x, y + 15, s, "H", 10, align="r")
        total += qty * unit
        y += height
    p.line(54, y, 558, y, 1.2, green)
    tax = 0.00
    y += 20
    for label, key, value, font in [("Subtotal", "SUBTOTAL", en(total), "H"), ("Sales Tax", "TAX", en(tax), "H"),
                                    ("Invoice Total", "TOTAL", "$" + en(total + tax), "HB"),
                                    ("Deposit Received 10/02/2026", None, "-200.00", "H"),
                                    ("Balance Due", "AMOUNT_DUE", "$" + en(total + tax - 200), "HB")]:
        p.text(462, y, label, font, 10.5, align="r")
        p.text(550, y, p.true(key, value) if key else value, font, 10.5, align="r")
        y += 17
    y += 22
    p.text(54, y, "Reminders for Biscuit", "HB", 10, green)
    p.block(54, y + 15, "Recheck of extraction sites in 10 to 14 days\nHeartworm test due April 2027", "H", 9.5, 13)
    p.text(306, 748, "Thank you for trusting us with your companion's care.", "TI", 11, green, "c")
    p.save()
    return p


def freight_de():
    """Vendor address only in the footer; labels without colons; plain table with the quantity first; decimal commas."""
    p = RL("u17d_freight_invoice_de", A4)
    red = (0.7, 0.12, 0.1)
    p.rect(57, 40, 66, 66, fill=red)
    p.rect(69, 48, 78, 66, fill=red)
    p.text(86, 62, p.true("VENDOR_NAME", "Nordhafen Spedition GmbH"), "HB", 15)
    p.text(57, 132, p.true("RECEIVER_NAME", "Ahlbrecht Keramik KG"), size=10.5)
    p.block(57, 146, p.true("RECEIVER_ADDRESS", "Töpferweg 12\n31999 Lindenau"), size=10.5, lead=14)
    for i, (label, key, value) in enumerate([
            ("Invoice number", "INVOICE_RECEIPT_ID", "RE-2026-08811"), ("Invoice date", "INVOICE_RECEIPT_DATE", "29.10.2026"),
            ("Customer number", None, "40392"), ("Your order", "PO_NUMBER", "B-55170"), ("Date of service", None, "22.10.2026"),
            ("Payable by", "DUE_DATE", "28.11.2026")]):
        p.text(352, 132 + i * 14, label, size=9.5, color=GREY)
        p.text(455, 132 + i * 14, p.true(key, value) if key else value, size=9.5)
    p.text(57, 256, "Invoice", "HB", 17)
    p.text(57, 276, "Consignment NH 77204, Lindenau to Rotterdam, 3 loading places", size=9.5)
    xs = [(57, "l"), (112, "r"), (130, "l"), (174, "l"), (446, "r"), (538, "r")]
    y = 306
    for (x, a), s in zip(xs, ["Pos.", "Quantity", "Unit", "Service", "Unit price EUR", "Amount EUR"]):
        p.text(x if s != "Quantity" else 118, y, s, "HB", 9, align=a)
    p.line(57, y + 6, 538, y + 6, 0.8)
    y += 22
    total = 0
    for i, (qty, unit, name, price) in enumerate([
            (486, "km", "Road haulage, full trailer 13,6 m", 1.85),
            (24, "pal", "Loading and securing of euro pallets\nincluding edge protection", 6.40),
            (1, "pcs", "Export declaration", 65.00),
            (2.5, "h", "Waiting time at unloading place\nin excess of two free hours", 58.00),
            (1, "pcs", "Diesel surcharge October, 11,5 % of haulage", 103.40)], 1):
        amount = round(qty * price, 2)
        total += amount
        q = f"{qty:g}".replace(".", ",")
        p.item(name, q, german(price), german(amount))
        for (x, a), s in zip(xs, [str(i), q, unit]):
            p.text(x, y, s, size=9.5, align=a)
        p.block(174, y, name, size=9.5, lead=12.5)
        p.text(446, y, german(price), size=9.5, align="r")
        p.text(538, y, german(amount), size=9.5, align="r")
        y += 12.5 * (name.count("\n") + 1) + 7
    p.line(57, y - 6, 538, y - 6, 0.4)
    vat = round(total * 0.19, 2)
    y += 10
    for label, key, value in [("Net amount", "SUBTOTAL", total), ("VAT 19 %", "TAX", vat)]:
        p.text(320, y, label, size=9.5)
        p.text(538, y, p.true(key, german(value)), size=9.5, align="r")
        y += 15
    p.line(320, y - 9, 538, y - 9, 0.4)
    y += 5
    p.text(320, y, "Invoice amount EUR", "HB", 10.5)
    p.text(538, y, p.true("TOTAL", german(total + vat)), "HB", 10.5, align="r")
    p.line(320, y + 5, 538, y + 5, 1.2)
    y += 44
    p.text(57, y, "Terms of payment", "HB", 9.5)
    p.text(160, y, p.true("PAYMENT_TERMS", "30 days without deduction"), size=9.5)
    p.block(57, y + 20, "We work solely on the basis of our general terms for freight forwarders, which we send on request.\n"
            "Complaints about this invoice are accepted within 14 days of receipt.", size=8.5, lead=12)
    p.line(57, 764, 538, 764, 0.6, red)
    p.text(57, 777, p.true("VENDOR_ADDRESS", "Kaistraße 88\n24999 Nordhafen").split("\n")[0], size=7.5, color=GREY)
    p.text(57, 787, p.truth["summary"]["VENDOR_ADDRESS"].split("\n")[1], size=7.5, color=GREY)
    p.text(190, 777, "Phone " + p.true("VENDOR_PHONE", "+49 4999 5550147"), size=7.5, color=GREY)
    p.text(190, 787, "rechnung@nordhafen.example", size=7.5, color=GREY)
    p.block(330, 777, "Commercial register HRB 00417\nManaging director Imke Tornquist", size=7.5, lead=10, color=GREY)
    p.block(458, 777, "VAT ID DE000000417\nTax no. 00/417/00000", size=7.5, lead=10, color=GREY)
    p.save()
    return p


def electricity_au():
    """Utility bill: vendor at the left, amount and due date in a box at the right, usage table with units."""
    p = MU("u17d_electricity_bill_au", A4)
    orange, sand = (0.85, 0.42, 0.05), (0.99, 0.95, 0.88)
    p.rect(0, 0, p.w, 10, fill=orange)
    p.text(45, 52, p.true("VENDOR_NAME", "Wattlebird Energy"), "HB", 20, orange)
    p.block(45, 68, p.true("VENDOR_ADDRESS", "Level 3, 40 Jetty Parade\nPort Ellery SA 5999"), size=8.5, lead=11, color=GREY)
    p.text(45, 90, "ABN 00 000 041 700", size=8.5, color=GREY)
    p.text(550, 48, "Tax invoice", "HB", 13, align="r")
    p.text(550, 64, "Electricity account", size=10, align="r")
    p.text(60, 148, p.true("RECEIVER_NAME", "Mr Desmond Akerley"), size=10.5)
    p.block(60, 162, p.true("RECEIVER_ADDRESS", "8 Banksia Close\nPort Ellery SA 5998"), size=10.5, lead=14)
    p.rect(335, 88, 550, 232, fill=sand, stroke=orange, width=1)
    for y, label, key, value in [(106, "Account number", None, "7004 118 352"), (138, "Bill number", "INVOICE_RECEIPT_ID", "300918274"),
                                 (170, "Issue date", "INVOICE_RECEIPT_DATE", "6 Nov 2026")]:
        p.text(347, y, label, size=8, color=GREY)
        p.text(347, y + 13, p.true(key, value) if key else value, "HB", 10.5)
    p.text(347, 202, "Billing period", size=8, color=GREY)
    p.text(347, 215, "1 Aug 2026 to 31 Oct 2026", "HB", 10.5)
    y = 290
    p.text(45, y, "Your charges this period", "HB", 13, orange)
    y += 22
    for x, s, a in [(45, "Charge", "l"), (320, "Usage", "r"), (430, "Rate", "r"), (550, "Amount", "r")]:
        p.text(x, y, s, "HB", 9, align=a)
    p.line(45, y + 6, 550, y + 6, 0.8, orange)
    y += 21
    total = 0
    for name, qty, unit, rate in [
            ("Daily supply charge", 92, "days", 1.0450),
            ("Peak usage\n3 pm to 9 pm every day", 418, "kWh", 0.4620),
            ("Off-peak usage", 705, "kWh", 0.2715),
            ("Controlled load\nHot water, separately metered", 266, "kWh", 0.1980),
            ("Solar feed-in credit", 540, "kWh", -0.0600)]:
        amount = round(qty * rate + 1e-9, 2)
        total += amount
        sign = "-" if rate < 0 else ""
        row = [name, f"{qty} {unit}", f"{sign}${abs(rate):.4f}", f"{sign}${en(abs(amount))}"]
        p.item(*row)
        p.block(45, y, name, size=9.5, lead=12)
        for x, s in zip((320, 430, 550), row[1:]):
            p.text(x, y, s, size=9.5, align="r")
        y += 12 * (name.count("\n") + 1) + 9
        p.line(45, y - 13, 550, y - 13, 0.3, (0.8, 0.8, 0.8))
        y += 2
    gst = round(total * 0.1, 2)
    due = total + gst
    y += 4
    for label, key, value, font in [("Total excluding GST", "SUBTOTAL", total, "H"), ("GST", "TAX", gst, "H"),
                                    ("Total charges including GST", "TOTAL", due, "HB")]:
        p.text(300, y, label, font, 10)
        p.text(550, y, p.true(key, "$" + en(value)), font, 10, align="r")
        y += 16
    y += 16
    p.text(45, y, "Account summary", "HB", 13, orange)
    y += 20
    for label, value in [("Balance of last bill", "$402.18"), ("Payment received 24 Aug 2026, thank you", "-$402.18")]:
        p.text(45, y, label, size=9.5)
        p.text(550, y, value, size=9.5, align="r")
        y += 15
    y += 14
    p.rect(45, y, 550, y + 50, fill=orange)
    p.text(60, y + 17, "Amount due", size=9, color=WHITE)
    p.text(60, y + 38, p.true("AMOUNT_DUE", "$" + en(due)), "HB", 18, WHITE)
    p.text(300, y + 17, "Due date", size=9, color=WHITE)
    p.text(300, y + 38, p.true("DUE_DATE", "27 Nov 2026"), "HB", 18, WHITE)
    p.block(45, y + 78, "Biller code 000417. Reference 7004 118 352. Payments made after the due date may attract a late fee of $12.00.\n"
            "If you are having trouble paying, please talk to us before the due date about a payment plan.", size=8.5, lead=12)
    p.text(45, 812, "Questions about this bill? Call " + p.true("VENDOR_PHONE", "1300 555 019") + ", 8 am to 6 pm on weekdays", size=8.5, color=GREY)
    p.save()
    return p


def diner_us():
    """Till receipt, 80 mm: Courier, vendor in the centre, quantity before the item, tip."""
    p = RL("u17d_diner_receipt_us", (226.8, 368))
    mid, left, right = 113.4, 14, 212.8
    p.text(mid, 32, p.true("VENDOR_NAME", "THE COPPER SPOON DINER"), "CB", 11.5, align="c")
    y = p.block(mid, 46, p.true("VENDOR_ADDRESS", "604 Depot Street\nMillrace, OH 44999"), "C", 9, 11.5, align="c")
    p.text(mid, y, p.true("VENDOR_PHONE", "330-555-0174"), "C", 9, align="c")
    y += 24
    p.text(left, y, "Check " + p.true("INVOICE_RECEIPT_ID", "4417"), "C", 9)
    p.text(right, y, "Table 12", "C", 9, align="r")
    y += 12
    p.text(left, y, p.true("INVOICE_RECEIPT_DATE", "11/21/2026"), "C", 9)
    p.text(right, y, "8:47 AM", "C", 9, align="r")
    p.text(left, y + 12, "Server: Rosalind", "C", 9)
    p.text(right, y + 12, "Guests 3", "C", 9, align="r")
    y += 20
    p.line(left, y, right, y, 0.8, dash=[3, 2])
    y += 15
    total = 0
    for name, qty, unit in [("Buttermilk Pancakes", 1, 9.75), ("Farmhouse Omelet\nw/ rye toast", 1, 12.50),
                            ("Corned Beef Hash", 1, 13.25), ("Coffee", 3, 3.25), ("Orange Juice Lg", 1, 4.50)]:
        total += qty * unit
        p.item(name, str(qty), None, en(qty * unit))
        p.text(left, y, str(qty), "C", 9)
        p.text(right, y, en(qty * unit), "C", 9, align="r")
        y = p.block(left + 18, y, name, "C", 9, 11) + 3
    p.line(left, y - 5, right, y - 5, 0.8, dash=[3, 2])
    y += 10
    tax, tip = round(total * 0.0675, 2), 10.00
    for label, key, value in [("Subtotal", "SUBTOTAL", total), ("Tax", "TAX", tax), ("Tip", "GRATUITY", tip)]:
        p.text(left, y, label, "C", 9)
        p.text(right, y, p.true(key, en(value)), "C", 9, align="r")
        y += 12.5
    y += 5
    p.text(left, y, "TOTAL", "CB", 13)
    p.text(right, y, p.true("TOTAL", "$" + en(total + tax + tip)), "CB", 13, align="r")
    y += 22
    p.text(left, y, "Card ending 0000", "C", 9)
    p.text(right, y, "Approved", "C", 9, align="r")
    p.block(mid, y + 30, "Breakfast served all day\nThank you, come again!", "C", 9, 12, align="c")
    p.save()
    return p


def hardware_ca():
    """Shop receipt, 80 mm: Helvetica, vendor at the left, '3 @ 6.49' lines under the item."""
    p = MU("u17d_hardware_receipt_ca", (226.8, 404))
    left, right = 13, 213.8
    p.text(left, 34, p.true("VENDOR_NAME", "Tamarack Tools & Paint Supply"), "HB", 11.5)
    y = p.block(left, 48, p.true("VENDOR_ADDRESS", "1175 Lakeshore Rd W\nPine Narrows ON P0X 0X0"), size=8.5, lead=11)
    p.text(left, y, "Ph. " + p.true("VENDOR_PHONE", "705-555-0118"), size=8.5)
    p.text(left, y + 11, "HST # 00000 0417 RT0001", size=8.5)
    y += 30
    p.line(left, y - 9, right, y - 9, 1)
    for label, key, value in [("Receipt no.", "INVOICE_RECEIPT_ID", "0093-22817"), ("Date", "INVOICE_RECEIPT_DATE", "2026-11-14"),
                              ("Time", None, "16:22"), ("Till / Clerk", None, "02 / Anouk")]:
        p.text(left, y + 4, label, size=8.5)
        p.text(82, y + 4, p.true(key, value) if key else value, size=8.5)
        y += 11.5
    p.line(left, y, right, y, 1)
    y += 15
    total = 0
    for name, qty, unit in [("DECK SCREWS #8 X 2-1/2 IN\nGREEN, BOX OF 100", 3, 14.49), ("EXT. SEMI-GLOSS PAINT 3.7 L\nTINTED: HARBOUR MIST", 2, 58.99),
                            ("ANGLED SASH BRUSH 2.5 IN", 1, 11.29), ("PAINTERS TAPE 36 MM", 4, 6.79)]:
        total += qty * unit
        p.item(name, str(qty), en(unit), en(qty * unit))
        y = p.block(left, y, name, size=8.5, lead=10.5)
        p.text(left + 12, y, f"{qty} @ {en(unit)}", size=8.5)
        p.text(right, y, en(qty * unit), size=8.5, align="r")
        y += 14
    p.line(left, y - 6, right, y - 6, 0.5)
    y += 8
    hst = round(total * 0.13, 2)
    for label, key, value in [("SUBTOTAL", "SUBTOTAL", total), ("HST 13%", "TAX", hst)]:
        p.text(left, y, label, size=9)
        p.text(right, y, p.true(key, en(value)), size=9, align="r")
        y += 12
    y += 5
    p.text(left, y, "TOTAL CAD", "HB", 12)
    p.text(right, y, p.true("TOTAL", "$" + en(total + hst)), "HB", 12, align="r")
    y += 16
    p.text(left, y, "Debit", size=9)
    p.text(right, y, en(total + hst), size=9, align="r")
    y += 26
    p.block(left, y, "Returns within 30 days with this receipt.\nTinted paint cannot be returned.\n10 items sold", size=8, lead=10.5)
    p.save()
    return p


def cleaner_ie():
    """Shop ticket, 58 mm: the ticket number on top, the shop in the footer; euro."""
    p = RL("u17d_dry_cleaner_receipt_ie", (164.4, 372))
    left, right, mid = 10, 154.4, 82.2
    p.text(mid, 26, "TICKET", "HB", 9, align="c")
    p.text(mid, 50, p.true("INVOICE_RECEIPT_ID", "A 2093"), "HB", 23, align="c")
    p.line(left, 60, right, 60, 0.6)
    y = 74
    for label, key, value in [("Customer", "RECEIVER_NAME", "Orla Brannock"), ("Date", "INVOICE_RECEIPT_DATE", "05 Dec 2026"),
                              ("Ready", None, "Wed 09 Dec, 4 pm")]:
        p.text(left, y, label, "T", 9)
        p.text(56, y, p.true(key, value) if key else value, "TB", 9)
        y += 12
    y += 6
    for x, s, a in [(left, "Garment", "l"), (112, "No.", "r"), (right, "Price", "r")]:
        p.text(x, y, s, "TI", 9, align=a)
    p.line(left, y + 4, right, y + 4, 0.6)
    y += 16
    total = 0
    for name, qty, unit in [("Suit, two piece", 1, 16.50), ("Shirt, washed\nand pressed", 5, 3.20), ("Wool overcoat", 1, 18.00),
                            ("Curtains, lined,\nper pair", 2, 27.50)]:
        total += qty * unit
        p.item(name, str(qty), None, en(qty * unit))
        p.text(112, y, str(qty), "T", 9.5, align="r")
        p.text(right, y, en(qty * unit), "T", 9.5, align="r")
        y = p.block(left, y, name, "T", 9.5, 11) + 3
    p.line(left, y - 7, right, y - 7, 0.6)
    y += 8
    p.text(left, y, "Total", "TB", 13)
    p.text(right, y, p.true("TOTAL", "€" + en(total)), "TB", 13, align="r")
    y += 13
    p.text(left, y, "Includes VAT 13.5%", "T", 8.5)
    p.text(right, y, p.true("TAX", "€" + en(round(total * 13.5 / 113.5, 2))), "T", 8.5, align="r")
    y += 20
    p.text(mid, y, "PAID", "HB", 11, align="c")
    p.block(mid, y + 15, "Please bring this ticket with you.\nGoods not collected within 60 days\nmay be given to charity.", "TI", 7.5, 9, align="c")
    p.line(left, 316, right, 316, 1.4)
    p.text(mid, 330, p.true("VENDOR_NAME", "Swanbridge Dry Cleaners"), "HB", 9.5, align="c")
    p.block(mid, 341, p.true("VENDOR_ADDRESS", "3 Weir Street, Ballycorrin"), "H", 8, align="c")
    p.text(mid, 352, p.true("VENDOR_PHONE", "(020) 915 0162"), "H", 8, align="c")
    p.save()
    return p


def printer_ch():
    """Vendor at the left, party billed at the right; Times; price before quantity; Swiss number format."""
    p = MU("u17d_print_shop_invoice_ch", A4)
    ink, band = (0.25, 0.1, 0.35), (0.88, 0.85, 0.92)
    p.text(62, 66, p.true("VENDOR_NAME", "Druckerei Föhnblick AG"), "TB", 17, ink)
    p.block(62, 82, p.true("VENDOR_ADDRESS", "Gerbergasse 5\n8999 Oberwilen"), "T", 10, 12.5)
    p.text(62, 107, "T " + p.true("VENDOR_PHONE", "+41 99 555 01 28"), "T", 10)
    p.text(62, 119.5, "CHE-000.000.417 MWST", "T", 10)
    p.text(360, 158, p.true("RECEIVER_NAME", "Verein Seefest Oberwilen"), "T", 11)
    p.block(360, 172, p.true("RECEIVER_ADDRESS", "c/o Annelies Zurbuchen\nRebhaldenstrasse 21\n8999 Oberwilen"), "T", 11, 14)
    p.text(62, 252, "Invoice " + p.true("INVOICE_RECEIPT_ID", "26-1184"), "TB", 16, ink)
    p.text(62, 270, "Oberwilen, " + p.true("INVOICE_RECEIPT_DATE", "3 November 2026"), "T", 10.5)
    p.block(62, 296, "Dear Mrs Zurbuchen\nThank you for your order. We have delivered the following printed matter:", "T", 10.5, 16)
    y = 330
    p.rect(62, y, 538, y + 20, fill=band)
    cols = [(68, "l"), (112, "l"), (384, "r"), (442, "r"), (532, "r")]
    for (x, a), s in zip(cols, ["Art.", "Description", "Price CHF", "Copies", "Total CHF"]):
        p.text(x, y + 14, s, "TB", 10, ink, a)
    y += 35
    total = 0
    for art, name, unit, qty in [
            ("110", "Festival programme, A5, 24 pages,\nsaddle stitched, recycled paper 100 g", 1.46, 1200),
            ("204", "Poster A2, four colours, 135 g", 2.85, 180),
            ("231", "Drink vouchers, numbered and perforated,\n5 colours of paper", 0.09, 4000),
            ("318", "Banner 300 x 80 cm with eyelets", 118.00, 3),
            ("900", "Layout corrections", 95.00, 1)]:
        amount = round(unit * qty, 2)
        total += amount
        row = [name, swiss(qty)[:-3], swiss(unit), swiss(amount)]
        p.item(*row)
        p.text(68, y, art, "T", 10.5)
        p.block(112, y, name, "T", 10.5, 13)
        for (x, a), s in zip(cols[2:], [row[2], row[1], row[3]]):
            p.text(x, y, s, "T", 10.5, align=a)
        y += 13 * (name.count("\n") + 1) + 9
    p.line(62, y - 10, 538, y - 10, 0.8, ink)
    y += 7
    vat = round(total * 0.081, 2)
    for label, key, value in [("Subtotal", "SUBTOTAL", total), ("VAT 8.1%", "TAX", vat)]:
        p.text(112, y, label, "T", 10.5)
        p.text(532, y, p.true(key, swiss(value)), "T", 10.5, align="r")
        y += 16
    p.rect(62, y - 8, 538, y + 13, fill=band)
    p.text(112, y + 6, "Total in Swiss francs", "TB", 11.5, ink)
    p.text(532, y + 6, p.true("TOTAL", swiss(total + vat)), "TB", 11.5, ink, "r")
    y += 44
    p.text(62, y, "Payment", "TB", 10.5)
    p.text(132, y, p.true("PAYMENT_TERMS", "20 days net"), "T", 10.5)
    p.text(62, y + 16, "Account", "TB", 10.5)
    p.text(132, y + 16, "CH00 0000 0000 0000 0417 0, Bank Oberwilen", "T", 10.5)
    p.block(62, y + 54, "With kind regards\nDruckerei Föhnblick AG", "T", 10.5, 15)
    p.text(62, y + 108, "Luzia Amstad, order office", "TI", 10.5)
    p.save()
    return p


def hotel_in():
    """Name at the left and address at the right of a letterhead; ruled form of label cells; date column first; rupees."""
    p = RL("u17d_hotel_bill_in", A4)
    teal = (0.0, 0.33, 0.38)
    p.text(40, 66, p.true("VENDOR_NAME", "Neelkamal Residency"), "TB", 22, teal)
    p.text(40, 82, "Lakeside rooms and banquet hall", "TI", 10.5, GREY)
    y = p.block(555, 52, p.true("VENDOR_ADDRESS", "14 Boat Club Road\nSundarpur 999014, Rajasthan"), "T", 10, 12.5, align="r")
    p.text(555, y, "Phone: " + p.true("VENDOR_PHONE", "+91 00000 55014"), "T", 10, align="r")
    p.text(555, y + 12.5, "GSTIN: 00AAAAA0000A0Z0", "T", 10, align="r")
    p.rect(40, 106, 555, 128, fill=teal)
    p.text(297.6, 121.5, "GUEST BILL", "TB", 13, WHITE, "c")
    guest = p.true("RECEIVER_NAME", "Mr. Rohan Vaidyanath")
    address = p.true("RECEIVER_ADDRESS", "Plot 77, Teakwood Enclave\nKaveripet 999632")
    cells = [["Guest Name", guest, "Bill No.", p.true("INVOICE_RECEIPT_ID", "NR/26-27/3158")],
             ["Address", address, "Bill Date", p.true("INVOICE_RECEIPT_DATE", "18-Nov-2026")],
             ["Room No.", "207, Lake View", "Arrival", "15-Nov-2026"],
             ["Persons", "2", "Departure", "18-Nov-2026"]]
    y = p.table(40, 128, cells, [75, 210, 80, 150], [
        ("FONT", (0, 0), (-1, -1), "Times-Roman", 10.5, 13), ("FONT", (0, 0), (0, -1), "Times-Bold", 10, 13),
        ("FONT", (2, 0), (2, -1), "Times-Bold", 10, 13), ("GRID", (0, 0), (-1, -1), 0.5, Color(*teal)), ("VALIGN", (0, 0), (-1, -1), "TOP")])
    rows, total = [["Date", "Particulars", "Qty", "Rate (Rs.)", "Amount (Rs.)"]], 0
    for date, name, qty, unit in [
            ("15-Nov-2026", "Deluxe double room, lake view,\nbreakfast included (3 nights)", 3, 6800),
            ("15-Nov-2026", "Airport pick-up, sedan", 1, 1450),
            ("16-Nov-2026", "Dinner, Kamal restaurant,\nroom 207, slip 1882", 1, 2365),
            ("17-Nov-2026", "Banquet hall, half day,\nwith tea service for 40 guests", 1, 84500),
            ("17-Nov-2026", "Laundry", 6, 90)]:
        total += qty * unit
        row = [name, str(qty), indian(unit), indian(qty * unit)]
        p.item(*row)
        rows.append([date] + row)
    y = p.table(40, y + 16, rows, [78, 222, 40, 80, 95], [
        ("FONT", (0, 0), (-1, -1), "Times-Roman", 10.5, 13), ("FONT", (0, 0), (-1, 0), "Times-Bold", 10.5, 13),
        ("BOX", (0, 0), (-1, -1), 0.8, Color(*teal)), ("LINEBELOW", (0, 0), (-1, 0), 0.8, Color(*teal)),
        ("LINEBEFORE", (1, 0), (-1, -1), 0.5, Color(*teal)), ("ALIGN", (2, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 6)])
    half = round(total * 0.09, 2)
    bill = total + 2 * half
    y += 19
    for label, key, value, font in [
            ("Sub Total", "SUBTOTAL", total, "T"), ("CGST 9%", None, half, "T"), ("SGST 9%", None, half, "T"), ("Total GST", "TAX", 2 * half, "T"),
            ("Bill Total", "TOTAL", bill, "TB"), ("Less: Advance Received", None, 50000, "T"), ("Net Payable", "AMOUNT_DUE", bill - 50000, "TB")]:
        p.text(454, y, label, font, 11, align="r")
        shown = indian(value)
        p.text(549, y, p.true(key, shown) if key else shown, font, 11, align="r")
        y += 16.5
    p.line(340, y - 9, 555, y - 9, 1.2, teal)
    p.text(40, y + 14, "Check-out time is 11 a.m. All disputes are subject to local jurisdiction.", "TI", 10)
    for x, s in [(40, "Guest signature"), (405, "For Neelkamal Residency")]:
        p.line(x, 756, x + 150, 756, 0.6)
        p.text(x, 769, s, "T", 10)
    p.save()
    return p


def translation_jp():
    """Freelance bill: party billed at the top, vendor at the lower right; wide unruled lines; yen without decimals."""
    p = MU("u17d_translation_invoice_jp", LETTER)
    blue = (0.05, 0.3, 0.6)
    p.text(64, 80, "Invoice for translation work", "H", 20, blue)
    p.line(64, 92, 548, 92, 0.8, blue)
    p.text(64, 122, "Billed to", "HI", 9, GREY)
    p.text(64, 137, p.true("RECEIVER_NAME", "Kestrel Marine Instruments Inc."), "HB", 10.5)
    p.block(64, 151, p.true("RECEIVER_ADDRESS", "500 Breakwater Avenue, Suite 210\nPort Sorrel, WA 98999\nUSA"), "H", 10, 13)
    for i, (label, key, value) in enumerate([("Number", "INVOICE_RECEIPT_ID", "2026-047"), ("Issued", "INVOICE_RECEIPT_DATE", "2026/11/05"),
                                             ("Pay by", "DUE_DATE", "2026/12/05"), ("Purchase order", "PO_NUMBER", "KMI-90233")]):
        p.text(436, 137 + i * 15, label, "H", 9.5, GREY, "r")
        p.text(448, 137 + i * 15, p.true(key, value), "H", 10)
    y = 232
    for x, s, a in [(64, "WORK", "l"), (376, "CHARACTERS", "r"), (450, "RATE", "r"), (548, "AMOUNT", "r")]:
        p.text(x, y, s, "HB", 8, blue, a)
    y += 22
    total = 0
    for name, qty, rate in [
            ("Echo sounder user manual, chapters 1 to 6,\nJapanese to English", 18400, 14),
            ("Safety data sheet, sealing compound", 5250, 16),
            ("Press release on the autumn range,\nEnglish to Japanese, same-day service", 1900, 22),
            ("Second reading by a marine engineer", 25550, 3)]:
        total += qty * rate
        row = [name, en(qty, 0), f"¥{rate}", "¥" + en(qty * rate, 0)]
        p.item(*row)
        p.block(64, y, name, "H", 10, 13)
        for x, s in zip((376, 450, 548), row[1:]):
            p.text(x, y, s, "H", 10, align="r")
        y += 13 * (name.count("\n") + 1) + 13
    p.line(300, y - 8, 548, y - 8, 0.8, blue)
    y += 10
    tax = round(total * 0.1)
    for label, key, value, font in [("Sum", "SUBTOTAL", total, "H"), ("Consumption tax 10%", "TAX", tax, "H"), ("Total", "TOTAL", total + tax, "HB")]:
        p.text(300, y, label, font, 10.5)
        p.text(548, y, p.true(key, "¥" + en(value, 0)), font, 10.5, align="r")
        y += 18
    y += 26
    p.text(64, y, "Please send the payment in Japanese yen and bear all bank charges.", "H", 9.5)
    p.text(64, y + 14, "Bank  Minato Example Bank, branch 000, account 0000417", "H", 9.5)
    p.text(360, 640, "Issued by", "HI", 9, GREY)
    p.text(360, 656, p.true("VENDOR_NAME", "Haruka Mizuhara Translations"), "HB", 11)
    p.block(360, 671, p.true("VENDOR_ADDRESS", "2-9-41 Aokawa, Minamizaki-shi\nChiba 299-9999, Japan"), "H", 10, 13)
    p.text(360, 697, p.true("VENDOR_PHONE", "+81 99-5550-0183"), "H", 10)
    p.text(360, 710, "Registration T0000000000417", "H", 10)
    p.save()
    return p


def licence_az():
    """Arizona driver licence data on a plain sheet: numbered labels, grey box for the photo, the word SPECIMEN."""
    p = RL("u17d_specimen_driver_license_az", (504, 330), "id")
    t = p.true
    p.rect(10, 10, 494, 320, stroke=GREY, width=1)
    p.text(28, 46, t("STATE_NAME", "ARIZONA"), "HB", 22)
    p.text(476, 44, "DRIVER LICENSE", "HB", 15, align="r")
    p.line(28, 56, 476, 56, 0.8, GREY)
    p.rect(28, 70, 142, 212, fill=(0.75, 0.75, 0.75))

    def field(x, y, label, value, size=11.5, font="HB"):
        p.text(x, y, label, "H", 7.5, GREY)
        p.text(x + p.c.stringWidth(label, "Helvetica", 7.5) + 4, y, value, font, size)

    field(160, 82, "4d DLN", t("DOCUMENT_NUMBER", "D00417238"), 13)
    field(360, 82, "9 CLASS", t("CLASS", "D"), 13)
    field(160, 103, "4b EXP", t("EXPIRATION_DATE", "03/14/2056"))
    field(360, 103, "9a END", t("ENDORSEMENTS", "NONE"))
    field(160, 121, "4a ISS", t("DATE_OF_ISSUE", "06/02/2025"))
    field(360, 121, "12 REST", t("RESTRICTIONS", "B"))
    field(160, 145, "1", t("LAST_NAME", "SANDOVERRE"), 13)
    field(160, 161, "2", t("FIRST_NAME", "MARISOL") + " " + t("MIDDLE_NAME", "ITZEL"), 13)
    field(160, 179, "8", t("ADDRESS", "4182 W OCOTILLO WASH DR"), 10.5, "H")
    p.text(168.2, 192, f'{t("CITY_IN_ADDRESS", "COPPER MESA")}, {t("STATE_IN_ADDRESS", "AZ")} {t("ZIP_CODE_IN_ADDRESS", "85999")}', "H", 10.5)
    field(160, 212, "3 DOB", t("DATE_OF_BIRTH", "03/14/1991"), 13)
    for x, label, value in [(28, "15 SEX", "F"), (100, "16 HGT", "5'-06\""), (190, "17 WGT", "142 lb"), (290, "18 EYES", "BRO"), (384, "19 HAIR", "BLK")]:
        field(x, 236, label, value, 10.5, "H")
    p.text(252, 298, "SPECIMEN", "HB", 50, (0.7, 0.1, 0.1), "c")
    p.save()
    return p


def id_mn():
    """Minnesota identification card data on a plain sheet: worded labels above the values, photo box at the right."""
    p = MU("u17d_specimen_identification_card_mn", (468, 342), "id")
    t = p.true
    p.rect(0, 0, 468, 44, fill=(0.88, 0.88, 0.88))
    p.text(22, 30, t("STATE_NAME", "Minnesota"), "TB", 22)
    p.text(446, 29, "IDENTIFICATION CARD", "HB", 13, align="r")
    p.text(234, 90, "SPECIMEN", "HB", 44, (0.15, 0.3, 0.6), "c")
    p.rect(340, 108, 446, 240, fill=(0.72, 0.72, 0.72))

    def field(x, y, label, value, size=11.5):
        p.text(x, y, label, "H", 7.5, GREY)
        p.block(x, y + 13, value, "H", size, 13.5)

    field(22, 116, "ID Number", t("DOCUMENT_NUMBER", "Q000-417-226-908"), 13)
    field(22, 148, "Last Name", t("LAST_NAME", "HALVERGAARD") + " " + t("SUFFIX", "JR"))
    field(22, 178, "First and Middle Names", t("FIRST_NAME", "EINAR") + " " + t("MIDDLE_NAME", "THADDEUS"))
    field(22, 208, "Address", t("ADDRESS", "2706 CATTAIL SLOUGH RD NE") + "\n" +
          f'{t("CITY_IN_ADDRESS", "ELKHOLM")}, {t("STATE_IN_ADDRESS", "MN")} {t("ZIP_CODE_IN_ADDRESS", "56999")}')
    field(200, 116, "Date of Birth", t("DATE_OF_BIRTH", "08/27/1968"), 13)
    field(22, 256, "Issued", t("DATE_OF_ISSUE", "09/15/2025"))
    field(120, 256, "Expires", t("EXPIRATION_DATE", "08/27/2029"))
    for x, label, value in [(22, "Sex", "M"), (80, "Height", "6'-01\""), (150, "Weight", "205 lb"), (220, "Eyes", "BLU")]:
        field(x, 288, label, value, 10.5)
    p.text(22, 328, "This paper is an invented sample and is not valid for identification.", "HI", 8, GREY)
    p.save()
    return p


def check(p):
    """Every true value must be on the one page, no text may leave the page or lie on other text."""
    doc, problems = pymupdf.open(p.path), []
    if len(doc) != 1:
        problems.append(f"{len(doc)} pages")
    page = doc[0]
    text = " ".join(page.get_text().split())
    values = list(p.truth.get("summary", p.truth.get("fields")).values()) + [v for i in p.truth.get("items", []) for v in i.values()]
    for value in values:
        for part in value.split("\n"):
            if not re.search(r"(?<!\w)" + re.escape(part) + r"(?!\w)", text):
                problems.append(f"not printed: {part!r}")
    spans = [(pymupdf.Rect(s["bbox"]), s["text"]) for b in page.get_text("dict")["blocks"] for ln in b.get("lines", []) for s in ln["spans"] if s["text"].strip()]
    for i, (box, s) in enumerate(spans):
        if box.x0 < 6 or box.x1 > page.rect.x1 - 6 or box.y0 < 0 or box.y1 > page.rect.y1:
            problems.append(f"off the page: {s!r}")
        for other, o in spans[i + 1:]:
            both = box & other
            if not both.is_empty and both.width > 1 and both.height > 0.35 * min(box.height, other.height):
                problems.append(f"overlap: {s!r} and {o!r}")
    return problems


def main():
    PDF.mkdir(parents=True, exist_ok=True)
    TRUTH.mkdir(parents=True, exist_ok=True)
    bad = 0
    for make in (plumbing_gb, vet_us, freight_de, electricity_au, diner_us, hardware_ca, cleaner_ie, printer_ch, hotel_in,
                 translation_jp, licence_az, id_mn):
        p = make()
        (TRUTH / f"{p.name}.json").write_text(json.dumps(p.truth, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        problems = check(p)
        bad += len(problems)
        print(p.name, "ok" if not problems else problems)
    raise SystemExit(bool(bad))


if __name__ == "__main__":
    main()
