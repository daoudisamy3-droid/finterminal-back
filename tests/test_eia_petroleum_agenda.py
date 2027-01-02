"""R169 (P22-16) : la date du PROCHAIN rapport pétrole de l'EIA.

Mesure : `docs/phase0/p22-eia-agenda.md` (R166). Le pétrole n'écrit aucune
prochaine date, la date se DÉDUIT (`origin: "rule"`) : mercredi 10:30 ET, sauf
les semaines que le calendrier publié par l'EIA liste en exception.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from app.routes import macro
from app.services import eia_energy as energy
from scripts import measure_p22_eia_agenda as phase0

ROOT = Path(__file__).resolve().parents[1]
GEL = json.loads((ROOT / "docs" / "phase0" / "p22-eia-agenda.json").read_text("utf-8"))
NY = ZoneInfo("America/New_York")


def _et(y, m, d, hh=0, mm=0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=NY)


def test_the_exceptions_are_the_13_lines_read_from_the_eia_page():
    """La liste servie est la transcription du gel R166, ligne pour ligne."""
    lues = GEL["pages"]["petrole"]["lignes"]
    assert len(lues) == 13
    servies = {
        k.isoformat(): (v[0].isoformat(), v[1], v[2])
        for k, v in energy.PETROLEUM_SCHEDULE_EXCEPTIONS.items()
    }
    assert servies == {
        r["semaine_au"]: (r["date"], "12:00", r["motif"]) for r in lues
    }
    for r in lues:
        assert r["heure"] == "12:00 p.m." and r["jour"] == "Thursday"
    # Chaque clé est un vendredi, chaque remplacement un jeudi six jours après.
    for week, (release, _, _) in energy.PETROLEUM_SCHEDULE_EXCEPTIONS.items():
        assert week.weekday() == 4
        assert release - week == timedelta(days=6)


def test_the_source_names_its_copy_and_its_fingerprint():
    src = energy.PETROLEUM_SCHEDULE_SOURCE
    assert src["sha256"] == GEL["pages"]["petrole"]["sha256_copie"]
    assert "2026-12-19" in src["read_from"]
    assert src["covers_until"] == max(r["date"] for r in GEL["pages"]["petrole"]["lignes"])
    depot = ROOT / "docs" / "sources" / "eia-wpsr-calendrier-2026-12-19.md"
    assert src["sha256"] in depot.read_text("utf-8")


def test_the_federal_holiday_rule_agrees_with_the_list_on_2026_and_2027():
    """Garde de transcription : la règle de R166 (12/12) doit redonner la liste.
    Une faute de frappe dans une date sortirait ici, pas en production."""
    fer = phase0.tous_feries(2026, 2027)
    predites = {
        r
        for mercredi in phase0.jours(date(2026, 1, 1), date(2027, 12, 31), 2)
        if (r := phase0.regle_petrole(fer, mercredi)) is not None
    }
    listees = {
        v[0] for v in energy.PETROLEUM_SCHEDULE_EXCEPTIONS.values() if v[0].year <= 2027
    }
    assert predites == listees


@pytest.mark.parametrize(
    ("now", "attendu", "heure", "semaine", "ferie"),
    [
        # Samedi 2 janvier 2027 : mercredi 6, semaine du vendredi 1er (férié un
        # vendredi : aucun décalage, et la page n'en liste pas).
        (_et(2027, 1, 2, 5, 44), "2027-01-06", "10:30", "2027-01-01", None),
        (_et(2027, 1, 6, 10, 29), "2027-01-06", "10:30", "2027-01-01", None),
        # À l'heure pile, la sortie est passée.
        (_et(2027, 1, 6, 10, 30), "2027-01-13", "10:30", "2027-01-08", None),
        # Semaine du lundi de Martin Luther King : jeudi midi, et le mercredi
        # 20 n'est PAS une date de sortie.
        (_et(2027, 1, 14, 11, 0), "2027-01-21", "12:00", "2027-01-15",
         "Martin Luther King Jr. Day"),
        (_et(2027, 1, 20, 10, 31), "2027-01-21", "12:00", "2027-01-15",
         "Martin Luther King Jr. Day"),
        (_et(2027, 1, 21, 11, 59), "2027-01-21", "12:00", "2027-01-15",
         "Martin Luther King Jr. Day"),
        (_et(2027, 1, 21, 12, 0), "2027-01-27", "10:30", "2027-01-22", None),
        # Fête nationale observée le lundi 5 juillet 2027.
        (_et(2027, 7, 6, 9, 0), "2027-07-08", "12:00", "2027-07-02",
         "Independence Day"),
    ],
)
def test_next_release(now, attendu, heure, semaine, ferie):
    out = energy.next_petroleum_release(now)
    assert out["date"] == attendu
    assert out["time_et"] == heure
    assert out["week_ending"] == semaine
    assert out["holiday"] == ferie
    assert out["origin"] == "rule"
    assert date.fromisoformat(out["date"]) > date.fromisoformat(out["week_ending"])


def test_the_instant_is_read_in_new_york_not_in_utc():
    """Mercredi 6 janvier 2027 à 15:00 UTC = 10:00 ET : encore à venir."""
    out = energy.next_petroleum_release(datetime(2027, 1, 6, 15, 0, tzinfo=timezone.utc))
    assert out["date"] == "2027-01-06"
    out = energy.next_petroleum_release(datetime(2027, 1, 6, 15, 31, tzinfo=timezone.utc))
    assert out["date"] == "2027-01-13"


def test_beyond_the_transcribed_page_the_date_is_null_never_extrapolated():
    out = energy.next_petroleum_release(_et(2028, 1, 20, 12, 0))
    assert out["date"] is None
    assert out["time_et"] is None
    assert out["unavailable_reason"] == "schedule_not_transcribed"
    assert out["origin"] == "rule"
    # La dernière semaine couverte, elle, sort encore.
    assert energy.next_petroleum_release(_et(2028, 1, 19))["date"] == "2028-01-20"


def test_the_route_serves_next_release_next_to_release(monkeypatch):
    """La route lit l'instant par `now_utc`, une seule fonction, figeable."""
    import tests.test_eia_energy as base

    monkeypatch.setattr(macro, "now_utc", lambda: _et(2027, 1, 19, 8, 0))
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(macro.router)
    app.state.cache = base.FakeCache()
    app.state.eia = base.make_client(base.EiaReplay(), api_key=None)
    data = TestClient(app).get("/api/v1/macro/energy/petroleum").json()["data"]
    assert data["release"]["weekday"] == "wednesday"
    nxt = data["next_release"]
    assert nxt["date"] == "2027-01-21"
    assert nxt["time_et"] == "12:00"
    assert nxt["holiday"] == "Martin Luther King Jr. Day"
    assert nxt["origin"] == "rule"
    assert nxt["schedule"]["url"].endswith("/petroleum/supply/weekly/schedule.php")
