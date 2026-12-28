"""QUERIES: which text on a page answers a question.

Real Textract asks a language model; here the page itself is searched. Everything that can be an answer is collected with
the words that name it: form fields, table cells with their row and column, the lines under a heading ("Ship To"), and
facts inside sentences. The question's words, with their usual synonyms, pick the best named one of the right kind (a
date, an amount, a person ...). Nothing that fits well enough: no answer, as real Textract does."""
from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass, field

MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
KINDS = {
    "date": re.compile(rf"\b(\d{{1,2}}[\s-]+{MONTH},?[\s-]+\d{{4}}|{MONTH}\s+\d{{1,2}},?\s*\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}[/.]\d{{1,2}}[/.]\d{{2,4}}|\d{{2}}-\d{{2}}-\d{{4}})"
                       r"(\s+\d{1,2}:\d{2})?", re.I),
    "money": re.compile(r"(?<![\w.])(?:US|A|C|S)?[$\u20ac\u00a3\u00a5\u20b9]\s?\d[\d,]*(?:\.\d+)?|\b\d[\d,]*\.\d{2}\b(?!\s*%)"),
    "phone": re.compile(r"(?:\+\d{1,3}[\s.-]?)?(?:\(\d{2,4}\)[\s.-]?)?\d{2,4}[\s.-]\d{3,4}(?:[\s.-]\d{3,4})?"),
    "email": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "percent": re.compile(r"\d+(?:\.\d+)?\s?%"),
    "number": re.compile(r"(?<![\w/-])\d[\d,]*(?:\.\d+)?\b"),
    "id": re.compile(r"#?(?=[\w/.-]*\d)[A-Z0-9][\w/.-]*\w"),
}
STOP = set("what is the a an of for on in at was were are be to do does did by from this that which who whom whose when where how much "
           "many has have had it its s please give me tell there s' and or with per as about into were being used made".split())
# words that mean one thing on business papers; the first one stands for all
SAME = [
    ("vendor", "supplier", "seller", "issuer", "merchant", "provider"), ("customer", "client", "buyer", "billed", "bill", "purchaser"),
    ("number", "no", "num", "id", "#", "nr", "code", "identifier", "ref"), ("date", "day", "when", "dated"),
    ("amount", "cost", "price", "charge", "charges", "costs", "fee", "sum", "value", "paid", "pay"), ("due", "payable", "deadline"),
    ("phone", "telephone", "tel", "mobile"), ("email", "e-mail", "mail"), ("quantity", "qty", "quantities", "pieces", "count"),
    ("po", "p.o.", "purchaseorder"), ("tax", "vat", "gst"), ("shipping", "freight", "delivery", "ship", "shipped", "shipment"),
    ("name", "called"), ("address", "location", "located"), ("person", "contact"), ("employee", "staff", "worker"),
    ("vehicle", "car"), ("make", "model"), ("return", "returned"), ("pickup", "picked"), ("weight", "weigh", "kg", "lbs"), ("volume", "m3", "cbm"), ("type", "kind", "category"),
    ("guest", "guests"), ("reading", "readings"), ("rental", "rented", "rent"), ("renter", "tenant", "lessee"),
    ("submission", "submitted", "submit"), ("valid", "validity", "expires", "expiry"), ("purpose", "reason"), ("order", "ordered", "orders", "ordering", "placed"),
    ("received", "receipt", "receive"), ("collection", "collected"), ("checkin", "arrival"), ("checkout", "departure"),
    ("lading", "b/l"), ("job", "work"), ("incoterms", "incoterm"), ("sku", "item"),
]
ROOT = {w: group[0] for group in SAME for w in group}


def words(text: str) -> list:
    text = re.sub(r"\bpurchase order\b", "po", text.lower())
    text = re.sub(r"\bcheck[\s-]?(in|out)\b", r"check\1", text)
    text = re.sub(r"\bbill of lading\b", "lading", text)
    text = re.sub(r"\bpick(?:ed)?[\s-]?up\b", "pickup", text)
    out = []
    for w in re.findall(r"b/l|#|[a-z0-9]+(?:[-/.][a-z0-9]+)*", text):
        w = w.strip(".-")
        if w in ROOT:
            out.append(ROOT[w])
        elif w not in STOP:
            w = re.sub(r"(?<=\w{3})(?:'s|ies|es|s)$", lambda m: "y" if m[0] == "ies" else "", w)
            out.append(ROOT.get(w, w))
    return out


