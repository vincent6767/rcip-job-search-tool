from pathlib import Path

from rcip.reporting.shortlist import SHORTLIST_CUTOFF, generate_shortlist_markdown, write_shortlist


def make_job(title, company="Acme Co", score=80.0, **overrides):
    job = {
        "title": title,
        "company": company,
        "city": "Nelson",
        "region": "west_kootenay",
        "job_url": "https://example.com/job",
        "score": score,
        "salary": 55000,
        "salary_estimated": False,
        "work_authorization": "lmia_friendly",
        "rationale": "Strong overlap in required skills.",
    }
    job.update(overrides)
    return job


def test_empty_input_produces_valid_markdown_no_crash():
    content = generate_shortlist_markdown("vincent", [])
    assert content.startswith("# Shortlist for vincent")
    assert "No scored jobs" in content


def test_includes_expected_fields():
    content = generate_shortlist_markdown("vincent", [make_job("Technical Program Manager")])
    assert "Technical Program Manager" in content
    assert "Acme Co" in content
    assert "https://example.com/job" in content
    assert "80.0" in content
    assert "Strong overlap in required skills." in content
    assert "lmia_friendly" in content


def test_caps_at_shortlist_cutoff():
    jobs = [make_job(f"Job {i}", score=100 - i) for i in range(SHORTLIST_CUTOFF + 10)]
    content = generate_shortlist_markdown("vincent", jobs)
    for i in range(SHORTLIST_CUTOFF):
        assert f"Job {i}" in content
    for i in range(SHORTLIST_CUTOFF, SHORTLIST_CUTOFF + 10):
        assert f"Job {i}" not in content


def test_salary_estimated_flag_is_noted():
    content = generate_shortlist_markdown("vincent", [make_job("Line Cook", salary=37440, salary_estimated=True)])
    assert "(estimated)" in content


def test_missing_salary_does_not_crash():
    content = generate_shortlist_markdown("vincent", [make_job("Line Cook", salary=None)])
    assert "not found" in content


def test_write_shortlist_creates_file(tmp_path):
    output_path = tmp_path / "shortlist_vincent.md"
    write_shortlist("vincent", [make_job("Technical Program Manager")], str(output_path))
    assert output_path.exists()
    assert "Technical Program Manager" in output_path.read_text()


def test_write_shortlist_empty_jobs_creates_valid_file(tmp_path):
    output_path = tmp_path / "shortlist_vincent.md"
    write_shortlist("vincent", [], str(output_path))
    assert output_path.exists()
    assert "No scored jobs" in output_path.read_text()
