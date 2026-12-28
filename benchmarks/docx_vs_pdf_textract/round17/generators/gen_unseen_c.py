#!/usr/bin/env python3
"""Six invented HTML documents (prefix u17c_) with their truth files, printed to PDF by tools/chrome_print.py.

Run with no arguments. Page breaks inside long tables are explicit (two <table> elements, header row repeated), so
the truth knows which rows are on which page. The truth is recorded by the same calls that write the HTML.
"""
import datetime as dt
import html
import json
import re
import subprocess
import sys
from pathlib import Path

R = Path(__file__).resolve().parent.parent
REPO = R.parents[2]
E = html.escape


class C:
    """One table cell: text, spans, css class, optional checkbox state in front of the text."""

    def __init__(self, text="", rs=1, cs=1, cls="", check=None):
        self.text, self.rs, self.cs, self.cls, self.check = str(text), rs, cs, cls, check


class Doc:
    def __init__(self, name, css, lang="en"):
        self.name, self.css, self.lang, self.out = name, css, lang, []
        self.t = {"document": f"{name}.html", "headings": [], "list_items": [], "tables": [], "checkboxes": [],
                  "fields": []}

    def raw(self, s):
        self.out.append(s)

    def p(self, text, cls=""):
        self.raw(f'<p class="{cls}">{E(text)}</p>')

    def h(self, text, level, tag=None):
        self.t["headings"].append({"text": text, "level": level})
        tag = tag or f"h{level + 1}"
        self.title = text if level == 0 else getattr(self, "title", text)
        self.raw(f"<{tag}>{E(text)}</{tag}>")

    def ul(self, items, cls=""):
        self.raw(f'<ul class="{cls}">')
        for i in items:
            self.t["list_items"].append({"text": i, "label": None})
            self.raw(f"<li>{E(i)}</li>")
        self.raw("</ul>")

    def ol(self, items, style="1.", start=1):
        """items: text or (text, [sub items]); sub items are lettered a) b) c)."""
        self.raw(f'<ol class="{ {"1.": "dec", "a)": "alpha", "1)": "decp"}[style] }" start="{start}">')
        for n, i in enumerate(items, start):
            text, subs = i if isinstance(i, tuple) else (i, [])
            label = {"1.": f"{n}.", "a)": f"{chr(96 + n)})", "1)": f"{n})"}[style]
            self.t["list_items"].append({"text": text, "label": label})
            self.raw(f"<li>{E(text)}")
            if subs:
                self.ol(subs, "a)")
            self.raw("</li>")
        self.raw("</ol>")

    def field(self, key, value="", cls=""):
        self.t["fields"].append({"key": key, "value": value, "kind": "text" if value else "blank"})
        self.raw(f'<div class="f {cls}"><span class="k">{E(key)}</span>'
                 f'<span class="v{"" if value else " blank"}">{E(value) or "&nbsp;"}</span></div>')

    def box(self, text, checked=False, cls=""):
        self.t["checkboxes"].append({"checked": checked, "in_table": False, "kind": "input"})
        self.t["fields"].append({"key": text, "value": "SELECTED" if checked else "NOT_SELECTED", "kind": "checkbox"})
        self.raw(f'<label class="cb {cls}"><input type="checkbox"{" checked" if checked else ""}> {E(text)}</label>')

    def table(self, head, body, cls="", widths=None, caption=None, splits=()):
        """head/body: rows of C or str, covered places left out. splits: body rows that start a new page."""
        cuts = [0, *splits, len(body)]
        for k in range(len(cuts) - 1):
            self._one(head, body[cuts[k]:cuts[k + 1]], cls + (" newpage" if k else ""), widths,
                      caption if k == 0 else None)

    def _one(self, head, body, cls, widths, caption):
        rows = [[c if isinstance(c, C) else C(c) for c in r] for r in head + body]
        ncol = sum(c.cs for c in rows[0])
        grid, merges = [["?"] * ncol for _ in rows], []
        self.raw(f'<table class="{cls}">')
        if caption:
            self.raw(f"<caption>{E(caption)}</caption>")
        if widths:
            self.raw("<colgroup>" + "".join(f'<col style="width:{w}%">' for w in widths) + "</colgroup>")
        for r, row in enumerate(rows):
            tag = "th" if r < len(head) else "td"
            self.raw(("<thead>" if head and r == 0 else "") + ("<tbody>" if r == len(head) else "") + "<tr>")
            for c in row:
                col = grid[r].index("?")
                for i in range(r, r + c.rs):
                    for j in range(col, col + c.cs):
                        assert grid[i][j] == "?", (self.name, r, col)
                        grid[i][j] = None
                grid[r][col] = c.text
                if c.rs > 1 or c.cs > 1:
                    merges.append([r, col, c.rs, c.cs])
                inner = E(c.text)
                if c.check is not None:
                    self.t["checkboxes"].append({"checked": c.check, "in_table": True, "kind": "input"})
                    inner = f'<input type="checkbox"{" checked" if c.check else ""}> {inner}'.strip()
                span = (f' rowspan="{c.rs}"' if c.rs > 1 else "") + (f' colspan="{c.cs}"' if c.cs > 1 else "")
                self.raw(f'<{tag}{span} class="{(c.cls + " c" + str(col)).strip()}">{inner}</{tag}>')
            assert "?" not in grid[r], (self.name, r, grid[r])
            self.raw("</tr>" + ("</thead>" if r == len(head) - 1 else ""))
        self.raw("</tbody></table>")
        self.t["tables"].append({"caption": caption, "header_rows": len(head), "cells": grid, "merges": merges})

    def write(self):
        base = """
*{box-sizing:border-box} html{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0} table{border-collapse:collapse;width:100%} tr{break-inside:avoid} .newpage{break-before:page}
h1,h2,h3,h4{break-after:avoid} th{text-align:left}
@counter-style alphap{system:extends lower-alpha;suffix:") "} @counter-style decp{system:extends decimal;suffix:") "}
ol.dec{list-style:decimal} ol.alpha{list-style:alphap} ol.decp{list-style:decp}
"""
        (R / "documents" / f"{self.name}.html").write_text(
            f'<!DOCTYPE html>\n<html lang="{self.lang}"><head><meta charset="utf-8"><title>{E(self.title)}</title>\n'
            f"<style>{base}{self.css}</style></head>\n<body>\n" + "\n".join(self.out) + "\n</body></html>\n",
            encoding="utf-8")
        (R / "truth" / f"{self.name}.truth.json").write_text(json.dumps(self.t, ensure_ascii=False, indent=1),
                                                             encoding="utf-8")
        return self.name


