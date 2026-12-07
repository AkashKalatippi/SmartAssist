import React, { useState, useEffect } from 'react';
import { checkBackendHealth } from '../lib/api';

export default function ServerStatusBadge() {
  const [status, setStatus] = useState({ ok: null, captivePortal: false });

  useEffect(() => {
    let mounted = true;
    const verifyHealth = async () => {
      const res = await checkBackendHealth();
      if (mounted) {
        setStatus(typeof res === 'boolean' ? { ok: res, captivePortal: false } : res);
      }
    };
    verifyHealth();
    const interval = setInterval(verifyHealth, 15000);
    return () => {
      mounted = false;
      clearInterval(interval);
    };
  }, []);

  if (status.ok === null) {
    return (
      <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-slate-100 text-slate-600">
        <span className="w-2 h-2 rounded-full bg-teal-500 animate-pulse" />
        Connecting to SmartAssist...
      </div>
    );
  }

  if (status.captivePortal) {
    return (
      <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-amber-50 text-amber-800 border border-amber-200">
        <span className="w-2 h-2 rounded-full bg-amber-500" />
        Wi-Fi login required
      </div>
    );
  }

  if (status.ok) {
    return (
      <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-emerald-50 text-emerald-700 border border-emerald-200/60">
        <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
        Connected
      </div>
    );
  }

  return (
    <div className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-amber-50 text-amber-800 border border-amber-200/60">
      <span className="w-2 h-2 rounded-full bg-amber-500" />
      Offline mode
    </div>
  );
}
