"""Tests des helpers purs d'enrichissement marchés."""

from datetime import date, datetime, timezone

import pytest

from app.services.markets_enrichment import (
    build_enriched_quote,
    compute_52w_position,
    compute_perf_n_back,
    compute_perf_ytd,
    fx_daily_closes,
    last_bar_before_weekly_close,
    weekend_quote_day,
)


def test_compute_perf_n_back_simple():
    closes = [100.0, 102.0, 104.0, 106.0, 108.0, 110.0]
    # 5 closes back -> base = closes[-6] = 100
    assert compute_perf_n_back(closes, 5) == pytest.approx(10.0, abs=1e-9)


def test_compute_perf_n_back_short_history_uses_oldest():
    closes = [100.0, 110.0]
    # n=5 mais on n'a que 2 closes : base = oldest = 100
    assert compute_perf_n_back(closes, 5) == pytest.approx(10.0, abs=1e-9)


def test_compute_perf_n_back_insufficient_data():
    assert compute_perf_n_back([], 5) is None
    assert compute_perf_n_back([100.0], 5) is None


def test_compute_perf_n_back_zero_base():
    assert compute_perf_n_back([0.0, 100.0], 1) is None


def test_compute_perf_ytd_starts_from_last_close_of_previous_year():
    closes = [
        ("2025-06-15", 90.0),
        ("2025-12-31", 95.0),
        ("2026-01-02", 100.0),  # 1er close de 2026 : n'est PAS la base (D230)
        ("2026-06-15", 110.0),
        ("2026-12-30", 120.0),  # close courant
    ]
    # Base = dernier close de 2025 (95) : (120 - 95) / 95, et non (120 - 100) / 100.
    assert compute_perf_ytd(closes) == pytest.approx((120 - 95) / 95 * 100.0, abs=1e-9)


def test_compute_perf_ytd_single_obs_in_year():
    closes = [("2025-12-31", 95.0), ("2026-01-02", 100.0)]
    # Le gain de la première séance compte : 5,26 % et non 0.
    assert compute_perf_ytd(closes) == pytest.approx((100 - 95) / 95 * 100.0, abs=1e-9)


def test_compute_perf_ytd_without_previous_year_close_is_none():
    # Aucune clôture de l'année d'avant : la base n'existe pas, `None` et non
    # la première séance de l'année.
    assert compute_perf_ytd([("2026-01-02", 100.0), ("2026-06-15", 110.0)]) is None


def test_compute_perf_ytd_cac40_2026_12_18():
    # Mesuré au MCP le 2026-12-18 (docs/phase0/ytd-base.json) : +0,06 %, pas -0,50 %.
    closes = [("2025-12-30", 8168.15), ("2025-12-31", 8149.5), ("2026-01-02", 8195.21), ("2026-12-18", 8154.31)]
    assert compute_perf_ytd(closes) == pytest.approx(0.0590, abs=1e-3)


def test_compute_perf_ytd_empty():
    assert compute_perf_ytd([]) is None


def test_compute_52w_position():
    assert compute_52w_position(50.0, 100.0, 0.0) == pytest.approx(50.0)
    assert compute_52w_position(0.0, 100.0, 0.0) == pytest.approx(0.0)
    assert compute_52w_position(100.0, 100.0, 0.0) == pytest.approx(100.0)
    # high == low -> indéfini
    assert compute_52w_position(100.0, 100.0, 100.0) is None


def test_build_enriched_quote_full():
    closes = [(f"2026-{m:02d}-15", float(100 + m)) for m in range(1, 13)]
    # closes : 12 valeurs ASC 101..112
    out = build_enriched_quote("^GSPC", closes, "USD")
    assert out is not None
    assert out["symbol"] == "^GSPC"
    assert out["price"] == 112.0
    assert out["price_date"] == "2026-12-15"
    # D59 : sans cotation officielle, plus de variation contre `closes[-2]`.
    # C'était le défaut lui-même (BZ=F -3,98 % servi contre +0,22 %) : cette
    # assertion valait 1,0 avant, elle épinglait le raccourci.
    assert out["previous_close"] is None
    assert out["change"] is None
    assert out["percent_change"] is None
    assert out["change_unavailable_reason"] == "official_quote_unavailable"
    assert out["high_52w"] == 112.0
    assert out["low_52w"] == 101.0
    assert out["position_in_52w_pct"] == pytest.approx(100.0)
    assert out["currency"] == "USD"
    assert len(out["sparkline_30d"]) == 12  # tout l'historique car < 30
    # YTD : aucune clôture de 2025 dans ces lignes, donc pas de base (D230).
    assert out["perf_ytd_pct"] is None


