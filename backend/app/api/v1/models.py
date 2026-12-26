import re

import httpx
from pydantic import BaseModel, SecretStr
from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.errors import AppError
from app.core.security import verify_api_token
from app.providers.base import BaseProvider
from app.schemas.model import (
    ModelItemOut,
    ModelsListOut,
    TestConnectionOut,
    TestConnectionRequest,
)
from app.services.settings_service import SettingsService, validate_ollama_base_url
from app.services.transfers import Artifact, Job

router = APIRouter(
    prefix="/models",
    tags=["models"],
    dependencies=[Depends(verify_api_token)],
)


@router.get("", response_model=ModelsListOut)
async def list_models(
    request: Request,
    session: Session = Depends(get_db),
) -> ModelsListOut:
    settings = SettingsService.get_all(session)
    provider: BaseProvider = request.app.state.provider
    try:
        items = await provider.list_models(settings.ollama_base_url)
        return ModelsListOut(
            provider=provider.provider_name,
            connected=True,
            base_url=settings.ollama_base_url,
            models=[
                ModelItemOut(
                    name=m.name,
                    size_bytes=m.size_bytes,
                    parameter_size=m.parameter_size,
                    quantization_level=m.quantization_level,
                    modified_at=m.modified_at,
                )
                for m in items
            ],
            error=None,
        )
    except Exception as exc:
        return ModelsListOut(
            provider=provider.provider_name,
            connected=False,
            base_url=settings.ollama_base_url,
            models=[],
            error=f"Ollama unavailable at {settings.ollama_base_url}: {exc}",
        )


@router.post("/test-connection", response_model=TestConnectionOut)
async def test_connection(
    payload: TestConnectionRequest,
    request: Request,
    session: Session = Depends(get_db),
) -> TestConnectionOut:
    settings = SettingsService.get_all(session)
    validated_url = validate_ollama_base_url(payload.base_url, settings.allow_remote_ollama)
    provider: BaseProvider = request.app.state.provider
    connected, error = await provider.check_health(validated_url, use_cache=False)
    return TestConnectionOut(connected=connected, base_url=validated_url, error=error)


HUB_SECRET = "catalog:huggingface"


class HubAccess(BaseModel):
    token: SecretStr


def hub_headers(request: Request) -> dict[str, str]:
    key = request.app.state.secret_store.get_secret(HUB_SECRET)
    return {"Authorization": "Bearer " + key} if key else {}


@router.get("/hub-access")
def hub_access(request: Request) -> dict:
    return {"connected": request.app.state.secret_store.has_secret(HUB_SECRET)}


@router.put("/hub-access")
async def connect_hub(payload: HubAccess, request: Request) -> dict:
    token = payload.token.get_secret_value().strip()
    if not re.fullmatch(r"hf_[A-Za-z0-9]{8,128}", token):
        raise AppError("INVALID_TOKEN", "Periksa token baca Hugging Face.", 422)
    try:
        async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
            response = await client.get("https://huggingface.co/api/whoami-v2",
                                        headers={"Authorization": "Bearer " + token})
            response.raise_for_status()
            role = response.json()["auth"]["accessToken"]["role"]
            if role not in {"read", "fineGrained"}:
                raise ValueError
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise AppError("HUB_AUTH", "Akses gagal. Gunakan token baca yang valid.", 403) from exc
    request.app.state.secret_store.set_secret(HUB_SECRET, token)
    return {"connected": True}


@router.delete("/hub-access")
def disconnect_hub(request: Request) -> dict:
    if request.app.state.transfers.tasks:
        raise AppError("BUSY", "Jeda transfer sebelum memutuskan akses.", 409)
    request.app.state.secret_store.delete_secret(HUB_SECRET)
    return {"connected": False}


