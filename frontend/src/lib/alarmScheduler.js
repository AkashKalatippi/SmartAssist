/**
 * Native Medication Alarm Scheduler.
 * Synchronizes upcoming doses from the backend schedule endpoint and registers
 * exact local alarms/notifications with high importance and action buttons.
 *
 * NOTE: Alarms are scheduled locally on device. If device is powered off or
 * exact-alarm/notification permissions are revoked, alarms cannot sound.
 * Server remains single source of truth for adherence records.
 */

import { apiFetch } from './api';
import { platform } from '../platform';

const SCHEDULED_CACHE_KEY = 'smartassist_scheduled_alarm_ids';

export async function syncAndScheduleMedicationAlarms(patientToken) {
  if (!platform.isNative) return [];

  try {
    // 1. Request notification permissions if not already granted
    const perm = await platform.notifications.requestPermission();
    if (perm !== 'granted') {
      console.warn('Notification permission not granted for medication alarms.');
      return [];
    }

    // 2. Fetch 7-day schedule from server
    const schedule = await apiFetch('/api/patient-portal/medications/schedule?days=7', {
      method: 'GET',
      token: patientToken,
    });

    if (!Array.isArray(schedule) || schedule.length === 0) {
      return [];
    }

    const now = Date.now();
    const futureDoses = schedule.filter(
      (dose) => dose.status === 'due' || (dose.status === 'pending' && new Date(dose.scheduled_for).getTime() > now)
    );

    // Cancel previously scheduled local notifications
    const previousRaw = await platform.preferences.get(SCHEDULED_CACHE_KEY);
    if (previousRaw) {
      try {
        const previousIds = JSON.parse(previousRaw);
        if (Array.isArray(previousIds) && previousIds.length > 0) {
          await platform.notifications.cancelLocal(previousIds);
        }
      } catch {
        // ignore parse error
      }
    }

    // Schedule new upcoming notifications
    const scheduledIds = [];
    for (let i = 0; i < futureDoses.length; i++) {
      const dose = futureDoses[i];
      const scheduledTime = new Date(dose.scheduled_for);
      const delayMs = scheduledTime.getTime() - now;

      // Only schedule if within next 7 days and in future (or due within last 15 mins)
      if (delayMs > -15 * 60 * 1000) {
        const notificationId = Math.abs(hashCode(dose.dose_id));
        const triggerAt = delayMs > 0 ? scheduledTime : new Date(now + 2000);

        await platform.notifications.scheduleLocal({
          id: notificationId,
          title: `Medicine Reminder: ${dose.medication_name}`,
          body: `Time to take ${dose.dosage_notes || dose.form}. Please take with water.`,
          scheduleAt: triggerAt,
          sound: 'alarm.wav',
          channelId: 'smartassist_medications',
          actionTypeId: 'MEDICATION_REMINDER',
          extra: {
            dose_id: dose.dose_id,
            medication_name: dose.medication_name,
            due_at: dose.scheduled_for,
          },
        });
        scheduledIds.push(notificationId);
      }
    }

    // Save scheduled notification IDs
    await platform.preferences.set(SCHEDULED_CACHE_KEY, JSON.stringify(scheduledIds));
    return scheduledIds;
  } catch (err) {
    console.warn('Failed to sync and schedule medication alarms:', err);
    return [];
  }
}

export function registerAlarmActionListeners(patientToken, onDoseUpdated) {
  if (!platform.isNative) return () => {};

  return platform.notifications.onAction(async (notification) => {
    const actionId = notification.actionId;
    const doseId = notification.notification?.extra?.dose_id;

    if (!doseId) return;

    if (actionId === 'TAKEN' || actionId === 'tap') {
      try {
        await apiFetch(`/api/patient-portal/doses/${doseId}/take`, {
          method: 'POST',
          token: patientToken,
          body: JSON.stringify({ taken_at: new Date().toISOString() }),
        });
        platform.haptics.notification('SUCCESS');
        if (typeof onDoseUpdated === 'function') onDoseUpdated(doseId, 'taken');
      } catch (err) {
        console.warn('Failed to mark dose taken from notification action:', err);
      }
    } else if (actionId === 'SNOOZE') {
      try {
        await apiFetch(`/api/patient-portal/doses/${doseId}/snooze`, {
          method: 'POST',
          token: patientToken,
        });
        platform.haptics.impact('MEDIUM');
        if (typeof onDoseUpdated === 'function') onDoseUpdated(doseId, 'snoozed');
      } catch (err) {
        console.warn('Failed to snooze dose from notification action:', err);
      }
    }
  });
}

function hashCode(str) {
  let hash = 0;
  for (let i = 0; i < str.length; i++) {
    hash = (hash << 5) - hash + str.charCodeAt(i);
    hash |= 0;
  }
  return hash;
}
