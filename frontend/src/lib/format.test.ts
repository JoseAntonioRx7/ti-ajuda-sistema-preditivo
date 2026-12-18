import { describe, expect, it } from "vitest";

import { addDays, brl, brlCompact, date, longDate, parseMoney, pct, todayIn } from "./format";

describe("formatação", () => {
  it("formata reais com centavos e sinal", () => {
    expect(brl("1234.5")).toBe("R$ 1.234,50");
    expect(brl("-400.00")).toBe("-R$ 400,00");
    expect(brl(null)).toBe("—");
  });

  it("compacta eixos sem perder a leitura", () => {
    expect(brlCompact("850")).toBe("R$ 850");
    expect(brlCompact("12500")).toBe("R$ 12,5 mil");
    expect(brlCompact("9500")).toBe("R$ 9,5 mil");
  });

  it("razões viram porcentagem com uma casa", () => {
    expect(pct("0.325")).toBe("32,5%");
    expect(pct("0.07")).toBe("7,0%");
  });

  it("datas da API não passam por fuso horário", () => {
    expect(date("2026-01-01")).toBe("01/01/2026");
    expect(longDate("2026-12-18")).toBe("18 de dezembro de 2026");
    expect(addDays("2026-12-30", 3)).toBe("2027-01-02");
  });

  it("hoje é o da empresa, não o do navegador", () => {
    // 02:30 UTC de 19/12 ainda é 18/12 em São Paulo (UTC-3).
    expect(todayIn("America/Sao_Paulo", new Date("2026-12-19T02:30:00Z"))).toBe("2026-12-18");
  });
});

describe("parseMoney", () => {
  it.each([
    ["1.234,56", "1234.56"],
    ["1234,5", "1234.50"],
    ["R$ 80", "80.00"],
    ["80.5", "80.50"],
    ["1.234", "1234.00"],
    ["0,99", "0.99"],
  ])("%s -> %s", (input, expected) => {
    expect(parseMoney(input)).toBe(expected);
  });

  it.each(["", "abc", "1,234,5", "12,345", "-10", "1.2.3"])("recusa %s", (input) => {
    expect(parseMoney(input)).toBeNull();
  });

  it.each([
    ["-1.500,00", "-1500.00"],
    ["−80", "-80.00"],
    ["R$ -12,5", "-12.50"],
    ["-0", "0.00"],
    ["250", "250.00"],
  ])("com negativos permitidos: %s -> %s", (input, expected) => {
    expect(parseMoney(input, { allowNegative: true })).toBe(expected);
  });

  it.each(["-", "--10", "-abc"])("com negativos permitidos, recusa %s", (input) => {
    expect(parseMoney(input, { allowNegative: true })).toBeNull();
  });
});
