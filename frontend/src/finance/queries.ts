import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";

import { api, unwrap } from "../api/client";
import { useCompany } from "../companies/CompanyContext";

export function useAccounts() {
  const { companyId } = useCompany();
  return useQuery({
    queryKey: ["accounts", companyId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/companies/{company_id}/cash-accounts", { params: { path: { company_id: companyId } } })),
  });
}

export function useCategories() {
  const { companyId } = useCompany();
  return useQuery({
    queryKey: ["categories", companyId],
    queryFn: () =>
      unwrap(api.GET("/api/v1/companies/{company_id}/categories", { params: { path: { company_id: companyId } } })),
    staleTime: 5 * 60_000,
  });
}

/** Depois de um lançamento, tudo que depende do dinheiro da empresa fica velho. */
export function useInvalidateCompany() {
  const { companyId } = useCompany();
  const client = useQueryClient();
  return useCallback(
    () => client.invalidateQueries({ predicate: (query) => query.queryKey.includes(companyId) }),
    [client, companyId],
  );
}

export const ACTIVITY_LABEL = {
  operating: "Operação",
  investing: "Investimento",
  financing: "Dívidas",
  owner: "Sócios",
} as const;
