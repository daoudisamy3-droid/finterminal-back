"""Tests du module risque v2 — hors réseau, sur fixtures RÉELLES.

Aucun mock, aucune série synthétique : les fixtures de `tests/fixtures/risk/`
sont les séries réellement servies par yfinance et l'ECB, figées sur disque par
`python -m scripts.extract_risk_fixtures`. Les nombres attendus ci-dessous ont
été mesurés sur ces fixtures — les ré-extraire les fera bouger, et c'est le
comportement voulu : une donnée qui change doit se voir.
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.services.risk import (
    ACCOUNT_CURRENCY,
    ANNUALIZATION_FACTOR,
    MIN_SESSIONS_GARCH,
    MIN_SESSIONS_PORTFOLIO,
    PORTFOLIO_SHAPE_VERSION,
    RiskService,
    _last_fixing_on_or_before,
    annualized_volatility_pct,
    build_cache_key,
    convert_to_eur,
    convert_to_usd,
    covariance_block,
    fit_garch,
    intersect_sessions,
    last_closed_session_date,
    pairwise_session_counts,
    parse_closes,
    passes_parameter_guards,
    positions_fingerprint,
    simple_returns,
)
from tests.conftest import FakeCache

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "risk"
D36_FROZEN = (
    Path(__file__).resolve().parent.parent
    / "docs" / "phase0" / "garch-persistance-brut.json"
)
_NY = ZoneInfo("America/New_York")


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _closes(name: str) -> dict[date, float]:
    return {
        date.fromisoformat(k): v for k, v in _load(name)["closes"].items()
    }


def _rates() -> dict[str, float]:
    return _load("ecb_eurusd.json")["rates"]


def _rows(name: str) -> list[dict]:
    """Fixture remise sous la forme servie par `YFinanceService.get_history`."""
    return [
        {"Date": f"{day}T00:00:00", "Close": value}
        for day, value in _load(name)["closes"].items()
    ]


def _usd_returns() -> dict[str, dict[date, float]]:
    rates = _rates()
    eog, _ = convert_to_usd(_closes("closes_EOG.json"), "USD", rates)
    aixa, _ = convert_to_usd(_closes("closes_AIXA_DE.json"), "EUR", rates)
    return {"EOG": simple_returns(eog), "AIXA": simple_returns(aixa)}


# --- Horloge et barre partielle ----------------------------------------------


def test_last_closed_session_excludes_the_partial_bar():
    """Avant 16:00 ET la barre du jour n'est pas close : as_of recule d'un jour."""
    before = datetime(2026, 8, 19, 15, 59, tzinfo=_NY)
    after = datetime(2026, 8, 19, 16, 1, tzinfo=_NY)
    assert last_closed_session_date(before) == date(2026, 8, 18)
    assert last_closed_session_date(after) == date(2026, 8, 19)


def test_parse_closes_drops_future_bars_and_non_finite_closes():
    rows = _rows("closes_EOG.json")
    full = parse_closes(rows, date(2026, 8, 19))
    truncated = parse_closes(rows, date(2026, 8, 12))
    assert len(full) == 1254
    assert max(truncated) <= date(2026, 8, 12)
    assert len(truncated) < len(full)

    # Une clôture NaN est une séance ABSENTE, pas une séance à zéro. Le cas est
    # réel : mesuré sur AIXA.DE, la même séance servie avec un close puis avec
    # NaN à quelques minutes d'écart.
    polluted = rows + [
        {"Date": "2026-08-20T00:00:00", "Close": float("nan")},
        {"Date": "2026-08-21T00:00:00", "Close": 0.0},
    ]
    assert parse_closes(polluted, date(2026, 8, 21)) == full


# --- Conversion USD ----------------------------------------------------------


def test_usd_conversion_uses_the_same_day_rate_on_the_price():
    closes = _closes("closes_AIXA_DE.json")
    rates = _rates()
    converted, missing = convert_to_usd(closes, "EUR", rates)

    day = max(converted)
    assert converted[day] == pytest.approx(closes[day] * rates[day.isoformat()])
    # Mesuré à l'étape 0 : zéro séance XETRA sans taux de référence sur 5 ans.
    assert missing == []
    assert len(converted) == len(closes)


def test_usd_positions_are_not_converted():
    closes = _closes("closes_EOG.json")
    converted, missing = convert_to_usd(closes, "USD", _rates())
    assert converted == closes
    assert missing == []


def test_a_session_without_rate_is_dropped_never_interpolated():
    closes = _closes("closes_AIXA_DE.json")
    rates = dict(_rates())
    victim = sorted(closes)[-5]
    previous = sorted(closes)[-6]
    del rates[victim.isoformat()]

    converted, missing = convert_to_usd(closes, "EUR", rates)

    assert missing == [victim]
    assert victim not in converted
    # Ni report de la veille, ni interpolation : la séance a disparu.
    assert converted[previous] == pytest.approx(
        closes[previous] * rates[previous.isoformat()]
    )
    assert len(converted) == len(closes) - 1

    # Et le rendement du lendemain enjambe le trou au lieu de le combler.
    following = sorted(closes)[-4]
    returns = simple_returns(converted)
    assert victim not in returns
    assert returns[following] == pytest.approx(
        converted[following] / converted[previous] - 1.0
    )


def test_eur_position_is_fully_degraded_when_fx_is_unavailable():
    converted, missing = convert_to_usd(_closes("closes_AIXA_DE.json"), "EUR", None)
    assert converted == {}
    assert len(missing) == 1273


# --- Rendements et intersections ---------------------------------------------


def test_simple_returns_match_a_hand_computation():
    closes = _closes("closes_EOG.json")
    returns = simple_returns(closes)
    days = sorted(closes)

    assert len(returns) == len(closes) - 1
    assert returns[days[-1]] == pytest.approx(closes[days[-1]] / closes[days[-2]] - 1.0)
    assert days[0] not in returns  # pas de rendement sur la première séance


def test_measured_intersection_between_a_us_and_a_xetra_line():
    returns = _usd_returns()
    assert len(returns["EOG"]) == 1253
    assert len(returns["AIXA"]) == 1272

    sessions = intersect_sessions(returns, ["EOG", "AIXA"])
    assert len(sessions) == 1234
    assert pairwise_session_counts(returns, ["EOG", "AIXA"]) == {"EOG|AIXA": 1234}


# --- Bloc 1 : covariance empirique -------------------------------------------


def test_portfolio_volatility_is_recomputable_by_hand():
    """Chaque chiffre du bloc doit se refaire à la main depuis la réponse."""
    returns = _usd_returns()
    weights = {"EOG": 0.6, "AIXA": 0.4}
    block = covariance_block(returns, weights, ["EOG", "AIXA"])

    assert block["degraded_reason"] is None
    assert block["n_sessions"] == 1234
    assert block["volatility"]["annualized_pct"] == pytest.approx(29.3249935, rel=1e-6)

    # Reconstruction de Σ depuis ce que la réponse expose : σ_i et ρ_ij.
    sigma = [block["volatility_daily_pct_by_ticker"][t] / 100 for t in block["tickers"]]
    rho = block["correlation"]
    w = [block["weights"][t] for t in block["tickers"]]
    variance = sum(
        w[i] * w[j] * rho[i][j] * sigma[i] * sigma[j]
        for i in range(len(w))
        for j in range(len(w))
    )
    annualized = math.sqrt(variance * ANNUALIZATION_FACTOR) * 100

    assert annualized == pytest.approx(block["volatility"]["annualized_pct"], rel=1e-9)


def test_correlation_matrix_is_symmetric_with_unit_diagonal():
    returns = _usd_returns()
    block = covariance_block(returns, {"EOG": 0.5, "AIXA": 0.5}, ["EOG", "AIXA"])
    matrix = block["correlation"]

    # `== 1.0` strict, PAS `approx`. C'est l'assertion approximative qui a
    # laissé la prod servir 0,9999999999999999 en diagonale : `approx` valide
    # exactement le défaut qu'on corrige.
    assert matrix[0][0] == 1.0
    assert matrix[1][1] == 1.0
    assert matrix[0][1] == pytest.approx(matrix[1][0])
    # Mesuré : EOG et AIXA sont quasi décorrélés (Phase 0 §4.6 mesurait 0,003).
    assert abs(matrix[0][1]) < 0.05


def test_correlation_diagonal_is_exactly_one_and_json_survives_it():
    """La diagonale sort du back à 1.0 exact, y compris après sérialisation.

    Relevé en prod avant correctif sur les 4 lignes : 0,9999999999999999 (RIO),
    0,9999999999999998 (AIXA), 0,9999999999999999 (EOG) et 1,0000000000000002
    (VOXR). Le dernier est au-dessus de 1 — sqrt(1 − ρ²) y sort en NaN chez le
    consommateur, donc ce n'est pas qu'une question d'affichage.
    """
    returns = _usd_returns()
    block = covariance_block(returns, {"EOG": 0.5, "AIXA": 0.5}, ["EOG", "AIXA"])

    served = json.loads(json.dumps(block["correlation"]))
    for i in range(len(served)):
        assert served[i][i] == 1.0
        assert not served[i][i] > 1.0

    # Le reste de la matrice n'est pas touché : aucun arrondi générique.
    assert served[0][1] == block["correlation"][0][1]
    assert len(repr(served[0][1]).split(".")[-1]) > 6


def test_correlation_diagonal_stays_null_on_a_flat_line():
    """Variance nulle : la corrélation à soi-même est indéfinie, pas 1.

    Poser 1.0 ici inventerait une mesure. La ligne reste `null` de bout en
    bout, et c'est le même contrat que partout ailleurs dans le module.
    """
    returns = _usd_returns()
    flat = {d: 0.0 for d in returns["EOG"]}
    block = covariance_block(
        {**returns, "FLAT": flat},
        {"EOG": 0.4, "AIXA": 0.3, "FLAT": 0.3},
        ["EOG", "AIXA", "FLAT"],
    )

    tickers = block["tickers"]
    flat_i = tickers.index("FLAT")
    assert block["correlation"][flat_i][flat_i] is None
    for i in range(len(tickers)):
        if i != flat_i:
            assert block["correlation"][i][i] == 1.0


def test_portfolio_block_is_entirely_null_below_the_session_floor():
    returns = _usd_returns()
    days = sorted(returns["EOG"])[-(MIN_SESSIONS_PORTFOLIO - 1) :]
    truncated = {"EOG": {d: returns["EOG"][d] for d in days}, "AIXA": returns["AIXA"]}

    block = covariance_block(truncated, {"EOG": 0.6, "AIXA": 0.4}, ["EOG", "AIXA"])

    assert block["degraded_reason"] == "insufficient_intersection"
    assert block["volatility"] == {"daily_pct": None, "annualized_pct": None}
    assert block["correlation"] is None
    # `null`, jamais `0` : un portefeuille sans mesure n'a pas une volatilité
    # nulle, et un 0.0 servi ici serait lu comme « aucun risque ».
    assert block["volatility"]["annualized_pct"] is None
    # Le détail par paire reste servi : c'est ce qui explique le null. 249
    # séances EOG n'en intersectent que 242 avec AIXA — le calendrier XETRA
    # coupe encore avant que le seuil ne tranche.
    assert block["pairwise_sessions"] == {"EOG|AIXA": 242}
    assert block["n_sessions"] == 242
    assert block["n_sessions"] < MIN_SESSIONS_PORTFOLIO


def test_portfolio_block_needs_two_lines():
    returns = _usd_returns()
    block = covariance_block({"EOG": returns["EOG"]}, {"EOG": 1.0}, ["EOG"])
    assert block["degraded_reason"] == "insufficient_positions"
    assert block["volatility"]["annualized_pct"] is None


# --- Bloc 2 : GARCH(1,1) -----------------------------------------------------


def test_garch_h1_variance_is_reproducible_by_hand():
    """ExpandableCalc : var_h1 = ω + α·ε_T² + β·σ_T², sans relancer l'optimiseur."""
    returns = _usd_returns()["EOG"]
    fitted = fit_garch([returns[d] for d in sorted(returns)])

    assert fitted["degraded_reason"] is None
    manual = (
        fitted["omega"]
        + fitted["alpha"] * fitted["last_shock_squared"]
        + fitted["beta"] * fitted["last_variance"]
    )
    assert manual == pytest.approx(fitted["variance_h1"], rel=1e-12)

    # Et la volatilité servie est bien la racine annualisée de cette variance.
    assert fitted["volatility"]["daily_pct"] == pytest.approx(
        math.sqrt(fitted["variance_h1"])
    )
    assert fitted["volatility"]["annualized_pct"] == pytest.approx(
        fitted["volatility"]["daily_pct"] * math.sqrt(ANNUALIZATION_FACTOR)
    )


