"""R24-1a — module pur GDPNow, vérifié sur le gel de la Phase 0 (`docs/phase0/gdpnow-brut.json`)."""

import io
import json
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest

from app.services import gdpnow as g

BRUT = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "gdpnow-brut.json"


@pytest.fixture(scope="module")
def parsed():
    atl = json.loads(BRUT.read_text(encoding="utf-8"))["atlanta"]
    return {k: atl[k] for k in ("track_record", "current_evolution", "archives")}


def test_error_by_horizon_rejoue_le_complement_de_phase0(parsed):
    # docs/phase0/gdpnow.md §7, docs/phase0/gdpnow-horizon.json
    s = g.error_by_horizon(parsed)
    assert [s[k]["n"] for k in g.HORIZON_CLASSES] == [574, 588, 591]
    assert [s[k]["mae"] for k in g.HORIZON_CLASSES] == [1.311, 0.921, 0.707]
    assert s[g.HORIZON_EARLY]["share_within_1pt"] == 0.46


def test_accuracy_hors_2020_rejoue_la_phase0(parsed):
    acc = g.accuracy(parsed)
    assert acc["n"] == 57
    assert acc["mae"] == 0.611
    assert acc["rmse"] == 0.835
    assert acc["share_sign_right"] == 0.965
    assert acc["excludes"] == ["2020"]


def test_palmares_prend_la_date_des_archives(parsed):
    rows = {r["quarter_end"]: r for r in g.track_record(parsed)}
    # Le palmarès date 2026T3 et 2024T3 du dernier jour du trimestre (§5.3).
    assert rows["2026-09-30"]["advance_release_date"] == "2026-10-29"
    assert rows["2026-09-30"]["release_date_basis"] == g.RELEASE_FROM_ARCHIVES
    assert rows["2024-09-30"]["advance_release_date"] == "2024-10-30"
    # Avant 2014, pas d'archives : la date du palmarès, nommée.
    assert rows["2011-09-30"]["advance_release_date"] == "2011-10-27"
    assert rows["2011-09-30"]["release_date_basis"] == g.RELEASE_FROM_TRACK_RECORD
    # Du plus récent au plus ancien, trimestre au format FRED.
    first = g.track_record(parsed)[0]
    assert first["quarter"] == "2026-07-01"
    # L'erreur se calcule AVANT l'arrondi : 3,369619 − 3,272064 = 0,0976 (0,0975 sur les arrondis).
    assert first["error"] == 0.0976


def test_le_palmares_garde_2020(parsed):
    assert len(g.track_record(parsed)) == 61


def test_evolution_datee(parsed):
    ev = g.evolution(parsed)
    assert ev[0] == {"date": "2026-10-29", "value": 3.2217, "releases": "Initial GDPNow 26:Q4 forecast"}
    assert ev[-1]["date"] == "2026-11-09"
    assert ev[-1]["value"] == 3.481


@pytest.mark.parametrize(
    "estimate, cls",
    [
        ("2026-11-09", g.HORIZON_EARLY),  # 52 jours avant la fin
        ("2026-11-30", g.HORIZON_EARLY),  # 31
        ("2026-12-01", g.HORIZON_LATE),  # 30
        ("2026-12-31", g.HORIZON_LATE),  # 0
        ("2027-01-01", g.HORIZON_AFTER),
    ],
)
def test_horizon_class_bornes(estimate, cls):
    assert g.horizon_class(estimate, "2026-12-31") == cls


@pytest.mark.parametrize(
    "start, end",
    [("2026-10-01", "2026-12-31"), ("2026-01-01", "2026-03-31"), ("2024-04-01", "2024-06-30"), ("2026-07-01", "2026-09-30")],
)
def test_trimestres(start, end):
    assert g.quarter_end_of(start) == end
    assert g.quarter_start(end) == start


