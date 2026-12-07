import { useState } from 'react'
import {
  MapPin,
  Plus,
  Edit2,
  Trash2,
  AlertCircle,
} from 'lucide-react'
import LocationPicker from './LocationPicker'

/**
 * SafeZoneManager
 * Styled to match the LandingPage theme with cards, pills, and intuitive drawer/form.
 * Preserves all aria labels and data-testids for test suite compatibility.
 */
export default function SafeZoneManager({
  safeZones = [],
  safeZonesError = '',
  draftZone = null,
  draftError = '',
  draftSaving = false,
  onStartCreate,
  onStartEdit,
  onCancelDraft,
  onDraftFieldChange,
  onSaveDraft,
  onDeactivateZone,
  geofenceZoneStatuses = {}, // optional map of zone.id -> { status: 'INSIDE'|'OUTSIDE', distance_meters: number }
}) {
  const [confirmDeactivateId, setConfirmDeactivateId] = useState(null)

  return (
    <section aria-label="Safe zones" className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-sm font-black text-slate-900 m-0 flex items-center gap-2">
            <MapPin className="w-4 h-4 text-teal-600" /> Safe Zones
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Geofenced boundaries where the patient is expected to stay safely.
          </p>
        </div>

        {!draftZone && (
          <button
            type="button"
            onClick={onStartCreate}
            className="px-4 py-2 rounded-xl bg-teal-600 hover:bg-teal-700 text-white font-bold text-xs shadow-md shadow-teal-600/20 transition-all flex items-center gap-1.5 cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Add safe zone</span>
          </button>
        )}
      </div>

      {safeZonesError && (
        <div
          data-testid="safe-zones-error"
          className="p-3.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-700 text-xs font-semibold flex items-center gap-2"
        >
          <AlertCircle className="w-4 h-4 shrink-0 text-rose-600" />
          <span>{safeZonesError}</span>
        </div>
      )}

      {/* No safe zones configured callout */}
      {safeZones.length === 0 && !safeZonesError && !draftZone && (
        <div className="bg-slate-50 border border-dashed border-slate-300 rounded-2xl p-6 text-center space-y-3">
          <div className="w-12 h-12 rounded-2xl bg-teal-50 text-teal-600 flex items-center justify-center mx-auto text-xl">
            📍
          </div>
          <div>
            <h4 className="text-sm font-bold text-slate-800">No safe zones configured yet</h4>
            <p className="text-xs text-slate-500 max-w-sm mx-auto mt-1">
              Set where this patient should stay so the system can monitor movement and trigger alerts if they wander outside.
            </p>
          </div>
          <button
            type="button"
            onClick={onStartCreate}
            className="px-4 py-2 rounded-xl bg-teal-600 hover:bg-teal-700 text-white font-bold text-xs shadow-sm transition-all inline-flex items-center gap-1.5 cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" /> Set where this patient should stay
          </button>
        </div>
      )}

      {/* Active Safe Zones Cards */}
      {safeZones.length > 0 && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {safeZones.map((zone) => {
            const zoneStatus = geofenceZoneStatuses[zone.id]
            const isInside = zoneStatus?.status === 'INSIDE'
            return (
              <div
                key={zone.id}
                className="bg-white rounded-2xl p-4 border border-slate-200/90 shadow-sm flex flex-col justify-between hover:border-slate-300 transition-colors"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-sm text-slate-900">{zone.name}</span>
                      {zoneStatus && (
                        <span
                          className={`px-2 py-0.5 rounded-full text-[10px] font-extrabold uppercase tracking-wider ${
                            isInside
                              ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                              : 'bg-rose-50 text-rose-700 border border-rose-200 animate-pulse'
                          }`}
                        >
                          {zoneStatus.status}
                          {typeof zoneStatus.distance_meters === 'number' &&
                            ` (${Math.round(zoneStatus.distance_meters)}m)`}
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-slate-500 font-mono">
                      Radius: <span className="font-semibold text-slate-700">{zone.radius_meters}m</span> &bull; {Number(zone.latitude).toFixed(4)}, {Number(zone.longitude).toFixed(4)}
                    </p>
                  </div>
                </div>

                <div className="flex items-center justify-end gap-2 mt-3 pt-3 border-t border-slate-100">
                  <button
                    type="button"
                    onClick={() => onStartEdit(zone)}
                    className="px-3 py-1.5 rounded-lg text-xs font-semibold text-slate-600 hover:bg-slate-100 transition-colors flex items-center gap-1 cursor-pointer"
                  >
                    <Edit2 className="w-3 h-3" />
                    <span>Edit</span>
                  </button>

                  {confirmDeactivateId === zone.id ? (
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => {
                          onDeactivateZone(zone.id)
                          setConfirmDeactivateId(null)
                        }}
                        className="px-2.5 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-700 text-white text-xs font-bold transition-all cursor-pointer"
                      >
                        Confirm
                      </button>
                      <button
                        type="button"
                        onClick={() => setConfirmDeactivateId(null)}
                        className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-500 hover:bg-slate-100 cursor-pointer"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setConfirmDeactivateId(zone.id)}
                      className="px-3 py-1.5 rounded-lg text-xs font-semibold text-rose-600 hover:bg-rose-50 transition-colors flex items-center gap-1 cursor-pointer"
                    >
                      <Trash2 className="w-3 h-3" />
                      <span>Deactivate</span>
                    </button>
                  )}
                </div>
              </div>
            )
          })}
        </div>
      )}

      {/* Draft Safe Zone Form / Drawer */}
      {draftZone && (
        <form
          onSubmit={(event) => {
            event.preventDefault()
            onSaveDraft()
          }}
          className="bg-slate-50/90 border border-teal-200/80 rounded-3xl p-5 shadow-sm space-y-4"
        >
          <div className="flex items-center justify-between border-b border-teal-100 pb-3">
            <div>
              <h3 className="text-sm font-bold text-slate-900 m-0">
                {draftZone.id ? 'Edit safe zone' : 'New safe zone'}
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Adjust name, position, or safe radius boundary.
              </p>
            </div>
          </div>

          {/* Reusable Interactive LocationPicker */}
          <LocationPicker
            latitude={draftZone.latitude ?? 12.9716}
            longitude={draftZone.longitude ?? 77.5946}
            radiusMeters={draftZone.radiusMeters ?? 300}
            onChange={({ latitude: newLat, longitude: newLng, radiusMeters: newRad, address: newAddr }) => {
              onDraftFieldChange('latitude', newLat)
              onDraftFieldChange('longitude', newLng)
              onDraftFieldChange('radiusMeters', newRad)
              if (newAddr && (!draftZone.name || draftZone.name === 'Safe Zone' || draftZone.name === 'Home')) {
                const firstPart = newAddr.split(',')[0].trim()
                if (firstPart) onDraftFieldChange('name', firstPart)
              }
            }}
            showRadius={true}
            minRadius={10}
            maxRadius={50000}
            height="250px"
            label="Pick Location & Radius on Map"
          />

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div>
              <label htmlFor="safe-zone-name" className="block text-xs font-semibold text-slate-700 mb-1">
                Name
              </label>
              <input
                id="safe-zone-name"
                value={draftZone.name}
                onChange={(event) => onDraftFieldChange('name', event.target.value)}
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 bg-white text-xs outline-none focus:border-teal-500"
                placeholder="e.g. Home, Daycare, Park"
                required
              />
            </div>

            <div>
              <label htmlFor="safe-zone-radius" className="block text-xs font-semibold text-slate-700 mb-1">
                Radius (meters)
              </label>
              <input
                id="safe-zone-radius"
                type="number"
                min={10}
                max={50000}
                value={draftZone.radiusMeters ?? ''}
                onChange={(event) =>
                  onDraftFieldChange(
                    'radiusMeters',
                    event.target.value === '' ? null : Number(event.target.value),
                  )
                }
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 bg-white text-xs outline-none focus:border-teal-500"
                placeholder="300"
                required
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <div>
              <label htmlFor="safe-zone-latitude" className="block text-xs font-semibold text-slate-700 mb-1">
                Latitude
              </label>
              <input
                id="safe-zone-latitude"
                type="number"
                step="any"
                value={draftZone.latitude ?? ''}
                onChange={(event) =>
                  onDraftFieldChange(
                    'latitude',
                    event.target.value === '' ? null : Number(event.target.value),
                  )
                }
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 bg-white text-xs outline-none focus:border-teal-500"
                required
              />
            </div>

            <div>
              <label htmlFor="safe-zone-longitude" className="block text-xs font-semibold text-slate-700 mb-1">
                Longitude
              </label>
              <input
                id="safe-zone-longitude"
                type="number"
                step="any"
                value={draftZone.longitude ?? ''}
                onChange={(event) =>
                  onDraftFieldChange(
                    'longitude',
                    event.target.value === '' ? null : Number(event.target.value),
                  )
                }
                className="w-full px-3.5 py-2.5 rounded-xl border border-slate-200 bg-white text-xs outline-none focus:border-teal-500"
                required
              />
            </div>
          </div>

          <p className="hint text-xs text-slate-500">
            You can also click, or drag the red marker, on the map to set the center.
          </p>

          {draftError && (
            <p data-testid="draft-error" className="text-xs text-rose-600 font-bold bg-rose-50 p-2 rounded-lg border border-rose-200">
              {draftError}
            </p>
          )}

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-200">
            <button
              type="button"
              onClick={onCancelDraft}
              className="px-4 py-2 rounded-xl text-xs font-semibold text-slate-600 hover:bg-slate-200 cursor-pointer transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={draftSaving}
              className="px-5 py-2 rounded-xl bg-teal-600 hover:bg-teal-700 text-white font-bold text-xs shadow-md shadow-teal-600/20 cursor-pointer transition-all"
            >
              {draftSaving ? 'Saving...' : 'Save'}
            </button>
          </div>
        </form>
      )}
    </section>
  )
}
