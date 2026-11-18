import os

import pytest
import redis

from app.core import ratelimit
from app.core.config import settings
from tests.conftest import bootstrap

REDIS_URL = os.environ.get("TEST_REDIS_URL", "redis://localhost:6380/15")


def redis_available() -> bool:
    try:
        redis.Redis.from_url(REDIS_URL, socket_connect_timeout=0.5).ping()
        return True
    except redis.RedisError:
        return False


pytestmark = pytest.mark.skipif(not redis_available(), reason="Redis no disponible en este entorno")


@pytest.fixture
def with_redis(monkeypatch):
    monkeypatch.setattr(settings, "redis_url", REDIS_URL)
    ratelimit.reset()
    yield
    ratelimit.reset()


def test_counter_is_shared_between_independent_backends(with_redis):
    a, b = ratelimit.RedisBackend(REDIS_URL), ratelimit.RedisBackend(REDIS_URL)
    results = [(a if i % 2 else b).allow("login:1.2.3.4", 5, 60) for i in range(7)]
    assert results == [True] * 5 + [False] * 2
    assert a.allow("login:9.9.9.9", 5, 60) is True


def test_login_is_limited_through_redis_across_requests(client, with_redis):
    bootstrap(client)
    body = {"email": "x@a.cl", "password": "no-importa-123456"}
    # Ventana fija de 60 s: 65 peticiones (mas del doble del limite) caen como maximo en dos ventanas,
    # asi que alguna supera 30 aunque el reloj cruce el cambio de minuto durante la prueba.
    codes = [client.post("/api/v1/auth/login", json=body).status_code for _ in range(65)]
    assert codes[0] == 401 and 429 in codes
    assert set(codes) == {401, 429}
    keys = list(redis.Redis.from_url(REDIS_URL).scan_iter("orbit:rl:login:*"))
    assert 1 <= len(keys) <= 2


def test_window_counters_expire(with_redis):
    backend = ratelimit.RedisBackend(REDIS_URL)
    backend.allow("login:5.5.5.5", 5, 60)
    key = next(redis.Redis.from_url(REDIS_URL).scan_iter("orbit:rl:login:5.5.5.5:*"))
    assert 0 < redis.Redis.from_url(REDIS_URL).ttl(key) <= 120


def test_falls_back_to_local_limit_when_redis_is_down(client, monkeypatch):
    monkeypatch.setattr(settings, "redis_url", "redis://localhost:1/0")
    ratelimit.reset()
    bootstrap(client)
    body = {"email": "x@a.cl", "password": "no-importa-123456"}
    codes = [client.post("/api/v1/auth/login", json=body).status_code for _ in range(32)]
    assert codes[0] == 401 and codes[-1] == 429
