"""Check actual extracted Windows runtimes across a private upgrade and restart."""
import json
import os
import secrets
import sqlite3
import socket
import subprocess
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.request import Request, urlopen

target = Path(__file__).resolve().parents[1] / "src-tauri/target"
seven = target / "tools-019/full/7z.exe"
bundles = target / "release/bundle/nsis"


@contextmanager
def runtime(version, folder, profile):
    exe = folder / "kiln-runtime/python.exe"
    if not exe.exists():
        installer=bundles/f"Kiln Crew Agent_{version}_x64-setup.exe"
        subprocess.run([seven,"x","-y",installer,"kiln-runtime/*","-o"+str(folder)],
                       check=True,stdout=subprocess.DEVNULL)
    assert exe.exists()
    token=secrets.token_hex(32)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    process=subprocess.Popen([exe,"-m","uvicorn","app.main:app","--port",str(port)],
        cwd=exe.parent,env={**os.environ,"KILN_DATA_DIR":str(profile),"KILN_API_TOKEN":token,
                            "PYTHONDONTWRITEBYTECODE":"1"},
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)

    def api(path, method="GET", data=None):
        payload=None if data is None else json.dumps(data).encode()
        req=Request(f"http://127.0.0.1:{port}/api/v1/"+path,method=method,data=payload,
                    headers={"x-kiln-token":token,"content-type":"application/json"})
        with urlopen(req,timeout=20) as reply:
            return json.load(reply)
    try:
        for _ in range(90):
            assert process.poll() is None
            try:
                api("health")
                break
            except OSError:
                time.sleep(.5)
        else:
            raise TimeoutError(version)
        yield api
    finally:
        process.terminate()
        process.wait(timeout=12)


with tempfile.TemporaryDirectory() as tmp:
    base=Path(tmp)
    data=base/"profile"
    new=base/"new"
    with socket.socket() as unavailable:
        unavailable.bind(("127.0.0.1",0))
        backend_url="http://127.0.0.1:"+str(unavailable.getsockname()[1])
        with runtime("0.1.9",base/"old",data) as api:
            c=api("conversations","POST",{"title":"Upgrade QA"})
            api("conversations/"+c["id"],"PATCH",{"pinned":True,"expected_updated_at":c["updated_at"]})
            api("settings","PATCH",{"ollama_base_url":backend_url})
            print("PASS previous installer created profile",flush=True)
        with runtime("0.1.10",new,data) as api:
            current=api("studio/0")["threads"][0]
            assert current["pinned"] and current["id"]==c["id"]
            assert current["policy"]["history_days"]==0 and current["policy"]["context_source"]=="recent"
            print("PASS settings, pin, new memory defaults after upgrade",flush=True)
            offline=api("models")
            assert not offline["connected"] and offline["models"]==[] and offline["base_url"]==backend_url
            assert api("studio/11")["page"]==11
            print("PASS offline endpoint and setup with unreachable Ollama",flush=True)
            snap=api("system/backups","POST")["id"]
            api("conversations","POST",{"title":"After backup"})
            assert len(api("conversations"))==2
            assert api(f"system/backups/{snap}/restore","POST")["state"]=="pending"
        with runtime("0.1.10",new,data) as api:
            assert api("system/backups")["state"]=="restored"
            rows=api("conversations")
            assert len(rows)==1 and rows[0]["id"]==c["id"] and rows[0]["pinned"]
            assert api("settings")["ollama_base_url"]==backend_url
        with closing(sqlite3.connect(data/"kiln.db")) as db:
            assert db.execute("PRAGMA integrity_check").fetchall()==[("ok",)]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
        print("PASS restore on restart and SQLite integrity",flush=True)

