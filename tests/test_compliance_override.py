"""Lot 16-2a — la dérogation à la porte de limites : demande et approbation.

La décision testée est celle de Daoudi sur `#716` (2026-11-29). Module pur sans
base, puis les deux scripts sur SQLite en mémoire (comme
`test_halal_status_history.py`). Les CHECK et les triggers de la piste se
vérifient sur Postgres, dans `test_audit_trail_pg.py`.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import Base, _RECREATED_WHEN_EMPTY
from app.db.models import ComplianceOverride, ComplianceOverrideApproval
from app.services import compliance_override as co
from scripts import approve_override, request_override

NOW = datetime(2026, 11, 30, 1, 0, tzinfo=timezone.utc)


def _raw(**overrides: Any) -> dict[str, Any]:
    raw = {
        "requested_by": "agent",
        "scope_ticker": " rio ",
        "max_amount_eur": 1500,
        "gate_overridden": "limits",
        "reason": "  ligne à 21 % après l'achat, limite 20 %  ",
        "expires_at": NOW + timedelta(days=7),
    }
    raw.update(overrides)
    return raw


def _request(**overrides: Any) -> dict[str, Any]:
    row = {**co.validate_request(_raw(), NOW), "id": 7, "requested_at": NOW}
    row.update(overrides)
    return row


# --- la demande -------------------------------------------------------------


def test_une_demande_valide_rend_les_colonnes_de_716():
    fields = co.validate_request(_raw(), NOW)
    assert fields == {
        "requested_by": "agent",
        "scope_ticker": "RIO",
        "max_amount_eur": 1500.0,
        "gate_overridden": "limits",
        "reason": "ligne à 21 % après l'achat, limite 20 %",
        "expires_at": NOW + timedelta(days=7),
    }
    # `#716` : requested_by, approved_by, requested_at, approved_at,
    # scope_ticker, max_amount_eur, gate_overridden, reason, expires_at — les
    # neuf, sur les deux registres.
    columns = set(ComplianceOverride.__table__.c.keys()) | set(
        ComplianceOverrideApproval.__table__.c.keys()
    )
    assert {
        "requested_by", "approved_by", "requested_at", "approved_at", "scope_ticker",
        "max_amount_eur", "gate_overridden", "reason", "expires_at",
    } <= columns


@pytest.mark.parametrize("gate", ["exclusion", "halal", "halal_status", None, "LIMITS"])
def test_seule_la_porte_de_limites_se_deroge(gate):
    """`#716` : exclusion publiée et statut halal ne sont jamais dérogeables."""
    with pytest.raises(co.ComplianceOverrideError, match="porte de limites"):
        co.validate_request(_raw(gate_overridden=gate), NOW)


@pytest.mark.parametrize("who", ["fund_manager", "Samy", "", None])
def test_le_demandeur_est_agent_ou_samy(who):
    with pytest.raises(co.ComplianceOverrideError, match="requested_by"):
        co.validate_request(_raw(requested_by=who), NOW)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("scope_ticker", "   "),
        ("scope_ticker", "RIO EOG"),
        ("reason", "  "),
        ("reason", None),
        ("max_amount_eur", 0),
        ("max_amount_eur", -10.0),
        ("max_amount_eur", float("nan")),
        ("max_amount_eur", float("inf")),
        ("max_amount_eur", True),
        ("max_amount_eur", None),
        ("expires_at", None),
        ("expires_at", datetime(2026, 12, 7)),  # sans fuseau
    ],
)
def test_ticker_montant_justification_et_expiration_sont_obligatoires(key, value):
    with pytest.raises(co.ComplianceOverrideError):
        co.validate_request(_raw(**{key: value}), NOW)


def test_une_expiration_passee_est_refusee():
    with pytest.raises(co.ComplianceOverrideError, match="instant de la demande"):
        co.validate_request(_raw(expires_at=NOW), NOW)


def test_une_demande_de_samy_qui_expire_avant_la_fin_du_delai_est_refusee():
    """Elle dormirait au registre sans jamais pouvoir être approuvée."""
    with pytest.raises(co.ComplianceOverrideError, match="jamais être approuvée"):
        co.validate_request(_raw(requested_by="samy", expires_at=NOW + timedelta(hours=23)), NOW)
    assert co.validate_request(
        _raw(requested_by="samy", expires_at=NOW + timedelta(hours=25)), NOW
    )["requested_by"] == "samy"


def test_le_delai_de_reflexion_est_celui_de_716():
    assert co.COOLING_OFF == timedelta(hours=24)


# --- l'état et l'approbation --------------------------------------------------


def test_l_agent_n_approuve_jamais():
    assert co.APPROVED_BY == ("samy",)
    with pytest.raises(co.ComplianceOverrideError, match="approuve"):
        co.check_approval(_request(), None, "agent", "RIO 1500.00", NOW)


def test_une_demande_de_l_agent_s_approuve_tout_de_suite_avec_reconfirmation():
    request = _request()
    assert co.override_state(request, None, NOW) == co.STATE_AWAITING_APPROVAL
    assert co.check_approval(request, None, "samy", " RIO 1500.00 ", NOW) == {
        "override_id": 7,
        "approved_by": "samy",
        "confirmation": "RIO 1500.00",
    }


@pytest.mark.parametrize("typed", ["", "RIO", "RIO 1500", "rio 1500.00", "EOG 1500.00", "RIO 1600.00"])
def test_la_reconfirmation_doit_retaper_symbole_et_montant(typed):
    with pytest.raises(co.ComplianceOverrideError, match="reconfirmation"):
        co.check_approval(_request(), None, "samy", typed, NOW)


def test_une_demande_de_samy_attend_24_h_sur_l_horloge_de_la_base():
    request = _request(requested_by="samy", expires_at=NOW + timedelta(days=3))
    just_before = NOW + timedelta(hours=23, minutes=59)
    assert co.override_state(request, None, just_before) == co.STATE_COOLING_OFF
    with pytest.raises(co.ComplianceOverrideError, match="délai de réflexion"):
        co.check_approval(request, None, "samy", "RIO 1500.00", just_before)
    at_24h = NOW + timedelta(hours=24)
    assert co.override_state(request, None, at_24h) == co.STATE_AWAITING_APPROVAL
    assert co.check_approval(request, None, "samy", "RIO 1500.00", at_24h)["override_id"] == 7


def test_une_demande_expiree_ne_s_approuve_pas_et_une_approuvee_expire_aussi():
    request = _request()
    later = request["expires_at"]
    assert co.override_state(request, None, later) == co.STATE_EXPIRED
    assert co.override_state(request, {"id": 1}, later) == co.STATE_EXPIRED
    with pytest.raises(co.ComplianceOverrideError, match="expirée"):
        co.check_approval(request, None, "samy", "RIO 1500.00", later)


def test_une_demande_ne_s_approuve_qu_une_fois():
    request = _request()
    assert co.override_state(request, {"id": 1}, NOW) == co.STATE_APPROVED
    with pytest.raises(co.ComplianceOverrideError, match="déjà approuvée"):
        co.check_approval(request, {"id": 1}, "samy", "RIO 1500.00", NOW)
    assert ComplianceOverrideApproval.__table__.c.override_id.unique


def test_une_heure_sans_fuseau_est_lue_en_utc():
    """SQLite rend `CURRENT_TIMESTAMP` sans fuseau, en UTC."""
    request = _request(requested_by="samy", requested_at=NOW.replace(tzinfo=None))
    naive_later = (NOW + timedelta(hours=24)).replace(tzinfo=None)
    assert co.override_state(request, None, naive_later) == co.STATE_AWAITING_APPROVAL


def test_les_registres_sont_en_ajout_seul_par_leur_schema():
    for model in (ComplianceOverride, ComplianceOverrideApproval):
        columns = model.__table__.c
        assert "updated_at" not in columns and "status" not in columns
        assert model.__tablename__ not in _RECREATED_WHEN_EMPTY
    assert "approved_by" not in ComplianceOverride.__table__.c
    assert ComplianceOverride.__table__.c.requested_at.server_default is not None
    assert ComplianceOverrideApproval.__table__.c.approved_at.server_default is not None


def test_les_check_de_la_base_recopient_le_module():
    checks = {
        c.name: str(c.sqltext)
        for model in (ComplianceOverride, ComplianceOverrideApproval)
        for c in model.__table__.constraints
        if c.__class__.__name__ == "CheckConstraint"
    }
    assert checks["ck_compliance_override_gate"] == "gate_overridden IN ('limits')"
    assert checks["ck_compliance_override_requested_by"] == "requested_by IN ('agent', 'samy')"
    assert checks["ck_compliance_override_approved_by"] == "approved_by IN ('samy')"


# --- les deux scripts, sur SQLite ----------------------------------------------


class _Engine:
    def __init__(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False, class_=AsyncSession)

    def __enter__(self) -> "_Engine":
        asyncio.run(self._create())
        self._original = db_module.AsyncSessionLocal
        db_module.AsyncSessionLocal = self.factory
        return self

    def __exit__(self, *exc: Any) -> None:
        db_module.AsyncSessionLocal = self._original
        asyncio.run(self.engine.dispose())

    async def _create(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    def rows(self, model: Any) -> list[dict[str, Any]]:
        async def _read() -> list[dict[str, Any]]:
            async with self.factory() as session:
                found = (await session.execute(select(model).order_by(model.id))).scalars().all()
                return [row.to_dict() for row in found]

        return asyncio.run(_read())


def _expiry(days: int = 7) -> str:
    return (datetime.now(tz=timezone.utc) + timedelta(days=days)).isoformat()


def _request_args(who: str = "agent", **overrides: str) -> list[str]:
    args = {
        "--requested-by": who,
        "--ticker": "rio",
        "--max-amount-eur": "1500",
        "--reason": "ligne à 21 % après l'achat",
        "--expires-at": _expiry(),
    }
    args.update(overrides)
    return [part for pair in args.items() for part in pair]


def _approve(override_id: int = 1, confirm: str = "RIO 1500.00", who: str = "samy") -> int:
    return approve_override.main(
        ["--override-id", str(override_id), "--approved-by", who, "--confirm", confirm]
    )


def _shift_db_clock(monkeypatch, delta: timedelta) -> None:
    real = request_override.db_now

    async def _shifted(session: Any) -> datetime:
        return await real(session) + delta

    monkeypatch.setattr(approve_override, "db_now", _shifted)


def test_demande_puis_approbation_deux_lignes_datees_par_la_base():
    with _Engine() as db:
        assert request_override.main(_request_args()) == 0
        assert _approve() == 0
        requests = db.rows(ComplianceOverride)
        approvals = db.rows(ComplianceOverrideApproval)
    assert len(requests) == 1 and len(approvals) == 1
    assert requests[0]["scope_ticker"] == "RIO" and requests[0]["requested_at"] is not None
    assert approvals[0]["override_id"] == requests[0]["id"]
    assert approvals[0]["approved_at"] is not None
    assert approvals[0]["confirmation"] == "RIO 1500.00"


def test_une_demande_n_est_jamais_approuvee_deux_fois():
    with _Engine() as db:
        assert request_override.main(_request_args()) == 0
        assert _approve() == 0
        assert _approve() == 2
        assert len(db.rows(ComplianceOverrideApproval)) == 1


def test_une_demande_de_samy_est_refusee_avant_24_h_puis_admise(monkeypatch):
    with _Engine() as db:
        assert request_override.main(_request_args("samy")) == 0
        assert _approve() == 2
        assert db.rows(ComplianceOverrideApproval) == []
        _shift_db_clock(monkeypatch, timedelta(hours=24, minutes=1))
        assert _approve() == 0
        assert len(db.rows(ComplianceOverrideApproval)) == 1


def test_une_demande_expiree_ne_s_approuve_pas(monkeypatch):
    with _Engine() as db:
        assert request_override.main(_request_args()) == 0
        _shift_db_clock(monkeypatch, timedelta(days=8))
        assert _approve() == 2
        assert db.rows(ComplianceOverrideApproval) == []


def test_une_reconfirmation_fausse_n_ecrit_rien():
    with _Engine() as db:
        assert request_override.main(_request_args()) == 0
        assert _approve(confirm="RIO 9999.00") == 2
        assert _approve(override_id=99) == 2
        assert db.rows(ComplianceOverrideApproval) == []


def test_l_agent_ne_peut_pas_se_donner_l_approbation():
    with _Engine():
        assert request_override.main(_request_args()) == 0
        with pytest.raises(SystemExit):
            _approve(who="agent")


@pytest.mark.parametrize(
    "overrides",
    [
        {"--gate": "halal"},
        {"--gate": "exclusion"},
        {"--expires-at": "2026-12-15"},  # sans fuseau
        {"--expires-at": "pas une date"},
        {"--reason": "   "},
        {"--max-amount-eur": "0"},
    ],
)
def test_une_demande_refusee_n_ecrit_rien(overrides):
    with _Engine() as db:
        assert request_override.main(_request_args(**overrides)) == 2
        assert db.rows(ComplianceOverride) == []


def test_un_dry_run_n_ecrit_rien():
    with _Engine() as db:
        assert request_override.main([*_request_args(), "--dry-run"]) == 0
        assert db.rows(ComplianceOverride) == []


def test_sans_base_les_deux_scripts_sortent_en_3(monkeypatch):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    assert request_override.main(_request_args()) == 3
    assert _approve() == 3


@pytest.mark.parametrize("flag", ["--delete", "--update", "--force", "--revoke"])
def test_aucun_drapeau_pour_retoucher_le_registre(flag):
    with pytest.raises(SystemExit):
        request_override.main([*_request_args(), flag, "x"])
    with pytest.raises(SystemExit):
        approve_override.main(
            ["--override-id", "1", "--approved-by", "samy", "--confirm", "x", flag, "x"]
        )
