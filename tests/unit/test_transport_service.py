"""
Unit tests for transport mode classification, velocity smoothing, and alert evaluation (T12).
"""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.alert_registry import AlertType
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.location import Location
from app.services import transport_service


def test_classify_transport_mode_bands():
    assert transport_service.classify_transport_mode(0.0) == "STATIONARY"
    assert transport_service.classify_transport_mode(0.4) == "STATIONARY"
    assert transport_service.classify_transport_mode(0.5) == "WALKING"
    assert transport_service.classify_transport_mode(4.5) == "WALKING"
    assert transport_service.classify_transport_mode(5.9) == "WALKING"
    assert transport_service.classify_transport_mode(6.0) == "RUNNING"
    assert transport_service.classify_transport_mode(14.9) == "RUNNING"
    assert transport_service.classify_transport_mode(15.0) == "BIKE_OR_TWO_WHEELER"
    assert transport_service.classify_transport_mode(29.9) == "BIKE_OR_TWO_WHEELER"
    assert transport_service.classify_transport_mode(30.0) == "CAR_OR_BUS"
    assert transport_service.classify_transport_mode(65.0) == "CAR_OR_BUS"
    assert transport_service.classify_transport_mode(100.0) == "CAR_OR_BUS"
    assert transport_service.classify_transport_mode(100.1) == "TRAIN_OR_FAST"
    assert transport_service.classify_transport_mode(140.0) == "TRAIN_OR_FAST"


def test_rolling_median_filter():
    assert transport_service.rolling_median_filter([]) == 0.0
    assert transport_service.rolling_median_filter([5.0]) == 5.0
    # Jitter spike rejection with 3-element window
    assert transport_service.rolling_median_filter([1.5, 25.0, 1.8], window_size=3) == 1.8
    # Window takes last 3
    assert transport_service.rolling_median_filter([1.0, 1.2, 50.0, 1.4], window_size=3) == 1.4


