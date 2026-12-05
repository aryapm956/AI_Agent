// Agents page: create scoped/budgeted agent passports, copy one-time token, and revoke agents.
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { EyeOff, KeyRound, Plus, RefreshCw, ShieldAlert, ShieldOff, Trash2 } from 'lucide-react';
import { createAgent, deleteAgent, listAgents, revokeAgent } from '../api/client';
import CopyButton from '../components/CopyButton';
import EmptyState from '../components/EmptyState';
import ErrorBanner from '../components/ErrorBanner';
import Spinner from '../components/Spinner';
import StatusBadge from '../components/StatusBadge';
import Toast from '../components/Toast';

const ALL_SCOPES = [
  { id: 'shop:read', label: 'shop:read', hint: 'Browse store catalog' },
  { id: 'shop:buy', label: 'shop:buy', hint: 'Purchase items within budget' },
  { id: 'memory:rw', label: 'memory:rw', hint: 'Read & write agent memory' },
];

const EXPIRY_OPTIONS = [
  { label: '1 hour', hours: 1 },
  { label: '24 hours', hours: 24 },
  { label: '7 days', hours: 168 },
];

function formatRelativeExpiry(isoString, status) {
  if (status === 'revoked') return 'Revoked';
  const target = new Date(isoString).getTime();
  if (Number.isNaN(target)) return '-';
  const diffMs = target - Date.now();
  if (diffMs <= 0) return 'Expired';
  const mins = Math.round(diffMs / 60000);
  if (mins < 60) return `in ${mins}m`;
  const hours = Math.round(diffMs / 3600000);
  if (hours < 48) return `in ${hours}h`;
  const days = Math.round(hours / 24);
  return `in ${days}d`;
}

