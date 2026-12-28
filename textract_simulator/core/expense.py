"""AnalyzeExpense: what an invoice or a receipt says, in Textract's fields. Which types there are, their order, their
grouping and how an address is taken apart come from recorded answers (tests/fixtures/api/recorded/papers)."""
from __future__ import annotations

import re
import statistics
import uuid
from typing import Optional

from .items import AMOUNT, listed, number, receipt
from .parties import (
    CONTACT,
    COUNTRY,
    RECEIVER,
    SHIP,
    VENDOR,
    addresses,
    by_phone,
    letterhead,
    one_line,
    place,
    plain_block,
)
from .queries import KINDS
from .sheet import Bit, Sheet, geometry

LABELS = [      # the first pattern that fits a label names the field
    ("DUE_DATE", r"\b(due date|payment due|date due|due on|due by|(please )?pay by)\b"), ("ORDER_DATE", r"\border date\b"), ("DELIVERY_DATE", r"\b(delivery|ship(ping|ment)?) date\b"),
    ("PO_NUMBER", r"\b(p\.?o\.?|purchase order|your (order|ref(erence)?)|customer (po|order))\b(?!.*date)"), ("PAYMENT_TERMS", r"\b(payment )?terms?\b(?!.*condition)"),
    ("INVOICE_RECEIPT_DATE", r"\b(invoice date|date of issue|issue date|bill date|receipt date|date issued|issued( on)?$|(?<!service )(?<!ready )date)\b(?!.*of birth)"),
    ("ACCOUNT_NUMBER", r"\b(account|acct)\.? (no|number|#)"), ("CUSTOMER_NUMBER", r"\b(customer|client) (no|number|id|#)"),
    ("INVOICE_RECEIPT_ID", r"\b(tax invoice|invoice|receipt|bill|folio|(fee|debit|credit) note|statement|order confirmation|confirmation|check|ticket|work order)( (no|number|id|#)\b\.?|\s*#|$)|^(no|number|check|receipt)\.?$"),
    ("SUBTOTAL", r"\bsub-?\s?total\b|^net (amount|total)$|^total net$|^sum$|\b(total|amount|charges?) (before|excl\w*\.?|without) (vat|gst|tax)\b"), ("GRATUITY", r"\b(tip|gratuity)\b"), ("DISCOUNT", r"\bdiscount\b"),
    ("SHIPPING_HANDLING_CHARGE", r"^(shipping|freight|delivery|postage|shipping (&|and) handling)( (fee|charge|cost)s?)?$"),
    ("TAX", r"^total (tax|vat|gst)$|^(?!.*(before|excl|total))(\w+ ){0,4}(tax|vat|gst|hst)\b(?! ?(id|no|number|reg|payer|invoice))"), ("AMOUNT_DUE", r"\b(net|amount|balance|total) (due|owing|payable)\b|^payable$|^(to pay|total due)$"), ("AMOUNT_PAID", r"\b(amount paid|paid|cash|debit card|credit card)\b"),
    ("TOTAL", r"\b(grand )?total\b(?!.*(quantity|qty|weight))"), ("TAX_PAYER_ID", r"^(abn|ein|vat (no|reg)|tax id|tin)\b"),
]
MONEY = ("SUBTOTAL", "GRATUITY", "DISCOUNT", "SHIPPING_HANDLING_CHARGE", "TAX", "AMOUNT_DUE", "TOTAL")
ORDER = ["ACCOUNT_NUMBER", "AMOUNT_DUE", "AMOUNT_PAID", "CUSTOMER_NUMBER", "DELIVERY_DATE", "DISCOUNT", "DUE_DATE", "GRATUITY", "INVOICE_RECEIPT_DATE",
         "INVOICE_RECEIPT_ID", "TAX_PAYER_ID", "VENDOR_ABN_NUMBER", "RECEIVER_ABN_NUMBER", "ORDER_DATE", "PO_NUMBER", "PAYMENT_TERMS",
         "RECEIVER_ADDRESS", "RECEIVER_NAME", "RECEIVER_PHONE", "SHIPPING_HANDLING_CHARGE", "SUBTOTAL", "TAX", "TOTAL", "VENDOR_ADDRESS",
         "VENDOR_NAME", "VENDOR_PHONE", "OTHER"]