def test_compute_point_speed_mps_and_glitch_rejection():
    t0 = datetime(2026, 11, 20, 12, 0, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(seconds=10)

    # Walk 14 meters in 10 seconds = 1.4 m/s (5.04 km/h)
    loc1 = Location(
        id=uuid.uuid4(),
        patient_id=uuid.uuid4(),
        latitude=12.971600,
        longitude=77.594600,
        accuracy=5.0,
        timestamp=t0,
    )
    # Approx 0.0001 deg lat is ~11.1 meters
    loc2 = Location(
        id=uuid.uuid4(),
        patient_id=uuid.uuid4(),
        latitude=12.971700,
        longitude=77.594600,
        accuracy=5.0,
        timestamp=t1,
    )
    speed = transport_service.compute_point_speed_mps(loc1, loc2)
    assert speed is not None
    assert 1.0 <= speed <= 1.5

    # Teleport glitch: 1000 meters in 10 seconds = 100 m/s with poor accuracy (>50m)
    loc_glitch = Location(
        id=uuid.uuid4(),
        patient_id=uuid.uuid4(),
        latitude=12.980600,
        longitude=77.594600,
        accuracy=80.0,  # poor accuracy
        timestamp=t1,
    )
    glitch_speed = transport_service.compute_point_speed_mps(loc1, loc_glitch)
    assert glitch_speed is None

    # Too small dt (< 1s)
    loc_subsecond = Location(
        id=uuid.uuid4(),
        patient_id=uuid.uuid4(),
        latitude=12.971610,
        longitude=77.594600,
        accuracy=5.0,
        timestamp=t0 + timedelta(milliseconds=500),
    )
    assert transport_service.compute_point_speed_mps(loc1, loc_subsecond) is None


@pytest.mark.asyncio
async def test_evaluate_transport_alerts_vehicle_travel():
    patient_id = uuid.uuid4()
    t0 = datetime.now(timezone.utc) - timedelta(seconds=60)
    t1 = t0 + timedelta(seconds=20)
    t2 = t1 + timedelta(seconds=20)

    # 3 points moving at ~40 km/h (11.1 m/s -> ~222 meters per 20 seconds)
    loc1 = Location(
        id=uuid.uuid4(),
        patient_id=patient_id,
        latitude=12.971600,
        longitude=77.594600,
        accuracy=5.0,
        speed=11.1,
        timestamp=t0,
    )
    loc2 = Location(
        id=uuid.uuid4(),
        patient_id=patient_id,
        latitude=12.973600,
        longitude=77.594600,
        accuracy=5.0,
        speed=11.1,
        timestamp=t1,
    )
    loc3 = Location(
        id=uuid.uuid4(),
        patient_id=patient_id,
        latitude=12.975600,
        longitude=77.594600,
        accuracy=5.0,
        speed=11.1,
        timestamp=t2,
    )

    mock_db = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [loc3, loc2, loc1]
    mock_db.execute = AsyncMock(return_value=mock_result)

    with patch("app.services.alert_service.get_active_alert", new_callable=AsyncMock, return_value=None), \
         patch("app.services.alert_service.create_alert", new_callable=AsyncMock) as mock_create_alert, \
         patch("app.services.notification_service.notify_caregivers_of_alert", new_callable=AsyncMock) as mock_notify:

        mode, speed_kmh = await transport_service.evaluate_transport_alerts(mock_db, patient_id, loc3)

        assert mode == "CAR_OR_BUS"
        assert speed_kmh > 25.0
        mock_create_alert.assert_called_once()
        assert mock_create_alert.call_args[1]["alert_type"] == AlertType.VEHICLE_TRAVEL.value
        assert mock_create_alert.call_args[1]["severity"] == AlertSeverity.HIGH
        mock_notify.assert_called_once()


@pytest.mark.asyncio
async def test_evaluate_transport_alerts_overspeed():
    patient_id = uuid.uuid4()
    t0 = datetime.now(timezone.utc) - timedelta(seconds=40)
    t1 = t0 + timedelta(seconds=20)

    # Moving at 90 km/h (25 m/s -> 500 meters in 20 seconds)
    loc1 = Location(
        id=uuid.uuid4(),
        patient_id=patient_id,
        latitude=12.971600,
        longitude=77.594600,
        accuracy=5.0,
        speed=25.0,
        timestamp=t0,
    )
    loc2 = Location(
        id=uuid.uuid4(),
        patient_id=patient_id,
        latitude=12.976100,
        longitude=77.594600,
        accuracy=5.0,
        speed=25.0,
        timestamp=t1,
    )

    mock_db = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [loc2, loc1]
    mock_db.execute = AsyncMock(return_value=mock_result)

    with patch("app.services.alert_service.get_active_alert", new_callable=AsyncMock, return_value=None), \
         patch("app.services.alert_service.create_alert", new_callable=AsyncMock) as mock_create_alert, \
         patch("app.services.notification_service.notify_caregivers_of_alert", new_callable=AsyncMock) as mock_notify:

        mode, speed_kmh = await transport_service.evaluate_transport_alerts(mock_db, patient_id, loc2)

        assert mode in ("CAR_OR_BUS", "TRAIN_OR_FAST")
        assert speed_kmh > 80.0
        mock_create_alert.assert_called()
        # Should have created overspeed alert
        alert_types = [call[1]["alert_type"] for call in mock_create_alert.call_args_list]
        assert AlertType.OVERSPEED.value in alert_types


def test_compute_trail_transport_modes():
    t0 = datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc)
    locs = [
        Location(id=uuid.uuid4(), latitude=12.9710, longitude=77.5940, speed=1.0, timestamp=t0),
        Location(id=uuid.uuid4(), latitude=12.9711, longitude=77.5940, speed=1.2, timestamp=t0 + timedelta(seconds=10)),
        Location(id=uuid.uuid4(), latitude=12.9712, longitude=77.5940, speed=1.1, timestamp=t0 + timedelta(seconds=20)),
    ]
    trail = transport_service.compute_trail_transport_modes(locs)
    assert len(trail) == 3
    for _loc, mode, speed_kmh in trail:
        assert mode == "WALKING"
        assert speed_kmh < 6.0
