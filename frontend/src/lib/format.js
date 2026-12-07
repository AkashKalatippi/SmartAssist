/**
 * Unified Formatting Utility for SmartAssist
 * Enforces safe rendering with fallback '-' to prevent 'NaN', 'undefined', or 'Invalid Date' in UI.
 */

export function formatDistance(meters) {
  if (meters === null || meters === undefined || isNaN(meters)) return '-';
  const num = Number(meters);
  if (num < 1000) {
    return `${Math.round(num)} m`;
  }
  return `${(num / 1000).toFixed(1)} km`;
}

export function formatSpeed(mps) {
  if (mps === null || mps === undefined || isNaN(mps)) return '-';
  const kmh = Number(mps) * 3.6;
  return `${kmh.toFixed(1)} km/h`;
}

export function formatAccuracy(meters) {
  if (meters === null || meters === undefined || isNaN(meters)) return '-';
  return `±${Math.round(Number(meters))} m`;
}

export function formatCoordinates(lat, lng) {
  if (lat === null || lat === undefined || lng === null || lng === undefined || isNaN(lat) || isNaN(lng)) {
    return '-';
  }
  return `${Number(lat).toFixed(6)}, ${Number(lng).toFixed(6)}`;
}

export function formatPercent(value, decimals = 0) {
  if (value === null || value === undefined || isNaN(value)) return '-';
  const num = Number(value);
  // Support both 0-1 and 0-100 ranges
  const pct = num <= 1.0 && num >= 0.0 ? num * 100 : num;
  return `${pct.toFixed(decimals)}%`;
}

export function formatFriendlyEnum(val) {
  if (!val || typeof val !== 'string') return '-';
  return val
    .toLowerCase()
    .split('_')
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(' ');
}

export function formatRelativeTime(dateInput) {
  if (!dateInput) return '-';
  const date = typeof dateInput === 'string' ? new Date(dateInput) : dateInput;
  if (!(date instanceof Date) || isNaN(date.getTime())) return '-';

  const now = new Date();
  const diffSec = Math.floor((now.getTime() - date.getTime()) / 1000);

  if (diffSec < 5 && diffSec >= -5) return 'Just now';
  if (diffSec < 60 && diffSec > 0) return `${diffSec}s ago`;
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60 && diffMin > 0) return `${diffMin} min${diffMin > 1 ? 's' : ''} ago`;
  const diffHour = Math.floor(diffMin / 60);
  if (diffHour < 24 && diffHour > 0) return `${diffHour} hr${diffHour > 1 ? 's' : ''} ago`;
  const diffDays = Math.floor(diffHour / 24);
  if (diffDays === 1) return 'Yesterday';
  if (diffDays < 7) return `${diffDays} days ago`;

  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

export function formatLocalTime(dateInput, includeSeconds = false) {
  if (!dateInput) return '-';
  const date = typeof dateInput === 'string' ? new Date(dateInput) : dateInput;
  if (!(date instanceof Date) || isNaN(date.getTime())) return '-';

  return date.toLocaleTimeString(undefined, {
    hour: '2-digit',
    minute: '2-digit',
    second: includeSeconds ? '2-digit' : undefined,
    hour12: true,
  });
}

export function formatDurationSeconds(seconds) {
  if (seconds === null || seconds === undefined || isNaN(seconds)) return '0:00';
  const total = Math.max(0, Math.floor(Number(seconds)));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${mins}:${secs < 10 ? '0' : ''}${secs}`;
}

export function formatLocalDateTime(dateInput) {
  if (!dateInput) return '-';
  const date = typeof dateInput === 'string' ? new Date(dateInput) : dateInput;
  if (!(date instanceof Date) || isNaN(date.getTime())) return '-';

  return `${date.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  })} ${formatLocalTime(date)}`;
}

export function formatDayLabel(dateInput) {
  if (!dateInput) return '';
  const date = typeof dateInput === 'string' ? new Date(dateInput) : dateInput;
  if (!(date instanceof Date) || isNaN(date.getTime())) return '';

  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const startOfTarget = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const diffDays = Math.round((startOfToday - startOfTarget) / (24 * 60 * 60 * 1000));

  if (diffDays === 0) return 'Today';
  if (diffDays === 1) return 'Yesterday';
  return date.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    year: date.getFullYear() !== now.getFullYear() ? 'numeric' : undefined,
  });
}

export const formatDateTime = formatLocalDateTime;