WITH_CURRENCY = ("SUBTOTAL", "TAX", "TOTAL", "AMOUNT_DUE", "AMOUNT_PAID")
COLUMNS = [("QUANTITY", r"\b(qty|quantity|nights|hours|hrs|days|units|pcs)\b"), ("UNIT_PRICE", r"\b(unit|price per|rate|each)\b"),
           ("PRICE", r"\b(amount|total|price|cost|charge)s?\b"), ("PRODUCT_CODE", r"\b(sku|code|part|item (no|code|number|#)|article|ref(erence)?)\b"),
           ("ITEM", r"\b(description|item|product|service|particulars|details|work|activity)s?\b")]
PLACE = re.compile(r"(?P<city>[A-Z][\w.'\- ]*?,?)\s+(?P<state>[A-Z]{2,3})\s+(?P<zip>\d{4,5}(?:-\d{4})?,?)(?:\s+(?P<country>[A-Z][A-Za-z. ]+))?$")
CURRENCY = [("\u20ac", "EUR"), ("\u00a3", "GBP"), ("\u20b9", "INR"), ("\u00a5", "JPY")]
PARTIES = [("RECEIVER_BILL_TO", r"^(bill(ed)?|invoice|sold)[ -]?to:?$"), ("RECEIVER_SHIP_TO", r"^(ship|deliver)[ -]?(to|address):?$"),
           ("RECEIVER", r"^(customer|client):?$"), ("VENDOR", r"^(from|vendor|supplier|seller|remit to|issued by|billed by):?$")]


def text_blocks(sheet: Sheet, word_page: Optional[int]) -> list:
    """The page, its lines and words, as invoices and identity papers carry them: without RotationAngle; in a one-call
    answer only the words have a Page (word_page, which AnalyzeID counts from 0), in a job's answer (None) every block."""
    some = [b for b in sheet.blocks if b["BlockType"] in ("PAGE", "LINE", "WORD")]
    keep, out = {b["Id"] for b in some}, []
    for b in some:
        page = b.get("Page", 1) if word_page is None else word_page if b["BlockType"] == "WORD" else None
        new = {k: v for k, v in b.items() if k != "Page"}
        new["Geometry"] = {k: v for k, v in b["Geometry"].items() if k != "RotationAngle"}
        if b["BlockType"] == "PAGE" and b.get("Relationships"):
            new["Relationships"] = [{"Type": "CHILD", "Ids": [i for i in b["Relationships"][0]["Ids"] if i in keep]}]
        out.append({**new, **({"Page": page} if page is not None else {})})
    return out


TOTALS = re.compile(r"\b(sub-?\s?total|total|tax|vat|amount due|balance|net amount|discount|deposit|shipping)\b", re.I)


