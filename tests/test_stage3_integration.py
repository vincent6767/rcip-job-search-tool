import argparse
import json

import pytest
import responses

from rcip import http_client
from rcip.db.connection import get_connection
from rcip.job_sources import job_bank
from rcip.stages import stage3_jobs

CAREERS_SAMPLE_HTML = open("tests/fixtures/careers_page_sample.html").read()


def make_args(phase=None, province=None, force_refresh=False):
    return argparse.Namespace(phase=phase, province=province, force_refresh=force_refresh, user=None)


@pytest.fixture(autouse=True)
def _fast_rate_limit(monkeypatch):
    monkeypatch.setenv("RCIP_RATE_LIMIT_SECONDS", "0")
    http_client.reset_state()


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("RCIP_DB_PATH", str(tmp_path / "test.db"))
    output_path = tmp_path / "stage3_jobs.json"
    monkeypatch.setattr(stage3_jobs, "OUTPUT_PATH", str(output_path))

    conn = get_connection()
    conn.execute(
        "INSERT INTO regions (id, name, province, phase, url) VALUES (?, ?, ?, ?, ?)",
        ("fixture_region", "Fixture Region", "BC", 1, "https://example.com"),
    )
    conn.execute(
        "INSERT INTO employers (region_id, employer_name, careers_url) VALUES (?, ?, ?)",
        ("fixture_region", "Acme Co", "https://acme.example.com/careers"),
    )
    conn.execute(
        "INSERT INTO employers (region_id, employer_name, careers_url) VALUES (?, ?, ?)",
        ("fixture_region", "Broken Co", "https://broken.example.com/careers"),
    )
    conn.commit()
    conn.close()
    return output_path


def _mock_robots(domain: str):
    responses.add(responses.GET, f"https://{domain}/robots.txt", status=404)


@responses.activate
def test_stage3_run_populates_jobs_and_run_log_counts_match(isolated_env):
    _mock_robots("acme.example.com")
    responses.add(responses.GET, "https://acme.example.com/careers", body=CAREERS_SAMPLE_HTML, status=200)
    _mock_robots("broken.example.com")
    responses.add(responses.GET, "https://broken.example.com/careers", status=500)
    _mock_robots("www.jobbank.gc.ca")
    responses.add(responses.GET, job_bank.build_search_url("Broken Co"), status=500)

    stage3_jobs.run(make_args(phase=1))

    data = json.loads(isolated_env.read_text())
    assert len(data) == 3  # Acme Co's 3 careers-page jobs; Broken Co contributed nothing
    assert {row["employer_name"] for row in data} == {"Acme Co"}
    assert all(row["status"] == "new" for row in data)

    conn = get_connection()
    counts = json.loads(conn.execute("SELECT counts FROM run_log ORDER BY id").fetchall()[-1]["counts"])
    conn.close()

    assert counts["employers_processed"] == 2
    assert counts["ok"] == 1
    assert counts["failed"] == 1  # Broken Co logged as failed, not silently dropped
    assert counts["jobs_found"] == len(data)
    assert counts["jobs_new"] == 3


@responses.activate
def test_stage3_rerun_with_unchanged_content_is_cached_and_stays_seen(isolated_env):
    _mock_robots("acme.example.com")
    responses.add(responses.GET, "https://acme.example.com/careers", body=CAREERS_SAMPLE_HTML, status=200)
    responses.add(responses.GET, "https://acme.example.com/careers", body=CAREERS_SAMPLE_HTML, status=200)
    _mock_robots("broken.example.com")
    responses.add(responses.GET, "https://broken.example.com/careers", status=500)
    responses.add(responses.GET, "https://broken.example.com/careers", status=500)
    _mock_robots("www.jobbank.gc.ca")
    responses.add(responses.GET, job_bank.build_search_url("Broken Co"), status=500)
    responses.add(responses.GET, job_bank.build_search_url("Broken Co"), status=500)

    stage3_jobs.run(make_args(phase=1))
    stage3_jobs.run(make_args(phase=1))

    conn = get_connection()
    counts = json.loads(conn.execute("SELECT counts FROM run_log ORDER BY id").fetchall()[-1]["counts"])
    conn.close()

    assert counts["cached"] == 1  # Acme Co's unchanged careers page
    assert counts["jobs_new"] == 0  # nothing new on the second run

    data = json.loads(isolated_env.read_text())
    assert all(row["status"] == "new" for row in data)  # untouched by the cached rerun