def test_build_enriched_quote_empty():
    assert build_enriched_quote("X", [], None) is None


# D59 — cas figés le 2026-11-28 vers 02:10 UTC (`docs/phase0/marches-variation.json`).


def test_session_missing_from_history_is_appended_from_official_quote():
    """^GDAXI : l'historique s'arrête au 26, la cotation officielle est du 27."""
    closes = [
        ("2026-11-24T00:00:00+01:00", 25017.810546875),
        ("2026-11-25T00:00:00+01:00", 24702.130859375),
        ("2026-11-26T00:00:00+01:00", 25215.51953125),
    ]
    quote = {
        "price": 25441.24,
        "previous_close": 25215.52,
        "time": 1795798800,
        "timezone": "Europe/Berlin",
    }
    out = build_enriched_quote("^GDAXI", closes, "EUR", quote)
    assert out["price"] == 25441.24
    assert out["price_date"] == "2026-11-27"
    assert out["price_time"] == "2026-11-27T17:00:00Z"
    assert out["previous_close"] == 25215.52
    assert out["percent_change"] == pytest.approx(0.8952, abs=1e-3)
    assert out["change_unavailable_reason"] is None
    # La série porte la séance du 27 : sparkline et 52 semaines finissent au cours servi.
    assert out["sparkline_30d"][-1] == 25441.24
    assert len(out["sparkline_30d"]) == 4
    assert out["high_52w"] == 25441.24


def test_holiday_gap_uses_official_previous_close_not_previous_row():
    """BZ=F : pas de ligne du 26 (Thanksgiving) ; la veille officielle est le 26."""
    closes = [
        ("2026-11-24T00:00:00-05:00", 91.4000015258789),
        ("2026-11-25T00:00:00-05:00", 94.61000061035156),
        ("2026-11-27T00:00:00-05:00", 90.83999633789062),
    ]
    quote = {
        "price": 90.84,
        "previous_close": 90.64,
        "time": 1795808698,
        "timezone": "America/New_York",
    }
    out = build_enriched_quote("BZ=F", closes, "USD", quote)
    assert out["percent_change"] == pytest.approx(0.2207, abs=1e-3)
    assert out["percent_change"] > 0  # servi à -3,98 % avant D59
    # Même séance : la ligne du jour est remplacée, pas doublée.
    assert out["sparkline_30d"] == [91.4000015258789, 94.61000061035156, 90.84]


def test_same_day_bar_is_replaced_by_official_price():
    """EURUSD=X : la barre du 27 vaut 1,09721, la cotation officielle 1,09385."""
    closes = [
        ("2026-11-26T00:00:00+00:00", 1.097008466720581),
        ("2026-11-27T00:00:00+00:00", 1.0972130298614502),
    ]
    quote = {
        "price": 1.0938525,
        "previous_close": 1.097454,
        "time": 1795818586,
        "timezone": "Europe/London",
    }
    out = build_enriched_quote("EURUSD=X", closes, "USD", quote)
    assert out["price"] == 1.0938525
    assert out["sparkline_30d"][-1] == 1.0938525
    assert out["percent_change"] == pytest.approx(-0.3282, abs=1e-3)


def test_missing_official_previous_close_yields_null_with_reason():
    closes = [("2026-11-26", 100.0), ("2026-11-27", 101.0)]
    quote = {"price": 101.0, "previous_close": None, "time": 1795798800, "timezone": "UTC"}
    out = build_enriched_quote("X", closes, "USD", quote)
    assert out["price"] == 101.0
    assert out["change"] is None
    assert out["percent_change"] is None
    assert out["previous_close"] is None
    assert out["change_unavailable_reason"] == "previous_close_unavailable"


# D103 — cas figés le samedi 2026-12-05 vers 19:12 UTC
# (`docs/phase0/devises-weekend.json`).

_EURJPY_CLOSES = [
    ("2026-12-02T00:00:00+00:00", 174.49899),
    ("2026-12-03T00:00:00+00:00", 174.14900),
    ("2026-12-04T00:00:00+00:00", 174.01700),
    ("2026-12-05T00:00:00+00:00", 173.25),
]
# Cotation officielle datée du samedi 05/12 à 14:06:47 UTC.
_EURJPY_SATURDAY = {
    "price": 173.25,
    "previous_close": 173.985,
    "time": 1796479607,
    "timezone": "Europe/London",
}


