"""AnalyzeDocument, DetectDocumentText and their asynchronous pairs: parameters, limits, formats, jobs, S3 output.
`expect` was written before the first recording (2026-12-28), from the documentation and earlier recordings."""

INVALID, UNSUPPORTED, BAD, S3BAD = ("InvalidParameterException", "UnsupportedDocumentException", "BadDocumentException",
                                    "InvalidS3ObjectException")
T = ["TABLES"]


def doc(n):
    return {"Bytes": "${doc:%s}" % n}


def s3(n, **more):
    return {"S3Object": {"Bucket": "${bucket}", "Name": "${s3:%s}" % n, **more}}


CASES: list = []


def case(name, op, expect, wait=False, **params):
    more = {"wait": True} if wait else {}
    for k in ("after", "pages", "keep"):
        if k in params:
            more[k] = params.pop(k)
    CASES.append({"name": name, "op": op, "expect": expect, "params": params, **more})


# -- one document of every kind, synchronous
for n, expect in {"one": "ok", "two": UNSUPPORTED, "blank": "ok", "docx": UNSUPPORTED, "garbage": UNSUPPORTED,
                  "empty": INVALID, "pdf_header_only": UNSUPPORTED, "pdf_cut": UNSUPPORTED, "pdf_locked": UNSUPPORTED,
                  "pdf_owner_locked": "ok", "pdf_10mb": "ok", "pdf_10mb_plus": "DocumentTooLargeException",
                  "pdf_40in": "ok", "pdf_41in": BAD, "pdf_126in": BAD, "png": "ok", "jpeg": "ok", "tiff": "ok",
                  "tiff_two": UNSUPPORTED, "gif": UNSUPPORTED, "bmp": UNSUPPORTED, "png_blank": "ok", "png_tiny": BAD,
                  "png_49px": BAD, "png_10000": "ok", "png_10001": BAD, "png_cut": BAD}.items():
    case(f"detect_{n}", "detect_document_text", expect, Document=doc(n))
for n in ("two", "pdf_10mb_plus", "garbage", "pdf_locked", "png_cut", "docx"):
    case(f"detect_s3_{n}", "detect_document_text", {"pdf_10mb_plus": "DocumentTooLargeException", "png_cut": BAD}.get(n, UNSUPPORTED),
         Document=s3(n))
for n in ("garbage", "pdf_locked", "pdf_10mb_plus", "empty", "png_tiny"):
    case(f"analyze_{n}", "analyze_document", {"pdf_10mb_plus": "DocumentTooLargeException", "empty": INVALID, "png_tiny": BAD}.get(n, UNSUPPORTED),
         Document=doc(n), FeatureTypes=T)

# -- the Document argument
case("document_neither", "analyze_document", INVALID, Document={}, FeatureTypes=T)
case("document_both", "analyze_document", INVALID, Document={**doc("one"), **s3("one")}, FeatureTypes=T)
case("s3_empty", "detect_document_text", INVALID, Document={"S3Object": {}})
case("s3_no_name", "detect_document_text", INVALID, Document={"S3Object": {"Bucket": "${bucket}"}})
case("s3_no_bucket", "detect_document_text", INVALID, Document={"S3Object": {"Name": "x.pdf"}})
case("s3_no_such_bucket", "detect_document_text", S3BAD, Document={"S3Object": {"Bucket": "${bucket}-none", "Name": "x"}})
case("s3_bad_bucket_name", "detect_document_text", INVALID, Document={"S3Object": {"Bucket": "a b", "Name": "x"}})
case("s3_no_such_key", "detect_document_text", S3BAD, Document={"S3Object": {"Bucket": "${bucket}", "Name": "none"}})
case("s3_bad_version", "detect_document_text", S3BAD, Document=s3("one", Version="none"))
case("s3_ok", "detect_document_text", "ok", Document=s3("one"))

