import { describe, it, expect, beforeEach, afterEach, vi } from 'vitest'
import { apiFetch, apiFetchBlob } from './api'
import * as authToken from './authToken'

describe('apiFetch centralized body serialization and headers (B1-A)', () => {
  let fetchMock

  beforeEach(() => {
    vi.spyOn(authToken, 'readStoredAuthToken').mockReturnValue('test-jwt-token')
    vi.spyOn(authToken, 'clearStoredAuthToken').mockImplementation(() => {})
    fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      )
    )
    vi.stubGlobal('fetch', fetchMock)
  })

  afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('serializes plain object body with JSON.stringify and sets Content-Type application/json', async () => {
    await apiFetch('/api/patient-portal/sos', {
      method: 'POST',
      body: { latitude: 12.9716, longitude: 77.5946 },
    })

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [, init] = fetchMock.mock.calls[0]
    expect(typeof init.body).toBe('string')
    expect(init.body).toBe('{"latitude":12.9716,"longitude":77.5946}')
    expect(init.body).not.toBe('[object Object]')
    expect(init.headers.get('Content-Type')).toBe('application/json')
  })

  it('serializes array body with JSON.stringify and sets Content-Type application/json', async () => {
    await apiFetch('/api/patient-portal/location/batch', {
      method: 'POST',
      body: [{ latitude: 12.97, longitude: 77.59 }],
    })

    const [, init] = fetchMock.mock.calls[0]
    expect(init.body).toBe('[{"latitude":12.97,"longitude":77.59}]')
    expect(init.headers.get('Content-Type')).toBe('application/json')
  })

  it('leaves pre-stringified JSON untouched without double encoding', async () => {
    await apiFetch('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email: 'a@b.com', password: 'secret' }),
    })

    const [, init] = fetchMock.mock.calls[0]
    expect(init.body).toBe('{"email":"a@b.com","password":"secret"}')
    expect(init.headers.get('Content-Type')).toBe('application/json')
  })

  it('leaves FormData untouched and does not force Content-Type application/json', async () => {
    const fd = new FormData()
    fd.append('duration_seconds', '5')

    await apiFetch('/api/patient-portal/voice-messages', {
      method: 'POST',
      body: fd,
    })

    const [, init] = fetchMock.mock.calls[0]
    expect(init.body).toBe(fd)
    expect(init.headers.has('Content-Type')).toBe(false)
  })

  it('leaves Blob, URLSearchParams, and ArrayBuffer untouched without forcing application/json', async () => {
    const blob = new Blob(['abc'], { type: 'audio/webm' })
    await apiFetch('/api/upload', { method: 'POST', body: blob })
    expect(fetchMock.mock.calls[0][1].body).toBe(blob)
    expect(fetchMock.mock.calls[0][1].headers.get('Content-Type')).not.toBe('application/json')

    const params = new URLSearchParams({ q: 'hello' })
    await apiFetch('/api/form', { method: 'POST', body: params })
    expect(fetchMock.mock.calls[1][1].body).toBe(params)
    expect(fetchMock.mock.calls[1][1].headers.get('Content-Type')).not.toBe('application/json')

    const buf = new ArrayBuffer(4)
    await apiFetch('/api/bin', { method: 'POST', body: buf })
    expect(fetchMock.mock.calls[2][1].body).toBe(buf)
    expect(fetchMock.mock.calls[2][1].headers.get('Content-Type')).not.toBe('application/json')
  })

  it('never sends Content-Type on bodyless POST requests', async () => {
    await apiFetch('/api/patient-portal/sos/cancel', {
      method: 'POST',
    })

    const [, init] = fetchMock.mock.calls[0]
    expect(init.body).toBeUndefined()
    expect(init.headers.has('Content-Type')).toBe(false)
  })

  it('fetches authenticated audio blobs via apiFetchBlob with Authorization header', async () => {
    const mockBytes = new Uint8Array([1, 2, 3, 4])
    fetchMock.mockResolvedValueOnce(
      new Response(mockBytes, {
        status: 200,
        headers: { 'Content-Type': 'audio/webm' },
      })
    )

    const blob = await apiFetchBlob('/api/patients/p1/voice-messages/m1/audio', {
      token: 'cg-jwt-token',
    })

    expect(blob).toBeInstanceOf(Blob)
    const [, init] = fetchMock.mock.calls[0]
    expect(init.headers.get('Authorization')).toBe('Bearer cg-jwt-token')
  })

  it('distinguishes auth login 401 from expired session 401', async () => {
    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Invalid' }), { status: 401 }))
    await expect(apiFetch('/api/auth/login', { method: 'POST', body: { email: 'x', password: 'y' } })).rejects.toThrow(
      /Wrong email or password/i
    )

    fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ detail: 'Expired' }), { status: 401 }))
    await expect(apiFetch('/api/patients', { method: 'GET' })).rejects.toThrow(/Session expired/i)
  })
})
