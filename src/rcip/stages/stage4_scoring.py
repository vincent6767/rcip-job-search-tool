import argparse
import json
from pathlib import Path

from rcip import handoff
from rcip.config import UserConfig, load_users, load_weights
from rcip.db.connection import get_connection
from rcip.llm_client import MissingApiKeyError, get_client
from rcip.reporting.shortlist import write_shortlist
from rcip.resume import extract_resume
from rcip.runlog import log_run
from rcip.scoring.combine import combine_scores, compose_rationale
from rcip.scoring.location import mentions_remote, score_location
from rcip.scoring.salary import extract_salary, score_salary
from rcip.scoring.skills_fit import SkillsFitError, score_skills_fit
from rcip.scoring.title import score_title
from rcip.scoring.work_authorization import classify_work_authorization

OUTPUT_PATH_TEMPLATE = "data/stage4_scored_{user}.json"
SHORTLIST_PATH_TEMPLATE = "data/shortlist_{user}.md"

UPSERT_SCORED_JOB_SQL = """
    INSERT INTO scored_jobs (job_id, user, title, company, city, remote, region, job_url,
                              score, score_breakdown, salary, salary_estimated,
                              work_authorization, rationale, source, scored_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
    ON CONFLICT(job_id, user) DO UPDATE SET
        title = excluded.title,
        company = excluded.company,
        city = excluded.city,
        remote = excluded.remote,
        region = excluded.region,
        job_url = excluded.job_url,
        score = excluded.score,
        score_breakdown = excluded.score_breakdown,
        salary = excluded.salary,
        salary_estimated = excluded.salary_estimated,
        work_authorization = excluded.work_authorization,
        rationale = excluded.rationale,
        source = excluded.source,
        scored_at = excluded.scored_at
"""


def _jobs_needing_scoring(conn, user: str) -> list:
    # "new" and "unscored seen" jobs both just mean: no scored_jobs row for this
    # (job, user) pair yet -- a job already scored is skipped regardless of its
    # jobs.status, and a skills_fit failure leaves no row so it's retried next run.
    return conn.execute(
        """
        SELECT jobs.* FROM jobs
        LEFT JOIN scored_jobs ON scored_jobs.job_id = jobs.id AND scored_jobs.user = ?
        WHERE scored_jobs.id IS NULL
        """,
        (user,),
    ).fetchall()


def _score_one_job(
    conn,
    job_row,
    user_config: UserConfig,
    weights: dict,
    skills_score: float,
    skills_rationale: str,
) -> None:
    """Combines a skills_fit result with the recomputed deterministic sub-scores and
    upserts scored_jobs. skills_fit arrives as an argument -- from the skill's results
    file (finalize) or the legacy API path (run) -- so this function stays pure Python."""
    location_score, location_rationale = score_location(
        job_row["job_title"], job_row["job_description_text"], job_row["region_id"]
    )
    title_score, _ = score_title(job_row["job_title"], user_config.target_titles)
    salary_value, salary_estimated = extract_salary(job_row["job_description_text"])
    salary_score, _ = score_salary(salary_value, user_config.min_salary)
    work_auth_classification, work_auth_score, work_auth_rationale = classify_work_authorization(
        job_row["job_description_text"]
    )

    sub_scores = {
        "location": location_score,
        "title": title_score,
        "skills_fit": skills_score,
        "work_authorization": work_auth_score,
        "salary": salary_score,
    }
    overall_score = combine_scores(sub_scores, weights)
    rationale = compose_rationale(skills_rationale, location_score, location_rationale, work_auth_rationale)
    remote = mentions_remote(f"{job_row['job_title']} {job_row['job_description_text'] or ''}")

    with conn:
        conn.execute(
            UPSERT_SCORED_JOB_SQL,
            (
                job_row["id"],
                user_config.name,
                job_row["job_title"],
                job_row["employer_name"],
                None,  # city -- not extracted by any Stage 2/3 source in this build
                int(remote),
                job_row["region_id"],
                job_row["job_url"],
                overall_score,
                json.dumps(sub_scores),
                salary_value,
                int(salary_estimated),
                work_auth_classification,
                rationale,
                job_row["source"],
            ),
        )


def _write_user_output(conn, user_config: UserConfig) -> list[dict]:
    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT title, company, city, remote, region, job_url, score, score_breakdown, "
            "salary, salary_estimated, work_authorization, rationale, source "
            "FROM scored_jobs WHERE user = ? ORDER BY score DESC",
            (user_config.name,),
        ).fetchall()
    ]
    for row in rows:
        row["score_breakdown"] = json.loads(row["score_breakdown"])
        row["remote"] = bool(row["remote"])
        row["salary_estimated"] = bool(row["salary_estimated"])

    output_path = OUTPUT_PATH_TEMPLATE.format(user=user_config.name)
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)
    return rows


def _scoped_users(args: argparse.Namespace) -> dict[str, UserConfig]:
    users = load_users()
    if args.user is not None:
        if args.user not in users:
            raise ValueError(f"Unknown user '{args.user}' (see users.yaml)")
        users = {args.user: users[args.user]}
    return users