@dataclass
class Fact:
    """A possible answer: its words on the page, the text that names it, and how sure the page is that they belong
    together."""
    value: list                     # WORD blocks
    names: list                     # normalised words that name it
    source: str                     # field, cell, heading, sentence, top
    text: str = ""
    extra: list = field(default_factory=list)       # words of the wider surroundings (the heading above, the row)


def _text(blocks: list) -> str:
    return " ".join(b.get("Text", "") for b in blocks)


class Page:
    """The blocks of one page, as facts."""

    def __init__(self, blocks: list):
        self.by_id = {b["Id"]: b for b in blocks}
        self.blocks = blocks
        self.lines = [(b, self.kids(b)) for b in blocks if b["BlockType"] == "LINE"]
        self.in_table: set = set()
        self.titles = {i for b in blocks if b["BlockType"] in ("LAYOUT_SECTION_HEADER", "LAYOUT_TITLE") for r in b.get("Relationships") or []
                       for i in r["Ids"]}
        self.facts: list = []
        self._tables()
        self._fields()
        self._headings()
        self._sentences()
        self._top()

    def kids(self, b: dict, kind: str = "CHILD") -> list:
        return [self.by_id[i] for r in b.get("Relationships") or [] if r["Type"] == kind for i in r["Ids"] if i in self.by_id]

    def words_of(self, b: dict) -> list:
        return [w for w in self.kids(b) if w["BlockType"] == "WORD"]

    def add(self, value: list, names: str, source: str, extra: str = "", text: str = ""):
        value = [w for w in value if w["BlockType"] == "WORD"]
        # "Total m3: 27.50" in one cell: the label is no part of the answer
        cut = next((i for i, w in enumerate(value[:-1]) if w["Text"].endswith(":") and i < 4), None)
        if cut is not None and source == "cell":
            names, value, text = names + " " + _text(value[:cut + 1]), value[cut + 1:], ""
        if value:
            self.facts.append(Fact(value, words(names), source, text or _text(value), words(extra)))

    def _tables(self):
        for t in (b for b in self.blocks if b["BlockType"] == "TABLE"):
            cells = [c for c in self.kids(t) if c["BlockType"] == "CELL"]
            title = " ".join(_text(self.words_of(x)) for x in self.kids(t, "TABLE_TITLE"))
            rows: dict = {}
            for c in cells:
                rows.setdefault(c["RowIndex"], {})[c["ColumnIndex"]] = c
                self.in_table.update(w["Id"] for w in self.words_of(c))
            heads = {k for k, r in rows.items() if any("COLUMN_HEADER" in (c.get("EntityTypes") or []) for c in r.values())}
            if not heads and len(rows) > 2 and all(not re.search(r"\d", _text(self.words_of(c))) for c in rows[min(rows)].values()):
                heads = {min(rows)}
            names = {c: " ".join(_text(self.words_of(rows[k][c])) for k in sorted(heads) if c in rows[k])
                     for c in range(1, 1 + max((max(r) for r in rows.values()), default=0))}
            for k, row in rows.items():
                if k in heads:
                    continue
                own = {c: self.words_of(cell) for c, cell in row.items()}
                full = {c: _text(v) for c, v in own.items() if v}
                if not heads or len(full) == 2:             # label | value | label | value, or "Total | $5"
                    order = sorted(full)
                    for a, b in zip(order, order[1:]):
                        if re.search("[A-Za-z]", full[a]) and not own[a][-1]["Text"].endswith(":") or len(full) == 2:
                            self.add(own[b], full[a], "field")
                if heads:
                    for c, v in own.items():
                        if v:
                            rest = " ".join(x for d, x in full.items() if d != c)
                            self.add(v, names.get(c, ""), "cell", rest + " " + title)

    def _fields(self):
        for k in (b for b in self.blocks if b["BlockType"] == "KEY_VALUE_SET" and "KEY" in (b.get("EntityTypes") or [])):
            value = [w for v in self.kids(k, "VALUE") for w in self.words_of(v)]
            top = min((w["Geometry"]["BoundingBox"]["Top"] for w in self.words_of(k)), default=0)
            left = min((w["Geometry"]["BoundingBox"]["Left"] for w in self.words_of(k)), default=0)
            self.add(value, _text(self.words_of(k)), "field", self._above(left, top))
        # "Phone: +61 2 9044 7210" inside a line, and "ABN 47 612 849 305", "USDOT 2849103"
        for _, ws in self.lines:
            for i, w in enumerate(ws):
                if w["Text"].endswith(":") and i + 1 < len(ws) and len(w["Text"]) > 1:
                    end = next((j for j in range(i + 2, len(ws)) if ws[j]["Text"].endswith(":") or ws[j]["Text"] == "|"), len(ws))
                    if end < len(ws):
                        while end > i + 2 and ws[end - 1]["Text"][:1].isupper() and not re.search(r"[\d,]", ws[end - 1]["Text"]):
                            end -= 1
                    self.add(ws[i + 1:end], _text(ws[max(0, i - 2):i + 1]), "field", self._above_of(ws[0]))
                elif re.fullmatch(r"[A-Z]{3,}", w["Text"]) and i + 1 < len(ws) and re.match(r"[\d#]", ws[i + 1]["Text"]):
                    end = i + 2
                    while end < len(ws) and re.fullmatch(r"[\d-]+,?", ws[end]["Text"]) and not ws[end - 1]["Text"].endswith(","):
                        end += 1
                    self.add(ws[i + 1:end], w["Text"], "field")
            for m in re.finditer(r"([A-Za-z ]+)\((\d+(?:\.\d+)?\s?%)\)", _text(ws)):         # "Tax (8%)"
                hit = [w for w in ws if m[2].split()[0] in w["Text"]]
                self.add(hit[:1], m[1] + " rate", "field", "", m[2])
            for m in re.finditer(r"#[A-Z0-9][\w-]+", _text(ws)):
                hit = [w for w in ws if w["Text"].rstrip(".,") == m[0]]
                if hit:
                    self.add(hit[:1], _text(ws[:ws.index(hit[0])]) + " number", "field")

    def _above_of(self, w: dict) -> str:
        g = w["Geometry"]["BoundingBox"]
        return self._above(g["Left"], g["Top"])

    def _above(self, left: float, top: float) -> str:
        """The nearest short heading above, in the same column: "Consignee" over "Contact: Rachel Kim"."""
        best = None
        for b, ws in self.heads():
            g = b["Geometry"]["BoundingBox"]
            if g["Top"] < top - 0.004 and top - g["Top"] < 0.16 and g["Left"] <= left + 0.03 and (
                    best is None or (g["Top"], g["Left"]) > best[0]):
                if g["Left"] + 0.3 >= left:
                    best = ((g["Top"], g["Left"]), _text(ws))
        return best[1] if best else ""

    def heads(self) -> list:
        """Short lines without a colon or a digit that could head a block."""
        return [(b, ws) for b, ws in self.lines if 0 < len(ws) <= 5 and not re.search(r"[\d:@.]", b["Text"]) and ws[0]["Text"][:1].isupper()
                and not any(w["Id"] in self.in_table for w in ws[:1])]

    def _headings(self):
        for b, ws in self.heads():
            g = b["Geometry"]["BoundingBox"]
            under, at = [], g["Top"]
            for c, cs in sorted(self.lines, key=lambda q: q[0]["Geometry"]["BoundingBox"]["Top"]):
                h = c["Geometry"]["BoundingBox"]
                if h["Top"] > at + 0.002 and abs(h["Left"] - g["Left"]) < 0.02 and h["Top"] - at < 0.03 and len(under) < 5:
                    if c["Id"] in self.titles:          # the next heading: this block is over
                        break
                    under.append(cs)
                    at = h["Top"]
            if under and not under[0][-1]["Text"].endswith(":") and ":" not in _text(under[0]):
                self.add(under[0], _text(ws), "heading")
                block = [w for cs in under for w in cs if ":" not in _text(cs)]
                if len(under) > 1:
                    self.add(block, _text(ws) + " address", "heading")
                    street = [w for cs in under[1:] if re.search(r"\d", _text(cs)) and ":" not in _text(cs) for w in cs]
                    self.add(street, _text(ws) + " address", "heading")
            elif under:
                for cs in under:                    # "Company: Pacific Timber" under "Shipper"
                    if ":" in cs[0]["Text"] and cs[0]["Text"].rstrip(":").lower() in ("company", "name"):
                        self.add(cs[1:], _text(ws), "heading")

    def _sentences(self):
        """Dates, amounts, percentages inside running text, named by the words before (and, a little, after) them."""
        run: list = []
        for b in (x for x in self.blocks if x["BlockType"] in ("LAYOUT_TEXT", "LAYOUT_LIST")):
            for line in self.kids(b):
                if line["BlockType"] == "LINE":
                    run += [w for w in self.words_of(line) if w["Id"] not in self.in_table]
            run.append({"Text": ".", "BlockType": "END", "Id": ""})
        start = 0
        for i, w in enumerate(run):
            if w["BlockType"] == "END" or w["Text"].endswith(".") and len(w["Text"]) > 3:
                self._sentence([x for x in run[start:i + 1] if x["BlockType"] == "WORD"])
                start = i + 1

    def _sentence(self, ws: list):
        if len(ws) < 6:
            return
        text, at = "", []
        for w in ws:
            at.append(len(text))
            text += w["Text"] + " "
        for kind in ("date", "money", "percent", "id"):
            for m in KINDS[kind].finditer(text):
                hit = [w for w, a in zip(ws, at) if a < m.end() and a + len(w["Text"]) > m.start()]
                if not hit or kind == "id" and (len(m[0]) < 4 or not re.search(r"\d.*\d", m[0])):
                    continue
                before = text[:m.start()].split()[-9:]
                self.add(hit, " ".join(before), "sentence", text[m.end():m.end() + 40], m[0].rstrip(".,;"))
        m = re.search(r"\b(net \d+(?: days)?|\d+ (?:calendar |business )?days)\b", text, re.I)
        if m:
            hit = [w for w, a in zip(ws, at) if a < m.end() and a + len(w["Text"]) > m.start()]
            self.add(hit, " ".join(text[:m.start()].split()[-9:]) + " terms", "sentence", "", m[0])

    def _top(self):
        """The organisation a paper comes from: the first line with a company's name, above everything else."""
        for b, ws in sorted(self.lines, key=lambda q: q[0]["Geometry"]["BoundingBox"]["Top"])[:3]:
            if re.search(r"\b(inc|ltd|llc|corp|co|gmbh|plc|pty|company|hotel|laboratories|clinic|bank|university|group)\b\.?", b["Text"], re.I) \
                    and not re.search(r"[:@]", b["Text"]):
                self.add(ws, "vendor issuer company sender", "top")
                return


