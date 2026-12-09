"""Build tiny PDF/DOCX fixtures in memory so tests need no binary files."""

import io

from docx import Document


def make_pdf(pages: list[list[str]]) -> bytes:
    """Minimal valid text PDF: one Helvetica line per entry, one page per inner list."""
    objects: list[bytes] = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids: list[int] = []
    for lines in pages:
        text_ops = "BT /F1 11 Tf 50 750 Td 14 TL " + " ".join(
            f"({ln.replace('(', '[').replace(')', ']')}) Tj T*" for ln in lines
        ) + " ET"
        stream = text_ops.encode("latin-1")
        content_id = len(objects) + 2
        page_id = len(objects) + 1
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        kids.append(page_id)
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = (
        f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
    ).encode()

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for i, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)


def make_docx(paragraphs: list[str], table_rows: list[list[str]] | None = None) -> bytes:
    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    if table_rows:
        table = doc.add_table(rows=0, cols=len(table_rows[0]))
        for row in table_rows:
            cells = table.add_row().cells
            for cell, value in zip(cells, row, strict=True):
                cell.text = value
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


RESUME_TEXT = """Jane Doe
jane@example.com

Summary
Backend engineer with 6 years building data platforms.

Experience
Senior Engineer, Acme Corp (2021-2024)
- Led migration of batch pipelines to Kafka and Python services
- Built CI/CD with GitHub Actions

Skills
Python, SQL, Kafka, Docker

Education
BSc Computer Science, State University
"""

JOB_TEXT = """Data Platform Engineer at Globex

About the company
Globex builds logistics software.

Responsibilities
- Design streaming pipelines
- Mentor junior engineers

Requirements
- 5+ years of Python
- Experience with Kafka
- Kubernetes in production

Nice to have
- Terraform
"""