# -- features and their options
case("features_empty", "analyze_document", INVALID, Document=doc("one"), FeatureTypes=[])
case("features_unknown", "analyze_document", INVALID, Document=doc("one"), FeatureTypes=["NOPE"])
case("features_lower", "analyze_document", INVALID, Document=doc("one"), FeatureTypes=["tables"])
case("features_twice", "analyze_document", "ok", Document=doc("one"), FeatureTypes=["TABLES", "TABLES"])
case("features_signatures_only", "analyze_document", "ok", Document=doc("one"), FeatureTypes=["SIGNATURES"])
case("features_layout_only", "analyze_document", "ok", Document=doc("one"), FeatureTypes=["LAYOUT"])
case("features_forms_only", "analyze_document", "ok", Document=doc("one"), FeatureTypes=["FORMS"])
case("features_and_bad_document", "analyze_document", INVALID, Document=doc("garbage"), FeatureTypes=["NOPE"])
case("features_and_missing_object", "analyze_document", INVALID, FeatureTypes=["NOPE"],
     Document={"S3Object": {"Bucket": "${bucket}", "Name": "none"}})
case("human_loop_unknown", "analyze_document", INVALID, Document=doc("one"), FeatureTypes=T, HumanLoopConfig={
    "HumanLoopName": "loop-1", "FlowDefinitionArn": "arn:aws:sagemaker:us-east-1:${account}:flow-definition/none"})


def queries(name, expect, qs, feats=("QUERIES",), **more):
    case("queries_" + name, "analyze_document", expect, Document=doc("one"), FeatureTypes=list(feats),
         QueriesConfig={"Queries": qs}, **more)


Q = {"Text": "What is the order number?"}
case("queries_no_config", "analyze_document", INVALID, Document=doc("one"), FeatureTypes=["QUERIES"])
queries("no_feature", INVALID, [Q], T)
queries("ok", "ok", [Q])
queries("none", "ParamValidationError", [])
queries("empty_text", "ParamValidationError", [{"Text": ""}])
queries("text_200", "ok", [{"Text": "What is the order number " + "x" * 174 + "?"}])
queries("text_201", INVALID, [{"Text": "What is the order number " + "x" * 175 + "?"}])
queries("text_not_latin", INVALID, [{"Text": "注文番号は何ですか"}])
queries("alias_ok", "ok", [{**Q, "Alias": "ORDER_NO"}])
queries("alias_201", INVALID, [{**Q, "Alias": "A" * 201}])
queries("same_text_twice", INVALID, [Q, Q])
queries("same_alias_twice", INVALID, [{**Q, "Alias": "A"}, {"Text": "Who is the customer?", "Alias": "A"}])
queries("fifteen", "ok", [{"Text": f"What is the price of item {i}?"} for i in range(15)])
queries("sixteen", INVALID, [{"Text": f"What is the price of item {i}?"} for i in range(16)])
for label, pages, expect in (("one", ["1"], "ok"), ("star", ["*"], "ok"), ("two", ["2"], "ok"), ("range", ["1-3"], "ok"),
                             ("range_star", ["1-*"], "ok"), ("zero", ["0"], INVALID), ("word", ["a"], INVALID),
                             ("backwards", ["3-1"], INVALID), ("star_and_one", ["*", "1"], INVALID),
                             ("twice", ["1", "1"], INVALID), ("empty", [], "ParamValidationError")):
    queries("pages_" + label, expect, [{**Q, "Pages": pages}])

ADAPTER = {"AdapterId": "000000000000", "Version": "1"}
case("adapters_unknown", "analyze_document", INVALID, Document=doc("one"), FeatureTypes=["QUERIES"],
     QueriesConfig={"Queries": [Q]}, AdaptersConfig={"Adapters": [ADAPTER]})
case("adapters_without_queries", "analyze_document", INVALID, Document=doc("one"), FeatureTypes=T,
     AdaptersConfig={"Adapters": [ADAPTER]})
case("adapters_short_id", "analyze_document", "ParamValidationError", Document=doc("one"), FeatureTypes=["QUERIES"],
     QueriesConfig={"Queries": [Q]}, AdaptersConfig={"Adapters": [{"AdapterId": "abc", "Version": "1"}]})

