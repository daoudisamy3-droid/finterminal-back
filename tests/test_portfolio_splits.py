"""Tests de la correction de splits — deux bases de nombre d'actions.

`transactions.quantity` est la quantité du jour de l'ordre. Les séries yfinance
sont rétro-ajustées sur la base d'AUJOURD'HUI, sur toute leur longueur. Le
produit des deux est divisé par le ratio du split dès qu'un split sépare les
deux dates.

Le cas mesuré (`docs/phase0/phase0_portefeuille.md` §3.2), CRWD, split 4:1 le
2026-07-02 : prix de transaction saisi 386,61 le 2026-03-03, clôture servie
aujourd'hui pour ce même jour 97,8550 — rapport 3,951. Sur la ligne réelle,
12,28 $ au lieu de 49,11 $.

Ce que ces tests verrouillent, dans l'ordre d'importance :

1. **Le coût ne s'ajuste jamais**, seul le nombre d'actions change de base —
   sans quoi la correction fabriquerait de la richesse.
2. **Le facteur ne dépend pas de la date évaluée.** La règle d'instinct
   (`date_tx < split <= date_évaluée`) corrige 0 point là où 2 le sont
   réellement ; elle a été écrite, mesurée fausse, et le test 4 la nomme.
3. **Deux lots de part et d'autre d'un split** n'ont pas le même facteur.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from app.services.portfolio_engine import (
    compute_positions,
    parse_splits,
    split_factor,
)

# Le split réel de CrowdStrike, tel que yfinance le sert : index de Series
# pandas stringifié, donc horodaté dans le fuseau de la place.
CRWD_SPLIT_RAW: dict[str, Any] = {"2026-07-02 00:00:00-04:00": 4.0}
CRWD_SPLIT = [(date(2026, 7, 2), 4.0)]


def _tx(ttype: str, day: str, qty: float, price: float, fees: float = 0.0) -> dict[str, Any]:
    return {
        "date": day,
        "transaction_type": ttype,
        "ticker": "CRWD",
        "company": "CrowdStrike",
        "isin": "US22788C1053",
        "quantity": qty,
        "unit_price": price,
        "currency": "USD",
        "fees": fees,
        "fx_rate_to_eur": 0.8549000064714134,
        "dividend_amount": None,
    }


# --- 1. lecture du plan de splits -------------------------------------------


def test_parse_splits_keeps_the_day_and_drops_the_clock() -> None:
    """Un split prend effet à l'ouverture : comparer des instants ferait
    dépendre le résultat du fuseau de cotation."""
    assert parse_splits(CRWD_SPLIT_RAW) == CRWD_SPLIT


def test_parse_splits_discards_what_it_cannot_use_without_failing() -> None:
    """Un plan partiel vaut mieux qu'une valorisation refusée.

    Une entrée écartée ne corrige simplement pas — soit le comportement
    d'avant ce module. Une exception, elle, emporterait toute la page.
    """
    assert parse_splits(
        {
            "2026-07-02 00:00:00-04:00": 4.0,
            "pas-une-date": 2.0,
            "2025-01-01 00:00:00-05:00": 0.0,
            "2025-06-01 00:00:00-04:00": -3.0,
            "2025-09-01 00:00:00-04:00": "n/a",
        }
    ) == CRWD_SPLIT
    assert parse_splits(None) == []
    assert parse_splits({}) == []


# --- 2. le facteur -----------------------------------------------------------


def test_split_factor_counts_only_what_comes_after_the_order() -> None:
    assert split_factor(CRWD_SPLIT, date(2026, 3, 3)) == 4.0
    assert split_factor(CRWD_SPLIT, date(2026, 8, 1)) == 1.0
    assert split_factor(None, date(2026, 3, 3)) == 1.0


def test_an_order_passed_ON_the_effective_day_is_already_in_the_new_base() -> None:
    """Strictement postérieur : le prix de ce jour-là est déjà divisé."""
    assert split_factor(CRWD_SPLIT, date(2026, 7, 2)) == 1.0
    assert split_factor(CRWD_SPLIT, date(2026, 7, 1)) == 4.0


def test_several_splits_compound() -> None:
    plan = [(date(2024, 1, 10), 2.0), (date(2025, 6, 5), 3.0)]
    assert split_factor(plan, date(2023, 1, 1)) == 6.0
    assert split_factor(plan, date(2024, 6, 1)) == 3.0
    assert split_factor(plan, date(2026, 1, 1)) == 1.0


def test_the_factor_does_NOT_depend_on_any_evaluation_date() -> None:
    """Le témoin de la règle qui s'écrit d'instinct et qui est fausse.

    `split_factor` ne prend AUCUNE date d'évaluation, et c'est délibéré : la
    série étant rétro-ajustée sur toute sa longueur, un point de courbe daté de
    mars est déjà exprimé dans la base de juillet. La variante
    `date_tx < split <= date_évaluée` corrige 0 point sur le portefeuille réel
    là où 2 le sont de 29,5 %. Si quelqu'un ajoute un jour ce paramètre, ce
    test doit l'arrêter.
    """
    import inspect

    assert list(inspect.signature(split_factor).parameters) == ["splits", "since"]


# --- 3. le coeur : la richesse n'est pas créée ------------------------------


def test_the_share_count_moves_but_the_cost_never_does() -> None:
    """Le PRU se divise par le facteur ; le coût total ne bouge pas d'un centime."""
    txs = [_tx("BUY", "2026-03-03", 0.06466465, 386.61)]

    brut = compute_positions(txs)["open_positions"][0]
    ajuste = compute_positions(txs, splits={"CRWD": CRWD_SPLIT})["open_positions"][0]

    assert ajuste["total_invested_native"] == pytest.approx(brut["total_invested_native"])
    assert ajuste["quantity_held"] == pytest.approx(brut["quantity_held"] * 4)
    assert ajuste["pru"] == pytest.approx(brut["pru"] / 4)
    assert ajuste["split_adjusted"] is True
    assert brut["split_adjusted"] is False


