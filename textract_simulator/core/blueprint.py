"""Blueprints: the rules their schemas must keep, which of them a document matches, and the values of their fields. The
messages are recorded; the values are looked up on the page by the field's name and description, where Textract Insights
asks a language model."""
from __future__ import annotations

import json
import re

from . import pii
from .expense import Expense
from .identity import printed
from .identity import read as identity
from .queries import Page, answer, words
from .sheet import Sheet, iso

HEAD = "The provided blueprint schema is not valid. Blueprint has invalid schema\n1 "
WRONG_FORM = HEAD + "JSON schema incompatible with Textract Blueprint schema"
_SIZE = "failed to satisfy constaint: Member must be 1-{} characters long and contain only letters, numbers and common special characters"
MONEY = re.compile(r"invoice|receipt|bill|purchase|order|expense|quote")
PARTIES = {"VENDOR_NAME", "VENDOR_ADDRESS", "VENDOR_PHONE", "RECEIVER_NAME", "RECEIVER_ADDRESS", "RECEIVER_PHONE", "RECEIVER_TAX_ID", "TAX_PAYER_ID"}
PAPERS = re.compile(r"driver|licen[sc]e|passport|identity|identification|id card")
IDENTITY = [                            # the same for identity papers: a field of AnalyzeID, or the label printed on the card
    (r"first name", "FIRST_NAME"), (r"middle name", "MIDDLE_NAME"), (r"given name", "FIRST_NAME+MIDDLE_NAME"), (r"last name|surname|family name", "LAST_NAME"),
    (r"suffix", "SUFFIX"), (r"(licen[sc]e|document|passport|card|id) (number|no|id)", "DOCUMENT_NUMBER"), (r"expir", "EXPIRATION_DATE"),
    (r"date of birth|birth date|dob", "DATE_OF_BIRTH"), (r"issue date|date of issue|date issued", "DATE_OF_ISSUE"), (r"\bclass$", "CLASS"),
    (r"state name|issuing state", "STATE_NAME"), (r"^city", "CITY_IN_ADDRESS"), (r"^state$", "STATE_IN_ADDRESS"), (r"zip|postal", "ZIP_CODE_IN_ADDRESS"),
    (r"address", "ADDRESS"), (r"county", "COUNTY"), (r"restriction", "RESTRICTIONS"), (r"endorsement", "ENDORSEMENTS"), (r"place of birth", "?place of birth"),
    (r"mrz", "MRZ_CODE"), (r"^(sex|gender)", "?sex"), (r"eye", "?eyes"), (r"hair", "?hair"), (r"height", "?hgt|height"), (r"weight", "?wgt|weight"),
    (r"authority", "?authority"), (r"nationality", "?nationality")]
COLUMNS = {"amount": "PRICE", "price": "PRICE", "total": "PRICE", "quantity": "QUANTITY", "unit price": "UNIT_PRICE", "product code": "PRODUCT_CODE",
           "description": "ITEM", "item": "ITEM", "product description": "ITEM", "product name": "ITEM", "name": "ITEM"}
SUMMARY = [                             # what a field of an invoice's blueprint is called -> the field AnalyzeExpense has for it
    (r"(customer|buyer|receiver|client).*tax", "RECEIVER_TAX_ID"), (r"(vendor|supplier|seller).*tax|^tax id", "TAX_PAYER_ID"),
    (r"(customer|buyer|receiver|client).*address", "RECEIVER_ADDRESS"), (r"(customer|buyer|receiver|client)( company)?( name)?$", "RECEIVER_NAME"),
    (r"(vendor|supplier|seller|merchant).*address", "VENDOR_ADDRESS"), (r"(vendor|supplier|seller|merchant)( name)?$", "VENDOR_NAME"),
    (r"(vendor|supplier|seller|merchant).*phone", "VENDOR_PHONE"), (r"due date|payment due", "DUE_DATE"), (r"(invoice|receipt) date|date of issue", "INVOICE_RECEIPT_DATE"),
    (r"order date", "ORDER_DATE"), (r"(invoice|receipt) (number|id|no)", "INVOICE_RECEIPT_ID"), (r"(purchase order|po) ?(number|id|no)?$", "PO_NUMBER"),
    (r"sub ?total", "SUBTOTAL"), (r"amount paid", "AMOUNT_PAID"), (r"amount due|balance due", "AMOUNT_DUE|TOTAL"), (r"^(grand |invoice )?total( due| amount)?$", "TOTAL|AMOUNT_DUE"),
    (r"^(total |sales )?tax( amount)?$", "TAX"), (r"payment terms", "PAYMENT_TERMS")]
