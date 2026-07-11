"""Stage 4 end-to-end behavior through the v2 flow: prepare -> synthesized skills_fit
results (standing in for the rcip-job-search skill's in-session scoring) -> finalize.
The behavioral assertions predate v2 and must survive it: per-user score divergence,
the work-authorization gate outranking a better title match, rerun-scores-nothing, and
--user scoping."""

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


def make_args(user=None, skills_fit_results=None):
    return argparse.Namespace(
        user=user,
        phase=None,
        province=None,
        force_refresh=False,
        skills_fit_results=skills_fit_results,
    )


def _fake_skills_fit(job_title):
    """Mirrors the old fake API scorer: managerial titles fit Vincent's resume well,
    everything else moderately."""
    if "Program" in job_title or "Manager" in job_title:
        return 85.0, "Strong overlap in program management experience."
    return 55.0, "Some transferable customer-facing skills."


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("RCIP_DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(stage4_scoring, "load_users", lambda: dict(FAKE_USERS))
    monkeypatch.setattr(
        stage4_scoring, "OUTPUT_PATH_TEMPLATE", str(tmp_path / "stage4_scored_{user}.json")
    )
    monkeypatch.setattr(
        stage4_scoring, "SHORTLIST_PATH_TEMPLATE", str(tmp_path / "shortlist_{user}.md")
    )
    monkeypatch.setattr(
        handoff, "PENDING_PATH_TEMPLATE", str(tmp_path / "skills_fit_pending_{user}.json")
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


def _run_v2_flow(tmp_path, user=None):
    """Drives prepare -> results synthesis -> finalize for the given user (or all).
    Returns the number of jobs scored across users this pass -- 0 when no pending files
    were emitted, which is how rerun-scores-nothing is observed in v2."""
    stage4_scoring.prepare(make_args(user=user))

    users = [user] if user else list(FAKE_USERS)
    scored = 0
    for name in users:
        pending_path = tmp_path / f"skills_fit_pending_{name}.json"
        if not pending_path.exists():
            continue
        pending = json.loads(pending_path.read_text(encoding="utf-8"))
        results = {
            "user": name,
            "results": [
                {
                    "job_id": job["job_id"],
                    "skills_fit": _fake_skills_fit(job["job_title"])[0],
                    "rationale": _fake_skills_fit(job["job_title"])[1],
                }
                for job in pending["jobs"]
            ],
        }
        results_path = tmp_path / f"skills_fit_results_{name}.json"
        results_path.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
        stage4_scoring.finalize(make_args(user=name, skills_fit_results=str(results_path)))
        scored += len(results["results"])
        pending_path.unlink()  # consumed; a rerun must emit a fresh one to score again
    return scored


def _read_output(tmp_path, user):
    return json.loads((tmp_path / f"stage4_scored_{user}.json").read_text(encoding="utf-8"))


def test_stage4_scores_both_users_differently(isolated_env):
    _run_v2_flow(isolated_env)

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

    _run_v2_flow(isolated_env, user="stany")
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


def test_stage4_rerun_scores_nothing(isolated_env):
    first_pass = _run_v2_flow(isolated_env)
    assert first_pass == 4  # 2 jobs x 2 users

    second_pass = _run_v2_flow(isolated_env)
    assert second_pass == 0  # no pending files emitted, so nothing was (re)scored


def test_stage4_user_flag_scopes_to_one_user(isolated_env):
    _run_v2_flow(isolated_env, user="vincent")

    assert (isolated_env / "stage4_scored_vincent.json").exists()
    assert not (isolated_env / "stage4_scored_stany.json").exists()
    assert not (isolated_env / "skills_fit_pending_stany.json").exists()
