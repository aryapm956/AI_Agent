// API facade that selects mockApi or realApi based on VITE_USE_MOCK.
import * as realApi from './realApi';
import * as mockApi from './mockApi';

export const isMockMode = import.meta.env.VITE_USE_MOCK === 'true';

const activeApi = isMockMode ? mockApi : realApi;

export const listAgents = (...args) => activeApi.listAgents(...args);
export const createAgent = (...args) => activeApi.createAgent(...args);
export const revokeAgent = (...args) => activeApi.revokeAgent(...args);
export const deleteAgent = (...args) => activeApi.deleteAgent(...args);
export const listApprovals = (...args) => activeApi.listApprovals(...args);
export const decideApproval = (...args) => activeApi.decideApproval(...args);
export const listAudit = (...args) => activeApi.listAudit(...args);
export const subscribeAuditStream = (...args) => activeApi.subscribeAuditStream(...args);
export const listAgentMemory = (...args) => activeApi.listAgentMemory(...args);
export const runSandbox = (...args) => activeApi.runSandbox(...args);
