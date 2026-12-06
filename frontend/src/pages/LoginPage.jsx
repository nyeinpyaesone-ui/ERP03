import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../contexts/AuthContext";

export default function LoginPage() {
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const { login } = useAuth();

  const handleSubmit = async event => {
    event.preventDefault(); setLoading(true); setError(null);
    const form = new FormData(event.currentTarget);
    try {
      await login({ email: form.get("email"), password: form.get("password") });
      navigate(location.state?.from?.pathname || "/", { replace: true });
    } catch (err) { setError(err.message || "Login failed. Please check your credentials."); }
    finally { setLoading(false); }
  };

  return <div className="min-h-screen flex items-center justify-center bg-gray-50"><div className="w-full max-w-md px-6">
    <div className="mb-8 text-center"><h2 className="mt-4 text-2xl font-bold tracking-tight text-gray-900">Sign in to ERP03</h2><p className="mt-2 text-sm text-gray-600">Sign in with your ERP03 account email and password.</p></div>
    <div className="bg-white p-8 rounded-lg shadow-sm border border-gray-200">
      {error && <div role="alert" className="mb-6 p-4 rounded-md bg-red-50 border border-red-200 text-red-700 text-sm">{error}</div>}
      <form onSubmit={handleSubmit} className="space-y-6">
        <div><label className="block text-sm font-medium text-gray-700 mb-1" htmlFor="email">Email</label><input id="email" name="email" type="email" autoComplete="username" required className="w-full px-3 py-2 border border-gray-300 rounded-md focus:ring-2 focus:ring-blue-500 outline-none" /></div>
        <div><label className="block text-sm font-medium text-gray-700 mb-1" htmlFor="password">Password</label><input id="password" name="password" type="password" autoComplete="current-password" required className="w-full px-3 py-2 border border-gray-300 rounded-md focus:ring-2 focus:ring-blue-500 outline-none" /></div>
        <button type="submit" disabled={loading} className="w-full flex justify-center py-3 px-4 rounded-md text-sm font-medium text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-50">{loading ? "Signing in..." : "Sign in"}</button>
      </form>
    </div>
    <p className="mt-6 text-center text-sm text-gray-600">Don&apos;t have an account? <Link to="/register" className="font-medium text-blue-600 hover:text-blue-500">Create an account</Link></p>
  </div></div>;
}
