import { Clock, MapPin, RefreshCw, Compass } from 'lucide-react'
import { formatLocalDateTime, formatRelativeTime } from '../lib/format'

/**
 * Historical GPS record list + time-range filter + pagination controls
 * for the caregiver tracking page.
 *
 * A missing/nullable numeric field is rendered as "—" rather than
 * fabricated as 0 or omitted silently.
 */
const DASH = '—'

function formatNumber(value, unit = '', decimals = null) {
  if (value == null || Number.isNaN(Number(value))) return DASH
  const num = Number(value)
  const formatted = decimals !== null ? num.toFixed(decimals) : num
  return `${formatted}${unit}`
}

export default function LocationHistoryPanel({
  items,
  loading,
  error,
  hasMore,
  offset,
  startInput,
  endInput,
  onStartInputChange,
  onEndInputChange,
  onApplyFilters,
  onRefresh,
  onPrevious,
  onNext,
}) {
  return (
    <section aria-label="Location history" className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-extrabold text-slate-900 m-0 flex items-center gap-2">
            <Clock className="w-4 h-4 text-teal-600" /> Location History
          </h2>
          <p className="text-xs text-slate-500 m-0 mt-0.5">
            Recorded GPS fixes in chronological order (local time).
          </p>
        </div>
      </div>

      <form
        onSubmit={(event) => {
          event.preventDefault()
          onApplyFilters()
        }}
        className="p-3.5 rounded-2xl bg-slate-50 border border-slate-200/80 flex flex-wrap items-end gap-3"
      >
        <div className="flex-1 min-w-[175px]">
          <label
            htmlFor="history-start-time"
            className="block text-[11px] font-bold uppercase tracking-wider text-slate-600 mb-1"
          >
            From
          </label>
          <input
            id="history-start-time"
            type="datetime-local"
            value={startInput}
            onChange={(event) => onStartInputChange(event.target.value)}
            className="w-full px-3 py-2 min-h-[40px] rounded-xl border border-slate-200 bg-white text-xs text-slate-800 focus:outline-hidden focus:border-teal-500"
          />
        </div>

        <div className="flex-1 min-w-[175px]">
          <label
            htmlFor="history-end-time"
            className="block text-[11px] font-bold uppercase tracking-wider text-slate-600 mb-1"
          >
            To
          </label>
          <input
            id="history-end-time"
            type="datetime-local"
            value={endInput}
            onChange={(event) => onEndInputChange(event.target.value)}
            className="w-full px-3 py-2 min-h-[40px] rounded-xl border border-slate-200 bg-white text-xs text-slate-800 focus:outline-hidden focus:border-teal-500"
          />
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <button
            type="submit"
            disabled={loading}
            className="px-4 py-2 min-h-[40px] rounded-xl bg-teal-600 hover:bg-teal-700 disabled:opacity-50 text-white text-xs font-bold shadow-xs transition-colors cursor-pointer"
          >
            Apply
          </button>
          <button
            type="button"
            onClick={onRefresh}
            disabled={loading}
            className="px-3.5 py-2 min-h-[40px] rounded-xl bg-white hover:bg-slate-100 border border-slate-200 disabled:opacity-50 text-slate-700 text-xs font-bold transition-colors cursor-pointer inline-flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </form>

      {loading && (
        <div
          data-testid="history-loading"
          className="p-6 text-center text-slate-400 text-xs font-semibold bg-slate-50 rounded-2xl border border-slate-200"
        >
          Loading location history...
        </div>
      )}

      {error && (
        <div
          data-testid="history-error"
          role="alert"
          className="p-4 rounded-2xl bg-rose-50 text-rose-700 text-xs font-semibold border border-rose-200"
        >
          {error}
        </div>
      )}

      {!loading && !error && items.length === 0 && (
        <div
          data-testid="history-empty"
          className="p-8 text-center text-slate-500 text-xs bg-slate-50 rounded-2xl border border-slate-200 space-y-1"
        >
          <Compass className="w-7 h-7 text-slate-300 mx-auto" />
          <p className="font-semibold m-0">No location records found for the selected period.</p>
        </div>
      )}

      {items.length > 0 && (
        <div className="bg-white rounded-2xl border border-slate-200/80 shadow-xs overflow-hidden space-y-3">
          <div className="overflow-x-auto">
            <table data-testid="history-table" className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="bg-slate-50 border-b border-slate-200 text-[11px] font-bold uppercase tracking-wider text-slate-500">
                  <th className="py-3 px-4 whitespace-nowrap">Timestamp</th>
                  <th className="py-3 px-4 whitespace-nowrap">Latitude</th>
                  <th className="py-3 px-4 whitespace-nowrap">Longitude</th>
                  <th className="py-3 px-4 whitespace-nowrap">Accuracy</th>
                  <th className="py-3 px-4 whitespace-nowrap">Speed</th>
                  <th className="py-3 px-4 whitespace-nowrap">Heading</th>
                  <th className="py-3 px-4 whitespace-nowrap">Altitude</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {items.map((item) => (
                  <tr key={item.location_id} className="hover:bg-slate-50/70 transition-colors">
                    <td className="py-3 px-4 whitespace-nowrap">
                      <span className="font-semibold text-slate-800 block">
                        {formatLocalDateTime(item.timestamp)}
                      </span>
                      <span className="text-[11px] text-slate-400">
                        {formatRelativeTime(item.timestamp)}
                      </span>
                    </td>
                    <td className="py-3 px-4 font-mono text-slate-700 whitespace-nowrap">
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="w-3 h-3 text-teal-600" />
                        {item.latitude != null ? Number(item.latitude).toFixed(5) : DASH}
                      </span>
                    </td>
                    <td className="py-3 px-4 font-mono text-slate-700 whitespace-nowrap">
                      {item.longitude != null ? Number(item.longitude).toFixed(5) : DASH}
                    </td>
                    <td className="py-3 px-4 text-slate-700 whitespace-nowrap tabular-nums">
                      {formatNumber(item.accuracy, ' m', 0)}
                    </td>
                    <td className="py-3 px-4 text-slate-700 whitespace-nowrap tabular-nums">
                      {formatNumber(item.speed, ' m/s', 1)}
                    </td>
                    <td className="py-3 px-4 text-slate-700 whitespace-nowrap tabular-nums">
                      {formatNumber(item.heading, '°', 0)}
                    </td>
                    <td className="py-3 px-4 text-slate-700 whitespace-nowrap tabular-nums">
                      {formatNumber(item.altitude, ' m', 1)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 bg-slate-50/70 border-t border-slate-100 text-xs">
            <p className="text-slate-500 font-medium m-0">
              Showing records <strong className="text-slate-800">{offset + 1}</strong>&ndash;
              <strong className="text-slate-800">{offset + items.length}</strong>
            </p>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onPrevious}
                disabled={loading || offset === 0}
                className="px-3.5 py-1.5 min-h-[38px] rounded-xl border border-slate-200 bg-white hover:bg-slate-100 disabled:opacity-40 text-slate-700 font-bold transition-colors cursor-pointer"
              >
                Previous
              </button>
              <button
                type="button"
                onClick={onNext}
                disabled={loading || !hasMore}
                className="px-3.5 py-1.5 min-h-[38px] rounded-xl border border-slate-200 bg-white hover:bg-slate-100 disabled:opacity-40 text-slate-700 font-bold transition-colors cursor-pointer"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  )
}
