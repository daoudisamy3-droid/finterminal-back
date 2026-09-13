"""La courbe comparative — hors réseau, sur fixtures RÉELLES.

Les séries sont celles que yfinance a servies le 2026-09-13, extraites par
`python -m scripts.extract_watchlist_fixtures`. **Rien n'a été écrit dans la
base de production pour les obtenir.**

| série | séances | fenêtre | ce qu'elle exerce |
|---|---:|---|---|
| `^GSPC` | 251 | 2025-09-12 → 2026-09-11 | la référence, base des autres |
| `EOG` | 251 | même fenêtre | une courbe complète |
| `AIXA.DE` | 253 | 2025-09-11 → | une place non US : **2 séances de plus**, donc l'UNION |
| `BHAV` | 103 | 2026-04-16 → | **une série partielle**, base plus tardive |
| `BCTXL` | 1 | 2026-09-11 | le cas limite : une seule séance |
"""

from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from app.services import watchlist_chart as C
from app.services.portfolio_history import MAX_CARRY_FORWARD_DAYS
from app.services.watchlist import load_series, parse_closes

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "watchlist"
INDEX = "^GSPC"


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


def rows_of(symbol: str) -> list[dict[str, Any]]:
    name = f"closes_{symbol.replace('.', '_').replace('^', '')}.json"
    payload = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    assert payload["auto_adjust"] is False
    return payload["rows"]


def closes_of(symbol: str) -> list[tuple[date, float]]:
    return parse_closes(rows_of(symbol))


