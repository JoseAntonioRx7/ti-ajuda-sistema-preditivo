import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, ApiError, unwrap } from "../api/client";
import { useCompany } from "../companies/CompanyContext";
import { useInvalidateCompany } from "../finance/queries";
import { date } from "../lib/format";
import { Button, Card, Notice, Skeleton, TextField } from "../ui";
import { PageHeader } from "../ui/PageHeader";
import s from "./parameters.module.css";

/** "15" (%) -> "0.1500"; vazio -> null (parâmetro desligado). */
function percentToRatio(text: string): string | null | undefined {
  const value = text.trim().replace(",", ".");
  if (!value) return null;
  if (!/^\d{1,3}(\.\d{1,2})?$/.test(value) || Number(value) > 100) return undefined;
  return (Number(value) / 100).toFixed(4);
}

function ratioToPercent(ratio: string | null): string {
  if (ratio === null) return "";
  return String(Number((Number(ratio) * 100).toFixed(2))).replace(".", ",");
}

export function ParametersPage() {
  const { companyId, canAdmin } = useCompany();
  const invalidate = useInvalidateCompany();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState(false);
  const params = useQuery({
    queryKey: ["parameters", companyId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/companies/{company_id}/analytics/parameters", { params: { path: { company_id: companyId } } })),
  });
  const save = useMutation({
    mutationFn: (body: {
      min_cash_reserve_days: number | null;
      target_operating_margin: string | null;
      max_debt_service_ratio: string | null;
    }) =>
      unwrap(api.PUT("/api/v1/companies/{company_id}/analytics/parameters", { params: { path: { company_id: companyId } }, body })),
    onSuccess: async () => {
      setSaved(true);
      await invalidate();
    },
    onError: (error) => setErrors(error instanceof ApiError ? error.fields : {}),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaved(false);
    const data = new FormData(event.currentTarget);
    const days = String(data.get("min_cash_reserve_days")).trim();
    const margin = percentToRatio(String(data.get("target_operating_margin")));
    const debt = percentToRatio(String(data.get("max_debt_service_ratio")));
    const found: Record<string, string> = {};
    if (days && !/^\d{1,3}$/.test(days)) found.min_cash_reserve_days = "Use um número inteiro de dias (0 a 365).";
    if (margin === undefined) found.target_operating_margin = "Use uma porcentagem entre 0 e 100.";
    if (debt === undefined) found.max_debt_service_ratio = "Use uma porcentagem entre 0 e 100.";
    setErrors(found);
    if (Object.keys(found).length) return;
    save.mutate({
      min_cash_reserve_days: days ? Number(days) : null,
      target_operating_margin: margin ?? null,
      max_debt_service_ratio: debt ?? null,
    });
  }

  return (
    <>
      <PageHeader
        title="Parâmetros"
        subtitle="As metas da empresa. É com elas que o TIajuda decide o que é alerta para você."
      />
      <Card className={`${s.card} rise`}>
        {params.isPending && <Skeleton height={240} />}
        {params.isError && <Notice tone="critical">{params.error.message}</Notice>}
        {params.data && (
          <form onSubmit={submit} className={s.form}>
            {!canAdmin && <Notice tone="info">Só administradores da empresa podem alterar os parâmetros.</Notice>}
            {saved && <Notice tone="info">Parâmetros salvos. Alertas e sugestões já usam os novos valores.</Notice>}
            {save.isError && !Object.keys(errors).length && <Notice tone="critical">{save.error.message}</Notice>}
            <fieldset disabled={!canAdmin} className={s.fields}>
              <TextField
                label="Reserva mínima de caixa (dias)"
                name="min_cash_reserve_days"
                inputMode="numeric"
                defaultValue={params.data.min_cash_reserve_days ?? ""}
                error={errors.min_cash_reserve_days}
                hint="Quantos dias de saídas o caixa deve cobrir. Dias acompanham o tamanho do negócio melhor que um valor fixo."
              />
              <TextField
                label="Margem desejada (%)"
                name="target_operating_margin"
                inputMode="decimal"
                defaultValue={ratioToPercent(params.data.target_operating_margin)}
                error={errors.target_operating_margin}
                hint="Quanto das vendas deve sobrar depois das despesas da operação."
              />
              <TextField
                label="Limite para parcelas de dívida (% das vendas)"
                name="max_debt_service_ratio"
                inputMode="decimal"
                defaultValue={ratioToPercent(params.data.max_debt_service_ratio)}
                error={errors.max_debt_service_ratio}
                hint="Acima disso, as parcelas pesam demais no caixa."
              />
            </fieldset>
            <div className={s.footer}>
              <span>
                Deixe em branco para não avaliar.
                {params.data.updated_at && ` Última alteração em ${date(params.data.updated_at)}.`}
              </span>
              {canAdmin && (
                <Button type="submit" variant="primary" busy={save.isPending}>
                  Salvar parâmetros
                </Button>
              )}
            </div>
          </form>
        )}
      </Card>
    </>
  );
}
