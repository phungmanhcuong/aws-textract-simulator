"""Checks the u16d_ papers: one page, every truth value printed, item cells side by side, sums right, nothing overlapping or off the page."""
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parents[1] / "papers"
SUMMARY = set("VENDOR_NAME VENDOR_ADDRESS VENDOR_PHONE RECEIVER_NAME RECEIVER_ADDRESS INVOICE_RECEIPT_ID INVOICE_RECEIPT_DATE DUE_DATE "
              "PO_NUMBER PAYMENT_TERMS SUBTOTAL TAX GRATUITY TOTAL AMOUNT_DUE".split())
IDS = set("FIRST_NAME MIDDLE_NAME LAST_NAME SUFFIX CITY_IN_ADDRESS STATE_IN_ADDRESS ZIP_CODE_IN_ADDRESS STATE_NAME DOCUMENT_NUMBER "
          "EXPIRATION_DATE DATE_OF_BIRTH DATE_OF_ISSUE CLASS RESTRICTIONS ENDORSEMENTS ADDRESS COUNTY".split())
problems, count = [], 0


def num(text):
    return Decimal(re.sub(r"[^0-9.]", "", text))


def places(words, line):
    """Where the words of one printed line stand next to each other as whole words (a comma after the last is allowed)."""
    want = line.split()
    found = []
    for i in range(len(words) - len(want) + 1):
        run = words[i:i + len(want)]
        got = [w[4] for w in run]
        if (got == want or got == want[:-1] + [want[-1] + ","]) and max(w[3] for w in run) - min(w[3] for w in run) < 2:
            found.append((run[0][0], run[0][1], run[-1][2], run[0][3]))
    return found


truths = sorted((ROOT / "truth").glob("u16d_*.json"))
if {t.stem for t in truths} != {q.stem for q in (ROOT / "pdf").glob("u16d_*.pdf")} or len(truths) != 8:
    problems.append("pdf and truth files do not match, or there are not 8")
for path in truths:
    name, truth = path.stem, json.loads(path.read_text())
    doc = pymupdf.open(ROOT / "pdf" / f"{name}.pdf")
    page, bad = doc[0], lambda text: problems.append(f"{name}: {text}")
    if len(doc) != 1:
        bad("not one page")
    words = sorted(page.get_text("words"), key=lambda w: (round(w[3]), w[0]))
    values = truth.get("summary") or truth.get("fields")
    if set(values) - (SUMMARY if truth["kind"] == "expense" else IDS):
        bad("unknown key")
    for key, value in values.items():
        count += 1
        for line in value.split("\n"):
            if not places(words, line):
                bad(f"{key} not printed: {line!r}")
    top = 0
    for row in truth.get("items", []):
        spots = {}
        for key, value in row.items():
            count += 1
            for i, line in enumerate(value.split("\n")):
                below = [s for s in places(words, line) if s[3] > top + (0 if key == "ITEM" else -14)]
                if not below:
                    bad(f"item {key} not printed below the item before: {line!r}")
                elif i == 0:
                    spots[key] = below
        y = spots["ITEM"][0][3]
        for key, spot in spots.items():
            if not any(-3 < s[3] - y < 13 for s in spot):
                bad(f"{key} is not beside {row['ITEM']!r}")
        top = y + 1
        if "UNIT_PRICE" in row and num(row["QUANTITY"]) * num(row["UNIT_PRICE"]) != num(row["PRICE"]):
            bad(f"wrong price for {row['ITEM']!r}")
    if truth["kind"] == "expense":
        base = sum(num(r["PRICE"]) for r in truth["items"])
        if num(values.get("SUBTOTAL", values["TOTAL"])) != base:
            bad("items do not add up")
        if base + num(values.get("TAX", "0")) + num(values.get("GRATUITY", "0")) != num(values["TOTAL"]):
            bad("total is wrong")
    spans = [s for b in page.get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"] if s["text"].strip()]
    boxes = [(s["bbox"][0], s["origin"][1] - 0.7 * s["size"], s["bbox"][2], s["origin"][1] + 0.15 * s["size"], s["text"]) for s in spans]
    for i, a in enumerate(boxes):
        if a[0] < 8 or a[1] < 8 or a[2] > page.rect.width - 8 or a[3] > page.rect.height - 8:
            bad(f"near or over the page edge: {a[4]!r}")
        for c in boxes[i + 1:]:
            if min(a[2], c[2]) - max(a[0], c[0]) > 0.5 and min(a[3], c[3]) - max(a[1], c[1]) > 0.5:
                bad(f"overlap: {a[4]!r} and {c[4]!r}")
print("\n".join(problems) or f"no problem: {len(truths)} papers, {count} truth values printed")
sys.exit(bool(problems))
