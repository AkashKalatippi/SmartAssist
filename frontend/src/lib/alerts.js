/**
 * Unified Alert Types, Statuses, and Utilities for SmartAssist Frontend.
 * Keeps strict parity with backend app/core/alert_registry.py and includes aliases.
 */

export const AlertType = {
  // Safe zone & Geofence
  LEFT_SAFE_ZONE: 'LEFT_SAFE_ZONE',
  GEOFENCE_EXIT: 'GEOFENCE_EXIT', // Alias for backward compatibility
  APPROACHING_SAFE_ZONE_BOUNDARY: 'APPROACHING_SAFE_ZONE_BOUNDARY',
  RETURNED_TO_SAFE_ZONE: 'RETURNED_TO_SAFE_ZONE',
  SHARING_STOPPED: 'SHARING_STOPPED',

  // Movement & ML
  ABNORMAL_MOVEMENT: 'ABNORMAL_MOVEMENT',
  ANOMALOUS_MOVEMENT: 'ANOMALOUS_MOVEMENT', // Alias
  HIGH_RISK: 'HIGH_RISK',

  // Tracking & Connectivity
  LOCATION_UPDATES_STOPPED: 'LOCATION_UPDATES_STOPPED',
  UPDATES_RESUMED: 'UPDATES_RESUMED',

  // Device Status & Battery
  LOW_BATTERY: 'LOW_BATTERY',
  CRITICAL_BATTERY: 'CRITICAL_BATTERY',

  // Emergency & Distress
  SOS: 'SOS',
  SOS_CANCELLED: 'SOS_CANCELLED',

  // Medications
  MEDICATION_MISSED: 'MEDICATION_MISSED',

  // Transport & Vehicle
  VEHICLE_TRAVEL: 'VEHICLE_TRAVEL',
  OVERSPEED: 'OVERSPEED',
}

export const AlertSeverity = {
  LOW: 'LOW',
  MEDIUM: 'MEDIUM',
  HIGH: 'HIGH',
  CRITICAL: 'CRITICAL',
}

export const AlertStatus = {
  ACTIVE: 'ACTIVE',
  ACKNOWLEDGED: 'ACKNOWLEDGED',
  RESOLVED: 'RESOLVED',
}

/**
 * Normalizes alert types by mapping legacy or alternate aliases to their canonical name.
 */
export function normalizeAlertType(type) {
  if (!type) return 'UNKNOWN_ALERT'
  const upper = String(type).toUpperCase()
  if (upper === AlertType.GEOFENCE_EXIT) return AlertType.LEFT_SAFE_ZONE
  if (upper === AlertType.ANOMALOUS_MOVEMENT) return AlertType.ABNORMAL_MOVEMENT
  return upper
}

/**
 * Checks whether an alert represents leaving a safe zone / geofence.
 */
export function isGeofenceAlert(type) {
  const norm = normalizeAlertType(type)
  return norm === AlertType.LEFT_SAFE_ZONE
}

/**
 * Metadata definitions for alert types (human titles, icons, descriptions).
 */
