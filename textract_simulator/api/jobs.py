"""Asynchronous jobs: idempotent starts, polling, results in pages, results written to S3, completion messages.
Every rule is from recorded calls (tests/fixtures/api/recorded/core.json) unless a comment says otherwise."""
from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from typing import Any, Optional

from . import errors as err
from .errors import TextractError
from .files import JOB_BYTES, JOB_PAGES, look

LIFETIME = 7 * 86400            # "A JobId value is only valid for 7 days" (API reference)


@dataclass(frozen=True)
class Kind:
    """One family of Start / Get operations."""
    api: str                    # the Start operation, as completion messages name it
    version: str                # the field that holds the model version
    items: str                  # the field that holds the result's list
    page: int                   # items a page holds at most, and by default


TEXT = Kind("StartDocumentTextDetection", "DetectDocumentTextModelVersion", "Blocks", 1000)
ANALYSIS = Kind("StartDocumentAnalysis", "AnalyzeDocumentModelVersion", "Blocks", 1000)


@dataclass
class Job:
    id: str
    kind: Kind
    request: dict
    started: float
    result: dict = field(default_factory=dict)
    failure: str = ""                           # StatusMessage of a job that failed because of its document
    outcome: Optional[tuple] = None             # (status, message, warnings) a test asked for
    polls: int = 0
    tokens: dict = field(default_factory=dict)  # NextToken -> position
    finished: bool = False
    extra: Any = None

    @property
    def status(self) -> str:
        if self.outcome:
            return self.outcome[0]
        return "FAILED" if self.failure else "SUCCEEDED"

    @property
    def message(self) -> Optional[str]:
        return self.outcome[1] if self.outcome else self.failure or None


