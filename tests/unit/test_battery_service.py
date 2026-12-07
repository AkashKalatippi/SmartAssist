"""
Unit tests for battery_service: alert creation logic,
hysteresis (clear above 25%), charging suppression, and stale-battery notification.
"""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.location import Location
from app.services.battery_service import (
    ALERT_CRITICAL_BATTERY,
    ALERT_LOW_BATTERY,
    _BATTERY_CLEAR_PERCENT,
    _battery_percent,
    evaluate_battery_alerts,
)
from app.services.scheduler_service import check_location_updates_stopped


# ── Pure helper tests ───────────────────────────────────────────────────────

def test_battery_percent_converts_fraction():
    assert _battery_percent(Decimal("0.15")) == pytest.approx(15.0)


def test_battery_percent_full():
    assert _battery_percent(Decimal("1.0")) == pytest.approx(100.0)


def test_battery_percent_zero():
    assert _battery_percent(Decimal("0.0")) == pytest.approx(0.0)


def test_battery_percent_none_returns_none():
    assert _battery_percent(None) is None


def test_clear_threshold_is_above_low():
    """Clear threshold (25%) must be above low threshold (20%) for hysteresis."""
    from app.core.config import settings
    assert _BATTERY_CLEAR_PERCENT > settings.battery_low_percent


def test_low_threshold_above_critical():
    from app.core.config import settings
    assert settings.battery_low_percent > settings.battery_critical_percent


def test_alert_type_constants_are_strings():
    assert isinstance(ALERT_LOW_BATTERY, str)
    assert isinstance(ALERT_CRITICAL_BATTERY, str)
    assert ALERT_LOW_BATTERY != ALERT_CRITICAL_BATTERY


# ── Threshold & Hysteresis Async Tests ──────────────────────────────────────

@pytest.mark.anyio
async def test_low_battery_alert_triggered_below_20_percent():
    patient_id = uuid.uuid4()
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()

    loc = Location(
        id=uuid.uuid4(),
        patient_id=patient_id,
        latitude=Decimal("12.9716"),
        longitude=Decimal("77.5946"),
        battery_level=Decimal("0.18"),
        is_charging=False,
        timestamp=datetime.now(timezone.utc),
    )

    with patch("app.services.battery_service.alert_service.get_active_alert", new=AsyncMock(return_value=None)), \
         patch("app.services.battery_service.alert_service.create_alert", new=AsyncMock()) as mock_create, \
         patch("app.services.battery_service.notification_service.notify_caregivers_of_alert", new=AsyncMock()) as mock_notify:

        await evaluate_battery_alerts(mock_db, patient_id, loc)

        mock_create.assert_called_once()
        _, kwargs = mock_create.call_args
        assert kwargs["alert_type"] == ALERT_LOW_BATTERY
        assert kwargs["severity"] == AlertSeverity.MEDIUM
        assert "18%" in kwargs["reason"]
        mock_notify.assert_called_once()


@pytest.mark.anyio
async def test_critical_battery_alert_triggered_below_10_percent():
    patient_id = uuid.uuid4()
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()

    loc = Location(
        id=uuid.uuid4(),
        patient_id=patient_id,
        latitude=Decimal("12.9716"),
        longitude=Decimal("77.5946"),
        battery_level=Decimal("0.08"),
        is_charging=False,
        timestamp=datetime.now(timezone.utc),
    )

    with patch("app.services.battery_service.alert_service.get_active_alert", new=AsyncMock(return_value=None)), \
         patch("app.services.battery_service._resolve_battery_alert", new=AsyncMock()) as mock_resolve, \
         patch("app.services.battery_service.alert_service.create_alert", new=AsyncMock()) as mock_create, \
         patch("app.services.battery_service.notification_service.notify_caregivers_of_alert", new=AsyncMock()) as mock_notify:

        await evaluate_battery_alerts(mock_db, patient_id, loc)

        # Resolves any lower-severity alert first
        mock_resolve.assert_called_with(mock_db, patient_id, ALERT_LOW_BATTERY)
        mock_create.assert_called_once()
        _, kwargs = mock_create.call_args
        assert kwargs["alert_type"] == ALERT_CRITICAL_BATTERY
        assert kwargs["severity"] == AlertSeverity.CRITICAL
        assert "8%" in kwargs["reason"]
        mock_notify.assert_called_once()


