import asyncio
import hashlib
import re
import shutil
import time
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from app.core.errors import AppError


class Artifact(BaseModel):
    repo: str = Field(pattern=r"^[\w-][\w.-]*/[\w-][\w.-]*$", max_length=200)
    revision: str = Field(pattern="^[a-f0-9]{40}$")
    filename: str = Field(pattern=r"^[\w-][\w.-]*\.gguf$", max_length=200)
    size: int = Field(gt=4)
    digest: str = Field(pattern="^[a-f0-9]{64}$")


class Job(BaseModel):
    artifact: Artifact
    status: str = "paused"
    received: int = 0
    bytes_per_second: int = 0
    error: str = ""


class Transfers:
    def __init__(self, root: Path):
        self.root = root
        self.jobs: dict[str, Job] = {}
        self.tasks: dict[str, asyncio.Task] = {}
        for path in root.glob("*.json"):
            try:
                job = Job.model_validate_json(path.read_bytes())
            except (ValueError, OSError):
                continue
            if job.artifact.digest != path.stem:
                continue
            if job.status == "importing":
                job.status = "local" if job.artifact.repo == "local/file" else "verified"
            if job.status in {"downloading", "verifying"}:
                job.status = "paused"
            if job.status == "paused" and self.file(job, ".gguf").exists():
                job.status = "verified"
            if job.status == "verified" and not self.file(job, ".gguf").exists():
                job.status = "paused"
            self.jobs[path.stem] = job

    def file(self, job: Job, suffix: str) -> Path:
        return self.root / (job.artifact.digest + suffix)

    def save(self, job: Job) -> None:
        temp = self.file(job, ".tmp")
        temp.write_text(job.model_dump_json(), encoding="utf8")
        temp.replace(self.file(job, ".json"))

    def start(self, artifact: Artifact, authorization: dict[str, str] | None = None) -> Job:
        key = artifact.digest
        if re.search(r"-\d+-of-\d+\.gguf$", artifact.filename):
            raise AppError("SPLIT_FILE", "Berkas terpecah memerlukan semua bagian.", 422)
        job = self.jobs.get(key)
        if job and job.artifact != artifact:
            raise AppError("SOURCE_CHANGED", "Sumber berbeda dari transfer tersimpan.", 409)
        if job and (key in self.tasks or job.status in {"verified", "installed"}):
            return job
        if self.tasks:
            raise AppError("BUSY", "Tunggu transfer aktif selesai.", 409)
        self.root.mkdir(parents=True, exist_ok=True)
        job = job or Job(artifact=artifact)
        partial = self.file(job, ".part")
        job.received = partial.stat().st_size if partial.exists() else 0
        if shutil.disk_usage(self.root).free < artifact.size * 2 - job.received:
            raise AppError("DISK_FULL", "Ruang tidak cukup untuk berkas dan salinan runtime.", 409)
        job.bytes_per_second = 0
        job.status = "downloading"
        job.error = ""
        self.save(job)
        self.jobs[key] = job
        self.tasks[key] = asyncio.create_task(self.run(job, authorization))
        return job

    async def pause(self, key: str) -> Job:
        job = self.jobs.get(key)
        if not job or job.status != "downloading":
            raise AppError("INVALID_STATE", "Transfer tidak dapat dijeda.", 409)
        task = self.tasks[key]
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        if self.tasks.get(key) not in (None, task):
            raise AppError("STALE", "Transfer sudah dimulai ulang.", 409)
        self.tasks.pop(key, None)
        job.status = "paused"
        self.save(job)
        return job

    async def close(self) -> None:
        pending = list(self.tasks.values())
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)

    async def run(self, job: Job, authorization: dict[str, str] | None) -> None:
        artifact = job.artifact
        partial = self.file(job, ".part")
        try:
            if job.received < artifact.size:
                url = f"https://huggingface.co/{artifact.repo}/resolve/{artifact.revision}/{artifact.filename}"
                headers = {"Accept-Encoding": "identity", **(authorization or {})}
                if job.received:
                    headers["Range"] = f"bytes={job.received}-"
                async with httpx.AsyncClient(timeout=45, follow_redirects=True) as client:
                    async with client.stream("GET", url, headers=headers) as response:
                        response.raise_for_status()
                        expected = f"bytes {job.received}-{artifact.size - 1}/{artifact.size}"
                        if job.received and response.headers.get("Content-Range") != expected:
                            job.error = "Rentang tidak cocok. Batalkan lalu mulai ulang."
                            raise ValueError
                        initial = job.received
                        started = time.monotonic()
                        with partial.open("ab") as output:
                            async for chunk in response.aiter_bytes(256 * 1024):
                                if job.received + len(chunk) > artifact.size:
                                    raise ValueError
                                await asyncio.to_thread(output.write, chunk)
                                job.received += len(chunk)
                                elapsed = time.monotonic() - started
                                if elapsed >= 0.5:
                                    job.bytes_per_second = int((job.received - initial) / elapsed)
            job.status = "verifying"
            with partial.open("rb") as source:
                magic = source.read(4)
                source.seek(0)
                digest = await asyncio.to_thread(hashlib.file_digest, source, "sha256")
            if (
                magic != b"GGUF"
                or job.received != artifact.size
                or digest.hexdigest() != artifact.digest
            ):
                partial.replace(self.file(job, ".quarantine"))
                job.error = "Ukuran, format atau SHA-256 salah. Berkas dikarantina."
                raise ValueError
            partial.replace(self.file(job, ".gguf"))
            job.status = "verified"
        except asyncio.CancelledError:
            job.status = "paused"
        except (httpx.HTTPError, OSError, ValueError):
            job.status = "failed"
            job.error = job.error or "Transfer gagal. Periksa koneksi dan ruang disk."
        finally:
            self.tasks.pop(artifact.digest, None)
            self.save(job)

    async def install(self, key: str) -> Job:
        job = self.jobs.get(key)
        if not job or job.status not in {"verified", "local"} or self.tasks:
            raise AppError("INVALID_STATE", "Pilih berkas terverifikasi dan tunggu transfer.", 409)
        job.status = "importing"
        job.error = ""
        self.save(job)
        self.tasks[key] = asyncio.create_task(self.import_model(job))
        return job

    async def import_model(self, job: Job) -> None:
        artifact = job.artifact
        name = f"kiln-{artifact.digest[:24]}:latest"
        path = self.file(job, ".gguf")

        async def chunks():
            with path.open("rb") as source:
                while chunk := await asyncio.to_thread(source.read, 1024 * 1024):
                    yield chunk

        try:
            with path.open("rb") as source:
                checksum = await asyncio.to_thread(hashlib.file_digest, source, "sha256")
            if checksum.hexdigest() != artifact.digest:
                path.replace(self.file(job, ".quarantine"))
                job.status = "failed"
                job.error = "Berkas berubah setelah verifikasi."
                return
            async with httpx.AsyncClient(
                base_url="http://127.0.0.1:11434", timeout=300, trust_env=False
            ) as client:
                digest = "sha256:" + artifact.digest
                tags = await client.get("/api/tags")
                tags.raise_for_status()
                if any(item["name"] == name for item in tags.json()["models"]):
                    job.error = "Nama model sudah digunakan di Ollama."
                    job.status = "local" if artifact.repo == "local/file" else "verified"
                    return
                response = await client.head("/api/blobs/" + digest)
                if response.status_code == 404:
                    response = await client.post(
                        "/api/blobs/" + digest,
                        content=chunks(),
                        headers={"Content-Length": str(artifact.size)},
                    )
                response.raise_for_status()
                response = await client.post(
                    "/api/create",
                    json={
                        "model": name,
                        "files": {"model.gguf": digest},
                        "stream": False,
                    },
                )
                response.raise_for_status()
                if response.json().get("status") != "success":
                    raise ValueError
                response = await client.get("/api/tags")
                response.raise_for_status()
                if not any(item["name"] == name for item in response.json()["models"]):
                    raise ValueError
                job.status = "installed"
        except (httpx.HTTPError, OSError, KeyError, ValueError, TypeError):
            job.status = "local" if artifact.repo == "local/file" else "verified"
            job.error = "Impor gagal. Periksa Ollama lokal dan dukungan arsitektur model."
        finally:
            self.tasks.pop(artifact.digest, None)
            self.save(job)