def test_garch_on_a_real_series_lands_on_the_measured_parameters():
    returns = _usd_returns()["EOG"]
    fitted = fit_garch([returns[d] for d in sorted(returns)])

    assert fitted["convergence_flag"] == 0
    assert fitted["omega"] == pytest.approx(0.039235, rel=1e-3)
    assert fitted["alpha"] == pytest.approx(0.042077, rel=1e-3)
    assert fitted["beta"] == pytest.approx(0.948446, rel=1e-3)
    assert fitted["persistence"] == pytest.approx(0.990523, rel=1e-4)
    assert fitted["volatility"]["annualized_pct"] == pytest.approx(35.93, rel=1e-3)


def test_garch_is_null_below_min_sessions():
    returns = _usd_returns()["EOG"]
    days = sorted(returns)[-(MIN_SESSIONS_GARCH - 1) :]
    fitted = fit_garch([returns[d] for d in days])
    assert fitted == {"degraded_reason": "insufficient_history"}


def test_parameter_guards_reject_the_measured_degenerate_fit():
    """Les valeurs sont celles mesurées en Phase 0 §4.5, flag de convergence à 0."""
    n = 1254
    assert passes_parameter_guards(0.00752, 7.674253987032144e-10, 1.0, n) is False
    assert passes_parameter_guards(0.02843, 0.0, 1.0, n) is False  # α nul
    assert passes_parameter_guards(0.0, 0.05, 0.90, n) is False  # ω nul
    assert passes_parameter_guards(0.04, 0.05, 0.96, n) is False  # α+β = 1,01
    assert passes_parameter_guards(0.05, 0.05, 0.94, n) is True  # α+β = 0,99 < 1
    assert passes_parameter_guards(0.039235, 0.042077, 0.948446, n) is True