export default function AgentsPage({ onDataChange }) {
  const [agents, setAgents] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  // Create form state
  const [name, setName] = useState('');
  const [scopes, setScopes] = useState(['shop:read', 'shop:buy']);
  const [budget, setBudget] = useState('1000');
  const [expiresInHours, setExpiresInHours] = useState('24');
  const [formError, setFormError] = useState('');
  const [creating, setCreating] = useState(false);

  // One-time token modal
  const [createdAgent, setCreatedAgent] = useState(null);
  const tokenDialogRef = useRef(null);

  // Revoke confirmation modal
  const [revokeTarget, setRevokeTarget] = useState(null);
  const [revoking, setRevoking] = useState(false);
  const revokeDialogRef = useRef(null);

  // Delete confirmation modal & hide inactive toggle
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [deleting, setDeleting] = useState(false);
  const deleteDialogRef = useRef(null);
  const [hideInactive, setHideInactive] = useState(false);

  const [toast, setToast] = useState(null);

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 3000);
  };

  const fetchAgents = useCallback(async () => {
    setLoading(true);
    setError('');
    try {
      const data = await listAgents();
      setAgents(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(err.message || 'Failed to load agents.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchAgents();
  }, [fetchAgents]);

  useEffect(() => {
    if (createdAgent && tokenDialogRef.current && !tokenDialogRef.current.open) {
      tokenDialogRef.current.showModal();
    }
  }, [createdAgent]);

  useEffect(() => {
    if (revokeTarget && revokeDialogRef.current && !revokeDialogRef.current.open) {
      revokeDialogRef.current.showModal();
    }
  }, [revokeTarget]);

  useEffect(() => {
    if (deleteTarget && deleteDialogRef.current && !deleteDialogRef.current.open) {
      deleteDialogRef.current.showModal();
    }
  }, [deleteTarget]);

  const visibleAgents = useMemo(() => {
    if (!hideInactive) return agents;
    return agents.filter((agent) => (agent.status || '').toLowerCase() === 'active');
  }, [agents, hideInactive]);

  const inactiveCount = useMemo(
    () => agents.filter((agent) => (agent.status || '').toLowerCase() !== 'active').length,
    [agents]
  );

  const toggleScope = (scopeId) => {
    setScopes((prev) =>
      prev.includes(scopeId) ? prev.filter((s) => s !== scopeId) : [...prev, scopeId]
    );
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    setFormError('');

    const cleanName = name.trim();
    const numericBudget = Number(budget);

    if (!cleanName) {
      setFormError('Agent name is required.');
      return;
    }
    if (!Number.isFinite(numericBudget) || numericBudget <= 0) {
      setFormError('Budget must be greater than 0.');
      return;
    }
    if (scopes.length === 0) {
      setFormError('Select at least one permission scope.');
      return;
    }

    setCreating(true);
    try {
      const created = await createAgent({
        name: cleanName,
        scopes,
        budget: numericBudget,
        expires_in_hours: Number(expiresInHours),
      });
      setCreatedAgent(created);
      setName('');
      setBudget('1000');
      setScopes(['shop:read', 'shop:buy']);
      setExpiresInHours('24');
      await fetchAgents();
      onDataChange?.();
    } catch (err) {
      setFormError(err.message || 'Failed to create agent.');
    } finally {
      setCreating(false);
    }
  };

  const closeTokenModal = () => {
    if (tokenDialogRef.current?.open) {
      tokenDialogRef.current.close();
      tokenDialogRef.current.returnValue = '';
    }
    setCreatedAgent(null);
  };

  const closeRevokeModal = () => {
    if (revokeDialogRef.current?.open) {
      revokeDialogRef.current.close();
      revokeDialogRef.current.returnValue = '';
    }
    setRevokeTarget(null);
  };

  const confirmRevoke = async () => {
    if (!revokeTarget) return;
    setRevoking(true);
    try {
      await revokeAgent(revokeTarget.id);
      const revokedName = revokeTarget.name;
      closeRevokeModal();
      showToast(`Revoked "${revokedName}". Future token calls will fail.`);
      await fetchAgents();
      onDataChange?.();
    } catch (err) {
      showToast(err.message || 'Failed to revoke agent.', 'error');
    } finally {
      setRevoking(false);
    }
  };

  const closeDeleteModal = () => {
    if (deleteDialogRef.current?.open) {
      deleteDialogRef.current.close();
      deleteDialogRef.current.returnValue = '';
    }
    setDeleteTarget(null);
  };

  const confirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      await deleteAgent(deleteTarget.id);
      const deletedName = deleteTarget.name;
      closeDeleteModal();
      showToast(`Deleted "${deletedName}". Audit logs preserved.`);
      await fetchAgents();
      onDataChange?.();
    } catch (err) {
      showToast(err.message || 'Failed to delete agent.', 'error');
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-slate-100">Agents & Passports</h1>
          <p className="mt-0.5 text-sm text-slate-400">
            Issue scoped tokens with hard Rs. budgets and automatic expiry.
          </p>
        </div>
        <button
          type="button"
          onClick={fetchAgents}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-900 px-3 py-2 text-xs font-medium text-slate-300 transition hover:bg-slate-800 disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {/* Create agent card */}
      <section className="rounded-xl border border-slate-800 bg-slate-900 p-5 shadow-lg">
        <div className="mb-4 flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400">
            <Plus className="h-4 w-4" />
          </div>
          <h2 className="text-base font-medium text-slate-100">Issue New Agent Passport</h2>
        </div>

        <form onSubmit={handleCreate} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="sm:col-span-1">
              <label htmlFor="agent-name" className="mb-1.5 block text-xs font-medium text-slate-300">
                Agent Name <span className="text-rose-400">*</span>
              </label>
              <input
                id="agent-name"
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Shopping Assistant"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
              />
            </div>

            <div>
              <label htmlFor="agent-budget" className="mb-1.5 block text-xs font-medium text-slate-300">
                Budget (Rs.) <span className="text-rose-400">*</span>
              </label>
              <input
                id="agent-budget"
                type="number"
                min="1"
                step="1"
                value={budget}
                onChange={(e) => setBudget(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
              />
            </div>

            <div>
              <label htmlFor="agent-expiry" className="mb-1.5 block text-xs font-medium text-slate-300">
                Expiry
              </label>
              <select
                id="agent-expiry"
                value={expiresInHours}
                onChange={(e) => setExpiresInHours(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
              >
                {EXPIRY_OPTIONS.map((opt) => (
                  <option key={opt.hours} value={opt.hours}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <span className="mb-2 block text-xs font-medium text-slate-300">
              Permission Scopes <span className="text-rose-400">*</span>
            </span>
            <div className="grid gap-2.5 sm:grid-cols-3">
              {ALL_SCOPES.map((scope) => {
                const checked = scopes.includes(scope.id);
                return (
                  <label
                    key={scope.id}
                    className={`flex cursor-pointer items-start gap-2.5 rounded-lg border p-3 transition ${
                      checked
                        ? 'border-indigo-500/50 bg-indigo-500/10'
                        : 'border-slate-800 bg-slate-950/60 hover:border-slate-700'
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleScope(scope.id)}
                      className="mt-0.5 h-4 w-4 rounded border-slate-600 bg-slate-900 text-indigo-500 focus:ring-indigo-500"
                    />
                    <div>
                      <div className="font-mono text-xs font-medium text-slate-100">{scope.label}</div>
                      <div className="text-[11px] text-slate-400">{scope.hint}</div>
                    </div>
                  </label>
                );
              })}
            </div>
          </div>

          {formError && (
            <p className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {formError}
            </p>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={creating}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white shadow-sm transition hover:bg-indigo-500 disabled:opacity-50"
            >
              <KeyRound className="h-4 w-4" />
              {creating ? 'Issuing Passport...' : 'Create Agent & Issue Token'}
            </button>
          </div>
        </form>
      </section>

      {/* Agents list */}
      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-medium uppercase tracking-wider text-slate-400">
            Registered Agents ({visibleAgents.length}
            {hideInactive && inactiveCount > 0 ? ` of ${agents.length}` : ''})
          </h2>

          {agents.length > 0 && (
            <button
              type="button"
              onClick={() => setHideInactive((prev) => !prev)}
              aria-pressed={hideInactive}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                hideInactive
                  ? 'border-indigo-500/50 bg-indigo-500/15 text-indigo-300'
                  : 'border-slate-800 bg-slate-900 text-slate-400 hover:bg-slate-800 hover:text-slate-200'
              }`}
            >
              <EyeOff className="h-3.5 w-3.5" />
              {hideInactive ? 'Showing active only' : 'Hide expired & revoked'}
              {inactiveCount > 0 && (
                <span className="rounded-full bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                  {inactiveCount}
                </span>
              )}
            </button>
          )}
        </div>

        {error && <ErrorBanner message={error} onRetry={fetchAgents} />}

        {loading ? (
          <div className="rounded-xl border border-slate-800 bg-slate-900">
            <Spinner label="Loading agents..." />
          </div>
        ) : agents.length === 0 ? (
          <EmptyState
            title="No agents issued yet"
            description="Create your first agent passport above to generate a signed token."
          />
        ) : visibleAgents.length === 0 ? (
          <EmptyState
            title="All agents are expired or revoked"
            description='Turn off "Showing active only" above to view or delete inactive agents.'
          />
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {visibleAgents.map((agent) => {
              const spentPct =
                agent.budget > 0 ? Math.min(100, Math.round((agent.spent / agent.budget) * 100)) : 0;
              const isRevoked = agent.status === 'revoked';

              return (
                <article
                  key={agent.id}
                  className="flex flex-col justify-between rounded-xl border border-slate-800 bg-slate-900 p-5 shadow-md"
                >
                  <div>
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <h3 className="text-base font-semibold text-slate-100">{agent.name}</h3>
                        <p className="font-mono text-xs text-slate-400">{agent.id}</p>
                      </div>
                      <StatusBadge status={agent.status} />
                    </div>

                    <div className="mt-3 flex flex-wrap gap-1.5">
                      {(agent.scopes || []).map((scope) => (
                        <span
                          key={scope}
                          className="rounded-md border border-slate-700 bg-slate-950 px-2 py-0.5 font-mono text-[11px] text-indigo-300"
                        >
                          {scope}
                        </span>
                      ))}
                    </div>

                    {/* Budget progress */}
                    <div className="mt-4 space-y-1.5">
                      <div className="flex items-center justify-between text-xs">
                        <span className="text-slate-400">
                          Spent <span className="font-medium text-slate-200">Rs.{agent.spent}</span> of Rs.
                          {agent.budget}
                        </span>
                        <span className="font-medium text-emerald-400">
                          Rs.{agent.remaining} left
                        </span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
                        <div
                          className={`h-full rounded-full transition-all ${
                            spentPct >= 90
                              ? 'bg-rose-500'
                              : spentPct >= 60
                              ? 'bg-amber-400'
                              : 'bg-indigo-500'
                          }`}
                          style={{ width: `${spentPct}%` }}
                        />
                      </div>
                    </div>
                  </div>

                  <div className="mt-4 flex items-center justify-between gap-2 border-t border-slate-800/80 pt-3.5 text-xs">
                    <span className="text-slate-400">
                      Expires:{' '}
                      <span className="font-medium text-slate-200">
                        {formatRelativeExpiry(agent.expires_at, agent.status)}
                      </span>
                    </span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        disabled={isRevoked}
                        onClick={() => setRevokeTarget(agent)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-xs font-medium text-rose-300 transition hover:bg-rose-500/20 disabled:cursor-not-allowed disabled:border-slate-800 disabled:bg-slate-800/60 disabled:text-slate-500"
                      >
                        <ShieldOff className="h-3.5 w-3.5" />
                        {isRevoked ? 'Revoked' : 'Revoke'}
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeleteTarget(agent)}
                        aria-label={`Delete ${agent.name}`}
                        title="Delete agent"
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/70 px-2.5 py-1.5 text-xs font-medium text-slate-300 transition hover:border-rose-500/40 hover:bg-rose-500/15 hover:text-rose-300"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        Delete
                      </button>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* One-time token native modal dialog */}
      <dialog
        ref={tokenDialogRef}
        aria-labelledby="token-modal-title"
        onClose={closeTokenModal}
        className="m-auto w-full max-w-lg rounded-2xl border border-slate-700 bg-slate-900 p-6 text-slate-100 shadow-2xl"
      >
        {createdAgent && (
          <div className="space-y-4">
            <div className="flex items-start gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-amber-500/15 text-amber-300">
                <ShieldAlert className="h-5 w-5" />
              </div>
              <div>
                <h1 id="token-modal-title" className="text-lg font-semibold text-slate-100">
                  Passport Created for {createdAgent.name}
                </h1>
                <p className="mt-1 text-xs font-medium text-amber-300">
                  Copy this token now. It will not be shown again.
                </p>
              </div>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-400">Signed Bearer Token</span>
                <CopyButton text={createdAgent.token} label="Copy token" />
              </div>
              <pre className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-xs text-indigo-300">
                {createdAgent.token}
              </pre>
            </div>

            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium text-slate-400">Ready for agent/.env</span>
                <CopyButton text={`AGENT_TOKEN=${createdAgent.token}`} label="Copy .env line" />
              </div>
              <pre className="overflow-x-auto rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-xs text-emerald-300">
                {`AGENT_TOKEN=${createdAgent.token}`}
              </pre>
            </div>

            <div className="flex justify-end pt-2">
              <button
                type="button"
                autoFocus
                onClick={closeTokenModal}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-indigo-500"
              >
                I have copied the token
              </button>
            </div>
          </div>
        )}
      </dialog>

      {/* Revoke confirmation native modal dialog */}
      <dialog
        ref={revokeDialogRef}
        aria-labelledby="revoke-modal-title"
        onClose={closeRevokeModal}
        className="m-auto w-full max-w-md rounded-2xl border border-slate-700 bg-slate-900 p-6 text-slate-100 shadow-2xl"
      >
        {revokeTarget && (
          <div className="space-y-4">
            <div>
              <h1 id="revoke-modal-title" className="text-lg font-semibold text-slate-100">
                Revoke {revokeTarget.name}?
              </h1>
              <p className="mt-1.5 text-sm text-slate-400">
                This immediately invalidates token <span className="font-mono text-slate-300">{revokeTarget.id}</span>. Any further API requests from this agent will fail with 401.
              </p>
            </div>

            <div className="flex justify-end gap-2.5 pt-2">
              <button
                type="button"
                autoFocus
                disabled={revoking}
                onClick={closeRevokeModal}
                className="rounded-lg border border-slate-700 bg-slate-800 px-4 py-2 text-sm font-medium text-slate-200 transition hover:bg-slate-700"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={revoking}
                onClick={confirmRevoke}
                className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-rose-500 disabled:opacity-50"
              >
                {revoking ? 'Revoking...' : 'Revoke Agent'}
              </button>
            </div>
          </div>
        )}
      </dialog>

      {/* Delete confirmation native modal dialog */}
      <dialog
        ref={deleteDialogRef}
        aria-labelledby="delete-modal-title"
        onClose={closeDeleteModal}
        className="m-auto w-full max-w-md rounded-2xl border border-slate-700 bg-slate-900 p-6 text-slate-100 shadow-2xl"
      >
        {deleteTarget && (
          <div className="space-y-4">
            <div>
              <h1 id="delete-modal-title" className="text-lg font-semibold text-slate-100">
                Delete {deleteTarget.name}?
              </h1>
              <p className="mt-1.5 text-sm text-slate-400">
                This permanently removes agent <span className="font-mono text-slate-300">{deleteTarget.id}</span> along with its purchases and memory. Existing audit logs are preserved.
              </p>
            </div>

            <div className="flex justify-end gap-2.5 pt-2">
              <button
                type="button"
                autoFocus
                disabled={deleting}
                onClick={closeDeleteModal}
                className="rounded-lg border border-slate-700 bg-slate-800 px-4 py-2 text-sm font-medium text-slate-200 transition hover:bg-slate-700"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={confirmDelete}
                className="rounded-lg bg-rose-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-rose-500 disabled:opacity-50"
              >
                {deleting ? 'Deleting...' : 'Delete Agent'}
              </button>
            </div>
          </div>
        )}
      </dialog>

      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </div>
  );
}
