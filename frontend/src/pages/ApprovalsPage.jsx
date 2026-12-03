// Approvals page: human-in-the-loop queue polling every 3s with approve/deny actions.
import React, { useCallback, useEffect, useState } from 'react';
import { Check, CheckCheck, Clock, RefreshCw, X } from 'lucide-react';
import { decideApproval, listApprovals } from '../api/client';
import EmptyState from '../components/EmptyState';
import ErrorBanner from '../components/ErrorBanner';
import Spinner from '../components/Spinner';
import StatusBadge from '../components/StatusBadge';
import Toast from '../components/Toast';

function formatTime(isoString) {
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return '-';
  return date.toLocaleString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    month: 'short',
    day: 'numeric',
  });
}

export default function ApprovalsPage({ onDataChange }) {
  const [pending, setPending] = useState([]);
  const [history, setHistory] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [busyId, setBusyId] = useState(null);
  const [toast, setToast] = useState(null);

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 3000);
  };

  const fetchApprovals = useCallback(async (silent = false) => {
    if (!silent) {
      setLoading(true);
    }
    setError('');
    try {
      const pendingList = await listApprovals('pending');
      const normalizedPending = Array.isArray(pendingList) ? pendingList : [];
      setPending(normalizedPending);
      onDataChange?.(normalizedPending.length);

      // Optional decided history (safe if backend only supports ?status=pending)
      try {
        const allList = await listApprovals('');
        if (Array.isArray(allList)) {
          setHistory(allList.filter((item) => item.status !== 'pending'));
        }
      } catch {
        // Ignore if backend omits unfiltered history
      }
    } catch (err) {
      if (!silent) {
        setError(err.message || 'Failed to load approvals.');
      }
    } finally {
      if (!silent) {
        setLoading(false);
      }
    }
  }, [onDataChange]);

  useEffect(() => {
    fetchApprovals(false);
    const interval = setInterval(() => {
      fetchApprovals(true);
    }, 3000);
    return () => clearInterval(interval);
  }, [fetchApprovals]);

  const handleDecision = async (approval, decision) => {
    setBusyId(approval.id);
    try {
      const res = await decideApproval(approval.id, decision);
      setPending((prev) => {
        const next = prev.filter((item) => item.id !== approval.id);
        onDataChange?.(next.length);
        return next;
      });
      setHistory((prev) => [{ ...approval, status: res.status || (decision === 'approve' ? 'approved' : 'denied') }, ...prev]);
      showToast(
        decision === 'approve'
          ? `Approved Rs.${approval.amount} for ${approval.item_name}.`
          : `Denied Rs.${approval.amount} for ${approval.item_name}.`
      );
    } catch (err) {
      showToast(err.message || 'Failed to submit decision.', 'error');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-100">Pending Approvals</h1>
          <p className="mt-0.5 text-sm text-slate-400">
            Purchases over Rs.300 pause here for human sign-off. Auto-refreshes every 3s.
          </p>
        </div>
        <button
          type="button"
          onClick={() => fetchApprovals(false)}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {error && <ErrorBanner message={error} onRetry={() => fetchApprovals(false)} />}

      {loading ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900">
          <Spinner label="Checking pending approvals..." />
        </div>
      ) : pending.length === 0 ? (
        <EmptyState
          icon={CheckCheck}
          title="No pending approvals"
          description="Any purchase above Rs.300 requested by an active agent will appear here."
        />
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {pending.map((item) => {
            const isBusy = busyId === item.id;
            return (
              <article
                key={item.id}
                className="flex flex-col justify-between rounded-xl border border-amber-500/25 bg-slate-900 p-5 shadow-lg"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <span className="text-xs font-medium text-indigo-300">{item.agent_name}</span>
                      <h2 className="mt-0.5 text-lg font-semibold text-slate-100">{item.item_name}</h2>
                    </div>
                    <div className="text-right">
                      <div className="text-lg font-bold text-amber-300">Rs.{item.amount}</div>
                      <StatusBadge status={item.status} />
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5 text-xs text-slate-400">
                    <Clock className="h-3.5 w-3.5" />
                    <span>Requested {formatTime(item.created_at)}</span>
                    <span className="text-slate-600">•</span>
                    <span className="font-mono text-slate-500">{item.id}</span>
                  </div>
                </div>

                <div className="mt-5 flex items-center gap-2.5 border-t border-slate-800 pt-4">
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => handleDecision(item, 'approve')}
                    className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-2 text-sm font-medium text-white transition hover:bg-emerald-500 disabled:opacity-50"
                  >
                    <Check className="h-4 w-4" />
                    Approve
                  </button>
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => handleDecision(item, 'deny')}
                    className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg bg-rose-600 px-3 py-2 text-sm font-medium text-white transition hover:bg-rose-500 disabled:opacity-50"
                  >
                    <X className="h-4 w-4" />
                    Deny
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {history.length > 0 && (
        <section className="space-y-3 pt-2">
          <h2 className="text-sm font-medium uppercase tracking-wider text-slate-400">
            Recently Decided
          </h2>
          <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-800 bg-slate-950/60 text-xs uppercase text-slate-400">
                  <tr>
                    <th className="px-4 py-3 font-medium">Agent</th>
                    <th className="px-4 py-3 font-medium">Item</th>
                    <th className="px-4 py-3 font-medium">Amount</th>
                    <th className="px-4 py-3 font-medium">Decision</th>
                    <th className="px-4 py-3 font-medium">Requested</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {history.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-800/30">
                      <td className="px-4 py-3 font-medium text-slate-200">{item.agent_name}</td>
                      <td className="px-4 py-3 text-slate-300">{item.item_name}</td>
                      <td className="px-4 py-3 font-mono text-slate-200">Rs.{item.amount}</td>
                      <td className="px-4 py-3">
                        <StatusBadge status={item.status} />
                      </td>
                      <td className="px-4 py-3 text-xs text-slate-400">
                        {formatTime(item.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}

      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </div>
  );
}
