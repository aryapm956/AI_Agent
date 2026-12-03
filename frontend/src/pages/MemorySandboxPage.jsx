// Memory & Sandbox page: inspect per-agent key-value memory and run policy verification scenarios.
import React, { useCallback, useEffect, useState } from 'react';
import { Database, FlaskConical, Play, RefreshCw } from 'lucide-react';
import { listAgentMemory, listAgents, runSandbox } from '../api/client';
import EmptyState from '../components/EmptyState';
import ErrorBanner from '../components/ErrorBanner';
import Spinner from '../components/Spinner';

function formatDate(isoString) {
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return '-';
  return date.toLocaleString([], {
    hour: '2-digit',
    minute: '2-digit',
    month: 'short',
    day: 'numeric',
  });
}

function formatValue(val) {
  if (typeof val === 'string') return val;
  try {
    return JSON.stringify(val);
  } catch {
    return String(val);
  }
}

export default function MemorySandboxPage({ onDataChange }) {
  const [agents, setAgents] = useState([]);
  const [selectedAgentId, setSelectedAgentId] = useState('');
  const [agentsLoading, setAgentsLoading] = useState(true);
  const [agentsError, setAgentsError] = useState('');

  const [memoryRows, setMemoryRows] = useState([]);
  const [memoryLoading, setMemoryLoading] = useState(false);
  const [memoryError, setMemoryError] = useState('');

  const [sandboxRunning, setSandboxRunning] = useState(false);
  const [sandboxError, setSandboxError] = useState('');
  const [sandboxResult, setSandboxResult] = useState(null);

  const loadAgents = useCallback(async () => {
    setAgentsLoading(true);
    setAgentsError('');
    try {
      const list = await listAgents();
      const normalized = Array.isArray(list) ? list : [];
      setAgents(normalized);
      if (normalized.length > 0) {
        setSelectedAgentId((prev) =>
          normalized.some((a) => a.id === prev) ? prev : normalized[0].id
        );
      } else {
        setSelectedAgentId('');
      }
    } catch (err) {
      setAgentsError(err.message || 'Failed to load agents.');
    } finally {
      setAgentsLoading(false);
    }
  }, []);

  const loadMemory = useCallback(async (agentId) => {
    if (!agentId) {
      setMemoryRows([]);
      return;
    }
    setMemoryLoading(true);
    setMemoryError('');
    try {
      const rows = await listAgentMemory(agentId);
      setMemoryRows(Array.isArray(rows) ? rows : []);
    } catch (err) {
      setMemoryError(err.message || 'Failed to load agent memory.');
    } finally {
      setMemoryLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAgents();
  }, [loadAgents]);

  useEffect(() => {
    if (selectedAgentId) {
      loadMemory(selectedAgentId);
    }
  }, [selectedAgentId, loadMemory]);

  const handleRunSandbox = async () => {
    setSandboxRunning(true);
    setSandboxError('');
    try {
      const data = await runSandbox();
      setSandboxResult(data);
      onDataChange?.();
    } catch (err) {
      setSandboxError(err.message || 'Sandbox test run failed.');
    } finally {
      setSandboxRunning(false);
    }
  };

  const scenarios = sandboxResult?.scenarios || [];
  const passedCount = scenarios.filter((s) => s.passed).length;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-slate-100">Memory & Sandbox</h1>
        <p className="mt-0.5 text-sm text-slate-400">
          Inspect stored agent key-value memory and verify the policy engine scenarios.
        </p>
      </div>

      {/* Memory panel */}
      <section className="space-y-4 rounded-xl border border-slate-800 bg-slate-900 p-5 shadow-lg">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-500/15 text-indigo-400">
              <Database className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-base font-medium text-slate-100">Agent Memory Inspector</h2>
              <p className="text-xs text-slate-400">Read-only owner view of keys written with memory:rw</p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <select
              aria-label="Select agent"
              value={selectedAgentId}
              onChange={(e) => setSelectedAgentId(e.target.value)}
              disabled={agentsLoading || agents.length === 0}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500"
            >
              {agents.length === 0 ? (
                <option value="">No agents available</option>
              ) : (
                agents.map((agent) => (
                  <option key={agent.id} value={agent.id}>
                    {agent.name} ({agent.id})
                  </option>
                ))
              )}
            </select>

            <button
              type="button"
              onClick={() => loadMemory(selectedAgentId)}
              disabled={!selectedAgentId || memoryLoading}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:bg-slate-800 disabled:opacity-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${memoryLoading ? 'animate-spin' : ''}`} />
              Refresh
            </button>
          </div>
        </div>

        {agentsError && <ErrorBanner message={agentsError} onRetry={loadAgents} />}
        {memoryError && (
          <ErrorBanner message={memoryError} onRetry={() => loadMemory(selectedAgentId)} />
        )}

        {agentsLoading || memoryLoading ? (
          <Spinner label="Loading agent memory..." />
        ) : memoryRows.length === 0 ? (
          <EmptyState
            icon={Database}
            title="No memory keys stored"
            description="When this agent calls PUT /memory/{key}, saved entries will appear here."
          />
        ) : (
          <div className="overflow-hidden rounded-lg border border-slate-800 bg-slate-950/60">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-800 text-xs uppercase text-slate-400">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">Key</th>
                    <th className="px-4 py-2.5 font-medium">Value</th>
                    <th className="px-4 py-2.5 font-medium">Updated</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {memoryRows.map((row) => (
                    <tr key={row.key}>
                      <td className="px-4 py-2.5 font-mono text-xs text-indigo-300">{row.key}</td>
                      <td className="px-4 py-2.5 font-mono text-xs text-slate-200">
                        {formatValue(row.value)}
                      </td>
                      <td className="px-4 py-2.5 text-xs text-slate-400">
                        {formatDate(row.updated_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      {/* Sandbox panel */}
      <section className="space-y-4 rounded-xl border border-slate-800 bg-slate-900 p-5 shadow-lg">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-violet-500/15 text-violet-400">
              <FlaskConical className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-base font-medium text-slate-100">Policy Engine Sandbox</h2>
              <p className="text-xs text-slate-400">
                Runs the 3 standard scenarios (Rs.200 approved, Rs.900 denied, Rs.400 pending approval).
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleRunSandbox}
            disabled={sandboxRunning}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-indigo-500 disabled:opacity-50"
          >
            <Play className="h-4 w-4" />
            {sandboxRunning ? 'Running Scenarios...' : 'Run sandbox test'}
          </button>
        </div>

        {sandboxError && <ErrorBanner message={sandboxError} onRetry={handleRunSandbox} />}

        {sandboxRunning ? (
          <Spinner label="Executing sandbox test scenarios..." />
        ) : scenarios.length === 0 ? (
          <EmptyState
            icon={FlaskConical}
            title="Sandbox not run yet"
            description='Click "Run sandbox test" to verify in-budget, over-budget, and human-approval rules.'
          />
        ) : (
          <div className="space-y-3">
            <div className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-4 py-2.5 text-sm">
              <span className="text-slate-300">Sandbox Summary</span>
              <span
                className={`font-semibold ${
                  passedCount === scenarios.length ? 'text-emerald-400' : 'text-rose-400'
                }`}
              >
                {passedCount}/{scenarios.length} passed
              </span>
            </div>

            <div className="overflow-hidden rounded-lg border border-slate-800 bg-slate-950/60">
              <div className="overflow-x-auto">
                <table className="w-full text-left text-sm">
                  <thead className="border-b border-slate-800 text-xs uppercase text-slate-400">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">Scenario</th>
                      <th className="px-4 py-2.5 font-medium">Expected</th>
                      <th className="px-4 py-2.5 font-medium">Actual</th>
                      <th className="px-4 py-2.5 font-medium">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/80">
                    {scenarios.map((scenario) => (
                      <tr key={scenario.name}>
                        <td className="px-4 py-3 font-medium text-slate-200">{scenario.name}</td>
                        <td className="px-4 py-3 font-mono text-xs text-slate-300">
                          {scenario.expected}
                        </td>
                        <td className="px-4 py-3 font-mono text-xs text-slate-300">
                          {scenario.actual}
                        </td>
                        <td className="px-4 py-3">
                          <span
                            className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                              scenario.passed
                                ? 'border-emerald-500/30 bg-emerald-500/15 text-emerald-400'
                                : 'border-rose-500/30 bg-rose-500/15 text-rose-400'
                            }`}
                          >
                            {scenario.passed ? 'PASS' : 'FAIL'}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
