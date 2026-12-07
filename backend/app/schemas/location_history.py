from pydantic import BaseModel

from app.schemas.tracking import LatestLocationInfo


class LocationHistoryResponse(BaseModel):
    """
    Bounded, paginated historical location records for one patient.
    Reuses LatestLocationInfo (Phase 7) for each item — it is already
    the project's one safe, explicit representation of a location
    row, and history items carry exactly the same fields.

    Ordered newest-first (timestamp DESC) — deterministic, and
    consistent with how the underlying (patient_id, timestamp) index
    is naturally read. A caregiver UI wanting chronological (oldest
    first) display reverses this list itself; the API never changes
    its ordering based on presentation needs.

    `has_more` is computed by fetching `limit + 1` rows internally and
    returning only `limit` of them — no separate COUNT query, which
    would be a second, more expensive scan for information this
    already gives us for free.
    """

    items: list[LatestLocationInfo]
    limit: int
    offset: int
    returned_count: int
    has_more: bool
