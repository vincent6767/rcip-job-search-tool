import logging
import sqlite3

from rcip.cache import fetch_with_cache
from rcip.http_client import get as http_get
from rcip.job_sources import careers_page, job_bank
from rcip.models import Job

logger = logging.getLogger(__name__)

CACHE_STAGE = "3"


def fetch_jobs_for_employer(
    conn: sqlite3.Connection,
    employer_name: str,
    careers_url: str | None,
    region_id: str,
    force_refresh: bool = False,
) -> tuple[list[Job], str, bool]:
    """Tries the employer's own careers page first (if a URL is known), falling back to a
    Job Bank search-by-employer-name on failure or an empty result. Never raises -- returns
    (jobs, status, was_cached) where status is 'ok' (found jobs, or confirmed zero from both
    sources without error) or 'failed' (both sources errored).

    Each fetch is wrapped with Task 8's content-hash cache (keyed by URL) so an employer
    whose page hasn't changed since the last run doesn't need its jobs re-diffed/re-persisted
    -- `was_cached` tells the Stage 3 orchestrator whether this employer's content was
    unchanged from last time.
    """
    if careers_url:
        try:
            content, was_cached = fetch_with_cache(
                conn, CACHE_STAGE, careers_url, lambda: http_get(careers_url).text, force_refresh
            )
            jobs = careers_page.parse_jobs(content, careers_url, employer_name, region_id)
            if jobs:
                return jobs, "ok", was_cached
            logger.info(
                "[stage 3] %s: careers page returned 0 jobs, falling back to Job Bank",
                employer_name,
            )
        except Exception:
            logger.warning(
                "[stage 3] %s: careers page fetch/parse failed, falling back to Job Bank",
                employer_name,
                exc_info=True,
            )

    try:
        search_url = job_bank.build_search_url(employer_name)
        content, was_cached = fetch_with_cache(
            conn, CACHE_STAGE, search_url, lambda: http_get(search_url).text, force_refresh
        )
        jobs = job_bank.parse_jobs(content, employer_name, region_id)
        return jobs, "ok", was_cached
    except Exception:
        logger.exception(
            "[stage 3] %s: failed (careers page and Job Bank both unavailable)", employer_name
        )
        return [], "failed", False
