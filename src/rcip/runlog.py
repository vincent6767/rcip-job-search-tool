import json
import sqlite3


def log_run(conn: sqlite3.Connection, stage: str, counts: dict, notes: str = "") -> None:
    with conn:
        conn.execute(
            "INSERT INTO run_log (stage, counts, notes) VALUES (?, ?, ?)",
            (stage, json.dumps(counts), notes),
        )
