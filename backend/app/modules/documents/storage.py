import os
from pathlib import Path

from app.core.config import settings
from app.core.crypto import cipher


class EncryptedFileStorage:
    # Interfaz minima compatible con S3 (put/get por clave); el adaptador S3 reemplaza esta clase en despliegue.
    @property
    def root(self) -> Path:
        return Path(settings.storage_dir)

    def put(self, key: str, data: bytes) -> None:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(cipher().encrypt(data))

    def get(self, key: str) -> bytes:
        return cipher().decrypt((self.root / key).read_bytes())

    def delete(self, key: str) -> None:
        (self.root / key).unlink(missing_ok=True)

    def keys(self) -> list[str]:
        return [p.relative_to(self.root).as_posix() for p in sorted(self.root.rglob("*")) if p.is_file()]

    def replace_raw(self, key: str, token: bytes) -> None:
        # Escritura atomica: un corte a mitad de rotacion no deja un archivo a medio escribir.
        path = self.root / key
        tmp = path.with_suffix(path.suffix + ".rotating")
        tmp.write_bytes(token)
        os.replace(tmp, path)

    def raw(self, key: str) -> bytes:
        return (self.root / key).read_bytes()


storage = EncryptedFileStorage()
