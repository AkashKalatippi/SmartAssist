import { useState, useMemo } from 'react'
import {
  AlertTriangle,
  ShieldAlert,
  Activity,
  Clock,
  CheckCircle2,
  AlertOctagon,
  HeartPulse,
  Battery,
  Search,
  Eye,
  Compass,
  CheckCheck,
} from 'lucide-react'

import {
  getAlertTitle,
  getSeverityStyle,
  getStatusStyle,
  normalizeAlertType,
} from '../lib/alerts'
import {
  formatLocalDateTime,
  formatRelativeTime,
  formatFriendlyEnum,
} from '../lib/format'

function getAlertIcon(type) {
  const norm = normalizeAlertType(type)
  switch (norm) {
    case 'LEFT_SAFE_ZONE':
    case 'APPROACHING_SAFE_ZONE_BOUNDARY':
      return ShieldAlert
    case 'RETURNED_TO_SAFE_ZONE':
      return CheckCircle2
    case 'ABNORMAL_MOVEMENT':
      return Activity
    case 'HIGH_RISK':
      return AlertTriangle
    case 'LOCATION_UPDATES_STOPPED':
    case 'SHARING_STOPPED':
      return Clock
    case 'UPDATES_RESUMED':
      return CheckCircle2
    case 'LOW_BATTERY':
    case 'CRITICAL_BATTERY':
      return Battery
    case 'SOS':
      return AlertOctagon
    case 'SOS_CANCELLED':
      return CheckCircle2
    case 'MEDICATION_MISSED':
      return HeartPulse
    case 'VEHICLE_TRAVEL':
    case 'OVERSPEED':
      return Compass
    default:
      return AlertTriangle
  }
}

