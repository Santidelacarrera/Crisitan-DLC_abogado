"""Genera docs/DATABASE.md con un diagrama ER (Mermaid) a partir de los modelos SQLAlchemy.

Uso (desde backend/, con SECRET_KEY y FILE_KEY definidos): python scripts/er_diagram.py
"""
from pathlib import Path

from app.core.db import Base
from app.modules.assistant import models as _assistant  # noqa: F401
from app.modules.audit import models as _audit  # noqa: F401
from app.modules.calendar import models as _calendar  # noqa: F401
from app.modules.cases import models as _cases  # noqa: F401
from app.modules.clients import models as _clients  # noqa: F401
from app.modules.documents import models as _documents  # noqa: F401
from app.modules.identity import models as _identity  # noqa: F401
from app.modules.judicial import models as _judicial  # noqa: F401
from app.modules.whatsapp import models as _whatsapp  # noqa: F401


def mermaid() -> str:
    lines = ["erDiagram"]
    for table in sorted(Base.metadata.sorted_tables, key=lambda t: t.name):
        lines.append(f"    {table.name} {{")
        for col in table.columns:
            kind = str(col.type).split("(")[0].replace(" ", "_") or "unknown"
            marks = " PK" if col.primary_key else (" FK" if col.foreign_keys else "")
            lines.append(f"        {kind} {col.name}{marks}")
        lines.append("    }")
    for table in sorted(Base.metadata.sorted_tables, key=lambda t: t.name):
        for fk in table.foreign_keys:
            lines.append(f"    {fk.column.table.name} ||--o{{ {table.name} : \"{fk.parent.name}\"")
    return "\n".join(lines)


HEADER = """# Base de datos

Diagrama generado desde los modelos con `python scripts/er_diagram.py`; no editar a mano.
Las migraciones estan en `backend/migrations/versions`. Toda tabla de negocio lleva `organization_id` (o hereda de su tabla padre)
y esta protegida con Row Level Security (migracion 0008): sin organizacion fijada en la transaccion no se ve ninguna fila.
Ademas, la aplicacion filtra por organizacion y permisos. Las unicas tablas sin RLS son `permissions` y `alembic_version`.

Decisiones relevantes:
- `document_chunks.tsv` es una columna generada (`to_tsvector('spanish', text)`) con indice GIN: la busqueda es textual.
  No hay tabla de embeddings todavia (requiere un proveedor de embeddings).
- `case_access` habilita expedientes restringidos; `audit_logs` es solo de insercion desde la aplicacion.
- Los secretos (MFA) se guardan cifrados; no hay tabla de credenciales judiciales porque no existe una integracion que las requiera.

```mermaid
"""

if __name__ == "__main__":
    out = Path(__file__).resolve().parents[2] / "docs" / "DATABASE.md"
    out.write_text(HEADER + mermaid() + "\n```\n", encoding="utf-8")
    print(f"escrito {out}")
