"""Recifra archivos, secretos MFA e historial de WhatsApp con la clave nueva.

Procedimiento:
  1. Genera una clave nueva y define FILE_KEY=<nueva> y FILE_KEY_PREVIOUS=<anterior>.
  2. Haz un respaldo (infra/backup/backup.sh). Ejecuta este script (desde backend/):
       PYTHONPATH=. python scripts/rotate_file_key.py            # rota
       PYTHONPATH=. python scripts/rotate_file_key.py --dry-run  # solo cuenta
  3. Cuando el script confirme que todo se abre solo con la clave nueva, quita FILE_KEY_PREVIOUS.
Es idempotente: puede repetirse si se interrumpe.
"""
import sys

from cryptography.fernet import InvalidToken
from sqlalchemy import select

from app.core.crypto import cipher, only_primary_cipher
from app.core.db import system_session
from app.modules.documents.storage import storage
from app.modules.identity.models import User
from app.modules.whatsapp.models import WhatsAppMessage


def needs_rotation(token: bytes) -> bool:
    try:
        only_primary_cipher().decrypt(token)
        return False
    except InvalidToken:
        return True


def rotate(dry_run: bool = False) -> dict[str, int]:
    stats = {"files_rotated": 0, "files_current": 0, "mfa_rotated": 0, "mfa_current": 0, "whatsapp_rotated": 0,
             "whatsapp_current": 0, "unreadable": 0}
    for key in storage.keys():
        if key.endswith(".rotating"):
            continue
        token = storage.raw(key)
        if not needs_rotation(token):
            stats["files_current"] += 1
            continue
        try:
            new_token = cipher().rotate(token)
        except InvalidToken:
            stats["unreadable"] += 1
            continue
        if not dry_run:
            storage.replace_raw(key, new_token)
        stats["files_rotated"] += 1

    with system_session() as db:
        for user in db.scalars(select(User).where(User.mfa_secret_enc.is_not(None))).unique():
            token = user.mfa_secret_enc.encode()
            if not needs_rotation(token):
                stats["mfa_current"] += 1
                continue
            try:
                rotated = cipher().rotate(token).decode()
            except InvalidToken:
                stats["unreadable"] += 1
                continue
            if not dry_run:
                user.mfa_secret_enc = rotated
            stats["mfa_rotated"] += 1
        for message in db.scalars(select(WhatsAppMessage)):
            token = message.body_enc.encode()
            if not needs_rotation(token):
                stats["whatsapp_current"] += 1
                continue
            try:
                rotated = cipher().rotate(token).decode()
            except InvalidToken:
                stats["unreadable"] += 1
                continue
            if not dry_run:
                message.body_enc = rotated
            stats["whatsapp_rotated"] += 1
        if not dry_run:
            db.commit()
    return stats


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    stats = rotate(dry_run)
    print(stats)
    if stats["unreadable"]:
        print("Hay elementos que ninguna clave configurada abre: NO quites FILE_KEY_PREVIOUS y revisa FILE_KEY.")
        return 1
    if not dry_run:
        print("Todo se abre solo con FILE_KEY: ya puedes quitar FILE_KEY_PREVIOUS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
