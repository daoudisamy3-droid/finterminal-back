"""Benchmark DCA flux pour flux — et le renversement que la remesure produit.

**La Phase 0 §13.8 concluait que le portefeuille sous-performe l'indice monde
halal de 7,8 points annualisés.** Sur les 26 transactions, il le SURPERFORME de
11,31 points. Un renversement de dix-neuf points, dû pour l'essentiel à TMDX
(+26,1 % en seize jours sur 37 % du portefeuille) — et pas à un changement de
méthode.

Ce fichier verrouille trois choses :

1. **La méthode** — « flux pour flux », jamais « indice base 100 ». Une courbe
   d'indice ramenée à 100 mesure l'indice ; elle ne dit rien d'un DCA, où
   l'essentiel du résultat vient de QUAND l'argent est entré.
2. **La série de cours** — rendement total, à l'inverse de la courbe de valeur.
   Le XIRR du portefeuille compte déjà ses dividendes ; ignorer ceux du
   benchmark le désavantagerait de 1,50 point, mesuré ici.
3. **Les refus** — un benchmark en pence, un flux sans cours, un portefeuille
   sans flux. Chacun rend une raison, jamais un chiffre plausible.
"""

from __future__ import annotations

import asyncio
import json
from datetime import date
from pathlib import Path
from typing import Any

from app.config_portfolio import BENCHMARK_SUPPORTED_CURRENCIES, PORTFOLIO_BENCHMARK
from app.services.portfolio_benchmark import (
    REASON_MISSING_QUOTE,
    REASON_NO_CASH_FLOW,
    REASON_UNSUPPORTED_CURRENCY,
    build_series,
    compare,
    simulate,
)
from app.services.portfolio_engine import portfolio_cash_flows
from app.services.portfolio_service import PortfolioService
from app.services.xirr import xirr

FIXTURES = Path(__file__).parent / "fixtures" / "portfolio"
# L'ÉTAT RÉEL DE LA TABLE depuis le 2026-08-23 : les quatre `net_cash_flow`
# manquants ont été comblés depuis le relevé, et `portfolio_cash_flows` LIT
# désormais la colonne (§10.13). Le jeu du 08-22, qui porte les quatre trous,
# reste sur le disque et sert le test de repli de `test_portfolio_xirr.py`.
TRANSACTIONS = json.loads(
    (FIXTURES / "transactions_2026_08_23.json").read_text(encoding="utf-8")
)
SERIES = json.loads((FIXTURES / "closes_2026_08_21.json").read_text(encoding="utf-8"))

UNTIL = date(2026, 8, 21)
CURRENT_VALUE_EUR = 217.21106417798978


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def _series(bucket: str, symbol: str = "ISDW.L") -> dict[date, float]:
    return {date.fromisoformat(d): v for d, v in SERIES[bucket][symbol].items()}


def _fx() -> dict[date, float]:
    return {date.fromisoformat(d): v for d, v in SERIES["fx"].items()}


def _flows() -> list[tuple[date, float]]:
    flows, reason, _ = portfolio_cash_flows(TRANSACTIONS)
    assert reason is None
    return flows


# --- Le chiffre, et son renversement ----------------------------------------


def test_the_portfolio_now_beats_the_benchmark_by_eleven_points():
    """+11,29 pt, là où la Phase 0 mesurait −7,8 pt.

    Dix-neuf points de renversement, sur les mêmes 171 jours et la même
    méthode. Ce n'est pas la mesure qui a changé, c'est le portefeuille.
    """
    payload = compare(
        _flows(),
        _series("benchmark_total_return"),
        _fx(),
        portfolio_value_eur=CURRENT_VALUE_EUR,
        symbol="ISDW.L",
        currency="USD",
        name="iShares MSCI World Islamic UCITS ETF USD",
        valuation_date=UNTIL,
    )
    assert round(payload["portfolio"]["xirr"] * 100, 2) == 47.68
    assert round(payload["benchmark"]["xirr"] * 100, 2) == 36.40
    assert round(payload["delta_annualized_pt"], 2) == 11.29
    assert round(payload["benchmark"]["final_value_eur"], 2) == 211.28
    assert round(payload["benchmark"]["units"], 5) == 3.57902
    assert round(payload["delta_value_eur"], 2) == 5.93


def test_the_delta_is_in_points_and_not_a_percentage_of_a_percentage():
    """« 31 % de mieux » sur 36,40 % et 47,68 % serait lisible de trois façons.

    Le point est la seule unité qui n'ait qu'une lecture, et c'est celle que le
    payload sert.
    """
    payload = compare(
        _flows(),
        _series("benchmark_total_return"),
        _fx(),
        portfolio_value_eur=CURRENT_VALUE_EUR,
        symbol="ISDW.L",
        currency="USD",
        name="x",
        valuation_date=UNTIL,
    )
    delta = payload["portfolio"]["xirr"] - payload["benchmark"]["xirr"]
    assert abs(payload["delta_annualized_pt"] - delta * 100) < 1e-9


def test_both_rates_are_computed_on_the_SAME_flows():
    """Ce qui rend les deux taux comparables, vérifié plutôt qu'affirmé.

    Ils ne diffèrent que par la valeur terminale — 217,21 € contre 211,27 €.
    Si l'un des deux tournait sur un jeu de flux différent, l'écart mesurerait
    aussi la différence de flux, et personne ne pourrait la démêler.
    """
    flows = _flows()
    payload = compare(
        flows,
        _series("benchmark_total_return"),
        _fx(),
        portfolio_value_eur=CURRENT_VALUE_EUR,
        symbol="ISDW.L",
        currency="USD",
        name="x",
        valuation_date=UNTIL,
    )
    rebuilt_portfolio, _ = xirr(flows + [(UNTIL, CURRENT_VALUE_EUR)])
    rebuilt_benchmark, _ = xirr(
        flows + [(UNTIL, payload["benchmark"]["final_value_eur"])]
    )
    assert abs(rebuilt_portfolio - payload["portfolio"]["xirr"]) < 1e-12
    assert abs(rebuilt_benchmark - payload["benchmark"]["xirr"]) < 1e-12
    assert payload["cash_flows"] == len(flows) == 21


# --- La série de cours : rendement total, et pourquoi -----------------------


