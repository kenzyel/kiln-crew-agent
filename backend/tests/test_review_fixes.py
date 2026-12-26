import asyncio
import logging
from collections.abc import AsyncIterator

import httpx
import pytest

from app.core.config import AppConfig
from app.core.logging import SecretRedactingFilter
from app.main import create_app
from app.providers.base import BaseProvider, ModelInfo, ProviderStreamChunk
from tests.test_scheduler_and_chat_stream import _parse_sse


class StalledProvider(BaseProvider):
    provider_name = "ollama"

    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.cancelled_cleanly = False

    async def list_models(self, base_url: str) -> list[ModelInfo]:
        return [ModelInfo(name="qwen3.5:2b")]

    async def check_health(self, base_url: str, use_cache: bool = False) -> tuple[bool, str | None]:
        return True, None

    async def stream_chat(
        self,
        base_url: str,
        model_name: str,
        messages: list[dict[str, str]],
        temperature: float | None,
        cancel_event: asyncio.Event,
        num_ctx: int | None = None,
    ) -> AsyncIterator[ProviderStreamChunk]:
        self.entered.set()
        try:
            yield ProviderStreamChunk(delta="Stalled ")
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            self.cancelled_cleanly = True
            raise


class PrematureEofProvider(BaseProvider):
    provider_name = "ollama"

    async def list_models(self, base_url: str) -> list[ModelInfo]:
        return [ModelInfo(name="qwen3.5:2b")]

    async def check_health(self, base_url: str, use_cache: bool = False) -> tuple[bool, str | None]:
        return True, None

    async def stream_chat(
        self,
        base_url: str,
        model_name: str,
        messages: list[dict[str, str]],
        temperature: float | None,
        cancel_event: asyncio.Event,
        num_ctx: int | None = None,
    ) -> AsyncIterator[ProviderStreamChunk]:
        yield ProviderStreamChunk(delta="Truncated without done")


class OmittedMetricsProvider(BaseProvider):
    provider_name = "ollama"

    async def list_models(self, base_url: str) -> list[ModelInfo]:
        return [ModelInfo(name="qwen3.5:2b")]

    async def check_health(self, base_url: str, use_cache: bool = False) -> tuple[bool, str | None]:
        return True, None

    async def stream_chat(
        self,
        base_url: str,
        model_name: str,
        messages: list[dict[str, str]],
        temperature: float | None,
        cancel_event: asyncio.Event,
        num_ctx: int | None = None,
    ) -> AsyncIterator[ProviderStreamChunk]:
        yield ProviderStreamChunk(delta="ok", done=True)


@pytest.mark.asyncio
async def test_c1_cancel_aborts_stalled_upstream_stream_promptly(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = StalledProvider()
    app = create_app(app_config, provider=provider)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            conv = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "S"}
                )
            ).json()

            stream_task = asyncio.create_task(
                client.post(
                    f"/api/v1/conversations/{conv['id']}/chat/stream",
                    headers=auth_headers,
                    json={"content": "Slow load", "model_name": "qwen3.5:2b", "provider": "ollama"},
                )
            )
            await asyncio.wait_for(provider.entered.wait(), timeout=2.0)
            await asyncio.sleep(0.05)

            rt = (await client.get("/api/v1/runtime/status", headers=auth_headers)).json()
            job_id = rt["scheduler"]["active_job"]["job_id"]
            await client.post(f"/api/v1/chat/jobs/{job_id}/cancel", headers=auth_headers)

            resp = await asyncio.wait_for(stream_task, timeout=2.0)
            assert provider.cancelled_cleanly is True
            assert any(name == "cancelled" for name, _ in _parse_sse(resp.text))
            msgs = (
                await client.get(
                    f"/api/v1/conversations/{conv['id']}/messages", headers=auth_headers
                )
            ).json()
            assert msgs[-1]["status"] == "cancelled"


@pytest.mark.asyncio
async def test_c2_cancel_queued_job_finalizes_db_message(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = StalledProvider()
    app = create_app(app_config, provider=provider)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            c1 = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "1"}
                )
            ).json()
            c2 = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "2"}
                )
            ).json()

            t1 = asyncio.create_task(
                client.post(
                    f"/api/v1/conversations/{c1['id']}/chat/stream",
                    headers=auth_headers,
                    json={"content": "First", "model_name": "qwen3.5:2b", "provider": "ollama"},
                )
            )
            await asyncio.wait_for(provider.entered.wait(), timeout=2.0)

            t2 = asyncio.create_task(
                client.post(
                    f"/api/v1/conversations/{c2['id']}/chat/stream",
                    headers=auth_headers,
                    json={"content": "Queued", "model_name": "qwen3.5:2b", "provider": "ollama"},
                )
            )
            await asyncio.sleep(0.05)

            rt = (await client.get("/api/v1/runtime/status", headers=auth_headers)).json()
            queued_job_id = rt["scheduler"]["queued_jobs"][0]["job_id"]
            await client.post(f"/api/v1/chat/jobs/{queued_job_id}/cancel", headers=auth_headers)

            r2 = await asyncio.wait_for(t2, timeout=2.0)
            assert any(name == "cancelled" for name, _ in _parse_sse(r2.text))
            msgs2 = (
                await client.get(f"/api/v1/conversations/{c2['id']}/messages", headers=auth_headers)
            ).json()
            assert msgs2[-1]["status"] == "cancelled"

            # Clean up t1
            active_id = rt["scheduler"]["active_job"]["job_id"]
            await client.post(f"/api/v1/chat/jobs/{active_id}/cancel", headers=auth_headers)
            await asyncio.wait_for(t1, timeout=2.0)


@pytest.mark.asyncio
async def test_i1_premature_eof_without_done_marks_failed(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    app = create_app(app_config, provider=PrematureEofProvider())
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            conv = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "E"}
                )
            ).json()
            resp = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={"content": "Hi", "model_name": "qwen3.5:2b", "provider": "ollama"},
            )
            assert any(name == "error" for name, _ in _parse_sse(resp.text))
            msgs = (
                await client.get(
                    f"/api/v1/conversations/{conv['id']}/messages", headers=auth_headers
                )
            ).json()
            assert msgs[-1]["status"] == "failed"


@pytest.mark.asyncio
async def test_i3_omitted_total_duration_stays_null(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    app = create_app(app_config, provider=OmittedMetricsProvider())
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            conv = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "M"}
                )
            ).json()
            await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={"content": "Hi", "model_name": "qwen3.5:2b", "provider": "ollama"},
            )
            usage = (
                await client.get(f"/api/v1/conversations/{conv['id']}/usage", headers=auth_headers)
            ).json()
            assert usage["totals"]["latency_ms"] is None
            assert usage["totals"]["input_tokens"] is None
            assert usage["totals"]["output_tokens"] is None


def test_i4_secret_redaction_covers_parameterized_args() -> None:
    filt = SecretRedactingFilter()
    record = logging.LogRecord(
        name="kiln.test",
        level=logging.INFO,
        pathname="",
        lineno=0,
        msg="Header X-Kiln-Token=%s",
        args=("super-secret-value",),
        exc_info=None,
    )
    filt.filter(record)
    assert "super-secret-value" not in record.getMessage()
    assert "[REDACTED]" in record.getMessage()
