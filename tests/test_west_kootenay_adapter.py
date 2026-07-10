from collections import Counter
from pathlib import Path

from rcip.adapters.west_kootenay import parse_employers

FIXTURE = Path("tests/fixtures/west_kootenay_employers.html").read_text()


def test_extracts_at_least_one_employer_per_sector():
    employers = parse_employers(FIXTURE)
    sectors = Counter(e.sector for e in employers)
    expected_sectors = {
        "Healthcare & Social Services",
        "Automotive",
        "Business, Finance and Administration",
        "Hospitality & Tourism",
    }
    assert set(sectors) == expected_sectors
    assert all(count >= 1 for count in sectors.values())


def test_careers_url_is_none():
    employers = parse_employers(FIXTURE)
    assert employers
    assert all(e.careers_url is None for e in employers)


def test_specific_employer_names_present():
    employers = parse_employers(FIXTURE)
    names = {e.employer_name for e in employers}
    assert {"Interior Health", "Nelson Toyota", "Doane Grant Thornton"} <= names
