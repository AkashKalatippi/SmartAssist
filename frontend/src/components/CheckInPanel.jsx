import React, { useCallback, useEffect, useState } from 'react';
import { BellRing, CheckCircle2, HelpCircle, Navigation, Send } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { formatLocalDateTime, formatRelativeTime } from '../lib/format';

export default function CheckInPanel({ patientId, patientName }) {
  const [checkins, setCheckins] = useState([]);
  const [loading, setLoading] = useState(true);
  const [promptMessage, setPromptMessage] = useState('Are you OK? Please tap below to let your caretaker know.');
  const [sendingCheckin, setSendingCheckin] = useState(false);
  const [sendingPing, setSendingPing] = useState(false);
  const [feedback, setFeedback] = useState('');
  const [error, setError] = useState('');

  const loadCheckins = useCallback(async () => {
    if (!patientId) return;
    setLoading(true);
    try {
      const data = await apiFetch(`/api/patients/${patientId}/check-ins?limit=15`);
      setCheckins(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err?.message || 'Could not load check-ins.');
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    loadCheckins();
  }, [loadCheckins]);

  const handleSendCheckin = async (e) => {
    e.preventDefault();
    if (!promptMessage.trim()) return;
    setSendingCheckin(true);
    setError('');
    setFeedback('');
    try {
      await apiFetch(`/api/patients/${patientId}/check-ins`, {
        method: 'POST',
        body: {
          prompt_message: promptMessage.trim(),
          expires_in_minutes: 30,
        },
      });
      setFeedback('Check-in prompt sent to patient.');
      await loadCheckins();
    } catch (err) {
      setError(err?.message || 'Failed to send check-in.');
    } finally {
      setSendingCheckin(false);
    }
  };

  const handlePingLocation = async () => {
    setSendingPing(true);
    setError('');
    setFeedback('');
    try {
      await apiFetch(`/api/patients/${patientId}/location-ping`, {
        method: 'POST',
      });
      setFeedback(`Location ping requested from ${patientName || 'patient'}.`);
    } catch (err) {
      setError(err?.message || 'Failed to request location ping.');
    } finally {
      setSendingPing(false);
    }
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <BellRing className="w-5 h-5 text-teal-600" aria-hidden="true" />
          <h3 className="text-base font-semibold text-slate-900">Safety Check-Ins & Location Ping</h3>
        </div>
        <button
          type="button"
          onClick={handlePingLocation}
          disabled={sendingPing}
          className="inline-flex items-center gap-1.5 px-3 py-2 min-h-[44px] rounded-xl border border-sky-300 bg-sky-50 text-sky-700 text-sm font-medium hover:bg-sky-100 disabled:opacity-50"
        >
          <Navigation className="w-4 h-4" aria-hidden="true" />
          {sendingPing ? 'Requesting...' : 'Ping Location Now'}
        </button>
      </div>

      {error && (
        <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-sm text-rose-700">
          {error}
        </div>
      )}
      {feedback && (
        <div role="status" className="rounded-xl bg-teal-50 border border-teal-200 px-3 py-2 text-sm text-teal-800">
          {feedback}
        </div>
      )}

      <form onSubmit={handleSendCheckin} className="flex flex-col sm:flex-row gap-2">
        <label htmlFor="checkin-prompt" className="sr-only">
          Check-in message
        </label>
        <input
          id="checkin-prompt"
          type="text"
          value={promptMessage}
          onChange={(e) => setPromptMessage(e.target.value)}
          className="flex-1 rounded-xl border border-slate-300 px-3 py-2 min-h-[44px] text-sm focus:outline-none focus:ring-2 focus:ring-teal-500"
          placeholder="Are you OK?"
        />
        <button
          type="submit"
          disabled={sendingCheckin}
          className="inline-flex items-center justify-center gap-1.5 px-4 py-2 min-h-[44px] rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700 disabled:opacity-50 shrink-0"
        >
          <Send className="w-4 h-4" aria-hidden="true" />
          {sendingCheckin ? 'Sending...' : 'Send Check-In'}
        </button>
      </form>

      <div className="space-y-2">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Recent Check-Ins</h4>
        {loading ? (
          <p className="text-sm text-slate-500">Loading check-ins...</p>
        ) : checkins.length === 0 ? (
          <p className="text-sm text-slate-500">No check-ins sent yet.</p>
        ) : (
          <ul className="space-y-2">
            {checkins.map((c) => (
              <li
                key={c.id}
                className="rounded-xl border border-slate-200 p-3 flex flex-wrap items-center justify-between gap-2 text-sm"
              >
                <div>
                  <p className="font-medium text-slate-800">{c.prompt_message}</p>
                  {c.response_note && <p className="text-xs text-slate-600 mt-0.5">Note: {c.response_note}</p>}
                  <p className="text-xs text-slate-400 mt-0.5">
                    {formatLocalDateTime(c.responded_at || c.created_at)} ({formatRelativeTime(c.responded_at || c.created_at)})
                  </p>
                </div>
                <span
                  className={`inline-flex items-center gap-1 text-xs font-semibold px-2.5 py-1 rounded-full ${
                    c.status === 'CONFIRMED'
                      ? 'bg-teal-50 text-teal-700 border border-teal-200'
                      : c.status === 'NEED_HELP'
                      ? 'bg-rose-50 text-rose-700 border border-rose-200'
                      : c.status === 'MISSED'
                      ? 'bg-amber-50 text-amber-700 border border-amber-200'
                      : 'bg-sky-50 text-sky-700 border border-sky-200'
                  }`}
                >
                  {c.status === 'CONFIRMED' && <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />}
                  {c.status === 'NEED_HELP' && <HelpCircle className="w-3.5 h-3.5" aria-hidden="true" />}
                  {c.status}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
