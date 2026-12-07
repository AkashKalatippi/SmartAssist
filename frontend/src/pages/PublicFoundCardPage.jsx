import React, { useEffect, useState } from 'react';
import { useParams } from 'react-router-dom';
import { AlertTriangle, Phone, Send, Shield } from 'lucide-react';
import { apiFetch } from '../lib/api';

export default function PublicFoundCardPage() {
  const { token } = useParams();
  const [card, setCard] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [finderName, setFinderName] = useState('');
  const [finderPhone, setFinderPhone] = useState('');
  const [message, setMessage] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const res = await apiFetch(`/api/id-card/${encodeURIComponent(token)}`, { skipAuth: true });
        if (active) setCard(res);
      } catch (err) {
        if (active) setError(err?.message || 'This ID card is invalid or has been revoked.');
      } finally {
        if (active) setLoading(false);
      }
    };
    load();
    return () => {
      active = false;
    };
  }, [token]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!message.trim()) return;
    setSubmitting(true);
    setError('');
    try {
      await apiFetch(`/api/id-card/${encodeURIComponent(token)}/found-report`, {
        method: 'POST',
        skipAuth: true,
        body: {
          finder_name: finderName.trim() || null,
          finder_phone: finderPhone.trim() || null,
          message: message.trim(),
        },
      });
      setSubmitted(true);
    } catch (err) {
      setError(err?.message || 'Could not send report. Please call the emergency contact directly.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div className="w-full max-w-lg bg-white rounded-2xl border border-slate-200 p-6 space-y-5 shadow-sm">
        <div className="flex items-center gap-2 text-teal-700">
          <Shield className="w-6 h-6" aria-hidden="true" />
          <h1 className="text-lg font-bold text-slate-900">Assistance & Emergency Contact Card</h1>
        </div>

        {loading ? (
          <p className="text-sm text-slate-500">Loading ID card...</p>
        ) : error && !card ? (
          <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 p-4 text-sm text-rose-700">
            {error}
          </div>
        ) : card ? (
          <div className="space-y-4">
            <div className="rounded-xl bg-teal-50 border border-teal-200 p-4 space-y-2">
              <p className="text-xs uppercase tracking-wider font-semibold text-teal-700">Person Name</p>
              <p className="text-xl font-bold text-slate-900">{card.public_display_name}</p>
              {card.helpful_notes && <p className="text-sm text-slate-700">{card.helpful_notes}</p>}
              {(card.ice_contact_name || card.ice_contact_phone) && (
                <div className="pt-2 border-t border-teal-200">
                  <p className="text-xs font-semibold text-teal-800">Emergency Family Contact</p>
                  <p className="text-sm font-medium text-slate-900">{card.ice_contact_name || 'Caregiver'}</p>
                  {card.ice_contact_phone && (
                    <a
                      href={`tel:${card.ice_contact_phone}`}
                      className="mt-1 inline-flex items-center gap-1.5 px-3 py-2 min-h-[44px] rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700"
                    >
                      <Phone className="w-4 h-4" aria-hidden="true" />
                      Call {card.ice_contact_phone}
                    </a>
                  )}
                </div>
              )}
            </div>

            <div className="rounded-xl bg-amber-50 border border-amber-200 p-3 flex items-start gap-2 text-xs text-amber-900">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>{card.notice}</span>
            </div>

            {submitted ? (
              <div role="status" className="rounded-xl bg-teal-50 border border-teal-200 p-4 text-sm text-teal-800 font-medium">
                Thank you. Caregivers have been notified with your message.
              </div>
            ) : (
              <form onSubmit={handleSubmit} className="space-y-3">
                <h2 className="text-sm font-semibold text-slate-900">Notify Caregiver</h2>
                {error && (
                  <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-sm text-rose-700">
                    {error}
                  </div>
                )}
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <input
                    type="text"
                    placeholder="Your name (optional)"
                    aria-label="Your name"
                    value={finderName}
                    onChange={(e) => setFinderName(e.target.value)}
                    className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
                  />
                  <input
                    type="tel"
                    placeholder="Your phone (optional)"
                    aria-label="Your phone"
                    value={finderPhone}
                    onChange={(e) => setFinderPhone(e.target.value)}
                    className="rounded-xl border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
                <textarea
                  required
                  rows={3}
                  placeholder="Where are you right now? (e.g., Main Street Cafe)"
                  aria-label="Location or message"
                  value={message}
                  onChange={(e) => setMessage(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
                />
                <button
                  type="submit"
                  disabled={submitting}
                  className="w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 min-h-[48px] rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700 disabled:opacity-50"
                >
                  <Send className="w-4 h-4" aria-hidden="true" />
                  {submitting ? 'Sending...' : 'Send Alert to Caregivers'}
                </button>
              </form>
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
}
