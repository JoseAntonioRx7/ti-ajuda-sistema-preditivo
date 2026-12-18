/**
 * Saldo projetado dia a dia, com a faixa de erro medida no histórico da empresa.
 *
 * Uma série só (sem legenda): linha de 2px na cor da série 1 e a faixa como véu de 10%.
 * Zero e reserva são linhas de referência (tracejada, cor de texto secundária, com nome
 * e valor). Passar o mouse mostra o dia; a tabela dá acesso aos mesmos números sem o
 * gráfico.
 */

import { useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";

import type { Schemas } from "../api/client";
import { brl, brlCompact, date, longDate, shortDate } from "../lib/format";
import { Button, tableClass } from "../ui";
import s from "./dashboard.module.css";

type Point = Schemas["ProjectionPointRead"];
type Datum = {
  date: string;
  balance: number;
  band: [number, number] | null;
  inflows: number;
  outflows: number;
};

function toData(points: Point[]): Datum[] {
  return points.map((p) => ({
    date: p.date,
    balance: Number(p.balance),
    band: p.low !== null && p.high !== null ? [Number(p.low), Number(p.high)] : null,
    inflows: Number(p.scheduled_inflows),
    outflows: Number(p.scheduled_outflows),
  }));
}

function ChartTooltip({ active, payload }: TooltipContentProps) {
  const datum = payload?.[0]?.payload as Datum | undefined;
  if (!active || !datum) return null;
  return (
    <div className={s.tooltip}>
      <strong>{longDate(datum.date)}</strong>
      <dl>
        <dt>Saldo projetado</dt>
        <dd>{brl(datum.balance)}</dd>
        {datum.band && (
          <>
            <dt>Faixa provável</dt>
            <dd>
              {brl(datum.band[0])} a {brl(datum.band[1])}
            </dd>
          </>
        )}
        {datum.inflows > 0 && (
          <>
            <dt>A receber no dia</dt>
            <dd>{brl(datum.inflows)}</dd>
          </>
        )}
        {datum.outflows > 0 && (
          <>
            <dt>A pagar no dia</dt>
            <dd>{brl(datum.outflows)}</dd>
          </>
        )}
      </dl>
    </div>
  );
}

export function ProjectionChart({
  points,
  reserve,
  summary,
}: {
  points: Point[];
  reserve: string | null;
  summary: string;
}) {
  const [showTable, setShowTable] = useState(false);
  const data = toData(points);
  const reserveValue = reserve === null ? null : Number(reserve);
  const tickEvery = Math.max(1, Math.round(data.length / 6));

  return (
    <div>
      <div className={s.chart} role="img" aria-label={summary}>
        <ResponsiveContainer width="100%" height={280}>
          <ComposedChart data={data} margin={{ top: 12, right: 8, bottom: 0, left: 8 }}>
            <CartesianGrid vertical={false} stroke="var(--grid)" />
            <XAxis
              dataKey="date"
              tickFormatter={shortDate}
              interval={tickEvery - 1}
              tickLine={false}
              axisLine={{ stroke: "var(--axis)" }}
              tick={{ fill: "var(--ink-3)", fontSize: 12 }}
              tickMargin={8}
            />
            <YAxis
              tickFormatter={brlCompact}
              tickLine={false}
              axisLine={false}
              tick={{ fill: "var(--ink-3)", fontSize: 12 }}
              width={84}
            />
            <Area
              dataKey="band"
              stroke="none"
              fill="var(--series-1-wash)"
              isAnimationActive={false}
              activeDot={false}
            />
            <ReferenceLine y={0} stroke="var(--axis)" ifOverflow="extendDomain" />
            {reserveValue !== null && (
              <ReferenceLine
                y={reserveValue}
                stroke="var(--ink-2)"
                strokeWidth={1.5}
                strokeDasharray="6 4"
                ifOverflow="extendDomain"
                label={{
                  value: `Reserva ${brl(reserveValue)}`,
                  position: "insideTopRight",
                  fill: "var(--ink-2)",
                  fontSize: 12,
                }}
              />
            )}
            <Line
              dataKey="balance"
              stroke="var(--series-1)"
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 5, stroke: "var(--surface)", strokeWidth: 2, fill: "var(--series-1)" }}
              isAnimationActive={false}
            />
            <Tooltip
              content={ChartTooltip}
              cursor={{ stroke: "var(--ink-3)", strokeWidth: 1 }}
              isAnimationActive={false}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className={s.chartFooter}>
        <Button variant="ghost" size="small" onClick={() => setShowTable((v) => !v)} aria-expanded={showTable}>
          {showTable ? "Esconder tabela" : "Ver em tabela"}
        </Button>
      </div>
      {showTable && (
        <div className={tableClass.wrap} style={{ maxHeight: 320 }}>
          <table className={tableClass.table}>
            <caption className="visually-hidden">Saldo projetado por dia</caption>
            <thead>
              <tr>
                <th>Dia</th>
                <th className={tableClass.num}>A receber</th>
                <th className={tableClass.num}>A pagar</th>
                <th className={tableClass.num}>Saldo projetado</th>
                <th className={tableClass.num}>Faixa provável</th>
              </tr>
            </thead>
            <tbody>
              {data.map((d) => (
                <tr key={d.date}>
                  <td>{date(d.date)}</td>
                  <td className={tableClass.num}>{d.inflows ? brl(d.inflows) : "—"}</td>
                  <td className={tableClass.num}>{d.outflows ? brl(d.outflows) : "—"}</td>
                  <td className={tableClass.num}>{brl(d.balance)}</td>
                  <td className={tableClass.num}>{d.band ? `${brl(d.band[0])} a ${brl(d.band[1])}` : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
