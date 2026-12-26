import asyncio
import json
from collections.abc import AsyncIterator

import httpx
import pytest

from app.core.config import AppConfig
from app.main import create_app
from app.providers.base import BaseProvider, ModelInfo, ProviderStreamChunk


def _parse_sse(raw: str) -> list[tuple[str, dict[str, object]]]:
    events: list[tuple[str, dict[str, object]]] = []
    event_name = ""
    data_lines: list[str] = []
    for line in raw.splitlines():
        if line.startswith("event:"):
            event_name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())
        elif line == "" and event_name:
            payload = json.loads("\n".join(data_lines)) if data_lines else {}
            events.append((event_name, payload))
            event_name = ""
            data_lines = []
    return events


class FakeProvider(BaseProvider):
    provider_name = "ollama"

    def __init__(
        self,
        chunks: list[ProviderStreamChunk] | None = None,
        delay_sec: float = 0.0,
        fail_after_first: bool = False,
    ) -> None:
        self.chunks = chunks or [
            ProviderStreamChunk(delta="Hello "),
            ProviderStreamChunk(delta="Kiln"),
            ProviderStreamChunk(delta="!"),
            ProviderStreamChunk(
                delta="",
                done=True,
                input_tokens=42,
                output_tokens=15,
                latency_ms=320,
            ),
        ]
        self.delay_sec = delay_sec
        self.fail_after_first = fail_after_first
        self.received_histories: list[list[dict[str, str]]] = []
        self.active_count = 0
        self.max_observed_active = 0
        self.first_token_sent = asyncio.Event()
        self.allow_finish = asyncio.Event()
        self.allow_finish.set()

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
        self.received_histories.append(list(messages))
        self.active_count += 1
        self.max_observed_active = max(self.max_observed_active, self.active_count)
        try:
            for idx, chunk in enumerate(self.chunks):
                if cancel_event.is_set():
                    return
                if idx == 1 and self.fail_after_first:
                    raise RuntimeError("Malformed NDJSON chunk from Ollama")
                if idx > 0 and not self.allow_finish.is_set():
                    await self._wait_or_cancel(self.allow_finish, cancel_event)
                    if cancel_event.is_set():
                        return
                if self.delay_sec > 0:
                    await asyncio.sleep(self.delay_sec)
                yield chunk
                if idx == 0:
                    self.first_token_sent.set()
        finally:
            self.active_count -= 1

    @staticmethod
    async def _wait_or_cancel(gate: asyncio.Event, cancel_event: asyncio.Event) -> None:
        gate_task = asyncio.create_task(gate.wait())
        cancel_task = asyncio.create_task(cancel_event.wait())
        done, pending = await asyncio.wait(
            {gate_task, cancel_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()


async def _make_async_client(app_config: AppConfig, provider: BaseProvider):
    app = create_app(app_config, provider=provider)
    return app


@pytest.mark.asyncio
async def test_chat_stream_success_persists_message_and_real_usage(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = FakeProvider()
    app = await _make_async_client(app_config, provider)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            conv = (
                await client.post(
                    "/api/v1/conversations",
                    headers=auth_headers,
                    json={"title": "Stream Test"},
                )
            ).json()

            resp = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={"content": "Hi there", "model_name": "qwen3.5:2b", "provider": "ollama"},
            )
            assert resp.status_code == 200
            events = _parse_sse(resp.text)
            names = [e[0] for e in events]
            assert names[0] == "job_queued"
            assert names[1] == "job_started"
            assert names.count("token") == 3
            assert names[-1] == "done"
            done_payload = events[-1][1]
            assert done_payload["content"] == "Hello Kiln!"
            assert done_payload["usage"]["input_tokens"] == 42  # type: ignore[index]
            assert done_payload["usage"]["output_tokens"] == 15  # type: ignore[index]
            assert done_payload["usage"]["latency_ms"] == 320  # type: ignore[index]

            msgs = (
                await client.get(
                    f"/api/v1/conversations/{conv['id']}/messages", headers=auth_headers
                )
            ).json()
            assert len(msgs) == 2
            assert msgs[0]["sender_type"] == "user"
            assert msgs[1]["sender_type"] == "assistant"
            assert msgs[1]["status"] == "completed"
            assert msgs[1]["content"] == "Hello Kiln!"

            usage = (
                await client.get(f"/api/v1/conversations/{conv['id']}/usage", headers=auth_headers)
            ).json()
            assert usage["totals"]["input_tokens"] == 42
            assert usage["totals"]["output_tokens"] == 15
            assert usage["totals"]["latency_ms"] == 320
            assert len(usage["records"]) == 1


@pytest.mark.asyncio
async def test_scheduler_serializes_concurrent_jobs_and_reports_queue_position(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = FakeProvider(delay_sec=0.02)
    provider.allow_finish.clear()
    app = await _make_async_client(app_config, provider)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            c1 = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "A"}
                )
            ).json()
            c2 = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "B"}
                )
            ).json()

            task1 = asyncio.create_task(
                client.post(
                    f"/api/v1/conversations/{c1['id']}/chat/stream",
                    headers=auth_headers,
                    json={"content": "Job A", "model_name": "qwen3.5:2b", "provider": "ollama"},
                )
            )
            await asyncio.wait_for(provider.first_token_sent.wait(), timeout=2.0)

            task2 = asyncio.create_task(
                client.post(
                    f"/api/v1/conversations/{c2['id']}/chat/stream",
                    headers=auth_headers,
                    json={"content": "Job B", "model_name": "qwen3.5:2b", "provider": "ollama"},
                )
            )
            await asyncio.sleep(0.05)
            provider.allow_finish.set()

            r1, r2 = await asyncio.gather(task1, task2)
            assert provider.max_observed_active == 1
            ev2 = _parse_sse(r2.text)
            queued_ev = next(p for name, p in ev2 if name == "job_queued")
            assert int(queued_ev["position"]) >= 1  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_cancel_active_job_saves_partial_content_and_frees_slot(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = FakeProvider()
    provider.allow_finish.clear()
    app = await _make_async_client(app_config, provider)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            conv = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "C"}
                )
            ).json()

            stream_task = asyncio.create_task(
                client.post(
                    f"/api/v1/conversations/{conv['id']}/chat/stream",
                    headers=auth_headers,
                    json={"content": "Cancel me", "model_name": "qwen3.5:2b", "provider": "ollama"},
                )
            )
            await asyncio.wait_for(provider.first_token_sent.wait(), timeout=2.0)

            rt = (await client.get("/api/v1/runtime/status", headers=auth_headers)).json()
            active_job = rt["scheduler"]["active_job"]
            assert active_job is not None
            job_id = active_job["job_id"]

            cancel_res = await client.post(
                f"/api/v1/chat/jobs/{job_id}/cancel", headers=auth_headers
            )
            assert cancel_res.status_code == 200
            assert cancel_res.json()["cancelled"] is True

            resp = await stream_task
            events = _parse_sse(resp.text)
            assert any(name == "cancelled" for name, _ in events)

            msgs = (
                await client.get(
                    f"/api/v1/conversations/{conv['id']}/messages", headers=auth_headers
                )
            ).json()
            assert msgs[-1]["status"] == "cancelled"
            assert msgs[-1]["content"] == "Hello "

            # Slot is free for next job
            provider.allow_finish.set()
            resp2 = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={"content": "After cancel", "model_name": "qwen3.5:2b", "provider": "ollama"},
            )
            assert any(name == "done" for name, _ in _parse_sse(resp2.text))