def test_saturday_quote_is_discarded_for_the_last_hourly_bar_before_the_close():
    quote = {
        **_EURJPY_SATURDAY,
        # Barre commencée le vendredi à 21:00 UTC (16:00 à New York).
        "last_traded": {"price": 173.951, "time": 1796418000},
    }
    out = build_enriched_quote("EURJPY=X", _EURJPY_CLOSES, "JPY", quote)
    assert out["price"] == 173.951
    assert out["price_date"] == "2026-12-04"
    assert out["price_time"] == "2026-12-04T21:00:00Z"
    # La barre quotidienne du vendredi est remplacée, celle du samedi retirée.
    assert out["sparkline_30d"] == [174.49899, 174.14900, 173.951]
    assert out["low_52w"] == 173.951  # 173,25 servi avant D103
    # La veille portée par la cotation de samedi n'est pas établie (K2) : null.
    assert out["previous_close"] is None
    assert out["change"] is None
    assert out["percent_change"] is None
    assert out["change_unavailable_reason"] == "weekend_quote_discarded"
    assert out["discarded_quote"] == {
        "price_date": "2026-12-05",
        "price": 173.25,
        "replaced_by": "last_hourly_bar_before_weekly_close",
    }


def test_saturday_quote_without_hourly_bar_falls_back_to_the_last_weekday_bar():
    out = build_enriched_quote("EURJPY=X", _EURJPY_CLOSES, "JPY", _EURJPY_SATURDAY)
    assert out["price"] == 174.01700
    assert out["price_date"] == "2026-12-04"
    assert out["price_time"] is None
    assert out["percent_change"] is None
    assert out["change_unavailable_reason"] == "weekend_quote_discarded"
    assert out["discarded_quote"]["replaced_by"] == "last_weekday_daily_bar"


def test_weekday_and_sunday_evening_quotes_discard_nothing():
    """Le change rouvre le dimanche à 17:00 à New York : après, rien n'est écarté."""
    closes = [("2026-12-04T00:00:00+00:00", 1.0813)]
    sunday = {
        "price": 1.0840,
        "previous_close": 1.0830,
        "time": 1796594400,  # 2026-12-06 22:00 UTC
        "timezone": "Europe/London",
    }
    out = build_enriched_quote("EURUSD=X", closes, "USD", sunday)
    assert out["price"] == 1.0840
    assert out["price_date"] == "2026-12-06"
    assert out["percent_change"] is not None
    assert out["discarded_quote"] is None


# D112 — cas figé le dimanche 2026-12-06 à 07:27 UTC
# (`docs/phase0/devises-dimanche.json`) : cotation officielle de `GBPUSD=X`
# datée du dimanche 06/12 à 02:48:12 UTC, 21:48 le samedi à New York.

_GBPUSD_CLOSES = [
    ("2026-12-02", 1.3012869358062744),
    ("2026-12-03", 1.297117829322815),
    ("2026-12-04", 1.2987350225448608),
]
_GBPUSD_SUNDAY_MORNING = {
    "price": 1.2988,
    "previous_close": 1.2973,
    "time": 1796525292,
    "timezone": "Europe/London",
}


def test_sunday_quote_before_the_reopening_is_discarded_like_saturday():
    quote = {
        **_GBPUSD_SUNDAY_MORNING,
        # T' : barre commencée le vendredi à 21:00 UTC (16:00 à New York).
        "last_traded": {"price": 1.2987350225448608, "time": 1796418000},
    }
    out = build_enriched_quote("GBPUSD=X", _GBPUSD_CLOSES, "USD", quote)
    assert out["price"] == 1.2987350225448608
    assert out["price_date"] == "2026-12-04"
    assert out["price_time"] == "2026-12-04T21:00:00Z"
    # Le dimanche ne compte plus comme une séance dans la courbe (1,2988 servi avant).
    assert out["sparkline_30d"] == [1.3012869358062744, 1.297117829322815, 1.2987350225448608]
    assert out["change"] is None
    assert out["previous_close"] is None
    assert out["change_unavailable_reason"] == "weekend_quote_discarded"
    assert out["discarded_quote"] == {
        "price_date": "2026-12-06",
        "price": 1.2988,
        "replaced_by": "last_hourly_bar_before_weekly_close",
    }