def test_ignoring_the_benchmark_distributions_costs_it_one_and_a_half_points():
    """Le XIRR du portefeuille compte ses dividendes. Celui du benchmark doit.

    Comparer un rendement total à un rendement hors distributions
    désavantagerait le benchmark de 1,50 point — un écart entièrement
    artificiel, du même ordre que la moitié de ce qui les sépare.
    """
    flows = _flows()
    total_return = simulate(
        flows,
        _series("benchmark_total_return"),
        _fx(),
        currency="USD",
        valuation_date=UNTIL,
    )
    raw = simulate(
        flows, _series("benchmark_raw"), _fx(), currency="USD", valuation_date=UNTIL
    )
    tr_rate, _ = xirr(flows + [(UNTIL, total_return["final_value_eur"])])
    raw_rate, _ = xirr(flows + [(UNTIL, raw["final_value_eur"])])
    assert round(tr_rate * 100, 2) == 36.40
    assert round(raw_rate * 100, 2) == 34.90
    assert round((tr_rate - raw_rate) * 100, 2) == 1.50


def test_the_choice_is_the_opposite_of_the_value_curve_and_that_is_deliberate():
    """`portfolio_history` prend la série BRUTE, le benchmark la série TOTALE.

    Ce ne sont pas deux conventions incohérentes, ce sont deux questions : la
    courbe dit ce que la ligne VALAIT, le benchmark ce qu'elle a RAPPORTÉ. Le
    payload nomme laquelle il sert.

    Le test verrouille la DIFFÉRENCE, pas les valeurs : les égaliser « pour la
    cohérence » est le geste que ce chantier redoute, et il casserait l'un des
    deux modules sans qu'aucun chiffre ne devienne visiblement absurde.
    """
    from app.services.portfolio_history import PRICE_SERIES as HISTORY_SERIES
    from app.services.portfolio_benchmark import PRICE_SERIES as BENCHMARK_SERIES

    assert HISTORY_SERIES == "close_split_adjusted_only"
    assert BENCHMARK_SERIES == "close_total_return"
    assert HISTORY_SERIES != BENCHMARK_SERIES


def test_both_modules_carry_the_cross_reference_that_explains_the_opposition():
    """Le commentaire croisé, demandé en revue et verrouillé.

    Un lecteur qui tombe sur `auto_adjust=False` dans un module et sur le
    défaut dans l'autre doit trouver l'explication SUR PLACE, pas dans une PR
    fermée. Chaque module nomme donc l'autre et porte le tableau des deux
    questions.
    """
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "app" / "services"
    history = (root / "portfolio_history.py").read_text(encoding="utf-8")
    benchmark = (root / "portfolio_benchmark.py").read_text(encoding="utf-8")

    assert "portfolio_benchmark.py" in history
    assert "portfolio_history.py" in benchmark
    for text in (history, benchmark):
        assert "Commentaire croisé" in text
        # Les deux mots qui portent l'opposition, dans les deux fichiers.
        assert "VALAIT" in text
        assert "RAPPORTÉ" in text


def test_the_horizon_warning_matches_the_summary_and_is_not_recopied():
    """Même seuil des deux côtés, par IMPORT et non par copie.

    Un avertissement qui se déclencherait à 365 jours dans `/summary` et à 180
    dans `/benchmark` ferait dire à deux payloads du même chantier deux choses
    différentes du même portefeuille.
    """
    from app.services.xirr import HORIZON_WARNING_BELOW_DAYS as XIRR_THRESHOLD
    from app.services.portfolio_benchmark import HORIZON_WARNING_BELOW_DAYS

    assert HORIZON_WARNING_BELOW_DAYS is XIRR_THRESHOLD

    payload = compare(
        _flows(),
        _series("benchmark_total_return"),
        _fx(),
        portfolio_value_eur=CURRENT_VALUE_EUR,
        symbol="ISDW.L",
        currency="USD",
        name="x",
        valuation_date=UNTIL,
    )
    assert payload["annualized"] is True
    assert payload["xirr_window_days"] == 171
    assert payload["horizon_warning"] is True
    assert payload["horizon_warning_below_days"] == 365


def test_the_horizon_warning_applies_to_the_DELTA_and_not_only_to_each_rate():
    """Ce que l'avertissement protège vraiment : l'écart.

    Les deux taux sont annualisés sur la même fenêtre courte, donc l'écart
    l'est aussi. +11,31 pt sur 171 jours n'est pas +11,31 pt sur un exercice —
    et c'est ce delta que le hero du front doit afficher en tête.
    """
    payload = compare(
        _flows(),
        _series("benchmark_total_return"),
        _fx(),
        portfolio_value_eur=CURRENT_VALUE_EUR,
        symbol="ISDW.L",
        currency="USD",
        name="x",
        valuation_date=UNTIL,
    )
    assert round(payload["delta_annualized_pt"], 2) == 11.29
    assert payload["horizon_warning"] is True
    assert payload["xirr_window_days"] < payload["horizon_warning_below_days"]
    # Le caveat correspondant est servi, et il nomme les deux côtés.
    caveats = " ".join(payload["caveats"])
    assert "ANNUALISÉ" in caveats
    assert "des deux côtés" in caveats


def test_the_horizon_warning_falls_on_a_long_enough_window():
    """Contrôle positif : sans lui, `true` serait indiscernable d'une constante."""
    flows = [(date(2024, 1, 2), -1000.0), (date(2024, 6, 3), -500.0)]
    series = {date(2024, 1, 2): 50.0, date(2024, 6, 3): 55.0, date(2026, 1, 2): 70.0}
    fx = {date(2024, 1, 2): 1.1, date(2024, 6, 3): 1.1, date(2026, 1, 2): 1.1}
    payload = compare(
        flows,
        series,
        fx,
        portfolio_value_eur=2000.0,
        symbol="X",
        currency="USD",
        name="x",
        valuation_date=date(2026, 1, 2),
    )
    assert payload["xirr_window_days"] == 731
    assert payload["horizon_warning"] is False
    assert payload["annualized"] is True


def test_the_benchmark_payload_counts_the_amounts_it_replayed():
    """Le même compteur qu'au `/summary`, et retiré des deux côtés en même temps.

    `amounts_reconstructed` a disparu ici comme `xirr_amounts_reconstructed`
    a disparu là-bas (§8) : c'était deux fois le même nombre d'ordres. Le
    garder d'un seul côté aurait recréé, sur le compteur, l'asymétrie de
    nommage que la même PR corrige sur la fenêtre.
    """
    payload, _ = _run_service()
    assert "amounts_reconstructed" not in payload
    # `0` depuis que les quatre trous sont comblés ET que la colonne est lue :
    # aucun des 21 flux ne vient d'une formule.
    assert payload["amounts_without_net_cash_flow"] == 0
    assert payload["cash_flows"] == 21


