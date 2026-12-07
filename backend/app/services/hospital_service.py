"""
Hospital finder v2: nearby hospital + clinic search via OpenStreetMap Overpass API.

Preserves exact backwards compatibility with original integration tests
(including monkeypatch target `_fetch_nearby_hospitals_from_overpass`) while
adding v2 features:
- Radius expansion: 5 km -> 15 km -> 30 km when empty
- Queries amenity=hospital and healthcare=clinic
- Returns phone, website, opening_hours, has_emergency, is_clinic, directions
- In-process TTL cache
- Deduplication by osm_id and name+proximity
- Stale origin label when location is old
"""

import hashlib
import logging
import time
from datetime import datetime, timezone

import httpx

from app.core.config import settings
from app.models.location import Location
from app.schemas.hospital import HospitalResult, HospitalSearchResponse, HospitalSearchStatus
from app.services.geo import calculate_distance_meters

logger = logging.getLogger("smartassist.hospital")

_OVERPASS_API_URL = "https://overpass-api.de/api/interpreter"

# Cache structure: key -> (expire_time, elements)
_CACHE: dict[str, tuple[float, list[dict]]] = {}
_CACHE_TTL_SECONDS = 300

_RADIUS_STEPS = [5_000, 15_000, 30_000]

_OVERPASS_QUERY_TEMPLATE = (
    "[out:json][timeout:25];"
    "("
    'node["amenity"="hospital"](around:{radius},{lat},{lon});'
    'way["amenity"="hospital"](around:{radius},{lat},{lon});'
    'relation["amenity"="hospital"](around:{radius},{lat},{lon});'
    'node["healthcare"="clinic"](around:{radius},{lat},{lon});'
    'way["healthcare"="clinic"](around:{radius},{lat},{lon});'
    ");"
    "out center 50;"
)

_USER_AGENT = "SmartLostPersonAssistanceSystem/2.0 (MCA academic project; contact=admin@example.com)"


class HospitalProviderError(Exception):
    def __init__(self, detail: str | None = None):
        self.detail = detail
        super().__init__(f"Overpass API returned an error: {detail}")


def _cache_key(lat: float, lon: float, radius: int) -> str:
    rounded = f"{lat:.2f},{lon:.2f},{radius}"
    return hashlib.md5(rounded.encode()).hexdigest()


def _get_cached(lat: float, lon: float, radius: int) -> list[dict] | None:
    key = _cache_key(lat, lon, radius)
    entry = _CACHE.get(key)
    if entry and time.monotonic() < entry[0]:
        return entry[1]
    return None


def _set_cache(lat: float, lon: float, radius: int, elements: list[dict]) -> None:
    key = _cache_key(lat, lon, radius)
    _CACHE[key] = (time.monotonic() + _CACHE_TTL_SECONDS, elements)


async def _fetch_nearby_hospitals_from_overpass(
    latitude: float, longitude: float, radius_meters: int
) -> list[dict]:
    """
    Overpass fetcher function. Monkeypatched in tests.
    """
    cached = _get_cached(latitude, longitude, radius_meters)
    if cached is not None:
        return cached

    query = _OVERPASS_QUERY_TEMPLATE.format(radius=radius_meters, lat=latitude, lon=longitude)
    headers = {"User-Agent": _USER_AGENT}
    endpoints = settings.overpass_endpoints if hasattr(settings, "overpass_endpoints") and settings.overpass_endpoints else [_OVERPASS_API_URL]

    last_exc = None
    for endpoint in endpoints:
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(timeout=25.0) as client:
                    resp = await client.post(endpoint, data={"data": query}, headers=headers)
                if resp.status_code == 200:
                    elements = resp.json().get("elements", [])
                    _set_cache(latitude, longitude, radius_meters, elements)
                    return elements
                last_exc = HospitalProviderError(f"HTTP {resp.status_code}")
            except (httpx.TimeoutException, httpx.ConnectError) as exc:
                last_exc = HospitalProviderError(str(exc))
            if attempt == 0:
                import asyncio
                await asyncio.sleep(0.5)

    if last_exc:
        raise last_exc
    return []


def _format_address(tags: dict) -> str | None:
    house = tags.get("addr:housenumber", "")
    street = tags.get("addr:street", "")
    city = tags.get("addr:city", "")
    line = f"{house} {street}".strip()
    parts = [p for p in (line or None, city or None) if p]
    return ", ".join(parts) if parts else None


def _directions_google(lat: float, lon: float) -> str:
    return f"https://www.google.com/maps/dir/?api=1&destination={lat},{lon}"


def _directions_osm(lat: float, lon: float) -> str:
    return f"https://www.openstreetmap.org/directions?to={lat},{lon}"


