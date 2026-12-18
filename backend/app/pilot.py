"""Relatório do piloto interno: as três perguntas de docs/PILOTO.md, por empresa.

1. **Uso:** as pessoas abrem o sistema e mantêm os lançamentos em dia?
2. **Projeção:** qual o erro médio medido no histórico da própria empresa?
3. **Sugestões:** são seguidas ou descartadas, e por quê?

Só lê o banco. "Dias com acesso" conta os dias em que algum membro abriu o app (cada
abertura renova a sessão e grava um registro em `refresh_tokens`). "Dias com registros"
conta os dias em que algo foi registrado (lançamento, conta a pagar ou a receber), pela
data de criação, não pela data do fato: mede o hábito de lançar, não o movimento.
"""

import csv
import io
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.advisor.models import Recommendation, RecommendationStatus
from app.modules.analytics import service as analytics
from app.modules.analytics.text import brl, plural
from app.modules.authentication.models import RefreshToken
from app.modules.companies.dependencies import CompanyContext
from app.modules.companies.models import Company, CompanyMembership, MembershipRole
from app.modules.financial.models import AccountPayable, AccountReceivable, FinancialTransaction
from app.modules.users.models import User

DEFAULT_DAYS = 28
PROJECTION_HORIZON = 30

DECISION_LABEL = {
    RecommendationStatus.ACCEPTED: "vou seguir",
    RecommendationStatus.DONE: "já fiz",
    RecommendationStatus.DISMISSED: "não se aplica",
}


@dataclass(frozen=True)
class CompanyReport:
    company_id: uuid.UUID
    name: str
    since: date
    members: int
    days_with_access: int
    days_with_records: int
    records: int
    last_record_on: date | None
    projection_status: str
    projection_mae: Decimal | None
    projection_backtests: int
    balance: Decimal
    decisions: dict[RecommendationStatus, int] = field(default_factory=dict)
    # (título da sugestão, motivo) de cada "não se aplica" com motivo escrito.
    dismiss_notes: list[tuple[str, str]] = field(default_factory=list)


def _local_days(stamps: list[datetime], tz: ZoneInfo) -> set[date]:
    return {stamp.astimezone(tz).date() for stamp in stamps}


def _owner_context(session: Session, company: Company) -> CompanyContext | None:
    row = session.execute(
        select(CompanyMembership, User)
        .join(User, User.id == CompanyMembership.user_id)
        .where(
            CompanyMembership.company_id == company.id,
            CompanyMembership.role == MembershipRole.OWNER,
        )
        .order_by(CompanyMembership.created_at)
        .limit(1)
    ).first()
    if row is None:
        return None
    membership, user = row
    return CompanyContext(company=company, membership=membership, user=user)


def _company_report(
    session: Session, company: Company, since: datetime, now: datetime
) -> CompanyReport | None:
    ctx = _owner_context(session, company)
    if ctx is None:
        return None
    tz = ZoneInfo(company.timezone)
    member_ids = list(
        session.scalars(
            select(CompanyMembership.user_id).where(CompanyMembership.company_id == company.id)
        )
    )

    accesses = list(
        session.scalars(
            select(RefreshToken.created_at).where(
                RefreshToken.user_id.in_(member_ids), RefreshToken.created_at >= since
            )
        )
    )
    created: list[datetime] = []
    for model in (FinancialTransaction, AccountPayable, AccountReceivable):
        created += session.scalars(
            select(model.created_at).where(
                model.company_id == company.id, model.created_at >= since
            )
        )
    last = session.scalar(
        select(FinancialTransaction.created_at)
        .where(FinancialTransaction.company_id == company.id)
        .order_by(FinancialTransaction.created_at.desc())
        .limit(1)
    )

    decided = session.execute(
        select(Recommendation.status, Recommendation.title, Recommendation.status_note).where(
            Recommendation.company_id == company.id,
            Recommendation.status_changed_at >= since,
            Recommendation.status != RecommendationStatus.OPEN,
        )
    ).all()

    projection = analytics.projection(session, ctx, PROJECTION_HORIZON)
    return CompanyReport(
        company_id=company.id,
        name=company.name,
        since=company.created_at.astimezone(tz).date(),
        members=len(member_ids),
        days_with_access=len(_local_days(accesses, tz)),
        days_with_records=len(_local_days(created, tz)),
        records=len(created),
        last_record_on=last.astimezone(tz).date() if last else None,
        projection_status=projection.status.value,
        projection_mae=projection.accuracy.mean_absolute_error,
        projection_backtests=projection.accuracy.backtests,
        balance=projection.starting_balance,
        decisions=dict(Counter(status for status, _, _ in decided)),
        dismiss_notes=[
            (title, note.strip())
            for status, title, note in decided
            if status is RecommendationStatus.DISMISSED and note and note.strip()
        ],
    )


