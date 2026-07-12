from pathlib import Path

import pytest
import responses

from rcip import http_client, job_sources
from rcip.db.connection import get_connection
from rcip.job_sources import job_bank

JOB_BANK_RESULTS_HTML = Path("tests/fixtures/job_bank_results.html").read_text()
JOB_BANK_NO_RESULTS_HTML = Path("tests/fixtures/job_bank_no_results.html").read_text()
CAREERS_SAMPLE_HTML = Path("tests/fixtures/careers_page_sample.html").read_text()
CAREERS_EMPTY_HTML = Path("tests/fixtures/careers_page_empty.html").read_text()


@pytest.fixture(autouse=True)
def _fast_rate_limit(monkeypatch):
    # Avoid real rate-limit sleeps in tests: http_client's rate-limit/robots caches are
    # module-level and would otherwise persist across these tests (several of which make
    # 2+ requests to the same mocked domain within one test).
    monkeypatch.setenv("RCIP_RATE_LIMIT_SECONDS", "0")
    http_client.reset_state()


@pytest.fixture
def conn(tmp_path):
    connection = get_connection(str(tmp_path / "test.db"))
    yield connection
    connection.close()


def _mock_robots(domain: str):
    responses.add(responses.GET, f"https://{domain}/robots.txt", status=404)


def test_job_bank_parse_jobs_extracts_postings():
    jobs = job_bank.parse_jobs(JOB_BANK_RESULTS_HTML, employer_name="Nelson Toyota", region_id="west_kootenay")
    titles = {j.job_title for j in jobs}
    assert titles == {"Service Advisor", "Parts Counter Person"}
    assert all(j.source == "job_bank" for j in jobs)
    assert all(j.job_url.startswith("https://www.jobbank.gc.ca/jobsearch/jobposting/") for j in jobs)


def test_job_bank_build_search_url_encodes_employer_name():
    url = job_bank.build_search_url("Nelson Toyota")
    assert "searchstring=Nelson%20Toyota" in url


def test_job_bank_urls_are_canonicalized():
    """Job Bank hrefs embed a per-fetch ;jsessionid path parameter and a tracking query
    string. The raw URL is the job's stable_id, so leaving them in duplicates the same
    posting on every rerun (36 of 84 active jobs in a real run were such dupes)."""
    jobs = job_bank.parse_jobs(JOB_BANK_RESULTS_HTML, employer_name="Nelson Toyota", region_id="west_kootenay")
    assert jobs
    for job in jobs:
        assert "jsessionid" not in job.job_url
        assert "?" not in job.job_url


def test_job_bank_same_posting_with_new_session_id_dedups():
    def page(session_id):
        return f"""
        <a class="resultJobItem" href="/jobsearch/jobposting/99887766;jsessionid={session_id}?source=searchresults">
          <h3 class="title"><span class="noctitle">Service Advisor</span></h3>
          <ul><li class="business">Nelson Toyota</li></ul>
        </a>"""

    html = page("AAAA.jobsearch11") + page("BBBB.jobsearch22")
    jobs = job_bank.parse_jobs(html, employer_name="Nelson Toyota", region_id="west_kootenay")
    assert len(jobs) == 1
    assert jobs[0].job_url == "https://www.jobbank.gc.ca/jobsearch/jobposting/99887766"


@responses.activate
def test_fallback_uses_careers_page_when_it_has_jobs(conn):
    _mock_robots("nelsontoyota.example.com")
    responses.add(responses.GET, "https://nelsontoyota.example.com/careers", body=CAREERS_SAMPLE_HTML, status=200)

    jobs, status, was_cached = job_sources.fetch_jobs_for_employer(
        conn, "Nelson Toyota", "https://nelsontoyota.example.com/careers", "west_kootenay"
    )
    assert status == "ok"
    assert was_cached is False
    assert {j.source for j in jobs} == {"careers_page"}
    assert len(jobs) == 3


