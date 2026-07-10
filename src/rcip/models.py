import hashlib
from dataclasses import dataclass


@dataclass
class Job:
    employer_name: str
    region_id: str
    job_title: str
    job_url: str | None
    job_description_text: str | None
    source: str  # careers_page / job_bank / indeed
    posted_date: str | None = None

    def stable_id(self) -> str:
        """URL when known (most stable); otherwise a hash of title+employer, since job
        board URLs are sometimes session/query-string-unstable across fetches."""
        if self.job_url:
            return self.job_url
        raw = f"{self.job_title}|{self.employer_name}".lower()
        return "hash:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def diff_jobs(fetched: list[Job], existing_stable_ids: set[str]) -> list[tuple[Job, str]]:
    """Classifies each fetched job as 'new' (stable_id not previously seen) or 'seen'
    (already known), without touching the database -- diffing logic stays pure/testable,
    persistence is the caller's job."""
    return [
        (job, "seen" if job.stable_id() in existing_stable_ids else "new") for job in fetched
    ]
