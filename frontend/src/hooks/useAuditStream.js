// Hook that loads initial audit entries and subscribes to live SSE updates.
import { useCallback, useEffect, useRef, useState } from 'react';
import { listAudit, subscribeAuditStream } from '../api/client';

export function useAuditStream() {
  const [entries, setEntries] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [connectionStatus, setConnectionStatus] = useState('reconnecting');
  const [highlightedIds, setHighlightedIds] = useState(() => new Set());
  const timersRef = useRef([]);

  const loadInitial = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await listAudit(100);
      setEntries(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || 'Failed to load audit log.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadInitial();
  }, [loadInitial]);

  useEffect(() => {
    const unsubscribe = subscribeAuditStream(
      (incoming) => {
        if (!incoming || incoming.id == null) return;
        setEntries((prev) => {
          if (prev.some((row) => row.id === incoming.id)) {
            return prev;
          }
          return [incoming, ...prev];
        });
        setHighlightedIds((prev) => {
          const next = new Set(prev);
          next.add(incoming.id);
          return next;
        });
        const timer = setTimeout(() => {
          setHighlightedIds((prev) => {
            const next = new Set(prev);
            next.delete(incoming.id);
            return next;
          });
        }, 1800);
        timersRef.current.push(timer);
      },
      (status) => {
        setConnectionStatus(status);
      }
    );

    return () => {
      unsubscribe?.();
      timersRef.current.forEach(clearTimeout);
      timersRef.current = [];
    };
  }, []);

  return {
    entries,
    loading,
    error,
    reload: loadInitial,
    connectionStatus,
    highlightedIds,
  };
}