def test_parameter_guards_reject_a_half_life_longer_than_the_sample():
    """D36-0 : `α+β > 0,5^(1/n)`, soit 0,999447 à n = 1 254."""
    # AIXA en USD, servi en production : α+β = 0,999999999904, « long terme » 160 412 %.
    assert passes_parameter_guards(0.001, 0.006739, 0.993261 - 1e-10, 1273) is False
    assert passes_parameter_guards(0.01, 0.05, 0.9494, 1254) is True  # 0,9994
    assert passes_parameter_guards(0.01, 0.05, 0.9495, 1254) is False  # 0,9995
    # La borne dépend de la fenêtre : la même persistance passe sur une plus longue.
    assert passes_parameter_guards(0.01, 0.05, 0.9495, 2000) is True


@pytest.mark.parametrize(
    "symbol, currency, reason",
    [("AIXA.DE", "EUR", "degenerate_fit"), ("EOG", "USD", None)],
)
def test_garch_on_the_frozen_d36_series(symbol, currency, reason):
    """Gel D36-0 : AIXA en USD collé à sa borne, EOG (0,9892) gardée."""
    frozen = json.loads(D36_FROZEN.read_text(encoding="utf-8"))
    closes = {
        date.fromisoformat(d): c
        for d, c in frozen["series"][symbol]["closes"].items()
    }
    usd, _ = convert_to_usd(closes, currency, frozen["eurusd_ecb"])
    returns = simple_returns(usd)

    fitted = fit_garch([returns[d] for d in sorted(returns)])

    assert fitted["degraded_reason"] == reason
    if reason:
        # Le bloc entier : ni long terme, ni prévision à un jour (C4 de D36-0).
        assert fitted == {"degraded_reason": reason}


