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


class HandoffError(ValueError):
    """A results file is unusable as a whole (missing, bad JSON, wrong user) --
    distinct from per-record rejections, which never halt a finalize run."""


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


def read_results_file(path: str, expected_user: str) -> tuple[list[dict], list[tuple[object, str]]]:
    """Reads and shape-validates a skills_fit results file. Returns (records, rejected):
    records are {"job_id": int, "skills_fit": float clamped to 0-100, "rationale": str};
    rejected are (raw_record, reason) pairs. Per-record problems reject just that record;
    file-level problems raise HandoffError. Whether a job_id is actually pending for the
    user is the caller's classification to make -- this function only knows the file."""
    try:
        with open(path, encoding="utf-8") as f:
            payload = json.load(f)
    except FileNotFoundError:
        raise HandoffError(f"results file not found: {path}") from None
    except json.JSONDecodeError as exc:
        raise HandoffError(f"results file is not valid JSON: {path} ({exc})") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise HandoffError(f"results file missing top-level 'results' list: {path}")
    if payload.get("user") != expected_user:
        raise HandoffError(
            f"results file is for user '{payload.get('user')}', expected '{expected_user}': {path}"
        )

    records: list[dict] = []
    rejected: list[tuple[object, str]] = []
    seen_ids: set[int] = set()
    for raw in payload["results"]:
        reason = None
        if not isinstance(raw, dict):
            reason = "record is not an object"
        else:
            job_id = raw.get("job_id")
            score = raw.get("skills_fit")
            rationale = raw.get("rationale")
            if not isinstance(job_id, int) or isinstance(job_id, bool):
                reason = "missing or non-integer job_id"
            elif job_id in seen_ids:
                reason = "duplicate job_id in results file"
            elif isinstance(score, bool) or not isinstance(score, (int, float)):
                reason = "skills_fit is not a number"
            elif not isinstance(rationale, str) or not rationale.strip():
                reason = "rationale is missing or empty"
        if reason is not None:
            rejected.append((raw, reason))
            continue
        seen_ids.add(job_id)
        records.append(
            {
                "job_id": job_id,
                "skills_fit": max(0.0, min(100.0, float(score))),
                "rationale": rationale.strip(),
            }
        )
    return records, rejected
