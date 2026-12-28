"""Application configuration loaded via pydantic-settings."""

from __future__ import annotations

from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for VeriTriage backend and engines."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    veritriage_env: str = "development"
    log_level: str = "INFO"
    reference_date: date | None = Field(default=None, alias="VERITRIAGE_REFERENCE_DATE")

    database_url: str = "postgresql://veritriage:veritriage_dev_password@localhost:5432/veritriage"

    llm_provider: Literal["ollama", "openai_compatible", "auto", "disabled"] = "auto"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5vl:7b"
    ollama_text_model: str = "qwen2.5:14b"
    llm_fallback_base_url: str = "https://api.openai.com/v1"
    llm_fallback_api_key: str = ""
    llm_fallback_model: str = "gpt-4o-mini"
    llm_timeout_seconds: float = 20.0

    sanctions_csv_path: Path = Path("data/sanctions/mock_opensanctions.csv")
    kyc_policy_path: Path = Path("data/policies/kyc_policy_v1.md")
    synthetic_data_dir: Path = Path("data/synthetic")
    auto_seed_on_startup: bool = True

    sanctions_high_threshold: float = 88.0
    sanctions_review_threshold: float = 75.0
    expiry_warning_days: int = 30
    blur_sharpness_threshold: float = 28.0

    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    @field_validator("reference_date", mode="before")
    @classmethod
    def _empty_string_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    def effective_reference_date(self) -> date:
        """Return configured reference date or today's UTC date."""
        return self.reference_date or datetime.now(UTC).date()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
