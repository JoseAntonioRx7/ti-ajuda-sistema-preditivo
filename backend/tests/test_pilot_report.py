"""Relatório do piloto (`python -m app.cli pilot-report`)."""

import csv
import io
import uuid
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import cli, pilot
from app.demo import seed_demo
from app.modules.advisor import service as advisor
from app.modules.advisor.models import Recommendation, RecommendationStatus
from app.modules.advisor.schemas import RecommendationUpdate
from app.modules.authentication.models import RefreshToken
from app.modules.companies.models import MembershipRole
from tests.factories import add_member, make_company, make_user

NOW = datetime.now(UTC)


def _access(session: Session, user_id: uuid.UUID, days_ago: int) -> None:
    session.add(
        RefreshToken(
            user_id=user_id,
            family_id=uuid.uuid4(),
            token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
            expires_at=NOW + timedelta(days=14),
            created_at=NOW - timedelta(days=days_ago),
        )
    )


def _dismissed_title(session: Session) -> str:
    title = session.scalar(
        select(Recommendation.title).where(Recommendation.status == RecommendationStatus.DISMISSED)
    )
    assert title
    return title


@pytest.fixture
def piloted(db_session: Session) -> uuid.UUID:
    """Empresa de demonstração com acessos, um diagnóstico e duas decisões."""
    owner = make_user(db_session)
    ctx = seed_demo(db_session, owner)
    for days_ago in (0, 0, 3, 10, 40):  # 40 dias: fora da janela de 28
        _access(db_session, owner.id, days_ago)
    diagnosis = advisor.create(db_session, ctx)
    first, second = advisor.get(db_session, ctx, diagnosis.id).recommendations[:2]
    advisor.update_recommendation(
        db_session, ctx, diagnosis.id, first.id, RecommendationUpdate(status="accepted")
    )
    advisor.update_recommendation(
        db_session,
        ctx,
        diagnosis.id,
        second.id,
        RecommendationUpdate(status="dismissed", note="  Já renegociei com o banco.  "),
    )
    db_session.flush()
    return ctx.company_id


def test_report_counts_usage_projection_and_decisions(
    db_session: Session, piloted: uuid.UUID
) -> None:
    (report,) = pilot.collect(db_session, days=28, company_ids=[piloted])

    assert report.days_with_access == 3  # hoje (2 aberturas contam 1 dia), 3 e 10 dias atrás
    assert report.records > 300  # os 180 dias da demonstração foram registrados agora
    assert report.days_with_records == 1
    assert report.projection_backtests >= 3
    assert report.projection_mae is not None
    assert report.decisions == {
        RecommendationStatus.ACCEPTED: 1,
        RecommendationStatus.DISMISSED: 1,
    }
    assert report.dismiss_notes == [(_dismissed_title(db_session), "Já renegociei com o banco.")]


def test_shorter_window_leaves_older_access_out(db_session: Session, piloted: uuid.UUID) -> None:
    (report,) = pilot.collect(db_session, days=7, company_ids=[piloted])
    assert report.days_with_access == 2


def test_company_without_owner_is_skipped(db_session: Session) -> None:
    orphan = make_company(db_session, "Sem Dono")
    add_member(db_session, orphan, make_user(db_session), MembershipRole.VIEWER)
    assert pilot.collect(db_session, company_ids=[orphan.id]) == []


def test_text_and_csv_rendering(db_session: Session, piloted: uuid.UUID) -> None:
    reports = pilot.collect(db_session, days=28, company_ids=[piloted])
    today = NOW.date()

    text = pilot.render_text(reports, 28, today)
    assert "Padaria Pão Dourado (demonstração)" in text
    assert "3 dias com acesso" in text
    assert "2 decisões: 1 vou seguir, 0 já fiz, 1 não se aplica" in text
    title = _dismissed_title(db_session)
    assert f'Não se aplica ({title}): "Já renegociei com o banco."' in text

    rows = list(csv.DictReader(io.StringIO(pilot.render_csv(reports, today))))
    assert len(rows) == 1
    assert rows[0]["dias_com_acesso"] == "3"
    assert rows[0]["nao_se_aplica"] == "1"
    assert rows[0]["data"] == today.isoformat()


def test_cli_pilot_report(
    db_session: Session,
    piloted: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "open_session", lambda: nullcontext(db_session))
    assert cli.main(["pilot-report", "--csv", "--company", str(piloted)]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("data,empresa,")
    assert len(out.splitlines()) == 2

    assert cli.main(["pilot-report", "--days", "0"]) == 1
