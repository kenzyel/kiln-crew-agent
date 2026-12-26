from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import AppConfig
from app.main import create_app


@pytest.fixture
def test_token() -> str:
    return "test-kiln-token-0123456789abcdef"


@pytest.fixture
def app_config(tmp_path: Path, test_token: str) -> AppConfig:
    return AppConfig(
        api_host="127.0.0.1",
        api_port=8765,
        api_token=test_token,
        db_path=tmp_path / "kiln_test.db",
    )


@pytest.fixture
def client(app_config: AppConfig) -> TestClient:
    app = create_app(app_config)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def auth_headers(test_token: str) -> dict[str, str]:
    return {"X-Kiln-Token": test_token}