def _wanted(question: str) -> str:
    """The kind of answer a question asks for."""
    q = question.lower()
    if re.search(r"\bwhen\b|\bdate\b|\bdeadline\b|\buntil\b", q):
        return "date"
    if re.search(r"\be-?mail\b", q):
        return "email"
    if re.search(r"\b(tele)?phone\b|\bfax\b|\btel\b", q):
        return "phone"
    if re.search(r"\b(percent(age)?|tax rate|interest rate)\b", q):
        return "percent"
    if re.search(r"\bhow many\b|\bquantity\b", q):
        return "number"
    if re.search(r"\bhow much\b|\b(cost|price|amount|total|subtotal|charge|fee|tax|deposit|balance|gst|vat|surcharge)\b", q) \
            and not re.search(r"\b(number|id|quantity|weight|volume|terms|name|packages|certificate|center|centre|category)\b", q):
        return "money"
    if re.search(r"\bwho\b|\bwhich company\b|\bname\b", q):
        return "name"
    if re.search(r"\bwhere\b|\baddress\b", q):
        return "place"
    if re.search(r"\b(number|no\.?|id|code|sku|plate)\b", q):
        return "id"
    return ""


def _fits(kind: str, text: str) -> float:
    """How well a text is of the wanted kind: -1 (not at all) to 1."""
    if not kind:
        return 0.0
    digits = sum(c.isdigit() for c in text)
    if kind == "name":
        return -1.0 if digits > 2 or "@" in text or not text[:1].isupper() else 0.3
    if kind == "place":
        return 0.5 if digits and "," in text else 0.2 if "," in text else -0.4
    if kind == "id":
        return -1.0 if text[:1] in "$\u20ac\u00a3" else 0.3 if digits >= 2 and len(text) < 30 else -0.8
    if kind == "number":
        return 0.4 if KINDS["number"].match(text.strip()) and "$" not in text and len(text) < 14 else -1.0
    if kind == "money":
        return 0.4 if KINDS["money"].search(text) and len(text) < 24 else -0.5 if re.fullmatch(r"[\d,.% ]+", text) else -1.0
    return 0.5 if KINDS[kind].search(text) else -1.0


