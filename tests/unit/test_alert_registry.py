"""
Unit tests for the Alert Registry and Alert state machine.
"""

import pytest

from app.core.alert_registry import ALERT_DEFINITIONS, AlertType, get_alert_metadata
from app.models.alert import AlertSeverity, AlertStatus
from app.schemas.alert import is_allowed_alert_status_transition


def test_all_standard_alert_types_defined():
    expected_types = [
        "LEFT_SAFE_ZONE",
        "GEOFENCE_EXIT",
        "ABNORMAL_MOVEMENT",
        "ANOMALOUS_MOVEMENT",
        "HIGH_RISK",
        "LOCATION_UPDATES_STOPPED",
        "UPDATES_RESUMED",
        "LOW_BATTERY",
        "CRITICAL_BATTERY",
        "SOS",
        "SOS_CANCELLED",
        "MEDICATION_MISSED",
    ]
    for alert_type in expected_types:
        assert alert_type in ALERT_DEFINITIONS, f"Missing definition for {alert_type}"
        meta = get_alert_metadata(alert_type)
        assert meta.title
        assert meta.default_severity in AlertSeverity


def test_sos_and_critical_battery_have_critical_severity():
    sos_meta = get_alert_metadata(AlertType.SOS.value)
    assert sos_meta.default_severity == AlertSeverity.CRITICAL

    crit_battery = get_alert_metadata(AlertType.CRITICAL_BATTERY.value)
    assert crit_battery.default_severity == AlertSeverity.CRITICAL


def test_allowed_alert_status_transitions():
    # Forward transitions from ACTIVE
    assert is_allowed_alert_status_transition(AlertStatus.ACTIVE, AlertStatus.ACKNOWLEDGED) is True
    assert is_allowed_alert_status_transition(AlertStatus.ACTIVE, AlertStatus.RESOLVED) is True
    assert is_allowed_alert_status_transition(AlertStatus.ACTIVE, AlertStatus.ACTIVE) is False

    # Forward transitions from ACKNOWLEDGED
    assert is_allowed_alert_status_transition(AlertStatus.ACKNOWLEDGED, AlertStatus.RESOLVED) is True
    assert is_allowed_alert_status_transition(AlertStatus.ACKNOWLEDGED, AlertStatus.ACTIVE) is False

    # Terminal state: RESOLVED cannot transition anywhere
    assert is_allowed_alert_status_transition(AlertStatus.RESOLVED, AlertStatus.ACTIVE) is False
    assert is_allowed_alert_status_transition(AlertStatus.RESOLVED, AlertStatus.ACKNOWLEDGED) is False
    assert is_allowed_alert_status_transition(AlertStatus.RESOLVED, AlertStatus.RESOLVED) is False

