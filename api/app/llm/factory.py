from app.config import ConfigError, Settings
from app.llm.client import LLM, OpenRouterClient


def build_llm(settings: Settings) -> LLM | None:
    """Return a client, or None when no key/model is configured (parsing still works)."""
    if not settings.llm_configured:
        return None
    for slug in [settings.extract_model, *settings.fallback_list()]:
        settings.validate_model_slug(slug)  # raises ConfigError with a readable message
    if not settings.openrouter_base_url.startswith("https://"):
        raise ConfigError("OPENROUTER_BASE_URL must be https.")
    return OpenRouterClient(
        api_key=settings.openrouter_api_key.strip(),
        base_url=settings.openrouter_base_url,
        fallback_models=settings.fallback_list(),
        timeout_s=settings.llm_timeout_s,
        max_retries=settings.llm_max_retries,
    )
