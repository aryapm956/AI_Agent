// Audit Log page: live SSE audit stream with result filtering and agent name search.
import React, { useMemo, useState } from 'react';
import { RefreshCw, ScrollText, Search } from 'lucide-react';
import EmptyState from '../components/EmptyState';
import ErrorBanner from '../components/ErrorBanner';
import Spinner from '../components/Spinner';
import StatusBadge from '../components/StatusBadge';
import { useAuditStream } from '../hooks/useAuditStream';

const RESULT_FILTERS = [
  { value: 'all', label: 'All results' },
  { value: 'approved', label: 'Approved' },
  { value: 'denied', label: 'Denied' },
  { value: 'pending', label: 'Pending' },
  { value: 'revoked', label: 'Revoked' },
];

function formatTimestamp(isoString) {
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return '-';
  return date.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

export default function AuditPage() {
  const { entries, loading, error, reload, connectionStatus, highlightedIds } = useAuditStream();
  const [resultFilter, setResultFilter] = useState('all');
  const [searchQuery, setSearchQuery] = useState('');

  const filteredEntries = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return entries.filter((row) => {
      const result = (row.result || '').toLowerCase();
      if (resultFilter !== 'all') {
        if (resultFilter === 'pending') {
          if (result !== 'pending' && result !== 'pending_approval') return false;
        } else if (result !== resultFilter) {
          return false;
        }
      }
      if (q) {
        const name = (row.agent_name || '').toLowerCase();
        if (!name.includes(q)) return false;
      }
      return true;
    });
  }, [entries, resultFilter, searchQuery]);

  const isLive = connectionStatus === 'connected';

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-100">Audit Log</h1>
          <p className="mt-0.5 text-sm text-slate-400">
            Real-time ledger of every policy check, approval decision, and revocation.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <span
            className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium ${
              isLive
                ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300'
                : 'border-amber-500/30 bg-amber-500/10 text-amber-300'
            }`}
          >
            <span
              className={`h-2 w-2 rounded-full ${
                isLive ? 'animate-pulse bg-emerald-400' : 'animate-ping bg-amber-400'
              }`}
            />
            {isLive ? 'Live' : 'Reconnecting...'}
          </span>

          <button
            type="button"
            onClick={reload}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-slate-800 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-800 bg-slate-900 p-4">
        <div className="flex flex-wrap gap-1.5">
          {RESULT_FILTERS.map((opt) => (
            <button
              key={opt.value}
              type="button"
              onClick={() => setResultFilter(opt.value)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                resultFilter === opt.value
                  ? 'bg-indigo-600 text-white'
                  : 'border border-slate-800 bg-slate-950 text-slate-400 hover:text-slate-200'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="relative w-full sm:w-64">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-500" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search agent name..."
            aria-label="Search audit log by agent name"
            className="w-full rounded-lg border border-slate-700 bg-slate-950 py-1.5 pl-9 pr-3 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
          />
        </div>
      </div>

      {error && <ErrorBanner message={error} onRetry={reload} />}

      {loading ? (
        <div className="rounded-xl border border-slate-800 bg-slate-900">
          <Spinner label="Loading audit log..." />
        </div>
      ) : filteredEntries.length === 0 ? (
        <EmptyState
          icon={ScrollText}
          title="No audit events found"
          description="Try clearing filters or run a sandbox scenario to generate live events."
        />
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-900 shadow-lg">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-800 bg-slate-950/60 text-xs uppercase text-slate-400">
                <tr>
                  <th className="px-4 py-3 font-medium">Time</th>
                  <th className="px-4 py-3 font-medium">Agent</th>
                  <th className="px-4 py-3 font-medium">Action</th>
                  <th className="px-4 py-3 font-medium">Amount</th>
                  <th className="px-4 py-3 font-medium">Result</th>
                  <th className="px-4 py-3 font-medium">Reason</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/80">
                {filteredEntries.map((row) => (
                  <tr
                    key={row.id}
                    className={`transition hover:bg-slate-800/30 ${
                      highlightedIds.has(row.id) ? 'animate-row-flash' : ''
                    }`}
                  >
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-slate-400">
                      {formatTimestamp(row.timestamp)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-medium text-slate-200">
                      {row.agent_name}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-indigo-300">
                      {row.action}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-slate-200">
                      {row.amount ? `Rs.${row.amount}` : '—'}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <StatusBadge status={row.result} />
                    </td>
                    <td className="px-4 py-3 text-slate-300">{row.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
