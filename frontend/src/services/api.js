/** API client — forwards the current Supabase access token to FastAPI. */
import { getAccessToken } from "./supabase-auth";
const API_BASE = import.meta.env.VITE_API_BASE_URL || "/api";

class ApiError extends Error {
  constructor(message, status, data) { super(message); this.name = "ApiError"; this.status = status; this.data = data; }
}

async function request(path, options = {}) {
  const token = await getAccessToken();
  const headers = { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}), ...options.headers };
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const contentType = res.headers.get("content-type") || "";
  const data = contentType.includes("application/json") ? await res.json() : { message: await res.text() };
  if (!res.ok) throw new ApiError(data.detail || data.message || `Request failed (${res.status})`, res.status, data);
  return data;
}

export const api = {
  me: () => request("/auth/me"),
  register: payload => request("/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  createBusiness: payload => request("/businesses", { method: "POST", body: JSON.stringify(payload) }),
  listBusinesses: () => request("/businesses"),
  createSale: payload => request("/sales", { method: "POST", body: JSON.stringify(payload) }),
  listSales: params => request(`/sales?${new URLSearchParams(params).toString()}`),
  listProducts: params => request(`/products?${new URLSearchParams(params).toString()}`),
  createProduct: payload => request("/products", { method: "POST", body: JSON.stringify(payload) }),
  listCustomers: params => request(`/customers?${new URLSearchParams(params).toString()}`),
  createCustomer: payload => request("/customers", { method: "POST", body: JSON.stringify(payload) }),
  health: () => request("/healthz"),
};
export { ApiError };