def test_the_measured_case_a_line_valued_at_a_quarter_of_itself() -> None:
    """Le défaut, chiffré : quantité pré-split × prix post-split.

    C'est un RAPPORT qui est vérifié, pas un montant : le prix de CRWD bouge
    tous les jours, le facteur 4 non.
    """
    txs = [_tx("BUY", "2026-03-03", 0.06466465, 386.61)]
    prix_post_split = 189.90  # ordre de grandeur relevé le 2026-08-21

    faux = compute_positions(txs)["open_positions"][0]["quantity_held"] * prix_post_split
    juste = (
        compute_positions(txs, splits={"CRWD": CRWD_SPLIT})["open_positions"][0][
            "quantity_held"
        ]
        * prix_post_split
    )

    assert juste / faux == pytest.approx(4.0)
    assert faux == pytest.approx(12.28, abs=0.01)
    assert juste == pytest.approx(49.11, abs=0.01)


def test_a_split_creates_no_realised_pnl() -> None:
    """Achat et vente encadrant le même split : les facteurs se compensent.

    C'est la propriété qui prouve que la correction est une conversion d'unité
    et pas un calcul financier. Les vrais chiffres CRWD du portefeuille, dont
    le P&L réalisé servi vaut 0,98009961…
    """
    txs = [
        _tx("BUY", "2026-03-03", 0.06466465, 386.61, fees=0.0),
        _tx("SELL", "2026-03-05", 0.06466465, 419.86, fees=1.17),
    ]

    brut = compute_positions(txs)["closed_positions"][0]
    ajuste = compute_positions(txs, splits={"CRWD": CRWD_SPLIT})["closed_positions"][0]

    assert brut["realized_pnl_native"] == pytest.approx(0.9800996124999983)
    assert ajuste["realized_pnl_native"] == pytest.approx(brut["realized_pnl_native"])
    assert ajuste["quantity_held"] == 0.0


def test_two_lots_astride_a_split_get_different_factors() -> None:
    """Le facteur est PAR TRANSACTION. Le calculer par position serait faux
    dès le second lot — et le second lot est le cas normal d'un DCA."""
    txs = [
        _tx("BUY", "2026-06-30", 1.0, 400.0),  # avant le split -> x4
        _tx("BUY", "2026-07-10", 1.0, 100.0),  # après le split -> x1
    ]

    pos = compute_positions(txs, splits={"CRWD": CRWD_SPLIT})["open_positions"][0]

    assert pos["quantity_held"] == pytest.approx(5.0)
    assert pos["total_invested_native"] == pytest.approx(500.0)
    assert pos["pru"] == pytest.approx(100.0)


# --- 4. compatibilité ascendante --------------------------------------------


def test_without_a_plan_the_engine_computes_exactly_as_before() -> None:
    """Le module reste stdlib pur et ne va rien chercher lui-même.

    C'est ce qui permet à `/macro-context` de continuer à l'appeler sans plan :
    cette route ne lit ni quantité ni prix, et payer un appel réseau par ligne
    pour un champ qu'elle n'ouvre jamais serait du gaspillage.
    """
    txs = [
        _tx("BUY", "2026-03-03", 0.06466465, 386.61),
        _tx("SELL", "2026-03-05", 0.06466465, 419.86, fees=1.17),
    ]

    assert compute_positions(txs) == compute_positions(txs, splits=None)
    assert compute_positions(txs) == compute_positions(txs, splits={})
    assert compute_positions(txs) == compute_positions(txs, splits={"AUTRE": CRWD_SPLIT})