def test_weekend_quote_day_turns_at_17h_new_york_on_sunday():
    sunday = {"price": 1.0, "timezone": "Europe/London"}
    # 21:59:59 UTC = 16:59:59 à New York : marché fermé.
    assert weekend_quote_day({**sunday, "time": 1796594399}) == date(2026, 12, 6)
    # 22:00:00 UTC = 17:00 à New York : réouverture, rien n'est écarté.
    assert weekend_quote_day({**sunday, "time": 1796594400}) is None
    assert weekend_quote_day({**_EURJPY_SATURDAY}) == date(2026, 12, 5)


# D115 — cas figé le dimanche 2026-12-06 à 12:50 UTC
# (`docs/phase0/devises-apres-cloture.json`) : cotation officielle de
# `EURUSD=X` datée du vendredi 04/12 à 22:29:10 UTC, 17:29 à New York, après
# la clôture hebdomadaire.

_EURUSD_CLOSES = [
    ("2026-12-02", 1.0840108394622803),
    ("2026-12-03", 1.0821340084075928),
    ("2026-12-04", 1.0830715894699097),
]
_EURUSD_FRIDAY_AFTER_CLOSE = {
    "price": 1.083,
    "previous_close": 1.0821,
    "time": 1796423350,
    "timezone": "Europe/London",
    "instrument_type": "CURRENCY",
}


def test_friday_quote_after_the_weekly_close_is_discarded_like_saturday():
    quote = {
        **_EURUSD_FRIDAY_AFTER_CLOSE,
        # T' : barre commencée le vendredi à 21:00 UTC (16:00 à New York).
        "last_traded": {"price": 1.0830715894699097, "time": 1796418000},
    }
    out = build_enriched_quote("EURUSD=X", _EURUSD_CLOSES, "USD", quote)
    assert out["price"] == 1.0830715894699097
    assert out["price_date"] == "2026-12-04"
    assert out["price_time"] == "2026-12-04T21:00:00Z"
    assert out["sparkline_30d"] == [1.0840108394622803, 1.0821340084075928, 1.0830715894699097]
    assert out["change"] is None
    assert out["previous_close"] is None
    assert out["change_unavailable_reason"] == "weekend_quote_discarded"
    assert out["discarded_quote"] == {
        "price_date": "2026-12-04",
        "price": 1.083,
        "replaced_by": "last_hourly_bar_before_weekly_close",
    }


def test_weekend_quote_day_turns_at_17h_new_york_on_friday_for_currencies_only():
    friday = {**_EURUSD_FRIDAY_AFTER_CLOSE}
    # 21:59:59 UTC = 16:59:59 à New York : avant la clôture, rien n'est écarté.
    assert weekend_quote_day({**friday, "time": 1796421599}) is None
    # 22:00:00 UTC = 17:00 à New York : clôture hebdomadaire.
    assert weekend_quote_day({**friday, "time": 1796421600}) == date(2026, 12, 4)
    # Seul le change a été mesuré (D115-0) : un autre instrument garde son vendredi.
    assert weekend_quote_day({**friday, "instrument_type": "FUTURE"}) is None
    assert weekend_quote_day({**friday, "instrument_type": None}) is None
    # Un jeudi soir après 17:00 à New York : marché ouvert, rien n'est écarté.
    assert weekend_quote_day({**friday, "time": 1796336950}) is None


# D116 — cas figé le lundi 2026-12-07 à 22:06 UTC
# (`docs/phase0/devises-ligne-du-jour.json`) : 17:06 à New York, marché ouvert.
# La veille officielle est encore la clôture du vendredi.

_FX_17H = "last_hourly_bar_before_17h_new_york"
_EURUSD_MONDAY_CLOSES = [
    ("2026-11-27", 1.0937328338623047),
    ("2026-11-30", 1.0886130332946777),
    ("2026-12-01", 1.0860122442245483),
    ("2026-12-02", 1.0840108394622803),
    ("2026-12-03", 1.0821340084075928),
    ("2026-12-04", 1.0830715894699097),
    ("2026-12-07", 1.0874292850494385),
]
_EURUSD_MONDAY_EVENING = {
    "price": 1.0872,
    "previous_close": 1.083,
    "time": 1796681169,  # 2026-12-07 22:06:09 UTC
    "timezone": "Europe/London",
    "instrument_type": "CURRENCY",
}


