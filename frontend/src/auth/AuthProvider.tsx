import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

import { api, refreshSession, unwrap, type Schemas } from "../api/client";
import { session } from "../api/session";

type User = Schemas["UserRead"];
type AuthState =
  | { status: "checking"; user: null }
  | { status: "anonymous"; user: null; notice?: "expired" | "password_changed" }
  | { status: "authenticated"; user: User };

type AuthContextValue = {
  state: AuthState;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  /** Encerra a sessão local depois que a API já a encerrou (ex.: troca de senha). */
  endSession: (notice: "password_changed") => void;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [state, setState] = useState<AuthState>({ status: "checking", user: null });

  // Ao abrir o app: tenta retomar a sessão pelo cookie de renovação.
  useEffect(() => {
    let active = true;
    void refreshSession().then((body) => {
      if (!active) return;
      setState(body ? { status: "authenticated", user: body.user } : { status: "anonymous", user: null });
    });
    return () => {
      active = false;
    };
  }, []);

  // Renovação falhou no meio do uso: volta ao login sem deixar dados de outra sessão.
  useEffect(
    () =>
      session.onExpired(() => {
        queryClient.clear();
        setState({ status: "anonymous", user: null, notice: "expired" });
      }),
    [queryClient],
  );

  const login = useCallback(async (email: string, password: string) => {
    const body = await unwrap(api.POST("/api/v1/auth/login", { body: { email, password } }));
    session.set(body.access_token);
    setState({ status: "authenticated", user: body.user });
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.POST("/api/v1/auth/logout");
    } finally {
      session.clear();
      queryClient.clear();
      setState({ status: "anonymous", user: null });
    }
  }, [queryClient]);

  const endSession = useCallback(
    (notice: "password_changed") => {
      session.clear();
      queryClient.clear();
      setState({ status: "anonymous", user: null, notice });
    },
    [queryClient],
  );

  const value = useMemo(() => ({ state, login, logout, endSession }), [state, login, logout, endSession]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth fora do AuthProvider");
  return value;
}