# -- jobs: what is refused at the start, and what fails later
START, GET = "start_document_text_detection", "get_document_text_detection"
for n, expect in {"one": "ok", "two": "ok", "blank": "ok", "docx": UNSUPPORTED, "garbage": UNSUPPORTED, "empty": UNSUPPORTED,
                  "pdf_header_only": "ok", "pdf_cut": "ok", "pdf_locked": "ok", "pdf_owner_locked": "ok",
                  "pdf_10mb_plus": "ok", "pdf_41in": "ok", "pdf_126in": "ok", "png": "ok", "tiff_two": "ok",
                  "gif": UNSUPPORTED, "png_tiny": "ok", "png_10001": "ok", "png_cut": "ok"}.items():
    case(f"job_{n}", START, expect, DocumentLocation=s3(n), pages=2 if n in ("two", "tiff_two") else 1)
    if n != "empty":             # docx, garbage and gif were expected to be refused at the start; they are not
        case(f"job_{n}_result", GET, "ok", JobId="${job:job_%s}" % n, wait=True)
case("job_s3_no_such_key", START, S3BAD, DocumentLocation={"S3Object": {"Bucket": "${bucket}", "Name": "none"}})
case("job_s3_no_bucket", START, INVALID, DocumentLocation={"S3Object": {"Name": "x"}})
case("job_s3_empty", START, INVALID, DocumentLocation={"S3Object": {}})
case("job_location_empty", START, INVALID, DocumentLocation={})


def start(name, expect, n="one", **more):
    case("start_" + name, START, expect, DocumentLocation=s3(n), **more)


start("tag_64", "ok", JobTag="t" * 64)
start("tag_65", INVALID, JobTag="t" * 65)
start("tag_bad", INVALID, JobTag="a b")
start("token_64", "ok", ClientRequestToken="${run}" + "t" * 54)
start("token_65", INVALID, ClientRequestToken="t" * 65)
start("token_bad", INVALID, ClientRequestToken="a.b")
start("token", "ok", ClientRequestToken="tok-${run}")
start("token_again", "ok", ClientRequestToken="tok-${run}", after=["start_token"])
start("token_other_tag", "IdempotentParameterMismatchException", ClientRequestToken="tok-${run}", JobTag="x", after=["start_token"])
case("start_token_other_operation", "start_document_analysis", "ok", DocumentLocation=s3("one"), FeatureTypes=["LAYOUT"],
     ClientRequestToken="tok-${run}", after=["start_token"])
start("kms_without_output", INVALID, KMSKeyId="alias/none")
start("kms_bad_pattern", INVALID, KMSKeyId="!", OutputConfig={"S3Bucket": "${bucket}"})
start("kms_unknown", "InvalidKMSKeyException", KMSKeyId="alias/simtest-none", OutputConfig={"S3Bucket": "${bucket}", "S3Prefix": "kms"})
start("output_no_such_bucket", S3BAD, OutputConfig={"S3Bucket": "${bucket}-none"})
start("output_bad_bucket_name", INVALID, OutputConfig={"S3Bucket": "a b"})
start("output_bad_prefix", INVALID, OutputConfig={"S3Bucket": "${bucket}", "S3Prefix": "a//"})
start("output_slash_prefix", INVALID, OutputConfig={"S3Bucket": "${bucket}", "S3Prefix": "/a"})
start("output", "ok", OutputConfig={"S3Bucket": "${bucket}", "S3Prefix": "out/text"})
case("start_output_result", GET, "ok", JobId="${job:start_output}", wait=True)
start("output_no_prefix", "ok", OutputConfig={"S3Bucket": "${bucket}"})
case("start_output_no_prefix_result", GET, "ok", JobId="${job:start_output_no_prefix}", wait=True)
case("start_output_long", "start_document_analysis", "ok", DocumentLocation=s3("two"), FeatureTypes=["LAYOUT"], pages=2,
     OutputConfig={"S3Bucket": "${bucket}", "S3Prefix": "out/analysis/"})
case("start_output_long_result", "get_document_analysis", "ok", JobId="${job:start_output_long}", wait=True)
start("channel_unknown", INVALID, NotificationChannel={"SNSTopicArn": "arn:aws:sns:us-east-1:${account}:simtest-none",
                                                       "RoleArn": "arn:aws:iam::${account}:role/simtest-none"})
start("channel_bad_arn", INVALID, NotificationChannel={"SNSTopicArn": "arn:aws:sns:us-east-1:nope:simtest-topic",
                                                       "RoleArn": "arn:aws:iam::${account}:role/simtest-none"})

