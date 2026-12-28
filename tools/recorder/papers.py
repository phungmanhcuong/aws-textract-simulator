"""Invented papers for AnalyzeExpense, AnalyzeID and AnalyzeLending, with what they say.
PAPERS[name]() -> PDF bytes; SAYS[name] -> the true content. Every person, number and address is made up; the identity papers
are plain lists of labels and are marked SPECIMEN."""
from __future__ import annotations

import io

H = 792


class _Paper:
    def __init__(self, size=(612, H)):
        from reportlab.pdfgen import canvas
        self.buf, self.h = io.BytesIO(), size[1]
        self.c = canvas.Canvas(self.buf, pagesize=size, invariant=1)

    def text(self, x, y, s, size=10, bold=False, right=False, font=None):
        self.c.setFont(font or ("Helvetica-Bold" if bold else "Helvetica"), size)
        (self.c.drawRightString if right else self.c.drawString)(x, self.h - y, s)

    def line(self, x0, y0, x1, y1):
        self.c.line(x0, self.h - y0, x1, self.h - y1)

    def box(self, x, y, w, h):
        self.c.rect(x, self.h - y - h, w, h)

    def pdf(self) -> bytes:
        self.c.save()
        return self.buf.getvalue()


def receipt(shop, address, phone, date, rows, totals, method, number):
    p = _Paper((240, 420))
    for i, (s, size, bold) in enumerate(((shop, 13, True), (address, 8.5, False), (phone, 8.5, False))):
        p.c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        p.c.drawCentredString(120, 420 - 30 - 13 * i, s)
    p.text(16, 84, date, 9)
    p.text(224, 84, number, 9, right=True)
    p.line(16, 92, 224, 92)
    y = 108
    for qty, name, price in rows:
        p.text(16, y, f"{qty} {name}" if qty else name, 9)
        p.text(224, y, price, 9, right=True)
        y += 15
    p.line(16, y - 6, 224, y - 6)
    for name, price in totals:
        y += 8
        p.text(16, y, name, 10 if name.lower().startswith("total") else 9, name.lower().startswith("total"))
        p.text(224, y, price, 10 if name.lower().startswith("total") else 9, name.lower().startswith("total"), right=True)
        y += 8
    p.text(16, y + 16, method, 9)
    p.c.setFont("Helvetica", 9)
    p.c.drawCentredString(120, 420 - y - 44, "Thank you for your visit")
    return p.pdf()


def licence(kind, state, pairs, address):
    p = _Paper((360, 230))
    p.text(16, 24, state, 14, True)
    p.text(344, 24, kind, 11, True, right=True)
    p.text(16, 38, "SPECIMEN - NOT A REAL DOCUMENT", 7)
    p.box(16, 48, 80, 100)
    p.text(36, 100, "PHOTO", 9)
    y = 58
    for label, value in pairs:
        p.text(108, y, label, 7)
        p.text(160, y, value, 10, True)
        y += 14
    for i, a in enumerate(address):
        p.text(108, y + 13 * i, "8 ADD" if not i else "", 7)
        p.text(160, y + 13 * i, a, 10, True)
    return p.pdf()


