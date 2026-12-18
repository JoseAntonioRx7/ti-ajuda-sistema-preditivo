import { useQuery } from "@tanstack/react-query";

import { api, unwrap } from "../api/client";

export function useCompanies() {
  return useQuery({
    queryKey: ["companies"],
    queryFn: () => unwrap(api.GET("/api/v1/companies")),
    staleTime: 5 * 60_000,
  });
}
