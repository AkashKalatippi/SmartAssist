/**
 * Offline voice note queue for resilient sending across web & Capacitor Android.
 * Persists pending audio blobs as base64 in platform.preferences when offline
 * and flushes automatically once network connectivity returns.
 */

import { apiFetch } from './api';
import { getAudioExtension } from './voiceRecorder';
import { platform } from '../platform';

const STORAGE_KEY = 'smartassist_offline_voice_queue';
const MAX_ITEMS = 15;
const MAX_AGE_MS = 48 * 60 * 60 * 1000;

let _queue = [];
let _initialized = false;
let _flushing = false;
const _listeners = new Set();

function notifyListeners() {
  const snapshot = getQueuedVoiceNotes();
  for (const cb of _listeners) {
    try {
      cb(snapshot);
    } catch {
      // Ignore subscriber error
    }
  }
}

export function subscribeVoiceOfflineQueue(cb) {
  _listeners.add(cb);
  cb(getQueuedVoiceNotes());
  return () => {
    _listeners.delete(cb);
  };
}

export function getQueuedVoiceNotes() {
  return _queue.map(({ id, endpoint, duration_seconds, mime_type, created_at, text_content }) => ({
    id,
    endpoint,
    duration_seconds,
    mime_type,
    created_at,
    text_content,
  }));
}

function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => {
      const result = String(reader.result || '');
      const idx = result.indexOf(',');
      resolve(idx >= 0 ? result.slice(idx + 1) : result);
    };
    reader.onerror = () => reject(reader.error || new Error('Could not encode audio'));
    reader.readAsDataURL(blob);
  });
}

function base64ToBlob(base64, mimeType = 'audio/webm') {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Blob([bytes], { type: mimeType || 'audio/webm' });
}

async function persist() {
  try {
    await platform.preferences.set(STORAGE_KEY, JSON.stringify(_queue));
  } catch (err) {
    console.warn('Could not persist offline voice queue:', err?.message);
  }
}

export async function initVoiceOfflineQueue() {
  if (_initialized) return;
  try {
    const raw = await platform.preferences.get(STORAGE_KEY);
    if (raw && typeof raw === 'string') {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        const now = Date.now();
        _queue = parsed.filter((item) => item && item.created_at && now - new Date(item.created_at).getTime() < MAX_AGE_MS);
      }
    }
  } catch (err) {
    console.warn('Could not load offline voice queue:', err?.message);
    _queue = [];
  }
  _initialized = true;
  notifyListeners();

  platform.network.onNetworkChange((status) => {
    if (status?.connected && _queue.length > 0) {
      flushOfflineVoiceQueue();
    }
  });
}

export async function enqueueOfflineVoiceNote({ endpoint, token, audioBlob, durationSeconds, mimeType, textContent = '' }) {
  await initVoiceOfflineQueue();
  const base64Audio = audioBlob ? await blobToBase64(audioBlob) : null;
  const item = {
    id: `vq-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    endpoint,
    token,
    base64_audio: base64Audio,
    mime_type: mimeType || audioBlob?.type || 'audio/webm',
    duration_seconds: Number(durationSeconds) || 0,
    text_content: textContent || '',
    created_at: new Date().toISOString(),
  };
  if (_queue.length >= MAX_ITEMS) {
    _queue.shift();
  }
  _queue.push(item);
  await persist();
  notifyListeners();
  return item;
}

export async function discardQueuedVoiceNote(id) {
  await initVoiceOfflineQueue();
  _queue = _queue.filter((item) => item.id !== id);
  await persist();
  notifyListeners();
}

export async function flushOfflineVoiceQueue(tokenOverride = null, onSent = null) {
  await initVoiceOfflineQueue();
  if (_flushing || _queue.length === 0) return { flushed: 0, remaining: _queue.length };

  const network = await platform.network.getStatus();
  if (!network.connected) {
    return { flushed: 0, remaining: _queue.length };
  }

  _flushing = true;
  let flushed = 0;
  try {
    const remaining = [];
    for (let i = 0; i < _queue.length; i += 1) {
      const item = _queue[i];
      const useToken = tokenOverride || item.token;
      if (!useToken) {
        remaining.push(item);
        continue;
      }
      try {
        const formData = new FormData();
        if (item.base64_audio) {
          const blob = base64ToBlob(item.base64_audio, item.mime_type);
          const ext = getAudioExtension(item.mime_type);
          formData.append('audio_file', blob, `voice-note.${ext}`);
        }
        formData.append('duration_seconds', String(item.duration_seconds || 0));
        if (item.text_content) {
          formData.append('text_content', item.text_content);
        }
        const saved = await apiFetch(item.endpoint, {
          method: 'POST',
          body: formData,
          token: useToken,
        });
        flushed += 1;
        if (typeof onSent === 'function') {
          onSent(saved, item);
        }
      } catch (err) {
        // Drop permanent 4xx rejections (except rate limit/conflict); keep network failures
        if (err?.status && err.status >= 400 && err.status < 500 && err.status !== 408 && err.status !== 429) {
          console.warn('Dropping permanently rejected offline voice note:', err?.message);
        } else {
          remaining.push(item, ..._queue.slice(i + 1));
          break;
        }
      }
    }
    _queue = remaining;
    await persist();
    notifyListeners();
  } finally {
    _flushing = false;
  }
  return { flushed, remaining: _queue.length };
}
