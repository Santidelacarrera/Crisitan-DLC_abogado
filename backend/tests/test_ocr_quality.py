import io
import random

import pymupdf
import pytest

from app.modules.documents import ocr
from tests.conftest import bootstrap, login
from tests.test_documents import upload

pytestmark = pytest.mark.skipif(not ocr.available(), reason="tesseract no esta instalado en este entorno")

PIL = pytest.importorskip("PIL.Image")
from PIL import Image, ImageFilter  # noqa: E402

LINES = [
    "Santiago, 5 de junio de 2025",
    "ROL: C-4321-2025",
    "Se ordena notificar a la parte demandada",
    "y acompanar los antecedentes del caso",
]


def page_png(font_size: int = 22) -> bytes:
    pdf = pymupdf.open()
    page = pdf.new_page()
    for i, line in enumerate(LINES):
        page.insert_text((60, 100 + i * 45), line, fontsize=font_size)
    return page.get_pixmap(dpi=170).tobytes("png")


def transform(png: bytes, fn) -> bytes:
    image = fn(Image.open(io.BytesIO(png)).convert("L"))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def degrade(radius: float, noise_divisor: int):
    def apply(image):
        rng = random.Random(7)
        image = image.filter(ImageFilter.GaussianBlur(radius=radius))
        pixels = image.load()
        for _ in range(image.width * image.height // noise_divisor):
            x, y = rng.randrange(image.width), rng.randrange(image.height)
            pixels[x, y] = rng.randrange(256)
        return image

    return apply


garbled = degrade(1.0, 50)      # texto mezclado, confianza media ~50


def unreadable(image):
    # Una foto sin luz: Tesseract no reconoce nada y lo descarta rapido (el ruido denso puede tardar mas de un minuto).
    return Image.new("L", image.size, 25)


@pytest.fixture
def lawyer(client):
    bootstrap(client)
    login(client)
    return client


def read(c, png: bytes):
    doc_id = upload(c, png, "escaneo.png").json()["id"]
    doc = c.get(f"/api/v1/documents/{doc_id}").json()
    return doc, {e["field"]: e for e in doc["extractions"]}


def test_clean_scan_is_read_with_high_confidence_and_no_warnings(lawyer):
    result = ocr.fill_missing_pages(page_png(), "image/png", [""])
    assert result.confidence[1] > 80 and not result.low_quality and not result.rotated
    doc, ex = read(lawyer, page_png())
    assert ex["rol"]["value"] == "C-4321-2025"
    assert "calidad baja" not in doc["status_detail"] and "orientacion" not in doc["status_detail"]


@pytest.mark.parametrize("degrees", [90, 180, 270])
def test_rotated_scans_are_straightened_before_reading(lawyer, degrees):
    rotated = transform(page_png(), lambda im: im.rotate(degrees, expand=True))
    result = ocr.fill_missing_pages(rotated, "image/png", [""])
    assert result.rotated.get(1), f"no detecto la rotacion de {degrees} grados"
    doc, ex = read(lawyer, rotated)
    assert ex["rol"]["value"] == "C-4321-2025", doc["status_detail"]
    assert "orientacion corregida" in doc["status_detail"]


def test_garbled_scan_is_flagged_and_its_data_gets_lower_confidence_than_a_clean_one(lawyer):
    clean_doc, clean_ex = read(lawyer, page_png())
    bad_png = transform(page_png(), garbled)
    result = ocr.fill_missing_pages(bad_png, "image/png", [""])
    assert result.confidence[1] < ocr.LOW_QUALITY_CONFIDENCE and result.low_quality == [1]
    doc, ex = read(lawyer, bad_png)
    assert "calidad baja en paginas [1]" in doc["status_detail"] and doc["status"] == "needs_review"
    assert clean_ex["rol"]["confidence"] > 0.7
    assert all(e["confidence"] <= 0.6 * 0.95 for e in ex.values()), ex


def test_unreadable_scan_is_reported_instead_of_silently_accepted(lawyer):
    doc, ex = read(lawyer, transform(page_png(), unreadable))
    assert doc["status"] == "needs_ocr" and ex == {}, doc["status_detail"]
    assert "sin texto legible" in doc["status_detail"] or "ocr_sin_resultado" in doc["status_detail"]
    assert lawyer.get("/api/v1/search", params={"q": "demandada"}).json() == []


def test_text_pdfs_never_go_through_ocr_and_blank_pages_do_not_crash():
    pdf = pymupdf.open()
    pdf.new_page()
    result = ocr.fill_missing_pages(pdf.tobytes(), "application/pdf", [""])
    assert result.pages == [""] and result.confidence[1] is None
