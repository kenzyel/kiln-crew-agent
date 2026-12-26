from fastapi import Depends
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.security import verify_api_token


def test_health_is_unauthenticated_and_minimal(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert set(body.keys()) == {"status", "version"}
    assert body["status"] == "ok"
    assert isinstance(body["version"], str) and len(body["version"]) > 0


def test_protected_route_rejects_missing_or_wrong_token(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    @client.app.get("/api/v1/_test-protected", dependencies=[Depends(verify_api_token)])
    def _protected() -> dict[str, bool]:
        return {"ok": True}

    res_missing = client.get("/api/v1/_test-protected")
    assert res_missing.status_code == 401
    err = res_missing.json()["error"]
    assert err["code"] == "PERMISSION_DENIED"
    assert isinstance(err["correlation_id"], str) and len(err["correlation_id"]) > 0
    assert isinstance(err["details"], dict)

    res_wrong = client.get("/api/v1/_test-protected", headers={"X-Kiln-Token": "wrong"})
    assert res_wrong.status_code == 401
    assert res_wrong.json()["error"]["code"] == "PERMISSION_DENIED"

    res_ok = client.get("/api/v1/_test-protected", headers=auth_headers)
    assert res_ok.status_code == 200
    assert res_ok.json() == {"ok": True}


def test_validation_error_uses_consistent_schema(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    class _Payload(BaseModel):
        count: int

    @client.app.post("/api/v1/_test-validate", dependencies=[Depends(verify_api_token)])
    def _validate(payload: _Payload) -> dict[str, int]:
        return {"count": payload.count}

    res = client.post(
        "/api/v1/_test-validate",
        headers=auth_headers,
        json={"count": "not-an-int"},
    )
    assert res.status_code == 422
    err = res.json()["error"]
    assert err["code"] == "VALIDATION_ERROR"
    assert isinstance(err["correlation_id"], str) and len(err["correlation_id"]) > 0
    assert "errors" in err["details"]
