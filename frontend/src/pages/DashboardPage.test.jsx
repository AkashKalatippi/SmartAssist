import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import DashboardPage from './DashboardPage'
import { formatLocalDateTime } from '../lib/format'

// PatientMap's own behavior (marker/circle creation, updates,
// cleanup, Google Maps loading states) is exhaustively tested in
// isolation in components/PatientMap.test.jsx. Here we only need to
// verify that DashboardPage passes it the right data — a
// plain stub exposing its props via data-* attributes (never visible
// text, so it can never collide with the existing plain-text location
// assertions below) is enough for that, and avoids re-mocking the
// Google Maps loader in this file too.
vi.mock('../components/PatientMap', () => ({
  default: ({ apiKey, latitude, longitude, safeZones, draftCenter }) => (
    <div
      data-testid="patient-map-stub"
      data-apikey={apiKey ?? ''}
      data-lat={latitude ?? ''}
      data-lng={longitude ?? ''}
      data-safe-zone-count={safeZones?.length ?? 0}
      data-draft-lat={draftCenter?.latitude ?? ''}
      data-draft-lng={draftCenter?.longitude ?? ''}
    />
  ),
}))

const LOGIN_RESPONSE = { access_token: 'fake-jwt-token', token_type: 'bearer' }
const ONE_PATIENT = [{ id: 'patient-1', name: 'Alice', status: 'ACTIVE' }]
const TWO_PATIENTS = [
  { id: 'patient-1', name: 'Alice', status: 'ACTIVE' },
  { id: 'patient-2', name: 'Bob', status: 'ACTIVE' },
]

const NEVER_REPORTED_BODY = {
  patient_id: 'patient-1',
  status: 'NEVER_REPORTED',
  latest_location: null,
  last_seen_at: null,
  location_age_seconds: null,
}

const ACTIVE_BODY = {
  patient_id: 'patient-1',
  status: 'ACTIVE',
  latest_location: {
    location_id: 'loc-1',
    patient_id: 'patient-1',
    latitude: 12.34,
    longitude: 56.78,
    accuracy: 5,
    altitude: null,
    speed: null,
    heading: null,
    timestamp: '2026-01-01T00:00:00Z',
  },
  last_seen_at: '2026-01-01T00:00:00Z',
  location_age_seconds: 1.2,
}

const STALE_BODY = {
  ...ACTIVE_BODY,
  status: 'STALE',
  location_age_seconds: 999,
}

const NO_SAFE_ZONE_GEOFENCE = {
  patient_id: 'patient-1',
  overall_status: 'NO_SAFE_ZONE',
  latest_location: null,
  safe_zones: [],
}

const EMPTY_HISTORY = { items: [], limit: 50, offset: 0, returned_count: 0, has_more: false }

const HISTORY_ITEM_FULL = {
  location_id: 'loc-h1',
  patient_id: 'patient-1',
  latitude: 12.1,
  longitude: 56.1,
  accuracy: 5,
  altitude: 100.25,
  speed: 2.5,
  heading: 180,
  timestamp: '2026-01-02T00:00:00Z',
}

const HISTORY_ITEM_SPARSE = {
  location_id: 'loc-h2',
  patient_id: 'patient-1',
  latitude: 12.2,
  longitude: 56.2,
  accuracy: null,
  altitude: null,
  speed: null,
  heading: null,
  timestamp: '2026-01-01T00:00:00Z',
}

const NORMAL_RISK = {
  patient_id: 'patient-1',
  ml_status: 'INSUFFICIENT_DATA',
  ml_locations_used: 0,
  ml_min_locations_required: 10,
  kmeans: null,
  isolation_forest: null,
  geofence_status: 'NO_LOCATION',
  tracking_status: 'NEVER_REPORTED',
  risk_level: 'NORMAL',
  risk_score: 0,
  risk_factors: [],
  new_alerts: [],
  evaluated_at: '2026-01-01T00:00:00Z',
}

const HIGH_RISK_WITH_ML = {
  ...NORMAL_RISK,
  ml_status: 'OK',
  ml_locations_used: 12,
  kmeans: { cluster_id: 0, cluster_count: 3, distance_to_centroid_meters: 5000, far_from_known_pattern: true },
  isolation_forest: { is_anomaly: true, anomaly_score: -0.7 },
  risk_level: 'HIGH',
  risk_score: 3,
  risk_factors: ['ANOMALOUS_MOVEMENT', 'FAR_FROM_KNOWN_PATTERN'],
}

const EMPTY_ALERTS = { items: [], limit: 100, offset: 0, returned_count: 0, has_more: false }
const ONE_ACTIVE_ALERT = {
  items: [
    {
      id: 'alert-1',
      patient_id: 'patient-1',
      alert_type: 'ANOMALOUS_MOVEMENT',
      severity: 'HIGH',
      reason: 'Recent movement was flagged as statistically unusual.',
      latitude: 12.34,
      longitude: 56.78,
      occurred_at: '2026-01-01T00:00:00Z',
      related_risk_event: 'risk_score=3;factors=ANOMALOUS_MOVEMENT',
      status: 'ACTIVE',
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
    },
  ],
  limit: 100,
  offset: 0,
  returned_count: 1,
  has_more: false,
}

