"""AnalyzeExpense, AnalyzeID, lending and their jobs: parameters and errors (what they read is scored elsewhere).
`expect` was written before the first recording (2026-12-28)."""
from .cases_core import BAD, INVALID, S3BAD, UNSUPPORTED, doc, s3

CASES: list = []


def case(name, op, expect, wait=False, after=None, pages=1, keep=None, **params):
    c = {"name": name, "op": op, "expect": expect, "params": params, "pages": pages}
    c.update({k: v for k, v in (("wait", wait), ("after", after), ("keep", keep)) if v})
    CASES.append(c)


for n, expect in {"one": "ok", "two": UNSUPPORTED, "blank": "ok", "garbage": UNSUPPORTED, "empty": INVALID,
                  "pdf_locked": UNSUPPORTED, "png": "ok", "pdf_10mb_plus": INVALID}.items():
    case(f"expense_{n}", "analyze_expense", expect, Document=doc(n), keep="full" if expect == "ok" else None)
case("expense_neither", "analyze_expense", INVALID, Document={})
case("expense_missing_key", "analyze_expense", S3BAD, Document={"S3Object": {"Bucket": "${bucket}", "Name": "none"}})

for n, expect in {"one": "ok", "two": "ok", "blank": "ok", "garbage": UNSUPPORTED, "empty": INVALID, "png": "ok"}.items():
    case(f"id_{n}", "analyze_id", expect, DocumentPages=[doc(n)], pages=2, keep="full" if expect == "ok" else None)
case("id_none", "analyze_id", "ParamValidationError", DocumentPages=[])
case("id_two_pages", "analyze_id", "ok", DocumentPages=[doc("png"), doc("jpeg")], pages=2, keep="full")
case("id_three_pages", "analyze_id", INVALID, DocumentPages=[doc("png")] * 3, pages=3)
case("id_neither", "analyze_id", INVALID, DocumentPages=[{}])
case("id_second_bad", "analyze_id", UNSUPPORTED, DocumentPages=[doc("png"), doc("garbage")])
case("id_missing_key", "analyze_id", S3BAD, DocumentPages=[{"S3Object": {"Bucket": "${bucket}", "Name": "none"}}])

for kind, start, get, extra in (("expense_job", "start_expense_analysis", "get_expense_analysis", ()),
                                ("lending_job", "start_lending_analysis", "get_lending_analysis", ("get_lending_analysis_summary",))):
    for n in ("two", "blank", "garbage", "pdf_locked"):
        pages = {"two": 2}.get(n, 1)
        case(f"{kind}_{n}", start, "ok", DocumentLocation=s3(n), pages=pages)
        case(f"{kind}_{n}_result", get, "ok", JobId="${job:%s_%s}" % (kind, n), wait=True, keep="full" if n in ("two", "blank") else None)
        for g in extra:
            case(f"{kind}_{n}_summary", g, "ok", JobId="${job:%s_%s}" % (kind, n), after=[f"{kind}_{n}_result"],
                 keep="full" if n in ("two", "blank") else None)
    case(f"{kind}_empty", start, BAD, DocumentLocation=s3("empty"))
    case(f"{kind}_missing", start, S3BAD, DocumentLocation={"S3Object": {"Bucket": "${bucket}", "Name": "none"}})
    case(f"{kind}_unknown_id", get, "InvalidJobIdException", JobId="0" * 64)
    case(f"{kind}_first_of_one", get, "ok", JobId="${job:%s_two}" % kind, MaxResults=1, after=[f"{kind}_two_result"])
    case(f"{kind}_second_of_one", get, "ok", JobId="${job:%s_two}" % kind, MaxResults=1, NextToken="${next:%s_first_of_one}" % kind)
    case(f"{kind}_over_limit", get, "ok", JobId="${job:%s_two}" % kind, MaxResults=21, after=[f"{kind}_two_result"])
    case(f"{kind}_bad_token", get, INVALID, JobId="${job:%s_two}" % kind, NextToken="bogus", after=[f"{kind}_two_result"])
    case(f"{kind}_as_text_job", "get_document_text_detection", "InvalidJobIdException", JobId="${job:%s_two}" % kind)
    case(f"{kind}_output", start, "ok", DocumentLocation=s3("two"), OutputConfig={"S3Bucket": "${bucket}", "S3Prefix": kind}, pages=2)
    case(f"{kind}_output_result", get, "ok", JobId="${job:%s_output}" % kind, wait=True)
case("lending_summary_unknown_id", "get_lending_analysis_summary", "InvalidJobIdException", JobId="0" * 64)
case("lending_expense_id", "get_lending_analysis", "InvalidJobIdException", JobId="${job:expense_job_two}")


def after_real(tx, s3, ctx, known, scrub):
    """The files OutputConfig wrote: their names, and the first of each kind in full."""
    import json

    from .run import RECORDED
    files = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=ctx["bucket"]):
        for obj in page.get("Contents", []):
            if obj["Key"].startswith("docs/"):
                continue
            got = s3.get_object(Bucket=ctx["bucket"], Key=obj["Key"])
            body = got["Body"].read()
            files[obj["Key"]] = {"type": got.get("ContentType"), "size": len(body) if len(body) < 100 else "larger",
                                 "start": scrub(body[:8].decode("latin1"))}
            if len(body) > 100 and body[:1] in b"{[":
                kind = obj["Key"].split("/")[0] + "_" + obj["Key"].split("/", 2)[-1].replace("/", "_")
                (RECORDED / "documents").mkdir(parents=True, exist_ok=True)
                (RECORDED / "documents" / f"file_{kind}.json").write_text(scrub(body.decode()))
    if files:
        known["_output_files"] = json.loads(scrub(json.dumps(files)))
