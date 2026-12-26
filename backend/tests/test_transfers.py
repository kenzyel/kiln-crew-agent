import asyncio
import hashlib

import httpx
import pytest

from app.core.errors import AppError
from app.services.transfers import Artifact, Transfers


def artifact(data: bytes) -> Artifact:
    return Artifact(
        repo="test/model",
        revision="a" * 40,
        filename="tiny.gguf",
        size=len(data),
        digest=hashlib.sha256(data).hexdigest(),
    )


def transport(monkeypatch, handler):
    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(handler), **kw)
    )


@pytest.mark.asyncio
async def test_pinned_resume_and_import(tmp_path, monkeypatch):
    data = b"GGUF-test"
    source = artifact(data)
    manager = Transfers(tmp_path)
    (tmp_path / (source.digest + ".part")).write_bytes(data[:4])

    registered = False

    def handler(request):
        nonlocal registered
        if request.url.host == "huggingface.co":
            assert source.revision in request.url.path
            assert request.headers["Range"] == "bytes=4-"
            return httpx.Response(206, headers={"Content-Range": "bytes 4-8/9"}, content=data[4:])
        assert request.url.host == "127.0.0.1"
        if request.url.path.startswith("/api/blobs/"):
            if request.method == "HEAD":
                return httpx.Response(404)
            assert request.content == data
            return httpx.Response(201)
        if request.url.path == "/api/create":
            registered = True
            assert source.digest.encode() in request.content
            return httpx.Response(200, json={"status": "success"})
        if not registered:
            return httpx.Response(200, json={"models": []})
        return httpx.Response(200, json={"models": [{"name": f"kiln-{source.digest[:24]}:latest"}]})

    transport(monkeypatch, handler)
    job = manager.start(source)
    assert manager.start(source) is job
    await manager.tasks[source.digest]
    assert job.status == "verified"
    manager = Transfers(tmp_path)
    await manager.install(source.digest)
    await manager.tasks[source.digest]
    assert manager.jobs[source.digest].status == "installed"


@pytest.mark.asyncio
async def test_reject_corrupt_or_ignored_range(tmp_path, monkeypatch):
    source = artifact(b"GGUF-test")
    manager = Transfers(tmp_path)
    transport(monkeypatch, lambda _: httpx.Response(200, content=b"GGUF-fake"))
    partial = tmp_path / (source.digest + ".part")
    partial.write_bytes(b"GGUF")
    job = manager.start(source)
    await manager.tasks[source.digest]
    assert partial.read_bytes() == b"GGUF"
    assert job.status == "failed"
    partial.unlink()
    manager.start(source)
    await manager.tasks[source.digest]
    assert job.status == "failed"
    assert manager.file(job, ".quarantine").exists()
    with pytest.raises(AppError):
        await manager.install(source.digest)


@pytest.mark.asyncio
async def test_pause_restart_and_low_disk(tmp_path, monkeypatch):
    source = artifact(b"GGUF-test")
    manager = Transfers(tmp_path)
    started = asyncio.Event()

    async def stall(request):
        started.set()
        await asyncio.Event().wait()

    transport(monkeypatch, stall)
    manager.start(source)
    await asyncio.wait_for(started.wait(), 2)
    await manager.pause(source.digest)
    assert Transfers(tmp_path).jobs[source.digest].status == "paused"
    monkeypatch.setattr(
        "app.services.transfers.shutil.disk_usage", lambda _: type("Disk", (), {"free": 1})
    )
    with pytest.raises(AppError, match="Ruang"):
        manager.start(source)


def test_local_file_auth_validation_and_dedup(client, auth_headers):
    endpoint = "/api/v1/models/local-file"
    payload = b"GGUF" + (3).to_bytes(4, "little") + bytes(16)
    params = {"filename": "sample.gguf"}
    assert client.post(endpoint, params=params, content=payload).status_code == 401
    assert client.post(endpoint, params={"filename": "../bad.gguf"}, headers=auth_headers,
                       content=payload).status_code == 422
    assert client.post(endpoint, params=params, headers=auth_headers,
                       content=bytes(24)).status_code == 422
    result = client.post(endpoint, params=params, headers=auth_headers, content=payload)
    assert result.json()["status"] == "local"
    assert client.post(endpoint, params=params, headers=auth_headers,
                       content=payload).status_code == 409
    assert len(client.get("/api/v1/models/downloads", headers=auth_headers).json()) == 1



@pytest.mark.asyncio
async def test_secret_not_forwarded_to_cdn_or_saved(tmp_path, monkeypatch):
    data = b"GGUF-sample"
    source = artifact(data)
    manager = Transfers(tmp_path)
    bearer = "Bearer hf_test_only_value"

    def handle(request):
        if request.url.host == "huggingface.co":
            assert request.headers["Authorization"] == bearer
            return httpx.Response(302, headers={"Location": "https://cdn.example.org/file"})
        assert "Authorization" not in request.headers
        return httpx.Response(200, content=data)

    transport(monkeypatch, handle)
    job = manager.start(source, {"Authorization": bearer})
    await manager.tasks[source.digest]
    assert job.status == "verified"
    assert bearer not in manager.file(job, ".json").read_text()


def test_hub_access_rejected_then_connected(client, auth_headers, monkeypatch):
    from app.core.secrets import InMemorySecretStore

    client.app.state.secret_store = InMemorySecretStore()
    url = "/api/v1/models/hub-access"
    key = "hf_testvalue012345"
    replies = iter([httpx.Response(403), httpx.Response(200, json={"auth": {"accessToken": {"role": "read"}}})])
    transport(monkeypatch, lambda request: next(replies))
    result = client.put(url, headers=auth_headers, json={"token": key})
    assert result.status_code == 403
    assert key not in result.text
    assert not client.get(url, headers=auth_headers).json()["connected"]
    result = client.put(url, headers=auth_headers, json={"token": key})
    assert result.json()["connected"] and key not in result.text
    assert not client.delete(url, headers=auth_headers).json()["connected"]



def test_model_card_pinned_source_size_and_redirect(client, auth_headers, monkeypatch):
    endpoint = "/api/v1/models/card"
    revision = "a" * 40
    params = {"repo": "test/model", "revision": revision}
    replies = iter([
        httpx.Response(200, content=b"# Model\n<script>untrusted</script>"),
        httpx.Response(200, content=b"x" * 524289),
        httpx.Response(302, headers={"location": "https://example.invalid/"}),
    ])

    def handler(request):
        assert str(request.url) == f"https://huggingface.co/test/model/raw/{revision}/README.md"
        return next(replies)

    transport(monkeypatch, handler)
    assert client.get(endpoint, params=params).status_code == 401
    for change in ({"repo": "../test"}, {"revision": "main"}):
        assert client.get(endpoint, params={**params, **change}, headers=auth_headers).status_code == 422
    result = client.get(endpoint, params=params, headers=auth_headers)
    assert result.headers["content-type"].startswith("application/json")
    assert result.json()["text"].startswith("# Model")
    assert client.get(endpoint, params=params, headers=auth_headers).status_code == 413
    assert client.get(endpoint, params=params, headers=auth_headers).status_code == 404

