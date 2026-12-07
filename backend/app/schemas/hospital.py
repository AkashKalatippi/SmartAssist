"""
Hospital finder schemas.

Maintains backward compatibility with Phase 11 while adding Hospital Finder v2
enhancements (clinics, phone, website, opening_hours, emergency badge, directions).
"""

import enum
import uuid

from pydantic import BaseModel, ConfigDict


class HospitalSearchStatus(str, enum.Enum):
    OK = "OK"
    NO_LOCATION = "NO_LOCATION"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    NO_RESULTS = "NO_RESULTS"
    EXPANDED = "EXPANDED"


class HospitalResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    place_id: str
    osm_id: str | None = None
    name: str
    latitude: float
    longitude: float
    address: str | None = None
    distance_meters: float
    rating: float | None = None
    open_now: bool | None = None
    phone: str | None = None
    website: str | None = None
    opening_hours: str | None = None
    has_emergency: bool = False
    is_clinic: bool = False
    directions_google: str | None = None
    directions_osm: str | None = None


class HospitalSearchResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    patient_id: uuid.UUID
    status: HospitalSearchStatus
    search_radius_meters: int
    effective_radius_meters: int | None = None
    origin_label: str = "Current location"
    hospitals: list[HospitalResult] = []
    clinics: list[HospitalResult] = []
