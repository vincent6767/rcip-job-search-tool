import os

import anthropic

# Fast/cheap model by default: skills_fit is a per-job classification+rationale call,
# job volume is low, and cost efficiency matters more than frontier reasoning here (see
# build plan Task 20 decision). Kept in config, not hardcoded elsewhere, so it's
# swappable without a code change.
DEFAULT_MODEL = "claude-haiku-4-5-20251001"


class MissingApiKeyError(RuntimeError):
    pass


def get_client() -> anthropic.Anthropic:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise MissingApiKeyError(
            "ANTHROPIC_API_KEY is not set. Required for Stage 4 skills_fit scoring -- "
            "see .env.example."
        )
    return anthropic.Anthropic()


def get_model() -> str:
    return os.environ.get("RCIP_SKILLS_FIT_MODEL", DEFAULT_MODEL)
