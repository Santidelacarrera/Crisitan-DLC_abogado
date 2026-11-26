"""Archiva filas antiguas de audit_logs en un archivo cifrado y solo entonces las borra de la base.

El plazo lo decide el estudio (obligaciones legales y de secreto profesional): este script no se programa solo.
Necesita MIGRATION_DATABASE_URL (propietario del esquema): el rol de la aplicacion no puede borrar auditoria.

  PYTHONPATH=. python scripts/archive_audit.py --before 2025-01-01 --out /ruta/segura            # archiva
  PYTHONPATH=. python scripts/archive_audit.py --before 2025-01-01 --out /ruta/segura --dry-run  # solo cuenta
  PYTHONPATH=. python scripts/archive_audit.py --restore /ruta/segura/audit-....jsonl.gz.enc      # devuelve filas

El archivo se cifra con FILE_KEY: guardarlo con el respaldo de claves, o no podra leerse. Rotar FILE_KEY no lo recifra.
"""
import argparse
import gzip
import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from app.core.config import settings
from app.core.crypto import cipher

MIN_AGE_DAYS = 365
COLUMNS = ("id", "organization_id", "actor_id", "action", "entity", "entity_id", "detail", "ip", "created_at")


def owner_connection():
    if not settings.migration_database_url:
        raise SystemExit("Define MIGRATION_DATABASE_URL (propietario del esquema).")
    return create_engine(settings.migration_database_url).begin()


def read_archive(path: Path) -> list[dict]:
    raw = gzip.decompress(cipher().decrypt(path.read_bytes()))
    return [json.loads(line) for line in raw.decode().splitlines()]


def _record(conn: Connection, action: str, detail: dict) -> None:
    conn.execute(text("INSERT INTO audit_logs (action, entity, detail, created_at) "
                      "VALUES (:action, 'audit_logs', CAST(:detail AS jsonb), now())"),
                 {"action": action, "detail": json.dumps(detail)})


def archive(before: date, out_dir: Path, dry_run: bool = False, today: date | None = None) -> dict:
    if before > (today or date.today()) - timedelta(days=MIN_AGE_DAYS):
        raise ValueError(f"El corte debe tener al menos {MIN_AGE_DAYS} dias de antiguedad.")
    cutoff = datetime.combine(before, datetime.min.time(), tzinfo=timezone.utc)
    with owner_connection() as conn:
        # shortcut: el archivo se arma en memoria (~300 bytes por fila); con decenas de millones, archivar por tramos de fecha.
        rows = [dict(r._mapping) for r in conn.execute(
            text(f"SELECT {', '.join(COLUMNS)} FROM audit_logs WHERE created_at < :cutoff ORDER BY id FOR UPDATE"),
            {"cutoff": cutoff})]
        if not rows or dry_run:
            return {"rows": len(rows), "file": None}
        lines = "\n".join(json.dumps(r, default=lambda v: v.isoformat(), ensure_ascii=False) for r in rows)
        token = cipher().encrypt(gzip.compress(lines.encode()))
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"audit-{before.isoformat()}-{rows[0]['id']}-{rows[-1]['id']}.jsonl.gz.enc"
        path.write_bytes(token)
        # Se borra solo lo que el archivo escrito demuestra contener: si la relectura no coincide, no se toca la base.
        ids = [r["id"] for r in rows]
        if [r["id"] for r in read_archive(path)] != ids:
            raise RuntimeError(f"El archivo {path} no coincide con lo exportado: no se borro nada.")
        deleted = conn.execute(text("DELETE FROM audit_logs WHERE id = ANY(:ids)"), {"ids": ids}).rowcount
        if deleted != len(ids):
            raise RuntimeError("La cantidad borrada no coincide con la exportada: se revierte.")
        detail = {"before": before.isoformat(), "rows": len(ids), "first_id": ids[0], "last_id": ids[-1],
                  "file": path.name, "sha256": hashlib.sha256(token).hexdigest()}
        _record(conn, "audit.archived", detail)
        return {"rows": len(ids), "file": str(path)}


def restore(path: Path) -> int:
    rows = read_archive(path)
    with owner_connection() as conn:
        inserted = 0
        for r in rows:
            r = {**r, "detail": json.dumps(r["detail"]) if r["detail"] is not None else None}
            inserted += conn.execute(text(
                f"INSERT INTO audit_logs ({', '.join(COLUMNS)}) VALUES (:id, :organization_id, :actor_id, :action, "
                ":entity, :entity_id, CAST(:detail AS jsonb), :ip, CAST(:created_at AS timestamptz)) "
                "ON CONFLICT (id) DO NOTHING"), r).rowcount
        _record(conn, "audit.restored", {"file": path.name, "rows": inserted})
        return inserted


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--before", type=date.fromisoformat)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--restore", type=Path)
    args = parser.parse_args()
    if args.restore:
        print({"restored": restore(args.restore)})
        return 0
    if not (args.before and args.out):
        parser.error("--before y --out son obligatorios para archivar")
    print(archive(args.before, args.out, args.dry_run))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
