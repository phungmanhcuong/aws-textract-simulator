"""Sensitive data in a text, found by its form: numbers, addresses and names with a label before them. Textract Insights
finds more kinds, and names without a label."""
from __future__ import annotations

import re

_AFTER = r"(?P<label>{0})(?:\s*(?:no|number|#))?\.?\s*[:#]?\s*(?P<value>{1})"
PATTERNS = [
    ("EMAIL", r"(?P<value>[\w.+-]+@[\w-]+(?:\.[\w-]+)+)"), ("URL", r"(?P<value>\b(?:https?://|www\.)[^\s|)]+)"),
    ("US_SOCIAL_SECURITY_NUMBER", r"(?P<value>\b\d{3}-\d{2}-\d{4}\b)"),
    ("ADDRESS", r"(?P<value>\b\d{1,5} [A-Z][\w.' ]+(?:,[\w.# ]+){0,2}, [A-Z][\w. ]+,? [A-Z]{2} \d{5}(?:-\d{4})?\b)"),
    ("US_BANK_ROUTING_NUMBER", _AFTER.format(r"(?i:routing)", r"\b\d{9}\b")), ("US_BANK_ACCOUNT_NUMBER", _AFTER.format(r"(?i:account)", r"\b\d{6,17}\b")),
    ("SWIFT_CODE", _AFTER.format(r"(?i:swift|bic)", r"\b[A-Za-z]{6}[A-Za-z0-9]{2}(?:[A-Za-z0-9]{3})?\b")),
    ("CREDIT_DEBIT_CARD_NUMBER", r"(?P<value>\b(?:\d[ -]?){13,16}\b)"), ("IP_ADDRESS", r"(?P<value>\b(?:\d{1,3}\.){3}\d{1,3}\b)"),
    ("PHONE", r"(?P<value>(?:\+\d{1,3}[ -])?(?:\(\d{3}\)|\b\d{3})[ .-]\d{3}[ .-]\d{4}\b)"),
    ("DRIVER_ID", _AFTER.format(r"(?i:driver(?:'s)? license|dl)", r"\b[A-Z0-9-]{6,14}\b")), ("PASSPORT_NUMBER", _AFTER.format(r"(?i:passport)", r"\b[A-Z0-9]{8,9}\b")),
    ("NAME", r"(?P<label>(?i:\b(?:full |patient |employee |customer |guest |contact )?name|attn|contact person|manager|dear))\s*:?\s+"
             r"(?P<value>(?:Dr\. |Ms\.? |Mr\.? )?[A-Z][a-z]+(?: [A-Z]\.)?(?: [A-Z][a-z]+){1,2})\b"),
]

OFFICES = {"accounts", "account", "payable", "receivable", "department", "dept", "office", "team", "services", "service", "sales", "support", "billing",
           "purchasing", "finance", "manager", "desk"}


def _luhn(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    odd, even = digits[-1::-2], digits[-2::-2]
    return len(digits) >= 13 and (sum(odd) + sum(sum(divmod(2 * d, 10)) for d in even)) % 10 == 0


def find(text: str, kinds: list) -> list:
    """[(start, end, kind)] without overlaps, in order."""
    found: list = []
    for kind, p in PATTERNS:
        if "ALL" not in kinds and kind not in kinds:
            continue
        for m in re.finditer(p, text):
            a, b = m.span("value")
            if kind == "NAME" and set(m["value"].lower().split()) & OFFICES:
                continue
            if kind == "CREDIT_DEBIT_CARD_NUMBER" and not _luhn(m["value"]) or any(a < y and x < b for x, y, _ in found):
                continue
            found.append((a, b, kind))
    return sorted(found)


def redact(text: str, spans: list, mask: str) -> tuple:
    """(text with masks, the spans in the new text)."""
    out, at, moved = "", 0, []
    for a, b, kind in spans:
        out += text[at:a]
        token = f"[{kind}]" if mask == "ENTITY_TYPE" else "[PII]"
        moved.append((len(out), len(out) + len(token), kind))
        out += token
        at = b
    return out + text[at:], moved
