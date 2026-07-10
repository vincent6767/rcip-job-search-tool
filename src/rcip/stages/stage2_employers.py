import argparse
import json
from pathlib import Path

from rcip.adapters import fetch_employers_for_region
from rcip.adapters import north_okanagan_shuswap, west_kootenay  # noqa: F401 -- registers adapters
from rcip.config import RegionConfig
from rcip.db.connection import get_connection
from rcip.runlog import log_run

OUTPUT_PATH = "data/stage2_employers.json"

UPSERT_SQL = """
    INSERT INTO employers (region_id, employer_name, sector, careers_url, last_seen)
    VALUES (?, ?, ?, ?, datetime('now'))
    ON CONFLICT(region_id, employer_name) DO UPDATE SET
        sector = excluded.sector,
        careers_url = excluded.careers_url,
        last_seen = excluded.last_seen
"""


def _load_regions_from_db(conn, phase: int | None, province: str | None) -> list[RegionConfig]:
    query = (
        "SELECT id, name, province, phase, url, employer_list_url, intake_status, notes "
        "FROM regions WHERE 1=1"
    )
    params: list = []
    if phase is not None:
        query += " AND phase = ?"
        params.append(phase)
    if province is not None:
        query += " AND province = ?"
        params.append(province)
    rows = conn.execute(query, params).fetchall()
    return [RegionConfig(**dict(row)) for row in rows]


def run(args: argparse.Namespace) -> None:
    conn = get_connection()
    regions = _load_regions_from_db(conn, args.phase, args.province)

    status_counts = {"ok": 0, "not_implemented": 0, "failed": 0}
    added_total = 0
    removed_total = 0
    output_rows = []

    for region in regions:
        prev_names = {
            row["employer_name"]
            for row in conn.execute(
                "SELECT employer_name FROM employers WHERE region_id = ?", (region.id,)
            ).fetchall()
        }

        employers, status = fetch_employers_for_region(region)
        status_counts[status] += 1

        if status == "ok":
            current_names = {e.employer_name for e in employers}
            added = current_names - prev_names
            removed = prev_names - current_names
            added_total += len(added)
            removed_total += len(removed)
            if added or removed:
                print(f"[stage 2] {region.id}: +{len(added)} -{len(removed)} employers (diff vs previous run)")

            with conn:
                if removed:
                    conn.executemany(
                        "DELETE FROM employers WHERE region_id = ? AND employer_name = ?",
                        [(region.id, name) for name in removed],
                    )
                for e in employers:
                    conn.execute(UPSERT_SQL, (region.id, e.employer_name, e.sector, e.careers_url))
        # not_implemented/failed: leave this region's existing employer rows untouched
        # rather than treating "no data fetched" as "all employers removed".

        for row in conn.execute(
            "SELECT employer_name, sector, careers_url, first_seen, last_seen "
            "FROM employers WHERE region_id = ?",
            (region.id,),
        ).fetchall():
            output_rows.append(
                {
                    "region": region.id,
                    "employer_name": row["employer_name"],
                    "sector": row["sector"],
                    "careers_url": row["careers_url"],
                    "first_seen": row["first_seen"],
                    "last_seen": row["last_seen"],
                }
            )

    Path(OUTPUT_PATH).parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump(output_rows, f, indent=2)

    log_run(
        conn,
        stage="2",
        counts={
            "regions_processed": len(regions),
            **status_counts,
            "employers_total": len(output_rows),
            "employers_added": added_total,
            "employers_removed": removed_total,
        },
    )
    conn.close()
    print(f"[stage 2] {len(output_rows)} employers across {len(regions)} regions -> {OUTPUT_PATH}")
