"""
Deterministic synthetic GPS trajectory generator for ML benchmarking.

All data produced here is COMPUTER-GENERATED with fixed random seeds.
It is NOT real patient data and cannot serve as medical evidence.
The generator is designed to stress-test the ML pipeline with
realistic patterns and labelled anomalous events.

Trajectory structure (around Bangalore, India by default):
  - 3 "known places": home, park, shop (true cluster centres)
  - Normal daily routine: move between places with GPS noise (5-30m)
  - Low-speed / stationary periods at each place (dwell time)
  - Accuracy values 5-50m (typical consumer GPS)

Injected labelled events (see LABEL_* constants):
  (a) WANDERING_LOOP    - loops far from known places
  (b) LONG_DEPARTURE    - straight-line long-distance exit (>3km)
  (c) NIGHT_OUTSIDE     - movement 23:00-05:00 away from home
  (d) GPS_GLITCH        - teleport/GPS glitch (should NOT be flagged
                          as wandering; filtered by preprocessing)
  (e) STATIONARY_DRIFT  - low-accuracy drift while stationary
                          (should NOT be flagged as wandering)
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Literal

import numpy as np

# ── Label constants ────────────────────────────────────────────────────────────
LABEL_NORMAL = "NORMAL"
LABEL_WANDERING = "WANDERING"       # (a) loops far from known places
LABEL_LONG_DEPARTURE = "DEPARTURE"  # (b) long straight-line exit
LABEL_NIGHT_OUTSIDE = "NIGHT"       # (c) night-time outside movement
LABEL_GPS_GLITCH = "GLITCH"         # (d) teleport / GPS glitch
LABEL_STATIONARY_DRIFT = "DRIFT"    # (e) low-accuracy stationary drift

# Labels that represent TRUE anomalies the system SHOULD flag
TRUE_ANOMALY_LABELS = {LABEL_WANDERING, LABEL_LONG_DEPARTURE, LABEL_NIGHT_OUTSIDE}
# Labels that represent noise the system MUST NOT flag as anomalies
NOISE_LABELS = {LABEL_GPS_GLITCH, LABEL_STATIONARY_DRIFT}

# ── Known-place definitions (Bangalore, India) ──────────────────────────────
KNOWN_PLACES = {
    "home":  (12.9716, 77.5946),   # central lat/lon
    "park":  (12.9780, 77.6010),   # ~900m NE
    "shop":  (12.9650, 77.5880),   # ~900m SW
}

# ── GPS noise helpers ──────────────────────────────────────────────────────────
_EARTH_RADIUS_M = 6_371_000.0


def _offset_point(lat: float, lon: float, north_m: float, east_m: float) -> tuple[float, float]:
    """Move lat/lon by (north_m, east_m) metres (equirectangular approximation)."""
    dlat = north_m / _EARTH_RADIUS_M
    dlon = east_m / (_EARTH_RADIUS_M * math.cos(math.radians(lat)))
    return lat + math.degrees(dlat), lon + math.degrees(dlon)


def _add_gps_noise(
    rng: random.Random,
    lat: float,
    lon: float,
    noise_m: float = 15.0,
) -> tuple[float, float, float]:
    """
    Add isotropic Gaussian GPS noise. Returns (lat, lon, accuracy_m).
    accuracy is sampled from [noise_m/2, noise_m*2] to simulate real
    values reported by devices.
    """
    north = rng.gauss(0, noise_m)
    east = rng.gauss(0, noise_m)
    accuracy = rng.uniform(noise_m / 2, noise_m * 2)
    nlat, nlon = _offset_point(lat, lon, north, east)
    return nlat, nlon, round(accuracy, 1)


# ── Point dataclass ────────────────────────────────────────────────────────────
@dataclass
class SyntheticPoint:
    timestamp: datetime
    latitude: float
    longitude: float
    accuracy: float           # metres
    speed: float              # m/s
    heading: float            # degrees 0-360
    label: str                # LABEL_* constant
    place: str | None         # "home", "park", "shop", or None
    # For evaluation: True if this point should be detected as an anomaly
    is_true_anomaly: bool = field(init=False)
    # True if this point should be filtered out by preprocessing (glitch/drift)
    should_be_filtered: bool = field(init=False)

    def __post_init__(self) -> None:
        self.is_true_anomaly = self.label in TRUE_ANOMALY_LABELS
        self.should_be_filtered = self.label in NOISE_LABELS


# ── Generator ─────────────────────────────────────────────────────────────────
def generate_trajectory(
    *,
    seed: int = 42,
    n_days: int = 14,
    points_per_hour: int = 2,
    start: datetime | None = None,
    inject_events: bool = True,
) -> list[SyntheticPoint]:
    """
    Generate a synthetic patient trajectory.

    Parameters
    ----------
    seed          : Random seed for full reproducibility.
    n_days        : How many days of data to generate.
    points_per_hour: GPS fixes per hour (default 2 = one every 30 min).
    start         : Start datetime (UTC); defaults to n_days ago from now.
    inject_events : Whether to inject labelled anomalous events.

    Returns
    -------
    List of SyntheticPoint, chronologically ordered.

    Note: ALL data is synthetic. Fixed seeds make results deterministic.
    """
    rng = random.Random(seed)
    np_rng = np.random.default_rng(seed)

    if start is None:
        start = datetime.now(timezone.utc) - timedelta(days=n_days)
    start = start.replace(second=0, microsecond=0)

    points: list[SyntheticPoint] = []
    interval_minutes = 60 // points_per_hour
    total_points = n_days * 24 * points_per_hour

    place_names = list(KNOWN_PLACES.keys())
    place_coords = {name: KNOWN_PLACES[name] for name in place_names}

    # Day schedule: which places are visited and when (hour ranges)
    # home: 0-8 (night/morning), park: 9-11, shop: 12-14, home: 15-23
    def _place_for_hour(hour: int) -> str:
        if 9 <= hour <= 11:
            return "park"
        if 12 <= hour <= 14:
            return "shop"
        return "home"

    # Track injection events to avoid overlapping
    event_days_used: set[int] = set()
    wandering_day = rng.randint(3, n_days - 3) if inject_events else -1
    departure_day = rng.randint(3, n_days - 3) if inject_events else -1
    while departure_day == wandering_day and inject_events:
        departure_day = rng.randint(3, n_days - 3)
    night_day = rng.randint(2, n_days - 2) if inject_events else -1
    while night_day in {wandering_day, departure_day} and inject_events:
        night_day = rng.randint(2, n_days - 2)

    prev_lat, prev_lon = place_coords["home"]
    prev_heading = 0.0

    for i in range(total_points):
        ts = start + timedelta(minutes=i * interval_minutes)
        hour = ts.hour
        day_offset = i // (24 * points_per_hour)

        # ── Determine base position from schedule ──
        place_name = _place_for_hour(hour)
        base_lat, base_lon = place_coords[place_name]

        label = LABEL_NORMAL
        speed = rng.uniform(0.2, 1.5) if hour in range(8, 16) else 0.1
        noise_m = rng.uniform(5, 20)

        # ── Inject anomalous events on specific days ──

        # (a) Wandering: hours 10-14 on wandering_day, drift 2-4km from home
        if inject_events and day_offset == wandering_day and 10 <= hour <= 14:
            wander_lat, wander_lon = _offset_point(
                place_coords["home"][0],
                place_coords["home"][1],
                north_m=rng.uniform(2000, 4000) * (1 if hour < 12 else -1),
                east_m=rng.uniform(1500, 3000) * (1 if i % 2 == 0 else -1),
            )
            base_lat, base_lon = wander_lat, wander_lon
            label = LABEL_WANDERING
            speed = rng.uniform(1.0, 2.5)
            noise_m = rng.uniform(10, 25)

        # (b) Long straight-line departure: hours 9-11 on departure_day
        elif inject_events and day_offset == departure_day and 9 <= hour <= 11:
            fraction = (hour - 9) / 2.0 + rng.uniform(0, 0.4)
            dep_lat, dep_lon = _offset_point(
                place_coords["home"][0],
                place_coords["home"][1],
                north_m=5000 * fraction,
                east_m=3000 * fraction,
            )
            base_lat, base_lon = dep_lat, dep_lon
            label = LABEL_LONG_DEPARTURE
            speed = rng.uniform(2.0, 5.0)
            noise_m = rng.uniform(8, 20)

        # (c) Night-time outside movement: 23:00-04:00 on night_day
        elif inject_events and day_offset == night_day and (hour >= 23 or hour <= 4):
            night_lat, night_lon = _offset_point(
                place_coords["home"][0],
                place_coords["home"][1],
                north_m=rng.uniform(800, 2000),
                east_m=rng.uniform(500, 1500),
            )
            base_lat, base_lon = night_lat, night_lon
            label = LABEL_NIGHT_OUTSIDE
            speed = rng.uniform(0.5, 2.0)
            noise_m = rng.uniform(10, 30)

        # (d) GPS glitch: inject one glitch point per 3 days at random
        elif inject_events and i > 0 and i % (3 * 24 * points_per_hour) == (24 * points_per_hour):
            # Teleport ~50km away — should be FILTERED by preprocessing
            glitch_lat = base_lat + rng.uniform(0.3, 0.5) * rng.choice([-1, 1])
            glitch_lon = base_lon + rng.uniform(0.3, 0.5) * rng.choice([-1, 1])
            base_lat, base_lon = glitch_lat, glitch_lon
            label = LABEL_GPS_GLITCH
            speed = 200.0 / 3.6  # ~200 km/h implied speed (implausible)
            noise_m = 5.0  # glitch often shows good accuracy

        # (e) Stationary drift: low-accuracy while at home, 2x per day
        elif inject_events and place_name == "home" and hour in (7, 20) and rng.random() < 0.6:
            label = LABEL_STATIONARY_DRIFT
            speed = 0.0
            noise_m = rng.uniform(60, 100)  # poor accuracy while stationary

        # ── Compute heading from previous point ──
        dlat = base_lat - prev_lat
        dlon = base_lon - prev_lon
        if abs(dlat) > 1e-7 or abs(dlon) > 1e-7:
            heading = (math.degrees(math.atan2(dlon, dlat)) + 360) % 360
        else:
            heading = prev_heading

        lat, lon, accuracy = _add_gps_noise(rng, base_lat, base_lon, noise_m)

        points.append(SyntheticPoint(
            timestamp=ts,
            latitude=round(lat, 7),
            longitude=round(lon, 7),
            accuracy=accuracy,
            speed=round(speed, 2),
            heading=round(heading, 1),
            label=label,
            place=place_name if label == LABEL_NORMAL else None,
        ))

        prev_lat, prev_lon = base_lat, base_lon
        prev_heading = heading

    return points


def split_baseline_recent(
    points: list[SyntheticPoint],
    recent_minutes: int = 120,
) -> tuple[list[SyntheticPoint], list[SyntheticPoint]]:
    """
    Split points into baseline (history) and recent (last N minutes).
    Mirrors the Isolation Forest's baseline/recent window logic.
    """
    if not points:
        return [], []
    cutoff = points[-1].timestamp - timedelta(minutes=recent_minutes)
    baseline = [p for p in points if p.timestamp <= cutoff]
    recent = [p for p in points if p.timestamp > cutoff]
    return baseline, recent
