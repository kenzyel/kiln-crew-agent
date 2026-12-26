import os
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "KilnCrewAgent"
    return Path.home() / ".kiln-crew-agent"


class AppConfig(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KILN_", extra="ignore")

    app_version: str = "0.1.12"
    api_host: str = "127.0.0.1"
    api_port: int = 8765
    api_token: str = "dev-kiln-token"
    data_dir: Path = Field(default_factory=_default_data_dir)
    db_path: Path | None = None
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:1420",
            "http://127.0.0.1:1420",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "tauri://localhost",
            "http://tauri.localhost",
            "https://tauri.localhost",
        ]
    )

    def resolved_db_path(self) -> Path:
        if self.db_path is not None:
            return self.db_path
        return self.data_dir / "kiln.db"
