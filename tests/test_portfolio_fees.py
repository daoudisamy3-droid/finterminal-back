"""Frais, exposition par devise, concentration — sur les 26 transactions réelles.

Trois agrégats additifs qui ne coûtent aucun appel réseau : tout ce qu'ils
lisent est déjà en base depuis le premier jour. Ce qui les rendait invisibles
n'était pas une donnée manquante, c'était l'absence d'un champ.

**Le test central de ce fichier n'est pas un chiffre, c'est une forme de
moyenne.** Le portefeuille réel porte la transaction #22 — vente de 0,007
action de VOXR pour 0,03 $ de brut contre 1,15 $ de commission, soit
**3 829,50 %** de frais. Elle est réelle : c'est un résidu de position liquidé,
pas une faute de saisie. Un agrégat écrit en moyenne de ratios rendrait
**228,9 %** et serait faux ; le quotient de sommes rend **3,66 %** et est juste.
Les deux sont mesurés ci-dessous, côte à côte, pour que personne ne
« simplifie » l'un en l'autre.

La fixture `transactions_2026_08_22.json` est le dump RÉEL de la base ce
jour-là, servi par `GET /api/v1/portfolio/transactions`. Aucune ligne
synthétique : les cas tordus de ce fichier — un ordre à 0,03 $ de brut, deux
lignes clôturées, cinq versements sans titre — sont ceux du portefeuille, pas
ceux qu'on aurait imaginés.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from app.services.portfolio_engine import compute_fee_summary, compute_positions
from app.services.portfolio_service import (
    PortfolioService,
    compute_concentration,
    compute_currency_exposure,
)

FIXTURE = Path(__file__).parent / "fixtures" / "portfolio" / "transactions_2026_08_22.json"


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def transactions() -> list[dict[str, Any]]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


# --- Les frais, sur les transactions réelles --------------------------------


def test_the_fixture_is_the_real_book_and_carries_the_absurd_order():
    """Garde-fou de la fixture elle-même.

    Si quelqu'un remplace ce dump par un jeu « propre », les tests ci-dessous
    passeraient toujours et ne vérifieraient plus rien de ce pour quoi ils ont
    été écrits. Le test nomme donc ce que la fixture DOIT contenir.
    """
    txs = transactions()
    assert len(txs) == 26
    absurd = next(t for t in txs if t["id"] == 22)
    assert absurd["ticker"] == "VOXR"
    assert absurd["quantity"] == 0.007
    assert absurd["fees"] == 1.15
    gross = absurd["quantity"] * absurd["unit_price"]
    assert round(gross, 5) == 0.03003
    assert round(absurd["fees"] / gross * 100, 2) == 3829.50


def test_the_fee_ratio_is_a_quotient_of_sums_and_not_a_mean_of_ratios():
    """Le point de conception du bloc, mesuré des deux façons.

    228,9 % contre 3,66 % : l'écart n'est pas une imprécision, c'est un ordre
    de 0,03 $ qui pèse autant qu'un ordre de 74 $ dans une moyenne simple.
    """
    txs = transactions()
    summary = compute_fee_summary(txs)

    # La bonne : Σ frais / Σ brut acheté.
    assert round(summary["fees_eur"], 4) == 11.9893
    assert round(summary["gross_invested_eur"], 2) == 327.94
    assert round(summary["fees_pct_of_gross_invested"] * 100, 2) == 3.66

    # La mauvaise, calculée ici pour être comparée et jamais servie.
    ratios = [
        t["fees"] / (t["quantity"] * t["unit_price"])
        for t in txs
        if t["transaction_type"] in ("BUY", "SELL")
    ]
    mean_of_ratios = sum(ratios) / len(ratios)
    assert round(mean_of_ratios * 100, 1) == 228.9
    assert mean_of_ratios > summary["fees_pct_of_gross_invested"] * 60


def test_the_extreme_order_is_named_and_does_not_move_the_aggregate():
    """#22 sort dans `worst_order`, et retirer #22 laisse l'agrégat stable.

    C'est la démonstration en deux temps : l'ordre absurde est visible, et il
    ne déforme pas le chiffre que la page affichera. Son brut vaut 0,03 $ sur
    327,94 € — il ne PEUT pas bouger un quotient de sommes, et c'est
    exactement pour ça que c'est le bon agrégat.
    """
    txs = transactions()
    summary = compute_fee_summary(txs)

    worst = summary["worst_order"]
    assert worst["transaction_id"] == 22
    assert worst["ticker"] == "VOXR"
    assert worst["transaction_type"] == "SELL"
    assert round(worst["ratio"] * 100, 2) == 3829.50
    assert round(worst["gross_native"], 5) == 0.03003

    without = compute_fee_summary([t for t in txs if t["id"] != 22])
    # Le brut ne bouge pas (c'était une vente), seuls les 1,15 $ de frais
    # sortent : 3,66 % -> 3,35 %. Pas 225 points d'écart.
    assert round(without["fees_pct_of_gross_invested"] * 100, 2) == 3.35
    delta = abs(
        without["fees_pct_of_gross_invested"]
        - summary["fees_pct_of_gross_invested"]
    )
    assert delta < 0.004


def test_an_order_with_no_gross_has_no_ratio_and_never_infinity():
    """Brut nul -> `None`. Ni `0`, ni `inf`, ni une exception.

    `0` dirait « aucun frais », `inf` n'est pas sérialisable en JSON, et une
    exception ferait tomber toute la page pour une ligne. Le cas n'existe pas
    dans la base — `quantity` est `gt=0` depuis la PR de validation — mais un
    import Excel ou une restauration à la main peuvent encore le produire.
    """
    summary = compute_fee_summary(
        [
            {
                "id": 1,
                "date": "2026-01-02",
                "transaction_type": "SELL",
                "ticker": "X",
                "quantity": 0.0,
                "unit_price": 0.0,
                "currency": "EUR",
                "fees": 1.15,
            }
        ]
    )
    assert summary["worst_order"] is None
    assert summary["orders"] == 1
    assert summary["orders_with_fees"] == 1
    assert summary["fees_eur"] == 1.15
    # Aucun achat -> aucun brut -> pas de ratio, plutôt qu'une division par zéro.
    assert summary["fees_pct_of_gross_invested"] is None


def test_an_unknown_fx_rate_makes_the_total_null_and_never_smaller():
    """Un taux manquant contamine le total au lieu d'en être retiré.

    C'est le contrat de `weighted_fx_rate`, appliqué aux frais : additionner ce
    qu'on sait convertir rendrait un total plus PETIT que la réalité, et rien
    ne le signalerait — exactement le défaut qu'une ligne sortie des totaux EUR
    produisait avant la PR sur le change silencieux.
    """
    txs = transactions()
    broken = [dict(t) for t in txs]
    for t in broken:
        if t["id"] == 16:  # TMDX, 1,15 $ de frais
            t["fx_rate_to_eur"] = None
    summary = compute_fee_summary(broken)
    assert summary["fees_eur"] is None
    assert summary["fees_pct_of_gross_invested"] is None
    # Le détail par devise, lui, reste exact : il ne convertit rien.
    assert round(summary["fees_by_currency"]["USD"], 2) == 10.43
    assert round(summary["fees_by_currency"]["EUR"], 2) == 3.00


def test_closed_lines_carry_their_fees_too():
    """6,00 € des 11,99 € réels viennent de lignes fermées — la MOITIÉ.

    Les compter seulement sur les lignes ouvertes ferait d'un « coût de
    friction du portefeuille » le coût des seules positions encore détenues —
    c'est-à-dire l'inverse de ce qu'il mesure, puisqu'un aller-retour rapide
    est précisément le cas où la friction domine.
    """
    computed = compute_positions(transactions())
    closed = {p["ticker"]: p for p in computed["closed_positions"]}
    assert set(closed) == {"CRWD", "NVO", "VOXR"}
    total_closed = sum(p["fees_eur"] for p in closed.values())
    assert round(total_closed, 2) == 6.00

    opened = {p["ticker"]: p for p in computed["open_positions"]}
    total_open = sum(p["fees_eur"] for p in opened.values())
    assert round(total_open + total_closed, 4) == 11.9893


def test_deposits_carry_no_fee_into_any_line():
    """Les cinq versements sont écartés AVANT le groupement, frais compris.

    Le ticker conventionnel `CASH` ne doit apparaître nulle part — ni comme
    position, ni comme porteur de frais. Le test le vérifie sur les deux.
    """
    computed = compute_positions(transactions())
    tickers = {p["ticker"] for p in computed["open_positions"]} | {
        p["ticker"] for p in computed["closed_positions"]
    }
    assert "CASH" not in tickers


# --- Devise et concentration ------------------------------------------------


def _line(ticker: str, currency: str, value: float | None) -> dict[str, Any]:
    return {"ticker": ticker, "currency": currency, "current_value_eur": value}


def test_currency_exposure_on_the_real_open_lines():
    """EUR 17,4 % / USD 82,6 %, sur une page entièrement libellée en euros.

    Valeurs de marché servies par la production le 2026-08-21.
    """
    exposure = compute_currency_exposure(
        [
            _line("RIO", "USD", 48.8428714060018),
            _line("AIXA", "EUR", 37.7412776219),
            _line("EOG", "USD", 49.67273158248524),
            _line("TMDX", "USD", 80.95418356760274),
        ]
    )
    assert round(exposure["total_eur"], 2) == 217.21
    assert exposure["unpriced_lines"] == 0
    assert round(exposure["by_currency"]["EUR"]["pct"] * 100, 1) == 17.4
    assert round(exposure["by_currency"]["USD"]["pct"] * 100, 1) == 82.6
    assert round(exposure["by_currency"]["USD"]["value_eur"], 2) == 179.47
    total_pct = sum(c["pct"] for c in exposure["by_currency"].values())
    assert abs(total_pct - 1.0) < 1e-12


def test_an_unpriced_line_leaves_the_denominator_and_is_counted():
    """Le complément honnête du pourcentage, même règle que `weight`.

    Sans le compteur, « USD 100 % » sur trois lignes de quatre se lirait comme
    un portefeuille intégralement en dollars.
    """
    exposure = compute_currency_exposure(
        [_line("EOG", "USD", 50.0), _line("AIXA", "EUR", None)]
    )
    assert exposure["unpriced_lines"] == 1
    assert set(exposure["by_currency"]) == {"USD"}
    assert exposure["by_currency"]["USD"]["pct"] == 1.0


def test_concentration_on_the_real_open_lines():
    """HHI 0,2720 pour 4 lignes — soit 3,68 lignes effectives.

    L'écart entre 4 et 3,68 EST la concentration ; le HHI seul ne se lit pas.
    """
    conc = compute_concentration(
        [
            _line("RIO", "USD", 48.8428714060018),
            _line("AIXA", "EUR", 37.7412776219),
            _line("EOG", "USD", 49.67273158248524),
            _line("TMDX", "USD", 80.95418356760274),
        ]
    )
    assert conc["lines"] == 4
    assert round(conc["hhi"], 4) == 0.2720
    assert conc["equal_weight_hhi"] == 0.25
    assert round(conc["effective_lines"], 2) == 3.68
    assert round(conc["max_weight"] * 100, 1) == 37.3
    # Un portefeuille concentré a un HHI PLUS GRAND que l'équipondération.
    assert conc["hhi"] > conc["equal_weight_hhi"]


def test_an_empty_portfolio_has_no_hhi_rather_than_a_perfect_one():
    """Aucune ligne valorisée -> `null`, jamais `0`.

    Un HHI de 0 se lit « parfaitement diversifié ». Sur zéro ligne, c'est
    l'exact contraire de ce que la réponse doit dire.
    """
    conc = compute_concentration([])
    assert conc["hhi"] is None
    assert conc["effective_lines"] is None
    assert conc["lines"] == 0

    conc = compute_concentration([_line("EOG", "USD", None)])
    assert conc["hhi"] is None
    assert conc["lines"] == 0


def test_a_single_line_is_maximally_concentrated():
    """Contrôle positif : une ligne unique rend HHI = 1 et 1,00 ligne effective."""
    conc = compute_concentration([_line("EOG", "USD", 50.0)])
    assert conc["hhi"] == 1.0
    assert conc["effective_lines"] == 1.0
    assert conc["max_weight"] == 1.0


# --- Le payload complet, bout en bout ---------------------------------------


class _FakeYFinance:
    def __init__(self, prices: dict[str, float]) -> None:
        self._prices = prices

    async def get_split_events(self, symbol: str) -> list[dict[str, Any]]:
        return []  # aucune division autour de l'instant lu (D140)

    async def get_splits(self, symbol: str) -> dict[str, Any]:
        # CRWD 4:1 le 2026-07-02 — le seul split réel du portefeuille, sur une
        # ligne déjà clôturée. Les autres n'en ont aucun depuis leur achat.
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
            # 2026-08-21T20:00:02Z — le `regularMarketTime` RÉELLEMENT servi par la
            # production pour la clôture qui porte ces prix. La valeur
            # précédente (1787515202) datait du 2026-08-23, soit deux jours
            # APRÈS la valorisation que ces fixtures annoncent : invisible
            # tant que le XIRR se datait du calendrier, contradictoire dès
            # qu'il se date des prix (§8).
            "regularMarketTime": 1787342402,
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


# Secteurs RÉELS des quatre symboles de COTATION du livre, relevés dans
# `universe` le 2026-09-14. `AIXA` n'y est pas : c'est `AIXA.DE` qui porte la
# ligne, et `resolve_quote_ticker` fait le pont — exactement comme pour les
# splits et les prix.
_PROD_SECTORS = [
    {"symbol": "RIO", "sector": "Materials"},
    {"symbol": "AIXA.DE", "sector": "Information Technology"},
    {"symbol": "EOG", "sector": "Energy"},
    {"symbol": "TMDX", "sector": "Health Care"},
]


class _FakeDB:
    def __init__(
        self, txs: list[dict[str, Any]], universe: list[dict[str, Any]] | None = None
    ) -> None:
        self._txs = txs
        self._universe = universe or []

    async def execute(self, _stmt: Any) -> "_FakeDB":
        return self

    def scalars(self) -> "_FakeDB":
        return self

    def mappings(self) -> "_UniverseRows":
        """`/summary` lit aussi `universe.sector`, en UNE requête de plus.

        Le double implémente donc les deux chemins de résultat : `.scalars()`
        pour les transactions, `.mappings()` pour les secteurs.
        """
        return _UniverseRows(self._universe)

    def all(self) -> list[Any]:
        return [_Row(tx) for tx in self._txs]


class _UniverseRows:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def all(self) -> list[dict[str, Any]]:
        return list(self._rows)


class _Row:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return dict(self._payload)


# Prix de clôture réellement servis par la production le 2026-08-21.
_PROD_PRICES = {"RIO": 105.30, "AIXA.DE": 37.69, "EOG": 153.05, "TMDX": 94.77}


def _summary() -> dict[str, Any]:
    service = PortfolioService(
        cache=None, fx=_FakeFX(), yfinance=_FakeYFinance(_PROD_PRICES)
    )
    return run(
        service.get_portfolio_summary(_FakeDB(transactions(), _PROD_SECTORS))
    )


def test_the_summary_serves_the_three_aggregates_on_the_real_book():
    """Le payload complet, rejoué sur les 26 lignes et les prix de la prod."""
    payload = _summary()
    totals = payload["totals"]

    assert round(totals["fees_eur"], 4) == 11.9893
    assert round(totals["gross_invested_eur"], 2) == 327.94
    assert round(totals["fees_pct_of_gross_invested"] * 100, 2) == 3.66
    assert totals["orders"] == 17
    assert totals["orders_with_fees"] == 12
    assert totals["fees_worst_order"]["transaction_id"] == 22

    assert round(totals["currency_exposure"]["by_currency"]["USD"]["pct"] * 100, 1) == 82.6
    assert round(totals["concentration"]["hhi"], 4) == 0.2720
    assert round(totals["concentration"]["effective_lines"], 2) == 3.68

    # 43,9 % du résultat part en frais — l'ordre de grandeur qui justifie le
    # bloc entier. C'était 37,2 % jusqu'à D131 : les frais de TOUTES les lignes
    # y étaient divisés par le résultat des seules OUVERTES. Les pertes des
    # lignes vendues entrent maintenant au dénominateur, donc la part monte.
    assert round(totals["fees_pct_of_total_pnl"] * 100, 1) == 43.9
    assert totals["fees_pct_of_total_pnl"] == totals["fees_eur"] / totals["all_lines"]["pnl_eur"]


def test_fees_split_between_the_currencies_they_were_paid_in():
    """10,43 $ et 3,00 € : le détail par devise ne convertit rien.

    C'est ce qui permet de vérifier le total EUR à la main, et de voir qu'un
    courtier facture 1,00 € sur XETRA contre ~1,16 $ sur les places US.
    """
    totals = _summary()["totals"]
    assert round(totals["fees_by_currency"]["USD"], 2) == 10.43
    assert round(totals["fees_by_currency"]["EUR"], 2) == 3.00


def test_the_line_ratio_is_the_line_and_not_the_portfolio():
    """Par ligne, `fees_pct_of_gross` divise les frais de la ligne par son brut.

    AIXA — trois ordres de 16,00 €, 10,99 € et 4,50 €, 1,00 € de frais
    chacun — sort à **9,53 %**, soit près du triple de la moyenne du
    portefeuille. C'est le chiffre qui dit qu'un DCA en petits montants paie sa
    friction là, et pas ailleurs.
    """
    payload = _summary()
    aixa = next(p for p in payload["open_positions"] if p["ticker"] == "AIXA")
    assert round(aixa["fees_native"], 2) == 3.00
    assert round(aixa["gross_invested_native"], 2) == 31.49
    assert round(aixa["fees_pct_of_gross"] * 100, 2) == 9.53
    assert aixa["fees_pct_of_gross"] > payload["totals"]["fees_pct_of_gross_invested"]


def test_the_weight_denominator_is_shared_with_the_concentration():
    """Concentration et poids par ligne lisent le MÊME total.

    Deux totaux calculés séparément divergeraient le jour où l'un change de
    règle, et rien ne le dirait : le HHI est un carré, il masque un écart de
    dénominateur au lieu de l'amplifier.
    """
    payload = _summary()
    weights = sorted(
        p["weight"] for p in payload["open_positions"] if p["weight"] is not None
    )
    hhi_from_weights = sum(w * w for w in weights)
    assert abs(hhi_from_weights - payload["totals"]["concentration"]["hhi"]) < 1e-12
    assert abs(max(weights) - payload["totals"]["concentration"]["max_weight"]) < 1e-12


def test_the_shape_version_moved_because_the_shape_did():
    """Bump DOCUMENTAIRE, et il faut savoir que c'en est un.

    `SUMMARY_SHAPE_VERSION` n'entre dans aucune clé de cache et `/summary` est
    reconstruit à chaque appel. Le bump existe pour que deux payloads de formes
    différentes ne portent pas le même numéro — pas pour protéger quoi que ce
    soit.
    """
    # v5 quand ce fichier est né ; le bloc C la fait avancer PR par PR, et
    # c'est le propos du bump : deux formes différentes ne portent pas le même
    # numéro. Le test suit, il ne fige pas — v13 depuis que `cash_diagnostics`
    # porte les jambes de change (D65-2a).
    assert _summary()["shape_version"] == "v21"


def test_the_sector_exposure_rides_the_same_payload_as_the_two_others():
    """Le QUATRIÈME agrégat, bout en bout, sur les prix réels du 2026-08-21.

    Les trois autres se calculent sur ce que le payload a déjà en main ; celui-ci
    a coûté une requête sur `universe`, et ce test est ce qui prouve qu'elle est
    branchée — pas seulement que la fonction calcule juste.

    **Le point qui ne se voit qu'ici** : la ligne `AIXA` obtient son secteur
    alors qu'`AIXA` n'existe pas dans `universe`. C'est `resolve_quote_ticker`
    qui l'y mène, dans le service, et non l'appelant. Une part `unknown` à
    zéro sur quatre lignes est donc un résultat, pas une coïncidence.
    """
    exposure = _summary()["totals"]["sector_exposure"]

    assert exposure["basis"] == "current_value_eur"
    assert exposure["taxonomy"] == "gics_sector_level_1"
    assert round(exposure["total_eur"], 2) == 217.21
    assert exposure["unpriced_lines"] == 0

    by_sector = exposure["by_sector"]
    assert set(by_sector) == {
        "Energy",
        "Health Care",
        "Information Technology",
        "Materials",
    }
    assert all(part["lines"] == 1 for part in by_sector.values())
    assert round(by_sector["Health Care"]["pct"] * 100, 2) == 37.27
    assert round(by_sector["Energy"]["pct"] * 100, 2) == 22.87
    assert round(by_sector["Materials"]["pct"] * 100, 2) == 22.49
    assert round(by_sector["Information Technology"]["pct"] * 100, 2) == 17.38

    # `AIXA` -> `AIXA.DE` : rien d'inconnu, et la somme fait 1.
    assert exposure["unknown"]["pct"] == 0.0
    assert exposure["unknown"]["tickers"] == []
    total = sum(p["pct"] for p in by_sector.values()) + exposure["unknown"]["pct"]
    assert abs(total - 1.0) < 1e-12


def test_the_three_axes_share_a_denominator_and_never_add_up():
    """Devise, ligne, secteur : trois découpages du MÊME euro.

    Les additionner n'aurait aucun sens, et le seul invariant qui les relie est
    leur base — `current_value_eur`. S'ils divergeaient, deux camemberts de la
    même page seraient construits sur deux portefeuilles différents.
    """
    totals = _summary()["totals"]
    bases = {
        totals["currency_exposure"]["basis"],
        totals["concentration"]["basis"],
        totals["sector_exposure"]["basis"],
    }
    assert bases == {"current_value_eur"}
    assert (
        round(totals["currency_exposure"]["total_eur"], 6)
        == round(totals["sector_exposure"]["total_eur"], 6)
    )
    assert (
        totals["concentration"]["lines"]
        == sum(p["lines"] for p in totals["sector_exposure"]["by_sector"].values())
        + totals["sector_exposure"]["unknown"]["lines"]
    )
