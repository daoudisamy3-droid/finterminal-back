"""Tests OFFLINE de la logique breadth 13F — aucun réseau, aucune base.

Les valeurs de référence sont des MESURES RÉELLES extraites des jeux
structurés SEC `01dec2025-28feb2026` et `01mar2026-31may2026`, vérifiées lors
de la phase de faisabilité :

    ticker   Q4-2025   Q1-2026   variation   excès
    EOG        1 481     1 599      +7,97%   +4,60
    CRWD       2 108     2 053      -2,61%   -5,98
    AAPL       5 930     6 040      +1,85%   -1,52
    MSFT       6 124     6 138      +0,23%   -3,14
    XOM        4 397     4 708      +7,07%   +3,70
    PLTR       2 974     2 964      -0,34%   -3,71

    dérive médiane du trimestre : +3,371 % sur 5 833 titres éligibles
"""

from __future__ import annotations

from datetime import date

import pytest

from app.services.thirteenf import (
    BREADTH_DOWN,
    BREADTH_EXCESS_THRESHOLD_PCT,
    BREADTH_STABLE,
    BREADTH_UP,
    MIN_INVESTORS_FOR_SIGNAL,
    SOURCE_SEC_BULK,
    compute_breadth_signal,
    dataset_name,
    dataset_urls,
    format_quarter,
    latest_available_quarter,
    pct_change,
    period_to_label,
    previous_quarter,
    quarter_end,
    quarter_median_pct_change,
    quarter_of,
)

# Mesures réelles (cf. docstring)
QUARTER_MEDIAN = 3.371
REAL = {
    "EOG": (1481, 1599),
    "CRWD": (2108, 2053),
    "AAPL": (5930, 6040),
    "MSFT": (6124, 6138),
    "XOM": (4397, 4708),
    "PLTR": (2974, 2964),
}


# ---------------------------------------------------------------------------
# Calendrier des trimestres
# ---------------------------------------------------------------------------


def test_quarter_end():
    assert quarter_end(2026, 1) == date(2026, 3, 31)
    assert quarter_end(2026, 2) == date(2026, 6, 30)
    assert quarter_end(2026, 3) == date(2026, 9, 30)
    assert quarter_end(2026, 4) == date(2026, 12, 31)


def test_quarter_end_rejects_invalid():
    with pytest.raises(ValueError):
        quarter_end(2026, 5)


def test_previous_quarter_wraps_the_year():
    assert previous_quarter(2026, 1) == (2025, 4)
    assert previous_quarter(2026, 3) == (2026, 2)


def test_quarter_of():
    assert quarter_of(date(2026, 1, 1)) == (2026, 1)
    assert quarter_of(date(2026, 8, 18)) == (2026, 3)
    assert quarter_of(date(2026, 12, 31)) == (2026, 4)


def test_format_and_label():
    assert format_quarter(2026, 1) == "2026-Q1"
    assert period_to_label(date(2026, 3, 31)) == "2026-Q1"
    assert period_to_label(date(2025, 12, 31)) == "2025-Q4"


# ---------------------------------------------------------------------------
# Nommage des jeux SEC — vérifié contre les URLs réellement publiées
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "year, quarter, expected",
    [
        (2026, 1, "01mar2026-31may2026_form13f"),
        (2025, 4, "01dec2025-28feb2026_form13f"),
        (2025, 3, "01sep2025-30nov2025_form13f"),
        (2025, 2, "01jun2025-31aug2025_form13f"),
        (2026, 2, "01jun2026-31aug2026_form13f"),
    ],
)
def test_dataset_name_matches_published_urls(year, quarter, expected):
    """Les quatre premiers noms existent réellement sur sec.gov (HTTP 200)."""
    assert dataset_name(year, quarter) == expected


def test_dataset_name_handles_leap_february():
    """La fenêtre d'un Q4 se termine fin février — 29 les années bissextiles."""
    assert dataset_name(2027, 4) == "01dec2027-29feb2028_form13f"
    assert dataset_name(2025, 4) == "01dec2025-28feb2026_form13f"


