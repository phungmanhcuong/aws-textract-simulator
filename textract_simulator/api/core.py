"""AnalyzeDocument, DetectDocumentText and their asynchronous pairs. The order of the checks and every message were
recorded (tests/fixtures/api/recorded/core.json)."""
from __future__ import annotations

import re

from . import errors as err
from .errors import JobFailure, NotSimulated, TextractError
from .files import SYNC_BYTES, look
from .jobs import ANALYSIS, TEXT


class Core:
    """Mixin of Simulator: reading documents, and the four operations that return blocks."""

    # -- documents
    def _s3(self):
        if self.s3 is None:
            import boto3
            return boto3.client("s3")
        return self.s3

    def _object(self, place: dict, limit: int) -> bytes:
        """The bytes of an S3 object. Textract goes by the content, not by the name."""
        try:
            version = {"VersionId": place["Version"]} if place.get("Version") else {}
            data = self._s3().get_object(Bucket=place["Bucket"], Key=place["Name"], **version)["Body"].read()
        except Exception:  # noqa: BLE001  (any failure to read it is the same answer on Textract)
            raise TextractError(*err.NO_S3_OBJECT) from None
        if not data:
            raise TextractError(*err.EMPTY_OBJECT)
        if len(data) > limit:
            raise TextractError("DocumentTooLargeException",
                                f"S3 object size {len(data)} is more than the maximum limit {limit}")
        return data

    @staticmethod
    def _present(document: dict) -> dict:
        """The document argument, refused when it names neither bytes nor a complete S3 object."""
        place = document.get("S3Object") or {}
        if document.get("Bytes") is None and not (place.get("Bucket") and place.get("Name")):
            raise TextractError(*err.NO_DOCUMENT)
        return document

    def _load(self, document: dict) -> bytes:
        """The bytes of a synchronous call's document: Bytes win over S3Object when both are given."""
        if self._present(document).get("Bytes") is not None:
            return bytes(document["Bytes"])
        return self._object(document["S3Object"], SYNC_BYTES)

    def _own_format(self, data: bytes) -> bool:
        """A format Textract refuses and this package reads (.docx, HTML): accepted unless strict."""
        from ..registry import UnsupportedFormatError, detect_format
        try:
            return detect_format(data).name not in ("pdf", "image")
        except UnsupportedFormatError:
            return False

    def _one_page(self, data: bytes) -> bytes:
        """What a synchronous call accepts: one readable page."""
        f = look(data)
        if f.problem or f.pages > 1 or (not f.kind and (self.strict or not self._own_format(data))):
            raise TextractError(*err.UNSUPPORTED)
        return data

    def _simulate(self, data: bytes, feats: tuple, response: str, queries: list = ()) -> dict:
        from .. import analyze_document
        from ..core.queries import UnknownPages
        from ..registry import UnsupportedFormatError
        try:
            return analyze_document(data, feats, response=response, confidence=self.confidence, ocr_images=self.ocr_images,
                                    queries=queries or None, answers=self.answers)
        except UnsupportedFormatError as e:         # a picture or a scanned page, and no OCR to read it with
            raise NotSimulated(f"{e}. Pictures and scanned pages need ocr_images= (see docs/limits.md)") from None
        except UnknownPages:
            raise JobFailure(err.BAD_REQUEST) from None
        except (NotSimulated, ImportError):         # pdfplumber is missing: the installation is at fault, not the file
            raise
        except Exception:  # noqa: BLE001  (a .docx or HTML file that does not parse)
            raise TextractError(*err.UNSUPPORTED) from None

    # -- parameters
    def _features(self, p: dict, sync: bool) -> tuple:
        feats, config = p.get("FeatureTypes"), p.get("QueriesConfig")
        if not feats:
            raise TextractError(*err.INVALID)
        if sync:
            self._present(p.get("Document") or {})
        if ("QUERIES" in feats) != bool(config):
            raise TextractError(*err.QUERIES_PAIR)
        if config:
            check_queries(config["Queries"], sync)
        if p.get("HumanLoopConfig"):
            if (p.get("Document") or {}).get("Bytes") is not None:
                raise TextractError(*err.LOOP_BYTES)
            name = p["HumanLoopConfig"].get("FlowDefinitionArn", "").rsplit("/", 1)[-1]
            raise TextractError("InvalidParameterException", err.LOOP_UNKNOWN.format(name))
        if p.get("AdaptersConfig"):
            self._check_adapters(p["AdaptersConfig"]["Adapters"])
        return tuple(dict.fromkeys(feats))

    def _check_adapters(self, adapters: list):
        raise TextractError(*err.NO_ADAPTER)

    # -- operations
    def _sync(self, p: dict, feats: tuple) -> dict:
        questions = (p.get("QueriesConfig") or {}).get("Queries") or []
        out = self._simulate(self._one_page(self._load(p.get("Document") or {})), feats, "sync", questions)
        if out["DocumentMetadata"]["Pages"] > 1:    # a .docx or HTML file is known to be longer once it is laid out
            raise TextractError(*err.UNSUPPORTED)
        out.pop("ResponseMetadata", None)
        return out

    def _op_AnalyzeDocument(self, p):
        return self._sync(p, self._features(p, True))

    def _op_DetectDocumentText(self, p):
        return self._sync(p, ())

    def _op_StartDocumentAnalysis(self, p):
        feats = self._features(p, False)
        questions = (p.get("QueriesConfig") or {}).get("Queries") or []

        def read(data: bytes) -> dict:
            if len(questions) > 30:             # accepted at the start; the job fails
                raise JobFailure(err.BAD_REQUEST)
            return self._simulate(data, feats, "async", questions)
        return self._start(p, ANALYSIS, read)

    def _op_StartDocumentTextDetection(self, p):
        return self._start(p, TEXT, lambda data: self._simulate(data, (), "async"))

    def _op_GetDocumentAnalysis(self, p):
        return self._get(p, ANALYSIS)

    def _op_GetDocumentTextDetection(self, p):
        return self._get(p, TEXT)


def check_queries(queries: list, sync: bool):
    """The rules of QueriesConfig that Textract checks before it reads the document."""
    if sync and len(queries) > 15:
        raise TextractError(*err.QUERIES_LIMIT)
    texts = [" ".join(q["Text"].split()).lower() for q in queries]
    if len(set(texts)) < len(texts):
        raise TextractError(*err.QUERIES_TWICE)
    for q in queries:
        pages = q.get("Pages")
        if pages is None:
            continue
        if "*" in pages and len(pages) > 1 or not all(_page_range(x) for x in pages):
            raise TextractError(*(err.QUERY_PAGES if "*" in pages and len(pages) > 1 else
                                  err.QUERY_PAGES_SYNC if sync else err.QUERY_PAGES))
        if sync and any(x not in ("*", "1", "1-*", "1-1") for x in pages):
            raise TextractError(*err.QUERY_PAGES_SYNC)


def _page_range(text: str) -> bool:
    m = re.fullmatch(r"(\d+)(?:-(\d+|\*))?|\*", text)
    if not m:
        return False
    first, last = m[1], m[2]
    return first is None or 0 < int(first) <= 3000 and (last in (None, "*") or int(first) <= int(last) <= 3000)
