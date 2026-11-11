"""Lot 11c-2a — la table des verdicts et la garde qui décide quoi y figer.

Quatre choses sont verrouillées ici, et aucune ne casserait autrement :

1. **seul un verdict `resolved` se fige.** `pending` attend, et `unresolved`
   (série coupée) n'est PAS une réponse : le figer interdirait de trancher le
   jour où la série revient, et la notation de 11c-3 le compterait pour rien
   de toute façon ;
2. **la garde refuse une résolution qui ne correspond pas à sa ligne** —
   autre variable, autre comparateur, autre seuil, verdict incohérent avec le
   rendement : un verdict figé ne se corrige plus ;
3. **la règle d'ajustement de la série est écrite dans la ligne**, et seule
   `source_adj_close` est acceptée : la reconstruction des sous-unités (pence)
   n'a pas été mesurée sur le comité (`docs/comite-resolution.md`), l'intraday
   n'ajuste aucun dividende ;
4. **le schéma** : ajout seul, un verdict par affirmation, horloge de la base,
   table jamais recréée au boot.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from typing import Any

import pytest
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.database import _RECREATED_WHEN_EMPTY
from app.db.models import Base, CommitteeClaim, CommitteeVerdict
from app.services.committee_resolution import resolve_total_return
from app.services.committee_verdicts import (
    ACCEPTED_ADJUSTMENT_RULES,
    ACCEPTED_SERIES_SOURCES,
    RULE,
    CommitteeVerdictError,
    verdict_row,
)
from app.services.total_return import (
    SOURCE_ADJUSTED_RULE,
    TOTAL_RETURN_RULE,
    UNADJUSTED_RULE,
)

# Le cas de la Phase 0 : RIO, inscription le 31 juillet 2026 avant la clôture,
# 91 jours, base 94,769 et fin 81,89 → −13,59 % ; le « ≤ −15 % » est faux.
CLAIM: dict[str, Any] = {
    "id": 7,
    "recorded_at": datetime(2026, 7, 31, 13, 0, tzinfo=timezone.utc),
    "symbol": "RIO",
    "side": "BEAR",
    "variable": "total_return",
    "comparator": "<=",
    "threshold": -15.0,
    "return_basis": "total",
    "horizon_days": 91,
}
CLOSES = {date(2026, 7, 31): 94.769, date(2026, 10, 30): 81.89}
LAST_CLOSED = date(2026, 11, 6)
SOURCE = {"series_source": "yfinance", "adjustment_rule": SOURCE_ADJUSTED_RULE}


def _resolution(**claim: Any) -> dict[str, Any]:
    return resolve_total_return(
        {**CLAIM, **claim}, CLOSES, LAST_CLOSED, "America/New_York"
    )


# --- Ce qui se fige ------------------------------------------------------------


def test_un_verdict_tranche_se_fige_avec_ses_dates_et_ses_clotures():
    row = verdict_row(CLAIM, _resolution(), **SOURCE)
    assert row == {
        "claim_id": 7,
        "rule": RULE,
        "evaluated_at": "maturity_session",
        "base_session": date(2026, 7, 31),
        "base_close": 94.769,
        "maturity_date": date(2026, 10, 30),
        "end_session": date(2026, 10, 30),
        "end_close": 81.89,
        "total_return_pct": -13.589887,  # −13,59 % : la Phase 0,
        "claim_holds": False,
        "series_source": "yfinance",
        "adjustment_rule": SOURCE_ADJUSTED_RULE,
    }


def test_une_affirmation_en_attente_ne_se_fige_pas():
    early = resolve_total_return(CLAIM, CLOSES, date(2026, 10, 1), "America/New_York")
    assert early["status"] == "pending"
    assert verdict_row(CLAIM, early, **SOURCE) is None


def test_une_serie_coupee_ne_se_fige_PAS_non_plus():
    """`unresolved` n'est pas une réponse : la figer interdirait de trancher
    le jour où la série revient, et elle ne pèse rien dans la notation."""
    cut = resolve_total_return(
        CLAIM, {date(2026, 7, 31): 94.769}, date(2026, 11, 30), "America/New_York"
    )
    assert cut["status"] == "unresolved"
    assert verdict_row(CLAIM, cut, **SOURCE) is None


# --- Ce que la garde refuse -----------------------------------------------------


@pytest.mark.parametrize(
    "field, value",
    [("variable", "price_return"), ("comparator", ">="), ("threshold_pct", -10.0)],
)
def test_une_resolution_qui_ne_correspond_pas_a_sa_ligne_est_refusee(field, value):
    resolution = {**_resolution(), field: value}
    with pytest.raises(CommitteeVerdictError):
        verdict_row(CLAIM, resolution, **SOURCE)


def test_un_verdict_incoherent_avec_son_rendement_est_refuse():
    resolution = {**_resolution(), "claim_holds": True}
    with pytest.raises(CommitteeVerdictError):
        verdict_row(CLAIM, resolution, **SOURCE)


def test_un_verdict_tranche_sans_rendement_est_refuse():
    resolution = {**_resolution(), "total_return_pct": None}
    with pytest.raises(CommitteeVerdictError):
        verdict_row(CLAIM, resolution, **SOURCE)


def test_une_affirmation_sans_identifiant_est_refusee():
    claim = {k: v for k, v in CLAIM.items() if k != "id"}
    with pytest.raises(CommitteeVerdictError):
        verdict_row(claim, _resolution(), **SOURCE)


def test_seule_la_serie_ajustee_par_yfinance_est_acceptee():
    # La reconstruction pence est ouverte par la mesure du lot 11c-2b
    # (`docs/phase0/comite-pence.md`), pas par un nom ajouté à une liste.
    assert ACCEPTED_ADJUSTMENT_RULES == (SOURCE_ADJUSTED_RULE, TOTAL_RETURN_RULE)
    assert ACCEPTED_SERIES_SOURCES == ("yfinance",)


@pytest.mark.parametrize("rule", [UNADJUSTED_RULE, None, "autre"])
def test_une_autre_regle_d_ajustement_est_refusee_avec_sa_raison(rule):
    with pytest.raises(CommitteeVerdictError) as exc:
        verdict_row(CLAIM, _resolution(), series_source="yfinance", adjustment_rule=rule)
    # La console du poste est en cp1252 : le message doit s'y écrire.
    str(exc.value).encode("cp1252")


@pytest.mark.parametrize("source", [None, "", "fmp", "twelvedata", "none"])
def test_une_serie_servie_par_une_jambe_de_repli_est_refusee(source):
    """TwelveData n'ajuste aucun dividende, FMP n'a jamais été mesuré :
    `adjustment_rule_block` rend `applied: None` hors yfinance."""
    with pytest.raises(CommitteeVerdictError):
        verdict_row(
            CLAIM, _resolution(), series_source=source, adjustment_rule=SOURCE_ADJUSTED_RULE
        )


def test_une_ligne_cotee_en_pence_se_fige_sous_la_regle_reconstruite():
    row = verdict_row(
        CLAIM, _resolution(), series_source="yfinance", adjustment_rule=TOTAL_RETURN_RULE
    )
    assert row is not None and row["adjustment_rule"] == TOTAL_RETURN_RULE


# --- Le schéma -----------------------------------------------------------------


def test_l_horodatage_a_un_defaut_SERVEUR_et_aucun_defaut_python():
    column = CommitteeVerdict.__table__.c.frozen_at
    assert column.server_default is not None
    assert column.default is None
    assert column.nullable is False


def test_les_colonnes_sont_exactement_celles_que_la_garde_rend():
    names = set(CommitteeVerdict.__table__.c.keys()) - {"id", "frozen_at"}
    assert names == set(verdict_row(CLAIM, _resolution(), **SOURCE))


def test_un_verdict_n_a_PAS_de_colonne_de_modification():
    names = set(CommitteeVerdict.__table__.c.keys())
    assert not names & {"updated_at", "status", "superseded_by", "revised_at"}


def test_le_verdict_est_toujours_vrai_ou_faux_jamais_nul():
    assert CommitteeVerdict.__table__.c.claim_holds.nullable is False
    assert CommitteeVerdict.__table__.c.total_return_pct.nullable is False


def test_la_table_n_est_jamais_recreee_au_boot():
    assert "committee_verdict" not in _RECREATED_WHEN_EMPTY


def test_une_affirmation_tranchee_ne_se_re_tranche_pas():
    """La contrainte d'unicité porte la garantie, pas le code qui écrit."""

    async def _run() -> None:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with factory() as session:
                await session.execute(
                    insert(CommitteeClaim).values(
                        symbol="RIO",
                        agent="comité · baissier",
                        side="BEAR",
                        variable="total_return",
                        comparator="<=",
                        threshold=-15.0,
                        unit="percent",
                        return_basis="total",
                        horizon_days=91,
                        resolution_tool="ticker_ohlcv:1day",
                        argument="Le minerai recule.",
                    )
                )
                claim_id = (await session.execute(select(CommitteeClaim.id))).scalar_one()
                row = verdict_row({**CLAIM, "id": claim_id}, _resolution(), **SOURCE)
                await session.execute(insert(CommitteeVerdict).values(**row))
                await session.commit()
                frozen = (await session.execute(select(CommitteeVerdict))).scalar_one()
                assert frozen.frozen_at is not None
                assert frozen.to_dict()["claim_holds"] is False
                with pytest.raises(IntegrityError):
                    await session.execute(
                        insert(CommitteeVerdict).values(**{**row, "claim_holds": True})
                    )
        finally:
            await engine.dispose()

    asyncio.run(_run())
