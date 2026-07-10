from urllib.parse import urljoin

from bs4 import BeautifulSoup

from rcip.models import Job

# No common ATS was found among the real BC employers researched for this build (Interior
# Health, Nelson Toyota, Doane Grant Thornton, Kootenay Career Development Society), so this
# is a best-effort generic heuristic, not a precise parser -- it is expected to miss some
# postings and occasionally pick up noise on pages with unusual markup. Task 14's Job Bank
# fallback exists specifically to cover what this misses.
JOB_CONTAINER_KEYWORDS = ["job", "career", "posting", "opening", "vacanc", "position"]
NAV_LINK_BLOCKLIST = {
    "home",
    "about",
    "about us",
    "contact",
    "contact us",
    "privacy policy",
    "privacy",
    "terms",
    "terms of service",
    "terms & conditions",
    "sitemap",
    "login",
    "sign in",
    "search",
    "menu",
    "careers",
    "jobs",
}
MAX_TITLE_LENGTH = 120


def _looks_like_job_container(tag) -> bool:
    class_attr = tag.get("class") or []
    id_attr = tag.get("id") or ""
    attrs = (" ".join(class_attr) + " " + id_attr).lower()
    return any(keyword in attrs for keyword in JOB_CONTAINER_KEYWORDS)


def parse_jobs(html: str, base_url: str, employer_name: str, region_id: str) -> list[Job]:
    soup = BeautifulSoup(html, "lxml")

    containers = [tag for tag in soup.find_all(True) if _looks_like_job_container(tag)]
    search_scopes = containers if containers else [soup]

    seen_urls: set[str] = set()
    jobs: list[Job] = []
    for scope in search_scopes:
        for a in scope.find_all("a", href=True):
            text = a.get_text(strip=True)
            href = a["href"]
            if not text or not href or href.startswith("#"):
                continue
            if len(text) > MAX_TITLE_LENGTH:
                continue
            if text.lower() in NAV_LINK_BLOCKLIST:
                continue
            url = urljoin(base_url, href)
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
                    source="careers_page",
                )
            )
    return jobs
