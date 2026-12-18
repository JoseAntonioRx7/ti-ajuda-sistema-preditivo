import { createBrowserRouter, Navigate } from "react-router";

import { AccountPage } from "../account/AccountPage";
import { AccountsPage } from "../accounts/AccountsPage";
import { LoginPage } from "../auth/LoginPage";
import { RequireAuth } from "../auth/RequireAuth";
import { CompanyLayout } from "../companies/CompanyLayout";
import { CompanyPicker } from "../companies/CompanyPicker";
import { DashboardPage } from "../dashboard/DashboardPage";
import { ParametersPage } from "../settings/ParametersPage";
import { TitlesPage } from "../titles/TitlesPage";
import { TransactionsPage } from "../transactions/TransactionsPage";

export const router = createBrowserRouter([
  { path: "/entrar", element: <LoginPage /> },
  {
    path: "/",
    element: (
      <RequireAuth>
        <CompanyPicker />
      </RequireAuth>
    ),
  },
  {
    path: "/conta",
    element: (
      <RequireAuth>
        <AccountPage />
      </RequireAuth>
    ),
  },
  {
    path: "/empresas/:companyId",
    element: (
      <RequireAuth>
        <CompanyLayout />
      </RequireAuth>
    ),
    children: [
      { index: true, element: <DashboardPage /> },
      { path: "lancamentos", element: <TransactionsPage /> },
      { path: "contas-a-pagar", element: <TitlesPage key="payables" kind="payables" /> },
      { path: "contas-a-receber", element: <TitlesPage key="receivables" kind="receivables" /> },
      { path: "contas", element: <AccountsPage /> },
      { path: "parametros", element: <ParametersPage /> },
    ],
  },
  { path: "*", element: <Navigate to="/" replace /> },
]);
