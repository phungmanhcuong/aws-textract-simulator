"""Twelve unseen one-page papers (ten expense papers, two identity papers), drawn with ReportLab.

Every truth value is recorded by the same call that prints it. After writing, each PDF is read
with pymupdf and every printed string is checked to stand, alone, where it was drawn.
"""
import json
import sys
from decimal import ROUND_HALF_UP, Decimal as D
from pathlib import Path

import pymupdf
from reportlab.lib.colors import HexColor, black, white
from reportlab.lib.pagesizes import A4, letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parent.parent / "papers2"
for nm, fn in (("Vera", "Vera.ttf"), ("VeraBd", "VeraBd.ttf")):  # packaged with reportlab
    pdfmetrics.registerFont(TTFont(nm, fn))

H, HB, HO = "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"
S, SB, SI, SBI = "Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic"
C, CB = "Courier", "Courier-Bold"
GREY = HexColor("#666666")
PROBLEMS = []


def cents(x):
    return D(x).quantize(D("0.01"), ROUND_HALF_UP)


def m(x, sym=""):
    x = cents(x)
    return ("-" if x < 0 else "") + sym + f"{abs(x):,.2f}"


def nl(x, places=2):
    """Dutch number: 1.234,56"""
    s = f"{D(x):,.{places}f}"
    return s.replace(",", "#").replace(".", ",").replace("#", ".")


