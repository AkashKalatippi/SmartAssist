"""
Centralized Alert Registry for SmartAssist.

Defines all supported alert types, their default severities, human-readable
descriptions, and deduplication keys.
"""

from enum import Enum
from typing import NamedTuple

from app.models.alert import AlertSeverity


class AlertType(str, Enum):
    # Safe zone & Geofence
    LEFT_SAFE_ZONE = "LEFT_SAFE_ZONE"
    GEOFENCE_EXIT = "GEOFENCE_EXIT"  # Backward compatibility alias
    APPROACHING_SAFE_ZONE_BOUNDARY = "APPROACHING_SAFE_ZONE_BOUNDARY"
    RETURNED_TO_SAFE_ZONE = "RETURNED_TO_SAFE_ZONE"
    SHARING_STOPPED = "SHARING_STOPPED"

    # ML & Movement Anomaly
    ABNORMAL_MOVEMENT = "ABNORMAL_MOVEMENT"
    ANOMALOUS_MOVEMENT = "ANOMALOUS_MOVEMENT"  # Backward compatibility alias
    HIGH_RISK = "HIGH_RISK"

    # Tracking & Connectivity
    LOCATION_UPDATES_STOPPED = "LOCATION_UPDATES_STOPPED"
    UPDATES_RESUMED = "UPDATES_RESUMED"

    # Device Status & Battery
    LOW_BATTERY = "LOW_BATTERY"
    CRITICAL_BATTERY = "CRITICAL_BATTERY"

    # Emergency & SOS
    SOS = "SOS"
    SOS_CANCELLED = "SOS_CANCELLED"

    # Medication
    MEDICATION_MISSED = "MEDICATION_MISSED"

    # Voice Communication
    VOICE_MESSAGE = "VOICE_MESSAGE"

    # Transit & Transport Mode
    VEHICLE_TRAVEL = "VEHICLE_TRAVEL"
    OVERSPEED = "OVERSPEED"

    # B7 Safety Check-ins, Curfew, Lost ID & Appointments
    CHECKIN_HELP_NEEDED = "CHECKIN_HELP_NEEDED"
    CHECKIN_MISSED = "CHECKIN_MISSED"
    NIGHT_CURFEW_BREACH = "NIGHT_CURFEW_BREACH"
    FOUND_PERSON_REPORT = "FOUND_PERSON_REPORT"
    APPOINTMENT_REMINDER = "APPOINTMENT_REMINDER"


class AlertMetadata(NamedTuple):
    alert_type: AlertType
    default_severity: AlertSeverity
    title: str
    description_template: str


