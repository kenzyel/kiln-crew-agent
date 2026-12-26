from fastapi.testclient import TestClient

from app.main import create_app
from app.models.message import Message


def test_backup_restore_and_search(app_config, auth_headers):
    with TestClient(create_app(app_config), headers=auth_headers) as client:
        conv = client.post("/api/v1/conversations", json={"title": "Before"}).json()
        with client.app.state.db.session() as db:
            db.add(Message(conversation_id=conv["id"], content="alpha 50%", sender_type="user",
                           status="completed", message_type="text"))
            db.commit()
        path = "/api/v1/system"
        assert client.get(path + "/device").json()["free_disk"] > 0
        hits = client.post(path + "/search", json={"term": "50%"}).json()
        assert hits[0]["conversation"] == conv["id"]
        assert client.post(path + "/search", json={"term": "alpha", "project": "other"}).json() == []
        backup = client.post(path + "/backups").json()["id"]
        client.patch("/api/v1/conversations/" + conv["id"], json={"title": "After"})
        restore = path + "/backups/" + backup + "/restore"
        assert client.post(restore).status_code == 200
        assert client.post(restore).status_code == 409
        client.delete(path + "/backups/pending")
        assert client.post(restore).status_code == 200

    with TestClient(create_app(app_config), headers=auth_headers) as client:
        assert client.get("/api/v1/conversations").json()[0]["title"] == "Before"
        backups = client.get(path + "/backups").json()
        assert len(backups["items"]) == 2
        assert backups["state"] == "restored"
        file = app_config.db_path.parent / (app_config.db_path.name + ".backups") / (backup + ".sqlite")
        file.write_bytes(b"damaged")
        assert client.post(restore).status_code == 409


def test_system_routes_require_auth(client):
    for url in ("device", "backups"):
        assert client.get("/api/v1/system/" + url).status_code == 401
    assert client.post("/api/v1/system/search", json={"term": "secret"}).status_code == 401



def test_without_gpu_or_ollama(client, auth_headers, monkeypatch, tmp_path):
    async def offline(*args):
        raise ConnectionRefusedError("unavailable")

    monkeypatch.setenv("SystemRoot", str(tmp_path))
    monkeypatch.setattr(client.app.state.provider, "list_models", offline)
    info = client.get("/api/v1/system/device", headers=auth_headers).json()
    assert info["gpus"] == [] and info["threads"]
    models = client.get("/api/v1/models", headers=auth_headers).json()
    assert not models["connected"] and models["models"] == []
    assert client.get("/api/v1/health").json()["status"] == "ok"


def test_tamper_after_scheduling_preserves_active_db(app_config, auth_headers):
    url = "/api/v1/system/backups"
    with TestClient(create_app(app_config), headers=auth_headers) as client:
        key = client.post(url).json()["id"]
        client.post("/api/v1/conversations", json={"title": "Keep me"})
        assert client.post(f"{url}/{key}/restore").status_code == 200
    folder = app_config.db_path.parent / (app_config.db_path.name + ".backups")
    (folder / (key + ".sqlite")).write_bytes(b"damaged")
    with TestClient(create_app(app_config), headers=auth_headers) as client:
        assert client.get(url).json()["state"] == "failed"
        assert client.get("/api/v1/conversations").json()[0]["title"] == "Keep me"
