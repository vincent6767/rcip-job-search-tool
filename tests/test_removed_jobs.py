"""Soft-delete semantics for postings that disappear from their source: Stage 3 marks
them status='removed' (never DELETE -- scored_jobs rows reference jobs and scoring
history must survive), Stage 4 stops scoring them and drops them from outputs, and a
posting that reappears is resurrected as 'seen'."""

import argparse

import pytest

from rcip.config import UserConfig
from rcip.db.connection import get_connection
from rcip.stages import stage3_jobs, stage4_scoring

VINCENT = UserConfig(
    name="vincent",
    resume_path="tests/fixtures/sample_resume.pdf",
    target_titles=["Technical Program Manager"],
    min_salary=50000,
)


def make_args():
    return argparse.Namespace(
        user=None, phase=None, province=None, force_refresh=False, skills_fit_results=None
    )


@pytest.fixture
def seeded_env(tmp_path, monkeypatch):
    monkeypatch.setenv("RCIP_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(stage3_jobs, "OUTPUT_PATH", str(tmp_path / "stage3_jobs.json"))

    conn = get_connection()
    conn.execute(
        "INSERT INTO regions (id, name, province, phase, url) VALUES (?, ?, ?, ?, ?)",
        ("west_kootenay", "West Kootenay", "BC", 1, "https://example.com"),
    )
    conn.execute(
        "INSERT INTO employers (region_id, employer_name) VALUES (?, ?)",
        ("west_kootenay", "Acme Co"),
    )
    employer_id = conn.execute("SELECT id FROM employers").fetchone()["id"]
    conn.execute(
        "INSERT INTO jobs (stable_id, employer_id, employer_name, region_id, job_title, "
        "job_url, job_description_text, source, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "https://acme.example.com/jobs/tpm",
            employer_id,
            "Acme Co",
            "west_kootenay",
            "Technical Program Manager",
            "https://acme.example.com/jobs/tpm",
            "jd",
            "careers_page",
            "seen",
        ),
    )
    conn.commit()
    conn.close()
    return tmp_path


def _score_the_job(user="vincent"):
    conn = get_connection()
    job_id = conn.execute("SELECT id FROM jobs").fetchone()["id"]
    conn.execute(
        "INSERT INTO scored_jobs (job_id, user, title, company, region, job_url, score, "
        "score_breakdown, work_authorization, rationale, source, scored_at) "
        "VALUES (?, ?, 'Technical Program Manager', 'Acme Co', 'west_kootenay', "
        "'https://acme.example.com/jobs/tpm', 80.0, '{}', 'not_mentioned', 'r', "
        "'careers_page', datetime('now'))",
        (job_id, user),
    )
    conn.commit()
    conn.close()
    return job_id


def _run_stage3_where_source_returns(monkeypatch, jobs):
    def fake_fetch(conn, employer_name, careers_url, region_id, force_refresh=False):
        return jobs, "ok", False

    monkeypatch.setattr(stage3_jobs, "fetch_jobs_for_employer", fake_fetch)
    stage3_jobs.run(make_args())


def _job_row():
    conn = get_connection()
    row = conn.execute("SELECT * FROM jobs").fetchone()
    conn.close()
    return dict(row) if row else None


def test_scored_job_gone_from_source_is_soft_removed_not_deleted(seeded_env, monkeypatch):
    """Reproduces the FK crash: stage 3 used to DELETE the jobs row, which
    scored_jobs.job_id still references -- sqlite3.IntegrityError on a real DB."""
    job_id = _score_the_job()

    _run_stage3_where_source_returns(monkeypatch, jobs=[])  # posting vanished

    row = _job_row()
    assert row is not None, "jobs row must survive (scored_jobs references it)"
    assert row["status"] == "removed"

    conn = get_connection()
    scored = conn.execute("SELECT job_id FROM scored_jobs").fetchall()
    conn.close()
    assert [r["job_id"] for r in scored] == [job_id], "scoring history must survive"


def test_unscored_job_gone_from_source_is_also_soft_removed(seeded_env, monkeypatch):
    _run_stage3_where_source_returns(monkeypatch, jobs=[])

    row = _job_row()
    assert row is not None
    assert row["status"] == "removed"


def test_removed_job_is_not_offered_for_scoring(seeded_env, monkeypatch):
    _run_stage3_where_source_returns(monkeypatch, jobs=[])

    conn = get_connection()
    pending = stage4_scoring._jobs_needing_scoring(conn, "vincent")
    conn.close()
    assert pending == []


def test_removed_job_is_dropped_from_outputs(seeded_env, monkeypatch, tmp_path):
    _score_the_job()
    monkeypatch.setattr(
        stage4_scoring, "OUTPUT_PATH_TEMPLATE", str(tmp_path / "stage4_scored_{user}.json")
    )

    conn = get_connection()
    rows_before = stage4_scoring._write_user_output(conn, VINCENT)
    assert len(rows_before) == 1
    conn.close()

    _run_stage3_where_source_returns(monkeypatch, jobs=[])

    conn = get_connection()
    rows_after = stage4_scoring._write_user_output(conn, VINCENT)
    conn.close()
    assert rows_after == []


def test_reappearing_job_is_resurrected_as_seen(seeded_env, monkeypatch):
    from rcip.models import Job

    _run_stage3_where_source_returns(monkeypatch, jobs=[])
    assert _job_row()["status"] == "removed"

    reappeared = Job(
        employer_name="Acme Co",
        region_id="west_kootenay",
        job_title="Technical Program Manager",
        job_url="https://acme.example.com/jobs/tpm",
        job_description_text="jd",
        source="careers_page",
    )
    _run_stage3_where_source_returns(monkeypatch, jobs=[reappeared])

    assert _job_row()["status"] == "seen"
