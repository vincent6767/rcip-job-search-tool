import sqlite3

from rcip.config import RegionConfig


def load_regions_from_db(
    conn: sqlite3.Connection, phase: int | None = None, province: str | None = None
) -> list[RegionConfig]:
    """Reads regions from the DB (populated by Stage 1), scoped the same way Stage 1 itself
    is scoped by --phase/--province -- shared by Stage 2 and Stage 3 so both stages operate
    on exactly the region set Stage 1 registered for this run."""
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
