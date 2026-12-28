"""Who is who on an invoice: address blocks anywhere on the page, and which of them is the vendor's."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from .sheet import Bit, Sheet

STATE = re.compile(r"(?P<city>[A-Z][\w.'\- ]*?,?)\s+(?P<state>[A-Z]{2,3})\s+(?P<zip>\d{4,5}(?:-\d{4})?,?)(?:\s+(?P<country>[A-Z][A-Za-z. ]+))?$")
OTHERS = [re.compile(p) for p in (       # Germany, France ...; the United Kingdom; Canada; Singapore
    r"^(?:[A-Z]{1,2}-)?(?P<zip>\d{4,5}) (?P<city>[A-Z\u00c0-\u00dd][^\W\d]+(?:[ -][A-Za-z\u00c0-\u00ff.]+){0,3})(?:, (?P<country>[A-Z][a-z]+(?: [A-Z][a-z]+)?))?$",
    r"(?P<city>[A-Z][A-Za-z.' -]*?),?\s+(?P<zip>[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2})$",
    r"(?P<city>[A-Z][\w.' -]*?),?\s+(?P<state>[A-Z]{2})\s+(?P<zip>[A-Z]\d[A-Z] \d[A-Z]\d)$",
    r"^(?P<city>Singapore)\s+(?P<zip>\d{6})$",
    r"(?:^|, )(?P<zip>\d{4} ?[A-Z]{2}) (?P<city>[A-Z][a-z]+(?:[ -][A-Z]?[a-z]+){0,3})$",                # the Netherlands
    r"^(?P<city>)(?P<zip>[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2})$",                                          # a UK postcode on a line of its own
    r"^(?P<city>[A-Z][a-z]+(?: [A-Z][a-z]+)?) (?P<zip>\d{6})(?:, (?P<state>[A-Z][a-z]+(?: [A-Z][a-z]+)?))?$",             # India
    r"(?:^|, )(?P<city>(?!Invoice|Order|Receipt|January|February|March|April|May|June|July|August|September|October|November|December)"
    r"[A-Z][a-z]+(?: [A-Z][a-z]+){0,2}) (?P<zip>\d{4})$")]                                             # New Zealand, Australia, Denmark
COUNTRY = re.compile(r"^(Germany|France|Spain|Italy|Austria|Switzerland|Netherlands|The Netherlands|Belgium|Ireland|United Kingdom|UK|USA|United States|Canada|"
                     r"Australia|New Zealand|Singapore|Japan|India|Sweden|Norway|Denmark|Finland|Portugal|Poland|Deutschland)$", re.I)
RECEIVER = re.compile(r"^(bill(ed)?|invoiced?|sold|issued|charge)[ -]?to:?$|^(for|to|customer|client|guest|buyer|patient|tenant|account holder):?$", re.I)
VENDOR = re.compile(r"^(from|vendor|supplier|seller|remit to|issued by|provider):?$", re.I)
SHIP = re.compile(r"^(ship|deliver)(ed)?[ -]?(to|address):?$", re.I)
TITLE = re.compile(r"\b(invoice|receipt|statement|quot(e|ation)|estimate|folio|bill|order|confirmation|page \d|copy|duplicate|paid|date|total|thank)\b", re.I)
CONTACT = re.compile(r"@|\bwww\.|^\W*(tel|phone|telephone|fax|mobile)\b|^[+()\d][+()\d .-]{8,}$", re.I)


STREET = re.compile(r"\b(road|rd|street|st|avenue|ave|lane|ln|drive|dr|boulevard|blvd|court|ct|way|place|pl|parkway|pkwy|pike|highway|hwy|suite|floor|terrace|circle)\b", re.I)


def place(text: str) -> Optional[re.Match]:
    """The city, state and zip code at the end of a line of an address."""
    return STATE.search(text) or next((m for p in OTHERS if (m := p.search(text)) and not (p is OTHERS[0] and STREET.search(text))), None)


@dataclass
class Address:
    label: Optional[Bit]
    name: Optional[Bit]
    lines: list                     # street ... city, country
    contact: bool                   # a phone number or email address stands right under it

    @property
    def block(self) -> list:
        return [self.name or Bit([]), *self.lines]            # an empty piece where no name is printed


def _aligned(a: Bit, b: Bit) -> bool:
    p, q = a.box(), b.box()
    return abs(p[0] - q[0]) < 0.012 or abs(p[0] + p[2] - q[0] - q[2]) < 0.024 or abs(p[2] - q[2]) < 0.006


ONE_LINE = re.compile(r"((?:\d+[A-Za-z]?|P\.? ?O\.? Box \d+|Unit \d+)[^|]*?, ?[A-Z][\w .'-]+?,? (?:[A-Z]{2} \d{5}(?:-\d{4})?|[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}|[A-Z]{2,3} \d{4}))(?=\s|$)"
                      r"|([A-Z][a-z]+ \d+[a-z]?, \d{4,5}(?: ?[A-Z]{2})? [A-Z][a-z]+)(?=\s|$)")


def one_line(b: Bit) -> Optional[Bit]:
    """A whole address in one line that says more than that ("PO Box 7710, Fenton, KS 67099   Customer service 620-555-0173")."""
    m = ONE_LINE.search(b.flat)
    return b.cut(*m.span()) if m and len(b.words) > len(m[0].split()) else None


def addresses(sheet: Sheet, taken: set) -> list:
    """Every address on the page that is not taken: the line with the city, and the lines above it in the same column."""
    out = []
    free, whole = [], {}
    for b in sheet.lines:
        if not {w["Id"] for w in b.words} & taken:
            free.append(one_line(b) or b)
            whole[id(free[-1])] = b                 # a line stands under another as a whole, also when only its address counts
    for at in free:
        if not place(at.flat) or len(at.words) > 12:
            continue
        above, top, label = [], at, None
        for b in sorted((b for b in free if b.box()[3] <= at.box()[1] + 0.004 and b is not at), key=lambda b: -b.box()[1]):
            size = top.box()[3] - top.box()[1]
            gap = top.box()[1] - b.box()[3]
            if gap > 2.6 * size or len(above) == 5:
                break
            if not _aligned(b, whole.get(id(top), top)) or CONTACT.search(b.flat):
                continue
            if RECEIVER.match(b.flat) or VENDOR.match(b.flat) or SHIP.match(b.flat):
                label = b
                break
            if gap > 1.3 * size or b.flat.endswith(":") or TITLE.search(b.flat) and len(b.words) <= 3 or place(b.flat):
                break
            above.insert(0, b)
            top = b
        lines, name = [*above, at], None
        if above and not re.match(r"\d", above[0].flat) and not re.match(r"(p\.? ?o\.? box|suite|floor|unit)\b", above[0].flat, re.I) and (
                len(above) > 1 or not re.search(r"\d", above[0].flat)):
            name, lines = above[0], [*above[1:], at]
        lines = [b for b in lines if not re.match(r"(attn|c/o|accounts payable)", b.flat, re.I)]
        below = sorted((b for b in free if 0 <= b.box()[1] - at.box()[3] + 0.004 < 5 * (at.box()[3] - at.box()[1]) and _aligned(b, at)), key=lambda b: b.box()[1])
        if below and COUNTRY.match(below[0].flat):
            lines.append(below[0])
            below = below[1:]
        if len(lines) > 1 or re.match(r"\d+ \S+|.*\d.*,", at.flat):
            out.append(Address(label, name, lines, any(CONTACT.search(b.flat) for b in below[:2])))
    return out


def plain_block(sheet: Sheet, taken: set) -> Optional[list]:
    """A name and an address without a postcode or a heading ("Ms Orlaith Penhallow / The Old Creamery / Ballytrust / Co. Kildare"):
    three to six short lines set close under each other in the upper part of the page."""
    free = [b for b in sheet.lines if not {w["Id"] for w in b.words} & taken and b.box()[1] < 0.45]
    for first in free:
        if re.search(r"\d|:|,$", first.flat) or not 2 <= len(first.words) <= 6 or not all(w["Text"][:1].isupper() or len(w["Text"]) < 4 for w in first.words) \
                or TITLE.search(first.flat) or first.box()[0] > 0.6:
            continue
        block, size = [first], first.box()[3] - first.box()[1]
        for b in sorted((b for b in free if b.box()[1] > first.box()[1]), key=lambda b: b.box()[1]):
            if abs(b.box()[0] - first.box()[0]) > 0.004 or not 0 <= b.box()[1] - block[-1].box()[3] + 0.3 * size < 1.3 * size:
                continue
            if ":" in b.flat or CONTACT.search(b.flat) or len(b.words) > 6 or abs(b.box()[3] - b.box()[1] - size) > 0.35 * size:
                break
            block.append(b)
        if 3 <= len(block) <= 6:
            return block
    return None


def by_phone(sheet: Sheet, taken: set) -> Optional[list]:
    """A name over a street over a phone number, wherever they stand ("Swanbridge Dry Cleaners / 3 Weir Street, Ballycorrin / (020) 915 0162")."""
    free = [b for b in sheet.lines if not {w["Id"] for w in b.words} & taken]
    for at in free:
        if not re.match(r"(?:(?:tel|phone|telephone|ph|t)\b[.:]*\s*)?[+(\d][+()\d .-]{8,}$", at.flat, re.I):
            continue
        up = sorted((b for b in free if 0 < at.box()[1] - b.box()[1] < 5 * (at.box()[3] - at.box()[1]) and _aligned(b, at)), key=lambda b: -b.box()[1])
        street = [b for b in up[:3] if re.search(r"\d", b.flat) and re.search(r"[A-Za-z]{3}", b.flat)]
        name = next((b for b in up[:4] if not re.search(r"\d", b.flat) and b.box()[1] < min([q.box()[1] for q in street] or [1.0])), None)
        if street and name:
            return [name, *reversed(street)]
    return None


def letterhead(sheet: Sheet, taken: set) -> Optional[Bit]:
    """The largest text in the upper part of the page that is no title: whose paper this is."""
    size = lambda b: b.box()[3] - b.box()[1]
    some = [b for b in sheet.lines if b.box()[1] < 0.3 and not TITLE.search(b.flat) and re.search(r"[A-Za-z]{2}", b.flat) and len(b.words) <= 8
            and not place(b.flat) and not CONTACT.search(b.flat) and not {w["Id"] for w in b.words} & taken]
    if not some:
        return None
    best = max(some, key=lambda b: (round(size(b), 3), -b.box()[1]))
    usual = sorted(map(size, sheet.lines))[len(sheet.lines) // 2]
    return best if size(best) > 1.25 * usual or best is min(some, key=lambda b: b.box()[1]) and best.box()[1] < 0.08 else None
