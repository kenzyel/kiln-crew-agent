from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.secrets import BaseSecretStore
from app.models.cloud_provider import CloudProvider
from app.models.project import Project
from app.models.usage import ModelUsage
from app.schemas.setting import SettingsOut


@dataclass(frozen=True)
class CloudTarget:
    provider_id: str
    provider_name: str
    provider_type: str
    model_name: str
    api_key: str
    api_base: str | None


@dataclass(frozen=True)
class RouteDecision:
    target_kind: str  # "ollama" | "cloud"
    provider_name: str
    model_name: str
    routing_mode: str
    routing_reason: str
    cloud_target: CloudTarget | None = None
    fallback_cloud_target: CloudTarget | None = None


def get_current_month_cloud_spend(session: Session) -> float:
    now = datetime.now(UTC)
    month_prefix = f"{now.year:04d}-{now.month:02d}-"
    total = session.execute(
        select(func.coalesce(func.sum(ModelUsage.cost_amount), 0.0)).where(
            ModelUsage.provider != "ollama",
            ModelUsage.cost_amount.is_not(None),
            ModelUsage.created_at.like(f"{month_prefix}%"),
        )
    ).scalar_one()
    return round(float(total or 0.0), 6)


def _find_cloud_target(
    session: Session,
    secrets: BaseSecretStore,
    *,
    requested_provider: str | None,
    requested_model: str | None,
) -> CloudTarget | None:
    stmt = select(CloudProvider).where(CloudProvider.enabled.is_(True))
    if requested_provider and requested_provider not in {"ollama", "cloud"}:
        stmt = stmt.where(CloudProvider.name == requested_provider)
    providers = list(session.execute(stmt.order_by(CloudProvider.created_at.asc())).scalars())
    for cp in providers:
        api_key = secrets.get_secret(cp.secret_ref)
        if not api_key or not api_key.strip():
            continue
        model_name = (requested_model or cp.default_model or "").strip()
        if not model_name:
            continue
        return CloudTarget(
            provider_id=cp.id,
            provider_name=cp.name,
            provider_type=cp.provider_type,
            model_name=model_name,
            api_key=api_key.strip(),
            api_base=cp.api_base,
        )
    return None


def _enforce_budget(session: Session, settings: SettingsOut) -> None:
    if settings.monthly_budget_usd is None:
        return
    spent = get_current_month_cloud_spend(session)
    if spent >= settings.monthly_budget_usd:
        raise AppError(
            "BUDGET_EXCEEDED",
            f"Monthly cloud budget (${settings.monthly_budget_usd:.2f}) reached "
            f"(current spend: ${spent:.4f}). Increase budget in Settings or switch to Local mode.",
            402,
            details={"current_spend_usd": spent, "monthly_budget_usd": settings.monthly_budget_usd},
        )


def resolve_route(
    session: Session,
    *,
    settings: SettingsOut,
    secrets: BaseSecretStore,
    project_id: str | None,
    requested_provider: str | None,
    local_model_name: str | None,
    explicit_model_name: str | None = None,
) -> RouteDecision:
    project_local_only = False
    if project_id:
        proj = session.get(Project, project_id)
        if proj is not None and proj.local_only:
            project_local_only = True

    wants_cloud = bool(requested_provider and requested_provider != "ollama")

    # 1. Hard privacy wall: local_only project blocks all cloud routing and fallback
    if project_local_only:
        if wants_cloud or settings.ai_mode == "cloud":
            raise AppError(
                "CLOUD_BLOCKED_BY_PROJECT_POLICY",
                "This project is set to Local-Only mode. Cloud routing and fallback are blocked.",
                403,
            )
        if not local_model_name:
            raise AppError(
                "VALIDATION_ERROR",
                "No local model selected for Local-Only project.",
                422,
            )
        return RouteDecision(
            target_kind="ollama",
            provider_name="ollama",
            model_name=local_model_name,
            routing_mode="local",
            routing_reason="project_local_only_policy",
        )

    # 2. Local mode: strictly Ollama, never silent cloud fallback
    if settings.ai_mode == "local" and not wants_cloud:
        if not local_model_name:
            raise AppError(
                "VALIDATION_ERROR",
                "No local Ollama model selected. Choose a model or switch AI Mode in Settings.",
                422,
            )
        return RouteDecision(
            target_kind="ollama",
            provider_name="ollama",
            model_name=local_model_name,
            routing_mode="local",
            routing_reason="app_local_mode",
        )

    if settings.ai_mode == "local" and wants_cloud:
        raise AppError(
            "CLOUD_DISABLED_IN_LOCAL_MODE",
            "App AI Mode is set to Local. Switch to Hybrid or Cloud in Settings "
            "to use cloud providers.",
            403,
        )

    # 3. Cloud mode OR explicit cloud provider in Hybrid mode
    if settings.ai_mode == "cloud" or wants_cloud:
        _enforce_budget(session, settings)
        target = _find_cloud_target(
            session,
            secrets,
            requested_provider=requested_provider if wants_cloud else None,
            requested_model=explicit_model_name,
        )
        if target is None:
            raise AppError(
                "CLOUD_PROVIDER_UNAVAILABLE",
                "No enabled cloud provider with a stored API key and default model is configured.",
                422,
            )
        return RouteDecision(
            target_kind="cloud",
            provider_name=target.provider_name,
            model_name=target.model_name,
            routing_mode=settings.ai_mode,
            routing_reason="explicit_cloud_selection" if wants_cloud else "app_cloud_mode",
            cloud_target=target,
        )

    # 4. Hybrid mode: local-first with optional user-authorized cloud fallback
    fallback_target: CloudTarget | None = None
    if settings.allow_cloud_fallback:
        # Check budget before arming fallback; if over budget, do not arm fallback
        try:
            _enforce_budget(session, settings)
            fallback_target = _find_cloud_target(
                session,
                secrets,
                requested_provider=None,
                requested_model=None,
            )
        except AppError:
            fallback_target = None

    if not local_model_name:
        if fallback_target is not None:
            return RouteDecision(
                target_kind="cloud",
                provider_name=fallback_target.provider_name,
                model_name=fallback_target.model_name,
                routing_mode="hybrid",
                routing_reason="hybrid_no_local_model_cloud_selected",
                cloud_target=fallback_target,
            )
        raise AppError(
            "VALIDATION_ERROR",
            "No local model selected and cloud fallback is unavailable or disabled.",
            422,
        )

    return RouteDecision(
        target_kind="ollama",
        provider_name="ollama",
        model_name=local_model_name,
        routing_mode="hybrid",
        routing_reason=(
            "hybrid_local_first_with_cloud_fallback"
            if fallback_target is not None
            else "hybrid_local_first_no_fallback"
        ),
        fallback_cloud_target=fallback_target,
    )
