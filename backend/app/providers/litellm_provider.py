import asyncio
import time
from collections.abc import AsyncIterator
from typing import Any

from app.core.logging import redact_secrets
from app.providers.base import ProviderStreamChunk


def format_litellm_model(provider_type: str, model_name: str) -> str:
    cleaned = model_name.strip()
    prefix_map = {
        "openai": "openai",
        "anthropic": "anthropic",
        "gemini": "gemini",
        "openrouter": "openrouter",
        "openai_compatible": "openai",
    }
    prefix = prefix_map.get(provider_type, provider_type)
    if cleaned.startswith(f"{prefix}/"):
        return cleaned
    return f"{prefix}/{cleaned}"


def _scrub_error(text: str, api_key: str) -> str:
    cleaned = text
    if api_key and api_key.strip():
        cleaned = cleaned.replace(api_key.strip(), "[REDACTED]")
    return redact_secrets(cleaned)


class LiteLLMCloudProvider:
    async def test_connection(
        self,
        *,
        provider_type: str,
        model_name: str,
        api_key: str,
        api_base: str | None = None,
    ) -> tuple[bool, int | None, str | None]:
        import litellm

        start = time.monotonic()
        litellm_model = format_litellm_model(provider_type, model_name)
        kwargs: dict[str, Any] = {
            "model": litellm_model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 1,
            "api_key": api_key,
            "timeout": 15,
        }
        if api_base:
            kwargs["api_base"] = api_base
        try:
            await litellm.acompletion(**kwargs)
            return True, int((time.monotonic() - start) * 1000), None
        except Exception as exc:
            return (
                False,
                None,
                _scrub_error(str(exc) or "Cloud provider connection failed.", api_key),
            )

    async def stream_chat(
        self,
        *,
        provider_type: str,
        model_name: str,
        messages: list[dict[str, str]],
        api_key: str,
        api_base: str | None = None,
        temperature: float | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> AsyncIterator[ProviderStreamChunk]:
        import litellm

        start = time.monotonic()
        litellm_model = format_litellm_model(provider_type, model_name)
        kwargs: dict[str, Any] = {
            "model": litellm_model,
            "messages": messages,
            "stream": True,
            "stream_options": {"include_usage": True},
            "api_key": api_key,
            "timeout": 90,
        }
        if api_base:
            kwargs["api_base"] = api_base
        if temperature is not None:
            kwargs["temperature"] = temperature

        input_tokens: int | None = None
        output_tokens: int | None = None
        usage_chunk: Any = None

        try:
            response = await litellm.acompletion(**kwargs)
            async for chunk in response:
                if cancel_event is not None and cancel_event.is_set():
                    break
                choices = getattr(chunk, "choices", None) or []
                if choices:
                    delta_obj = getattr(choices[0], "delta", None)
                    delta_text = getattr(delta_obj, "content", None) if delta_obj else None
                    if delta_text:
                        yield ProviderStreamChunk(delta=str(delta_text), done=False)

                usage = getattr(chunk, "usage", None)
                if usage is not None:
                    usage_chunk = chunk
                    p_tok = getattr(usage, "prompt_tokens", None)
                    c_tok = getattr(usage, "completion_tokens", None)
                    if isinstance(p_tok, int):
                        input_tokens = p_tok
                    if isinstance(c_tok, int):
                        output_tokens = c_tok
        except Exception as exc:
            raise RuntimeError(
                _scrub_error(str(exc) or "Cloud streaming failed.", api_key)
            ) from None

        latency_ms = int((time.monotonic() - start) * 1000)
        cost_amount: float | None = None
        cost_currency: str | None = None
        cost_estimated = False
        if input_tokens is not None and output_tokens is not None and usage_chunk is not None:
            try:
                computed = litellm.completion_cost(
                    completion_response=usage_chunk,
                    model=litellm_model,
                )
                if isinstance(computed, (int, float)) and computed >= 0:
                    cost_amount = round(float(computed), 6)
                    cost_currency = "USD"
                    cost_estimated = True
            except Exception:
                cost_amount = None

        yield ProviderStreamChunk(
            delta="",
            done=True,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            cost_amount=cost_amount,
            cost_currency=cost_currency,
            cost_is_estimated=cost_estimated,
        )
