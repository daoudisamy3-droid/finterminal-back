"""Sonde de la Phase 0 de R61 (`docs/phase0/alfred-revisions.md`).

Épingle la lecture du formulaire et de l'export ALFRED, la règle « une
variation se calcule dans un même millésime », les critères du §3 sur des cas à
valeur connue, et le refus franc (code 3, rien d'écrit) quand le brut n'existe
pas — c'est ainsi que la sortie 3 se prouve hors réseau (doctrine, R26-0).
"""

from scripts import measure_alfred_revisions as m


def test_vintage_list_is_read_from_the_download_form_only():
    html = (
        '<select id="units"><option value="2001-01-01"></select>'
        '<select id="form_selected_vintage_dates" name="form[selected_vintage_dates][]" multiple>'
        '<option value="2026-11-06">\n<option value="2026-10-03"></select>'
    )
    assert m.parse_vintage_options(html) == ["2026-10-03", "2026-11-06"]
    assert m.parse_vintage_options("<p>rien</p>") == []


def test_multi_vintage_csv_empty_cell_is_an_absence_never_a_zero():
    text = (
        "observation_date,PAYEMS_20261001,PAYEMS_20261117\n"
        "2026-08-01,159075,159068\n"
        "2026-09-01,,159128\n"
    )
    assert m.parse_multi_csv(text) == {
        "2026-10-01": {"2026-08-01": 159075.0},
        "2026-11-17": {"2026-08-01": 159068.0, "2026-09-01": 159128.0},
    }


def test_compress_keeps_only_the_vintages_where_the_value_changes():
    cols = {
        "2026-10-03": {"2026-08-01": 10.0},
        "2026-11-06": {"2026-08-01": 10.0, "2026-09-01": 5.0},
        "2026-12-04": {"2026-08-01": 12.0, "2026-09-01": 5.0},
    }
    assert m.compress(cols) == {
        "2026-08-01": [["2026-10-03", 10.0], ["2026-12-04", 12.0]],
        "2026-09-01": [["2026-11-06", 5.0]],
    }
    hist = m.compress(cols)["2026-08-01"]
    assert m.value_at(hist, "2026-10-02") is None
    assert m.value_at(hist, "2026-11-30") == 10.0
    assert m.value_at(hist, "2026-12-04") == 12.0


def test_a_change_is_read_within_one_vintage():
    # Août publié à 100 puis révisé à 110 au millésime de septembre : la
    # variation de septembre à sa première publication se lit contre 110, pas 100.
    hist = {
        "2026-08-01": [["2026-09-05", 100.0], ["2026-10-03", 110.0]],
        "2026-09-01": [["2026-10-03", 130.0]],
    }
    dates = sorted(hist)
    assert m.quantity(hist, dates, 1, "2026-10-03", "diff") == 20.0
    assert m.quantity(hist, dates, 1, "2026-10-03", "pct") == round(100 * (130 / 110 - 1), 6)
    assert m.quantity(hist, dates, 0, "2026-10-03", "diff") is None  # pas de mois précédent
    assert m.quantity(hist, dates, 1, "2026-09-05", "level") is None  # pas encore publié


def _rec(series_id="PAYEMS", status=200, current_shift=0.0):
    hist, cols_cur, vint = {}, [], []
    d = m.date(2015, 12, 1)
    for k in range(13):  # 2015-12 → 2016-12
        obs = d.isoformat()
        # Première publication à +40 j, révision à +100 j : au premier millésime
        # d'un mois, le mois précédent n'est pas encore révisé.
        v0 = (d + m.timedelta(days=40)).isoformat()
        v1 = (d + m.timedelta(days=100)).isoformat()
        hist[obs] = [[v0, 100.0 + k], [v1, 100.0 + 2 * k]]
        vint += [v0, v1]
        cols_cur.append([obs, 100.0 + 2 * k + current_shift])
        d = (d.replace(day=28) + m.timedelta(days=4)).replace(day=1)
    vint = sorted(set(vint))
    return {
        "series_id": series_id,
        "page": {"status": status, "seconds": 0.5, "bytes": 1000},
        "vintages_all": len(vint), "vintages_first": vint[0],
        "vintages_used": [v for v in vint if v >= m.VINTAGES_FROM],
        "requests": [{"status": status, "seconds": 0.4, "bytes": 500, "columns": 10,
                      "columns_returned": status == 200}],
        "history": hist,
        "current": {"status": 200, "seconds": 0.2, "rows": cols_cur},
    }


def test_complete_series_is_served_with_its_revisions():
    out = m.analyse_series(_rec(), "diff", "2026-11-18")
    assert out["verdict"] == "servir" and out["failed"] == []
    # 2016-01 → 2016-12 : variation 1 à la première publication, 2 à la dernière.
    assert out["C2"]["complete"] == 12 and out["C2"]["share"] == 1.0
    assert out["S3"]["mean_abs"] == 1.0 and out["S3"]["share_nonzero"] == 1.0
    assert out["S3"]["sign_flips"] == 0 and out["S3"]["ratio_to_scale"] == 0.5
    assert out["C3"] == {"common": 12, "differ": 0, "first_differ": [], "ok": True}


def test_unemployment_has_no_sign_flip_count():
    out = m.analyse_series(_rec(series_id="UNRATE"), "level", "2026-11-18")
    assert out["S3"]["sign_flips"] is None


def test_latest_vintage_that_is_not_the_served_series_is_not_served():
    out = m.analyse_series(_rec(current_shift=0.5), "diff", "2026-11-18")
    assert out["C3"]["ok"] is False and out["failed"] == ["C3"]


def test_unreadable_export_fails_c1():
    out = m.analyse_series(_rec(status=403), "diff", "2026-11-18")
    assert "C1" in out["failed"] and out["verdict"] == "ne_pas_servir"


def test_a_200_that_returns_fewer_columns_than_asked_fails_c1():
    # Le défaut du premier passage : 40 millésimes demandés, 12 rendus, en 200.
    rec = _rec()
    rec["requests"][0]["columns_returned"] = False
    out = m.analyse_series(rec, "diff", "2026-11-18")
    assert out["C1"]["requests_short"] == 1 and out["failed"] == ["C1"]
    assert m.BATCH <= 12


def test_too_young_observations_stay_out_of_the_window():
    out = m.analyse_series(_rec(), "diff", "2016-06-01")
    assert out["window"]["cutoff"] == "2016-03-03"
    assert out["window"]["to"] < "2016-03-01"


def test_missing_brut_exits_3_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "BRUT", tmp_path / "absent.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main([]) == m.EXIT_NO_DATA
    assert not (tmp_path / "out.json").exists()