@responses.activate
def test_fallback_to_job_bank_when_careers_page_is_empty(conn):
    _mock_robots("doanegrantthornton.example.com")
    responses.add(responses.GET, "https://doanegrantthornton.example.com/careers", body=CAREERS_EMPTY_HTML, status=200)
    _mock_robots("www.jobbank.gc.ca")
    responses.add(
        responses.GET,
        job_bank.build_search_url("Doane Grant Thornton"),
        body=JOB_BANK_RESULTS_HTML,
        status=200,
    )

    jobs, status, was_cached = job_sources.fetch_jobs_for_employer(
        conn, "Doane Grant Thornton", "https://doanegrantthornton.example.com/careers", "west_kootenay"
    )
    assert status == "ok"
    assert {j.source for j in jobs} == {"job_bank"}


@responses.activate
def test_fallback_to_job_bank_when_careers_page_fetch_fails(conn):
    _mock_robots("brokenatssite.example.com")
    responses.add(responses.GET, "https://brokenatssite.example.com/careers", status=500)
    _mock_robots("www.jobbank.gc.ca")
    responses.add(
        responses.GET,
        job_bank.build_search_url("Some Employer"),
        body=JOB_BANK_RESULTS_HTML,
        status=200,
    )

    jobs, status, was_cached = job_sources.fetch_jobs_for_employer(
        conn, "Some Employer", "https://brokenatssite.example.com/careers", "west_kootenay"
    )
    assert status == "ok"
    assert {j.source for j in jobs} == {"job_bank"}


@responses.activate
def test_status_failed_when_both_sources_fail(conn):
    _mock_robots("brokenatssite.example.com")
    responses.add(responses.GET, "https://brokenatssite.example.com/careers", status=500)
    _mock_robots("www.jobbank.gc.ca")
    responses.add(responses.GET, job_bank.build_search_url("Some Employer"), status=500)

    jobs, status, was_cached = job_sources.fetch_jobs_for_employer(
        conn, "Some Employer", "https://brokenatssite.example.com/careers", "west_kootenay"
    )
    assert jobs == []
    assert status == "failed"
    assert was_cached is False


@responses.activate
def test_no_careers_url_goes_straight_to_job_bank(conn):
    _mock_robots("www.jobbank.gc.ca")
    responses.add(
        responses.GET,
        job_bank.build_search_url("No Careers Page Inc"),
        body=JOB_BANK_NO_RESULTS_HTML,
        status=200,
    )

    jobs, status, was_cached = job_sources.fetch_jobs_for_employer(conn, "No Careers Page Inc", None, "west_kootenay")
    assert status == "ok"
    assert jobs == []


@responses.activate
def test_unchanged_careers_page_is_reported_as_cached_on_rerun(conn):
    _mock_robots("nelsontoyota.example.com")
    responses.add(responses.GET, "https://nelsontoyota.example.com/careers", body=CAREERS_SAMPLE_HTML, status=200)
    responses.add(responses.GET, "https://nelsontoyota.example.com/careers", body=CAREERS_SAMPLE_HTML, status=200)

    _, _, was_cached_1 = job_sources.fetch_jobs_for_employer(
        conn, "Nelson Toyota", "https://nelsontoyota.example.com/careers", "west_kootenay"
    )
    _, _, was_cached_2 = job_sources.fetch_jobs_for_employer(
        conn, "Nelson Toyota", "https://nelsontoyota.example.com/careers", "west_kootenay"
    )
    assert was_cached_1 is False
    assert was_cached_2 is True


@responses.activate
def test_force_refresh_bypasses_cache(conn):
    _mock_robots("nelsontoyota.example.com")
    responses.add(responses.GET, "https://nelsontoyota.example.com/careers", body=CAREERS_SAMPLE_HTML, status=200)
    responses.add(responses.GET, "https://nelsontoyota.example.com/careers", body=CAREERS_SAMPLE_HTML, status=200)

    job_sources.fetch_jobs_for_employer(
        conn, "Nelson Toyota", "https://nelsontoyota.example.com/careers", "west_kootenay"
    )
    _, _, was_cached = job_sources.fetch_jobs_for_employer(
        conn, "Nelson Toyota", "https://nelsontoyota.example.com/careers", "west_kootenay", force_refresh=True
    )
    assert was_cached is False
