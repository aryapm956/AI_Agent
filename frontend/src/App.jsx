// Root application component configuring routes and syncing live pending approval counts.
import React, { useCallback, useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { listApprovals } from './api/client';
import Layout from './components/Layout';
import AgentsPage from './pages/AgentsPage';
import ApprovalsPage from './pages/ApprovalsPage';
import AuditPage from './pages/AuditPage';
import MemorySandboxPage from './pages/MemorySandboxPage';

export default function App() {
  const [pendingCount, setPendingCount] = useState(0);

  const refreshPendingCount = useCallback(async (explicitCount) => {
    if (typeof explicitCount === 'number') {
      setPendingCount(explicitCount);
      return;
    }
    try {
      const list = await listApprovals('pending');
      setPendingCount(Array.isArray(list) ? list.length : 0);
    } catch {
      // Keep previous badge count on transient polling errors
    }
  }, []);

  useEffect(() => {
    refreshPendingCount();
    const interval = setInterval(() => refreshPendingCount(), 5000);
    return () => clearInterval(interval);
  }, [refreshPendingCount]);

  return (
    <BrowserRouter>
      <Layout pendingCount={pendingCount}>
        <Routes>
          <Route path="/" element={<AgentsPage onDataChange={refreshPendingCount} />} />
          <Route path="/approvals" element={<ApprovalsPage onDataChange={refreshPendingCount} />} />
          <Route path="/audit" element={<AuditPage />} />
          <Route path="/memory" element={<MemorySandboxPage onDataChange={refreshPendingCount} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Layout>
    </BrowserRouter>
  );
}