# -- reading a job
RESULT = {"after": ["job_one_result"]}
case("get_bad_pattern", GET, INVALID, JobId="a b")
case("get_unknown", GET, "InvalidJobIdException", JobId="0" * 64)
case("get_short_unknown", GET, "InvalidJobIdException", JobId="abc")
case("get_65", GET, INVALID, JobId="0" * 65)
case("get_other_operation", "get_document_analysis", "InvalidJobIdException", JobId="${job:job_one}", **RESULT)
case("get_first", GET, "ok", JobId="${job:job_one}", MaxResults=3, **RESULT)
case("get_second", GET, "ok", JobId="${job:job_one}", MaxResults=3, NextToken="${next:get_first}")
case("get_second_again", GET, "ok", JobId="${job:job_one}", MaxResults=3, NextToken="${next:get_first}")
case("get_second_other_size", GET, "ok", JobId="${job:job_one}", MaxResults=5, NextToken="${next:get_first}")
case("get_over_1000", GET, "ok", JobId="${job:job_one}", MaxResults=5000, **RESULT)
case("get_bad_token", GET, INVALID, JobId="${job:job_one}", NextToken="bogus", **RESULT)
case("get_token_other_job", GET, INVALID, JobId="${job:job_two}", NextToken="${next:get_first}", after=["job_two_result"])

# -- added after the first recording, for what it left open
case("document_both_differ", "detect_document_text", "ok", Document={**doc("one"), **s3("two")})
case("document_both_missing_key", "detect_document_text", "ok",
     Document={**doc("one"), "S3Object": {"Bucket": "${bucket}", "Name": "none"}})
case("human_loop_unknown_s3", "analyze_document", INVALID, Document=s3("one"), FeatureTypes=T, HumanLoopConfig={
    "HumanLoopName": "loop-1", "FlowDefinitionArn": "arn:aws:sagemaker:us-east-1:${account}:flow-definition/none"})
case("human_loop_bad_name", "analyze_document", INVALID, Document=s3("one"), FeatureTypes=T, HumanLoopConfig={
    "HumanLoopName": "Loop_1", "FlowDefinitionArn": "arn:aws:sagemaker:us-east-1:${account}:flow-definition/none"})
case("queries_and_bad_document", "analyze_document", UNSUPPORTED, Document=doc("garbage"), FeatureTypes=["QUERIES"],
     QueriesConfig={"Queries": [Q, Q]})
case("features_queries_and_empty", "analyze_document", INVALID, Document={}, FeatureTypes=["QUERIES"])
start("token_other_document", "IdempotentParameterMismatchException", "two", ClientRequestToken="tok-${run}", after=["start_token"])
start("bad_document_and_output", S3BAD, "garbage", OutputConfig={"S3Bucket": "${bucket}-none"})
start("missing_document_and_output", S3BAD, "one", OutputConfig={"S3Bucket": "${bucket}-none"}, KMSKeyId="alias/simtest-none")


def after_real(tx, s3, ctx, known, scrub):
    """The files OutputConfig wrote, with their size class and their top-level fields."""
    import json
    files = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=ctx["bucket"]):
        for obj in page.get("Contents", []):
            if obj["Key"].startswith("docs/"):
                continue
            got = s3.get_object(Bucket=ctx["bucket"], Key=obj["Key"])
            body = got["Body"].read()
            try:
                top = list(json.loads(body))
            except ValueError:
                top = body[:60].decode("latin1")
            if isinstance(top, str):                   # .s3_access_check: 0 bytes, encrypted for Textract itself
                top = f"{len(body)} bytes"
            files[obj["Key"]] = {"type": got.get("ContentType"), "encryption": got.get("ServerSideEncryption"), "top": top}
            if obj["Key"].startswith("out/analysis/") and isinstance(top, list):
                from .run import RECORDED
                (RECORDED / "core").mkdir(parents=True, exist_ok=True)
                (RECORDED / "core/output_file.json").write_text(scrub(body.decode()))
    if files:
        known["_output_files"] = json.loads(scrub(json.dumps(files)))
