import { useCallback, useEffect, useRef, useState } from 'react'
import './App.css'
import { apiFetch } from './lib/api'

// Only VITE_-prefixed env vars are exposed to the browser (a Vite
// security boundary) — this is the only configuration this page
// reads; no secret ever belongs here.
const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

// Purely a client-side signal for the caregiver/patient looking at
// this page — no backend heartbeat exists yet (that belongs to a
// later phase's dashboard work). If no update has been sent within
// this many seconds, the status downgrades from "active" to "delayed".
const DELAYED_AFTER_SECONDS = 60

function readTokenFromUrl() {
  const params = new URLSearchParams(window.location.search)
  return params.get('token')
}

// Session-scoped (not localStorage): survives a page refresh within
// the same tab, but is gone once the tab/browser closes — a
// deliberate trade-off documented in docs/patient-tracking.md rather
// than persisting a sensitive credential indefinitely on a possibly
// shared device.
function storeToken(token) {
  try {
    sessionStorage.setItem('trackingToken', token)
  } catch {
    // sessionStorage can be unavailable (e.g. private browsing) — the
    // token still works for this page load, it just won't survive a
    // refresh.
  }
}

function readStoredToken() {
  try {
    return sessionStorage.getItem('trackingToken')
  } catch {
    return null
  }
}

export default function TrackingPage() {
  const [token, setToken] = useState('')
  const [manualToken, setManualToken] = useState('')
  const [status, setStatus] = useState('idle') // idle | active | delayed | offline | error
  const [message, setMessage] = useState('')
  const [lastSentAt, setLastSentAt] = useState(null)
  const watchIdRef = useRef(null)
  const lastSentSignatureRef = useRef(null)

  useEffect(() => {
    const urlToken = readTokenFromUrl()
    if (urlToken) {
      setToken(urlToken)
      storeToken(urlToken)
      // Remove the token from the visible URL/history as soon as
      // it's captured. This reduces — but does not eliminate —
      // exposure: the token can still remain in the browser's
      // history entries for the original URL. See
      // docs/patient-tracking.md for the full trade-off.
      const url = new URL(window.location.href)
      url.searchParams.delete('token')
      window.history.replaceState({}, '', url.toString())
      return
    }
    const stored = readStoredToken()
    if (stored) setToken(stored)
  }, [])

  useEffect(() => {
    if (status !== 'active' || !lastSentAt) return undefined
    const interval = setInterval(() => {
      const secondsSinceLastSend = (Date.now() - lastSentAt) / 1000
      if (secondsSinceLastSend > DELAYED_AFTER_SECONDS) {
        setStatus('delayed')
      }
    }, 5000)
    return () => clearInterval(interval)
  }, [status, lastSentAt])

  const sendLocation = useCallback(
    async (position) => {
      const { latitude, longitude, accuracy, altitude, speed, heading } = position.coords
      const signature = `${latitude},${longitude},${position.timestamp}`
      if (signature === lastSentSignatureRef.current) {
        return // identical observation already sent — skip
      }

      const payload = {
        tracking_token: token,
        latitude,
        longitude,
        accuracy: accuracy ?? null,
        altitude: altitude ?? null,
        speed: speed ?? null,
        heading: heading ?? null,
        timestamp: new Date(position.timestamp).toISOString(),
      }

      try {
        await apiFetch(`${API_BASE_URL}/api/tracking/location`, {
          method: 'POST',
          token: null,
          body: payload,
        })
        lastSentSignatureRef.current = signature
        setLastSentAt(Date.now())
        setStatus('active')
        setMessage('Tracking active.')
      } catch (err) {
        if (err.isNetworkError || err.status === 0) {
          setStatus('offline')
          setMessage('Could not reach the server. Will keep trying on the next update.')
        } else {
          setStatus('error')
          setMessage('The server rejected the last location update.')
        }
      }
    },
    [token],
  )

  const handleGeolocationError = useCallback((error) => {
    if (error.code === error.PERMISSION_DENIED) {
      setStatus('error')
      setMessage('Location permission was denied. Tracking cannot continue.')
    } else if (error.code === error.POSITION_UNAVAILABLE) {
      setStatus('offline')
      setMessage('Location is currently unavailable.')
    } else if (error.code === error.TIMEOUT) {
      setStatus('offline')
      setMessage('Timed out waiting for a location fix.')
    } else {
      setStatus('error')
      setMessage('An unknown location error occurred.')
    }
  }, [])

  const startTracking = useCallback(() => {
    if (!token) {
      setMessage('A tracking code is required before tracking can start.')
      return
    }
    if (!('geolocation' in navigator)) {
      setStatus('error')
      setMessage('This browser does not support location tracking.')
      return
    }
    setMessage('Requesting location permission...')
    watchIdRef.current = navigator.geolocation.watchPosition(sendLocation, handleGeolocationError, {
      enableHighAccuracy: true,
      maximumAge: 0,
      timeout: 30000,
    })
  }, [token, sendLocation, handleGeolocationError])

  useEffect(() => {
    return () => {
      if (watchIdRef.current !== null && 'geolocation' in navigator) {
        navigator.geolocation.clearWatch(watchIdRef.current)
      }
    }
  }, [])

  const handleManualTokenSubmit = (event) => {
    event.preventDefault()
    const trimmed = manualToken.trim()
    if (!trimmed) return
    setToken(trimmed)
    storeToken(trimmed)
  }

  const trackingInProgress = status === 'active' || status === 'delayed'

  return (
    <div className="tracking-page">
      <h1>Patient Tracking</h1>

      {!token && (
        <form onSubmit={handleManualTokenSubmit}>
          <label htmlFor="tracking-token">Tracking code</label>
          <input
            id="tracking-token"
            type="password"
            value={manualToken}
            onChange={(event) => setManualToken(event.target.value)}
            autoComplete="off"
          />
          <button type="submit">Save code</button>
        </form>
      )}

      {token && (
        <>
          <button onClick={startTracking} disabled={trackingInProgress}>
            Start Tracking
          </button>
          <p data-testid="tracking-status">Status: {status}</p>
          <p data-testid="tracking-message">{message}</p>
        </>
      )}
    </div>
  )
}
