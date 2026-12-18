import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { api, ApiError, unwrap, type Schemas } from "../api/client";
import { useCompany } from "../companies/CompanyContext";
import { useAccounts, useCategories, useInvalidateCompany } from "../finance/queries";
import { brl, date, parseMoney } from "../lib/format";
import { Badge, Button, Card, DateCell, Dialog, EmptyState, Notice, Segmented, SelectField, Skeleton, TextField, tableClass } from "../ui";
import { IconPlus } from "../ui/icons";
import { PageHeader } from "../ui/PageHeader";
import s from "../ui/lists.module.css";

type Kind = "payables" | "receivables";
type Title = Schemas["TitleRead"];
type Filter = "open" | "overdue" | "settled";

const TEXT = {
  payables: {
    title: "Contas a pagar",
    subtitle: "O que a empresa vai pagar. Entram na projeção na data de vencimento.",
    new: "Nova conta a pagar",
    settle: "Registrar pagamento",
    settled: "Paga",
    counterparty: "Fornecedor",
    categoryKind: "expense",
  },
  receivables: {
    title: "Contas a receber",
    subtitle: "O que os clientes vão pagar. Entram na projeção com o atraso médio deles.",
    new: "Nova conta a receber",
    settle: "Registrar recebimento",
    settled: "Recebida",
    counterparty: "Cliente",
    categoryKind: "income",
  },
} as const;

function status(title: Title, kind: Kind) {
  if (title.status === "settled") return <Badge tone="good">{TEXT[kind].settled}</Badge>;
  if (title.status === "cancelled") return <Badge tone="neutral">Cancelada</Badge>;
  if (title.is_overdue) return <Badge tone="critical">Vencida</Badge>;
  if (title.status === "partially_settled") return <Badge tone="info">Parcial</Badge>;
  return <Badge tone="neutral" icon={false}>Em aberto</Badge>;
}

