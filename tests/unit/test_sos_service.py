"""
Unit tests for SOS emergency service.
"""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.alert import AlertSeverity, AlertStatus
from app.models.sos_event import SOSEvent
from app.services import sos_service


@pytest.mark.anyio
async def test_trigger_sos_creates_event_and_critical_alert():
    patient_id = uuid.uuid4()
    mock_db = MagicMock()
    mock_db.add = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.refresh = AsyncMock()
    mock_db.flush = AsyncMock()

    mock_alert = MagicMock()
    mock_alert.id = uuid.uuid4()

    with patch("app.services.sos_service.alert_service.create_alert", new=AsyncMock(return_value=mock_alert)) as mock_create_alert, \
         patch("app.services.sos_service.notification_service.notify_caregivers_of_alert", new=AsyncMock()) as mock_notify:

        event = await sos_service.trigger_sos(mock_db, patient_id, latitude=12.9716, longitude=77.5946)

        assert event.patient_id == patient_id
        assert event.status == "active"
        assert event.latitude == 12.9716
        assert event.longitude == 77.5946
        assert event.cancel_deadline is not None
        mock_db.add.assert_called_once()
        mock_create_alert.assert_called_once()
        _, kwargs = mock_create_alert.call_args
        assert kwargs["alert_type"] == "SOS"
        assert kwargs["severity"] == AlertSeverity.CRITICAL
        mock_notify.assert_called_once()


@pytest.mark.anyio
async def test_cancel_sos_within_window_succeeds():
    patient_id = uuid.uuid4()
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.refresh = AsyncMock()
    mock_db.flush = AsyncMock()

    now = datetime.now(timezone.utc)
    event = SOSEvent(
        id=uuid.uuid4(),
        patient_id=patient_id,
        status="active",
        triggered_at=now,
        cancel_deadline=now + timedelta(seconds=10),
    )

    mock_active_alert = MagicMock()
    mock_active_alert.status = AlertStatus.ACTIVE
    mock_cancel_alert = MagicMock()

    with patch("app.services.sos_service.alert_service.get_active_alert", new=AsyncMock(return_value=mock_active_alert)), \
         patch("app.services.sos_service.alert_service.create_alert", new=AsyncMock(return_value=mock_cancel_alert)) as mock_create, \
         patch("app.services.sos_service.notification_service.notify_caregivers_of_alert", new=AsyncMock()):

        cancelled = await sos_service.cancel_sos(mock_db, event)

        assert cancelled is not None
        assert cancelled.status == "cancelled"
        assert cancelled.cancelled_at is not None
        assert mock_active_alert.status == AlertStatus.RESOLVED
        mock_create.assert_called_once()
        _, kwargs = mock_create.call_args
        assert kwargs["alert_type"] == "SOS_CANCELLED"
        assert kwargs["severity"] == AlertSeverity.LOW


@pytest.mark.anyio
async def test_cancel_sos_after_dispatch_succeeds_and_resolves_alert():
    """
    T7 Requirement: 'I'm OK - cancel SOS' after dispatch works, notifies
    caregivers, resolves the SOS alert, and commits to the DB.
    """
    patient_id = uuid.uuid4()
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.refresh = AsyncMock()

    now = datetime.now(timezone.utc)
    # Event triggered 30 seconds ago, past the initial 10s deadline
    event = SOSEvent(
        id=uuid.uuid4(),
        patient_id=patient_id,
        status="active",
        triggered_at=now - timedelta(seconds=30),
        cancel_deadline=now - timedelta(seconds=20),
    )

    mock_active_alert = MagicMock()
    mock_active_alert.status = AlertStatus.ACTIVE
    mock_cancel_alert = MagicMock()

    with patch("app.services.sos_service.alert_service.get_active_alert", new=AsyncMock(return_value=mock_active_alert)), \
         patch("app.services.sos_service.alert_service.create_alert", new=AsyncMock(return_value=mock_cancel_alert)) as mock_create, \
         patch("app.services.sos_service.notification_service.notify_caregivers_of_alert", new=AsyncMock()) as mock_notify:

        cancelled = await sos_service.cancel_sos(
            mock_db,
            event,
            reason="Patient confirmed they are OK: cancelled SOS emergency.",
        )

        assert cancelled is not None
        assert cancelled.status == "cancelled"
        assert cancelled.cancelled_at is not None
        assert mock_active_alert.status == AlertStatus.RESOLVED
        mock_create.assert_called_once()
        _, kwargs = mock_create.call_args
        assert kwargs["alert_type"] == "SOS_CANCELLED"
        assert kwargs["severity"] == AlertSeverity.LOW
        mock_notify.assert_called_once()
        mock_db.commit.assert_called_once()


@pytest.mark.anyio
async def test_resolve_sos_by_caregiver():
    patient_id = uuid.uuid4()
    mock_db = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.refresh = AsyncMock()

    now = datetime.now(timezone.utc)
    event = SOSEvent(
        id=uuid.uuid4(),
        patient_id=patient_id,
        status="active",
        triggered_at=now,
    )

    mock_active_alert = MagicMock()
    mock_active_alert.status = AlertStatus.ACTIVE

    with patch("app.services.sos_service.alert_service.get_active_alert", new=AsyncMock(return_value=mock_active_alert)):
        resolved = await sos_service.resolve_sos(mock_db, event)

        assert resolved.status == "resolved"
        assert resolved.resolved_at is not None
        assert mock_active_alert.status == AlertStatus.RESOLVED
