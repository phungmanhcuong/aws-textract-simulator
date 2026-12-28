"""Textract Insights: blueprints, projects and document insights jobs. Every answer, message and file has the form of a
recorded one (tests/fixtures/api/recorded/insights*). What AWS's language models write is not imitated: values are looked up
on the page, a summary is made of the page's first sentences and says that it is simulated, and figures get no caption."""
from __future__ import annotations

import datetime
import functools
import io
import json
import uuid
from pathlib import Path

from ..core import blueprint, pii, render
from ..core.queries import by_page
from .errors import TextractError
from .files import look

NO_BLUEPRINT = ("ResourceNotFoundException", "The requested blueprint was not found.")
NO_PROJECT = ("ResourceNotFoundException", "The requested project was not found.")
NO_REFERENCED = ("ResourceNotFoundException", "One or more referenced blueprints were not found.")
SAME_BLUEPRINT = ("ConflictException", "A blueprint with the same name already exists.")
SAME_PROJECT = ("ConflictException", "A project with the same name already exists.")
TOKEN_USED = ("ValidationException", "The same ClientRequestToken was used with different request parameters.")
HAS_VERSIONS = ("ValidationException", "The blueprint cannot be deleted because one or more versions still exist.")
IN_USE = ("ValidationException", "The blueprint cannot be deleted because it is referenced by a project.")
TWICE = "The provided project configuration is not valid. {} Types cannot contain duplicate values."
ONE_OF = ("ValidationException", "Either ProjectArn or Blueprints must be provided.")
NOT_BOTH = ("ValidationException", "Only one of ProjectArn or Blueprints can be provided, not both.")
NO_ACCESS = ("AccessDeniedException", "Access Denied. Check S3 URIs and read/write permissions.")
NO_WRITE = ("ValidationException", "Unable to write file to given S3 location. Check bucket name, prefix, region and write permissions.")
BAD_FORMAT = ("ValidationException", "The format of the input document isn't supported.")
NO_JOB = ("InvalidJobIdException", "The requested job was not found.")
DEFAULT = {"BoundingBox": {"State": "DISABLED"}, "Granularity": {"Types": ["PAGE"]},
           "OutputFormat": {"AdditionalFileFormat": {"State": "DISABLED"}, "TextFormat": {"Types": ["MARKDOWN"]}}}
PROJECT = ("ExtractionConfiguration", "GenerativeConfiguration", "CustomConfiguration", "SplitterConfiguration", "SensitiveDataConfiguration",
           "EncryptionConfiguration")
FORMS = {"PLAIN_TEXT": "text", "MARKDOWN": "markdown", "HTML": "html"}


@functools.lru_cache(maxsize=1)
def public() -> dict:
    """The blueprints AWS offers: names, fields and types (not their descriptions)."""
    return json.loads((Path(__file__).parents[1] / "data/blueprints.json").read_text())


