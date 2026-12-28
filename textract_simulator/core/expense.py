"""AnalyzeExpense: what an invoice or a receipt says, in Textract's fields. Which types there are, their order, their
grouping and how an address is taken apart come from recorded answers (tests/fixtures/api/recorded/papers)."""
from __future__ import annotations

import re
import uuid
from typing import Optional

from .queries import KINDS
from .sheet import Bit, Sheet, geometry

LABELS = [      # the first pattern that fits a label names the field
    ("DUE_DATE", r"\b(due date|payment due|date due|due on)\b"), ("ORDER_DATE", r"\border date\b"), ("DELIVERY_DATE", r"\b(delivery|ship(ping|ment)?) date\b"),
    ("PO_NUMBER", r"\b(p\.?o\.?|purchase order)\b(?!.*date)"), ("PAYMENT_TERMS", r"\b(payment )?terms\b(?!.*condition)"),
    ("INVOICE_RECEIPT_DATE", r"\b(invoice date|date of issue|issue date|bill date|receipt date|date issued|(?<!service )date)\b(?!.*of birth)"),
    ("ACCOUNT_NUMBER", r"\b(account|acct)\.? (no|number|#)"), ("CUSTOMER_NUMBER", r"\b(customer|client) (no|number|id|#)"),
    ("INVOICE_RECEIPT_ID", r"\b(invoice|receipt|bill|order confirmation|confirmation|check|ticket|work order)( (no|number|id|#)\b\.?|\s*#|$)|^(no|check|receipt)\.?$"),
    ("SUBTOTAL", r"\bsub-?\s?total\b"), ("GRATUITY", r"\b(tip|gratuity)\b"), ("DISCOUNT", r"\bdiscount\b"),
    ("SHIPPING_HANDLING_CHARGE", r"^(shipping|freight|delivery|postage|shipping (&|and) handling)( (fee|charge|cost)s?)?$"),
    ("TAX", r"^(sales )?(tax|vat|gst|hst)\b(?! ?(id|no|number|reg|payer|invoice))"), ("AMOUNT_DUE", r"\b(amount|balance) due\b"), ("AMOUNT_PAID", r"\b(amount paid|paid|cash|debit card|credit card)\b"),
    ("TOTAL", r"\b(grand )?total\b(?!.*(quantity|qty|weight))"), ("TAX_PAYER_ID", r"^(abn|ein|vat (no|reg)|tax id|tin)\b"),
]
MONEY = ("SUBTOTAL", "GRATUITY", "DISCOUNT", "SHIPPING_HANDLING_CHARGE", "TAX", "AMOUNT_DUE", "TOTAL")
ORDER = ["ACCOUNT_NUMBER", "AMOUNT_DUE", "AMOUNT_PAID", "CUSTOMER_NUMBER", "DELIVERY_DATE", "DISCOUNT", "DUE_DATE", "GRATUITY", "INVOICE_RECEIPT_DATE",
         "INVOICE_RECEIPT_ID", "TAX_PAYER_ID", "VENDOR_ABN_NUMBER", "RECEIVER_ABN_NUMBER", "ORDER_DATE", "PO_NUMBER", "PAYMENT_TERMS",
         "RECEIVER_ADDRESS", "RECEIVER_NAME", "RECEIVER_PHONE", "SHIPPING_HANDLING_CHARGE", "SUBTOTAL", "TAX", "TOTAL", "VENDOR_ADDRESS",
         "VENDOR_NAME", "VENDOR_PHONE", "OTHER"]
WITH_CURRENCY = ("SUBTOTAL", "TAX", "TOTAL", "AMOUNT_DUE", "AMOUNT_PAID")
COLUMNS = [("QUANTITY", r"\b(qty|quantity|nights|hours|units|pcs)\b"), ("UNIT_PRICE", r"\b(unit|price per|rate|each)\b"),
           ("PRICE", r"\b(amount|total|price|cost|charge)\b"), ("PRODUCT_CODE", r"\b(sku|code|part|item (no|code|number|#)|article)\b"),
           ("ITEM", r"\b(description|item|product|service|particulars|details)\b")]
