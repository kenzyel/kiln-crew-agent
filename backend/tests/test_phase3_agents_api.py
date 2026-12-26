from fastapi.testclient import TestClient


def test_list_and_filter_30_builtin_agents(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    res = client.get("/api/v1/agents", headers=auth_headers)
    assert res.status_code == 200
    all_agents = res.json()
    assert len(all_agents) == 30

    sec = client.get("/api/v1/agents?category=security", headers=auth_headers).json()
    assert len(sec) == 4

    dev = client.get("/api/v1/agents?category=development", headers=auth_headers).json()
    assert len(dev) == 7

    searched = client.get("/api/v1/agents?search=Reviewer", headers=auth_headers).json()
    assert any(a["id"] == "builtin-code-reviewer" for a in searched)


def test_custom_agent_crud_and_duplicate_slug_dedup(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    created = client.post(
        "/api/v1/agents",
        headers=auth_headers,
        json={
            "name": "sql-tuner",
            "display_name": "SQL Tuner",
            "category": "custom",
            "role": "Query Optimizer",
            "description": "Optimizes SQLite queries",
            "avatar_key": "SQ",
            "system_prompt": "Analyze SQLite EXPLAIN QUERY PLAN outputs.",
            "model_preferences": [
                {"priority": 1, "provider": "ollama", "model_name": "qwen3.5:2b"}
            ],
        },
    )
    assert created.status_code == 201
    agent = created.json()
    assert agent["is_builtin"] is False
    assert agent["prompt_version"] == 1
    agent_id = agent["id"]

    # Duplicate slug rejected
    dup_name = client.post(
        "/api/v1/agents",
        headers=auth_headers,
        json={
            "name": "sql-tuner",
            "display_name": "SQL Tuner 2",
            "category": "custom",
            "role": "Optimizer",
            "system_prompt": "Prompt",
        },
    )
    assert dup_name.status_code == 409

    # Edit prompt increments prompt_version
    patched = client.patch(
        f"/api/v1/agents/{agent_id}",
        headers=auth_headers,
        json={"system_prompt": "Analyze SQLite EXPLAIN QUERY PLAN v2."},
    )
    assert patched.status_code == 200
    assert patched.json()["prompt_version"] == 2

    # Duplicate twice creates unique slugs
    d1 = client.post(f"/api/v1/agents/{agent_id}/duplicate", headers=auth_headers)
    assert d1.status_code == 201
    assert d1.json()["name"] == "sql-tuner-copy"
    assert d1.json()["is_builtin"] is False

    d2 = client.post(f"/api/v1/agents/{agent_id}/duplicate", headers=auth_headers)
    assert d2.status_code == 201
    assert d2.json()["name"] == "sql-tuner-copy-2"

    # Delete custom agent succeeds
    deleted = client.delete(f"/api/v1/agents/{agent_id}", headers=auth_headers)
    assert deleted.status_code == 204


def test_builtin_agent_edit_reset_and_delete_protection(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    orig = client.get("/api/v1/agents/builtin-manager", headers=auth_headers).json()
    orig_prompt = orig["system_prompt"]

    edited = client.patch(
        "/api/v1/agents/builtin-manager",
        headers=auth_headers,
        json={
            "system_prompt": "Temporary custom manager prompt",
            "enabled": False,
        },
    )
    assert edited.status_code == 200
    assert edited.json()["enabled"] is False
    assert edited.json()["prompt_version"] == 2

    # Built-in cannot be deleted
    del_res = client.delete("/api/v1/agents/builtin-manager", headers=auth_headers)
    assert del_res.status_code == 403
    assert del_res.json()["error"]["code"] == "PERMISSION_DENIED"

    # Reset restores original definition
    reset_res = client.post("/api/v1/agents/builtin-manager/reset", headers=auth_headers)
    assert reset_res.status_code == 200
    restored = reset_res.json()
    assert restored["system_prompt"] == orig_prompt
    assert restored["enabled"] is True

    # Reset on custom agent fails with 400
    custom = client.post(
        "/api/v1/agents",
        headers=auth_headers,
        json={
            "name": "custom-reset-test",
            "display_name": "Custom Reset",
            "category": "custom",
            "role": "Helper",
            "system_prompt": "Test",
        },
    ).json()
    bad_reset = client.post(f"/api/v1/agents/{custom['id']}/reset", headers=auth_headers)
    assert bad_reset.status_code == 400


def test_permission_ceiling_rejects_privileged_or_secret_keys(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    bad_scope = client.post(
        "/api/v1/agents",
        headers=auth_headers,
        json={
            "name": "unsafe-scope",
            "display_name": "Unsafe",
            "category": "custom",
            "role": "Test",
            "system_prompt": "Test",
            "config": {"workspace_permissions": {"scope": "unrestricted"}},
        },
    )
    assert bad_scope.status_code == 422
    assert bad_scope.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_extra = client.post(
        "/api/v1/agents",
        headers=auth_headers,
        json={
            "name": "unsafe-admin",
            "display_name": "Unsafe Admin",
            "category": "custom",
            "role": "Test",
            "system_prompt": "Test",
            "config": {"allow_admin": True, "api_key": "sk-123"},
        },
    )
    assert bad_extra.status_code == 422
    assert bad_extra.json()["error"]["code"] == "VALIDATION_ERROR"