# --- La méthode : flux pour flux, pas base 100 ------------------------------


def test_an_index_rebased_to_one_hundred_answers_a_different_question():
    """Le contrôle qui montre pourquoi la spécification comptait.

    Sur la fenêtre, ISDW.L progresse de +17,0 % en EUR. Un « benchmark base
    100 » servirait ce chiffre. Le DCA flux pour flux rend 36,40 % annualisés,
    parce que l'argent n'est pas entré au premier jour. Les deux nombres sont
    justes ; un seul répond à la question posée.
    """
    series = _series("benchmark_total_return")
    fx = _fx()
    flows = _flows()
    start = min(when for when, _ in flows)
    first_day = min(d for d in series if d >= start)
    base = series[first_day] / fx[max(d for d in fx if d <= first_day)]
    last = series[max(series)] / fx[max(d for d in fx if d <= UNTIL)]
    index_return = last / base - 1.0
    assert round(index_return * 100, 1) == 17.0

    simulated = simulate(flows, series, fx, currency="USD", valuation_date=UNTIL)
    rate, _ = xirr(flows + [(UNTIL, simulated["final_value_eur"])])
    assert round(rate * 100, 2) == 36.40
    # Deux chiffres qu'aucune règle de trois ne relie.
    assert abs(rate - index_return) > 0.15


def test_a_positive_flow_sells_benchmark_units():
    """Un dividende encaissé correspond à une VENTE de parts du benchmark.

    C'est la simulation symétrique : le portefeuille a sorti cet argent de son
    exposition, le benchmark doit le sortir aussi. Traiter tout flux comme un
    achat gonflerait les parts accumulées.
    """
    flows = [
        (date(2026, 3, 3), -100.0),
        (date(2026, 6, 1), +20.0),
    ]
    series = {date(2026, 3, 3): 50.0, date(2026, 6, 1): 50.0, UNTIL: 50.0}
    fx = {date(2026, 3, 3): 1.0, date(2026, 6, 1): 1.0, UNTIL: 1.0}
    out = simulate(flows, series, fx, currency="USD", valuation_date=UNTIL)
    # 100/50 = 2 parts achetées, 20/50 = 0,4 part vendue.
    assert round(out["units"], 6) == 1.6
    assert round(out["final_value_eur"], 2) == 80.00


# --- Les refus ---------------------------------------------------------------


def test_a_benchmark_quoted_in_pence_is_refused_and_never_converted():
    """`ISWD.L` est le MÊME FONDS qu'`ISDW.L`, coté en pence.

    Le confondre introduirait un facteur ~100 ET un change GBP que le dépôt ne
    câble pas. Le refus est explicite : le seul taux connu est EUR/USD, et
    appliquer celui du dollar à une monnaie qui n'est pas le dollar est
    exactement ce que `CURRENCIES` interdit à la saisie.
    """
    out = simulate(
        _flows(),
        _series("benchmark_total_return"),
        _fx(),
        currency="GBp",
        valuation_date=UNTIL,
    )
    assert out["unavailable_reason"] == REASON_UNSUPPORTED_CURRENCY
    assert out["units"] is None
    assert out["final_value_eur"] is None
    assert BENCHMARK_SUPPORTED_CURRENCIES == ("EUR", "USD")


def test_a_flow_without_a_quote_refuses_the_whole_simulation():
    """Sauter un flux d'achat ferait accumuler MOINS de parts.

    Donc sous-estimer le benchmark, donc surestimer l'avance du portefeuille —
    et rien ne le signalerait dans un résultat par ailleurs normal. Le refus
    est entier.
    """
    series = {date(2026, 8, 1): 60.0}
    out = simulate(
        _flows(), series, _fx(), currency="USD", valuation_date=UNTIL
    )
    assert out["unavailable_reason"] == REASON_MISSING_QUOTE
    assert out["units"] is None


def test_a_closed_venue_on_a_flow_date_carries_the_previous_close():
    """Un ordre passé un jour férié londonien ne perd pas son flux.

    Prendre la dernière clôture connue est ce qu'un ordre réel aurait fait ;
    refuser le flux perdrait un versement. C'est le complément du test
    précédent : on refuse quand il n'y a RIEN avant, pas quand la place est
    simplement fermée ce jour-là.
    """
    flows = [(date(2026, 5, 4), -100.0)]
    series = {date(2026, 5, 1): 50.0, UNTIL: 60.0}
    fx = {date(2026, 5, 1): 1.0, UNTIL: 1.0}
    out = simulate(flows, series, fx, currency="USD", valuation_date=UNTIL)
    assert out["unavailable_reason"] is None
    assert round(out["units"], 6) == 2.0
    assert round(out["final_value_eur"], 2) == 120.00


def test_an_empty_book_has_nothing_to_compare():
    out = simulate([], _series("benchmark_total_return"), _fx(), currency="USD", valuation_date=UNTIL)
    assert out["unavailable_reason"] == REASON_NO_CASH_FLOW


# --- Les trois asymétries, portées par le payload ---------------------------


def test_the_payload_names_the_three_asymmetries_that_favour_the_benchmark():
    """Elles vont TOUTES dans le même sens, et ça change la lecture.

    Le benchmark ne paie aucun frais (le portefeuille, si), ses
    distributions sont réinvesties brutes quand celles du portefeuille sont
    encaissées nettes, et la simulation suppose des flux identiques. Un
    portefeuille qui bat ce benchmark le bat donc MALGRÉ elles.
    """
    payload = compare(
        _flows(),
        _series("benchmark_total_return"),
        _fx(),
        portfolio_value_eur=CURRENT_VALUE_EUR,
        symbol="ISDW.L",
        currency="USD",
        name="x",
        valuation_date=UNTIL,
    )
    caveats = " ".join(payload["caveats"])
    assert "AUCUN frais" in caveats
    assert "BRUTES" in caveats
    assert "hypothèse" in caveats
    assert "ANNUALISÉ" in caveats
    assert payload["method"] == "same_cash_flows_same_dates"


def _pure_caveats(**kwargs: Any) -> list[str]:
    return compare(
        _flows(),
        _series("benchmark_total_return"),
        _fx(),
        portfolio_value_eur=CURRENT_VALUE_EUR,
        symbol="ISDW.L",
        currency="USD",
        name="x",
        valuation_date=UNTIL,
        **kwargs,
    )["caveats"]


