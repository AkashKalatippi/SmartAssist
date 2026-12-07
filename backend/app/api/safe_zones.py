"""
Caregiver-protected safe-zone CRUD and geofence evaluation.
Everything here requires a caregiver JWT plus an active
patient_caregivers assignment (get_authorized_patient /
get_authorized_safe_zone) — there is no public safe-zone endpoint,
and safe-zone coordinates never appear in an unauthenticated response.
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_authorized_patient, get_authorized_safe_zone
from app.db.session import get_db
from app.models.patient import Patient
from app.models.safe_zone import SafeZone
from app.schemas.geofence import GeofenceStatusResponse, SafeZoneEvaluation
from app.schemas.safe_zone import SafeZoneCreate, SafeZoneResponse, SafeZoneUpdate
from app.schemas.tracking import LatestLocationInfo
from app.services import geofence_service, safe_zone_service

router = APIRouter(prefix="/api/patients/{patient_id}", tags=["safe-zones"])


@router.post(
    "/safe-zones", response_model=SafeZoneResponse, status_code=status.HTTP_201_CREATED
)
async def create_safe_zone(
    payload: SafeZoneCreate,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> SafeZone:
    return await safe_zone_service.create_safe_zone(db, patient.id, payload)


@router.get("/safe-zones", response_model=list[SafeZoneResponse])
async def list_safe_zones(
    include_inactive: bool = Query(default=False),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[SafeZone]:
    return await safe_zone_service.list_safe_zones(db, patient.id, include_inactive)


@router.get("/safe-zones/{safe_zone_id}", response_model=SafeZoneResponse)
async def get_safe_zone(safe_zone: SafeZone = Depends(get_authorized_safe_zone)) -> SafeZone:
    return safe_zone


@router.patch("/safe-zones/{safe_zone_id}", response_model=SafeZoneResponse)
async def update_safe_zone(
    payload: SafeZoneUpdate,
    safe_zone: SafeZone = Depends(get_authorized_safe_zone),
    db: AsyncSession = Depends(get_db),
) -> SafeZone:
    return await safe_zone_service.update_safe_zone(db, safe_zone, payload)


@router.delete("/safe-zones/{safe_zone_id}", response_model=SafeZoneResponse)
async def deactivate_safe_zone(
    safe_zone: SafeZone = Depends(get_authorized_safe_zone),
    db: AsyncSession = Depends(get_db),
) -> SafeZone:
    """
    Soft deactivation, not a row delete — historical location data and
    the safe zone's own configuration history are preserved (see
    docs/geofencing-safe-zones.md). An inactive zone stops
    participating in geofence evaluation.
    """
    return await safe_zone_service.deactivate_safe_zone(db, safe_zone)


@router.get("/geofence/status", response_model=GeofenceStatusResponse)
async def get_geofence_status(
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> GeofenceStatusResponse:
    """
    Read-only: evaluates the patient's latest location against their
    active safe zones. Never creates an alert, risk record, or
    notification — that interpretation belongs to a later phase.
    """
    overall_status, location, zone_results = await geofence_service.evaluate_geofence(db, patient.id)
    snapshot = geofence_service.build_geofence_snapshot(
        overall_status,
        zone_results,
        float(getattr(patient, "approaching_boundary_ratio", 0.85) or 0.85),
    )

    return GeofenceStatusResponse(
        patient_id=patient.id,
        overall_status=overall_status,
        approaching_boundary=snapshot["approaching_boundary"],
        distance_to_zone_edge_meters=snapshot["distance_to_zone_edge_meters"],
        primary_zone_name=snapshot["primary_zone_name"],
        latest_location=LatestLocationInfo.model_validate(location) if location else None,
        safe_zones=[
            SafeZoneEvaluation(
                safe_zone_id=zone.id,
                name=zone.name,
                latitude=float(zone.latitude),
                longitude=float(zone.longitude),
                radius_meters=float(zone.radius_meters),
                distance_meters=distance,
                status=zone_status,
            )
            for zone, distance, zone_status in zone_results
        ],
    )