class _FixtureYFinance:
    """Double de TRANSPORT : rend les séries RÉELLES, compte les appels."""

    def __init__(self, symbols: list[str]) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.series = {s: rows_of(s) for s in symbols}

    async def get_history(self, symbol: str, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append((symbol, kwargs))
        if symbol not in self.series:
            from app.exceptions import TickerNotFoundError

            raise TickerNotFoundError()
        return self.series[symbol]


def chart(symbols: list[str], *, available: list[str] | None = None, total: int | None = None):
    """Le payload complet, construit depuis les fixtures."""
    fake = _FixtureYFinance(available if available is not None else [*symbols, INDEX])
    return run(
        C.build_chart(
            fake,
            symbols,
            load_series,
            total=len(symbols) if total is None else total,
            benchmark_symbol=INDEX,
        )
    ), fake


def series_by_symbol(payload: dict[str, Any]) -> dict[str, Any]:
    return {s["symbol"]: s for s in payload["series"]}


# ---------------------------------------------------------------------------
# Le rebasage
# ---------------------------------------------------------------------------


def test_every_full_series_starts_at_exactly_one_hundred():
    """La base 100 est posée, et le 100,0 est une MESURE — pas un remplissage.

    C'est le seul repère du graphe : le servir à `null` ferait perdre le point
    de départ de chaque courbe.
    """
    payload, _ = chart(["EOG", "AIXA.DE"])
    series = series_by_symbol(payload)

    for symbol in ("EOG", "AIXA.DE", INDEX):
        values = [v for v in series[symbol]["values"] if v is not None]
        assert values[0] == 100.0, symbol


def test_the_rebasing_makes_incomparable_levels_comparable():
    """37,54 € / 206,74 $ / 7 656,98 points — trois échelles, un seul graphe.

    Sans rebasage, les deux premières seraient des lignes plates au bas d'un
    graphe réglé sur 7 657. Après, les trois se lisent ensemble.
    """
    payload, _ = chart(["AIXA.DE", "EOG"])
    series = series_by_symbol(payload)

    derniers = {
        symbol: [v for v in series[symbol]["values"] if v is not None][-1]
        for symbol in ("AIXA.DE", "EOG", INDEX)
    }
    # Les trois finissent dans un ordre de grandeur comparable, là où leurs
    # niveaux bruts vont de 37 à 7 657.
    assert all(10 < v < 1000 for v in derniers.values()), derniers
    # Et le rebasage est bien un RAPPORT : AIXA.DE a plus que triplé.
    assert derniers["AIXA.DE"] > 300


def test_the_base_is_the_first_usable_session_and_never_a_zero():
    """« Utilisable » = non nulle ET non zéro : rebaser sur 0 diviserait par 0."""
    assert C.base_index([None, None, 12.0, 13.0]) == 2
    assert C.base_index([None, 0.0, 12.0]) == 2
    assert C.base_index([None, None]) is None
    assert C.base_index([]) is None

    values, position = C.rebase([None, 0.0, 50.0, 75.0])
    assert position == 2
    assert values == [None, None, 100.0, 150.0]


def test_a_series_without_any_base_is_served_null_with_its_reason():
    """Aucune base utilisable : la série sort entière à `null`, et le dit."""
    entry = C.build_series_entry(
        "ZERO", "equity", [(date(2026, 9, 11), 0.0)], [date(2026, 9, 11)], None
    )

    assert entry["values"] == [None]
    assert entry["unavailable_reason"] == C.REASON_NO_BASE
    assert entry["base_date"] is None


# ---------------------------------------------------------------------------
# La série partielle — elle ne disparaît pas
# ---------------------------------------------------------------------------


def test_a_partial_series_is_served_with_what_it_has_and_named():
    """BHAV démarre le 2026-04-16, cinq mois après la référence.

    Elle n'est ni écartée ni tronquée : elle garde SA base, et `partial` dit
    qu'une comparaison avec elle commence plus tard. L'écarter ferait
    disparaître un favori du graphe ; la rebaser à la séance de référence,
    où elle n'existe pas, inventerait un point.
    """
    payload, _ = chart(["EOG", "BHAV"])
    series = series_by_symbol(payload)

    bhav = series["BHAV"]
    assert bhav["partial"] is True
    assert bhav["base_date"] == "2026-04-16"
    assert bhav["sessions"] == 103
    assert bhav["unavailable_reason"] is None

    # Avant sa première séance : `null`, JAMAIS zéro — une courbe qui démarre
    # plus tard ne vaut pas 0 avant.
    index_of_base = payload["dates"].index("2026-04-16")
    assert all(v is None for v in bhav["values"][:index_of_base])
    assert bhav["values"][index_of_base] == 100.0

    # Et la courbe complète à côté est intacte.
    assert series["EOG"]["partial"] is False
    assert series["EOG"]["values"][0] == 100.0


def test_a_partial_series_does_not_break_the_chart():
    """Le graphe entier reste servi, avec toutes ses séries."""
    payload, _ = chart(["EOG", "BHAV", "BCTXL"])

    assert len(payload["series"]) == 4  # trois titres + l'indice
    assert payload["count"] == 3
    assert {s["symbol"] for s in payload["series"]} == {"EOG", "BHAV", "BCTXL", INDEX}


def test_a_one_session_series_is_served_too():
    """BCTXL n'a qu'une séance : une base, un point, et rien d'autre."""
    payload, _ = chart(["BCTXL"])
    bctxl = series_by_symbol(payload)["BCTXL"]

    assert bctxl["sessions"] == 1
    assert bctxl["partial"] is True
    servis = [v for v in bctxl["values"] if v is not None]
    assert servis == [100.0]


def test_a_silent_series_keeps_its_row_with_a_reason():
    """Une source muette ne fait pas disparaître la courbe de la légende."""
    payload, _ = chart(["EOG", "SBBP"], available=["EOG", INDEX])
    sbbp = series_by_symbol(payload)["SBBP"]

    assert sbbp["unavailable_reason"] == C.REASON_NO_PRICE_SERIES
    assert sbbp["sessions"] == 0
    assert all(v is None for v in sbbp["values"])
    assert len(sbbp["values"]) == payload["sessions"]


# ---------------------------------------------------------------------------
# Le calendrier UNION et le report
# ---------------------------------------------------------------------------


def test_the_calendar_is_the_union_and_not_the_intersection():
    """AIXA.DE cote 2 séances que le NYSE ne cote pas : l'UNION les garde.

    L'intersection les perdrait, et c'est la mesure de Phase 0 — 4,7 % de
    points perdus sur 26 séries, contre 4,9 % mesurés par `portfolio_history`.
    """
    payload, _ = chart(["EOG", "AIXA.DE"])

    us = {d for d, _ in closes_of("EOG")}
    xetr = {d for d, _ in closes_of("AIXA.DE")}
    index = {d for d, _ in closes_of(INDEX)}
    union = us | xetr | index

    assert payload["sessions"] == len(union)
    assert payload["sessions"] > len(us & xetr & index)
    assert payload["calendar_rule"] == "union"


def test_carried_forward_points_are_named_series_by_series():
    """Un point reporté est SERVI et NOMMÉ, pas deviné par le front."""
    payload, _ = chart(["EOG", "AIXA.DE"])
    series = series_by_symbol(payload)

    # EOG ne cote pas les jours fériés XETRA que le calendrier porte : ses
    # points y sont reportés, et les dates sont rendues.
    eog = series["EOG"]
    assert eog["carried_forward_points"] > 0
    assert len(eog["carried_forward_dates"]) == eog["carried_forward_points"]
    for day in eog["carried_forward_dates"]:
        assert day in payload["dates"]


def test_a_report_never_crosses_the_bound():
    """Au-delà de `MAX_CARRY_FORWARD_DAYS`, le point est `null`, pas lissé.

    Une clôture reportée de trois semaines produirait une courbe lisse et
    fausse — pire qu'un trou, parce qu'un trou se voit.
    """
    start = date(2026, 1, 5)
    closes = [(start, 10.0)]
    calendar = [start + timedelta(days=n) for n in (0, 5, MAX_CARRY_FORWARD_DAYS + 3)]

    values, carried = C.carry_forward(closes, calendar)

    assert values[0] == 10.0
    assert values[1] == 10.0  # reporté, dans la borne
    assert values[2] is None  # au-delà : trou assumé
    assert len(carried) == 1


def test_a_gap_before_the_first_session_is_null_and_not_zero():
    """Avant la première cotation, la série n'existe pas — elle ne vaut pas 0."""
    values, carried = C.carry_forward(
        [(date(2026, 1, 10), 10.0)], [date(2026, 1, 5), date(2026, 1, 10)]
    )

    assert values[0] is None
    assert values[0] != 0
    assert values[1] == 10.0
    assert carried == []


# ---------------------------------------------------------------------------
# La troncature — jamais muette
# ---------------------------------------------------------------------------


def test_beyond_ten_series_the_payload_says_so():
    """`total` et `count` diffèrent, et c'est la SEULE façon de le voir."""
    symbols = [f"T{n}" for n in range(14)]
    payload, _ = chart(symbols, available=[INDEX], total=14)

    assert payload["count"] == C.MAX_SERIES == 10
    assert payload["total"] == 14
    assert payload["max_series"] == 10
    # L'indice n'entre dans aucun des deux compteurs : ce n'est pas un favori.
    assert len(payload["series"]) == 11


def test_the_index_is_never_truncated_away():
    """Même à plafond atteint, la référence reste tracée."""
    symbols = [f"T{n}" for n in range(14)]
    payload, _ = chart(symbols, available=[INDEX], total=14)

    assert INDEX in series_by_symbol(payload)
    assert series_by_symbol(payload)[INDEX]["kind"] == "index"


# ---------------------------------------------------------------------------
# Aucune conversion de change, et le payload le dit
# ---------------------------------------------------------------------------


def test_the_payload_states_that_no_fx_conversion_happened():
    """Un lecteur ne doit jamais croire comparer des euros."""
    payload, _ = chart(["EOG", "AIXA.DE"])

    assert payload["fx_converted"] is False
    assert payload["rebase_scope"] == "native_currency"
    assert payload["rebase"] == "base_100"
    assert payload["base_value"] == 100.0
    assert "aucune conversion de change" in payload["note"]


def test_the_payload_names_what_the_curves_measure():
    """Rendements de PRIX, hors dividendes — la même série que le tableau."""
    payload, _ = chart(["EOG"])

    assert payload["price_series"] == "close_split_adjusted_only"
    assert payload["returns"] == "price_return_excluding_dividends"


def test_the_payload_says_the_portfolio_curve_is_absent_and_why():
    """La décision la plus forte du graphe est écrite dans sa propre réponse."""
    payload, _ = chart(["EOG"])

    assert "PORTEFEUILLE" in payload["note"]
    assert "portfolio/benchmark" in payload["note"]


# ---------------------------------------------------------------------------
# Le coût : la même série que les six colonnes gratuites
# ---------------------------------------------------------------------------


def test_the_titles_reuse_the_free_columns_series_exactly():
    """Même période, même intervalle, même `auto_adjust` — donc MÊME clé.

    Mesuré le 2026-09-13 : sur 10 titres déjà chargés par le tableau, le graphe
    fait **10 hits et 0 miss**. Demander la série ajustée des dividendes aurait
    créé un second jeu de clés et doublé le cache.
    """
    _, fake = chart(["EOG", "AIXA.DE"])

    titres = [(s, k) for s, k in fake.calls if s != INDEX]
    assert len(titres) == 2
    for _, kwargs in titres:
        assert kwargs["period"] == "1y"
        assert kwargs["interval"] == "1d"
        assert kwargs["auto_adjust"] is False


def test_the_index_is_fetched_with_the_same_settings():
    """Sinon l'indice et les titres ne seraient pas comparables."""
    _, fake = chart(["EOG"])

    index_calls = [k for s, k in fake.calls if s == INDEX]
    assert len(index_calls) == 1
    assert index_calls[0]["auto_adjust"] is False
    assert index_calls[0]["period"] == "1y"


def test_one_network_call_per_series_and_not_one_more():
    _, fake = chart(["EOG", "AIXA.DE", "BHAV"])

    assert len(fake.calls) == 4  # trois titres + l'indice
    assert sorted(s for s, _ in fake.calls) == ["AIXA.DE", "BHAV", "EOG", INDEX]


def test_the_benchmark_symbol_is_read_from_the_service_not_retyped():
    """`^GSPC` vit dans `YAHOO_INDICES` ; le recopier ferait deux vérités."""
    from app.services.yfinance_service import YFinanceService

    assert YFinanceService.YAHOO_INDICES[C.BENCHMARK_KEY] == "^GSPC"


# ---------------------------------------------------------------------------
# Watchlist vide, et dégradations
# ---------------------------------------------------------------------------


def test_an_empty_watchlist_still_draws_the_index():
    """200 avec l'indice seul — jamais 404. Le graphe reste lisible."""
    payload, _ = chart([], available=[INDEX], total=0)

    assert payload["count"] == 0
    assert payload["total"] == 0
    assert len(payload["series"]) == 1
    assert payload["series"][0]["symbol"] == INDEX
    assert payload["sessions"] == 251


def test_a_silent_index_does_not_take_the_chart_down():
    """Sans référence, les titres restent tracés et la base retombe sur eux."""
    payload, _ = chart(["EOG"], available=["EOG"])
    series = series_by_symbol(payload)

    assert series[INDEX]["unavailable_reason"] == C.REASON_NO_PRICE_SERIES
    assert series["EOG"]["values"][0] == 100.0
    assert series["EOG"]["partial"] is False


def test_everything_silent_is_a_200_with_empty_dates():
    """Ni titres ni indice : un graphe vide, pas une erreur."""
    payload, _ = chart(["EOG"], available=[], total=1)

    assert payload["sessions"] == 0
    assert payload["dates"] == []
    assert payload["from"] is None and payload["to"] is None
    for entry in payload["series"]:
        assert entry["unavailable_reason"] == C.REASON_NO_PRICE_SERIES


def test_missing_yfinance_service_does_not_raise():
    payload = run(
        C.build_chart(None, ["EOG"], load_series, total=1, benchmark_symbol=INDEX)
    )

    assert payload["sessions"] == 0
    assert len(payload["series"]) == 2


# ---------------------------------------------------------------------------
# La forme du payload
# ---------------------------------------------------------------------------


def test_the_payload_is_dense_and_every_series_is_aligned():
    """Les dates une fois, puis un tableau par série — 2,8 fois plus léger.

    C'est aussi ce qui rend l'UNION vérifiable : un `null` dans un tableau
    aligné est un trou visible à sa date.
    """
    payload, _ = chart(["EOG", "AIXA.DE", "BHAV"])

    assert isinstance(payload["dates"], list)
    for entry in payload["series"]:
        assert len(entry["values"]) == len(payload["dates"]), entry["symbol"]


def test_the_shape_never_varies_across_series():
    payload, _ = chart(["EOG", "BHAV"], available=["EOG", INDEX])

    assert len({frozenset(entry) for entry in payload["series"]}) == 1


def test_the_window_is_one_year():
    payload, _ = chart(["EOG"])

    assert payload["period"] == "1y"
    assert payload["from"] == "2025-09-12"
    assert payload["to"] == "2026-09-11"

def test_the_values_are_rounded_and_the_payload_says_to_how_many_decimals():
    """Trois décimales, nommées — et c'est un arbitrage MESURÉ.

    Un flottant sérialisé en entier porte dix-sept chiffres dont quinze ne
    veulent rien dire : une clôture a deux décimales de sens, et le rapport de
    deux clôtures n'en crée pas. Relevé sur les sept séries de fixtures :
    27,5 Ko en précision brute contre 15,0 Ko à trois décimales, pour un écart
    maximal de **0,0005 point de base 100**.

    Ce n'est pas une troncature de mesure — c'est le refus de servir des
    chiffres que l'entrée n'a jamais portés. Et le payload le dit, pour qu'un
    lecteur qui compare deux points sache où s'arrêter.
    """
    payload, _ = chart(["EOG", "AIXA.DE"])

    assert payload["value_decimals"] == C.VALUE_DECIMALS == 3
    for entry in payload["series"]:
        for value in entry["values"]:
            if value is not None:
                assert value == round(value, 3), (entry["symbol"], value)
