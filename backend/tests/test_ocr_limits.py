import pymupdf

from app.core.config import settings
from app.modules.documents import ocr
from app.modules.documents.service import _ocr_detail


def blank_pdf(pages: int, size: tuple[float, float] = (595, 842)) -> bytes:
    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page(width=size[0], height=size[1])
    return doc.tobytes()


def test_ocr_stops_at_the_page_cap_and_reports_the_rest(monkeypatch):
    monkeypatch.setattr(settings, "ocr_max_pages", 2)
    monkeypatch.setattr(ocr, "_ocr_page", lambda page, result, number: result.from_ocr.add(number) or f"texto {number}")
    result = ocr.fill_missing_pages(blank_pdf(4), "application/pdf", ["", "", "", ""])
    assert result.pages[:2] == ["texto 1", "texto 2"] and result.skipped == [3, 4]
    assert "2 paginas sin OCR" in _ocr_detail(result)


def test_huge_pages_are_rendered_within_the_pixel_limit():
    with pymupdf.open(stream=blank_pdf(1, (14400, 14400)), filetype="pdf") as pdf:
        png = ocr._render(pdf[0])
    with pymupdf.open(stream=png, filetype="png") as image:
        assert max(image[0].rect.width, image[0].rect.height) <= ocr.MAX_SIDE_PX
