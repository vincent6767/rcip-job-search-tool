def combine_scores(sub_scores: dict[str, float], weights: dict[str, float]) -> float:
    total = sum(sub_scores[key] * weights[key] for key in weights)
    return round(total, 1)


def compose_rationale(
    skills_rationale: str,
    location_score: float,
    location_rationale: str,
    work_authorization_rationale: str,
) -> str:
    """1-2 sentence rationale per spec.md Stage 4: leads with the skills_fit summary
    (matched/missing skills) and the work-authorization signal; only mentions location
    when it's not a plain exact match, to keep the common case concise."""
    parts = [skills_rationale]
    if location_score < 100:
        parts.append(location_rationale)
    parts.append(work_authorization_rationale)
    return " ".join(parts)
