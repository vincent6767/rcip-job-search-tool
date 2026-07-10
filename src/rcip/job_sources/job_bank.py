from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

from rcip.http_client import get as http_get
from rcip.models import Job

JOB_BANK_SEARCH_URL = "https://www.jobbank.gc.ca/jobsearch/jobsearch"
JOB_BANK_ORIGIN = "https://www.jobbank.gc.ca"
# Job Bank's individual posting pages live under this stable path; used to distinguish
# actual job postings from the rest of a search-results page's links.
JOB_POSTING_PATH_MARKER = "/jobsearch/jobposting/"


def build_search_url(employer_name: str) -> str:
    return f"{JOB_BANK_SEARCH_URL}?searchstring={quote(employer_name)}"


def parse_jobs(html: str, employer_name: str, region_id: str) -> list[Job]:
    soup = BeautifulSoup(html, "lxml")
    seen_urls: set[str] = set()
    jobs: list[Job] = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if JOB_POSTING_PATH_MARKER not in href:
            continue
        text = a.get_text(strip=True)
        if not text:
            continue
        url = urljoin(JOB_BANK_ORIGIN, href)
        if url in seen_urls:
            continue
        seen_urls.add(url)
        jobs.append(
            Job(
                employer_name=employer_name,
                region_id=region_id,
                job_title=text,
                job_url=url,
                job_description_text=None,
                source="job_bank",
            )
        )
    return jobs


def fetch_jobs(employer_name: str, region_id: str) -> list[Job]:
    response = http_get(build_search_url(employer_name))
    return parse_jobs(response.text, employer_name, region_id)
