import { describe, expect, it } from "vitest";

import type { Schemas } from "../api/client";
import { startOfPreviousMonth } from "../accounts/AccountsPage";
import { onboardingSteps } from "./Onboarding";

const issue = (code: string) => ({ code, severity: "blocking", message: "" }) as unknown as Schemas["IssueRead"];
const ALL = ["max_debt_service_ratio", "min_cash_reserve_days", "target_operating_margin"];

const done = (steps: ReturnType<typeof onboardingSteps>) => Object.fromEntries(steps.map((s) => [s.key, s.done]));

describe("onboardingSteps", () => {
  it("empresa recém-criada: nada concluído", () => {
    const steps = onboardingSteps({ activeAccounts: 0, hasTransactions: false, quality: [issue("no_cash_accounts")], missingParameters: ALL });
    expect(done(steps)).toEqual({ accounts: false, history: false, parameters: false });
  });

  it("conta cadastrada, mas pouco histórico: o movimento continua pendente", () => {
    const steps = onboardingSteps({ activeAccounts: 1, hasTransactions: true, quality: [issue("short_history")], missingParameters: ALL });
    expect(done(steps)).toEqual({ accounts: true, history: false, parameters: false });
  });

  it("um aviso que não é de histórico não prende o passo do movimento", () => {
    const steps = onboardingSteps({ activeAccounts: 2, hasTransactions: true, quality: [issue("unclassified_expenses")], missingParameters: [] });
    expect(done(steps)).toEqual({ accounts: true, history: true, parameters: true });
  });

  it("basta faltar um parâmetro para o passo das metas ficar pendente", () => {
    const steps = onboardingSteps({ activeAccounts: 1, hasTransactions: true, quality: [], missingParameters: ["max_debt_service_ratio"] });
    expect(done(steps).parameters).toBe(false);
  });
});

describe("onboardingSteps: movimento", () => {
  it("conta cadastrada e nenhum lançamento: o movimento fica pendente mesmo sem aviso de histórico", () => {
    // Regressão: com saldo inicial no passado, a API não avisa "histórico curto", só
    // "lançamentos atrasados" (o mesmo código de uma empresa em uso que parou de lançar).
    const steps = onboardingSteps({ activeAccounts: 1, hasTransactions: false, quality: [], missingParameters: [] });
    expect(done(steps).history).toBe(false);
  });

  it("já lançando com pouco histórico: mostra quanto falta, na mensagem da API", () => {
    const short = { code: "short_history", severity: "blocking", message: "Faltam 12 dias." } as unknown as Schemas["IssueRead"];
    const steps = onboardingSteps({ activeAccounts: 1, hasTransactions: true, quality: [short], missingParameters: [] });
    expect(steps.find((s) => s.key === "history")?.text).toBe("Faltam 12 dias.");
  });
});

describe("startOfPreviousMonth", () => {
  it.each([
    ["2026-12-18", "2026-11-01"],
    ["2027-01-05", "2026-12-01"],
    ["2026-03-31", "2026-02-01"],
  ])("%s -> %s", (today, expected) => {
    expect(startOfPreviousMonth(today)).toBe(expected);
  });
});
