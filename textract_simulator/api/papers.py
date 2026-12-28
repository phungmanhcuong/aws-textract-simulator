"""AnalyzeExpense, AnalyzeID, the expense and lending jobs. Parameters, errors, paging and output files as recorded
(tests/fixtures/api/recorded/documents.json and papers.json)."""
from __future__ import annotations

import io

from ..core import expense, identity, lending
from ..core.queries import by_page
from ..core.sheet import Sheet
from .jobs import Job, Kind

EXPENSE = Kind("StartExpenseAnalysis", "AnalyzeExpenseModelVersion", "ExpenseDocuments", 20)
LENDING = Kind("StartLendingAnalysis", "AnalyzeLendingModelVersion", "Results", 30)
ALL = ("TABLES", "FORMS", "LAYOUT", "SIGNATURES")


class Papers:
    """Mixin of Simulator."""

    def _number(self) -> float:
        return 99.0 if self.confidence == "realistic" else float(self.confidence)

    def _sheets(self, data: bytes, response: str) -> list:
        return [Sheet(blocks) for blocks in by_page(self._simulate(data, ALL, response)["Blocks"])]

    def _expense(self, data: bytes, response: str) -> dict:
        sheets = self._sheets(data, response)
        return {"DocumentMetadata": {"Pages": len(sheets)}, "ExpenseDocuments": [
            expense.Expense(s, n, self._number(), self.fields).document(n) for n, s in enumerate(sheets, 1)]}

    def _op_AnalyzeExpense(self, p):
        return self._expense(self._one_page(self._load(p.get("Document") or {})), "sync")

    def _op_AnalyzeID(self, p):
        documents = [self._one_page(self._load(d)) for d in p["DocumentPages"]]
        out = []
        for n, data in enumerate(documents, 1):
            sheet = self._sheets(data, "sync")[0]
            blocks = _text_blocks(sheet)
            out.append({"DocumentIndex": n, "IdentityDocumentFields": identity.fields(sheet, self._number(), self.fields), "Blocks": blocks})
        return {"IdentityDocuments": out, "DocumentMetadata": {"Pages": len(documents)}, "AnalyzeIDModelVersion": "1.0"}

    def _op_StartExpenseAnalysis(self, p):
        return self._start(p, EXPENSE, lambda data: self._expense(data, "async"))

    def _op_GetExpenseAnalysis(self, p):
        return self._get(p, EXPENSE)

    def _op_StartLendingAnalysis(self, p):
        def read(data: bytes) -> dict:
            results = [lending.Lending(s, n, self._number(), self.fields).result() for n, s in enumerate(self._sheets(data, "async"), 1)]
            return {"DocumentMetadata": {"Pages": len(results)}, "Results": results, "data": data}
        return self._start(p, LENDING, read)

    def _op_GetLendingAnalysis(self, p):
        return self._get(p, LENDING)

    def _op_GetLendingAnalysisSummary(self, p):
        job = self._job(p, LENDING)
        job.polls += 1
        if job.polls <= self.in_progress:
            return {"JobStatus": "IN_PROGRESS", LENDING.version: "1.0"}
        self._finish(job)
        if job.status == "FAILED":
            return {"JobStatus": "FAILED", "StatusMessage": job.message, LENDING.version: "1.0"}
        return {"DocumentMetadata": job.result["DocumentMetadata"], "JobStatus": job.status, "Summary": lending.summary(job.result["Results"]),
                LENDING.version: "1.0"}

    def _write_lending(self, job: Job):
        """detailedResponse/1, summaryResponse/1 and one PDF per document found."""
        head = {LENDING.version: "1.0", "DocumentMetadata": job.result["DocumentMetadata"], "JobStatus": job.status, "StatusMessage": job.message,
                "Warnings": None}
        results = job.result["Results"]
        for n, at in enumerate(range(0, max(len(results), 1), LENDING.page), 1):
            self._put_json(job, f"detailedResponse/{n}", {**head, "NextToken": None, "Results": results[at:at + LENDING.page]})
        found = lending.summary(results)
        self._put_json(job, "summaryResponse/1", {**head, "Summary": found})
        for g in found["DocumentGroups"]:
            for doc in g["SplitDocuments"]:
                pdf = _pages(job.result["data"], doc["Pages"])
                if pdf:
                    self._put(job, f"splitDocuments/{g['Type']}/{g['Type']}_{doc['Index']}.pdf", pdf, "application/pdf")


def _text_blocks(sheet: Sheet) -> list:
    return expense.Expense(sheet, 1, 99.0).document(1)["Blocks"]


def _pages(data: bytes, pages: list) -> bytes:
    """A PDF of some pages of a PDF, or of a picture ("" when that cannot be made)."""
    try:
        import pypdfium2
        new, buf = pypdfium2.PdfDocument.new(), io.BytesIO()
        if data[:5] == b"%PDF-":
            new.import_pages(pypdfium2.PdfDocument(data), [p - 1 for p in pages])
            new.save(buf)
        else:
            from PIL import Image
            im = Image.open(io.BytesIO(data))
            im.seek(pages[0] - 1)
            im.convert("RGB").save(buf, "PDF")
        return buf.getvalue()
    except Exception:  # noqa: BLE001  (pdfplumber's renderer or Pillow is missing, or a .docx was read)
        return b""
