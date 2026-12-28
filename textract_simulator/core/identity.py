"""AnalyzeID: the fields of a US driver's licence, identity card or passport. Field names, their order, the empty entries
and the normalised dates are from recorded answers (tests/fixtures/api/recorded/papers)."""
from __future__ import annotations

import re

from .sheet import Bit, Sheet, iso

FIELDS = ("FIRST_NAME", "LAST_NAME", "MIDDLE_NAME", "SUFFIX", "CITY_IN_ADDRESS", "ZIP_CODE_IN_ADDRESS", "STATE_IN_ADDRESS", "STATE_NAME",
          "DOCUMENT_NUMBER", "EXPIRATION_DATE", "DATE_OF_BIRTH", "DATE_OF_ISSUE", "ID_TYPE", "ENDORSEMENTS", "VETERAN", "RESTRICTIONS", "CLASS",
          "ADDRESS", "COUNTY", "PLACE_OF_BIRTH", "MRZ_CODE")
LABELS = [("DOCUMENT_NUMBER", r"(4d\s*)?((dl|id) ?no\b\.?|dl\s?#?|lic(ense)?\.? ?(no|#|number)|id ?(no|#|number)|passport no\.?|dln|dl ?no)\b\.?#?"),
          ("EXPIRATION_DATE", r"(4b\s*)?(exp(ires|iry)?( date)?|date of expir(ation|y)|expiration date)\b"), ("DATE_OF_ISSUE", r"(4a\s*)?(iss(ued)?|date of issue|issue date)\b"),
          ("DATE_OF_BIRTH", r"(3\s*)?(dob|date of birth|birth date)\b"), ("PLACE_OF_BIRTH", r"place of birth\b"),
          ("LAST_NAME", r"(1\s*)?(ln|surname|last name|family name)\b"), ("MIDDLE_NAME", r"middle( name| initial)?\b"), ("SUFFIX", r"suffix\b"), ("FULL", r"(full )?name\b"), ("GIVEN", r"(2\s*)?(fn|given names?|first and middle names?|first name)\b"),
          ("CLASS", r"(9a?\s*)?class\b"), ("RESTRICTIONS", r"(12\s*)?(rest(r|rictions)?)\b"), ("ENDORSEMENTS", r"(9a\s*)?end(orsements)?\b"),
          ("ADDRESS", r"(8\s*)?add(ress)?\b"), ("COUNTY", r"county\b"), ("VETERAN", r"veteran\b"),
          ("", r"(15\s*)?sex\b|nationality\b|authority\b|(16\s*)?hgt\b|(17\s*)?wgt\b|(18\s*)?eyes\b|specimen\b|photo\b|passport\b|type\b|code\b")]
STATES = ("ALABAMA ALASKA ARIZONA ARKANSAS CALIFORNIA COLORADO CONNECTICUT DELAWARE FLORIDA GEORGIA HAWAII IDAHO ILLINOIS INDIANA IOWA KANSAS "
          "KENTUCKY LOUISIANA MAINE MARYLAND MASSACHUSETTS MICHIGAN MINNESOTA MISSISSIPPI MISSOURI MONTANA NEBRASKA NEVADA NEW_HAMPSHIRE NEW_JERSEY "
          "NEW_MEXICO NEW_YORK NORTH_CAROLINA NORTH_DAKOTA OHIO OKLAHOMA OREGON PENNSYLVANIA RHODE_ISLAND SOUTH_CAROLINA SOUTH_DAKOTA TENNESSEE TEXAS "
          "UTAH VERMONT VIRGINIA WASHINGTON WEST_VIRGINIA WISCONSIN WYOMING").replace("_", "\u00a0").split(" ")
STATES = tuple(s.replace("\u00a0", " ") for s in STATES)
SUFFIX = re.compile(r"^(JR|SR|II|III|IV)\.?$")


def _label(text: str) -> tuple:
    """(field, length of the label) at the start of a text, or (None, 0)."""
    low = text.lower()
    for name, p in LABELS:
        if m := re.match(p + r"\s*:?", low):
            return name, m.end()
    return None, 0


