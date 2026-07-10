from rcip.models import Job, diff_jobs


def make_job(job_url="https://example.com/jobs/1", title="Service Advisor", employer="Nelson Toyota"):
    return Job(
        employer_name=employer,
        region_id="west_kootenay",
        job_title=title,
        job_url=job_url,
        job_description_text="desc",
        source="careers_page",
    )


def test_stable_id_uses_url_when_present():
    job = make_job(job_url="https://example.com/jobs/1")
    assert job.stable_id() == "https://example.com/jobs/1"


def test_stable_id_falls_back_to_title_employer_hash_when_no_url():
    job = make_job(job_url=None)
    assert job.stable_id().startswith("hash:")


def test_stable_id_hash_is_stable_and_distinguishes_different_jobs():
    job_a = make_job(job_url=None, title="Service Advisor", employer="Nelson Toyota")
    job_b = make_job(job_url=None, title="Service Advisor", employer="Nelson Toyota")
    job_c = make_job(job_url=None, title="Parts Manager", employer="Nelson Toyota")
    assert job_a.stable_id() == job_b.stable_id()
    assert job_a.stable_id() != job_c.stable_id()


def test_diff_jobs_classifies_new_and_seen():
    new_job = make_job(job_url="https://example.com/jobs/new")
    seen_job = make_job(job_url="https://example.com/jobs/seen")

    results = diff_jobs([new_job, seen_job], existing_stable_ids={"https://example.com/jobs/seen"})

    statuses = {job.job_url: status for job, status in results}
    assert statuses["https://example.com/jobs/new"] == "new"
    assert statuses["https://example.com/jobs/seen"] == "seen"


def test_diff_jobs_empty_input_returns_empty_list():
    assert diff_jobs([], existing_stable_ids=set()) == []