TYPES = ("string", "number", "array", "boolean")
FIELD_KEYS = {"type", "inferenceType", "description", "items", "$ref", "enum"}


def problem(text: str) -> str:
    """What is wrong with a schema, in Textract's words, or ""."""
    try:
        s = json.loads(text)
    except ValueError:
        return HEAD + "Blueprint schema is not a valid json object"
    if not isinstance(s, dict) or set(s) - {"$schema", "description", "class", "type", "additionalProperties", "$defs", "properties"}:
        return WRONG_FORM
    defs = s.get("$defs", {})
    groups = [s.get("properties")] + ([d.get("properties") if isinstance(d, dict) else None for d in defs.values()] if isinstance(defs, dict) else [None])
    for props in groups:
        if not isinstance(props, dict) or not 1 <= len(props) <= 100:
            return WRONG_FORM
        for f in props.values():
            if not isinstance(f, dict) or set(f) - FIELD_KEYS or f.get("inferenceType", "explicit") not in ("explicit", "inferred"):
                return WRONG_FORM
    for props in groups:
        for f in props.values():
            kinds = [f.get("type", "string"), (f.get("items") or {}).get("type", "string")]
            if any(k not in TYPES for k in kinds):
                return HEAD + "Field has unallowed type. Allowed types are [string, number, array, boolean]"
            for ref in (f.get("$ref"), (f.get("items") or {}).get("$ref")):
                if ref and ref.rsplit("/", 1)[-1] not in defs:
                    return HEAD + "Blueprint Schema is not valid json schema"
    for name in [n for props in groups for n in props] + list(defs):
        if not 1 <= len(name) <= 60 or "/" in name:
            return HEAD + "Value for schema custom type name OR field name " + _SIZE.format(60)
    if any(len(f.get("description", "x")) > 600 for props in groups for f in props.values()):
        return HEAD + "Value at property's 'description' " + _SIZE.format(600)
    if len(s.get("class", "x")) > 60:
        return HEAD + "Value at schema's 'class' " + _SIZE.format(60)
    return ""


def simple(schema: dict) -> dict:
    """A schema as {"class", "fields": {name: type}, "types"}: "$Row" is a custom type, a list holds its items' type."""
    def kind(f: dict):
        if "$ref" in f:
            return "$" + f["$ref"].rsplit("/", 1)[-1]
        if "enum" in f:
            return {"enum": f["enum"]}
        if f.get("type") == "array":
            items = f.get("items") or {}
            return ["$" + items["$ref"].rsplit("/", 1)[-1] if "$ref" in items else items.get("type", "string")]
        return f.get("type", "string")
    return {"class": schema.get("class", ""), "about": schema.get("description", ""),
            "fields": {n: kind(f) for n, f in schema["properties"].items()},
            "says": {n: f.get("description", "") for n, f in schema["properties"].items()},
            "types": {n: {k: kind(f) for k, f in d["properties"].items()} for n, d in (schema.get("$defs") or {}).items()}}


def plain(name: str) -> str:
    """"InvoiceNumber", "INVOICE_NUMBER" -> "invoice number"."""
    name = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).replace("_", " ").replace("-", " ").lower()
    for joined, apart in (("vendorname", "vendor name"), ("vendoraddress", "vendor address"), ("vendorphone", "vendor phone"), ("amountpaid", "amount paid"), ("recipientname", "customer name"),
                          ("recipientaddress", "customer address"), ("recipient", "customer"), ("amounts", "amount")):
        name = name.replace(joined, apart)
    return name


def fit(blueprint: dict, blocks: list) -> float:
    """How well a document goes with a blueprint: how many of its words, class and field names are on the pages."""
    text = set(words(" ".join(b["Text"] for b in blocks if b["BlockType"] == "LINE")))
    own = set(words(plain(blueprint["class"])))
    fields = [set(words(plain(n))) for n in blueprint["fields"]]
    found = sum(bool(f) and f <= text for f in fields) / max(len(fields), 1)
    return 0.6 * (len(own & text) / len(own) if own else 0.0) + 0.4 * found


