"""Turn an uploaded file into a list of page texts. No cleaning happens here."""

import io
import zipfile
from pathlib import PurePath

import pdfplumber
from docx import Document

from app.ingest.errors import DocumentRejected

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}


def parse_upload(filename: str, data: bytes, *, max_pages: int) -> list[str]:
    ext = PurePath(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentRejected(
            f"Unsupported file type '{ext or filename}'. Use PDF, DOCX or TXT.", 415
        )
    if ext == ".pdf":
        return _parse_pdf(data, max_pages)
    if ext == ".docx":
        return _parse_docx(data)
    return [_decode_text(data)]


def _parse_pdf(data: bytes, max_pages: int) -> list[str]:
    if not data.startswith(b"%PDF"):
        raise DocumentRejected("File is not a valid PDF.")
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if len(pdf.pages) > max_pages:
                raise DocumentRejected(f"PDF has {len(pdf.pages)} pages; the limit is {max_pages}.")
            return [page.extract_text() or "" for page in pdf.pages]
    except DocumentRejected:
        raise
    except Exception as exc:  # pdfminer raises many types for corrupt/encrypted files
        raise DocumentRejected("Could not read this PDF (corrupt or password-protected).") from exc


def _parse_docx(data: bytes) -> list[str]:
    if not zipfile.is_zipfile(io.BytesIO(data)):
        raise DocumentRejected("File is not a valid DOCX.")
    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentRejected("Could not read this DOCX.") from exc
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))
    return ["\n".join(parts)]


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentRejected("Could not decode text file.")  # pragma: no cover (cp1252 is lenient)
