import { createContext, useContext, useState, useEffect, useCallback } from "react";
import { api } from "../services/api";
import { getSession, signInWithPassword, signOut } from "../services/supabase-auth";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const loadUser = useCallback(async () => {
    try {
      const session = await getSession();
      setUser(session?.access_token ? await api.me() : null);
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadUser(); }, [loadUser]);

  const login = useCallback(async ({ email, password }) => {
    await signInWithPassword({ email, password });
    try {
      const principal = await api.me();
      setUser(principal);
      return principal;
    } catch (error) {
      await signOut();
      throw error;
    }
  }, []);

  const logout = useCallback(async () => {
    try { await signOut(); } finally {
      setUser(null);
      window.location.assign("/login");
    }
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, logout, isAuthenticated: Boolean(user) }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within an AuthProvider");
  return context;
};
