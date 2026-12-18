import { describe, expect, it } from "vitest";

import type { Schemas } from "../api/client";
import { matchRecommendation } from "./queries";

const suggestion = {
  code: "build_cash_reserve",
  alert_code: "reserve_below_target",
  priority: "medium",
  title: "Recompor a reserva de caixa",
  message: "…",
  actions: [],
  figures: { gap: "22651.05", per_month: "7550.35" },
} as unknown as Schemas["SuggestionRead"];

function diagnosis(figures: Record<string, string>, code = suggestion.code): Schemas["DiagnosisRead"] {
  return {
    recommendations: [{ id: "r1", code, alert_code: suggestion.alert_code, figures, status: "open" }],
  } as unknown as Schemas["DiagnosisRead"];
}

describe("matchRecommendation", () => {
  it("acha a sugestão gravada mesmo com as chaves em outra ordem (JSONB reordena)", () => {
    const found = matchRecommendation(suggestion, diagnosis({ per_month: "7550.35", gap: "22651.05" }));
    expect(found?.id).toBe("r1");
  });

  it("números diferentes = outra sugestão: a decisão não pode ir para a gravada", () => {
    expect(matchRecommendation(suggestion, diagnosis({ gap: "22000.00", per_month: "7550.35" }))).toBeUndefined();
  });

  it("um número a mais ou a menos também não casa", () => {
    expect(matchRecommendation(suggestion, diagnosis({ gap: "22651.05" }))).toBeUndefined();
    expect(
      matchRecommendation(suggestion, diagnosis({ gap: "22651.05", per_month: "7550.35", extra: "1" })),
    ).toBeUndefined();
  });

  it("outro código de sugestão não casa", () => {
    expect(matchRecommendation(suggestion, diagnosis(suggestion.figures, "limit_withdrawals"))).toBeUndefined();
  });

  it("sem diagnóstico de hoje, não há o que casar", () => {
    expect(matchRecommendation(suggestion, null)).toBeUndefined();
    expect(matchRecommendation(suggestion, undefined)).toBeUndefined();
  });
});
