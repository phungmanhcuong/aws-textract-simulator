"""Textract Insights: blueprints, projects, jobs and the files a job writes.
`expect` was written before the first recording (2026-12-28), from the developer guide."""
import json

from . import cases_papers  # noqa: F401  (adds the papers to the documents)

INVALID, VALIDATION, NOTFOUND, CONFLICT = ("InvalidParameterException", "ValidationException", "ResourceNotFoundException",
                                           "ConflictException")
CASES: list = []


def case(name, op, expect, after=None, wait=False, pages=1, **params):
    CASES.append({"name": name, "op": op, "expect": expect, "params": params, "keep": "full", "pages": pages,
                  **({"after": after} if after else {}), **({"wait": True} if wait else {})})


def field(text, kind="string", how="explicit"):
    return {"type": kind, "inferenceType": how, "description": text}


INVOICE = {"class": "Invoice", "description": "A commercial invoice", "$defs": {"LineItem": {"properties": {
    "Description": field("Description of the item or service"), "Quantity": field("Quantity ordered", "number"),
    "Amount": field("Line total for this item", "number")}}},
    "properties": {"InvoiceNumber": field("Unique invoice identifier"), "InvoiceDate": field("Date the invoice was issued"),
                   "TotalDue": field("Total amount due including tax", "number"), "Paid": field("Whether the invoice is paid", "boolean", "inferred"),
                   "Fax": field("Fax number of the vendor"), "LineItems": {"type": "array", "items": {"$ref": "#/$defs/LineItem"}}}}
SMALL = {"class": "Note", "description": "A delivery note", "properties": {"OrderNumber": field("The order number")}}
B, P = "${out:bp.BlueprintArn}", "${out:project.ProjectArn}"
PUBLIC = "arn:aws:textract:us-east-1:aws:blueprint/public-invoice"


def blueprint(name, expect, schema, bp_name=None, after=None, **more):
    case(name, "create_blueprint", expect, after, BlueprintName=bp_name or "simtest-${run}-" + name.replace("_", "-"),
         Schema=schema if isinstance(schema, str) else json.dumps(schema), **more)


def changed(**root):
    return {**SMALL, **root}


def prop(**props):
    return changed(properties=props)


blueprint("bp", "ok", INVOICE, Tags={"team": "tools"}, ClientRequestToken="b-${run}")
blueprint("bp_same_token", "ok", INVOICE, "simtest-${run}-bp", Tags={"team": "tools"}, ClientRequestToken="b-${run}", after=["bp"])
blueprint("bp_token_other", CONFLICT, SMALL, "simtest-${run}-zz", ClientRequestToken="b-${run}", after=["bp"])
blueprint("bp_same_name", CONFLICT, SMALL, "simtest-${run}-bp", after=["bp"])
blueprint("bp_small", "ok", SMALL)
blueprint("bp_bad_name", INVALID, SMALL, "a b")
blueprint("bp_not_json", VALIDATION, "{not json")
blueprint("bp_no_properties", VALIDATION, {"class": "X"})
blueprint("bp_empty_properties", VALIDATION, changed(properties={}))
blueprint("bp_unknown_key", VALIDATION, changed(extra=1))
blueprint("bp_bad_type", VALIDATION, prop(A=field("x", "date")))
blueprint("bp_bad_inference", VALIDATION, prop(A=field("x", how="guess")))
blueprint("bp_inline_object", VALIDATION, prop(A={"type": "array", "items": {"type": "object"}}))
blueprint("bp_unknown_ref", VALIDATION, prop(A={"type": "array", "items": {"$ref": "#/$defs/None"}}))
blueprint("bp_slash_name", VALIDATION, prop(**{"A/B": field("x")}))
blueprint("bp_long_field_name", VALIDATION, prop(**{"A" * 61: field("x")}))
blueprint("bp_long_description", VALIDATION, prop(A=field("x" * 601)))
blueprint("bp_long_class", VALIDATION, changed(**{"class": "x" * 61}))
blueprint("bp_101_fields", VALIDATION, prop(**{f"F{i}": field("x") for i in range(101)}))
case("bp_get", "get_blueprint", "ok", BlueprintArn=B)
case("bp_get_unknown", "get_blueprint", NOTFOUND, BlueprintArn="arn:aws:textract:us-east-1:${account}:blueprint/abcdefabcdef")
case("bp_get_public", "get_blueprint", "ok", BlueprintArn=PUBLIC)
case("bp_get_unknown_version", "get_blueprint", NOTFOUND, BlueprintArn=B, BlueprintVersion="9")
case("bp_update", "update_blueprint", "ok", ["bp_get", "bp_same_token", "bp_token_other"], BlueprintArn=B,
     Schema=json.dumps({**INVOICE, "description": "An invoice, second text"}))
