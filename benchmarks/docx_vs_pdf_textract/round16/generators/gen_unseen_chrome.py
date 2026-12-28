#!/usr/bin/env python3
"""Six invented office documents as HTML (printed to PDF by Chrome), each with its truth file.

Every helper of Doc returns the HTML and records the same data in the truth, in document order.
A table that runs over two pages is written as two <table> elements with a forced page break and a repeated header row.
"""
import html
import json
from pathlib import Path

R = Path(__file__).resolve().parents[1]


def esc(s):
    return html.escape(s, quote=False).replace("\n", "<br>")


def flat(s):
    return " ".join(s.split())


class Cell:
    def __init__(self, text="", rs=1, cs=1, cls="", box=None):
        self.text, self.rs, self.cs, self.cls, self.box = text, rs, cs, cls, box


class Doc:
    def __init__(self, name, css, lang="en"):
        self.name, self.css, self.lang = name, css, lang
        self.t = {"document": name + ".html", "headings": [], "list_items": [], "tables": [], "checkboxes": [],
                  "fields": []}

    def h(self, text, level=1):
        self.t["headings"].append({"text": flat(text), "level": level})
        return f"<h{level + 1}>{esc(text)}</h{level + 1}>\n"

    def field(self, key, value, cls=""):
        self.t["fields"].append({"key": key, "value": flat(value), "kind": "text"})
        return f'<div class="f {cls}"><span class="k">{esc(key)}</span> <span class="v">{esc(value)}</span></div>\n'

    def blank(self, key, cls=""):
        self.t["fields"].append({"key": key, "value": "", "kind": "blank"})
        return f'<div class="f {cls}"><span class="k">{esc(key)}</span> <span class="b"></span></div>\n'

    def _box(self, checked, in_table):
        self.t["checkboxes"].append({"checked": checked, "in_table": in_table, "kind": "input"})
        return f'<input type="checkbox"{" checked" if checked else ""}>'

    def check(self, text, checked=False):
        self.t["fields"].append({"key": flat(text), "value": "SELECTED" if checked else "NOT_SELECTED",
                                 "kind": "checkbox"})
        return f'<label>{self._box(checked, False)} <span>{esc(text)}</span></label>\n'

    def items(self, items, style=None):
        """items: str, or (str, sub_items, sub_style). style: None = bullet, "1." = decimal, "a)" = letters."""
        tag = "ul" if style is None else "ol"
        out = []
        for n, it in enumerate(items):
            text, sub, sub_style = it if isinstance(it, tuple) else (it, None, None)
            label = {None: None, "1.": f"{n + 1}.", "a)": f"{chr(97 + n)})"}[style]
            self.t["list_items"].append({"text": flat(text), "label": label})
            out.append(f"<li>{esc(text)}{self.items(sub, sub_style) if sub else ''}</li>")
        return f'<{tag} class="{"letters" if style == "a)" else ""}">' + "\n".join(out) + f"</{tag}>\n"

    def table(self, rows, header_rows=1, cls="", align="", caption=None, widths=None):
        """align: one letter per column (l, r, c). A row is a list of str / Cell, covered places left out."""
        grid, merges, taken, body = [], [], set(), []
        n_cols = sum(c.cs if isinstance(c, Cell) else 1 for c in rows[0])
        for r, row in enumerate(rows):
            line, tds, col, row_cls = [None] * n_cols, [], 0, ""
            for c in row:
                c = c if isinstance(c, Cell) else Cell(c)
                while (r, col) in taken:
                    col += 1
                for i in range(r, r + c.rs):
                    for j in range(col, col + c.cs):
                        taken.add((i, j))
                if c.rs > 1 or c.cs > 1:
                    merges.append([r, col, c.rs, c.cs])
                line[col] = flat(c.text)
                tag = "th" if r < header_rows else "td"
                a = align[col] if col < len(align) else "l"
                if c.cs > 1:
                    a = "c" if r < header_rows else "r"
                inner = esc(c.text) if c.box is None else self._box(c.box, True)
                span = (f' rowspan="{c.rs}"' if c.rs > 1 else "") + (f' colspan="{c.cs}"' if c.cs > 1 else "")
                tds.append(f'<{tag}{span} class="{a} {c.cls}">{inner}</{tag}>')
                if c.cls.startswith("row-"):
                    row_cls = c.cls
                col += c.cs
            assert all((r, j) in taken for j in range(n_cols)), (self.name, r)
            grid.append(line)
            body.append(f'<tr class="{row_cls}">' + "".join(tds) + "</tr>")
        self.t["tables"].append({"caption": caption, "header_rows": header_rows, "cells": grid, "merges": merges})
        cap = f"<caption>{esc(caption)}</caption>" if caption else ""
        cg = "<colgroup>" + "".join(f'<col style="width:{w}%">' for w in widths) + "</colgroup>" if widths else ""
        head = f"<thead>{''.join(body[:header_rows])}</thead>" if header_rows else ""
        return f'<table class="{cls}">{cap}{cg}{head}<tbody>\n' + "\n".join(body[header_rows:]) + "</tbody></table>\n"

    def write(self, body):
        base = """*{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0} table{border-collapse:collapse;width:100%;break-inside:avoid}
h1,h2,h3{break-after:avoid} li{break-inside:avoid} .l{text-align:left}.r{text-align:right}.c{text-align:center}
@counter-style letters{system:extends lower-alpha;suffix:") "} ol.letters{list-style:letters}
"""
        (R / "documents").mkdir(exist_ok=True)
        (R / "truth").mkdir(exist_ok=True)
        (R / "documents" / f"{self.name}.html").write_text(
            f'<!DOCTYPE html>\n<html lang="{self.lang}"><head><meta charset="utf-8"><title>{self.name}</title>\n'
            f"<style>\n{base}{self.css}</style></head>\n<body>\n{body}</body></html>\n", encoding="utf-8")
        (R / "truth" / f"{self.name}.truth.json").write_text(
            json.dumps(self.t, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def p(text, cls=""):
    return f'<p class="{cls}">{esc(text)}</p>\n'


def div(cls, *parts):
    return f'<div class="{cls}">' + "".join(parts) + "</div>\n"


NEW_PAGE = '<div style="break-before:page"></div>\n'


# ---------------------------------------------------------------- 1. clinic intake form
def clinic():
    d = Doc("u16c_clinic_patient_intake", """
@page{size:Letter;margin:15mm 16mm 17mm;
 @bottom-left{content:"Form PI-04, revised March 2026";font:7.5pt Verdana;color:#555}
 @bottom-right{content:"Page " counter(page) " of " counter(pages);font:7.5pt Verdana;color:#555}}
body{font:8.8pt/1.4 Verdana,sans-serif;color:#111}
.head{display:flex;justify-content:space-between;border-bottom:2pt solid #1d6b72;padding-bottom:6pt}
.name{font-size:13pt;font-weight:bold;color:#1d6b72}.addr{font-size:7.8pt;text-align:right}
h1{font-size:15pt;margin:12pt 0 3pt}h2{font-size:10pt;background:#dcecee;padding:3pt 6pt;margin:13pt 0 7pt}
p{margin:4pt 0 6pt}.g2{display:grid;grid-template-columns:1fr 1fr;gap:8pt 20pt}.wide{grid-column:span 2}
.f{display:flex;align-items:flex-end}.k{white-space:nowrap;margin-right:5pt}.v{font-weight:bold}
.addr .f{justify-content:flex-end}.addr .v{font-weight:normal}
.b{flex:1;border-bottom:.7pt solid #333;height:13pt}.q{margin:8pt 0 3pt}
.opts{display:flex;flex-wrap:wrap;gap:4pt 20pt;margin:3pt 0 4pt}
label{display:inline-flex;align-items:center;gap:4pt}input{width:10pt;height:10pt;margin:0;accent-color:#1d6b72}
table{margin:5pt 0}th,td{border:.6pt solid #777;padding:3.5pt 6pt}th{background:#eef5f5}.meds td{height:19pt}
.sign{margin-top:15pt;row-gap:16pt}ol{padding-left:18pt;margin:4pt 0}li{margin:3pt 0}
""")
    X = lambda v: Cell(box=v)
    conds = [("Asthma or other lung disease", 0, 1), ("Diabetes", 0, 1), ("High blood pressure", 1, 1),
             ("Heart disease or stroke", 0, 0), ("Thyroid problems", 0, 0), ("Kidney disease", 0, 0),
             ("Depression or anxiety", 1, 0), ("Cancer (any type)", 0, 1)]
    d.write(
        div("head", div("name", "Harrow Lane Family Clinic"),
            div("addr", "<div>220 Harrow Lane, Suite 4, Pellston Falls</div>", d.field("Phone:", "(555) 555-0142"),
                d.field("Fax:", "(555) 555-0143")))
        + d.h("New Patient Intake Form", 0)
        + p("Details from your telephone booking are already printed. Please complete the rest in black ink and hand "
            "the form to the front desk at least 15 minutes before your appointment.")
        + d.h("1. Patient details")
        + div("g2", d.field("Full name:", "Rosalind T. Averley"), d.field("Date of birth:", "04/17/1979"),
              d.blank("Home address:", "wide"), d.blank("City:"), d.blank("ZIP code:"),
              d.field("Mobile phone:", "(555) 555-0178"), d.blank("Email:"),
              d.blank("Occupation:"), d.blank("Preferred pharmacy:"))
        + p("How may we contact you about appointments?", "q")
        + div("opts", d.check("Text message", True), d.check("Phone call"), d.check("Email", True),
              d.check("Letter by post"))
        + d.h("2. Emergency contact")
        + div("g2", d.blank("Contact name:"), d.blank("Relationship:"), d.blank("Daytime phone:"),
              d.blank("Evening phone:"))
        + d.h("3. Insurance")
        + div("opts", d.check("Private insurance", True), d.check("Employer plan"), d.check("Self-pay"))
        + div("g2", d.field("Insurer:", "Northfield Mutual Health"), d.blank("Member ID:"),
              d.blank("Group number:"), d.blank("Policy holder, if not you:"))
        + d.h("4. Reason for today's visit")
        + div("opts", d.check("Annual check-up"), d.check("New problem", True), d.check("Follow-up"),
              d.check("Vaccination"), d.check("Prescription renewal", True))
        + div("g2", d.blank("Describe the problem:", "wide"), d.blank("When did it start?", "wide"))
        + NEW_PAGE
        + d.h("5. Medical history")
        + p("Mark every condition that applies to you or to a parent, brother or sister.")
        + d.table([["Condition", "You", "Family"]] + [[n, X(bool(a)), X(bool(b))] for n, a, b in conds],
                  align="lcc", widths=[64, 18, 18])
        + d.h("6. Current medicines")
        + p("Include vitamins and anything you buy without a prescription.")
        + d.table([["Medicine", "Dose", "How often", "Prescribed by"],
                   ["Lisinopril", "10 mg", "Once a day", "Dr. Imre Castell"]]
                  + [["", "", "", ""]] * 3, cls="meds", widths=[32, 16, 22, 30])
        + d.h("7. Allergies and lifestyle")
        + div("g2", d.blank("Medicine allergies:", "wide"), d.blank("Food or other allergies:", "wide"))
        + p("Do you use tobacco?", "q")
        + div("opts", d.check("Never", True), d.check("In the past"), d.check("Every day"))
        + p("How often do you exercise?", "q")
        + div("opts", d.check("Rarely"), d.check("1 or 2 days a week", True), d.check("3 or more days a week"))
        + d.h("8. Consent")
        + d.items(["I confirm that the information on this form is correct to the best of my knowledge.",
                   "I agree that the clinic may share my records with other providers who treat me.",
                   "I understand that I must pay any charge that my insurer does not cover.",
                   "I have been offered a copy of the clinic's privacy notice."], "1.")
        + div("g2 sign", d.blank("Patient signature:"), d.blank("Date:"), d.blank("Guardian signature, if under 18:"),
              d.blank("Received by:")))


# ---------------------------------------------------------------- 2. fund fact sheet
def fund():
    d = Doc("u16c_fund_factsheet", """
@page{size:A4;margin:13mm 14mm 16mm;
 @bottom-left{content:"Calder Ridge Global Smaller Companies Fund";font:7pt Arial;color:#666}
 @bottom-right{content:counter(page) "/" counter(pages);font:7pt Arial;color:#666}}
body{font:8.4pt/1.42 Arial,sans-serif;color:#222}
.band{background:#23304f;color:#fff;padding:12pt 14pt}.house{font-size:8.5pt;color:#d9c48a}
h1{font:bold 19pt/1.15 Georgia,serif;margin:4pt 0 5pt}.band .sub{font-size:8.5pt;margin:0}
.cols{display:grid;grid-template-columns:62mm 1fr;gap:16pt;margin-top:11pt}
.two{display:grid;grid-template-columns:1fr 1fr;gap:20pt;margin-top:4pt}
h2{font:bold 11.5pt Georgia,serif;color:#23304f;margin:11pt 0 4pt;border-bottom:.8pt solid #b89a4a;padding-bottom:2pt}
.cols h2:first-child,.two h2:first-child{margin-top:0}
.f{display:flex;justify-content:space-between;gap:8pt;padding:2.4pt 0}.k{color:#555}.v{font-weight:bold;text-align:right}
th,td{padding:3pt 4pt;border-bottom:.5pt solid #c9ced8}
th{color:#23304f;border-bottom:1pt solid #23304f;vertical-align:bottom}
caption{caption-side:top;text-align:left;font-weight:bold;padding:5pt 0 3pt}
.shade tbody tr:nth-child(odd) td{background:#f1f3f7}.row-tot{font-weight:bold}
p{margin:0 0 6pt}.small{font-size:6.9pt;line-height:1.4;color:#444;column-count:2;column-gap:18pt}
ul{padding-left:13pt;margin:3pt 0}li{margin:2.5pt 0}table{margin-bottom:7pt}
""", "en-GB")
    hold = [("Tessaline Instruments", "Industrials", 3.4), ("Orbeck Dental Supply", "Health care", 3.1),
            ("Mirafjord Seafoods", "Consumer staples", 2.9), ("Quillon Software", "Technology", 2.8),
            ("Hanazono Precision", "Industrials", 2.6), ("Vantry Logistics", "Industrials", 2.5),
            ("Pellworth Homes", "Consumer discretionary", 2.3), ("Sable Creek Bancorp", "Financials", 2.2),
            ("Lumenor Optics", "Technology", 2.1), ("Adria Packaging", "Materials", 2.0)]
    sect = [("Industrials", 24.6, 19.8), ("Technology", 18.3, 14.1), ("Health care", 14.9, 11.6),
            ("Consumer discretionary", 12.2, 13.5), ("Financials", 11.0, 15.2), ("Consumer staples", 7.4, 5.3),
            ("Materials", 6.1, 7.9), ("Real estate", 2.8, 8.4), ("Energy", 0.0, 4.2)]
    reg = [("North America", 48.7), ("Europe excluding UK", 19.5), ("Japan", 12.3), ("United Kingdom", 9.8),
           ("Asia Pacific excluding Japan", 7.0)]
    f1 = lambda x: f"{x:.1f}"
    cash = 100 - sum(s[1] for s in sect)
    assert abs(cash - (100 - sum(r[1] for r in reg))) < 1e-6 and abs(sum(s[2] for s in sect) - 100) < 1e-6, cash
    d.write(
        div("band", div("house", "Calder Ridge Asset Management"), d.h("Global Smaller Companies Fund", 0),
            p("Monthly fact sheet, B accumulation shares in GBP, data as at 30 November 2026", "sub"))
        + '<div class="cols"><div>'
        + d.h("Key facts")
        + d.field("Launch date", "14 May 2015") + d.field("Fund size", "GBP 412.6 million")
        + d.field("Number of holdings", "78") + d.field("Share price", "284.17p")
        + d.field("Benchmark", "Meridian World Small Cap Index") + d.field("Domicile", "Ireland")
        + d.field("Dealing", "Daily, 12:00 Dublin time") + d.field("Risk indicator", "5 out of 7")
        + d.field("Fund managers", "Ingrid Solvay\nTobias Renwick")
        + d.h("Charges")
        + d.field("Initial charge", "None") + d.field("Ongoing charge", "0.89% a year")
        + d.field("Performance fee", "None") + d.field("Transaction costs", "0.14% a year")
        + "</div><div>"
        + d.h("Investment objective")
        + p("The fund aims to grow the value of your investment over at least five years by holding shares in smaller "
            "companies anywhere in the world. The managers look for businesses with little debt, a leading place in a "
            "narrow market and owners who think in decades.")
        + d.h("Performance")
        + d.table([["", "1 month", "3 months", "1 year", "3 years", "5 years"],
                   ["Fund", "1.8", "4.2", "11.6", "27.9", "46.3"],
                   ["Benchmark", "1.5", "3.7", "10.1", "24.4", "41.8"],
                   ["Difference", "0.3", "0.5", "1.5", "3.5", "4.5"]], align="lrrrrr",
                  caption="Total return to 30 November 2026, %")
        + d.table([["12 months to November", "2022", "2023", "2024", "2025", "2026"],
                   ["Fund", "9.4", "4.6", "8.8", "5.3", "11.6"],
                   ["Benchmark", "10.6", "3.1", "7.5", "5.1", "10.1"]], align="lrrrrr",
                  caption="Discrete yearly return, %")
        + p("Past performance is not a guide to future returns. Figures are net of the ongoing charge.")
        + d.h("Managers' comment")
        + p("Smaller companies had a good November as borrowing costs eased. Tessaline Instruments rose after it won a "
            "nine-year contract to supply rail sensors, and Mirafjord Seafoods reported record harvests. Pellworth "
            "Homes was the weakest holding because spring reservations were slower than planned.")
        + p("We added one new holding, Adria Packaging, and sold the last of our shares in a Canadian drilling firm. "
            "The fund now has no energy holdings.")
        + "</div></div>" + NEW_PAGE
        + '<div class="two"><div>'
        + d.h("Ten largest holdings")
        + d.table([["Company", "Sector", "Weight %"]] + [[a, b, f1(c)] for a, b, c in hold]
                  + [[Cell("Total of ten largest", cs=2, cls="row-tot"), f1(sum(h[2] for h in hold))]],
                  align="llr", cls="shade", widths=[42, 38, 20])
        + d.h("Regions")
        + d.table([["Region", "Fund %"]] + [[a, f1(b)] for a, b in reg] + [["Cash", f1(cash)]], align="lr",
                  cls="shade")
        + "</div><div>"
        + d.h("Sectors")
        + d.table([["Sector", "Fund %", "Index %", "Active %"]]
                  + [[a, f1(b), f1(c), f"{b - c:+.1f}"] for a, b, c in sect]
                  + [["Cash", f1(cash), "0.0", f"{cash:+.1f}"]], align="lrrr", widths=[43, 19, 19, 19])
        + d.h("Share classes")
        + d.table([["Class", "Currency", "Minimum", "Ongoing charge"], ["A income", "GBP", "1,000", "1.64%"],
                   ["B accumulation", "GBP", "50,000", "0.89%"], ["B accumulation", "EUR", "50,000", "0.89%"],
                   ["I accumulation", "USD", "5,000,000", "0.71%"]], align="llrr")
        + "</div></div>"
        + d.h("Main risks")
        + d.items(["Shares in smaller companies can be hard to sell quickly, and their prices move more than those of "
                   "large companies.",
                   "The fund holds assets in many currencies, so exchange rates can lower the value of your investment.",
                   "The managers may use derivatives to reduce risk, but these may not work as planned.",
                   "You may get back less than you invested."])
        + d.h("How to invest")
        + p("Send an application form to the administrator before the dealing cut-off, or buy through your usual "
            "platform. Our client desk is open from 09:00 to 17:00 on every Dublin business day.")
        + div("two", d.field("Telephone", "+353 1 555 0136"), d.field("Email", "clients@calderridge.example"))
        + d.h("Important information")
        + p("This document is for information only and is not advice or an offer to sell shares. Please read the "
            "prospectus and the key information document before you invest. Both are free from the administrator. "
            "Holdings change and are shown only as an example of how the fund is managed. Sector and region weights are "
            "taken from the records of the administrator and may not add up exactly because of rounding. Tax treatment "
            "depends on your own circumstances and may change. If you are not sure whether an investment is suitable "
            "for you, speak to a financial adviser. The benchmark is shown for comparison and the managers are free to "
            "hold companies that are not part of it.", "small"))


# ---------------------------------------------------------------- 3. software licence quotation
def quote():
    d = Doc("u16c_software_licence_quotation", """
@page{size:A4;margin:18mm 18mm 20mm;
 @bottom-left{content:"Brightmoor Systems Ltd, 8 Tannery Wharf, Oakhampton";font:7.5pt Arial;color:#777}
 @bottom-right{content:"Page " counter(page) " of " counter(pages);font:7.5pt Arial;color:#777}
 @top-right{content:"Quotation Q-26-1187";font:8pt Arial;color:#777}}
@page:first{@top-right{content:""}}
body{font:9.6pt/1.45 Arial,sans-serif;color:#1b1b1b}
.top{display:flex;justify-content:space-between;align-items:flex-start}
.logo{font-size:17pt;font-weight:bold;color:#c2410c}
.tag{font-size:8pt;color:#666}h1{font-size:22pt;font-weight:normal;margin:0;text-align:right}
.meta{display:grid;grid-template-columns:1fr 74mm;gap:20pt;margin:18pt 0 12pt}
.meta .f{display:grid;grid-template-columns:28mm 1fr}.meta .f.stack{display:block}.stack .v{display:block}
.k{font-weight:bold}
h2{font-size:11.5pt;color:#c2410c;margin:15pt 0 5pt}p{margin:0 0 7pt}
th{background:#3b3b3b;color:#fff;font-size:8.8pt;padding:5pt 6pt}
td{padding:5pt 6pt;border-bottom:.6pt solid #bbb;vertical-align:top}
tr.row-sum td{border-bottom:0;padding:3.5pt 6pt}
tr.row-total td{font-weight:bold;font-size:11pt;border-top:1.2pt solid #1b1b1b;border-bottom:1.2pt solid #1b1b1b}
ol,ul{padding-left:18pt;margin:4pt 0}li{margin:4pt 0}ol.letters{margin:2pt 0}
.acc{border:.8pt solid #888;padding:10pt 12pt;margin-top:14pt;break-inside:avoid}.acc h2{margin-top:0}
.acc .g{display:grid;grid-template-columns:1fr 1fr;gap:15pt 20pt;margin-top:12pt}
.acc .f{display:flex;align-items:flex-end;gap:5pt}.acc .k{font-weight:normal}
.b{flex:1;border-bottom:.7pt solid #333;height:13pt}
""", "en-GB")
    m = lambda x: f"{x:,.2f}"
    lines = [("BM-CORE-50", "Stockroom Core server licence, up to 50 named users, 12 months", 1, 6480.00, 0),
             ("BM-USER-10", "Additional named users, pack of 10, 12 months", 3, 940.00, 10),
             ("BM-SCAN", "Handheld scanner module, licensed for each device", 24, 58.50, 10),
             ("BM-EDI", "Supplier message gateway with two trading partners included", 1, 1750.00, 0),
             ("BM-SUP-P", "Priority support, weekdays 07:00 to 19:00, four-hour response", 1, 1295.00, 0)]
    rows, sub = [["Item", "Description", "Qty", "Unit price", "Disc. %", "Amount GBP"]], 0
    for code, desc, q, u, disc in lines:
        a = round(q * u * (100 - disc) / 100, 2)
        sub += a
        rows.append([code, desc, str(q), m(u), str(disc) if disc else "", m(a)])
    loyal = round(sub * .05, 2)
    net = sub - loyal
    vat = round(net * .2, 2)
    S = lambda label, v, cls="row-sum": [Cell(label, cs=5, cls=cls), m(v)]
    rows += [S("Subtotal", sub), S("Renewal discount 5%", -loyal), S("Net amount", net), S("VAT 20%", vat),
             S("Total due GBP", net + vat, "row-total")]
    serv = [("Installation and data import", "2 days", 780.00), ("Administrator training, on site", "1 day", 720.00),
            ("Label printer set-up", "0.5 day", 390.00)]
    d.write(
        div("top", "<div>", div("logo", "Brightmoor Systems"), div("tag", "Stock control software for busy warehouses"),
            "</div>", d.h("Quotation", 0))
        + div("meta", d.field("Prepared for", "Ms Odette Farrant\nFenwick and Rowe Trade Supplies\n"
                              "Unit 12, Cobble Mill Estate\nLower Stanbridge ZZ4 7QX", "stack"),
              "<div>" + d.field("Quote no:", "Q-26-1187") + d.field("Date:", "9 December 2026")
              + d.field("Valid until:", "31 January 2027") + d.field("Customer ref:", "FR/IT/0452")
              + d.field("Contact:", "Callum Whitlock") + d.field("Telephone:", "01632 960 418") + "</div>")
        + p("Thank you for asking us to renew and extend your Stockroom licences. The prices below cover the twelve "
            "months from 1 February 2027 for your sites at Lower Stanbridge and Marsh End.")
        + d.h("Licences and support")
        + d.table(rows, align="llrrrr", widths=[15, 41, 7, 13, 9, 15])
        + d.h("Optional services")
        + p("These services are not part of the total above. Tell us which ones you need when you accept.")
        + d.table([["Service", "Effort", "Price GBP"]] + [[a, b, m(c)] for a, b, c in serv], align="llr",
                  widths=[60, 20, 20])
        + NEW_PAGE
        + d.h("Terms")
        + d.items(["Prices are in pounds sterling and hold until the date shown at the top of this quotation.",
                   "We send the invoice when you accept. Payment is due within 30 days of the invoice date.",
                   ("The licence allows you to:", ["install the server software on one live and one test machine;",
                                                   "move a named user licence to another employee once in any 30 days;",
                                                   "keep backup copies for your own use."], "a)"),
                   "You may not rent, resell or sublicense the software, or let a third party run it for you without "
                   "our written consent.",
                   "Licence keys are sent by email within two working days of payment and stop working 14 days after "
                   "the end of the term.",
                   "Support covers the current version and the version before it. Faults caused by changes that we did "
                   "not make are charged at our daily rate.",
                   "Either party may end the agreement at the end of the term by giving 60 days' notice in writing. "
                   "Fees already paid are not returned.",
                   "Our liability in any twelve months is limited to the fees you paid in that period."], "1.")
        + d.h("What we need from you")
        + d.items(["A purchase order that shows the quotation number",
                   "The names and work email addresses of the new users",
                   "The serial numbers of the 24 handheld scanners"])
        + div("acc", d.h("Acceptance"),
              p("We accept this quotation and its terms on behalf of the customer named on page 1."),
              div("g", d.blank("Name:"), d.blank("Job title:"), d.blank("Signature:"), d.blank("Date signed:"),
                  d.blank("Purchase order no:"))))


# ---------------------------------------------------------------- 4. apartment lease summary
def lease():
    d = Doc("u16c_apartment_lease_summary", """
@page{size:Letter;margin:22mm 25mm 22mm;
 @top-left{content:"Lease Summary, Apartment 3C";font:italic 9pt "Times New Roman"}
 @top-right{content:"Juniper Court Apartments";font:italic 9pt "Times New Roman"}
 @bottom-center{content:"- " counter(page) " -";font:9pt "Times New Roman"}}
body{font:11.2pt/1.38 "Times New Roman",serif;color:#000}
h1{font-size:18pt;text-align:center;margin:0 0 2pt}.sub{text-align:center;font-style:italic;margin:0 0 10pt}
h2{font-size:12.5pt;margin:15pt 0 5pt;border-bottom:.6pt solid #000}p{margin:0 0 7pt}
.f{display:grid;grid-template-columns:52mm 1fr;padding:1.8pt 0}.k{font-weight:bold}
.opts{display:grid;grid-template-columns:repeat(3,1fr);gap:4pt 10pt;margin:4pt 0 6pt}
label{display:flex;align-items:center;gap:5pt}input{margin:0;width:10.5pt;height:10.5pt;accent-color:#222}
th,td{border:.6pt solid #000;padding:3pt 7pt}th{font-weight:bold}table{margin:6pt 0 8pt}
ul{padding-left:18pt;margin:4pt 0}li{margin:2.5pt 0}
.sg{display:grid;grid-template-columns:1.7fr 1fr;gap:17pt 22pt;margin-top:17pt;break-inside:avoid}
.sg .f{display:flex;align-items:flex-end;gap:5pt;padding:0}
.sg .k{font-weight:normal}.b{flex:1;border-bottom:.7pt solid #000;height:14pt}
""")
    d.write(
        d.h("Residential Lease Summary", 0)
        + p("This summary is given for convenience. If it differs from the signed lease, the lease applies.", "sub")
        + d.h("Parties and Premises")
        + d.field("Landlord", "Juniper Court Holdings LLC") + d.field("Managing agent", "Dovetail Property Services")
        + d.field("Tenants", "Marguerite Okonjo-Bell and Stellan Bell")
        + d.field("Premises", "Apartment 3C, 1180 Juniper Court,\nEast Hallowell")
        + d.field("Description", "Two bedrooms, one bathroom, third floor, about 870 square feet")
        + d.field("Occupants", "Two adults and one child")
        + d.h("Term")
        + d.field("Start date", "February 1, 2027") + d.field("End date", "January 31, 2029")
        + d.field("Move-in time", "After 10:00 a.m.")
        + d.field("Renewal", "Month to month unless either party gives notice")
        + d.field("Notice to vacate", "60 days in writing")
        + d.h("Rent and Deposits")
        + d.field("Monthly rent", "$1,845.00 in the first year") + d.field("Due date", "First day of each month")
        + d.field("Late charge", "$75.00 if unpaid after the fifth day") + d.field("Security deposit", "$1,845.00")
        + d.field("Pet deposit", "$300.00") + d.field("Parking space", "No. 27, included in the rent")
        + p("The rent changes once during the term, as shown here.")
        + d.table([["Period", "Monthly rent", "Rent for the period"],
                   ["February 1, 2027 to January 31, 2028", "$1,845.00", f"${1845 * 12:,.2f}"],
                   ["February 1, 2028 to January 31, 2029", "$1,900.00", f"${1900 * 12:,.2f}"],
                   ["Total", "", f"${(1845 + 1900) * 12:,.2f}"]], align="lrr", widths=[50, 22, 28])
        + NEW_PAGE
        + d.h("Utilities and Services")
        + p("The landlord pays for the services marked below. The tenants pay for all others.")
        + div("opts", d.check("Water and sewer", True), d.check("Trash collection", True), d.check("Electricity"),
              d.check("Natural gas"), d.check("Heating", True), d.check("Internet"))
        + d.h("Rules in Brief")
        + d.items(["One cat is allowed. Other animals need written consent from the managing agent.",
                   "Smoking is not permitted in the apartment, on the balcony or in shared halls.",
                   "Quiet hours run from 10:00 p.m. to 7:00 a.m.",
                   "Tenants may hang pictures but may not paint walls or change locks without consent.",
                   "Subletting, including short stays booked online, is not allowed."])
        + d.h("Repairs and Access")
        + p("Report repairs to the managing agent by telephone or through the resident website. The agent will give at "
            "least 24 hours' notice before entering, except in an emergency such as a fire or a burst pipe.")
        + d.field("Repairs line", "(555) 555-0119") + d.field("After hours", "(555) 555-0120")
        + d.field("Email", "repairs@dovetailproperty.example")
        + d.h("Documents Received by the Tenants")
        + div("opts", d.check("Signed lease", True), d.check("House rules", True), d.check("Move-in checklist"),
              d.check("Parking permit"), d.check("Lead paint notice", True), d.check("Two sets of keys"))
        + d.h("Acknowledgment")
        + p("By signing, the tenants confirm that they have read this summary and received a copy of the full lease.")
        + div("sg", d.blank("Tenant:"), d.blank("Date:"), d.blank("Tenant:"), d.blank("Date:"),
              d.blank("For the landlord:"), d.blank("Date:")))


# ---------------------------------------------------------------- 5. sports club season report
def club():
    d = Doc("u16c_hockey_club_season_report", """
@page{size:A4;margin:19mm 17mm 18mm;
 @top-center{content:"Thornbeck Vale Hockey Club: Season Report 2025/26";font:8pt Georgia;color:#666}
 @bottom-right{content:"Page " counter(page);font:8pt Georgia;color:#666}}
@page:first{@top-center{content:""}}
body{font:9.8pt/1.45 Georgia,serif;color:#1c1c1c}
h1{font-size:23pt;color:#14532d;margin:0}
.by{color:#555;font-style:italic;margin:2pt 0 10pt;border-bottom:3pt double #14532d;padding-bottom:7pt}
h2{font-size:13pt;color:#14532d;margin:13pt 0 4pt}h3{font-size:10.5pt;margin:9pt 0 2pt}
.cols{column-count:2;column-gap:18pt}.cols h2:first-child{margin-top:0}p{margin:0 0 7pt}
th,td{padding:3.6pt 6pt;font-size:9pt}th{background:#14532d;color:#fff}td{border-bottom:.4pt solid #cfd8d2}
.zebra tbody tr:nth-child(even) td{background:#eef4f0}.next{break-before:page}
.plain th{background:none;color:#1c1c1c;border-top:1pt solid #1c1c1c;border-bottom:.6pt solid #1c1c1c}
.plain td{border:0}
.plain tbody tr:last-child td{border-top:.6pt solid #1c1c1c;border-bottom:1pt solid #1c1c1c;font-weight:bold}
caption{text-align:left;font-style:italic;padding-bottom:4pt}
.two{display:grid;grid-template-columns:1fr 1fr;gap:22pt}ul,ol{padding-left:17pt;margin:3pt 0}li{margin:3pt 0}
""", "en-GB")
    L, C, F = "League", "County Cup", "Friendly"
    ms = [("6 Sep 2025", "Millbrook Park", "H", F, 3, 3), ("13 Sep 2025", "Eastry Ladies", "A", F, 1, 2),
          ("20 Sep 2025", "Cressing Heath", "H", L, 4, 1), ("27 Sep 2025", "Ravensholt", "A", L, 2, 2),
          ("4 Oct 2025", "Old Lydians", "H", L, 3, 0), ("11 Oct 2025", "Port Fennick", "A", L, 0, 1),
          ("18 Oct 2025", "Great Tilling", "H", C, 5, 2), ("25 Oct 2025", "Amberley Mill", "H", L, 2, 1),
          ("1 Nov 2025", "Stowe Green", "A", L, 1, 3), ("8 Nov 2025", "Hatherwick", "H", L, 2, 2),
          ("15 Nov 2025", "Kingsmere", "A", C, 3, 1), ("22 Nov 2025", "Marlstone", "A", L, 4, 2),
          ("29 Nov 2025", "Burnt Ash", "H", L, 6, 0), ("6 Dec 2025", "Nether Combe", "A", L, 1, 1),
          ("13 Dec 2025", "Millbrook Park", "A", F, 2, 4), ("17 Jan 2026", "Cressing Heath", "A", L, 2, 0),
          ("24 Jan 2026", "Ravensholt", "H", L, 1, 2), ("31 Jan 2026", "Wexcombe United", "H", C, 2, 1),
          ("7 Feb 2026", "Old Lydians", "A", L, 3, 1), ("14 Feb 2026", "Port Fennick", "H", L, 2, 0),
          ("21 Feb 2026", "Amberley Mill", "A", L, 1, 1), ("28 Feb 2026", "Stowe Green", "H", L, 3, 2),
          ("7 Mar 2026", "Hatherwick", "A", L, 0, 2), ("14 Mar 2026", "Dunmarsh", "A", C, 1, 2),
          ("21 Mar 2026", "Marlstone", "H", L, 5, 1), ("28 Mar 2026", "Burnt Ash", "A", L, 4, 0),
          ("11 Apr 2026", "Nether Combe", "H", L, 3, 1)]
    head = ["Date", "Opponent", "Venue", "Competition", "Score", "Result"]
    res = lambda a, b: "Won" if a > b else "Lost" if a < b else "Drawn"
    rows = [[a, b, "Home" if v == "H" else "Away", c, f"{x}-{y}", res(x, y)] for a, b, v, c, x, y in ms]

    def summ(name, sel):
        r = [res(x[4], x[5]) for x in sel]
        return [name, str(len(sel)), str(r.count("Won")), str(r.count("Drawn")), str(r.count("Lost")),
                str(sum(x[4] for x in sel)), str(sum(x[5] for x in sel))]
    summary = [["Competition", "Played", "Won", "Drawn", "Lost", "For", "Against"]] + \
        [summ(k, [x for x in ms if x[3] == k]) for k in (L, C, F)] + [summ("All matches", ms)]
    lg = summary[1]
    goals = sum(x[4] for x in ms)
    sc = [("Philippa Garrow", 27, 19), ("Naomi Teale", 25, 13), ("Jess Ormandy", 22, 9), ("Freya Lindqvist", 26, 7)]
    sc_rows = [["Player", "Matches", "Goals"]] + [[a, str(b), str(c)] for a, b, c in sc] + \
        [["Other players", "", str(goals - sum(s[2] for s in sc))], ["Total", "", str(goals)]]
    cut = 13
    W = [17, 25, 12, 18, 12, 16]
    d.write(
        d.h("Season Report 2025/26", 0)
        + p("Thornbeck Vale Hockey Club, Women's First Team. Written by the club secretary for the annual meeting on "
            "19 May 2026.", "by")
        + div("cols", d.h("The season in short"),
              p(f"The first team won {lg[2]} of its {lg[1]} league matches and finished third in Division Two, two "
                "places higher than last year. We also reached the last eight of the County Cup for the first time "
                "since 2011."),
              p("The autumn was uneven. We lost at Port Fennick and Stowe Green, and a run of injuries left us with "
                "twelve fit players in early November. The winter break came at the right time."),
              p("From the middle of January the side looked much stronger. Naomi Teale moved into midfield, the defence "
                "stopped giving away short corners, and we lost only twice more in the league."),
              d.h("Coaching and training"),
              p("Head coach Bridget Sallow completed her second year. Training moved to Tuesday and Thursday evenings "
                "on the new pitch at Mill Road, and average attendance rose from 14 to 19 players."))
        + d.h("Record by competition")
        + d.table(summary, align="lrrrrrr", cls="plain", widths=[28, 12, 12, 12, 12, 12, 12])
        + d.h("Match results")
        + d.table([head] + rows[:cut], align="llllcl", cls="zebra", widths=W,
                  caption="First team results, our score first")
        + d.table([head] + rows[cut:], align="llllcl", cls="zebra next", widths=W)
        + '<div class="two"><div>'
        + d.h("Goal scorers")
        + d.table(sc_rows, align="lrr", cls="plain")
        + "</div><div>"
        + d.h("Awards")
        + d.items(["Player of the year: Philippa Garrow", "Players' player: Ruth Adeyinka",
                   "Most improved: Jess Ormandy", "Young player: Clemmie Voss",
                   "Service to the club: Harold Pym, for thirty years as groundsman"])
        + "</div></div>"
        + NEW_PAGE
        + d.h("Club matters")
        + d.h("Membership", 2)
        + p("The club has 214 members, up from 187 a year ago. Most of the growth is in the under-12 section, which now "
            "trains in two groups on Sunday mornings. We need three more parents who are willing to take the "
            "introductory umpiring course.")
        + d.h("Money", 2)
        + p("Income for the year was £31,460 and spending was £29,875, which leaves a surplus of £1,585. The main costs "
            "were pitch hire and new goalkeeping kit. The treasurer's full accounts will be sent out with the meeting "
            "papers.")
        + d.h("Volunteers", 2)
        + p("Our thanks go to the tea rota, the drivers of the two minibuses and everyone who helped to paint the "
            "pavilion in August.")
        + d.h("Plans for 2026/27")
        + d.items(["Enter a third women's team in the local league.", "Replace the floodlight timers before October.",
                   "Hold pre-season training from 10 August, with a trial match on 29 August.",
                   "Ask members to vote on a small rise in the annual subscription, from £120 to £128."], "1.")
        + d.h("Dates for the diary")
        + d.table([["Event", "Date", "Place"], ["Annual meeting", "19 May 2026, 19:30", "The pavilion, Mill Road"],
                   ["Summer mixed tournament", "20 June 2026, 10:00", "Mill Road pitches 1 and 2"],
                   ["Quiz night and auction", "4 July 2026, 19:00", "Thornbeck Village Hall"],
                   ["Pre-season training starts", "10 August 2026, 18:30", "Mill Road pitch 1"]],
                  cls="zebra", widths=[34, 30, 36]))


# ---------------------------------------------------------------- 6. product specification sheet
def pump():
    d = Doc("u16c_pump_specification_sheet", """
@page{size:Letter;margin:14mm 15mm 17mm;
 @bottom-left{content:"Document DS-3307 Rev. F";font:7.5pt "Courier New";color:#333}
 @bottom-center{content:"Specifications may change without notice";font:7.5pt Arial;color:#333}
 @bottom-right{content:"Sheet " counter(page) " of " counter(pages);font:7.5pt "Courier New";color:#333}}
body{font:9pt/1.42 Arial,sans-serif;color:#111}
.bar{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:4pt solid #0b4a8f;padding-bottom:5pt}
.mk{font-size:12pt;font-weight:bold;color:#0b4a8f}.cat{font-size:8.5pt;color:#444}
h1{font-size:18pt;margin:11pt 0 2pt}.lead{font-size:10pt;margin:0 0 8pt;color:#333}
h2{font-size:11pt;color:#0b4a8f;margin:13pt 0 5pt}
.g{display:grid;grid-template-columns:1fr 1fr;gap:3pt 22pt;border:.7pt solid #9db4cf;background:#f5f8fc;padding:7pt 10pt;break-inside:avoid}
.low{margin-top:18pt}
.f{display:grid;grid-template-columns:33mm 1fr}.k{font-weight:bold}
th,td{border:.6pt solid #6d7f94;padding:3.4pt 5pt;vertical-align:middle}th{background:#dbe6f3;font-size:8.4pt}
td.m{font-family:"Courier New",monospace;font-weight:bold;font-size:8.8pt}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:22pt}ul,ol{padding-left:15pt;margin:3pt 0}li{margin:2.4pt 0}
ul ul{list-style:circle}p{margin:0 0 6pt}.note{font-size:7.8pt;color:#333;margin-top:4pt}
""")
    M = lambda s: Cell(s, cls="m")
    perf = [("KD-40", "120", "31.7", "46", "14.0", "0.75", "115", "9.6"),
            ("KD-55", "190", "50.2", "59", "18.0", "1.10", "115", "13.2"),
            ("KD-55H", "165", "43.6", "82", "25.0", "1.50", "230", "9.1"),
            ("KD-80", "340", "89.8", "66", "20.1", "2.20", "230", "13.8"),
            ("KD-80H", "290", "76.6", "98", "29.9", "3.00", "230", "18.4"),
            ("KD-100", "520", "137.4", "75", "22.9", "4.00", "460", "7.9")]
    d.write(
        div("bar", div("mk", "Kestrand Pump Works"), div("cat", "Drainage and dewatering"))
        + d.h("KD Series Submersible Drainage Pumps", 0)
        + p("Portable pumps for flooded basements, building sites and storm drains. They handle water with solids up to "
            "3/8 inch.", "lead")
        + div("g", d.field("Liquid temperature:", "32 to 104 °F"), d.field("Maximum depth:", "65 ft"),
              d.field("pH range:", "5 to 9"), d.field("Protection class:", "IP68"),
              d.field("Insulation class:", "F"), d.field("Cable length:", "33 ft, 50 ft on request"))
        + d.h("Performance")
        + d.table([[Cell("Model", rs=2), Cell("Maximum flow", cs=2), Cell("Maximum head", cs=2), Cell("Motor", cs=3)],
                   ["L/min", "gal/min", "ft", "m", "kW", "Volts", "Amps"]]
                  + [[M(r[0])] + list(r[1:]) for r in perf], header_rows=2, align="lrrrrrrr",
                  widths=[16, 12, 12, 12, 12, 12, 12, 12])
        + p("Values measured with clean water at 68 °F. Tolerance on flow and head is 5 percent.", "note")
        + '<div class="cols"><div>'
        + d.h("Construction")
        + d.items([("Hydraulic end", ["Semi-open impeller in high-chrome iron",
                                      "Wear plate can be adjusted from outside"], None),
                   ("Shaft seal", ["Double mechanical seal in an oil bath", "Upper faces carbon and ceramic",
                                   "Lower faces silicon carbide"], None),
                   ("Motor", ["Thermal switch in each winding", "Class F insulation"], None),
                   "Stainless steel handle and strainer"])
        + "</div><div>"
        + d.h("Installation")
        + d.items([("Before lowering the pump:", ["check the oil level;", "check that the impeller turns freely;",
                                                 "tie a rope to the handle."], "a)"),
                   "Connect the hose and tighten both clamps.",
                   ("After starting:", ["compare the current with the table above;",
                                        "stop at once if the pump runs dry."], "a)"),
                   "Rinse with clean water before storage."], "1.")
        + "</div></div>"
        + div("g low", d.field("Sales office:", "(555) 555-0164"), d.field("Email:", "sales@kestrandpumps.example"))
        + NEW_PAGE
        + d.h("Dimensions and weight")
        + d.table([[Cell("Model", rs=2), Cell("Dimensions, in", cs=3), Cell("Outlet", rs=2), Cell("Weight, lb", cs=2)],
                   ["Height", "Width", "Depth", "Net", "Shipping"],
                   [M("KD-40"), "15.2", "8.3", "7.1", "2 in NPT", "31", "36"],
                   [M("KD-55"), "17.0", "9.1", "7.9", "2 in NPT", "42", "48"],
                   [M("KD-55H"), "18.4", "9.1", "7.9", "2 in NPT", "46", "52"],
                   [M("KD-80"), "21.7", "11.4", "9.8", "3 in NPT", "75", "84"],
                   [M("KD-80H"), "23.2", "11.4", "9.8", "3 in NPT", "82", "91"],
                   [M("KD-100"), "26.5", "13.6", "12.0", "4 in flange", "128", "143"]], header_rows=2,
                  align="lrrrlrr", widths=[17, 13, 13, 13, 18, 13, 13])
        + d.h("Materials")
        + d.table([["Assembly", "Part", "Material", "Standard"],
                   [Cell("Pump end", rs=3), "Impeller", "High-chrome cast iron", "ASTM A532"],
                   ["Casing", "Ductile iron", "ASTM A536"], ["Strainer", "Stainless steel 304", "ASTM A240"],
                   [Cell("Motor end", rs=2), "Shaft", "Stainless steel 420", "ASTM A276"],
                   ["Housing", "Aluminum alloy, epoxy coated", "ASTM B26"],
                   [Cell("Seals", rs=2), "O-rings", "Nitrile rubber", "ASTM D2000"],
                   ["Seal faces", "Silicon carbide, carbon and ceramic", ""]], widths=[18, 20, 40, 22])
        + d.h("Accessories")
        + d.table([["Part no.", "Description", "Fits"],
                   [M("KA-1102"), "Float switch with 33 ft cable, for automatic start and stop", "All models"],
                   [M("KA-1120"), "Discharge hose, 2 in, 50 ft, with clamps", "KD-40, KD-55, KD-55H"],
                   [M("KA-1131"), "Discharge hose, 3 in, 50 ft, with clamps", "KD-80, KD-80H"],
                   [M("KA-1205"), "Seal and O-ring repair kit", "All models, state the size when ordering"]],
                  widths=[16, 52, 32])
        + d.h("Approvals and ordering")
        + d.items([("Every pump is tested before it leaves the factory:",
                    ["insulation test at 1,500 volts", "seal leak test with air at 29 psi",
                     "running test at three points on the curve"], None),
                   ("The order must state:", ["model and voltage", "cable length, if other than 33 ft"], None),
                   "The warranty is 24 months from the date of delivery and does not cover wear parts."]))


if __name__ == "__main__":
    for make in (clinic, fund, quote, lease, club, pump):
        make()
