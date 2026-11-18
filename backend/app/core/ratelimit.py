import logging
import time
from collections import defaultdict, deque
from functools import lru_cache

import redis
from fastapi import HTTPException, Request, status

from app.core.config import settings
from app.core.net import client_ip

log = logging.getLogger("orbit.ratelimit")


class MemoryBackend:
    """Ventana deslizante por proceso: sirve para un solo nodo y como respaldo si Redis falla."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, max_hits: int, window_seconds: int) -> bool:
        now = time.monotonic()
        bucket = self._hits[key]
        while bucket and now - bucket[0] > window_seconds:
            bucket.popleft()
        if len(bucket) >= max_hits:
            return False
        bucket.append(now)
        return True

    def clear(self) -> None:
        self._hits.clear()


class RedisBackend:
    """Ventana fija compartida entre procesos y nodos: INCR + EXPIRE sobre una clave por ventana."""

    def __init__(self, url: str) -> None:
        self._client = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)

    def allow(self, key: str, max_hits: int, window_seconds: int) -> bool:
        window = int(time.time() // window_seconds)
        redis_key = f"orbit:rl:{key}:{window}"
        pipe = self._client.pipeline()
        pipe.incr(redis_key)
        pipe.expire(redis_key, window_seconds * 2)
        return pipe.execute()[0] <= max_hits

    def clear(self) -> None:
        for key in self._client.scan_iter("orbit:rl:*"):
            self._client.delete(key)


_memory = MemoryBackend()


@lru_cache
def _redis_backend(url: str) -> RedisBackend:
    return RedisBackend(url)


def _allow(key: str, max_hits: int, window_seconds: int) -> bool:
    if settings.redis_url:
        try:
            return _redis_backend(settings.redis_url).allow(key, max_hits, window_seconds)
        except redis.RedisError:
            # Si Redis cae no se deja el login sin proteccion ni se bloquea a todos: se usa el limite local.
            log.warning("redis_unavailable_using_local_rate_limit")
    return _memory.allow(key, max_hits, window_seconds)


def limit(key_prefix: str, max_hits: int, window_seconds: int):
    def check(request: Request) -> None:
        key = f"{key_prefix}:{client_ip(request) or 'unknown'}"
        if not _allow(key, max_hits, window_seconds):
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "rate_limited")

    return check


def reset() -> None:
    _memory.clear()
    if settings.redis_url:
        try:
            _redis_backend(settings.redis_url).clear()
        except redis.RedisError:
            pass
