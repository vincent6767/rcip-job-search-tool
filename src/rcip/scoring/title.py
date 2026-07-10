from rapidfuzz import fuzz


def score_title(job_title: str, target_titles: list[str]) -> tuple[float, str]:
    if not target_titles:
        return 0.0, "No target titles configured for this user."

    best_title = target_titles[0]
    best_score = 0.0
    for target in target_titles:
        candidate_score = fuzz.WRatio(job_title, target)
        if candidate_score > best_score:
            best_score = candidate_score
            best_title = target

    score = round(best_score, 1)
    return score, f"Closest target title match: '{best_title}' ({score:.0f}% similarity to '{job_title}')."
