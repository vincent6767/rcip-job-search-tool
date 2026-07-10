import argparse
import json

import pytest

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
    return argparse.Namespace(user=user, phase=None, province=None, force_refresh=False)


@pytest.fixture
def skills_fit_call_log(monkeypatch):
    calls = []

    def fake_score_skills_fit(resume_text, job_title, job_description_text):
        calls.append(job_title)
        if "Program" in job_title or "Manager" in job_title:
            return 85.0, "Strong overlap in program management experience."
        return 55.0, "Some transferable customer-facing skills."

    monkeypatch.setattr(stage4_scoring, "score_skills_fit", fake_score_skills_fit)
    return calls


@pytest.fixture
def isolated_env(tmp_path, monkeypatch, skills_fit_call_log):
    monkeypatch.setenv("RCIP_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-fake-for-tests")
    monkeypatch.setattr(stage4_scoring, "load_users", lambda: dict(FAKE_USERS))
    monkeypatch.setattr(stage4_scoring, "OUTPUT_PATH_TEMPLATE", str(tmp_path / "stage4_scored_{user}.json"))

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
            "job-tpm",
            employer_id,
            "Acme Co",
            "west_kootenay",
            "Technical Program Manager",
            "https://acme.example.com/jobs/tpm",
            "Salary: $60,000 per year.",
            "careers_page",
            "new",
        ),
    )
    conn.execute(
        "INSERT INTO jobs (stable_id, employer_id, employer_name, region_id, job_title, "
        "job_url, job_description_text, source, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "job-cook",
            employer_id,
            "Acme Co",
            "west_kootenay",
            "Line Cook",
            "https://acme.example.com/jobs/line-cook",
            "Wage: $18/hour.",
            "job_bank",
            "new",
        ),
    )
    conn.commit()
    conn.close()
    return tmp_path


def _read_output(tmp_path, user):
    return json.loads((tmp_path / f"stage4_scored_{user}.json").read_text())


def test_stage4_scores_both_users_differently(isolated_env):
    stage4_scoring.run(make_args())

    vincent_rows = _read_output(isolated_env, "vincent")
    stany_rows = _read_output(isolated_env, "stany")

    assert len(vincent_rows) == 2
    assert len(stany_rows) == 2

    # Non-cross-contamination: each user's top pick reflects their own target_titles,
    # even though both users were scored against the identical shared job pool.
    assert vincent_rows[0]["title"] == "Technical Program Manager"
    assert stany_rows[0]["title"] == "Line Cook"

    # Same job, different score per user (title/salary sub-scores depend on the user's
    # own target_titles/min_salary) -- proves the two runs weren't sharing state.
    vincent_tpm_score = next(r for r in vincent_rows if r["title"] == "Technical Program Manager")["score"]
    stany_tpm_score = next(r for r in stany_rows if r["title"] == "Technical Program Manager")["score"]
    assert vincent_tpm_score != stany_tpm_score


def test_stage4_work_authorization_gate_can_outrank_a_better_title_match(isolated_env):
    """A job that explicitly excludes sponsorship should score below a job with a worse
    title match but neutral/LMIA-friendly language -- location/work_authorization are
    weighted as eligibility gates (0.30 each), not just "nice to have more of" (spec.md
    Stage 4)."""
    conn = get_connection()
    conn.execute(
        "UPDATE jobs SET job_description_text = ? WHERE stable_id = ?",
        ("Wage: $18/hour. Must be legally entitled to work in Canada; no sponsorship is available.", "job-cook"),
    )
    conn.execute(
        "UPDATE jobs SET job_description_text = ? WHERE stable_id = ?",
        ("Salary: $60,000 per year. This role is LMIA-designated under RCIP.", "job-tpm"),
    )
    conn.commit()
    conn.close()

    stage4_scoring.run(make_args(user="stany"))
    stany_rows = _read_output(isolated_env, "stany")

    cook_row = next(r for r in stany_rows if r["title"] == "Line Cook")
    tpm_row = next(r for r in stany_rows if r["title"] == "Technical Program Manager")
    assert cook_row["work_authorization"] == "excludes_sponsorship"
    assert cook_row["score_breakdown"]["work_authorization"] == 0.0
    assert tpm_row["work_authorization"] == "lmia_friendly"
    # Line Cook still matches Stany's target titles far better, but the sponsorship
    # exclusion gate should pull its overall score below the LMIA-friendly TPM posting.
    assert stany_rows[0]["title"] == "Technical Program Manager"
    assert tpm_row["score"] > cook_row["score"]


def test_stage4_rerun_makes_no_duplicate_llm_calls(isolated_env, skills_fit_call_log):
    stage4_scoring.run(make_args())
    first_call_count = len(skills_fit_call_log)
    assert first_call_count == 4  # 2 jobs x 2 users

    stage4_scoring.run(make_args())
    assert len(skills_fit_call_log) == first_call_count  # nothing new scored on rerun


def test_stage4_user_flag_scopes_to_one_user(isolated_env):
    stage4_scoring.run(make_args(user="vincent"))

    assert (isolated_env / "stage4_scored_vincent.json").exists()
    assert not (isolated_env / "stage4_scored_stany.json").exists()


def test_stage4_missing_api_key_fails_fast(isolated_env, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        stage4_scoring.run(make_args())
