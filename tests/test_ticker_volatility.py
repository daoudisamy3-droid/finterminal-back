"""Tests de `/api/v1/ticker/{symbol}/volatility` — hors réseau, fixtures réelles.

Mêmes séries figées que `test_risk.py` (`scripts/extract_risk_fixtures.py`), et
la ligne AIXA.DE y sert son rôle propre : c'est le ticker **non-US** du jeu, donc
le seul qui exerce l'horloge XETRA et l'absence de conversion de change.

Bornes de comparaison, calées sur ce qui a été mesuré en PR #30 : `rel=1e-3` sur
les sorties d'optimiseur (l'écart BLAS Linux/Windows vaut ~1e-6 en relatif), et
`rel=1e-12` réservé à l'identité arithmétique, qui ne dépend pas de l'optimiseur.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.exceptions import OutOfCoverageError
from app.services.risk import (
    ANNUALIZATION_FACTOR,
    MIN_SESSIONS_GARCH,
    TICKER_VOLATILITY_SHAPE_VERSION,
    build_ticker_volatility_cache_key,
    convert_to_usd,
    last_closed_session_date,
    simple_returns,
    ticker_volatility_payload,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "risk"

_NY = ZoneInfo("America/New_York")
_BERLIN = ZoneInfo("Europe/Berlin")


def _closes(name: str) -> dict[date, float]:
    payload = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    return {date.fromisoformat(k): v for k, v in payload["closes"].items()}


def _rates() -> dict[str, float]:
    return json.loads((FIXTURES / "ecb_eurusd.json").read_text(encoding="utf-8"))["rates"]


def _eog() -> dict:
    return ticker_volatility_payload(
        "EOG", _closes("closes_EOG.json"), "USD", "America/New_York"
    )


def _aixa() -> dict:
    return ticker_volatility_payload(
        "AIXA.DE", _closes("closes_AIXA_DE.json"), "EUR", "Europe/Berlin"
    )


# --- Horloge de place --------------------------------------------------------


def test_us_session_closes_at_16h_new_york():
    assert last_closed_session_date(datetime(2026, 8, 19, 15, 59, tzinfo=_NY)) == date(
        2026, 8, 18
    )
    assert last_closed_session_date(datetime(2026, 8, 19, 16, 1, tzinfo=_NY)) == date(
        2026, 8, 19
    )


def test_xetra_does_not_wait_for_the_new_york_close():
    """18:00 à Berlin, c'est 12:00 à New York : la séance allemande est close.

    C'est le seul point neuf du chantier. Avec l'horloge de New York — celle du
    payload portefeuille — la barre XETRA du jour serait écartée jusqu'à 22:00
    CET, soit quatre heures de retard sur une séance pourtant terminée.
    """
    evening = datetime(2026, 8, 19, 18, 1, tzinfo=_BERLIN)

    assert last_closed_session_date(evening, "Europe/Berlin") == date(2026, 8, 19)
    # Même instant, horloge US : 12:01 à New York, la séance américaine tourne.
    assert last_closed_session_date(evening) == date(2026, 8, 18)


def test_xetra_bar_of_the_day_is_excluded_before_the_close():
    during = datetime(2026, 8, 19, 17, 29, tzinfo=_BERLIN)
    assert last_closed_session_date(during, "Europe/Berlin") == date(2026, 8, 18)


def test_an_untabulated_market_waits_for_the_trading_day_to_roll_over():
    """Paris n'est pas dans la table : on n'invente pas son heure de clôture.

    À 16:30 à Paris la séance tourne encore (clôture 17:30). Approximer par
    « 16:00 local », comme à New York, ferait entrer une bougie partielle —
    exactement ce que la doctrine `as_of` interdit. Plus tard, jamais faux.
    """
    afternoon = datetime(2026, 8, 19, 16, 30, tzinfo=ZoneInfo("Europe/Paris"))
    assert last_closed_session_date(afternoon, "Europe/Paris") == date(2026, 8, 18)


def test_an_unknown_timezone_falls_back_to_new_york():
    moment = datetime(2026, 8, 19, 16, 1, tzinfo=_NY)
    assert last_closed_session_date(moment, "Mars/Olympus_Mons") == date(2026, 8, 19)


# --- Payload -----------------------------------------------------------------


def test_us_ticker_payload_is_served_in_its_own_currency():
    payload = _eog()

    assert payload["symbol"] == "EOG"
    assert payload["currency"] == "USD"
    assert payload["exchange_timezone"] == "America/New_York"
    assert payload["as_of"] == "2026-08-19"
    assert payload["params"]["fx_converted"] is False
    assert payload["coverage"]["returns_used"] == 1253
    assert payload["garch"]["degraded_reason"] is None
    assert payload["garch"]["volatility"]["annualized_pct"] == pytest.approx(
        35.93, rel=1e-3
    )


def test_xetra_ticker_keeps_its_own_calendar_and_currency():
    payload = _aixa()

    assert payload["currency"] == "EUR"
    assert payload["exchange_timezone"] == "Europe/Berlin"
    # La série AIXA.DE s'arrête au 18/08 : le 19 a été servi en NaN par la
    # source, et une clôture NaN est une séance absente (cf. test_risk.py).
    assert payload["as_of"] == "2026-08-18"
    assert payload["coverage"]["returns_used"] == 1272
    assert payload["garch"]["degraded_reason"] is None


def test_local_currency_volatility_differs_from_the_usd_converted_one():
    """La différence entre les deux endpoints est réelle, et elle est mesurée.

    `/portfolio/risk` convertit AIXA.DE en USD parce que ses lignes doivent être
    comparables et combinables ; la volatilité qu'il sert contient donc aussi
    celle de l'EUR/USD. `/ticker/AIXA.DE/volatility` sert la volatilité
    intrinsèque du titre. Deux chiffres justes, deux questions différentes.
    """
    local = _aixa()["garch"]["volatility"]["annualized_pct"]

    converted_closes, missing = convert_to_usd(
        _closes("closes_AIXA_DE.json"), "EUR", _rates()
    )
    assert missing == []
    converted = ticker_volatility_payload(
        "AIXA.DE", converted_closes, "USD", "Europe/Berlin"
    )["garch"]["volatility"]["annualized_pct"]

    assert local == pytest.approx(67.36, rel=1e-3)
    assert converted == pytest.approx(67.73, rel=1e-3)
    assert converted > local
    # L'écart n'est pas du bruit d'optimiseur : il vaut ~0,4 point, soit 400×
    # l'écart BLAS mesuré entre deux plateformes.
    assert abs(converted - local) > 0.2


def test_h1_variance_is_reproducible_by_hand():
    garch = _eog()["garch"]
    manual = (
        garch["omega"]
        + garch["alpha"] * garch["last_shock_squared"]
        + garch["beta"] * garch["last_variance"]
    )
    assert manual == pytest.approx(garch["variance_h1"], rel=1e-12)
    assert garch["volatility"]["annualized_pct"] == pytest.approx(
        math.sqrt(garch["variance_h1"]) * math.sqrt(ANNUALIZATION_FACTOR)
    )


def test_parameters_pass_the_same_guards_as_the_portfolio_payload():
    for payload in (_eog(), _aixa()):
        garch = payload["garch"]
        assert garch["convergence_flag"] == 0
        assert garch["omega"] > 0
        assert garch["alpha"] > 0
        assert garch["persistence"] < 1.0


def test_short_history_is_out_of_coverage_not_a_null_block():
    closes = _closes("closes_EOG.json")
    days = sorted(closes)[-(MIN_SESSIONS_GARCH - 1) :]
    truncated = {day: closes[day] for day in days}

    with pytest.raises(OutOfCoverageError) as excinfo:
        ticker_volatility_payload("EOG", truncated, "USD", "America/New_York")

    assert excinfo.value.symbol == "EOG"
    assert "998" in excinfo.value.detail  # 999 clôtures => 998 rendements


# --- Cache -------------------------------------------------------------------


def test_volatility_cache_key_carries_its_own_shape_version():
    key = build_ticker_volatility_cache_key("aixa.de", date(2026, 8, 19))
    parts = key.split(":")

    assert parts[0] == "ticker"
    assert TICKER_VOLATILITY_SHAPE_VERSION.upper() in parts
    assert "AIXA.DE" in parts
    assert "2026-08-19" in parts


def test_volatility_cache_key_rotates_on_ticker_and_on_session():
    day = date(2026, 8, 19)
    assert build_ticker_volatility_cache_key("EOG", day) == (
        build_ticker_volatility_cache_key("eog", day)
    )
    assert build_ticker_volatility_cache_key("EOG", day) != (
        build_ticker_volatility_cache_key("EOG", day + timedelta(days=1))
    )
    assert build_ticker_volatility_cache_key("EOG", day) != (
        build_ticker_volatility_cache_key("RIO", day)
    )


# --- Rendement total des lignes en sous-unité ----------------------------------


def test_the_payload_says_which_dividend_adjustment_applies():
    """La série vient de `get_history` ; le payload nomme la règle appliquée.

    EUR → celle de la source. Une ligne en pence → reconstruite
    (`docs/pence-total-return.md`). Les deux tournent sur les mêmes clôtures
    figées : seule la devise déclarée change le libellé.
    """
    aixa = _aixa()["params"]["dividend_adjustment"]
    assert aixa["applied"] == "source_adj_close"
    assert aixa["minor_unit_currencies"] == ["GBX", "GBp", "ILA", "ZAc"]
    assert aixa["minor_unit_rule"] == "rebuilt_from_close_and_dividends"

    pence = ticker_volatility_payload(
        "RIO.L", _closes("closes_AIXA_DE.json"), "GBp", "Europe/London"
    )
    assert pence["params"]["dividend_adjustment"]["applied"] == (
        "rebuilt_from_close_and_dividends"
    )
    # v3 : D36-1, la garde de demi-vie change ce qui est servi.
    assert pence["shape_version"] == TICKER_VOLATILITY_SHAPE_VERSION == "v4"