PLACE = re.compile(r"(?P<city>[A-Z][\w.'\- ]*?,?)\s+(?P<state>[A-Z]{2,3})\s+(?P<zip>\d{4,5}(?:-\d{4})?,?)(?:\s+(?P<country>[A-Z][A-Za-z. ]+))?$")
CURRENCY = [("\u20ac", "EUR"), ("\u00a3", "GBP"), ("\u20b9", "INR"), ("\u00a5", "JPY")]
PARTIES = [("RECEIVER_BILL_TO", r"^(bill(ed)?|invoice|sold)[ -]?to:?$"), ("RECEIVER_SHIP_TO", r"^(ship|deliver)[ -]?(to|address):?$"),
           ("RECEIVER", r"^(customer|client):?$"), ("VENDOR", r"^(from|vendor|supplier|seller|remit to):?$")]
AMOUNT = re.compile(r"^-?\(?(?:US|A|C)?[$\u20ac\u00a3\u20b9\u00a5]?\s?-?\d[\d,]*\.\d{2}\)?$")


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
        out = []
        for heads, rows in self.s.tables:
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
        return out or self._receipt_items()

    def _receipt_items(self) -> list:
        """Lines of a receipt: a name at the left, a price at the right, before the first total."""
        out = []
        for row in self.s.rows():
            text = " ".join(b.flat for b in row)
            if re.search(r"\b(sub-?\s?total|total|amount due|balance)\b", text, re.I):
                break
            words = [w for b in row for w in b.words]
            if len(words) < 2 or not AMOUNT.match(words[-1]["Text"]) or not re.search("[A-Za-z]{2}", text):
                continue
            name, cells = words[:-1], []
            if name[-1]["Text"] in "$\u20ac\u00a3":
                name = name[:-1]
            amount = []
            if re.fullmatch(r"\d{1,3}x?", name[0]["Text"]) and len(name) > 1:
                amount, name = name[:1], name[1:]
            cells = [("ITEM", None, Bit(name)), ("PRICE", None, Bit(words[-1:]))]
            if amount:
                cells.append(("QUANTITY", None, Bit(amount)))
            out.append(cells)
        return out

    # -- parties
    def _parties(self):
        found = {}
        for b in self.s.lines:
            role = next((r for r, p in PARTIES if re.match(p, b.flat.strip().lower())), None)
            if role and role not in found:
                block: list = []
                for x in self.s.under(b, 9):
                    if not self._labelled(x):
                        block.append(x)
                        if PLACE.search(x.flat):            # city, state and zip code end an address
                            break
                if block:
                    found[role] = (b, block)
        for k, v in self.s.pairs:               # "Customer: Briarwood Medical Clinic" beside "Service Address: ..."
            if v.words and "RECEIVER_BILL_TO" not in found and "RECEIVER" not in found and re.match(r"(customer|client|guest|bill to)( name)?:?$", k.flat.lower()):
                where = next((b for a, b in self.s.pairs if b.words and re.match(r"(service|customer|billing|mailing|street) address:?$", a.flat.lower())), None)
                found["RECEIVER"] = (k, [v] + ([where] if where else []))
        if "VENDOR" not in found:
            for b in self.s.lines[:5]:          # "Harborview Grand Hotel - 850 Embarcadero Way, Seattle, WA 98101"
                m = re.match(r"([A-Z][^\d|]*?)\s+[-|]\s+(\d.*)$", b.flat)
                if m and PLACE.search(b.flat):
                    found["VENDOR"] = (None, [b.cut(*m.span(1)), b.cut(*m.span(2))])
                    break
        if "VENDOR" not in found:
            top = [b for b in self.s.lines if b.words[0]["Id"] not in self.s.cell_words][:7]
            at = next((i for i, b in enumerate(top) if PLACE.search(b.flat.split(" - ")[-1])), None)
            if at:
                name = next((b for b in top[:at] if not re.search(r"^(tax )?invoice|receipt|order|statement|quote|confirmation|\d", b.flat.lower())), None)
                if name:
                    street = [b for b in top[top.index(name) + 1:at] if re.search(r"\d", b.flat) and not self._labelled(b)]
                    found["VENDOR"] = (None, [name, *street, top[at]])
            elif top and re.search(r"\b(inc|ltd|llc|co|corp|company|hotel|store|shop)\b", top[0].flat.lower()):
                found["VENDOR"] = (None, top[:1])
        for role in ("RECEIVER_BILL_TO", "RECEIVER_SHIP_TO", "RECEIVER", "VENDOR"):
            if role in found:
                self._party(role, *found[role])
        for role, (label, block) in found.items():
            if role == "RECEIVER" and label is not None and label.flat.rstrip(":").lower() not in ("customer", "client"):
                self.used.update(w["Id"] for w in label.words)
            self.used.update(w["Id"] for b in block for w in b.words)
        self.receiver_at = [block[0].box()[1] for role, (_, block) in found.items() if role != "VENDOR"]
        self.vendor_bottom = max((b.box()[3] for b in found["VENDOR"][1]), default=0) if "VENDOR" in found else 0

    def _party(self, role: str, label, block: list):
        group, side = (role, str(uuid.uuid4())), "VENDOR" if role == "VENDOR" else "RECEIVER"
        name = block[0]
        inside = [b for b in block[1:] if not re.match(r"(attn|c/o|accounts payable)", b.flat.lower())]
        at = next((i for i, b in enumerate(inside) if re.search(r"\d", b.flat)), None)
        address = inside[at:] if at is not None else []
        whole = Bit([w for b in block for w in b.words])
        if address:
            self.add("ADDRESS", label, whole, group)
            last = address[-1]
            m = PLACE.search(last.flat)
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
        self.add("NAME", label if not address else None, name, group)
        if address:
            self.add("ADDRESS_BLOCK", None, Bit([w for b in address for w in b.words]), group)
            self.add(f"{side}_ADDRESS", label, whole)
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
                pairs.append((Bit(words[:-1]), Bit(words[-1:])))
        for b in self.s.lines:                  # "Order Date: March 18, 2026 Customer PO: PO-88342 ..."
            at = [m.span(1) for m in re.finditer(r"(?:^|\s)([A-Z][A-Za-z.]*(?: [A-Z][A-Za-z.]*){0,2}:)(?=\s)", b.flat)]
            if len(at) >= 2:
                for (a, z), nxt in zip(at, [x for x, _ in at[1:]] + [len(b.flat) + 1]):
                    if z + 1 < nxt - 1:
                        loose.append((b.cut(a, z), b.cut(z + 1, nxt - 1)))
            elif re.fullmatch(r"payment terms:?", b.flat.lower()) and (rest := self.s.under(b, 9)):
                loose.append((b, Bit([w for x in rest for w in x.words])))
        for b in self.s.lines:                  # "Order Confirmation #OC-1", "Check 77", "No. 10482", "ABN 47 612"
            m = re.match(r"(.*?[A-Za-z.])\s+(#?[A-Z]{0,4}[\w/-]*\d[\w/-]*(?: \d{2,4})*)$", b.flat)
            if m and len(m[1].split()) <= 3 and not AMOUNT.match(m[2]) and not self._labelled(b):
                loose.append((b.cut(*m.span(1)), b.cut(*m.span(2))))
            elif re.fullmatch(r"cash|debit card|credit card", b.flat.lower()):
                self.add("AMOUNT_PAID", b, Bit([]))
        for label, value in loose + pairs:
            ids = {w["Id"] for w in value.words}
            if ids & item_words or ids & seen or not ids and any(f["Type"]["Text"] == "INVOICE_RECEIPT_DATE" for f in self.fields) or any(w["Id"] in self.used for w in label.words):
                continue
            name = label.flat.strip().rstrip(":").lower()
            kind = next((k for k, p in LABELS if re.search(p, name)), None)
            if kind in MONEY and not (value.words and AMOUNT.match(value.words[-1]["Text"])):
                kind = None if kind != "TAX" else kind
                if kind is None and not value.words:
                    continue
            if kind == "INVOICE_RECEIPT_DATE" and not KINDS["date"].search(value.flat):
                kind = None
            if re.search(r"\b(tel|phone|telephone)\b", name):
                near = any(abs(label.box()[1] - y) < 0.12 for y in self.receiver_at)
                far = near if not self.vendor_bottom else label.box()[1] > self.vendor_bottom + 0.05
                kind = "RECEIVER_PHONE" if far else "VENDOR_PHONE"
            if kind is None:
                if not label.words or not value.words or len(label.words) > 5:
                    continue
                kind = "OTHER"
            if kind == "TAX_PAYER_ID" and name.startswith("abn"):
                side = "RECEIVER" if any(f["Type"]["Text"] == "VENDOR_ABN_NUMBER" for f in self.fields) else "VENDOR"
                self.add(f"{side}_ABN_NUMBER", label, value)
            seen |= ids
            self.add(kind, label, value)

    def _loose(self):
        """What stands without a label: the phone number under a shop's name, the date of a receipt."""
        have = {f["Type"]["Text"] for f in self.fields}
        for b in self.s.lines[:9]:
            if any(w["Id"] in self.used for w in b.words):
                continue
            if "VENDOR_PHONE" not in have and re.fullmatch(r"[+()\d\s.-]{9,20}", b.flat):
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