@router.get("/catalog")
async def catalog(q: str, request: Request) -> list[dict]:
    query = q.strip()
    if not 2 <= len(query) <= 100:
        raise AppError("INVALID_QUERY", "Masukkan 2-100 karakter.", 422)
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            response = await client.get(
                "https://huggingface.co/api/models",
                headers=hub_headers(request),
                params={"search": query, "filter": "gguf", "limit": 12, "full": "true"},
            )
            response.raise_for_status()
            results = []
            for item in response.json():
                if not re.fullmatch("[0-9a-f]{40}", item.get("sha") or ""):
                    continue
                files = [
                    f["rfilename"]
                    for f in item.get("siblings", [])
                    if re.fullmatch(r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*[.]gguf", f.get("rfilename", ""))
                ]
                results.append(
                    {
                        "repo": item["id"],
                        "revision": item["sha"],
                        "files": files,
                        "license": next(
                            (t[8:] for t in item.get("tags", []) if t.startswith("license:")), None
                        ),
                        "restricted": bool(item.get("gated") or item.get("private")),
                        "updated": item.get("lastModified"),
                        "downloads": item.get("downloads"),
                        "tags": [tag for tag in item.get("tags", []) if tag.startswith("base_model:")],
                    }
                )
            return results
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise AppError("CATALOG_FAILED", "Katalog tidak tersedia. Coba lagi.", 503) from exc


@router.get("/card")
async def model_card(repo: str, revision: str, request: Request) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-][\w.-]*/[A-Za-z0-9_-][\w.-]*", repo) or not re.fullmatch(
        "[0-9a-f]{40}", revision
    ):
        raise AppError("BAD_SOURCE", "Repositori atau revisi tidak valid.", 422)
    url = f"https://huggingface.co/{repo}/raw/{revision}/README.md"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            async with client.stream("GET", url, headers=hub_headers(request)) as response:
                response.raise_for_status()
                data = bytearray()
                async for block in response.aiter_bytes(16384):
                    data.extend(block)
                    if len(data) > 524288:
                        raise AppError("CARD_LIMIT", "Dokumen melebihi 512 KiB.", 413)
        return {"text": data.decode("utf-8-sig", errors="replace")}
    except httpx.HTTPError as exc:
        raise AppError("CARD_MISSING", "Dokumentasi tidak tersedia untuk revisi ini.", 404) from exc


@router.get("/artifact")
async def inspect_artifact(repo: str, revision: str, filename: str, request: Request) -> Artifact:
    if not re.fullmatch(r"[A-Za-z0-9_-][\w.-]*/[A-Za-z0-9_-][\w.-]*", repo) or not re.fullmatch(
        "[0-9a-f]{40}", revision
    ):
        raise AppError("BAD_SOURCE", "Repositori atau revisi tidak valid.", 422)
    if not re.fullmatch(r"[\w-][\w.-]*\.gguf", filename):
        raise AppError("BAD_FILE", "Nama berkas tidak valid.", 422)
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(
                f"https://huggingface.co/api/models/{repo}/revision/{revision}",
                params={"blobs": "true"},
                headers=hub_headers(request),
            )
            response.raise_for_status()
            result = response.json()
            if result["sha"] != revision or result["id"] != repo or ((result.get("gated") or result.get("private")) and not hub_headers(request)):
                raise ValueError
            for file in result["siblings"]:
                if file["rfilename"] == filename:
                    return Artifact(
                        repo=repo,
                        revision=revision,
                        filename=filename,
                        size=file["size"],
                        digest=file["lfs"]["sha256"],
                    )
    except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
        raise AppError("NO_METADATA", "Metadata publik atau SHA-256 tidak tersedia.", 409) from exc
    raise AppError("FILE_MISSING", "Berkas tidak ada di revisi ini.", 404)


@router.get("/downloads")
async def downloads(request: Request) -> list[Job]:
    return list(request.app.state.transfers.jobs.values())


@router.post("/downloads")
async def download(artifact: Artifact, request: Request) -> Job:
    current = await inspect_artifact(artifact.repo, artifact.revision, artifact.filename, request)
    if current != artifact:
        raise AppError("SOURCE_CHANGED", "Tinjau ulang metadata sebelum mengunduh.", 409)
    return request.app.state.transfers.start(artifact, hub_headers(request))


@router.post("/downloads/{key}/pause")
async def pause_download(key: str, request: Request) -> Job:
    return await request.app.state.transfers.pause(key)


@router.post("/downloads/{key}/cancel")
async def cancel_download(key: str, request: Request) -> Job:
    manager = request.app.state.transfers
    job = manager.jobs.get(key)
    if not job or job.status not in {"paused", "failed", "downloading"}:
        raise AppError("INVALID_STATE", "Transfer tidak dapat dibatalkan.", 409)
    if job.status == "downloading":
        await manager.pause(key)
    manager.file(job, ".part").unlink(missing_ok=True)
    job.received = 0
    job.status = "cancelled"
    job.error = ""
    manager.save(job)
    return job


