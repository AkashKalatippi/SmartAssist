"""
Importing this package registers every model on Base.metadata. This
is the single place that lists all models — alembic/env.py imports
this package (not individual model modules) so autogenerate always
sees the full schema.
"""

from app.models.alert import Alert
from app.models.audit_log import AdminSession, AuditLog, PlatformSetting
from app.models.device_token import DeviceToken
from app.models.emergency_contact import EmergencyContact
from app.models.location import Location
from app.models.medication import Medication, MedicationDose, MedicationSchedule
from app.models.ml_result import MLResult
from app.models.notification_log import NotificationLog
from app.models.b7_features import (
    Appointment,
    CaregiverInvitation,
    CheckIn,
    LiveShareLink,
    LocationPingRequest,
    PatientIdCard,
)
from app.models.patient import Patient
from app.models.patient_caregiver import PatientCaregiver
from app.models.push_subscription import PushSubscription
from app.models.safe_zone import SafeZone
from app.models.sos_event import SOSEvent
from app.models.tracking_credential import TrackingCredential
from app.models.user import User
from app.models.user_notification import UserNotification, UserPreference
from app.models.voice_message import VoiceMessage, VoiceMessageSenderRole, VoiceMessageStatus

__all__ = [
    "AdminSession",
    "Alert",
    "Appointment",
    "AuditLog",
    "CaregiverInvitation",
    "CheckIn",
    "DeviceToken",
    "EmergencyContact",
    "LiveShareLink",
    "Location",
    "LocationPingRequest",
    "Medication",
    "MedicationDose",
    "MedicationSchedule",
    "MLResult",
    "NotificationLog",
    "Patient",
    "PatientCaregiver",
    "PatientIdCard",
    "PlatformSetting",
    "PushSubscription",
    "SafeZone",
    "SOSEvent",
    "TrackingCredential",
    "User",
    "UserNotification",
    "UserPreference",
    "VoiceMessage",
    "VoiceMessageSenderRole",
    "VoiceMessageStatus",
]