def test_the_fee_caveat_quotes_the_totals_it_was_given():
    """D38 : la phrase servait encore les frais d'août trois mois après."""
    first = _pure_caveats(
        fees_eur=13.99, gross_invested_eur=1419.38, fees_pct_of_gross=13.99 / 1419.38
    )[0]
    assert "13,99 € sur 1 419,38 € achetés bruts (0,99 %)" in first
    assert "AUCUN frais" in first


def test_unknown_totals_keep_the_caveat_without_any_figure():
    """Un total inconnu (change manquant) : la réserve reste, sans chiffre."""
    for kwargs in (
        {},
        {"fees_eur": None, "gross_invested_eur": 419.38, "fees_pct_of_gross": None},
        {"fees_eur": 13.99, "gross_invested_eur": None, "fees_pct_of_gross": None},
    ):
        caveats = _pure_caveats(**kwargs)
        assert len(caveats) == 4
        assert "AUCUN frais" in caveats[0]
        assert not any(ch.isdigit() for ch in caveats[0])


def test_the_benchmark_lives_in_config_and_not_in_a_table():
    """Une seconde table non reconstructible pour trois constantes : non.

    Même réponse qu'à la cible d'allocation (item 24), et pour la même raison.
    """
    assert PORTFOLIO_BENCHMARK["symbol"] == "ISDW.L"
    assert PORTFOLIO_BENCHMARK["currency"] == "USD"
    assert "MSCI World Islamic" in PORTFOLIO_BENCHMARK["name"]


# --- Le service, bout en bout ------------------------------------------------


class _FakeYFinance:
    def __init__(self, *, benchmark_fails: bool = False) -> None:
        self.history_calls: list[tuple[str, str, bool]] = []
        self._fails = benchmark_fails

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

    async def get_history(
        self, symbol: str, period: str = "max", interval: str = "1d", *, auto_adjust: bool = True
    ) -> list[dict[str, Any]]:
        self.history_calls.append((symbol, period, auto_adjust))
        if symbol == "ISDW.L":
            if self._fails:
                # Le défaut amont yfinance : `AttributeError`, pas un 404.
                raise AttributeError("'NoneType' object has no attribute 'get'")
            return [
                {"Date": d, "Close": v}
                for d, v in SERIES["benchmark_total_return"]["ISDW.L"].items()
            ]
        key = "AIXA" if symbol == "AIXA.DE" else symbol
        return [{"Date": d, "Close": v} for d, v in SERIES["raw"][key].items()]


class _FakeFX:
    async def get_eurusd_daily_series(self, period: str) -> dict[str, float]:
        return dict(SERIES["fx"])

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


def _run_service(
    txs=None, *, valuation_date: date | None = None, **kwargs: Any
) -> tuple[dict[str, Any], _FakeYFinance]:
    yfinance = _FakeYFinance(**kwargs)
    service = PortfolioService(cache=None, fx=_FakeFX(), yfinance=yfinance)
    payload = run(
        service.get_portfolio_benchmark(
            _FakeDB(TRANSACTIONS if txs is None else txs),
            valuation_date=valuation_date or UNTIL,
        )
    )
    return payload, yfinance


def test_the_service_takes_the_terminal_value_from_the_summary():
    """La valeur du portefeuille est celle que `/summary` sert, pas une copie.

    Deux valorisations calculées séparément divergeraient le jour où l'une
    change de règle, et le benchmark le masquerait : il n'expose qu'un écart.
    """
    payload, _ = _run_service()
    assert round(payload["portfolio"]["final_value_eur"], 2) == 217.21
    assert round(payload["delta_annualized_pt"], 2) == 11.29
    assert payload["benchmark_symbol"] == "ISDW.L"
    assert payload["benchmark_currency"] == "USD"


def test_the_service_quotes_the_fees_of_the_summary():
    """Les mêmes totaux que `/summary`, jamais un second calcul ni un gel.

    Un ordre à frais de plus que le relevé d'août : une chaîne figée ne peut
    pas passer.
    """
    txs = [*TRANSACTIONS, {**TRANSACTIONS[0], "id": 9999, "fees": 7.0}]
    payload, _ = _run_service(txs=txs)
    service = PortfolioService(cache=None, fx=_FakeFX(), yfinance=_FakeYFinance())
    totals = run(
        service.get_portfolio_summary(_FakeDB(txs), valuation_date=UNTIL)
    )["totals"]
    first = payload["caveats"][0]
    for key in ("fees_eur", "gross_invested_eur"):
        assert f"{totals[key]:.2f}".replace(".", ",") + " €" in first
    pct = f"{totals['fees_pct_of_gross_invested'] * 100:.2f}".replace(".", ",")
    assert f"({pct} %)" in first
    assert "11,99" not in first


def test_the_service_asks_the_benchmark_in_total_return():
    """`auto_adjust` laissé au défaut sur le benchmark, forcé à `False` sur les
    lignes du portefeuille. Les deux dans le même appel, deux valeurs
    différentes — le test regarde la porte, pas les chiffres."""
    _, yfinance = _run_service()
    calls = {symbol: auto for symbol, _, auto in yfinance.history_calls}
    assert calls["ISDW.L"] is True
    assert calls.get("EOG") in (None, False)


def test_a_silent_benchmark_symbol_degrades_instead_of_raising():
    """`ISDW.AS` lève `AttributeError` et non un 404 — défaut amont yfinance.

    La sonde attrape `Exception`, jamais un statut, et le payload sert une
    raison plutôt qu'un 503.
    """
    payload, _ = _run_service(benchmark_fails=True)
    assert payload["benchmark"]["xirr"] is None
    assert payload["benchmark"]["xirr_unavailable_reason"] == "no_price_series"
    assert payload["delta_annualized_pt"] is None
    # Le portefeuille, lui, garde son taux : une source muette côté benchmark
    # ne doit pas emporter la moitié qui fonctionne.
    assert round(payload["portfolio"]["xirr"] * 100, 2) == 47.68


def test_a_book_with_no_order_has_nothing_to_compare():
    deposits = [t for t in TRANSACTIONS if t["transaction_type"] == "DEPOSIT"]
    payload, _ = _run_service(txs=deposits)
    assert payload["unavailable_reason"] == "no_cash_flow"
    assert payload["cash_flows"] == 0


# --- §8 : le delta se fige avec les prix, et un seul nom pour la fenêtre -----