@router.post("/downloads/{key}/install")
async def install_model(key: str, request: Request, session: Session = Depends(get_db)) -> Job:
    settings = SettingsService.get_all(session)
    if settings.ollama_base_url.rstrip("/") not in {
        "http://127.0.0.1:11434",
        "http://localhost:11434",
    }:
        raise AppError("LOCAL_ONLY", "Impor memerlukan Ollama lokal pada port 11434.", 409)
    return await request.app.state.transfers.install(key)


@router.post("/local-file")
async def local_file(filename: str, request: Request) -> Job:
    import hashlib
    import shutil
    import tempfile
    from pathlib import Path

    if not re.fullmatch(r"[\w-][\w.-]{0,190}\.gguf", filename) or re.search(
        r"-\d+-of-\d+\.gguf$", filename
    ):
        raise AppError("INVALID_FILE", "Pilih satu berkas GGUF lengkap.", 422)
    total = request.headers.get("content-length", "")
    if not total.isdecimal() or int(total) < 24:
        raise AppError("INVALID_SIZE", "Ukuran berkas tidak valid.", 422)
    manager = request.app.state.transfers
    manager.root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(manager.root).free < int(total) * 2:
        raise AppError("DISK_FULL", "Ruang tidak cukup.", 409)
    checksum = hashlib.sha256()
    temp = tempfile.NamedTemporaryFile(dir=manager.root, delete=False)
    path = Path(temp.name)
    try:
        with temp:
            async for chunk in request.stream():
                if temp.tell() + len(chunk) > int(total):
                    raise AppError("INVALID_SIZE", "Berkas terlalu besar.", 422)
                temp.write(chunk)
                checksum.update(chunk)
            temp.seek(0)
            if path.stat().st_size != int(total) or temp.read(8) not in (
                b"GGUF\x02\0\0\0",
                b"GGUF\x03\0\0\0",
            ):
                raise AppError("BAD_FORMAT", "Header atau ukuran GGUF tidak valid.", 422)
        digest = checksum.hexdigest()
        if digest in manager.jobs:
            raise AppError("DUPLICATE", "Berkas sudah tercatat di Unduhan.", 409)
        source = Artifact(
            repo="local/file",
            revision=digest[:40],
            filename=filename,
            digest=digest,
            size=int(total),
        )
        job = Job(artifact=source, status="local", received=int(total))
        path.replace(manager.file(job, ".gguf"))
        manager.save(job)
        manager.jobs[digest] = job
        return job
    finally:
        path.unlink(missing_ok=True)


@router.post("/check")
async def check_model(name: str, request: Request, session: Session = Depends(get_db)) -> dict:
    import asyncio
    import time

    settings = SettingsService.get_all(session)
    if settings.ollama_base_url.rstrip("/") not in {
        "http://127.0.0.1:11434",
        "http://localhost:11434",
    }:
        raise AppError("LOCAL_ONLY", "Uji hanya tersedia untuk Ollama lokal.", 409)
    if name.endswith((":cloud", "-cloud")):
        raise AppError("LOCAL_ONLY", "Pilih model lokal.", 409)
    output = {}

    async def run(cancel, publish):
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:11434", trust_env=False, timeout=120
        ) as client:
            tags = await client.get("/api/tags")
            tags.raise_for_status()
            model = next((m for m in tags.json()["models"] if m["name"] == name), None)
            if not model or model.get("remote_model") or model.get("remote_host"):
                return
            version = (await client.get("/api/version")).json()["version"]
            output.update(version=version, digest=model["digest"])
            tests = {
                "chat": ("Return exactly the number 4 and nothing else.", {}),
                "structured": (
                    "Return JSON with integer field answer equal to 4.",
                    {"format": "json"},
                ),
                "tools": (
                    "Call the tool get_number now.",
                    {
                        "tools": [
                            {
                                "type": "function",
                                "function": {
                                    "name": "get_number",
                                    "description": "Returns 4",
                                    "parameters": {"type": "object", "properties": {}},
                                },
                            }
                        ]
                    },
                ),
            }
            for kind, (prompt, extra) in tests.items():
                if cancel.is_set():
                    return
                start = time.perf_counter()
                passed = False
                try:
                    response = await client.post(
                        "/api/chat",
                        json={
                            "model": name,
                            "stream": False,
                            "options": {"temperature": 0, "num_predict": 64},
                            "messages": [{"role": "user", "content": prompt}],
                            **extra,
                        },
                    )
                    response.raise_for_status()
                    message = response.json()["message"]
                    if kind == "chat":
                        passed = message["content"].strip() == "4"
                    elif kind == "structured":
                        import json

                        passed = json.loads(message["content"]) == {"answer": 4}
                    else:
                        passed = any(
                            call["function"]["name"] == "get_number"
                            for call in message.get("tool_calls", [])
                        )
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    passed = False
                output[kind] = {"passed": passed, "ms": round((time.perf_counter() - start) * 1000)}

    scheduler = request.app.state.scheduler
    job = scheduler.enqueue(None, None, name, run)
    try:
        await asyncio.wait_for(asyncio.shield(job.task), 240)
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise AppError("MODEL_UNAVAILABLE", "Periksa koneksi Ollama.", 503) from exc
    except (TimeoutError, asyncio.CancelledError) as exc:
        await scheduler.cancel(job.job_id)
        raise AppError("TEST_TIMEOUT", "Pengujian terhenti.", 408) from exc
    if "tools" not in output:
        raise AppError("MODEL_UNAVAILABLE", "Periksa model dan koneksi Ollama.", 409)
    return output


