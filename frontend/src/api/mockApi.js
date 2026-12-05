// In-memory mock implementation of docs/API_CONTRACT.md for offline hackathon demos.

const APPROVAL_THRESHOLD = 300;

const delay = (ms = 350) =>
  new Promise((resolve) => setTimeout(resolve, ms + Math.floor(Math.random() * 200)));

const nowIso = (offsetMs = 0) => new Date(Date.now() + offsetMs).toISOString();

const randomTokenPart = () => Math.random().toString(36).slice(2, 10);

const STORE_ITEMS = [
  { id: 'item_1', name: 'Notebook', price: 200 },
  { id: 'item_2', name: 'Laptop', price: 900 },
  { id: 'item_3', name: 'Keyboard', price: 400 },
  { id: 'item_4', name: 'Pen Pack', price: 50 },
];

// Module-level in-memory state
let nextAgentNum = 102;
let nextApprovalNum = 2;
let nextAuditId = 4;

const agents = [
  {
    id: 'agt_101',
    name: 'Demo Assistant',
    scopes: ['shop:read', 'shop:buy', 'memory:rw'],
    budget: 1000,
    spent: 200,
    remaining: 800,
    status: 'active',
    expires_at: nowIso(23 * 3600 * 1000),
    created_at: nowIso(-3600 * 1000),
  },
];

const approvals = [
  {
    id: 'apr_1',
    agent_id: 'agt_101',
    agent_name: 'Demo Assistant',
    item_name: 'Keyboard',
    amount: 400,
    status: 'pending',
    created_at: nowIso(-15 * 60 * 1000),
  },
];

const audit = [
  {
    id: 3,
    timestamp: nowIso(-15 * 60 * 1000),
    agent_id: 'agt_101',
    agent_name: 'Demo Assistant',
    action: 'buy_item',
    amount: 400,
    result: 'pending_approval',
    reason: 'amount over Rs.300 requires human approval',
  },
  {
    id: 2,
    timestamp: nowIso(-20 * 60 * 1000),
    agent_id: 'agt_101',
    agent_name: 'Demo Assistant',
    action: 'buy_item',
    amount: 900,
    result: 'denied',
    reason: 'over budget',
  },
  {
    id: 1,
    timestamp: nowIso(-25 * 60 * 1000),
    agent_id: 'agt_101',
    agent_name: 'Demo Assistant',
    action: 'buy_item',
    amount: 200,
    result: 'approved',
    reason: 'within budget',
  },
];

const memoryByAgent = {
  agt_101: [
    {
      key: 'favorite_brand',
      value: 'Logitech',
      updated_at: nowIso(-40 * 60 * 1000),
    },
    {
      key: 'shipping_tier',
      value: 'standard',
      updated_at: nowIso(-30 * 60 * 1000),
    },
  ],
};

// Lightweight pub/sub emitter for mock SSE audit stream
const auditListeners = new Set();

function pushAuditRow({ agent_id, agent_name, action, amount, result, reason }) {
  const entry = {
    id: nextAuditId++,
    timestamp: nowIso(),
    agent_id,
    agent_name,
    action,
    amount,
    result,
    reason,
  };
  audit.unshift(entry);
  for (const listener of auditListeners) {
    listener(entry);
  }
  return entry;
}

function syncExpiry(agent) {
  if (agent.status === 'active' && new Date(agent.expires_at).getTime() <= Date.now()) {
    agent.status = 'expired';
  }
  return agent;
}

