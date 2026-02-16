"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


class Settings:
    """Central configuration – reads from env vars with sensible defaults."""

    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENAI_MODEL_PLANNER: str = os.getenv("OPENAI_MODEL_PLANNER", "gpt-4o-mini")
    OPENAI_MODEL_EXPLAINER: str = os.getenv("OPENAI_MODEL_EXPLAINER", "gpt-4o-mini")
    DB_PATH: str = os.getenv("DB_PATH", "./menu.db")
    DEFAULT_SEED: int = 42
    DEFAULT_BUDGET: int = 400
    CURRENCY: str = "EGP"
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")

    # Retrieval tuning parameters
    TOP_K_RESTAURANTS: int = int(os.getenv("TOP_K_RESTAURANTS", "10"))
    MAX_CANDIDATES: int = int(os.getenv("MAX_CANDIDATES", "200"))
    DIET_COVERAGE_WEIGHT: int = int(os.getenv("DIET_COVERAGE_WEIGHT", "25"))
    TAG_MATCH_BONUS: int = int(os.getenv("TAG_MATCH_BONUS", "15"))
    SPICY_MATCH_BONUS: int = int(os.getenv("SPICY_MATCH_BONUS", "10"))
    ALLERGEN_FILTER_ENABLED: bool = os.getenv("ALLERGEN_FILTER_ENABLED", "true").lower() == "true"

    @property
    def db_path_resolved(self) -> Path:
        return Path(self.DB_PATH).resolve()

    @property
    def has_openai_key(self) -> bool:
        return bool(self.OPENAI_API_KEY)


settings = Settings()
