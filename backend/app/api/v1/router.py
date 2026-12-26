from app.api.v1 import integrations, studio
from fastapi import APIRouter

from app.api.v1 import (
    agents,
    chat,
    conversations,
    health,
    models,
    projects,
    providers,
    runtime,
    settings,
    system,
    workflows,
    workspace_tools,
    workspaces,
)

api_v1_router = APIRouter(prefix="/api/v1")
api_v1_router.include_router(health.router)
api_v1_router.include_router(runtime.router)
api_v1_router.include_router(workspaces.router)
api_v1_router.include_router(projects.router)
api_v1_router.include_router(conversations.router)
api_v1_router.include_router(agents.router)
api_v1_router.include_router(chat.router)
api_v1_router.include_router(workflows.router)
api_v1_router.include_router(workspace_tools.router)
api_v1_router.include_router(models.router)
api_v1_router.include_router(providers.router)
api_v1_router.include_router(settings.router)
api_v1_router.include_router(system.router)
api_v1_router.include_router(integrations.router)

api_v1_router.include_router(studio.router)
