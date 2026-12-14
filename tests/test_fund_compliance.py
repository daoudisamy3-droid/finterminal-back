"""R90 — aucun achat fictif sur un titre exclu ou sans statut charia valide.

La règle testée est celle de Daoudi (`#1091`, 2026-12-14, et `#716`). Les refus
passent par le chemin entier : `record_proposal.main` sur une base réelle,
puis la route qui sert le journal.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import delete, update

from app.db.models import (
    ExclusionEntry,
    ExclusionMatch,
    FundPosition,
    FundProposal,
    FundRefusal,
    HalalStatus,
    Universe,
)
from app.routes import fund
from app.services import fund_compliance as fc
from app.services.compliance_override import GATES
from scripts import record_proposal
from tests.test_fund_scripts import _Engine


def _buy(symbol: str = "MPWR", action: str = "BUY", *extra: str) -> int:
    return record_proposal.main(
        ["--symbol", symbol, "--role", "FO", "--action", action, "--conviction", "4",
         "--horizon-days", "90", "--thesis", "t", *extra]
    )


def _execute(db: _Engine, *statements: Any) -> None:
    async def _run() -> None:
        async with db.factory() as session:
            for statement in statements:
                await session.execute(statement)
            await session.commit()

    asyncio.run(_run())


def _exclude(db: _Engine, symbol: str) -> None:
    """La ligne témoin d'AFSC, rapprochée du symbole."""

    async def _run() -> None:
        async with db.factory() as session:
            session.add(
                ExclusionMatch(
                    source="afsc", name_clean="temoin", company_name="Temoin",
                    symbol=symbol, method="isin_exact",
                )
            )
            await session.commit()

    asyncio.run(_run())


def _refused(db: _Engine, motifs: list[str]) -> dict[str, Any]:
    """Aucune proposition, aucune ligne, et UN refus daté par la base."""
    assert db.rows(FundProposal) == [] and db.rows(FundPosition) == []
    (row,) = db.rows(FundRefusal)
    assert row["motifs"] == motifs
    assert row["refused_at"] is not None
    return row


def test_un_titre_conforme_passe_et_ne_laisse_aucun_refus():
    with _Engine() as db:
        assert _buy() == 0
        assert db.rows(FundRefusal) == []


def test_un_titre_exclu_est_refuse_avec_sa_liste():
    with _Engine() as db:
        _exclude(db, "MPWR")
        assert _buy() == 2
        row = _refused(db, ["exclu"])
    assert "afsc : Temoin" in row["detail"]
    assert (row["symbol"], row["role"], row["notional_eur"]) == ("MPWR", "FO", 1000.0)


def test_l_exclusion_se_lit_aussi_sur_le_symbole_de_COTATION():
    """Les listes sont rapprochées de l'univers, qui porte `AIXA.DE` et pas `AIXA`."""
    with _Engine() as db:
        _exclude(db, "AIXA.DE")
        assert _buy("AIXA") == 2
        _refused(db, ["exclu"])


def test_un_statut_jamais_saisi_est_refuse():
    with _Engine() as db:
        _execute(db, delete(HalalStatus))
        assert _buy() == 2
        _refused(db, ["statut_absent"])


@pytest.mark.parametrize(
    ("values", "motifs"),
    [
        ({"verdict": "NON_COMPLIANT"}, ["statut_non_conforme"]),
        ({"verdict": "QUESTIONABLE"}, ["statut_douteux"]),
        ({"verified_at": date.today() - timedelta(days=200)}, ["statut_perime"]),
        (
            {"verdict": "NON_COMPLIANT", "verified_at": date.today() - timedelta(days=200)},
            ["statut_non_conforme", "statut_perime"],
        ),
    ],
)
def test_non_conforme_douteux_ou_perime_est_refuse_sous_son_nom(values, motifs):
    with _Engine() as db:
        _execute(db, update(HalalStatus).values(**values))
        assert _buy() == 2
        _refused(db, motifs)


def test_toutes_les_raisons_sortent_d_un_coup():
    with _Engine() as db:
        _exclude(db, "MPWR")
        _execute(db, delete(HalalStatus))
        assert _buy() == 2
        _refused(db, ["exclu", "statut_absent"])


def test_une_liste_jamais_lue_ne_vaut_pas_non_exclu():
    with _Engine() as db:
        _execute(db, delete(ExclusionEntry).where(ExclusionEntry.source == "klp"))
        assert _buy() == 2
        assert "klp" in _refused(db, ["exclusion_non_verifiable"])["detail"]


def test_un_titre_hors_de_l_univers_n_a_jamais_ete_compare_aux_listes():
    with _Engine() as db:
        _execute(db, delete(Universe))
        assert _buy() == 2
        _refused(db, ["exclusion_non_verifiable"])


@pytest.mark.parametrize("symbol", ["CL=F", "^VIX", "ZN=F", "EURUSD=X"])
def test_un_produit_en_observation_seulement_n_entre_pas_dans_le_fonds(symbol):
    """La règle du lot P15 : contrat à terme, indice, devise — sans statut, refusé."""
    with _Engine() as db:
        assert _buy(symbol) == 2
        _refused(db, ["exclusion_non_verifiable", "statut_absent"])


def test_aucune_derogation_ne_leve_la_porte_de_conformite():
    """`#716` : la porte de limites seule se déroge. Le refus sort AVANT elle."""
    assert GATES == ("limits",)
    with _Engine() as db:
        _execute(db, delete(HalalStatus))
        assert _buy("MPWR", "BUY", "--override-id", "1") == 2
        _refused(db, ["statut_absent"])


def test_sortir_d_un_titre_devenu_exclu_reste_possible():
    with _Engine() as db:
        assert _buy() == 0
        _exclude(db, "MPWR")
        _execute(db, delete(HalalStatus))
        assert _buy(action="EXIT") == 0
        assert db.rows(FundRefusal) == []


def test_une_base_illisible_refuse_sans_accuser():
    reasons = fc.refusal_reasons(
        "MPWR",
        {"unavailable_reason": "store_unreachable"},
        {"symbol": "MPWR", "state": None, "unavailable_reason": "store_unreachable"},
        True,
    )
    assert [r["motif"] for r in reasons] == ["exclusion_non_verifiable", "statut_illisible"]


def test_la_route_du_journal_sert_les_refus_filtres_et_fenetres():
    with _Engine() as db:
        _execute(db, delete(HalalStatus))
        assert _buy("MPWR") == 2
        assert _buy("AIXA") == 2
        data = asyncio.run(fund.get_fund_proposals(role=None, symbol=None, limit=1))["data"]
        only = asyncio.run(fund.get_fund_proposals(role=None, symbol="mpwr", limit=100))["data"]
    assert data["proposals"] == []
    assert [r["symbol"] for r in data["refusals"]["rows"]] == ["AIXA"]
    assert data["refusals"]["rows_available"] == 2 and data["refusals"]["truncated"] is True
    assert [r["symbol"] for r in only["refusals"]["rows"]] == ["MPWR"]
    assert only["refusals"]["truncated"] is False
