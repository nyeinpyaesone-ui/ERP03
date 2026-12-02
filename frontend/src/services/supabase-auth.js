import { clearAuthToken, readAuthToken, writeAuthToken } from "./token-storage.js";

const SESSION_KEY = "erp03_supabase_session";
const SUPABASE_URL = import.meta.env.VITE_SUPABASE_URL;
const SUPABASE_KEY = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;

function ensureConfigured() {
  if (!SUPABASE_URL || !SUPABASE_KEY) throw new Error("Supabase Auth is not configured. Set VITE_SUPABASE_URL and VITE_SUPABASE_PUBLISHABLE_KEY.");
}
function readSession() {
  try { const value = localStorage.getItem(SESSION_KEY); return value ? JSON.parse(value) : null; }
  catch { return null; }
}
function persistSession(session) {
  if (!session?.access_token || !session?.refresh_token) throw new Error("Supabase did not return a complete authentication session.");
  const stored = { access_token: session.access_token, refresh_token: session.refresh_token, expires_at: session.expires_at || Math.floor(Date.now() / 1000) + Number(session.expires_in || 3600), token_type: session.token_type || "bearer" };
  localStorage.setItem(SESSION_KEY, JSON.stringify(stored)); writeAuthToken(stored.access_token); return stored;
}
function clearSession() { localStorage.removeItem(SESSION_KEY); clearAuthToken(); }
async function authRequest(path, { body, accessToken } = {}) {
  ensureConfigured();
  const response = await fetch(`${(SUPABASE_URL.endsWith("/") ? SUPABASE_URL.slice(0, -1) : SUPABASE_URL)}/auth/v1/${path}`, { method: "POST", headers: { apikey: SUPABASE_KEY, "Content-Type": "application/json", ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.msg || payload.message || payload.error_description || "Supabase authentication failed.");
  return payload;
}
export async function getSession() {
  const session = readSession(); if (!session) return null;
  if (Number(session.expires_at) > Math.floor(Date.now() / 1000) + 60) { if (readAuthToken() !== session.access_token) writeAuthToken(session.access_token); return session; }
  try { return persistSession(await authRequest("token?grant_type=refresh_token", { body: { refresh_token: session.refresh_token } })); }
  catch { clearSession(); return null; }
}
export async function getAccessToken() { return (await getSession())?.access_token || null; }
export async function signInWithPassword({ email, password }) { return persistSession(await authRequest("token?grant_type=password", { body: { email, password } })); }
export async function signUp({ email, password, displayName }) {
  const data = await authRequest("signup", { body: { email, password, data: { display_name: displayName } } });
  if (Array.isArray(data.user?.identities) && data.user.identities.length === 0) {
    throw new Error("An account with this email already exists. Sign in instead.");
  }
  if (data.access_token && data.refresh_token) persistSession(data);
  return data;
}
export async function signOut() {
  const session = await getSession();
  try { if (session?.access_token) await authRequest("logout", { accessToken: session.access_token }); }
  finally { clearSession(); }
}