def answer(page: Page, question: str) -> tuple:
    """(WORD blocks, text, score 0 to 1) of the best answer on a page, or ([], "", 0)."""
    kind = _wanted(question)
    asked = [w for w in dict.fromkeys(words(question))]
    if kind == "date" and "date" not in asked:
        asked.append("date")
    if kind == "number" and re.search(r"\bhow many\b", question.lower()) and "quantity" not in asked:
        asked.append("quantity")
    weak = {"number", "name", "date", "amount", "total", "address", "type", "quantity", "person", "item", "sku", "order", "level", "result"}
    best: tuple = (0.0, None)
    for f in page.facts:
        named, near = set(f.names), set(f.extra)
        hit = [w for w in asked if w in named]
        side = [w for w in asked if w not in named and w in near]
        strong = [w for w in asked if w not in weak]
        weight = lambda ws: sum(0.45 if w in weak else 1.0 for w in ws)
        total = weight(asked) or 1.0
        share = (weight(hit) + (0.85 if f.source == "cell" else 0.5) * weight(side)) / total
        if not hit and not side:
            continue
        if strong and not any(w in named or w in near for w in strong):
            continue                                                    # only "number" or "date" in common
        extra = [w for w in f.names if w not in asked]                  # the label says more than was asked
        value = share - (0.05 if f.source == "cell" else 0.1) * min(len(extra), 4) * (0.45 if f.source == "sentence" else 1.0)
        fit = _fits(kind, f.text)
        if fit <= -1.0:
            continue
        value += 0.25 * fit + {"field": 0.12, "cell": 0.06, "heading": 0.08, "top": -0.05, "sentence": -0.08}[f.source]
        if value > best[0]:
            best = (value, f)
    score, f = best
    if f is None or score < 0.52:
        return [], "", 0.0
    return _trim(f, kind, question) + (min(score, 1.0),)


