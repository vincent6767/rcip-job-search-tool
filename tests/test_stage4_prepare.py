import argparse
import json

import pytest

from rcip import handoff
from rcip.config import UserConfig
from rcip.db.connection import get_connection
from rcip.stages import stage4_scoring

FAKE_USERS = {
    "vincent": UserConfig(
        name="vincent",
        resume_path="tests/fixtures/sample_resume.pdf",
        target_titles=["Technical Program Manager", "Product Manager", "TPM"],
        min_salary=50000,
    ),
    "stany": UserConfig(
        name="stany",
        resume_path="tests/fixtures/sample_resume.docx",
        target_titles=["Administrator", "Assistant", "Line Cook"],
        min_salary=24000,
    ),
}


def make_args(user=None):
    return argparse.Namespace(
        user=user, phase=None, province=None, force_refresh=False, skills_fit_results=None
    )


def _insert_job(conn, stable_id, title, jd):
    employer_id = conn.execute("SELECT id FROM employers").fetchone()["id"]
    conn.execute(
        "INSERT INTO jobs (stable_id, employer_id, employer_name, region_id, job_title, "
        "job_url, job_description_text, source, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            stable_id,
            employer_id,
            "Acme Co",
            "west_kootenay",
            title,
            f"https://acme.example.com/jobs/{stable_id}",
            jd,
            "careers_page",
            "new",
        ),
    )
    return conn.execute("SELECT id FROM jobs WHERE stable_id = ?", (stable_id,)).fetchone()["id"]


