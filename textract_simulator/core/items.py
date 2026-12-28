"""The line items of an invoice or a receipt, found from the words on the page: a row that names columns ("Description, Qty,
Rate, Amount"), the empty strips between the columns below it, and a price in the last column of every item."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .sheet import Bit, Sheet

KINDS = [("QUANTITY", r"\b(qty|quantity|nights|hours|hrs|days|units|pcs|pieces|number|usage|count|copies|characters|words|persons|no\. of \w+)\b|^no\.?$"),
         ("UNIT_PRICE", r"\b(unit|price per|rate|each|per unit)\b"), ("PRICE", r"\b(amount|total|price|cost|charge|value|sum|fee)s?\b"),
         ("PRODUCT_CODE", r"\b(sku|code|part|item (no|code|number|#)|article|ref(erence)?|product no)\b"),
         ("ITEM", r"\b(description|item|product|service|particulars|details|work|activity|treatment|goods|title|name|article|menu|task|garment|dish|service)s?\b")]
STOP = re.compile(r"^\W*(sub-?\s?total|total|net (amount|total)|balance|amount (due|payable)|tax|vat|gst|sales tax|charges before|discount|shipping|delivery charge)\b|"
                  r"\b(sub-?\s?total|total (excl|incl|due|current)\w*|before tax|(sales |lodging )?tax,? \d|vat (at|@|\d)|gst \d)", re.I)
SIGN = "$\u20ac\u00a3\u20b9\u00a5"
_WHOLE = r"(?:\d{1,3}(?:[, '\u2019]\d{2,3})+|\d+)"          # 1,200  1 200  1'200  1,28,920
AMOUNT = re.compile(rf"^-?\(?-?(?:US|A|C|NZ|CA)?[{SIGN}]?\s?-?{_WHOLE}\.\d{{2}}\)?-?$|^-?\(?[{SIGN}]?\s?-?(?:\d{{1,3}}(?:[. ]\d{{3}})+|\d+),\d{{2}}\)?-?$|^-?\u00a5\s?{_WHOLE}$")
FIGURE = re.compile(rf"^-?\(?[{SIGN}]?\s?-?\d[\d.,'\u2019]*\)?(?: ?(?:kWh|x|h|hrs?|days?|pcs|ea|kg|km|l|m|%))?$", re.I)


def number(text: str) -> float:
    t = re.sub(r"[^\d.,]", "", text)
    if "\u00a5" in text:
        t = t.replace(",", "")
    if re.search(r",\d{1,3}$", t) and not re.search(r"^\d{1,3}(,\d{3})+$", t):
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", "") if not re.fullmatch(r"\d{1,3}(\.\d{3})+", t) else t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return 0.0


@dataclass
class _W:
    word: dict
    x0: float
    x1: float
    top: float
    bottom: float
    size: float

    @property
    def text(self) -> str:
        return self.word["Text"]


def _rows(sheet: Sheet) -> list:
    """Every visual row of the page as words, left to right (sizes in the unit of the page's height)."""
    ws = []
    for b in sheet.lines:
        for w in b.words:
            g = w["Geometry"]["BoundingBox"]
            ws.append(_W(w, g["Left"], g["Left"] + g["Width"], g["Top"], g["Top"] + g["Height"], g["Height"]))
    rows: list = []
    for w in sorted(ws, key=lambda w: ((w.top + w.bottom) / 2, w.x0)):
        mid = (w.top + w.bottom) / 2
        row = next((r for r in reversed(rows[-3:]) if abs(sum((q.top + q.bottom) / 2 for q in r) / len(r) - mid) < 0.45 * max(w.size, max(q.size for q in r))), None)
        if row is None:
            rows.append([w])
        else:
            row.append(w)
    return [sorted(r, key=lambda w: w.x0) for r in rows]


def _pieces(row: list, wide: float) -> list:
    out: list = []
    for w in row:
        if out and w.x0 - out[-1][-1].x1 <= wide:
            out[-1].append(w)
        else:
            out.append([w])
    return out


def _flat(ws: list) -> str:
    return " ".join(w.text for w in ws)


def _kind(text: str) -> str:
    return next((k for k, p in KINDS if re.search(p, text.lower())), "OTHER")


def _strips(rows: list, need: float) -> list:
    cover: list = []
    for a, b in sorted((w.x0, w.x1) for r in rows for w in r):
        if cover and a <= cover[-1][1] + 0.0004:
            cover[-1][1] = max(cover[-1][1], b)
        else:
            cover.append([a, b])
    return [(a[1] + b[0]) / 2 for a, b in zip(cover, cover[1:]) if b[0] - a[1] >= need]


def listed(sheet: Sheet, aspect: float = 0.77) -> list:
    """[[(kind, label, value), ...] per item] below the first row that names columns; [] when there is none."""
    rows = _rows(sheet)
    for h, head in enumerate(rows):
        size = max(w.size for w in head)
        letter = 0.5 * size / aspect                    # about the width of a letter, in the unit of the page's width
        names = _pieces(head, 1.6 * letter)
        kinds = [_kind(_flat(p)) for p in names]
        known = max((k for k, q in enumerate(kinds) if q in ("PRICE", "UNIT_PRICE")), default=-1) + 1
        names, kinds = names[:known], kinds[:known]
        if len(names) < 2 or len(set(kinds) - {"OTHER"}) < 2 or not {"PRICE", "UNIT_PRICE"} & set(kinds) or any(FIGURE.match(_flat(p)) for p in names) \
                or sum(len(p) for p in names) > 4 * len(names):
            continue
        found = _below(rows, h, letter)
        if found:
            return found
    return []


def _below(rows: list, h: int, letter: float) -> list:
    size = max(w.size for w in rows[h])
    names = _pieces(rows[h], 1.6 * letter)
    # what stands on the row right of the price column belongs to something else on the page
    end = max(k for k, p in enumerate(names) if _kind(_flat(p)) in ("PRICE", "UNIT_PRICE"))
    head = [w for p in names[:end + 1] for w in p]
    left, right = head[0].x0 - 6 * letter, head[-1].x1 + 6 * letter
    body, last = [], max(w.bottom for w in head)
    for row in rows[h + 1:]:
        row = [w for w in row if w.x0 >= left and w.x1 <= right]
        if not row:
            continue
        if min(w.top for w in row) - last > 5 * size:
            break
        if STOP.search(_flat(row)) and len(_pieces(row, 1.6 * letter)) <= 3 and AMOUNT.match(row[-1].text):
            break
        if body and row[0].x0 > (head[0].x0 + head[-1].x1) / 2 and AMOUNT.match(row[-1].text) and len(_pieces(row, 1.6 * letter)) <= 2:
            break                                   # sums under the last columns, whatever they are called
        body.append(row)
        last = max(w.bottom for w in row)
    priced = [r for r in body if AMOUNT.match(r[-1].text) and len(_pieces(r, 1.6 * letter)) >= 2]
    if not priced:
        return []
    full = max(len(_pieces(r, 1.6 * letter)) for r in priced)
    wide = [r for r in priced if len(_pieces(r, 1.6 * letter)) >= max(2, full - 1)]
    cuts = _strips([head, *wide], 0.7 * letter)
    # a strip with nothing over it in the header is a gap between two words that happen to stand above each other
    middle = lambda w: (w.x0 + w.x1) / 2
    cuts = [c for k, c in enumerate(cuts) if any(c <= middle(w) < (cuts + [9.0])[k + 1] for w in head)]
    if not cuts:
        return []
    at = lambda w: sum((w.x0 + w.x1) / 2 >= c for c in cuts)
    n = len(cuts) + 1
    title = {c: [w for w in head if at(w) == c] for c in range(n)}
    kinds = {c: _kind(_flat(title[c])) if title[c] else "OTHER" for c in range(n)}
    cells = [{c: [w for w in r if at(w) == c] for c in range(n)} for r in priced]
    figures = lambda c: sum(bool(FIGURE.match(_flat(r[c]))) for r in cells if r[c]) >= 0.6 * max(1, sum(bool(r[c]) for r in cells))
    for c, k in kinds.items():
        if k in ("QUANTITY", "UNIT_PRICE", "PRICE") and not figures(c):
            kinds[c] = "ITEM" if k == "QUANTITY" and re.search(r"number|units", _flat(title[c]), re.I) and "ITEM" not in kinds.values() else "OTHER"
    if kinds[n - 1] != "PRICE":                         # the last column holds what a line costs, whatever it is called
        kinds[n - 1] = "PRICE"
    for c in [c for c, k in kinds.items() if k == "PRICE"][:-1]:
        kinds[c] = "UNIT_PRICE" if "UNIT_PRICE" not in kinds.values() else "OTHER"
    for c in range(n):                                  # "No." is a quantity ("Garment, No., Price") unless it numbers the rows
        if kinds[c] == "QUANTITY" and re.fullmatch(r"no\.?", _flat(title[c]), re.I) and (c == 0 or list(kinds.values()).count("QUANTITY") > 1):
            kinds[c] = "OTHER"
    if "QUANTITY" not in kinds.values() or "UNIT_PRICE" not in kinds.values():      # a column by another name, that multiplies to the amount
        plain = [c for c in range(n - 1) if kinds[c] in ("OTHER", "QUANTITY", "UNIT_PRICE") and figures(c)]
        for a in plain:
            for b in plain:
                rows_ab = [r for r in cells if r[a] and r[b] and r[n - 1]]
                fit = [abs(number(_flat(r[a])) * number(_flat(r[b])) - number(_flat(r[n - 1]))) < 0.02 * max(1.0, number(_flat(r[n - 1]))) for r in rows_ab]
                if a != b and len(fit) >= 2 and sum(fit) >= 0.8 * len(fit) and kinds[a] != "UNIT_PRICE" and kinds[b] != "QUANTITY" and (
                        kinds[a] == "QUANTITY" or kinds[b] == "UNIT_PRICE" or a < b):
                    kinds[a], kinds[b] = "QUANTITY", "UNIT_PRICE"
    words = {c: sum(len(re.findall(r"[^\W\d]", _flat(r[c]))) for r in cells) for c in range(n - 1) if not figures(c)}
    if not words:
        return []
    names = [c for c, k in kinds.items() if k == "ITEM" and c in words]
    item = max(names or words, key=lambda c: words[c])
    for c in names:
        if c != item:
            kinds[c] = "PRODUCT_CODE" if "PRODUCT_CODE" not in kinds.values() and any(re.search(r"\d", _flat(r[c])) for r in cells) else "OTHER"
    kinds[item] = "ITEM"
    x_item = min([w.x0 for r in cells for w in r[item]] or [left])
    # (lines of one item stand closer to each other than items do)
    base = lambda r: max(w.bottom for w in r)
    pitch = sorted(base(b) - base(a) for a, b in zip(body, body[1:])) or [size]
    out: list = []
    before = None
    lead: list = []                                     # text above the middle of a row whose other cells stand at its middle
    for row in body:
        cell = {c: [w for w in row if at(w) == c] for c in range(n)}
        price = cell[n - 1] and AMOUNT.match(_flat(cell[n - 1]))
        bare = all(at(w) == item for w in row)
        if price and (cell[item] or lead and base(row) - base(lead) <= 1.3 * size):
            if not cell[item]:
                cell[item], lead = lead, []
                out.append({"cells": cell, "more": [], "middle": True})
            else:
                out.append({"cells": cell, "more": []})
        elif out and bare and out[-1].get("middle") and base(row) - base(before) <= 1.3 * size:
            out[-1]["more"] += row
        elif out and not price and before is not None and row[0].x0 >= x_item - letter and bare and \
                base(row) - base(before) <= max(1.45 * size, 1.05 * pitch[0]) and base(row) - base(before) <= 1.9 * size:
            out[-1]["more"] += row
        elif bare:
            lead = row
        before = row
    result = []
    for it in out:
        line = []
        for c in range(n):
            ws = it["cells"][c] + (it["more"] if c == item else [])
            if ws:
                line.append((kinds[c], Bit([w.word for w in title[c]]) if title[c] else None, Bit([w.word for w in ws])))
        it = next(k for k, q in enumerate(line) if q[0] == "ITEM")
        m = re.search(r"\b(SKU|Item no\.?|Part no\.?|Code):?\s+(\S*\d\S*)", line[it][2].flat)
        if m and "PRODUCT_CODE" not in kinds.values():
            line.insert(1, ("PRODUCT_CODE", line[it][2].cut(m.start(1), m.start(2) - 1), line[it][2].cut(*m.span(2))))
        result.append(line)
    return result


def receipt(sheet: Sheet) -> list:
    """The lines of a till receipt: a name at the left and a price at the right, before the first total; "2 @ 3.95  7.90" may stand
    below the name, with the price or without it."""
    out: list = []
    name: list = []                                     # a name whose price stands in the row below it
    above = None
    for row in _rows(sheet):
        bottom = max(w.bottom for w in row)
        tight = above is not None and bottom - above <= 1.35 * max(w.size for w in row)
        above = bottom
        text = _flat(row)
        if re.search(r"\b(sub-?\s?total|total|amount due|balance)\b", text, re.I):
            break
        whole = r"(\d+(?:[.,]\d+)?) ?(?:@|x|X|\u00d7) ?(\S*\d\S*)(?: ?(?:ea|each)\.?)?"
        last = row[-1] if AMOUNT.match(row[-1].text) and not re.fullmatch(whole, text) else None
        rest = row[:-1] if last else row
        if last and rest and rest[-1].text in SIGN:
            rest = rest[:-1]
        m = re.fullmatch(whole, _flat(rest)) if rest else None
        bit = lambda ws: Bit([w.word for w in ws])
        if m:
            line = bit(rest)
            parts = [("QUANTITY", None, line.cut(*m.span(1))), ("UNIT_PRICE", None, line.cut(*m.span(2)))]
            if last and name:
                out.append([("ITEM", None, bit(name)), ("PRICE", None, bit([last])), *parts])
            elif out and not last:
                out[-1] += parts
            name = []
            continue
        if last and rest and re.search("[A-Za-z]{2}", _flat(rest)):
            amount = []
            if re.fullmatch(r"\d{1,3}x?", rest[0].text) and len(rest) > 1:
                amount, rest = rest[:1], rest[1:]
            out.append([("ITEM", None, bit(rest)), ("PRICE", None, bit([last]))] + ([("QUANTITY", None, bit(amount))] if amount else []))
            name = []
        elif not re.search("[A-Za-z]{2}", text) or ":" in text and not name:
            name = []
        elif out and tight and not name and (text[0].islower() or row[0].x0 > out[-1][0][2].box()[0] + 0.01):
            out[-1][0] = ("ITEM", None, Bit(out[-1][0][2].words + [w.word for w in row]))      # "w/ rye toast" under its dish
        else:
            name = name + row if tight and name else row
    return out
