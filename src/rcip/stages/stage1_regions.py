import argparse
import json
from dataclasses import asdict
from pathlib import Path

from rcip.config import RegionConfig, load_regions
from rcip.db.connection import get_connection
from rcip.runlog import log_run

OUTPUT_PATH = "data/stage1_regions.json"

UPSERT_SQL = """
    INSERT INTO regions (id, name, province, phase, url, employer_list_url, intake_status, notes, updated_at)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))
    ON CONFLICT(id) DO UPDATE SET
        name = excluded.name,
        province = excluded.province,
        phase = excluded.phase,
        url = excluded.url,
        employer_list_url = excluded.employer_list_url,
        intake_status = excluded.intake_status,
        notes = excluded.notes,
        updated_at = excluded.updated_at
"""


def filter_regions(
    regions: list[RegionConfig], phase: int | None, province: str | None
) -> list[RegionConfig]:
    if phase is not None:
        regions = [r for r in regions if r.phase == phase]
    if province is not None:
        regions = [r for r in regions if r.province == province]
    return regions


def run(args: argparse.Namespace) -> None:
    all_regions = load_regions()
    regions = filter_regions(all_regions, args.phase, args.province)

    conn = get_connection()
    with conn:
        for r in regions:
            conn.execute(
                UPSERT_SQL,
                (
                    r.id,
                    r.name,
                    r.province,
                    r.phase,
                    r.url,
                    r.employer_list_url,
                    r.intake_status,
                    r.notes,
                ),
            )

    Path(OUTPUT_PATH).parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_PATH, "w") as f:
        json.dump([asdict(r) for r in regions], f, indent=2)

    log_run(conn, stage="1", counts={"regions_processed": len(regions)})
    conn.close()

    print(f"[stage 1] {len(regions)} regions processed -> {OUTPUT_PATH}")