def itinerary():
    d = Doc("u17c_travel_itinerary", """
@page{size:Letter;margin:0.8in 0.8in 0.85in;
 @bottom-left{content:"Larkhaven Journeys - booking LJ-40718";font:8pt Georgia;color:#666}
 @bottom-right{content:"Page " counter(page) " of " counter(pages);font:8pt Georgia;color:#666}}
body{font:10.5pt/1.4 Georgia,serif;color:#222}
.lh{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:2pt solid #1f6f78;padding-bottom:6pt}
.lh .n{font-size:15pt;color:#1f6f78;letter-spacing:.5pt}.lh .a{font-size:8.5pt;text-align:right;color:#555}
h1{font-size:22pt;font-weight:normal;margin:16pt 0 6pt}h2{font-size:13pt;color:#1f6f78;margin:16pt 0 3pt}
.fs{display:grid;grid-template-columns:1fr 1fr;gap:3pt 24pt;margin:10pt 0 12pt}.k{color:#666;display:inline-block;width:105pt}
p{margin:4pt 0 7pt} .day{break-inside:avoid}
th{font-size:9pt;color:#1f6f78;border-bottom:1pt solid #1f6f78;padding:3pt 6pt 3pt 0}
td{border-bottom:.5pt solid #ccc;padding:4pt 6pt 4pt 0;vertical-align:top;font-size:10pt}
ul{margin:4pt 0 8pt;padding-left:18pt}li{margin:2pt 0}.sm{font-size:8pt;color:#555;line-height:1.35}
""")
    d.raw('<div class="lh"><div class="n">Larkhaven Journeys</div><div class="a">218 Alder Pier Road, Suite 4<br>'
          'Port Wexley, OR 97000<br>hello@larkhaven.example</div></div>')
    d.h("Northern Portugal by Rail and River", 0)
    d.raw('<div class="fs">')
    start = dt.date(2027, 5, 14)
    for k, v in [("Booking reference", "LJ-40718"), ("Travelers", "Odette and Karl Brennigan"),
                 ("Departure", f"{start:%B} {start.day}, 2027"), ("Return", "May 20, 2027"),
                 ("Trip designer", "Tamsin Okoro-Vale"), ("24-hour help line", "+1 555 0142")]:
        d.field(k, v)
    d.raw("</div>")
    d.p("Dear Odette and Karl, here is your final plan. Times are local. Items marked Included are already paid; "
        "everything else is a suggestion and you can change it on the day.")
    days = [
        ("Arrival in Porto", "Your driver waits in the arrivals hall with a sign showing your name.", [
            ("11:35", "Land at Porto airport", "Terminal arrivals level", "Own ticket"),
            ("12:30", "Private transfer to the hotel", "Casa do Miradouro Azul, room with river view", "Included"),
            ("16:00", "Walk through the old quarter with a local guide, about two hours", "Meet in the hotel lobby",
             "Included"),
            ("19:30", "Dinner, table for two", "Taberna da Lanterna", "Reserved")]),
        ("Porto at your own pace", "A free morning, then the cellars on the south bank.", [
            ("10:00", "Tile workshop: paint two tiles, which are fired and posted to you", "Oficina Pedra e Cal", "Included"),
            ("15:00", "Cellar visit and tasting of four ports", "Adega Velha Fontela", "Included")]),
        ("Train to the Douro valley", "Sit on the right-hand side of the train for the best views.", [
            ("09:10", "Taxi to the station", "Hotel front door", "Pay driver"),
            ("09:55", "Regional train, second class, seats not numbered", "Platform is shown 20 minutes before",
             "Included"),
            ("12:20", "Arrive; host collects you by car", "Pinhao station", "Included"),
            ("13:00", "Lunch on the terrace", "Quinta da Serra Mansa", "Included"),
            ("17:30", "Vineyard walk, easy, 3 km", "Quinta da Serra Mansa", "Included")]),
        ("On the river", "Bring a hat and a light jacket. There is little shade on deck.", [
            ("10:30", "Wooden boat, two hours, shared with up to ten guests", "Pinhao quay", "Included"),
            ("13:15", "Picnic basket from the quinta", "On board or at the quay", "Included"),
            ("20:00", "Four-course dinner with matched wines", "Quinta da Serra Mansa", "Included")]),
        ("Guimaraes and Braga", "A full day by car with your driver, Rui.", [
            ("08:45", "Leave the valley with luggage", "Quinta courtyard", "Included"),
            ("11:00", "Castle and palace, entry tickets in your wallet", "Guimaraes, upper town", "Included"),
            ("13:30", "Lunch stop", "Cafe Tres Oliveiras", "Pay locally"),
            ("15:30", "Hilltop sanctuary and gardens", "Braga", "Free entry"),
            ("18:00", "Check in for two nights", "Hotel Largo das Tilias, Braga", "Included")]),
        ("Coast or market", "Choose one on the day and tell reception by 9 am.", [
            ("10:00", "Option A: beach town by local bus, 50 minutes each way", "Bus stop opposite the hotel",
             "Pay driver"),
            ("10:00", "Option B: weekly market and cooking class", "Braga market hall", "$45 per person")]),
        ("Flight home", "", [
            ("07:15", "Private transfer to Porto airport, 55 minutes", "Hotel front door", "Included"),
            ("10:40", "Flight departs; bag drop closes at 09:40", "Terminal departures level", "Own ticket")]),
    ]
    for n, (title, intro, rows) in enumerate(days):
        day = start + dt.timedelta(n)
        d.raw('<div class="day">')
        d.h(f"Day {n + 1} - {day:%A}, {day:%B} {day.day}: {title}", 1)
        if intro:
            d.p(intro)
        d.table([["Time", "What", "Where", "Status"]], [list(r) for r in rows], widths=[10, 42, 32, 16])
        d.raw("</div>")
    d.raw('<div class="day">')
    d.h("Before you leave", 1)
    d.ul(["Check that both passports are valid until at least November 20, 2027.",
          "Print the train tickets or save them on your phone; there is no signal in parts of the valley.",
          "Tell us about food allergies by April 30 so that we can inform the hosts.",
          "Carry some cash in small notes for taxis, buses and tips."])
    d.p("Larkhaven Journeys arranges services as an agent for independent hosts and carriers. Train times can change "
        "at short notice. Cancellation terms are those in the booking conditions sent with your invoice.", "sm")
    d.raw("</div>")
    return d.write()


