#!/usr/bin/env python3
"""Initialize (or verify) the SQLite database schema. Safe to run repeatedly."""
from rcip.db.connection import get_connection, get_db_path


def main() -> None:
    conn = get_connection()
    conn.close()
    print(f"DB initialized at {get_db_path()}")


if __name__ == "__main__":
    main()
