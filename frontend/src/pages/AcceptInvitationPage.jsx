import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { CheckCircle2, UserCheck } from 'lucide-react';
import { apiFetch } from '../lib/api';

export default function AcceptInvitationPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const initialToken = searchParams.get('token') || '';
  const [token, setToken] = useState(initialToken);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState(false);

  const handleAccept = async (e) => {
    e.preventDefault();
    if (!token.trim()) return;
    setLoading(true);
    setError('');
    try {
      await apiFetch('/api/caregiver-invitations/accept', {
        method: 'POST',
        body: { token: token.trim() },
      });
      setDone(true);
      setTimeout(() => navigate('/dashboard'), 1200);
    } catch (err) {
      setError(err?.message || 'Could not accept invitation. Make sure you are logged in with the invited email.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center p-4">
      <div className="w-full max-w-md bg-white rounded-2xl border border-slate-200 p-6 space-y-4 shadow-sm">
        <div className="flex items-center gap-2 text-teal-700">
          <UserCheck className="w-6 h-6" aria-hidden="true" />
          <h1 className="text-lg font-bold text-slate-900">Accept Caregiver Invitation</h1>
        </div>

        {error && (
          <div role="alert" className="rounded-xl bg-rose-50 border border-rose-200 px-3 py-2 text-sm text-rose-700">
            {error}
          </div>
        )}

        {done ? (
          <div role="status" className="rounded-xl bg-teal-50 border border-teal-200 p-4 flex items-center gap-2 text-sm text-teal-800">
            <CheckCircle2 className="w-5 h-5" aria-hidden="true" />
            Invitation accepted! Redirecting to dashboard...
          </div>
        ) : (
          <form onSubmit={handleAccept} className="space-y-3">
            <label htmlFor="invite-token" className="block text-xs font-medium text-slate-700">
              Invitation Token
            </label>
            <input
              id="invite-token"
              type="text"
              required
              value={token}
              onChange={(e) => setToken(e.target.value)}
              className="w-full rounded-xl border border-slate-300 px-3 py-2 text-sm font-mono"
            />
            <button
              type="submit"
              disabled={loading}
              className="w-full px-4 py-2.5 min-h-[48px] rounded-xl bg-teal-600 text-white text-sm font-medium hover:bg-teal-700 disabled:opacity-50"
            >
              {loading ? 'Accepting...' : 'Accept Invitation'}
            </button>
            <p className="text-xs text-slate-500 text-center">
              Need to sign in first?{' '}
              <Link to="/login" className="text-teal-600 font-medium underline">
                Caregiver Login
              </Link>
            </p>
          </form>
        )}
      </div>
    </div>
  );
}