def _insert_scored_row(conn, job_id, user):
    conn.execute(
        "INSERT INTO scored_jobs (job_id, user, title, company, region, job_url, score, "
        "score_breakdown, work_authorization, rationale, source, scored_at) "
        "VALUES (?, ?, 'T', 'Acme Co', 'west_kootenay', 'https://x', 50.0, '{}', "
        "'not_mentioned', 'r', 'careers_page', datetime('now'))",
        (job_id, user),
    )


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("RCIP_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(stage4_scoring, "load_users", lambda: dict(FAKE_USERS))
    monkeypatch.setattr(
        handoff, "PENDING_PATH_TEMPLATE", str(tmp_path / "skills_fit_pending_{user}.json")
    )
    monkeypatch.setattr(
        stage4_scoring, "OUTPUT_PATH_TEMPLATE", str(tmp_path / "stage4_scored_{user}.json")
    )
    monkeypatch.setattr(
        stage4_scoring, "SHORTLIST_PATH_TEMPLATE", str(tmp_path / "shortlist_{user}.md")
    )

    conn = get_connection()
    conn.execute(
        "INSERT INTO regions (id, name, province, phase, url) VALUES (?, ?, ?, ?, ?)",
        ("west_kootenay", "West Kootenay", "BC", 1, "https://example.com"),
    )
    conn.execute(
        "INSERT INTO employers (region_id, employer_name) VALUES (?, ?)",
        ("west_kootenay", "Acme Co"),
    )
    conn.commit()
    conn.close()
    return tmp_path


def _pending_path(tmp_path, user):
    return tmp_path / f"skills_fit_pending_{user}.json"


def _read_pending(tmp_path, user):
    return json.loads(_pending_path(tmp_path, user).read_text(encoding="utf-8"))


# --- trim_jd unit tests -------------------------------------------------------


def test_trim_jd_collapses_whitespace_runs():
    trimmed = handoff.trim_jd("Line  one\t\there\n\n\n\nLine two   spaced")
    assert "  " not in trimmed
    assert "\t" not in trimmed
    assert "\n\n" not in trimmed
    assert "Line one here" in trimmed
    assert "Line two spaced" in trimmed


def test_trim_jd_caps_at_env_max_chars(monkeypatch):
    monkeypatch.setenv("RCIP_JD_MAX_CHARS", "50")
    trimmed = handoff.trim_jd("x" * 200)
    assert len(trimmed) == 50


def test_trim_jd_default_cap_is_6000(monkeypatch):
    monkeypatch.delenv("RCIP_JD_MAX_CHARS", raising=False)
    trimmed = handoff.trim_jd("x" * 10000)
    assert len(trimmed) == 6000


def test_trim_jd_none_passes_through():
    assert handoff.trim_jd(None) is None


# --- prepare integration tests ------------------------------------------------


def test_pending_file_matches_spec_schema(isolated_env):
    conn = get_connection()
    _insert_job(conn, "job-tpm", "Technical Program Manager", "Salary: $60,000 per year.")
    _insert_job(conn, "job-cook", "Line Cook", "Wage: $18/hour.")
    conn.commit()
    conn.close()

    stage4_scoring.prepare(make_args(user="vincent"))

    pending = _read_pending(isolated_env, "vincent")
    assert set(pending.keys()) == {"user", "generated_at", "resume_text", "jobs"}
    assert pending["user"] == "vincent"
    assert len(pending["jobs"]) == 2
    for job in pending["jobs"]:
        assert set(job.keys()) == {"job_id", "job_title", "employer_name", "job_description_text"}
        assert isinstance(job["job_id"], int)


def test_only_unscored_pairs_included(isolated_env):
    conn = get_connection()
    tpm_id = _insert_job(conn, "job-tpm", "Technical Program Manager", "jd")
    cook_id = _insert_job(conn, "job-cook", "Line Cook", "jd")
    _insert_scored_row(conn, tpm_id, "vincent")
    conn.commit()
    conn.close()

    stage4_scoring.prepare(make_args())

    vincent_pending = _read_pending(isolated_env, "vincent")
    assert [j["job_id"] for j in vincent_pending["jobs"]] == [cook_id]
    # stany has no scored rows, so both jobs are pending for her
    stany_pending = _read_pending(isolated_env, "stany")
    assert {j["job_id"] for j in stany_pending["jobs"]} == {tpm_id, cook_id}


def test_pending_jds_are_trimmed_and_capped(isolated_env, monkeypatch):
    monkeypatch.setenv("RCIP_JD_MAX_CHARS", "100")
    conn = get_connection()
    _insert_job(conn, "job-tpm", "TPM", "word   word\n\n\nword  " * 50)
    conn.commit()
    conn.close()

    stage4_scoring.prepare(make_args(user="vincent"))

    jd = _read_pending(isolated_env, "vincent")["jobs"][0]["job_description_text"]
    assert len(jd) <= 100
    assert "  " not in jd


def test_resume_text_embedded_once_at_top_level(isolated_env):
    conn = get_connection()
    _insert_job(conn, "job-tpm", "TPM", "jd")
    conn.commit()
    conn.close()

    stage4_scoring.prepare(make_args(user="vincent"))

    pending = _read_pending(isolated_env, "vincent")
    assert isinstance(pending["resume_text"], str)
    assert pending["resume_text"].strip()


def test_empty_pending_short_circuits_to_output_regeneration(isolated_env):
    conn = get_connection()
    job_id = _insert_job(conn, "job-tpm", "TPM", "jd")
    _insert_scored_row(conn, job_id, "vincent")
    conn.commit()
    conn.close()

    stage4_scoring.prepare(make_args(user="vincent"))

    assert not _pending_path(isolated_env, "vincent").exists()
    output = json.loads((isolated_env / "stage4_scored_vincent.json").read_text(encoding="utf-8"))
    assert len(output) == 1


def test_resume_failure_hard_stops_and_writes_nothing(isolated_env, monkeypatch):
    monkeypatch.setattr(
        stage4_scoring,
        "load_users",
        lambda: {
            "vincent": UserConfig(
                name="vincent",
                resume_path="tests/fixtures/does_not_exist.pdf",
                target_titles=["TPM"],
                min_salary=50000,
            )
        },
    )
    conn = get_connection()
    _insert_job(conn, "job-tpm", "TPM", "jd")
    conn.commit()
    conn.close()

    with pytest.raises(FileNotFoundError):
        stage4_scoring.prepare(make_args(user="vincent"))

    assert not _pending_path(isolated_env, "vincent").exists()
