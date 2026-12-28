"""Adapters and their versions: made, listed, changed and deleted as recorded (tests/fixtures/api/recorded/adapters.json).
Nothing is trained: a version with a readable manifest becomes ACTIVE with made-up evaluation figures, and an adapter does
not change what queries answer (a test sets that with sim.answer)."""
from __future__ import annotations

import json
import re

from . import errors as err
from .errors import TextractError

NO_ADAPTER_ID = ("ResourceNotFoundException", "Adapter Id not found.")
NO_VERSION = ("ResourceNotFoundException", "Adapter version not found.")
BAD_ID = ("ValidationException", "Request has invalid adapter Id.")
BAD_FEATURES = ("ValidationException", "Request has invalid feature types.")
SAME_NAME = ("ConflictException", "Adapter name already exists.")
TOKEN_USED = ("ValidationException", "ClientRequestToken already sent with different parameters.")
NOTHING = ("ValidationException", "Request must have at least one of the parameters specified.")
NO_MANIFEST = ("ValidationException", "Request has invalid dataset config: ManifestS3Object cannot be empty.")
MANIFEST_GONE = ("InvalidS3ObjectException", "Unable to access the manifest file.")
BAD_MANIFEST = "Manifest file contains invalid records. Consult validation error file at OutputConfig path for more details."
ARN = re.compile(r"arn:aws:textract:[\w-]+:\d{12}:/adapters/([0-9a-f]{12})(?:/versions/(\d+))?")


