import json
import time

import httpx2
from google.genai import errors, types

# Wait times (seconds) between attempts: 6 attempts total, ~5 minutes of waiting at most
RETRY_DELAYS = [10, 20, 40, 60, 120]

# Room for a full episode in Burmese plus the model's thinking tokens
MAX_OUTPUT_TOKENS = 65536

# A request that hangs longer than this is dropped and retried
REQUEST_TIMEOUT_MS = 240_000


def is_daily_limit(error: Exception) -> bool:
    return getattr(error, "code", None) == 429 and "PerDay" in str(error)


def generate_with_retry(client, **kwargs):
    """Call client.models.generate_content, retrying when Gemini is busy.

    Retries on server errors (500/503 "high demand"), 429 rate limits and dropped
    connections. Other errors (bad API key, bad request) fail immediately.
    """
    for attempt, delay in enumerate([*RETRY_DELAYS, None], start=1):
        try:
            return client.models.generate_content(**kwargs)
        except (errors.ServerError, errors.ClientError, httpx2.TransportError) as e:
            retryable = not isinstance(e, errors.ClientError) or getattr(e, "code", None) == 429
            if is_daily_limit(e):
                raise SystemExit(
                    f"[STOP] Today's free Gemini requests for {kwargs['model']} are used up. "
                    "Finished answers are saved: run the same command again after the daily "
                    "reset, without --force-plan / --force-review."
                ) from e
            config = kwargs.get("config")
            if getattr(e, "code", None) == 400 and "thinking" in str(e).lower() and config.thinking_config:
                print(f"[NOTE] {kwargs['model']} does not take this thinking level; using its default")
                return generate_with_retry(
                    client, **{**kwargs, "config": config.model_copy(update={"thinking_config": None})}
                )
            if not retryable or delay is None:
                raise
            print(
                f"[RETRY] Gemini error {getattr(e, 'code', type(e).__name__)} "
                f"(attempt {attempt}/{len(RETRY_DELAYS) + 1}); waiting {delay}s ..."
            )
            time.sleep(delay)


def generate_json(client, model: str, prompt: str, schema, temperature: float):
    """Return a validated `schema` object; a cut-off or malformed answer is asked for again."""
    problem = ""
    for _ in range(3):
        response = generate_with_retry(
            client,
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=schema,
                temperature=temperature,
                max_output_tokens=MAX_OUTPUT_TOKENS,
                thinking_config=types.ThinkingConfig(thinking_level="low"),
                http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT_MS),
            ),
        )
        candidate = response.candidates[0] if response.candidates else None
        reason = candidate.finish_reason if candidate else None
        if reason != types.FinishReason.STOP:
            problem = f"finish_reason={reason}"
        else:
            try:
                return schema.model_validate(json.loads(response.text or ""))
            except ValueError as e:  # JSONDecodeError and pydantic's ValidationError
                problem = f"invalid JSON: {e}"
        print(f"[RETRY] {model} gave an unusable answer ({problem[:200]})")
    raise RuntimeError(f"{model} gave no usable answer after 3 tries: {problem}")