@pytest.mark.asyncio
async def test_disconnect_does_not_cancel_background_job(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = FakeProvider()
    provider.allow_finish.clear()
    app = await _make_async_client(app_config, provider)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            conv = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "D"}
                )
            ).json()

            async def _read_until_first_token() -> None:
                async with client.stream(
                    "POST",
                    f"/api/v1/conversations/{conv['id']}/chat/stream",
                    headers=auth_headers,
                    json={
                        "content": "Keep running",
                        "model_name": "qwen3.5:2b",
                        "provider": "ollama",
                    },
                ) as response:
                    async for line in response.aiter_lines():
                        if line.startswith("event: token"):
                            await asyncio.sleep(10)

            reader_task = asyncio.create_task(_read_until_first_token())
            await asyncio.wait_for(provider.first_token_sent.wait(), timeout=2.0)
            reader_task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await reader_task

            provider.allow_finish.set()
            await asyncio.sleep(0.08)

            msgs = (
                await client.get(
                    f"/api/v1/conversations/{conv['id']}/messages", headers=auth_headers
                )
            ).json()
            assert msgs[-1]["status"] == "completed"
            assert msgs[-1]["content"] == "Hello Kiln!"


@pytest.mark.asyncio
async def test_retry_reuses_user_message_and_excludes_failed_history(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = FakeProvider(fail_after_first=True)
    app = await _make_async_client(app_config, provider)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            conv = (
                await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": "R"}
                )
            ).json()

            # First turn fails mid-stream
            r_fail = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={
                    "content": "Original prompt",
                    "model_name": "qwen3.5:2b",
                    "provider": "ollama",
                },
            )
            assert any(name == "error" for name, _ in _parse_sse(r_fail.text))

            msgs_before = (
                await client.get(
                    f"/api/v1/conversations/{conv['id']}/messages", headers=auth_headers
                )
            ).json()
            assert len(msgs_before) == 2
            failed_msg_id = msgs_before[1]["id"]
            assert msgs_before[1]["status"] == "failed"

            # Now provider succeeds on retry
            provider.fail_after_first = False
            r_retry = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={
                    "retry_assistant_message_id": failed_msg_id,
                    "model_name": "qwen3.5:2b",
                    "provider": "ollama",
                },
            )
            assert any(name == "done" for name, _ in _parse_sse(r_retry.text))

            msgs_after = (
                await client.get(
                    f"/api/v1/conversations/{conv['id']}/messages", headers=auth_headers
                )
            ).json()
            user_msgs = [m for m in msgs_after if m["sender_type"] == "user"]
            assert len(user_msgs) == 1
            assert msgs_after[1]["id"] == failed_msg_id
            assert msgs_after[1]["status"] == "completed"
            assert msgs_after[1]["content"] == "Hello Kiln!"

            # History sent on retry only had the user prompt (no failed assistant text)
            assert provider.received_histories[-1] == [
                {"role": "user", "content": "Original prompt"}
            ]


