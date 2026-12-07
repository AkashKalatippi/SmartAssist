
"""
Caregiver-protected, read-only historical GPS retrieval. Requires the
same caregiver JWT + active patient assignment as every other
patient-scoped endpoint — a patient's tracking credential (Phase 6)
cannot authenticate here (it isn't a JWT and get_authorized_patient
only accepts one), and there is no public history endpoint.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_authorized_patient
from app.core.config import settings
from app.db.session import get_db
from app.models.patient import Patient
from app.schemas.location_history import LocationHistoryResponse
from app.schemas.tracking import LatestLocationInfo
from app.services import location_history_service

router = APIRouter(prefix="/api/patients/{patient_id}", tags=["location-history"])


@router.get("/locations", response_model=LocationHistoryResponse)
async def get_location_history(
    limit: int = Query(
        default=settings.location_history_default_limit,
        ge=1,
        le=settings.location_history_max_limit,
    ),
    offset: int = Query(default=0, ge=0),
    start_time: datetime | None = Query(default=None),
    end_time: datetime | None = Query(default=None),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> LocationHistoryResponse:
    """
    Newest-first (timestamp DESC). Never modifies a location record —
    this is a read path only. An empty result is a successful,
    ordinary response (200 with an empty list), never a 404 — a
    patient may legitimately have no location history yet.
    """
    locations, has_more = await location_history_service.get_location_history(
        db, patient.id, limit, offset, start_time, end_time
    )

    from app.services import transport_service

    chronological = list(reversed(locations))
    trail_modes = transport_service.compute_trail_transport_modes(chronological)
    mode_by_id = {loc.id: mode for loc, mode, _ in trail_modes}

    items = []
    for loc in locations:
        info = LatestLocationInfo.model_validate(loc)
        info.transport_mode = mode_by_id.get(loc.id, "STATIONARY")
        items.append(info)
    return LocationHistoryResponse(
        items=items,
        limit=limit,
        offset=offset,
        returned_count=len(items),
        has_more=has_more,
    )
