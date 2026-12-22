"""Simple thread-safe in-memory sliding-window rate limiter."""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.config import settings


class SlidingWindowRateLimiter:
    """Per-key sliding window rate limiter for abuse protection."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Rate limit exceeded. Please retry shortly.",
                )
            bucket.append(now)


eval_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.eval_rate_limit_per_minute,
    window_seconds=60,
)

chat_rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.chat_rate_limit_per_minute,
    window_seconds=60,
)


def enforce_eval_rate_limit(request: Request) -> None:
    """FastAPI dependency enforcing rate limit on POST /api/eval/token."""
    client_ip = request.client.host if request.client else "unknown"
    eval_rate_limiter.check(client_ip)


def enforce_chat_rate_limit(request: Request) -> None:
    """FastAPI dependency protecting Gemini API quota on POST /api/chat/stream."""
    client_ip = request.client.host if request.client else "unknown"
    chat_rate_limiter.check(client_ip)
