from bs4 import BeautifulSoup

from rcip.adapters import register
from rcip.adapters.base import Employer
from rcip.config import RegionConfig
from rcip.http_client import get as http_get

SECTOR_HEADING_TAGS = ["h2", "h3"]


def parse_employers(html: str) -> list[Employer]:
    """West Kootenay's designated-employers page is a plain HTML page with employers
    grouped under sector headings (h2/h3) as <li> items -- no per-employer careers URLs
    are listed, so careers_url is always None here."""
    soup = BeautifulSoup(html, "lxml")
    employers: list[Employer] = []
    current_sector: str | None = None
    for element in soup.find_all(SECTOR_HEADING_TAGS + ["li"]):
        if element.name in SECTOR_HEADING_TAGS:
            current_sector = element.get_text(strip=True)
        else:
            name = element.get_text(strip=True)
            if name:
                employers.append(Employer(employer_name=name, sector=current_sector, careers_url=None))
    return employers


@register("west_kootenay")
def fetch_employers(region_config: RegionConfig) -> list[Employer]:
    url = region_config.employer_list_url or region_config.url
    response = http_get(url)
    return parse_employers(response.text)
