"""Positions vendeuses agrégées hors US — FCA et Finanstilsynet (chantier Parallèle).

Fixtures RÉELLES, extraites des fichiers servis le 2026-12-12 :
`tests/fixtures/short_positions_intl/uk-aggregated-extrait.csv` (**BOM UTF-8
conservé**, c'est le piège) et `dk-aggregated-extrait.html` (le vrai tableau,
réduit, précédé et suivi de mise en page). Mesures :
`docs/phase0/parallele-positions-vendeuses-hors-us.md` et
`docs/phase0/parallele-positions-vendeuses-asie.md`.

Ce fichier verrouille les six constats qui ont dessiné le lot, et chacun est
capable de produire un chiffre faux et PLAUSIBLE :

1. **« Courante » n'est pas « du jour »** — 7 lignes britanniques sur 429
   portaient la date du fichier ; les autres remontent jusqu'à 2021 ;
2. **un agrégat n'est pas une somme de positions nommées** — 102 émetteurs sur
   429 sont agrégés SOUS le seuil de publication individuelle ;
3. **un ISIN absent n'est pas une position nulle** — `null ≠ 0` jusque dans
   l'absence de ligne ;
4. **deux conventions d'écriture** — virgule décimale danoise, dates
   jour-d'abord britanniques, BOM en tête du CSV ;
5. **les en-têtes se lisent par MOTS-CLÉS** — une lecture positionnelle
   survivrait à un renommage de colonne et servirait la mauvaise en silence ;
6. **un registre muet n'emporte pas l'autre.**
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import short_positions_intl as sp

FIX = Path(__file__).parent / "fixtures" / "short_positions_intl"


@pytest.fixture(scope="module")
def uk_rows() -> list[dict[str, Any]]:
    # Lu en `utf-8` SIMPLE, exprès : le parseur doit retirer le BOM lui-même.
    return sp.parse_uk(io.open(FIX / "uk-aggregated-extrait.csv", encoding="utf-8").read())


@pytest.fixture(scope="module")
def dk_rows() -> list[dict[str, Any]]:
    return sp.parse_dk(io.open(FIX / "dk-aggregated-extrait.html", encoding="utf-8").read())


# --- 1. Les deux écritures, et le BOM ---------------------------------------


def test_the_byte_order_mark_does_not_swallow_the_first_header(uk_rows):
    """Décodé en `utf-8` simple, le CSV garde `\\ufeff` collé à « Name ».

    Lu par en-tête, ce caractère invisible fait échouer la reconnaissance de la
    colonne et la fonction rendrait une liste vide — sans erreur.
    """
    assert uk_rows, "le BOM a fait échouer la lecture des en-têtes"
    assert all(r["issuer"] and not r["issuer"].startswith("﻿") for r in uk_rows)


def test_british_dates_are_read_DAY_FIRST(uk_rows):
    """`26/11/2026` est le 26 novembre. Lu mois d'abord, une date sur deux reste
    plausible et fausse — et celles dont le jour dépasse 12 échoueraient en
    silence en rendant `None`."""
    assert sp._uk_date("26/11/2026") == "2026-11-26"
    assert sp._uk_date("03/12/2026") == "2026-12-03"
    assert all(r["position_date"] is not None for r in uk_rows)


def test_danish_numbers_use_a_decimal_COMMA(dk_rows):
    assert sp._number("9,73") == 9.73
    assert sp._number("0,40") == 0.40
    assert all(isinstance(r["position_pct"], float) for r in dk_rows)


def test_an_unreadable_number_is_null_and_never_zero():
    """`null ≠ 0` à la source : une cellule vide n'est pas une position nulle."""
    assert sp._number("") is None
    assert sp._number(None) is None
    assert sp._number("n/a") is None
    assert sp._number("0") == 0.0  # un vrai zéro écrit reste un zéro


# --- 2. Les en-têtes se lisent par MOTS-CLÉS, pas par position ---------------


def test_columns_are_found_by_KEYWORD_so_a_reordering_cannot_mislead():
    """Colonnes permutées : la lecture reste juste.

    Une lecture positionnelle survivrait au changement et servirait l'ISIN dans
    le champ de l'émetteur — faux, et parfaitement silencieux.
    """
    permute = (
        "Position date (of latest position date notified),"
        "Aggregated net short position (%),"
        "International Securities Identification Number (ISIN),"
        "Name of Company\r\n"
        "03/12/2026,0.4,GB0007188757,RIO TINTO PLC\r\n"
    )
    rows = sp.parse_uk(permute)
    assert rows == [
        {
            "isin": "GB0007188757",
            "issuer": "RIO TINTO PLC",
            "position_pct": 0.4,
            "position_date": "2026-12-03",
            "reported_at": None,
            "register": "uk",
        }
    ]


