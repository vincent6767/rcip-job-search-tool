from bs4 import BeautifulSoup

from rcip.adapters import register
from rcip.adapters.base import Employer
from rcip.config import RegionConfig
from rcip.http_client import get as http_get

# The real employer list lives in <table class="has-fixed-layout"> blocks, one per sector,
# each preceded by an <h4 class="c-accordion__title"> sector heading -- everything else on
# the page (nav, breadcrumbs, intro copy) is not part of the list. Scoping to this structure,
# rather than walking every h2/h3/li on the page, is what actually finds the ~266 designated
# employers instead of picking up nav links and paragraph text as "employers."
SECTOR_HEADING_CLASS = "c-accordion__title"
EMPLOYER_TABLE_CLASS = "has-fixed-layout"
HEADER_ROW_TEXT = "employer name"
DESIGNATED_LIST_HEADING_MARKER = "designated employer list"
DEDESIGNATED_HEADING_MARKER = "de-designated"


def parse_employers(html: str) -> list[Employer]:
    """Scoped to the section between the "...Designated Employer List" h2 and the
    "De-designated Employers" h2, so employers that have lost their designation aren't
    included as currently active. No per-employer careers URLs are listed on this page,
    so careers_url is always None here."""
    soup = BeautifulSoup(html, "lxml")

    start = next(
        (h2 for h2 in soup.find_all("h2") if DESIGNATED_LIST_HEADING_MARKER in h2.get_text(strip=True).lower()),
        None,
    )
    if start is None:
        return []

    employers: list[Employer] = []
    current_sector: str | None = None
    for element in start.find_all_next():
        if element.name == "h2":
            if DEDESIGNATED_HEADING_MARKER in element.get_text(strip=True).lower():
                break
            continue
        if element.name == "h4" and SECTOR_HEADING_CLASS in (element.get("class") or []):
            current_sector = element.get_text(strip=True)
        elif element.name == "table" and EMPLOYER_TABLE_CLASS in (element.get("class") or []):
            for row in element.find_all("tr"):
                name = row.get_text(strip=True)
                if not name or name.lower() == HEADER_ROW_TEXT:
                    continue
                employers.append(Employer(employer_name=name, sector=current_sector, careers_url=None))
    return employers


@register("west_kootenay")
def fetch_employers(region_config: RegionConfig) -> list[Employer]:
    url = region_config.employer_list_url or region_config.url
    response = http_get(url)
    return parse_employers(response.text)
