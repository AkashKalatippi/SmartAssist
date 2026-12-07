/**
 * Cross-platform Web/Android audio recording helpers.
 * Selects the best MIME type supported by the active WebView/browser
 * (preferring AAC/MP4 on WebKit/Safari/Android and Opus/WebM on Chromium).
 */

const MIME_CANDIDATES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/mp4;codecs=mp4a.40.2',
  'audio/mp4',
  'audio/ogg;codecs=opus',
];

export function pickSupportedAudioMimeType(recorderApi = typeof MediaRecorder !== 'undefined' ? MediaRecorder : null) {
  if (!recorderApi || typeof recorderApi.isTypeSupported !== 'function') {
    return '';
  }
  for (const candidate of MIME_CANDIDATES) {
    try {
      if (recorderApi.isTypeSupported(candidate)) {
        return candidate;
      }
    } catch {
      // Try next supported MIME candidate
    }
  }
  return '';
}

export function getAudioExtension(mimeType = '') {
  const lower = String(mimeType || '').toLowerCase();
  if (lower.includes('mp4') || lower.includes('m4a') || lower.includes('aac')) {
    return 'm4a';
  }
  if (lower.includes('ogg')) {
    return 'ogg';
  }
  if (lower.includes('wav')) {
    return 'wav';
  }
  return 'webm';
}

export function formatRecordingDuration(seconds = 0) {
  const safe = Math.max(0, Math.round(Number(seconds) || 0));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${mins}:${String(secs).padStart(2, '0')}`;
}
