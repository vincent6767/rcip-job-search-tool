REMOTE_KEYWORDS = ["remote", "work from home", "work-from-home", "wfh", "hybrid"]


def mentions_remote(text: str) -> bool:
    lowered = text.lower()
    return any(keyword in lowered for keyword in REMOTE_KEYWORDS)


def score_location(
    job_title: str, job_description_text: str | None, region_id: str | None
) -> tuple[float, str]:
    """Strategic gate per spec.md Stage 4: every job in the `jobs` table already comes from
    a designated employer inside a known RCIP region (Stage 3 only sources from there), so
    region_id is normally set and this is an exact match -- the one thing that weakens it is
    the posting itself signaling remote/hybrid work, which loosens the on-the-ground tie the
    RCIP program requires."""
    if not region_id:
        return 0.0, "Job is not associated with any RCIP-designated region."

    combined_text = f"{job_title} {job_description_text or ''}"
    if mentions_remote(combined_text):
        return 50.0, (
            f"Job is with an RCIP-designated employer in region '{region_id}', but the "
            "posting mentions remote/hybrid work, weakening the on-the-ground regional tie."
        )
    return (
        100.0,
        f"Job is with an RCIP-designated employer in region '{region_id}', an exact regional match.",
    )
