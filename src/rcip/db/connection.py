import os
import sqlite3
from pathlib import Path

from rcip.db.schema import init_schema

DEFAULT_DB_PATH = "data/rcip.db"


def get_db_path() -> str:
    return os.environ.get("RCIP_DB_PATH", DEFAULT_DB_PATH)


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_schema(conn)
    return conn
