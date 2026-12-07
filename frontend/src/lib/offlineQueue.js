/**
 * Offline Location & Telemetry Queue Manager.
 * Stores telemetry points when offline or when requests fail,
 * and flushes them in chronological batches via /api/patient-portal/location/batch
 * when connectivity is restored.
 */

import { apiFetch } from './api';
import { platform } from '../platform';

const STORAGE_KEY = 'smartassist_offline_location_queue';
const MAX_QUEUE_SIZE = 200;
const MAX_AGE_MS = 24 * 60 * 60 * 1000; // 24 hours

let _memoryQueue = [];
let _isFlushing = false;
let _isInitialized = false;

export async function initOfflineQueue() {
  if (_isInitialized) return;
  try {
    const raw = await platform.preferences.get(STORAGE_KEY);
    if (raw && typeof raw === 'string') {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        const now = Date.now();
        // Drop expired entries
        _memoryQueue = parsed.filter((p) => now - new Date(p.timestamp).getTime() < MAX_AGE_MS);
      }
    }
  } catch (err) {
    console.warn('Failed to load offline queue from storage:', err);
    _memoryQueue = [];
  }
  _isInitialized = true;

  // Listen to network status changes to auto-flush
  platform.network.onNetworkChange((status) => {
    if (status.connected && _memoryQueue.length > 0) {
      flushOfflineQueue();
    }
  });
}

async function persistQueue() {
  try {
    await platform.preferences.set(STORAGE_KEY, JSON.stringify(_memoryQueue));
  } catch (err) {
    console.warn('Failed to persist offline queue:', err);
  }
}

export async function enqueueLocationPoint(point, patientToken) {
  await initOfflineQueue();

  const formattedPoint = {
    client_id: point.client_id || `loc-${Date.now()}-${Math.random().toString(36).substring(2, 9)}`,
    latitude: point.latitude,
    longitude: point.longitude,
    accuracy: point.accuracy !== undefined ? point.accuracy : null,
    altitude: point.altitude !== undefined ? point.altitude : null,
    speed: point.speed !== undefined ? point.speed : null,
    heading: point.heading !== undefined ? point.heading : null,
    timestamp: point.timestamp instanceof Date ? point.timestamp.toISOString() : point.timestamp,
    battery_level: point.battery_level !== undefined ? point.battery_level : null,
    is_charging: point.is_charging !== undefined ? point.is_charging : null,
    is_heartbeat: Boolean(point.is_heartbeat),
    token: patientToken,
  };

  // Enforce queue ceiling: discard oldest if capacity reached
  if (_memoryQueue.length >= MAX_QUEUE_SIZE) {
    _memoryQueue.shift();
  }

  _memoryQueue.push(formattedPoint);
  await persistQueue();

  // Attempt immediate flush if online
  const network = await platform.network.getStatus();
  if (network.connected) {
    flushOfflineQueue();
  }
}

export async function flushOfflineQueue() {
  if (_isFlushing || _memoryQueue.length === 0) return;
  _isFlushing = true;

  try {
    while (_memoryQueue.length > 0) {
      // Chunk into batches of up to 50 points
      const batch = _memoryQueue.slice(0, 50);
      const token = batch[0]?.token;

      const payload = {
        points: batch.map(({ token: _, ...point }) => point),
      };

      try {
        await apiFetch('/api/patient-portal/location/batch', {
          method: 'POST',
          body: JSON.stringify(payload),
          token,
          allowOfflineCache: false,
        });

        // Remove uploaded items from queue
        _memoryQueue.splice(0, batch.length);
        await persistQueue();
      } catch (err) {
        console.warn('Batch upload failed, will retry when network improves:', err);
        break; // Stop loop and retry later
      }
    }
  } finally {
    _isFlushing = false;
  }
}

export function getOfflineQueueCount() {
  return _memoryQueue.length;
}
