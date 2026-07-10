SCHEMA_STATEMENTS = [
    """
    CREATE TABLE IF NOT EXISTS regions (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        province TEXT NOT NULL,
        phase INTEGER NOT NULL,
        url TEXT NOT NULL,
        employer_list_url TEXT,
        intake_status TEXT,
        notes TEXT,
        created_at TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS employers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        region_id TEXT NOT NULL REFERENCES regions(id),
        employer_name TEXT NOT NULL,
        sector TEXT,
        careers_url TEXT,
        first_seen TEXT NOT NULL DEFAULT (datetime('now')),
        last_seen TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE (region_id, employer_name)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        stable_id TEXT NOT NULL UNIQUE,
        employer_id INTEGER NOT NULL REFERENCES employers(id),
        employer_name TEXT NOT NULL,
        region_id TEXT NOT NULL REFERENCES regions(id),
        job_title TEXT NOT NULL,
        job_url TEXT,
        job_description_text TEXT,
        source TEXT NOT NULL,
        posted_date TEXT,
        first_seen TEXT NOT NULL DEFAULT (datetime('now')),
        last_seen TEXT NOT NULL DEFAULT (datetime('now')),
        status TEXT NOT NULL DEFAULT 'new'
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS scored_jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL REFERENCES jobs(id),
        user TEXT NOT NULL,
        title TEXT NOT NULL,
        company TEXT NOT NULL,
        city TEXT,
        remote INTEGER NOT NULL DEFAULT 0,
        region TEXT NOT NULL,
        job_url TEXT,
        score REAL NOT NULL,
        score_breakdown TEXT NOT NULL,
        salary REAL,
        salary_estimated INTEGER NOT NULL DEFAULT 0,
        work_authorization TEXT NOT NULL,
        rationale TEXT,
        source TEXT NOT NULL,
        scored_at TEXT NOT NULL DEFAULT (datetime('now')),
        UNIQUE (job_id, user)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cache (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        stage TEXT NOT NULL,
        key TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        fetched_at TEXT NOT NULL DEFAULT (datetime('now')),
        payload TEXT,
        UNIQUE (stage, key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS run_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_at TEXT NOT NULL DEFAULT (datetime('now')),
        stage TEXT NOT NULL,
        counts TEXT NOT NULL,
        notes TEXT
    )
    """,
]


def init_schema(conn) -> None:
    with conn:
        for statement in SCHEMA_STATEMENTS:
            conn.execute(statement)
