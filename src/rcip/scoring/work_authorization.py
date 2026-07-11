# Checked in this order -- an explicit exclusion is a stronger, more specific signal and
# takes priority in the unlikely case both kinds of language appear in one posting.
EXCLUDES_KEYWORDS = [
    "not eligible for sponsorship",
    "no sponsorship",
    "cannot sponsor",
    "will not sponsor",
    "must be legally entitled to work in canada",
    "must be eligible to work in canada without sponsorship",
    "canadian citizens and permanent residents only",
    "citizens and permanent residents only",
]
LMIA_FRIENDLY_KEYWORDS = [
    "lmia",
    "labour market impact assessment",
    "labor market impact assessment",
    "sponsorship available",
    "open to sponsorship",
    "will sponsor",
    "temporary foreign worker",
    "work permit support",
    "rcip",
]

SCORE_BY_CLASSIFICATION = {
    "excludes_sponsorship": 0.0,
    "not_mentioned": 50.0,
    "lmia_friendly": 100.0,
}


def classify_work_authorization(text: str | None) -> tuple[str, float, str]:
    if not text:
        return (
            "not_mentioned",
            SCORE_BY_CLASSIFICATION["not_mentioned"],
            "No work-authorization/sponsorship language found in the posting.",
        )

    lowered = text.lower()
    for keyword in EXCLUDES_KEYWORDS:
        if keyword in lowered:
            return (
                "excludes_sponsorship",
                SCORE_BY_CLASSIFICATION["excludes_sponsorship"],
                f"Posting explicitly excludes sponsorship (matched: '{keyword}').",
            )
    for keyword in LMIA_FRIENDLY_KEYWORDS:
        if keyword in lowered:
            return (
                "lmia_friendly",
                SCORE_BY_CLASSIFICATION["lmia_friendly"],
                f"Posting signals LMIA/sponsorship openness (matched: '{keyword}').",
            )
    return (
        "not_mentioned",
        SCORE_BY_CLASSIFICATION["not_mentioned"],
        "No explicit sponsorship/LMIA language found in the posting.",
    )
