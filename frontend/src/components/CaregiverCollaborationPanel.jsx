import React, { useCallback, useEffect, useState } from 'react';
import { Copy, Trash2, UserPlus, Users } from 'lucide-react';
import { apiFetch } from '../lib/api';
import { formatLocalDateTime } from '../lib/format';

export default function CaregiverCollaborationPanel({ patientId }) {
  const [members, setMembers] = useState([]);
  const [invitations, setInvitations] = useState([]);
  const [inviteeEmail, setInviteeEmail] = useState('');
  const [role, setRole] = useState('VIEWER');
  const [lastInviteUrl, setLastInviteUrl] = useState('');
  const [error, setError] = useState('');
  const [copiedMsg, setCopiedMsg] = useState('');

  const loadCollaboration = useCallback(async () => {
    if (!patientId) return;
    setError('');
    try {
      const [m, inv] = await Promise.all([
        apiFetch(`/api/patients/${patientId}/caregivers`),
        apiFetch(`/api/patients/${patientId}/caregivers/invitations`),
      ]);
      setMembers(Array.isArray(m) ? m : []);
      setInvitations(Array.isArray(inv) ? inv : []);
    } catch (err) {
      setError(err?.message || 'Could not load caregivers.');
    }
  }, [patientId]);

  useEffect(() => {
    loadCollaboration();
  }, [loadCollaboration]);

  const handleInvite = async (e) => {
    e.preventDefault();
    if (!inviteeEmail.trim()) return;
    setError('');
    try {
      const res = await apiFetch(`/api/patients/${patientId}/caregivers/invite`, {
        method: 'POST',
        body: { invitee_email: inviteeEmail.trim(), role },
      });
      const url = res.invite_token
        ? `${window.location.origin}/caregiver-invitations/accept?token=${res.invite_token}`
        : res.invite_url || '';
      setLastInviteUrl(url);
      setInviteeEmail('');
      await loadCollaboration();
    } catch (err) {
      setError(err?.message || 'Only patient owners can send invitations.');
    }
  };

  const handleRevokeInvite = async (inviteId) => {
    try {
      await apiFetch(`/api/patients/${patientId}/caregivers/invitations/${inviteId}`, { method: 'DELETE' });
      await loadCollaboration();
    } catch (err) {
      setError(err?.message || 'Could not revoke invitation.');
    }
  };

  const handleRemoveMember = async (userId) => {
    try {
      await apiFetch(`/api/patients/${patientId}/caregivers/${userId}`, { method: 'DELETE' });
      await loadCollaboration();
    } catch (err) {
      setError(err?.message || 'Could not remove caregiver.');
    }
  };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(lastInviteUrl);
      setCopiedMsg('Invitation link copied!');
      setTimeout(() => setCopiedMsg(''), 2500);
    } catch {
      setCopiedMsg('Copy failed — please copy manually.');
    }
  };

  return (
    <div className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
      <div className="flex items-center gap-2">
        <Users className="w-5 h-5 text-teal-600" aria-hidden="true" />
        <h3 className="text-base font-semibold text-slate-900">Caregiver Team & Invitations</h3>
      </div>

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

      <form onSubmit={handleInvite} className="flex flex-col sm:flex-row gap-2">
        <input
          type="email"
          required
          value={inviteeEmail}
          onChange={(e) => setInviteeEmail(e.target.value)}
          placeholder="family@example.com"
          aria-label="Invitee email"
          className="flex-1 rounded-xl border border-slate-300 px-3 py-2 min-h-[44px] text-sm"
        />
        <select
          value={role}
          onChange={(e) => setRole(e.target.value)}
          aria-label="Caregiver role"
          className="rounded-xl border border-slate-300 px-3 py-2 min-h-[44px] text-sm bg-white"
        >
          <option value="VIEWER">Viewer (Read-Only)</option>
          <option value="OWNER">Owner (Full Control)</option>
        </select>
        <button
          type="submit"
          className="inline-flex items-center justify-center gap-1.5 px-4 py-2 min-h-[44px] rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700 shrink-0"
        >
          <UserPlus className="w-4 h-4" aria-hidden="true" />
          Invite
        </button>
      </form>

      {lastInviteUrl && (
        <div className="rounded-xl bg-teal-50 border border-teal-200 p-3 flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs font-mono text-teal-900 break-all">{lastInviteUrl}</span>
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-teal-600 text-white text-xs font-medium"
          >
            <Copy className="w-3.5 h-3.5" aria-hidden="true" />
            Copy
          </button>
        </div>
      )}

      <div className="space-y-2">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Active Members</h4>
        <ul className="space-y-2">
          {members.map((m) => (
            <li key={m.user_id} className="rounded-xl border border-slate-200 px-3 py-2.5 flex items-center justify-between gap-2 text-sm">
              <div>
                <p className="font-medium text-slate-800">{m.name}</p>
                <p className="text-xs text-slate-500">{m.email}</p>
              </div>
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold px-2.5 py-0.5 rounded-full bg-slate-100 text-slate-700">
                  {m.role}
                </span>
                <button
                  type="button"
                  onClick={() => handleRemoveMember(m.user_id)}
                  aria-label={`Remove ${m.name}`}
                  className="p-1.5 rounded-lg border border-slate-200 text-rose-600 hover:bg-rose-50"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </li>
          ))}
        </ul>
      </div>

      {invitations.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500">Invitations</h4>
          <ul className="space-y-2">
            {invitations.map((inv) => (
              <li key={inv.id} className="rounded-xl border border-slate-200 px-3 py-2 flex items-center justify-between gap-2 text-sm">
                <div>
                  <p className="font-medium text-slate-800">{inv.invitee_email} ({inv.role})</p>
                  <p className="text-xs text-slate-500">
                    {inv.status} · Expires {formatLocalDateTime(inv.expires_at)}
                  </p>
                </div>
                {inv.status === 'PENDING' && (
                  <button
                    type="button"
                    onClick={() => handleRevokeInvite(inv.id)}
                    className="px-2.5 py-1 rounded-lg border border-rose-200 text-rose-600 text-xs font-medium hover:bg-rose-50"
                  >
                    Revoke
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
