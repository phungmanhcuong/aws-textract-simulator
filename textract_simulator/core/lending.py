"""AnalyzeLending: which kind of loan paper a page is, and its fields. The field lists of W-2 forms, payslips, bank statements
and utility bills, with their empty entries, are from recorded answers (tests/fixtures/api/recorded/papers); the other
kinds are recognised by their title and give the page's own labels as OTHER fields."""
from __future__ import annotations

import re

from . import expense, identity
from .queries import KINDS
from .sheet import Bit, Sheet, geometry

# every kind AnalyzeLending knows, as its summary lists them, with what tells it apart on the page (None: never found here)
KINDS_OF_PAGE = {
    "1040_SCHEDULE_C": r"schedule c\b.*profit or loss", "1005": r"form 1005|verification of employment", "1099_SSA": r"ssa-1099|social security benefit statement",
    "1099_INT": r"1099-int", "DEMOGRAPHIC_ADDENDUM": r"demographic (information )?addendum", "1065": r"form 1065|return of partnership income",
    "1040": r"form 1040\b|individual income tax return", "1120_S": r"form 1120-?s\b", "IDENTITY_DOCUMENT": r"driver'?s? licen[sc]e\b|identification card|\bpassport\b.*(nationality|surname)",
    "SSA_89": r"ssa-89|authorization for the social security administration", "MORTGAGE_STATEMENT": r"mortgage statement", "1099_MISC": r"1099-misc",
    "CHECKS": r"pay to the\s*order of", "HOA_STATEMENT": r"\bhoa\b.*statement|homeowners'? association", "INVESTMENT_STATEMENT": r"(investment|brokerage) (account )?statement|portfolio statement",
    "1120": r"form 1120\b|corporation income tax return", "1003": r"form 1003|uniform residential loan application", "VBA_26_0551": r"26-0551",
    "1099_R": r"1099-r\b", "PAYSLIPS": r"earnings statement|pay ?slip|pay ?stub|\bpay period\b.*\bnet pay\b|\bnet pay\b.*\bpay period\b",
    "1008": r"form 1008|uniform underwriting", "W_2": r"\bw-2\b", "1099_NEC": r"1099-nec", "BANK_STATEMENT": r"(account|bank) statement\b.*balance|statement period.*(deposit|balance)",
    "1040_SCHEDULE_E": r"schedule e\b.*supplemental", "UTILITY_BILLS": r"(electric|gas|water|utility|sewer) (bill|company|service|statement)\b.*(meter|usage|kwh|therms|due)|\bkwh\b",
    "W_9": r"\bw-9\b|request for taxpayer identification", "HUD_92900_B": r"92900-b", "PAYOFF_STATEMENT": r"payoff statement", "1099_G": r"1099-g\b",
    "CREDIT_CARD_STATEMENT": r"credit card statement|minimum payment due", "INVOICES": r"\binvoice\b|\bpurchase order\b|\border confirmation\b", "RECEIPTS": None,
    "1040_SCHEDULE_D": r"schedule d\b.*capital gains", "1099_DIV": r"1099-div",
}
FIRST = ["W_2", "W_9", "IDENTITY_DOCUMENT", "PAYSLIPS", "CREDIT_CARD_STATEMENT", "MORTGAGE_STATEMENT", "PAYOFF_STATEMENT", "INVESTMENT_STATEMENT",
         "HOA_STATEMENT", "BANK_STATEMENT", "UTILITY_BILLS"]