case("bp_update_bad", "update_blueprint", VALIDATION, ["bp_update"], BlueprintArn=B, Schema="{}")
case("bp_update_public", "update_blueprint", "AccessDeniedException", BlueprintArn=PUBLIC, Schema=json.dumps(SMALL))
case("bp_version", "create_blueprint_version", "ok", ["bp_update_bad"], BlueprintArn=B)
case("bp_version_again", "create_blueprint_version", "ok", ["bp_version"], BlueprintArn=B)
case("bp_get_version", "get_blueprint", "ok", ["bp_version"], BlueprintArn=B, BlueprintVersion="1")
case("bp_list", "list_blueprints", "ok", ["bp_version_again", "bp_small"])
case("bp_list_versions", "list_blueprints", "ok", ["bp_version_again"], BlueprintArn=B)
case("bp_list_public", "list_blueprints", "ok", ResourceOwner="SERVICE")
case("bp_list_one", "list_blueprints", "ok", ["bp_version_again", "bp_small"], MaxResults=1)
case("bp_list_two", "list_blueprints", "ok", MaxResults=1, NextToken="${next:bp_list_one}")
case("bp_list_bad_token", "list_blueprints", INVALID, NextToken="bogus")
case("bp_tags", "list_tags_for_resource", "ok", ["bp"], ResourceARN=B)

ALL = {"BoundingBox": {"State": "ENABLED"}, "Granularity": {"Types": ["DOCUMENT", "PAGE", "ELEMENT", "LINE", "WORD"]},
       "OutputFormat": {"TextFormat": {"Types": ["PLAIN_TEXT", "MARKDOWN", "HTML", "CSV"]}, "AdditionalFileFormat": {"State": "ENABLED"}}}
FEW = {"BoundingBox": {"State": "DISABLED"}, "Granularity": {"Types": ["PAGE"]},
       "OutputFormat": {"TextFormat": {"Types": ["MARKDOWN"]}, "AdditionalFileFormat": {"State": "DISABLED"}}}


def project(name, expect, extraction=FEW, after=None, p_name=None, **more):
    case(name, "create_project", expect, after, ProjectName=p_name or "simtest-${run}-" + name.replace("_", "-"),
         ExtractionConfiguration=extraction, **more)


project("project", "ok", ALL, ProjectDescription="first", Tags={"team": "tools"}, ClientRequestToken="p-${run}")
project("project_same_token", "ok", ALL, ["project"], "simtest-${run}-project", ProjectDescription="first", Tags={"team": "tools"},
        ClientRequestToken="p-${run}")
project("project_same_name", CONFLICT, FEW, ["project"], "simtest-${run}-project")
project("project_bad_name", INVALID, p_name="a b")
project("project_twice_type", VALIDATION, {**FEW, "Granularity": {"Types": ["PAGE", "PAGE"]}})
project("project_unknown_bp", NOTFOUND, CustomConfiguration={"Blueprints": [{"BlueprintArn": "arn:aws:textract:us-east-1:${account}:blueprint/abcdefabcdef"}]})
project("project_full", "ok", FEW, ["bp_version_again"], CustomConfiguration={"Blueprints": [{"BlueprintArn": B, "BlueprintVersion": "1"}]},
        GenerativeConfiguration={"Summarization": {"State": "ENABLED"}},
        SensitiveDataConfiguration={"DetectionMode": "DETECTION_AND_REDACTION", "PiiEntitiesConfiguration": {
            "PiiEntityTypes": ["ALL"], "RedactionMaskMode": "ENTITY_TYPE"}})
