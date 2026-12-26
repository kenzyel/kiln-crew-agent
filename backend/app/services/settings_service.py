import json
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.database.base import utc_now_iso
from app.database.seed import DEFAULT_SETTINGS
from app.models.setting import AppSetting
from app.schemas.setting import SettingsOut, SettingsPatch

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def validate_ollama_base_url(url: str, allow_remote: bool) -> str:
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise AppError(
            code="VALIDATION_ERROR",
            message="Ollama base URL must use http or https with a valid hostname.",
            status_code=422,
            details={"field": "ollama_base_url"},
        )
    hostname = parsed.hostname.lower()
    if not allow_remote and hostname not in LOOPBACK_HOSTS:
        raise AppError(
            code="VALIDATION_ERROR",
            message=(
                "Remote Ollama URLs are blocked while allow_remote_ollama is disabled. "
                "Use 127.0.0.1/localhost or enable allow_remote_ollama explicitly."
            ),
            status_code=422,
            details={"field": "ollama_base_url", "hostname": hostname},
        )
    return cleaned


class SettingsService:
    @staticmethod
    def get_all(session: Session) -> SettingsOut:
        raw: dict[str, object] = dict(DEFAULT_SETTINGS)
        for row in session.execute(select(AppSetting)).scalars().all():
            try:
                raw[row.key] = json.loads(row.value_json)
            except json.JSONDecodeError:
                continue
        return SettingsOut(
            coding_model=raw.get("coding_model"),
            agent_mode=raw.get("agent_mode"),
            allow_cloud_code=bool(raw.get("allow_cloud_code",False)),
            context_limit=int(raw.get("context_limit",32768)),
            ollama_base_url=str(raw["ollama_base_url"]),
            allow_remote_ollama=bool(raw["allow_remote_ollama"]),
            default_model=str(raw["default_model"]) if raw["default_model"] else None,
            resource_mode=str(raw["resource_mode"]),  # type: ignore[arg-type]
            max_local_concurrency=int(raw["max_local_concurrency"]),  # type: ignore[arg-type]
            ai_mode=str(raw.get("ai_mode") or "local"),  # type: ignore[arg-type]
            allow_cloud_fallback=bool(raw.get("allow_cloud_fallback", False)),
            monthly_budget_usd=(
                float(raw["monthly_budget_usd"])  # type: ignore[arg-type]
                if raw.get("monthly_budget_usd") is not None
                else None
            ),
            cloud_max_concurrency=int(raw.get("cloud_max_concurrency") or 3),  # type: ignore[arg-type]
        )

    @staticmethod
    def update(session: Session, patch: SettingsPatch) -> SettingsOut:
        current = SettingsService.get_all(session)
        next_allow_remote = (
            patch.allow_remote_ollama
            if patch.allow_remote_ollama is not None
            else current.allow_remote_ollama
        )
        next_url = current.ollama_base_url
        if patch.ollama_base_url is not None:
            next_url = validate_ollama_base_url(patch.ollama_base_url, next_allow_remote)
        elif patch.allow_remote_ollama is False:
            next_url = validate_ollama_base_url(current.ollama_base_url, False)

        updates: dict[str, object] = {
            "ollama_base_url": next_url,
            "allow_remote_ollama": next_allow_remote,
        }
        if "default_model" in patch.model_fields_set:
            updates["default_model"] = patch.default_model
        for option in ("coding_model","agent_mode"):
            if option in patch.model_fields_set:
                updates[option]=getattr(patch,option)
        if patch.allow_cloud_code is not None:
            updates["allow_cloud_code"]=patch.allow_cloud_code
        if patch.context_limit is not None:
            updates["context_limit"] = patch.context_limit
        if patch.resource_mode is not None:
            updates["resource_mode"] = patch.resource_mode
        if patch.max_local_concurrency is not None:
            updates["max_local_concurrency"] = patch.max_local_concurrency
        if patch.ai_mode is not None:
            updates["ai_mode"] = patch.ai_mode
            if patch.ai_mode == "local":
                updates["agent_mode"] = None
        if patch.allow_cloud_fallback is not None:
            updates["allow_cloud_fallback"] = patch.allow_cloud_fallback
        if "monthly_budget_usd" in patch.model_fields_set:
            updates["monthly_budget_usd"] = patch.monthly_budget_usd
        if patch.cloud_max_concurrency is not None:
            updates["cloud_max_concurrency"] = patch.cloud_max_concurrency

        now = utc_now_iso()
        for key, value in updates.items():
            row = session.get(AppSetting, key)
            if row is None:
                session.add(AppSetting(key=key, value_json=json.dumps(value), updated_at=now))
            else:
                row.value_json = json.dumps(value)
                row.updated_at = now
        session.commit()
        return SettingsService.get_all(session)
