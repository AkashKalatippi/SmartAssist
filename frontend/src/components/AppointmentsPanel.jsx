import React, { useCallback, useEffect, useState } from 'react';
import { Calendar, CheckCircle2, Clock, MapPin, Plus, Trash2, XCircle } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { formatLocalDateTime, formatRelativeTime } from '../lib/format';

export default function AppointmentsPanel({ patientId }) {
  const [appointments, setAppointments] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);

  const [title, setTitle] = useState('');
  const [locationName, setLocationName] = useState('');
  const [scheduledAt, setScheduledAt] = useState('');
  const [remindMinutes, setRemindMinutes] = useState(60);
  const [notes, setNotes] = useState('');

  const loadAppointments = useCallback(async () => {
    if (!patientId) return;
    setLoading(true);
    setError('');
    try {
      const data = await apiFetch(`/api/patients/${patientId}/appointments`);
      setAppointments(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err?.message || 'Could not load appointments.');
    } finally {
      setLoading(false);
    }
  }, [patientId]);

  useEffect(() => {
    loadAppointments();
  }, [loadAppointments]);

  const handleCreate = async (e) => {
    e.preventDefault();
    if (!title.trim() || !scheduledAt) return;
    setSaving(true);
    setError('');
    try {
      const isoDate = new Date(scheduledAt).toISOString();
      await apiFetch(`/api/patients/${patientId}/appointments`, {
        method: 'POST',
        body: {
          title: title.trim(),
          location_name: locationName.trim() || null,
          scheduled_at: isoDate,
          remind_minutes_before: Number(remindMinutes) || 60,
          notes: notes.trim() || null,
        },
      });
      setTitle('');
      setLocationName('');
      setScheduledAt('');
      setRemindMinutes(60);
      setNotes('');
      setShowForm(false);
      await loadAppointments();
    } catch (err) {
      setError(err?.message || 'Failed to create appointment.');
    } finally {
      setSaving(false);
    }
  };

  const handleStatusChange = async (apptId, status) => {
    try {
      await apiFetch(`/api/patients/${patientId}/appointments/${apptId}`, {
        method: 'PATCH',
        body: { status },
      });
      await loadAppointments();
    } catch (err) {
      setError(err?.message || 'Failed to update appointment.');
    }
  };

  const handleDelete = async (apptId) => {
    try {
      await apiFetch(`/api/patients/${patientId}/appointments/${apptId}`, {
        method: 'DELETE',
      });
      await loadAppointments();
    } catch (err) {
      setError(err?.message || 'Failed to delete appointment.');
    }
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Calendar className="w-5 h-5 text-teal-600" aria-hidden="true" />
          <h3 className="text-base font-semibold text-slate-900">Appointments & Visits</h3>
        </div>
        <button
          type="button"
          onClick={() => setShowForm((prev) => !prev)}
          className="inline-flex items-center gap-1.5 px-3 py-2 min-h-[44px] rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700 transition-colors"
        >
          <Plus className="w-4 h-4" aria-hidden="true" />
          {showForm ? 'Cancel' : 'Add Appointment'}
        </button>
      </div>

      {error && (
        <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-sm text-rose-700">
          {error}
        </div>
      )}

      {showForm && (
        <form onSubmit={handleCreate} className="bg-slate-50 rounded-xl border border-slate-200 p-4 space-y-3">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label htmlFor="appt-title" className="block text-xs font-medium text-slate-700 mb-1">
                Title
              </label>
              <input
                id="appt-title"
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., Neurology Follow-up"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-teal-500"
              />
            </div>
            <div>
              <label htmlFor="appt-location" className="block text-xs font-medium text-slate-700 mb-1">
                Location (optional)
              </label>
              <input
                id="appt-location"
                type="text"
                value={locationName}
                onChange={(e) => setLocationName(e.target.value)}
                placeholder="e.g., City Clinic Room 204"
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-teal-500"
              />
            </div>
            <div>
              <label htmlFor="appt-when" className="block text-xs font-medium text-slate-700 mb-1">
                Date & Time
              </label>
              <input
                id="appt-when"
                type="datetime-local"
                required
                value={scheduledAt}
                onChange={(e) => setScheduledAt(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-teal-500"
              />
            </div>
            <div>
              <label htmlFor="appt-remind" className="block text-xs font-medium text-slate-700 mb-1">
                Remind Before (minutes)
              </label>
              <input
                id="appt-remind"
                type="number"
                min={5}
                max={1440}
                value={remindMinutes}
                onChange={(e) => setRemindMinutes(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-teal-500"
              />
            </div>
          </div>
          <div>
            <label htmlFor="appt-notes" className="block text-xs font-medium text-slate-700 mb-1">
              Notes (optional)
            </label>
            <textarea
              id="appt-notes"
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Bring medication list..."
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-teal-500"
            />
          </div>
          <button
            type="submit"
            disabled={saving}
            className="px-4 py-2 min-h-[44px] rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700 disabled:opacity-50"
          >
            {saving ? 'Saving...' : 'Save Appointment'}
          </button>
        </form>
      )}

      {loading ? (
        <p className="text-sm text-slate-500">Loading appointments...</p>
      ) : appointments.length === 0 ? (
        <p className="text-sm text-slate-500">No appointments scheduled yet.</p>
      ) : (
        <ul className="space-y-2.5">
          {appointments.map((appt) => (
            <li
              key={appt.id}
              className="rounded-xl border border-slate-200 p-3.5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
            >
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-slate-900 text-sm">{appt.title}</span>
                  <span
                    className={`text-xs px-2 py-0.5 rounded-full font-medium ${
                      appt.status === 'COMPLETED'
                        ? 'bg-teal-50 text-teal-700 border border-teal-200'
                        : appt.status === 'CANCELLED'
                        ? 'bg-slate-100 text-slate-600 border border-slate-200'
                        : 'bg-sky-50 text-sky-700 border border-sky-200'
                    }`}
                  >
                    {appt.status}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-3 text-xs text-slate-600">
                  <span className="inline-flex items-center gap-1">
                    <Clock className="w-3.5 h-3.5 text-slate-400" aria-hidden="true" />
                    {formatLocalDateTime(appt.scheduled_at)} ({formatRelativeTime(appt.scheduled_at)})
                  </span>
                  {appt.location_name && (
                    <span className="inline-flex items-center gap-1">
                      <MapPin className="w-3.5 h-3.5 text-slate-400" aria-hidden="true" />
                      {appt.location_name}
                    </span>
                  )}
                </div>
                <p className="text-xs text-slate-500">
                  Reminder: {appt.remind_minutes_before} min before
                  {appt.notes ? ` · ${appt.notes}` : ''}
                </p>
              </div>

              <div className="flex items-center gap-1.5 shrink-0">
                {appt.status === 'SCHEDULED' && (
                  <>
                    <button
                      type="button"
                      onClick={() => handleStatusChange(appt.id, 'COMPLETED')}
                      aria-label={`Mark ${appt.title} completed`}
                      className="p-2 min-h-[40px] min-w-[40px] rounded-lg border border-slate-200 text-teal-600 hover:bg-teal-50"
                      title="Mark completed"
                    >
                      <CheckCircle2 className="w-4 h-4" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleStatusChange(appt.id, 'CANCELLED')}
                      aria-label={`Cancel ${appt.title}`}
                      className="p-2 min-h-[40px] min-w-[40px] rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-100"
                      title="Cancel appointment"
                    >
                      <XCircle className="w-4 h-4" />
                    </button>
                  </>
                )}
                <button
                  type="button"
                  onClick={() => handleDelete(appt.id)}
                  aria-label={`Delete ${appt.title}`}
                  className="p-2 min-h-[40px] min-w-[40px] rounded-lg border border-slate-200 text-rose-600 hover:bg-rose-50"
                  title="Delete appointment"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