def test_dataset_urls_are_absolute_and_zipped():
    """Deux adresses depuis D56, la nouvelle d'abord."""
    new, old = dataset_urls(2026, 1)
    assert "/datastandardsinnovation/" in new and "/structureddata/" in old
    for url in (new, old):
        assert url.startswith("https://www.sec.gov/")
        assert url.endswith("01mar2026-31may2026_form13f.zip")


# ---------------------------------------------------------------------------
# Résolution du dernier trimestre publié
# ---------------------------------------------------------------------------


def test_latest_quarter_on_audit_date_is_q1_2026():
    """Le 18/08/2026, le jeu du Q2-2026 n'était pas publié (404 vérifié)."""
    assert latest_available_quarter(date(2026, 8, 18)) == (2026, 1)


def test_latest_quarter_moves_to_q2_after_publication():
    """Le jeu couvrant le Q2-2026 est attendu vers le 3 septembre."""
    assert latest_available_quarter(date(2026, 9, 10)) == (2026, 2)


def test_latest_quarter_is_conservative_just_before_publication():
    """Le jeu du Q1-2026 a été publié le 4 juin : la veille, on reste au Q4."""
    assert latest_available_quarter(date(2026, 6, 3)) == (2025, 4)


def test_latest_quarter_never_returns_the_current_one():
    for day in (date(2026, 1, 5), date(2026, 5, 20), date(2026, 11, 2)):
        assert latest_available_quarter(day) != quarter_of(day)


# ---------------------------------------------------------------------------
# Dérive et variation
# ---------------------------------------------------------------------------


def test_pct_change_real_values():
    assert pct_change(*REAL["EOG"][::-1]) == pytest.approx(7.97, abs=0.01)
    assert pct_change(REAL["CRWD"][1], REAL["CRWD"][0]) == pytest.approx(-2.61, abs=0.01)


def test_pct_change_null_base_is_none_not_zero():
    assert pct_change(100, 0) is None
    assert pct_change(100, None) is None


def test_quarter_median_ignores_none():
    assert quarter_median_pct_change([1.0, None, 3.0, 5.0]) == 3.0


def test_quarter_median_empty_is_none():
    assert quarter_median_pct_change([]) is None
    assert quarter_median_pct_change([None]) is None


# ---------------------------------------------------------------------------
# Signal — vocabulaire et seuils
# ---------------------------------------------------------------------------


def _signal(ticker: str):
    previous, current = REAL[ticker]
    return compute_breadth_signal(current, previous, QUARTER_MEDIAN)


@pytest.mark.parametrize(
    "ticker, expected",
    [
        ("EOG", BREADTH_STABLE),   # +7,97% brut mais +4,60 d'excès : sous le seuil
        ("CRWD", BREADTH_DOWN),    # -5,98 d'excès
        ("AAPL", BREADTH_STABLE),
        ("MSFT", BREADTH_STABLE),
        ("XOM", BREADTH_STABLE),   # +7,07% brut, +3,70 d'excès seulement
        ("PLTR", BREADTH_STABLE),
    ],
)
def test_verdicts_on_real_measurements(ticker, expected):
    assert _signal(ticker)["verdict"] == expected


def test_raw_growth_alone_does_not_trigger_up():
    """EOG et XOM montent de 7-8 % en brut sans battre la dérive du marché.

    C'est le piège que l'ancien seuil (1 % + plancher 10) ne voyait pas : il
    les aurait classés en hausse alors qu'ils suivent la dérive.
    """
    for ticker in ("EOG", "XOM"):
        signal = _signal(ticker)
        assert signal["value"] > 5.0, "la variation brute est bien forte"
        assert signal["verdict"] == BREADTH_STABLE


def test_breadth_up_above_threshold():
    signal = compute_breadth_signal(1200, 1000, QUARTER_MEDIAN)  # +20%
    assert signal["verdict"] == BREADTH_UP
    assert signal["excess_vs_median"] == pytest.approx(20.0 - QUARTER_MEDIAN)


