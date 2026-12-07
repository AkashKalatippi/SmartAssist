import { useState, useMemo } from 'react'
import {
  Bell,
  Mail,
  Smartphone,
  Send,
  CheckCircle2,
  AlertCircle,
  Clock,
  Filter,
  ChevronLeft,
  ChevronRight,
  ShieldAlert,
} from 'lucide-react'

import {
  formatLocalDateTime,
  formatRelativeTime,
  formatFriendlyEnum,
} from '../lib/format'

function getChannelIcon(channel) {
  switch (String(channel).toUpperCase()) {
    case 'EMAIL':
      return Mail
    case 'SMS':
      return Smartphone
    case 'WEB_PUSH':
      return Send
    case 'DASHBOARD':
    default:
      return Bell
  }
}

export default function NotificationsPanel({
  notifications = [],
  loading = false,
  error = '',
  onSelectAlert,
}) {
  const [channelFilter, setChannelFilter] = useState('ALL')
  const [statusFilter, setStatusFilter] = useState('ALL')
  const [page, setPage] = useState(0)
  const pageSize = 10

  const filteredLogs = useMemo(() => {
    return notifications.filter((log) => {
      if (channelFilter !== 'ALL' && log.channel !== channelFilter) return false
      if (statusFilter !== 'ALL' && log.status !== statusFilter) return false
      return true
    })
  }, [notifications, channelFilter, statusFilter])

  const totalPages = Math.ceil(filteredLogs.length / pageSize) || 1
  const displayedLogs = useMemo(() => {
    const start = page * pageSize
    return filteredLogs.slice(start, start + pageSize)
  }, [filteredLogs, page, pageSize])

  return (
    <section aria-label="Notifications" className="space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-bold text-slate-800 m-0">Notification Audit Logs</h2>
          <p className="text-xs text-slate-500 m-0">
            Append-only dispatch logs for caregiver notifications and delivery records.
          </p>
        </div>

        {/* Filters */}
        <div className="flex items-center gap-2 flex-wrap">
          <select
            aria-label="Filter by channel"
            value={channelFilter}
            onChange={(e) => {
              setChannelFilter(e.target.value)
              setPage(0)
            }}
            className="text-xs py-1.5 px-2.5 rounded-xl border border-slate-200 bg-white font-medium text-slate-700 focus:outline-hidden focus:border-teal-500"
          >
            <option value="ALL">All Channels</option>
            <option value="DASHBOARD">Dashboard</option>
            <option value="WEB_PUSH">Web Push</option>
            <option value="EMAIL">Email</option>
            <option value="SMS">SMS</option>
          </select>

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value)
              setPage(0)
            }}
            className="text-xs py-1.5 px-2.5 rounded-xl border border-slate-200 bg-white font-medium text-slate-700 focus:outline-hidden focus:border-teal-500"
          >
            <option value="ALL">All Statuses</option>
            <option value="DELIVERED">Delivered</option>
            <option value="SENT">Sent</option>
            <option value="FAILED">Failed</option>
          </select>
        </div>
      </div>

      {loading && notifications.length === 0 && (
        <div
          data-testid="notifications-loading"
          className="p-8 text-center text-slate-400 text-xs bg-slate-50 rounded-2xl border border-slate-200"
        >
          Loading notifications...
        </div>
      )}

      {error && (
        <div
          data-testid="notifications-error"
          className="p-4 rounded-2xl bg-rose-50 text-rose-700 text-xs font-semibold border border-rose-200"
        >
          {error}
        </div>
      )}

      {!loading && !error && notifications.length === 0 && (
        <div
          data-testid="notifications-empty"
          className="p-8 text-center text-slate-500 text-xs bg-slate-50 rounded-2xl border border-slate-200"
        >
          <Bell className="w-8 h-8 text-slate-300 mx-auto mb-2" />
          No notifications yet.
        </div>
      )}

      {notifications.length > 0 && (
        <div className="space-y-3">
          <ul data-testid="notifications-list" className="space-y-2.5 list-none p-0 m-0">
            {displayedLogs.length === 0 ? (
              <li className="p-6 text-center text-slate-400 text-xs bg-slate-50 rounded-2xl border border-slate-200">
                No notification logs match your filter criteria.
              </li>
            ) : (
              displayedLogs.map((log) => {
                const Icon = getChannelIcon(log.channel)
                const isDashboard = log.channel === 'DASHBOARD'
                return (
                  <li
                    key={log.id}
                    className="p-3.5 bg-white rounded-2xl border border-slate-200/80 shadow-xs hover:border-slate-300 transition-all space-y-2"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <div className="w-8 h-8 rounded-xl bg-slate-100 text-slate-600 flex items-center justify-center shrink-0">
                          <Icon className="w-4 h-4" />
                        </div>
                        <div>
                          <div className="flex items-center gap-2 flex-wrap">
                            <strong className="text-xs font-bold text-slate-800">
                              {log.channel}
                            </strong>
                            <span className="text-xs text-slate-500">
                              to {log.recipient} &mdash;{' '}
                              <span
                                className={`font-bold ${
                                  log.status === 'DELIVERED'
                                    ? 'text-emerald-600'
                                    : log.status === 'FAILED'
                                    ? 'text-rose-600'
                                    : 'text-amber-600'
                                }`}
                              >
                                {log.status}
                              </span>
                            </span>
                            {isDashboard && (
                              <span className="px-1.5 py-0.5 rounded text-[10px] font-bold bg-slate-100 text-slate-500 border border-slate-200">
                                Logged only (In-app)
                              </span>
                            )}
                          </div>
                          <span className="hint text-[10px] text-slate-400 block mt-0.5">
                            {formatLocalDateTime(log.created_at)} ({formatRelativeTime(log.created_at)})
                          </span>
                        </div>
                      </div>
                    </div>

                    <p className="text-xs text-slate-600 m-0 bg-slate-50 p-2.5 rounded-xl border border-slate-100 leading-relaxed font-medium">
                      {log.message}
                    </p>

                    {log.failure_reason && (
                      <div className="text-[11px] font-semibold text-rose-600 bg-rose-50 p-2 rounded-lg border border-rose-100">
                        Error: {log.failure_reason}
                      </div>
                    )}
                  </li>
                )
              })
            )}
          </ul>

          {/* Pagination Controls */}
          {filteredLogs.length > pageSize && (
            <div className="flex items-center justify-between p-3 bg-white rounded-xl border border-slate-200 text-xs">
              <span className="text-slate-500 font-medium">
                Showing {page * pageSize + 1} &ndash;{' '}
                {Math.min((page + 1) * pageSize, filteredLogs.length)} of {filteredLogs.length} logs
              </span>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={page === 0}
                  onClick={() => setPage((p) => Math.max(0, p - 1))}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-200 disabled:opacity-40 hover:bg-slate-50 font-bold transition-colors cursor-pointer flex items-center gap-1"
                >
                  <ChevronLeft className="w-3.5 h-3.5" /> Previous
                </button>
                <span className="font-bold text-slate-700">
                  {page + 1} / {totalPages}
                </span>
                <button
                  type="button"
                  disabled={page >= totalPages - 1}
                  onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
                  className="px-2.5 py-1.5 rounded-lg border border-slate-200 disabled:opacity-40 hover:bg-slate-50 font-bold transition-colors cursor-pointer flex items-center gap-1"
                >
                  Next <ChevronRight className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  )
}
