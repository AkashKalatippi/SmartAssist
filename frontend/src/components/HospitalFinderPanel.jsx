/**
 * Nearby-hospital search for the caregiver tracking page.
 * Backed by OpenStreetMap's Overpass API — no API key required.
 * Enhanced in v2 with emergency badge, phone, website, and directions.
 */
const STATUS_MESSAGES = {
  NO_LOCATION: 'This patient has not reported a location yet.',
  PROVIDER_ERROR: 'Could not reach the hospital search provider. Try again later.',
  EXPANDED: 'Expanded search radius to locate nearest medical facilities.',
  NO_RESULTS: 'No medical facilities found within search radius.',
}

export default function HospitalFinderPanel({ hospitals = [], status, loading, error, onSearch }) {
  return (
    <section aria-label="Hospital finder" className="space-y-4">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-bold text-slate-800 m-0">Nearby Hospitals & Clinics</h2>
        <button
          type="button"
          onClick={onSearch}
          disabled={loading}
          className="px-3.5 py-1.5 text-xs font-semibold rounded-xl bg-teal-600 hover:bg-teal-700 text-white disabled:opacity-50 transition-colors cursor-pointer"
        >
          {loading ? 'Searching...' : 'Find nearby hospitals'}
        </button>
      </div>

      {loading && <p data-testid="hospitals-loading" className="text-xs text-slate-500 animate-pulse">Searching for nearby hospitals...</p>}
      {error && <p data-testid="hospitals-error" className="text-xs text-rose-600 font-medium">{error}</p>}

      {!loading && !error && status && status !== 'OK' && status !== 'EXPANDED' && (
        <p data-testid="hospitals-status-message" className="text-xs text-slate-500">{STATUS_MESSAGES[status] || status}</p>
      )}

      {!loading && !error && (status === 'OK' || status === 'EXPANDED') && hospitals.length === 0 && (
        <p data-testid="hospitals-empty" className="text-xs text-slate-500">No hospitals found within the search radius.</p>
      )}

      {hospitals.length > 0 && (
        <ul data-testid="hospitals-list" className="space-y-2.5 list-none p-0 m-0">
          {hospitals.map((hospital) => (
            <li
              key={hospital.place_id || hospital.osm_id}
              className="p-3 rounded-xl border border-slate-200/80 bg-white hover:border-teal-200 transition-colors text-xs"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <strong className="text-slate-900 font-bold">{hospital.name}</strong>
                    {hospital.has_emergency && (
                      <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-rose-100 text-rose-700 border border-rose-200">
                        Emergency
                      </span>
                    )}
                    {hospital.is_clinic && (
                      <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-sky-50 text-sky-700 border border-sky-200">
                        Clinic
                      </span>
                    )}
                  </div>
                  <span className="text-slate-500 font-medium"> — {Math.round(hospital.distance_meters)} m away</span>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {hospital.phone && (
                    <a
                      href={`tel:${hospital.phone}`}
                      className="px-2 py-1 rounded-lg bg-teal-50 hover:bg-teal-100 text-teal-700 font-semibold text-[11px] transition-colors"
                    >
                      Call
                    </a>
                  )}
                  {hospital.directions_google && (
                    <a
                      href={hospital.directions_google}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="px-2 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 text-slate-700 font-semibold text-[11px] transition-colors"
                    >
                      Directions
                    </a>
                  )}
                </div>
              </div>

              {hospital.address && <p className="text-slate-500 mt-1 m-0">{hospital.address}</p>}
              {hospital.opening_hours && (
                <p className="text-[11px] text-slate-400 mt-0.5 m-0">Hours: {hospital.opening_hours}</p>
              )}
              {hospital.rating != null && <span> · Rating: {hospital.rating}</span>}
              {hospital.open_now != null && (
                <span> · {hospital.open_now ? 'Open now' : 'Closed now'}</span>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
