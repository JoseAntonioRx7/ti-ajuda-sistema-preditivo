import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";

import { Skeleton } from "../ui";
import { useAuth } from "./AuthProvider";

export function RequireAuth({ children }: { children: ReactNode }) {
  const { state } = useAuth();
  const location = useLocation();
  if (state.status === "checking") {
    return (
      <div style={{ padding: 48, maxWidth: 480, margin: "0 auto", display: "grid", gap: 12 }}>
        <span className="visually-hidden">Carregando…</span>
        <Skeleton height={20} width="40%" />
        <Skeleton height={120} />
      </div>
    );
  }
  if (state.status === "anonymous") {
    // Depois de trocar a senha, volta para o início, não para o formulário de senha.
    const from = state.notice === "password_changed" ? "/" : location.pathname;
    return <Navigate to="/entrar" replace state={{ from }} />;
  }
  return <>{children}</>;
}
