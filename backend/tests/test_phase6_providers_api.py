import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import AppConfig
from app.core.secrets import InMemorySecretStore
from app.main import create_app
from app.providers.base import BaseProvider, ModelInfo, ProviderStreamChunk
from app.providers.litellm_provider import LiteLLMCloudProvider


class _FailingOllamaProvider(BaseProvider):
    async def list_models(self, base_url: str) -> list[ModelInfo]:
        return []

    async def check_health(
        self, base_url: str, use_cache: bool = False
    ) -> tuple[bool, str | None]:
        return False, "Ollama offline"

    async def stream_chat(
        self,
        base_url: str,
        model_name: str,
        messages: list[dict[str, str]],
        temperature: float | None,
        cancel_event: asyncio.Event,
        num_ctx: int | None = None,
    ) -> AsyncIterator[ProviderStreamChunk]:
        raise RuntimeError("Ollama connection refused")
        yield ProviderStreamChunk()


class _FakeCloudProvider(LiteLLMCloudProvider):
    async def test_connection(self, **kwargs):
        return True, 25, None

    async def stream_chat(self, **kwargs) -> AsyncIterator[ProviderStreamChunk]:
        yield ProviderStreamChunk(delta="Cloud fallback reply!", done=False)
        yield ProviderStreamChunk(
            delta="",
            done=True,
            input_tokens=12,
            output_tokens=6,
            latency_ms=40,
            cost_amount=0.0012,
            cost_currency="USD",
            cost_is_estimated=True,
        )


@pytest.mark.asyncio
async def test_cloud_providers_crud_hybrid_fallback_and_usage_summary(tmp_path: Path) -> None:
    db_file = tmp_path / "phase6_api.db"
    secrets = InMemorySecretStore()
    cfg = AppConfig(db_path=str(db_file), api_token="tok-6")
    app = create_app(
        settings=cfg,
        provider=_FailingOllamaProvider(),
        cloud_provider=_FakeCloudProvider(),
        secret_store=secrets,
    )
    headers = {"X-Kiln-Token": "tok-6"}

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
            raw_secret = "sk-super-secret-value-9988"
            # 1. Create cloud provider -> secret goes to SecretStore, never in response or DB
            r_create = await client.post(
                "/api/v1/providers",
                headers=headers,
                json={
                    "name": "openai",
                    "display_name": "OpenAI",
                    "provider_type": "openai",
                    "default_model": "gpt-4o-mini",
                    "enabled": True,
                    "api_key": raw_secret,
                },
            )
            assert r_create.status_code == 201
            body = r_create.json()
            assert body["has_api_key"] is True
            assert body["key_hint"] == "...9988"
            assert raw_secret not in r_create.text
            assert secrets.get_secret(f"provider:{body['id']}") == raw_secret
            assert raw_secret.encode() not in db_file.read_bytes()

            # 2. Test provider connection
            r_test = await client.post(
                f"/api/v1/providers/{body['id']}/test", headers=headers
            )
            assert r_test.status_code == 200
            assert r_test.json()["connected"] is True

            # 3. Enable hybrid mode + allow_cloud_fallback + budget
            r_set = await client.patch(
                "/api/v1/settings",
                headers=headers,
                json={
                    "ai_mode": "hybrid",
                    "allow_cloud_fallback": True,
                    "monthly_budget_usd": 10.0,
                },
            )
            assert r_set.status_code == 200
            assert r_set.json()["ai_mode"] == "hybrid"

            # 4. Stream chat when Ollama fails -> falls back to cloud cleanly
            r_conv = await client.post(
                "/api/v1/conversations",
                headers=headers,
                json={"title": "Hybrid Chat", "default_model_name": "qwen3.5:2b"},
            )
            conv_id = r_conv.json()["id"]

            denied = await client.post(
                f"/api/v1/conversations/{conv_id}/chat/stream",
                headers=headers, json={"content": "Private", "model_name": "qwen3.5:2b"},
            )
            assert "Cloud fallback reply!" not in denied.text
            assert "event: error" in denied.text

            chunks: list[str] = []
            async with client.stream(
                "POST",
                f"/api/v1/conversations/{conv_id}/chat/stream",
                headers=headers,
                json={"content": "Hello hybrid", "model_name": "qwen3.5:2b",
                      "cloud_consent": {"provider_id": body["id"], "provider_type": "openai",
                                        "model_name": "gpt-4o-mini", "api_base": None}},
            ) as resp:
                assert resp.status_code == 200
                async for line in resp.aiter_lines():
                    chunks.append(line)

            joined = "\n".join(chunks)
            assert "Cloud fallback reply!" in joined
            assert '"fallback_used": true' in joined

            # 5. Usage summary shows real cost and fallback count
            r_sum = await client.get("/api/v1/usage/summary", headers=headers)
            assert r_sum.status_code == 200
            summary = r_sum.json()
            assert summary["fallback_count"] == 1
            assert summary["current_month_cloud_spend_usd"] == pytest.approx(0.0012, abs=1e-6)

            changed = await client.patch("/api/v1/settings", headers=headers,
                                         json={"ai_mode": "cloud", "allow_cloud_fallback": False})
            assert changed.json()["ai_mode"] == "cloud"
            new_chat = await client.post("/api/v1/conversations", headers=headers,
                                          json={"title": "Cloud only"})
            url = "/api/v1/conversations/" + new_chat.json()["id"] + "/chat/stream"
            consent = {"provider_id": body["id"], "provider_type": "openai",
                       "model_name": "gpt-4o-mini", "api_base": None}
            for mismatch in ({"model_name": "other"}, {"provider_id": "other"},
                             {"api_base": "https://example.invalid"}, {"provider_type": "gemini"}):
                rejected = await client.post(url, headers=headers, json={
                    "content": "Never transmit", "cloud_consent": {**consent, **mismatch}})
                assert "Cloud fallback reply!" not in rejected.text
            approved = await client.post(url, headers=headers, json={
                "content": "Cloud only", "cloud_consent": consent})
            assert "Cloud fallback reply!" in approved.text
            assert '"fallback_used": false' in approved.text

            # 6. Deleting provider removes secret from OS secret store
            r_del = await client.delete(f"/api/v1/providers/{body['id']}", headers=headers)
            assert r_del.status_code == 204
            assert secrets.has_secret(f"provider:{body['id']}") is False
