import logging
from typing import Callable

from rcip.adapters.base import Employer
from rcip.config import RegionConfig

logger = logging.getLogger(__name__)

AdapterFn = Callable[[RegionConfig], list[Employer]]

_REGISTRY: dict[str, AdapterFn] = {}


def register(region_id: str) -> Callable[[AdapterFn], AdapterFn]:
    def decorator(fn: AdapterFn) -> AdapterFn:
        _REGISTRY[region_id] = fn
        return fn

    return decorator


def get_adapter(region_id: str) -> AdapterFn | None:
    return _REGISTRY.get(region_id)


def fetch_employers_for_region(region_config: RegionConfig) -> tuple[list[Employer], str]:
    """Dispatch to the registered adapter for this region. Never raises: a missing
    adapter is reported as 'not_implemented' and an adapter exception is caught and
    reported as 'failed', so one region's problem never halts the rest of the run."""
    adapter = get_adapter(region_config.id)
    if adapter is None:
        logger.warning("[stage 2] %s: not_implemented (no adapter registered)", region_config.id)
        return [], "not_implemented"
    try:
        employers = adapter(region_config)
        return employers, "ok"
    except Exception:
        logger.exception("[stage 2] %s: failed", region_config.id)
        return [], "failed"
