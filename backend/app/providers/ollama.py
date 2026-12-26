import asyncio
import json
import time
from collections.abc import AsyncIterator

import httpx

from app.providers.base import BaseProvider, ModelInfo, ProviderStreamChunk


class OllamaProvider(BaseProvider):
    provider_name = "ollama"

    def __init__(
        self,
        transport: httpx.AsyncBaseTransport | httpx.BaseTransport | None = None,
        health_cache_ttl_sec: float = 5.0,
    ) -> None:
        self._transport = transport
        self._health_cache_ttl = health_cache_ttl_sec
        self._health_cache: dict[str, tuple[float, bool, str | None]] = {}

    def _client(self, read_timeout: float = 15.0) -> httpx.AsyncClient:
        kwargs: dict[str, object] = {
            "timeout": httpx.Timeout(connect=10.0, read=read_timeout, write=10.0, pool=10.0),
        }
        if self._transport is not None:
            kwargs["transport"] = self._transport
        return httpx.AsyncClient(**kwargs)  # type: ignore[arg-type]

    async def list_models(self, base_url: str) -> list[ModelInfo]:
        url = f"{base_url.rstrip('/')}/api/tags"
        async with self._client(read_timeout=40.0) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            data = resp.json()

        models: list[ModelInfo] = []
        for item in data.get("models", []):
            details = item.get("details") or {}
            models.append(
                ModelInfo(
                    name=str(item.get("name", "")),
                    size_bytes=item.get("size"),
                    parameter_size=details.get("parameter_size"),
                    quantization_level=details.get("quantization_level"),
                    modified_at=item.get("modified_at"),
                )
            )
        return models

    async def check_health(
        self, base_url: str, use_cache: bool = False
    ) -> tuple[bool, str | None]:
        key = base_url.rstrip("/")
        now = time.monotonic()
        if use_cache and key in self._health_cache:
            ts, ok, err = self._health_cache[key]
            if now - ts < self._health_cache_ttl:
                return ok, err
        try:
            await self.list_models(key)
            result = (True, None)
        except httpx.ConnectError:
            result = (False, f"Cannot connect to Ollama at {key}. Ensure Ollama is running.")
        except httpx.TimeoutException:
            result = (False, f"Timed out connecting to Ollama at {key}.")
        except httpx.HTTPStatusError as exc:
            result = (False, f"Ollama returned HTTP {exc.response.status_code}.")
        except Exception as exc:
            result = (False, f"Ollama check failed: {exc}")
        self._health_cache[key] = (now, result[0], result[1])
        return result

    async def stream_chat(
        self,
        base_url: str,
        model_name: str,
        messages: list[dict[str, str]],
        temperature: float | None,
        cancel_event: asyncio.Event,
        num_ctx: int | None = None,
        response_schema: dict | None = None,
    ) -> AsyncIterator[ProviderStreamChunk]:
        url = f"{base_url.rstrip('/')}/api/chat"
        payload: dict[str, object] = {
            "model": model_name,
            "messages": messages,
            "stream": True,
        }
        if response_schema:
            payload["format"] = response_schema
        options: dict[str, object] = {}
        if temperature is not None:
            options["temperature"] = temperature
        if num_ctx is not None:
            options["num_ctx"] = num_ctx
        if options:
            payload["options"] = options

        async with self._client(read_timeout=120.0) as client:
            async with client.stream("POST", url, json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if cancel_event.is_set():
                        return
                    if not line.strip():
                        continue
                    chunk = json.loads(line)
                    if "error" in chunk:
                        raise RuntimeError(str(chunk["error"]))
                    msg = chunk.get("message") or {}
                    delta = str(msg.get("content") or "")
                    done = bool(chunk.get("done", False))
                    if done:
                        total_ns = chunk.get("total_duration")
                        latency_ms = (
                            int(total_ns // 1_000_000) if isinstance(total_ns, int) else None
                        )
                        prompt_tokens = chunk.get("prompt_eval_count")
                        eval_tokens = chunk.get("eval_count")
                        yield ProviderStreamChunk(
                            delta=delta,
                            done=True,
                            input_tokens=prompt_tokens if isinstance(prompt_tokens, int) else None,
                            output_tokens=eval_tokens if isinstance(eval_tokens, int) else None,
                            latency_ms=latency_ms,
                        )
                        return
                    if delta:
                        yield ProviderStreamChunk(delta=delta, done=False)
