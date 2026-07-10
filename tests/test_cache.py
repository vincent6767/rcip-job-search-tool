from rcip.cache import content_hash, fetch_with_cache, get_cached, is_unchanged, put_cached
from rcip.db.connection import get_connection


def test_put_and_get_cached(tmp_path):
    conn = get_connection(str(tmp_path / "test.db"))
    put_cached(conn, "2", "https://example.com/employers", "<html>v1</html>")
    cached_hash, payload = get_cached(conn, "2", "https://example.com/employers")
    assert payload == "<html>v1</html>"
    assert cached_hash == content_hash("<html>v1</html>")
    conn.close()


def test_is_unchanged(tmp_path):
    conn = get_connection(str(tmp_path / "test.db"))
    put_cached(conn, "2", "https://example.com/x", "same content")
    assert is_unchanged(conn, "2", "https://example.com/x", "same content") is True
    assert is_unchanged(conn, "2", "https://example.com/x", "different content") is False
    conn.close()


def test_fetch_with_cache_short_circuits_reprocessing(tmp_path):
    conn = get_connection(str(tmp_path / "test.db"))
    calls = {"n": 0}

    def fetch_fn():
        calls["n"] += 1
        return "stable content"

    content1, cached1 = fetch_with_cache(conn, "2", "https://example.com/x", fetch_fn)
    assert cached1 is False
    assert content1 == "stable content"

    content2, cached2 = fetch_with_cache(conn, "2", "https://example.com/x", fetch_fn)
    assert cached2 is True
    assert content2 == "stable content"
    assert calls["n"] == 2  # fetch still happens each time; only reprocessing is skipped
    conn.close()


def test_fetch_with_cache_detects_change(tmp_path):
    conn = get_connection(str(tmp_path / "test.db"))
    versions = iter(["v1", "v2"])

    def fetch_fn():
        return next(versions)

    _, cached1 = fetch_with_cache(conn, "2", "https://example.com/x", fetch_fn)
    _, cached2 = fetch_with_cache(conn, "2", "https://example.com/x", fetch_fn)
    assert cached1 is False
    assert cached2 is False  # content changed, so not treated as a cache hit
    conn.close()


def test_force_refresh_bypasses_cache(tmp_path):
    conn = get_connection(str(tmp_path / "test.db"))

    def fetch_fn():
        return "same content"

    fetch_with_cache(conn, "2", "https://example.com/x", fetch_fn)
    _, cached = fetch_with_cache(conn, "2", "https://example.com/x", fetch_fn, force_refresh=True)
    assert cached is False
    conn.close()
