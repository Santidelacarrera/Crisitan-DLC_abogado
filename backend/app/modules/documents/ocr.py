import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from app.core.config import settings

OCR_DPI = 200
# Una pagina de tamano absurdo a 200 DPI produce una imagen de gigabytes: se reduce la escala hasta este lado maximo.
MAX_SIDE_PX = 5000
OCR_TIMEOUT_SECONDS = 90
LOW_QUALITY_CONFIDENCE = 60.0
MIN_ORIENTATION_CONFIDENCE = 1.5


@dataclass
class OcrResult:
    pages: list[str]
    from_ocr: set[int] = field(default_factory=set)
    confidence: dict[int, float | None] = field(default_factory=dict)
    rotated: dict[int, int] = field(default_factory=dict)
    skipped: list[int] = field(default_factory=list)

    @property
    def unreadable(self) -> list[int]:
        return sorted(p for p in self.from_ocr if not self.pages[p - 1].strip())

    @property
    def low_quality(self) -> list[int]:
        return sorted(p for p, c in self.confidence.items() if c is not None and c < LOW_QUALITY_CONFIDENCE)


def available() -> bool:
    return shutil.which("tesseract") is not None


def _run(image: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["tesseract", str(image), "stdout", *args], capture_output=True,
                          timeout=OCR_TIMEOUT_SECONDS)


def detect_rotation(png: bytes) -> int:
    """Grados (0, 90, 180, 270) que hay que girar la imagen para dejarla derecha; 0 si el detector no esta seguro."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "page.png"
        path.write_bytes(png)
        result = _run(path, "--psm", "0", "-l", "osd")
    if result.returncode != 0:  # con poco texto el detector falla: se asume derecha
        return 0
    text = result.stdout.decode("utf-8", errors="replace")
    angle = re.search(r"Rotate:\s*(\d+)", text)
    confidence = re.search(r"Orientation confidence:\s*([\d.]+)", text)
    if not angle or not confidence or float(confidence.group(1)) < MIN_ORIENTATION_CONFIDENCE:
        return 0
    return int(angle.group(1)) % 360


def recognize(png: bytes) -> tuple[str, float | None]:
    """Texto reconocido y confianza media por palabra (0-100) segun Tesseract."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "page.png"
        path.write_bytes(png)
        result = _run(path, "-l", settings.ocr_lang, "tsv")
    if result.returncode != 0:
        raise RuntimeError("tesseract_failed")
    lines: dict[tuple[str, str, str], list[str]] = {}
    scores: list[float] = []
    for row in result.stdout.decode("utf-8", errors="replace").splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or cols[0] != "5" or not cols[11].strip():
            continue
        confidence = float(cols[10])
        if confidence < 0:
            continue
        scores.append(confidence)
        lines.setdefault((cols[2], cols[3], cols[4]), []).append(cols[11].strip())
    text = "\n".join(" ".join(words) for words in lines.values())
    return text, (sum(scores) / len(scores) if scores else None)


def _render(page: pymupdf.Page, rotation: int = 0) -> bytes:
    scale = min(OCR_DPI / 72, MAX_SIDE_PX / max(page.rect.width, page.rect.height, 1))
    matrix = pymupdf.Matrix(scale, scale).prerotate(rotation)
    return page.get_pixmap(matrix=matrix).tobytes("png")


def _ocr_page(page: pymupdf.Page, result: OcrResult, number: int) -> str:
    rotation = detect_rotation(_render(page))
    if rotation:
        result.rotated[number] = rotation
    text, confidence = recognize(_render(page, rotation))
    result.confidence[number] = confidence
    result.from_ocr.add(number)
    return text


def fill_missing_pages(data: bytes, mime: str, pages: list[str]) -> OcrResult:
    """Aplica OCR solo a las paginas sin texto, corrigiendo la orientacion y midiendo la confianza."""
    result = OcrResult(pages=list(pages))
    if mime == "application/pdf":
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            for index, text in enumerate(pages):
                if text:
                    continue
                # Con un solo worker, un escaneo de cientos de paginas detendria la cola de todo el estudio.
                if len(result.from_ocr) >= settings.ocr_max_pages:
                    result.skipped.append(index + 1)
                    continue
                result.pages[index] = _ocr_page(pdf[index], result, index + 1)
    elif mime.startswith("image/"):
        with pymupdf.open(stream=data, filetype=mime.split("/")[1]) as image:
            result.pages = [_ocr_page(image[0], result, 1)]
    return result