D, M = "date", "money"
FIELDS = {          # field, labels, wanted kind
    "W_2": [("FORM_YEAR", None, ""), ("EMPLOYEE_SSN", r"employee'?s social security number|^a\b.*ssn", ""), ("EMPLOYER_EIN", r"employer identification|\bein\b", ""),
            ("EMPLOYER_NAME", r"employer'?s name", "name"), ("EMPLOYER_ADDRESS", r"employer'?s name", "address"),
            ("EMPLOYEE_NAME", r"employee'?s (first )?name|^e\b.*employee", "name"), ("EMPLOYEE_ADDRESS", r"employee'?s (first )?name|^e\b.*employee", "address"),
            ("WAGES", r"^1\b|^wages, tips", ""), ("FEDERAL_INCOME_TAX_WITHHELD_AMOUNT", r"federal income tax", ""), ("SOCIAL_SECURITY_WAGES_AMOUNT", r"social security wages", ""),
            ("SOCIAL_SECURITY_TAXES_WITHHELD_AMOUNT", r"social security tax", ""), ("MEDICARE_WAGES_AMOUNT", r"medicare wages", ""),
            ("MEDICARE_TAX_WITHHELD_AMOUNT", r"medicare tax", ""), ("SOCIAL_SECURITY_TIP_AMOUNT", r"social security tips", ""), ("ALLOCATED_TIPS_AMOUNT", r"allocated tips", ""),
            ("DEPENDENT_CARE_BENEFITS_AMOUNT", r"dependent care", ""), ("EMPLOYER_STATE_ID_NUMBER", r"state id", ""), ("STATE", r"^15 state\b|^state$", ""),
            ("BENEFIT_STATE_WAGES_AMOUNT", r"state wages", ""), ("STATE_INCOME_TAX_AMOUNT", r"state income tax", ""), ("LOCAL_WAGES_AMOUNT", r"local wages", ""),
            ("LOCAL_INCOME_TAX_AMOUNT", r"local income tax", ""), ("LOCALITY_NAME", r"locality", ""), ("STATUTORY_EMPLOYEE", None, ""), ("RETIREMENT_PLAN", None, ""),
            ("THIRD_PARTY_SICK_PAY", None, "")],
    "PAYSLIPS": [("PAY_PERIOD_START_DATE", r"pay period|period (start|begin)", "first date"), ("PAY_PERIOD_END_DATE", r"pay period|period end", "last date"),
                 ("PAY_DATE", r"^(pay|check|payment) date", D), ("BORROWER_NAME", r"^employee( name)?:?$|^name", ""), ("BORROWER_ADDRESS", r"employee address", ""),
                 ("COMPANY_NAME", None, "top"), ("COMPANY_ADDRESS", None, "top address"), ("FEDERAL_FILING_STATUS", r"federal filing", ""), ("STATE_FILING_STATUS", r"state filing", ""),
                 ("CURRENT_GROSS_PAY", r"^gross pay", "current"), ("YTD_GROSS_PAY", r"^gross pay", "ytd"), ("CURRENT_NET_PAY", r"^net pay", "current"), ("YTD_NET_PAY", r"^net pay", "ytd"),
                 ("REGULAR_HOURLY_RATE", r"^regular", "rate"), ("HOLIDAY_HOURLY_RATE", r"^holiday", "rate"), ("YTD_CHILD_SUPPORT", r"child support", "ytd"),
                 ("YTD_GARNISHMENTS", r"garnishment", "ytd"), ("CURRENT_CHILD_SUPPORT", r"child support", "current"), ("CURRENT_GARNISHMENTS", r"garnishment", "current"),
                 ("WARNINGS_MESSAGES_NOTES", None, ""), ("CURRENT_REGULAR_PAY", r"^regular", "current"), ("YTD_REGULAR_PAY", r"^regular", "ytd")],
    "BANK_STATEMENT": [("BORROWER_NAME", r"account (holder|owner|name)|^customer( name)?:?$", ""), ("BORROWER_ADDRESS", r"mailing address", ""), ("BANK_NAME", None, "top"),
                       ("ACCOUNT_NUMBER", r"account (number|no)", ""), ("ACCOUNT_TYPE", r"account type", ""), ("PERIOD_START_DATE", r"statement period|period", "first date"),
                       ("PERIOD_END_DATE", r"statement period|period", "last date"), ("BANK_CONTACT_NUMBER", None, "phone"), ("BANK_ADDRESS", None, "top address"),
                       ("BEGINNING_BALANCE", r"(beginning|opening|previous) balance", ""), ("TOTAL_DEPOSIT", r"total deposits?|deposits (and|&) credits", ""),
                       ("TOTAL_WITHDRAWAL", r"total withdrawals?|withdrawals (and|&) debits", ""), ("ENDING_BALANCE", r"(ending|closing) balance", ""), ("AVERAGE_BALANCE", r"average", "")],
    "UTILITY_BILLS": [("BORROWER_NAME", r"^(customer|account holder)( name)?:?$", ""), ("PROPERTY_ADDRESS", r"service address|property address", ""), ("UTILITY_TYPE", None, "utility"),
                      ("COMPANY_NAME", None, "top"), ("COMPANY_ADDRESS", None, "top address")],
}
FIELD_1099 = [("FEDERAL_INCOME_TAX_WITHHELD", r"federal income tax"), ("PAYER_TIN", r"payer'?s (tin|federal|identification)"), ("RECIPIENT_NAME", r"recipient'?s name"),
              ("INTEREST_INCOME", r"interest income"), ("EARLY_WITHDRAWAL_PENALTY", r"early withdrawal"), ("RECIPIENT_TIN", r"recipient'?s (tin|identification)")]