def _trim(f: Fact, kind: str, question: str) -> tuple:
    """The part of the value that was asked for: the date in a line of text, the percentage in "Tax (8%)"."""
    if kind in ("date", "email", "phone", "percent", "money") and (m := KINDS[kind].search(f.text)) and len(m[0]) < len(f.text) - 1:
        text, at, hit = _text(f.value), 0, []
        m = KINDS[kind].search(text) or m
        for w in f.value:
            if at < m.end() and at + len(w["Text"]) > m.start():
                hit.append(w)
            at += len(w["Text"]) + 1
        if hit:
            return hit, m[0].strip()
    return f.value, f.text.rstrip(",;")


def pages_of(strings, count: int) -> set:
    """The page numbers a query's Pages ask for ("1", "2-4", "3-*", "*"); without Pages only page 1."""
    out: set = set()
    for s in strings or ["1"]:
        first, _, last = s.partition("-")
        if first == "*":
            return set(range(1, count + 1))
        out |= set(range(int(first), (count if last == "*" else int(last) if last else int(first)) + 1))
    return out


class UnknownPages(ValueError):
    """A query asks for a page the document does not have."""


def as_queries(queries) -> list:
    """Questions as text, or as boto3 writes them, in boto3's form."""
    return [{"Text": q} if isinstance(q, str) else dict(q) for q in queries or ()]


