"""Genera docs/API.md desde las rutas reales, con el permiso que exige cada una.

Uso (desde backend/, con SECRET_KEY y FILE_KEY definidos): PYTHONPATH=. python scripts/api_doc.py
"""
from pathlib import Path

from fastapi.routing import APIRoute

from app.main import app

HEADER = """# API

Generado con `python scripts/api_doc.py`; no editar a mano (una prueba falla si queda desactualizado).
Documentacion interactiva: `/api/docs`. Todas las rutas `/api/v1` usan cookie de sesion HttpOnly; las que modifican
datos exigen ademas el encabezado `x-csrf-token` con el valor de la cookie `orbit_csrf`.

"Sesion" significa usuario autenticado sin permiso adicional; "Publica" no requiere sesion. El permiso se aplica
ademas del aislamiento por organizacion y, cuando corresponde, por expediente.

| Metodo | Ruta | Acceso |
|---|---|---|
"""


def required_permission(route: APIRoute) -> str:
    def walk(dependant):
        for sub in dependant.dependencies:
            call = sub.call
            if getattr(call, "__qualname__", "").startswith("require.<locals>"):
                return call.__closure__[0].cell_contents
            found = walk(sub)
            if found:
                return found
        return None

    permission = walk(route.dependant)
    if permission:
        return f"`{permission}`"
    names = {getattr(s.call, "__name__", "") for s in route.dependant.dependencies}
    return "Sesion" if "current_user" in names else "Publica"


def iter_routes():
    # Desde FastAPI 0.16x los routers incluidos quedan envueltos con su prefijo en lugar de aplanarse.
    for entry in app.routes:
        if isinstance(entry, APIRoute):
            yield "", entry
        elif hasattr(entry, "original_router"):
            for route in entry.original_router.routes:
                if isinstance(route, APIRoute):
                    yield entry.include_context.prefix, route


def render() -> str:
    rows = []
    for prefix, route in iter_routes():
        if not route.include_in_schema:
            continue
        for method in sorted(route.methods - {"HEAD", "OPTIONS"}):
            rows.append((prefix + route.path, method, required_permission(route)))
    rows.sort()
    return HEADER + "\n".join(f"| {m} | `{p}` | {a} |" for p, m, a in rows) + "\n"


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[2] / "docs" / "API.md"
    out.write_text(render(), encoding="utf-8")
    print(f"escrito {out}")
