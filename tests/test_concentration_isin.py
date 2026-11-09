"""Lot 5, premier morceau : la concentration regroupée par ISIN.

`concentration` compte des LIGNES, et le portefeuille réel porte deux lignes du
même titre — `AIXA` et `AIXA.DE`, ISIN `DE000A0WMPJ6`. Mesuré dans la Phase 0
(`docs/phase0/equipe-fonds.md` §3) : le doublon ne déplace pas la VaR, il
déplace la concentration, annoncée plus diversifiée qu'elle n'est. Le bloc
`by_isin` la recalcule par titre, À CÔTÉ du HHI de lignes, qui ne bouge pas.
"""

from typing import Any

from app.services.portfolio_service import (
    SUMMARY_SHAPE_VERSION,
    compute_concentration,
)


def _line(ticker: str, isin: str | None, value: float | None) -> dict[str, Any]:
    return {"ticker": ticker, "isin": isin, "current_value_eur": value}


# Valeurs de marché servies par `portfolio_summary` le 2026-11-09 à 00:06 UTC.
REAL_LINES = [
    _line("RIO", "US7672041008", 40.67462580669403),
    _line("AIXA", "DE000A0WMPJ6", 30.4513731091),
    _line("EOG", "US26875P1012", 50.009855866121384),
    _line("TMDX", "US89377M1099", 78.94117287452565),
    _line("AIXA.DE", "DE000A0WMPJ6", 30.41),
    _line("TTAN", "US81764X1037", 84.61808869056254),
]


def test_the_duplicate_is_merged_and_the_line_hhi_does_not_move():
    """6 lignes, 5 titres : HHI 0,1954 -> 0,2140, soit 5,12 -> 4,67 positions.

    Le HHI de lignes reste servi tel quel : c'est un ajout, pas une correction
    silencieuse d'un champ que le front lit déjà.
    """
    conc = compute_concentration(REAL_LINES)
    assert conc["lines"] == 6
    assert round(conc["hhi"], 4) == 0.1954
    assert round(conc["effective_lines"], 2) == 5.12

    by_isin = conc["by_isin"]
    assert by_isin["positions"] == 5
    assert round(by_isin["hhi"], 4) == 0.2140
    assert round(by_isin["effective_positions"], 2) == 4.67
    assert by_isin["equal_weight_hhi"] == 0.2
    # Le poids max ne bouge pas : TTAN (26,85 %) reste au-dessus d'AIXA
    # fusionnée (19,31 %). C'est le HHI qui dit l'écart, pas le maximum.
    assert round(by_isin["max_weight"] * 100, 2) == 26.85
    assert by_isin["merged"] == [
        {
            "isin": "DE000A0WMPJ6",
            "tickers": ["AIXA", "AIXA.DE"],
            "weight": by_isin["merged"][0]["weight"],
        }
    ]
    assert round(by_isin["merged"][0]["weight"] * 100, 2) == 19.31
    assert by_isin["lines_without_isin"] == []
    # Le regroupement ne peut que concentrer : jamais un HHI plus petit.
    assert by_isin["hhi"] > conc["hhi"]


def test_a_line_without_isin_is_never_merged_and_is_named():
    """Sans ISIN, rien ne dit que deux lignes sont le même titre.

    La ligne reste une position à elle seule, et le payload la NOMME : un
    regroupement qui devinerait par le nom ou le ticker fabriquerait un fait.
    """
    conc = compute_concentration(
        [
            _line("AIXA", None, 30.0),
            _line("AIXA.DE", "DE000A0WMPJ6", 30.0),
            _line("EOG", "US26875P1012", 40.0),
        ]
    )
    by_isin = conc["by_isin"]
    assert by_isin["positions"] == 3
    assert by_isin["merged"] == []
    assert by_isin["lines_without_isin"] == ["AIXA"]
    assert by_isin["hhi"] == conc["hhi"]


def test_lines_without_the_isin_key_behave_like_null():
    """Les appelants existants passent des lignes sans clé `isin` du tout."""
    conc = compute_concentration(
        [
            {"ticker": "EOG", "current_value_eur": 50.0},
            {"ticker": "RIO", "current_value_eur": 50.0},
        ]
    )
    assert conc["by_isin"]["positions"] == 2
    assert conc["by_isin"]["lines_without_isin"] == ["EOG", "RIO"]


def test_an_unpriced_line_is_excluded_from_both_counts():
    """Une ligne non valorisée n'entre ni dans les lignes ni dans les titres."""
    conc = compute_concentration(
        [
            _line("AIXA", "DE000A0WMPJ6", None),
            _line("AIXA.DE", "DE000A0WMPJ6", 30.0),
            _line("EOG", "US26875P1012", 30.0),
        ]
    )
    assert conc["lines"] == 2
    assert conc["by_isin"]["positions"] == 2
    assert conc["by_isin"]["merged"] == []


def test_an_empty_portfolio_has_no_isin_hhi_either():
    """Zéro ligne valorisée -> `null`, jamais `0` (« parfaitement diversifié »)."""
    by_isin = compute_concentration([])["by_isin"]
    assert by_isin["positions"] == 0
    assert by_isin["hhi"] is None
    assert by_isin["effective_positions"] is None
    assert by_isin["max_weight"] is None
    assert by_isin["merged"] == []


def test_the_shape_version_moved_past_v11():
    """`by_isin` change la forme de `totals.concentration` : v12."""
    assert int(SUMMARY_SHAPE_VERSION[1:]) >= 12
