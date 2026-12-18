import { Link, Navigate } from "react-router";

import { useAuth } from "../auth/AuthProvider";
import { Button, Card, EmptyState, Notice, Skeleton } from "../ui";
import { useCompanies } from "./queries";
import s from "./layout.module.css";

const ROLE_LABEL = { owner: "Dono", admin: "Administrador", member: "Colaborador", viewer: "Leitura" } as const;

export function CompanyPicker() {
  const { state, logout } = useAuth();
  const companies = useCompanies();

  if (companies.data?.length === 1) {
    return <Navigate to={`/empresas/${companies.data[0]!.id}`} replace />;
  }

  return (
    <main className={s.picker}>
      <div className="rise">
        <p className={s.eyebrow}>Olá, {state.user?.full_name.split(" ")[0]}</p>
        <h1 className={s.pickerTitle}>Escolha a empresa</h1>
      </div>
      {companies.isPending && <Skeleton height={72} />}
      {companies.isError && <Notice tone="critical">{companies.error.message}</Notice>}
      {companies.data?.length === 0 && (
        <Card>
          <EmptyState title="Nenhuma empresa ainda">
            Peça ao administrador da TIentrega para incluir você em uma empresa.
          </EmptyState>
        </Card>
      )}
      <ul className={s.companyList}>
        {companies.data?.map((company) => (
          <li key={company.id}>
            <Link to={`/empresas/${company.id}`} className={s.companyItem}>
              <span className={s.companyInitial} aria-hidden="true">
                {company.name.slice(0, 1)}
              </span>
              <span>
                <strong>{company.name}</strong>
                <small>{ROLE_LABEL[company.my_role]}</small>
              </span>
            </Link>
          </li>
        ))}
      </ul>
      <Button variant="ghost" onClick={() => void logout()}>
        Sair
      </Button>
    </main>
  );
}
