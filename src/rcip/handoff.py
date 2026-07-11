"""The pending/results file contract between Stage 4's Python halves and the
rcip-job-search skill: prepare writes skills_fit_pending_<user>.json, Claude scores it
in-session, finalize validates skills_fit_results_<user>.json (see spec.md Stage 4).
All file I/O here is explicit utf-8 -- the Windows default encoding would corrupt
non-ASCII JD text."""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

PENDING_PATH_TEMPLATE = "data/skills_fit_pending_{user}.json"
RESULTS_PATH_TEMPLATE = "data/skills_fit_results_{user}.json"
DEFAULT_JD_MAX_CHARS = 6000


def jd_max_chars() -> int:
    return int(os.environ.get("RCIP_JD_MAX_CHARS", DEFAULT_JD_MAX_CHARS))


def trim_jd(text: str | None) -> str | None:
    """Trims a job description before it enters Claude's context: horizontal whitespace
    runs collapse to one space, blank-line runs to one newline, then a hard cap at
    RCIP_JD_MAX_CHARS. Python pays for this cleanup so tokens don't (spec.md Token
    economy rule 1)."""
    if text is None:
        return None
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{2,}", "\n", text).strip()
    return text[: jd_max_chars()]


def write_pending_file(user: str, resume_text: str, job_rows, path: str | None = None) -> str | None:
    """Writes the pending file for one user, or returns None (writing nothing) when no
    jobs need scoring. `job_rows` are `jobs` table rows (sqlite3.Row)."""
    if not job_rows:
        return None
    path = path or PENDING_PATH_TEMPLATE.format(user=user)
    payload = {
        "user": user,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "resume_text": resume_text,
        "jobs": [
            {
                "job_id": row["id"],
                "job_title": row["job_title"],
                "employer_name": row["employer_name"],
                "job_description_text": trim_jd(row["job_description_text"]),
            }
            for row in job_rows
        ],
    }
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
    return path