def kind(sheet: Sheet) -> str:
    text = " ".join(b.flat for b in sheet.lines).lower()
    head = " ".join(b.flat for b in sheet.lines[:6]).lower()
    for k in [*(k for k in KINDS_OF_PAGE if k[0].isdigit() or k in ("SSA_89", "VBA_26_0551", "HUD_92900_B")), *FIRST]:
        p = KINDS_OF_PAGE[k]
        if p and re.search(p, head if k in ("INVOICES", "CHECKS") else text):
            return k
    if re.search(KINDS_OF_PAGE["INVOICES"] or "", head):
        return "INVOICES"
    if re.search(r"\btotal\b", text) and re.search(r"\b(receipt|cash|visa|mastercard|debit|credit card|change|thank you|subtotal)\b", text):
        return "RECEIPTS"
    if re.search(KINDS_OF_PAGE["CHECKS"] or "", text):
        return "CHECKS"
    return "UNCLASSIFIED"


def _labelled(sheet: Sheet) -> list:
    """(label, value) of every box, label and table row: "a Employee's social security number" above "900-12-3456" too."""
    out = []
    for b in sheet.merged + [b for _, rows in sheet.tables for row in rows for b in row.values()]:
        inside = {w["Id"] for w in b.words}
        lines = [x for x in sheet.lines if x.words[0]["Id"] in inside]
        if len(lines) >= 2:                         # a small label over its value, in one box
            first = lines[0].box()
            if first[3] - first[1] <= 0.92 * (lines[1].box()[3] - lines[1].box()[1]) or re.match(r"\w{1,2} [A-Z]|[A-Z']{4,}", lines[0].flat):
                out.append((lines[0], Bit([w for x in lines[1:] for w in x.words])))
    out += [(k, v) for k, v in sheet.pairs if v.words]
    for b in sheet.lines:
        if m := re.match(r"([A-Z][A-Za-z ]{3,28}):\s+(\S.*)", b.flat):
            out.append((b.cut(*m.span(1)), b.cut(*m.span(2))))
    return out


def _table_value(sheet: Sheet, row_label: str, column: str):
    """The cell in the row that starts with a label and the column whose header says current, ytd or rate."""
    names = {"current": r"current|this period|amount", "ytd": r"ytd|year to date", "rate": r"\brate\b"}[column]
    for heads, rows in sheet.tables:
        for i, row in enumerate(rows):
            first = row.get(1)
            if i in heads or not first or not re.search(row_label, first.flat.lower()):
                continue
            for c, b in sorted(row.items()):
                head = " ".join(rows[h][c].flat for h in sorted(heads) if c in rows[h]).lower()
                if c > 1 and b.words and re.search(names, head):
                    return b
    return None


def _value(sheet: Sheet, pairs: list, label, how: str):
    top = [b for b in sheet.lines[:5]]
    if how == "top" and top:
        text = top[0].flat
        end = re.search(r"\s+-\s+", text)
        return top[0].cut(0, end.start()) if end else top[0]
    if how == "top address":
        return next((b for b in top[1:] if expense.PLACE.search(b.flat)), None)
    if how == "phone":
        return next((b.cut(*m.span()) for b in top if (m := re.search(r"\(\d{3}\) \d{3}-\d{4}", b.flat))), None)
    if label is None:
        return None
    if how in ("current", "ytd", "rate"):
        return _table_value(sheet, label, how)
    hit = next((v for k, v in pairs if re.search(label, k.flat.lower())), None)
    if hit is None:
        return None
    if how in ("first date", "last date"):
        dates = [m.span(1) for m in KINDS["date"].finditer(hit.flat)]
        return hit.cut(*dates[0 if how == "first date" else -1]) if dates else None
    if how in ("name", "address"):
        rows = hit.text.split("\n")
        n = len(rows[0].split())
        return Bit(hit.words[:n]) if how == "name" else Bit(hit.words[n:]) if len(rows) > 1 else None
    return hit


