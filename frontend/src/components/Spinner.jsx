// Loading spinner component with optional status label.
import React from 'react';
import { Loader2 } from 'lucide-react';

export default function Spinner({ label = 'Loading...', size = 'md' }) {
  const iconSize = size === 'sm' ? 'h-4 w-4' : 'h-5 w-5';
  return (
    <div className="flex items-center justify-center gap-2.5 py-6 text-sm text-slate-400" role="status">
      <Loader2 className={`${iconSize} animate-spin text-indigo-400`} />
      <span>{label}</span>
    </div>
  );
}
