import asyncio
from collections.abc import AsyncIterator

import httpx
import pytest

from app.core.config import AppConfig
from app.main import create_app
from app.providers.base import BaseProvider, ModelInfo, ProviderStreamChunk
from tests.test_scheduler_and_chat_stream import _parse_sse


class CapturingProvider(BaseProvider):
    provider_name = "ollama"

    def __init__(self, stall: bool = False) -> None:
        self.calls: list[dict[str, object]] = []
        self.stall = stall
        self.entered = asyncio.Event()
        self.fail_once = False

    async def list_models(self, base_url: str) -> list[ModelInfo]:
        return [ModelInfo(name="qwen3.5:2b"), ModelInfo(name="qwen2.5-coder:1.5b")]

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
        self.calls.append(
            {
                "model_name": model_name,
                "messages": list(messages),
                "temperature": temperature,
                "num_ctx": num_ctx,
            }
        )
        self.entered.set()
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError("Transient error")
        if self.stall:
            yield ProviderStreamChunk(delta="Waiting...")
            await asyncio.sleep(30)
            return
        yield ProviderStreamChunk(delta="Reviewed ")
        yield ProviderStreamChunk(delta="OK")
        yield ProviderStreamChunk(
            delta="",
            done=True,
            input_tokens=30,
            output_tokens=12,
            latency_ms=210,
        )


@pytest.mark.asyncio
async def test_chat_with_agent_injects_system_prompt_num_ctx_and_records_run(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = CapturingProvider()
    app = create_app(app_config, provider=provider)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            conv = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "Review"}
                )
            ).json()

            resp = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={
                    "content": "Review this diff",
                    "model_name": "qwen3.5:2b",
                    "provider": "ollama",
                    "agent_id": "builtin-code-reviewer",
                },
            )
            assert resp.status_code == 200
            events = _parse_sse(resp.text)
            assert any(name == "done" for name, _ in events)

            assert len(provider.calls) == 1
            call = provider.calls[0]
            assert call["num_ctx"] == 4096
            sent_msgs = call["messages"]
            assert isinstance(sent_msgs, list)
            assert sent_msgs[0]["role"] == "system"
            assert "Code Reviewer" in sent_msgs[0]["content"]
            assert sent_msgs[1] == {"role": "user", "content": "Review this diff"}

            msgs = (
                await client.get(
                    f"/api/v1/conversations/{conv['id']}/messages", headers=auth_headers
                )
            ).json()
            assert msgs[-1]["sender_id"] == "builtin-code-reviewer"
            assert msgs[-1]["metadata"]["agent_name"] == "Code Reviewer"

            convs = (await client.get("/api/v1/conversations", headers=auth_headers)).json()
            assert convs[0]["default_agent_id"] == "builtin-code-reviewer"

            runs = (
                await client.get(
                    "/api/v1/agents/builtin-code-reviewer/runs", headers=auth_headers
                )
            ).json()
            assert len(runs) == 1
            assert runs[0]["status"] == "completed"
            assert runs[0]["input_tokens"] == 30
            assert runs[0]["output_tokens"] == 12
            assert runs[0]["latency_ms"] == 210


@pytest.mark.asyncio
async def test_disabled_agent_blocked_in_chat_retry_and_test(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = CapturingProvider()
    provider.fail_once = True
    app = create_app(app_config, provider=provider)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            conv = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "Dis"}
                )
            ).json()
            # Trigger a failed turn with builtin-qa-tester first
            await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={
                    "content": "Run plan",
                    "model_name": "qwen3.5:2b",
                    "agent_id": "builtin-qa-tester",
                },
            )
            msgs = (
                await client.get(
                    f"/api/v1/conversations/{conv['id']}/messages", headers=auth_headers
                )
            ).json()
            failed_msg_id = msgs[-1]["id"]

            # Now disable builtin-qa-tester
            await client.patch(
                "/api/v1/agents/builtin-qa-tester",
                headers=auth_headers,
                json={"enabled": False},
            )

            r_chat = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={
                    "content": "Another",
                    "model_name": "qwen3.5:2b",
                    "agent_id": "builtin-qa-tester",
                },
            )
            assert r_chat.status_code == 409
            assert r_chat.json()["error"]["code"] == "AGENT_DISABLED"

            r_retry = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={
                    "retry_assistant_message_id": failed_msg_id,
                    "model_name": "qwen3.5:2b",
                },
            )
            assert r_retry.status_code == 409
            assert r_retry.json()["error"]["code"] == "AGENT_DISABLED"

            r_test = await client.post(
                "/api/v1/agents/builtin-qa-tester/test",
                headers=auth_headers,
                json={"prompt": "Hello", "model_name": "qwen3.5:2b"},
            )
            assert r_test.status_code == 409
            assert r_test.json()["error"]["code"] == "AGENT_DISABLED"


