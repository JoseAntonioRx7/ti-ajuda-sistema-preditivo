import { useState, type FormEvent } from "react";
import { Navigate, useLocation } from "react-router";

import { ApiError } from "../api/client";
import { Button, Notice, TextField } from "../ui";
import { useAuth } from "./AuthProvider";
import s from "./login.module.css";

export function LoginPage() {
  const { state, login } = useAuth();
  const location = useLocation();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (state.status === "authenticated") {
    const from = (location.state as { from?: string } | null)?.from ?? "/";
    return <Navigate to={from} replace />;
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    try {
      await login(String(data.get("email")), String(data.get("password")));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Não foi possível entrar.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className={s.page}>
      <div className={`${s.panel} rise`}>
        <div className={s.brand}>
          <img src="/favicon.svg" alt="" width={36} height={36} />
          <span>TIajuda</span>
        </div>
        <h1 className={s.title}>Entrar</h1>
        <p className={s.subtitle}>Decisões do seu negócio com base nos seus números.</p>

        {state.status === "anonymous" && state.notice === "expired" && (
          <Notice tone="info">Sua sessão terminou. Entre de novo para continuar.</Notice>
        )}
        {state.status === "anonymous" && state.notice === "password_changed" && (
          <Notice tone="info">Senha alterada. Entre com a nova senha.</Notice>
        )}
        {error && <Notice tone="critical">{error}</Notice>}

        <form className={s.form} onSubmit={submit} noValidate={false}>
          <TextField label="E-mail" name="email" type="email" autoComplete="username" required autoFocus />
          <TextField label="Senha" name="password" type="password" autoComplete="current-password" required />
          <Button type="submit" variant="primary" busy={busy} className={s.submit}>
            {busy ? "Entrando…" : "Entrar"}
          </Button>
        </form>
        <p className={s.footnote}>Uso interno da TIentrega. Acesso criado pelo administrador.</p>
      </div>
    </main>
  );
}
