"use client";
// The access token lives only in memory. The API keeps the session in an HttpOnly
// refresh cookie that page scripts cannot read: on load it restores the token,
// and a minute before the token expires it renews it.
import { createContext, useContext, useEffect, useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import * as api from "./api";

// Not a secret: it only records that this browser signed in, so anonymous visits
// skip the refresh call (and don't wake a sleeping API), and a sign-out whose
// request never arrived still leaves this browser signed out.
const SIGNED_IN = "studymate_session";
const RENEW_EARLY_MS = 60_000;

function remember(signedIn: boolean) {
  try {
    if (signedIn) localStorage.setItem(SIGNED_IN, "1");
    else localStorage.removeItem(SIGNED_IN);
  } catch {
    // Storage may be disabled. mayHaveSession() then always asks the server.
  }
}

function mayHaveSession() {
  try {
    return localStorage.getItem(SIGNED_IN) !== null;
  } catch {
    return true;
  }
}

function claims(token: string): { exp: number; sub?: string } {
  const payload = token.split(".")[1].replaceAll("-", "+").replaceAll("_", "/");
  return JSON.parse(atob(payload));
}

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
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const applyToken = useCallback(async (tok: string) => {
    const u = await api.getMe(tok);
    setToken(tok);
    setUser(u);
    remember(true);
  }, []);

  // Restore the session after a reload or in a new tab.
  useEffect(() => {
    try {
      localStorage.removeItem("studymate_token"); // left by versions that stored the token itself
    } catch {
      // Storage may be disabled.
    }
    let live = true;
    const restore = mayHaveSession()
      ? api.refresh().then((tok) => {
          if (!tok) remember(false);
          else if (live) return applyToken(tok);
        })
      : Promise.resolve();
    restore.catch(() => {}).finally(() => {
      if (live) setLoading(false);
    });
    return () => {
      live = false;
    };
  }, [applyToken]);

  // Renew the access token before it expires.
  useEffect(() => {
    if (!token) return;
    const { exp, sub } = claims(token);
    const ends = exp * 1000;
    // A minute early, or halfway for short lifetimes, so a new token never renews at once.
    const renewAt = Date.now() + Math.max(ends - Date.now() - RENEW_EARLY_MS, (ends - Date.now()) / 2);
    let live = true;
    let busy = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const renew = async () => {
      if (busy) return;
      busy = true;
      clearTimeout(timer);
      try {
        const next = await api.refresh();
        if (!live) return;
        if (next && claims(next).sub === sub) return setToken(next);
        // Another tab signed in to a different account: reload into that one.
        if (next) return window.location.replace("/dashboard");
      } catch {
        // The server could not be reached. Keep trying while the token still works.
        if (live && Date.now() < ends - 5000) {
          busy = false;
          timer = setTimeout(renew, 15_000);
          return;
        }
      }
      if (!live) return;
      remember(false);
      window.location.replace("/login?expired=1");
    };
    timer = setTimeout(renew, Math.max(0, renewAt - Date.now()));
    // Timers stall while a laptop sleeps, so check again when the tab is shown.
    const wake = () => {
      if (document.visibilityState === "visible" && Date.now() >= renewAt) void renew();
    };
    document.addEventListener("visibilitychange", wake);
    return () => {
      live = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", wake);
    };
  }, [token]);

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

  // Waits for the server to clear the refresh cookie, or the next page load
  // would restore the session.
  const logout = useCallback(async () => {
    remember(false);
    await api.logout(token).catch(() => {});
    setToken(null);
    setUser(null);
  }, [token]);

  return (
    <AuthContext.Provider
      value={{ token, user, loading, login, register, loginWithToken: applyToken, setUser, logout }}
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
