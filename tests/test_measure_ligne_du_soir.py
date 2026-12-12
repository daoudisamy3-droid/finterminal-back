"""D146-0 — les critères de la sonde, joués hors réseau sur des lectures fabriquées."""

from __future__ import annotations

from scripts import measure_ligne_du_soir as sonde

# Jeudi 2026-12-10 : cloche de New York à 21:00 UTC.
FIN = "2026-12-11T06:00:00Z"
SOIRS = ("2026-12-10T22:30:00Z", "2026-12-11T02:00:00Z")


def _reads(read_at: str, last: float, symbols=sonde.PANEL) -> list[dict]:
    return [
        {"symbol": s, "read_at": read_at,
         "rows": [["2026-12-09", 100.0], ["2026-12-10", last]]}
        for s in symbols
    ]


def test_ligne_stable_une_heure_apres_la_cloche():
    reads = _reads("2026-12-10T21:10:00Z", 96.5)
    for at in SOIRS:
        reads += _reads(at, 96.01)
    out = sonde.analyse(reads + _reads(FIN, 96.0))
    assert out["jugees"] == {"2026-12-10": True}
    assert out["c1"] is True
    # La lecture de la première heure est fausse : informative, pas jugeante.
    assert out["stable_depuis_min"]["XLK 2026-12-10"] == 90


def test_un_ecart_apres_la_premiere_heure_fait_echouer():
    reads = _reads(SOIRS[0], 96.5) + _reads(SOIRS[1], 96.0) + _reads(FIN, 96.0)
    out = sonde.analyse(reads)
    assert out["c1"] is False
    assert len(out["fautes"]) == len(sonde.PANEL)


def test_ligne_du_jour_absente_le_soir_est_une_faute():
    reads = _reads(SOIRS[1], 96.0) + _reads(FIN, 96.0)
    reads += [{"symbol": s, "read_at": SOIRS[0], "rows": [["2026-12-09", 100.0]]}
              for s in sonde.PANEL]
    out = sonde.analyse(reads)
    assert out["c1"] is False
    assert out["fautes"][0].endswith("ligne absente")


def test_sans_les_deux_plages_ou_sans_les_onze_rien_nest_juge():
    une_plage = _reads(SOIRS[0], 96.0) + _reads(FIN, 96.0)
    assert sonde.analyse(une_plage)["c1"] is None
    dix = sonde.PANEL[:-1]
    reads = [r for at in (*SOIRS, FIN) for r in _reads(at, 96.0, dix)]
    out = sonde.analyse(reads)
    assert out["c1"] is None and out["jugees"] == {"2026-12-10": False}


def test_sans_lecture_du_lendemain_pas_de_reference():
    reads = [r for at in SOIRS for r in _reads(at, 96.0)]
    assert sonde.analyse(reads)["c1"] is None


def _soiree(day: str, veille: str, lendemain: str, presente: float) -> list[dict]:
    """Une séance : ligne présente à +90 min, absente à +300, puis la référence."""
    def reads(at: str, rows: list) -> list[dict]:
        return [{"symbol": s, "read_at": at, "rows": rows} for s in sonde.PANEL]

    return (reads(f"{day}T22:30:00Z", [[veille, 100.0], [day, presente]])
            + reads(f"{lendemain}T02:00:00Z", [[veille, 100.0]])
            + reads(f"{lendemain}T06:00:00Z", [[veille, 100.0], [day, 96.0]]))


def test_r2_une_ligne_absente_nest_pas_une_valeur_fausse():
    out = sonde.analyse(_soiree("2026-12-14", "2026-12-11", "2026-12-15", 96.0))
    assert out["c1"] is False
    assert out["r2"] == {"seances": ["2026-12-14"], "lignes": 11, "fausses": [], "r2a": True}


def test_r2_une_ligne_presente_et_fausse_la_refuse():
    out = sonde.analyse(_soiree("2026-12-14", "2026-12-11", "2026-12-15", 96.5))
    assert out["r2"]["r2a"] is False
    assert len(out["r2"]["fausses"]) == 11


def test_r2_ne_juge_pas_la_seance_qui_la_fait_ecrire():
    out = sonde.analyse(_soiree("2026-12-10", "2026-12-09", "2026-12-11", 96.0))
    assert out["r2"] == {"seances": [], "lignes": 0, "fausses": [], "r2a": None}


def test_aucune_lecture_sort_en_3_sans_rien_ecrire(tmp_path, monkeypatch):
    gel = tmp_path / "gel.json"
    monkeypatch.setattr(sonde, "OUT", str(gel))
    monkeypatch.setattr(sonde, "read_symbol", lambda session, s: {"symbol": s, "error": "x"})
    assert sonde.collect(sonde.instant("2026-12-10T22:00:00Z")) == 3
    assert not gel.exists()
