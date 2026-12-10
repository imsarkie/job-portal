"""Environment-driven settings. Every tunable lives here, nothing is hardcoded elsewhere."""

import re
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.errors import ConfigError

_MODEL_SLUG = re.compile(r"^[\w.~-]+/[\w.\-]+(:[\w.\-]+)?$")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://jobportal:jobportal@db:5432/jobportal"
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    # LLM (OpenRouter, OpenAI-compatible). One model per task so each can be swapped.
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    router_model: str = ""
    extract_model: str = ""
    judge_model: str = ""
    answer_model: str = ""
    fallback_models: str = ""  # comma-separated, tried in order after the primary fails

    llm_timeout_s: float = 60.0
    llm_max_retries: int = 2  # per model, on 429 / 5xx / timeout
    structured_repair_attempts: int = 2

    # Local embeddings (fastembed). A model change needs a migration (vector dim) + re-index.
    embed_model: str = "BAAI/bge-small-en-v1.5"
    embed_cache_dir: str = "/models"

    # Hybrid retrieval. Floor calibrated on a small set: related queries scored 0.600-0.698,
    # unrelated ones 0.433-0.509.
    retrieval_top_k: int = 6
    retrieval_candidates: int = 30  # per method, before fusion
    retrieval_min_similarity: float = 0.55
    rrf_k: int = 60  # standard RRF constant; dampens the weight of top ranks

    # Fit analysis: resume excerpts retrieved per requirement and shown to the judge.
    analysis_evidence_k: int = 3

    # Chat context budget. Excerpts are skipped (never cut) once the budget is used.
    chat_job_k: int = 6
    chat_resume_k: int = 4
    chat_context_chars: int = 6000
    chat_history_messages: int = 6  # last N messages (3 turns) for routing and answering
    chat_history_chars: int = 600  # each history message is truncated to this

    max_upload_mb: int = 5
    log_level: str = "INFO"

    @property
    def llm_configured(self) -> bool:
        return bool(self.openrouter_api_key.strip() and self.extract_model.strip())

    def fallback_list(self) -> list[str]:
        return [m.strip() for m in self.fallback_models.split(",") if m.strip()]

    def validate_model_slug(self, slug: str) -> str:
        slug = slug.strip()
        if not _MODEL_SLUG.match(slug):
            raise ConfigError(
                f"'{slug}' is not a valid OpenRouter model slug (expected like 'vendor/name:free')."
            )
        return slug


@lru_cache
def get_settings() -> Settings:
    return Settings()
