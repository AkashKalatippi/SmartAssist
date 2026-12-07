import { Users, ShieldAlert, Radio, Activity, Phone, MessageSquare, Navigation } from 'lucide-react'
import { platform } from '../platform'
import { formatRelativeTime } from '../lib/format'

/**
 * Top Overview KPI strip + Caregiver quick actions rendered above the
 * main 3-pane Caregiver dashboard workspace.
 */
export default function CaregiverOverviewStrip({
  patients = [],
  selectedPatient = null,
  trackingStatus = null,
  geofenceStatus = null,
  alerts = [],
  sseLive = false,
  onJumpToTab,
}) {
  const activePatientsCount = patients.filter((p) => p.status !== 'ARCHIVED').length
  const activeAlerts = alerts.filter((a) => a.status === 'ACTIVE' || a.status === 'ESCALATED')
  const criticalAlertsCount = activeAlerts.filter((a) => a.severity === 'CRITICAL' || a.severity === 'HIGH').length

  const isOutside = geofenceStatus?.overall_status === 'OUTSIDE'
  const isApproaching = !isOutside && Boolean(geofenceStatus?.approaching_boundary)
  const safetyLabel = isOutside
    ? 'Outside Safe Area'
    : isApproaching
      ? 'Approaching Edge'
      : geofenceStatus?.overall_status === 'INSIDE'
        ? 'Inside Safe Zone'
        : 'Waiting for Fix'

  const lat = trackingStatus?.latest_location?.latitude
  const lng = trackingStatus?.latest_location?.longitude

  return (
    <section aria-label="Caregiver overview summary" className="space-y-3">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-teal-50 text-teal-600 flex items-center justify-center shrink-0">
            <Users className="w-5 h-5" />
          </div>
          <div className="min-w-0">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 block">
              Monitored
            </span>
            <strong className="text-lg font-black text-slate-900">
              {activePatientsCount} Active
            </strong>
          </div>
        </div>

        <button
          type="button"
          onClick={() => onJumpToTab && onJumpToTab('alerts')}
          className={`text-left rounded-2xl p-4 border shadow-xs flex items-center gap-3 transition-colors cursor-pointer ${
            activeAlerts.length > 0
              ? 'bg-rose-50/70 border-rose-200 hover:bg-rose-50'
              : 'bg-white border-slate-200/80 hover:border-slate-300'
          }`}
        >
          <div
            className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${
              activeAlerts.length > 0 ? 'bg-rose-100 text-rose-600' : 'bg-emerald-50 text-emerald-600'
            }`}
          >
            <ShieldAlert className="w-5 h-5" />
          </div>
          <div className="min-w-0">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 block">
              Open Alerts
            </span>
            <strong className={`text-lg font-black ${activeAlerts.length > 0 ? 'text-rose-700' : 'text-slate-900'}`}>
              {activeAlerts.length}
              {criticalAlertsCount > 0 ? ` (${criticalAlertsCount} urgent)` : ''}
            </strong>
          </div>
        </button>

        <div
          className={`rounded-2xl p-4 border shadow-xs flex items-center gap-3 ${
            isOutside
              ? 'bg-rose-50/80 border-rose-200'
              : isApproaching
                ? 'bg-amber-50/80 border-amber-200'
                : 'bg-white border-slate-200/80'
          }`}
        >
          <div
            className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${
              isOutside
                ? 'bg-rose-100 text-rose-600'
                : isApproaching
                  ? 'bg-amber-100 text-amber-600'
                  : 'bg-sky-50 text-sky-600'
            }`}
          >
            <Activity className="w-5 h-5" />
          </div>
          <div className="min-w-0">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 block">
              Safety Status
            </span>
            <strong className="text-sm sm:text-base font-black text-slate-900 truncate block">
              {selectedPatient ? safetyLabel : 'Select a patient'}
            </strong>
          </div>
        </div>

        <div className="bg-white rounded-2xl p-4 border border-slate-200/80 shadow-xs flex items-center gap-3">
          <div
            className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${
              sseLive ? 'bg-teal-50 text-teal-600' : 'bg-slate-100 text-slate-500'
            }`}
          >
            <Radio className={`w-5 h-5 ${sseLive ? 'animate-pulse' : ''}`} />
          </div>
          <div className="min-w-0">
            <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 block">
              Telemetry Stream
            </span>
            <strong className="text-sm font-black text-slate-900 block truncate">
              {sseLive ? 'Live Stream' : 'Auto-Sync Active'}
            </strong>
            {trackingStatus?.last_seen_at && (
              <span className="text-[11px] text-slate-400 block truncate">
                Seen {formatRelativeTime(trackingStatus.last_seen_at)}
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Quick Action Bar for selected patient */}
      {selectedPatient && (
        <div className="flex flex-wrap items-center gap-2">
          {selectedPatient.emergency_contact_phone && (
            <a
              href={`tel:${selectedPatient.emergency_contact_phone}`}
              className="px-3.5 py-2 min-h-[40px] rounded-xl bg-white hover:bg-teal-50 border border-slate-200 hover:border-teal-300 text-slate-800 text-xs font-bold inline-flex items-center gap-1.5 shadow-2xs no-underline transition-colors"
            >
              <Phone className="w-3.5 h-3.5 text-teal-600" />
              Call Contact
            </a>
          )}
          <button
            type="button"
            onClick={() => onJumpToTab && onJumpToTab('messages')}
            className="px-3.5 py-2 min-h-[40px] rounded-xl bg-white hover:bg-teal-50 border border-slate-200 hover:border-teal-300 text-slate-800 text-xs font-bold inline-flex items-center gap-1.5 shadow-2xs cursor-pointer transition-colors"
          >
            <MessageSquare className="w-3.5 h-3.5 text-teal-600" />
            Send Message
          </button>
          {lat != null && lng != null && (
            <button
              type="button"
              onClick={() => platform.openExternal.openDirections(lat, lng)}
              className="px-3.5 py-2 min-h-[40px] rounded-xl bg-white hover:bg-sky-50 border border-slate-200 hover:border-sky-300 text-slate-800 text-xs font-bold inline-flex items-center gap-1.5 shadow-2xs cursor-pointer transition-colors"
            >
              <Navigation className="w-3.5 h-3.5 text-sky-600" />
              Open in Maps
            </button>
          )}
        </div>
      )}
    </section>
  )
}
