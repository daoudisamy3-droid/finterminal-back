"""R168 (P22-15) : les 16 indices de la feuille `Monthly Indices`, servis.

Fixture RÉELLE : le classeur du 2 décembre 2026 déjà utilisé par P14
(`tests/fixtures/pink_sheet/`). Mesures : `docs/phase0/p22-pink-indices.md`
(R165), gel `docs/phase0/p22-pink-indices.json`.

Ce fichier verrouille ce que R165 a mesuré et que le code pourrait perdre sans
qu'un test de P14 casse :

1. la feuille se trouve par son NOM, et son absence ne casse pas les prix ;
2. 16 indices, 803 mois chacun, aucune cellule absente, une décimale ;
3. la hiérarchie est celle de la GRILLE (ligne d'en-tête), pas celle qu'on
   croit connaître : `Precious Metals` et `Energy` n'ont pas de parent ;
4. la base se lit dans la feuille (« 2010=100 », dollars courants) ;
5. aucune clé d'indice ne double une clé de prix, et les 71 prix sont intacts ;
6. la borne de poids tient compte de la FENÊTRE, pas seulement du nombre de
   clés : huit séries complètes pesaient 313 820 octets servis, 157 % du
   plafond, et passaient sans refus avant R168 ;
7. les pondérations (`Index Weights`) sont servies en bloc, datées, jamais
   rattachées à une série.
"""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services import pink_sheet as ps

FIX = Path(__file__).parent / "fixtures" / "pink_sheet"
CLASSEUR = FIX / "CMO-Monthly-2026-12-02.xlsx"
GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "p22-pink-indices.json"

CLES = [
    "index_total_index",
    "index_energy",
    "index_non_energy",
    "index_agriculture",
    "index_beverages",
    "index_food",
    "index_oils_meals",
    "index_grains",
    "index_other_food",
    "index_raw_materials",
    "index_timber",
    "index_other_raw_mat",
    "index_fertilizers",
    "index_metals_minerals",
    "index_base_metals_ex_iron_ore",
    "index_precious_metals",
]


@pytest.fixture(scope="module")
def parsed() -> dict[str, Any]:
    p = ps.parse_workbook(CLASSEUR.read_bytes())
    assert p is not None
    return p


# --- 1. Par son nom, et sans casser les prix ---------------------------------


def test_the_indices_sheet_is_found_by_name(parsed: dict):
    assert ps.SHEET_INDICES == "Monthly Indices"
    assert ps.SHEET_INDICES in parsed["sheets"]
    assert parsed["index_coverage"]["sheet"] == "Monthly Indices"


def test_a_workbook_WITHOUT_the_indices_sheet_still_serves_its_prices():
    """L'ancienne forme du classeur doit continuer à servir P14, raison nommée."""
    import openpyxl

    src = openpyxl.load_workbook(CLASSEUR, read_only=False, data_only=True)
    for nom in (ps.SHEET_INDICES, ps.SHEET_WEIGHTS):
        del src[nom]
    buf = io.BytesIO()
    src.save(buf)
    p = ps.parse_workbook(buf.getvalue())
    assert p is not None
    assert len(p["series"]) == 71
    assert p["indices"] == {}
    assert p["index_coverage"] == {"sheet": None, "unavailable_reason": "sheet_missing"}
    assert p["index_weights"] == {"sheet": None, "unavailable_reason": "sheet_missing"}


# --- 2. Seize indices, 803 mois --------------------------------------------


def test_sixteen_indices_803_months_and_no_gap(parsed: dict):
    assert sorted(parsed["indices"]) == sorted(CLES)
    for k, s in parsed["indices"].items():
        assert s["observations"] == 803, k
        assert (s["first_period"], s["last_period"]) == ("1960M01", "2026M11"), k
    c = parsed["index_coverage"]
    assert c["series_named"] == 16
    assert (c["cells_absent"], c["cells_formula_error"], c["cells_real_zero"]) == (0, 0, 0)
    assert c["periods"] == 803