def passport(pairs, mrz):
    p = _Paper((420, 300))
    p.text(16, 24, "PASSPORT", 14, True)
    p.text(404, 24, "UNITED STATES OF AMERICA", 11, True, right=True)
    p.text(16, 38, "SPECIMEN - NOT A REAL DOCUMENT", 7)
    p.box(16, 50, 90, 115)
    for i, (label, value) in enumerate(pairs):
        x, y = 120 + 150 * (i % 2), 58 + 32 * (i // 2)
        p.text(x, y, label, 7)
        p.text(x, y + 13, value, 10.5, True)
    for i, row in enumerate(mrz):
        p.text(16, 250 + 18 * i, row, 13.4, font="Courier")
    return p.pdf()


def boxes_form(title, sub, cells, year=None):
    """An official form: numbered boxes with a small label and a value."""
    p = _Paper()
    p.text(48, 60, title, 13, True)
    p.text(564, 60, sub, 9, right=True)
    if year:
        p.text(300, 60, year, 15, True)
    for x, y, w, h, label, value in cells:
        p.box(x, y, w, h)
        p.text(x + 4, y + 10, label, 7)
        for i, v in enumerate(value.split("\n")):
            p.text(x + 6, y + 24 + 12 * i, v, 10)
    return p.pdf()


def sheet(title, head, tables, foot=()):
    """A letter-size statement: heading lines, tables with a header row, closing lines."""
    p = _Paper()
    p.text(54, 62, title[0], 15, True)
    for i, t in enumerate(title[1:]):
        p.text(54, 78 + 13 * i, t, 9.5)
    y = 78 + 13 * len(title) + 8
    for i, (label, value) in enumerate(head):
        x = 54 if i % 2 == 0 else 320
        p.text(x, y, label, 9.5, True)
        p.text(x + 110, y, value, 9.5)
        y += 15 * (i % 2)
    y += 24
    for name, widths, rows in tables:
        p.text(54, y, name, 11.5, True)
        y += 8
        for r, row in enumerate(rows):
            x = 54
            for w, cell in zip(widths, row):
                p.box(x, y, w, 18)
                number = r and cell[:1] in "$-0123456789" and len(cell) < 14 and "/" not in cell
                p.text(x + (w - 5 if number else 5), y + 12.5, cell, 9, r == 0, right=bool(number))
                x += w
            y += 18
        y += 26
    for t in foot:
        p.text(54, y, t, 9.5)
        y += 14
    return p.pdf()


W2 = [(48, 80, 250, 36, "a Employee's social security number", "900-12-3456"), (298, 80, 266, 36, "b Employer identification number (EIN)", "00-1234567"),
      (48, 116, 250, 60, "c Employer's name, address, and ZIP code", "Fen Mill Ltd\n12 Water Street\nSpringfield, IL 62701"),
      (298, 116, 133, 30, "1 Wages, tips, other compensation", "68,450.00"), (431, 116, 133, 30, "2 Federal income tax withheld", "9,120.00"),
      (298, 146, 133, 30, "3 Social security wages", "68,450.00"), (431, 146, 133, 30, "4 Social security tax withheld", "4,243.90"),
      (298, 176, 133, 30, "5 Medicare wages and tips", "68,450.00"), (431, 176, 133, 30, "6 Medicare tax withheld", "992.53"),
      (48, 176, 250, 60, "e Employee's name and address", "Ida Moreau\n48 Harbor Lane\nSpringfield, IL 62704"),
      (298, 206, 133, 30, "15 State", "IL"), (431, 206, 133, 30, "16 State wages, tips, etc.", "68,450.00")]
INT = [(48, 80, 250, 60, "PAYER'S name, street address, city", "Harbor Savings Bank\n5 Quay Road\nSpringfield, IL 62701"),
       (298, 80, 266, 30, "1 Interest income", "$ 412.75"), (298, 110, 266, 30, "2 Early withdrawal penalty", "$ 0.00"),
       (48, 140, 125, 30, "PAYER'S TIN", "00-7654321"), (173, 140, 125, 30, "RECIPIENT'S TIN", "900-12-3456"),
       (48, 170, 250, 48, "RECIPIENT'S name", "Ida Moreau\n48 Harbor Lane"), (298, 140, 266, 30, "4 Federal income tax withheld", "$ 0.00")]
PAPERS = {
    "receipt_cafe": lambda: receipt("Harbor Lane Bakery", "48 Harbor Lane, Springfield, IL 62704", "(217) 555-0148", "05/04/2026 08:42",
                                    [("2", "Croissant", "7.00"), ("1", "Oat latte", "5.25"), ("1", "Rye bread", "6.80")],
                                    [("Subtotal", "19.05"), ("Tax 8%", "1.52"), ("Total", "$20.57")], "VISA ending 4412", "No. 10482"),
    "receipt_diner": lambda: receipt("Tom's Diner", "7 Mill Road, Fenton, MO 63026", "(636) 555-0133", "2026-06-11 19:05",
                                     [("", "Burger", "$14.00"), ("", "Fries", "$5.50"), ("", "Lemonade", "$4.25")],
                                     [("Subtotal", "$23.75"), ("Tax", "$2.02"), ("Tip", "$5.00"), ("TOTAL", "$30.77")], "CASH", "Check 77"),
    "receipt_tools": lambda: receipt("Ashby Hardware", "310 Main Street, Dover, DE 19901", "(302) 555-0119", "Mar 3, 2026",
                                     [("4", "Hinge brass 60mm", "11.96"), ("1", "Wood glue 500ml", "8.49")],
                                     [("Subtotal", "20.45"), ("Discount", "-2.00"), ("Total", "18.45")], "Debit card", "Receipt 5531"),
    "licence_oregon": lambda: licence("DRIVER LICENSE", "OREGON", [
        ("4d DL#", "A1234567"), ("4b EXP", "06/14/2031"), ("1 LN", "MOREAU"), ("2 FN", "IDA ROSE"), ("3 DOB", "06/14/1988"), ("4a ISS", "06/20/2023"),
        ("9 CLASS", "C"), ("15 SEX", "F")], ["48 HARBOR LANE", "PORTLAND, OR 97205"]),
    "licence_texas": lambda: licence("DRIVER LICENSE", "TEXAS", [
        ("4d DL", "20481132"), ("4b EXP", "11/02/2029"), ("1 LN", "ASHBY"), ("2 FN", "THOMAS LEE"), ("3 DOB", "11/02/1975"), ("4a ISS", "10/28/2021"),
        ("9 CLASS", "C"), ("12 REST", "A")], ["310 MAIN STREET", "AUSTIN, TX 78701"]),
    "licence_ohio": lambda: licence("IDENTIFICATION CARD", "OHIO", [
        ("4d ID NO", "RX518822"), ("4b EXP", "03/09/2028"), ("1 LN", "OKONJO"), ("2 FN", "DAVID"), ("3 DOB", "03/09/1994"), ("4a ISS", "03/15/2024")],
        ["7 MILL ROAD", "COLUMBUS, OH 43215"]),
    "passport": lambda: passport([
        ("Surname", "MOREAU"), ("Given Names", "IDA ROSE"), ("Passport No.", "590011223"), ("Nationality", "UNITED STATES OF AMERICA"),
        ("Date of birth", "14 JUN 1988"), ("Place of birth", "OREGON, U.S.A."), ("Date of issue", "02 FEB 2022"), ("Date of expiration", "01 FEB 2032"),
        ("Sex", "F"), ("Authority", "United States Department of State")],
        ["P<USAMOREAU<<IDA<ROSE<<<<<<<<<<<<<<<<<<<<<<<", "5900112235USA8806149F3202013<<<<<<<<<<<<<<04"]),
    "w2": lambda: boxes_form("Form W-2 Wage and Tax Statement", "Department of the Treasury - Internal Revenue Service", W2, "2025"),
    "form_1099_int": lambda: boxes_form("Form 1099-INT Interest Income", "Department of the Treasury - Internal Revenue Service", INT, "2025"),
    "payslip": lambda: sheet(("Fen Mill Ltd - Earnings Statement", "12 Water Street, Springfield, IL 62701"), [
        ("Employee:", "Ida Moreau"), ("Pay date:", "05/15/2026"), ("Employee ID:", "E-2207"), ("Pay period:", "05/01/2026 - 05/15/2026")], [
        ("Earnings", (160, 90, 90, 90), [("Description", "Hours", "Rate", "Current"), ("Regular pay", "80.00", "$35.00", "$2,800.00"),
                                         ("Overtime", "4.00", "$52.50", "$210.00")]),
        ("Deductions", (160, 90, 90), [("Description", "Current", "Year to date"), ("Federal tax", "$361.20", "$3,250.80"), ("Medicare", "$43.65", "$392.85")]),
        ("Totals", (160, 90, 90), [("", "Current", "Year to date"), ("Gross pay", "$3,010.00", "$27,090.00"), ("Net pay", "$2,605.15", "$23,446.35")])]),
    "bank_statement": lambda: sheet(("Harbor Savings Bank - Account Statement", "5 Quay Road, Springfield, IL 62701", "Statement period: May 1, 2026 to May 31, 2026"), [
        ("Account holder:", "Ida Moreau"), ("Account number:", "000 482 7719"), ("Beginning balance:", "$4,210.18"), ("Ending balance:", "$5,022.44")], [
        ("Transactions", (80, 220, 90, 90), [("Date", "Description", "Amount", "Balance"), ("05/02", "Rent", "-$1,450.00", "$2,760.18"),
                                             ("05/15", "Payroll Fen Mill Ltd", "$2,605.15", "$5,365.33"), ("05/21", "Groceries", "-$342.89", "$5,022.44")])]),
    "utility_bill": lambda: sheet(("Springfield Electric Company", "Customer service (217) 555-0100", "Electric bill"), [
        ("Account number:", "88-2201-7"), ("Bill date:", "05/28/2026"), ("Customer:", "Ida Moreau"), ("Due date:", "06/18/2026")], [
        ("Usage", (140, 90, 90, 90), [("Meter", "Previous", "Current", "kWh"), ("E-55120", "14,280", "14,915", "635")]),
        ("Charges", (230, 90), [("Description", "Amount"), ("Energy charge", "$76.20"), ("Delivery charge", "$21.40"), ("Total amount due", "$97.60")])]),
}
