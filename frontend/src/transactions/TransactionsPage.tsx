import { useMutation, useQuery } from "@tanstack/react-query";
import { useMemo, useState, type FormEvent } from "react";

import { api, ApiError, unwrap, type Schemas } from "../api/client";
import { useCompany } from "../companies/CompanyContext";
import { ACTIVITY_LABEL, useAccounts, useCategories, useInvalidateCompany } from "../finance/queries";
import { addDays, brl, date, parseMoney } from "../lib/format";
import { Button, Card, DateCell, Dialog, EmptyState, Notice, Segmented, SelectField, Skeleton, TextField, tableClass } from "../ui";
import { IconPlus } from "../ui/icons";
import { PageHeader } from "../ui/PageHeader";
import s from "../ui/lists.module.css";

type Kind = "income" | "expense";
type Transaction = Schemas["TransactionRead"];
const PAGE = 50;

/** O que excluir significa depende da origem do lançamento (regra do backend). */
function deleteEffect(t: Transaction): { title: string; text: string; action: string } {
  if (t.transfer_id) {
    return {
      title: "Desfazer transferência",
      text: "As duas pernas da transferência são removidas e o dinheiro volta para a conta de origem.",
      action: "Desfazer transferência",
    };
  }
  if (t.payable_id || t.receivable_id) {
    return {
      title: "Estornar pagamento",
      text: "O pagamento é estornado e a conta agendada volta a ficar em aberto.",
      action: "Estornar",
    };
  }
  return {
    title: "Excluir lançamento",
    text: "O lançamento sai do caixa e dos indicadores. A exclusão fica registrada na auditoria.",
    action: "Excluir",
  };
}

function DeleteTransaction({ target, onClose }: { target: Transaction | null; onClose: () => void }) {
  const { companyId } = useCompany();
  const invalidate = useInvalidateCompany();
  const remove = useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.DELETE("/api/v1/companies/{company_id}/transactions/{transaction_id}", {
          params: { path: { company_id: companyId, transaction_id: id } },
        }),
      ),
    onSuccess: async () => {
      await invalidate();
      onClose();
    },
  });
  const effect = target ? deleteEffect(target) : null;

  return (
    <Dialog open={target !== null} title={effect?.title ?? ""} onClose={onClose}>
      {target && effect && (
        <div style={{ display: "grid", gap: "var(--s4)" }}>
          <p>
            <strong>{target.description}</strong> · {date(target.occurred_on)} ·{" "}
            <span className="tabular">{brl(target.amount)}</span>
          </p>
          <p className={s.muted}>{effect.text}</p>
          {remove.isError && <Notice tone="critical">{remove.error.message}</Notice>}
          <div className={s.formFooter}>
            <Button variant="ghost" onClick={onClose}>
              Cancelar
            </Button>
            <Button variant="danger" busy={remove.isPending} onClick={() => remove.mutate(target.id)}>
              {effect.action}
            </Button>
          </div>
        </div>
      )}
    </Dialog>
  );
}

