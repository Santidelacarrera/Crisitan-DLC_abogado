import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf

from app.core.config import settings

OCR_DPI = 200
OCR_TIMEOUT_SECONDS = 90


def available() -> bool:
    return shutil.which("tesseract") is not None


def _recognize(png: bytes) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "page.png"
        path.write_bytes(png)
        result = subprocess.run(
            ["tesseract", str(path), "stdout", "-l", settings.ocr_lang],
            capture_output=True, timeout=OCR_TIMEOUT_SECONDS, check=True,
        )
    return result.stdout.decode("utf-8", errors="replace").strip()


def fill_missing_pages(data: bytes, mime: str, pages: list[str]) -> tuple[list[str], set[int]]:
    """Aplica OCR solo a las paginas sin texto. Devuelve las paginas y los numeros (base 1) que vienen de OCR."""
    filled, from_ocr = list(pages), set()
    if mime == "application/pdf":
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            for index, text in enumerate(pages):
                if not text:
                    png = pdf[index].get_pixmap(dpi=OCR_DPI).tobytes("png")
                    filled[index] = _recognize(png)
                    from_ocr.add(index + 1)
    elif mime.startswith("image/"):
        with pymupdf.open(stream=data, filetype=mime.split("/")[1]) as image:
            png = image[0].get_pixmap(dpi=OCR_DPI).tobytes("png")
        filled = [_recognize(png)]
        from_ocr.add(1)
    return filled, from_ocr
