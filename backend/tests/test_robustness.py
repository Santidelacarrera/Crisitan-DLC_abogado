"""Entradas malformadas en todas las rutas: deben responder 4xx, nunca 500 (un 500 oculta el motivo y llena las alertas)."""
import re

import pytest
from fastapi.testclient import TestClient

from scripts.api_doc import iter_routes
from tests.conftest import bootstrap, login

HUGE_ID = str(2**63)
PATH_PARAM = re.compile(r"{[^}]+}")
BAD_QUERY = {"limit": "-1", "offset": "-1", "q": "' or 1=1 --\x00", "case_id": HUGE_ID, "days": "-999999",
             "start": "no-es-fecha", "end": "2026-13-45", "rating": "99"}
SKIP = {"/api/v1/auth/logout"}


def routes(method: str) -> list[str]:
    return sorted({prefix + r.path for prefix, r in iter_routes() if method in r.methods and prefix + r.path not in SKIP})


def test_every_route_is_exercised():
    assert len(routes("GET")) > 30 and len(routes("POST")) > 20


@pytest.fixture
def lawyer(client: TestClient) -> TestClient:
    bootstrap(client)
    login(client)
    client.raise_server_exceptions = False
    return client


@pytest.mark.parametrize("path", routes("GET"))
def test_get_with_out_of_range_ids_and_bad_query_is_not_a_server_error(lawyer, path):
    response = lawyer.get(PATH_PARAM.sub(HUGE_ID, path), params=BAD_QUERY)
    assert response.status_code < 500, response.text


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_writes_with_out_of_range_ids_or_garbage_bodies_are_not_server_errors(lawyer, method):
    failures = []
    for path in routes(method):
        url = PATH_PARAM.sub(HUGE_ID, path)
        for body in ({"x": 1}, [1, 2], {"case_id": HUGE_ID, "id": -1, "name": "a" * 100_000}):
            response = lawyer.request(method, url, json=body)
            if response.status_code >= 500:
                failures.append(f"{method} {path} {str(body)[:40]} -> {response.status_code}")
    assert not failures, "\n".join(failures)
