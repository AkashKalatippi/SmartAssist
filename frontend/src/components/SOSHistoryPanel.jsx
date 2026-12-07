import React, { useState, useEffect, useCallback } from 'react'
import { AlertOctagon, CheckCircle2, XCircle, ShieldAlert, RefreshCw } from 'lucide-react'
import { apiFetch } from '../lib/api'

export default function SOSHistoryPanel({ patientId, authToken, onSosResolved }) {
  const [events, setEvents] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [resolvingId, setResolvingId] = useState(null)

  const fetchEvents = useCallback(async () => {
    if (!patientId || !authToken) return
    setLoading(true)
    setError('')
    try {
      const data = await apiFetch(`/api/patients/${patientId}/sos`, { token: authToken })
      setEvents(data)
    } catch {
      setError('Failed to load SOS events.')
    } finally {
      setLoading(false)
    }
  }, [patientId, authToken])

  useEffect(() => {
    fetchEvents()
  }, [fetchEvents])

  const handleResolve = async (sosId) => {
    setResolvingId(sosId)
    setError('')
    try {
      await apiFetch(`/api/patients/${patientId}/sos/${sosId}/resolve`, {
        method: 'POST',
        token: authToken,
      })
      await fetchEvents()
      if (onSosResolved) onSosResolved()
    } catch (err) {
      setError(err.message || 'Could not resolve SOS event.')
    } finally {
      setResolvingId(null)
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-extrabold text-slate-900 m-0 flex items-center gap-2">
            <AlertOctagon className="w-5 h-5 text-rose-600" />
            SOS Emergency Events
          </h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Logs of patient-initiated emergency distress signals.
          </p>
        </div>
        <button
          type="button"
          onClick={fetchEvents}
          disabled={loading}
          className="p-2 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-600 transition-colors cursor-pointer"
          title="Refresh SOS Events"
        >
          <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>

      {error && (
        <div className="p-3 bg-rose-50 border border-rose-200 text-rose-700 text-xs font-semibold rounded-xl">
          {error}
        </div>
      )}

      {events.length === 0 && !loading && (
        <div className="p-8 text-center bg-slate-50 border border-slate-200/80 rounded-2xl">
          <CheckCircle2 className="w-8 h-8 text-emerald-500 mx-auto mb-2" />
          <h4 className="text-sm font-bold text-slate-800 m-0">No SOS Events</h4>
          <p className="text-xs text-slate-500 mt-1">This patient has never triggered an emergency SOS.</p>
        </div>
      )}

      <div className="space-y-3">
        {events.map((ev) => {
          const isActive = ev.status === 'active'
          const isCancelled = ev.status === 'cancelled'

          return (
            <div
              key={ev.id}
              className={`p-4 rounded-2xl border transition-all ${
                isActive
                  ? 'bg-rose-50 border-rose-300 ring-2 ring-rose-400/40 shadow-md'
                  : 'bg-white border-slate-200/80 shadow-sm'
              }`}
            >
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="flex items-start gap-3">
                  <div
                    className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${
                      isActive
                        ? 'bg-rose-600 text-white'
                        : isCancelled
                        ? 'bg-amber-100 text-amber-700'
                        : 'bg-emerald-100 text-emerald-700'
                    }`}
                  >
                    {isActive ? (
                      <AlertOctagon className="w-5 h-5 animate-pulse" />
                    ) : isCancelled ? (
                      <XCircle className="w-5 h-5" />
                    ) : (
                      <CheckCircle2 className="w-5 h-5" />
                    )}
                  </div>

                  <div>
                    <div className="flex items-center gap-2">
                      <span
                        className={`px-2.5 py-0.5 rounded-full text-[10px] font-black uppercase tracking-wider ${
                          isActive
                            ? 'bg-rose-600 text-white animate-pulse'
                            : isCancelled
                            ? 'bg-amber-100 text-amber-800'
                            : 'bg-emerald-100 text-emerald-800'
                        }`}
                      >
                        {ev.status}
                      </span>
                      <span className="text-xs text-slate-400">
                        {new Date(ev.triggered_at).toLocaleString()}
                      </span>
                    </div>

                    <p className="text-xs font-bold text-slate-800 mt-1 m-0">
                      {isActive
                        ? 'Active Emergency Alert — Patient Requested Immediate Assistance'
                        : isCancelled
                        ? 'Cancelled by Patient (confirmed safe)'
                        : 'Resolved by Caregiver'}
                    </p>

                    {ev.latitude !== null && ev.longitude !== null && (
                      <p className="text-[11px] text-slate-500 mt-0.5 font-mono">
                        GPS: {Number(ev.latitude).toFixed(5)}, {Number(ev.longitude).toFixed(5)}
                      </p>
                    )}
                  </div>
                </div>

                {isActive && (
                  <button
                    type="button"
                    disabled={resolvingId === ev.id}
                    onClick={() => handleResolve(ev.id)}
                    className="px-4 py-2 rounded-xl bg-slate-900 hover:bg-slate-800 text-white text-xs font-bold shadow-sm transition-all flex items-center gap-1.5 cursor-pointer self-start sm:self-center"
                  >
                    <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                    {resolvingId === ev.id ? 'Resolving...' : 'Mark Resolved'}
                  </button>
                )}
              </div>
            </div>
          )
        })}
      </div>

      {/* Non-Medical / Dispatch Disclaimer */}
      <div className="p-3 bg-slate-50 rounded-xl border border-slate-200/60 text-[11px] text-slate-500 flex items-start gap-2">
        <ShieldAlert className="w-4 h-4 text-slate-400 shrink-0 mt-0.5" />
        <span>
          <strong>Emergency Disclaimer:</strong> SmartAssist is an automated communication tool and does <strong>not</strong> contact municipal emergency services (112 / 911). Caregivers must independently determine whether professional medical or emergency response is required.
        </span>
      </div>
    </div>
  )
}