def collect(
    session: Session,
    days: int = DEFAULT_DAYS,
    company_ids: list[uuid.UUID] | None = None,
    now: datetime | None = None,
) -> list[CompanyReport]:
    now = now or datetime.now(UTC)
    since = now - timedelta(days=days)
    query = select(Company).order_by(Company.name)
    if company_ids:
        query = query.where(Company.id.in_(company_ids))
    reports = [_company_report(session, c, since, now) for c in session.scalars(query)]
    return [r for r in reports if r is not None]


def _n(count: int, one: str, many: str) -> str:
    return f"{count} {plural(count, one, many)}"


def _day(value: date | None) -> str:
    return value.strftime("%d/%m/%Y") if value else "nenhum"


def render_text(reports: list[CompanyReport], days: int, today: date) -> str:
    lines = [f"Relatório do piloto: últimos {days} dias (até {_day(today)})", ""]
    if not reports:
        lines.append("Nenhuma empresa cadastrada.")
    for r in reports:
        people = _n(r.members, "pessoa", "pessoas")
        lines.append(f"{r.name}  (desde {_day(r.since)}, {people})")
        lines.append(
            f"  Uso:        {_n(r.days_with_access, 'dia', 'dias')} com acesso · "
            f"{_n(r.days_with_records, 'dia', 'dias')} com registros · "
            f"{_n(r.records, 'registro', 'registros')}"
        )
        lines.append(f"  Último lançamento registrado: {_day(r.last_record_on)}")
        if r.projection_mae is None:
            projection = (
                f"erro ainda não medido ({r.projection_backtests} de 3 comparações necessárias)"
            )
        else:
            projection = (
                f"erro médio de {brl(r.projection_mae)} em {PROJECTION_HORIZON} dias, "
                f"medido em {r.projection_backtests} comparações (saldo hoje "
                f"{brl(r.balance)})"
            )
        lines.append(f"  Projeção:   {projection}")
        total = sum(r.decisions.values())
        detail = ", ".join(
            f"{r.decisions.get(status, 0)} {label}" for status, label in DECISION_LABEL.items()
        )
        lines.append(
            f"  Sugestões:  {_n(total, 'decisão', 'decisões')}" + (f": {detail}" if total else "")
        )
        lines.extend(f'    Não se aplica ({title}): "{note}"' for title, note in r.dismiss_notes)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


CSV_COLUMNS = (
    "data",
    "empresa",
    "dias_com_acesso",
    "dias_com_registros",
    "registros",
    "ultimo_lancamento",
    "projecao_status",
    "projecao_erro_medio",
    "projecao_comparacoes",
    "saldo_hoje",
    "vou_seguir",
    "ja_fiz",
    "nao_se_aplica",
)


def render_csv(reports: list[CompanyReport], today: date) -> str:
    """Uma linha por empresa, para colar numa planilha e acompanhar semana a semana."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for r in reports:
        writer.writerow(
            (
                today.isoformat(),
                r.name,
                r.days_with_access,
                r.days_with_records,
                r.records,
                r.last_record_on.isoformat() if r.last_record_on else "",
                r.projection_status,
                r.projection_mae if r.projection_mae is not None else "",
                r.projection_backtests,
                r.balance,
                r.decisions.get(RecommendationStatus.ACCEPTED, 0),
                r.decisions.get(RecommendationStatus.DONE, 0),
                r.decisions.get(RecommendationStatus.DISMISSED, 0),
            )
        )
    return out.getvalue()
