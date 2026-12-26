import httpx
from fastapi.testclient import TestClient

from app.core.config import AppConfig
from app.main import create_app
from app.providers.ollama import OllamaProvider


def test_list_models_parses_ollama_tags(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "qwen3.5:2b",
                        "size": 1_500_000_000,
                        "modified_at": "2026-12-01T10:00:00Z",
                        "details": {
                            "parameter_size": "2B",
                            "quantization_level": "Q4_K_M",
                        },
                    },
                    {
                        "name": "gemma3:1b",
                        "size": 800_000_000,
                        "modified_at": "2026-12-02T10:00:00Z",
                        "details": {
                            "parameter_size": "1B",
                            "quantization_level": "Q4_0",
                        },
                    },
                ]
            },
        )

    provider = OllamaProvider(transport=httpx.MockTransport(handler))
    app = create_app(app_config, provider=provider)
    with TestClient(app) as client:
        res = client.get("/api/v1/models", headers=auth_headers)
        assert res.status_code == 200
        body = res.json()
        assert body["provider"] == "ollama"
        assert body["connected"] is True
        assert body["error"] is None
        assert len(body["models"]) == 2
        assert body["models"][0]["name"] == "qwen3.5:2b"
        assert body["models"][0]["parameter_size"] == "2B"
        assert body["models"][0]["quantization_level"] == "Q4_K_M"


def test_list_models_handles_ollama_offline(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=request)

    provider = OllamaProvider(transport=httpx.MockTransport(handler))
    app = create_app(app_config, provider=provider)
    with TestClient(app) as client:
        res = client.get("/api/v1/models", headers=auth_headers)
        assert res.status_code == 200
        body = res.json()
        assert body["connected"] is False
        assert body["models"] == []
        assert body["error"] is not None and len(body["error"]) > 0


def test_test_connection_validates_unsaved_url(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": []})

    provider = OllamaProvider(transport=httpx.MockTransport(handler))
    app = create_app(app_config, provider=provider)
    with TestClient(app) as client:
        blocked = client.post(
            "/api/v1/models/test-connection",
            headers=auth_headers,
            json={"base_url": "http://192.168.1.99:11434"},
        )
        assert blocked.status_code == 422
        assert blocked.json()["error"]["code"] == "VALIDATION_ERROR"

        ok = client.post(
            "/api/v1/models/test-connection",
            headers=auth_headers,
            json={"base_url": "http://localhost:11434/"},
        )
        assert ok.status_code == 200
        assert ok.json()["connected"] is True
        assert ok.json()["base_url"] == "http://localhost:11434"

        saved = client.get("/api/v1/settings", headers=auth_headers).json()
        assert saved["ollama_base_url"] == "http://127.0.0.1:11434"


def test_runtime_status_caches_ollama_probe_5s(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"models": []})

    provider = OllamaProvider(transport=httpx.MockTransport(handler))
    app = create_app(app_config, provider=provider)
    with TestClient(app) as client:
        r1 = client.get("/api/v1/runtime/status", headers=auth_headers)
        r2 = client.get("/api/v1/runtime/status", headers=auth_headers)
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert calls == 1
        body = r1.json()
        assert body["db_ok"] is True
        assert body["ollama"]["connected"] is True
        assert body["scheduler"]["max_local_concurrency"] == 1
        assert body["scheduler"]["active_job"] is None
        assert body["scheduler"]["queued_jobs"] == []
