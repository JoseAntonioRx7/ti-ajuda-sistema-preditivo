/**
 * Formatação e leitura de valores em português do Brasil.
 *
 * A API envia dinheiro como TEXTO ("1234.56") para não perder centavos em ponto
 * flutuante. A tela converte para número só para exibir; o que volta para a API é
 * sempre texto com ponto decimal (`parseMoney`).
 */

export type Decimalish = string | number | null | undefined;

const brlFormat = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
const brlCompactFormat = new Intl.NumberFormat("pt-BR", {
  style: "currency",
  currency: "BRL",
  notation: "compact",
  maximumFractionDigits: 1,
});
const pctFormat = new Intl.NumberFormat("pt-BR", {
  style: "percent",
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const decimalFormat = new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 1 });

function toNumber(value: Decimalish): number | null {
  if (value === null || value === undefined || value === "") return null;
  const n = typeof value === "number" ? value : Number(value);
  return Number.isFinite(n) ? n : null;
}

/** Troca o espaço especial que o Intl usa por um espaço comum (testes e cópia). */
function plain(text: string): string {
  return text.replace(/\u00a0|\u202f/g, " ");
}

export function brl(value: Decimalish, empty = "—"): string {
  const n = toNumber(value);
  return n === null ? empty : plain(brlFormat.format(n));
}

/** Para eixos de gráfico: R$ 850, R$ 9,5 mil, R$ 12,5 mil — "mil" a partir de mil, sempre. */
export function brlCompact(value: Decimalish): string {
  const n = toNumber(value);
  if (n === null) return "—";
  return Math.abs(n) < 1_000
    ? plain(brlFormat.format(Math.round(n))).replace(",00", "")
    : plain(brlCompactFormat.format(n));
}

/** plural(1, "conta", "contas") -> "1 conta"; plural(3, ...) -> "3 contas". */
export function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

/** Razão em fração ("0.1250") -> "12,5%". */
export function pct(ratio: Decimalish, empty = "—"): string {
  const n = toNumber(ratio);
  return n === null ? empty : plain(pctFormat.format(n));
}

export function decimal(value: Decimalish, empty = "—"): string {
  const n = toNumber(value);
  return n === null ? empty : decimalFormat.format(n);
}

export function isNegative(value: Decimalish): boolean {
  const n = toNumber(value);
  return n !== null && n < 0;
}

/** "2026-12-18" -> "18/12/2026". Datas da API são dias, sem fuso: não passam por Date. */
export function date(iso: string | null | undefined, empty = "—"): string {
  if (!iso) return empty;
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}/${y}`;
}

/** "2026-12-18" -> "18/12". */
export function shortDate(iso: string): string {
  const [, m, d] = iso.slice(0, 10).split("-");
  return `${d}/${m}`;
}

const MONTHS = [
  "janeiro", "fevereiro", "março", "abril", "maio", "junho",
  "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
];

/** "2026-12-18" -> "18 de dezembro de 2026". */
export function longDate(iso: string): string {
  const [y, m, d] = iso.slice(0, 10).split("-");
  return `${Number(d)} de ${MONTHS[Number(m) - 1]} de ${y}`;
}

/** Hoje no fuso da empresa, em ISO (o "hoje" da API também é o da empresa). */
export function todayIn(timeZone: string, now: Date = new Date()): string {
  // en-CA formata como AAAA-MM-DD.
  return new Intl.DateTimeFormat("en-CA", { timeZone }).format(now);
}

export function addDays(iso: string, days: number): string {
  const [y, m, d] = iso.split("-").map(Number) as [number, number, number];
  const value = new Date(Date.UTC(y, m - 1, d + days));
  return value.toISOString().slice(0, 10);
}

/**
 * Lê um valor digitado ("1.234,56", "1234,5", "R$ 80") e devolve o texto que a API
 * espera ("1234.56"), ou null se não for um valor válido com até 2 casas.
 */
export function parseMoney(input: string, options: { allowNegative?: boolean } = {}): string | null {
  let text = input.replace(/R\$|\s/g, "");
  // Saldo inicial pode ser negativo (cheque especial); valores de lançamento, não.
  const negative = options.allowNegative === true && /^[-−]/.test(text);
  if (negative) text = text.slice(1);
  if (!text) return null;
  if (text.includes(",")) {
    text = text.replace(/\./g, "").replace(",", ".");
  } else if (/^\d{1,3}(\.\d{3})+$/.test(text)) {
    text = text.replace(/\./g, ""); // "1.234" digitado como milhar
  }
  if (!/^\d+(\.\d{1,2})?$/.test(text)) return null;
  const [int = "0", frac = ""] = text.split(".");
  const value = `${BigInt(int).toString()}.${frac.padEnd(2, "0")}`;
  return negative && value !== "0.00" ? `-${value}` : value;
}