def test_the_values_are_those_of_the_phase0_freeze(parsed: dict):
    """Recoupé sur le gel de R165 : premier et dernier mois, même compte."""
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    par_libelle = {next(e for e in s["entetes"] if e): s for s in gel["series"]}
    for s in parsed["indices"].values():
        g = par_libelle[s["label"]]
        assert s["observations"] == g["observations"]
        assert s["first_period"] == g["premiere"] and s["last_period"] == g["derniere"]


def test_the_first_values_carry_one_decimal_and_are_served_as_is(parsed: dict):
    """Précision d'une décimale mesurée en 1960 : rien n'est « lissé »."""
    premier = {k: s["points"][0]["value"] for k, s in parsed["indices"].items()}
    assert premier["index_total_index"] == 7.6
    assert premier["index_energy"] == 2.1
    assert premier["index_non_energy"] == 18.8
    assert premier["index_precious_metals"] == 3.3


# --- 3. La hiérarchie de la grille ------------------------------------------


def test_the_hierarchy_is_read_from_the_header_row(parsed: dict):
    parent = {k: s["parent_key"] for k, s in parsed["indices"].items()}
    niveau = {k: s["header_level"] for k, s in parsed["indices"].items()}
    # Quatre lignes d'en-tête : niveaux 0 à 3.
    assert sorted(set(niveau.values())) == [0, 1, 2, 3]
    assert parent["index_agriculture"] == "index_non_energy"
    assert parent["index_fertilizers"] == "index_non_energy"
    assert parent["index_metals_minerals"] == "index_non_energy"
    assert parent["index_beverages"] == "index_agriculture"
    assert parent["index_raw_materials"] == "index_agriculture"
    assert parent["index_oils_meals"] == "index_food"
    assert parent["index_timber"] == "index_raw_materials"
    assert parent["index_base_metals_ex_iron_ore"] == "index_metals_minerals"


def test_precious_metals_and_energy_have_NO_parent_in_the_grid(parsed: dict):
    """La grille pose ces indices sur la PREMIÈRE ligne, comme `Total Index`.

    Les ranger sous `Total Index` ou `Metals & Minerals` serait une lecture
    de l'économiste, pas du classeur (R165, C3). `null`, donc.
    """
    for k in ("index_total_index", "index_energy", "index_non_energy", "index_precious_metals"):
        assert parsed["indices"][k]["header_level"] == 0, k
        assert parsed["indices"][k]["parent_key"] is None, k


def test_the_raw_labels_keep_their_asterisks(parsed: dict):
    libelles = {s["label"] for s in parsed["indices"].values()}
    assert "Non-energy **" in libelles and "Other Food **" in libelles
    assert "Metals  & Minerals" in libelles  # double espace du classeur, gardé


# --- 4. La base, lue dans la feuille -----------------------------------------


def test_the_base_is_READ_in_the_sheet(parsed: dict):
    c = parsed["index_coverage"]
    assert c["base_text"] == "monthly indices based on nominal US dollars, 2010=100, 1960 to present"
    assert c["currency_note"] == "(monthly series are available only in nominal US dollar terms)"
    assert c["updated_on"] == "December 02, 2026"
    for s in parsed["indices"].values():
        assert s["unit"] == "(2010=100)"
        assert s["unit_is_price_in_usd"] is False
        assert s["sheet"] == "Monthly Indices"


# --- 5. Aucun doublon, les prix intacts -------------------------------------


def test_no_index_key_collides_with_a_price_key(parsed: dict):
    assert not set(parsed["indices"]) & set(parsed["series"])
    assert len(parsed["series"]) == 71
    assert parsed["coverage"]["series_named"] == 71
    # Les 71 prix ne portent pas de champ d'indice.
    for s in parsed["series"].values():
        assert "parent_key" not in s and "header_level" not in s


def test_select_serves_an_index_key_like_a_price_key(parsed: dict):
    out = ps.select(parsed, ["gold", "index_energy", "index_zzz"], months=12)
    assert set(out["series"]) == {"gold", "index_energy"}
    assert out["unknown_keys"] == ["index_zzz"]
    e = out["series"]["index_energy"]
    assert e["window"]["months_served"] == 12
    assert e["latest"]["period"] == "2026M11"
    assert "points" not in e


