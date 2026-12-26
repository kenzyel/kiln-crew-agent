import asyncio
import json
import re
import time
import uuid
from typing import Literal
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.errors import AppError
from app.core.security import verify_api_token
from app.database.base import utc_now_iso
from app.models.conversation import Conversation
from app.models.setting import AppSetting

router = APIRouter(prefix="/mcp", dependencies=[Depends(verify_api_token)])


class Server(BaseModel):
    id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=80)
    endpoint: str = Field(max_length=256)
    group_id: str | None = None
    root: str = Field(default="", max_length=512)
    read: bool = True
    write: bool = False
    enabled: bool = True


def endpoint(server: Server) -> str:
    match = re.fullmatch(r"http://(?:localhost|127[.]0[.]0[.]1):([0-9]{1,5})(/[a-zA-Z0-9/_-]*)?", server.endpoint)
    if not match or not 1 <= int(match[1]) <= 65535:
        raise AppError("INVALID_ENDPOINT", "Gunakan HTTP lokal dengan port dan jalur MCP.", 422)
    return f"http://127.0.0.1:{int(match[1])}{match[2] or '/'}"


@router.get("")
def servers(session: Session = Depends(get_db)) -> list[Server]:
    rows = session.scalars(select(AppSetting).where(AppSetting.key.like("mcp:%")))
    items = [Server.model_validate_json(row.value_json) for row in rows]
    for server in items:
        if server.group_id and not session.get(Conversation, server.group_id):
            server.group_id = None
            server.enabled = server.write = False
    return items


@router.post("")
def save(server: Server, session: Session = Depends(get_db)) -> Server:
    endpoint(server)
    server.name = server.name.strip()
    if not server.name:
        raise AppError("NAME", "Nama wajib diisi.", 422)
    if server.group_id:
        group = session.get(Conversation, server.group_id)
        if not group or group.conversation_type != "group":
            raise AppError("GROUP", "Grup tidak tersedia.", 422)
    if server.root:
        path = Path(server.root)
        if not path.is_absolute() or path.drive.startswith(chr(92)) or not path.is_dir():
            raise AppError("ROOT", "Pilih folder lokal yang ada.", 422)
        server.root = str(path.resolve())
    if server.id and not session.get(AppSetting, f"mcp:{server.id}"):
        raise AppError("NOT_FOUND", "Server tidak ditemukan.", 404)
    server.id = server.id or uuid.uuid4()
    session.merge(AppSetting(key=f"mcp:{server.id}", value_json=server.model_dump_json(), updated_at=utc_now_iso()))
    session.commit()
    return server


@router.delete("/{server_id}", status_code=204)
def remove(server_id: uuid.UUID, session: Session = Depends(get_db)):
    row = session.get(AppSetting, f"mcp:{server_id}")
    if not row:
        raise AppError("NOT_FOUND", "Server tidak ditemukan.", 404)
    session.delete(row)
    session.commit()


@router.post("/test")
async def test_connection(server: Server) -> dict:
    url = endpoint(server)
    start = time.monotonic()
    body = {"jsonrpc":"2.0","id":1,"method":"initialize","params":{
        "protocolVersion":"2025-03-26","capabilities":{},
        "clientInfo":{"name":"Kiln","version":"0.1.12"}}}
    try:
        async with asyncio.timeout(8), httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            async with client.stream("POST", url, json=body, headers={"Accept":"application/json, text/event-stream"}) as response:
                response.raise_for_status()
                buf = bytearray()
                async for chunk in response.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) > 131072:
                        raise ValueError()
                    if "text/event-stream" in response.headers.get("content-type",""):
                        lines = [line[5:] for line in buf.splitlines() if line.startswith(b"data:")]
                        if lines and buf.endswith(b"\n"):
                            buf = lines[0]
                            break
                data = json.loads(buf)
                result = data["result"]
                if data["id"] != 1 or data["jsonrpc"] != "2.0" or not result["protocolVersion"]:
                    raise ValueError()
                return {"name": str(result["serverInfo"]["name"])[:80], "ms":round(1000*(time.monotonic()-start))}
    except (TimeoutError, httpx.HTTPError, ValueError, TypeError, KeyError) as exc:
        raise AppError("MCP_UNAVAILABLE", "Server tidak merespons inisialisasi MCP.", 502) from exc

class ToolInput(BaseModel):
    name: Literal["read_text_file", "read_file", "get_file_info", "write_file"]
    path: str = Field(min_length=1, max_length=512)
    content: str | None = Field(None, max_length=32000)


def scoped(session: Session, server_id: uuid.UUID):
    from app.models.project import Project
    row = session.get(AppSetting, f"mcp:{server_id}")
    if not row:
        raise AppError("NOT_FOUND", "Server tidak ditemukan.", 404)
    server = Server.model_validate_json(row.value_json)
    group = session.get(Conversation, server.group_id) if server.group_id else None
    project = session.get(Project, group.project_id) if group and group.project_id else None
    if (not server.enabled or not server.root or not project or not project.read_enabled or group.archived
            or not group.policy.get("read_files", True)
            or Path(project.root_path).resolve() != Path(server.root).resolve()):
        raise AppError("MCP_SCOPE", "Pilih grup aktif dengan akses berkas dan root yang sama dengan proyek.", 403)
    return server, project.id, row.updated_at


