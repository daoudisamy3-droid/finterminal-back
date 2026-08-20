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
    ANNUALIZATION_FACTOR,
    MIN_SESSIONS_GARCH,
    MIN_SESSIONS_PORTFOLIO,
    PORTFOLIO_SHAPE_VERSION,
    RiskService,
    _last_fixing_on_or_before,
    build_cache_key,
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
    assert passes_parameter_guards(0.00752, 7.674253987032144e-10, 1.0) is False
    assert passes_parameter_guards(0.02843, 0.0, 1.0) is False  # α nul
    assert passes_parameter_guards(0.0, 0.05, 0.90) is False  # ω nul
    assert passes_parameter_guards(0.04, 0.05, 0.96) is False  # α+β = 1,01
    assert passes_parameter_guards(0.05, 0.05, 0.94) is True  # α+β = 0,99 < 1
    assert passes_parameter_guards(0.039235, 0.042077, 0.948446) is True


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
    """
    assert PORTFOLIO_SHAPE_VERSION == "v4"
    positions = [{"ticker": "EOG", "currency": "USD", "quantity_held": 1.0}]
    assert "V4" in build_cache_key(positions, date(2026, 8, 19)).split(":")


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