class Insights:
    """Mixin of Simulator."""

    # -- blueprints
    def _blueprint(self, p: dict, wrong=NO_BLUEPRINT) -> dict:
        arn, version = p["BlueprintArn"], p.get("BlueprintVersion")
        if ":aws:blueprint/" in arn:
            known = public().get(arn.rsplit("/", 1)[-1])
            if known is None or version:
                raise TextractError(*wrong)
            return {"BlueprintArn": arn, "BlueprintName": known["name"], "public": known}
        b = self.blueprints.get(arn)
        if b is None or version and version not in b["versions"]:
            raise TextractError(*wrong)
        return {**b, **b["versions"][version], "BlueprintVersion": version} if version else b

    def _own_blueprint(self, p: dict, operation: str) -> dict:
        if ":aws:blueprint/" in p["BlueprintArn"]:
            raise TextractError("AccessDeniedException", f"User: 123456789012 is not authorized to perform: textract:{operation} on "
                                                         f"service-owned resource: {p['BlueprintArn']}")
        self._blueprint({"BlueprintArn": p["BlueprintArn"]})
        return self.blueprints[p["BlueprintArn"]]

    @staticmethod
    def _schema(text: str) -> str:
        if wrong := blueprint.problem(text):
            raise TextractError("ValidationException", wrong)
        return text

    def _op_CreateBlueprint(self, p):
        self._schema(p["Schema"])

        def make() -> dict:
            if any(b["BlueprintName"] == p["BlueprintName"] for b in self.blueprints.values()):
                raise TextractError(*SAME_BLUEPRINT)
            arn = self._arn("blueprint", self._short_id(f"blueprint {p['BlueprintName']} {len(self._made)} {self.clock.now()}"))
            tags: dict = {}
            self._add_tags(tags, p.get("Tags") or {})
            now = self.clock.date()
            key = p.get("EncryptionConfiguration") or {}
            self.blueprints[arn] = {"BlueprintArn": arn, "BlueprintName": p["BlueprintName"], "Schema": p["Schema"], "CreationTime": now,
                                    "LastModifiedTime": now, "KmsKeyId": key.get("KmsKeyId"), "KmsEncryptionContext": key.get("KmsEncryptionContext"),
                                    "versions": {}, "count": 0, "Tags": tags}
            return {"BlueprintArn": arn}
        return self._once("CreateBlueprint", p, TOKEN_USED, make)

    def _op_GetBlueprint(self, p):
        b = self._blueprint(p)
        if "public" in b:
            k = b["public"]
            kind = lambda t: {"type": "array", "items": kind(t[0])} if isinstance(t, list) else t if isinstance(t, dict) else {"$ref": f"#/$defs/{t[1:]}"} if t[:1] == "$" else {"type": t}
            props = lambda f: {n: kind(t) for n, t in f.items()}
            schema = {"class": k["class"], **({"$defs": {n: {"properties": props(f)} for n, f in k["types"].items()}} if "types" in k else {}),
                      "properties": props(k["fields"])}
            old = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
            return {"BlueprintArn": b["BlueprintArn"], "BlueprintName": k["name"], "Schema": json.dumps(schema), "CreationTime": old, "LastModifiedTime": old}
        return {k: b[k] for k in ("BlueprintArn", "BlueprintName", "BlueprintVersion", "Schema", "KmsKeyId", "KmsEncryptionContext", "CreationTime",
                                  "LastModifiedTime") if b.get(k) is not None}

    def _op_UpdateBlueprint(self, p):
        b = self._own_blueprint(p, "UpdateBlueprint")
        b["Schema"], b["LastModifiedTime"] = self._schema(p["Schema"]), self.clock.date()
        return {"BlueprintArn": b["BlueprintArn"]}

    def _op_CreateBlueprintVersion(self, p):
        b = self._own_blueprint(p, "CreateBlueprintVersion")

        def make() -> dict:
            if len(b["versions"]) >= 10:
                raise TextractError("LimitExceededException", "The number of versions of this blueprint has reached its limit.")
            b["count"] += 1
            b["versions"][str(b["count"])] = {"Schema": b["Schema"], "CreationTime": self.clock.date()}
            return {"BlueprintArn": b["BlueprintArn"], "BlueprintVersion": str(b["count"])}
        return self._once("CreateBlueprintVersion", p, TOKEN_USED, make)

    def _op_ListBlueprints(self, p):
        if p.get("ResourceOwner") == "SERVICE":
            old = datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc)
            some = [{"BlueprintArn": self._arn("blueprint", k, "aws"), "BlueprintName": v["name"], "CreationTime": old, "LastModifiedTime": old}
                    for k, v in sorted(public().items(), reverse=True)]
        elif p.get("BlueprintArn"):
            b = self._blueprint({"BlueprintArn": p["BlueprintArn"]})
            some = [{"BlueprintArn": b["BlueprintArn"], "BlueprintVersion": n, "CreationTime": v["CreationTime"]} for n, v in b.get("versions", {}).items()]
        elif p.get("ProjectFilter"):
            used = self._references(self._project(p["ProjectFilter"]["ProjectArn"]))
            some = [b for b in self.blueprints.values() if b["BlueprintArn"] in used]
        else:
            some = list(self.blueprints.values())
        return self._listed(some, "Blueprints", p, lambda b: {
            k: b[k] for k in ("BlueprintArn", "BlueprintName", "BlueprintVersion", "CreationTime", "LastModifiedTime") if k in b})

    def _op_DeleteBlueprint(self, p):
        b = self._own_blueprint(p, "DeleteBlueprint")
        if p.get("BlueprintVersion"):
            self._blueprint(p)
            del b["versions"][p["BlueprintVersion"]]
            return {}
        if b["versions"]:
            raise TextractError(*HAS_VERSIONS)
        if any(b["BlueprintArn"] in self._references(q) for q in self.projects.values()):
            raise TextractError(*IN_USE)
        del self.blueprints[b["BlueprintArn"]]
        return {}

    # -- projects
    def _project(self, arn: str) -> dict:
        if arn not in self.projects:
            raise TextractError(*NO_PROJECT)
        return self.projects[arn]

    @staticmethod
    def _references(project: dict) -> set:
        c = project.get("CustomConfiguration") or {}
        return {b["BlueprintArn"] for b in (c.get("Blueprints") or []) + (c.get("FallbackBlueprints") or [])}

    def _checked(self, p: dict) -> dict:
        e = p.get("ExtractionConfiguration") or {}
        for name, types in (("Granularity", (e.get("Granularity") or {}).get("Types")), ("TextFormat", ((e.get("OutputFormat") or {}).get("TextFormat") or {}).get("Types"))):
            if types and len(set(types)) < len(types):
                raise TextractError("ValidationException", TWICE.format(name))
        c = p.get("CustomConfiguration") or {}
        for b in (c.get("Blueprints") or []) + (c.get("FallbackBlueprints") or []):
            self._blueprint(b, NO_REFERENCED)
        return {k: p[k] for k in PROJECT if p.get(k) is not None}

    def _op_CreateProject(self, p):
        config = self._checked(p)

        def make() -> dict:
            if any(q["ProjectName"] == p["ProjectName"] for q in self.projects.values()):
                raise TextractError(*SAME_PROJECT)
            arn = self._arn("project", self._short_id(f"project {p['ProjectName']} {len(self._made)} {self.clock.now()}"))
            tags: dict = {}
            self._add_tags(tags, p.get("Tags") or {})
            now = self.clock.date()
            self.projects[arn] = {"ProjectArn": arn, "ProjectName": p["ProjectName"], "ProjectDescription": p.get("ProjectDescription"),
                                  "Status": "COMPLETED", **config, "CreationTime": now, "LastModifiedTime": now, "Tags": tags}
            return {"ProjectArn": arn, "Status": "COMPLETED"}
        return self._once("CreateProject", p, TOKEN_USED, make)

    def _op_GetProject(self, p):
        q = self._project(p["ProjectArn"])
        return {k: q[k] for k in ("ProjectArn", "ProjectName", "ProjectDescription", "Status", *PROJECT, "CreationTime", "LastModifiedTime")
                if q.get(k) is not None}

    def _op_UpdateProject(self, p):
        q = self._project(p["ProjectArn"])
        q.update(self._checked(p))
        if p.get("ProjectDescription") is not None:
            q["ProjectDescription"] = p["ProjectDescription"]
        q["LastModifiedTime"] = self.clock.date()
        return {"ProjectArn": q["ProjectArn"], "Status": "COMPLETED"}

    def _op_ListProjects(self, p):
        some = list(self.projects.values())
        if p.get("BlueprintFilter"):
            want = p["BlueprintFilter"]
            some = [q for q in some if any(b["BlueprintArn"] == want["BlueprintArn"] and b.get("BlueprintVersion") == want.get("BlueprintVersion")
                                           for b in (q.get("CustomConfiguration") or {}).get("Blueprints") or [])]
        return self._listed(some, "Projects", p, lambda q: {k: q[k] for k in ("ProjectArn", "ProjectName", "CreationTime")})

    def _op_DeleteProject(self, p):
        self._project(p["ProjectArn"])
        del self.projects[p["ProjectArn"]]
        return {}

    def _insights_tags(self, arn: str):
        for kind, things, wrong in (("blueprint", self.blueprints, NO_BLUEPRINT), ("project", self.projects, NO_PROJECT)):
            if f":{kind}/" in arn:
                if arn not in things:
                    raise TextractError(*wrong)
                return things[arn]["Tags"]
        return self.insights[arn]["tags"] if arn in self.insights else None

    # -- jobs
    def _op_StartDocumentInsights(self, p):
        inline = p.get("Blueprints")
        if not p.get("ProjectArn") and not inline:
            raise TextractError(*ONE_OF)
        if p.get("ProjectArn") and inline:
            raise TextractError(*NOT_BOTH)
        project = dict(self._project(p["ProjectArn"])) if p.get("ProjectArn") else {"CustomConfiguration": {"Blueprints": inline}}
        custom = project.get("CustomConfiguration") or {}
        candidates = [self._simple(b) for b in custom.get("Blueprints") or []]
        fallback = [self._simple(b) for b in custom.get("FallbackBlueprints") or []]
        bucket, _, key = p["InputConfiguration"]["S3Uri"][5:].partition("/")
        try:
            data = self._s3().get_object(Bucket=bucket, Key=key)["Body"].read()
        except Exception:  # noqa: BLE001  (missing or not allowed: one answer on Textract)
            raise TextractError(*NO_ACCESS) from None
        f = look(data)
        if not f.kind and (self.strict or not self._own_format(data)):
            raise TextractError(*BAD_FORMAT)
        ident = str(uuid.uuid4())
        where, _, prefix = p["OutputConfiguration"]["S3Uri"][5:].partition("/")
        key = p.get("EncryptionConfiguration") or project.get("EncryptionConfiguration") or {}
        job = {"id": ident, "polls": 0, "status": "SUCCEEDED", "error": None, "files": {}, "written": False, "tags": dict(p.get("Tags") or {}),
               "bucket": where, "folder": f"{prefix.strip('/') + '/' if prefix.strip('/') else ''}{ident}", "key": key.get("KmsKeyId")}
        self._save(job, "0/.s3_access_check", b"", "text/plain; charset=UTF-8")
        if f.problem:
            job.update(status="FAILED", error=("InvalidDocument", "Document format is invalid or not supported."))
        elif f.pages > 3000:
            job.update(status="FAILED", error=("PageLimitExceeded", "The number of pages in the input document is too high."))
        else:
            self._analyse(job, data, (bucket, p["InputConfiguration"]["S3Uri"][5:].partition("/")[2]), project, candidates, fallback, bool(inline))
        arn = self._arn("job", ident)
        self.insights[arn] = job
        if self.in_progress == 0:
            self._write_insights(job)
        return {"JobArn": arn}

    def _op_GetDocumentInsights(self, p):
        job = self.insights.get(p["JobArn"])
        if job is None:
            raise TextractError(*NO_JOB)
        job["polls"] += 1
        if job["polls"] <= self.in_progress:
            return {"Status": "IN_PROGRESS"}
        if job["error"]:
            return {"Status": "FAILED", "ErrorType": job["error"][0], "ErrorMessage": job["error"][1]}
        self._write_insights(job)
        return {"Status": "SUCCEEDED", "OutputConfiguration": {"S3Uri": f"s3://{job['bucket']}/{job['folder']}/job_metadata.json"}}

    def _simple(self, reference: dict) -> dict:
        b = self._blueprint(reference, NO_REFERENCED if "BlueprintVersion" in reference else NO_BLUEPRINT)
        out = dict(b["public"]) if "public" in b else blueprint.simple(json.loads(b["Schema"]))
        out.setdefault("types", {})
        matched = {"arn": b["BlueprintArn"], **({"version": reference["BlueprintVersion"]} if reference.get("BlueprintVersion") else {}),
                   "name": b["BlueprintName"], "confidence": 1}
        return {**out, "matched": matched}

    def _save(self, job: dict, name: str, body: bytes, kind: str = "binary/octet-stream"):
        how = {"ServerSideEncryption": "aws:kms", "SSEKMSKeyId": job["key"]} if job["key"] else {}
        try:
            self._s3().put_object(Bucket=job["bucket"], Key=f"{job['folder']}/{name}", Body=body, ContentType=kind, **how)
        except Exception:  # noqa: BLE001  (no such bucket, not allowed, no such key)
            raise TextractError(*NO_WRITE) from None

    def _write_insights(self, job: dict):
        if not job["written"] and not job["error"]:
            job["written"] = True
            for name, body in job["files"].items():
                self._save(job, name, body)

    def _analyse(self, job: dict, data: bytes, source: tuple, project: dict, candidates: list, fallback: list, inline: bool):
        pages = by_page(self._simulate(data, ("TABLES", "FORMS", "LAYOUT"), "async")["Blocks"])
        on = lambda *path: functools.reduce(lambda d, k: (d or {}).get(k), path, project) == "ENABLED"
        if candidates and not on("SplitterConfiguration", "State") and len(pages) > 20 or on("GenerativeConfiguration", "FigureCaption", "State") and len(pages) > 1500:
            job.update(status="FAILED", error=("DocumentTooLargeException", "The input document size is too large to process."))
            return
        parts = _split(pages) if candidates and on("SplitterConfiguration", "State") else [list(range(len(pages)))]
        base, segments = f"s3://{job['bucket']}/{job['folder']}", []
        hide = project.get("SensitiveDataConfiguration") or {}
        look_for = (hide.get("PiiEntitiesConfiguration") or {}).get("PiiEntityTypes") or ["ALL"] if hide.get("DetectionMode", "DISABLED") != "DISABLED" else None
        mask = (hide.get("PiiEntitiesConfiguration") or {}).get("RedactionMaskMode", "ENTITY_TYPE")
        for n, part in enumerate(parts):
            segment: dict = {}
            if not inline:
                result = self._extraction(job, f"0/extraction/{n}", data, source, project, [pages[i] for i in part], part, n, base)
                if look_for:
                    everything = {**project, "ExtractionConfiguration": {"BoundingBox": {"State": "ENABLED"}, "Granularity": {"Types": ["PAGE", "ELEMENT"]},
                                  "OutputFormat": {"AdditionalFileFormat": {"State": "DISABLED"}, "TextFormat": {"Types": ["PLAIN_TEXT", "MARKDOWN", "HTML", "CSV"]}}}}
                    whole = self._extraction({**job, "files": {}}, f"0/extraction/{n}", data, source, everything, [pages[i] for i in part], part, n, base)
                    whole["document"]["statistics"] = result["document"]["statistics"]
                    clean = _sensitive(whole, look_for, mask)       # the redacted copy has every form, whatever the project asks for
                    _sensitive(result, look_for, mask)
                job["files"][f"0/extraction/{n}/result.json"] = _json(result)
                segment["extraction_path"] = f"{base}/0/extraction/{n}/result.json"
                if look_for and hide["DetectionMode"] == "DETECTION_AND_REDACTION":
                    job["files"][f"0/extraction/{n}/redacted/result.json"] = _json(clean)
                    segment["redacted_extraction_path"] = f"{base}/0/extraction/{n}/redacted/result.json"
            if candidates:
                blocks = [b for i in part for b in pages[i]]
                best = max(candidates, key=lambda c: blueprint.fit(c, blocks))
                state = "MATCH"
                if len(candidates) > 1 and blueprint.fit(best, blocks) < 0.35:
                    best, state = (fallback[0], "FALLBACK") if fallback else (None, "NO_MATCH")
                if best is not None:
                    values, info = blueprint.Extract(best, [pages[i] for i in part], part[0], self._number(), {**self.answers, **self.fields}).result()
                    custom = {"matched_blueprint": best["matched"], "document_class": {"type": best["class"]}, "split_document": {"page_indices": part},
                              "inference_result": values, "explainability_info": info}
                    if look_for:
                        custom["blueprint_sensitive_data_detection"] = blueprint.sensitive(info[0], look_for)
                    job["files"][f"0/custom/{n}/result.json"] = _json(custom)
                    segment["custom_path"] = f"{base}/0/custom/{n}/result.json"
                segment["custom_status"] = state
                if best is not None and look_for and hide["DetectionMode"] == "DETECTION_AND_REDACTION":
                    job["files"][f"0/custom/{n}/redacted/result.json"] = _json({**custom, "inference_result": _masked(values, look_for, mask),
                                                                                "explainability_info": _masked(info, look_for, mask),
                                                                                "blueprint_sensitive_data_detection": blueprint.sensitive(_masked(info[0], look_for, mask), look_for)})
                    segment["redacted_custom_path"] = f"{base}/0/custom/{n}/redacted/result.json"
            segments.append(segment)
        job["files"]["job_metadata.json"] = _json({"job_id": job["id"], "job_status": "PROCESSED", "output_metadata": [{
            "asset_id": 0, "asset_input_path": {"s3_bucket": source[0], "s3_key": source[1]}, "segment_metadata": segments}]})

    def _extraction(self, job, folder, data, source, project, pages, part, n, base) -> dict:
        e = project.get("ExtractionConfiguration") or DEFAULT
        want, forms = e["Granularity"].get("Types") or [], e["OutputFormat"]["TextFormat"].get("Types") or []
        boxes, files = e["BoundingBox"]["State"] == "ENABLED", e["OutputFormat"]["AdditionalFileFormat"]["State"] == "ENABLED"
        fine = any(t in want for t in ("ELEMENT", "LINE", "WORD", "DOCUMENT"))
        place = lambda b, page: {"page_index": page, "bounding_box": {k.lower(): b[k] for k in ("Left", "Top", "Width", "Height")}}
        parts = [render.elements(blocks, f"{job['id']}:{i}") for i, blocks in zip(part, pages)]
        shown = lambda es, form: render.join(es, form)
        rep = lambda es, end="": {FORMS[f]: shown(es, FORMS[f]) + end for f in ("PLAIN_TEXT", "MARKDOWN", "HTML") if f in forms}
        count = lambda blocks, es: {"element_count": len(es), "table_count": sum(x.kind == "TABLE" for x in es), "figure_count": sum(x.kind == "FIGURE" for x in es),
                                    "word_count": sum(b["BlockType"] == "WORD" for b in blocks), "line_count": sum(b["BlockType"] == "LINE" for b in blocks),
                                    "hyperlink_count": 0} if fine else {}
        everything, all_blocks = [x for es in parts for x in es], [b for blocks in pages for b in blocks]
        document: dict = {}
        if "DOCUMENT" in want:
            document["representation"] = rep(everything, " ")
            if "html" in document["representation"]:
                document["representation"]["html"] = f"<html>\n<body>\n{shown(everything, 'html')}\n</body>\n</html>"
        if (project.get("GenerativeConfiguration") or {}).get("Summarization", {}).get("State") == "ENABLED":
            first = " ".join(x.text for x in everything if x.role == "PARAGRAPH")[:300]
            title = next((x.text for x in everything if x.role in ("TITLE", "SECTION_HEADER", "HEADER")), "document")
            document["description"] = self.answers.get("description") or f"[simulated] This is a document titled {title}"
            document["summary"] = self.answers.get("summary") or f"[simulated] {title}. {first}"
        document["statistics"] = count(all_blocks, everything)
        out = {"metadata": {"asset_id": "0", "logical_subdocument_id": str(n), "semantic_modality": "DOCUMENT", "s3_bucket": source[0], "s3_key": source[1],
                            "number_of_pages": len(part), "start_page_index": part[0], "end_page_index": part[-1], "file_type": (look(data).kind or "pdf").upper()},
               "document": document}
        if "PAGE" in want:
            out["pages"] = []
            for page, blocks, es in zip(part, pages, parts):
                w, h = 2311, 2991
                assets = {"rectified_image_width_pixels": w, "rectified_image_height_pixels": h, "corners": [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]}
                if files:
                    name = f"{folder}/assets/rectified_image_{page}.jpg"
                    picture = _picture(data, page)
                    if picture:
                        job["files"][name] = picture
                    assets = {"rectified_image": f"{base}/{name}", **assets}
                out["pages"].append({"id": str(uuid.uuid5(uuid.NAMESPACE_OID, f"{job['id']}:{page}")), "page_index": page, "representation": rep(es),
                                     "statistics": count(blocks, es), "asset_metadata": assets})
        if "ELEMENT" in want:
            out["elements"] = []
            for page, es in zip(part, parts):
                for x in es:
                    item = {"type": x.kind, "id": x.id, "reading_order": len(out["elements"]), "page_indices": [page], "representation": rep([x])}
                    if x.kind == "TABLE":
                        if "CSV" in forms:
                            item["representation"]["csv"] = x.csv
                            name = f"{folder}/assets/{uuid.uuid5(uuid.NAMESPACE_OID, x.id)}.csv"
                            job["files"][name] = x.csv.encode()
                            item["csv_s3_uri"] = f"{base}/{name}"
                        item.update(title=x.title, footers=x.footers, headers=x.headers)
                    elif x.kind == "TEXT":
                        item["sub_type"] = x.role
                    if boxes:
                        item["locations"] = [place(x.box, page)]
                    out["elements"].append(item)
        ident = lambda b: str(uuid.uuid5(uuid.NAMESPACE_OID, b["Id"]))
        for kind, name in (("LINE", "text_lines"), ("WORD", "text_words")):
            if kind not in want:
                continue
            out[name] = []
            for page, blocks in zip(part, pages):
                owner = {i: b for b in blocks if b["BlockType"] == "LINE" for r in b.get("Relationships") or [] for i in r["Ids"]}
                for b in (x for x in blocks if x["BlockType"] == kind):
                    item = {"id": ident(b), "text": b["Text"], "confidence": b["Confidence"] / 100.0}
                    if kind == "WORD" and b["Id"] in owner:
                        item["line_id"] = ident(owner[b["Id"]])
                    item.update(reading_order=len(out[name]), page_index=page)
                    if boxes:
                        item["locations"] = [place(b["Geometry"]["BoundingBox"], page)]
                    out[name].append(item)
        if files:
            for form, end in (("PLAIN_TEXT", "txt"), ("MARKDOWN", "md"), ("HTML", "html")):
                if form in forms:
                    job["files"][f"{folder}/result.{end}"] = (document.get("representation") or rep(everything, " "))[FORMS[form]].encode()
        return out