def test_the_delta_does_not_move_when_only_the_calendar_moves():
    """Mêmes prix, trois jours calendaires : mêmes taux, même écart.

    Le benchmark est le pire cas du défaut corrigé au §8, parce que les DEUX
    taux glissent et que l'écart glisse avec eux — mesuré +9,1310 pt au 21/08,
    +8,9430 au 23/08, +8,5038 au 28/08, sans qu'aucun cours ne bouge. Un chiffre
    de tête de page qui change parce qu'on l'a regardé plus tard n'est pas une
    mesure.
    """
    seen = [
        _run_service(valuation_date=day)[0]
        for day in (date(2026, 8, 21), date(2026, 8, 23), date(2026, 8, 28))
    ]
    assert {p["valuation_date"] for p in seen} == {"2026-08-21"}
    assert {p["xirr_window_days"] for p in seen} == {171}
    assert {p["portfolio"]["xirr"] for p in seen} == {seen[0]["portfolio"]["xirr"]}
    assert {p["benchmark"]["xirr"] for p in seen} == {seen[0]["benchmark"]["xirr"]}
    assert {p["delta_annualized_pt"] for p in seen} == {seen[0]["delta_annualized_pt"]}
    # Le dernier cours du benchmark ne bouge pas non plus : `_close_at` sert la
    # dernière clôture connue, et la date de valorisation ne la dépasse plus.
    assert {p["benchmark"]["last_price_native"] for p in seen} == {
        seen[0]["benchmark"]["last_price_native"]
    }


def test_both_payloads_name_the_window_the_same_way():
    """Un seul nom, `xirr_window_days`, dans les deux payloads.

    Le préfixe ne pouvait PAS tomber côté `/summary` : le champ y vit dans un
    `totals` plat, aux côtés de `fees_eur`, `dividends_eur` et
    `payment_window_days`. Harmoniser signifiait donc l'adopter côté
    `/benchmark`, pas l'inverse. Le 4e caveat cite ce nom : il était faux dans
    ce payload — le champ s'y appelait `window_days` — il est vrai depuis le §8.
    """
    payload, _ = _run_service()
    assert "window_days" not in payload
    assert "window_days" not in payload["portfolio"]
    assert payload["xirr_window_days"] == payload["portfolio"]["xirr_window_days"] == 171

    cited = "`xirr_window_days`"
    assert any(cited in c for c in payload["caveats"])
    # Le nom cité doit EXISTER dans le payload qui le cite. C'est tout le
    # défaut : un renvoi vers un champ absent envoie chercher au mauvais
    # endroit, et rien ne le signale.
    assert cited.strip("`") in payload


# --- §9 : la SÉRIE, et pas seulement ses bornes -----------------------------
#
# La Phase 0 de la PR 19 front a constaté que v2 ne servait que des scalaires
# terminaux : superposer la courbe du benchmark à celle de `/portfolio/history`
# obligeait le front à rejouer les 21 flux lui-même. Ces tests verrouillent que
# la série est servie, qu'elle tombe sur le MÊME axe que l'autre courbe, et
# qu'elle finit exactement sur le chiffre déjà servi à côté d'elle.


def _run_history(txs=None) -> dict[str, Any]:
    service = PortfolioService(cache=None, fx=_FakeFX(), yfinance=_FakeYFinance())
    return run(
        service.get_portfolio_history(
            _FakeDB(TRANSACTIONS if txs is None else txs), until=UNTIL
        )
    )


def test_the_curve_ends_on_the_value_the_payload_already_served():
    """Dernier point == `final_value_eur`, à 1e-9 près.

    C'est l'invariant qui rend la courbe utilisable : sans lui, la tête de page
    afficherait un écart calculé sur un chiffre et une courbe qui finit sur un
    autre, sans que rien ne dise lequel est le bon. Il tient **par
    construction** — `build_series` et `simulate` partagent `_close_at` — et non
    par recollement, ce qui est pourquoi l'écart mesuré est nul et pas
    seulement petit.
    """
    payload, _ = _run_service()
    final = payload["benchmark"]["final_value_eur"]
    last = payload["points"][-1]
    assert last["date"] == payload["valuation_date"]
    assert abs(last["value_eur"] - final) / abs(final) < 1e-9
    # Mesuré : l'écart est nul au bit près, pas seulement sous le seuil.
    assert last["value_eur"] == final
    assert last["units"] == payload["benchmark"]["units"]


def test_the_curve_rides_the_history_calendar_date_for_date():
    """Le MÊME axe que `/portfolio/history`, pas un axe équivalent.

    Deux courbes destinées à se superposer ne peuvent pas dériver chacune son
    calendrier : une date de plus d'un côté et le lecteur compare deux
    abscisses sans le voir. Le service LIT donc le calendrier de l'autre
    endpoint au lieu de le reconstruire — « mêmes dates » devient une identité.
    """
    payload, _ = _run_service()
    history = _run_history()
    assert [p["date"] for p in payload["points"]] == [
        p["date"] for p in history["points"]
    ]
    assert payload["sessions"] == history["sessions"] == 123
    assert payload["calendar_rule"] == history["calendar_rule"] == "union"


def test_a_closed_london_session_is_marked_carried_forward_not_smoothed():
    """Les jours fériés du LSE portent un cours reporté, et le DISENT.

    Le calendrier est celui du portefeuille : XETRA et le NYSE cotent des jours
    où Londres est fermé. Sans le drapeau, une clôture reportée est
    indiscernable d'une clôture du jour, et la courbe paraît cotée là où elle
    est tirée.

    Les deux courbes reportent des jours DIFFÉRENTS, et c'est le contrôle qui
    montre que les drapeaux ne sont pas recopiés d'un endpoint à l'autre : le
    01/05 est férié pour une place du portefeuille et pas pour Londres ; le
    04/05 est le Early May Bank Holiday britannique, où le portefeuille cote
    encore.
    """
    payload, _ = _run_service()
    carried = [p["date"] for p in payload["points"] if p["carried_forward"]]
    assert payload["carried_forward_points"] == len(carried)
    assert "2026-04-06" in carried  # lundi de Pâques, LSE fermé
    assert "2026-05-04" in carried  # Early May Bank Holiday, LSE fermé
    assert "2026-05-25" in carried  # Spring Bank Holiday, LSE fermé

    history_carried = {p["date"] for p in _run_history()["points"] if p["stale_lines"]}
    assert "2026-05-04" not in history_carried
    assert "2026-05-01" in history_carried and "2026-05-01" not in carried

    # Un point reporté garde une VALEUR : le report est signalé, pas supprimé.
    reported = next(p for p in payload["points"] if p["date"] == "2026-05-04")
    assert reported["value_eur"] is not None


