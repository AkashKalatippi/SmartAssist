import { apiFetch } from './api';
import { readStoredAuthToken, readStoredPatientToken } from './authToken';

const OUTBOX_STORAGE_KEY = 'smartassist_offline_outbox_v1';
const MAX_OUTBOX_ITEMS = 200;

let _queue = [];
let _initialized = false;
let _flushing = false;
const _listeners = new Set();

function generateIdempotencyKey() {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

function notifyListeners() {
  const snapshot = getOutboxStatus();
  _listeners.forEach((cb) => {
    try {
      cb(snapshot);
    } catch {
      // ignore listener errors
    }
  });
}

function persistQueue() {
  try {
    localStorage.setItem(OUTBOX_STORAGE_KEY, JSON.stringify(_queue));
  } catch (err) {
    console.warn('Could not persist offline outbox:', err?.message);
  }
}

export function initOfflineOutbox() {
  if (_initialized) return;
  _initialized = true;
  try {
    const raw = localStorage.getItem(OUTBOX_STORAGE_KEY);
    const parsed = raw ? JSON.parse(raw) : [];
    _queue = Array.isArray(parsed) ? parsed.slice(-MAX_OUTBOX_ITEMS) : [];
  } catch {
    _queue = [];
  }
}

export function getOutboxStatus() {
  initOfflineOutbox();
  return {
    pendingCount: _queue.length,
    isFlushing: _flushing,
    items: [..._queue],
  };
}

export function subscribeOutbox(callback) {
  initOfflineOutbox();
  _listeners.add(callback);
  callback(getOutboxStatus());
  return () => _listeners.delete(callback);
}

export function enqueueOutboxItem({
  type = 'generic',
  endpoint,
  method = 'POST',
  body = null,
  role = 'patient',
  idempotencyKey = null,
}) {
  initOfflineOutbox();
  const key = idempotencyKey || generateIdempotencyKey();
  const item = {
    id: key,
    idempotencyKey: key,
    type,
    endpoint,
    method,
    body,
    role,
    createdAt: new Date().toISOString(),
    attempts: 0,
  };
  _queue = [..._queue.slice(-(MAX_OUTBOX_ITEMS - 1)), item];
  persistQueue();
  notifyListeners();
  return item;
}

export async function flushOfflineOutbox() {
  initOfflineOutbox();
  if (_flushing || _queue.length === 0) return { flushed: 0, remaining: _queue.length };
  _flushing = true;
  notifyListeners();

  let flushed = 0;
  const remaining = [];

  for (let i = 0; i < _queue.length; i += 1) {
    const item = _queue[i];
    const token = item.role === 'patient' ? readStoredPatientToken() : readStoredAuthToken();
    try {
      await apiFetch(item.endpoint, {
        method: item.method || 'POST',
        token,
        body: item.body,
        headers: {
          'X-Idempotency-Key': item.idempotencyKey,
        },
        allowOfflineCache: false,
      });
      flushed += 1;
    } catch (err) {
      if (err?.isNetworkError || err?.status >= 500 || err?.status === 0) {
        // Stop flushing in order to preserve FIFO ordering
        remaining.push({ ...item, attempts: (item.attempts || 0) + 1 }, ..._queue.slice(i + 1));
        break;
      }
      // 4xx validation/auth errors are not retryable indefinitely; drop after logging
      console.warn('Dropping non-retryable outbox item:', item.endpoint, err?.status);
    }
  }

  _queue = remaining;
  persistQueue();
  _flushing = false;
  notifyListeners();
  return { flushed, remaining: _queue.length };
}

export function clearOfflineOutbox() {
  _queue = [];
  persistQueue();
  notifyListeners();
}
