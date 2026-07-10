import argparse
import json

import pytest

from rcip.stages import stage1_regions


def make_args(phase=None, province=None):
    return argparse.Namespace(phase=phase, province=province, force_refresh=False, user=None)


@pytest.fixture
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("RCIP_DB_PATH", str(tmp_path / "test.db"))
    output_path = tmp_path / "stage1_regions.json"
    monkeypatch.setattr(stage1_regions, "OUTPUT_PATH", str(output_path))
    return output_path


def test_stage1_phase1_yields_exactly_bc_regions(isolated_env):
    stage1_regions.run(make_args(phase=1))
    data = json.loads(isolated_env.read_text())
    assert {r["id"] for r in data} == {"west_kootenay", "north_okanagan_shuswap", "peace_liard"}
    assert all(r["province"] == "BC" for r in data)


def test_stage1_rerun_is_idempotent(isolated_env):
    from rcip.db.connection import get_connection

    stage1_regions.run(make_args(phase=1))
    stage1_regions.run(make_args(phase=1))

    conn = get_connection()
    count = conn.execute("SELECT COUNT(*) AS c FROM regions").fetchone()["c"]
    conn.close()
    assert count == 3


def test_stage1_province_filter(isolated_env):
    stage1_regions.run(make_args(province="AB"))
    data = json.loads(isolated_env.read_text())
    assert {r["id"] for r in data} == {"claresholm"}


def test_stage1_writes_run_log(isolated_env):
    from rcip.db.connection import get_connection

    stage1_regions.run(make_args(phase=1))
    conn = get_connection()
    row = conn.execute("SELECT stage, counts FROM run_log").fetchone()
    conn.close()
    assert row["stage"] == "1"
    assert json.loads(row["counts"]) == {"regions_processed": 3}