def test_the_units_step_says_a_jump_is_a_contribution_and_not_the_market():
    """`units` par point, parce qu'une courbe de VALEUR saute quand on verse.

    Le 05/08 le portefeuille achète TMDX ; le benchmark simulé achète la même
    somme de parts le même jour, et sa courbe bondit de 182,92 € à 247,78 €.
    Sans le compte de parts, ce bond de 65 € se lirait comme un mouvement de
    marché de +35 % en une séance. Le 06/08 deux ventes le ramènent à 210,54 €,
    et c'est la même mécanique en sens inverse.

    **Le centime de plus sur les trois points vient de §10.13** : lire
    `net_cash_flow` change les montants rejoués, donc les parts achetées, donc
    toute la courbe — de +0,0105 € sur le dernier point en production. La
    courbe se déplace en entier, pas seulement sur les dates des quatre ordres
    concernés : une part achetée un centime de trop se promène jusqu'au bout.
    """
    payload, _ = _run_service()
    by_date = {p["date"]: p for p in payload["points"]}
    before, buy, sell = (by_date[d] for d in ("2026-08-04", "2026-08-05", "2026-08-06"))
    assert buy["units"] > before["units"]  # un flux négatif ACHÈTE des parts
    assert sell["units"] < buy["units"]  # un flux positif en VEND
    assert round(before["value_eur"], 2) == 182.92
    assert round(buy["value_eur"], 2) == 247.78
    assert round(sell["value_eur"], 2) == 210.54
    # Entre le 04 et le 05, le cours ne fait pas +35 % : c'est le versement.
    assert buy["value_eur"] / before["value_eur"] > 1.3


def test_the_dating_fields_are_always_there_even_when_there_is_no_curve():
    """Les champs de datation TOUJOURS présents, courbe vide comprise.

    Un champ qui apparaît et disparaît selon le cas force le consommateur à
    tester sa présence avant de tester sa valeur, et c'est exactement là que
    naissent les `?? 0`. Même règle que `/portfolio/history`, qui porte
    `fx_rule` et `fx_max_staleness_days` à la racine y compris quand il n'a
    rien à tracer.
    """
    payload, _ = _run_service()
    for field in (
        "calendar_rule",
        "fx_rule",
        "fx_source",
        "fx_max_staleness_days",
        "carried_forward_points",
        "sessions",
        "points",
    ):
        assert field in payload, field
    assert payload["fx_rule"] == "backward_lookup"
    assert payload["fx_source"] == "yfinance"
    # `0` est un FAIT mesuré : un taux a servi, et il était du jour même.
    assert payload["fx_max_staleness_days"] == 0

    silent, _ = _run_service(benchmark_fails=True)
    assert silent["points"] == []
    assert silent["carried_forward_points"] == 0
    assert silent["fx_max_staleness_days"] is None
    assert silent["fx_rule"] == "backward_lookup"

    deposits = [t for t in TRANSACTIONS if t["transaction_type"] == "DEPOSIT"]
    empty, _ = _run_service(txs=deposits)
    assert empty["points"] == [] and empty["sessions"] == 0


def test_a_euro_benchmark_reports_a_null_staleness_and_never_zero():
    """`null` et `0` ne disent PAS la même chose, ici comme dans `/history`.

    `0` affirme « un taux a servi, et il était du jour même ». `null` dit
    « aucun taux n'a servi ». Sur un benchmark libellé en euros, aucun point
    n'est converti : servir `0` affirmerait la fraîcheur d'un change qui n'a
    jamais eu lieu.
    """
    closes = _series("benchmark_total_return")
    axis = sorted(closes)[-20:]
    flows = [(axis[0], -100.0)]
    in_euros = build_series(flows, closes, {}, axis, currency="EUR")
    assert in_euros["fx_max_staleness_days"] is None
    assert in_euros["points"][-1]["value_eur"] is not None

    in_dollars = build_series(flows, closes, _fx(), axis, currency="USD")
    assert in_dollars["fx_max_staleness_days"] == 0


def test_the_curve_is_not_capped_the_way_the_value_curve_is():
    """Le report n'est pas borné ici, et c'est une décision, pas un oubli.

    `/portfolio/history` borne à `MAX_CARRY_FORWARD_DAYS` parce qu'une LIGNE
    peut être suspendue des semaines pendant que le reste du portefeuille cote :
    sa dernière clôture reportée produirait une courbe lisse et fausse sur une
    composante, invisible dans la somme. Ici il n'y a qu'une ligne, et c'est le
    même `_close_at` qui décide déjà de `last_price_native` et de
    `final_value_eur`. Borner la courbe en laissant sa valeur terminale non
    bornée ferait diverger le dernier point du chiffre servi juste à côté —
    c'est-à-dire casser l'invariant que ce bloc existe pour tenir.

    Le report reste SIGNALÉ. Mesuré sur la fenêtre réelle : au plus 4 jours,
    donc les deux règles coïncident sur les données du jour ; ce test décrit ce
    qu'elles font quand elles cessent de coïncider.
    """
    quiet = date(2026, 3, 2)
    closes = {quiet: 50.0}
    axis = [quiet, date(2026, 4, 30)]  # 59 jours plus tard, largement au-delà de 10
    out = build_series([(quiet, -100.0)], closes, {}, axis, currency="EUR")
    late = out["points"][-1]
    assert late["value_eur"] == 100.0  # valorisé, pas annulé
    assert late["carried_forward"] is True  # et le report est dit
    assert out["carried_forward_points"] == 1


def test_adding_the_curve_moved_no_figure_of_the_previous_shape():
    """Contrôle négatif : v2 -> v3 est un AJOUT PUR.

    Sept champs entrent, aucun ne sort, et `shape_version` est le seul dont la
    valeur change. Les chiffres relevés ici sont ceux du §8.7 — le contrôle
    négatif de la PR précédente — repris tels quels : si l'un d'eux bougeait,
    la courbe aurait changé ce qu'elle est censée seulement décrire.
    """
    payload, _ = _run_service()
    # v4 (D91) est un ajout pur lui aussi : `session_check` et la datation du
    # dernier cours. Sans cotation de l'indice (le double n'en sert pas), aucun
    # chiffre ci-dessous ne bouge — c'est ce que ce contrôle vérifie encore.
    # v5 (D142) ne change une valeur qu'avec une ligne ouverte non valorisée ;
    # ce livre est valorisé en entier, donc aucun chiffre ne bouge non plus.
    assert payload["shape_version"] == "v6"
    assert payload["xirr_window_days"] == payload["portfolio"]["xirr_window_days"] == 171
    assert payload["valuation_date"] == "2026-08-21"
    assert payload["cash_flows"] == 21
    assert payload["amounts_without_net_cash_flow"] == 0
    assert payload["portfolio"]["xirr"] == 0.4768267696002889
    assert payload["portfolio"]["final_value_eur"] == 217.21106417798978
    assert payload["benchmark"]["xirr"] == 0.36397157395056123
    assert payload["benchmark"]["units"] == 3.579020253739708
    assert payload["benchmark"]["first_price_native"] == 59.021053
    assert payload["benchmark"]["last_price_native"] == 68.940002
    assert payload["benchmark"]["final_value_eur"] == 211.28146448783068
    assert payload["delta_annualized_pt"] == 11.285519564972768
    assert payload["delta_value_eur"] == 5.929599690159108
    assert len(payload["caveats"]) == 4
    assert payload["price_series"] == "close_total_return"


