"""What the management operations share: resources with names, tags and creation times, listed page by page."""
from __future__ import annotations

import hashlib
import json

from . import errors as err
from .errors import TextractError

ACCOUNT = "123456789012"
TAGS_FULL = ("ServiceQuotaExceededException", "Too many tags specified for resource.")
SYSTEM_TAG = ("ValidationException", "Caller is an end user and not allowed to mutate system tags")
BAD_ARN = ("ValidationException", "Request has invalid ResourceARN.")


class Store:
    """Mixin of Simulator."""

    def _arn(self, kind: str, ident: str, owner: str = ACCOUNT) -> str:
        return f"arn:aws:textract:{self.region}:{owner}:{kind}/{ident}"

    @staticmethod
    def _short_id(seed: str) -> str:
        return hashlib.sha256(seed.encode()).hexdigest()[:12]

    def _once(self, operation: str, p: dict, mismatch: tuple, make) -> dict:
        """The answer of the first call with a ClientRequestToken, for every call with the same request."""
        token, shape = p.get("ClientRequestToken"), json.dumps({k: v for k, v in p.items() if k != "ClientRequestToken"}, sort_keys=True, default=str)
        if token and (operation, token) in self._made:
            answer, earlier = self._made[(operation, token)]
            if earlier != shape:
                raise TextractError(*mismatch)
            return dict(answer)
        answer = make()
        if token:
            self._made[(operation, token)] = (answer, shape)
        return dict(answer)

    def _listed(self, items: list, name: str, p: dict, view) -> dict:
        """Newest first, in pages; NextToken holds the position."""
        after, before = p.get("AfterCreationTime"), p.get("BeforeCreationTime")
        stamp = lambda t: t.timestamp() if hasattr(t, "timestamp") else _when(t)
        items = [i for i in items if (after is None or i["CreationTime"].timestamp() > stamp(after))
                 and (before is None or i["CreationTime"].timestamp() < stamp(before))]
        items = list(reversed(items))
        at = 0
        if p.get("NextToken") is not None:
            if not p["NextToken"].startswith("AAMA-"):
                raise TextractError(*err.INVALID)
            at = int(p["NextToken"].rsplit("-", 1)[1])
        size = min(p.get("MaxResults") or 100, 1000)
        out = {name: [view(i) for i in items[at:at + size]]}
        if at + size < len(items):
            out["NextToken"] = f"AAMA-{hashlib.sha256(name.encode()).hexdigest()[:40]}-{at + size}"
        return out

    # -- tags
    def _tagged(self, arn: str) -> dict:
        for find in (self._adapter_tags, self._insights_tags):
            tags = find(arn)
            if tags is not None:
                return tags
        raise TextractError(*BAD_ARN)

    @staticmethod
    def _add_tags(tags: dict, new: dict):
        if any(k.lower().startswith("aws:") for k in new):
            raise TextractError(*SYSTEM_TAG)
        if len({**tags, **new}) > 50:
            raise TextractError(*TAGS_FULL)
        tags.update(new)

    def _op_ListTagsForResource(self, p):
        return {"Tags": dict(self._tagged(p["ResourceARN"]))}

    def _op_TagResource(self, p):
        self._add_tags(self._tagged(p["ResourceARN"]), p["Tags"])
        return {}

    def _op_UntagResource(self, p):
        tags = self._tagged(p["ResourceARN"])
        for k in p["TagKeys"]:
            tags.pop(k, None)
        return {}


def _when(text) -> float:
    import datetime
    if isinstance(text, (int, float)):
        return float(text)
    return datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00")).timestamp()