def test_weekday_evening_fx_lines_stop_at_the_17h_close_and_the_price_stays_spot():
    out = build_enriched_quote(
        "EURUSD=X", _EURUSD_MONDAY_CLOSES, "USD", _EURUSD_MONDAY_EVENING, _FX_17H
    )
    # Le marché est ouvert : cours, heure et variation restent ceux du moment.
    assert out["price"] == 1.0872
    assert out["price_time"] == "2026-12-07T22:06:09Z"
    assert out["previous_close"] == 1.083
    assert out["percent_change"] == pytest.approx(0.38781, abs=1e-4)
    # Les lignes s'arrêtent à la clôture de 17:00 du jour, non remplacée.
    assert out["sparkline_30d"] == [v for _, v in _EURUSD_MONDAY_CLOSES]
    assert out["last_row"] == {
        "date": "2026-12-07", "value": 1.0874292850494385, "is_price": False,
    }
    assert out["perf_5d_pct"] == pytest.approx(-0.10874, abs=1e-5)  # -0,12980 servi avant


def test_weekday_evening_spot_outside_the_range_does_not_enter_it():
    spot = {**_EURUSD_MONDAY_EVENING, "price": 1.2}
    out = build_enriched_quote("EURUSD=X", _EURUSD_MONDAY_CLOSES, "USD", spot, _FX_17H)
    assert out["price"] == 1.2
    assert out["high_52w"] == 1.0937328338623047
    # La position est celle de la dernière ligne, donc jamais au-delà de 100 %.
    assert 0 <= out["position_in_52w_pct"] <= 100


def test_weekday_evening_without_the_day_s_close_never_adds_the_spot_as_a_close():
    out = build_enriched_quote(
        "EURUSD=X", _EURUSD_MONDAY_CLOSES[:-1], "USD", _EURUSD_MONDAY_EVENING, _FX_17H
    )
    assert out["price"] == 1.0872
    assert out["last_row"]["date"] == "2026-12-04"
    assert out["sparkline_30d"][-1] == 1.0830715894699097


@pytest.mark.parametrize(
    "change, basis",
    [
        ({"time": 1796680799}, _FX_17H),  # 21:59:59 UTC : avant 17:00 à New York
        ({"time": 1796688000}, _FX_17H),  # mardi 00:00 à Londres : séance du mardi
        ({"instrument_type": "FUTURE"}, "listed_contract"),  # non mesuré
        ({}, "fx_daily_bar_near_open"),  # aucune clôture de 17:00 à garder
    ],
)
def test_outside_the_weekday_evening_the_price_is_the_last_row(change, basis):
    quote = {**_EURUSD_MONDAY_EVENING, **change}
    out = build_enriched_quote("EURUSD=X", _EURUSD_MONDAY_CLOSES, "USD", quote, basis)
    assert out["sparkline_30d"][-1] == 1.0872
    assert out["last_row"] == {"date": out["price_date"], "value": 1.0872, "is_price": True}


def test_last_row_is_null_when_no_row_is_served():
    out = build_enriched_quote(
        "ZW=F", _EURUSD_MONDAY_CLOSES, "USD", None, "futures_contract_unavailable"
    )
    assert out["sparkline_30d"] == []
    assert out["last_row"] is None


def test_last_bar_before_weekly_close_reads_friday_from_a_friday_evening():
    utc = timezone.utc
    bars = [
        (datetime(2026, 12, 4, 21, tzinfo=utc), 1.0830715894699097),
        (datetime(2026, 12, 4, 22, tzinfo=utc), 1.0829542875289917),  # après 17:00
    ]
    assert last_bar_before_weekly_close(bars, date(2026, 12, 4)) == bars[0]


def test_last_bar_before_weekly_close_reads_friday_from_a_sunday():
    utc = timezone.utc
    bars = [
        (datetime(2026, 12, 4, 21, tzinfo=utc), 1.29874),
        (datetime(2026, 12, 4, 22, tzinfo=utc), 1.29880),  # posé après la clôture
    ]
    assert last_bar_before_weekly_close(bars, date(2026, 12, 6)) == bars[0]


def test_round_the_clock_instrument_keeps_its_saturday_quote():
    quote = {**_EURJPY_SATURDAY, "instrument_type": "CRYPTOCURRENCY"}
    out = build_enriched_quote("BTC-USD", _EURJPY_CLOSES, "USD", quote)
    assert out["price"] == 173.25
    assert out["price_date"] == "2026-12-05"
    assert out["discarded_quote"] is None


def test_last_bar_before_weekly_close_skips_points_posted_after_17h_new_york():
    utc = timezone.utc
    bars = [
        (datetime(2026, 12, 4, 20, tzinfo=utc), 173.999),
        (datetime(2026, 12, 4, 21, tzinfo=utc), 173.951),
        (datetime(2026, 12, 4, 22, tzinfo=utc), 173.996),  # posé après la clôture
        (datetime(2026, 12, 5, 14, tzinfo=utc), 173.25),
    ]
    assert last_bar_before_weekly_close(bars, date(2026, 12, 5)) == bars[1]
    # Aucune barre du vendredi : rien, jamais celle du jeudi.
    thursday = [(datetime(2026, 12, 3, 20, tzinfo=utc), 174.0)]
    assert last_bar_before_weekly_close(thursday, date(2026, 12, 5)) is None