def m(cents):
    return f"{cents / 100:,.2f}"


def payroll():
    d = Doc("u17c_payroll_summary", """
@page{size:11in 8.5in;margin:0.6in 0.5in 0.65in;
 @top-left{content:"Merrowfield Linen Service, Inc.";font:8pt Arial;color:#333}
 @top-right{content:"CONFIDENTIAL - Payroll";font:bold 8pt Arial;color:#333}
 @bottom-left{content:"Report PR-210  Run 2027-07";font:7.5pt Arial}
 @bottom-center{content:"Page " counter(page) " of " counter(pages);font:7.5pt Arial}}
body{font:8.5pt/1.25 Arial,sans-serif}
h1{font-size:15pt;margin:2pt 0 6pt}h2{font-size:10.5pt;margin:14pt 0 4pt}
.fs{display:grid;grid-template-columns:repeat(4,auto);justify-content:space-between;border-top:1pt solid #000;padding:5pt 0;margin-bottom:5pt}
.k{font-weight:bold;margin-right:6pt}
.pay th{background:#2b3a55;color:#fff;border:.5pt solid #7c879b;padding:3pt 4pt;font-size:8pt;text-align:center}
.pay td{border:.5pt solid #b5bbc6;padding:2.6pt 4pt;text-align:right;white-space:nowrap}
.pay td.c0,.pay td.c1{text-align:left}
.pay td.dep{background:#dfe4ee;font-weight:bold}.pay td.sub{font-weight:bold;border-top:1pt solid #000;background:#f4f5f8}
.pay td.tot{font-weight:bold;background:#c9d1e0;border-top:1.5pt solid #000}
.two{display:flex;gap:40pt;align-items:flex-start}.two>div{flex:1}
.sm th{border-bottom:1pt solid #000;padding:3pt 4pt}.sm td{padding:3pt 4pt;border-bottom:.5pt solid #ccc}
.sm .c1,.sm .c2,.sm .c3{text-align:right}.sm .tot{font-weight:bold;border-top:1pt solid #000;border-bottom:none}
.sig{display:grid;grid-template-columns:2fr 1fr;gap:16pt 30pt;margin-top:20pt;width:75%}
.sig .f{display:flex}.sig .v{flex:1;border-bottom:.75pt solid #000}
.note{font-size:7.5pt;color:#444;margin-top:12pt}
""", "en-US")
    d.h("Payroll Summary by Department", 0)
    d.raw('<div class="fs">')
    for k, v in [("Pay period:", "03/22/2027 - 04/04/2027"), ("Pay date:", "04/09/2027"),
                 ("Frequency:", "Biweekly"), ("Prepared by:", "D. Quillfeather")]:
        d.field(k, v)
    d.raw("</div>")
    depts = [
        ("100 Receiving and Sorting", [("1012", "Abernath, Lucille", 80, 4.5, 1925), ("1027", "Castellan, Hugo", 80, 0, 1850),
                                       ("1031", "Dravec, Milan", 72, 0, 1850), ("1058", "Oyelar, Funmi", 80, 7, 1975),
                                       ("1066", "Prewitt, Shane", 64, 0, 1800)]),
        ("200 Wash Floor", [("1009", "Barrowclough, Ines", 80, 10, 2240), ("1018", "Fenwright, Tobias", 80, 6.25, 2160),
                            ("1040", "Haldorsen, Greta", 80, 0, 2160), ("1044", "Imanov, Rustam", 80, 12, 2095),
                            ("1071", "Kettleby, Joan", 40, 0, 2050), ("1079", "Lindqvarn, Peder", 80, 3, 2050)]),
        ("300 Finishing and Folding", [("1015", "Marchetto, Bianca", 80, 0, 1890), ("1022", "Nakagiri, Emi", 80, 2, 1890),
                                       ("1036", "Ostrova, Vera", 76, 0, 1865), ("1052", "Pellingham, Ruth", 80, 5.5, 1910),
                                       ("1083", "Quade, Darnell", 80, 0, 1800)]),
        ("400 Delivery", [("1005", "Rosmarin, Eli", 80, 8, 2310), ("1025", "Sandoval-Reyes, Marta", 80, 9.75, 2310),
                          ("1047", "Thackeray, Owen", 80, 0, 2225), ("1062", "Umberfield, Carl", 72, 0, 2225)]),
        ("500 Office", [("1001", "Vanterpool, Nadine", 80, 0, 3375), ("1003", "Quillfeather, Dora", 80, 0, 2960),
                        ("1090", "Yarborne, Felix", 48, 0, 2120)]),
    ]
    head = [[C("Emp. no.", rs=2), C("Employee", rs=2), C("Hours", cs=2), C("Earnings", cs=3), C("Deductions", cs=4),
             C("Net pay", rs=2)],
            ["Regular", "Overtime", "Regular", "Overtime", "Gross", "Federal tax", "State tax", "FICA", "Health"]]
    body, grand, summary = [], [0] * 10, []

    def fmt(v):
        return [f"{v[0]:,.2f}", f"{v[1]:,.2f}"] + [m(x) for x in v[2:]]

    for dep, emps in depts:
        body.append([C(dep, cs=12, cls="dep")])
        sub = [0] * 10
        for no, name, reg, ot, rate in emps:
            rp, op = round(reg * rate), round(ot * rate * 1.5)
            g = rp + op
            fed, st, fica, hl = round(g * .094), round(g * .0425), round(g * .0765), 6150 if reg >= 60 else 0
            v = [reg, ot, rp, op, g, fed, st, fica, hl, g - fed - st - fica - hl]
            sub = [a + b for a, b in zip(sub, v)]
            body.append([no, name] + fmt(v))
        body.append([C(f"Subtotal {dep[:3]} ({len(emps)} employees)", cs=2, cls="sub")] + [C(x, cls="sub") for x in fmt(sub)])
        grand = [a + b for a, b in zip(grand, sub)]
        summary.append((dep, len(emps), sub[4]))
    n = sum(s[1] for s in summary)
    body.append([C(f"Report total ({n} employees)", cs=2, cls="tot")] + [C(x, cls="tot") for x in fmt(grand)])
    # page 1 ends after the third department
    d.table(head, body, "pay", [6, 17, 6, 6.5, 8.5, 7.5, 9, 8.5, 7.5, 7.5, 7, 9],
            splits=[sum(len(e) + 2 for _, e in depts[:3])])
    g = grand[4]
    d.raw('<div class="two"><div>')
    d.h("Gross pay by department", 1)
    d.table([["Department", "Employees", "Gross pay", "Share"]],
            [[a, b, m(c), f"{c / g * 100:.1f}%"] for a, b, c in summary]
            + [[C(x, cls="tot") for x in ("Total", n, m(g), "100.0%")]], "sm", [46, 18, 22, 14])
    d.raw("</div><div>")
    d.h("Employer cost for this run", 1)
    items = [("Gross wages", g), ("Employer FICA (7.65%)", round(g * .0765)), ("State unemployment (1.9%)", round(g * .019)),
             ("Health plan, employer share", 14200 * 21), ("Workers compensation (2.4%)", round(g * .024))]
    d.table([["Item", "Amount"]], [[a, m(b)] for a, b in items]
            + [[C("Total employer cost", cls="tot"), C(m(sum(b for _, b in items)), cls="tot")]], "sm", [70, 30])
    d.raw('</div></div><div class="sig">')
    for k in ("Approved by:", "Date:", "Released to bank by:", "Date:"):
        d.field(k)
    d.raw("</div>")
    d.p("Overtime is paid at 1.5 times the base rate for hours over 40 in a work week. Employees with fewer than 60 "
        "regular hours in the period are not enrolled in the health plan.", "note")
    return d.write()


