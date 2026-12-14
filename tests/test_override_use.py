"""Lot 16-2b — la dérogation consommée par la porte de limites.

`#716` : une dérogation lève UNIQUEMENT un refus de la porte de limites, pour
un ticker et un montant maximal. Ces tests vérifient la règle pure
(`compliance_override.check_use`), puis le chemin entier sur SQLite :
demande, approbation, saisie avec `--override-id`, liaison chaînée.

Fonds de test vide : 10 000 € de capital (#714), aucun secteur ni opération,
donc secteur et frais inconnus (REVIEW) — seule la limite de LIGNE bloque.
RIO et EOG passent la porte de conformité (R90), qu'aucune dérogation ne lève.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest

from app.db.models import ComplianceOverrideUse, FundPosition, FundProposal
from app.services import compliance_override as co
from app.services import fund_limits
from scripts import record_proposal, request_override
from tests.test_compliance_override import (
    NOW,
    _approve,
    _Engine as _BareEngine,
    _request,
    _request_args,
)
from tests.test_fund_scripts import _seed_compliant


class _Engine(_BareEngine):
    async def _create(self) -> None:
        await super()._create()
        await _seed_compliant(self.factory, "RIO", "EOG")


def _gate(*codes: str, verdict: str = "BLOCK") -> dict[str, Any]:
    return {
        "verdict": verdict,
        "reasons": [{"code": c, "verdict": "BLOCK", "detail": ""} for c in codes]
        + [{"code": "fee_unknown", "verdict": "REVIEW", "detail": ""}],
    }


def _buy(symbol: str = "RIO", amount: float = 1000.0) -> dict[str, Any]:
    return {"action": "BUY", "symbol": symbol, "notional_eur": amount}


APPROVAL = {"id": 1, "override_id": 7}


# --- la règle pure ------------------------------------------------------------


def test_le_block_recopie_est_celui_de_la_porte():
    """Copié pour ne pas tirer `app.services.risk` dans les modèles ; épinglé ici."""
    assert co._GATE_BLOCK == fund_limits.BLOCK


@pytest.mark.parametrize("code", co.LIFTABLE_CODES)
def test_une_limite_de_ligne_ou_de_secteur_se_leve(code):
    used = co.check_use(_request(), APPROVAL, 0.0, _buy(), _gate(code), NOW)
    assert used == {
        "override_id": 7,
        "lifted": [code],
        "used_after_eur": 1000.0,
        "remaining_eur": 500.0,
    }


def test_le_manque_de_liquidites_ne_se_deroge_jamais():
    """Même accompagné d'une limite levable : le fonds n'a pas l'argent."""
    with pytest.raises(co.ComplianceOverrideError, match="insufficient_cash"):
        co.check_use(
            _request(), APPROVAL, 0.0, _buy(), _gate("insufficient_cash", "line_limit"), NOW
        )


@pytest.mark.parametrize("verdict", ["PASS", "REVIEW"])
def test_une_porte_qui_ne_bloque_pas_ne_consomme_rien(verdict):
    with pytest.raises(co.ComplianceOverrideError, match="rien à lever"):
        co.check_use(_request(), APPROVAL, 0.0, _buy(), _gate(verdict=verdict), NOW)


def test_un_autre_symbole_n_est_pas_couvert():
    with pytest.raises(co.ComplianceOverrideError, match="limitée à RIO"):
        co.check_use(_request(), APPROVAL, 0.0, _buy("EOG"), _gate("line_limit"), NOW)


def test_une_demande_non_approuvee_ou_expiree_ne_leve_rien():
    with pytest.raises(co.ComplianceOverrideError, match="awaiting_approval"):
        co.check_use(_request(), None, 0.0, _buy(), _gate("line_limit"), NOW)
    later = NOW + timedelta(days=8)
    with pytest.raises(co.ComplianceOverrideError, match="expired"):
        co.check_use(_request(), APPROVAL, 0.0, _buy(), _gate("line_limit"), later)


def test_un_exit_n_a_rien_a_lever():
    with pytest.raises(co.ComplianceOverrideError, match="achat bloqué"):
        co.check_use(
            _request(), APPROVAL, 0.0, {**_buy(), "action": "EXIT"}, _gate("line_limit"), NOW
        )


