"""
Patient-facing tracking endpoint — deliberately separate from the
caregiver-protected patient router (app/api/patients.py). This router
requires no JWT and no get_current_user dependency at all: identity
here comes entirely from the tracking credential inside the request
body (see app/services/tracking_service.py).
"""

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.tracking import LocationSubmission, LocationSubmissionResponse
from app.services import tracking_service

router = APIRouter(prefix="/api/tracking", tags=["patient-tracking"])


@router.post(
    "/location",
    response_model=LocationSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_location(
    payload: LocationSubmission, db: AsyncSession = Depends(get_db)
) -> LocationSubmissionResponse:
    await tracking_service.submit_location(db, payload)
    return LocationSubmissionResponse()
