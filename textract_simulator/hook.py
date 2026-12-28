"""Connects boto3 to the simulator: every Textract client of the process is answered by textract_simulator.api, with the
errors real Textract returns (recorded: tests/fixtures/api, docs/real-textract-findings.md).

    with Simulator() as sim:
        textract = boto3.client("textract", region_name="us-east-1")
        textract.analyze_document(Document={"Bytes": open("invoice.docx", "rb").read()}, FeatureTypes=["TABLES"])

botocore emits `before-call` after it has validated and serialized a request; a handler that returns
(http response, parsed response) is used instead of sending the request.
"""
from __future__ import annotations

import functools
import threading
import uuid
import weakref
from typing import Callable, Optional

from .api import errors, rules
from .api.adapters import Adapters
from .api.clock import Clock
from .api.core import Core
from .api.errors import NotSimulated, TextractError
from .api.insights import Insights
from .api.jobs import Jobs
from .api.papers import Papers
from .api.store import Store

_ID = "aws-textract-simulator"
__all__ = ["Simulator", "NotSimulated", "TextractError", "Clock"]


class Simulator(Adapters, Core, Jobs, Papers, Insights, Store):
    """Textract for every boto3 / botocore Textract client in the process.

    strict      False (default): .docx and HTML are accepted as if Textract read their printed pages; True: they are
                refused as real Textract refuses them (PDF is accepted either way)
    in_progress how many Get calls of a job answer IN_PROGRESS before it has finished (default 1: a polling loop runs
                at least twice, as against real Textract)
    s3          a boto3 S3 client to read S3Object documents with and to write OutputConfig results to (default:
                boto3.client("s3") at the time of the call, which aws-s3-simulator answers when it runs)
    ocr_images  passed to analyze_document: reads pages without a text layer and pictures (see the reference)
    confidence  passed to analyze_document: a number, or "realistic"
    sns         a boto3 SNS client: completion messages are published to each job's NotificationChannel with it.
                Without one they are only kept in `sim.notifications`
    kms         a boto3 KMS client: a KMSKeyId it cannot describe is refused as on Textract. Without one every key is
                accepted
    job_limit   how many jobs may be unfinished at once before Start calls answer LimitExceededException (default: no
                limit)
    retries     True: a failed call goes through the client's own retry settings, as on the wire (without the waiting);
                False (default): the first failure reaches your code
    clock       a Clock; `sim.clock.advance(seconds)` moves time (a JobId is valid for 7 days)
    """

    def __init__(self, strict: bool = False, in_progress: int = 1, s3=None,
                 ocr_images: Optional[Callable[[bytes], dict]] = None, confidence=99.0, sns=None, kms=None,
                 job_limit: Optional[int] = None, retries: bool = False, clock: Optional[Clock] = None):
        self.strict, self.in_progress, self.s3 = strict, in_progress, s3
        self.ocr_images, self.confidence = ocr_images, confidence
        self.sns, self.kms, self.job_limit, self.retries = sns, kms, job_limit, retries
        self.clock = clock or Clock()
        self.calls: list = []
        self.notifications: list = []      # what Textract publishes to each job's NotificationChannel
        self.jobs: dict = {}               # JobId -> Job
        self._tokens: dict = {}            # (Start operation, ClientRequestToken) -> (JobId, request)
        self._failures: list = []
        self._job_outcomes: list = []
        self.adapters: dict = {}           # AdapterId -> adapter, with its versions
        self.blueprints: dict = {}         # BlueprintArn -> blueprint
        self.projects: dict = {}           # ProjectArn -> project
        self.insights: dict = {}           # JobArn -> document insights job
        self.region = "us-east-1"          # of the client that calls
        self._made: dict = {}              # (operation, ClientRequestToken) -> (answer, request)
        self.fields: dict = {}             # the value a test wants for a field (see field())
        self.answers: dict = {}            # question -> the answer a test wants (see answer())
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

    def answer(self, question: str, text: Optional[str]):
        """Answer this query with this text, whatever the document says; None: no answer. Without it the simulator looks
        for the answer on the page, and may find another one than Textract's model."""
        self.answers[question] = text

    def field(self, name: str, text: Optional[str]):
        """Give this field of AnalyzeExpense ("TOTAL"), AnalyzeID ("LAST_NAME") or AnalyzeLending ("WAGES") this value,
        whatever the document says; None: no value."""
        self.fields[name] = text

    def reset(self):
        """Drop every job, token, pending failure, recorded call and given answer."""
        for store in (self.answers, self.fields, self.adapters, self.blueprints, self.projects, self.insights, self._made):
            store.clear()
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
        client.meta.events.register_first("before-call.textract", functools.partial(self._answer, client),
                                          unique_id=_ID + "-call")
        self._clients.append(weakref.ref(client))

    @staticmethod
    def _keep_params(params, context, **kwargs):
        context["textract_simulator_params"] = params

    def _answer(self, client, model, params, context, **kwargs):
        self.region = client.meta.region_name or self.region
        attempts = 1
        while True:
            with self._lock:
                http, parsed = self._answer_once(model, params, context)
            if http.status_code < 300 or not self.retries:
                break
            _, delay = client.meta.events.emit_until_response(
                f"needs-retry.textract.{model.name}", response=(http, parsed), endpoint=None, operation=model,
                attempts=attempts, caught_exception=None, request_dict=params)
            if delay is None:
                break
            attempts += 1
        parsed["ResponseMetadata"]["RetryAttempts"] = attempts - 1
        return http, parsed

    def _answer_once(self, model, params, context):
        import botocore.awsrequest
        api = dict(context.get("textract_simulator_params") or {})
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
            if rules.broken(model.input_shape, api):
                raise TextractError(*errors.INVALID)
            parsed = method(api)
        except TextractError as e:
            status, parsed = e.status, {"Error": {"Code": e.code, "Message": e.message}, "message": e.message}
            context["error_code_override"] = e.code
        parsed["ResponseMetadata"] = {"RequestId": request_id, "HTTPStatusCode": status, "HTTPHeaders": {},
                                      "RetryAttempts": 0}
        http = botocore.awsrequest.AWSResponse(params.get("url", ""), status, {"x-amzn-requestid": request_id}, None)
        return http, parsed
