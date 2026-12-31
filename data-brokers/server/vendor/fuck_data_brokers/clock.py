"""Time, in whole seconds and calendar days (UTC)."""

from __future__ import annotations

import time


DAY = 86400


def now() -> int:
    return int(time.time())


def day(stamp: float) -> str:
    return time.strftime('%Y-%m-%d', time.gmtime(stamp))