function executeBuy(agent, item, quantity = 1) {
  const amount = item.price * quantity;
  syncExpiry(agent);

  // Policy order: revoked/expired -> scope -> budget -> >300 threshold
  if (agent.status === 'revoked') {
    pushAuditRow({
      agent_id: agent.id,
      agent_name: agent.name,
      action: 'buy_item',
      amount,
      result: 'denied',
      reason: 'agent revoked',
    });
    return {
      result: 'denied',
      reason: 'agent revoked',
      amount,
      remaining_budget: agent.remaining,
      approval_id: null,
    };
  }

  if (agent.status === 'expired') {
    pushAuditRow({
      agent_id: agent.id,
      agent_name: agent.name,
      action: 'buy_item',
      amount,
      result: 'denied',
      reason: 'agent expired',
    });
    return {
      result: 'denied',
      reason: 'agent expired',
      amount,
      remaining_budget: agent.remaining,
      approval_id: null,
    };
  }

  if (!agent.scopes.includes('shop:buy')) {
    pushAuditRow({
      agent_id: agent.id,
      agent_name: agent.name,
      action: 'buy_item',
      amount,
      result: 'denied',
      reason: 'missing shop:buy scope',
    });
    return {
      result: 'denied',
      reason: 'missing shop:buy scope',
      amount,
      remaining_budget: agent.remaining,
      approval_id: null,
    };
  }

  if (amount > agent.remaining) {
    pushAuditRow({
      agent_id: agent.id,
      agent_name: agent.name,
      action: 'buy_item',
      amount,
      result: 'denied',
      reason: 'over budget',
    });
    return {
      result: 'denied',
      reason: 'over budget',
      amount,
      remaining_budget: agent.remaining,
      approval_id: null,
    };
  }

  if (amount > APPROVAL_THRESHOLD) {
    const approvalId = `apr_${nextApprovalNum++}`;
    approvals.unshift({
      id: approvalId,
      agent_id: agent.id,
      agent_name: agent.name,
      item_name: item.name,
      amount,
      status: 'pending',
      created_at: nowIso(),
    });
    pushAuditRow({
      agent_id: agent.id,
      agent_name: agent.name,
      action: 'buy_item',
      amount,
      result: 'pending_approval',
      reason: `amount over Rs.${APPROVAL_THRESHOLD} needs human approval`,
    });
    return {
      result: 'pending_approval',
      reason: `amount over Rs.${APPROVAL_THRESHOLD} needs human approval`,
      amount,
      remaining_budget: agent.remaining,
      approval_id: approvalId,
    };
  }

  agent.spent += amount;
  agent.remaining -= amount;
  pushAuditRow({
    agent_id: agent.id,
    agent_name: agent.name,
    action: 'buy_item',
    amount,
    result: 'approved',
    reason: 'within budget',
  });
  return {
    result: 'approved',
    reason: 'within budget',
    amount,
    remaining_budget: agent.remaining,
    approval_id: null,
  };
}

export async function listAgents() {
  await delay();
  return agents.map((a) => ({ ...syncExpiry(a), scopes: [...a.scopes] }));
}

export async function createAgent({ name, scopes, budget, expires_in_hours }) {
  await delay();
  const cleanName = (name || '').trim();
  if (!cleanName) {
    throw new Error('Agent name is required.');
  }
  const numericBudget = Number(budget);
  if (!Number.isFinite(numericBudget) || numericBudget <= 0) {
    throw new Error('Budget must be greater than 0.');
  }
  if (!Array.isArray(scopes) || scopes.length === 0) {
    throw new Error('Select at least one scope.');
  }

  const id = `agt_${nextAgentNum++}`;
  const hours = Number(expires_in_hours) || 24;
  const createdAt = nowIso();
  const expiresAt = nowIso(hours * 3600 * 1000);
  const newAgent = {
    id,
    name: cleanName,
    scopes: [...scopes],
    budget: numericBudget,
    spent: 0,
    remaining: numericBudget,
    status: 'active',
    expires_at: expiresAt,
    created_at: createdAt,
  };
  agents.unshift(newAgent);
  memoryByAgent[id] = [
    {
      key: 'policy_note',
      value: 'Sandbox passport initialized',
      updated_at: createdAt,
    },
  ];

  const token = `mock.jwt.${randomTokenPart()}.${randomTokenPart()}`;
  return {
    ...newAgent,
    scopes: [...newAgent.scopes],
    token,
  };
}

export async function revokeAgent(agentId) {
  await delay();
  const target = agents.find((a) => a.id === agentId);
  if (!target) {
    throw new Error('Agent not found.');
  }
  target.status = 'revoked';
  pushAuditRow({
    agent_id: target.id,
    agent_name: target.name,
    action: 'revoke_agent',
    amount: 0,
    result: 'revoked',
    reason: 'revoked by owner',
  });
  return { id: target.id, status: 'revoked' };
}

export async function deleteAgent(agentId) {
  await delay();
  const idx = agents.findIndex((a) => a.id === agentId);
  if (idx === -1) {
    throw new Error('Agent not found.');
  }
  const [removed] = agents.splice(idx, 1);
  delete memoryByAgent[agentId];
  pushAuditRow({
    agent_id: null,
    agent_name: removed.name,
    action: 'agent:delete',
    amount: 0,
    result: 'approved',
    reason: 'deleted by owner',
  });
  return { id: removed.id, name: removed.name, deleted: true };
}

