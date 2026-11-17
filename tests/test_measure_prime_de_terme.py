"""Sonde de la Phase 0 de R58 (`docs/phase0/prime-de-terme.md`).

Épingle la lecture de l'export FRED, les critères du §3 sur des cas à valeur
connue, et le refus franc (code 3, rien d'écrit) quand le brut n'existe pas —
c'est ainsi que la sortie 3 se prouve hors réseau (doctrine, R26-0).
"""

from scripts import measure_prime_de_terme as m


def test_csv_dot_is_an_absence_never_a_zero():
    text = "observation_date,THREEFYTP10\n2026-11-02,0.5\n2026-11-03,.\n2026-11-04,0\n2026-11-05,\n"
    assert m.parse_csv(text) == [["2026-11-02", 0.5], ["2026-11-04", 0.0]]


def test_page_reads_updated_and_units():
    html = "<p>Updated: Nov 13, 2026 3:17 PM CST</p><p>Units: Percent, Not Seasonally Adjusted</p>"
    assert m.parse_page(html) == {"updated": "Nov 13, 2026 3:17 PM CST", "units": "Percent"}
    assert m.parse_page("<p>rien</p>") == {"updated": None, "units": None}


def test_weekday_gap_counts_monday_to_friday_only():
    # Du lundi 2026-11-02 au dimanche 2026-11-08 : cinq jours ouvrés, un manquant.
    rows = [[d, 1.0] for d in ("2026-11-02", "2026-11-03", "2026-11-05", "2026-11-06")]
    gap = m.weekday_gap_share(rows, "2026-11-02", "2026-11-08")
    assert gap == {"weekdays": 5, "missing": 1, "share": 0.2}


def test_fit_gap_tolerance_is_inclusive():
    fitted = [["2026-11-02", 4.00], ["2026-11-03", 4.30], ["2026-11-04", 4.10]]
    observed = [["2026-11-02", 4.25], ["2026-11-03", 4.00]]
    fg = m.fit_gap(fitted, observed, "2026-01-01")
    assert fg == {"days": 2, "share_within": 0.5, "max": 0.3}


def test_payload_is_measured_compact_and_newest_first():
    rows = [["2026-11-02", 0.5], ["2026-11-03", 0.6]]
    assert m.payload_bytes(rows, 2) == len('[{"date":"2026-11-03","value":0.6},{"date":"2026-11-02","value":0.5}]')


def _brut(last_day="2026-11-13", fitted=True, seconds=1.2):
    rows, d = [], m.date.fromisoformat(m.SINCE)
    while d.isoformat() <= last_day:
        if d.weekday() < 5:
            rows.append([d.isoformat(), 0.5])
        d += m.timedelta(days=1)
    return {
        "read_at": "2026-11-17T22:00:00+00:00",
        "premium": {"status": 200, "seconds": seconds, "rows": rows},
        "fitted": {"status": 200 if fitted else 404, "rows": [[d, 4.0] for d, _ in rows] if fitted else None},
        "observed": {"status": 200, "rows": [[d, 4.1] for d, _ in rows]},
        "page": {"status": 200, "updated": None, "units": "Percent"},
    }


def test_complete_fresh_series_is_served():
    out = m.analyse(_brut())
    assert out["verdict"] == "servir" and out["failed"] == []
    assert out["C2"]["age_days"] == 4 and out["C3"]["share"] == 0.0
    assert out["C4"]["share_within"] == 1.0
    assert out["S_expected_path"]["last"] == ["2026-11-13", 3.5]


def test_c4_absent_is_named_and_does_not_block():
    out = m.analyse(_brut(fitted=False))
    assert out["C4"] == {"ok": None, "reason": "fitted_or_observed_unavailable",
                         "fitted_status": 404, "observed_status": 200}
    assert out["verdict"] == "servir"


def test_stale_series_is_not_served():
    out = m.analyse(_brut(last_day="2026-09-01"))
    assert out["C2"]["age_days"] == 77 and out["failed"] == ["C2"]
    assert out["verdict"] == "ne_pas_servir"


def test_slow_source_is_not_served():
    assert m.analyse(_brut(seconds=9.0))["failed"] == ["C5"]


def test_missing_brut_exits_3_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "BRUT", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main([]) == m.EXIT_NO_DATA
    assert not (tmp_path / "out.json").exists()