def norm(question: str) -> str:
    return " ".join(question.split()).lower()


def by_page(blocks: list) -> list:
    pages: list = []
    for b in blocks:
        if b["BlockType"] == "PAGE" or not pages:
            pages.append([])
        pages[-1].append(b)
    return pages


def add_answers(response: dict, evidence: dict, queries: list, confidence: float, given: dict = {}) -> dict:  # noqa: B006
    """Put QUERY and QUERY_RESULT blocks into a response, where real Textract has them: after the words, tables and form
    fields of a page, before its layout. evidence: the same document with TABLES, FORMS and LAYOUT. given: answers a test
    has set, by normalised question ("" or None: no answer)."""
    pages, known = by_page(response["Blocks"]), by_page(evidence["Blocks"])
    ids = _ids("|".join(q["Text"] for q in queries) + str(len(response["Blocks"])))
    with_page = "JobStatus" in response
    asked = [(q, pages_of(q.get("Pages"), len(pages))) for q in queries]
    if any(max(on, default=1) > len(pages) for _, on in asked):
        raise UnknownPages("a query asks for a page the document does not have")
    out: list = []
    for n, (blocks, facts) in enumerate(zip(pages, known), 1):
        page, new = Page(facts), []
        for q, on in asked:
            if n not in on:
                continue
            block = {"BlockType": "QUERY", "Id": next(ids)}
            new.append(block)
            if norm(q["Text"]) in given:
                text = given[norm(q["Text"])] or ""
                ws = _printed(page, text) if text else []
            else:
                ws, text, _ = answer(page, q["Text"])
            if text:
                result = {"BlockType": "QUERY_RESULT", "Confidence": float(confidence), "Text": text}
                if ws:
                    result["Geometry"] = _around(ws)
                result["Id"] = next(ids)
                block["Relationships"] = [{"Type": "ANSWER", "Ids": [result["Id"]]}]
                new.append(result)
            if with_page:
                for b in new:
                    b["Page"] = n
            block["Query"] = {k: q[k] for k in ("Text", "Alias", "Pages") if k in q and k != "Pages"}
        at = next((i for i, b in enumerate(blocks) if b["BlockType"].startswith("LAYOUT_")), len(blocks))
        blocks[at:at] = new
        if new:
            kids = blocks[0].setdefault("Relationships", [{"Type": "CHILD", "Ids": []}])[0]["Ids"]
            layout = {b["Id"] for b in blocks if b["BlockType"].startswith("LAYOUT_")}
            spot = next((i for i, k in enumerate(kids) if k in layout), len(kids))
            kids[spot:spot] = [b["Id"] for b in new]
        out += blocks
    response["Blocks"] = out
    return response


def _printed(page: Page, text: str) -> list:
    """The WORDs a given answer stands on, when it is on the page."""
    want = text.split()
    for _, ws in page.lines:
        for i in range(len(ws) - len(want) + 1):
            if [w["Text"].strip(".,;") for w in ws[i:i + len(want)]] == [w.strip(".,;") for w in want]:
                return ws[i:i + len(want)]
    return []


def _around(ws: list) -> dict:
    from .emit import _f32
    boxes = [w["Geometry"]["BoundingBox"] for w in ws]
    x0, y0 = min(b["Left"] for b in boxes), min(b["Top"] for b in boxes)
    x1, y1 = max(b["Left"] + b["Width"] for b in boxes), max(b["Top"] + b["Height"] for b in boxes)
    return {"BoundingBox": {"Width": _f32(x1 - x0), "Height": _f32(y1 - y0), "Left": _f32(x0), "Top": _f32(y0)},
            "Polygon": [{"X": _f32(x), "Y": _f32(y)} for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]}


def _ids(seed: str):
    n = 0
    while True:
        yield str(uuid.UUID(bytes=hashlib.sha256(f"{seed}:{n}".encode()).digest()[:16], version=4))
        n += 1
