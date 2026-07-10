import pytest

from rcip.db.connection import get_connection
from rcip.resume import UnsupportedResumeFormat, extract_resume

PDF_PATH = "tests/fixtures/sample_resume.pdf"
DOCX_PATH = "tests/fixtures/sample_resume.docx"


def test_extract_pdf_resume():
    profile = extract_resume(PDF_PATH)
    assert "Technical Program Manager" in profile.raw_text
    assert "Vincent Biasa" in profile.raw_text


def test_extract_docx_resume():
    profile = extract_resume(DOCX_PATH)
    assert "Administrator" in profile.raw_text or "Line Cook" in profile.raw_text
    assert "Stany Sari" in profile.raw_text


def test_unsupported_extension_raises_clear_error():
    with pytest.raises(UnsupportedResumeFormat, match="Unsupported resume file extension"):
        extract_resume("tests/fixtures/sample_resume.txt")


def test_missing_file_raises_file_not_found():
    with pytest.raises(FileNotFoundError):
        extract_resume("tests/fixtures/does_not_exist.pdf")


def test_extraction_is_cached_and_reused(tmp_path):
    conn = get_connection(str(tmp_path / "test.db"))
    profile1 = extract_resume(PDF_PATH, conn=conn)

    # Corrupt/replace the extractor to prove the second call doesn't re-parse the file --
    # it should come back from cache with the original text instead of raising.
    import rcip.resume as resume_module

    original_extractor = resume_module.EXTRACTORS[".pdf"]

    def boom(path):
        raise AssertionError("extractor should not be called again on a cache hit")

    resume_module.EXTRACTORS[".pdf"] = boom
    try:
        profile2 = extract_resume(PDF_PATH, conn=conn)
    finally:
        resume_module.EXTRACTORS[".pdf"] = original_extractor

    assert profile2.raw_text == profile1.raw_text
    conn.close()
