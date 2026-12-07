import React, { useState, useEffect } from 'react';
import { WifiOff } from 'lucide-react';
import { platform } from '../platform';

export default function OfflineBanner() {
  const [isOnline, setIsOnline] = useState(true);

  useEffect(() => {
    // Check initial network status
    let mounted = true;
    platform.network.getStatus().then((status) => {
      if (mounted) setIsOnline(status.connected);
    });

    // Subscribe to status changes
    const cleanup = platform.network.onNetworkChange((status) => {
      if (mounted) setIsOnline(status.connected);
    });

    return () => {
      mounted = false;
      if (typeof cleanup === 'function') cleanup();
    };
  }, []);

  if (isOnline) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className="bg-amber-600 text-white text-xs font-medium px-4 py-2 flex items-center justify-center gap-2 shadow-sm transition-all animate-in slide-in-from-top duration-200 z-50 sticky top-0"
    >
      <WifiOff className="w-4 h-4 flex-shrink-0" />
      <span>
        No Internet Connection &bull; Running in offline mode. Telemetry and actions are safely queued.
      </span>
    </div>
  );
}