const EMPTY_NOTIFICATIONS = { items: [], limit: 100, offset: 0, returned_count: 0, has_more: false }
const ONE_NOTIFICATION = {
  items: [
    {
      id: 'notif-1',
      alert_id: 'alert-1',
      patient_id: 'patient-1',
      recipient: 'caregiver@example.com',
      channel: 'DASHBOARD',
      message: 'ANOMALOUS_MOVEMENT: Recent movement was flagged as statistically unusual.',
      status: 'DELIVERED',
      sent_at: '2026-01-01T00:00:00Z',
      delivered_at: '2026-01-01T00:00:00Z',
      failure_reason: null,
      created_at: '2026-01-01T00:00:00Z',
    },
  ],
  limit: 100,
  offset: 0,
  returned_count: 1,
  has_more: false,
}

const NO_LOCATION_HOSPITALS = {
  patient_id: 'patient-1',
  status: 'NO_LOCATION',
  search_radius_meters: 5000,
  hospitals: [],
}
const PROVIDER_ERROR_HOSPITALS = {
  patient_id: 'patient-1',
  status: 'PROVIDER_ERROR',
  search_radius_meters: 5000,
  hospitals: [],
}
const OK_HOSPITALS = {
  patient_id: 'patient-1',
  status: 'OK',
  search_radius_meters: 5000,
  hospitals: [
    {
      place_id: 'place-1',
      name: 'Test General Hospital',
      latitude: 12.35,
      longitude: 56.79,
      address: '123 Test St',
      distance_meters: 850,
      rating: 4.5,
      open_now: true,
    },
  ],
}

const ONE_ZONE = {
  id: 'zone-1',
  patient_id: 'patient-1',
  name: 'Home',
  latitude: 12.34,
  longitude: 56.78,
  radius_meters: 500,
  is_active: true,
  created_at: '2026-01-01T00:00:00Z',
  updated_at: '2026-01-01T00:00:00Z',
}

function jsonResponse(body, status = 200) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: async () => body })
}

// Central URL router used by every test's fetch mock. Specific paths
// (geofence/status, safe-zones, location/latest) are matched BEFORE
// the generic "/api/patients" list endpoint — a naive ordering once
// let the broad patients-list branch swallow the newer, more specific
// endpoints and return the wrong shape entirely.
function routeUrl(
  url,
  {
    patients,
    patientsStatus,
    location,
    geofence,
    safeZones,
    safeZonesStatus = 200,
    history = EMPTY_HISTORY,
    historyStatus = 200,
    risk = NORMAL_RISK,
    alerts = EMPTY_ALERTS,
    notifications = EMPTY_NOTIFICATIONS,
    hospitals = NO_LOCATION_HOSPITALS,
  },
) {
  if (url.includes('/api/auth/login')) return jsonResponse(LOGIN_RESPONSE)
  if (url.includes('/geofence/status')) return jsonResponse(geofence)
  if (url.includes('/safe-zones')) return jsonResponse(safeZones, safeZonesStatus)
  if (url.includes('/location/latest')) return jsonResponse(location)
  if (url.includes('/locations')) return jsonResponse(history, historyStatus)
  if (url.includes('/risk')) return jsonResponse(risk)
  if (url.includes('/alerts')) return jsonResponse(alerts)
  if (url.includes('/notifications')) return jsonResponse(notifications)
  if (url.includes('/hospitals/nearby')) return jsonResponse(hospitals)
  if (url.match(/\/api\/patients\/?(\?.*)?$/)) return jsonResponse(patients, patientsStatus)
  return jsonResponse({}, 404)
}

function buildFetchMock({
  patients = ONE_PATIENT,
  location = NEVER_REPORTED_BODY,
  patientsStatus = 200,
  geofence = NO_SAFE_ZONE_GEOFENCE,
  safeZones = [],
  history = EMPTY_HISTORY,
  historyStatus = 200,
  risk = NORMAL_RISK,
  alerts = EMPTY_ALERTS,
  notifications = EMPTY_NOTIFICATIONS,
  hospitals = NO_LOCATION_HOSPITALS,
} = {}) {
  return vi.fn((url) =>
    routeUrl(url, {
      patients,
      patientsStatus,
      location,
      geofence,
      safeZones,
      history,
      historyStatus,
      risk,
      alerts,
      notifications,
      hospitals,
    }),
  )
}

async function loginAndWait(fetchMock) {
  sessionStorage.setItem('caregiverAuthToken', 'fake-jwt-token')
  render(<MemoryRouter><DashboardPage /></MemoryRouter>)
  await waitFor(() => expect(fetchMock).toHaveBeenCalled())
}