def test_fx_daily_closes_take_the_last_hourly_bar_started_before_17h_new_york():
    """D105 : 17:00 à New York, heure d'hiver (21:00 UTC) comme d'été (20:00 UTC)."""
    utc = timezone.utc
    bars = [
        (datetime(2026, 7, 1, 19, tzinfo=utc), 1.1700),
        (datetime(2026, 7, 1, 20, tzinfo=utc), 1.1710),  # 16:00 NY (été) : retenue
        (datetime(2026, 7, 1, 21, tzinfo=utc), 1.1790),  # 17:00 NY : séance suivante
        (datetime(2026, 12, 4, 20, tzinfo=utc), 1.0800),
        (datetime(2026, 12, 4, 21, tzinfo=utc), 1.0810),  # 16:00 NY (hiver) : retenue
        (datetime(2026, 12, 4, 22, tzinfo=utc), 1.0899),  # posé après la clôture
        (datetime(2026, 12, 5, 14, tzinfo=utc), 1.0500),  # samedi
        (datetime(2026, 12, 6, 23, tzinfo=utc), 1.0820),  # dimanche soir : réouverture
    ]
    assert fx_daily_closes(bars) == [("2026-07-01", 1.1710), ("2026-12-04", 1.0810)]
    assert fx_daily_closes([]) == []


def test_closes_basis_is_served_as_given():
    closes = [("2026-12-03", 1.0), ("2026-12-04", 1.1)]
    assert build_enriched_quote("X", closes, "USD")["closes_basis"] == "daily_bar"
    out = build_enriched_quote("X", closes, "USD", closes_basis="fx_daily_bar_near_open")
    assert out["closes_basis"] == "fx_daily_bar_near_open"


def test_build_enriched_quote_sparkline_capped_to_30():
    closes = [(f"2026-01-{i+1:02d}", float(i)) for i in range(40)]
    out = build_enriched_quote("X", closes, "USD")
    assert len(out["sparkline_30d"]) == 30
    # 30 dernières valeurs
    assert out["sparkline_30d"][0] == 10.0
    assert out["sparkline_30d"][-1] == 39.0


# D120 — cas figés le dimanche 2026-12-06 à 21:16 UTC
# (`docs/phase0/variation-dimanche.json`).

_NATGAS_CLOSES = [("2026-12-03", 3.6589999198913574), ("2026-12-04", 3.584)]


def _natgas(**overrides):
    quote = {
        "price": 3.584,
        "previous_close": 3.584,
        "change_percent": -2.05,
        "time": 1796421597,  # vendredi 2026-12-04 21:59:57 UTC
        "timezone": "America/New_York",
        "instrument_type": "FUTURE",
        **overrides,
    }
    return build_enriched_quote("NG=F", _NATGAS_CLOSES, "USD", quote)


def test_previous_close_merged_with_the_price_uses_yahoo_change_percent():
    """NG=F servi à 0 % le dimanche, quand il a perdu 2,05 % le vendredi."""
    out = _natgas()
    assert out["percent_change"] == -2.05
    assert out["previous_close"] == pytest.approx(3.659, rel=2e-4)
    assert out["change"] == pytest.approx(-0.075, abs=1e-3)
    assert out["change_basis"] == "yahoo_change_percent"
    assert out["change_unavailable_reason"] is None


def test_truly_unchanged_price_stays_zero():
    out = _natgas(change_percent=0.0)
    assert (out["change"], out["percent_change"], out["previous_close"]) == (0.0, 0.0, 3.584)
    assert out["change_unavailable_reason"] is None


def test_merged_previous_close_without_change_percent_is_null_not_zero():
    out = _natgas(change_percent=None)
    assert out["change"] is None
    assert out["percent_change"] is None
    assert out["previous_close"] is None
    assert out["change_basis"] is None
    assert out["change_unavailable_reason"] == "previous_close_unavailable"


def test_distinct_previous_close_ignores_yahoo_change_percent():
    """Une veille distincte du cours reste la seule base : rien n'y change."""
    out = _natgas(previous_close=3.659, change_percent=12.0)
    assert out["percent_change"] == pytest.approx(-2.0497, abs=1e-3)
    assert out["previous_close"] == 3.659
    assert out["change_basis"] == "previous_close"