class Jobs:
    """Mixin of Simulator."""

    def _start(self, p: dict, kind: Kind, read) -> dict:
        """read(data) -> the result dict; called once the request is accepted."""
        place = (p.get("DocumentLocation") or {}).get("S3Object") or {}
        if not (place.get("Bucket") and place.get("Name")):
            raise TextractError(*err.NO_LOCATION)
        token = p.get("ClientRequestToken")
        shape = json.dumps({k: (sorted(v) if k == "FeatureTypes" else v) for k, v in p.items() if k != "ClientRequestToken"},
                           sort_keys=True, default=str)
        if token and (kind.api, token) in self._tokens:
            job_id, earlier = self._tokens[(kind.api, token)]
            if earlier == shape:                 # the same request again: the same job
                return {"JobId": job_id}
            raise TextractError(*err.BAD_CLIENT_TOKEN)
        job = Job(hashlib.sha256(uuid.uuid4().bytes).hexdigest(), kind, p, self.clock.now())
        self._check_output(job)
        data = self._object(place, JOB_BYTES)
        if self.job_limit is not None and sum(not j.finished for j in self.jobs.values()) >= self.job_limit:
            raise TextractError("LimitExceededException", "Open jobs exceed maximum concurrent job limit")
        job.failure = self._unreadable(data)
        if not job.failure:
            try:
                job.result = read(data)
            except err.JobFailure as e:
                job.failure = str(e)
        job.outcome = self._job_outcomes.pop(0) if self._job_outcomes else None     # only once a job exists
        self.jobs[job.id] = job
        if token:
            self._tokens[(kind.api, token)] = (job.id, shape)
        if self.in_progress == 0:
            self._finish(job)
        return {"JobId": job.id}

    def _unreadable(self, data: bytes) -> str:
        """The StatusMessage a job fails with for this document, or "". The start call itself accepts the file."""
        f = look(data)
        if f.problem == "locked":
            return err.LOCKED
        if f.kind == "pdf":
            # more than 3,000 pages is a documented limit; its message was not recorded
            return err.BROKEN_PDF if f.problem or f.pages > JOB_PAGES else ""
        if f.kind and f.problem or not f.kind and (self.strict or not self._own_format(data)):
            return err.BROKEN_IMAGE
        return ""

    def _check_output(self, job: Job):
        """Textract writes a 16-byte file to the output folder before it accepts the job."""
        out, key = job.request.get("OutputConfig"), job.request.get("KMSKeyId")
        if out:
            self._put(job, ".s3_access_check", os.urandom(16), "application/octet-stream")
        if key and self.kms is not None:
            try:
                self.kms.describe_key(KeyId=key)
            except Exception:  # noqa: BLE001  (missing, disabled or not allowed: one answer on Textract)
                raise TextractError(*err.NO_KEY) from None

    def _folder(self, job: Job) -> str:
        prefix = job.request["OutputConfig"].get("S3Prefix")
        return f"{prefix if prefix else 'textract_output'}/{job.id}"

    def _put(self, job: Job, name: str, body: bytes, kind: str):
        key = job.request.get("KMSKeyId")
        how = {"ServerSideEncryption": "aws:kms", "SSEKMSKeyId": key} if key else {"ServerSideEncryption": "AES256"}
        try:
            self._s3().put_object(Bucket=job.request["OutputConfig"]["S3Bucket"], Key=f"{self._folder(job)}/{name}",
                                  Body=body, ContentType=kind, **how)
        except Exception as e:  # noqa: BLE001  (no such bucket, no permission, ...)
            raise TextractError(*(err.NO_KEY if "KMS" in str(e) else err.NO_OUTPUT)) from None

    def _job(self, p: dict, kind: Kind) -> Job:
        job = self.jobs.get(p.get("JobId"))
        if job is None or job.kind is not kind or self.clock.now() - job.started > LIFETIME:
            raise TextractError(*err.BAD_JOB)
        return job

    def _get(self, p: dict, kind: Kind) -> dict:
        job = self._job(p, kind)
        job.polls += 1
        if job.polls <= self.in_progress:
            return {"JobStatus": "IN_PROGRESS", kind.version: "1.0"}
        self._finish(job)
        if job.status == "FAILED":
            return {"JobStatus": "FAILED", "StatusMessage": job.message, kind.version: "1.0"}
        start = 0
        if p.get("NextToken") is not None:      # a token holds the position: MaxResults may change between pages
            start = job.tokens.get(p["NextToken"], -1)
            if start < 0:
                raise TextractError(*err.BAD_TOKEN)
        items = job.result[kind.items]
        end = start + min(p.get("MaxResults") or kind.page, kind.page)
        page = {"DocumentMetadata": job.result["DocumentMetadata"], "JobStatus": job.status}
        if end < len(items):
            page["NextToken"] = hashlib.sha256(f"{job.id}:{end}".encode()).hexdigest()
            job.tokens[page["NextToken"]] = end
        page[kind.items] = items[start:end]
        if job.outcome and job.outcome[2]:
            page["Warnings"] = job.outcome[2]
        if job.outcome:
            page["StatusMessage"] = job.outcome[1]
        page[kind.version] = "1.0"
        return page

    # -- when a job ends
    def _finish(self, job: Job):
        if job.finished:
            return
        job.finished = True
        if job.request.get("OutputConfig") and job.status != "FAILED":
            self._write_result(job)
        channel = job.request.get("NotificationChannel")
        if channel:
            place = job.request["DocumentLocation"]["S3Object"]
            message = {"JobId": job.id, "Status": job.status, "API": job.kind.api, "JobTag": job.request.get("JobTag"),
                       "Timestamp": int(self.clock.now() * 1000),
                       "DocumentLocation": {"S3ObjectName": place["Name"], "S3Bucket": place["Bucket"]}}
            self.notifications.append({"TopicArn": channel.get("SNSTopicArn"), "RoleArn": channel.get("RoleArn"),
                                       "Message": message})
            if self.sns is not None:
                try:
                    self.sns.publish(TopicArn=channel.get("SNSTopicArn"), Message=json.dumps(message))
                except Exception as e:  # noqa: BLE001  (a topic that cannot be reached does not fail the job)
                    self.notifications[-1]["Error"] = str(e)

    def _write_result(self, job: Job):
        """Files "1", "2", ... of up to 1,000 blocks: every field of the API, sorted, null where a block has none."""
        items, kind = job.result[job.kind.items], job.kind
        if kind.items == "Results":
            self._write_lending(job)
            return
        for n, at in enumerate(range(0, max(len(items), 1), kind.page), 1):
            body = {kind.version: "1.0", "DocumentMetadata": job.result["DocumentMetadata"], "JobStatus": job.status,
                    "NextToken": None, "StatusMessage": job.message, kind.items: [_full(b) for b in items[at:at + kind.page]],
                    "Warnings": job.outcome[2] if job.outcome else None}
            self._put_json(job, str(n), body)

    def _put_json(self, job: Job, name: str, body: dict):
        self._put(job, name, json.dumps(body, sort_keys=True, separators=(",", ":")).encode(), "application/type")


BLOCK_FIELDS = ("BlockType", "ColumnIndex", "ColumnSpan", "Confidence", "EntityTypes", "Geometry", "Hint", "Id", "Page",
                "PageClassification", "Query", "Relationships", "RowIndex", "RowSpan", "SelectionStatus", "Text", "TextType")


def _full(item: dict) -> dict:
    if "BlockType" in item:
        return {**dict.fromkeys(BLOCK_FIELDS), **item}
    if "SummaryFields" in item:
        empty = dict.fromkeys(("Currency", "GroupProperties", "LabelDetection", "PageNumber", "Type", "ValueDetection"))
        line = lambda g: {**g, "LineItems": [{"LineItemExpenseFields": [{**empty, **f} for f in i["LineItemExpenseFields"]]} for i in g["LineItems"]]}
        return {**item, "Blocks": [_full(b) for b in item["Blocks"]], "SummaryFields": [{**empty, **f} for f in item["SummaryFields"]],
                "LineItemGroups": [line(g) for g in item["LineItemGroups"]]}
    return item
