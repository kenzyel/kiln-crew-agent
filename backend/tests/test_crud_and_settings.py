from fastapi.testclient import TestClient

from app.core.config import AppConfig
from app.main import create_app


def test_workspace_and_project_crud_and_filter(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    ws_res = client.get("/api/v1/workspaces", headers=auth_headers)
    assert ws_res.status_code == 200
    workspaces = ws_res.json()
    assert len(workspaces) == 1
    default_ws_id = workspaces[0]["id"]
    assert workspaces[0]["name"] == "Default Workspace"

    ws2_res = client.post(
        "/api/v1/workspaces",
        headers=auth_headers,
        json={"name": "Secondary"},
    )
    assert ws2_res.status_code == 201
    ws2_id = ws2_res.json()["id"]

    p1 = client.post(
        "/api/v1/projects",
        headers=auth_headers,
        json={
            "workspace_id": default_ws_id,
            "name": "Kiln Core",
            "root_path": "C:/dev/kiln-core",
            "description": "Main repo",
        },
    )
    assert p1.status_code == 201
    p1_id = p1.json()["id"]

    p2 = client.post(
        "/api/v1/projects",
        headers=auth_headers,
        json={
            "workspace_id": ws2_id,
            "name": "Other Project",
            "root_path": "C:/dev/other",
        },
    )
    assert p2.status_code == 201

    filtered = client.get(
        f"/api/v1/projects?workspace_id={default_ws_id}",
        headers=auth_headers,
    )
    assert filtered.status_code == 200
    assert [p["id"] for p in filtered.json()] == [p1_id]

    patched = client.patch(
        f"/api/v1/projects/{p1_id}",
        headers=auth_headers,
        json={"name": "Kiln Core Renamed", "description": "Updated"},
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "Kiln Core Renamed"
    assert patched.json()["description"] == "Updated"

    deleted = client.delete(f"/api/v1/projects/{p1_id}", headers=auth_headers)
    assert deleted.status_code == 204

    not_found = client.patch(
        f"/api/v1/projects/{p1_id}",
        headers=auth_headers,
        json={"name": "Ghost"},
    )
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == "NOT_FOUND"


def test_conversation_and_messages_persistence_across_app_restart(
    app_config: AppConfig, auth_headers: dict[str, str]
) -> None:
    app1 = create_app(app_config)
    with TestClient(app1) as c1:
        ws_id = c1.get("/api/v1/workspaces", headers=auth_headers).json()[0]["id"]
        proj = c1.post(
            "/api/v1/projects",
            headers=auth_headers,
            json={"workspace_id": ws_id, "name": "App", "root_path": "C:/dev/app"},
        ).json()
        conv = c1.post(
            "/api/v1/conversations",
            headers=auth_headers,
            json={"project_id": proj["id"], "title": "Architecture Chat"},
        )
        assert conv.status_code == 201
        conv_id = conv.json()["id"]

        renamed = c1.patch(
            f"/api/v1/conversations/{conv_id}",
            headers=auth_headers,
            json={"title": "Architecture Chat v2"},
        )
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "Architecture Chat v2"

    app2 = create_app(app_config)
    with TestClient(app2) as c2:
        convs = c2.get(
            f"/api/v1/conversations?project_id={proj['id']}",
            headers=auth_headers,
        )
        assert convs.status_code == 200
        assert len(convs.json()) == 1
        assert convs.json()[0]["title"] == "Architecture Chat v2"

        msgs = c2.get(f"/api/v1/conversations/{conv_id}/messages", headers=auth_headers)
        assert msgs.status_code == 200
        assert msgs.json() == []

        del_res = c2.delete(f"/api/v1/conversations/{conv_id}", headers=auth_headers)
        assert del_res.status_code == 204


def test_settings_rejects_invalid_and_remote_ollama_url(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    initial = client.get("/api/v1/settings", headers=auth_headers)
    assert initial.status_code == 200
    body = initial.json()
    assert body["ollama_base_url"] == "http://127.0.0.1:11434"
    assert body["allow_remote_ollama"] is False
    assert body["max_local_concurrency"] == 1

    bad_scheme = client.patch(
        "/api/v1/settings",
        headers=auth_headers,
        json={"ollama_base_url": "file:///etc/passwd"},
    )
    assert bad_scheme.status_code == 422
    assert bad_scheme.json()["error"]["code"] == "VALIDATION_ERROR"

    remote_blocked = client.patch(
        "/api/v1/settings",
        headers=auth_headers,
        json={"ollama_base_url": "http://192.168.1.50:11434"},
    )
    assert remote_blocked.status_code == 422
    assert remote_blocked.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_conc = client.patch(
        "/api/v1/settings",
        headers=auth_headers,
        json={"max_local_concurrency": 0},
    )
    assert bad_conc.status_code == 422

    remote_allowed = client.patch(
        "/api/v1/settings",
        headers=auth_headers,
        json={
            "allow_remote_ollama": True,
            "ollama_base_url": "http://192.168.1.50:11434/",
            "default_model": "qwen3.5:2b",
        },
    )
    assert remote_allowed.status_code == 200
    updated = remote_allowed.json()
    assert updated["allow_remote_ollama"] is True
    assert updated["ollama_base_url"] == "http://192.168.1.50:11434"
    assert updated["default_model"] == "qwen3.5:2b"


def test_archive_and_edit_group(client, auth_headers):
    agents = client.get("/api/v1/agents", headers=auth_headers).json()
    manager = next(a["id"] for a in agents if a["name"] == "manager")
    other = next(a["id"] for a in agents if a["enabled"] and a["id"] != manager)
    group = client.post("/api/v1/conversations", headers=auth_headers, json={
        "title": "Group", "member_ids": [manager, other], "default_agent_id": other,
    }).json()
    path = "/api/v1/conversations/" + group["id"]
    edited = client.patch(path, headers=auth_headers, json={
        "group_memory": " hello ", "step_limit": 7, "title": "Renamed", "member_ids": [manager], "pinned": True,
    }).json()
    assert edited["group_memory"] == "hello" and edited["step_limit"] == 7
    for change in ({"step_limit": 0}, {"step_limit": 49}, {"group_memory": "x"*2001}):
        assert client.patch(path, headers=auth_headers, json=change).status_code == 422
    assert client.patch(path, headers=auth_headers, json={"group_memory": ""}).json()["group_memory"] == ""
    assert edited["default_agent_id"] == manager and edited["pinned"]
    assert client.patch(path, headers=auth_headers, json={
        "expected_updated_at": group["updated_at"], "title": "stale"
    }).status_code == 409
    assert client.patch(path, headers=auth_headers, json={"archived": True}).json()["archived"]
    for endpoint in ("/chat/stream", "/orchestrate"):
        assert client.post(path + endpoint, headers=auth_headers, json={
            "content": "@all test", "agent_id": manager
        }).status_code == 409
    assert client.get(path + "/messages", headers=auth_headers).json() == []
    restored = client.patch(path, headers=auth_headers, json={"archived": False}).json()
    assert restored["title"] == "Renamed" and not restored["archived"]
    assert client.delete(path, headers=auth_headers).status_code == 409
    assert client.delete(path, headers=auth_headers, params={
        "expected_updated_at": group["updated_at"]
    }).status_code == 409
    assert client.delete(path, headers=auth_headers, params={
        "expected_updated_at": restored["updated_at"]
    }).status_code == 204
    assert client.get(path + "/messages", headers=auth_headers).status_code == 404
    assert not any(c["id"] == group["id"] for c in client.get(
        "/api/v1/conversations", headers=auth_headers
    ).json())


def test_busy_group_and_retained_spend(client, auth_headers):
    from app.models.message import Message
    from app.models.usage import ModelUsage

    group = client.post("/api/v1/conversations", headers=auth_headers, json={
        "title":"Disposable","member_ids":["builtin-manager"]
    }).json()
    path = "/api/v1/conversations/" + group["id"]
    params = {"expected_updated_at": group["updated_at"]}
    with client.app.state.db.session() as db:
        message = Message(conversation_id=group["id"],sender_type="assistant",status="streaming")
        db.add(message)
        db.flush()
        msg_id=message.id
        usage=ModelUsage(conversation_id=group["id"],message_id=msg_id,
                         provider="cloud",model_name="test",cost_amount=1.25,cost_currency="USD")
        db.add(usage)
        db.flush()
        usage_id=usage.id
        db.commit()
    assert client.delete(path, headers=auth_headers, params=params).status_code==409
    assert client.patch(path,headers=auth_headers,json={"archived":True}).status_code==409
    with client.app.state.db.session() as db:
        db.get(Message,msg_id).status="completed"
        db.commit()
    assert client.delete(path, headers=auth_headers, params=params).status_code==204
    with client.app.state.db.session() as db:
        assert db.get(Message,msg_id) is None
        record=db.get(ModelUsage,usage_id)
        assert record.cost_amount==1.25 and record.message_id is None and record.conversation_id is None
