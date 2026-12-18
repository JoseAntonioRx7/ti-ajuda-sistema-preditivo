"""Diagnóstico e sugestões pela API. Datas relativas a hoje (fuso da empresa); dados fictícios.

Cenário (Caixa com R$ 1.000 desde 01/01/2026):
- aluguel de R$ 900 pago há 10 dias -> saldo de hoje R$ 100; dia a dia: -10 por dia;
- conta a pagar de R$ 500 ("Fornecedor de farinha") vencendo em 5 dias.

Projeção de 90 dias: dia 5 = 100 - 5 x 10 - 500 = -450 (primeiro negativo);
dia 90 = 100 - 90 x 10 - 500 = -1.300 (pior saldo). Falta: R$ 1.300 até o dia 5.
"""

from typing import Any

from sqlalchemy import select

from app.modules.audit.models import AuditLog
from app.modules.companies.models import MembershipRole
from tests.financial_api import FinancialScenario, build_scenario, random_id
from tests.test_projection_api import _day, _tx


def _going_negative(fin: FinancialScenario) -> dict[str, Any]:
    _tx(fin, "expense", "900.00", -10, fin.expense_category_id)
    payable: dict[str, Any] = fin.title(
        "payables", "500.00", _day(5), description="Fornecedor de farinha"
    )
    return payable


def _by_code(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {item["code"]: item for item in items}


def test_current_suggestions_match_hand_calculation(fin: FinancialScenario) -> None:
    _going_negative(fin)
    body = fin.ok("GET", "/diagnoses/current")
    suggestions = _by_code(body["suggestions"])

    shortfall = suggestions["cover_cash_shortfall"]
    assert body["suggestions"][0] == shortfall  # alta prioridade primeiro
    assert shortfall["priority"] == "high"
    assert shortfall["alert_code"] == "projected_negative_balance"
    assert shortfall["figures"]["shortfall"] == "1300.00"
    assert shortfall["figures"]["deadline"] == _day(5)
    assert shortfall["figures"]["renegotiable_payables"] == "500.00"
    assert any("Fornecedor de farinha: R$ 500,00" in a for a in shortfall["actions"])
    # Sem vendas no período, a sugestão não manda "vender mais".
    loss = suggestions["reach_break_even"]
    assert "Não houve entradas operacionais" in loss["actions"][0]
    assert body["assumptions"]


def test_diagnosis_is_recorded_with_its_evidence(fin: FinancialScenario) -> None:
    payable = _going_negative(fin)
    created = fin.ok("POST", "/diagnoses", expected=201)

    recommendations = created["recommendations"]
    assert [r["position"] for r in recommendations] == list(range(len(recommendations)))
    assert all(r["status"] == "open" for r in recommendations)
    snapshot = created["snapshot"]
    assert snapshot["projection"]["lowest_balance"] == "-1300.00"
    assert snapshot["projection"]["first_negative_on"] == _day(5)
    assert snapshot["indicators"]["cash_balance"]["value"] == "100.00"
    assert "projected_negative_balance" in {a["code"] for a in snapshot["alerts"]}

    # Os dados mudam depois (a conta é paga); o diagnóstico gravado não muda.
    fin.ok(
        "POST",
        f"/payables/{payable['id']}/settle",
        {"cash_account_id": fin.account_id, "occurred_on": _day(0)},
    )
    assert fin.ok("GET", "/diagnoses/current")["suggestions"] != created["recommendations"]
    assert fin.ok("GET", f"/diagnoses/{created['id']}") == created

    listed = fin.ok("GET", "/diagnoses")
    assert [d["id"] for d in listed] == [created["id"]]
    assert listed[0]["recommendations"] == len(recommendations)
    assert listed[0]["high_priority"] == 1
    assert listed[0]["open"] == len(recommendations)


def test_decision_on_a_recommendation_is_recorded_and_audited(fin: FinancialScenario) -> None:
    _going_negative(fin)
    created = fin.ok("POST", "/diagnoses", expected=201)
    target = created["recommendations"][0]
    path = f"/diagnoses/{created['id']}/recommendations/{target['id']}"

    updated = fin.ok("PATCH", path, {"status": "dismissed", "note": "Já negociei o prazo."})
    assert updated["status"] == "dismissed"
    assert updated["status_note"] == "Já negociei o prazo."
    assert updated["status_changed_at"] is not None
    assert fin.ok("GET", "/diagnoses")[0]["open"] == len(created["recommendations"]) - 1

    # Repetir a mesma decisão não gera novo registro de auditoria.
    fin.ok("PATCH", path, {"status": "dismissed", "note": "Já negociei o prazo."})
    logs = fin.db.scalars(select(AuditLog).where(AuditLog.entity_type == "recommendation")).all()
    assert len(logs) == 1
    assert logs[0].changes == {
        "status": {"de": "open", "para": "dismissed"},
        "status_note": {"de": None, "para": "Já negociei o prazo."},
    }

    assert fin.call("PATCH", path, {"status": "maybe"}).status_code == 422
    assert fin.call("PATCH", path, {"status": "done", "note": "x" * 501}).status_code == 422


def test_viewer_reads_but_does_not_decide(fin: FinancialScenario) -> None:
    _going_negative(fin)
    created = fin.ok("POST", "/diagnoses", expected=201)
    viewer = fin.member(MembershipRole.VIEWER)
    path = f"/diagnoses/{created['id']}/recommendations/{created['recommendations'][0]['id']}"

    assert fin.call("GET", "/diagnoses/current", as_user=viewer).status_code == 200
    assert fin.call("GET", f"/diagnoses/{created['id']}", as_user=viewer).status_code == 200
    assert fin.call("POST", "/diagnoses", as_user=viewer).status_code == 403
    assert fin.call("PATCH", path, {"status": "done"}, as_user=viewer).status_code == 403


def test_diagnoses_are_isolated_between_companies(fin: FinancialScenario) -> None:
    _going_negative(fin)
    created = fin.ok("POST", "/diagnoses", expected=201)
    recommendation = created["recommendations"][0]["id"]

    other = build_scenario(fin.client, fin.db, "Outra Empresa Fictícia")
    # O dono da outra empresa não vê nem altera o diagnóstico desta.
    assert other.call("GET", f"/diagnoses/{created['id']}").status_code == 404
    assert other.ok("GET", "/diagnoses") == []
    path = f"/diagnoses/{created['id']}/recommendations/{recommendation}"
    assert other.call("PATCH", path, {"status": "done"}).status_code == 404
    # Nem pelo endereço da própria empresa com o id da outra.
    assert fin.call("GET", f"/diagnoses/{random_id()}").status_code == 404


def test_company_without_alerts_gets_no_suggestions(fin: FinancialScenario) -> None:
    _tx(fin, "income", "3000.00", -20, fin.income_category_id)
    _tx(fin, "expense", "900.00", -10, fin.expense_category_id)
    body = fin.ok("GET", "/diagnoses/current")
    assert body["suggestions"] == []
    created = fin.ok("POST", "/diagnoses", expected=201)
    assert created["recommendations"] == []
