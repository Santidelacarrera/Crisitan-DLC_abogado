from datetime import date
from pathlib import Path

import pytest
from cryptography.fernet import InvalidToken
from sqlalchemy import text

from scripts.archive_audit import archive, read_archive, restore
from tests.conftest import admin_engine, bootstrap, login

TODAY = date(2026, 11, 26)


def insert_old_rows(n: int, created_at: str = "2024-03-01") -> None:
    with admin_engine.begin() as conn:
        for i in range(n):
            conn.execute(text("INSERT INTO audit_logs (action, entity, detail, ip, created_at) "
                              "VALUES ('case.viewed', 'case', CAST(:d AS jsonb), '10.0.0.1', :ts)"),
                         {"d": f'{{"n": {i}, "nota": "año"}}', "ts": created_at})


def actions() -> list[str]:
    with admin_engine.connect() as conn:
        return [r[0] for r in conn.execute(text("SELECT action FROM audit_logs ORDER BY id"))]


def test_archive_exports_verifies_deletes_and_leaves_a_trace(client, tmp_path):
    bootstrap(client)
    login(client)
    recent = len(actions())
    insert_old_rows(3)

    result = archive(date(2025, 1, 1), tmp_path, today=TODAY)

    assert result["rows"] == 3
    path = Path(result["file"])
    rows = read_archive(path)
    assert [r["detail"]["n"] for r in rows] == [0, 1, 2] and rows[0]["detail"]["nota"] == "año"
    remaining = actions()
    assert len(remaining) == recent + 1 and remaining[-1] == "audit.archived"

    assert restore(path) == 3
    assert actions().count("case.viewed") == 3 and actions()[-1] == "audit.restored"
    # Restaurar dos veces no duplica filas.
    assert restore(path) == 0


def test_dry_run_and_recent_cutoff_change_nothing(client, tmp_path):
    insert_old_rows(2)
    assert archive(date(2025, 1, 1), tmp_path, dry_run=True, today=TODAY) == {"rows": 2, "file": None}
    with pytest.raises(ValueError):
        archive(date(2026, 6, 1), tmp_path, today=TODAY)
    assert actions() == ["case.viewed", "case.viewed"]
    assert not any(tmp_path.iterdir())


def test_an_altered_archive_is_rejected(client, tmp_path):
    insert_old_rows(1)
    path = Path(archive(date(2025, 1, 1), tmp_path, today=TODAY)["file"])
    data = bytearray(path.read_bytes())
    data[40] ^= 1
    path.write_bytes(bytes(data))
    with pytest.raises(InvalidToken):
        restore(path)


def test_the_application_role_cannot_delete_audit_rows(client):
    from app.core.db import system_session

    insert_old_rows(1)
    with system_session() as db:
        assert db.execute(text("DELETE FROM audit_logs")).rowcount == 0
    assert actions() == ["case.viewed"]
