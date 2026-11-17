"""Phase 0 de R32 : le script de mesure tient ses définitions (§2) et sort en 3 sans gel."""

from scripts import measure_indicateurs_techniques as m


def test_rsi_perte_nulle_front_contre_reference():
    closes = [100.0 + i for i in range(30)]
    assert round(m.front_rsi(closes), 4) == 99.0099  # le défaut du front, porté tel quel
    assert m.ref_rsi(closes) == 100.0  # ChartSchool : « set to 100 by definition »


def test_ema_de_reference_amorcee_par_la_moyenne_simple():
    out = m.ref_ema([1.0, 2.0, 3.0, 4.0], 3)
    assert out[:2] == [None, None]
    assert out[2] == 2.0
    assert out[3] == (4.0 - 2.0) * 0.5 + 2.0


def test_ema_du_front_amorcee_sur_la_premiere_valeur():
    assert m._front_ema([1.0, 2.0, 3.0], 3)[0] == 1.0


def test_prix_reconstruit_ajoute_le_dividende_a_la_veille():
    # Série de prix 10, 10 puis détachement de 1 : la source ajuste la veille
    # par (1 - 1/10) = 0,9, donc sert 9 puis 9 et 9.
    rows = [
        {"date": "2026-01-01", "o": 9.0, "h": 9.0, "l": 9.0, "c": 9.0, "div": 0},
        {"date": "2026-01-02", "o": 9.0, "h": 9.0, "l": 9.0, "c": 9.0, "div": 0},
        {"date": "2026-01-05", "o": 9.0, "h": 9.0, "l": 9.0, "c": 9.0, "div": 1.0},
    ]
    raw = m.price_only(rows)
    assert [round(r["c"], 10) for r in raw] == [10.0, 10.0, 9.0]


def test_ecart_significatif_selon_l_indicateur():
    assert m.significant("rsi_14", 50.0, 51.5, 100.0)
    assert not m.significant("rsi_14", 50.0, 50.9, 100.0)
    assert m.significant("macd", 0.0, 0.2, 100.0)
    assert not m.significant("macd", 0.0, 0.05, 100.0)
    assert m.significant("sma_200", None, 10.0, 100.0)  # absent d'un côté


def test_sans_gel_sort_en_3_sans_rien_ecrire(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    out = tmp_path / "out.json"
    assert m.main(["--json", str(out)]) == 3
    assert not out.exists()
