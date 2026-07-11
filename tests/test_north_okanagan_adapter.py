from datetime import date
from pathlib import Path

from rcip.adapters.north_okanagan_shuswap import (
    _parse_date_from_filename,
    find_current_pdf_url,
    parse_employers,
)

INDEX_HTML = Path("tests/fixtures/nos_index.html").read_text()
PDF_BYTES = Path("tests/fixtures/nos_employer_list.pdf").read_bytes()
BASE_URL = "https://rcipnorthokanaganshuswap.com/"


def test_parse_date_from_filename_handles_ordinal_and_dedup_suffix():
    assert _parse_date_from_filename("Oct-31st-2025-1") == date(2025, 10, 31)
    assert _parse_date_from_filename("March-31-2026") == date(2026, 3, 31)
    assert _parse_date_from_filename("June-30th-2025") == date(2025, 6, 30)


def test_find_current_pdf_url_picks_the_most_recent_dated_link():
    url = find_current_pdf_url(INDEX_HTML, BASE_URL)
    assert url == (
        "https://rcipnorthokanaganshuswap.com/wp-content/uploads/2026/04/"
        "RCIP-North-Okanagan-Shuswap-Designated-Employer-List-March-31-2026.pdf"
    )


def test_find_current_pdf_url_returns_none_when_no_links_match():
    assert find_current_pdf_url("<html><body>no pdf links here</body></html>", BASE_URL) is None


def test_parse_employers_from_pdf():
    employers = parse_employers(PDF_BYTES)
    names = {e.employer_name for e in employers}
    assert "Piccadilly Mall Shopping Centre" in names
    assert "Salmon Arm Savings and Credit Union" in names
    assert "Askew's Foods" in names

    by_name = {e.employer_name: e for e in employers}
    assert by_name["Piccadilly Mall Shopping Centre"].sector == "Retail"
    assert by_name["Shuswap Lake General Hospital"].sector == "Healthcare"
    assert all(e.careers_url is None for e in employers)


def test_parse_employers_empty_pdf_returns_empty_list():
    # A PDF with no table rows at all (parse failure / empty list) must not crash.
    empty_pdf_bytes = Path("tests/fixtures/nos_employer_list_empty.pdf").read_bytes()
    employers = parse_employers(empty_pdf_bytes)
    assert employers == []