# D126 — cas figé le lundi 2026-12-07 à 01:20 UTC, dix minutes avant
# l'ouverture de Hong Kong (`docs/phase0/ouverture-indices.json`).

_HSI_CLOSES = [
    ("2026-12-02", 22663.349609375), ("2026-12-03", 22536.619140625),
    ("2026-12-04", 22272.51953125),
]


def _hang_seng(closes=_HSI_CLOSES, **overrides):
    quote = {
        "price": 22272.52,
        "previous_close": 22272.52,
        "change_percent": 0.0,
        "time": 1796371714,  # vendredi 2026-12-04 08:08:34 UTC
        "session_start": 1796607000,  # lundi 2026-12-07 01:30 UTC
        "timezone": "Asia/Hong_Kong",
        "instrument_type": "INDEX",
        **overrides,
    }
    return build_enriched_quote("^HSI", closes, "HKD", quote)


@pytest.mark.parametrize("change_percent", [0.0, None])
def test_index_waiting_for_its_first_price_reads_the_previous_row(change_percent):
    """Hang Seng servi à 0 % à l'ouverture, quand sa séance de vendredi a perdu 1,17 %."""
    out = _hang_seng(change_percent=change_percent)
    assert out["price_date"] == "2026-12-04"
    assert out["percent_change"] == pytest.approx(-1.1718, abs=1e-3)
    assert out["previous_close"] == 22536.619140625
    assert out["change"] == pytest.approx(-264.1, abs=0.01)
    assert out["change_basis"] == "previous_daily_row"
    assert out["change_unavailable_reason"] is None


def test_index_truly_flat_last_session_stays_zero():
    out = _hang_seng([("2026-12-03", 22272.51953125), ("2026-12-04", 22272.51953125)])
    assert (out["change"], out["percent_change"]) == (0.0, 0.0)
    assert out["change_unavailable_reason"] is None


def test_index_flat_inside_its_session_stays_zero():
    """Cours de la séance en cours, égal à la veille : le zéro est une mesure."""
    out = _hang_seng(time=1796607600)
    assert out["price_date"] == "2026-12-07"
    assert (out["change"], out["percent_change"]) == (0.0, 0.0)
    assert out["change_basis"] == "yahoo_change_percent"


def test_index_without_previous_row_is_null_not_zero():
    out = _hang_seng([("2026-12-04", 22272.51953125)])
    assert out["percent_change"] is None
    assert out["change"] is None
    assert out["previous_close"] is None
    assert out["change_basis"] is None
    assert out["change_unavailable_reason"] == "previous_close_unavailable"


# D145 — deux témoins sur trois (`docs/phase0/veille-indices.md`).

_ASX_CLOSES = [("2026-12-04", 9161.900390625), ("2026-12-07", 9142.099609375)]


def _asx(symbol="^AXJO", closes=_ASX_CLOSES, **overrides):
    quote = {
        "price": 9135.8,
        "previous_close": 9161.9,  # la clôture d'avant-hier
        "change_percent": -0.0689,
        "time": 1796707200,  # mardi 2026-12-08, 16:20 à Sydney
        "session_start": 1796770800,
        "timezone": "Australia/Sydney",
        "instrument_type": "INDEX",
        **overrides,
    }
    return build_enriched_quote(symbol, closes, "AUD", quote)


def test_index_with_a_two_days_old_previous_close_reads_the_previous_row():
    """ASX 200 servi à -0,285 % quand sa séance a perdu 0,069 %."""
    out = _asx()
    assert out["previous_close"] == 9142.099609375
    assert out["percent_change"] == pytest.approx(-0.0689, abs=1e-3)
    assert out["change_basis"] == "previous_daily_row"
    assert out["change_unavailable_reason"] is None


def test_index_keeps_the_previous_close_when_the_previous_row_is_missing():
    """La ligne de la veille disparaît à l'ouverture : veille et publié s'accordent."""
    out = _asx(previous_close=9142.1, closes=[("2026-12-03", 9100.0), _ASX_CLOSES[0]])
    assert out["previous_close"] == 9142.1
    assert out["change_basis"] == "previous_close"


