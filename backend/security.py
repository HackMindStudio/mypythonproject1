"""Security helpers: login throttling + AI daily quota.

Both use an in-memory dict today; the public API is small enough to swap for
Redis/Memcached later without changing callers.
"""
from __future__ import annotations

import os
import threading
from collections import deque
from datetime import datetime, timezone
from typing import Deque, Dict, Tuple


# ---------------------------------------------------------------------------
# Login throttling (per email)
# ---------------------------------------------------------------------------
LOGIN_MAX_ATTEMPTS = int(os.environ.get("LOGIN_MAX_ATTEMPTS", "5"))
LOGIN_WINDOW_SECONDS = int(os.environ.get("LOGIN_WINDOW_SECONDS", "600"))  # 10 min


class LoginThrottle:
    """5 failed attempts per email inside a rolling 10-minute window blocks."""

    def __init__(self, max_attempts: int = LOGIN_MAX_ATTEMPTS, window_seconds: int = LOGIN_WINDOW_SECONDS) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, key: str, now_ts: float) -> None:
        window = self._attempts.get(key)
        if not window:
            return
        cutoff = now_ts - self.window_seconds
        while window and window[0] < cutoff:
            window.popleft()
        if not window:
            self._attempts.pop(key, None)

    def check(self, key: str) -> Tuple[bool, int]:
        """Return (allowed, retry_after_seconds).  retry_after_seconds is 0 when allowed."""
        now_ts = datetime.now(timezone.utc).timestamp()
        with self._lock:
            self._prune(key, now_ts)
            window = self._attempts.get(key)
            if window and len(window) >= self.max_attempts:
                retry_after = int(self.window_seconds - (now_ts - window[0]))
                return False, max(1, retry_after)
        return True, 0

    def record_failure(self, key: str) -> None:
        now_ts = datetime.now(timezone.utc).timestamp()
        with self._lock:
            self._attempts.setdefault(key, deque()).append(now_ts)

    def reset(self, key: str) -> None:
        with self._lock:
            self._attempts.pop(key, None)


login_throttle = LoginThrottle()


# ---------------------------------------------------------------------------
# AI daily quota (per user, per tier)
# ---------------------------------------------------------------------------
TIER_DAILY_LIMITS: Dict[str, int] = {
    "free":    int(os.environ.get("AI_LIMIT_FREE",    "15")),
    "premium": int(os.environ.get("AI_LIMIT_PREMIUM", "200")),
    "pro":     int(os.environ.get("AI_LIMIT_PRO",     "0")),   # 0 => unlimited
}


def daily_bucket_key() -> str:
    """UTC-day bucket key.  Rotates at 00:00 UTC."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def quota_state(user: Dict) -> Tuple[str, int, int]:
    """Return (bucket_key, count_used_today, limit).  limit == 0 means unlimited."""
    tier = (user.get("subscription_tier") or "free").lower()
    limit = TIER_DAILY_LIMITS.get(tier, TIER_DAILY_LIMITS["free"])
    ai = user.get("ai_quota") or {}
    bucket = ai.get("bucket")
    count = int(ai.get("count") or 0)
    today = daily_bucket_key()
    if bucket != today:
        count = 0
    return today, count, limit
