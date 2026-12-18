import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, unwrap, type Schemas } from "../api/client";
import { useCompany } from "../companies/CompanyContext";

type Path = { params: { path: { company_id: string } } };

function path(companyId: string): Path {
  return { params: { path: { company_id: companyId } } };
}

export function useSummary() {
  const { companyId } = useCompany();
  return useQuery({
    queryKey: ["summary", companyId],
    queryFn: () => unwrap(api.GET("/api/v1/companies/{company_id}/analytics/summary", path(companyId))),
  });
}

export function useProjection(horizon: 30 | 60 | 90) {
  const { companyId } = useCompany();
  return useQuery({
    queryKey: ["projection", companyId, horizon],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/companies/{company_id}/analytics/projection", {
          params: { path: { company_id: companyId }, query: { horizon_days: horizon } },
        }),
      ),
    placeholderData: (previous) => previous,
  });
}

/** Há pelo menos um lançamento? (Uma linha só: o total vem na resposta paginada.) */
export function useHasTransactions() {
  const { companyId } = useCompany();
  return useQuery({
    queryKey: ["has-transactions", companyId],
    queryFn: async () => {
      const page = await unwrap(
        api.GET("/api/v1/companies/{company_id}/transactions", {
          params: { path: { company_id: companyId }, query: { limit: 1 } },
        }),
      );
      return page.total > 0;
    },
  });
}

export function useCurrentAdvice() {
  const { companyId } = useCompany();
  return useQuery({
    queryKey: ["advice", companyId],
    queryFn: () => unwrap(api.GET("/api/v1/companies/{company_id}/diagnoses/current", path(companyId))),
  });
}

/** O diagnóstico gravado hoje, se houver: é nele que ficam as decisões sobre as sugestões. */
export function useTodayDiagnosis() {
  const { companyId, today } = useCompany();
  return useQuery({
    queryKey: ["diagnosis-today", companyId, today],
    queryFn: async () => {
      const list = await unwrap(
        api.GET("/api/v1/companies/{company_id}/diagnoses", {
          params: { path: { company_id: companyId }, query: { limit: 1 } },
        }),
      );
      const latest = list[0];
      if (!latest || latest.as_of !== today) return null;
      return unwrap(
        api.GET("/api/v1/companies/{company_id}/diagnoses/{diagnosis_id}", {
          params: { path: { company_id: companyId, diagnosis_id: latest.id } },
        }),
      );
    },
  });
}

type Suggestion = Schemas["SuggestionRead"];
type Recommendation = Schemas["RecommendationRead"];
export type Decision = "accepted" | "dismissed" | "done" | "open";

/** Compara os números sem depender da ordem das chaves (o JSONB do PostgreSQL reordena). */
function sameFigures(a: Record<string, string>, b: Record<string, string>): boolean {
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every((key) => a[key] === b[key]);
}

/** A mesma sugestão (mesmo alerta e os mesmos números) já gravada no diagnóstico de hoje. */
export function matchRecommendation(
  suggestion: Suggestion,
  diagnosis: Schemas["DiagnosisRead"] | null | undefined,
): Recommendation | undefined {
  return diagnosis?.recommendations.find(
    (r) =>
      r.code === suggestion.code &&
      r.alert_code === suggestion.alert_code &&
      sameFigures(r.figures, suggestion.figures),
  );
}

/**
 * Registrar uma decisão: se a sugestão ainda não está num diagnóstico gravado hoje (ou os
 * números mudaram desde então), grava um diagnóstico novo antes. Assim cada decisão fica
 * ligada à evidência que a pessoa viu.
 */
export function useDecide() {
  const { companyId, today } = useCompany();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (input: { suggestion: Suggestion; status: Decision; note?: string }) => {
      const key = ["diagnosis-today", companyId, today];
      let diagnosis = client.getQueryData<Schemas["DiagnosisRead"] | null>(key);
      let target = matchRecommendation(input.suggestion, diagnosis);
      if (!target) {
        diagnosis = await unwrap(api.POST("/api/v1/companies/{company_id}/diagnoses", path(companyId)));
        target = matchRecommendation(input.suggestion, diagnosis);
      }
      if (!diagnosis || !target) throw new Error("Os números mudaram. Atualize a página e tente de novo.");
      await unwrap(
        api.PATCH("/api/v1/companies/{company_id}/diagnoses/{diagnosis_id}/recommendations/{recommendation_id}", {
          params: {
            path: { company_id: companyId, diagnosis_id: diagnosis.id, recommendation_id: target.id },
          },
          body: { status: input.status, note: input.note ?? null },
        }),
      );
    },
    onSettled: () => client.invalidateQueries({ queryKey: ["diagnosis-today", companyId] }),
  });
}
