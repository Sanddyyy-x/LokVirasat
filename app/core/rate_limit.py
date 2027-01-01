from __future__ import annotations

import time
from collections import defaultdict, deque
from fastapi import HTTPException, Request, status

_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def rate_limit(scope: str, *, max_requests: int, window_seconds: int):
    async def _dependency(request: Request) -> None:
        now = time.monotonic()
        key = f"{scope}:{_client_ip(request)}"
        bucket = _BUCKETS[key]

        cutoff = now - window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= max_requests:
            retry_after = max(1, int(window_seconds - (now - bucket[0])))
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded for {scope}. Try again in {retry_after}s.",
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)

    return _dependency