def grant():
    d = Doc("u17c_grant_progress_report", """
@page{size:A4;margin:24mm 25mm 22mm;
 @top-right{content:"Orchard Links: second interim report";font:italic 9pt "Times New Roman"}
 @bottom-center{content:counter(page);font:10pt "Times New Roman"}}
@page:first{@top-right{content:""}}
body{font:11.5pt/1.38 "Times New Roman",serif}
h1{font-size:20pt;text-align:center;margin:6pt 0 2pt}.st{text-align:center;font-style:italic;margin:0 0 14pt}
h2{font-size:14pt;margin:15pt 0 4pt}h3{font-size:12pt;margin:10pt 0 3pt}h4{font-size:11.5pt;font-style:italic;font-weight:normal;margin:7pt 0 2pt}
p{margin:0 0 7pt;text-align:justify}
.fs{border-top:.75pt solid #000;border-bottom:.75pt solid #000;padding:6pt 0;margin-bottom:12pt}
.f{display:grid;grid-template-columns:42mm 1fr}.k{font-weight:bold}
ol,ul{margin:3pt 0 8pt;padding-left:22pt}li{margin:2pt 0}
table{margin:5pt 0 12pt;font-size:10.5pt;break-inside:avoid}caption{text-align:left;font-weight:bold;font-size:10.5pt;padding-bottom:4pt}
th{border-top:1.2pt solid #000;border-bottom:.6pt solid #000;padding:3pt 5pt;vertical-align:bottom}
td{padding:3pt 5pt;vertical-align:top}tr:last-child td{border-bottom:1.2pt solid #000}
.sig{display:grid;grid-template-columns:3fr 2fr;gap:20pt 10mm;margin-top:24pt}.sig .f{display:flex;gap:6pt}.sig .v{flex:1;border-bottom:.6pt solid #000}
.bud .c1,.bud .c2,.bud .c3,.ind .c1,.ind .c2,.ind .c3{text-align:right}.tot{font-weight:bold;border-top:.6pt solid #000}
""", "en-GB")
    d.h("Orchard Links: Second Interim Progress Report", 0)
    d.p("Submitted to the Fernley Vale Community Fund", "st")
    d.raw('<div class="fs">')
    for k, v in [("Grant number", "FVCF-2026-0193"), ("Grant holder", "Tarrow Valley Growers' Trust"),
                 ("Reporting period", "1 July 2026 to 31 December 2026"), ("Report author", "Dr Imogen Saltmarsh, project lead"),
                 ("Total award", "£84,500"), ("End date", "30 June 2027")]:
        d.field(k, v)
    d.raw("</div>")
    d.h("1. Summary", 1)
    d.p("Orchard Links restores small, neglected orchards and joins them with flowering hedges so that pollinating "
        "insects can move between them. In this period we finished planting at five of the seven sites, trained 46 "
        "volunteers and began the first full season of insect counts. Spending is slightly below plan because one "
        "landowner withdrew in August.")
    d.p("We ask the Fund to approve one change: moving the seventh site from Lower Tarrow to Penhallow Green. The "
        "reasons are in section 3.2.")
    d.h("2. Progress against objectives", 1)
    d.h("2.1 Restore seven traditional orchards", 2)
    d.h("Planting", 2, "h4")
    d.p("We planted 212 young trees of 31 local apple, pear and plum varieties. Losses to date are 9 trees, or about "
        "4 per cent, which is better than the 10 per cent we allowed for.")
    d.h("Care of old trees", 2, "h4")
    d.p("Pruning of the veteran trees followed the order agreed with our adviser:")
    d.ol(["Remove dead and crossing branches, no more than one fifth of the crown.",
          ("Survey each trunk for protected species before any cut.",
           ["Bats: visual check and endoscope where there is a cavity.",
            "Noble chafer beetle: check for droppings in hollow trunks."]),
          "Leave at least one standing dead stem at every site.",
          "Return after twelve months to thin the new growth."])
    d.h("2.2 Plant 3 km of linking hedge", 2)
    d.p("By the end of December 2.4 km of hedge was in the ground. The remaining 600 m depends on the new site. All "
        "plants came from a nursery within 40 miles.")
    d.h("2.3 Train volunteers and schools", 2)
    d.p("Eleven training days were held. Numbers are shown in Table 1. Two schools now run their own tree nursery, "
        "which we had not planned but are glad to support.")
    d.table([["Indicator", "Target", "Previous report", "This report"]],
            [["Orchards restored", "7", "2", "5"], ["Trees planted", "240", "88", "212"],
             ["Hedge planted (km)", "3.0", "0.9", "2.4"], ["Volunteers trained", "60", "19", "46"],
             ["School visits", "12", "5", "11"], ["Insect counts completed", "28", "0", "10"]], "ind",
            [46, 14, 22, 18], "Table 1. Project indicators at 31 December 2026")
    d.h("3. Learning and changes", 1)
    d.h("3.1 What we would do differently", 2)
    d.ul(["Order tree guards before the trees. A four-week delay in September left one site open to deer.",
          "Hold training at weekends; weekday sessions were only half full.",
          "Give each site one named volunteer who keeps the key, the tool list and the watering rota."])
    d.h("3.2 Change of site", 2)
    d.p("The owner of the Lower Tarrow orchard sold the land in August 2026 and the new owner did not wish to take "
        "part. We visited three alternatives and propose Penhallow Green because:")
    d.ol(["the parish council owns the land and offers a 25-year agreement;",
          "it lies 700 m from an existing site, so the hedge can still be joined; and",
          "it holds 14 old trees, two of which are varieties we have not found elsewhere."], "a)")
    d.h("4. Spending", 1)
    d.p("Table 2 compares spending with the approved budget. We do not expect to ask for more money.")
    rows = [("Trees, hedging and guards", 24600, 19870), ("Contractors", 18200, 14115), ("Staff costs", 29400, 21960),
            ("Training and volunteers", 6800, 5240), ("Monitoring equipment", 2900, 2735), ("Overheads", 2600, 1950)]
    tb, ts = sum(r[1] for r in rows), sum(r[2] for r in rows)
    assert tb == 84500
    d.table([["Budget line", "Approved (£)", "Spent to date (£)", "Remaining (£)"]],
            [[a, f"{b:,}", f"{s:,}", f"{b - s:,}"] for a, b, s in rows]
            + [[C(x, cls="tot") for x in ("Total", f"{tb:,}", f"{ts:,}", f"{tb - ts:,}")]], "bud", [40, 19, 22, 19],
            "Table 2. Budget and spending, whole project to date")
    d.h("5. Plan for the final six months", 1)
    d.ol(["January: sign the agreement for Penhallow Green, if the Fund approves.",
          "February to March: plant the last 28 trees and 600 m of hedge.",
          "April to June: complete the remaining 18 insect counts and publish the results.",
          "June: open day at all seven sites and final report to the Fund."])
    d.h("5.1 Risks we are watching", 2)
    d.ul(["Dry spring weather. Each site now has a water tank, and volunteers will water young trees every ten days "
          "from April if there is less than 20 mm of rain in the month.",
          "Late agreement for the new site. If it is not signed by the end of January, planting will move to November "
          "2027 and we will ask for a short extension.",
          "Loss of volunteers. Two site leaders are leaving; their deputies have agreed to take over."])
    d.h("5.2 Decisions we need from the Fund", 2)
    d.ol(["Approval of Penhallow Green as the seventh site.",
          "Agreement that up to £1,500 may move from staff costs to contractors.",
          "A date in May for the monitoring visit."])
    d.h("6. Declaration", 1)
    d.p("I confirm that this report is accurate and that the grant has been spent only on the purposes set out in the "
        "award letter. Receipts and time sheets are kept at the Trust's office and can be inspected on request.")
    d.raw('<div class="sig">')
    for k in ("Signed:", "Date:", "Name:", "Position:"):
        d.field(k)
    d.raw("</div>")
    return d.write()