def test_unexpected_headers_yield_an_empty_list_rather_than_wrong_rows():
    assert sp.parse_uk("a,b,c,d\r\n1,2,3,4\r\n") == []
    assert sp.parse_dk("<table><tr><th>a</th></tr><tr><td>1</td></tr></table>") == []


# --- 3. L'horodatage : à la seconde au Danemark, absent au Royaume-Uni -------


def test_only_denmark_timestamps_to_the_second_and_britain_never_invents_one(
    uk_rows, dk_rows
):
    """Le registre britannique ne publie qu'une date : `reported_at` reste `null`.

    Fabriquer une heure — minuit, ou l'heure du téléchargement — donnerait une
    précision que la source n'a pas.
    """
    assert all(r["reported_at"] is None for r in uk_rows)
    nvo = next(r for r in dk_rows if r["isin"] == "DK0062498333")
    assert nvo["reported_at"] == "2026-12-11T09:16:26"
    assert nvo["position_date"] == "2026-12-11"
    assert nvo["position_pct"] == 0.40


def test_a_danish_cell_without_a_time_keeps_its_date_and_nulls_the_timestamp():
    assert sp._dk_datetime("11-12-2026") == ("2026-12-11", None)
    assert sp._dk_datetime("") == (None, None)
    assert sp._dk_datetime("pas une date") == (None, None)


# --- 4. « Courante » n'est pas « du jour » ----------------------------------


def test_the_summary_says_how_many_rows_really_carry_the_latest_date(uk_rows):
    """Le chiffre qui interdit la lecture fausse.

    Sur le fichier complet il valait **7 sur 429** le 2026-12-12 : afficher ce
    registre comme « les positions du jour » serait faux pour 98 % des lignes.
    """
    resume = sp.summarise(uk_rows)
    latest = resume["position_date"]["max"]
    attendu = sum(1 for r in uk_rows if r["position_date"] == latest)
    assert resume["rows_at_latest_position_date"] == attendu
    assert resume["position_date"]["min"] < latest, (
        "l'extrait doit porter plusieurs dates, sinon le piège n'est pas couvert"
    )


def test_the_british_register_really_carries_positions_years_old(uk_rows):
    assert min(r["position_date"] for r in uk_rows) < "2024-01-01"


# --- 5. Un agrégat n'est pas une somme de positions nommées -----------------


def test_rows_below_the_individual_disclosure_threshold_are_counted(uk_rows):
    """Ces lignes-là sont la preuve que l'agrégat ne se reconstruit pas.

    Leur agrégat est inférieur au seuil de publication individuelle : aucune
    position nommée ne les compose visiblement.
    """
    resume = sp.summarise(uk_rows)
    assert resume["below_individual_threshold"] == sum(
        1 for r in uk_rows if r["position_pct"] < sp.INDIVIDUAL_DISCLOSURE_THRESHOLD_PCT
    )
    assert resume["below_individual_threshold"] >= 1


def test_the_empty_summary_never_fabricates_a_zero():
    vide = sp.summarise([])
    assert vide["position_pct"] == {"min": None, "median": None, "max": None}
    assert vide["issuers"] == 0


# --- 6. Filtrer : un ISIN absent n'est pas une position nulle ---------------


def test_an_isin_absent_from_a_register_yields_NO_ROW_not_a_zero(uk_rows, dk_rows):
    """Novo Nordisk n'est pas dans le registre britannique, Rio Tinto pas dans
    le danois. L'absence est une absence, jamais `0`."""
    toutes = uk_rows + dk_rows
    assert sp.filter_rows(toutes, isin=["DK0062498333"], register="uk") == []
    assert sp.filter_rows(toutes, isin=["GB0007188757"], register="dk") == []
    assert len(sp.filter_rows(toutes, isin=["GB0007188757", "DK0062498333"])) == 2


def test_filtering_sorts_by_position_descending(uk_rows, dk_rows):
    kept = sp.filter_rows(uk_rows + dk_rows)
    assert [r["position_pct"] for r in kept] == sorted(
        (r["position_pct"] for r in kept), reverse=True
    )


# --- 7. La route : un registre muet n'emporte pas l'autre -------------------