class Lending:
    def __init__(self, sheet: Sheet, page: int, confidence: float, given: dict = {}):  # noqa: B006
        self.s, self.page, self.conf = sheet, page, float(confidence)
        self.kind = kind(sheet)
        self.given = given

    def _detected(self, b: Bit, text: str = "") -> dict:
        return {"Text": text or b.flat, "Geometry": geometry(b.box()), "Confidence": self.conf}

    def result(self) -> dict:
        blank = not self.s.lines
        out = {"Page": self.page, "PageClassification": {
            "PageType": [{"Value": self.kind, "Confidence": 0.0 if blank else self.conf}],
            "PageNumber": [{"Value": self._number(), "Confidence": 0.0 if blank else self.conf}]}, "Extractions": []}
        if self.kind in ("INVOICES", "RECEIPTS"):
            doc = expense.Expense(self.s, self.page, self.conf, self.given).document(1, blocks=False)
            out["Extractions"] = [{"ExpenseDocument": {k: doc[k] for k in ("SummaryFields", "LineItemGroups")}}]
        elif self.kind == "IDENTITY_DOCUMENT":
            out["Extractions"] = [{"IdentityDocument": {"IdentityDocumentFields": identity.fields(self.s, self.conf, self.given)}}]
        elif self.kind != "UNCLASSIFIED":
            signed = [{"Confidence": self.conf, "Geometry": b["Geometry"]} for b in self.s.blocks if b["BlockType"] == "SIGNATURE"]
            out["Extractions"] = [{"LendingDocument": {"LendingFields": self._fields(), "SignatureDetections": signed}}]
        return out

    def _number(self) -> str:
        for b in self.s.lines[-3:]:
            if m := re.search(r"\bpage (\d+)( of \d+)?\b", b.flat.lower()):
                return m[1]
        return "undetected"

    def _fields(self) -> list:
        pairs, out = _labelled(self.s), []
        if self.kind in FIELDS:
            for name, label, how in FIELDS[self.kind]:
                field: dict = {"Type": name, "ValueDetections": []}
                if name in self.given:
                    if self.given[name]:
                        field["ValueDetections"] = [{"Text": self.given[name], "Confidence": self.conf}]
                elif how == "utility":
                    text = " ".join(b.flat for b in self.s.lines).lower()
                    b = next((b for b in self.s.lines if re.search("electric|gas|water", b.flat.lower())), None)
                    word = next((n for n, p in (("Electricity", "electric|kwh"), ("Gas", "gas|therm"), ("Water", "water")) if re.search(p, text)), "")
                    if b is not None and word:
                        field["ValueDetections"] = [self._detected(b, word)]
                elif name == "FORM_YEAR":
                    b = next((b.cut(*m.span()) for b in self.s.lines[:6] if (m := re.search(r"\b20\d\d\b", b.flat))), None)
                    if b is not None:
                        field["ValueDetections"] = [self._detected(b)]
                elif (b := _value(self.s, pairs, label, how)) is not None and b.words:
                    field["ValueDetections"] = [self._detected(b)]
                out.append(field)
            return out
        seen: set = set()
        for k, v in pairs:
            ids = frozenset(w["Id"] for w in v.words)
            if ids & seen:
                continue
            seen |= ids
            name = next((n for n, p in FIELD_1099 if re.search(p, k.flat.lower())), "OTHER") if self.kind.startswith("1099") else "OTHER"
            out.append({"Type": name, "KeyDetection": self._detected(k), "ValueDetections": [self._detected(v)]})
        return out


def summary(results: list) -> dict:
    groups: list = []
    for r in results:
        name = r["PageClassification"]["PageType"][0]["Value"]
        g = next((g for g in groups if g["Type"] == name), None)
        if g is None:
            g = {"Type": name, "SplitDocuments": [], "DetectedSignatures": [], "UndetectedSignatures": []}
            groups.append(g)
        number = r["PageClassification"]["PageNumber"][0]["Value"]
        last = g["SplitDocuments"][-1] if g["SplitDocuments"] else None
        if last and last["Pages"][-1] == r["Page"] - 1 and number.isdigit() and int(number) > 1:       # "Page 2" goes on
            last["Pages"].append(r["Page"])
        else:
            g["SplitDocuments"].append({"Index": len(g["SplitDocuments"]) + 1, "Pages": [r["Page"]]})
        if any(e.get("LendingDocument", {}).get("SignatureDetections") for e in r["Extractions"]):
            g["DetectedSignatures"].append({"Page": r["Page"]})
    found = {g["Type"] for g in groups}
    names = [k for k in KINDS_OF_PAGE if k not in found]
    if "UNCLASSIFIED" not in found:
        names.insert(names.index("W_9") + 1 if "W_9" in names else len(names), "UNCLASSIFIED")
    return {"DocumentGroups": groups, "UndetectedDocumentTypes": names}