def volunteer():
    d = Doc("u17c_volunteer_application", """
@page{size:Letter;margin:0.65in 0.75in 0.7in;
 @bottom-left{content:"Form V-3 (rev. 01/2027)";font:7pt Verdana;color:#555}
 @bottom-right{content:"Page " counter(page) " of " counter(pages);font:7pt Verdana;color:#555}}
body{font:8.8pt/1.4 Verdana,sans-serif}
.lh{text-align:center;font-size:8pt;color:#444}.lh b{display:block;font-size:11pt;color:#7a3b12}
h1{font-size:16pt;text-align:center;margin:8pt 0 6pt}
h2{font-size:9.5pt;background:#7a3b12;color:#fff;padding:3pt 6pt;margin:13pt 0 7pt}
p{margin:4pt 0 6pt}
.g{display:grid;grid-template-columns:repeat(6,1fr);gap:8pt 14pt}.f{display:flex;gap:5pt;grid-column:span 3;align-items:flex-end}
.f.w2{grid-column:span 2}.f.w6{grid-column:span 6}.f.w4{grid-column:span 4}
.k{white-space:nowrap}.v{flex:1;border-bottom:.75pt solid #333;padding-left:3pt;font-family:"Courier New",monospace;font-size:10pt}
.cbs{display:grid;grid-template-columns:repeat(3,1fr);gap:4pt 10pt;margin:2pt 0 6pt}.row{display:flex;gap:22pt;margin:2pt 0 7pt}
.cb input,td input{width:10pt;height:10pt;margin:0 3pt 0 0;vertical-align:-1.5pt}
th,td{border:.75pt solid #777;padding:4pt 6pt}th{background:#f1e6de;font-size:8.3pt}
.av{width:82%}.av td{text-align:center;padding:2.2pt 6pt}.av td.c0{text-align:left}.av td input{margin:0}
.ref td{height:21pt;font-family:"Courier New",monospace;font-size:9.5pt}
ol{margin:3pt 0;padding-left:20pt}li{margin:3pt 0}
.cols{column-count:2;column-gap:22pt;font-size:7.6pt;line-height:1.4}.cols p{margin:0 0 5pt}
.off{border:1pt solid #333;padding:0 9pt 9pt;margin-top:16pt}.off h2{background:none;color:#000;padding:0;margin:7pt 0}
h2{break-after:avoid}.nb{break-inside:avoid}
""", "en-US")
    d.raw('<div class="lh"><b>Copper Hollow Animal Shelter</b>77 Millrace Lane, Dunmere, VT 05000 - '
          'volunteers@copperhollow.example</div>')
    d.h("Volunteer Application", 0)
    d.p("Please print clearly. Volunteers must be 16 or older. Return both pages to the front desk or by email.")
    d.h("1. About you", 1)
    d.raw('<div class="g">')
    for k, v, w in [("Full name", "Rosalind Achterberg", "w4"), ("Date of birth", "08/19/1994", "w2"),
                    ("Street address", "1406 Tannery Row, Apt 2", "w6"), ("City", "Dunmere", "w2"), ("State", "VT", "w2"),
                    ("ZIP", "05000", "w2"), ("Phone", "555-0176", ""), ("Email", "r.achterberg@mail.example", ""),
                    ("Emergency contact", "", ""), ("Contact phone", "", "")]:
        d.field(k, v, w)
    d.raw("</div>")
    d.h("2. Your experience", 1)
    d.p("Have you volunteered at an animal shelter before?")
    d.raw('<div class="row">')
    d.box("Yes")
    d.box("No", True)
    d.raw("</div>")
    d.p("Animals you are comfortable with (check all that apply):")
    d.raw('<div class="cbs">')
    for t, c in [("Large dogs", False), ("Small dogs", True), ("Cats and kittens", True), ("Rabbits", True),
                 ("Birds", False), ("Reptiles", False)]:
        d.box(t, c)
    d.raw("</div>")
    d.raw('<div class="g">')
    d.field("Allergies or health limits", "None", "w6")
    d.field("Languages other than English", "", "w6")
    d.raw("</div>")
    d.h("3. How you would like to help", 1)
    d.raw('<div class="cbs">')
    for t, c in [("Dog walking", False), ("Cat socializing", True), ("Cleaning kennels", False),
                 ("Front desk", False), ("Adoption events", True), ("Foster care", False),
                 ("Driving and transport", False), ("Photography", True), ("Fundraising", False)]:
        d.box(t, c)
    d.raw("</div>")
    d.h("4. When you are available", 1)
    d.p("Mark every shift you could usually cover. We ask for at least two shifts a month.")
    on = {("Tuesday", 2), ("Thursday", 2), ("Saturday", 0), ("Saturday", 1)}
    d.table([["Day", "Morning 8-12", "Afternoon 12-4", "Evening 4-7"]],
            [[day] + [C(check=(day, s) in on) for s in range(3)]
             for day in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")],
            "av", [31, 23, 23, 23])
    d.raw('<div class="newpage"></div>')
    d.h("5. References", 1)
    d.p("Give two people who have known you for at least one year. Do not list family members.")
    d.table([["Name", "Relationship", "Phone", "Years known"]],
            [["Marguerite Dowd", "Former manager", "555-0119", "6"], ["", "", "", ""]], "ref", [36, 28, 22, 14])
    d.h("6. Shelter rules", 1)
    d.ol(["Sign in and out at the front desk on every visit.",
          "Wear closed shoes and the shelter apron at all times.",
          "Do not open a kennel with a red card. Only staff may handle those animals.",
          "Report any bite or scratch to the shift leader at once, however small.",
          "Do not post pictures of animals that are held in a legal case."])
    d.h("7. Agreement and release", 1)
    d.raw('<div class="cols">')
    for t in ["I understand that working with animals carries risk, including bites, scratches, falls and allergic "
              "reactions. I accept this risk and agree to follow the instructions of shelter staff.",
              "I agree that Copper Hollow Animal Shelter may give or arrange first aid if I am hurt, and that my own "
              "health insurance pays for further treatment.",
              "I understand that volunteers are not employees and receive no wage or benefits. Either side may end "
              "this arrangement at any time and without giving a reason.",
              "The shelter keeps this form for three years after my last shift. It does not share my details with "
              "anyone outside the shelter except where the law requires it."]:
        d.p(t)
    d.raw("</div>")
    d.raw('<div style="margin-top:8pt">')
    d.box("I have read and accept the shelter rules and the release above.", True)
    d.raw('</div><div style="margin-top:4pt">')
    d.box("You may use photographs of me in shelter news and social media.")
    d.raw('</div><div class="g" style="margin-top:22pt;row-gap:20pt">')
    for k, w in [("Signature", "w4"), ("Date", "w2"), ("Parent or guardian (if under 18)", "w4"), ("Date", "w2")]:
        d.field(k, "", w)
    d.raw("</div>")
    d.raw('<div class="off nb">')
    d.h("For office use only", 1)
    d.raw('<div class="g" style="margin-bottom:9pt">')
    for k, v, w in [("Received by", "P. Lindgate", ""), ("Date received", "02/11/2027", ""), ("Interview date", "", ""),
                    ("Badge no.", "", "")]:
        d.field(k, v, w)
    d.raw('</div><div class="row" style="margin-bottom:0">')
    for t in ("Approved", "Waiting list", "Declined"):
        d.box(t)
    d.raw("</div></div>")
    return d.write()


def wine():
    d = Doc("u17c_wine_price_list", """
@page{size:A4;margin:17mm 19mm 18mm;
 @bottom-center{content:"Thistlecombe & Rowe - Trade list, spring 2027 - " counter(page);font:italic 8.5pt Georgia;color:#6b1f33}}
body{font:9.8pt/1.35 Georgia,serif;color:#2a2224}
.lh{text-align:center;font-size:8.5pt;letter-spacing:.4pt}.lh span{display:block;font-size:17pt;color:#6b1f33;letter-spacing:1.5pt}
h1{text-align:center;font-size:14pt;font-weight:normal;font-style:italic;margin:9pt 0 5pt}
h2{font-size:11.5pt;color:#6b1f33;margin:16pt 0 5pt}
p.in{text-align:center;margin:0 28pt 10pt}
th{font-size:8.5pt;font-weight:bold;padding:4pt 5pt;border-top:1.2pt solid #6b1f33;border-bottom:1.2pt solid #6b1f33;vertical-align:bottom}
td{padding:3.1pt 5pt;vertical-align:top}
.sec{background:#f3e7ea;color:#6b1f33;font-weight:bold;padding:4pt 5pt}
.pl .c2,.pl .c3{text-align:center}.pl .c4,.pl .c5{text-align:right}
.pl tr:last-child td{border-bottom:1.2pt solid #6b1f33}
.cols{column-count:2;column-gap:20pt;font-size:8.6pt}.cols ul{margin:0;padding-left:13pt}.cols li{margin:0 0 4pt;break-inside:avoid}
.del{width:70%}.del td{border-bottom:.5pt solid #c9b3b9}.del .c1,.del .c2{text-align:right}
""", "en-GB")
    d.raw('<div class="lh"><span>THISTLECOMBE &amp; ROWE</span>Wine merchants to the trade - The Old Maltings, '
          'Harrow Quay, Saltby SB0 0ZZ - orders@thistlecombe.example</div>')
    d.h("Trade Price List, Spring 2027", 0)
    d.p("Prices are in pounds sterling, include duty and exclude VAT. They hold from 1 March to 31 May 2027 while "
        "stocks last. Mixed cases are welcome.", "in")
    secs = [
        ("Sparkling", [("SP02", "Cava Brut Reserva, Celler Montbrisa, Penedes", "NV", 75, 9.4),
                       ("SP05", "Prosecco Extra Dry, Ca' del Merlo, Treviso", "NV", 75, 8.85),
                       ("SP09", "Blanc de Blancs, Kingsfold Down, Sussex", "2021", 75, 21.5),
                       ("SP11", "Champagne Brut Tradition, Aubertin-Lacaze", "NV", 75, 27.9),
                       ("SP12", "Champagne Brut Tradition, Aubertin-Lacaze, magnum", "NV", 150, 58)]),
        ("White", [("WH01", "Picpoul de Pinet, Domaine des Trois Mouettes", "2026", 75, 7.95),
                   ("WH04", "Vinho Verde, Quinta do Salgueiral", "2026", 75, 7.2),
                   ("WH07", "Gruner Veltliner, Weingut Steinhuber, Kamptal", "2025", 75, 10.6),
                   ("WH08", "Riesling Kabinett, Weingut Faldernbach, Mosel; off-dry, low in alcohol", "2025", 75, 12.4),
                   ("WH13", "Chenin Blanc, Klipspringer Farm, Swartland; old bush vines", "2025", 75, 9.75),
                   ("WH15", "Sauvignon Blanc, Tui Creek, Marlborough", "2026", 75, 9.3),
                   ("WH19", "Macon-Villages, Domaine Perrachet-Vial", "2024", 75, 13.1),
                   ("WH22", "Chablis Premier Cru, Domaine Roncevaux", "2023", 75, 24.8)]),
        ("Rosé", [("RO01", "Côtes de Provence, Château Mirandelle", "2026", 75, 11.2),
                  ("RO03", "Rosado, Bodegas Altomonte, Navarra", "2026", 75, 7.4),
                  ("RO04", "Bardolino Chiaretto, Corte Fontanel", "2026", 75, 8.6)]),
        ("Red", [("RE02", "Beaujolais-Villages, Domaine de la Grivoise; serve lightly chilled", "2025", 75, 9.9),
                 ("RE03", "Rioja Crianza, Bodegas Altomonte", "2022", 75, 9.65),
                 ("RE05", "Rioja Reserva, Bodegas Altomonte", "2019", 75, 14.3),
                 ("RE08", "Montepulciano d'Abruzzo, Cantina Colle Sereno", "2024", 75, 7.6),
                 ("RE10", "Chianti Classico, Podere Le Rondini", "2023", 75, 13.75),
                 ("RE14", "Malbec, Finca Tres Condores, Mendoza", "2024", 75, 9.2),
                 ("RE16", "Shiraz, Wattle Bend, McLaren Vale", "2023", 75, 11.85),
                 ("RE17", "Pinot Noir, Rimutaka Edge, Martinborough", "2023", 75, 19.4),
                 ("RE21", "Saint-Emilion Grand Cru, Château Bellegrave-Tournier; decant one hour before serving",
                  "2018", 75, 26.5),
                 ("RE24", "Barolo, Cascina Boschetto", "2020", 75, 31.2)]),
        ("Sweet and fortified", [("SW01", "Moscatel de Setubal, Adega Pinheirinho", "2022", 75, 10.8),
                                 ("SW03", "Sauternes, Château Lamourelle, half bottle", "2019", 37.5, 14.9),
                                 ("SW06", "Fino Sherry, Hermanos Valdecira", "NV", 50, 8.1),
                                 ("SW07", "Late Bottled Vintage Port, Fontela Velha", "2020", 75, 15.6),
                                 ("SW09", "Tawny Port 10 Years Old, Fontela Velha", "NV", 75, 19.95)]),
        ("Low and no alcohol", [("NA01", "Sparkling Tea, Harrow Quay Drinks; white tea and elderflower", "-", 75, 6.4),
                                ("NA02", "Riesling 0.0%, Weingut Faldernbach", "-", 75, 5.95)]),
    ]
    body = []
    for s, wines in secs:
        body.append([C(s, cs=6, cls="sec")])
        for code, name, vint, cl, price in wines:
            body.append([code, name, vint, f"{cl:g} cl", f"{price:.2f}", f"{round(price * 6 * .95 + 1e-9, 2):.2f}"])
    d.table([["Code", "Wine", "Vintage", "Size", "Bottle (£)", "Case of 6 (£)"]], body, "pl", [9, 52, 9, 9, 9.5, 11.5],
            splits=[next(i for i, r in enumerate(body) if r[0] == "RE21")])
    d.h("Delivery", 1)
    d.table([["Order value before VAT", "Saltby and coast", "Rest of mainland"]],
            [["Under £150", "£9.50", "£14.00"], ["£150 to £399", "£5.00", "£9.00"], ["£400 and over", "Free", "Free"]],
            "del", [46, 27, 27])
    d.h("Terms", 1)
    d.raw('<div class="cols">')
    d.ul(["Orders placed before noon leave the next working day.",
          "The case price already includes a discount of 5 per cent.",
          "New accounts pay with the first order. After that, payment is due 30 days from the invoice date.",
          "Check the delivery before signing. Breakages must be reported within two working days.",
          "Corked bottles are credited in full if they are returned with at least two thirds of the wine.",
          "Vintages may change without notice when a shipment is sold out. We will always ask before sending a "
          "different wine.",
          "We do not sell alcohol to anyone under 18."])
    d.raw("</div>")
    return d.write()


def jsa():
    d = Doc("u17c_job_safety_analysis", """
@page{size:A4 landscape;margin:12mm 12mm 14mm;
 @bottom-left{content:"JSA-0338 rev 2 - uncontrolled when printed";font:7.5pt Arial}
 @bottom-right{content:"Page " counter(page) " of " counter(pages);font:7.5pt Arial}}
body{font:8.8pt/1.3 Arial,sans-serif}
.top{display:flex;justify-content:space-between;align-items:center;background:#f5b400;padding:5pt 8pt}
.top h1{font-size:15pt;margin:0}.top div{font-weight:bold}
h2{font-size:10.5pt;margin:9pt 0 4pt}
.fs{display:grid;grid-template-columns:1.5fr 1fr 1fr;gap:3pt 18pt;margin:7pt 0}.k{font-weight:bold;margin-right:5pt}
.cbs{display:flex;flex-wrap:wrap;gap:4pt 17pt;margin-bottom:7pt}.cb input{width:9.5pt;height:9.5pt;margin:0 2pt 0 0;vertical-align:-1.5pt}
th,td{border:.75pt solid #000;padding:3.2pt 4.5pt;vertical-align:top}
.js th{background:#333;color:#fff;border-color:#888;text-align:center;vertical-align:middle;font-size:8.4pt}
.js .c0,.js .n{text-align:center}.H{background:#f4a59a}.M{background:#fbe39a}.L{background:#cfe8c5}
.key{width:62%}.key th,.so th{background:#e4e4e4}.so td{height:20pt;vertical-align:middle}
p{margin:4pt 0 6pt}ol{margin:3pt 0 6pt;padding-left:18pt}li{margin:2pt 0}
""", "en-AU")
    d.raw('<div class="top">')
    d.h("Job Safety Analysis", 0)
    d.raw("<div>Brindabarra Mechanical Services Pty Ltd</div></div>")
    d.raw('<div class="fs">')
    for k, v in [("Task:", "Replace roof-mounted exhaust fan EF-4"), ("JSA no.:", "JSA-0338"), ("Date:", "16 March 2027"),
                 ("Site:", "Wandilla Bakery, 9 Kiln Street, Tarrawonga"), ("Supervisor:", "Noel Haverstock"),
                 ("Permit no.:", "RW-1172")]:
        d.field(k, v)
    d.raw("</div>")
    d.h("Personal protective equipment required", 1)
    d.raw('<div class="cbs">')
    for t, c in [("Hard hat", True), ("Safety glasses", True), ("Gloves", True), ("Safety boots", True),
                 ("Hearing protection", False), ("Fall arrest harness", True), ("Respirator", False), ("Sun protection", True)]:
        d.box(t, c)
    d.raw("</div>")
    d.h("Steps, hazards and controls", 1)

    def risk(l, c):
        n = l * c
        g = "High" if n >= 12 else "Medium" if n >= 6 else "Low"
        return [C(l, cls="n"), C(c, cls="n"), C(f"{n} {g}", cls="n " + g[0])]

    steps = [
        ("Set up the work area", "Supervisor", [
            ("Vehicles and pedestrians in the loading bay", 3, 4,
             "Close the bay with barriers and signs. Agree delivery times with the bakery manager.", 1, 4)]),
        ("Isolate the fan", "Electrician", [
            ("Electric shock from live parts", 3, 5,
             "Switch off at board DB-2, lock and tag. Test for dead before touching any terminal.", 1, 5),
            ("Unexpected start from the building control system", 2, 4,
             "Set the fan to manual in the control system and tell the control room.", 1, 4)]),
        ("Climb to the roof", "All crew", [
            ("Fall from ladder", 3, 4, "Use the fixed ladder with cage. Three points of contact. Raise tools by rope, "
             "never carry them.", 1, 4),
            ("Fall from roof edge or through skylight", 3, 5,
             "Harness clipped to the anchor line within 2 m of the edge. Mesh covers over both skylights.", 1, 5)]),
        ("Remove the old fan", "Mechanical fitter", [
            ("Strain from lifting; unit weighs 64 kg", 4, 3, "Use the crane truck. No manual lift above 20 kg per person.", 2, 2),
            ("Cuts from sheet metal edges", 3, 2, "Cut-resistant gloves, level C or better. File sharp edges.", 1, 2),
            ("Grease and flour dust in the duct", 3, 3, "Scrape and bag the residue before unbolting. No grinding "
             "or naked flame on the roof.", 1, 3)]),
        ("Lift the new fan into place", "Crane operator", [
            ("Load falls or swings", 2, 5, "Licensed operator and dogman. Check slings and tags. Nobody under the "
             "load. Stop if wind is above 30 km/h.", 1, 5)]),
        ("Fix, connect and test", "Electrician", [
            ("Contact with moving blades", 2, 4, "Fit the guard before power is restored. Everyone stands clear for "
             "the first start.", 1, 4),
            ("Wrong direction of rotation", 3, 2, "Bump test first, then a ten-minute run with a current reading.", 1, 2)]),
        ("Clean up and hand over", "Supervisor", [
            ("Objects left on the roof fall or block drains", 3, 3, "Count tools against the list. Remove all scrap. "
             "Take photographs of the finished work.", 1, 3)]),
    ]
    head = [[C("No.", rs=2), C("Job step", rs=2), C("Hazard", rs=2), C("Risk before controls", cs=3), C("Controls", rs=2),
             C("Risk after controls", cs=3), C("Responsible", rs=2)],
            ["L", "C", "Rating", "L", "C", "Rating"]]
    body, starts = [], []
    for n, (step, who, hz) in enumerate(steps, 1):
        starts.append(len(body))
        for i, (h, l1, c1, ctl, l2, c2) in enumerate(hz):
            first = [C(n, rs=len(hz)), C(step, rs=len(hz))] if i == 0 else []
            last = [C(who, rs=len(hz))] if i == 0 else []
            body.append(first + [h] + risk(l1, c1) + [ctl] + risk(l2, c2) + last)
    d.table(head, body, "js", [4, 12, 18, 3.5, 3.5, 8, 27.5, 3.5, 3.5, 7, 9.5], splits=[starts[4]])
    d.p("L = likelihood (1 rare to 5 almost certain). C = consequence (1 first aid to 5 fatal). Rating = L x C.")
    d.h("What the rating means", 1)
    d.table([["Rating", "Level", "Action"]],
            [[C("12 to 25", cls="H"), "High", "Do not start. Add controls and ask the safety manager."],
             [C("6 to 10", cls="M"), "Medium", "Start only with the supervisor on site."],
             [C("1 to 5", cls="L"), "Low", "Go ahead and keep watching for change."]], "key", [16, 14, 70])
    d.h("Stop work and review this analysis if", 1)
    d.ol(["the weather changes or lightning is seen;", "a person joins or leaves the crew;",
          "the job cannot be done in the order shown above."], "1)")
    d.h("Crew sign-on", 1)
    d.p("I have read this analysis, I understand the controls and I have had the chance to ask questions.")
    d.table([["Name", "Trade", "Signature", "Date and time"]],
            [["Noel Haverstock", "Supervisor", "", ""], ["Priya Dunnavant", "Electrician", "", ""],
             ["Lachlan Moretz", "Mechanical fitter", "", ""], ["", "", "", ""]], "so", [27, 21, 31, 21])
    return d.write()


def neutral_creator(pdf):
    """Replace the browser's user agent in /Creator by "Chrome", padded to the same length."""
    data = pdf.read_bytes()
    new = re.sub(rb"(/Creator\s*\()((?:\\.|[^\\)])*)(\))",
                 lambda k: k[1] + b"Chrome".ljust(len(k[2])) + k[3], data, flags=re.S)
    assert len(new) == len(data) and b"Mozilla" not in new, pdf.name
    pdf.write_bytes(new)


def main():
    for sub in ("documents", "truth", "pdf"):
        (R / sub).mkdir(exist_ok=True)
    names = [f() for f in (itinerary, payroll, grant, volunteer, wine, jsa)]
    subprocess.run([sys.executable, str(REPO / "tools" / "chrome_print.py"),
                    *[str(R / "documents" / f"{n}.html") for n in names], "--out", str(R / "pdf")], check=True)
    for n in names:
        neutral_creator(R / "pdf" / f"{n}.pdf")


if __name__ == "__main__":
    main()
