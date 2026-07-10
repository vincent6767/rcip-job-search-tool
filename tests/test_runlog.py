import json

from rcip.db.connection import get_connection
from rcip.runlog import log_run


def test_log_run_creates_rows_with_correct_counts(tmp_path):
    db_path = str(tmp_path / "test.db")
    conn = get_connection(db_path)

    log_run(conn, stage="1", counts={"regions_processed": 3})
    log_run(conn, stage="1", counts={"regions_processed": 3})

    rows = conn.execute("SELECT stage, counts FROM run_log ORDER BY id").fetchall()
    conn.close()

    assert len(rows) == 2
    for row in rows:
        assert row["stage"] == "1"
        assert json.loads(row["counts"]) == {"regions_processed": 3}
