import { apiFetch, getActiveApiBaseUrl } from './api'

const STREAM_EVENT_TYPES = [
  'connected',
  'location_update',
  'geofence_status',
  'alert',
  'sos',
  'voice_message',
  'sharing_stopped',
  'notification',
]

/**
 * Opens an authenticated Server-Sent Events subscription using a short-lived
 * single-use stream ticket (never passes long-lived Bearer JWTs in query URLs).
 * Safely falls back to polling-only mode when EventSource is unavailable (e.g. jsdom).
 */
export function connectEventStream({ token, onEvent, onStatusChange } = {}) {
  if (!token || typeof EventSource === 'undefined') {
    onStatusChange?.('polling')
    return () => {}
  }

  let closed = false
  let source = null
  let reconnectTimer = null
  let reconnectAttempt = 0
  const listeners = []

  const cleanupSource = () => {
    if (source) {
      for (const [type, fn] of listeners) {
        source.removeEventListener(type, fn)
      }
      listeners.length = 0
      source.close()
      source = null
    }
  }

  const scheduleReconnect = () => {
    if (closed) return
    reconnectAttempt += 1
    const delayMs = Math.min(30000, 3000 * 2 ** Math.min(3, reconnectAttempt - 1))
    onStatusChange?.('reconnecting')
    reconnectTimer = setTimeout(() => {
      openStream()
    }, delayMs)
  }

  const openStream = async () => {
    if (closed) return
    cleanupSource()

    try {
      const { ticket } = await apiFetch('/api/stream/ticket', {
        method: 'POST',
        token,
        allowOfflineCache: false,
      })
      if (closed || !ticket) return

      const baseUrl = getActiveApiBaseUrl()
      const streamUrl = `${baseUrl}/api/stream/events?ticket=${encodeURIComponent(ticket)}`
      const es = new EventSource(streamUrl)
      source = es

      es.onopen = () => {
        reconnectAttempt = 0
        onStatusChange?.('live')
      }

      for (const eventType of STREAM_EVENT_TYPES) {
        const handler = (ev) => {
          let payload = null
          try {
            payload = ev.data ? JSON.parse(ev.data) : {}
          } catch (err) {
            console.debug(`Malformed SSE frame on ${eventType}:`, err?.message)
            return
          }
          onEvent?.(eventType, payload)
        }
        es.addEventListener(eventType, handler)
        listeners.push([eventType, handler])
      }

      es.onerror = () => {
        cleanupSource()
        scheduleReconnect()
      }
    } catch (err) {
      if (err?.status === 401) {
        onStatusChange?.('unauthorized')
        return
      }
      scheduleReconnect()
    }
  }

  openStream()

  return () => {
    closed = true
    if (reconnectTimer) {
      clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
    cleanupSource()
  }
}
