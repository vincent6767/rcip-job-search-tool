import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pdfplumber
from docx import Document

from rcip.cache import content_hash, get_cached, put_cached

RESUME_CACHE_STAGE = "4_resume"


@dataclass
class ResumeProfile:
    raw_text: str
    source_path: str


class UnsupportedResumeFormat(ValueError):
    pass


def _extract_pdf_text(path: Path) -> str:
    with pdfplumber.open(path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def _extract_docx_text(path: Path) -> str:
    doc = Document(path)
    return "\n".join(p.text for p in doc.paragraphs)


EXTRACTORS = {
    ".pdf": _extract_pdf_text,
    ".docx": _extract_docx_text,
}


def extract_resume(path: str, conn: sqlite3.Connection | None = None) -> ResumeProfile:
    """Extracts resume text, auto-detecting .pdf vs .docx (Vincent's resume file
    extension isn't confirmed, so this must not assume one format -- see users.yaml).
    Caches the extracted text by file content hash when `conn` is given, so re-scoring
    runs don't re-parse an unchanged resume file."""
    file_path = Path(path)
    ext = file_path.suffix.lower()
    extractor = EXTRACTORS.get(ext)
    if extractor is None:
        raise UnsupportedResumeFormat(
            f"Unsupported resume file extension '{ext}' for {path}; "
            f"supported: {sorted(EXTRACTORS)}"
        )
    if not file_path.exists():
        raise FileNotFoundError(f"Resume file not found: {path}")

    file_bytes = file_path.read_bytes()
    digest = content_hash(file_bytes)

    if conn is not None:
        cached = get_cached(conn, RESUME_CACHE_STAGE, path)
        if cached is not None and cached[0] == digest:
            return ResumeProfile(raw_text=cached[1], source_path=path)

    text = extractor(file_path)

    if conn is not None:
        put_cached(conn, RESUME_CACHE_STAGE, path, file_bytes, payload=text)

    return ResumeProfile(raw_text=text, source_path=path)
