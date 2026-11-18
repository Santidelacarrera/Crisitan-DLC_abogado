from cryptography.fernet import Fernet, MultiFernet

from app.core.config import settings


def cipher() -> MultiFernet:
    """Cifra siempre con FILE_KEY y descifra tambien con las claves de FILE_KEY_PREVIOUS (rotacion en curso)."""
    keys = [settings.file_key, *settings.previous_file_keys]
    return MultiFernet([Fernet(k.encode()) for k in keys])


def only_primary_cipher() -> Fernet:
    return Fernet(settings.file_key.encode())