def test_index_with_three_disagreeing_witnesses_is_null_and_named():
    """^NZ50 le 08/12 : 14 125,00, 14 024,28 et 13 991,82, aucun arbitre."""
    out = _asx(
        closes=[("2026-12-04", 14125.0), ("2026-12-07", 13991.82)],
        price=14045.18, previous_close=14125.0, change_percent=0.149,
    )
    assert (out["change"], out["percent_change"], out["previous_close"]) == (None, None, None)
    assert out["change_basis"] is None
    assert out["change_unavailable_reason"] == "previous_close_contradicted"


def test_index_without_published_percent_keeps_the_previous_close():
    """Deux témoins seulement : rien n'arbitre, rien ne change."""
    out = _asx(change_percent=None)
    assert out["previous_close"] == 9161.9
    assert out["change_basis"] == "previous_close"


def test_two_witnesses_rule_is_for_indices_only():
    """La règle n'est mesurée que sur les indices."""
    out = _asx(instrument_type="FUTURE")
    assert out["previous_close"] == 9161.9


# D209 — la séance absente des lignes (`docs/phase0/seance-manquante.md`).

_KOSPI_SESSIONS = ["2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11",
                   "2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"]
_KOSPI_CLOSES = [
    ("2026-12-08", 5328.41015625), ("2026-12-09", 5260.8798828125),
    ("2026-12-10", 5351.08984375), ("2026-12-11", 5064.31982421875),
    ("2026-12-14", 5131.240234375),
]


def _kospi(closes=_KOSPI_CLOSES, **overrides):
    """Séoul le 2026-12-16 à 01:58 UTC, tel que servi : la ligne du 15 manque."""
    quote = {
        "price": 4958.87, "previous_close": 5010.04, "change_percent": -1.02135,
        "time": 1797386300, "session_start": 1797379200, "timezone": "Asia/Seoul",
        "instrument_type": "INDEX", "sessions": _KOSPI_SESSIONS, **overrides,
    }
    return build_enriched_quote("^KS11", closes, "KRW", quote)


def test_missing_previous_session_is_filled_with_the_official_previous_close():
    out = _kospi()
    assert out["price_date"] == "2026-12-16"
    assert out["filled_session"] == {"date": "2026-12-15", "value": 5010.04}
    assert out["sparkline_30d"][-3:] == [5131.240234375, 5010.04, 4958.87]
    # Cinq séances avant le 16 : le 09, et non le 08.
    assert out["perf_5d_pct"] == pytest.approx((4958.87 / 5260.8798828125 - 1) * 100)
    assert out["performance_unavailable_reason"] is None


def test_complete_rows_are_not_filled():
    out = _kospi(closes=[*_KOSPI_CLOSES, ("2026-12-15", 5010.0400390625)])
    assert out["filled_session"] is None
    assert out["sparkline_30d"][-2:] == [5010.0400390625, 4958.87]


def test_two_missing_sessions_give_null_performances_with_a_reason():
    out = _kospi(closes=_KOSPI_CLOSES[:-1])
    assert out["filled_session"] is None
    assert (out["perf_5d_pct"], out["perf_1mo_pct"]) == (None, None)
    assert out["performance_unavailable_reason"] == "previous_session_missing"
    assert out["percent_change"] == pytest.approx(-1.0213, abs=1e-3)


@pytest.mark.parametrize("overrides", [
    {"change_percent": None},
    {"change_percent": 0.4},  # les métadonnées parlent encore d'une autre séance
    {"price": 5010.04, "change_percent": 0.0},  # veille confondue avec le cours
])
def test_unconfirmed_previous_close_never_fills_a_session(overrides):
    out = _kospi(**overrides)
    assert out["filled_session"] is None
    assert out["perf_5d_pct"] is None
    assert out["performance_unavailable_reason"] == "previous_session_missing"


def test_day_closed_by_the_exchange_but_open_in_the_calendar_changes_nothing():
    """^KS11, 2026-07-17 : fermé par KRX, la veille officielle est la dernière ligne."""
    out = _kospi(previous_close=5131.24, change_percent=-3.35923)
    assert out["filled_session"] is None
    assert out["performance_unavailable_reason"] is None
    assert out["perf_5d_pct"] is not None


def test_quote_without_sessions_is_unchanged():
    out = _kospi(sessions=None)
    assert out["filled_session"] is None
    assert out["performance_unavailable_reason"] is None


def test_future_before_its_session_keeps_the_yahoo_percent():
    """D120 n'est pas touchée : le contrat à terme garde le pourcentage publié."""
    out = _natgas(session_start=1796600000)
    assert out["percent_change"] == -2.05
    assert out["change_basis"] == "yahoo_change_percent"
    assert _natgas(session_start=1796600000, change_percent=0.0)["percent_change"] == 0.0
