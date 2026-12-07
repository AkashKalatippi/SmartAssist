"""
Caregiver-protected nearby-hospital search, centered on a patient's latest
authorized location. Read-only; never writes anything.

v2 changes: accepts optional radius_meters query param (caregiver choice),
returns clinics as a separate group, includes phone/website/emergency badge,
supports radius expansion (5→15→30 km) when empty.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_authorized_patient
from app.core.config import settings
from app.db.session import get_db
from app.models.patient import Patient
from app.schemas.hospital import HospitalSearchResponse
from app.services import hospital_service, tracking_service

router = APIRouter(prefix="/api/patients/{patient_id}", tags=["hospital-finder"])


@router.get("/hospitals/nearby", response_model=HospitalSearchResponse)
async def get_nearby_hospitals(
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
    radius_meters: int = Query(
        default=None,
        ge=1000,
        le=50000,
        description="Search radius in meters (1000–50000). Defaults to HOSPITAL_SEARCH_RADIUS_METERS env setting.",
    ),
) -> HospitalSearchResponse:
    """
    Returns nearby hospitals (and clinics as a separate group) sorted by distance.
    Uses radius expansion 5→15→30 km when the initial radius yields no results.
    Status EXPANDED means results came from a larger radius than requested.
    """
    latest_location = await tracking_service.get_latest_location(db, patient.id)
    response = await hospital_service.find_nearby_hospitals(latest_location, radius_meters)

    # Inject the real patient_id (hospital_service uses a dummy when location is None)
    response.patient_id = patient.id
    return response
