import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";

import { api, ApiError, unwrap } from "../api/client";
import { useAuth } from "../auth/AuthProvider";
import { Button, Card, Notice, TextField } from "../ui";
import s from "../companies/layout.module.css";

const MIN_LENGTH = 10;

export function AccountPage() {
  const { state, endSession } = useAuth();
  const [errors, setErrors] = useState<Record<string, string>>({});

  const change = useMutation({
    mutationFn: (body: { current_password: string; new_password: string }) =>
      unwrap(api.POST("/api/v1/users/me/password", { body })),
    // A API encerra todas as sessões (inclusive esta) ao trocar a senha.
    onSuccess: () => endSession("password_changed"),
    onError: (error) => setErrors(error instanceof ApiError ? error.fields : {}),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const current = String(data.get("current_password"));
    const next = String(data.get("new_password"));
    const found: Record<string, string> = {};
    if (next.length < MIN_LENGTH) found.new_password = `Use pelo menos ${MIN_LENGTH} caracteres.`;
    else if (next === current) found.new_password = "A nova senha precisa ser diferente da atual.";
    if (next !== String(data.get("confirm"))) found.confirm = "As senhas não conferem.";
    setErrors(found);
    if (Object.keys(found).length) return;
    change.mutate({ current_password: current, new_password: next });
  }

  return (
    <main className={s.picker}>
      <div className="rise">
        <Link to="/" className={s.accountLink}>
          ← Voltar
        </Link>
        <h1 className={s.pickerTitle} style={{ marginTop: "var(--s3)" }}>
          Minha conta
        </h1>
        <p className={s.eyebrow}>
          {state.user?.full_name} · {state.user?.email}
        </p>
      </div>
      <Card className="rise">
        <form onSubmit={submit} style={{ display: "grid", gap: "var(--s4)" }} aria-labelledby="password-title">
          <div>
            <h2 id="password-title" style={{ fontSize: "var(--text-lg)" }}>
              Trocar a senha
            </h2>
            <p style={{ color: "var(--ink-2)", marginTop: "var(--s1)" }}>
              Troque a senha recebida no primeiro acesso. Depois da troca, você entra de novo em todos os aparelhos.
            </p>
          </div>
          {change.isError && !Object.keys(errors).length && <Notice tone="critical">{change.error.message}</Notice>}
          <TextField
            label="Senha atual"
            name="current_password"
            type="password"
            autoComplete="current-password"
            required
            error={errors.current_password}
          />
          <TextField
            label="Nova senha"
            name="new_password"
            type="password"
            autoComplete="new-password"
            required
            hint={`Pelo menos ${MIN_LENGTH} caracteres. Uma frase curta é mais fácil de lembrar e difícil de adivinhar.`}
            error={errors.new_password}
          />
          <TextField label="Confirme a nova senha" name="confirm" type="password" autoComplete="new-password" required error={errors.confirm} />
          <Button type="submit" variant="primary" busy={change.isPending}>
            Trocar senha
          </Button>
        </form>
      </Card>
    </main>
  );
}