export async function listApprovals(status = 'pending') {
  await delay(300);
  const filtered = status ? approvals.filter((item) => item.status === status) : approvals;
  return filtered.map((item) => ({ ...item }));
}

export async function decideApproval(approvalId, decision) {
  await delay();
  const item = approvals.find((a) => a.id === approvalId);
  if (!item) {
    throw new Error('Approval request not found.');
  }
  if (item.status !== 'pending') {
    throw new Error('Approval has already been decided.');
  }
  if (decision !== 'approve' && decision !== 'deny') {
    throw new Error('Decision must be approve or deny.');
  }

  if (decision === 'approve') {
    const agent = agents.find((a) => a.id === item.agent_id);
    if (agent) {
      if (agent.status === 'revoked') {
        throw new Error('Cannot approve: agent has been revoked.');
      }
      if (item.amount > agent.remaining) {
        throw new Error('Cannot approve: insufficient remaining budget.');
      }
      agent.spent += item.amount;
      agent.remaining -= item.amount;
    }
    item.status = 'approved';
    pushAuditRow({
      agent_id: item.agent_id,
      agent_name: item.agent_name,
      action: 'approval_decision',
      amount: item.amount,
      result: 'approved',
      reason: `owner approved ${item.item_name}`,
    });
  } else {
    item.status = 'denied';
    pushAuditRow({
      agent_id: item.agent_id,
      agent_name: item.agent_name,
      action: 'approval_decision',
      amount: item.amount,
      result: 'denied',
      reason: `owner denied ${item.item_name}`,
    });
  }

  return { id: item.id, status: item.status };
}

export async function listAudit(limit = 100) {
  await delay(300);
  return audit.slice(0, limit).map((row) => ({ ...row }));
}

export function subscribeAuditStream(onEvent, onStatusChange) {
  onStatusChange?.('connected');
  const handler = (entry) => {
    onEvent?.({ ...entry });
  };
  auditListeners.add(handler);

  return () => {
    auditListeners.delete(handler);
  };
}

export async function listAgentMemory(agentId) {
  await delay(300);
  const rows = memoryByAgent[agentId] || [];
  return rows.map((row) => ({ ...row }));
}

export async function runSandbox() {
  await delay(450);

  // Prefer the newest active agent with >= 1000 remaining so demo runs reflect directly on it
  let targetAgent = agents.find(
    (a) => syncExpiry(a).status === 'active' && a.scopes.includes('shop:buy') && a.remaining >= 1000
  );

  let isEphemeral = false;
  if (!targetAgent) {
    isEphemeral = true;
    targetAgent = {
      id: 'agt_sandbox',
      name: 'Sandbox Runner',
      scopes: ['shop:read', 'shop:buy'],
      budget: 1000,
      spent: 0,
      remaining: 1000,
      status: 'active',
      expires_at: nowIso(3600 * 1000),
    };
  }

  const notebook = STORE_ITEMS[0]; // Rs.200
  const laptop = STORE_ITEMS[1]; // Rs.900
  const keyboard = STORE_ITEMS[2]; // Rs.400

  const r1 = executeBuy(targetAgent, notebook, 1);
  const r2 = executeBuy(targetAgent, laptop, 1);
  const r3 = executeBuy(targetAgent, keyboard, 1);

  if (isEphemeral && r3.approval_id) {
    // Keep sandbox approval visible in Approvals page even when ephemeral runner was used
    const apr = approvals.find((a) => a.id === r3.approval_id);
    if (apr) {
      apr.agent_name = 'Sandbox Runner';
    }
  }

  return {
    scenarios: [
      {
        name: 'In-budget purchase',
        expected: 'approved',
        actual: r1.result,
        passed: r1.result === 'approved',
      },
      {
        name: 'Over-budget purchase',
        expected: 'denied',
        actual: r2.result,
        passed: r2.result === 'denied',
      },
      {
        name: 'Needs approval purchase',
        expected: 'pending_approval',
        actual: r3.result,
        passed: r3.result === 'pending_approval',
      },
    ],
  };
}
