from pathlib import Path

from rcip.job_sources.careers_page import parse_jobs

SAMPLE_HTML = Path("tests/fixtures/careers_page_sample.html").read_text()
EMPTY_HTML = Path("tests/fixtures/careers_page_empty.html").read_text()
BASE_URL = "https://nelsontoyota.example.com/careers"


def test_extracts_jobs_and_ignores_nav_and_footer_links():
    jobs = parse_jobs(SAMPLE_HTML, BASE_URL, employer_name="Nelson Toyota", region_id="west_kootenay")
    titles = {j.job_title for j in jobs}
    assert titles == {"Service Advisor", "Parts Manager", "Lot Attendant"}
    assert all(j.source == "careers_page" for j in jobs)
    assert all(j.employer_name == "Nelson Toyota" for j in jobs)


def test_resolves_relative_and_absolute_urls():
    jobs = parse_jobs(SAMPLE_HTML, BASE_URL, employer_name="Nelson Toyota", region_id="west_kootenay")
    urls = {j.job_url for j in jobs}
    assert "https://nelsontoyota.example.com/careers/service-advisor" in urls
    assert "https://example.com/careers/lot-attendant" in urls


def test_empty_postings_returns_empty_list_no_error():
    jobs = parse_jobs(EMPTY_HTML, BASE_URL, employer_name="Doane Grant Thornton", region_id="west_kootenay")
    assert jobs == []
