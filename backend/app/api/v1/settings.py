from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.security import verify_api_token
from app.schemas.setting import SettingsOut, SettingsPatch
from app.services.settings_service import SettingsService

router = APIRouter(
    prefix="/settings",
    tags=["settings"],
    dependencies=[Depends(verify_api_token)],
)


@router.get("", response_model=SettingsOut)
def get_settings(session: Session = Depends(get_db)) -> SettingsOut:
    return SettingsService.get_all(session)


@router.patch("", response_model=SettingsOut)
def patch_settings(
    payload: SettingsPatch,
    request: Request,
    session: Session = Depends(get_db),
) -> SettingsOut:
    updated = SettingsService.update(session, payload)
    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is not None:
        scheduler.set_max_concurrency(updated.max_local_concurrency)
    return updated
