from rcip.db.connection import get_connection


def test_init_creates_all_tables(tmp_path):
    db_path = str(tmp_path / "test.db")
    conn = get_connection(db_path)
    tables = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    conn.close()
    assert {"regions", "employers", "jobs", "scored_jobs", "cache", "run_log"} <= tables


def test_init_is_idempotent(tmp_path):
    db_path = str(tmp_path / "test.db")
    conn1 = get_connection(db_path)
    conn1.execute(
        "INSERT INTO regions (id, name, province, phase, url) VALUES (?, ?, ?, ?, ?)",
        ("west_kootenay", "West Kootenay", "BC", 1, "https://example.com"),
    )
    conn1.commit()
    conn1.close()

    conn2 = get_connection(db_path)
    count = conn2.execute("SELECT COUNT(*) AS c FROM regions").fetchone()["c"]
    conn2.close()
    assert count == 1


def test_scored_jobs_unique_per_job_and_user(tmp_path):
    db_path = str(tmp_path / "test.db")
    conn = get_connection(db_path)
    conn.execute(
        "INSERT INTO regions (id, name, province, phase, url) VALUES (?, ?, ?, ?, ?)",
        ("west_kootenay", "West Kootenay", "BC", 1, "https://example.com"),
    )
    conn.execute(
        "INSERT INTO employers (region_id, employer_name) VALUES (?, ?)",
        ("west_kootenay", "Nelson Toyota"),
    )
    employer_id = conn.execute("SELECT id FROM employers").fetchone()["id"]
    conn.execute(
        "INSERT INTO jobs (stable_id, employer_id, employer_name, region_id, job_title, source) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        ("job-1", employer_id, "Nelson Toyota", "west_kootenay", "Service Advisor", "careers_page"),
    )
    job_id = conn.execute("SELECT id FROM jobs").fetchone()["id"]
    conn.execute(
        "INSERT INTO scored_jobs (job_id, user, title, company, region, score, "
        "score_breakdown, work_authorization, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (job_id, "vincent", "Service Advisor", "Nelson Toyota", "west_kootenay", 50.0, "{}", "not_mentioned", "careers_page"),
    )
    conn.commit()

    import sqlite3

    try:
        conn.execute(
            "INSERT INTO scored_jobs (job_id, user, title, company, region, score, "
            "score_breakdown, work_authorization, source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (job_id, "vincent", "Service Advisor", "Nelson Toyota", "west_kootenay", 60.0, "{}", "not_mentioned", "careers_page"),
        )
        conn.commit()
        raised = False
    except sqlite3.IntegrityError:
        raised = True
    finally:
        conn.close()

    assert raised