ALERT_DEFINITIONS: dict[str, AlertMetadata] = {
    AlertType.LEFT_SAFE_ZONE.value: AlertMetadata(
        alert_type=AlertType.LEFT_SAFE_ZONE,
        default_severity=AlertSeverity.HIGH,
        title="Patient Left Safe Zone",
        description_template="Patient's latest location is outside all active safe zones.",
    ),
    AlertType.GEOFENCE_EXIT.value: AlertMetadata(
        alert_type=AlertType.GEOFENCE_EXIT,
        default_severity=AlertSeverity.HIGH,
        title="Geofence Exit Detected",
        description_template="Patient's latest location is outside all active safe zones.",
    ),
    AlertType.APPROACHING_SAFE_ZONE_BOUNDARY.value: AlertMetadata(
        alert_type=AlertType.APPROACHING_SAFE_ZONE_BOUNDARY,
        default_severity=AlertSeverity.MEDIUM,
        title="Approaching Safe Zone Boundary",
        description_template="Patient has moved near the outer boundary of their assigned safe zone.",
    ),
    AlertType.RETURNED_TO_SAFE_ZONE.value: AlertMetadata(
        alert_type=AlertType.RETURNED_TO_SAFE_ZONE,
        default_severity=AlertSeverity.LOW,
        title="Returned to Safe Zone",
        description_template="Patient has returned safely inside their assigned safe zone.",
    ),
    AlertType.SHARING_STOPPED.value: AlertMetadata(
        alert_type=AlertType.SHARING_STOPPED,
        default_severity=AlertSeverity.HIGH,
        title="Location Sharing Paused",
        description_template="Patient stopped live location sharing from their device.",
    ),
    AlertType.ABNORMAL_MOVEMENT.value: AlertMetadata(
        alert_type=AlertType.ABNORMAL_MOVEMENT,
        default_severity=AlertSeverity.MEDIUM,
        title="Abnormal Movement Detected",
        description_template="Recent movement was flagged as statistically unusual compared with this patient's own history.",
    ),
    AlertType.ANOMALOUS_MOVEMENT.value: AlertMetadata(
        alert_type=AlertType.ANOMALOUS_MOVEMENT,
        default_severity=AlertSeverity.MEDIUM,
        title="Anomalous Movement Detected",
        description_template="Recent movement was flagged as statistically unusual compared with this patient's own history.",
    ),
    AlertType.HIGH_RISK.value: AlertMetadata(
        alert_type=AlertType.HIGH_RISK,
        default_severity=AlertSeverity.HIGH,
        title="High Overall Risk Detected",
        description_template="Combined technical risk signals reached the HIGH threshold.",
    ),
    AlertType.LOCATION_UPDATES_STOPPED.value: AlertMetadata(
        alert_type=AlertType.LOCATION_UPDATES_STOPPED,
        default_severity=AlertSeverity.HIGH,
        title="Location Updates Stopped",
        description_template="No location updates received for over 5 minutes.",
    ),
    AlertType.UPDATES_RESUMED.value: AlertMetadata(
        alert_type=AlertType.UPDATES_RESUMED,
        default_severity=AlertSeverity.LOW,
        title="Location Updates Resumed",
        description_template="Patient device resumed sending regular location updates.",
    ),
    AlertType.LOW_BATTERY.value: AlertMetadata(
        alert_type=AlertType.LOW_BATTERY,
        default_severity=AlertSeverity.MEDIUM,
        title="Patient Device Battery Low",
        description_template="Patient device battery level dropped below 20%.",
    ),
    AlertType.CRITICAL_BATTERY.value: AlertMetadata(
        alert_type=AlertType.CRITICAL_BATTERY,
        default_severity=AlertSeverity.CRITICAL,
        title="Patient Device Battery Critical",
        description_template="Patient device battery level dropped below 10%.",
    ),
    AlertType.SOS.value: AlertMetadata(
        alert_type=AlertType.SOS,
        default_severity=AlertSeverity.CRITICAL,
        title="EMERGENCY: Patient Triggered SOS",
        description_template="Patient has initiated an emergency assistance alert.",
    ),
    AlertType.SOS_CANCELLED.value: AlertMetadata(
        alert_type=AlertType.SOS_CANCELLED,
        default_severity=AlertSeverity.LOW,
        title="SOS Alert Cancelled by Patient",
        description_template="The patient cancelled the SOS alert within the cancellation window.",
    ),
    AlertType.MEDICATION_MISSED.value: AlertMetadata(
        alert_type=AlertType.MEDICATION_MISSED,
        default_severity=AlertSeverity.MEDIUM,
        title="Scheduled Medication Missed",
        description_template="A scheduled medication dose was not confirmed within the allowed time window.",
    ),
    AlertType.VOICE_MESSAGE.value: AlertMetadata(
        alert_type=AlertType.VOICE_MESSAGE,
        default_severity=AlertSeverity.LOW,
        title="New Voice Note from Patient",
        description_template="Patient has recorded and sent a new voice message.",
    ),
    AlertType.VEHICLE_TRAVEL.value: AlertMetadata(
        alert_type=AlertType.VEHICLE_TRAVEL,
        default_severity=AlertSeverity.HIGH,
        title="Vehicle Transit Detected",
        description_template="Patient detected moving in a motorized vehicle/bus without caregiver assistance.",
    ),
    AlertType.OVERSPEED.value: AlertMetadata(
        alert_type=AlertType.OVERSPEED,
        default_severity=AlertSeverity.CRITICAL,
        title="Excessive Speed Detected",
        description_template="Patient speed exceeded safe threshold.",
    ),
    AlertType.CHECKIN_HELP_NEEDED.value: AlertMetadata(
        alert_type=AlertType.CHECKIN_HELP_NEEDED,
        default_severity=AlertSeverity.HIGH,
        title="Patient Requested Check-in Help",
        description_template="Patient responded 'Need Help' to an Are-You-OK check-in.",
    ),
    AlertType.CHECKIN_MISSED.value: AlertMetadata(
        alert_type=AlertType.CHECKIN_MISSED,
        default_severity=AlertSeverity.MEDIUM,
        title="Check-In Response Overdue",
        description_template="Patient did not respond to a scheduled check-in prompt.",
    ),
    AlertType.NIGHT_CURFEW_BREACH.value: AlertMetadata(
        alert_type=AlertType.NIGHT_CURFEW_BREACH,
        default_severity=AlertSeverity.CRITICAL,
        title="Night Curfew Safe-Area Alert",
        description_template="Patient detected outside active safe zones during configured curfew hours.",
    ),
    AlertType.FOUND_PERSON_REPORT.value: AlertMetadata(
        alert_type=AlertType.FOUND_PERSON_REPORT,
        default_severity=AlertSeverity.HIGH,
        title="Lost ID Card Finder Report",
        description_template="Someone scanned the patient's Lost-ID card and submitted a found report.",
    ),
    AlertType.APPOINTMENT_REMINDER.value: AlertMetadata(
        alert_type=AlertType.APPOINTMENT_REMINDER,
        default_severity=AlertSeverity.LOW,
        title="Upcoming Appointment Reminder",
        description_template="An upcoming scheduled appointment reminder window has arrived.",
    ),
}


def get_alert_metadata(alert_type: str) -> AlertMetadata:
    return ALERT_DEFINITIONS.get(
        alert_type,
        AlertMetadata(
            alert_type=AlertType(alert_type) if alert_type in AlertType._value2member_map_ else AlertType.HIGH_RISK,
            default_severity=AlertSeverity.MEDIUM,
            title="System Alert",
            description_template="A patient safety condition was reported.",
        ),
    )

