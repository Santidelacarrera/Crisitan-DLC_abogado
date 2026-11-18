"""Prueba de carga contra una instancia aislada (NUNCA contra produccion: crea datos).

Prepara una base dedicada, levanta la API apuntando a ella y ejecuta:
    python scripts/loadtest.py --base-url http://localhost:8200 --email abogado@carga.cl --password '...' \\
        --concurrency 20 --duration 20 --seed 300
La contrasena y el correo son de la organizacion de prueba que crea --bootstrap (si no existe).
Mezcla de trafico aproximada de una jornada: 45 % panel, 20 % listado de expedientes, 15 % busqueda de documentos,
10 % agenda, 5 % cliente nuevo, 5 % expediente nuevo.
"""
import argparse
import asyncio
import random
import statistics
import time
from collections import defaultdict

import httpx

SEARCH_TERMS = ["pagare", "arriendo", "indemnizacion", "alimentos", "peritaje", "demanda", "audiencia", "contrato"]


async def login(base: str, email: str, password: str, bootstrap: bool) -> httpx.Cookies:
    async with httpx.AsyncClient(base_url=base, timeout=30) as c:
        if bootstrap:
            await c.post("/api/v1/auth/bootstrap", json={"organization_name": "Carga", "email": email,
                                                         "full_name": "Usuario de carga", "password": password})
        r = await c.post("/api/v1/auth/login", json={"email": email, "password": password})
        r.raise_for_status()
        return c.cookies


async def seed(base: str, cookies: httpx.Cookies, count: int) -> None:
    async with httpx.AsyncClient(base_url=base, cookies=cookies, timeout=30,
                                 headers={"x-csrf-token": cookies.get("orbit_csrf", "")}) as c:
        existing = (await c.get("/api/v1/cases?limit=1")).json()["total"]
        for i in range(max(0, count - existing)):
            client = (await c.post("/api/v1/clients", json={"name": f"Cliente de carga {existing + i}"})).json()
            await c.post("/api/v1/cases", json={"name": f"Causa de carga {existing + i}", "client_id": client["id"],
                                                 "materia": random.choice(["civil", "familia", "laboral"]),
                                                 "admin_state": "active", "rol": f"C-{existing + i}-2025"})


async def worker(base: str, cookies: httpx.Cookies, stop_at: float, results: dict, errors: dict, case_ids: list[int], only: str | None = None) -> None:
    csrf = cookies.get("orbit_csrf", "")
    actions = [
        (45, "GET /dashboard", lambda c: c.get("/api/v1/dashboard")),
        (20, "GET /cases?q=", lambda c: c.get("/api/v1/cases", params={"q": f"Causa de carga {random.randint(0, 99)}", "limit": 20})),
        (15, "GET /search", lambda c: c.get("/api/v1/search", params={"q": random.choice(SEARCH_TERMS)})),
        (10, "GET /events", lambda c: c.get("/api/v1/events")),
        (5, "POST /clients", lambda c: c.post("/api/v1/clients", json={"name": f"Cliente nuevo {random.random()}"})),
        (5, "POST /cases", lambda c: c.post("/api/v1/cases", json={"name": f"Causa nueva {random.random()}", "client_id": random.choice(case_ids)})),
    ]
    if only:
        actions = [a for a in actions if only in a[1]]
    weights = [a[0] for a in actions]
    async with httpx.AsyncClient(base_url=base, cookies=cookies, timeout=30, headers={"x-csrf-token": csrf}) as c:
        while time.perf_counter() < stop_at:
            _, name, call = random.choices(actions, weights)[0]
            started = time.perf_counter()
            try:
                response = await call(c)
                ok = response.status_code < 400
            except httpx.HTTPError:
                ok = False
            results[name].append((time.perf_counter() - started) * 1000)
            if not ok:
                errors[name] += 1


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(len(ordered) * p))]


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--duration", type=int, default=20)
    parser.add_argument("--seed", type=int, default=300)
    parser.add_argument("--only", help="solo las acciones cuyo nombre contenga este texto (ej. POST)")
    parser.add_argument("--bootstrap", action="store_true", help="crea la organizacion de prueba si no existe")
    args = parser.parse_args()

    cookies = await login(args.base_url, args.email, args.password, args.bootstrap)
    await seed(args.base_url, cookies, args.seed)
    async with httpx.AsyncClient(base_url=args.base_url, cookies=cookies) as c:
        client_ids = [1]
        client_ids = [item["id"] for item in (await c.get("/api/v1/clients?limit=50")).json()["items"]] or client_ids

    results: dict[str, list[float]] = defaultdict(list)
    errors: dict[str, int] = defaultdict(int)
    started = time.perf_counter()
    stop_at = started + args.duration
    await asyncio.gather(*[worker(args.base_url, cookies, stop_at, results, errors, client_ids, args.only) for _ in range(args.concurrency)])
    elapsed = time.perf_counter() - started

    total = sum(len(v) for v in results.values())
    print(f"concurrencia={args.concurrency} duracion={elapsed:.0f}s peticiones={total} rps={total / elapsed:.0f} errores={sum(errors.values())}")
    print(f"{'endpoint':<18}{'n':>7}{'err':>5}{'p50 ms':>9}{'p95 ms':>9}{'p99 ms':>9}")
    for name in sorted(results):
        v = results[name]
        print(f"{name:<18}{len(v):>7}{errors[name]:>5}{statistics.median(v):>9.0f}{percentile(v, .95):>9.0f}{percentile(v, .99):>9.0f}")


if __name__ == "__main__":
    asyncio.run(main())
