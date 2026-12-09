"""Environment-driven settings. Every tunable lives here, nothing is hardcoded elsewhere."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://jobportal:jobportal@db:5432/jobportal"

    # LLM (OpenRouter, OpenAI-compatible). One model per task so each can be swapped.
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    router_model: str = ""
    extract_model: str = ""
    judge_model: str = ""
    answer_model: str = ""

    max_upload_mb: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
