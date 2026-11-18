"""Mide el costo por peticion dentro de la aplicacion (sin red) y muestra donde se va el tiempo.

Uso (con DATABASE_URL apuntando a una base con datos de prueba, por ejemplo orbit_load):
    python scripts/profile_requests.py abogado@carga.cl 'clave' /api/v1/dashboard [repeticiones]
"""
import cProfile
import pstats
import sys
import time

from fastapi.testclient import TestClient

from sqlalchemy import event

from app.core.db import engine
from app.main import app

email, password, path = sys.argv[1:4]
repeat = int(sys.argv[4]) if len(sys.argv) > 4 else 200

queries = {"n": 0, "seconds": 0.0, "started": 0.0}


@event.listens_for(engine, "before_cursor_execute")
def _before(conn, cursor, statement, parameters, context, executemany):
    queries["started"] = time.perf_counter()


@event.listens_for(engine, "after_cursor_execute")
def _after(conn, cursor, statement, parameters, context, executemany):
    queries["n"] += 1
    queries["seconds"] += time.perf_counter() - queries["started"]


client = TestClient(app)
login = client.post("/api/v1/auth/login", json={"email": email, "password": password})
login.raise_for_status()
client.headers["x-csrf-token"] = client.cookies["orbit_csrf"]
client.get(path)  # calienta caches de SQLAlchemy y de importacion

started = time.perf_counter()
for _ in range(repeat):
    client.get(path).raise_for_status()
per_request = (time.perf_counter() - started) / repeat * 1000
print(f"{path}: {per_request:.1f} ms por peticion (secuencial, en proceso, {repeat} repeticiones)")
print(f"consultas SQL por peticion: {queries['n'] / (repeat + 1):.1f}; tiempo en la base: {queries['seconds'] / (repeat + 1) * 1000:.1f} ms")

profiler = cProfile.Profile()
profiler.enable()
for _ in range(50):
    client.get(path)
profiler.disable()
stats = pstats.Stats(profiler)
stats.sort_stats("tottime").print_stats(12)