project("project_split", "ok", FEW, ["bp_small"], SplitterConfiguration={"State": "ENABLED"},
        CustomConfiguration={"Blueprints": [{"BlueprintArn": "${out:bp_small.BlueprintArn}"}]})
project("project_split_alone", VALIDATION, SplitterConfiguration={"State": "ENABLED"})
case("project_get", "get_project", "ok", ProjectArn=P)
case("project_get_full", "get_project", "ok", ProjectArn="${out:project_full.ProjectArn}")
case("project_get_unknown", "get_project", NOTFOUND, ProjectArn="arn:aws:textract:us-east-1:${account}:project/abcdefabcdef")
case("project_list", "list_projects", "ok", ["project", "project_full", "project_split"])
case("project_list_filter", "list_projects", "ok", ["project_full"], BlueprintFilter={"BlueprintArn": B})
case("bp_delete_used", "delete_blueprint", CONFLICT, ["project_full"], BlueprintArn=B)
case("project_tags", "list_tags_for_resource", "ok", ["project"], ResourceARN=P)

GO, SEE = "start_document_insights", "get_document_insights"
OUT = {"S3Uri": "s3://${bucket}/insights"}


def job(name, n, expect="ok", pages=1, after=None, **more):
    params = {"InputConfiguration": {"S3Uri": "s3://${bucket}/${s3:%s}" % n}, "OutputConfiguration": OUT, **more}
    case(name, GO, expect, after, pages=pages, **params)
    if expect == "ok":
        case(name + "_result", SEE, "ok", None, True, JobArn="${out:%s.JobArn}" % name)


job("job_text", "invoice", ProjectArn=P)
job("job_full", "invoice", ProjectArn="${out:project_full.ProjectArn}")
job("job_split", "two", pages=2, ProjectArn="${out:project_split.ProjectArn}")
job("job_public", "invoice", Blueprints=[{"BlueprintArn": PUBLIC}])
job("job_no_match", "blank", Blueprints=[{"BlueprintArn": PUBLIC}])
for paper, public in (("licence_oregon", "us-driver-license"), ("passport", "us-passport"), ("receipt_diner", "receipt")):
    job(f"job_{paper}", f"paper_{paper}", Blueprints=[{"BlueprintArn": f"arn:aws:textract:us-east-1:aws:blueprint/public-{public}"}])
job("job_garbage", "garbage", ProjectArn=P)
job("job_locked", "pdf_locked", ProjectArn=P)
job("job_docx", "invoice_docx", ProjectArn=P)
job("job_neither", "one", VALIDATION)
job("job_both", "one", VALIDATION, ProjectArn=P, Blueprints=[{"BlueprintArn": PUBLIC}])
job("job_unknown_project", "one", NOTFOUND, ProjectArn="arn:aws:textract:us-east-1:${account}:project/abcdefabcdef")
case("job_missing_input", GO, VALIDATION, InputConfiguration={"S3Uri": "s3://${bucket}/none.pdf"}, OutputConfiguration=OUT, ProjectArn=P)
case("job_no_output_bucket", GO, VALIDATION, InputConfiguration={"S3Uri": "s3://${bucket}/${s3:one}"},
     OutputConfiguration={"S3Uri": "s3://${bucket}-none/x"}, ProjectArn=P)
case("job_bad_uri", GO, INVALID, InputConfiguration={"S3Uri": "http://x"}, OutputConfiguration=OUT, ProjectArn=P)
case("job_unknown_id", SEE, "InvalidJobIdException", JobArn="arn:aws:textract:us-east-1:${account}:job/abcdefabcdef")