class _FauxClient:
    """Le client remplacé sur `app.state` — et il DOIT savoir se fermer.

    L'arrêt de l'application ferme chaque service de `lifespan` : un faux client
    sans `close()` fait échouer la sortie du `TestClient`, pas la route. C'est le
    montage qui est en cause, pas le code sous test.
    """

    def __init__(self, payload: dict[str, Any] | None) -> None:
        self._payload = payload

    async def get_registers(self) -> dict[str, Any] | None:
        return self._payload

    async def close(self) -> None:
        return None


def _payload(uk_rows, dk_rows, *, uk_ok=True, dk_ok=True) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    registres: dict[str, Any] = {}
    for nom, lignes, ok in (("uk", uk_rows, uk_ok), ("dk", dk_rows, dk_ok)):
        spec = dict(sp.REGISTERS[nom])
        if ok:
            rows.extend(lignes)
            spec |= {"status": "ok", "reason": None, "summary": sp.summarise(lignes)}
        else:
            spec |= {"status": "unavailable", "reason": "register_unreachable"}
        registres[nom] = spec
    return {"rows": rows, "registers": registres}


def test_a_single_silent_register_does_not_take_the_other_down(uk_rows, dk_rows):
    with TestClient(app) as client:
        app.state.short_positions_intl = _FauxClient(
            _payload(uk_rows, dk_rows, uk_ok=False)
        )
        r = client.get("/api/v1/short-positions/aggregated")
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["registers"]["uk"]["status"] == "unavailable"
    assert data["registers"]["uk"]["reason"] == "register_unreachable"
    assert data["registers"]["dk"]["status"] == "ok"
    assert data["positions"], "les lignes du registre vivant doivent être servies"
    assert r.json()["source"] == "Finanstilsynet"


def test_both_registers_silent_is_a_200_with_a_named_reason():
    with TestClient(app) as client:
        app.state.short_positions_intl = _FauxClient(None)
        r = client.get("/api/v1/short-positions/aggregated")
    assert r.status_code == 200
    assert r.json()["source"] == "none"
    assert r.json()["data"] is None
    assert r.json()["unavailable_reason"] == "registers_unreachable"


def test_every_response_carries_the_three_warnings_that_prevent_a_misreading(
    uk_rows, dk_rows
):
    """Les trois phrases ne sont pas de la documentation : ce sont les garanties
    qui empêchent de lire l'agrégat comme une somme, le « courant » comme du
    jour, et la position comme un volume."""
    with TestClient(app) as client:
        app.state.short_positions_intl = _FauxClient(_payload(uk_rows, dk_rows))
        r = client.get("/api/v1/short-positions/aggregated")
    data = r.json()["data"]
    assert data["aggregate_is_not_a_sum"] == sp.AGGREGATE_IS_NOT_A_SUM
    assert data["current_is_not_recent"] == sp.CURRENT_IS_NOT_RECENT
    assert data["not_a_volume"] == sp.NOT_A_VOLUME
    assert data["individual_disclosure_threshold_pct"] == 0.5


def test_the_payload_never_calls_a_declared_position_a_volume(uk_rows, dk_rows):
    """Quatrième vocabulaire du dépôt : une POSITION déclarée.

    Aucun mot du vocabulaire du volume FINRA ne doit apparaître — c'est la même
    garantie que celle qui sépare `ACCUMULATION` de `BREADTH_UP`.
    """
    with TestClient(app) as client:
        app.state.short_positions_intl = _FauxClient(_payload(uk_rows, dk_rows))
        r = client.get("/api/v1/short-positions/aggregated")
    for ligne in r.json()["data"]["positions"]:
        assert set(ligne) == {
            "isin",
            "issuer",
            "position_pct",
            "position_date",
            "reported_at",
            "register",
        }
        assert "volume" not in ligne


def test_the_isin_filter_reaches_the_two_portfolio_lines(uk_rows, dk_rows):
    """RIO et NVO en un seul appel : c'est le but du lot."""
    with TestClient(app) as client:
        app.state.short_positions_intl = _FauxClient(_payload(uk_rows, dk_rows))
        r = client.get(
            "/api/v1/short-positions/aggregated",
            params={"isin": ["GB0007188757", "DK0062498333"]},
        )
    positions = r.json()["data"]["positions"]
    assert {p["isin"] for p in positions} == {"GB0007188757", "DK0062498333"}
    assert {p["register"] for p in positions} == {"uk", "dk"}
