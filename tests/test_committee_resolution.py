"""Lot 11c-1 — la règle qui tranche une affirmation de rendement total.

Ce qui est verrouillé ici ne casserait rien d'autre en silence :

1. **le cas mesuré de la Phase 0** : RIO juillet → octobre 2026, −13,59 % en
   total (−15,37 % en prix) — le « ≤ −15 % » du baissier est FAUX en total ;
2. **l'invariance au dividende** : réajuster toutes les clôtures antérieures à
   un détachement ne change ni le rendement ni le verdict (§1) ;
3. **les trois dates du lot 1** : base = première séance dont la clôture SUIT
   l'inscription, fin = première séance à l'échéance ou après ;
4. **aucun faux par défaut** : attente nommée, série coupée nommée.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.services.committee_resolution import (
    PENDING_BASE_SESSION,
    PENDING_MATURITY,
    UNRESOLVED_NO_SESSION_AFTER_MATURITY,
    CommitteeResolutionError,
    resolve_total_return,
)

NY = "America/New_York"
MESURES = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "comite-note-mesures.json"


def _rio_closes() -> dict[date, float]:
    """Les clôtures mensuelles AJUSTÉES de RIO, figées en Phase 0, juillet et
    octobre 2026 datées de leur dernière séance du mois."""
    data = json.loads(MESURES.read_text(encoding="utf-8"))
    months = data["months"]
    adj = data["titres"]["RIO"]["monthly_close_adjusted"]
    by_month = dict(zip(months, adj))
    return {date(2026, 7, 31): by_month["2026-07"], date(2026, 10, 30): by_month["2026-10"]}


def _claim(**over) -> dict:
    base = {
        "variable": "total_return",
        "return_basis": "total",
        "comparator": "<=",
        "threshold": -15.0,
        "horizon_days": 91,
        # 13:00 à New York : la séance du 31 juillet n'est pas close.
        "recorded_at": datetime(2026, 7, 31, 17, 0, tzinfo=timezone.utc),
    }
    base.update(over)
    return base


def test_le_pre_mortem_moins_15_de_rio_est_faux_en_rendement_total() -> None:
    out = resolve_total_return(_claim(), _rio_closes(), date(2026, 11, 9), NY)
    assert out["status"] == "resolved"
    assert out["base_session"] == date(2026, 7, 31)
    assert out["end_session"] == date(2026, 10, 30)
    # Phase 0 §2 : −13,59 % en total, contre −15,37 % en prix.
    assert out["total_return_pct"] == pytest.approx(-13.59, abs=0.005)
    assert out["claim_holds"] is False
    assert out["evaluated_at"] == "maturity_session"


def test_le_meme_titre_au_comparateur_inverse_est_vrai() -> None:
    out = resolve_total_return(_claim(comparator=">="), _rio_closes(), date(2026, 11, 9), NY)
    assert out["claim_holds"] is True


def test_un_dividende_detache_apres_coup_ne_change_ni_le_rendement_ni_le_verdict() -> None:
    closes = {
        date(2026, 1, 2): 100.0,
        date(2026, 3, 2): 110.0,
        date(2026, 6, 1): 95.0,
    }
    claim = _claim(
        recorded_at=datetime(2026, 1, 1, 12, tzinfo=timezone.utc),
        horizon_days=59,  # 2026-01-02 + 59 j = 2026-03-02, séance de fin
        comparator=">=",
        threshold=10.0,
    )
    avant = resolve_total_return(claim, closes, date(2026, 6, 1), NY)
    assert avant["end_session"] == date(2026, 3, 2)
    # Un détachement le 2026-05-15, APRÈS la séance de fin, multiplie toutes
    # les clôtures antérieures — la base et la fin du même facteur. (Un
    # détachement DANS la fenêtre change le rendement total, et c'est juste :
    # le dividende en fait partie.)
    factor = 1 - 2.5 / 97.0
    relu = {d: (px * factor if d < date(2026, 5, 15) else px) for d, px in closes.items()}
    apres = resolve_total_return(claim, relu, date(2026, 6, 1), NY)
    assert apres["total_return_pct"] == pytest.approx(avant["total_return_pct"], abs=1e-6)
    assert apres["claim_holds"] is avant["claim_holds"] is True
    # Le NIVEAU, lui, a bougé : c'est pour ça que price_level est fermé.
    assert apres["base_close"] != avant["base_close"]


def test_la_base_est_la_premiere_seance_dont_la_cloture_suit_l_inscription() -> None:
    closes = {date(2026, 7, 31): 10.0, date(2026, 8, 3): 11.0, date(2026, 11, 2): 12.0}
    # 17:30 à New York (21:30 UTC en été) : la séance du 31 est close.
    apres_cloture = _claim(recorded_at=datetime(2026, 7, 31, 21, 30, tzinfo=timezone.utc))
    out = resolve_total_return(apres_cloture, closes, date(2026, 11, 9), NY)
    assert out["base_session"] == date(2026, 8, 3)
    pendant = _claim(recorded_at=datetime(2026, 7, 31, 17, 0, tzinfo=timezone.utc))
    assert resolve_total_return(pendant, closes, date(2026, 11, 9), NY)["base_session"] == date(
        2026, 7, 31
    )


def test_la_fin_est_la_premiere_seance_a_l_echeance_ou_apres_jamais_avant() -> None:
    # Échéance un samedi : la séance du vendredi précède, celle du lundi suit.
    closes = {date(2026, 1, 2): 100.0, date(2026, 1, 9): 90.0, date(2026, 1, 12): 120.0}
    claim = _claim(
        recorded_at=datetime(2026, 1, 1, 12, tzinfo=timezone.utc),
        horizon_days=8,  # 2026-01-02 + 8 j = samedi 10
        comparator=">=",
        threshold=0.0,
    )
    out = resolve_total_return(claim, closes, date(2026, 1, 12), NY)
    assert out["maturity_date"] == date(2026, 1, 10)
    assert out["end_session"] == date(2026, 1, 12)
    assert out["total_return_pct"] == pytest.approx(20.0)


def test_le_seuil_est_inclusif_au_sixieme_decimal() -> None:
    closes = {date(2026, 1, 2): 3.0, date(2026, 2, 2): 3.3}
    claim = _claim(
        recorded_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        horizon_days=31,
        comparator=">=",
        threshold=10.0,
    )
    # 3,3 / 3,0 − 1 vaut 0,09999999999999987 en flottant : arrondi, c'est 10 %.
    out = resolve_total_return(claim, closes, date(2026, 2, 2), NY)
    assert out["total_return_pct"] == 10.0
    assert out["claim_holds"] is True
    assert resolve_total_return({**claim, "comparator": "<="}, closes, date(2026, 2, 2), NY)[
        "claim_holds"
    ] is True


def test_aucune_seance_apres_l_inscription_est_une_attente_nommee() -> None:
    closes = {date(2026, 7, 30): 10.0}
    out = resolve_total_return(_claim(), closes, date(2026, 7, 30), NY)
    assert out["status"] == "pending"
    assert out["reason"] == PENDING_BASE_SESSION
    assert out["claim_holds"] is None


def test_avant_l_echeance_l_affirmation_attend_jamais_la_derniere_seance_connue() -> None:
    closes = {date(2026, 7, 31): 10.0, date(2026, 9, 1): 5.0}
    out = resolve_total_return(_claim(), closes, date(2026, 9, 1), NY)
    assert out["status"] == "pending"
    assert out["reason"] == PENDING_MATURITY
    assert out["total_return_pct"] is None
    assert out["claim_holds"] is None


def test_une_bougie_en_cours_ne_tranche_jamais() -> None:
    closes = _rio_closes()
    # La séance du 30 octobre existe dans la série, mais elle n'est pas close.
    out = resolve_total_return(_claim(), closes, date(2026, 10, 29), NY)
    assert out["status"] == "pending"
    assert out["end_session"] is None


def test_une_serie_coupee_apres_l_echeance_reste_sans_verdict_et_le_dit() -> None:
    closes = {date(2026, 7, 31): 10.0, date(2026, 8, 3): 9.0}
    maturity = date(2026, 7, 31) + timedelta(days=91)
    dans_la_grace = resolve_total_return(_claim(), closes, maturity + timedelta(days=6), NY)
    assert dans_la_grace["status"] == "pending"
    assert dans_la_grace["reason"] == PENDING_MATURITY
    coupee = resolve_total_return(_claim(), closes, maturity + timedelta(days=7), NY)
    assert coupee["status"] == "unresolved"
    assert coupee["reason"] == UNRESOLVED_NO_SESSION_AFTER_MATURITY
    assert coupee["claim_holds"] is None


@pytest.mark.parametrize(
    "over",
    [
        {"variable": "price_level"},
        {"variable": "price_target"},
        {"return_basis": "price"},
        {"comparator": ">"},
        {"recorded_at": "2026-07-31T17:00:00Z"},
    ],
)
def test_ce_que_la_regle_ne_sait_pas_trancher_est_refuse_pas_juge(over: dict) -> None:
    with pytest.raises(CommitteeResolutionError):
        resolve_total_return(_claim(**over), _rio_closes(), date(2026, 11, 9), NY)
