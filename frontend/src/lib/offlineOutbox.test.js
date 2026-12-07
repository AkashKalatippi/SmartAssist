import { describe, it, expect, vi, beforeEach } from 'vitest';
import {
  clearOfflineOutbox,
  enqueueOutboxItem,
  flushOfflineOutbox,
  getOutboxStatus,
} from './offlineOutbox';

describe('N2 Offline Outbox & Idempotency', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
    clearOfflineOutbox();
  });

  it('queues items with idempotency keys and flushes in FIFO order when online', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      headers: { get: () => 'application/json' },
      json: async () => ({ ok: true }),
    });
    vi.stubGlobal('fetch', fetchMock);

    const item1 = enqueueOutboxItem({
      type: 'location',
      endpoint: '/api/patient-portal/location',
      body: { latitude: 12.97, longitude: 77.59 },
      role: 'patient',
    });
    const item2 = enqueueOutboxItem({
      type: 'sos',
      endpoint: '/api/patient-portal/sos',
      body: { latitude: 12.97, longitude: 77.59 },
      role: 'patient',
    });

    expect(getOutboxStatus().pendingCount).toBe(2);
    expect(item1.idempotencyKey).toBeTruthy();

    const res = await flushOfflineOutbox();
    expect(res.flushed).toBe(2);
    expect(res.remaining).toBe(0);
    expect(getOutboxStatus().pendingCount).toBe(0);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0][1].headers.get('X-Idempotency-Key')).toBe(item1.idempotencyKey);
    expect(fetchMock.mock.calls[1][1].headers.get('X-Idempotency-Key')).toBe(item2.idempotencyKey);
  });
});