export const ALERT_METADATA = {
  [AlertType.LEFT_SAFE_ZONE]: {
    title: 'Safe Zone Breach',
    description: 'Patient is located outside designated safe zones.',
    icon: 'ShieldAlert',
    defaultSeverity: AlertSeverity.HIGH,
  },
  [AlertType.APPROACHING_SAFE_ZONE_BOUNDARY]: {
    title: 'Approaching Safe Zone Boundary',
    description: 'Patient moved close to the edge of their assigned safe zone.',
    icon: 'AlertTriangle',
    defaultSeverity: AlertSeverity.MEDIUM,
  },
  [AlertType.RETURNED_TO_SAFE_ZONE]: {
    title: 'Returned to Safe Zone',
    description: 'Patient has returned safely inside their assigned safe zone.',
    icon: 'CheckCircle2',
    defaultSeverity: AlertSeverity.LOW,
  },
  [AlertType.SHARING_STOPPED]: {
    title: 'Location Sharing Paused',
    description: 'Patient paused or stopped live location sharing from their device.',
    icon: 'Clock',
    defaultSeverity: AlertSeverity.HIGH,
  },
  [AlertType.ABNORMAL_MOVEMENT]: {
    title: 'Abnormal Movement',
    description: 'Statistically anomalous movement pattern detected compared to patient history.',
    icon: 'Activity',
    defaultSeverity: AlertSeverity.MEDIUM,
  },
  [AlertType.HIGH_RISK]: {
    title: 'High Overall Risk',
    description: 'Combined risk indicators have reached critical monitoring levels.',
    icon: 'AlertTriangle',
    defaultSeverity: AlertSeverity.HIGH,
  },
  [AlertType.LOCATION_UPDATES_STOPPED]: {
    title: 'Location Updates Stopped',
    description: 'No location telemetry received within the expected heartbeat window.',
    icon: 'Clock',
    defaultSeverity: AlertSeverity.HIGH,
  },
  [AlertType.UPDATES_RESUMED]: {
    title: 'Location Updates Resumed',
    description: 'Patient device has resumed regular location reporting.',
    icon: 'CheckCircle2',
    defaultSeverity: AlertSeverity.LOW,
  },
  [AlertType.LOW_BATTERY]: {
    title: 'Low Battery Warning',
    description: 'Patient device battery level dropped below 20%.',
    icon: 'BatteryLow',
    defaultSeverity: AlertSeverity.MEDIUM,
  },
  [AlertType.CRITICAL_BATTERY]: {
    title: 'Critical Battery Level',
    description: 'Patient device battery level dropped below 10%.',
    icon: 'BatteryWarning',
    defaultSeverity: AlertSeverity.CRITICAL,
  },
  [AlertType.SOS]: {
    title: 'Emergency SOS Triggered',
    description: 'Patient triggered an active emergency distress signal.',
    icon: 'AlertOctagon',
    defaultSeverity: AlertSeverity.CRITICAL,
  },
  [AlertType.SOS_CANCELLED]: {
    title: 'SOS Cancelled',
    description: 'Patient cancelled distress signal within safe grace period.',
    icon: 'CheckCircle2',
    defaultSeverity: AlertSeverity.LOW,
  },
  [AlertType.MEDICATION_MISSED]: {
    title: 'Medication Missed',
    description: 'Scheduled medication was not confirmed within the grace window.',
    icon: 'HeartPulse',
    defaultSeverity: AlertSeverity.MEDIUM,
  },
  [AlertType.VEHICLE_TRAVEL]: {
    title: 'Vehicle Travel Detected',
    description: 'Patient speed suggests vehicular transport.',
    icon: 'Compass',
    defaultSeverity: AlertSeverity.MEDIUM,
  },
  [AlertType.OVERSPEED]: {
    title: 'Excessive Speed Detected',
    description: 'Travel speed exceeded the configured safety threshold.',
    icon: 'AlertTriangle',
    defaultSeverity: AlertSeverity.HIGH,
  },
}

/**
 * Returns user-facing title for an alert type.
 */
export function getAlertTitle(type) {
  const norm = normalizeAlertType(type)
  return ALERT_METADATA[norm]?.title || norm.replaceAll('_', ' ')
}

/**
 * Returns styling classes for severity badges.
 */
export function getSeverityStyle(severity) {
  switch (String(severity).toUpperCase()) {
    case AlertSeverity.CRITICAL:
      return 'bg-rose-600 text-white border-rose-700 shadow-sm'
    case AlertSeverity.HIGH:
      return 'bg-rose-50 text-rose-700 border-rose-200'
    case AlertSeverity.MEDIUM:
      return 'bg-amber-50 text-amber-700 border-amber-200'
    case AlertSeverity.LOW:
    default:
      return 'bg-sky-50 text-sky-700 border-sky-200'
  }
}

/**
 * Returns styling classes for status badges.
 */
export function getStatusStyle(status) {
  switch (String(status).toUpperCase()) {
    case AlertStatus.ACTIVE:
      return 'bg-rose-50 text-rose-700 border-rose-200 font-bold'
    case AlertStatus.ACKNOWLEDGED:
      return 'bg-amber-50 text-amber-700 border-amber-200'
    case AlertStatus.RESOLVED:
      return 'bg-emerald-50 text-emerald-700 border-emerald-200'
    default:
      return 'bg-slate-100 text-slate-600 border-slate-200'
  }
}

