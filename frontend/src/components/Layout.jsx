// App shell providing responsive sidebar navigation, pending badge, and sandbox top bar.
import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  Bot,
  CheckSquare,
  Database,
  Menu,
  ScrollText,
  Shield,
  X,
} from 'lucide-react';
import { isMockMode } from '../api/client';

const NAV_ITEMS = [
  { to: '/', label: 'Agents', icon: Bot, end: true },
  { to: '/approvals', label: 'Approvals', icon: CheckSquare, showBadge: true },
  { to: '/audit', label: 'Audit Log', icon: ScrollText },
  { to: '/memory', label: 'Memory & Sandbox', icon: Database },
];

export default function Layout({ children, pendingCount = 0 }) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const navContent = (
    <nav className="flex flex-1 flex-col gap-1 px-3 py-4" aria-label="Main navigation">
      {NAV_ITEMS.map(({ to, label, icon: Icon, end, showBadge }) => (
        <NavLink
          key={to}
          to={to}
          end={end}
          onClick={() => setMobileOpen(false)}
          className={({ isActive }) =>
            `flex items-center justify-between rounded-lg px-3 py-2.5 text-sm font-medium transition ${
              isActive
                ? 'bg-indigo-500/15 text-indigo-300 ring-1 ring-inset ring-indigo-500/30'
                : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-100'
            }`
          }
        >
          <span className="flex items-center gap-2.5">
            <Icon className="h-4 w-4" />
            {label}
          </span>
          {showBadge && pendingCount > 0 && (
            <span
              aria-label={`${pendingCount} pending approvals`}
              className="inline-flex min-w-5 items-center justify-center rounded-full bg-amber-400/20 px-1.5 py-0.5 text-xs font-semibold text-amber-300 ring-1 ring-amber-400/40"
            >
              {pendingCount}
            </span>
          )}
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-slate-950 text-slate-100">
      {/* Desktop sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-800 bg-slate-900/60 md:flex">
        <div className="flex h-16 items-center gap-2.5 border-b border-slate-800 px-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-indigo-500/20 text-indigo-400 ring-1 ring-indigo-500/30">
            <Shield className="h-5 w-5" />
          </div>
          <div>
            <div className="text-base font-semibold tracking-tight text-slate-100">AgentPass</div>
            <div className="text-[11px] text-slate-400">Agent Identity & Spend</div>
          </div>
        </div>
        {navContent}
        <div className="border-t border-slate-800 p-4 text-xs text-slate-400">
          Mode:{' '}
          <span className={isMockMode ? 'font-medium text-indigo-300' : 'font-medium text-emerald-400'}>
            {isMockMode ? 'Mock (in-memory)' : 'Live Backend'}
          </span>
        </div>
      </aside>

      {/* Mobile sidebar drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 flex md:hidden">
          <div
            className="fixed inset-0 bg-slate-950/75 backdrop-blur-xs"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-50 flex w-64 flex-col border-r border-slate-800 bg-slate-900">
            <div className="flex h-16 items-center justify-between border-b border-slate-800 px-5">
              <div className="flex items-center gap-2.5">
                <Shield className="h-5 w-5 text-indigo-400" />
                <span className="text-base font-semibold text-slate-100">AgentPass</span>
              </div>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            {navContent}
          </aside>
        </div>
      )}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between border-b border-slate-800 bg-slate-950/85 px-4 backdrop-blur-md sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-lg border border-slate-800 bg-slate-900 p-2 text-slate-300 hover:bg-slate-800 md:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>
            <div className="flex items-center gap-2 md:hidden">
              <Shield className="h-5 w-5 text-indigo-400" />
              <span className="font-semibold text-slate-100">AgentPass</span>
            </div>
            <span className="hidden text-sm text-slate-400 md:inline">
              Owner Control Plane
            </span>
          </div>

          <div className="flex items-center gap-2.5">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/30 bg-amber-500/10 px-3 py-1 text-xs font-medium text-amber-300">
              <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
              SANDBOX - fake money
            </span>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6">
          {children}
        </main>
      </div>
    </div>
  );
}