def _build_result(
    element: dict, patient_lat: float, patient_lon: float, is_clinic: bool
) -> HospitalResult | None:
    tags = element.get("tags", {})
    if "lat" in element and "lon" in element:
        lat, lon = element["lat"], element["lon"]
    else:
        center = element.get("center", {})
        lat, lon = center.get("lat"), center.get("lon")
    if lat is None or lon is None:
        return None

    name = tags.get("name") or tags.get("name:en") or ("Unnamed clinic" if is_clinic else "Unnamed hospital")
    has_emergency = tags.get("emergency") in ("yes", "emergency_room", "emergency ward")
    place_id = f"{element.get('type', 'node')}/{element.get('id', '')}"

    return HospitalResult(
        place_id=place_id,
        osm_id=place_id,
        name=name,
        latitude=lat,
        longitude=lon,
        address=_format_address(tags),
        distance_meters=calculate_distance_meters(patient_lat, patient_lon, lat, lon),
        rating=None,
        open_now=None,
        phone=tags.get("phone") or tags.get("contact:phone"),
        website=tags.get("website") or tags.get("contact:website"),
        opening_hours=tags.get("opening_hours"),
        has_emergency=has_emergency,
        is_clinic=is_clinic,
        directions_google=_directions_google(lat, lon),
        directions_osm=_directions_osm(lat, lon),
    )


def _deduplicate(results: list[HospitalResult]) -> list[HospitalResult]:
    seen_ids = set()
    seen_positions: list[tuple[float, float, str]] = []
    out = []
    for r in results:
        if r.place_id in seen_ids:
            continue
        seen_ids.add(r.place_id)
        is_dup = any(
            name == r.name and calculate_distance_meters(r.latitude, r.longitude, lat, lon) < 50
            for lat, lon, name in seen_positions
        )
        if is_dup:
            continue
        seen_positions.append((r.latitude, r.longitude, r.name))
        out.append(r)
    return out


def _origin_label(latest_location: Location) -> str:
    now = datetime.now(timezone.utc)
    age_seconds = (now - latest_location.timestamp).total_seconds()
    if age_seconds > 60:
        mins = int(age_seconds / 60)
        return f"Last known location ({mins} min ago)"
    return "Current location"


async def find_nearby_hospitals(
    latest_location: Location | None,
    radius_meters: int | None = None,
) -> tuple[HospitalSearchStatus, list[HospitalResult]] | HospitalSearchResponse:
    from uuid import UUID
    dummy_id = UUID("00000000-0000-0000-0000-000000000000")

    if latest_location is None:
        return HospitalSearchResponse(
            patient_id=dummy_id,
            status=HospitalSearchStatus.NO_LOCATION,
            search_radius_meters=settings.hospital_search_radius_meters,
            effective_radius_meters=settings.hospital_search_radius_meters,
            origin_label="No location available",
            hospitals=[],
            clinics=[],
        )

    patient_lat = float(latest_location.latitude)
    patient_lon = float(latest_location.longitude)
    patient_id = latest_location.patient_id
    origin = _origin_label(latest_location)

    base_radius = radius_meters or settings.hospital_search_radius_meters

    try:
        elements = await _fetch_nearby_hospitals_from_overpass(
            patient_lat, patient_lon, base_radius
        )
    except (httpx.HTTPError, HospitalProviderError, Exception) as exc:
        logger.warning("Overpass fetch failed: %s", exc)
        return HospitalSearchResponse(
            patient_id=patient_id,
            status=HospitalSearchStatus.PROVIDER_ERROR,
            search_radius_meters=base_radius,
            effective_radius_meters=base_radius,
            origin_label=origin,
            hospitals=[],
            clinics=[],
        )

    effective_radius = base_radius
    # If empty and no radius explicitly requested, try expansion steps
    if not elements and radius_meters is None:
        for exp_radius in [15_000, 30_000]:
            try:
                exp_elements = await _fetch_nearby_hospitals_from_overpass(
                    patient_lat, patient_lon, exp_radius
                )
                if exp_elements:
                    elements = exp_elements
                    effective_radius = exp_radius
                    break
            except Exception:
                pass

    hospitals: list[HospitalResult] = []
    clinics: list[HospitalResult] = []

    for element in elements:
        tags = element.get("tags", {})
        is_clinic = tags.get("healthcare") == "clinic" and tags.get("amenity") != "hospital"
        result = _build_result(element, patient_lat, patient_lon, is_clinic)
        if result is None:
            continue
        if is_clinic:
            clinics.append(result)
        else:
            hospitals.append(result)

    hospitals = sorted(_deduplicate(hospitals), key=lambda h: h.distance_meters)
    clinics = sorted(_deduplicate(clinics), key=lambda c: c.distance_meters)

    if effective_radius > base_radius:
        status = HospitalSearchStatus.EXPANDED
    else:
        status = HospitalSearchStatus.OK

    return HospitalSearchResponse(
        patient_id=patient_id,
        status=status,
        search_radius_meters=base_radius,
        effective_radius_meters=effective_radius,
        origin_label=origin,
        hospitals=hospitals,
        clinics=clinics,
    )