def test_the_index_catalogue_is_small_and_pointless(parsed: dict):
    cat = ps.index_catalogue(parsed)
    assert [s["key"] for s in cat] == CLES  # ordre de la grille, pas alphabétique
    assert all("points" not in s for s in cat)
    assert len(json.dumps(cat, separators=(",", ":"))) < 10_000


# --- 6. La borne tient compte de la fenêtre ---------------------------------


def test_the_points_budget_is_what_keeps_the_payload_under_the_ceiling(parsed: dict):
    """Pire cas sous le budget : quatre séries complètes de 803 mois."""
    assert ps.MAX_POINTS_PER_CALL == 3300
    assert 4 * 803 <= ps.MAX_POINTS_PER_CALL < 5 * 803


class _Stub:
    def __init__(self, parsed: dict) -> None:
        self._p = {**parsed, "source_url": "u", "last_modified": "l", "bytes": 1, "read_at": "r"}

    async def get_pink_sheet(self):
        return self._p, None

    async def close(self) -> None:
        pass


@pytest.fixture
def tc(parsed: dict) -> TestClient:
    from app.main import app

    app.state.worldbank = _Stub(parsed)
    return TestClient(app)


def test_eight_full_series_are_REFUSED_by_name(tc: TestClient):
    r = tc.get(
        "/api/v1/macro/commodities/pink-sheet/series",
        params={"keys": ",".join(CLES[:8]), "months": 1200},
    )
    assert r.status_code == 422
    assert "3300" in r.json()["detail"] and "6424" in r.json()["detail"]


def test_four_full_series_pass_under_200_kb(tc: TestClient):
    r = tc.get(
        "/api/v1/macro/commodities/pink-sheet/series",
        params={"keys": "index_total_index,index_energy,index_non_energy,index_base_metals_ex_iron_ore",
                "months": 1200},
    )
    assert r.status_code == 200
    compact = json.dumps(r.json(), separators=(",", ":"), ensure_ascii=False).encode()
    assert len(compact) < 200_000, len(compact)


def test_eight_default_windows_still_pass(tc: TestClient):
    r = tc.get("/api/v1/macro/commodities/pink-sheet/series", params={"keys": ",".join(CLES[:8])})
    assert r.status_code == 200
    assert len(r.json()["data"]["series"]) == 8


def test_the_catalogue_route_serves_the_indices_apart(tc: TestClient):
    d = tc.get("/api/v1/macro/commodities/pink-sheet").json()["data"]
    assert len(d["catalogue"]) == 71  # P14 inchangé
    assert len(d["index_catalogue"]) == 16
    assert d["index_coverage"]["base_text"].startswith("monthly indices based on nominal US dollars")


# --- 7. Les pondérations, en bloc et datées ---------------------------------


def test_the_weights_are_served_as_a_dated_block(parsed: dict):
    w = parsed["index_weights"]
    assert w["sheet"] == "Index Weights"
    assert w["dated"] == "May 2, 2023"
    assert w["joined_to_series"] is False
    assert w["title"].startswith("Weights Used in the World Bank Commodity Price Index")
    assert "2002-04" in w["basis"]
    par = {r["label"]: r for r in w["rows"]}
    assert par["Crude Oil"]["shares"]["Share of energy and non-energy indices"] == pytest.approx(84.5708, abs=1e-4)
    assert par["Gold"]["shares"]["Share of energy and non-energy indices"] is None
    assert par["Gold"]["shares"]["Share of sub-group indices"] == pytest.approx(77.789, abs=1e-3)
    # La somme du hors-énergie est 100,046 dans le classeur : servie telle quelle.
    assert par["Non-energy"]["shares"]["Share of energy and non-energy indices"] == pytest.approx(100.0458, abs=1e-4)
    assert any("Laspeyres" in n for n in w["notes"])


def test_the_definitions_route_carries_the_weights(tc: TestClient):
    d = tc.get("/api/v1/macro/commodities/pink-sheet/definitions").json()["data"]
    assert d["index_weights"]["dated"] == "May 2, 2023"
    assert d["count"] == 107  # les notes de P14 inchangées
