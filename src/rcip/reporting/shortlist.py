from pathlib import Path

# Fixed top-N per user regardless of score, per the build plan's decision -- kept as a
# single named constant so it's easy to retune later without being a whole feature.
SHORTLIST_CUTOFF = 25


def generate_shortlist_markdown(user: str, scored_jobs: list[dict]) -> str:
    """`scored_jobs` is assumed already sorted descending by score (as Stage 4 writes
    it). Zero jobs produces a valid, human-readable empty shortlist -- never an error."""
    top_jobs = scored_jobs[:SHORTLIST_CUTOFF]

    lines = [f"# Shortlist for {user}", ""]
    if not top_jobs:
        lines.append("No scored jobs yet.")
        return "\n".join(lines) + "\n"

    for i, job in enumerate(top_jobs, start=1):
        lines.append(f"## {i}. {job['title']} — {job['company']} (score: {job['score']:.1f})")
        lines.append("")
        if job.get("job_url"):
            lines.append(f"- **Link:** {job['job_url']}")
        if job.get("city"):
            lines.append(f"- **Location:** {job['city']}")
        lines.append(f"- **Region:** {job.get('region', 'unknown')}")
        salary = job.get("salary")
        salary_text = f"${salary:,.0f}" if salary is not None else "not found"
        if job.get("salary_estimated"):
            salary_text += " (estimated)"
        lines.append(f"- **Salary:** {salary_text}")
        lines.append(f"- **Work authorization:** {job.get('work_authorization')}")
        lines.append(f"- **Rationale:** {job.get('rationale')}")
        lines.append("")

    return "\n".join(lines) + "\n"


def write_shortlist(user: str, scored_jobs: list[dict], output_path: str) -> None:
    content = generate_shortlist_markdown(user, scored_jobs)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(content)