def number(text: str):
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", text.replace("(", "-") if text.startswith("(") else text)
    if not m:
        return ""
    v = float(m[0].replace(",", ""))
    return int(v) if v == int(v) else v


class Extract:
    """The values of a blueprint's fields on the pages of one document."""

    def __init__(self, blueprint: dict, pages: list, first: int, confidence: float, given: dict):
        self.bp, self.first, self.conf, self.given = blueprint, first, confidence / 100.0, given
        self.pages, self.sheets = [Page(b) for b in pages], [Sheet(b) for b in pages]
        self.summary: dict = {}                 # what AnalyzeExpense reads: type -> (text, its words, page)
        self.bought: list = []                  # its line items: ({type: text}, page)
        self.card = PAPERS.search(plain(blueprint["class"])) is not None
        self.identity = next((g for s in self.sheets if (g := identity(s))), {}) if self.card else {}
        if MONEY.search(plain(blueprint["class"])):
            for i, s in enumerate(self.sheets):
                read = Expense(s, i + 1, confidence).document(i + 1, blocks=False)
                self.bought += [({f["Type"]["Text"]: f["ValueDetection"] for f in item["LineItemExpenseFields"]}, i)
                                for g in read["LineItemGroups"] for item in g["LineItems"]]
                for f in read["SummaryFields"]:
                    box = f["ValueDetection"].get("Geometry", {}).get("BoundingBox")
                    if f["ValueDetection"]["Text"] and box:
                        self.summary.setdefault(f["Type"]["Text"], (" ".join(f["ValueDetection"]["Text"].split()), _within(pages[i], box), i))
        text = " ".join(b.flat for s in self.sheets for b in s.lines).lower()
        if "TOTAL" in self.summary and re.search(r"\b(cash|visa|mastercard|amex|debit|credit card)\b", text):
            self.summary.setdefault("AMOUNT_PAID", self.summary["TOTAL"])       # "CASH" with no amount: all of it
        self.blocks = pages
        self.index = [{w["Id"]: i for i, w in enumerate(b for b in blocks if b["BlockType"] == "WORD")} for blocks in pages]

    def _leaf(self, kind, value, ws: list, page: int) -> dict:
        out: dict = {"success": True, "confidence": self.conf if value != "" else 0.46}
        if ws:
            boxes = [w["Geometry"]["BoundingBox"] for w in ws]
            x0, y0 = min(b["Left"] for b in boxes), min(b["Top"] for b in boxes)
            x1, y1 = max(b["Left"] + b["Width"] for b in boxes), max(b["Top"] + b["Height"] for b in boxes)
            out["geometry"] = [{"boundingBox": {"top": y0, "left": x0, "width": x1 - x0, "height": y1 - y0},
                                "vertices": [{"x": x, "y": y} for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))], "token_scores": [1] * len(ws), "page": page + self.first + 1,
                                "word_references": [{"word_index": self.index[page][w["Id"]], "page_index": page + self.first} for w in ws]}]
        return {**out, "type": "string" if isinstance(kind, dict) else kind, "value": value}

    def _typed(self, kind, text: str):
        if isinstance(kind, dict):                          # one of a fixed list
            low = " ".join(text.lower().split())
            return next((o for o in kind["enum"] if o.lower() == low), "") or next((o for o in kind["enum"] if len(o) > 2 and o.lower() in low), "")
        return number(text) if kind == "number" else "" if kind == "boolean" and text.lower() not in ("yes", "no", "true", "false") else \
            text.lower() in ("yes", "true") if kind == "boolean" else text

    def _scalar(self, name: str, kind) -> dict:
        if name in self.given:
            return self._leaf(kind, "" if self.given[name] is None else self.given[name], [], 0)
        if kind == "boolean":
            return self._leaf(kind, "", [], 0)              # nothing on the page says it: Textract leaves it empty too
        if self.card:
            text, source = self._on_card(plain(name))
            return self._leaf(kind, self._typed(kind, text), *self._words(source))
        about = next((t for p, t in SUMMARY if re.search(p, plain(name))), "") if self.summary else ""
        for t in about.split("|"):
            if t in ("VENDOR_ADDRESS", "RECEIVER_ADDRESS") and (place := self._address(t)):
                return self._leaf(kind, *place)
            if t in self.summary and (value := self._typed(kind, self.summary[t][0].lstrip("#"))) != "":
                if t.endswith("_DATE") and (m := re.search(re.escape(value) + r" \d{1,2}:\d\d(?::\d\d)?(?: ?[AP]M)?", " ".join(b.flat for b in self.sheets[self.summary[t][2]].lines))):
                    value = m[0]                            # with the time printed after it
                return self._leaf(kind, value, *self.summary[t][1:])
        if about in PARTIES:                                # not what is printed for the other party
            return self._leaf(kind, "", [], 0)
        for question in dict.fromkeys((plain(name), " ".join(self.bp.get("says", {}).get(name, "").split("(")[0].split()[:8]))):
            best = max(((*answer(p, _ask(question, kind)), i) for i, p in enumerate(self.pages)), key=lambda a: a[2]) if question else ([], "", 0, 0)
            if best[1]:
                value = self._typed(kind, best[1].lstrip("#"))
                if value != "":
                    return self._leaf(kind, value, best[0], best[3])
        return self._leaf(kind, "", [], 0)

    def _rows(self, kind: dict) -> list:
        """The rows of the table whose columns go best with a custom type."""
        best: tuple = (0, None)
        for page, sheet in enumerate(self.sheets):
            for heads, rows in sheet.tables:
                names = {c: " ".join(rows[h][c].flat for h in sorted(heads) if c in rows[h]) for c in (rows[0] if rows else {})}
                match: dict = {}
                for field in kind:
                    want = set(words(plain(field)))
                    score = lambda c: len(want & set(words(names[c]))) / max(len(want | set(words(names[c]))), 1)
                    c = max(names, key=score, default=None)
                    if c is not None and score(c) > 0 and c not in match.values():
                        match[field] = c
                if len(match) > best[0]:
                    best = (len(match), (page, heads, rows, match))
        if best[1] is None:                                 # a receipt has no table: what AnalyzeExpense finds
            return [{f: self._item(k, item.get(COLUMNS.get(plain(f), "")), page) for f, k in kind.items()} for item, page in self.bought]
        page, heads, rows, match = best[1]
        out = []
        for i, row in enumerate(rows):
            full = [b for b in row.values() if b.words]
            if i in heads or len(full) < max(2, 0.6 * len(row)):
                continue
            out.append({f: self._leaf(k, self._typed(k, row[match[f]].flat), row[match[f]].words, page) if f in match and match[f] in row
                        else self._leaf(k, "", [], page) for f, k in kind.items()})
            says = next((f for f in match if "description" in plain(f)), None)
            for f in kind:                                  # no column for the name: the description without what is in brackets
                if says and f not in match and re.search(r"\bname$", plain(f)):
                    ws = [w for w in row[match[says]].words]
                    out[-1][f] = self._leaf(kind[f], re.sub(r"\s*\([^)]*\)$", "", row[match[says]].flat), ws, page)
        return out

    def _item(self, kind, found, page: int) -> dict:
        value = self._typed(kind, found["Text"]) if found else ""
        return self._leaf(kind, value, _within([b for b in self.blocks[page]], found["Geometry"]["BoundingBox"]) if value != "" and found.get("Geometry") else [], page)

    def _on_card(self, name: str) -> tuple:
        """(value, the text it was read from)."""
        about = next((t for p, t in IDENTITY if re.search(p, name)), "")
        if about.startswith("?"):
            text = next((v for s in self.sheets if (v := printed(s, about[1:]))), "")
            return text, text
        text = " ".join(self.identity.get(t, "") for t in about.split("+")).replace("\n", " ").strip()
        if about == "STATE_NAME":
            return text.title(), text
        return (iso(text)[:10] if about in ("EXPIRATION_DATE", "DATE_OF_BIRTH", "DATE_OF_ISSUE") and iso(text) else text), text

    def _words(self, text: str) -> tuple:
        """Where a text stands: its words on the first page that has them one after another."""
        want = text.split()
        for i, blocks in enumerate(self.blocks):
            ws = [b for b in blocks if b["BlockType"] == "WORD"]
            for a in range(len(ws) - len(want) + 1) if want else ():
                if [w["Text"].strip(",:").lower() for w in ws[a:a + len(want)]] == [w.strip(",:").lower() for w in want]:
                    return ws[a:a + len(want)], i
        return [], 0

    def _address(self, kind: str):
        """The printed address itself, without the name above it: (text, words, page) of the first one after the party's name."""
        party = self.summary.get(kind.replace("ADDRESS", "NAME"))
        if party is None:
            return None
        for i, sheet in enumerate(self.sheets):
            seen = i > party[2]
            for b in sheet.lines:
                seen = seen or party[0].split()[0] in b.flat and party[0] in b.flat or bool(party[1]) and party[1][0]["Id"] in {w["Id"] for w in b.words}
                if seen and (found := pii.find(b.flat, ["ADDRESS"])):
                    part = b.cut(found[0][0], found[0][1])
                    return part.flat, part.words, i
        return None

    def _sums(self, info: dict):
        """"LINE_ITEMS_MATCH_SUBTOTAL": the one yes-or-no field that can be worked out."""
        name = next((n for n, k in self.bp["fields"].items() if k == "boolean" and re.search(r"items match (sub)?total", plain(n)) and n not in self.given), None)
        rows = next((v for v in info.values() if isinstance(v, list) and v and "amount" in v[0]), [])
        total = next((v["value"] for n, v in info.items() if plain(n) == "subtotal"), "")
        amounts = [r["amount"]["value"] for r in rows]
        if name:
            equal = total != "" and bool(amounts) and "" not in amounts and abs(sum(amounts) - total) < 0.005
            info[name] = self._leaf("boolean", equal, [], 0)

    def _value(self, name: str, kind):
        if name in self.given and not isinstance(self.given[name], (str, type(None), int, float)):
            return self.given[name]
        if isinstance(kind, list):
            if not str(kind[0]).startswith("$"):
                return [self._scalar(name, kind[0])]
            fields = self.bp["types"][kind[0][1:]]
            return self._rows(fields) or [{f: self._leaf(k, "", [], 0) for f, k in fields.items()}]
        if isinstance(kind, str) and kind.startswith("$"):
            return {f: self._value(f, k) for f, k in self.bp["types"][kind[1:]].items()}
        return self._scalar(name, kind)

    def result(self) -> tuple:
        """(inference_result, explainability_info)."""
        info = {name: self._value(name, kind) for name, kind in self.bp["fields"].items()}
        self._sums(info)

        def values(v):
            if isinstance(v, dict) and "success" in v:
                return v["value"]
            return {k: values(x) for k, x in v.items()} if isinstance(v, dict) else [values(x) for x in v] if isinstance(v, list) else v
        return values(info), [info]