def _json(value) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode()


def _split(pages: list) -> list:
    """The documents of a packet: a page begins a new one unless it says that it goes on ("Page 2 of 3")."""
    import re
    out: list = []
    for i, blocks in enumerate(pages):
        text = " ".join(b["Text"] for b in blocks if b["BlockType"] == "LINE").lower()
        m = re.search(r"\bpage (\d+)\b", text)
        if out and m and int(m[1]) > 1:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def _sensitive(result: dict, kinds: list, mask: str) -> dict:
    """Adds sensitive_data_detection to a result and returns its redacted copy."""
    clean = json.loads(json.dumps(result))
    here: dict = {"pages": [], "document": {}}
    there: dict = {"pages": [], "document": {}}
    n = 0

    def spans(text: str, found: list, owner: str) -> list:
        nonlocal n
        out = []
        for a, b, kind in found:
            out.append({"index": n, "sensitive_data_type": kind, "entity_type": kind, "content": text[a:b], "start_character_offset": a,
                        "end_character_offset": b, "source_entity_id": owner})
            n += 1
        return out
    for page, copy in zip(result.get("pages") or [], clean.get("pages") or []):
        first, second = {}, {}
        for form, text in page["representation"].items():
            found = pii.find(text, kinds)
            new, moved = pii.redact(text, found, mask)
            first[form], second[form] = spans(text, found, page["id"]), spans(new, moved, page["id"])
            copy["representation"][form] = new
        here["pages"].append({"representation": first})
        there["pages"].append({"representation": second})
    for item, copy in zip(result.get("elements") or [], clean.get("elements") or []):
        first, second = {}, {}
        for form, text in item["representation"].items():
            found = pii.find(text, kinds)
            new, moved = pii.redact(text, found, mask)
            first[form], second[form] = spans(text, found, item["id"]), spans(new, moved, item["id"])
            copy["representation"][form] = new
        if any(first.values()):
            here.setdefault("elements", []).append({"representation": {k: v for k, v in first.items() if v}})
            there.setdefault("elements", []).append({"representation": {k: v for k, v in second.items() if v}})
    for name in ("summary", "description"):
        if name in result["document"]:
            text = result["document"][name]
            found = pii.find(text, kinds)
            new, moved = pii.redact(text, found, mask)
            here["document"][name], there["document"][name] = spans(text, found, ""), spans(new, moved, "")
            clean["document"][name] = new
    for part in ("text_lines", "text_words"):
        for item in clean.get(part) or []:
            item["text"] = pii.redact(item["text"], pii.find(item["text"], kinds), mask)[0]
    result["sensitive_data_detection"], clean["sensitive_data_detection"] = here, there
    return clean


def _masked(value, kinds: list, mask: str):
    if isinstance(value, dict):
        return {k: _masked(v, kinds, mask) for k, v in value.items()}
    if isinstance(value, list):
        return [_masked(v, kinds, mask) for v in value]
    return pii.redact(value, pii.find(value, kinds), mask)[0] if isinstance(value, str) else value


def _picture(data: bytes, page: int) -> bytes:
    """The page as a JPEG (b"" for a .docx or without Pillow)."""
    try:
        buf = io.BytesIO()
        if data[:5] == b"%PDF-":
            import pypdfium2
            pypdfium2.PdfDocument(data)[page].render(scale=200 / 72).to_pil().convert("RGB").save(buf, "JPEG")
        else:
            from PIL import Image
            im = Image.open(io.BytesIO(data))
            im.seek(page)
            im.convert("RGB").save(buf, "JPEG")
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        return b""
