import hashlib
import sqlite3


def content_hash(content: str | bytes) -> str:
    if isinstance(content, str):
        content = content.encode("utf-8")
    return hashlib.sha256(content).hexdigest()


def get_cached(conn: sqlite3.Connection, stage: str, key: str) -> tuple[str, str] | None:
    """Returns (content_hash, payload) for the last fetch of this key, or None if uncached."""
    row = conn.execute(
        "SELECT content_hash, payload FROM cache WHERE stage = ? AND key = ?",
        (stage, key),
    ).fetchone()
    if row is None:
        return None
    return row["content_hash"], row["payload"]


def is_unchanged(conn: sqlite3.Connection, stage: str, key: str, new_content: str | bytes) -> bool:
    cached = get_cached(conn, stage, key)
    if cached is None:
        return False
    return cached[0] == content_hash(new_content)


def put_cached(conn: sqlite3.Connection, stage: str, key: str, content: str | bytes, payload: str | None = None) -> str:
    """Stores/updates the cache entry for (stage, key) and returns the new content hash.
    `payload` defaults to `content` itself (decoded if bytes) when not given separately."""
    digest = content_hash(content)
    if payload is None:
        payload = content.decode("utf-8") if isinstance(content, bytes) else content
    with conn:
        conn.execute(
            """
            INSERT INTO cache (stage, key, content_hash, fetched_at, payload)
            VALUES (?, ?, ?, datetime('now'), ?)
            ON CONFLICT(stage, key) DO UPDATE SET
                content_hash = excluded.content_hash,
                fetched_at = excluded.fetched_at,
                payload = excluded.payload
            """,
            (stage, key, digest, payload),
        )
    return digest


def fetch_with_cache(
    conn: sqlite3.Connection,
    stage: str,
    key: str,
    fetch_fn,
    force_refresh: bool = False,
) -> tuple[str, bool]:
    """Fetches `key` via `fetch_fn()` unless an unchanged cached copy already exists.

    Returns (content, was_cached). `fetch_fn` is only called when a refresh is needed
    (force_refresh=True, nothing cached yet, or the freshly fetched content differs from
    the last cached hash -- so this always does one fetch to compare, then reuses the
    cached payload if content is unchanged).
    """
    if not force_refresh:
        cached = get_cached(conn, stage, key)
        if cached is not None:
            content = fetch_fn()
            if content_hash(content) == cached[0]:
                return cached[1], True
            put_cached(conn, stage, key, content)
            return content, False
    content = fetch_fn()
    put_cached(conn, stage, key, content)
    return content, False