def test_le_plafond_porte_sur_le_CUMUL_au_centime_pres():
    """1 500 € : 1 000 déjà levés + 500 passent, + 500,01 non."""
    used = co.check_use(_request(), APPROVAL, 1000.0, _buy(amount=500.0), _gate("line_limit"), NOW)
    assert used["remaining_eur"] == 0.0
    with pytest.raises(co.ComplianceOverrideError, match="plafond de 1500.00"):
        co.check_use(
            _request(), APPROVAL, 1000.0, _buy(amount=500.01), _gate("line_limit"), NOW
        )


# --- le chemin entier, sur SQLite ---------------------------------------------


def _record(amount: str, override_id: int | None = None, symbol: str = "rio") -> int:
    args = [
        "--symbol", symbol,
        "--role", "FO · analyste actions",
        "--action", "BUY",
        "--conviction", "4",
        "--horizon-days", "180",
        "--thesis", "Ligne au-delà de 20 %, dérogation demandée.",
        "--notional-eur", amount,
    ]
    if override_id is not None:
        args += ["--override-id", str(override_id)]
    return record_proposal.main(args)


def _approved(db: _Engine, amount: str = "3000") -> None:
    assert request_override.main(_request_args(**{"--max-amount-eur": amount})) == 0
    assert _approve(confirm=f"RIO {float(amount):.2f}") == 0


def test_un_achat_bloque_passe_sous_derogation_et_la_liaison_est_ecrite():
    """2 500 € sur 10 000 € = 25 % (limite 20 %) : BLOCK sans, inscrit avec."""
    with _Engine() as db:
        _approved(db)
        assert _record("2500") == 2
        assert db.rows(FundProposal) == []
        assert _record("2500", override_id=1) == 0
        proposals = db.rows(FundProposal)
        assert len(proposals) == 1 and len(db.rows(FundPosition)) == 1
        assert db.rows(ComplianceOverrideUse) == [
            {"id": 1, "proposal_id": proposals[0]["id"], "override_id": 1}
        ]


def test_le_cumul_leve_ne_depasse_jamais_le_plafond():
    """3 000 € de plafond : 2 500 puis 600 refusé (3 100), puis 500 admis (3 000)."""
    with _Engine() as db:
        _approved(db)
        assert _record("2500", override_id=1) == 0
        assert _record("600", override_id=1) == 2
        assert _record("500", override_id=1) == 0
        assert len(db.rows(ComplianceOverrideUse)) == 2
        assert sum(p["notional_eur"] for p in db.rows(FundProposal)) == 3000.0


def test_le_manque_de_liquidites_n_ecrit_rien_meme_sous_derogation():
    """10 000 € + 1 % de frais sur 10 000 € de liquidités : BLOCK non dérogeable."""
    with _Engine() as db:
        _approved(db, "20000")
        assert _record("10000", override_id=1) == 2
        assert db.rows(FundProposal) == [] and db.rows(ComplianceOverrideUse) == []


def test_sans_approbation_ou_sur_un_autre_symbole_rien_n_est_ecrit():
    with _Engine() as db:
        assert request_override.main(_request_args(**{"--max-amount-eur": "3000"})) == 0
        assert _record("2500", override_id=1) == 2
        assert _approve(confirm="RIO 3000.00") == 0
        assert _record("2500", override_id=1, symbol="eog") == 2
        assert _record("2500", override_id=99) == 2
        assert db.rows(FundProposal) == [] and db.rows(ComplianceOverrideUse) == []


def test_une_derogation_expiree_ne_leve_plus_rien(monkeypatch):
    with _Engine() as db:
        _approved(db)
        monkeypatch.setattr(record_proposal, "db_now", _shifted_now(timedelta(days=8)))
        assert _record("2500", override_id=1) == 2
        assert db.rows(FundProposal) == []


def _shifted_now(delta: timedelta):
    real = request_override.db_now

    async def _shifted(session: Any):
        return await real(session) + delta

    return _shifted


def test_un_achat_qui_passe_ne_consomme_pas_la_derogation():
    """1 000 € = 10 % : la porte ne bloque pas, la dérogation reste entière."""
    with _Engine() as db:
        _approved(db)
        assert _record("1000", override_id=1) == 2
        assert db.rows(FundProposal) == [] and db.rows(ComplianceOverrideUse) == []
        assert _record("1000") == 0


def test_la_liaison_est_en_ajout_seul_par_son_schema():
    columns = ComplianceOverrideUse.__table__.c
    assert "updated_at" not in columns and "amount_eur" not in columns
    assert columns.proposal_id.unique
