"""Compare candidate models on the same stored document.

    docker compose run --rm api python -m app.evals.compare_models <doc_id> <model> [<model> ...]

Prints one row per model: did it produce valid output, how many items, how many quotes verified,
and how long it took. Nothing is written to the database.
"""

import sys
import time
from uuid import UUID

from app.core.config import get_settings
from app.core.db import connect
from app.documents import repository as repo
from app.extraction.extractors import extract_job_requirements, extract_resume_profile
from app.llm.client import LLMError, OpenRouterClient
from app.llm.structured import StructuredOutputError


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    settings = get_settings()
    if not settings.openrouter_api_key.strip():
        print("OPENROUTER_API_KEY is not set.")
        return 2
    with connect() as conn:
        row = repo.get(conn, UUID(argv[1]))
    if row is None:
        print("Document not found.")
        return 2

    print(f"{'model':48} {'result':10} {'items':>5} {'verified':>8} {'secs':>6}")
    for model in argv[2:]:
        settings.validate_model_slug(model)
        client = OpenRouterClient(
            api_key=settings.openrouter_api_key.strip(),
            base_url=settings.openrouter_base_url,
            fallback_models=[],  # compare the model itself, not its fallbacks
            timeout_s=settings.llm_timeout_s,
            max_retries=settings.llm_max_retries,
        )
        started = time.monotonic()
        items, verified, result = "-", "-", "ok"
        try:
            if row["kind"] == "resume":
                profile = extract_resume_profile(client, model=model, text=row["text"])
                items = str(len(profile.skills) + len(profile.roles))
            else:
                _, reqs = extract_job_requirements(client, model=model, text=row["text"])
                items = str(len(reqs))
                verified = f"{sum(r.quote_verified for r in reqs)}/{len(reqs)}"
        except StructuredOutputError:
            result = "invalid"
        except LLMError as exc:
            result = f"error {exc.status_code or ''}".strip()
        print(f"{model:48} {result:10} {items:>5} {verified:>8} {time.monotonic() - started:6.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
