import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.net import client_ip

# En memoria y por proceso: suficiente para un solo nodo; con varios workers debe moverse a Redis.
_hits: dict[str, deque[float]] = defaultdict(deque)


def limit(key_prefix: str, max_hits: int, window_seconds: int):
    def check(request: Request) -> None:
        key = f"{key_prefix}:{client_ip(request) or 'unknown'}"
        now = time.monotonic()
        bucket = _hits[key]
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()
        if len(bucket) >= max_hits:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "rate_limited")
        bucket.append(now)

    return check


def reset() -> None:
    _hits.clear()
