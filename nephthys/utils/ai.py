"""Bounded Hack Club AI requests shared by all support workflows."""

import asyncio
import logging
import time

from openai import AsyncOpenAI
from openai import OpenAIError
from openai import RateLimitError
from prometheus_client import Counter

from nephthys.utils.env import env
from nephthys.utils.env import get_environ

AI_TOKENS = Counter(
    "nephthys_ai_tokens_total",
    "Number of tokens used for AI requests",
    ["task", "type", "model"],
)


def get_ai_client_from_environment() -> AsyncOpenAI | None:
    key = (get_environ("AI_API_KEY") or "").strip()
    if not key:
        return None
    return AsyncOpenAI(
        api_key=key,
        base_url=get_environ("AI_BASE_URL") or "https://ai.hackclub.com/proxy/v1",
        timeout=8,
        max_retries=0,
    )


ai_client = get_ai_client_from_environment()
_retry_at = 0.0


async def complete(
    client: AsyncOpenAI | None, task: str, system: str, text: str
) -> str | None:
    global _retry_at
    if not client or time.monotonic() < _retry_at:
        return None
    try:
        async with asyncio.timeout(10):
            response = await client.chat.completions.create(
                model=env.ai_model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": text},
                ],
            )
        if not response.choices:
            return None
        if response.usage:
            for kind, count in (
                ("input", response.usage.prompt_tokens),
                ("output", response.usage.completion_tokens),
            ):
                if count:
                    AI_TOKENS.labels(task=task, type=kind, model=env.ai_model).inc(
                        count
                    )
        return (response.choices[0].message.content or "").strip() or None
    except RateLimitError as exc:
        delay = exc.response.headers.get("retry-after", "")
        seconds = (
            int(delay)
            if delay.isascii() and delay.isdigit() and len(delay) < 10
            else 60
        )
        _retry_at = max(_retry_at, time.monotonic() + max(1, seconds))
        logging.warning("Hack Club AI rate limited. Pausing AI requests.")
    except (OpenAIError, TimeoutError, AttributeError, TypeError, ValueError) as exc:
        logging.warning("AI %s unavailable (%s)", task, type(exc).__name__)
    return None
