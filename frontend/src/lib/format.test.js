import { describe, it, expect } from 'vitest';
import {
  formatDistance,
  formatSpeed,
  formatAccuracy,
  formatCoordinates,
  formatPercent,
  formatFriendlyEnum,
  formatRelativeTime,
  formatLocalTime,
  formatLocalDateTime,
} from './format';

describe('format.js formatting utilities', () => {
  it('formats distance in meters and kilometers safely', () => {
    expect(formatDistance(null)).toBe('-');
    expect(formatDistance(undefined)).toBe('-');
    expect(formatDistance(NaN)).toBe('-');
    expect(formatDistance(150)).toBe('150 m');
    expect(formatDistance(999)).toBe('999 m');
    expect(formatDistance(1000)).toBe('1.0 km');
    expect(formatDistance(2450)).toBe('2.5 km');
  });

  it('formats speed from m/s to km/h', () => {
    expect(formatSpeed(null)).toBe('-');
    expect(formatSpeed(1)).toBe('3.6 km/h');
    expect(formatSpeed(10)).toBe('36.0 km/h');
  });

  it('formats accuracy', () => {
    expect(formatAccuracy(null)).toBe('-');
    expect(formatAccuracy(12.4)).toBe('±12 m');
  });

  it('formats coordinates safely', () => {
    expect(formatCoordinates(null, null)).toBe('-');
    expect(formatCoordinates(12.9716, 77.5946)).toBe('12.971600, 77.594600');
  });

  it('formats percentages for both ratios and full numbers', () => {
    expect(formatPercent(null)).toBe('-');
    expect(formatPercent(0.85)).toBe('85%');
    expect(formatPercent(85)).toBe('85%');
    expect(formatPercent(99.4, 1)).toBe('99.4%');
  });

  it('formats enums to human readable titles', () => {
    expect(formatFriendlyEnum(null)).toBe('-');
    expect(formatFriendlyEnum('LEFT_SAFE_ZONE')).toBe('Left Safe Zone');
    expect(formatFriendlyEnum('ABNORMAL_MOVEMENT')).toBe('Abnormal Movement');
    expect(formatFriendlyEnum('ACTIVE')).toBe('Active');
  });

  it('handles relative and local times safely', () => {
    expect(formatRelativeTime(null)).toBe('-');
    expect(formatRelativeTime('invalid-date')).toBe('-');
    expect(formatLocalTime(null)).toBe('-');
    expect(formatLocalTime('invalid-date')).toBe('-');
    expect(formatLocalDateTime(null)).toBe('-');
    expect(formatLocalDateTime('invalid-date')).toBe('-');

    const now = new Date();
    expect(formatRelativeTime(now.toISOString())).toBe('Just now');
  });
});