def test_unconditional_volatility_stays_finite_under_the_persistence_guard():
    returns = _usd_returns()["AIXA"]
    fitted = fit_garch([returns[d] for d in sorted(returns)])
    assert fitted["persistence"] < 1.0
    expected = math.sqrt(
        fitted["omega"] / (1 - fitted["persistence"]) * ANNUALIZATION_FACTOR
    )
    assert fitted["unconditional_annualized_pct"] == pytest.approx(expected)


# --- Assemblage complet, toujours hors réseau --------------------------------


def _assembled() -> dict:
    service = RiskService(cache=FakeCache(), yfinance=None, ecb=None)
    positions = [
        {"ticker": "EOG", "currency": "USD", "quantity_held": 0.37901706},
        {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.00136051},
    ]
    return service._assemble(
        positions,
        ["EOG", "AIXA.DE"],
        [_closes("closes_EOG.json"), _closes("closes_AIXA_DE.json")],
        _rates(),
        date(2026, 8, 19),
    )


def test_full_payload_serves_both_blocks_non_null():
    payload = _assembled()

    assert payload["base_currency"] == "USD"
    assert payload["as_of"] == "2026-08-19"
    assert payload["portfolio"]["degraded_reason"] is None
    assert payload["portfolio"]["volatility"]["annualized_pct"] > 0
    for ticker in ("EOG", "AIXA"):
        block = payload["garch"][ticker]
        assert block["degraded_reason"] is None
        assert block["volatility"]["annualized_pct"] > 0
        assert block["sessions_used"] >= MIN_SESSIONS_GARCH


def test_weights_come_from_as_of_market_values_and_sum_to_one():
    payload = _assembled()
    rows = {row["ticker"]: row for row in payload["positions"]}

    assert sum(row["weight"] for row in payload["positions"]) == pytest.approx(1.0)
    for row in payload["positions"]:
        assert row["market_value_usd"] == pytest.approx(
            row["quantity"] * row["close_usd"]
        )
        assert row["priced_at"] == row["last_session"]

    # La ligne EUR est valorisée au taux du jour de sa dernière séance close.
    aixa = rows["AIXA"]
    assert aixa["close_usd"] == pytest.approx(
        aixa["close_native"] * _rates()[aixa["last_session"]]
    )


def test_a_dead_price_source_degrades_its_line_not_the_response():
    service = RiskService(cache=FakeCache(), yfinance=None, ecb=None)
    positions = [
        {"ticker": "EOG", "currency": "USD", "quantity_held": 0.379},
        {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.001},
    ]
    payload = service._assemble(
        positions,
        ["EOG", "AIXA.DE"],
        [_closes("closes_EOG.json"), None],  # AIXA : source en panne
        _rates(),
        date(2026, 8, 19),
    )

    rows = {row["ticker"]: row for row in payload["positions"]}
    assert rows["AIXA"]["degraded_reason"] == "source_unavailable"
    assert rows["AIXA"]["market_value_usd"] is None
    assert rows["EOG"]["degraded_reason"] is None
    assert payload["garch"]["AIXA"]["degraded_reason"] == "source_unavailable"
    assert payload["garch"]["EOG"]["degraded_reason"] is None
    # Une seule ligne survivante : pas de covariance possible, dit franchement.
    assert payload["portfolio"]["degraded_reason"] == "insufficient_positions"
    # Le poids de la ligne morte est null, pas 0 — elle n'a pas disparu du
    # portefeuille, on ne sait simplement pas la valoriser.
    assert rows["AIXA"]["weight"] is None
    assert rows["EOG"]["weight"] == pytest.approx(1.0)


