import asyncio

import httpx
import pytest

from app.agents.runtime import run_agent_test_prompt
from app.core.config import AppConfig
from app.main import create_app
from app.schemas.agent import AgentTestRequest
from tests.test_phase3_agent_runtime import CapturingProvider
from tests.test_scheduler_and_chat_stream import _parse_sse


@pytest.mark.asyncio
async def test_c1_test_prompt_cancels_when_is_disconnected_returns_true(
    app_config: AppConfig,
) -> None:
    provider = CapturingProvider(stall=True)
    app = create_app(app_config, provider=provider)
    async with app.router.lifespan_context(app):
        disconnected = False

        async def is_disconnected() -> bool:
            return disconnected

        run_task = asyncio.create_task(
            run_agent_test_prompt(
                db=app.state.db,
                provider=provider,
                scheduler=app.state.scheduler,
                agent_id="builtin-manager",
                payload=AgentTestRequest(prompt="Stall", model_name="qwen3.5:2b"),
                is_disconnected=is_disconnected,
            )
        )
        await asyncio.wait_for(provider.entered.wait(), timeout=2.0)
        disconnected = True

        result = await asyncio.wait_for(run_task, timeout=2.0)
        assert result.status == "cancelled"
        assert app.state.scheduler.snapshot().active_job is None


@pytest.mark.asyncio
async def test_i5_i6_retry_deleted_agent_falls_back_and_direct_clears_default(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = CapturingProvider()
    provider.fail_once = True
    app = create_app(app_config, provider=provider)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            custom = (
                await client.post(
                    "/api/v1/agents",
                    headers=auth_headers,
                    json={
                        "name": "ephemeral-bot",
                        "display_name": "Ephemeral",
                        "category": "custom",
                        "role": "Temp",
                        "system_prompt": "Temp prompt.",
                    },
                )
            ).json()
            conv = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "C"}
                )
            ).json()

            # Failed turn with custom agent
            await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={
                    "content": "First",
                    "model_name": "qwen3.5:2b",
                    "agent_id": custom["id"],
                },
            )
            msgs = (
                await client.get(
                    f"/api/v1/conversations/{conv['id']}/messages", headers=auth_headers
                )
            ).json()
            failed_msg_id = msgs[-1]["id"]

            # Delete custom agent, then retry -> should fall back cleanly to Direct Model
            await client.delete(f"/api/v1/agents/{custom['id']}", headers=auth_headers)
            r_retry = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={
                    "retry_assistant_message_id": failed_msg_id,
                    "model_name": "qwen3.5:2b",
                },
            )
            assert r_retry.status_code == 200
            assert any(name == "done" for name, _ in _parse_sse(r_retry.text))

            # Switch to builtin-manager, then back to Direct Model -> default_agent_id cleared
            await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={
                    "content": "With manager",
                    "model_name": "qwen3.5:2b",
                    "agent_id": "builtin-manager",
                },
            )
            c_with = (await client.get("/api/v1/conversations", headers=auth_headers)).json()[0]
            assert c_with["default_agent_id"] == "builtin-manager"

            await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={"content": "Direct now", "model_name": "qwen3.5:2b"},
            )
            c_direct = (await client.get("/api/v1/conversations", headers=auth_headers)).json()[0]
            assert c_direct["default_agent_id"] is None
