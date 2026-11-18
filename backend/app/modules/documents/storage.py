from pathlib import Path

from cryptography.fernet import Fernet

from app.core.config import settings


class EncryptedFileStorage:
    # Interfaz minima compatible con S3 (put/get por clave); el adaptador S3 reemplaza esta clase en despliegue.
    def __init__(self) -> None:
        self.root = Path(settings.storage_dir)
        self.fernet = Fernet(settings.file_key.encode())

    def put(self, key: str, data: bytes) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.fernet.encrypt(data))

    def get(self, key: str) -> bytes:
        return self.fernet.decrypt((self.root / key).read_bytes())


storage = EncryptedFileStorage()
