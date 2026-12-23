"""Answer boto3 Textract calls from the simulator: AnalyzeDocument, DetectDocumentText, and the asynchronous
Start/Get pairs, with the errors real Textract returns (recorded 2026-12-07, docs/real-textract-findings.md).

    with Simulator() as sim:
        textract = boto3.client("textract", region_name="us-east-1")
        textract.analyze_document(Document={"Bytes": open("invoice.docx", "rb").read()}, FeatureTypes=["TABLES"])

botocore emits `before-call` after it has validated and serialized a request; a handler that returns
(http response, parsed response) is used instead of sending the request.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import uuid
import weakref
from typing import Callable, Optional

_ID = "aws-textract-simulator"
FEATURES = ("TABLES", "FORMS", "LAYOUT", "QUERIES", "SIGNATURES")
INVALID = ("InvalidParameterException", "Request has invalid parameters")
UNSUPPORTED = ("UnsupportedDocumentException", "Request has unsupported document format")
NO_S3_OBJECT = ("InvalidS3ObjectException", "Unable to get object metadata from S3. Check object key, region and/or "
                                            "access permissions.")
BAD_JOB = ("InvalidJobIdException", "Request has invalid Job Id")
BAD_TOKEN = ("InvalidParameterException", "Invalid Pagination Token In Request")


class TextractError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(f"{code}: {message}")
        self.code, self.message, self.status = code, message, status


class Simulator:
    """Textract for every boto3 / botocore Textract client in the process.

    strict      False (default): .docx and HTML are accepted as if Textract read their printed pages; True: they are
                refused with UnsupportedDocumentException, as real Textract refuses them (PDF is accepted either way)
    in_progress how many GetDocumentAnalysis / GetDocumentTextDetection calls of a job answer IN_PROGRESS before it
                has SUCCEEDED (default 1: a polling loop runs at least twice, as against real Textract)
    s3          a boto3 S3 client to read S3Object documents with (default: boto3.client("s3") at the time of the call,
                which aws-s3-simulator answers when it runs)
    ocr_images  passed to analyze_document: reads pages without a text layer and pictures (see the reference)
    confidence  passed to analyze_document: a number, or "realistic"
    """

    def __init__(self, strict: bool = False, in_progress: int = 1, s3=None,
                 ocr_images: Optional[Callable[[bytes], dict]] = None, confidence=99.0):
        self.strict, self.in_progress, self.s3 = strict, in_progress, s3
        self.ocr_images, self.confidence = ocr_images, confidence
        self.calls: list = []
        self.notifications: list = []      # what Textract would publish to each job's NotificationChannel
        self.jobs: dict = {}               # JobId -> job
        self._tokens: dict = {}            # (api, ClientRequestToken) -> (JobId, request)
        self._failures: list = []
        self._job_outcomes: list = []
        self._clients: list = []
        self._original = None
        self._lock = threading.RLock()

    # -- life cycle
    def start(self) -> "Simulator":
        if self._original is not None:
            return self
        import botocore.client
        original = botocore.client.BaseClient._make_api_call
        sim = self

        def make_api_call(client, operation_name, api_params):
            if client.meta.service_model.service_name == "textract":
                sim._attach(client)
            return original(client, operation_name, api_params)

        self._original = original
        botocore.client.BaseClient._make_api_call = make_api_call
        return self

    def stop(self):
        if self._original is None:
            return
        import botocore.client
        botocore.client.BaseClient._make_api_call = self._original
        self._original = None
        for ref in self._clients:
            client = ref()
            if client is not None:
                client.meta.events.unregister("before-parameter-build.textract", unique_id=_ID + "-params")
                client.meta.events.unregister("before-call.textract", unique_id=_ID + "-call")
                client.__dict__.pop("_textract_simulator", None)
        self._clients = []

    __enter__ = start

    def __exit__(self, *exc):
        self.stop()

    # -- for tests
    def fail_next(self, operation: str = "*", code: str = "ProvisionedThroughputExceededException",
                  message: str = "Provisioned rate exceeded", status: int = 400, times: int = 1):
        """Make the next call (of this operation, or any with "*") fail with this error. The default is what real
        Textract answered when the account's request rate was exceeded (recorded)."""
        self._failures += [(operation, TextractError(code, message, status))] * times

    def fail_next_job(self, status: str = "FAILED", message: str = "Unable to process the document.",
                      warnings: Optional[list] = None):
        """Make the next started job end with this JobStatus (FAILED or PARTIAL_SUCCESS) and StatusMessage."""
        if status not in ("FAILED", "PARTIAL_SUCCESS"):
            raise ValueError("status must be FAILED or PARTIAL_SUCCESS")
        self._job_outcomes.append((status, message, warnings))

    def reset(self):
        """Drop every job, token, pending failure and recorded call."""
        self.calls.clear()
        self.notifications.clear()
        self.jobs.clear()
        self._tokens.clear()
        self._failures.clear()
        self._job_outcomes.clear()

    # -- hook
    def _attach(self, client):
        if client.__dict__.get("_textract_simulator") is self:
            return
        client.__dict__["_textract_simulator"] = self
        client.meta.events.register_last("before-parameter-build.textract", self._keep_params, unique_id=_ID + "-params")
        client.meta.events.register_first("before-call.textract", self._answer, unique_id=_ID + "-call")
        self._clients.append(weakref.ref(client))

    @staticmethod
    def _keep_params(params, context, **kwargs):
        context["textract_simulator_params"] = params

    def _answer(self, model, params, context, **kwargs):
        import botocore.awsrequest
        api = dict(context.get("textract_simulator_params") or {})
        with self._lock:
            self.calls.append((model.name, api))
            request_id = str(uuid.uuid4())
            status = 200
            try:
                failure = next((f for f in self._failures if f[0] in ("*", model.name)), None)
                if failure is not None:
                    self._failures.remove(failure)
                    raise failure[1]
                method = getattr(self, "_op_" + model.name, None)
                if method is None:
                    raise NotSimulated(f"textract.{model.name} is not simulated")
                parsed = method(api)
            except TextractError as e:
                status, parsed = e.status, {"Error": {"Code": e.code, "Message": e.message}, "message": e.message}
                context["error_code_override"] = e.code
        parsed["ResponseMetadata"] = {"RequestId": request_id, "HTTPStatusCode": status, "HTTPHeaders": {},
                                      "RetryAttempts": 0}
        http = botocore.awsrequest.AWSResponse(params.get("url", ""), status, {"x-amzn-requestid": request_id}, None)
        return http, parsed

    # -- documents
    def _bytes(self, document: dict) -> tuple:
        if (document.get("Bytes") is None) == (not document.get("S3Object")):
            raise TextractError(*INVALID)            # neither, or both, of Bytes and S3Object
        if document.get("Bytes") is not None:
            return bytes(document["Bytes"]), None
        obj = document.get("S3Object") or {}
        s3 = self.s3
        if s3 is None:
            import boto3
            s3 = boto3.client("s3")
        try:
            kw = {"Bucket": obj["Bucket"], "Key": obj["Name"], **({"VersionId": obj["Version"]} if obj.get("Version") else {})}
            return s3.get_object(**kw)["Body"].read(), None      # Textract goes by the content, not the name
        except Exception:  # noqa: BLE001  (any failure to read it is the same answer on Textract)
            raise TextractError(*NO_S3_OBJECT) from None

    @staticmethod
    def _features(p: dict, required: bool = True) -> tuple:
        feats = p.get("FeatureTypes")
        if required and (not feats or any(f not in FEATURES for f in feats)):
            raise TextractError(*INVALID)
        if ("QUERIES" in (feats or ())) != bool(p.get("QueriesConfig")):    # checked before anything else (recorded)
            raise TextractError("InvalidParameterException", "QueriesConfig must be used with QUERIES FeatureType.")
        unsupported = [f for f in feats or () if f in ("QUERIES", "SIGNATURES")]
        if unsupported:
            raise NotSimulated(f"FeatureTypes {unsupported} are not simulated (see docs/limits.md)")
        return tuple(feats or ())

    def _simulate(self, data: bytes, name: Optional[str], feats: tuple, response: str) -> dict:
        from . import analyze_document
        from .registry import UnsupportedFormatError, detect_format
        try:
            fmt = detect_format(data, name)
        except UnsupportedFormatError as e:
            if "natively" in str(e):            # images: Textract reads them, this package does not OCR
                raise NotSimulated(f"{e}: images are not simulated (ocr_images= handles pictures inside documents "
                                   "and scanned PDF pages)") from None
            raise TextractError(*UNSUPPORTED) from None
        if self.strict and fmt.name != "pdf":
            raise TextractError(*UNSUPPORTED)
        try:
            return analyze_document(data, feats, response=response, confidence=self.confidence,
                                    ocr_images=self.ocr_images, format=fmt.name)
        except (NotSimulated, ImportError):     # pdfplumber is missing: the installation is at fault, not the file
            raise
        except Exception:  # noqa: BLE001  (a file that does not parse as its format: not recorded, Textract's usual answer)
            raise TextractError(*UNSUPPORTED) from None

    def _sync(self, p: dict, feats: tuple) -> dict:
        for unsupported in ("AdaptersConfig", "HumanLoopConfig"):
            if p.get(unsupported):
                raise NotSimulated(f"{unsupported} is not simulated")
        document = p.get("Document") or {}
        if document.get("Bytes") is None and not document.get("S3Object"):
            raise TextractError("InvalidParameterException", "Requested document should either contain bytes or s3 object.")
        data, name = self._bytes(document)
        if data[:5] == b"%PDF-" and _pdf_pages(data) > 1:
            raise TextractError(*UNSUPPORTED)   # checked first: a scanned second page must not decide the answer
        out = self._simulate(data, name, feats, "sync")
        if (out.get("DocumentMetadata") or {}).get("Pages", 1) > 1:
            raise TextractError(*UNSUPPORTED)   # synchronous calls take single-page documents only (recorded)
        out.pop("ResponseMetadata", None)
        return out

    def _op_AnalyzeDocument(self, p):
        return self._sync(p, self._features(p))

    def _op_DetectDocumentText(self, p):
        return self._sync(p, ())

    # -- jobs
    def _start(self, p: dict, kind: str, feats: tuple) -> dict:
        for unsupported in ("OutputConfig", "AdaptersConfig"):
            if p.get(unsupported):
                raise NotSimulated(f"{unsupported} is not simulated")
        token = p.get("ClientRequestToken")
        tag = p.get("JobTag")
        if (token is not None and not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", token)) or \
                (tag is not None and not re.fullmatch(r"[a-zA-Z0-9_.\-:]{1,64}", tag)):
            raise TextractError(*INVALID)      # the documented patterns of ClientRequestToken and JobTag (recorded)
        place = (p.get("DocumentLocation") or {}).get("S3Object")
        if place is not None and not (place.get("Bucket") and place.get("Name")):
            raise TextractError("InvalidParameterException", "Document Location parameter must contain valid bucket/name values")
        shape = json.dumps({k: (sorted(v) if k == "FeatureTypes" else v) for k, v in p.items() if k != "ClientRequestToken"},
                           sort_keys=True, default=str)
        if token and (kind, token) in self._tokens:
            job_id, earlier = self._tokens[(kind, token)]
            if earlier == shape:                 # the same request again: the same job (recorded)
                return {"JobId": job_id}
            raise TextractError("IdempotentParameterMismatchException", "Request has invalid Client token")
        data, name = self._bytes(p.get("DocumentLocation") or {})
        if self.strict and data[:5] != b"%PDF-":
            raise TextractError(*UNSUPPORTED)   # a format Textract does not read is refused at the start
        job_id = hashlib.sha256(uuid.uuid4().bytes).hexdigest()
        outcome = None
        job = {"kind": kind, "polls": 0, "outcome": outcome, "tag": p.get("JobTag"), "result": None, "error": None,
               "channel": p.get("NotificationChannel"), "location": (p.get("DocumentLocation") or {}).get("S3Object"),
               "notified": False}
        try:
            job["result"] = self._simulate(data, name, feats, "async")
        except TextractError as e:              # an unreadable document fails the job, not the start call
            job["error"] = e
        job["outcome"] = self._job_outcomes.pop(0) if self._job_outcomes else None     # only once a job exists
        job["id"] = job_id
        self.jobs[job_id] = job
        if self.in_progress == 0:
            self._notify(job_id, job)           # finished at once: published at once
        if token:
            self._tokens[(kind, token)] = (job_id, shape)
        return {"JobId": job_id}

    def _get(self, p: dict, kind: str) -> dict:
        from .core.emit import paginate
        job = self.jobs.get(p.get("JobId"))
        if job is None or job["kind"] != kind:
            raise TextractError(*BAD_JOB)
        version = "AnalyzeDocumentModelVersion" if kind == "analysis" else "DetectDocumentTextModelVersion"
        job["polls"] += 1
        if job["polls"] <= self.in_progress:
            return {version: "1.0", "JobStatus": "IN_PROGRESS"}
        self._notify(p["JobId"], job)
        if job["error"] is not None or (job["outcome"] and job["outcome"][0] == "FAILED"):
            message = job["outcome"][1] if job["outcome"] else job["error"].message
            return {version: "1.0", "JobStatus": "FAILED", "StatusMessage": message}
        size = min(p.get("MaxResults") or 1000, 1000)     # at most 1,000 blocks a page
        start = 0
        if p.get("NextToken") is not None:      # a token holds the position, so MaxResults may change between pages
            start = job.setdefault("tokens", {}).get(p["NextToken"], -1)
            if start < 0:
                raise TextractError(*BAD_TOKEN)
        blocks = job["result"]["Blocks"]
        page = {k: v for k, v in paginate({**job["result"], "Blocks": blocks[start:start + size]}, size)[0].items()
                if k not in ("ResponseMetadata", "NextToken")}
        if start + size < len(blocks):
            token = hashlib.sha256(f"{job.get('id', '')}:{start + size}".encode()).hexdigest()
            job.setdefault("tokens", {})[token] = start + size
            page["NextToken"] = token
        if job["outcome"] and job["outcome"][0] == "PARTIAL_SUCCESS":
            page.update(JobStatus="PARTIAL_SUCCESS", StatusMessage=job["outcome"][1])
            if job["outcome"][2]:
                page["Warnings"] = job["outcome"][2]
        return page

    def _notify(self, job_id: str, job: dict):
        """The message Textract publishes to the job's NotificationChannel when it finishes, kept in
        `sim.notifications` (no SNS topic is called)."""
        if job["channel"] and not job["notified"]:
            job["notified"] = True
            failed = job["error"] is not None or (job["outcome"] and job["outcome"][0] == "FAILED")
            status = "FAILED" if failed else (job["outcome"][0] if job["outcome"] else "SUCCEEDED")
            import datetime
            self.notifications.append({
                "TopicArn": job["channel"].get("SNSTopicArn"), "RoleArn": job["channel"].get("RoleArn"),
                "Message": {"JobId": job_id, "Status": status, "API": "StartDocumentAnalysis" if job["kind"] == "analysis"
                            else "StartDocumentTextDetection", "JobTag": job["tag"],
                            "Timestamp": int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000),
                            "DocumentLocation": {"S3ObjectName": (job["location"] or {}).get("Name"),
                                                 "S3Bucket": (job["location"] or {}).get("Bucket")}}})

    def _op_StartDocumentAnalysis(self, p):
        return self._start(p, "analysis", self._features(p))

    def _op_GetDocumentAnalysis(self, p):
        return self._get(p, "analysis")

    def _op_StartDocumentTextDetection(self, p):
        return self._start(p, "text", ())

    def _op_GetDocumentTextDetection(self, p):
        return self._get(p, "text")


class NotSimulated(NotImplementedError):
    """The operation or option is outside what this simulator covers (see docs/limits.md)."""


def _pdf_pages(data: bytes) -> int:
    """The page count of a PDF: pdfplumber when installed (compressed object streams too), else the page tree."""
    try:
        import io

        import pdfplumber
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return len(pdf.pages)
    except ImportError:
        pass
    except Exception:  # noqa: BLE001  (unreadable: let the format reader decide)
        return 1
    import re
    counts = [int(n) for n in re.findall(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)", data)]
    return max(counts) if counts else len(re.findall(rb"/Type\s*/Page\b", data))
