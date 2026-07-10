import re

HOURS_PER_YEAR = 2080  # 40hr/week x 52 weeks, standard full-time estimate

HOURLY_PATTERN = re.compile(
    r"\$([\d,]+(?:\.\d+)?)\s*(?:-|to)?\s*\$?([\d,]+(?:\.\d+)?)?\s*(?:/|per)\s*(?:hour|hr)",
    re.IGNORECASE,
)
ANNUAL_RANGE_PATTERN = re.compile(
    r"\$([\d,]+(?:\.\d+)?)\s*(?:-|to)\s*\$?([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)
ANNUAL_SINGLE_PATTERN = re.compile(
    r"\$([\d,]+(?:\.\d+)?)\s*(?:/|per)\s*(?:year|yr|annum|annually)",
    re.IGNORECASE,
)
BARE_AMOUNT_PATTERN = re.compile(r"\$([\d,]+(?:\.\d+)?)")
BARE_AMOUNT_MIN_ANNUAL = 1000  # below this, a bare "$N" is too ambiguous to guess is annual


def _to_float(raw: str) -> float:
    return float(raw.replace(",", ""))


def extract_salary(text: str | None) -> tuple[float | None, bool]:
    """Best-effort regex extraction of an annual salary estimate from free-text job
    descriptions. Returns (annual_salary, salary_estimated). Real postings vary too much
    for full coverage -- returns (None, False) rather than guessing when nothing
    recognizable is found."""
    if not text:
        return None, False

    hourly_match = HOURLY_PATTERN.search(text)
    if hourly_match:
        low = _to_float(hourly_match.group(1))
        high = _to_float(hourly_match.group(2)) if hourly_match.group(2) else low
        hourly_rate = (low + high) / 2
        return round(hourly_rate * HOURS_PER_YEAR, 2), True

    range_match = ANNUAL_RANGE_PATTERN.search(text)
    if range_match:
        low = _to_float(range_match.group(1))
        high = _to_float(range_match.group(2))
        return round((low + high) / 2, 2), False

    single_match = ANNUAL_SINGLE_PATTERN.search(text)
    if single_match:
        return _to_float(single_match.group(1)), False

    bare_match = BARE_AMOUNT_PATTERN.search(text)
    if bare_match:
        amount = _to_float(bare_match.group(1))
        if amount >= BARE_AMOUNT_MIN_ANNUAL:
            return amount, False

    return None, False


def score_salary(salary: float | None, min_salary: float) -> tuple[float, str]:
    if salary is None:
        return 50.0, "No salary information found in the posting; scored as neutral pending manual review."
    if salary >= min_salary:
        return 100.0, f"Posted/estimated salary ${salary:,.0f} meets or exceeds the ${min_salary:,.0f} minimum."

    ratio = salary / min_salary if min_salary else 0.0
    score = max(0.0, min(100.0, round(ratio * 100, 1)))
    return score, (
        f"Posted/estimated salary ${salary:,.0f} is below the ${min_salary:,.0f} minimum "
        f"({score:.0f}% of threshold)."
    )