class Expense:
    """The fields of one page."""

    def __init__(self, sheet: Sheet, page: int, confidence: float, given: dict = {}):  # noqa: B006
        self.s, self.page, self.conf, self.given = sheet, page, float(confidence), given
        self.groups: list = []
        self.fields: list = []
        self.used: set = set()
        self.items = self._items()
        self._parties()
        self._labels()
        self._loose()

    # -- output
    def _found(self, bit: Bit, text: str = "") -> dict:
        out = {"Text": text or bit.text}
        if bit.words:
            out["Geometry"] = geometry(bit.box())
        out["Confidence"] = self.conf
        return out

    def _field(self, kind: str, label, value: Bit, group=None, text: str = "") -> dict:
        out = {"Type": {"Text": kind, "Confidence": self.conf}}
        if label is not None:
            out["LabelDetection"] = self._found(label)
        out["ValueDetection"] = self._found(value, text) if value.words or text else {"Text": "", "Confidence": self.conf}
        out["PageNumber"] = self.page
        if kind in WITH_CURRENCY and self.currency:
            out["Currency"] = {"Code": self.currency}
        if group:
            out["GroupProperties"] = [{"Types": [group[0]], "Id": group[1]}]
        return out

    def add(self, kind: str, label, value: Bit, group=None):
        (self.groups if group else self.fields).append(self._field(kind, label, value, group))

    @property
    def currency(self) -> str:
        text = " ".join(b.flat for b in self.s.lines)
        for sign, code in CURRENCY:
            if sign in text:
                return code
        if "$" not in text:
            return ""
        return "AUD" if re.search(r"\bABN\b|Australia", text) else "CAD" if "Canada" in text else "SGD" if "Singapore" in text else "USD"

    # -- line items
    def _items(self) -> list:
        named = listed(self.s)
        if named:
            return named
        out = []
        last: dict = {}                         # the columns of the table before, for one that goes on without a header
        for heads, rows in self.s.tables:
            if not heads and rows:
                known = last if len(rows[0]) == last.get("columns") else {}
                kinds = known.get("kinds") or self._columns(rows)
                if kinds:
                    out += [[(kinds[c], (known.get("label") or {}).get(c), b) for c, b in sorted(row.items()) if b.words] for row in rows
                            if AMOUNT.match((row.get(max(row)) or Bit([])).flat) and not TOTALS.search(row[min(row)].flat)
                            and any(b.words for c, b in row.items() if kinds[c] == "ITEM")]
                continue
            names = {c: " ".join(rows[h][c].flat for h in sorted(heads) if c in rows[h]) for c in (rows[0] if rows else {})} if heads else {}
            kinds: dict = {}
            for c, name in names.items():
                kinds[c] = next((k for k, p in COLUMNS if re.search(p, name.lower())), "OTHER")
            if "ITEM" not in kinds.values() and "PRICE" in kinds.values() and len(kinds) >= 3 and kinds.get(1) == "OTHER":
                kinds[1] = "ITEM"               # "Lane | Weight band | Rate | Total": the first column names the thing
            if "ITEM" not in kinds.values() or not {"PRICE", "UNIT_PRICE"} & set(kinds.values()):
                continue
            both = [c for c, k in kinds.items() if k == "ITEM"]
            if len(both) > 1:                   # "Item" beside "Description": the short one holds codes
                code = min(both, key=lambda c: sum(len(r[c].flat) for r in rows if c in r))
                kinds[code] = "PRODUCT_CODE"
            prices = [c for c, k in kinds.items() if k == "PRICE"]
            for c in prices[:-1]:
                kinds[c] = "UNIT_PRICE" if "UNIT_PRICE" not in kinds.values() and re.search("price|rate", names[c].lower()) else "OTHER"
            label = {c: next((rows[h][c] for h in sorted(heads) if c in rows[h] and rows[h][c].words), None) for c in names}
            item = next(c for c, k in kinds.items() if k == "ITEM")
            last = {"columns": len(names), "kinds": kinds, "label": label}
            for i, row in enumerate(rows):
                if i in heads or not row.get(item) or not row[item].words or re.search(r"^(sub)?total|^tax\b", row[item].flat.lower()):
                    continue
                cells = [(kinds.get(c, "OTHER"), label.get(c), b) for c, b in sorted(row.items()) if b.words]
                if not any(k in ("PRICE", "UNIT_PRICE") for k, _, _ in cells):
                    continue
                m = re.search(r"\b(SKU|Item no\.?|Part no\.?|Code):?\s+(\S*\d\S*)", row[item].flat)
                if m and "PRODUCT_CODE" not in kinds.values():
                    cells.insert(1, ("PRODUCT_CODE", row[item].cut(m.start(1), m.start(2) - 1), row[item].cut(*m.span(2))))
                out.append(cells)
        return out or receipt(self.s)

    @staticmethod
    def _columns(rows: list) -> dict:
        """The kinds of the columns of a table without a header, from what stands in them; {} when it is no list of goods.
        At the right the amount; the unit price and the quantity are the columns that multiply to it."""
        width = max(len(r) for r in rows)
        column = {c: [r[c].flat for r in rows if c in r and r[c].words] for c in rows[0]}
        if width < 3 or not column.get(width) or not all(AMOUNT.match(t) for t in column[width]):
            return {}
        figures = [c for c in list(column)[:-1] if column[c] and all(re.fullmatch(r"[$\u20ac\u00a3]?[\d,]+(\.\d+)?", t) for t in column[c])]
        kinds = dict.fromkeys(column, "OTHER")
        kinds[width] = "PRICE"
        for q in figures:
            for u in figures:
                good = [abs(number(r[q].flat) * number(r[u].flat) - number(r[width].flat)) < 0.02 for r in rows if q in r and u in r and width in r]
                if q < u and good and sum(good) >= 0.7 * len(good):
                    kinds[q], kinds[u] = "QUANTITY", "UNIT_PRICE"
        words = [c for c in column if kinds[c] == "OTHER" and column[c] and statistics.fmean(len(re.findall("[A-Za-z]", t)) for t in column[c]) > 4]
        if not words:
            return {}
        kinds[max(words, key=lambda c: statistics.fmean(map(len, column[c])))] = "ITEM"
        code = next((c for c in column if kinds[c] == "OTHER" and column[c] and all(re.fullmatch(r"(?=.*\d)[\w./-]{4,}", t) and not KINDS["date"].search(t) for t in column[c])), None)
        if code:
            kinds[code] = "PRODUCT_CODE"
        return kinds

    # -- parties
    def _parties(self):
        found = {}
        for b in self.s.lines:
            role = next((r for r, p in PARTIES if re.match(p, b.flat.strip().lower())), None)
            if role and re.match(r"(from|to|for)\b", b.flat.lower()) and any(       # "From   Harbor Inn", "To   County Airport"
                    o is not b and abs(o.box()[1] - b.box()[1]) < 0.5 * (b.box()[3] - b.box()[1]) and o.box()[0] > b.box()[2]
                    and not any(re.match(p, o.flat.strip().lower()) for _, p in PARTIES) for o in self.s.lines):
                continue
            if role and role not in found:
                block: list = []
                for x in self.s.under(b, 9):
                    if block and place(block[-1].flat):     # city, state and zip code end an address, or the country after them
                        if COUNTRY.match(x.flat):
                            block.append(x)
                        break
                    if not self._labelled(x):
                        block.append(x)
                if block:
                    found[role] = (b, block)
        for k, v in self.s.pairs:               # "Customer: Briarwood Medical Clinic" beside "Service Address: ..."
            if v.words and "RECEIVER_BILL_TO" not in found and "RECEIVER" not in found and re.match(r"(customer|client|guest|bill to)( name)?:?$", k.flat.lower()):
                where = next((b for a, b in self.s.pairs if b.words and re.match(r"(service|customer|billing|mailing|street) address:?$|address:?$", a.flat.lower())), None)
                found["RECEIVER"] = (k, [v] + ([where] if where else []))
        head, usual = letterhead(self.s, set()), sorted(b.box()[3] - b.box()[1] for b in self.s.lines)
        if "VENDOR" not in found and (head is None or head.box()[3] - head.box()[1] < 1.5 * usual[len(usual) // 2]):    # no name in large
            # letters at the top (perhaps a logo): the paper's owner may stand at its foot
            foot = next((a for a in addresses(self.s, set()) if a.name and a.lines[0].box()[1] > 0.85), None)
            if foot:
                found["VENDOR"] = (None, foot.block)
        if not {"RECEIVER", "RECEIVER_BILL_TO"} & set(found):       # "Customer   Orla Brannock", "Guest Name | Mr. Rohan Vaidyanath"
            for row in self.s.rows():
                for a, b in zip(row, row[1:]):
                    if re.match(r"(customer|client|guest|patient|member)( name)?:?$", a.flat, re.I) and re.fullmatch(r"(?:[A-Z][\w.'-]*\s?){2,5}", b.flat) and "RECEIVER" not in found:
                        x0, _, _, y1 = b.box()
                        label = next((q for q in self.s.lines if re.match(r"address:?$", q.flat, re.I) and 0 <= q.box()[1] - y1 < 0.03), None)
                        rest = [q for q in self.s.lines if label and abs(q.box()[0] - x0) < 0.012 and -0.006 < q.box()[1] - label.box()[1] < 0.03]
                        found["RECEIVER"] = (a, [b, *rest])
        if "VENDOR" not in found:
            for b in self.s.lines[:5]:          # "Harborview Grand Hotel - 850 Embarcadero Way, Seattle, WA 98101"
                m = re.match(r"([A-Z][^\d|]*?)\s+[-|]\s+(\d.*)$", b.flat)
                if m and PLACE.search(b.flat):
                    found["VENDOR"] = (None, [b.cut(*m.span(1)), b.cut(*m.span(2))])
                    break
        if "VENDOR" not in found:
            top = [one_line(b) or b for b in self.s.lines if b.words[0]["Id"] not in self.s.cell_words][:7]
            at = next((i for i, b in enumerate(top) if PLACE.search(b.flat.split(" - ")[-1])), None)
            if at:
                name = next((b for b in top[:at] if not re.search(r"^(tax )?invoice|receipt|order|statement|quote|confirmation|\d", b.flat.lower())), None)
                top_name = letterhead(self.s, set())
                if name and top_name and name.words[0]["Id"] != top_name.words[0]["Id"]:
                    name = None                     # the address under another name than the letterhead's is the customer's
                if name:
                    street = [b for b in top[top.index(name) + 1:at] if re.search(r"\d", b.flat) and not self._labelled(b)]
                    found["VENDOR"] = (None, [name, *street, top[at]])
            elif top and re.search(r"\b(inc|ltd|llc|co|corp|company|hotel|store|shop)\b", top[0].flat.lower()):
                found["VENDOR"] = (None, top[:1])
        self.head = letterhead(self.s, {w["Id"] for r, (_, block) in found.items() if r != "VENDOR" for b in block for w in b.words})
        self._other_parties(found)
        for role in ("RECEIVER_BILL_TO", "RECEIVER_SHIP_TO", "RECEIVER", "VENDOR"):
            if role in found:
                self._party(role, *found[role])
        for role, (label, block) in found.items():
            if role == "RECEIVER" and label is not None and label.flat.rstrip(":").lower() not in ("customer", "client"):
                self.used.update(w["Id"] for w in label.words)
            self.used.update(w["Id"] for b in block for w in b.words)
        self.receiver_at = [block[-1].box()[1] for role, (_, block) in found.items() if role != "VENDOR"]
        self.vendor = [b for b in found["VENDOR"][1] if b.words] if "VENDOR" in found else []
        self.vendor_bottom = max((b.box()[3] for b in found["VENDOR"][1] if b.words), default=0) if "VENDOR" in found else 0

    def _other_parties(self, found: dict):
        """The parties whose address has no heading, or one the names above do not know."""
        taken = {w["Id"] for _, block in found.values() for b in block for w in b.words} | {w["Id"] for cells in self.items for _, _, b in cells for w in b.words}
        free = []
        for a in addresses(self.s, taken):
            role = next((r for r, p in (("RECEIVER", RECEIVER), ("VENDOR", VENDOR), ("RECEIVER_SHIP_TO", SHIP)) if a.label and p.match(a.label.flat)), None)
            if role and role not in found and not (role == "RECEIVER" and "RECEIVER_BILL_TO" in found):
                found[role] = (a.label, a.block)
            elif not role:
                free.append(a)
        if "VENDOR" not in found and free:
            own = [a for a in free if self.head and (a.name is None or a.name.words[0]["Id"] == self.head.words[0]["Id"])]      # under the letterhead's name, or no name
            a = min(own or free, key=lambda a: (not a.contact, a.lines[0].box()[1]))
            found["VENDOR"] = (None, a.block)
            free.remove(a)
        if "VENDOR" not in found and (block := by_phone(self.s, taken)):
            found["VENDOR"] = (None, block)
        if "VENDOR" not in found and self.head:
            line = min((b for b in self.s.lines if 0 <= b.box()[1] - self.head.box()[3] < 4 * (self.head.box()[3] - self.head.box()[1]) and "," in b.flat
                        and re.match(r"(\d|unit|suite|po box|level|shop)", b.flat, re.I) and not CONTACT.search(b.flat)), key=lambda b: b.box()[1], default=None)
            if line:                                # "14 Lantern Court, Smithfield, Dublin 7": no postcode, but under the name
                found["VENDOR"] = (None, [self.head, line])
        if "VENDOR" not in found and self.head and re.search(r"\b(invoice|receipt|bill|statement|quot(e|ation)|folio|total|amount due|balance due)\b", " ".join(
                b.flat for b in self.s.lines), re.I):
            found["VENDOR"] = (None, [self.head])
        if not {"RECEIVER", "RECEIVER_BILL_TO"} & set(found):
            a = next((a for a in free if a.name), None)
            used = taken | {w["Id"] for _, block in found.values() for b in block for w in b.words} | ({w["Id"] for w in self.head.words} if self.head else set())
            block = a.block if a else plain_block(self.s, used)
            if block and (a or self.head):
                found["RECEIVER"] = (None, block)

    def _party(self, role: str, label, block: list):
        group, side = (role, str(uuid.uuid4())), "VENDOR" if role == "VENDOR" else "RECEIVER"
        name: Optional[Bit] = block[0]
        if re.match(r"\d", block[0].flat) and len(block) > 1:
            block = [Bit([]), *block]
        if not block[0].words:                  # an address without a name: a vendor's is on the letterhead
            name = self.head if side == "VENDOR" else None
        inside = [b for b in block[1:] if not re.match(r"(attn|accounts payable)", b.flat.lower())]
        at = next((i for i, b in enumerate(inside) if re.search(r"\d|^c/o\b", b.flat)), None)
        address = inside[at:] if at is not None else inside if len(block) >= 3 and label is None else []
        whole = Bit([w for b in block for w in b.words])
        if address:
            self.add("ADDRESS", label, whole, group)
            last = address[-1]
            m = PLACE.search(last.flat)
            if not m and len(address) > 1:          # "20457 Hamburg" and a line with the country
                spot = next((i for i, b in enumerate(address) if place(b.flat)), None)
                if spot is not None:
                    m, last = place(address[spot].flat), address[spot]
                    if spot:
                        self.add("STREET", None, Bit([w for b in address[:spot] for w in b.words]), group)
                    self.add("CITY", None, last.cut(*m.span("city")), group)
                    if "state" in m.re.groupindex and m["state"]:
                        self.add("STATE", None, last.cut(*m.span("state")), group)
                    self.add("ZIP_CODE", None, last.cut(*m.span("zip")), group)
                    if spot + 1 < len(address):
                        self.add("COUNTRY", None, address[spot + 1], group)
                    m = None
            if m:
                before = [w for b in address[:-1] for w in b.words] + last.cut(0, m.start()).words
                city = m["city"]
                if "," in city.rstrip(","):         # "Suite 400, Portland, OR": the street goes up to the last comma
                    cut = city.rstrip(",").rindex(",") + 1
                    before += last.cut(m.start(), m.start() + cut).words
                    start = m.start() + cut + 1
                else:
                    start = m.start()
                if before:
                    self.add("STREET", None, Bit(before), group)
                self.add("CITY", None, last.cut(start, m.end("city")), group)
                self.add("STATE", None, last.cut(*m.span("state")), group)
                self.add("ZIP_CODE", None, last.cut(*m.span("zip")), group)
                if m["country"]:
                    self.add("COUNTRY", None, last.cut(*m.span("country")), group)
        if name:
            self.add("NAME", label if not address else None, name, group)
        if address:
            self.add("ADDRESS_BLOCK", None, Bit([w for b in address for w in b.words]), group)
            self.add(f"{side}_ADDRESS", label, whole)
        if name:
            self.add(f"{side}_NAME", None, name)

    def _labelled(self, b: Bit) -> bool:
        return bool(re.match(r"[A-Za-z .#/-]{2,24}:", b.flat)) and not b.flat.lower().startswith("attn")

    # -- labels
    def _labels(self):
        body = {id(b) for cells in self.items for _, _, b in cells}
        loose = []
        item_words = {w["Id"] for cells in self.items for _, _, b in cells for w in b.words}
        seen: set = set()
        pairs = [(k, v) for k, v in self.s.pairs]
        for heads, rows in self.s.tables:
            for i, row in enumerate(rows):
                full = [b for _, b in sorted(row.items()) if b.words]
                if i not in heads and len(full) == 2 and not {id(b) for b in full} & body:
                    pairs.append((full[0], full[1]))
        for row in self.s.rows():               # "Subtotal      19.05"
            words = [w for b in row for w in b.words]
            if len(words) >= 2 and AMOUNT.match(words[-1]["Text"]) and re.search("[A-Za-z]", words[0]["Text"]):
                n = 2 if len(words) > 2 and words[-2]["Text"] in "$\u20ac\u00a3" else 1
                near: list = []                 # the words just before the amount, not what else stands on the row
                for w in reversed(words[:-n]):
                    g = w["Geometry"]["BoundingBox"]
                    if near and near[0]["Geometry"]["BoundingBox"]["Left"] - g["Left"] - g["Width"] > 3.5 * g["Width"] / max(1, len(w["Text"])):
                        break
                    near.insert(0, w)
                pairs.insert(0, (Bit(near), Bit(words[-n:])))
        for b in self.s.lines:                  # "Order Date: March 18, 2026 Customer PO: PO-88342 ..."
            at = [m.span(1) for m in re.finditer(r"(?:^|\s)([A-Z][A-Za-z.]*(?: [A-Z][A-Za-z.]*){0,2}:)(?=\s)", b.flat)]
            if len(at) >= 2:
                for (a, z), nxt in zip(at, [x for x, _ in at[1:]] + [len(b.flat) + 1]):
                    if z + 1 < nxt - 1:
                        loose.append((b.cut(a, z), b.cut(z + 1, nxt - 1)))
            elif re.fullmatch(r"payment terms:?", b.flat.lower()) and (rest := self.s.under(b, 9)):
                loose.append((b, Bit([w for x in rest for w in x.words])))
        for b in self.s.lines:                  # "Order Confirmation #OC-1", "Check 77", "No. 10482", "ABN 47 612"
            m = re.match(r"(.*?[A-Za-z.#])\s+(#?[A-Z]{0,4}[\w/-]*\d[\w/-]*(?: \d{2,4})*)$", b.flat)
            if m and len(m[1].split()) <= 3 and not AMOUNT.match(m[2]) and not self._labelled(b) and not re.match(r"(net|due in) \d", b.flat, re.I):
                loose.append((b.cut(*m.span(1)), b.cut(*m.span(2))))
            elif re.fullmatch(r"cash|debit card|credit card", b.flat.lower()):
                self.add("AMOUNT_PAID", b, Bit([]))
        for label, value in self._near() + loose + pairs:
            ids = {w["Id"] for w in value.words}
            if ids & item_words or ids & seen or not ids and any(f["Type"]["Text"] == "INVOICE_RECEIPT_DATE" for f in self.fields) or any(w["Id"] in self.used for w in label.words):
                continue
            name = label.flat.strip().rstrip(":").lower()
            kind = next((k for k, p in LABELS if re.search(p, name)), None)
            if kind in MONEY and not (value.words and AMOUNT.match(value.words[-1]["Text"])):
                kind = None if kind != "TAX" else kind
                if kind is None and not value.words:
                    continue
            if kind is None and name == "payment" and re.search(r"\d+ days|\bnet\b", value.flat, re.I):
                kind = "PAYMENT_TERMS"
            if kind == "AMOUNT_PAID" and value.words and not re.search(r"\d", value.flat):
                continue
            if kind == "INVOICE_RECEIPT_ID" and value.words and not re.search(r"\d", value.flat):
                kind = None
            if kind == "INVOICE_RECEIPT_DATE" and not KINDS["date"].search(value.flat):
                kind = None
            if kind == "PAYMENT_TERMS" and "\n" in value.text:       # "30 days net" and a sentence below it that is not part of the terms
                first = value.cut(0, len(value.text.split("\n")[0]))
                if first.box()[2] - first.box()[0] < 0.6 * (value.box()[2] - value.box()[0]):
                    value = first
            if re.search(r"\b(tel|phone|telephone)\b", name) and KINDS["phone"].search(value.flat):
                near = any(abs(label.box()[1] - y) < 0.12 for y in self.receiver_at)
                far = near if not self.vendor_bottom else label.box()[1] > self.vendor_bottom + 0.05
                kind = "RECEIVER_PHONE" if far else "VENDOR_PHONE"
                m = re.match(r"[+(\d][+()\d .-]*\d", value.flat)
                value = value.cut(*m.span()) if m else value            # not the email address behind it
            if kind is None:
                if not label.words or not value.words or len(label.words) > 5:
                    continue
                kind = "OTHER"
            if kind == "TAX_PAYER_ID" and name.startswith("abn"):
                side = "RECEIVER" if any(f["Type"]["Text"] == "VENDOR_ABN_NUMBER" for f in self.fields) else "VENDOR"
                self.add(f"{side}_ABN_NUMBER", label, value)
            seen |= ids
            self.add(kind, label, value)

    def _near(self) -> list:
        """Labels without a colon, with the value beside them or, in a row of small headings, below them."""
        out = []
        rows = self.s.rows()
        named = lambda b: next((k for k, p in LABELS if len(b.words) <= 4 and re.search(p, b.flat.lower().rstrip(":")) and not re.search(r"\d", b.flat)), None)
        fits = lambda k, b: (KINDS["date"].match(b.flat) is not None if k.endswith("_DATE") else AMOUNT.match(b.flat) is not None if k in MONEY else
                             re.search(r"\d", b.flat) is not None and len(b.words) <= 3 if k.endswith(("_ID", "_NUMBER")) else not named(b))
        for row in rows:
            for i, b in enumerate(row):
                kind = named(b)
                if not kind:
                    continue
                x0, y0, x1, y1 = b.box()
                right = row[i + 1] if i + 1 < len(row) and row[i + 1].box()[0] - x1 < 0.3 else None
                below = min((o for o in self.s.lines if (abs(o.box()[0] - x0) < 0.012 or abs(o.box()[0] + o.box()[2] - x0 - x1) < 0.012) and 0 <= o.box()[1] - y1 < 1.6 * (y1 - y0)), key=lambda o: o.box()[1], default=None)
                value = next((o for o in (right, below) if o is not None and fits(kind, o) and not self._labelled(o)), None)
                if value is not None:
                    out.append((b, value))
        return out

    def _loose(self):
        """What stands without a label: the phone number under a shop's name, the date of a receipt."""
        have = {f["Type"]["Text"] for f in self.fields}
        if "INVOICE_RECEIPT_DATE" not in have and "ORDER_DATE" not in have:                 # "Oberwilen, 3 November 2026"
            b = next((b for b in self.s.lines if re.match(r"[A-Z]\w+(?: [A-Z]\w+)?, (.+)$", b.flat) and KINDS["date"].fullmatch(b.flat.split(", ", 1)[1])), None)
            if b:
                self.add("INVOICE_RECEIPT_DATE", None, b.cut(b.flat.index(", ") + 2, len(b.flat)))
                have.add("INVOICE_RECEIPT_DATE")
        for b in self.s.lines:
            m = re.search(r"\b(?:call|phone|telephone|tel)\b[.:]?(?: us on| us at)? ([+(\d][+()\d -]{7,}\d)", b.flat, re.I)
            if m and not {"VENDOR_PHONE", "RECEIVER_PHONE"} & have and not any(f["Type"]["Text"] == "VENDOR_PHONE" for f in self.fields) and b.box()[1] > 0.5:
                self.add("VENDOR_PHONE", None, b.cut(*m.span(1)))
                break
        for b in self.s.lines:                  # an order's own number and date stand for the receipt's when it has no other
            for want, p in (("INVOICE_RECEIPT_ID", r"(order (?:number|no\.?|#|id):?) (\S*\d\S*)$"), ("INVOICE_RECEIPT_DATE", r"(order date:?) (.*\d{4})$")):
                m = re.match(p, b.flat, re.I)
                if m and want not in have and re.search(r"\breceipt\b", " ".join(x.flat for x in self.s.lines[:8]), re.I):
                    self.add(want, b.cut(*m.span(1)), b.cut(*m.span(2)))
                    have.add(want)
        for b in self.s.lines:                  # a phone number under the vendor's address, or in the letterhead
            m = re.search(r"(?:^|\b(tel|phone|telephone|ph|t|customer service)\b[.:]*\s*)([+(\d][+()\d .-]{7,}\d)(?=$|\s+[a-z])", b.flat, re.I)
            if m and "VENDOR_PHONE" not in have and self.vendor and KINDS["phone"].search(m[2]) and not KINDS["date"].search(m[2]):
                x0, y0, x1, y1 = Bit([w for v in self.vendor for w in v.words]).box()
                a0, b0, a1, _ = b.box()
                if -0.03 < b0 - y1 < 0.08 and (abs(a0 - x0) < 0.02 or abs(a0 + a1 - x0 - x1) < 0.03 or abs(a1 - x1) < 0.02):
                    self.add("VENDOR_PHONE", b.cut(*m.span(1)) if m[1] else None, b.cut(*m.span(2)))
                    have.add("VENDOR_PHONE")
        for b in self.s.lines[:9]:
            if any(w["Id"] in self.used for w in b.words):
                continue
            if "VENDOR_PHONE" not in have and not self.vendor and re.fullmatch(r"[+()\d\s.-]{9,20}", b.flat) and not KINDS["date"].search(b.flat) and not re.search(r"\d{1,2}-\d{1,2}-\d{4}", b.flat):
                self.add("VENDOR_PHONE", None, b)
                have.add("VENDOR_PHONE")
            elif "INVOICE_RECEIPT_DATE" not in have and "ORDER_DATE" not in have and (m := KINDS["date"].match(b.flat)):
                self.add("INVOICE_RECEIPT_DATE", None, b.cut(0, len(m[1])))
                have.add("INVOICE_RECEIPT_DATE")

    def document(self, index: int, blocks: bool = True, first_page: Optional[int] = 1) -> dict:
        rank = {k: i for i, k in enumerate(ORDER)}
        summary = self.groups + sorted(self.fields, key=lambda f: rank.get(f["Type"]["Text"], 99))
        for f in summary:
            given = self.given.get(f["Type"]["Text"])
            if given is not None:
                f["ValueDetection"]["Text"] = given
        missing = [k for k, v in self.given.items() if v and not any(f["Type"]["Text"] == k for f in summary)]
        summary += [self._field(k, None, Bit([]), None, self.given[k]) for k in missing]
        lines = []
        for cells in self.items:
            fields = [self._field(k, label, value) for k, label, value in cells]
            words = [w for _, _, b in cells for w in b.words]
            row = Bit(sorted(words, key=lambda w: (round(w["Geometry"]["BoundingBox"]["Top"], 2), w["Geometry"]["BoundingBox"]["Left"])))
            fields.append(self._field("EXPENSE_ROW", None, row, None, row.flat))
            lines.append({"LineItemExpenseFields": fields})
        out = {"ExpenseIndex": index, "SummaryFields": summary, "LineItemGroups": [{"LineItemGroupIndex": 1, "LineItems": lines}]}
        if blocks:
            out["Blocks"] = text_blocks(self.s, first_page)
        return out