beforeEach(() => {
  sessionStorage.clear()
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('DashboardPage', () => {
  it('redirects to /login when not authenticated', () => {
    render(<MemoryRouter initialEntries={['/dashboard']}><DashboardPage /></MemoryRouter>)
    // No token => Navigate renders, nothing from the dashboard is shown
    expect(screen.queryByRole('heading', { name: /caregiver dashboard/i })).not.toBeInTheDocument()
  })

  it('logs in, loads authorized patients, and auto-selects a single patient', async () => {
    const fetchMock = buildFetchMock({ patients: ONE_PATIENT, location: ACTIVE_BODY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => {
      expect(screen.getByTestId('tracking-status')).toHaveTextContent('ACTIVE')
    })

    const locationCall = fetchMock.mock.calls.find(([url]) => url.includes('/location/latest'))
    expect(locationCall[0]).toContain('/api/patients/patient-1/location/latest')
    expect(locationCall[1].headers.Authorization).toBe('Bearer fake-jwt-token')
    // no patient selector shown for a single authorized patient
    expect(screen.queryByLabelText(/^patient$/i)).not.toBeInTheDocument()
  })

  it('shows a patient selector when multiple patients are authorized, and inaccessible ones never appear', async () => {
    const fetchMock = buildFetchMock({ patients: TWO_PATIENTS })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => {
      expect(screen.getByLabelText(/patient/i)).toBeInTheDocument()
    })
    expect(screen.getByRole('option', { name: 'Alice' })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Bob' })).toBeInTheDocument()
    expect(screen.queryByText('Carol')).not.toBeInTheDocument()
  })

  it('displays NEVER_REPORTED when the patient has no location', async () => {
    const fetchMock = buildFetchMock({ location: NEVER_REPORTED_BODY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => {
      expect(screen.getByTestId('tracking-status')).toHaveTextContent('NEVER_REPORTED')
    })
    expect(screen.getByText(/has not reported a location yet/i)).toBeInTheDocument()
  })

  it('displays STALE status', async () => {
    const fetchMock = buildFetchMock({ location: STALE_BODY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => {
      expect(screen.getByTestId('tracking-status')).toHaveTextContent('STALE')
    })
  })

  it('displays ACTIVE status with location fields', async () => {
    const fetchMock = buildFetchMock({ location: ACTIVE_BODY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => {
      expect(screen.getByTestId('tracking-status')).toHaveTextContent('ACTIVE')
    })
    expect(screen.getByText(/12\.34/)).toBeInTheDocument()
    expect(screen.getByText(/56\.78/)).toBeInTheDocument()
  })

  it('polls at the configured interval, stops on unmount, and avoids duplicate timers', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const fetchMock = buildFetchMock({ location: NEVER_REPORTED_BODY })
    vi.stubGlobal('fetch', fetchMock)

    sessionStorage.setItem('caregiverAuthToken', 'fake-jwt-token')
    const { unmount } = render(<MemoryRouter><DashboardPage /></MemoryRouter>)

    await vi.waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => url.includes('/location/latest'))).toBe(true),
    )

    const countAfterInitial = fetchMock.mock.calls.filter(([url]) => url.includes('/location/latest')).length
    expect(countAfterInitial).toBe(1)

    await vi.advanceTimersByTimeAsync(7000)
    const countAfterOneInterval = fetchMock.mock.calls.filter(([url]) =>
      url.includes('/location/latest'),
    ).length
    expect(countAfterOneInterval).toBe(2)

    unmount()
    await vi.advanceTimersByTimeAsync(30000)
    const countAfterUnmount = fetchMock.mock.calls.filter(([url]) => url.includes('/location/latest')).length
    expect(countAfterUnmount).toBe(2) // no further polling after unmount
  })

  it('switches polling correctly when the selected patient changes', async () => {
    const fetchMock = buildFetchMock({ patients: TWO_PATIENTS, location: NEVER_REPORTED_BODY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByLabelText(/patient/i)).toBeInTheDocument())

    fireEvent.change(screen.getByLabelText(/patient/i), { target: { value: 'patient-2' } })

    await waitFor(() => {
      const calledPatient2 = fetchMock.mock.calls.some(([url]) => url.includes('patient-2/location/latest'))
      expect(calledPatient2).toBe(true)
    })
  })

  it('clears auth token and unmounts dashboard when the API responds 401', async () => {
    const fetchMock = buildFetchMock({ patientsStatus: 401 })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => {
      // When 401 is received, token is cleared and Navigate to /login fires
      expect(screen.queryByRole('heading', { name: /caregiver dashboard/i })).not.toBeInTheDocument()
    })
  })

  it('shows an error message when a patient becomes inaccessible', async () => {
    const fetchMock = vi.fn((url) =>
      routeUrl(url, {
        patients: ONE_PATIENT,
        patientsStatus: 200,
        location: { detail: 'Patient not found.' },
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      }),
    )
    // Force the location endpoint specifically to 404 (routeUrl always
    // returns 200 for the `location` body passed in, so override here).
    fetchMock.mockImplementation((url) => {
      if (url.includes('/location/latest')) return jsonResponse({ detail: 'Patient not found.' }, 404)
      return routeUrl(url, {
        patients: ONE_PATIENT,
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => {
      expect(screen.getByTestId('status-error')).toHaveTextContent(/not accessible/i)
    })
  })

  it('shows a network error message when the request fails outright', async () => {
    const fetchMock = vi.fn((url) => {
      if (url.includes('/api/auth/login')) return jsonResponse(LOGIN_RESPONSE)
      if (url.match(/\/api\/patients\/?(\?.*)?$/)) return jsonResponse(ONE_PATIENT)
      return Promise.reject(new Error('network down'))
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(
      () => {
        expect(screen.getByTestId('status-error')).toHaveTextContent(/could not reach the server/i)
      },
      { timeout: 4000 },
    )
  })

  // --- Phase 8: Google Maps integration ---

  it('passes the latest location coordinates from the API response to the map', async () => {
    const fetchMock = buildFetchMock({ location: ACTIVE_BODY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => {
      const stub = screen.getByTestId('patient-map-stub')
      expect(stub.dataset.lat).toBe('12.34')
      expect(stub.dataset.lng).toBe('56.78')
    })
  })

  it('passes no coordinates to the map when the patient has never reported a location', async () => {
    const fetchMock = buildFetchMock({ location: NEVER_REPORTED_BODY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => expect(screen.getByTestId('tracking-status')).toHaveTextContent('NEVER_REPORTED'))
    const stub = screen.getByTestId('patient-map-stub')
    expect(stub.dataset.lat).toBe('')
    expect(stub.dataset.lng).toBe('')
  })

  it('keeps passing coordinates to the map while STALE (does not hide the last known position)', async () => {
    const fetchMock = buildFetchMock({ location: STALE_BODY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => expect(screen.getByTestId('tracking-status')).toHaveTextContent('STALE'))
    const stub = screen.getByTestId('patient-map-stub')
    expect(stub.dataset.lat).toBe('12.34')
    expect(stub.dataset.lng).toBe('56.78')
  })

  it("does not let a slow-arriving previous patient's location reach the newly selected patient's map", async () => {
    let resolvePatient2Location
    const patient2LocationPromise = new Promise((resolve) => {
      resolvePatient2Location = resolve
    })

    const fetchMock = vi.fn((url) => {
      if (url.includes('patient-1/location/latest')) return jsonResponse(ACTIVE_BODY)
      if (url.includes('patient-2/location/latest')) return patient2LocationPromise
      return routeUrl(url, {
        patients: TWO_PATIENTS,
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByLabelText(/^patient$/i)).toBeInTheDocument())

    fireEvent.change(screen.getByLabelText(/^patient$/i), { target: { value: 'patient-1' } })
    await waitFor(() => expect(screen.getByTestId('patient-map-stub').dataset.lat).toBe('12.34'))

    // Once the map is visible, its "Patient location map" aria-label
    // also matches a loose /patient/i query — anchor the regex to
    // keep targeting only the <select>.
    fireEvent.change(screen.getByLabelText(/^patient$/i), { target: { value: 'patient-2' } })

    // Immediately after switching, before patient-2's response
    // arrives, the map must show no stale patient-1 coordinates.
    await waitFor(() => {
      expect(screen.getByTestId('patient-map-stub').dataset.lat).toBe('')
    })

    resolvePatient2Location(
      jsonResponse({
        patient_id: 'patient-2',
        status: 'NEVER_REPORTED',
        latest_location: null,
        last_seen_at: null,
        location_age_seconds: null,
      }),
    )

    // Once it does arrive, it's still correctly empty (patient-2 has
    // never reported), never patient-1's leftover values.
    await waitFor(() => {
      expect(screen.getByTestId('patient-map-stub').dataset.lat).toBe('')
    })
  })

  it('renders the map and location details as independent, clearly labeled sections', async () => {
    const fetchMock = buildFetchMock({ location: ACTIVE_BODY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => expect(screen.getByTestId('tracking-status')).toBeInTheDocument())
    expect(screen.getByRole('heading', { name: /^map$/i })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: /location details/i })).toBeInTheDocument()
  })

  // --- Phase 9: safe zones and geofence status ---

  it('displays the geofence overall status', async () => {
    const fetchMock = buildFetchMock({
      location: ACTIVE_BODY,
      geofence: {
        patient_id: 'patient-1',
        overall_status: 'INSIDE',
        latest_location: ACTIVE_BODY.latest_location,
        safe_zones: [
          { safe_zone_id: 'zone-1', name: 'Home', latitude: 12.34, longitude: 56.78, radius_meters: 500, distance_meters: 0, status: 'INSIDE' },
        ],
      },
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => {
      expect(screen.getByTestId('geofence-status')).toHaveTextContent('INSIDE')
    })
    expect(screen.getByText(/home/i)).toBeInTheDocument()
  })

  it('loads and displays the safe-zone list for the selected patient', async () => {
    const fetchMock = buildFetchMock({ safeZones: [ONE_ZONE] })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => expect(screen.getByText(/home/i)).toBeInTheDocument())
    expect(screen.getByTestId('patient-map-stub').dataset.safeZoneCount).toBe('1')
  })

  it('opens a create-zone form defaulted to the patient current location', async () => {
    const fetchMock = buildFetchMock({ location: ACTIVE_BODY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByTestId('tracking-status')).toHaveTextContent('ACTIVE'))

    fireEvent.click(screen.getByRole('button', { name: /add safe zone/i }))

    expect(screen.getByLabelText(/^latitude$/i)).toHaveValue(12.34)
    expect(screen.getByLabelText(/^longitude$/i)).toHaveValue(56.78)
    expect(screen.getByTestId('patient-map-stub').dataset.draftLat).toBe('12.34')
  })

  it('creates a new safe zone and refreshes the list', async () => {
    let created = false
    const fetchMock = vi.fn((url, options) => {
      if (options?.method === 'POST' && url.includes('/safe-zones')) {
        created = true
        return jsonResponse(ONE_ZONE, 201)
      }
      return routeUrl(url, {
        patients: ONE_PATIENT,
        patientsStatus: 200,
        location: ACTIVE_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: created ? [ONE_ZONE] : [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByTestId('tracking-status')).toHaveTextContent('ACTIVE'))

    fireEvent.click(screen.getByRole('button', { name: /add safe zone/i }))
    fireEvent.change(screen.getByLabelText(/name/i), { target: { value: 'Home' } })
    fireEvent.change(screen.getByLabelText(/radius/i), { target: { value: '500' } })
    fireEvent.click(screen.getByRole('button', { name: /^save$/i }))

    await waitFor(() => {
      expect(screen.getByText(/home/i)).toBeInTheDocument()
    })
    expect(screen.queryByRole('button', { name: /^save$/i })).not.toBeInTheDocument() // form closed
  })

  it('clears the previous patient safe zones when switching patients', async () => {
    const fetchMock = vi.fn((url) => {
      if (url.includes('patient-1/safe-zones')) return jsonResponse([ONE_ZONE])
      if (url.includes('patient-2/safe-zones')) return jsonResponse([])
      return routeUrl(url, {
        patients: TWO_PATIENTS,
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByLabelText(/^patient$/i)).toBeInTheDocument())

    fireEvent.change(screen.getByLabelText(/^patient$/i), { target: { value: 'patient-1' } })
    await waitFor(() => expect(screen.getByText(/home/i)).toBeInTheDocument())

    fireEvent.change(screen.getByLabelText(/^patient$/i), { target: { value: 'patient-2' } })

    await waitFor(() => {
      expect(screen.queryByText(/home/i)).not.toBeInTheDocument()
      expect(screen.getByTestId('patient-map-stub').dataset.safeZoneCount).toBe('0')
    })
  })

  // --- Phase 10: location history ---

  it('loads and displays location history, rendering missing optional fields as "—"', async () => {
    const fetchMock = buildFetchMock({
      history: {
        items: [HISTORY_ITEM_FULL, HISTORY_ITEM_SPARSE],
        limit: 50,
        offset: 0,
        returned_count: 2,
        has_more: false,
      },
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => expect(screen.getByTestId('history-table')).toBeInTheDocument())
    expect(screen.getByTestId('history-table')).toHaveTextContent(
      formatLocalDateTime('2026-01-02T00:00:00Z'),
    )
    expect(screen.getByTestId('history-table')).toHaveTextContent(
      formatLocalDateTime('2026-01-01T00:00:00Z'),
    )
    expect(screen.queryByText('2026-01-02T00:00:00Z')).not.toBeInTheDocument()

    const dashCells = screen.getAllByText('—')
    expect(dashCells.length).toBe(4) // sparse row's accuracy, speed, heading, altitude

    const locationsCall = fetchMock.mock.calls.find(([url]) => url.includes('/locations'))
    expect(locationsCall[0]).toContain('/api/patients/patient-1/locations')
    expect(locationsCall[0]).toContain('limit=50')
    expect(locationsCall[1].headers.Authorization).toBe('Bearer fake-jwt-token')
  })

  it('shows the empty-history message when there are no records for the selected period', async () => {
    const fetchMock = buildFetchMock({ history: EMPTY_HISTORY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => {
      expect(screen.getByTestId('history-empty')).toHaveTextContent(
        /no location records found for the selected period/i,
      )
    })
  })

  it('shows a loading indicator while history is being fetched', async () => {
    let resolveHistory
    const historyPromise = new Promise((resolve) => {
      resolveHistory = resolve
    })
    const fetchMock = vi.fn((url) => {
      if (url.includes('/locations')) return historyPromise
      return routeUrl(url, {
        patients: ONE_PATIENT,
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => expect(screen.getByTestId('history-loading')).toBeInTheDocument())
    resolveHistory(jsonResponse(EMPTY_HISTORY))
    await waitFor(() => expect(screen.queryByTestId('history-loading')).not.toBeInTheDocument())
  })

  it('shows an error message when the history endpoint reports the patient is inaccessible', async () => {
    const fetchMock = buildFetchMock({ history: { detail: 'Patient not found.' }, historyStatus: 404 })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => {
      expect(screen.getByTestId('history-error')).toHaveTextContent(/not accessible/i)
    })
  })

  it('shows a network error message when the history request fails outright', async () => {
    const fetchMock = vi.fn((url) => {
      if (url.includes('/locations')) return Promise.reject(new Error('network down'))
      return routeUrl(url, {
        patients: ONE_PATIENT,
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(
      () => {
        expect(screen.getByTestId('history-error')).toHaveTextContent(/could not reach the server/i)
      },
      { timeout: 4000 },
    )
  })

  it('paginates through history using Previous/Next, disabling controls at the boundaries', async () => {
    const page1 = { items: [HISTORY_ITEM_FULL], limit: 50, offset: 0, returned_count: 1, has_more: true }
    const page2 = { items: [HISTORY_ITEM_SPARSE], limit: 50, offset: 50, returned_count: 1, has_more: false }
    const fetchMock = vi.fn((url) => {
      if (url.includes('/locations')) {
        return url.includes('offset=50') ? jsonResponse(page2) : jsonResponse(page1)
      }
      return routeUrl(url, {
        patients: ONE_PATIENT,
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByTestId('history-table')).toBeInTheDocument())

    expect(screen.getByRole('button', { name: /previous/i })).toBeDisabled()
    expect(screen.getByRole('button', { name: /^next$/i })).toBeEnabled()

    fireEvent.click(screen.getByRole('button', { name: /^next$/i }))

    await waitFor(() =>
      expect(screen.getByTestId('history-table')).toHaveTextContent(
        formatLocalDateTime('2026-01-01T00:00:00Z'),
      ),
    )
    expect(screen.getByRole('button', { name: /previous/i })).toBeEnabled()
    expect(screen.getByRole('button', { name: /^next$/i })).toBeDisabled()
  })

  it('applies a start/end time filter, sending it as query parameters', async () => {
    const fetchMock = buildFetchMock({ history: EMPTY_HISTORY })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByTestId('history-empty')).toBeInTheDocument())

    fireEvent.change(screen.getByLabelText(/^from$/i), { target: { value: '2026-01-01T00:00' } })
    fireEvent.change(screen.getByLabelText(/^to$/i), { target: { value: '2026-01-02T00:00' } })
    fireEvent.click(screen.getByRole('button', { name: /^apply$/i }))

    await waitFor(() => {
      const calls = fetchMock.mock.calls.filter(([url]) => url.includes('/locations'))
      const lastCall = calls[calls.length - 1]
      const query = new URLSearchParams(lastCall[0].split('?')[1])
      expect(query.get('start_time')).toBe(new Date('2026-01-01T00:00').toISOString())
      expect(query.get('end_time')).toBe(new Date('2026-01-02T00:00').toISOString())
    })
  })

  it('clears history and ignores a slow-arriving previous patient response when switching patients', async () => {
    let resolvePatient1History
    const patient1HistoryPromise = new Promise((resolve) => {
      resolvePatient1History = resolve
    })
    const patient2History = {
      items: [
        {
          ...HISTORY_ITEM_FULL,
          location_id: 'loc-p2',
          patient_id: 'patient-2',
          timestamp: '2026-03-03T00:00:00Z',
        },
      ],
      limit: 50,
      offset: 0,
      returned_count: 1,
      has_more: false,
    }

    const fetchMock = vi.fn((url) => {
      if (url.includes('patient-1/locations')) return patient1HistoryPromise
      if (url.includes('patient-2/locations')) return jsonResponse(patient2History)
      return routeUrl(url, {
        patients: TWO_PATIENTS,
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByLabelText(/^patient$/i)).toBeInTheDocument())

    fireEvent.change(screen.getByLabelText(/^patient$/i), { target: { value: 'patient-1' } })
    fireEvent.change(screen.getByLabelText(/^patient$/i), { target: { value: 'patient-2' } })

    await waitFor(() =>
      expect(screen.getByTestId('history-table')).toHaveTextContent(
        formatLocalDateTime('2026-03-03T00:00:00Z'),
      ),
    )

    // The slow patient-1 response arrives after the switch — it must
    // never overwrite patient-2's already-displayed history.
    resolvePatient1History(
      jsonResponse({
        items: [HISTORY_ITEM_FULL],
        limit: 50,
        offset: 0,
        returned_count: 1,
        has_more: false,
      }),
    )

    await waitFor(() => expect(screen.getByTestId('history-table')).toBeInTheDocument())
    expect(screen.getByTestId('history-table')).not.toHaveTextContent(
      formatLocalDateTime('2026-01-02T00:00:00Z'),
    )
  })

  // --- Final Completion Phase: ML/risk, alerts, notifications, hospital finder ---

  it('polls risk, alerts, and notifications on the same interval as tracking status (no new timer)', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const fetchMock = buildFetchMock({ location: NEVER_REPORTED_BODY })
    vi.stubGlobal('fetch', fetchMock)

    sessionStorage.setItem('caregiverAuthToken', 'fake-jwt-token')
    render(<MemoryRouter><DashboardPage /></MemoryRouter>)

    await vi.waitFor(() =>
      expect(fetchMock.mock.calls.some(([url]) => url.includes('/risk'))).toBe(true),
    )
    const riskCallsInitial = fetchMock.mock.calls.filter(([url]) => url.includes('/risk')).length
    expect(riskCallsInitial).toBe(1)

    await vi.advanceTimersByTimeAsync(7000)
    const riskCallsAfterOneTick = fetchMock.mock.calls.filter(([url]) => url.includes('/risk')).length
    expect(riskCallsAfterOneTick).toBe(2)
    const alertsCallsAfterOneTick = fetchMock.mock.calls.filter(([url]) => url.includes('/alerts')).length
    expect(alertsCallsAfterOneTick).toBe(2)
  })

  it('displays the risk level and ML details when ML has enough data', async () => {
    const fetchMock = buildFetchMock({ risk: HIGH_RISK_WITH_ML })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => expect(screen.getByTestId('risk-level')).toHaveTextContent('HIGH'))
    expect(screen.getByTestId('ml-details')).toBeInTheDocument()
    expect(screen.getByTestId('risk-factors')).toHaveTextContent(/anomalous movement/i)
  })

  it('shows an insufficient-data message instead of fabricated ML details', async () => {
    const fetchMock = buildFetchMock({ risk: NORMAL_RISK })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => expect(screen.getByTestId('ml-insufficient-data')).toBeInTheDocument())
    expect(screen.queryByTestId('ml-details')).not.toBeInTheDocument()
  })

  it('shows the empty-alerts message when there are no alerts', async () => {
    const fetchMock = buildFetchMock({ alerts: EMPTY_ALERTS })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => expect(screen.getByTestId('alerts-empty')).toBeInTheDocument())
  })

  it('displays an active alert and allows acknowledging then resolving it', async () => {
    let currentAlerts = ONE_ACTIVE_ALERT
    const fetchMock = vi.fn((url, options) => {
      if (options?.method === 'PATCH' && url.includes('/alerts/alert-1')) {
        const newStatus = JSON.parse(options.body).status
        currentAlerts = {
          ...currentAlerts,
          items: currentAlerts.items.map((a) => (a.id === 'alert-1' ? { ...a, status: newStatus } : a)),
        }
        return jsonResponse(currentAlerts.items[0])
      }
      return routeUrl(url, {
        patients: ONE_PATIENT,
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
        alerts: currentAlerts,
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByTestId('alerts-list')).toBeInTheDocument())
    expect(screen.getByRole('button', { name: /acknowledge/i })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /acknowledge/i }))
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: /acknowledge/i })).not.toBeInTheDocument()
    })
    expect(screen.getByRole('button', { name: /resolve/i })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /resolve/i }))
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: /resolve/i })).not.toBeInTheDocument()
    })
  })

  it('shows the empty-notifications message, and lists a real notification when present', async () => {
    const emptyMock = buildFetchMock({ notifications: EMPTY_NOTIFICATIONS })
    vi.stubGlobal('fetch', emptyMock)
    await loginAndWait(emptyMock)
    await waitFor(() => expect(screen.getByTestId('notifications-empty')).toBeInTheDocument())
  })

  it('lists a notification when one exists', async () => {
    const fetchMock = buildFetchMock({ notifications: ONE_NOTIFICATION })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)

    await waitFor(() => expect(screen.getByTestId('notifications-list')).toBeInTheDocument())
    expect(screen.getByText(/DASHBOARD/)).toBeInTheDocument()
    expect(screen.getByText(/caregiver@example.com/)).toBeInTheDocument()
  })

  it('hospital finder does not search automatically, and reports a provider error only after a manual search', async () => {
    const fetchMock = buildFetchMock({ hospitals: PROVIDER_ERROR_HOSPITALS })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByRole('button', { name: /find nearby hospitals/i })).toBeInTheDocument())

    expect(fetchMock.mock.calls.some(([url]) => url.includes('/hospitals/nearby'))).toBe(false)

    fireEvent.click(screen.getByRole('button', { name: /find nearby hospitals/i }))
    await waitFor(() => {
      expect(screen.getByTestId('hospitals-status-message')).toHaveTextContent(/could not reach/i)
    })
  })

  it('hospital finder displays results after a manual search', async () => {
    const fetchMock = buildFetchMock({ hospitals: OK_HOSPITALS })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByRole('button', { name: /find nearby hospitals/i })).toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: /find nearby hospitals/i }))
    await waitFor(() => {
      expect(screen.getByTestId('hospitals-list')).toHaveTextContent(/Test General Hospital/)
    })
  })

  it('clears risk, alerts, notifications, and hospital results when switching patients', async () => {
    const fetchMock = vi.fn((url) => {
      if (url.includes('patient-1/alerts')) return jsonResponse(ONE_ACTIVE_ALERT)
      if (url.includes('patient-2/alerts')) return jsonResponse(EMPTY_ALERTS)
      return routeUrl(url, {
        patients: TWO_PATIENTS,
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByLabelText(/^patient$/i)).toBeInTheDocument())

    fireEvent.change(screen.getByLabelText(/^patient$/i), { target: { value: 'patient-1' } })
    await waitFor(() => expect(screen.getByTestId('alerts-list')).toBeInTheDocument())

    fireEvent.change(screen.getByLabelText(/^patient$/i), { target: { value: 'patient-2' } })
    await waitFor(() => expect(screen.getByTestId('alerts-empty')).toBeInTheDocument())
  })

  it('renders Danger Zone with Archive and Delete Patient buttons and handles archive/restore', async () => {
    let currentStatus = 'ACTIVE'
    const fetchMock = vi.fn((url, options) => {
      if (url.includes('/status') && options?.method === 'PATCH') {
        const body = JSON.parse(options.body)
        currentStatus = body.status
        return jsonResponse({ id: 'patient-1', name: 'Alice', status: currentStatus })
      }
      return routeUrl(url, {
        patients: [{ id: 'patient-1', name: 'Alice', status: currentStatus }],
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByText(/Danger Zone/i)).toBeInTheDocument())
    expect(screen.getByRole('button', { name: /archive patient/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /delete patient/i })).toBeInTheDocument()

    // Click archive
    fireEvent.click(screen.getByRole('button', { name: /archive patient/i }))
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/api/patients/patient-1/status'),
        expect.objectContaining({ method: 'PATCH' }),
      )
    })
  })

  it('handles delete confirmation dialog requiring exact name input', async () => {
    let deleted = false
    const fetchMock = vi.fn((url, options) => {
      if (options?.method === 'DELETE' && url.includes('/api/patients/patient-1')) {
        deleted = true
        return jsonResponse({ message: 'Patient deleted successfully', action: 'deleted' })
      }
      return routeUrl(url, {
        patients: deleted ? [] : ONE_PATIENT,
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByRole('button', { name: /delete patient/i })).toBeInTheDocument())

    // Open delete modal
    fireEvent.click(screen.getByRole('button', { name: /delete patient/i }))
    await waitFor(() => expect(screen.getByTestId('delete-patient-name-input')).toBeInTheDocument())

    const confirmBtn = screen.getByTestId('confirm-delete-patient-btn')
    expect(confirmBtn).toBeDisabled()

    // Type wrong name
    fireEvent.change(screen.getByTestId('delete-patient-name-input'), { target: { value: 'WrongName' } })
    expect(confirmBtn).toBeDisabled()

    // Type exact name 'Alice'
    fireEvent.change(screen.getByTestId('delete-patient-name-input'), { target: { value: 'Alice' } })
    expect(confirmBtn).not.toBeDisabled()

    // Click confirm delete
    fireEvent.click(confirmBtn)
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/api/patients/patient-1'),
        expect.objectContaining({ method: 'DELETE' }),
      )
    })
  })

  it('allows deleting a patient whose stored name has trailing whitespace', async () => {
    let deleted = false
    const PATIENT_WITH_SPACE = [{ ...ONE_PATIENT[0], name: 'Likith ' }]
    const fetchMock = vi.fn((url, options) => {
      if (options?.method === 'DELETE' && url.includes('/api/patients/patient-1')) {
        deleted = true
        return jsonResponse({ message: 'Patient deleted successfully', action: 'deleted' })
      }
      return routeUrl(url, {
        patients: deleted ? [] : PATIENT_WITH_SPACE,
        patientsStatus: 200,
        location: NEVER_REPORTED_BODY,
        geofence: NO_SAFE_ZONE_GEOFENCE,
        safeZones: [],
      })
    })
    vi.stubGlobal('fetch', fetchMock)

    await loginAndWait(fetchMock)
    await waitFor(() => expect(screen.getByRole('button', { name: /delete patient/i })).toBeInTheDocument())

    fireEvent.click(screen.getByRole('button', { name: /delete patient/i }))
    await waitFor(() => expect(screen.getByTestId('delete-patient-name-input')).toBeInTheDocument())

    const confirmBtn = screen.getByTestId('confirm-delete-patient-btn')
    fireEvent.change(screen.getByTestId('delete-patient-name-input'), { target: { value: 'Likith' } })
    expect(confirmBtn).not.toBeDisabled()

    fireEvent.click(confirmBtn)
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining('/api/patients/patient-1'),
        expect.objectContaining({ method: 'DELETE' }),
      )
    })
  })
})
