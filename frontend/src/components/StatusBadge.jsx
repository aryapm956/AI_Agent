// Color-coded status pill for agent, approval, and audit states.
import React from 'react';

const STATUS_STYLES = {
  approved: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
  active: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
  denied: 'bg-rose-500/15 text-rose-400 border-rose-500/30',
  revoked: 'bg-rose-500/15 text-rose-400 border-rose-500/30',
  pending: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  pending_approval: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  expired: 'bg-slate-700/40 text-slate-400 border-slate-600/40',
};

const LABELS = {
  pending_approval: 'pending approval',
};

export default function StatusBadge({ status }) {
  const key = (status || '').toLowerCase();
  const style = STATUS_STYLES[key] || 'bg-slate-700/40 text-slate-300 border-slate-600/40';
  const label = LABELS[key] || key || 'unknown';

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${style}`}
    >
      {label}
    </span>
  );
}
