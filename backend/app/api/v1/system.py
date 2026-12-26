import ctypes
import hashlib
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import time
import uuid
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.errors import AppError
from app.core.security import verify_api_token
from app.models.conversation import Conversation
from app.models.message import Message

router = APIRouter(prefix="/system", dependencies=[Depends(verify_api_token)])


@router.get("/device")
def device(request: Request) -> dict:
    root = request.app.state.db.db_path.parent
    info = {"os": platform.platform(), "cpu": platform.processor(), "threads": os.cpu_count(),
            "free_disk": shutil.disk_usage(root).free, "gpus": [], "ram": None, "available": None}
    if os.name == "nt":
        def times():
            idle, kernel, user = (ctypes.c_uint64() for _ in range(3))
            if ctypes.windll.kernel32.GetSystemTimes(
                ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
            ):
                return idle.value, kernel.value + user.value
            return None

        start = times()
        if start:
            time.sleep(0.12)
            end = times()
            if end and end[1] > start[1]:
                busy = 1 - (end[0] - start[0]) / (end[1] - start[1])
                info["cpu_percent"] = min(100, max(0, round(100 * busy)))
        stats = (ctypes.c_uint64 * 8)()
        stats[0] = ctypes.sizeof(stats)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stats)):
            info.update(ram=stats[1], available=stats[2])
        tool = Path(os.environ["SystemRoot"]) / "System32/nvidia-smi.exe"
        if tool.is_file():
            try:
                raw = subprocess.check_output(
                    [str(tool), "--query-gpu=name,memory.total,memory.free,utilization.gpu", "--format=csv,noheader,nounits"],
                    text=True, timeout=3, creationflags=subprocess.CREATE_NO_WINDOW,
                )
                for line in raw.splitlines():
                    name, total, free, load = line.rsplit(",", 3)
                    info["gpus"].append({"name": name, "total": int(total), "free": int(free),
                                         "percent": int(load) if load.strip().isdigit() else None})
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
    return info


@router.post("/search")
def search(query: dict[str, str], session: Session = Depends(get_db)) -> list[dict]:
    term = query.get("term", "").strip()
    if not 2 <= len(term) <= 150:
        return []
    stmt = select(Message, Conversation.title).join(
        Conversation, Message.conversation_id == Conversation.id
    ).where(Conversation.archived.is_(False), Message.status == "completed",
            Message.content.contains(term, autoescape=True))
    if query.get("project"):
        stmt = stmt.where(Conversation.project_id == query["project"])
    results = []
    for message, title in session.execute(stmt.order_by(Message.created_at.desc()).limit(20)):
        pos = max(0, message.content.lower().find(term.lower()) - 24)
        results.append({"conversation": message.conversation_id, "message": message.id,
                        "title": title, "snippet": message.content[pos:pos+100]})
    return results


def backup_dir(db: Path) -> Path:
    return db.parent / (db.name + ".backups")


def snapshot(db: Path) -> str:
    folder = backup_dir(db)
    folder.mkdir(exist_ok=True)
    name = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid.uuid4().hex[:12]
    temporary = folder / (name + ".tmp")
    try:
        with closing(sqlite3.connect(db)) as source, closing(sqlite3.connect(temporary)) as dest:
            source.backup(dest)
            dest.execute("PRAGMA journal_mode=DELETE")
            if dest.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise AppError("BACKUP_INVALID", "Pemeriksaan cadangan gagal.", 409)
        with temporary.open("rb") as data:
            digest = hashlib.file_digest(data, "sha256").hexdigest()
        (folder / (name + ".sha256")).write_text(digest, encoding="ascii")
        temporary.replace(folder / (name + ".sqlite"))
        return name
    finally:
        temporary.unlink(missing_ok=True)


def verified(db: Path, name: str) -> Path:
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}", name):
        raise AppError("BAD_BACKUP", "ID cadangan tidak valid.", 422)
    file = backup_dir(db) / (name + ".sqlite")
    try:
        expected = file.with_suffix(".sha256").read_text(encoding="ascii")
        with file.open("rb") as data:
            if hashlib.file_digest(data, "sha256").hexdigest() == expected:
                return file
    except OSError:
        pass
    raise AppError("BACKUP_INVALID", "Cadangan hilang atau berubah.", 409)


def restore_pending(db: Path) -> None:
    marker = backup_dir(db) / "pending"
    if not marker.exists():
        return
    marker.replace(marker.with_name("restoring"))
    marker = marker.with_name("restoring")
    try:
        file = verified(db, marker.read_text(encoding="ascii"))
        if db.exists():
            snapshot(db)
        with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)) as source:
            if source.execute("PRAGMA integrity_check").fetchone() != ("ok",):
                raise ValueError("Invalid backup")
            with closing(sqlite3.connect(db)) as dest:
                source.backup(dest)
        marker.replace(marker.with_name("restored"))
    except (AppError, ValueError, OSError, sqlite3.Error):
        marker.replace(marker.with_name("failed"))


@router.get("/backups")
def list_backups(request: Request) -> dict:
    folder = backup_dir(request.app.state.db.db_path)
    markers = [folder / key for key in ("pending", "restoring", "restored", "failed")]
    latest = max((p for p in markers if p.exists()), key=lambda p: p.stat().st_mtime_ns, default=None)
    return {"state": latest.name if latest else None,
            "items": [{"id": f.stem, "size": f.stat().st_size} for f in sorted(folder.glob("*.sqlite"), reverse=True)]}


@router.post("/backups")
def make_backup(request: Request) -> dict:
    return {"id": snapshot(request.app.state.db.db_path)}


@router.post("/backups/{name}/restore")
def schedule_restore(name: str, request: Request) -> dict:
    db = request.app.state.db.db_path
    verified(db, name)
    folder = backup_dir(db)
    try:
        with (folder / "pending").open("x", encoding="ascii") as marker:
            marker.write(name)
    except FileExistsError as exc:
        raise AppError("RESTORE_PENDING", "Batalkan pemulihan sebelumnya dahulu.", 409) from exc
    return {"state": "pending"}


@router.delete("/backups/pending")
def cancel_restore(request: Request) -> dict:
    (backup_dir(request.app.state.db.db_path) / "pending").unlink(missing_ok=True)
    return {"state": "cancelled"}