# --- D91 : le portefeuille de vendredi comparé à l'indice de jeudi ------------
#
# Mesuré le 2026-12-05 à 03:54 UTC (`docs/phase0/benchmark-seance.md`) : Yahoo
# servait la ligne du 04/12 d'ISDW.L sans clôture, onze heures après la cloche
# de Londres, alors que le portefeuille était valorisé aux cotations du 04. Le
# benchmark reportait la clôture du 03 (65,26) : écart servi 12,04 €. La
# cotation officielle, 64,23 à 16:35 UTC, est la clôture que la série écrit
# ensuite (4 titres sur 4 dont la ligne était arrêtée, écart 0) : 16,95 €.

FRIDAY = date(2026, 12, 4)
THURSDAY = date(2026, 12, 3)
QUOTE_AFTER_CLOSE = {
    "date": FRIDAY,
    "price": 64.23,
    "priced_at": "2026-12-04T16:35:17Z",
    "source": "official_quote",
}


def _late_index(**kwargs: Any) -> dict[str, Any]:
    return compare(
        [(date(2026, 3, 3), -100.0)],
        {date(2026, 3, 3): 50.0, THURSDAY: 65.26},
        {date(2026, 3, 3): 1.0, FRIDAY: 1.0},
        portfolio_value_eur=140.0,
        symbol="ISDW.L",
        currency="USD",
        name="test",
        valuation_date=FRIDAY,
        calendar=[date(2026, 3, 3), THURSDAY, FRIDAY],
        **kwargs,
    )


def test_a_missing_close_on_a_session_is_named_and_not_hidden():
    """Sans cotation officielle, le report reste, mais il est NOMMÉ retard.

    `carried_forward` seul ne distingue pas un férié de Londres d'une clôture
    que la source n'a pas encore écrite : la réponse du 05/12 portait les deux
    sous le même drapeau (4 fériés et 1 retard sur 5 points).
    """
    out = _late_index(exchange_had_session=True, exchange_calendar="XLON")
    assert out["benchmark"]["last_price_native"] == 65.26
    assert out["benchmark"]["last_price_date"] == "2026-12-03"
    assert out["benchmark"]["last_price_source"] == "daily_series"
    assert out["benchmark"]["last_price_priced_at"] is None
    check = out["session_check"]
    assert check["session"] == "2026-12-04"
    assert check["exchange_calendar"] == "XLON"
    assert check["close_behind"] is True
    assert out["points"][-1]["carried_forward"] is True


def test_a_london_holiday_is_not_a_delay():
    out = _late_index(exchange_had_session=False, exchange_calendar="XLON")
    assert out["session_check"]["close_behind"] is False
    assert out["benchmark"]["last_price_date"] == "2026-12-03"


def test_an_unjudged_session_says_null_and_never_false():
    out = _late_index()
    assert out["session_check"]["close_behind"] is None
    assert out["session_check"]["exchange_had_session"] is None


def test_the_official_quote_after_the_bell_closes_the_session():
    """La cotation datée de la séance remplace le report, et le dit.

    C'est le même prix que celui du côté portefeuille : `/summary` valorise
    chaque ligne par sa cotation officielle du 04 (`price_priced_at`).
    """
    out = _late_index(
        exchange_had_session=True, exchange_calendar="XLON", day_quote=QUOTE_AFTER_CLOSE
    )
    bench = out["benchmark"]
    assert bench["last_price_native"] == 64.23
    assert bench["last_price_date"] == "2026-12-04"
    assert bench["last_price_source"] == "official_quote"
    assert bench["last_price_priced_at"] == "2026-12-04T16:35:17Z"
    assert out["session_check"]["close_behind"] is False
    last = out["points"][-1]
    assert last["carried_forward"] is False
    # L'invariant de la courbe tient avec la cotation : même prix des deux côtés.
    assert last["value_eur"] == bench["final_value_eur"]
    assert bench["final_value_eur"] == bench["units"] * 64.23


def test_the_official_quote_never_overrides_a_written_close():
    closes_with_friday = {date(2026, 3, 3): 50.0, THURSDAY: 65.26, FRIDAY: 64.20}
    out = compare(
        [(date(2026, 3, 3), -100.0)],
        closes_with_friday,
        {},
        portfolio_value_eur=140.0,
        symbol="X",
        currency="EUR",
        name="test",
        valuation_date=FRIDAY,
        day_quote=QUOTE_AFTER_CLOSE,
        exchange_had_session=True,
    )
    assert out["benchmark"]["last_price_native"] == 64.20
    assert out["benchmark"]["last_price_source"] == "daily_series"


def test_a_quote_of_another_day_is_ignored():
    stale = {**QUOTE_AFTER_CLOSE, "date": THURSDAY}
    out = _late_index(exchange_had_session=True, day_quote=stale)
    assert out["benchmark"]["last_price_native"] == 65.26
    assert out["session_check"]["close_behind"] is True


class _LateIndexYFinance(_FakeYFinance):
    """La cotation d'ISDW.L. Le gel du 21/08 n'a PAS la ligne de la séance de
    valorisation (il finit au 20) : c'est déjà le cas D91."""

    def __init__(self, *, quote_time: int | None) -> None:
        super().__init__()
        self._quote_time = quote_time

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        if symbol == "ISDW.L":
            if self._quote_time is None:
                raise RuntimeError("cotation muette")
            return {
                "regularMarketPrice": 69.5,
                "regularMarketTime": self._quote_time,
                "marketState": "CLOSED",
            }
        return await super().get_quote_snapshot(symbol)


