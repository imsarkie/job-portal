"""Get validated, typed output from an LLM we do not trust to follow a schema.

Flow: ask for JSON (schema mode first) -> parse -> validate with Pydantic. On failure, show the
model its own error and retry (the "repair loop"). Provider rejecting schema mode is handled by
falling back to prompt-only JSON, since support varies by model on OpenRouter.
"""

import json
import re

from pydantic import BaseModel, ValidationError

from app.llm.client import LLM, LLMError, LLMResult

_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


class StructuredOutputError(Exception):
    """The model never produced valid output within the allowed attempts."""


def _extract_json(text: str) -> object:
    text = text.strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group(1)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Models sometimes wrap JSON in prose; take the outermost object.
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start : end + 1])
        raise


def generate_structured[T: BaseModel](
    llm: LLM,
    *,
    model: str,
    system: str,
    user: str,
    schema: type[T],
    repair_attempts: int = 2,
) -> tuple[T, LLMResult]:
    json_schema = schema.model_json_schema()
    system = (
        f"{system}\n\nRespond with a single JSON object matching this JSON Schema. "
        f"No prose, no markdown.\n{json.dumps(json_schema)}"
    )
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    use_schema_mode = True
    last_error = "no attempt made"

    for _ in range(repair_attempts + 1):
        try:
            result = llm.complete(
                model=model,
                messages=messages,
                json_schema=json_schema if use_schema_mode else None,
            )
        except LLMError as exc:
            if use_schema_mode and exc.status_code == 400:
                use_schema_mode = False  # model/provider does not support response_format
                continue
            raise
        try:
            return schema.model_validate(_extract_json(result.text)), result
        except (json.JSONDecodeError, ValidationError) as exc:
            last_error = str(exc)[:600]
            messages = [
                *messages[:2],
                {"role": "assistant", "content": result.text[:4000]},
                {
                    "role": "user",
                    "content": "That output was invalid:\n"
                    f"{last_error}\nReturn corrected JSON only.",
                },
            ]
    raise StructuredOutputError(
        f"No valid output after {repair_attempts + 1} attempts: {last_error}"
    )
