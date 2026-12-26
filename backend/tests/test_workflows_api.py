import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import AppConfig
from app.main import create_app
from app.providers.base import BaseProvider, ModelInfo, ProviderStreamChunk


class _ApiMockProvider(BaseProvider):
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
        user_msg = messages[-1]["content"]
        if "produce a concise JSON execution plan" in user_msg:
            plan = json.dumps(
                {
                    "title": "API Test Plan",
                    "tasks": [
                        {
                            "task_key": "t1",
                            "title": "Draft API",
                            "description": "Draft endpoint",
                            "assigned_agent_slug": "backend-developer",
                            "depends_on": [],
                            "priority": 10,
                        }
                    ],
                }
            )
            yield ProviderStreamChunk(delta=plan, done=True, input_tokens=10, output_tokens=20)
        else:
            yield ProviderStreamChunk(
                delta="Task output ok", done=True, input_tokens=8, output_tokens=6
            )


@pytest.mark.asyncio
async def test_workflows_api_mentions_orchestrate_and_sse(tmp_path: Path) -> None:
    cfg = AppConfig(
        db_path=str(tmp_path / "wf_api.db"),
        api_token="test-token-123",
    )
    app = create_app(settings=cfg, provider=_ApiMockProvider())
    headers = {"X-Kiln-Token": "test-token-123"}

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            # 1. Mention resolve ambiguous -> 409 with details.candidates
            r_amb = await client.post(
                "/api/v1/mentions/resolve",
                headers=headers,
                json={"content": "@developer check this"},
            )
            assert r_amb.status_code == 409
            err_body = r_amb.json()["error"]
            assert err_body["code"] == "MENTION_AMBIGUOUS"
            assert len(err_body["details"]["candidates"]) >= 2

            # 2. Create conversation
            r_conv = await client.post(
                "/api/v1/conversations",
                headers=headers,
                json={"title": "Orch Room", "default_model_name": "qwen3.5:2b"},
            )
            assert r_conv.status_code == 201
            conv_id = r_conv.json()["id"]

            # 3. Single @mention returns single_agent routing mode
            r_single = await client.post(
                f"/api/v1/conversations/{conv_id}/orchestrate",
                headers=headers,
                json={"content": "@frontend-developer review spacing"},
            )
            assert r_single.status_code == 201
            assert r_single.json()["routing_mode"] == "single_agent"
            assert r_single.json()["target_agent_id"] is not None

            # 4. @all starts workflow and streams snapshot + completion
            r_orch = await client.post(
                f"/api/v1/conversations/{conv_id}/orchestrate",
                headers=headers,
                json={"content": "@all draft API", "model_name": "qwen3.5:2b"},
            )
            assert r_orch.status_code == 201
            body = r_orch.json()
            assert body["routing_mode"] == "manager_orchestrated"
            wf_id = body["workflow"]["id"]

            events: list[str] = []
            async with client.stream(
                "GET", f"/api/v1/workflows/{wf_id}/stream", headers=headers
            ) as resp:
                assert resp.status_code == 200
                async for line in resp.aiter_lines():
                    if line.startswith("event: "):
                        events.append(line.removeprefix("event: ").strip())

            assert "workflow_snapshot" in events
            await app.state.orchestrator.wait_for_workflow(wf_id)

            # 5. List and get workflow
            r_list = await client.get(
                f"/api/v1/workflows?conversation_id={conv_id}", headers=headers
            )
            assert r_list.status_code == 200
            assert len(r_list.json()) == 1

            r_get = await client.get(f"/api/v1/workflows/{wf_id}", headers=headers)
            assert r_get.status_code == 200
            wf_detail = r_get.json()
            assert wf_detail["status"] == "completed"
            assert len(wf_detail["tasks"]) == 1
            assert wf_detail["tasks"][0]["status"] == "completed"
