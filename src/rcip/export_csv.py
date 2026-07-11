import argparse
import csv
import json
from pathlib import Path

from rcip.config import load_users

# Matches spec.md's Stage 4 output record field list exactly (F5: "no new fields, no
# new logic beyond format conversion").
FIELDNAMES = [
    "title",
    "company",
    "city",
    "remote",
    "region",
    "job_url",
    "score",
    "score_breakdown",
    "salary",
    "salary_estimated",
    "work_authorization",
    "rationale",
    "source",
]

STAGE4_JSON_PATH_TEMPLATE = "data/stage4_scored_{user}.json"
CSV_PATH_TEMPLATE = "data/stage4_scored_{user}.csv"


def export_user_csv(user: str, input_path: str | None = None, output_path: str | None = None) -> int:
    """Converts stage4_scored_<user>.json to CSV -- a plain format conversion, one row
    per job. Returns the row count written. `score_breakdown` (a dict in the JSON) is
    serialized to a JSON string cell so it fits a flat CSV row without losing data."""
    input_path = input_path or STAGE4_JSON_PATH_TEMPLATE.format(user=user)
    output_path = output_path or CSV_PATH_TEMPLATE.format(user=user)

    with open(input_path) as f:
        rows = json.load(f)

    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        for row in rows:
            csv_row = {key: row.get(key) for key in FIELDNAMES}
            csv_row["score_breakdown"] = json.dumps(row.get("score_breakdown", {}))
            writer.writerow(csv_row)

    return len(rows)


def run(args: argparse.Namespace) -> None:
    users = load_users()
    if args.user is not None:
        if args.user not in users:
            raise ValueError(f"Unknown user '{args.user}' (see users.yaml)")
        users = {args.user: users[args.user]}

    for user in users:
        count = export_user_csv(user)
        print(f"[export] {user}: {count} rows -> {CSV_PATH_TEMPLATE.format(user=user)}")