def _workbook(sheets: dict[str, list[list]]) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _sheets():
    d = datetime
    return {
        g.SHEET_TRACK: [
            ["Quarter", "Model", "Advance", "Release"],
            [d(2026, 9, 30), 3.27, 3.37, d(2026, 9, 30)],
            [d(2026, 6, 30), None, 1.5, d(2026, 7, 30)],  # sans estimation : écartée
        ],
        g.SHEET_EVOLUTION: [
            ["Date", "Major Releases", "GDP*"],
            [d(2026, 10, 29), "Initial", 3.22],
            [d(2026, 11, 2), None, 3.74],
            ["note", None, None],
        ],
        g.SHEET_ARCHIVES: [
            ["Forecast Date", "Quarter being forecasted", g.ARCHIVES_GDP_COLUMN, g.ARCHIVES_PUBLICATION_COLUMN],
            [d(2026, 10, 28), d(2026, 9, 30), 3.27, d(2026, 10, 29)],
        ],
    }


def test_parse_workbook_synthetique():
    parsed = g.parse_workbook(_workbook(_sheets()))
    assert parsed["track_record"] == [
        {"quarter_end": "2026-09-30", "model": 3.27, "advance": 3.37, "release": "2026-09-30"}
    ]
    assert parsed["current_evolution"][1] == {"date": "2026-11-02", "releases": None, "gdp": 3.74}
    assert len(parsed["current_evolution"]) == 2
    assert parsed["archives"] == [["2026-10-28", "2026-09-30", 3.27, "2026-10-29"]]
    summary = g.summarize(parsed)
    assert summary["track_record"][0]["advance_release_date"] == "2026-10-29"
    assert set(summary) == {"evolution", "track_record", "accuracy", "error_by_horizon"}


def test_parse_workbook_lit_les_deux_blocs_de_l_evolution():
    # D125-0 : une fois le premier bloc plein (12 lignes), l'Atlanta Fed
    # continue l'évolution dans les colonnes D-F. Classeur du 01/12/2026.
    d = datetime
    sheets = _sheets()
    sheets[g.SHEET_EVOLUTION] = [
        ["Date", "Major Releases", "GDP*", "Date", "Major Releases", "GDP*"],
        [d(2026, 11, 18), "Housing starts", 3.2093, d(2026, 11, 27), "Advance Economic Indicators", 1.8853],
        [d(2026, 11, 25), "GDP Q3", 2.9019, d(2026, 12, 1), "ISM Manufact.", 3.1036],
    ]
    evo = g.parse_workbook(_workbook(sheets))["current_evolution"]
    assert [e["date"] for e in evo] == ["2026-11-18", "2026-11-25", "2026-11-27", "2026-12-01"]
    assert evo[-1] == {"date": "2026-12-01", "releases": "ISM Manufact.", "gdp": 3.1036}


def test_parse_workbook_en_tete_d_evolution_inattendu_rend_none():
    sheets = _sheets()
    sheets[g.SHEET_EVOLUTION][0] = ["Date", "Major Releases", "GDP*", "Autre"]
    assert g.parse_workbook(_workbook(sheets)) is None


def test_parse_workbook_onglet_absent_rend_none():
    sheets = _sheets()
    del sheets[g.SHEET_ARCHIVES]
    assert g.parse_workbook(_workbook(sheets)) is None


def test_parse_workbook_colonne_absente_rend_none():
    sheets = _sheets()
    sheets[g.SHEET_ARCHIVES][0][2] = "autre"
    assert g.parse_workbook(_workbook(sheets)) is None


def test_parse_workbook_illisible_rend_none():
    assert g.parse_workbook(b"pas un classeur") is None


def test_classe_vide_sert_null_jamais_zero():
    parsed = {"track_record": [{"quarter_end": "2026-09-30", "model": 1.0, "advance": 2.0, "release": None}],
              "current_evolution": [], "archives": [["2026-10-20", "2026-09-30", 1.5, "2026-10-29"]]}
    s = g.error_by_horizon(parsed)
    assert s[g.HORIZON_AFTER] == {"n": 1, "mae": 0.5, "share_within_1pt": 1.0}
    assert s[g.HORIZON_EARLY] == {"n": 0, "mae": None, "share_within_1pt": None}
