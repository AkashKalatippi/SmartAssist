import React, { useCallback, useEffect, useState } from 'react';
import { Activity, BarChart3, Clock } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { formatLocalDateTime, formatRelativeTime } from '../lib/format';

export default function ActivityTimelinePanel({ patientId }) {
  const [events, setEvents] = useState([]);
  const [report, setReport] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadTimelineAndReport = useCallback(async () => {
    if (!patientId) return;
    setLoading(true);
    setError('');
    try {
      const [tl, rep] = await Promise.all([
        apiFetch(`/api/patients/${patientId}/timeline?limit=40`),
        apiFetch(`/api/patients/${patientId}/report?days=7`),
      ]);
      setEvents(Array.isArray(tl) ? tl : []);
      setReport(rep || null);
    } catch (err) {
      setError(err?.message || 'Could not load activity timeline.');
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    loadTimelineAndReport();
  }, [loadTimelineAndReport]);

  return (
    <div className="space-y-4">
      {error && (
        <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-sm text-rose-700">
          {error}
        </div>
      )}

      {report && (
        <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
          <div className="flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-teal-600" aria-hidden="true" />
            <h3 className="text-base font-semibold text-slate-900">7-Day Care Summary</h3>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
            <div className="rounded-xl bg-slate-50 border border-slate-200 p-3">
              <p className="text-xs text-slate-500">Medication Adherence</p>
              <p className="text-lg font-bold text-teal-700">{report.medication_adherence_pct ?? 100}%</p>
              <p className="text-[11px] text-slate-500">
                {report.doses_taken ?? 0} taken / {report.doses_missed ?? 0} missed
              </p>
            </div>
            <div className="rounded-xl bg-slate-50 border border-slate-200 p-3">
              <p className="text-xs text-slate-500">Distance Tracked</p>
              <p className="text-lg font-bold text-slate-900">{report.estimated_distance_km ?? 0} km</p>
              <p className="text-[11px] text-slate-500">{report.location_points_count ?? 0} GPS fixes</p>
            </div>
            <div className="rounded-xl bg-slate-50 border border-slate-200 p-3">
              <p className="text-xs text-slate-500">Check-Ins OK</p>
              <p className="text-lg font-bold text-teal-700">{report.checkins_confirmed ?? 0}</p>
              <p className="text-[11px] text-slate-500">{report.checkins_missed ?? 0} missed</p>
            </div>
            <div className="rounded-xl bg-slate-50 border border-slate-200 p-3">
              <p className="text-xs text-slate-500">Alerts & SOS</p>
              <p className="text-lg font-bold text-slate-900">{report.alerts_total ?? 0}</p>
              <p className="text-[11px] text-slate-500">{report.sos_events_count ?? 0} SOS events</p>
            </div>
          </div>
        </div>
      )}

      <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
        <div className="flex items-center gap-2">
          <Activity className="w-5 h-5 text-teal-600" aria-hidden="true" />
          <h3 className="text-base font-semibold text-slate-900">Unified Activity Timeline</h3>
        </div>

        {loading ? (
          <p className="text-sm text-slate-500">Loading timeline...</p>
        ) : events.length === 0 ? (
          <p className="text-sm text-slate-500">No recent activity recorded yet.</p>
        ) : (
          <ul className="space-y-2.5">
            {events.map((ev) => (
              <li key={ev.id} className="rounded-xl border border-slate-200 p-3 flex items-start justify-between gap-3">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <span className="text-xs uppercase font-semibold px-2 py-0.5 rounded-full bg-slate-100 text-slate-700">
                      {ev.kind}
                    </span>
                    <span className="text-sm font-medium text-slate-900">{ev.title}</span>
                  </div>
                  {ev.description && <p className="text-xs text-slate-600">{ev.description}</p>}
                  <p className="text-[11px] text-slate-400 inline-flex items-center gap-1">
                    <Clock className="w-3 h-3" aria-hidden="true" />
                    {formatLocalDateTime(ev.occurred_at)} ({formatRelativeTime(ev.occurred_at)})
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
