import { useEffect, useRef, useCallback } from 'react';

export function useSafeFetch(fetchFn) {
  const isFetchingRef = useRef(false);
  const requestIdRef = useRef(0);

  return useCallback(async (...args) => {
    if (isFetchingRef.current) return null;
    isFetchingRef.current = true;
    const reqId = ++requestIdRef.current;
    try {
      const result = await fetchFn(...args);
      if (reqId === requestIdRef.current) {
        return result;
      }
    } finally {
      if (reqId === requestIdRef.current) {
        isFetchingRef.current = false;
      }
    }
    return null;
  }, [fetchFn]);
}

export function usePolling(callback, intervalMs, active) {
  const callbackRef = useRef(callback);
  
  useEffect(() => {
    callbackRef.current = callback;
  }, [callback]);

  useEffect(() => {
    if (!active) return;
    
    let timeoutId;
    const tick = async () => {
      await callbackRef.current();
      timeoutId = setTimeout(tick, intervalMs);
    };
    
    tick(); // run immediately
    
    return () => {
      clearTimeout(timeoutId);
    };
  }, [active, intervalMs]);
}
