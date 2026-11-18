import io
import re
import zipfile
import pymupdf
from defusedxml import ElementTree

MAX_DOCX_XML_BYTES = 50 * 1024 * 1024


class UnsupportedFile(Exception):
    pass


def detect_mime(data: bytes) -> str:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" in z.namelist():
                    return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        except zipfile.BadZipFile:
            pass
        raise UnsupportedFile("zip_not_docx")
    try:
        data.decode("utf-8")
        return "text/plain"
    except UnicodeDecodeError:
        raise UnsupportedFile("unknown_format")


def extract_pages(data: bytes, mime: str) -> tuple[list[str], bool]:
    """Devuelve (texto por pagina, necesita_ocr). Las paginas sin capa de texto devuelven cadena vacia."""
    if mime == "application/pdf":
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            pages = [p.get_text().strip() for p in pdf]
        return pages, any(not p for p in pages)
    if mime == "text/plain":
        return [data.decode("utf-8").strip()], False
    if mime.endswith("wordprocessingml.document"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if z.getinfo("word/document.xml").file_size > MAX_DOCX_XML_BYTES:
                raise UnsupportedFile("docx_too_large")
            root = ElementTree.fromstring(z.read("word/document.xml"))
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs = ["".join(t.text or "" for t in p.iter(f"{ns}t")) for p in root.iter(f"{ns}p")]
        return [re.sub(r"\n{3,}", "\n\n", "\n".join(paragraphs)).strip()], False
    return [""], True
