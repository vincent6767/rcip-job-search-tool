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
}


def make_args(user="vincent", skills_fit_results=None):
    return argparse.Namespace(
        user=user,
        phase=None,
        province=None,
        force_refresh=False,
        skills_fit_results=skills_fit_results,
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


def _write_results(tmp_path, results, user="vincent"):
    path = tmp_path / f"skills_fit_results_{user}.json"
    path.write_text(
        json.dumps({"user": user, "results": results}, ensure_ascii=False), encoding="utf-8"
    )
    return str(path)


def _scored_rows(user="vincent"):
    conn = get_connection()
    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT * FROM scored_jobs WHERE user = ? ORDER BY job_id", (user,)
        ).fetchall()
    ]
    conn.close()
    return rows


def test_valid_results_ingest_and_write_outputs(isolated_env):
    conn = get_connection()
    tpm_id = _insert_job(conn, "job-tpm", "Technical Program Manager", "Salary: $60,000 per year.")
    cook_id = _insert_job(conn, "job-cook", "Line Cook", "Wage: $18/hour.")
    conn.commit()
    conn.close()

    results_path = _write_results(
        isolated_env,
        [
            {"job_id": tpm_id, "skills_fit": 85, "rationale": "Strong PM overlap."},
            {"job_id": cook_id, "skills_fit": 20, "rationale": "No kitchen experience."},
        ],
    )
    stage4_scoring.finalize(make_args(skills_fit_results=results_path))

    rows = _scored_rows()
    assert len(rows) == 2
    breakdown = {r["job_id"]: json.loads(r["score_breakdown"]) for r in rows}
    assert breakdown[tpm_id]["skills_fit"] == 85.0
    assert breakdown[cook_id]["skills_fit"] == 20.0

    output = json.loads((isolated_env / "stage4_scored_vincent.json").read_text(encoding="utf-8"))
    assert len(output) == 2
    assert output[0]["score"] >= output[1]["score"]
    assert (isolated_env / "shortlist_vincent.md").exists()


def test_reingest_same_file_is_idempotent(isolated_env):
    conn = get_connection()
    tpm_id = _insert_job(conn, "job-tpm", "TPM", "jd")
    conn.commit()
    conn.close()

    results_path = _write_results(
        isolated_env, [{"job_id": tpm_id, "skills_fit": 70, "rationale": "Fine."}]
    )
    stage4_scoring.finalize(make_args(skills_fit_results=results_path))
    before = _scored_rows()

    stage4_scoring.finalize(make_args(skills_fit_results=results_path))
    assert _scored_rows() == before


def test_unknown_job_id_rejected_with_error_line(isolated_env, capsys):
    conn = get_connection()
    _insert_job(conn, "job-tpm", "TPM", "jd")
    conn.commit()
    conn.close()

    results_path = _write_results(
        isolated_env, [{"job_id": 9999, "skills_fit": 70, "rationale": "Fine."}]
    )
    stage4_scoring.finalize(make_args(skills_fit_results=results_path))

    assert _scored_rows() == []
    out = capsys.readouterr().out
    assert "9999" in out
    assert "unknown job_id" in out


def test_out_of_range_scores_clamped(isolated_env):
    conn = get_connection()
    tpm_id = _insert_job(conn, "job-tpm", "TPM", "jd")
    cook_id = _insert_job(conn, "job-cook", "Cook", "jd")
    conn.commit()
    conn.close()

    results_path = _write_results(
        isolated_env,
        [
            {"job_id": tpm_id, "skills_fit": 150, "rationale": "Perfect."},
            {"job_id": cook_id, "skills_fit": -5, "rationale": "Nothing."},
        ],
    )
    stage4_scoring.finalize(make_args(skills_fit_results=results_path))

    breakdown = {r["job_id"]: json.loads(r["score_breakdown"]) for r in _scored_rows()}
    assert breakdown[tpm_id]["skills_fit"] == 100.0
    assert breakdown[cook_id]["skills_fit"] == 0.0


def test_malformed_records_rejected_individually(isolated_env, capsys):
    conn = get_connection()
    tpm_id = _insert_job(conn, "job-tpm", "TPM", "jd")
    cook_id = _insert_job(conn, "job-cook", "Cook", "jd")
    conn.commit()
    conn.close()

    results_path = _write_results(
        isolated_env,
        [
            {"job_id": tpm_id, "skills_fit": "high", "rationale": "Not a number."},
            {"job_id": cook_id, "skills_fit": 50, "rationale": ""},
            {"skills_fit": 50, "rationale": "Missing job_id."},
        ],
    )
    stage4_scoring.finalize(make_args(skills_fit_results=results_path))

    assert _scored_rows() == []
    out = capsys.readouterr().out
    assert out.count("rejected") >= 1


def test_duplicate_job_id_scores_first_and_rejects_second(isolated_env):
    conn = get_connection()
    tpm_id = _insert_job(conn, "job-tpm", "TPM", "jd")
    conn.commit()
    conn.close()

    results_path = _write_results(
        isolated_env,
        [
            {"job_id": tpm_id, "skills_fit": 70, "rationale": "First."},
            {"job_id": tpm_id, "skills_fit": 30, "rationale": "Second."},
        ],
    )
    stage4_scoring.finalize(make_args(skills_fit_results=results_path))

    rows = _scored_rows()
    assert len(rows) == 1
    assert json.loads(rows[0]["score_breakdown"])["skills_fit"] == 70.0


def test_partial_results_leave_rest_pending(isolated_env):
    conn = get_connection()
    tpm_id = _insert_job(conn, "job-tpm", "TPM", "jd")
    cook_id = _insert_job(conn, "job-cook", "Cook", "jd")
    conn.commit()
    conn.close()

    results_path = _write_results(
        isolated_env, [{"job_id": tpm_id, "skills_fit": 70, "rationale": "Fine."}]
    )
    stage4_scoring.finalize(make_args(skills_fit_results=results_path))

    assert len(_scored_rows()) == 1
    conn = get_connection()
    still_pending = stage4_scoring._jobs_needing_scoring(conn, "vincent")
    conn.close()
    assert [row["id"] for row in still_pending] == [cook_id]


def test_non_ascii_rationale_survives_round_trip(isolated_env):
    conn = get_connection()
    tpm_id = _insert_job(conn, "job-tpm", "TPM", "Café role — 日本語 required.")
    conn.commit()
    conn.close()

    rationale = "Résumé shows café ops and 日本語 fluency."
    results_path = _write_results(
        isolated_env, [{"job_id": tpm_id, "skills_fit": 88, "rationale": rationale}]
    )
    stage4_scoring.finalize(make_args(skills_fit_results=results_path))

    output = json.loads((isolated_env / "stage4_scored_vincent.json").read_text(encoding="utf-8"))
    assert rationale in output[0]["rationale"]


def test_results_file_for_wrong_user_raises(isolated_env):
    conn = get_connection()
    tpm_id = _insert_job(conn, "job-tpm", "TPM", "jd")
    conn.commit()
    conn.close()

    results_path = _write_results(
        isolated_env, [{"job_id": tpm_id, "skills_fit": 70, "rationale": "Fine."}], user="stany"
    )
    with pytest.raises(handoff.HandoffError, match="stany"):
        stage4_scoring.finalize(make_args(user="vincent", skills_fit_results=results_path))


def test_finalize_requires_user(isolated_env):
    with pytest.raises(ValueError, match="--user"):
        stage4_scoring.finalize(make_args(user=None, skills_fit_results="whatever.json"))
