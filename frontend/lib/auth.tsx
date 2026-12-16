"use client";
// Access tokens live only for this page session.
import { createContext, useContext, useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import * as api from "./api";


interface User {
  id: number;
  email: string;
  name: string | null;
  institution: string | null;
  picture: string | null;
  created_at: string;
}

interface AuthState {
  token: string | null;
  user: User | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  loginWithToken: (token: string) => Promise<void>;
  setUser: (u: User) => void;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  useEffect(() => {
    try {
      localStorage.removeItem("studymate_token");
    } catch {
      // Storage may be disabled. Current sessions never read it.
    }
  }, []);

  useEffect(() => {
    if (!token) return;
    const payload = token.split(".")[1].replaceAll("-", "+").replaceAll("_", "/");
    const expiry = JSON.parse(atob(payload)).exp * 1000;
    const timer = setTimeout(() => window.location.replace("/login?expired=1"), Math.max(0, expiry - Date.now()));
    return () => clearTimeout(timer);
  }, [token]);

  const applyToken = useCallback(async (tok: string) => {
    const u = await api.getMe(tok);
    setToken(tok);
    setUser(u);
  }, []);

  const login = useCallback(
    async (email: string, password: string) => {
      const { access_token } = await api.login(email, password);
      await applyToken(access_token);
    },
    [applyToken],
  );

  const register = useCallback(
    async (email: string, password: string) => {
      const { access_token } = await api.register(email, password);
      await applyToken(access_token);
    },
    [applyToken],
  );

  const logout = useCallback(() => {
    if (token) void api.logout(token).catch(() => {});
    setToken(null);
    setUser(null);
  }, [token]);

  return (
    <AuthContext.Provider
      value={{ token, user, loading: false, login, register, loginWithToken: applyToken, setUser, logout }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}

// Redirect to /login if there is no token once loading has settled.
export function useRequireAuth() {
  const auth = useAuth();
  const router = useRouter();
  useEffect(() => {
    if (!auth.loading && !auth.token) router.replace("/login");
  }, [auth.loading, auth.token, router]);
  return auth;
}
