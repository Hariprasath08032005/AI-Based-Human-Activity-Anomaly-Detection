from fastapi import APIRouter

from backend.app.api.v1 import (
    alerts,
    analytics,
    auth,
    cameras,
    incidents,
    models,
    system,
    users,
    videos,
)

api_router = APIRouter()
api_router.include_router(system.health_router)
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(cameras.router)
api_router.include_router(videos.router)
api_router.include_router(incidents.router)
api_router.include_router(alerts.router)
api_router.include_router(models.router)
api_router.include_router(analytics.router)
api_router.include_router(system.router)