def prepare(args: argparse.Namespace) -> None:
    """Stage 4 prepare (v2): emits skills_fit_pending_<user>.json for the skill to score
    in-session. A resume extraction failure propagates and hard-stops the whole run --
    scoring against a missing resume would silently produce garbage for every job."""
    users = _scoped_users(args)
    conn = get_connection()

    for user_config in users.values():
        resume = extract_resume(user_config.resume_path, conn)
        jobs_to_score = _jobs_needing_scoring(conn, user_config.name)

        if not jobs_to_score:
            output_rows = _write_user_output(conn, user_config)
            write_shortlist(
                user_config.name, output_rows, SHORTLIST_PATH_TEMPLATE.format(user=user_config.name)
            )
            log_run(conn, stage="4-prepare", counts={"user": user_config.name, "jobs_pending": 0})
            print(
                f"[stage 4] {user_config.name}: nothing new to score -- "
                f"regenerated outputs ({len(output_rows)} total)"
            )
            continue

        pending_path = handoff.write_pending_file(
            user_config.name, resume.raw_text, jobs_to_score
        )
        log_run(
            conn,
            stage="4-prepare",
            counts={"user": user_config.name, "jobs_pending": len(jobs_to_score)},
        )
        print(
            f"[stage 4] {user_config.name}: {len(jobs_to_score)} jobs pending skills_fit "
            f"-> {pending_path}"
        )
        print(
            f"[stage 4] next: score {pending_path} in a Claude Code session, then run: "
            f"python run_pipeline.py --stage 4 --user {user_config.name} "
            f"--skills-fit-results {handoff.RESULTS_PATH_TEMPLATE.format(user=user_config.name)}"
        )

    conn.close()


def finalize(args: argparse.Namespace) -> None:
    """Stage 4 finalize (v2): validates a skills_fit results file, recomputes the four
    deterministic sub-scores, combines with weights, upserts scored_jobs, and writes the
    per-user outputs. Rejected records never halt the run -- their jobs simply stay
    pending for the next prepare."""
    if args.user is None:
        raise ValueError("--user is required with --skills-fit-results (one file per user)")
    user_config = _scoped_users(args)[args.user]
    weights = load_weights()
    conn = get_connection()

    pending = {row["id"]: row for row in _jobs_needing_scoring(conn, user_config.name)}
    already_scored = {
        row["job_id"]
        for row in conn.execute(
            "SELECT job_id FROM scored_jobs WHERE user = ?", (user_config.name,)
        ).fetchall()
    }

    records, rejected = handoff.read_results_file(args.skills_fit_results, user_config.name)

    scored_count = 0
    skipped_count = 0
    for record in records:
        job_row = pending.get(record["job_id"])
        if job_row is not None:
            _score_one_job(
                conn, job_row, user_config, weights, record["skills_fit"], record["rationale"]
            )
            scored_count += 1
        elif record["job_id"] in already_scored:
            skipped_count += 1  # re-ingesting an already-finalized file is a benign no-op
        else:
            rejected.append((record, "unknown job_id (not pending for this user)"))

    for raw, reason in rejected:
        raw_id = raw.get("job_id") if isinstance(raw, dict) else raw
        print(f"[stage 4] {user_config.name}: rejected record (job_id={raw_id!r}): {reason}")

    output_rows = _write_user_output(conn, user_config)
    write_shortlist(
        user_config.name, output_rows, SHORTLIST_PATH_TEMPLATE.format(user=user_config.name)
    )

    still_pending = len(pending) - scored_count
    log_run(
        conn,
        stage="4-finalize",
        counts={
            "user": user_config.name,
            "jobs_scored": scored_count,
            "jobs_skipped": skipped_count,
            "jobs_rejected": len(rejected),
            "jobs_still_pending": still_pending,
            "jobs_total_scored": len(output_rows),
        },
    )
    print(
        f"[stage 4] {user_config.name}: {scored_count} scored, {len(rejected)} rejected, "
        f"{still_pending} still pending -> {OUTPUT_PATH_TEMPLATE.format(user=user_config.name)} "
        f"({len(output_rows)} total)"
    )
    conn.close()


def run(args: argparse.Namespace) -> None:
    weights = load_weights()
    users = load_users()
    if args.user is not None:
        if args.user not in users:
            raise ValueError(f"Unknown user '{args.user}' (see users.yaml)")
        users = {args.user: users[args.user]}

    try:
        get_client()  # fail fast: validate ANTHROPIC_API_KEY once, not job-by-job
    except MissingApiKeyError as exc:
        print(f"[stage 4] {exc}")
        raise SystemExit(1) from exc

    conn = get_connection()

    for user_config in users.values():
        resume = extract_resume(user_config.resume_path, conn)
        jobs_to_score = _jobs_needing_scoring(conn, user_config.name)

        scored_count = 0
        failed_count = 0
        for job_row in jobs_to_score:
            try:
                skills_score, skills_rationale = score_skills_fit(
                    resume.raw_text, job_row["job_title"], job_row["job_description_text"]
                )
            except SkillsFitError:
                failed_count += 1
                print(
                    f"[stage 4] {user_config.name}: job {job_row['id']} "
                    f"({job_row['job_title']}) skills_fit failed"
                )
                continue
            _score_one_job(conn, job_row, user_config, weights, skills_score, skills_rationale)
            scored_count += 1

        output_rows = _write_user_output(conn, user_config)
        write_shortlist(user_config.name, output_rows, SHORTLIST_PATH_TEMPLATE.format(user=user_config.name))

        log_run(
            conn,
            stage="4",
            counts={
                "user": user_config.name,
                "jobs_considered": len(jobs_to_score),
                "jobs_scored": scored_count,
                "jobs_failed": failed_count,
                "jobs_total_scored": len(output_rows),
            },
        )
        print(
            f"[stage 4] {user_config.name}: {scored_count} scored, {failed_count} failed "
            f"-> {OUTPUT_PATH_TEMPLATE.format(user=user_config.name)} ({len(output_rows)} total)"
        )

    conn.close()