class Adapters:
    """Mixin of Simulator."""

    def _adapter(self, ident: str) -> dict:
        if not re.fullmatch(r"[0-9a-f]{12}", ident):
            raise TextractError(*BAD_ID)
        if ident not in self.adapters:
            raise TextractError(*NO_ADAPTER_ID)
        return self.adapters[ident]

    def _version(self, p: dict) -> dict:
        versions = self._adapter(p["AdapterId"])["versions"]
        if p["AdapterVersion"] not in versions:
            raise TextractError(*NO_VERSION)
        return versions[p["AdapterVersion"]]

    def _check_adapters(self, adapters: list):
        """An adapter used in AnalyzeDocument must exist and be trained."""
        for a in adapters:
            v = self.adapters.get(a["AdapterId"], {}).get("versions", {}).get(a["Version"])
            if v is None or v["Status"] != "ACTIVE":
                raise TextractError(*err.NO_ADAPTER)

    def _op_CreateAdapter(self, p):
        if p["FeatureTypes"] != ["QUERIES"]:
            raise TextractError(*BAD_FEATURES)

        def make() -> dict:
            if any(a["AdapterName"] == p["AdapterName"] for a in self.adapters.values()):
                raise TextractError(*SAME_NAME)
            ident = self._short_id(f"adapter {p['AdapterName']} {len(self._made)} {self.clock.now()}")
            tags: dict = {}
            self._add_tags(tags, p.get("Tags") or {})
            self.adapters[ident] = {"AdapterId": ident, "AdapterName": p["AdapterName"], "CreationTime": self.clock.date(),
                                    "Description": p.get("Description"), "FeatureTypes": list(p["FeatureTypes"]),
                                    "AutoUpdate": p.get("AutoUpdate", "DISABLED"), "Tags": tags, "versions": {}, "count": 0}
            return {"AdapterId": ident}
        return self._once("CreateAdapter", p, TOKEN_USED, make)

    def _op_GetAdapter(self, p):
        a = self._adapter(p["AdapterId"])
        return {k: a[k] for k in ("AdapterId", "AdapterName", "CreationTime", "Description", "FeatureTypes", "AutoUpdate", "Tags")
                if a[k] is not None and a[k] != {}}

    def _op_ListAdapters(self, p):
        return self._listed(list(self.adapters.values()), "Adapters", p, lambda a: {
            k: a[k] for k in ("AdapterId", "AdapterName", "CreationTime", "FeatureTypes")})

    def _op_UpdateAdapter(self, p):
        a = self._adapter(p["AdapterId"])
        new = {k: p[k] for k in ("Description", "AdapterName", "AutoUpdate") if p.get(k) is not None}
        if not new:
            raise TextractError(*NOTHING)
        if any(o is not a and o["AdapterName"] == new.get("AdapterName") for o in self.adapters.values()):
            raise TextractError(*SAME_NAME)
        a.update(new)
        return {k: a[k] for k in ("AdapterId", "AdapterName", "CreationTime", "Description", "FeatureTypes", "AutoUpdate") if a[k] is not None}

    def _op_DeleteAdapter(self, p):
        self._adapter(p["AdapterId"])
        del self.adapters[p["AdapterId"]]
        return {}

    def _op_CreateAdapterVersion(self, p):
        a = self._adapter(p["AdapterId"])
        place = (p["DatasetConfig"] or {}).get("ManifestS3Object")
        if not place:
            raise TextractError(*NO_MANIFEST)

        def make() -> dict:
            try:
                manifest = self._s3().get_object(Bucket=place["Bucket"], Key=place["Name"])["Body"].read()
            except Exception:  # noqa: BLE001  (missing or not allowed: one answer on Textract)
                raise TextractError(*MANIFEST_GONE) from None
            a["count"] += 1
            tags: dict = {}
            self._add_tags(tags, p.get("Tags") or {})
            number = str(a["count"])
            a["versions"][number] = {
                "AdapterId": a["AdapterId"], "AdapterVersion": number, "CreationTime": self.clock.date(), "FeatureTypes": a["FeatureTypes"],
                "Status": "CREATION_IN_PROGRESS", "DatasetConfig": p["DatasetConfig"], "KMSKeyId": p.get("KMSKeyId"),
                "OutputConfig": p["OutputConfig"], "Tags": tags, "polls": 0, "good": _records(manifest)}
            return {"AdapterId": a["AdapterId"], "AdapterVersion": number}
        return self._once("CreateAdapterVersion", p, TOKEN_USED, make)

    def _op_GetAdapterVersion(self, p):
        v = self._version(p)
        v["polls"] += 1
        if v["Status"] == "CREATION_IN_PROGRESS" and v["polls"] > self.in_progress:
            v["Status"] = "ACTIVE" if v["good"] else "CREATION_ERROR"
            if v["good"]:
                figures = lambda f: {"F1Score": f, "Precision": f, "Recall": f}
                v["EvaluationMetrics"] = [{"Baseline": figures(80.0), "AdapterVersion": figures(95.0), "FeatureType": "QUERIES"}]
            else:
                v["StatusMessage"] = BAD_MANIFEST
        return {k: v[k] for k in ("AdapterId", "AdapterVersion", "CreationTime", "FeatureTypes", "Status", "StatusMessage", "DatasetConfig",
                                  "KMSKeyId", "OutputConfig", "EvaluationMetrics", "Tags") if v.get(k) is not None}

    def _op_ListAdapterVersions(self, p):
        some = [self._adapter(p["AdapterId"])] if p.get("AdapterId") else list(self.adapters.values())
        return self._listed([v for a in some for v in a["versions"].values()], "AdapterVersions", p, lambda v: {
            k: v[k] for k in ("AdapterId", "AdapterVersion", "CreationTime", "FeatureTypes", "Status", "StatusMessage") if k in v})

    def _op_DeleteAdapterVersion(self, p):
        self._version(p)
        del self._adapter(p["AdapterId"])["versions"][p["AdapterVersion"]]
        return {}

    def _adapter_tags(self, arn: str):
        m = ARN.fullmatch(arn)
        if not m:
            return None
        if m[1] not in self.adapters:
            raise TextractError("ResourceNotFoundException", "Adapter Id not found")
        a = self.adapters[m[1]]
        if m[2] is None:
            return a["Tags"]
        if m[2] not in a["versions"]:
            raise TextractError(*NO_VERSION)
        return a["versions"][m[2]]["Tags"]


def _records(manifest: bytes) -> bool:
    """A manifest is one JSON object per line, each with the document it is about."""
    try:
        rows = [json.loads(line) for line in manifest.decode().splitlines() if line.strip()]
    except ValueError:
        return False
    return bool(rows) and all(isinstance(r, dict) and "source-ref" in r for r in rows)
