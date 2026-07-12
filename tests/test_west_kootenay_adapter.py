from collections import Counter
from pathlib import Path

from rcip.adapters.west_kootenay import parse_employers

# Fixture is a trimmed snapshot of the real page (2026-07-11); sector names and employer
# strings below are the site's actual content, not invented values.
FIXTURE = Path("tests/fixtures/west_kootenay_employers.html").read_text(encoding="utf-8")


def test_extracts_at_least_one_employer_per_sector():
    employers = parse_employers(FIXTURE)
    sectors = Counter(e.sector for e in employers)
    expected_sectors = {
        "Business, Administration & Finance",
        "Health Sector",
        "Education, Law, Social, Community & Government Services",
        "Sales & Service",
        "Trades, Transport, & Equipment Operators",
        "Manufacturing & Utilities",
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
    assert {
        "Interior Health, Castlegar, Creston, Grand Forks, Greenwood, Kaslo, KBRH (Trail), Midway, Nakusp, Nelson, New Denver, Rock Creek",
        "Nelson Toyota, Nelson",
        "Doane Grant Thornton LLP, Castlegar, Nelson & Trail offices",
    } <= names


def test_header_rows_are_not_employers():
    employers = parse_employers(FIXTURE)
    assert all(e.employer_name.lower() != "employer name" for e in employers)


def test_de_designated_employers_are_excluded():
    """The parser must stop at the "De-designated Employers" h2 -- employers that lost
    their designation are not active RCIP employers and must not enter the pipeline."""
    employers = parse_employers(FIXTURE)
    names = {e.employer_name for e in employers}
    assert "Ancron Medical Clinic, Nelson" not in names
    assert "Alkeme Bakery, Rossland" not in names