def test_verdict_uses_excess_not_raw_change():
    """Même variation brute, dérives différentes → verdicts opposés."""
    up = compute_breadth_signal(1080, 1000, quarter_median=0.0)  # excès +8
    stable = compute_breadth_signal(1080, 1000, quarter_median=8.0)  # excès 0
    assert up["verdict"] == BREADTH_UP
    assert stable["verdict"] == BREADTH_STABLE


def test_exactly_at_threshold_is_stable():
    """Le seuil est strict : l'égalité reste STABLE."""
    signal = compute_breadth_signal(
        1000, 1000, quarter_median=-BREADTH_EXCESS_THRESHOLD_PCT
    )
    assert signal["excess_vs_median"] == pytest.approx(BREADTH_EXCESS_THRESHOLD_PCT)
    assert signal["verdict"] == BREADTH_STABLE


def test_zero_change_is_stable_not_null():
    """Discipline null vs 0 : variation nulle mesurée → STABLE, jamais null."""
    signal = compute_breadth_signal(1000, 1000, quarter_median=0.0)
    assert signal["verdict"] == BREADTH_STABLE
    assert signal["value"] == 0.0


def test_precomputed_excess_wins_over_recomputation():
    """L'excès stocké en base est utilisé tel quel, pas recalculé."""
    signal = compute_breadth_signal(1000, 1000, quarter_median=0.0, excess=42.0)
    assert signal["excess_vs_median"] == 42.0
    assert signal["verdict"] == BREADTH_UP


# ---------------------------------------------------------------------------
# Signal — cas null
# ---------------------------------------------------------------------------


def test_null_when_no_previous_quarter():
    signal = compute_breadth_signal(1599, None, QUARTER_MEDIAN)
    assert signal["verdict"] is None
    assert "indisponible" in signal["basis"]
    assert signal["materiality_threshold"] is None


def test_null_when_no_median():
    signal = compute_breadth_signal(1599, 1481, None)
    assert signal["verdict"] is None


def test_null_below_investor_floor_never_stable():
    """Sous le plancher, on dit « je ne sais pas », pas « stable »."""
    signal = compute_breadth_signal(
        MIN_INVESTORS_FOR_SIGNAL - 1, MIN_INVESTORS_FOR_SIGNAL - 10, QUARTER_MEDIAN
    )
    assert signal["verdict"] is None
    assert "insuffisante" in signal["basis"]
    assert signal["excess_vs_median"] is None
    # La variation reste exposée : la donnée existe, c'est son interprétation
    # qui est refusée.
    assert signal["value"] is not None


def test_exactly_at_investor_floor_produces_a_verdict():
    signal = compute_breadth_signal(60, MIN_INVESTORS_FOR_SIGNAL, QUARTER_MEDIAN)
    assert signal["verdict"] is not None


def test_null_signal_keeps_an_honest_source():
    signal = compute_breadth_signal(None, None, None, source="yfinance")
    assert signal["verdict"] is None
    assert signal["source"] == "yfinance"


def test_source_defaults_to_sec_bulk():
    assert _signal("EOG")["source"] == SOURCE_SEC_BULK


def test_signal_exposes_the_audit_trail():
    """ExpandableCalc : médiane, excès et seuil doivent être lisibles."""
    signal = _signal("CRWD")
    assert signal["quarter_median_pct_change"] == QUARTER_MEDIAN
    assert signal["excess_vs_median"] == pytest.approx(-5.98, abs=0.01)
    assert signal["materiality_threshold"] == BREADTH_EXCESS_THRESHOLD_PCT
    assert signal["investors_holding"] == 2053
    assert signal["previous_investors_holding"] == 2108


def test_vocabulary_never_collides_with_insider_flow():
    """BREADTH_* et ACCUMULATION/DISTRIBUTION ne doivent jamais se croiser."""
    verdicts = {BREADTH_UP, BREADTH_DOWN, BREADTH_STABLE}
    assert verdicts.isdisjoint({"ACCUMULATION", "DISTRIBUTION", "NEUTRE"})
