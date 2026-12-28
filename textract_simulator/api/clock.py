"""The simulator's time: real time, moved on by a test."""
from __future__ import annotations

import datetime
import time


class Clock:
    """Wall-clock time plus whatever you add: `advance(7 * 86400)` ends the seven days a JobId is valid."""

    def __init__(self):
        self.offset = 0.0

    def now(self) -> float:
        return time.time() + self.offset

    def advance(self, seconds: float):
        self.offset += float(seconds)

    def date(self) -> datetime.datetime:
        return datetime.datetime.fromtimestamp(self.now(), datetime.timezone.utc)
