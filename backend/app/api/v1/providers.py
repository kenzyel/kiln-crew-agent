import uuid
from datetime import UTC, datetime
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.errors import AppError
from app.core.secrets import BaseSecretStore, make_key_hint
from app.core.security import verify_api_token
from app.database.base import utc_now_iso
from app.models.cloud_provider import CloudProvider
from app.models.usage import ModelUsage
from app.routing.router import get_current_month_cloud_spend
from app.schemas.cloud_provider import (
    CloudProviderCreate,
    CloudProviderOut,
    CloudProviderTestOut,
    CloudProviderUpdate,
    UsageBreakdownItem,
    UsageSummaryOut,
)
from app.services.settings_service import SettingsService

router = APIRouter(
    tags=["cloud-providers"],
    dependencies=[Depends(verify_api_token)],
)


def _validate_api_base(url: str | None) -> str | None:
    if url is None or not url.strip():
        return None
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise AppError(
            "VALIDATION_ERROR",
            "api_base must use http or https with a valid hostname.",
            422,
        )
    return cleaned


def _serialize_provider(row: CloudProvider, secrets: BaseSecretStore) -> CloudProviderOut:
    has_key = secrets.has_secret(row.secret_ref)
    return CloudProviderOut(
        id=row.id,
        name=row.name,
        display_name=row.display_name,
        provider_type=row.provider_type,
        api_base=row.api_base,
        default_model=row.default_model,
        enabled=row.enabled,
        has_api_key=has_key,
        key_hint=row.key_hint if has_key else None,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/providers", response_model=list[CloudProviderOut])
def list_providers(
    request: Request,
    session: Session = Depends(get_db),
) -> list[CloudProviderOut]:
    secrets: BaseSecretStore = request.app.state.secret_store
    rows = list(
        session.execute(select(CloudProvider).order_by(CloudProvider.created_at.asc())).scalars()
    )
    return [_serialize_provider(r, secrets) for r in rows]


@router.post("/providers", response_model=CloudProviderOut, status_code=status.HTTP_201_CREATED)
def create_provider(
    payload: CloudProviderCreate,
    request: Request,
    session: Session = Depends(get_db),
) -> CloudProviderOut:
    secrets: BaseSecretStore = request.app.state.secret_store
    slug = payload.name.strip().lower()
    if slug == "ollama":
        raise AppError("VALIDATION_ERROR", "Provider name 'ollama' is reserved.", 422)
    existing = session.execute(
        select(CloudProvider).where(CloudProvider.name == slug)
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError("CONFLICT", f"Cloud provider '{slug}' already exists.", 409)

    api_base = _validate_api_base(payload.api_base)
    row_id = str(uuid.uuid4())
    secret_ref = f"provider:{row_id}"
    key_hint: str | None = None
    raw_key = payload.api_key.get_secret_value().strip() if payload.api_key else ""
    if raw_key:
        secrets.set_secret(secret_ref, raw_key)
        key_hint = make_key_hint(raw_key)

    now = utc_now_iso()
    row = CloudProvider(
        id=row_id,
        name=slug,
        display_name=payload.display_name.strip(),
        provider_type=payload.provider_type,
        api_base=api_base,
        default_model=payload.default_model.strip() if payload.default_model else None,
        enabled=payload.enabled,
        secret_ref=secret_ref,
        key_hint=key_hint,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    try:
        session.commit()
    except Exception:
        if raw_key:
            try:
                secrets.delete_secret(secret_ref)
            except Exception:
                pass
        raise
    session.refresh(row)
    return _serialize_provider(row, secrets)


@router.patch("/providers/{provider_id}", response_model=CloudProviderOut)
def update_provider(
    provider_id: str,
    payload: CloudProviderUpdate,
    request: Request,
    session: Session = Depends(get_db),
) -> CloudProviderOut:
    secrets: BaseSecretStore = request.app.state.secret_store
    row = session.get(CloudProvider, provider_id)
    if row is None:
        raise AppError("NOT_FOUND", f"Cloud provider {provider_id} not found.", 404)

    if payload.display_name is not None:
        row.display_name = payload.display_name.strip()
    if "api_base" in payload.model_fields_set:
        row.api_base = _validate_api_base(payload.api_base)
    if "default_model" in payload.model_fields_set:
        row.default_model = payload.default_model.strip() if payload.default_model else None
    if payload.enabled is not None:
        row.enabled = payload.enabled

    if payload.clear_api_key:
        secrets.delete_secret(row.secret_ref)
        row.key_hint = None
    elif payload.api_key is not None:
        raw_key = payload.api_key.get_secret_value().strip()
        if raw_key:
            secrets.set_secret(row.secret_ref, raw_key)
            row.key_hint = make_key_hint(raw_key)

    row.updated_at = utc_now_iso()
    session.commit()
    session.refresh(row)
    return _serialize_provider(row, secrets)


@router.delete("/providers/{provider_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_provider(
    provider_id: str,
    request: Request,
    session: Session = Depends(get_db),
) -> Response:
    secrets: BaseSecretStore = request.app.state.secret_store
    row = session.get(CloudProvider, provider_id)
    if row is None:
        raise AppError("NOT_FOUND", f"Cloud provider {provider_id} not found.", 404)
    secrets.delete_secret(row.secret_ref)
    session.delete(row)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/providers/{provider_id}/test", response_model=CloudProviderTestOut)
async def test_provider(
    provider_id: str,
    request: Request,
    session: Session = Depends(get_db),
) -> CloudProviderTestOut:
    secrets: BaseSecretStore = request.app.state.secret_store
    row = session.get(CloudProvider, provider_id)
    if row is None:
        raise AppError("NOT_FOUND", f"Cloud provider {provider_id} not found.", 404)

    api_key = secrets.get_secret(row.secret_ref)
    if not api_key or not api_key.strip():
        return CloudProviderTestOut(
            connected=False,
            latency_ms=None,
            error="No API key stored in OS Credential Manager for this provider.",
        )
    if not row.default_model:
        return CloudProviderTestOut(
            connected=False,
            latency_ms=None,
            error="Configure a default model before testing connection.",
        )

    ok, latency_ms, err = await request.app.state.cloud_provider.test_connection(
        provider_type=row.provider_type,
        model_name=row.default_model,
        api_key=api_key.strip(),
        api_base=row.api_base,
    )
    return CloudProviderTestOut(connected=ok, latency_ms=latency_ms, error=err)


@router.get("/usage/summary", response_model=UsageSummaryOut)
def get_usage_summary(session: Session = Depends(get_db)) -> UsageSummaryOut:
    now = datetime.now(UTC)
    month_label = f"{now.year:04d}-{now.month:02d}"
    settings = SettingsService.get_all(session)
    month_spend = get_current_month_cloud_spend(session)

    rows = list(
        session.execute(
            select(ModelUsage).where(ModelUsage.created_at.like(f"{month_label}-%"))
        ).scalars()
    )
    grouped: dict[tuple[str, str], dict[str, object]] = {}
    fallback_count = 0
    unpriced_cloud = 0
    for r in rows:
        if r.fallback_used:
            fallback_count += 1
        if r.provider != "ollama" and r.cost_amount is None and r.status == "completed":
            unpriced_cloud += 1
        key = (r.provider, r.model_name)
        bucket = grouped.setdefault(
            key,
            {
                "count": 0,
                "in_tok": 0,
                "has_in": False,
                "out_tok": 0,
                "has_out": False,
                "cost": 0.0,
                "has_cost": False,
                "currency": None,
            },
        )
        bucket["count"] = int(bucket["count"]) + 1  # type: ignore[arg-type]
        if r.input_tokens is not None:
            bucket["in_tok"] = int(bucket["in_tok"]) + r.input_tokens  # type: ignore[arg-type]
            bucket["has_in"] = True
        if r.output_tokens is not None:
            bucket["out_tok"] = int(bucket["out_tok"]) + r.output_tokens  # type: ignore[arg-type]
            bucket["has_out"] = True
        if r.cost_amount is not None:
            bucket["cost"] = float(bucket["cost"]) + r.cost_amount  # type: ignore[arg-type]
            bucket["has_cost"] = True
            bucket["currency"] = r.cost_currency or "USD"

    breakdown = [
        UsageBreakdownItem(
            provider=prov,
            model_name=model,
            request_count=int(b["count"]),  # type: ignore[arg-type]
            input_tokens=int(b["in_tok"]) if b["has_in"] else None,  # type: ignore[arg-type]
            output_tokens=int(b["out_tok"]) if b["has_out"] else None,  # type: ignore[arg-type]
            cost_amount=round(float(b["cost"]), 6) if b["has_cost"] else None,  # type: ignore[arg-type]
            cost_currency=str(b["currency"]) if b["currency"] else None,
        )
        for (prov, model), b in sorted(grouped.items())
    ]

    return UsageSummaryOut(
        month_label=month_label,
        ai_mode=settings.ai_mode,
        allow_cloud_fallback=settings.allow_cloud_fallback,
        monthly_budget_usd=settings.monthly_budget_usd,
        current_month_cloud_spend_usd=month_spend,
        unpriced_cloud_requests=unpriced_cloud,
        total_requests=len(rows),
        fallback_count=fallback_count,
        breakdown=breakdown,
    )
