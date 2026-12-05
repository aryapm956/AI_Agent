// Real HTTP + SSE client calling the AgentPass backend.

const BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');
const ADMIN_API_KEY = import.meta.env.VITE_ADMIN_API_KEY || '';

function buildAdminHeaders(extraHeaders = {}) {
  const headers = {
    'Content-Type': 'application/json',
    ...extraHeaders,
  };
  if (ADMIN_API_KEY) {
    headers['X-Admin-Key'] = ADMIN_API_KEY;
  }
  return headers;
}

async function request(path, options = {}) {
  const response = await fetch(`${BASE_URL}${path}`, {
    ...options,
    headers: buildAdminHeaders(options.headers),
  });

  let data = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { error: text };
    }
  }

  if (!response.ok) {
    const message =
      (data && (data.error || data.detail)) || `Request failed with status ${response.status}`;
    throw new Error(message);
  }

  return data;
}

export function listAgents() {
  return request('/agents');
}

export function createAgent(payload) {
  return request('/agents', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function revokeAgent(agentId) {
  return request(`/agents/${encodeURIComponent(agentId)}/revoke`, {
    method: 'POST',
  });
}

export function deleteAgent(agentId) {
  return request(`/agents/${encodeURIComponent(agentId)}`, {
    method: 'DELETE',
  });
}

export function listApprovals(status = 'pending') {
  const query = status ? `?status=${encodeURIComponent(status)}` : '';
  return request(`/approvals${query}`);
}

export function decideApproval(approvalId, decision) {
  return request(`/approvals/${encodeURIComponent(approvalId)}/decision`, {
    method: 'POST',
    body: JSON.stringify({ decision }),
  });
}

export async function listAudit(limit = 100) {
  const data = await request(`/audit?limit=${encodeURIComponent(limit)}`);
  return Array.isArray(data) ? data : data?.items || [];
}

export function subscribeAuditStream(onEvent, onStatusChange) {
  let activeSource = null;
  let reconnectTimer = null;
  let closed = false;

  const connect = async () => {
    if (closed) return;
    onStatusChange?.('reconnecting');

    try {
      const ticketRes = await request('/audit/stream-ticket', { method: 'POST' });
      if (closed) return;

      const streamUrl = `${BASE_URL}/audit/stream?ticket=${encodeURIComponent(ticketRes.ticket)}`;
      const source = new EventSource(streamUrl);
      activeSource = source;

      source.onopen = () => {
        onStatusChange?.('connected');
      };

      const handleMessage = (event) => {
        try {
          const entry = JSON.parse(event.data);
          onEvent?.(entry);
        } catch {
          // Ignore malformed keepalive or non-JSON frames
        }
      };

      source.onmessage = handleMessage;
      source.addEventListener('audit', handleMessage);

      source.onerror = () => {
        source.close();
        if (activeSource === source) {
          activeSource = null;
        }
        onStatusChange?.('reconnecting');
        if (!closed && !reconnectTimer) {
          reconnectTimer = setTimeout(() => {
            reconnectTimer = null;
            connect();
          }, 2500);
        }
      };
    } catch {
      onStatusChange?.('reconnecting');
      if (!closed && !reconnectTimer) {
        reconnectTimer = setTimeout(() => {
          reconnectTimer = null;
          connect();
        }, 3000);
      }
    }
  };

  connect();

  return () => {
    closed = true;
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (activeSource) {
      activeSource.close();
      activeSource = null;
    }
  };
}

export function listAgentMemory(agentId) {
  return request(`/memory?agent_id=${encodeURIComponent(agentId)}`);
}

export function runSandbox() {
  return request('/sandbox/run', {
    method: 'POST',
  });
}
