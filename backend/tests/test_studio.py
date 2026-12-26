def test_studio_contract(client, auth_headers):
    def page(i, **params):
        response = client.get(f"/api/v1/studio/{i}", headers=auth_headers, params=params)
        assert response.status_code == 200, response.text
        return response.json()
    manager = next(a["id"] for a in page(12)["agents"] if a["name"]=="manager")
    group = client.post("/api/v1/conversations", headers=auth_headers, json={
        "title":"Studio", "initials":"ST", "description":"Local only", "member_ids":[manager]
    }).json()
    home = page(0, group=group["id"])
    assert home["selected"] == group["id"]
    assert home["threads"][0]["initials"] == "ST"
    assert home["threads"][0]["description"] == "Local only"
    assert not home["messages"]
    for i in range(65):
        assert page(i)["page"] == i
    assert client.get("/api/v1/studio/65",headers=auth_headers).status_code == 422

def test_group_isolation_and_project_guards(client, auth_headers, tmp_path):
    def post(path, data):
        response = client.post("/api/v1/"+path, headers=auth_headers, json=data)
        assert response.is_success, response.text
        return response.json()

    p = post("studio/folders", {"root_path":str(tmp_path), "name":"Team", "read_enabled":False})
    assert not p["read_enabled"]
    blocked = client.get(f"/api/v1/projects/{p['id']}/git/status", headers=auth_headers)
    assert blocked.status_code == 403
    agent = next(a["id"] for a in client.get("/api/v1/studio/1", headers=auth_headers).json()["agents"] if a["name"]=="manager")
    groups = [post("conversations", {"title":name,"member_ids":[agent],"project_id":p["id"]}) for name in ("A","B")]
    path = "/api/v1/conversations/"+groups[0]["id"]
    def policy(**values):
        return client.patch(path, headers=auth_headers, json={"policy": values})
    assert policy(models={"unknown":"qwen"}).status_code == 422
    assert policy(timeout=0).status_code == 422
    assert policy(mode="local",models={agent:"test:local"},read_files=False).is_success
    rows = client.get("/api/v1/studio/45",headers=auth_headers).json()["threads"]
    actual = {g["id"]:g["policy"]["models"] for g in rows}
    assert actual[groups[0]["id"]] == {agent:"test:local"}
    assert not actual[groups[1]["id"]]


def test_push_requires_fresh_approval(client, auth_headers, tmp_path):
    import subprocess
    origin = tmp_path/"origin.git"
    work = tmp_path/"source"
    work.mkdir()

    def git(*args):
        return subprocess.run(["git",*args],cwd=work,capture_output=True,check=True,text=True).stdout.strip()

    git("init","--bare",str(origin))
    git("init","-b","main")
    git("remote","add","origin",str(origin))
    def commit():
        git("-c","user.name=Kiln QA","-c","user.email=qa@example.invalid","commit","--allow-empty","-m","local")
    commit()
    p = client.post("/api/v1/projects", headers=auth_headers,json={"name":"qa","root_path":str(work)}).json()
    route = "/api/v1/projects/"+p["id"]+"/git/push/propose"
    assert client.post(route,headers=auth_headers,params={"destination":"origin/../main"}).status_code==422
    def propose():
        res=client.post(route,headers=auth_headers,params={"destination":"origin/main"})
        assert res.status_code==201,res.text
        return "/api/v1/approvals/"+res.json()["approval"]["id"]+"/approve"
    def approve(route):
        return client.post(route,headers=auth_headers,json={})
    stale=propose()
    commit()
    assert approve(stale).status_code==409
    valid=propose()
    assert not git("ls-remote","origin","refs/heads/main")
    res=approve(valid)
    assert res.is_success,res.text
    assert git("ls-remote","origin","refs/heads/main").split()[0]==git("rev-parse","HEAD")
    assert approve(valid).status_code==409

def test_upgrade_from_018_preserves_records(tmp_path):
    import sqlite3
    from contextlib import closing
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    base = Path(__file__).resolve().parents[1]
    db = tmp_path / "upgrade.db"
    cfg = Config(str(base / "alembic.ini"))
    cfg.set_main_option("script_location", str(base / "migrations"))
    cfg.set_main_option("sqlalchemy.url", "sqlite:///" + db.as_posix())
    command.upgrade(cfg, "0009_studio_identity")
    with closing(sqlite3.connect(db)) as conn:
        conn.execute("""insert into conversations
            (id,title,initials,group_memory,context_limit,pinned,created_at,updated_at)
            values ('c','Private team','PT','retained',4096,1,'2026-01-01','2026-01-01')""")
        conn.commit()
    for revision in ["head", "0009_studio_identity", "head"]:
        if revision == "head":
            command.upgrade(cfg, revision)
        else:
            command.downgrade(cfg, revision)
        with closing(sqlite3.connect(db)) as conn:
            assert conn.execute("PRAGMA integrity_check").fetchone()==("ok",)
            assert not conn.execute("PRAGMA foreign_key_check").fetchall()
            assert conn.execute("select title,initials,group_memory,context_limit,pinned from conversations where id='c'").fetchone()==("Private team","PT","retained",4096,1)
            if revision == "head":
                assert conn.execute("select policy from conversations where id='c'").fetchone()==("{}",)

def test_group_deletion_revokes_mcp(client, auth_headers, tmp_path):
    def post(path, values):
        res = client.post("/api/v1/"+path,headers=auth_headers,json=values)
        assert res.is_success, res.text
        return res.json()
    agents = client.get("/api/v1/studio/12", headers=auth_headers).json()["agents"]
    manager = next(a for a in agents if a["name"]=="manager")
    g=post("conversations",{"title":"group","member_ids":[manager["id"]]})
    config=post("mcp",{"name":"local","endpoint":"http://localhost:8000/mcp",
                       "group_id":g["id"],"root":str(tmp_path),"write":True})
    result=client.delete("/api/v1/conversations/"+g["id"], headers=auth_headers,
                         params={"expected_updated_at":g["updated_at"]})
    assert result.status_code==204
    item=client.get("/api/v1/mcp",headers=auth_headers).json()[0]
    assert item["id"]==config["id"] and not item["write"] and not item["enabled"] and item["group_id"] is None
    assert post("mcp",{**item,"enabled":True})["enabled"]
    assert client.get("/api/v1/mcp/"+item["id"]+"/tools",headers=auth_headers).status_code==403

def test_studio_weight_identity():
    from app.api.v1.models import shared_weights

    digest = "abc12345"*8
    assert shared_weights('FROM C:\\models\\blobs\\sha256-'+digest+'\r\nTEMPLATE x') == digest
    assert shared_weights('FROM "/models/sha256-'+digest+'"') == digest
    assert shared_weights('FROM qwen2.5:0.5b') is None
    assert shared_weights('FROM /models/sha256-'+digest[:24]) is None
    assert shared_weights('TEMPLATE /models/sha256-'+digest) is None
