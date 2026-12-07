"""D116-0 : la sonde ne lit Yahoo que dans la fenêtre mesurée, et sa règle R."""

from datetime import datetime, timedelta, timezone

from scripts import measure_devises_ligne_du_jour as m


def _utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


def test_window_is_weekday_evening_before_london_midnight():
    assert m.in_window(_utc(2026, 12, 7, 22, 0))  # lundi 17:00 à New York
    assert m.in_window(_utc(2026, 12, 10, 23, 59))  # jeudi
    assert not m.in_window(_utc(2026, 12, 7, 21, 59))  # avant 17:00
    assert not m.in_window(_utc(2026, 12, 8, 0, 0))  # minuit passé à Londres
    assert not m.in_window(_utc(2026, 12, 11, 22, 30))  # vendredi : D115
    assert not m.in_window(_utc(2026, 12, 6, 22, 30))  # dimanche : D112


def test_fetch_outside_window_writes_nothing(monkeypatch, tmp_path):
    out = tmp_path / "gel.json"
    monkeypatch.setattr(m, "OUT", str(out))

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return _utc(2026, 12, 6, 13, 0)

    monkeypatch.setattr(m, "datetime", Frozen)
    assert m.fetch() == 3
    assert not out.exists()


def _record(prev_close, spot=1.1050):
    # Lundi 7 et mardi 8 décembre 2026 ; cotation du mardi à 22:30 UTC.
    bars, start = [], _utc(2026, 11, 30, 5, 0)
    for i in range(9 * 24):
        t = start + timedelta(hours=i)
        bars.append([t.isoformat(), 1.10 + 0.001 * (t.date() - start.date()).days])
    return {
        "metadata": {
            "regularMarketPrice": spot,
            "regularMarketTime": int(_utc(2026, 12, 8, 22, 30).timestamp()),
            "previousClose": prev_close,
            "exchangeTimezoneName": "Europe/London",
            "instrumentType": "CURRENCY",
        },
        "hourly": bars,
    }


def test_rolled_when_previous_close_is_todays_17h_close():
    row = m.analyse_pair("EURUSD=X", _record(prev_close=1.108))
    assert row["evening"] and row["c17_day"] == 1.108 and row["rolled"] is True


def test_not_rolled_when_previous_close_is_yesterdays():
    row = m.analyse_pair("EURUSD=X", _record(prev_close=1.107))
    assert row["evening"] and row["c17_prev"] == 1.107 and row["rolled"] is False
