import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../services/api";
import { getSession, signUp } from "../services/supabase-auth";

export default function RegisterPage() {
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();

  const handleSubmit = async event => {
    event.preventDefault(); setLoading(true); setError(null);
    const form = new FormData(event.currentTarget);
    const email = String(form.get("email")).trim().toLowerCase();
    const password = String(form.get("password"));
    const displayName = String(form.get("display_name"));
    try {
      await signUp({ email, password, displayName });
      await api.register({ business_code: form.get("business_code"), email, password, display_name: displayName });
      const session = await getSession();
      if (session?.access_token) window.location.assign("/");
      else navigate("/login?registered=true", { replace: true });
    } catch (err) {
      setError(`Account setup did not finish: ${err.message}. If the Supabase account was created, contact an ERP administrator before retrying.`);
    } finally { setLoading(false); }
  };

  return <div className="min-h-screen flex items-center justify-center bg-gray-50"><div className="w-full max-w-md px-6">
    <div className="mb-8 text-center"><h2 className="mt-4 text-2xl font-bold tracking-tight text-gray-900">Create ERP03 Account</h2><p className="mt-2 text-sm text-gray-600">Create your identity and register your business.</p></div>
    <div className="bg-white p-8 rounded-lg shadow-sm border border-gray-200">
      {error && <div role="alert" className="mb-6 p-4 rounded-md bg-red-50 border border-red-200 text-red-700 text-sm">{error}</div>}
      <form onSubmit={handleSubmit} className="space-y-5">
        <div><label className="block text-sm font-medium text-gray-700 mb-1" htmlFor="business_code">Business Code</label><input id="business_code" name="business_code" type="text" required placeholder="e.g. MYCOMPANY" className="w-full px-3 py-2 border border-gray-300 rounded-md" /></div>
        <div><label className="block text-sm font-medium text-gray-700 mb-1" htmlFor="display_name">Display Name</label><input id="display_name" name="display_name" type="text" required placeholder="Admin User" className="w-full px-3 py-2 border border-gray-300 rounded-md" /></div>
        <div><label className="block text-sm font-medium text-gray-700 mb-1" htmlFor="email">Email</label><input id="email" name="email" type="email" autoComplete="email" required placeholder="admin@company.com" className="w-full px-3 py-2 border border-gray-300 rounded-md" /></div>
        <div><label className="block text-sm font-medium text-gray-700 mb-1" htmlFor="password">Password</label><input id="password" name="password" type="password" autoComplete="new-password" minLength={12} required className="w-full px-3 py-2 border border-gray-300 rounded-md" /><p className="mt-1 text-xs text-gray-500">Minimum 12 characters.</p></div>
        <button type="submit" disabled={loading} className="w-full py-3 px-4 rounded-md text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-50">{loading ? "Creating account..." : "Create account"}</button>
      </form>
    </div>
    <p className="mt-6 text-center text-sm text-gray-600">Already registered? <Link to="/login" className="font-medium text-blue-600 hover:text-blue-500">Sign in</Link></p>
  </div></div>;
}
