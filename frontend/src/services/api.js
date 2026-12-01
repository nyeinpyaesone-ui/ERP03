/**
 * API Client — typed fetch wrapper with auth token injection.
 * All requests go through /api which Vite proxies to the backend /api/v1.
 */

import { readAuthToken } from './token-storage.js';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api';

class ApiError extends Error {
  constructor(message, status, data) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

async function request(path, options = {}) {
  const token = readAuthToken();
  const headers = {
    'Content-Type': 'application/json',
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...options.headers,
  };

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  let data;
  const contentType = res.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    data = await res.json();
  } else {
    data = { message: await res.text() };
  }

  if (!res.ok) {
    throw new ApiError(
      data.detail || data.message || `Request failed (${res.status})`,
      res.status,
      data
    );
  }

  return data;
}

export const api = {
  // Auth
  login: (payload) => request('/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
  register: (payload) => request('/auth/register', { method: 'POST', body: JSON.stringify(payload) }),
  me: () => request('/auth/me'),

  // Business
  createBusiness: (payload) => request('/businesses', { method: 'POST', body: JSON.stringify(payload) }),
  listBusinesses: () => request('/businesses'),

  // Sales
  createSale: (payload) => request('/sales', { method: 'POST', body: JSON.stringify(payload) }),
  listSales: (params) => {
    const qs = new URLSearchParams(params).toString();
    return request(`/sales?${qs}`);
  },

  // POS
  listPosCatalog: ({ branch_id, warehouse_id, search, barcode }) => {
    const params = new URLSearchParams({ branch_id, warehouse_id });
    if (search) params.set('search', search);
    if (barcode) params.set('barcode', barcode);
    return request(\`/pos/catalog?\${params.toString()}\`);
  },
  checkoutPos: (payload, idempotencyKey) => request('/pos/checkout', {
    method: 'POST',
    headers: { 'X-Idempotency-Key': idempotencyKey },
    body: JSON.stringify(payload),
  }),
  getPosReceipt: (invoiceId, branchId) => {
    const params = new URLSearchParams({ branch_id: branchId });
    return request(\`/pos/receipts/\${invoiceId}?\${params.toString()}\`);
  },

  // Finance
  listFinanceAccounts: () => request('/finance/accounts'),
  createFinanceAccount: (payload) => request('/finance/accounts', {
    method: 'POST',
    body: JSON.stringify(payload),
  }),
  createFinanceJournal: (payload, idempotencyKey) => request('/finance/journals', {
    method: 'POST',
    headers: { 'X-Idempotency-Key': idempotencyKey },
    body: JSON.stringify(payload),
  }),
  getTrialBalance: ({ branch_id, currency = 'MMK' }) => {
    const params = new URLSearchParams({ branch_id, currency });
    return request(\`/finance/trial-balance?\${params.toString()}\`);
  },

  // Products
  listProducts: (params) => {
    const qs = new URLSearchParams(params).toString();
    return request(`/products?${qs}`);
  },
  createProduct: (payload) => request('/products', { method: 'POST', body: JSON.stringify(payload) }),

  // Customers
  listCustomers: (params) => {
    const qs = new URLSearchParams(params).toString();
    return request(`/customers?${qs}`);
  },
  createCustomer: (payload) => request('/customers', { method: 'POST', body: JSON.stringify(payload) }),

  // Health
  health: () => request('/healthz'),
};

export { ApiError };
