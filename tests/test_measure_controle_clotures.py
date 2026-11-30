"""La sonde du lot 20-0 : clôtures yfinance recoupées par TwelveData.

Hors réseau : les fonctions pures sur des séries fabriquées à valeur connue,
et la sortie 3 sans clé (rien lu, rien écrit). Le chemin réseau se lance sur
le poste qui porte la clé (doctrine : une sonde `--fetch` ne se teste pas
depuis un réveil).
"""

from __future__ import annotations

from datetime import date, timedelta

from scripts import measure_controle_clotures as m


def _days(n: int, start: date = date(2026, 9, 1)) -> list[date]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def test_forms_add_root_and_mic_only_for_a_known_suffix():
    assert m.td_forms("EOG") == [("yahoo_as_is", {"symbol": "EOG"})]
    assert m.td_forms("AIXA.DE") == [
        ("yahoo_as_is", {"symbol": "AIXA.DE"}),
        ("root_mic", {"symbol": "AIXA", "mic_code": "XETR"}),
    ]
    assert m.td_forms("ISDW.L")[1] == ("root_mic", {"symbol": "ISDW", "mic_code": "XLON"})
    assert m.td_forms("6525.T")[1] == ("root_mic", {"symbol": "6525", "mic_code": "XJPX"})
    # Suffixe inconnu : aucune place supposée.
    assert m.td_forms("ABC.XX") == [("yahoo_as_is", {"symbol": "ABC.XX"})]


def test_td_closes_reads_strings_descending_and_bounds_the_last_session():
    payload = {
        "status": "ok",
        "values": [
            {"datetime": "2026-11-30", "close": "80.5"},  # séance en cours
            {"datetime": "2026-11-27", "close": "78.42000"},
            {"datetime": "2026-11-26", "close": "n/a"},
            {"datetime": "2026-11-25", "close": "0"},
            {"datetime": "2026-11-24", "close": "76.79"},
        ],
    }
    got = m.td_closes(payload, date(2026, 11, 27))
    assert got == {date(2026, 11, 24): 76.79, date(2026, 11, 27): 78.42}
    assert list(got) == sorted(got)


def test_compare_counts_tolerance_and_one_sided_sessions():
    days = _days(65)
    yf = {d: 100.0 for d in days}
    td = {d: 100.0 for d in days}
    td[days[-1]] = 100.2  # 0,2 % : hors tolérance
    td[days[-2]] = 100.05  # 0,05 % : dans la tolérance
    del td[days[-3]]  # trou du contrôle
    # une séance « TwelveData seul » : retirée côté yfinance, dans la fenêtre.
    del yf[days[-10]]
    cmp = m.compare(yf, td)
    assert cmp["sessions_yf"] == 60
    assert cmp["common"] == 59
    assert cmp["only_yf"] == [days[-3].isoformat()]
    assert cmp["only_td"] == [days[-10].isoformat()]
    assert cmp["within_tolerance"] == 58
    assert abs(cmp["abs_rel_max"] - 0.002) < 1e-12
    assert cmp["worst_session"]["date"] == days[-1].isoformat()


def test_compare_on_an_empty_yfinance_series_compares_nothing():
    assert m.compare({}, {date(2026, 11, 27): 1.0}) == {"sessions_yf": 0, "common": 0}


def test_evaluate_names_uncovered_held_lines_and_failing_symbols():
    good = {"share_within_tolerance": 1.0, "only_yf": [], "only_td": []}
    per = {s: {"covered_by": "yahoo_as_is", "comparison": good} for s, _ in m.PANEL}
    assert m.evaluate(per) == {
        "c1_held_covered": True,
        "c1_held_uncovered": [],
        "c2_agreement": True,
        "c2_failing": [],
        "c3_calendar": True,
        "c3_failing": [],
    }
    per["AIXA.DE"] = {"covered_by": None, "comparison": None}
    per["6525.T"] = {"covered_by": None, "comparison": None}  # suivi : hors C1
    per["RIO"] = {
        "covered_by": "yahoo_as_is",
        "comparison": {"share_within_tolerance": 0.98, "only_yf": ["a", "b", "c"], "only_td": []},
    }
    v = m.evaluate(per)
    assert v["c1_held_uncovered"] == ["AIXA.DE"]
    assert v["c2_failing"] == ["RIO"] and v["c3_failing"] == ["RIO"]


def test_without_fetch_nothing_is_read(capsys):
    assert m.main([]) == 2


def test_without_key_exit_3_and_nothing_written(monkeypatch, tmp_path):
    import app.config

    out = tmp_path / "controle-clotures.json"
    monkeypatch.setattr(m, "OUT", out)
    monkeypatch.setattr(app.config, "TWELVEDATA_API_KEY", None)
    assert m.main(["--fetch"]) == 3
    assert not out.exists()
