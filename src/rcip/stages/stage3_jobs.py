import argparse
import json
from pathlib import Path

from rcip.db.connection import get_connection
from rcip.db.queries import load_regions_from_db
from rcip.job_sources import fetch_jobs_for_employer
from rcip.models import diff_jobs
from rcip.runlog import log_run

OUTPUT_PATH = "data/stage3_jobs.json"

UPSERT_JOB_SQL = """
    INSERT INTO jobs (stable_id, employer_id, employer_name, region_id, job_title, job_url,
                       job_description_text, source, posted_date, status, last_seen)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
    ON CONFLICT(stable_id) DO UPDATE SET
        job_title = excluded.job_title,
        job_url = excluded.job_url,
        job_description_text = excluded.job_description_text,
        source = excluded.source,
        posted_date = excluded.posted_date,
        status = 'seen',
        last_seen = excluded.last_seen
"""


def run(args: argparse.Namespace) -> None:
    conn = get_connection()
    regions = load_regions_from_db(conn, args.phase, args.province)

    status_counts = {"ok": 0, "failed": 0}
    cached_count = 0
    new_total = 0
    employers_processed = 0
    output_rows = []

    for region in regions:
        employer_rows = conn.execute(
            "SELECT id, employer_name, careers_url FROM employers WHERE region_id = ?",
            (region.id,),
        ).fetchall()

        for employer in employer_rows:
            employers_processed += 1
            employer_id = employer["id"]
            employer_name = employer["employer_name"]
            careers_url = employer["careers_url"]

            fetched_jobs, status, was_cached = fetch_jobs_for_employer(
                conn, employer_name, careers_url, region.id, force_refresh=args.force_refresh
            )
            status_counts[status] += 1
            if was_cached:
                cached_count += 1

            if status == "ok" and not was_cached:
                existing_stable_ids = {
                    row["stable_id"]
                    for row in conn.execute(
                        "SELECT stable_id FROM jobs WHERE employer_id = ?", (employer_id,)
                    ).fetchall()
                }
                classified = diff_jobs(fetched_jobs, existing_stable_ids)
                fetched_stable_ids = {job.stable_id() for job in fetched_jobs}
                removed_stable_ids = existing_stable_ids - fetched_stable_ids
                new_total += sum(1 for _, job_status in classified if job_status == "new")

                with conn:
                    if removed_stable_ids:
                        # Soft-delete, never DELETE: scored_jobs rows reference jobs
                        # (FK), and scoring history must survive a posting vanishing.
                        # Stage 4 excludes 'removed' jobs from scoring and outputs; a
                        # reappearing stable_id is resurrected by the upsert's
                        # status='seen'.
                        conn.executemany(
                            "UPDATE jobs SET status = 'removed' "
                            "WHERE employer_id = ? AND stable_id = ?",
                            [(employer_id, sid) for sid in removed_stable_ids],
                        )
                    for job, job_status in classified:
                        conn.execute(
                            UPSERT_JOB_SQL,
                            (
                                job.stable_id(),
                                employer_id,
                                job.employer_name,
                                job.region_id,
                                job.job_title,
                                job.job_url,
                                job.job_description_text,
                                job.source,
                                job.posted_date,
                                job_status,
                            ),
                        )
            # status == "failed" or was_cached: leave this employer's existing job rows
            # untouched -- a transient failure never wipes previously known postings, and
            # unchanged content skips reprocessing entirely (Task 8/15 cache reuse).

            for row in conn.execute(
                "SELECT employer_name, region_id, job_title, job_url, job_description_text, "
                "source, posted_date, first_seen, status FROM jobs WHERE employer_id = ?",
                (employer_id,),
            ).fetchall():
                output_rows.append(
                    {
                        "employer_name": row["employer_name"],
                        "region": row["region_id"],
                        "job_title": row["job_title"],
                        "job_url": row["job_url"],
                        "job_description_text": row["job_description_text"],
                        "source": row["source"],
                        "posted_date": row["posted_date"],
                        "first_seen": row["first_seen"],
                        "status": row["status"],
                    }
                )

    Path(OUTPUT_PATH).parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump(output_rows, f, indent=2)

    log_run(
        conn,
        stage="3",
        counts={
            "regions_processed": len(regions),
            "employers_processed": employers_processed,
            **status_counts,
            "cached": cached_count,
            "jobs_found": len(output_rows),
            "jobs_new": new_total,
        },
    )
    conn.close()
    print(f"[stage 3] {len(output_rows)} jobs across {len(regions)} regions -> {OUTPUT_PATH}")
