from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol


@dataclass(frozen=True)
class ExternalMovement:
    occurred_on: date
    description: str


@dataclass(frozen=True)
class ExternalCase:
    observed_at: datetime
    state: str | None
    caratula: str | None
    movements: list[ExternalMovement]
    source_ref: str | None = None


class JudicialProvider(Protocol):
    # Solo lectura por diseno: la interfaz no expone ninguna operacion de escritura hacia el tribunal.
    name: str
    source_kind: str


# Estado real de cada via investigada (ver docs/JUDICIAL_INTEGRATION.md). Ninguna fuente automatica esta habilitada.
PROVIDER_STATUS = {
    "manual_import": {
        "source_kind": "manual", "available": True,
        "detail": "El abogado consulta la Oficina Judicial Virtual y registra lo observado en ORBIT.",
    },
    "official_api": {
        "source_kind": "official", "available": False,
        "detail": "No hay API oficial documentada; requiere convenio con la Corporacion Administrativa.",
    },
    "third_party": {
        "source_kind": "third_party", "available": False,
        "detail": "Sin proveedor autorizado contratado.",
    },
}
