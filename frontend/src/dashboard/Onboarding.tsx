import { Link } from "react-router";

import type { Schemas } from "../api/client";
import { Card } from "../ui";
import { IconCheck } from "../ui/icons";
import s from "./dashboard.module.css";

/** Problemas de qualidade que significam "ainda não há movimento suficiente". */
const NEEDS_HISTORY = new Set(["no_cash_accounts", "period_without_data", "short_history"]);
const HISTORY_TEXT =
  "Entradas e saídas, e as contas a pagar e a receber. Com 30 dias lançados, o painel fica completo.";

export type Step = { key: string; title: string; text: string; to: string; action: string; done: boolean };

/** Passos do primeiro uso, derivados do que a API já informa. Função pura (testada). */
export function onboardingSteps(input: {
  activeAccounts: number;
  hasTransactions: boolean;
  quality: Schemas["IssueRead"][];
  missingParameters: string[];
}): Step[] {
  return [
    {
      key: "accounts",
      title: "Cadastre onde o dinheiro está",
      text: "Conta no banco, dinheiro no caixa, maquininha: cada uma com o saldo.",
      to: "contas",
      action: "Cadastrar contas",
      done: input.activeAccounts > 0,
    },
    {
      key: "history",
      title: "Registre o movimento",
      // Já lançando, mas com pouco histórico: a mensagem da API diz quanto falta.
      text: (input.hasTransactions && input.quality.find((q) => q.code === "short_history")?.message) || HISTORY_TEXT,
      to: "lancamentos",
      action: "Lançar",
      done:
        input.activeAccounts > 0 &&
        input.hasTransactions &&
        !input.quality.some((q) => NEEDS_HISTORY.has(q.code)),
    },
    {
      key: "parameters",
      title: "Defina as metas",
      text: "Reserva de caixa, margem desejada e limite para dívidas. É com elas que o TIajuda decide o que é alerta.",
      to: "parametros",
      action: "Definir metas",
      done: input.missingParameters.length === 0,
    },
  ];
}

export function Onboarding({ steps }: { steps: Step[] }) {
  const done = steps.filter((step) => step.done).length;
  const next = steps.find((step) => !step.done);
  return (
    <Card className={`${s.onboarding} rise`} aria-labelledby="onboarding-title">
      <div>
        <h2 id="onboarding-title" className={s.cardTitle}>
          Primeiros passos
        </h2>
        <p className={s.cardSubtitle}>
          {done} de {steps.length} concluídos
        </p>
      </div>
      <ol className={s.steps}>
        {steps.map((step, index) => (
          <li key={step.key} className={s.step} data-done={step.done || undefined} data-next={step === next || undefined}>
            <span className={s.stepMark} aria-hidden="true">
              {step.done ? <IconCheck size={14} /> : index + 1}
            </span>
            <span className={s.stepBody}>
              <strong>
                {step.title}
                {step.done && <span className="visually-hidden"> (concluído)</span>}
              </strong>
              <span>{step.text}</span>
            </span>
            {!step.done && (
              <Link to={step.to} className={step === next ? s.stepActionPrimary : s.stepAction}>
                {step.action}
              </Link>
            )}
          </li>
        ))}
      </ol>
    </Card>
  );
}
