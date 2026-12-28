"""Writes 8 invented one-page papers (6 invoices/receipts, 2 specimen identity papers) and their truth.

A line break inside a truth value ("\n") is a line break on the paper. Every person, company and number is invented.
"""
import os
import json
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1] / "papers"
FONTS = os.environ.get("FONTS", "fonts") + "/"  # folder with the TrueType files named below
for name, file in {"Georgia": "Georgia.ttf", "Georgia-B": "Georgia Bold.ttf", "Verdana": "Verdana.ttf",
                   "Verdana-B": "Verdana Bold.ttf", "Treb": "Trebuchet MS.ttf", "Treb-B": "Trebuchet MS Bold.ttf"}.items():
    pdfmetrics.registerFont(TTFont(name, FONTS + file))


def D(x):
    return Decimal(str(x))


def cents(x):
    return D(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


def m(x, sign=""):
    return f"{sign}{cents(x):,.2f}"


class Paper:
    """A page with y measured from the top."""

    def __init__(self, name, size, title):
        self.name, (self.w, self.h) = name, size
        self.c = Canvas(str(ROOT / "pdf" / f"{name}.pdf"), pagesize=size, invariant=1)
        self.c.setTitle(title)

    def t(self, x, y, text, font="Helvetica", size=10, color=black, align="l", lead=1.3):
        """Prints text (its line breaks too) and gives it back, so the truth is what was printed."""
        self.c.setFont(font, size)
        self.c.setFillColor(color)
        draw = {"l": self.c.drawString, "r": self.c.drawRightString, "c": self.c.drawCentredString}[align]
        for i, line in enumerate(text.split("\n")):
            draw(x, self.h - y - i * size * lead, line)
        return text

    def line(self, x1, y1, x2, y2, width=0.6, color=black, dash=None):
        self.c.setStrokeColor(color)
        self.c.setLineWidth(width)
        self.c.setDash(*(dash or ([],)))
        self.c.line(x1, self.h - y1, x2, self.h - y2)
        self.c.setDash([])

    def box(self, x, y, w, h, fill=None, stroke=None, width=0.6):
        if fill:
            self.c.setFillColor(fill)
        if stroke:
            self.c.setStrokeColor(stroke)
            self.c.setLineWidth(width)
        self.c.rect(x, self.h - y - h, w, h, fill=int(bool(fill)), stroke=int(bool(stroke)))

    def save(self, truth):
        self.c.showPage()
        self.c.save()
        (ROOT / "truth" / f"{self.name}.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False) + "\n")


def item(name, qty=None, unit=None, price=None):
    row = {"ITEM": name, "QUANTITY": qty, "UNIT_PRICE": unit, "PRICE": price}
    return {k: v for k, v in row.items() if v is not None}


def plumber():
    p = Paper("u16d_plumber_invoice", letter, "Invoice 20418")
    navy, pale = HexColor("#17406D"), HexColor("#E4ECF5")
    s, items = {}, []
    p.box(0, 0, p.w, 84, fill=navy)
    s["VENDOR_NAME"] = p.t(48, 40, "Tamarack Plumbing & Drain", "Helvetica-Bold", 20, white)
    p.t(48, 60, "Licensed, bonded and insured  -  Lic. PL-00417", size=9, color=white)
    p.t(564, 45, "INVOICE", "Helvetica-Bold", 22, white, "r")
    s["VENDOR_ADDRESS"] = p.t(48, 108, "2217 Quarry Bend Road\nDuluth, MN 55807", size=9.5)
    p.t(48, 134, "Phone:", size=9.5)
    s["VENDOR_PHONE"] = p.t(82, 134, "(218) 555-0143", size=9.5)
    p.t(48, 147, "office@tamarackplumbing.example", size=9.5)
    for y, label, key, value in ((108, "Invoice No.", "INVOICE_RECEIPT_ID", "20418"),
                                 (124, "Invoice Date", "INVOICE_RECEIPT_DATE", "10/06/2026"),
                                 (140, "Due Date", "DUE_DATE", "11/05/2026"),
                                 (156, "Terms", "PAYMENT_TERMS", "Net 30")):
        p.t(390, y, label, "Helvetica-Bold", 9.5)
        s[key] = p.t(564, y, value, size=9.5, align="r")
    p.box(48, 180, 250, 18, fill=pale)
    p.t(54, 193, "BILL TO", "Helvetica-Bold", 9.5, navy)
    s["RECEIVER_NAME"] = p.t(54, 213, "Marguerite Oyelaran", size=10)
    s["RECEIVER_ADDRESS"] = p.t(54, 226, "918 Larkspur Hill Lane\nHermantown, MN 55811", size=10)
    p.box(314, 180, 250, 18, fill=pale)
    p.t(320, 193, "WORK DONE", "Helvetica-Bold", 9.5, navy)
    p.t(320, 213, "Leak under kitchen sink and failed water heater.\nTechnician: R. Halvorsen\nCompleted October 5, 2026", size=10)

    xs = [48, 338, 398, 480, 564]
    y = 274
    p.box(48, y, 516, 20, fill=navy)
    p.t(54, y + 14, "Description", "Helvetica-Bold", 9.5, white)
    for x, head in zip(xs[2:], ("Qty", "Rate", "Amount")):
        p.t(x - 6, y + 14, head, "Helvetica-Bold", 9.5, white, "r")
    top, y, total, taxable = y, y + 20, D(0), D(0)
    for name, qty, rate, taxed in (
            ("Service call and diagnosis", "1", 95, False),
            ("Labor, licensed plumber (hours)", "4.5", 118, False),
            ("50 gal. gas water heater, 6-year\ntank warranty", "1", 864, True),
            ("Expansion tank, 2 gal.", "1", 58.75, True),
            ("Kitchen P-trap kit, 1-1/2 in.", "2", 17.4, True),
            ("Haul away old water heater", "1", 45, False)):
        h = 20 + 12.35 * name.count("\n")
        amount = cents(D(qty) * D(rate))
        total, taxable = total + amount, taxable + (amount if taxed else 0)
        items.append(item(p.t(54, y + 14, name, size=9.5), p.t(xs[2] - 6, y + 14, qty, size=9.5, align="r"),
                          p.t(xs[3] - 6, y + 14, m(rate), size=9.5, align="r"),
                          p.t(xs[4] - 6, y + 14, m(amount), size=9.5, align="r")))
        y += h
        p.line(48, y, 564, y, color=HexColor("#8FA3B8"))
    for x in xs:
        p.line(x, top, x, y, color=HexColor("#8FA3B8"))
    tax = cents(taxable * D("0.08875"))
    deposit = D(300)
    y += 22
    for label, key, value, bold in (("Subtotal", "SUBTOTAL", m(total, "$"), 0),
                                    ("Sales tax 8.875% (materials)", "TAX", m(tax, "$"), 0),
                                    ("Total", "TOTAL", m(total + tax, "$"), 1),
                                    ("Deposit received 10/02/2026", None, m(deposit, "-$"), 0)):
        font = "Helvetica-Bold" if bold else "Helvetica"
        p.t(338, y, label, font, 10)
        printed = p.t(558, y, value, font, 10, align="r")
        if key:
            s[key] = printed
        y += 17
    p.box(332, y - 8, 232, 24, fill=pale, stroke=navy)
    p.t(338, y + 8, "Balance Due", "Helvetica-Bold", 11, navy)
    s["AMOUNT_DUE"] = p.t(558, y + 8, m(total + tax - deposit, "$"), "Helvetica-Bold", 11, navy, "r")
    p.t(48, 640, "Workmanship is guaranteed for one year from the completion date. Parts carry the maker's warranty.\n"
                 "Please make checks payable to the company and write the invoice number on the check.", size=9)
    p.line(48, 700, 564, 700, color=navy)
    p.t(306, 716, "Thank you for your business!", "Helvetica-Oblique", 10, navy, "c")
    p.save({"kind": "expense", "summary": s, "items": items})


def wholesale():
    p = Paper("u16d_wholesale_eur_invoice", A4, "Invoice RE-2026-03377")
    grey, green = HexColor("#555555"), HexColor("#2F5D3A")
    s, items = {}, []
    s["VENDOR_NAME"] = p.t(545, 58, "Brennhofer Großhandel GmbH", "Times-Bold", 19, green, "r")
    p.t(545, 74, "Kitchen and catering supplies since 1974", "Times-Italic", 10.5, grey, "r")
    p.line(57, 84, 545, 84, 1.4, green)
    s["VENDOR_ADDRESS"] = p.t(395, 108, "Mühlgasse 48\n70173 Stuttgart\nGermany", "Times-Roman", 10)
    p.t(395, 147, "Tel.", "Times-Roman", 10)
    s["VENDOR_PHONE"] = p.t(415, 147, "+49 711 5550 126", "Times-Roman", 10)
    p.t(395, 160, "orders@brennhofer.example", "Times-Roman", 10)
    s["RECEIVER_NAME"] = p.t(57, 134, "Harbour Lane Catering Ltd & Co. KG", "Times-Roman", 11)
    s["RECEIVER_ADDRESS"] = p.t(57, 148.3, "Speicherweg 9\n20457 Hamburg\nGermany", "Times-Roman", 11)
    p.t(57, 232, "Invoice", "Times-Bold", 17)
    for x, label, key, value in ((57, "Invoice number", "INVOICE_RECEIPT_ID", "RE-2026-03377"),
                                 (167, "Invoice date", "INVOICE_RECEIPT_DATE", "14.10.2026"),
                                 (257, "Customer no.", None, "K-20815"),
                                 (347, "Your order no.", "PO_NUMBER", "HLC-7702"),
                                 (447, "Due date", "DUE_DATE", "13.11.2026")):
        p.t(x, 256, label, "Times-Roman", 9, grey)
        printed = p.t(x, 270, value, "Times-Bold", 10.5)
        if key:
            s[key] = printed
    p.t(57, 298, "We thank you for your order and invoice the goods delivered on 12.10.2026 as follows:", "Times-Roman", 10.5)

    y = 318
    p.line(57, y, 545, y, 1)
    right = {"qty": 352, "unit": 465, "amount": 545}
    f = "Times-Bold"
    p.t(57, y + 14, "Pos.", f, 10)
    p.t(84, y + 14, "Article no.", f, 10)
    p.t(146, y + 14, "Description", f, 10)
    p.t(right["qty"], y + 14, "Quantity", f, 10, align="r")
    p.t(364, y + 14, "Unit", f, 10)
    p.t(right["unit"], y + 14, "Unit price €", f, 10, align="r")
    p.t(right["amount"], y + 14, "Amount €", f, 10, align="r")
    y += 21
    p.line(57, y, 545, y, 0.6)
    total, f = D(0), "Times-Roman"
    for n, (art, name, qty, unit, price) in enumerate((
            ("40-1180", "Gastronorm tray 1/1, 65 mm", 60, "pcs", 9.85),
            ("40-1192", "Gastronorm lid 1/1", 60, "pcs", 6.4),
            ("52-0034", "Chafing fuel, 200 g tin", 288, "pcs", 1.15),
            ("61-2207", "Dinner plate 27 cm, white", 240, "pcs", 4.32),
            ("61-2215", "Soup bowl 18 cm, white", 180, "pcs", 3.76),
            ("73-0410", "Table linen 130 x 130 cm", 45, "pcs", 11.9),
            ("88-5001", "Dishwasher detergent, 10 kg", 12, "bags", 27.5),
            ("90-0001", "Pallet delivery", 2, "pal.", 48)), 1):
        amount = cents(D(qty) * D(price))
        total += amount
        y += 17
        p.t(57, y, str(n), f, 10)
        p.t(84, y, art, f, 10)
        p.t(364, y, unit, f, 10)
        items.append(item(p.t(146, y, name, f, 10), p.t(right["qty"], y, str(qty), f, 10, align="r"),
                          p.t(right["unit"], y, m(price), f, 10, align="r"),
                          p.t(right["amount"], y, m(amount), f, 10, align="r")))
    y += 9
    p.line(57, y, 545, y, 0.6)
    vat = cents(total * D("0.19"))
    for label, key, value in (("Net amount", "SUBTOTAL", total), ("VAT 19%", "TAX", vat)):
        y += 17
        p.t(364, y, label, f, 10.5)
        s[key] = p.t(545, y, m(value, "€"), f, 10.5, align="r")
    p.line(364, y + 7, 545, y + 7, 0.6)
    y += 22
    p.t(364, y, "Invoice total", "Times-Bold", 12)
    s["TOTAL"] = p.t(545, y, m(total + vat, "€"), "Times-Bold", 12, align="r")
    p.line(364, y + 6, 545, y + 6, 0.6)
    p.line(364, y + 8, 545, y + 8, 0.6)
    y += 42
    p.t(57, y, "Payment terms:", "Times-Bold", 10.5)
    s["PAYMENT_TERMS"] = p.t(132, y, "30 days net", f, 10.5)
    p.t(57, y + 16, "Please quote the invoice number with your transfer. The goods remain our property until paid in full.", f, 10.5)
    p.line(57, 762, 545, 762, 0.5, grey)
    p.t(57, 775, "Managing director: Annelore Brennhofer\nCommercial register: Stuttgart, HRB 000000", f, 8, grey)
    p.t(250, 775, "VAT ID: DE000000000\nTax no.: 00/000/00000", f, 8, grey)
    p.t(410, 775, "Bank: Musterbank Stuttgart\nIBAN: DE00 0000 0000 0000 0000 00", f, 8, grey)
    p.save({"kind": "expense", "summary": s, "items": items})


def designer():
    p = Paper("u16d_designer_invoice", letter, "Invoice")
    rust, soft = HexColor("#B4472A"), HexColor("#6B6660")
    s, items = {}, []
    s["VENDOR_NAME"] = p.t(72, 92, "Isolde Farrant", "Georgia", 27, rust)
    p.t(72, 112, "Graphic design and illustration", "Georgia", 10.5, soft)
    p.t(72, 168, "Invoice", "Georgia-B", 10, rust)
    s["INVOICE_RECEIPT_ID"] = p.t(72, 183, "IF-0092", "Georgia", 10.5)
    p.t(72, 208, "Date", "Georgia-B", 10, rust)
    s["INVOICE_RECEIPT_DATE"] = p.t(72, 223, "September 18, 2026", "Georgia", 10.5)
    p.t(72, 248, "Payment due", "Georgia-B", 10, rust)
    s["DUE_DATE"] = p.t(72, 263, "October 2, 2026", "Georgia", 10.5)
    p.t(240, 168, "For", "Georgia-B", 10, rust)
    s["RECEIVER_NAME"] = p.t(240, 183, "Pebble & Thyme Bakery", "Georgia", 10.5)
    s["RECEIVER_ADDRESS"] = p.t(240, 197.2, "64 Cobbler Street\nAsheville, NC 28801", "Georgia", 10.5, lead=1.35)
    p.t(410, 168, "From", "Georgia-B", 10, rust)
    s["VENDOR_ADDRESS"] = p.t(410, 183, "1305 Wrenfield Avenue\nStudio 3\nKnoxville, TN 37917", "Georgia", 10.5, lead=1.35)
    s["VENDOR_PHONE"] = p.t(410, 230, "865-555-0118", "Georgia", 10.5)
    p.t(410, 244.2, "hello@isoldefarrant.example", "Georgia", 9.5)
    y = 322
    for x, head, a in ((72, "Work", "l"), (384, "Hours", "r"), (456, "Rate", "r"), (540, "Amount", "r")):
        p.t(x, y, head, "Georgia-B", 10, rust, a)
    total = D(0)
    for name, hours, rate in (("Logo redraw and colour variations", "14", 85), ("Menu board layouts, spring and fall", "9.5", 85),
                              ("Paper bag and box artwork", "11", 85), ("Shop window illustration", None, 640),
                              ("Font licence, passed on at cost", None, 49)):
        y += 27
        amount = cents(D(hours or 1) * D(rate))
        total += amount
        items.append(item(p.t(72, y, name, "Georgia", 10.5),
                          p.t(384, y, hours, "Georgia", 10.5, align="r") if hours else None,
                          p.t(456, y, m(rate, "$"), "Georgia", 10.5, align="r") if hours else None,
                          p.t(540, y, m(amount, "$"), "Georgia", 10.5, align="r")))
    y += 48
    p.t(384, y, "Total", "Georgia-B", 14, rust)
    s["TOTAL"] = p.t(540, y, m(total, "$"), "Georgia-B", 14, rust, "r")
    p.t(72, y + 62, "Thank you, it was a joy to work on this. Payment by bank transfer or check is fine;\n"
                    "account details are in the agreement we signed in July. Artwork files are released\n"
                    "once the invoice has been paid.", "Georgia", 10.5, soft, lead=1.5)
    p.t(72, 724, "No sales tax is charged on design services.", "Georgia", 9, soft)
    p.save({"kind": "expense", "summary": s, "items": items})


def hardware():
    p = Paper("u16d_hardware_till_receipt", (80 * mm, 148 * mm), "Receipt")
    f, b, size, L, R, C = "Courier", "Courier-Bold", 9, 14, 80 * mm - 14, 40 * mm
    s, items = {}, []
    s["VENDOR_NAME"] = p.t(C, 28, "GRINDSTONE HARDWARE", b, 14, align="c")
    s["VENDOR_ADDRESS"] = p.t(C, 43, "3340 ORCHARD PIKE\nLANCASTER, PA 17603", f, size, align="c")
    s["VENDOR_PHONE"] = p.t(C, 67, "717-555-0162", f, size, align="c")
    p.t(L, 88, "DATE", f, size)
    s["INVOICE_RECEIPT_DATE"] = p.t(L + 27, 88, "08/22/2026", f, size)
    p.t(R, 88, "TIME 10:47 AM", f, size, align="r")
    p.t(L, 100, "RECEIPT #", f, size)
    s["INVOICE_RECEIPT_ID"] = p.t(L + 54, 100, "004-118263", f, size)
    p.t(R, 100, "REG 4", f, size, align="r")
    p.t(L, 112, "CASHIER: DENNY", f, size)
    p.line(L, 119, R, 119, 0.7, dash=([3, 2],))
    y, total = 121, D(0)
    for name, qty, price in (("CLAW HAMMER 16OZ", 1, 18.99), ("WOOD SCREWS #8 1LB", 3, 9.49), ("PAINTERS TAPE 2IN", 2, 7.29),
                             ("SANDPAPER 120 GRIT", 1, 5.79), ("EXT CORD 25FT", 1, 21.5), ("WALL ANCHORS 50PK", 4, 3.25)):
        y += 13
        amount = cents(D(qty) * D(price))
        total += amount
        row = (p.t(L, y, name, f, size), None, None, p.t(R, y, m(amount), f, size, align="r"))
        if qty > 1:
            y += 11
            q = p.t(L + 16, y, str(qty), f, size)
            p.t(L + 27, y, "@", f, size)
            row = (row[0], q, p.t(L + 38, y, m(price), f, size), row[3])
        items.append(item(*row))
    y += 9
    p.line(L, y, R, y, 0.7, dash=([3, 2],))
    tax = cents(total * D("0.06"))
    y += 15
    p.t(L, y, "SUBTOTAL", f, size)
    s["SUBTOTAL"] = p.t(R, y, m(total), f, size, align="r")
    y += 13
    p.t(L, y, "SALES TAX 6%", f, size)
    s["TAX"] = p.t(R, y, m(tax), f, size, align="r")
    y += 18
    p.t(L, y, "TOTAL", b, 13)
    s["TOTAL"] = p.t(R, y, m(total + tax, "$"), b, 13, align="r")
    y += 18
    p.t(L, y, "CASH", f, size)
    p.t(R, y, m(120), f, size, align="r")
    y += 12
    p.t(L, y, "CHANGE", f, size)
    p.t(R, y, m(120 - total - tax), f, size, align="r")
    y += 10
    p.line(L, y, R, y, 0.7, dash=([3, 2],))
    p.t(C, y + 18, "RETURNS WITHIN 30 DAYS\nWITH THIS RECEIPT", f, size, align="c")
    p.t(C, y + 50, "THANK YOU - COME AGAIN", b, size, align="c")
    p.save({"kind": "expense", "summary": s, "items": items})


def restaurant():
    p = Paper("u16d_restaurant_receipt", (4.25 * 72, 6 * 72), "Guest check")
    f, b, L, R, C = "Verdana", "Verdana-B", 26, 4.25 * 72 - 26, 4.25 * 36
    s, items = {}, []
    s["VENDOR_NAME"] = p.t(C, 40, "The Copper Heron", b, 16, align="c")
    s["VENDOR_ADDRESS"] = p.t(C, 56, "77 Millrace Street, Savannah, GA 31401", f, 8, align="c")
    s["VENDOR_PHONE"] = p.t(C, 68, "(912) 555-0179", f, 8, align="c")
    p.line(L, 80, R, 80, 1)
    p.t(L, 95, "Check:", f, 8.5)
    s["INVOICE_RECEIPT_ID"] = p.t(L + 34, 95, "5526", f, 8.5)
    p.t(R, 95, "Table: 12", f, 8.5, align="r")
    s["INVOICE_RECEIPT_DATE"] = p.t(L, 108, "Nov 14, 2026", f, 8.5)
    p.t(R, 108, "7:52 PM", f, 8.5, align="r")
    p.t(L, 121, "Server: Philippa", f, 8.5)
    p.t(R, 121, "Guests: 3", f, 8.5, align="r")
    p.line(L, 130, R, 130, 1)
    y, total = 131, D(0)
    for name, qty, each in (("Crab cakes", 1, 16.5), ("Iced tea", 3, 3.75), ("Shrimp and grits", 2, 24), ("Roast chicken", 1, 22),
                            ("Collard greens", 1, 7.5), ("Peach cobbler", 2, 9.25)):
        y += 16
        amount = cents(D(qty) * D(each))
        total += amount
        q = p.t(L, y, str(qty), f, 9)
        items.append(item(p.t(L + 22, y, name, f, 9), q, None, p.t(R, y, m(amount), f, 9, align="r")))
    y += 10
    p.line(L, y, R, y, 0.5)
    tax, tip = cents(total * D("0.07")), D(25)
    for label, key, value in (("Subtotal", "SUBTOTAL", total), ("Tax", "TAX", tax), ("Tip", "GRATUITY", tip)):
        y += 16
        p.t(L, y, label, f, 9)
        s[key] = p.t(R, y, m(value), f, 9, align="r")
    y += 9
    p.line(L, y, R, y, 0.5)
    y += 18
    p.t(L, y, "Total", b, 12)
    s["TOTAL"] = p.t(R, y, m(total + tax + tip, "$"), b, 12, align="r")
    p.t(L, y + 24, "Paid by credit card ending 0000\nApproval code: 000000", f, 8)
    p.t(C, y + 66, "Dinner served Tuesday to Sunday from 5 PM", f, 7.5, align="c")
    p.t(C, y + 82, "Thank you for dining with us", b, 8.5, align="c")
    p.save({"kind": "expense", "summary": s, "items": items})


def hotel():
    p = Paper("u16d_hotel_folio", letter, "Guest folio")
    f, b, plum, tint = "Treb", "Treb-B", HexColor("#4A2545"), HexColor("#F3EDF2")
    s, items = {}, []
    s["VENDOR_NAME"] = p.t(306, 62, "Larkhaven Harbor Hotel", b, 22, plum, "c")
    s["VENDOR_ADDRESS"] = p.t(306, 80, "500 Breakwater Drive, Portland, ME 04101", f, 9.5, align="c")
    p.t(300, 93, "Telephone", f, 9.5, align="r")
    s["VENDOR_PHONE"] = p.t(306, 93, "207-555-0135", f, 9.5)
    p.line(50, 106, 562, 106, 1, plum)
    p.t(306, 130, "GUEST FOLIO / INVOICE", b, 13, align="c")
    s["RECEIVER_NAME"] = p.t(50, 160, "Mr. Leopold Vanterpool", f, 10.5)
    s["RECEIVER_ADDRESS"] = p.t(50, 174, "29 Juniper Court\nBurlington, VT 05401", f, 10.5)
    left = (("Room", None, "417"), ("Arrival", None, "12-Aug-2026"), ("Departure", None, "15-Aug-2026"), ("Guests", None, "2"))
    right = (("Folio No.", "INVOICE_RECEIPT_ID", "F-663108"), ("Invoice Date", "INVOICE_RECEIPT_DATE", "15-Aug-2026"),
             ("Confirmation", None, "LH40927"), ("Rate plan", None, "Standard"))
    for x, x2, rows in ((262, 318, left), (412, 488, right)):
        for i, (label, key, value) in enumerate(rows):
            p.t(x, 160 + 15 * i, label, b, 9.5)
            printed = p.t(x2, 160 + 15 * i, value, f, 9.5)
            if key:
                s[key] = printed
    y = 236
    p.box(50, y, 512, 20, fill=plum)
    for x, head, a in ((58, "Date", "l"), (140, "Description", "l"), (400, "Reference", "l"), (554, "Charges", "r")):
        p.t(x, y + 14, head, b, 9.5, white, a)
    y += 20
    total, taxable = D(0), D(0)
    for i, (day, name, ref, amount) in enumerate((
            ("12-Aug-2026", "Room charge, king harbor view", "RM 417", 219), ("12-Aug-2026", "Overnight parking", "PK 2281", 24),
            ("13-Aug-2026", "Room charge, king harbor view", "RM 417", 219), ("13-Aug-2026", "Dinner, Lantern Room", "CK 7719", 86.4),
            ("13-Aug-2026", "Overnight parking", "PK 2304", 24), ("14-Aug-2026", "Room charge, king harbor view", "RM 417", 239),
            ("14-Aug-2026", "Laundry service", "LS 0560", 31.75), ("14-Aug-2026", "Overnight parking", "PK 2337", 24))):
        if i % 2:
            p.box(50, y, 512, 19, fill=tint)
        total += D(amount)
        taxable += D(amount) if name.startswith("Room") else 0
        p.t(58, y + 13, day, f, 9.5)
        p.t(400, y + 13, ref, f, 9.5)
        items.append(item(p.t(140, y + 13, name, f, 9.5), None, None, p.t(554, y + 13, m(amount), f, 9.5, align="r")))
        y += 19
    p.line(50, y, 562, y, 1, plum)
    tax, paid = cents(taxable * D("0.09")), D(400)
    y += 22
    for label, key, value, font in (("Subtotal", "SUBTOTAL", m(total, "$"), f), ("Lodging tax 9%", "TAX", m(tax, "$"), f),
                                    ("Total", "TOTAL", m(total + tax, "$"), b), ("Advance deposit paid", None, m(paid, "-$"), f),
                                    ("Amount Due", "AMOUNT_DUE", m(total + tax - paid, "$"), b)):
        p.t(400, y, label, font, 10.5)
        printed = p.t(554, y, value, font, 10.5, align="r")
        if key:
            s[key] = printed
        y += 18
    p.t(50, 610, "I agree that I am personally liable for this account if the person, company or association named\n"
                 "above fails to pay any part of these charges.", f, 9)
    p.line(50, 668, 300, 668)
    p.t(50, 680, "Guest signature", f, 8.5)
    p.line(50, 722, 562, 722, 0.5, plum)
    p.t(306, 736, "Check-out time is 11:00 AM. We hope to welcome you back soon.", f, 9, plum, "c")
    p.save({"kind": "expense", "summary": s, "items": items})


def identity(name, size, title, draw):
    """draw(paper, put) prints the paper; put(key, ...) prints a value and keeps it for the truth."""
    p, fields = Paper(name, size, title), {}

    def put(key, x, y, text, *a, **k):
        fields[key] = p.t(x, y, text, *a, **k)
        return x + pdfmetrics.stringWidth(text, a[0], a[1])

    draw(p, put)
    p.save({"kind": "id", "fields": fields})


def colorado(p, put):
    f, b, small = "Helvetica", "Helvetica-Bold", HexColor("#444444")
    p.box(10, 10, p.w - 20, p.h - 20, stroke=black, width=1)
    put("STATE_NAME", 24, 40, "COLORADO", b, 20)
    p.t(p.w - 24, 38, "DRIVER LICENSE", b, 13, align="r")
    p.line(24, 50, p.w - 24, 50)
    p.box(24, 64, 104, 132, fill=HexColor("#C4C4C4"))
    p.t(76, 134, "NO PHOTO", f, 9, align="c")

    def lab(x, y, text):
        p.t(x, y, text, f, 7, small)

    lab(144, 72, "DL NO.")
    put("DOCUMENT_NUMBER", 144, 85, "00-417-0093", b, 12)
    lab(290, 72, "CLASS")
    put("CLASS", 290, 85, "R", b, 12)
    lab(144, 100, "LN")
    put("LAST_NAME", 164, 100, "QUILLFEATHER", b, 11)
    lab(144, 115, "FN")
    x = put("FIRST_NAME", 164, 115, "ROSALIND", b, 11)
    put("MIDDLE_NAME", x + 5, 115, "MAEVE", b, 11)
    lab(144, 131, "ADDRESS")
    put("ADDRESS", 144, 143, "4802 THISTLEDOWN CT", f, 10)
    x = put("CITY_IN_ADDRESS", 144, 155, "FORT COLLINS", f, 10)
    p.t(x, 155, ",", f, 10)
    x = put("STATE_IN_ADDRESS", x + 6, 155, "CO", f, 10)
    put("ZIP_CODE_IN_ADDRESS", x + 5, 155, "80521", f, 10)
    for x, label, key, value in ((144, "DOB", "DATE_OF_BIRTH", "03/19/1988"), (232, "ISS", "DATE_OF_ISSUE", "04/02/2024"),
                                 (320, "EXP", "EXPIRATION_DATE", "03/19/2029")):
        lab(x, 172, label)
        put(key, x, 184, value, b, 10.5)
    lab(144, 200, "REST")
    put("RESTRICTIONS", 144, 212, "B", f, 10)
    lab(232, 200, "END")
    put("ENDORSEMENTS", 232, 212, "NONE", f, 10)
    for x, label, value in ((290, "SEX", "F"), (320, "HGT", "5'-06\""), (366, "EYES", "GRN")):
        lab(x, 200, label)
        p.t(x, 212, value, f, 10)
    p.t(p.w / 2, 262, "SPECIMEN", b, 40, HexColor("#B00020"), "c")
    p.t(p.w / 2, 277, "Invented person. Test paper only, not an identity document.", f, 7.5, small, "c")


def michigan(p, put):
    f, b, blue = "Verdana", "Verdana-B", HexColor("#1F4E79")
    p.box(0, 0, p.w, 46, fill=HexColor("#DCE6EF"))
    put("STATE_NAME", 30, 30, "Michigan", b, 18, blue)
    p.t(p.w - 30, 29, "IDENTIFICATION CARD", b, 11, blue, "r")
    p.t(p.w / 2, 92, "SPECIMEN", b, 40, HexColor("#8A8A8A"), "c")
    p.box(p.w - 140, 116, 110, 138, fill=HexColor("#CFCFCF"))
    p.t(p.w - 85, 189, "photo area", f, 9, align="c")

    def lab(x, y, text):
        p.t(x, y, text, f, 7.5, blue)

    lab(30, 124, "ID No.")
    put("DOCUMENT_NUMBER", 76, 124, "V 000 217 004 386", b, 11)
    for x, label, key, value in ((30, "Birth Date", "DATE_OF_BIRTH", "07-28-1961"), (125, "Issue Date", "DATE_OF_ISSUE", "08-03-2023"),
                                 (220, "Expires", "EXPIRATION_DATE", "07-28-2027")):
        lab(x, 144, label)
        put(key, x, 157, value, f, 10)
    lab(30, 177, "Name")
    x = put("FIRST_NAME", 30, 191, "THADDEUS", f, 10.5)
    put("MIDDLE_NAME", x + 5, 191, "ORRIN", f, 10.5)
    x = put("LAST_NAME", 30, 205, "WINDLESTRAW", f, 10.5)
    put("SUFFIX", x + 5, 205, "JR", f, 10.5)
    lab(30, 224, "Address")
    put("ADDRESS", 30, 238, "1176 SANDERLING PARKWAY APT 5", f, 10)
    x = put("CITY_IN_ADDRESS", 30, 251, "KALAMAZOO", f, 10)
    p.t(x, 251, ",", f, 10)
    x = put("STATE_IN_ADDRESS", x + 7, 251, "MI", f, 10)
    put("ZIP_CODE_IN_ADDRESS", x + 5, 251, "49007", f, 10)
    for x, label, value in ((30, "Sex", "M"), (75, "Hgt", "511"), (125, "Eyes", "BRO")):
        lab(x, 271, label)
        p.t(x, 284, value, f, 10)
    p.line(30, 298, p.w - 30, 298, 0.5, blue)
    p.t(p.w / 2, 312, "Invented person. Test paper only, not an identity document.", f, 7, align="c")


if __name__ == "__main__":
    for folder in ("pdf", "truth"):
        (ROOT / folder).mkdir(parents=True, exist_ok=True)
    for make in (plumber, wholesale, designer, hardware, restaurant, hotel):
        make()
    identity("u16d_colorado_driver_license", (6 * 72, 4.05 * 72), "Specimen", colorado)
    identity("u16d_michigan_id_card", (6.5 * 72, 4.55 * 72), "Specimen", michigan)
