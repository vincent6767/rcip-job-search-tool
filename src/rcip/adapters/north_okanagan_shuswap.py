import re
from datetime import date, datetime
from io import BytesIO
from urllib.parse import urljoin

import pdfplumber
from bs4 import BeautifulSoup

from rcip.adapters import register
from rcip.adapters.base import Employer
from rcip.config import RegionConfig
from rcip.http_client import get as http_get

PDF_LINK_PATTERN = re.compile(r"Designated-Employer-List-(.+?)\.pdf$", re.IGNORECASE)
ORDINAL_SUFFIX_PATTERN = re.compile(r"(\d+)(st|nd|rd|th)", re.IGNORECASE)
TRAILING_DEDUP_SUFFIX_PATTERN = re.compile(r"-\d+$")

# Where the "Business Name" / "Sector" column split falls in the source PDF's x-coordinate
# space (name column starts ~72pt, sector column starts ~320pt) -- see
# tests/fixtures/nos_employer_list.pdf for the layout this was tuned against.
COLUMN_SPLIT_X = 250
HEADER_ROW_PREFIX = "business name"


def _parse_date_from_filename(date_fragment: str) -> date | None:
    # Try the fragment as-is first, then with a trailing "-1"/"-2" WordPress re-upload
    # dedup suffix stripped -- in that order, since blindly stripping trailing "-\d+"
    # first would also chew off the date's own year (e.g. the "-2026" in
    # "March-31-2026").
    candidates = dict.fromkeys([date_fragment, TRAILING_DEDUP_SUFFIX_PATTERN.sub("", date_fragment)])
    for candidate in candidates:
        cleaned = ORDINAL_SUFFIX_PATTERN.sub(r"\1", candidate)  # "31st" -> "31"
        for fmt in ("%B-%d-%Y", "%b-%d-%Y"):
            try:
                return datetime.strptime(cleaned, fmt).date()
            except ValueError:
                continue
    return None


def find_current_pdf_url(index_html: str, base_url: str) -> str | None:
    """The employer list is republished as a dated PDF roughly monthly with no fixed
    filename (8+ distinct dated versions observed spanning May 2025-March 2026) -- this
    discovers the most recently dated PDF link on the index page rather than assuming a
    hardcoded filename."""
    soup = BeautifulSoup(index_html, "lxml")
    candidates: list[tuple[str, date | None]] = []
    for a in soup.find_all("a", href=True):
        href = a["href"]
        match = PDF_LINK_PATTERN.search(href)
        if match:
            candidates.append((urljoin(base_url, href), _parse_date_from_filename(match.group(1))))

    if not candidates:
        return None

    dated = [c for c in candidates if c[1] is not None]
    if dated:
        return max(dated, key=lambda c: c[1])[0]
    return candidates[0][0]  # no filename dates parsed -- fall back to first match found


def parse_employers(pdf_bytes: bytes) -> list[Employer]:
    employers: list[Employer] = []
    with pdfplumber.open(BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            words = page.extract_words()
            if not words:
                continue
            lines: dict[int, list[dict]] = {}
            for w in words:
                lines.setdefault(round(w["top"]), []).append(w)

            seen_header = False
            for line_key in sorted(lines):
                line_words = sorted(lines[line_key], key=lambda w: w["x0"])
                line_text = " ".join(w["text"] for w in line_words).strip()
                if not line_text:
                    continue
                if not seen_header:
                    if line_text.lower().startswith(HEADER_ROW_PREFIX):
                        seen_header = True
                    continue

                name = " ".join(w["text"] for w in line_words if w["x0"] < COLUMN_SPLIT_X).strip()
                sector = " ".join(w["text"] for w in line_words if w["x0"] >= COLUMN_SPLIT_X).strip() or None
                if name:
                    employers.append(Employer(employer_name=name, sector=sector, careers_url=None))
    return employers


@register("north_okanagan_shuswap")
def fetch_employers(region_config: RegionConfig) -> list[Employer]:
    index_response = http_get(region_config.url)
    pdf_url = find_current_pdf_url(index_response.text, region_config.url)
    if pdf_url is None:
        raise ValueError(
            f"no designated-employer-list PDF link found on index page {region_config.url}"
        )
    pdf_response = http_get(pdf_url)
    return parse_employers(pdf_response.content)
