import pytest

from rcip.config import ConfigError, load_regions, load_users, load_weights

FIXTURES = "tests/fixtures"


def test_load_weights_valid():
    weights = load_weights("weights.yaml")
    assert abs(sum(weights.values()) - 1.0) < 1e-6
    assert weights["location"] == 0.30


def test_load_weights_rejects_bad_sum():
    with pytest.raises(ConfigError, match="sum to 1.0"):
        load_weights(f"{FIXTURES}/broken_weights.yaml")


def test_load_weights_missing_file():
    with pytest.raises(ConfigError, match="not found"):
        load_weights(f"{FIXTURES}/does_not_exist.yaml")


def test_load_users_valid():
    users = load_users("users.yaml")
    assert set(users) == {"vincent", "stany"}
    assert users["vincent"].min_salary == 50000
    assert "Technical Program Manager" in users["vincent"].target_titles
    assert users["stany"].min_salary == 24000


def test_load_regions_valid():
    regions = load_regions(f"{FIXTURES}/regions_sample.yaml")
    assert len(regions) == 2
    ids = {r.id for r in regions}
    assert ids == {"west_kootenay", "north_okanagan_shuswap"}
    assert all(r.phase == 1 for r in regions)


def test_load_regions_rejects_duplicate_id():
    with pytest.raises(ConfigError, match="duplicate region id"):
        load_regions(f"{FIXTURES}/regions_duplicate.yaml")


def test_load_regions_rejects_unquoted_on_province():
    # PyYAML parses a bare `province: ON` as boolean True (YAML 1.1 on/off/yes/no).
    with pytest.raises(ConfigError, match="YAML boolean"):
        load_regions(f"{FIXTURES}/regions_bool_province.yaml")


def test_real_regions_yaml_has_no_boolean_provinces():
    regions = load_regions("regions.yaml")
    assert all(isinstance(r.province, str) for r in regions)
    provinces = {r.province for r in regions}
    assert "ON" in provinces
    phase_counts = {1: 0, 2: 0, 3: 0}
    for r in regions:
        phase_counts[r.phase] += 1
    assert phase_counts == {1: 3, 2: 5, 3: 6}
