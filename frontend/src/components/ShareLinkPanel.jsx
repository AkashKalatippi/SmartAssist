import React, { useCallback, useEffect, useState } from 'react';
import { Copy, Link2, QrCode, ShieldOff, Trash2 } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { formatLocalDateTime } from '../lib/format';

export default function ShareLinkPanel({ patientId, patientName }) {
  const [links, setLinks] = useState([]);
  const [idCard, setIdCard] = useState(null);
  const [lastCreatedShareUrl, setLastCreatedShareUrl] = useState('');
  const [lastCreatedCardUrl, setLastCreatedCardUrl] = useState('');
  const [label, setLabel] = useState('');
  const [expiresMinutes, setExpiresMinutes] = useState(60);

  const [cardDisplayName, setCardDisplayName] = useState('');
  const [iceName, setIceName] = useState('');
  const [icePhone, setIcePhone] = useState('');
  const [helpfulNotes, setHelpfulNotes] = useState('');

  const [copiedMsg, setCopiedMsg] = useState('');
  const [error, setError] = useState('');

  const loadData = useCallback(async () => {
    if (!patientId) return;
    setError('');
    try {
      const sl = await apiFetch(`/api/patients/${patientId}/share-links`);
      setLinks(Array.isArray(sl) ? sl : []);
    } catch (err) {
      setError(err?.message || 'Could not load share links.');
    }

    try {
      const card = await apiFetch(`/api/patients/${patientId}/id-card`);
      setIdCard(card);
      setCardDisplayName(card.public_display_name || '');
      setIceName(card.ice_contact_name || '');
      setIcePhone(card.ice_contact_phone || '');
      setHelpfulNotes(card.helpful_notes || '');
    } catch {
      setIdCard(null);
      setCardDisplayName((patientName || '').split(' ')[0] || '');
    }
  }, [patientId, patientName]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const copyText = async (text, msg) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedMsg(msg);
      setTimeout(() => setCopiedMsg(''), 2500);
    } catch {
      setCopiedMsg('Copy failed — please copy manually.');
    }
  };

  const handleCreateShareLink = async (e) => {
    e.preventDefault();
    setError('');
    try {
      const res = await apiFetch(`/api/patients/${patientId}/share-links`, {
        method: 'POST',
        body: {
          label: label.trim() || null,
          expires_in_minutes: Number(expiresMinutes) || 60,
        },
      });
      const fullUrl = res.raw_token ? `${window.location.origin}/share/${res.raw_token}` : res.share_url || '';
      setLastCreatedShareUrl(fullUrl);
      setLabel('');
      await loadData();
    } catch (err) {
      setError(err?.message || 'Could not create share link.');
    }
  };

  const handleRevokeShareLink = async (linkId) => {
    try {
      await apiFetch(`/api/patients/${patientId}/share-links/${linkId}`, { method: 'DELETE' });
      await loadData();
    } catch (err) {
      setError(err?.message || 'Failed to revoke share link.');
    }
  };

  const handleSaveIdCard = async (e) => {
    e.preventDefault();
    if (!cardDisplayName.trim()) return;
    setError('');
    try {
      const res = await apiFetch(`/api/patients/${patientId}/id-card`, {
        method: 'PUT',
        body: {
          public_display_name: cardDisplayName.trim(),
          ice_contact_name: iceName.trim() || null,
          ice_contact_phone: icePhone.trim() || null,
          helpful_notes: helpfulNotes.trim() || null,
        },
      });
      const fullUrl = res.raw_token ? `${window.location.origin}/id-card/${res.raw_token}` : res.card_url || '';
      setLastCreatedCardUrl(fullUrl);
      await loadData();
    } catch (err) {
      setError(err?.message || 'Could not save Lost-ID card.');
    }
  };

  const handleRevokeIdCard = async () => {
    try {
      await apiFetch(`/api/patients/${patientId}/id-card`, { method: 'DELETE' });
      setLastCreatedCardUrl('');
      setIdCard(null);
    } catch (err) {
      setError(err?.message || 'Failed to revoke ID card.');
    }
  };

  return (
    <div className="space-y-4">
      {error && (
        <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-sm text-rose-700">
          {error}
        </div>
      )}
      {copiedMsg && (
        <div role="status" className="rounded-xl bg-teal-50 border border-teal-200 px-3 py-2 text-sm text-teal-800">
          {copiedMsg}
        </div>
      )}

      {/* Live Share Links */}
      <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
        <div className="flex items-center gap-2">
          <Link2 className="w-5 h-5 text-teal-600" aria-hidden="true" />
          <h3 className="text-base font-semibold text-slate-900">Expiring Live Share Links</h3>
        </div>
        <p className="text-xs text-slate-500">
          Share a temporary read-only location view with family members or helpers. Links can be revoked anytime.
        </p>

        <form onSubmit={handleCreateShareLink} className="flex flex-col sm:flex-row gap-2">
          <input
            type="text"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            placeholder="Label (e.g., Aunt Sara visit)"
            aria-label="Share link label"
            className="flex-1 rounded-xl border border-slate-300 px-3 py-2 min-h-[44px] text-sm"
          />
          <select
            value={expiresMinutes}
            onChange={(e) => setExpiresMinutes(e.target.value)}
            aria-label="Expiration duration"
            className="rounded-xl border border-slate-300 px-3 py-2 min-h-[44px] text-sm bg-white"
          >
            <option value={30}>30 minutes</option>
            <option value={60}>1 hour</option>
            <option value={360}>6 hours</option>
            <option value={1440}>24 hours</option>
            <option value={10080}>7 days</option>
          </select>
          <button
            type="submit"
            className="px-4 py-2 min-h-[44px] rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700 shrink-0"
          >
            Create Link
          </button>
        </form>

        {lastCreatedShareUrl && (
          <div className="rounded-xl bg-teal-50 border border-teal-200 p-3 flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-mono text-teal-900 break-all">{lastCreatedShareUrl}</span>
            <button
              type="button"
              onClick={() => copyText(lastCreatedShareUrl, 'Share link copied!')}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-teal-600 text-white text-xs font-medium"
            >
              <Copy className="w-3.5 h-3.5" aria-hidden="true" />
              Copy
            </button>
          </div>
        )}

        {links.length > 0 && (
          <ul className="space-y-2">
            {links.map((lk) => (
              <li
                key={lk.id}
                className="rounded-xl border border-slate-200 px-3 py-2.5 flex items-center justify-between gap-2 text-sm"
              >
                <div>
                  <p className="font-medium text-slate-800">{lk.label || 'Live Share Link'}</p>
                  <p className="text-xs text-slate-500">
                    Expires: {formatLocalDateTime(lk.expires_at)} ·{' '}
                    <span className={lk.is_active ? 'text-teal-700 font-medium' : 'text-slate-400'}>
                      {lk.is_active ? 'Active' : 'Revoked / Expired'}
                    </span>
                  </p>
                </div>
                {lk.is_active && (
                  <button
                    type="button"
                    onClick={() => handleRevokeShareLink(lk.id)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 min-h-[38px] rounded-lg border border-rose-200 text-rose-600 text-xs font-medium hover:bg-rose-50"
                  >
                    <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                    Revoke
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Lost-ID QR Card */}
      <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <QrCode className="w-5 h-5 text-teal-600" aria-hidden="true" />
            <h3 className="text-base font-semibold text-slate-900">Lost-ID Public Finder Card</h3>
          </div>
          {idCard && (
            <button
              type="button"
              onClick={handleRevokeIdCard}
              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-rose-200 text-rose-600 text-xs font-medium hover:bg-rose-50"
            >
              <ShieldOff className="w-3.5 h-3.5" aria-hidden="true" />
              Revoke Card
            </button>
          )}
        </div>

        <form onSubmit={handleSaveIdCard} className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label htmlFor="id-display-name" className="block text-xs font-medium text-slate-700 mb-1">
              Public Display Name (first name recommended)
            </label>
            <input
              id="id-display-name"
              type="text"
              required
              value={cardDisplayName}
              onChange={(e) => setCardDisplayName(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="id-ice-name" className="block text-xs font-medium text-slate-700 mb-1">
              ICE Contact Name
            </label>
            <input
              id="id-ice-name"
              type="text"
              value={iceName}
              onChange={(e) => setIceName(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="id-ice-phone" className="block text-xs font-medium text-slate-700 mb-1">
              ICE Contact Phone
            </label>
            <input
              id="id-ice-phone"
              type="tel"
              value={icePhone}
              onChange={(e) => setIcePhone(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div>
            <label htmlFor="id-notes" className="block text-xs font-medium text-slate-700 mb-1">
              Helpful Notes for Finder
            </label>
            <input
              id="id-notes"
              type="text"
              value={helpfulNotes}
              onChange={(e) => setHelpfulNotes(e.target.value)}
              placeholder="e.g., Speaks softly, may feel disoriented"
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm"
            />
          </div>
          <div className="sm:col-span-2">
            <button
              type="submit"
              className="px-4 py-2 min-h-[44px] rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700"
            >
              {idCard ? 'Regenerate / Update ID Card' : 'Generate Lost-ID Card'}
            </button>
          </div>
        </form>

        {lastCreatedCardUrl && (
          <div className="rounded-xl bg-sky-50 border border-sky-200 p-3 space-y-2">
            <p className="text-xs font-medium text-sky-900">
              Finder Page URL (save or print as QR code):
            </p>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-mono text-sky-900 break-all">{lastCreatedCardUrl}</span>
              <button
                type="button"
                onClick={() => copyText(lastCreatedCardUrl, 'ID Card URL copied!')}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-sky-600 text-white text-xs font-medium"
              >
                <Copy className="w-3.5 h-3.5" aria-hidden="true" />
                Copy URL
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
