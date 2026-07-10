import argparse
import json

import pytest

from rcip.adapters import Employer, register
from rcip.db.connection import get_connection
from rcip.stages import stage2_employers


def make_args(phase=None, province=None):
    return argparse.Namespace(phase=phase, province=province, force_refresh=False, user=None)


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("RCIP_DB_PATH", str(tmp_path / "test.db"))
    output_path = tmp_path / "stage2_employers.json"
    monkeypatch.setattr(stage2_employers, "OUTPUT_PATH", str(output_path))

    conn = get_connection()
    conn.execute(
        "INSERT INTO regions (id, name, province, phase, url) VALUES (?, ?, ?, ?, ?)",
        ("fixture_region", "Fixture Region", "BC", 1, "https://example.com"),
    )
    conn.commit()
    conn.close()
    return output_path


def _set_fake_adapter_result(employers: list[Employer]):
    @register("fixture_region")
    def fake_adapter(region_config):
        return employers


def test_unchanged_rerun_is_a_cache_hit_with_zero_changes(isolated_env):
    _set_fake_adapter_result([Employer(employer_name="Acme Co", sector="Retail")])

    stage2_employers.run(make_args())
    conn = get_connection()
    run_log_1 = json.loads(conn.execute("SELECT counts FROM run_log ORDER BY id").fetchall()[-1]["counts"])
    conn.close()
    assert run_log_1["employers_added"] == 1
    assert run_log_1["employers_removed"] == 0

    stage2_employers.run(make_args())
    conn = get_connection()
    run_log_2 = json.loads(conn.execute("SELECT counts FROM run_log ORDER BY id").fetchall()[-1]["counts"])
    conn.close()
    assert run_log_2["employers_added"] == 0
    assert run_log_2["employers_removed"] == 0
    assert run_log_2["employers_total"] == 1


def test_mutated_fixture_rerun_logs_diff(isolated_env):
    _set_fake_adapter_result([Employer(employer_name="Acme Co", sector="Retail")])
    stage2_employers.run(make_args())

    _set_fake_adapter_result([Employer(employer_name="Beta Inc", sector="Retail")])
    stage2_employers.run(make_args())

    conn = get_connection()
    run_log_2 = json.loads(conn.execute("SELECT counts FROM run_log ORDER BY id").fetchall()[-1]["counts"])
    conn.close()
    assert run_log_2["employers_added"] == 1
    assert run_log_2["employers_removed"] == 1

    data = json.loads(isolated_env.read_text())
    names = {row["employer_name"] for row in data}
    assert names == {"Beta Inc"}


def test_not_implemented_region_preserves_prior_employers(isolated_env):
    _set_fake_adapter_result([Employer(employer_name="Acme Co", sector="Retail")])
    stage2_employers.run(make_args())

    from rcip.adapters import _REGISTRY

    del _REGISTRY["fixture_region"]  # simulate "no adapter built yet" on the next run
    stage2_employers.run(make_args())

    data = json.loads(isolated_env.read_text())
    names = {row["employer_name"] for row in data}
    assert names == {"Acme Co"}  # prior data preserved, not wiped by the missing adapter

    conn = get_connection()
    run_log_2 = json.loads(conn.execute("SELECT counts FROM run_log ORDER BY id").fetchall()[-1]["counts"])
    conn.close()
    assert run_log_2["not_implemented"] == 1
    assert run_log_2["employers_added"] == 0
    assert run_log_2["employers_removed"] == 0
