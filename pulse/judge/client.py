"""Anthropic + instructor wiring: structured calls that return parsed objects and usage."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

import anthropic
import instructor
from pydantic import BaseModel
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from pulse.judge.cost import Usage

if TYPE_CHECKING:
    from pulse.config import Settings

T = TypeVar("T", bound=BaseModel)

_TRANSIENT = (
    anthropic.RateLimitError,
    anthropic.APIConnectionError,
    anthropic.InternalServerError,
)


def get_client(settings: "Settings") -> instructor.Instructor:
    """Build an instructor-wrapped Anthropic client. Raises if no key is set."""
    if not settings.anthropic_api_key:
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Use `pulse scrape --no-llm` to run "
            "without the judge, or set the key in .env."
        )
    return instructor.from_anthropic(
        anthropic.Anthropic(api_key=settings.anthropic_api_key)
    )


def _to_usage(raw_usage) -> Usage:
    g = lambda name: getattr(raw_usage, name, 0) or 0  # noqa: E731
    return Usage(
        input_tokens=g("input_tokens"),
        output_tokens=g("output_tokens"),
        cache_read_tokens=g("cache_read_input_tokens"),
        cache_creation_tokens=g("cache_creation_input_tokens"),
    )


@retry(
    retry=retry_if_exception_type(_TRANSIENT),
    wait=wait_exponential(multiplier=1, min=2, max=60),
    stop=stop_after_attempt(4),
    reraise=True,
)
def structured_call(
    client: instructor.Instructor,
    *,
    model: str,
    response_model: type[T],
    system: str,
    user: str,
    max_tokens: int,
    max_retries: int = 2,
) -> tuple[T, Usage]:
    """One structured LLM call. The system block is prompt-cached.

    ``max_retries`` is instructor's Pydantic-validation retry; the tenacity
    wrapper handles transient HTTP errors separately.
    """
    obj, completion = client.messages.create_with_completion(
        model=model,
        response_model=response_model,
        max_retries=max_retries,
        max_tokens=max_tokens,
        system=[
            {
                "type": "text",
                "text": system,
                "cache_control": {"type": "ephemeral"},
            }
        ],
        messages=[{"role": "user", "content": user}],
    )
    return obj, _to_usage(completion.usage)
