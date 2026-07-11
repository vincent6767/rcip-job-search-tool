import re
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup
from rapidfuzz import fuzz

from rcip.http_client import get as http_get
from rcip.models import Job

JOB_BANK_SEARCH_URL = "https://www.jobbank.gc.ca/jobsearch/jobsearch"
JOB_BANK_ORIGIN = "https://www.jobbank.gc.ca"
# Job Bank's individual posting pages live under this stable path; used to distinguish
# actual job postings from the rest of a search-results page's links.
JOB_POSTING_PATH_MARKER = "/jobsearch/jobposting/"
# Job Bank's search is a general keyword search, not an exact employer filter -- it can
# return unrelated employers whose listing text happens to match the search string (this is
# how "Bell Canada" and "Jazz Aviation" postings ended up misattributed to small BC RCIP
# employers). A result is only kept if its listed business name plausibly matches the
# employer actually being searched for.
EMPLOYER_MATCH_THRESHOLD = 60
LABEL_PREFIX_PATTERN = re.compile(r"^(Location|Salary)\s*", re.IGNORECASE)


def build_search_url(employer_name: str) -> str:
    return f"{JOB_BANK_SEARCH_URL}?searchstring={quote(employer_name)}"


def canonical_posting_url(url: str) -> str:
    """Strips the per-fetch ;jsessionid path parameter and the tracking query string
    from a Job Bank posting URL. The URL is the job's stable_id, so without this the
    same posting resurfaces as a "new" job on every rerun (36 of 84 active jobs in a
    real run were such duplicates)."""
    url = re.sub(r";jsessionid=[^?#]*", "", url)
    return url.split("?", 1)[0]


def _text(tag) -> str:
    if tag is None:
        return ""
    return LABEL_PREFIX_PATTERN.sub("", tag.get_text(" ", strip=True)).strip()


def parse_jobs(html: str, employer_name: str, region_id: str) -> list[Job]:
    soup = BeautifulSoup(html, "lxml")
    seen_urls: set[str] = set()
    jobs: list[Job] = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if JOB_POSTING_PATH_MARKER not in href:
            continue

        title = _text(a.select_one("h3.title .noctitle"))
        if not title:
            continue

        business = _text(a.select_one("li.business"))
        if business and fuzz.token_set_ratio(business, employer_name) < EMPLOYER_MATCH_THRESHOLD:
            continue

        url = canonical_posting_url(urljoin(JOB_BANK_ORIGIN, href))
        if url in seen_urls:
            continue
        seen_urls.add(url)

        location = _text(a.select_one("li.location"))
        salary = _text(a.select_one("li.salary"))
        posted_date = _text(a.select_one("li.date")) or None
        description_parts = [part for part in (location, salary) if part]

        jobs.append(
            Job(
                employer_name=business or employer_name,
                region_id=region_id,
                job_title=title,
                job_url=url,
                job_description_text=". ".join(description_parts) or None,
                source="job_bank",
                posted_date=posted_date,
            )
        )
    return jobs


def fetch_jobs(employer_name: str, region_id: str) -> list[Job]:
    response = http_get(build_search_url(employer_name))
    return parse_jobs(response.text, employer_name, region_id)
