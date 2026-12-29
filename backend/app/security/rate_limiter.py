import os
import threading
import time
from collections import defaultdict, deque
from fastapi import HTTPException, Request, status

_LOCK = threading.Lock()
_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def rate_limit(max_requests: int, window_seconds: int = 60, scope: str = "default"):
    """FastAPI dependency enforcing an in-memory sliding-window rate limit per client IP."""

    def _dependency(request: Request) -> None:
        if os.getenv("DISABLE_RATE_LIMIT", "0") == "1":
            return

        client_ip = request.client.host if request.client else "unknown"
        key = f"{scope}:{client_ip}"
        now = time.monotonic()
        cutoff = now - window_seconds

        with _LOCK:
            q = _BUCKETS[key]
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded ({max_requests} requests per {window_seconds}s). Please wait and try again.",
                )
            q.append(now)

    return _dependency