function NewTitle({ kind, open, onClose }: { kind: Kind; open: boolean; onClose: () => void }) {
  const { companyId, today } = useCompany();
  const categories = useCategories();
  const invalidate = useInvalidateCompany();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const create = useMutation({
    mutationFn: (body: Schemas["TitleCreate"]) =>
      unwrap(api.POST(`/api/v1/companies/{company_id}/${kind}`, { params: { path: { company_id: companyId } }, body })),
    onSuccess: async () => {
      await invalidate();
      onClose();
    },
    onError: (error) => setErrors(error instanceof ApiError ? error.fields : {}),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const amount = parseMoney(String(data.get("amount") ?? ""));
    if (!amount || amount === "0.00") {
      setErrors({ amount: "Informe um valor maior que zero, como 1.250,00." });
      return;
    }
    setErrors({});
    const counterparty = String(data.get("counterparty")).trim();
    const category = String(data.get("category_id"));
    create.mutate({
      description: String(data.get("description")).trim(),
      amount,
      due_on: String(data.get("due_on")),
      counterparty: counterparty || null,
      category_id: category || null,
    });
  }

  const text = TEXT[kind];
  return (
    <Dialog open={open} title={text.new} onClose={onClose}>
      <form onSubmit={submit} style={{ display: "grid", gap: "var(--s4)" }}>
        {create.isError && !Object.keys(errors).length && <Notice tone="critical">{create.error.message}</Notice>}
        <TextField label="Descrição" name="description" required maxLength={255} error={errors.description} autoFocus />
        <div className={s.row}>
          <TextField label="Valor" name="amount" inputMode="decimal" placeholder="0,00" required error={errors.amount} />
          <TextField label="Vencimento" name="due_on" type="date" defaultValue={today} required error={errors.due_on} />
        </div>
        <TextField label={`${text.counterparty} (opcional)`} name="counterparty" maxLength={150} error={errors.counterparty} />
        <SelectField
          label="Categoria (opcional)"
          name="category_id"
          error={errors.category_id}
          hint="Com categoria, o pagamento entra nos indicadores do jeito certo (operação, dívida…)."
        >
          <option value="">Sem categoria</option>
          {(categories.data ?? [])
            .filter((c) => c.kind === text.categoryKind && c.is_active)
            .map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
        </SelectField>
        <div className={s.formFooter}>
          <Button variant="ghost" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" variant="primary" busy={create.isPending}>
            Salvar
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function Settle({ kind, title, onClose }: { kind: Kind; title: Title | null; onClose: () => void }) {
  const { companyId, today } = useCompany();
  const accounts = useAccounts();
  const invalidate = useInvalidateCompany();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const settle = useMutation({
    mutationFn: (input: { id: string; body: Schemas["SettlementCreate"] }) =>
      unwrap(
        api.POST(`/api/v1/companies/{company_id}/${kind}/{title_id}/settle`, {
          params: { path: { company_id: companyId, title_id: input.id } },
          body: input.body,
        }),
      ),
    onSuccess: async () => {
      await invalidate();
      onClose();
    },
    onError: (error) => setErrors(error instanceof ApiError ? error.fields : {}),
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!title) return;
    const data = new FormData(event.currentTarget);
    const amount = parseMoney(String(data.get("amount") ?? ""));
    if (!amount || amount === "0.00") {
      setErrors({ amount: "Informe o valor pago." });
      return;
    }
    setErrors({});
    settle.mutate({
      id: title.id,
      body: {
        amount,
        cash_account_id: String(data.get("cash_account_id")),
        occurred_on: String(data.get("occurred_on")),
      },
    });
  }

  return (
    <Dialog open={title !== null} title={TEXT[kind].settle} onClose={onClose}>
      {title && (
        <form onSubmit={submit} style={{ display: "grid", gap: "var(--s4)" }}>
          <p style={{ color: "var(--ink-2)" }}>
            {title.description} · vence {date(title.due_on)} · em aberto {brl(title.outstanding_amount)}
          </p>
          {settle.isError && !Object.keys(errors).length && <Notice tone="critical">{settle.error.message}</Notice>}
          <div className={s.row}>
            <TextField
              label="Valor"
              name="amount"
              inputMode="decimal"
              defaultValue={brl(title.outstanding_amount).replace("R$ ", "")}
              required
              error={errors.amount}
              hint="Pode ser parcial."
            />
            <TextField label="Data" name="occurred_on" type="date" defaultValue={today} max={today} required error={errors.occurred_on} />
          </div>
          <SelectField label="Conta" name="cash_account_id" required error={errors.cash_account_id}>
            {(accounts.data ?? [])
              .filter((a) => a.is_active)
              .map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
          </SelectField>
          <div className={s.formFooter}>
            <Button variant="ghost" onClick={onClose}>
              Cancelar
            </Button>
            <Button type="submit" variant="primary" busy={settle.isPending}>
              Confirmar
            </Button>
          </div>
        </form>
      )}
    </Dialog>
  );
}

export function TitlesPage({ kind }: { kind: Kind }) {
  const { companyId, canWrite } = useCompany();
  const [filter, setFilter] = useState<Filter>("open");
  const [creating, setCreating] = useState(false);
  const [settling, setSettling] = useState<Title | null>(null);
  const text = TEXT[kind];

  const list = useQuery({
    queryKey: [kind, companyId, filter],
    queryFn: async () => {
      // "Em aberto" inclui as parcialmente liquidadas.
      const statuses = filter === "open" ? (["open", "partially_settled"] as const) : ([filter] as const);
      const pages = await Promise.all(
        statuses.map((status) =>
          unwrap(
            api.GET(`/api/v1/companies/{company_id}/${kind}`, {
              params: { path: { company_id: companyId }, query: { status, limit: 200 } },
            }),
          ),
        ),
      );
      return pages
        .flatMap((page) => page.items)
        .sort((a, b) => (filter === "settled" ? b.due_on.localeCompare(a.due_on) : a.due_on.localeCompare(b.due_on)));
    },
    placeholderData: (previous) => previous,
  });

  const total = (list.data ?? []).reduce((sum, t) => sum + Number(t.outstanding_amount), 0);

  return (
    <>
      <PageHeader
        title={text.title}
        subtitle={text.subtitle}
        actions={
          canWrite && (
            <Button variant="primary" onClick={() => setCreating(true)}>
              <IconPlus /> {text.new}
            </Button>
          )
        }
      />
      <div className={s.filters}>
        <Segmented
          label="Situação"
          value={filter}
          onChange={setFilter}
          options={[
            { value: "open", label: "Em aberto" },
            { value: "overdue", label: "Vencidas" },
            { value: "settled", label: kind === "payables" ? "Pagas" : "Recebidas" },
          ]}
        />
      </div>
      <Card className="rise" style={{ padding: "var(--s2) var(--s3)" }}>
        {list.isPending && <Skeleton height={200} />}
        {list.isError && <Notice tone="critical">{list.error.message}</Notice>}
        {list.data?.length === 0 && <EmptyState title="Nada por aqui" />}
        {list.data && list.data.length > 0 && (
          <div className={tableClass.wrap}>
            <table className={tableClass.table}>
              <thead>
                <tr>
                  <th>Vencimento</th>
                  <th>Descrição</th>
                  <th className={s.wideOnly}>Situação</th>
                  <th className={`${tableClass.num} ${s.wideOnly}`}>Valor</th>
                  <th className={tableClass.num}>Em aberto</th>
                  {canWrite && filter !== "settled" && <th aria-label="Ações" />}
                </tr>
              </thead>
              <tbody>
                {list.data.map((t) => (
                  <tr key={t.id}>
                    <DateCell iso={t.due_on} />
                    <td>
                      {t.description}
                      {t.counterparty && <span className={s.muted}> · {t.counterparty}</span>}
                      <span className={s.narrowOnly}>{status(t, kind)}</span>
                    </td>
                    <td className={s.wideOnly}>{status(t, kind)}</td>
                    <td className={`${tableClass.num} ${s.wideOnly}`}>{brl(t.amount)}</td>
                    <td className={tableClass.num}>{brl(t.outstanding_amount)}</td>
                    {canWrite && filter !== "settled" && (
                      <td className={s.actionsCell}>
                        <Button size="small" onClick={() => setSettling(t)}>
                          {kind === "payables" ? "Pagar" : "Receber"}
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
              {filter !== "settled" && (
                <tfoot>
                  <tr>
                    <td colSpan={4} className={`${s.muted} ${s.wideOnly}`}>
                      Total em aberto
                    </td>
                    <td colSpan={2} className={`${s.muted} ${s.narrowCell}`}>
                      Total em aberto
                    </td>
                    <td className={tableClass.num}>
                      <strong>{brl(total)}</strong>
                    </td>
                    {canWrite && <td />}
                  </tr>
                </tfoot>
              )}
            </table>
          </div>
        )}
      </Card>
      <NewTitle kind={kind} open={creating} onClose={() => setCreating(false)} />
      <Settle kind={kind} title={settling} onClose={() => setSettling(null)} />
    </>
  );
}
