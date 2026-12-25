"""Solde de liquidités — L'ÉTAT DE 2026-08-22, gardé comme mesure d'archive.

**Ce fichier ne décrit plus le comportement courant.** Il mesure une fixture
DATÉE — les 26 transactions du 2026-08-22 — à une époque où les retraits
n'avaient aucun type et où `cash_eur` était servi `null` par construction.

Il est conservé, et pas par nostalgie : ces chiffres sont ceux que citent
`docs/phase0/retrait-multidevise.md` et les commentaires du module. Les
supprimer rendrait ces renvois invérifiables. Le comportement SERVI, lui, est
vérifié par `tests/test_portfolio_cash_served.py` sur les 46 transactions
rapprochées avec le relevé.

Ce qui a changé depuis, et que ce fichier ne teste donc plus : la garde
`UNREPRESENTABLE_MOVEMENTS` a été SUPPRIMÉE (pas vidée), les retraits sont
soustraits des poches, et `cash_eur` est servi. Cf. `docs/cash-served.md`.

Le test qui compte ici reste
`test_a_withdrawal_type_would_move_the_number_the_WRONG_WAY` : il chiffre
pourquoi la PR #84 a livré un retrait INERTE, et donc pourquoi cette PR-ci
n'était pas faisable avant le rapprochement du relevé.

Le §13.7 mesurait **−144,77 €** faute de tout versement saisi, et concluait :
servir `null` avec sa raison, jamais un négatif. Cinq versements ont été saisis
depuis, et à cette date le solde restait faux — **plus mal qu'avant**.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

from app.services.portfolio_cash import (
    REASON_FX_UNKNOWN,
    REASON_NEGATIVE,
    compute_cash,
)
from app.services.portfolio_service import PortfolioService

FIXTURE = (
    Path(__file__).parent / "fixtures" / "portfolio" / "transactions_2026_08_22.json"
)
AS_OF = date(2026, 8, 21)

# Relevé Revolut réel au 2026-08-22, communiqué par Daoudi.
REVOLUT_BALANCE_USD = 115.91
# Spot yfinance servi par la production le même jour.
SPOT_EURUSD = 1.167815

# Les deux retraits réels du 2026-07-16, qu'aucun type de transaction ne sait
# porter aujourd'hui. Le second est converti au change du jour (1,14666).
WITHDRAWALS_EUR = (-18.83, -33.70)


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def transactions() -> list[dict[str, Any]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


# --- Le calcul, et ce qu'il vaut contre le réel ------------------------------


def test_the_computed_balance_is_negative_nine_euros():
    """Les composantes, à comparer une par une avec un relevé."""
    out = compute_cash(transactions())
    diag = out["cash_diagnostics"]
    assert diag["deposits_count"] == 5
    assert round(diag["deposits_eur"], 2) == 180.71
    assert round(diag["purchases_eur"], 2) == 335.92
    assert round(diag["sales_eur"], 2) == 144.99
    assert round(diag["dividends_eur"], 2) == 1.03
    assert round(diag["computed_eur"], 2) == -9.18


def test_the_gap_with_the_real_balance_is_half_the_portfolio():
    """−9,18 € calculés contre +99,25 € réels : **108,43 € d'écart**.

    Sur un portefeuille de 217 €, l'erreur vaut la moitié de l'encours. C'est
    le chiffre qui justifie le `null` — pas la doctrine, la mesure.
    """
    computed = compute_cash(transactions())["cash_diagnostics"]["computed_eur"]
    real_eur = REVOLUT_BALANCE_USD / SPOT_EURUSD
    assert round(real_eur, 2) == 99.25
    gap = computed - real_eur
    assert round(gap, 2) == -108.43
    # L'écart dépasse en valeur absolue le solde réel lui-même.
    assert abs(gap) > real_eur


def test_a_withdrawal_type_would_move_the_number_the_WRONG_WAY():
    """La question posée, chiffrée : **oui nécessaire, non suffisant**.

    Les retraits sont des SORTIES. Les représenter ferait passer le solde
    calculé de −9,18 € à −61,71 €, et l'écart avec le réel de −108,43 € à
    −160,96 €. Un type `WITHDRAWAL` est indispensable pour que la base cesse
    de mentir par omission — il ne refermerait rien à lui seul.
    """
    computed = compute_cash(transactions())["cash_diagnostics"]["computed_eur"]
    real_eur = REVOLUT_BALANCE_USD / SPOT_EURUSD

    with_withdrawals = computed + sum(WITHDRAWALS_EUR)
    assert round(sum(WITHDRAWALS_EUR), 2) == -52.53
    assert round(with_withdrawals, 2) == -61.71
    assert round(with_withdrawals - real_eur, 2) == -160.96
    # Le solde s'ÉLOIGNE : l'écart grandit de 52,53 €.
    assert abs(with_withdrawals - real_eur) > abs(computed - real_eur)


def test_the_dominant_missing_term_is_the_currency_conversion():
    """Ce qui manque vraiment : ~219 $ d'entrées non enregistrées.

    Revolut convertit des euros en dollars pour acheter un titre américain, et
    ce mouvement déplace de l'argent d'une poche à l'autre sans qu'aucune
    transaction ne l'enregistre. La poche USD sort à −64,62 $ contre 115,91 $
    réels : **180,53 $ manquants**, plus les 38,65 $ du retrait, soit environ
    **219 $** — davantage que tous les versements saisis.
    """
    pockets = compute_cash(transactions())["cash_diagnostics"]["pockets_native"]
    assert round(pockets["EUR"], 2) == 43.85
    assert round(pockets["USD"], 2) == -64.62

    gap_usd = pockets["USD"] - REVOLUT_BALANCE_USD
    assert round(gap_usd, 2) == -180.53
    missing_inflows_usd = -gap_usd + 38.65  # le retrait USD du 16/07
    assert round(missing_inflows_usd, 2) == 219.18
    # Plus que la totalité des versements USD saisis (118,50 $).
    deposits_usd = sum(
        t["net_cash_flow"]
        for t in transactions()
        if t["transaction_type"] == "DEPOSIT" and t["currency"] == "USD"
    )
    assert round(deposits_usd, 2) == 118.50
    assert missing_inflows_usd > deposits_usd


def test_the_pockets_are_never_converted():
    """Un total qui mélange USD et EUR au spot du jour daterait de MAINTENANT
    des mouvements de mars.

    Les poches sont la forme honnête du même calcul : chacune dans sa devise,
    aucune conversion.
    """
    pockets = compute_cash(transactions())["cash_diagnostics"]["pockets_native"]
    assert set(pockets) == {"EUR", "USD"}
    # Le total EUR n'est PAS la somme des poches converties au spot : il
    # convertit chaque mouvement au taux de SON jour.
    computed = compute_cash(transactions())["cash_diagnostics"]["computed_eur"]
    naive = pockets["EUR"] + pockets["USD"] / SPOT_EURUSD
    assert round(naive, 2) == -11.48
    assert abs(naive - computed) > 2.0


# --- Ce livre DATÉ retombe sur la garde du négatif -------------------------


def test_this_dated_book_is_refused_by_the_NEGATIVE_guard():
    """La garde qui a remplacé l'autre, et qui attrape le même livre.

    `UNREPRESENTABLE_MOVEMENTS` fermait la porte par DÉCLARATION : un tuple
    non vide disait « des mouvements manquent ». Elle a été supprimée quand les
    mouvements ont cessé de manquer.

    Ce livre-ci, lui, manque toujours des mouvements — c'est un extrait au
    2026-08-22, sans aucun retrait ni aucune des entrées USD saisies depuis. Il
    est donc refusé quand même, et par la garde qui MESURE au lieu de
    déclarer : la poche USD est profondément négative, donc le solde l'est, et
    on ne dépense pas des dollars qu'on n'a pas.

    C'est le meilleur argument pour la suppression du tuple : le filet qui
    reste est celui qui prouve quelque chose.
    """
    out = compute_cash(transactions(), usd_to_eur=1.0 / SPOT_EURUSD)
    assert out["cash_eur"] is None
    assert out["cash_unavailable_reason"] == REASON_NEGATIVE
    # Et il n'y a plus de tuple à consulter.
    assert "unrepresentable_movements" not in out["cash_diagnostics"]


def test_a_positive_balance_is_served_only_when_the_gate_is_open():
    """Contrôle positif : sans mouvement manquant et avec un solde positif, le
    chiffre sort.

    Sans ce test, « toujours `null` » serait indiscernable d'un champ mort.
    """
    import app.services.portfolio_cash as module

    txs = [
        {
            "id": 1, "date": "2026-01-05", "transaction_type": "DEPOSIT",
            "ticker": "CASH", "currency": "EUR", "fees": 0.0,
            "net_cash_flow": 500.0, "fx_rate_to_eur": 1.0,
        },
        {
            "id": 2, "date": "2026-01-06", "transaction_type": "BUY",
            "ticker": "EOG", "quantity": 1.0, "unit_price": 100.0,
            "currency": "EUR", "fees": 1.0, "fx_rate_to_eur": 1.0,
        },
    ]
    out = module.compute_cash(txs, usd_to_eur=1.0 / SPOT_EURUSD)
    assert out["cash_unavailable_reason"] is None
    assert round(out["cash_eur"], 2) == 399.00


def test_no_deposit_at_all_is_its_own_reason():
    """La raison du §13.7, conservée : elle redeviendra la bonne sur un
    portefeuille neuf."""
    import app.services.portfolio_cash as module

    txs = [t for t in transactions() if t["transaction_type"] != "DEPOSIT"]
    out = module.compute_cash(txs, usd_to_eur=1.0 / SPOT_EURUSD)
    assert out["cash_eur"] is None
    assert out["cash_unavailable_reason"] == "no_deposit_recorded"
    # Et le chiffre qu'on ne sert pas est bien celui du §13.7, recalculé
    # sur 21 transactions au lieu de 15.
    assert out["cash_diagnostics"]["computed_eur"] < -180.0


def test_an_unknown_fx_rate_nulls_the_diagnostics_too():
    """Le chiffre de diagnostic n'échappe pas à la doctrine.

    Un total EUR amputé d'un mouvement non convertible serait plus PETIT que la
    réalité, et servi dans un champ dont tout le propos est d'être comparé à un
    relevé. Les poches, elles, restent exactes : elles ne convertissent rien.
    """
    import app.services.portfolio_cash as module

    broken = [dict(t) for t in transactions()]
    for t in broken:
        if t["id"] == 16:
            t["fx_rate_to_eur"] = None
    # Le SPOT est retiré, et c'est lui qui gouverne désormais `fx_unknown` :
    # la raison porte sur la conversion du SOLDE, pas sur celle d'une ligne.
    out = module.compute_cash(broken, usd_to_eur=None)
    assert out["cash_unavailable_reason"] == REASON_FX_UNKNOWN
    assert out["cash_diagnostics"]["computed_eur"] is None
    assert out["cash_diagnostics"]["purchases_eur"] is None
    # Les poches survivent : aucune conversion, donc aucun taux nécessaire.
    assert round(out["cash_diagnostics"]["pockets_native"]["USD"], 2) == -64.62


def test_an_empty_book_has_no_balance_and_no_crash():
    import app.services.portfolio_cash as module

    out = module.compute_cash([], usd_to_eur=1.0 / SPOT_EURUSD)
    assert out["cash_eur"] is None
    assert out["cash_unavailable_reason"] == "no_deposit_recorded"
    assert out["cash_diagnostics"]["computed_eur"] == 0.0
    assert out["cash_diagnostics"]["pockets_native"] == {}


# --- Le payload de `/summary` -----------------------------------------------


class _FakeYFinance:
    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        return []  # aucune division autour de l'instant lu (D140)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        return {"2026-07-02 00:00:00-04:00": 4.0} if symbol == "CRWD" else {}

    async def get_dividends(self, symbol: str) -> dict[str, Any]:
        return {}

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        prices = {"RIO": 105.30, "AIXA.DE": 37.69, "EOG": 153.05, "TMDX": 94.77}
        if symbol not in prices:
            raise RuntimeError(f"pas de cotation pour {symbol}")
        return {
            "regularMarketPrice": prices[symbol],
            # 2026-08-21T20:00:02Z — le `regularMarketTime` RÉELLEMENT servi par la
            # production pour la clôture qui porte ces prix. La valeur
            # précédente (1787515202) datait du 2026-08-23, soit deux jours
            # APRÈS la valorisation que ces fixtures annoncent : invisible
            # tant que le XIRR se datait du calendrier, contradictoire dès
            # qu'il se date des prix (§8).
            "regularMarketTime": 1787342402,
            "marketState": "CLOSED",
        }


class _FakeFX:
    async def get_eurusd_snapshot(self) -> dict[str, Any]:
        return {"rate": SPOT_EURUSD, "as_of": "2026-08-21T21:29:29+00:00"}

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

    def mappings(self) -> "_NoUniverseRows":
        """`/summary` lit aussi `universe.sector`, en UNE requête de plus.

        Le double implémente donc les deux chemins de résultat : `.scalars()`
        pour les transactions, `.mappings()` pour les secteurs. Un double qui
        n'a pas les méthodes de ce qu'il remplace ferait passer les tests pour
        une raison sans rapport avec ce qu'ils vérifient — la leçon déjà écrite
        ici même sur `get_dividends`.
        """
        return _NoUniverseRows()

    def all(self) -> list[Any]:
        return [_Row(tx) for tx in self._txs]


class _NoUniverseRows:
    """Aucune ligne d'univers servie : le résumé sort 100 % « inconnu ».

    C'est un état RÉEL et servi, pas une panne du double : un portefeuille dont
    aucune ligne n'est classée obtient `by_sector: {}` et `unknown.pct: 1.0`.
    Le bloc sectoriel lui-même est exercé sur des secteurs réels dans
    `tests/test_sector_exposure.py` ; ici, il doit seulement ne rien casser.
    """

    def all(self) -> list[dict[str, Any]]:
        return []


class _Row:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


def _summary(txs=None) -> dict[str, Any]:
    service = PortfolioService(cache=None, fx=_FakeFX(), yfinance=_FakeYFinance())
    return run(
        service.get_portfolio_summary(
            _FakeDB(transactions() if txs is None else txs), valuation_date=AS_OF
        )
    )


def test_the_summary_serves_null_with_its_reason_and_the_number_beside_it():
    """Sur ce livre daté, `null` reste la bonne réponse — pour une autre raison.

    Le champ ne ment donc pas davantage qu'avant : ce qui a changé est la
    nature de la garde, pas le contrat. `cash_unavailable_reason` a toujours
    existé à côté du solde, et c'est lui que le front doit lire.
    """
    totals = _summary()["totals"]
    assert totals["cash_eur"] is None
    assert totals["cash_unavailable_reason"] == REASON_NEGATIVE
    assert round(totals["cash_diagnostics"]["computed_eur"], 2) == -9.18
    assert totals["cash_diagnostics"]["deposits_count"] == 5
    assert totals["cash_diagnostics"]["withdrawals_count"] == 0


def test_the_cash_never_enters_the_portfolio_totals():
    """Le solde n'est PAS ajouté à `current_value_eur`.

    Un portefeuille valorisé 217,21 € ne devient pas 208,03 € parce qu'un
    calcul annexe rend −9,18 €. Ce sont deux grandeurs distinctes, et les
    additionner ferait entrer un chiffre faux dans le seul total que la page
    affiche en gros.
    """
    totals = _summary()["totals"]
    assert round(totals["current_value_eur"], 2) == 217.21
    assert round(totals["total_pnl_eur"], 2) == 32.22


def test_the_shape_version_moves_with_the_shape():
    # Le numéro sort du NOM du test : il a bougé quatre fois depuis (v9 au §8,
    # v10 quand `cash_eur` est passé de toujours-`null` à servi, v11 quand
    # `totals` a gagné `sector_exposure`, v12 avec `concentration.by_isin`, v13
    # avec les jambes de change dans `cash_diagnostics`), et un nom qui porte
    # une version oblige à renommer à chaque bump.
    assert _summary()["shape_version"] == "v20"
