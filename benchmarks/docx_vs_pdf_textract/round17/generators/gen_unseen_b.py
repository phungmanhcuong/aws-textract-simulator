#!/usr/bin/env python3
"""Four invented office documents made with PyMuPDF, each with a truth file built from the same data.

    python gen_unseen_b.py      -> ../pdf/u17b_*.pdf and ../truth/u17b_*.truth.json
"""
import json
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
BOLD = {"helv": "hebo", "tiro": "tibo", "cour": "cobo"}
BLACK, WHITE = (0, 0, 0), (1, 1, 1)
BULLET = "\u00b7"  # the code of the round bullet in the Symbol font


def rgb(h):
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def width(text, font, size):
    # get_text_length measures the pound sign wrongly; it is as wide as a digit in these fonts
    return pymupdf.get_text_length(text.replace("£", "0"), fontname=font, fontsize=size)


def wrap(text, font, size, w):
    lines, cur = [], ""
    for word in text.split():
        new = f"{cur} {word}" if cur else word
        if cur and width(new, font, size) > w:
            lines.append(cur)
            cur = word
        else:
            cur = new
    lines.append(cur)
    assert all(width(x, font, size) <= w + 0.01 for x in lines), (text, w)
    return lines


class Doc:
    """y runs downwards from the top edge; self.y is the top of the next thing."""

    def __init__(self, name, size, margins, pages, furniture, title):
        self.name, self.pages, self.furniture = name, pages, furniture
        self.W, self.H = size
        self.left, self.right, self.top, self.bottom = margins
        self.width = self.W - self.left - self.right
        self.pdf = pymupdf.open()
        self.pdf.set_metadata({"title": title})
        self.truth = {"document": f"{name}.pdf", "headings": [], "list_items": [], "tables": [], "checkboxes": [],
                      "fields": []}
        self.n = 0
        self.new_page()

    def new_page(self):
        self.page = self.pdf.new_page(width=self.W, height=self.H)
        self.n += 1
        self.y = self.top
        self.furniture(self)

    def text(self, x, base, text, font="helv", size=10, color=BLACK, align="l"):
        """One line on baseline base; x is the left edge, centre or right edge."""
        x -= {"l": 0, "c": 0.5, "r": 1}[align] * width(text, font, size)
        self.page.insert_text((x, base), text, fontname=font, fontsize=size, color=color)

    def line(self, x0, y0, x1, y1, w=0.5, color=BLACK, dashes=None):
        self.page.draw_line((x0, y0), (x1, y1), color=color, width=w, dashes=dashes)

    def rect(self, x0, y0, x1, y1, w=0.5, color=BLACK, fill=None):
        self.page.draw_rect(pymupdf.Rect(x0, y0, x1, y1), color=color, fill=fill, width=w if color else 0)

    def room(self, h):
        if self.y + h > self.H - self.bottom:
            self.new_page()

    def para(self, text, font="helv", size=10, lead=None, after=6, x=None, w=None, color=BLACK, align="l"):
        lead = lead or size * 1.28
        x, w = self.left if x is None else x, w or self.width
        lines = wrap(text, font, size, w)
        self.room(lead * len(lines))
        ax = {"l": x, "c": x + w / 2, "r": x + w}[align]
        for t in lines:
            self.text(ax, self.y + size * 0.95, t, font, size, color, align)
            self.y += lead
        self.y += after

    def heading(self, text, level, font, size, keep=45, **kw):
        self.room(size * 1.28 + keep)
        self.truth["headings"].append({"text": text, "level": level})
        self.para(text, font, size, **kw)

    def item(self, text, label=None, font="helv", size=10, lead=None, after=3, x=None, w=None, indent=15):
        x, w = self.left if x is None else x, w or self.width
        lead = lead or size * 1.28
        self.room(lead * len(wrap(text, font, size, w - indent)))
        self.text(x, self.y + size * 0.95, label or BULLET, font if label else "symb", size)
        self.para(text, font, size, lead, after, x + indent, w - indent)
        self.truth["list_items"].append({"text": text, "label": label})

    def field(self, key, value, x, base, lw, font="helv", size=9.5, key_font=None, val_font=None, line_to=None):
        self.text(x, base, key, key_font or BOLD[font], size)
        if value:
            self.text(x + lw, base, value, val_font or font, size)
        else:
            self.line(x + lw, base + 2, line_to, base + 2)
        self.truth["fields"].append({"key": key, "value": value, "kind": "text" if value else "blank"})

    def tick(self, text, checked, x, base, font="helv", size=9.5, box=9, cross=False):
        y1 = base + 1.2
        y0 = y1 - box
        self.rect(x, y0, x + box, y1, 0.8)
        if checked and cross:
            self.line(x + 2, y0 + 2, x + box - 2, y1 - 2, 1.2)
            self.line(x + 2, y1 - 2, x + box - 2, y0 + 2, 1.2)
        elif checked:
            self.line(x + box * .2, y0 + box * .5, x + box * .42, y0 + box * .78, 1.3)
            self.line(x + box * .42, y0 + box * .78, x + box * .82, y0 + box * .18, 1.3)
        self.text(x + box + 5, base, text, font, size)
        self.truth["checkboxes"].append({"checked": checked, "in_table": False, "kind": "drawn"})
        self.truth["fields"].append({"key": text, "value": "SELECTED" if checked else "NOT_SELECTED",
                                     "kind": "checkbox"})

    def table(self, rows, widths, aligns, x=None, font="helv", size=9, lead=None, pad=(4, 3), header_rows=1, merges=(),
              caption=None, rules="grid", rule_color=BLACK, rule_w=0.5, head_fill=None, head_color=BLACK, fills=None,
              bold_rows=(), after=10, head_rule=None, rule_above=None):
        """rules: grid (every cell boxed), rows (a line under each row), head (only under the header), none."""
        x = self.left if x is None else x
        lead, (px, py) = lead or size * 1.25, pad
        span = {(r, c): (rs, cs) for r, c, rs, cs in merges}
        xs = [x]
        for w in widths:
            xs.append(xs[-1] + w)
        cells, heights = {}, []
        for r, row in enumerate(rows):
            assert len(row) == len(widths), row
            most = 1
            for c, v in enumerate(row):
                if v is None:
                    continue
                rs, cs = span.get((r, c), (1, 1))
                f = BOLD[font] if r < header_rows or r in bold_rows else font
                lines = wrap(v, f, size, xs[c + cs] - xs[c] - 2 * px) if v else []
                cells[r, c] = (lines, f, rs, cs)
                if rs == 1:
                    most = max(most, len(lines))
            heights.append(most * lead + 2 * py)
        assert self.y + sum(heights) <= self.H - self.bottom + 0.01, (self.name, "table too high", self.y, sum(heights))
        ys = [self.y]
        for h in heights:
            ys.append(ys[-1] + h)
        for r in range(len(rows)):
            fill = head_fill if r < header_rows else (fills or {}).get(r)
            if fill:
                self.rect(x, ys[r], xs[-1], ys[r + 1], color=None, fill=fill)
        for (r, c), (lines, f, rs, cs) in cells.items():
            y0, y1 = ys[r], ys[r + rs]
            if rules == "grid":
                self.rect(xs[c], y0, xs[c + cs], y1, rule_w, rule_color)
            a = "c" if r < header_rows and cs > 1 else aligns[c]
            tx = {"l": xs[c] + px, "c": (xs[c] + xs[c + cs]) / 2, "r": xs[c + cs] - px}[a]
            ty = (y0 + y1 - lead * len(lines)) / 2
            for k, t in enumerate(lines):
                self.text(tx, ty + lead * k + size * 0.98, t, f, size, head_color if r < header_rows else BLACK, a)
        if rules == "rows":
            for y in ys[1:]:
                self.line(x, y, xs[-1], y, rule_w, rule_color)
        if head_rule:
            self.line(x, ys[header_rows], xs[-1], ys[header_rows], head_rule, rule_color)
        if rule_above:
            self.line(x, ys[rule_above], xs[-1], ys[rule_above], 0.8, rule_color)
        self.y = ys[-1] + after
        self.truth["tables"].append({"caption": caption, "header_rows": header_rows, "cells": [list(r) for r in rows],
                                     "merges": [list(m) for m in merges]})

    def save(self):
        assert self.n == self.pages, (self.name, self.n, self.pages)
        self.pdf.save(ROOT / "pdf" / f"{self.name}.pdf", garbage=4, deflate=True, no_new_id=True)
        (ROOT / "truth" / f"{self.name}.truth.json").write_text(
            json.dumps(self.truth, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


# ------------------------------------------------------------------------------------------- property tax notice

def tax():
    ink = rgb("1c3a4a")

    def furniture(d):
        d.text(d.left, d.H - 30, "Form AN-7 (2026)", "tiro", 8.5)
        d.text(d.W - d.right, d.H - 30, f"Page {d.n} of {d.pages}", "tiro", 8.5, align="r")
        if d.n > 1:
            d.text(d.left, 36, "Parcel 14-0732-118-006", "tiro", 9)
            d.text(d.W - d.right, 36, "2026 Assessment Notice", "tiro", 9, align="r")

    d = Doc("u17b_property_tax_assessment", (612, 792), (54, 54, 54, 50), 2, furniture, "Notice of property tax assessment")
    d.para("COUNTY OF WENATUCK", "tibo", 15, after=1, align="c", color=ink)
    d.para("Office of the Assessor", "tiit", 11.5, after=1, align="c")
    d.para("400 Courthouse Square, Suite 12, Harlan Bluff", "tiro", 9.5, after=6, align="c")
    d.line(d.left, d.y, d.W - d.right, d.y, 1.6, ink)
    d.line(d.left, d.y + 3, d.W - d.right, d.y + 3, 0.5, ink)
    d.y += 16
    d.heading("Notice of Property Tax Assessment", 0, "tibo", 17, after=3, align="c")
    d.para("This is not a bill. Keep this notice for your records.", "tibo", 10.5, after=12, align="c")

    y = d.y
    for i, t in enumerate(("Leopold and Anneke Straithmore", "1806 Cottonwood Bend", "Harlan Bluff 00417")):
        d.text(d.left, y + 14 + 13.5 * i, t, "tiro", 11)
    for i, (k, v) in enumerate((("Parcel number:", "14-0732-118-006"), ("Notice date:", "April 3, 2026"),
                                ("Tax year:", "2026"), ("Property class:", "Residential, single family"),
                                ("Lot size:", "0.31 acres"), ("Appeal deadline:", "May 18, 2026"))):
        d.field(k, v, 316, y + 10 + 14 * i, 92, "tiro", 10.5)
    d.field("Property location:", "1806 Cottonwood Bend", d.left, y + 10 + 14 * 5, 90, "tiro", 10.5)
    d.y = y + 104

    h1 = dict(font="tibo", size=12.5, color=ink, after=4)
    d.heading("Assessed value", 1, **h1)
    d.para("The Assessor values every property as of January 1. The assessed value is 60 percent of the market value.",
           "tiro", 10.5, after=6)
    d.table([["Description", "2025", "2026", "Change"], ["Land", "$61,500", "$66,000", "$4,500"],
             ["Dwelling", "$214,300", "$229,800", "$15,500"], ["Garage and outbuildings", "$12,700", "$12,700", "$0"],
             ["Total market value", "$288,500", "$308,500", "$20,000"],
             ["Assessed value (60%)", "$173,100", "$185,100", "$12,000"]],
            [198, 102, 102, 102], "lrrr", font="tiro", size=10.5, pad=(6, 3.5), head_fill=rgb("dfe8ec"), bold_rows=(4, 5),
            rule_color=rgb("5d7480"), after=14)
    d.heading("Exemptions on file", 1, **h1)
    d.y += 8
    for i, (t, on) in enumerate((("Homestead", True), ("Senior citizen", False), ("Disabled veteran", False),
                                 ("Agricultural use", False))):
        d.tick(t, on, d.left + 126 * i, d.y, "tiro", 10.5, 9.5, cross=True)
    d.y += 18
    d.heading("Estimated tax by jurisdiction", 1, **h1)
    base = 185100 - 25000
    levies = [("Wenatuck County general fund", 4.1200, 3.9850), ("Harlan Bluff Consolidated Schools", 8.7450, 8.9100),
              ("City of Harlan Bluff", 3.2600, 3.2600), ("Library district", 0.4875, 0.5100),
              ("Fire and rescue district 3", 1.1050, 1.1425)]
    d.para(f"The estimate uses a taxable value of ${base:,} after the homestead exemption of $25,000. Rates are in dollars "
           "for each $1,000 of taxable value and may change when budgets are adopted in September.", "tiro", 10.5, after=6)
    amounts = [round(base * r / 1000, 2) for _, _, r in levies]
    rows = [["Taxing jurisdiction", "2025 rate", "2026 rate", "Estimated tax"]]
    rows += [[n, f"{a:.4f}", f"{b:.4f}", f"{t:,.2f}"] for (n, a, b), t in zip(levies, amounts)]
    rows.append(["Total", f"{sum(v[1] for v in levies):.4f}", f"{sum(v[2] for v in levies):.4f}", f"{sum(amounts):,.2f}"])
    d.table(rows, [228, 92, 92, 92], "lrrr", font="tiro", size=10.5, pad=(6, 3), rules="rows", rule_color=rgb("a9b7bd"),
            rule_w=0.4, head_rule=1.2, bold_rows=(6,), after=14)
    d.new_page()
    d.heading("If you disagree with the value", 1, **h1)
    d.para("Talk to an appraiser first. Many questions are settled by a phone call or a visit to the counter. If you "
           "still disagree, follow these steps.", "tiro", 10.5, after=5)
    for i, t in enumerate(("Fill in the appeal request below or ask the Assessor for Form AP-2.",
                           "Attach evidence such as a recent appraisal, photographs or sales of similar homes nearby.",
                           "Deliver the request to the Board of Review by 4:30 p.m. on the appeal deadline. A postmark is not "
                           "enough.", "The Board will send you a hearing date at least 14 days ahead.")):
        d.item(t, f"{i + 1}.", "tiro", 10.5, indent=18)
    d.y += 8
    d.heading("What the Board can consider", 1, **h1)
    for t in ("Errors in the description of the land or buildings", "Damage or defects that lower the market value",
              "Unequal treatment compared with similar properties"):
        d.item(t, None, "tiro", 10.5, after=2)
    d.y += 4
    d.para("The Board cannot consider the amount of tax, your ability to pay, or the size of the change from last year.",
           "tiro", 10.5, after=24)
    d.line(d.left, d.y, d.W - d.right, d.y, 0.7, BLACK, "[4 3] 0")
    d.y += 14
    d.heading("Request for Appeal", 1, "tibo", 13.5, after=2, align="c")
    d.para("Detach and return to the Board of Review, 400 Courthouse Square, Suite 9.", "tiit", 10, after=16, align="c")
    edge = d.W - d.right
    d.field("Parcel number:", "14-0732-118-006", d.left, d.y, 96, "tiro", 10.5)
    d.field("Tax year:", "2026", 330, d.y, 60, "tiro", 10.5)
    for k in ("Owner's name:", "Mailing address:"):
        d.y += 25
        d.field(k, "", d.left, d.y, 96, "tiro", 10.5, line_to=edge)
    d.y += 25
    d.field("Daytime phone:", "", d.left, d.y, 96, "tiro", 10.5, line_to=310)
    d.field("Email:", "", 330, d.y, 60, "tiro", 10.5, line_to=edge)
    d.y += 25
    d.field("Your opinion of market value: $", "", d.left, d.y, 158, "tiro", 10.5, line_to=310)
    d.y += 25
    d.text(d.left, d.y, "Reason for appeal (mark all that apply)", "tibo", 10.5)
    d.y += 19
    for i, t in enumerate(("Value is too high", "Property description is wrong", "Exemption was denied",
                           "Value is not uniform", "Property was damaged", "Other")):
        d.tick(t, False, d.left + 170 * (i % 3), d.y + 18 * (i // 3), "tiro", 10.5, 9.5)
    d.y += 18 + 36
    d.field("Signature of owner:", "", d.left, d.y, 96, "tiro", 10.5, line_to=370)
    d.field("Date:", "", 390, d.y, 30, "tiro", 10.5, line_to=edge)
    d.save()


# ------------------------------------------------------------------------------------------- newsletter

def newsletter():
    teal = rgb("0b6b6b")
    gap = 24
    cw = (595 - 2 * 46 - gap) / 2
    state = {"col": 0, "top": 0, "foot": 0}

    def furniture(d):
        d.line(d.left, d.H - 42, d.W - d.right, d.H - 42, 0.6, teal)
        d.text(d.W / 2, d.H - 29, f"The Thornby Green Messenger  |  Winter 2026  |  {d.n}", "helv", 8, align="c")

    d = Doc("u17b_community_newsletter", (595, 842), (46, 46, 44, 58), 2, furniture, "The Thornby Green Messenger")
    d.rect(d.left, 40, d.W - d.right, 104, color=None, fill=teal)
    d.truth["headings"].append({"text": "The Thornby Green Messenger", "level": 0})
    d.text(d.W / 2, 80, "The Thornby Green Messenger", "tibo", 29, WHITE, "c")
    d.text(d.W / 2, 96, "News from the village hall, the church and the green", "tiit", 11, WHITE, "c")
    d.text(d.left, 119, "Issue 84", "hebo", 9)
    d.text(d.W / 2, 119, "Winter 2026", "hebo", 9, align="c")
    d.text(d.W - d.right, 119, "Free to every household", "hebo", 9, align="r")
    d.line(d.left, 126, d.W - d.right, 126, 0.8, teal)

    size, lead = 11, 14.4

    def start(top, foot):
        state.update(col=0, top=top, foot=foot)
        d.y = top
        d.line(d.W / 2, top, d.W / 2, foot, 0.4, rgb("9bb5b5"))

    def cx():
        return d.left + state["col"] * (cw + gap)

    def need(h):
        if d.y + h > state["foot"]:
            if state["col"] == 0:
                state["col"], d.y = 1, state["top"]
            else:
                d.new_page()
                start(56, state["next_foot"])

    def lines(text, x_in=0, font="tiro", after=6):
        for t in wrap(text, font, size, cw - x_in):
            need(lead)
            d.text(cx() + x_in, d.y + size * .95, t, font, size)
            d.y += lead
        d.y += after

    def head(text):
        need(62)
        if d.y > state["top"]:
            d.y += 5
        for t in wrap(text, "hebo", 13, cw):
            d.text(cx(), d.y + 12.5, t, "hebo", 13, teal)
            d.y += 16
        d.y += 3
        d.truth["headings"].append({"text": text, "level": 1})

    def bullet(text, label=None):
        indent = 16 if label else 12
        need(lead * len(wrap(text, "tiro", size, cw - indent)))
        d.text(cx(), d.y + size * .95, label or BULLET, "tiro" if label else "symb", size)
        lines(text, indent, after=2)
        d.truth["list_items"].append({"text": text, "label": label})

    state["next_foot"] = 486
    start(138, d.H - 56)
    head("Hall roof is finished at last")
    lines("After eleven months of scaffolding, buckets and patience, the village hall has a new roof. The last slate went "
          "on in the second week of November and the builders left the site as tidy as they found it.")
    lines("The final cost was a little under the estimate because volunteers cleared the loft themselves. The hall "
          "committee thanks everyone who gave money, baked cakes or moved chairs. A short opening ceremony will be held "
          "before the carol evening, and visitors are welcome to climb up and look at the new insulation.")
    head("Winter diary")
    lines("All events are in the village hall unless we say otherwise. Doors open fifteen minutes early.", after=5)
    need(150)
    rows = [["Date", "Event", "Time"], ["5 December", "Craft and cake market", "10:00"],
            ["12 December", "Children's film afternoon", "14:30"], ["19 December", "Carols on the green", "18:00"],
            ["9 January", "New Year walk from the church gate", "11:00"], ["23 January", "Quiz supper", "19:00"],
            ["6 February", "Seed swap", "10:30"]]
    d.table(rows, [68, cw - 68 - 42, 42], "llr", x=cx(), font="tiro", size=10, pad=(4, 2.6), rules="rows",
            rule_color=rgb("8fb0b0"), rule_w=0.5, head_fill=rgb("d9eaea"), after=8)
    lines("Tickets for the quiz supper cost 6 pounds and are on sale at the shop from the first week of January.")
    head("From the vicarage")
    lines("The days are short, but the lights in our windows seem to shine further at this time of year. Over the past "
          "months I have met many people who are new to the village, and nearly all of them said the same thing: somebody "
          "knocked on the door in the first week and said hello.")
    lines("If you know a neighbour who may be alone this winter, please knock. If you would like a visit yourself, "
          "leave a note in the box by the church porch. There is always soup on Thursdays, and nobody has to stay for "
          "the hymns.")
    lines("Reverend Judith Maplebeck", font="tiit")
    head("Warm room opens again")
    lines("The small meeting room will be open and heated every Tuesday and Thursday from ten until three. It is free and "
          "no booking is needed. You will find")
    for t in ("tea, coffee and soup;", "newspapers, jigsaws and a shelf of books to borrow;",
              "help with forms and online accounts on the first Tuesday of the month;", "a quiet table for homework after two o'clock."):
        bullet(t)
    d.y += 4
    head("Allotment news")
    lines("Two half plots became free in October and both have gone to families on the waiting list. The water will be "
          "turned off from the first hard frost until the middle of March, so please empty your butts and hoses now.")
    lines("The annual prize for the best kept plot went to Desmond Achterberg, who also grew the heaviest pumpkin we have "
          "seen for years. It weighed 41 kilograms and needed a wheelbarrow and three strong friends.")
    head("Speed watch needs you")
    lines("Our speed watch group stood by the main road six times this autumn. Of the 1,240 vehicles counted, 97 were over "
          "the limit, which is fewer than in the spring. The group needs three more volunteers. Training takes one evening, "
          "and all equipment is provided.")
    head("Library van")
    lines("The library van now stops outside the shop on alternate Fridays between two and three in the afternoon. You can "
          "order books in advance and return them to any branch. Large print titles and talking books are on board, and "
          "the driver is happy to bring items to your door if the steps are difficult.")
    head("Thank you, Winifred")
    lines("Winifred Oddy has delivered this newsletter to the houses in Mill Lane since the very first issue. She is now "
          "handing her round, and her famous blue bag, to her grandson. We make that 83 issues and roughly 3,000 letter "
          "boxes. Thank you from all of us.")
    head("Parish council in brief")
    lines("The council met on 17 November with seven members and eleven residents present. It agreed to")
    for i, t in enumerate(("repair the bench beside the duck pond before Easter;", "keep the parish charge at the same level for a second year;",
                           "ask the county for a lower speed limit in Mill Lane;", "plant twenty native trees along the playing field.")):
        bullet(t, f"{i + 1}.")
    d.y += 4
    lines("The next meeting is on 19 January at half past seven in the hall. Minutes are on the notice board by the shop.")
    head("Leek and potato soup")
    lines("Mrs Oddy's recipe feeds six and freezes well. You need")
    for t in ("4 large leeks, washed and sliced;", "500 g of floury potatoes, peeled and diced;", "1 litre of vegetable stock;",
              "a knob of butter and a splash of cream."):
        bullet(t)
    d.y += 4
    lines("Soften the leeks in the butter for ten minutes without letting them brown. Add the potatoes and the stock and simmer "
          "until everything is tender. Blend half of it, stir it back in, and finish with the cream and plenty of pepper.")
    head("Junior football")
    lines("The under tens won four of their first six matches and have a new goalkeeper with very large gloves. Training is on "
          "Saturday mornings on the lower field. Parents who can help with lifts or oranges should speak to Coach Ruben.")
    head("Footpath closed by the mill")
    lines("The path between the old mill and the stepping stones is closed until the end of February while the bank is made "
          "safe. Walkers can use the lane past Home Farm instead, which adds about ten minutes. Please keep dogs on a lead "
          "there because the ewes are in the lower pasture.")
    lines("The contractor will replace the broken stile with a gate, so the path will be easier for pushchairs in the spring.")
    head("Lost and found")
    lines("A child's green mitten, a pair of reading glasses and a set of three keys on a wooden fish are waiting behind the "
          "bar in the hall. Anything left at the end of March goes to the charity table.")
    assert d.n == 2 and state["col"] == 1, (d.n, state, d.y)
    # full-width box at the end of page 2
    d.y = state["foot"] + 20
    d.rect(d.left, d.y, d.W - d.right, d.y + 112, 0.9, teal, rgb("eef6f6"))
    d.truth["headings"].append({"text": "Contacts", "level": 1})
    d.text(d.left + 12, d.y + 20, "Contacts", "hebo", 13, teal)
    for i, (k, v) in enumerate((("Editor:", "Philippa Crundale"), ("Hall bookings:", "01632 960 238"),
                                ("Church office:", "01632 960 271"), ("Email:", "messenger@thornbygreen.example"),
                                ("Next issue:", "1 March 2027"), ("Copy deadline:", "12 February 2027"))):
        d.field(k, v, d.left + 12 + 242 * (i // 3), d.y + 40 + 17 * (i % 3), 82, "helv", 9.5)
    d.text(d.left + 12, d.y + 100, "The editor may shorten articles. Views are those of the writers and not of the hall committee.",
           "heit", 8.5)
    d.save()


# ------------------------------------------------------------------------------------------- tool hire

def hire():
    orange, grey = rgb("c4560c"), rgb("5a5a5a")

    def furniture(d):
        d.text(d.left, d.H - 28, "Copperline Tool Hire Ltd. Open Monday to Saturday, 7:30 to 17:30.", "helv", 7.5, grey)
        d.text(d.W - d.right, d.H - 28, f"Agreement H-20618, page {d.n} of {d.pages}", "helv", 7.5, grey, "r")

    d = Doc("u17b_tool_hire_agreement", (595, 842), (48, 48, 46, 48), 2, furniture, "Tool hire agreement")
    d.rect(d.left, 40, d.left + 6, 82, color=None, fill=orange)
    d.text(d.left + 14, 56, "COPPERLINE TOOL HIRE", "hebo", 15, orange)
    d.text(d.left + 14, 69, "Unit 6, Foundry Yard, Eskmouth EK2 8TT", "helv", 8.5, grey)
    d.text(d.left + 14, 80, "hire@copperline.example", "helv", 8.5, grey)
    d.text(d.W - d.right, 58, "Tool Hire Agreement", "hebo", 17, align="r")
    d.truth["headings"].append({"text": "Tool Hire Agreement", "level": 0})
    d.field("Agreement no.", "H-20618", 420, 79, 78, "helv", 9.5)
    d.y = 104

    def section(text, x=None, w=None):
        d.heading(text, 1, "hebo", 10.5, after=0, x=x, w=w, color=orange)
        d.line(x or d.left, d.y + 1, (x or d.left) + (w or d.width), d.y + 1, 0.7, orange)
        d.y += 7

    top, half = d.y, 236
    x2 = d.W - d.right - half
    section("Hirer", d.left, half)
    for k, v in (("Name", "Ambrose Tillotson"), ("Company", "Tillotson Garden Walls"), ("Address", "19 Kiln Terrace"),
                 ("Town", "Eskmouth EK4 1RN"), ("Phone", "01632 960 855"), ("ID seen", "Driving licence")):
        d.field(k, v, d.left, d.y + 9, 62, "helv", 9.5)
        d.y += 15
    low, d.y = d.y, top
    section("Hire period", x2, half)
    for k, v in (("Collected", "Mon 7 December 2026, 08:15"), ("Due back", "Fri 11 December 2026, 17:00"),
                 ("Length", "5 days"), ("Site", "Rear of 2 Chantry Walk"), ("Order ref.", "TGW-119"),
                 ("Issued by", "Marguerite Eastoe")):
        d.field(k, v, x2, d.y + 9, 66, "helv", 9.5)
        d.y += 15
    d.y = max(low, d.y) + 10

    section("Equipment")
    kit = [("BR-207", "Heavy breaker, 110 V, with two points and one chisel", 1, 24.00, 3), ("TR-044", "Site transformer, 3 kVA", 1, 6.50, 3),
           ("MX-131", "Concrete mixer, electric, 130 litre", 1, 18.00, 3), ("WB-300", "Builder's wheelbarrow", 2, 3.25, 3),
           ("LV-018", "Rotary laser level with tripod and staff", 1, 21.00, 3)]
    rows = [["Code", "Description", "Qty", "Rate per day", "Days charged", "Amount"]]
    # five days are charged at the price of three
    rows += [[a, b, str(q), f"{p:.2f}", str(n), f"{q * p * n:.2f}"] for a, b, q, p, n in kit]
    net = sum(q * p * n for _, _, q, p, n in kit)
    waiver = 25.00
    vat = round((net + waiver) * 0.2, 2)
    rows += [["Hire charge", None, None, None, None, f"{net:.2f}"], ["Damage waiver", None, None, None, None, f"{waiver:.2f}"],
             ["VAT at 20%", None, None, None, None, f"{vat:.2f}"],
             ["Total payable", None, None, None, None, f"£{net + waiver + vat:.2f}"]]
    n = len(kit)
    shade = rgb("f6efe9")
    d.table(rows, [54, 215, 34, 64, 68, 64], "llrrrr", size=9.5, pad=(5, 3.4), rule_color=rgb("b9a89b"),
            head_fill=orange, head_color=WHITE, fills={n + 1: shade, n + 2: shade, n + 3: shade, n + 4: shade},
            merges=[(n + k, 0, 1, 5) for k in range(1, 5)], bold_rows=(n + 4,), after=6)
    d.para("Five days are charged as three under our weekly rate. A refundable deposit of £150.00 was taken by card.",
           "helv", 9, after=12)
    section("Options and checks")
    d.y += 9
    for i, (t, on) in enumerate((("Damage waiver accepted", True), ("Delivery and collection by us", False),
                                 ("Safety sheets handed over", True), ("Operation shown to hirer", True),
                                 ("Fuel supplied", False), ("Electrical test in date", True))):
        d.tick(t, on, d.left + 170 * (i % 3), d.y + 17 * (i // 3))
    d.y += 17 + 18
    section("Condition on collection")
    d.para("Mixer drum has old mortar marks inside. One wheelbarrow has a repaired handle. All other items are clean and in "
           "working order.", "helv", 9.5, after=12)
    section("Agreement")
    d.para("I have read the terms on the next page, I have checked the items listed above, and I agree to be bound by this "
           "agreement.", "helv", 9.5, after=20)
    edge = d.W - d.right
    d.field("Hirer's signature", "", d.left, d.y, 88, "helv", 9.5, line_to=360)
    d.field("Date", "", 380, d.y, 30, "helv", 9.5, line_to=edge)
    d.y += 26
    d.field("For Copperline", "", d.left, d.y, 88, "helv", 9.5, line_to=360)
    d.field("Date", "", 380, d.y, 30, "helv", 9.5, line_to=edge)

    d.new_page()
    d.heading("Terms of hire", 1, "hebo", 14, after=8, color=orange)
    terms = [("Period of hire", ["The hire starts when the equipment leaves our yard and ends when it is back in our yard and "
                                 "we have given a receipt.", "Equipment returned after the due time is charged at the full daily "
                                 "rate for each day or part of a day."]),
             ("Care of the equipment", ["You must use the equipment only for the work it was made for, and only as the safety "
                                        "sheet describes.", "You must not repair, alter or lend the equipment. Tell us at once "
                                        "if it stops working, and stop using it.",
                                        "You must keep it locked away or attended at all times."]),
             ("Payment", ["Hire charges and the deposit are due before collection.", "We return the deposit within three working "
                          "days, less any charge for cleaning, loss or damage."]),
             ("Loss and damage", ["Without the damage waiver you pay the full cost of repair or replacement.",
                                  "With the damage waiver you pay the first £75.00 of each accidental damage claim. The waiver "
                                  "does not cover theft, misuse or missing accessories."]),
             ("Our responsibility", ["We test every item before it goes out. If an item fails through no fault of yours, we "
                                     "will exchange it or refund the unused days.",
                                     "We are not liable for lost profit or delay to your work. Nothing in these terms limits "
                                     "liability for death or injury caused by our negligence."]),
             ("Ending the hire early", ["You may return equipment early, but hires of less than one day are charged as one day.",
                                        "We may collect the equipment without notice if you break these terms."])]
    for i, (h, parts) in enumerate(terms):
        d.heading(f"{i + 1}. {h}", 2, "hebo", 9.5, after=2)
        for k, t in enumerate(parts):
            d.item(t, f"{'abc'[k]})", "helv", 9, 11.6, after=2, x=d.left + 14, w=d.width - 14, indent=16)
        d.y += 6
    d.y += 6
    d.heading("Return record", 1, "hebo", 10.5, after=0, color=orange)
    d.line(d.left, d.y + 1, edge, d.y + 1, 0.7, orange)
    d.y += 24
    d.field("Returned on", "", d.left, d.y, 72, "helv", 9.5, line_to=270)
    d.field("Checked by", "", 300, d.y, 62, "helv", 9.5, line_to=edge)
    d.y += 25
    d.field("Extra charges", "", d.left, d.y, 72, "helv", 9.5, line_to=270)
    d.field("Deposit back", "", 300, d.y, 62, "helv", 9.5, line_to=edge)
    d.save()


# ------------------------------------------------------------------------------------------- stock count

def stock():
    def furniture(d):
        d.text(d.left, 34, "BRACKENRIDGE PLUMBING SUPPLY", "cobo", 10)
        d.text(d.W - d.right, 34, f"PAGE {d.n} OF {d.pages}", "cour", 10, align="r")
        d.line(d.left, 40, d.W - d.right, 40, 0.8)
        d.text(d.left, d.H - 26, "RPT-INV-22  PRINTED 12/04/2026 06:10", "cour", 8)
        d.text(d.W - d.right, d.H - 26, "WHITE COPY: OFFICE   YELLOW COPY: FLOOR", "cour", 8, align="r")

    d = Doc("u17b_stock_count_sheet", (792, 612), (40, 40, 52, 40), 2, furniture, "Stock count sheet")
    d.heading("Stock Count Sheet", 0, "hebo", 16, after=8)
    y = d.y + 8
    for i, (k, v) in enumerate((("Warehouse:", "02 Millrace Road"), ("Count date:", "12/04/2026"), ("Count no.:", "SC-1187"),
                                ("Zone:", "C (fittings)"), ("Count type:", "Cycle, blind recount"), ("Supervisor:", "J. Pemberwick"))):
        d.field(k, v, d.left + 245 * (i % 3), y + 14 * (i // 3), 72, "helv", 9.5)
    d.y = y + 14 + 14
    head = ["Bin", "Item no.", "Description", "Unit", "On hand", "Count 1", "Count 2", "Variance", "Remarks"]
    stockrows = [
        ("C-01-1", "104-0050", "Elbow 90 deg copper 1/2 in", "EA", 640, 640, None, ""),
        ("C-01-2", "104-0075", "Elbow 90 deg copper 3/4 in", "EA", 415, 409, 409, "Open bag"),
        ("C-01-3", "104-0100", "Elbow 90 deg copper 1 in", "EA", 188, 188, None, ""),
        ("C-01-4", "106-0050", "Tee copper 1/2 in", "EA", 522, 522, None, ""),
        ("C-02-1", "106-0075", "Tee copper 3/4 in", "EA", 260, 272, 270, "Found in C-02-3"),
        ("C-02-2", "110-0050", "Coupling copper 1/2 in, no stop", "EA", 975, 975, None, ""),
        ("C-02-3", "110-0075", "Coupling copper 3/4 in, no stop", "EA", 610, 600, 600, ""),
        ("C-02-4", "118-2150", "Pipe strap galvanized, two hole", "BX", 44, 44, None, ""),
        ("C-03-1", "221-0050", "Ball valve brass 1/2 in full port", "EA", 96, 95, 95, "One damaged"),
        ("C-03-2", "221-0075", "Ball valve brass 3/4 in full port", "EA", 83, 83, None, ""),
        ("C-03-3", "221-0100", "Ball valve brass 1 in full port", "EA", 31, 31, None, ""),
        ("C-03-4", "224-0050", "Check valve swing 1/2 in", "EA", 28, 28, None, ""),
        ("C-04-1", "224-0075", "Check valve swing 3/4 in", "EA", 19, 21, 21, "Label missing"),
        ("C-04-2", "230-0010", "Hose bibb brass 1/2 in", "EA", 57, 57, None, ""),
        ("C-04-3", "230-0014", "Hose bibb frost free 8 in", "EA", 22, 22, None, ""),
        ("C-04-4", "302-0200", "Trap PVC 2 in", "EA", 140, 140, None, ""),
        ("C-05-1", "302-0150", "Trap PVC 1-1/2 in", "EA", 165, 161, 162, ""),
        ("C-05-2", "305-0150", "Tailpiece PVC 1-1/2 in x 6 in", "EA", 72, 72, None, ""),
        ("C-05-3", "311-0400", "Wax ring with flange", "EA", 118, 118, None, ""),
        ("C-05-4", "311-0420", "Closet bolt set, brass", "ST", 87, 87, None, ""),
        ("C-06-1", "340-0012", "Thread seal tape 1/2 in x 520 in", "RL", 460, 448, 448, "Used by counter"),
        ("C-06-2", "340-0030", "Pipe joint compound 8 oz", "CN", 64, 64, None, ""),
        ("C-06-3", "342-0016", "PVC cement clear 16 oz", "CN", 39, 39, None, "Expires 02/2027"),
        ("C-06-4", "342-0116", "Primer purple 16 oz", "CN", 41, 40, 40, ""),
        ("C-07-1", "360-0500", "Supply line braided 20 in", "EA", 133, 133, None, ""),
        ("C-07-2", "360-0512", "Supply line braided 12 in", "EA", 108, 108, None, ""),
        ("C-07-3", "371-0001", "Escutcheon chrome 1/2 in", "EA", 254, 250, 254, ""),
        ("C-07-4", "371-0003", "Escutcheon chrome 3/4 in", "EA", 197, 197, None, "")]

    def cells(r):
        a, b, c, u, on, c1, c2, rem = r
        diff = (c1 if c2 is None else c2) - on
        return [a, b, c, u, str(on), str(c1), "" if c2 is None else str(c2), f"{diff:+d}" if diff else "0", rem]
    widths = [62, 70, 200, 40, 62, 62, 62, 68, 86]
    opts = dict(font="cour", size=9, pad=(7, 3.6), rules="none", head_rule=0.8, rule_color=BLACK)
    first = 21
    d.table([head] + [cells(r) for r in stockrows[:first]], widths, "lllcrrrrl", **opts)
    d.new_page()
    on = sum(r[4] for r in stockrows)
    c1 = sum(r[5] for r in stockrows)
    diff = sum((r[5] if r[6] is None else r[6]) - r[4] for r in stockrows)
    rows = [head] + [cells(r) for r in stockrows[first:]]
    total = len(rows)
    rows.append(["Zone total", None, None, "", f"{on:,}", f"{c1:,}", "", f"{diff:+d}", ""])
    d.table(rows, widths, "lllcrrrrl", merges=[(total, 0, 1, 3)], bold_rows=(total,), rule_above=total, **opts)
    d.y += 8
    d.heading("Counting rules", 1, "hebo", 11, after=4)
    for t in ("Count every bin twice when count 1 differs from the quantity on hand.",
              "Write the second count without looking at the first.",
              "Open boxes are counted by the piece. Sealed boxes are counted by the printed quantity.",
              "Do not move stock between bins until the supervisor has signed this sheet."):
        d.item(t, None, "helv", 9.5, after=2, indent=12)
    d.y += 22
    for k1, k2 in (("Counted by:", "Badge no.:"), ("Recounted by:", "Badge no.:"), ("Approved by:", "Date and time:")):
        d.field(k1, "", d.left, d.y, 72, "helv", 9.5, line_to=330)
        d.field(k2, "", 370, d.y, 72, "helv", 9.5, line_to=580)
        d.y += 26
    d.save()


if __name__ == "__main__":
    for sub in ("pdf", "truth"):
        (ROOT / sub).mkdir(exist_ok=True)
    tax()
    newsletter()
    hire()
    stock()