def _run_late(quote_time: int | None) -> dict[str, Any]:
    service = PortfolioService(
        cache=None, fx=_FakeFX(), yfinance=_LateIndexYFinance(quote_time=quote_time)
    )
    return run(service.get_portfolio_benchmark(_FakeDB(TRANSACTIONS), valuation_date=UNTIL))


# 2026-08-21 : Londres en heure d'été, clôture publiée XLON 16:30 locale = 15:30 UTC.
AFTER_BELL = 1787326520  # 2026-08-21T15:35:20Z
BEFORE_BELL = 1787322600  # 2026-08-21T14:30:00Z


def test_the_service_closes_the_session_with_the_quote_after_the_bell():
    payload = _run_late(AFTER_BELL)
    assert payload["shape_version"] == "v6"  # D142, livre valorisé : rien ne bouge
    assert payload["benchmark"]["last_price_native"] == 69.5
    assert payload["benchmark"]["last_price_source"] == "official_quote"
    assert payload["benchmark"]["last_price_priced_at"] == "2026-08-21T15:35:20Z"
    assert payload["session_check"]["exchange_calendar"] == "XLON"
    assert payload["session_check"]["close_behind"] is False


def test_the_service_takes_the_session_quote_before_the_bell():
    """D150 : en séance, le portefeuille est au prix du moment, l'indice aussi.

    Mesuré le 2026-12-11 à 15:12 UTC (`docs/phase0/benchmark-en-seance.md`) :
    la clôture de la veille servait 7,78 € d'écart, 13,32 € au même instant.
    La cotation n'est pas une clôture, et son nom le dit.
    """
    payload = _run_late(BEFORE_BELL)
    assert payload["benchmark"]["last_price_native"] == 69.5
    assert payload["benchmark"]["last_price_date"] == "2026-08-21"
    assert payload["benchmark"]["last_price_source"] == "session_quote"
    assert payload["benchmark"]["last_price_priced_at"] == "2026-08-21T14:30:00Z"
    assert payload["session_check"]["close_behind"] is False
    assert payload["points"][-1]["value_eur"] == payload["benchmark"]["final_value_eur"]


def test_the_service_ignores_yesterdays_quote_during_the_session():
    """Avant le premier échange du jour, la cotation date de la veille."""
    payload = _run_late(BEFORE_BELL - 86_400)
    assert payload["benchmark"]["last_price_source"] == "daily_series"
    assert payload["benchmark"]["last_price_date"] == "2026-08-20"
    assert payload["session_check"]["close_behind"] is True


def test_the_service_names_the_delay_when_the_quote_is_silent():
    payload = _run_late(None)
    assert payload["benchmark"]["last_price_date"] == "2026-08-20"
    assert payload["session_check"]["close_behind"] is True
    assert payload["delta_value_eur"] is not None


# --- D142 : une ligne ouverte non valorisée, pas de taux sans valeur finale ---
#
# Mesuré le 2026-12-07 en F103 sur la vraie route : une ligne non valorisée et
# une autre vendue, `/benchmark` servait `portfolio.xirr` à −98,80 % et un écart
# de −111,40 points — le taux des seuls flux, comme si la ligne ne valait rien.
# Sans vente, `no_sign_change` au lieu de la vraie raison.

BUYS_ONLY = [(date(2026, 3, 2), -100.0), (date(2026, 5, 4), -50.0)]
BUY_AND_SALE = [*BUYS_ONLY, (date(2026, 7, 1), 40.0)]
CLOSES_EUR = {
    date(2026, 3, 2): 10.0,
    date(2026, 5, 4): 11.0,
    date(2026, 7, 1): 12.0,
    date(2026, 8, 21): 12.5,
}


def _compare_eur(flows, value, **kwargs: Any) -> dict[str, Any]:
    return compare(
        flows,
        CLOSES_EUR,
        {},
        portfolio_value_eur=value,
        symbol="IDX",
        currency="EUR",
        name="Indice",
        valuation_date=UNTIL,
        **kwargs,
    )


def test_an_unvalued_open_line_with_a_sale_serves_no_rate():
    payload = _compare_eur(
        BUY_AND_SALE, None, portfolio_unavailable_reason="no_valuation"
    )
    assert payload["portfolio"]["xirr"] is None
    assert payload["portfolio"]["xirr_unavailable_reason"] == "no_valuation"
    assert payload["delta_annualized_pt"] is None
    assert payload["delta_value_eur"] is None
    # Le benchmark garde son taux : il ne dépend pas de la ligne manquante.
    assert payload["benchmark"]["xirr"] is not None


def test_an_unvalued_open_line_without_a_sale_names_the_true_reason():
    payload = _compare_eur(BUYS_ONLY, None, portfolio_unavailable_reason="no_valuation")
    assert payload["portfolio"]["xirr"] is None
    assert payload["portfolio"]["xirr_unavailable_reason"] == "no_valuation"


def test_a_fully_sold_book_keeps_its_rate():
    """Le piège : tout vendu, la valeur finale est `null` aussi, et le taux des
    seuls flux est le bon — aucune position ne reste à valoriser."""
    payload = _compare_eur(BUY_AND_SALE + [(date(2026, 8, 1), 130.0)], None)
    assert payload["portfolio"]["xirr"] is not None
    assert payload["portfolio"]["xirr_unavailable_reason"] is None
    assert payload["delta_annualized_pt"] is not None


class _UnpricedLineYFinance(_FakeYFinance):
    """TMDX, ligne ouverte au 21/08, sans cotation."""

    async def get_quote_snapshot(self, symbol: str) -> dict[str, Any]:
        if symbol == "TMDX":
            raise RuntimeError("cotation muette")
        return await super().get_quote_snapshot(symbol)


def test_the_service_refuses_the_rate_when_an_open_line_is_unvalued():
    service = PortfolioService(cache=None, fx=_FakeFX(), yfinance=_UnpricedLineYFinance())
    summary = run(service.get_portfolio_summary(_FakeDB(TRANSACTIONS), valuation_date=UNTIL))
    assert summary["totals"]["unpriced_lines"] >= 1
    payload = run(service.get_portfolio_benchmark(_FakeDB(TRANSACTIONS), valuation_date=UNTIL))
    assert payload["shape_version"] == "v6"
    assert payload["portfolio"]["xirr"] is None
    assert payload["portfolio"]["xirr_unavailable_reason"] == "no_valuation"
    assert payload["delta_annualized_pt"] is None
    # Même raison que le XIRR de `/summary`, jamais une seconde règle.
    assert summary["totals"]["xirr_unavailable_reason"] == "no_valuation"
