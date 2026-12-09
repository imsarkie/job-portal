from app.ingest.errors import DocumentRejected

MAX_PDF_PAGES = 10
MAX_TEXT_CHARS = 50_000
MIN_TEXT_CHARS = 50


def check_size(size_bytes: int, max_mb: int) -> None:
    if size_bytes > max_mb * 1024 * 1024:
        raise DocumentRejected(f"File is larger than {max_mb} MB.", 413)


def check_text(text: str) -> None:
    if len(text) < MIN_TEXT_CHARS:
        raise DocumentRejected(
            "Almost no text could be extracted. Scanned PDFs are not supported (no OCR)."
        )
    if len(text) > MAX_TEXT_CHARS:
        raise DocumentRejected(f"Document is too long ({len(text)} characters).", 413)