export default function AlertsPanel({
  alerts = [],
  loading = false,
  error = '',
  busyAlertId = null,
  onAcknowledge,
  onResolve,
  onViewDetails,
}) {
  const [filterStatus, setFilterStatus] = useState('ALL')
  const [filterSeverity, setFilterSeverity] = useState('ALL')
  const [searchQuery, setSearchQuery] = useState('')
  const [bulkBusy, setBulkBusy] = useState(false)

  const filteredAlerts = useMemo(() => {
    return alerts.filter((a) => {
      if (filterStatus !== 'ALL' && a.status !== filterStatus) return false
      if (filterSeverity !== 'ALL' && String(a.severity || '').toUpperCase() !== filterSeverity) return false
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase()
        const title = getAlertTitle(a.alert_type).toLowerCase()
        const reason = (a.reason || '').toLowerCase()
        return title.includes(q) || reason.includes(q)
      }
      return true
    })
  }, [alerts, filterStatus, filterSeverity, searchQuery])

  const activeVisibleAlerts = useMemo(
    () => filteredAlerts.filter((a) => a.status === 'ACTIVE'),
    [filteredAlerts],
  )

  const handleAcknowledgeVisible = async () => {
    if (!onAcknowledge || bulkBusy || activeVisibleAlerts.length === 0) return
    setBulkBusy(true)
    try {
      for (const item of activeVisibleAlerts) {
        await onAcknowledge(item.id)
      }
    } finally {
      setBulkBusy(false)
    }
  }

  return (
    <section aria-label="Alerts" className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-slate-800 m-0">Security &amp; Health Alerts</h2>
          <p className="text-xs text-slate-500 m-0">
            Real-time critical events, geofence breaches, and device anomalies.
          </p>
        </div>

        {/* Status Filter Chips */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 sm:pb-0">
          {[
            { id: 'ALL', label: `All (${alerts.length})` },
            { id: 'ACTIVE', label: `Active (${alerts.filter((a) => a.status === 'ACTIVE').length})` },
            { id: 'ACKNOWLEDGED', label: 'In Review' },
            { id: 'RESOLVED', label: 'Completed' },
          ].map((chip) => (
            <button
              key={chip.id}
              type="button"
              onClick={() => setFilterStatus(chip.id)}
              className={`px-2.5 py-1.5 min-h-[34px] rounded-lg text-xs font-bold transition-colors cursor-pointer whitespace-nowrap ${
                filterStatus === chip.id
                  ? 'bg-slate-900 text-white shadow-xs'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
              }`}
            >
              {chip.label}
            </button>
          ))}
        </div>
      </div>

      {/* Severity filter + Bulk action bar */}
      {alerts.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1 overflow-x-auto" aria-label="Filter alerts by severity">
            {['ALL', 'CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((sev) => (
              <button
                key={sev}
                type="button"
                onClick={() => setFilterSeverity(sev)}
                className={`px-2.5 py-1 rounded-full text-[11px] font-bold transition-colors cursor-pointer whitespace-nowrap ${
                  filterSeverity === sev
                    ? 'bg-teal-600 text-white'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {sev === 'ALL' ? 'All Severities' : formatFriendlyEnum(sev)}
              </button>
            ))}
          </div>

          {activeVisibleAlerts.length > 1 && onAcknowledge && (
            <button
              type="button"
              disabled={bulkBusy}
              onClick={handleAcknowledgeVisible}
              className="px-3 py-1.5 rounded-xl bg-amber-50 hover:bg-amber-100 border border-amber-200 text-amber-800 font-bold text-xs transition-colors cursor-pointer inline-flex items-center gap-1.5 disabled:opacity-50"
            >
              <CheckCheck className="w-3.5 h-3.5" />
              {bulkBusy ? 'Updating...' : `Mark ${activeVisibleAlerts.length} reviewed`}
            </button>
          )}
        </div>
      )}

      {/* Search Input */}
      {alerts.length > 5 && (
        <div className="relative">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            placeholder="Search alerts by type or reason..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full pl-9 pr-3 py-2 text-xs rounded-xl border border-slate-200 bg-white focus:outline-hidden focus:border-teal-500 transition-colors"
          />
        </div>
      )}

      {loading && alerts.length === 0 && (
        <div
          data-testid="alerts-loading"
          className="p-8 text-center text-slate-400 text-xs bg-slate-50 rounded-2xl border border-slate-200"
        >
          Loading alerts...
        </div>
      )}

      {error && (
        <div
          data-testid="alerts-error"
          className="p-4 rounded-2xl bg-rose-50 text-rose-700 text-xs font-semibold border border-rose-200"
        >
          {error}
        </div>
      )}

      {!loading && !error && alerts.length === 0 && (
        <div
          data-testid="alerts-empty"
          className="p-8 text-center text-slate-500 text-xs bg-slate-50 rounded-2xl border border-slate-200"
        >
          <CheckCircle2 className="w-8 h-8 text-emerald-500 mx-auto mb-2 opacity-80" />
          No alerts for this patient.
        </div>
      )}

      {alerts.length > 0 && (
        <ul data-testid="alerts-list" className="space-y-3 list-none p-0 m-0">
          {filteredAlerts.length === 0 ? (
            <li className="p-6 text-center text-slate-400 text-xs bg-slate-50 rounded-2xl border border-slate-200">
              No alerts match the selected filter.
            </li>
          ) : (
            filteredAlerts.map((alert) => {
              const Icon = getAlertIcon(alert.alert_type)
              const isBusy = busyAlertId === alert.id
              return (
                <li
                  key={alert.id}
                  className="p-4 bg-white rounded-2xl border border-slate-200/80 shadow-xs hover:border-slate-300 transition-all space-y-2.5"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <div className="w-9 h-9 rounded-xl bg-slate-100 text-slate-700 flex items-center justify-center shrink-0">
                        <Icon className="w-4 h-4" />
                      </div>
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <strong className="text-sm font-bold text-slate-800">
                            {getAlertTitle(alert.alert_type)}
                          </strong>
                          <span
                            className={`px-2 py-0.5 rounded-md text-[10px] font-black uppercase tracking-wider border ${getSeverityStyle(
                              alert.severity,
                            )}`}
                          >
                            ({alert.severity})
                          </span>
                          <span
                            className={`px-2 py-0.5 rounded-md text-[10px] font-bold border ${getStatusStyle(
                              alert.status,
                            )}`}
                          >
                            {formatFriendlyEnum(alert.status)}
                          </span>
                        </div>
                        <span className="hint text-[11px] text-slate-400 mt-0.5 block">
                          Occurred: {formatLocalDateTime(alert.occurred_at)} (
                          {formatRelativeTime(alert.occurred_at)})
                        </span>
                      </div>
                    </div>

                    {/* View Details Button */}
                    {onViewDetails && (
                      <button
                        type="button"
                        onClick={() => onViewDetails(alert)}
                        className="px-2.5 py-1.5 rounded-lg border border-slate-200 hover:border-slate-300 bg-slate-50 hover:bg-slate-100 text-slate-700 font-bold text-xs transition-colors cursor-pointer flex items-center gap-1 shrink-0"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        Details
                      </button>
                    )}
                  </div>

                  <p className="text-xs text-slate-600 m-0 leading-relaxed bg-slate-50/70 p-2.5 rounded-xl border border-slate-100">
                    {alert.reason}
                  </p>

                  <div className="flex items-center justify-end gap-2 pt-1 border-t border-slate-100">
                    {alert.status === 'ACTIVE' && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => onAcknowledge(alert.id)}
                        className="px-3 py-1.5 min-h-[36px] rounded-xl bg-amber-500 hover:bg-amber-600 disabled:opacity-50 text-white font-bold text-xs transition-colors shadow-xs cursor-pointer"
                      >
                        {isBusy ? 'Updating...' : 'Acknowledge'}
                      </button>
                    )}
                    {(alert.status === 'ACTIVE' || alert.status === 'ACKNOWLEDGED') && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => onResolve(alert.id)}
                        className="px-3 py-1.5 min-h-[36px] rounded-xl bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-bold text-xs transition-colors shadow-xs cursor-pointer"
                      >
                        {isBusy ? 'Updating...' : 'Resolve'}
                      </button>
                    )}
                  </div>
                </li>
              )
            })
          )}
        </ul>
      )}
    </section>
  )
}