async def rpc(server: Server, call: dict | None = None):
    url = endpoint(server)
    headers = {"Accept":"application/json, text/event-stream"}
    async def send(method, params, seq=None):
        body = {"jsonrpc":"2.0","method":method,"params":params}
        if seq is not None:
            body["id"] = seq
        async with client.stream("POST", url, json=body, headers=headers) as response:
            response.raise_for_status()
            if seq is None:
                return
            if seq == 1 and response.headers.get("mcp-session-id"):
                headers["Mcp-Session-Id"] = response.headers["mcp-session-id"]
            sse = "text/event-stream" in response.headers.get("content-type","")
            total = 0
            lines = []
            async for line in response.aiter_lines():
                total += len(line)
                if total > 262144:
                    raise ValueError()
                if not sse:
                    lines.append(line)
                elif line.startswith("data:"):
                    lines.append(line[5:].strip())
                elif not line and lines:
                    msg = json.loads("\n".join(lines))
                    if msg.get("id") == seq:
                        break
                    lines.clear()
            data = json.loads("\n".join(lines))
            if data["id"] != seq or data["jsonrpc"] != "2.0" or data["result"].get("isError"):
                raise ValueError()
            return data["result"]
    try:
        async with asyncio.timeout(20), httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            try:
                init = await send("initialize", {"protocolVersion":"2025-03-26","capabilities":{},
                    "clientInfo":{"name":"Kiln","version":"0.1.12"}}, 1)
                headers["MCP-Protocol-Version"] = init["protocolVersion"]
                await send("notifications/initialized", {})
                tools = (await send("tools/list", {}, 2))["tools"]
                allowed = [t["name"] for t in tools if (server.read and t["name"] in
                           ("read_text_file","read_file","get_file_info")) or (server.write and t["name"]=="write_file")]
                if call is None:
                    return allowed
                if call["name"] not in allowed:
                    raise AppError("MCP_TOOL", "Alat tidak diizinkan atau tidak tersedia.", 403)
                result = await send("tools/call", call, 3)
                from app.core.logging import redact_secrets
                return {"text":redact_secrets("\n".join(t["text"] for t in result["content"] if t["type"]=="text"))[:32000]}
            finally:
                if "Mcp-Session-Id" in headers:
                    try:
                        await client.delete(url, headers=headers, timeout=2)
                    except httpx.HTTPError:
                        pass
    except (TimeoutError, httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise AppError("MCP_RPC", "Server tidak mengembalikan hasil MCP yang valid. Periksa status server.", 502) from exc


@router.get("/{server_id}/tools")
async def list_tools(server_id: uuid.UUID, session: Session = Depends(get_db)):
    server, _, _ = scoped(session, server_id)
    return await rpc(server)


def prepare(session, server_id, tool):
    from app.tools.fs_service import resolve_project_path, read_text_file
    from app.core.logging import redact_secrets
    server, pid, version = scoped(session, server_id)
    writing = tool.name == "write_file"
    if writing and (not server.write or tool.content is None or redact_secrets(tool.content) != tool.content):
        raise AppError("MCP_WRITE", "Periksa izin tulis dan isi berkas. Rahasia tidak diizinkan.", 403)
    if not writing and (not server.read or tool.content is not None):
        raise AppError("MCP_READ", "Akses baca ditolak.", 403)
    _, target, rel = resolve_project_path(server.root, tool.path, for_write=writing)
    sha = read_text_file(server.root, rel).sha256 if Path(target).exists() else None
    if not writing and not sha:
        raise AppError("MCP_FILE", "Berkas tidak ada.", 404)
    args = {"path":target}
    if writing:
        args["content"] = tool.content
    return server, pid, {"id":str(server_id), "version":version, "tool":tool.model_dump(),
                         "sha":sha,"call":{"name":tool.name,"arguments":args}}


@router.post("/{server_id}/propose", status_code=201)
def propose_call(server_id: uuid.UUID, tool: ToolInput, request: Request, session: Session = Depends(get_db)):
    server, pid, data = prepare(session, server_id, tool)
    preview = server.endpoint + "\n" + data["call"]["arguments"]["path"]
    if tool.name == "write_file":
        preview += "\nSeluruh isi berkas akan diganti dengan:\n" + tool.content
    session.commit()
    return request.app.state.tool_engine.propose_external(pid, "mcp_call", data, server.name+" · "+tool.name, preview)


async def execute_approved(db, project_id, data):
    with db.session() as session:
        server, pid, live = prepare(session, uuid.UUID(data["id"]), ToolInput.model_validate(data["tool"]))
        if live != data or pid != project_id:
            raise AppError("STALE_MCP", "Berkas atau konfigurasi berubah. Tinjau ulang.", 409)
    return await rpc(server, live["call"])

