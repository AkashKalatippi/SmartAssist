import enum
import uuid

from pydantic import BaseModel, ConfigDict

from app.schemas.tracking import LatestLocationInfo


class GeofenceZoneStatus(str, enum.Enum):
    """Per-zone result — a fixed, two-value outcome, hence a DB-style enum."""

    INSIDE = "INSIDE"
    OUTSIDE = "OUTSIDE"


class GeofenceOverallStatus(str, enum.Enum):
    """
    Overall patient-vs-all-zones result. NO_LOCATION and NO_SAFE_ZONE
    are deliberately distinct from OUTSIDE: neither means "the patient
    left a safe zone" — one means no location has been captured yet,
    the other means there is nothing configured to evaluate against.
    Conflating either with OUTSIDE would misrepresent an absence of
    data as a geographic fact (see docs/geofencing-safe-zones.md).
    """

    NO_LOCATION = "NO_LOCATION"
    NO_SAFE_ZONE = "NO_SAFE_ZONE"
    INSIDE = "INSIDE"
    OUTSIDE = "OUTSIDE"


class SafeZoneEvaluation(BaseModel):
    """One active safe zone's result against the patient's latest location."""

    model_config = ConfigDict(from_attributes=True)

    safe_zone_id: uuid.UUID
    name: str
    latitude: float
    longitude: float
    radius_meters: float
    distance_meters: float
    status: GeofenceZoneStatus


class GeofenceStatusResponse(BaseModel):
    """
    Backend-authoritative geofence evaluation for one patient.
    `latest_location` is included here (not just a location_id) so the
    caregiver UI can render location + geofence state from a single
    request — this endpoint already fetches the same latest-location
    row that GET /api/patients/{id}/location/latest (Phase 7) does, so
    including it here avoids a second, redundant network round trip
    when the geofence view is what's on screen.
    """

    patient_id: uuid.UUID
    overall_status: GeofenceOverallStatus
    approaching_boundary: bool = False
    distance_to_zone_edge_meters: float | None = None
    primary_zone_name: str | None = None
    latest_location: LatestLocationInfo | None
    safe_zones: list[SafeZoneEvaluation]
