"""Central runtime configuration."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration sourced from environment / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")

    primary_model: str = Field(
        default="gpt-4o-mini",
        alias="CASCADE_PRIMARY_MODEL",
        description="Default model used for tool-driven steps.",
    )
    reasoning_model: str = Field(
        default="gpt-4o",
        alias="CASCADE_REASONING_MODEL",
        description="Larger model used for final synthesis or complex reasoning.",
    )

    max_iterations: int = Field(
        default=15,
        alias="CASCADE_MAX_ITERATIONS",
        ge=1,
        le=100,
        description="Hard cap on think-act loop iterations per goal.",
    )
    max_cost_usd: float = Field(
        default=1.00,
        alias="CASCADE_MAX_COST_USD",
        gt=0,
        description="Hard cap on total LLM spend per goal (USD).",
    )
    max_tool_output_chars: int = Field(
        default=8000,
        alias="CASCADE_MAX_TOOL_OUTPUT_CHARS",
        gt=0,
        description="Tool outputs are truncated above this length to bound prompt growth.",
    )

    default_workspace: Path = Field(
        default=Path("."),
        alias="CASCADE_DEFAULT_WORKSPACE",
    )

    log_level: str = Field(default="INFO", alias="CASCADE_LOG_LEVEL")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
