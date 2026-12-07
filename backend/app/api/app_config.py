"""
App configuration and capabilities endpoint for mobile clients.
Allows mobile apps to verify server compatibility and feature flags before or during runtime.
"""

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import settings

router = APIRouter(prefix="/api/app", tags=["app"])


class AppCapabilities(BaseModel):
    push_notifications: bool
    voice_messages: bool
    hospital_finder: bool
    medications: bool
    offline_queue: bool


class AppConfigResponse(BaseModel):
    app_name: str
    version: str
    min_mobile_version: str
    environment: str
    capabilities: AppCapabilities


@router.get("/config", response_model=AppConfigResponse)
async def get_app_config() -> AppConfigResponse:
    """
    Returns application configuration, minimum supported mobile app version,
    and server-side feature capabilities.
    """
    return AppConfigResponse(
        app_name=settings.app_name,
        version=settings.app_version,
        min_mobile_version=settings.min_mobile_app_version,
        environment=settings.environment,
        capabilities=AppCapabilities(
            push_notifications=settings.is_firebase_configured,
            voice_messages=True,
            hospital_finder=True,
            medications=True,
            offline_queue=True,
        ),
    )
