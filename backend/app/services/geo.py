"""
Shared geographic utilities: coordinate validation, the float<->Decimal
boundary conversion, and distance calculation. Single place both the
Pydantic schemas (input validation) and the geofence evaluation
service consult, so "a valid latitude/longitude" and "the distance
between two points" are each defined exactly once.
"""

import math
from decimal import Decimal

# Mean Earth radius in meters (a standard constant for the Haversine
# formula) — the same value conventionally used by GPS/mapping
# libraries; not tuned or approximated for this project.
EARTH_RADIUS_METERS = 6_371_000


def reject_non_finite(value: float, field_name: str) -> None:
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"{field_name} must be a finite number")


def validate_latitude(value: float) -> float:
    reject_non_finite(value, "latitude")
    if not (-90 <= value <= 90):
        raise ValueError("latitude must be between -90 and 90")
    return value


def validate_longitude(value: float) -> float:
    reject_non_finite(value, "longitude")
    if not (-180 <= value <= 180):
        raise ValueError("longitude must be between -180 and 180")
    return value


def to_decimal(value: float | None) -> Decimal | None:
    """
    Explicit float->Decimal conversion at the API/DB boundary, via str
    to avoid binary-float artifacts (Decimal(str(x)), not Decimal(x)).
    """
    return None if value is None else Decimal(str(value))


def calculate_distance_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Haversine great-circle distance between two coordinates, in
    meters. This is the single authoritative distance calculation for
    geofence evaluation (app/services/geofence_service.py) — a Google
    Maps circle is a visual preview only and never itself decides
    inside/outside (see docs/geofencing-safe-zones.md).
    """
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    delta_phi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return EARTH_RADIUS_METERS * c
