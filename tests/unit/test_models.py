"""
Fast, no-database checks that the SQLAlchemy models are wired up
correctly. Anything that needs a live database connection belongs in
tests/integration/test_schema.py instead.
"""

import app.models  # noqa: F401 - importing registers all models on Base.metadata
from app.db.base import Base

EXPECTED_TABLES = {
    "users",
    "patients",
    "patient_caregivers",
    "emergency_contacts",
    "locations",
    "safe_zones",
    "alerts",
    "ml_results",
    "notification_logs",
    "tracking_credentials",
    "medications",
    "medication_schedules",
    "medication_doses",
    "push_subscriptions",
    "device_tokens",
    "sos_events",
    "voice_messages",
    "user_notifications",
    "user_preferences",
    "live_share_links",
    "location_ping_requests",
    "check_ins",
    "patient_id_cards",
    "appointments",
    "caregiver_invitations",
    "audit_logs",
    "platform_settings",
    "admin_sessions",
}


def test_all_models_import_without_error():
    import app.models.alert  # noqa: F401
    import app.models.emergency_contact  # noqa: F401
    import app.models.location  # noqa: F401
    import app.models.ml_result  # noqa: F401
    import app.models.notification_log  # noqa: F401
    import app.models.patient  # noqa: F401
    import app.models.patient_caregiver  # noqa: F401
    import app.models.safe_zone  # noqa: F401
    import app.models.tracking_credential  # noqa: F401
    import app.models.user  # noqa: F401


def test_base_metadata_contains_all_expected_tables():
    assert set(Base.metadata.tables.keys()) == EXPECTED_TABLES


def test_patient_caregiver_relationships_are_configured():
    from app.models.patient import Patient
    from app.models.patient_caregiver import PatientCaregiver
    from app.models.user import User

    assert "user" in PatientCaregiver.__mapper__.relationships
    assert "patient" in PatientCaregiver.__mapper__.relationships
    assert "patient_links" in User.__mapper__.relationships
    assert "caregiver_links" in Patient.__mapper__.relationships


def test_patient_has_expected_child_relationships():
    from app.models.patient import Patient

    expected = {
        "caregiver_links",
        "emergency_contacts",
        "locations",
        "safe_zones",
        "alerts",
        "ml_results",
    }
    assert expected.issubset(set(Patient.__mapper__.relationships.keys()))


def test_alert_and_notification_log_relationship_is_configured():
    from app.models.alert import Alert
    from app.models.notification_log import NotificationLog

    assert "notification_logs" in Alert.__mapper__.relationships
    assert "alert" in NotificationLog.__mapper__.relationships