@pytest.mark.asyncio
async def test_malformed_chunk_marks_failed_and_releases_slot(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = FakeProvider(fail_after_first=True)
    app = await _make_async_client(app_config, provider)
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
                json={"content": "Trigger error", "model_name": "qwen3.5:2b", "provider": "ollama"},
            )
            events = _parse_sse(resp.text)
            assert any(name == "error" for name, _ in events)

            msgs = (
                await client.get(
                    f"/api/v1/conversations/{conv['id']}/messages", headers=auth_headers
                )
            ).json()
            assert msgs[-1]["status"] == "failed"
            assert msgs[-1]["content"] == "Hello "

            # Slot released: subsequent request succeeds
            provider.fail_after_first = False
            resp2 = await client.post(
                f"/api/v1/conversations/{conv['id']}/chat/stream",
                headers=auth_headers,
                json={"content": "Works now", "model_name": "qwen3.5:2b", "provider": "ollama"},
            )
            assert any(name == "done" for name, _ in _parse_sse(resp2.text))


@pytest.mark.asyncio
async def test_two_groups_keep_history_isolated_after_restart(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    provider = FakeProvider()
    app = await _make_async_client(app_config, provider)
    ids = []
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            agents = (await client.get("/api/v1/agents", headers=auth_headers)).json()
            manager = next(a["id"] for a in agents if a["name"] == "manager")
            outsider = next(a for a in agents if a["enabled"] and a["id"] != manager)
            for label in ("private alpha", "private beta"):
                response = await client.post(
                    "/api/v1/conversations", headers=auth_headers, json={"title": label, "member_ids": [manager]}
                )
                assert response.status_code == 201
                conversation_id = response.json()["id"]
                ids.append(conversation_id)
                assert response.json()["conversation_type"] == "group"
                denied = await client.post(
                    f"/api/v1/conversations/{conversation_id}/chat/stream",
                    headers=auth_headers,
                    json={"content": "blocked", "agent_id": outsider["id"], "model_name": "qwen3.5:2b"},
                )
                assert denied.status_code == 403
                denied = await client.post(
                    f"/api/v1/conversations/{conversation_id}/orchestrate",
                    headers=auth_headers,
                    json={"content": "@" + outsider["name"] + " blocked"},
                )
                assert denied.status_code >= 400
                response = await client.post(
                    f"/api/v1/conversations/{conversation_id}/chat/stream",
                    headers=auth_headers,
                    json={"content": label, "agent_id": manager, "model_name": "qwen3.5:2b", "provider": "ollama"},
                )
                assert _parse_sse(response.text)[-1][0] == "done"

    provider = FakeProvider()
    app = await _make_async_client(app_config, provider)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            for conversation_id, own, other in zip(
                ids, ("private alpha", "private beta"), ("private beta", "private alpha")
            ):
                response = await client.get(
                    f"/api/v1/conversations/{conversation_id}/messages", headers=auth_headers
                )
                assert response.status_code == 200
                assert [m["content"] for m in response.json()] == [own, "Hello Kiln!"]
                response = await client.post(
                    f"/api/v1/conversations/{conversation_id}/chat/stream",
                    headers=auth_headers,
                    json={"content": "Follow up", "agent_id": manager, "model_name": "qwen3.5:2b", "provider": "ollama"},
                )
                assert _parse_sse(response.text)[-1][0] == "done"
                history = provider.received_histories[-1]
                assert own in [message["content"] for message in history]
                assert other not in [message["content"] for message in history]
