import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, ApiError, unwrap, type Schemas } from "../api/client";
import { useCompany } from "../companies/CompanyContext";
import { useInvalidateCompany } from "../finance/queries";
import { brl, date, isNegative, parseMoney } from "../lib/format";
import { Badge, Button, Card, Dialog, EmptyState, Notice, Segmented, SelectField, Skeleton, TextField, tableClass } from "../ui";
import { IconPlus } from "../ui/icons";
import { PageHeader } from "../ui/PageHeader";
import s from "../ui/lists.module.css";

type Account = Schemas["CashAccountRead"];
type Kind = Account["kind"];

export const KIND_LABEL: Record<Kind, string> = {
  bank: "Conta bancária",
  cash: "Dinheiro em caixa",
  digital_wallet: "Carteira digital ou maquininha",
};

/** "2026-12-18" -> "2026-11-01": começo do mês anterior, onde o extrato costuma começar. */
export function startOfPreviousMonth(today: string): string {
  const [year = 0, month = 1] = today.split("-").map(Number);
  const y = month === 1 ? year - 1 : year;
  const m = month === 1 ? 12 : month - 1;
  return `${y}-${String(m).padStart(2, "0")}-01`;
}

type Start = "today" | "past";

function AccountForm({ account, onClose }: { account: Account | null; onClose: () => void }) {
  const { companyId, today } = useCompany();
  const invalidate = useInvalidateCompany();
  const editing = account !== null;
  const [start, setStart] = useState<Start>("today");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const save = useMutation({
    mutationFn: (body: { name: string; kind: Kind; opening_balance: string; opening_balance_on: string }) =>
      editing
        ? unwrap(
            api.PATCH("/api/v1/companies/{company_id}/cash-accounts/{cash_account_id}", {
              params: { path: { company_id: companyId, cash_account_id: account.id } },
              body,
            }),
          )
        : unwrap(api.POST("/api/v1/companies/{company_id}/cash-accounts", { params: { path: { company_id: companyId } }, body })),
    onSuccess: async () => {
      await invalidate();
      onClose();
    },
    onError: (error) => setErrors(error instanceof ApiError ? error.fields : {}),
  });

  const toggle = useMutation({
    mutationFn: (is_active: boolean) =>
      unwrap(
        api.PATCH("/api/v1/companies/{company_id}/cash-accounts/{cash_account_id}", {
          params: { path: { company_id: companyId, cash_account_id: account!.id } },
          body: { is_active },
        }),
      ),
    onSuccess: async () => {
      await invalidate();
      onClose();
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const balance = parseMoney(String(data.get("opening_balance") ?? ""), { allowNegative: true });
    if (balance === null) {
      setErrors({ opening_balance: "Informe o saldo, como 2.350,00 (ou -500,00 se estiver no cheque especial)." });
      return;
    }
    setErrors({});
    save.mutate({
      name: String(data.get("name")).trim(),
      kind: String(data.get("kind")) as Kind,
      opening_balance: balance,
      opening_balance_on: editing || start === "past" ? String(data.get("opening_balance_on")) : today,
    });
  }

  const showDate = editing || start === "past";
  const error = save.error ?? toggle.error;

  return (
    <form onSubmit={submit} style={{ display: "grid", gap: "var(--s4)" }}>
      {error && !Object.keys(errors).length && <Notice tone="critical">{error.message}</Notice>}
      <TextField
        label="Nome"
        name="name"
        required
        maxLength={100}
        defaultValue={account?.name}
        placeholder="Ex.: Banco do bairro, Caixa da loja"
        error={errors.name}
      />
      <SelectField label="Tipo" name="kind" required defaultValue={account?.kind ?? ""} error={errors.kind}>
        <option value="">Escolha o tipo</option>
        {(Object.keys(KIND_LABEL) as Kind[]).map((kind) => (
          <option key={kind} value={kind}>
            {KIND_LABEL[kind]}
          </option>
        ))}
      </SelectField>
      {!editing && (
        <div style={{ display: "grid", gap: "var(--s2)" }}>
          <span style={{ fontSize: "var(--text-sm)", fontWeight: 550 }} aria-hidden="true">
            A partir de quando você vai lançar?
          </span>
          <Segmented
            label="A partir de quando"
            value={start}
            onChange={setStart}
            options={[
              { value: "today", label: "Começar hoje" },
              { value: "past", label: "Lançar o passado" },
            ]}
          />
          <p className={s.muted} style={{ fontSize: "var(--text-xs)" }}>
            {start === "today"
              ? "Use o saldo de hoje. Os lançamentos começam a partir de hoje; indicadores e projeção ficam completos com 30 dias de uso."
              : "Use o saldo do extrato no dia escolhido e lance tudo o que aconteceu desde então. Com 30 dias lançados, o painel fica completo já no primeiro dia."}
          </p>
        </div>
      )}
      <div className={s.row}>
        {showDate && (
          <TextField
            label="Saldo em"
            name="opening_balance_on"
            type="date"
            required
            max={today}
            defaultValue={account?.opening_balance_on ?? startOfPreviousMonth(today)}
            error={errors.opening_balance_on}
          />
        )}
        <TextField
          label={showDate ? "Saldo nesse dia" : "Saldo de hoje"}
          name="opening_balance"
          inputMode="decimal"
          required
          placeholder="0,00"
          defaultValue={account ? brl(account.opening_balance).replace("R$ ", "") : undefined}
          error={errors.opening_balance}
        />
      </div>
      <div className={s.formFooter}>
        {editing && (
          <Button
            variant="ghost"
            busy={toggle.isPending}
            onClick={() => toggle.mutate(!account.is_active)}
            style={{ marginRight: "auto" }}
          >
            {account.is_active ? "Desativar conta" : "Reativar conta"}
          </Button>
        )}
        <Button variant="ghost" onClick={onClose}>
          Cancelar
        </Button>
        <Button type="submit" variant="primary" busy={save.isPending}>
          {editing ? "Salvar" : "Cadastrar conta"}
        </Button>
      </div>
    </form>
  );
}

export function AccountsPage() {
  const { companyId, canAdmin } = useCompany();
  const [dialog, setDialog] = useState<{ account: Account | null } | null>(null);
  const list = useQuery({
    queryKey: ["accounts-all", companyId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/companies/{company_id}/cash-accounts", {
          params: { path: { company_id: companyId }, query: { include_inactive: true } },
        }),
      ),
  });
  const accounts = list.data ?? [];
  const total = accounts.filter((a) => a.is_active).reduce((sum, a) => sum + Number(a.balance), 0);

  return (
    <>
      <PageHeader
        title="Contas e saldos"
        subtitle="Onde o dinheiro da empresa está. O saldo do painel é a soma das contas ativas."
        actions={
          canAdmin && (
            <Button variant="primary" onClick={() => setDialog({ account: null })}>
              <IconPlus /> Nova conta
            </Button>
          )
        }
      />
      <Card className="rise" style={{ padding: "var(--s2) var(--s3)" }}>
        {list.isPending && <Skeleton height={160} />}
        {list.isError && <Notice tone="critical">{list.error.message}</Notice>}
        {list.data?.length === 0 && (
          <EmptyState title="Nenhuma conta cadastrada">
            Cadastre cada lugar onde o dinheiro da empresa fica: conta no banco, dinheiro no caixa, maquininha ou
            carteira digital. É a partir do saldo delas que o TIajuda calcula tudo.
            {canAdmin && (
              <div style={{ marginTop: "var(--s4)" }}>
                <Button variant="primary" onClick={() => setDialog({ account: null })}>
                  <IconPlus /> Cadastrar a primeira conta
                </Button>
              </div>
            )}
          </EmptyState>
        )}
        {accounts.length > 0 && (
          <div className={tableClass.wrap}>
            <table className={tableClass.table}>
              <thead>
                <tr>
                  <th>Conta</th>
                  <th className={s.wideOnly}>Saldo inicial</th>
                  <th className={tableClass.num}>Saldo hoje</th>
                  {canAdmin && (
                    <th>
                      <span className="visually-hidden">Ações</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {accounts.map((a) => (
                  <tr key={a.id} style={a.is_active ? undefined : { opacity: 0.6 }}>
                    <td>
                      {a.name} {!a.is_active && <Badge tone="neutral">Desativada</Badge>}
                      <span className={s.narrowOnly}>{KIND_LABEL[a.kind]}</span>
                      <span className={`${s.muted} ${s.wideOnly}`} style={{ display: "block", fontSize: "var(--text-xs)" }}>
                        {KIND_LABEL[a.kind]}
                      </span>
                    </td>
                    <td className={`${s.muted} ${s.wideOnly}`}>
                      {brl(a.opening_balance)} em {date(a.opening_balance_on)}
                    </td>
                    <td className={tableClass.num} data-kind={isNegative(a.balance) ? "negative" : undefined}>
                      {brl(a.balance)}
                    </td>
                    {canAdmin && (
                      <td className={s.actionsCell}>
                        <Button size="small" variant="ghost" onClick={() => setDialog({ account: a })} aria-label={`Editar ${a.name}`}>
                          Editar
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
              <tfoot>
                <tr>
                  <td className={s.muted}>Total nas contas ativas</td>
                  <td className={s.wideOnly} />
                  <td className={tableClass.num}>
                    <strong>{brl(total.toFixed(2))}</strong>
                  </td>
                  {canAdmin && <td />}
                </tr>
              </tfoot>
            </table>
          </div>
        )}
      </Card>
      <Dialog open={dialog !== null} title={dialog?.account ? "Editar conta" : "Nova conta"} onClose={() => setDialog(null)}>
        {dialog && <AccountForm key={dialog.account?.id ?? "new"} account={dialog.account} onClose={() => setDialog(null)} />}
      </Dialog>
    </>
  );
}