def read(sheet: Sheet) -> dict:
    """{field: text} of what the page says."""
    got: dict = {}
    lines = sheet.lines
    text = " ".join(b.flat for b in lines)
    passport = bool(re.search(r"\bPASSPORT\b", text)) or "P<" in text
    for b in lines:
        name, end = _label(b.flat)
        if not name or got.get(name):
            continue
        value = b.flat[end:].strip(" :")
        if not value or re.fullmatch(r"[#.]+", value):
            value = _beside(b, lines) or _below(b, lines)
        elif name == "ADDRESS":
            pass
        if name == "ADDRESS":
            first = value
            more = _next(first, lines)
            _address(got, first, more)
        elif name == "FULL":                    # "THADDEUS ORRIN" over "WINDLESTRAW JR", or all in one line
            under = _next(value, lines)
            first, last = (value, under) if under and _label(under)[0] is None and re.fullmatch(r"[A-Za-z' .-]+", under) else ("", "")
            if not first and "," in value:
                last, first = (x.strip() for x in value.split(",", 1))
            elif not first:
                parts = value.split()
                n = 2 if len(parts) > 2 and SUFFIX.match(parts[-1]) else 1
                first, last = " ".join(parts[:-n]), " ".join(parts[-n:])
            given = first.split()
            got.setdefault("FIRST_NAME", given[0] if given else "")
            got.setdefault("MIDDLE_NAME", " ".join(given[1:]))
            got.setdefault("LAST_NAME", last)
        elif name == "GIVEN":
            parts = value.split()
            if len(parts) > 1 and SUFFIX.match(parts[-1]):
                got["SUFFIX"] = parts.pop()
            got["FIRST_NAME"] = parts[0] if parts else ""
            if parts[1:] or "MIDDLE_NAME" not in got:
                got["MIDDLE_NAME"] = " ".join(parts[1:])
        elif value:
            got[name] = value
    for b in lines:                             # "1 SANDOVERRE", "2 MARISOL ITZEL", "8 4182 W OCOTILLO WASH DR": the numbers of the card standard alone
        m = re.match(r"([128]) ((?:[A-Z][A-Z'-]+ ?)+|\d+ .+)$", b.flat)
        if not m or _label(b.flat)[0]:
            m2 = re.fullmatch(r"([128])", b.flat)
            value = _beside(b, lines) if m2 else ""
            code = m2[1] if m2 and value and value.isupper() else ""
        else:
            code, value = m[1], m[2]
        if code == "1" and not got.get("LAST_NAME"):
            got["LAST_NAME"] = value
        elif code == "2" and not got.get("FIRST_NAME"):
            got["FIRST_NAME"], got["MIDDLE_NAME"] = value.split()[0], " ".join(value.split()[1:])
        elif code == "8" and not got.get("ADDRESS"):
            _address(got, value, _next(value, lines) or next((o.flat for o in lines if re.search(r", [A-Z]{2} \d{5}", o.flat)), ""))
    if last := got.get("LAST_NAME"):
        parts = last.split()
        if len(parts) > 1 and SUFFIX.match(parts[-1]):
            got["SUFFIX"], got["LAST_NAME"] = parts[-1], " ".join(parts[:-1])
    if passport:
        got["ID_TYPE"] = "PASSPORT"
        got["MRZ_CODE"] = "\n".join(b.flat.replace(" ", "") for b in lines if b.flat.count("<") >= 5)
        got["PLACE_OF_BIRTH"] = got.get("PLACE_OF_BIRTH", "").replace(",", "")
    elif re.search(r"\b(driver'?s? licen[sc]e|identification card|id card)\b", text.lower()) or "DOCUMENT_NUMBER" in got:
        got["ID_TYPE"] = "DRIVER LICENSE FRONT"
        got["STATE_NAME"] = next((s for b in lines for s in STATES if b.flat.upper() == s or b.flat.upper().startswith(s + " ")), "")
    for k in ("EXPIRATION_DATE", "DATE_OF_BIRTH", "DATE_OF_ISSUE"):
        if got.get(k) and not iso(got[k]):
            got[k] = ""
    return got if got.get("ID_TYPE") else {}


def _beside(b: Bit, lines: list) -> str:
    x0, y0, x1, y1 = b.box()
    row = [o for o in lines if o is not b and o.box()[0] >= x1 - 0.005 and min(o.box()[3], y1) - max(o.box()[1], y0) > 0.4 * (y1 - y0)
           and o.box()[0] - x1 < 0.25]
    o = min(row, key=lambda o: o.box()[0], default=None)
    return o.flat if o is not None and not (_label(o.flat)[0] is not None and re.match(r"\d|[a-z]", o.flat.lower()) and _label(o.flat)[1] >= 2) else ""


def _below(b: Bit, lines: list) -> str:
    x0, _, _, y1 = b.box()
    under = [o for o in lines if o is not b and abs(o.box()[0] - x0) < 0.02 and 0 <= o.box()[1] - y1 < 0.05]
    o = min(under, key=lambda o: o.box()[1], default=None)
    return o.flat if o is not None else ""


def _next(first: str, lines: list) -> str:
    at = next((b for b in lines if b.flat == first or b.flat.endswith(first)), None)
    return _below(at, lines) if at is not None else ""


def _address(got: dict, street: str, place: str):
    got["ADDRESS"] = street
    if m := re.match(r"(.+?),?\s+([A-Z]{2})\s+(\d{5}(?:-\d{4})?)", place):
        got["CITY_IN_ADDRESS"], got["STATE_IN_ADDRESS"], got["ZIP_CODE_IN_ADDRESS"] = m[1], m[2], m[3]


def printed(sheet: Sheet, label: str) -> str:
    """The value printed beside or under a small label ("SEX F", "Authority" over "United States ...")."""
    for b in sheet.lines:
        if m := re.match(rf"(\d{{1,2}}[a-d]?\.?\s*)?({label})\b\s*:?\s*", b.flat.lower()):
            value = b.flat[m.end():] or _beside(b, sheet.lines) or _below(b, sheet.lines)
            return "" if _label(value)[0] is not None and len(value.split()) <= 2 and not re.search(r"\d", value) else value
    return ""


def fields(sheet: Sheet, confidence: float, given: dict = {}) -> list:  # noqa: B006
    got = {**read(sheet), **{k: v or "" for k, v in given.items()}}
    empty = not got
    out = []
    for name in FIELDS:
        text = got.get(name, "")
        value: dict = {"Text": text}
        if text and name in ("EXPIRATION_DATE", "DATE_OF_BIRTH", "DATE_OF_ISSUE") and iso(text):
            value["NormalizedValue"] = {"Value": iso(text), "ValueType": "Date"}
        value["Confidence"] = 0.0 if empty else float(confidence)
        out.append({"Type": {"Text": name}, "ValueDetection": value})
    return out