def test_every_null_block_is_null_everywhere_never_partially_zero():
    service = RiskService(cache=FakeCache(), yfinance=None, ecb=None)
    payload = service._assemble(
        [{"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.0}],
        ["AIXA.DE"],
        [_closes("closes_AIXA_DE.json")],
        None,  # taux ECB indisponibles
        date(2026, 8, 19),
    )
    row = payload["positions"][0]
    garch = payload["garch"]["AIXA"]

    assert row["degraded_reason"] == "fx_unavailable"
    assert garch["degraded_reason"] == "fx_unavailable"
    for field in ("omega", "alpha", "beta", "persistence", "variance_h1"):
        assert garch[field] is None
    assert garch["volatility"] == {"daily_pct": None, "annualized_pct": None}
    assert payload["fx"]["available"] is False


# --- Cache -------------------------------------------------------------------


def test_risk_cache_key_carries_a_shape_version():
    positions = [{"ticker": "EOG", "currency": "USD", "quantity_held": 1.0}]
    key = build_cache_key(positions, date(2026, 8, 19))
    assert PORTFOLIO_SHAPE_VERSION.upper() in key.split(":")
    assert "2026-08-19" in key


def test_cache_key_rotates_on_a_new_session_and_on_a_new_position():
    base = [{"ticker": "EOG", "currency": "USD", "quantity_held": 1.0}]
    day = date(2026, 8, 19)

    assert build_cache_key(base, day) == build_cache_key(base, day)
    assert build_cache_key(base, day) != build_cache_key(base, day + timedelta(days=1))

    moved = [{"ticker": "EOG", "currency": "USD", "quantity_held": 1.5}]
    assert build_cache_key(base, day) != build_cache_key(moved, day)


def test_fingerprint_ignores_order_and_prices():
    left = [
        {"ticker": "EOG", "currency": "USD", "quantity_held": 1.0, "pru": 100.0},
        {"ticker": "AIXA", "currency": "EUR", "quantity_held": 2.0, "pru": 40.0},
    ]
    right = [
        {"ticker": "AIXA", "currency": "EUR", "quantity_held": 2.0, "pru": 999.0},
        {"ticker": "EOG", "currency": "USD", "quantity_held": 1.0, "pru": 1.0},
    ]
    assert positions_fingerprint(left) == positions_fingerprint(right)


# --- Provenance du change : deux sources assumées, toutes deux nommées -------


def test_risk_names_its_fx_source_and_dates_the_fixing_it_used():
    """`/risk` convertit au fixing ECB, et dit lequel.

    Décision actée : `/summary` (spot yfinance) et `/risk` (fixing ECB) gardent
    chacun leur taux — deux questions différentes, pas un défaut. Les deux
    payloads exposent désormais `fx_source` et `fx_as_of` sous les mêmes noms,
    pour que l'écart se lise au lieu de se déduire.
    """
    payload = _assembled()
    rates = _rates()

    assert payload["fx_source"] == "ECB"
    # Le dernier fixing <= `as_of`, PAS le dernier de la série chargée. Cette
    # assertion portait `max(rates)` et encodait donc le défaut : la fixture
    # s'arrêtait alors à `as_of`, ce qui rendait les deux expressions égales.
    assert payload["fx_as_of"] == "2026-08-19"
    assert payload["fx_as_of"] != max(rates)
    assert max(rates) == "2026-08-20"
    # Le bloc descriptif reste, il documente la source ; `fx_source` est le
    # champ partagé avec `/summary`.
    assert payload["fx"]["source"] == "ECB"


def test_the_fixing_date_is_a_date_that_exists_in_the_series():
    """Pas `as_of`, pas la date du jour : une date réellement publiée.

    L'ECB ne publie ni le week-end ni les jours fériés TARGET. Un `as_of` au
    samedi convertirait par le fixing du vendredi ; afficher le samedi
    laisserait croire à un fixing qui n'existe pas. Ce champ est vérifiable
    dans la série.
    """
    payload = _assembled()
    rates = _rates()

    assert payload["fx_as_of"] in rates
    assert payload["fx_as_of"] <= payload["as_of"]


def test_a_portfolio_without_any_fx_has_a_null_fixing_date():
    """Aucun taux chargé -> `null`, jamais une date par défaut.

    C'est le cas nominal d'un portefeuille 100 % USD : aucune conversion n'a
    lieu, donc aucun fixing n'a été utilisé, donc il n'y a rien à dater.
    """
    service = RiskService(cache=FakeCache(), yfinance=None, ecb=None)
    payload = service._assemble(
        [{"ticker": "EOG", "currency": "USD", "quantity_held": 1.0}],
        ["EOG"],
        [_closes("closes_EOG.json")],
        None,
        date(2026, 8, 19),
    )

    assert payload["fx_as_of"] is None
    assert payload["fx_source"] == "ECB"
    assert payload["fx"]["available"] is False


def test_the_shape_bump_is_what_protects_the_seven_day_cache():
    """`/risk` est caché 7 jours AVEC sa version de forme dans la clé.

    Ajouter deux champs sans bumper aurait servi l'ancienne forme à tout
    portefeuille déjà chaud jusqu'à expiration — le défaut des PR #18/#19.
    `/summary`, lui, n'est pas caché et n'a pas eu à bumper : la règle est
    « bumper quand la version protège un cache », pas « bumper à chaque
    champ ».

    L'épingle n'est plus littérale, et c'est la leçon de
    `test_the_dca_version_is_INDEPENDENT_of_the_summary_one` : écrite
    `== "v6"`, elle tombait sur le bump suivant (v7, la décomposition
    d'Euler — `docs/portfolio-risk-contribution.md`) et mesurait le NUMÉRO au
    lieu de l'INTENTION. Ce qui doit tenir à tous les numéros : la version du
    MODULE est celle qui entre dans la clé, et c'est vérifié en la lisant au
    lieu de la recopier.
    """
    positions = [{"ticker": "EOG", "currency": "USD", "quantity_held": 1.0}]
    parts = build_cache_key(positions, date(2026, 8, 19)).split(":")
    assert PORTFOLIO_SHAPE_VERSION.upper() in parts
    # Et aucune version PÉRIMÉE ne traîne dans la clé : un bump qui laisserait
    # l'ancienne valeur quelque part ne protégerait rien.
    stale = {f"V{n}" for n in range(1, 20)} - {PORTFOLIO_SHAPE_VERSION.upper()}
    assert not stale & set(parts)


def test_a_fixing_later_than_the_reference_session_is_never_named():
    """Le défaut du chantier 5, corrigé ici — et sa reproduction exacte.

    La série ECB est chargée jusqu'à `cutoff` ; `as_of` est borné par
    l'intersection des séries de PRIX. Les deux se séparent dès qu'une place
    a pris du retard, et c'était le cas mesuré en prod le 20/08 : série au
    20/08, `as_of` au 19/08, champ annonçant un fixing du 20/08.

    Un payload ne peut pas dater sa conversion APRÈS sa propre séance de
    référence.
    """
    payload = _assembled()

    assert payload["fx_as_of"] <= payload["as_of"]
    assert max(_rates()) > payload["as_of"], (
        "la fixture doit dépasser `as_of`, sinon ce test est vrai par "
        "construction — c'est précisément le faux vert corrigé ici"
    )


@pytest.mark.parametrize(
    ("as_of", "expected"),
    [
        ("2026-08-20", "2026-08-20"),   # fixing du jour même
        ("2026-08-19", "2026-08-19"),   # fixing du jour même
        ("2026-08-16", "2026-08-14"),   # samedi -> vendredi précédent
        ("2026-08-15", "2026-08-14"),   # ECB ne publie pas ce jour-là
        ("2021-08-17", None),           # antérieur au premier fixing chargé
    ],
    ids=["jour-ouvre", "veille", "samedi", "ferie", "avant-la-serie"],
)
def test_the_fixing_lookup_walks_backwards_only(as_of: str, expected: str | None):
    """Recule jusqu'au dernier fixing publié, n'avance jamais.

    L'ECB ne publie ni les week-ends ni les jours fériés TARGET. Prendre le
    fixing le PLUS PROCHE dans les deux sens nommerait un taux postérieur à
    la séance, qui n'a pas pu servir à la convertir.
    """
    result = _last_fixing_on_or_before(_rates(), date.fromisoformat(as_of))
    assert result == expected


def test_no_rates_at_all_gives_null_not_a_crash():
    """Portefeuille 100 % USD : aucun taux chargé, donc rien à dater."""
    assert _last_fixing_on_or_before(None, date(2026, 8, 19)) is None
    assert _last_fixing_on_or_before({}, date(2026, 8, 19)) is None


# --- La devise de COMPTE : ce qu'un porteur en euros a réellement vécu -------


def test_the_account_conversion_divides_where_the_usd_one_multiplies():
    """Miroir exact : `close_eur = close_usd / taux`, sur le PRIX.

    Le taux ECB est en USD par EUR. Le contrôle porte sur une séance précise
    plutôt que sur une volatilité : une erreur de SENS (multiplier au lieu de
    diviser) ne se verrait pas sur un écart-type, qui resterait du même ordre
    de grandeur.
    """
    closes = _closes("closes_EOG.json")
    rates = _rates()
    converted, _ = convert_to_eur(closes, "USD", rates)

    day = min(converted)
    assert converted[day] == pytest.approx(closes[day] / rates[day.isoformat()])
    # Et le sens inverse redonne le prix de départ.
    back, _ = convert_to_usd(
        {day: converted[day]}, "EUR", {day.isoformat(): rates[day.isoformat()]}
    )
    assert back[day] == pytest.approx(closes[day])


def test_a_euro_line_is_left_literally_untouched_by_the_account_conversion():
    """Pas « à 1e-12 près » : les mêmes valeurs, sans aucune arithmétique.

    C'est ce qui rend le contrôle AIXA plus bas EXACT. Une conversion qui
    multiplierait par 1,0 rendrait des valeurs égales à l'affichage et
    différentes au dernier bit sur certaines séances.
    """
    closes = _closes("closes_AIXA_DE.json")

    assert convert_to_eur(closes, "EUR", _rates()) == (closes, [])
    # Et sans aucun taux non plus : une ligne en euros n'a pas besoin de l'ECB.
    assert convert_to_eur(closes, "EUR", None) == (closes, [])


def test_the_sessions_lost_to_the_account_conversion_change_side():
    """12 séances sur la ligne USD, 0 sur la ligne XETRA.

    Mesuré en Phase 0 sur les 4 lignes réelles : ce sont exactement les jours
    ouvrés du NYSE où TARGET est fermé — lundi de Pâques, 1er mai,
    26 décembre. Jusqu'ici c'était la ligne XETRA qui payait la conversion
    dollar et les lignes USD qui ne payaient rien ; en euros c'est l'inverse.
    Le coût change de CÔTÉ, pas de nature.
    """
    converted, missing_usd = convert_to_eur(_closes("closes_EOG.json"), "USD", _rates())
    _, missing_eur = convert_to_eur(_closes("closes_AIXA_DE.json"), "EUR", _rates())

    assert len(missing_usd) == 12
    assert missing_eur == []
    # Aucun week-end : ce sont bien des séances ouvrées sans fixing.
    assert all(d.weekday() < 5 for d in missing_usd)
    # Et elles sont ABSENTES de la série, ni interpolées ni reportées.
    assert not (set(missing_usd) & set(converted))


def test_a_session_without_a_fixing_is_never_carried_forward_in_a_dispersion():
    """`backward_lookup` est la règle de `/portfolio/history`, PAS celle-ci.

    Reporter le taux de la veille fabriquerait un rendement de change
    exactement nul une séance où le marché a bougé, puis un rendement double
    le lendemain. Le test monte cette variante fautive pour la comparer : elle
    porte 12 observations de PLUS, et ce sont celles qui n'ont pas eu lieu.
    """
    closes = _closes("closes_EOG.json")
    rates = _rates()
    served, missing = convert_to_eur(closes, "USD", rates)

    carried, last = {}, None
    for day in sorted(closes):
        last = rates.get(day.isoformat(), last)
        if last:
            carried[day] = closes[day] / last

    assert len(carried) - len(served) == len(missing) == 12
    assert missing[0] in carried and missing[0] not in served


def test_each_line_serves_two_views_and_never_the_dollar_one():
    """`native` et `eur`, pas de troisième — et aucun `fx_contribution`.

    Arbitrage de `pr20_phase0.md` §7 : la vue dollar par ligne est égale à
    `native` sur toute ligne déjà en dollars — trois sur quatre du
    portefeuille réel — et sur la quatrième elle ne répond à la question de
    personne. Quant à la contribution du change, elle n'est pas additive : la
    quadrature se trompe de +1,55 point sur RIO, davantage que l'effet qu'elle
    prétend décomposer.
    """
    payload = _assembled()
    for row in payload["positions"]:
        assert set(row["volatility_annualized_pct"]) == {"native", "eur"}
        assert set(row["volatility_sessions"]) == {"native", "eur"}
    assert "fx_contribution" not in json.dumps(payload)


def test_the_measured_volatilities_of_both_views():
    """Les deux vues sur les fixtures figées. Chiffres MESURÉS, pas choisis.

    Mêmes quantités que les huit chiffres de `pr20_phase0.md` §2, calculées
    ici sur la fenêtre des fixtures — qui s'arrête au 2026-08-19 — et non sur
    la fenêtre glissante de la mesure en ligne. Les nombres diffèrent donc de
    celle-ci, et c'est voulu : un test hors ligne ne peut pas épingler une
    fenêtre qui bouge à chaque séance.
    """
    rows = {row["ticker"]: row for row in _assembled()["positions"]}

    eog = rows["EOG"]["volatility_annualized_pct"]
    assert eog["native"] == pytest.approx(32.791957051526396, abs=1e-9)
    assert eog["eur"] == pytest.approx(33.538284378161215, abs=1e-9)
    assert rows["EOG"]["volatility_sessions"] == {"native": 1253, "eur": 1241}
    assert rows["EOG"]["fx_sessions_dropped_eur"] == 12
    # La ligne USD monte en euros ICI — mais le signe n'est pas une règle :
    # mesuré en Phase 0, RIO BAISSE de 0,57 point sur la même conversion.
    assert eog["eur"] > eog["native"]

    aixa = rows["AIXA"]["volatility_annualized_pct"]
    assert aixa["native"] == pytest.approx(52.13934500141014, abs=1e-9)
    assert rows["AIXA"]["volatility_sessions"] == {"native": 1272, "eur": 1272}
    assert rows["AIXA"]["fx_sessions_dropped_eur"] == 0


def test_the_euro_line_is_IDENTICAL_in_both_views_and_that_is_the_control():
    """AIXA : `eur == native` au bit, pas à la tolérance près.

    C'est LE contrôle de la méthode. La ligne cote en euros et le porteur
    compte en euros : si les deux vues différaient d'un chiffre, la conversion
    ferait quelque chose là où elle ne doit rien faire.

    Le contrôle SYMÉTRIQUE montre le défaut que la PR referme : la même ligne
    est mesurée en dollars par `portfolio`, donc avec l'EUR/USD dedans.
    Mesuré en Phase 0 sur la fenêtre en ligne, 53,3386 % servi contre
    52,0101 % vécu — 1,33 point d'EUR/USD affiché sur une ligne en euros à un
    porteur en euros.
    """
    payload = _assembled()
    views = next(
        r for r in payload["positions"] if r["ticker"] == "AIXA"
    )["volatility_annualized_pct"]

    assert views["eur"] == views["native"]
    assert views["eur"] - views["native"] == 0.0

    usd_annualized = payload["portfolio"]["volatility_daily_pct_by_ticker"][
        "AIXA"
    ] * math.sqrt(ANNUALIZATION_FACTOR)
    assert usd_annualized > views["native"]
    assert usd_annualized != pytest.approx(views["native"], abs=1e-6)


def test_the_volatility_helper_matches_the_covariance_blocks_own_convention():
    """`ddof=1` et `√252`, sinon les deux chiffres ne se liraient pas ensemble.

    Le test compare le helper au BLOC plutôt qu'à une constante : un
    changement de convention dans l'un casse alors la comparaison, au lieu de
    laisser deux nombres diverger en silence.
    """
    returns = _usd_returns()
    block = covariance_block(returns, {"EOG": 0.5, "AIXA": 0.5}, ["EOG", "AIXA"])
    sessions = intersect_sessions(returns, ["EOG", "AIXA"])
    restricted = {d: returns["EOG"][d] for d in sessions}

    from_block = block["volatility_daily_pct_by_ticker"]["EOG"] * math.sqrt(
        ANNUALIZATION_FACTOR
    )
    assert annualized_volatility_pct(restricted) == pytest.approx(from_block, abs=1e-9)


def test_the_volatility_helper_refuses_to_measure_below_two_observations():
    """Une observation n'a pas de dispersion. `None`, jamais `0.0`."""
    assert annualized_volatility_pct({}) is None
    assert annualized_volatility_pct({date(2026, 8, 19): 0.01}) is None


# --- Le second bloc de covariance, en devise de compte ----------------------


def test_the_euro_portfolio_block_is_not_a_rescaling_of_the_dollar_one():
    """Même fonction, autre série — et la MATRICE bouge, pas que l'échelle.

    C'est ce qui justifie un second bloc plutôt qu'un facteur appliqué au
    premier : sur les fixtures, la corrélation EOG/AIXA passe de +0,0038 à
    −0,0248, donc change de SIGNE. Sur les 4 lignes réelles (Phase 0 §6.3),
    RIO/AIXA passe de +0,2220 à +0,1705.
    """
    payload = _assembled()
    usd, eur = payload["portfolio"], payload["portfolio_eur"]

    assert usd["volatility"]["annualized_pct"] == pytest.approx(
        30.132310614709645, abs=1e-9
    )
    assert eur["volatility"]["annualized_pct"] == pytest.approx(
        29.476403585608423, abs=1e-9
    )
    assert usd["correlation"][0][1] == pytest.approx(0.003829050220421826, abs=1e-12)
    assert eur["correlation"][0][1] == pytest.approx(-0.02481661973532173, abs=1e-12)
    # Le signe change : aucun facteur d'échelle ne fait ça.
    assert usd["correlation"][0][1] > 0 > eur["correlation"][0][1]


def test_both_covariance_blocks_carry_the_same_shape():
    """Qui sait lire `portfolio` sait lire `portfolio_eur`, sans rien apprendre."""
    payload = _assembled()
    assert set(payload["portfolio"]) == set(payload["portfolio_eur"])
    assert payload["portfolio"]["tickers"] == payload["portfolio_eur"]["tickers"]
    assert payload["portfolio_eur"]["degraded_reason"] is None


def test_the_weights_move_only_when_the_two_lines_close_on_different_days():
    """`weight_eur` est servi à part parce qu'il n'est PAS toujours `weight`.

    Sur les 4 lignes réelles (Phase 0 §6.3), les deux jeux de poids sont
    identiques aux six décimales — un fixing unique divise numérateur et
    dénominateur, l'invariance est exacte. Il aurait été tentant d'en conclure
    qu'un seul champ suffisait.

    **Les fixtures le réfutent, et c'est le cas qu'il fallait tester.** EOG
    clôture au 2026-08-19, AIXA au 2026-08-18 : deux fixings, donc deux jeux
    de poids. Un jour férié d'un seul côté suffit à produire l'écart, et il
    vaut ici 0,06 point.

    Ce que le test vérifie n'est donc pas une égalité mais l'ARITHMÉTIQUE qui
    la rompt : le rapport des deux rapports de poids vaut exactement le
    rapport des deux fixings.
    """
    payload = _assembled()
    rows = {row["ticker"]: row for row in payload["positions"]}
    rates = _rates()

    assert rows["EOG"]["last_session"] != rows["AIXA"]["last_session"]
    assert sum(r["weight_eur"] for r in payload["positions"]) == pytest.approx(1.0)
    assert sum(r["weight"] for r in payload["positions"]) == pytest.approx(1.0)

    ratio_eur = rows["EOG"]["weight_eur"] / rows["AIXA"]["weight_eur"]
    ratio_usd = rows["EOG"]["weight"] / rows["AIXA"]["weight"]
    expected = (
        rates[rows["AIXA"]["last_session"]] / rates[rows["EOG"]["last_session"]]
    )
    assert ratio_eur / ratio_usd == pytest.approx(expected, rel=1e-12)

    # L'écart est réel et lisible, pas un dernier bit.
    assert abs(rows["EOG"]["weight_eur"] - rows["EOG"]["weight"]) > 1e-4


def test_the_payload_names_which_currency_measures_what():
    """`base_currency` MESURE, `account_currency` est celle du PORTEUR.

    Servir la première sans nommer la seconde est ce qui a fait afficher
    53,34 % sur une ligne en euros à un porteur en euros. `garch_measured_in`
    dit la dette dans le payload, pas seulement en commentaire.
    """
    payload = _assembled()
    assert payload["base_currency"] == "USD"
    assert payload["account_currency"] == ACCOUNT_CURRENCY == "EUR"
    assert payload["garch_measured_in"] == "USD"


def test_a_degraded_line_carries_the_new_fields_as_null_never_absent():
    """Aucun champ partiel, aucun `0` de complaisance."""
    service = RiskService(cache=FakeCache(), yfinance=None, ecb=None)
    payload = service._assemble(
        [
            {"ticker": "EOG", "currency": "USD", "quantity_held": 0.379},
            {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.0},
        ],
        ["EOG", "AIXA.DE"],
        [_closes("closes_EOG.json"), None],
        _rates(),
        date(2026, 8, 19),
    )
    dead = next(r for r in payload["positions"] if r["ticker"] == "AIXA")
    assert dead["degraded_reason"] == "source_unavailable"
    assert dead["volatility_annualized_pct"] == {"native": None, "eur": None}
    assert dead["volatility_sessions"] == {"native": None, "eur": None}
    assert dead["fx_sessions_dropped_eur"] is None
    assert dead["weight_eur"] is None


def test_a_line_dropped_from_one_block_is_dropped_from_the_other():
    """L'ORDRE de la garde, verrouillé : une ligne EUR sans fixing sort des DEUX.

    `convert_to_eur` rend une ligne en euros telle quelle, même sans aucun
    taux : elle serait donc parfaitement mesurable côté euro alors qu'elle est
    `fx_unavailable` côté dollar. La laisser entrer dans le seul bloc euro lui
    donnerait un poids de 0 — elle n'a pas de valeur de marché — et surtout
    RÉTRÉCIRAIT l'intersection des séances pour toutes les autres lignes.
    """
    service = RiskService(cache=FakeCache(), yfinance=None, ecb=None)
    payload = service._assemble(
        [
            {"ticker": "EOG", "currency": "USD", "quantity_held": 0.379},
            {"ticker": "AIXA", "currency": "EUR", "quantity_held": 1.0},
        ],
        ["EOG", "AIXA.DE"],
        [_closes("closes_EOG.json"), _closes("closes_AIXA_DE.json")],
        None,  # aucun taux : la ligne EUR n'est pas convertible en dollars
        date(2026, 8, 19),
    )
    aixa = next(r for r in payload["positions"] if r["ticker"] == "AIXA")
    assert aixa["degraded_reason"] == "fx_unavailable"
    assert payload["portfolio_eur"]["tickers"] in (None, ["EOG"])
    assert payload["portfolio"]["tickers"] in (None, ["EOG"])