function NewTransaction({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { companyId, today } = useCompany();
  const accounts = useAccounts();
  const categories = useCategories();
  const invalidate = useInvalidateCompany();
  const [kind, setKind] = useState<Kind>("expense");
  const [errors, setErrors] = useState<Record<string, string>>({});

  const options = (categories.data ?? []).filter((c) => c.kind === kind && c.is_active);
  const create = useMutation({
    mutationFn: (body: {
      kind: Kind;
      amount: string;
      occurred_on: string;
      cash_account_id: string;
      category_id: string;
      description: string;
    }) => unwrap(api.POST("/api/v1/companies/{company_id}/transactions", { params: { path: { company_id: companyId } }, body })),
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
    create.mutate({
      kind,
      amount,
      occurred_on: String(data.get("occurred_on")),
      cash_account_id: String(data.get("cash_account_id")),
      category_id: String(data.get("category_id")),
      description: String(data.get("description")).trim(),
    });
  }

  return (
    <Dialog open={open} title="Novo lançamento" onClose={onClose}>
      <form id="new-transaction" onSubmit={submit} style={{ display: "grid", gap: "var(--s4)" }}>
        <Segmented
          label="Tipo"
          value={kind}
          onChange={setKind}
          options={[
            { value: "expense", label: "Saída" },
            { value: "income", label: "Entrada" },
          ]}
        />
        {create.isError && !Object.keys(errors).length && <Notice tone="critical">{create.error.message}</Notice>}
        <TextField label="Valor" name="amount" inputMode="decimal" placeholder="0,00" required error={errors.amount} autoFocus />
        <TextField label="Descrição" name="description" required maxLength={255} error={errors.description} />
        <SelectField
          key={kind}
          label="Categoria"
          name="category_id"
          defaultValue=""
          required
          error={errors.category_id}
          hint="A natureza (operação, dívidas, sócios, investimento) define como o valor entra nos indicadores."
        >
          <option value="">Escolha a categoria</option>
          {options.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name} · {ACTIVITY_LABEL[c.activity]}
            </option>
          ))}
        </SelectField>
        <div className={s.row}>
          <TextField label="Data" name="occurred_on" type="date" defaultValue={today} max={today} required error={errors.occurred_on} />
          <SelectField label="Conta" name="cash_account_id" required error={errors.cash_account_id}>
            {(accounts.data ?? [])
              .filter((a) => a.is_active)
              .map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
          </SelectField>
        </div>
        <div className={s.formFooter}>
          <Button variant="ghost" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" variant="primary" busy={create.isPending}>
            Salvar lançamento
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function TransactionsPage() {
  const { companyId, today, canWrite } = useCompany();
  const [kind, setKind] = useState<Kind | "all">("all");
  const [days, setDays] = useState<30 | 90 | 365>(90);
  const [offset, setOffset] = useState(0);
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<Transaction | null>(null);
  const categories = useCategories();
  const accounts = useAccounts();

  const start = addDays(today, -(days - 1));
  const list = useQuery({
    queryKey: ["transactions", companyId, kind, start, offset],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/companies/{company_id}/transactions", {
          params: {
            path: { company_id: companyId },
            query: { start, end: today, limit: PAGE, offset, ...(kind === "all" ? {} : { kind }) },
          },
        }),
      ),
    placeholderData: (previous) => previous,
  });

  const names = useMemo(() => {
    const map = new Map<string, string>();
    categories.data?.forEach((c) => map.set(c.id, c.name));
    accounts.data?.forEach((a) => map.set(a.id, a.name));
    return map;
  }, [categories.data, accounts.data]);

  return (
    <>
      <PageHeader
        title="Lançamentos"
        subtitle="Entradas e saídas que já aconteceram."
        actions={
          canWrite && (
            <Button variant="primary" onClick={() => setCreating(true)}>
              <IconPlus /> Novo lançamento
            </Button>
          )
        }
      />
      <div className={s.filters}>
        <Segmented
          label="Tipo"
          value={kind}
          onChange={(value) => {
            setKind(value);
            setOffset(0);
          }}
          options={[
            { value: "all", label: "Todos" },
            { value: "income", label: "Entradas" },
            { value: "expense", label: "Saídas" },
          ]}
        />
        <Segmented
          label="Período"
          value={days}
          onChange={(value) => {
            setDays(value);
            setOffset(0);
          }}
          options={[
            { value: 30, label: "30 dias" },
            { value: 90, label: "90 dias" },
            { value: 365, label: "12 meses" },
          ]}
        />
      </div>
      <Card className="rise" style={{ padding: "var(--s2) var(--s3)" }}>
        {list.isPending && <Skeleton height={240} />}
        {list.isError && <Notice tone="critical">{list.error.message}</Notice>}
        {list.data?.items.length === 0 && (
          <EmptyState title="Nenhum lançamento no período">
            {canWrite ? "Registre a primeira entrada ou saída para os indicadores começarem a funcionar." : null}
          </EmptyState>
        )}
        {list.data && list.data.items.length > 0 && (
          <div className={tableClass.wrap}>
            <table className={tableClass.table}>
              <thead>
                <tr>
                  <th>Data</th>
                  <th>Descrição</th>
                  <th className={s.wideOnly}>Categoria</th>
                  <th className={s.wideOnly}>Conta</th>
                  <th className={tableClass.num}>Valor</th>
                  {canWrite && (
                    <th>
                      <span className="visually-hidden">Ações</span>
                    </th>
                  )}
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((t) => (
                  <tr key={t.id}>
                    <DateCell iso={t.occurred_on} />
                    <td>
                      {t.description}
                      {(t.payable_id || t.receivable_id) && <span className={s.muted}> · conta agendada</span>}
                      {t.transfer_id && <span className={s.muted}> · transferência</span>}
                      <span className={s.narrowOnly}>
                        {[t.category_id && names.get(t.category_id), names.get(t.cash_account_id)]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </td>
                    <td className={`${s.muted} ${s.wideOnly}`}>{t.category_id ? names.get(t.category_id) : "—"}</td>
                    <td className={`${s.muted} ${s.wideOnly}`}>{names.get(t.cash_account_id)}</td>
                    <td className={tableClass.num} data-kind={t.kind}>
                      {t.kind === "expense" ? "−" : "+"} {brl(t.amount)}
                    </td>
                    {canWrite && (
                      <td className={tableClass.num}>
                        <Button
                          variant="ghost"
                          size="small"
                          onClick={() => setDeleting(t)}
                          aria-label={`${deleteEffect(t).action}: ${t.description}, ${date(t.occurred_on)}`}
                        >
                          {t.transfer_id ? "Desfazer" : t.payable_id || t.receivable_id ? "Estornar" : "Excluir"}
                        </Button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {list.data && list.data.total > PAGE && (
          <div className={s.pager}>
            <span>
              {offset + 1}–{Math.min(offset + PAGE, list.data.total)} de {list.data.total}
            </span>
            <Button size="small" disabled={offset === 0} onClick={() => setOffset(offset - PAGE)}>
              Anteriores
            </Button>
            <Button size="small" disabled={offset + PAGE >= list.data.total} onClick={() => setOffset(offset + PAGE)}>
              Próximos
            </Button>
          </div>
        )}
      </Card>
      <NewTransaction open={creating} onClose={() => setCreating(false)} />
      <DeleteTransaction target={deleting} onClose={() => setDeleting(null)} />
    </>
  );
}