@pytest.mark.anyio
async def test_hysteresis_charging_clears_alerts():
    patient_id = uuid.uuid4()
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()

    # Even with 8% battery, charging should clear alerts
    loc = Location(
        id=uuid.uuid4(),
        patient_id=patient_id,
        latitude=Decimal("12.9716"),
        longitude=Decimal("77.5946"),
        battery_level=Decimal("0.08"),
        is_charging=True,
        timestamp=datetime.now(timezone.utc),
    )

    with patch("app.services.battery_service._resolve_battery_alert", new=AsyncMock()) as mock_resolve, \
         patch("app.services.battery_service.alert_service.create_alert", new=AsyncMock()) as mock_create:

        await evaluate_battery_alerts(mock_db, patient_id, loc)

        mock_create.assert_not_called()
        assert mock_resolve.call_count == 2
        mock_resolve.assert_any_call(mock_db, patient_id, ALERT_CRITICAL_BATTERY)
        mock_resolve.assert_any_call(mock_db, patient_id, ALERT_LOW_BATTERY)


@pytest.mark.anyio
async def test_hysteresis_rise_above_25_percent_clears_alerts():
    patient_id = uuid.uuid4()
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()

    # Battery rises to 26% (above _BATTERY_CLEAR_PERCENT of 25%)
    loc = Location(
        id=uuid.uuid4(),
        patient_id=patient_id,
        latitude=Decimal("12.9716"),
        longitude=Decimal("77.5946"),
        battery_level=Decimal("0.26"),
        is_charging=False,
        timestamp=datetime.now(timezone.utc),
    )

    with patch("app.services.battery_service._resolve_battery_alert", new=AsyncMock()) as mock_resolve, \
         patch("app.services.battery_service.alert_service.create_alert", new=AsyncMock()) as mock_create:

        await evaluate_battery_alerts(mock_db, patient_id, loc)

        mock_create.assert_not_called()
        assert mock_resolve.call_count == 2
        mock_resolve.assert_any_call(mock_db, patient_id, ALERT_CRITICAL_BATTERY)
        mock_resolve.assert_any_call(mock_db, patient_id, ALERT_LOW_BATTERY)


@pytest.mark.anyio
async def test_stale_battery_notification_in_scheduler():
    """
    T8 Requirement: if battery reporting drops off while location is stale,
    notify 'Location updates stopped, last battery was N%'.
    """
    patient_id = uuid.uuid4()
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()

    now = datetime.now(timezone.utc)
    stale_time = now - timedelta(minutes=15)
    stale_loc = Location(
        id=uuid.uuid4(),
        patient_id=patient_id,
        latitude=Decimal("12.9716"),
        longitude=Decimal("77.5946"),
        battery_level=Decimal("0.42"),
        timestamp=stale_time,
    )

    mock_db_result = MagicMock()
    mock_db_result.scalar_one_or_none.return_value = stale_loc
    mock_db.execute = AsyncMock(return_value=mock_db_result)

    with patch("app.services.scheduler_service.alert_service.get_active_alert", new=AsyncMock(return_value=None)), \
         patch("app.services.scheduler_service.alert_service.create_alert", new=AsyncMock()) as mock_create, \
         patch("app.services.scheduler_service.notification_service.notify_caregivers_of_alert", new=AsyncMock()) as mock_notify:

        flagged = await check_location_updates_stopped(mock_db, [patient_id])

        assert flagged == 1
        mock_create.assert_called_once()
        _, kwargs = mock_create.call_args
        assert kwargs["alert_type"] == "LOCATION_UPDATES_STOPPED"
        assert "Last battery was 42%" in kwargs["reason"]

        mock_notify.assert_called_once()
        _, notify_kwargs = mock_notify.call_args
        assert notify_kwargs["message"] == "Location updates stopped, last battery was 42%"
