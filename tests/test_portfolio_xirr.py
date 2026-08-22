"""XIRR — le solveur, les flux qu'on lui donne, et ce qu'il refuse de dire.

Trois familles de tests, et la deuxième est la plus importante :

1. **Le solveur** (`app/services/xirr.py`) sur des cas dont la réponse se
   calcule à la main — un an, un doublement, une VAN nulle.
2. **Le CHOIX des flux** (`portfolio_cash_flows`). C'est là que le chiffre se
   gagne ou se perd : exclure les versements, reconstruire le montant depuis
   `quantity × unit_price` plutôt que depuis `net_cash_flow`, inclure les
   frais. Une erreur de solveur se voit ; une erreur de périmètre donne un
   nombre plausible et faux.
3. **Les refus.** Un XIRR indéterminé se dit `null` avec sa raison. Le zéro
   serait une affirmation.

Les chiffres de référence viennent des 26 transactions réelles du 2026-08-22,
valorisées au 2026-08-21 par la production.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

from app.services.portfolio_engine import portfolio_cash_flows
from app.services.portfolio_service import PortfolioService
from app.services.xirr import (
    DAY_COUNT_CONVENTION,
    REASON_NO_CASH_FLOW,
    REASON_NO_SIGN_CHANGE,
    REASON_NO_VALUATION,
    REASON_SINGLE_DATE,
    build_payload,
    npv,
    xirr,
)

FIXTURE = (
    Path(__file__).parent / "fixtures" / "portfolio" / "transactions_2026_08_22.json"
)

# Valorisation de production du 2026-08-21 : `totals.current_value_eur`.
VALUATION_DATE = date(2026, 8, 21)
CURRENT_VALUE_EUR = 217.21106417798978


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def transactions() -> list[dict[str, Any]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


# --- Le solveur, sur des cas calculables à la main ---------------------------


def test_a_ten_percent_year_is_ten_percent():
    """100 € placés, 110 € un an plus tard, jour pour jour."""
    rate, reason = xirr([(date(2025, 1, 1), -100.0), (date(2026, 1, 1), 110.0)])
    assert reason is None
    # 365 jours exactement entre les deux : la convention ACT/365F rend 10 %.
    assert abs(rate - 0.10) < 1e-9


def test_a_doubling_over_half_a_year_annualises_above_one_hundred_percent():
    """×2 en 182 jours -> ~303 %, et c'est le piège de l'annualisation.

    Le taux n'est pas 100 % : annualiser un doublement semestriel donne
    `2^(365/182) - 1`. Le test existe pour que « le chiffre paraît énorme » ne
    soit jamais pris pour un bug.
    """
    rate, reason = xirr([(date(2026, 1, 1), -100.0), (date(2026, 7, 2), 200.0)])
    assert reason is None
    expected = 2.0 ** (365.0 / 182.0) - 1.0
    assert abs(rate - expected) < 1e-6
    assert rate > 3.0


def test_the_npv_at_the_solved_rate_is_zero():
    """La définition même, vérifiée sur les flux réels.

    C'est le seul contrôle qui ne dépend d'aucune valeur attendue : si la VAN
    au taux trouvé n'est pas nulle, le taux n'est pas une racine, quel que soit
    le nombre affiché.
    """
    flows, reason = portfolio_cash_flows(transactions())
    assert reason is None
    flows = flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)]
    rate, reason = xirr(flows)
    assert reason is None
    residual = npv(rate, sorted(flows, key=lambda f: f[0]))
    assert abs(residual) < 1e-9


def test_the_real_book_yields_forty_seven_point_seven_percent():
    """47,70 % sur 171 jours — et non les 30,83 % de la Phase 0.

    L'écart n'est pas une correction de méthode : ce sont onze transactions de
    plus, dont l'achat de TMDX à +26,1 % en seize jours.
    """
    flows, _ = portfolio_cash_flows(transactions())
    payload = build_payload(
        flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)],
        valuation_date=VALUATION_DATE,
    )
    assert round(payload["xirr"] * 100, 2) == 47.70
    assert payload["xirr_window_days"] == 171
    assert payload["xirr_first_cash_flow"] == "2026-03-03"
    assert payload["xirr_cash_flows"] == 22
    assert payload["xirr_day_count"] == DAY_COUNT_CONVENTION
    assert payload["xirr_unavailable_reason"] is None


def test_xirr_and_total_pnl_pct_are_not_the_same_question():
    """47,70 % contre 17,33 % : un facteur 2,75, et les deux sont justes.

    `total_pnl_pct` traite un euro de mars comme un euro d'août. C'est
    exactement ce que XIRR refuse de faire. Servir l'un À LA PLACE de l'autre
    serait le vrai défaut ; le test verrouille qu'ils diffèrent, pas qu'ils se
    rejoignent.
    """
    flows, _ = portfolio_cash_flows(transactions())
    rate, _ = xirr(flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)])
    total_pnl_pct = 32.22212045153779 / 185.93937180426474
    assert round(total_pnl_pct * 100, 2) == 17.33
    assert round(rate / total_pnl_pct, 2) == 2.75


# --- Le périmètre des flux : là où le chiffre se gagne ou se perd ------------


def test_deposits_are_excluded_and_it_changes_the_answer():
    """5 versements, 180,71 € écartés — et le XIRR n'est pas le même.

    Un versement alimente le compte ; il n'achète rien. Le compter comme flux
    sortant ferait porter au rendement des TITRES l'argent qui n'a pas encore
    été placé. Le test mesure l'écart plutôt que d'affirmer la règle : compter
    les versements ferait tomber le taux de 47,70 % à un chiffre bien plus bas,
    pour une raison qui n'est pas une décision d'investissement.
    """
    txs = transactions()
    flows, _ = portfolio_cash_flows(txs)
    assert len(flows) == 21
    assert len([t for t in txs if t["transaction_type"] == "DEPOSIT"]) == 5

    # La variante fautive, calculée ici pour être comparée et jamais servie.
    with_deposits = list(flows)
    for t in txs:
        if t["transaction_type"] == "DEPOSIT":
            with_deposits.append(
                (
                    date.fromisoformat(t["date"]),
                    -t["net_cash_flow"] * (t["fx_rate_to_eur"] or 1.0),
                )
            )
    good, _ = xirr(flows + [(VALUATION_DATE, CURRENT_VALUE_EUR)])
    bad, _ = xirr(with_deposits + [(VALUATION_DATE, CURRENT_VALUE_EUR)])
    assert round(good * 100, 2) == 47.70
    # Nettement plus bas, sans qu'aucune décision de placement n'ait changé.
    assert bad < good - 0.20


def test_the_amount_is_rebuilt_and_never_read_from_net_cash_flow():
    """Quatre transactions réelles portent `net_cash_flow: null`.

    #16 (TMDX), #18 (VOXR), #21 et #22 (les deux ventes VOXR). Lire la colonne
    ferait disparaître quatre flux du calcul, dont l'achat de la plus grosse
    ligne du portefeuille — et le XIRR resterait un nombre d'apparence normale.
    """
    txs = transactions()
    nulls = [t["id"] for t in txs if t.get("net_cash_flow") is None]
    assert sorted(nulls) == [16, 18, 21, 22]

    flows, _ = portfolio_cash_flows(txs)
    by_date = {}
    for when, amount in flows:
        by_date.setdefault(when, []).append(amount)
    # L'achat TMDX du 2026-08-05 : 0,9975679 x 74,01 + 1,15 = 74,98 USD.
    tmdx = [a for a in by_date[date(2026, 8, 5)] if a < 0]
    assert len(tmdx) == 1
    assert round(-tmdx[0] / 0.8671200696457407, 2) == 74.98


def test_fees_are_inside_the_flows():
    """Les frais ont quitté la poche : un XIRR hors frais mesure un placement
    que personne n'a fait.

    Contrôle direct sur l'achat AIXA du 2026-03-10 : 16,00 € de brut, 1,00 € de
    frais, donc un flux de -17,00 € et pas de -16,00 €.
    """
    flows, _ = portfolio_cash_flows(transactions())
    aixa = [a for when, a in flows if when == date(2026, 3, 10)]
    assert len(aixa) == 1
    assert round(aixa[0], 2) == -17.00


def test_an_unknown_fx_rate_kills_the_block_instead_of_dropping_a_flow():
    """Un flux non convertible ne s'omet pas : tout le bloc devient `null`.

    L'omettre rendrait un XIRR calculé sur un portefeuille amputé — plus haut
    ou plus bas que le vrai selon le signe du flux manquant, et rien ne le
    dirait. C'est la doctrine `null ≠ 0` appliquée à un périmètre.
    """
    broken = [dict(t) for t in transactions()]
    for t in broken:
        if t["id"] == 16:
            t["fx_rate_to_eur"] = None
    flows, reason = portfolio_cash_flows(broken)
    assert flows == []
    assert reason == "fx_unknown"


def test_a_deposit_without_fx_does_not_kill_the_block():
    """Un versement est écarté AVANT le contrôle de change.

    Sinon un `DEPOSIT` mal renseigné annulerait un XIRR auquel il ne participe
    même pas — une panne qui vient d'une ligne hors périmètre est la plus
    difficile à diagnostiquer.
    """
    broken = [dict(t) for t in transactions()]
    for t in broken:
        if t["transaction_type"] == "DEPOSIT":
            t["fx_rate_to_eur"] = None
    flows, reason = portfolio_cash_flows(broken)
    assert reason is None
    assert len(flows) == 21


# --- Ce que le module REFUSE de dire ----------------------------------------


def test_no_cash_flow_is_a_reason_and_not_a_zero():
    rate, reason = xirr([])
    assert rate is None
    assert reason == REASON_NO_CASH_FLOW


def test_only_purchases_has_no_root_and_says_so():
    """Acheter sans jamais rien récupérer : pas de changement de signe.

    Sans le test `npv(bas) * npv(haut) > 0`, la bissection convergerait vers
    une borne et la servirait comme une solution — un -99,99 % d'apparence
    sérieuse.
    """
    rate, reason = xirr(
        [(date(2026, 1, 1), -100.0), (date(2026, 3, 1), -50.0)]
    )
    assert rate is None
    assert reason == REASON_NO_SIGN_CHANGE


def test_everything_on_one_day_has_no_annualised_rate():
    """Durée d'exposition nulle : le taux annualisé n'existe pas.

    Ce n'est pas 0 %, c'est indéfini — et la distinction est la raison d'être
    du champ `xirr_unavailable_reason`.
    """
    rate, reason = xirr(
        [(date(2026, 5, 5), -100.0), (date(2026, 5, 5), 120.0)]
    )
    assert rate is None
    assert reason == REASON_SINGLE_DATE


def test_a_total_loss_is_a_negative_rate_and_not_a_refusal():
    """Contrôle positif du refus précédent : une perte se CALCULE.

    100 € placés, 1 € récupéré un an plus tard -> -99 %. Le module ne refuse
    pas les mauvaises nouvelles, il refuse les questions sans réponse.
    """
    rate, reason = xirr([(date(2025, 1, 1), -100.0), (date(2026, 1, 1), 1.0)])
    assert reason is None
    assert round(rate, 4) == -0.99


# --- Le payload de `/summary`, bout en bout ---------------------------------


class _FakeYFinance:
    def __init__(self, prices: dict[str, float]) -> None:
        self._prices = prices

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        if symbol == "CRWD":
            return {"2026-07-02 00:00:00-04:00": 4.0}
        return {}

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        """Détachements RÉELS servis par yfinance sur la fenêtre du
        portefeuille. Un double sans cette méthode ferait servir
        `dividends_native: null` partout, et les totaux EUR tomberaient pour
        une raison sans rapport avec ce que ces tests vérifient."""
        return dict(_REAL_DIVIDENDS.get(symbol, {}))

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        if symbol not in self._prices:
            raise RuntimeError(f"pas de cotation pour {symbol}")
        return {
            "regularMarketPrice": self._prices[symbol],
            "regularMarketTime": 1787515202,
            "marketState": "CLOSED",
        }


# Calendrier de détachements réellement servi par yfinance pour ces symboles.
# Seules les dates postérieures au 2026-01-01 sont conservées : les tests ne
# regardent que la fenêtre du portefeuille, et un historique complet (154
# lignes sur EOG) noierait la fixture.
_REAL_DIVIDENDS: dict[str, dict[str, float]] = {
    "RIO": {"2026-03-06 00:00:00-05:00": 2.54, "2026-08-14 00:00:00-04:00": 2.11},
    "EOG": {
        "2026-01-16 00:00:00-05:00": 1.02,
        "2026-04-16 00:00:00-04:00": 1.02,
        "2026-07-17 00:00:00-04:00": 1.02,
    },
    "AIXA.DE": {"2026-05-14 00:00:00+02:00": 0.15},
    "VOXR": {"2026-03-31 00:00:00-04:00": 0.015, "2026-06-30 00:00:00-04:00": 0.015},
    "NVO": {"2026-03-30 00:00:00-04:00": 1.275, "2026-08-17 00:00:00-04:00": 0.579},
    # CRWD et TMDX n'ont JAMAIS versé de dividende : le dict vide est une
    # information, pas une lacune de la fixture.
    "CRWD": {},
    "TMDX": {},
}


class _FakeFX:
    async def get_eurusd_snapshot(self) -> dict[str, Any]:
        return {"rate": 1.167815, "as_of": "2026-08-21T21:29:29+00:00"}

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return 1.0 / eurusd if eurusd else None


class _FakeDB:
    def __init__(self, txs: list[dict[str, Any]]) -> None:
        self._txs = txs

    async def execute(self, _stmt: Any) -> "_FakeDB":
        return self

    def scalars(self) -> "_FakeDB":
        return self

    def all(self) -> list[Any]:
        return [_Row(tx) for tx in self._txs]


class _Row:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


_PROD_PRICES = {"RIO": 105.30, "AIXA.DE": 37.69, "EOG": 153.05, "TMDX": 94.77}


def _summary(txs: list[dict[str, Any]] | None = None, prices=None) -> dict[str, Any]:
    service = PortfolioService(
        cache=None,
        fx=_FakeFX(),
        yfinance=_FakeYFinance(_PROD_PRICES if prices is None else prices),
    )
    return run(
        service.get_portfolio_summary(
            _FakeDB(transactions() if txs is None else txs),
            valuation_date=VALUATION_DATE,
        )
    )


def test_the_summary_serves_the_xirr_with_its_window():
    """Le taux ne part jamais seul : la fenêtre voyage avec lui.

    Sur 171 jours, l'annualisation extrapole un demi-exercice sur douze mois.
    Un 47,70 % servi sans `xirr_window_days` serait spectaculaire et fragile.
    """
    totals = _summary()["totals"]
    assert round(totals["xirr"] * 100, 2) == 47.70
    assert totals["xirr_window_days"] == 171
    assert totals["xirr_valuation_date"] == "2026-08-21"
    assert totals["xirr_cash_flows"] == 22
    assert "171 jours" in totals["xirr_annualisation_caveat"]
    # `total_pnl_pct` RESTE : deux questions, deux champs.
    assert round(totals["total_pnl_pct"] * 100, 2) == 17.33


def test_the_terminal_flow_is_the_total_the_payload_already_serves():
    """La valeur finale du XIRR est `totals.current_value_eur`, pas un total
    recalculé à côté.

    Deux totaux calculés séparément divergeraient le jour où l'un change de
    règle de valorisation — et le XIRR le masquerait, puisqu'il n'expose que
    son taux.
    """
    payload = _summary()
    flows, _ = portfolio_cash_flows(transactions())
    rate, _ = xirr(flows + [(VALUATION_DATE, payload["totals"]["current_value_eur"])])
    assert abs(rate - payload["totals"]["xirr"]) < 1e-12


def test_an_empty_portfolio_serves_null_with_a_reason():
    """Portefeuille vide : `xirr: null`, `reason: no_cash_flow`. Jamais 0 %."""
    totals = _summary(txs=[])["totals"]
    assert totals["xirr"] is None
    assert totals["xirr_unavailable_reason"] == REASON_NO_CASH_FLOW


def test_open_lines_with_no_price_refuse_rather_than_ignore_them():
    """Des positions ouvertes mais aucune valorisée : `no_valuation`.

    Calculer sans le flux terminal rendrait le XIRR des seuls ordres bouclés —
    un chiffre plausible qui traite les lignes encore détenues comme si elles
    ne valaient rien. C'est le refus le plus important du bloc.
    """
    totals = _summary(prices={})["totals"]
    assert totals["current_value_eur"] is None
    assert totals["xirr"] is None
    assert totals["xirr_unavailable_reason"] == REASON_NO_VALUATION


def test_a_fully_closed_portfolio_still_has_a_rate():
    """Contrôle positif du refus ci-dessus : plus aucune ligne ouverte, mais un
    XIRR calculable.

    `current_value_eur` vaut `null` dans les deux cas ; ce qui les distingue
    est la présence de positions ouvertes, pas le total. Sans cette distinction
    un portefeuille intégralement soldé — le cas normal après une sortie —
    perdrait son rendement.
    """
    txs = [
        {
            "id": 1,
            "date": "2026-01-05",
            "transaction_type": "BUY",
            "ticker": "EOG",
            "quantity": 1.0,
            "unit_price": 100.0,
            "currency": "EUR",
            "fees": 0.0,
            "fx_rate_to_eur": 1.0,
        },
        {
            "id": 2,
            "date": "2026-07-05",
            "transaction_type": "SELL",
            "ticker": "EOG",
            "quantity": 1.0,
            "unit_price": 120.0,
            "currency": "EUR",
            "fees": 0.0,
            "fx_rate_to_eur": 1.0,
        },
    ]
    totals = _summary(txs=txs, prices={})["totals"]
    assert totals["current_value_eur"] is None
    assert totals["xirr_unavailable_reason"] is None
    assert totals["xirr"] > 0.4


def test_the_shape_version_keeps_moving_with_the_shape():
    assert _summary()["shape_version"] == "v7"