DONE = [c["name"] for c in CASES if c["name"].startswith(("job_", "project_", "bp_"))]
case("project_update", "update_project", "ok", DONE, ProjectArn=P, ProjectDescription="second", ExtractionConfiguration=FEW)
case("project_update_nothing", "update_project", VALIDATION, ["project_update"], ProjectArn=P)
case("project_get_updated", "get_project", "ok", ["project_update"], ProjectArn=P)
case("project_delete", "delete_project", "ok", ["project_get_updated", "project_update_nothing"], ProjectArn=P)
case("project_delete_again", "delete_project", NOTFOUND, ["project_delete"], ProjectArn=P)
case("project_delete_full", "delete_project", "ok", ["project_delete"], ProjectArn="${out:project_full.ProjectArn}")
case("bp_delete_with_versions", "delete_blueprint", CONFLICT, ["project_delete_full"], BlueprintArn=B)
case("bp_delete_version", "delete_blueprint", "ok", ["bp_delete_with_versions"], BlueprintArn=B, BlueprintVersion="1")
case("bp_delete_version_2", "delete_blueprint", "ok", ["bp_delete_version"], BlueprintArn=B, BlueprintVersion="2")
case("bp_delete", "delete_blueprint", "ok", ["bp_delete_version_2"], BlueprintArn=B)
case("bp_delete_again", "delete_blueprint", NOTFOUND, ["bp_delete"], BlueprintArn=B)


def after_real(tx, s3, ctx, known, scrub):
    """Every file the jobs wrote, in full (pictures: only their size), and the schemas of the public blueprints."""
    from .run import RECORDED
    files, folder = {}, RECORDED / "insights/files"
    names = {ctx.get(f"out:{c['name']}.JobArn", "").rsplit("/", 1)[-1]: c["name"] for c in CASES if c["op"] == GO}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=ctx["bucket"], Prefix="insights/"):
        for obj in page.get("Contents", []):
            got = s3.get_object(Bucket=ctx["bucket"], Key=obj["Key"])
            body, parts = got["Body"].read(), obj["Key"].split("/")
            name = "/".join([names.get(parts[1], parts[1])] + parts[2:])
            files[name] = {"type": got.get("ContentType"), "size": len(body)}
            if not name.endswith((".jpg", ".png")) and body:
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_text(scrub(body.decode()))
    if files:
        known["_output_files"] = files
    public = {}
    for b in tx.list_blueprints(ResourceOwner="SERVICE")["Blueprints"]:
        got = tx.get_blueprint(BlueprintArn=b["BlueprintArn"])
        public[b["BlueprintArn"].rsplit("/", 1)[-1]] = {"name": got["BlueprintName"], "schema": json.loads(got["Schema"])}
    (RECORDED / "insights/public_blueprints.json").write_text(json.dumps(public, indent=1))


def cleanup_real(tx, ctx):
    """Delete every project and blueprint this run made, whatever happened."""
    for p in tx.list_projects().get("Projects", []):
        if (p.get("ProjectName") or "").startswith("simtest-" + ctx["run"]):
            tx.delete_project(ProjectArn=p["ProjectArn"])
    for b in tx.list_blueprints().get("Blueprints", []):
        if (b.get("BlueprintName") or "").startswith("simtest-" + ctx["run"]):
            for v in tx.list_blueprints(BlueprintArn=b["BlueprintArn"]).get("Blueprints", []):
                if v.get("BlueprintVersion"):
                    tx.delete_blueprint(BlueprintArn=b["BlueprintArn"], BlueprintVersion=v["BlueprintVersion"])
            tx.delete_blueprint(BlueprintArn=b["BlueprintArn"])
    print("left:", [p.get("ProjectName") for p in tx.list_projects().get("Projects", [])],
          [b.get("BlueprintName") for b in tx.list_blueprints().get("Blueprints", [])])