class Paper:
    def __init__(self, name, size, title, kind="expense"):
        self.name, self.kind = "u16e_" + name, kind
        self.w, self.h = size
        self.path = OUT / "pdf" / (self.name + ".pdf")
        self.c = canvas.Canvas(str(self.path), pagesize=size)
        self.c.setTitle(title)
        self.vals, self.items, self.drawn = {}, [], []

    # y is measured from the top of the page
    def t(self, x, y, s, f=H, z=10, a="l", c=black, key=None, maxw=None):
        w = pdfmetrics.stringWidth(s, f, z)
        if maxw and w > maxw + 0.01:
            PROBLEMS.append(f"{self.name}: too wide ({w:.0f} > {maxw:.0f}): {s}")
        x0 = x if a == "l" else x - w if a == "r" else x - w / 2
        self.c.setFillColor(c)
        self.c.setFont(f, z)
        self.c.drawString(x0, self.h - y, s)
        self.drawn.append((s, (x0, y - z * 0.75, x0 + w, y + z * 0.2)))
        if key:
            self.vals[key] = self.vals[key] + "\n" + s if key in self.vals else s
        return x0 + w

    def tl(self, x, y, lines, lead, **k):
        for s in lines:
            self.t(x, y, s, **k)
            y += lead
        return y

    def lv(self, x, y, label, value, f=HB, vf=H, z=10, gap=4, key=None, c=black):
        """Label, then the value straight after it."""
        return self.t(self.t(x, y, label, f, z, c=c) + gap, y, value, vf, z, key=key)

    def line(self, x0, y0, x1, y1, w=0.6, c=black, dash=None):
        self.c.setStrokeColor(c)
        self.c.setLineWidth(w)
        self.c.setDash(dash or [])
        self.c.line(x0, self.h - y0, x1, self.h - y1)
        self.c.setDash([])

    def box(self, x0, y0, x1, y1, fill=None, stroke=black, w=0.6):
        if fill:
            self.c.setFillColor(fill)
        if stroke:
            self.c.setStrokeColor(stroke)
            self.c.setLineWidth(w)
        self.c.rect(x0, self.h - y1, x1 - x0, y1 - y0, fill=int(bool(fill)), stroke=int(bool(stroke)))

    def row(self, y, cols, cells, f=H, z=9, lead=11, item=True, c=black):
        """cols: (x, align, truth key or None, max width). A cell may be a list of lines."""
        it, n = {}, 1
        for (x, a, key, mw), v in zip(cols, cells):
            if not v:
                continue
            ls = v if isinstance(v, list) else [v]
            n = max(n, len(ls))
            for i, s in enumerate(ls):
                self.t(x, y + i * lead, s, f, z, a, c, maxw=mw)
            if key:
                it[key] = "\n".join(ls)
        if item:
            self.items.append(it)
        return y + n * lead

    def save(self):
        self.c.showPage()
        self.c.save()
        truth = {"kind": self.kind}
        if self.kind == "expense":
            truth["summary"], truth["items"] = self.vals, self.items
        else:
            truth["fields"] = self.vals
        (OUT / "truth" / (self.name + ".json")).write_text(
            json.dumps(truth, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        self.check(truth)

    def check(self, truth):
        doc = pymupdf.open(self.path)
        if len(doc) != 1:
            PROBLEMS.append(f"{self.name}: {len(doc)} pages")
        page = doc[0]
        chars = [(ch["c"], ch["bbox"], ch["origin"]) for b in page.get_text("rawdict")["blocks"]
                 for ln in b.get("lines", []) for sp in ln["spans"] for ch in sp["chars"]]
        squash = lambda s: "".join(s.split())
        for s, (x0, y0, x1, y1) in self.drawn:
            if x0 < 4 or y0 < 4 or x1 > self.w - 4 or y1 > self.h - 4:
                PROBLEMS.append(f"{self.name}: near or off the edge: {s}")
            got = "".join(c for c, bb, o in chars if x0 <= (bb[0] + bb[2]) / 2 <= x1 and y0 <= o[1] <= y1)
            if squash(got) != squash(s):
                PROBLEMS.append(f"{self.name}: drawn {s!r}, read {got!r}")
        for i, (s, a) in enumerate(self.drawn):
            for s2, b in self.drawn[i + 1:]:
                if min(a[2], b[2]) - max(a[0], b[0]) > 0.5 and min(a[3], b[3]) - max(a[1], b[1]) > 0.5:
                    PROBLEMS.append(f"{self.name}: overlap {s!r} / {s2!r}")
        text = " ".join(page.get_text().split())
        every = list(self.vals.values()) + [v for it in self.items for v in it.values()]
        for v in every:
            for part in v.split("\n"):
                if " ".join(part.split()) not in text:
                    PROBLEMS.append(f"{self.name}: truth value not printed: {part!r}")
        print(f"{self.name}: {len(every)} truth values, {len(self.items)} items")


def law():
    p = Paper("law_fee_note", A4, "Fee note")
    mid = p.w / 2
    p.t(mid, 62, "Hartnagel & Dromey", SB, 21, "c", key="VENDOR_NAME")
    p.t(mid, 78, "SOLICITORS AND COMMISSIONERS FOR OATHS", S, 8.5, "c")
    p.t(mid, 95, "14 Lantern Court, Smithfield, Dublin 7", S, 10, "c", key="VENDOR_ADDRESS")
    x = mid - 133
    x = p.t(p.t(x, 109, "Telephone:", S, 10) + 3, 109, "(01) 555 0142", S, 10, key="VENDOR_PHONE")
    p.t(x + 12, 109, "office@hartnageldromey.example", S, 10)
    p.line(70, 120, p.w - 70, 120, 0.8)
    p.line(70, 122.5, p.w - 70, 122.5, 0.3)

    p.t(70, 152, "Ms Orlaith Penhallow", S, 11, key="RECEIVER_NAME")
    p.tl(70, 166, ["The Old Creamery", "Ballytrust", "Co. Kildare"], 14, f=S, z=11, key="RECEIVER_ADDRESS")
    for i, (l, v, k) in enumerate((("Fee Note No:", "FN 2026/0388", "INVOICE_RECEIPT_ID"),
                                   ("Date:", "19 November 2026", "INVOICE_RECEIPT_DATE"),
                                   ("Our Ref:", "RD/PEN/1147", None), ("Your Ref:", "By email", None))):
        p.t(360, 152 + 14 * i, l, SB, 11)
        p.t(432, 152 + 14 * i, v, S, 11, key=k)
    p.t(mid, 236, "FEE NOTE", SB, 14, "c")
    p.lv(70, 262, "Re:", "Purchase of the property at 3 Weir Cottages, Ballytrust", SB, SB, 11)

    cols = [(70, "l", "ITEM", 280), (393, "r", "QUANTITY", 40), (455, "r", "UNIT_PRICE", 50), (525, "r", "PRICE", 60)]
    p.row(292, cols, ["To professional services:", "Hours", "Rate", "Amount"], SI, 10.5, item=False)
    y, fees = 311, D(0)
    for d, h, r in ((["Taking your instructions, opening correspondence with the", "vendor's solicitors and review of the contract for sale"], "2.50", "280.00"),
                    (["Examining title, raising requisitions and considering the", "replies; advising you by letter of 6 October 2026"], "4.25", "280.00"),
                    (["Drafting the deed of transfer and the loan documents"], "1.75", "165.00"),
                    (["Attending at completion and registering the transfer"], "1.20", "165.00")):
        a = D(h) * D(r)
        fees += cents(a)
        y = p.row(y, cols, [d, h, r, m(a)], S, 10.5, 13) + 5
    y = p.row(y + 6, cols, ["To outlays paid on your behalf:"], SI, 10.5, item=False) + 8
    outl = D(0)
    for d, a in (("Land registration fee", "700.00"), ("Law searchers", "148.50"), ("Commissioner's fees on two declarations", "24.00")):
        outl += D(a)
        y = p.row(y, cols, [d, "", "", a], S, 10.5, 13) + 3
    vat = cents(fees * D("0.23"))
    tot = fees + outl + vat
    y += 14
    p.line(465, y - 13, 525, y - 13, 0.5)
    for l, v, k in (("Subtotal", m(fees + outl), "SUBTOTAL"), (f"VAT at 23% on professional services of {m(fees)}", m(vat), "TAX")):
        p.t(440, y, l, S, 10.5, "r")
        p.t(525, y, v, S, 10.5, "r", key=k)
        y += 16
    p.line(465, y - 12, 525, y - 12, 0.5)
    p.t(440, y, "Total", SB, 11, "r")
    p.t(525, y, m(tot, "€"), SB, 11, "r", key="TOTAL")
    y += 16
    p.t(440, y, "Less received on account, 2 September 2026", S, 10.5, "r")
    p.t(525, y, "(1,000.00)", S, 10.5, "r")
    y += 18
    p.t(440, y, "Balance due", SB, 11, "r")
    p.t(525, y, m(tot - 1000, "€"), SB, 11, "r", key="AMOUNT_DUE")
    p.line(465, y + 4, 525, y + 4, 0.5)
    p.line(465, y + 6, 525, y + 6, 0.5)
    y += 42
    p.lv(70, y, "Terms:", "Payable within 21 days of the date of this fee note", SB, S, 10.5, key="PAYMENT_TERMS")
    p.tl(70, y + 18, ["Please quote the fee note number with your payment. E. & O. E.",
                      "Interest may be charged on accounts that remain unpaid after two months."], 13, f=S, z=10)
    p.t(70, y + 66, "Hartnagel & Dromey", SI, 12)
    p.t(mid, 800, "Partners: R. Dromey, A. Hartnagel, S. Okonjo-Reilly     VAT No. IE 0000417K", S, 8, "c", GREY)
    p.save()


def garage():
    p = Paper("garage_bill_gbp", A4, "Garage invoice")
    red = HexColor("#a3231c")
    p.t(555, 58, "Skelbrook Lane Motors", HB, 18, "r", red, key="VENDOR_NAME")
    p.tl(555, 74, ["Unit 6, Skelbrook Lane Trading Estate", "Netherwick", "NW99 4QX"], 12, z=9.5, a="r", key="VENDOR_ADDRESS")
    p.t(555, 112, "01632 960 418", H, 9.5, "r", key="VENDOR_PHONE")
    p.t(555, 124, "MOT testing, servicing, tyres and diagnostics", HO, 9, "r", GREY)
    p.t(40, 62, "INVOICE", HB, 26)
    p.t(40, 150, "Customer", HB, 9, c=GREY)
    p.t(40, 165, "Mr Desmond Arkwell", H, 10.5, key="RECEIVER_NAME")
    p.tl(40, 179, ["27 Tannery Row", "Netherwick", "NW99 2HB"], 13, z=10.5, key="RECEIVER_ADDRESS")
    y0 = 142
    rows = (("Invoice no", "SLM-20817", "INVOICE_RECEIPT_ID"), ("Date", "03/12/2026", "INVOICE_RECEIPT_DATE"),
            ("Registration", "QX71 ZZV", None), ("Vehicle", "Family hatchback 1.5 petrol", None), ("Mileage", "48,216", None))
    for i, (l, v, k) in enumerate(rows):
        y = y0 + 16 * i
        p.box(325, y, 410, y + 16, HexColor("#eeeeee"), GREY, 0.5)
        p.box(410, y, 555, y + 16, None, GREY, 0.5)
        p.t(330, y + 11.5, l, HB, 9)
        p.t(415, y + 11.5, v, H, 9, key=k)
    cols = [(62, "r", "QUANTITY", 24), (80, "l", "ITEM", 330), (480, "r", "UNIT_PRICE", 55), (550, "r", "PRICE", 60)]
    p.line(40, 252, 555, 252, 1.2)
    p.row(265, cols, ["Qty", "Description", "Unit £", "Total £"], HB, 9.5, item=False)
    p.line(40, 271, 555, 271, 1.2)
    y = 286
    sums = []
    for head, items in (("PARTS", (("1", "Front brake disc, vented (pair)", "68.40"), ("1", "Front brake pad set", "34.95"),
                                   ("4", "Engine oil 5W-30, litre", "9.75"), ("1", "Oil filter", "8.60"),
                                   ("2", "Wiper blade, 600 mm", "11.25"), ("1", "Brake cleaner and sundries", "4.50"))),
                        ("LABOUR", (("1.5", "Fit front discs and pads, road test (hours)", "62.00"),
                                    ("1", "Interim service as per schedule", "85.00")))):
        p.t(80, y, head, HB, 8.5, c=red)
        y += 15
        s = D(0)
        for q, d, u in items:
            a = D(q) * D(u)
            s += a
            p.row(y, cols, [q, d, u, m(a)], H, 9.5)
            p.line(40, y + 5, 555, y + 5, 0.3, GREY)
            y += 17
        sums.append(s)
        y += 4
    p.line(40, y - 10, 555, y - 10, 1.2)
    sub, y = sum(sums), y + 8
    vat = cents(sub * D("0.2"))
    for l, v, k in (("Parts", sums[0], None), ("Labour", sums[1], None), ("Net total", sub, "SUBTOTAL"), ("VAT @ 20%", vat, "TAX")):
        p.t(400, y, l, H, 10)
        p.t(550, y, m(v, "£"), H, 10, "r", key=k)
        y += 16
    p.box(392, y - 9, 555, y + 14, red, None)
    p.t(400, y + 7, "TOTAL", HB, 12, c=white)
    p.t(550, y + 7, m(sub + vat, "£"), HB, 12, "r", white, key="TOTAL")
    p.t(40, y - 50, "Payment terms", HB, 9)
    p.t(40, y - 37, "Payment on collection of vehicle", H, 9.5, key="PAYMENT_TERMS")
    y += 60
    p.t(40, y, "Technician's notes", HB, 9.5)
    p.tl(40, y + 14, ["Rear brake pads have about 4 mm left; we suggest checking them again in 5,000 miles.",
                      "Nearside rear tyre is close to the legal limit. Replaced parts are kept for seven days if you want to see them."], 13, z=9.5)
    p.line(40, 790, 555, 790, 0.5, GREY)
    p.t(40, 803, "Skelbrook Lane Motors is a trading name of Arbour Ferris Ltd.  VAT reg. no. GB 000 4417 26", H, 8, c=GREY)
    p.t(555, 803, "Parts guaranteed 12 months", H, 8, "r", GREY)
    p.save()


def electric():
    p = Paper("electricity_bill", letter, "Electricity bill")
    navy, pale = HexColor("#12456b"), HexColor("#e6eff6")
    p.box(0, 0, p.w, 58, navy, None)
    p.t(36, 28, "Tallgrass Valley Electric Cooperative", HB, 17, c=white, key="VENDOR_NAME")
    x = p.t(36, 45, "PO Box 7710, Fennimore Junction, KS 67099", H, 9, c=white, key="VENDOR_ADDRESS")
    p.t(p.t(x + 16, 45, "Customer service", H, 9, c=white) + 4, 45, "620-555-0173", H, 9, c=white, key="VENDOR_PHONE")

    base, use = D(742), []
    ch = [("Basic service charge", "", "", D("18.50")), ("Energy charge, first 500 kWh", "500 kWh", "$0.0984", None),
          ("Energy charge, above 500 kWh", "242 kWh", "$0.1127", None), ("Power cost adjustment", "742 kWh", "$0.0136", None),
          ("Yard light rental", "1", "$9.25", None)]
    for d, q, r, a in ch:
        use.append((d, q, r, a if a is not None else cents(D(q.split()[0]) * D(r[1:]))))
    sub = sum(u[3] for u in use)
    tax = cents(sub * D("0.065"))
    prev, paid = D("121.86"), D("100.00")
    total = sub + tax
    due = prev - paid + total

    p.t(36, 88, "BERNADETTE KOWALCHUK", H, 11, key="RECEIVER_NAME")
    p.tl(36, 102, ["2280 COTTONWOOD SECTION RD", "FENNIMORE JUNCTION KS 67099"], 13, z=11, key="RECEIVER_ADDRESS")
    p.t(36, 142, "Service address", HB, 8.5, c=navy)
    p.t(36, 154, "2280 Cottonwood Section Rd, house and barn", H, 9.5)
    p.t(36, 172, "Meter 88-40127", H, 9.5)
    # summary box, labels above values
    p.box(320, 74, 576, 186, pale, navy, 1)
    p.t(330, 90, "YOUR BILL AT A GLANCE", HB, 9.5, c=navy)
    p.line(330, 95, 566, 95, 0.6, navy)
    for cx, cy, l, v, k in ((330, 108, "Account number", "40-118-7726", None), (452, 108, "Bill number", "0926114835", "INVOICE_RECEIPT_ID"),
                            (330, 138, "Bill date", "Sep 28, 2026", "INVOICE_RECEIPT_DATE"), (452, 138, "Service period", "Aug 26 - Sep 25", None)):
        p.t(cx, cy, l, H, 8, c=GREY)
        p.t(cx, cy + 13, v, HB, 10.5, key=k)
    p.box(320, 160, 576, 186, navy, None)
    p.t(330, 170, "Amount due", H, 8, c=white)
    p.t(330, 182, m(due, "$"), HB, 11, c=white, key="AMOUNT_DUE")
    p.t(452, 170, "Due date", H, 8, c=white)
    p.t(452, 182, "Oct 19, 2026", HB, 11, c=white, key="DUE_DATE")

    p.t(36, 218, "Meter reading", HB, 11, c=navy)
    p.line(36, 223, 576, 223, 0.8, navy)
    for xx, l, v in ((36, "Previous read (Aug 26)", "31,904"), (180, "Present read (Sep 25)", "32,646"),
                     (320, "Multiplier", "1"), (420, "Kilowatt-hours used", f"{base}")):
        p.t(xx, 236, l, H, 8.5, c=GREY)
        p.t(xx, 249, v, H, 10)

    p.t(36, 280, "Account activity", HB, 11, c=navy)
    p.line(36, 285, 576, 285, 0.8, navy)
    for i, (l, v) in enumerate((("Previous balance", m(prev, "$")), ("Payment received Sep 9, thank you", m(-paid, "$")), ("Balance forward", m(prev - paid, "$")))):
        p.t(36, 299 + 14 * i, l, H, 9.5)
        p.t(576, 299 + 14 * i, v, H, 9.5, "r")

    p.t(36, 356, "Current charges", HB, 11, c=navy)
    p.line(36, 361, 576, 361, 0.8, navy)
    cols = [(36, "l", "ITEM", 260), (370, "r", "QUANTITY", 70), (470, "r", "UNIT_PRICE", 70), (576, "r", "PRICE", 80)]
    p.row(374, cols, ["Description", "Usage", "Rate", "Amount"], HB, 8.5, item=False, c=GREY)
    y = 390
    for i, (d, q, r, a) in enumerate(use):
        if i % 2 == 0:
            p.box(32, y - 10.5, 580, y + 4, pale, None)
        p.row(y, cols, [d, q, r, m(a, "$")], H, 9.5)
        y += 14.5
    y += 4
    for l, v, k, f in (("Charges before tax", sub, "SUBTOTAL", H), ("State and county sales tax 6.5%", tax, "TAX", H), ("Total current charges", total, "TOTAL", HB)):
        p.t(470, y, l, f, 9.5, "r")
        p.t(576, y, m(v, "$"), f, 9.5, "r", key=k)
        y += 14.5
    # small usage chart
    p.t(36, 530, "Your use, last six months (kWh)", HB, 9, c=navy)
    for i, (mo, k) in enumerate((("Apr", 561), ("May", 518), ("Jun", 695), ("Jul", 884), ("Aug", 902), ("Sep", 742))):
        xx, top = 44 + 42 * i, 588 - k / 25
        p.box(xx, top, xx + 24, 588, navy if mo == "Sep" else HexColor("#a9c3d8"), None)
        p.t(xx + 12, top - 3, str(k), H, 7.5, "c")
        p.t(xx + 12, 598, mo, H, 8, "c")
    p.tl(330, 540, ["A late charge of 1.5% is added to any balance not paid by the", "due date. Budget billing evens out your payments over the",
                    "year; call us to ask for it. To report an outage at any hour", "call 620-555-0111."], 12, z=8.5)
    p.line(36, 624, 576, 624, 0.7, GREY, [4, 3])
    p.t(306, 634, "Please detach and return this part with your payment", HO, 8, "c", GREY)
    p.t(36, 662, "Tallgrass Valley Electric Cooperative", H, 10)
    p.t(36, 675, "PO Box 7710, Fennimore Junction, KS 67099", H, 10)
    for i, (l, v) in enumerate((("Account number", "40-118-7726"), ("Due date", "Oct 19, 2026"), ("Amount due", m(due, "$")))):
        p.t(390, 662 + 16 * i, l, H, 9.5)
        p.t(576, 662 + 16 * i, v, HB, 9.5, "r")
    p.t(390, 716, "Amount enclosed", H, 9.5)
    p.box(486, 704, 576, 721, None, navy)
    p.save()


def caterer():
    p = Paper("caterer_invoice", letter, "Catering invoice")
    green, pale = HexColor("#2f5d3a"), HexColor("#eef3ea")
    mid = p.w / 2
    p.t(mid, 66, "The Copper Ladle", SBI, 30, "c", green, key="VENDOR_NAME")
    p.t(mid, 84, "catering for weddings, wakes and work lunches", SI, 11, "c")
    p.t(mid, 104, "615 Old Mill Plaza, Suite C, Piedra Alta, NM 87099", S, 10, "c", key="VENDOR_ADDRESS")
    p.t(mid, 117, "505-555-0126", S, 10, "c", key="VENDOR_PHONE")
    p.line(54, 132, 558, 132, 1, green)
    for x, l, v, k in ((54, "INVOICE NUMBER", "1093", "INVOICE_RECEIPT_ID"), (190, "INVOICE DATE", "October 5, 2026", "INVOICE_RECEIPT_DATE"),
                       (326, "PAYMENT DUE", "October 24, 2026", "DUE_DATE"), (462, "EVENT DATE", "October 17, 2026", None)):
        p.t(x, 147, l, SB, 8, c=green)
        p.t(x, 161, v, S, 11.5, key=k)
    p.line(54, 170, 558, 170, 1, green)
    p.t(54, 192, "BILLED TO", SB, 8, c=green)
    p.t(54, 206, "Marisol Etcheverry-Lund", S, 11.5, key="RECEIVER_NAME")
    p.tl(54, 220, ["77 Acequia Bend", "Piedra Alta, NM 87099"], 14, f=S, z=11.5, key="RECEIVER_ADDRESS")
    p.t(326, 192, "THE EVENT", SB, 8, c=green)
    p.tl(326, 206, ["Anniversary supper, 60 guests", "Juniper Hall, doors 5:30 pm", "Three vegan plates, one nut allergy"], 14, f=S, z=11.5)
    cols = [(62, "l", "ITEM", 270), (380, "r", "QUANTITY", 40), (465, "r", "UNIT_PRICE", 70), (550, "r", "PRICE", 75)]
    p.box(54, 264, 558, 284, green, None)
    p.row(277.5, cols, ["Menu and service", "Number", "Price each", "Amount"], SB, 11, item=False, c=white)
    y, sub = 298, D(0)
    for i, (d, q, u) in enumerate(((["Green chile and corn chowder"], 60, "4.75"),
                                   (["Slow-braised short rib with roasted roots", "and red wine gravy"], 57, "21.50"),
                                   (["Stuffed poblano, black beans, lime rice (vegan)"], 3, "17.00"),
                                   (["Biscochito and poached pear"], 60, "5.25"),
                                   (["Coffee and tea station"], 1, "95.00"),
                                   (["Servers, four hours each"], 4, "112.00"))):
        a = q * D(u)
        sub += a
        hh = 18 + 13 * (len(d) - 1)
        if i % 2:
            p.box(54, y - 13, 558, y - 13 + hh, pale, None)
        p.row(y, cols, [d, str(q), m(u, "$"), m(a, "$")], S, 11, 13)
        y += hh
    p.line(54, y - 12, 558, y - 12, 1, green)
    disc = cents(sub * D("0.10"))
    deliv = D("85.00")
    tax = cents((sub - disc + deliv) * D("0.07625"))
    grat = cents((sub - disc) * D("0.18"))
    tot = sub - disc + deliv + tax + grat
    y += 8
    for l, v, k in (("Subtotal", m(sub, "$"), "SUBTOTAL"), ("Returning client discount, 10%", m(-disc, "$"), None), ("Delivery and set-up", m(deliv, "$"), None),
                    ("Sales tax, 7.625%", m(tax, "$"), "TAX"), ("Gratuity, 18%", m(grat, "$"), "GRATUITY")):
        p.t(465, y, l, S, 11, "r")
        p.t(550, y, v, S, 11, "r", key=k)
        y += 17
    p.t(465, y + 3, "Total", SB, 13, "r", green)
    p.t(550, y + 3, m(tot, "$"), SB, 13, "r", green, key="TOTAL")
    y += 23
    p.t(465, y, "Deposit paid September 12", S, 11, "r")
    p.t(550, y, "-$750.00", S, 11, "r")
    y += 6
    p.box(330, y, 558, y + 22, pale, green, 0.8)
    p.t(465, y + 15, "Balance due", SB, 12, "r")
    p.t(550, y + 15, m(tot - 750, "$"), SB, 12, "r", key="AMOUNT_DUE")
    y += 60
    p.tl(54, y, ["Final guest numbers are needed five days before the event. Dishes and linen are collected the next morning;",
                 "anything missing is charged at cost. Checks are payable to The Copper Ladle."], 14, f=S, z=10.5)
    p.t(mid, 748, "Thank you for having us at your table.", SI, 12, "c", green)
    p.save()


def canadian():
    p = Paper("canadian_supplier_gst", letter, "Supplier invoice")
    p.t(36, 52, "FOOTHILLS FASTENER & RIGGING LTD.", HB, 14, key="VENDOR_NAME")
    p.tl(36, 66, ["4410 - 88 Avenue SE", "Pinecrest Flats, AB T0T 0T0"], 12, z=9.5, key="VENDOR_ADDRESS")
    p.t(p.t(36, 92, "Tel", H, 9.5) + 4, 92, "403-555-0139", H, 9.5, key="VENDOR_PHONE")
    p.t(36, 106, "GST Reg. No. 00000 4471 RT0001", H, 9.5)
    p.t(576, 56, "Invoice", HB, 24, "r")
    for i, (l, v, k) in enumerate((("Number", "INV074429", "INVOICE_RECEIPT_ID"), ("Date", "2026-10-14", "INVOICE_RECEIPT_DATE"), ("Customer", "RVB01", None), ("Page", "1 of 1", None))):
        p.t(456, 74 + 13 * i, l, HB, 9.5)
        p.t(576, 74 + 13 * i, v, H, 9.5, "r", key=k)
    for x, l, nm, ad, kk in ((36, "Bill To", "Riverbend Scaffold Rentals Inc.", ["Box 318", "Pinecrest Flats, AB T0T 0T3"], True),
                             (312, "Ship To", "Riverbend Scaffold - Yard 2", ["11 Gravel Pit Road", "Old Ferry, AB T0T 1V0", "Attn: Curtis, gate 4"], False)):
        p.box(x, 128, x + 264, 144, HexColor("#d9d9d9"))
        p.box(x, 144, x + 264, 204)
        p.t(x + 5, 139.5, l, HB, 9.5)
        p.t(x + 5, 157, nm, H, 10, key="RECEIVER_NAME" if kk else None)
        p.tl(x + 5, 170, ad, 13, z=10, key="RECEIVER_ADDRESS" if kk else None)
    edge = [36, 144, 252, 360, 468, 576]
    for i, (l, v, k) in enumerate((("P.O. Number", "RSR-5521", "PO_NUMBER"), ("Terms", "Net 30 Days", "PAYMENT_TERMS"), ("Due Date", "2026-11-13", "DUE_DATE"),
                                   ("Ship Via", "Our truck", None), ("Salesperson", "G. Thiessen", None))):
        p.box(edge[i], 216, edge[i + 1], 231, HexColor("#d9d9d9"))
        p.box(edge[i], 231, edge[i + 1], 248)
        c = (edge[i] + edge[i + 1]) / 2
        p.t(c, 227, l, HB, 9, "c")
        p.t(c, 243, v, H, 9.5, "c", key=k)
    ed = [36, 104, 326, 372, 412, 490, 576]
    cols = [(41, "l", None, 60), (109, "l", "ITEM", 213), (367, "r", "QUANTITY", 38), (392, "c", None, 36), (485, "r", "UNIT_PRICE", 70), (571, "r", "PRICE", 78)]
    heads = ["Item", "Description", "Qty", "Unit", "Unit Price", "Amount"]
    p.box(36, 260, 576, 277, HexColor("#d9d9d9"))
    for i, h in enumerate(heads):
        p.t((ed[i] + ed[i + 1]) / 2, 272, h, HB, 9, "c")
    y, sub = 277, D(0)
    for code, d, q, un, u in (("HX-5811Z", ["Hex bolt 5/8-11 x 3 in, zinc, grade 8"], "400", "EA", "0.87"),
                              ("HN-5811Z", ["Hex nut 5/8-11, zinc"], "400", "EA", "0.21"),
                              ("FW-58Z", ["Flat washer 5/8, zinc, box of 100"], "8", "BX", "14.60"),
                              ("WRS-38", ["Wire rope sling 3/8 in x 10 ft, eye and eye,", "with test certificate"], "12", "EA", "46.25"),
                              ("SHK-12", ["Screw pin anchor shackle 1/2 in, 2 ton"], "24", "EA", "9.95"),
                              ("RTB-227", ["Ratchet tie-down 2 in x 27 ft, flat hook"], "16", "EA", "23.40"),
                              ("GLV-LTH", ["Rigger glove, split leather, size L"], "2", "DZ", "71.00"),
                              ("CTN-3", ["Cotton duck tape 3 in x 60 yd, black"], "6", "RL", "12.35")):
        a = D(q) * D(u)
        sub += a
        hh = 17 + 11 * (len(d) - 1)
        p.row(y + 12, cols, [code, d, q, un, u, m(a)], H, 9)
        y += hh
        p.line(36, y, 576, y, 0.5)
    end = 480
    for x in ed:
        p.line(x, 277, x, end, 0.6)
    p.line(36, end, 576, end, 0.6)
    gst = cents(sub * D("0.05"))
    y = end
    for l, v, k, f in (("Subtotal", m(sub), "SUBTOTAL", H), ("GST 5%", m(gst), "TAX", H), ("Total CAD", m(sub + gst, "$"), "TOTAL", HB)):
        p.box(412, y, 490, y + 18)
        p.box(490, y, 576, y + 18)
        p.t(417, y + 12.5, l, f, 9.5)
        p.t(571, y + 12.5, v, f, 9.5, "r", key=k)
        y += 18
    p.t(36, 498, "Comments", HB, 9.5)
    p.tl(36, 511, ["Back-ordered: 1 DZ rigger glove size XL, expected first week of November.", "Returns within 15 days with this invoice; slings are not returnable."], 12, z=9.5)
    p.line(36, 640, 250, 640, 0.6)
    p.t(36, 652, "Received by (sign and print name)", H, 8.5)
    p.line(290, 640, 400, 640, 0.6)
    p.t(290, 652, "Date received", H, 8.5)
    p.t(306, 740, "Interest of 2% per month (26.82% per year) is charged on overdue accounts.", H, 8.5, "c")
    p.save()


def online():
    p = Paper("online_order_receipt", letter, "Order receipt")
    plum, soft = HexColor("#6b2d5c"), HexColor("#cfc4cc")
    p.t(48, 62, "Pinwheel & Thread", "VeraBd", 17, c=plum, key="VENDOR_NAME")
    p.t(564, 62, "Order receipt", "Vera", 13, "r")
    p.line(48, 76, 564, 76, 2, plum)
    p.t(48, 102, "Thank you, Jocasta. Your order has been packed and is on its way.", "Vera", 10)
    p.lv(48, 128, "Order number:", "PT-3390-7718", "VeraBd", "Vera", 9, key="INVOICE_RECEIPT_ID")
    p.lv(48, 143, "Order date:", "Nov 27, 2026", "VeraBd", "Vera", 9, key="INVOICE_RECEIPT_DATE")
    p.lv(306, 128, "Shipped:", "Nov 28, 2026, ground parcel", "VeraBd", "Vera", 9)
    p.lv(306, 143, "Paid with:", "Store credit and bank transfer", "VeraBd", "Vera", 9)
    for x, l, nm, ad, bill in ((48, "Ship to", "Rufus Adeyinka-Boyle", ["1907 Larkspur Terrace, Apt 4", "Haverling, OR 97099", "United States"], False),
                               (306, "Bill to", "Jocasta Wimberley", ["52 Signal Hill Drive", "East Mossford, ME 04099", "United States"], True)):
        p.t(x, 176, l, "VeraBd", 10, c=plum)
        p.t(x, 192, nm, "Vera", 9.5, key="RECEIVER_NAME" if bill else None)
        p.tl(x, 206, ad, 14, f="Vera", z=9.5, key="RECEIVER_ADDRESS" if bill else None)
    cols = [(48, "l", "ITEM", 285), (390, "r", "QUANTITY", 30), (475, "r", "UNIT_PRICE", 65), (564, "r", "PRICE", 70)]
    p.row(272, cols, ["Item", "Qty", "Price", "Item total"], "VeraBd", 9, item=False)
    p.line(48, 279, 564, 279, 0.8, plum)
    y, sub = 297, D(0)
    for d, q, u in ((["Linen apron, slate blue, one size"], 1, "38.00"), (["Cotton sashiko thread, 40 m skein, set of six", "colors"], 2, "16.50"),
                    (["Brass thimble, medium"], 1, "7.25"), (["Quilting pattern: Harbor Lights (printed)"], 1, "12.00"),
                    (["Wool felt sheets, 20 x 30 cm, forest"], 5, "2.40")):
        a = q * D(u)
        sub += a
        y = p.row(y, cols, [d, str(q), m(u, "$"), m(a, "$")], "Vera", 9, 12.5)
        p.line(48, y - 3, 564, y - 3, 0.4, soft)
        y += 12
    ship, tax = D("6.95"), cents(sub * D("0.055"))
    y += 6
    for l, v, k in (("Subtotal:", sub, "SUBTOTAL"), ("Shipping:", ship, None), ("Sales tax:", tax, "TAX")):
        p.t(475, y, l, "Vera", 9, "r")
        p.t(564, y, m(v, "$"), "Vera", 9, "r", key=k)
        y += 15
    p.t(475, y + 4, "Order total:", "VeraBd", 11, "r")
    p.t(564, y + 4, m(sub + ship + tax, "$"), "VeraBd", 11, "r", key="TOTAL")
    y += 44
    p.t(48, y, "Changed your mind?", "VeraBd", 10, c=plum)
    p.tl(48, y + 16, ["Send unused items back within 30 days in their original wrapping. Cut thread and",
                      "printed patterns cannot be returned. Write to help@pinwheelthread.example and give", "your order number."], 14, f="Vera", z=9)
    p.line(48, 712, 564, 712, 0.6, soft)
    x = p.t(157, 728, "Sold by Pinwheel & Thread", "Vera", 8, c=GREY)
    p.t(x + 12, 728, "300 Bobbin Works Way, Haverling, OR 97099", "Vera", 8, c=GREY, key="VENDOR_ADDRESS")
    p.t(306, 742, "503-555-0181", "Vera", 8, "c", GREY, key="VENDOR_PHONE")
    p.save()


def taxi():
    p = Paper("taxi_receipt", (226, 400), "Taxi receipt")
    mid = 113
    p.t(mid, 30, "ROSEWATER CAB CO.", HB, 14, "c", key="VENDOR_NAME")
    p.t(mid, 44, "88 Depot Street, Calloway Bay, WA 98099", H, 8.5, "c", key="VENDOR_ADDRESS")
    p.t(mid, 56, "360-555-0164", H, 8.5, "c", key="VENDOR_PHONE")
    p.line(14, 66, 212, 66, 1)
    y = 82
    for l, v, k in (("Receipt No.", "004817", "INVOICE_RECEIPT_ID"), ("Date", "11/08/2026", "INVOICE_RECEIPT_DATE"), ("Start", "6:42 AM", None), ("End", "7:09 AM", None),
                    ("Cab", "212", None), ("Driver ID", "0553", None), ("Distance", "9.4 mi", None), ("From", "Harbor Inn", None), ("To", "County Airport", None)):
        p.t(14, y, l, H, 9)
        p.t(212, y, v, H, 9, "r", key=k)
        y += 14
    p.line(14, y - 5, 212, y - 5, 0.6, dash=[2, 2])
    y += 10
    s = D(0)
    for l, v in (("Metered fare", "31.40"), ("Airport fee", "3.50"), ("Extra passenger", "1.00")):
        p.row(y, [(14, "l", "ITEM", 120), (212, "r", "PRICE", 60)], [l, m(v, "$")], H, 9.5)
        s += D(v)
        y += 15
    p.line(150, y - 9, 212, y - 9, 0.6)
    y += 4
    for l, v, k in (("Subtotal", s, "SUBTOTAL"), ("Tip", D("7.00"), "GRATUITY")):
        p.t(14, y, l, H, 9.5)
        p.t(212, y, m(v, "$"), H, 9.5, "r", key=k)
        y += 15
    p.t(14, y + 6, "TOTAL", HB, 14)
    p.t(212, y + 6, m(s + 7, "$"), HB, 14, "r", key="TOTAL")
    p.line(14, y + 14, 212, y + 14, 1)
    p.t(14, y + 28, "Paid by card, approved", H, 8.5)
    p.t(mid, y + 48, "Lost something? Call and give the cab number.", HO, 8, "c")
    p.t(mid, y + 60, "Thank you for riding with us", HO, 8, "c")
    p.save()


def pharmacy():
    p = Paper("pharmacy_till_receipt", (226, 452), "Pharmacy receipt")
    mid = 113
    p.t(mid, 28, "WATTLE STREET PHARMACY", CB, 11, "c", key="VENDOR_NAME")
    p.t(mid, 40, "Shop 3, 161 Wattle Street", C, 8.5, "c", key="VENDOR_ADDRESS")
    p.t(mid, 51, "Merringal SA 5999", C, 8.5, "c", key="VENDOR_ADDRESS")
    p.t(p.t(65, 62, "Ph:", C, 8.5) + 5, 62, "(08) 5550 0137", C, 8.5, key="VENDOR_PHONE")
    p.t(mid, 73, "ABN 00 417 000 226", C, 8.5, "c")
    p.t(mid, 91, "TAX INVOICE", CB, 10, "c")
    p.t(p.t(12, 108, "Receipt:", C, 8.5) + 5, 108, "2-118463", C, 8.5, key="INVOICE_RECEIPT_ID")
    p.t(214, 108, "Till 2", C, 8.5, "r")
    p.t(12, 119, "21/10/2026", C, 8.5, key="INVOICE_RECEIPT_DATE")
    p.t(214, 119, "14:37", C, 8.5, "r")
    p.t(12, 130, "Served by: Anh", C, 8.5)
    p.line(12, 137, 214, 137, 0.7, dash=[3, 2])
    y, tot, taxed = 151, D(0), D(0)
    for d, q, u, gst in (("PARACETAMOL 500MG 20S", 2, "3.95", False), ("SALINE NASAL SPRAY 30ML", 1, "8.49", False), ("TOOTHBRUSH SOFT *", 3, "4.25", True),
                         ("HAND CREAM OAT 75ML *", 1, "11.95", True), ("SUNSCREEN SPF50 110ML", 1, "15.99", False), ("ADHESIVE STRIPS 40S", 1, "5.75", False)):
        a = q * D(u)
        tot += a
        taxed += a if gst else 0
        p.t(12, y, d, C, 8.5)
        it = {"ITEM": d}
        if q > 1:  # quantity line below the name, with the price at its end
            y += 11
            x = p.t(22, y, str(q), C, 8.5)
            p.t(p.t(x + 5, y, "@", C, 8.5) + 5, y, m(u, "$"), C, 8.5)
            it.update(QUANTITY=str(q), UNIT_PRICE=m(u, "$"))
        p.t(214, y, m(a, "$"), C, 8.5, "r")
        it["PRICE"] = m(a, "$")
        p.items.append(it)
        y += 13
    p.line(12, y - 6, 214, y - 6, 0.7, dash=[3, 2])
    y += 9
    p.t(12, y, "TOTAL", CB, 13)
    p.t(214, y, m(tot, "$"), CB, 13, "r", key="TOTAL")
    y += 16
    p.t(12, y, "GST INCLUDED", C, 8.5)
    p.t(214, y, m(taxed / 11, "$"), C, 8.5, "r", key="TAX")
    y += 11
    paid, cash = D("80.00"), cents((tot * 20).quantize(D(1), ROUND_HALF_UP) / 20)  # cash is rounded to 5 cents
    for l, v in (("ROUNDING", cash - tot), ("CASH", paid), ("CHANGE", paid - cash)):
        p.t(12, y, l, C, 8.5)
        p.t(214, y, m(v, "$"), C, 8.5, "r")
        y += 11
    p.t(12, y, "* Taxable item", C, 8.5)
    p.line(12, y + 7, 214, y + 7, 0.7, dash=[3, 2])
    y = p.tl(mid, y + 21, ["Ask our pharmacist about your", "medicines, any day of the week", "Mon-Fri 8-7  Sat-Sun 9-5"], 11, f=C, z=8.5, a="c")
    p.t(mid, y + 6, "Please keep this receipt", C, 8.5, "c")
    p.save()


def printing():
    p = Paper("printing_company_invoice", A4, "Printing invoice")
    teal, tint = HexColor("#00707a"), HexColor("#dff0f0")
    for i, c in enumerate(("#00707a", "#e0a526", "#c44536", "#2c2c2c")):  # logo: four printer's squares
        p.box(40 + 15 * i, 36, 52 + 15 * i, 48, HexColor(c), None)
    p.t(555, 50, "INVOICE", HB, 20, "r", teal)
    p.t(40, 86, "Stichting Museum Havenlaan", H, 10, key="RECEIVER_NAME")
    p.tl(40, 99, ["Attn. accounts payable", "Havenlaan 212", "9999 XB Oosterveen", "The Netherlands"], 13, z=10, key=None)
    p.vals["RECEIVER_ADDRESS"] = "Havenlaan 212\n9999 XB Oosterveen\nThe Netherlands"
    for i, (l, v, k) in enumerate((("Invoice number", "26-04471", "INVOICE_RECEIPT_ID"), ("Invoice date", "30-10-2026", "INVOICE_RECEIPT_DATE"), ("Due date", "29-11-2026", "DUE_DATE"),
                                   ("Your order", "MH-2026-118", "PO_NUMBER"), ("Payment term", "30 days net", "PAYMENT_TERMS"), ("Job", "Autumn exhibition", None))):
        p.t(380, 86 + 13 * i, l, HB, 9)
        p.t(470, 86 + 13 * i, v, H, 9, key=k)
    ed = [40, 62, 118, 308, 368, 412, 484, 555]
    cols = [(51, "c", None, 20), (66, "l", None, 50), (122, "l", "ITEM", 183), (338, "c", None, 58), (408, "r", "QUANTITY", 38), (480, "r", "UNIT_PRICE", 66), (551, "r", "PRICE", 66)]
    top = 178
    p.box(40, top, 555, top + 16, teal, teal)
    for i, h in enumerate(("Pos", "Code", "Description", "Format", "Quantity", "Price EUR", "Amount EUR")):
        p.t((ed[i] + ed[i + 1]) / 2, top + 11, h, HB, 8, "c", white)
    y, sub = top + 16, D(0)
    rows = (("PRE-010", "File check and imposition", "-", 1, "65,00"), ("PRF-A3", "Colour proof, contract quality", "A3", 6, "18,50"),
            ("OFF-4414", "Exhibition guide, 48 pages, 4/4", "148 x 210", 2500, "0,985"), ("CVR-3504", "Cover 350 g, matt laminated", "148 x 210", 2500, "0,214"),
            ("FIN-PUR", "Perfect binding, PUR glue", "148 x 210", 2500, "0,162"), ("OFF-1351", "Floor plan leaflet, 135 g, folded", "A4 to A6", 8000, "0,047"),
            ("OFF-2502", "Invitation card, 250 g uncoated", "A6", 1200, "0,118"), ("ENV-C6W", "Envelope C6 white, printed 1/0", "C6", 1200, "0,096"),
            ("WID-PP5", "Wall panel, 5 mm foam board", "1000 x 1400", 14, "72,50"), ("WID-VNL", "Vinyl lettering, white, applied", "-", 22, "14,75"),
            ("WID-BNR", "Facade banner, hemmed, eyelets", "2 x 6 m", 2, "186,00"), ("LBL-S60", "Object labels, self-adhesive", "60 x 40", 180, "0,42"),
            ("PST-A1", "Poster 170 g silk", "A1", 150, "1,86"), ("FIN-SHR", "Shrink wrapping per 25 pieces", "-", 100, "0,55"),
            ("LOG-PAL", "Pallet delivery, tail lift", "-", 1, "94,00"))
    for i, (code, d, fm, q, u) in enumerate(rows):
        a = cents(q * D(u.replace(",", ".")))
        sub += a
        if i % 2:
            p.box(40, y, 555, y + 14, tint, None)
        p.row(y + 10, cols, [str(i + 1), code, d, fm, nl(q, 0), u, nl(a)], H, 8)
        y += 14
        p.line(40, y, 555, y, 0.4, teal)
    for x in ed:
        p.line(x, top + 16, x, y, 0.4, teal)
    vat = cents(sub * D("0.21"))
    for l, v, k, f in (("Total excluding VAT", nl(sub), "SUBTOTAL", H), ("VAT 21%", nl(vat), "TAX", H), ("Total including VAT", "€ " + nl(sub + vat), "TOTAL", HB)):
        p.box(368, y, 484, y + 16, tint if f == HB else None, teal, 0.4)
        p.box(484, y, 555, y + 16, tint if f == HB else None, teal, 0.4)
        p.t(372, y + 11, l, f, 8.5)
        p.t(551, y + 11, v, f, 8.5, "r", key=k)
        y += 16
    y += 30
    p.tl(40, y, ["Quantities may differ by up to 5% from the order, as is usual in the trade; the quantity delivered is charged.",
                 "Complaints must reach us in writing within eight days of delivery. Goods remain our property until paid in full.",
                 "Please state the invoice number with your payment."], 12, z=8.5)
    p.line(40, 782, 555, 782, 1.2, teal)
    mid = p.w / 2
    p.t(mid, 795, "Drukkerij Van Elderhorst B.V.", HB, 9, "c", teal, key="VENDOR_NAME")
    x = p.t(157, 807, "Inktweg 41, 9999 ZD Oosterveen", H, 8, key="VENDOR_ADDRESS")
    x = p.t(p.t(x + 12, 807, "T", HB, 8, c=teal) + 3, 807, "0999 555 014", H, 8, key="VENDOR_PHONE")
    p.t(x + 12, 807, "VAT NL000044171B00", H, 8)
    p.save()


def vet():
    p = Paper("vet_clinic_invoice", A4, "Veterinary invoice")
    blue = HexColor("#3b4c9b")
    p.c.setFillColor(blue)
    p.c.circle(66, p.h - 62, 24, fill=1, stroke=0)
    p.box(62, 46, 70, 78, white, None)
    p.box(50, 58, 82, 66, white, None)
    p.t(102, 56, "Kowhai Valley Veterinary Clinic", HB, 16, c=blue, key="VENDOR_NAME")
    p.t(102, 71, "209 Station Road, Te Awanui 9999", H, 9.5, key="VENDOR_ADDRESS")
    x = p.t(102, 84, "03 555 0127", H, 9.5, key="VENDOR_PHONE")
    p.t(x + 14, 84, "reception@kowhaivets.example", H, 9.5)
    # narrow column on the right: labels above values
    p.box(425, 110, 555, 316, HexColor("#eceef7"), None)
    y = 126
    for l, v, k in (("Tax invoice", "KV-61204", "INVOICE_RECEIPT_ID"), ("Invoice date", "12 Aug 2026", "INVOICE_RECEIPT_DATE"), ("Client number", "3307", None),
                    ("Attending vet", "Dr Ngaire Solberg", None), ("GST number", "00-417-226", None), ("Please pay by", "26 Aug 2026", "DUE_DATE")):
        p.t(436, y, l, H, 8, c=GREY)
        p.t(436, y + 13, v, HB, 10, key=k)
        y += 32
    p.t(42, 126, "Client", H, 8, c=GREY)
    p.t(42, 140, "Tobias Merriweather", H, 10.5, key="RECEIVER_NAME")
    p.tl(42, 154, ["RD 2, 1460 Saddleback Road", "Te Awanui 9999"], 14, z=10.5, key="RECEIVER_ADDRESS")
    cols = [(42, "l", None, 45), (92, "l", "ITEM", 235), (348, "r", "QUANTITY", 25), (410, "r", "PRICE", 55)]
    p.row(206, cols, ["Date", "Treatment", "Qty", "Amount"], HB, 9, item=False, c=blue)
    p.line(42, 212, 410, 212, 1, blue)
    y, sub = 228, D(0)
    for pet, its in (("Biscuit, dog, border collie, 21.4 kg", (("10 Aug", ["Consultation, lame right foreleg"], "1", "62.00"), ("10 Aug", ["X-ray, two views, with sedation"], "1", "214.50"),
                                                               ("10 Aug", ["Anti-inflammatory tablets 100 mg"], "14", "38.64"), ("12 Aug", ["Re-check and change of dressing"], "1", "35.00"))),
                     ("Pickle, cat, domestic shorthair, 4.1 kg", (("12 Aug", ["Annual health check and vaccination"], "1", "78.00"),
                                                                  ("12 Aug", ["Flea and worm spot-on, cat 2.5 to 7.5 kg,", "pack of three"], "1", "46.90"),
                                                                  ("12 Aug", ["Dental diet, 1.5 kg bag"], "2", "57.80")))):
        p.t(42, y, pet, "Helvetica-BoldOblique", 9.5)
        y += 16
        for dt, d, q, a in its:
            sub += D(a)
            y = p.row(y, cols, [dt, d, q, a], H, 9.5, 12) + 4
        y += 8
    p.line(42, y - 10, 410, y - 10, 1, blue)
    y += 6
    gst = cents(sub * D("0.15"))
    tot, paid = sub + gst, D("300.00")
    for l, v, k, f in (("Subtotal excl. GST", sub, "SUBTOTAL", H), ("GST 15%", gst, "TAX", H), ("Total", tot, "TOTAL", HB), ("Paid 12 Aug, EFTPOS", -paid, None, H)):
        p.t(230, y, l, f, 10)
        p.t(410, y, m(v, "$"), f, 10, "r", key=k)
        y += 16
    p.line(230, y - 10, 410, y - 10, 0.6, blue)
    p.t(230, y + 5, "Balance owing", HB, 12, c=blue)
    p.t(410, y + 5, m(tot - paid, "$"), HB, 12, "r", blue, key="AMOUNT_DUE")
    y += 48
    p.t(42, y, "Next visits", HB, 10, c=blue)
    p.tl(42, y + 15, ["Biscuit: re-check in two weeks, lead walks only until then.", "Pickle: next vaccination due August 2027."], 14, z=9.5)
    p.t(42, y + 62, "Payment", HB, 10, c=blue)
    p.tl(42, y + 77, ["Pay at reception or by bank transfer with your client number as the reference.",
                      "Unopened medicines cannot be taken back once they have left the clinic."], 14, z=9.5)
    p.t(42, 800, "Open Monday to Friday 8 am to 5.30 pm, Saturday 9 am to noon. After hours: ring the same number.", H, 8.5, c=GREY)
    p.save()


def georgia():
    p = Paper("georgia_driver_licence", (468, 306), "Specimen driver licence", "id")
    p.box(12, 12, 456, 294, None, GREY, 0.8)
    x = p.t(24, 38, "GEORGIA", HB, 17, key="STATE_NAME")
    p.t(x + 14, 38, "DRIVER'S LICENSE", H, 13)
    p.t(444, 38, "SPECIMEN", HB, 22, "r", HexColor("#c02020"))
    p.line(24, 48, 444, 48, 0.8, GREY)
    p.box(24, 60, 124, 190, HexColor("#bdbdbd"), None)
    lab = lambda x, y, l, v, k, z=11: (p.t(x, y, l, H, 7, c=GREY), p.t(x, y + 12, v, HB, z, key=k))
    lab(140, 66, "DL NO.", "000417236", "DOCUMENT_NUMBER")
    lab(260, 66, "CLASS", "C", "CLASS")
    lab(340, 66, "DOB", "04/23/1987", "DATE_OF_BIRTH")
    lab(140, 94, "LAST NAME", "QUILLFEATHER", "LAST_NAME")
    lab(340, 94, "EXP", "04/23/2031", "EXPIRATION_DATE")
    lab(140, 122, "FIRST NAME", "TESSANDRA", "FIRST_NAME")
    lab(240, 122, "MIDDLE NAME", "MAUVE", "MIDDLE_NAME")
    lab(340, 122, "ISS", "03/30/2023", "DATE_OF_ISSUE")
    p.t(140, 150, "ADDRESS", H, 7, c=GREY)
    p.t(140, 162, "418 IMAGINARY FERN LN", HB, 11, key="ADDRESS")
    x = p.t(140, 175, "VALDOSTA,", HB, 11)
    p.vals["CITY_IN_ADDRESS"] = "VALDOSTA"
    x = p.t(x + 4, 175, "GA", HB, 11, key="STATE_IN_ADDRESS")
    p.t(x + 4, 175, "31699", HB, 11, key="ZIP_CODE_IN_ADDRESS")
    lab(340, 150, "COUNTY", "LOWNDES", "COUNTY")
    lab(24, 210, "RESTRICTIONS", "B", "RESTRICTIONS")
    lab(140, 210, "ENDORSEMENTS", "M", "ENDORSEMENTS")
    lab(240, 210, "SEX", "F", None)
    lab(290, 210, "HGT", "5'-06\"", None)
    lab(340, 210, "WGT", "148 lb", None)
    lab(400, 210, "EYES", "GRN", None)
    p.line(24, 236, 444, 236, 0.5, GREY)
    p.tl(24, 254, ["Test paper with an invented person. Not a licence, not issued by any authority and", "of no use as identification."], 12, z=8.5, c=GREY)
    p.save()


def washington():
    p = Paper("washington_identification_card", (504, 330), "Specimen identification card", "id")
    p.box(0, 0, 504, 44, HexColor("#e4e4e4"), None)
    x = p.t(24, 28, "Washington", SB, 18, key="STATE_NAME")
    p.t(480, 28, "IDENTIFICATION CARD", S, 13, "r")
    p.box(372, 60, 480, 196, HexColor("#b4b4b4"), None)
    rows = (("ID number", "SPEC0417W22", "DOCUMENT_NUMBER"), ("Last name", "Brambleworth", "LAST_NAME"), ("First name", "Osgood", "FIRST_NAME"), ("Middle name", "Lysander", "MIDDLE_NAME"),
            ("Suffix", "Jr", "SUFFIX"), ("Date of birth", "09/14/1962", "DATE_OF_BIRTH"), ("Issued", "02/06/2025", "DATE_OF_ISSUE"), ("Expires", "09/14/2030", "EXPIRATION_DATE"))
    y = 72
    for l, v, k in rows:
        p.t(24, y, l, S, 11, c=GREY)
        p.t(112, y, v, SB, 12, key=k)
        y += 17
    p.t(24, y, "Address", S, 11, c=GREY)
    p.t(112, y, "7031 Nowhere Creek Ave NE", SB, 12, key="ADDRESS")
    x = p.t(112, y + 14, "Ellensburg", SB, 12, key="CITY_IN_ADDRESS")
    x = p.t(x + 4, y + 14, "WA", SB, 12, key="STATE_IN_ADDRESS")
    p.t(x + 6, y + 14, "98999", SB, 12, key="ZIP_CODE_IN_ADDRESS")
    y += 34
    x = 24
    for l, v in (("Sex", "M"), ("Height", "5-11"), ("Weight", "182"), ("Eyes", "BRO")):
        x = p.t(p.t(x, y, l, S, 11, c=GREY) + 5, y, v, SB, 12) + 22
    p.t(252, 296, "SPECIMEN", SB, 36, "c", HexColor("#8a8a8a"))
    p.t(252, 316, "Invented person, made for testing. Not valid as identification or for driving.", SI, 9.5, "c")
    p.save()


if __name__ == "__main__":
    for sub_ in ("pdf", "truth"):
        (OUT / sub_).mkdir(parents=True, exist_ok=True)
    for make in (law, garage, electric, caterer, canadian, online, taxi, pharmacy, printing, vet, georgia, washington):
        make()
    print("\n".join(PROBLEMS) if PROBLEMS else "no problems")
    sys.exit(bool(PROBLEMS))
