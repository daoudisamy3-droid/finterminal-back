"""D147 — la sonde juge ce qu'elle dit juger (hors réseau)."""

from datetime import datetime, timezone

from scripts import measure_veille_sans_cours as probe

DAY = "2026-12-10"
# Xetra ferme à 16:30 UTC le 10/12.
AFTER_BELL = datetime(2026, 12, 10, 16, 35, tzinfo=timezone.utc).timestamp()
BEFORE_BELL = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc).timestamp()


def read(symbol, read_at, close, quote_close=10.0, quote_time=AFTER_BELL):
    return {
        "symbol": symbol,
        "read_at": read_at,
        "place": "GER",
        "tz": "Europe/Berlin",
        "rows": [{"date": DAY, "open": close, "high": close, "low": close,
                  "close": close, "volume": 1.0}],
        "quote": {"open": 10.0, "high": 10.0, "low": 10.0,
                  "close": quote_close, "time": quote_time},
    }


def frozen(count, **quote):
    symbols = [f"T{i}.DE" for i in range(count)]
    return {
        "panel": {s: "tire" for s in symbols},
        "reads": [read(s, "2026-12-11T06:00:00Z", None, **quote) for s in symbols]
        + [read(s, "2026-12-11T12:00:00Z", 10.0) for s in symbols],
    }


def test_sans_couverture_aucun_verdict():
    result = probe.analyse(frozen(3))
    assert result["cas_avec_reference"] == 3
    assert result["c0"] is False
    assert result["c1"] is None


def test_une_seule_place_ne_couvre_pas():
    result = probe.analyse(frozen(probe.MIN_CASES))
    assert result["c0"] is False


def test_cours_different_de_la_reference_est_une_faute():
    result = probe.analyse(frozen(1, quote_close=10.2))
    assert result["compares_en_accord"]["close"] == [1, 0]
    assert result["compares_en_accord"]["open"] == [1, 1]
    assert result["fautes"] == [f"T0.DE {DAY} close : 10.2 contre 10.0"]


def test_cotation_avant_la_cloche_ne_clot_pas():
    result = probe.analyse(frozen(1, quote_time=BEFORE_BELL))
    assert result["cotation_ne_clot_pas"] == [f"T0.DE {DAY}"]
    assert result["compares_en_accord"]["close"] == [0, 0]


def test_titre_deja_lu_hors_criteres():
    data = frozen(1)
    data["panel"] = {"T0.DE": "deja_lu"}
    result = probe.analyse(data)
    assert result["troues"] == [f"T0.DE {DAY}"]
    assert result["cas_avec_reference"] == 0
