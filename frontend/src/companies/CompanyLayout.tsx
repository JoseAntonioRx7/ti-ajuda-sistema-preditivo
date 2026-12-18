import { useMemo } from "react";
import { Link, NavLink, Outlet, useParams } from "react-router";

import { useAuth } from "../auth/AuthProvider";
import { todayIn } from "../lib/format";
import { Button, Card, EmptyState, Skeleton } from "../ui";
import { IconArrowDown, IconArrowUp, IconHome, IconList, IconLogout, IconSliders, IconUser, IconWallet } from "../ui/icons";
import { CompanyContext, scopeFor } from "./CompanyContext";
import { useCompanies } from "./queries";
import s from "./layout.module.css";

const NAV = [
  { to: "", label: "Painel", icon: IconHome, end: true },
  { to: "lancamentos", label: "Lançamentos", icon: IconList },
  { to: "contas-a-pagar", label: "Contas a pagar", icon: IconArrowDown },
  { to: "contas-a-receber", label: "Contas a receber", icon: IconArrowUp },
  { to: "contas", label: "Contas e saldos", icon: IconWallet },
  { to: "parametros", label: "Parâmetros", icon: IconSliders },
];

export function CompanyLayout() {
  const { companyId } = useParams();
  const { state, logout } = useAuth();
  const companies = useCompanies();
  const company = companies.data?.find((c) => c.id === companyId);
  const scope = useMemo(
    () => (company ? scopeFor(company, todayIn(company.timezone)) : null),
    [company],
  );

  if (companies.isPending) {
    return (
      <div className={s.loading}>
        <Skeleton height={28} width={220} />
        <Skeleton height={160} />
      </div>
    );
  }
  if (!scope) {
    return (
      <main className={s.picker}>
        <Card>
          <EmptyState title="Empresa não encontrada">
            Ela não existe ou você não participa dela. <Link to="/">Ver minhas empresas</Link>
          </EmptyState>
        </Card>
      </main>
    );
  }

  return (
    <CompanyContext.Provider value={scope}>
      <div className={s.shell}>
        <aside className={s.sidebar}>
          <Link to="/" className={s.brand} title="Trocar de empresa">
            <img src="/favicon.svg" alt="" width={28} height={28} />
            <span>
              <strong>{scope.company.name}</strong>
              <small>TIajuda</small>
            </span>
          </Link>
          <nav aria-label="Principal" className={s.nav}>
            {NAV.map(({ to, label, icon: Icon, end }) => (
              <NavLink key={to} to={to} end={end} className={({ isActive }) => (isActive ? s.active : undefined)}>
                <Icon size={18} />
                <span>{label}</span>
              </NavLink>
            ))}
          </nav>
          <div className={s.account}>
            <Link to="/conta" className={s.accountLink} aria-label={`Minha conta: ${state.user?.full_name ?? ""}`}>
              <IconUser size={15} /> {state.user?.full_name}
            </Link>
            <Button variant="ghost" size="small" onClick={() => void logout()}>
              <IconLogout size={15} /> Sair
            </Button>
          </div>
        </aside>
        <main className={s.content}>
          <Outlet />
        </main>
      </div>
    </CompanyContext.Provider>
  );
}
