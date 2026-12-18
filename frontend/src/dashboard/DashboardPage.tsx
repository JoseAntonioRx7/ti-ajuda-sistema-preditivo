import { lazy, Suspense, useState } from "react";

import type { Schemas } from "../api/client";
import { useCompany } from "../companies/CompanyContext";
import { brl, date, decimal, isNegative, longDate, pct, plural } from "../lib/format";
import { Badge, Card, Notice, Segmented, Skeleton } from "../ui";
import { PageHeader } from "../ui/PageHeader";
import { useAccounts } from "../finance/queries";
import { Onboarding, onboardingSteps } from "./Onboarding";
import { useCurrentAdvice, useHasTransactions, useProjection, useSummary } from "./queries";
import { Suggestions } from "./Suggestions";
import s from "./dashboard.module.css";

// O gráfico (Recharts) é a maior parte do código da interface: carrega só quando o painel
// abre, e o login fica leve no celular.
const ProjectionChart = lazy(() =>
  import("./ProjectionChart").then((module) => ({ default: module.ProjectionChart })),
)

type Indicator = Schemas["IndicatorRead"];

function indicator(list: Indicator[] | undefined, code: string): Indicator | undefined {
  return list?.find((i) => i.code === code);
}

function Stat({
  label,
  value,
  note,
  negative = false,
}: {
  label: string;
  value: string;
  note?: string | undefined;
  negative?: boolean;
}) {
  return (
    <div className={s.stat}>
      <span className={s.statLabel}>{label}</span>
      <span className={s.statValue} data-negative={negative || undefined}>
        {value}
      </span>
      {note && <span className={s.statNote}>{note}</span>}
    </div>
  );
}

function Overview() {
  const summary = useSummary();
  if (summary.isPending) {
    return (
      <Card className={s.overview}>
        <Skeleton height={64} width="50%" />
        <Skeleton height={48} />
      </Card>
    );
  }
  if (summary.isError) return <Notice tone="critical">{summary.error.message}</Notice>;

  const { position, period, analyzed_period: analyzed } = summary.data;
  const balance = indicator(position, "cash_balance");
  const days = indicator(position, "days_of_cash");
  const result = indicator(period, "operating_result");
  const margin = indicator(period, "operating_margin");
  const receivable = indicator(position, "receivables_open");
  const payable = indicator(position, "payables_open");
  const overdue = indicator(position, "receivables_overdue");

  return (
    <Card className={`${s.overview} rise`} aria-label="Resumo">
      <div className={s.hero}>
        <span className={s.statLabel}>Saldo em caixa hoje</span>
        <span className={s.heroValue} data-negative={isNegative(balance?.value) || undefined}>
          {brl(balance?.value)}
        </span>
        <span className={s.statNote}>
          {days?.value ? `Cobre cerca de ${decimal(days.value)} dias de saídas` : (days?.reason ?? "")}
        </span>
      </div>
      <div className={s.stats}>
        <Stat
          label="Resultado de caixa"
          value={brl(result?.value)}
          negative={isNegative(result?.value)}
          note={
            analyzed
              ? `${date(analyzed.start)} a ${date(analyzed.end)}${margin?.value ? ` · margem ${pct(margin.value)}` : ""}`
              : "Sem registros no período"
          }
        />
        <Stat
          label="A receber"
          value={brl(receivable?.value)}
          note={
            overdue?.value && Number(overdue.value) > 0
              ? `${brl(overdue.value)} vencidos`
              : `${plural(Number(receivable?.details.count ?? 0), "conta", "contas")} em aberto`
          }
        />
        <Stat label="A pagar" value={brl(payable?.value)} note={`${plural(Number(payable?.details.count ?? 0), "conta", "contas")} em aberto`} />
      </div>
    </Card>
  );
}

