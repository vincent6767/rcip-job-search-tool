from dataclasses import dataclass, field
from pathlib import Path

import yaml

WEIGHT_SUM_TOLERANCE = 1e-6
REQUIRED_WEIGHT_KEYS = {"location", "work_authorization", "title", "skills_fit", "salary"}
REQUIRED_REGION_KEYS = {"id", "name", "province", "phase", "url"}


class ConfigError(ValueError):
    pass


@dataclass
class UserConfig:
    name: str
    resume_path: str
    target_titles: list[str]
    min_salary: float


@dataclass
class RegionConfig:
    id: str
    name: str
    province: str
    phase: int
    url: str
    employer_list_url: str | None = None
    intake_status: str = "unknown"
    notes: str = ""


def _load_yaml(path: str) -> dict:
    file_path = Path(path)
    if not file_path.exists():
        raise ConfigError(f"Config file not found: {path}")
    with file_path.open() as f:
        data = yaml.safe_load(f)
    if data is None:
        raise ConfigError(f"Config file is empty: {path}")
    return data


def load_weights(path: str = "weights.yaml") -> dict[str, float]:
    data = _load_yaml(path)
    weights = data.get("weights")
    if not isinstance(weights, dict):
        raise ConfigError(f"{path}: missing top-level 'weights' mapping")

    missing = REQUIRED_WEIGHT_KEYS - weights.keys()
    if missing:
        raise ConfigError(f"{path}: missing weight keys: {sorted(missing)}")
    extra = weights.keys() - REQUIRED_WEIGHT_KEYS
    if extra:
        raise ConfigError(f"{path}: unknown weight keys: {sorted(extra)}")

    total = sum(weights.values())
    if abs(total - 1.0) > WEIGHT_SUM_TOLERANCE:
        raise ConfigError(f"{path}: weights must sum to 1.0, got {total}")

    return {k: float(v) for k, v in weights.items()}


def load_users(path: str = "users.yaml") -> dict[str, UserConfig]:
    data = _load_yaml(path)
    users = data.get("users")
    if not isinstance(users, dict) or not users:
        raise ConfigError(f"{path}: missing/empty top-level 'users' mapping")

    result: dict[str, UserConfig] = {}
    for name, cfg in users.items():
        for key in ("resume_path", "target_titles", "min_salary"):
            if key not in cfg:
                raise ConfigError(f"{path}: user '{name}' missing required key '{key}'")
        result[name] = UserConfig(
            name=name,
            resume_path=cfg["resume_path"],
            target_titles=list(cfg["target_titles"]),
            min_salary=float(cfg["min_salary"]),
        )
    return result


def load_regions(path: str = "regions.yaml") -> list[RegionConfig]:
    data = _load_yaml(path)
    regions = data.get("regions")
    if not isinstance(regions, list) or not regions:
        raise ConfigError(f"{path}: missing/empty top-level 'regions' list")

    result: list[RegionConfig] = []
    seen_ids: set[str] = set()
    for entry in regions:
        missing = REQUIRED_REGION_KEYS - entry.keys()
        if missing:
            raise ConfigError(f"{path}: region entry missing keys: {sorted(missing)} ({entry})")
        if entry["id"] in seen_ids:
            raise ConfigError(f"{path}: duplicate region id '{entry['id']}'")
        seen_ids.add(entry["id"])
        if isinstance(entry["province"], bool):
            # YAML 1.1 parses bare on/off/yes/no (any case) as booleans -- catches the
            # Ontario ("ON") province code unless it's quoted in the YAML source.
            raise ConfigError(
                f"{path}: region '{entry['id']}' has province={entry['province']!r} "
                "(a bool) -- likely an unquoted province code like ON being parsed as a "
                'YAML boolean; quote it as "ON" in the source file'
            )
        result.append(
            RegionConfig(
                id=entry["id"],
                name=entry["name"],
                province=entry["province"],
                phase=int(entry["phase"]),
                url=entry["url"],
                employer_list_url=entry.get("employer_list_url"),
                intake_status=entry.get("intake_status", "unknown"),
                notes=entry.get("notes", ""),
            )
        )
    return result