def _within(blocks: list, box: dict) -> list:
    """The words inside a box."""
    x0, y0, x1, y1 = box["Left"], box["Top"], box["Left"] + box["Width"], box["Top"] + box["Height"]
    middle = lambda b: (b["Left"] + b["Width"] / 2, b["Top"] + b["Height"] / 2)
    return [b for b in blocks if b["BlockType"] == "WORD" and x0 <= (m := middle(b["Geometry"]["BoundingBox"]))[0] <= x1 and y0 <= m[1] <= y1]


def sensitive(info: dict, kinds: list) -> dict:
    """The "blueprint_sensitive_data_detection" of a result: every value with the sensitive data in it."""
    n = 0

    def look(v):
        nonlocal n
        if isinstance(v, dict) and "success" in v:
            found = []
            for a, b, kind in pii.find(v["value"], kinds) if isinstance(v["value"], str) else []:
                found.append({"index": n, "sensitive_data_type": kind, "entity_type": kind, "content": v["value"][a:b], "start_character_offset": a,
                              "end_character_offset": b})
                n += 1
            return {"sensitive_data_detection": found, "value": v["value"]}
        return {k: look(x) for k, x in v.items()} if isinstance(v, dict) else [look(x) for x in v] if isinstance(v, list) else v
    return {"inference_results": look(info)}


def _ask(question: str, kind: str) -> str:
    if kind == "number" and not re.search(r"amount|total|price|cost|fee|tax|balance|quantity|number", question.lower()):
        return "amount of " + question
    return question
