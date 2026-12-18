import { createContext, useContext } from "react";

import type { Schemas } from "../api/client";

type Role = Schemas["MembershipRole"];
const RANK: Record<Role, number> = { viewer: 0, member: 1, admin: 2, owner: 3 };

export type CompanyScope = {
  company: Schemas["CompanyWithRole"];
  companyId: string;
  /** Hoje no fuso da empresa (AAAA-MM-DD). */
  today: string;
  /** Lança e decide sobre sugestões (member+). */
  canWrite: boolean;
  /** Altera parâmetros (admin+). */
  canAdmin: boolean;
};

export function scopeFor(company: Schemas["CompanyWithRole"], today: string): CompanyScope {
  const rank = RANK[company.my_role];
  return {
    company,
    companyId: company.id,
    today,
    canWrite: rank >= RANK.member,
    canAdmin: rank >= RANK.admin,
  };
}

export const CompanyContext = createContext<CompanyScope | null>(null);

export function useCompany(): CompanyScope {
  const value = useContext(CompanyContext);
  if (!value) throw new Error("useCompany fora de uma rota de empresa");
  return value;
}