function Projection() {
  const [horizon, setHorizon] = useState<30 | 60 | 90>(90);
  const projection = useProjection(horizon);
  const data = projection.data;

  let headline = "";
  if (data && data.status !== "unavailable") {
    headline = data.first_negative_on
      ? `O saldo fica negativo em ${date(data.first_negative_on)} e chega a ${brl(data.lowest_balance)} em ${date(data.lowest_on)}.`
      : `O menor saldo previsto é ${brl(data.lowest_balance)}, em ${date(data.lowest_on)}.`;
  }

  return (
    <Card className="rise" aria-labelledby="projection-title">
      <div className={s.cardHeader}>
        <div>
          <h2 id="projection-title" className={s.cardTitle}>
            Saldo projetado
          </h2>
          <p className={s.cardSubtitle}>Contas agendadas e o ritmo do dia a dia, se nada mudar.</p>
        </div>
        <Segmented
          label="Horizonte da projeção"
          value={horizon}
          onChange={setHorizon}
          options={[
            { value: 30, label: "30 dias" },
            { value: 60, label: "60 dias" },
            { value: 90, label: "90 dias" },
          ]}
        />
      </div>

      {projection.isPending && <Skeleton height={280} />}
      {projection.isError && <Notice tone="critical">{projection.error.message}</Notice>}
      {data?.status === "unavailable" && <Notice tone="info">{data.reason}</Notice>}
      {data && data.status !== "unavailable" && (
        <>
          <p className={s.headline} data-negative={data.first_negative_on ? true : undefined}>
            {data.first_negative_on && <Badge tone="critical">Saldo negativo à frente</Badge>} {headline}
          </p>
          <Suspense fallback={<Skeleton height={280} />}>
            <ProjectionChart points={data.points} reserve={data.reserve_amount} summary={headline} />
          </Suspense>
          <p className={s.method}>
            {data.accuracy.mean_absolute_error
              ? `A faixa sombreada é o erro médio medido no seu histórico (${data.accuracy.backtests} comparações): ± ${brl(data.accuracy.mean_absolute_error)} no fim do horizonte.`
              : "Ainda não há histórico suficiente para medir a margem de erro."}{" "}
            Contas a receber vencidas não entram; contas a pagar vencidas saem amanhã.
          </p>
          {data.quality
            .filter((q) => q.severity === "warning")
            .map((q) => (
              <Notice key={q.code} tone="warning">
                {q.message}
              </Notice>
            ))}
          <details className={s.details}>
            <summary>Como esta projeção foi feita</summary>
            <ul>
              {data.assumptions.map((text) => (
                <li key={text}>{text}</li>
              ))}
              {data.quality
                .filter((q) => q.severity === "info")
                .map((q) => (
                  <li key={q.code}>{q.message}</li>
                ))}
            </ul>
          </details>
        </>
      )}
    </Card>
  );
}

function Advice() {
  const advice = useCurrentAdvice();
  return (
    <section aria-labelledby="advice-title" className={s.adviceSection}>
      <div className={s.sectionHeader}>
        <h2 id="advice-title" className={s.cardTitle}>
          O que fazer agora
        </h2>
        <p className={s.cardSubtitle}>Opções calculadas com os seus números. A decisão é sua.</p>
      </div>
      {advice.isPending && <Skeleton height={160} />}
      {advice.isError && <Notice tone="critical">{advice.error.message}</Notice>}
      {advice.data && (
        <>
          <Suggestions
            items={advice.data.suggestions}
            notEvaluated={advice.data.not_evaluated.map((item) => item.reason)}
          />
          {advice.data.quality
            .filter((q) => q.severity !== "info")
            .map((q) => (
              <Notice key={q.code} tone={q.severity === "blocking" ? "critical" : "warning"}>
                {q.message}
              </Notice>
            ))}
        </>
      )}
    </section>
  );
}

export function DashboardPage() {
  const { company, today } = useCompany();
  const accounts = useAccounts();
  const summary = useSummary();
  const advice = useCurrentAdvice();
  const hasTransactions = useHasTransactions();

  const ready = accounts.data && summary.data && advice.data && hasTransactions.data !== undefined;
  const steps = ready
    ? onboardingSteps({
        activeAccounts: accounts.data.filter((a) => a.is_active).length,
        hasTransactions: hasTransactions.data,
        quality: summary.data.quality,
        missingParameters: advice.data.missing_parameters,
      })
    : [];
  const hasAccounts = steps.length > 0 && steps[0]!.done;

  return (
    <>
      <PageHeader title={company.name} subtitle={longDate(today)} />
      <div className={s.grid}>
        {steps.some((step) => !step.done) && <Onboarding steps={steps} />}
        {/* Sem nenhuma conta não há saldo, projeção nem sugestão: só os passos. */}
        {(!ready || hasAccounts) && (
          <>
            <Overview />
            {/* Projeção sem nenhum lançamento seria uma linha reta inventada. */}
            {hasTransactions.data !== false && <Projection />}
            <Advice />
          </>
        )}
      </div>
    </>
  );
}