@router.get("/resident")
@router.post("/resident")
async def resident_models(request: Request, name: str = "", load: bool = False,
                          session: Session = Depends(get_db)) -> list[str]:
    base = SettingsService.get_all(session).ollama_base_url.rstrip("/")
    if base not in {"http://localhost:11434", "http://127.0.0.1:11434"}:
        raise AppError("LOCAL_ONLY", "Gunakan Ollama lokal untuk mengelola memori.", 409)
    try:
        async with httpx.AsyncClient(base_url="http://127.0.0.1:11434", trust_env=False, timeout=90) as client:
            if request.method == "POST":
                tags = await client.get("/api/tags")
                tags.raise_for_status()
                model = next((m for m in tags.json()["models"] if m["name"] == name), None)
                if not model or model.get("remote_host") or model.get("remote_model") or name.endswith((":cloud","-cloud")):
                    raise AppError("LOCAL_ONLY", "Pilih model lokal yang sudah diinstal.", 422)
                response = await client.post("/api/generate", json={
                    "model":name, "stream":False, "keep_alive":"5m" if load else 0
                })
                response.raise_for_status()
            response = await client.get("/api/ps")
            response.raise_for_status()
            return [m["name"] for m in response.json()["models"]]
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise AppError("OLLAMA_FAILED", "Gagal membaca atau mengubah model aktif di Ollama.", 502) from exc

def shared_weights(modelfile: str) -> str | None:
    """Match an exact Ollama weights digest, not the manifest or display name."""
    match = re.search(r'(?im)^FROM[ \t]+[^\r\n]*[\\/]sha256[-:]([0-9a-f]{64})"?[ \t]*\r?$', modelfile)
    return match[1].lower() if match else None


@router.get("/resident-groups")
async def resident_groups(request: Request, session: Session = Depends(get_db)) -> dict:
    import asyncio
    base = SettingsService.get_all(session).ollama_base_url.rstrip("/")
    if base not in {"http://localhost:11434", "http://127.0.0.1:11434"}:
        raise AppError("LOCAL_ONLY", "Manajemen memori hanya untuk Ollama lokal.", 409)
    try:
        async with httpx.AsyncClient(base_url="http://127.0.0.1:11434", trust_env=False, timeout=6) as client:
            ps, tags = await asyncio.gather(client.get("/api/ps"), client.get("/api/tags"))
            ps.raise_for_status()
            tags.raise_for_status()
            active = [m["name"] for m in ps.json()["models"]]
            if not active:
                return {"active": [], "aliases": {}}
            local = [m["name"] for m in tags.json()["models"] if not m.get("remote_host")
                     and not m.get("remote_model") and not m["name"].endswith((":cloud","-cloud"))]
            capacity = asyncio.Semaphore(3)

            async def weights(model):
                async with capacity:
                    try:
                        result = await client.post("/api/show", json={"model": model})
                        result.raise_for_status()
                        return shared_weights(result.json()["modelfile"])
                    except (httpx.HTTPError, KeyError, ValueError, TypeError):
                        return None

            ids = dict(zip(local, await asyncio.gather(*(weights(model) for model in local))))
            aliases = {name: [other for other in local if ids.get(other) and ids[other]==ids.get(name) and other!=name]
                       for name in active}
            return {"active":active,"aliases":aliases}
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise AppError("OLLAMA_FAILED", "Status memori Ollama tidak tersedia.", 502) from exc
