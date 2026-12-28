"""What AnalyzeExpense, AnalyzeID and AnalyzeLending read on the invented papers of papers.py and on invoices of the
benchmark. `expect` was written before the first recording (2026-12-28)."""
import io

from .documents import DOCUMENTS, REPO
from .papers import PAPERS

ROUNDS = REPO / "benchmarks/docx_vs_pdf_textract"
INVOICES = {"tax_invoice": "round12", "order_confirmation": "round7", "purchase_order": "round1", "hotel_booking_confirmation": "round15",
            "service_work_order": "round15", "freight_quote": "round12"}
DOCUMENTS.update({f"paper_{n}": make for n, make in PAPERS.items()})
DOCUMENTS.update({f"paper_{n}": (lambda n=n, r=r: (ROUNDS / r / "pdf" / f"{n}.pdf").read_bytes()) for n, r in INVOICES.items()})
PACKAGE = ["w2", "form_1099_int", "payslip", "bank_statement", "utility_bill", "tax_invoice", "receipt_cafe", "licence_oregon"]


def package() -> bytes:
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter()
    for n in PACKAGE:
        w.append(PdfReader(io.BytesIO(DOCUMENTS[f"paper_{n}"]())))
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


DOCUMENTS["paper_package"] = package
CASES = [{"name": n, "op": "analyze_expense", "expect": "ok", "keep": "full", "params": {"Document": {"Bytes": "${doc:paper_%s}" % n}}}
         for n in [*INVOICES, *(p for p in PAPERS if p.startswith("receipt"))]]
CASES += [{"name": n, "op": "analyze_id", "expect": "ok", "keep": "full", "params": {"DocumentPages": [{"Bytes": "${doc:paper_%s}" % n}]}}
          for n in PAPERS if n.startswith(("licence", "passport"))]
CASES += [{"name": "package", "op": "start_lending_analysis", "expect": "ok", "pages": len(PACKAGE), "params": {
              "DocumentLocation": {"S3Object": {"Bucket": "${bucket}", "Name": "${s3:paper_package}"}},
              "OutputConfig": {"S3Bucket": "${bucket}", "S3Prefix": "lend"}}},
          {"name": "package_result", "op": "get_lending_analysis", "expect": "ok", "wait": True, "keep": "full", "params": {"JobId": "${job:package}"}},
          {"name": "package_summary", "op": "get_lending_analysis_summary", "expect": "ok", "keep": "full", "after": ["package_result"],
           "params": {"JobId": "${job:package}"}}]


def after_real(tx, s3, ctx, known, scrub):
    keys = [o["Key"] for p in s3.get_paginator("list_objects_v2").paginate(Bucket=ctx["bucket"], Prefix="lend/") for o in p.get("Contents", [])]
    if keys:
        import json
        known["_output_files"] = json.loads(scrub(json.dumps(keys)))