@pytest.mark.asyncio
async def test_model_resolution_precedence(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = CapturingProvider()
    app = create_app(app_config, provider=provider)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            await client.patch(
                "/api/v1/settings",
                headers=auth_headers,
                json={"default_model": "app-default:1b"},
            )
            await client.patch(
                "/api/v1/agents/builtin-backend-developer",
                headers=auth_headers,
                json={
                    "model_preferences": [
                        {"priority": 1, "provider": "ollama", "model_name": "qwen2.5-coder:1.5b"}
                    ]
                },
            )
            conv = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "ModelPrec"}
                )
            ).json()

            # No explicit model_name -> uses agent priority=1 model
            r1 = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={"content": "Build API", "agent_id": "builtin-backend-developer"},
            )
            assert r1.status_code == 200
            assert provider.calls[-1]["model_name"] == "qwen2.5-coder:1.5b"

            # Explicit override wins over agent preference
            r2 = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={
                    "content": "Override",
                    "agent_id": "builtin-backend-developer",
                    "model_name": "qwen3.5:2b",
                },
            )
            assert r2.status_code == 200
            assert provider.calls[-1]["model_name"] == "qwen3.5:2b"


@pytest.mark.asyncio
async def test_agent_test_prompt_runs_via_scheduler_and_cancels_on_disconnect(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    # Happy path
    p_ok = CapturingProvider(stall=False)
    app_ok = create_app(app_config, provider=p_ok)
    async with app_ok.router.lifespan_context(app_ok):
        transport = httpx.ASGITransport(app=app_ok)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.post(
                "/api/v1/agents/builtin-manager/test",
                headers=auth_headers,
                json={"prompt": "Say hi", "model_name": "qwen3.5:2b"},
            )
            assert res.status_code == 200
            body = res.json()
            assert body["status"] == "completed"
            assert body["content"] == "Reviewed OK"
            assert body["input_tokens"] == 30
            assert body["output_tokens"] == 12

            runs = (
                await client.get("/api/v1/agents/builtin-manager/runs", headers=auth_headers)
            ).json()
            assert runs[0]["run_type"] == "test_prompt"
            assert runs[0]["conversation_id"] is None
            assert runs[0]["status"] == "completed"

    # Disconnect cancels stalled test prompt cleanly
    p_stall = CapturingProvider(stall=True)
    app_stall = create_app(app_config, provider=p_stall)
    async with app_stall.router.lifespan_context(app_stall):
        transport = httpx.ASGITransport(app=app_stall)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            task = asyncio.create_task(
                client.post(
                    "/api/v1/agents/builtin-manager/test",
                    headers=auth_headers,
                    json={"prompt": "Slow test", "model_name": "qwen3.5:2b"},
                )
            )
            await asyncio.wait_for(p_stall.entered.wait(), timeout=2.0)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            await asyncio.sleep(0.08)

            rt = (await client.get("/api/v1/runtime/status", headers=auth_headers)).json()
            assert rt["scheduler"]["active_job"] is None
            runs = (
                await client.get("/api/v1/agents/builtin-manager/runs", headers=auth_headers)
            ).json()
            assert runs[0]["status"] == "cancelled"
