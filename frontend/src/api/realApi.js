// Real HTTP + SSE client calling the AgentPass backend defined in docs/API_CONTRACT.md.

const BASE_URL = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '');

async function request(path, options = {}) {
  const response = await fetch(`${BASE_URL}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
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
    const message = (data && data.error) || `Request failed with status ${response.status}`;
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

export function listAudit(limit = 100) {
  return request(`/audit?limit=${encodeURIComponent(limit)}`);
}

export function subscribeAuditStream(onEvent, onStatusChange) {
  const source = new EventSource(`${BASE_URL}/audit/stream`);

  source.onopen = () => {
    onStatusChange?.('connected');
  };

  source.onmessage = (event) => {
    try {
      const entry = JSON.parse(event.data);
      onEvent?.(entry);
    } catch {
      // Ignore malformed keepalive or non-JSON frames
    }
  };

  source.onerror = () => {
    onStatusChange?.('reconnecting');
  };

  return () => {
    source.close();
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
