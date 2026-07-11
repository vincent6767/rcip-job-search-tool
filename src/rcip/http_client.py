import logging
import os
import time
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests

logger = logging.getLogger(__name__)

# Honest, descriptive UA per spec.md Stage 3 ("set a descriptive User-Agent") -- this is a
# personal, non-commercial job-search research tool, not a general-purpose or disguised
# crawler. No personal contact details are embedded here since this header is broadcast to
# every external site the pipeline fetches from; set RCIP_CONTACT_URL if a maintainer
# contact link is ever wanted here.
DEFAULT_USER_AGENT = "RCIPJobSearchBot/0.1 (personal, non-commercial RCIP job-search research tool)"

_last_request_at: dict[str, float] = {}
_robots_cache: dict[str, RobotFileParser] = {}


class RobotsDisallowed(Exception):
    pass


def reset_state() -> None:
    """Clears rate-limit and robots.txt caches. Used between test cases."""
    _last_request_at.clear()
    _robots_cache.clear()


def _rate_limit_seconds() -> float:
    return float(os.environ.get("RCIP_RATE_LIMIT_SECONDS", "2"))


def _domain(url: str) -> str:
    return urlparse(url).netloc


def _wait_for_rate_limit(url: str) -> None:
    domain = _domain(url)
    delay = _rate_limit_seconds()
    last = _last_request_at.get(domain)
    now = time.monotonic()
    if last is not None:
        elapsed = now - last
        if elapsed < delay:
            time.sleep(delay - elapsed)
    _last_request_at[domain] = time.monotonic()


def _get_robots_parser(url: str) -> RobotFileParser:
    domain = _domain(url)
    if domain not in _robots_cache:
        parser = RobotFileParser()
        robots_url = f"{urlparse(url).scheme}://{domain}/robots.txt"
        try:
            resp = requests.get(robots_url, headers={"User-Agent": DEFAULT_USER_AGENT}, timeout=10)
            if resp.status_code == 200:
                parser.parse(resp.text.splitlines())
            # Any other status (404, etc.) leaves no rules parsed, which is permissive
            # below -- absence of robots.txt does not mean "disallow".
        except requests.RequestException:
            logger.warning("[http_client] could not fetch robots.txt for %s", domain)
        # RobotFileParser.can_fetch() defaults to *deny* until .modified() has been
        # called (it checks self.last_checked, set only by .modified()/.read()) --
        # without this, every request would be silently blocked regardless of what
        # robots.txt actually says.
        parser.modified()
        _robots_cache[domain] = parser
    return _robots_cache[domain]


def get(url: str, timeout: int = 20) -> requests.Response:
    """Rate-limited, robots.txt-respecting GET with a descriptive User-Agent.

    Raises RobotsDisallowed if robots.txt disallows this path, or requests.HTTPError for
    non-2xx responses. Callers (adapters/job sources) catch these and log failed/skip --
    this function itself never silently swallows an error.
    """
    parser = _get_robots_parser(url)
    if not parser.can_fetch(DEFAULT_USER_AGENT, url):
        raise RobotsDisallowed(f"robots.txt disallows fetching {url}")

    _wait_for_rate_limit(url)
    response = requests.get(url, headers={"User-Agent": DEFAULT_USER_AGENT}, timeout=timeout)
    response.raise_for_status()
    return response
