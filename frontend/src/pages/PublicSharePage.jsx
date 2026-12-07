import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { Clock, MapPin, ShieldCheck } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { formatLocalDateTime, formatRelativeTime } from '../lib/format';

export default function PublicSharePage() {
  const { token } = useParams();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const res = await apiFetch(`/api/share/${encodeURIComponent(token)}`, { skipAuth: true });
        if (active) setData(res);
      } catch (err) {
        if (active) setError(err?.message || 'This live share link is invalid, expired, or revoked.');
      } finally {
        if (active) setLoading(false);
      }
    };
    load();
    const timer = setInterval(load, 15000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [token]);

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div className="w-full max-w-lg bg-white rounded-2xl border border-slate-200 p-6 space-y-5 shadow-sm">
        <div className="flex items-center gap-2 text-teal-700">
          <ShieldCheck className="w-6 h-6" aria-hidden="true" />
          <h1 className="text-lg font-bold text-slate-900">SmartAssist Live Share</h1>
        </div>

        {loading ? (
          <p className="text-sm text-slate-500">Loading shared location...</p>
        ) : error ? (
          <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 p-4 text-sm text-rose-700">
            {error}
          </div>
        ) : data ? (
          <div className="space-y-4">
            <div className="rounded-xl bg-slate-50 border border-slate-200 p-4 space-y-2">
              <p className="text-base font-semibold text-slate-900">{data.patient_first_name}</p>
              <p className="text-sm text-slate-700">
                Safe Area Status:{' '}
                <span className="font-semibold text-teal-700">{data.geofence_status}</span>
                {data.primary_zone_name ? ` (${data.primary_zone_name})` : ''}
              </p>
              {data.latitude != null && data.longitude != null ? (
                <p className="text-sm text-slate-700 inline-flex items-center gap-1.5">
                  <MapPin className="w-4 h-4 text-teal-600" aria-hidden="true" />
                  <span>
                    {Number(data.latitude).toFixed(5)}, {Number(data.longitude).toFixed(5)}
                  </span>
                  <a
                    href={`https://www.openstreetmap.org/?mlat=${data.latitude}&mlon=${data.longitude}#map=16/${data.latitude}/${data.longitude}`}
                    target="_blank"
                    rel="noreferrer"
                    className="ml-2 text-xs font-medium text-sky-600 underline"
                  >
                    Open Map
                  </a>
                </p>
              ) : (
                <p className="text-xs text-slate-500">No recent GPS fix reported yet.</p>
              )}
              {data.last_seen_at && (
                <p className="text-xs text-slate-500 inline-flex items-center gap-1">
                  <Clock className="w-3.5 h-3.5" aria-hidden="true" />
                  Updated {formatLocalDateTime(data.last_seen_at)} ({formatRelativeTime(data.last_seen_at)})
                </p>
              )}
            </div>
            <p className="text-xs text-slate-500">
              Link expires {formatLocalDateTime(data.expires_at)}. Technical location sharing only.
            </p>
          </div>
        ) : null}
      </div>
    </div>
  );
}
